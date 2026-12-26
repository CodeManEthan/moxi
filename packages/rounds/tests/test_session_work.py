"""What a session works on, as the board's `work` gives it, gathered by rounds' page from
rounds written through rounds' own write path: a session's claim on an open build, and a
lead's open rounds.

In the project `wren`, whose own lead is `pat`:

- `alpha`, led by `ann`: B1 claimed by session S1, which claims `beta`'s B1 later; B2
  claimed by S2 through a subagent; B3 claimed by S3 and landed; B4 claimed by S6's main
  loop.
- `beta`, led by `ann`: B1 claimed by S1, by a harness that found no session, and by S4
  and then S5 in one role, so S4's record ended.
- `gamma` and `delta`, led by `gus`, with no build.
- `epsilon`, with no lead of its own, so `pat` leads it: B1, unclaimed. `zeta`, the same,
  with no build.
- `eta`, led by `ivy`: B1 commissioned a day ago and claimed then by S7, quiet since.
- `theta`, led by `ivy`: B1 claimed by S8, and an event of B1 whose time does not read.

With `queued`, `wren` lands through a queue whose file holds alpha's B4, joined, and ten
reads of CI after it, written as another process writes them.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from moxi_rounds import (board, build_count, builds, ci_times, leads, log, opening,
                         queue_file)

ph = pytest.importorskip("moxi_rounds.pagehandlers")

PROJECT = "wren"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    """Each test gathers on a board of its own, closed after it."""
    board_ = ph.Board()
    monkeypatch.setattr(ph, "BOARD", board_)
    monkeypatch.setattr(ph, "_logged", set())
    yield
    board_.close()


def ago(hours: float) -> str:
    return ci_times.iso(datetime.now(timezone.utc) - timedelta(hours=hours))


def add(rounds_dir: Path, slug: str, event_type: str, hours: float, **fields) -> None:
    log.append(log.round_log(rounds_dir / slug), event_type, fields, by="lead", at=ago(hours))


def commission(rounds_dir: Path, slug: str, stage: str, build: str, hours: float) -> None:
    add(rounds_dir, slug, "build.commissioned", hours, stage=stage, repo=PROJECT,
        branch=f"{slug}-{stage.lower()}", base="0" * 40, target="main", builder="builder-1",
        build=build, worktree=f"/w/{slug}-{stage}")


def claim(rounds_dir: Path, slug: str, stage: str, build: str, hours: float, *,
          session: str | None, role: str = "builder", act: str | None = None,
          harness: str = "claude") -> None:
    fields = {"stage": stage, "build": build, "role": role, "harness": harness,
              "act": act or f"act-{slug}-{stage}-{role}-{session}"}
    if session is not None:
        fields["session"] = session
    add(rounds_dir, slug, "build.claimed", hours, **fields)


def open_round(slug: str, lead: str | None = None) -> None:
    opening.open_round(f"{PROJECT}/{slug}", description=f"the {slug} round", by="planner")
    if lead is not None:
        leads.mark(f"{PROJECT}/{slug}", lead, by="planner")


@pytest.fixture
def wren(add_project, tmp_path) -> Path:
    from moxi import cli

    add_project(PROJECT, tmp_path / "notes")
    assert cli.main(["projects", "set", PROJECT, "--lead", "pat"]) == 0
    rounds_dir = tmp_path / "notes" / "rounds"
    for slug, lead in (("alpha", "ann"), ("beta", "ann"), ("gamma", "gus"), ("delta", "gus"),
                       ("epsilon", None), ("zeta", None), ("eta", "ivy"), ("theta", "ivy")):
        open_round(slug, lead)
    for stage in ("B1", "B2", "B3", "B4"):
        commission(rounds_dir, "alpha", stage, f"alpha-{stage}", 3)
    claim(rounds_dir, "alpha", "B1", "alpha-B1", 2, session="S1")
    claim(rounds_dir, "alpha", "B2", "alpha-B2", 2, session="S2", act="act-2")
    add(rounds_dir, "alpha", "act.agent", 2, act="act-2", agent="helper")
    claim(rounds_dir, "alpha", "B3", "alpha-B3", 2, session="S3")
    add(rounds_dir, "alpha", "finish.done", 1.5, stage="B3", tip="1" * 40)
    claim(rounds_dir, "alpha", "B4", "alpha-B4", 2, session="S6", act="act-6")
    add(rounds_dir, "alpha", "act.agent", 2, act="act-6", agent=None)
    commission(rounds_dir, "beta", "B1", "beta-B1", 3)
    claim(rounds_dir, "beta", "B1", "beta-B1", 1, session="S1")
    claim(rounds_dir, "beta", "B1", "beta-B1", 1, session=None, role="checker",
          harness="codex")
    claim(rounds_dir, "beta", "B1", "beta-B1", 2, session="S4", role="reviewer")
    claim(rounds_dir, "beta", "B1", "beta-B1", 1.5, session="S5", role="reviewer")
    commission(rounds_dir, "epsilon", "B1", "epsilon-B1", 1)
    commission(rounds_dir, "eta", "B1", "eta-B1", 24)
    claim(rounds_dir, "eta", "B1", "eta-B1", 24, session="S7")
    commission(rounds_dir, "theta", "B1", "theta-B1", 3)
    claim(rounds_dir, "theta", "B1", "theta-B1", 2, session="S8")
    log.append(log.round_log(rounds_dir / "theta"), "verdict.recorded",
               {"kind": "build", "stage": "B1", "verdict": "publishable"}, by="critic",
               at="not a time")
    return rounds_dir


def column(name: str, stage: str) -> str:
    """The step the round's open build of `stage` is on, as the page's strip has it."""
    part = ph._part(ph.BOARD.records, ph.BOARD.held, name)
    return board.build_on(part, builds.current(part.state, stage))["step"]


def test_each_session_shows_the_open_build_it_holds_and_each_lead_its_rounds(wren):
    value = ph.BOARD.current()
    assert value["state"] == "up"
    name = lambda slug: f"{PROJECT}/{slug}"  # noqa: E731
    assert value["work"] == [
        # S1 claimed beta's B1 after alpha's: the newest shows.
        {"key": "claude/S1", "text": "beta B1 · building", "round": name("beta"),
         "column": column(name("beta"), "B1"), "stage": "B1"},
        {"key": "claude/S5", "text": "beta B1 · building", "round": name("beta"),
         "column": column(name("beta"), "B1"), "stage": "B1"},
        # Its main loop's claim, the agent known to be none.
        {"key": "claude/S6", "text": "alpha B4 · building", "round": name("alpha"),
         "column": column(name("alpha"), "B4"), "stage": "B4"},
        {"key": "claude/S7", "text": "eta B1 · quiet", "round": name("eta"),
         "column": column(name("eta"), "B1"), "stage": "B1"},
        # Of ann's two rounds, every build that hasn't ended: alpha's B1, B2, B4 and
        # beta's B1.
        {"key": "@ann", "text": "2 rounds · 4 builds", "round": None, "column": None,
         "stage": None},
        {"key": "@gus", "text": "2 rounds", "round": None, "column": None, "stage": None},
        # eta's one build is quiet, and theta can't be read.
        {"key": "@ivy", "text": "eta", "round": name("eta"), "column": None, "stage": None},
        # The project's lead, of its rounds with a build: epsilon, not zeta.
        {"key": "@pat", "text": "epsilon · 1 build", "round": name("epsilon"), "column": None,
         "stage": None},
    ]
    keys = [one["key"] for one in value["work"]]
    # A subagent's claim, a landed build's, one with no session, one whose record
    # ended and one of a round that can't be read are no session's work.
    for gone in ("claude/S2", "claude/S3", "claude/S4", "claude/S8"):
        assert gone not in keys
    assert not any(key.startswith("codex/") for key in keys)
    # theta's history can't be gone over, and the gather went on: its round is on the
    # board.
    assert ph.BOARD.rows[name("theta")].work is None
    assert name("theta") in {one["name"] for one in value["rounds"]}


def test_the_gather_says_what_each_open_build_and_unfinished_design_is_doing(wren):
    value = ph.BOARD.current()
    name = lambda slug: f"{PROJECT}/{slug}"  # noqa: E731
    found = {(one["round"], one["stage"]): one for one in value["doing"]}
    assert len(found) == len(value["doing"])
    assert {key: (one["place"], one["step"]) for key, one in found.items()
            if key[1] is not None} == {
        (name("alpha"), "B1"): ("running", "building"),
        (name("alpha"), "B2"): ("running", "building"),
        (name("alpha"), "B4"): ("running", "building"),
        # Its builder's claim, then a checker's.
        (name("beta"), "B1"): ("running", "checking"),
        (name("epsilon"), "B1"): ("running", "to-build"),
        (name("eta"), "B1"): ("stuck", "building"),
    }
    # Every design is still being written, but the one of the round that can't be read
    # is not said.
    assert {key[0] for key in found if key[1] is None} == {name(slug) for slug in (
        "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta")}
    # Each is what its round's row keeps, with when something last happened to it.
    work = ph.BOARD.rows[name("eta")].work
    [held] = work.builds
    assert found[(name("eta"), "B1")] == {
        "round": name("eta"), "stage": "B1", "place": "stuck", "step": held.facts.step,
        "since_at": held.facts.since_at, "last_at": ci_times.iso(held.build.last_at),
        "failed": None, "held_by": []}
    assert found[(name("eta"), None)]["since_at"] == work.design.since_at


def test_a_lead_of_one_round_with_one_build_says_it_in_the_singular(wren):
    leads.mark(f"{PROJECT}/zeta", "zed", by="planner")
    commission(wren, "zeta", "B1", "zeta-B1", 1)
    work = {one["key"]: one for one in ph.BOARD.current()["work"]}
    assert work["@zed"] == {"key": "@zed", "text": "zeta · 1 build", "round": f"{PROJECT}/zeta",
                            "column": None, "stage": None}
    assert work["@pat"]["text"] == "epsilon · 1 build"


def test_a_round_s_history_is_gone_over_again_only_when_its_part_is_made_again(
        wren, monkeypatch):
    read: list[str] = []
    real = build_count.builds_of

    def counting(name, events, **kwargs):
        read.append(name)
        return real(name, events, **kwargs)

    monkeypatch.setattr(build_count, "builds_of", counting)
    ph.BOARD.current()
    assert sorted(read) == sorted(f"{PROJECT}/{slug}" for slug in (
        "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta"))
    read.clear()
    add(wren, "gamma", "lead.changed", 0, lead="gwen")
    work = {one["key"]: one["text"] for one in ph.BOARD.current()["work"]}
    assert read == [f"{PROJECT}/gamma"]
    assert (work["@gwen"], work["@gus"]) == ("gamma", "delta")


def test_a_build_that_turns_quiet_says_so_at_the_next_gather(wren, monkeypatch):
    first = {one["key"]: one["text"] for one in ph.BOARD.current()["work"]}
    assert first["claude/S6"] == "alpha B4 · building"
    later = datetime.now(timezone.utc) + timedelta(hours=build_count.QUIET_HOURS)
    monkeypatch.setattr(ph.log, "stamp", lambda *_args: ci_times.iso(later))
    ph.BOARD.git_at = None
    work = {one["key"]: one["text"] for one in ph.BOARD.current()["work"]}
    assert work["claude/S6"] == "alpha B4 · quiet"
    # With no build that is not quiet, every round a name leads counts.
    assert (work["@ann"], work["@pat"]) == ("2 rounds", "2 rounds")


def test_a_round_whose_work_raises_has_its_own_unreadable_row_and_the_board_stands(
        wren, monkeypatch):
    real = build_count.builds_of

    def failing(name, events, **kwargs):
        if name == f"{PROJECT}/gamma":
            raise RuntimeError("gamma's history broke")
        return real(name, events, **kwargs)

    monkeypatch.setattr(build_count, "builds_of", failing)
    value = ph.BOARD.current()
    assert value["state"] == "up"
    assert {"name": f"{PROJECT}/gamma", "reason": "RuntimeError: gamma's history broke",
            "fix": None} in value["unreadable"]
    names = {one["name"] for one in value["rounds"]}
    assert f"{PROJECT}/gamma" not in names
    assert names == {f"{PROJECT}/{slug}" for slug in (
        "alpha", "beta", "delta", "epsilon", "zeta", "eta", "theta")}
    work = {one["key"]: one["text"] for one in value["work"]}
    assert (work["claude/S6"], work["@gus"]) == ("alpha B4 · building", "delta")


# -- the queue ---------------------------------------------------------------------------

WAITING = build_count.WAITING


def queue_path() -> Path:
    return queue_file.queue_file(PROJECT)


def joined(slug: str, stage: str) -> dict:
    return {"event": queue_file.JOIN, "at": ago(0), "round": f"{PROJECT}/{slug}",
            "stage": stage, "tip": "a" * 40, "main": "b" * 40, "urgent": False,
            "by": "lead"}


def ci_read(n: int) -> dict:
    return {"event": queue_file.RUN, "at": ago(0), "head": "c" * 40,
            "kind": queue_file.READ_KIND, "reading": "running", "runs": [str(n)],
            "workflows": [{"name": "ci", "run": str(n), "jobs": [
                {"name": "test", "status": "in_progress", "conclusion": None}]}]}


def line(event: dict) -> bytes:
    return (json.dumps(event) + "\n").encode("utf-8")


def write_queue(*events: dict) -> None:
    """Write the queue file anew, in place, holding `events`."""
    path = queue_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join(line(one) for one in events))


def append_raw(data: bytes) -> None:
    """Append `data` to the queue file as another process's write does."""
    with queue_path().open("ab") as fh:
        fh.write(data)


@pytest.fixture
def queued(wren, write_config):
    write_config(f"""
        [projects.{PROJECT}]
        land = "queue"
        check = {{ command = "true", scoped = "true" }}
        """)
    write_queue(joined("alpha", "B4"), *(ci_read(n) for n in range(10)))
    return wren


class Parsed:
    """`json` as the queue file's reader sees it, counting the lines it parses."""

    def __init__(self):
        self.lines = 0

    def loads(self, text, **kwargs):
        self.lines += 1
        return json.loads(text, **kwargs)

    def __getattr__(self, name):
        return getattr(json, name)


def texts() -> dict[str, str]:
    return {one["key"]: one["text"] for one in ph.BOARD.current()["work"]}


def test_a_gather_after_one_appended_line_parses_that_line_alone(queued, monkeypatch):
    assert texts()["claude/S6"] == f"alpha B4 · {WAITING}"
    parsed = Parsed()
    monkeypatch.setattr(queue_file, "json", parsed)
    append_raw(line(joined("beta", "B1")))
    ph.BOARD.current()
    assert parsed.lines == 1


def test_the_member_appended_shows_at_the_next_gather(queued):
    first = texts()
    assert first["claude/S1"] == "beta B1 · building"
    append_raw(line(joined("beta", "B1")))
    work = texts()
    assert (work["claude/S1"], work["claude/S6"]) == (f"beta B1 · {WAITING}",
                                                       f"alpha B4 · {WAITING}")


def test_a_queue_file_replaced_between_gathers_reads_as_its_new_file(queued):
    assert texts()["claude/S6"] == f"alpha B4 · {WAITING}"
    path = queue_path()
    other = path.with_name("queue.new")
    other.write_bytes(line(joined("beta", "B1")))
    os.replace(other, path)
    work = texts()
    assert (work["claude/S1"], work["claude/S6"]) == (f"beta B1 · {WAITING}",
                                                       "alpha B4 · building")


def test_a_queue_file_cut_short_between_gathers_reads_as_what_is_left(queued):
    append_raw(line(joined("beta", "B1")))
    assert texts()["claude/S1"] == f"beta B1 · {WAITING}"
    write_queue(joined("beta", "B1"))
    work = texts()
    assert (work["claude/S1"], work["claude/S6"]) == (f"beta B1 · {WAITING}",
                                                       "alpha B4 · building")


def test_a_queue_file_taken_away_gives_no_member_until_it_is_there_again(queued):
    assert texts()["claude/S6"] == f"alpha B4 · {WAITING}"
    queue_path().unlink()
    work = texts()
    assert (work["claude/S1"], work["claude/S6"]) == ("beta B1 · building",
                                                       "alpha B4 · building")
    write_queue(joined("beta", "B1"))
    assert texts()["claude/S1"] == f"beta B1 · {WAITING}"


def test_a_last_line_with_no_line_end_counts_once_its_line_end_is_written(queued):
    assert texts()["claude/S6"] == f"alpha B4 · {WAITING}"
    whole = line(joined("beta", "B1"))
    append_raw(whole[:-1])
    work = texts()
    assert (work["claude/S1"], work["claude/S6"]) == ("beta B1 · building",
                                                       f"alpha B4 · {WAITING}")
    append_raw(whole[-1:])
    assert texts()["claude/S1"] == f"beta B1 · {WAITING}"


def test_a_queue_that_can_t_be_read_gives_no_member_and_is_logged_once(
        queued, caplog, monkeypatch):
    assert texts()["claude/S6"] == f"alpha B4 · {WAITING}"

    def failing(_queue):
        raise OSError("the queue can't be read")

    monkeypatch.setattr(queue_file.Queue, "queued", failing)
    append_raw(line(ci_read(10)))
    with caplog.at_level(logging.ERROR, logger="moxi.rounds.page"):
        assert texts()["claude/S6"] == "alpha B4 · building"
        append_raw(line(ci_read(11)))
        assert texts()["claude/S6"] == "alpha B4 · building"
    said = [one for one in caplog.records
            if one.getMessage().startswith("reading a queue for the session facts failed")]
    assert len(said) == 1
    assert ph.BOARD.current()["state"] == "up"


def test_closing_the_board_lets_its_kept_queue_file_go(queued, write_config):
    key = (str(queue_path()), "short")
    texts()
    assert key in queue_file._kept_open
    other = ph.Board()
    other.current()
    # Two boards hold the one file: it stays kept while either does.
    ph.BOARD.close()
    assert key in queue_file._kept_open
    assert other.current()["work"]
    other.close()
    assert key not in queue_file._kept_open
    # A gather keeps it again, and lets it go once the repo is no queue repo.
    append_raw(line(ci_read(10)))
    texts()
    assert key in queue_file._kept_open
    write_config("")
    assert texts()["claude/S6"] == "alpha B4 · building"
    assert key not in queue_file._kept_open
