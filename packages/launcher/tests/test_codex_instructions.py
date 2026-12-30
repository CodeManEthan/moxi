"""A Codex seat's instructions under turns' host: they go to the host as the thread's
developer instructions, in the launch's run file, and the seat listener's start row keeps
the identity block and the launch lines. With a comms whose wrapper takes no instructions
file, and for a launch stored before the launcher recorded the way, they stay in the
start row. Every compose records the way or takes the record out, so a replay never
leaves the instructions in neither place."""

from __future__ import annotations

import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from launcher_fake_harness import Harness
from moxi import modules
from moxi_dev.testing import toml_string
from moxi_launcher import (api, compose, listen_codex, listeners, presets, start_count,
                           start_preview, store, targets)
from moxi_launcher.compose import codex, common
from moxi_launcher.compose.common import Context

HOST = "/bin/codex-host"
OWN = "Read the team's notes first."
#: A seat text several times the start context's whole room, with a line only its end holds.
LONG = "".join(f"seat line {n}: keep this.\n" for n in range(1200)) + "THE LAST LINE"
MARK = common.INSTRUCTIONS_HOSTED
WINDOW_CLEAR = "MOXI_TURNS_CODEX_WINDOW_CLEAR_FILE"
THREAD = "7c6d5e4f-3a2b-4c1d-9e8f-0a1b2c3d4e5f"


def ctx(**fields) -> Context:
    base = {"request_id": "r1", "session_id": None, "actor": "ann",
            "runs_dir": "/state/runs", "moxi": "moxi", "host": HOST,
            "modules": frozenset({"turns", "comms"}), "comms_codex": True,
            "comms_codex_instructions": True}
    base.update(fields)
    return Context(**base)


def values(**more):
    return {"harness": "codex", "cwd": "/work", **more}


RUN_FILE = str(Path("/state/runs") / "r1.codex.md")


# -- the composer ---------------------------------------------------------------------------

def test_an_unnamed_host_launch_names_its_run_file_on_the_hosts_line():
    got = codex.compose(values(), ctx(instructions=f"\n{OWN}\n\n", brief="go"))
    assert got.mode == "host" and got.argv[0] == HOST
    assert got.argv[-2:] == ("--instructions-file", RUN_FILE)
    assert got.instructions_file == common.PromptFile(RUN_FILE, f"{OWN}\n")
    assert got.values[MARK] is True
    assert not [line for line in got.warnings if "instructions" in line]


def test_a_named_launch_gives_the_file_to_comms_wrapper_after_the_hosts_flags():
    got = codex.compose(values(identity="coder", scope="moxi", model="gpt-5"),
                        ctx(instructions=OWN))
    argv = list(got.argv)
    assert argv[:7] == ["moxi", "comms", "codex", "--name", "coder", "--scope", "moxi"]
    assert argv[-2:] == ["--instructions-file", RUN_FILE]
    assert argv.index("--model") < argv.index("--instructions-file")
    assert got.instructions_file.text == f"{OWN}\n" and got.values[MARK] is True


def test_a_headless_named_launch_passes_the_file_before_its_headless_words():
    got = codex.compose(values(identity="coder", target="headless"),
                        ctx(instructions=OWN, brief="go", comms_headless=True))
    argv = list(got.argv)
    assert argv[argv.index("--instructions-file") + 1] == RUN_FILE
    assert argv.index("--instructions-file") < argv.index("--headless")
    assert argv.count("--instructions-file") == 1
    assert WINDOW_CLEAR not in got.env


def test_a_windowless_unnamed_launch_passes_the_file_before_no_window(monkeypatch):
    monkeypatch.setattr(presets, "unix_sockets", lambda: True)
    monkeypatch.setattr(presets, "codex_host_refusal", lambda: None)
    got = codex.compose(values(target="headless"), ctx(instructions=OWN, brief="go"))
    assert got.mode == "host"
    assert got.argv[-3:] == ("--instructions-file", RUN_FILE, "--no-window")
    assert WINDOW_CLEAR not in got.env


def test_another_launch_does_not_inherit_the_windows_clear_file():
    got = codex.compose(values(), ctx())
    env = common.child_env({WINDOW_CLEAR: RUN_FILE}, got, modules.session_env())
    assert WINDOW_CLEAR not in env


@pytest.mark.parametrize("text", [None, "", " \n "])
def test_a_launch_with_no_instructions_passes_no_file_and_records_nothing(text):
    got = codex.compose(values(**{MARK: True}), ctx(instructions=text))
    assert got.instructions_file is None and "--instructions-file" not in got.argv
    assert MARK not in got.values


def test_a_named_launch_whose_comms_takes_no_file_is_as_it_was():
    """An older comms: no file, no flag, no record, so the start row gives the text."""
    old = codex.compose(values(identity="coder"),
                        ctx(instructions=OWN, comms_codex_instructions=False))
    assert old.instructions_file is None and "--instructions-file" not in old.argv
    assert MARK not in old.values
    assert WINDOW_CLEAR not in old.env
    new = codex.compose(values(identity="coder"), ctx(instructions=OWN))
    assert [word for word in new.argv if word not in ("--instructions-file", RUN_FILE)] == \
        list(old.argv)
    assert {k: v for k, v in new.values.items() if k != MARK} == dict(old.values)
    assert {key: value for key, value in new.env.items() if key != WINDOW_CLEAR} == old.env


def test_an_unnamed_launch_takes_the_file_whatever_comms_says():
    got = codex.compose(values(), ctx(instructions=OWN, comms_codex_instructions=False,
                                      modules=frozenset({"turns"})))
    assert got.values[MARK] is True and got.instructions_file is not None


@pytest.mark.parametrize("stored", [True, False, None])
def test_every_compose_sets_the_record_or_takes_it_out(stored):
    """The values a replay hands the composer may hold an earlier launch's record."""
    given = values(identity="coder") if stored is None else values(identity="coder",
                                                                   **{MARK: stored})
    takes = codex.compose(given, ctx(instructions=OWN))
    lacks = codex.compose(given, ctx(instructions=OWN, comms_codex_instructions=False))
    assert takes.values[MARK] is True
    assert MARK not in lacks.values and lacks.instructions_file is None


def test_outside_the_host_the_instructions_are_not_carried_and_nothing_is_recorded():
    got = codex.compose(values(**{MARK: True}),
                        ctx(instructions=OWN, host=None, modules=frozenset()))
    assert got.mode == "interactive"
    assert got.instructions_file is None and MARK not in got.values
    assert any("can't carry the seat's instructions" in line for line in got.warnings)
    assert not codex.carries_instructions(values(), ctx(host=None, modules=frozenset()))


def test_carries_instructions_follows_the_mode_and_comms():
    assert codex.carries_instructions(values(), ctx())
    assert codex.carries_instructions(values(identity="coder"), ctx())
    assert not codex.carries_instructions(values(identity="coder"),
                                          ctx(comms_codex_instructions=False))
    # A launch the composer refuses carries nothing; the composer gives the refusal.
    assert not codex.carries_instructions(values(identity="coder"),
                                          ctx(comms_codex=False))


def test_the_hosts_instructions_flag_is_still_refused_as_an_extra_flag():
    from moxi_launcher import catalog

    with pytest.raises(catalog.Refused):
        codex.compose(values(**{catalog.EXTRA: ["--instructions-file", "/x.md"]}),
                      ctx(instructions=OWN))


# -- comms' word ----------------------------------------------------------------------------

def test_comms_codex_instructions_follows_comms_constant(monkeypatch):
    for api_, can in ((SimpleNamespace(CODEX_INSTRUCTIONS_FILE=True), True),
                      (SimpleNamespace(CODEX_INSTRUCTIONS_FILE=False), False),
                      (SimpleNamespace(CODEX_RESUME=True), False), (None, False)):
        monkeypatch.setattr(presets, "comms_api", lambda api_=api_: api_)
        assert presets.comms_codex_instructions() is can


def test_the_installed_comms_takes_the_file():
    assert presets.comms_api().CODEX_INSTRUCTIONS_FILE is True
    assert presets.comms_codex_instructions() is True


# -- a whole launch, through the launcher's own resolve ---------------------------------------

@pytest.fixture
def rig(tmp_path, monkeypatch):
    """The fake harnesses on PATH, comms' names free and its wrapper stood in for, turns'
    Codex host stood in for; a work folder. Every `start` row holds the launch its event
    names, without the claim."""
    Harness.on_path(tmp_path, monkeypatch)
    monkeypatch.setattr(api, "_identity_taken", lambda name, scope, replacing=None: None)
    monkeypatch.setattr(compose, "moxi_command", lambda: "moxi-comms-fake")
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    monkeypatch.setattr(presets, "codex_host", lambda: HOST)
    monkeypatch.setattr(listeners, "claim",
                        lambda event, conn: store.get(conn, event.env[listeners.REQUEST_ENV]))
    work = tmp_path / "work"
    work.mkdir()
    return SimpleNamespace(work=work, tmp=tmp_path)


NAMED = {"identity": "worker", "scope": "acme"}


def request(rig, request_id: str = "r1", **typed):
    typed = {"harness": "codex", "brief": "Go.", **typed}
    return api.LaunchRequest(typed=typed, cwd=str(rig.work), request_id=request_id,
                             actor="ann", off_posture=True)


def stored(composition, request_id: str = "r1", **changed):
    """The launch row a launch of `composition` writes, its values changed by `changed`
    (None takes a key out)."""
    start = composition.launch_start
    kept = {**composition.values, **changed}
    kept = {key: value for key, value in kept.items() if value is not None}
    conn = store.connect()
    try:
        return store.insert(
            conn, request_id=request_id, by="ann", harness=composition.harness,
            target=composition.target, cwd=str(composition.values["cwd"]),
            values=kept, argv=composition.argv, env=composition.env,
            posture=start.posture, identity=start.identity, scope=start.scope,
            session_id=THREAD).row
    finally:
        conn.close()


def start_row(row, source: str = "startup") -> str:
    event = SimpleNamespace(event="start", harness="codex", session_id=THREAD,
                            env={listeners.REQUEST_ENV: row.request_id}, source=source,
                            cwd=row.cwd)
    return listen_codex.answer(event)


@pytest.mark.parametrize("typed", [{}, NAMED], ids=["unnamed", "named"])
def test_a_launch_carries_its_instructions_in_the_hosts_file_and_not_in_the_start_row(
        rig, typed):
    seat = rig.tmp / "seat.md"
    seat.write_text(LONG, encoding="utf-8")
    launch = api.preview(request(rig, instructions_file=str(seat), posture="go", **typed))
    assert launch.mode == "host"
    assert launch.instructions_file.text == f"{LONG}\n", "whole, nothing cut"
    at = launch.argv.index("--instructions-file")
    assert launch.argv[at + 1] == launch.instructions_file.path
    assert launch.argv[0] == ("moxi-comms-fake" if typed else HOST)
    assert launch.values[MARK] is True
    assert launch.env[WINDOW_CLEAR] == launch.instructions_file.path
    row = stored(launch)
    for source in ("startup", "resume", "clear", "compact"):
        text = start_row(row, source)
        assert "seat line" not in text and "THE LAST LINE" not in text
        assert text.startswith(common.HEADER) and f"project cwd:   {rig.work}" in text
        assert f"session id:    {THREAD}" in text and "start posture: go" in text
        assert ("worker@acme" in text) is bool(typed)
    assert len(start_row(row)) < 600, "the block and the launch lines only"


def test_the_launch_writes_the_run_file_for_its_owner_only(rig):
    launch = api.preview(request(rig, instructions=OWN))
    path = Path(launch.instructions_file.path)
    assert path.name == "r1.codex.md" and not path.exists(), "a preview writes nothing"
    api._make_files(launch)
    assert path.read_text(encoding="utf-8") == f"{OWN}\n"
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600
    assert common.CODEX_INSTRUCTIONS_SUFFIX in targets.RUN_FILES
    old = time.time() - 40 * 86400
    os.utime(path, (old, old))
    assert path.name in targets.sweep(keep_days=30).removed


def test_with_a_comms_that_takes_no_file_a_named_launch_is_as_it_was(rig, monkeypatch):
    monkeypatch.setattr(presets, "comms_codex_instructions", lambda: False)
    launch = api.preview(request(rig, instructions=OWN, **NAMED))
    assert launch.instructions_file is None and "--instructions-file" not in launch.argv
    assert MARK not in launch.values
    assert start_row(stored(launch)).endswith(OWN)
    # An unnamed launch never goes through comms: the host takes the file itself.
    unnamed = api.preview(request(rig, "r2", instructions=OWN))
    assert unnamed.values[MARK] is True
    assert OWN not in start_row(stored(unnamed, "r2"))


def test_a_launch_stored_before_the_record_gets_its_instructions_from_the_start_row(rig):
    """A session launched by an older launcher is still running: its row has no record,
    its host was given no file, and the start row gives the instructions as before."""
    seat = rig.tmp / "seat.md"
    seat.write_text("From the file.\n", encoding="utf-8")
    launch = api.preview(request(rig, instructions_file=str(seat)))
    row = stored(launch, **{MARK: None})
    assert MARK not in row.values
    assert start_row(row).endswith("From the file.")
    seat.write_text("Changed since.\n", encoding="utf-8")
    assert start_row(row).endswith("Changed since."), "read at each start, as before"
    inline = api.preview(request(rig, "r2", instructions=OWN))
    assert start_row(stored(inline, "r2", **{MARK: False})).endswith(OWN)


@pytest.mark.parametrize("act", ["relaunch", "resume"])
def test_a_launch_stored_with_the_record_replayed_onto_an_older_comms_gets_the_start_row(
        rig, act, monkeypatch):
    """The stored values hold the record, and a replay copies them. Where comms' wrapper
    now takes no file, the replay passes none, so it must take the record out: else the
    instructions would be in neither place."""
    first = api.preview(request(rig, instructions=OWN, **NAMED))
    assert first.values[MARK] is True
    row = stored(first)
    assert OWN not in start_row(row)
    monkeypatch.setattr(presets, "comms_codex_instructions", lambda: False)
    monkeypatch.setattr(presets, "comms_codex_resume", lambda: True)
    again = _replay(rig, row, act)
    assert again.instructions_file is None and "--instructions-file" not in again.argv
    assert MARK not in again.values
    assert start_row(stored(again, "r2")).endswith(OWN)


@pytest.mark.parametrize("act", ["relaunch", "resume"])
@pytest.mark.parametrize("typed", [{}, NAMED], ids=["unnamed", "named"])
def test_a_launch_stored_without_the_record_replayed_now_takes_the_hosts_file(
        rig, act, typed, monkeypatch):
    monkeypatch.setattr(presets, "comms_codex_resume", lambda: True)
    first = api.preview(request(rig, instructions=OWN, **typed))
    row = stored(first, **{MARK: None})
    again = _replay(rig, row, act)
    assert again.values[MARK] is True
    assert again.instructions_file.text == f"{OWN}\n"
    assert Path(again.instructions_file.path).name == "r2.codex.md"
    assert OWN not in start_row(stored(again, "r2"))


def _replay(rig, row, act: str):
    if act == "resume":
        asked = api.ReplayRequest(row, resume_of=row.request_id, session_id=THREAD,
                                  request_id="r2")
    else:
        handoff = rig.tmp / "handoff.md"
        handoff.write_text("Continue.", encoding="utf-8")
        asked = api.ReplayRequest(row, relaunch_of=row.request_id, handoff=str(handoff),
                                  request_id="r2")
    return api.preview(asked)


def test_the_start_count_holds_the_instructions_once_uncut_and_the_block_in_the_row(
        rig, real_start_count):
    asked = request(rig, instructions=LONG)
    launch = api.preview(asked)
    turns = modules_turns()
    parts = {part.note: part
             for part in start_preview.preview(start_count.preview_request(turns, asked, launch))}
    assert parts[start_preview.HOSTED_NOTE].text == f"{LONG}\n"
    assert parts[start_preview.HOSTED_NOTE].route == "launch"
    assert "seat line" not in parts[start_preview.NAME_NOTE].text
    assert start_preview.SEAT_NOTE not in parts
    cost, problem = api.start_count(asked, launch).counted()
    assert problem is None
    [counted] = [row for row in cost.rows if row.name == "launcher" and row.route == "launch"]
    assert not counted.is_cut and counted.chars == counted.uncut_chars == len(LONG) + 1


def modules_turns():
    from moxi import modules

    return modules.load("turns", interface=start_count.TURNS_INTERFACE).api


# -- the preset check -------------------------------------------------------------------------

def _check(tmp_path, monkeypatch, *, host, takes: bool = True):
    monkeypatch.setattr(presets, "codex_host", lambda: host)
    monkeypatch.setattr(presets, "comms_codex_instructions", lambda: takes)
    long = tmp_path / "long.md"
    long.write_text("x" * presets.CODEX_START_CEILING, encoding="utf-8")
    path = presets.path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'[seat.plain]\nharness = "codex"\ninstructions_file = {toml_string(long)}\n'
                    f'[seat.named]\nharness = "codex"\nidentity = "coder"\n'
                    f'instructions_file = {toml_string(long)}\n', encoding="utf-8")
    return sorted(p.where for p in presets.check(available=lambda _name: True)
                  if p.code == "too-long")


def test_check_gives_no_ceiling_warning_where_the_host_takes_the_instructions(
        tmp_path, monkeypatch):
    assert _check(tmp_path, monkeypatch, host=HOST) == []


def test_check_still_warns_a_named_seat_whose_comms_takes_no_file(tmp_path, monkeypatch):
    assert _check(tmp_path, monkeypatch, host=HOST, takes=False) == ["seat.named"]


def test_check_still_warns_where_the_host_cant_start(tmp_path, monkeypatch):
    assert _check(tmp_path, monkeypatch, host=None) == ["seat.named", "seat.plain"]
