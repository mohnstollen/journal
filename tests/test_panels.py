"""UI-Tests: An diesem Tag, offene Todos, Tags & Personen."""

import os
from datetime import date

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtCore")
from PySide6.QtCore import QPoint, QSettings, Qt, QUrl  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionViewItem  # noqa: E402

from journal.core.weeks import IsoWeek, day_heading  # noqa: E402


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path):
    from journal.ui.main_window import MainWindow
    root = tmp_path / "journal"
    today = date.today()
    last_year = today.replace(year=today.year - 1) if not (today.month == 2 and today.day == 29) \
        else date(today.year - 1, 2, 28)
    w = IsoWeek.of(last_year)
    p = root / str(w.year) / f"{w.label}.md"
    p.parent.mkdir(parents=True)
    p.write_text(f"{day_heading(last_year)}\nRückblick mit @Anna #familie\n"
                 "- [ ] Fotos sortieren\n- [ ] Brief an @Bob\n", encoding="utf-8")
    win = MainWindow(root, QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    win.resize(1200, 800)
    win.show()
    win.test_file = p
    win.test_day = last_year
    yield win
    win.save_all()
    win.close()


def wait_for(cond, ms=3000):
    for _ in range(ms // 20):
        if cond():
            return
        QTest.qWait(20)
    assert cond()


def todo_items(win):
    tree = win.todos.tree
    return [tree.topLevelItem(i).child(j) for i in range(tree.topLevelItemCount())
            for j in range(tree.topLevelItem(i).childCount())]


def test_on_this_day(window):
    html = window.on_this_day.browser.toPlainText()
    assert "Rückblick mit @Anna" in html
    assert "vor 1 Jahr" in html
    window.on_this_day._anchor(QUrl("jump:0"))
    tab = window.current_tab()
    assert tab.path == window.test_file.resolve()
    assert tab.editor.textCursor().block().text() == day_heading(window.test_day)
    # anderer Tag ohne Einträge
    window.on_this_day.set_date(date(2000, 1, 1))
    assert "Keine Einträge" in window.on_this_day.browser.toPlainText()


def test_todo_checkbox_click_closed_file(window):
    window.act_todos.trigger()
    QApplication.processEvents()
    assert window.todo_dock.windowTitle() == "Offene Todos (2)"
    item = todo_items(window)[0]
    assert item.text(0) == "Fotos sortieren"
    tree = window.todos.tree
    # echter Mausklick auf die Checkbox
    rect = tree.visualItemRect(item)
    opt = QStyleOptionViewItem()
    opt.rect = rect
    opt.features |= QStyleOptionViewItem.HasCheckIndicator
    check = tree.style().subElementRect(QStyle.SE_ItemViewItemCheckIndicator, opt, tree)
    QTest.mouseClick(tree.viewport(), Qt.LeftButton, Qt.NoModifier, check.center())
    wait_for(lambda: "- [x] Fotos sortieren" in window.test_file.read_text(encoding="utf-8"))
    wait_for(lambda: window.todo_dock.windowTitle() == "Offene Todos (1)")
    assert window.tabs.count() == 0          # Klick auf Checkbox öffnet keinen Tab


def test_todo_check_in_open_tab_and_filter(window):
    tab = window.open_path(window.test_file)
    tab.editor.appendPlainText("ungespeichert")      # Zeilennummern bleiben gültig
    todo = window.index.todos()[1]
    window.complete_todo(todo)
    assert "- [x] Brief an @Bob" in tab.text()
    assert "- [x] Brief an @Bob" in window.test_file.read_text(encoding="utf-8")
    tab.editor.undo()                                # Strg+Z nimmt das Abhaken zurück
    assert "- [ ] Brief an @Bob" in tab.text()

    window.todos.filter.setText("fotos")
    assert [i.text(0) for i in todo_items(window)] == ["Fotos sortieren"]
    item = todo_items(window)[0]
    window.todos._item_clicked(item)                 # Klick auf Text springt hin
    assert window.current_tab().editor.textCursor().block().text() == "- [ ] Fotos sortieren"


def test_tags_panel_and_ctrl_click(window):
    tags = window.tag_panel.tags
    labels = [tags.topLevelItem(i).child(j).text(0).split()[0]
              for i in range(tags.topLevelItemCount()) for j in range(tags.topLevelItem(i).childCount())]
    assert labels == ["#familie", "@Anna", "@Bob"]

    tab = window.open_path(window.test_file)
    tab.editor.go_to(1, 16)                          # in "@Anna"
    QApplication.processEvents()
    rect = tab.editor.cursorRect()
    QTest.mouseClick(tab.editor.viewport(), Qt.LeftButton, Qt.ControlModifier,
                     QPoint(rect.x() + 1, rect.center().y()))
    assert window.tag_dock.isVisible()
    assert window.tag_panel.selected_keys() == {("@", "anna")}
    assert window.tag_panel.days.topLevelItemCount() == 1

    window.tag_panel.select("#", "familie")
    for item in tags.findItems("@Bob", Qt.MatchStartsWith | Qt.MatchRecursive):
        item.setSelected(True)                       # #familie UND @Bob -> gleicher Tag
    assert window.tag_panel.summary.text() == "#familie + @Bob: 1 Tag"
    window.tag_panel._day_clicked(window.tag_panel.days.topLevelItem(0))
    assert window.current_tab().editor.textCursor().selectedText() in ("#familie", "@Bob")


def test_index_follows_saves(window):
    tab = window.open_path(window.test_file)
    tab.editor.appendPlainText("- [ ] Neu #projekt")
    assert tab.save().value == "saved"
    wait_for(lambda: window.todo_dock.windowTitle() == "Offene Todos (3)")
    assert any(s.key == "projekt" for s in window.index.tags("#"))
