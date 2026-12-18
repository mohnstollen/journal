"""UI-Tests für interne Links und Backlinks."""

import os
from datetime import date

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtCore")
from PySide6.QtCore import QPoint, QSettings, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QTextCursor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from journal.core.weeks import IsoWeek, day_heading  # noqa: E402


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path):
    from journal.ui.main_window import MainWindow
    root = tmp_path / "j"
    for rel, text in {
        "2025/KW12.md": f"{day_heading(date(2025, 3, 17))}\nUrlaub am Meer\n\n"
                        f"{day_heading(date(2025, 3, 19))}\nRückfahrt\n",
        "2026/KW10.md": f"{day_heading(date(2026, 3, 2))}\nVor einem Jahr: [[2025/KW12|Urlaub]]\n"
                        f"Genauer: [[2025-03-19]] und kaputt: [[2025/KW53]]\n",
    }.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    win = MainWindow(root, QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    win.resize(1200, 800)
    win.show()
    yield win
    win.save_all()
    win.close()


def color_at(editor, line, col):
    block = editor.document().findBlockByNumber(line)
    for r in block.layout().formats():
        if r.start <= col < r.start + r.length:
            return r.format.foreground().color().name()
    return None


def test_highlight_broken_links(window):
    tab = window.open_week(IsoWeek(2026, 10))
    line = tab.text().split("\n")[2]
    ok = color_at(tab.editor, 2, line.index("[[2025-03-19"))
    broken = color_at(tab.editor, 2, line.index("[[2025/KW53"))
    assert ok == "#2a6fb0"
    assert broken == "#c0392b"


def test_ctrl_click_link_opens_day(window):
    tab = window.open_week(IsoWeek(2026, 10))
    tab.editor.go_to(2, 12)                                  # in [[2025-03-19]]
    QApplication.processEvents()
    rect = tab.editor.cursorRect()
    QTest.mouseClick(tab.editor.viewport(), Qt.LeftButton, Qt.ControlModifier,
                     QPoint(rect.x() + 1, rect.center().y()))
    cur = window.current_tab()
    assert cur.week == IsoWeek(2025, 12)
    assert cur.editor.textCursor().block().text() == day_heading(date(2025, 3, 19))


def test_preview_link(window):
    tab = window.open_week(IsoWeek(2026, 10))
    window.act_preview.trigger()
    assert "Urlaub" in tab.preview.toPlainText() and "[[" not in tab.preview.toPlainText().split("\n")[1]
    tab._preview_link(QUrl("journal:2025/KW12"))
    assert window.current_tab().week == IsoWeek(2025, 12)
    window.act_preview.trigger()


def test_backlinks_panel(window):
    window.act_backlinks.trigger()
    window.open_week(IsoWeek(2025, 12))
    panel = window.backlinks
    assert panel.summary.text() == "2 Verweise auf KW12 2025 aus 1 Woche"
    group = panel.tree.topLevelItem(0)
    assert group.text(0).startswith("KW10 2026")
    assert "→ Mi 19.03.2025" in group.child(1).text(0)
    panel._clicked(group.child(0))
    cur = window.current_tab()
    assert cur.week == IsoWeek(2026, 10)
    assert cur.editor.textCursor().selectedText() == "[[2025/KW12|Urlaub]]"
    assert panel.week == IsoWeek(2026, 10)
    assert panel.summary.text().startswith("Keine Verweise auf KW10 2026")

    cur.editor.moveCursor(QTextCursor.End)
    cur.editor.insertPlainText("\n[[KW10 2026]] Selbstlink zählt nicht, [[2026/KW09]] schon")
    cur.save()
    window.refresh_index()
    assert panel.summary.text().startswith("Keine Verweise auf KW10 2026")


def test_open_missing_week_asks(window, monkeypatch):
    answers = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: answers.pop(0))
    answers.append(QMessageBox.No)
    window.open_link("2026/KW20")
    assert not window.store.exists(IsoWeek(2026, 20))
    answers.append(QMessageBox.Yes)
    window.open_link("2026/KW20")
    assert window.store.exists(IsoWeek(2026, 20))
    assert window.current_tab().week == IsoWeek(2026, 20)
    window.open_link("Quatsch")
    assert "Unbekanntes Linkziel" in window.statusBar().currentMessage()


def test_completer(window):
    tab = window.open_week(IsoWeek(2026, 10))
    ed = tab.editor
    ed.setFocus()
    ed.moveCursor(QTextCursor.End)
    ed.insertPlainText("\n")                             # QTest.keyClicks kann kein "\n"
    QTest.keyClicks(ed, "Siehe [[kw12")
    QApplication.processEvents()
    popup = ed.completer.popup()
    assert popup.isVisible()
    assert ed.completer.currentCompletion().startswith("2025/KW12")
    QTest.keyClick(popup, Qt.Key_Return)
    assert tab.text().endswith("Siehe [[2025/KW12]]")
    assert not popup.isVisible()

    QTest.keyClicks(ed, " und [[03.")                    # Suche auch im Datumsbereich
    QApplication.processEvents()
    assert ed.completer.currentCompletion().startswith("2026/KW10")
    QTest.keyClick(popup, Qt.Key_Escape)
    assert not popup.isVisible()
    QTest.keyClicks(ed, "x")                              # kein Treffer -> keine Liste
    QApplication.processEvents()
    assert not popup.isVisible()


def test_insert_internal_link_action(window):
    tab = window.open_week(IsoWeek(2026, 10))
    tab.editor.setFocus()
    tab.editor.moveCursor(QTextCursor.End)
    window.act_wikilink.trigger()
    QApplication.processEvents()
    popup = tab.editor.completer.popup()
    assert tab.text().endswith("[[") and popup.isVisible()
    assert tab.editor.completer.completionCount() == 2      # alle Wochen
    QTest.keyClick(popup, Qt.Key_Down)
    QTest.keyClick(popup, Qt.Key_Return)
    assert tab.text().endswith("[[2025/KW12]]")
