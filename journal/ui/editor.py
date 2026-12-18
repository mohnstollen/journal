"""Markdown-Editor: Hervorhebung, Formatierungsbefehle, Listen fortsetzen."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime

from PySide6.QtCore import QEvent, QStringListModel, Qt, Signal
from PySide6.QtGui import (
    QAction, QColor, QFont, QFontDatabase, QKeyEvent, QKeySequence, QSyntaxHighlighter, QTextCharFormat,
    QTextCursor, QTextDocument,
)
from PySide6.QtWidgets import QCompleter, QFrame, QPlainTextEdit, QTextEdit

from ..core.index import find_tags
from ..core.links import LinkTarget, find_links
from ..core.spelling import SpellChecker
from ..core.weeks import DAY_HEADING_RE

LIST_PREFIX_RE = re.compile(
    r"^(?P<indent>\s*)(?:(?P<task>[-*+] \[[ xX]\] )|(?P<bullet>[-*+] )|(?P<num>\d+)(?P<delim>[.)]) |(?P<quote>> ))"
)
ANY_PREFIX_RE = re.compile(r"^(\s*)(?:[-*+] \[[ xX]\] |[-*+] |\d+[.)] |> |#{1,6} )")
HEADING_RE = re.compile(r"^(#{1,6})\s+")
URL_RE = re.compile(r"^(https?://|www\.|mailto:)\S+$")
FOCUS_COLUMNS = 72   # Breite der Textspalte im Fokusmodus (Zeichen)


def u16(text: str) -> int:
    """Länge in UTF-16-Einheiten – so zählt Qt Positionen (Emoji = 2)."""
    return len(text.encode("utf-16-le")) // 2


class MarkdownHighlighter(QSyntaxHighlighter):
    IN_CODE = 1

    def __init__(self, document: QTextDocument):
        super().__init__(document)
        accent = QColor("#2a6fb0")
        muted = QColor("#888888")

        self.day = QTextCharFormat()
        self.day.setFontWeight(QFont.Bold)
        self.day.setForeground(accent)
        self.day.setFontPointSize(document.defaultFont().pointSizeF() * 1.25)

        self.heading = QTextCharFormat()
        self.heading.setFontWeight(QFont.Bold)

        self.bold = QTextCharFormat()
        self.bold.setFontWeight(QFont.Bold)
        self.italic = QTextCharFormat()
        self.italic.setFontItalic(True)
        self.code = QTextCharFormat()
        self.code.setForeground(QColor("#a0522d"))
        self.link = QTextCharFormat()
        self.link.setForeground(accent)
        self.link.setFontUnderline(True)
        self.muted = QTextCharFormat()
        self.muted.setForeground(muted)
        self.done = QTextCharFormat()
        self.done.setForeground(muted)
        self.done.setFontStrikeOut(True)
        self.broken = QTextCharFormat()
        self.broken.setForeground(QColor("#c0392b"))
        self.broken.setUnderlineStyle(QTextCharFormat.DotLine)
        self.broken.setUnderlineColor(QColor("#c0392b"))
        # Wird vom Hauptfenster gesetzt: existiert das Linkziel?
        self.link_exists: Callable[[LinkTarget], bool] | None = None
        # Rechtschreibprüfung (None = aus) und das Wort, das gerade getippt wird
        self.spell: SpellChecker | None = None
        self.typing_at: Callable[[object], int | None] | None = None

        self.tag = QTextCharFormat()
        self.tag.setForeground(QColor("#2e8b57"))

        self.inline_rules = [
            (re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1"), self.bold),
            (re.compile(r"(?<![*_\w])([*_])(?![*_\s])(.+?)(?<![*_\s])\1(?![*_\w])"), self.italic),
            (re.compile(r"`[^`]+`"), self.code),
            (re.compile(r"\[[^\]]*\]\([^)]*\)|<https?://[^>]+>|https?://\S+"), self.link),
        ]

    def _fmt(self, text: str, start: int, length: int, fmt: QTextCharFormat) -> None:
        self.setFormat(u16(text[:start]), u16(text[start:start + length]), fmt)

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt-API)
        in_code = self.previousBlockState() == self.IN_CODE
        if text.lstrip().startswith("```"):
            self._fmt(text, 0, len(text), self.code)
            self.setCurrentBlockState(0 if in_code else self.IN_CODE)
            return
        if in_code:
            self._fmt(text, 0, len(text), self.code)
            self.setCurrentBlockState(self.IN_CODE)
            return
        self.setCurrentBlockState(0)

        if DAY_HEADING_RE.match(text):
            self._fmt(text, 0, len(text), self.day)
            return
        if HEADING_RE.match(text):
            self._fmt(text, 0, len(text), self.heading)
            self._spellcheck(text)
            return
        if re.match(r"^\s*([-*_])(\s*\1){2,}\s*$", text):
            self._fmt(text, 0, len(text), self.muted)
            return
        if re.match(r"^\s*[-*+] \[[xX]\] ", text):
            self._fmt(text, 0, len(text), self.done)
        elif text.lstrip().startswith(">"):
            self._fmt(text, 0, len(text), self.muted)
        else:
            m = LIST_PREFIX_RE.match(text)
            if m:
                self._fmt(text, 0, m.end(), self.muted)

        for pattern, fmt in self.inline_rules:
            for m in pattern.finditer(text):
                self._fmt(text, m.start(), m.end() - m.start(), fmt)
        for _kind, name, col in find_tags(text):
            self._fmt(text, col, len(name) + 1, self.tag)
        for link in find_links(text):
            ok = link.target is not None and (self.link_exists is None or self.link_exists(link.target))
            self._fmt(text, link.column, link.length, self.link if ok else self.broken)
        self._spellcheck(text)

    def misspelled(self, text: str) -> list[tuple[int, int, str]]:
        if self.spell is None or not text.strip():
            return []
        try:
            return self.spell.misspelled(text)
        except Exception:  # noqa: BLE001 – Wörterbuchfehler dürfen das Schreiben nie stören
            return []

    def _spellcheck(self, text: str) -> None:
        if self.spell is None:
            return
        typing = self.typing_at(self.currentBlock()) if self.typing_at else None
        for col, n, _word in self.misspelled(text):
            if typing is not None and col <= typing <= col + n:
                continue                     # Wort wird gerade getippt
            start, end = u16(text[:col]), u16(text[:col + n])
            for i in range(start, end):      # vorhandene Formatierung behalten
                f = self.format(i)
                f.setUnderlineStyle(QTextCharFormat.SpellCheckUnderline)
                f.setUnderlineColor(QColor("#d0342c"))
                self.setFormat(i, 1, f)


class MarkdownEditor(QPlainTextEdit):
    tagActivated = Signal(str, str)   # Strg+Klick auf #tag / @person: (art, name)
    wordAdded = Signal(str)           # Rechtschreibung: ins eigene Wörterbuch
    wordIgnored = Signal(str)         # Rechtschreibung: bis Programmende ignorieren
    linkActivated = Signal(str)       # Strg+Klick auf [[ziel]]: Zieltext

    def __init__(self, parent=None):
        super().__init__(parent)
        font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        if font.pointSizeF() < 11:
            font.setPointSizeF(11)
        self.setFont(font)
        self.document().setDefaultFont(font)
        self.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.document().setDocumentMargin(12)
        self.highlighter = MarkdownHighlighter(self.document())

        # Vorschläge beim Tippen von "[["
        self._link_model = QStringListModel(self)
        self.completer = QCompleter(self._link_model, self)
        self.completer.setWidget(self)
        self.completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.completer.setFilterMode(Qt.MatchContains)
        self.completer.setCompletionMode(QCompleter.PopupCompletion)
        self.completer.setMaxVisibleItems(12)
        self.completer.activated.connect(self._insert_completion)

        # Rechtschreibung: das Wort am Cursor erst anmerken, wenn es fertig ist
        self._typing_block = None
        self.highlighter.typing_at = self._typing_at
        self.cursorPositionChanged.connect(self._spell_cursor_moved)

        # Fokusmodus
        self.focus_mode = False
        self.focus_dim = True
        self._mouse_down = False
        self.cursorPositionChanged.connect(self._on_cursor_moved)

    # --- Navigation --------------------------------------------------------

    def go_to(self, line: int, column: int = 0, length: int = 0, top: bool = False) -> None:
        """Springt zu Zeile/Spalte (Python-Zeichen, 0-basiert) und markiert ``length`` Zeichen."""
        block = self.document().findBlockByNumber(max(0, min(line, self.blockCount() - 1)))
        text = block.text()
        start = block.position() + u16(text[:column])
        cursor = QTextCursor(block)
        cursor.setPosition(start)
        if length:
            cursor.setPosition(start + u16(text[column:column + length]), QTextCursor.KeepAnchor)
        self.setTextCursor(cursor)
        if top:
            bar = self.verticalScrollBar()
            bar.setValue(bar.maximum())
            self.ensureCursorVisible()
        else:
            self.centerCursor()
        self.setFocus()

    # --- Formatierung ------------------------------------------------------

    def _text_between(self, start: int, end: int) -> str:
        c = QTextCursor(self.document())
        c.setPosition(max(0, start))
        c.setPosition(min(end, self.document().characterCount() - 1), QTextCursor.KeepAnchor)
        return c.selectedText()

    def wrap(self, left: str, right: str | None = None, placeholder: str = "Text") -> None:
        """Umschließt die Auswahl (oder fügt Platzhalter ein). Erneut = entfernen."""
        right = left if right is None else right
        c = self.textCursor()
        c.beginEditBlock()
        try:
            if not c.hasSelection():
                c.insertText(left + placeholder + right)
                end = c.position() - len(right)
                c.setPosition(end - u16(placeholder))
                c.setPosition(end, QTextCursor.KeepAnchor)
                return
            start, end = c.selectionStart(), c.selectionEnd()
            selected = c.selectedText().replace("\u2029", "\n")
            if (len(selected) >= len(left) + len(right)
                    and selected.startswith(left) and selected.endswith(right)):
                inner = selected[len(left):len(selected) - len(right)]
                c.insertText(inner)
                c.setPosition(start)
                c.setPosition(start + u16(inner), QTextCursor.KeepAnchor)
                return
            if (self._text_between(start - len(left), start) == left
                    and self._text_between(end, end + len(right)) == right):
                c.setPosition(start - len(left))
                c.setPosition(end + len(right), QTextCursor.KeepAnchor)
                c.insertText(selected)
                c.setPosition(start - len(left))
                c.setPosition(start - len(left) + u16(selected), QTextCursor.KeepAnchor)
                return
            c.insertText(left + selected + right)
            c.setPosition(start + len(left))
            c.setPosition(start + len(left) + u16(selected), QTextCursor.KeepAnchor)
        finally:
            c.endEditBlock()
            self.setTextCursor(c)

    def _selected_blocks(self):
        c = self.textCursor()
        doc = self.document()
        first = doc.findBlock(c.selectionStart())
        last = doc.findBlock(c.selectionEnd())
        if c.hasSelection() and last != first and c.selectionEnd() == last.position():
            last = last.previous()
        blocks = [first]
        while blocks[-1] != last and blocks[-1].next().isValid():
            blocks.append(blocks[-1].next())
        return blocks

    def _replace_line_prefix(self, block, new_prefix: str, old_len: int) -> None:
        c = QTextCursor(block)
        c.setPosition(block.position())
        c.setPosition(block.position() + old_len, QTextCursor.KeepAnchor)
        c.insertText(new_prefix)

    def toggle_line_prefix(self, prefix: str, numbered: bool = False) -> None:
        """Setzt/entfernt Listen-, Checkbox- oder Zitat-Präfix für alle gewählten Zeilen."""
        blocks = self._selected_blocks()
        content = [b for b in blocks if b.text().strip()] or blocks
        if numbered:
            has = all(re.match(r"^\s*\d+[.)] ", b.text()) for b in content)
        else:
            has = all(b.text().lstrip().startswith(prefix) for b in content)
        c = self.textCursor()
        c.beginEditBlock()
        n = 1
        for b in blocks:
            text = b.text()
            if b not in content:
                continue
            m = ANY_PREFIX_RE.match(text)
            indent = re.match(r"^\s*", text).group(0)
            old_len = m.end() if m else len(indent)
            if has:
                self._replace_line_prefix(b, indent, old_len)
            else:
                self._replace_line_prefix(b, indent + (f"{n}. " if numbered else prefix), old_len)
                n += 1
        c.endEditBlock()

    def cycle_heading(self) -> None:
        """Keine → # → ## → ### → keine"""
        c = self.textCursor()
        c.beginEditBlock()
        for b in self._selected_blocks():
            m = HEADING_RE.match(b.text())
            level = len(m.group(1)) if m else 0
            new = "" if level >= 3 else "#" * (level + 1) + " "
            if m:
                self._replace_line_prefix(b, new, m.end())
            else:
                pm = ANY_PREFIX_RE.match(b.text())
                self._replace_line_prefix(b, new, pm.end() if pm else 0)
        c.endEditBlock()

    def insert_code(self) -> None:
        c = self.textCursor()
        if c.hasSelection() and "\u2029" in c.selectedText():
            text = c.selectedText().replace("\u2029", "\n")
            c.insertText("```\n" + text.rstrip("\n") + "\n```\n")
            self.setTextCursor(c)
        else:
            self.wrap("`", "`", "Code")

    def insert_link(self) -> None:
        c = self.textCursor()
        sel = c.selectedText().strip()
        if sel and URL_RE.match(sel):
            c.insertText(f"[Linktext]({sel})")
            end = c.position() - len(sel) - 3
            c.setPosition(end - len("Linktext"))
            c.setPosition(end, QTextCursor.KeepAnchor)
        else:
            label = sel or "Linktext"
            c.insertText(f"[{label}](https://)")
            end = c.position() - 1
            c.setPosition(end - len("https://"))
            c.setPosition(end, QTextCursor.KeepAnchor)
        self.setTextCursor(c)

    def insert_rule(self) -> None:
        c = self.textCursor()
        c.clearSelection()
        c.movePosition(QTextCursor.EndOfBlock)
        c.insertText("\n\n---\n\n" if c.block().text().strip() else "---\n\n")
        self.setTextCursor(c)

    def insert_timestamp(self) -> None:
        self.textCursor().insertText(f"{datetime.now():%H:%M} – ")

    # --- Tastatur ----------------------------------------------------------

    def event(self, e: QEvent) -> bool:
        # Unter X11/KDE belegt Qts Texteditor u. a. Strg+K (bis Zeilenende löschen)
        # und Strg+E (Zeilenende) selbst. Kürzel der App-Aktionen haben Vorrang.
        if e.type() == QEvent.ShortcutOverride:
            seq = QKeySequence(e.keyCombination())
            for action in self.window().actions():
                if action.isEnabled() and any(
                        s.matches(seq) == QKeySequence.ExactMatch for s in action.shortcuts()):
                    e.ignore()
                    return True
        return super().event(e)

    @staticmethod
    def _py_index(cursor: QTextCursor) -> int:
        """Qt-Position im Block (UTF-16) als Python-Index."""
        text = cursor.block().text()
        target, idx = cursor.positionInBlock(), 0
        while idx < len(text) and u16(text[:idx]) < target:
            idx += 1
        return idx

    def tag_at(self, cursor: QTextCursor) -> tuple[str, str] | None:
        idx = self._py_index(cursor)
        for kind, name, col in find_tags(cursor.block().text()):
            if col <= idx <= col + len(name) + 1:
                return kind, name
        return None

    def link_at(self, cursor: QTextCursor) -> str | None:
        idx = self._py_index(cursor)
        for link in find_links(cursor.block().text()):
            if link.column <= idx <= link.column + link.length:
                return link.target_text
        return None

    def mousePressEvent(self, e) -> None:  # noqa: N802
        self._mouse_down = True
        self._stop_typing()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        self._mouse_down = False
        if e.button() == Qt.LeftButton and e.modifiers() & Qt.ControlModifier:
            cursor = self.cursorForPosition(e.position().toPoint())
            link = self.link_at(cursor)
            if link:
                self.linkActivated.emit(link)
                return
            tag = self.tag_at(cursor)
            if tag:
                self.tagActivated.emit(*tag)
                return
        super().mouseReleaseEvent(e)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        # Mit gedrückter Strg-Taste zeigt die Hand, dass Links/Tags klickbar sind
        clickable = False
        if e.modifiers() & Qt.ControlModifier:
            cursor = self.cursorForPosition(e.position().toPoint())
            clickable = bool(self.link_at(cursor) or self.tag_at(cursor))
        self.viewport().setCursor(Qt.PointingHandCursor if clickable else Qt.IBeamCursor)
        super().mouseMoveEvent(e)

    def keyReleaseEvent(self, e: QKeyEvent) -> None:  # noqa: N802
        if e.key() == Qt.Key_Control:
            self.viewport().setCursor(Qt.IBeamCursor)
        super().keyReleaseEvent(e)

    # --- Fokusmodus ---------------------------------------------------------

    def set_focus_mode(self, on: bool, dim: bool | None = None) -> None:
        """Schmale, mittige Textspalte, Schreibzeile in der Bildschirmmitte
        (Typewriter-Scrolling) und – mit ``dim`` – übrige Absätze abgedunkelt."""
        self.focus_mode = on
        if dim is not None:
            self.focus_dim = dim
        self.setCenterOnScroll(on)   # erlaubt Scrollen über das Ende hinaus
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff if on else Qt.ScrollBarAsNeeded)
        self.setFrameShape(QFrame.NoFrame if on else QFrame.StyledPanel)
        # Ränder neben der Spalte in Papierfarbe statt Fensterfarbe
        self.setStyleSheet("MarkdownEditor { background: palette(base); }" if on else "")
        self._update_margins()
        self._update_focus_highlight()
        if on:
            self.centerCursor()

    def focus_column_width(self) -> int:
        return (self.fontMetrics().horizontalAdvance("n") * FOCUS_COLUMNS
                + 2 * int(self.document().documentMargin()))

    def _update_margins(self) -> None:
        if self.focus_mode:
            side = max(0, (self.width() - self.focus_column_width()) // 2)
            self.setViewportMargins(side, 0, side, 0)
        else:
            self.setViewportMargins(0, 0, 0, 0)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._update_margins()
        if self.focus_mode:
            self.centerCursor()

    def _on_cursor_moved(self) -> None:
        if not self.focus_mode:
            return
        if not self._mouse_down:   # beim Klicken nicht wegspringen
            self.centerCursor()
        self._update_focus_highlight()

    @staticmethod
    def _is_boundary(text: str) -> bool:
        return not text.strip() or bool(HEADING_RE.match(text)) or bool(DAY_HEADING_RE.match(text))

    def paragraph_range(self) -> tuple[int, int]:
        """(erste, letzte Blocknummer) des Absatzes am Cursor. Leerzeilen und
        Überschriften begrenzen einen Absatz."""
        block = self.textCursor().block()
        if self._is_boundary(block.text()):
            return block.blockNumber(), block.blockNumber()
        first = last = block
        while first.previous().isValid() and not self._is_boundary(first.previous().text()):
            first = first.previous()
        while last.next().isValid() and not self._is_boundary(last.next().text()):
            last = last.next()
        return first.blockNumber(), last.blockNumber()

    def _update_focus_highlight(self) -> None:
        if not (self.focus_mode and self.focus_dim):
            self.setExtraSelections([])
            return
        doc = self.document()
        first, last = self.paragraph_range()
        start = doc.findBlockByNumber(first).position()
        last_block = doc.findBlockByNumber(last)
        end = last_block.position() + last_block.length() - 1
        text = self.palette().color(self.foregroundRole())
        base = self.palette().color(self.backgroundRole())
        faded = QColor(*(round(b + (t - b) * 0.3) for t, b in (
            (text.red(), base.red()), (text.green(), base.green()), (text.blue(), base.blue()))))
        selections = []
        for a, b in ((0, start), (end, doc.characterCount() - 1)):
            if b > a:
                sel = QTextEdit.ExtraSelection()
                sel.cursor = QTextCursor(doc)
                sel.cursor.setPosition(a)
                sel.cursor.setPosition(b, QTextCursor.KeepAnchor)
                sel.format.setForeground(faded)
                selections.append(sel)
        self.setExtraSelections(selections)

    # --- Vorschläge für interne Links --------------------------------------

    def set_link_targets(self, targets: list[str]) -> None:
        """Einträge wie '2026/KW51  14.12.–20.12.' – eingefügt wird der Teil vor dem Leerraum."""
        self._link_model.setStringList(targets)

    def insert_internal_link(self) -> None:
        """Fügt '[[' ein und zeigt die Wochenliste."""
        self.textCursor().insertText("[[")
        self.completer.setCompletionPrefix("\0")   # Vorschlagsliste sicher neu aufbauen
        self._update_completer()

    def _link_prefix(self) -> str | None:
        c = self.textCursor()
        before = c.block().text()[: self._py_index(c)]
        m = re.search(r"\[\[([^\[\]|\n]*)$", before)
        return m.group(1) if m else None

    def _update_completer(self) -> None:
        prefix = self._link_prefix()
        popup = self.completer.popup()
        if prefix is None or not self._link_model.rowCount():
            popup.hide()
            return
        if prefix != self.completer.completionPrefix():
            self.completer.setCompletionPrefix(prefix)
            popup.setCurrentIndex(self.completer.completionModel().index(0, 0))
        if self.completer.completionCount() == 0:
            popup.hide()
            return
        rect = self.cursorRect()
        rect.setWidth(popup.sizeHintForColumn(0) + popup.verticalScrollBar().sizeHint().width() + 8)
        self.completer.complete(rect)

    def _insert_completion(self, text: str) -> None:
        prefix = self._link_prefix()
        if prefix is None:
            return
        target = text.split()[0]
        c = self.textCursor()
        c.beginEditBlock()
        c.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor, u16(prefix))
        c.insertText(target)
        after = QTextCursor(c)
        after.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, 2)
        if after.selectedText() == "]]":
            c.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, 2)
        else:
            c.insertText("]]")
        c.endEditBlock()
        self.setTextCursor(c)
        self.completer.popup().hide()

    # --- Listen beim Enter fortsetzen -------------------------------------

    # --- Rechtschreibung -----------------------------------------------------

    def set_spellchecker(self, spell: SpellChecker | None) -> None:
        self.highlighter.spell = spell
        self.highlighter.rehighlight()

    def _typing_at(self, block) -> int | None:
        """Python-Index des Cursors, wenn in diesem Block gerade getippt wird."""
        c = self.textCursor()
        if self._typing_block is None or block != c.block():
            return None
        return self._py_index(c)

    def _stop_typing(self) -> None:
        block = self._typing_block
        self._typing_block = None
        if block is not None and block.isValid() and self.highlighter.spell is not None:
            self.highlighter.rehighlightBlock(block)

    def _spell_cursor_moved(self) -> None:
        if self._typing_block is not None and self.textCursor().block() != self._typing_block:
            self._stop_typing()

    def misspelled_at(self, cursor: QTextCursor) -> tuple[int, int, str] | None:
        idx = self._py_index(cursor)
        for col, n, word in self.highlighter.misspelled(cursor.block().text()):
            if col <= idx <= col + n:
                return col, n, word
        return None

    def contextMenuEvent(self, e) -> None:  # noqa: N802
        self.build_context_menu(e.pos()).exec(e.globalPos())

    def build_context_menu(self, pos):
        """Standardmenü, bei falsch geschriebenen Wörtern oben mit Vorschlägen."""
        menu = self.createStandardContextMenu(pos)
        spell = self.highlighter.spell
        cursor = self.cursorForPosition(pos)
        hit = self.misspelled_at(cursor) if spell else None
        if hit:
            col, n, word = hit
            first = menu.actions()[0] if menu.actions() else None
            suggestions = spell.suggest(word)
            for s in suggestions:
                a = QAction(s, menu)
                f = a.font()
                f.setBold(True)
                a.setFont(f)
                a.triggered.connect(lambda _=False, s=s, b=cursor.block(): self._replace_word(b, col, n, s))
                menu.insertAction(first, a)
            if not suggestions:
                none = QAction("(keine Vorschläge)", menu)
                none.setEnabled(False)
                menu.insertAction(first, none)
            add = QAction(f"„{word}“ zum Wörterbuch hinzufügen", menu)
            add.triggered.connect(lambda: self.wordAdded.emit(word))
            ignore = QAction("Ignorieren (bis zum Beenden)", menu)
            ignore.triggered.connect(lambda: self.wordIgnored.emit(word))
            menu.insertSeparator(first)
            menu.insertAction(first, add)
            menu.insertAction(first, ignore)
            menu.insertSeparator(first)
        return menu

    def _replace_word(self, block, col: int, n: int, replacement: str) -> None:
        text = block.text()
        c = QTextCursor(block)
        c.setPosition(block.position() + u16(text[:col]))
        c.setPosition(block.position() + u16(text[:col + n]), QTextCursor.KeepAnchor)
        c.insertText(replacement)
        self.setTextCursor(c)

    def keyPressEvent(self, e: QKeyEvent) -> None:  # noqa: N802
        text = e.text()
        if text and text.isprintable() and not e.modifiers() & Qt.ControlModifier:
            if text[0].isalpha() or text in "-'’":
                self._typing_block = self.textCursor().block()   # Wort entsteht gerade
            elif self._typing_block is not None:
                self._typing_block = None                         # Leerzeichen/Satzzeichen: fertig
        elif e.key() not in (Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_Backspace):
            self._stop_typing()                                   # Pfeile, Enter, Pos1 …
        if self.completer.popup().isVisible() and e.key() in (
                Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape, Qt.Key_Tab, Qt.Key_Backtab):
            e.ignore()   # die Vorschlagsliste übernimmt
            return
        self._handle_key(e)
        self._update_completer()

    def _handle_key(self, e: QKeyEvent) -> None:
        if (e.key() in (Qt.Key_Return, Qt.Key_Enter)
                and not e.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier)
                and not self.textCursor().hasSelection()):
            c = self.textCursor()
            text = c.block().text()
            m = LIST_PREFIX_RE.match(text)
            if m and c.positionInBlock() >= m.end():
                if not text[m.end():].strip() and c.atBlockEnd():
                    # leerer Listenpunkt + Enter = Liste beenden
                    c.movePosition(QTextCursor.StartOfBlock)
                    c.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                    c.removeSelectedText()
                    return
                indent = m.group("indent")
                if m.group("task"):
                    nxt = indent + m.group("task")[0] + " [ ] "
                elif m.group("num"):
                    nxt = f"{indent}{int(m.group('num')) + 1}{m.group('delim')} "
                else:
                    nxt = indent + (m.group("bullet") or m.group("quote"))
                c.insertText("\n" + nxt)
                self.ensureCursorVisible()
                return
        super().keyPressEvent(e)
