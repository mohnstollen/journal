"""Smoke-Tests der Oberfläche (laufen ohne Bildschirm, QT_QPA_PLATFORM=offscreen)."""

import os
from datetime import date

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtCore = pytest.importorskip("PySide6.QtCore")
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtGui import QTextCursor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from journal.core.weeks import IsoWeek, day_heading  # noqa: E402
from journal.ui.document import DocumentTab, SaveResult  # noqa: E402
from journal.ui.editor import MarkdownEditor  # noqa: E402


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path):
    from journal.ui.main_window import MainWindow
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    root = tmp_path / "journal"
    (root / "2024").mkdir(parents=True)
    (root / "2024" / "KW52.md").write_text(
        "# Monday, 23. December 2024\nWeihnachtsmarkt\n", encoding="utf-8")
    win = MainWindow(root, settings)
    yield win
    win.save_all()
    win.close()


def editor_with(app, text, select=None):
    ed = MarkdownEditor()
    ed.setPlainText(text)
    c = ed.textCursor()
    if select:
        c.setPosition(select[0])
        c.setPosition(select[1], QTextCursor.KeepAnchor)
    else:
        c.movePosition(QTextCursor.End)
    ed.setTextCursor(c)
    return ed


def test_wrap_and_unwrap(app):
    ed = editor_with(app, "Hallo Welt", (6, 10))
    ed.wrap("**")
    assert ed.toPlainText() == "Hallo **Welt**"
    assert ed.textCursor().selectedText() == "Welt"
    ed.wrap("**")
    assert ed.toPlainText() == "Hallo Welt"


def test_wrap_with_emoji(app):
    ed = editor_with(app, "😀 Welt", (3, 7))  # 😀 = 2 UTF-16-Einheiten
    ed.wrap("*")
    assert ed.toPlainText() == "😀 *Welt*"


def test_wrap_placeholder(app):
    ed = editor_with(app, "")
    ed.wrap("**")
    assert ed.toPlainText() == "**Text**"
    assert ed.textCursor().selectedText() == "Text"


def test_line_prefixes(app):
    ed = editor_with(app, "eins\nzwei", (0, 9))
    ed.toggle_line_prefix("- [ ] ")
    assert ed.toPlainText() == "- [ ] eins\n- [ ] zwei"
    ed.toggle_line_prefix("- [ ] ")
    assert ed.toPlainText() == "eins\nzwei"
    ed.toggle_line_prefix("", numbered=True)
    assert ed.toPlainText() == "1. eins\n2. zwei"
    ed.toggle_line_prefix("- ")
    assert ed.toPlainText() == "- eins\n- zwei"


def test_heading_cycle(app):
    ed = editor_with(app, "Titel")
    for expected in ("# Titel", "## Titel", "### Titel", "Titel"):
        ed.cycle_heading()
        assert ed.toPlainText() == expected


def test_list_continuation(app):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    ed = editor_with(app, "- [ ] Milch")
    enter = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Return, Qt.NoModifier, "\r")
    ed.keyPressEvent(enter)
    assert ed.toPlainText() == "- [ ] Milch\n- [ ] "
    ed.keyPressEvent(enter)  # leerer Punkt beendet die Liste
    assert ed.toPlainText() == "- [ ] Milch\n"


def test_document_conflict_and_autosave(app, tmp_path):
    p = tmp_path / "2026" / "KW51.md"
    p.parent.mkdir()
    p.write_text("alt\n", encoding="utf-8")
    tab = DocumentTab(p, IsoWeek(2026, 51))
    tab.editor.appendPlainText("meins")
    assert tab.modified
    p.write_text("extern\n", encoding="utf-8")   # z. B. Syncthing
    assert tab.save() == SaveResult.CONFLICT
    assert p.read_text(encoding="utf-8") == "extern\n"
    assert not tab.info.isHidden()
    tab.save_copy()                                   # eigene Version sichern, externe laden
    assert tab.text() == "extern\n"
    copies = list(p.parent.glob("KW51.lokal-*.md"))
    assert len(copies) == 1 and "meins" in copies[0].read_text(encoding="utf-8")

    p.write_text("noch neuer\n", encoding="utf-8")
    tab.check_external()                              # unverändert -> still neu laden
    assert tab.text() == "noch neuer\n"
    tab.editor.appendPlainText("x")
    tab.autosave()
    assert p.read_text(encoding="utf-8") == "noch neuer\n\nx"


def test_go_to_day_inserts_missing_heading(app, tmp_path):
    p = tmp_path / "KW.md"
    p.write_text("# Monday, 21. December 2026\nA\n\n# Wednesday, 23. December 2026\nC\n", encoding="utf-8")
    tab = DocumentTab(p, None)
    tab.go_to_day(date(2026, 12, 22))
    assert tab.text() == (
        "# Monday, 21. December 2026\nA\n\n# Tuesday, 22. December 2026\n\n\n"
        "# Wednesday, 23. December 2026\nC\n"
    )
    assert tab.editor.textCursor().blockNumber() == 4
    tab.go_to_day(date(2026, 12, 21))
    c = tab.editor.textCursor()
    assert (c.blockNumber(), c.positionInBlock()) == (1, 1)


def test_window_flow(window):
    root = window.store.root
    assert window.tree.topLevelItemCount() == 1

    window.open_today()
    week = IsoWeek.today()
    path = root / str(week.year) / f"{week.label}.md"
    assert path.exists()
    tab = window.current_tab()
    assert tab.path == path.resolve()
    line = tab.editor.textCursor().block().previous().text()
    assert line == day_heading(date.today())
    assert window.outline.count() == 7
    assert window.tree.topLevelItemCount() >= 1

    window.open_week(IsoWeek(2024, 52))
    assert window.tabs.count() == 2
    window.open_week(IsoWeek(2024, 52))
    assert window.tabs.count() == 2                  # kein doppelter Tab

    window.act_preview.trigger()
    assert window.current_tab().preview.isVisibleTo(window.current_tab())
    window.act_preview.trigger()
    assert not window.current_tab().preview.isVisibleTo(window.current_tab())

    window.search.query.setText("weihnachtsmarkt")
    window.search.run()
    assert window.search.summary.text() == "1 Treffer in 1 Wochen"
    item = window.search.results.topLevelItem(0).child(0)
    window.search._activated(item)
    assert window.current_tab().editor.textCursor().selectedText() == "Weihnachtsmarkt"

    assert window.open_week(IsoWeek(2023, 1)) is None   # nicht vorhanden -> nicht anlegen
    window.open_week(IsoWeek(2026, 53), create=True)
    assert (root / "2026" / "KW53.md").exists()


def test_app_shortcuts_win_over_editor_bindings(window):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    window.open_today()
    ed = window.current_tab().editor
    for key, mods in ((Qt.Key_K, Qt.ControlModifier), (Qt.Key_E, Qt.ControlModifier)):
        ev = QKeyEvent(QEvent.ShortcutOverride, key, mods)
        ev.ignore()                     # so verschickt Qt es auch
        QApplication.sendEvent(ed, ev)
        assert not ev.isAccepted()      # Editor gibt die Taste an die Aktion ab
    ev = QKeyEvent(QEvent.ShortcutOverride, Qt.Key_A, Qt.NoModifier, "a")
    ev.ignore()
    QApplication.sendEvent(ed, ev)
    assert ev.isAccepted()              # normales Tippen bleibt im Editor


def test_week_dialog(app, tmp_path):
    from PySide6.QtCore import QDate
    from journal.core.store import JournalStore
    from journal.ui.dialogs import WeekDialog
    store = JournalStore(tmp_path)
    store.create_week(IsoWeek(2024, 52))
    dlg = WeekDialog(store, IsoWeek(2024, 52))
    assert dlg.open_btn.isVisibleTo(dlg) and not dlg.create_btn.isVisibleTo(dlg)
    dlg.year.setValue(2026)
    assert dlg.week_spin.maximum() == 53
    dlg.week_spin.setValue(53)
    assert dlg.range_label.text() == "28.12.2026 – 03.01.2027"
    assert dlg.create_btn.isVisibleTo(dlg)
    dlg.year.setValue(2025)                         # 2025 hat nur 52 Wochen
    assert dlg.week == IsoWeek(2025, 52)
    dlg._date_clicked(QDate(2027, 1, 2))            # Klick im Kalender: gehört zu KW53/2026
    assert dlg.week == IsoWeek(2026, 53)
