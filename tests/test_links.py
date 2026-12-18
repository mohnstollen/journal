from datetime import date

import pytest

from journal.core.index import JournalIndex
from journal.core.links import LinkTarget, find_links, links_to_markdown, parse_link_target, week_link
from journal.core.store import JournalStore
from journal.core.weeks import IsoWeek


@pytest.mark.parametrize("text,expected", [
    ("2025/KW12", LinkTarget(IsoWeek(2025, 12))),
    ("2025/KW12.md", LinkTarget(IsoWeek(2025, 12))),
    ("2025-KW1", LinkTarget(IsoWeek(2025, 1))),
    ("kw12 2025", LinkTarget(IsoWeek(2025, 12))),
    ("KW 12/2025", LinkTarget(IsoWeek(2025, 12))),
    (" 2026/KW53 ", LinkTarget(IsoWeek(2026, 53))),
    ("2025-03-12", LinkTarget(IsoWeek(2025, 11), date(2025, 3, 12))),
    ("12.03.2025", LinkTarget(IsoWeek(2025, 11), date(2025, 3, 12))),
    ("2027-01-01", LinkTarget(IsoWeek(2026, 53), date(2027, 1, 1))),   # Jahreswechsel
    ("2025/KW53", None),            # gibt es nicht
    ("2025-02-30", None),
    ("Urlaub", None),
])
def test_parse_link_target(text, expected):
    assert parse_link_target(text) == expected


def test_week_link():
    assert week_link(IsoWeek(2025, 3)) == "2025/KW03"
    assert parse_link_target(week_link(IsoWeek(2025, 3))) == LinkTarget(IsoWeek(2025, 3))


def test_find_links():
    found = find_links("siehe [[2025/KW12|Urlaub]] und [[2025-03-12]], nicht `[[2024/KW01]]` [[Quatsch]]")
    assert [(f.target_text, f.label, f.target is not None) for f in found] == [
        ("2025/KW12", "Urlaub", True), ("2025-03-12", None, True), ("Quatsch", None, False)]
    assert found[0].column == 6 and found[0].length == len("[[2025/KW12|Urlaub]]")


def test_links_to_markdown():
    md = links_to_markdown("A [[2025/KW12|Ur[laub]]] B [[KW12 2025]]\n`[[x]]`\n```\n[[2025/KW12]]\n```")
    lines = md.split("\n")
    # Anzeigetext mit "[" ist kein gültiger Link und bleibt stehen
    assert lines[0] == "A [[2025/KW12|Ur[laub]]] B [KW12 2025](journal:KW12%202025)"
    assert lines[1] == "`[[x]]`"
    assert lines[3] == "[[2025/KW12]]"
    assert links_to_markdown("[[2025/KW12|Urlaub]]") == "[Urlaub](journal:2025/KW12)"


def test_backlinks(tmp_path):
    def write(rel, text):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    write("2025/KW12.md", "# Monday, 17. March 2025\nUrlaub [[2025/KW12]] (Selbstlink)\n")
    write("2026/KW10.md", "# Monday, 2. March 2026\nVor einem Jahr: [[2025/KW12|Urlaub]]\n"
                          "# Tuesday, 3. March 2026\nGenauer: [[2025-03-19]]\n```\n[[2025/KW12]]\n```\n")
    write("2026/KW11.md", "# Monday, 9. March 2026\n[[KW12 2025]] und [[2024/KW01]]\n")
    index = JournalIndex(JournalStore(tmp_path))
    index.refresh()
    back = index.backlinks(IsoWeek(2025, 12))
    assert [(b.week, b.day, b.target.day) for b in back] == [
        (IsoWeek(2026, 11), date(2026, 3, 9), None),
        (IsoWeek(2026, 10), date(2026, 3, 2), None),
        (IsoWeek(2026, 10), date(2026, 3, 3), date(2025, 3, 19)),
    ]
    b = back[1]
    assert b.line_text[b.column:b.column + b.length] == "[[2025/KW12|Urlaub]]"
    assert index.backlinks(IsoWeek(2024, 1))[0].week == IsoWeek(2026, 11)
