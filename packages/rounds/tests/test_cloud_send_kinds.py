"""What every cloud sender shares (`cloud_place.SendKind` and the steps that take one), run
with a second kind beside the check's: its records, its count of sessions, its settings,
its ticket at the quiet gate and its words are its own, and a row of its count is never
judged by the check's rule."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

import pytest
from test_check_by_ci import made  # noqa: F401 -- fixture
from test_check_in_cloud import ROUND, ask, configure, events  # noqa: F401 -- configure is a fixture
from test_queue_join import repo  # noqa: F401 -- fixture

from moxi import files
from moxi_rounds import cloud_check, cloud_place, cloud_send, folders, log, quiet, settings
from moxi_rounds import state as states

CODE = "c" * 40
WAIT_S = 1000.0
TRIAL_TABLE = {"remote": "origin", "wait_s": WAIT_S, "at_once": 1, "start": "trial-task",
               "branch": "trial/{name}/{stage}", "push_env": {}}
#: What the second kind's reader saw of each branch, by branch; a branch not named holds
#: nothing.
HELD: dict[str, cloud_check.Read] = {}


def trial_result(state: states.State, stage: str, request: Mapping) -> dict | None:
    found = [one for one in state.history
             if one["type"] == "trial.ended" and one["n"] > request["n"]
             and one.get("stage") == stage and one.get("branch") == request.get("branch")]
    return found[-1] if found else None


def trial_read(_worktree: Path, request: Mapping, *, remote: str,
               within_s: float | None = None) -> cloud_check.Read:
    assert remote == "origin"
    return HELD.get(str(request["branch"]), cloud_check.Read(cloud_check.PENDING))


#: A second kind of send, which only this file knows.
TRIAL = cloud_place.SendKind(
    word="trial", requested="trial.requested", sending="trial.sending", sent="trial.sent",
    table="cloud_trial", sessions_dir="cloud-trials", command="moxi rounds trial {name} {stage}",
    settings_of=lambda _settings, _repo: dict(TRIAL_TABLE), result_of=trial_result,
    read=trial_read)


@pytest.fixture(autouse=True)
def nothing_held():
    HELD.clear()
    yield
    HELD.clear()


def raw(path: Path, kind: str, **fields) -> dict:
    """Append an event of `kind` to the log `path` as the log writes one, with no check of
    its type: the second kind's records are known to no log."""
    last = len(log.read(path))
    event = {"v": 1, "n": last + 1, "at": log.stamp(), "actor": "coder", "type": kind,
             **fields}
    files.append_record(path, event, max_bytes=None, durable=True)
    return event


def sent(path: Path, kind: cloud_place.SendKind, request: Mapping, *outcomes,
         retry: bool | None = None) -> None:
    """A send of `request` for each of `outcomes`, recorded with `kind`'s names; None for a
    send with no outcome."""
    fields = {key: request[key] for key in ("stage", "commit", "merge_base", "branch")}
    fields["push_commit"] = CODE
    for outcome in outcomes:
        raw(path, kind.sending, **fields)
        if outcome is not None:
            raw(path, kind.sent, **fields, outcome=outcome, retry=retry)


def trial_request(path: Path, like: Mapping) -> dict:
    """A request of the second kind on the branch, tip and base of the check's `like`."""
    return raw(path, TRIAL.requested, **{key: like[key] for key in (
        "stage", "commit", "merge_base", "branch")})


def folded(path: Path) -> states.State:
    return states.fold(log.read_round(path))


# -- the check's kind ----------------------------------------------------------------------

def test_the_check_s_kind_keeps_its_names_on_disk_and_in_its_records():
    check = cloud_place.CHECK
    assert (check.word, check.words, check.requested, check.sending, check.sent) == (
        "check", "checks", cloud_check.REQUESTED, "check.sending", "check.sent")
    assert (cloud_send.SENDING, cloud_send.SENT, cloud_send.SESSIONS_DIR) == (
        check.sending, check.sent, "cloud-sessions")
    assert (check.table, check.command_of(ROUND, "B2")) == (
        "cloud_check", f"moxi rounds check {ROUND} B2")
    assert cloud_send.Checked.kind is check
    assert cloud_send.sessions_file("proj-a").parts[-2:] == ("cloud-sessions", "proj-a.json")
    assert cloud_send.sessions_file("proj-a", kind=TRIAL).parts[-2:] == (
        "cloud-trials", "proj-a.json")
    assert cloud_send.Sessions("proj-a").file == cloud_send.sessions_file("proj-a")


# -- the records -----------------------------------------------------------------------------

def test_the_sends_of_a_request_are_read_by_its_own_kind(made, configure):  # noqa: F811
    path, _tree, _bare = made()
    ask()
    [check] = events(path, cloud_check.REQUESTED)
    trial = trial_request(path, check)  # on the same branch as the check's request
    sent(path, cloud_place.CHECK, check, cloud_place.STARTED)
    sent(path, TRIAL, trial, cloud_place.REFUSED, retry=True)
    state = folded(path)

    [(trial_sending, trial_sent)] = cloud_place.sends(state, "B1", trial, kind=TRIAL)
    assert (trial_sending["type"], trial_sent["outcome"]) == ("trial.sending", "refused")
    [(check_sending, check_sent)] = cloud_place.sends(state, "B1", check,
                                                      kind=cloud_place.CHECK)
    assert (check_sending["type"], check_sent["outcome"]) == ("check.sending", "started")
    assert cloud_send.sends(state, "B1", check) == [(check_sending, check_sent)]

    assert cloud_place.refused_since(state, "B1", trial, wait_s=WAIT_S,
                                     kind=TRIAL) == trial_sent
    assert cloud_place.refused_since(state, "B1", check, wait_s=WAIT_S,
                                     kind=cloud_place.CHECK) is None
    assert not cloud_place.sent_unended(state, "B1", trial, kind=TRIAL)
    assert cloud_place.sent_unended(state, "B1", check, kind=cloud_place.CHECK)


def test_a_request_s_state_is_read_by_its_own_kind(made, configure):  # noqa: F811
    path, _tree, _bare = made()
    ask()
    [check] = events(path, cloud_check.REQUESTED)
    trial = trial_request(path, check)
    sent(path, cloud_place.CHECK, check, cloud_place.STARTED)
    pending = cloud_check.Read(cloud_check.PENDING)

    def stands(request, kind, passed_s=0.0):
        return cloud_place.standing(folded(path), "B1", request, pending, wait_s=WAIT_S,
                                    passed_s=lambda _event: passed_s, kind=kind)

    # The check's send on the same branch is no send of the trial's.
    assert (stands(trial, TRIAL).state, stands(check, cloud_place.CHECK).state) == (
        "unsent", "running")
    sent(path, TRIAL, trial, cloud_place.UNCLEAR)
    found = stands(trial, TRIAL, WAIT_S - 1)
    assert (found.state, found.since["type"]) == ("running", "trial.sending")
    assert stands(trial, TRIAL, WAIT_S).state == "dead"
    raw(path, "trial.ended", stage="B1", branch=trial["branch"])
    assert stands(trial, TRIAL).state == "done"
    assert stands(check, cloud_place.CHECK).state == "running"


def test_a_request_is_found_by_its_number_only_as_one_of_its_kind(made, configure):  # noqa: F811
    path, _tree, _bare = made()
    ask()
    [check] = events(path, cloud_check.REQUESTED)
    trial = trial_request(path, check)
    state = folded(path)

    assert cloud_place.request_numbered(state, "B1", trial["n"], kind=TRIAL) == trial
    assert cloud_place.request_numbered(state, "B1", check["n"], kind=TRIAL) is None
    assert cloud_place.request_numbered(state, "B1", trial["n"],
                                        kind=cloud_place.CHECK) is None
    assert cloud_send._request_numbered(state, "B1", check["n"]) == check


# -- a row given away ------------------------------------------------------------------------

def idle(named: Mapping, kind: cloud_place.SendKind, tree, table: Mapping) -> bool:
    return cloud_place.idle_under_lock(
        named, kind=kind, settings=settings.load(), worktree=tree.root,
        table=lambda: table, passed_s=lambda _event: 0.0)


def test_a_row_is_judged_by_the_rule_of_its_own_kind_only(made, configure):  # noqa: F811
    path, tree, _bare = made()
    ask()
    [check] = events(path, cloud_check.REQUESTED)
    check_table = cloud_send.own.cloud_check(settings.load(), "proj-a")
    row = {"round": ROUND, "stage": "B1", "n": check["n"], "mark": "m"}

    # Nothing is going for the check's request: by the check's rule its row goes...
    assert idle(row, cloud_place.CHECK, tree, check_table)
    # ...but a row of the trial's count that names that line is no request of the trial's.
    assert not idle(row, TRIAL, tree, TRIAL_TABLE)

    trial = trial_request(path, check)
    trial_row = {**row, "n": trial["n"]}
    assert idle(trial_row, TRIAL, tree, TRIAL_TABLE)
    assert not idle(trial_row, cloud_place.CHECK, tree, check_table)
    sent(path, TRIAL, trial, cloud_place.STARTED)
    assert not idle(trial_row, TRIAL, tree, TRIAL_TABLE)
    # The check's own request is judged as it was: the trial's send is none of its.
    assert idle(row, cloud_place.CHECK, tree, check_table)
    HELD[str(trial["branch"])] = cloud_check.Read(cloud_check.RESULT, CODE)
    assert idle(trial_row, TRIAL, tree, TRIAL_TABLE)


def test_a_row_with_nothing_to_read_it_from_stays(made, configure):  # noqa: F811
    path, _tree, _bare = made()
    ask()
    [check] = events(path, cloud_check.REQUESTED)
    trial = trial_request(path, check)
    row = {"round": ROUND, "stage": "B1", "n": trial["n"], "mark": "m"}

    assert not cloud_place.idle_under_lock(
        row, kind=TRIAL, settings=settings.load(), worktree=None,
        table=lambda: TRIAL_TABLE, passed_s=lambda _event: 0.0)
    assert not cloud_place.idle_under_lock(
        {**row, "round": "no-such/round"}, kind=TRIAL, settings=settings.load(),
        worktree=Path("."), table=lambda: TRIAL_TABLE, passed_s=lambda _event: 0.0)


# -- the count, the gate and the words -------------------------------------------------------

def test_a_count_of_another_kind_is_a_file_of_its_own(configure):  # noqa: F811
    trials = cloud_send.Sessions("proj-a", kind=TRIAL)
    checks = cloud_send.Sessions("proj-a")

    assert trials.add("trial/a", wait_s=WAIT_S, at_once=1)
    assert not trials.add("trial/b", wait_s=WAIT_S, at_once=1)
    assert checks.add("check/a", wait_s=WAIT_S, at_once=1)
    trials.note_nothing_taken("away", after_s=60, wait_s=WAIT_S)

    assert (trials.going(), checks.going()) == (("trial/a",), ("check/a",))
    assert checks.nothing_taken(wait_s=WAIT_S) is None
    assert trials.nothing_taken(wait_s=WAIT_S).why == "away"
    assert "trial/a" not in json.loads(checks.file.read_text())
    assert trials.file.parent.name == "cloud-trials" != checks.file.parent.name


def test_a_send_of_another_kind_holds_a_ticket_of_its_own_word(monkeypatch):
    verbs = []

    def enter(verb, *_args, **_options):
        verbs.append(verb)

    monkeypatch.setattr(quiet, "enter", enter)
    with cloud_send.at_work(ROUND, "B1", None, kind=TRIAL):
        pass
    with cloud_send.at_work(ROUND, "B1", None):
        pass

    assert verbs == ["trial", "check"]


class Trial(cloud_send.Checked):
    kind = TRIAL


def test_a_sender_of_another_kind_reads_its_own_table_and_says_its_own_words(
        made, configure):  # noqa: F811
    made()
    found = settings.load()
    said = []
    one = Trial(ROUND, "B1", repo="proj-a", by="coder", settings=found,
                home=folders.home("proj-a", found), slug="a-round", stamp=None,
                say=said.append)

    assert one.command == f"moxi rounds trial {ROUND} B1"
    assert one.table() == TRIAL_TABLE
    one._say_waiting("trial/x", 2)
    one._say_waiting("trial/y", 1)
    assert said == [
        "waiting to send: 0 of proj-a's cloud sessions going, at most 1 at once; 2 trials ahead",
        "waiting to send: 0 of proj-a's cloud sessions going, at most 1 at once; 1 trial ahead"]
