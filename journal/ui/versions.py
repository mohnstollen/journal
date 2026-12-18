"""Leiste 'Versionen': frühere Stände der offenen Woche ansehen und zurückholen."""

from __future__ import annotations

import difflib
import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QSplitter,
    QTextBrowser, QVBoxLayout, QWidget,
)

from ..core.versioning import GitError, GitHistory, Version

WEEKDAY_SHORT = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
REMOVED_BG = "#fbe3e4"
ADDED_BG = "#e3f6e6"


def diff_html(old: str, new: str, full: bool = False) -> str:
    """Rot = steht nur in der alten Version, Grün = ist seitdem dazugekommen."""
    a, b = old.split("\n"), new.split("\n")
    rows = []
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    groups = [sm.get_opcodes()] if full else sm.get_grouped_opcodes(2)
    for gi, group in enumerate(groups):
        if gi and not full:
            rows.append('<div style="color:#999">⋯</div>')
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                rows += [_line(x, "", " ") for x in a[i1:i2]]
                continue
            rows += [_line(x, REMOVED_BG, "−") for x in a[i1:i2]]
            rows += [_line(x, ADDED_BG, "+") for x in b[j1:j2]]
    if not rows:
        return "<p><i>Keine Unterschiede zum aktuellen Text.</i></p>"
    return '<div style="font-family:monospace; white-space:pre-wrap">' + "".join(rows) + "</div>"


def _line(text: str, bg: str, mark: str) -> str:
    style = f"background:{bg};" if bg else ""
    return f'<div style="{style}">{mark} {html.escape(text) or "&nbsp;"}</div>'


class VersionPanel(QWidget):
    restoreRequested = Signal(str, object)   # (Text, Version)
    enableRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.git: GitHistory | None = None
        self.enabled = False
        self.tab = None
        self.versions: list[Version] = []

        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.enable_btn = QPushButton("Versionierung einschalten …")
        self.enable_btn.clicked.connect(self.enableRequested)
        self.list = QListWidget()
        self.full = QCheckBox("Ganzer Text")
        self.full.setToolTip("Aus: nur geänderte Stellen mit etwas Umgebung")
        self.restore_btn = QPushButton("Diese Version wiederherstellen")
        self.restore_btn.setToolTip("Ersetzt den Text im Editor – mit Strg+Z rückgängig zu machen")
        legend = QLabel(f'<span style="background:{REMOVED_BG}">− nur in dieser Version</span> '
                        f'<span style="background:{ADDED_BG}">+ seitdem dazugekommen</span>')
        self.diff = QTextBrowser()

        bottom = QWidget()
        bl = QVBoxLayout(bottom)
        bl.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(self.full)
        row.addStretch(1)
        row.addWidget(self.restore_btn)
        bl.addLayout(row)
        bl.addWidget(legend)
        bl.addWidget(self.diff, 1)
        split = QSplitter(Qt.Vertical)
        split.addWidget(self.list)
        split.addWidget(bottom)
        split.setSizes([180, 400])
        self.split = split

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(self.summary)
        lay.addWidget(self.enable_btn)
        lay.addWidget(split, 1)

        self.list.currentRowChanged.connect(lambda _: self.show_diff())
        self.full.toggled.connect(lambda _: self.show_diff())
        self.restore_btn.clicked.connect(self._restore)
        self.refresh()

    def set_tab(self, tab) -> None:
        self.tab = tab
        if self.isVisible():        # Git nur fragen, wenn die Leiste zu sehen ist
            self.refresh()

    def selected(self) -> Version | None:
        row = self.list.currentRow()
        return self.versions[row] if 0 <= row < len(self.versions) else None

    def refresh(self) -> None:
        keep = self.selected()
        self.list.clear()
        self.versions = []
        on = self.enabled and self.git is not None
        self.enable_btn.setVisible(not on)
        self.split.setVisible(on)
        if not on:
            self.summary.setText(
                "Die Versionierung ist aus. Eingeschaltet speichert Journal alle paar Minuten "
                "einen Stand deines Tagebuchs – nur lokal in deinem Journal-Ordner, nichts wird "
                "hochgeladen.")
            return
        if self.tab is None:
            self.summary.setText("Keine Woche geöffnet.")
            return
        try:
            self.versions = self.git.history(self.tab.path)
        except GitError as e:
            self.summary.setText(f"Git-Fehler: {e}")
            return
        if not self.versions:
            self.summary.setText(f"Von {self.tab.title} gibt es noch keine gespeicherte Version. "
                                 "Die erste entsteht ein paar Minuten nach dem Schreiben.")
            self.diff.clear()
            self.restore_btn.setEnabled(False)
            return
        n = len(self.versions)
        self.summary.setText(f"{n} {'Version' if n == 1 else 'Versionen'} von {self.tab.title}")
        for v in self.versions:
            item = QListWidgetItem(f"{WEEKDAY_SHORT[v.when.weekday()]} {v.when:%d.%m.%Y %H:%M}   {v.message}")
            item.setToolTip(f"{v.message}\n{v.short}")
            self.list.addItem(item)
        idx = next((i for i, v in enumerate(self.versions) if keep and v.sha == keep.sha), 0)
        self.list.setCurrentRow(idx)
        self.show_diff()

    def show_diff(self) -> None:
        v = self.selected()
        if v is None or self.tab is None or self.git is None:
            self.diff.clear()
            self.restore_btn.setEnabled(False)
            return
        old = self.git.text_at(v.sha, self.tab.path)
        if old is None:
            self.diff.setHtml("<p><i>In dieser Version gab es die Datei noch nicht.</i></p>")
            self.restore_btn.setEnabled(False)
            return
        self.restore_btn.setEnabled(old != self.tab.text())
        self.diff.setHtml(diff_html(old, self.tab.text(), self.full.isChecked()))

    def _restore(self) -> None:
        v = self.selected()
        if v is None or self.tab is None:
            return
        old = self.git.text_at(v.sha, self.tab.path)
        if old is not None:
            self.restoreRequested.emit(old, v)
