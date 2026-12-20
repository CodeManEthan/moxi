"""Tool limits: the two rows checked at resolve, composition on Claude Code and Pi from
turns' map, the stamp, both forms on Codex refused until its column is built, and the
report command in every reporting child's list."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from moxi_launcher import catalog, children, presets, tool_limit
from moxi_launcher.compose import Context, claude, pi
from moxi_launcher.presets import Request

turns = pytest.importorskip("moxi_turns")

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"


@pytest.fixture(autouse=True)
def real_turns(monkeypatch):
    """turns' real map, whatever this machine has installed."""
    monkeypatch.setattr(tool_limit, "_turns", lambda: turns)


def every(_name: str) -> bool:
    return True


def write(text: str) -> Path:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    return file


def resolve(text: str = "", **request):
    write(text)
    request.setdefault("cwd", "/work")
    return presets.resolve(Request(**request), presets=presets.read(), available=every)


def refused(text: str = "", **request) -> catalog.Refused:
    with pytest.raises(catalog.Refused) as caught:
        resolve(text, **request)
    return caught.value


def compose(**values):
    ctx = Context(request_id="r1", session_id=SID, actor="ann", runs_dir="/state/runs",
                  moxi="moxi", modules=frozenset({"turns"}))
    return claude.compose({"harness": "claude", "cwd": "/work", **values}, ctx)


def compose_pi(**values):
    ctx = Context(request_id="r1", session_id=SID, actor="ann", runs_dir="/state/runs",
                  moxi="moxi", modules=frozenset({"turns"}))
    return pi.compose({"harness": "pi", "cwd": "/work", **values}, ctx)


# -- at resolve ----------------------------------------------------------------------------

def test_a_read_only_launch_resolves():
    got = resolve('[seat.s]\nharness = "claude"\ntool_limit = "read-only"\n', seat="s")
    assert got.values["tool_limit"] == "read-only"


def test_a_list_without_listed_is_refused():
    got = refused('[seat.s]\nharness = "claude"\ntool_limit_list = ["read"]\n', seat="s")
    assert got.row == "tool_limit_list" and "only with tool_limit = listed" in got.problem


def test_listed_with_no_list_is_refused():
    got = refused('[seat.s]\nharness = "claude"\ntool_limit = "listed"\n', seat="s")
    assert "needs a tool_limit_list" in got.problem


@pytest.mark.parametrize("entry", ["write", "command:", "command:  ", "Bash(git:*)"])
def test_an_entry_outside_the_form_is_refused(entry):
    got = refused(f'[seat.s]\nharness = "claude"\ntool_limit = "listed"\n'
                  f'tool_limit_list = ["read", {json.dumps(entry)}]\n', seat="s")
    assert got.code == "tool-list-entry" and got.row == "tool_limit_list"


@pytest.mark.parametrize("limit", ['"read-only"', '"listed"\ntool_limit_list = ["read"]'])
def test_both_forms_on_codex_are_refused_not_yet(limit):
    got = refused(f'[seat.s]\nharness = "codex"\ntool_limit = {limit}\n', seat="s")
    assert got.code == "not-yet" and "codex" in got.problem


def test_an_entry_the_map_cant_express_is_refused_unmapped(monkeypatch):
    shell_less = turns.tool_map("claude")
    from dataclasses import replace

    monkeypatch.setattr(turns, "tool_map",
                        lambda harness, env=None: replace(shell_less, shell=None))
    got = refused('[seat.s]\nharness = "claude"\ntool_limit = "listed"\n'
                  'tool_limit_list = ["command:git log"]\n', seat="s")
    assert got.code == "tool-list-unmapped" and "command:git log" in got.problem


@pytest.mark.parametrize("flags", [["--permission-mode", "acceptEdits"],
                                   ["--allowed-tools", "Read"]])
def test_a_typed_composed_row_beside_a_limit_is_refused(flags):
    parsed = catalog.parse(["--tool-limit", "read-only", *flags], "claude",
                           available=every)
    got = refused('[seat.s]\nharness = "claude"\n', seat="s", typed=dict(parsed.values),
                  off_posture=True)
    assert "is what tool_limit composes" in got.problem


def test_pis_typed_tool_set_beside_a_limit_is_refused():
    parsed = catalog.parse(["--tool-limit", "read-only", "--tools", "read"], "pi",
                           available=every)
    got = refused('[seat.s]\nharness = "pi"\n', seat="s", typed=dict(parsed.values),
                  off_posture=True)
    assert got.row == "tools" and "is what tool_limit composes" in got.problem


def test_a_limit_without_turns_is_refused_needs_module():
    write('[seat.s]\nharness = "claude"\ntool_limit = "read-only"\n')
    with pytest.raises(catalog.Refused) as caught:
        presets.resolve(Request(seat="s", cwd="/work"), presets=presets.read(),
                        available=lambda name: name != "turns")
    assert caught.value.code in ("needs-module", "bad-preset")
    assert "turns" in str(caught.value)


# -- at compose ----------------------------------------------------------------------------

def test_read_only_composes_dont_ask_and_the_tools_it_admits():
    got = compose(tool_limit="read-only", permission_mode="bypassPermissions")
    argv = list(got.argv)
    assert argv[argv.index("--permission-mode") + 1] == "dontAsk"
    allowed = [argv[i + 1] for i, t in enumerate(argv) if t == "--allowedTools"]
    assert allowed == ["TodoWrite", "Read", "Bash", "Grep", "Glob"]
    assert "--tools" not in argv and "--disallowedTools" not in argv


def test_pis_read_only_limit_composes_only_its_read_and_search_tools():
    got = compose_pi(tool_limit="read-only")
    argv = list(got.argv)
    assert argv[argv.index("--tools") + 1] == "tool_search,read,grep,find,ls"
    assert json.loads(got.env[turns.TOOLS_ENV]) == {
        "list": ["read", "search"], "dir": "/work"}


def test_pis_listed_limit_adds_only_the_tools_each_entry_names():
    got = compose_pi(tool_limit="listed", tool_limit_list=[
        "edit", "codemode", "command:moxi turns report"])
    argv = list(got.argv)
    assert argv[argv.index("--tools") + 1] == "tool_search,write,edit,codemode,bash"


def test_the_stamp_carries_the_list_and_the_start_dir():
    got = compose(tool_limit="listed", tool_limit_list=["read", "command:moxi memory search"])
    stamp = json.loads(got.env[turns.TOOLS_ENV])
    assert stamp == {"list": ["read", "command:moxi memory search"], "dir": "/work"}
    assert turns.tool_list.read_stamp(got.env[turns.TOOLS_ENV]) is not None


def test_the_launch_records_the_rows_as_asked():
    got = compose(tool_limit="read-only", permission_mode="bypassPermissions")
    assert got.values["permission_mode"] == "bypassPermissions"
    assert got.values["tool_limit"] == "read-only"


def test_no_limit_composes_nothing_and_stamps_nothing():
    got = compose()
    assert turns.TOOLS_ENV not in got.env and "dontAsk" not in got.argv


def test_a_limited_compose_without_turns_refuses(monkeypatch):
    monkeypatch.setattr(tool_limit, "_turns", lambda: None)
    with pytest.raises(tool_limit.ToolListRefused) as caught:
        compose(tool_limit="read-only")
    assert caught.value.code == "tool-list-unmapped"


def test_a_limited_codex_compose_refuses():
    with pytest.raises(tool_limit.ToolListRefused) as caught:
        tool_limit.composed("codex", {"tool_limit": "read-only"})
    assert caught.value.code == "not-yet"


# -- a reporting child ---------------------------------------------------------------------

def test_with_report_adds_the_report_command_to_every_list():
    assert tool_limit.with_report({"tool_limit": "read-only"}) == {
        "tool_limit": "listed",
        "tool_limit_list": ["read", "search", tool_limit.REPORT_COMMAND]}
    listed = {"tool_limit": "listed", "tool_limit_list": ["read", tool_limit.REPORT_COMMAND]}
    assert tool_limit.with_report(listed)["tool_limit_list"] == ["read",
                                                                  tool_limit.REPORT_COMMAND]
    assert tool_limit.with_report({}) == {}


RUNS = {"target": ["slot"], "trigger": "prompt-submit", "hold": "until-report",
        "delivery": "with-prompt", "lifetime": "until-report", "report": {"to": "parent"}}


def child(values, harness="claude"):
    caller = (values.get("report") or {}).get("to") == "caller"
    return children.check_child("probe", values, harness, available=every, conditions=every,
                                parent=True, caller=caller)


def test_a_reporting_child_s_empty_list_holds_its_report_command():
    got = child({**RUNS, "tool_limit": "listed"})
    assert children.tool_rows(got.settings)["tool_limit_list"] == [tool_limit.REPORT_COMMAND]


def test_a_reporting_child_s_tool_rows_hold_the_report_command():
    got = child({**RUNS, "tool_limit": "listed",
                 "tool_limit_list": ["read", "command:moxi memory search"]})
    assert children.tool_rows(got.settings) == {
        "tool_limit": "listed",
        "tool_limit_list": ["read", "command:moxi memory search", tool_limit.REPORT_COMMAND]}


def test_a_child_with_no_report_runs_its_list_as_written():
    got = child({"target": ["slot"], "lifetime": "until-report", "tool_limit": "read-only"})
    assert children.tool_rows(got.settings) == {"tool_limit": "read-only"}


LIMITED_PARENT = {"harness": "claude", "model": "opus", "tool_limit": "listed",
                  "tool_limit_list": ["read", "command:git status"]}


@pytest.mark.parametrize("to", ["parent", "caller"])
def test_a_reporting_fork_child_of_a_limited_parent_adds_the_report_command(to):
    got = child({**RUNS, "report": {"to": to}})
    assert children.tool_rows(got.settings, LIMITED_PARENT) == {
        "tool_limit": "listed",
        "tool_limit_list": ["read", "command:git status", tool_limit.REPORT_COMMAND]}


def test_a_reporting_fork_child_of_a_read_only_parent_lists_its_forms_and_the_report():
    got = child(RUNS)
    assert children.tool_rows(got.settings, {"tool_limit": "read-only"}) == {
        "tool_limit": "listed",
        "tool_limit_list": ["read", "search", tool_limit.REPORT_COMMAND]}


@pytest.mark.parametrize("parent", [{}, {"harness": "claude", "model": "opus"},
                                    {"tool_limit": "none"}])
def test_a_reporting_fork_child_of_an_unlimited_parent_stays_unlimited(parent):
    got = child(RUNS)
    assert not tool_limit.is_limited(children.tool_rows(got.settings, parent))


def test_a_fork_child_with_no_report_copies_its_parent_s_list_unchanged():
    got = child({"target": ["slot"], "lifetime": "until-report"})
    assert children.tool_rows(got.settings, LIMITED_PARENT) == {
        "tool_limit": "listed", "tool_limit_list": ["read", "command:git status"]}


def test_a_fork_child_s_own_limit_is_used_over_its_parent_s():
    got = child({**RUNS, "tool_limit": "listed", "tool_limit_list": ["search"]})
    assert children.tool_rows(got.settings, LIMITED_PARENT)["tool_limit_list"] == [
        "search", tool_limit.REPORT_COMMAND]


def test_a_fresh_child_takes_no_limit_from_its_parent():
    got = child({**RUNS, "start": "fresh"})
    assert children.tool_rows(got.settings, LIMITED_PARENT) == {}


def test_a_reporting_fork_child_s_stamp_admits_the_report_command():
    got = child({**RUNS, "report": {"to": "caller"}})
    values = {**catalog.forked("claude", LIMITED_PARENT),
              **children.tool_rows(got.settings, LIMITED_PARENT)}
    stamped = compose(**values)
    assert json.loads(stamped.env[turns.TOOLS_ENV])["list"] == [
        "read", "command:git status", tool_limit.REPORT_COMMAND]

    def judged(command):
        return turns.tool_list.judge(turns.ToolCall(
            harness="claude", session_id="s1", agent_id=None,
            tool="Bash", input={"command": command}, cwd="/work", env=dict(stamped.env)))

    assert not isinstance(judged('moxi turns report "Found: it"'), turns.Deny)
    assert isinstance(judged("git push"), turns.Deny)


def test_a_fork_child_may_set_the_tool_limit_rows():
    got = child({**RUNS, "tool_limit": "read-only"})
    assert got.settings["rows"] == {"tool_limit": "read-only"}


@pytest.mark.parametrize("values, code", [
    ({"tool_limit": "listed", "tool_limit_list": ["write"]}, "tool-list-entry"),
    ({"tool_limit": "listed"}, "bad-value"),
    ({"tool_limit_list": ["read"]}, "bad-value"),
])
def test_a_child_s_bad_tool_list_is_refused(values, code):
    with pytest.raises(children.ChildRefused) as caught:
        child({"target": ["slot"], "lifetime": "until-report", **values})
    assert caught.value.code == code and caught.value.row == "child.probe"


def test_a_limited_child_on_codex_is_refused_child_needs():
    with pytest.raises(children.ChildRefused) as caught:
        child({**RUNS, "tool_limit": "read-only"}, harness="codex")
    assert caught.value.code == "child-needs"


def test_a_limited_child_needs_turns():
    with pytest.raises(children.ChildRefused) as caught:
        children.check_child("probe", {"target": ["slot"], "lifetime": "until-report",
                                       "tool_limit": "read-only"}, "claude",
                             available=lambda m: m != "turns", conditions=every)
    assert caught.value.code == "child-needs" and "needs turns" in caught.value.problem
