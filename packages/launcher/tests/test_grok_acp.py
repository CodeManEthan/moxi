"""Grok over ACP: what its `acp` mode takes, what it leaves out or refuses, and the
check of the files that would change its permission posture."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_launcher import catalog, compose, presets
from moxi_launcher.compose import Context, acp, common, plain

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


def test_the_persons_sandbox_stays_in_an_acp_launch():
    got = over_acp()
    assert got.unset_env == ()
    assert common.child_env({"GROK_SANDBOX": "strict"}, got)["GROK_SANDBOX"] == "strict"


@pytest.mark.parametrize("row, value", [
    ("permission_mode", "bypassPermissions"), ("sandbox_profile", "strict"),
    ("add_dir", ["/other"]), ("effort", "high")])
def test_a_row_the_mode_does_not_take_is_refused_or_shown_as_not_applied(row, value):
    with pytest.raises(catalog.NotTaken) as caught:
        over_acp(chosen=(row,), **{row: value})
    assert caught.value.row == row and "grok agent stdio" in str(caught.value)
    got = over_acp(**{row: value})
    assert row in got.not_applied and row in got.values["not_applied"]


@pytest.mark.parametrize("row, value", [
    ("identity", "ada"), ("scope", "team"), ("director", ["bob"])])
def test_a_row_grok_carries_nowhere_is_refused_and_never_dropped(row, value):
    with pytest.raises(acp.NotCarried) as caught:
        over_acp(**{row: value})
    assert caught.value.row == row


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
