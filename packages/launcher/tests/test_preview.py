"""Gathering a launch's context, `build`, and `preview`: for one request, its ids given,
`preview` shows the argv the launch hands its target."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules
from moxi.paths import Layout
from moxi_dev.testing import toml_string, wait_for

import launcher_fake_turns as fake_turns
from launcher_fake_harness import Harness, run_child
from moxi_launcher import api, cli, compose, first, handoffs, names, presets, scratch
from moxi_launcher.compose import Additions, common

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
#: The time a test names its launch at.
NOW = datetime(2026, 11, 8, 12, 45)


@dataclass(frozen=True)
class Request:
    request_id: str | None = "r1"
    session_id: str | None = SID
    actor: str | None = "ann"


@dataclass(frozen=True)
class Resolved:
    values: dict
    chosen: frozenset = frozenset()
    preset_kind: str | None = None
    preset_name: str | None = None
    project_key: str | None = None


@dataclass
class FakeTurns:
    """turns' API as the launcher calls it: the launch additions, counted."""

    COMMANDS_ENV = "MOXI_TURNS_COMMANDS"
    calls: list = field(default_factory=list)

    def launch_additions(self, harness, *, cwd, env, session_id=None, commands=()):
        self.calls.append({"harness": harness, "cwd": cwd, "env": env,
                           "session_id": session_id, "commands": commands})
        return SimpleNamespace(harness=harness,
                               argv=["--plugin-dir", "/p/runner", "--plugin-dir", "/p/gate"],
                               env={"MOXI_TURNS_COMMANDS": ",".join(commands)},
                               options={}, notes=["mcp: skipped, no renderer"])


@pytest.fixture
def no_turns(monkeypatch):
    """The installed turns hidden: a launch that wants turns fakes it on the seam."""
    fake_turns.hide(monkeypatch)


@pytest.fixture
def turns(monkeypatch) -> FakeTurns:
    fake = FakeTurns()
    real = modules.load
    real_available = modules.available

    def load(name, *, interface=None):
        if name == "turns" and interface == compose.TURNS_INTERFACE:
            return SimpleNamespace(state=modules.PRESENT, ok=True, api=fake, reason="")
        return real(name, interface=interface)

    monkeypatch.setattr(modules, "load", load)
    monkeypatch.setattr(modules, "available", lambda name: True if name == "turns"
                        else real_available(name))
    return fake


# -- the context ----------------------------------------------------------------------------


def test_the_installed_links_count_turns_only_at_the_interface_the_launcher_calls():
    found = compose.installed()
    assert found <= set(compose.LINKS)
    turns = modules.load("turns", interface=compose.TURNS_INTERFACE)
    assert ("turns" in found) == (turns.state == modules.PRESENT)
    assert ("comms" in found) == modules.available("comms")


def test_the_context_reads_the_files_a_launch_names(tmp_path):
    (tmp_path / "brief.md").write_text("the brief")
    (tmp_path / "seat.md").write_text("the seat")
    (tmp_path / "h.md").write_text("the handoff")
    values = {"harness": "claude", "cwd": str(tmp_path),
              "brief_file": str(tmp_path / "brief.md"),
              "instructions_file": str(tmp_path / "seat.md"),
              "handoff": str(tmp_path / "h.md")}
    got = compose.context(values, request_id="r1", session_id=SID, by="ann",
                          modules=frozenset())
    assert (got.brief, got.instructions, got.handoff_text) == (
        "the brief", "the seat", "the handoff")
    inline = compose.context({**values, "brief": "inline", "instructions": "inline seat"},
                             request_id="r1", modules=frozenset())
    assert (inline.brief, inline.instructions) == ("inline", "inline seat")


def test_a_file_the_launch_names_that_cant_be_read_is_refused(tmp_path):
    with pytest.raises(common.Unreadable, match="brief_file"):
        compose.context({"harness": "claude", "cwd": str(tmp_path),
                         "brief_file": str(tmp_path / "missing.md")},
                        request_id="r1", modules=frozenset())


@pytest.fixture(autouse=True)
def no_notes(monkeypatch):
    """notes not installed, whatever this environment holds, so a seat's handoff folder is
    the launcher's own; the test that means notes installed says so itself."""
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))


def test_the_context_names_the_handoff_dir_only_with_a_key(tmp_path):
    values = {"harness": "claude", "cwd": str(tmp_path)}
    none = compose.context(values, request_id="r1", modules=frozenset())
    assert none.handoff_dir is None
    seat = compose.context(values, request_id="r1", modules=frozenset(),
                           preset_kind="seat", preset_name="lead")
    assert seat.handoff_dir == str(handoffs.own_handoffs_dir(create=False))
    # An identity counts as the key only with comms.
    ignored = compose.context({**values, "identity": "planner"}, request_id="r1",
                              modules=frozenset())
    assert ignored.handoff_dir is None


def test_with_notes_and_no_notes_dir_the_context_names_no_handoff_dir(tmp_path, monkeypatch):
    homeless = SimpleNamespace(state=modules.PRESENT, ok=True, reason="", api=SimpleNamespace(
        handoffs_dir=lambda path, *, create=False, override=None: None))
    real, real_load = modules.available, modules.load
    monkeypatch.setattr(modules, "available", lambda name: name == "notes" or real(name))
    monkeypatch.setattr(modules, "load", lambda name, interface=None:
                        homeless if name == "notes" else real_load(name, interface=interface))
    seat = compose.context({"harness": "claude", "cwd": str(tmp_path)}, request_id="r1",
                           modules=frozenset(), preset_kind="seat", preset_name="lead")
    assert seat.handoff_dir is None
    assert not handoffs.own_handoffs_dir(create=False).exists()


def test_the_context_never_makes_the_launchers_own_handoff_dir(tmp_path):
    """Neither preview nor a launch's compose makes it: a launch makes it with its other
    files, after its row."""
    values = {"harness": "claude", "cwd": str(tmp_path)}
    handoff_dir = handoffs.own_handoffs_dir(create=False)
    for create in (False, True):
        got = compose.context(values, request_id="r1", modules=frozenset(),
                              project_key="moxi", create=create)
        assert got.handoff_dir == str(handoff_dir) and not handoff_dir.exists()


def test_the_context_asks_whether_comms_resumes_a_codex_thread_only_for_a_resume(
        tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(presets, "comms_codex", lambda: True)
    monkeypatch.setattr(presets, "comms_codex_resume", lambda: asked.append(1) or True)
    values = {"harness": "codex", "cwd": str(tmp_path), "identity": "coder"}
    links = frozenset({"comms"})
    fresh = compose.context(values, request_id="r1", modules=links)
    assert fresh.comms_codex and not fresh.comms_codex_resume and asked == []
    relaunch = compose.context(values, request_id="r1", modules=links,
                               replay={"resume": False, "relaunched": True})
    assert not relaunch.comms_codex_resume and asked == []
    resumed = compose.context(values, request_id="r1", session_id=SID, modules=links,
                              replay={"resume": True})
    assert resumed.resume and resumed.comms_codex_resume and asked == [1]
    # Without comms, or for Claude, comms is not asked.
    for other in ({**values, "harness": "claude"}, values):
        got = compose.context(other, request_id="r1", session_id=SID,
                              modules=links if other is not values else frozenset(),
                              replay={"resume": True})
        assert not got.comms_codex_resume
    assert asked == [1]


def test_the_prompt_file_goes_in_the_runs_store():
    got = compose.context({"harness": "claude", "cwd": "/work"}, request_id="r1",
                          modules=frozenset())
    assert got.runs_dir == str(Layout("launcher").state_dir() / "runs")


def test_claude_without_comms_asks_turns_for_its_additions_once(turns, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    values = {"harness": "claude", "cwd": "/work"}
    got = compose.context(values, request_id="r1", session_id=SID,
                          modules=frozenset({"turns"}))
    assert got.additions == Additions(
        argv=("--plugin-dir", "/p/runner", "--plugin-dir", "/p/gate"),
        env={"MOXI_TURNS_COMMANDS": "exit"}, notes=("mcp: skipped, no renderer",))
    [call] = turns.calls
    assert call["harness"] == "claude" and call["session_id"] == SID
    assert call["commands"] == ("exit",) and call["cwd"] == "/work"
    # The environment it is given is the launch's as composed so far.
    assert call["env"]["MOXI_LAUNCHER_REQUEST"] == "r1" and "CLAUDECODE" not in call["env"]


def test_profile_sensitive_claude_context_uses_the_resolved_launch_env(
        turns, monkeypatch, tmp_path):
    work = str(tmp_path / "work")
    main_profile = str(tmp_path / "profiles" / "main")
    second_profile = str(tmp_path / "profiles" / "second")
    main_usage = str(tmp_path / "usage" / "main")
    second_usage = str(tmp_path / "usage" / "second")
    caller = {"CLAUDE_CONFIG_DIR": main_profile,
              "MOXI_USAGE_STATE_HOME": main_usage}
    seen = {}

    def actor(env):
        seen["actor"] = env
        return "ann"

    def roles(harness, *, cwd=None, env=None):
        seen["roles"] = env
        return frozenset({"reviewer"})

    monkeypatch.setattr(first, "actor", actor)
    monkeypatch.setattr(presets, "roles", roles)
    values = {"harness": "claude", "cwd": work, "agent": "reviewer",
              "profile_dir": second_profile,
              "usage_state_home": second_usage}
    got = compose.context(values, request_id="r1", session_id=SID, env=caller,
                          modules=frozenset({"turns"}))
    expected = {"CLAUDE_CONFIG_DIR": second_profile,
                "MOXI_USAGE_STATE_HOME": second_usage}
    assert got.role_found is True
    assert seen["actor"] == expected and seen["roles"] == expected
    assert {name: turns.calls[0]["env"][name] for name in expected} == expected
    assert caller == {"CLAUDE_CONFIG_DIR": main_profile,
                      "MOXI_USAGE_STATE_HOME": main_usage}


def test_codex_trust_uses_the_resolved_profile_and_usage_env(monkeypatch, tmp_path):
    work = str(tmp_path / "work")
    main_profile = str(tmp_path / "profiles" / "main")
    second_profile = str(tmp_path / "profiles" / "second")
    main_usage = str(tmp_path / "usage" / "main")
    second_usage = str(tmp_path / "usage" / "second")
    seen = []
    monkeypatch.setattr(compose.codex_trust, "settle",
                        lambda cwd, env, *, trust_cwd: seen.append((cwd, env, trust_cwd)))
    values = {"harness": "codex", "cwd": work, "trust_cwd": True,
              "profile_dir": second_profile,
              "usage_state_home": second_usage}
    compose.context(values, request_id="r1",
                    child_env={"CODEX_HOME": main_profile,
                               "MOXI_USAGE_STATE_HOME": main_usage},
                    modules=frozenset())
    [(cwd, env, trust_cwd)] = seen
    assert cwd == work and trust_cwd is True
    assert env["CODEX_HOME"] == second_profile
    assert env["MOXI_USAGE_STATE_HOME"] == second_usage


@pytest.mark.parametrize("values, links", [
    ({"harness": "claude", "cwd": "/work", "identity": "p"}, {"turns", "comms"}),
    ({"harness": "codex", "cwd": "/work"}, {"turns"}),
    ({"harness": "claude", "cwd": "/work"}, set()),
])
def test_no_one_else_asks_turns_for_additions(turns, values, links):
    got = compose.context(values, request_id="r1", session_id=SID,
                          modules=frozenset(links))
    assert got.additions is None and turns.calls == []


class FakeTurnsError(Exception):
    """turns' own error, as the fake API carries it."""


@pytest.mark.parametrize("error", [FakeTurnsError("the endpoint file can't be written"),
                                   ValueError("unknown command 'exit'")])
def test_a_failure_to_give_the_additions_is_a_turns_additions_refusal(
        turns, monkeypatch, error):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(turns, "launch_additions", fail)
    monkeypatch.setattr(turns, "TurnsError", FakeTurnsError, raising=False)
    with pytest.raises(common.TurnsAdditions) as raised:
        compose.context({"harness": "claude", "cwd": "/work"}, request_id="r1",
                        session_id=SID, modules=frozenset({"turns"}))
    assert raised.value.code == "turns-additions" and raised.value.__cause__ is error
    assert str(error) in raised.value.problem


def test_another_error_from_the_additions_call_is_not_turned_into_a_refusal(turns, monkeypatch):
    def fail(*args, **kwargs):
        raise KeyError("a bug, not a refusal")

    monkeypatch.setattr(turns, "launch_additions", fail)
    with pytest.raises(KeyError):
        compose.context({"harness": "claude", "cwd": "/work"}, request_id="r1",
                        session_id=SID, modules=frozenset({"turns"}))


def test_a_codex_context_finds_the_host_and_a_claude_one_does_not(monkeypatch):
    monkeypatch.setattr(compose, "host_script", lambda: "/env/bin/moxi-turns-codex-host")
    codex = compose.context({"harness": "codex", "cwd": "/work"}, request_id="r1",
                            modules=frozenset({"turns"}))
    assert codex.host == "/env/bin/moxi-turns-codex-host"
    assert compose.context({"harness": "claude", "cwd": "/work"}, request_id="r1",
                           modules=frozenset()).host is None


def test_the_context_says_whether_the_agent_role_resolved(monkeypatch):
    monkeypatch.setattr(presets, "roles", lambda harness, cwd=None, env=None:
                        frozenset({"reviewer"}))
    values = {"harness": "claude", "cwd": "/work"}
    assert compose.context(values, request_id="r1", modules=frozenset()).role_found is None
    found = compose.context({**values, "agent": "reviewer"}, request_id="r1",
                            modules=frozenset())
    missing = compose.context({**values, "agent": "planner"}, request_id="r1",
                              modules=frozenset())
    assert (found.role_found, missing.role_found) == (True, False)


def test_the_host_script_is_looked_for_in_this_env():
    try:
        expected = str(compose.paths.script(compose.HOST))
    except FileNotFoundError:
        expected = None
    found = modules.load("turns", interface=compose.TURNS_INTERFACE)
    if not found.ok or not found.api.codex_host_available():
        expected = None
    assert compose.host_script() == expected


# -- build and preview ----------------------------------------------------------------------


def test_build_mints_the_ids_a_request_leaves_out():
    got = compose.build(Request(request_id=None, session_id=None, actor="ann"),
                        Resolved({"harness": "claude", "cwd": "/work"}),
                        modules=frozenset())
    assert got.env["MOXI_LAUNCHER_REQUEST"]
    assert got.argv[got.argv.index("--session-id") + 1]


def test_build_passes_the_resolved_choices_and_preset_on(tmp_path):
    resolved = Resolved({"harness": "codex", "cwd": "/work", "target": "headless",
                         "approval": "never", "brief": "b"},
                        chosen=frozenset({"approval"}))
    with pytest.raises(Exception, match="approval is not taken by codex exec"):
        compose.build(Request(), resolved, modules=frozenset())
    seat = Resolved({"harness": "claude", "cwd": str(tmp_path)}, preset_kind="seat",
                    preset_name="lead", project_key="moxi")
    got = compose.build(Request(), seat, modules=frozenset())
    assert "project key:   moxi" in got.prompt_file.text
    assert "handoff dir:" in got.prompt_file.text


def test_preview_composes_what_resolve_returns(monkeypatch):
    # A stand-in for the presets resolver, which comes with the presets module.
    seen = []

    def resolve(request, env=None, **_options):
        seen.append(request)
        return Resolved({"harness": "claude", "cwd": "/work", "model": "opus"},
                        chosen=frozenset({"model"}))

    monkeypatch.setattr(api, "_resolve", resolve)
    monkeypatch.setattr(compose, "installed", lambda: frozenset())
    monkeypatch.setattr(names, "now", lambda: NOW)
    got = api.preview(Request())
    assert seen == [Request()]
    assert list(got.argv) == [
        "claude", "--session-id", SID, "--append-system-prompt-file",
        str(Layout("launcher").state_dir() / "runs" / "r1.prompt.md"),
        "--model", "opus", "--add-dir", str(scratch.place_of("r1")),
        "-n", "20261108-1245-work", "--permission-mode", "default",
        "--settings", str(Layout("launcher").state_dir() / "runs" / "r1.settings.json")]
    assert got.target == "terminal" and got.mode == "interactive"
    # It starts nothing and writes nothing of the launcher's.
    assert not (Layout("launcher").state_dir() / "runs").exists()


def test_preview_keeps_the_given_brief_and_shows_the_handed_text(tmp_path, monkeypatch):
    named = tmp_path / "notes.md"
    named.write_text("private")
    brief = f"read @{named}"
    values = {"harness": "claude", "cwd": str(tmp_path), "target": "headless",
              "brief": brief}
    monkeypatch.setattr(
        api, "_resolve", lambda request, env=None, **options: Resolved(dict(values)))
    monkeypatch.setattr(compose, "installed", lambda: frozenset())
    shown = api.preview(Request())
    assert shown.brief == brief
    assert shown.prompt.endswith(f"read `@{named}`")


#: Each names its session, so the preview and the composer are given the same values.
CONTRACT_REQUESTS = [
    {"harness": "claude", "cwd": "/work", "model": "opus", "brief": "b", "name": "one"},
    {"harness": "claude", "cwd": "/work", "target": "headless", "brief": "b", "name": "two"},
    {"harness": "codex", "cwd": "/work", "target": "headless", "brief": "b", "name": "three"},
    {"harness": "codex", "cwd": "/work", "trust_cwd": True, "name": "four"},
]


@pytest.mark.parametrize("values", CONTRACT_REQUESTS)
def test_preview_shows_the_argv_build_composes_for_the_launch(monkeypatch, values):
    monkeypatch.setattr(
        api, "_resolve", lambda request, env=None, **options: Resolved(dict(values)))
    monkeypatch.setattr(compose, "installed", lambda: frozenset())
    shown = api.preview(Request())
    composed = compose.build(Request(), Resolved(dict(values)), create=True)
    assert shown.argv == composed.argv and shown.env == composed.env
    assert shown.values == composed.values


#: Launches for the contract: each target this launcher starts, each harness, with and
#: without turns, and the comms wrapper.
LAUNCHES = [
    ("claude in this terminal", {"brief": "b", "model": "opus"}, False),
    ("claude in this terminal, with turns", {"brief": "b", "effort": "high"}, True),
    ("claude headless", {"target": "headless", "brief": "b"}, True),
    ("codex in this terminal", {"harness": "codex", "brief": "b", "model": "m"}, False),
    ("codex headless, scratch", {"harness": "codex", "target": "headless", "brief": "b",
                                 "scratch": True}, False),
    ("claude under comms", {"identity": "planner", "brief": "b"}, True),
    ("claude in a slot", {"target": "slot", "brief": "b"}, False),
    ("claude in a slot, with turns", {"target": "slot", "brief": "b", "slot": "2"}, True),
    ("codex in a slot", {"harness": "codex", "target": "slot", "brief": "b"}, False),
]


@pytest.mark.parametrize("name, typed, with_turns", [
    pytest.param(*case, id=case[0],
                 marks=pytest.mark.slot_target if case[1].get("target") == "slot" else ())
    for case in LAUNCHES])
def test_preview_argv_is_the_argv_launch_hands_the_target(tmp_path, monkeypatch, no_turns,
                                                          name, typed, with_turns):
    """For each target, with a fake harness on PATH, turns and slots faked on their seams
    (`MOXI_LAUNCHER_TURNS`, `MOXI_LAUNCHER_SLOTS`; the fake slots runs the command it is
    handed) and comms' wrapper stood in for, the argv the launch hands
    the target equals `preview(request).argv` for the same request, its request id and
    session id given. The launch runs in a process of its own, as `moxi launcher run`
    does, since a launch in this terminal becomes the harness."""
    if "identity" in typed and not modules.available("comms"):
        pytest.skip("comms is not installed")
    rig = Harness.on_path(tmp_path, monkeypatch)
    if with_turns:
        fake = tmp_path / "fake-turns"
        fake.mkdir()
        monkeypatch.setenv(first.TURNS_ENV, "launcher_fake_turns")
        monkeypatch.setenv("LAUNCHER_FAKE_TURNS", str(fake))
    if typed.get("target") == "slot":
        slots = tmp_path / "fake-slots"
        slots.mkdir()
        (slots / "script.json").write_text(json.dumps(
            {"run": True, "slots": {"2": {"state": "free", "launchable": True}}}))
        monkeypatch.setenv("MOXI_LAUNCHER_SLOTS", "launcher_fake_slots")
        monkeypatch.setenv("LAUNCHER_FAKE_SLOTS", str(slots))
    work = tmp_path / "work"
    work.mkdir()
    sid = None if typed.get("harness") == "codex" else SID
    req = {"typed": typed, "cwd": str(work), "request_id": "r1", "session_id": sid,
           "actor": "ann"}
    code, seen = run_child(tmp_path, req, moxi="moxi-comms-fake", free_identity=True)
    assert code == 0, seen["stderr"]
    run = rig.one()
    handed = [Path(run["argv"][0]).stem, *run["argv"][1:]]
    assert handed == seen["preview"]
    assert run["env"]["MOXI_LAUNCHER_REQUEST"] == "r1"
    if with_turns and typed.get("target") not in ("headless", "slot"):
        # The detached deliverer sends the first turn; let it finish inside the test.
        log = first.run_log("r1")
        wait_for(lambda: log.exists() and log.read_text().strip(), timeout=60)


def test_a_scratch_launch_works_in_a_dir_named_by_its_session_name(tmp_path):
    resolved = Resolved({"harness": "codex", "cwd": "", "scratch": True,
                         "target": "headless", "brief": "b", "name": "planner-1"})
    got = compose.build(Request(), resolved, modules=frozenset())
    where = str(common.scratch_root() / "planner-1")
    assert list(got.argv[3:9]) == [
        "-c", "check_for_update_on_startup=false",
        "-c", "model_auto_compact_token_limit=10000000", "-C", where]
    assert "--skip-git-repo-check" in got.argv and got.values["cwd"] == where
    # Only the path: the launch makes the folder.
    assert not common.scratch_dir("planner-1").exists()


def test_build_takes_the_resolvers_mode(monkeypatch):
    monkeypatch.setattr(compose, "host_script", lambda: "/env/bin/moxi-turns-codex-host")
    resolved = SimpleNamespace(values={"harness": "codex", "cwd": "/work"}, mode="host",
                               chosen=frozenset(), off_posture=True)
    got = compose.build(Request(session_id=None), resolved, modules=frozenset({"turns"}))
    assert got.mode == "host" and got.argv[0] == "/env/bin/moxi-turns-codex-host"
    assert got.values["off_posture"] is True and got.values["mode"] == "host"


# -- preview wired to the presets resolver ---------------------------------------------------


def write_presets(text: str) -> None:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


def test_preview_resolves_through_presets(tmp_path, monkeypatch):
    monkeypatch.setattr(compose, "installed", lambda: frozenset())
    monkeypatch.setattr(names, "now", lambda: NOW)
    write_presets(f"""
[defaults]
permission_mode = "acceptEdits"

[seat.lead]
harness = "claude"
cwd = {toml_string(tmp_path)}
model = "opus"
add_dir = [{toml_string(tmp_path)}]
""")
    request = presets.Request(seat="lead", typed={"effort": "high"})
    request = SimpleNamespace(**vars(request), request_id="r1", session_id=SID, actor="ann")
    got = api.preview(request)
    prompt_file = str(Layout("launcher").state_dir() / "runs" / "r1.prompt.md")
    assert list(got.argv) == [
        "claude", "--session-id", SID, "--append-system-prompt-file", prompt_file,
        "--model", "opus", "--effort", "high", "--add-dir", str(tmp_path),
        "--add-dir", str(scratch.place_of("r1")),
        "-n", f"20261108-1245-{tmp_path.name}-lead", "--permission-mode", "acceptEdits",
        "--settings", str(Layout("launcher").state_dir() / "runs" / "r1.settings.json")]
    assert "handoff dir:" in got.prompt_file.text      # the seat's name is its key
    assert got.values["mode"] == "interactive" and got.values["off_posture"] is False
    resolved = presets.resolve(request)
    named = replace(resolved, values={**resolved.values, "name": got.values["name"]})
    assert got.argv == compose.build(request, named, create=True).argv


def test_preview_of_a_scratch_codex_launch_names_the_scratch_dir():
    request = SimpleNamespace(**vars(presets.Request(
        typed={"harness": "codex", "scratch": True, "target": "headless", "brief": "b"})),
        request_id="r9", session_id=None, actor="ann")
    got = api.preview(request)
    assert got.values["name"] == "20261108-1245"
    assert str(common.scratch_root() / "20261108-1245") in got.argv
    assert not common.scratch_dir("20261108-1245").exists()


def test_preview_gives_the_resolvers_warnings_as_launch_does(tmp_path, monkeypatch,
                                                            no_turns):
    """An identity without comms is dropped with a warning from the resolver; `preview`
    carries it, as `launch` does, so the CLI shows it before anything runs."""
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "comms" and real(name))
    rig = Harness.on_path(tmp_path, monkeypatch)
    work = tmp_path / "work"
    work.mkdir()
    req = api.LaunchRequest(typed={"identity": "planner", "target": "headless",
                                   "brief": "b"}, cwd=str(work), request_id="r1",
                            session_id=SID, actor="ann")
    line = "identity planner is ignored: comms is not installed"
    shown = api.preview(req)
    assert line in shown.warnings
    monkeypatch.setattr("moxi_launcher.targets._spawn", lambda argv, **kw: 99)
    launched = api.launch(req)
    assert shown.warnings == launched.warnings
    assert rig.runs() == []


def test_a_preview_shows_the_limit_mark_it_stamps(tmp_path, monkeypatch):
    Harness.on_path(tmp_path, monkeypatch)
    monkeypatch.setattr("moxi_launcher.slots.links", lambda module: True)
    monkeypatch.setattr("moxi_launcher.catalog.slots_here", lambda: True)
    work = tmp_path / "work"
    work.mkdir()
    req = api.LaunchRequest(typed={"recycle_at_limit": "relaunch", "warn_at": "1.5x",
                                   "target": "slot"},
                            cwd=str(work), request_id="r1", session_id=SID, actor="ann")
    got = api.preview(req)
    assert got.env["MOXI_USAGE_CROSSING_AT"] == "1.5x"
    assert "limit_at" not in got.values


def test_a_preview_refuses_a_scratch_launch_set_to_recycle_itself(tmp_path, monkeypatch):
    Harness.on_path(tmp_path, monkeypatch)
    req = api.LaunchRequest(typed={"scratch": True, "recycle_at_limit": "relaunch"},
                            request_id="r1", session_id=SID, actor="ann")
    with pytest.raises(api.ScratchRecycle) as caught:
        api.preview(req)
    assert caught.value.code == "scratch-recycle" and caught.value.exit_code == 3
    assert caught.value.problem == "a scratch launch can't recycle itself"
    off = api.LaunchRequest(typed={"scratch": True, "recycle_at_limit": "off"},
                            request_id="r2", session_id=SID, actor="ann")
    assert api.preview(off).values["recycle_at_limit"] == "off"


def test_a_preview_of_a_scratch_holds_a_defaults_relaunch_off(tmp_path, monkeypatch):
    Harness.on_path(tmp_path, monkeypatch)
    write_presets('[defaults]\nrecycle_at_limit = "relaunch"\n'
                  '[seat.s]\nscratch = true\n[seat.r]\nscratch = true\n'
                  'recycle_at_limit = "relaunch"\n')
    typed = api.LaunchRequest(typed={"scratch": True}, request_id="r1", session_id=SID,
                              actor="ann")
    seat = api.LaunchRequest(seat="s", request_id="r2", session_id=SID, actor="ann")
    for req in (typed, seat):
        got = api.preview(req)
        assert got.values["recycle_at_limit"] == "off"
        assert presets.RELAUNCH_LEFT_OUT.format(
            problem="runs in its terminal, and only a slot launch is relaunched"
        ) in got.warnings
    with pytest.raises(api.ScratchRecycle):
        api.preview(api.LaunchRequest(seat="r", request_id="r3", session_id=SID,
                                      actor="ann"))
    with pytest.raises(api.ScratchRecycle):
        api.preview(api.LaunchRequest(typed={"scratch": True,
                                             "recycle_at_limit": "relaunch"},
                                      request_id="r4", session_id=SID, actor="ann"))


def test_a_preview_of_a_terminal_leaves_a_defaults_relaunch_out(tmp_path, monkeypatch):
    Harness.on_path(tmp_path, monkeypatch)
    write_presets('[defaults]\nrecycle_at_limit = "relaunch"\nwarn_at = "30%"\n')
    work = tmp_path / "work"
    work.mkdir()
    req = api.LaunchRequest(typed={"target": "terminal"}, cwd=str(work), request_id="r1",
                            session_id=SID, actor="ann")
    got = api.preview(req)
    assert got.values["recycle_at_limit"] == "off"
    assert got.values["warn_at"] == "30%"
    assert presets.RELAUNCH_LEFT_OUT.format(
        problem="runs in its terminal, and only a slot launch is relaunched") in got.warnings


def test_child_env_is_the_scrubbed_caller_with_the_launchs_stamps(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    req = api.LaunchRequest(typed={"target": "headless", "brief": "b"}, cwd=str(work),
                            request_id="r1", session_id=SID, actor="ann")
    composition = api.preview(req)
    caller = {"PATH": "/bin", "KEEP_ME": "1", "CLAUDECODE": "1"}
    env = api.child_env(req, composition, env=caller)
    assert env["KEEP_ME"] == "1" and env["PATH"] == "/bin" and "CLAUDECODE" not in env
    assert {k: env[k] for k in composition.env} == dict(composition.env)


def test_native_and_nested_children_inherit_the_launch_roots(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    main_profile = str(tmp_path / "profiles" / "main")
    second_profile = str(tmp_path / "profiles" / "second")
    main_usage = str(tmp_path / "usage" / "main")
    second_usage = str(tmp_path / "usage" / "second")
    # A Moxi home of its own: with none, the core reads this machine's accounts list.
    outside = {"CLAUDE_CONFIG_DIR": main_profile, "MOXI_USAGE_STATE_HOME": main_usage,
               "MOXI_HOME": str(tmp_path / "moxi")}
    outer = api.LaunchRequest(
        typed={"target": "headless", "brief": "b",
               "profile_dir": second_profile,
               "usage_state_home": second_usage},
        cwd=str(work), request_id="r1", session_id=SID, actor="ann")
    composition = api.preview(outer, env=outside)
    assert composition.values["profile_dir"] == second_profile
    assert composition.values["usage_state_home"] == second_usage
    native = api.child_env(outer, composition, env=outside)
    assert native["CLAUDE_CONFIG_DIR"] == second_profile
    assert native["MOXI_USAGE_STATE_HOME"] == second_usage

    nested = api.LaunchRequest(typed={"target": "headless", "brief": "nested"},
                               cwd=str(work), request_id="r2", session_id=SID,
                               actor="ann")
    nested_composition = api.preview(nested, env=native)
    nested_env = api.child_env(nested, nested_composition, env=native)
    assert nested_composition.values["profile_dir"] == ""
    assert nested_composition.values["usage_state_home"] == ""
    assert nested_env["CLAUDE_CONFIG_DIR"] == second_profile
    assert nested_env["MOXI_USAGE_STATE_HOME"] == second_usage


def test_settable_rows_name_every_row_a_request_may_leave_out():
    rows = api.settable_rows("claude")
    assert {"identity", "keep_warm", "tools", "mcp_config", "extra_flags"} <= set(rows)
    assert "session_id" not in rows and len(rows) == len(set(rows))
    req = api.LaunchRequest(typed={"target": "headless", "brief": "b"},
                            left_out=[r for r in rows
                                      if r not in ("harness", "target", "brief")])
    presets.layered(req)


def test_a_preview_shows_the_hash_of_the_skills_a_launch_keeps(tmp_path, monkeypatch,
                                                                 capsys):
    Harness.on_path(tmp_path, monkeypatch)
    claude_home = tmp_path / "claude-home"
    for name in ("kept", "dropped"):
        (claude_home / "skills" / name).mkdir(parents=True)
        (claude_home / "skills" / name / "SKILL.md").write_text("---\n---\n",
                                                                encoding="utf-8")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_home))
    work = tmp_path / "work"
    work.mkdir()
    req = api.LaunchRequest(typed={"skills": ["kept"]}, cwd=str(work), request_id="r1",
                            session_id=SID, actor="ann")
    got = api.preview(req)
    assert got.skills_hash is not None
    assert Path(got.settings_file.path).name == f"{got.skills_hash}.json"
    assert got.values["skills_hash"] == got.skills_hash
    assert cli.preview_json(got)["skills_hash"] == got.skills_hash
    monkeypatch.setattr(api, "preview", lambda request, **kw: got)
    assert cli.main(["preview"]) == 0
    assert f"skills kept: {got.skills_hash}" in capsys.readouterr().out.splitlines()
