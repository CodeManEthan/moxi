"""A round's finished line: the one sentence that tells the operator what they can use
once the round's work has landed and is installed.

**The sentence.** One line of at most `MOST` characters saying what the operator can do
and where, or the single word `QUIET` for a round that changes nothing they use
(`problem`). It comes from the first of three sources that is there: `--finished-line`
on `moxi rounds commission`; the line recorded for the round with `moxi rounds finished
ROUND --line TEXT`, from the round's opening on and also after it ended; and
`finished_line` in the data block of the newest frozen design version (`designed`). A
design frozen without the field stays valid.

**The record.** Each sentence that counts is one `finished.line` event of the round's
log: the `line`, who gave it (`by`), and where it came from (`source`, one of
`SOURCES`); the event's own time is when. The newest such event with a line is the
round's sentence (`recorded`). A sentence given later replaces it. A round's first
commission records what counted then: the option, the design's field, or, with none of
the three there, `missing` (`at_commission`).

**Who is refused.** Only the typed first commission: `typed_unmet` is what the
`commission` command runs before it calls `commissioning.commission`, and it refuses a
round's first commission when none of the three is there, printing the same command
with `--finished-line TEXT` added. A program that calls `commissioning.commission`
without a sentence (the self-start, any later caller) goes ahead, and its missing
sentence is recorded. A round whose first commission is already on record is refused
nowhere. Finish, the queue and the lander never read it.
"""

from __future__ import annotations

from . import state as states
from . import write
from .errors import BadArgument, Unmet

#: The event of a sentence, and the design's key for it.
EVENT = "finished.line"
KEY = "finished_line"
#: The word of a round that changes nothing the operator can use.
QUIET = "quiet"
#: The most characters a sentence holds.
MOST = 320
#: The option of `commission` that gives it, and the word for the text in a retry.
OPTION = "--finished-line"
TEXT_WORD = "TEXT"

#: Where a recorded sentence came from: the commission's option, `finished --line`, the
#: design's field, a backfill's admission; `missing` records that none was there.
COMMISSION = "commission"
FINISHED = "finished"
DESIGN = "design"
BACKFILL = "backfill"
SOURCES = (BACKFILL, COMMISSION, DESIGN, FINISHED)


def problem(text: object) -> str | None:
    """What is wrong with `text` as a sentence, or None for a good one."""
    if not isinstance(text, str) or not text.strip():
        return "the finished line says nothing"
    if "\n" in text or "\r" in text:
        return "the finished line has a line break, and it is one line"
    if len(text.strip()) > MOST:
        return (f"the finished line has {len(text.strip())} characters, and it holds "
                f"at most {MOST}")
    return None


def checked(text: str, fix: str) -> str:
    """`text` as it is recorded, stripped; raises `BadArgument` with `fix` for one that
    is not a sentence."""
    found = problem(text)
    if found is not None:
        raise BadArgument(found, fix)
    return text.strip()


def recorded(state: states.State) -> dict | None:
    """The round's recorded sentence, `{"line", "by", "source", "at"}` from the newest
    `finished.line` that holds a line, or None."""
    for event in reversed(state.history):
        if event["type"] == EVENT and event.get("line"):
            return {"line": event["line"], "by": event.get("by") or event.get("actor"),
                    "source": event.get("source"), "at": event.get("at")}
    return None


def missing_recorded(state: states.State) -> bool:
    """Whether the round's first commission went ahead without a sentence and none has
    been given since."""
    for event in reversed(state.history):
        if event["type"] == EVENT:
            return bool(event.get("missing")) and not event.get("line")
    return False


def designed(state: states.State) -> tuple[str, states.Version] | None:
    """The `finished_line` of the newest frozen design version, with that version, or
    None where it gives none."""
    if not state.versions:
        return None
    newest = state.versions[-1]
    line = (newest.declared or {}).get(KEY)
    if isinstance(line, str) and line.strip():
        return line, newest
    return None


def first_commission(state: states.State) -> bool:
    """Whether no build of the round has been commissioned yet."""
    return not any(event["type"] == "build.commissioned" for event in state.history)


def typed_unmet(state: states.State, given: str | None, again: str) -> Unmet | None:
    """Why a typed `commission` of the round `state` is of is refused for want of a
    sentence, or None: it is not the round's first commission, or one of the three
    sources is there. `again` is the command as typed; the fix is it with the option
    added."""
    if given is not None or not first_commission(state):
        return None
    if recorded(state) is not None or designed(state) is not None:
        return None
    return Unmet(
        "the round's first commission needs its finished line: one sentence, at most "
        f"{MOST} characters, on what the operator can use once it lands and where, or "
        f"{QUIET} for a round that changes nothing they use",
        f"{again} {OPTION} {TEXT_WORD}")


def at_commission(state: states.State, *, given: str | None, by: str,
                  self_start: bool = False) -> list[write.Entry]:
    """The `finished.line` a commission of the round `state` is of appends: the option
    `given` whenever there is one; at the first commission, else the design's field
    where no sentence is recorded, else `missing`. Nothing at a later commission
    without the option."""
    if given is not None:
        return [write.Entry(EVENT, {"line": given, "by": by, "source": COMMISSION})]
    if not first_commission(state) or recorded(state) is not None:
        return []
    found = designed(state)
    if found is not None:
        line, version = found
        return [write.Entry(EVENT, {"line": line.strip(), "by": version.actor,
                                    "source": DESIGN, "version": version.n})]
    fields: dict = {"by": by, "missing": True}
    if self_start:
        fields["self_start"] = True
    return [write.Entry(EVENT, fields)]


def write_line(name: str, text: str, *, by: str, settings=None,
               wait_s: float = write.WAIT_S, at: str | None = None) -> dict:
    """Record `text` as the sentence of the round `name`, `<project>/<slug>`, by `by`:
    open, closed or dropped. Returns the event written. Raises `BadArgument` for a
    sentence that is not one and what `write.record` raises."""
    from . import folders
    from . import settings as own

    line = checked(text, f"moxi rounds finished {name} --line {TEXT_WORD}")
    settings = own.load() if settings is None else settings
    project, slug = folders.split(name)
    home = folders.home(project, settings)
    where = write.Where(home.project, home.rounds_dir, slug)
    written = write.record(
        where, by=by, event=lambda view, result: write.Entry(
            EVENT, {"line": line, "by": by, "source": FINISHED}),
        wait_s=wait_s, at=at)
    return written.events[-1]


__all__ = ["EVENT", "KEY", "QUIET", "MOST", "OPTION", "TEXT_WORD", "SOURCES",
           "COMMISSION", "FINISHED", "DESIGN", "BACKFILL", "problem", "checked",
           "recorded", "missing_recorded", "designed", "first_commission",
           "typed_unmet", "at_commission", "write_line"]
