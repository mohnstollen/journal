"""Interne Links: ``[[2025/KW12]]``, ``[[2025-03-12]]``, ``[[2025/KW12|Urlaub]]``.

Erlaubte Ziele:
- Woche: ``2025/KW12``, ``2025/KW12.md``, ``2025-KW12``, ``KW12 2025``, ``KW12/2025``
- Tag:   ``2025-03-12`` oder ``12.03.2025`` (springt zur Tagesüberschrift)
Hinter ``|`` steht optional ein Anzeigetext.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from .weeks import IsoWeek

LINK_RE = re.compile(r"\[\[(?P<target>[^\[\]\n|]+?)(?:\|(?P<label>[^\[\]\n]*))?\]\]")

_WEEK_RES = (
    re.compile(r"(?P<y>\d{4})\s*[/-]\s*KW\s*(?P<w>\d{1,2})(?:\.md)?", re.IGNORECASE),
    re.compile(r"KW\s*(?P<w>\d{1,2})\s*[ /-]\s*(?P<y>\d{4})", re.IGNORECASE),
)
_ISO_DATE_RE = re.compile(r"(?P<y>\d{4})-(?P<m>\d{1,2})-(?P<d>\d{1,2})")
_DE_DATE_RE = re.compile(r"(?P<d>\d{1,2})\.(?P<m>\d{1,2})\.(?P<y>\d{4})")
_INLINE_CODE_RE = re.compile(r"`[^`]*`")


@dataclass(frozen=True)
class LinkTarget:
    week: IsoWeek
    day: date | None = None

    def __str__(self) -> str:
        return f"{self.day:%d.%m.%Y} ({self.week})" if self.day else str(self.week)


def parse_link_target(text: str) -> LinkTarget | None:
    """Wochen- oder Tagesziel, oder None wenn ungültig (z. B. KW53 in 2025)."""
    t = text.strip()
    try:
        for rx in _WEEK_RES:
            m = rx.fullmatch(t)
            if m:
                return LinkTarget(IsoWeek(int(m["y"]), int(m["w"])))
        for rx in (_ISO_DATE_RE, _DE_DATE_RE):
            m = rx.fullmatch(t)
            if m:
                d = date(int(m["y"]), int(m["m"]), int(m["d"]))
                return LinkTarget(IsoWeek.of(d), d)
    except ValueError:
        return None
    return None


def week_link(week: IsoWeek) -> str:
    """Kanonische Schreibweise eines Wochenlinks: '2025/KW12'."""
    return f"{week.year}/{week.label}"


@dataclass(frozen=True)
class FoundLink:
    target_text: str
    label: str | None
    column: int
    length: int
    target: LinkTarget | None


def find_links(line: str) -> list[FoundLink]:
    """Alle [[…]] einer Zeile, außer in Inline-Code."""
    blanked = _INLINE_CODE_RE.sub(lambda m: " " * len(m.group(0)), line)
    out = []
    for m in LINK_RE.finditer(blanked):
        target = m["target"]
        out.append(FoundLink(target.strip(), m["label"], m.start(), m.end() - m.start(),
                             parse_link_target(target)))
    return out


def links_to_markdown(text: str, scheme: str = "journal") -> str:
    """Für die Vorschau: [[ziel|text]] -> [text](journal:ziel). Codeblöcke bleiben unberührt."""
    from urllib.parse import quote

    out = []
    in_fence = False
    for line in text.split("\n"):
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
        if not in_fence and "[[" in line:
            parts = re.split(r"(`[^`]*`)", line)
            for i in range(0, len(parts), 2):
                parts[i] = LINK_RE.sub(
                    lambda m: "[{}]({}:{})".format(
                        (m["label"] or m["target"]).strip().replace("[", "\\[").replace("]", "\\]"),
                        scheme, quote(m["target"].strip(), safe="/-.")),
                    parts[i])
            line = "".join(parts)
        out.append(line)
    return "\n".join(out)
