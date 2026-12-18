from datetime import date
from pathlib import Path

import pytest

from journal.core.weeks import (
    IsoWeek, day_at_line, day_heading, find_days, parse_day_heading,
    week_from_path, week_relpath, week_template, weeks_in_year,
)


def test_weeks_in_year():
    assert weeks_in_year(2026) == 53
    assert weeks_in_year(2025) == 52
    assert weeks_in_year(2020) == 53
    assert weeks_in_year(2027) == 52


def test_kw53_2026_spans_new_year():
    w = IsoWeek(2026, 53)
    assert w.monday == date(2026, 12, 28)
    assert w.sunday == date(2027, 1, 3)
    assert IsoWeek.of(date(2027, 1, 1)) == w
    assert IsoWeek.of(date(2027, 1, 4)) == IsoWeek(2027, 1)
    assert w.range_text() == "28.12.2026 – 03.01.2027"


def test_week_one_starting_in_previous_year():
    # 30.12.2024 ist ein Montag und gehört zu KW01/2025
    assert IsoWeek.of(date(2024, 12, 30)) == IsoWeek(2025, 1)
    assert IsoWeek(2025, 1).monday == date(2024, 12, 30)


def test_invalid_week():
    with pytest.raises(ValueError):
        IsoWeek(2025, 53)
    with pytest.raises(ValueError):
        IsoWeek(2026, 0)


def test_next_previous_across_years():
    assert IsoWeek(2026, 52).next() == IsoWeek(2026, 53)
    assert IsoWeek(2026, 53).next() == IsoWeek(2027, 1)
    assert IsoWeek(2027, 1).previous() == IsoWeek(2026, 53)


def test_day_heading_format():
    assert day_heading(date(2026, 12, 21)) == "# Monday, 21. December 2026"
    assert day_heading(date(2027, 1, 1), 2) == "## Friday, 1. January 2027"


@pytest.mark.parametrize("line,expected", [
    ("# Monday, 21. December 2026", date(2026, 12, 21)),
    ("## Monday, 21. December 2026", date(2026, 12, 21)),
    ("### Friday, 01. January 2027  ", date(2027, 1, 1)),
    ("Monday, 21. December 2026", date(2026, 12, 21)),
    ("# monday, 21. december 2026", date(2026, 12, 21)),
    ("# Mon, 21. Dec 2026", date(2026, 12, 21)),
    ("# Monday, 21 December 2026", date(2026, 12, 21)),
    ("# Monday, 31. February 2026", None),
    ("# Heute war Monday, 21. December 2026", None),
    ("# Monday, 21. December 2026 – Urlaub", None),
    ("Einfach Text", None),
])
def test_parse_day_heading(line, expected):
    assert parse_day_heading(line) == expected


def test_template_roundtrip():
    w = IsoWeek(2026, 53)
    text = week_template(w)
    days = find_days(text)
    assert [m.date for m in days] == w.days()
    assert text.startswith("# Monday, 28. December 2026\n")
    assert "# Sunday, 3. January 2027" in text


def test_day_at_line():
    text = "Vorwort\n# Monday, 21. December 2026\nA\n## Tuesday, 22. December 2026\nB\n"
    markers = find_days(text)
    assert day_at_line(markers, 0) is None
    assert day_at_line(markers, 2) == date(2026, 12, 21)
    assert day_at_line(markers, 4) == date(2026, 12, 22)


def test_paths():
    w = IsoWeek(2026, 52)
    assert week_relpath(w) == Path("2026/KW52.md")
    assert week_relpath(w, flat=True) == Path("2026-KW52.md")
    assert week_relpath(IsoWeek(2027, 1)) == Path("2027/KW01.md")
    assert week_from_path(Path("/x/2026/KW52.md")) == w
    assert week_from_path(Path("/x/2027/KW1.md")) == IsoWeek(2027, 1)
    assert week_from_path(Path("/x/2026-KW52.md")) == w
    assert week_from_path(Path("/x/notes/KW52.md")) is None
    assert week_from_path(Path("/x/2025/KW53.md")) is None
