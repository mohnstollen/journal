"""Zugriff auf den Journal-Ordner: Wochen finden, lesen, schreiben, anlegen."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .weeks import IsoWeek, week_from_path, week_relpath, week_template

# Syncthing-Konfliktdateien: "KW52.sync-conflict-20261218-201500-ABCDEFG.md"
CONFLICT_MARKER = ".sync-conflict-"


@dataclass(frozen=True)
class WeekFile:
    week: IsoWeek
    path: Path


class JournalStore:
    def __init__(self, root: Path | str, flat_names: bool = False, heading_level: int = 1):
        self.root = Path(root).expanduser()
        self.flat_names = flat_names
        self.heading_level = heading_level

    # --- Auflisten ---------------------------------------------------------

    def week_files(self) -> list[WeekFile]:
        """Alle Wochendateien, sortiert. Bei Duplikaten (beide Namensschemata)
        gewinnt die Ordner-Variante ``JAHR/KWnn.md``."""
        found: dict[IsoWeek, Path] = {}
        if not self.root.is_dir():
            return []
        candidates = list(self.root.glob("*-KW*.md")) + list(self.root.glob("[0-9][0-9][0-9][0-9]/KW*.md"))
        for path in candidates:
            if CONFLICT_MARKER in path.name:
                continue
            week = week_from_path(path)
            if week is None:
                continue
            if week in found and found[week].parent != self.root:
                continue  # Ordner-Variante schon vorhanden
            found[week] = path
        return [WeekFile(w, p) for w, p in sorted(found.items())]

    def years(self) -> dict[int, list[WeekFile]]:
        out: dict[int, list[WeekFile]] = {}
        for wf in self.week_files():
            out.setdefault(wf.week.year, []).append(wf)
        return dict(sorted(out.items(), reverse=True))

    def conflict_files(self) -> list[Path]:
        if not self.root.is_dir():
            return []
        return sorted(p for p in self.root.rglob(f"*{CONFLICT_MARKER}*") if p.is_file())

    # --- Einzelne Woche ----------------------------------------------------

    def path_for(self, week: IsoWeek) -> Path:
        """Vorhandene Datei (egal welches Schema) oder Standardpfad für neue."""
        for flat in (False, True):
            p = self.root / week_relpath(week, flat)
            if p.exists():
                return p
        return self.root / week_relpath(week, self.flat_names)

    def exists(self, week: IsoWeek) -> bool:
        return self.path_for(week).exists()

    def create_week(self, week: IsoWeek) -> Path:
        """Legt die Woche aus dem Template an. Vorhandene Dateien bleiben unangetastet."""
        path = self.path_for(week)
        if not path.exists():
            write_text_atomic(path, week_template(week, self.heading_level))
        return path


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write_text_atomic(path: Path, text: str) -> None:
    """Schreibt erst in eine Temp-Datei und benennt dann um – so bleibt bei
    Absturz oder vollem Datenträger nie eine halbe Datei zurück."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o777)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise
