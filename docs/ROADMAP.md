# Roadmap gameclock-vision

Stand: 11.12.2026, Grundlage `main` bei `bbcf460`. Die Reihenfolge ist ein
Vorschlag; Entscheidungen werden mit Datum nachgetragen.

## Ziele

- **Kurzfristig: Weihnachtsboxen Döbeln am 19.12.2026.** Die Kampfuhr von
  einem Tablet optisch lesen und der Grafik-Engine bereitstellen (#1). Der
  Einsatz ist optional und kein Produktionsblocker: Fällt die Uhr aus, läuft
  die Produktion mit Runde und Kämpferdaten aus LiveScore weiter.
- **Langfristig: sportartenübergreifende optische Erfassung von Spiel- und
  Kampfuhren.** Verschiedene Anzeigen (LED, LCD, Bildschirm), Formate und
  Zählrichtungen über dieselbe Software. Eine direkte Schnittstelle der Uhr
  hat Vorrang; die optische Erkennung bleibt die unabhängige Alternative.

Grundsatz: Die vorhandene Kette aus FFmpeg-Quelle, Browserkalibrierung,
Segmentdecoder, Tracker und HTTP-Schnittstelle wird erweitert. Es entsteht
kein paralleles Werkzeug.

## Ist-Stand (geprüft am 11.12.2026)

**Implementiert:** vierstellige Siebensegmentanzeige `MM:SS` (Rot- und
Helligkeitsmodus), perspektivische Kalibrierung im Browser, Autofit,
begrenzte Ziffernnachführung, Tracker für aufwärts zählende Uhren mit Stopp,
Reset und Korrektur, `GET /api/state`, `GET /api/time.txt`, `WS /ws`,
Rohaufzeichnung und CSV-Protokoll.

**Getestet (ausgeführt):** 15 Unittests (`test_alignment`,
`test_red_tracking`, `test_segments`), 9 Tracker-Szenarien, JavaScript-Test
der Kalibrieroberfläche: alle grün. Offline-Lauf über den echten Clip 03 mit
`kalibrierung-final.json`: 922 von 1200 Bildern lesbar (77 %); die Ausgabe
folgt von 16:49 bis 18:49 einer linear laufenden Uhr mit höchstens 1 s
Abweichung, ein Rückschritt um 1 s. Ohne Referenzzeiten ist das eine
Zeitreihe, keine Genauigkeitsmessung.

**Lücken für Döbeln** (Belege im
[Architekturaudit](architektur-und-plausibilitaetsaudit-2026-10-04.md)):

| Lücke | Wirkung | Paket |
|---|---|---|
| Nur aufwärts zählend, auch im Autofit | Countdown wird nicht übernommen | D2 |
| Fortschreibung ohne wirksame Grenze; `time.txt` ohne Qualitätshinweis | Eine nicht mehr belegte Zeit kann als gültig erscheinen | D1 |
| Keine Prüfung der Bildfrische | Eingefrorener Stream bleibt `source_connected=true` (Prag) | D1 |
| Kein Feld für Richtung, Dauer in ms, Zeitstempel der Beobachtung | Die Grafik-Engine kann ihren quellenneutralen Timer-Zustand nicht füllen | D1 |
| Genau vier Ziffern | Anzeigen wie `2:59` (drei Ziffern) nicht lesbar | D3 |
| Nur Siebensegment-Auswertung | Bildschirmschriften eines Tablets möglicherweise nicht lesbar | D4 |

## Abgrenzung

| Aufgabe | Zuständig |
|---|---|
| Kampfuhr optisch erkennen; Zeit mit Qualität, Richtung, Alter und Zeitstempel bereitstellen | gameclock-vision (#1) |
| Uhr als Grafik zeigen; eigener Adapter, keine eigene Spielzeit, veraltete und fehlende Werte ausblenden | Grafik-Engine, einziger Abnehmer der Zeit |
| Teilnehmer, Kampfplan, Runde und Pause (`period_info`), Ergebnisse | LiveScore; LiveScore führt und reicht keine Spielzeit |
| Zeitversetztes Programm | liest gameclock-vision heute nicht; kein Teil von Döbeln |
| Direkte Schnittstelle einer Timer-App | wird gesondert untersucht, sobald die App bekannt ist; optische Erkennung bleibt Rückfallebene |

## Zeitplan Döbeln

| Termin | Fixpunkt |
|---|---|
| 11.12. | Schnittstellenentwurf v1 mit der Grafik-Engine abgestimmt (Felder passen, Abruf per Polling) |
| Mo 14.12. | D1 gemergt; die Grafik-Engine kann gegen eine echte Instanz und ein Fake-Video testen. Spätester Termin für die Entscheidung über die Uhrquelle und für Tablet-Material |
| Di 15.12. | D2, D3 gemergt; Regression der Prag-Clips unverändert |
| Mi 16.12. | D4, D5: Tablet-Erkennung mit realem Smartphone-Video geprüft; D7 Bedienanleitung und Go/No-Go-Liste |
| Do 17.12. | Ende-zu-Ende-Probe mit Grafik-Engine und LiveScore (vorgeschlagen; am 18.12. ist die Grafik-Engine anderweitig gebunden) |
| Sa 19.12. | 15:00 Aufbau, 18:15 Vorkämpfe als technischer Test, ab 19:00 öffentlich |

## P1 – Döbeln (bis 17.12.)

**D1 – Ausgabevertrag v1 und sichere Ausgabe**
- Neuer Endpunkt `GET /api/v1/clock` (siehe Anhang), dokumentiert in
  `docs/API.md`. Die Grafik-Engine fragt ihn alle 250–500 ms ab.
  `/api/state`, `/api/time.txt` und `/ws` bleiben bestehen.
- `coast_ms` wird eine wirksame Grenze: Danach keine Zeit mehr als gültig,
  sondern `quality: stale` ohne Wert. Empfehlung Boxen 3000 ms.
- Bildfrische überwachen: Kommen keine neuen Bilder, wird der Zustand
  `unavailable`, auch bei bestehender Verbindung.
- Intervalle mit monotoner Uhr, Zeitstempel als Epoch-Millisekunden.
- `time.txt` gibt bei `stale`/`unavailable` `--:--` aus.
- Abnahme: Tests für Ablauf, eingefrorene Quelle, Neustart (neue
  `instance_id`), 00:00 gültig.

**D2 – Countdown im vorhandenen Tracker**
- Neuer Konfigurationswert `direction`: `up` (Vorgabe, bisheriges Verhalten),
  `down`, `auto`. Folgeerkennung, Vorhersage und Laufstatus mit Vorzeichen;
  ein Countdown wird nie unter 00:00 vorhergesagt und steht dort.
- Autofit bewertet Zeitfolgen richtungsneutral.
- Szenariotests: Start bei 3:00, Minutenwechsel 1:00 → 0:59, Stopp und
  Wiederanlauf, 00:00, Reset auf Pausenzeit und Rundenzeit, kurze
  Verdeckung, Einzelausreißer.
- Regression: Ausgaben der acht Prag-Clips vor und nach der Änderung
  vergleichen; Abweichungen müssen begründet sein.

**D3 – Format `M:SS`**
- Führende Minutenziffer darf dunkel sein und gilt dann als 0. Kleinster
  Eingriff ohne Umbau der 28 Messfelder; variable Ziffernzahl folgt mit den
  Displayprofilen (P3).

**D4 – Tablet-Anzeige**
1. App, Anzeige und Farben klären; Bildschirmaufnahme und reales
   Smartphone-Video der Tablet-Uhr beschaffen.
2. Vorhandenen Helligkeitsmodus prüfen. Siebensegment-ähnliche Schriften
   funktionieren damit voraussichtlich ohne neuen Code.
3. Nur falls nötig: Glyphenmodus im bestehenden Werkzeug
   (`recognizer: glyphs`). Ziffernvorlagen lernt der Bediener im Browser,
   indem er die angezeigte Zeit eingibt; die Erkennung vergleicht je
   Ziffernfeld mit OpenCV-Vorlagenabgleich und liefert dieselbe Lesung wie
   der Segmentdecoder. Keine neue Abhängigkeit, kein trainiertes Modell.
4. ScoreSight, Scoreboard OCR und UniversoOCR nur als Referenz für Ideen;
   Code wird nur nach Lizenzprüfung übernommen.
- Betriebshinweise: Bildschirmsperre und automatische Helligkeit am Tablet
  aus, keine Benachrichtigungen, Smartphone fest montiert, Belichtung und
  Fokus fest, Reflexionen und Moiré prüfen.

**D5 – Smartphone als Quelle**
- IRL Pro (oder opencam-srt) → MediaMTX → gameclock-vision über SRT oder
  RTSP; vorhandene Quelle und Kalibrierung, kein neuer Eingang.
- Latenz vom Tablet bis zur API einmal messen und als `ingest_latency_ms`
  konfigurierbar machen; die API sagt, ob der Wert gemessen oder nur
  angenommen ist. Ohne Angabe bleiben Latenz und `event_time_ms` unbekannt.
- MediaMTX ist gemeinsame Infrastruktur: Den Pfad für das Smartphone trägt
  ein, wer MediaMTX am Einsatzort betreibt; Abschnitte anderer Anwendungen
  bleiben unverändert.

**D6 – Testmaterial**
- `gen_testvideo.py` um Countdown-Abläufe und eine Tablet-ähnliche Anzeige
  erweitern; reale Tablet-Clips nach dem Muster von `testdata/` ablegen,
  sofern sie keine personenbezogenen Daten zeigen.

**D7 – Bedienanleitung und Go/No-Go**
- Aufbau, Start, Kalibrierung, Kontrolle, Rückfall (Uhrgrafik aus).
- Dokumentierte Grenze: Der Server hat keine Anmeldung und läuft nur im
  Produktionsnetz.
- Systemuhr des Rechners per NTP synchron, sonst sind `observed_at_ms` und
  `event_time_ms` für andere Anwendungen nicht vergleichbar.
- Go nur, wenn in der Probe gilt: kein falscher Wert als `reported`;
  veraltete Werte verschwinden nach höchstens `coast_ms`; 00:00, Stopp und
  Reset werden binnen 1,5 s übernommen.

**D8 – Ende-zu-Ende-Probe** mit Grafik-Engine und LiveScore am 17.12.
(vorgeschlagen): Fake-Video und reales Tablet-Video, Verbindungsabbruch,
eingefrorenes Bild, Neustart.

## P2 – Betrieb (nach Döbeln, Januar 2027)

- Verwaltungsbefehle (`--version`, `--status`, `--upgrade`, `--uninstall`),
  Installation als systemd-Dienst, Buildinformation in API und Oberfläche.
- Port 8090 festschreiben. Zugang: schreibende Wege (Kalibrierung,
  Einstellungen) mit Anmeldung, lesende Schnittstellen ohne Anmeldung.
- Ein Prüfbefehl, der alle Tests in einer frischen Kopie ausführt.
- Recorder mit Speicherplatzüberwachung; Konfiguration gegen vollen
  Datenträger absichern; Abhängigkeiten festschreiben.
- `AGENTS.md`/`CLAUDE.md` mit Dokumentationsregeln.
- Referenzzeiten je Bild für die Prag-Clips und Tablet-Clips; Vergleich der
  Ausgaben im Prüfbefehl.

## P3 – Sportartenübergreifend (2027)

Etappen nach dem Architekturaudit, jeweils mit Regression gegen das
vorhandene Material:

1. **Display- und Formatprofile:** Ziffernzahl, Trennzeichen, Formate wie
   `MM:SS`, `M:SS`, `SS.t` (Zehntel in der letzten Minute), mehrere Felder
   je Anzeige (Periode, Angriffszeit, Spielstand).
2. **Evidenz statt früher Entscheidung:** Segmentzustand UNKNOWN,
   Sichtbarkeit, mehrere Ziffern- und Zeitkandidaten.
3. **Primary/Recovery** im Tracker: ein falsch übernommener Zustand wird
   zuverlässig verlassen.
4. **Uhr- und Sportprofile:** Richtung, Stopp, Reset, Perioden und Pausen,
   Verlängerung; etwa Blindenfußball (2 × 20 min aufwärts), Boxen (Runden
   abwärts, Pause), Basketball (abwärts mit Zehnteln), Judo (abwärts, Golden
   Score aufwärts). Nominale Dauern sind Plausibilitätshinweise, keine
   harten Filter. Beim Boxen kann gameclock-vision Runden- und Pausendauer
   je Kampf optional aus LiveScore lesen (geplant in LiveScore #29:
   `fields.round_duration`, `fields.rest_duration` in Sekunden; fehlende
   Werte fehlen als Schlüssel; Namen noch nicht endgültig).
5. **Weitere Erkenner:** Siebensegment rot/hell (vorhanden), Glyphen
   (Bildschirme, Tafeln mit Schrift), Punktmatrix; optional Erkennung des
   Anzeigetyps mit ausdrücklichem „nicht eindeutig“.
6. **Ereignisstrom** (Server-Sent Events) als Auslöser für Abnehmer,
   zusätzlich zum Polling.
7. **Zeitversetzte Abnehmer:** `event_time_ms` je Wert, damit ein
   zeitversetztes Programm die Uhr zum passenden Bild zeigt.
8. **Mehrere Uhren** je Instanz oder Rechner, Gesundheitsstatus (`ONLINE`,
   `DEGRADED`, `STALE`, `OFFLINE`, `UNKNOWN`).
9. Paketname `tafeluhr` → `gameclock_vision` mit kompatiblem Startbefehl.

## Abgestimmt

- 11.12.2026: Die Schnittstelle ist die Produkt-API von gameclock-vision
  (`docs/API.md`), kein gemeinsamer Vertrag, solange es einen Abnehmer gibt.
  Die Grafik-Engine nennt die gelesene Version.
- 11.12.2026: Felder des Entwurfs passen zum quellenneutralen Timer-Zustand
  der Grafik-Engine; Abruf per Polling, WebSocket nicht nötig.
- 11.12.2026: LiveScore liefert Runde und Status (`period_info.number`,
  `intermission`), keine Zeit. Für Döbeln gibt es keine direkte Kopplung
  zwischen LiveScore und gameclock-vision.

## Offene Fragen

- Welche Timer-App läuft auf den Tablets, zählt sie ab- oder aufwärts,
  welches Format und welche Farben zeigt sie? Gibt es eine direkte
  Schnittstelle? Wofür ist das zweite Tablet?
- Wird die optische Uhr in Döbeln überhaupt eingesetzt? Die Grafik-Engine
  baut ihren Uhr-Adapter vor dem 19.12. nur, wenn die Quelle entschieden ist
  und D1 bis 15.12. steht; sonst nach Döbeln.
- Welcher Rechner? Döbeln braucht einen eigenen Rechner mit eigener
  Installation der Grafik-Engine.
- Auf welchem Rechner läuft MediaMTX in Döbeln, und wer trägt dort den Pfad
  für das Smartphone ein?
- Gibt es eine bewusste Videoverzögerung im Programm („TimeMachine“), und wie
  groß ist sie? Die Grafik-Engine hat heute keine; eine Verschiebung gehörte
  in ihren Leser über `event_time_ms`.
- Werden `predicted`-Werte angezeigt? Vorschlag der Grafik-Engine: `reported`
  und `predicted` (höchstens `coast_ms`) anzeigen, bei `stale` und
  `unavailable` keine Zeit. Entscheidung über die Gestaltung der Uhrgrafik.

## Anhang: Schnittstellenentwurf v1

`GET /api/v1/clock`. Abgestimmter Entwurf, noch nicht implementiert; wird
mit D1 nach `docs/API.md` übernommen.

```json
{
  "schema": "gameclock-vision.clock/1",
  "instance_id": "4f1c…",
  "seq": 18234,
  "value_ms": 167000,
  "display": "2:47",
  "direction": "down",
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
| `instance_id` | Neu bei jedem Prozessstart; ein Wechsel heißt Neustart |
| `seq` | Steigt mit jedem neuen Zustand; Leser verwerfen ältere Antworten |
| `value_ms` | Angezeigte Zeit als ganze Zahl in ms (Auflösung 1 s); `null` bei `stale` und `unavailable`. `0` ist gültig |
| `display` | Angezeigter Text wie erkannt, nur zur Diagnose; `null` ohne gültigen Wert |
| `direction` | `up`, `down` oder `unknown` |
| `running` | `true` oder `false`; `null` bei `stale`, `unavailable` oder unbekanntem Laufstatus |
| `quality` | `reported`: frisch beobachtet (≤ 0,5 s). `predicted`: kurz fortgeschrieben oder gehalten, höchstens `coast_ms`. `stale`: älter, kein Wert. `unavailable`: noch kein Wert, keine Bilder oder Quelle getrennt |
| `age_ms` | Alter der letzten bestätigten Beobachtung |
| `origin` | `optical`: optische Erkennung, keine offizielle Zeitnahme |
| `observed_at_ms` | Empfangszeit des zugrunde liegenden Bildes (Epoch-ms, NTP-synchrone Systemuhr) |
| `event_time_ms` | Geschätzte Zeit am Tablet: `observed_at_ms − ingest_latency_ms`; `null`, wenn die Latenz unbekannt ist |
| `ingest_latency_ms` | Latenz vom Tablet bis zum Empfang des Bildes; `null`, wenn nicht angegeben |
| `ingest_latency_basis` | `measured` (gemessen), `assumed` (angenommen) oder `null` (keine Angabe) |
| `last_value_ms` | Letzter gültiger Wert, nur zur Diagnose; nicht anzeigen |
| `source` | Verbindung, Bildfrische und Bildrate der Videoquelle |
