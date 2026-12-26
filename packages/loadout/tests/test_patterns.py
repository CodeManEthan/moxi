"""What a pattern finds among the names of all MCP tools, held against `re` asked name by
name."""

from __future__ import annotations

import random
import re

import pytest

from moxi_loadout.patterns import Pattern, Unreadable, Unsure, answers

NAMES = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-"


@pytest.mark.parametrize("text", [
    "a", "^a", "a$", "^mcp__a$", "[Bb]", "[b-d]", "[^a]", "[^a-z]", "[_-]", "[a-]", "[-a]", ".",
    r"\w", r"\W", r"\d", r"\D", r"\s", r"\S", r"[\w-]", r"[^\W_]", r"\x62", r"\u0062", r"[\x62-\x64]",
    r"\-", r"\.", r"\ba", r"a\b", r"\Ba", r"a\B", "a*b", "a+b", "a?b", "a{2}b", "a{2,}b", "a{1,2}b",
    "a*?b", "a{1,2}?b", "(a|b)c", "(?:a|)c", "(a|b-)*c", "((a|b)c?)+$", "a|b", "(^|_)a", "a{0}b",
    "", "()", "[a-c-]", "[%-0]",
])
def test_a_pattern_finds_in_a_name_what_re_finds(text):
    pattern = Pattern(text)
    rng = random.Random(text)
    names = ["", *NAMES, *("".join(rng.choices("aabbcdz_-0.:", k=rng.randint(2, 7)))
                           for _ in range(200))]
    for name in names:
        assert pattern.found_in(name) is (re.search(text, name) is not None), name


@pytest.mark.parametrize("text", [
    "(?=a)b", "(?!Bash)", "(?<=a)b", "(?<!a)b", r"(a)\1", "[", "[^", "[a", "(", "(a", ")", "a)",
    "*", "+a", "(?:*)", "a|?", "a{2,1}", "[z-a]", "a\\", "[a\\",
])
def test_what_no_harness_reads(text):
    with pytest.raises(Unreadable):
        Pattern(text)


@pytest.mark.parametrize("text", [
    "(?i)a", "(?i:a)", "(?P<n>a)", "(?<n>a)", "(?>a)", "(?#a)",     # a flag, a name, and such
    "a++", "a*+", "a{2}+", "a**", "a{2}{3}", "^*", r"\b+", "$?",     # a repeat of a repeat
    "{2}", "a{", "a{,2}", "a{x}", "a}", "a]",
    "[]a]", "[^]a]", "[[a]", "[[:alpha:]]", "[a&&b]", "[a--b]", "[a~~b]", r"[\w-a]", r"[a-\w]",
    r"\A", r"\Z", r"\z", r"\a", r"\0", r"\pL", r"\p{L}", r"\cA", r"\x6", r"\x{62}", r"\u00e9",
    r"\<a", r"[\b]", r"[\1]", "é", "[é]",
    "a{9999}", "((a{0}){999}){999}", "(" * 40 + ")" * 40, "a" * 700,   # too large
], ids=lambda text: text[:20])
def test_what_loadout_cant_tell(text):
    with pytest.raises(Unsure):
        Pattern(text)


def test_a_pattern_with_too_many_ways_is_left_unsaid():
    pattern = Pattern("(a|-)*a(a|-){14}__")
    with pytest.raises(Unsure):
        answers([(pattern, False)])
    assert pattern.found_in("a" * 20 + "__")   # one name can still be asked


@pytest.mark.parametrize("text, found", [
    ("mcp__.*", {True}), (r"mcp__\w", {True, False}), ("^Edit$", {False}), ("Edit", {True, False}),
    ("mcp__[Pp]robe__.*", {True, False}), ("^mcp__", {True}), ("^mcp$", {False}),
    ("__$", {True, False}), ("^mcp__$", {False}), ("^mcp__a__$", {False}), (r"\.", {False}),
    (r"^mcp__\S+__[\w-]+$", {True}), ("", {True}), ("mcp_[^_]", {True, False}),
])
def test_what_is_answered_over_every_mcp_tool(text, found):
    said = answers([(Pattern(text), False)])
    assert {answer for answer, in said} == found
    for (answer,), name in said.items():
        assert re.fullmatch(r"mcp__[\w-]+__[\w-]+", name)
        assert (re.search(text, name) is not None) is answer


def test_a_pattern_asked_of_the_name_with_no_hyphens():
    pattern = Pattern("^mcp__a-b")
    assert set(answers([(pattern, False), (pattern, True)])) == {(True, False), (False, False)}
    both = Pattern("^mcp__a[-_]b")
    assert set(answers([(both, False), (both, True)])) == {(True, True), (False, False)}
