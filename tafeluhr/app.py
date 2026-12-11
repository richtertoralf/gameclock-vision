"""Tafeluhr: liest die Spieluhr einer LED-Anzeigetafel aus einem Videostream.

Start:  python3 -m tafeluhr --source srt://... --port 8090
Web-UI: http://<host>:8090/          (Kalibrierung + Status)
API:    GET /api/v1/clock  JSON nach Vertrag gameclock-vision.clock/1 (docs/API.md)
        GET /api/state   JSON
        GET /api/time.txt  nur "MM:SS", ohne gültigen Wert "--:--"
        WS  /ws          JSON-Push (5x pro Sekunde + bei Änderung)
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import logging
import os
import threading
import time
import uuid
from dataclasses import asdict
from pathlib import Path

import cv2
import numpy as np
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response

from collections import deque

from .autofit import autofit
from .decoder import Config, SegmentDecoder, default_digit_x, segment_rects, FULL_W, FULL_H
from .source import FFmpegSource, Recorder
from .tracker import ClockTracker, fmt

log = logging.getLogger("tafeluhr")
STATIC = Path(__file__).parent / "static"
CLOCK_SCHEMA = "gameclock-vision.clock/1"
REPORTED_MAX_AGE_MS = 500   # älter -> höchstens "predicted"
GEOMETRY_KEYS = {"auto_follow", "segment_overrides", "quad", "digit_w", "colon_w", "thick", "digit_x", "color_mode", "y_top", "y_bot"}


class Engine:
    def __init__(self, cfg_path: str, log_path: str | None = None):
        self.cfg_path = cfg_path
        self.cfg = self._load()
        self.decoder = SegmentDecoder(self.cfg)
        self.tracker = ClockTracker()
        self._apply_timing()
        self.lock = threading.Lock()
        self.frame: np.ndarray | None = None
        self.reading = None
        # Interne Zeiten (Tracker, Intervalle) laufen auf der monotonen Uhr,
        # Zeitstempel nach außen auf der Systemuhr (Epoch).
        self.state = self.tracker.state(time.monotonic())
        self.frame_t: float | None = None      # monotone Empfangszeit des letzten Bildes
        self.frame_wall: float | None = None   # dieselbe Zeit als Epoch-Sekunden
        self.last_value_ms: int | None = None
        self.instance_id = uuid.uuid4().hex     # neu bei jedem Prozessstart
        self._seq, self._seq_key = 0, None
        self._seq_lock = threading.Lock()
        self.fps = 0.0
        self._fps_t, self._fps_n = time.monotonic(), 0
        self.proc_ms = 0.0
        self.source: FFmpegSource | None = None
        self.history: deque = deque(maxlen=12)   # 1 Frame/s für Auto-Ausrichtung
        self._hist_t = 0.0
        self.fit = {"running": False, "info": None, "error": None}
        self.csv = None
        if log_path:
            new = not os.path.exists(log_path)
            f = open(log_path, "a", newline="")
            self.csv = (f, csv.writer(f))
            if new:
                self.csv[1].writerow(["ts", "raw", "reason", "contrast", "conf",
                                      "time", "running", "source"])

    def _load(self) -> Config:
        if os.path.exists(self.cfg_path):
            with open(self.cfg_path) as f:
                return Config.from_dict(json.load(f))
        return Config()

    def save(self):
        with open(self.cfg_path, "w") as f:
            json.dump(self.cfg.to_dict(), f, indent=2)

    def _apply_timing(self):
        c = self.cfg
        # Ein Wechsel der Zählrichtung setzt den Tracker zurück.
        self.tracker.configure(c.stable_ms, c.correct_ms, c.stop_ms, c.coast_ms, c.direction)

    def update_config(self, patch: dict):
        with self.lock:
            d = self.cfg.to_dict()
            d.update({k: v for k, v in patch.items() if k in d})
            # Grobe Rasteränderungen lösen die manuell gesetzten Messfelder ab.
            if any(k in patch for k in ("digit_w", "colon_w", "thick", "digit_x", "y_top", "y_bot")) and "segment_overrides" not in patch:
                d["segment_overrides"] = None
            geometry_changed = any(d[k] != getattr(self.cfg, k) for k in GEOMETRY_KEYS)
            self.cfg = Config.from_dict(d)
            self.decoder.reconfigure(self.cfg, reset_refs=geometry_changed)
            self._apply_timing()
            if patch.get("reset_clock"):
                self.tracker.reset()
            self.save()

    def on_frame(self, frame: np.ndarray, t: float, wall: float | None = None):
        """t: monotone Empfangszeit, wall: Empfangszeit als Epoch-Sekunden."""
        if wall is None:
            wall = time.time()
        t0 = time.perf_counter()
        with self.lock:
            reading = self.decoder.decode(frame) if self.cfg.quad else None
        text = reading.text if reading else None
        conf = reading.confidence if reading else 0.0
        if t - self._hist_t >= 1.0:
            self.history.append(frame.copy())
            self._hist_t = t
        with self.lock:
            self.frame = frame
            self.frame_t, self.frame_wall = t, wall
            self.reading = reading
            self.state = self.tracker.update(t, text, conf)
            if self.state.seconds is not None:
                self.last_value_ms = self.state.seconds * 1000
        self.proc_ms = (time.perf_counter() - t0) * 1000
        self._fps_n += 1
        if t - self._fps_t >= 2:
            self.fps = self._fps_n / (t - self._fps_t)
            self._fps_t, self._fps_n = t, 0
        if self.csv:
            s = self.state
            self.csv[1].writerow([f"{wall:.3f}", text or "", reading.reason if reading else "",
                                  f"{reading.contrast:.0f}" if reading else "", f"{conf:.2f}",
                                  s.time or "", int(s.running), s.source])

    def start_autofit(self) -> bool:
        if self.fit["running"] or not self.cfg.quad or len(self.history) < 3:
            return False
        self.fit = {"running": True, "info": None, "error": None}

        def job():
            try:
                frames = list(self.history)[-10:]
                best, info = autofit(self.cfg, frames)
                if info["valid_frames"] == 0:
                    self.fit = {"running": False, "info": info,
                                "error": "Keine gültige Lesung gefunden – Viereck prüfen (alle 4 Uhrziffern drin?)"}
                    return
                self.update_config({k: getattr(best, k) for k in
                                    ("quad", "digit_w", "colon_w", "digit_x", "thick", "y_top", "y_bot", "segment_overrides")})
                self.tracker.reset()
                self.fit = {"running": False, "info": info, "error": None}
            except Exception as e:  # noqa: BLE001
                log.exception("Autofit")
                self.fit = {"running": False, "info": None, "error": str(e)}

        threading.Thread(target=job, daemon=True).start()
        return True

    def current_state(self) -> dict:
        now = time.monotonic()
        with self.lock:
            st = self.tracker.state(now)
        d = asdict(st)
        d["ts"] = round(time.time(), 3)
        d["fps"] = round(self.fps, 1)
        d["proc_ms"] = round(self.proc_ms, 1)
        d["source_connected"] = bool(self.source and self.source.connected)
        d["source_error"] = self.source.last_error if self.source else ""
        clock = self.clock_v1(now)
        d["quality"] = clock["quality"]
        d["last_frame_age_ms"] = clock["source"]["last_frame_age_ms"]
        return d

    def clock_v1(self, now: float | None = None) -> dict:
        """Uhrzustand nach Vertrag gameclock-vision.clock/1 (docs/API.md).

        Der Wert gehört zum zuletzt empfangenen Bild (observed_at_ms); Alter
        und Bildfrische werden zum Abfragezeitpunkt bewertet.
        """
        now = time.monotonic() if now is None else now
        with self.lock:
            cfg = self.cfg
            frame_t, frame_wall = self.frame_t, self.frame_wall
            st = None if frame_t is None else self.tracker.state(frame_t)
            direction = self.tracker.direction
            last_value = self.last_value_ms
        connected = bool(self.source and self.source.connected)
        frame_age = None if frame_t is None else max(0.0, now - frame_t)
        board_age = None
        if st is not None and st.last_board_age_ms is not None:
            board_age = st.last_board_age_ms / 1000 + frame_age
        frames_fresh = frame_age is not None and frame_age <= cfg.frame_timeout_ms / 1000
        if not (connected and frames_fresh) or st.source == "none":
            quality = "unavailable"
        elif st.source == "stale" or board_age is None or board_age > cfg.coast_ms / 1000:
            quality = "stale"
        elif st.source == "board" and board_age <= REPORTED_MAX_AGE_MS / 1000:
            quality = "reported"
        else:
            quality = "predicted"
        valid = quality in ("reported", "predicted") and st.seconds is not None
        value_ms = st.seconds * 1000 if valid else None
        running = st.running if valid else None
        latency = cfg.ingest_latency_ms
        basis = (cfg.ingest_latency_basis or "assumed") if latency is not None else None
        observed_at_ms = None if frame_wall is None else int(round(frame_wall * 1000))
        event_time_ms = (observed_at_ms - latency
                         if observed_at_ms is not None and latency is not None else None)
        key = (value_ms, running, quality, observed_at_ms)
        with self._seq_lock:
            if key != self._seq_key:
                self._seq, self._seq_key = self._seq + 1, key
            seq = self._seq
        return {
            "schema": CLOCK_SCHEMA,
            "instance_id": self.instance_id,
            "seq": seq,
            "value_ms": value_ms,
            "display": fmt(st.seconds, cfg.time_format) if valid else None,
            "direction": direction,
            "running": running,
            "quality": quality,
            "age_ms": None if board_age is None else int(board_age * 1000),
            "resolution_ms": 1000,
            "origin": "optical",
            "observed_at_ms": observed_at_ms,
            "event_time_ms": event_time_ms,
            "ingest_latency_ms": latency,
            "ingest_latency_basis": basis,
            "last_value_ms": last_value,
            "source": {
                "connected": connected,
                "last_frame_age_ms": None if frame_age is None else int(frame_age * 1000),
                "fps": round(self.fps, 1) if frames_fresh else 0.0,
            },
        }


def create_app(engine: Engine) -> FastAPI:
    app = FastAPI(title="Tafeluhr")

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/v1/clock")
    def clock_v1():
        # Nur lesend und ohne vertrauliche Daten: auch Browser-Grafiken anderer
        # Herkunft dürfen abfragen.
        return JSONResponse(engine.clock_v1(), headers={"Cache-Control": "no-store",
                                                        "Access-Control-Allow-Origin": "*"})

    @app.get("/api/state")
    def state():
        return JSONResponse(engine.current_state(), headers={"Cache-Control": "no-store"})

    @app.get("/api/time.txt")
    def time_txt():
        return PlainTextResponse(engine.clock_v1()["display"] or "--:--",
                                 headers={"Cache-Control": "no-store"})

    @app.get("/api/config")
    def get_config():
        with engine.lock:
            d = engine.cfg.to_dict()
            d["digit_x_effective"] = engine.cfg.digit_x or default_digit_x(engine.cfg)
            d["segment_rects"] = list(engine.decoder.rects)
            d["alignment_offsets"] = list(engine.decoder.alignment.offsets)
            f = engine.frame
        d["debug_size"] = [FULL_W, FULL_H]
        d["frame_size"] = None if f is None else [f.shape[1], f.shape[0]]
        return d

    @app.post("/api/config")
    async def set_config(req: Request):
        try:
            engine.update_config(await req.json())
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, 400)
        return {"ok": True}

    @app.post("/api/autofit")
    def autofit_start():
        if not engine.cfg.quad:
            return JSONResponse({"ok": False, "error": "Erst das Viereck um die Uhr ziehen."}, 400)
        if len(engine.history) < 3:
            return JSONResponse({"ok": False, "error": "Noch zu wenig Bilder – ein paar Sekunden warten."}, 400)
        return {"ok": engine.start_autofit()}

    @app.get("/api/autofit")
    def autofit_status():
        return engine.fit

    @app.get("/snapshot.jpg")
    def snapshot(x: int = 0, y: int = 0, w: int = 0, h: int = 0, maxw: int = 1600):
        with engine.lock:
            f = engine.frame
        if f is None:
            f = np.zeros((360, 640, 3), np.uint8)
            cv2.putText(f, "kein Bild", (220, 190), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (200, 200, 200), 2)
        elif w > 0 and h > 0:
            x, y = max(0, x), max(0, y)
            f = f[y:y + h, x:x + w]
        if f.shape[1] > maxw:
            f = cv2.resize(f, (maxw, int(f.shape[0] * maxw / f.shape[1])), interpolation=cv2.INTER_AREA)
        elif f.shape[1] < 800:
            s = 800 / f.shape[1]
            f = cv2.resize(f, (800, int(f.shape[0] * s)), interpolation=cv2.INTER_NEAREST)
        ok, buf = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return Response(buf.tobytes(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/debug.jpg")
    def debug(plain: bool = False):
        with engine.lock:
            f, r = engine.frame, engine.reading
        if f is None:
            f = np.zeros((360, 640, 3), np.uint8)
        if plain:
            # Browser zeichnet die beweglichen Messfelder selbst. Keine alten
            # Rahmen ins Hintergrundbild einbrennen.
            img = engine.decoder.warp(f)
            if img is None:
                img = np.zeros((FULL_H, FULL_W, 3), np.uint8)
            img = cv2.resize(img, (FULL_W * 2, FULL_H * 2), interpolation=cv2.INTER_NEAREST)
        else:
            img = engine.decoder.debug_image(f, r)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return Response(buf.tobytes(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        last = None
        try:
            n = 0
            while True:
                d = engine.current_state()
                key = (d["time"], d["running"], d["source"], d["quality"])
                if key != last or n % 5 == 0:
                    await sock.send_json(d)
                    last = key
                n += 1
                await asyncio.sleep(0.1)
        except (WebSocketDisconnect, RuntimeError):
            pass

    return app


def main():
    p = argparse.ArgumentParser(description="Spieluhr einer LED-Tafel aus Video lesen")
    p.add_argument("--source", required=True, help="srt://, rtsp://, Datei, ...")
    p.add_argument("--port", type=int, default=8090)
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--fps", type=float, default=10.0, help="Analyse-Framerate")
    p.add_argument("--crop", help="Vorab-Ausschnitt w:h:x:y (spart CPU bei 4K)")
    p.add_argument("--config", default="tafeluhr.json")
    p.add_argument("--record", help="Ordner für Rohaufzeichnung (ffmpeg -c copy)")
    p.add_argument("--log", help="CSV-Log aller Lesungen")
    p.add_argument("--loop", action="store_true", help="Datei endlos wiederholen")
    p.add_argument("--size", help="Bildgröße BxH, überspringt ffprobe (z. B. 1920x1080)")
    a = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    engine = Engine(a.config, a.log)
    size = tuple(int(v) for v in a.size.lower().split("x")) if a.size else None
    src = FFmpegSource(a.source, fps=a.fps, crop=a.crop, loop=a.loop, size=size)
    engine.source = src
    threading.Thread(target=src.run, args=(engine.on_frame,), daemon=True).start()
    if a.record:
        rec = Recorder(a.source, a.record)
        threading.Thread(target=rec.run, daemon=True).start()

    import uvicorn
    uvicorn.run(create_app(engine), host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
