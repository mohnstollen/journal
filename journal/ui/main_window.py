"""Hauptfenster: Baum links, Tabs in der Mitte, Suche/Gliederung als Seitenleisten."""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QFont, QKeySequence, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QDockWidget, QFileDialog, QLabel, QListWidget, QListWidgetItem, QMainWindow,
    QMessageBox, QTabWidget, QToolBar, QTreeWidget, QTreeWidgetItem,
)

from ..core.index import JournalIndex, Todo
from ..core.links import LinkTarget, parse_link_target, week_link
from ..core.search import SearchHit
from ..core import spelling
from ..core.store import JournalStore, read_text, write_text_atomic
from ..core.versioning import GitError, GitHistory, git_available
from ..core.weeks import IsoWeek, day_at_line, find_days, week_from_path
from .dialogs import WeekDialog
from .document import DocumentTab, SaveResult
from .heatmap import HeatmapPanel
from .panels import BacklinkPanel, Jump, OnThisDayPanel, TagPanel, TodoPanel
from .search_panel import WEEKDAY_DE, SearchPanel
from .versions import VersionPanel

GIT_IDLE_MS = 3 * 60 * 1000   # so lange nach dem letzten Speichern wird eine Version angelegt

WORD_RE = re.compile(r"\w+", re.UNICODE)


class MainWindow(QMainWindow):
    def __init__(self, root: Path, settings: QSettings | None = None):
        super().__init__()
        self.settings = settings or QSettings()
        self.store = JournalStore(root)
        self.preview_on = self.settings.value("preview", False, type=bool)
        self.setWindowTitle(f"Journal – {self.store.root}")
        self.resize(1200, 800)

        # Tabs
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._current_changed)
        self.setCentralWidget(self.tabs)

        # Baum
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemActivated.connect(self._tree_activated)
        self.tree.itemClicked.connect(self._tree_activated)
        self.tree_dock = self._dock("Wochen", self.tree, Qt.LeftDockWidgetArea)

        # Gliederung
        self.outline = QListWidget()
        self.outline.itemClicked.connect(self._outline_clicked)
        self.outline_dock = self._dock("Gliederung", self.outline, Qt.LeftDockWidgetArea)

        # Suche
        self.search = SearchPanel(self.store)
        self.search.hitActivated.connect(self.open_hit)
        self.search_dock = self._dock("Suche", self.search, Qt.RightDockWidgetArea)
        self.search_dock.hide()

        # Index für Todos, Tags, An diesem Tag
        self.index = JournalIndex(self.store)
        self.index.refresh()
        self.on_this_day = OnThisDayPanel(self.index)
        self.on_this_day.jumpRequested.connect(self.jump)
        self.on_this_day.cursorDayRequested.connect(self._on_this_day_from_cursor)
        self.on_this_day_dock = self._dock("An diesem Tag", self.on_this_day, Qt.RightDockWidgetArea)
        self.todos = TodoPanel(self.index)
        self.todos.jumpRequested.connect(self.jump)
        self.todos.todoChecked.connect(self.complete_todo)
        self.todo_dock = self._dock("Offene Todos", self.todos, Qt.RightDockWidgetArea)
        self.todos.countChanged.connect(
            lambda n: self.todo_dock.setWindowTitle(f"Offene Todos ({n})" if n else "Offene Todos"))
        self.tag_panel = TagPanel(self.index)
        self.tag_panel.jumpRequested.connect(self.jump)
        self.tag_dock = self._dock("Tags und Personen", self.tag_panel, Qt.RightDockWidgetArea)
        self.backlinks = BacklinkPanel(self.index)
        self.backlinks.jumpRequested.connect(self.jump)
        self.backlink_dock = self._dock("Backlinks", self.backlinks, Qt.RightDockWidgetArea)
        self._known_weeks: set[IsoWeek] = set()
        self._link_targets: list[str] = []
        # Versionierung (lokales Git, nichts wird hochgeladen)
        self.git = GitHistory(self.store.root)
        self.versions = VersionPanel()
        self.versions.git = self.git
        self.versions.enableRequested.connect(lambda: self.set_versioning(True))
        self.versions.restoreRequested.connect(self.restore_version)
        self.version_dock = self._dock("Versionen", self.versions, Qt.RightDockWidgetArea)
        self.version_dock.visibilityChanged.connect(lambda v: v and self.versions.refresh())
        self._git_timer = QTimer(self, singleShot=True, interval=GIT_IDLE_MS)
        self._git_timer.timeout.connect(lambda: self.commit_version(quiet=True))
        for dock in (self.on_this_day_dock, self.todo_dock, self.tag_dock, self.backlink_dock,
                     self.version_dock):
            self.tabifyDockWidget(self.search_dock, dock)
            dock.hide()
        self.heatmap = HeatmapPanel(self.index)
        self.heatmap.dayClicked.connect(self.open_day)
        self.heatmap_dock = self._dock("Kalender", self.heatmap, Qt.BottomDockWidgetArea)
        self.heatmap_dock.hide()
        self._index_timer = QTimer(self, singleShot=True, interval=800)
        self._index_timer.timeout.connect(self.refresh_index)

        # Statusleiste
        self.words_label = QLabel()
        self.conflict_label = QLabel()
        self.conflict_label.setStyleSheet("color: #b00020;")
        self.statusBar().addPermanentWidget(self.conflict_label)
        self.statusBar().addPermanentWidget(self.words_label)

        # Fokusmodus: dezente Anzeige unten rechts statt Statusleiste
        self.focus_mode = False
        self._pre_focus: dict = {}
        self.focus_info = QLabel(self)
        self.focus_info.setStyleSheet("color: palette(mid); padding: 4px 10px;")
        self.focus_info.hide()
        self._focus_clock = QTimer(self, interval=20_000)
        self._focus_clock.timeout.connect(self._update_focus_info)

        # Dateien beobachten (Syncthing, FeatherPad …)
        self.watcher = QFileSystemWatcher(self)
        self.watcher.fileChanged.connect(self._file_changed)
        self.watcher.directoryChanged.connect(lambda _: self._tree_timer.start())
        self._tree_timer = QTimer(self, singleShot=True, interval=500)
        self._tree_timer.timeout.connect(self.refresh_tree)
        self._outline_timer = QTimer(self, singleShot=True, interval=400)
        self._outline_timer.timeout.connect(self.refresh_outline)

        self.spell: spelling.SpellChecker | None = None
        self._build_actions()
        self.refresh_tree()
        self.refresh_panels()
        self._restore_state()
        self._apply_versioning_state()
        self._apply_spelling()
        self._announce_on_this_day()
        QApplication.instance().applicationStateChanged.connect(self._app_state_changed)

    # --- Aufbau ------------------------------------------------------------

    def _dock(self, title: str, widget, area) -> QDockWidget:
        dock = QDockWidget(title, self)
        dock.setObjectName(title)
        dock.setWidget(widget)
        self.addDockWidget(area, dock)
        return dock

    def _action(self, text: str, slot, shortcut=None, tip: str | None = None,
                checkable: bool = False) -> QAction:
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
            a.setShortcutContext(Qt.WindowShortcut)
        if tip:
            a.setToolTip(f"{tip} ({a.shortcut().toString(QKeySequence.NativeText)})" if shortcut else tip)
        a.setCheckable(checkable)
        a.triggered.connect(slot)
        self.addAction(a)
        return a

    def _build_actions(self) -> None:
        ed = self._editor_call
        A = self._action
        self.act_today = A("Heute", self.open_today, "Ctrl+T", "Aktuelle Woche öffnen, Cursor zu heute")
        self.act_week = A("Woche öffnen …", self.open_week_dialog, "Ctrl+G",
                          "Beliebige KW öffnen oder aus Template anlegen")
        self.act_prev = A("Vorige Woche", lambda: self.step_week(-1), "Alt+Left")
        self.act_next = A("Nächste Woche", lambda: self.step_week(1), "Alt+Right")
        self.act_save = A("Speichern", self.save_current, QKeySequence.Save)
        self.act_close = A("Tab schließen", lambda: self.close_tab(self.tabs.currentIndex()), "Ctrl+W")
        self.act_root = A("Journal-Ordner wählen …", self.choose_root)
        self.act_versioning = A("Versionierung (Git, nur lokal)", lambda: self.set_versioning(
            self.act_versioning.isChecked()), checkable=True)
        self.act_version_now = A("Version jetzt speichern", lambda: self.commit_version(quiet=False))
        self.act_versions = A("Versionen", lambda: self._show_dock(self.version_dock), "Ctrl+Shift+V",
                              "Frühere Stände der offenen Woche ansehen und zurückholen")
        self.act_quit = A("Beenden", self.close, QKeySequence.Quit)
        self.act_preview = A("Vorschau", self.toggle_preview, "Ctrl+E",
                             "Splitscreen Markdown | Vorschau", checkable=True)
        self.act_preview.setChecked(self.preview_on)
        self.act_focus = A("Fokus", self.toggle_focus, "F11",
                           "Fokusmodus: Vollbild, nur Text, Schreibzeile in der Mitte", checkable=True)
        self.act_focus_exit = A("Fokusmodus verlassen", lambda: self.set_focus_mode(False), "Esc")
        self.act_focus_exit.setEnabled(False)
        self.act_focus_dim = A("Im Fokusmodus übrige Absätze abdunkeln", self._focus_dim_changed,
                               checkable=True)
        self.act_focus_dim.setChecked(self.settings.value("focusDim", True, type=bool))
        self.act_search = A("Suchen …", self.show_search, "Ctrl+Shift+F", "Volltextsuche")
        self.act_refresh = A("Neu einlesen", self.refresh_tree, "F5")
        self.act_on_this_day = A("An diesem Tag", lambda: self._show_dock(self.on_this_day_dock),
                                 "Ctrl+Shift+A", "Gleicher Kalendertag in früheren Jahren")
        self.act_todos = A("Todos", lambda: self._show_dock(self.todo_dock, self.todos.filter),
                           "Ctrl+Shift+O", "Offene Todos aus allen Wochen")
        self.act_heatmap = A("Kalender", self.show_heatmap, "Ctrl+Shift+H",
                             "Kalender-Heatmap: Textmenge pro Tag, Klick springt hin")
        self.act_backlinks = A("Backlinks", lambda: self._show_dock(self.backlink_dock), "Ctrl+Shift+B",
                               "Welche Wochen verweisen auf die offene Woche? (Links: [[2025/KW12]])")
        self.act_tags = A("Tags", lambda: self._show_dock(self.tag_dock, self.tag_panel.filter),
                          "Ctrl+Shift+L", "#tags und @personen (Strg+Klick auf einen Tag im Text)")

        self.act_bold = A("F", lambda: ed("wrap", "**"), "Ctrl+B", "Fett")
        self.act_italic = A("K", lambda: ed("wrap", "*"), "Ctrl+I", "Kursiv")
        self.act_heading = A("H", lambda: ed("cycle_heading"), "Ctrl+H", "Überschrift (# → ## → ### → keine)")
        self.act_bullet = A("•", lambda: ed("toggle_line_prefix", "- "), "Ctrl+Shift+8", "Aufzählung")
        self.act_numbered = A("1.", lambda: ed("toggle_line_prefix", "", True), "Ctrl+Shift+7", "Nummerierte Liste")
        self.act_task = A("☐", lambda: ed("toggle_line_prefix", "- [ ] "), "Ctrl+Shift+C", "Checkbox")
        self.act_quote = A("❝", lambda: ed("toggle_line_prefix", "> "), "Ctrl+Shift+Q", "Zitat")
        self.act_code = A("</>", lambda: ed("insert_code"), "Ctrl+Shift+K", "Code")
        self.act_link = A("🔗", lambda: ed("insert_link"), "Ctrl+K", "Link")
        self.act_wikilink = A("[[ ]]", lambda: ed("insert_internal_link"), "Ctrl+Shift+I",
                              "Interner Link auf eine Woche oder einen Tag")
        self.act_rule = A("—", lambda: ed("insert_rule"), "Ctrl+Shift+-", "Trennlinie")
        self.act_time = A("🕑", lambda: ed("insert_timestamp"), "Ctrl+Shift+T", "Zeitstempel einfügen")
        self.act_spell = A("Rechtschreibprüfung", self._spell_toggled, "F7",
                           "Deutsche Rechtschreibung prüfen (Rechtsklick auf ein Wort: Vorschläge)",
                           checkable=True)
        self.act_spell.setChecked(self.settings.value("spellcheck", True, type=bool))

        bold_font = QFont()
        bold_font.setBold(True)
        self.act_bold.setFont(bold_font)
        italic_font = QFont()
        italic_font.setItalic(True)
        self.act_italic.setFont(italic_font)

        mb = self.menuBar()
        m = mb.addMenu("&Datei")
        for a in (self.act_today, self.act_week, self.act_prev, self.act_next, None,
                  self.act_save, self.act_close, None, self.act_root, self.act_refresh, None,
                  self.act_versioning, self.act_version_now, None, self.act_quit):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu("&Format")
        for a in (self.act_bold, self.act_italic, self.act_heading, None, self.act_bullet,
                  self.act_numbered, self.act_task, self.act_quote, None, self.act_code,
                  self.act_link, self.act_wikilink, self.act_rule, None, self.act_time, None,
                  self.act_spell):
            m.addSeparator() if a is None else m.addAction(a)
        self.spell_lang_menu = m.addMenu("Wörterbuch")
        self.spell_lang_group = QActionGroup(self)
        current = self.settings.value("spellLanguage", "", type=str)
        for lang in spelling.languages():
            a = QAction(lang, self, checkable=True)
            a.setChecked(lang == current)
            a.triggered.connect(lambda _=False, lang=lang: self._spell_language(lang))
            self.spell_lang_group.addAction(a)
            self.spell_lang_menu.addAction(a)
        self.spell_lang_menu.setEnabled(bool(self.spell_lang_group.actions()))
        m = mb.addMenu("&Ansicht")
        m.addAction(self.act_preview)
        m.addAction(self.act_focus)
        m.addAction(self.act_focus_dim)
        m.addAction(self.act_search)
        m.addAction(self.act_on_this_day)
        m.addAction(self.act_todos)
        m.addAction(self.act_tags)
        m.addAction(self.act_heatmap)
        m.addAction(self.act_backlinks)
        m.addAction(self.act_versions)
        m.addSeparator()
        for dock in (self.tree_dock, self.outline_dock, self.search_dock,
                     self.on_this_day_dock, self.todo_dock, self.tag_dock, self.heatmap_dock,
                     self.backlink_dock, self.version_dock):
            m.addAction(dock.toggleViewAction())

        tb = QToolBar("Werkzeuge")
        tb.setObjectName("Werkzeuge")
        tb.setMovable(False)
        for a in (self.act_today, self.act_week, None, self.act_bold, self.act_italic,
                  self.act_heading, self.act_bullet, self.act_numbered, self.act_task,
                  self.act_quote, self.act_code, self.act_link, self.act_rule, self.act_time,
                  None, self.act_preview, self.act_focus, self.act_search, self.act_on_this_day, self.act_todos,
                  self.act_tags, self.act_heatmap, self.act_backlinks):
            tb.addSeparator() if a is None else tb.addAction(a)
        self.addToolBar(tb)

    def _editor_call(self, method: str, *args) -> None:
        tab = self.current_tab()
        if tab is not None:
            getattr(tab.editor, method)(*args)
            tab.editor.setFocus()

    # --- Baum --------------------------------------------------------------

    def refresh_tree(self) -> None:
        open_years = {self.tree.topLevelItem(i).data(0, Qt.UserRole)
                      for i in range(self.tree.topLevelItemCount())
                      if self.tree.topLevelItem(i).isExpanded()}
        first_fill = self.tree.topLevelItemCount() == 0
        self.tree.clear()
        today = IsoWeek.today()
        bold = QFont()
        bold.setBold(True)
        for year, files in self.store.years().items():
            yitem = QTreeWidgetItem([f"{year}   ({len(files)})"])
            yitem.setData(0, Qt.UserRole, year)
            self.tree.addTopLevelItem(yitem)
            for wf in reversed(files):
                w = wf.week
                item = QTreeWidgetItem(yitem, [f"{w.label}   {w.monday:%d.%m.} – {w.sunday:%d.%m.}"])
                item.setData(0, Qt.UserRole, wf.week)
                item.setToolTip(0, str(wf.path))
                if w == today:
                    item.setFont(0, bold)
            if year in open_years or (first_fill and year == today.year):
                yitem.setExpanded(True)
        if first_fill and self.tree.topLevelItemCount() and not open_years:
            self.tree.topLevelItem(0).setExpanded(True)
        self._watch_dirs()
        self._update_conflicts()
        self._update_link_targets()
        if hasattr(self, "_index_timer"):
            self._index_timer.start()

    def _watch_dirs(self) -> None:
        dirs = [str(self.store.root)] + [str(p) for p in self.store.root.iterdir()
                                         if p.is_dir() and p.name.isdigit()] if self.store.root.is_dir() else []
        current = set(self.watcher.directories())
        new = [d for d in dirs if d not in current]
        if new:
            self.watcher.addPaths(new)

    def _update_conflicts(self) -> None:
        conflicts = self.store.conflict_files()
        if conflicts:
            self.conflict_label.setText(f"⚠ {len(conflicts)} Sync-Konflikt(e)")
            self.conflict_label.setToolTip("\n".join(str(p.relative_to(self.store.root)) for p in conflicts))
        else:
            self.conflict_label.setText("")

    def _tree_activated(self, item: QTreeWidgetItem) -> None:
        data = item.data(0, Qt.UserRole)
        if isinstance(data, IsoWeek):
            self.open_week(data)

    # --- Tabs --------------------------------------------------------------

    def current_tab(self) -> DocumentTab | None:
        w = self.tabs.currentWidget()
        return w if isinstance(w, DocumentTab) else None

    def all_tabs(self) -> list[DocumentTab]:
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def open_path(self, path: Path, week: IsoWeek | None = None) -> DocumentTab:
        path = path.resolve()
        for i, tab in enumerate(self.all_tabs()):
            if tab.path == path:
                self.tabs.setCurrentIndex(i)
                return tab
        tab = DocumentTab(path, week or week_from_path(path))
        tab.set_preview_visible(self.preview_on and not self.focus_mode)
        if self.focus_mode:
            tab.editor.set_focus_mode(True, self.act_focus_dim.isChecked())
        tab.modifiedChanged.connect(lambda _m, t=tab: self._update_tab_title(t))
        tab.message.connect(lambda msg: self.statusBar().showMessage(msg, 6000))
        tab.editor.textChanged.connect(self._on_edit)
        tab.editor.tagActivated.connect(self.show_tag)
        tab.linkActivated.connect(self.open_link)
        tab.editor.set_link_targets(self._link_targets)
        tab.editor.highlighter.link_exists = self._link_exists
        tab.editor.highlighter.spell = self.spell
        tab.editor.wordAdded.connect(self._spell_add)
        tab.editor.wordIgnored.connect(self._spell_ignore)
        tab.editor.highlighter.rehighlight()
        tab.saved.connect(lambda _p: self._index_timer.start())
        tab.saved.connect(lambda _p: self._on_saved_for_git())
        idx = self.tabs.addTab(tab, tab.title)
        self.tabs.setTabToolTip(idx, str(path))
        self.tabs.setCurrentIndex(idx)
        if path.exists():
            self.watcher.addPath(str(path))
        return tab

    def open_week(self, week: IsoWeek, create: bool = False) -> DocumentTab | None:
        if not self.store.exists(week):
            if not create:
                self.statusBar().showMessage(
                    f"{week} ist noch nicht angelegt – Strg+G zum Anlegen aus dem Template", 6000)
                return None
            self.store.create_week(week)
            self.refresh_tree()
        return self.open_path(self.store.path_for(week), week)

    def _update_tab_title(self, tab: DocumentTab) -> None:
        idx = self.tabs.indexOf(tab)
        if idx >= 0:
            self.tabs.setTabText(idx, tab.title + (" •" if tab.modified else ""))

    def close_tab(self, index: int) -> None:
        tab = self.tabs.widget(index)
        if not isinstance(tab, DocumentTab):
            return
        if tab.save() == SaveResult.CONFLICT or (tab.modified and tab.save() != SaveResult.SAVED):
            r = QMessageBox.warning(
                self, "Nicht gespeichert",
                f"{tab.title} konnte nicht gespeichert werden (externe Änderung oder Fehler).\n"
                "Trotzdem schließen und eigene Änderungen verwerfen?",
                QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Cancel)
            if r != QMessageBox.Discard:
                return
        self.watcher.removePath(str(tab.path))
        self.tabs.removeTab(index)
        tab.deleteLater()

    def save_current(self) -> None:
        tab = self.current_tab()
        if tab is None:
            return
        result = tab.save()
        if result == SaveResult.SAVED:
            self.statusBar().showMessage(f"{tab.title} gespeichert", 3000)
            self._tree_timer.start()

    def _current_changed(self, _index: int) -> None:
        self.refresh_outline()
        self._update_words()
        tab = self.current_tab()
        self.backlinks.set_week(tab.week if tab else None)
        self.versions.set_tab(tab)
        if tab and tab.week:
            self._select_in_tree(tab.week)

    def _select_in_tree(self, week: IsoWeek) -> None:
        for i in range(self.tree.topLevelItemCount()):
            y = self.tree.topLevelItem(i)
            for j in range(y.childCount()):
                if y.child(j).data(0, Qt.UserRole) == week:
                    self.tree.setCurrentItem(y.child(j))
                    return

    # --- Aktionen ----------------------------------------------------------

    def open_today(self) -> None:
        today = date.today()
        tab = self.open_week(IsoWeek.of(today), create=True)
        if tab:
            tab.go_to_day(today)

    def open_week_dialog(self) -> None:
        tab = self.current_tab()
        dlg = WeekDialog(self.store, tab.week if tab and tab.week else None, self)
        if dlg.exec():
            self.open_week(dlg.week, create=dlg.create)

    def step_week(self, delta: int) -> None:
        tab = self.current_tab()
        base = tab.week if tab and tab.week else IsoWeek.today()
        target = base.next() if delta > 0 else base.previous()
        self.open_week(target)

    def toggle_preview(self) -> None:
        self.preview_on = self.act_preview.isChecked()
        for tab in self.all_tabs():
            tab.set_preview_visible(self.preview_on)

    def show_search(self) -> None:
        self.search_dock.show()
        self.search_dock.raise_()
        tab = self.current_tab()
        sel = tab.editor.textCursor().selectedText() if tab else ""
        self.search.focus(sel if sel and "\u2029" not in sel else "")

    def open_hit(self, hit: SearchHit) -> None:
        tab = self.open_path(hit.path, hit.week)
        tab.editor.go_to(hit.line, hit.column, hit.length)

    def choose_root(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Journal-Ordner wählen", str(self.store.root))
        if not d:
            return
        if not self.save_all(ask=True):
            return
        for i in reversed(range(self.tabs.count())):
            self.close_tab(i)
        self.watcher.removePaths(self.watcher.directories())
        self.store = JournalStore(Path(d))
        self.search.store = self.store
        self.commit_version(quiet=True)          # alten Ordner noch sichern
        self.git = GitHistory(self.store.root)
        self.versions.git = self.git
        self._apply_versioning_state()
        self._apply_spelling()                   # eigenes Wörterbuch liegt im Ordner
        self.index = JournalIndex(self.store)
        self.index.refresh()
        for panel in (self.on_this_day, self.todos, self.tag_panel, self.heatmap, self.backlinks):
            panel.index = self.index
        self.refresh_panels()
        self.settings.setValue("root", str(self.store.root))
        self.setWindowTitle(f"Journal – {self.store.root}")
        self.tree.clear()
        self.refresh_tree()

    # --- Gliederung & Statistik --------------------------------------------

    def _on_edit(self) -> None:
        self._outline_timer.start()

    def refresh_outline(self) -> None:
        self.outline.clear()
        self._update_words()
        tab = self.current_tab()
        if tab is None:
            return
        today = date.today()
        for m in find_days(tab.text()):
            d = m.date
            item = QListWidgetItem(f"{WEEKDAY_DE[d.weekday()]}  {d:%d.%m.%Y}")
            item.setData(Qt.UserRole, m.line)
            item.setToolTip(m.text)
            if d == today:
                f = item.font()
                f.setBold(True)
                item.setFont(f)
            self.outline.addItem(item)

    def _outline_clicked(self, item: QListWidgetItem) -> None:
        tab = self.current_tab()
        if tab:
            tab.editor.go_to(item.data(Qt.UserRole), top=True)

    def _update_words(self) -> None:
        tab = self.current_tab()
        self.words_label.setText(f"{len(WORD_RE.findall(tab.text()))} Wörter" if tab else "")
        if self.focus_mode and not self._focus_hint_active:
            self._update_focus_info()

    # --- Fokusmodus ----------------------------------------------------------

    _focus_hint_active = False

    def toggle_focus(self) -> None:
        self.set_focus_mode(self.act_focus.isChecked())

    def set_focus_mode(self, on: bool) -> None:
        if on == self.focus_mode:
            self.act_focus.setChecked(on)
            return
        self.focus_mode = on
        self.act_focus.setChecked(on)
        self.act_focus_exit.setEnabled(on)
        dim = self.act_focus_dim.isChecked()
        if on:
            self._pre_focus = {"state": self.saveState(), "window": self.windowState()}
            for dock in self.findChildren(QDockWidget):
                dock.hide()
            for bar in self.findChildren(QToolBar):
                bar.hide()
            self.menuBar().hide()
            self.statusBar().hide()
            self.tabs.tabBar().hide()
            self.showFullScreen()
            self._focus_clock.start()
            self._focus_hint_active = True
            self.focus_info.setText("Fokusmodus – Esc oder F11 zum Beenden")
            self._place_focus_info()
            self.focus_info.show()
            self.focus_info.raise_()
            QTimer.singleShot(3000, self._end_focus_hint)
        else:
            self._focus_clock.stop()
            self.focus_info.hide()
            self.menuBar().show()
            self.statusBar().show()
            self.tabs.tabBar().show()
            self.setWindowState(self._pre_focus.get("window", Qt.WindowNoState))
            if "state" in self._pre_focus:
                self.restoreState(self._pre_focus["state"])
        for tab in self.all_tabs():
            tab.set_preview_visible(self.preview_on and not on)
            tab.editor.set_focus_mode(on, dim)
        tab = self.current_tab()
        if tab:
            tab.editor.setFocus()

    def _end_focus_hint(self) -> None:
        self._focus_hint_active = False
        if self.focus_mode:
            self._update_focus_info()

    def _update_focus_info(self) -> None:
        tab = self.current_tab()
        words = len(WORD_RE.findall(tab.text())) if tab else 0
        self.focus_info.setText(f"{words} Wörter · {datetime.now():%H:%M}")
        self._place_focus_info()

    def _place_focus_info(self) -> None:
        self.focus_info.adjustSize()
        self.focus_info.move(self.width() - self.focus_info.width() - 12,
                             self.height() - self.focus_info.height() - 8)

    def _focus_dim_changed(self) -> None:
        dim = self.act_focus_dim.isChecked()
        self.settings.setValue("focusDim", dim)
        if self.focus_mode:
            for tab in self.all_tabs():
                tab.editor.set_focus_mode(True, dim)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        if self.focus_info.isVisible():
            self._place_focus_info()

    # --- Externe Änderungen ------------------------------------------------

    def _file_changed(self, path: str) -> None:
        # Bei atomarem Ersetzen (Syncthing, viele Editoren) fällt die Datei aus
        # der Beobachtung – kurz warten und neu hinzufügen.
        def check():
            if Path(path).exists() and path not in self.watcher.files():
                self.watcher.addPath(path)
            for tab in self.all_tabs():
                if str(tab.path) == path:
                    tab.check_external()
            self._index_timer.start()
        QTimer.singleShot(250, check)

    # --- Index: Todos, Tags, An diesem Tag ----------------------------------

    def refresh_index(self) -> None:
        if self.index.refresh():
            self.refresh_panels()

    def refresh_panels(self) -> None:
        self.on_this_day.refresh()
        self.todos.refresh()
        self.tag_panel.refresh()
        self.heatmap.refresh()
        self.backlinks.refresh()

    def _show_dock(self, dock: QDockWidget, focus=None) -> None:
        dock.show()
        dock.raise_()
        if focus is not None:
            focus.setFocus()

    def _announce_on_this_day(self) -> None:
        entries = self.index.on_this_day(date.today())
        if entries:
            years = ", ".join(str(e.day.year) for e in entries[:5])
            self.statusBar().showMessage(
                f"An diesem Tag: {len(entries)} {'Eintrag' if len(entries) == 1 else 'Einträge'} "
                f"aus früheren Jahren ({years}) – Strg+Shift+A", 15000)

    def show_heatmap(self) -> None:
        tab = self.current_tab()
        if not self.heatmap_dock.isVisible() and tab and tab.week:
            self.heatmap.set_year(tab.week.monday.year)
        self._show_dock(self.heatmap_dock)

    def open_day(self, day: date) -> None:
        """Öffnet die Woche eines Tages und springt zu dessen Überschrift."""
        week = IsoWeek.of(day)
        if not self.store.exists(week):
            self.statusBar().showMessage(
                f"{week} ist noch nicht angelegt – Strg+G zum Anlegen aus dem Template", 6000)
            return
        tab = self.open_week(week)
        if tab is None:
            return
        for m in find_days(tab.text()):
            if m.date == day:
                tab.editor.go_to(m.line, top=True)
                return
        tab.editor.go_to(0, top=True)
        self.statusBar().showMessage(f"Keine Überschrift für den {day:%d.%m.%Y} in {week}", 5000)

    # --- Rechtschreibung --------------------------------------------------------

    def _apply_spelling(self) -> None:
        ok, why = spelling.available()
        self.act_spell.setEnabled(ok)
        if not ok:
            self.act_spell.setToolTip(f"Nicht verfügbar: {why}")
        self.spell = None
        if ok and self.act_spell.isChecked():
            lang = self.settings.value("spellLanguage", "", type=str) or None
            try:
                self.spell = spelling.SpellChecker(lang, self.store.root / spelling.PERSONAL_FILE)
            except Exception as e:  # noqa: BLE001
                self.statusBar().showMessage(f"Rechtschreibprüfung nicht verfügbar: {e}", 8000)
            if self.spell is not None:
                for a in self.spell_lang_group.actions():
                    a.setChecked(a.text() == self.spell.language)
        for tab in self.all_tabs():
            tab.editor.set_spellchecker(self.spell)

    def _spell_toggled(self) -> None:
        self.settings.setValue("spellcheck", self.act_spell.isChecked())
        self._apply_spelling()

    def _spell_language(self, lang: str) -> None:
        self.settings.setValue("spellLanguage", lang)
        if not self.act_spell.isChecked():
            self.act_spell.setChecked(True)
            self.settings.setValue("spellcheck", True)
        self._apply_spelling()

    def _spell_rehighlight(self) -> None:
        for tab in self.all_tabs():
            tab.editor.highlighter.rehighlight()

    def _spell_add(self, word: str) -> None:
        if self.spell is None:
            return
        try:
            self.spell.add(word)
        except OSError as e:
            self.statusBar().showMessage(f"Wörterbuch nicht gespeichert: {e}", 6000)
            return
        self.statusBar().showMessage(f"„{word}“ ins Wörterbuch aufgenommen ({spelling.PERSONAL_FILE})", 4000)
        self._spell_rehighlight()

    def _spell_ignore(self, word: str) -> None:
        if self.spell is not None:
            self.spell.ignore(word)
            self._spell_rehighlight()

    # --- Versionierung ---------------------------------------------------------

    def _versioning_roots(self) -> list[str]:
        return self.settings.value("versioningRoots", [], type=list) or []

    @property
    def versioning_on(self) -> bool:
        return (git_available() and str(self.store.root) in self._versioning_roots()
                and self.git.is_repo())

    def _apply_versioning_state(self) -> None:
        on = self.versioning_on
        self.act_versioning.setChecked(on)
        self.act_versioning.setEnabled(git_available())
        if not git_available():
            self.act_versioning.setToolTip("git ist nicht installiert")
        self.act_version_now.setEnabled(on)
        self.versions.enabled = on
        self.versions.refresh()

    def set_versioning(self, on: bool) -> None:
        roots = self._versioning_roots()
        root = str(self.store.root)
        if on and not self.versioning_on:
            r = QMessageBox.question(
                self, "Versionierung einschalten",
                "Journal speichert dann ein paar Minuten nach dem Schreiben und beim Beenden "
                "automatisch einen Stand deines Tagebuchs. Frühere Fassungen kannst du unter "
                "Ansicht → Versionen ansehen und zurückholen.\n\n"
                f"Dafür wird in {root} ein versteckter Ordner .git angelegt (und eine .gitignore). "
                "Wird der Ordner von Syncthing synchronisiert, kommt .git in die .stignore – "
                "jeder Rechner führt dann seine eigene Geschichte.\n\n"
                "Alles bleibt auf diesem Rechner. Es wird nichts hochgeladen.")
            if r != QMessageBox.Yes:
                self.act_versioning.setChecked(False)
                return
            try:
                self.git.init()
                self.save_all()
                self.git.commit("Versionierung eingerichtet")
            except GitError as e:
                QMessageBox.warning(self, "Versionierung", f"Einrichten fehlgeschlagen:\n{e}")
                self.act_versioning.setChecked(False)
                return
            if root not in roots:
                self.settings.setValue("versioningRoots", roots + [root])
            self.statusBar().showMessage("Versionierung eingeschaltet – erster Stand gespeichert", 6000)
        elif not on and root in roots:
            self.commit_version(quiet=True)
            self.settings.setValue("versioningRoots", [x for x in roots if x != root])
            self.statusBar().showMessage(
                "Versionierung ausgeschaltet. Die bisherige Geschichte bleibt im Ordner .git.", 8000)
        self._apply_versioning_state()

    def _on_saved_for_git(self) -> None:
        if self.versioning_on:
            self._git_timer.start()

    def commit_version(self, quiet: bool = True) -> str | None:
        """Legt eine Version an, wenn sich etwas geändert hat."""
        self._git_timer.stop()
        if not self.versioning_on:
            return None
        if not quiet:
            self.save_all()
        try:
            msg = self.git.commit()
        except GitError as e:
            self.statusBar().showMessage(f"Version konnte nicht gespeichert werden: {e}", 8000)
            return None
        if msg:
            self.statusBar().showMessage(f"Version gespeichert: {msg}", 4000)
            self.versions.refresh()
        elif not quiet:
            self.statusBar().showMessage("Keine Änderungen seit der letzten Version", 4000)
        return msg

    def restore_version(self, text: str, version) -> None:
        tab = self.current_tab()
        if tab is None:
            return
        c = QTextCursor(tab.editor.document())
        c.beginEditBlock()
        c.select(QTextCursor.Document)
        c.insertText(text)
        c.endEditBlock()
        tab.save()
        self.versions.show_diff()
        self.statusBar().showMessage(
            f"Stand vom {version.when:%d.%m.%Y %H:%M} wiederhergestellt – Strg+Z macht es rückgängig", 8000)

    # --- Interne Links -------------------------------------------------------

    def _link_exists(self, target: LinkTarget) -> bool:
        return target.week in self._known_weeks

    def _update_link_targets(self) -> None:
        """Vorschlagsliste und Rot-Markierung kaputter Links aktuell halten."""
        files = self.store.week_files()
        weeks = {wf.week for wf in files}
        if weeks == self._known_weeks and self._link_targets:
            return
        self._known_weeks = weeks
        self._link_targets = [f"{week_link(wf.week)}  {wf.week.monday:%d.%m.}–{wf.week.sunday:%d.%m.%Y}"
                              for wf in reversed(files)]
        for tab in self.all_tabs():
            tab.editor.set_link_targets(self._link_targets)
            tab.editor.highlighter.rehighlight()

    def open_link(self, text: str) -> None:
        target = parse_link_target(text)
        if target is None:
            self.statusBar().showMessage(
                f"Unbekanntes Linkziel „{text}“ – möglich sind z. B. [[2025/KW12]] oder [[2025-03-12]]", 8000)
            return
        if not self.store.exists(target.week):
            r = QMessageBox.question(
                self, "Woche anlegen?",
                f"{target.week} ({target.week.range_text()}) gibt es noch nicht.\n"
                "Aus dem Template anlegen und öffnen?")
            if r != QMessageBox.Yes:
                return
            self.store.create_week(target.week)
            self.refresh_tree()
        if target.day:
            self.open_day(target.day)
        else:
            self.open_week(target.week)

    def jump(self, j: Jump) -> None:
        tab = self.open_path(j.path, j.week)
        tab.editor.go_to(j.line, j.column, j.length, top=j.top)

    def show_tag(self, kind: str, name: str) -> None:
        self.index.refresh()
        self.tag_panel.refresh()
        self._show_dock(self.tag_dock)
        if not self.tag_panel.select(kind, name):
            self.statusBar().showMessage(f"{kind}{name} ist noch nicht gespeichert", 4000)

    def _on_this_day_from_cursor(self) -> None:
        tab = self.current_tab()
        if tab is None:
            return
        day = day_at_line(find_days(tab.text()), tab.editor.textCursor().blockNumber())
        if day:
            self.on_this_day.set_date(day)
        else:
            self.statusBar().showMessage("Der Cursor steht unter keinem Tag", 4000)

    def complete_todo(self, todo: Todo) -> None:
        """Hakt ein Todo in der Datei ab ([ ] -> [x]). Ist die Datei offen,
        geschieht das im Editor (rückgängig mit Strg+Z), sonst direkt in der Datei."""
        def locate(lines: list[str]) -> int | None:
            if todo.line < len(lines) and lines[todo.line] == todo.line_text:
                return todo.line
            same = [i for i, line in enumerate(lines) if line == todo.line_text]
            return same[0] if len(same) == 1 else None

        def mark(line: str) -> str:
            c = todo.column
            return line[:c] + "[x]" + line[c + 3:]

        tab = next((t for t in self.all_tabs() if t.path == todo.path.resolve()), None)
        done = False
        if tab is not None:
            n = locate(tab.text().split("\n"))
            if n is not None:
                tab.editor.go_to(n, todo.column + 1, 1)
                tab.editor.textCursor().insertText("x")
                done = True
                if tab.save() == SaveResult.CONFLICT:
                    self.statusBar().showMessage(
                        f"Im Editor abgehakt, aber {tab.title} wurde extern geändert – siehe gelbe Leiste", 8000)
                    return
        else:
            try:
                text = read_text(todo.path).replace("\r\n", "\n")
                lines = text.split("\n")
                n = locate(lines)
                if n is not None:
                    lines[n] = mark(lines[n])
                    write_text_atomic(todo.path, "\n".join(lines))
                    done = True
            except OSError as e:
                self.statusBar().showMessage(f"Konnte Todo nicht abhaken: {e}", 6000)
        if done:
            self.statusBar().showMessage(f"✔ Erledigt: {todo.text}", 5000)
        else:
            self.statusBar().showMessage("Todo hat sich inzwischen geändert – Liste aktualisiert", 5000)
        self.index.refresh()
        self.refresh_panels()

    def _app_state_changed(self, state) -> None:
        if state == Qt.ApplicationActive:
            for tab in self.all_tabs():
                tab.check_external()
            self._tree_timer.start()
        else:
            for tab in self.all_tabs():
                tab.autosave()

    # --- Speichern & Zustand -----------------------------------------------

    def save_all(self, ask: bool = False) -> bool:
        problems = [t for t in self.all_tabs() if t.save() in (SaveResult.CONFLICT, SaveResult.ERROR)]
        if not problems:
            return True
        if not ask:
            return False
        names = ", ".join(t.title for t in problems)
        r = QMessageBox.warning(
            self, "Nicht gespeichert",
            f"Folgende Wochen konnten nicht gespeichert werden: {names}\n"
            "(externe Änderung oder Schreibfehler – siehe gelbe Leiste im Tab).\n\n"
            "Trotzdem fortfahren und diese Änderungen verwerfen?",
            QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Cancel)
        return r == QMessageBox.Discard

    def _restore_state(self) -> None:
        geo = self.settings.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        state = self.settings.value("windowState")
        if state is not None:
            self.restoreState(state)
        if self.settings.value("root") == str(self.store.root):
            for p in self.settings.value("openFiles", [], type=list) or []:
                if Path(p).exists():
                    self.open_path(Path(p))
            idx = self.settings.value("currentTab", 0, type=int)
            if 0 <= idx < self.tabs.count():
                self.tabs.setCurrentIndex(idx)
        self.settings.setValue("root", str(self.store.root))

    def closeEvent(self, e: QCloseEvent) -> None:  # noqa: N802
        if not self.save_all(ask=True):
            e.ignore()
            return
        self.set_focus_mode(False)   # sonst würde das leere Fokus-Layout gespeichert
        self.commit_version(quiet=True)
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("windowState", self.saveState())
        self.settings.setValue("preview", self.preview_on)
        self.settings.setValue("openFiles", [str(t.path) for t in self.all_tabs()])
        self.settings.setValue("currentTab", self.tabs.currentIndex())
        e.accept()

