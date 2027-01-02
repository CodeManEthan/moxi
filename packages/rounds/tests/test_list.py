"""`moxi rounds list`: the open rounds and the ended ones, of every project or of one,
and with `--waiting` what waits on the operator; each as lines and as data."""

from __future__ import annotations

import json
from datetime import datetime

import pytest
from moxi import cli, times as moxi_times

from moxi_rounds import (answering, asking, dropping, export, index, later, listing, log, notices,
                         opening, options, paths, preparing, ruling)
from moxi_rounds.cli import main
from test_show import leveled  # noqa: F401 -- fixtures

A = "proj-a/a-round"
B = "proj-a/b-round"
C = "proj-b/c-round"
SAID = "Do agent-read times follow the settings?"
OTHER = "Is the status line the place for usage?"
THIRD = "Does a parsed row keep its own format?"
RULED = "Usage is not calculated in the status line; it may be shown there."

#: Times a second apart, and one three days after the first, in which a listing is
#: computed.
T1, T2, T3, T4, T5, T6 = (f"2026-01-02T03:04:0{second}Z" for second in range(1, 7))
NOW = "2026-01-05T03:04:01Z"


def shown(at):
    return moxi_times.moment(at)

#: The fields every question has, as data.
BARE = {"holder", "id", "text", "from", "blocks", "state", "by", "at"}


@pytest.fixture
def rounds(tmp_path, add_project, capsys, monkeypatch):
    """Two projects: `proj-a` with the rounds `a-round` and `b-round`, and `proj-b`
    with `c-round`; `a-round` has the stages B1 and B2. Returns the rounds folder of
    `proj-a`. Every listing the test computes is computed at `NOW`."""
    add_project("proj-a", notes_root=tmp_path / "notes-a")
    add_project("proj-b", notes_root=tmp_path / "notes-b")
    for name in (A, B, C):
        opening.open_round(name, description="a placeholder round", by="planner",
                           flow="fix", at=T1)
    rounds_dir = tmp_path / "notes-a" / "rounds"
    for stage in ("B1", "B2"):
        log.append(log.round_log(rounds_dir / "a-round"), "stage.declared",
                   {"id": stage, "repo": "proj-a", "branch": f"branch-{stage.lower()}"},
                   by="planner")
    capsys.readouterr()
    real = log.stamp
    monkeypatch.setattr(log, "stamp", lambda when_s=None: NOW if when_s is None
                        else real(when_s))
    return rounds_dir


def ask(target=A, text=SAID, *, at=T1, by="scout", origin="comms:11", **more):
    return asking.ask(target, text, by=by, origin=origin, at=at, **more)


def rule(target=A, *, at=T5, record="comms:12", **more):
    if more.get("text") is not None:
        more.setdefault("said", "the operator's words")
    return ruling.rule(target, record=record, by="planner", at=at, **more)


def printed(capsys, *argv):
    """What `moxi rounds list` prints for the arguments, having exited 0."""
    assert main(["list", *argv]) == 0
    return capsys.readouterr().out


def data(capsys, *argv):
    return json.loads(printed(capsys, *argv, "--json"))


def logs(*root_dirs):
    """Every log under the folders, with its bytes and the time it was last written."""
    return {str(path): (path.read_bytes(), path.stat().st_mtime_ns)
            for root_dir in root_dirs for path in sorted(root_dir.rglob("*.jsonl"))}


def spoil(rounds, slug="a-round"):
    """Make a round's log one that can't be read."""
    with log.round_log(rounds / slug).open("ab") as fh:
        fh.write(b"not an event\n")


# -- the rounds --------------------------------------------------------------------------

def test_the_open_rounds_of_every_project_are_listed_with_flow_and_counts(
        rounds, capsys):
    ask()
    ask(text=OTHER, at=T2)
    ask(text=THIRD, at=T3)
    rule(item="park:Q2", until="B2", at=T4)
    rule(text=RULED, said="the operator's words", at=T5)
    ask(C, at=T2)

    assert printed(capsys) == (
        f"{A}   open   flow fix   step commission of B1, waiting   "
        "open questions: 2   parked questions: 1\n"
        f"{B}   open   flow fix   step commission, ready   "
        "open questions: 0   parked questions: 0\n"
        f"{C}   open   flow fix   step commission, waiting   "
        "open questions: 1   parked questions: 0\n")


def test_the_rounds_as_data_are_the_rounds_as_lines(rounds, capsys):
    ask()
    rule(text=RULED, said="the operator's words", at=T5)

    found = data(capsys)

    assert found["computed"] == NOW and found["project"] is None
    assert found["ended"] is False
    assert found["unreadable"] == [] and found["no_folder"] == []
    assert found["rounds"] == [
        {"name": A, "project": "proj-a", "folder": str(rounds / "a-round"),
         "status": "open", "flow": "fix", "lead": None,
             "step": {"step": "commission", "stage": "B1", "state": "waiting"},
             "counts": {"open": 1, "parked": 0}, "standing": None,
             "stalls": [],
             "held_jobs": [],
             "ready_stages": [],
             "on_hold": [],
             "parked_running": [],
             "broken": None, "asked": None,
             "levels": [],
             "kinds_ruled": [],
             "ended": None},
        {"name": B, "project": "proj-a", "folder": str(rounds / "b-round"),
         "status": "open", "flow": "fix", "lead": None,
             "step": {"step": "commission", "stage": None, "state": "ready"},
             "counts": {"open": 0, "parked": 0}, "standing": None,
             "stalls": [],
             "held_jobs": [],
             "ready_stages": [],
             "on_hold": [],
             "parked_running": [],
             "broken": None, "asked": None,
             "levels": [],
             "kinds_ruled": [],
             "ended": None},
        {"name": C, "project": "proj-b",
         "folder": str(rounds.parent.parent / "notes-b" / "rounds" / "c-round"),
         "status": "open", "flow": "fix", "lead": None,
             "step": {"step": "commission", "stage": None, "state": "ready"},
             "counts": {"open": 0, "parked": 0}, "standing": None,
             "stalls": [],
             "held_jobs": [],
             "ready_stages": [],
             "on_hold": [],
             "parked_running": [],
             "broken": None, "asked": None,
             "levels": [],
             "kinds_ruled": [],
             "ended": None}]


def test_a_project_named_keeps_the_rounds_to_its_own(rounds, capsys):
    assert [one["name"] for one in data(capsys, "proj-a")["rounds"]] == [A, B]
    assert [one["name"] for one in data(capsys, "proj-b")["rounds"]] == [C]
    assert data(capsys, "proj-b")["project"] == "proj-b"
    assert printed(capsys, "proj-b").splitlines() == [
        f"{C}   open   flow fix   step commission, ready   "
        "open questions: 0   parked questions: 0"]


def test_a_parked_question_whose_wait_is_over_is_counted_as_open(rounds, capsys):
    ask()
    rule(item="park:Q1", until="B2", at=T2)
    assert data(capsys)["rounds"][0]["counts"] == {"open": 0, "parked": 1}

    log.append(log.round_log(rounds / "a-round"), "finish.done",
               {"stage": "B2", "tip": "1" * 40}, by="pilot")
    assert data(capsys)["rounds"][0]["counts"] == {"open": 1, "parked": 0}


def test_no_open_round_is_among_the_ended_ones(rounds, capsys):
    assert printed(capsys, "--closed") == "no round has ended\n"
    assert printed(capsys, "proj-a", "--closed") == "no round of proj-a has ended\n"
    found = data(capsys, "--closed")
    assert found["ended"] is True and found["rounds"] == []


def numbers_of(rounds, slug):
    """The numbers the event that ended the round `slug` holds."""
    return log.read(log.round_log(rounds / slug))[-1]["numbers"]


def test_a_dropped_round_is_listed_only_among_the_ended_with_how_and_when(
        rounds, capsys):
    rule(B, text=RULED, said="the operator's words")
    dropping.drop(B, by="operator", record="comms:30", run_by="planner", at=T6)

    assert [one["name"] for one in data(capsys)["rounds"]] == [A, C]
    assert B not in printed(capsys) and B not in printed(capsys, "proj-a")
    [found] = data(capsys, "--closed")["rounds"]
    assert (found["name"], found["status"]) == (B, "dropped")
    assert found["ended"] == {"how": "dropped", "by": "operator", "record": "comms:30",
                              "at": T6, "numbers": numbers_of(rounds, "b-round")}
    assert found["counts"] == {"open": 0, "parked": 0}
    assert printed(capsys, "--closed") == printed(capsys, "proj-a", "--closed") == (
        f"{B}   dropped by operator at {shown(T6)}, record comms:30   flow fix   "
        "open questions: 0   parked questions: 0\n")
    assert printed(capsys, "proj-b", "--closed") == "no round of proj-b has ended\n"


DAY_S = 86400


def at_days_before_now(days):
    """The instant `days` days before `NOW`, in seconds since the epoch."""
    return datetime.fromisoformat(NOW.replace("Z", "+00:00")).timestamp() - days * DAY_S


def ready_row(name, scope, days, identity):
    """A `ready` row of the stage, begun `days` days before `NOW`."""
    return notices.append({"event": notices.READY, "id": identity, "name": name,
                           "scope": scope}, now=at_days_before_now(days))["at"]


def declare(rounds, stage, slug="a-round", **more):
    log.append(log.round_log(rounds / slug), "stage.declared",
               {"id": stage, "repo": "proj-a", "branch": f"branch-{stage.lower()}", **more},
               by="planner")


def test_a_stage_ready_past_its_days_is_listed_beside_a_held_job_and_a_hold(rounds, capsys):
    declare(rounds, "B3")
    declare(rounds, "B1", slug="b-round")
    log.append(log.round_log(rounds / "a-round"), "hold.marked",
               {"stage": "B3", "state": "held", "record": "comms:40"}, by="planner")
    b1 = ready_row(A, "B1", 8, "ready-1")
    b2 = ready_row(A, "B2", 9, "ready-2")
    ready_row(B, "B1", 2, "ready-3")
    held = notices.append({"event": notices.JOB_HELD, "id": "held-1", "name": A,
                           "scope": "B3"}, now=at_days_before_now(4))["at"]

    found = {one["name"]: one for one in data(capsys)["rounds"]}
    assert found[A]["ready_stages"] == [{"name": A, "scope": "B2", "since": b2},
                                        {"name": A, "scope": "B1", "since": b1}]
    assert found[A]["held_jobs"] == [{"name": A, "scope": "B3", "since": held}]
    assert [one["stage"] for one in found[A]["on_hold"]] == ["B3"]
    assert found[B]["ready_stages"] == [] and found[C]["ready_stages"] == []
    lines = printed(capsys).splitlines()
    assert lines[0] == (
        f"{A}   open   flow fix   step commission of B1, ready   "
        f"B3 job held since {shown(held)}   "
        f"B2 ready since {shown(b2)} (9 days), not started, "
        f"B1 ready since {shown(b1)} (8 days), not started   "
        "parked: B3 (own mark, record comms:40)   open questions: 0   parked questions: 0")
    assert "ready since" not in lines[1]


def test_a_round_listed_as_ended_has_no_ready_stage(rounds, capsys):
    declare(rounds, "B1", slug="b-round")
    ready_row(B, "B1", 8, "ready-1")
    dropping.drop(B, by="operator", record="comms:30", run_by="planner", at=T6)
    [found] = data(capsys, "--closed")["rounds"]
    assert found["ready_stages"] == []
    assert "ready since" not in printed(capsys, "--closed")


def test_the_list_leaves_out_a_stage_its_index_knows_was_taken_up_since_the_last_pass(
        rounds, capsys):
    declare(rounds, "B3")
    for n, stage in enumerate(("B1", "B2", "B3"), start=1):
        ready_row(A, stage, 8, f"ready-{n}")
    path = log.round_log(rounds / "a-round")
    for stage in ("B1", "B2"):
        log.append(path, "build.commissioned",
                   {"stage": stage, "repo": "proj-a", "branch": f"branch-{stage.lower()}",
                    "base": "b" * 40, "target": "main", "builder": "coder"}, by="planner")
    log.append(path, "finish.done", {"stage": "B1"}, by="planner")
    log.append(path, "hold.marked", {"stage": "B3", "state": "held", "record": "comms:40"},
               by="planner")
    summary = index.read("proj-a", rounds, "a-round")
    assert [item.id for item in summary.of(index.BUILD)] == ["B2"]

    [found] = [one for one in data(capsys)["rounds"] if one["name"] == A]
    assert found["ready_stages"] == []
    assert "ready since" not in printed(capsys)


def test_a_dropped_round_is_listed_the_same_with_no_index(rounds, capsys):
    dropping.drop(B, by="lead", record="comms:30", run_by="planner", at=T6)
    paths.index_file().unlink()

    assert listing.rounds(ended=True).rounds[0].ended == {
        "how": "dropped", "by": "lead", "record": "comms:30", "at": T6,
        "numbers": numbers_of(rounds, "b-round")}


def test_nothing_of_a_dropped_round_waits_on_the_operator(rounds, capsys):
    # A question left open in a round that has ended: its answer was taken back
    # after the drop, which reopens nothing.
    ask(B)
    rule(B, item="Q1", text="They do.", said="the operator's words", at=T3)
    dropping.drop(B, by="operator", record="comms:30", run_by="planner", at=T4)
    rule(B, item="revoke:C1", at=T5)
    ask(A, OTHER)

    found = data(capsys, "--waiting")
    assert [(one["holder"], one["id"]) for one in found["open"]] == [(A, "Q1")]
    assert found["parked"] == []


def test_a_round_that_cant_be_read_is_listed_as_unreadable(rounds, capsys):
    ask()
    spoil(rounds)
    file = log.round_log(rounds / "a-round")

    lines = printed(capsys).splitlines()
    assert lines[0].startswith(f"{A}   unreadable: {file} line 5 ")
    assert "   open" not in lines[0] and lines[1].startswith(f"{B}   open")

    first = data(capsys)["rounds"][0]
    assert set(first) == {"name", "project", "folder", "unreadable"}
    assert str(file) in first["unreadable"]["reason"]
    assert first["unreadable"]["fix"]
    # Nothing says whether it ended, so it is in that listing too.
    assert [one["name"] for one in data(capsys, "--closed")["rounds"]] == [A]


#: What a round's log may hold in place of the event that opened it: nothing, and an
#: event of another kind.
NOT_OPENED = [b"", b'{"v":1,"n":1,"at":"2026-01-02T03:04:05Z","actor":"pilot",'
                   b'"type":"finish.done","stage":"B1","tip":"' + b"1" * 40 + b'"}\n']


def unopened(rounds, content, slug="c-round"):
    """A round's folder whose log holds `content` and opened no round. Returns the
    log."""
    (rounds / slug).mkdir(parents=True)
    file = log.round_log(rounds / slug)
    file.write_bytes(content)
    return file


@pytest.mark.parametrize("content", NOT_OPENED)
def test_a_log_that_opened_no_round_is_listed_as_unreadable_and_not_as_a_round(
        rounds, capsys, content):
    ask("proj-a")
    file = unopened(rounds, content)
    name = "proj-a/c-round"

    for flags in ([], ["--closed"]):
        lines = [line for line in printed(capsys, *flags).splitlines()
                 if line.startswith(name)]
        assert len(lines) == 1 and lines[0].startswith(
            f"{name}   unreadable: {file} line 1 ")
        row = next(one for one in data(capsys, *flags)["rounds"] if one["name"] == name)
        assert set(row) == {"name", "project", "folder", "unreadable"}
        assert "remove the file" in row["unreadable"]["fix"]
    assert any(str(file) in line for line in data(capsys, "--waiting")["unreadable"])
    assert any(str(file) in line
               for line in data(capsys, "proj-a", "--questions")["unreadable"])
    assert main(["list", name, "--questions"]) == 3
    captured = capsys.readouterr()
    assert captured.out == "" and f"{file} line 1 " in captured.err


def test_a_project_whose_own_log_cant_be_read_is_named(
        rounds, capsys):
    ask()
    rule("proj-a", text=RULED, said="the operator's words", at=T2)
    with log.project_log(rounds).open("ab") as fh:
        fh.write(b"not an event\n")

    out = printed(capsys)
    assert out.splitlines()[0] == (
        f"{A}   open   flow fix   step commission of B1, waiting   "
        "open questions: 1   parked questions: 0")
    assert "logs that can't be read, whose records are not listed:" in out
    found = data(capsys)
    assert found["rounds"][0]["counts"] == {"open": 1, "parked": 0}
    assert found["rounds"][2]["counts"] == {"open": 0, "parked": 0}
    [reason] = found["unreadable"]
    assert str(log.project_log(rounds)) in reason


def test_a_project_with_no_rounds_dir_is_named_and_the_rest_listed(
        rounds, add_project, without_notes, capsys):
    add_project("box-1")
    capsys.readouterr()

    out = printed(capsys)
    assert out.startswith(f"{A}   open")
    assert "projects whose rounds folder can't be worked out:" in out
    [reason] = data(capsys)["no_folder"]
    assert "box-1" in reason


# -- what waits on the operator ----------------------------------------------------------

def waiting_setup():
    """Questions in both projects: an open question with options, one on a project's
    list, and a parked one."""
    ask(options=["a=prose yes, parsed rows no", "b=both follow the settings"])
    ask(text=OTHER, at=T2, blocks="B2")
    ask("proj-a", text=THIRD, at=T3, by="critic")
    rule(item="park:Q2", until="B2", at=T4)
    rule(text=RULED, said="the operator's words", at=T5)
    ask(C, at=T2, by="helper", origin="https://example.test/q")
    rule("proj-b", text=RULED, said="the operator's words", at=T3, record="https://example.test/said")


def test_what_waits_is_every_open_and_parked_question(rounds, capsys):
    waiting_setup()

    assert printed(capsys, "--waiting") == f"""\
waiting on the operator, computed {shown(NOW)}

Waiting on you:

open questions:
  proj-a P1: {THIRD}
    from: comms:11   blocks: none   state: open   by: critic   at: {shown(T3)}   \
age: 2 days   options: none   prepared: none
  {A} Q1: {SAID}
    from: comms:11   blocks: all   state: open   by: scout   at: {shown(T1)}   \
age: 3 days   options: a, b   prepared: none
    ruled since it was asked: a-round C2, C1
  {C} Q1: {SAID}
    from: https://example.test/q   blocks: all   state: open   by: helper   \
at: {shown(T2)}   age: 2 days   options: none   prepared: none
    ruled since it was asked: proj-b S1

decisions to rule:
  none

jobs: waiting items only you can do:
  none

put-off work that needs an answer:
  none

switches: your on or off, and steps only you can do:
  none

Owed by agents, not you:

questions you answered, to word and record:
  none

fixes a rejected decision owes:
  none

waiting items marked misfiled: agents' work:
  none

decisions not put to you:
  none

parked questions, not put to you:
  {A} Q2: {OTHER}
    from: comms:11   blocks: B2   state: parked   by: scout   at: {shown(T2)}   until: B2

builds idle, gone, empty, unclear, sharing or not read:
  none
"""


def test_what_waits_as_data_holds_the_same_rows(rounds, capsys):
    waiting_setup()

    found = data(capsys, "--waiting")

    assert list(found) == ["computed", "project", "open", "answered", "parked", "later", "waits",
                           "misfiled", "decisions", "builds", "switches", "stuck", "unreadable",
                           "no_folder"]
    assert found["computed"] == NOW and found["project"] is None
    assert [(one["holder"], one["id"]) for one in found["open"]] == [
        ("proj-a", "P1"), (A, "Q1"), (C, "Q1")]
    assert found["open"][1] == {
        "holder": A, "id": "Q1", "text": SAID, "from": "comms:11", "blocks": "all",
        "state": "open", "by": "scout", "at": T1,
        "options": [{"key": "a", "text": "prose yes, parsed rows no"},
                    {"key": "b", "text": "both follow the settings"}],
        "since": {"count": 2, "newest": [{"holder": A, "id": "C2", "text": RULED},
                                        {"holder": A, "id": "C1", "text": "park:Q2"}]}}
    assert found["parked"] == [
        {"holder": A, "id": "Q2", "text": OTHER, "from": "comms:11", "blocks": ["B2"],
         "state": "parked", "by": "scout", "at": T2, "until": "B2"}]


@pytest.mark.parametrize("has_comms", [True, False], ids=["with-comms", "without-comms"])
def test_orphaned_due_work_appears_in_the_list_summary_and_page_data(
        rounds, capsys, monkeypatch, has_comms):
    from unittest.mock import Mock

    from moxi_rounds import pagehandlers, telling

    load_comms = Mock(return_value=Mock(queue_owner=lambda: None) if has_comms else None)
    monkeypatch.setattr(telling, "comms_api", load_comms)
    path = log.project_log(rounds)
    for item_id, text in (("D1", "tidy the cache"), ("D2", "still waiting"),
                          ("D3", "tell its owner"), ("D4", "work done"),
                          ("D5", "work removed"), ("D6", "work started"),
                          ("D7", "waiting again")):
        log.append(path, later.ADDED, {"id": item_id, "text": text, "machine": "machine-a",
                                     "until": ["3d"], "owner": "agent-a" if item_id == "D3" else None},
                   by="scout", at=T1)
    assert data(capsys, "proj-a", "--waiting")["later"] == []
    load_comms.assert_not_called()
    for item_id in ("D1", "D3", "D4", "D5", "D6", "D7"):
        log.append(path, later.DUE, {"id": item_id, "why": later.COME}, by="scout", at=T2)
    for item_id, how in (("D4", later.DONE), ("D5", later.REMOVED), ("D6", later.STARTED)):
        log.append(path, later.ENDED, {"id": item_id, "how": how}, by="scout", at=T3)
    log.append(path, later.WAITS, {"id": "D7", "until": ["7d"], "machine": "machine-a"},
               by="scout", at=T3)

    expected = [("D1", "tidy the cache")]
    if not has_comms:
        expected.append(("D3", "tell its owner"))
    count = len(expected)
    items = "put-off item" if count == 1 else "put-off items"
    out = printed(capsys, "proj-a", "--waiting")
    assert [line for line in out.splitlines() if line.startswith("  proj-a D")] == [
        f"  proj-a {item_id}: {text}" for item_id, text in expected]
    assert printed(capsys, "proj-a", "--waiting", "--summary") == (
        f"Waiting on you: {count} {items} (proj-a {count}).\n")
    rows = data(capsys, "proj-a", "--waiting")["later"]
    assert rows == [{"holder": "proj-a", "id": item_id, "text": text, "actions": [
        f"moxi rounds later done proj-a {item_id} --record PTR",
        f"moxi rounds later wait proj-a {item_id} --until WAIT",
        f"moxi rounds later remove proj-a {item_id} --reason TEXT"]}
        for item_id, text in expected]
    assert all(action in out for row in rows for action in row["actions"])
    assert data(capsys, "proj-a", "--waiting", "--summary")["counts"]["later"] == count
    waiting = listing.waiting("proj-a", read_git=False)
    assert pagehandlers._waiting(waiting)["later"] == rows
    assert pagehandlers._counted(waiting)["later"] == count


def test_every_question_that_waits_says_who_asked_it_and_when(rounds, capsys):
    waiting_setup()

    found = data(capsys, "--waiting")
    out = printed(capsys, "--waiting")

    for one in (*found["open"], *found["parked"]):
        assert BARE <= set(one)
        assert f"by: {one['by']}   at: {shown(one['at'])}" in out
    assert {(one["by"], one["at"]) for one in found["open"]} == {
        ("critic", T3), ("scout", T1), ("helper", T2)}


def test_a_projects_waiting_questions_equal_the_entries_of_its_export(rounds, capsys):
    waiting_setup()
    ask(B, text=THIRD, at=T4, options=["x=its own", "y=the settings'"])

    waits = data(capsys, "proj-a", "--waiting")
    exported = data(capsys, "proj-a", "--questions")

    assert waits["open"] + waits["parked"] == exported["entries"]
    assert len(exported["entries"]) == 4
    assert waits["project"] == "proj-a"


def test_the_question_rows_are_the_export_slices_rows(rounds):
    waiting_setup()
    from moxi_rounds import folders

    rows = export.waiting(folders.home("proj-a"))
    found = dict(listing.waiting("proj-a").found)

    assert (*found["open"], *found["parked"]) == rows.entries


def test_a_project_named_keeps_what_waits_to_its_own(rounds, capsys):
    waiting_setup()

    found = data(capsys, "proj-b", "--waiting")

    assert [(one["holder"], one["id"]) for one in found["open"]] == [(C, "Q1")]
    assert found["parked"] == []
    out = printed(capsys, "proj-b", "--waiting")
    assert out.startswith(f"waiting on the operator in proj-b, computed {shown(NOW)}\n")
    assert "parked questions, not put to you:\n  none\n" in out
    assert "proj-a" not in out


def test_with_nothing_waiting_each_kind_says_none(rounds, capsys):
    assert printed(capsys, "--waiting") == f"""\
waiting on the operator, computed {shown(NOW)}

Waiting on you:

open questions:
  none

decisions to rule:
  none

jobs: waiting items only you can do:
  none

put-off work that needs an answer:
  none

switches: your on or off, and steps only you can do:
  none

Owed by agents, not you:

questions you answered, to word and record:
  none

fixes a rejected decision owes:
  none

waiting items marked misfiled: agents' work:
  none

decisions not put to you:
  none

parked questions, not put to you:
  none

builds idle, gone, empty, unclear, sharing or not read:
  none
"""
    found = data(capsys, "--waiting")
    assert found["open"] == found["parked"] == found["waits"] == []


# -- yours and agents' work -------------------------------------------------------------

OPERATOR_SAID = "comms:99"


def mark(target, question_id, *, answered=True, told="scout"):
    answering.write_marks(target, [{"id": question_id, "record": OPERATOR_SAID,
                                    "words": None, "told": told}],
                          answered=answered, by="comms", at=T6)


def test_a_question_marked_answered_leaves_your_list_for_agents_work(rounds, capsys):
    ask()
    ask("proj-a", text=THIRD, at=T2)
    mark(A, "Q1")
    mark("proj-a", "P1", told=None)

    found = data(capsys, "--waiting")
    out = printed(capsys, "--waiting")

    assert found["open"] == []
    assert [(one["holder"], one["id"], one["answered"]["record"])
            for one in found["answered"]] == [("proj-a", "P1", OPERATOR_SAID),
                                             (A, "Q1", OPERATOR_SAID)]
    yours, agents = out.split("Owed by agents, not you:")
    assert "open questions:\n  none\n" in yours
    assert f"    answered, to word ({OPERATOR_SAID})   told: scout\n" in agents
    assert f"    answered, nobody told ({OPERATOR_SAID})\n" in agents
    assert printed(capsys, "--waiting", "--summary") == "Nothing waits on you.\n"
    # The Rounds page's count and the board's yours group count it no longer either.
    from moxi_rounds import board, pagehandlers
    board_value = pagehandlers._waiting(listing.waiting(read_git=False))
    assert board.items_of(board_value, A).count == 0


def test_a_question_replied_to_stays_yours_with_the_reply_under_it(rounds, capsys):
    ask()
    mark(A, "Q1", answered=False)

    found = data(capsys, "--waiting")
    out = printed(capsys, "--waiting")
    markdown = printed(capsys, A, "--questions")

    [one] = found["open"]
    assert one["replied"]["record"] == OPERATOR_SAID and found["answered"] == []
    line = f"you replied ({OPERATOR_SAID}); not yet paired"
    assert f"    {line}\n" in out.split("Owed by agents, not you:")[0]
    assert f"- {line}\n" in markdown


def test_the_export_lists_an_answered_question_apart_from_the_open_ones(rounds, capsys):
    ask()
    ask(text=OTHER, at=T2)
    mark(A, "Q2")

    found = export.questions_of(A)
    markdown = printed(capsys, A, "--questions")

    assert [entry.id for entry in found.open] == ["Q1"]
    assert [entry.id for entry in found.answered] == ["Q2"]
    opened = markdown.split("## Open\n")[1].split("\n## ")[0]
    assert "Q2" not in opened
    answered = markdown.split("## Answered: an agent's to word, not put to the operator")[1]
    assert f"### {A} Q2: {OTHER}" in answered
    assert "1 open, 0 parked, 1 answered, to word" in markdown


# -- the summary -------------------------------------------------------------------------

def test_the_summary_counts_only_your_items_by_kind_and_by_project(rounds, capsys):
    waiting_setup()

    assert printed(capsys, "--waiting", "--summary") == (
        "Waiting on you: 3 questions (proj-a 2, proj-b 1).\n")
    found = data(capsys, "--waiting", "--summary")
    assert found["counts"] == {"questions": 3, "decisions": 0, "jobs": 0,
                               "later": 0, "switches": 0}
    assert (found["total"], found["projects"]) == (3, {"proj-a": 2, "proj-b": 1})
    assert found["unreadable"] == [] and found["no_folder"] == []


def test_the_summary_of_one_project_counts_that_project(rounds, capsys):
    waiting_setup()

    assert printed(capsys, "proj-b", "--waiting", "--summary") == (
        "Waiting on you: 1 question (proj-b 1).\n")


def test_with_nothing_waiting_the_summary_says_so(rounds, capsys):
    assert printed(capsys, "--waiting", "--summary") == "Nothing waits on you.\n"
    assert data(capsys, "--waiting", "--summary")["total"] == 0


def test_the_summary_says_when_a_log_couldnt_be_read(rounds, capsys):
    ask(B)
    spoil(rounds)

    assert printed(capsys, "--waiting", "--summary") == (
        "Waiting on you: 1 question (proj-a 1).\n"
        "1 round log couldn't be read, so this may be short.\n")
    assert len(data(capsys, "--waiting", "--summary")["unreadable"]) == 1


def test_the_summary_reads_no_git(rounds, capsys, monkeypatch):
    def no_git(*args, **kwargs):
        raise AssertionError("git read")
    monkeypatch.setattr(listing.open_builds, "read", no_git)

    assert printed(capsys, "--waiting", "--summary") == "Nothing waits on you.\n"


def test_summary_without_waiting_is_refused(rounds, capsys):
    assert main(["list", "--summary"]) == 2
    assert "add --waiting" in capsys.readouterr().err


def _decision(weight, not_put=None, decision_id="B1.M1"):
    return export.Entry(holder=A, id=decision_id, text="a decision", origin="file:r.md",
                        blocks="none", state="open", by="critic", at=T1, stage="B1",
                        weight=weight, not_put=not_put)


def test_the_summary_counts_the_decisions_put_to_you_minor_ones_too_and_only_jobs():
    found = listing.Waiting(computed=NOW, project=None, found=(
        ("open", ()), ("answered", ()), ("parked", ()),
        ("later", ()),
        ("waits", (listing.WaitRow(A, "B1.W1", {}), listing.WaitRow(A, "B1.M1", {}))),
        ("misfiled", (listing.WaitRow(A, "B1.W2", {"misfiled": "comms:1"}),)),
        ("decisions", (_decision("major"), _decision("minor", decision_id="B1.M2"),
                       _decision("major", "its build is not finished", "B1.M3"))),
        ("builds", ()), ("switches", ())))

    counted = listing.summary(found)

    assert dict(counted.counts) == {"questions": 0, "decisions": 2, "jobs": 1,
                                    "later": 0, "switches": 0}
    assert listing.summary_as_text(counted) == (
        "Waiting on you: 2 decisions, 1 job (proj-a 3).\n")
    text = listing.waiting_as_text(found)
    yours, agents = text.split("Owed by agents, not you:")
    assert "B1.M3" in agents and "B1.M3" not in yours
    assert "B1.M1: a decision" in yours and f"{A} B1.M1: None" in agents


def test_a_question_ruled_waits_no_longer(rounds, capsys):
    ask()
    rule(item="Q1", text=RULED, said="the operator's words", at=T2)
    assert data(capsys, "--waiting")["open"] == []


def test_a_question_moved_to_the_projects_list_waits_with_where_it_came_from(
        rounds, capsys):
    from moxi_rounds import moving

    ask()
    moving.move("proj-a", f"{A}:Q1", record="comms:20", by="planner")

    [found] = data(capsys, "proj-a", "--waiting")["open"]
    assert (found["holder"], found["id"], found["moved_from"]) == (
        "proj-a", "P1", f"{A}:Q1")
    assert f"moved from: {A}:Q1, where it held up all" in printed(
        capsys, "proj-a", "--waiting")


def test_a_round_that_cant_be_read_is_named_among_what_waits(rounds, capsys):
    ask()
    ask(B, text=OTHER, at=T2)
    spoil(rounds)

    found = data(capsys, "--waiting")
    assert [(one["holder"], one["id"]) for one in found["open"]] == [(B, "Q1")]
    [reason] = found["unreadable"]
    assert str(log.round_log(rounds / "a-round")) in reason
    assert (f"logs that can't be read, whose records are not listed:\n  {reason}\n"
            in printed(capsys, "--waiting"))


@pytest.mark.parametrize("at, said", [
    (T1, "3 days"), ("2026-01-04T03:04:01Z", "1 day"), ("2026-01-05T01:04:01Z", "2 hours"),
    ("2026-01-05T03:03:01Z", "1 minute"), ("2026-01-05T03:04:00Z", "under a minute"),
    (None, "not known")])
def test_an_age_is_in_the_largest_whole_unit(at, said):
    assert listing.age(at, NOW) == said


# -- what a listing leaves alone ---------------------------------------------------------

def test_no_listing_changes_a_byte_of_a_log(rounds, capsys):
    waiting_setup()
    before = logs(rounds.parent.parent)

    for argv in ([], ["--json"], ["proj-a"], ["--closed"], ["--waiting"],
                 ["--waiting", "--json"], ["proj-b", "--waiting"]):
        assert main(["list", *argv]) == 0

    assert logs(rounds.parent.parent) == before


def test_a_listing_brings_the_index_up_to_logs_written_elsewhere(rounds, capsys):
    ask()
    log.append(log.round_log(rounds / "a-round"), "question.asked",
               {"id": "Q2", "text": OTHER, "from": "comms:13", "blocks": "all",
                "state": "open", "asked_by": "helper", "asked_at": T2}, by="helper")
    assert index.disagreements([_home("proj-a"), _home("proj-b")]) != []

    assert data(capsys)["rounds"][0]["counts"]["open"] == 2

    assert index.disagreements([_home("proj-a"), _home("proj-b")]) == []


def test_a_listing_with_no_index_to_write_reads_the_logs(rounds, capsys, monkeypatch):
    import sqlite3

    waiting_setup()
    expected = data(capsys, "--waiting")
    paths.index_file().unlink()

    def fails(homes, **more):
        raise sqlite3.OperationalError("the index can't be written")

    monkeypatch.setattr(index, "rebuild", fails)

    assert data(capsys, "--waiting") == expected
    assert not paths.index_file().exists()


def _home(project):
    from moxi_rounds import folders
    return folders.home(project)


# -- what can't be listed ----------------------------------------------------------------

def test_a_round_named_without_its_questions_is_refused_with_the_command_that_shows_it(
        rounds, capsys):
    for argv in ([A], [A, "--waiting"], [A, "--closed"], [A, "--json"]):
        assert main(["list", *argv]) == 3
        captured = capsys.readouterr()
        assert captured.out == ""
        assert f"run: moxi rounds show {A}" in captured.err


def test_a_project_that_is_not_known_is_refused(rounds, capsys):
    for argv in (["proj-z"], ["proj-z", "--waiting"]):
        assert main(["list", *argv]) == 3
        captured = capsys.readouterr()
        assert captured.out == "" and "proj-z" in captured.err


@pytest.mark.parametrize("argv", [
    ["--waiting", "--closed"], ["--waiting", "--questions"],
    ["proj-a", "--closed", "--questions"], ["--view", "docket"], ["--out", "somewhere"],
    ["--waiting", "--out", "somewhere"], ["--dormant"], [""],
    ["proj-a", "proj-b"]])
def test_a_listing_that_cant_be_read_is_a_usage_error(rounds, capsys, argv):
    assert main(["list", *argv]) == 2
    assert capsys.readouterr().out == ""


def test_the_core_command_runs_list(rounds, capsys):
    assert cli.main(["rounds", "list", "--waiting", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["computed"] == NOW


def test_help_says_what_each_listing_is(capsys):
    assert main(["list", "--help"]) == 0

    said = " ".join(capsys.readouterr().out.split())
    for part in ("--waiting", "--closed", "--questions", "--json",
                 "what waits on the operator", "the rounds that have ended"):
        assert part in said


# -- the numbers -------------------------------------------------------------------------

def close(round_dir, slug, held, *, at=T6):
    """End a round with a closing event that holds `held` as its numbers, or none."""
    log.append(log.round_log(round_dir / slug), "round.closed",
               {} if held is None else {"numbers": held}, by="planner", at=at)


def test_the_numbers_of_the_closed_rounds_are_summed_and_a_dropped_one_s_are_not(
        rounds, tmp_path, capsys):
    close(rounds, "a-round", {"folds": 1, "step_time_s": {"commission B1": 30},
                              "findings": {"major": 1, "minor": 0},
                              "round_time_s": 90, "longest_gap": {
                                  "since": T6, "until": T6, "due": []}})
    close(tmp_path / "notes-b" / "rounds", "c-round",
          {"folds": 2, "step_time_s": {"commission B1": 5, "build B1": 60},
           "findings": {"major": 0, "minor": 2}})
    dropping.drop(B, by="operator", record="comms:30", run_by="planner", at=T6)

    found = data(capsys, "--numbers")

    assert found["rounds"] == [A, C] and found["uncounted"] == []
    assert found["numbers"] == {"folds": 3,
                                "step_time_s": {"commission B1": 35, "build B1": 60},
                                "findings": {"major": 1, "minor": 2},
                                "round_time_s": 90}
    assert found["timed"] == [A]
    text = printed(capsys, "--numbers")
    assert text.startswith("numbers of 2 closed rounds\n  design: passes 0, ")
    assert ("\n  time in steps, overlapping (steps due side by side each count the same "
            "time): commission B1 35s, build B1 1m\n") in text
    assert "\n  time open: 1m 30s, open to close" in text
    assert ("\n  time open sums 1 of the 2 rounds: the others closed before their "
            "closing held it\n") in text
    assert data(capsys, "proj-a", "--numbers")["rounds"] == [A]


def test_a_closed_round_whose_closing_holds_no_numbers_is_named_and_not_summed(
        rounds, capsys):
    close(rounds, "a-round", None)

    found = data(capsys, "proj-a", "--numbers")

    assert (found["rounds"], found["numbers"], found["uncounted"]) == ([], {}, [A])
    assert printed(capsys, "proj-a", "--numbers") == (
        "no round of proj-a has closed with its numbers\n"
        f"closed with no numbers, not summed: {A}\n")


def test_a_round_whose_log_can_t_be_read_is_named_and_not_summed(rounds, capsys):
    close(rounds, "b-round", {"folds": 1})
    spoil(rounds)

    found = data(capsys, "proj-a", "--numbers")

    assert found["rounds"] == [B] and found["numbers"] == {"folds": 1}
    [reason] = found["unreadable"]
    assert str(log.round_log(rounds / "a-round")) in reason


def test_the_numbers_are_the_same_with_no_index(rounds, capsys):
    close(rounds, "a-round", {"folds": 1})
    paths.index_file().unlink()
    assert listing.numbers("proj-a", refresh=False).numbers == {"folds": 1}


def test_the_numbers_are_a_listing_of_their_own(rounds, capsys):
    for other in ("--closed", "--waiting", "--questions"):
        assert main(["list", "--numbers", other]) == 2
        assert "are each a listing of their own" in capsys.readouterr().err
    assert main(["list", A, "--numbers"]) == 3
    assert f"moxi rounds show {A}" in capsys.readouterr().err


# -- one reading for several listings ------------------------------------------------------

def _counted_reads(monkeypatch):
    from moxi_rounds import open_builds
    calls = []
    real = open_builds.read

    def read(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(open_builds, "read", read)
    return calls


def test_projects_read_once_list_the_rounds_and_what_waits_the_same(rounds):
    waiting_setup()
    given = listing.projects(refresh=False)
    assert (listing.rounds(given=given).data()
            == listing.rounds(refresh=False).data())
    assert (listing.rounds(given=given, ended=True).data()
            == listing.rounds(refresh=False, ended=True).data())
    assert (listing.waiting(given=given).data()
            == listing.waiting(refresh=False).data())


def test_the_open_builds_read_already_are_not_read_again(rounds, monkeypatch):
    from moxi_rounds import open_builds
    opening.open_round("proj-a/d-round", description="a placeholder round",
                       by="planner", flow="fix", at=T1)
    round_log = log.round_log(rounds / "d-round")
    log.append(round_log, "stage.declared", {"id": "B1", "repo": "proj-a",
                                             "branch": "branch-b1"}, by="planner")
    log.append(round_log, "build.commissioned", {
        "stage": "B1", "repo": "proj-a", "branch": "branch-b1", "base": "0" * 40,
        "target": "main", "builder": "builder-1", "build": "0123456789abcdef"},
        by="lead")
    read = open_builds.read()
    calls = _counted_reads(monkeypatch)
    given = listing.rounds(read=read, refresh=False)
    assert calls == []
    assert given.data() == listing.rounds(refresh=False).data()
    assert calls == [1]


def test_seen_given_for_a_round_reads_no_git_for_its_step(rounds, monkeypatch):
    from moxi_rounds import checking
    opening.open_round("proj-a/d-round", description="a placeholder round",
                       by="planner", flow="fix", at=T1)
    round_log = log.round_log(rounds / "d-round")
    log.append(round_log, "stage.declared", {"id": "B1", "repo": "proj-a",
                                             "branch": "branch-b1"}, by="planner")
    log.append(round_log, "build.commissioned", {
        "stage": "B1", "repo": "proj-a", "branch": "branch-b1", "base": "0" * 40,
        "target": "main", "builder": "builder-1", "build": "0123456789abcdef"},
        by="lead")
    calls = []
    monkeypatch.setattr(checking, "seen_of", lambda *args, **kwargs: calls.append(1))
    listing.rounds(refresh=False, seen={"proj-a/d-round": {}},
                   on_closed=lambda name: False)
    assert calls == []


def test_what_waits_without_git_lists_no_build_and_reads_none(rounds, monkeypatch):
    waiting_setup()
    calls = _counted_reads(monkeypatch)
    found = listing.waiting(refresh=False, read_git=False).data()
    assert calls == []
    assert found["builds"] == []
    whole = listing.waiting(refresh=False).data()
    assert {key: value for key, value in found.items() if key != "builds"} == {
        key: value for key, value in whole.items() if key != "builds"}


# -- the lead ----------------------------------------------------------------------------

def test_each_round_listed_as_data_carries_its_lead(rounds, capsys):
    from moxi_rounds import leads

    leads.mark(A, "atlas-lead", by="planner")
    assert cli.main(["projects", "set", "proj-a", "--lead", "kestrel"]) == 0
    capsys.readouterr()

    assert main(["list", "--json"]) == 0
    found = {one["name"]: one["lead"] for one in json.loads(capsys.readouterr().out)[
        "rounds"]}
    assert found == {A: {"name": "atlas-lead", "from": "round"},
                     B: {"name": "kestrel", "from": "project"}, C: None}


def test_lead_keeps_the_listing_to_the_rounds_a_lead_leads_any_scope_left_off(
        rounds, capsys):
    from moxi_rounds import leads

    leads.mark(A, "atlas-lead@home", by="planner")
    assert cli.main(["projects", "set", "proj-a", "--lead", "kestrel"]) == 0
    capsys.readouterr()

    assert [one["name"] for one in data(capsys, "--lead", "atlas-lead")["rounds"]] == [A]
    assert [one["name"] for one in data(capsys, "--lead", "kestrel@x")["rounds"]] == [B]
    assert data(capsys, "--lead", "nobody")["rounds"] == []
    assert main(["list", "--waiting", "--lead", "kestrel"]) != 0


def test_the_rounds_as_lines_say_no_lead(rounds, capsys):
    from moxi_rounds import leads

    leads.mark(A, "atlas-lead", by="planner")
    capsys.readouterr()

    assert main(["list"]) == 0
    assert "atlas-lead" not in capsys.readouterr().out


def test_what_waits_says_whether_each_open_question_has_a_current_prepared_answer(
        rounds, capsys, tmp_path):
    ask(options=["a=prose yes, parsed rows no", "b=both follow the settings"])
    ask(text=OTHER, at=T2, options=["a=prose yes, parsed rows no",
                                    "b=both follow the settings"])
    for question_id in ("Q1", "Q2"):
        path = tmp_path / f"{question_id}.md"
        path.write_text("```toml rounds\n" + "\n".join([
            'kind = "answer"', f'question = "{question_id}"', 'by = "builder-1"',
            'model = "a-model"', 'recommend = "a"', 'sure = "medium"',
            'why = "prose is read"', 'flips = "a row read aloud"',
            'read = ["comms:1234567"]',
            '[[option]]', 'key = "a"', 'costs = "time"', 'forecloses = "nothing"',
            '[[option]]', 'key = "b"', 'costs = "more"', 'forecloses = "nothing"',
        ]) + "\n```\n", encoding="utf-8")
        preparing.prepare(A, question_id, path, by="helper", at=T3)
    options.fill(A, "Q2", by="helper", options=["c=neither does"])

    out = printed(capsys, "--waiting")

    assert "options: a, b   prepared: current\n" in out
    assert "options: a, b, c   prepared: prepared for other options\n" in out
    rows = json.loads(printed(capsys, "--waiting", "--json"))["open"]
    found = {row["id"]: row["prepared"]["current"] for row in rows if "prepared" in row}
    assert found == {"Q1": True, "Q2": False}


# -- the levels and the kinds ruled ------------------------------------------------------

def leveled_round(leveled):
    """The round A with B1 plain, B2 at critical with a rank, B3 marked urgent before
    levels, B4 parked by its level, B5 low and B6 of kind work at the plain level."""
    from test_show import set_level

    round_dir = leveled(B6="work")
    set_level(round_dir, "B2", "critical", kind="red-main", rank=2)
    log.append(log.round_log(round_dir), "queue.urgent", {"stage": "B3", "by": "coder"},
               by="coder")
    set_level(round_dir, "B4", "parked", kind="backlog", record="comms:50")
    set_level(round_dir, "B5", "low")
    return round_dir


def listed_line(**given) -> str:
    (line,) = [one for one in listing.rounds_as_text(listing.rounds(**given)).splitlines()
               if one.startswith(A)]
    return line


LEVELS_PART = ("   levels: B2 critical (kind red-main, rank 2), B3 urgent (marked before "
               "levels), B5 low   parked: B4 (level parked, kind backlog, record comms:50)   ")


def test_the_list_says_each_build_that_is_not_plain_from_the_index_with_no_log_read(
        leveled, monkeypatch):
    leveled_round(leveled)

    def refused(*_args, **_kwargs):
        raise AssertionError("a log was read")

    monkeypatch.setattr(listing, "_step", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(log, "read", refused)
    monkeypatch.setattr(log, "read_round", refused)
    line = listed_line(read_git=False)
    assert LEVELS_PART in line
    assert line.endswith("open questions: 0   parked questions: 0")
    (one,) = [round_ for round_ in listing.rounds(read_git=False).rounds
              if round_.name == A]
    assert one.data()["levels"] == [
        {"stage": "B2", "level": "critical", "kind": "red-main", "rank": 2,
         "old_urgent": False},
        {"stage": "B3", "level": None, "kind": None, "rank": 0, "old_urgent": True},
        {"stage": "B4", "level": "parked", "kind": "backlog", "rank": 0,
         "old_urgent": False},
        {"stage": "B5", "level": "low", "kind": None, "rank": 0, "old_urgent": False}]
    assert one.data()["kinds_ruled"] == []


def test_a_stale_row_gives_the_same_from_the_log(leveled, monkeypatch):
    leveled_round(leveled)
    monkeypatch.setattr(listing, "_step", lambda *_args, **_kwargs: None)
    fresh = listed_line(read_git=False, refresh=False)
    assert LEVELS_PART in fresh
    reads: list[str] = []
    real = log.parse_round

    def counted(path, data):
        reads.append(str(path))
        return real(path, data)

    # A row of another version is stale: the index derives it again from the log.
    monkeypatch.setattr(log, "parse_round", counted)
    monkeypatch.setattr(index, "DERIVED", index.DERIVED + 1)
    assert listed_line(read_git=False, refresh=False) == fresh
    assert reads


def test_a_kind_ruling_that_stands_is_said_and_one_taken_back_is_not(leveled):
    from moxi_rounds import ruling

    leveled()
    first = ruling.rule(A, item="kind:ruled", record="comms:51", by="lead")
    assert "   kind ruled: ruled   " in listed_line(read_git=False)
    second = ruling.rule(A, item="kind:ruled", record="comms:52", by="lead")
    ruling.rule(A, item=f"revoke:{first.id}", record="comms:53", by="lead")
    assert "   kind ruled: ruled   " in listed_line(read_git=False)
    ruling.rule(A, item=f"revoke:{second.id}", record="comms:54", by="lead")
    line = listed_line(read_git=False)
    assert "kind ruled" not in line and "levels:" not in line


def test_a_round_whose_builds_are_plain_has_no_levels_part(leveled):
    from test_show import set_level

    round_dir = leveled(B2="work")
    set_level(round_dir, "B3", "normal", kind="work")
    line = listed_line(read_git=False)
    assert "levels:" not in line and "kind ruled" not in line
    (one,) = [found for found in listing.rounds(read_git=False).rounds if found.name == A]
    assert one.data()["levels"] == [] and one.data()["kinds_ruled"] == []


def test_levels_of_other_names_and_one_no_longer_configured_read_by_their_names(
        leveled, write_config):
    from test_show import RENAMED, set_level

    write_config(RENAMED)
    round_dir = leveled()
    set_level(round_dir, "B1", "now", kind="red-main")
    set_level(round_dir, "B2", "usual", rank=2)
    set_level(round_dir, "B3", "hotfix")
    set_level(round_dir, "B4", "shelved")
    set_level(round_dir, "B5", "usual")
    line = listed_line(read_git=False)
    assert "   levels: B1 now (kind red-main), B2 usual (rank 2), B3 hotfix   " in line
    assert "   parked: B4 (level shelved)   " in line


def test_a_stage_parked_by_its_project_reads_parked_in_the_list(leveled, capsys):
    from test_show import set_level

    round_dir = leveled()
    set_level(round_dir, "B1", "priority", kind="ruled")
    assert main(["mark", "proj-a", "--park", "--record", "comms:55", "--as",
                 "planner"]) == 0
    capsys.readouterr()
    line = listed_line(read_git=False)
    assert "levels:" not in line
    assert "   parked: B1, B2, B3, B4, B5, B6 " in line
    assert "still runs" not in line


def test_an_ended_round_has_neither_part(leveled):
    leveled_round(leveled)
    dropping.drop(A, by="operator", record="comms:56", run_by="planner")
    (line,) = [one for one in listing.rounds_as_text(listing.rounds(
        ended=True, read_git=False)).splitlines() if one.startswith(A)]
    assert "levels:" not in line and "kind ruled" not in line
    assert line.endswith("parked questions: 0")
