"""Dialog 'Woche öffnen / anlegen' – Rückschau und Template in einem."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCalendarWidget, QDialog, QDialogButtonBox, QFormLayout, QLabel, QSpinBox, QVBoxLayout,
)

from ..core.store import JournalStore
from ..core.weeks import IsoWeek, weeks_in_year


class WeekDialog(QDialog):
    """Ergebnis: ``self.week`` und ``self.create`` (True = aus Template anlegen)."""

    def __init__(self, store: JournalStore, initial: IsoWeek | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Woche öffnen")
        self.store = store
        self.create = False
        initial = initial or IsoWeek.today()

        self.year = QSpinBox()
        self.year.setRange(1900, 2200)
        self.year.setValue(initial.year)
        self.week_spin = QSpinBox()
        self.week_spin.setPrefix("KW ")
        self.week_spin.setRange(1, weeks_in_year(initial.year))
        self.week_spin.setValue(initial.week)
        self.range_label = QLabel()
        self.status = QLabel()

        self.calendar = QCalendarWidget()
        self.calendar.setFirstDayOfWeek(Qt.Monday)
        self.calendar.setVerticalHeaderFormat(QCalendarWidget.ISOWeekNumbers)
        self.calendar.setGridVisible(True)

        form = QFormLayout()
        form.addRow("Jahr:", self.year)
        form.addRow("Woche:", self.week_spin)
        form.addRow("Zeitraum:", self.range_label)
        form.addRow("", self.status)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.open_btn = self.buttons.addButton("Öffnen", QDialogButtonBox.AcceptRole)
        self.create_btn = self.buttons.addButton("Aus Template anlegen", QDialogButtonBox.AcceptRole)
        self.open_btn.clicked.connect(lambda: self._finish(False))
        self.create_btn.clicked.connect(lambda: self._finish(True))
        self.buttons.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.calendar)
        lay.addWidget(self.buttons)

        self.year.valueChanged.connect(self._year_changed)
        self.week_spin.valueChanged.connect(self._refresh)
        self.calendar.clicked.connect(self._date_clicked)
        self._refresh()

    @property
    def week(self) -> IsoWeek:
        return IsoWeek(self.year.value(), self.week_spin.value())

    def _year_changed(self) -> None:
        self.week_spin.setMaximum(weeks_in_year(self.year.value()))
        self._refresh()

    def _date_clicked(self, qdate: QDate) -> None:
        w = IsoWeek.of(date(qdate.year(), qdate.month(), qdate.day()))
        self.year.blockSignals(True)
        self.year.setValue(w.year)
        self.year.blockSignals(False)
        self.week_spin.setMaximum(weeks_in_year(w.year))
        self.week_spin.setValue(w.week)
        self._refresh()

    def _refresh(self) -> None:
        w = self.week
        self.range_label.setText(w.range_text())
        exists = self.store.exists(w)
        rel = self.store.path_for(w).relative_to(self.store.root)
        self.status.setText(f"✔ vorhanden: {rel}" if exists else f"– noch nicht angelegt ({rel})")
        self.open_btn.setVisible(exists)
        self.create_btn.setVisible(not exists)
        (self.open_btn if exists else self.create_btn).setDefault(True)
        m = w.monday
        self.calendar.blockSignals(True)
        self.calendar.setSelectedDate(QDate(m.year, m.month, m.day))
        self.calendar.blockSignals(False)

    def _finish(self, create: bool) -> None:
        self.create = create
        self.accept()
