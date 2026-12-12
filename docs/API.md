# Schnittstelle

gameclock-vision stellt die erkannte Uhrzeit über HTTP bereit. Für Grafiksysteme und andere Anwendungen ist **`GET /api/v1/clock`** die vorgesehene Schnittstelle. Die älteren Ausgaben `/api/state`, `/api/time.txt` und `/ws` bleiben bestehen.

Der Server hat keine Anmeldung. Er gehört in ein abgeschlossenes Produktionsnetz; `--host 127.0.0.1` beschränkt den Zugriff auf den eigenen Rechner.

## `GET /api/v1/clock`

Schema `gameclock-vision.clock/1`. Abnehmer fragen den Endpunkt alle 250–500 ms ab. Die Antwort wird nicht zwischengespeichert (`Cache-Control: no-store`) und darf auch aus Browsern anderer Herkunft gelesen werden (`Access-Control-Allow-Origin: *`).

```json
{
  "schema": "gameclock-vision.clock/1",
  "instance_id": "0c5e6f2a9b1d4e7f8a3b2c1d0e9f8a7b",
  "seq": 18234,
  "value_ms": 167000,
  "display": "02:47",
  "direction": "up",
  "running": true,
  "quality": "reported",
  "age_ms": 80,
  "resolution_ms": 1000,
  "origin": "optical",
  "observed_at_ms": 1797770000123,
  "event_time_ms": 1797769999323,
  "ingest_latency_ms": 800,
  "ingest_latency_basis": "measured",
  "last_value_ms": 167000,
  "source": {"connected": true, "last_frame_age_ms": 95, "fps": 10.0}
}
```

| Feld | Bedeutung |
|---|---|
| `schema` | Immer `gameclock-vision.clock/1` für diese Version |
| `instance_id` | Neu bei jedem Prozessstart. Ein Wechsel bedeutet Neustart; `seq` beginnt dann neu |
| `seq` | Steigt mit jedem neuen Zustand. Gleiche `seq` bedeutet gleicher Zustand. Abnehmer verwerfen Antworten mit kleinerer `seq` derselben `instance_id` |
| `value_ms` | Angezeigte Zeit als ganze Zahl in Millisekunden, Auflösung 1 s. `null` bei `stale` und `unavailable`. `0` ist ein gültiger Wert |
| `display` | Zeit als Text im eingestellten Format der Anzeige (`MM:SS` oder `M:SS`, etwa `02:47` oder `2:47`). Nur zur Diagnose; `null` ohne gültigen Wert |
| `direction` | `up` oder `down` wie eingestellt; bei `direction: auto` die erkannte Richtung, vorher `unknown` |
| `running` | `true` oder `false`; `null` bei `stale` und `unavailable`. Ein Countdown steht bei `0` immer (`false`) |
| `quality` | Siehe unten |
| `age_ms` | Alter der letzten bestätigten Lesung der Anzeige zum Abfragezeitpunkt; `null`, solange keine vorliegt |
| `resolution_ms` | Auflösung von `value_ms`, immer `1000` |
| `origin` | `optical`: optische Erkennung, keine offizielle Zeitnahme |
| `observed_at_ms` | Empfangszeit des Bildes, zu dem `value_ms` gehört, als Epoch-Millisekunden der Systemuhr; `null` vor dem ersten Bild |
| `event_time_ms` | Geschätzter Zeitpunkt an der Anzeige: `observed_at_ms − ingest_latency_ms`; `null`, wenn die Latenz nicht angegeben ist |
| `ingest_latency_ms` | Latenz von der Anzeige bis zum Empfang des Bildes in ms; `null`, wenn nicht angegeben |
| `ingest_latency_basis` | `measured` (gemessen), `assumed` (angenommen) oder `null` (keine Angabe) |
| `last_value_ms` | Letzter gültiger Wert seit Prozessstart. Nur zur Diagnose, nicht anzeigen |
| `source.connected` | Videoquelle verbunden |
| `source.last_frame_age_ms` | Alter des letzten empfangenen Bildes zum Abfragezeitpunkt; `null` vor dem ersten Bild |
| `source.fps` | Gemessene Analysebildrate; `0.0`, wenn keine Bilder mehr ankommen |

### Qualität

Die Regeln werden zum Abfragezeitpunkt in dieser Reihenfolge geprüft:

| `quality` | Bedingung | Wert |
|---|---|---|
| `unavailable` | Quelle getrennt, seit `frame_timeout_ms` kein neues Bild (eingefrorener Stream), noch kein Wert übernommen oder Tracker zurückgesetzt | kein Wert |
| `stale` | Letzte bestätigte Lesung älter als `coast_ms` | kein Wert |
| `reported` | Die Anzeige zeigt den ausgegebenen Wert, bestätigt vor höchstens 500 ms | Wert |
| `predicted` | Wert ist fortgeschrieben (Anzeige kurz verdeckt oder unlesbar) oder gehalten (letzte Bestätigung älter als 500 ms), höchstens `coast_ms` lang | Wert |

Nach Ablauf von `coast_ms` schreibt gameclock-vision keine Zeit mehr fort. Ein neuer Wert erscheint erst, wenn die Anzeige wieder gelesen und bestätigt wird.

Bei laufender Uhr ist `predicted` auch im Normalbetrieb häufig: Nach jedem Sekundenwechsel zeigt die Ausgabe den neuen Wert schon, bevor die Anzeige ihn bestätigt hat (etwa 0,2 s bei 10 Bildern pro Sekunde). Bei 10 Bildern pro Sekunde sind das 2 von 10 Bildern jeder laufenden Sekunde, auch wenn die Anzeige frei sichtbar ist.

### Regeln für Abnehmer

- Zeit bei `reported` und `predicted` zeigen. Wer nur `reported` zeigt, lässt eine laufende Uhr jede Sekunde kurz verschwinden. Bei `stale` und `unavailable` keine Zeit zeigen, auch nicht `last_value_ms`.
- Keine eigene Spielzeit aus `value_ms` hochrechnen, die länger als bis zur nächsten Abfrage gilt.
- `instance_id` und `seq` beachten: Bei neuer `instance_id` den gespeicherten Zustand verwerfen.
- Unbekannte Felder ignorieren. Neue Felder können ohne neue Schemaversion hinzukommen. Geänderte Bedeutungen oder entfernte Felder bekommen ein neues Schema (`gameclock-vision.clock/2`) unter einem neuen Pfad; `/api/v1/clock` bleibt dann vorerst bestehen.
- `observed_at_ms` und `event_time_ms` stammen von der Systemuhr des Rechners. Sie sind nur mit anderen Rechnern vergleichbar, wenn alle per NTP synchronisiert sind.

## Einstellungen für die Ausgabe

Die Werte stehen in der Konfigurationsdatei (`--config`, Vorgabe `tafeluhr.json`) und lassen sich mit `POST /api/config` ändern.

| Schlüssel | Vorgabe | Bedeutung |
|---|---|---|
| `direction` | `up` | Zählrichtung: `up`, `down` (Countdown) oder `auto`. Ein Wechsel setzt den Tracker zurück |
| `time_format` | `MM:SS` | Anzeigeformat: `MM:SS` (vier Ziffern) oder `M:SS` (die führende Minutenziffer darf ganz dunkel sein und gilt dann als 0) |
| `coast_ms` | 30000 | Höchstdauer der Fortschreibung ohne bestätigte Lesung; danach `stale`. Empfehlung für Boxen: 3000 |
| `frame_timeout_ms` | 2000 | Ohne neues Bild so lange: `unavailable`. Erlaubt 200–60000 |
| `ingest_latency_ms` | `null` | Latenz von der Anzeige bis zum Empfang in ms, 0–10000 |
| `ingest_latency_basis` | `null` | `measured` oder `assumed`. Ist eine Latenz ohne Grundlage eingetragen, gilt `assumed` |

```sh
curl -s -X POST http://HOST:8090/api/config \
  -H 'Content-Type: application/json' \
  -d '{"direction": "down", "coast_ms": 3000, "ingest_latency_ms": 800, "ingest_latency_basis": "measured"}'
```

## Bestehende Ausgaben

| Schnittstelle | Verhalten |
|---|---|
| `GET /api/state` | Unverändert, zusätzlich `quality` (wie oben), `last_frame_age_ms` und `direction`. Bei `source: stale` sind `time` und `seconds` jetzt `null` |
| `GET /api/time.txt` | Zeit im eingestellten Format (`MM:SS` oder `M:SS`) bei `reported` und `predicted`, sonst `--:--` |
| `WS /ws` | Inhalt wie `/api/state`, bei Änderung sofort, sonst etwa alle 0,5 s |

## Prüfen ohne Kamera

Ein echter Clip aus `testdata/` dient als Quelle in Endlosschleife. Die Konfiguration wird kopiert, weil der Server Änderungen in die Datei schreibt.

```sh
git lfs pull --include="testdata/videos/03-late-running-minute-change.mkv"
cp testdata/calibrations/kalibrierung-final.json /tmp/gcv-test.json
.venv/bin/python -m tafeluhr --source testdata/videos/03-late-running-minute-change.mkv \
  --loop --size 1920x1080 --config /tmp/gcv-test.json --port 8090
curl -s http://127.0.0.1:8090/api/v1/clock
```

Der Clip zeigt eine aufwärts laufende Uhr von etwa 16:49 bis 18:49 und beginnt dann von vorn. Nach wenigen Sekunden liefert der Endpunkt `quality: reported`. Ein eingefrorener Stream lässt sich nachstellen, indem der FFmpeg-Prozess angehalten wird (`kill -STOP PID`, weiter mit `kill -CONT PID`): Nach `frame_timeout_ms` meldet der Endpunkt `unavailable`.

Für einen Countdown erzeugt `tools/gen_testvideo.py` ein Tablet-Video mit Boxablauf (Runde 3:00, Stopp, 00:00, Pause 1:00, Reset, Runde 2; etwa 4:35 min) und schreibt die passende Kalibrierung mit:

```sh
.venv/bin/python tools/gen_testvideo.py --out /tmp/boxen.mp4 --scenario boxing --display tablet
.venv/bin/python -m tafeluhr --source /tmp/boxen.mp4 --loop --config /tmp/boxen_config.json --port 8090
```
