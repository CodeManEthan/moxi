"""A loop's record of its failed passes: one JSON file per loop in rounds' state directory.

A loop that runs a pass every so often (the lander of a repo, `lander_loop`; the round
notice timer, `NOTICES_LOOP`; the timer's look for a repo's lander, `look_loop`) keeps
here how many of its passes failed in a row, at which step the newest failed, since
when, its last words, whether that was told and to whom, and whether a pass is under
way. The file is `passes/<loop>.json` in rounds' state directory (`path`). It is
rebuildable: a file that is lost or can't be read starts the count at 0. It is not in a
queue file, since a queue file that can't be read or written is itself one of the faults
it counts.

**A pass** is marked as begun (`begin`) before its first step and ended (`end`) with the
steps it got through and the step it failed at, if any. A pass that never ended (the
process was killed or crashed in it) counts as failed at `ENDED_STEP` when the next one
begins. A pass that only met a busy round lock or an install update ends with
`end(..., counts=False)`, which changes nothing but the mark of a pass under way.

**The streak** of failed passes ends when a pass gets through the step that failed last
and fails nowhere, not when a pass merely had no cause to try that step. A pass that
never ended is counted at `ENDED_STEP`; the pass itself is what failed, so a later pass
that gets through the step pass ends that streak. When the loop has nothing left to
do, `clear` empties the record.

**Telling** (`Telling`). At the `TELL_AT`th failed pass in a row (the loop's own
`Telling.tell_at` where it gives one) the agent in charge is told once: comms' queue
owner with the names the loop names beside it (`Telling.named`: the project's director
for the lander), or, with none of these set, the leads of the
work that waits in the loop (`Telling.leads`), each once. The names it was told to are
kept, and the end of the streak is told to the same ones: that the failed step went
through again, or, from `clear`, that nothing waits any more and the fault wasn't seen to
go away. With nobody to tell, nothing is sent and the record says so (`nobody`). The
sends go through comms' shared teller under the keys `("loop-fails", <loop>, <since>)`
and `("loop-runs", <loop>, <since>)`; a tell that raises isn't marked told, so the next
pass tells it, and each pass asks comms to try again a send it still holds (`owed`).
Without comms nothing is sent: the doctor and the loop's own log show the count.

A loop may bring its own words and its own count (`Telling.fails_text`, `runs_text`,
`cleared_text`, `tell_at`): the round notice timer (`notice_timer`, the loop `notices`)
tries again at each of its passes, every 15 minutes, and its look for a lander that is
gone counts passes that found builds waiting with no lander, told at the second. A
loop that brings none gets the lander's words and `TELL_AT`.

A pass may ask for more (`end`'s `also`, `at_once`): names told beside those of the
loop (the leads of the builds whose merge failed, for the lander), and a stop told at
its first failed pass, not the `TELL_AT`th (a merge that ran past its time limit, since
each try costs that long). The record also keeps what the streak tried (`tried`: the
waiting builds the lander tried a merge of), emptied when the streak ends.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from moxi import files, times

from . import log, paths
from .errors import UnfencedTest
from .telling import MODULE, SENDER

#: The folder of the records in rounds' state directory.
RECORDS_DIR = "passes"
#: The failed passes in a row at which the agent in charge is told.
TELL_AT = 3
#: The step a pass that never ended is counted at.
ENDED_STEP = "ended"
#: The words of a pass that never ended.
ENDED_WORDS = "a pass ended before it finished: its process was stopped or crashed"
#: The first segments of the shared teller's keys of a stop and of its end.
FAILS_KEY = "loop-fails"
RUNS_KEY = "loop-runs"
#: The loop name of the round notice timer's passes.
NOTICES_LOOP = "notices"

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")


def lander_loop(repo: str) -> str:
    """The loop name of `repo`'s lander."""
    return f"lander-{repo}"


def look_loop(repo: str) -> str:
    """The loop name of the notice timer's look for `repo`'s lander: `lander.look-`,
    the repo's name with what a file name can't hold replaced, and a digest of the
    name as given, so that no project's name makes its record meet another's, a
    lander's (`lander_loop`) or the timer's own (`NOTICES_LOOP`)."""
    digest = hashlib.sha256(repo.encode("utf-8")).hexdigest()[:12]
    return f"lander.look-{_UNSAFE.sub('_', repo)}.{digest}"


def path(loop: str, env=None) -> Path:
    """The record file of `loop`."""
    return paths.state_dir(env) / RECORDS_DIR / f"{_UNSAFE.sub('_', loop)}.json"


@dataclass
class Record:
    """One loop's record. `failed` is how many passes in a row failed, `step` the step
    the newest failed at, `since` when the first of them began (a stored UTC stamp),
    `words` the newest failure's words; `told` the names the stop was told to (the
    queue owner first when one was set), None while it is untold; `nobody` that the
    last try found nobody to tell; `going` that a pass is under way; `owed` the shared
    teller keys comms still tries; `ended` the end of a told stop still to be sent,
    `{"key": [...], "text": ..., "to": [...]}`; `tried` what the streak tried, as the
    loop names it."""

    loop: str
    failed: int = 0
    step: str | None = None
    since: str | None = None
    words: str = ""
    told: list[str] | None = None
    nobody: bool = False
    going: bool = False
    owed: list[list[str]] = field(default_factory=list)
    ended: dict | None = None
    tried: list[str] = field(default_factory=list)

    @property
    def failing(self) -> bool:
        """Whether the loop's newest pass failed."""
        return self.failed > 0

    def line(self, *, now=None) -> str | None:
        """The record in words for the doctor and the queue's print, None while no pass
        failed: how many in a row, the step, since when and the last words."""
        if not self.failed:
            return None
        when = times.near(self.since, now=now) if self.since else "an unknown time"
        return (f"{self.failed} pass(es) in a row failed, the newest at the step "
                f"{self.step}, since {when}: {self.words}")


def read(loop: str, env=None) -> Record:
    """The record of `loop`; a fresh one when the file is missing or can't be read."""
    try:
        raw = json.loads(path(loop, env).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Record(loop)
    if not isinstance(raw, dict):
        return Record(loop)
    try:
        record = Record(loop, failed=int(raw.get("failed") or 0),
                        step=_text_or_none(raw.get("step")),
                        since=_text_or_none(raw.get("since")),
                        words=str(raw.get("words") or ""),
                        told=_names_or_none(raw.get("told")),
                        nobody=raw.get("nobody") is True,
                        going=raw.get("going") is True,
                        owed=[[str(one) for one in key] for key in raw.get("owed") or ()
                              if isinstance(key, list) and key],
                        ended=raw.get("ended") if isinstance(raw.get("ended"), dict)
                        else None,
                        tried=[str(one) for one in raw.get("tried") or ()
                               if isinstance(one, str) and one])
    except (TypeError, ValueError):
        return Record(loop)
    return record


def _text_or_none(value) -> str | None:
    return str(value) if isinstance(value, str) and value else None


def _names_or_none(value) -> list[str] | None:
    if not isinstance(value, list):
        return None
    return [str(one) for one in value if one]


def write(record: Record, env=None) -> None:
    """Write `record` to its file in one step. A write that fails is left: the record
    is rebuildable."""
    target = path(record.loop, env)
    data = asdict(record)
    data.pop("loop")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        files.atomic_write(target, json.dumps(data, sort_keys=True) + "\n")
    except OSError:
        pass


@dataclass
class Telling:
    """How a loop tells its stop. `what` names the loop in a sentence ("the lander of
    proj-a"), `fix` is what to look at; `named()` gives the names the loop tells beside
    the queue owner (the director), `leads()` the leads of the work that waits in the
    loop, asked only when neither the owner nor `named()` gives a name; `comms` is
    comms' API, None for none; `say` prints a line to the loop's log. `tell_at` is the
    failed passes in a row at which the stop is told; `fails_text`, `runs_text` and
    `cleared_text`, each given the record before the streak's end forgets it, are the
    loop's own words of the stop, of the failed step going through again, and of
    `clear`; None gives the lander's."""

    what: str
    comms: Any | None
    named: Callable[[], list[str]] = lambda: []
    leads: Callable[[], list[str]] = lambda: []
    fix: str = ""
    say: Callable[[str], None] = print
    tell_at: int = TELL_AT
    fails_text: Callable[[Record], str] | None = None
    runs_text: Callable[[Record], str] | None = None
    cleared_text: Callable[[Record], str] | None = None

    def owner(self) -> str:
        """comms' queue owner, empty when none is set or it can't be read."""
        if self.comms is None:
            return ""
        try:
            return str(self.comms.queue_owner() or "")
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001 -- an unreadable policy reads as no owner
            return ""


def begin(loop: str, *, telling: Telling | None = None, env=None,
          clock: Callable[[], float] = time.time) -> Record:
    """Mark a pass of `loop` as begun; a pass marked so that never ended counts as failed
    at `ENDED_STEP` first. The record as written."""
    record = read(loop, env)
    if record.going:
        _count(record, ENDED_STEP, ENDED_WORDS, clock=clock)
        _tell_stop(record, telling)
    record.going = True
    write(record, env)
    return record


def end(loop: str, *, failed: tuple[str, str] | None = None,
        through: frozenset[str] | set[str] = frozenset(), counts: bool = True,
        also: tuple[str, ...] | list[str] = (), at_once: bool = False,
        tried: tuple[str, ...] | list[str] = (),
        telling: Telling | None = None, env=None,
        clock: Callable[[], float] = time.time) -> Record:
    """End a pass of `loop`. `failed` is `(step, words)` of the step it failed at, None
    when it failed at none; `through` the steps it got through. A streak counted at
    `ENDED_STEP` ends when `through` holds the step pass. A failed pass's stop is
    told to `also` beside the loop's names, and at once when `at_once`; `tried` is kept
    with the streak. A pass with `counts` False (it only met a busy round lock or an
    install update) changes nothing but the mark of a pass under way. The record as
    written."""
    record = read(loop, env)
    record.going = False
    before = list(record.owed)
    if counts:
        if failed is not None:
            _count(record, failed[0], failed[1], clock=clock)
            record.tried = list(dict.fromkeys([*record.tried, *tried]))
            _tell_stop(record, telling, also=also, at_once=at_once)
        elif record.failed and _cleared(record.step, through):
            _close(record, telling, text=_runs_text(record, telling))
    _send_ended(record, telling)
    _retry_owed(record, telling, before)
    write(record, env)
    return record


def clear(loop: str, *, telling: Telling | None = None, env=None) -> Record:
    """Empty `loop`'s record: it has nothing left to do. A told stop gets a line that
    says nothing waits any more and the fault wasn't seen to go away. The record as
    written."""
    record = read(loop, env)
    record.going = False
    before = list(record.owed)
    if record.failed:
        _close(record, telling, text=_cleared_text(record, telling))
    _send_ended(record, telling)
    _retry_owed(record, telling, before)
    write(record, env)
    return record


def _cleared(step: str | None, through: frozenset[str] | set[str]) -> bool:
    """Whether `through` holds the step the streak failed at. A pass counted at
    `ENDED_STEP` never has that step in a later pass's through set; getting through
    the step pass is what ends it."""
    if step is None:
        return False
    if step in through:
        return True
    return step == ENDED_STEP and "pass" in through


def _count(record: Record, step: str, words: str, *, clock) -> None:
    if not record.failed:
        record.since = log.stamp(clock())
        record.told, record.nobody = None, False
    record.failed += 1
    record.step, record.words = step, words


def _close(record: Record, telling: Telling | None, *, text: str) -> None:
    """End the streak: forget the count, and owe its end to the names told."""
    if record.told and record.since:
        record.ended = {"key": [RUNS_KEY, record.loop, record.since], "text": text,
                        "to": list(record.told)}
    record.failed, record.step, record.since, record.words = 0, None, None, ""
    record.told, record.nobody, record.tried = None, False, []


def _what(telling: Telling | None, record: Record) -> str:
    return telling.what if telling is not None else record.loop


def _fails_text(record: Record, telling: Telling | None) -> str:
    if telling is not None and telling.fails_text is not None:
        return telling.fails_text(record)
    when = times.near(record.since) if record.since else "an unknown time"
    fix = f" {telling.fix}" if telling is not None and telling.fix else ""
    return (f"{_what(telling, record)}: {record.failed} passes in a row failed, since "
            f"{when}; the newest at the step {record.step}: {record.words}. It keeps "
            f"trying each minute, and says here once when that step goes through "
            f"again.{fix}")


def _runs_text(record: Record, telling: Telling | None) -> str:
    if telling is not None and telling.runs_text is not None:
        return telling.runs_text(record)
    return (f"{_what(telling, record)}: the step {record.step} went through again, after "
            f"{record.failed} failed passes in a row.")


def _cleared_text(record: Record, telling: Telling | None) -> str:
    if telling is not None and telling.cleared_text is not None:
        return telling.cleared_text(record)
    return (f"{_what(telling, record)}: nothing waits any more, so its count of "
            f"{record.failed} failed passes (the newest at the step {record.step}) is "
            "cleared; the fault wasn't seen to go away.")


def _tell_stop(record: Record, telling: Telling | None, *,
               also: tuple[str, ...] | list[str] = (), at_once: bool = False) -> None:
    """Tell the stop once, from the `Telling.tell_at`th failed pass on (`TELL_AT` for
    the lander; from the first when `at_once`), until a tell goes; `also` is told beside
    the loop's names."""
    if telling is None or record.told is not None \
            or (record.failed < telling.tell_at and not at_once):
        return
    if telling.comms is None:
        return
    owner = telling.owner()
    try:
        named = [one for one in dict.fromkeys(telling.named()) if one and one != owner]
        if not owner and not named:
            named = [one for one in dict.fromkeys(telling.leads()) if one]
        named += [one for one in dict.fromkeys(also)
                  if one and one != owner and one not in named]
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- the next pass asks again
        telling.say(f"{telling.what}: who to tell of its failed passes can't be read: "
                    f"{exc}")
        return
    if not owner and not named:
        record.nobody = True
        return
    key = (FAILS_KEY, record.loop, record.since or "")
    try:
        told = telling.comms.tell(
            MODULE, SENDER, key, named, _fails_text(record, telling),
            to_queue_owner=bool(owner), split=True, retry_reserved=True,
            fields={"loop": record.loop, "step": record.step})
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- not told, so the next pass tells it
        telling.say(f"{telling.what}: its failed passes can't be told yet: {exc}")
        return
    record.told = [one for one in dict.fromkeys([owner, *named]) if one]
    record.nobody = False
    _keep_owed(record, told, key)


def _send_ended(record: Record, telling: Telling | None) -> None:
    """Send the end of a told stop still owed; a send that raises stays owed."""
    ended = record.ended
    if ended is None or telling is None or telling.comms is None:
        return
    key = tuple(str(one) for one in ended.get("key") or ())
    to = [str(one) for one in ended.get("to") or () if one]
    if len(key) != 3 or not to:
        record.ended = None
        return
    try:
        told = telling.comms.tell(MODULE, SENDER, key, to, str(ended.get("text") or ""),
                                  split=True, retry_reserved=True,
                                  fields={"loop": record.loop})
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- the next pass sends it
        telling.say(f"{telling.what}: the end of its failed passes can't be told yet: "
                    f"{exc}")
        return
    record.ended = None
    _keep_owed(record, told, key)


def _keep_owed(record: Record, told, key: tuple) -> None:
    if getattr(told, "state", "trying") == "trying" and list(key) not in record.owed:
        record.owed.append(list(key))


def _retry_owed(record: Record, telling: Telling | None, before: list[list[str]]
                ) -> None:
    """Ask comms to try again each send it still held when this pass began (`before`);
    keep those still trying, and the sends this pass made."""
    if not before or telling is None or telling.comms is None:
        return
    still = [key for key in record.owed if key not in before]
    for key in before:
        try:
            retried = telling.comms.retry_told(MODULE, prefix=tuple(key))
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001 -- the next pass asks again
            still.append(key)
            continue
        if any(getattr(one, "state", "") == "trying" for one in retried):
            still.append(key)
    record.owed = still


__all__ = ["ENDED_STEP", "ENDED_WORDS", "FAILS_KEY", "NOTICES_LOOP", "RECORDS_DIR", "RUNS_KEY", "TELL_AT", "Record", "Telling", "begin", "clear", "end", "lander_loop",
           "look_loop", "path", "read", "write"]
