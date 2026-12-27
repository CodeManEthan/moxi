"""The instruction files of the person's own a tool reads at each start: found, measured
and listed for the start count, without a text leaving the search.

Each test builds a made-up home, project and administrator's folders under its own temp
folder, and judges only the files under it: a walk up leaves that folder."""

from __future__ import annotations

import errno
import json
import logging
import ntpath
import os
import socket
import stat
import sys
import time
import types
from pathlib import Path

import pytest

from moxi_turns import own_files, startcost
from moxi_turns.acp import grok
from moxi_turns.own_files import EVERY_PROJECT as EVERY
from moxi_turns.own_files import THIS_DIR as THIS

#: A word only the made-up files, settings, addresses and env hold, which no answer, repr
#: or log may show.
MARK = "QUINCEWORD"


def _link(path: Path, target: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.symlink_to(target, target_is_directory=target.is_dir())
    except (OSError, NotImplementedError):
        pytest.skip("this system makes no symbolic links for this account")


@pytest.fixture
def place(tmp_path, monkeypatch):
    """A home, a project in it and every administrator's folder, all under the test's temp
    folder, and a way to ask about a launch there."""
    root = Path(os.path.realpath(tmp_path))
    home = root / "home"
    project = home / "code" / "proj"
    project.mkdir(parents=True)
    admin = root / "admin"
    env = {"HOME": str(home), "USERPROFILE": str(home)}
    if sys.platform == "win32":
        env.update(ProgramFiles=str(admin / "pf"), ProgramData=str(admin / "pd"))
        managed_dir = admin / "pf" / "ClaudeCode"
        codex_admin = admin / "pd" / "OpenAI" / "Codex"
        opencode_admin = admin / "pd" / "opencode"
    else:
        managed_dir = admin / "claude"
        codex_admin = admin / "codex"
        opencode_admin = admin / "opencode"
        monkeypatch.setitem(grok.MANAGED, sys.platform,
                            str(managed_dir / "managed-settings.json"))
        monkeypatch.setitem(own_files.ADMIN_DIRS["codex"], sys.platform, str(codex_admin))
        monkeypatch.setitem(own_files.ADMIN_DIRS["opencode"], sys.platform,
                            str(opencode_admin))

    def write(path, text=""):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)
        return path

    def ask(harness, cwd=None, settings=None, more_env=None, env=None, deadline_s=20.0):
        given = dict(env if env is not None else place.env)
        given.update(more_env or {})
        request = startcost.PreviewRequest(harness, str(cwd or project),
                                           settings=settings or {}, env=given)
        return own_files.find_own_files(request, deadline=time.monotonic() + deadline_s)

    def listed(answer, *, approval=False):
        """The files under the temp folder: path, scope, chars (and needs_approval)."""
        out = []
        for one in answer.files:
            path = Path(one.path)
            if root in path.parents:
                out.append((path, one.scope, one.chars, *((one.needs_approval,)
                                                          if approval else ())))
        return out

    place = types.SimpleNamespace(
        root=root, home=home, project=project, env=env, managed_dir=managed_dir,
        managed=managed_dir / "managed-settings.json", codex_admin=codex_admin,
        opencode_admin=opencode_admin, claude=home / ".claude", codex=home / ".codex",
        opencode=home / ".config" / "opencode", write=write, ask=ask, listed=listed)
    return place


def _no_repository_above(root: Path) -> None:
    if any((parent / ".git").exists() for parent in root.parents):
        pytest.skip("a folder above the temp folder holds a repository")


# -- Claude Code: the places ---------------------------------------------------------------


def test_claude_code_reads_each_place_in_order_with_its_scope(place):
    w, p = place.write, place.project
    sub = p / "sub"
    w(place.managed_dir / "CLAUDE.md", "managed")
    w(place.managed, json.dumps({"claudeMd": "text"}))
    w(place.claude / "CLAUDE.md", "user!")
    w(place.claude / "rules" / "b.md", "bb")
    w(place.claude / "rules" / "a" / "z.md", "zzz")
    w(place.home / "code" / "CLAUDE.md", "up")
    w(p / "CLAUDE.md", "p1")
    w(p / ".claude" / "CLAUDE.md", "p22")
    w(p / ".claude" / "rules" / "r.md", "rrrr")
    w(p / "CLAUDE.local.md", "local")
    w(sub / "CLAUDE.md", "s")
    answer = place.ask("claude", cwd=sub)
    assert place.listed(answer) == [
        (place.managed_dir / "CLAUDE.md", EVERY, 7),
        (place.managed, EVERY, 4),
        (place.claude / "CLAUDE.md", EVERY, 5),
        (place.claude / "rules" / "a" / "z.md", EVERY, 3),
        (place.claude / "rules" / "b.md", EVERY, 2),
        (place.home / "code" / "CLAUDE.md", THIS, 2),
        (p / "CLAUDE.md", THIS, 2),
        (p / ".claude" / "CLAUDE.md", THIS, 3),
        (p / ".claude" / "rules" / "r.md", THIS, 4),
        (p / "CLAUDE.local.md", THIS, 5),
        (sub / "CLAUDE.md", THIS, 1),
    ]
    assert answer.is_known and not answer.at_least and answer.gaps == ()
    assert answer.total_chars == sum(one.chars for one in answer.files)
    assert answer.total_tokens == startcost.rounded_tokens(answer.total_chars, "claude")
    assert all(one.tokens == startcost.rounded_tokens(one.chars, "claude")
               for one in answer.files)


@pytest.mark.parametrize(("harness", "filename", "tokens"), [
    ("claude", "CLAUDE.md", (100, 200, 300)),
    ("codex", "AGENTS.md", (75, 150, 230)),
])
def test_the_tools_rate_counts_own_files_and_their_total(place, harness, filename, tokens):
    home_file = place.write(place.home / f".{harness}" / filename, "a" * 300)
    project_file = place.write(place.project / filename, "b" * 600)
    answer = place.ask(harness)
    assert place.listed(answer) == [(home_file, EVERY, 300), (project_file, THIS, 600)]
    assert answer.total_chars == 900
    assert tuple(one.tokens for one in answer.files) + (answer.total_tokens,) == tokens


def test_a_dir_under_the_home_lists_claude_codes_own_files_once(place):
    place.write(place.claude / "CLAUDE.md", "user")
    place.write(place.claude / "rules" / "r.md", "rule")
    assert place.listed(place.ask("claude")) == [
        (place.claude / "CLAUDE.md", EVERY, 4), (place.claude / "rules" / "r.md", EVERY, 4)]


def test_claude_codes_managed_drop_ins_add_to_the_managed_settings(place):
    place.write(place.managed, json.dumps({"claudeMd": "base"}))
    drop = place.managed_dir / "managed-settings.d"
    place.write(drop / "10-a.json", json.dumps({"claudeMd": "later text"}))
    place.write(drop / ".hidden.json", "{not json")
    place.write(place.project / "CLAUDE.md", "p")
    place.write(drop / "20-b.json", json.dumps({"claudeMdExcludes": ["**/proj/CLAUDE.md"]}))
    assert place.listed(place.ask("claude")) == [(drop / "10-a.json", EVERY, 10)]


# -- Claude Code: AGENTS.md ------------------------------------------------------------------


def test_agents_md_alone_is_read_in_its_dir(place):
    p = place.project
    place.write(p / "AGENTS.md", "aaa")
    place.write(p / ".claude" / "AGENTS.md", "bb")
    assert place.listed(place.ask("claude")) == [
        (p / "AGENTS.md", THIS, 3), (p / ".claude" / "AGENTS.md", THIS, 2)]


@pytest.mark.parametrize("beside", ["CLAUDE.md above", "empty CLAUDE.local.md",
                                    "excluded .claude/CLAUDE.md"])
def test_agents_md_is_not_read_beside_a_claude_md_of_the_dirs(place, beside):
    p = place.project
    place.write(p / "AGENTS.md", "aaa")
    settings = {}
    if beside == "CLAUDE.md above":
        place.write(place.home / "code" / "CLAUDE.md", "x")
    elif beside == "empty CLAUDE.local.md":
        place.write(p / "CLAUDE.local.md", "")
    else:
        place.write(p / ".claude" / "CLAUDE.md", "x")
        settings = {"settings": json.dumps({"claudeMdExcludes": ["**/.claude/CLAUDE.md"]})}
    found = [path for path, _, _ in place.listed(place.ask("claude", settings=settings))]
    assert p / "AGENTS.md" not in found


def test_agents_md_is_read_beside_only_the_persons_own_the_managed_and_rules(place):
    p = place.project
    place.write(place.claude / "CLAUDE.md", "u")
    place.write(place.managed_dir / "CLAUDE.md", "m")
    place.write(p / ".claude" / "rules" / "r.md", "r")
    place.write(p / "AGENTS.md", "aaa")
    found = [path for path, _, _ in place.listed(place.ask("claude"))]
    assert found[-1] == p / "AGENTS.md"


def _option(value, name="cc-plugin-agents-md@builtin"):
    return {"pluginConfigs": {name: {"options": {"instructionFiles": value}}}}


@pytest.mark.parametrize("where", ["managed", "launch", "user", "project", "local"])
@pytest.mark.parametrize("value", ["claude-md-and-agents-md", "claude-md", "managed-only",
                                   "something else"])
def test_the_instruction_files_option_from_each_settings_file(place, where, value):
    p = place.project
    place.write(place.managed_dir / "CLAUDE.md", "m")
    place.write(place.claude / "CLAUDE.md", "uu")
    place.write(p / "CLAUDE.md", "ccc")
    place.write(p / "AGENTS.md", "aaaa")
    text = json.dumps(_option(value))
    settings = {}
    files = {"managed": place.managed, "user": place.claude / "settings.json",
             "project": p / ".claude" / "settings.json",
             "local": p / ".claude" / "settings.local.json"}
    if where == "launch":
        settings = {"settings": text}
    else:
        place.write(files[where], text)
    counts = where not in ("project", "local")
    mode = value if counts else "default"
    want = {"claude-md-and-agents-md": [1, 2, 3, 4], "managed-only": [1]}.get(mode, [1, 2, 3])
    assert [chars for _, _, chars in place.listed(place.ask("claude", settings=settings))] \
        == want


def test_managed_settings_win_over_the_launchs_and_those_over_the_persons(place):
    p = place.project
    place.write(p / "CLAUDE.md", "c")
    place.write(p / "AGENTS.md", "aa")
    place.write(place.claude / "settings.json", json.dumps(_option("claude-md")))
    both = {"settings": json.dumps(_option("claude-md-and-agents-md", "agents-md@builtin"))}
    assert len(place.listed(place.ask("claude", settings=both))) == 2
    place.write(place.managed, json.dumps(_option("claude-md")))
    assert len(place.listed(place.ask("claude", settings=both))) == 1
    place.managed.unlink()
    off = {"settings": json.dumps({**_option("claude-md-and-agents-md"),
                                   "enabledPlugins": {"cc-plugin-agents-md@builtin": False}})}
    assert len(place.listed(place.ask("claude", settings=off))) == 1


# -- Claude Code: rules ------------------------------------------------------------------


def test_rules_in_subdirs_and_a_rule_with_paths_in_each_form(place):
    rules = place.project / ".claude" / "rules"
    w = place.write
    w(rules / "plain.md", "plain")
    w(rules / "s" / "deep.md", "deep")
    w(rules / "str.md", "---\npaths: src/**\n---\nlater")
    w(rules / "quoted.md", '---\npaths: "src/**"\n---\nlater')
    w(rules / "flow.md", "---\npaths: [src/**, lib/**]\n---\nlater")
    w(rules / "block.md", "---\ndescription: x\npaths:\n  - src/**\n---\nlater")
    w(rules / "empty.md", "---\npaths: []\n---\nnow")
    w(rules / "other.md", "---\ndescription: x\n---\nbody text")
    w(rules / "nested.md", "---\nmeta:\n  paths: src/**\n---\nhere")
    w(rules / "unclosed.md", "---\npaths: src/**\nno end")
    w(rules / "notes.txt", "not a rule")
    assert place.listed(place.ask("claude")) == [
        (rules / "empty.md", THIS, 3), (rules / "nested.md", THIS, 4),
        (rules / "other.md", THIS, 9), (rules / "plain.md", THIS, 5),
        (rules / "s" / "deep.md", THIS, 4),
        (rules / "unclosed.md", THIS, len("---\npaths: src/**\nno end"))]


def test_a_linked_rule_and_dir_are_read_once_and_outside_cwd_need_approval(place):
    shared = place.root / "shared"
    place.write(shared / "one.md", "1")
    place.write(shared / "dir" / "two.md", "22")
    rules = place.project / ".claude" / "rules"
    place.write(rules / "own.md", "own")
    _link(rules / "one.md", shared / "one.md")
    _link(rules / "dir", shared / "dir")
    _link(shared / "dir" / "loop", shared / "dir")
    assert place.listed(place.ask("claude"), approval=True) == [
        (rules / "dir" / "two.md", THIS, 2, True), (rules / "one.md", THIS, 1, True),
        (rules / "own.md", THIS, 3, False)]


# -- Claude Code: imports and comments -------------------------------------------------------


def test_imports_each_way_four_hops_deep(place):
    p, w = place.project, place.write
    text = "\n".join([
        "@docs/a.md",
        "see @~/mine.md",
        "@my\\ file.md",
        "`@code.md` in a span",
        "```", "@fenced.md", "```",
        "<!-- @commented.md -->",
        "mail me@example.com",
        "@missing.md",
        "@chain1.md",
        "@cycle_a.md",
        "@twice.md @docs/../twice.md",
        "@'quoted.md'",
    ]) + "\n"
    w(p / "CLAUDE.md", text)
    w(p / "docs" / "a.md", "a")
    w(place.home / "mine.md", "mm")
    w(p / "my file.md", "spa")
    for name in ("code.md", "fenced.md", "commented.md", "quoted.md", "example.com"):
        w(p / name, "never")
    for at in range(1, 6):
        w(p / f"chain{at}.md", f"@chain{at + 1}.md")
    w(p / "cycle_a.md", "@cycle_b.md")
    w(p / "cycle_b.md", "@cycle_a.md")
    w(p / "twice.md", "two")
    assert place.listed(place.ask("claude"), approval=True) == [
        (p / "CLAUDE.md", THIS, len(text) - len("<!-- @commented.md -->"), False),
        (p / "docs" / "a.md", THIS, 1, False),
        (place.home / "mine.md", THIS, 2, True),
        (p / "my file.md", THIS, 3, False),
        *((p / f"chain{at}.md", THIS, 10, False) for at in range(1, 5)),
        (p / "cycle_a.md", THIS, 11, False),
        (p / "cycle_b.md", THIS, 11, False),
        (p / "twice.md", THIS, 3, False),
    ]


def test_an_import_from_a_file_for_every_project_needs_no_approval(place):
    place.write(place.claude / "CLAUDE.md", "@../elsewhere.md")
    place.write(place.home / "elsewhere.md", "e")
    assert place.listed(place.ask("claude"), approval=True) == [
        (place.claude / "CLAUDE.md", EVERY, 16, False),
        (place.home / "elsewhere.md", EVERY, 1, False)]


def test_an_import_of_a_linked_rule_needs_approval_too(place):
    shared = place.root / "shared"
    place.write(shared / "rule.md", "@../inner.md")
    place.write(place.project / ".claude" / "inner.md", "in")
    _link(place.project / ".claude" / "rules" / "rule.md", shared / "rule.md")
    assert place.listed(place.ask("claude"), approval=True) == [
        (place.project / ".claude" / "rules" / "rule.md", THIS, 12, True),
        (place.project / ".claude" / "inner.md", THIS, 2, True)]


COMMENTED = ("<!-- gone -->kept\n"
             "   <!-- three spaces -->x\n"
             "    <!-- four spaces stay -->\n"
             "<!--\nmany\nlines\n-->after\n"
             "text <!-- inline stays -->\n"
             "```\n<!-- fenced stays -->\n```\n"
             "<!-- never closes\n")
UNCOMMENTED = ("kept\n"
               "   x\n"
               "    <!-- four spaces stay -->\n"
               "after\n"
               "text <!-- inline stays -->\n"
               "```\n<!-- fenced stays -->\n```\n"
               "<!-- never closes\n")


def test_comments_that_begin_a_line_outside_code_are_taken_out(place):
    assert own_files._without_comments(COMMENTED, tick=lambda: None) == UNCOMMENTED
    place.write(place.project / "CLAUDE.md", COMMENTED)
    assert place.listed(place.ask("claude")) == [
        (place.project / "CLAUDE.md", THIS, len(UNCOMMENTED))]
    for blank in ("<!-- only a comment -->\n", "<!-- only a comment -->", " \n\t\n"):
        place.write(place.project / "CLAUDE.md", blank)
        assert place.listed(place.ask("claude")) == []


def _comments_reference(text):
    """Strip comments by joining the unprocessed lines before each search."""
    out = []
    lines = text.splitlines(keepends=True)
    fence = None
    while lines:
        line, *lines = lines
        mark = own_files._fence(line)
        if fence is not None:
            if own_files._closes(line, mark, fence):
                fence = None
        elif mark is not None:
            fence = mark
        else:
            stripped = line.lstrip(" ")
            lead = len(line) - len(stripped)
            if lead <= 3 and stripped.startswith("<!--"):
                rest = line + "".join(lines)
                end = rest.find("-->", lead + 4)
                if end >= 0:
                    kept, newline, tail = rest[end + 3:].partition("\n")
                    out.extend((line[:lead], kept, newline))
                    lines = tail.splitlines(keepends=True)
                    continue
        out.append(line)
    return "".join(out)


@pytest.mark.parametrize("text", [
    COMMENTED,
    "<!-- first --><!-- second -->\n<!-- third -->",
    "<!--\nclosing -->\n~~~ info with `\n<!-- kept -->\n~~~\n<!-- gone -->",
    "<!-- before -->```\n<!-- after -->\n",
    "<!-- first\rsecond -->text\r<!-- kept until LF -->\n<!-- gone -->\r\n",
    "<!-- open\u2028across a separator -->\u2029<!-- kept until LF -->\n",
    "<!-- -->\n<!-- unclosed\n```\n<!-- also unclosed",
])
def test_comment_scan_preserves_the_previous_output(text):
    assert own_files._without_comments(text, tick=lambda: None) == _comments_reference(text)


@pytest.mark.parametrize("comments", [2_000, 4_000])
def test_comment_scan_does_linear_work(comments):
    class CountedText(str):
        searched_chars = 0
        searches = 0
        splits = 0

        def splitlines(self, *, keepends=False):
            self.splits += 1
            return super().splitlines(keepends=keepends)

        def find(self, sub, start):
            position = super().find(sub, start)
            end = len(self) if position < 0 else position + len(sub)
            self.searched_chars += end - start
            self.searches += 1
            return position

    text = CountedText(" <!-- first\nsecond -->keep\n" * comments)
    assert own_files._without_comments(text, tick=lambda: None) == " keep\n" * comments
    assert text.splits == 1
    assert text.searches == 2 * comments
    assert text.searched_chars <= len(text)


def test_comment_scan_checks_the_search_deadline(place, monkeypatch):
    scanning = False
    ticks = 0
    strip = own_files._without_comments

    def monotonic():
        nonlocal ticks
        if scanning:
            ticks += 1
        return 2.0 if ticks >= 3 else 0.0

    def expire_during_scan(*args, **kwargs):
        nonlocal scanning
        scanning = True
        return strip(*args, **kwargs)

    monkeypatch.setattr(own_files, "time", types.SimpleNamespace(monotonic=monotonic))
    monkeypatch.setattr(own_files, "_without_comments", expire_during_scan)
    place.write(place.project / "CLAUDE.md", "<!-- gone -->keep\n" * 50)
    request = startcost.PreviewRequest("claude", str(place.project), env=place.env)
    answer = own_files.find_own_files(request, deadline=1.0)
    assert answer.gaps == (own_files.LATE,)
    assert answer.files == ()
    assert ticks == 3


def test_inline_triple_backticks_leave_later_comments_and_imports_visible(place):
    span = "```@ignore.md``` is inline\n"
    instruction = place.write(place.project / "CLAUDE.md",
                              span + "<!-- gone -->\n@real.md\n")
    place.write(place.project / "ignore.md", "ignored")
    imported = place.write(place.project / "real.md", "found")
    assert place.listed(place.ask("claude")) == [
        (instruction, THIS, len(span + "\n@real.md\n")),
        (imported, THIS, 5),
    ]


# -- Claude Code: excludes, switches, sources, added folders ----------------------------------


def test_excludes_by_path_and_pattern_never_the_managed_text(place):
    p = place.project
    place.write(place.managed_dir / "CLAUDE.md", "m")
    place.write(place.managed, json.dumps({"claudeMd": "mt"}))
    place.write(p / "CLAUDE.md", "p @x.md")
    place.write(p / "x.md", "imported")
    place.write(p / ".claude" / "CLAUDE.md", "pp")
    place.write(p / "CLAUDE.local.md", "ppp")
    excludes = [str(p / "CLAUDE.md").replace("\\", "/"), "**/.claude/CLAUDE.md", "[unclosed",
                "{a,b", str(place.managed_dir).replace("\\", "/") + "/**"]
    place.write(place.claude / "settings.json", json.dumps({"claudeMdExcludes": excludes}))
    assert place.listed(place.ask("claude")) == [
        (place.managed_dir / "CLAUDE.md", EVERY, 1), (place.managed, EVERY, 2),
        (p / "CLAUDE.local.md", THIS, 3)]


@pytest.mark.parametrize("by", ["the link's path", "the real path", "none"])
def test_an_exclude_matches_a_link_by_either_path(place, by):
    real = place.write(place.root / "elsewhere" / "real.md", "r")
    _link(place.project / "CLAUDE.md", real)
    pattern = {"the link's path": "**/proj/CLAUDE.md", "the real path": "**/elsewhere/*.md",
               "none": "**/nothing.md"}[by]
    found = place.listed(place.ask("claude", settings={
        "settings": json.dumps({"claudeMdExcludes": [pattern]})}))
    assert found == ([] if by != "none" else [(place.project / "CLAUDE.md", THIS, 1)])


SWITCHES = ["CLAUDE_CODE_DISABLE_CLAUDE_MDS", "CLAUDE_CODE_SIMPLE", "CLAUDE_CODE_SAFE_MODE"]


@pytest.mark.parametrize("name", SWITCHES)
@pytest.mark.parametrize("by", ["env", "settings file", "launch settings"])
def test_a_switch_turns_every_file_off_and_disagreeing_answers_are_not_known(
        place, name, by):
    place.write(place.managed_dir / "CLAUDE.md", "m")
    place.write(place.project / "CLAUDE.md", "p")
    settings = {}
    if by == "env":
        answer = place.ask("claude", more_env={name: "1"})
    elif by == "settings file":
        place.write(place.claude / "settings.json", json.dumps({"env": {name: "true"}}))
        answer = place.ask("claude")
    else:
        settings = {"settings": json.dumps({"env": {name: True}})}
        answer = place.ask("claude", settings=settings)
    assert answer.is_known and answer.files == () and not answer.at_least
    other = place.ask("claude", settings=settings,
                      more_env={name: "0"} if by != "env" else None)
    if by != "env":
        assert not other.is_known and name in other.reason and other.files == ()


@pytest.mark.parametrize("flag", ["--bare", "--safe-mode"])
def test_a_flag_turns_every_file_off(place, flag):
    place.write(place.managed_dir / "CLAUDE.md", "m")
    place.write(place.project / "CLAUDE.md", "p")
    answer = place.ask("claude", settings={"extra_flags": ["--verbose", flag]})
    assert answer.is_known and answer.files == ()


@pytest.mark.parametrize(("sources", "kept"), [
    (["--setting-sources", "project,local"], {"m", "p", "x", "l"}),
    (["--setting-sources=user,local"], {"m", "u", "r", "l"}),
    (["--setting-sources", "user,project"], {"m", "u", "r", "p", "x"}),
])
def test_each_setting_source_left_out_reads_none_of_its_files(place, sources, kept):
    p = place.project
    texts = {place.managed_dir / "CLAUDE.md": "m", place.claude / "CLAUDE.md": "u",
             place.claude / "rules" / "r.md": "r", p / "CLAUDE.md": "p",
             p / ".claude" / "rules" / "x.md": "x", p / "CLAUDE.local.md": "l"}
    for path, text in texts.items():
        place.write(path, text)
    left_out = {"user": place.claude / "settings.json",
                "project": p / ".claude" / "settings.json",
                "local": p / ".claude" / "settings.local.json"}
    named = sources[-1].rsplit("=", 1)[-1].split(",")
    for source, path in left_out.items():
        if source not in named:
            place.write(path, "{a settings file left out is not read")
    answer = place.ask("claude", settings={"extra_flags": sources})
    assert answer.is_known
    assert {texts[path] for path, _, _ in place.listed(answer)} == kept


@pytest.mark.parametrize("switch", [True, False])
def test_added_dirs_give_their_files_only_with_the_variable(place, switch):
    extra = place.root / "extra"
    other = place.root / "other"
    for one_dir in (extra, other):
        place.write(one_dir / "CLAUDE.md", "e")
        place.write(one_dir / ".claude" / "CLAUDE.md", "ee")
        place.write(one_dir / ".claude" / "rules" / "r.md", "eee")
        place.write(one_dir / "CLAUDE.local.md", "eeee")
        place.write(one_dir / "AGENTS.md", "never")
    env = {"CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD": "1"} if switch else {}
    answer = place.ask("claude", more_env=env, settings={
        "add_dir": [str(extra)], "extra_flags": ["--add-dir", str(other), "--verbose"]})
    want = [(one_dir / name, THIS, len(text)) for one_dir in (extra, other)
            for name, text in (("CLAUDE.md", "e"), (Path(".claude", "CLAUDE.md"), "ee"),
                               (Path(".claude", "rules", "r.md"), "eee"),
                               ("CLAUDE.local.md", "eeee"))]
    assert place.listed(answer) == (want if switch else [])


def test_claude_codes_memory_notes_are_not_listed(place):
    place.write(place.claude / "projects" / "x" / "memory" / "MEMORY.md", "notes")
    place.write(place.project / "MEMORY.md", "notes")
    assert place.listed(place.ask("claude")) == []


# -- Codex -----------------------------------------------------------------------------------


def test_codex_reads_its_override_first_and_passes_over_a_blank_one(place):
    place.write(place.codex / "AGENTS.override.md", "  over  \n")
    place.write(place.codex / "AGENTS.md", "plain")
    assert place.listed(place.ask("codex")) == [
        (place.codex / "AGENTS.override.md", EVERY, 4)]
    place.write(place.codex / "AGENTS.override.md", " \n\t")
    assert place.listed(place.ask("codex")) == [(place.codex / "AGENTS.md", EVERY, 5)]


def test_codex_reads_one_file_a_dir_from_the_root_down(place):
    p, w = place.project, place.write
    (p / ".git").mkdir()
    sub = p / "sub"
    w(place.home / "code" / "AGENTS.md", "above the root")
    w(p / "AGENTS.md", "root")
    w(p / "AGENTS.override.md", "over")
    w(sub / "AGENTS.md", "sub")
    assert place.listed(place.ask("codex", cwd=sub)) == [
        (p / "AGENTS.override.md", THIS, 4), (sub / "AGENTS.md", THIS, 3)]
    w(p / "AGENTS.override.md", "\n")
    assert place.listed(place.ask("codex", cwd=sub)) == [(sub / "AGENTS.md", THIS, 3)]


def test_codex_fallback_names_good_and_bad(place):
    p = place.project
    (p / ".git").mkdir()
    place.write(place.codex / "config.toml",
                'project_doc_fallback_filenames = ["", ".", "..", "a/b", "n\\u0000ul", '
                '"GUIDE.md", "LATER.md"]\n')
    place.write(p / "a" / "b", "never")
    place.write(p / "GUIDE.md", "guide")
    place.write(p / "LATER.md", "later")
    assert place.listed(place.ask("codex")) == [(p / "GUIDE.md", THIS, 5)]


def test_codex_markers_changed_or_empty_and_no_repository(place):
    _no_repository_above(place.root)
    p, w = place.project, place.write
    code = place.home / "code"
    w(code / "AGENTS.md", "code")
    w(p / "AGENTS.md", "proj")
    (code / ".hg").mkdir()
    assert place.listed(place.ask("codex")) == [(p / "AGENTS.md", THIS, 4)]
    w(place.codex / "config.toml", 'project_root_markers = [".hg"]\n')
    assert place.listed(place.ask("codex")) == [
        (code / "AGENTS.md", THIS, 4), (p / "AGENTS.md", THIS, 4)]
    (p / ".git").mkdir()
    w(place.codex / "config.toml", "project_root_markers = []\n")
    assert place.listed(place.ask("codex")) == [(p / "AGENTS.md", THIS, 4)]
    # A project's own file doesn't set the markers.
    (p / ".git").rmdir()
    w(place.codex / "config.toml", "")
    w(p / ".codex" / "config.toml", 'project_root_markers = [".hg"]\n')
    assert place.listed(place.ask("codex")) == [(p / "AGENTS.md", THIS, 4)]


def test_a_worktree_is_a_root_of_its_own(place):
    p = place.project
    main = place.root / "main"
    (main / ".git" / "worktrees" / "wt").mkdir(parents=True)
    place.write(p / ".git", f"gitdir: {main / '.git' / 'worktrees' / 'wt'}\n")
    place.write(place.home / "code" / "AGENTS.md", "above")
    place.write(p / "AGENTS.md", "tree")
    assert place.listed(place.ask("codex")) == [(p / "AGENTS.md", THIS, 4)]


def test_codexs_limit_cuts_inside_a_character_and_drops_later_files(place):
    p, w = place.project, place.write
    (p / ".git").mkdir()
    sub = p / "sub"
    w(place.codex / "AGENTS.md", "g" * 40)
    w(place.codex / "config.toml", "project_doc_max_bytes = 5\n")
    w(p / "AGENTS.md", "abcd\u00e9")
    w(sub / "AGENTS.md", "xyz")
    assert place.listed(place.ask("codex", cwd=sub)) == [
        (place.codex / "AGENTS.md", EVERY, 40), (p / "AGENTS.md", THIS, 5)]
    w(p / "AGENTS.md", "abcd")
    w(place.codex / "config.toml", "project_doc_max_bytes = 6\n")
    assert place.listed(place.ask("codex", cwd=sub))[1:] == [
        (p / "AGENTS.md", THIS, 4), (sub / "AGENTS.md", THIS, 2)]
    w(place.codex / "config.toml", "project_doc_max_bytes = 4\n")
    assert place.listed(place.ask("codex", cwd=sub))[1:] == [(p / "AGENTS.md", THIS, 4)]
    w(p / "AGENTS.md", "\n\n")
    assert place.listed(place.ask("codex", cwd=sub))[1:] == [(sub / "AGENTS.md", THIS, 3)]
    w(place.codex / "config.toml", "project_doc_max_bytes = 0\n")
    assert place.listed(place.ask("codex", cwd=sub)) == [
        (place.codex / "AGENTS.md", EVERY, 40)]
    w(place.codex / "config.toml", 'project_doc_max_bytes = "lots"\n')
    assert len(place.listed(place.ask("codex", cwd=sub))) == 2


@pytest.mark.parametrize("layer", ["admin", "user", "profile row", "profile flag",
                                   "project", "launch row", "launch flag"])
def test_each_layer_of_codexs_keys_and_the_later_wins(place, layer):
    p, w = place.project, place.write
    (p / ".git").mkdir()
    w(p / "EARLY.md", "early")
    w(p / "LATE.md", "late!")
    early = 'project_doc_fallback_filenames = ["EARLY.md"]\n'
    late = 'project_doc_fallback_filenames = ["LATE.md"]\n'
    w(place.codex_admin / "config.toml", early)
    settings = {}
    if layer == "admin":
        w(place.codex_admin / "config.toml", late)
    elif layer == "user":
        w(place.codex / "config.toml", late)
    elif layer.startswith("profile"):
        w(place.codex / "config.toml", early)
        w(place.codex / "work.config.toml", late)
        settings = ({"profile": "work"} if layer == "profile row"
                    else {"extra_flags": ["-p", "work"]})
    elif layer == "project":
        w(place.codex / "config.toml", early)
        w(p / ".codex" / "config.toml", late)
    elif layer == "launch row":
        w(p / ".codex" / "config.toml", early)
        settings = {"config": ['project_doc_fallback_filenames=["LATE.md"]']}
    else:
        w(p / ".codex" / "config.toml", early)
        settings = {"extra_flags": ["-c", 'project_doc_fallback_filenames=["LATE.md"]']}
    assert place.listed(place.ask("codex", settings=settings)) == [(p / "LATE.md", THIS, 5)]


@pytest.mark.parametrize("key", ["the folder as given", "its real path", "the repository's top",
                                 "a worktree's main checkout"])
def test_an_untrusted_project_gives_no_file_and_no_config(place, key):
    p, w = place.project, place.write
    w(place.codex / "AGENTS.md", "global")
    sub = p / "sub"
    w(sub / "AGENTS.md", "sub")
    w(sub / ".codex" / "config.toml", 'project_doc_fallback_filenames = ["X.md"]\n')
    cwd = sub
    if key == "a worktree's main checkout":
        main = place.root / "main"
        (main / ".git" / "worktrees" / "wt").mkdir(parents=True)
        w(p / ".git", f"gitdir: {main / '.git' / 'worktrees' / 'wt'}\n")
        named = main
    else:
        (p / ".git").mkdir()
        named = p if key == "the repository's top" else sub
    if key in ("the folder as given", "its real path"):
        cwd = place.root / "link"
        _link(cwd, sub)
        named = cwd if key == "the folder as given" else sub
    w(place.codex / "config.toml",
      f"[projects.'{named}']\ntrust_level = \"untrusted\"\n")
    assert place.listed(place.ask("codex", cwd=cwd)) == [(place.codex / "AGENTS.md", EVERY, 6)]
    trusted = place.listed(place.ask("codex", cwd=cwd, settings={"trust_cwd": True}))
    assert [chars for _, _, chars in trusted] == [6, 3]


# -- OpenCode -----------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["AGENTS.md", "CLAUDE.md", "CONTEXT.md"])
def test_opencode_reads_each_name_from_the_dir_up_to_the_repository(place, name):
    p = place.project
    (p / ".git").mkdir()
    sub = p / "sub"
    place.write(place.home / "code" / name, "above the repository")
    place.write(sub / name, "s")
    place.write(p / name, "pp")
    assert place.listed(place.ask("opencode", cwd=sub)) == [
        (sub / name, THIS, 1), (p / name, THIS, 2)]


def test_the_first_name_any_dir_holds_decides_for_all(place):
    p = place.project
    (p / ".git").mkdir()
    sub = p / "sub"
    place.write(sub / "CLAUDE.md", "c")
    place.write(sub / "CONTEXT.md", "x")
    place.write(p / "AGENTS.md", "aa")
    assert place.listed(place.ask("opencode", cwd=sub)) == [(p / "AGENTS.md", THIS, 2)]
    (p / "AGENTS.md").unlink()
    assert place.listed(place.ask("opencode", cwd=sub)) == [(sub / "CLAUDE.md", THIS, 1)]


def test_opencode_reads_the_homes_claude_md_only_without_its_own_agents_md(place):
    (place.project / ".git").mkdir()
    place.write(place.home / ".claude" / "CLAUDE.md", "hc")
    other = place.root / "claude-elsewhere"
    place.write(other / "CLAUDE.md", "never")
    found = place.ask("opencode", more_env={"CLAUDE_CONFIG_DIR": str(other)})
    assert place.listed(found) == [(place.home / ".claude" / "CLAUDE.md", EVERY, 2)]
    place.write(place.opencode / "AGENTS.md", "")
    assert place.listed(place.ask("opencode")) == []
    place.write(place.opencode / "AGENTS.md", "own")
    assert place.listed(place.ask("opencode")) == [(place.opencode / "AGENTS.md", EVERY, 3)]


def test_opencode_reads_no_repositorys_dirs_up_to_the_root(place):
    _no_repository_above(place.root)
    place.write(place.root / "AGENTS.md", "top")
    place.write(place.project / "AGENTS.md", "p")
    found = place.listed(place.ask("opencode"))
    assert found == [(place.project / "AGENTS.md", THIS, 1), (place.root / "AGENTS.md", THIS, 3)]


def _entry_file(place, name):
    return place.write(place.root / "entries" / name, name.split(".")[0])


@pytest.mark.parametrize(("where", "scope"), [
    ("xdg", EVERY), ("OPENCODE_CONFIG", EVERY), ("folder json", THIS),
    ("folder jsonc", THIS), (".opencode on the way", THIS), ("~/.opencode", EVERY),
    ("OPENCODE_CONFIG_DIR", EVERY), ("OPENCODE_CONFIG_CONTENT", THIS), ("admin", EVERY),
    ("launch", THIS)])
def test_each_config_place_of_opencodes_instructions(place, where, scope):
    p = place.project
    (p / ".git").mkdir()
    sub = p / "sub"
    sub.mkdir()
    target = _entry_file(place, "one.md")
    config = json.dumps({"instructions": [str(target)]})
    env, settings = {}, {}
    if where == "xdg":
        place.write(place.opencode / "opencode.json", config)
    elif where == "OPENCODE_CONFIG":
        env["OPENCODE_CONFIG"] = str(place.write(place.root / "cfg" / "x.json", config))
    elif where == "folder json":
        place.write(p / "opencode.json", config)
    elif where == "folder jsonc":
        place.write(sub / "opencode.jsonc", "// a comment\n" + config)
    elif where == ".opencode on the way":
        place.write(p / ".opencode" / "opencode.json", config)
    elif where == "~/.opencode":
        place.write(place.home / ".opencode" / "opencode.json", config)
    elif where == "OPENCODE_CONFIG_DIR":
        env["OPENCODE_CONFIG_DIR"] = str(place.root / "ocdir")
        place.write(place.root / "ocdir" / "opencode.jsonc", config)
    elif where == "OPENCODE_CONFIG_CONTENT":
        env["OPENCODE_CONFIG_CONTENT"] = config
    elif where == "admin":
        place.write(place.opencode_admin / "opencode.json", config)
    else:
        settings = {"instruction_files": [str(target)]}
    found = place.ask("opencode", cwd=sub, more_env=env, settings=settings)
    assert place.listed(found) == [(target, scope, 3)]


def test_the_last_global_config_with_the_key_wins_and_comments_are_read(place):
    a, b = _entry_file(place, "a.md"), _entry_file(place, "bb.md")
    place.write(place.opencode / "config.json", json.dumps({"instructions": [str(a)]}))
    place.write(place.opencode / "opencode.json", json.dumps({"theme": "x"}))
    place.write(place.opencode / "opencode.jsonc",
                '{\n  // the instructions\n  "instructions": [/* one */ "%s",],\n}\n'
                % str(b).replace("\\", "\\\\"))
    assert place.listed(place.ask("opencode")) == [(b, EVERY, 2)]


def test_each_kind_of_opencode_entry(place, monkeypatch):
    p, w = place.project, place.write
    (p / ".git").mkdir()
    sub = p / "sub"
    docs = place.root / "docs"
    w(docs / "a.md", "a")
    w(docs / "b.md", "bb")
    w(docs / ".hidden.md", "never")
    w(place.home / "notes.md", "notes")
    w(p / "guide.md", "guide")
    w(sub / "guide.md", "g")
    w(sub / "rel" / "x.md", "x")
    w(sub / "rel" / ".dot" / "y.md", "yy")
    w(sub / "rel" / "deeper" / "z.md", "zzz")

    def no_socket(*args, **kwargs):
        raise AssertionError("a socket was opened")

    monkeypatch.setattr(socket, "socket", no_socket)
    monkeypatch.setattr(socket, "create_connection", no_socket)
    entries = [str(docs / "*.md"), "~/notes.md", "guide.md", "rel/**/*.md",
               f"https://{MARK}.example/x.md", "{env:" + MARK + "}", "{file:./x}"]
    w(p / "opencode.json", json.dumps({"instructions": entries}))
    found = place.ask("opencode", cwd=sub)
    assert place.listed(found) == [
        (docs / "a.md", THIS, 1), (docs / "b.md", THIS, 2),
        (place.home / "notes.md", THIS, 5),
        (sub / "guide.md", THIS, 1), (p / "guide.md", THIS, 5),
        (sub / "rel" / ".dot" / "y.md", THIS, 2), (sub / "rel" / "deeper" / "z.md", THIS, 3),
        (sub / "rel" / "x.md", THIS, 1)]
    assert set(found.gaps) == {own_files.WEB_ADDRESS, own_files.FILLED_IN}
    assert found.at_least
    assert MARK not in json.dumps(found.as_dict()) and MARK not in repr(found)


@pytest.mark.parametrize("switch", [{"OPENCODE_DISABLE_CLAUDE_CODE": "1"},
                                    {"OPENCODE_DISABLE_CLAUDE_CODE_PROMPT": "yes"},
                                    {"read_claude_code": False}])
def test_opencodes_claude_code_switches(place, switch):
    p = place.project
    (p / ".git").mkdir()
    place.write(place.home / ".claude" / "CLAUDE.md", "hc")
    place.write(p / "CLAUDE.md", "c")
    place.write(p / "CONTEXT.md", "ctx")
    env = {k: v for k, v in switch.items() if isinstance(v, str)}
    settings = {k: v for k, v in switch.items() if not isinstance(v, str)}
    assert place.listed(place.ask("opencode", more_env=env, settings=settings)) == [
        (p / "CONTEXT.md", THIS, 3)]


def test_opencodes_project_config_switch(place):
    p = place.project
    (p / ".git").mkdir()
    place.write(p / "AGENTS.md", "p")
    place.write(p / "opencode.json", json.dumps({"instructions": ["never.md"]}))
    place.write(p / "never.md", "no")
    place.write(p / "rel.md", "in the project")
    place.write(place.opencode / "rel.md", "own")
    place.write(place.opencode / "opencode.json", json.dumps({"instructions": ["rel.md"]}))
    found = place.ask("opencode", more_env={"OPENCODE_DISABLE_PROJECT_CONFIG": "true"})
    assert place.listed(found) == [(place.opencode / "rel.md", THIS, 3)]


# -- every tool: what can't be read, bounds and odd input ------------------------------------

#: Each tool's first file of this folder, and a config file that decides what it reads.
FIRST = {"claude": "CLAUDE.md", "codex": "AGENTS.md", "opencode": "AGENTS.md"}


def _broken(place, harness):
    return {"claude": place.claude / "settings.json",
            "codex": place.codex / "config.toml",
            "opencode": place.project / "opencode.json"}[harness]


@pytest.mark.parametrize("harness", sorted(FIRST))
def test_a_broken_config_file_is_not_known_and_named(place, harness):
    place.write(place.project / FIRST[harness], "p")
    broken = place.write(_broken(place, harness), "{not = [valid")
    answer = place.ask(harness)
    assert not answer.is_known and answer.files == ()
    assert str(broken) in answer.reason
    broken.unlink()
    broken.mkdir()
    answer = place.ask(harness)
    assert not answer.is_known and str(broken) in answer.reason


@pytest.mark.parametrize("harness", sorted(FIRST))
def test_files_that_cannot_be_measured_say_so(place, harness, monkeypatch):
    p = place.project
    (p / ".git").mkdir()
    sub = p / "sub"
    sub.mkdir()
    path = p / FIRST[harness]
    place.write(path, "x" * 20)
    monkeypatch.setattr(own_files, "FILE_MAX_BYTES", 10)
    answer = place.ask(harness, cwd=sub)
    assert place.listed(answer) == [(path, THIS, None)]
    assert answer.files[-1].reason == own_files.TOO_LARGE and answer.at_least
    monkeypatch.setattr(own_files, "FILE_MAX_BYTES", 4 << 20)
    place.write(path, b"bin\0ary")
    assert answer_reason(place.ask(harness, cwd=sub)) == own_files.NOT_TEXT
    path.unlink()
    path.mkdir()
    assert place.listed(place.ask(harness, cwd=sub)) == []
    path.rmdir()
    _link(path, p / "nothing-there")
    assert place.listed(place.ask(harness, cwd=sub)) == []
    path.unlink()
    if hasattr(os, "mkfifo"):
        os.mkfifo(path)
        began = time.monotonic()
        answer = place.ask(harness, cwd=sub)
        assert time.monotonic() - began < 10
        assert answer_reason(answer) == own_files.NOT_REGULAR
        path.unlink()
    if sys.platform != "win32" and os.geteuid() != 0:
        place.write(path, "secret")
        path.chmod(0)
        try:
            assert answer_reason(place.ask(harness, cwd=sub)) == own_files.UNREADABLE
        finally:
            path.chmod(stat.S_IRUSR | stat.S_IWUSR)


def answer_reason(answer):
    (one,) = [one for one in answer.files if one.chars is None]
    return one.reason


def test_a_codex_file_of_no_size_leaves_its_limit_unknown(place, monkeypatch):
    p = place.project
    (p / ".git").mkdir()
    place.write(p / "AGENTS.md", "x" * 20)
    place.write(p / "sub" / "AGENTS.md", "later")
    monkeypatch.setattr(own_files, "FILE_MAX_BYTES", 10)
    answer = place.ask("codex", cwd=p / "sub")
    assert place.listed(answer) == [(p / "AGENTS.md", THIS, None)]
    assert own_files.CODEX_UNSIZED in answer.gaps


@pytest.mark.parametrize("harness", ["claude", "opencode"])
def test_a_dir_with_too_many_entries_stops_the_search_with_a_gap(
        place, harness, monkeypatch):
    p = place.project
    (p / ".git").mkdir()
    many = p / ".claude" / "rules" if harness == "claude" else p / "many"
    for at in range(30):
        place.write(many / f"r{at:02d}.md", "r")
    if harness == "opencode":
        place.write(p / "opencode.json", json.dumps({"instructions": ["many/*.md"]}))
    monkeypatch.setattr(own_files, "MAX_ENTRIES", 10)
    answer = place.ask(harness)
    assert own_files.TOO_MANY_ENTRIES in answer.gaps and answer.at_least
    assert len(answer.files) < 30


@pytest.mark.parametrize("harness", sorted(FIRST))
def test_a_deadline_already_past_answers_at_once_with_a_gap(place, harness):
    place.write(place.project / FIRST[harness], "p")
    began = time.monotonic()
    answer = place.ask(harness, deadline_s=-1.0)
    assert time.monotonic() - began < 2
    assert answer.is_known and own_files.LATE in answer.gaps and answer.at_least


def test_the_other_bounds_stop_the_search(place, monkeypatch):
    for at in range(5):
        place.write(place.project / ".claude" / "rules" / f"r{at}.md", "rule")
    monkeypatch.setattr(own_files, "MAX_FILES", 2)
    answer = place.ask("claude")
    assert len(answer.files) == 2 and own_files.TOO_MANY_FILES in answer.gaps
    monkeypatch.setattr(own_files, "MAX_FILES", 1000)
    monkeypatch.setattr(own_files, "ALL_MAX_BYTES", 10)
    answer = place.ask("claude")
    assert len(answer.files) == 2 and own_files.TOO_MUCH in answer.gaps


@pytest.mark.parametrize("harness", [*sorted(FIRST), "pi"])
def test_odd_input_never_raises(place, harness, monkeypatch):
    from moxi import paths

    monkeypatch.setattr(paths, "_account_home", lambda: None)
    nowhere = place.project / "not" / "yet"
    (place.project / ".git").mkdir()
    place.write(place.project / FIRST.get(harness, "AGENTS.md"), "p")
    odd = {"extra_flags": "--bare", "settings": 7, "add_dir": "x", "profile": ["p"],
           "config": [1, None], "trust_cwd": "yes", "instruction_files": "x.md",
           "read_claude_code": "no", "model": None}
    for answer in (place.ask(harness, cwd=nowhere), place.ask(harness, env={}),
                   place.ask(harness, settings=odd),
                   place.ask(harness, settings={"extra_flags": [None, 3, "--add-dir"]})):
        assert isinstance(answer, own_files.OwnFiles)
        json.dumps(answer.as_dict())
    if harness in FIRST:
        found = place.ask(harness, cwd=nowhere)
        assert found.is_known and place.project / FIRST[harness] in [
            path for path, _, _ in place.listed(found)]
    else:
        assert place.ask(harness).reason == "not known for pi"


# -- no text, no change ------------------------------------------------------------------


def _snapshot(*roots):
    seen = {}
    for root in roots:
        for path in sorted(Path(root).rglob("*")):
            st = path.lstat()
            seen[str(path)] = (path.is_dir(), st.st_size, st.st_mtime_ns,
                               stat.S_IMODE(st.st_mode))
    return seen


@pytest.mark.parametrize("harness", sorted(FIRST))
def test_no_text_setting_address_or_env_value_shows_and_nothing_changes(
        place, harness, caplog):
    p, w = place.project, place.write
    (p / ".git").mkdir()
    for path in (place.claude / "CLAUDE.md", p / "CLAUDE.md", p / "AGENTS.md",
                 place.codex / "AGENTS.md", place.opencode / "AGENTS.md",
                 p / ".claude" / "rules" / "r.md", p / "CLAUDE.local.md"):
        w(path, f"{MARK} text @marked.md\n")
    w(p / "marked.md", MARK)
    w(place.claude / "settings.json", json.dumps({"env": {"OTHER": MARK},
                                                  "claudeMdExcludes": [f"**/{MARK}x"]}))
    w(place.codex / "config.toml", f'model = "{MARK}"\n')
    w(p / "opencode.json", json.dumps({"instructions": [f"https://{MARK}.example/a",
                                                        "{env:" + MARK + "}"]}))
    settings = {"settings": json.dumps({"env": {"X": MARK}}), "model": MARK,
                "config": [f"model={MARK}"], "extra_flags": [f"--{MARK}"]}
    before = _snapshot(place.root)
    caplog.set_level(logging.DEBUG)
    answer = place.ask(harness, settings=settings, more_env={"SECRET": MARK})
    assert caplog.records == []
    assert _snapshot(place.root) == before
    assert answer.is_known and answer.files
    shown = [json.dumps(answer.as_dict()), repr(answer), *map(repr, answer.files)]
    assert all(MARK not in text for text in shown)
    broken = place.ask(harness, more_env={"OPENCODE_CONFIG_CONTENT": "{" + MARK})
    assert MARK not in json.dumps(broken.as_dict())


# -- the pure path functions, on every system --------------------------------------------


@pytest.mark.parametrize(("path", "windows", "network"), [
    ("\\\\server\\share\\x", True, True),
    ("//server/share/x", True, True),
    ("\\\\?\\UNC\\server\\share", True, True),
    ("\\\\wsl$\\Ubuntu\\home", True, False),
    ("\\\\wsl.localhost\\Ubuntu", True, False),
    ("\\\\?\\C:\\x", True, False),
    ("C:\\Users\\you\\x", True, False),
    ("//server/share/x", False, True),
    ("/net/host/x", False, True),
    ("/Network/Servers/x", False, True),
    ("/network/x", False, False),
    ("/home/you/x", False, False),
    ("///x", False, False),
])
def test_network_paths(path, windows, network):
    assert own_files._is_network(path, windows=windows) is network


def test_windows_import_paths_dirs_and_names_by_ntpath():
    base = "C:\\Users\\you\\proj"
    home = "C:\\Users\\you"
    assert own_files._import_target("docs/a.md", base, home, windows=True) == \
        ntpath.join(base, "docs", "a.md")
    assert own_files._import_target("~/x.md", base, home, windows=True) == \
        ntpath.join(home, "x.md")
    assert own_files._import_target("C:/abs/x.md", base, home, windows=True) == \
        "C:\\abs\\x.md"
    assert own_files._import_target("//server/share/x.md", base, home, windows=True) == \
        r"\\server\share\x.md"
    assert own_files._import_target("//?/C:/abs/x.md", base, home, windows=True) == \
        r"\\?\C:\abs\x.md"
    assert own_files._import_target("docs\\a.md", base, home, windows=True) is None
    assert own_files._import_target("my\\ file.md", base, home, windows=True) == \
        ntpath.join(base, "my file.md")
    assert own_files._import_target('"q.md"', base, home, windows=True) is None
    assert own_files._import_target("docs\\a.md", "/p", "/h", windows=False) == \
        "/p/docs\\a.md"
    assert own_files._dirs_down("C:\\a\\b", windows=True) == ["C:\\a", "C:\\a\\b"]
    assert own_files._dirs_down("/a/b", windows=False) == ["/a", "/a/b"]
    assert own_files._dirs_up("C:\\a\\b", windows=True) == ["C:\\a\\b", "C:\\a", "C:\\"]
    assert own_files._dirs_up("C:\\a\\b", windows=True, stop_at="c:\\A") == \
        ["C:\\a\\b", "C:\\a"]
    assert own_files._slashed("C:\\a\\b.md", windows=True) == "C:/a/b.md"
    for bad in ("", ".", "..", "a/b", "n\0ul"):
        assert own_files._codex_bad_name(bad, windows=False)
    for bad in ("a\\b", "c:x"):
        assert own_files._codex_bad_name(bad, windows=True)
        assert not own_files._codex_bad_name(bad, windows=False)
    assert own_files._within("C:\\A\\b", "c:\\a", windows=True)
    assert not own_files._within("/A/b", "/a", windows=False)


@pytest.mark.parametrize("raw", [
    "a:", "a:b", "~/a:b", "user:role", "https://example.test", "<name>",
    "foo*bar", "foo?bar", "foo|bar", 'foo"bar', "x/../bad:name", "a:/bad:name",
])
def test_windows_import_rejects_invalid_path_text(raw):
    assert own_files._import_target(raw, r"C:\p", r"C:\h", windows=True) is None


@pytest.mark.parametrize(("windows", "winerror", "expected"), [
    (True, 123, "absent"),
    (True, 161, "absent"),
    (True, None, "absent"),
    (True, 87, "odd"),
    (False, None, "odd"),
])
def test_invalid_name_stat_errors_are_absent_only_on_windows(
        place, monkeypatch, windows, winerror, expected):
    request = startcost.PreviewRequest("codex", str(place.project), env=place.env)
    search = own_files._Search(request, float("inf"), startcost._SettingsReads())
    search.windows = windows
    path = str(place.project / "invalid-name.md")
    real_stat = os.stat

    def invalid_name(path_arg, *args, **kwargs):
        if path_arg == path:
            exc = OSError(errno.EINVAL, "invalid path")
            exc.winerror = winerror
            raise exc
        return real_stat(path_arg, *args, **kwargs)

    monkeypatch.setattr(os, "stat", invalid_name)
    assert search.read(path).state == expected


@pytest.mark.skipif(sys.platform != "win32", reason="uses Windows filesystem paths")
def test_windows_import_prose_leaves_no_gap(place):
    text = "See @user:role @https://example.test @a:b @foo*bar @foo?bar @<name> @foo|bar\n"
    instruction = place.write(place.project / "CLAUDE.md", text + "@real.md\n")
    imported = place.write(place.project / "real.md", "found")
    answer = place.ask("claude")
    assert place.listed(answer) == [
        (instruction, THIS, len(text + "@real.md\n")),
        (imported, THIS, 5),
    ]
    assert not answer.at_least


def test_opencode_windows_glob_skips_drive_relative_segments(place, monkeypatch):
    request = startcost.PreviewRequest("opencode", str(place.project), env=place.env)
    search = own_files._Search(request, float("inf"), startcost._SettingsReads())
    search.windows = True
    checked = []

    def kind(path):
        checked.append(path)
        return "file"

    monkeypatch.setattr(search, "kind", kind)
    for pattern in ("a:b", "nested/a:b"):
        assert own_files._glob_files(search, search.cwd, pattern, dots=True) == []
    assert checked == []


@pytest.mark.parametrize(("pattern", "path", "fold", "match"), [
    ("**/CLAUDE.md", "/home/you/p/CLAUDE.md", False, True),
    ("/home/*/p/CLAUDE.md", "/home/you/p/CLAUDE.md", False, True),
    ("/home/*/CLAUDE.md", "/home/you/p/CLAUDE.md", False, False),
    ("**/p/**", "/home/you/p/a/b.md", False, True),
    ("**/?.md", "/x/a.md", False, True),
    ("**/[ab].md", "/x/b.md", False, True),
    ("**/[!ab].md", "/x/b.md", False, False),
    ("**/{a,b}.md", "/x/b.md", False, True),
    ("**/{a,{b,c}}.md", "/x/c.md", False, True),
    ("C:/Users/**/claude.md", "c:/users/you/CLAUDE.md", True, True),
    ("C:/Users/**/claude.md", "c:/users/you/CLAUDE.md", False, False),
    ("**/[unclosed", "/x/[unclosed", False, False),
    ("**/{a,b", "/x/a", False, False),
    ("*" * 40 + "x", "/" + "a" * 60, False, False),
    ("**/" * 30 + "y", "/a" * 40, False, False),
])
def test_one_pattern_matcher_part_by_part(pattern, path, fold, match):
    began = time.monotonic()
    assert own_files._glob_match(pattern, path, fold=fold) is match
    assert time.monotonic() - began < 1


def test_braces_beyond_the_bound_match_nothing():
    pattern = "/{a,b}" * 7 + "/x"
    assert not own_files._glob_match(pattern, "/a/a/a/a/a/a/a/x", fold=False)


def test_a_real_dir_in_another_spelling_on_a_disk_that_ignores_case(place):
    probe = place.write(place.root / "Probe.txt", "x")
    if not (place.root / "PROBE.TXT").exists():
        pytest.skip("this disk tells case apart")
    del probe
    p = place.project
    place.write(p / "CLAUDE.md", "p")
    other = Path(str(p).replace("proj", "PROJ"))
    answer = place.ask("claude", cwd=other)
    assert [chars for _, _, chars in place.listed(answer)] == [1]
    place.write(place.claude / "CLAUDE.md", "u @../CLAUDE.md @../claude.md")
    place.write(place.home / "claude.md", "x")
    answer = place.ask("claude")
    # The person's file, the one it imports in two spellings, once, and the project's.
    assert [(path.parent, chars) for path, _, chars in place.listed(answer)] == [
        (place.claude, 29), (place.home, 1), (p, 1)]


@pytest.mark.parametrize("simulate", [True, False], ids=["simulated", "native"])
@pytest.mark.parametrize("project_only", [True, False], ids=["project-only", "all-sources"])
def test_claude_home_in_another_spelling_keeps_user_and_project_sources_separate(
        place, monkeypatch, simulate, project_only):
    other = place.home.with_name(place.home.name.upper())
    if not other.exists():
        if not simulate:
            pytest.skip("this disk tells case apart")
        _link(other, place.home)
        real_readlink = os.readlink

        def readlink(path, *args, **kwargs):
            if path == str(other):
                raise OSError(errno.EINVAL, "case alias")
            return real_readlink(path, *args, **kwargs)

        monkeypatch.setattr(os, "readlink", readlink)
    if simulate:
        # Keep the two spellings distinct as normcase does on POSIX.
        monkeypatch.setattr(os.path, "normcase", lambda path: os.fspath(path))

    env = {"HOME": str(other), "USERPROFILE": str(other)}
    guide = place.write(place.claude / "CLAUDE.md", "user guide")
    rule = place.write(place.claude / "rules" / "one.md", "user rule")
    agents = place.write(place.project / "AGENTS.md", "project")
    settings = {"extra_flags": ["--setting-sources", "project"]} if project_only else {}
    expected = [] if project_only else [(guide.name, EVERY), (rule.name, EVERY)]
    answer = place.ask("claude", more_env=env, settings=settings)
    assert [(path.name, scope) for path, scope, _ in place.listed(answer)] == [
        *expected, (agents.name, THIS),
    ]
