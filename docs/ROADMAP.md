# Roadmap gameclock-vision

Stand: 11.12.2026, Grundlage `main` bei `40381b7` (nach D1, D2, D3, D6 und
dem Tracker-Fix). Die Reihenfolge ist ein Vorschlag; Entscheidungen werden
mit Datum nachgetragen.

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

## Ist-Stand (geprüft am 11.12.2026 auf `40381b7`)

**Implementiert:** vierstellige Siebensegmentanzeige im Format `MM:SS` oder
`M:SS` mit dunkler führender Ziffer (Rot- und Helligkeitsmodus),
perspektivische Kalibrierung im Browser, Autofit, begrenzte
Ziffernnachführung, Tracker für aufwärts zählende Uhren und Countdowns
(`direction`: `up`, `down`, `auto`) mit Stopp, Reset und Korrektur.
Ausgabevertrag `GET /api/v1/clock` mit Qualität, Alter, Zeitstempeln und
Bildfrische ([`docs/API.md`](API.md)); `GET /api/state`, `GET /api/time.txt`,
`WS /ws`, Rohaufzeichnung und CSV-Protokoll. Synthetische Testvideos für
Fußball und Boxen-Countdown, als LED-Tafel oder Tablet-Anzeige.

**Getestet (ausgeführt):** 69 Unittests in sieben Modulen, 9
Tracker-Szenarien, JavaScript-Test der Kalibrieroberfläche: alle grün. Die
Ausgaben der acht Prag-Clips wurden vor und nach jedem Schritt verglichen;
jede Abweichung ist in #11 bis #15 begründet. Clip 03 mit
`kalibrierung-final.json`: 922 von 1200 Bildern lesbar (77 %); die Ausgabe
folgt von 16:52 bis 18:49 einer linear laufenden Uhr, 15 Bilder weichen um
1 s ab, kein Rückschritt. Ohne Referenzzeiten ist das eine Zeitreihe, keine
Genauigkeitsmessung. Synthetischer Boxen-Countdown auf einer Tablet-Anzeige
(Runde 40 s, Pause 20 s, mit Referenzzeiten): 87 % der Bilder exakt im
Helligkeitsmodus, 94 % im Modus „Hellster Farbkanal“ (#18; Runde 3:00,
Pause 1:00: 91 % und 98 %); Abweichungen über 1 s nur kurz nach einem Reset.

**Nicht geprüft:** Countdown und `M:SS` an einer echten Anzeige,
Tablet-Erkennung mit realem Material, Smartphone-Strecke über MediaMTX,
Latenz.

**Bekannte Grenzen:**
- Ein Reset erscheint erst nach seiner Bestätigung, etwa 1,2 s später.
- Stoppt die Uhr, während die Anzeige verdeckt oder unlesbar ist, zählt die
  Ausgabe bis zur Bestätigung des Haltewerts weiter (etwa 1,2 s) und springt
  dann zurück (Prag-Clip 06: ein Rückschritt um 2 s).
- Bei falsch eingestellter Richtung läuft die Ausgabe nicht mit und wird nach
  `coast_ms` veraltet.
- Die synthetische LED-Tafel wird im Rotmodus deutlich schlechter gelesen als
  die echten Aufnahmen; das betrifft den Decoder, nicht den Generator.

**Lücken für Döbeln** (festgestellt am 11.12.2026 vor D1; Belege im
[Architekturaudit](architektur-und-plausibilitaetsaudit-2026-10-04.md)):

| Lücke | Wirkung | Paket | Stand |
|---|---|---|---|
| Nur aufwärts zählend, auch im Autofit | Countdown wird nicht übernommen | D2 | erledigt (#12) |
| Fortschreibung ohne wirksame Grenze; `time.txt` ohne Qualitätshinweis | Eine nicht mehr belegte Zeit kann als gültig erscheinen | D1 | erledigt (#11) |
| Keine Prüfung der Bildfrische | Eingefrorener Stream bleibt `source_connected=true` (Prag) | D1 | erledigt (#11) |
| Kein Feld für Richtung, Dauer in ms, Zeitstempel der Beobachtung | Die Grafik-Engine kann ihren quellenneutralen Timer-Zustand nicht füllen | D1 | erledigt (#11) |
| Genau vier Ziffern | Anzeigen wie `2:59` (drei Ziffern) nicht lesbar | D3 | erledigt für `M:SS` (#13); variable Ziffernzahl in P3 |
| Nur Siebensegment-Auswertung | Bildschirmschriften eines Tablets möglicherweise nicht lesbar | D4 | offen, Tablet-Material fehlt |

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
| 11.12. | Schnittstellenentwurf v1 mit der Grafik-Engine abgestimmt (Felder passen, Abruf per Polling). Erledigt; außerdem D1, D2, D3, D6 und Tracker-Fix gemergt (#11 bis #15) |
| Mo 14.12. | D1 gemergt (erledigt am 11.12.); die Grafik-Engine kann gegen eine echte Instanz und ein Fake-Video testen. Spätester Termin für Tablet-Material; die Uhrquelle ist seit 12.12. entschieden |
| Di 15.12. | D2, D3 gemergt (erledigt am 11.12.); Abweichungen der Prag-Clips begründet |
| Mi 16.12. | D4, D5: Tablet-Erkennung mit realem Smartphone-Video geprüft; D7 Bedienanleitung und Go/No-Go-Liste |
| Do 17.12. | Ende-zu-Ende-Probe mit Grafik-Engine und LiveScore (vorgeschlagen; am 18.12. ist die Grafik-Engine anderweitig gebunden) |
| Sa 19.12. | 15:00 Aufbau, 18:15 Vorkämpfe als technischer Test, ab 19:00 öffentlich |

## P1 – Döbeln (bis 17.12.)

**D1 – Ausgabevertrag v1 und sichere Ausgabe** (erledigt, #11)
- Neuer Endpunkt `GET /api/v1/clock`, dokumentiert in
  [`docs/API.md`](API.md). Die Grafik-Engine fragt ihn alle 250–500 ms ab.
  `/api/state`, `/api/time.txt` und `/ws` bleiben bestehen.
- `coast_ms` wird eine wirksame Grenze: Danach keine Zeit mehr als gültig,
  sondern `quality: stale` ohne Wert. Empfehlung Boxen 3000 ms.
- Bildfrische überwachen: Kommen keine neuen Bilder, wird der Zustand
  `unavailable`, auch bei bestehender Verbindung.
- Intervalle mit monotoner Uhr, Zeitstempel als Epoch-Millisekunden.
- `time.txt` gibt bei `stale`/`unavailable` `--:--` aus.
- Abnahme: Tests für Ablauf, eingefrorene Quelle, Neustart (neue
  `instance_id`), 00:00 gültig.

**D2 – Countdown im vorhandenen Tracker** (erledigt, #12)
- Neuer Konfigurationswert `direction`: `up` (Vorgabe, bisheriges Verhalten),
  `down`, `auto`. Folgeerkennung, Vorhersage und Laufstatus mit Vorzeichen;
  ein Countdown wird nie unter 00:00 vorhergesagt und steht dort.
- Autofit bewertet Zeitfolgen richtungsneutral.
- Szenariotests: Start bei 3:00, Minutenwechsel 1:00 → 0:59, Stopp und
  Wiederanlauf, 00:00, Reset auf Pausenzeit und Rundenzeit, kurze
  Verdeckung, Einzelausreißer.
- Regression: Ausgaben der acht Prag-Clips vor und nach der Änderung
  vergleichen; Abweichungen müssen begründet sein.

**D3 – Format `M:SS`** (erledigt, #13)
- Führende Minutenziffer darf dunkel sein und gilt dann als 0. Kleinster
  Eingriff ohne Umbau der 28 Messfelder; variable Ziffernzahl folgt mit den
  Displayprofilen (P3).

**Tracker-Fix** (erledigt, #15): Zeigt die Anzeige kurz einen unbestätigten
anderen Wert (Fehllesung oder noch nicht bestätigte Korrektur), zählt eine
laufende Uhr weiter, statt auf einen alten Wert zurückzuspringen.

**D4 – Tablet-Anzeige** (offen; Tablet-Material fehlt)
1. App, Anzeige und Farben klären; Bildschirmaufnahme und reales
   Smartphone-Video der Tablet-Uhr beschaffen. Reale Tablet-Clips aus D6
   gehören hierher.
2. Vorhandenen Segmentdecoder mit dem Farbmodus „Hellster Farbkanal“
   prüfen (#18). Siebensegment-ähnliche Schriften funktionieren damit
   voraussichtlich ohne weiteren Code. Der Modus liest auch rote Ziffern
   und Farbwechsel, etwa rote Ziffern in den letzten Sekunden. Im
   Helligkeitsmodus fiel die Lesung dort aus, wenn eine Spiegelung auf der
   dunklen Zehnerminute lag. Für die echte App zeigt das erst reales
   Material.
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

**D5 – Smartphone als Quelle** (offen; Rechner und MediaMTX-Pfad fehlen)
- IRL Pro (oder opencam-srt) → MediaMTX → gameclock-vision über SRT oder
  RTSP; vorhandene Quelle und Kalibrierung, kein neuer Eingang.
- Latenz vom Tablet bis zur API einmal messen und als `ingest_latency_ms`
  mit `ingest_latency_basis: measured` eintragen. Die Einstellung gibt es
  seit D1; ohne Angabe bleiben Latenz und `event_time_ms` unbekannt.
- MediaMTX ist gemeinsame Infrastruktur: Den Pfad für das Smartphone trägt
  ein, wer MediaMTX am Einsatzort betreibt; Abschnitte anderer Anwendungen
  bleiben unverändert.

**D6 – Testmaterial** (synthetischer Teil erledigt, #14)
- `gen_testvideo.py` erzeugt einen Boxen-Countdown (Runde, Pause, Stopp,
  Reset, `0:00`) als LED-Tafel oder Tablet-Anzeige, mit Referenzzeiten und
  passender Kalibrierung.
- Reale Tablet-Clips nach dem Muster von `testdata/` ablegen, sofern sie
  keine personenbezogenen Daten zeigen; weitergeführt unter D4.

**D7 – Bedienanleitung und Go/No-Go** (Entwurf in [`docs/BEDIENUNG.md`](BEDIENUNG.md); Platzhalter für Rechner, MediaMTX und Tablet-App offen)
- Aufbau, Start, Kalibrierung, Kontrolle, Rückfall (Uhrgrafik aus).
- Einstellungen für Boxen: `direction: down` (oder `auto`),
  `time_format: M:SS`, `coast_ms: 3000`. Das Messfeld schließt die dunkle
  führende Ziffer ein.
- Verdeckungen der Anzeige, etwa durch eine Hand am Tablet, so gering wie
  möglich halten; ohne Lesung schreibt der Tracker höchstens `coast_ms` fort.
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
- 12.12.2026: In Döbeln wird die Kampfuhr optisch vom Tablet gelesen, als
  optionale Quelle. Ob die Uhr im Programm erscheint, entscheidet die
  Go/No-Go-Liste nach der Probe am 17.12. ([`docs/BEDIENUNG.md`](BEDIENUNG.md)).
  Die Grafik-Engine baut dafür ihren Uhr-Adapter.

## Offene Fragen

- Welche Timer-App läuft auf den Tablets, zählt sie ab- oder aufwärts,
  welches Format und welche Farben zeigt sie? Gibt es eine direkte
  Schnittstelle? Wofür ist das zweite Tablet?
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
  Befund vom 12.12.2026: Bei laufender Uhr ist der Wert nach jedem
  Sekundenwechsel etwa 0,2 s `predicted`. Wer nur `reported` zeigt, lässt die
  Uhr jede Sekunde kurz verschwinden; `docs/API.md` sagt deshalb, beide zu
  zeigen.

## Anhang: Schnittstelle v1

Der mit der Grafik-Engine abgestimmte Entwurf ist mit D1 umgesetzt.
Maßgeblich sind `GET /api/v1/clock` mit `schema: gameclock-vision.clock/1`
und [`docs/API.md`](API.md): Felder, Qualitätsregeln, Einstellungen und ein
Prüfweg ohne Kamera.
