"""A parsed fleet lead launch carries the lead's text once, on the channel it can use."""

from __future__ import annotations

from importlib import import_module
from types import SimpleNamespace

import pytest
from moxi import modules

from launcher_fake_harness import Harness
from moxi_launcher import api, catalog, presets, start_count, store
from moxi_launcher.catalog import NeedsModule

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
LEAD_ENV = "MOXI_FLEET_LEAD"
OWN = "Read the team's notes first."


@pytest.fixture
def rig(tmp_path, monkeypatch):
    Harness.on_path(tmp_path, monkeypatch)
    monkeypatch.setattr(presets, "codex_host", lambda: "codex-host")
    monkeypatch.setattr(presets, "opencode_host", lambda: "opencode-host")
    monkeypatch.setattr(presets, "acp_host", lambda: "acp-host")
    monkeypatch.setattr(presets, "acp_command", lambda harness, env=None: ("agent-acp",))
    return tmp_path


@pytest.fixture
def fleet():
    return modules.load("fleet", interface=2).api


def request_for(work, harness, *flags, lead=True):
    words = ["--harness", harness, "--brief", "Go.", *flags]
    if lead:
        words.append("--lead-fleet")
    parsed = catalog.parse(words, harness, off_posture=True)
    return api.LaunchRequest(typed=parsed.values, extra=parsed.extra, cwd=str(work),
                             session_id=SID if harness == "claude" else None,
                             request_id="r1", actor="ann", from_cli=True, off_posture=True)


def run_text(launch):
    run_file = launch.instructions_file or launch.prompt_file
    return run_file.text if run_file else ""


def test_the_row_is_a_bool_off_by_default_needing_turns_and_fleet_and_dropped_by_a_fork():
    row = catalog.launcher()["lead_fleet"]
    assert row.default is False and row.required == ("turns", "fleet")
    assert row.fork == "drop"


def test_the_flag_is_refused_without_fleet():
    available = lambda module: module != "fleet"  # noqa: E731 -- the parser's module lookup
    with pytest.raises(NeedsModule, match="fleet"):
        catalog.parse(["--lead-fleet"], "claude", available=available)
    assert "lead_fleet" not in catalog.offered("claude", available)


@pytest.mark.parametrize(("harness", "target", "mode"), [
    ("claude", "terminal", "interactive"),
    ("pi", "terminal", "interactive"),
    ("opencode", "terminal", "host"),
    ("copilot", "acp", "acp"),
])
def test_the_whole_lead_text_goes_between_identity_and_own_instructions(
        rig, fleet, harness, target, mode):
    instructions = rig / "seat.md"
    instructions.write_text(OWN, encoding="utf-8")
    request = request_for(rig, harness, "--target", target,
                          "--instructions-file", str(instructions))
    launch = api.preview(request)
    assert launch.mode == mode
    assert launch.values["lead_fleet"] is True
    assert launch.env[LEAD_ENV] == fleet.LEAD_IN_INSTRUCTIONS

    text = run_text(launch)
    fleet_text = fleet.instructions()
    assert text.count(fleet_text) == 1
    before, after = text.split(fleet_text)
    assert str(rig) in before
    assert after.startswith(f"\n\n{OWN}")

    turns = modules.load("turns", interface=start_count.TURNS_INTERFACE).api
    preview = start_count.preview_request(turns, request, launch)
    event = SimpleNamespace(env=preview.env)
    [listener_entry] = modules.extensions("moxi.turns.listeners", module="fleet")
    [((event_name,), target, options)] = listener_entry.load().LISTENERS
    assert event_name == "start"
    assert options == {"listed_only": True}
    module_name, handler_name = target.split(":")
    answer = getattr(import_module(module_name), handler_name)
    [preview_entry] = modules.extensions("moxi.turns.start_previews", module="fleet")
    preview_fleet = preview_entry.load()

    assert answer(event) is None
    assert preview_fleet(preview) is None
    event.env = {LEAD_ENV: "1"}
    said = answer(event)
    assert isinstance(said, turns.PartedText)
    assert said.text == fleet.text(event.env)
    [part] = preview_fleet(turns.PreviewRequest(harness, str(rig), env=event.env))
    assert part.text == fleet.text(event.env)


@pytest.mark.parametrize("named", [False, True])
def test_codex_under_turns_host_carries_the_whole_text_in_the_hosts_file(
        rig, fleet, named, monkeypatch):
    """The lead's text goes first in the file the host reads as the thread's developer
    instructions, with or without a comms name, and fleet's start row says nothing."""
    monkeypatch.setattr(api, "_identity_taken", lambda name, scope, replacing=None: None)
    name = ("--identity", "lead") if named else ()
    launch = api.preview(request_for(rig, "codex", "--instructions", OWN, *name))
    assert launch.mode == "host"
    assert launch.env[LEAD_ENV] == fleet.LEAD_IN_INSTRUCTIONS
    assert launch.instructions_file.text == f"{fleet.instructions()}\n\n{OWN}\n"
    assert launch.argv[launch.argv.index("--instructions-file") + 1] == \
        launch.instructions_file.path
    assert ("comms" in launch.argv) is named
    assert not [warning for warning in launch.warnings if "fleet" in warning]


def test_a_codex_lead_with_no_instructions_of_its_own_gets_fleets_text_alone(rig, fleet):
    launch = api.preview(request_for(rig, "codex"))
    assert launch.env[LEAD_ENV] == fleet.LEAD_IN_INSTRUCTIONS
    assert launch.instructions_file.text == f"{fleet.instructions()}\n"


def test_a_named_codex_lead_whose_comms_takes_no_file_keeps_the_start_row(
        rig, fleet, monkeypatch):
    def unexpected(_env):
        pytest.fail("fleet's start row delivers where comms' wrapper takes no file")

    monkeypatch.setattr(api, "_identity_taken", lambda name, scope, replacing=None: None)
    monkeypatch.setattr(presets, "comms_codex_instructions", lambda: False)
    monkeypatch.setattr(fleet, "instructions", unexpected)
    launch = api.preview(request_for(rig, "codex", "--identity", "lead"))
    assert launch.mode == "host"
    assert launch.env[LEAD_ENV] == "1"
    assert launch.instructions_file is None and "--instructions-file" not in launch.argv
    assert launch.launch_start.seat_text == ""
    assert not [warning for warning in launch.warnings if "fleet" in warning]


def test_thirty_more_module_lines_reach_a_codex_lead_whole_and_are_counted_once(
        rig, fleet, real_start_count, monkeypatch):
    names = [f"sample-{i:02}" for i in range(30)]
    install_modules(monkeypatch, names)
    request = request_for(rig, "codex")
    launch = api.preview(request)
    text = launch.instructions_file.text
    assert text.count(fleet.instructions()) == 1
    for name in names:
        assert f"- {name}: Description of {name}." in text.splitlines()
    cost, problem = api.start_count(request, launch).counted()
    assert problem is None
    [counted] = [row for row in cost.rows if row.name == "launcher" and row.route == "launch"]
    assert not counted.is_cut
    assert counted.chars == counted.uncut_chars == len(text)
    assert not [row for row in cost.rows if row.name == "fleet" and row.chars]


@pytest.mark.parametrize(("harness", "target", "mode"), [
    ("codex", "headless", "exec"),
    ("codex", "terminal", "interactive"),
    ("opencode", "terminal", "interactive"),
])
def test_a_launch_with_no_channel_warns_and_keeps_the_start_stamp(
        rig, harness, target, mode, monkeypatch):
    monkeypatch.setattr(presets, "codex_host", lambda: None)
    monkeypatch.setattr(presets, "opencode_host", lambda: None)
    launch = api.preview(request_for(rig, harness, "--target", target))
    assert launch.mode == mode
    assert launch.env[LEAD_ENV] == "1"
    assert launch.launch_start.seat_text == ""
    [warning] = [warning for warning in launch.warnings if "fleet lead" in warning]
    assert "moxi fleet show" in warning


@pytest.mark.parametrize("failure", ["raises", "empty", "blank", "older fleet"])
def test_fleet_without_instructions_warns_and_falls_back(rig, fleet, failure, monkeypatch):
    if failure == "older fleet":
        load = modules.load

        def older(name, *, interface=None):
            if name == "fleet" and interface == 2:
                return modules.Found(name="fleet", state=modules.BROKEN, interfaces={1})
            return load(name, interface=interface)

        monkeypatch.setattr(modules, "load", older)
    else:
        def instructions(_env):
            if failure == "raises":
                raise RuntimeError("fleet read failed")
            return " " if failure == "blank" else ""

        monkeypatch.setattr(fleet, "instructions", instructions)

    launch = api.preview(request_for(rig, "claude", "--instructions", OWN))
    assert launch.env[LEAD_ENV] == "1"
    assert OWN in run_text(launch)
    assert fleet.text() not in run_text(launch)
    [warning] = [warning for warning in launch.warnings if "fleet" in warning]
    assert "use fleet's start row" in warning


def install_modules(monkeypatch, names):
    installed, announced = modules.installed, modules.announced
    entries = [modules.Entry(name, f"moxi-{name}", "1", f"moxi_{name}.module")
               for name in names]
    monkeypatch.setattr(modules, "installed", lambda: [*installed(), *entries])
    monkeypatch.setattr(modules, "announced", lambda name: modules.Found(
        name=name, state=modules.PRESENT, summary=f"Description of {name}.")
        if name in names else announced(name))


def test_relaunch_and_resume_read_new_modules(rig, fleet, monkeypatch):
    request = request_for(rig, "claude")
    original = api.preview(request)
    assert "new-tool" not in run_text(original)
    conn = store.connect()
    try:
        store.insert(conn, request_id="r1", by="ann", harness="claude", target="terminal",
                     cwd=str(rig), values=original.values, argv=original.argv,
                     env=original.env, posture="", session_id=SID)
        row = store.get(conn, "r1")
    finally:
        conn.close()
    install_modules(monkeypatch, ["new-tool"])
    handoff = rig / "handoff.md"
    handoff.write_text("Continue.", encoding="utf-8")
    relaunch = api.preview(api.ReplayRequest(row, relaunch_of="r1", handoff=str(handoff)))
    resume = api.preview(api.ReplayRequest(row, resume_of="r1", session_id=SID))
    for launch in (relaunch, resume):
        assert launch.env[LEAD_ENV] == fleet.LEAD_IN_INSTRUCTIONS
        assert run_text(launch).count(fleet.instructions()) == 1
        assert "- new-tool: Description of new-tool." in run_text(launch)


def test_the_start_count_keeps_thirty_more_module_lines_whole_and_once(
        rig, fleet, real_start_count, monkeypatch):
    names = [f"sample-{i:02}" for i in range(30)]
    install_modules(monkeypatch, names)
    request = request_for(rig, "claude")
    launch = api.preview(request)
    text = run_text(launch)
    assert text.count(fleet.instructions()) == 1
    for name in names:
        assert f"- {name}: Description of {name}." in text.splitlines()

    cost, problem = api.start_count(request, launch).counted()
    assert problem is None
    [counted] = [row for row in cost.rows if row.name == "launcher" and row.route == "launch"]
    assert not counted.is_cut
    assert counted.chars == counted.uncut_chars == len(text)
    assert not [row for row in cost.rows if row.name == "fleet" and row.chars]


def test_switching_the_start_row_off_still_carries_the_instructions(rig, fleet):
    request = request_for(rig, "claude", "--start-text-off", "fleet")
    launch = api.preview(request)
    assert launch.env[LEAD_ENV] == fleet.LEAD_IN_INSTRUCTIONS
    assert fleet.instructions() in run_text(launch)


def test_a_launch_without_the_row_and_a_fork_leave_out_fleet(rig):
    ordinary = api.preview(request_for(rig, "claude", lead=False))
    assert LEAD_ENV not in ordinary.env
    lead = api.preview(request_for(rig, "claude"))
    assert catalog.forked("claude", lead.values)["lead_fleet"] is False


@pytest.mark.parametrize("harness", ["antigravity", "grok", "muse"])
def test_harnesses_that_do_not_offer_the_row_refuse_it(rig, harness):
    with pytest.raises(NeedsModule, match="lead.fleet"):
        request_for(rig, harness)
