"""Countdown und Zählrichtung im Tracker (ohne Video).

    .venv/bin/python -B -m unittest tools.test_countdown
"""
from __future__ import annotations

import random
import unittest

from tafeluhr.autofit import sequence_score
from tafeluhr.decoder import Config
from tafeluhr.tracker import ClockTracker, fmt

FPS = 10


def board(sec: int) -> str:
    return fmt(sec).replace(":", "")


def countdown(segments):
    """Uhrverlauf aus Abschnitten (ab_t, wert, läuft, richtung) -> f(t) = Anzeige."""
    def shown(t):
        seg = segments[0]
        for s in segments:
            if t >= s[0]:
                seg = s
        t0, v0, running, sign = seg
        if not running:
            return v0
        return max(0, v0 + sign * int(t - t0))
    return shown


def run(shown, direction="down", end=30.0, readable=lambda t: True, outlier=None,
        phase=0.37, coast_ms=30000):
    """Liefert [(t, anzeige, state)] für Bilder mit FPS."""
    tr = ClockTracker(coast_ms=coast_ms, direction=direction)
    out = []
    for i in range(int(end * FPS)):
        t = i / FPS + phase
        v = shown(t)
        text = board(v) if readable(t) else None
        if outlier and text is not None:
            text = outlier(i, text)
        out.append((t, v, tr.update(t, text)))
    return out


def near_change(t, changes, after=0.3):
    """True kurz nach einem Sekundenwechsel (Bestätigung braucht ~2 Bilder)."""
    return any(c <= t < c + after for c in changes)


class CountdownTest(unittest.TestCase):
    def assertFollows(self, res, from_t, to_t=1e9, tol_after_change=0.3):
        """Ausgabe gleich Anzeige; direkt nach einem Wechsel höchstens 1 s daneben."""
        bad = []
        prev_v = None
        change_t = -1e9
        for t, v, st in res:
            if prev_v is not None and v != prev_v:
                change_t = t
            prev_v = v
            if not from_t <= t < to_t:
                continue
            tol = 1 if t - change_t < tol_after_change else 0
            if st.seconds is None or abs(st.seconds - v) > tol:
                bad.append((round(t, 2), v, st.seconds, st.source))
        self.assertFalse(bad, f"{len(bad)} Bilder weichen ab, z. B. {bad[:4]}")

    def test_start_at_3_00(self):
        res = run(countdown([(0, 180, False, -1), (3, 180, True, -1)]), end=15)
        self.assertFollows(res, from_t=1.6)
        for t, v, st in res:
            if 1.6 < t < 3:
                self.assertFalse(st.running)
            if t > 4.3:
                self.assertTrue(st.running, t)
                self.assertEqual(st.direction, "down")

    def test_minute_change_1_00_to_0_59(self):
        res = run(countdown([(0, 65, True, -1)]), end=12)
        self.assertFollows(res, from_t=2.6)
        values = [st.seconds for t, v, st in res if t > 2.6]
        self.assertIn(60, values)
        self.assertIn(59, values)
        self.assertEqual(fmt(59), "00:59")

    def test_stop_and_restart(self):
        res = run(countdown([(0, 120, True, -1), (5, 115, False, -1), (9, 115, True, -1)]), end=16)
        self.assertFollows(res, from_t=2.6)
        for t, v, st in res:
            if 5 <= t < 9:
                self.assertGreaterEqual(st.seconds, 115, t)   # kein Vorlaufen
            if 6.7 < t < 9:
                self.assertFalse(st.running, t)
            if t > 10.4:
                self.assertTrue(st.running, t)

    def test_zero_stops_and_never_below(self):
        res = run(countdown([(0, 5, True, -1)]), end=12)
        self.assertFollows(res, from_t=2.6)
        for t, v, st in res:
            self.assertGreaterEqual(st.seconds if st.seconds is not None else 0, 0)
            if t > 5.4:   # 00:00 ab t=5, bestätigt nach ~2 Bildern
                self.assertEqual(st.seconds, 0, t)
                self.assertFalse(st.running, t)

    def test_prediction_through_zero_while_occluded(self):
        res = run(countdown([(0, 6, True, -1)]), end=14, readable=lambda t: t < 3.5)
        for t, v, st in res:
            if t > 3.6:
                self.assertEqual(st.source, "predicted", t)
                self.assertGreaterEqual(st.seconds, 0, t)
                tol = 1 if (t % 1) < 0.15 else 0
                self.assertLessEqual(abs(st.seconds - v), tol, t)
            if t > 6.2:
                self.assertEqual(st.seconds, 0, t)
                self.assertFalse(st.running, t)

    def test_reset_to_rest_time_and_round_time(self):
        shown = countdown([
            (0, 3, True, -1),       # Rundenende
            (3, 0, False, -1),      # steht bei 00:00
            (6, 60, False, -1),     # Pausenzeit eingestellt
            (8, 60, True, -1),      # Pause läuft
            (14, 180, False, -1),   # Rundenzeit eingestellt
            (18, 180, True, -1),    # nächste Runde
        ])
        res = run(shown, end=25)
        self.assertFollows(res, from_t=7.4, to_t=14)
        self.assertFollows(res, from_t=15.4)
        for t, v, st in res:
            if 7.4 < t < 8 or 15.4 < t < 18:
                self.assertFalse(st.running, t)
            if 9.4 < t < 14 or t > 19.4:
                self.assertTrue(st.running, t)

    def test_rest_time_starts_immediately(self):
        shown = countdown([(0, 3, True, -1), (3, 0, False, -1), (5, 60, True, -1)])
        res = run(shown, end=14)
        self.assertFollows(res, from_t=7.6)

    def test_short_occlusion(self):
        res = run(countdown([(0, 150, True, -1)]), end=16, readable=lambda t: not 6 <= t < 9)
        self.assertFollows(res, from_t=2.6)
        self.assertTrue(any(st.source == "predicted" for t, v, st in res if 6.6 < t < 9))

    def test_single_outliers(self):
        rng = random.Random(3)

        def outlier(i, text):
            return board(rng.randint(0, 5999)) if i % 7 == 0 else text
        res = run(countdown([(0, 170, True, -1)]), end=30, outlier=outlier)
        # Fällt eine Fehllesung genau auf den Sekundenwechsel, kommt er 1 Bild später.
        self.assertFollows(res, from_t=3.0, tol_after_change=0.35)

    def test_entry_into_running_countdown(self):
        res = run(countdown([(0, 1000, True, -1)]), end=12)
        self.assertFollows(res, from_t=2.6)

    def test_misread_while_running_keeps_counting(self):
        # Eine Hand vor dem Bildschirm wird 0,6 s lang stabil als anderer Wert
        # gelesen (z. B. 0:38 statt 0:30). Die Ausgabe zählt weiter und springt
        # nicht auf den letzten bestätigten Wert zurück.
        for direction, sign, start, wrong in (("down", -1, 40, 8), ("up", 1, 300, -8)):
            with self.subTest(direction=direction):
                shown = countdown([(0, start, True, sign)])

                def misread(i, text, shown=shown, wrong=wrong):
                    t = i / FPS + 0.37
                    return board(shown(t) + wrong) if 10.0 <= t < 10.6 else text
                res = run(shown, direction=direction, end=16, outlier=misread)
                self.assertFollows(res, from_t=2.6)
                outs = [st.seconds for t, v, st in res if t > 2.6]
                steps = [(b - a) * sign for a, b in zip(outs, outs[1:])]
                self.assertGreaterEqual(min(steps), 0, "Ausgabe springt gegen die Zählrichtung")

    # --- Richtung "auto" --------------------------------------------------

    def test_auto_detects_countdown(self):
        res = run(countdown([(0, 90, False, -1), (2, 90, True, -1)]), direction="auto", end=10)
        self.assertEqual([st.direction for t, v, st in res if t < 1.9][-1], "unknown")
        self.assertFollows(res, from_t=3.4)
        self.assertEqual(res[-1][2].direction, "down")

    def test_auto_detects_count_up(self):
        res = run(countdown([(0, 90, True, 1)]), direction="auto", end=10)
        self.assertFollows(res, from_t=2.6)
        self.assertEqual(res[-1][2].direction, "up")

    def test_auto_switches_to_count_up_after_zero(self):
        # Ablauf auf 00:00, dann läuft die Uhr aufwärts (etwa Golden Score).
        shown = countdown([(0, 4, True, -1), (4, 0, False, -1), (6, 0, True, 1)])
        res = run(shown, direction="auto", end=14)
        self.assertFollows(res, from_t=2.6, to_t=6)
        self.assertFollows(res, from_t=8.6)
        self.assertEqual(res[-1][2].direction, "up")
        self.assertTrue(res[-1][2].running)

    # --- Richtung "up" bleibt wie bisher ---------------------------------

    def test_up_mode_does_not_run_on_countdown(self):
        res = run(countdown([(0, 120, True, -1)]), direction="up", end=10, coast_ms=3000)
        for t, v, st in res:
            self.assertFalse(st.running and st.seconds is not None and st.seconds > v, t)
        self.assertNotEqual(res[-1][2].source, "board")

    def test_direction_change_resets_tracker(self):
        tr = ClockTracker(direction="up")
        for i in range(30):
            tr.update(i / FPS, board(100 + i // 10))
        self.assertIsNotNone(tr.observed)
        tr.configure(150, 1200, 1600, 30000, "down")
        self.assertIsNone(tr.observed)
        self.assertEqual(tr.direction, "down")
        tr.configure(150, 1200, 1600, 30000, "down")   # unverändert: kein Reset
        self.assertEqual(tr.mode, "down")

    def test_config_direction(self):
        self.assertEqual(Config().direction, "up")
        self.assertEqual(Config.from_dict({"direction": "auto"}).direction, "auto")
        with self.assertRaises(ValueError):
            Config.from_dict({"direction": "sideways"})
        with self.assertRaises(ValueError):
            ClockTracker(direction="sideways").configure(150, 1200, 1600, 30000, "sideways")

    def test_autofit_sequence_score(self):
        up, down, stopped = [10, 11, 12, 13], [13, 12, 11, 10], [5, 5, 5, 5]
        self.assertGreater(sequence_score(up, "up"), 0)
        self.assertLess(sequence_score(down, "up"), 0)
        self.assertGreater(sequence_score(down, "down"), 0)
        self.assertLess(sequence_score(up, "down"), 0)
        for direction in ("up", "down", "auto"):
            self.assertGreater(sequence_score(stopped, direction), 0)
        self.assertGreater(sequence_score(up, "auto"), 0)
        self.assertGreater(sequence_score(down, "auto"), 0)
        self.assertLess(sequence_score([10, 400, 20, 3000], "auto"), 0)


if __name__ == "__main__":
    unittest.main()
