"""A chat recall: a recall for a chat in the Claude apps, started and collected by the
connector's `recall` tool (`moxi_memory.connector.recall`). memory starts no session for
it: each one is the launcher's `chat-recall` child preset, launched for the tool with
`launch_child` and its checked report read back with `wait_report` (the launcher's
interface 5, which reads it through turns).

**Its key.** A chat recall is kept under the session key `chat-<conversation>` (`key`),
`<conversation>` being the label the chat makes up once per conversation
(`CONVERSATION`). The server can't tell two chats apart, so two chats share pieces only
when both make up the same label.

**The conversation's state file** (`subconscious/chat/<conversation>.json`, written under
the key's lock): each launch still running, with its call's number, the words it recalls
for, when it started and its child's session id (`launches`); each report read back and
not yet handed (`reports`); when each launch started (`started`); each piece handed, with
when; each piece dropped, with when; each line handed, with when; the number of the last
call that carried words (`last_call`), and each such call's number and when. Entries older than
`STATE_KEEP_S` are dropped when it is written, never the last call's number. Pieces being
handed by an open call are held in this process's memory only (`_held`), so a connector
restart frees them.

**Collecting (`collect`).** In one hold of the key's lock, which fixes the call's
instant: each running launch's report is read with no wait (`wait_report`, timeout 0); a
passed one is kept in `reports`, a launch that answered nothing found, failed or is gone
is forgotten, and one still pending stays. Then every report that is not `NOTHING`, not
handed, not held by another open call, and back less than
`recall.chat.drop_after_s` ago (an older one is recorded dropped and never handed),
oldest first, at most `PIECES_MAX` of them (the rest wait). Each piece's lines that equal
a line handed in the conversation within `HANDED_LINES_S` are cut
(`recall_brief.split_recalled`'s exact-line rule); a piece left empty is recorded handed
and not returned. A piece is stale when its launch's call number is below the last call
number written before this call's instant: a later call carried new words before this
one. Then, for a call with words, the next call number is written on the state file,
whatever happens after, so this call's own words never make a piece it hands stale.
`settle` marks the pieces of an answer the connector wrote handed, with their lines; an
answer not written frees them for the next call. With no launcher, running launches stay
as they are.

**Whether a chat recall can start (`why_not`).** The checks of `START_CHECKS`, in order,
the first that fails giving the reason: `recall.chat.enabled` is on (`off`), and
the launcher offers interface 5 (`no-launcher`). A new check joins the list as one entry.
What the launcher refuses at the launch itself (the preset, its harness, its places) is
the start's `refused`.

**Its start (`start`).** Under the start lock (`subconscious/chat/start.lock`, the core's
lock helper), the launches running over every conversation are counted, and the
conversation's own; at `CHATS_RUNNING_MAX`, or at `recall.chat.running_max` for the
conversation, it is `busy`. A launch counts while its state file holds it, unless the
launcher answers that its child's session no longer runs (`alive`, False): a
conversation no call collects again keeps its launches on its state file, and those
whose children ended stop counting. A launch with no session id, an answer of None (no
launch holds the id), a launcher without `alive` and an ask that fails (the launcher's
`Busy` among them) each count the launch. Otherwise the `chat-recall` child is launched in the chat
recall's folder with `chat_text` (the words, then the context the chat passed) as its
context, and the launch is written on the state file before the start lock is let go. A
launch the launcher refuses, or ends at once, is `refused` with the launcher's reason.
Past the call's deadline at any lock it is `busy`. The start lock is always taken before
the key's.

Standard library at import; the core and the launcher are reached at use.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from . import recalls

log = logging.getLogger("moxi.memory.recall_chat")

#: A conversation's label.
CONVERSATION = re.compile(r"[a-z0-9][a-z0-9-]{7,39}")
#: The prefix of a chat recall's session key.
KEY_PREFIX = "chat-"
#: The child preset a chat recall launches (memory's `presets.toml`).
PRESET = "chat-recall"
#: The most chat recalls running at once over every conversation.
CHATS_RUNNING_MAX = 4
#: The most pieces one call hands over.
PIECES_MAX = 20
#: How long a handed line is cut from later pieces, in seconds.
HANDED_LINES_S = 6 * 3600
#: How long the state file keeps an entry, in seconds.
STATE_KEEP_S = 86400
#: The chat recall's folder, in the recall folder (`moxi_memory.recalls`).
CHAT_DIR = "chat"
#: The start lock's file name, in the chat recall's folder.
START_LOCK = "start.lock"
#: How a piece names the words it answers, in characters.
FOR_WORDS_CHARS = 80
#: The report that found nothing, which no piece hands over.
NOTHING = "NOTHING"

#: Why no chat recall started (`skipped`), beside the checks' own.
NO_WORDS = "no-words"
NO_KEYWORD = "no-keyword"
OFF = "off"
BUSY = "busy"
NO_LAUNCHER = "no-launcher"
REFUSED = "refused"

#: The report outcomes `wait_report` answers that end a launch with no piece.
_ENDED = ("nothing-found", "failed", "child-gone")
_PASSED = "passed"
_PENDING = "pending"

#: How the context the chat passed follows its words in the child's text.
CONTEXT_LINE = "What the conversation is about, as the assistant put it:"


def key(conversation: str) -> str:
    """The session key a conversation's recalls are kept under."""
    if not CONVERSATION.fullmatch(conversation or ""):
        raise ValueError(f"{conversation!r} is not a conversation label")
    return KEY_PREFIX + conversation


def conversation_of(session_key: str) -> str | None:
    """The conversation a chat recall's key names, or None for any other key."""
    if not str(session_key).startswith(KEY_PREFIX):
        return None
    rest = str(session_key)[len(KEY_PREFIX):]
    return rest if CONVERSATION.fullmatch(rest) else None


def chat_dir(env: Mapping[str, str] | None = None):
    """The chat recall's folder: the children's working folder, the state files and the
    start lock."""
    return recalls.recall_dir(env) / CHAT_DIR


def _left(deadline: float | None) -> float | None:
    return None if deadline is None else max(deadline - time.monotonic(), 0.0)


def chat_text(words: str, context: str) -> str:
    """The context a chat recall's child is given: the user's words, then the context
    the chat passed, when it passed one."""
    words, context = (words or "").strip(), (context or "").strip()
    return f"{words}\n\n{CONTEXT_LINE}\n{context}" if context else words


# -- the state file -----------------------------------------------------------------------

#: The state's parts that map an id to when.
_WHEN_PARTS = ("calls", "pieces", "dropped", "lines", "started")
#: The state's parts that map a launch's request id to what is known of it.
_LAUNCH_PARTS = ("launches", "reports")


def _state_path(conversation: str):
    key(conversation)
    return chat_dir() / f"{conversation}.json"


def _launch_entry(value: object) -> dict | None:
    if not isinstance(value, dict) or not isinstance(value.get("at"), (int, float)):
        return None
    call = value.get("call")
    entry = {"at": float(value["at"]), "call": call if isinstance(call, int) else None,
             "head": str(value.get("head") or "")}
    for name in ("text", "session"):
        if isinstance(value.get(name), str):
            entry[name] = value[name]
    return entry


def read_state(conversation: str) -> dict:
    """The conversation's state, with every part present."""
    try:
        raw = json.loads(_state_path(conversation).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    raw = raw if isinstance(raw, dict) else {}
    out: dict = {"last_call": 0, **{p: {} for p in (*_WHEN_PARTS, *_LAUNCH_PARTS)}}
    last = raw.get("last_call")
    out["last_call"] = last if isinstance(last, int) and last >= 0 else 0
    for part in _WHEN_PARTS:
        found = raw.get(part)
        if isinstance(found, dict):
            out[part] = {str(k): float(v) for k, v in found.items()
                         if isinstance(v, (int, float))}
    for part in _LAUNCH_PARTS:
        found = raw.get(part)
        if isinstance(found, dict):
            out[part] = {str(k): e for k, v in found.items()
                         if (e := _launch_entry(v)) is not None}
    return out


def write_state(conversation: str, state: dict, *, now: float | None = None) -> None:
    """Write the conversation's state, its entries older than `STATE_KEEP_S` dropped
    (never `last_call`). The caller holds the key's lock."""
    from moxi import files

    now = time.time() if now is None else now
    kept: dict = {"last_call": int(state.get("last_call") or 0)}
    for part in _WHEN_PARTS:
        kept[part] = {k: v for k, v in (state.get(part) or {}).items()
                      if now - float(v) < STATE_KEEP_S}
    for part in _LAUNCH_PARTS:
        kept[part] = {k: v for k, v in (state.get(part) or {}).items()
                      if now - float(v["at"]) < STATE_KEEP_S}
    files.private_dir(chat_dir())
    files.atomic_write(_state_path(conversation), json.dumps(kept, indent=1) + "\n")


def handed_lines(state: dict, *, now: float) -> list[str]:
    """The lines handed in the conversation within `HANDED_LINES_S`, oldest first."""
    lines = sorted((at, line) for line, at in state["lines"].items()
                   if now - at < HANDED_LINES_S)
    return [line for _, line in lines]


def _conversations() -> list[str]:
    """Every conversation with a state file."""
    try:
        names = [p.stem for p in chat_dir().glob("*.json")]
    except OSError:
        return []
    return [n for n in names if CONVERSATION.fullmatch(n)]


# -- collecting ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Piece:
    """One report, as a call hands it over."""

    id: str
    for_words: str
    age_s: float
    stale: bool
    text: str
    lines: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        return {"id": self.id, "for_words": self.for_words, "age_s": round(self.age_s, 1),
                "stale": self.stale, "text": self.text}


@dataclass
class Collected:
    """What a call collected: its pieces, the number it gave its words (None for a call
    with none, or one that got no hold), how many pieces wait for a later call, and
    notes for anything held back."""

    pieces: list[Piece] = field(default_factory=list)
    call: int | None = None
    waiting: int = 0
    notes: list[str] = field(default_factory=list)
    held: bool = True


_held: dict[str, set[str]] = {}
_held_guard = threading.Lock()


def _hold(conversation: str, ids: list[str]) -> None:
    with _held_guard:
        _held.setdefault(conversation, set()).update(ids)


def release(conversation: str, ids) -> None:
    """Free `ids`, held by an open call, for the next call."""
    with _held_guard:
        _held.get(conversation, set()).difference_update(ids)


def _held_now(conversation: str) -> frozenset[str]:
    with _held_guard:
        return frozenset(_held.get(conversation, ()))


def _read_reports(state: dict, launcher: Any, *, now: float,
                  env: Mapping[str, str] | None) -> None:
    """Read each running launch's report with no wait, into `state`: a passed one moves
    to `reports`, an ended one is forgotten, a pending one stays."""
    for request_id, entry in list(state["launches"].items()):
        try:
            got = launcher.wait_report(request_id, timeout_s=0, env=env)
        except Exception as exc:  # noqa: BLE001 -- a launch the launcher can't answer for
            if isinstance(exc, getattr(launcher, "Refusal", ())):
                log.info("chat.report-refused launch=%s: %s", request_id, exc)
                del state["launches"][request_id]
            else:
                log.warning("chat.report-unreadable launch=%s: %s", request_id, exc)
            continue
        outcome = str(getattr(got, "outcome", "") or "")
        if outcome == _PENDING:
            continue
        del state["launches"][request_id]
        if outcome == _PASSED and isinstance(getattr(got, "text", None), str):
            state["reports"][request_id] = {**entry, "at": now, "text": got.text}
        else:
            log.info("chat.report-ended launch=%s outcome=%s reason=%s", request_id,
                     outcome, getattr(got, "reason", None))


def collect(conversation: str, *, has_words: bool, drop_after_s: float,
            deadline: float | None = None, now: float | None = None,
            launcher: Any = None, env: Mapping[str, str] | None = None) -> Collected:
    """Collect the conversation's pieces, and number the call's words when it has any.
    See the module's docstring. `launcher` is the launcher's interface 5 (None: running
    launches stay as they are). A hold of the key's lock not got by `deadline` collects
    nothing (`held` False) and gives the words no number."""
    from moxi import files

    from .recall_brief import split_recalled

    now = time.time() if now is None else now
    try:
        with recalls.session_lock(key(conversation), timeout_s=_left(deadline)):
            state = read_state(conversation)
            if launcher is not None:
                _read_reports(state, launcher, now=now, env=env)
            last = state["last_call"]
            held = _held_now(conversation)
            handed = set(handed_lines(state, now=now))
            found: list[tuple[float, Piece]] = []
            for piece_id, entry in list(state["reports"].items()):
                if piece_id in held:
                    continue
                at = float(entry["at"])
                body = str(entry.get("text") or "").strip()
                kept, _cut = split_recalled(body, handed) if body != NOTHING else ("", [])
                kept = kept.strip()
                if not kept:
                    state["pieces"][piece_id] = now
                    del state["reports"][piece_id]
                    continue
                if now - at >= drop_after_s:
                    state["dropped"][piece_id] = now
                    del state["reports"][piece_id]
                    continue
                call = entry.get("call")
                found.append((at, Piece(
                    piece_id, str(entry.get("head") or "")[:FOR_WORDS_CHARS],
                    max(now - at, 0.0), isinstance(call, int) and call < last, kept,
                    tuple(t.strip() for t in kept.splitlines() if t.strip()))))
            found.sort(key=lambda item: item[0])
            pieces = [piece for _, piece in found[:PIECES_MAX]]
            number = None
            if has_words:
                number = last + 1
                state["last_call"] = number
                state["calls"][str(number)] = now
            write_state(conversation, state, now=now)
            _hold(conversation, [p.id for p in pieces])
    except files.LockTimeout:
        return Collected(notes=["the conversation was busy, so nothing was collected; "
                                "the pieces wait for the next call"], held=False)
    waiting = len(found) - len(pieces)
    notes = [f"{waiting} more pieces wait for the next call"] if waiting else []
    return Collected(pieces, number, waiting, notes)


def settle(conversation: str, pieces, *, written: bool, now: float | None = None,
           timeout_s: float | None = None) -> None:
    """Settle a call's `pieces` once its answer is written or not: written, each is
    marked handed with its lines and leaves `reports`; not, they wait for the next call.
    Frees them either way."""
    ids = [p.id for p in pieces]
    try:
        if written and pieces:
            now = time.time() if now is None else now
            with recalls.session_lock(key(conversation), timeout_s=timeout_s):
                state = read_state(conversation)
                for piece in pieces:
                    state["pieces"][piece.id] = now
                    state["reports"].pop(piece.id, None)
                    for line in piece.lines:
                        state["lines"][line] = now
                write_state(conversation, state, now=now)
    finally:
        release(conversation, ids)


# -- whether a chat recall can start ------------------------------------------------------

@dataclass(frozen=True)
class Skip:
    """Why no chat recall starts: `reason`, with `detail` for the notes."""

    reason: str
    detail: str = ""


@dataclass
class Context:
    """What the start checks read: memory's settings, and what earlier checks found (the
    launcher at interface 5)."""

    settings: Mapping[str, object]
    env: Mapping[str, str] | None = None
    launcher: Any = None


def check_enabled(ctx: Context) -> Skip | None:
    if not ctx.settings["recall.chat.enabled"]:
        return Skip(OFF, "the chat recall is off: moxi config set memory "
                         "recall.chat.enabled true turns it on")
    return None


def check_launcher(ctx: Context) -> Skip | None:
    from . import links

    link = links.launcher_child()
    if not link.ready:
        return Skip(NO_LAUNCHER, link.reason or "the launcher doesn't offer interface 5")
    ctx.launcher = link.api
    return None


#: The checks a chat recall's start passes, in order; the first that fails is the reason.
START_CHECKS: tuple[Callable[[Context], Skip | None], ...] = (check_enabled, check_launcher)


def checked(settings: Mapping[str, object], *, env: Mapping[str, str] | None = None,
            checks=START_CHECKS) -> tuple[Skip | None, Context]:
    """The checks run in order to the first that fails: (why no chat recall can start
    now, or None when one can; what the checks found)."""
    ctx = Context(settings, env)
    for check in checks:
        found = check(ctx)
        if found is not None:
            return found, ctx
    return None, ctx


def why_not(settings: Mapping[str, object], *, env: Mapping[str, str] | None = None,
            checks=START_CHECKS) -> Skip | None:
    """Why no chat recall can start now, or None when one can."""
    return checked(settings, env=env, checks=checks)[0]


# -- the start ----------------------------------------------------------------------------

def _runs(entry: Mapping[str, object], alive: Callable[[str], bool | None] | None) -> bool:
    """Whether a launch on a state file counts as running: unless `alive`, the
    launcher's answer for its child's session id, is False. See the module's
    docstring."""
    session_id = entry.get("session")
    if alive is None or not isinstance(session_id, str) or not session_id:
        return True
    try:
        return alive(session_id) is not False
    except Exception:  # noqa: BLE001 -- an ask that fails leaves the launch counted
        log.warning("chat.alive-unreadable session=%s", session_id, exc_info=True)
        return True


def alive_of(launcher: Any) -> Callable[[str], bool | None] | None:
    """The launcher's `alive(session_id)`, or None for no launcher or one without it."""
    found = getattr(launcher, "alive", None) if launcher is not None else None
    return found if callable(found) else None


def running(session_key: str, *, alive: Callable[[str], bool | None] | None = None) -> int:
    """How many chat recalls of the conversation `session_key` names run now: those its
    state file holds, less those `alive` (the launcher's) says ended."""
    conversation = conversation_of(session_key)
    if not conversation:
        return 0
    return sum(1 for entry in read_state(conversation)["launches"].values()
               if _runs(entry, alive))


def running_chats(*, alive: Callable[[str], bool | None] | None = None) -> int:
    """How many chat recalls run now over every conversation, counted as `running`
    counts them."""
    return sum(running(KEY_PREFIX + c, alive=alive) for c in _conversations())


def started_since(at: float) -> int:
    """How many chat recalls, over every conversation, were launched since `at`."""
    return sum(1 for c in _conversations()
               for when in read_state(c)["started"].values() if when >= at)


_start_gate = threading.Lock()


@contextmanager
def start_lock(deadline: float | None = None) -> Iterator[None]:
    """Hold the start lock for the block: this process's threads queue for it first,
    then the file lock holds it across processes. Past `deadline`,
    `moxi.files.LockTimeout`."""
    from moxi import files

    files.private_dir(chat_dir())
    path = chat_dir() / START_LOCK
    if deadline is None:
        _start_gate.acquire()
    else:
        # a timed acquire can return a little before its timeout on Windows
        while not _start_gate.acquire(timeout=max(0.0, deadline - time.monotonic())):
            if time.monotonic() >= deadline:
                raise files.LockTimeout(path, os.getpid())
    try:
        with files.lock(path, timeout_s=_left(deadline)):
            yield
    finally:
        _start_gate.release()


def _launch(launcher: Any, text: str, env: Mapping[str, str] | None) -> tuple[Any, Skip | None]:
    """Launch the chat-recall child: (its result, None), or (None, `refused`)."""
    try:
        result = launcher.launch_child(PRESET, text=text, cwd=str(chat_dir()), env=env)
    except Exception as exc:  # noqa: BLE001 -- a refusal or a broken launch starts nothing
        problem = getattr(exc, "problem", None) or str(exc) or type(exc).__name__
        return None, Skip(REFUSED, f"the launcher refused the chat recall: {problem}")
    end = getattr(result, "end", None)
    if end:
        reason = getattr(result, "reason", None)
        return None, Skip(REFUSED, f"the chat recall's launch ended at once, {end}"
                                   f"{f': {reason}' if reason else ''}")
    return result, None


def start(conversation: str, words: str, context: str, *, call: int,
          settings: Mapping[str, object], deadline: float | None = None,
          launcher: Any = None, env: Mapping[str, str] | None = None,
          now: float | None = None) -> tuple[dict | None, Skip | None]:
    """Launch a chat recall for `words` under the start lock: (its record, with the
    launch's request id as `recall`, None), or (None, why not): `busy` at a cap or past
    `deadline`, `refused` for what the launcher refused."""
    from moxi import files

    session_key = key(conversation)
    most = int(settings["recall.chat.running_max"])
    alive = alive_of(launcher)
    try:
        with start_lock(deadline):
            if running_chats(alive=alive) >= CHATS_RUNNING_MAX:
                return None, Skip(BUSY, f"{CHATS_RUNNING_MAX} chat recalls already run")
            if running(session_key, alive=alive) >= most:
                return None, Skip(BUSY, f"{most} recalls of this conversation already "
                                        "run")
            files.private_dir(chat_dir())
            result, skip = _launch(launcher, chat_text(words, context), env)
            if skip is not None:
                return None, skip
            request_id = str(result.request_id)
            at = time.time() if now is None else now
            entry = {"at": at, "call": call, "head": words.strip()[:FOR_WORDS_CHARS]}
            session_id = getattr(result, "session_id", None)
            if isinstance(session_id, str) and session_id:
                entry["session"] = session_id
            with recalls.session_lock(session_key, timeout_s=_left(deadline)):
                state = read_state(conversation)
                state["launches"][request_id] = entry
                state["started"][request_id] = at
                write_state(conversation, state, now=at)
    except files.LockTimeout:
        return None, Skip(BUSY, "another call held the start past this call's budget")
    return {"recall": request_id, "invocation": getattr(result, "invocation", None)}, None


__all__ = ["CONVERSATION", "KEY_PREFIX", "PRESET", "CHATS_RUNNING_MAX", "PIECES_MAX",
           "HANDED_LINES_S", "STATE_KEEP_S", "CHAT_DIR", "START_LOCK", "FOR_WORDS_CHARS",
           "NOTHING", "NO_WORDS", "NO_KEYWORD", "OFF", "BUSY", "NO_LAUNCHER", "REFUSED",
           "CONTEXT_LINE", "key", "conversation_of", "chat_dir", "chat_text", "read_state",
           "write_state", "handed_lines", "Piece", "Collected", "release", "collect",
           "settle", "Skip", "Context", "check_enabled", "check_launcher", "START_CHECKS",
           "checked", "why_not", "alive_of", "running", "running_chats", "started_since",
           "start_lock", "start"]
