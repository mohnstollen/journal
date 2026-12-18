"""Ein Tab: Editor + Vorschau für eine Wochendatei, inkl. Autosave und
Erkennung externer Änderungen (Syncthing, FeatherPad …)."""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QTextCursor
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QSplitter, QTextBrowser, QVBoxLayout, QWidget,
)

from ..core.links import links_to_markdown
from ..core.store import read_text, write_text_atomic
from ..core.weeks import IsoWeek, day_heading, find_days
from .editor import MarkdownEditor

AUTOSAVE_MS = 1500
PREVIEW_MS = 300


class SaveResult(Enum):
    SAVED = "saved"
    UNCHANGED = "unchanged"
    CONFLICT = "conflict"
    ERROR = "error"


def normalize(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


class InfoBar(QFrame):
    """Gelbe Leiste oben im Tab für Konflikte/Hinweise."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("InfoBar { background: #fff3c4; border-bottom: 1px solid #e0c060; }"
                           "QLabel { color: #4a3b00; }")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        self.label = QLabel()
        self.label.setWordWrap(True)
        lay.addWidget(self.label, 1)
        self._buttons: list[QPushButton] = []
        self.hide()

    def show_message(self, text: str, actions: list[tuple[str, object]]) -> None:
        for b in self._buttons:
            b.deleteLater()
        self._buttons = []
        self.label.setText(text)
        for label, slot in actions:
            b = QPushButton(label)
            b.clicked.connect(slot)
            self.layout().addWidget(b)
            self._buttons.append(b)
        self.show()


class DocumentTab(QWidget):
    modifiedChanged = Signal(bool)
    saved = Signal(Path)
    message = Signal(str)
    linkActivated = Signal(str)   # internes Linkziel, z. B. "2025/KW12"

    def __init__(self, path: Path, week: IsoWeek | None, parent=None):
        super().__init__(parent)
        self.path = path
        self.week = week
        self._disk_text: str | None = None
        self._conflict = False

        self.info = InfoBar()
        self.editor = MarkdownEditor()
        self.preview = QTextBrowser()
        self.preview.setOpenLinks(False)
        self.preview.anchorClicked.connect(self._preview_link)
        self.editor.linkActivated.connect(self.linkActivated)
        self.preview.document().setDocumentMargin(16)
        self.preview.hide()

        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.addWidget(self.editor)
        self.splitter.addWidget(self.preview)
        self.splitter.setChildrenCollapsible(False)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.info)
        lay.addWidget(self.splitter, 1)

        self._preview_timer = QTimer(self, singleShot=True, interval=PREVIEW_MS)
        self._preview_timer.timeout.connect(self.update_preview)
        self._autosave_timer = QTimer(self, singleShot=True, interval=AUTOSAVE_MS)
        self._autosave_timer.timeout.connect(self.autosave)
        self.autosave_enabled = True

        self.load()
        self.editor.textChanged.connect(self._on_text_changed)
        self.editor.document().modificationChanged.connect(self.modifiedChanged)

    # --- Zustand -----------------------------------------------------------

    @property
    def modified(self) -> bool:
        return self.editor.document().isModified()

    @property
    def title(self) -> str:
        if self.week:
            return str(self.week)
        return self.path.stem

    def text(self) -> str:
        return self.editor.toPlainText()

    # --- Laden/Speichern ---------------------------------------------------

    def _read_disk(self) -> str | None:
        try:
            return normalize(read_text(self.path))
        except FileNotFoundError:
            return None

    def load(self, keep_position: bool = False) -> None:
        text = self._read_disk() or ""
        pos = self.editor.textCursor().position()
        scroll = self.editor.verticalScrollBar().value()
        self._disk_text = text
        self.editor.setPlainText(text)
        self.editor.document().setModified(False)
        if keep_position:
            c = self.editor.textCursor()
            c.setPosition(min(pos, self.editor.document().characterCount() - 1))
            self.editor.setTextCursor(c)
            self.editor.verticalScrollBar().setValue(scroll)
        self._set_conflict(False)
        self.update_preview()

    def save(self, force: bool = False) -> SaveResult:
        """Speichert, aber überschreibt nie stillschweigend fremde Änderungen."""
        self._autosave_timer.stop()
        if not self.modified and not force:
            return SaveResult.UNCHANGED
        disk = self._read_disk()
        if not force and disk is not None and disk != self._disk_text:
            self._show_conflict()
            return SaveResult.CONFLICT
        text = self.text()
        try:
            write_text_atomic(self.path, text)
        except OSError as e:
            self.message.emit(f"Speichern fehlgeschlagen: {e}")
            return SaveResult.ERROR
        self._disk_text = text
        self.editor.document().setModified(False)
        self._set_conflict(False)
        self.saved.emit(self.path)
        return SaveResult.SAVED

    def autosave(self) -> None:
        if self.autosave_enabled and self.modified and not self._conflict:
            self.save()

    def check_external(self) -> None:
        """Nach Dateiänderung auf der Platte aufrufen."""
        disk = self._read_disk()
        if disk is None:
            if self._disk_text is not None and not self._conflict:
                self._conflict = True
                self.info.show_message(
                    "Die Datei wurde außerhalb gelöscht oder verschoben.",
                    [("Wieder speichern", lambda: self.save(force=True))],
                )
            return
        if disk == self._disk_text:
            return
        if not self.modified:
            self.load(keep_position=True)
            self.message.emit(f"{self.title}: extern geändert, neu geladen")
        else:
            self._show_conflict()

    def _set_conflict(self, on: bool) -> None:
        self._conflict = on
        if not on:
            self.info.hide()

    def _show_conflict(self) -> None:
        self._conflict = True
        self.info.show_message(
            "Die Datei wurde außerhalb geändert (z. B. Syncthing oder FeatherPad), "
            "während du hier ungespeicherte Änderungen hast.",
            [
                ("Externe Version laden", lambda: self.load(keep_position=True)),
                ("Meine Version speichern", lambda: self.save(force=True)),
                ("Meine als Kopie sichern", self.save_copy),
            ],
        )

    def save_copy(self) -> None:
        copy = self.path.with_name(f"{self.path.stem}.lokal-{datetime.now():%Y%m%d-%H%M%S}.md")
        write_text_atomic(copy, self.text())
        self.message.emit(f"Kopie gespeichert: {copy.name} – externe Version geladen")
        self.load(keep_position=True)

    # --- Vorschau ----------------------------------------------------------

    def _on_text_changed(self) -> None:
        if self.preview.isVisible():
            self._preview_timer.start()
        if self.modified:
            self._autosave_timer.start()

    def set_preview_visible(self, on: bool) -> None:
        self.preview.setVisible(on)
        if on:
            w = self.splitter.width()
            self.splitter.setSizes([w // 2, w - w // 2])
            self.update_preview()

    def update_preview(self) -> None:
        if not self.preview.isVisible():
            return
        bar = self.preview.verticalScrollBar()
        ratio = bar.value() / bar.maximum() if bar.maximum() else 0
        self.preview.setMarkdown(links_to_markdown(self.text()))
        bar.setValue(round(ratio * bar.maximum()))

    def _preview_link(self, url: QUrl) -> None:
        if url.scheme() == "journal":
            self.linkActivated.emit(url.path())
        elif url.scheme():
            QDesktopServices.openUrl(url)

    # --- Tage --------------------------------------------------------------

    def go_to_day(self, day: date, create: bool = True) -> bool:
        """Cursor ans Ende des Tagesabschnitts. Fehlt die Überschrift, wird sie
        chronologisch passend eingefügt (``create``)."""
        markers = find_days(self.text())
        lines = self.text().split("\n")
        for i, m in enumerate(markers):
            if m.date == day:
                end = markers[i + 1].line if i + 1 < len(markers) else len(lines)
                last = m.line
                for n in range(m.line + 1, end):
                    if lines[n].strip():
                        last = n
                if last == m.line:
                    # leerer Tag: eine Zeile unter die Überschrift
                    if m.line + 1 >= len(lines):
                        self._append_line("")
                    self.editor.go_to(m.line + 1)
                else:
                    self.editor.go_to(last, len(lines[last]))
                return True
        if not create:
            return False
        insert_before = next((m.line for m in markers if m.date > day), None)
        heading = day_heading(day, self._heading_level(markers))
        c = QTextCursor(self.editor.document())
        if insert_before is None:
            c.movePosition(QTextCursor.End)
            prefix = "" if not self.text().strip() else ("\n" if self.text().endswith("\n") else "\n\n")
            c.insertText(f"{prefix}{heading}\n\n")
        else:
            block = self.editor.document().findBlockByNumber(insert_before)
            c.setPosition(block.position())
            c.insertText(f"{heading}\n\n\n")
        return self.go_to_day(day, create=False)

    def _append_line(self, text: str) -> None:
        c = QTextCursor(self.editor.document())
        c.movePosition(QTextCursor.End)
        c.insertText("\n" + text)

    @staticmethod
    def _heading_level(markers) -> int:
        for m in markers:
            stripped = m.text.lstrip()
            level = len(stripped) - len(stripped.lstrip("#"))
            if level:
                return level
        return 1
