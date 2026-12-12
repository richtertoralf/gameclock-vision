# Bedienanleitung: Kampfuhr vom Tablet

Entwurf für den Einsatz beim Boxen (Weihnachtsboxen Döbeln, 19.12.2026;
Probe am 17.12.). Grundlage ist `main` ab `624d091`. Abschnitte, die von noch
offenen Punkten abhängen, sind mit **offen** markiert; Platzhalter stehen in
spitzen Klammern.

Die konkreten Werte für `<RECHNER>`, `<MEDIAMTX>` und `<PFAD>` gehören nicht
in dieses öffentliche Repository, sondern in die Einsatzunterlagen vor Ort.

## Worum es geht

gameclock-vision liest die Kampfuhr optisch vom Bildschirm eines Tablets und
stellt sie der Grafik-Engine bereit. Die Uhr ist **optional**: Fällt sie aus,
blendet die Grafik-Engine die Uhrgrafik aus, und die Produktion läuft mit
Runde und Kämpferdaten aus LiveScore weiter. Die gelesene Zeit ist keine
offizielle Zeitnahme (`origin: optical`).

```
Tablet (Timer-App)
  → Smartphone-Kamera (z. B. IRL Pro, SRT)
  → MediaMTX (<MEDIAMTX>, Pfad <PFAD>)
  → gameclock-vision auf <RECHNER>, Port 8090
  → Grafik-Engine (fragt GET /api/v1/clock alle 250–500 ms ab)
```

Schnittstelle und Qualitätsregeln: [`docs/API.md`](API.md).

## Bekannte Grenzen

- **Keine Anmeldung.** Jeder im Netz kann Kalibrierung und Einstellungen
  ändern. Den Server nur im Produktionsnetz betreiben; läuft die
  Grafik-Engine auf demselben Rechner, mit `--host 127.0.0.1` starten.
- **Reset mit Verzögerung.** Ein neuer Wert nach einem Reset (etwa Pause
  1:00 → Runde 3:00) erscheint erst nach seiner Bestätigung, etwa 1,2 s
  später.
- **Stopp während einer Verdeckung.** Stoppt die Uhr, während die Anzeige
  verdeckt oder unlesbar ist, zählt die Ausgabe noch etwa 1,2 s weiter und
  springt dann auf den Haltewert zurück.
- **Richtung muss stimmen.** Ist die Zählrichtung falsch eingestellt, läuft
  die Ausgabe nicht mit und wird nach `coast_ms` ungültig.
- **Helle Ziffern auf dunklem Grund.** Der Farbmodus „Hellster Farbkanal“
  wertet leuchtende Segmente aus; rote, grüne und weiße Ziffern gelten dabei
  als gleich hell. Dunkle Ziffern auf hellem Grund liest die vorhandene
  Erkennung nicht; dann in der App eine dunkle Darstellung wählen.
  **Offen** bis zum Test mit der echten App (D4, #6).
- **Spiegelungen.** Spiegelt sich eine Leuchte auf der dunklen Zehnerminute,
  kann die Lesung ausfallen, besonders bei roten Ziffern im Modus
  „Helligkeit“ (#18). Es entsteht keine falsche Zeit, die Uhr wird nach
  `coast_ms` ausgeblendet.
- **Latenz.** Bis zur Messung (D5, #7) bleibt `ingest_latency_ms` leer;
  `event_time_ms` ist dann `null`.
- **Aufzeichnung ohne Speicherüberwachung.** `--record` schreibt ohne
  Begrenzung; freien Speicherplatz vorher prüfen.

## Vorbereitung (vor dem Einsatztag)

**Rechner `<RECHNER>`** (**offen**)

1. Installation nach [README](../README.md#installation), danach auf den
   aktuellen Stand bringen und prüfen:
   ```bash
   cd gameclock-vision
   git pull
   ./setup.sh
   .venv/bin/python -B -m unittest tools.test_alignment tools.test_red_tracking tools.test_segments tools.test_clock_api tools.test_countdown tools.test_time_format tools.test_gen_testvideo
   .venv/bin/python -B tools/test_tracker.py
   ```
2. Systemuhr per NTP synchron halten, sonst sind `observed_at_ms` und
   `event_time_ms` nicht mit anderen Anwendungen vergleichbar:
   ```bash
   timedatectl   # erwartet: "System clock synchronized: yes"
   ```
3. Arbeitsordner außerhalb des Repositorys anlegen; dort liegen
   Konfiguration, Protokoll und Aufzeichnung:
   ```bash
   mkdir -p ~/gcv-einsatz/aufnahmen
   df -h ~/gcv-einsatz   # mindestens einige GB frei
   ```
4. Ohne Kamera üben, wie in [`docs/API.md`](API.md#prüfen-ohne-kamera)
   beschrieben (synthetischer Boxen-Countdown auf einer Tablet-Anzeige).

**Tablet**

- Bildschirmsperre und automatische Helligkeit aus, Helligkeit fest und hoch.
- Benachrichtigungen aus („Nicht stören“), Netzteil angeschlossen.
- In der Timer-App eine Darstellung mit hellen Ziffern auf dunklem Grund
  wählen, falls möglich. Ein Farbwechsel, etwa rote Ziffern in den letzten
  Sekunden oder in der Pause, ist mit „Hellster Farbkanal“ abgedeckt.
- Tablet so aufstellen, dass sich keine Hallenleuchte und kein Scheinwerfer
  auf dem Bildschirm spiegelt; im Bild des Smartphones prüfen.
- Timer-App, Format und Farben: **offen** (D4, #6).

**Smartphone als Kamera**

- Fest montiert (Stativ oder Klemme), nicht in der Hand.
- Belichtung und Fokus fest einstellen (in der Kamera-App sperren), Netzteil
  angeschlossen, Bildschirmsperre aus.
- So ausrichten, dass Hände beim Bedienen des Tablets die Ziffern möglichst
  nicht verdecken, und dass kein Hallenlicht auf dem Tablet spiegelt.
- Moiré prüfen: Zeigen sich Streifenmuster auf den Ziffern, Abstand oder
  Winkel leicht ändern.
- Stream über SRT an MediaMTX, Pfad `<PFAD>`. Den Pfad trägt ein, wer
  MediaMTX am Einsatzort betreibt; Abschnitte anderer Anwendungen bleiben
  unverändert. **Offen** (D5, #7).

## Start am Einsatztag

1. Prüfen, ob der Stream des Smartphones bei MediaMTX ankommt:
   ```bash
   ffprobe -v error -show_entries stream=width,height,avg_frame_rate \
     'srt://<MEDIAMTX>:8890?streamid=read:<PFAD>'
   ```
2. gameclock-vision starten:
   ```bash
   cd gameclock-vision
   .venv/bin/python -m tafeluhr \
     --source 'srt://<MEDIAMTX>:8890?streamid=read:<PFAD>' \
     --config ~/gcv-einsatz/boxen.json \
     --log ~/gcv-einsatz/lesungen.csv \
     --record ~/gcv-einsatz/aufnahmen
   ```
   Die Konfigurationsdatei entsteht beim ersten Speichern. `--record` öffnet
   eine zweite Verbindung zum Stream und kann entfallen, wenn das Netz knapp
   ist.
3. Oberfläche im Browser öffnen: `http://<RECHNER>:8090/`. Oben muss
   „Stream verbunden“ stehen.

Bricht der Stream ab, verbindet sich gameclock-vision selbst neu (Wartezeit
zwischen den Versuchen 1 bis 10 s). Ein Neustart des Programms ist dafür
nicht nötig. Die Bildgröße wird nur beim Start ermittelt: Ändert sich die
Auflösung des Smartphone-Streams, gameclock-vision neu starten.

## Kalibrierung

Vor dem ersten Kampf und nach jeder Bewegung von Smartphone oder Tablet. Die
Einstellungen werden sofort in `~/gcv-einsatz/boxen.json` gespeichert.

1. **Einstellungen unter „3. Feintuning“:**

   | Feld | Wert für Boxen |
   |---|---|
   | Farbmodus | Hellster Farbkanal (Tablet mit hellen oder farbigen Ziffern auf dunklem Grund); Helligkeit nur bei weißen Ziffern auf farbigem Grund; Rot nur für rote LED-Anzeigen |
   | Anzeigeformat | M:SS (führende Ziffer darf dunkel sein) |
   | Zählrichtung | Abwärts (Countdown); Automatisch erkennen, falls die App nach 0:00 aufwärts weiterzählt |
   | Max. Vorhersage ohne Lesung (s) | 3 |

   Die übrigen Werte bleiben auf der Vorgabe.
2. **„1. Uhrbereich markieren“:** Ein Viereck um die Zeitanzeige ziehen. Das
   Viereck umfasst **vier** Ziffernpositionen: links neben der Minutenziffer
   liegt die dunkle Position der Zehnerminute. Keine anderen Anzeigen der App
   (Runde, Namen) einschließen.
3. **„Automatisch ausrichten“** bei laufender Uhr starten; wechselnde Ziffern
   helfen bei der Ausrichtung.
4. **„2. Ziffern ausrichten“:** Im Debug-Bild prüfen, ob die Messfelder auf
   den Segmenten liegen. Die erste Ziffernposition muss auf der dunklen
   Fläche links der Minutenziffer liegen; bei Bedarf mit „Ziffer 1 Position“
   verschieben. Diese Fläche muss dunkel bleiben; liegt dort eine
   Spiegelung, Tablet oder Smartphone leicht drehen.
5. **Kontrolle:** Uhr starten, stoppen, bis 0:00 laufen lassen und
   zurücksetzen. Die Oberfläche muss jeweils binnen etwa 1,5 s den Wert des
   Tablets zeigen, mit „Tafel gelesen“ und dem richtigen Laufstatus. Wechselt
   die App die Farbe (Rundenende, Pause), auch diese Phasen prüfen.
6. **Sicherung:** Nach erfolgreicher Kontrolle die Konfiguration kopieren:
   ```bash
   cp ~/gcv-einsatz/boxen.json ~/gcv-einsatz/boxen-geprueft.json
   ```

## Kontrolle während des Einsatzes

| Anzeige in der Oberfläche | Bedeutung | Grafik-Engine |
|---|---|---|
| „Tafel gelesen“ (grün) | Wert frisch gelesen (`reported`) | zeigt die Uhr |
| „Vorhersage“ (gelb) | Wert fortgeschrieben (`predicted`), höchstens `coast_ms`. Bei laufender Uhr nach jedem Sekundenwechsel kurz normal (etwa 0,2 s); länger, wenn die Anzeige verdeckt oder unlesbar ist | zeigt die Uhr |
| „veraltet“ (rot), Uhr `--:--` | Länger als `coast_ms` keine Lesung (`stale`) | blendet die Uhr aus |
| „keine Lesung“ | Seit dem Start noch kein Wert | blendet die Uhr aus |
| „Stream getrennt“ oder „keine Bilder seit N s“ | Keine Bilder vom Smartphone (`unavailable`) | blendet die Uhr aus |

Was tun:

- **„Vorhersage“ länger als 1 s oder „veraltet“, ohne dass etwas verdeckt:** Fokus,
  Spiegelungen und Moiré prüfen; „Automatisch ausrichten“ erneut starten.
- **Smartphone oder Tablet verschoben:** In der nächsten Pause neu
  kalibrieren („Neu aufziehen“). Bis dahin die Uhrgrafik ausblenden.
- **Falscher Wert mit „Tafel gelesen“:** Sofort Rückfall (Uhrgrafik aus),
  dann „Uhr-Tracker zurücksetzen“ und die Kalibrierung prüfen.
- **„Stream getrennt“ länger als 15 s:** Smartphone, WLAN und MediaMTX
  prüfen.

Zustand ohne Browser abfragen:

```bash
curl -s http://<RECHNER>:8090/api/v1/clock
```

## Rückfall

In der Grafik-Engine die Uhrgrafik ausblenden. Die Produktion läuft mit Runde
und Kämpferdaten aus LiveScore weiter. gameclock-vision kann weiterlaufen,
damit Protokoll und Aufzeichnung vollständig bleiben.

Rückfall, wenn

- ein falscher Wert als „Tafel gelesen“ erscheint,
- die Uhr während einer laufenden Runde wiederholt „veraltet“ wird,
- der Stream nicht innerhalb einer Pause wiederhergestellt ist.

**Neustart von gameclock-vision:** mit Strg+C beenden und mit demselben Befehl
neu starten. Die Kalibrierung bleibt erhalten. Die API meldet eine neue
`instance_id`; die Grafik-Engine erkennt daran den Neustart.

## Nach dem Einsatz

- gameclock-vision mit Strg+C beenden.
- `lesungen.csv` und `aufnahmen/` für die Auswertung sichern. Aufnahmen
  können Personen zeigen: Vor einer Weitergabe oder Ablage in `testdata/`
  prüfen, ob personenbezogene Daten zu sehen sind.

## Go/No-Go für die Probe am 17.12.

Die Probe läuft mit Grafik-Engine und LiveScore, zuerst mit dem
synthetischen Boxen-Countdown, dann mit Tablet und Smartphone. Eine Person
bedient das Tablet, eine zweite vergleicht Oberfläche und Grafik mit dem
Tablet und notiert Abweichungen mit Uhrzeit. `--log` und `--record` laufen
mit; sie dienen zur Nachprüfung.

**Go nur, wenn alle Punkte erfüllt sind.** Sonst bleibt die Uhrgrafik in
Döbeln aus.

| Nr. | Prüfung | Durchführung | Erfüllt, wenn |
|---|---|---|---|
| 1 | Zeitbasis | `timedatectl` auf `<RECHNER>` | „System clock synchronized: yes“ |
| 2 | Stream | gameclock-vision starten | „Stream verbunden“, etwa 10 fps |
| 3 | Rundenstart | Runde 3:00 starten | binnen 1,5 s „läuft“ und richtiger Wert mit „Tafel gelesen“ |
| 4 | Stopp und Wiederanlauf | Uhr anhalten, nach 10 s weiterlaufen lassen | „steht“ bzw. „läuft“ binnen 1,5 s, Wert wie am Tablet |
| 5 | Rundenende | Uhr bis 0:00 laufen lassen | 0:00 und „steht“ binnen 1,5 s; keine Zeit unter 0:00 |
| 6 | Reset | Pause 1:00 und danach Runde 3:00 setzen | neuer Wert binnen 1,5 s |
| 7 | Kurze Verdeckung | Hand 1 s vor die Ziffern | Uhr zählt weiter („Vorhersage“), kein Sprung |
| 8 | Lange Verdeckung | Hand 5 s vor die Ziffern | spätestens nach 3 s (`coast_ms`) „veraltet“ und Uhrgrafik aus; nach dem Freigeben binnen 1,5 s wieder richtig |
| 9 | Eingefrorenes Bild | Stream in der Smartphone-App pausieren | nach etwa 2 s „keine Bilder seit …“ oder „Stream getrennt“, Uhrgrafik aus |
| 10 | Verbindungsabbruch | WLAN des Smartphones kurz trennen | Uhrgrafik aus; nach dem Wiederverbinden binnen 15 s wieder richtige Werte |
| 11 | Neustart | gameclock-vision beenden und neu starten | neue `instance_id`, Kalibrierung erhalten, Grafik zeigt nach der ersten Lesung wieder die Uhr |
| 12 | Ganzer Kampf | drei Runden mit Pausen, wie im Einsatz | **kein falscher Wert als „Tafel gelesen“** (Abgleich mit den Notizen und der Aufzeichnung) |
| 13 | Grafik | während 3 bis 12 | Grafik zeigt denselben Wert wie die Oberfläche und blendet bei `--:--` aus |

Werte mit „Vorhersage“ fallen nicht unter Punkt 12; ihre Abweichungen werden
notiert und nach der Probe bewertet.
