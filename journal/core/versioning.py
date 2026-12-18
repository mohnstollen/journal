"""Lokale Versionsgeschichte des Journal-Ordners mit Git.

Grundsätze:
- Nur lokal. Dieses Modul kennt kein ``push``, ``pull``, ``fetch`` oder ``remote``:
  es verlässt nichts den Rechner.
- Unauffällig. Persönliche Git-Einstellungen wie Commit-Signierung oder Hooks
  werden für diese Commits ausgeschaltet – es darf nie eine Passwortabfrage
  aufpoppen. Ohne konfigurierten Namen wird "Journal" als Autor eingetragen.
- Mit Syncthing verträglich: ``.git`` wird (falls der Ordner von Syncthing
  synchronisiert wird) in ``.stignore`` eingetragen, damit jeder Rechner
  seine eigene Geschichte führt und das Repository nicht beschädigt wird.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .weeks import week_from_path

WORD_RE = re.compile(r"\w+")

GITIGNORE = """\
# Von Journal angelegt
*.tmp
.stfolder/
.stversions/
.stignore
"""

# Diese Git-Befehle dürfen nie vorkommen – siehe Test test_no_network_commands
FORBIDDEN = ("push", "pull", "fetch", "remote", "clone", "submodule")


class GitError(RuntimeError):
    pass


@dataclass(frozen=True)
class Version:
    sha: str
    when: datetime
    message: str

    @property
    def short(self) -> str:
        return self.sha[:7]


def git_available() -> bool:
    return shutil.which("git") is not None


class GitHistory:
    def __init__(self, root: Path | str):
        self.root = Path(root)

    # --- Git aufrufen ------------------------------------------------------

    def _run(self, *args: str, check: bool = True, input: str | None = None) -> str:
        if args and args[0] in FORBIDDEN:
            raise GitError(f"git {args[0]} ist hier nicht erlaubt")
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C")
        cmd = [
            "git", "-C", str(self.root),
            "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false",
            "-c", "core.hooksPath=/dev/null", "-c", "core.quotepath=false",
            *args,
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                                 env=env, input=input, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise GitError(str(e)) from e
        if check and res.returncode != 0:
            raise GitError(res.stderr.strip() or f"git {' '.join(args)} fehlgeschlagen")
        return res.stdout

    # --- Einrichten --------------------------------------------------------

    def is_repo(self) -> bool:
        return (self.root / ".git").exists()

    def init(self) -> list[str]:
        """Richtet die Versionierung ein. Gibt zurück, was dabei angelegt wurde."""
        done = []
        if not self.is_repo():
            self._run("init", "-q")
            done.append(".git (Versionsgeschichte)")
        gi = self.root / ".gitignore"
        if not gi.exists():
            gi.write_text(GITIGNORE, encoding="utf-8")
            done.append(".gitignore")
        if self._is_syncthing_folder():
            st = self.root / ".stignore"
            lines = st.read_text(encoding="utf-8").splitlines() if st.exists() else []
            if not any(line.strip() in ("/.git", ".git", "(?d)/.git", "(?d).git") for line in lines):
                with st.open("a", encoding="utf-8") as f:
                    if lines and lines[-1].strip():
                        f.write("\n")
                    f.write("// Journal: jeder Rechner führt seine eigene Versionsgeschichte\n/.git\n")
                done.append(".stignore-Eintrag /.git")
        return done

    def _is_syncthing_folder(self) -> bool:
        return (self.root / ".stfolder").exists() or (self.root / ".stignore").exists()

    def _identity_args(self) -> list[str]:
        name = self._run("config", "user.name", check=False).strip()
        email = self._run("config", "user.email", check=False).strip()
        args = []
        if not name:
            args += ["-c", "user.name=Journal"]
        if not email:
            args += ["-c", "user.email=journal@localhost"]
        return args

    # --- Versionen anlegen -------------------------------------------------

    def _has_head(self) -> bool:
        return bool(self._run("rev-parse", "--verify", "-q", "HEAD", check=False).strip())

    def _old_text(self, rel: str) -> str:
        if not self._has_head():
            return ""
        return self._run("show", f"HEAD:{rel}", check=False)

    def describe_staged(self) -> str:
        """Commit-Text wie 'KW51 2026: +120 Wörter, KW50 2026: −3 Wörter'."""
        out = self._run("diff", "--cached", "--name-status", "--no-renames")
        parts = []
        for line in out.splitlines():
            status, _, rel = line.partition("\t")
            if rel in (".gitignore", ".stignore"):
                continue
            path = self.root / rel
            week = week_from_path(path)
            label = str(week) if week else rel
            if status.startswith("D"):
                parts.append(f"{label} gelöscht")
                continue
            try:
                new = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                parts.append(label)
                continue
            if not rel.endswith(".md"):
                parts.append(label)
                continue
            delta = len(WORD_RE.findall(new)) - len(WORD_RE.findall(self._old_text(rel)))
            if status.startswith("A"):
                parts.append(f"{label} neu ({delta} Wörter)")
            elif delta:
                parts.append(f"{label}: {'+' if delta > 0 else '−'}{abs(delta)} Wörter")
            else:
                parts.append(f"{label}: überarbeitet")
        if len(parts) > 5:
            parts = parts[:5] + [f"+{len(parts) - 5} weitere"]
        return ", ".join(parts) or "Änderungen"

    def commit(self, message: str | None = None) -> str | None:
        """Speichert alle Änderungen als neue Version. None, wenn es nichts gab."""
        if not self.is_repo():
            return None
        self._run("add", "-A")
        if not self._run("status", "--porcelain").strip():
            return None
        msg = message or self.describe_staged()
        self._run(*self._identity_args(), "commit", "-q", "--no-verify", "-m", msg)
        return msg

    # --- Versionen lesen ---------------------------------------------------

    def _rel(self, path: Path) -> str:
        return Path(path).resolve().relative_to(self.root.resolve()).as_posix()

    def history(self, path: Path, limit: int = 300) -> list[Version]:
        """Versionen einer Datei, neueste zuerst."""
        if not self.is_repo() or not self._has_head():
            return []
        out = self._run("log", f"-n{limit}", "--format=%H%x1f%aI%x1f%s", "--", self._rel(path),
                        check=False)
        versions = []
        for line in out.splitlines():
            sha, when, msg = line.split("\x1f", 2)
            versions.append(Version(sha, datetime.fromisoformat(when), msg))
        return versions

    def text_at(self, sha: str, path: Path) -> str | None:
        """Dateiinhalt in einer Version (None, wenn es sie dort nicht gab)."""
        res = self._run("show", f"{sha}:{self._rel(path)}", check=False)
        return res if res or self._exists_at(sha, path) else None

    def _exists_at(self, sha: str, path: Path) -> bool:
        return bool(self._run("ls-tree", "--name-only", sha, "--", self._rel(path), check=False).strip())
