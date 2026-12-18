"""UI-Tests: Versionierung einschalten, Versionen ansehen, wiederherstellen."""

import os
from datetime import date

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtCore")
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from journal.core.versioning import git_available  # noqa: E402
from journal.core.weeks import IsoWeek, day_heading  # noqa: E402
from journal.ui.versions import diff_html  # noqa: E402

pytestmark = pytest.mark.skipif(not git_available(), reason="git nicht installiert")


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[commit]\n\tgpgsign = true\n[gpg]\n\tprogram = /nicht/vorhanden\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    from journal.ui.main_window import MainWindow
    root = tmp_path / "j"
    p = root / "2026" / "KW51.md"
    p.parent.mkdir(parents=True)
    p.write_text(f"{day_heading(date(2026, 12, 14))}\nErster Entwurf.\n", encoding="utf-8")
    (root / ".stfolder").mkdir()                       # wie ein Syncthing-Ordner
    win = MainWindow(root, QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    win.resize(1200, 800)
    win.show()
    win.open_week(IsoWeek(2026, 51))
    win.test_path = p
    yield win
    win.save_all()
    win.close()


def answer(monkeypatch, reply):
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or reply)
    return asked


def test_off_by_default_and_cancel(window, monkeypatch):
    root = window.store.root
    assert not window.versioning_on and not (root / ".git").exists()
    assert not window.act_version_now.isEnabled()
    window.act_versions.trigger()
    assert window.versions.enable_btn.isVisible()
    asked = answer(monkeypatch, QMessageBox.No)
    window.act_versioning.trigger()
    assert asked and "nichts hochgeladen" in asked[0]
    assert not (root / ".git").exists() and not window.act_versioning.isChecked()


def test_enable_commit_restore(window, monkeypatch):
    root = window.store.root
    answer(monkeypatch, QMessageBox.Yes)
    window.act_versions.trigger()
    window.versions.enable_btn.click()
    assert window.versioning_on and (root / ".git").is_dir()
    assert "/.git" in (root / ".stignore").read_text()
    assert window.git._run("log", "-1", "--format=%s").strip() == "Versionierung eingerichtet"

    tab = window.current_tab()
    tab.editor.appendPlainText("Zweiter Satz mit mehr Wörtern.")
    tab.save()
    assert window._git_timer.isActive()               # Version folgt nach ein paar Minuten
    assert window.commit_version() == "KW51 2026: +5 Wörter"
    assert not window._git_timer.isActive()
    assert window.commit_version() is None

    panel = window.versions
    assert panel.list.count() == 2
    assert panel.summary.text() == "2 Versionen von KW51 2026"
    panel.list.setCurrentRow(1)                        # Stand beim Einrichten
    html = panel.diff.toHtml()
    assert "Zweiter Satz" in html and panel.restore_btn.isEnabled()
    panel.restore_btn.click()
    assert tab.text() == f"{day_heading(date(2026, 12, 14))}\nErster Entwurf.\n"
    assert window.test_path.read_text(encoding="utf-8") == tab.text()
    assert not panel.restore_btn.isEnabled()          # identisch mit aktuellem Text
    tab.editor.undo()                                  # Strg+Z holt den neueren Text zurück
    assert "Zweiter Satz" in tab.text()


def test_close_commits_and_disable_keeps_history(window, monkeypatch):
    answer(monkeypatch, QMessageBox.Yes)
    window.set_versioning(True)
    tab = window.current_tab()
    tab.editor.appendPlainText("Kurz vor dem Beenden.")
    window.close()                                     # speichert und legt Version an
    assert "+4 Wörter" in window.git._run("log", "-1", "--format=%s")
    window.set_versioning(False)
    assert not window.versioning_on
    assert (window.store.root / ".git").is_dir()       # Geschichte bleibt erhalten
    tab.editor.appendPlainText("ohne Versionierung")
    tab.save()
    assert not window._git_timer.isActive()


def test_git_missing(app, tmp_path, monkeypatch):
    import journal.ui.main_window as mw
    monkeypatch.setattr(mw, "git_available", lambda: False)
    win = mw.MainWindow(tmp_path, QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    assert not win.act_versioning.isEnabled()
    assert "nicht installiert" in win.act_versioning.toolTip()
    win.close()


def test_diff_html():
    h = diff_html("a\nb\nc", "a\nB\nc\nd")
    assert "− b" in h and "+ B" in h and "+ d" in h
    assert "Keine Unterschiede" in diff_html("x", "x")
    many = "\n".join(str(i) for i in range(50))
    short = diff_html(many, many.replace("25", "fünfundzwanzig"))
    assert "− 25" in short and "⋯" not in short and "10" not in short   # nur Umgebung
