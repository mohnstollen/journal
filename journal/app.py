"""Startpunkt: ``journal [ORDNER]`` oder ``python -m journal [ORDNER]``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QFileDialog

from . import __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="journal", description="Wochen-Tagebuch in Markdown")
    parser.add_argument("root", nargs="?", help="Journal-Ordner (enthält 2026/KW52.md …)")
    parser.add_argument("--version", action="version", version=__version__)
    args, qt_args = parser.parse_known_args(argv)

    app = QApplication([sys.argv[0], *qt_args])
    app.setOrganizationName("journal")
    app.setApplicationName("Journal")
    app.setApplicationVersion(__version__)

    settings = QSettings()
    root = args.root or settings.value("root")
    if not root or not Path(root).expanduser().is_dir():
        root = QFileDialog.getExistingDirectory(None, "Journal-Ordner wählen", str(Path.home()))
        if not root:
            return 1

    from .ui.main_window import MainWindow

    win = MainWindow(Path(root).expanduser().resolve(), settings)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
