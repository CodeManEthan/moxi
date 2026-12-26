"""What a hook's matcher means in Claude, and what finds the same names in a harness."""

from __future__ import annotations

import pytest

from moxi_loadout import matchers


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


@pytest.mark.parametrize("matcher, name", [
    ("mcp__(a-b|c)__.*", "mcp__a-b__x"),
    ("mcp__(?:a|b(?P<n>c-d))__x", "mcp__bc-d__x"),
    ("^mcp__[a-z]{3}-?__get_.+$", "mcp__xxx-__get_x"),
    (r"mcp__a\.?__\d+", "mcp__a__0"),
    ("mcp__a__x*(y|)$", "mcp__a__xy"),
    ("search__.*", "mcp__search__x"),
    (r"mcp__a\b.*", "mcp__a-__tool"),
])
def test_a_pattern_is_written_out_as_names_it_finds(matcher, name):
    assert name in matchers.mcp_names(matcher)
    assert all(map(matchers.meaning(matcher), matchers.mcp_names(matcher)))


@pytest.mark.parametrize("matcher", ["Edit|Write", "^Edit$", "^Notebook", "startup"])
def test_a_matcher_that_means_no_mcp_tool_gives_none(matcher):
    assert matchers.mcp_names(matcher) == []


@pytest.mark.parametrize("matcher, both", [
    ("Edit, Write", "Edit|Write"),
    ("mcp__a-b__c, Edit", "mcp__a-b__c|mcp__a_b__c|Edit"),
    ("mcp__a-b__.*", "mcp__a[-_]b__.*"),
    (r"mcp__a\-b__[a-z-]+\.", r"mcp__a[-_]b__[a-z-]+\."),
    ("mcp__.*", "mcp__.*"),
])
def test_a_matcher_written_for_both(matcher, both):
    assert matchers.for_both(matcher) == both
    means, finds = matchers.meaning(both), matchers.finder(both)
    for name in matchers.mcp_names(matcher) if "[a-z-]" not in matcher else []:
        assert means(name) and finds(matchers.own_name(name)), name
