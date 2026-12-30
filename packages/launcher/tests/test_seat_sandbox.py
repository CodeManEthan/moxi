"""A sandboxed memory snapshot seat's launch checks: the version, the settings loaded and
the probe turn, run after memory makes the run and before the seat starts."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_launcher import listeners, memory_seat, seat_sandbox
from moxi_launcher.compose import common


@pytest.fixture
def seat(tmp_path):
    """A run as memory makes a sandboxed one: its canary, state/ and clone."""
    run = tmp_path / "data" / "snapshots" / "s1" / "runs" / "r1"
    work = run / "work"
    (run / "state").mkdir(parents=True)
    (work / ".claude").mkdir(parents=True)
    (run / "canary").write_text("token\n")
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    rules = SimpleNamespace(
        run_dir=str(run), canary=str(run / "canary"),
        hidden=(str(tmp_path / "data"), str(run / "canary")),
        read_only=(str(run.parent.parent / "cache"),),
        read_write=(str(run / "state"), str(work)), transcripts=(),
        settings_dirs=(str(work / ".claude"),), missing=())
    recorded: list[tuple[str, str, str]] = []

    class Refused(Exception):
        what = "no rules"

    api = SimpleNamespace(
        sandbox_rules=lambda run_dir: rules, SnapshotRefused=Refused,
        record_sandbox_launch=lambda run_dir, *, harness, version: recorded.append(
            (run_dir, harness, version)))
    settings = common.SettingsFile(str(tmp_path / "runs" / "r1.settings.json"),
                                   json.dumps({"model": "x"}))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    # Windows finds a program on PATH only by an extension it knows.
    binary = bin_dir / ("claude.exe" if sys.platform == "win32" else "claude")
    binary.write_text("#!/bin/sh\n")
    binary.chmod(0o755)
    env = {"PATH": str(bin_dir), "HOME": str(home), "CLAUDE_CONFIG_DIR": str(home / ".claude"),
           listeners.REQUEST_ENV: "req-1", "DISABLE_UPDATES": "1"}
    return SimpleNamespace(run=run, work=work, rules=rules, api=api, recorded=recorded,
                           settings=settings, env=env, binary=str(binary), home=home)


class Fake:
    """The harness's two calls: `--version`, and the probe turn, which writes its line as
    the probe command would."""

    def __init__(self, run: Path, *, version="2.1.356 (Claude Code)", stderr="",
                 line: dict | None = None, write=True, stale=False):
        self.run, self.version, self.stderr = run, version, stderr
        self.line = {"canary": "refused", "run_written": True, "run_read": True,
                     **(line or {})}
        self.write, self.stale = write, stale
        self.calls: list[tuple[list[str], dict]] = []

    def __call__(self, argv, **kwargs):
        self.calls.append((list(argv), kwargs))
        if argv[1] == "--version":
            return subprocess.CompletedProcess(argv, 0, self.version, "")
        if self.write:
            line = {"kind": "launch", "launch": self.run.name,
                    "at": time.time() - (3600 if self.stale else 0), **self.line}
            with open(self.run / "state" / "sandbox-signs.jsonl", "a") as fh:
                fh.write(json.dumps(line) + "\n")
        return subprocess.CompletedProcess(argv, 0, "done", self.stderr)


def run_check(seat, fake, monkeypatch, argv=("claude", "--model", "opus")):
    monkeypatch.setattr(seat_sandbox, "_run", fake)
    return seat_sandbox.check(seat.api, str(seat.run), seat_dir=str(seat.work),
                              settings=seat.settings, argv=list(argv), env=seat.env)


def refusal(seat, fake, monkeypatch, **kw) -> str:
    with pytest.raises(common.SandboxRefused) as exc:
        run_check(seat, fake, monkeypatch, **kw)
    assert exc.value.row == "memory_snapshot_sandboxed"
    return exc.value.problem


# -- all three pass -----------------------------------------------------------------------

def test_a_seat_that_passes_gets_its_block_its_version_noted_and_one_probe(
        seat, monkeypatch):
    fake = Fake(seat.run)
    assert run_check(seat, fake, monkeypatch) == "2.1.356"
    assert seat.recorded == [(str(seat.run), "claude", "2.1.356")]
    written = json.loads(Path(seat.settings.path).read_text())
    assert written["model"] == "x"
    block = written["sandbox"]
    assert block["enabled"] and block["failIfUnavailable"]
    assert block["allowUnsandboxedCommands"] is False
    assert str(seat.work / ".claude") in block["filesystem"]["denyWrite"]
    assert (seat.work / ".claude").is_dir()
    probe_argv, kwargs = fake.calls[1]
    assert os.path.normcase(probe_argv[0]) == os.path.normcase(seat.binary)
    assert probe_argv[1:3] == ["-p", seat_sandbox.PROBE_PROMPT]
    assert probe_argv[probe_argv.index("--settings") + 1] == seat.settings.path
    assert probe_argv[probe_argv.index("--allowedTools") + 1] == (
        "Bash(moxi memory snapshot probe)")
    assert "--strict-mcp-config" in probe_argv and "--session-id" not in probe_argv
    assert probe_argv[probe_argv.index("--model") + 1] == "opus"
    assert kwargs["cwd"] == str(seat.work)
    assert listeners.REQUEST_ENV not in kwargs["env"]
    assert kwargs["env"]["DISABLE_UPDATES"] == "1"


def test_a_seat_below_the_clone_root_has_its_own_settings_place_denied(
        seat, monkeypatch):
    below = seat.work / "pkg"
    below.mkdir()
    monkeypatch.setattr(seat_sandbox, "_run", Fake(seat.run))
    seat_sandbox.check(seat.api, str(seat.run), seat_dir=str(below), settings=seat.settings,
                       argv=[], env=seat.env)
    deny = json.loads(Path(seat.settings.path).read_text())["sandbox"]["filesystem"][
        "denyWrite"]
    assert str(below / ".claude") in deny and str(seat.work / ".claude") in deny
    assert (below / ".claude").is_dir()


# -- the version --------------------------------------------------------------------------

@pytest.mark.parametrize(("printed", "words"), [
    ("2.1.322 (Claude Code)", "older than 2.1.323"),
    ("Claude Code", "no version"),
])
def test_an_old_or_unreadable_version_refuses_before_the_probe(
        seat, monkeypatch, printed, words):
    fake = Fake(seat.run, version=printed)
    assert words in refusal(seat, fake, monkeypatch)
    assert len(fake.calls) == 1 and not seat.recorded


def test_no_binary_on_the_path_refuses(seat, monkeypatch):
    seat.env["PATH"] = str(seat.home)
    assert "not on the launch's PATH" in refusal(seat, Fake(seat.run), monkeypatch)


# -- the settings loaded ------------------------------------------------------------------

def test_a_settings_source_that_widens_the_reach_refuses_before_any_run(seat, monkeypatch):
    (seat.work / ".claude" / "settings.json").write_text(
        json.dumps({"sandbox": {"excludedCommands": ["git"]}}))
    fake = Fake(seat.run)
    problem = refusal(seat, fake, monkeypatch)
    assert "excludedCommands" in problem and "settings.json" in problem
    assert fake.calls == []


def test_an_added_dir_that_reaches_a_hidden_place_refuses(seat, monkeypatch):
    hidden = seat.rules.hidden[0]
    problem = refusal(seat, Fake(seat.run), monkeypatch,
                      argv=["claude", "--add-dir", str(seat.work), hidden])
    assert f"--add-dir {hidden}" in problem


def test_the_settings_report_of_the_probe_turn_refuses(seat, monkeypatch):
    stderr = ("These settings did not load:\n"
              "  - /x/.claude/settings.json: invalid JSON\n")
    problem = refusal(seat, Fake(seat.run, stderr=stderr), monkeypatch)
    assert "did not load" in problem and "invalid JSON" in problem


def test_other_stderr_is_not_a_report():
    assert seat_sandbox.report_lines("warming up\nAll set\n") == []
    lines = seat_sandbox.report_lines("note\nThese settings entries were skipped:\n"
                                      "  - permissions.allow[0]\nbye\n")
    assert lines == ["These settings entries were skipped:", "- permissions.allow[0]"]


# -- the probe turn ------------------------------------------------------------------------

@pytest.mark.parametrize(("fake_kw", "words"), [
    ({"write": False}, "wrote no line"),
    ({"stale": True}, "wrote no line"),
    ({"line": {"canary": "read"}}, "the canary was read"),
    ({"line": {"run_written": False}}, "could not be written"),
    ({"line": {"run_read": False}}, "could not be read back"),
])
def test_a_probe_line_missing_or_failed_refuses(seat, monkeypatch, fake_kw, words):
    assert words in refusal(seat, Fake(seat.run, **fake_kw), monkeypatch)


def test_a_probe_that_cant_tell_the_clone_refuses_quoting_its_sentence(seat, monkeypatch):
    sentence = ("the seat's clone can't be told: this command's working folder, `/x`, lies "
                "in no run's `work/`")
    problem = refusal(seat, Fake(seat.run, line={"refused": sentence}), monkeypatch)
    assert f"the probe refused: {sentence}" in problem


def test_the_settings_report_headings_of_the_minimum_version_are_read():
    # As Claude Code 2.1.323, the harness table's minimum, prints them in a -p run.
    stderr = ("These settings files did not load, so nothing in them is in effect, "
              "including hooks and permission rules. Each loads again once the problem "
              "listed for it is fixed:\n"
              "  /h/cfg/settings.json (permissions.defaultMode): Invalid value.\n"
              "These settings entries were skipped; the rest of each file is in effect:\n"
              "  /h/cfg/settings.json (permissions.allow): Invalid permission rule\n"
              "Fix each problem listed, then start Claude Code again.\n")
    lines = seat_sandbox.report_lines(stderr)
    assert len(lines) == 4
    assert lines[1].startswith("/h/cfg/settings.json (permissions.defaultMode)")
    assert lines[3].startswith("/h/cfg/settings.json (permissions.allow)")


def test_another_runs_line_is_not_this_probes(seat, monkeypatch):
    fake = Fake(seat.run)
    fake.run = seat.run.parent / "r2"
    (fake.run / "state").mkdir(parents=True)
    assert "wrote no line" in refusal(seat, fake, monkeypatch)


@pytest.mark.parametrize("canary", ["missing", "empty"])
def test_a_refused_canary_counts_only_when_it_is_there_seen_from_outside(
        seat, monkeypatch, canary):
    path = Path(seat.rules.canary)
    if canary == "missing":
        path.unlink()
    else:
        path.write_text("")
    assert "proves nothing" in refusal(seat, Fake(seat.run), monkeypatch)


def test_a_probe_turn_that_runs_out_of_time_refuses_with_no_line(seat, monkeypatch):
    def slow(argv, **kwargs):
        if argv[1] == "--version":
            return subprocess.CompletedProcess(argv, 0, "2.1.400", "")
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"], stderr=b"")

    monkeypatch.setattr(seat_sandbox, "_run", slow)
    with pytest.raises(common.SandboxRefused) as exc:
        seat_sandbox.check(seat.api, str(seat.run), seat_dir=str(seat.work),
                           settings=seat.settings, argv=[], env=seat.env)
    assert "within 120 s" in exc.value.problem


# -- the flags ----------------------------------------------------------------------------

def test_the_values_of_a_flag():
    argv = ["claude", "hello", "--add-dir", "/a", "/b", "--model", "m", "--add-dir=/c",
            "--verbose"]
    assert seat_sandbox.values_of(argv, "--add-dir") == ["/a", "/b", "/c"]
    assert seat_sandbox.values_of(argv, "--model") == ["m"]
    assert seat_sandbox.values_of(["claude", "--model", "m", "prompt"], "--model") == ["m"]


# -- in the launch ------------------------------------------------------------------------

def test_a_failed_check_releases_the_run_and_fails_the_row(seat, monkeypatch):
    released = []
    made = SimpleNamespace(run_dir=seat.run, release=lambda: released.append(True))
    run = SimpleNamespace(made=made, release=lambda: released.append(True))
    monkeypatch.setattr(memory_seat, "make_run", lambda *a, **k: run)
    monkeypatch.setattr(memory_seat, "memory_api", lambda: seat.api)
    monkeypatch.setattr(seat_sandbox, "_run", Fake(seat.run, version="2.0.1"))
    failed_with = []
    from moxi_launcher import targets

    monkeypatch.setattr(targets, "fail", lambda conn, rid, code, why: failed_with.append(
        (rid, code, why)) or "failed")
    seat_row = memory_seat.Seat(name="s1", snapshot="s1", work_dir=str(seat.work),
                                seat_dir=str(seat.work), run_dir=str(seat.run),
                                sandboxed=True)
    composition = SimpleNamespace(seat=seat_row, settings_file=seat.settings,
                                  argv=["claude"])
    got = memory_seat.start_run(composition, None, "r1", env={}, launch_env=seat.env)
    assert got == (None, "failed") and released == [True]
    assert failed_with[0][1] == targets.SPAWN_FAILED
    assert "older than" in failed_with[0][2]
