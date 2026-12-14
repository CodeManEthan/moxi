"""`moxi launcher run --declaration ID`: a launch checks its declaration and uses it in the
transaction that writes its row; a replay takes none."""

from __future__ import annotations

import dataclasses
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import exit as exits
from moxi import modules

import launcher_fake_turns as fake_turns
from launcher_fake_harness import Harness
from moxi_launcher import api, cli, presets, queue, store, targets
from moxi_launcher.api import LaunchRequest, ReplayRequest

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
SID2 = "0b1c2d3e-4f50-4617-8899-aabbccddeeff"


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)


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
    seen = []
    monkeypatch.setattr(targets, "_execve", lambda command, argv, env: seen.append(argv))
    if sys.platform == "win32":
        def start_child(self, launch, made=None):
            targets._on_started(launch.conn, launch.request_id, os.getpid())
            seen.append(list(launch.argv))
            return targets.Started("started", exits.OK, pid=os.getpid())

        monkeypatch.setattr(targets.Terminal, "_start_child", start_child)
    here = os.getcwd()
    yield seen
    os.chdir(here)


@pytest.fixture
def seat(harness):
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('[seat.ops-lead]\nharness = "claude"\n')
    return "ops-lead"


@pytest.fixture
def free_comms(monkeypatch):
    if not modules.available("comms"):
        pytest.skip("comms is not installed")

    def identity_state(name, scope=None):
        return SimpleNamespace(state="free", qualified=name, holder=None)

    monkeypatch.setattr(api, "_comms_api", lambda: SimpleNamespace(
        identity_state=identity_state))


def declare(name: str) -> str:
    conn = store.connect()
    try:
        return store.add_declaration(conn, name=name, by="ann", owner="none", kind="lead",
                                     seat=False, new=True).declaration_id
    finally:
        conn.close()


def seat_launch(work, declaration, rid="r1", sid=SID, name="ops-lead"):
    return LaunchRequest(seat=name, cwd=str(work), request_id=rid, session_id=sid,
                         actor="ann", declaration=declaration)


def read(rid=None, declaration=None):
    conn = store.connect()
    try:
        if declaration is not None:
            return store.get_declaration(conn, declaration)
        return store.get(conn, rid)
    finally:
        conn.close()


def test_a_good_declaration_links_both_ways(work, seat, no_exec):
    mark = declare("ops-lead")
    result = api.launch(seat_launch(work, mark))
    assert result.exit_code == exits.OK
    assert read("r1").declaration == mark
    used = read(declaration=mark)
    assert used.request_id == "r1" and used.used_at is not None


@pytest.mark.parametrize("how, refusal", [
    ("unknown", api.DeclarationUnknown), ("used", api.DeclarationUsed),
    ("other-name", api.DeclarationOtherName)])
def test_a_wrong_declaration_is_refused_with_nothing_written(work, seat, no_exec, how,
                                                             refusal):
    if how == "unknown":
        mark = "0123456789ab"
        declare("ops-lead")
    elif how == "used":
        mark = declare("ops-lead")
        api.launch(seat_launch(work, mark, rid="r0", sid=SID2))
    else:
        mark = declare("docs-lead")
    with pytest.raises(refusal) as caught:
        api.launch(seat_launch(work, mark))
    assert caught.value.exit_code == exits.REFUSED
    assert caught.value.code == f"declaration-{how}"
    assert read("r1") is None
    if how == "other-name":
        assert "ops-lead" in caught.value.problem and "docs-lead" in caught.value.problem


def test_two_racing_launches_with_one_declaration_give_one_launch(work, seat, no_exec,
                                                                  monkeypatch):
    # Both pass the check made before composing; the insert's transaction decides.
    monkeypatch.setattr(api, "_check_declaration", lambda *args: None)
    mark = declare("ops-lead")
    api.launch(seat_launch(work, mark))
    with pytest.raises(api.DeclarationUsed):
        api.launch(seat_launch(work, mark, rid="r2", sid=SID2))
    assert read("r2") is None and read(declaration=mark).request_id == "r1"


def test_the_store_refuses_a_second_use_even_with_no_check(work, seat, no_exec):
    mark = declare("ops-lead")
    api.launch(seat_launch(work, mark))
    conn = store.connect()
    try:
        with pytest.raises(store.DeclarationUsed):
            store.insert(conn, request_id="r3", by="ann", harness="claude",
                         target="terminal", cwd=str(work), values={}, argv=["claude"],
                         env={}, posture="", session_id=SID2, declaration=mark)
        assert store.get(conn, "r3") is None
    finally:
        conn.close()


def test_a_launch_with_no_identity_and_no_seat_is_refused_other_name(work, harness,
                                                                    no_exec):
    mark = declare("ops-lead")
    with pytest.raises(api.DeclarationOtherName) as caught:
        api.launch(LaunchRequest(cwd=str(work), request_id="r1", session_id=SID,
                                 actor="ann", declaration=mark))
    assert "takes no name" in caught.value.problem
    assert read("r1") is None


def test_a_scoped_launch_matches_a_declaration_of_its_name_at_scope(work, harness,
                                                                   no_exec, free_comms):
    mark = declare("planner@moxi")
    request = LaunchRequest(typed={"identity": "planner", "scope": "moxi"}, cwd=str(work),
                            request_id="r1", session_id=SID, actor="ann",
                            declaration=mark)
    assert api.launch(request).exit_code == exits.OK
    assert read("r1").declaration == mark
    other = declare("planner")
    with pytest.raises(api.DeclarationOtherName):
        api.launch(dataclasses.replace(request, request_id="r2", session_id=SID2,
                                       declaration=other))


def test_a_replay_neither_needs_nor_uses_a_declaration(work, seat, no_exec):
    mark = declare("ops-lead")
    api.launch(seat_launch(work, mark))
    assert "declaration" not in {f.name for f in dataclasses.fields(ReplayRequest)}
    result = api.launch(ReplayRequest(read("r1"), relaunch_of="r1", request_id="r2",
                                      actor="ann"))
    assert result.exit_code == exits.OK
    assert read("r2").declaration is None
    assert read(declaration=mark).request_id == "r1"


def test_an_undeclared_launch_records_no_declaration(work, seat, no_exec):
    api.launch(seat_launch(work, None))
    assert read("r1").declaration is None


def test_run_takes_the_flag_and_refuses_a_wrong_one_with_exit_3(work, seat, no_exec,
                                                                capsys, monkeypatch):
    monkeypatch.chdir(work)
    assert cli.main(["run", "--seat", "ops-lead", "--declaration", "0123456789ab"]) == \
        exits.REFUSED
    assert "[declaration-unknown]" in capsys.readouterr().err
    assert cli.parse(["run", "--declaration", "abc"]).declaration == "abc"


def launch_rows():
    conn = store.connect()
    try:
        return store.log(conn)
    finally:
        conn.close()


def test_run_refuses_a_declaration_for_another_name_than_its_seat(work, seat, no_exec,
                                                                   capsys, monkeypatch):
    monkeypatch.chdir(work)
    mark = declare("docs-lead")
    assert cli.main(["run", "--seat", "ops-lead", "--declaration", mark]) == exits.REFUSED
    err = capsys.readouterr().err
    assert "[declaration-other-name]" in err and "docs-lead" in err and "ops-lead" in err
    assert launch_rows() == [] and no_exec == []
    assert read(declaration=mark).request_id is None


def test_run_refuses_a_declaration_for_a_launch_that_takes_no_name(work, harness, no_exec,
                                                                    capsys, monkeypatch):
    monkeypatch.chdir(work)
    mark = declare("ops-helper")
    assert cli.main(["run", "--declaration", mark]) == exits.REFUSED
    assert "[declaration-other-name]" in capsys.readouterr().err
    assert launch_rows() == [] and read(declaration=mark).request_id is None


def test_run_uses_a_declaration_once(work, seat, no_exec, capsys, monkeypatch):
    monkeypatch.chdir(work)
    mark = declare("ops-lead")
    assert cli.main(["run", "--seat", "ops-lead", "--declaration", mark]) == exits.OK
    [row] = launch_rows()
    assert row.declaration == mark and read(declaration=mark).request_id == row.request_id
    capsys.readouterr()
    assert cli.main(["run", "--seat", "ops-lead", "--declaration", mark]) == exits.REFUSED
    assert "[declaration-used]" in capsys.readouterr().err
    assert len(launch_rows()) == 1


def test_run_refuses_a_declaration_a_job_not_ended_holds(work, seat, no_exec, capsys,
                                                         monkeypatch):
    monkeypatch.chdir(work)
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    with presets.path().open("a", encoding="utf-8") as presets_fh:
        presets_fh.write('\n[rotation.claude]\nharness = "claude"\n')
    brief = work / "brief.md"
    brief.write_text("Fix the typo.\n")
    mark = declare("ops-lead")
    assert cli.main(["queue", "add", "--brief-file", str(brief), "--id", "one",
                     "--harness", "claude", "--preset", "seat.ops-lead",
                     "--declaration", mark]) == exits.OK
    capsys.readouterr()
    assert cli.main(["run", "--seat", "ops-lead", "--declaration", mark]) == exits.REFUSED
    err = capsys.readouterr().err
    assert "[declaration-queued]" in err and "job one" in err
    assert launch_rows() == [] and no_exec == []
    assert read(declaration=mark).request_id is None
    assert cli.main(["queue", "remove", "one"]) == exits.OK
    assert cli.main(["run", "--seat", "ops-lead", "--declaration", mark]) == exits.OK
    assert read(declaration=mark).request_id is not None


def test_run_on_another_machine_refuses_a_declaration_a_job_not_ended_holds(
        work, seat, capsys, monkeypatch):
    monkeypatch.chdir(work)
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    sent: list = []
    monkeypatch.setattr(api, "launch_on", lambda machine, words, **kw: sent.append(words))
    with presets.path().open("a", encoding="utf-8") as presets_fh:
        presets_fh.write('\n[rotation.claude]\nharness = "claude"\n')
    brief = work / "brief.md"
    brief.write_text("Fix the typo.\n")
    mark = declare("ops-lead")
    assert cli.main(["queue", "add", "--brief-file", str(brief), "--id", "one",
                     "--harness", "claude", "--preset", "seat.ops-lead",
                     "--declaration", mark]) == exits.OK
    capsys.readouterr()
    assert cli.main(["run", "--machine", "box-a", "--seat", "ops-lead",
                     f"--declaration={mark}"]) == exits.REFUSED
    err = capsys.readouterr().err
    assert "[declaration-queued]" in err and "job one" in err
    assert sent == [] and read(declaration=mark).request_id is None


def nameless_launch(work, declaration, *, nameless_ok, seat=None):
    return LaunchRequest(seat=seat, cwd=str(work), request_id="r1", session_id=SID,
                         actor="ann", declaration=declaration,
                         declaration_nameless_ok=nameless_ok)


def test_a_launch_that_may_take_no_name_uses_the_declaration(work, harness, no_exec):
    mark = declare("ops-helper")
    with pytest.raises(api.DeclarationOtherName):
        api.launch(nameless_launch(work, mark, nameless_ok=False))
    assert read("r1") is None
    api.launch(nameless_launch(work, mark, nameless_ok=True))
    assert read("r1").declaration == mark and read(declaration=mark).request_id == "r1"


def test_a_launch_that_may_take_no_name_still_takes_only_the_declared_one(work, seat,
                                                                          no_exec):
    mark = declare("docs-lead")
    with pytest.raises(api.DeclarationOtherName):
        api.launch(nameless_launch(work, mark, nameless_ok=True, seat="ops-lead"))
    used = declare("ops-lead")
    api.launch(seat_launch(work, used, rid="r0", sid=SID2))
    with pytest.raises(api.DeclarationUsed):
        api.launch(nameless_launch(work, used, nameless_ok=True))
    assert read("r1") is None
