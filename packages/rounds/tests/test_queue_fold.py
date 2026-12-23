"""The queue fold against a scan-based fold of the same events, event by event."""

from __future__ import annotations

import copy
import random

from moxi_rounds import queue_file, write

AT = "2026-11-08T19:12:30Z"


def _scan_batch(queue, batch_id):
    return next((one for one in queue.batches if one.id == batch_id), None)


def _reference_apply(queue, event, line):
    """One event folded by scanning, as the fold read before it kept a table."""
    kind = event.get("event")
    key = (event.get("round"), event.get("stage"))
    member = queue.members.get(key)
    if kind == queue_file.JOIN:
        queue.members[key] = queue_file.Member(
            name=str(event.get("round")), stage=str(event.get("stage")),
            tip=str(event.get("tip")), main=event.get("main"),
            urgent=bool(event.get("urgent")), by=event.get("by"),
            joined_at=event.get("at"), line=line, **_reference_level(event))
    elif kind == queue_file.URGENT and member is not None and member.waiting \
            and event.get("tip") == member.tip:
        member.urgent, member.urgent_by = True, event.get("by")
    elif kind == queue_file.LEVEL and member is not None and member.waiting:
        found = _reference_level(event)
        member.level, member.as_set, member.rank = (found["level"], found["as_set"],
                                                    found["rank"])
    elif kind in (queue_file.LEFT, queue_file.LANDED, queue_file.EJECTED) \
            and member is not None and event.get("tip") in (None, member.tip) and (
                member.waiting or queue_file._landed_late(member, event)):
        member.state = kind
        member.reason = event.get("reason")
        member.landing = event.get("landing")
        member.blocker = event.get("blocker")
        member.batch = event.get("batch") or member.batch
        member.ended_at = event.get("at")
    elif kind == queue_file.BATCH and event.get("state") == queue_file.BUILT:
        batch = queue_file.Batch(
            id=str(event.get("id")), n=int(event.get("n") or 0),
            main=str(event.get("main")), branch=str(event.get("branch")),
            members=tuple((str(one["round"]), str(one["stage"]), str(one["tip"]))
                          for one in event.get("members") or ()),
            candidate=event.get("candidate"),
            source=(tuple(event["source"]) if event.get("source") else None),
            on=event.get("on"), target=event.get("target"), role=event.get("role"),
            group_id=event.get("group_id"), comparison=event.get("comparison"),
            beside=bool(event.get("beside")), alone=bool(event.get("alone")))
        queue.batches.append(batch)
        queue.waiting_on = None
        for name, stage, tip in batch.members:
            one = queue.members.get((name, stage))
            if one is not None and one.state == queue_file.QUEUED and one.tip == tip:
                one.state, one.batch, one.batch_level = (queue_file.IN_BATCH, batch.id,
                                                         one.level)
    elif kind == queue_file.BATCH and event.get("state") == queue_file.ENDED:
        batch = _scan_batch(queue, str(event.get("id")))
        if batch is not None:
            batch.ended, batch.why = True, event.get("why")
            groups = event.get("groups")
            if groups is None:
                batch.regroups = [tuple((str(name), str(stage), str(tip))
                                        for name, stage, tip in group)
                                  for group in event.get("regroups") or ()]
                batch.regroup_roles = [None] * len(batch.regroups)
                batch.regroup_ids = [None] * len(batch.regroups)
            else:
                batch.regroups = [
                    tuple((str(one.get(write.ROUND)), str(one.get("stage")),
                           str(one.get("tip"))) if isinstance(one, dict)
                          else (str(one[0]), str(one[1]), str(one[2]))
                          for one in group.get("members") or ())
                    for group in groups]
                batch.regroup_roles = [group.get("role") for group in groups]
                batch.regroup_ids = [group.get("id") for group in groups]
            if not event.get("keeps_members"):
                for one in queue.members.values():
                    if one.state == queue_file.IN_BATCH and one.batch == batch.id:
                        one.state = queue_file.QUEUED
            if ((queue.waiting_on or {}).get("batch") == batch.id
                    or (queue.waiting_on or {}).get("on") == batch.id):
                queue.waiting_on = None
    elif kind == queue_file.RUN and event.get("head") and not event.get("batch"):
        queue.head_runs.append(event)
    elif kind == queue_file.RUN:
        batch = _scan_batch(queue, str(event.get("batch")))
        if batch is not None:
            batch.run = event
            batch.runs.append(event)
        if event.get("kind") == queue_file.READ_KIND:
            queue.candidate_runs.update((str(one), str(event.get("batch")))
                                        for one in event.get("runs") or ())
    elif kind == queue_file.PAUSED:
        queue.paused = str(event.get("reason") or "paused")
    elif kind == queue_file.RESUMED:
        queue.paused = None
    elif kind == queue_file.WAITING:
        queue.waiting_on = event
    elif kind in (queue_file.RED, queue_file.GREEN):
        queue.mains.append(event)
    elif kind == queue_file.TOLD:
        queue.told.append(event)
    elif kind == queue_file.HOLD and member is not None and member.waiting:
        member.state = queue_file.HELD
        member.batch = event.get("batch") or member.batch
        member.reason = event.get("reason")
    elif kind == queue_file.RELEASED and member is not None \
            and member.state in (queue_file.HELD, queue_file.QUEUED):
        member.state = queue_file.QUEUED
        batch = _scan_batch(queue, str(event.get("batch")))
        if batch is not None:
            batch.regroups.append(((member.name, member.stage, member.tip),))
            batch.regroup_roles.append(event.get("role"))
            batch.regroup_ids.append(event.get("group_id"))


def _reference_level(event):
    if not event.get("level"):
        return {"level": None, "as_set": {}, "rank": 0}
    return {"level": event["level"], "as_set": dict(event.get("as_set") or {}),
            "rank": event.get("rank") or 0}


def _reference_fold(repo, events):
    queue = queue_file.Queue(repo=repo, events=list(events))
    for line, event in enumerate(events, start=1):
        _reference_apply(queue, event, line)
    return queue


def _same(found, expected) -> None:
    assert found.members == expected.members
    assert found.batches == expected.batches
    assert found.paused == expected.paused
    assert found.mains == expected.mains
    assert found.head_runs == expected.head_runs
    assert found.told == expected.told
    assert found.waiting_on == expected.waiting_on
    assert found.candidate_runs == expected.candidate_runs
    assert found.events == expected.events


def _random_events(seed: int, count: int) -> list[dict]:
    rng = random.Random(seed)
    names = [(f"round-{n}", f"B{n}") for n in range(4)]
    tips = {name: f"tip-{n}-0" for n, name in enumerate(names)}
    batch_ids: list[str] = []
    events: list[dict] = []
    joins = 0
    for index in range(count):
        pick = rng.randrange(12)
        name, stage = names[rng.randrange(len(names))]
        if pick == 0 or index < 4:
            joins += 1
            tips[(name, stage)] = f"tip-{name}-{joins}"
            event = {"event": queue_file.JOIN, "at": AT, write.ROUND: name,
                     "stage": stage, "tip": tips[(name, stage)], "main": "m0",
                     "urgent": rng.random() < 0.3, "by": "tester"}
            if rng.random() < 0.3:
                event.update(_random_level(rng))
            events.append(event)
        elif pick == 1 and rng.random() < 0.5:
            events.append({"event": queue_file.URGENT, "at": AT, "round": name,
                           "stage": stage, "tip": tips[(name, stage)], "by": "tester"})
        elif pick == 1:
            events.append({"event": queue_file.LEVEL, "at": AT, write.ROUND: name,
                           "stage": stage, **_random_level(rng)})
        elif pick == 2:
            batch_id = (batch_ids[rng.randrange(len(batch_ids))]
                        if batch_ids and rng.random() < 0.25 else f"B-{len(batch_ids)}")
            batch_ids.append(batch_id)
            members = [{"round": n, "stage": s, "tip": tips[(n, s)]}
                       for n, s in names if rng.random() < 0.6]
            events.append({"event": queue_file.BATCH, "at": AT, "state": "built",
                           "id": batch_id, "n": len(batch_ids), "main": "m0",
                           "branch": f"queue-{batch_id}", "members": members,
                           "candidate": f"cand-{batch_id}",
                           **({"alone": True} if rng.random() < 0.2 else {})})
        elif pick == 3 and batch_ids:
            batch_id = batch_ids[rng.randrange(len(batch_ids))]
            why = queue_file.HALVED if rng.random() < 0.4 else "red"
            event = {"event": queue_file.BATCH, "at": AT, "state": "ended",
                     "id": batch_id, "why": why}
            if rng.random() < 0.5:
                event["regroups"] = [[[n, s, tips[(n, s)]] for n, s in names[:2]]]
            else:
                event["groups"] = [{"members": [{"round": n, "stage": s,
                                                 "tip": tips[(n, s)]}
                                                for n, s in names[:1]],
                                    "role": None, "id": None}]
            if rng.random() < 0.2:
                event["keeps_members"] = True
            events.append(event)
        elif pick == 4 and batch_ids:
            batch_id = batch_ids[rng.randrange(len(batch_ids))]
            event = {"event": queue_file.RUN, "at": AT, "batch": batch_id,
                     "kind": "read" if rng.random() < 0.5 else "rerun"}
            if event["kind"] == "read":
                event["runs"] = [f"run-{index}"]
            events.append(event)
        elif pick == 5:
            events.append({"event": queue_file.RUN, "at": AT, "head": "m0",
                           "kind": "read"})
        elif pick == 6:
            kind = (queue_file.LEFT, queue_file.LANDED, queue_file.EJECTED)[
                rng.randrange(3)]
            events.append({"event": kind, "at": AT, "round": name, "stage": stage,
                           "tip": tips[(name, stage)],
                           "batch": batch_ids[-1] if batch_ids else None,
                           "reason": "why", "landing": "main"})
        elif pick == 7:
            events.append({"event": queue_file.HOLD, "at": AT, "round": name,
                           "stage": stage, "batch": batch_ids[-1] if batch_ids else None,
                           "reason": "held"})
        elif pick == 8:
            events.append({"event": queue_file.RELEASED, "at": AT, "round": name,
                           "stage": stage, "batch": batch_ids[-1] if batch_ids else None,
                           "role": None, "group_id": None})
        elif pick == 9:
            events.append({"event": queue_file.WAITING, "at": AT, "reason": "wait",
                           "batch": batch_ids[-1] if batch_ids else None})
        elif pick == 10:
            kind = (queue_file.PAUSED, queue_file.RESUMED, queue_file.RED,
                    queue_file.GREEN)[rng.randrange(4)]
            event = {"event": kind, "at": AT}
            if kind == queue_file.PAUSED:
                event["reason"] = "held"
            if kind in (queue_file.RED, queue_file.GREEN):
                event["head"] = "m0"
            events.append(event)
        else:
            events.append({"event": queue_file.TOLD, "at": AT, "key": f"k-{index}",
                           "delivery": "live"})
    return events


def _random_level(rng: random.Random) -> dict:
    level, runs = [("critical", "alone"), ("priority", "batched"), ("low", "batched"),
                   ("parked", "never")][rng.randrange(4)]
    return {"level": level, "as_set": {"runs": runs, "side": "before"},
            "rank": rng.randrange(-2, 3)}


def test_the_fold_matches_the_scan_fold_event_by_event():
    for seed in (1, 7, 42):
        events = _random_events(seed, 240)
        for end in range(1, len(events) + 1):
            part = copy.deepcopy(events[:end])
            _same(queue_file.fold("proj-a", part), _reference_fold("proj-a", part))


def test_a_batch_id_seen_twice_gives_its_first_batch_and_puts_back_its_members():
    events = [
        {"event": queue_file.JOIN, "at": AT, "round": "r", "stage": "B1",
         "tip": "t1", "main": "m0", "urgent": False, "by": "tester"},
        {"event": queue_file.JOIN, "at": AT, "round": "r", "stage": "B2",
         "tip": "t2", "main": "m0", "urgent": False, "by": "tester"},
        {"event": queue_file.BATCH, "at": AT, "state": "built", "id": "B-1", "n": 1,
         "main": "m0", "branch": "queue-B-1",
         "members": [{"round": "r", "stage": "B1", "tip": "t1"}], "candidate": "c1"},
        {"event": queue_file.BATCH, "at": AT, "state": "built", "id": "B-1", "n": 2,
         "main": "m0", "branch": "queue-B-1",
         "members": [{"round": "r", "stage": "B2", "tip": "t2"}], "candidate": "c2"},
        {"event": queue_file.BATCH, "at": AT, "state": "ended", "id": "B-1",
         "why": "red", "regroups": []},
    ]

    queue = queue_file.fold("proj-a", copy.deepcopy(events))

    assert queue.batch("B-1") is queue.batches[0]
    assert queue.batches[0].ended is True
    assert queue.member("r", "B1").state == queue_file.QUEUED
    assert queue.member("r", "B2").state == queue_file.QUEUED
    _same(queue, _reference_fold("proj-a", copy.deepcopy(events)))
