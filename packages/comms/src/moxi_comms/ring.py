"""The ring: comms starts a turn in a connector name's chat, at the address startup
recorded for that name (`chat_address`), when a verified agent's mail reaches the name's binding. A ring
is one `claude -p --cloud <session>` run that posts comms' framed text into that session.

**Which mail rings.** Mail the link was handed whose author is `verified` and whose tier
is neither `operator` nor `send-only` (`verified_agent`), whatever harness the agent runs
on. The operator's mail, a module's post under a reserved name and every unverified post
wait for `check_messages`, as before.

**The delivery state** lives in that name's address file beside the address (`chat_address`),
and every change of it is one write under that file's lock:

* `messages`, id to `{state, tries, seq}`: `open` (carried by the open attempt),
  `refused` (carried by `tries` refused attempts, fewer than `RING_TRIES`) or `done`
  (never rung again). An id with no entry above `floor` is new; at or below `floor` it is
  done.
* `attempt`, null or the one open attempt (`seq`, `by`, `session`, `at`), and `seq`, the
  last attempt's number.
* `fails` (refused attempts in a row), `next_ring_at` (the backoff's end) and `last_at`
  (the start of the last attempt that may have run `claude`).

An attempt is written down (`claim`), naming every message it carries, before `claude`
runs, and its outcome is written after (`outcome`). An attempt that ends before `claude`
gets its text (`abort`) puts its messages back as they were. One whose outcome is unknown
leaves them `done`: they are never rung again and still wait for `check_messages`. One
left open past `RING_OPEN_MAX_S` is closed as unknown by the next look (`close_aged`),
which is how a restart finds a connector that died mid-ring; its thread, if it still runs,
then writes nothing: it never runs `claude` when it finds its seq gone at its check, and
an outcome that comes late is only logged, its digest settled unread. Counts and the
backoff change only from an accepted or refused outcome.

**Whether the chat can be woken.** Every end of an attempt that ran `claude`, or couldn't
start it, also goes to `chat_address.ended` in the same write, which keeps the one state
of the address; an attempt closed past its age counts as no clear answer. When a refused
id gives way to the one kept before it, the refused ring costs its messages nothing: no
try, no backoff, no gap, so they ring the kept id at once. `tell_owed` posts the alert a
state owes, once.

**The clock.** At most one attempt every `RING_GAP_S` (ten seconds), counted from the
start of the last one that may have run `claude`, and never while one is open: a ring
still running when the gap is over holds the next until it ends. One attempt carries all
the mail that waits. After a refused one, `next_ring_at` is that start plus
`RING_BACKOFF_S x 2^fails` (a minute's base), at most `RING_BACKOFF_MAX_S`.

**The text** is comms' frame (`framed_text`): an opening line of comms' own, then each
message as its frame line, its body redacted and indented, and its end line, within
`RING_BODY_CHARS` a body and `RING_CHARS` a ring; or one fixed notice line
(`notice_text`) when `[connector] ring_text` is off or nothing could be carried. Every
line comms writes goes through `envelope.one_line`.

**The command** (`command`) loads nothing of the user's: `--safe-mode`,
`--strict-mcp-config` with no config, `--no-session-persistence` and
`--disable-slash-commands`, run through `moxi.proc.run` from an empty folder, `ring/` in
comms' state folder, with the text on stdin.

**The account.** The chat belongs to one claude.ai sign-in, which no folder lookup can
find, so the ring runs `claude` as the Claude account `[connector] account` names in the
core's accounts list, or the default Claude account when it is empty (`ring_env`). An id
that names no listed Claude account rings nothing, and the ring row and comms' doctor say
why. Moving the default account doesn't move a named ring.

**The route.** A name with an entry in `wakes.json` rings by its webhook instead
(`wakes`): the same claim, clock, backoff and states in its address file, with
`attempt`'s `post` step in place of `claude`.

Everything here is comms' own and imports nothing of the connector package or of
what only comms' `connector` extra installs, so `moxi_comms.api` can offer `ring_chat`,
the one-line notice another module rings with. secrets, which redacts a refusal's reason,
is reached at call time (`chat_redaction`). `Ringer`, the asyncio task comms' provider
starts on the connector's loop for the link's mail, is in `connector/ringer.py` and
builds on these steps.
"""

from __future__ import annotations

import calendar
import json
import logging
import shutil
import subprocess
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from . import chat_address as address_mod
from . import envelope
from .chat_address import form, hide_session
from .adapters.claude_shim import end_line, frame_line
from .attribution import TIER_OPERATOR, TIER_SEND_ONLY, VERIFIED
from .chat_redaction import UNSCANNED, redaction
from .paths import state_dir

log = logging.getLogger("comms.ring")
#: The logger each ring attempt's row goes to: a child of the connector's own logger
#: (`moxi.log.setup` names a module's logger `moxi.<module>`), so in the connector's
#: process the row is in the connector's log, through its handler. In any other process,
#: a `ring_chat` caller's, `moxi.connector` has no handler unless that process gave it
#: one, and the INFO row is dropped.
ROW_LOGGER = "moxi.connector.comms"
rows = logging.getLogger(ROW_LOGGER)

#: What a `Ringing`'s `state` may be.
RINGING_STATES = ("rung", "too-soon", "off", "failed")


@dataclass(frozen=True)
class Ringing:
    """What `ring_chat` did: `state` is `rung`; `too-soon`, with `wait_s`, the seconds
    until the clock allows a ring or an open attempt comes of age; `off`, with `why`
    (ringing is off, no address is recorded, or it is stale); or `failed`, with `why`
    (no claude command, a command that couldn't start, a ring refused or of unknown
    outcome, an attempt found closed at its check so `claude` never ran, or comms'
    config or ring state that couldn't be read or written)."""

    state: str
    wait_s: float | None = None
    why: str | None = None


#: Seconds between the starts of two attempts that may have run `claude`.
RING_GAP_S = 10
#: The backoff's base, in seconds: a refused attempt's next waits this x 2^fails. Also
#: how long the ringer waits before it looks again after a look that raised, an alert
#: still owed, or a `claude` that couldn't be started.
RING_BACKOFF_S = 60
#: The longest backoff after refused attempts, in seconds.
RING_BACKOFF_MAX_S = 1800
#: Refused attempts that may carry one message before it waits for check_messages only.
RING_TRIES = 3
#: Seconds `claude` may run before its whole tree is ended.
RING_TIMEOUT_S = 30
#: Seconds after which an attempt still open can't be running and is closed as unknown.
RING_OPEN_MAX_S = 60
#: Entries the message map keeps before the lowest go below `floor`.
RING_STATES_MAX = 512
#: The longest a body may render, redacted and indented, to be carried.
RING_BODY_CHARS = 1500
#: The longest a ring may be.
RING_CHARS = 6000
#: The longest the notice line may be.
NOTICE_CHARS = 300
#: How many senders the notice names before it counts the rest.
NOTICE_NAMES = 3
#: The longest `ring_chat`'s `what` may be.
WHAT_CHARS = 120
#: The folder `claude` runs in, in comms' state folder; it holds nothing.
RING_DIR = "ring"

#: Who opened an attempt.
BY_LINK, BY_RING_CHAT = "link", "ring_chat"
#: Message states.
OPEN, REFUSED, DONE = "open", "refused", "done"
#: Outcome classes, and an abort.
ACCEPTED, REFUSED_CLASS, UNKNOWN, ABORT = "accepted", "refused", "unknown", "abort"

#: Why an attempt ended before `claude` ran, and the note on an outcome that came late.
STOPPED = "stopped before claude ran"
SEQ_GONE = "closed past its age before claude ran; claude didn't run"
LATE = "late: the attempt was already closed as unknown, so nothing was written"

#: `ring_chat`'s answer for a name with a wake route: only the connector's ring reaches it.
WEBHOOK_ONLY = ("{identity} rings by webhook, which only the connector's own ring calls; "
                "this line waits for check_messages")
#: How the ring's last line ends: comms' words, never an agent's.
NOT_TYPED = "sent by Moxi, not typed by the user"
#: The words that mark an address gone in a refusal.
STALE_WORDS = ("session not found", "archived")


# --------------------------------------------------------------------------- times

def parse_stamp(stamp) -> float | None:
    """An address-file time back to epoch seconds, or None."""
    if not isinstance(stamp, str):
        return None
    try:
        return float(calendar.timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")))
    except ValueError:
        return None


# --------------------------------------------------------------------------- the state

def view(doc: Mapping | None) -> dict:
    """`doc` with every ring field present (a missing file is all defaults)."""
    out = dict(address_mod.RING_DEFAULTS)
    out["messages"] = {}
    if doc:
        out.update(doc)
        out["messages"] = dict(doc.get("messages") or {})
    return out


def _num(mid) -> int | None:
    text = str(mid)
    return int(text) if text.isdigit() else None


def below_floor(doc: Mapping, mid) -> bool:
    n = _num(mid)
    return n is not None and n <= int(doc.get("floor") or 0)


def state_of(doc: Mapping, mid) -> str:
    """`new`, `open`, `refused` or `done`."""
    if below_floor(doc, mid):
        return DONE
    entry = (doc.get("messages") or {}).get(str(mid))
    return "new" if not entry else str(entry.get("state"))


def ringable_state(doc: Mapping, mid) -> bool:
    return state_of(doc, mid) in ("new", REFUSED)


def carried(doc: Mapping, seq) -> list[str]:
    """The ids the attempt `seq` carries: those `open` under it."""
    return sorted((mid for mid, e in (doc.get("messages") or {}).items()
                   if e.get("state") == OPEN and e.get("seq") == seq),
                  key=lambda m: (_num(m) is None, _num(m) or 0, m))


def address_ok(doc: Mapping | None, identity: str) -> str | None:
    """Why `doc` gives no address to ring for `identity`, or None when it does."""
    if not doc or doc.get("identity") != identity or not doc.get("session"):
        return "no chat address is recorded"
    if doc.get("stale"):
        return "the chat address is stale"
    return None


def clock_wait(doc: Mapping, now: float) -> float:
    """Seconds until the clock allows an attempt; 0 when it does now."""
    wait = 0.0
    last = parse_stamp(doc.get("last_at"))
    if last is not None:
        wait = max(wait, last + RING_GAP_S - now)
    until = parse_stamp(doc.get("next_ring_at"))
    if until is not None:
        wait = max(wait, until - now)
    return max(0.0, wait)


def open_wait(doc: Mapping, now: float) -> float | None:
    """None when no attempt is open; else the seconds until it comes of age (0: now)."""
    attempt = doc.get("attempt")
    if not attempt:
        return None
    at = parse_stamp(attempt.get("at"))
    if at is None:
        return 0.0
    return max(0.0, at + RING_OPEN_MAX_S - now)


def close_aged(doc: dict, now: float) -> bool:
    """Close an attempt open past `RING_OPEN_MAX_S` as unknown, in `doc`. True if it did."""
    if open_wait(doc, now) != 0.0:
        return False
    attempt = doc["attempt"]
    for mid in carried(doc, attempt.get("seq")):
        doc["messages"][mid] = {"state": DONE, "tries": doc["messages"][mid].get("tries", 0),
                                "seq": attempt.get("seq")}
    doc["last_at"] = attempt.get("at")
    doc["attempt"] = None
    address_mod.ended(doc, attempt.get("session"), address_mod.BAD, now)
    rows.info("ring attempt %s at %s by %s to a %s session: closed as %s, open past %s s",
              attempt.get("seq"), attempt.get("at"), attempt.get("by"),
              form(attempt.get("session")), UNKNOWN, RING_OPEN_MAX_S)
    return True


def bound(doc: dict) -> None:
    """Keep the map at `RING_STATES_MAX`: drop the lowest ids that aren't `open` and raise
    `floor` to the highest of them."""
    messages = doc["messages"]
    over = len(messages) - RING_STATES_MAX
    if over <= 0:
        return
    drop = sorted((m for m, e in messages.items()
                   if e.get("state") != OPEN and _num(m) is not None), key=int)[:over]
    for mid in drop:
        del messages[mid]
    if drop:
        doc["floor"] = max(int(doc.get("floor") or 0), int(drop[-1]))


def claim(doc: dict, *, identity: str, session: str, ids: Iterable[str], now: float,
          by: str = BY_LINK) -> int:
    """Write attempt `seq` into `doc`, its ids `open` under it. Returns the seq."""
    seq = int(doc.get("seq") or 0) + 1
    doc["seq"] = seq
    doc["attempt"] = {"seq": seq, "by": by, "session": session,
                      "at": address_mod.stamp(now)}
    for mid in ids:
        entry = doc["messages"].get(str(mid)) or {}
        doc["messages"][str(mid)] = {"state": OPEN, "tries": int(entry.get("tries") or 0),
                                     "seq": seq}
    bound(doc)
    return seq


def outcome(doc: dict, seq: int, cls: str, *, session: str | None = None,
            reason: str | None = None) -> bool:
    """Write the known or unknown outcome `cls` of attempt `seq` into `doc`. False (and
    nothing changed) when the attempt isn't the open one any more."""
    attempt = doc.get("attempt")
    if not attempt or attempt.get("seq") != seq:
        return False
    rung = attempt.get("session")
    end, first = address_mod.BAD, None
    if cls == ACCEPTED:
        end = address_mod.ACCEPTED
    elif cls == REFUSED_CLASS and reason and any(w in reason.lower() for w in STALE_WORDS):
        end = address_mod.GONE
        first = hide_session(envelope.one_line(reason.splitlines()[0]), rung)[:200]
    if address_mod.ended(doc, rung, end, time.time(), first):
        _uncounted(doc, seq)
        return True
    at = attempt.get("at")
    start = parse_stamp(at) or 0.0
    for mid in carried(doc, seq):
        tries = int(doc["messages"][mid].get("tries") or 0)
        if cls == REFUSED_CLASS:
            tries += 1
            state = DONE if tries >= RING_TRIES else REFUSED
        else:
            state = DONE
        doc["messages"][mid] = {"state": state, "tries": tries, "seq": seq}
    if cls == ACCEPTED:
        doc["fails"] = 0
        doc["next_ring_at"] = None
    elif cls == REFUSED_CLASS:
        doc["fails"] = int(doc.get("fails") or 0) + 1
        gap = min(RING_BACKOFF_S * 2 ** doc["fails"], RING_BACKOFF_MAX_S)
        doc["next_ring_at"] = address_mod.stamp(start + gap)
    doc["last_at"] = at
    doc["attempt"] = None
    return True


def _uncounted(doc: dict, seq: int) -> None:
    """Close attempt `seq` as if it had never gone: its ids back as they were (a refused
    one keeps its tries), the clock and the backoff unmoved."""
    for mid in carried(doc, seq):
        tries = int(doc["messages"][mid].get("tries") or 0)
        if tries:
            doc["messages"][mid] = {"state": REFUSED, "tries": tries, "seq": seq}
        else:
            del doc["messages"][mid]
    doc["attempt"] = None


def abort(doc: dict, seq: int, before: Mapping[str, dict | None]) -> bool:
    """Put attempt `seq`'s ids back as `before` held them and clear the attempt."""
    attempt = doc.get("attempt")
    if not attempt or attempt.get("seq") != seq:
        return False
    for mid in carried(doc, seq):
        old = before.get(mid)
        if old is None:
            doc["messages"].pop(mid, None)
        else:
            doc["messages"][mid] = dict(old)
    doc["attempt"] = None
    return True


def mark_done(doc: dict, ids: Iterable[str]) -> None:
    """The chat was shown `ids` outside a ring: each `new` or `refused` one is `done`."""
    for mid in ids:
        mid = str(mid)
        state = state_of(doc, mid)
        if state == "new":
            doc["messages"][mid] = {"state": DONE, "tries": 0, "seq": None}
        elif state == REFUSED:
            doc["messages"][mid] = {**doc["messages"][mid], "state": DONE}
    bound(doc)


def write_done(ids: Iterable[str], *, name: str, names: Sequence[str], env=None) -> None:
    """`mark_done` in one write under the lock, in `name`'s file, `name` one of `names`
    (`chat_address`). A failure is logged."""
    ids = [str(i) for i in ids]
    if not ids:
        return
    try:
        address_mod.update(lambda old: _done(old, ids), name=name, names=names, env=env)
    except OSError as exc:
        log.warning("couldn't write %d shown message(s) as done: %s", len(ids), exc)


def _done(old, ids):
    doc = view(old)
    mark_done(doc, ids)
    return doc


# --------------------------------------------------------------------------- which mail

def verified_agent(payload: Mapping) -> bool:
    """True when `payload`'s author is a verified agent: not the operator, not a module's
    post under a reserved name, not unverified."""
    author = payload.get("author") or {}
    return (author.get("attribution") == VERIFIED
            and author.get("tier") not in (TIER_OPERATOR, TIER_SEND_ONLY))


def ringable(pending: Iterable[Mapping], doc: Mapping) -> list[Mapping]:
    """The pushed mail a ring may carry, oldest first."""
    return [p for p in pending
            if verified_agent(p) and ringable_state(doc, p["message_id"])]


# --------------------------------------------------------------------------- the text

def _plural(n: int, one: str, many: str) -> str:
    return one if n == 1 else many


def opening_line(identity: str, below: int, more: int) -> str:
    bits = [f"[comms] mail for {identity}",
            f"{below} {_plural(below, 'message', 'messages')} below"]
    if more:
        bits.append(f"{more} more {_plural(more, 'waits', 'wait')} for check_messages")
    bits.append(NOT_TYPED)
    return envelope.one_line(" · ".join(bits))


def _redacted(redact: Callable[[str], str], text: str) -> str | None:
    """`text` through `redact`, or None when it came back unscanned."""
    out = redact(text)
    return None if UNSCANNED in out else out


def frame(payload: Mapping, redact: Callable[[str], str]) -> str | None:
    """One message as the ring renders it, or None when it can't be carried: a body or
    a chosen bit that couldn't be scanned, or a body past `RING_BODY_CHARS`."""
    shown = dict(payload)
    author = dict(payload.get("author") or {})
    name = _redacted(redact, str(author.get("name") or "unknown"))
    if name is None:
        return None
    author["name"] = name
    shown["author"] = author
    for key in ("room", "audience"):
        if shown.get(key):
            got = _redacted(redact, str(shown[key]))
            if got is None:
                return None
            shown[key] = got
    text = _redacted(redact, str(payload.get("text") or ""))
    if text is None:
        return None
    body = envelope.body(text)
    if len("\n".join(body)) > RING_BODY_CHARS:
        return None
    return "\n".join([envelope.one_line(frame_line(shown)), *body,
                      envelope.one_line(end_line(payload))])


@dataclass
class Plan:
    """What a ring will carry: the frames by id, in order, and the ids only counted."""

    frames: dict[str, str] = field(default_factory=dict)
    counted: list[str] = field(default_factory=list)


def plan(picked: list[Mapping], redact: Callable[[str], str] | None) -> Plan:
    """Choose, oldest first, which picked messages ride in frames: each scanned, within
    the body cap and fitting what is left of the ring cap. The rest are counted. With no
    redaction, every one is counted."""
    out = Plan()
    room = RING_CHARS - 300                # the opening line and the gaps around frames
    for p in picked:
        mid = str(p["message_id"])
        block = None if redact is None else frame(p, redact)
        if block is None or len(block) + 2 > room:
            out.counted.append(mid)
            continue
        out.frames[mid] = block
        room -= len(block) + 2
    return out


def framed_text(identity: str, frames: list[str], more: int) -> str:
    return "\n\n".join([opening_line(identity, len(frames), more), *frames])


def notice_text(identity: str, picked: list[Mapping],
                redact: Callable[[str], str] | None) -> str:
    """The one-line notice: how many messages wait and, while redaction runs, up to
    `NOTICE_NAMES` senders, at most `NOTICE_CHARS` characters."""
    count = len(picked)
    names: list[str] = []
    if redact is not None:
        for p in picked:
            name = envelope.one_line(str((p.get("author") or {}).get("name") or ""))
            if not name:
                continue
            try:
                got = _redacted(redact, name)
            except Exception:  # noqa: BLE001 - a set that fails now: no names
                names = []
                break
            if got is not None and got not in names:
                names.append(got)

    def line(names_bit: str) -> str:
        what = f"{count} {_plural(count, 'message', 'messages')}{names_bit} " \
               f"{_plural(count, 'waits', 'wait')} for check_messages"
        return envelope.one_line(f"[comms] mail for {identity} · {what} · {NOT_TYPED}")

    shown = names[:NOTICE_NAMES]
    if len(names) > NOTICE_NAMES:
        others = len(names) - NOTICE_NAMES
        shown.append(f"{others} {_plural(others, 'other', 'others')}")
    if shown:
        joined = shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " and " + shown[-1]
        text = line(f" from {joined}")
        if len(text) <= NOTICE_CHARS:
            return text
    return line("")[:NOTICE_CHARS]


def notice_from(by: str, what: str) -> str:
    return envelope.one_line(f"[comms] notice from Moxi's {by} module, not typed by the "
                             f"user: {what}")


# --------------------------------------------------------------------------- the command

def resolve(setting: str | None) -> str | None:
    """The claude command: `[connector] claude` when set, else `claude` on PATH."""
    from moxi import paths as moxi_paths

    return moxi_paths.which(setting.strip() if setting and setting.strip() else "claude")


def ring_env(account_id: str, env=None) -> tuple[dict[str, str] | None, str | None]:
    """The environment a ring runs `claude` in, as `[connector] account` names it:
    `(environment, None)`, or `(None, why)` when the ring must not run. The account is
    the Claude account whose id is `account_id` in the core's accounts list
    (`moxi.accounts`, read through `env`), or the default Claude account when it is
    empty; the environment is this process's own with that account's variable set or
    removed (`moxi.accounts.env_for`), or None, this process's own as it is, for an empty
    id while the list has no Claude row. An id that names no listed Claude account is
    refused. An `accounts` setting that is refused or can't be read reads as no rows:
    only the one Claude account this process has, so an empty id runs as it, and any id
    is refused."""
    import os

    from moxi import accounts as core_accounts
    from moxi.config import ConfigError

    try:
        listed = core_accounts.listed("claude", env)
        refused = None
    except (ConfigError, LookupError, OSError) as exc:
        listed, refused = [], f"the core's accounts list can't be read ({exc})"
    if not account_id:
        account = next((found for found in listed if found.default), None)
        if account is None or not account.configured:
            return None, None              # this process's own Claude folder, as it is
    else:
        account = next((found for found in listed if found.id == account_id), None)
        if account is None:
            ids = ", ".join(found.id for found in listed) or "none"
            why = (f"[connector] account is {account_id!r}, which names no listed Claude "
                   f"account (listed: {ids})")
            return None, f"{why}; {refused}" if refused else why
    child = dict(os.environ)
    for name, value in core_accounts.env_for(account).items():
        if value is None:
            child.pop(name, None)
        else:
            child[name] = value
    return child, None


def ring_dir(env=None) -> Path:
    path = state_dir(env) / RING_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def command(claude: str, session: str) -> list[str]:
    return [claude, "-p", "--cloud", session, "--output-format", "json", "--safe-mode",
            "--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands"]


def classify(done: subprocess.CompletedProcess | None,
             error: BaseException | None = None) -> tuple[str, str | None]:
    """An attempt's class and reason from what `proc.run` returned or raised."""
    if isinstance(error, subprocess.TimeoutExpired):
        return UNKNOWN, f"claude ran past {RING_TIMEOUT_S} s"
    if error is not None:
        return UNKNOWN, f"{type(error).__name__}: {error}"
    answer = _json(done.stdout if done is not None else None)
    if answer is None:
        return UNKNOWN, f"no JSON answer (exit {done.returncode if done else '?'})"
    if answer.get("ok") is True:
        return ACCEPTED, None
    if answer.get("ok") is False:
        lines = str(answer.get("error") or "").splitlines()
        return REFUSED_CLASS, lines[0] if lines else "refused"
    return UNKNOWN, "the answer says neither ok nor not"


def _json(text) -> dict | None:
    if not text:
        return None
    text = text if isinstance(text, str) else text.decode("utf-8", "replace")
    for chunk in (text.strip(), *reversed(text.strip().splitlines())):
        try:
            got = json.loads(chunk)
        except ValueError:
            continue
        if isinstance(got, dict):
            return got
    return None


def run_claude(claude: str, session: str, text: str, *, env=None, child_env=None):
    """Run the ring's command in `child_env` (`ring_env`; None: this process's own
    environment). Returns what `proc.run` returns; raises what it raises."""
    from moxi import proc

    return proc.run(command(claude, session), timeout_s=RING_TIMEOUT_S, stdin_data=text,
                    cwd=ring_dir(env), env=child_env)


def shown_reason(reason: str | None, redact: Callable[[str], str] | None) -> str | None:
    """A refusal's first line as the status row and the log may show it: any session id
    in it replaced by its form, then redacted, or left out when redaction can't run."""
    if not reason:
        return None
    first = hide_session(envelope.one_line(reason.splitlines()[0]))[:200]
    if redact is None:
        return "(the reason is left out: secrets can't redact it)"
    try:
        got = redact(first)
    except Exception:  # noqa: BLE001 - no redaction now
        return "(the reason is left out: secrets can't redact it)"
    return None if UNSCANNED in got else got


def log_attempt(*, seq, at: float | None, by: str, session: str | None, carried: int,
                counted: int, senders: str, cls: str | None, reason: str | None,
                webhook: str | None = None) -> None:
    """Write one ring attempt's row to `ROW_LOGGER`: its seq, time, who opened it, the
    session form it rang (or, for a webhook ring, `webhook`, the host), how many messages
    it carried and counted, the senders, and its outcome class and reason. `reason` is
    already as `shown_reason` gives it."""
    where = f"the webhook at {webhook}" if webhook else f"a {form(session)} session"
    rows.info("ring attempt %s at %s by %s to %s: %d carried, %d counted, "
              "from %s: %s%s", seq, address_mod.stamp(at or 0), by, where,
              carried, counted, senders or "no one", cls,
              f" ({reason})" if reason else "")


# --------------------------------------------------------------------------- one attempt

@dataclass
class Attempt:
    """What one attempt carries and how it ended."""

    seq: int | None = None
    cls: str | None = None
    reason: str | None = None
    at: float | None = None
    changed: bool = False                  # the claim found the file changed
    late: bool = False                     # the outcome came after the age close
    fell_back: bool = False                # the kept id took the refused one's place
    status: int | None = None              # a webhook's answered status


def attempt(*, identity: str, names: Sequence[str], session: str | None, text: str,
            ids: list[str], claude: str | None, now: float, by: str = BY_LINK, env=None,
            run=run_claude,
            child_env: Mapping[str, str] | None = None,
            cancelled: threading.Event | None = None,
            expect: Mapping | None = None,
            settle: Callable[[str], None] | None = None,
            post: Callable[[str], object] | None = None) -> Attempt:
    """Claim, run (in `child_env`, `ring_env`'s environment), and write the outcome, in
    this thread, in `identity`'s file, `identity` one of `names` (`chat_address`).
    With `post`, the webhook route's step (`wakes.send` bound to its URL and key, given
    the text, answering a `wakes.Sent`), the attempt reaches the app through it in place
    of `claude`: `session` is None, the claim needs no recorded address, and the outcome
    leaves the address's wake state alone.
    `expect` is what the look read
    from the file (the claim checks it still holds); `settle(cls)` settles the digest
    once the outcome or abort is written, read (`ACCEPTED`) only after an accepted
    outcome this thread wrote. A claim that finds the file changed writes nothing and
    returns `changed`.

    Just before `run`, one look under the file's lock reads the stop flag `cancelled`
    and whether the attempt still holds its seq. Seq gone (the age close ended it while
    this thread stalled): nothing is written, `run` is never called, and the attempt
    ends `abort` with `SEQ_GONE`. Flag set: the abort is written in that same write.
    An outcome that finds the attempt already closed is late: it writes nothing, the
    attempt keeps the run's class with `late` set, and the digest is settled unread.
    The reason it returns and stores holds no session id (`chat_address.hide_session`).
    """
    got = Attempt(at=now)
    before: dict[str, dict | None] = {}

    def claim_fn(old):
        doc = view(old)
        if not _still(doc, identity, session, ids, now, expect):
            got.changed = True
            return doc
        for mid in ids:
            before[mid] = (doc["messages"].get(mid) and dict(doc["messages"][mid])) or None
        got.seq = claim(doc, identity=identity, session=session, ids=ids, now=now, by=by)
        return doc

    address_mod.update(claim_fn, name=identity, names=names, env=env)
    if got.changed:
        if settle:
            settle(ABORT)
        return got
    verdict: list[str] = []

    def check_fn(old):
        doc = view(old)
        held = doc.get("attempt") or {}
        if held.get("seq") != got.seq:
            verdict.append(SEQ_GONE)
            return None
        if cancelled is not None and cancelled.is_set():
            verdict.append(STOPPED)
            abort(doc, got.seq, before)
            return doc
        return None

    address_mod.update(check_fn, name=identity, names=names, env=env)
    if verdict:
        got.cls, got.reason = ABORT, verdict[0]
        if settle:
            settle(ABORT)
        return got
    if post is not None:
        return _sent(got, before, post, text, settle, name=identity, names=names,
                     env=env)
    try:
        done, error = run(claude, session, text, env=env, child_env=child_env), None
    except OSError as exc:
        return _aborted(got, before, settle, hide_session(
            f"the claude command couldn't be started: {exc}", session),
            name=identity, names=names, env=env, session=session)
    except BaseException as exc:  # noqa: BLE001 - every other end of the run is unknown
        done, error = None, exc
    got.cls, got.reason = classify(done, error)
    got.reason = hide_session(got.reason, session)
    address_mod.update(lambda old: _outcome(old, got, session), name=identity,
                       names=names, env=env)
    if got.late:
        got.reason = f"{got.reason}; {LATE}" if got.reason else LATE
    if settle:
        settle(UNKNOWN if got.late else got.cls)
    if isinstance(error, (KeyboardInterrupt, SystemExit)):
        raise error
    return got


def _sent(got: Attempt, before, post, text: str, settle, *, name: str,
          names: Sequence[str], env) -> Attempt:
    """The webhook route's step and its outcome, written as `claude`'s is."""
    try:
        sent = post(text)
        got.cls, got.reason, got.status = sent.cls, sent.reason, sent.status
    except Exception as exc:  # noqa: BLE001 - a sender that raised: no clear answer
        got.cls, got.reason = UNKNOWN, f"the webhook ring failed ({type(exc).__name__})"
    if got.cls == ABORT:
        return _aborted(got, before, settle, got.reason, name=name, names=names, env=env,
                        session=None)
    address_mod.update(lambda old: _outcome(old, got, None), name=name, names=names,
                       env=env)
    if got.late:
        got.reason = f"{got.reason}; {LATE}" if got.reason else LATE
    if settle:
        settle(UNKNOWN if got.late else got.cls)
    return got


def _outcome(old, got: Attempt, session: str | None):
    doc = view(old)
    held = doc.get("session")
    got.late = not outcome(doc, got.seq, got.cls, session=session, reason=got.reason)
    if got.late:
        rows.info("ring attempt %s: its outcome (%s) came after it was closed; nothing "
                  "changes", got.seq, got.cls)
        return None
    got.fell_back = (session is not None
                     and not address_mod.same_session(held, doc.get("session")))
    return doc


def _aborted(got: Attempt, before, settle, reason: str, *, name: str,
             names: Sequence[str], env, session: str) -> Attempt:
    """`claude` couldn't be started: the abort, and the address's state, in one write."""
    got.cls, got.reason = ABORT, reason
    address_mod.update(lambda old: _abort(old, got.seq, before, session), name=name,
                       names=names, env=env)
    if settle:
        settle(ABORT)
    return got


def _abort(old, seq, before, session):
    doc = view(old)
    if abort(doc, seq, before) and session is not None:
        address_mod.ended(doc, session, address_mod.NO_START, time.time())
    return doc


def _still(doc: Mapping, identity: str, session: str | None, ids, now: float,
           expect: Mapping | None) -> bool:
    """Whether the claim may go on: the address still the one rung (a webhook ring,
    `session` None, needs none), no attempt open, the clock allowing one, the file as
    the look read it, and every id still ringable."""
    if session is not None and (address_ok(doc, identity) is not None
                                or doc.get("session") != session):
        return False
    if doc.get("attempt") or clock_wait(doc, now) > 0:
        return False
    if expect is not None and (expect.get("changed_at") != doc.get("changed_at")
                               or expect.get("at") != doc.get("at")):
        return False
    return all(ringable_state(doc, mid) for mid in ids)


def aged_closed(old, now) -> dict:
    """The fields `old` with an attempt open past its age closed as unknown, for one
    write."""
    doc = view(old)
    close_aged(doc, now)
    return doc


def ring_identity(identity: str, redact) -> str:
    """The identity as a ring's opening line names it: redacted while redaction runs."""
    if redact is None:
        return identity
    try:
        return _redacted(redact, identity) or identity
    except Exception:  # noqa: BLE001
        return identity


def close_open(*, name: str, names: Sequence[str], env=None,
               clock: Callable[[], float] = time.time) -> None:
    """Close an attempt open past its age, if `name`'s file holds one, `name` one of
    `names` (`chat_address`): the provider's look at start, once per listed name."""
    doc = address_mod.read(name=name, names=names, env=env)
    if doc is not None and open_wait(view(doc), clock()) == 0.0:
        address_mod.update(lambda old: aged_closed(old, clock()), name=name, names=names,
                           env=env)


# --------------------------------------------------------------------------- the alert

#: The send-only name the alert is sent under, its key's first segment, and how long comms
#: goes on trying one it couldn't post, in seconds.
ALERT_SENDER, ALERT_KEY = "comms-notices", "chat-wake"
ALERT_BOUND_S = 7 * 86400.0


def alert_text(identity: str, alert: Mapping, state: str) -> str:
    """The alert's words: what happened to `identity`'s chat and when, and what ends it.
    `state` is the address's state now. No id."""
    from moxi import times

    at = parse_stamp(alert.get("at"))
    when = times.moment(at) if at is not None else "an unknown time"
    repair = ("It can be woken again once that chat calls startup with its own current "
              "session id.")
    waits = "Mail to it waits until it next checks its messages."
    text = {
        address_mod.FAILING: (
            f"The {identity} chat can't be woken since {when}: a ring to it timed out, got "
            f"no clear answer or was refused. {waits} Rings go on, and one that is "
            "accepted ends this; moxi connector status says how the last one ended."),
        address_mod.FELL_BACK: (
            f"The session id last given for the {identity} chat was refused at {when} as "
            "archived or not found, so Moxi rings the session it rang before. Mail may "
            f"not wake the chat now in use. {repair}"),
        address_mod.NO_COMMAND: (
            f"The {identity} chat can't be woken since {when}: the claude command can't be "
            f"found or started on this machine. {waits} Put claude on the connector's "
            "PATH, or set connector.claude in comms' config."),
        address_mod.STALE: (
            f"The {identity} chat can't be woken since {when}: its session was refused as "
            f"archived or not found. {waits} {repair}"),
    }[str(alert.get("state"))]
    if state == address_mod.WORKS and alert.get("state") != address_mod.FELL_BACK:
        text += " It has been woken again since."
    return text


def tell_owed(identity: str, *, names: Sequence[str], env=None) -> bool:
    """Post the alert the address file owes, if any, to the queue owner and to each name
    of `[connector] ring_alert_to`, never to `identity` itself, and mark it sent. True
    while it is still owed: nothing could be recorded, or comms couldn't take a send.

    The teller keeps its key, so an alert posted just before a crash isn't posted twice.
    A send comms refuses ends there, with a warning in the log."""
    from moxi import files

    from . import config as config_mod
    from . import teller

    doc = address_mod.read(name=identity, names=names, env=env) or {}
    alert = doc.get("alert")
    if (doc.get("identity") != identity or not isinstance(alert, dict)
            or alert.get("state") not in address_mod.ALERTS):
        return False
    key = (ALERT_KEY, identity, str(alert["state"]), str(alert.get("at")),
           str(alert.get("seq")))
    try:
        cfg = config_mod.load(dict(env) if env is not None else None)
        owner = cfg.policy.queue_owner
        others = [n for n in cfg.connector.ring_alert_to if n not in (identity, owner)]
        to_owner = bool(owner) and owner != identity
        if to_owner or others:
            told = teller.tell(
                "comms", ALERT_SENDER, key, others,
                alert_text(identity, alert, address_mod.wake_state(doc, identity)),
                to_queue_owner=to_owner, split=True, expires="never",
                bound_s=ALERT_BOUND_S)
            if told.already_told and told.state == "trying":
                told = next(iter(teller.retry_told("comms", prefix=key)), told)
            if told.state == "trying":
                return True
            if told.state != "sent":
                log.warning("the alert that the %s chat can't be woken wasn't sent to "
                            "everyone: %s", identity, told.state)
        else:
            log.warning("the %s chat can't be woken as it should (%s), and "
                        "policy.queue_owner and connector.ring_alert_to name no one else "
                        "to tell", identity, alert["state"])
    except (OSError, files.LockTimeout, config_mod.ConfigError) as exc:
        log.warning("the alert that the %s chat can't be woken couldn't be sent: %s",
                    identity, hide_session(str(exc)))
        return True

    def sent(old):
        if not old or old.get("alert") != alert:
            return None
        return {**old, "alert": None}

    address_mod.update(sent, name=identity, names=names, env=env)
    return False


# --------------------------------------------------------------------------- ring_chat

def ring_chat(*, by: str, what: str, identity: str | None = None, env=None,
              clock: Callable[[], float] = time.time, run=run_claude) -> Ringing:
    """Ring the connector identity's chat with one line of `by`'s fixed words, `what`:
    the same address, setting, gap and backoff as the link's rings, no message carried.
    Runs `claude` in this process and waits for it. A refusal's reason is redacted
    through secrets, reached now; without it the reason is left out. It raises only
    for a bad `by` or `what` (`ValueError`): comms' config that can't be read, and a
    ring state that can't be read or written, answer `failed` with why. A name with a
    wake route (`wakes.route`) rings nothing here, runs no `claude` and reads no chain: it
    answers `off`, since only the connector's process knows whether a sign-in acts as
    it; an unreadable `wakes.json` answers `failed` with its sentence."""
    from . import config as config_mod

    if not isinstance(what, str) or len(what) > WHAT_CHARS or envelope.BREAK.search(what):
        raise ValueError(f"what is at most {WHAT_CHARS} characters on one line")
    if not isinstance(by, str) or not by or envelope.BREAK.search(by):
        raise ValueError("by is the calling module's name")
    try:
        return _ring_chat(by=by, what=what, identity=identity, env=env, clock=clock,
                          run=run)
    except config_mod.ConfigError as exc:
        return Ringing("failed", why=f"comms' config can't be read: {exc}")
    except OSError as exc:
        why = hide_session(f"the ring state couldn't be read or written: {exc}")
        log.warning("ring_chat by %s: %s", by, why)
        return Ringing("failed", why=why)


def _ring_chat(*, by: str, what: str, identity: str | None, env, clock, run) -> Ringing:
    from . import config as config_mod

    cfg = config_mod.load(dict(env) if env is not None else None).connector
    if not cfg.ring_chat:
        return Ringing("off", why="ringing is off ([connector] ring_chat = false)")
    identity = identity or cfg.identity
    if identity not in cfg.name_set:
        return Ringing("off", why=f"{identity} isn't a name comms' connector acts for")
    from . import wakes

    route = wakes.route(identity, env=env)
    if route.kind == wakes.HELD:
        return Ringing("failed", why=route.why)
    if route.kind == wakes.WEBHOOK:
        return Ringing("off", why=WEBHOOK_ONLY.format(identity=identity))
    claude = resolve(cfg.claude)
    if claude is None:
        return Ringing("failed", why="the claude command isn't on this machine's PATH")
    child_env, why = ring_env(cfg.account, env)
    if why is not None:
        return Ringing("failed", why=why)
    now = clock()
    doc = view(address_mod.read(name=identity, names=cfg.name_set, env=env))
    if open_wait(doc, now) == 0.0:
        doc = view(address_mod.update(lambda old: aged_closed(old, now), name=identity,
                                      names=cfg.name_set, env=env))
    why = address_ok(doc, identity)
    if why is not None:
        return Ringing("off", why=why)
    wait = open_wait(doc, now)
    if wait is None:
        wait = clock_wait(doc, now)
    if wait > 0:
        return Ringing("too-soon", wait_s=wait)
    got = attempt(identity=identity, names=cfg.name_set, session=doc["session"],
                  text=notice_from(by, what), ids=[], claude=claude, now=now,
                  by=BY_RING_CHAT, env=env, run=run,
                  child_env=child_env, expect=doc)
    if got.changed:
        later = view(address_mod.read(name=identity, names=cfg.name_set, env=env))
        return Ringing("too-soon", wait_s=max(1.0, open_wait(later, now) or 0.0,
                                              clock_wait(later, now)))
    if got.cls != ABORT and got.reason:
        got.reason = shown_reason(got.reason, redaction()[0])
    log_attempt(seq=got.seq, at=now, by=BY_RING_CHAT, session=doc["session"], carried=0,
                counted=0, senders=f"the {by} module", cls=got.cls, reason=got.reason)
    if got.fell_back:                      # once: the kept id is no longer kept
        return _ring_chat(by=by, what=what, identity=identity, env=env, clock=clock,
                          run=run)
    if got.cls == ACCEPTED:
        return Ringing("rung")
    return Ringing("failed", why=f"{got.cls}: {got.reason}" if got.reason else got.cls)


__all__ = ["ABORT", "ACCEPTED", "BY_LINK", "BY_RING_CHAT", "DONE", "OPEN", "REFUSED",
           "REFUSED_CLASS", "RING_BACKOFF_MAX_S", "RING_BACKOFF_S", "RING_BODY_CHARS",
           "RING_CHARS", "RING_GAP_S", "RING_OPEN_MAX_S", "RING_STATES_MAX",
           "RING_TIMEOUT_S", "RING_TRIES", "RINGING_STATES", "ROW_LOGGER", "SEQ_GONE",
           "STOPPED", "UNKNOWN", "WEBHOOK_ONLY",
           "Attempt", "Plan", "Ringing", "abort", "alert_text", "aged_closed", "attempt", "claim", "classify", "close_aged",
           "close_open", "command", "log_attempt", "mark_done", "notice_from",
           "notice_text", "outcome", "plan", "ring_chat", "ring_env", "ring_identity",
           "framed_text", "ringable", "tell_owed", "verified_agent", "view", "write_done"]
