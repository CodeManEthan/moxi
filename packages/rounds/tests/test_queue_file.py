"""The queue file's short form: the same members, batches, notices and lines as the
whole file, kept apart from the whole form, and what a page's board reads through it
when a queue file holds a line that is no event or can't be read at all."""

from __future__ import annotations

import json
import logging
import tracemalloc

import pytest

from moxi_rounds import queue_file, telling

REPO = "proj-a"
OTHER = "proj-b"
AT = "2026-11-08T19:12:30Z"


def _line(event: dict) -> bytes:
    return (json.dumps(event) + "\n").encode("utf-8")


def _join(name: str, tip: str) -> dict:
    return {"event": queue_file.JOIN, "at": AT, "round": name, "stage": "B1",
            "tip": tip, "main": "m0", "urgent": False, "by": "tester"}


def _batch(batch_id: str, name: str, tip: str) -> dict:
    return {"event": queue_file.BATCH, "at": AT, "state": "built", "id": batch_id,
            "n": 1, "main": "m0", "branch": f"queue-{batch_id}",
            "members": [{"round": name, "stage": "B1", "tip": tip}]}


def _run(batch_id: str, number: int) -> dict:
    return {"event": queue_file.RUN, "at": AT, "batch": batch_id, "kind": "read",
            "runs": [str(number)], "at_s": float(number),
            "workflows": [{"path": ".github/workflows/ci.yml", "name": "ci",
                           "jobs": [{"name": f"job-{k}", "state": "completed",
                                     "conclusion": "success"} for k in range(5)]}],
            "waiting": ["ci"], "before_jobs": {"ci": 5},
            "argv": ["git", "push", "origin", f"queue-{batch_id}"],
            "check": {"argv": ["true"], "exit_code": 0}}


def _told(key: str, delivery: str) -> dict:
    return {"event": queue_file.TOLD, "at": AT, "key": key, "to": "lead-a",
            "about": "landed", "text": "B1 landed.", "delivery": delivery,
            "member": ["proj-a/one", "B1"]}


def _write(repo: str, events: list[dict]) -> None:
    path = queue_file.queue_file(repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join(_line(one) for one in events))


def _append(repo: str, events: list[dict]) -> None:
    with queue_file.queue_file(repo).open("ab") as fh:
        fh.write(b"".join(_line(one) for one in events))


def _rows(*, short: bool) -> list[dict]:
    if short:
        return telling.unresolved_rows(read=lambda repo: queue_file.read(repo, short=True))
    return telling.unresolved_rows()


def _same_as_whole(repo: str) -> None:
    """The short form of the repo's queue reads as the whole file does, but for the
    fields it leaves out of each run."""
    short, whole = queue_file.read(repo, short=True), queue_file.read(repo)
    assert len(short.events) == len(whole.events)
    for one, every in zip(short.events, whole.events, strict=True):
        if every.get("event") == queue_file.RUN:
            assert not set(one) & queue_file.SHORT_LEFT_OUT
            assert "argv" not in one.get("check", {})
            assert {key: value for key, value in every.items()
                    if key not in queue_file.SHORT_LEFT_OUT and key != "check"} == {
                        key: value for key, value in one.items() if key != "check"}
        else:
            assert one == every
    assert {one.key for one in short.queued()} == {one.key for one in whole.queued()}
    assert ([(one.id, one.members, [run.get("runs") for run in one.runs])
             for one in short.batches]
            == [(one.id, one.members, [run.get("runs") for run in one.runs])
                for one in whole.batches])
    assert short.candidate_runs == whole.candidate_runs
    assert _rows(short=True) == _rows(short=False)


def test_the_short_form_reads_as_the_whole_file_as_it_grows_is_replaced_and_is_cut():
    _write(REPO, [_join("proj-a/one", "t1"), _join("proj-a/two", "t2"),
                  _batch("q1", "proj-a/one", "t1"), _run("q1", 1), _told("k1", "refused")])
    with queue_file.kept(REPO, short=True):
        _same_as_whole(REPO)
        _append(REPO, [_run("q1", 2), _told("k2", "error"), _run("q1", 3)])
        _same_as_whole(REPO)
        assert [one["line"] for one in _rows(short=True)] == [5, 7]
        _write(REPO, [_told("k3", "refused"), _join("proj-a/three", "t3"), _run("q2", 9)])
        _same_as_whole(REPO)
        assert [one["line"] for one in _rows(short=True)] == [1]
        _write(REPO, [_told("k3", "refused")])
        _same_as_whole(REPO)
        _write(REPO, [])
        _same_as_whole(REPO)
    _write(REPO, [_run("q1", 4), _told("k4", "refused")])
    _same_as_whole(REPO)


@pytest.mark.parametrize("short_first", [True, False])
def test_a_reader_that_does_not_ask_for_the_short_form_reads_whole_events(short_first):
    _write(REPO, [_batch("q1", "proj-a/one", "t1"), _run("q1", 1)])
    first, second = ((True, False) if short_first else (False, True))
    with queue_file.kept(REPO, short=first), queue_file.kept(REPO, short=second):
        for _ in range(2):
            whole = queue_file.read(REPO).events[-1]
            short = queue_file.read(REPO, short=True).events[-1]
            assert whole == _run("q1", 1)
            assert not set(short) & queue_file.SHORT_LEFT_OUT
            _append(REPO, [_run("q1", 1)])
    with queue_file.appending(REPO) as (queue, _add):
        assert queue.events[-1] == _run("q1", 1)


# -- the board ---------------------------------------------------------------------------

ph = pytest.importorskip("moxi_rounds.pagehandlers")


@pytest.fixture
def two_queues(add_project, write_config, tmp_path, monkeypatch):
    """Two queue repos, `proj-a` and `proj-b`, each with a round whose build is open
    and a refused notice in its queue. The board's failures are logged anew."""
    from moxi_rounds import log, opening

    write_config(f'[projects.{REPO}]\nland = "queue"\n'
                 'check = { command = "true", scoped = "true --base {base}" }\n'
                 f'[projects.{OTHER}]\nland = "queue"\n'
                 'check = { command = "true", scoped = "true --base {base}" }\n')
    for repo in (REPO, OTHER):
        add_project(repo, notes_root=tmp_path / "notes" / repo)
        name = f"{repo}/one"
        opening.open_round(name, description="a placeholder round", by="planner",
                           flow="fix")
        round_dir = tmp_path / "notes" / repo / "rounds" / "one"
        log.append(log.round_log(round_dir), "stage.declared",
                   {"id": "B1", "repo": repo, "branch": "branch-b1", "after": []},
                   by="lead")
        log.append(log.round_log(round_dir), "build.commissioned",
                   {"stage": "B1", "repo": repo, "branch": "branch-b1", "base": "0" * 40,
                    "target": "main", "builder": "builder-1",
                    "build": "0123456789abcdef"}, by="lead")
        _write(repo, [_join(name, "t1"), _told(f"{repo}:k1", "refused")])
    monkeypatch.setattr(ph, "_logged", set())
    boards: list = []

    def board_():
        boards.append(ph.Board())
        return boards[-1]

    yield board_
    for one in boards:
        one.close()


def _repos(value: dict) -> list[str]:
    return [one["repo"] for one in value["notices"]]


def test_both_queues_give_their_notices_and_members(two_queues):
    value = two_queues().current()
    assert value["state"] == "up"
    assert _repos(value) == [REPO, OTHER]
    assert [one["line"] for one in value["notices"]] == [2, 2]


@pytest.mark.parametrize("breaking", ["a line that is no event", "no file to read"])
def test_a_queue_that_can_t_be_read_gives_nothing_and_the_board_stays_up(
        two_queues, breaking, caplog):
    path = queue_file.queue_file(REPO)
    if breaking == "a line that is no event":
        with path.open("ab") as fh:
            fh.write(b"not an event\n")
    else:
        path.unlink()
        path.mkdir()
    with caplog.at_level(logging.ERROR, logger=ph._logger.name):
        first = two_queues().current()
        second = two_queues().current()
    for value in (first, second):
        assert value["state"] == "up"
        assert _repos(value) == [OTHER]
    logged = [one for one in caplog.records if "reading a queue" in one.getMessage()]
    assert len(logged) == 1


def test_a_board_keeps_no_queue_file_open_for_a_repo_with_no_open_build(two_queues,
                                                                          tmp_path):
    from moxi_rounds import log

    round_dir = tmp_path / "notes" / OTHER / "rounds" / "one"
    log.append(log.round_log(round_dir), "build.dropped", {"stage": "B1"}, by="lead")
    board_ = two_queues()
    value = board_.current()
    assert _repos(value) == [REPO, OTHER]
    assert sorted(board_.queues) == [str(queue_file.queue_file(REPO))]
    assert str(queue_file.queue_file(OTHER)) not in {
        key if isinstance(key, str) else key[0] for key in queue_file._kept_open}


def test_the_short_form_never_holds_every_whole_event_at_once():
    """What the short form leaves out goes as each line is parsed: reading a file takes
    little more memory at its most than its short events."""
    path = queue_file.queue_file(REPO)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"event": queue_file.RUN, "at": "2026-01-01T00:00:00Z",
                       "workflows": [{"name": f"job {n}", "url": "u" * 90}
                                     for n in range(200)]})
    path.write_text((line + "\n") * 200, encoding="utf-8")
    tracemalloc.start()
    try:
        with queue_file.kept(REPO, short=True):
            assert len(queue_file.read(REPO, short=True).events) == 200
            peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < path.stat().st_size / 4
