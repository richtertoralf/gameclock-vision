"""Testvideo-Generator: Boxablauf, Tablet-Anzeige und mitgeschriebene Kalibrierung.

    .venv/bin/python -B -m unittest tools.test_gen_testvideo
"""
from __future__ import annotations

import unittest

import numpy as np

from tafeluhr.decoder import Config, SegmentDecoder
from tools.gen_testvideo import TabletScene, boxing_timeline, clock_at, display_phase, led_config, phase_at


class BoxingTimelineTest(unittest.TestCase):
    def setUp(self):
        self.tl, self.occlusions, self.flashes, self.total = boxing_timeline(180, 60)

    def at(self, t):
        return clock_at(t, self.tl), phase_at(t, self.tl)

    def test_round_rest_and_next_round(self):
        self.assertEqual(self.at(0), ((180, False), "round"))       # 3:00 steht
        self.assertEqual(self.at(4.0), ((180, True), "round"))      # Runde startet
        self.assertEqual(self.at(5.0), ((179, True), "round"))
        self.assertEqual(self.at(26.0), ((160, False), "round"))    # Stopp Ringrichter
        self.assertEqual(self.at(30.0), ((159, True), "round"))
        self.assertEqual(self.at(190.0), ((0, False), "round"))     # 00:00
        self.assertEqual(self.at(193.0), ((60, False), "rest"))     # Pausenzeit
        self.assertEqual(self.at(195.5), ((59, True), "rest"))
        self.assertEqual(self.at(255.0), ((0, False), "rest"))
        self.assertEqual(self.at(258.0), ((180, False), "round"))   # Reset Rundenzeit
        self.assertEqual(self.at(261.0), ((179, True), "round"))   # Runde 2 ab 260 s
        self.assertEqual(self.total, 275.0)

    def test_minute_change_and_never_below_zero(self):
        values = [clock_at(i / 25, self.tl)[0] for i in range(int(self.total * 25))]
        self.assertTrue(any(a == 60 and b == 59 for a, b in zip(values, values[1:])))
        self.assertGreaterEqual(min(values), 0)

    def test_events_inside_the_bout(self):
        for s0, e0 in self.occlusions:
            self.assertLess(e0, self.total)
            self.assertTrue(clock_at(s0, self.tl)[1])   # Verdeckung bei laufender Uhr
        self.assertTrue(all(f < self.total for f in self.flashes))

    def test_short_bout_and_limits(self):
        tl, _, _, total = boxing_timeline(40, 20)
        self.assertEqual(total, 95.0)
        self.assertEqual(clock_at(0, tl)[0], 40)
        with self.assertRaises(ValueError):
            boxing_timeline(20, 60)


class TabletFrameTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scene = TabletScene(900, np.random.default_rng(1))
        cls.cfg = Config.from_dict({**cls.scene.config(), "auto_follow": False})

    def read(self, sec, phase="round", t=1.0):
        frame = self.scene.frame(t, sec, phase, None)
        return SegmentDecoder(self.cfg).decode(frame)

    def test_config_is_valid_max_m_ss(self):
        self.assertEqual(self.cfg.color_mode, "max")
        self.assertEqual(self.cfg.time_format, "M:SS")
        self.assertEqual(len(self.cfg.quad), 4)

    def test_rendered_frames_are_read_with_written_calibration(self):
        for sec, phase, text in ((179, "round", "0259"), (60, "round", "0100"), (59, "rest", "0059"),
                                 (0, "rest", "0000"), (600, "round", "1000"), (45, "rest", "0045")):
            with self.subTest(sec=sec, phase=phase):
                r = self.read(sec, phase)
                self.assertEqual(r.text, text, r.reason)

    def test_red_digits_under_glare_are_read(self):
        # Spiegelung wandert in 41 s über den Bildschirm; wenige rote Segmente (#18).
        dark = SegmentDecoder(self.cfg)
        glare_on_blank = 0.0
        for t in np.arange(0.0, 41.0, 2.5):
            for sec in (1, 4, 7, 11):
                for phase in ("rest", "round_end"):
                    with self.subTest(t=t, sec=sec, phase=phase):
                        r = self.read(sec, phase, t)
                        self.assertEqual(r.text, f"00{sec:02d}", r.reason)
            frame = self.scene.frame(t, 4, "rest", None)
            raw = dark.measure(dark.prepare(frame))
            glare_on_blank = max(glare_on_blank, raw[0:7].max() / np.median(raw[7:14]))
        # Der Test trifft den Fall aus #18: Die dunkle Stelle wird zeitweise deutlich heller.
        self.assertGreater(glare_on_blank, 0.25)

    def test_red_last_seconds_of_round(self):
        self.assertEqual(display_phase("round", 11, 10), "round")
        self.assertEqual(display_phase("round", 10, 10), "round_end")
        self.assertEqual(display_phase("round", 0, 10), "round_end")
        self.assertEqual(display_phase("rest", 5, 10), "rest")
        self.assertEqual(display_phase("round", 5, 0), "round")

    def test_occluded_frame_gives_no_wrong_reading(self):
        frame = self.scene.frame(12.5, 171, "round", (12.0, 14.5))
        r = SegmentDecoder(self.cfg).decode(frame)
        self.assertIn(r.text, (None, "0251"))

    def test_led_config_matches_offline_evaluation(self):
        cfg = Config.from_dict(led_config(420))
        self.assertEqual(len(cfg.digit_x), 4)
        self.assertAlmostEqual(cfg.quad[0][1], 360 + 161 * 420 / 2000)


if __name__ == "__main__":
    unittest.main()
