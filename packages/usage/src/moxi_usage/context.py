"""How full a session's context is: `context(session_id)`, read through sessions alone.

sessions finds the session's records (`find`), and for an agent its own file among the
session's subagents (`subagents`); `last_context` reads that source's newest size back
from its end, the size the harness wrote, cached tokens included. On most harnesses that
is the input tokens of the newest request on the source's own chain (a synthetic request
passed over): on a main session its own, on an agent's file the agent's, the whole prompt.
On Grok Build it is the newest tool call's size, which holds that model call's output
too, since Grok writes a request only when a turn ends, as a sum over the turn. The
window is the one the harness reported on the newest request (`last_request`) when it
wrote one, else the model table's (`models.context_window`) for the model that request
names; on Grok that is the last finished turn's.

This needs no turns: the read is a few blocks from the end of one file.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from moxi_sessions.api import UNKNOWN

from . import harnesses

#: The harnesses asked, in order, when the caller names none.
HARNESSES = harnesses.SESSIONS
#: How deep `context` looks for an agent among nested subagents (Codex and OpenCode list
#: only a session's direct children).
AGENT_DEPTH = 8
#: Why a Grok session has no context yet: its sizes are on its tool calls.
NO_CALL = "the session has made no tool call yet"
#: Why the window is unknown when no request names the model (a Grok session in its
#: first turn).
NO_MODEL = "no request names the model yet, so its window is unknown"


@dataclass(frozen=True)
class Context:
    """One session's or agent's context.

    `tokens` is the newest size (`last_context`), `window` the model's context window,
    `percent` the share of the window used (0-100); each is `UNKNOWN` when it cannot be
    said, and `reason` then says why. `model` (the newest request's), `request_time` (the
    time of the record the size stands on, in epoch seconds) and `path` (the source read)
    describe what was read, and `harness` is the harness that held
    the session (None when none did, or more than one did). `found` is false when the
    session is in no harness asked or in more than one, or the agent is not among its
    subagents; `reason` then says which, naming the harnesses asked or, for a session in
    more than one, each harness and the path of each record it holds."""

    session_id: str
    harness: str | None
    agent_id: str | None = None
    tokens: Any = UNKNOWN
    window: Any = UNKNOWN
    percent: Any = UNKNOWN
    model: Any = UNKNOWN
    request_time: Any = UNKNOWN
    path: str | None = None
    reason: str | None = None
    found: bool = True

    @property
    def known(self) -> bool:
        """True when the context's size is known."""
        return self.tokens is not UNKNOWN

    def text(self) -> str:
        """`context 412,330 / 1,000,000 (41%)`, the denominator always printed."""
        if self.tokens is UNKNOWN:
            return f"context unknown: {self.reason}"
        if self.window is UNKNOWN:
            return f"context {self.tokens:,} / window unknown"
        return f"context {self.tokens:,} / {self.window:,} ({self.percent:.0f}%)"

    def as_dict(self) -> dict[str, Any]:
        """JSON-ready: an `UNKNOWN` fact is left out and named in `"unknown"`."""
        out: dict[str, Any] = {"session_id": self.session_id, "harness": self.harness,
                               "agent_id": self.agent_id, "path": self.path,
                               "found": self.found}
        unknown = []
        for name in ("tokens", "window", "percent", "model", "request_time"):
            value = getattr(self, name)
            if value is UNKNOWN:
                unknown.append(name)
            else:
                out[name] = value
        if self.reason is not None:
            out["reason"] = self.reason
        out["text"] = self.text()
        if unknown:
            out["unknown"] = unknown
        return out


def _known_text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _source(sessions: Any, session_id: str, harness: str | None, *,
            session_roots: Mapping[str, Any] | None = None
            ) -> tuple[Any, str | None, str]:
    """The session's source, the harness that held it, and why there is none. With no
    `harness` every harness is asked, and an id more than one holds is refused, naming
    each harness and the path of each record it holds, rather than guessed at."""
    asked = HARNESSES if harness is None else (harness,)
    reasons = []
    readable: list[tuple[str, Any]] = []
    holders = []
    for name in asked:
        root = session_roots.get(name) if session_roots is not None else None
        found = sessions.find(name, session_id, root=root)
        if found.hits:
            paths = ", ".join(str(hit.source.path) for hit in found.hits)
            holders.append(f"{name} at {paths}")
        hits = [hit for hit in found.hits if not hit.compressed]
        if hits:
            readable.append((name, hits[0].source))
            continue
        if found.hits:
            reasons.append(f"{name} holds it only compressed, which sessions does not read")
            continue
        said = sorted({probe.outcome for probe in found.probes if probe.outcome != "miss"})
        if said:
            reasons.append(f"{name}: {'; '.join(said)}")
    if len(holders) > 1:
        return None, None, (f"session {session_id} is in more than one harness "
                            f"({'; '.join(holders)}); give --harness")
    if readable:
        name, source = readable[0]
        return source, name, ""
    where = harness or ", ".join(HARNESSES)
    why = f"no session {session_id} found in {where}"
    if reasons:
        why += f" ({'; '.join(reasons)})"
    return None, None, why


def _agent(sessions: Any, source: Any, agent_id: str) -> tuple[Any, str]:
    """The agent's own source among the session's subagents, or None and why."""
    seen: set[str] = set()
    level = [source]
    problems: list[str] = []
    for _ in range(AGENT_DEPTH):
        nested = []
        for parent in level:
            listing = sessions.subagents(parent)
            if listing.state in ("unreadable", "unsupported"):
                problems.append(f"{listing.state}: {listing.reason}")
                continue
            for entry in listing:
                if entry.agent_id == agent_id:
                    return entry, ""
                if entry.agent_id not in seen:
                    seen.add(entry.agent_id)
                    nested.append(entry)
        if not nested:
            break
        level = nested
    why = f"no agent {agent_id} found among the session's subagents"
    if problems:
        why += f" ({'; '.join(problems)})"
    return None, why


def context(session_id: str, *, harness: str | None = None, agent_id: str | None = None,
            env: Mapping[str, str] | None = None,
            session_roots: Mapping[str, Any] | None = None) -> Context:
    """The context of `session_id` (or of its agent `agent_id`), from its newest size.

    `harness` is one of `HARNESSES`; None asks each, and a session more than
    one holds is not found. A session or agent that cannot be found or read, a source
    whose size should be there and isn't, or a source with no size yet, gives a `Context` whose `tokens` is `UNKNOWN`, with the reason;
    one not found, or held by more than one harness, has `found` false. Raises
    `moxi.config.ConfigError` when sessions' or usage's config cannot be read."""
    from moxi_sessions import api as sessions

    from .models import context_window

    if harness is not None and harness not in HARNESSES:
        raise ValueError(f"{harness!r} is not a harness ({', '.join(HARNESSES)})")
    source, held_by, why = _source(
        sessions, session_id, harness, session_roots=session_roots)
    if source is None:
        return Context(session_id, None, agent_id, reason=why, found=False)
    if agent_id is not None:
        source, why = _agent(sessions, source, agent_id)
        if source is None:
            return Context(session_id, held_by, agent_id, reason=why, found=False)
    path = getattr(getattr(source, "source", source), "path", None)
    try:
        size = sessions.last_context(source)
        last = sessions.last_request(source) if size.tokens is not None else None
    except (sessions.Unreadable, OSError) as exc:
        return Context(session_id, held_by, agent_id, path=path,
                       reason=f"the session's records cannot be read: {exc}")
    if size.tokens is None:
        kind = "tool call" if size.holds_output else "request"
        said = (f"the read reached its limit before a {kind}" if size.ended == "limit"
                else NO_CALL if size.holds_output else "the session holds no request yet")
        return Context(session_id, held_by, agent_id, path=path, reason=said)
    tokens = size.tokens
    request = last.request if last is not None else None
    model = provider = reported = None
    if request is not None:
        model = _known_text(request.model) or _known_text(request.response_model)
        provider, reported = request.provider, request.context_window
    window = context_window(model or UNKNOWN, reported, provider=provider, env=env)
    percent = UNKNOWN
    reason = None
    if window is UNKNOWN:
        reason = (f"the model table gives no window for {model}" if model
                  else "the newest request names no model, so its window is unknown"
                  if request is not None else NO_MODEL)
    else:
        percent = 100.0 * tokens / window
    return Context(session_id, held_by, agent_id, tokens=tokens, window=window,
                   percent=percent, model=model or UNKNOWN, request_time=size.time,
                   path=path, reason=reason)


__all__ = ["Context", "context", "HARNESSES"]
