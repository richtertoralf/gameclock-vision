"""Ausgabevertrag gameclock-vision.clock/1: Qualität, Ablauf, Bildfrische, Neustart.

    .venv/bin/python -m unittest tools.test_clock_api
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from types import SimpleNamespace

import numpy as np

from tafeluhr.app import Engine, create_app
from tafeluhr.decoder import Config
from tafeluhr.tracker import ClockTracker, fmt

FPS = 10
WALL0 = 1_797_770_000.0   # Epoch-Sekunden zum monotonen Zeitpunkt 0
FRAME = np.zeros((8, 8, 3), np.uint8)


class FakeDecoder:
    """Liefert die vom Test vorgegebene Lesung statt einer Bildauswertung."""

    def __init__(self):
        self.text: str | None = None

    def decode(self, frame):
        if self.text is None:
            return None
        return SimpleNamespace(text=self.text, confidence=0.9, reason="", contrast=50.0)

    def reconfigure(self, cfg, reset_refs=False):
        pass


def board(sec: int) -> str:
    return fmt(sec).replace(":", "")


class ClockApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.engine = self.make_engine()
        self.t = 100.0

    def make_engine(self, **cfg) -> Engine:
        path = os.path.join(self.tmp.name, "cfg.json")
        d = {"quad": [[0, 0], [100, 0], [100, 40], [0, 40]], "coast_ms": 3000}
        d.update(cfg)
        with open(path, "w") as f:
            json.dump(d, f)
        engine = Engine(path)
        engine.decoder = FakeDecoder()
        engine.source = SimpleNamespace(connected=True, last_error="")
        return engine

    def feed(self, seconds: float, value=None, running=True, readable=True, engine=None, step=1):
        """Bilder mit FPS einspeisen. value: Anzeige in s beim Start, step: +1/-1."""
        engine = engine or self.engine
        start = self.t
        for _ in range(int(round(seconds * FPS))):
            if readable and value is not None:
                shown = value + step * int(self.t - start) if running else value
                engine.decoder.text = board(shown)
            else:
                engine.decoder.text = None
            engine.on_frame(FRAME, self.t, WALL0 + self.t)
            self.t += 1 / FPS
        return self.t - 1 / FPS   # Zeit des letzten Bildes

    def clock(self, after_last_frame=0.03, engine=None):
        engine = engine or self.engine
        return engine.clock_v1(self.t - 1 / FPS + after_last_frame)

    # --- Grundzustände -------------------------------------------------

    def test_unavailable_before_first_frame(self):
        c = self.engine.clock_v1(self.t)
        self.assertEqual(c["schema"], "gameclock-vision.clock/1")
        self.assertEqual(c["quality"], "unavailable")
        for key in ("value_ms", "display", "running", "age_ms", "observed_at_ms", "event_time_ms"):
            self.assertIsNone(c[key], key)
        self.assertEqual(c["source"]["last_frame_age_ms"], None)
        self.assertEqual(len(c["instance_id"]), 32)

    def test_running_clock_is_reported(self):
        last = self.feed(5, value=120)
        c = self.clock()
        self.assertEqual(c["quality"], "reported")
        self.assertEqual(c["value_ms"], 124_000)
        self.assertEqual(c["display"], "02:04")
        self.assertIs(c["running"], True)
        self.assertEqual(c["direction"], "up")
        self.assertEqual(c["resolution_ms"], 1000)
        self.assertEqual(c["origin"], "optical")
        self.assertLessEqual(c["age_ms"], 500)
        self.assertEqual(c["observed_at_ms"], int(round((WALL0 + last) * 1000)))
        self.assertIsInstance(c["value_ms"], int)
        self.assertTrue(c["source"]["connected"])

    def test_zero_is_a_valid_value(self):
        self.feed(3, value=0, running=False)
        c = self.clock()
        self.assertEqual(c["quality"], "reported")
        self.assertEqual(c["value_ms"], 0)
        self.assertEqual(c["display"], "00:00")
        self.assertIs(c["running"], False)

    def test_countdown_direction(self):
        engine = self.make_engine(direction="down")
        self.assertEqual(engine.clock_v1(self.t)["direction"], "down")
        self.feed(5, value=180, step=-1, engine=engine)
        c = self.clock(engine=engine)
        self.assertEqual(c["direction"], "down")
        self.assertEqual(c["value_ms"], 176_000)
        self.assertIs(c["running"], True)

    def test_direction_change_resets_tracker(self):
        self.feed(5, value=120)
        self.assertEqual(self.clock()["quality"], "reported")
        self.engine.update_config({"direction": "auto"})
        c = self.clock()
        self.assertEqual(c["quality"], "unavailable")
        self.assertEqual(c["direction"], "unknown")
        self.engine.update_config({"coast_ms": 4000})   # gleiche Richtung: kein Reset
        self.feed(3, value=60, step=-1)
        self.engine.update_config({"coast_ms": 3000})
        self.assertEqual(self.clock()["direction"], "down")

    # --- Ablauf von coast_ms --------------------------------------------

    def test_coast_limit_ends_prediction(self):
        self.feed(5, value=300)
        self.feed(2, readable=False)
        c = self.clock()
        self.assertEqual(c["quality"], "predicted")
        self.assertIsNotNone(c["value_ms"])
        self.feed(1.5, readable=False)   # nun 3,5 s ohne Lesung > coast_ms 3 s
        c = self.clock()
        self.assertEqual(c["quality"], "stale")
        self.assertIsNone(c["value_ms"])
        self.assertIsNone(c["display"])
        self.assertIsNone(c["running"])
        self.assertGreater(c["age_ms"], 3000)
        self.assertEqual(c["last_value_ms"], 307_000)

    def test_board_readable_again_after_stale(self):
        self.feed(4, value=300)
        self.feed(4, readable=False)
        self.assertEqual(self.clock()["quality"], "stale")
        self.feed(3, value=320)
        c = self.clock()
        self.assertEqual(c["quality"], "reported")
        self.assertEqual(c["value_ms"], 322_000)

    def test_tracker_gives_no_time_when_stale(self):
        tr = ClockTracker(coast_ms=3000)
        t = 0.0
        for i in range(40):
            st = tr.update(t, board(60 + int(t)))
            t += 0.1
        for i in range(40):
            st = tr.update(t, None)
            t += 0.1
        self.assertEqual(st.source, "stale")
        self.assertIsNone(st.time)
        self.assertIsNone(st.seconds)
        self.assertFalse(st.running)

    # --- Bildfrische und Verbindung -------------------------------------

    def test_frozen_source_becomes_unavailable(self):
        self.feed(5, value=600)
        c = self.clock(after_last_frame=0.8)
        self.assertEqual(c["quality"], "predicted")   # gehalten, nicht mehr frisch
        self.assertEqual(c["value_ms"], 604_000)
        c = self.clock(after_last_frame=2.5)
        self.assertEqual(c["quality"], "unavailable")
        self.assertIsNone(c["value_ms"])
        self.assertIsNone(c["running"])
        self.assertTrue(c["source"]["connected"])
        self.assertEqual(c["source"]["last_frame_age_ms"], 2500)
        self.assertEqual(c["source"]["fps"], 0.0)

    def test_disconnected_source_is_unavailable(self):
        self.feed(5, value=600)
        self.engine.source.connected = False
        c = self.clock()
        self.assertEqual(c["quality"], "unavailable")
        self.assertIsNone(c["value_ms"])
        self.assertFalse(c["source"]["connected"])

    def test_tracker_reset_is_unavailable(self):
        self.feed(5, value=600)
        self.engine.tracker.reset()
        self.assertEqual(self.clock()["quality"], "unavailable")

    # --- Neustart und Reihenfolge ---------------------------------------

    def test_restart_gets_new_instance_id(self):
        first = self.engine.clock_v1(self.t)["instance_id"]
        second = self.make_engine().clock_v1(self.t)["instance_id"]
        self.assertNotEqual(first, second)

    def test_seq_rises_with_each_new_state_only(self):
        self.feed(3, value=10)
        a = self.clock()
        b = self.clock()
        self.assertEqual(a["seq"], b["seq"])
        self.feed(0.1, value=13)
        c = self.clock()
        self.assertGreater(c["seq"], b["seq"])
        d = self.clock(after_last_frame=2.5)   # gleiches Bild, aber unavailable
        self.assertGreater(d["seq"], c["seq"])

    # --- Latenz ----------------------------------------------------------

    def test_event_time_needs_latency(self):
        self.feed(3, value=10)
        c = self.clock()
        self.assertIsNone(c["ingest_latency_ms"])
        self.assertIsNone(c["ingest_latency_basis"])
        self.assertIsNone(c["event_time_ms"])

    def test_measured_latency(self):
        engine = self.make_engine(ingest_latency_ms=800, ingest_latency_basis="measured")
        self.feed(3, value=10, engine=engine)
        c = self.clock(engine=engine)
        self.assertEqual(c["ingest_latency_ms"], 800)
        self.assertEqual(c["ingest_latency_basis"], "measured")
        self.assertEqual(c["event_time_ms"], c["observed_at_ms"] - 800)

    def test_latency_without_basis_is_assumed(self):
        engine = self.make_engine(ingest_latency_ms=500)
        self.feed(3, value=10, engine=engine)
        self.assertEqual(self.clock(engine=engine)["ingest_latency_basis"], "assumed")

    def test_invalid_latency_config_is_rejected(self):
        for bad in ({"ingest_latency_ms": -1}, {"ingest_latency_ms": True},
                    {"ingest_latency_ms": 1.5}, {"ingest_latency_basis": "guess"},
                    {"frame_timeout_ms": 50}):
            with self.assertRaises(ValueError, msg=bad):
                Config.from_dict(bad)
        Config.from_dict({"ingest_latency_ms": None, "ingest_latency_basis": None})

    # --- HTTP-Routen -----------------------------------------------------

    def route(self, path):
        app = create_app(self.engine)
        return next(r.endpoint for r in app.routes if getattr(r, "path", None) == path)

    def test_http_clock_route(self):
        resp = self.route("/api/v1/clock")()
        body = json.loads(resp.body)
        self.assertEqual(body["schema"], "gameclock-vision.clock/1")
        self.assertEqual(resp.headers["cache-control"], "no-store")
        self.assertEqual(resp.headers["access-control-allow-origin"], "*")

    def test_time_txt_without_valid_value(self):
        time_txt = self.route("/api/time.txt")
        self.assertEqual(time_txt().body, b"--:--")
        # Echte Uhrzeit verwenden, damit die Route (Abfrage "jetzt") passt.
        import time as _time
        now = _time.monotonic()
        self.t = now - 4
        self.feed(4, value=75)
        self.assertEqual(time_txt().body, b"01:18")
        self.engine.source.connected = False
        self.assertEqual(time_txt().body, b"--:--")

    def test_state_has_quality_fields(self):
        state = self.engine.current_state()
        self.assertEqual(state["quality"], "unavailable")
        self.assertIn("last_frame_age_ms", state)


if __name__ == "__main__":
    unittest.main()
