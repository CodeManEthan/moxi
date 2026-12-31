"""What an adapter gives the endpoint core: the harness half of an endpoint.

One adapter per harness: the Claude Code endpoint half, the Codex host, the
OpenCode host, the Pi endpoint half (`pi_endpoint.PiHarness`). The endpoint core (`endpoint.Endpoint`) owns the caller address, the turn
ledger, the deliveries, the stop handler and the listeners; the adapter owns the harness.
They meet here.

The core calls the adapter:

    attach(endpoint)      once, before the address opens
    live()                the live facts: subagents and the prompt box (`Live`); the core
                          bounds the read by `live_wait_s` and reads a late one as
                          unreadable
    agents()              the session's subagents, teammates and background shells as the
                          harness records them (`Agents`), bounded the same way; `Live`'s
                          count is the one derived from this list (`Live.of`)
    steering(delivery_id) a steer is being recorded: called under the endpoint's lock, so
                          it touches only the adapter's own state and never calls the
                          harness or the endpoint (the base does nothing)
    submit(delivery)      put the text in as a new turn
    append(delivery)      put the text into the running turn (a steer)
    fork(delivery)        start a fork of the session's main loop with the text as its
                          task, or, when `delivery.agent_id` is set, give that fork,
                          which has answered, the text as its next round (only where
                          `can` has `fork`)
    tool_points()         where the harness lets turns act at a tool call:
                          `{"pre": bool, "after": bool}` (the base has neither)
    command(request)      run `/clear`, `/exit` or a compaction, and with
                          `request.stop_shells` stop the session's background shells once
                          it has taken effect
    expired(delivery_id)  the core settled a delivery it handed without the adapter's word
                          (`PENDING_TTL_S`), or the worker skipped a steer that had
                          settled: the adapter lets go of it (the base does nothing)
    close()               the endpoint is stopping

`submit`, `append`, `fork` and `command` run on the endpoint's one ordered worker, in
the order the endpoint recorded them, never on the loop that answers callers. They may
block (a line write, a request to the harness), which holds only the worker; what
happened comes back through the endpoint's adapter-side calls:

    endpoint.ready(source, session_id, announce=True) -> str | None
                                          a start, resume, clear or compaction; returns
                                          the listeners' added context; `announce=False`
                                          raises no Ready (the host raised it already)
    endpoint.identify(session_id, ready=None)
                                          the harness learned its session id before
                                          a Ready event; updates addressing, and with
                                          `ready` raises Ready with that source and
                                          asks no listener (an accepted load)
    endpoint.prompt(text, origin, delivery_id=None, opens=None, api=None,
                    hold_later=False) -> str | None
                                          a UserPromptSubmit; returns the added context.
                                          `delivery_id` names the delivery the adapter
                                          handed in as this prompt; `opens` says whether
                                          it opens a turn (None: no turn is open now);
                                          `api` is the model's request API where known.
                                          With `hold_later` (Pi) it returns the context
                                          and a `LaterHold` at once, and the fired
                                          children's holds stay open for
                                          `endpoint.hold_wait(id)` or
                                          `endpoint.hold_release(id, reason)`
    endpoint.turn_started(turn_id, delivery_id=None, prompted=None)
                                          a main-loop turn started; the adapter's tie
                                          names the delivery that took it; `prompted`
                                          says whether an asked prompt opened it
                                          (False: never own; None: can't tell)
    endpoint.turn_started(turn_id, command="compact")
                                          a main-loop turn the harness ran for a turns
                                          compaction (Codex runs one as a turn)
    endpoint.turn_started(turn_id, held=True, prompted=None)
                                          a main-loop turn started whose delivery, if
                                          any, is decided later (Claude Code's tie):
                                          the ledger opens it now, its events wait
    endpoint.turn_tied(turn_id, delivery_id) / endpoint.turn_released(turn_id)
                                          that decision: the held turn took the
                                          delivery, or is the person's; its held
                                          events go out in order
    endpoint.lost(delivery_id, reason)    the adapter cannot say which turn, if any,
                                          took a delivery (reason `untied: …`)
    endpoint.learn_session(session_id)    the adapter learned the session's id
    endpoint.turn_ended(turn_id, outcome, stop_reason=None)
                                          the open main-loop turn ended; an ACP adapter
                                          gives its protocol stop reason
    endpoint.entering(delivery_id) -> str | None
                                          a delivery is about to take effect: an
                                          only-if-idle one is re-checked against the
                                          ledger; a reason refuses it
    endpoint.on_steered(delivery_id)         the harness took a steer into the running turn
    endpoint.on_steer_held(delivery_id)      the turn the steer went into ended before any
                                          request carried it, and the harness holds the
                                          text for the next request: the steer opens a
                                          turn of its own, handed to `submit` with
                                          `kind` "steer"; said of the turn a held
                                          steer opened, it opens one more, once
    endpoint.on_steer_carried(delivery_id) -> bool
                                          a held steer handed to `submit` needs no turn
                                          of its own: another turn's request carried
                                          the held text; False when it was no held steer
                                          waiting, or no turn can take it
    endpoint.fork_started(delivery_id, agent_id)
                                          the harness started the fork a `fork` delivery
                                          asked for, under the id it gave it
    endpoint.fork_ended(delivery_id, answer, outcome="answer")
                                          the fork answered its task: its final text
    endpoint.on_refused(delivery_id, reason) the adapter refused a delivery it was handed
    endpoint.on_stop(facts) -> str | None a Stop of the main loop: the stop handler's
                                          answer
    endpoint.command_entering(request_id) -> str | None
                                          a command is about to take effect: the re-check
    endpoint.command_settled(request_id, result)
                                          a command ran (`Ran`), failed or was refused
    endpoint.command_took_effect(request_id) -> bool
                                          the command took effect: with `stop_shells`
                                          the stop begins, bounded by `SHELL_STOP_S`
                                          (a compaction's Ready marks it by itself);
                                          False when the command has already settled,
                                          and then nothing is stopped
    endpoint.command_ran(request_id, new_session_id=None, shells=None)
                                          the command ran, with the stop's report when
                                          `stop_shells` was set; a compaction settles at
                                          the later of this and its Ready
    endpoint.after_tool(tool, …, point=)  a tool call ran (`after`), or is about to
                                          where the harness has no after-tool point
                                          (`pre`, the fallback): the after-tool rows'
                                          text, which the model reads at that point
    endpoint.on_gone(reason)                 the session ended

The adapter's duty to settle: every delivery handed to `submit` ends in exactly one
`turn_started(…, delivery.id)` or `turn_tied(…, delivery.id)` (the tie),
`on_refused(delivery.id, reason)`, `lost(delivery.id, reason)` or, for a held steer, an
`on_steer_carried(delivery.id)` that answered True; every delivery handed to
`append` in one `on_steered(delivery.id)`, `on_refused(delivery.id, "idle")` (the harness had no
turn to take it into), `on_steer_held(delivery.id)` (after `on_steered` or in its place;
the steer then goes to `submit`, under the duty of a submitted delivery) or
`lost(delivery.id, reason)`; every delivery handed to `fork` in
one `fork_ended(delivery.id, …)` or `lost(delivery.id, reason)`, after at most one
`fork_started(delivery.id, agent_id)`, the reason starting `denied` when the harness
refused to start the fork and `gone` when the fork went away with no answer; and every
request handed to `command`
in one `command_settled(request.id, result)` or `command_ran(request.id, …)`. A compaction
is confirmed by the session: the core settles it `ran` at the next Ready with source
`compact` (with `stop_shells`, once `command_ran` has reported the stop too); the adapter
settles it itself only when it fails or is refused.

Stopping shells (`request.stop_shells`): the adapter checks it may stop them before the
command runs, with nothing stopped yet, and a stop the harness turns down settles
`Refused("unsupported")` and runs nothing. A list it cannot vouch for, or no list at all,
is no refusal: the command runs, and the report says so. The one exception is an adapter
whose clear closes the old session and so ends its shells: it refuses `busy-agents` there
and runs nothing. A harness that lacks the list call altogether refuses `unsupported`
there. Once the command has taken effect it stops the shells it can list within
`SHELL_STOP_S` and reports `Shells(stopped, left, complete)`: an entry still running is `left` with its `why` (`timeout`, `denied`,
`unsupported`, or the harness's own words), and `complete` False adds the one entry
`LeftShell(None, "unlisted")` for the shells it could not name. A listed entry it chose
not to stop carries a `why` of its own, never `unlisted`, which stays the unnamed entry's.
A report that never comes reads as a list turns cannot vouch for. Subagent liveness: `agents()` reads the harness's own record on every call and keeps no copy
between calls, so an entry reads `final` as soon as the harness records its final notice,
whether or not a main-loop turn is open. An adapter maps the harness's states into
`AGENT_STATES` and sets `final` True only for a final notice (done, failed or stopped),
None when the harness gives no notice to read. A list it could not read whole is
`complete` False, never a shorter list: an unknown count is not zero.

A fork holds no slot and runs beside the main loop's turns; the core keeps no bound on
it, so the adapter bounds each wait of its own (`PENDING_TTL_S` does not apply), the
wait for a round's answer by `delivery.round_timeout_s` when the asker set it, and the
endpoint's own end settles a fork still open `Lost`, its reason starting `gone`.

A `submit`, `append`, `fork` or `command` that
raises counts as settled (the delivery is refused, the command fails). Until it settles,
a submitted delivery holds the endpoint's one in-flight slot (later only-if-idle
deliveries refuse `busy-turn`, later plain ones queue) and a command holds the one command
slot (later commands refuse `in-flight`). A steer holds no slot. The core does not trust
this duty: past `endpoint.PENDING_TTL_S` it settles the delivery `Lost` or the command
`Failed` with reason `on_expired`, frees the slot, ignores the adapter's late word about it,
and answers `on_expired` to its `entering` or `command_entering`, which the adapter takes as a
refusal.

A hand-off already in flight when its delivery settles `lost` may still reach the harness:
a line write the runner reads late, a `turn/steer` the app-server answers after the
bound. The harness may then run that text although its caller read `lost`; that duplicate
is the accepted cost of a bound on every delivery, and the harness's late word on it
changes nothing.

A delivery with a `sound` file is judged again by the adapter at `submit`, after
`entering` passes: a harness that takes no sound at that moment (a Codex model that
changed while the delivery waited for the running turn) refuses it `no-sound`.

An only-if-idle delivery carries its preconditions (`Delivery.refuse_draft`,
`Delivery.refuse_agents`), which the adapter checks with the live facts where the delivery
takes effect, after `entering` passes. A steer is taken into the running turn or refused
`idle`. It becomes a turn of its own only when the adapter reports it held
(`on_steer_held`): the harness took the text, but no request of the turn carried it before
the turn ended. `submit` then gets it with `kind` "steer", and its prompt is the adapter's
to choose, since the harness carries the held text with the next request itself. Where
another turn's request carried the held text first, the adapter submits nothing and says
so (`on_steer_carried`). Where no request of the turn the held steer opened carried the
text either, the adapter reports it held again, and the steer opens one more turn, once.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from .results import Agents

#: How long an adapter's stop of a command's background shells may take, from the
#: command's moment of effect, in seconds. A stop not back by then is `left` `timeout`.
SHELL_STOP_S = 10.0


@dataclass(frozen=True)
class Live:
    """The facts the ledger does not hold. `agents` counts subagents pending, running or
    waiting, or is None when the harness could not list them; `draft` says the person has
    typed into the prompt box (an adapter that cannot read the box says True).

    Rule: an unreadable subagent list is unknown, and unknown counts as
    busy. It never reads as 0: `facts().agents` is None, a start that asked for the
    subagent refusal refuses `busy-agents`, and a session command refuses `busy-agents`."""

    agents: int | None = 0
    draft: bool = False
    #: Of `agents`, the background shells (Codex's terminals), which a command with
    #: `stop_shells` leaves out of its agent check. Claude's list holds none.
    shells: int = 0
    #: With `agents` None because the shells alone could not be listed: the count with
    #: the shells left out, which a command with `stop_shells` reads. None otherwise.
    without_shells: int | None = None
    #: The prompt box as read: `draft` or `empty` (`BOX_STATES`), None when it was not
    #: read (it could not be, or the harness has no box to read). Last, so a positional
    #: `Live(agents, draft, shells)` keeps its meaning.
    box: str | None = None
    #: Work the profile declares unreported: it never keeps the session busy.
    unreported: int = 0
    #: Of `unreported`, the background shells: left out once, not twice.
    unreported_shells: int = 0

    @classmethod
    def of(cls, agents: Agents, *, draft: bool = False) -> Live:
        """The live facts with the count derived from `agents`: entries not final and
        pending, running or waiting, and of them the `shell` entries; None when the list
        is not complete."""
        count = agents.busy()
        if count is None:
            return cls(None, draft=draft)
        return cls(count, draft=draft,
                   shells=count - (agents.busy(include_shells=False) or 0))

    def busy(self, *, include_shells: bool = True) -> bool:
        """Whether a live subagent keeps the session busy; an unreadable list does. With
        `include_shells` False the background shells counted among `agents` are left out, as a
        command with `stop_shells` reads it."""
        if self.agents is None:
            return include_shells or self.without_shells is None or self.without_shells > 0
        counted = self.agents - max(0, self.unreported)
        if not include_shells:
            counted -= max(0, self.shells - max(0, self.unreported_shells))
        return counted > 0


@dataclass(frozen=True)
class Delivery:
    """One text handed to the adapter. `kind` is "deliver" (a new turn, handed to
    `submit`), "steer" (into the running turn, handed to `append`; handed to `submit` only
    once the adapter reported it held) or "fork" (a fork's
    task, handed to `fork`). `only_if_idle`: the caller asked for a new turn only if none is open, so
    `entering` re-checks it, and the refusal flags apply. `ref` is the caller's, carried
    for the adapter's logs; turns never acts on it. `by` is the module that asked and
    `senders` the names the text speaks for, as the caller gave them; the `prompt` event
    the delivery raises carries both. A fork's further round is a "fork" with
    `agent_id` naming the fork. `round_timeout_s` is a fork's or a round's bound, in
    seconds, as its asker set it: how long the adapter waits for the round's answer
    before the delivery reads `Lost` `gone`; None for the adapter's own default."""

    id: str
    text: str
    kind: str
    only_if_idle: bool = False
    refuse_draft: bool = False
    refuse_agents: bool = False
    ref: str | None = None
    by: str | None = None
    senders: tuple[str, ...] = ()
    #: A fork's further round (`fork.continue`): the agent id of the fork it continues.
    #: None for every other delivery, a new fork's included.
    agent_id: str | None = None
    #: A fork's or a round's bound in seconds, as its asker set it; None for the
    #: adapter's default, and for every delivery that is no fork.
    round_timeout_s: float | None = None
    #: A fork's name (its label in the agent list), or None to let the adapter label it.
    name: str | None = None
    #: A fresh subagent instead of a fork of the session: it starts with no context.
    fresh: bool = False
    #: A child fork's invocation id and report check, or None: the endpoint checks its
    #: round's answer before it is returned (a mapping with `invocation`, `fields`,
    #: `references`, `tries`, `nothing_found`, `deliver_nothing_found`, `cwd`).
    report: object | None = None
    #: A fork's tool-list entries (turns' one form), enforced on its agent id by the
    #: tool-list guard; empty for a fork with no list.
    tools: tuple[str, ...] = ()
    #: A fresh fork's model, as its asker set it; None for the agent's own, and for
    #: every fork (which inherits its parent's).
    model: str | None = None
    #: A new turn's sound file beside its text: the absolute path of a WAV file that
    #: `results.check_sound` passed, or None. Only a "deliver" carries one, and only on a
    #: session whose `can` had `sound` when it was recorded. The adapter judges it again
    #: where the delivery takes effect: a harness that takes no sound then refuses it
    #: `no-sound` and hands in nothing, the text neither; one that reads the file then
    #: and can't refuses it `sound-gone`. The adapter hands the path or
    #: the file's content to the harness alone, and never copies, moves or removes the
    #: file, nor puts its content into a log, an error or a record.
    sound: str | None = None


@dataclass(frozen=True)
class CommandRequest:
    """One session command handed to the adapter."""

    id: str
    name: str                    # "clear", "exit" or "compact"
    #: Stop the session's background shells once the command has taken effect.
    stop_shells: bool = False


class Harness:
    """The base an adapter builds on. Every method but `attach` is the adapter's to write."""

    #: "claude", "codex", "opencode" or "pi".
    name: str = ""
    #: What this session can do: a subset of `results.CAPABILITIES`.
    can: frozenset[str] = frozenset()
    #: The harness process's pid, which `find(harness_pid=…)` matches exactly and
    #: `find(pid=…)` may meet while walking up.
    pid: int = 0
    #: The session's working directory.
    cwd: str = ""
    #: The version of the harness-side code the endpoint talks to (the Claude runner, Pi's
    #: extension), or None.
    mod_version: str | None = None
    #: How long the core waits for `live()` before it reads the live facts as unreadable.
    live_wait_s: float = 2.0
    #: The longest a Stop can take before the harness lets it pass unanswered, or None
    #: when it sets none. The endpoint keeps its Stop bound, plus the `STOP_MARGIN_S`
    #: each layer above it waits, within it.
    stop_ceiling_s: float | None = None
    #: Whether the calls this harness gives turns' guards read when the run limit's
    #: seconds last started (`ToolCall.limit_started_at`). Where they don't, the guard
    #: counts from the turn's start, so the endpoint never starts the limit again.
    guards_read_restarts: bool = False

    def attach(self, endpoint) -> None:
        self.endpoint = endpoint

    def live(self) -> Live:
        """The live facts. The base derives the count from `agents()` and reads no box."""
        return Live.of(self.agents())

    def agents(self) -> Agents:
        """The session's subagents as the harness records them, read on every call. The
        base cannot list any: its list is not complete, which counts as busy."""
        return Agents((), complete=False, at=time.time())

    @staticmethod
    def tool_points() -> dict[str, bool]:
        """Where this harness lets turns act at a tool call and put text the model reads:
        `pre`, before the call runs (where guards run), and `after`, once it ran. The
        base has neither. A static method, so the doctor can read it off the class. A
        harness whose points depend on a file placed for the account reads it for the
        process's own environment."""
        return {"pre": False, "after": False}

    def after_tool_point(self) -> str | None:
        """Where this harness asks the `after-tool` rows: `after` where it has an
        after-tool point; else `pre`, the fallback, where it has a pre-tool point, so the
        same event fires before the call and its text goes where the pre-tool point puts
        context; else None, and no text reaches the model (a host may still tell the rows
        a call ran, observe only, with `point` `after`)."""
        points = self.tool_points()
        if points.get("after"):
            return "after"
        if points.get("pre"):
            return "pre"
        return None

    def loading(self) -> bool:
        """Whether this adapter has no accepted load to receive input."""
        return False

    def has_window(self) -> bool | None:
        """Whether a person is at the session's prompt, as the harness itself said: True
        or False, or None when it can't tell. The base can't. The `session` answer's
        `window`, left out for None."""
        return None

    def held_guards(self) -> tuple[str, ...] | None:
        """The ids of the guard table the session runs now, as this endpoint last handed
        it over, or None when that is not known. The base doesn't know. The `session`
        answer's `guards`, left out for None."""
        return None

    def recent_turns(self, count: int) -> tuple:
        """The session's last `count` turns, each a `(prompt, answer)` pair of text,
        oldest first, read live from the harness. The base gives none."""
        return ()

    def reply_text(self) -> str | None:
        """The main loop's visible assistant text in the current turn so far, read live
        from the harness; None when there is none or the harness cannot read it mid-turn.
        The base gives none."""
        return None

    def steering(self, delivery_id: str) -> None:
        """A steer is being recorded, under the endpoint's lock: no harness call here."""

    def submit(self, delivery: Delivery) -> None:
        raise NotImplementedError

    def append(self, delivery: Delivery) -> None:
        raise NotImplementedError

    def fork(self, delivery: Delivery) -> None:
        raise NotImplementedError

    def cancel_fork(self, delivery: Delivery) -> None:
        """End the fork `delivery.agent_id` names because its invocation ended."""
        raise NotImplementedError

    def command(self, request: CommandRequest) -> None:
        raise NotImplementedError

    def on_expired(self, delivery_id: str) -> None:
        pass

    def on_command_settled(self, request: CommandRequest, result) -> None:
        """A command the core accepted settled with `result`, however it settled (the
        adapter's word, a Ready, the core's bound, the endpoint's end). Called under the
        core's lock, once per command: it may write a short record, and must not wait on
        anything else."""

    def close(self) -> None:
        pass


__all__ = ["SHELL_STOP_S", "Live", "Delivery", "CommandRequest", "Harness"]
