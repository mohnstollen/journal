"""Volltextsuche über alle Wochendateien."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .store import JournalStore, read_text
from .weeks import IsoWeek, day_at_line, find_days


@dataclass(frozen=True)
class SearchHit:
    week: IsoWeek
    path: Path
    line: int          # 0-basiert
    column: int        # Start des Treffers in der Zeile
    length: int
    line_text: str
    day: date | None   # Tag, unter dem der Treffer steht


def build_pattern(query: str, regex: bool = False, case_sensitive: bool = False) -> re.Pattern[str]:
    flags = 0 if case_sensitive else re.IGNORECASE
    return re.compile(query if regex else re.escape(query), flags)


def search(
    store: JournalStore,
    query: str,
    *,
    regex: bool = False,
    case_sensitive: bool = False,
    limit: int = 2000,
) -> list[SearchHit]:
    """Durchsucht alle Wochen, neueste zuerst. Wirft ``re.error`` bei kaputtem Regex."""
    if not query:
        return []
    pattern = build_pattern(query, regex, case_sensitive)
    hits: list[SearchHit] = []
    for wf in reversed(store.week_files()):
        try:
            text = read_text(wf.path)
        except (OSError, UnicodeDecodeError):
            continue
        markers = None
        for i, line in enumerate(text.split("\n")):
            for m in pattern.finditer(line):
                if m.end() == m.start():
                    continue
                if markers is None:
                    markers = find_days(text)
                hits.append(SearchHit(
                    wf.week, wf.path, i, m.start(), m.end() - m.start(),
                    line.rstrip("\r"), day_at_line(markers, i),
                ))
                if len(hits) >= limit:
                    return hits
    return hits
