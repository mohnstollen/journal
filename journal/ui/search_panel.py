"""Seitenleiste für die Volltextsuche."""

from __future__ import annotations

import re

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QLineEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..core.search import SearchHit, search
from ..core.store import JournalStore

CONTEXT = 40
WEEKDAY_DE = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")


def snippet(hit: SearchHit) -> str:
    text = hit.line_text
    start = max(0, hit.column - CONTEXT)
    end = min(len(text), hit.column + hit.length + CONTEXT)
    return ("…" if start else "") + text[start:end].strip() + ("…" if end < len(text) else "")


class SearchPanel(QWidget):
    hitActivated = Signal(object)  # SearchHit

    def __init__(self, store: JournalStore, parent=None):
        super().__init__(parent)
        self.store = store
        self.query = QLineEdit()
        self.query.setPlaceholderText("In allen Wochen suchen …")
        self.query.setClearButtonEnabled(True)
        self.regex = QCheckBox("Regex")
        self.case = QCheckBox("Aa")
        self.case.setToolTip("Groß-/Kleinschreibung beachten")
        self.summary = QLabel()
        self.results = QTreeWidget()
        self.results.setHeaderHidden(True)
        self.results.setUniformRowHeights(True)

        opts = QHBoxLayout()
        opts.addWidget(self.regex)
        opts.addWidget(self.case)
        opts.addStretch(1)
        opts.addWidget(self.summary)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(self.query)
        lay.addLayout(opts)
        lay.addWidget(self.results, 1)

        self._timer = QTimer(self, singleShot=True, interval=350)
        self._timer.timeout.connect(self.run)
        self.query.textChanged.connect(lambda: self._timer.start())
        self.query.returnPressed.connect(self.run)
        self.regex.toggled.connect(self.run)
        self.case.toggled.connect(self.run)
        self.results.itemActivated.connect(self._activated)
        self.results.itemClicked.connect(self._activated)

    def focus(self, text: str = "") -> None:
        if text:
            self.query.setText(text)
        self.query.setFocus()
        self.query.selectAll()

    def run(self) -> None:
        self._timer.stop()
        self.results.clear()
        q = self.query.text()
        if len(q) < 2 and not self.regex.isChecked():
            self.summary.setText("")
            return
        try:
            hits = search(self.store, q, regex=self.regex.isChecked(),
                          case_sensitive=self.case.isChecked())
        except re.error as e:
            self.summary.setText(f"Regex-Fehler: {e.msg}")
            return
        groups: dict = {}
        for hit in hits:
            parent = groups.get(hit.week)
            if parent is None:
                parent = QTreeWidgetItem([f"{hit.week}"])
                parent.setFirstColumnSpanned(True)
                font = parent.font(0)
                font.setBold(True)
                parent.setFont(0, font)
                groups[hit.week] = parent
                self.results.addTopLevelItem(parent)
            day = f"{WEEKDAY_DE[hit.day.weekday()]} {hit.day:%d.%m.}  " if hit.day else ""
            item = QTreeWidgetItem(parent, [day + snippet(hit)])
            item.setToolTip(0, hit.line_text)
            item.setData(0, Qt.UserRole, hit)
        for parent in groups.values():
            parent.setText(0, f"{parent.text(0)}  ({parent.childCount()})")
        self.results.expandAll()
        weeks = len(groups)
        self.summary.setText(f"{len(hits)} Treffer in {weeks} Wochen" if hits else "keine Treffer")

    def _activated(self, item: QTreeWidgetItem) -> None:
        hit = item.data(0, Qt.UserRole)
        if hit is None and item.childCount():
            hit = item.child(0).data(0, Qt.UserRole)
        if hit is not None:
            self.hitActivated.emit(hit)

