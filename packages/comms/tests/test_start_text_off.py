"""A launch that goes without comms' start text (`context.leaves_start_text_out`): what
each wrapper writes, hands its host and says in its plan, what the spec of a Windows
adapter keeps of it, and what a session's record holds. `test_codex_turns_host.py` and
`test_opencode_hosted.py` run such launches over turns' real hosts."""

from __future__ import annotations

import json
import os
from pathlib import Path

import moxi_turns
import pytest

from moxi import exit as moxi_exit
from moxi_comms import cli, context
from moxi_comms.adapters import (acp_wrapper, codex, codex_wrapper, hosted_wrapper,
                                 opencode_hosted, opencode_record, opencode_roster,
                                 opencode_wrapper)

SEAT = "Seat instructions here.\n"
#: Each wrapper's command, up to the words a test adds.
WRAPPERS = {
    "acp": ["acp", "--harness", "muse", "--name", "worker"],
    "codex": ["codex", "--name", "worker"],
    "opencode": ["opencode", "--name", "worker"],
    "terminal": ["terminal", "--harness", "grok", "--name", "worker"],
}
#: The wrappers that take the caller's own instructions file.
TAKES_INSTRUCTIONS = ("acp", "codex", "opencode", "terminal")


@pytest.fixture
def comms_off(monkeypatch):
    monkeypatch.setenv(moxi_turns.START_TEXT_OFF_ENV, '["memory", "comms"]')


def tail_of(which: str) -> list:
    return ["--", "grok"] if which == "terminal" else []


def dry_run(which: str, capsys, *words) -> tuple[str, str, list]:
    """The wrapper's dry run: what it printed on each stream, and its host's line."""
    code = cli.main([*WRAPPERS[which], *words, "--dry-run", *tail_of(which)],
                    prog="moxi comms")
    said = capsys.readouterr()
    assert code == moxi_exit.OK, said.err
    (line,) = [ln for ln in said.out.splitlines() if ln.startswith("  launch ")]
    return said.out, said.err, line.split()[1:]


def plan_of(which: str, cwd, *words):
    """The wrapper's module and its planned launch."""
    argv = [*WRAPPERS[which][1:], *words]
    if which == "codex":
        return codex_wrapper, codex_wrapper.plan(
            codex_wrapper.build_parser().parse_args(argv), cwd=str(cwd))
    if which == "opencode":
        return opencode_wrapper, opencode_wrapper.plan(
            opencode_wrapper.build_parser().parse_args(argv), cwd=str(cwd))
    if which == "terminal":
        args = acp_wrapper.terminal_args([*argv, *tail_of(which)])
        return acp_wrapper, acp_wrapper.plan(args, check_profile=lambda *_: None,
                                             host=acp_wrapper.TERMINAL)
    return acp_wrapper, acp_wrapper.plan(acp_wrapper.build_parser().parse_args(argv))


def started(which: str, cwd, monkeypatch, *words):
    """The launch after its start up to the host's: `(launch, the host's argv)`."""
    module, launch = plan_of(which, cwd, *words)
    seen = {}

    def shared(_item, _binary, argv, _env, **kw):
        kw["after_bind"]()
        seen["argv"] = argv
        return 0

    monkeypatch.setattr(hosted_wrapper, "launch", shared)
    assert module.start(launch, "/bin/host", roster={}) == 0
    return launch, seen["argv"]


# --------------------------------------------------------------------------- the answer

@pytest.mark.parametrize("stamp, off", [
    (None, False), ("", False), ("[]", False), ('["memory"]', False), ("comms", False),
    ('"comms"', False), ('["comms"]', True), ('["memory", "comms"]', True),
])
def test_comms_text_is_left_out_only_where_the_launch_names_comms(stamp, off):
    env = {} if stamp is None else {moxi_turns.START_TEXT_OFF_ENV: stamp}
    assert context.leaves_start_text_out(env) is off


def test_nothing_is_left_out_beside_a_turns_that_does_not_read_the_names(monkeypatch):
    env = {moxi_turns.START_TEXT_OFF_ENV: '["comms"]'}
    monkeypatch.setattr(moxi_turns, "start_text_off", None)
    assert context.leaves_start_text_out(env) is False


# --------------------------------------------------------------------------- the wrappers

@pytest.mark.parametrize("which", sorted(WRAPPERS))
def test_with_comms_off_and_no_instructions_the_host_gets_no_file(
        which, tmp_path, monkeypatch, comms_off):
    monkeypatch.chdir(tmp_path)
    launch, argv = started(which, tmp_path, monkeypatch)
    assert "--instructions-file" not in argv
    assert not launch.writes_layer_one and not launch.instructions.exists()


@pytest.mark.parametrize("which", TAKES_INSTRUCTIONS)
def test_with_comms_off_the_callers_instructions_reach_the_host_as_written(
        which, tmp_path, monkeypatch, comms_off):
    monkeypatch.chdir(tmp_path)
    seat = tmp_path / "seat.md"
    seat.write_text(SEAT, encoding="utf-8")
    launch, argv = started(which, tmp_path, monkeypatch, "--instructions-file", "seat.md")
    assert argv.count("--instructions-file") == 1
    given = Path(argv[argv.index("--instructions-file") + 1])
    assert given.is_absolute() and given.read_text(encoding="utf-8") == SEAT
    assert not launch.instructions.exists()


def test_with_comms_off_extra_instruction_files_still_reach_opencode(
        tmp_path, monkeypatch, comms_off):
    extra = tmp_path / "extra.md"
    extra.write_text("EXTRA")
    _launch, argv = started("opencode", tmp_path, monkeypatch, "--instruction-file",
                            str(extra))
    assert argv[-2:] == ["--instruction-file", str(extra)]
    assert "--instructions-file" not in argv


@pytest.mark.parametrize("stamp", [None, '["memory"]'])
@pytest.mark.parametrize("which", sorted(WRAPPERS))
def test_without_comms_among_the_names_the_host_gets_layer_one_unchanged(
        which, stamp, tmp_path, monkeypatch):
    if stamp is not None:
        monkeypatch.setenv(moxi_turns.START_TEXT_OFF_ENV, stamp)
    monkeypatch.chdir(tmp_path)
    launch, argv = started(which, tmp_path, monkeypatch)
    assert argv[argv.index("--instructions-file") + 1] == str(launch.instructions)
    assert launch.instructions.read_text(encoding="utf-8") == codex.layer_one_text(
        {}, launch.comms_path or context.BARE_COMMS, path_class=launch.comms_path_class)


# --------------------------------------------------------------------------- the dry run

@pytest.mark.parametrize("which", sorted(WRAPPERS))
def test_the_dry_run_says_comms_text_is_off_and_names_no_file(
        which, tmp_path, capsys, monkeypatch, comms_off):
    monkeypatch.chdir(tmp_path)
    out, err, words = dry_run(which, capsys)
    assert hosted_wrapper.START_TEXT_OFF_LINE in out.splitlines()
    assert "--instructions-file" not in words
    assert "layer one" not in out + err
    assert not list(hosted_wrapper.sessions_dir().glob("*/instructions.md"))


@pytest.mark.parametrize("which", TAKES_INSTRUCTIONS)
def test_the_dry_run_names_the_callers_own_file(which, tmp_path, capsys, monkeypatch,
                                                comms_off):
    monkeypatch.chdir(tmp_path)
    seat = tmp_path / "seat.md"
    seat.write_text(SEAT, encoding="utf-8")
    out, _err, words = dry_run(which, capsys, "--instructions-file", str(seat))
    assert words[words.index("--instructions-file") + 1] == str(seat)
    (told,) = [ln for ln in out.splitlines() if ln.startswith("  instructions ")]
    assert "caller" in told and f"({len(SEAT)} chars)" in told
    assert "layer one" not in out


@pytest.mark.parametrize("which", ["codex", "opencode"])
def test_a_launch_with_no_own_moxi_says_nothing_of_a_layer_one_it_does_not_write(
        which, tmp_path, capsys, monkeypatch, comms_off):
    monkeypatch.chdir(tmp_path)
    module, planned = plan_of(which, tmp_path)
    planned.comms_path = None
    monkeypatch.setattr(module, "plan", lambda *_a, **_k: planned)
    _out, err, _words = dry_run(which, capsys)
    assert "layer one" not in err


@pytest.mark.parametrize("which", sorted(WRAPPERS))
def test_the_dry_run_says_nothing_of_start_texts_when_none_is_off(
        which, tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    out, _err, words = dry_run(which, capsys)
    assert "start text" not in out and "--instructions-file" in words


# --------------------------------------------------------------- the Windows adapter's spec

@pytest.mark.parametrize("off", [False, True])
@pytest.mark.parametrize("which", sorted(WRAPPERS))
def test_the_adapter_a_spec_starts_knows_whether_layer_one_was_written(
        which, off, tmp_path, monkeypatch):
    if off:
        monkeypatch.setenv(moxi_turns.START_TEXT_OFF_ENV, '["comms"]')
    module, launch = plan_of(which, tmp_path)
    monkeypatch.delenv(moxi_turns.START_TEXT_OFF_ENV, raising=False)
    if module is acp_wrapper:
        spec = acp_wrapper.adapter_spec(launch.agent, launch, 42, 1.5)
        back = acp_wrapper.launch_of(json.loads(json.dumps(spec)), dict(os.environ))
        assert back.host is launch.host
        adapter = acp_wrapper.make_adapter(back, back.agent, 42)
        assert adapter.layer_one is not off
    else:
        back = module.launch_of(json.loads(json.dumps(module.launch_spec(launch))))
    assert (back.start_text_off, back.writes_layer_one) == (off, not off)
    assert (back.key, back.comms_path) == (launch.key, launch.comms_path)


def test_claude_code_over_acp_is_given_no_layer_one_by_its_wrapper_either_way(
        monkeypatch):
    args = acp_wrapper.build_parser().parse_args(["--harness", "claude", "--name", "w"])

    def planned():
        return acp_wrapper.plan(args, check_profile=lambda *_: None)

    assert not planned().writes_layer_one
    monkeypatch.setenv(moxi_turns.START_TEXT_OFF_ENV, '["comms"]')
    item = planned()
    assert not item.writes_layer_one
    assert "--instructions-file" not in item.host_argv("host")


# --------------------------------------------------------------------------- the record

def test_an_opencode_record_drops_an_earlier_launchs_hash_and_takes_a_new_one(tmp_path):
    """The session file outlives a launch: a launch without layer one leaves no mark of
    an earlier one's, and a later launch with it marks its own."""
    path = opencode_roster.session_path("worker")
    agent = opencode_roster.OpenCodeAgent(
        qualified="worker", name="worker", scope="global", cwd=str(tmp_path),
        session_file=path, models=[], directors=[])

    def write(*, layer_one: bool) -> dict:
        adapter = opencode_hosted.OpenCodeHostedAdapter(agent, layer_one=layer_one)
        adapter._record_write("ses-1", adapter._born_with_record())
        return opencode_record.read_record(path)

    told = write(layer_one=True)["layer_one"]
    opencode_record.add_status(path, "a line")
    without = write(layer_one=False)
    assert "layer_one" not in without
    assert without["session_id"] == "ses-1" and without["status"][0]["text"] == "a line"
    assert write(layer_one=True)["layer_one"] == told
