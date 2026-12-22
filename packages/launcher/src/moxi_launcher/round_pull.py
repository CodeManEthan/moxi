"""The tick's pull of round work: a job for each step rounds gives to the queue.

With rounds installed and offering its read API at interface 2, each tick reads
`queue_work()`, the steps marked `--queued` that `moxi rounds next` reports ready, and:

- adds a job for each row it has not queued, through `queue add`'s checks: the row's
  brief, its round step (so its folder, work, notify name and tier come from rounds'
  `step_launch`, `moxi_launcher.round_step`) and its harness list as given. A row is
  matched to its job by its step key `(round, stage, step, brief_sha256)`, kept on the job
  (`queue.PULLED`) and on its `added` event, against every job the pull made except those it
  removed itself: a new brief queues a new job, the same one is never queued twice, and a
  job the pull removed is queued again when its row comes back;
- removes each job it made that has not launched once its row has left the list (the
  step done, its worker changed, or no longer ready), with a `removed` event; a launched
  one runs to its end.

A row that add refuses queues nothing and changes nothing in rounds: the step stays
queued there. The refusal is written as a `pull-refused` event of no job, keyed by the
row's step key, with its code and words, and told once to the round's lead. At each
refused try the newest event with that step key decides: a `pull-refused` one with the
same code writes and tells nothing; anything else (none, another code, an earlier job's
`added` event) writes and tells a new one. A brief whose text no longer has the digest it
was marked with is refused `brief-changed`.

Without rounds, or when its list can't be read, the pull does nothing that tick: it
neither adds nor removes.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from . import catalog, queue, queue_store, round_step

#: The `removed` reason of a job the pull took out; the pull queues its step again.
PULL_REMOVED = "pull-removed"
BRIEF_CHANGED = "brief-changed"
#: Who the pull's jobs are added by.
BY = "rounds"

StepKey = tuple[str | None, ...]


def step_key(row: Mapping[str, Any]) -> StepKey:
    """The key a `queue_work()` row is matched to its job by."""
    return (row.get("round"), row.get("stage"), row.get("step"), row.get("brief_sha256"))


def pull(conn, api: Any, *, env: Mapping[str, str] | None = None,
         levels: Any = None) -> list[str]:
    """One tick's pull from rounds' read API `api` (None: rounds not there). Returns the
    tick's lines. `levels` is the tick's read of the levels (`levels_read.Reader`), which
    each add counts the jobs ahead of it by."""
    if api is None or not hasattr(api, "queue_work"):
        return []
    try:
        rows = list(api.queue_work())
    except Exception as exc:  # noqa: BLE001 -- unread: nothing added, nothing removed
        return [f"rounds' queue work can't be read, so nothing was pulled: {exc}"]
    lines: list[str] = []
    made = _made(conn)
    listed: set[StepKey] = set()
    for row in rows:
        key = step_key(row)
        listed.add(key)
        if key in made:
            continue
        line = _add(conn, api, row, key, env=env, levels=levels)
        if line:
            lines.append(line)
    for job in queue_store.jobs(conn, ("waiting", "held")):
        key = _pulled_key(job)
        if key is None or key in listed or job.runs:
            continue
        if queue_store.update(
                conn, job.seq, expect=("waiting", "held"), state="removed",
                reason=PULL_REMOVED,
                events=[queue_store.NewEvent("removed", {
                    "by": BY, "why": "its step is no longer queued and ready in rounds"})]):
            lines.append(f"removed {job.job_id}: {_step_words(key)} is no longer queued "
                         "and ready in rounds")
    return lines


def _made(conn) -> set[StepKey]:
    """The step keys of every job the pull made and did not take out itself."""
    found: set[StepKey] = set()
    for job in queue_store.jobs(conn):
        key = _pulled_key(job)
        if key is None or (job.state == "removed" and job.reason == PULL_REMOVED):
            continue
        found.add(key)
    return found


def _pulled_key(job: queue_store.Job) -> StepKey | None:
    kept = job.settings.get(queue.PULLED)
    return tuple(kept) if isinstance(kept, list) else None


def _add(conn, api: Any, row: Mapping[str, Any], key: StepKey, *,
         env: Mapping[str, str] | None, levels: Any = None) -> str | None:
    """Add `row`'s job, or write and tell its refusal; the tick's line for it."""
    brief = str(row.get("brief") or "")
    found: round_step.Step | None = None
    try:
        _digest_ok(brief, row.get("brief_sha256"))
        found = round_step.facts(row.get("round"), row.get("step"), row.get("stage"),
                                 api=api)
        stem = "-".join(str(part) for part in (
            str(row.get("round") or "").rpartition("/")[2], row.get("stage"),
            row.get("step")) if part)
        said = queue.add(queue.Asked(
            brief_file=brief, harness=row.get("harness"), round=row.get("round"),
            stage=row.get("stage"), step=row.get("step"), by=BY,
            job_id=queue.pulled_id(conn, stem)),
            env=env, rounds=api, found_step=found, step_key=key, levels=levels)
    except catalog.Refused as exc:
        return _refused(conn, api, row, key, found, getattr(exc, "code", "refused"),
                        str(exc.problem))
    except Exception as exc:  # noqa: BLE001 -- any other failure is the step's refusal
        return _refused(conn, api, row, key, found, "add-failed",
                        str(exc) or type(exc).__name__)
    return f"pulled {_step_words(key)}: " + said.lines[0]


def _digest_ok(brief: str, digest: object) -> None:
    """Refuse a brief whose text is not the one rounds recorded at its mark."""
    if not digest:
        return
    try:
        data = Path(brief).read_bytes()
    except OSError:
        return  # add refuses a brief it can't read, in its own words
    if hashlib.sha256(data).hexdigest() != str(digest):
        raise queue.QueueRefused(BRIEF_CHANGED, f"the brief {brief} changed after the step "
                                 "was marked for the queue", "mark the step again with "
                                 "moxi rounds mark ... --queued --brief FILE")


def _refused(conn, api: Any, row: Mapping[str, Any], key: StepKey,
             found: round_step.Step | None, code: str, words: str) -> str:
    """Write and tell a refused pull once per step key and code."""
    lead = found.lead if found is not None else _lead(api, row.get("round"))
    text = (f"queue: {_step_words(key)} not queued ({code}): {words.rstrip('.')}. "
            "It stays queued in rounds.")
    detail = {"code": code, "words": words, "round": row.get("round"),
              "stage": row.get("stage"), "step": row.get("step"),
              "brief": row.get("brief")}
    if queue_store.pull_refused(conn, key, detail, [lead] if lead else [], text):
        return f"not pulled {_step_words(key)} ({code}): {words}"
    return f"not pulled {_step_words(key)} ({code}), as told before"


def _lead(api: Any, name: object) -> str | None:
    """The round's lead from rounds' `round_data`, or None when it can't be read."""
    try:
        lead = api.round_data(str(name)).get("lead")
    except Exception:  # noqa: BLE001 -- the notice then goes to the queue's owner
        return None
    return str(lead) if lead else None


def _step_words(key: Sequence[str | None]) -> str:
    name, stage, step = key[0], key[1], key[2]
    return f"{name} {step}" + (f" {stage}" if stage else "")


__all__ = ["BRIEF_CHANGED", "BY", "PULL_REMOVED", "pull", "step_key"]
