"""Comms' message tools for every launch of a seat (`comms_tools`): the row, where it is
set and refused, the `--comms-tools` each wrapper that takes it gets after the steering
flags, the line a real wrapper of this repository parses, a tool in its own terminal, a
comms that names no such wrappers, the value kept over a resume, a relaunch and a fork,
and the start count."""

from __future__ import annotations

import importlib
import importlib.util
import inspect
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules as moxi_modules
from moxi.config import ConfigError

import launcher_fake_turns as fake_turns
import launcher_starts as starts
from launcher_rooted import rooted
from launcher_fake_harness import Harness
from moxi_dev.testing import toml_string
from moxi_launcher import (api, catalog, compose, first, fork, presets, queue, start_count,
                           store)
from moxi_launcher.api import LaunchRequest, ReplayRequest
from moxi_launcher.compose import Context, common
from moxi_launcher.defaults import Table

from test_presets import errors, only, resolve
from test_steered_by import EVERY, SEATS, _parsed, after_name

WORK = toml_string(rooted("/work"))
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
ROW = "comms_tools"
FLAG = "--comms-tools"
#: comms' wrappers that take `--comms-tools`, as this repository's comms lists them.
TAKING = ("acp", "claude", "codex", "opencode", "pi")
TOOLS = frozenset(TAKING)
#: The flags comms' wrapper takes from a launch's comms rows.
COMMS_FLAGS = ("--director", "--no-policy-directors", "--steered-by", "--lead", FLAG)


def composed(wrapper: str, **given):
    """`wrapper`'s launch composed with `given`: values by row name, the rest `Context`
    fields; `comms_has_policy` on, `comms_steered_by` every wrapper and
    `comms_tools_wrappers` the five that take the flag unless given."""
    values, fields = SEATS[wrapper]
    rows = {k: v for k, v in given.items() if k not in Context.__dataclass_fields__}
    more = {k: v for k, v in given.items() if k in Context.__dataclass_fields__}
    ctx = Context(**{"request_id": "r1", "actor": "ann", "runs_dir": "/state/runs",
                     "moxi": "moxi", "comms_has_policy": True, "comms_steered_by": EVERY,
                     "comms_tools_wrappers": TOOLS, **fields, **more})
    return compose.compose({**values, **rows}, ctx)


def today(wrapper: str, **given):
    """`wrapper`'s launch as it composes with no `comms_tools` anywhere: no value and a
    context that names no wrapper taking it."""
    return composed(wrapper, comms_tools_wrappers=frozenset(), **given)


# -- the row -----------------------------------------------------------------------------


def test_the_row_is_a_bool_off_by_default_after_who_may_steer_it():
    row = catalog.launcher()[ROW]
    assert (row.type, row.default, row.requires, row.fork) == ("bool", False, "comms",
                                                               "copy")
    assert (row.group, row.sub, row.label, row.shown_with) == (
        "seat", "Comms", "Always gets comms' tools", ("comms",))
    names = list(catalog.launcher().rows)
    assert names.index(ROW) == names.index("steered_by") + 1
    assert ROW not in presets.PER_SEAT and catalog.COMMS_TOOLS == ROW
    assert row.doc.count("\n") == 0 and "shell can't send" in row.doc


def test_the_typed_flags_come_from_the_row():
    on = catalog.parse([FLAG], "claude", available=only("comms"))
    off = catalog.parse(["--no-comms-tools"], "claude", available=only("comms"))
    assert (on.values[ROW], off.values[ROW]) == (True, False)


@pytest.mark.parametrize("text, seat, typed, want", [
    ("[defaults]\ncomms_tools = true\n", None, {}, True),
    ("[defaults]\ncomms_tools = true\n[seat.s]\nidentity = \"s\"\ncomms_tools = false\n",
     "s", {}, False),
    ("[seat.s]\nidentity = \"s\"\ncomms_tools = false\n", "s", {ROW: True}, True),
    ("[defaults]\ncomms_tools = true\n", None, {ROW: False}, False),
    ("", None, {}, False),
], ids=["defaults", "seat-false-over-defaults", "typed-over-seat", "typed-no-over-defaults",
        "unset"])
def test_the_nearer_layer_wins(text, seat, typed, want):
    got = resolve(text, available=only("comms"), seat=seat,
                  typed={"identity": "s", **typed})
    assert got.values[ROW] is want


def test_a_project_preset_sets_it_over_the_defaults():
    got = resolve(f"[defaults]\ncomms_tools = false\n[project.p]\ncwd = {WORK}\n"
                  "comms_tools = true\n", available=only("comms"), project_preset="p",
                  typed={"identity": "s"})
    assert got.values[ROW] is True


@pytest.mark.parametrize("available", [only(), only("comms")], ids=["absent", "present"])
@pytest.mark.parametrize("text, where", [
    ('[defaults]\ncomms_tools = "yes"\n', "defaults"),
    ("[seat.s]\ncomms_tools = 1\n", "seat.s"),
    (f'[project.p]\ncwd = {WORK}\ncomms_tools = "true"\n', "project.p"),
])
def test_a_value_that_is_no_bool_is_refused_in_each_place(text, where, available):
    found = errors(text, available=available)
    assert [(p.where, p.key, p.code) for p in found] == [(where, ROW, "bad-value")]


@pytest.mark.parametrize("available", [only(), only("comms")], ids=["absent", "present"])
def test_a_typed_value_that_is_no_bool_is_refused(available):
    with pytest.raises(catalog.BadValue):
        catalog.parse(["--comms-tools=maybe"], "claude", available=available)
    with pytest.raises(catalog.BadValue):
        resolve("", available=available, typed={ROW: "maybe"})


@pytest.mark.parametrize("has_comms", [True, False], ids=["present", "absent"])
@pytest.mark.parametrize("want, flag", [(True, FLAG), (False, "--no-comms-tools")],
                         ids=["on", "off"])
@pytest.mark.parametrize("source, base, request_fields", [
    ("defaults", "[defaults]\n", {}),
    ("seat", "[seat.s]\n", {"seat": "s"}),
    ("project", f"[project.p]\ncwd = {WORK}\n", {"project_preset": "p"}),
    ("flag", "", {}),
])
def test_both_values_from_each_launch_source(source, base, request_fields, want, flag,
                                             has_comms):
    available = only("comms") if has_comms else only()
    typed = {"identity": "s"}
    baseline = resolve(base, available=available, typed=typed, **request_fields)
    if source == "flag":
        for off_posture in (False, True):
            parsed = catalog.parse([flag], "claude", available=available,
                                   off_posture=off_posture)
            assert parsed.values[ROW] is want
            assert parsed.unknown == parsed.extra == ()
        typed.update(parsed.values)
        text = base
    else:
        text = base + f"{ROW} = {str(want).lower()}\n"
        assert errors(text, available=available) == []

    got = resolve(text, available=available, typed=typed, **request_fields)
    if has_comms:
        assert got.values[ROW] is want
        assert (ROW in got.chosen) == (source != "defaults")
        assert got.warnings == baseline.warnings
    else:
        assert (got.values, got.sources, got.chosen) == (
            baseline.values, baseline.sources, baseline.chosen)
        row_warnings = tuple(line for line in got.warnings if line.startswith(ROW))
        assert len(row_warnings) == (0 if source == "defaults" else 1)
        assert tuple(line for line in got.warnings if line not in row_warnings) == (
            baseline.warnings)


def test_a_launch_target_that_does_not_use_comms_leaves_the_row_out():
    got = resolve("", available=only("comms"),
                  typed={"harness": "grok", "target": "headless", ROW: True})
    assert ROW not in got.values
    assert sum(line.startswith(ROW) for line in got.warnings) == 1


def test_comms_tools_keeps_the_contexts_positional_acp_binding():
    original = Context("r1")
    names = list(inspect.signature(Context).parameters)
    args = [getattr(original, name) for name in names[:names.index("lead") + 1]]
    acp = frozenset({"off_posture"})
    got = Context(*args, acp)
    assert got.comms_acp is acp
    assert got.comms_tools_wrappers == frozenset()


def test_a_launch_without_an_identity_that_chose_it_is_warned_as_steered_by_is():
    got = resolve("", available=only("comms"), typed={ROW: True})
    assert ("comms_tools is ignored: the launch has no identity, and only comms' wrapper "
            "takes it") in got.warnings
    for quiet in (resolve("[defaults]\ncomms_tools = true\n", available=only("comms")),
                  resolve("", available=only("comms"), typed={ROW: False})):
        assert not any(ROW in line for line in quiet.warnings)


def test_the_settings_pages_launch_defaults_take_it_and_refuse_a_value_of_another_kind():
    table = Table(available=only("comms"))
    shown = {item["name"]: item for item in table.keys(os.environ)}
    assert ROW in shown
    assert ROW not in {item["name"] for item in Table(available=only()).keys(os.environ)}
    table.change(ROW, "set", "true", by="test", env=os.environ)
    assert presets.read().defaults[ROW] is True
    with pytest.raises(ConfigError) as caught:
        table.change(ROW, "set", "maybe", by="test", env=os.environ)
    assert caught.value.key == ROW
    assert presets.read().defaults[ROW] is True


def test_the_queue_takes_it_from_the_preset_or_the_defaults_only():
    assert ROW not in queue.TYPED_ROWS
    assert "steered_by" not in queue.TYPED_ROWS


# -- the flag, for each wrapper that takes it ---------------------------------------------


@pytest.mark.parametrize("wrapper", TAKING)
def test_the_flag_stands_after_the_steering_flags_and_before_the_harnesss_own(wrapper):
    got = composed(wrapper, director=["boss"], takes_policy_directors=False,
                   steered_by="nobody", comms_tools=True)
    words = after_name(got.argv)
    assert words[:6] == ["--director", "boss", "--no-policy-directors",
                         "--steered-by", "nobody", FLAG]
    assert words[6].partition("=")[0] not in COMMS_FLAGS
    assert got.argv.count(FLAG) == 1
    led = composed(wrapper, comms_tools=True, lead="boss@moxi")
    words = after_name(led.argv)
    assert words[:2] == ["--lead=boss@moxi", FLAG]
    assert words[2].partition("=")[0] not in COMMS_FLAGS
    assert common.COMMS_TOOLS_IGNORED not in led.warnings
    # Everything but the one flag is the line of a launch that leaves the row off.
    off = composed(wrapper, comms_tools=False, lead="boss@moxi")
    assert [word for word in led.argv if word != FLAG] == list(off.argv)


@pytest.mark.parametrize("wrapper", (*TAKING, "terminal"))
def test_with_the_row_off_the_whole_line_is_todays(wrapper):
    for given in ({}, {"director": ["boss"], "steered_by": "anyone"}):
        want = today(wrapper, **given)
        for row in ({ROW: False}, {}):
            got = composed(wrapper, chosen=frozenset({ROW}), **row, **given)
            assert got.argv == want.argv and got.env == want.env, (given, row)
            assert got.warnings == want.warnings
            assert FLAG not in got.argv


@pytest.mark.parametrize("wrapper", TAKING)
def test_comms_own_wrapper_parses_the_composed_line_and_reads_the_flag(wrapper):
    if importlib.util.find_spec("moxi_comms") is None:
        pytest.skip("comms is not installed")
    comms = importlib.import_module("moxi_comms.api")
    assert wrapper in presets.comms_tools_wrappers(comms)
    assert "terminal" not in presets.comms_tools_wrappers(comms)
    asked = _parsed(wrapper, composed(wrapper, comms_tools=True, steered_by="nobody").argv)
    assert asked.comms_tools is True and asked.steered_by == "nobody"
    left = _parsed(wrapper, composed(wrapper, comms_tools=False).argv)
    assert left.comms_tools is False


# -- a tool in its own terminal -------------------------------------------------------------


def test_a_tool_in_its_own_terminal_gets_no_flag_and_one_warning_where_it_was_chosen():
    want = today("terminal")
    chosen = composed("terminal", comms_tools=True, chosen=frozenset({ROW}))
    assert chosen.argv == want.argv and FLAG not in chosen.argv
    assert list(chosen.warnings).count(common.COMMS_TOOLS_IGNORED) == 1
    assert chosen.warnings == (*want.warnings, common.COMMS_TOOLS_IGNORED)
    assert common.COMMS_TOOLS_IGNORED == (
        "comms_tools is ignored: this session takes no comms tools and sends from its shell")
    quiet = composed("terminal", comms_tools=True)
    assert quiet.argv == want.argv and quiet.warnings == want.warnings


@pytest.mark.parametrize("text, seat, typed, warned", [
    ("[seat.s]\nidentity = \"gk\"\ncomms_tools = true\n", "s", {}, True),
    ("", None, {ROW: True}, True),
    ("[defaults]\ncomms_tools = true\n", None, {}, False),
    (f"[project.p]\ncwd = {WORK}\ncomms_tools = true\n", None, {}, True),
], ids=["seat", "typed", "defaults", "project"])
def test_the_seat_the_project_preset_and_a_typed_flag_choose_it_and_the_defaults_dont(
        text, seat, typed, warned):
    project = "p" if "[project.p]" in text else None
    got = resolve(text, available=only("comms"), seat=seat, project_preset=project,
                  typed={"identity": "gk", **typed})
    assert got.values[ROW] is True
    assert (ROW in got.chosen) is warned
    told = composed("terminal", comms_tools=True, chosen=got.chosen)
    assert (common.COMMS_TOOLS_IGNORED in told.warnings) is warned
    assert FLAG not in told.argv


# -- beside a comms that names no such wrappers ---------------------------------------------


@pytest.mark.parametrize("wrapper", (*TAKING, "terminal"))
@pytest.mark.parametrize("api_", [SimpleNamespace(), SimpleNamespace(COMMS_TOOLS_WRAPPERS=3),
                                  SimpleNamespace(COMMS_TOOLS_WRAPPERS="claude")],
                         ids=["no-name", "a-number", "a-text"])
def test_an_older_comms_composes_todays_line_with_no_warning_and_no_refusal(wrapper, api_):
    taken = presets.comms_tools_wrappers(api_)
    assert taken == frozenset()
    for chosen in (frozenset(), frozenset({ROW})):
        got = composed(wrapper, comms_tools=True, chosen=chosen,
                       comms_tools_wrappers=taken)
        want = today(wrapper, chosen=chosen)
        assert got.argv == want.argv and got.warnings == want.warnings
        assert FLAG not in got.argv


@pytest.mark.parametrize("api_, wrappers", [
    (None, frozenset()),
    (SimpleNamespace(), frozenset()),
    (SimpleNamespace(COMMS_TOOLS_WRAPPERS="claude"), frozenset()),
    (SimpleNamespace(COMMS_TOOLS_WRAPPERS=3), frozenset()),
    (SimpleNamespace(COMMS_TOOLS_WRAPPERS=frozenset({"claude", 4})), frozenset({"claude"})),
    (SimpleNamespace(COMMS_TOOLS_WRAPPERS=TOOLS), TOOLS),
], ids=["no-comms", "no-name", "a-text", "a-number", "a-non-text-name", "now"])
def test_the_wrappers_that_take_the_flag_are_read_from_comms(api_, wrappers):
    assert presets.comms_tools_wrappers(api_) == wrappers


def test_the_context_reads_them_only_for_a_launch_with_a_comms_name(monkeypatch):
    monkeypatch.setattr(compose.presets, "comms_api",
                        lambda: SimpleNamespace(HEADLESS=(), COMMS_TOOLS_WRAPPERS=TOOLS))
    named = {"harness": "claude", "cwd": "/work", "identity": "planner"}
    got = compose.context(named, request_id="r1", modules=frozenset({"comms"}), env={})
    assert got.comms_tools_wrappers == TOOLS
    plain = compose.context({"harness": "claude", "cwd": "/work"}, request_id="r1",
                            modules=frozenset({"comms"}), env={})
    assert plain.comms_tools_wrappers == frozenset()
    gone = compose.context(named, request_id="r1", modules=frozenset(), env={})
    assert gone.comms_tools_wrappers == frozenset()


# -- a launch with no identity, or without comms --------------------------------------------


@pytest.mark.parametrize("wrapper", TAKING)
def test_a_launch_with_no_comms_name_is_composed_as_today(wrapper):
    values, fields = SEATS[wrapper]
    bare = {k: v for k, v in values.items() if k != "identity"}
    base = {"request_id": "r1", "actor": "ann", "runs_dir": "/state/runs", "moxi": "moxi",
            **fields}
    want = compose.compose(bare, Context(**base))
    for modules in (base["modules"], frozenset(base["modules"]) - {"comms"}):
        got = compose.compose({**bare, ROW: True},
                              Context(**{**base, "modules": modules,
                                         "comms_tools_wrappers": TOOLS,
                                         "chosen": frozenset({ROW})}))
        assert got.argv == want.argv and got.env == want.env
        assert got.warnings == want.warnings


# -- kept over a new start --------------------------------------------------------------------


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def no_exec(monkeypatch):
    """The terminal's start stood in for: records what it was handed."""
    seen = []
    starts.stand_in(monkeypatch, lambda command, argv, env, cwd: seen.append(argv))
    here = os.getcwd()
    yield seen
    os.chdir(here)


class FreeNames:
    """comms' API as installed, but its identity check calls every name free and no
    session's agent is proven."""

    def __init__(self, real):
        self._real = real
        self.STEERED_BY_WRAPPERS = EVERY

    def caller_identity(self, env=None):
        return None

    def identity_state(self, name, scope=None):
        return SimpleNamespace(qualified=name, state="free", holder=None, module=None,
                               reason=None)

    def __getattr__(self, name):
        return getattr(self._real, name)


@pytest.fixture
def comms(monkeypatch):
    """comms' API as installed, its names free and no session's agent proven; it must be
    installed, since a launch with a comms name composes its wrapper. turns is hidden."""
    if not moxi_modules.available("comms"):
        pytest.skip("comms is not installed")
    fake_turns.hide(monkeypatch)
    fake = FreeNames(presets.comms_api())
    monkeypatch.setattr(presets, "comms_api", lambda: fake)
    monkeypatch.setattr(api, "_comms_api", lambda: fake)
    return fake


def row(rid: str) -> store.LaunchRow:
    conn = store.connect(create=False)
    try:
        found = store.get(conn, rid)
    finally:
        conn.close()
    assert found is not None
    return found


def argv(rid: str) -> list[str]:
    return json.loads(row(rid).argv_json)


def launch(work: Path, rid: str, **typed) -> api.LaunchResult:
    typed = {"identity": "builder", "scope": "acme", "brief": "Start the build.", **typed}
    return api.launch(LaunchRequest(typed=typed, cwd=str(work), request_id=rid,
                                    session_id=SID, actor="ann"))


def test_a_resume_a_relaunch_and_a_second_relaunch_keep_it(work, harness, no_exec, comms):
    launch(work, "r1", comms_tools=True)
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", actor="other"))
    api.launch(ReplayRequest(row("r2"), relaunch_of="r2", request_id="r3", actor="other"))
    resumed = api.preview(ReplayRequest(row("r3"), resume_of="r3", request_id="r4",
                                        actor="other"))
    for words in (argv("r1"), argv("r2"), argv("r3"), list(resumed.argv)):
        assert words.count(FLAG) == 1
        assert _parsed("claude", words).comms_tools is True
    assert row("r2").values[ROW] is row("r3").values[ROW] is True


def recorded_before(work: Path, rid: str, *, preset: str | None = None) -> None:
    """A launch as a launcher without the row recorded it: its values don't name it."""
    conn = store.connect()
    try:
        store.insert(conn, request_id=rid, by="ann", harness="claude", target="terminal",
                     cwd=str(work), values={"harness": "claude", "target": "terminal",
                                            "cwd": str(work), "identity": "builder",
                                            "scope": "acme"},
                     argv=["claude"], env={}, posture="", session_id=SID,
                     identity="builder", scope="acme",
                     preset_kind="seat" if preset else None, preset_name=preset)
    finally:
        conn.close()


def write_presets(text: str) -> None:
    presets.path().parent.mkdir(parents=True, exist_ok=True)
    presets.path().write_text(text, encoding="utf-8")


SEAT = '[seat.b]\nidentity = "builder"\n'


@pytest.mark.parametrize("text, preset, want", [
    ("", None, False),
    ("[defaults]\ncomms_tools = true\n", None, True),
    (SEAT + "comms_tools = true\n", "b", True),
    (SEAT + "comms_tools = true\n", None, False),
    ("[defaults]\ncomms_tools = true\n" + SEAT + "comms_tools = false\n", "b", False),
    ("[defaults]\ncomms_tools = true\n", "gone", True),
    ('[defaults]\ncomms_tools = "yes"\n', None, False),
    ("[defaults\n", None, False),
], ids=["unset", "defaults", "seat", "another-seats", "seat-false-over-defaults",
        "seat-gone", "no-bool", "unreadable-file"])
def test_a_replay_of_a_launch_recorded_before_the_row_takes_what_the_presets_say_now(
        work, harness, no_exec, comms, text, preset, want):
    recorded_before(work, "r1", preset=preset)
    write_presets(text)
    resumed = api.preview(ReplayRequest(row("r1"), resume_of="r1", request_id="r4",
                                        actor="other"))
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", actor="other"))
    api.launch(ReplayRequest(row("r2"), relaunch_of="r2", request_id="r3", actor="other"))
    for words in (list(resumed.argv), argv("r2"), argv("r3")):
        assert words.count(FLAG) == int(want)
        assert _parsed("claude", words).comms_tools is want
    assert row("r3").values.get(ROW, False) is want


def test_a_fork_of_a_launch_recorded_before_the_row_takes_what_the_presets_say_now(
        work, harness, no_exec, comms):
    recorded_before(work, "r1")
    write_presets("[defaults]\ncomms_tools = true\n")
    fork.fork(SID, request_id="r2", caller_env=dict(os.environ))
    assert argv("r2").count(FLAG) == 1
    assert row("r2").values[ROW] is True


@pytest.mark.parametrize("then, now", [(True, "false"), (False, "true")],
                         ids=["on-then", "off-then"])
def test_a_relaunch_keeps_the_recorded_value_when_the_defaults_have_changed(
        work, harness, no_exec, comms, then, now):
    launch(work, "r1", comms_tools=then)
    write_presets(f"[defaults]\ncomms_tools = {now}\n")
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", actor="other"))
    assert argv("r2").count(FLAG) == int(then)
    assert row("r2").values[ROW] is then


def test_a_fork_made_by_hand_keeps_it(work, harness, no_exec, comms):
    launch(work, "r1", comms_tools=True)
    fork.fork(SID, request_id="r2", caller_env=dict(os.environ))
    assert row("r2").values[ROW] is True
    assert argv("r2").count(FLAG) == 1
    assert _parsed("claude", argv("r2")).comms_tools is True


def test_preview_and_launch_compose_the_same_line(work, harness, no_exec, comms):
    request = LaunchRequest(typed={"identity": "builder", "brief": "b", ROW: True},
                            cwd=str(work), request_id="r1", session_id=SID, actor="ann")
    shown = api.preview(request)
    api.launch(request)
    assert after_name(shown.argv)[:2] == after_name(argv("r1"))[:2] == ["--lead=", FLAG]


def test_the_base_reuse_comparison_takes_it(work, comms):
    for value in (True, False):
        request = LaunchRequest(typed={"identity": "builder", ROW: value}, cwd=str(work))
        assert api.compared_rows(request)[ROW] is value


# -- the start count --------------------------------------------------------------------------


def test_the_count_gives_comms_tools_with_the_row_on_for_a_shell_that_can_send(
        tmp_path, monkeypatch):
    if importlib.util.find_spec("moxi_comms") is None:
        pytest.skip("comms is not installed")
    turns = first.turns_api(quiet=True)
    if turns is None:
        pytest.skip("turns is not installed")
    comms_preview = importlib.import_module("moxi_comms.start_preview")
    Harness.on_path(tmp_path, monkeypatch)
    monkeypatch.setattr(api, "_identity_taken", lambda name, scope, replacing=None: None)
    work = tmp_path / "work"
    work.mkdir()
    program_files = tmp_path / "Program Files"
    if sys.platform == "win32":
        bash = program_files / "Git/bin/bash.exe"
        bash.parent.mkdir(parents=True)
        bash.touch()
        monkeypatch.setenv("ProgramFiles", str(program_files))

    def given(**typed) -> bool:
        # Pi asks before no command or write, so comms finds its shell can send.
        request = LaunchRequest(typed={"harness": "pi", "identity": "builder",
                                       "brief": "Go.", **typed},
                                cwd=str(work), request_id="r1", session_id=SID,
                                actor="ann", off_posture=True)
        composition = api.preview(request)
        assert composition.argv.count(FLAG) == (1 if typed.get(ROW) else 0)
        asked = start_count.preview_request(turns, request, composition)
        if sys.platform == "win32":
            assert asked.env["PROGRAMFILES"] == str(program_files)
        assert asked.settings.get(ROW, False) is typed.get(ROW, False)
        return comms_preview.gives_tools("pi", asked, served=True)

    assert given() is False
    assert given(comms_tools=False) is False
    assert given(comms_tools=True) is True
