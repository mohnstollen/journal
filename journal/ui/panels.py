"""Seitenleisten: An diesem Tag, offene Todos, #tags & @personen."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, Qt, QTimer, QUrl, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QDateEdit, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSplitter,
    QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..core.index import DayEntry, JournalIndex, Todo
from ..core.weeks import IsoWeek

WEEKDAY_SHORT = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
WEEKDAY_LONG = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
MONTH_DE = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
            "September", "Oktober", "November", "Dezember")


@dataclass(frozen=True)
class Jump:
    path: Path
    week: IsoWeek | None
    line: int
    column: int = 0
    length: int = 0
    top: bool = False


def short_day(d: date | None) -> str:
    return f"{WEEKDAY_SHORT[d.weekday()]} {d:%d.%m.%Y}" if d else "Vorspann"


def clip(text: str, n: int = 90) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"


def bold(item: QTreeWidgetItem) -> None:
    f = item.font(0)
    f.setBold(True)
    item.setFont(0, f)


def _vbox(widget: QWidget) -> QVBoxLayout:
    lay = QVBoxLayout(widget)
    lay.setContentsMargins(4, 4, 4, 4)
    return lay


# --------------------------------------------------------------------------
# An diesem Tag
# --------------------------------------------------------------------------

class OnThisDayPanel(QWidget):
    jumpRequested = Signal(object)
    cursorDayRequested = Signal()

    def __init__(self, index: JournalIndex, parent=None):
        super().__init__(parent)
        self.index = index
        self._entries: list[DayEntry] = []

        self.date = QDateEdit(QDate.currentDate())
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("dd.MM.yyyy")
        self.date.calendarWidget().setFirstDayOfWeek(Qt.Monday)
        today_btn = QPushButton("Heute")
        cursor_btn = QPushButton("Tag am Cursor")
        cursor_btn.setToolTip("Datum des Tages übernehmen, in dem der Cursor gerade steht")
        self.browser = QTextBrowser()
        self.browser.setOpenLinks(False)
        self.browser.document().setDocumentMargin(8)

        row = QHBoxLayout()
        row.addWidget(self.date, 1)
        row.addWidget(today_btn)
        row.addWidget(cursor_btn)
        lay = _vbox(self)
        lay.addLayout(row)
        lay.addWidget(self.browser, 1)

        self.date.dateChanged.connect(self.refresh)
        today_btn.clicked.connect(lambda: self.set_date(date.today()))
        cursor_btn.clicked.connect(self.cursorDayRequested)
        self.browser.anchorClicked.connect(self._anchor)

    @property
    def day(self) -> date:
        q = self.date.date()
        return date(q.year(), q.month(), q.day())

    def set_date(self, d: date) -> None:
        if d != self.day:
            self.date.setDate(QDate(d.year, d.month, d.day))
        else:
            self.refresh()

    def refresh(self) -> None:
        d = self.day
        self._entries = self.index.on_this_day(d)
        parts = [f"### {d.day}. {MONTH_DE[d.month - 1]} in früheren Jahren\n"]
        if not self._entries:
            parts.append("*Keine Einträge an diesem Tag in früheren Jahren.*")
        for i, e in enumerate(self._entries):
            years = d.year - e.day.year
            ago = "vor 1 Jahr" if years == 1 else f"vor {years} Jahren"
            parts.append(
                f"---\n\n#### {e.day.year} · {ago}\n\n"
                f"[{WEEKDAY_LONG[e.day.weekday()]}, {e.day:%d.%m.%Y} · {e.week.label} öffnen](jump:{i})\n\n"
                f"{e.text}\n"
            )
        self.browser.setMarkdown("\n".join(parts))

    def _anchor(self, url: QUrl) -> None:
        if url.scheme() == "jump":
            e = self._entries[int(url.path())]
            self.jumpRequested.emit(Jump(e.path, e.week, e.line, top=True))


# --------------------------------------------------------------------------
# Offene Todos
# --------------------------------------------------------------------------

class TodoPanel(QWidget):
    jumpRequested = Signal(object)
    todoChecked = Signal(object)   # Todo
    countChanged = Signal(int)

    def __init__(self, index: JournalIndex, parent=None):
        super().__init__(parent)
        self.index = index
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Todos filtern …")
        self.filter.setClearButtonEnabled(True)
        self.summary = QLabel()
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setToolTip("Haken setzen = in der Datei als erledigt markieren ([x])")
        lay = _vbox(self)
        lay.addWidget(self.filter)
        lay.addWidget(self.summary)
        lay.addWidget(self.tree, 1)
        self._checking = False

        self.filter.textChanged.connect(self.refresh)
        self.tree.itemChanged.connect(self._item_changed)
        self.tree.itemClicked.connect(self._item_clicked)
        self.tree.itemActivated.connect(self._item_clicked)

    def refresh(self) -> None:
        todos = self.index.todos()
        self.countChanged.emit(len(todos))
        needle = self.filter.text().strip().lower()
        shown = [t for t in todos if needle in t.text.lower()] if needle else todos
        self.tree.blockSignals(True)
        self.tree.clear()
        groups: dict = {}
        for t in shown:
            key = (t.week, t.path)
            parent = groups.get(key)
            if parent is None:
                parent = QTreeWidgetItem([str(t.week) if t.week else t.path.name])
                bold(parent)
                self.tree.addTopLevelItem(parent)
                groups[key] = parent
            item = QTreeWidgetItem(parent, [f"{t.text or '(leer)'}"])
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(0, Qt.Unchecked)
            item.setToolTip(0, f"{short_day(t.day)}\n{t.line_text.strip()}")
            item.setData(0, Qt.UserRole, t)
        for parent in groups.values():
            parent.setText(0, f"{parent.text(0)}  ({parent.childCount()})")
        self.tree.expandAll()
        self.tree.blockSignals(False)
        if needle:
            self.summary.setText(f"{len(shown)} von {len(todos)} offenen Todos")
        else:
            self.summary.setText(f"{len(todos)} offene Todos" if todos else "Keine offenen Todos 🎉")

    def _item_changed(self, item: QTreeWidgetItem) -> None:
        todo = item.data(0, Qt.UserRole)
        if isinstance(todo, Todo) and item.checkState(0) == Qt.Checked:
            self._checking = True
            # erst nach dem Klick verarbeiten – die Liste wird dabei neu aufgebaut
            QTimer.singleShot(0, lambda: self.todoChecked.emit(todo))

    def _item_clicked(self, item: QTreeWidgetItem) -> None:
        if self._checking:          # Klick war auf die Checkbox
            self._checking = False
            return
        todo = item.data(0, Qt.UserRole)
        if isinstance(todo, Todo):
            self.jumpRequested.emit(Jump(todo.path, todo.week, todo.line, len(todo.line_text)))


# --------------------------------------------------------------------------
# Tags & Personen
# --------------------------------------------------------------------------

class TagPanel(QWidget):
    jumpRequested = Signal(object)

    def __init__(self, index: JournalIndex, parent=None):
        super().__init__(parent)
        self.index = index
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Tags/Personen filtern …")
        self.filter.setClearButtonEnabled(True)
        self.tags = QTreeWidget()
        self.tags.setHeaderHidden(True)
        self.tags.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tags.setToolTip("Mehrere mit Strg+Klick wählen = Tage, an denen alle vorkommen")
        self.summary = QLabel()
        self.days = QTreeWidget()
        self.days.setHeaderHidden(True)
        self.days.setRootIsDecorated(False)

        bottom = QWidget()
        bl = QVBoxLayout(bottom)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(self.summary)
        bl.addWidget(self.days, 1)
        split = QSplitter(Qt.Vertical)
        split.addWidget(self.tags)
        split.addWidget(bottom)
        split.setSizes([200, 300])

        lay = _vbox(self)
        lay.addWidget(self.filter)
        lay.addWidget(split, 1)

        self.filter.textChanged.connect(self.refresh)
        self.tags.itemSelectionChanged.connect(self.show_days)
        self.days.itemClicked.connect(self._day_clicked)
        self.days.itemActivated.connect(self._day_clicked)

    def selected_keys(self) -> set[tuple[str, str]]:
        return {it.data(0, Qt.UserRole) for it in self.tags.selectedItems()
                if it.data(0, Qt.UserRole) is not None}

    def refresh(self) -> None:
        keep = self.selected_keys()
        needle = self.filter.text().strip().lstrip("#@").lower()
        self.tags.blockSignals(True)
        self.tags.clear()
        for kind, title in (("#", "Tags"), ("@", "Personen")):
            summaries = [s for s in self.index.tags(kind) if needle in s.key]
            group = QTreeWidgetItem([f"{title}  ({len(summaries)})"])
            group.setFlags(Qt.ItemIsEnabled)
            bold(group)
            self.tags.addTopLevelItem(group)
            for s in summaries:
                item = QTreeWidgetItem(group, [f"{s.label}   {s.days}"])
                item.setData(0, Qt.UserRole, (s.kind, s.key))
                item.setData(0, Qt.UserRole + 1, s.label)
                item.setToolTip(0, f"{s.label}: an {s.days} Tagen, {s.count}× erwähnt")
                if (s.kind, s.key) in keep:
                    item.setSelected(True)
            group.setExpanded(True)
        self.tags.blockSignals(False)
        self.show_days()

    def select(self, kind: str, name: str) -> bool:
        """Wählt genau diesen Tag aus (z. B. nach Strg+Klick im Editor)."""
        self.filter.clear()
        key = (kind, name.lower())
        for i in range(self.tags.topLevelItemCount()):
            group = self.tags.topLevelItem(i)
            for j in range(group.childCount()):
                item = group.child(j)
                if item.data(0, Qt.UserRole) == key:
                    self.tags.clearSelection()
                    item.setSelected(True)
                    self.tags.scrollToItem(item)
                    return True
        return False

    def show_days(self) -> None:
        keys = self.selected_keys()
        self.days.clear()
        if not keys:
            self.summary.setText("Tag oder Person wählen …")
            return
        entries = self.index.days_with_tags(keys)
        names = " + ".join(sorted(it.data(0, Qt.UserRole + 1) for it in self.tags.selectedItems()
                                  if it.data(0, Qt.UserRole + 1)))
        self.summary.setText(f"{names}: {len(entries)} {'Tag' if len(entries) == 1 else 'Tage'}")
        for e in entries:
            hit = e.hits[0]
            when = f"{short_day(e.day)}" if e.day else f"{e.week or e.path.name} (Vorspann)"
            item = QTreeWidgetItem([f"{when}   {clip(hit.line_text.strip(), 70)}"])
            item.setToolTip(0, clip(e.text, 600) if e.text else hit.line_text)
            item.setData(0, Qt.UserRole, Jump(hit.path, hit.week, hit.line, hit.column, len(hit.name) + 1))
            self.days.addTopLevelItem(item)

    def _day_clicked(self, item: QTreeWidgetItem) -> None:
        jump = item.data(0, Qt.UserRole)
        if jump is not None:
            self.jumpRequested.emit(jump)


# --------------------------------------------------------------------------
# Backlinks
# --------------------------------------------------------------------------

class BacklinkPanel(QWidget):
    """Wer verweist auf die gerade offene Woche?"""

    jumpRequested = Signal(object)

    def __init__(self, index: JournalIndex, parent=None):
        super().__init__(parent)
        self.index = index
        self.week: IsoWeek | None = None
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        lay = _vbox(self)
        lay.addWidget(self.summary)
        lay.addWidget(self.tree, 1)
        self.tree.itemClicked.connect(self._clicked)
        self.tree.itemActivated.connect(self._clicked)

    def set_week(self, week: IsoWeek | None) -> None:
        self.week = week
        self.refresh()

    def refresh(self) -> None:
        self.tree.clear()
        if self.week is None:
            self.summary.setText("Keine Woche geöffnet.")
            return
        links = self.index.backlinks(self.week)
        if not links:
            self.summary.setText(f"Keine Verweise auf {self.week}.\n"
                                 f"Verlinken mit [[{self.week.year}/{self.week.label}]] "
                                 "oder [[JJJJ-MM-TT]] für einen Tag.")
            return
        sources = len({h.path for h in links})
        self.summary.setText(f"{len(links)} {'Verweis' if len(links) == 1 else 'Verweise'} auf "
                             f"{self.week} aus {sources} {'Woche' if sources == 1 else 'Wochen'}")
        groups: dict = {}
        for h in links:
            parent = groups.get(h.path)
            if parent is None:
                parent = QTreeWidgetItem([str(h.week) if h.week else h.path.name])
                bold(parent)
                self.tree.addTopLevelItem(parent)
                groups[h.path] = parent
            target = f"→ {short_day(h.target.day)}  " if h.target.day else ""
            item = QTreeWidgetItem(parent, [f"{short_day(h.day)}   {target}{clip(h.line_text.strip(), 80)}"])
            item.setToolTip(0, h.line_text.strip())
            item.setData(0, Qt.UserRole, Jump(h.path, h.week, h.line, h.column, h.length))
        self.tree.expandAll()

    def _clicked(self, item: QTreeWidgetItem) -> None:
        jump = item.data(0, Qt.UserRole)
        if jump is not None:
            self.jumpRequested.emit(jump)
