"""The core's word cutter: what separates words, and how a word is folded."""

import unicodedata

import pytest

from moxi import words


@pytest.mark.parametrize(("text", "expected"), [
    ("Trace check", ("trace", "check")),
    ("Été à Paris", ("ete", "a", "paris")),
    ("STRASSE Straße", ("strasse",)),
    ("don't stop", ("don", "t", "stop")),
    ("snake_case and kebab-case", ("snake", "case", "and", "kebab")),
    ("a,b;c.d!e?f", ("a", "b", "c", "d", "e", "f")),
    ("2026-12-09T10:00Z", ("2026", "12", "09t10", "00z")),
    ("tab\there\nnew\x00line", ("tab", "here", "new", "line")),
    ("zero​width", ("zero", "width")),
    ("a+b=c $5 ©x", ("a", "b", "c", "5", "x")),
    ("Ölçü ÖLÇÜ", ("olcu",)),
    ("Ἀθῆναι", ("αθηναι",)),
    ("日本語 テキスト", ("日本語", "テキスト")),
])
def test_cut_folds_case_and_accents_and_splits_on_separators(text, expected):
    assert words.cut(text) == expected


def test_cut_keeps_each_word_once_in_first_order():
    assert words.cut("b a B c A") == ("b", "a", "c")


@pytest.mark.parametrize("text", ["", "   ", "...", "-- !! ??", "​\t", "© ®"])
def test_text_with_no_word_character_cuts_to_nothing(text):
    assert words.cut(text) == ()


def test_fold_keeps_the_places_of_separators():
    assert words.fold("Ça, va?") == "ca  va "


def test_a_decomposed_accent_folds_like_a_composed_one():
    composed = "café"
    decomposed = unicodedata.normalize("NFD", composed)
    assert composed != decomposed
    assert words.cut(composed) == words.cut(decomposed) == ("cafe",)


def test_a_combining_mark_alone_joins_its_neighbours():
    assert words.cut("áb") == ("ab",)


@pytest.mark.parametrize(("ch", "expected"), [
    (" ", True), (" ", True), (",", True), ("_", True), ("$", True), ("+", True),
    ("\x07", True), ("​", True), ("\ud800", True),
    ("a", False), ("Z", False), ("7", False), ("é", False), ("́", False),
    ("ß", False), ("日", False),
])
def test_separates(ch, expected):
    assert words.separates(ch) is expected


def test_every_ascii_character_folds_as_lowercase_or_a_separator():
    for code in range(128):
        ch = chr(code)
        expected = ch.lower() if ch.isalnum() else words.SEPARATOR
        assert words.fold(ch) == expected, repr(ch)
