"""The CLI: each verb parses, calls the library function it stands for, and exits with
the code its outcome or refusal carries."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import exit as codes
from moxi import modules, proc
from moxi import store as core_store
from moxi.config import ConfigError
from moxi_dev.testing import short_dir, time_settings

import launcher_fake_turns as fake_turns
from launcher_fake_harness import Harness
from launcher_rooted import rooted
from moxi_dev.testing import toml_string
from moxi_launcher import (api, catalog, cli, first, handoffs, presets, scratch, slots, store,
                           targets)
from moxi_launcher.compose import common

BRIEF = "Read the design and start the build."
WORK = rooted("/work")
WORK_WEB = rooted("/work/web")
ADD_A, ADD_B = rooted("/a"), rooted("/b")


@pytest.fixture
def work(tmp_path, monkeypatch) -> Path:
    """A directory to launch from, the process's own."""
    path = tmp_path / "work"
    path.mkdir()
    monkeypatch.chdir(path)
    return path


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    """The installed turns hidden in every test here: a test that wants turns fakes it on
    the launcher's seam."""
    fake_turns.hide(monkeypatch)


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


@pytest.fixture
def short_home(monkeypatch) -> Iterator[Path]:
    """The launcher's home in a short folder. A headless launch makes its scratch folder in
    the launcher's cache, which on Windows is in the test's profile under `tmp_path`; with a
    long temp folder that path passes Windows' 260-character limit."""
    with short_dir() as home:
        monkeypatch.setenv("MOXI_LAUNCHER_HOME", str(home))
        yield home


@pytest.fixture
def no_projects(monkeypatch):
    """projects not installed, whatever this environment holds."""
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "projects" and real(name))


@pytest.fixture
def no_comms(monkeypatch):
    """comms not installed, whatever this environment holds."""
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "comms" and real(name))


@pytest.fixture
def no_notes(monkeypatch):
    """notes not installed, whatever this environment holds: handoffs go in the
    launcher's own folder."""
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))


@pytest.fixture
def no_slots(monkeypatch):
    """slots not installed, whatever this environment holds."""
    monkeypatch.delenv(slots.SLOTS_ENV, raising=False)
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "slots" and real(name))


def write_presets(text: str) -> None:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


def rows() -> list[store.LaunchRow]:
    if not store.path().exists():
        return []
    conn = store.connect(create=False)
    try:
        return store.log(conn)
    finally:
        conn.close()


def run(argv, capsys) -> tuple[int, str, str]:
    code = cli.main(argv)
    seen = capsys.readouterr()
    return code, seen.out, seen.err


# -- parsing --------------------------------------------------------------------------------

PARSES = [
    (["run"], {"verb": "run", "seat": None, "project_preset": None, "rest": []}),
    (["run", "--seat", "planner"], {"seat": "planner"}),
    (["run", "--project-preset", "moxi", "--off-posture"],
     {"project_preset": "moxi", "off_posture": True}),
    (["run", "--model", "opus", "--seat", "planner", "--", "--verbose"],
     {"seat": "planner", "rest": ["--model", "opus", "--", "--verbose"]}),
    # Nothing is abbreviated: --project is the catalog's row, kept for it in rest.
    (["run", "--project", "moxi"], {"project_preset": None, "rest": ["--project", "moxi"]}),
    (["preview", "--off", "--seat", "s"], {"off_posture": False, "rest": ["--off"]}),
    (["preview", "--seat", "planner", "--json"], {"verb": "preview", "json": True}),
    (["run", "--leave-out", "model", "--model", "x", "--leave-out", "effort"],
     {"leave_out": ["model", "effort"], "rest": ["--model", "x"]}),
    (["preview", "--leave-out", "add_dir"], {"leave_out": ["add_dir"]}),
    (["log"], {"verb": "log", "limit": None, "before": None, "json": False}),
    (["log", "--limit", "5", "--before", "2026-10-30T00:00:00Z", "--json"],
     {"limit": 5, "before": "2026-10-30T00:00:00Z", "json": True}),
    (["presets"], {"verb": "presets", "action": "list", "name": None}),
    (["presets", "show", "planner"], {"action": "show", "name": "planner"}),
    (["presets", "check", "--json"], {"action": "check", "json": True}),
    (["presets", "--project", "moxi"], {"action": "list", "project": "moxi"}),
    (["presets", "set", "seat", "planner", "model=opus",
      f"add_dir={json.dumps([ADD_A])}", "--unset",
      "brief", "--json"],
     {"action": "set", "kind": "seat", "name": "planner",
      "rows": ["model=opus", f"add_dir={json.dumps([ADD_A])}"],
      "unset": ["brief"], "json": True}),
    (["presets", "set", "project", "web", "--unset", "a", "--unset", "b"],
     {"kind": "project", "name": "web", "rows": [], "unset": ["a", "b"]}),
    (["presets", "set", "seat", "x", "extra_flags=[\"--verbose=a=b\"]"],
     {"rows": ['extra_flags=["--verbose=a=b"]']}),
    (["presets", "remove", "project", "web"],
     {"action": "remove", "kind": "project", "name": "web", "rows": []}),
    (["catalog"], {"verb": "catalog", "harness": None, "json": False}),
    (["catalog", "codex", "--json"], {"harness": "codex", "json": True}),
    (["handoff", "dir"], {"verb": "handoff", "what": "dir"}),
    (["handoff", "take"], {"verb": "handoff", "what": "take", "file": None, "key": None}),
    (["handoff", "take", "h.md", "--key", "lead", "--json"],
     {"what": "take", "file": "h.md", "key": "lead", "json": True}),
    (["handoffs", "--key", "planner"], {"verb": "handoffs", "key": "planner"}),
    (["deliver", "r-1", "--pid", "4242"],
     {"verb": "deliver", "request_id": "r-1", "pid": 4242}),
    (["queue", "release", "--room", "neon"],
     {"verb": "queue", "action": "release", "job": None, "room": "neon"}),
]


@pytest.mark.parametrize(("argv", "expected"), PARSES, ids=[" ".join(a) for a, _ in PARSES])
def test_each_verb_parses(argv, expected):
    args = vars(cli.parse(argv))
    assert {key: args[key] for key in expected} == expected


def test_every_verb_has_a_handler():
    assert set(cli.VERBS) == {
        # keep-sorted start
        "allow",
        "answer",
        "catalog",
        "child",
        "clear-expired",
        "declare",
        "deliver",
        "end-child",
        "exit-session",
        "exits",
        "feed-child",
        "fire",
        "fork",
        "handoff",
        "handoffs",
        "keep-warm",
        "log",
        "memory",
        "park",
        "presets",
        "preview",
        "previous",
        "queue",
        "relaunch",
        "restore",
        "resume",
        "run",
        "scratch",
        "serve",
        "sessions",
        "show",
        "signins",
        "unpark",
        "wait",
        "watch",
        # keep-sorted end
    }


REFUSED = [
    [],
    ["nope"],
    ["run", "--seat", "a", "--project-preset", "b"],
    ["log", "--bogus"],
    ["log", "--limit", "many"],
    ["presets", "show"],
    ["presets", "list", "planner"],
    ["presets", "show", "planner", "extra"],
    ["presets", "list", "--unset", "model"],
    ["presets", "set"],
    ["presets", "set", "seat"],
    ["presets", "set", "bench", "planner", "model=x"],
    ["presets", "set", "seat", "planner", "model"],
    ["presets", "set", "seat", "planner", "=x"],
    ["presets", "set", "seat", "planner", "model=a", "model=b"],
    ["presets", "set", "seat", "planner", "--project", "moxi"],
    ["presets", "remove", "seat"],
    ["presets", "remove", "seat", "planner", "model=x"],
    ["presets", "remove", "seat", "planner", "--unset", "model"],
    ["handoff"],
    ["handoff", "file"],
    ["handoff", "dir", "h.md"],
    ["handoff", "dir", "--key", "lead"],
    ["deliver", "r-1"],
    ["queue", "release"],
    ["queue", "release", "j", "--room", "neon"],
]


@pytest.mark.parametrize("argv", REFUSED, ids=[" ".join(a) or "(none)" for a in REFUSED])
def test_bad_arguments_exit_2(argv, capsys):
    with pytest.raises(SystemExit) as raised:
        cli.parse(argv)
    assert raised.value.code == codes.USAGE


def test_run_help_says_where_a_slot_launch_goes(capsys):
    with pytest.raises(SystemExit) as done:
        cli.main(["run", "--help"])
    assert done.value.code == 0
    said = " ".join(capsys.readouterr().out.split())
    assert "--target slot --slot N runs the session in slot N" in said
    # A missing slot is refused, not made: the help names what makes it.
    assert "when it is missing" not in said
    assert "A slot N that does not exist is refused (moxi slots create N makes it)" in said
    assert "a slot whose session is gone has that session made again" in said
    assert "park's reservation among them, is refused" in said


def test_the_help_says_a_run_past_the_safety_limit_is_told_of_whatever_notify_on(capsys):
    with pytest.raises(SystemExit) as done:
        cli.main(["queue", "add", "--help"])
    assert done.value.code == 0
    said = " ".join(capsys.readouterr().out.split())
    assert "A run past the context safety limit is told of all the same" in said
    with pytest.raises(SystemExit):
        cli.main(["watch", "--help"])
    said = " ".join(capsys.readouterr().out.split())
    assert "10 points past this machine's safety limit on context" in said


def test_no_verb_says_it_is_not_built(capsys):
    """Every verb is wired: none prints the skeleton's placeholder any more."""
    source = Path(cli.__file__).read_text(encoding="utf-8")
    assert "not built yet" not in source


# -- how a refusal prints and exits ----------------------------------------------------------


@pytest.mark.parametrize("error, code, short", [
    (catalog.BadValue("model", "bad model", "pick another"), codes.USAGE, "bad-value"),
    (catalog.NeedsModule(catalog.row("launcher", "slot")), codes.REFUSED, "needs-module"),
    (targets.NoSlots(), codes.REFUSED, "no-slots"),
    (targets.NoCommand("claude"), codes.ERROR, "not-found"),
    (presets.ProjectsBusy("locked", "try again"), codes.TEMPFAIL, "busy"),
    (store.Busy("the launch log is locked"), codes.TEMPFAIL, "busy"),
    (store.TooLarge("brief", store.CAP + 1), codes.REFUSED, "too-large"),
    (store.SessionTaken("s-1", "r-0"), codes.REFUSED, "session-taken"),
    (core_store.StoreTooNew("launcher.db", 9, 1), codes.REFUSED, "store-too-new"),
    (ConfigError("presets.toml", None, "is not TOML", "fix the file"), codes.USAGE,
     "bad-config"),
    (handoffs.NoKey("no key here"), codes.REFUSED, "no-key"),
    (first.HandoffUnreadable("/h.md", "gone"), codes.REFUSED, "unreadable"),
])
def test_a_refusal_prints_one_line_its_code_and_a_hint(error, code, short, monkeypatch,
                                                       capsys):
    def raising(*args, **kwargs):
        raise error
    monkeypatch.setattr(api, "launch", raising)
    status, out, err = run(["run"], capsys)
    assert status == code
    line, hint = err.splitlines()
    assert line.startswith("moxi launcher run: ") and line.endswith(f"[{short}]")
    assert hint.startswith("hint: ") and len(hint) > len("hint: ")
    assert out == ""


def test_an_error_that_is_not_a_refusal_is_not_hidden(monkeypatch):
    def raising(*args, **kwargs):
        raise RuntimeError("a bug")
    monkeypatch.setattr(api, "launch", raising)
    with pytest.raises(RuntimeError):
        cli.main(["run"])


# -- run ------------------------------------------------------------------------------------


def result(**fields) -> api.LaunchResult:
    base = {"request_id": "r-1", "harness": "claude", "target": "headless",
            "state": "started", "exit_code": codes.OK, "line": "launch r-1 started"}
    return api.LaunchResult(**{**base, **fields})


def test_run_hands_launch_the_typed_flags_and_the_warn_line_printer(work, monkeypatch,
                                                                    capsys):
    seen = {}

    def launch(request, *, env=None, warn=None):
        seen["request"] = request
        warn("identity planner is ignored")
        return result()
    monkeypatch.setattr(api, "launch", launch)
    code, out, err = run(["run", "--model", "opus", "--target", "headless", "--brief",
                          BRIEF, "--verbose", "--", "--debug"], capsys)
    request = seen["request"]
    assert code == codes.OK and out == "launch r-1 started\n"
    assert dict(request.typed) == {"model": "opus", "target": "headless", "brief": BRIEF}
    assert tuple(request.extra) == ("--verbose", "--debug")
    assert request.cwd == str(work) and request.seat is None
    assert err.splitlines() == [
        "warning: passing on, last on the argv, flags the catalog does not know: --verbose",
        "warning: identity planner is ignored"]


def test_the_command_line_names_where_an_unknown_word_came_from(work, capsys):
    code, out, err = run(["preview", "--", "--brand-new"], capsys)
    assert code == codes.REFUSED and out == ""
    assert "from the command line" in err


def test_run_reads_the_flags_against_the_presets_harness(work, monkeypatch, capsys):
    write_presets('[seat.coder]\nharness = "codex"\n')
    seen = {}
    monkeypatch.setattr(api, "launch", lambda request, **kw: (
        seen.setdefault("request", request), result(harness="codex"))[1])
    # --search is a Codex flag; read against Claude's catalog it would pass on unknown.
    code, _, err = run(["run", "--seat", "coder", "--search"], capsys)
    assert code == codes.OK and err == ""
    assert seen["request"].seat == "coder"
    assert dict(seen["request"].typed) == {"search": True}


@pytest.mark.parametrize("state, exit_code, reason", [
    ("failed", codes.ERROR, "spawn-failed"),
    ("failed", codes.REFUSED, "dropped"),
    ("failed", codes.TEMPFAIL, "try-again"),
])
def test_run_exits_with_the_rows_code_after_the_row(work, monkeypatch, capsys, state,
                                                    exit_code, reason):
    monkeypatch.setattr(api, "launch", lambda request, **kw: result(
        state=state, exit_code=exit_code, reason=reason, line=f"launch r-1 {reason}"))
    code, out, err = run(["run"], capsys)
    assert code == exit_code and out == "" and err == f"launch r-1 {reason}\n"


def test_run_prints_a_first_turn_outcome_the_launch_sent(work, monkeypatch, capsys):
    outcome = first.Outcome("r-1", "unconfirmed", "first-sent", "unconfirmed")
    monkeypatch.setattr(api, "launch", lambda request, **kw: result(
        target="slot", outcome=outcome))
    code, out, _ = run(["run"], capsys)
    assert code == codes.OK
    assert out.splitlines() == ["launch r-1 started", outcome.line()]


def test_run_headless_starts_the_harness_and_logs_the_launch(work, harness, short_home,
                                                            capsys):
    code, out, err = run(["run", "--target", "headless", "--brief", BRIEF], capsys)
    assert code == codes.OK, err
    launched = harness.one()
    [row] = rows()
    assert f"launch {row.request_id} started headless, pid " in out
    assert (row.state, row.target, row.cwd) == ("started", "headless", str(work))
    assert launched["argv"][1:3] == ["-p", f"Brief from launcher, launched by "
                                           f"{first.actor()}\n\n{BRIEF}"]


def test_run_whose_start_fails_exits_1_and_the_row_says_why(work, harness, short_home,
                                                            monkeypatch, capsys):
    def no_spawn(argv, **kwargs):
        raise OSError("no room")
    monkeypatch.setattr(targets, "_spawn", no_spawn)
    code, out, err = run(["run", "--target", "headless", "--brief", BRIEF], capsys)
    [row] = rows()
    assert code == codes.ERROR and out == ""
    assert f"launch {row.request_id} failed" in err
    assert (row.state, row.reason) == ("failed", "spawn-failed")


@pytest.mark.parametrize("argv, code, short", [
    (["run", "--seat", "nobody"], codes.REFUSED, "no-preset"),
    (["run", "--effort", "lots"], codes.USAGE, "bad-value"),
    (["run", "--harness", "kilo"], codes.USAGE, "bad-value"),
    (["run", "--permission-mode", "bypassPermissions"], codes.REFUSED, "off-posture"),
    (["run", "--", "--session-id", "x"], codes.REFUSED, "owned"),
    (["run", "--cwd", "/no/such/place"], codes.REFUSED, "no-cwd"),
    (["run", "--target", "headless"], codes.REFUSED, "no-brief"),
    pytest.param(["run", "--target", "slot"], codes.REFUSED, "no-slots",
                 marks=pytest.mark.slot_target),
    (["run", "--project", "moxi"], codes.REFUSED, "needs-module"),
    (["run", "--harness", "codex", "--", "--permissions", "p"], codes.REFUSED, "owned"),
])
def test_run_refuses_before_the_row_and_writes_nothing(work, harness, no_projects, no_slots,
                                                       argv, code, short, capsys):
    status, out, err = run(argv, capsys)
    assert status == code, err
    assert err.splitlines()[0].endswith(f"[{short}]") and err.splitlines()[1]
    assert out == "" and rows() == [] and harness.runs() == []


@pytest.mark.parametrize("verb", ["preview", "run"])
def test_turns_failing_to_give_its_additions_prints_a_refusal_not_a_traceback(
        work, harness, tmp_path, monkeypatch, capsys, verb):
    fake = tmp_path / "fake-turns"
    fake.mkdir()
    (fake / "script.json").write_text(json.dumps({"additions": "error"}))
    monkeypatch.setenv(first.TURNS_ENV, "launcher_fake_turns")
    monkeypatch.setenv(fake_turns.DIR, str(fake))
    status, out, err = run([verb, "--brief", BRIEF], capsys)
    assert status == codes.REFUSED and out == ""
    assert err.splitlines()[0].endswith("[turns-additions]")
    assert "Traceback" not in err and rows() == [] and harness.runs() == []


def test_run_into_a_named_slot_needs_slots(work, harness, no_slots, capsys):
    status, _, err = run(["run", "--slot", "2"], capsys)
    assert status == codes.REFUSED and "slot needs slots" in err
    assert rows() == []


def test_run_with_a_harness_not_on_path_exits_1(work, monkeypatch, capsys):
    monkeypatch.setenv("PATH", str(work))
    status, _, err = run(["run", "--brief", BRIEF], capsys)
    assert status == codes.ERROR and err.splitlines()[0].endswith("[not-found]")
    assert rows() == []


def test_run_with_a_presets_file_that_cant_be_read_exits_2(work, harness, capsys):
    write_presets("[seat.a\n")
    status, _, err = run(["run"], capsys)
    assert status == codes.USAGE and "[bad-config]" in err


# -- preview --------------------------------------------------------------------------------


def test_preview_prints_the_argv_and_the_stamped_env(work, monkeypatch, capsys):
    seen = {}
    real = api.preview

    def preview(request, **kwargs):
        seen["request"] = request
        return real(request, **kwargs)
    monkeypatch.setattr(api, "preview", preview)
    code, out, _ = run(["preview", "--model", "opus", "--brief", BRIEF], capsys)
    assert code == codes.OK
    lines = out.splitlines()
    assert lines[0] == "harness claude, mode interactive, target terminal"
    assert lines[1] == "argv:" and lines[2].startswith("  claude ")
    # A word with a newline in it is quoted across lines, as this system's shell reads it
    # back (cmd.exe's double quotes on Windows).
    quote = '"' if sys.platform == "win32" else "'"
    assert "--model opus" in out and f"{quote}Brief from launcher, launched by " in lines[2]
    env_lines = lines[lines.index("env:") + 1:]
    assert "  MOXI_USAGE_WARN_AT=2x" in env_lines
    assert any(line.startswith("  MOXI_LAUNCHER_REQUEST=") for line in env_lines)
    assert dict(seen["request"].typed) == {"model": "opus", "brief": BRIEF}
    assert rows() == []


@pytest.mark.parametrize("via_npm", [False, True])
def test_preview_json_is_one_object_with_argv_and_env(work, capsys, monkeypatch, *, via_npm):
    monkeypatch.setenv("PATH", str(work))
    program = ["codex"]
    if via_npm:
        shim = str(work / "codex.cmd")
        node = str(work / "node.exe")
        script = str(work / "codex.js")
        monkeypatch.setattr(targets, "find", lambda command, env: shim)
        monkeypatch.setattr(targets, "npm_shim", lambda command, env: (node, script))
        program = [node, script]
    code, out, _ = run(["preview", "--harness", "codex", "--target", "headless",
                        "--scratch", "--brief", BRIEF, "--json"], capsys)
    assert code == codes.OK
    shown = json.loads(out)
    assert (shown["harness"], shown["mode"], shown["target"]) == ("codex", "exec",
                                                                  "headless")
    assert shown["argv"][:len(program) + 1] == [*program, "exec"]
    assert set(shown["env"]) == {"MOXI_USAGE_CLI", common.REQUEST_ENV,
                                 scratch.SCRATCH_ENV}
    assert shown["first_turn"] is None and shown["values"]["scratch"] is True
    assert rows() == [] and not common.scratch_dir(shown["values"]["name"]).exists()


def test_preview_names_the_first_turn_owed_and_the_rows_not_applied(work, monkeypatch, capsys):
    monkeypatch.setattr(api, "preview", lambda request, **kw: common.Composition(
        harness="claude", mode="interactive", target="terminal", argv=("claude",),
        env={common.REQUEST_ENV: "r-1"}, values={"cwd": str(work)},
        first="Brief from launcher\n\nGo.", not_applied=("effort",), warnings=("a warning",)))
    code, out, err = run(["preview"], capsys)
    assert code == codes.OK and err == "warning: a warning\n"
    # The start count's line stands between them; this test's count is the stand-in's.
    shown = [line for line in out.splitlines() if not line.startswith("at its start")]
    assert shown[-5:] == ["not applied in this mode: effort",
                                     "first turn, sent once the session is ready:",
                                     "  Brief from launcher", "", "  Go."]


def test_preview_puts_linked_worktree_reads_on_the_trust_line(
        work, monkeypatch, capsys):
    monkeypatch.setattr(api, "preview", lambda request, **kw: common.Composition(
        harness="antigravity", mode="interactive", target="slot", argv=("agy",),
        env={}, values={"trust": {
            "line": "the folder is trusted for this launch",
            "git": {"line": "git: reads .git and the common directory"},
        }, "reach": {"dirs": ["/state/queue/j"],
                     "line": "adds /state/queue/j to add_dir for this launch"}}))
    code, out, err = run(["preview"], capsys)
    assert code == codes.OK and err == ""
    lines = out.splitlines()
    trust = ("folder trust: the folder is trusted for this launch; git: reads .git and "
             "the common directory")
    assert trust in lines
    assert lines[lines.index(trust) + 1] == (
        "reach: adds /state/queue/j to add_dir for this launch")


def test_a_go_preview_starts_on_a_typed_handoff_or_on_words_after_the_dashes(
        work, tmp_path, capsys):
    # A go launch needs a first turn. A typed --handoff is one, sent as the session's
    # first turn. Words typed after `--` carry no first turn, flags alone included,
    # and an unknown flag typed before `--` carries none either.
    handoff = tmp_path / "handoff.md"
    handoff.write_text("Carry on with the build.\n")
    code, out, err = run(["preview", "--posture", "go", "--handoff", str(handoff),
                          "--json"], capsys)
    assert code == codes.OK, err
    assert any("Carry on with the build." in word for word in json.loads(out)["argv"])
    code, out, err = run(["preview", "--posture", "go", "--json", "--", "Carry on."],
                         capsys)
    assert code == codes.REFUSED and out == "", err
    assert any(line.endswith("[posture-brief]") for line in err.splitlines())
    code, out, err = run(["preview", "--posture", "go", "--json", "--", "--verbose"],
                         capsys)
    assert code == codes.REFUSED and out == "", err
    assert any(line.endswith("[posture-brief]") for line in err.splitlines())
    status, out, err = run(["preview", "--posture", "go", "--verbose"], capsys)
    assert status == codes.REFUSED and out == ""
    assert any(line.endswith("[posture-brief]") for line in err.splitlines())


@pytest.mark.parametrize("argv, code, short", [
    (["preview", "--seat", "nobody"], codes.REFUSED, "no-preset"),
    (["preview", "--model"], codes.USAGE, "bad-value"),
    (["preview", "--", "--resume", "x"], codes.REFUSED, "owned"),
    (["preview", "--harness", "codex", "--target", "headless", "--brief", "b",
      "--search", "--off-posture"], codes.REFUSED, "not-taken"),
    (["preview", "--harness", "codex", "-a", "never"], codes.REFUSED, "owned"),
])
def test_preview_refuses_with_the_launchs_code(work, argv, code, short, capsys):
    status, out, err = run(argv, capsys)
    assert status == code, err
    assert err.splitlines()[0].endswith(f"[{short}]") and out == ""


# -- rows left out ----------------------------------------------------------------------------

SEAT = '[seat.s]\nmodel = "opus"\neffort = "high"\n[seat.coder]\nharness = "codex"\n'


def test_run_hands_launch_each_row_left_out(work, monkeypatch, capsys):
    write_presets(SEAT)
    seen = {}
    monkeypatch.setattr(api, "launch", lambda request, **kw: (
        seen.setdefault("request", request), result())[1])
    code, _, _ = run(["run", "--seat", "s", "--leave-out", "model", "--leave-out",
                      "effort"], capsys)
    assert code == codes.OK and tuple(seen["request"].left_out) == ("model", "effort")
    assert dict(seen["request"].typed) == {}


def test_preview_drops_a_left_out_rows_flag(work, capsys):
    write_presets(SEAT)
    shown = json.loads(run(["preview", "--seat", "s", "--json"], capsys)[1])
    assert "opus" in shown["argv"] and "high" in shown["argv"]
    code, out, _ = run(["preview", "--seat", "s", "--leave-out", "model", "--leave-out",
                        "effort", "--json"], capsys)
    shown = json.loads(out)
    assert code == codes.OK and "opus" not in shown["argv"] and "high" not in shown["argv"]
    assert shown["values"]["model"] == "" and shown["values"]["effort"] == ""


@pytest.mark.parametrize("verb", ["run", "preview"])
@pytest.mark.parametrize("words, row", [
    (["--leave-out", "nonsense"], "nonsense"),
    (["--model", "opus", "--leave-out", "model"], "model"),
    (["--leave-out", "harness"], "harness"),
    (["--seat", "coder", "--search", "--leave-out", "harness"], "harness"),
])
def test_a_row_left_out_that_no_harness_has_harness_or_also_typed_is_refused(
        work, harness, verb, words, row, capsys):
    write_presets(SEAT)
    status, out, err = run([verb, *words], capsys)
    assert status == codes.USAGE and out == ""
    assert err.splitlines()[0].endswith("[bad-value]") and row in err.splitlines()[0]
    assert rows() == [] and harness.runs() == []


# -- log ------------------------------------------------------------------------------------


def stored(rid: str, *, state: str = "started", created: str | None = None) -> None:
    conn = store.connect()
    try:
        store.insert(conn, request_id=rid, by="ann", harness="codex", target="headless",
                     cwd=WORK, values={"mode": "exec"}, argv=["codex", "exec", "b"],
                     env={common.REQUEST_ENV: rid}, posture="", preset_kind="seat",
                     preset_name="coder", at=created)
        if state != "spawning":
            store.set_state(conn, rid, "started")
    finally:
        conn.close()


def test_log_with_no_launch_log_lists_nothing_and_makes_nothing(capsys):
    code, out, err = run(["log"], capsys)
    assert (code, out, err) == (codes.OK, "", "no launches\n")
    assert run(["log", "--json"], capsys)[:2] == (codes.OK, "")
    assert not store.path().exists()


def test_log_lists_newest_first(capsys):
    time_settings("Asia/Kolkata", "12-hour")
    stored("r-old", created="2026-10-29T10:00:00.000000Z")
    stored("r-new", created="2026-10-30T10:00:00.000000Z")
    code, out, _ = run(["log"], capsys)
    assert code == codes.OK
    first_line, second = out.splitlines()
    assert first_line.startswith("2026-10-30 3:30:00 PM  r-new  codex/headless  started")
    assert first_line.endswith(f"seat.coder  {WORK}") and "r-old" in second


def test_log_marks_a_row_stale(capsys):
    stored("r-1", state="spawning", created="2026-10-01T10:00:00.000000Z")
    assert "spawning, stale" in run(["log"], capsys)[1]


def test_log_says_a_launch_ended(capsys):
    stored("r-1")
    conn = store.connect()
    try:
        store.set_facts(conn, "r-1", pid=os.getpid(), pid_started=1.0)
    finally:
        conn.close()
    assert "started, ended" in run(["log"], capsys)[1]
    conn = store.connect()
    try:
        store.add_event(conn, "ended", {"status": 3, "signal": None},
                        request_id="r-1")
    finally:
        conn.close()
    assert "started, ended, status 3" in run(["log"], capsys)[1]


def test_log_json_says_how_a_launch_ended(capsys):
    ident = proc.identity(os.getpid())
    stored("ended")
    stored("running")
    conn = store.connect()
    try:
        store.set_facts(conn, "ended", pid=ident.pid, pid_started=ident.started)
        store.add_event(conn, "ended", {"status": 3, "signal": None},
                        request_id="ended")
        store.set_facts(conn, "running", pid=ident.pid, pid_started=ident.started)
    finally:
        conn.close()
    rows = {row["request_id"]: row
            for row in map(json.loads, run(["log", "--json"], capsys)[1].splitlines())}
    assert rows["ended"]["end"] == "ended, status 3"
    assert rows["running"]["end"] is None


def test_log_json_and_paging_go_to_the_store(monkeypatch, capsys):
    seen = {}

    def log_lines(**kwargs):
        seen.update(kwargs)
        return ['{"request_id": "r-1"}']
    monkeypatch.setattr(store, "log_lines", log_lines)
    code, out, _ = run(["log", "--json", "--limit", "3", "--before", "2026-10-30T12:00:00Z"],
                       capsys)
    assert (code, out) == (codes.OK, '{"request_id": "r-1"}\n')
    assert seen == {"limit": 3, "before": datetime(2026, 10, 30, 12, 0,
                                                   tzinfo=timezone.utc)}


def test_log_json_expands_the_values(capsys):
    stored("r-1")
    code, out, _ = run(["log", "--json"], capsys)
    [line] = out.splitlines()
    assert code == codes.OK and json.loads(line)["values_json"] == {"mode": "exec"}


@pytest.mark.parametrize("argv", [["log", "--before", "yesterday"], ["log", "--limit", "0"]])
def test_log_with_a_bad_bound_exits_2(argv, capsys):
    assert run(argv, capsys)[0] == codes.USAGE


@pytest.mark.parametrize("argv", [["log"], ["log", "--json"]])
def test_log_of_a_newer_launch_log_is_refused(argv, capsys):
    store.path().parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(store.path())
    conn.execute("PRAGMA user_version = 99")
    conn.close()
    code, _, err = run(argv, capsys)
    assert code == codes.REFUSED and "[store-too-new]" in err


# -- presets --------------------------------------------------------------------------------

PRESETS = f"""\
[defaults]
model = "opus"

[seat.planner]
harness = "claude"
identity = "planner"
cwd = {toml_string(WORK)}

[project.planner]
harness = "codex"
scratch = true
"""


@pytest.fixture
def none_shipped(monkeypatch):
    """No installed module ships a child preset, whatever is installed here."""
    from moxi_launcher import children

    monkeypatch.setattr(children, "_read_shipped", lambda entries=None: ({}, {}, {}))


def test_presets_list_with_no_file(capsys, none_shipped):
    code, out, err = run(["presets"], capsys)
    assert code == codes.OK and out == "" and "no presets in" in err


def test_presets_list_names_each_preset_its_harness_and_place(capsys, none_shipped):
    write_presets(PRESETS)
    code, out, _ = run(["presets", "list"], capsys)
    assert code == codes.OK
    assert [line.split() for line in out.splitlines()] == [
        ["seat.planner", "claude", "cwd", WORK],
        ["project.planner", "codex", "scratch"]]


def test_presets_list_shows_every_setup_listed_or_not(capsys, none_shipped):
    write_presets('[project.mine]\nharness = "codex"\nscratch = true\n'
                  '[project.codex-queue]\nharness = "codex"\nscratch = true\n'
                  '[seat.hidden]\nharness = "claude"\nlisted = false\n'
                  '[rotation.codex]\nharness = "codex"\npreset = "project.codex-queue"\n')
    found = presets.read()
    assert not found.is_listed("project", "codex-queue") and not found.is_listed("seat", "hidden")
    code, out, _ = run(["presets", "list"], capsys)
    assert code == codes.OK
    assert [line.split()[0] for line in out.splitlines()[:3]] == [
        "seat.hidden", "project.codex-queue", "project.mine"]


def test_presets_set_writes_listed_as_true_or_false(capsys, none_shipped):
    write_presets('[project.mine]\nharness = "codex"\nscratch = true\n')
    code, out, _ = run(["presets", "set", "project", "mine", "listed=true"], capsys)
    assert code == codes.OK and "set listed" in out
    assert presets.read().get("project", "mine").values[presets.LISTED] is True
    assert "listed = true" in presets.path().read_text()
    run(["presets", "set", "project", "mine", "listed=false"], capsys)
    assert presets.read().get("project", "mine").values[presets.LISTED] is False
    run(["presets", "set", "project", "mine", "--unset", "listed"], capsys)
    assert presets.LISTED not in presets.read().get("project", "mine").values


def test_presets_set_refuses_a_listed_that_is_not_true_or_false(capsys, none_shipped):
    write_presets('[project.mine]\nharness = "codex"\nscratch = true\n')
    code, _, err = run(["presets", "set", "project", "mine", "listed=yes"], capsys)
    assert code != codes.OK and "listed" in err
    assert presets.LISTED not in presets.read().get("project", "mine").values


def test_presets_list_json(capsys):
    write_presets(PRESETS)
    shown = json.loads(run(["presets", "--json"], capsys)[1])
    assert shown["defaults"] == {"model": "opus"}
    assert [(p["kind"], p["name"], p["harness"]) for p in shown["presets"]] == [
        ("seat", "planner", "claude"), ("project", "planner", "codex")]


def test_presets_show_a_name_shows_every_preset_of_it(capsys):
    write_presets(PRESETS)
    code, out, _ = run(["presets", "show", "planner"], capsys)
    assert code == codes.OK
    assert out.split("\n\n")[0].splitlines() == [
        "[seat.planner]", 'harness = "claude"', 'identity = "planner"',
        f"cwd = {toml_string(WORK)}"]
    assert "[project.planner]" in out and "scratch = true" in out


def test_presets_show_child_marks_the_keys_a_fork_leaves_unused(capsys):
    write_presets('[child.fork]\nbrief = "look"\n\n'
                  '[child.fresh]\nstart = "fresh"\ncontext = "prompt"\n')
    code, out, _ = run(["presets", "show", "child.fork"], capsys)
    assert code == codes.OK
    lines = out.splitlines()
    assert 'context = "none"   # unused for a fork' in lines
    assert "context_turns = 3   # unused for a fork" in lines
    assert 'brief = "look"' in lines
    shown = json.loads(run(["presets", "show", "child.fork", "--json"], capsys)[1])
    assert shown["unused"] == ["context", "context_turns"]
    assert shown["values"]["context"] == "none"
    code, out, _ = run(["presets", "show", "child.fresh"], capsys)
    assert code == codes.OK
    assert 'context = "prompt"' in out.splitlines() and "unused" not in out
    shown = json.loads(run(["presets", "show", "child.fresh", "--json"], capsys)[1])
    assert shown["unused"] == []


def test_presets_show_one_kind(capsys):
    write_presets(PRESETS)
    code, out, _ = run(["presets", "show", "project.planner", "--json"], capsys)
    assert code == codes.OK
    shown = json.loads(out)
    assert len(shown) == 1
    assert shown[0]["kind"] == "project" and shown[0]["name"] == "planner"
    assert shown[0]["harness"] == "codex"
    assert shown[0]["values"] == {"harness": "codex", "scratch": True}


@pytest.mark.parametrize("name, short", [("nobody", "no-preset"),
                                         ("seat.nobody", "no-preset")])
def test_presets_show_an_unknown_name_is_refused(name, short, capsys):
    write_presets(PRESETS)
    code, _, err = run(["presets", "show", name], capsys)
    assert code == codes.REFUSED and err.splitlines()[0].endswith(f"[{short}]")


def test_presets_check_of_a_good_file(capsys):
    write_presets('[seat.planner]\nharness = "claude"\nmodel = "opus"\n')
    code, out, _ = run(["presets", "check"], capsys)
    assert code == codes.OK and out.endswith("every preset is good\n")


@pytest.mark.parametrize("text, code, short", [
    ('[seat.planner]\neffort = "lots"\n', codes.USAGE, "bad-value"),
    ('[seat.planner]\nslot = "2"\n', codes.REFUSED, "needs-module"),
])
def test_presets_check_exits_with_its_first_errors_code(text, code, short, no_slots,
                                                         capsys):
    write_presets(text)
    status, out, _ = run(["presets", "check"], capsys)
    assert status == code
    assert out.startswith("error: seat.planner:") and out.rstrip().endswith(f"[{short}]")
    shown = json.loads(run(["presets", "check", "--json"], capsys)[1])
    assert shown["ok"] is False and shown["problems"][0]["code"] == short


def test_presets_check_with_warnings_only_exits_0(monkeypatch, capsys):
    monkeypatch.setattr(presets, "check", lambda *a, **kw: [presets.Problem(
        "seat.p", "identity", "identity is ignored", "install comms", level="warning")])
    code, out, _ = run(["presets", "check"], capsys)
    assert code == codes.OK and out.startswith("warning: seat.p: identity:")


def test_presets_of_a_file_that_is_not_toml_exits_2(capsys):
    write_presets("[seat.a\n")
    for argv in (["presets"], ["presets", "check"], ["presets", "show", "a"]):
        code, _, err = run(argv, capsys)
        assert code == codes.USAGE and "[bad-config]" in err


def test_presets_set_writes_only_the_rows_given_and_keeps_the_rest(capsys):
    write_presets(PRESETS)
    code, out, err = run(["presets", "set", "seat", "planner", "effort=high",
                          f"add_dir={json.dumps([ADD_A, ADD_B])}", "--unset", "cwd"],
                         capsys)
    assert code == codes.OK and err == ""
    assert out == "seat.planner: changed: set effort, add_dir; unset cwd\n"
    assert presets.path().read_text() == PRESETS.replace(
        f"cwd = {toml_string(WORK)}\n",
        f"effort = \"high\"\nadd_dir = [{toml_string(ADD_A)}, {toml_string(ADD_B)}]\n")


def test_presets_set_makes_a_missing_preset_and_says_so_in_json(capsys):
    write_presets(PRESETS)
    code, out, _ = run(["presets", "set", "project", "web", "harness=codex",
                        f"cwd={WORK_WEB}", "search=true", "--json"], capsys)
    assert code == codes.OK
    shown = json.loads(out)
    assert shown["outcome"] == "made" and shown["kind"] == "project"
    assert shown["set"] == ["harness", "cwd", "search"] and shown["unset"] == []
    assert shown["values"] == {"harness": "codex", "cwd": WORK_WEB, "search": True}
    assert shown["warnings"] == [] and shown["file"] == str(presets.path())
    assert presets.path().read_text().endswith(
        f'\n[project.web]\nharness = "codex"\ncwd = {toml_string(WORK_WEB)}\nsearch = true\n')
    code, out, _ = run(["presets", "set", "project", "web", "search=true"], capsys)
    assert code == codes.OK and out == "project.web: unchanged, already as given\n"


def test_presets_set_prints_the_warnings_the_preset_meets(no_comms, capsys):
    write_presets(PRESETS)
    code, out, err = run(["presets", "set", "seat", "coder", "identity=coder"], capsys)
    assert code == codes.OK and out == "seat.coder: made: set identity\n"
    assert err.startswith("warning: seat.coder: identity: identity is ignored without comms")
    assert err.rstrip().endswith("[needs-module]")


@pytest.mark.parametrize("argv, code, short", [
    (["presets", "set", "seat", "planner", "effort=lots"], codes.USAGE, "bad-value"),
    (["presets", "set", "seat", "planner", "scratch=maybe"], codes.USAGE, "bad-value"),
    (["presets", "set", "seat", "planner", "model="], codes.USAGE, "bad-value"),
    (["presets", "set", "seat", "planner", "model=x", "--unset", "model"], codes.USAGE,
     "bad-value"),
    (["presets", "set", "seat", "planner", "project=moxi"], codes.USAGE, "two-places"),
    (["presets", "remove", "seat", "nobody"], codes.REFUSED, "no-preset"),
])
def test_presets_set_and_remove_refusals_write_nothing(argv, code, short, capsys):
    write_presets(PRESETS)
    status, out, err = run(argv, capsys)
    assert status == code and out == ""
    assert err.splitlines()[0].endswith(f"[{short}]") and "hint: " in err
    assert presets.path().read_text() == PRESETS


def test_presets_set_refuses_in_the_commands_words(capsys):
    write_presets(PRESETS)
    _, _, err = run(["presets", "set", "seat", "planner", "model=x", "--unset", "model"],
                    capsys)
    assert "model is both set and given to --unset" in err
    assert "give model=VALUE or --unset model, not both" in err
    _, _, err = run(["presets", "set", "seat", "planner", "model="], capsys)
    assert "model= gives no value" in err
    assert "--unset model leaves it to the layers under the preset" in err
    assert presets.path().read_text() == PRESETS


def test_presets_remove_takes_the_preset_out(capsys):
    write_presets(PRESETS)
    code, out, _ = run(["presets", "remove", "seat", "planner"], capsys)
    assert code == codes.OK and out == "seat.planner: removed\n"
    assert presets.path().read_text() == PRESETS.replace(
        f'[seat.planner]\nharness = "claude"\nidentity = "planner"\n'
        f'cwd = {toml_string(WORK)}\n\n', "")
    code, out, _ = run(["presets", "remove", "project", "planner", "--json"], capsys)
    assert json.loads(out) == {"outcome": "removed", "file": str(presets.path()),
                               "kind": "project", "name": "planner", "harness": "codex",
                               "values": {"harness": "codex", "scratch": True}}


def test_presets_set_of_a_file_that_is_not_toml_exits_2(capsys):
    write_presets("[seat.a\n")
    for argv in (["presets", "set", "seat", "a", "model=x"], ["presets", "remove", "seat", "a"]):
        code, _, err = run(argv, capsys)
        assert code == codes.USAGE and "[bad-config]" in err
    assert presets.path().read_text() == "[seat.a\n"


def test_presets_project_lists_its_agents_beside_their_seats(monkeypatch, capsys):
    seen = {}

    def project_agents(key, **kwargs):
        seen["key"] = key
        return "moxi", [presets.Agent("lead", ("planner",)), presets.Agent("tester", ())]
    monkeypatch.setattr(presets, "project_agents", project_agents)
    code, out, _ = run(["presets", "--project", "Moxi"], capsys)
    assert code == codes.OK and seen == {"key": "Moxi"}
    assert [line.split(maxsplit=1) for line in out.splitlines()] == [
        ["project", "moxi"], ["lead", "seat planner"], ["tester", "no seat"]]
    shown = json.loads(run(["presets", "--project", "moxi", "--json"], capsys)[1])
    assert shown == {"project": "moxi", "agents": [{"agent": "lead", "seats": ["planner"]},
                                                   {"agent": "tester", "seats": []}]}


def test_presets_project_without_projects_is_refused(no_projects, capsys):
    code, _, err = run(["presets", "--project", "moxi"], capsys)
    assert code == codes.REFUSED and "[needs-module]" in err


def test_presets_project_reads_the_installed_projects(tmp_path, capsys):
    projects_cli = pytest.importorskip("moxi_projects.cli", reason="projects is not "
                                       "installed")
    for argv in (["add", "Moxi", "--root", str(tmp_path), "--lead", "lead"],
                 ["agents", "add", "Moxi", "tester"]):
        assert projects_cli.main(argv, prog="moxi projects") == 0
    write_presets('[seat.planner]\nidentity = "lead@moxi"\n')
    capsys.readouterr()
    shown = json.loads(run(["presets", "--project", "moxi", "--json"], capsys)[1])
    assert shown == {"project": "Moxi", "agents": [{"agent": "lead", "seats": ["planner"]},
                                                   {"agent": "tester", "seats": []}]}
    code, _, err = run(["presets", "--project", "nope"], capsys)
    assert code == codes.REFUSED and "[no-project]" in err


def test_presets_project_whose_store_is_busy_exits_75(monkeypatch, capsys):
    def busy(key, **kwargs):
        raise presets.ProjectsBusy("the store stayed locked", "try again")
    monkeypatch.setattr(presets, "project_agents", busy)
    assert run(["presets", "--project", "moxi"], capsys)[0] == codes.TEMPFAIL


@pytest.mark.parametrize("argv", [["presets", "check", "--project", "moxi"],
                                  ["presets", "show", "a", "--project", "moxi"]])
def test_presets_project_goes_with_list_only(argv, capsys):
    assert run(argv, capsys)[0] == codes.USAGE


# -- catalog --------------------------------------------------------------------------------


def test_catalog_lists_every_group_with_its_rows(capsys):
    assert cli.main(["catalog"]) == codes.OK
    out = capsys.readouterr().out
    groups = [line for line in out.splitlines() if not line.startswith(" ")]
    assert groups == ["launcher", "antigravity", "claude", "codex", "copilot", "grok",
                      "muse", "opencode", "pi"]
    assert "--permission-mode" in out
    assert "set by the launcher" in out


def test_catalog_json_for_one_harness(capsys):
    assert cli.main(["catalog", "codex", "--json"]) == codes.OK
    data = json.loads(capsys.readouterr().out)
    assert list(data) == ["launcher", "codex"]
    rows_ = {row["name"]: row for row in data["codex"]}
    assert rows_["approval"]["modes"] == {"interactive": "-a"}
    assert rows_["cwd"]["owned"] is True and rows_["cwd"]["option"] is None
    assert rows_["sandbox"]["option"] == "--sandbox"


def _with_modules(monkeypatch, *names):
    from moxi_launcher import slots

    monkeypatch.setattr(slots, "links", lambda name: name in names)


@pytest.mark.parametrize("with_comms", [False, True])
def test_catalog_for_a_plain_harness_offers_no_launcher_row_its_launch_refuses(
        monkeypatch, capsys, with_comms):
    _with_modules(monkeypatch, "projects", "slots", *(("comms",) if with_comms else ()))
    assert cli.main(["catalog", "grok", "--json"]) == codes.OK
    rows_ = {row["name"]: row for row in json.loads(capsys.readouterr().out)["launcher"]}
    named = ("identity", "scope", "posture", "instructions", "instructions_file",
             *(("director", "headless_exit") if with_comms else ()))
    for name in named:
        # The acp target carries them, and so does a named launch in Grok's own terminal
        # or a slot; without comms the launch is refused for want of comms' wrapper.
        assert (rows_[name]["offered"], rows_[name]["targets"]) == (
            True, ["acp", "slot", "terminal"]), name
    assert rows_["skills"]["unoffered"].startswith("grok launches take no ")
    for name in ("warn_at", "keep_warm"):
        assert rows_[name]["offered"] is False
        assert rows_[name]["unoffered"] == f"{name} is not taken by grok launches"
    assert rows_["director"]["offered"] is with_comms
    assert rows_["skills"]["offered"] is False
    assert all(rows_[name]["offered"] for name in ("harness", "brief", "target", "slot"))
    assert cli.main(["catalog", "grok"]) == codes.OK
    lines = {line.split()[0]: line for line in capsys.readouterr().out.splitlines()
             if line.startswith("  ")}
    assert "--identity on acp, slot, terminal" in lines["identity"]
    assert "--warn-at" not in lines["warn_at"]
    assert "--brief" in lines["brief"]


def test_catalog_ends_each_reason_before_the_description(monkeypatch, capsys):
    _with_modules(monkeypatch, "projects", "slots")
    assert cli.main(["catalog", "grok"]) == codes.OK
    lines = {line.split()[0]: line for line in capsys.readouterr().out.splitlines()
             if line.startswith("  ")}
    assert "OpenCode sessions only. The skills" in lines["skills"]
    assert "director needs comms. " in lines["director"]
    assert "warn_at is not taken by grok launches. " in lines["warn_at"]
    assert "retired." in lines["limit_at"]
    assert "needs None" not in lines["limit_at"]


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_catalog_for_claude_or_codex_lists_the_launcher_rows_as_before(harness, capsys):
    assert cli.main(["catalog", "--json"]) == codes.OK
    every = json.loads(capsys.readouterr().out)["launcher"]
    assert cli.main(["catalog", harness, "--json"]) == codes.OK
    assert json.loads(capsys.readouterr().out)["launcher"] == every


def test_catalog_of_every_harness_names_what_a_plain_harness_leaves_out(capsys):
    assert cli.main(["catalog"]) == codes.OK
    out = capsys.readouterr().out.splitlines()
    left = out[out.index("grok") + 1]
    assert left.startswith(
        "  grok launches leave out the launcher rows inbox, usage_state_home, memory_snapshot, "
        "memory_snapshot_sandboxed, memory_snapshot_session, ")
    # A named Grok launch takes comms' rows on acp, in its own terminal and in a slot.
    assert "identity" not in left and "scope" not in left and "skills" in left
    assert "warn_at" in left and left.endswith("moxi launcher catalog grok says why")
    assert not any("leave out" in line for line in out[:out.index("antigravity")])


def test_catalog_of_an_unknown_harness_exits_2(capsys):
    assert cli.main(["catalog", "kilo"]) == codes.USAGE
    assert "no harness 'kilo'" in capsys.readouterr().err


# -- handoff dir and handoffs ---------------------------------------------------------------


def test_handoff_dir_of_a_session_with_no_key_is_refused(capsys):
    code, out, err = run(["handoff", "dir"], capsys)
    assert code == codes.REFUSED and out == "" and "[no-key]" in err


def test_handoff_dir_prints_the_dir_of_this_sessions_key(monkeypatch, capsys, no_notes):
    monkeypatch.setenv("MOXI_COMMS_NAME", "planner@moxi")
    code, out, _ = run(["handoff", "dir"], capsys)
    assert code == codes.OK and out == f"{handoffs.own_handoffs_dir(create=False)}\n"
    assert handoffs.own_handoffs_dir(create=False).is_dir()
    shown = json.loads(run(["handoff", "dir", "--json"], capsys)[1])
    assert shown == {"key": "planner", "folder": str(handoffs.own_handoffs_dir(create=False)),
                     "request_id": None}


def test_handoff_dir_with_notes_and_no_notes_dir_is_refused(monkeypatch, capsys):
    monkeypatch.setenv("MOXI_COMMS_NAME", "planner@moxi")
    real, real_load = modules.available, modules.load
    homeless = SimpleNamespace(state=modules.PRESENT, ok=True, reason="", api=SimpleNamespace(
        handoffs_dir=lambda path, *, create=False, override=None: None))
    monkeypatch.setattr(modules, "available", lambda name: name == "notes" or real(name))
    monkeypatch.setattr(modules, "load", lambda name, interface=None:
                        homeless if name == "notes" else real_load(name, interface=interface))
    code, out, err = run(["handoff", "dir"], capsys)
    assert code == codes.REFUSED and out == ""
    assert "so it has no handoffs/ to read from [no-notes-dir]" in err
    assert not handoffs.own_handoffs_dir(create=False).exists()


def test_handoff_dir_asks_handoffs_for_the_current_session(monkeypatch, capsys):
    monkeypatch.setattr(handoffs, "current", lambda *a, **kw: handoffs.Current(
        "lead", Path("/notes/handoffs"), "r-1"))
    code, out, _ = run(["handoff", "dir"], capsys)
    assert (code, out) == (codes.OK, f"{Path('/notes/handoffs')}\n")


def test_handoff_take_takes_this_sessions_waiting_handoff(monkeypatch, capsys, no_notes):
    monkeypatch.setenv("MOXI_COMMS_NAME", "planner@moxi")
    handoffs_dir = handoff_files("2026-10-29-planner.md")
    code, out, _ = run(["handoff", "take"], capsys)
    path = handoffs_dir / "2026-10-29-planner.md"
    assert (code, out) == (codes.OK, f"took {path} (planner)\n")
    code, out, err = run(["handoff", "take", "--json"], capsys)
    assert code == codes.REFUSED and out == "" and "[nothing-waiting]" in err
    handoff_files("2026-10-30-planner.md")
    shown = json.loads(run(["handoff", "take", "--json"], capsys)[1])
    assert shown == {"key": "planner", "path": str(handoffs_dir / "2026-10-30-planner.md"),
                     "folder": str(handoffs_dir), "request_id": None}


def test_handoff_take_with_no_seat_is_refused_and_says_pass_key(capsys, no_notes):
    code, out, err = run(["handoff", "take"], capsys)
    assert code == codes.REFUSED and out == ""
    assert err == ("moxi launcher handoff: this session has no seat [no-seat]\n"
                   "hint: pass --key\n")
    assert not store.path().exists()


def handoff_files(*names: str) -> Path:
    handoffs_dir = handoffs.own_handoffs_dir()
    for name in names:
        (handoffs_dir / name).write_text("done; next\n")
    return handoffs_dir


def test_handoffs_lists_a_keys_files_newest_first_and_which_wait(capsys, no_notes):
    handoffs_dir = handoff_files("2026-10-28-lead.md", "2026-10-29-lead.md",
                           "2026-10-29-lead-2.md", "2026-10-29-other.md")
    conn = store.connect()
    store.add_pick(conn, str(handoffs_dir / "2026-10-29-lead.md"), "lead", "shown")
    conn.close()
    code, out, _ = run(["handoffs", "--key", "lead"], capsys)
    assert code == codes.OK
    assert [line.split() for line in out.splitlines()] == [
        ["2026-10-29", "waiting", str(handoffs_dir / "2026-10-29-lead-2.md")],
        ["2026-10-29", "picked", str(handoffs_dir / "2026-10-29-lead.md")],
        ["2026-10-28", "picked", str(handoffs_dir / "2026-10-28-lead.md")]]
    shown = json.loads(run(["handoffs", "--key", "lead", "--json"], capsys)[1])
    assert [h["waiting"] for h in shown["handoffs"]] == [True, False, False]


def test_handoffs_with_no_launch_log_count_every_file_waiting(capsys, no_notes):
    handoff_files("2026-10-29-lead.md")
    out = run(["handoffs", "--key", "lead"], capsys)[1]
    assert out.split()[:2] == ["2026-10-29", "waiting"]
    assert not store.path().exists()


def test_handoffs_of_this_session_by_its_comms_name(monkeypatch, capsys, no_notes):
    handoff_files("2026-10-29-planner.md")
    monkeypatch.setenv("MOXI_COMMS_NAME", "planner")
    code, out, _ = run(["handoffs"], capsys)
    assert code == codes.OK and "2026-10-29-planner.md" in out


def test_handoffs_with_no_key_is_refused(capsys):
    assert run(["handoffs"], capsys)[0] == codes.REFUSED


def test_handoffs_with_a_key_that_cant_name_a_file_exits_2(capsys):
    assert run(["handoffs", "--key", "../up"], capsys)[0] == codes.USAGE


@pytest.fixture
def project_notes(monkeypatch, tmp_path):
    """notes faked with one handoff folder per project directory, named by its last
    part, so a key's folder depends on where it works."""
    def handoffs_dir(path, *, create=False, override=None):
        found = tmp_path / "notes" / Path(override or path).name / "handoffs"
        if create:
            found.mkdir(parents=True, exist_ok=True)
        return found

    real = modules.available
    real_load = modules.load
    loaded = SimpleNamespace(state=modules.PRESENT, ok=True, reason="",
                             api=SimpleNamespace(handoffs_dir=handoffs_dir))
    monkeypatch.setattr(modules, "available", lambda name: name == "notes" or real(name))
    monkeypatch.setattr(modules, "load", lambda name, interface=None:
                        loaded if name == "notes" else real_load(name, interface=interface))
    return lambda name: handoffs_dir(name, create=True)


def launched(rid: str, cwd: str, *, at: str, **fields) -> None:
    conn = store.connect()
    try:
        store.insert(conn, request_id=rid, by="ann", harness="codex", target="headless",
                     cwd=cwd, values={}, argv=["codex"], env={common.REQUEST_ENV: rid},
                     posture="", at=at, **fields)
    finally:
        conn.close()


def test_handoffs_of_a_key_read_the_dir_of_its_newest_launch(work, project_notes,
                                                               capsys):
    there = project_notes("moxi")
    (there / "2026-11-08-planner.md").write_text("done; next\n")
    (project_notes("work") / "2026-11-09-planner.md").write_text("stale\n")
    launched("r-old", str(work), at="2026-11-01T00:00:00Z", identity="planner@home")
    launched("r-new", "/src/moxi", at="2026-11-05T00:00:00Z", identity="planner@moxi")
    launched("r-other", str(work), at="2026-11-07T00:00:00Z", identity="coder",
             project_key="planner")
    code, out, err = run(["handoffs", "--key", "planner"], capsys)
    assert code == codes.OK
    assert out.split() == ["2026-11-08", "waiting", str(there / "2026-11-08-planner.md")]
    assert err == (f"reading {there}, the handoff folder of planner's newest launch "
                   "(/src/moxi)\n")
    shown = json.loads(run(["handoffs", "--key", "planner", "--json"], capsys)[1])
    assert (shown["folder"], shown["launch"]) == (str(there), "r-new")
    assert [h["path"] for h in shown["handoffs"]] == [str(there / "2026-11-08-planner.md")]


def test_handoffs_of_a_key_with_no_launch_read_this_directorys_dir(work, project_notes,
                                                                     capsys):
    here = project_notes("work")
    (here / "2026-11-09-planner.md").write_text("done; next\n")
    assert not store.path().exists()
    code, out, err = run(["handoffs", "--key", "planner"], capsys)
    assert code == codes.OK and out.split()[2] == str(here / "2026-11-09-planner.md")
    assert err == f"reading {here}: planner has no launch, so this directory's folder\n"
    launched("r-1", "/src/moxi", at="2026-11-05T00:00:00Z", identity="planner-2@moxi",
             preset_kind="seat", preset_name="planners")
    shown = json.loads(run(["handoffs", "--key", "planner", "--json"], capsys)[1])
    assert (shown["folder"], shown["launch"]) == (str(here), None)


def test_handoffs_of_this_session_are_unchanged_by_launches_elsewhere(work, project_notes,
                                                                      monkeypatch, capsys):
    here = project_notes("work")
    (here / "2026-11-09-planner.md").write_text("done; next\n")
    launched("r-1", "/src/moxi", at="2026-11-05T00:00:00Z", identity="planner@moxi")
    monkeypatch.setenv("MOXI_COMMS_NAME", "planner@home")
    code, out, err = run(["handoffs"], capsys)
    assert (code, err) == (codes.OK, "")
    assert out.split() == ["2026-11-09", "waiting", str(here / "2026-11-09-planner.md")]
    shown = json.loads(run(["handoffs", "--json"], capsys)[1])
    assert set(shown) == {"key", "folder", "handoffs"} and shown["folder"] == str(here)


# -- deliver --------------------------------------------------------------------------------


def test_deliver_calls_the_sender_with_its_pid(monkeypatch, capsys):
    seen = {}

    def deliver(request_id, *, pid=None, out=None, turns=None):
        seen.update(request_id=request_id, pid=pid)
        return 75
    monkeypatch.setattr(first, "deliver", deliver)
    assert cli.main(["deliver", "r-1", "--pid", "4242"]) == 75
    assert seen == {"request_id": "r-1", "pid": 4242}


def test_deliver_of_an_unknown_launch_exits_3(capsys):
    code, out, _ = run(["deliver", "r-1", "--pid", "1"], capsys)
    assert code == codes.REFUSED and out == "no launch r-1 in the launch log\n"


def refusal(path="launcher.db"):
    """The core's refusal of a launch log that this code may not upgrade."""
    return core_store.StoreUpgradeRefused(path, 11, 12, SimpleNamespace(kind="loose"), None)


def test_a_launch_log_this_code_may_not_upgrade_is_refused_with_its_own_words(
        monkeypatch, capsys):
    def refused(*args, **kwargs):
        raise refusal()
    monkeypatch.setattr(store, "connect", refused)
    code, _, err = run(["deliver", "r-1", "--pid", "1"], capsys)
    line, hint = err.splitlines()
    assert code == codes.REFUSED == 3
    assert line == f"moxi launcher deliver: {refusal()} [store-upgrade-refused]"
    assert "a newer" not in line and "Nothing was changed" in line
    assert hint == ("hint: use or upgrade the installed Moxi, or set "
                    "MOXI_CHECKOUT_STORE_UPGRADE=1 for this command")


#: The launcher's entries, and comms' wrappers that start agents: each takes the core's
#: upgrade answer out of its environment as it is imported, before its own code runs.
ENTRIES = ("moxi-comms-claude", "moxi-comms-codex", "moxi-comms-opencode", "moxi-comms-pi",
           "moxi-comms-shim", "moxi-launcher-job", "moxi-launcher-queue")


@pytest.mark.parametrize("name", ENTRIES)
def test_an_entrys_child_does_not_get_the_upgrade_answer(tmp_path, name):
    child = "import os; print(os.environ.get('MOXI_CHECKOUT_STORE_UPGRADE', 'absent'))"
    file = tmp_path / "entry.py"
    file.write_text(
        "import subprocess, sys\n"
        "from importlib.metadata import entry_points\n"
        f"found = [e for e in entry_points(group='console_scripts') if e.name == {name!r}]\n"
        "if not found:\n    print('not installed')\n    raise SystemExit(0)\n"
        "found[0].load()\n"
        "sys.stdout.flush()\n"
        f"subprocess.run([sys.executable, '-c', {child!r}], check=True)\n")
    env = {**os.environ, "MOXI_CHECKOUT_STORE_UPGRADE": "1"}
    done = subprocess.run([sys.executable, str(file)], env=env, text=True,
                          capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr
    if done.stdout.strip() == "not installed":
        pytest.skip(f"{name} is not installed")
    assert done.stdout.splitlines()[-1] == "absent"


def test_deliver_into_a_newer_launch_log_is_refused(monkeypatch, capsys):
    def too_new(*args, **kwargs):
        raise core_store.StoreTooNew("launcher.db", 9, 1)
    monkeypatch.setattr(store, "connect", too_new)
    code, _, err = run(["deliver", "r-1", "--pid", "1"], capsys)
    assert code == codes.REFUSED and "[store-too-new]" in err


def test_moxi_launcher_runs_the_deliverer_through_the_cores_command(tmp_path):
    """`moxi launcher deliver`, the command the detached deliverer runs, reaches this
    CLI through the core's dispatch."""
    moxi = shutil.which("moxi", path=str(Path(sys.executable).parent))
    if moxi is None:
        pytest.skip("this environment has no moxi script")
    done = subprocess.run([moxi, "launcher", "deliver", "r-1", "--pid", "1"],
                          capture_output=True, text=True, timeout=60, env=dict(os.environ),
                          cwd=str(tmp_path))
    assert done.returncode == codes.REFUSED, done.stderr
    assert done.stdout == "no launch r-1 in the launch log\n"


def test_the_deliverer_argv_is_a_command_this_cli_parses():
    argv = first.deliverer_argv("r-1", 4242)
    args = cli.parse(argv[2:])
    assert (args.verb, args.request_id, args.pid) == ("deliver", "r-1", 4242)


# -- the catalog prints every key a preset takes ------------------------------------------

def _printed(capsys, *argv: str) -> str:
    assert cli.main(["catalog", *argv]) == codes.OK
    return capsys.readouterr().out


def _sections(text: str) -> dict[str, list[str]]:
    """The printed text's lines by group, each group's heading a line of its own."""
    out: dict[str, list[str]] = {}
    group = None
    for line in text.splitlines():
        if not line.startswith(" "):
            group = line
            out.setdefault(group, [])
        elif group is not None:
            out[group].append(line)
    return out


def _entries(lines: list[str]) -> dict[str, str]:
    """Each printed row or key by its name: its line and the facts line under it."""
    out: dict[str, str] = {}
    name = None
    for line in lines:
        if line.startswith("      ") and name is not None:
            out[name] += "\n" + line
        elif line.startswith("  ") and not line.startswith("   "):
            name = line.split()[0]
            out[name] = line
    return out


def _compared(module) -> set[str]:
    """Every name `module`'s code compares a key with, looks a value up by or keys a
    table with."""
    import ast
    import inspect

    found: set[str] = set()

    def text(node) -> None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.add(node.value)
        elif isinstance(node, ast.Name) and isinstance(getattr(module, node.id, None), str):
            found.add(getattr(module, node.id))
        elif isinstance(node, ast.Name) and isinstance(
                getattr(module, node.id, None), (tuple, frozenset)):
            found.update(v for v in getattr(module, node.id) if isinstance(v, str))
        elif isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            for item in node.elts:
                text(item)

    for node in ast.walk(ast.parse(inspect.getsource(module))):
        if isinstance(node, ast.Compare):
            for side in (node.left, *node.comparators):
                text(side)
        elif isinstance(node, ast.Subscript):
            text(node.slice)
        elif isinstance(node, ast.Dict):
            for key in node.keys:
                if key is not None:
                    text(key)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "get" and node.args:
            text(node.args[0])
    return {name for name in found if name.isidentifier() and name.islower()}


@pytest.mark.parametrize("harness", [h for h in catalog.HARNESSES
                                     if h not in ("codex",)])
@pytest.mark.parametrize("start", ["fork", "fresh"])
def test_every_key_the_child_check_takes_is_printed(capsys, monkeypatch, harness, start):
    from test_page_child_preset import accepted, child_install  # noqa: F401

    from moxi_launcher import children

    monkeypatch.setattr(children, "_module_entries", lambda entries: list(entries or ()))
    keys, report, lists = accepted(harness, start)
    rows = _entries(_sections(_printed(capsys, harness))[harness]
                    + _sections(_printed(capsys, harness))["launcher"])
    child = _entries(_sections(_printed(capsys, "presets"))["child"])
    assert sorted(k for k in keys if k not in rows and k not in child) == []
    assert sorted(k for k in report if f"report.{k}" not in child) == []
    assert sorted(k for k in lists if k not in child) == []


@pytest.mark.parametrize("harness", [h for h in catalog.HARNESSES
                                     if h not in ("codex",)])
@pytest.mark.parametrize("start", ["fork", "fresh"])
def test_every_value_the_child_check_takes_is_printed_with_its_key(capsys, harness, start):
    from test_page_child_preset import accepted, closed_lists, refused_as_no_value

    from moxi_launcher import children

    printed = _sections(_printed(capsys, harness))
    entries = {**_entries(printed["launcher"]), **_entries(printed[harness]),
               **_entries(_sections(_printed(capsys, "presets"))["child"])}

    def listed(name: str) -> set[str]:
        entry = entries.get(name, "")
        return set(_listed(entry)) if "values: " in entry else set()

    wrong = []
    for name, taken in sorted(closed_lists(harness, start).items()):
        wrong += [f"{name}: {v} is taken, not printed"
                  for v in sorted(taken - listed(name))]
    keys, report, _lists = accepted(harness, start)
    shown = {*keys, *(f"report.{name}" for name in report)}
    if start == "fork":
        shown -= set(children.FORK_UNUSED)
    for name in sorted(shown):
        wrong += [f"{name}: {v} is printed, refused as no value of it"
                  for v in sorted(listed(name))
                  if refused_as_no_value(harness, start, name,
                                         {"true": True, "false": False}.get(v, v))]
    assert wrong == [], "\n".join(wrong)


def _write_presets(text: str) -> None:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


def _unknown(problems, where: str) -> set[str]:
    return {str(p.key) for p in problems if p.where == where and p.code == "unknown-key"}


@pytest.mark.parametrize("harness", catalog.HARNESSES)
def test_every_key_a_seat_a_project_and_defaults_take_is_printed(capsys, harness):
    names = _compared(presets) | {row.name for h in catalog.HARNESSES
                                  for row in (*catalog.launcher(), *catalog.load(h))}
    names -= {"harness", "child"}
    body = "".join(f'{name} = "x"\n' for name in sorted(names))
    _write_presets(f'[defaults]\n{body}\n[seat.probe]\nharness = "{harness}"\n{body}\n'
                   f'[project.probe]\nharness = "{harness}"\n{body}')
    found = presets.check(available=lambda _m: True)
    printed = _sections(_printed(capsys, harness))
    rows = {**_entries(printed["launcher"]), **_entries(printed[harness])}
    every = _sections(_printed(capsys))
    any_rows = {name for group in every.values() for name in _entries(group)}
    kinds = _sections(_printed(capsys, "presets"))
    for kind, where, printed_rows in (("seat", "seat.probe", rows),
                                      ("project", "project.probe", rows),
                                      ("defaults", "defaults", any_rows)):
        taken = names - _unknown(found, where)
        own = _entries(kinds[kind])
        assert sorted(n for n in taken if n not in printed_rows and n not in own) == [], kind


def test_every_key_a_rotation_entry_and_its_tables_take_is_printed(capsys):
    from moxi_launcher import rotation

    names = sorted(_compared(rotation) | _compared(presets))
    body = "".join(f'{name} = "x"\n' for name in names if name not in ("limit",
                                                                       "fork_base"))
    _write_presets(f'[rotation.claude]\n{body}\n[rotation.claude.limit]\n{body}\n'
                   f'[[rotation.claude.fork_base]]\n{body}')
    found = presets.read()
    problems = [p for item in rotation.entries(found)
                for p in rotation.check_entry(item, found, available=lambda _m: True)]
    unknown = {str(p.key) for p in problems if p.code == "unknown-key"}
    ignored = {str(p.key) for p in problems if p.code == rotation.IGNORED}
    printed = _entries(_sections(_printed(capsys, "presets"))["rotation"])
    taken = {n for n in names if n not in unknown} | {"limit", "fork_base"}
    assert sorted(n for n in taken if n not in printed) == []
    for name in names:
        if f"limit.{name}" not in unknown and name not in ("limit", "fork_base"):
            assert f"limit.{name}" in printed, name
        if f"fork_base[0].{name}" not in unknown and name not in ("limit", "fork_base"):
            assert f"fork_base.{name}" in printed, name
    for key in ignored:
        name = key.rsplit(".", 1)[-1]
        assert "ignored" in printed[f"fork_base.{name}"]


def _usage_check():
    """usage's own limit-rule check, through the launcher's way to usage."""
    pytest.importorskip("moxi_usage.api", reason="usage is not installed")
    from moxi_launcher import room

    api = room.usage_api()
    if api is None:
        pytest.skip("usage offers no room interface here")
    return room.rule_checker(api)


def _listed(entry: str) -> list[str]:
    """The `values:` list of a printed entry's facts line."""
    facts = entry.split("\n", 1)[1]
    return facts.split("values: ", 1)[1].split(";")[0].split(", ")


def test_the_plans_printed_for_a_limit_are_those_usages_check_takes(capsys):
    check = _usage_check()
    printed = _entries(_sections(_printed(capsys, "presets"))["rotation"])
    plans = _listed(printed["limit.plan"])
    for harness in catalog.HARNESSES:
        refused = check(harness, {"plan": harness})
        assert (harness in plans) == (refused == []), (harness, refused)
    data = json.loads(_printed(capsys, "presets", "--json"))
    entry = {e["name"]: e for e in data["rotation"]}["limit.plan"]
    assert entry["values"] == plans and entry["unlisted"] is None


def test_the_plans_of_a_limit_are_not_listed_and_say_why_without_usage(capsys,
                                                                     monkeypatch):
    from moxi_launcher import room, rotation

    monkeypatch.setattr(room, "usage_api", lambda: None)
    printed = _entries(_sections(_printed(capsys, "presets"))["rotation"])
    assert "values: not listed here (needs usage, which is not installed)" \
        in printed["limit.plan"]

    def slow(_harness, _rule):
        raise TimeoutError("no answer in 10.0 s")

    assert rotation.plan_values(slow) == (
        None, "usage's check did not answer: no answer in 10.0 s")


def _a_value_outside(spec):
    """One value just past a key's bounds or beside its values, which its check refuses."""
    if spec.values:
        return "not-one-of-them"
    return (spec.high + 1) if spec.high is not None else (spec.low - 1)


def _values_to_try(spec) -> list[object]:
    """Every value a key's definition prints: its values, both ends of its bounds and its
    default when set."""
    found: list[object] = [*spec.values]
    found += [end for end in (spec.low, spec.high) if end is not None]
    if spec.default not in (None, "", []):
        found.append(spec.default)
    return found


def test_every_limit_value_and_bound_printed_is_one_usages_check_takes():
    import tomllib

    from moxi_launcher import rotation

    check = _usage_check()
    for name, spec in rotation.LIMIT_KEYS.items():
        assert not any("unknown field" in p for p in check("claude", {name: []})), name
        for value in _values_to_try(spec):
            assert check("claude", {name: value}) == [], (name, value)
        for example in spec.examples:
            mark = tomllib.loads(f"m = {example}")["m"]
            assert check("claude", {name: [mark]}) == [], (name, example)
        if spec.values or spec.low is not None or spec.high is not None:
            assert check("claude", {name: _a_value_outside(spec)}) != [], name
    assert any("unknown field" in p for p in check("claude", {"not_a_limit_key": 1}))


def _entry_problems(values: dict) -> list[str]:
    from moxi_launcher import rotation

    body = "".join(f"{key} = {catalog.toml_literal(value)}\n"
                   for key, value in values.items() if key != "fork_base")
    tables = "".join(f"[[rotation.claude.fork_base]]\n"
                     + "".join(f"{k} = {catalog.toml_literal(v)}\n" for k, v in base.items())
                     for base in values.get("fork_base", ()))
    _write_presets(f"[rotation.claude]\n{body}\n{tables}")
    found = presets.read()
    return [f"{p.key}: {p.problem}" for item in rotation.entries(found)
            for p in rotation.check_entry(item, found, available=lambda _m: True,
                                          check_rule=lambda _h, _r: [])
            if p.level == rotation.ERROR]


def test_every_rotation_value_and_bound_printed_is_one_the_rotation_check_takes():
    from moxi_launcher import rotation

    assert _entry_problems({}) == []
    for name, spec in rotation.KEYS.items():
        if spec.kind == "table":
            continue
        for value in _values_to_try(spec):
            assert _entry_problems({name: value}) == [], (name, value)
        if spec.values or spec.low is not None or spec.high is not None:
            assert _entry_problems({name: _a_value_outside(spec)}) != [], name
    base = {"work": "build"}
    for name, spec in rotation.FORK_BASE_KEYS.items():
        if spec.low is None and spec.high is None and not spec.values:
            continue
        for value in _values_to_try(spec):
            said = [p for p in _entry_problems({"fork_base": [{**base, name: value}]})
                    if f"fork_base[0].{name}" in p]
            assert said == [], (name, value)
        assert [p for p in _entry_problems({"fork_base": [
            {**base, name: _a_value_outside(spec)}]}) if f"fork_base[0].{name}" in p], name


def test_every_danger_mark_and_shipped_default_is_printed(capsys):
    every = _sections(_printed(capsys))
    for group, lines in every.items():
        if group not in (catalog.LAUNCHER, *catalog.HARNESSES):
            continue
        rows = _entries(lines)
        found = catalog.launcher() if group == catalog.LAUNCHER else catalog.load(group)
        for row in found:
            entry = rows[row.name]
            for value in row.danger:
                assert value in entry.split("can do harm")[1], (group, row.name)
            if row.type == "enum":
                for value in row.values:
                    assert value in entry, (group, row.name, value)
            if catalog.is_set(row.default):
                assert "default: " + catalog.toml_literal(row.default) in entry, row.name


def test_a_row_a_preset_cannot_set_is_printed_with_why_and_not_counted(capsys):
    printed = _sections(_printed(capsys, "claude"))
    lines = printed["claude"]
    rows = _entries(lines)
    owned = [r for r in catalog.load("claude") if r.owned]
    assert owned and all("set by the launcher" in rows[r.name] for r in owned)
    settable = [r for r in catalog.load("claude")
                if catalog.describe(r)["option"] and catalog.describe(r)["offered"]]
    assert f"  {len(settable)} of these rows a preset can set here" in "\n".join(lines)


def test_yours_shows_the_value_your_defaults_set_and_writes_nothing(capsys):
    _write_presets('[defaults]\nmodel = "opus"\n')
    before = presets.path().read_bytes()
    rows = _entries(_sections(_printed(capsys, "claude"))["claude"])
    assert 'yours: "opus"' in rows["model"]
    assert "yours:" not in rows["effort"]
    assert "for example: fable, opus, sonnet" in rows["model"]
    assert presets.path().read_bytes() == before


def _look_ups(capsys) -> list[str]:
    """Every `values here:` command the catalog prints, its note left off."""
    text = _printed(capsys) + _printed(capsys, "presets")
    return sorted({line.split("values here: ")[1].split(" (needs")[0].split(";")[0]
                   for line in text.splitlines() if "values here: " in line})


def names_of_modules() -> set[str]:
    """The modules installed here, as the core's public `modules.installed` lists them."""
    from moxi import modules

    return {entry.name for entry in modules.installed()}


def module_of(command: str) -> str | None:
    """The module a `moxi` look-up's verb belongs to; None for a core verb or another
    program."""
    from moxi import names

    words = command.split()
    if len(words) < 2 or words[0] != "moxi" or not names.is_module_name(words[1]) \
            or names.is_reserved(words[1]):
        return None
    return words[1]


def ask_help(capsys, commands: list[str], installed: set[str]) -> list[str]:
    """Run each `moxi` look-up with `--help`, skipping one whose module isn't installed;
    each must exit 0. The commands asked, in order."""
    import moxi.cli

    asked = []
    for command in commands:
        words = command.split()
        module = module_of(command)
        if words[0] != "moxi" or module is not None and module not in installed:
            continue
        try:
            code = moxi.cli.main([*words[1:], "--help"])
        except SystemExit as exc:
            code = exc.code
        assert code in (0, None), command
        capsys.readouterr()
        asked.append(command)
    return asked


def test_every_look_up_that_starts_with_moxi_answers_help(capsys):
    commands = _look_ups(capsys)
    assert {"moxi projects list", "moxi slots list", "moxi config moxi"} <= set(commands)
    asked = ask_help(capsys, commands, names_of_modules())
    assert "moxi config moxi" in asked


def test_a_look_up_of_a_module_not_installed_is_skipped_and_one_present_is_asked(
        capsys, monkeypatch):
    import moxi.cli

    assert "launcher" in names_of_modules()
    monkeypatch.setattr(moxi.cli, "main", lambda argv: 0)
    commands = _look_ups(capsys)
    asked = ask_help(capsys, commands, {"launcher", "slots"})
    assert "moxi projects list" not in asked
    assert {"moxi slots list", "moxi config moxi"} <= set(asked)
    assert module_of("moxi config moxi") is None
    assert module_of("moxi projects list") == "projects"


def test_a_look_up_whose_module_is_not_here_is_printed_and_says_so(capsys, monkeypatch):
    from moxi_launcher import slots

    monkeypatch.setattr(slots, "links", lambda name: name != "projects")
    rows = _entries(_sections(_printed(capsys))["launcher"])
    assert "values here: moxi projects list (needs projects, which is not installed)" \
        in rows["project"]


def test_catalog_json_for_one_harness_only_gains_fields(capsys):
    data = json.loads(_printed(capsys, "claude", "--json"))
    assert list(data) == ["launcher", "claude"]
    row = {r["name"]: r for r in data["claude"]}["permission_mode"]
    assert {"label", "group", "danger", "items", "since", "look_up"} <= set(row)
    assert "bypassPermissions" in row["danger"]
    every = json.loads(_printed(capsys, "--json"))
    assert set(every["presets"]) == {"seat", "project", "defaults", "child", "rotation"}
    assert json.loads(_printed(capsys, "presets", "--json")) == every["presets"]
