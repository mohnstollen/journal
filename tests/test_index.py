from datetime import date, timedelta

import pytest

from journal.core.index import JournalIndex, find_tags
from journal.core.store import JournalStore
from journal.core.weeks import IsoWeek


@pytest.mark.parametrize("line,expected", [
    ("Kaffee mit @Anna und #arbeit", [("@", "Anna"), ("#", "arbeit")]),
    ("# Monday, 21. December 2026", []),
    ("## Überschrift", []),
    ("#über-mich und #self_care.", [("#", "über-mich"), ("#", "self_care")]),
    ("#tag- am Satzende", [("#", "tag")]),
    ("mail an anna@example.org", []),
    ("siehe https://example.org/seite#abschnitt und https://x.org/@user", []),
    ("[Link](https://example.org/#anker) #echt", [("#", "echt")]),
    ("`#kein-tag` aber #tag", [("#", "tag")]),
    ("Ticket #123 und #2026", []),
    ("C# und F#", []),
    ("(#klammer) und \"@Bob\"", [("#", "klammer"), ("@", "Bob")]),
])
def test_find_tags(line, expected):
    assert [(k, n) for k, n, _ in find_tags(line)] == expected


def write(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


@pytest.fixture
def journal(tmp_path):
    write(tmp_path, "2024/KW51.md",
          "# Wednesday, 18. December 2024\n\nPlätzchen mit @Anna #familie\n- [ ] Geschenke kaufen\n"
          "- [x] Baum\n\n# Thursday, 19. December 2024\n#arbeit\n")
    write(tmp_path, "2025/KW51.md",
          "# Thursday, 18. December 2025\n\n\n# Friday, 19. December 2025\n@anna im Kino #Familie\n")
    write(tmp_path, "2025/KW01.md",            # 30.12.2024 liegt in KW01/2025
          "# Monday, 30. December 2024\nJahresrückblick\n")
    write(tmp_path, "2023/KW51.md",
          "Vorspann #urlaub\n# Monday, 18. December 2023\nWinter @Anna #familie\n"
          "```\n- [ ] kein todo #code\n```\n  * [ ] eingerückt\n3. [ ] nummeriert\n")
    write(tmp_path, "2020/KW09.md",
          "# Saturday, 29. February 2020\nSchalttag\n")
    index = JournalIndex(JournalStore(tmp_path))
    assert index.refresh()
    return index


def test_todos(journal):
    todos = journal.todos()
    assert [(t.week, t.text, t.day) for t in todos] == [
        (IsoWeek(2024, 51), "Geschenke kaufen", date(2024, 12, 18)),
        (IsoWeek(2023, 51), "eingerückt", date(2023, 12, 18)),
        (IsoWeek(2023, 51), "nummeriert", date(2023, 12, 18)),
    ]
    t = todos[0]
    assert t.line_text[t.column:t.column + 3] == "[ ]"


def test_tags_grouped_case_insensitive(journal):
    tags = {(s.kind, s.key): s for s in journal.tags()}
    assert tags[("@", "anna")].days == 3
    assert tags[("@", "anna")].display == "Anna"        # häufigste Schreibweise
    assert tags[("#", "familie")].days == 3
    assert ("#", "code") not in tags                    # im Codeblock
    assert [s.label for s in journal.tags("@")] == ["@Anna"]


def test_days_with_tags(journal):
    days = journal.days_with_tags({("@", "anna"), ("#", "familie")})
    assert [d.day for d in days] == [date(2025, 12, 19), date(2024, 12, 18), date(2023, 12, 18)]
    assert days[1].text.startswith("Plätzchen mit @Anna")
    assert len(days[1].hits) == 2
    pre = journal.days_with_tags({("#", "urlaub")})
    assert pre[0].day is None and pre[0].text == "Vorspann #urlaub"


def test_on_this_day(journal):
    entries = journal.on_this_day(date(2026, 12, 18))
    assert [e.day for e in entries] == [date(2024, 12, 18), date(2023, 12, 18)]  # 2025 ist leer
    assert entries[0].text.startswith("Plätzchen")
    assert [e.day for e in journal.on_this_day(date(2026, 12, 18), include_empty=True)][0] == date(2025, 12, 18)
    # Datum, dessen ISO-Woche im Folgejahr liegt
    assert journal.on_this_day(date(2026, 12, 30))[0].text == "Jahresrückblick"
    # 29. Februar nur in Schaltjahren, kein Absturz in anderen Jahren
    assert [e.day for e in journal.on_this_day(date(2028, 2, 29))] == [date(2020, 2, 29)]


def test_refresh_only_changed(journal, tmp_path):
    assert journal.refresh() is False
    write(tmp_path, "2025/KW51.md", "# Thursday, 18. December 2025\n- [ ] neu\n")
    assert journal.refresh() is True
    assert journal.todos()[0].text == "neu"
    (tmp_path / "2025" / "KW51.md").unlink()
    assert journal.refresh() is True
    assert all(t.text != "neu" for t in journal.todos())


def test_day_words_and_stats(journal):
    from journal.core.index import streaks
    words = journal.day_words()
    assert words[date(2024, 12, 18)] == len("Plätzchen mit Anna familie Geschenke kaufen x Baum".split())
    assert words[date(2024, 12, 19)] == 1
    assert date(2025, 12, 18) not in words            # Überschrift ohne Text
    assert words[date(2024, 12, 30)] == 1             # liegt in 2025/KW01, zählt für 2024
    stats = journal.year_stats(2024)
    assert (stats.days, stats.longest_streak) == (3, 2)
    assert stats.words == words[date(2024, 12, 18)] + 2

    d = date(2026, 12, 18)
    days = {d - timedelta(days=i) for i in (1, 2, 3, 10, 11)}
    assert streaks(days, d) == (3, 3)                 # heute noch nicht geschrieben
    assert streaks(days | {d}, d) == (4, 4)
    assert streaks({d.replace(day=1)}, d) == (0, 1)
    assert streaks(set(), d) == (0, 0)
