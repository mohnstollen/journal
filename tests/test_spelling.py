import pytest

from journal.core.spelling import SpellChecker, available, languages, words_to_check

ok, why = available()
needs_dict = pytest.mark.skipif(not ok, reason=why)


def words(line):
    return [w for _, _, w in words_to_check(line)]


def test_words_to_check_skips_markup():
    assert words("# Monday, 21. December 2026") == []              # englische Tagesüberschrift
    assert words("## Mein Abend") == ["Mein", "Abend"]
    assert words("- [ ] Milch kaufen") == ["Milch", "kaufen"]
    assert words("Treffen mit @Anna #familie [[2025/KW12|Urlaub]]") == ["Treffen", "mit"]
    assert words("siehe [Seite](https://example.org/pfad) und https://x.de/abc") == ["siehe", "Seite", "und"]
    assert words("`codeWort` mail an anna@example.org, www.foo.de") == ["mail", "an"]
    assert words("NASA und iPhone, E-Mail, geht's 2026 x") == ["und", "E-Mail", "geht's"]
    cols = words_to_check("> Zitat hier")
    assert cols == [(2, 5, "Zitat"), (8, 4, "hier")]


@needs_dict
def test_checker(tmp_path):
    assert languages()[0] == "de_DE"
    personal = tmp_path / ".woerterbuch.txt"
    sc = SpellChecker(personal=personal)
    assert sc.check("Tagebuch") and sc.check("Weihnachtsmarktbesuch")
    assert sc.check("Heute")                    # Satzanfang
    assert sc.check("Dienstags-Treffen") and sc.check("geht's")
    assert not sc.check("Fehlr")
    assert "Fehler" in sc.suggest("Fehlr")
    line = "Heute Fehlr gemacht und vergessn #tag"
    assert [(c, w) for c, _, w in sc.misspelled(line)] == [(6, "Fehlr"), (24, "vergessn")]

    sc.ignore("Fehlr")
    assert sc.check("Fehlr") and not personal.exists()
    sc.add("Syncthing")
    assert personal.read_text(encoding="utf-8") == "Syncthing\n"
    assert SpellChecker(personal=personal).check("Syncthing")       # dauerhaft
    assert not SpellChecker(personal=personal).check("Fehlr")       # nur bis Programmende
