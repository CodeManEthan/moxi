"""What a relaunch run tells, and whom, when it ends without relaunching its session, or
relaunches it flagged.

    note(conn, run, session, wait_s=)          # a self run that left its session in place
    notify(conn, run, row, comms=, ...)         # the directors, then the fallback

| outcome | session | told |
|---|---|---|
| `relaunched`, not flagged | new | nobody |
| `relaunched`, flagged (its word the finding) | new, held on a screen or not ready | directors, then fallback |
| `expired` | untouched: the session never went quiet in time | a self run's session, one note once no turn is open, unless it asked again |
| `held`, `not-held`, `stopped` | untouched | a self run's session, one note |
| `changed` | untouched: a `/clear` since, the conversation that armed the run is gone | a self run's session, one note |
| `changed`, word `later-turn` | untouched: a turn came after the one that asked | the session, one note once no turn is open, unless it asked again: bring the handoff up to date and ask again |
| `refused` | untouched: its launch would have been refused | a self run's session, one note; a director's directors, then fallback |
| `refused`, a repair | down: the repair's launch would have been refused | directors, then fallback, with the `--from-record` command to repeat it |
| `not-exited` | still up, maybe at its exit dialog | a self run's session, one note; a director's directors, then fallback |
| `exit-pending` | still up, at its exit dialog | directors, then fallback |
| `error`, before the exit | still up | a self run's session, one note; a director's or repair's directors, then fallback |
| `relaunch-failed`, `first-turn-not-sent`, `gone`, `error` | down, or up without its handoff | directors, then fallback |
| `note-not-taken` | the note was refused or lost | directors, then fallback |

**A self run whose session runs old Moxi code** (its `old-code` event, written once the
job read the session's `code` old) sends the session no message at an end before the
exit, since its cache may be cold by then and a message would wake it (`quiet_end`).
`expired`, `held`, `not-held`, `stopped`, `changed` for a `/clear`, and `error` before
the exit tell nobody: turns' second request for a restart, or doctor's row, follows. Its
`note` event records the verdict `not-sent` with the reason, so nothing reads as
`note-not-taken`. A run a later turn called off keeps its note, which waits as above: that
turn has just warmed the cache. `refused` and `not-exited` go to the directors, then the
fallback, as a director's run's do (`OLD_TOLD`). The ends after the exit are told as
above.

**The note** goes to the session as a plain delivery through turns, bounded by
`relaunch.wait_s`; refused, lost or not answered in time, it is not taken, and that is told
past the session as `note-not-taken`. The run's own outcome stays what it ended with (the
run was ended before the note, so the session can arm again at once); the note's fate is
an event of the run.

**The note of a run a later turn called off, or of one that gave up waiting, waits**
(`waits_for_idle`). Sent at once it would queue behind the open turn and open the next one,
which would call off the relaunch the agent asks for again in that turn. So the job sends it
only while no turn is open (`note_if_idle`), and not at all once the agent has asked again,
or past its bound; a note not sent is the run's `note` event with the verdict `not-sent` and
the reason (`note_not_sent`), and nobody is told instead. Whether a note waits and which
words it has are asked apart: a run a later turn called off (`is_later_turn`) is told to
bring its handoff up to date (`LATER_TURN_NOTE`), one that gave up waiting keeps `NOTE`.

**A notice** goes through comms under the launcher's reserved send-only name, `console`,
to the directors the launch named (`values_json["director"]`) and the box's policy
directors (`policy_directors`), each once. The policy names are comms'
`policy_directors()` read at the notice, so only names provisioned now; they go to a
launch with a comms identity that didn't opt out (`takes_policy_directors = false`).
Refused, or with no director, it goes once more to `relaunch.fallback` when that names
someone. comms' daemon offline: one more try after `OFFLINE_RETRY_S`, then it stays
recorded.

**A notice is sent only from a process outside every session; a refusal that can clear is
retried within a bound; a notice never sent stays in the run's events.** comms refuses a
send under a reserved name from inside a live session, and from a process whose ancestry
it can't read yet (`name-reserved`). The relaunch and repair jobs are slots jobs, outside
every session from their start, so the refusal can only be the passing kind: it is tried
again every `RESERVED_RETRY_S` for `relaunch.notice_retry_s`, then written as a
`notice-refused` event with the text, and the fallback is tried the same way. Without
comms nothing is sent and the text is recorded. The run's events are the notice log.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from moxi import proc

from . import store
from .catalog import TAKES_POLICY

log = logging.getLogger("moxi.launcher.notices")

#: The outcomes after which a self run's session is told, by a note: it was not touched.
NOTE_OUTCOMES = ("expired", "held", "not-held", "stopped", "refused", "changed")
#: The outcomes after which a self run's session is still up though the run tried to act
#: on it, also told by a note; `error` only when the run wrote no `exit` event.
LEFT_IN_PLACE = ("not-exited", "error")
#: The outcomes told past the session, to the directors and then the fallback; `refused`
#: is told so only for a director's run or a repair, a self run's session by its note.
NOTICE_OUTCOMES = ("not-exited", "exit-pending", "relaunch-failed", "first-turn-not-sent",
                   "gone", "error", "refused")
#: The outcome of a relaunch whose new session runs; told past the session only when the
#: launch flagged it (`is_flagged`).
RELAUNCHED = "relaunched"
#: What a note that was not taken is told as.
NOTE_NOT_TAKEN = "note-not-taken"
#: The module and the reserved name a notice goes out under.
MODULE, SENDER = "launcher", "console"
#: How often a notice refused for its sender's place is tried again, in seconds.
RESERVED_RETRY_S = 2.0
#: The refusal that can clear: the daemon could not place the sender outside a session.
NAME_RESERVED = "name-reserved"
#: How long a notice waits before its one more try when comms' daemon is offline.
OFFLINE_RETRY_S = 60.0

#: The word of a self run ended `changed` by a turn after the one the agent asked in.
LATER_TURN = "later-turn"
#: The refusals of a note asked only if the session is idle that clear by themselves: a
#: turn came first, or the session is still loading.
NOT_IDLE = ("busy-turn", "stale-turn", "loading")
#: The verdict of a note that was never tried.
NOT_SENT = "not-sent"
#: The run event of a self run that read its session's code old (`oldcode.OLD_CODE`).
OLD_CODE = "old-code"
#: The ends of an old session's run told past the session, to the directors and then the
#: fallback, rather than by a note.
OLD_TOLD = ("refused", "not-exited")
#: Why an old session's run sent it no note (`quiet_end`).
OLD_QUIET = ("the session runs old Moxi code and its cache may be cold: a message would "
             "wake it, so none was sent")

NOTE = ("Relaunch note from launcher: run {run} did not run ({word}: {detail}). Nothing "
        "was exited. Carry on, and arm it again at your next pause point if you still "
        "need it.")
#: The note for an end that left the session in place by another way, by outcome. Its
#: why field is the run's word in brackets and its said field the word and the detail,
#: each without the word when the word repeats the outcome the note names.
NOTES = {
    "not-exited": ("Relaunch note from launcher: run {run} ended not-exited ({detail}). The "
                   "relaunch did not exit this session{why}: carry on with your work, and "
                   "arm it again at your next pause point if you still need it."),
    "error": ("Relaunch note from launcher: run {run} ended error ({said}). The relaunch "
              "stopped with an error before the exit: carry on with your work."),
    "changed": ("Relaunch note from launcher: run {run} did not run ({detail}). Nothing was "
                "exited: carry on, and arm a run of this conversation's own if you need "
                "one."),
}
#: The note for a run a later turn called off (`LATER_TURN`).
LATER_TURN_NOTE = (
    "Relaunch note from launcher: run {run} did not run ({detail}). Nothing was exited. "
    "Something came after your handoff: bring the handoff up to date, then run `moxi "
    "launcher relaunch --self --handoff FILE` again if you still need it.")

_SESSION = {
    "not-exited": "The session is still up, and may be at its exit dialog.",
    "exit-pending": "The session is at its exit dialog, which was left for a person to "
                    "answer.",
    "relaunch-failed": "The session is down and was not launched again.",
    "first-turn-not-sent": "The session was launched again, without its handoff.",
    "gone": "The session is down.",
    "error": "The session may be down.",
    "refused": "Nothing was exited or launched: the launch would have been refused.",
    NOTE_NOT_TAKEN: "The session was not touched, and did not take the note saying so.",
    RELAUNCHED: "The session was launched again and is running, but it may be held on a "
                "screen or not yet ready: attach to its slot to see it.",
}
#: What a repair that ended `refused` says of its session, which it found down.
_REPAIR_REFUSED = ("The session is down and nothing was launched: the repair's launch would "
                   "have been refused.")


def is_flagged(run: store.Run) -> bool:
    """Whether `run` relaunched its session and the launch flagged the new one: it ended
    `relaunched` with the finding as its word."""
    return run.outcome == RELAUNCHED and bool(run.word)


def owes_note(run: store.Run, outcome: str | None,
              events: Sequence[store.RunEvent] = ()) -> bool:
    """Whether a self run that ended `outcome` tells its session by a note: the session
    was left in place, untouched (`NOTE_OUTCOMES`), not exited (`not-exited`), or past an
    error before the run's `exit` event. Never for a run whose session runs old code
    (`is_old_code`): its later-turn note waits (`waits_for_idle`), and its other ends are
    quiet (`quiet_end`) or told past the session (`OLD_TOLD`)."""
    if run.mode != "self" or outcome is None or is_old_code(events):
        return False
    if outcome in NOTE_OUTCOMES:
        return True
    if outcome not in LEFT_IN_PLACE:
        return False
    return outcome != "error" or not any(event.kind == "exit" for event in events)


def note_text(run: store.Run) -> str:
    """The note a self run's session left in place is sent."""
    word = _own_word(run)
    detail = run.detail or "no detail"
    template = LATER_TURN_NOTE if is_later_turn(run) else NOTES.get(run.outcome or "", NOTE)
    return template.format(
        run=run.run_id, word=run.word or run.outcome or "ended", detail=detail,
        why=f" ({word})" if word else "", said=f"{word}: {detail}" if word else detail)


def waits_for_idle(run: store.Run, events: Sequence[store.RunEvent] = ()) -> bool:
    """Whether the note of the self run `run` waits until no turn is open: a later turn
    called the run off (`is_later_turn`), or it gave up waiting (`expired`) and its
    `events` don't say its session runs old code (`is_old_code`). Sent at once, either note
    could open the turn after the one the agent asks again in."""
    return run.mode == "self" and (
        is_later_turn(run) or (run.outcome == "expired" and not is_old_code(events)))


def is_old_code(events: Sequence[store.RunEvent]) -> bool:
    """Whether a run's `events` say it read its session's code old (`OLD_CODE`)."""
    return any(event.kind == OLD_CODE for event in events)


def quiet_end(run: store.Run, outcome: str | None,
              events: Sequence[store.RunEvent] = ()) -> bool:
    """Whether the self run `run`, whose session runs old code (`is_old_code`), ended
    `outcome` before the exit telling nobody: an end that would have sent a note, less a
    later turn's (`is_later_turn`) and those told past the session (`OLD_TOLD`)."""
    if run.mode != "self" or outcome is None or not is_old_code(events):
        return False
    if is_later_turn(run) or outcome in OLD_TOLD:
        return False
    if outcome in NOTE_OUTCOMES:
        return True
    return outcome == "error" and not any(event.kind == "exit" for event in events)


def is_later_turn(run: store.Run) -> bool:
    """Whether a turn after the one the agent asked in called the run off: it ended
    `changed`, word `LATER_TURN`. Its note is `LATER_TURN_NOTE`."""
    return run.outcome == "changed" and run.word == LATER_TURN


def _own_word(run: store.Run) -> str:
    """The run's word, or nothing when it only repeats the run's outcome (gone, gone)."""
    return "" if not run.word or run.word == run.outcome else run.word


def _sentence(words: str) -> str:
    """`words` as a sentence of its own: its first letter capitalised, and a full stop
    added when it ends without closing punctuation."""
    words = words.strip()
    if not words:
        return words
    words = words[0].upper() + words[1:]
    return words if words.endswith((".", "!", "?")) else f"{words}."


def note(conn: sqlite3.Connection, run: store.Run, session: Any, *, wait_s: float) -> bool:
    """Deliver the note to `session` (turns' `Session`) and say whether it was taken:
    turns says its turn started within `wait_s`. Writes a `note` event either way."""
    return _noted(conn, run, *_deliver(run, session, wait_s))


def note_if_idle(conn: sqlite3.Connection, run: store.Run, session: Any, *,
                 turn_number: int | None, wait_s: float) -> bool | None:
    """`note`, only if the session is idle and its latest turn is still `turn_number`.
    None, with nothing written, when turns refuses it because it isn't (`NOT_IDLE`)."""
    verdict, words = _deliver(run, session, wait_s, only_if_idle=True,
                              if_turn_number=turn_number)
    if verdict == "refused" and words in NOT_IDLE:
        return None
    return _noted(conn, run, verdict, words)


def note_not_sent(conn: sqlite3.Connection, run: store.Run, why: str) -> None:
    """Write the `note` event of a note that was never tried, with the reason."""
    _noted(conn, run, NOT_SENT, why)


def _deliver(run: store.Run, session: Any, wait_s: float,
             **conditions: Any) -> tuple[str, str]:
    """Deliver the run's note under turns' `conditions`: its verdict (`taken`, turns' own
    word for another answer, `unconfirmed` or `failed`) and the reason."""
    try:
        delivery = session.deliver(note_text(run), ref=f"launcher-note:{run.run_id}",
                                   **conditions)
        value = delivery.wait_started(wait_s)
    except TimeoutError:
        return "unconfirmed", f"no answer within {wait_s:g} s"
    except Exception as exc:  # noqa: BLE001  (a note that fails is a note not taken)
        return "failed", _words(exc)
    kind = getattr(value, "KIND", type(value).__name__.lower())
    return ("taken" if kind == "started" else kind), getattr(value, "reason", "") or ""


def _noted(conn: sqlite3.Connection, run: store.Run, verdict: str, words: str) -> bool:
    store.add_run_event(conn, run.run_id, "note",
                        {"verdict": verdict, "why": words, "text": note_text(run)})
    return verdict == "taken"


def text(run: store.Run, row: store.LaunchRow | None, outcome: str, *,
         repairable: bool = False) -> str:
    """A notice's text: the session, the slot, the run, the outcome, and the repair
    command when the outcome allows one (for `exit-pending`, once the session has
    exited). A repair that ended `refused` left its session down: its text says so and
    names the command that repeats the repair, of the run it repaired. The run's word is
    left out when it repeats the outcome, and its detail is a sentence of its own."""
    session = run.session_id
    slot = f" in slot {run.slot}" if run.slot else ""
    said, word = outcome, _own_word(run)
    if outcome == NOTE_NOT_TAKEN:
        said += f" (the run ended {run.outcome}" + (f": {word}" if word else "") + ")"
    elif word and word != outcome:
        said += f": {word}"
    lines = [f"Relaunch notice from launcher: run {run.run_id} for session {session}{slot} "
             f"ended {said}."]
    if run.detail and outcome != NOTE_NOT_TAKEN:
        lines.append(_sentence(run.detail))
    refused_repair = outcome == "refused" and run.mode == "repair"
    lines.append(_REPAIR_REFUSED if refused_repair else _SESSION.get(outcome, ""))
    if refused_repair:
        lines.append("Once the launch's problem is fixed, to try the repair again: moxi "
                     f"launcher relaunch --from-record {run.repair_of or run.run_id}")
    elif repairable:
        when = ("Once a person has answered the dialog and the session has exited, to "
                "launch it again" if run.outcome == "exit-pending" else "To launch it again")
        lines.append(f"{when} from the run's record: moxi launcher relaunch "
                     f"--from-record {run.run_id}")
    return " ".join(line for line in lines if line)


def directors(row: store.LaunchRow | None) -> list[str]:
    """The directors the launch named, as comms names them."""
    if row is None:
        return []
    named = row.values.get("director") or []
    if isinstance(named, str):
        named = [named]
    return [str(name).strip() for name in named if str(name).strip()]


def policy_directors(row: store.LaunchRow | None, comms: Any | None) -> list[str]:
    """The box's policy directors that direct the launch now: comms'
    `policy_directors()`, read at this call, so the names provisioned as standing
    identities now, qualified as comms qualifies them (a bare name is the global
    identity). Empty for a launch without a comms identity, one whose stored values carry
    `takes_policy_directors = false`, a comms older than the call, or a read that fails."""
    if row is None or comms is None or not row.identity:
        return []
    if row.values.get(TAKES_POLICY) is False:
        return []
    read = getattr(comms, "policy_directors", None)
    if read is None:
        return []
    try:
        names = read()
    except Exception as exc:  # noqa: BLE001  (an unread setting adds no director)
        log.warning("comms' policy directors could not be read: %s", exc)
        return []
    return [str(name).strip() for name in names or () if str(name).strip()]


def recipients(comms: Any, named: Sequence[str], policy: Sequence[str]) -> list[str]:
    """The launch's own directors, then the policy names, each once: a policy name the
    launch also named (as comms reads a bare name, the global identity) is not added."""
    out = list(dict.fromkeys(named))
    seen = {_as_comms_reads(comms, name) for name in out}
    for name in policy:
        if _as_comms_reads(comms, name) not in seen:
            seen.add(_as_comms_reads(comms, name))
            out.append(name)
    return out


def _as_comms_reads(comms: Any, name: str) -> str:
    """`name` as comms qualifies a recipient: a bare name is the global identity."""
    try:
        bare, scope = comms.split_tag(name)
        return comms.qualify(bare, scope or comms.GLOBAL)
    except Exception:  # noqa: BLE001  (comms' own form unknown: the name as given)
        return name


def notify(conn: sqlite3.Connection, run: store.Run, row: store.LaunchRow | None,
           outcome: str, *, comms: Any | None, fallback: str = "",
           retry_s: float = 30.0, repairable: bool = False,
           body: str | None = None, operator_key: Sequence[str] | None = None,
           ring: bool = False, operator_fallback: bool = True,
           clock: Callable[[], float] = time.monotonic,
           sleep: Callable[[float], None] = time.sleep) -> str:
    """Tell the directors, the launch's own and the box's policy directors
    (`recipients`), then the fallback, that `run` ended `outcome`, and return what
    became of it: `sent`, `refused`, `offline`, `unsent` or `recorded` (no comms). Every
    try is a run event."""
    body = body or text(run, row, outcome, repairable=repairable)
    if comms is None:
        store.add_run_event(conn, run.run_id, "notice",
                            {"verdict": "recorded", "why": "comms is not installed",
                             "text": body})
        if operator_key is not None:
            tell_operator(conn, run, outcome, operator_key, body, "", comms=None,
                          ring=ring)
        return "recorded"
    to, left_out = awake_recipients(conn, run, row, comms)
    fallback = fallback.strip()
    verdict = "unsent"
    if to:
        verdict = _send(conn, run, comms, to, body, retry_s, clock, sleep)
        if verdict in ("sent", "offline"):
            return verdict
    if fallback and fallback not in to:
        return _send(conn, run, comms, [fallback], body, retry_s, clock, sleep,
                     fallback=True)
    if not to:
        store.add_run_event(conn, run.run_id, "notice",
                            {"verdict": "unsent", "why": "the launch has no director "
                                                         "and relaunch.fallback is empty",
                             "text": body})
        if left_out and operator_fallback:
            key = tuple(operator_key or (outcome, run.run_id))
            tell_operator(conn, run, outcome, key, body, _operator_line(row, outcome),
                          comms=comms, ring=ring)
    return verdict


def awake_recipients(conn: sqlite3.Connection, run: store.Run,
                     row: store.LaunchRow | None, comms: Any) -> tuple[list[str], bool]:
    """The run's agent recipients and whether its own live identity was left out.

    A notice about the old session is not sent back into it while that session still
    owns the launch's live process and the run has no respawn event.  A new session
    after a respawn, and an ended session whose name may be taken later, keep today's
    recipients.
    """
    found = recipients(comms, directors(row), policy_directors(row, comms))
    if row is None or not row.identity or any(
            event.kind == "respawn" for event in store.run_events(conn, run.run_id)):
        return found, False
    pid = getattr(row, "pid", None)
    pid_started = getattr(row, "pid_started", None)
    live_parent = (pid is not None and pid_started is not None
                   and store.is_launch_parent(row, proc.ProcId(pid, pid_started)))
    known = run.session_id == getattr(row, "session_id", None) or any(
        session_id == run.session_id for session_id, _source in
        store.session_ids(conn, getattr(row, "request_id", run.request_id)))
    if not (live_parent and known):
        return found, False
    kept = without_identity(comms, found, row.identity, row.scope)
    return kept, len(kept) != len(found)


def _identity(comms: Any, name: str, scope: str | None) -> str:
    try:
        return comms.qualify(name, scope or comms.GLOBAL)
    except Exception:  # noqa: BLE001 -- compare the stored spelling when comms differs
        return f"{name}@{scope}" if scope else name


def without_identity(comms: Any, names: Sequence[str], name: str,
                     scope: str | None = None) -> list[str]:
    """``names`` without the launch identity ``name``, as comms qualifies both."""
    own = _identity(comms, name, scope)
    return [item for item in names if _as_comms_reads(comms, item) != own]


def tell_operator(conn: sqlite3.Connection, run: store.Run, outcome: str,
                  key: Sequence[str], body: str, ring_line: str, *, comms: Any | None,
                  ring: bool) -> str:
    """Tell the operator through comms and keep the answer as an ``operator`` event."""
    call = getattr(comms, "tell_operator", None)
    if not callable(call):
        detail = {"key": list(key), "copy": "none", "ring": "off",
                  "why": "comms is not installed or offers no operator tell"}
        store.add_run_event(conn, run.run_id, "operator", detail)
        return "off"
    try:
        told = call(MODULE, SENDER, tuple(key), body, ring_line, ring=ring)
    except Exception as exc:  # noqa: BLE001 -- an untold key is visible and may be retried
        detail = {"key": list(key), "copy": "failed", "ring": "failed",
                  "why": _words(exc)}
        store.add_run_event(conn, run.run_id, "operator", detail)
        return "failed"
    copy = str(getattr(told, "copy_state", None) or "none")
    ringing = str(getattr(told, "ring_state", None) or "off")
    detail = {"key": list(key), "copy": copy, "ring": ringing}
    if why := getattr(told, "why", None):
        detail["why"] = str(why)
    store.add_run_event(conn, run.run_id, "operator", detail)
    return ringing


def _operator_line(row: store.LaunchRow | None, outcome: str) -> str:
    identity = row.identity if row is not None and row.identity else "a session"
    slot = f" in slot {row.slot}" if row is not None and row.slot else ""
    line = f"Moxi launcher: {identity}{slot} ended {outcome}; details in your comms mail"
    return line[:120]


def _send(conn: sqlite3.Connection, run: store.Run, comms: Any, to: Sequence[str],
          body: str, retry_s: float, clock: Callable[[], float],
          sleep: Callable[[float], None], *, fallback: bool = False) -> str:
    deadline = clock() + retry_s
    offline_tried = False
    while True:
        try:
            result = comms.send_as(MODULE, SENDER, list(to), body)
        except Exception as exc:  # noqa: BLE001  (a send that raises is recorded)
            return _record(conn, run, "notice-refused", to, body, "error",
                           _words(exc), fallback=fallback)
        outcome = getattr(result, "outcome", None)
        refusal = getattr(result, "refusal", None)
        code = getattr(refusal, "code", None)
        if outcome == "sent":
            return _record(conn, run, "notice", to, body, "sent", None, fallback=fallback,
                           message_id=getattr(result, "message_id", None))
        if outcome == "refused" and code == NAME_RESERVED and clock() < deadline:
            sleep(RESERVED_RETRY_S)
            continue
        if outcome == "offline" and not offline_tried:
            offline_tried = True
            sleep(OFFLINE_RETRY_S)
            continue
        why = getattr(refusal, "text", None) or code or outcome
        if outcome == "offline":
            return _record(conn, run, "notice", to, body, "offline", why, fallback=fallback)
        return _record(conn, run, "notice-refused", to, body, "refused",
                       f"{code}: {why}" if code and why != code else why, fallback=fallback)


def _record(conn: sqlite3.Connection, run: store.Run, kind: str, to: Sequence[str],
            body: str, verdict: str, why: str | None, *, fallback: bool,
            **more: Any) -> str:
    detail: dict[str, Any] = {"verdict": verdict, "to": list(to), "fallback": fallback,
                              "text": body}
    if why:
        detail["why"] = why
    detail.update({k: v for k, v in more.items() if v is not None})
    store.add_run_event(conn, run.run_id, kind, detail)
    return verdict


def _words(error: BaseException) -> str:
    return str(error) or type(error).__name__


#: The line comms adds under a cold recipient's hold line when the sender directs its
#: launch (`hold_line`).
RELAUNCH_LINE = ("To reach it now, relaunch it fresh from its handoff: moxi launcher "
                 "relaunch {name}.")


def hold_line(by: str, recipient: str, session: str | None, *,
              env: Mapping[str, str] | None = None) -> str | None:
    """comms' `moxi.comms.hold_lines` entry: `RELAUNCH_LINE` for the cold `recipient`
    when `by` (the sender's qualified name) is a director of the live launch that holds
    `session`, as a director's relaunch checks it (`relaunch.is_director` over
    `directors` and `policy_directors`). None for no session id, no launch log, no launch
    holding the id, a launch whose endpoint never claimed it or has ended, comms not
    loadable at the launcher's interface, or a sender that is not a director. Opens the
    launch log for this read alone; an error from it raises, and comms leaves the line
    out."""
    if not by or not session:
        return None
    with store.reading(env=env) as conn:
        row = None if conn is None else store.resolve(conn, session)
    if row is None or not row.endpoint or store.endpoint_gone(row.endpoint):
        return None
    # Imported here: relaunch imports this module.
    from . import presets, relaunch

    comms = presets.comms_api()
    if comms is None:
        return None
    if not relaunch.is_director(comms, by, directors(row), row.scope or None,
                                policy=policy_directors(row, comms)):
        return None
    return RELAUNCH_LINE.format(name=recipient)


def settings_of(current: Mapping[str, Any]) -> dict[str, Any]:
    """The settings a notice reads: the fallback and the reserved-name retry bound.
    `current` is the launcher's `moxi.config.Settings`, which reads by key and has no
    `get`, or a mapping that holds the keys."""
    try:
        stuck = str(current["relaunch.stuck"])
    except KeyError:  # a caller's fixed test mapping from before the setting
        stuck = "off"
    return {"fallback": str(current["relaunch.fallback"] or ""),
            "retry_s": float(current["relaunch.notice_retry_s"]),
            "ring": stuck != "off"}


__all__ = [
    # keep-sorted start
    "LATER_TURN",
    "LATER_TURN_NOTE",
    "LEFT_IN_PLACE",
    "MODULE",
    "NAME_RESERVED",
    "NOTE",
    "NOTES",
    "NOTE_NOT_TAKEN",
    "NOTE_OUTCOMES",
    "NOTICE_OUTCOMES",
    "NOT_IDLE",
    "NOT_SENT",
    "OFFLINE_RETRY_S",
    "OLD_CODE",
    "OLD_QUIET",
    "OLD_TOLD",
    "RELAUNCHED",
    "RELAUNCH_LINE",
    "RESERVED_RETRY_S",
    "SENDER",
    "awake_recipients",
    "directors",
    "hold_line",
    "is_flagged",
    "is_later_turn",
    "is_old_code",
    "note",
    "note_if_idle",
    "note_not_sent",
    "note_text",
    "notify",
    "owes_note",
    "policy_directors",
    "quiet_end",
    "recipients",
    "settings_of",
    "tell_operator",
    "text",
    "waits_for_idle",
    "without_identity",
    # keep-sorted end
]
