"""The values turns hands back: facts, agents, delivery and command results, and the
notifications a watch carries.

A value a method answers with is a frozen dataclass with a `kind`, a `to_wire()` and a
`from_wire()`, so the endpoint writes it on the socket and the client reads it back as the
same value. A notification is a frozen dataclass with its JSON-RPC method name (`METHOD`),
a `to_params()` and `from_notification()`. A value inside another value (a delivery's
`{id, ref}`, the open turn, a subagent, the shells a command stopped) is written as a plain
object with no `kind`. The contract, `contracts/socket-protocol.md`, spells each one.
Callers reach them as `moxi_turns.<Name>`.

This module imports nothing beyond the standard library's `dataclasses`, so a hook process
can read a value without paying for the core.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, ClassVar

#: What a session offers, as its hello's `capabilities` lists them. `session`, `facts`,
#: `watch` and `wait` are always there and carry no capability. `guards`: the session runs
#: the guard list at its tool calls. `after-tool`: an `after-tool` row's text reaches the
#: model after the tool. `usage`: the session reports usage (Claude's readings, Codex's
#: limits). `mcp-token`: the Codex host's `mcp.reload`. `environ`: the `environ` method.
#: `reply-text`: listener events can carry the main loop's visible assistant text.
#: `fork`: the `fork` method, a fork of the session's main loop. `keep`: the `keep` option
#: of `deliver`, `fork` and `fork.continue`, and the `ack` method. `stale-agents`: the
#: endpoint judges which `waiting` subagents are stale, and every reader of its agent list
#: (`agents`, `facts.agents`, the busy checks) reads them `idle`. `put-in`: the
#: `put_in` and `shown` methods of a terminal host.
CAPABILITIES = (
    # keep-sorted start
    "after-tool",
    "agents",
    "cancel",
    "chat",
    "clear",
    "compact",
    "deliver",
    "environ",
    "exit",
    "fork",
    "guards",
    "interaction-guards",
    "interactions",
    "keep",
    "mcp-token",
    "only-if-idle",
    "options",
    "put-in",
    "reply-text",
    "shells",
    "sound",
    "stale-agents",
    "steer",
    "stop-handler",
    "stop-shells",
    "turn-end",
    "usage",
    # keep-sorted end
)

#: What `put_in` answers (`PutIn.state`): the text went in, the session could take one
#: (asked with no text), or it was refused.
PUT_IN_STATES = ("taken", "can", "refused")
#: What `shown` answers (`Shown.state`).
SHOWN_STATES = ("shown", "refused", "not-yet", "never-had-it")
#: Why a terminal host refused a text (`PutIn.code`, `Shown.code`): a turn runs, the
#: terminal shows no session yet, which session is not certain, the tool said no (its
#: own words are the reason), the tool or its client doesn't answer now, or the ref has
#: ended.
PUT_IN_CODES = ("turn-runs", "no-session", "which-session", "tool-refused", "no-answer",
                "ref-ended")
#: How many sessions a terminal host's terminal holds open (`PutIn.sessions`), said by
#: `put_in` with no text: one, more than one, or the host can't tell.
PUT_IN_SESSIONS = ("one", "several", "unknown")

#: The most names one `environ` call may ask.
ENV_MAX_NAMES = 64

#: The deadline over one settle of a Codex host's MCP servers (`mcp.reload`, and at each
#: ready), in seconds. An `mcp.reload` answers within it, or within twice it when the call
#: waits behind a settle already past its first read.
MCP_SETTLE_S = 10.0

#: How a turn ended (`Ended.outcome`, `TurnEnded.outcome`).
OUTCOMES = ("answer", "aborted", "error", "refusal")

#: Why the endpoint refused a delivery (`Refused.reason` on a delivery). `idle` is a
#: steer's alone: no turn runs to take the text. `loading`: a Codex host has no accepted
#: load. `dropped`: another plugin's hook dropped the prompt. `unsupported`: the harness
#: turned it down after the endpoint offered it. `no-sound`: the delivery carries a sound
#: file and the session took none when it was handed over (a Codex session whose model
#: changed while it waited). `sound-gone`: the sound file could no longer be read when
#: the delivery was handed over. The library adds one reason of its own,
#: `REFUSED_GONE`, which no endpoint sends as a value.
DELIVERY_REFUSALS = ("busy-turn", "stale-turn", "draft", "busy-agents", "idle", "loading",
                     "dropped", "unsupported", "no-sound", "sound-gone")

#: Why the endpoint refused a session command (`Refused.reason` on a command): the
#: delivery reasons it shares, and a command's own: `not-allowed` (no consent),
#: `in-flight` (one already runs), `rate` (one was accepted in the last 60 s), `loading`
#: (a Codex host has no accepted load) and `unsupported` (the harness has no way at run
#: time, or turned the stop of its shells down before the command ran). The library adds
#: `REFUSED_GONE`, as for a delivery.
COMMAND_REFUSALS = ("busy-turn", "stale-turn", "draft", "busy-agents", "not-allowed",
                    "in-flight", "rate", "loading", "unsupported")

#: Where a `Ready` came from: a new session, a resume, a `/clear` or a compaction.
READY_SOURCES = ("startup", "resume", "clear", "compact")

#: The session commands.
COMMANDS = ("clear", "exit", "compact")

#: How long a `command` call waits for its settle when the caller gives no bound, in
#: seconds: a compaction often outlasts 30 s.
COMMAND_WAIT_S = {"clear": 30.0, "exit": 30.0, "compact": 330.0}
#: What `stop_shells` adds to that wait, in seconds.
STOP_SHELLS_WAIT_S = 10.0

#: How a delivery joined a turn (`DeliveryRef.how`): it opened the turn, or was steered in.
DELIVERY_HOW = ("opened", "steered")

#: What kind of thing an `Agent` is. `shell` is a Codex background terminal.
AGENT_KINDS = ("subagent", "teammate", "shell")

#: An `Agent`'s state.
AGENT_STATES = ("pending", "running", "waiting", "idle", "done", "failed", "stopped",
                "unknown")

#: The states that keep an agent live for the busy checks, unless its notice is final.
BUSY_STATES = ("pending", "running", "waiting")

#: What `Facts.box` says of a prompt box that was read.
BOX_STATES = ("draft", "empty")

#: Why the live part of `Facts` did not read (`Facts.live_error`).
LIVE_ERRORS = ("timeout", "failed")

#: The longest `ref`, in bytes of UTF-8.
REF_MAX_BYTES = 256

#: turns' own JSON-RPC error codes, in the application range outside JSON-RPC's reserved
#: block. `gone`: the endpoint is ending or ended. `capability`: the session does not
#: offer the method or option, and the error's `data` is `{"capability": <name>}`.
#: `stop-handler-taken`: another connection handles the session's stops.
ERROR_GONE = 1001
ERROR_CAPABILITY = 1002
ERROR_STOP_HANDLER_TAKEN = 1003

#: Each of turns' error codes and its name.
ERRORS = {ERROR_GONE: "gone", ERROR_CAPABILITY: "capability",
          ERROR_STOP_HANDLER_TAKEN: "stop-handler-taken"}

#: The reason of the library's `Refused` for a request it never wrote (it could not
#: reach the endpoint) or that the endpoint answered with the `gone` error.
REFUSED_GONE = "gone"

#: The reason prefix of a `Lost` the endpoint decided while it lived: the delivery's
#: submit closed with no turn tied to it (a resolve with no turn held, a rejection, the
#: runner's bound).
LOST_UNTIED = "untied"
#: The reason prefix of a `Lost` from the endpoint's own bound on an unsettled delivery.
#: A `Failed` command the endpoint's bound settled carries the same prefix.
LOST_EXPIRED = "expired"
#: The reason prefix of the endpoint's `Lost` for a delivery it holds no record of: an id
#: it did not mint or settled long ago, or a `ref` no delivery of it carries.
LOST_UNKNOWN = "unknown delivery"
#: The reason prefix of the library's `Lost` for a hand-in whose outcome it could not
#: learn because the endpoint no longer serves, or the call carried no `ref` to look it up
#: by. No endpoint sends it.
LOST_UNANSWERED = "unanswered"

#: The reason prefix of a fork's `Lost` when the harness refused to start the fork.
LOST_DENIED = "denied"
#: The reason prefix of a fork's `Lost` when the fork went away with no answer: the
#: harness did not take its task, or its warm-up never answered.
LOST_GONE = "gone"

#: The library's `Failed` reason for a command it wrote and got no answer to. The command
#: may still run.
FAILED_UNANSWERED = "unanswered"
#: The `Failed` reason when the call's own wait for a command (`timeout_ms`, the
#: library's `timeout`) passed first. The command may still run.
FAILED_TIMEOUT = "timeout"

#: A `LeftShell.why` standing for the shells turns could not name.
SHELL_UNLISTED = "unlisted"


def check_ref(ref: Any) -> str | None:
    """`ref` itself when it is None or a string of at most `REF_MAX_BYTES` bytes as UTF-8.
    Anything else raises `ValueError` (the endpoint answers it as invalid params)."""
    if ref is None:
        return None
    if not isinstance(ref, str):
        raise ValueError(f"a ref is a string, not {type(ref).__name__}")
    try:
        size = len(ref.encode("utf-8"))
    except UnicodeEncodeError:
        raise ValueError("a ref must encode as UTF-8") from None
    if size > REF_MAX_BYTES:
        raise ValueError(f"a ref is at most {REF_MAX_BYTES} bytes as UTF-8, not {size}")
    return ref


#: The one kind of sound file `deliver` takes, by its media type.
SOUND_TYPE = "audio/wav"


def check_sound(path: Any) -> Path:
    """The sound file at `path`, absolute, when it is a WAV file with something in it.
    Reads its first 12 bytes and nothing more. Anything else raises `ValueError` with its
    own sentence, which names the path and never the content (the endpoint answers it as
    invalid params)."""
    if not isinstance(path, (str, os.PathLike)) or not str(path):
        raise ValueError("sound is the path of a WAV file")
    sound = Path(path)
    if not sound.is_absolute():
        raise ValueError(f"the sound file's path is not absolute: {sound}")
    try:
        if sound.is_dir():
            raise ValueError(f"the sound file is a folder: {sound}")
        with sound.open("rb") as fh:
            head = fh.read(12)
    except FileNotFoundError:
        raise ValueError(f"there is no sound file at {sound}") from None
    except OSError as exc:
        raise ValueError(f"the sound file at {sound} cannot be read: "
                         f"{exc.strerror or type(exc).__name__}") from None
    if not head:
        raise ValueError(f"the sound file at {sound} is empty")
    if len(head) < 12 or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
        raise ValueError(f"the sound file at {sound} is not a WAV file")
    return sound


def _out(value: Any) -> Any:
    if isinstance(value, _Value):
        return value.to_wire()
    if isinstance(value, tuple):
        return [_out(v) for v in value]
    return value


def _in(value: Any, nested: type[_Value] | None) -> Any:
    if isinstance(value, list):
        return tuple(_in(v, nested) for v in value)
    if nested is not None and value is not None:
        if not isinstance(value, dict):
            raise TypeError(f"{nested.__name__} is an object, not {value!r}")
        return nested._build(value)
    return value


class _Value:
    """`to_wire()` gives `{"kind": KIND, ...fields}`, or the fields alone for a nested
    value (`KIND` empty); `_build()` reads that back. `_NESTED` names the fields that hold
    another value, or a list of them, and its class."""

    KIND: ClassVar[str] = ""
    _NESTED: ClassVar[dict[str, type[_Value]]] = {}

    def to_wire(self) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": self.KIND} if self.KIND else {}
        for f in fields(self):  # type: ignore[arg-type]
            out[f.name] = _out(getattr(self, f.name))
        return out

    @classmethod
    def _build(cls, raw: dict[str, Any]):
        if not isinstance(raw, dict):
            raise TypeError(f"{cls.__name__} is an object, not {raw!r}")
        values = {}
        for f in fields(cls):  # type: ignore[arg-type]
            if f.name in raw:
                values[f.name] = _in(raw[f.name], cls._NESTED.get(f.name))
        return cls(**values)


class _Notification(_Value):
    """A notification's params: its fields, with no `kind`. `METHOD` is its method."""

    METHOD: ClassVar[str] = ""

    def to_params(self) -> dict[str, Any]:
        return {f.name: _out(getattr(self, f.name)) for f in fields(self)}  # type: ignore[arg-type]

    def to_wire(self) -> dict[str, Any]:
        return self.to_params()


# -- values inside other values -----------------------------------------------------------

@dataclass(frozen=True)
class DeliveryRef(_Value):
    """A delivery as a turn names it: its `id`, the caller's `ref` (or None), and, in a
    turn's `deliveries`, `how` it joined the turn (`opened` or `steered`, `DELIVERY_HOW`).
    Where only `{id, ref}` is written (a turn's `opening`, `turn.steered`'s `delivery`),
    `how` is None and is left off the wire."""

    id: str
    ref: str | None = None
    how: str | None = None

    def to_wire(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "ref": self.ref}
        if self.how is not None:
            out["how"] = self.how
        return out


@dataclass(frozen=True)
class OpenTurn(_Value):
    """The open main-loop turn, as its `turn.started` named it (`Facts.turn`).

    `opening` is the delivery that opened it, or None when no delivery did: the person's
    own turn when `command` is also None, a turns command's turn (a Codex `compact`) when
    it is not. `started_at` is the wall-clock time (Unix seconds) the turn began, which a
    turn held for its tie keeps once it is tied.
    """

    _NESTED = {"opening": DeliveryRef}
    turn_id: str | None
    opening: DeliveryRef | None
    command: str | None
    started_at: float


@dataclass(frozen=True)
class Agent(_Value):
    """One subagent, teammate or Codex background terminal (`Agents.entries`).

    `kind` is one of `AGENT_KINDS`, `state` one of `AGENT_STATES`. `final` is True when its
    latest notice is a final one (done, failed or stopped), False when not, and None when
    the harness gives no notice to read. `parent_id` is the agent that spawned it, or None.
    `is_fork` is True for a fork of the session's main loop (Claude Code lists one as a
    subagent): the main loop's own work, not a subagent's, which the stale judgment never
    judges. `last_write_at` is the newest write (Unix seconds) the
    stale judgment read for a `waiting` subagent it judged, else None.
    """

    id: str
    kind: str
    state: str
    final: bool | None
    description: str | None = None
    parent_id: str | None = None
    is_fork: bool = False
    last_write_at: float | None = None

    @property
    def busy(self) -> bool:
        """True when this entry keeps the session busy: not final, and pending, running
        or waiting."""
        return self.final is not True and self.state in BUSY_STATES


@dataclass(frozen=True)
class LeftShell(_Value):
    """A background shell a command's stop left running, and `why`: `timeout`, `denied`,
    `unsupported`, `unlisted` or the harness's own words. `id` None with `why`
    `unlisted` stands for the shells turns could not name."""

    id: str | None
    why: str


@dataclass(frozen=True)
class Shells(_Value):
    """What a command's `stop_shells` did (`Ran.shells`).

    `stopped` lists the ids stopped; `left` each shell still running with its `why`.
    `complete` says whether turns could vouch for the list it stopped from. A list turns
    cannot vouch for is reported, never read as empty: when `complete` is False, `left`
    holds a `LeftShell(None, "unlisted")`. So `Shells((), (), True)` means nothing was
    running, and only that.
    """

    _NESTED = {"left": LeftShell}
    stopped: tuple[str, ...] = ()
    left: tuple[LeftShell, ...] = ()
    complete: bool = True


# -- notifications ----------------------------------------------------------------------

@dataclass(frozen=True)
class Ready(_Notification):
    """A session started, resumed, was cleared or compacted (`source`, one of
    `READY_SOURCES`, or None when the harness did not say). As the `session.ready`
    notification it carries `source` and `session_id`; as `Facts.ready` it also carries
    `at`, the wall-clock time the endpoint raised it."""

    METHOD = "session.ready"
    source: str | None
    session_id: str | None
    at: float | None = None

    def to_params(self) -> dict[str, Any]:
        return {"source": self.source, "session_id": self.session_id}

    def to_wire(self) -> dict[str, Any]:
        return {"source": self.source, "session_id": self.session_id, "at": self.at}


@dataclass(frozen=True)
class TurnStarted(_Notification):
    """A main-loop turn started, whoever caused it.

    `deliveries` holds the delivery that opened it (`how` `opened`), or is empty for the
    person's own turn. `command` is `compact` for a turn the harness ran to compact on a
    turns command (Codex), else None.
    """

    METHOD = "turn.started"
    _NESTED = {"deliveries": DeliveryRef}
    turn_id: str | None
    session_id: str | None
    turn_number: int
    deliveries: tuple[DeliveryRef, ...] = ()
    command: str | None = None


@dataclass(frozen=True)
class TurnSteered(_Notification):
    """The running turn took a steered delivery: the harness confirmed it."""

    METHOD = "turn.steered"
    _NESTED = {"delivery": DeliveryRef}
    turn_id: str | None
    session_id: str | None
    delivery: DeliveryRef


@dataclass(frozen=True)
class TurnEnded(_Notification):
    """A main-loop turn ended, with its `outcome` (one of `OUTCOMES`).

    `deliveries` holds every delivery the turn took: the opening one first (`opened`),
    then each steered one in the order taken (`steered`). `command` is as on
    `TurnStarted`. `error` is the harness's one-line error when it supplied one;
    `stop_reason` is the ACP reason, or None on another transport.
    """

    METHOD = "turn.ended"
    _NESTED = {"deliveries": DeliveryRef}
    turn_id: str | None
    session_id: str | None
    turn_number: int
    outcome: str
    deliveries: tuple[DeliveryRef, ...] = ()
    command: str | None = None
    error: str | None = None
    stop_reason: str | None = None
    synthetic: bool = False
    error_kind: str | None = None
    resets_at: float | None = None


@dataclass(frozen=True)
class Gone(_Notification):
    """The endpoint is ending: the session ended, or the endpoint went away. The watch's
    connection closes after it."""

    METHOD = "session.gone"
    reason: str


@dataclass(frozen=True)
class InteractionOpened(_Notification):
    """An interaction opened: `interaction` is its record as the host minted it."""

    METHOD = "interaction.opened"
    interaction: dict[str, Any] = field(default_factory=dict)


def answerable(record: dict[str, Any]) -> bool:
    """Whether Moxi can answer an interaction: it has options or a schema. A Claude Code
    permission prompt or question has neither, and is answered in its own window."""
    return bool(record.get("options")) or record.get("schema") is not None


@dataclass(frozen=True)
class InteractionClosed(_Notification):
    """An interaction closed: `interaction` is its record with `how` and `by` set."""

    METHOD = "interaction.closed"
    interaction: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ChatItems(_Notification):
    """Changed chat items after ``cursor``'s preceding value."""

    METHOD = "chat.items"
    items: tuple[dict[str, Any], ...] = ()
    cursor: int = 0


# -- values -----------------------------------------------------------------------------

@dataclass(frozen=True)
class Facts(_Value):
    """One observation of a session (`Session.facts()`).

    `turn_number` is the current session's count of main-loop turns started, from 0 at
    each new session id; `turn_open` says one runs now. `turn` is the open turn as its
    `turn.started` named it, or None: set in the same step that sends `turn.started` and
    cleared in the one that sends `turn.ended`, so a turn held for its tie reads
    `turn_open` True and `turn` None until it is tied. `agents` counts subagents pending,
    running or waiting whose notice is not final, None when they could not be listed
    (unknown, which counts as busy); `draft` says the person has typed into the prompt
    box (True when the box could not be read; False where the harness cannot tell); `at`
    is the wall-clock time of the read. `stale` is True when the turn ledger moved while
    the live facts were read, so the reading is not one moment. `ready` is the last
    `session.ready` the endpoint raised, with its `at`, or None before the first.

    `ended_at` is the wall-clock time the current session's last main-loop turn ended,
    None before the first end at this session id. `box` is the prompt box as read for this
    reading: `draft` (`BOX_STATES`) when the person has typed into it, `empty` when not,
    None when it was not read (it could not be, the live read did not answer, or the
    harness has no box). `live_error` says why the live part did not read: `timeout` (the
    harness did not answer within the live bound) or `failed` (`LIVE_ERRORS`); None when
    it answered.
    """

    KIND = "facts"
    _NESTED = {"turn": OpenTurn, "ready": Ready}
    session_id: str | None
    turn_number: int
    turn_open: bool
    turn: OpenTurn | None
    agents: int | None
    draft: bool
    at: float
    stale: bool = False
    ready: Ready | None = None
    ended_at: float | None = None
    box: str | None = None
    live_error: str | None = None
    #: The count of open interactions; None where the session has none to count.
    interactions: int | None = None


@dataclass(frozen=True)
class Agents(_Value):
    """The session's subagents, teammates and Codex background terminals
    (`Session.agents()`), read from the harness's own record at `at`.

    `complete` is False when the list could not be read whole; then `Facts.agents` is
    None. `judged` is False when the endpoint offers the stale judgment
    (`stale-agents`) but could not run it on this list: it holds a `waiting` subagent and
    the endpoint knows no transcript to judge it by, so each such entry keeps the
    harness's status. True otherwise, on a harness with no judgment too.
    """

    KIND = "agents"
    _NESTED = {"entries": Agent}
    entries: tuple[Agent, ...]
    complete: bool
    at: float
    judged: bool = True

    def busy(self, *, include_shells: bool = True) -> int | None:
        """The count the busy checks read (`Facts.agents`): entries not final and pending,
        running or waiting, or None when the list is not complete. With `include_shells` False
        the `shell` entries are left out, as a command with `stop_shells` reads it."""
        if not self.complete:
            return None
        return sum(1 for a in self.entries if a.busy and (include_shells or a.kind != "shell"))


@dataclass(frozen=True)
class Started(_Value):
    """A delivery went in: the harness turn that took it. For a steer, given when the
    harness confirmed it took the text. For a fork, `agent_id` names the fork the harness
    started (on Claude Code its subagent's agent id), and `turn_id` is None; every other
    delivery's `agent_id` is None."""

    KIND = "started"
    turn_id: str | None
    delivery: str | None = None
    ref: str | None = None
    agent_id: str | None = None


@dataclass(frozen=True)
class Refused(_Value):
    """A delivery or command that did not go in, and why (`DELIVERY_REFUSALS`,
    `COMMAND_REFUSALS`, or the library's `REFUSED_GONE`).

    A delivery's refusal names the `delivery` and its `ref`; a command's carries the
    reason alone, and so does the library's `Refused("gone")`.
    """

    KIND = "refused"
    reason: str
    delivery: str | None = None
    ref: str | None = None

    def to_wire(self) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": self.KIND, "reason": self.reason}
        if self.delivery is not None:
            out["delivery"] = self.delivery
            out["ref"] = self.ref
        return out


@dataclass(frozen=True)
class Lost(_Value):
    """turns cannot say which turn, if any, took the delivery.

    Either the endpoint went away first (a reload, a crash, the session ended), or the
    endpoint lived and the delivery's submit closed with no turn tied to it (reason
    `untied: …`), or the harness neither started nor refused it in time (reason
    `expired: …`), or the endpoint holds no record of it (`unknown delivery: …`), or the
    library could not learn its outcome (`unanswered`, which no endpoint sends). `untied`
    tells the endpoint's own two apart: True for `untied` and `expired`, where the
    endpoint is still there and only this delivery is unaccounted for.
    """

    KIND = "lost"
    reason: str
    delivery: str | None = None
    ref: str | None = None

    @property
    def untied(self) -> bool:
        """True when the endpoint lived and decided this delivery reached no turn; False
        when the endpoint went away, could not be reached or holds no record of it."""
        return self.reason.startswith((LOST_UNTIED, LOST_EXPIRED))


@dataclass(frozen=True)
class Ended(_Value):
    """The turn that took a delivery ended, with its outcome (one of `OUTCOMES`) and
    `answer`, the turn's final text: on Claude Code the assistant's final visible text,
    on Codex the turn's last agent message; None when the turn had no text, on either
    harness, and where the harness gave none. `error` is the harness's one-line error
    when it supplied one."""

    KIND = "ended"
    turn_id: str | None
    outcome: str
    delivery: str | None = None
    ref: str | None = None
    answer: str | None = None
    error: str | None = None
    synthetic: bool = False
    error_kind: str | None = None
    resets_at: float | None = None


@dataclass(frozen=True)
class Ran(_Value):
    """A session command ran. After `clear`, `new_session_id` is the new session's id;
    after `compact`, None. `shells` reports the stop of a command given `stop_shells`, and
    is None without it. `warning` is the warning an `exit` carried, or None."""

    KIND = "ran"
    _NESTED = {"shells": Shells}
    new_session_id: str | None = None
    shells: Shells | None = None
    warning: str | None = None


@dataclass(frozen=True)
class Failed(_Value):
    """A session command was accepted but did not run, or no answer came in time: the
    endpoint's bound (reason `expired: …`), the call's own wait (`timeout`), or a request
    the library wrote with no answer (`unanswered`). After the last two the command may
    still run."""

    KIND = "failed"
    reason: str


@dataclass(frozen=True)
class Passed(_Value):
    """The wire's answer to an `exit` the harness's gate let through. It is not a result a
    caller sees: the library turns it into `Ran` once the harness process is gone, or
    `Failed("not-exited")` when it still runs after the bound. `warning` is the warning
    the exit carried, which that `Ran` keeps, or None."""

    KIND = "passed"
    warning: str | None = None


@dataclass(frozen=True)
class PutIn(_Value):
    """A terminal host's answer to `put_in` (`PUT_IN_STATES`): `taken`, `can`, or
    `refused` with its `code` (`PUT_IN_CODES`) and `reason`, which are left off the wire
    otherwise. A `tool-refused` reason is the tool's own words. `sessions`
    (`PUT_IN_SESSIONS`) is how many sessions the terminal holds open, given only by a
    `put_in` with no text, and left off the wire when None; an older host never gives
    it, and a reader takes a value it doesn't know as `unknown`."""

    KIND = "put-in"
    state: str
    code: str | None = None
    reason: str | None = None
    sessions: str | None = None

    def to_wire(self) -> dict[str, Any]:
        out = _with_refusal(self)
        if self.sessions is not None:
            out["sessions"] = self.sessions
        return out


@dataclass(frozen=True)
class Shown(_Value):
    """A terminal host's answer to `shown` (`SHOWN_STATES`): `shown`, `refused` with its
    `code` and `reason` (left off the wire otherwise), `not-yet` or `never-had-it`."""

    KIND = "shown"
    state: str
    code: str | None = None
    reason: str | None = None

    def to_wire(self) -> dict[str, Any]:
        return _with_refusal(self)


def _with_refusal(value: PutIn | Shown) -> dict[str, Any]:
    out: dict[str, Any] = {"kind": value.KIND, "state": value.state}
    if value.code is not None:
        out["code"] = value.code
        out["reason"] = value.reason
    return out


@dataclass(frozen=True)
class StopFacts(_Value):
    """What the harness says at a Stop of the main loop, for the stop handler's `on_stop`.

    Each fact is None when the harness did not give it.
    """

    KIND = "stop"
    turn_id: str | None = None
    session_id: str | None = None
    stop_hook_active: bool | None = None
    task_types: tuple[str, ...] | None = None
    crons: int | None = None


@dataclass(frozen=True)
class SessionEvent:
    """What a listener is called with: the event and the session's facts.

    `event` is `ready` (observe only), `start` (adds start context), `prompt`, `stop`,
    `turn`, `gone`, `after-tool`, `usage`, `codex_limits`, `load` (observe only: a
    Claude Code endpoint learned its session's id for the first time) or `invocation`;
    `source` is a `ready`'s or a `start`'s source; `turn_id` is a `stop`'s or `turn`'s,
    and `outcome` is a `turn`'s; `reason` is a `gone`'s or an `invocation`'s.
    `env` is the session's environment, which the endpoint inherited from the session.

    The fields after `reason` are optional and None where they don't apply, so a
    listener written for the first five events reads this unchanged:

    - `cwd`, on every event, `after-tool` included: the session's launch directory. A
      shell `cd` does not move it, so after one an `after-tool` event's `cwd` is not the
      directory the call ran in; only a guard's `ToolCall.cwd` is that.
    - On `after-tool`: `agent_id` (None on the main loop), `tool`, `tool_use_id`,
      `is_error`, `point` (`after`, or `pre` where the harness has only a pre-tool point)
      and `record_path`, the file the harness writes this session's records to (None
      where it has none); `deadline`, the `time.monotonic()` time by which the rows'
      answers must be back in turns' hands (the ask's arrival plus
      `after_tool.wait_ms`), past which an answer is dropped whole. On the main loop
      (`agent_id` None), also `own`, true when the person's own prompt opened or joined
      the open turn and false otherwise, and, for a row whose `reply_text` option asks
      for it, `reply_text`, the main loop's visible assistant text in the current turn so
      far, read live from the harness (None when no row asked, the turn has no visible
      text yet, or the harness cannot read mid-turn text); a subagent's call leaves both
      None. For a row that names
      the call's tool (its `tools` option) on Claude Code, also `tool_input`, the
      tool's input object, and `tool_response`, the tool's result as the harness held it
      before the model's preview was made of it; when the two would not fit a 4 MiB
      message they are None and `tool_io_dropped` is true. Every other row, every other
      harness and every call of a tool no row names leaves all three None.
    - On `turn`: `own`, true when the person's own prompt opened or joined the turn and
      false otherwise; and, for a row whose `reply_text` option asks for it, `reply_text`,
      the main loop's visible assistant text in the turn (None when no row asked, the
      turn had no visible text, or the harness gives none).
    - On `ready`: `record_path`, the file the harness writes this session's records to
      as the adapter knows it at the event (None where it knows none).
    - On `prompt`: `text`, the prompt as the harness gave it, except on the turn a
      steer the harness held opens, where it is the steer's text (the harness's prompt
      there only points at the text it holds); `origin`, its origin kind (`composer`,
      `plugin`, ...), None where the harness gives none; and `own`,
      true when that origin is on turns' `prompt.own_origins`, so the person typed it;
      `delivery_by` and `delivery_senders`, the `by` and `senders` of the turns delivery
      that is this prompt, both None for a prompt turns did not hand in (`senders` an
      empty tuple when the delivery named none); and `opens`, true when the prompt opens
      a turn, false when it joins a main-loop turn already running; and `api`, the
      request API of the session's model (Pi's `ctx.model.api`, such as
      `anthropic-messages`), None where the harness names none.
    - On `usage`: `usage`, the harness's usage reading as given, unparsed, and
      `received_at`, when it arrived (Unix seconds).
    - On `codex_limits`: `payload`, the limits reading as given, unparsed, `received_at`,
      and `kind`, `read` (asked for) or `updated` (pushed).
    - On `invocation` (an invocation of the session's ended, observe only): `invocation`,
      its id; `child`, the child it fired; `end`, how it ended (one of
      `invocations.ENDS`); and `reason`.
    """

    event: str
    harness: str
    session_id: str | None
    env: dict[str, str] = field(repr=False, default_factory=dict)
    source: str | None = None
    turn_id: str | None = None
    outcome: str | None = None
    reason: str | None = None
    cwd: str | None = None
    agent_id: str | None = None
    tool: str | None = None
    tool_use_id: str | None = None
    is_error: bool | None = None
    point: str | None = None
    record_path: str | None = None
    text: str | None = None
    origin: str | None = None
    usage: dict[str, Any] | None = None
    received_at: float | None = None
    payload: dict[str, Any] | None = None
    kind: str | None = None
    own: bool | None = None
    delivery_by: str | None = None
    delivery_senders: tuple[str, ...] | None = None
    opens: bool | None = None
    deadline: float | None = None
    invocation: str | None = None
    child: str | None = None
    end: str | None = None
    #: On `prompt`, when a listener row asks for them: the session's recent turns, each
    #: a `(prompt, answer)` pair of text, oldest first; None when no row asked.
    recent_turns: tuple | None = None
    #: On `after-tool`, for a row that names the call's tool: the tool's input object.
    tool_input: dict[str, Any] | None = None
    #: On `after-tool`, for a row that names the call's tool: the tool's result.
    tool_response: Any = None
    #: On `after-tool`, for a row that names the call's tool: true when the input and
    #: result were left out because they would not fit a message.
    tool_io_dropped: bool | None = None
    #: On `prompt`: the request API of the session's model, where the harness names it.
    api: str | None = None
    #: On main-loop `after-tool` and `turn`, for a row that asks for it: the main loop's
    #: visible assistant text in the current turn so far, read live from the harness;
    #: None when no row asked, there is no visible text yet, or the harness gives none.
    reply_text: str | None = None
    #: On `interaction`: the interaction's record, open once policy has judged it and left
    #: it open, or as it closed.
    interaction: dict[str, Any] | None = None
    #: On `turn`, for a session that owes a report: true while its report is still on
    #: its way to the parent (held with its invocation open, or accepted and posting),
    #: false once the duty has ended; None for a session that owes none.
    report_held: bool | None = None
    #: On `ready` of an ACP host: its initialize detail (the selected protocol
    #: version, its agent info, its capability names, its auth method ids and its
    #: sign-in kind), as the host read it; None for every other harness.
    acp_initialize: dict[str, Any] | None = None


#: How a prompt waits for a child it fired: not at all, up to `wait_s`, or until the
#: child's report with `wait_s` as the cap.
HOLDS = ("none", "timed", "until-report")


@dataclass(frozen=True)
class Fired:
    """A prompt listener's answer for one child it fired, in place of text (or in a list
    beside text): `invocation`, the id the listener minted for the firing; `child`, the
    child's name; `hold`, one of `HOLDS`; `wait_s`, the hold's wait (`timed`) or cap
    (`until-report`); `launch_s`, the most the firing may take to give word of its launch,
    else `wait_s`; `lifetime`, `until-report` (a newer firing of the same child supersedes
    an open one) or `with-parent`; `delivery`, `with-prompt` or `while-running`, and
    `late_report`, where a `with-prompt` report that arrives after its prompt has gone
    goes; `life_s`, the open invocation's bound from `launched`; and `lost_notice`, the
    line the session is told in place of turns' own when the invocation ends with no
    report placed (empty for turns' own). turns registers the invocation whatever the
    hold, and keeps the prompt until each hold has ended."""

    invocation: str
    child: str
    hold: str = "until-report"
    wait_s: float = 0.0
    launch_s: float | None = None
    lifetime: str = "until-report"
    delivery: str = "while-running"
    late_report: str = "at-once"
    #: Once `launched` arrives, how long the invocation may stay open; None for no bound.
    life_s: float | None = None
    lost_notice: str = ""


@dataclass(frozen=True)
class KeptText:
    """A `start` listener's answer for text the start context keeps whole, in place of
    plain text (or in a list beside it): turns takes every kept text's length off the
    start total first, in list order, and shares what is left over the entries' plain
    texts. A kept text is cut only when the kept texts together pass the total."""

    text: str


@dataclass(frozen=True)
class Line:
    """A `start` listener's answer for its package's one line in the block of package
    lines, alone or in a list beside plain or kept text: what the package is for and when
    to reach for it, without the package's name in front, which turns writes. turns reads
    it as one line; the first one a package gives at a start counts."""

    text: str


@dataclass(frozen=True)
class PartedText:
    """A `start` listener's answer for plain text that holds pieces about other packages,
    alone or in a list beside other answers: turns counts, shares and cuts `text` exactly
    as it would the same text answered as plain text, so the room of every other entry and
    of every line is what it would be then. Once the room is shared, turns takes out of
    what the entry was given the piece of each package whose line stands in this start's
    block of package lines, where that piece still stands whole, and puts `instead` once
    where the first piece taken out stood, on a line of its own (turns adds the line break
    after it where `instead` has none); nowhere when no piece was taken out. The room the
    pieces leave is not shared again.

    `text` is the row's plain text, whole. `parts` maps a package's name to the piece of
    `text` that is about it: an exact piece, its line break with it. A name that is no
    installed package, a piece that is not found in `text`, and two pieces that overlap
    give no error: such a piece is never taken out. A piece of a package with no line in
    the block (off, silent, late or failing, or with no room for its line) stays, and so
    does a piece the cut broke, and the whole answer when it came late or failed. Only
    plain text has parts: kept text and a `Line` are as they are."""

    text: str
    parts: Mapping[str, str] = field(default_factory=dict)
    instead: str = ""

_KINDS: dict[str, type[_Value]] = {
    cls.KIND: cls for cls in (Facts, Agents, Started, Refused, Lost, Ended, Ran, Failed,
                              Passed, StopFacts, PutIn, Shown)}

_METHODS: dict[str, type[_Notification]] = {
    cls.METHOD: cls for cls in (
        # keep-sorted start
        ChatItems,
        Gone,
        InteractionClosed,
        InteractionOpened,
        Ready,
        TurnEnded,
        TurnStarted,
        TurnSteered,
        # keep-sorted end
    )
}

#: The notifications a `watch` connection carries, in no particular order.
NOTIFICATIONS = tuple(_METHODS)


def from_wire(raw: Any):
    """The value a `to_wire()` dict stands for. Raises `ValueError` on anything else."""
    if not isinstance(raw, dict) or raw.get("kind") not in _KINDS:
        raise ValueError(f"not a turns value: {raw!r}")
    try:
        return _KINDS[raw["kind"]]._build(raw)
    except TypeError as exc:
        raise ValueError(f"malformed {raw.get('kind')} value: {exc}") from None


def from_notification(method: str, params: Any):
    """The notification value a watch's `method` and `params` stand for. Raises
    `ValueError` on a method that is not one of `NOTIFICATIONS`, or malformed params."""
    cls = _METHODS.get(method)
    if cls is None:
        raise ValueError(f"not a turns notification: {method!r}")
    try:
        return cls._build(params)
    except TypeError as exc:
        raise ValueError(f"malformed {method} notification: {exc}") from None


__all__ = [
    # keep-sorted start
    "AGENT_KINDS",
    "AGENT_STATES",
    "Agent",
    "Agents",
    "BOX_STATES",
    "BUSY_STATES",
    "CAPABILITIES",
    "COMMANDS",
    "COMMAND_REFUSALS",
    "COMMAND_WAIT_S",
    "ChatItems",
    "DELIVERY_HOW",
    "DELIVERY_REFUSALS",
    "DeliveryRef",
    "ENV_MAX_NAMES",
    "ERRORS",
    "ERROR_CAPABILITY",
    "ERROR_GONE",
    "ERROR_STOP_HANDLER_TAKEN",
    "Ended",
    "FAILED_TIMEOUT",
    "FAILED_UNANSWERED",
    "Facts",
    "Failed",
    "Fired",
    "Gone",
    "HOLDS",
    "InteractionClosed",
    "InteractionOpened",
    "KeptText",
    "LIVE_ERRORS",
    "LOST_DENIED",
    "LOST_EXPIRED",
    "LOST_GONE",
    "LOST_UNANSWERED",
    "LOST_UNKNOWN",
    "LOST_UNTIED",
    "LeftShell",
    "Line",
    "Lost",
    "MCP_SETTLE_S",
    "NOTIFICATIONS",
    "OUTCOMES",
    "OpenTurn",
    "PUT_IN_CODES",
    "PUT_IN_SESSIONS",
    "PUT_IN_STATES",
    "PartedText",
    "Passed",
    "PutIn",
    "READY_SOURCES",
    "REFUSED_GONE",
    "REF_MAX_BYTES",
    "Ran",
    "Ready",
    "Refused",
    "SHELL_UNLISTED",
    "SHOWN_STATES",
    "SOUND_TYPE",
    "STOP_SHELLS_WAIT_S",
    "SessionEvent",
    "Shells",
    "Shown",
    "Started",
    "StopFacts",
    "TurnEnded",
    "TurnStarted",
    "TurnSteered",
    "answerable",
    "check_ref",
    "check_sound",
    "from_notification",
    "from_wire",
    # keep-sorted end
]
