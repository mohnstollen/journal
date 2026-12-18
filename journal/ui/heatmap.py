"""Kalender-Heatmap im GitHub-Stil: Farbe = Textmenge pro Tag, Klick springt hin.

Ist das Widget breiter als hoch, laufen die Wochen waagerecht (wie bei GitHub),
sonst senkrecht – so passt die Heatmap unten ins Fenster und in eine Seitenleiste.
"""

from __future__ import annotations

from bisect import bisect_left
from datetime import date, timedelta

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QSizePolicy, QToolButton, QToolTip, QVBoxLayout, QWidget,
)

from ..core.index import JournalIndex, streaks

LEVEL_COLORS = ("#9be9a8", "#40c463", "#30a14e", "#216e39")
MONTH_SHORT = ("Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez")
WEEKDAY_SHORT = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
MAX_PITCH = 22.0


def thresholds(values: list[int]) -> list[int]:
    """Grenzen für 4 Stufen: Quartile der Tage mit Text (passt sich deinem
    Schreibumfang an, statt feste Wortzahlen vorzugeben)."""
    v = sorted(x for x in values if x > 0)
    if not v:
        return [0, 0, 0]
    return [v[min(len(v) - 1, int(len(v) * q))] for q in (0.25, 0.5, 0.75)]


def level(count: int, limits: list[int]) -> int:
    """0 = nichts, 1–4 = wenig bis viel."""
    if count <= 0:
        return 0
    return min(4, 1 + bisect_left(limits, count))


def fmt_int(n: int) -> str:
    return f"{n:,}".replace(",", ".")


class HeatmapWidget(QWidget):
    dayClicked = Signal(object)  # date

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.year = date.today().year
        self.counts: dict[date, int] = {}
        self.limits = [0, 0, 0]
        self.today = date.today()

    def set_data(self, counts: dict[date, int], year: int, today: date | None = None) -> None:
        self.counts = counts
        self.year = year
        self.limits = thresholds(list(counts.values()))
        self.today = today or date.today()
        self.update()

    # --- Geometrie ---------------------------------------------------------

    @property
    def start(self) -> date:
        jan1 = date(self.year, 1, 1)
        return jan1 - timedelta(days=jan1.weekday())

    @property
    def columns(self) -> int:
        return (date(self.year, 12, 31) - self.start).days // 7 + 1

    @property
    def horizontal(self) -> bool:
        return self.width() >= self.height()

    def _layout(self) -> tuple[float, float, float]:
        """(Abstand zwischen Zellen, x-Ursprung, y-Ursprung)"""
        if self.horizontal:
            left, top = 28.0, 18.0
            pitch = min((self.width() - left - 4) / self.columns, (self.height() - top - 4) / 7, MAX_PITCH)
            x0 = left + max(0.0, (self.width() - left - 4 - pitch * self.columns) / 2)
            return pitch, x0, top
        left, top = 34.0, 18.0
        pitch = min((self.width() - left - 4) / 7, (self.height() - top - 4) / self.columns, MAX_PITCH)
        x0 = left + max(0.0, (self.width() - left - 4 - pitch * 7) / 2)
        return pitch, x0, top

    def _pos(self, week: int, weekday: int) -> tuple[float, float, float]:
        pitch, x0, y0 = self._layout()
        if self.horizontal:
            return x0 + week * pitch, y0 + weekday * pitch, pitch
        return x0 + weekday * pitch, y0 + week * pitch, pitch

    def cell_rect(self, d: date) -> QRectF:
        x, y, pitch = self._pos((d - self.start).days // 7, d.weekday())
        size = max(2.0, pitch * 0.82)
        return QRectF(x, y, size, size)

    def day_at(self, p: QPointF) -> date | None:
        pitch, x0, y0 = self._layout()
        if pitch <= 0:
            return None
        a, b = int((p.x() - x0) // pitch), int((p.y() - y0) // pitch)
        week, weekday = (a, b) if self.horizontal else (b, a)
        if not (0 <= weekday < 7 and 0 <= week < self.columns):
            return None
        d = self.start + timedelta(days=week * 7 + weekday)
        if d.year != self.year or not self.cell_rect(d).adjusted(-1, -1, 1, 1).contains(p):
            return None
        return d

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(int(28 + 54 * 16), int(18 + 7 * 16 + 4))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(120, 100)

    # --- Zeichnen ----------------------------------------------------------

    def color_for(self, d: date) -> QColor:
        lvl = level(self.counts.get(d, 0), self.limits)
        if lvl:
            return QColor(LEVEL_COLORS[lvl - 1])
        c = QColor(self.palette().color(QPalette.WindowText))
        c.setAlpha(12 if d > self.today else 28)
        return c

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        text = self.palette().color(QPalette.WindowText)
        font = QFont(self.font())
        font.setPointSizeF(max(7.0, font.pointSizeF() * 0.8))
        p.setFont(font)
        pitch, x0, y0 = self._layout()
        radius = max(1.0, pitch * 0.15)

        d = date(self.year, 1, 1)
        end = date(self.year, 12, 31)
        while d <= end:
            r = self.cell_rect(d)
            p.setPen(Qt.NoPen)
            p.setBrush(self.color_for(d))
            p.drawRoundedRect(r, radius, radius)
            if d == self.today:
                p.setPen(QPen(text, 1.5))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(r.adjusted(-1, -1, 1, 1), radius, radius)
            d += timedelta(days=1)

        p.setPen(text)
        fm = p.fontMetrics()
        for m in range(12):
            first = date(self.year, m + 1, 1)
            week = (first - self.start).days // 7
            x, y, _ = self._pos(week, 0)
            if self.horizontal:
                p.drawText(QPointF(x, y0 - 5), MONTH_SHORT[m])
            else:
                p.drawText(QPointF(max(2.0, x0 - fm.horizontalAdvance("Mär") - 6), y + fm.ascent()),
                           MONTH_SHORT[m])
        for wd in (0, 2, 4, 6) if self.horizontal or pitch < 14 else range(7):
            x, y, _ = self._pos(0, wd)
            label = WEEKDAY_SHORT[wd]
            if self.horizontal:
                p.drawText(QPointF(2, y + pitch * 0.82 / 2 + fm.ascent() / 2 - 1), label)
            else:
                p.drawText(QPointF(x, y0 - 5), label)
        p.end()

    # --- Maus --------------------------------------------------------------

    def mouseMoveEvent(self, e: QMouseEvent) -> None:  # noqa: N802
        d = self.day_at(e.position())
        if d is None:
            QToolTip.hideText()
            self.unsetCursor()
            return
        n = self.counts.get(d, 0)
        words = "keine Einträge" if not n else ("1 Wort" if n == 1 else f"{fmt_int(n)} Wörter")
        QToolTip.showText(e.globalPosition().toPoint(),
                          f"{WEEKDAY_SHORT[d.weekday()]} {d:%d.%m.%Y} · {words}", self)
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, e: QMouseEvent) -> None:  # noqa: N802
        if e.button() == Qt.LeftButton:
            d = self.day_at(e.position())
            if d is not None:
                self.dayClicked.emit(d)


class HeatmapPanel(QWidget):
    dayClicked = Signal(object)

    def __init__(self, index: JournalIndex, parent=None):
        super().__init__(parent)
        self.index = index
        self.year = date.today().year
        self.heatmap = HeatmapWidget()
        self.heatmap.dayClicked.connect(self.dayClicked)

        self.prev_btn = QToolButton(text="◀", autoRaise=True)
        self.next_btn = QToolButton(text="▶", autoRaise=True)
        self.prev_btn.setToolTip("Voriges Jahr")
        self.next_btn.setToolTip("Nächstes Jahr")
        self.year_label = QLabel()
        f = self.year_label.font()
        f.setBold(True)
        self.year_label.setFont(f)
        self.stats = QLabel()
        self.stats.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.stats.setWordWrap(True)
        legend = QLabel("weniger " + "".join(
            f'<span style="color:{c}">■</span>' for c in ("#d0d0d0", *LEVEL_COLORS)) + " mehr")
        legend.setToolTip("Stufen = Viertel deiner Tage mit Text, gemessen in Wörtern")

        head = QHBoxLayout()
        head.addWidget(self.prev_btn)
        head.addWidget(self.year_label)
        head.addWidget(self.next_btn)
        head.addStretch(1)
        head.addWidget(legend)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.addLayout(head)
        lay.addWidget(self.stats)
        lay.addWidget(self.heatmap, 1)

        self.prev_btn.clicked.connect(lambda: self.set_year(self.year - 1))
        self.next_btn.clicked.connect(lambda: self.set_year(self.year + 1))

    def set_year(self, year: int) -> None:
        self.year = year
        self.refresh()

    def refresh(self) -> None:
        words = self.index.day_words()
        today = date.today()
        self.heatmap.set_data(words, self.year, today)
        years = [d.year for d in words] or [today.year]
        self.prev_btn.setEnabled(self.year > min(min(years), today.year))
        self.next_btn.setEnabled(self.year < max(max(years), today.year))
        self.year_label.setText(str(self.year))
        st = self.index.year_stats(self.year, words)
        current, _ = streaks(set(words), today)
        parts = [f"{st.days} Tage geschrieben", f"{fmt_int(st.words)} Wörter"]
        if st.days:
            parts.append(f"⌀ {fmt_int(st.average)} pro Tag")
            parts.append(f"längste Serie {st.longest_streak} Tage")
        if self.year == today.year:
            parts.append(f"aktuelle Serie {current} {'Tag' if current == 1 else 'Tage'}")
        # Umbruch nur zwischen den Angaben, nicht mitten in "⌀ 93 pro Tag"
        self.stats.setText(" · ".join(part.replace(" ", "\u00a0") for part in parts))
