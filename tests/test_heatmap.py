"""Kalender-Heatmap: Stufen, Geometrie in beiden Ausrichtungen, Klick."""

import os
from datetime import date, timedelta

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtCore")
from PySide6.QtCore import QPointF, QSettings, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from journal.core.weeks import IsoWeek, day_heading  # noqa: E402
from journal.ui.heatmap import HeatmapWidget, level, thresholds  # noqa: E402


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


def test_levels():
    limits = thresholds([0, 10, 20, 30, 40, 50, 60, 70, 80])
    assert limits == [30, 50, 70]
    assert [level(n, limits) for n in (0, 1, 30, 31, 50, 70, 71, 500)] == [0, 1, 1, 2, 2, 3, 4, 4]
    assert thresholds([]) == [0, 0, 0]
    assert level(5, thresholds([5])) == 1             # ein einziger Tag -> sichtbar


@pytest.mark.parametrize("size", [(1000, 200), (220, 900)])   # quer und hochkant
def test_geometry_roundtrip(app, size):
    w = HeatmapWidget()
    w.resize(*size)
    w.set_data({}, 2026, date(2026, 12, 18))
    assert w.horizontal == (size[0] >= size[1])
    assert w.columns == 53                             # 29.12.2025 (Mo) … 31.12.2026
    d = date(2026, 1, 1)
    seen = set()
    while d.year == 2026:
        r = w.cell_rect(d)
        assert w.rect().contains(r.toAlignedRect()), d
        assert w.day_at(r.center()) == d
        seen.add((round(r.x()), round(r.y())))
        d += timedelta(days=1)
    assert len(seen) == 365                            # keine Überlappung
    assert w.day_at(w.cell_rect(date(2026, 1, 1)).center() - QPointF(w._layout()[0] * 3, 0)
                    if w.horizontal else QPointF(1, 1)) is None   # vor dem 1.1. bzw. Rand


def test_click_opens_day(app, tmp_path):
    from journal.ui.main_window import MainWindow
    root = tmp_path / "j"
    day = date(2025, 3, 12)
    w = IsoWeek.of(day)
    p = root / "2025" / f"{w.label}.md"
    p.parent.mkdir(parents=True)
    p.write_text("".join(f"{day_heading(d)}\n{'Text ' * (i + 1)}\n\n" for i, d in enumerate(w.days())),
                 encoding="utf-8")
    win = MainWindow(root, QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    win.resize(1300, 800)
    win.show()
    win.act_heatmap.trigger()
    panel = win.heatmap
    panel.set_year(2025)
    QApplication.processEvents()
    assert panel.year_label.text() == "2025"
    stats = panel.stats.text().replace("\xa0", " ")
    assert "7 Tage geschrieben" in stats
    assert "28 Wörter" in stats
    assert "längste Serie 7 Tage" in stats
    hm = panel.heatmap
    assert level(hm.counts[w.days()[6]], hm.limits) == 4
    assert level(hm.counts[w.days()[0]], hm.limits) == 1

    QTest.mouseClick(hm, Qt.LeftButton, Qt.NoModifier, hm.cell_rect(day).center().toPoint())
    tab = win.current_tab()
    assert tab is not None and tab.week == w
    assert tab.editor.textCursor().block().text() == day_heading(day)

    QTest.mouseClick(hm, Qt.LeftButton, Qt.NoModifier, hm.cell_rect(date(2025, 8, 1)).center().toPoint())
    assert win.tabs.count() == 1                       # Woche existiert nicht -> nur Hinweis
    assert "noch nicht angelegt" in win.statusBar().currentMessage()
    win.close()
