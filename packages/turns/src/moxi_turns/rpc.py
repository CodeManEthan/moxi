"""The endpoint's caller wire: turns' methods on `moxi.ipc`, mapped to the endpoint core.

`moxi.ipc.serve` answers each connection's `rpc.hello` itself and hands every later
request here, one at a time per connection, in order. This module checks a request's
params against the contract (`contracts/socket-protocol.md`), checks the session offers
what it asks for, and calls the core (`endpoint.Endpoint`), whose answer it writes back.

The errors, each a `moxi.ipc.RpcError`: -32601 for a method turns does not have, -32602
for params that break the contract, and turns' own: `gone` (the endpoint is ending),
`capability` (the session does not offer the method or option, `data` naming it) and
`stop-handler-taken`. Every reason the session's state decides is a value instead.

A handler on the loop never waits on the harness or on a blocking write. `session`,
`deliver`, `steer`, `fork`, `fork.continue`, `stops.handle`, `stops.answer` and a `wait` with
`timeout_ms` 0 read or write the core's record and answer at once: `deliver` and `steer`
record the delivery and put its hand-off on the endpoint's ordered worker in one locked
step, before the handler's first `await`, and so do `fork` and `fork.continue`. A kept
end is written under that same step when a delivery settles there. `ack` reads and
removes kept ends in the state folder on a thread of its own. `environ`
reads the endpoint's own copy of the session's environment and answers at once.
`usage.codex_limits` and `mcp.reload` (a Codex host's) run on a thread of their own: the
first waits on one app-server request, the second on the host's MCP settle, which its
deadline bounds. `usage.codex_limits` with `cached` answers from the host's record at once.
A terminal host's `put_in` and `shown` run on a thread of their own too: each asks the
tool, or waits for its first word, within a bound short of the library's read.
`shells` reads the Codex host's memory at once. `report`, `report.accepted`, `report.ended`,
`launched` and `invocation.renew_life` read and write the endpoint's record of its
invocations and answer at once,
and `invocation` reads one invocation's state. `facts`, `agents` and `watch` await the
endpoint's bounded live read, which runs on its reader threads, so they answer within the
harness's live bound. A `wait` with
a bound or none, and a `command`, which waits for its settle, run on a thread of their
own, so the loop keeps serving every other connection while they wait.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import math
import re
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from moxi import ipc

from . import invocations, report
from .kept import RefKept
from .results import (CAPABILITIES, COMMAND_WAIT_S, COMMANDS, ENV_MAX_NAMES,
                      ERROR_CAPABILITY, ERROR_GONE, ERROR_STOP_HANDLER_TAKEN, REFUSED_GONE,
                      STOP_SHELLS_WAIT_S, Refused, check_ref)
from .results import check_sound

if TYPE_CHECKING:
    from .endpoint import Endpoint

METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
#: A name `environ` may ask: an environment variable's name.
ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
#: The longest `round_timeout_ms` a fork or a round may ask: the longest timer a
#: JavaScript runtime keeps (a runner's clock), about 24.8 days.
ROUND_TIMEOUT_MAX_MS = 2**31 - 1


def gone(reason: str | None) -> ipc.RpcError:
    return ipc.RpcError(ERROR_GONE, f"the endpoint is ending: {reason or 'it ended'}")


def lacks(capability: str) -> ipc.RpcError:
    return ipc.RpcError(ERROR_CAPABILITY, f"this session does not offer {capability}",
                        {"capability": capability})


def invalid(message: str) -> ipc.RpcError:
    return ipc.RpcError(INVALID_PARAMS, message)


class Rpc:
    """The handler `moxi.ipc.serve` calls for one endpoint: `await rpc(conn, method,
    params)`, and `rpc.on_closed(conn)` once a connection has closed."""

    def __init__(self, endpoint: Endpoint):
        self.ep = endpoint
        #: Calls waiting on a thread for their answer (`wait`, `command`). The endpoint's
        #: stop lets them answer before it closes the server.
        self.answering = 0
        self._methods: dict[str, Callable[[ipc.Connection, dict], Any]] = {
            "ack": self._ack,
            "agents": self._agents,
            "cancel": self._cancel,
            "chat": self._chat,
            "command": self._command,
            "deliver": self._deliver,
            "environ": self._env,
            "facts": self._facts,
            "fork": self._fork,
            "fork.continue": self._fork_continue,
            "invocation": self._invocation_state,
            "invocation.register": self._invocation_register,
            "invocation.renew_life": self._invocation_renew_life,
            "interaction.answer": self._interaction_answer,
            "interactions": self._interactions,
            "launched": self._launched,
            "mcp.reload": self._mcp_reload,
            "options": self._options,
            "options.set": self._options_set,
            "put_in": self._put_in,
            "relaunch.ask": self._relaunch_ask,
            "report": self._report,
            "report.accepted": self._report_accepted,
            "report.ended": self._report_ended,
            "session": self._session,
            "shells": self._shells,
            "shown": self._shown,
            "steer": self._steer,
            "stops.answer": self._stops_answer,
            "stops.handle": self._stops_handle,
            "turn.end": self._turn_end,
            "usage.codex_limits": self._codex_limits,
            "wait": self._wait,
            "watch": self._watch,
        }

    async def __call__(self, conn: ipc.Connection, method: str, params: object) -> Any:
        handler = self._methods.get(method)
        if handler is None:
            raise ipc.RpcError(METHOD_NOT_FOUND, f"method not found: {method}; turns' "
                               "methods are " + ", ".join(self._methods))
        if params is None:
            params = {}
        if not isinstance(params, dict):
            raise invalid("params is an object")
        self._alive()
        return await handler(conn, params)

    def on_closed(self, conn: ipc.Connection) -> None:
        """A connection closed: it no longer watches, and gives up the stop handler."""
        self.ep.drop_connection(conn)

    # -- the methods --------------------------------------------------------------------

    async def _session(self, conn, params: dict) -> dict:
        return self.ep.session()

    async def _interactions(self, conn, params: dict) -> dict:
        self._needs("interactions")
        return {"interactions": self.ep.interactions()}

    async def _interaction_answer(self, conn, params: dict) -> dict:
        self._needs("interactions")
        interaction = params.get("interaction")
        if not isinstance(interaction, str) or not interaction:
            raise invalid("interaction is an interaction id, a non-empty string")
        answer: dict[str, Any] = {}
        for key in ("option", "action", "content"):
            if key in params:
                answer[key] = params[key]
        return {"taken": self.ep.answer_interaction(interaction, answer)}

    async def _chat(self, conn, params: dict) -> dict:
        self._needs("chat")
        since = params.get("since", 0)
        if isinstance(since, bool) or not isinstance(since, int) or since < 0:
            raise invalid("since is a non-negative integer")
        return await self._in_thread(self.ep.chat, since)

    async def _options(self, conn, params: dict) -> dict:
        self._needs("options")
        return {"options": self.ep.options()}

    async def _options_set(self, conn, params: dict) -> dict:
        self._needs("options")
        config_id = params.get("config_id")
        if not isinstance(config_id, str) or not config_id:
            raise invalid("config_id is a non-empty string")
        if "value" not in params:
            raise invalid("value is required")
        taken = await self._in_thread(self.ep.option_set, config_id, params["value"])
        return {"taken": taken}

    async def _cancel(self, conn, params: dict) -> dict:
        self._needs("cancel")
        return {"result": await self._in_thread(self.ep.cancel)}

    async def _turn_end(self, conn, params: dict) -> dict:
        self._needs("turn-end")
        turn_id = params.get("turn_id")
        if not isinstance(turn_id, str) or not turn_id:
            raise invalid("turn_id is a non-empty string")
        return {"taken": self.ep.turn_end(turn_id)}

    async def _facts(self, conn, params: dict) -> dict:
        facts = await self.ep.facts_async()
        return facts.to_wire()

    async def _relaunch_ask(self, conn, params: dict) -> dict:
        session_id = params.get("session_id")
        if not isinstance(session_id, str) or not session_id:
            raise invalid("session_id is a non-empty string")
        at = await self._in_thread(self.ep.relaunch_asked_at, session_id)
        return {"asked_at": at}

    async def _agents(self, conn, params: dict) -> dict:
        self._needs("agents")
        agents = await self.ep.agents_async()
        return agents.to_wire()

    async def _shells(self, conn, params: dict) -> dict:
        self._needs("shells")
        read = getattr(self.ep.harness, "shells", None)
        if read is None:
            raise lacks("shells")
        return read()

    async def _deliver(self, conn, params: dict) -> dict:
        text = _text(params)
        ref = _ref(params)
        only_if_idle = _bool(params, "only_if_idle")
        if_turn_number = _opt_int(params, "if_turn_number")
        refuse_draft = _bool(params, "refuse_draft")
        refuse_agents = _bool(params, "refuse_agents")
        if not only_if_idle and (if_turn_number is not None or refuse_draft
                                 or refuse_agents):
            raise invalid("if_turn_number, refuse_draft and refuse_agents are valid only "
                          "with only_if_idle: true")
        self._needs("only-if-idle" if only_if_idle else "deliver")
        keep = self._keep(params, ref)
        sound = self._sound(params)
        placed = self._place(params, text, "deliver", ref)
        if placed is not None:
            return self._handed(placed)
        invocation = params.get("invocation")
        if invocation is not None:
            try:
                invocation = invocations.check_id(invocation)
            except ValueError as exc:
                raise invalid(f"invocation: {exc}") from None
        # Recorded, checked and handed to the worker before this handler's first await.
        with _kept_ref_invalid():
            try:
                d = self.ep.deliver(text, ref=ref, only_if_idle=only_if_idle,
                                    if_turn_number=if_turn_number,
                                    refuse_draft=refuse_draft,
                                    refuse_agents=refuse_agents, by=_by(params),
                                    senders=_senders(params), keep=keep,
                                    invocation=invocation, sound=sound)
            except ValueError as exc:
                if invocation is None:
                    raise
                raise invalid(str(exc)) from None
        await self._hook("deliver", d)
        return self._handed(d)

    async def _steer(self, conn, params: dict) -> dict:
        text = _text(params)
        ref = _ref(params)
        by, senders = _by(params), _senders(params)
        restart_limit = _bool(params, "restart_limit")
        self._needs("steer")
        placed = self._place(params, text, "steer", ref)
        if placed is not None:
            return self._handed(placed)
        d = self.ep.steer(text, ref=ref, by=by, senders=senders,
                          restart_limit=restart_limit)
        await self._hook("steer", d)
        return self._handed(d)

    async def _fork(self, conn, params: dict) -> dict:
        text = _text(params)
        ref = _ref(params)
        by = _by(params)
        if by is None:
            raise invalid("by is the asking module's name, a non-empty string")
        round_timeout_s = _round_timeout(params)
        self._needs("fork")
        keep = self._keep(params, ref)
        report = params.get("report")
        if report is not None and not isinstance(report, dict):
            raise invalid("report is a child fork's check, an object")
        tools = params.get("tools")
        if tools is not None and (not isinstance(tools, list)
                                  or not all(isinstance(t, str) for t in tools)):
            raise invalid("tools is a fork's tool list, a list of entries")
        with _kept_ref_invalid():
            d = self.ep.fork(text, ref=ref, by=by, keep=keep,
                             round_timeout_s=round_timeout_s,
                             name=_opt_str(params, "name"),
                             fresh=_bool(params, "fresh"), report=report,
                             tools=tuple(tools or ()),
                             model=_opt_str(params, "model"))
        await self._hook("fork", d)
        return self._handed(d)

    async def _fork_continue(self, conn, params: dict) -> dict:
        of = params.get("delivery")
        if not isinstance(of, str) or not of:
            raise invalid("delivery is the fork's delivery id, a non-empty string")
        text = _text(params)
        ref = _ref(params)
        round_timeout_s = _round_timeout(params)
        self._needs("fork")
        keep = self._keep(params, ref)
        with _kept_ref_invalid():
            d = self.ep.fork_continue(of, text, ref=ref, keep=keep,
                                      round_timeout_s=round_timeout_s)
        await self._hook("fork.continue", d)
        return self._handed(d)

    async def _in_thread(self, fn: Callable[..., Any], *args: Any) -> Any:
        """`in_thread`, counted in `answering` until its result is back on the loop. The
        handler's answer is queued in the same step, with no await after this one."""
        self.answering += 1
        try:
            return await in_thread(fn, *args)
        finally:
            self.answering -= 1

    async def _hook(self, method: str, d) -> None:
        hook = self.ep.answer_hook
        if hook is not None:
            await hook(method, d)

    async def _wait(self, conn, params: dict) -> dict:
        delivery = params.get("delivery")
        ref = _ref(params)
        if delivery is not None and not isinstance(delivery, str):
            raise invalid("delivery is a delivery's id, a string")
        if (delivery is None) == (ref is None):
            raise invalid("wait takes exactly one of delivery and ref")
        until = params.get("until")
        if until not in ("started", "ended"):
            raise invalid('until is "started" or "ended"')
        timeout = _timeout_ms(params)
        if delivery is not None:
            if timeout == 0:
                value = self.ep.wait(delivery, until, 0)
            else:
                value = await self._in_thread(self.ep.wait, delivery, until, timeout)
            return _waited(value)
        if timeout == 0:
            delivery, value = self.ep.wait_ref(ref, until, 0)
        else:
            delivery, value = await self._in_thread(self.ep.wait_ref, ref, until, timeout)
        return {"delivery": delivery, **_waited(value)}

    async def _ack(self, conn, params: dict) -> dict:
        ref = _ref(params)
        if ref is None:
            raise invalid("ref is the kept delivery's ref, a string")
        self._needs("keep")
        # Reads and removes files in the state folder: on a thread, off the loop.
        removed = await self._in_thread(self.ep.ack, ref)
        return {"ref": ref, "removed": removed}

    def _keep(self, params: dict, ref: str | None) -> bool:
        """The `keep` param: true needs a `ref` and the `keep` capability."""
        keep = _bool(params, "keep")
        if keep and ref is None:
            raise invalid("keep needs a ref: a kept end is read and acked by its ref")
        if keep:
            self._needs("keep")
        return keep

    def _sound(self, params: dict) -> str | None:
        """The `sound` param: a WAV file's absolute path, which needs the `sound`
        capability as the session offers it now; the file is checked before anything is
        recorded, and a file that fails is invalid params with its own sentence."""
        sound = params.get("sound")
        if sound is None:
            return None
        if not isinstance(sound, str):
            raise invalid("sound is the path of a WAV file")
        self._needs("sound")
        if params.get("report") is not None:
            raise invalid("sound is not valid beside report")
        try:
            return str(check_sound(sound))
        except ValueError as exc:
            raise invalid(str(exc)) from None

    async def _command(self, conn, params: dict) -> dict:
        name = params.get("name")
        if name not in COMMANDS:
            raise invalid("name is one of " + ", ".join(COMMANDS))
        if_turn_number = _opt_int(params, "if_turn_number")
        timeout = _timeout_ms(params)
        if "stop_shells" in params and name == "exit":
            raise invalid("stop_shells is valid with clear and compact only")
        stop_shells = _bool(params, "stop_shells")
        self._needs(name)
        if stop_shells:
            self._needs("stop-shells")
        if timeout is None:
            timeout = COMMAND_WAIT_S[name] + (STOP_SHELLS_WAIT_S if stop_shells else 0)
        result = await self._in_thread(lambda: self.ep.command(
            name, if_turn_number=if_turn_number, timeout=timeout, stop_shells=stop_shells))
        if isinstance(result, Refused) and result.reason == REFUSED_GONE:
            raise gone(self.ep.gone_reason)
        return {"result": result.to_wire()}

    async def _watch(self, conn, params: dict) -> dict:
        first = self.ep.reading()
        live, why = await self.ep.live_read_async()
        # Then, with no await between: the facts and the subscription in one hold of the
        # endpoint's lock, and the answer queued before any notification after it.
        facts = self.ep.watch(conn, first, live, live_error=why)
        if facts is None:
            raise gone(self.ep.gone_reason)
        return {"facts": facts.to_wire()}

    async def _stops_handle(self, conn, params: dict) -> dict:
        self._needs("stop-handler")
        taken = self.ep.handle_stops(conn)
        if taken is None:
            raise gone(self.ep.gone_reason)
        if not taken:
            raise ipc.RpcError(ERROR_STOP_HANDLER_TAKEN,
                               "another connection handles this session's stops")
        return {}

    async def _stops_answer(self, conn, params: dict) -> dict:
        ask = params.get("ask")
        if isinstance(ask, bool) or not isinstance(ask, int):
            raise invalid("ask is the stop.asked notification's ask, an integer")
        if "reason" not in params:
            raise invalid("reason is a string, or null to let the turn end")
        reason = params["reason"]
        if reason is not None and not isinstance(reason, str):
            raise invalid("reason is a string, or null to let the turn end")
        return {"taken": self.ep.stop_answer(ask, reason)}

    def _place(self, params: dict, text: str, kind: str, ref: str | None):
        """A hand-in carrying a child's report (`report`, its invocation id): the
        endpoint's placement, or None when the hand-in goes its own way."""
        if params.get("report") is None:
            return None
        try:
            invocation = invocations.check_id(params.get("report"))
        except ValueError as exc:
            raise invalid(f"report: {exc}") from None
        report_kind = params.get("report_kind", "report")
        if report_kind not in ("report", "finding"):
            raise invalid("report_kind is report or finding")
        return self.ep.place_report(invocation, text, kind=kind, report_kind=report_kind,
                                    ref=ref, by=_by(params), senders=_senders(params))

    async def _report_accepted(self, conn, params: dict) -> dict:
        return self.ep.invocations.accepted(_invocation(params))

    async def _report_ended(self, conn, params: dict) -> dict:
        invocation = _invocation(params)
        end = params.get("end")
        if end not in invocations.ENDS:
            raise invalid("end is one of " + ", ".join(invocations.ENDS))
        reason = _opt_str(params, "reason")
        return self.ep.invocations.ended(invocation, end, reason, by=_opt_str(params, "by"))

    async def _invocation_state(self, conn, params: dict) -> dict:
        return self.ep.invocations.state(_invocation(params))

    async def _invocation_register(self, conn, params: dict) -> dict:
        invocation = _invocation(params)
        child = params.get("child")
        if not isinstance(child, str) or not child:
            raise invalid("child is the child's name, a non-empty string")
        keep_open = params.get("keep_open", False)
        if not isinstance(keep_open, bool):
            raise invalid("keep_open is true or false")
        lost_notice = params.get("lost_notice")
        if lost_notice is not None and not isinstance(lost_notice, str):
            raise invalid("lost_notice is a string")
        try:
            return self.ep.register_child(
                invocation, child, hold=str(params.get("hold") or "none"),
                wait_s=float(params.get("wait_s") or 0),
                launch_s=(float(params["launch_s"]) if params.get("launch_s") is not None
                          else None),
                life_s=(float(params["life_s"]) if params.get("life_s") is not None
                        else None),
                lifetime=str(params.get("lifetime") or "until-report"),
                delivery=str(params.get("delivery") or "while-running"),
                late_report=str(params.get("late_report") or "at-once"),
                keep_open=keep_open, lost_notice=lost_notice or "")
        except (ValueError, TypeError) as exc:
            raise invalid(str(exc)) from None

    async def _launched(self, conn, params: dict) -> dict:
        invocation = _invocation(params)
        return self.ep.invocations.launched(invocation, _opt_str(params, "launch"),
                                            session_id=_opt_str(params, "session_id"))

    async def _invocation_renew_life(self, conn, params: dict) -> dict:
        return self.ep.invocations.renew_life(_invocation(params),
                                              check_only=_bool(params, "check_only"))

    async def _report(self, conn, params: dict) -> dict:
        """A report, a finding (with its `topic`), the named `topics`, or a topic's
        done line (`topic` with `done`); the last two take no `text`."""
        topics = _opt_str(params, "topics")
        topic = _opt_str(params, "topic")
        finding, done = _bool(params, "finding"), _bool(params, "done")
        text = params.get("text")
        if topics is not None or done:
            if text is not None or finding or (topics is not None) == done \
                    or (topic is None) == done:
                raise invalid("topics takes no text, topic or finding, and done takes "
                              "a topic alone")
        else:
            if not isinstance(text, str) or not text.strip() \
                    or len(text) > report.TEXT_MAX:
                raise invalid(f"text is a non-empty report of at most {report.TEXT_MAX} "
                              "characters")
            if topic is not None and not finding:
                raise invalid("topic names a finding's topic, so it needs finding")
        reporter = self.ep.reporter
        if reporter is None:
            return {"held": False, "reason": report.NO_REPORT_OWED, "invocation": None}
        try:
            if topics is not None:
                answer = reporter.name_topics(topics)
            elif done:
                answer = reporter.topic_done(topic)
            elif finding:
                answer = reporter.finding(text, topic=topic)
            else:
                answer = self.ep.hold_report(text)
        except report.NoReportOwed:
            return {"held": False, "reason": report.NO_REPORT_OWED,
                    "invocation": reporter.duty.invocation}
        except ValueError as exc:
            return {"held": False, "reason": str(exc),
                    "invocation": reporter.duty.invocation}
        return {"held": True, "reason": answer, "invocation": reporter.duty.invocation}

    async def _env(self, conn, params: dict) -> dict:
        """The named variables in the endpoint's copy of the session's environment, null
        for one that is unset. Only the names asked; no other process is read."""
        names = params.get("names")
        if not isinstance(names, list):
            raise invalid("names is a list of environment variable names")
        if len(names) > ENV_MAX_NAMES:
            raise invalid(f"names lists at most {ENV_MAX_NAMES} names")
        for name in names:
            if not isinstance(name, str) or not ENV_NAME.fullmatch(name):
                raise invalid(f"{name!r} is not an environment variable name "
                              "([A-Za-z_][A-Za-z0-9_]*)")
        self._needs("environ")
        env = self.ep.env
        return {"values": {name: env.get(name) for name in names}}

    async def _put_in(self, conn, params: dict) -> dict:
        """A terminal host's `put_in`: a text with its ref goes in by the tool's own way,
        or, with neither, the host says whether one could. On a thread of its own: the
        host asks the tool and waits a short while for its first word."""
        text = params.get("text")
        if text is not None:
            text = _text(params)
        ref = _ref(params)
        if (text is None) != (ref is None):
            raise invalid("put_in takes a text with its ref, or neither")
        sender = _by(params, "sender")
        self._needs("put-in")
        put = getattr(self.ep.harness, "put_in", None)
        if put is None:
            raise lacks("put-in")
        return (await self._in_thread(put, text, ref, sender)).to_wire()

    async def _shown(self, conn, params: dict) -> dict:
        """A terminal host's `shown`: whether the text put in under `ref` showed."""
        ref = _ref(params)
        if ref is None:
            raise invalid("ref is the put-in text's ref, a string")
        self._needs("put-in")
        read = getattr(self.ep.harness, "shown", None)
        if read is None:
            raise lacks("put-in")
        return (await self._in_thread(read, ref)).to_wire()

    async def _codex_limits(self, conn, params: dict) -> dict:
        """A Codex host's rate-limits reading: read now on its app-server, or with
        `cached` the last one it saw."""
        cached = _bool(params, "cached")
        self._needs("usage")
        read = getattr(self.ep.harness, "codex_limits", None)
        if read is None:
            raise ipc.RpcError(ERROR_CAPABILITY, f"this {self.ep.harness.name} session "
                               "does not offer usage.codex_limits", {"capability": "usage"})
        if cached:
            return read(cached=True)
        return await self._in_thread(read)

    async def _mcp_reload(self, conn, params: dict) -> dict:
        """A Codex host's MCP settle: `{reloaded, servers}` once it ends or its deadline
        passes."""
        self._needs("mcp-token")
        settle = getattr(self.ep.harness, "mcp_reload", None)
        if settle is None:
            raise lacks("mcp-token")
        return await self._in_thread(settle)

    # -- checks -------------------------------------------------------------------------

    def _alive(self) -> None:
        if self.ep.is_gone:
            raise gone(self.ep.gone_reason)

    def _needs(self, capability: str) -> None:
        if capability not in self.ep.capabilities:
            raise lacks(capability)

    def _handed(self, d) -> dict:
        """A `deliver` or `steer` answer: the delivery's id, the caller's ref echoed, and
        the refusal the endpoint decided from its own record, when it did. A steer asked
        with `restart_limit` adds `limit_restarted`."""
        early = d.early
        if isinstance(early, Refused) and early.reason == REFUSED_GONE:
            raise gone(self.ep.gone_reason)
        answer: dict[str, Any] = {"delivery": d.id, "ref": d.ref}
        if early is not None:
            answer["result"] = d.stamp(early).to_wire()
        if d.limit_restarted is not None:
            answer["limit_restarted"] = d.limit_restarted
        return answer


def capabilities(can) -> tuple[str, ...]:
    """The capabilities a harness's `can` offers, in the contract's order. Names the
    contract does not have are left out."""
    return tuple(name for name in CAPABILITIES if name in can)


def _waited(value) -> dict:
    return {"pending": True} if value is None else {"result": value.to_wire()}


def _text(params: dict) -> str:
    text = params.get("text")
    if not isinstance(text, str) or not text:
        raise invalid("text is a non-empty string")
    return text


def _ref(params: dict) -> str | None:
    try:
        return check_ref(params.get("ref"))
    except ValueError as exc:
        raise invalid(str(exc)) from None


def _by(params: dict, key: str = "by") -> str | None:
    """`by` (or `key`): the module that asked, a non-empty string, or absent."""
    value = params.get(key)
    if value is not None and (not isinstance(value, str) or not value):
        raise invalid(f"{key} is a non-empty string or null")
    return value


def _senders(params: dict) -> tuple[str, ...]:
    """`senders`: the names the text speaks for, a list of non-empty strings."""
    value = params.get("senders")
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise invalid("senders is a list of non-empty strings")
    return tuple(value)


def _invocation(params: dict) -> str:
    try:
        return invocations.check_id(params.get("invocation"))
    except ValueError as exc:
        raise invalid(str(exc)) from None


def _opt_str(params: dict, key: str) -> str | None:
    value = params.get(key)
    if value is not None and (not isinstance(value, str) or len(value) > 4096):
        raise invalid(f"{key} is a string of at most 4096 characters, or null")
    return value


def _bool(params: dict, key: str) -> bool:
    value = params.get(key, False)
    if not isinstance(value, bool):
        raise invalid(f"{key} is true or false")
    return value


def _opt_int(params: dict, key: str) -> int | None:
    value = params.get(key)
    if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
        raise invalid(f"{key} is an integer or null")
    return value


def _timeout_ms(params: dict) -> float | None:
    """`timeout_ms` in seconds: None when absent or null."""
    value = params.get("timeout_ms")
    if value is None:
        return None
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value < 0):
        raise invalid("timeout_ms is a number of milliseconds of at least 0, or null")
    return value / 1000


@contextlib.contextmanager
def _kept_ref_invalid():
    """A `keep` under a `ref` a kept end still holds is invalid params, its reason the
    endpoint's."""
    try:
        yield
    except RefKept as exc:
        raise invalid(str(exc)) from None


def _round_timeout(params: dict) -> float | None:
    """`round_timeout_ms` in seconds: None when absent or null."""
    value = params.get("round_timeout_ms")
    if value is None:
        return None
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or not 0 < value <= ROUND_TIMEOUT_MAX_MS):
        raise invalid("round_timeout_ms is a number of milliseconds above 0 and at most "
                      f"{ROUND_TIMEOUT_MAX_MS}, or null")
    return value / 1000


def in_thread(fn: Callable[..., Any], *args: Any) -> asyncio.Future:
    """Run `fn(*args)` on a thread of its own and give the loop a future of its result.

    Not the loop's executor: a `wait` with no bound holds its thread for as long as it
    waits, and no number of such waits may hold up another caller's call.
    """
    loop = asyncio.get_running_loop()
    future = loop.create_future()

    def settle(*, ok: bool, value: Any) -> None:
        if future.done():
            return
        if ok:
            future.set_result(value)
        else:
            future.set_exception(value)

    def run() -> None:
        try:
            value, ok = fn(*args), True
        except BaseException as exc:  # noqa: BLE001 - handed to the loop to raise there
            value, ok = exc, False
        with contextlib.suppress(RuntimeError):     # the loop has closed
            loop.call_soon_threadsafe(functools.partial(settle, ok=ok, value=value))

    threading.Thread(target=run, daemon=True, name="turns-endpoint-call").start()
    return future


__all__ = ["Rpc", "capabilities", "in_thread", "COMMAND_WAIT_S", "STOP_SHELLS_WAIT_S"]
