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

Für die Rechtschreibprüfung braucht es Enchant und das deutsche
hunspell-Wörterbuch (unter Debian/Ubuntu meist schon da):

```bash
sudo apt install libenchant-2-2 hunspell-de-de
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
| An diesem Tag | Gleicher Kalendertag in allen Vorjahren, Text direkt lesbar, Klick öffnet die Woche. Datum frei wählbar oder „Tag am Cursor“. Beim Start meldet die Statusleiste, ob es Einträge gibt. Der 29. Februar erscheint nur in Schaltjahren |
| Offene Todos | Alle `- [ ]` aus allen Wochen (auch `* [ ]`, `1. [ ]`, nicht in Codeblöcken), nach Woche gruppiert, filterbar. Haken setzen = in der Datei abhaken (`[x]`). Ist die Woche offen, passiert das im Editor und lässt sich mit Strg+Z zurücknehmen |
| Tags & Personen | `#tags` und `@personen` im Text werden hervorgehoben und gesammelt. Groß-/Kleinschreibung zählt nicht (`@anna` = `@Anna`). Mehrere wählen (Strg+Klick) zeigt Tage, an denen *alle* vorkommen. **Strg+Klick auf einen Tag im Text** öffnet die Leiste mit diesem Tag. Keine Tags sind: Überschriften, E-Mail-Adressen, URL-Anker, reine Zahlen (`#3`), Inline-Code |
| Fokusmodus | **F11**: Vollbild ohne Menü, Toolbar, Leisten und Tabs, Text in einer mittigen Spalte (72 Zeichen). Typewriter-Scrolling: die Schreibzeile bleibt in der Bildschirmmitte, sobald mehr als eine halbe Seite Text darüber steht. Übrige Absätze werden abgedunkelt (Ansicht → abschaltbar). Unten rechts dezent Wortzahl und Uhrzeit. **Esc** oder F11 beendet, das vorherige Layout kommt zurück. Alle Kürzel (Strg+T, Alt+←/→ …) funktionieren weiter |
| Interne Links | `[[2025/KW12]]` verweist auf eine Woche, `[[2025-03-12]]` oder `[[12.03.2025]]` auf einen Tag, `[[2025/KW12\|Urlaub]]` mit eigenem Text. Auch `[[2025-KW12]]` und `[[KW12 2025]]` funktionieren. Beim Tippen von `[[` erscheint eine Wochenliste (sucht auch im Datum, z. B. `[[03.`). **Strg+Klick** folgt dem Link, in der Vorschau reicht ein Klick. Links auf fehlende Wochen sind rot. Folgt man so einem Link, fragt die App, ob sie die Woche anlegen soll |
| Backlinks | Leiste mit allen Stellen aus *anderen* Wochen, die auf die offene Woche oder einen ihrer Tage verweisen. Klick springt zur Stelle |
| Kalender-Heatmap | Ein Jahr im GitHub-Stil, Farbe = Wörter pro Tag. Die vier Stufen richten sich nach deinen eigenen Tagen mit Text (Viertel), nicht nach festen Wortzahlen. Tooltip mit Datum und Wortzahl, Klick springt zum Tag. Darüber: geschriebene Tage, Wörter, Durchschnitt, längste und aktuelle Schreib-Serie. Unten im Fenster quer, in einer schmalen Seitenleiste automatisch hochkant |
| Versionierung | **Datei → Versionierung (Git, nur lokal)**, einmal einschalten. Danach entsteht drei Minuten nach dem letzten Speichern und beim Beenden automatisch ein Stand, z. B. „KW51 2026: +120 Wörter“. **Ansicht → Versionen** zeigt die Stände der offenen Woche mit farbigem Vergleich zum aktuellen Text. „Wiederherstellen“ ersetzt den Text im Editor (Strg+Z macht es rückgängig). **Es wird nichts hochgeladen**: Die App enthält keinen push/pull/remote-Befehl, ein Test stellt das sicher. Ist der Ordner ein Syncthing-Ordner, kommt `/.git` in die `.stignore`, jeder Rechner führt seine eigene Geschichte. Commit-Signierung und Git-Hooks aus deiner globalen Git-Konfiguration werden für diese Commits abgeschaltet, es poppt also nie eine Passwortabfrage auf. Ausschalten lässt die bisherige Geschichte im Ordner `.git` stehen |
| Rechtschreibprüfung | Deutsch über hunspell (Enchant), falsch geschriebene Wörter bekommen eine rote Wellenlinie. Das Wort, an dem du gerade tippst, wird erst nach dem Leerzeichen geprüft. **Rechtsklick** auf ein markiertes Wort: Vorschläge, „zum Wörterbuch hinzufügen“ oder „Ignorieren (bis zum Beenden)“. Eigene Wörter landen in `.woerterbuch.txt` im Journal-Ordner und reisen so per Syncthing mit. Nicht geprüft werden Tagesüberschriften, `#tags`, `@personen`, Links, URLs, E-Mail-Adressen, Code, Abkürzungen in Großbuchstaben und Wörter wie `iPhone`. Wörterbuch umstellbar (Format → Wörterbuch: de_DE, de_AT, de_CH …). **F7** schaltet ab und an. Fehlt das Wörterbuch, bleibt der Menüpunkt grau und sagt, was zu installieren ist |
| Sicherheit | Autosave (1,5 s nach dem Tippen, beim Fensterwechsel, beim Schließen). Externe Änderungen werden erkannt: ohne eigene Änderungen wird still neu geladen, sonst erscheint eine gelbe Leiste mit „Externe Version laden“, „Meine Version speichern“ oder „Meine als Kopie sichern“. Syncthing-Konfliktdateien werden in der Statusleiste gemeldet |

## Tastenkürzel

| Kürzel | Aktion |
|---|---|
| Strg+T | Heute |
| Strg+G | Woche öffnen / anlegen |
| Alt+← / Alt+→ | Vorige / nächste Woche |
| Strg+E | Vorschau ein/aus |
| F11 / Esc | Fokusmodus ein / aus |
| F7 | Rechtschreibprüfung ein/aus |
| Strg+Shift+V | Versionen der offenen Woche |
| Strg+Shift+F | Suche |
| Strg+Shift+A | An diesem Tag |
| Strg+Shift+O | Offene Todos |
| Strg+Shift+L | Tags & Personen |
| Strg+Shift+H | Kalender-Heatmap |
| Strg+Shift+B | Backlinks |
| Strg+Shift+I | Interner Link `[[` mit Wochenliste |
| Strg+Klick auf `[[…]]` | Link folgen |
| Strg+Klick auf `#tag`/`@person` | Alle Tage mit diesem Tag |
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
  Dateiablage (`store.py`), Volltextsuche (`search.py`), Index für Todos, Tags und
  „An diesem Tag“ (`index.py`, liest nur geänderte Dateien neu), interne Links (`links.py`), lokale Versionierung (`versioning.py`), Rechtschreibung (`spelling.py`). Ließe sich auch für eine
  spätere Web-Variante wiederverwenden.
- `journal/ui/`: PySide6-Oberfläche (Hauptfenster, Tab mit Editor/Vorschau,
  Dialoge, Suchpanel).

## Stand

Umgesetzt sind alle Muss-Anforderungen sowie „Heute“, Zeitstempel, Autosave,
Gliederung, Regex-Suche, Treffer mit Kontext, die Erkennung externer
Änderungen und Konfliktdateien, „An diesem Tag“, offene Todos,
#tags/@personen, die Kalender-Heatmap mit Schreib-Serie, interne Links
mit Backlinks, der Fokusmodus, die lokale Versionierung mit Git und die
deutsche Rechtschreibprüfung. Was noch offen ist, steht in `docs/anforderungen.md`.
