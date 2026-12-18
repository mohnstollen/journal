"""Index über alle Wochen: offene Todos, #tags/@personen, „An diesem Tag“.

Der Index merkt sich pro Datei Änderungszeit und Größe und liest bei
``refresh()`` nur geänderte Dateien neu ein.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from .links import LinkTarget, find_links
from .store import JournalStore, read_text
from .weeks import DayMarker, IsoWeek, day_at_line, find_days

# "#tag", "@Anna", "#über-mich". Nicht: Überschriften ("# Montag"),
# E-Mail-Adressen, URL-Anker ("seite#abschnitt", ".../@user"), reine Zahlen ("#3").
TAG_RE = re.compile(r"(?<![\w#@/&])([#@])(\w(?:[\w-]*\w)?)")

# "- [ ] Text", "* [ ] Text", "1. [ ] Text" (offen) bzw. "[x]" (erledigt)
TODO_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\[(?P<state>[ xX])\]\s?(?P<text>.*)$")

WORD_RE = re.compile(r"\w+")

_INLINE_CODE_RE = re.compile(r"`[^`]*`")
_LINK_TARGET_RE = re.compile(r"\]\([^)]*\)|<[a-z]+://[^>]*>|\b[a-z]+://\S+", re.IGNORECASE)


def _blank(m: re.Match[str]) -> str:
    return " " * (m.end() - m.start())


def scannable(line: str) -> str:
    """Zeile ohne Inline-Code und Link-Ziele (gleiche Länge, Spalten bleiben gültig)."""
    return _LINK_TARGET_RE.sub(_blank, _INLINE_CODE_RE.sub(_blank, line))


def find_tags(line: str) -> list[tuple[str, str, int]]:
    """[(art, name, spalte)] – art ist '#' oder '@'."""
    out = []
    for m in TAG_RE.finditer(scannable(line)):
        name = m.group(2)
        if name.replace("-", "").replace("_", "").isdigit():
            continue
        out.append((m.group(1), name, m.start()))
    return out


@dataclass(frozen=True)
class Location:
    path: Path
    week: IsoWeek | None
    line: int
    day: date | None


@dataclass(frozen=True)
class Todo(Location):
    text: str          # Text hinter der Checkbox
    line_text: str     # ganze Zeile – zum Wiederfinden beim Abhaken
    column: int        # Spalte von "[ ]"


@dataclass(frozen=True)
class TagHit(Location):
    kind: str          # '#' oder '@'
    name: str          # wie geschrieben
    column: int
    line_text: str

    @property
    def key(self) -> tuple[str, str]:
        return (self.kind, self.name.lower())


@dataclass(frozen=True)
class LinkHit(Location):
    """Ein [[Link]] in einer Datei (Location = Quelle)."""

    target_text: str
    target: LinkTarget | None   # None = ungültiges Ziel
    column: int
    length: int
    line_text: str


@dataclass
class TagSummary:
    kind: str
    key: str
    display: str       # häufigste Schreibweise
    count: int         # Anzahl Vorkommen
    days: int          # Anzahl Tage, an denen er vorkommt

    @property
    def label(self) -> str:
        return f"{self.kind}{self.display}"


@dataclass
class DayEntry:
    """Ein Tagesabschnitt (Überschrift + Text bis zur nächsten Überschrift)."""

    path: Path
    week: IsoWeek | None
    day: date | None
    line: int                       # Zeile der Überschrift (bzw. 0 bei Vorspann)
    text: str                       # Inhalt ohne Überschrift, Leerzeilen außen entfernt
    hits: list[TagHit] = field(default_factory=list)


@dataclass
class _FileIndex:
    path: Path
    week: IsoWeek | None
    stamp: tuple[int, int]
    lines: list[str]
    markers: list[DayMarker]
    todos: list[Todo]
    tags: list[TagHit]
    words: dict[date, int]
    links: list[LinkHit] = field(default_factory=list)


def _parse(path: Path, week: IsoWeek | None, stamp: tuple[int, int], text: str) -> _FileIndex:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    markers = find_days(text)
    todos: list[Todo] = []
    tags: list[TagHit] = []
    links: list[LinkHit] = []
    in_fence = False
    for i, line in enumerate(lines):
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        day = None
        m = TODO_RE.match(line)
        if m and m.group("state") == " ":
            day = day_at_line(markers, i)
            todos.append(Todo(path, week, i, day, m.group("text").strip(), line, m.start("state") - 1))
        if "[[" in line:
            src_day = day if day is not None else day_at_line(markers, i)
            for fl in find_links(line):
                links.append(LinkHit(path, week, i, src_day, fl.target_text, fl.target,
                                     fl.column, fl.length, line))
        found = find_tags(line)
        if found:
            day = day if day is not None else day_at_line(markers, i)
            for kind, name, col in found:
                tags.append(TagHit(path, week, i, day, kind, name, col, line))
    words: dict[date, int] = {}
    for i, m in enumerate(markers):
        end = markers[i + 1].line if i + 1 < len(markers) else len(lines)
        n = sum(len(WORD_RE.findall(line)) for line in lines[m.line + 1:end])
        if n:
            words[m.date] = words.get(m.date, 0) + n
    return _FileIndex(path, week, stamp, lines, markers, todos, tags, words, links)


@dataclass(frozen=True)
class YearStats:
    year: int
    days: int           # Tage mit Text
    words: int
    longest_streak: int

    @property
    def average(self) -> int:
        return round(self.words / self.days) if self.days else 0


def streaks(days: set[date], today: date) -> tuple[int, int]:
    """(aktuelle Serie, längste Serie) in Tagen. Die aktuelle Serie gilt noch,
    wenn heute noch nichts, aber gestern geschrieben wurde."""
    longest = run = 0
    prev = None
    for d in sorted(days):
        run = run + 1 if prev is not None and d - prev == timedelta(days=1) else 1
        longest = max(longest, run)
        prev = d
    current = 0
    d = today if today in days else today - timedelta(days=1)
    while d in days:
        current += 1
        d -= timedelta(days=1)
    return current, longest


def section_text(lines: list[str], start: int, end: int) -> str:
    chunk = lines[start:end]
    while chunk and not chunk[0].strip():
        chunk.pop(0)
    while chunk and not chunk[-1].strip():
        chunk.pop()
    return "\n".join(chunk)


class JournalIndex:
    def __init__(self, store: JournalStore):
        self.store = store
        self._files: dict[Path, _FileIndex] = {}

    # --- Aktualisieren -----------------------------------------------------

    def refresh(self) -> bool:
        """Liest neue/geänderte Dateien ein. True, wenn sich etwas geändert hat."""
        changed = False
        seen = set()
        for wf in self.store.week_files():
            seen.add(wf.path)
            try:
                st = wf.path.stat()
            except OSError:
                continue
            stamp = (st.st_mtime_ns, st.st_size)
            old = self._files.get(wf.path)
            if old is not None and old.stamp == stamp:
                continue
            try:
                text = read_text(wf.path)
            except (OSError, UnicodeDecodeError):
                continue
            self._files[wf.path] = _parse(wf.path, wf.week, stamp, text)
            changed = True
        for gone in set(self._files) - seen:
            del self._files[gone]
            changed = True
        return changed

    def _sorted(self) -> list[_FileIndex]:
        """Neueste Woche zuerst."""
        return sorted(self._files.values(),
                      key=lambda f: (f.week or IsoWeek(1900, 1), str(f.path)), reverse=True)

    # --- Todos -------------------------------------------------------------

    def todos(self) -> list[Todo]:
        return [t for f in self._sorted() for t in f.todos]

    # --- Tags & Personen ---------------------------------------------------

    def tag_hits(self) -> list[TagHit]:
        return [h for f in self._sorted() for h in f.tags]

    def tags(self, kind: str | None = None) -> list[TagSummary]:
        """Alle Tags (oder nur '#' bzw. '@'), häufigste zuerst. Groß-/Klein-
        schreibung wird zusammengefasst (@anna = @Anna)."""
        spellings: dict[tuple[str, str], dict[str, int]] = {}
        days: dict[tuple[str, str], set] = {}
        for h in self.tag_hits():
            if kind and h.kind != kind:
                continue
            spellings.setdefault(h.key, {}).setdefault(h.name, 0)
            spellings[h.key][h.name] += 1
            days.setdefault(h.key, set()).add((h.path, h.day))
        out = []
        for (k, key), names in spellings.items():
            display = max(names.items(), key=lambda kv: (kv[1], kv[0]))[0]
            out.append(TagSummary(k, key, display, sum(names.values()), len(days[(k, key)])))
        out.sort(key=lambda s: (-s.days, s.key))
        return out

    def days_with_tags(self, keys: set[tuple[str, str]]) -> list[DayEntry]:
        """Tage, an denen *alle* angegebenen Tags vorkommen, neueste zuerst."""
        if not keys:
            return []
        out = []
        for f in self._sorted():
            by_day: dict[date | None, list[TagHit]] = {}
            for h in f.tags:
                if h.key in keys:
                    by_day.setdefault(h.day, []).append(h)
            for day, hits in sorted(by_day.items(), key=lambda kv: kv[0] or date.min, reverse=True):
                if {h.key for h in hits} >= keys:
                    out.append(self._entry(f, day, hits))
        return out

    # --- Links ---------------------------------------------------------------

    def links(self) -> list[LinkHit]:
        return [h for f in self._sorted() for h in f.links]

    def backlinks(self, week: IsoWeek) -> list[LinkHit]:
        """Links aus *anderen* Wochen auf diese Woche (oder einen ihrer Tage),
        neueste Quelle zuerst."""
        return [h for h in self.links()
                if h.target is not None and h.target.week == week and h.week != week]

    # --- Statistik ----------------------------------------------------------

    def day_words(self) -> dict[date, int]:
        """Wörter pro Tag (nur Tage mit Text), über alle Dateien."""
        out: dict[date, int] = {}
        for f in self._files.values():
            for d, n in f.words.items():
                out[d] = out.get(d, 0) + n
        return out

    def year_stats(self, year: int, words: dict[date, int] | None = None) -> YearStats:
        words = self.day_words() if words is None else words
        days = {d for d in words if d.year == year}
        _, longest = streaks(days, date(year, 12, 31))
        return YearStats(year, len(days), sum(words[d] for d in days), longest)

    # --- Tage --------------------------------------------------------------

    def _entry(self, f: _FileIndex, day: date | None, hits: list[TagHit] | None = None) -> DayEntry:
        if day is None:
            end = f.markers[0].line if f.markers else len(f.lines)
            return DayEntry(f.path, f.week, None, 0, section_text(f.lines, 0, end), hits or [])
        for i, m in enumerate(f.markers):
            if m.date == day:
                end = f.markers[i + 1].line if i + 1 < len(f.markers) else len(f.lines)
                return DayEntry(f.path, f.week, day, m.line,
                                section_text(f.lines, m.line + 1, end), hits or [])
        raise KeyError(day)

    def day_entry(self, day: date) -> DayEntry | None:
        path = self.store.path_for(IsoWeek.of(day))
        f = self._files.get(path)
        if f is None:
            return None
        try:
            return self._entry(f, day)
        except KeyError:
            return None

    def years(self) -> list[int]:
        return sorted({f.week.year for f in self._files.values() if f.week})

    def on_this_day(self, day: date, include_empty: bool = False) -> list[DayEntry]:
        """Gleicher Kalendertag in den Vorjahren, neuestes Jahr zuerst.
        Der 29. Februar erscheint nur in Schaltjahren."""
        years = self.years()
        if not years:
            return []
        out = []
        for year in range(day.year - 1, years[0] - 2, -1):
            try:
                d = day.replace(year=year)
            except ValueError:
                continue
            entry = self.day_entry(d)
            if entry is not None and (include_empty or entry.text.strip()):
                out.append(entry)
        return out
