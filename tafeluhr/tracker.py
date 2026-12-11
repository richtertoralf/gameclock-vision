"""Uhr-Tracker: macht aus wackeligen Einzellesungen eine saubere Spieluhr.

Zwei Stufen:
  1. "kurz-stabil": Ein Wert gilt als gesehen, wenn er stable_ms lang
     (ca. 2 Frames) durchgehend gelesen wurde. Filtert Einzelfehler.
  2. Übernahme als Tafelwert (s = Zählrichtung, +1 aufwärts, -1 Countdown):
     * Wert = bisheriger + s                 -> sofort, Uhr läuft.
     * Wert = Vorgänger + s in einer sauberen Sekundenfolge (zwei kurz-stabile
       Werte im Sekundenabstand)              -> Übernahme auch bei Sprung.
       So wird eine bereits laufende Uhr beim Start und nach Korrekturen
       binnen ~1-2 s erkannt.
     * Wert steht correct_ms lang still      -> Übernahme (Reset, Korrektur
       bei stehender Uhr, Startwert).
  Gleicher Wert länger als stop_ms -> Uhr steht.
  Keine gültige Lesung -> Weiterzählen ab letztem Sekundenwechsel bis coast_ms.
  Eine laufende Uhr zählt auch weiter, solange die Tafel einen unbestätigten
  anderen Wert zeigt (Fehllesung oder noch nicht bestätigte Korrektur).
  Danach gibt es keine Zeit mehr (source=stale, time=None), bis die Tafel
  wieder gelesen wird.

Zählrichtung: "up" (Vorgabe), "down" (Countdown) oder "auto". Ein Countdown
wird nie unter 00:00 vorhergesagt und steht bei 00:00. Bei "auto" legt die
erste bestätigte laufende Folge die Richtung fest; eine bestätigte Folge in
die andere Richtung (etwa Golden Score nach Ablauf) wechselt sie.
"""
from __future__ import annotations

from dataclasses import dataclass

DIRECTIONS = ("up", "down", "auto")


def to_seconds(text: str) -> int:
    return int(text[:2]) * 60 + int(text[2:])


def fmt(sec: int, time_format: str = "MM:SS") -> str:
    sec = max(0, min(sec, 99 * 60 + 59))
    if time_format == "M:SS":
        return f"{sec // 60}:{sec % 60:02d}"
    return f"{sec // 60:02d}:{sec % 60:02d}"


@dataclass
class ClockState:
    time: str | None = None
    seconds: int | None = None
    running: bool = False
    source: str = "none"       # board | predicted | stale | none
    raw: str | None = None     # letzte Rohlesung "MM:SS" (oder None)
    confidence: float = 0.0
    last_board_age_ms: int | None = None
    ts: float = 0.0
    direction: str = "unknown"  # up | down | unknown


class ClockTracker:
    def __init__(self, stable_ms=150, correct_ms=1200, stop_ms=1600, coast_ms=30000,
                 direction="up"):
        self.mode = direction
        self.configure(stable_ms, correct_ms, stop_ms, coast_ms, direction)
        self.reset()

    def configure(self, stable_ms, correct_ms, stop_ms, coast_ms, direction=None):
        self.stable = stable_ms / 1000
        self.correct = correct_ms / 1000
        self.stop = stop_ms / 1000
        self.coast = coast_ms / 1000
        if direction is not None:
            if direction not in DIRECTIONS:
                raise ValueError(f"direction muss eine von {DIRECTIONS} sein")
            if direction != self.mode:
                # Bisherige Folgen passen nicht zur neuen Richtung.
                self.mode = direction
                self.reset()

    @property
    def direction(self) -> str:
        return {1: "up", -1: "down"}.get(self.sign, "unknown")

    def reset(self):
        # +1 aufwärts, -1 Countdown, None = bei "auto" noch nicht erkannt
        self.sign: int | None = {"up": 1, "down": -1}.get(self.mode)
        self.observed: int | None = None     # übernommener Tafelwert
        self.observed_since: float = 0.0     # seit wann die Tafel ihn zeigt
        self.last_valid_t: float | None = None
        self.running = False
        self.anchor_v: int | None = None
        self.anchor_t: float = 0.0
        self.run_v: int | None = None        # aktuelle Leseserie (gleicher Wert)
        self.run_t0: float = 0.0
        self.run_last: float = -1e9
        self.recent: dict[int, list[float]] = {}  # abweichende Lesungen (v -> Zeiten)
        self.last_read_t: float = -1e9
        self.last_update_t: float | None = None
        self.dt = 0.1                        # Frame-Abstand (gelernt)
        self.short: list[tuple[int, float]] = []   # kurz-stabile Werte (v, Startzeit)
        self.last_conf = 0.0
        self.last_raw: str | None = None

    def update(self, t: float, text: str | None, confidence: float = 1.0) -> ClockState:
        if self.last_update_t is not None and 0 < t - self.last_update_t < 1:
            self.dt = 0.9 * self.dt + 0.1 * (t - self.last_update_t)
        self.last_update_t = t
        self.last_raw = f"{text[:2]}:{text[2:]}" if text else None
        if text is not None:
            v = to_seconds(text)
            self.last_conf = confidence
            self.last_read_t = t
            # Leseserie: Einzelne abweichende Frames (auch mehrere verschiedene)
            # unterbrechen sie nicht. Ein neuer Wert startet eine Serie, sobald er
            # zweimal binnen 0.5 s gelesen wurde – mit dem Zeitpunkt der ersten
            # Lesung (wichtig für den exakten Sekundenwechsel).
            for k in list(self.recent):
                self.recent[k] = [x for x in self.recent[k] if t - x <= 0.5]
                if not self.recent[k]:
                    del self.recent[k]
            if self.run_v is None or t - self.run_last > 0.5:
                self.run_v, self.run_t0, self.recent = v, t, {}
            elif v != self.run_v:
                self.recent.setdefault(v, []).append(t)
                if len(self.recent[v]) >= 2:
                    self.run_v, self.run_t0 = v, self.recent[v][0]
                    self.recent = {}
            if v == self.run_v:
                self.run_last = t
                dur = t - self.run_t0
                if dur >= self.stable and (not self.short or self.short[-1][0] != v
                                           or self.run_t0 - self.short[-1][1] > 3):
                    self.short.append((v, self.run_t0))
                    del self.short[:-6]
                self._consider(t, v, dur)
                if v == self.observed and dur >= self.stable:
                    self.last_valid_t = t
                if (self.running and self.observed is not None and v == self.observed
                        and t - self.observed_since >= self.stop):
                    self.running = False
        return self.state(t)

    def _accept(self, v: int, since: float, running: bool):
        self.observed, self.observed_since = v, since
        # Ein Countdown steht bei 00:00.
        self.running = running and not (self.sign == -1 and v == 0)
        self.anchor_v, self.anchor_t = v, since

    def _consider(self, t: float, v: int, dur: float):
        if dur < self.stable or v == self.observed or not self.short or self.short[-1][0] != v:
            return
        since = self.short[-1][1]
        if self.observed is not None:
            if self.sign is not None and v == self.observed + self.sign:
                self._accept(v, since, True)
                return
            if self.sign is None and abs(v - self.observed) == 1:
                # "auto", Richtung noch offen: der erste Sekundenschritt legt sie fest.
                self.sign = v - self.observed
                self._accept(v, since, True)
                return
        # Bestätigte laufende Folge, auch bei 1–2 verdeckten Sekunden.
        # Gilt unabhängig vom bisherigen Wert: korrigiert auch entgegen der
        # Zählrichtung, ohne dass eine laufende Uhr correct_ms auf demselben
        # Wert stehen muss. Bei "auto" in beide Richtungen.
        if len(self.short) >= 2:
            pv, pt = self.short[-2]
            for sign in ((1, -1) if self.mode == "auto" else (self.sign,)):
                step = (v - pv) * sign
                if 1 <= step <= 3 and step - 0.4 <= since - pt <= step + 0.6:
                    self.sign = sign
                    self._accept(v, since, True)
                    return
        if dur >= self.correct:
            self._accept(v, since, False)

    def state(self, t: float) -> ClockState:
        st = ClockState(ts=t, raw=self.last_raw, confidence=round(self.last_conf, 3),
                        direction=self.direction)
        if self.observed is None:
            return st
        age = None if self.last_valid_t is None else t - self.last_valid_t
        st.last_board_age_ms = None if age is None else int(age * 1000)
        fresh = age is not None and age <= 0.5
        # Aktuell sichtbarer Tafelwert: nur wenn der letzte Frame lesbar war
        # und zur Serie gehörte (sonst: verdeckt oder neuer Wert im Anflug).
        latest = (self.last_read_t == self.last_update_t
                  and t - self.last_read_t <= 1.5 * self.dt)
        current = self.run_v if latest and self.run_last == self.last_read_t else None
        # +0.02 s: Rundungstoleranz; der echte Wechsel lag ohnehin bis zu 1 Frame früher
        pred = None
        if self.anchor_v is not None and self.sign is not None:
            pred = self.anchor_v + self.sign * int(t - self.anchor_t + 0.02)
            if self.sign < 0:
                pred = max(0, pred)   # Countdown nie unter 00:00
        if self.running and pred is not None and current != self.observed:
            # Laufende Uhr, aber die Tafel zeigt den bestätigten Wert nicht:
            # unlesbar, schon der nächste Wert, oder ein unbestätigter anderer
            # Wert (Fehllesung, etwa eine Hand vor dem Bildschirm, oder eine
            # Korrektur) -> ab letztem Sekundenwechsel weiterzählen. Den
            # bestätigten Wert zu halten, ließe die Ausgabe zurückspringen.
            # Eine Korrektur wird erst nach Bestätigung (Folge oder correct_ms)
            # übernommen.
            sec = pred
        else:
            # Tafel zeigt den bestätigten Wert -> genau den anzeigen (kein
            # Vorlaufen, kein Zurückspringen, wenn die Uhr angehalten wird)
            sec = self.observed
        if age is not None and age > self.coast:
            # Wirksame Grenze: keine fortgeschriebene Zeit mehr als Ausgabe.
            st.source = "stale"
            return st
        st.seconds, st.time, st.running = sec, fmt(sec), self.running
        if self.sign == -1 and sec == 0:
            st.running = False        # Countdown steht bei 00:00
        if not fresh:
            st.source = "predicted"
        elif current == self.observed:
            st.source = "board"
        else:
            st.source = "predicted"
        return st
