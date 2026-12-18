from datetime import date

from journal.core.search import search
from journal.core.store import JournalStore, read_text, write_text_atomic
from journal.core.weeks import IsoWeek


def make_store(tmp_path):
    (tmp_path / "2024").mkdir()
    (tmp_path / "2024" / "KW52.md").write_text(
        "# Monday, 23. December 2024\nWeihnachtsmarkt mit Anna\n\n"
        "# Tuesday, 24. December 2024\nBescherung\n", encoding="utf-8")
    (tmp_path / "2026").mkdir()
    (tmp_path / "2026" / "KW51.md").write_text(
        "# Monday, 14. December 2026\nwieder Weihnachtsmarkt\n", encoding="utf-8")
    (tmp_path / "2026" / "KW51.sync-conflict-20261218-101010-ABC.md").write_text("x")
    (tmp_path / "2025-KW10.md").write_text("# Monday, 3. March 2025\nflach\n", encoding="utf-8")
    (tmp_path / "2026" / "notizen.md").write_text("Weihnachtsmarkt")
    return JournalStore(tmp_path)


def test_week_files_and_years(tmp_path):
    store = make_store(tmp_path)
    weeks = [wf.week for wf in store.week_files()]
    assert weeks == [IsoWeek(2024, 52), IsoWeek(2025, 10), IsoWeek(2026, 51)]
    assert list(store.years()) == [2026, 2025, 2024]
    assert len(store.conflict_files()) == 1


def test_create_week_does_not_overwrite(tmp_path):
    store = make_store(tmp_path)
    path = store.create_week(IsoWeek(2026, 53))
    assert path == tmp_path / "2026" / "KW53.md"
    assert read_text(path).startswith("# Monday, 28. December 2026")
    path.write_text("eigener Text", encoding="utf-8")
    store.create_week(IsoWeek(2026, 53))
    assert read_text(path) == "eigener Text"


def test_path_for_prefers_existing_flat(tmp_path):
    store = make_store(tmp_path)
    assert store.path_for(IsoWeek(2025, 10)) == tmp_path / "2025-KW10.md"
    assert store.path_for(IsoWeek(2025, 11)) == tmp_path / "2025" / "KW11.md"
    assert JournalStore(tmp_path, flat_names=True).path_for(IsoWeek(2025, 11)) == tmp_path / "2025-KW11.md"


def test_search(tmp_path):
    store = make_store(tmp_path)
    hits = search(store, "weihnachtsmarkt")
    assert [(h.week, h.day) for h in hits] == [
        (IsoWeek(2026, 51), date(2026, 12, 14)),
        (IsoWeek(2024, 52), date(2024, 12, 23)),
    ]
    assert hits[1].column == 0 and hits[1].length == len("weihnachtsmarkt")
    assert search(store, "weihnachtsmarkt", case_sensitive=True) == []
    assert len(search(store, r"Anna|Bescherung", regex=True)) == 2
    assert search(store, "") == []


def test_write_atomic(tmp_path):
    p = tmp_path / "a" / "b.md"
    write_text_atomic(p, "hallo\n")
    write_text_atomic(p, "neu\n")
    assert read_text(p) == "neu\n"
    assert [x.name for x in p.parent.iterdir()] == ["b.md"]
