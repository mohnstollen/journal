"""ISO-Kalenderwochen, Tagesüberschriften und Dateipfade.

Alles hier ist bewusst unabhängig von Qt und von der System-Locale:
Wochentags- und Monatsnamen sind fest englisch, damit alte und neue
Dateien identisch aussehen – egal auf welchem Rechner geschrieben wird.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

WEEKDAYS = (
    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
)
MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)

# Erkennt Tage über das Datumsmuster, egal welche Überschriftenebene
# (oder ob überhaupt eine Überschrift): "# Monday, 21. December 2026",
# "## Monday, 1. January 2027", "### Mon, 01. Dec 2026" usw.
DAY_HEADING_RE = re.compile(
    r"^\s{0,3}(?P<hashes>#{1,6})?\s*"
    r"(?P<weekday>(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*),?\s+"
    r"(?P<day>\d{1,2})\.?\s+"
    r"(?P<month>(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*)\.?\s+"
    r"(?P<year>\d{4})\s*$",
    re.IGNORECASE,
)

# Dateinamen: "2026/KW52.md" (Standard) oder "2026-KW52.md" (optional)
WEEK_FILE_RE = re.compile(r"^KW(?P<week>\d{1,2})\.md$", re.IGNORECASE)
WEEK_FILE_FLAT_RE = re.compile(r"^(?P<year>\d{4})-KW(?P<week>\d{1,2})\.md$", re.IGNORECASE)


@dataclass(frozen=True, order=True)
class IsoWeek:
    """Eine ISO-Kalenderwoche. ``year`` ist das ISO-Jahr, nicht das Kalenderjahr.

    Beispiel: 01.01.2027 liegt in KW53 von 2026 -> IsoWeek(2026, 53).
    """

    year: int
    week: int

    def __post_init__(self) -> None:
        if not 1 <= self.week <= weeks_in_year(self.year):
            raise ValueError(
                f"KW{self.week} existiert in {self.year} nicht "
                f"(max. KW{weeks_in_year(self.year)})"
            )

    @classmethod
    def of(cls, d: date) -> "IsoWeek":
        iso = d.isocalendar()
        return cls(iso[0], iso[1])

    @classmethod
    def today(cls) -> "IsoWeek":
        return cls.of(date.today())

    @property
    def monday(self) -> date:
        return date.fromisocalendar(self.year, self.week, 1)

    @property
    def sunday(self) -> date:
        return date.fromisocalendar(self.year, self.week, 7)

    def days(self) -> list[date]:
        start = self.monday
        return [start + timedelta(days=i) for i in range(7)]

    def next(self) -> "IsoWeek":
        return IsoWeek.of(self.monday + timedelta(days=7))

    def previous(self) -> "IsoWeek":
        return IsoWeek.of(self.monday - timedelta(days=7))

    @property
    def label(self) -> str:
        return f"KW{self.week:02d}"

    def __str__(self) -> str:
        return f"{self.label} {self.year}"

    def range_text(self) -> str:
        """z. B. '28.12.2026 – 03.01.2027'"""
        return f"{self.monday:%d.%m.%Y} – {self.sunday:%d.%m.%Y}"


def weeks_in_year(year: int) -> int:
    """52 oder 53. Der 28.12. liegt immer in der letzten ISO-Woche des Jahres."""
    return date(year, 12, 28).isocalendar()[1]


def day_heading(d: date, level: int = 1) -> str:
    """'# Monday, 21. December 2026'"""
    return f"{'#' * level} {WEEKDAYS[d.weekday()]}, {d.day}. {MONTHS[d.month - 1]} {d.year}"


def parse_day_heading(line: str) -> date | None:
    """Liefert das Datum, wenn die Zeile eine Tagesüberschrift ist, sonst None."""
    m = DAY_HEADING_RE.match(line)
    if not m:
        return None
    month_prefix = m.group("month")[:3].lower()
    month = next(i for i, name in enumerate(MONTHS, 1) if name[:3].lower() == month_prefix)
    try:
        return date(int(m.group("year")), month, int(m.group("day")))
    except ValueError:
        return None


@dataclass(frozen=True)
class DayMarker:
    """Position einer Tagesüberschrift in einem Text (0-basierte Zeile)."""

    date: date
    line: int
    text: str


def find_days(text: str) -> list[DayMarker]:
    markers = []
    for i, line in enumerate(text.split("\n")):
        d = parse_day_heading(line)
        if d is not None:
            markers.append(DayMarker(d, i, line.strip()))
    return markers


def day_at_line(markers: list[DayMarker], line: int) -> date | None:
    """Zu welchem Tag gehört eine Zeile? (letzte Tagesüberschrift davor)"""
    current = None
    for m in markers:
        if m.line > line:
            break
        current = m.date
    return current


def week_template(week: IsoWeek, level: int = 1) -> str:
    """Leeres Wochen-Template: Montag bis Sonntag mit Datum."""
    blocks = [day_heading(d, level) + "\n\n\n" for d in week.days()]
    return "\n".join(blocks).rstrip("\n") + "\n"


def week_relpath(week: IsoWeek, flat: bool = False) -> Path:
    if flat:
        return Path(f"{week.year}-{week.label}.md")
    return Path(str(week.year)) / f"{week.label}.md"


def week_from_path(path: Path) -> IsoWeek | None:
    """Erkennt die Woche aus '…/2026/KW52.md' oder '…/2026-KW52.md'."""
    name = path.name
    try:
        m = WEEK_FILE_FLAT_RE.match(name)
        if m:
            return IsoWeek(int(m.group("year")), int(m.group("week")))
        m = WEEK_FILE_RE.match(name)
        if m and path.parent.name.isdigit() and len(path.parent.name) == 4:
            return IsoWeek(int(path.parent.name), int(m.group("week")))
    except ValueError:
        return None
    return None
