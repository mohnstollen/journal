# Journal-Software – Anforderungen

Stand: 18.12.2026

## Ausgangslage

- Tagebuch in Markdown, **eine Datei pro Kalenderwoche**
- Ablage: `JAHR/KWnn.md` (z. B. `2026/KW52.md`)
- Bisher geschrieben in FeatherPad
- Reines Textformat: keine Medien, nur Hyperlinks

### Datei- und Template-Konventionen

- Tage werden über das **Datumsmuster** erkannt, nicht über die Überschriftenebene
  - Format: `# Monday, 21. December 2026` (Englisch bleibt)
  - Damit sind alte und neue Dateien kompatibel, nichts muss migriert werden
- **ISO-Kalenderwochen** korrekt berechnen
  - inkl. **KW53** (z. B. 2026: 28.12.2026–03.01.2027)
  - Wochen über den Jahreswechsel richtig zuordnen
- Jahr steckt im Ordnernamen; optional später `2026-KW52.md` unterstützen

---

## Kernfunktionen (Muss)

### Navigation
- [x] **Baumstruktur links** (Jahre → Wochen) zum schnellen Öffnen
- [x] **Tabs**: mehrere Dateien gleichzeitig offen

### Editor
- [x] **Markdown-Editor** mit Toolleiste für gängige Auszeichnungen
  (fett, kursiv, Überschriften, Listen, Checkboxen, Zitat, Code, Link, Trennlinie)
- [x] **Splitscreen** Markdown-Code | Vorschau, **umschaltbar per Shortcut**

### Suche
- [x] **Volltextsuche** über alle Dateien

### Rückschau
- [x] **Rückschaufunktion**: gezielt eine KW eines Jahres öffnen
  (z. B. „Was habe ich in KW52 2024 geschrieben?“)

### Template
- [x] **Template für eine auswählbare KW erzeugen**
  (Tagesüberschriften Montag–Sonntag mit Datum)

---

## Weitere Ideen (Kann)

### Schnell schreiben
- [x] **„Heute“-Button / Strg+T**: aktuelle KW öffnen, bei Bedarf aus Template anlegen, Cursor unter den heutigen Tag
- [x] **Zeitstempel per Shortcut** (z. B. `21:14 –`)
- [x] **Autosave**
- [x] **Fokusmodus** (ablenkungsfrei, Typewriter-Scrolling)
- [ ] **Deutsche Rechtschreibprüfung** (hunspell)

### Rückschau, erweitert
- [x] **„An diesem Tag“**: gleicher Kalendertag in den Vorjahren
- [x] **Kalender-Heatmap** (GitHub-Stil): Farbe = Textmenge pro Tag, Klick springt zum Eintrag
- [ ] **Zufälliger Eintrag** zum Stöbern
- [ ] **Nur-Lesen-Modus** für alte Wochen

### Ordnen ohne Aufwand
- [x] **#tags** und **@personen** im Text, Seitenleiste mit Filter
- [x] **Gliederung** der offenen Datei (Tage als Sprungmarken)
- [x] **Interne Links** `[[2025/KW12]]` und **Backlinks**
- [x] **Offene Todos** (`- [ ]`) aus allen Wochen gesammelt anzeigen

### Suche, erweitert
- [ ] Filter nach **Zeitraum** und **Tag**
- [x] Treffer **mit Kontext**, Klick springt zum genauen Tag
- [x] Optional **Regex**

### Daten & Sicherheit
- [x] **Externe Änderungen erkennen** (Syncthing, paralleles Bearbeiten in FeatherPad), Konfliktdateien erkennen
- [x] **Git-Versionierung** im Hintergrund – *nur lokal, ohne Push*
- [ ] Optional **Verschlüsselung** (age/gpg)

### Ausgabe
- [ ] **Jahresbuch-Export** als druckfertiges PDF (z. B. für epubli)
- [ ] **Statistik**: Wörter pro Woche, Schreib-Serie (Streak) – *Serie und Jahreszahlen sind in der Heatmap, Wörter pro Woche fehlt noch*

---

## Offene Entscheidungen

| Frage | Optionen |
|---|---|
| Plattform | ~~Desktop-App (Python + PySide6/Qt) **oder** Web-App/PWA auf dem Homeserver~~ → begonnen als **Desktop-App (PySide6)**; Kern (`journal/core`) ist Qt-frei und für eine Web-Variante wiederverwendbar |
| Nutzung unterwegs? | nur Rechner **oder** auch Handy/Tablet |
| Dateinamen | `2026/KW52.md` ist Standard; `2026-KW52.md` wird schon gelesen, Schreiben im flachen Schema ist vorbereitet (`JournalStore(flat_names=True)`), aber noch nicht einstellbar |
