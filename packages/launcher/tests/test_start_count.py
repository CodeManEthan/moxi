"""Asking for a launch's start count (`api.start_count`) and what `moxi launcher preview`
prints of it: the request turns is given, the block and the JSON keys from made counts,
the same figures in both, a count that changes nothing, and a preview the count never
stops."""

from __future__ import annotations

import json
import logging
import os
import subprocess
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules
from moxi_dev.testing import toml_string

from launcher_fake_harness import Harness
from moxi_launcher import (api, cli, compose, first, handoffs, job, pagehandlers, presets,
                           start_count, start_preview, store)

turns = first.turns_api(quiet=True)
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"


@pytest.fixture
def rig(tmp_path, monkeypatch):
    Harness.on_path(tmp_path, monkeypatch)
    monkeypatch.setattr(api, "_identity_taken", lambda name, scope, replacing=None: None)
    monkeypatch.setattr(compose, "moxi_command", lambda: "moxi-comms-fake")
    monkeypatch.setattr(presets, "acp_host", lambda: "/bin/acp-host")
    monkeypatch.setattr(presets, "acp_command", lambda harness, env=None: ("agent-acp",))
    work = tmp_path / "work"
    work.mkdir()
    return SimpleNamespace(work=work, tmp=tmp_path)


def launch_request(rig, harness="claude", **typed):
    return api.LaunchRequest(typed={"harness": harness, "brief": "Go.", **typed},
                             cwd=str(rig.work), request_id="r1",
                             session_id=SID if harness == "claude" else None, actor="ann",
                             off_posture=True)


@pytest.fixture
def asked_with(monkeypatch):
    """turns' `start_parts` stood in for: each request it is asked is kept."""
    seen = []

    def start_parts(request, **_kw):
        seen.append(request)
        return SimpleNamespace(cwd=request.cwd, harness=request.harness)
    monkeypatch.setattr(turns, "start_parts", start_parts)
    return seen


# -- the request -----------------------------------------------------------------------


def test_the_request_carries_the_launchs_name_cwd_env_and_values(
        rig, real_start_count, asked_with):
    request = launch_request(rig, identity="lead", scope="acme", instructions="Lead.")
    composition = api.preview(request)
    asked = api.start_count(request, composition)
    assert asked.problem is None
    [got] = asked_with
    assert (got.harness, got.name, got.cwd) == ("claude", "lead", str(rig.work))
    assert dict(got.env) == api.child_env(request, composition)
    expected = {k: v for k, v in composition.values.items() if k != "mode"}
    assert {k: v for k, v in got.settings.items() if k != start_preview.SETTING} == expected
    assert got.settings["scope"] == "acme" and "mode" not in got.settings
    assert got.settings[start_preview.SETTING] is composition.launch_start


def test_a_launch_without_a_comms_name_asks_with_none(rig, real_start_count, asked_with):
    request = launch_request(rig)
    api.start_count(request, api.preview(request))
    assert asked_with[0].name is None


def test_an_acp_launch_gives_its_mode_as_the_host_is_told(rig, real_start_count, asked_with):
    request = launch_request(rig, "codex", target="acp")
    composition = api.preview(request)
    words = list(composition.argv)
    assert words[words.index("--mode") + 1] == "agent"
    api.start_count(request, composition)
    assert asked_with[-1].settings["mode"] == "agent"
    # Without one in the command the setting is left out.
    at = words.index("--mode")
    bare = replace(composition, argv=tuple(words[:at] + words[at + 2:]))
    api.start_count(request, bare)
    assert "mode" not in asked_with[-1].settings


def test_a_codex_launch_gives_no_mode(rig, real_start_count, asked_with, monkeypatch):
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    monkeypatch.setattr(presets, "codex_host", lambda: "/bin/codex-host")
    request = launch_request(rig, "codex")
    composition = api.preview(request)
    assert composition.values["mode"] == "host"
    api.start_count(request, composition)
    assert "mode" not in asked_with[-1].settings


def test_lead_fleet_false_stays_false_with_the_leads_variable_in_the_callers_env(
        rig, real_start_count, asked_with, monkeypatch):
    monkeypatch.setenv("MOXI_FLEET_LEAD", "1")
    request = launch_request(rig)
    composition = api.preview(request)
    api.start_count(request, composition)
    assert asked_with[-1].settings["lead_fleet"] is False


# -- the problems ----------------------------------------------------------------------


def turns_as(monkeypatch, state):
    real = modules.load

    def load(name, *, interface=None):
        if name != "turns":
            return real(name, interface=interface)
        if state == "absent":
            return SimpleNamespace(ok=False, state=modules.ABSENT, api=None, reason="")
        if interface is not None and interface > 17:
            return SimpleNamespace(ok=False, state=modules.BROKEN, api=None, reason="old")
        return real(name, interface=interface)
    monkeypatch.setattr(modules, "load", load)


@pytest.mark.parametrize("state, problem", [("absent", start_count.NO_TURNS),
                                            ("old", start_count.OLD_TURNS)])
def test_without_turns_or_with_interface_17_the_preview_says_so_in_one_line(
        rig, real_start_count, monkeypatch, capsys, state, problem):
    write_seat(rig)
    turns_as(monkeypatch, state)
    assert cli.main(["preview", "--seat", "lead"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert [line for line in out if line.startswith("at its start")] == [
        f"at its start: not counted; {problem}"]
    assert cli.main(["preview", "--seat", "lead", "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert (shown["start_cost"], shown["start_cost_problem"]) == (None, problem)


def test_a_count_that_raises_is_named_by_its_type_and_stops_nothing(
        rig, real_start_count, monkeypatch, capsys):
    write_seat(rig)

    def start_parts(request, **_kw):
        raise RuntimeError("a message the preview never prints")
    monkeypatch.setattr(turns, "start_parts", start_parts)
    assert cli.main(["preview", "--seat", "lead"]) == 0
    out = capsys.readouterr().out
    assert "at its start: not counted; the count failed (RuntimeError)" in out
    assert "never prints" not in out
    assert cli.main(["preview", "--seat", "lead", "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["start_cost_problem"] == "the count failed (RuntimeError)"

    def start_cost(parts, **_kw):
        raise KeyError("nothing")
    monkeypatch.setattr(turns, "start_parts", lambda request, **_kw: object())
    monkeypatch.setattr(turns, "start_cost", start_cost)
    assert cli.main(["preview", "--seat", "lead"]) == 0
    assert "the count failed (KeyError)" in capsys.readouterr().out


def write_seat(rig, more: str = "") -> None:
    path = presets.path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'[seat.lead]\nharness = "claude"\ncwd = {toml_string(rig.work)}\n'
                    + more, encoding="utf-8")


# -- what is never counted -------------------------------------------------------------


@pytest.fixture
def no_count(monkeypatch):
    """A count anywhere fails the test."""
    def refuse(*_args, **_kw):
        raise AssertionError("counted")
    monkeypatch.setattr(turns, "start_parts", refuse)
    monkeypatch.setattr(start_count, "ask", refuse)
    monkeypatch.setattr(api, "start_count", refuse)


def test_preview_the_page_and_the_relaunch_check_never_count(rig, no_count):
    write_seat(rig, 'target = "headless"\nbrief = "Go."\n')
    request = SimpleNamespace(**vars(presets.Request(seat="lead")), request_id="r1",
                              session_id=SID, actor="ann")
    assert api.preview(request).launch_start is not None
    said = pagehandlers.previewed({"seat": "lead", "values": {"cwd": str(rig.work)}})
    assert not said["refused"], said["refused"]
    assert job.launch_check(api.LaunchRequest(seat="lead", request_id="r2")) is None


def test_a_launch_never_counts(rig, no_count):
    write_seat(rig, 'target = "headless"\nbrief = "Go."\n')
    result = api.launch(api.LaunchRequest(seat="lead", request_id="r1", session_id=SID))
    assert result.state not in ("failed",), result


# -- nothing changes -------------------------------------------------------------------


def snapshot(roots) -> dict[str, bytes]:
    found = {}
    for root in roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if path.is_file() and not path.name.endswith(("-wal", "-shm")):
                found[str(path)] = path.read_bytes()
    return found


def test_a_count_changes_no_file_starts_nothing_and_logs_nothing(
        rig, real_start_count, fence, monkeypatch, caplog):
    write_seat(rig, 'instructions = "Lead."\n'
                    '\n[child.helper]\nbrief = "Look."\ntrigger = "none"\n'
                    'parent_instructions = "Ask the helper."\n\n[seat.lead.child.helper]\n')
    request = SimpleNamespace(**vars(presets.Request(seat="lead")), request_id="r1",
                              session_id=SID, actor="ann")
    composition = api.preview(request)
    # A launch log with a launch in it, and a handoff waiting for the seat.
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))
    conn = store.connect()
    conn.close()
    where = handoffs.handoff_dir(str(rig.work), create=True)
    (where / handoffs.file_name("lead", "2026-11-07")).write_text("# lead\n")
    roots = [fence.home, fence.short, fence.anchor_home, rig.tmp]
    before = snapshot(roots)
    started = []

    class NoStart:
        def __init__(self, *args, **_kw):
            started.append(args)
            raise AssertionError("a process was started")
    monkeypatch.setattr(subprocess, "Popen", NoStart)
    caplog.set_level(logging.DEBUG)
    asked = api.start_count(request, composition)
    cost = asked.cost()
    assert started == [] and asked.problem is None and cost is not None
    assert [row for row in cost.rows if row.name == "launcher" and not row.is_known] == []
    assert [r for r in caplog.records
            if r.name.startswith(("moxi.launcher", "moxi_launcher"))] == []
    assert snapshot(roots) == before
    conn = store.connect()
    try:
        assert conn.execute("SELECT count(*) FROM launches").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM picks").fetchone()[0] == 0
    finally:
        conn.close()


# -- the same figures ------------------------------------------------------------------


def test_the_printed_rows_and_the_json_are_turns_count(rig, real_start_count, capsys,
                                                       monkeypatch):
    write_seat(rig, 'instructions = "Lead the build."\n')
    request = SimpleNamespace(**vars(presets.Request(seat="lead")), request_id="r1",
                              session_id=SID, actor="ann")
    composition = api.preview(request)
    direct = turns.start_cost(
        turns.start_parts(start_count.preview_request(turns, request, composition)),
        off=(), reached=True)
    monkeypatch.setattr(api, "preview", lambda request, **kw: composition)
    assert cli.main(["preview", "--seat", "lead", "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)["start_cost"]
    used, room = shown.pop("used_tokens"), shown.pop("room_tokens")
    assert shown == direct.as_dict()
    assert (used, room) == (turns.rounded_tokens(direct.used_chars, direct.harness),
                            turns.rounded_tokens(direct.room_chars, direct.harness))
    assert cli.main(["preview", "--seat", "lead"]) == 0
    out = capsys.readouterr().out.splitlines()
    block = start_count.cost_lines(direct, cwd=str(rig.work),
                                   env=api.child_env(request, composition))
    at = out.index(block[0])
    assert out[at:at + len(block)] == block
    assert block[0].startswith(f"at its start, about {direct.total_tokens:,} tokens")


def test_switching_a_name_off_counts_again_without_asking(rig, real_start_count, monkeypatch):
    request = launch_request(rig, instructions="Lead.")
    composition = api.preview(request)
    asked = api.start_count(request, composition)
    first_cost = asked.cost()

    def refuse(*_a, **_kw):
        raise AssertionError("asked again")
    monkeypatch.setattr(turns, "start_parts", refuse)
    monkeypatch.setattr(modules, "extensions", refuse)
    again = asked.cost(off=("memory",))
    [memory] = [row for row in again.rows if row.name == "memory"]
    assert memory.is_off and memory.chars == 0
    assert asked.cost().as_dict() == first_cost.as_dict()


def test_preview_json_with_one_argument_gives_null_for_both(rig):
    request = launch_request(rig)
    shown = cli.preview_json(api.preview(request))
    assert (shown["start_cost"], shown["start_cost_problem"]) == (None, None)
    assert "start_plan" in shown and "argv" in shown


# -- the printed block -----------------------------------------------------------------


def row(name, tokens=None, *, kind="text", route="start-list", **over):
    chars = None if tokens is None else tokens * 4
    fields = dict(name=name, kind=kind, route=route, is_known=tokens is not None,
                  reason=None if tokens is not None else "it did not answer",
                  is_off=False, chars=chars, tokens=tokens, uncut_chars=chars,
                  is_cut=False, whole_by_off=False, later_chars=0, later_tokens=0,
                  most_chars=None, most_tokens=None, note="", if_off="it won't get this")
    fields.update(over)
    return turns.StartCostRow(**fields)


def own(**over):
    return turns.OwnFiles(**{"is_known": True, **over})


def cost_of(rows=(), *, total=0, at_least=False, unlisted=(), reached=True,
            own_files=None, harness="claude", used=2480, room=9520):
    return turns.StartCost(harness=harness, rows=tuple(rows), total_chars=total * 4,
                           total_tokens=total, at_least=at_least, room_chars=room,
                           used_chars=used, later_chars=0, later_tokens=0,
                           unlisted=tuple(unlisted), reached=reached,
                           own_files=own_files or own())


def block(cost, cwd="/work", env=None):
    return start_count.cost_lines(cost, cwd=cwd, env=env or {"HOME": "/home/you"})


def test_the_block_of_known_off_and_unknown_rows():
    rows = [row("notes", 0, is_off=True, if_off="it won't be told where its notes are"),
            row("comms", 220, note="how it uses its mail"),
            row("rounds", 60, kind="skill", route="start-list", note="a skill's name and line"),
            row("machines", 240, note="your 4 machines"),
            row("fleet"),
            row("comms", 25, kind="tools", note="its six message tools", later_tokens=1090),
            row("memory", 65, note="past sessions and how to search them", most_tokens=250),
            row("launcher", 100, route="launch", note="its name and instructions")]
    got = block(cost_of(rows, total=810, unlisted=("directories", "fleet")))
    assert got == [
        "at its start, about 810 tokens on claude (estimate; start text 830 of 3,170):",
        "  machines      about 240  your 4 machines",
        "  comms         about 220  how it uses its mail",
        "  launcher      about 100  its name and instructions",
        "  memory        about 65   past sessions and how to search them; grows to about 250",
        "  rounds        about 60   a skill's name and line",
        "  comms' tools  about 25   its six message tools; about 1,090 more on first use",
        "  fleet         not known  it did not answer",
        "  notes         off        it won't be told where its notes are",
        "off for every agent: directories, fleet",
        "your own instruction files: none",
        "not counted: Claude Code's own prompt and tools, other tools' servers",
    ]
    assert all(line == line.rstrip() for line in got)


def test_a_cut_row_a_whole_one_and_thousands():
    rows = [row("comms", 1200, note="its mail", is_cut=True, uncut_chars=8000),
            row("memory", 50, whole_by_off=True),
            row("launcher", 12345, route="launch")]
    got = block(cost_of(rows, total=13595, at_least=True, used=40_000, room=40_000))
    assert got[0] == ("at its start, at least 13,595 tokens on claude (estimate; start "
                      "text 13,330 of 13,330):")
    assert got[1:4] == ["  launcher  about 12,345",
                        "  comms     about 1,200   its mail; cut from 2,670 at its place "
                        "in the list",
                        "  memory    about 50      now whole"]


def test_rows_sized_at_the_last_start_say_so():
    from moxi import times

    at = 1_790_000_000.0
    got = block(cost_of([row("notes", 30, sized_at=at, note="the size of the last start"),
                         row("run:x", 20, sized_at=at, sized_elsewhere=True)]))
    assert got[1:3] == [f"  notes  about 30  at its last start, {times.date(at)}",
                        f"  run:x  about 20  at its last start, {times.date(at)}, in "
                        "another folder"]


def test_a_launch_no_start_text_reaches():
    rows = [row("comms", 220), row("launcher", 100, route="launch"),
            row("rounds", 60, kind="skill")]
    got = block(cost_of(rows, total=160, reached=False, unlisted=("fleet",)))
    assert got[:5] == ["at its start, about 160 tokens on claude (estimate):",
                       "  launcher  about 100",
                       "  rounds    about 60",
                       "  start text doesn't reach this launch",
                       "your own instruction files: none"]


def test_no_rows_and_a_tools_name_without_an_s():
    assert block(cost_of())[:2] == [
        "at its start, about 0 tokens on claude (estimate; start text 830 of 3,170):",
        "your own instruction files: none"]
    got = block(cost_of([row("turns", 10, kind="tools"), row("memory", 5, kind="tools")]))
    assert got[1:3] == ["  turns' tools    about 10", "  memory's tools  about 5"]


def test_the_last_line_names_the_tool():
    assert block(cost_of(harness="codex"))[-1] == (
        "not counted: Codex's own prompt and tools, other tools' servers")


def one_file(path, tokens=None, **over):
    chars = None if tokens is None else tokens * 4
    return turns.OwnFile(path=path, scope="this-folder", chars=chars, tokens=tokens, **over)


def own_lines(files, **over):
    home = os.path.join(os.sep, "home", "you")
    got = block(cost_of(own_files=own(files=tuple(files), **over)),
                cwd=os.path.join(os.sep, "work"), env={"HOME": home, "USERPROFILE": home})
    return got[1:-1]


def test_the_persons_own_files_in_the_cwd_the_home_and_elsewhere():
    work, home = os.path.join(os.sep, "work"), os.path.join(os.sep, "home", "you")
    files = [one_file(os.path.join(home, ".claude", "CLAUDE.md"), 3800),
             one_file(os.path.join(work, "AGENTS.md"), 300),
             one_file(os.path.join(os.sep, "etc", "codex", "AGENTS.md"), 10),
             one_file(os.path.join(work, "big.md"), reason="too large to measure"),
             one_file(os.path.join(work, "CLAUDE.local.md"), 5, needs_approval=True)]
    assert own_lines(files, total_tokens=4115, at_least=True, gaps=("a web address",)) == [
        "your own instruction files, at least 4,115 (not in the total):",
        f"  {os.path.join('~', '.claude', 'CLAUDE.md')}   about 3,800",
        "  AGENTS.md             about 300",
        f"  {os.path.join(os.sep, 'etc', 'codex', 'AGENTS.md')}  about 10",
        "  big.md                not known    too large to measure",
        "  CLAUDE.local.md       about 5      once you allow it",
        "  a web address",
    ]


def test_more_than_twenty_files_are_counted_past_the_twentieth():
    files = [one_file(os.path.join(os.sep, "work", f"f{n:02}.md"), 1) for n in range(23)]
    got = own_lines(files, total_tokens=23)
    assert got[0] == "your own instruction files, about 23 (not in the total):"
    assert len(got) == 1 + 20 + 1 and got[-1] == "  and 3 more"


def test_no_files_and_not_known():
    assert own_lines((), gaps=("the search stopped at its deadline",)) == [
        "your own instruction files: none; the search stopped at its deadline"]
    assert own_lines((), reason="Claude Code's instruction files are switched off") == [
        "your own instruction files: none; Claude Code's instruction files are switched off"]
    assert own_lines((), is_known=False, reason="not known for pi") == [
        "your own instruction files: not known for pi"]
    assert own_lines((), is_known=False, reason="the config can't be read") == [
        "your own instruction files: not known (the config can't be read)"]


def test_a_problem_is_one_line():
    assert start_count.lines(start_count.Asked(problem="update moxi-turns")) == [
        "at its start: not counted; update moxi-turns"]
    assert start_count.json_fields(start_count.Asked(problem="update moxi-turns")) == {
        "start_cost": None, "start_cost_problem": "update moxi-turns"}


def test_the_json_names_no_text(rig, real_start_count, capsys):
    write_seat(rig, 'instructions = "A sentence no count shows."\n')
    assert cli.main(["preview", "--seat", "lead", "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["start_cost"]["reached"] is True
    assert "A sentence no count shows." not in json.dumps(
        {k: shown[k] for k in ("start_cost", "start_cost_problem")})
