"""UI-Tests der Rechtschreibprüfung."""

import os
from datetime import date

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtCore")
from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtGui import QTextCharFormat, QTextCursor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from journal.core import spelling  # noqa: E402
from journal.core.weeks import IsoWeek, day_heading  # noqa: E402

ok, why = spelling.available()
pytestmark = pytest.mark.skipif(not ok, reason=why)


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path):
    from journal.ui.main_window import MainWindow
    root = tmp_path / "j"
    p = root / "2026" / "KW51.md"
    p.parent.mkdir(parents=True)
    p.write_text(f"{day_heading(date(2026, 12, 14))}\nHeute einen Fehlr gemacht mit @Anna.\n"
                 "## Ein Abnd\n```\nkeinn Fehler im Code\n```\n", encoding="utf-8")
    win = MainWindow(root, QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    win.resize(1100, 700)
    win.show()
    win.open_week(IsoWeek(2026, 51))
    yield win
    win.save_all()
    win.close()


def underlined(editor, line):
    """Wörter einer Zeile mit Wellenlinie."""
    block = editor.document().findBlockByNumber(line)
    text = block.text()
    marked = [r.start for r in block.layout().formats()
              if r.format.underlineStyle() == QTextCharFormat.SpellCheckUnderline]
    out = []
    for col, n, word in spelling.words_to_check(text):
        if col in marked:
            out.append(word)
    return out


def test_marks_only_wrong_words(window):
    ed = window.current_tab().editor
    assert window.act_spell.isChecked() and window.spell.language == "de_DE"
    assert underlined(ed, 0) == []                         # englische Tagesüberschrift
    assert underlined(ed, 1) == ["Fehlr"]                  # @Anna nicht
    assert underlined(ed, 2) == ["Abnd"]                   # Überschriften auch
    assert underlined(ed, 4) == []                         # Codeblock nicht


def test_word_being_typed_is_not_marked(window):
    ed = window.current_tab().editor
    ed.setFocus()
    ed.moveCursor(QTextCursor.End)
    ed.insertPlainText("\n")
    line = ed.textCursor().blockNumber()
    QTest.keyClicks(ed, "Tagebuc")
    assert underlined(ed, line) == []                      # noch am Tippen
    QTest.keyClicks(ed, "x ")
    assert underlined(ed, line) == ["Tagebucx"]            # Leerzeichen: Wort fertig
    QTest.keyClicks(ed, "Schreibx")
    QTest.keyClick(ed, Qt.Key_Up)                          # Cursor verlässt die Zeile
    assert underlined(ed, line) == ["Tagebucx", "Schreibx"]


def test_context_menu_suggestions_add_ignore(window):
    ed = window.current_tab().editor
    ed.go_to(1, ed.document().findBlockByNumber(1).text().index("Fehlr") + 2)
    menu = ed.build_context_menu(ed.cursorRect().center())
    texts = [a.text() for a in menu.actions()]
    assert "Fehler" in texts[:8]
    assert "„Fehlr“ zum Wörterbuch hinzufügen" in texts
    next(a for a in menu.actions() if a.text() == "Fehler").trigger()
    assert "einen Fehler gemacht" in ed.document().findBlockByNumber(1).text()
    assert underlined(ed, 1) == []

    ed.go_to(2, 8)                                         # "Abnd"
    menu = ed.build_context_menu(ed.cursorRect().center())
    next(a for a in menu.actions() if "zum Wörterbuch" in a.text()).trigger()
    assert underlined(ed, 2) == []
    personal = window.store.root / spelling.PERSONAL_FILE
    assert personal.read_text(encoding="utf-8") == "Abnd\n"

    ed.moveCursor(QTextCursor.End)
    ed.insertPlainText("\nSchreibfehlr hier")
    last = ed.blockCount() - 1
    assert underlined(ed, last) == ["Schreibfehlr"]
    ed.go_to(last, 3)
    menu = ed.build_context_menu(ed.cursorRect().center())
    next(a for a in menu.actions() if a.text().startswith("Ignorieren")).trigger()
    assert underlined(ed, last) == []
    assert "Schreibfehlr" not in personal.read_text(encoding="utf-8")

    ed.go_to(1, 1)                                          # richtiges Wort: nur Standardmenü
    menu = ed.build_context_menu(ed.cursorRect().center())
    assert not any("Wörterbuch" in a.text() for a in menu.actions())


def test_toggle_f7(window):
    ed = window.current_tab().editor
    assert window.act_spell.shortcut().toString() == "F7"
    window.act_spell.trigger()
    assert window.spell is None and underlined(ed, 1) == []
    assert window.settings.value("spellcheck", type=bool) is False
    window.act_spell.trigger()
    assert underlined(ed, 1) == ["Fehlr"]


def test_unavailable(app, tmp_path, monkeypatch):
    import journal.ui.main_window as mw
    monkeypatch.setattr(spelling, "available", lambda: (False, "Kein deutsches Wörterbuch."))
    win = mw.MainWindow(tmp_path, QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    assert not win.act_spell.isEnabled() and win.spell is None
    assert "Kein deutsches Wörterbuch" in win.act_spell.toolTip()
    win.close()
