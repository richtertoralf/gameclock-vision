"""Erzeugt synthetische Testvideos einer Spiel- oder Kampfuhr mit Referenzzeiten.

Anzeigen (--display):
  led     LED-Tafel 2,0 x 0,72 m mit 1-cm-LEDs (kursiv), grünes Netz davor
          (bewegt sich im Wind), Kamera aus ~40 m. Format MM:SS.
  tablet  Tablet mit Timer-App: helle Segmentziffern auf dunklem Bildschirm,
          Format M:SS (führende Stelle unter 10 min dunkel), Farbe je Phase
          (Runde grün, Pause rot; mit --red-last auch das Rundenende rot),
          Smartphone ~1 m davor, leicht seitlich; Spiegelung, Moiré, Hand vor
          dem Bildschirm, Kamerablitze.
Abläufe (--scenario):
  football  aufwärts: Unterbrechung, Korrektur (+30 s), Halbzeit-Reset auf 45:00.
  boxing    Countdown: Runde ab 3:00, Stopp des Ringrichters, 00:00, Pause
            1:00, Reset auf die Rundenzeit, Runde 2. Dauern mit --round/--rest.
Dazu Rauschen, Kamerazittern, Helligkeitsschwankung und kurze Verdeckung.

Ausgabe: Video (H.264), Referenz-CSV (Frame, Zeit, Anzeige, läuft, verdeckt)
und die passende Kalibrierung als JSON (für --config von Server und
Offline-Auswertung).

  python3 tools/gen_testvideo.py --out test.mp4 --seconds 180
  python3 tools/gen_testvideo.py --out boxen.mp4 --scenario boxing --display tablet
  python3 tools/gen_testvideo.py --out boxen-rot.mp4 --scenario boxing --display tablet \
      --round 40 --rest 20 --red-last 10
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess

import cv2
import numpy as np

FPS = 25
W, H = 1920, 1080

# Uhrverlauf: (ab Sekunde, Modus, Anzeigewert in s)
TIMELINE = [
    (0, "stop", 0),
    (4, "run", 0),
    (80, "stop", 76),      # Unterbrechung
    (86, "run", 76),
    (110, "stop", 100),
    (111, "stop", 130),    # Korrektur am Bedienteil (+30 s)
    (113, "run", 130),
    (140, "stop", 157),
    (143, "stop", 0),      # Halbzeit: Reset
    (146, "stop", 2700),   # 2. Halbzeit startet bei 45:00
    (150, "run", 2700),
]
OCCLUSIONS = [(95.0, 98.0)]        # Kopf/Spieler vor der Tafel
HOME_GOAL_AT = 60.0


def boxing_timeline(round_s: int = 180, rest_s: int = 60):
    """Boxkampf mit Countdown. Liefert (Ablauf, Verdeckungen, Blitze, Länge in s).

    Einträge: (ab Sekunde, Modus, Anzeigewert in s, Phase "round"/"rest").
    """
    if round_s < 30 or rest_s < 10:
        raise ValueError("Rundenzeit mindestens 30 s, Pausenzeit mindestens 10 s")
    timeline, t = [], 0.0

    def add(duration, mode, value, phase):
        nonlocal t
        timeline.append((t, mode, value, phase))
        t += duration
    add(4, "stop", round_s, "round")              # Runde 1 eingestellt, steht
    add(20, "down", round_s, "round")             # Runde läuft
    add(5, "stop", round_s - 20, "round")         # Stopp durch den Ringrichter
    add(round_s - 20, "down", round_s - 20, "round")
    add(3, "stop", 0, "round")                    # Rundenende bei 00:00
    add(2, "stop", rest_s, "rest")                # Pausenzeit eingestellt
    rest_start = t
    add(rest_s, "down", rest_s, "rest")           # Pause läuft
    add(3, "stop", 0, "rest")
    add(3, "stop", round_s, "round")              # Reset auf die Rundenzeit
    add(15, "down", round_s, "round")             # Runde 2 läuft
    occlusions = [(12.0, 14.5), (rest_start + 6.0, rest_start + 8.0)]
    flashes = [9.3, 27.0]                         # Kamerablitze im Publikum
    return timeline, occlusions, flashes, t


def clock_at(t: float, timeline=TIMELINE) -> tuple[int, bool]:
    seg = timeline[0]
    for s in timeline:
        if t >= s[0]:
            seg = s
    t0, mode, v0 = seg[:3]
    if mode == "run":
        return v0 + int(t - t0), True
    if mode == "down":
        v = max(0, v0 - int(t - t0))
        return v, v > 0
    return v0, False


def phase_at(t: float, timeline) -> str:
    seg = timeline[0]
    for s in timeline:
        if t >= s[0]:
            seg = s
    return seg[3] if len(seg) > 3 else ""


def display_phase(phase: str, sec: int, red_last: int = 0) -> str:
    """Phase für die Farbe der Anzeige: Rundenende ab red_last Sekunden rot."""
    if phase == "round" and red_last and sec <= red_last:
        return "round_end"
    return phase


SEG_MAP = {
    "0": "abcdef", "1": "bc", "2": "abdeg", "3": "abcdg", "4": "bcfg",
    "5": "acdfg", "6": "acdefg", "7": "abc", "8": "abcdefg", "9": "abcdfg",
}


def led_positions(w: float, h: float) -> dict[str, list[tuple[float, float]]]:
    """LED-Positionen pro Segment in einer Ziffer (mm, ohne Kursiv)."""
    m = h / 2
    hx = [w * f for f in (0.18, 0.5, 0.82)]
    vy_top = [m * f for f in (0.14, 0.38, 0.62, 0.86)]
    vy_bot = [m + y for y in vy_top]
    return {
        "a": [(x, 0) for x in hx],
        "g": [(x, m) for x in hx],
        "d": [(x, h) for x in hx],
        "f": [(0, y) for y in vy_top],
        "b": [(w, y) for y in vy_top],
        "e": [(0, y) for y in vy_bot],
        "c": [(w, y) for y in vy_bot],
    }


class BoardRenderer:
    MM = 0.8  # Pixel pro mm im Hochauflösungs-Canvas
    BW, BH = 2000, 720
    DIG_W, DIG_H = 165, 330
    SKEW = 0.10
    # linke Kanten der Ziffern (mm): Heim 2x, Uhr 4x, Gast 2x
    XS = [130, 330, 610, 805, 1070, 1265, 1560, 1755]
    Y0 = 170

    def __init__(self):
        self.cache: dict[str, np.ndarray] = {}
        self.leds = led_positions(self.DIG_W, self.DIG_H)

    def _p(self, x, y):
        s = self.MM
        return int(round(x * s)), int(round(y * s))

    def render(self, text8: str) -> np.ndarray:
        if text8 in self.cache:
            return self.cache[text8]
        s = self.MM
        cw, ch = int(self.BW * s), int(self.BH * s)
        img = np.full((ch, cw, 3), (28, 22, 22), np.uint8)
        glow = np.zeros_like(img)
        r = max(2, int(6 * s))  # LED-Radius ~5 mm + Überstrahlung
        for di, ch_ in enumerate(text8):
            x0 = self.XS[di]
            lit = set(SEG_MAP.get(ch_, ""))
            for seg, pts in self.leds.items():
                for (lx, ly) in pts:
                    x = x0 + lx + self.SKEW * (self.DIG_H - ly)
                    y = self.Y0 + ly
                    if seg in lit:
                        cv2.circle(glow, self._p(x, y), int(r * 2.2), (60, 60, 255), -1, cv2.LINE_AA)
                        cv2.circle(img, self._p(x, y), r, (225, 225, 255), -1, cv2.LINE_AA)
                    else:
                        cv2.circle(img, self._p(x, y), max(1, r // 3), (70, 70, 80), -1, cv2.LINE_AA)
        # Doppelpunkt
        for cy in (self.Y0 + 110, self.Y0 + 230):
            x = 1000 + self.SKEW * (self.DIG_H - (cy - self.Y0))
            cv2.circle(img, self._p(x, cy), r, (215, 215, 255), -1, cv2.LINE_AA)
        glow = cv2.GaussianBlur(glow, (0, 0), 7 * s)
        img = cv2.add(img, cv2.add(glow, glow))
        cv2.putText(img, "DOMACI", self._p(150, 640), cv2.FONT_HERSHEY_SIMPLEX, 2.2 * s, (235, 235, 235), int(6 * s))
        cv2.putText(img, "HOSTE", self._p(1600, 640), cv2.FONT_HERSHEY_SIMPLEX, 2.2 * s, (235, 235, 235), int(6 * s))
        cv2.putText(img, "WWW.LEGRA.CZ", self._p(1150, 90), cv2.FONT_HERSHEY_SIMPLEX, 1.2 * s, (150, 150, 150), int(3 * s))
        self.cache[text8] = img
        return img


def led_config(board_px: int) -> dict:
    """Kalibrierung der LED-Tafel (so, wie man sie von Hand zieht)."""
    BW = BoardRenderer.BW
    bx, by = (W - board_px) // 2 + 60, 360
    k = board_px / BW
    m = 9  # mm Rand um die LED-Mitten
    skew = 0.10 * 330
    x0, x1 = 610 - m, 1265 + 165 + m
    y0, y1 = 170 - m, 500 + m
    quad = [[bx + (x0 + skew) * k, by + y0 * k], [bx + (x1 + skew) * k, by + y0 * k],
            [bx + x1 * k, by + y1 * k], [bx + x0 * k, by + y1 * k]]
    width = x1 - x0
    lefts = [610, 805, 1070, 1265]
    return {"quad": quad, "digit_w": (165 + 2 * m) / width,
            "digit_x": [(lx - m - x0) / width for lx in lefts]}


class LedScene:
    """LED-Tafel hinter einem Netz, Kamera aus großer Entfernung."""

    def __init__(self, board_px: int, rng):
        self.rng = rng
        self.br = br = BoardRenderer()
        self.bw = bw = board_px
        self.bh = bh = int(bw * br.BH / br.BW)
        self.bx, self.by = bx, by = (W - bw) // 2 + 60, 360
        px_per_mm = bw / br.BW

        # Hintergrund: grüne Plane/Zaun mit Struktur
        bg = np.zeros((H, W, 3), np.uint8)
        bg[:] = (95, 120, 55)
        noise = cv2.GaussianBlur(rng.normal(0, 25, (H // 8, W // 8)).astype(np.float32), (0, 0), 3)
        noise = cv2.resize(noise, (W, H))
        bg = np.clip(bg.astype(np.float32) + noise[..., None], 0, 255).astype(np.uint8)
        cv2.rectangle(bg, (0, 700), (W, H), (60, 140, 70), -1)  # Rasen
        self.bg = bg

        self.rx0, self.ry0 = max(0, bx - 120), max(0, by - 120)
        self.rx1, self.ry1 = min(W, bx + bw + 120), min(H, by + bh + 120)

        self.mesh_px = 100 * px_per_mm          # 10 cm Maschen
        self.strand_px = max(1.0, 6 * px_per_mm)  # 6 mm Faden

    def frame(self, t: float, text8: str, occlusion) -> np.ndarray:
        rng, bg = self.rng, self.bg
        bw, bh, bx, by = self.bw, self.bh, self.bx, self.by
        rx0, ry0, rx1, ry1 = self.rx0, self.ry0, self.rx1, self.ry1
        mesh_px, strand_px = self.mesh_px, self.strand_px
        board = self.br.render(text8)
        frame = bg.copy()
        roi = frame[ry0:ry1, rx0:rx1].astype(np.float32)
        small = cv2.resize(board, (bw, bh), interpolation=cv2.INTER_AREA)
        roi[by - ry0:by - ry0 + bh, bx - rx0:bx - rx0 + bw] = small

        # Netz 30 cm vor der Tafel, Wind bewegt es (Koordinaten im ROI)
        wind_x = 2.0 * np.sin(2 * np.pi * t / 3.7) + 0.8 * np.sin(2 * np.pi * t / 1.3)
        wind_y = 1.2 * np.sin(2 * np.pi * t / 4.9)
        net = np.zeros(roi.shape[:2], np.uint8)
        thick = max(1, int(round(strand_px)))
        rw, rh = rx1 - rx0, ry1 - ry0
        x = wind_x % mesh_px
        while x < rw:
            xi = int(round(x))
            cv2.line(net, (xi, 0), (xi + 4, rh), 255, thick, cv2.LINE_AA)
            x += mesh_px
        y = wind_y % mesh_px
        while y < rh:
            yi = int(round(y))
            cv2.line(net, (0, yi), (rw, yi + 3), 255, thick, cv2.LINE_AA)
            y += mesh_px
        alpha = (net.astype(np.float32) / 255.0 * 0.8)[..., None]
        net_col = np.array((110, 175, 95), np.float32)
        roi = roi * (1 - alpha) + net_col * alpha

        if occlusion:
            cx = int(bx - rx0 + bw * (0.35 + 0.1 * (t - occlusion[0])))
            cv2.ellipse(roi, (cx, by - ry0 + bh // 2 + 30), (70, 95), 0, 0, 360, (40, 45, 55), -1)

        gain = 1.0 + 0.06 * np.sin(2 * np.pi * t / 23.0)
        roi = roi * gain + rng.normal(0, 5, roi.shape)
        roi = np.clip(roi, 0, 255).astype(np.uint8)
        # Kamerazittern + leichte Unschärfe (Tele, Hitzeflimmern)
        jx, jy = rng.normal(0, 0.4), rng.normal(0, 0.4)
        M = np.float32([[1, 0, jx], [0, 1, jy]])
        roi = cv2.warpAffine(roi, M, (rw, rh), borderMode=cv2.BORDER_REFLECT)
        roi = cv2.GaussianBlur(roi, (0, 0), 0.7)
        frame[ry0:ry1, rx0:rx1] = roi
        return frame

    def config(self) -> dict:
        return {**led_config(self.bw), "color_mode": "red", "time_format": "MM:SS"}


class TabletRenderer:
    """Bildschirm einer Timer-App: helle Segmentziffern auf dunklem Grund, M:SS.

    Feste Ziffernpositionen; unter 10 Minuten bleibt die führende Stelle dunkel.
    Koordinaten in Pixeln des Tablet-Bildes (Bildschirm 1600 x 1000 plus Rahmen).
    """
    SW, SH, BEZEL = 1600, 1000, 70
    DIG_W, DIG_H, BAR, GAP = 250, 470, 54, 6
    XS = [170, 470, 880, 1180]       # linke Kanten der vier Stellen (Bildschirm)
    Y0 = 250
    COLON_X = 800
    COLORS = {"round": (120, 230, 120), "round_end": (70, 70, 235), "rest": (70, 70, 235),
              "": (235, 235, 235)}
    LABELS = {"round": "RUNDE", "round_end": "RUNDE", "rest": "PAUSE", "": "TIMER"}
    GHOST, SCREEN, FRAME = (26, 26, 26), (10, 10, 10), (38, 38, 42)

    def __init__(self):
        self.cache: dict[tuple, np.ndarray] = {}

    @property
    def size(self) -> tuple[int, int]:
        return self.SW + 2 * self.BEZEL, self.SH + 2 * self.BEZEL

    def _segments(self, x0: float, y0: float) -> dict[str, np.ndarray]:
        w, h, b, g = self.DIG_W, self.DIG_H, self.BAR, self.GAP

        def hbar(xa, xb, yc):
            return np.array([(xa, yc), (xa + b / 2, yc - b / 2), (xb - b / 2, yc - b / 2),
                             (xb, yc), (xb - b / 2, yc + b / 2), (xa + b / 2, yc + b / 2)])

        def vbar(xc, ya, yb):
            return np.array([(xc, ya), (xc + b / 2, ya + b / 2), (xc + b / 2, yb - b / 2),
                             (xc, yb), (xc - b / 2, yb - b / 2), (xc - b / 2, ya + b / 2)])
        return {
            "a": hbar(x0 + g, x0 + w - g, y0 + b / 2),
            "g": hbar(x0 + g, x0 + w - g, y0 + h / 2),
            "d": hbar(x0 + g, x0 + w - g, y0 + h - b / 2),
            "f": vbar(x0 + b / 2, y0 + b / 2 + g, y0 + h / 2 - g),
            "b": vbar(x0 + w - b / 2, y0 + b / 2 + g, y0 + h / 2 - g),
            "e": vbar(x0 + b / 2, y0 + h / 2 + g, y0 + h - b / 2 - g),
            "c": vbar(x0 + w - b / 2, y0 + h / 2 + g, y0 + h - b / 2 - g),
        }

    def render(self, sec: int, phase: str) -> np.ndarray:
        mm, ss = divmod(sec, 60)
        text = f"{mm:2d}{ss:02d}"        # " 259": führende Stelle dunkel
        key = (text, phase)
        if key in self.cache:
            return self.cache[key]
        cw, ch = self.size
        e = self.BEZEL
        img = np.full((ch, cw, 3), self.FRAME, np.uint8)
        cv2.rectangle(img, (e, e), (e + self.SW, e + self.SH), self.SCREEN, -1)
        col = self.COLORS.get(phase, self.COLORS[""])
        # App-Oberfläche außerhalb der Uhr: Phase, Systemzeit, Akku, Knöpfe
        cv2.putText(img, self.LABELS.get(phase, "TIMER"), (e + 170, e + 150),
                    cv2.FONT_HERSHEY_SIMPLEX, 3.0, col, 7, cv2.LINE_AA)
        cv2.putText(img, "21:14", (e + 1330, e + 60), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (170, 170, 170), 3, cv2.LINE_AA)
        cv2.rectangle(img, (e + 1490, e + 28), (e + 1560, e + 58), (170, 170, 170), 3)
        for bx0, label in ((e + 300, "START"), (e + 900, "RESET")):
            cv2.rectangle(img, (bx0, e + 820), (bx0 + 400, e + 930), (60, 60, 60), -1)
            cv2.putText(img, label, (bx0 + 85, e + 898), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (200, 200, 200), 5, cv2.LINE_AA)
        for i, c in enumerate(text):
            lit = set(SEG_MAP.get(c, ""))
            for seg, pts in self._segments(e + self.XS[i], e + self.Y0).items():
                cv2.fillPoly(img, [np.round(pts).astype(np.int32)], col if seg in lit else self.GHOST, cv2.LINE_AA)
        for fy in (0.32, 0.68):
            cy = int(e + self.Y0 + fy * self.DIG_H)
            cx = e + self.COLON_X
            cv2.rectangle(img, (cx - 24, cy - 24), (cx + 24, cy + 24), col, -1)
        self.cache[key] = img
        return img


class TabletScene:
    """Tablet am Ringtisch, Smartphone etwa 1 m davor, leicht seitlich und erhöht."""

    def __init__(self, board_px: int, rng, flashes=()):
        self.rng, self.flashes = rng, list(flashes)
        self.tr = tr = TabletRenderer()
        cw, ch = tr.size
        w = float(board_px)
        h = w * ch / cw
        cx, cy = W / 2, H / 2 + 20
        dst = np.float32([[cx - w / 2, cy - h / 2], [cx + w / 2, cy - h / 2 + 0.04 * h],
                          [cx + w / 2 - 0.012 * w, cy + h / 2 - 0.03 * h], [cx - w / 2 + 0.006 * w, cy + h / 2]])
        src = np.float32([[0, 0], [cw, 0], [cw, ch], [0, ch]])
        self.Hm = cv2.getPerspectiveTransform(src, dst)
        lo, hi = dst.min(0), dst.max(0)
        self.roi = (max(0, int(lo[0]) - 40), max(0, int(lo[1]) - 40),
                    min(W, int(hi[0]) + 40), min(H, int(hi[1]) + 40))
        x0, y0, x1, y1 = self.roi
        self.Hroi = np.float64([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]]) @ self.Hm
        rw, rh = x1 - x0, y1 - y0

        # Dunkle Halle, Ringseil, Tisch unter dem Tablet
        bg = np.zeros((H, W, 3), np.uint8)
        bg[:] = (48, 42, 40)
        noise = cv2.GaussianBlur(rng.normal(0, 18, (H // 8, W // 8)).astype(np.float32), (0, 0), 3)
        noise = cv2.resize(noise, (W, H))
        bg = np.clip(bg.astype(np.float32) + noise[..., None], 0, 255).astype(np.uint8)
        cv2.line(bg, (0, 150), (W, 128), (40, 40, 170), 9)
        cv2.rectangle(bg, (0, int(dst[2][1]) - 30), (W, H), (35, 55, 85), -1)
        self.bg = bg

        full = np.full((ch, cw), 255, np.uint8)
        screen = np.zeros((ch, cw), np.uint8)
        e = tr.BEZEL
        screen[e:e + tr.SH, e:e + tr.SW] = 255
        self.mask = (cv2.warpPerspective(full, self.Hroi, (rw, rh)).astype(np.float32) / 255)[..., None]
        self.screen = (cv2.warpPerspective(screen, self.Hroi, (rw, rh)).astype(np.float32) / 255)[..., None]
        self.yy, self.xx = np.mgrid[0:rh, 0:rw].astype(np.float32)

    def frame(self, t: float, sec: int, phase: str, occlusion) -> np.ndarray:
        rng = self.rng
        x0, y0, x1, y1 = self.roi
        rw, rh = x1 - x0, y1 - y0
        tab = cv2.warpPerspective(self.tr.render(sec, phase), self.Hroi, (rw, rh), flags=cv2.INTER_AREA)
        roi = self.bg[y0:y1, x0:x1].astype(np.float32) * (1 - self.mask) + tab.astype(np.float32) * self.mask
        # Spiegelung einer Hallenleuchte: weiches helles Band, wandert langsam
        pos = (0.2 + 0.6 * (0.5 + 0.5 * np.sin(2 * np.pi * t / 41.0))) * (rw + rh)
        band = np.exp(-(((self.xx + 0.6 * self.yy) - pos) / (0.06 * rw)) ** 2)
        roi += 55.0 * band[..., None] * self.screen
        # Moiré zwischen Bildschirmraster und Kamerasensor
        moire = 0.05 * np.sin(2 * np.pi * (0.11 * self.xx + 0.07 * self.yy) + 0.9 * t)
        roi *= 1 + moire[..., None] * self.screen
        if occlusion:
            # Hand vor dem Bildschirm, wandert über die Ziffern
            cx = int(rw * (0.3 + 0.2 * (t - occlusion[0])))
            cv2.ellipse(roi, (cx, int(rh * 0.6)), (int(rw * 0.09), int(rh * 0.22)), 15, 0, 360, (105, 140, 190), -1)
        if any(f <= t < f + 0.08 for f in self.flashes):
            roi = roi * 0.4 + 170          # Blitz: Bild überstrahlt
        gain = 1.0 + 0.05 * np.sin(2 * np.pi * t / 17.0)
        roi = roi * gain + rng.normal(0, 4, roi.shape)
        roi = np.clip(roi, 0, 255).astype(np.uint8)
        jx, jy = rng.normal(0, 0.3), rng.normal(0, 0.3)
        roi = cv2.warpAffine(roi, np.float32([[1, 0, jx], [0, 1, jy]]), (rw, rh), borderMode=cv2.BORDER_REFLECT)
        roi = cv2.GaussianBlur(roi, (0, 0), 0.8)
        frame = self.bg.copy()
        frame[y0:y1, x0:x1] = roi
        return frame

    def config(self) -> dict:
        """Kalibrierung: Viereck um die vier Stellen (inkl. dunkler führender Stelle)."""
        tr, m, e = self.tr, 10, self.tr.BEZEL
        bx0, bx1 = e + tr.XS[0] - m, e + tr.XS[3] + tr.DIG_W + m
        by0, by1 = e + tr.Y0 - m, e + tr.Y0 + tr.DIG_H + m
        pts = np.float32([[bx0, by0], [bx1, by0], [bx1, by1], [bx0, by1]]).reshape(-1, 1, 2)
        quad = cv2.perspectiveTransform(pts, self.Hm.astype(np.float32)).reshape(-1, 2)
        width = bx1 - bx0
        return {"quad": [[round(float(x), 1), round(float(y), 1)] for x, y in quad],
                "digit_w": (tr.DIG_W + 2 * m) / width,
                "digit_x": [(e + x - m - bx0) / width for x in tr.XS],
                "color_mode": "max", "time_format": "M:SS"}


def main():
    ap = argparse.ArgumentParser(description="Synthetisches Testvideo mit Referenzzeiten und Kalibrierung")
    ap.add_argument("--out", default="test.mp4")
    ap.add_argument("--gt", default=None, help="Referenz-CSV (Vorgabe: <out>_gt.csv)")
    ap.add_argument("--config-out", default=None, help="Kalibrierung (Vorgabe: <out>_config.json)")
    ap.add_argument("--scenario", choices=("football", "boxing"), default="football")
    ap.add_argument("--display", choices=("led", "tablet"), default="led")
    ap.add_argument("--round", type=int, default=180, help="Rundenzeit in s (boxing)")
    ap.add_argument("--rest", type=int, default=60, help="Pausenzeit in s (boxing)")
    ap.add_argument("--red-last", type=int, default=0,
                    help="Rundenzeit ab diesem Wert (s) rot anzeigen, wie viele Timer-Apps (tablet)")
    ap.add_argument("--seconds", type=float, default=None,
                    help="Länge in s; Vorgabe: football 180, boxing ganzer Ablauf")
    ap.add_argument("--board-px", type=int, default=None,
                    help="Breite der Anzeige im Bild (px); Vorgabe LED 420, Tablet 900")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    if a.red_last and a.display != "tablet":
        ap.error("--red-last gilt nur für --display tablet")
    base = a.out.rsplit(".", 1)[0]
    gt_path = a.gt or base + "_gt.csv"
    cfg_path = a.config_out or base + "_config.json"
    if a.scenario == "football":
        timeline, occlusions, flashes, total = TIMELINE, OCCLUSIONS, [], 180.0
    else:
        timeline, occlusions, flashes, total = boxing_timeline(a.round, a.rest)
    seconds = a.seconds if a.seconds is not None else total
    rng = np.random.default_rng(a.seed)

    if a.display == "led":
        scene = LedScene(a.board_px or 420, rng)
    else:
        scene = TabletScene(a.board_px or 900, rng, flashes)

    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "23", "-pix_fmt", "yuv420p", a.out], stdin=subprocess.PIPE)

    n = int(seconds * FPS)
    with open(gt_path, "w", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["frame", "t", "time", "running", "occluded"])
        for i in range(n):
            t = i / FPS
            sec, running = clock_at(t, timeline)
            mm, ss = divmod(sec, 60)
            occlusion = next(((s0, e0) for s0, e0 in occlusions if s0 <= t < e0), None)
            if a.display == "led":
                football = a.scenario == "football"
                home = "01" if football and t >= HOME_GOAL_AT else "00"
                frame = scene.frame(t, f"{home}{mm:02d}{ss:02d}{'02' if football else '00'}", occlusion)
            else:
                frame = scene.frame(t, sec, display_phase(phase_at(t, timeline), sec, a.red_last), occlusion)
            ff.stdin.write(frame.tobytes())
            wr.writerow([i, f"{t:.3f}", f"{mm:02d}:{ss:02d}", int(running), int(occlusion is not None)])
            if i % (FPS * 20) == 0:
                print(f"{t:.0f}s / {seconds:.0f}s", flush=True)
    ff.stdin.close()
    ff.wait()
    cfg = scene.config()
    cfg["direction"] = "up" if a.scenario == "football" else "down"
    if a.scenario == "boxing":
        cfg["coast_ms"] = 3000
    with open(cfg_path, "w") as f:
        json.dump(cfg, f, indent=2)
    if a.display == "led":
        # Hilfsangabe für die Kalibrierung: Tafel-Lage im Bild
        print(f"Tafel im Bild: x={scene.bx} y={scene.by} w={scene.bw} h={scene.bh}")
    print(f"Fertig: {a.out}, {gt_path}, {cfg_path}")


if __name__ == "__main__":
    main()
