"""One line per session: what a text is cleaned to, the store it is kept in, and what a
caller gets when the store is missing, held, newer or broken."""

from __future__ import annotations

import os
import random
import string
import sys

import pytest
from moxi import modules, store

from moxi_sessions import descriptions, view

#: Made up, and whole only where a test puts the two parts together.
TOKEN = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
SENTENCE = "Moved the checkout form to the new layout; tests pass, copy is still open."


@pytest.fixture
def no_secrets(monkeypatch):
    """No secrets module here. The function it gives brings it back."""
    real = modules.load

    def load(name, **kw):
        if name == "secrets":
            return modules.Found(name="secrets", state=modules.ABSENT, reason="not installed")
        return real(name, **kw)

    monkeypatch.setattr(modules, "load", load)
    return lambda: monkeypatch.setattr(modules, "load", real)


def broken_secrets(monkeypatch, how: str) -> None:
    """A secrets module that is installed and can't redact."""
    real = modules.load

    def load(name, **kw):
        if name != "secrets":
            return real(name, **kw)
        if how == "broken":
            return modules.Found(name="secrets", state=modules.BROKEN, reason="no such file")
        return real(name, **kw)._replace(api=Api)

    class Api:
        @staticmethod
        def redact(text, sets):
            if text or how == "sets":
                raise RuntimeError(f"can't read {text}")
            return text

    monkeypatch.setattr(modules, "load", load)


# --- the line -------------------------------------------------------------------------------

@pytest.mark.parametrize("text, line", [
    (SENTENCE, SENTENCE),
    ("  two\nlines\r\n\tand  a tab\u2028end ", "two lines and a tab end"),
    ("no\x00 bell\x07, no \x1b escape, no\u202e turn, no\u200b gap",
     "no bell, no escape, no turn, no gap"),
    ("half a pair \ud83d stays out", "half a pair stays out"),
    ("Überprüfung für 東京 😀", "Überprüfung für 東京 😀"),
    ("", ""), (" \n\t ", ""), ("\u200b\x00", ""),
])
def test_a_text_becomes_one_line_with_no_control_or_format_character(text, line):
    assert descriptions.cleaned(text) == line


def test_a_line_of_120_characters_is_whole_and_a_longer_one_is_cut_between_words():
    whole = "word " * 23 + "fives"
    assert len(whole) == 120 and descriptions.cleaned(whole) == whole
    cut = descriptions.cleaned(whole + "s")
    assert cut == "word " * 22 + "word…" and len(cut) <= 120
    # The word that ends just where the mark goes stays.
    assert descriptions.cleaned("a" * 119 + " and more") == "a" * 119 + "…"
    assert descriptions.cleaned("a" * 118 + "b, and more") == ""


def test_text_without_spaces_is_cut_only_where_its_script_needs_none():
    cut = descriptions.cleaned("東" * 200)
    assert cut == "東" * 119 + "…"
    assert descriptions.cleaned("東" * 100 + "x" * 40) == "東" * 100 + "…"
    assert descriptions.cleaned("x" * 200) == ""


def test_a_credential_is_redacted_before_the_cut():
    line = descriptions.cleaned("word " * 21 + TOKEN + " and more")
    assert "ghp_" not in line and len(line) <= 120
    assert descriptions.cleaned(f"used {TOKEN} here") == "used [REDACTED:github-pat] here"


@pytest.mark.parametrize("split", ["\u200b", "\x00", "\u00ad"])
def test_a_credential_split_by_a_character_that_goes_is_redacted(split):
    text = f"used {TOKEN[:12]}{split}{TOKEN[12:]} here"
    assert descriptions.cleaned(text) == "used [REDACTED:github-pat] here"


def test_without_secrets_the_line_is_kept_as_cleaned(no_secrets):
    assert descriptions.cleaned(f"used\n{TOKEN}") == f"used {TOKEN}"


@pytest.mark.parametrize("before", range(60, 120, 7))
def test_a_cut_without_secrets_never_leaves_part_of_a_credential(no_secrets, before):
    line = descriptions.cleaned(("w" * 9 + " ") * (before // 10) + "x" * (before % 10) + " "
                                + TOKEN + " end" * 20)
    assert TOKEN in line or "ghp_" not in line


@pytest.mark.parametrize("how", ["broken", "sets", "call"])
def test_with_secrets_that_cannot_redact_there_is_no_line(monkeypatch, how):
    broken_secrets(monkeypatch, how)
    with pytest.raises(descriptions.Unredacted) as caught:
        descriptions.cleaned(SENTENCE)
    assert "checkout" not in str(caught.value)


def test_a_value_known_by_what_follows_it_is_redacted_before_the_mark():
    value = "".join(random.Random(3).choices(string.ascii_letters + string.digits, k=20))
    line = f"set password = {value}…"
    assert value in view.redactor().redact(line)      # the mark hides it from the rule
    assert descriptions.redacted(line, view.redactor()) == (
        "set password = [REDACTED:generic-api-key]…")


# --- the store ------------------------------------------------------------------------------

def test_the_store_is_made_private_at_this_codes_schema():
    descriptions.connect().close()
    made = descriptions.path()
    assert made.name == "descriptions.db"
    if sys.platform != "win32":
        assert os.stat(made).st_mode & 0o777 == 0o600
        assert os.stat(made.parent).st_mode & 0o777 == 0o700
    conn = store.connect_read_only(made)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == len(descriptions.STEPS)
        assert conn.execute("SELECT count(*) FROM descriptions").fetchone()[0] == 0
    finally:
        conn.close()
