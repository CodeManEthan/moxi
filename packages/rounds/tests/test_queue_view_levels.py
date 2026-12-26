"""What `moxi rounds queue` says of each build's level, kind and rank: the member lines,
the builds out of the queue, `--json`, and the one read of each round's log that the
view takes the round's facts from."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_build_count import (  # noqa: F401 -- fixtures
    OTHER, REPO, ROUND, Events, opened, queue_config, queue_json, queue_out, started,
    world, write_round)

from moxi_rounds import (build_count, builds, critical_hold, lander, levels, log, queue_file,
                         queue_log, queue_view, state, write)
from moxi_rounds.cli import main

TIP = "abc123abc123" + "0" * 28
#: Each shipped level's `as_set`, as a level line records it.
AS_SET = {
    "critical": {"runs": "alone", "lands_while_paused": True, "side": "before"},
    "priority": {"runs": "batched", "lands_while_paused": False, "side": "before"},
    "normal": {"runs": "batched", "lands_while_paused": False, "side": "plain"},
    "low": {"runs": "batched", "lands_while_paused": False, "side": "after"},
    "parked": {"runs": "never", "lands_while_paused": False, "side": "after"},
    "hotfix": {"runs": "batched", "lands_while_paused": False, "side": "before"},
    "now": {"runs": "alone", "lands_while_paused": True, "side": "before"},
    "usual": {"runs": "batched", "lands_while_paused": False, "side": "plain"},
    "shelved": {"runs": "never", "lands_while_paused": False, "side": "after"},
}
#: Levels of other names: `now` runs alone, `usual` is plain, `shelved` never runs.
RENAMED = """
[levels.now]
order = 1
runs = "alone"
lands_while_paused = true
[levels.soon]
order = 2
runs = "batched"
[levels.usual]
order = 3
runs = "batched"
plain = true
[levels.shelved]
order = 4
runs = "never"
[kinds.any]
level = "usual"
"""


def joined(name: str, stage: str = "B2", level: str | None = None, *, rank: int = 0,
           urgent: bool = False, **as_set) -> dict:
    event = {"event": queue_file.JOIN, write.ROUND: name, "stage": stage, "tip": TIP,
             "urgent": urgent, "by": "coder"}
    if level is not None:
        event.update(level=level, as_set={**AS_SET[level], **as_set}, rank=rank)
    return event


def moved(name: str, level: str, stage: str = "B2", *, rank: int = 0) -> dict:
    return {"event": queue_file.LEVEL, write.ROUND: name, "stage": stage, "level": level,
            "as_set": AS_SET[level], "rank": rank}


def batch(batch_id: str, *names: str, stage: str = "B2", **fields) -> dict:
    return {"event": queue_file.BATCH, "state": queue_file.BUILT, "id": batch_id, "n": 7,
            "main": "m" * 40, "branch": f"queue-{batch_id}", "candidate": "c" * 40,
            "members": [{write.ROUND: one, "stage": stage, "tip": TIP} for one in names],
            **fields}


def ended(name: str, how: str = queue_file.EJECTED, stage: str = "B2",
          reason: str = "CI red") -> dict:
    return {"event": how, write.ROUND: name, "stage": stage, "tip": TIP, "reason": reason}


def facts(level: str | None = None, kind: str | None = None, rank: int = 0, *,
          urgent_by: str | None = None, is_open: bool = True) -> dict:
    """What `build_count.level_of` gives of a round's build."""
    record = None if level is None else {"level": level, "kind": kind, "rank": rank,
                                         "as_set": AS_SET[level]}
    return {"open": is_open, **levels.reading(record, urgent_by)}


def fold(*events: dict) -> queue_file.Queue:
    return queue_file.fold(REPO, list(events))


def members_of(found: queue_file.Queue, level_of=None) -> list[str]:
    return [line for line in queue_view.lines(found, lander_runs=True, now_s=0,
                                              level_of=level_of)
            if line[:2] == "  " and line[2:3].isdigit()]


def line_of(said: list[str], name: str) -> str:
    (found,) = [one for one in said if f" {name} " in one]
    return found


def rounds_of(**given: dict):
    """A `level_of` answering from `given`, keyed by round name, for stage B2."""
    return lambda name, stage: given.get(name)


# -- the member lines --------------------------------------------------------------------

def test_a_plain_member_and_one_of_kind_work_at_the_plain_level_read_as_before(fenced):
    found = fold(joined("alpha/x"), joined("alpha/w", level="normal"))
    level_of = rounds_of(**{"alpha/x": facts(), "alpha/w": facts("normal", "work")})
    plain = ["  1. alpha/x B2 at abc123abc123", "  2. alpha/w B2 at abc123abc123"]
    assert members_of(found, level_of) == plain
    assert members_of(found) == plain
    whole = queue_view.lines(found, lander_runs=True, now_s=0)
    assert queue_view.lines(found, lander_runs=True, now_s=0, level_of=level_of) == whole
    assert not any("levels" in line or "plain level" in line for line in whole)


def test_each_level_reads_with_its_kind_and_rank_and_the_never_level_says_it_waits(fenced):
    found = fold(joined("alpha/prio", level="priority"),
                 joined("alpha/crit", level="critical", rank=2),
                 batch("abc-7", "alpha/crit", alone=True),
                 joined("alpha/parked", level="parked"),
                 joined("alpha/old", urgent=True))
    level_of = rounds_of(**{"alpha/prio": facts("priority", "ruled"),
                            "alpha/crit": facts("critical", "red-main", 2),
                            "alpha/parked": facts("parked", "backlog"),
                            "alpha/old": facts(urgent_by="coder")})
    assert members_of(found, level_of) == [
        "  1. alpha/crit B2 at abc123abc123, critical (kind red-main, rank 2), in batch abc-7",
        "  2. alpha/old B2 at abc123abc123, urgent (by coder)",
        "  3. alpha/prio B2 at abc123abc123, priority (kind ruled)",
        "  4. alpha/parked B2 at abc123abc123, parked (kind backlog): not taken until released"]


def test_a_member_in_a_batch_built_at_another_level_says_the_level_the_batch_keeps(fenced):
    found = fold(joined("alpha/raised"), joined("alpha/lowered", level="critical"),
                 joined("alpha/parked"), joined("alpha/old", urgent=True),
                 batch("abc-7", "alpha/raised", "alpha/lowered", "alpha/parked",
                       "alpha/old"),
                 moved("alpha/raised", "critical"), moved("alpha/lowered", "normal"),
                 moved("alpha/parked", "parked"))
    level_of = rounds_of(**{"alpha/raised": facts("critical", "red-main"),
                            "alpha/lowered": facts("normal"),
                            "alpha/parked": facts("parked", "backlog"),
                            "alpha/old": facts(urgent_by="coder")})
    said = members_of(found, level_of)
    assert line_of(said, "alpha/raised").endswith(
        "alpha/raised B2 at abc123abc123, critical (kind red-main), in batch abc-7 at "
        "normal until it ends")
    assert line_of(said, "alpha/lowered").endswith(
        "alpha/lowered B2 at abc123abc123, in batch abc-7 at critical until it ends")
    assert line_of(said, "alpha/parked").endswith(
        "alpha/parked B2 at abc123abc123, parked (kind backlog), in batch abc-7 at normal "
        "until it ends")
    assert line_of(said, "alpha/old").endswith(
        "alpha/old B2 at abc123abc123, urgent (by coder), in batch abc-7")


def test_the_kind_is_the_rounds_only_where_its_level_line_names_the_members_level(fenced):
    found = fold(joined("alpha/x", level="priority", rank=3))
    named = rounds_of(**{"alpha/x": facts("priority", "ruled", 3)})
    other = rounds_of(**{"alpha/x": facts("low", "ruled", 3)})
    assert members_of(found, named) == [
        "  1. alpha/x B2 at abc123abc123, priority (kind ruled, rank 3)"]
    # The queue acts on the member's level: another level of the round's is not said.
    assert members_of(found, other) == ["  1. alpha/x B2 at abc123abc123, priority (rank 3)"]


def test_a_round_that_cant_be_read_costs_the_kind_and_nothing_else(fenced):
    found = fold(joined("alpha/x", level="critical", rank=2), joined("alpha/y"))
    assert members_of(found, rounds_of()) == [
        "  1. alpha/x B2 at abc123abc123, critical (rank 2)",
        "  2. alpha/y B2 at abc123abc123"]


def test_a_level_the_config_no_longer_has_reads_by_its_recorded_name(fenced):
    found = fold(joined("alpha/x", level="hotfix"), joined("alpha/y"))
    assert members_of(found, rounds_of(**{"alpha/x": facts("hotfix", "red-main")}))[0] == (
        "  1. alpha/x B2 at abc123abc123, hotfix (kind red-main)")


def test_levels_of_other_names_read_by_their_own_names(fenced, write_config):
    write_config(RENAMED)
    found = fold(joined("alpha/plain", level="usual"), joined("alpha/now", level="now"),
                 joined("alpha/raised"), batch("abc-7", "alpha/raised"),
                 moved("alpha/raised", "now"), joined("alpha/shelved", level="shelved"),
                 joined("alpha/ranked", level="usual", rank=2))
    level_of = rounds_of(**{"alpha/now": facts("now", "red-main"),
                            "alpha/raised": facts("now"),
                            "alpha/shelved": facts("shelved", "backlog")})
    said = members_of(found, level_of)
    assert line_of(said, "alpha/plain").endswith("alpha/plain B2 at abc123abc123")
    assert line_of(said, "alpha/now").endswith(", now (kind red-main)")
    assert line_of(said, "alpha/raised").endswith(
        ", now, in batch abc-7 at usual until it ends")
    assert line_of(said, "alpha/shelved").endswith(
        ", shelved (kind backlog): not taken until released")
    assert line_of(said, "alpha/ranked").endswith(", usual (rank 2)")


# -- out of the queue --------------------------------------------------------------------

def test_a_build_out_of_the_queue_ahead_of_the_plain_level_is_listed_after_the_urgent_ones(
        fenced):
    found = fold(joined("alpha/x", level="critical"), ended("alpha/x"),
                 joined("alpha/old", urgent=True), ended("alpha/old", queue_file.LEFT, reason="moved"),
                 joined("alpha/low", level="low"), ended("alpha/low"),
                 joined("alpha/closed", level="priority"), ended("alpha/closed"),
                 joined("alpha/unread", level="priority"), ended("alpha/unread"),
                 joined("alpha/marked"), ended("alpha/marked"))
    level_of = rounds_of(**{
        "alpha/x": facts("critical", "red-main"), "alpha/old": facts(urgent_by="coder"),
        "alpha/low": facts("low"), "alpha/closed": facts(is_open=False),
        # A mark out of the queue writes nothing to the queue file: the round says it.
        "alpha/marked": facts("priority", "ruled", 1)})
    said = queue_view.lines(found, lander_runs=True, now_s=0, level_of=level_of)
    start = said.index("urgent, out of the queue:")
    assert said[start:start + 5] == [
        "urgent, out of the queue:",
        f"  alpha/old B2 at abc123abc123, left: moved; {queue_log.STAYS_URGENT}",
        "ahead of the plain level, out of the queue:",
        "  alpha/x B2 at abc123abc123, ejected: CI red; it keeps critical (kind red-main) "
        "when it is finished again",
        "  alpha/marked B2 at abc123abc123, ejected: CI red; it keeps priority "
        "(kind ruled, rank 1) when it is finished again"]
    assert not any("alpha/low" in line or "alpha/closed" in line or "alpha/unread" in line
                   for line in said)


def test_with_no_callback_the_urgent_list_is_as_before_and_none_is_ahead(fenced):
    found = fold(joined("alpha/x", level="critical"), ended("alpha/x"),
                 joined("alpha/old", urgent=True), ended("alpha/old"))
    said = queue_view.lines(found, lander_runs=True, now_s=0)
    assert [line for line in said if "out of the queue" in line] == [
        "urgent, out of the queue:"]
    assert f"  alpha/old B2 at abc123abc123, ejected: CI red; {queue_log.STAYS_URGENT}" in said


def test_an_old_urgent_build_whose_round_cant_be_read_or_has_a_level_now_is_not_urgent(
        fenced):
    found = fold(joined("alpha/old", urgent=True), ended("alpha/old"),
                 joined("alpha/leveled", urgent=True), ended("alpha/leveled"))
    said = queue_view.lines(found, lander_runs=True, now_s=0, level_of=rounds_of(
        **{"alpha/leveled": facts("low")}))
    assert not any("out of the queue" in line for line in said)


# -- the facts build_count keeps ---------------------------------------------------------

def level_line(level: str, *, stage: str = "B1", kind: str | None = None, rank: int = 0,
               **more) -> dict:
    return {"stage": stage, "level": level, "as_set": AS_SET[level], "rank": rank,
            **({} if kind is None else {"kind": kind}), "by": "lead", **more}


SCENARIOS = {
    "raised": lambda e: e.commission("B1", 9).add("build.level", 8, **level_line("critical")),
    "lowered": lambda e: e.commission("B1", 9).add("build.level", 8, **level_line("critical"))
    .add("build.level", 7, **level_line("normal")),
    "dropped and again": lambda e: e.commission("B1", 9)
    .add("build.level", 8, **level_line("priority"))
    .add("build.dropped", 7, stage="B1").commission("B1", 6),
    "again with a kind": lambda e: e.commission("B1", 9)
    .add("build.level", 8, **level_line("priority")).commission("B1", 7)
    .add("build.level", 7, **level_line("low", kind="docs")),
    "landed": lambda e: e.commission("B1", 9).add("build.level", 8, **level_line("low"))
    .add("queue.landed", 7, stage="B1", tip="t" * 40),
    "finished": lambda e: e.commission("B1", 9).add("queue.urgent", 8, stage="B1",
                                                    by="coder")
    .add("finish.done", 7, stage="B1", tip="t" * 40),
    "urgent before a level": lambda e: e.commission("B1", 9)
    .add("queue.urgent", 8, stage="B1", by="coder")
    .add("build.level", 7, **level_line("priority")),
    "urgent after a level": lambda e: e.commission("B1", 9)
    .add("build.level", 8, **level_line("priority"))
    .add("queue.urgent", 7, stage="B1", by="coder"),
    "urgent alone": lambda e: e.commission("B1", 9)
    .add("queue.urgent", 8, stage="B1", by="coder")
    .add("queue.urgent", 7, stage="B1", by="other"),
    "no level": lambda e: e.commission("B1", 9),
}


@pytest.mark.parametrize("scenario", list(SCENARIOS))
def test_the_facts_build_count_keeps_are_those_the_folded_round_gives(scenario):
    events = SCENARIOS[scenario](opened())
    (made, _spans) = build_count.builds_of(ROUND, events)
    folded = state.fold(events)
    logs = build_count.Logs(tuple(made), (), ())
    found = build_count.level_of(logs)(ROUND, "B1")
    record = levels.recorded(folded, "B1")
    urgent_by = queue_log.urgent_by(folded, "B1")
    open_build = levels.open_build(folded, "B1")
    assert found["open"] == (open_build is not None)
    assert found["record"] == (None if record is None else dict(record))
    current = [one for one in made if one.ended is None]
    assert [one.urgent_by for one in current] == ([] if open_build is None else [urgent_by])
    assert found == {"open": open_build is not None,
                     **levels.reading(record if open_build else None,
                                      urgent_by if open_build else None)}
    assert builds.current(folded, "B1") is not None


def test_a_round_no_log_names_and_no_logs_at_all_give_none():
    assert build_count.level_of(None)(ROUND, "B1") is None
    (made, _spans) = build_count.builds_of(ROUND, opened().commission("B1", 9))
    found = build_count.level_of(build_count.Logs(tuple(made), (), ()))
    assert found("proj-a/other", "B1") is None
    assert found(ROUND, "B2") == {"open": False, **levels.reading(None, None)}


# -- the command: one read of each log, and --json ---------------------------------------

def leveled_round() -> Events:
    return (opened().commission("B1", 9).add("build.level", 9, **level_line(
        "critical", kind="red-main", rank=2))
        .commission("B2", 9, repo=OTHER).add("build.level", 9, **level_line(
            "priority", stage="B2", kind="ruled"))
        .commission("B3", 9).add("queue.urgent", 8, stage="B3", by="coder")
        .commission("B4", 9).add("build.level", 8, **level_line("priority", stage="B4",
                                                                 kind="ruled"))
        .add("stage.parked", 8, stage="B4", state="parked", record="comms:1")
        .commission("B5", 9).add("build.level", 8, **level_line("parked", stage="B5",
                                                                 kind="backlog")))


@pytest.fixture
def two_repos(world, write_config, monkeypatch):
    """`proj-a` and `proj-b` both landing through a queue, the round holding members in
    both, every log read counted by path (`reads`), and no lander started or held."""
    write_config(queue_config(REPO, OTHER))
    write_round(world, ROUND, leveled_round())
    write_round(world, "proj-b/b-round", opened().commission("B1", 2, repo=OTHER))
    for event in (joined(ROUND, "B1", "critical", rank=2), joined(ROUND, "B3", urgent=True),
                  joined(ROUND, "B4", "priority"), joined(ROUND, "B5", "parked"),
                  batch("abc-7", ROUND, stage="B1", alone=True)):
        queue_file.append(REPO, event)
    for event in (joined(ROUND, "B2", "priority"), joined("proj-b/b-round", "B1")):
        queue_file.append(OTHER, event)
    reads: dict[Path, int] = {}
    reading = log.read_round

    def read_round(path):
        reads[Path(path)] = reads.get(Path(path), 0) + 1
        return reading(path)

    monkeypatch.setattr(log, "read_round", read_round)
    monkeypatch.setattr(lander, "ensure", lambda repo, **_kw: None)
    monkeypatch.setattr(lander, "held", lambda repo, **_kw: False)
    return reads


def test_the_queue_reads_each_log_once_and_says_each_members_level_from_it(
        two_repos, capsys, started):
    assert main(["queue"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert two_repos and set(two_repos.values()) == {1}
    assert "  1. proj-a/a-round B1 at abc123abc123, critical (kind red-main, rank 2), in " \
           "batch abc-7" in out
    assert "  2. proj-a/a-round B3 at abc123abc123, urgent (by coder)" in out
    # Parked by its own mark at a level that runs: the lander still takes it.
    assert "  3. proj-a/a-round B4 at abc123abc123, priority (kind ruled)" in out
    assert ("  4. proj-a/a-round B5 at abc123abc123, parked (kind backlog): not taken "
            "until released") in out
    assert "  1. proj-a/a-round B2 at abc123abc123, priority (kind ruled)" in out
    assert "  2. proj-b/b-round B1 at abc123abc123" in out
    assert started == []


def test_json_gives_the_hold_the_members_and_the_builds_out_with_every_figure_kept(
        two_repos, world, capsys, started):
    queue_file.append(REPO, joined(ROUND, "B6", "critical"))
    queue_file.append(REPO, ended(ROUND, stage="B6"))
    events = leveled_round().commission("B6", 9).add("build.level", 8, **level_line(
        "critical", stage="B6", kind="red-main"))
    write_round(world, ROUND, events)
    code, found = queue_json(capsys)
    assert code == 0 and started == []
    assert two_repos and set(two_repos.values()) == {1}
    first, second = found["repos"]
    figures = build_count.as_json([build_count.count(
        build_count.read(), repo, members=[one.key for one in queue_file.read(repo).queued()],
        since=build_count.since_of(None, build_count.utc_now()), now=build_count.utc_now())
        for repo in (REPO, OTHER)], build_count.utc_now())
    for shown, kept in zip((first, second), figures["repos"], strict=True):
        assert {key: shown[key] for key in kept} == kept
        assert set(shown) == set(kept) | {"hold", "members", "out"}
    assert first["hold"] == {"round": ROUND, "stage": "B1", "batch": "abc-7",
                             "finishing": []}
    assert second["hold"] is None
    assert first["members"][0] == {
        "position": 1, "round": ROUND, "stage": "B1", "tip": TIP,
        "state": queue_file.IN_BATCH, "batch": "abc-7", "level": "critical",
        "kind": "red-main", "rank": 2, "runs": "alone", "old_urgent": False,
        "batch_level": "critical"}
    assert [(one["stage"], one["level"], one["kind"], one["old_urgent"], one["runs"])
            for one in first["members"]] == [
        ("B1", "critical", "red-main", False, "alone"), ("B3", None, None, True, "batched"),
        ("B4", "priority", "ruled", False, "batched"),
        ("B5", "parked", "backlog", False, "never")]
    assert first["out"] == [{"round": ROUND, "stage": "B6", "tip": TIP, "state": "ejected",
                             "reason": "CI red", "level": "critical", "kind": "red-main",
                             "rank": 0, "old_urgent": False}]
    assert [(one["round"], one["level"]) for one in second["members"]] == [
        (ROUND, "priority"), ("proj-b/b-round", None)]
    assert second["out"] == []


def test_json_says_the_hold_of_a_batch_let_finish_first(world, capsys):
    for event in (joined(ROUND, "B2"), batch("b-7", ROUND, stage="B2"),
                  joined(ROUND, "B1", "critical")):
        queue_file.append(REPO, event)
    hold_at = len(queue_file.read(REPO).events) + 1
    queue_file.append(REPO, {"event": queue_file.CRITICAL_HOLD, "state": critical_hold.ON,
                             write.ROUND: ROUND, "stage": "B1", "at_s": 0.0})
    queue_file.append(REPO, {"event": queue_file.RUN, "batch": "b-7",
                             "kind": critical_hold.DECIDED, "decision": critical_hold.FINISH,
                             "left_s": 480.0, "until": 1600.0, "at_s": 1000.0,
                             "hold": hold_at})
    found = queue_view.data(queue_file.read(REPO), 1120.0)
    assert found["hold"] == {"round": ROUND, "stage": "B1", "batch": None,
                             "finishing": [{"batch": "b-7", "left_s": 360.0,
                                            "until": 1600.0}]}


def test_json_is_still_refused_with_a_change_and_starts_no_lander(world, capsys, started):
    queue_file.append(REPO, joined(ROUND, "B1"))
    assert main(["queue", "--repo", REPO, "--resume", "--json"]) == 2
    code, found = queue_json(capsys, "--repo", REPO)
    assert code == 0 and started == []
    assert json.loads(json.dumps(found))["repos"][0]["members"][0]["level"] is None
