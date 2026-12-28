"""Grok over ACP: what its `acp` mode takes, what it leaves out or refuses, and the
check of the files that would change its permission posture."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_launcher import api, catalog, compose, job, presets, recycle, store
from moxi_launcher.compose import Context, acp, common, plain
from moxi_launcher.presets import Request

from test_catalog import FakeHarness, expected_flags, help_text, matching
from test_presets import only, write

HOST = "/bin/moxi-turns-acp-host"
# An absolute path on every system.
WORK = str(Path(__file__).resolve().parent)


def over_acp(*, chosen=(), **typed):
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs", brief="hi",
                  chosen=frozenset(chosen), acp_host=HOST)
    return compose.compose({"harness": "grok", "cwd": WORK, "target": "acp", **typed},
                           ctx)


def test_an_acp_launch_runs_turns_host_with_its_cwd_and_its_start_text():
    got = over_acp(posture="go", instructions="keep it short")
    assert (got.mode, got.target) == ("acp", "acp")
    assert got.argv[:5] == (HOST, "--harness", "grok", "--cwd", WORK)
    assert got.argv[5] == "--instructions-file" and len(got.argv) == 7
    assert "start posture: go" in got.instructions_file.text
    assert "hi" in got.first


def test_an_acp_launch_keeps_the_sandbox_and_drops_inherited_trust():
    got = over_acp()
    assert got.unset_env == ("GROK_FOLDER_TRUST",)
    child = common.child_env({"GROK_SANDBOX": "strict", "GROK_FOLDER_TRUST": "0"}, got)
    assert child["GROK_SANDBOX"] == "strict"
    assert "GROK_FOLDER_TRUST" not in child


@pytest.mark.parametrize("row, value", [("sandbox_profile", "strict"), ("effort", "high")])
def test_a_row_the_mode_does_not_take_is_refused_or_shown_as_not_applied(row, value):
    with pytest.raises(catalog.NotTaken) as caught:
        over_acp(chosen=(row,), **{row: value})
    assert caught.value.row == row and "grok agent stdio" in str(caught.value)
    got = over_acp(**{row: value})
    assert row in got.not_applied and row in got.values["not_applied"]


def test_a_name_with_no_comms_wrapper_is_refused_and_never_dropped():
    # Grok's comms rows go to comms' ACP wrapper; without it the name is refused.
    with pytest.raises(acp.NotYet) as caught:
        over_acp(identity="ada")
    assert caught.value.row == "identity"


def test_no_other_target_picks_the_acp_mode():
    names = {t: plain.mode_of("grok", t).name for t in ("terminal", "slot", "headless")}
    assert names == {"terminal": "interactive", "slot": "interactive", "headless": "single"}


# -- the posture files --------------------------------------------------------------------


@pytest.fixture
def context(tmp_path, monkeypatch):
    """`compose.context` for an ACP launch, with a profile that reads one file."""
    asked = []
    reached = [None]

    def off_posture(cwd, env):
        asked.append((cwd, env["SAMPLE"]))
        path = Path(cwd) / ".claude" / "settings.json"
        mode = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        return f"{path} sets {mode}" if mode else None

    monkeypatch.setattr(presets, "acp_profile",
                        lambda _harness: SimpleNamespace(off_posture=off_posture,
                                                         reach=lambda *_a: reached[0]))
    monkeypatch.setattr(presets, "acp_command", lambda *_a: ("grok",))
    monkeypatch.setattr(presets, "acp_host", lambda: HOST)

    def make(**more):
        replay = more.pop("replay", None)
        return compose.context(
            {"harness": "grok", "cwd": str(tmp_path), "target": "acp", **more},
            request_id="r1", env={"SAMPLE": "s", "PATH": ""}, modules=frozenset(),
            replay=replay)

    def write(mode):
        path = tmp_path / ".claude" / "settings.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(mode), encoding="utf-8")
        return path

    return SimpleNamespace(make=make, write=write, asked=asked, cwd=str(tmp_path),
                           reached=reached)


def test_a_file_that_changes_the_posture_refuses_the_launch_and_is_named(context):
    context.make()
    assert context.asked == [(context.cwd, "s")]
    path = context.write("auto")
    with pytest.raises(presets.OffPostureFile) as caught:
        context.make()
    assert caught.value.code == "off-posture" and str(path) in caught.value.problem
    assert "--off-posture" in caught.value.hint


def test_off_posture_lets_it_on_and_a_resume_reads_the_files_again(context):
    context.write("auto")
    context.make(off_posture=True)
    with pytest.raises(presets.OffPostureFile):
        context.make(replay={"resume": True})


def test_the_host_is_told_of_off_posture_only_where_it_reads_files(context, monkeypatch):
    values = {"harness": "grok", "cwd": context.cwd, "target": "acp"}
    assert "--off-posture" not in compose.compose(values, context.make()).argv
    got = compose.compose(values, context.make(off_posture=True))
    assert got.argv[-1] == "--off-posture"
    monkeypatch.setattr(presets, "acp_profile", lambda _harness: object())
    assert "--off-posture" not in compose.compose(values, context.make(off_posture=True)).argv


def test_the_guards_that_miss_calls_are_named_in_the_launchs_warnings(context):
    values = {"harness": "grok", "cwd": context.cwd, "target": "acp"}
    assert "t.g misses reads" not in compose.compose(values, context.make()).warnings
    context.reached[0] = SimpleNamespace(refuse=None, said="t.g misses reads")
    assert "t.g misses reads" in compose.compose(values, context.make()).warnings


def test_a_setting_that_hides_calls_from_a_guard_refuses_even_off_posture(context):
    context.reached[0] = SimpleNamespace(refuse="t.g (a file allows Bash)", said=None)
    with pytest.raises(presets.GuardMissed) as caught:
        context.make(off_posture=True)
    assert caught.value.code == "guard-missed" and "t.g" in caught.value.problem
    context.make(target="terminal")


def test_another_target_or_a_profile_with_no_check_reads_no_file(context, monkeypatch):
    context.write("auto")
    context.make(target="terminal")
    assert context.asked == []
    monkeypatch.setattr(presets, "acp_profile", lambda _harness: object())
    context.make()


def test_turns_own_grok_profile_gives_the_check():
    profile = presets.acp_profile("grok")
    assert profile is not None and callable(profile.off_posture)
    # Grok's hook sees every call, so no guard misses one.
    assert profile.reach("/nowhere", {}) is None


# -- the permission mode --------------------------------------------------------------------

TAKEN = ("default", "auto", "bypassPermissions")
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"


def mode_of(argv):
    """The value the host's `--mode` is given, None for no `--mode`."""
    argv = list(argv)
    return argv[argv.index("--mode") + 1] if "--mode" in argv else None


@pytest.mark.parametrize("value", TAKEN)
def test_each_mode_value_chosen_is_given_to_the_host_as_its_mode(value):
    got = over_acp(chosen=("permission_mode",), permission_mode=value)
    assert mode_of(got.argv) == value
    assert "permission_mode" not in got.not_applied
    assert "--permission-mode" not in got.argv


@pytest.mark.parametrize("value", ["acceptEdits", "dontAsk", "plan"])
def test_a_mode_value_the_host_does_not_take_is_refused_chosen_and_left_out_unchosen(value):
    with pytest.raises(acp.NotCarried) as caught:
        over_acp(chosen=("permission_mode",), permission_mode=value)
    assert caught.value.row == "permission_mode"
    assert "default, auto, bypassPermissions" in str(caught.value)
    got = over_acp(permission_mode=value)
    assert mode_of(got.argv) is None and "permission_mode" in got.not_applied


def test_the_rows_own_default_unchosen_is_sent_as_no_mode_and_not_listed():
    got = over_acp(permission_mode="default")
    assert mode_of(got.argv) is None and "permission_mode" not in got.not_applied


@pytest.mark.parametrize("value", ["auto", "bypassPermissions"])
def test_a_mode_where_nothing_asks_unchosen_is_sent_only_with_off_posture(value):
    """A replay chooses no row: its stored mode goes again only where the launch carries
    `--off-posture`, which a fresh one needed for that mode."""
    got = over_acp(permission_mode=value)
    assert mode_of(got.argv) is None and "permission_mode" in got.not_applied
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs", brief="hi",
                  acp_host=HOST, acp_off_posture=True)
    got = compose.compose({"harness": "grok", "cwd": WORK, "target": "acp",
                           "permission_mode": value}, ctx)
    assert mode_of(got.argv) == value


def test_auto_says_that_grok_refuses_calls_without_asking_only_where_it_goes_to_the_host():
    line = acp.ACP_MODE_NOTES["grok", "permission_mode", "auto"]
    assert "without asking you" in line
    assert line in over_acp(chosen=("permission_mode",), permission_mode="auto").warnings
    for value in ("default", "bypassPermissions"):
        got = over_acp(chosen=("permission_mode",), permission_mode=value)
        assert line not in got.warnings
    # Left out of the launch, the mode isn't the one that runs.
    assert line not in over_acp(permission_mode="auto").warnings
    assert line not in over_acp().warnings


@pytest.mark.parametrize("target, flag", [
    ("terminal", "--permission-mode"), ("headless", "--permission-mode")])
def test_the_other_targets_spell_the_mode_as_they_did(target, flag):
    values = {"harness": "grok", "cwd": WORK, "target": target, "permission_mode": "plan"}
    if target == "headless":
        values["prompt"] = "hi"
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs", brief="hi",
                  chosen=frozenset({"permission_mode"}))
    argv = list(compose.compose(values, ctx).argv)
    assert argv[argv.index(flag) + 1] == "plan" and "--mode" not in argv


def test_the_help_check_of_grok_agent_does_not_expect_the_hosts_mode():
    helps = matching("grok")
    agent = ("grok", "agent", "--help")
    helps[agent] = help_text(expected_flags("grok", "agent") - {"--mode"}, "grok")
    result = catalog.diff("grok", read=FakeHarness(helps))
    assert result.clean, result
    by_name = {h.help.command: h for h in result.helps}
    assert "--mode" not in by_name[agent].removed


# -- the mode as the layers give it -------------------------------------------------------


@pytest.fixture
def grok_turns(monkeypatch):
    """turns' own Grok profile, with its host and command stood in, and a guard table
    with one call-step guard, so nothing but the profile decides the grant."""
    monkeypatch.setattr(presets, "acp_host", lambda: HOST)
    monkeypatch.setattr(presets, "acp_command", lambda _harness, _env=None: ("grok",))
    monkeypatch.setattr(presets, "_avail", lambda available: available or only("turns"))
    monkeypatch.setattr(presets, "_call_guards", lambda _harness, _env: SimpleNamespace(
        judging=("turns.shell",), asks_only=()))
    if presets.acp_profile("grok") is None:
        pytest.skip("turns is not installed beside the launcher")


def preset_text(mode=None, defaults=None):
    head = f'[defaults]\npermission_mode = "{defaults}"\n' if defaults else ""
    seat = '[seat.q]\nharness = "grok"\ntarget = "acp"\n'
    return head + seat + (f'permission_mode = "{mode}"\n' if mode else "")


def resolve(text, **request):
    found = presets.read(write(text))
    request.setdefault("cwd", WORK)
    request.setdefault("seat", "q")
    return presets.resolve(Request(**request), presets=found, available=only("turns"))


def built(got, request_id="r1"):
    return compose.build(SimpleNamespace(request_id=request_id, actor="ann"), got,
                         modules=frozenset({"turns"}))


@pytest.mark.parametrize("value", TAKEN)
def test_a_presets_mode_reaches_the_host(grok_turns, value):
    got = resolve(preset_text(value), off_posture=value != "default")
    assert mode_of(built(got).argv) == value


@pytest.mark.parametrize("value", ["auto", "bypassPermissions"])
def test_a_mode_where_nothing_asks_needs_off_posture_typed_or_from_a_preset(grok_turns,
                                                                           value):
    with pytest.raises(presets.OffPosture) as typed:
        resolve(preset_text(), typed={"permission_mode": value})
    assert typed.value.row == "permission_mode"
    with pytest.raises(presets.OffPosture) as preset:
        resolve(preset_text(value))
    assert preset.value.row == "permission_mode"
    # [defaults] holding the same value makes it no default over ACP.
    with pytest.raises(presets.OffPosture) as same:
        resolve(preset_text(value, defaults=value))
    assert "is off the default over ACP, 'default'" in same.value.problem
    assert "[defaults]" not in f"{same.value.problem} {same.value.hint}"
    for caught in (typed, preset):
        assert caught.value.hint == "launch with --off-posture to allow it"
        assert job.refused_detail(caught.value)["hint"] == job.ACP_OFF_POSTURE_HINT
    composed = built(resolve(preset_text(value, defaults=value), off_posture=True))
    assert mode_of(composed.argv) == value and "--off-posture" in composed.argv


@pytest.mark.parametrize("value", ["acceptEdits", "dontAsk", "plan"])
def test_a_value_the_host_does_not_take_is_told_the_ones_it_does(grok_turns, value):
    """Neither `--off-posture` nor `[defaults]` lets such a value run over ACP."""
    with pytest.raises(presets.OffPosture) as caught:
        resolve(preset_text(value))
    hint = caught.value.hint
    assert "default, auto, bypassPermissions" in hint
    assert "--off-posture" not in hint and "[defaults]" not in hint
    assert job.refused_detail(caught.value)["hint"] == hint


def test_another_target_is_still_told_of_the_defaults(grok_turns):
    with pytest.raises(presets.OffPosture) as caught:
        resolve(preset_text("auto"), typed={"target": "terminal"})
    assert caught.value.hint.endswith("or set it in [defaults]")
    assert job.refused_detail(caught.value)["hint"] == job.OFF_POSTURE_HINT


def test_the_page_names_no_defaults_for_a_file_that_changes_the_posture(context):
    context.write("auto")
    with pytest.raises(presets.OffPostureFile) as caught:
        context.make()
    assert job.refused_detail(caught.value)["hint"] == job.ACP_OFF_POSTURE_HINT


def test_a_clear_refused_for_background_work_says_its_list_may_not_have_been_read():
    refused = SimpleNamespace(KIND="refused", reason="busy-agents")
    got = recycle.verdict_of("clear", refused)
    assert (got.outcome, got.word) == ("blocked", "busy-agents")
    assert "the list of it couldn't be read" in got.detail


@pytest.mark.parametrize("value", ["auto", "bypassPermissions"])
def test_a_mode_from_defaults_alone_is_left_out_and_recorded(grok_turns, value):
    got = resolve(preset_text(defaults=value))
    composed = built(got)
    assert mode_of(composed.argv) is None
    assert "permission_mode" in composed.values["not_applied"]
    warned = resolve(preset_text(defaults=value), off_posture=True)
    assert any(f"permission_mode {value} from your saved defaults is not applied" in line
               for line in warned.warnings)
    assert warned.values["permission_mode"] == "default"
    assert mode_of(built(warned).argv) is None


def test_a_mode_where_nothing_asks_is_never_granted_for_grok(grok_turns):
    """Grok's guards can't be shown to see an @-attached file, so a preset's mode where
    nothing asks, unattended and with a call guard on, is refused with that reason, and
    no launch is composed with `--needs-guards`."""
    for value in ("auto", "bypassPermissions"):
        assert presets.no_ask_row("grok", {"target": "acp", "permission_mode": value}) \
            == "permission_mode"
        with pytest.raises(presets.OffPosture) as caught:
            resolve(preset_text(value))
        assert "attached without a tool call" in caught.value.problem
        assert "--off-posture" in caught.value.hint
        got = resolve(preset_text(value), off_posture=True)
        assert not got.needs_guards
        assert "--needs-guards" not in built(got).argv


def stored(values):
    conn = store.connect()
    try:
        return store.insert(conn, request_id="r1", by="ann", harness="grok", target="acp",
                            cwd=WORK, values={"harness": "grok", "target": "acp",
                                              "cwd": WORK, **values},
                            argv=[HOST, "--harness", "grok"], env={}, posture="",
                            session_id=SID).row
    finally:
        conn.close()


@pytest.mark.parametrize("kind", ["resume_of", "relaunch_of"])
@pytest.mark.parametrize("value", ["auto", "bypassPermissions"])
def test_a_resume_or_relaunch_keeps_the_mode(grok_turns, kind, value):
    resolved = resolve(preset_text(value), off_posture=True)
    row = stored(dict(resolved.values_json()))
    request = api.ReplayRequest(row, request_id="r2", session_id=SID, actor="ann",
                                **{kind: "r1"})
    composed = compose.build(request, api._replayed(request),  # noqa: SLF001
                             modules=frozenset({"turns"}))
    assert mode_of(composed.argv) == value and "--off-posture" in composed.argv
    said = acp.ACP_MODE_NOTES["grok", "permission_mode", "auto"] in composed.warnings
    assert said is (value == "auto")
