import re
from pathlib import Path

import pytest

from journal.core.versioning import GitError, GitHistory, git_available

pytestmark = pytest.mark.skipif(not git_available(), reason="git nicht installiert")


@pytest.fixture(autouse=True)
def hostile_git_config(tmp_path, monkeypatch):
    """Globale Git-Konfiguration, die Hintergrund-Commits stören würde."""
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[commit]\n\tgpgsign = true\n[gpg]\n\tprogram = /nicht/vorhanden\n"
                   "[core]\n\thooksPath = /nicht/vorhanden\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for var in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
        monkeypatch.delenv(var, raising=False)


def write(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def test_init_and_commits(tmp_path):
    root = tmp_path / "j"
    p = write(root, "2026/KW51.md", "# Monday, 14. December 2026\nEins zwei drei\n")
    g = GitHistory(root)
    assert not g.is_repo() and g.commit() is None          # ohne Einrichtung: nichts
    assert ".git (Versionsgeschichte)" in g.init()
    assert (root / ".gitignore").exists()
    assert not (root / ".stignore").exists()                # kein Syncthing-Ordner

    assert g.commit() == "KW51 2026 neu (7 Wörter)"
    assert g.commit() is None                               # keine Änderung, keine Version
    p.write_text(p.read_text(encoding="utf-8") + "vier fünf\n", encoding="utf-8")
    write(root, "2026/KW50.md", "# Monday, 7. December 2026\n")
    write(root, "2026/.KW51.md.abc.tmp", "temporär")       # Zwischendatei wird ignoriert
    assert g.commit() == "KW50 2026 neu (4 Wörter), KW51 2026: +2 Wörter"
    p.write_text(p.read_text(encoding="utf-8").replace("vier fünf\n", ""), encoding="utf-8")
    (root / "2026" / "KW50.md").unlink()
    assert g.commit() == "KW50 2026 gelöscht, KW51 2026: −2 Wörter"

    versions = g.history(p)
    assert [v.message for v in versions] == [
        "KW50 2026 gelöscht, KW51 2026: −2 Wörter",
        "KW50 2026 neu (4 Wörter), KW51 2026: +2 Wörter",
        "KW51 2026 neu (7 Wörter)",
    ]
    assert g.text_at(versions[1].sha, p).endswith("vier fünf\n")
    assert g.text_at(versions[0].sha, root / "2026" / "KW50.md") is None
    author = g._run("log", "-1", "--format=%an <%ae> %G?").strip()
    assert author == "Journal <journal@localhost> N"         # nicht signiert, Ersatz-Autor


def test_existing_identity_is_used(tmp_path, monkeypatch):
    cfg = Path(tmp_path / "gitconfig")
    cfg.write_text(cfg.read_text() + "[user]\n\tname = Ich\n\temail = ich@example.org\n")
    root = tmp_path / "j"
    write(root, "2026/KW51.md", "x\n")
    g = GitHistory(root)
    g.init()
    g.commit()
    assert g._run("log", "-1", "--format=%an").strip() == "Ich"


def test_syncthing_folder_gets_stignore(tmp_path):
    root = tmp_path / "j"
    (root / ".stfolder").mkdir(parents=True)
    write(root, ".stignore", "*.bak")
    g = GitHistory(root)
    assert ".stignore-Eintrag /.git" in g.init()
    assert (root / ".stignore").read_text().splitlines()[-1] == "/.git"
    assert ".stignore-Eintrag /.git" not in g.init()       # kein doppelter Eintrag
    assert (root / ".stignore").read_text().count("/.git") == 1


def test_existing_repo_is_kept(tmp_path):
    root = tmp_path / "j"
    write(root, "2026/KW51.md", "x\n")
    write(root, ".gitignore", "privat/\n")
    g = GitHistory(root)
    g._run("init", "-q")
    assert g.init() == []                                   # nichts überschrieben
    assert (root / ".gitignore").read_text() == "privat/\n"


def test_never_commits_into_parent_repo(tmp_path):
    parent = tmp_path / "home"
    write(parent, "x.txt", "x")
    GitHistory(parent).init()
    root = parent / "Tagebuch"
    write(root, "2026/KW51.md", "x\n")
    assert GitHistory(root).commit() is None                # Journal selbst ist kein Repo
    assert GitHistory(parent)._run("status", "--porcelain").strip()  # nichts committet


def test_no_network_commands():
    g = GitHistory(Path("."))
    for cmd in ("push", "pull", "fetch", "remote", "clone"):
        with pytest.raises(GitError):
            g._run(cmd)
    # im gesamten App-Code taucht kein Netzwerk-Befehl als Git-Argument auf
    pkg = Path(__file__).parent.parent / "journal"
    rx = re.compile(r"""["'](push|pull|fetch|remote|clone)["']""")
    for py in pkg.rglob("*.py"):
        for line in py.read_text(encoding="utf-8").splitlines():
            if rx.search(line):
                assert py.name == "versioning.py" and line.startswith("FORBIDDEN"), (py, line)
