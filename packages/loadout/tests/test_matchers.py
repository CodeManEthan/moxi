"""What a hook's matcher means in Claude, and what finds the same names in a harness."""

from __future__ import annotations

import re

import pytest

from moxi_loadout import matchers, patterns


@pytest.mark.parametrize("matcher, names", [
    ("Edit", ["Edit"]),
    ("Edit|Write", ["Edit", "Write"]),
    ("Edit, Write", ["Edit", "Write"]),
    (" Edit ,Write | Bash,", ["Edit", "Write", "Bash"]),
    ("code-reviewer", ["code-reviewer"]),
    (",", []),
    ("", None),
    ("*", None),
    ("Edit.*", None),
    ("^my-plugin:reviewer$", None),
])
def test_what_claude_reads_as_a_list(matcher, names):
    assert matchers.listed(matcher) == names


def test_one_matcher_finds_by_two_rules():
    for matcher, name, means, finds in [
            ("Edit", "Edit", True, True), ("Edit", "NotebookEdit", False, False),
            ("Edit, Write", "Edit", True, False), ("Edit.*", "NotebookEdit", True, True),
            ("code-review", "code-reviewer", False, True)]:
        assert matchers.meaning(matcher)(name) is means, (matcher, name)
        assert matchers.finder(matcher)(name) is finds, (matcher, name)


@pytest.mark.parametrize("matcher", ["(?!Bash)", "(?<=a)b", r"(a)\1", "[", "(", "a{2,1}"])
def test_a_matcher_a_harness_cant_read(matcher):
    assert matchers.finder(matcher) is None


@pytest.mark.parametrize("name, own", [
    ("mcp__brave-search__look", "mcp__brave_search__look"),
    ("mcp__a__do-it", "mcp__a__do_it"),
    ("mcp__reports__v2__x", "mcp__reports__v2__x"),
    ("code-reviewer", "code-reviewer"),
])
def test_an_mcp_tool_has_its_own_name_in_a_harness(name, own):
    assert matchers.own_name(name) == own


#: Matchers by what becomes of the MCP tools' calls where the same text stands in the
#: harness's file: whether any arrives, and whether one is lost.
MCP_CALLS = [
    *[(matcher, True, False) for matcher in [
        "", "*", ".*", "mcp__.*", "mcp__[Pp]robe__.*", "mcp__.*__[Ee]cho.*", "mcp__.*[Dd]elete.*",
        "mcp__[b-d]x__.*", "mcp__[^a]", "[^a]", r"mcp__\w+__x", r"mcp__\x62__.*", r"mcp__\d{2,3}__.*",
        "^mcp__(?:[Aa]|b_c)__x{2,3}$", "mcp__([Gg]it){2}[Hh]ub__.*?", "(^|_)[Gg]et$", "[Ss]earch",
        "mcp__[Aa][-_]b__.*", "mcp__a__x|mcp__b__y", "Edit.*", "Read,|x"]],
    *[(matcher, True, True) for matcher in [
        "mcp__(probe|[Bb]rave-search)__.*", "mcp__[Bb]?-?x__.*", "mcp__[^_]+__get", "mcp__a__[b-]",
        "mcp__([Aa]-|[Bb])+__.*", r"mcp__[Gg]it\b.*", "mcp__a__x|mcp__a-b__c"]],
    *[(matcher, False, True) for matcher in [
        "mcp__[Bb]rave-search__.*", "[b-d]-", r"mcp__\x62-c__.*", r"\W", r"mcp__(\w+-)+[gG]et$",
        "mcp__a-b__c", "mcp__a__x, mcp__b__y"]],
    *[(matcher, False, False) for matcher in [
        "Edit|Write", "^Edit$", "^[Ee]dit$", "^Notebook", "mcp__a", "^mcp__[Aa]__$", "[.:]", ","]],
]


@pytest.mark.parametrize("matcher, arrives, loses", MCP_CALLS)
def test_what_becomes_of_the_mcp_calls_is_certain(matcher, arrives, loses):
    calls = matchers.mcp_calls(matcher, matcher)
    assert (calls.arrives, bool(calls.lost)) == (arrives, loses)
    for name in calls.lost if matchers.listed(matcher) is None else []:
        assert re.search(matcher, name) and not re.search(matcher, name.replace("-", "_"))


@pytest.mark.parametrize("matcher", ["(?i)mcp__.*", r"mcp__\A", "mcp__a++__x", "a{9999}"])
def test_a_matcher_loadout_cant_read_for_certain_is_never_said_to_find_or_miss(matcher):
    for ask in (matchers.meaning, matchers.finder, lambda one: matchers.mcp_calls(one, one)):
        with pytest.raises(patterns.Unsure):
            ask(matcher)


def test_a_matcher_that_means_less_in_claude_loses_calls():
    assert matchers.mcp_calls("mcp__[ab]__.*", "mcp__a__.*").lost
    assert matchers.mcp_calls("mcp__a-b__.*", "mcp__a_b__.*").lost   # found in the harness alone
    assert not matchers.mcp_calls("mcp__a-b__.*", "mcp__a[-_]b__.*").lost


@pytest.mark.parametrize("matcher, both", [
    ("Edit, Write", "Edit|Write"),
    ("mcp__a-b__c, Edit", "mcp__a-b__c|mcp__a_b__c|Edit"),
    ("mcp__a-b__.*", "mcp__a[-_]b__.*"),
    (r"mcp__a\-b__[a-z-]+\.", r"mcp__a[-_]b__[a-z-]+\."),
    ("mcp__.*", "mcp__.*"),
])
def test_a_matcher_written_for_both(matcher, both):
    assert matchers.for_both(matcher) == both
    if "[a-z-]" not in matcher:
        assert matchers.mcp_calls(matcher, both).lost == []
