"""The tick's pull of round work: a job for each step rounds gives to the queue.

With rounds installed and offering its read API at interface 2, each tick reads
`queue_work()`, the steps marked `--queued` that `moxi rounds next` reports ready, and:

- removes, first, each job it made that its row no longer names: one that has not run,
  waiting or held, once its key has left the list (the step done, its worker changed, no
  longer ready, or a new brief or tip), and a waiting one that has run (a re-queued job)
  only when the list holds another row for its round, stage and step. A held job that has
  run, a job that runs, and a job the pull did not make are left alone. Each removal has a
  `removed` event, and a round job's removal is an end like any other. A replaced job goes
  before the add, which refuses a second open fix job of a stage;
- adds a job for each row it has not queued, through `queue add`'s checks: the row's
  brief, its round step (so its folder, work, notify name and tier come from rounds'
  `step_launch`, `moxi_launcher.round_step`) and its harness list as given. A row is
  matched to its job by its step key `(round, stage, step, brief_sha256)`, kept on the job
  (`queue.PULLED`) and on its `added` event, against every job the pull made except those it
  removed itself: a new brief queues a new job, the same one is never queued twice, and a
  job the pull removed is queued again when its row comes back. While a job of the row's
  step launches, runs or goes on, no second one is added;
- a command row is added as a command job carrying the round step and its key, run in
  the step's folder (the build's worktree) and told to the round's lead. It is one of two:
  - a `finish` marked with no brief has `command`, the project's landing command, and
    `tip`, the build's tip, in place of a brief. Its key carries the tip as a fifth part,
    so a new tip queues a new job. With no tip read or an empty command it adds nothing
    and removes no job of its step;
  - a `build` whose placing stands in the cloud has `place` `cloud` and `command`, the
    command that sends it, beside its brief, which the job does not take. Its key carries
    `cloud` as a fifth part, so a placing that goes back here takes the waiting command
    out and queues the agent's job, and a placing in the cloud again takes that one out.
    With an empty command it adds nothing and removes no job of its step. A row of an
    older rounds, with no `place`, is an agent's as before.

A row that add refuses queues nothing and changes nothing in rounds: the step stays
queued there. The refusal is written as a `pull-refused` event of no job, keyed by the
row's step key, with its code and words, and told once to the round's lead. At each
refused try the newest event with that step key decides: a `pull-refused` one with the
same code writes and tells nothing; anything else (none, another code, an earlier job's
`added` event) writes and tells a new one. A brief whose text no longer has the digest it
was marked with is refused `brief-changed`.

Without rounds, or when its list can't be read, the pull does nothing that tick: it
neither adds nor removes.

The end of a job that carries a build step, a cloud build's command among them, is the
end of any round job: 0 is `done`, which the driver hands in and after which the check
follows (`queued_check`); 75 queues the same job again (`requeue`), telling nobody; any
other exit is `failed`, which the driver records, clearing the claim, and tells the
notify name once. Where the command printed that its project's cloud now takes no build
(`cloud_shut`), the notify name is told those lines as printed, whatever the end's own
notice needs, a `done` end included.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from . import catalog, queue, queue_store, queued_check, round_step

#: The `removed` reason of a job the pull took out; the pull queues its step again.
PULL_REMOVED = "pull-removed"
BRIEF_CHANGED = "brief-changed"
#: Who the pull's jobs are added by.
BY = "rounds"

StepKey = tuple[str | None, ...]


#: The states of a job that is taking its step now: no second one is added beside it.
RUNNING = ("launching", "running", "continuing")
#: The `place` of a `build` row placed in the cloud, and the fifth part of its key.
CLOUD = "cloud"
#: The word of the line in which a cloud build's command says that its project's cloud
#: takes no build: the flag of the command it prints to open it again.
CLOUD_OPEN = "--cloud-open"


def step_key(row: Mapping[str, Any]) -> StepKey:
    """The key a `queue_work()` row is matched to its job by: a landing's carries its tip
    as a fifth part, and a build placed in the cloud carries `CLOUD`."""
    key = (row.get("round"), row.get("stage"), row.get("step"), row.get("brief_sha256"))
    if _is_cloud_build(row):
        return (*key, CLOUD)
    return (*key, row.get("tip")) if _is_command(row) else key


def _is_cloud_build(row: Mapping[str, Any]) -> bool:
    return "command" in row and row.get("place") == CLOUD


def _is_command(row: Mapping[str, Any]) -> bool:
    return "command" in row and (not row.get("brief") or _is_cloud_build(row))


def _unread(row: Mapping[str, Any]) -> bool:
    """Whether a command row lacks what its job needs: its command, and a landing's tip."""
    if _is_cloud_build(row):
        return not row.get("command")
    return _is_command(row) and not (row.get("tip") and row.get("command"))


def cloud_shut(job: queue_store.Job, lines: Sequence[str]) -> list[str]:
    """The lines of a run's log tail, `lines`, in which the command of a job carrying a
    stage's build step said that its project's cloud takes no build and how to open it
    again, as it printed them; none for any other job."""
    mark = job.settings.get(round_step.ROUND_STEP)
    if not job.is_command or not isinstance(mark, Mapping) \
            or mark.get("step") != queued_check.BUILD:
        return []
    return [line for line in lines if CLOUD_OPEN in line.split()]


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
    listed: set[StepKey] = set()
    unread: set[StepKey] = set()
    for row in rows:
        key = step_key(row)
        if _unread(row):
            unread.add(key[:3])
        else:
            listed.add(key)
    lines += _remove(conn, listed, unread)
    made = _made(conn)
    taking = _taking(conn)
    for row in rows:
        key = step_key(row)
        if key not in listed or key in made or key[:3] in taking:
            continue
        line = _add(conn, api, row, key, env=env, levels=levels)
        if line:
            lines.append(line)
    return lines


def _remove(conn, listed: set[StepKey], unread: set[StepKey]) -> list[str]:
    """Remove each job the pull made that its row no longer names (`listed`, with the
    steps in `unread` left alone); the tick's lines."""
    steps = {key[:3] for key in listed}
    lines: list[str] = []
    for job in queue_store.jobs(conn, ("waiting", "held")):
        key = _pulled_key(job)
        if key is None or key in listed or key[:3] in unread:
            continue
        if job.runs and (job.state != "waiting" or key[:3] not in steps):
            continue
        why = ("another row of its step is queued in rounds" if job.runs
               else "its step is no longer queued and ready in rounds")
        if queue_store.update(
                conn, job.seq, expect=("waiting",) if job.runs else ("waiting", "held"),
                state="removed", reason=PULL_REMOVED,
                events=[queue_store.NewEvent("removed", {"by": BY, "why": why})]):
            lines.append(f"removed {job.job_id}: " + (
                f"{_step_words(key)} has another row queued in rounds" if job.runs
                else f"{_step_words(key)} is no longer queued and ready in rounds"))
    return lines


def _taking(conn) -> set[StepKey]:
    """The `(round, stage, step)` of every job taking its round step now (`RUNNING`)."""
    found: set[StepKey] = set()
    for job in queue_store.jobs(conn, RUNNING):
        mark = job.settings.get(round_step.ROUND_STEP)
        if isinstance(mark, Mapping):
            found.add((mark.get("round"), mark.get("stage"), mark.get("step")))
    return found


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
        if _is_command(row):
            # The step comes as `found_step` alone: `--round` stays refused on a person's
            # command job.
            asked = queue.Asked(command=True, argv=tuple(str(w) for w in row["command"]),
                                caller_cwd=found.cwd, by=BY,
                                job_id=queue.pulled_id(conn, stem))
        else:
            asked = queue.Asked(
                brief_file=brief, harness=row.get("harness"), round=row.get("round"),
                stage=row.get("stage"), step=row.get("step"), by=BY,
                job_id=queue.pulled_id(conn, stem))
        said = queue.add(asked, env=env, rounds=api, found_step=found, step_key=key,
                         levels=levels)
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


__all__ = ["BRIEF_CHANGED", "BY", "CLOUD", "CLOUD_OPEN", "PULL_REMOVED", "RUNNING",
           "cloud_shut", "pull", "step_key"]
