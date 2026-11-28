"""The ring: comms starts a turn in the connector identity's chat, at the address startup
recorded (`address`), when a verified agent's mail reaches the identity's binding. A ring
is one `claude -p --cloud <session>` run that posts comms' framed text into that session.

**Which mail rings.** Mail the link was handed whose author is `verified` and whose tier
is neither `operator` nor `send-only` (`verified_agent`), whatever harness the agent runs
on. The operator's mail, a module's post under a reserved name and every unverified post
wait for `check_messages`, as before.

**The delivery state** lives in the address file beside the address (`address`), and
every change of it is one write under the file's lock:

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
which is how a restart finds a connector that died mid-ring. Counts and the backoff change
only from an accepted or refused outcome.

**The clock.** At most one attempt every `RING_GAP_S`, counted from the start of the last
one that may have run `claude`; after a refused one, `next_ring_at` is that start plus
`RING_GAP_S x 2^fails`, at most `RING_BACKOFF_MAX_S`.

**The text** is comms' frame (`ring_text`): an opening line of comms' own, then each
message as its frame line, its body redacted and indented, and its end line, within
`RING_BODY_CHARS` a body and `RING_CHARS` a ring; or one fixed notice line
(`notice_text`) when `[connector] ring_text` is off or nothing could be carried. Every
line comms writes goes through `envelope.one_line`.

**The command** (`command`) loads nothing of the user's: `--safe-mode`,
`--strict-mcp-config` with no config, `--no-session-persistence` and
`--disable-slash-commands`, run through `moxi.proc.run` from an empty folder, `ring/` in
comms' state folder, with the text on stdin.

`Ringer` is the asyncio task comms' provider starts on the connector's loop. `ring_chat`
is the one-line notice another module rings with (`moxi_comms.api.ring_chat`).
"""

from __future__ import annotations

import asyncio
import calendar
import json
import logging
import shutil
import subprocess
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import envelope
from ..adapters.claude_shim import end_line, frame_line
from ..attribution import TIER_OPERATOR, TIER_SEND_ONLY, VERIFIED
from ..client import DaemonError, DaemonOffline
from ..paths import state_dir
from ..ringing import Ringing
from . import address as address_mod

log = logging.getLogger("comms.connector.ring")

#: Seconds between the starts of two attempts that may have run `claude`.
RING_GAP_S = 60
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
#: What `chat_redact` returns for a text it couldn't scan.
UNSCANNED = "[REDACTED:unscanned]"
#: The folder `claude` runs in, in comms' state folder; it holds nothing.
RING_DIR = "ring"

#: Who opened an attempt.
BY_LINK, BY_RING_CHAT = "link", "ring_chat"
#: Message states.
OPEN, REFUSED, DONE = "open", "refused", "done"
#: Outcome classes, and an abort.
ACCEPTED, REFUSED_CLASS, UNKNOWN, ABORT = "accepted", "refused", "unknown", "abort"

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
    log.info("ring attempt %s: closed as unknown, open past %s s",
             attempt.get("seq"), RING_OPEN_MAX_S)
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
        gap = min(RING_GAP_S * 2 ** doc["fails"], RING_BACKOFF_MAX_S)
        doc["next_ring_at"] = address_mod.stamp(start + gap)
        if (reason and any(w in reason.lower() for w in STALE_WORDS)
                and address_mod.same_session(doc.get("session"), attempt.get("session"))):
            doc["stale"] = {"at": address_mod.stamp(time.time()),
                            "reason": envelope.one_line(reason.splitlines()[0])[:200]}
    doc["last_at"] = at
    doc["attempt"] = None
    return True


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


def write_done(ids: Iterable[str], env=None) -> None:
    """`mark_done` in one write under the lock. A failure is logged."""
    ids = [str(i) for i in ids]
    if not ids:
        return
    try:
        address_mod.update(lambda old: _done(old, ids), env)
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


def ring_text(identity: str, frames: list[str], more: int) -> str:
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
    return shutil.which(setting.strip()) if setting and setting.strip() else \
        shutil.which("claude")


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


def run_claude(claude: str, session: str, text: str, *, env=None):
    """Run the ring's command. Returns what `proc.run` returns; raises what it raises."""
    from moxi import proc

    return proc.run(command(claude, session), timeout_s=RING_TIMEOUT_S, stdin_data=text,
                    cwd=ring_dir(env))


def say(reason: str | None, redact: Callable[[str], str] | None) -> str | None:
    """A refusal's first line as the status row and the log may show it: redacted, or
    left out when redaction can't run."""
    if not reason:
        return None
    first = envelope.one_line(reason.splitlines()[0])[:200]
    if redact is None:
        return "(the reason is left out: secrets can't redact it)"
    try:
        got = redact(first)
    except Exception:  # noqa: BLE001 - no redaction now
        return "(the reason is left out: secrets can't redact it)"
    return None if UNSCANNED in got else got


def form(session: str | None) -> str:
    """The session's form for the log: `session_` or `cse_`, never the id."""
    return (session or "").partition("_")[0] + "_" if session else "none"


# --------------------------------------------------------------------------- one attempt

@dataclass
class Attempt:
    """What one attempt carries and how it ended."""

    seq: int | None = None
    cls: str | None = None
    reason: str | None = None
    at: float | None = None
    changed: bool = False                  # the claim found the file changed


def attempt(*, identity: str, session: str, text: str, ids: list[str], claude: str,
            now: float, by: str = BY_LINK, env=None, run=run_claude,
            cancelled: threading.Event | None = None,
            expect: Mapping | None = None,
            settle: Callable[[str], None] | None = None) -> Attempt:
    """Claim, run, and write the outcome, in this thread. `expect` is what the look read
    from the file (the claim checks it still holds); `settle(cls)` settles the digest
    once the outcome or abort is written. A claim that finds the file changed writes
    nothing and returns `changed`."""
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

    address_mod.update(claim_fn, env)
    if got.changed:
        if settle:
            settle(ABORT)
        return got
    if cancelled is not None and cancelled.is_set():
        return _aborted(got, before, env, settle, "stopped before claude ran")
    try:
        done, error = run(claude, session, text, env=env), None
    except OSError as exc:
        return _aborted(got, before, env, settle, f"the claude command couldn't be "
                                                   f"started: {exc}")
    except BaseException as exc:  # noqa: BLE001 - every other end of the run is unknown
        done, error = None, exc
    got.cls, got.reason = classify(done, error)
    address_mod.update(lambda old: _outcome(old, got, session), env)
    if settle:
        settle(got.cls)
    if isinstance(error, (KeyboardInterrupt, SystemExit)):
        raise error
    return got


def _outcome(old, got: Attempt, session: str):
    doc = view(old)
    if not outcome(doc, got.seq, got.cls, session=session, reason=got.reason):
        log.info("ring attempt %s: its outcome (%s) came after it was closed; nothing "
                 "changes", got.seq, got.cls)
    return doc


def _aborted(got: Attempt, before, env, settle, reason: str) -> Attempt:
    got.cls, got.reason = ABORT, reason
    address_mod.update(lambda old: _abort(old, got.seq, before), env)
    if settle:
        settle(ABORT)
    return got


def _abort(old, seq, before):
    doc = view(old)
    abort(doc, seq, before)
    return doc


def _still(doc: Mapping, identity: str, session: str, ids, now: float,
           expect: Mapping | None) -> bool:
    if address_ok(doc, identity) is not None or doc.get("session") != session:
        return False
    if doc.get("attempt") or clock_wait(doc, now) > 0:
        return False
    if expect is not None and (expect.get("changed_at") != doc.get("changed_at")
                               or expect.get("at") != doc.get("at")):
        return False
    return all(ringable_state(doc, mid) for mid in ids)


# --------------------------------------------------------------------------- the ringer

class Ringer:
    """The ringer: one asyncio task on the connector's loop, owned by `tools` (its
    `waiting`, `_opening` and `consumed`), ringing `identity`'s chat for the link's
    mail. `redaction` is comms' `mail.redaction`; `run` the command's runner; `clock`
    the wall clock; `which` resolves the claude command."""

    def __init__(self, tools, *, identity: str, text: bool = True, claude: str = "",
                 env=None, clock: Callable[[], float] = time.time, run=run_claude,
                 redaction: Callable | None = None,
                 resolver: Callable[[str | None], str | None] = resolve):
        from . import mail as mail_mod

        self.tools = tools
        self.link = tools.link
        self.identity = identity
        self.text = text
        self.claude_setting = claude
        self.env = env
        self.clock = clock
        self.run = run
        self.redaction = redaction or mail_mod.redaction
        self.resolver = resolver
        self.task: asyncio.Task | None = None
        self.cancelled = threading.Event()
        self._kick: asyncio.Event | None = None
        #: The claude path held after it couldn't be started: (path, until, why).
        self.held: tuple[str, float, str] | None = None
        self.missing = False
        #: The last attempt's end: an `Attempt`, or None before the first.
        self.last: Attempt | None = None

    # ---------------------------------------------------------------- lifecycle
    def start(self) -> None:
        self._kick = asyncio.Event()
        self.cancelled.clear()
        self.task = asyncio.get_running_loop().create_task(self._loop(),
                                                           name="comms-ringer")

    async def stop(self) -> None:
        self.cancelled.set()
        if self.task is not None:
            self.task.cancel()
            try:
                await self.task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self.task = None

    def kick(self) -> None:
        """Look again now: the last running send_and_wait ended."""
        if self._kick is not None:
            self._kick.set()

    async def _loop(self) -> None:
        while not self.cancelled.is_set():
            event = self.link.waiter()
            self._kick.clear()
            try:
                try:
                    delay = await self.once()
                except asyncio.CancelledError:
                    raise
                except Exception:  # noqa: BLE001 - the ring never stops the connector
                    log.exception("the ringer's look failed; it looks again in %s s",
                                  RING_GAP_S)
                    delay = float(RING_GAP_S)
                if delay == 0:
                    continue
                waits = [asyncio.ensure_future(event.wait()),
                         asyncio.ensure_future(self._kick.wait())]
                try:
                    await asyncio.wait(waits, timeout=delay,
                                       return_when=asyncio.FIRST_COMPLETED)
                finally:
                    for w in waits:
                        w.cancel()
            finally:
                self.link.forget(event)

    # ---------------------------------------------------------------- one look
    async def once(self) -> float | None:
        """One pass of the steps: look, pick and open, then the attempt. Returns the
        seconds until the next look is due (None: only at the next wake; 0: now)."""
        now = self.clock()
        claude = self.resolver(self.claude_setting)
        self.missing = claude is None
        if claude is None:
            return None
        if self.held is not None:
            path, until, _why = self.held
            if path == claude and now < until:
                return until - now
            self.held = None
        doc = await asyncio.to_thread(self.look, now)
        if address_ok(doc, self.identity) is not None:
            return None
        wait = open_wait(doc, now)
        if wait is not None:
            return wait + 1
        wait = clock_wait(doc, now)
        if wait > 0:
            return wait
        if self.tools.waiting or not ringable(self.link.pending(), doc):
            return None
        async with self.tools._opening:
            if self.tools.waiting:
                return None
            picked = ringable(self.link.pending(), doc)
            if not picked:
                return None
            chat_redact, _why = self.redaction()
            the_plan = (await asyncio.to_thread(plan, picked, chat_redact) if self.text
                        else Plan(counted=[str(p["message_id"]) for p in picked]))
            digest, kept = None, []
            if the_plan.frames:
                try:
                    answer = await asyncio.to_thread(self.link.open_digest,
                                                     list(the_plan.frames))
                except (DaemonError, DaemonOffline) as exc:
                    log.warning("the ring's digest couldn't be opened: %s", exc)
                    return None
                digest = answer.get("digest")
                got = {str(i) for i in answer.get("ids") or ()}
                kept = [mid for mid in the_plan.frames if mid in got]
        counted = the_plan.counted
        if not kept and not counted:
            await asyncio.to_thread(self._settle, digest, ABORT)
            return None
        frames_ids = kept
        if kept:
            text = ring_text(_identity(self.identity, chat_redact), [
                the_plan.frames[m] for m in kept], len(counted))
        else:
            by_id = {str(p["message_id"]): p for p in picked}
            text = notice_text(_identity(self.identity, chat_redact),
                               [by_id[m] for m in counted], chat_redact)
        ids = [*frames_ids, *counted]
        loop = asyncio.get_running_loop()

        def settle(cls: str) -> None:
            self._settle(digest, cls)
            if cls == ACCEPTED and digest is not None:
                loop.call_soon_threadsafe(self._consumed, list(kept))

        result = await asyncio.shield(asyncio.to_thread(
            attempt, identity=self.identity, session=doc["session"], text=text, ids=ids,
            claude=claude, now=now, env=self.env, run=self.run, cancelled=self.cancelled,
            expect=doc, settle=settle))
        if result.changed:
            return 0
        self._record(result, ids, picked, chat_redact, doc["session"], len(kept),
                     len(counted), claude)
        return 0

    def look(self, now: float) -> dict:
        """The file, read, with an attempt open past its age closed first (one write)."""
        doc = address_mod.read(self.env)
        if doc is not None and open_wait(view(doc), now) == 0.0:
            doc = address_mod.update(lambda old: _closed(old, now), self.env)
        return view(doc)

    def _settle(self, digest, cls: str) -> None:
        if digest is None:
            return
        try:
            self.link.settle(digest, handled=cls == ACCEPTED)
        except (DaemonError, DaemonOffline) as exc:
            log.warning("the ring's digest %s couldn't be settled (%s); its messages "
                        "wait again", digest, exc)

    def _consumed(self, ids) -> None:
        from .tools import SHOWN_MAX

        for mid in ids:
            self.tools.consumed[mid] = None
        while len(self.tools.consumed) > SHOWN_MAX:
            self.tools.consumed.popitem(last=False)

    def _record(self, result: Attempt, ids, picked, redact, session, below, more,
                claude) -> None:
        result.reason = say(result.reason, redact) if result.cls != ABORT else result.reason
        self.last = result
        if result.cls == ABORT and "couldn't be started" in (result.reason or ""):
            self.held = (claude, self.clock() + RING_GAP_S, result.reason)
        names = sorted({str((p.get("author") or {}).get("name") or "") for p in picked
                        if str(p["message_id"]) in ids})
        log.info("ring attempt %s at %s to a %s session: %d carried, %d counted, from %s: "
                 "%s%s", result.seq, address_mod.stamp(result.at or 0), form(session),
                 below, more, ", ".join(n for n in names) if redact else f"{len(names)} "
                 "senders", result.cls, f" ({result.reason})" if result.reason else "")

    # ---------------------------------------------------------------- status
    def status_rows(self) -> list[tuple[str, str, str]]:
        if self.missing:
            return [("ring", "warn", "the claude command isn't on this machine's PATH; "
                     "set [connector] claude to its path, mail waits for check_messages")]
        if self.held is not None and self.clock() < self.held[1]:
            return [("ring", "warn", self.held[2])]
        last = self.last
        if last is None or last.cls is None:
            return [("ring", "ok", "on; no ring since the connector started")]
        when = address_mod.stamp(last.at or 0)
        text = f"last attempt {when}: {last.cls}" + (
            f" ({last.reason})" if last.reason else "")
        return [("ring", "ok" if last.cls == ACCEPTED else "warn", text)]


def _closed(old, now):
    doc = view(old)
    close_aged(doc, now)
    return doc


def _identity(identity: str, redact) -> str:
    if redact is None:
        return identity
    try:
        return _redacted(redact, identity) or identity
    except Exception:  # noqa: BLE001
        return identity


def close_open(env=None, clock: Callable[[], float] = time.time) -> None:
    """Close an attempt open past its age, if the file holds one: the provider's look at
    start."""
    doc = address_mod.read(env)
    if doc is not None and open_wait(view(doc), clock()) == 0.0:
        address_mod.update(lambda old: _closed(old, clock()), env)


# --------------------------------------------------------------------------- ring_chat

def ring_chat(*, by: str, what: str, identity: str | None = None, env=None,
              clock: Callable[[], float] = time.time, run=run_claude) -> Ringing:
    """Ring the connector identity's chat with one line of `by`'s fixed words, `what`:
    the same address, setting, gap and backoff as the link's rings, no message carried.
    Runs `claude` in this process and waits for it."""
    from .. import config as config_mod

    if not isinstance(what, str) or len(what) > WHAT_CHARS or envelope.BREAK.search(what):
        raise ValueError(f"what is at most {WHAT_CHARS} characters on one line")
    if not isinstance(by, str) or not by or envelope.BREAK.search(by):
        raise ValueError("by is the calling module's name")
    cfg = config_mod.load(dict(env) if env is not None else None).connector
    if not cfg.ring_chat:
        return Ringing("off", why="ringing is off ([connector] ring_chat = false)")
    identity = identity or cfg.identity
    claude = resolve(cfg.claude)
    if claude is None:
        return Ringing("failed", why="the claude command isn't on this machine's PATH")
    now = clock()
    doc = view(address_mod.read(env))
    if open_wait(doc, now) == 0.0:
        doc = view(address_mod.update(lambda old: _closed(old, now), env))
    why = address_ok(doc, identity)
    if why is not None:
        return Ringing("off", why=why)
    wait = open_wait(doc, now)
    if wait is None:
        wait = clock_wait(doc, now)
    if wait > 0:
        return Ringing("too-soon", wait_s=wait)
    got = attempt(identity=identity, session=doc["session"], text=notice_from(by, what),
                  ids=[], claude=claude, now=now, by=BY_RING_CHAT, env=env, run=run,
                  expect=doc)
    if got.changed:
        later = view(address_mod.read(env))
        return Ringing("too-soon", wait_s=max(1.0, open_wait(later, now) or 0.0,
                                              clock_wait(later, now)))
    log.info("ring attempt %s at %s by %s through ring_chat to a %s session: %s%s",
             got.seq, address_mod.stamp(now), by, form(doc["session"]), got.cls,
             f" ({got.reason})" if got.reason else "")
    if got.cls == ACCEPTED:
        return Ringing("rung")
    return Ringing("failed", why=f"{got.cls}: {got.reason}" if got.reason else got.cls)


__all__ = ["ABORT", "ACCEPTED", "BY_LINK", "BY_RING_CHAT", "DONE", "OPEN", "REFUSED",
           "REFUSED_CLASS", "RING_BACKOFF_MAX_S", "RING_BODY_CHARS", "RING_CHARS",
           "RING_GAP_S", "RING_OPEN_MAX_S", "RING_STATES_MAX", "RING_TIMEOUT_S",
           "RING_TRIES", "UNKNOWN", "Attempt", "Plan", "Ringer", "Ringing", "abort",
           "attempt", "claim", "classify", "close_aged", "close_open", "command",
           "mark_done", "notice_from", "notice_text", "outcome", "plan", "ring_chat",
           "ring_text", "ringable", "verified_agent", "view", "write_done"]
