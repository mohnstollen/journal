"""Rechtschreibprüfung mit Enchant (nutzt die hunspell-Wörterbücher des Systems).

Geprüft wird nur Fließtext. Ausgenommen sind englische Tagesüberschriften,
#tags/@personen, [[Links]], URLs, Link-Ziele, Inline-Code, Abkürzungen in
Großbuchstaben und Wörter mit Großbuchstaben mittendrin (z. B. "iPhone").

Eigene Wörter landen in ``.woerterbuch.txt`` im Journal-Ordner – damit
reisen sie per Syncthing mit auf andere Rechner.
"""

from __future__ import annotations

import re
from pathlib import Path

from .index import TAG_RE, scannable
from .links import LINK_RE
from .weeks import DAY_HEADING_RE

PERSONAL_FILE = ".woerterbuch.txt"
PREFERRED = ("de_DE", "de_AT", "de_CH", "de")

# Buchstabenfolgen, auch mit Bindestrich/Apostroph dazwischen ("E-Mail", "geht's")
WORD_RE = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*")
_MD_PREFIX_RE = re.compile(r"^\s*(?:#{1,6}\s|[-*+]\s\[[ xX]\]\s|[-*+]\s|\d+[.)]\s|>\s?)*")


def _blank(m: re.Match[str]) -> str:
    return " " * (m.end() - m.start())


def words_to_check(line: str) -> list[tuple[int, int, str]]:
    """[(spalte, länge, wort)] aller Wörter, die geprüft werden sollen."""
    if DAY_HEADING_RE.match(line):
        return []
    text = scannable(line)                       # Inline-Code, Link-Ziele, URLs
    text = LINK_RE.sub(_blank, text)             # [[…]]
    text = TAG_RE.sub(_blank, text)              # #tag, @person
    text = re.sub(r"\S+@\S+\.\w+|www\.\S+", _blank, text)
    m = _MD_PREFIX_RE.match(text)
    if m:
        text = " " * m.end() + text[m.end():]
    out = []
    for w in WORD_RE.finditer(text):
        word = w.group(0)
        if len(word) < 2:
            continue
        parts = re.split(r"[-'’]", word)
        if word.isupper() or any(any(c.isupper() for c in part[1:]) for part in parts):
            continue                              # ABK, iPhone, McDonald
        out.append((w.start(), len(word), word))
    return out


def available() -> tuple[bool, str]:
    """(verfügbar?, Hinweis) – ohne Ausnahme, auch wenn Enchant fehlt."""
    try:
        import enchant  # noqa: F401
    except ImportError:
        return False, "Python-Paket pyenchant fehlt (pip install pyenchant)"
    except Exception as e:  # noqa: BLE001 – Enchant-Systembibliothek fehlt
        return False, f"Enchant-Bibliothek fehlt ({e}). Unter Debian/Ubuntu: sudo apt install libenchant-2-2"
    if not languages():
        return False, "Kein deutsches Wörterbuch. Unter Debian/Ubuntu: sudo apt install hunspell-de-de"
    return True, ""


def languages() -> list[str]:
    """Installierte deutsche Wörterbücher, bevorzugte zuerst."""
    try:
        import enchant
        langs = [lang for lang in enchant.list_languages() if lang.split("_")[0] == "de"]
    except Exception:  # noqa: BLE001
        return []
    return sorted(set(langs), key=lambda x: (PREFERRED.index(x) if x in PREFERRED else 99, x))


class SpellChecker:
    def __init__(self, language: str | None = None, personal: Path | None = None):
        import enchant
        langs = languages()
        if not langs:
            raise RuntimeError(available()[1])
        self.language = language if language in langs else langs[0]
        self._dict = enchant.Dict(self.language)
        self.personal_path = personal
        self.personal: set[str] = set()
        self.ignored: set[str] = set()
        self._cache: dict[str, bool] = {}
        if personal and personal.exists():
            self.personal = {w.strip() for w in personal.read_text(encoding="utf-8").splitlines()
                             if w.strip() and not w.startswith("#")}

    def check(self, word: str) -> bool:
        if word in self.personal or word in self.ignored:
            return True
        ok = self._cache.get(word)
        if ok is None:
            ok = self._check_uncached(word)
            self._cache[word] = ok
        return ok

    def _check_uncached(self, word: str) -> bool:
        w = word.replace("’", "'")
        if self._dict.check(w):
            return True
        # Satzanfang: "Heute" großgeschrieben ist okay, wenn "heute" es ist
        if w[0].isupper() and self._dict.check(w[0].lower() + w[1:]):
            return True
        # "geht's", "Anna's": Wortstamm prüfen
        if "'" in w and self._dict.check(w.split("'")[0]):
            return True
        # Bindestrich-Wörter: alle Teile einzeln richtig ("Dienstags-Treffen")
        if "-" in w:
            return all(len(p) < 2 or self.check(p) for p in w.split("-"))
        return False

    def misspelled(self, line: str) -> list[tuple[int, int, str]]:
        return [(c, n, w) for c, n, w in words_to_check(line) if not self.check(w)]

    def suggest(self, word: str, limit: int = 8) -> list[str]:
        try:
            return self._dict.suggest(word)[:limit]
        except Exception:  # noqa: BLE001
            return []

    def add(self, word: str) -> None:
        """Dauerhaft ins eigene Wörterbuch aufnehmen."""
        self.personal.add(word)
        if self.personal_path is not None:
            existing = self.personal_path.read_text(encoding="utf-8") if self.personal_path.exists() else ""
            with self.personal_path.open("a", encoding="utf-8") as f:
                if existing and not existing.endswith("\n"):
                    f.write("\n")
                f.write(word + "\n")

    def ignore(self, word: str) -> None:
        """Bis zum Beenden der App nicht mehr anmerken."""
        self.ignored.add(word)
