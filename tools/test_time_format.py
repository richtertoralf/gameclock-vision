"""Anzeigeformat M:SS: dunkle führende Minutenziffer gilt als 0.

    .venv/bin/python -B -m unittest tools.test_time_format
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from types import SimpleNamespace

import numpy as np

from tafeluhr.app import Engine, create_app
from tafeluhr.decoder import DIGIT_PATTERNS, SEG_NAMES, Config, SegmentDecoder
from tafeluhr.tracker import ClockTracker, fmt

QUAD = [[16, 16], [656, 16], [656, 216], [16, 216]]


def render(text: str, mode: str = "red", extra_on: tuple[int, ...] = (),
           lit: tuple[int, int, int] | None = None, glare: tuple[int, ...] = ()) -> np.ndarray:
    """Normbild mit vier Ziffern; " " = dunkle Stelle. extra_on: zusätzlich leuchtende Segmente.

    lit: Farbe der Ziffern (BGR) für Bildschirme; glare: Segmente, auf denen
    sich eine Leuchte spiegelt (grau statt dunkel).
    """
    rects = SegmentDecoder(Config(quad=QUAD)).rects
    if mode == "red":
        img = np.full((232, 672, 3), 15, np.uint8)
        on, unlit = (20, 20, 220), (240, 240, 240)   # weiße unbeleuchtete LEDs
    else:
        img = np.full((232, 672, 3), 10, np.uint8)    # Bildschirm: helle Ziffern auf Schwarz
        on, unlit = lit or (235, 235, 235), (25, 25, 25)
    for i, (x0, y0, x1, y1) in enumerate(rects):
        ch = text[i // 7]
        active = ch != " " and SEG_NAMES[i % 7] in DIGIT_PATTERNS[ch][0]
        img[y0:y1, x0:x1] = on if active or i in extra_on else (80, 80, 80) if i in glare else unlit
    return img


def decoder(time_format="M:SS", mode="red") -> SegmentDecoder:
    return SegmentDecoder(Config(quad=QUAD, time_format=time_format, color_mode=mode,
                                 auto_follow=False))


class TimeFormatTest(unittest.TestCase):
    def test_blank_leading_digit_is_zero_in_m_ss(self):
        for mode in ("red", "luma", "max"):
            for shown, expected in ((" 959", "0959"), (" 259", "0259"), (" 000", "0000"),
                                    ("1000", "1000"), ("0959", "0959")):
                with self.subTest(mode=mode, shown=shown):
                    r = decoder(mode=mode).decode(render(shown, mode))
                    self.assertEqual(r.text, expected, r.reason)

    def test_blank_leading_digit_is_invalid_in_mm_ss(self):
        for mode in ("red", "luma", "max"):
            with self.subTest(mode=mode):
                r = decoder("MM:SS", mode).decode(render(" 959", mode))
                self.assertIsNone(r.text)
                self.assertEqual(r.reason, "Ziffer unbekannt")
                self.assertEqual(decoder("MM:SS", mode).decode(render("0959", mode)).text, "0959")

    def test_single_lit_leading_segment_stays_ambiguous(self):
        # Ein einzelnes Segment (etwa b einer verdeckten 1) darf nicht als 0 gelten.
        for seg in range(7):
            with self.subTest(segment=SEG_NAMES[seg]):
                r = decoder().decode(render(" 959", extra_on=(seg,)))
                self.assertIsNone(r.text)

    def test_other_positions_may_not_be_blank(self):
        for shown in ("1 59", "10 9", "100 "):
            with self.subTest(shown=shown):
                self.assertIsNone(decoder().decode(render(shown)).text)

    def test_countdown_10_00_to_9_59(self):
        dec = decoder(mode="luma")
        tr = ClockTracker(direction="down")
        t, states = 0.37, []
        for value in range(603, 595, -1):            # 10:03 ... 9:56
            text = f"{value // 60:2d}{value % 60:02d}"   # führende Stelle dunkel unter 10 min
            for _ in range(10):
                r = dec.decode(render(text, "luma"))
                states.append((value, tr.update(t, r.text, r.confidence)))
                t += 0.1
        tail = [(v, st) for v, st in states[25:] if st.seconds is not None]
        for v, st in tail:
            self.assertLessEqual(abs(st.seconds - v), 1)
        self.assertIn(600, [st.seconds for v, st in tail])
        self.assertIn(599, [st.seconds for v, st in tail])
        self.assertEqual(states[-1][1].seconds, 596)
        self.assertTrue(states[-1][1].running)

    def test_display_follows_format(self):
        self.assertEqual(fmt(599, "M:SS"), "9:59")
        self.assertEqual(fmt(600, "M:SS"), "10:00")
        self.assertEqual(fmt(59, "M:SS"), "0:59")
        self.assertEqual(fmt(599), "09:59")

    def test_colored_digits_with_glare_on_blank_position(self):
        # Rote und grüne Ziffern, Spiegelung auf a und f der dunklen Stelle (#18).
        a, f = SEG_NAMES.index("a"), SEG_NAMES.index("f")
        for color in ((70, 70, 235), (120, 230, 120), (235, 235, 235)):
            for shown, expected in ((" 004", "0004"), (" 011", "0011"), (" 000", "0000"), (" 959", "0959")):
                with self.subTest(color=color, shown=shown):
                    r = decoder(mode="max").decode(render(shown, "max", lit=color, glare=(a, f)))
                    self.assertEqual(r.text, expected, r.reason)

    def test_config_color_mode(self):
        self.assertEqual(Config().color_mode, "red")
        self.assertEqual(Config.from_dict({"color_mode": "max"}).color_mode, "max")
        with self.assertRaises(ValueError):
            Config.from_dict({"color_mode": "rgb"})

    def test_config_time_format(self):
        self.assertEqual(Config().time_format, "MM:SS")
        with self.assertRaises(ValueError):
            Config.from_dict({"time_format": "SS.t"})

    def test_api_display_and_time_txt(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "cfg.json")
            with open(path, "w") as f:
                json.dump({"quad": QUAD, "time_format": "M:SS", "color_mode": "luma",
                           "auto_follow": False, "direction": "down"}, f)
            engine = Engine(path)
            engine.source = SimpleNamespace(connected=True, last_error="")
            import time as _time
            t0 = _time.monotonic() - 3
            for i in range(30):
                value = 600 - (i // 10)
                engine.on_frame(render(f"{value // 60:2d}{value % 60:02d}", "luma"), t0 + i / 10)
            c = engine.clock_v1(t0 + 2.93)
            self.assertEqual(c["value_ms"], 598_000)
            self.assertEqual(c["display"], "9:58")
            app = create_app(engine)
            time_txt = next(r.endpoint for r in app.routes if getattr(r, "path", None) == "/api/time.txt")
            self.assertEqual(time_txt().body, b"9:58")


if __name__ == "__main__":
    unittest.main()
