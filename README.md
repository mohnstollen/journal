# Journal

Wochen-Tagebuch in Markdown: **eine Datei pro ISO-Kalenderwoche**, abgelegt als
`JAHR/KWnn.md` (z. B. `2026/KW52.md`). Desktop-App mit Python + PySide6 (Qt).

Die Dateien bleiben reines Markdown. Du kannst sie weiter mit FeatherPad bearbeiten
und per Syncthing synchronisieren, die App merkt solche Änderungen.

## Installation

```bash
python3 -m venv ~/.local/share/journal-venv
~/.local/share/journal-venv/bin/pip install .
```

Starten:

```bash
~/.local/share/journal-venv/bin/journal ~/Dokumente/Tagebuch
```

Ohne Ordnerangabe fragt die App beim ersten Start nach dem Journal-Ordner und
merkt ihn sich. Für das Startmenü `journal.desktop` nach
`~/.local/share/applications/` kopieren und `Exec=` auf den Pfad oben anpassen.

Ohne Installation, direkt aus dem Repo: `python -m journal ORDNER`.

## Dateiformat

```markdown
# Monday, 21. December 2026

21:14 – Text …

# Tuesday, 22. December 2026
```

- Tage werden am **Datumsmuster** erkannt, nicht an der Überschriftenebene
  (`#`, `##`, … oder ganz ohne). Alte Dateien funktionieren ohne Migration.
- Wochen sind **ISO-Wochen**, das Jahr im Ordner ist das ISO-Jahr. Beispiel:
  der 01.01.2027 gehört zu `2026/KW53.md` (28.12.2026–03.01.2027),
  der 30.12.2024 zu `2025/KW01.md`.
- Neue Dateien heißen `KW01` … `KW53` (zweistellig). Beim Lesen werden auch `KW1.md`
  und das flache Schema `2026-KW52.md` erkannt.
- Gespeichert wird UTF-8 mit `\n`, atomar (erst Temp-Datei, dann umbenennen).

## Funktionen

| Bereich | Was |
|---|---|
| Navigation | Baum links (Jahre → Wochen), Tabs, Gliederung der offenen Woche (Tage als Sprungmarken) |
| Editor | Markdown-Hervorhebung, Toolleiste, Listen/Checkboxen werden bei Enter fortgesetzt |
| Vorschau | Splitscreen Markdown \| Vorschau, umschaltbar |
| Suche | Volltextsuche über alle Wochen, Treffer mit Tag und Kontext, optional Regex und Groß-/Kleinschreibung |
| Rückschau | Beliebige KW eines Jahres öffnen (Zahlen oder Kalender), vor/zurück wochenweise |
| Template | Woche aus Template anlegen (Montag–Sonntag mit Datum), vorhandene Dateien werden nie überschrieben |
| Heute | Aktuelle Woche öffnen bzw. anlegen, Cursor ans Ende des heutigen Tages. Fehlt die Tagesüberschrift, wird sie an der richtigen Stelle eingefügt |
| Sicherheit | Autosave (1,5 s nach dem Tippen, beim Fensterwechsel, beim Schließen). Externe Änderungen werden erkannt: ohne eigene Änderungen wird still neu geladen, sonst erscheint eine gelbe Leiste mit „Externe Version laden“, „Meine Version speichern“ oder „Meine als Kopie sichern“. Syncthing-Konfliktdateien werden in der Statusleiste gemeldet |

## Tastenkürzel

| Kürzel | Aktion |
|---|---|
| Strg+T | Heute |
| Strg+G | Woche öffnen / anlegen |
| Alt+← / Alt+→ | Vorige / nächste Woche |
| Strg+E | Vorschau ein/aus |
| Strg+Shift+F | Suche |
| Strg+S | Speichern (passiert sonst automatisch) |
| Strg+W | Tab schließen |
| Strg+Shift+T | Zeitstempel `21:14 – ` |
| Strg+B / Strg+I | Fett / Kursiv (nochmal = entfernen) |
| Strg+H | Überschrift: `#` → `##` → `###` → keine |
| Strg+Shift+8 / 7 | Aufzählung / nummerierte Liste |
| Strg+Shift+C | Checkbox `- [ ]` |
| Strg+Shift+Q | Zitat |
| Strg+Shift+K | Code (mehrzeilig → Codeblock) |
| Strg+K | Link |
| Strg+Shift+- | Trennlinie |
| F5 | Ordner neu einlesen |

## Entwicklung

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
QT_QPA_PLATFORM=offscreen .venv/bin/pytest
```

Aufbau:

- `journal/core/`: ohne Qt. ISO-Wochen, Tagesüberschriften, Template (`weeks.py`),
  Dateiablage (`store.py`), Volltextsuche (`search.py`). Ließe sich auch für eine
  spätere Web-Variante wiederverwenden.
- `journal/ui/`: PySide6-Oberfläche (Hauptfenster, Tab mit Editor/Vorschau,
  Dialoge, Suchpanel).

## Stand

Umgesetzt sind alle Muss-Anforderungen sowie „Heute“, Zeitstempel, Autosave,
Gliederung, Regex-Suche, Treffer mit Kontext und die Erkennung externer
Änderungen und Konfliktdateien. Offen sind die übrigen Kann-Ideen, z. B.
„An diesem Tag“, Heatmap, #tags/@personen-Filter, offene Todos, Fokusmodus,
Rechtschreibprüfung, Git im Hintergrund und der PDF-Export.
