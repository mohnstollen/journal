"""Fokusmodus: Vollbild ohne Ablenkung, Textspalte, Typewriter, Absatz-Fokus."""

import os
from datetime import date

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtCore")
from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtGui import QTextCursor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from journal.core.weeks import IsoWeek, day_heading  # noqa: E402


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path):
    from journal.ui.main_window import MainWindow
    root = tmp_path / "j"
    p = root / "2026" / "KW51.md"
    p.parent.mkdir(parents=True)
    body = "\n".join(f"Zeile {i} vom ersten Absatz." for i in range(40))
    p.write_text(f"{day_heading(date(2026, 12, 14))}\n{body}\n\nZweiter Absatz.\nNoch eine Zeile.\n\n"
                 f"{day_heading(date(2026, 12, 15))}\nDritter Absatz.\n", encoding="utf-8")
    (root / "2026" / "KW50.md").write_text(f"{day_heading(date(2026, 12, 7))}\nVorwoche\n", encoding="utf-8")
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    win = MainWindow(root, settings)
    win.resize(1200, 800)
    win.show()
    win.tree_dock.show()
    win.act_todos.trigger()
    win.open_week(IsoWeek(2026, 51))
    QApplication.processEvents()
    yield win
    win.save_all()
    win.close()


def test_enter_and_leave(window):
    ed = window.current_tab().editor
    assert window.todo_dock.isVisible() and window.menuBar().isVisible()
    window.act_focus.trigger()
    QApplication.processEvents()
    assert window.focus_mode and window.isFullScreen()
    assert not window.menuBar().isVisible() and not window.statusBar().isVisible()
    assert not window.tree_dock.isVisible() and not window.todo_dock.isVisible()
    assert not window.tabs.tabBar().isVisible()
    assert window.focus_info.isVisible() and "Esc" in window.focus_info.text()
    # mittige Textspalte
    margins = ed.viewportMargins()
    assert margins.left() > 0 and abs(margins.left() - margins.right()) <= 1
    assert ed.viewport().width() <= ed.focus_column_width() + 2
    assert ed.verticalScrollBarPolicy() == Qt.ScrollBarAlwaysOff

    QTest.keyClick(ed, Qt.Key_Escape)                 # Esc beendet
    QApplication.processEvents()
    assert not window.focus_mode and not window.isFullScreen()
    assert window.menuBar().isVisible() and window.statusBar().isVisible()
    assert window.tree_dock.isVisible() and window.todo_dock.isVisible()
    assert window.tabs.tabBar().isVisible()
    assert ed.viewportMargins().left() == 0 and ed.extraSelections() == []
    assert not window.focus_info.isVisible()


def test_f11_and_preview_restored(window):
    window.act_preview.trigger()
    tab = window.current_tab()
    QTest.keyClick(tab.editor, Qt.Key_F11)
    assert window.focus_mode and not tab.preview.isVisibleTo(tab)
    QTest.keyClick(tab.editor, Qt.Key_F11)
    assert not window.focus_mode and tab.preview.isVisibleTo(tab)
    window.act_preview.trigger()


def test_typewriter_keeps_line_centered(window):
    ed = window.current_tab().editor
    window.set_focus_mode(True)
    QApplication.processEvents()
    half = ed.viewport().height() / 2
    tolerance = ed.fontMetrics().height() * 2
    # ab einer halben Bildschirmhöhe bleibt die Schreibzeile in der Mitte –
    # auch ganz am Ende des Dokuments (dafür darf über das Ende gescrollt werden)
    for line in (30, 38, ed.blockCount() - 1):
        ed.go_to(line)
        QApplication.processEvents()
        assert abs(ed.cursorRect().center().y() - half) < tolerance, line
    ed.moveCursor(QTextCursor.End)
    QTest.keyClicks(ed, "Tippen am Ende")
    QApplication.processEvents()
    assert abs(ed.cursorRect().center().y() - half) < tolerance
    # ganz oben gibt es nichts zum Hochscrollen: Zeile bleibt sichtbar oben
    ed.go_to(2)
    QApplication.processEvents()
    assert 0 <= ed.cursorRect().top() < half
    window.set_focus_mode(False)


def test_dim_other_paragraphs(window):
    ed = window.current_tab().editor
    window.set_focus_mode(True)
    ed.go_to(42)                                       # "Zweiter Absatz."
    assert ed.paragraph_range() == (42, 43)
    sels = ed.extraSelections()
    assert len(sels) == 2
    doc = ed.document()
    assert sels[0].cursor.selectionEnd() == doc.findBlockByNumber(42).position()
    assert sels[1].cursor.selectionStart() == doc.findBlockByNumber(43).position() + len("Noch eine Zeile.")
    ed.go_to(0)                                        # Überschrift = eigener Absatz
    assert ed.paragraph_range() == (0, 0)
    ed.go_to(41)                                       # Leerzeile
    assert ed.paragraph_range() == (41, 41)
    ed.go_to(20)                                       # mitten im ersten Absatz
    assert ed.paragraph_range() == (1, 40)

    window.act_focus_dim.trigger()                     # abschalten
    assert ed.extraSelections() == []
    assert window.settings.value("focusDim", type=bool) is False
    window.act_focus_dim.trigger()
    assert len(ed.extraSelections()) == 2
    window.set_focus_mode(False)


def test_new_tab_in_focus_mode_and_close(window):
    window.set_focus_mode(True)
    QTest.keyClick(window.current_tab().editor, Qt.Key_Left, Qt.AltModifier)   # vorige Woche
    tab = window.current_tab()
    assert tab.week == IsoWeek(2026, 50)
    assert tab.editor.focus_mode and not window.tabs.tabBar().isVisible()
    window.close()                                     # beendet Fokusmodus vor dem Speichern
    assert not window.focus_mode
    from journal.ui.main_window import MainWindow
    win2 = MainWindow(window.store.root, window.settings)
    win2.show()
    QApplication.processEvents()
    assert win2.menuBar().isVisible() and win2.tree_dock.isVisible()
    win2.close()
