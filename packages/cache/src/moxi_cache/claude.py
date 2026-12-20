"""The Claude clock: the end of a session's last request, read from its own transcript.

**The clock** is the session's main conversation: the time of the newest request record
of its transcript whose `sidechain` and `synthetic` are both false. A request is an
`assistant` line with a `usage` dict, one record per request, from its newest line; a
synthetic one is a request Claude Code made up itself (model `<synthetic>`). A subagent
writes its own file and its lines are sidechain, so a subagent's work never moves it.
cache finds the file through sessions (`find`) and reads its requests backwards
(`records_back`), an unterminated last line included, and judges each request itself. The
clock reads young by the length of the last response, because the stamp is written when a
response ends and the lifetime runs from when the request started; a read inside that
margin past the lifetime reads warm. Declared.

**How long the last response took** (`response_s`). The same backward read goes on past
the clock request to the input it answered: the newest prompt or tool result of the main
conversation older than the request's own lines and newer than the request before it. A
tool result written among the request's lines (a tool that ran while the response
streamed) is passed over, since a line of the request older than it shows the request
had already started. A read that reaches its byte limit before the request before it
finds none. `response_s` is the clock request's stamp minus that input's.

**What each ending of the read means.** The newest request that meets the rule is the
clock; one with no readable stamp is `unknown`. A read that ended at the start of the file
with no such request is `fresh`, unless a line on the way would not parse (a `malformed`
record), which is `unknown`. A read that ended at its byte limit with no such request is
`unknown`, never `fresh`: a long tail with no request is not evidence of no request.

**`fresh` needs positive evidence.** The absence of evidence is `unknown`. Three things
are evidence: (1) a transcript found and read to its start, with no request that meets the
rule; (2) the caller's word that its next delivery starts a new session, with no session
id (`new_session`); (3) no transcript, on the session's own word: the caller passed the
root the session itself stated (`projects_root`), that root was read and holds no file for
the id, and no prompt or turn end has been seen in the session (`turned` false). A Claude
session writes no transcript until its first prompt. A missing transcript with anything
less is `unknown`, and its reason names the root searched. For a session that stated no
root, cache reads under sessions' root for it (config `claude.projects`).

**The lifetime** comes from the cache tier the requests wrote. Every request says how much
it wrote for five minutes and how much for an hour (`cache_creation_5m_input_tokens`,
`cache_creation_1h_input_tokens`); a count above zero names that tier. The lifetime is the
tier of the newest request that meets the rule and names a tier, at or before the clock
request: one hour or five minutes, the shorter when a request wrote both. A request that
only read the cache wrote no tier, so when the clock request names none the same backward
read goes on past it, within the same byte limit, to the first request that does. A read
that reaches the start or the limit with no tiered request uses config
`claude.ttl_s`, and the `Clock` says which it used (`ttl_source`).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from moxi_sessions.api import Source, find, records_back
from moxi_sessions.api import claude as transcripts
from moxi_sessions.api import projects_root as sessions_projects_root
from moxi_sessions.api import subagents as sessions_subagents

from . import clock as _clock
from .clock import (COLD, FRESH, READ, TTL_CONFIG, TTL_TIER, WARM, Clock, Requests,
                    SubagentRequest, bad_id, future_stamp, unknown, unknown_requests)

HARNESS = "claude"

#: The two tiers a request can write, by the request field that counts each, and their
#: lifetimes.
TIER_1H = ("cache_creation_1h_input_tokens", 3600)
TIER_5M = ("cache_creation_5m_input_tokens", 300)

#: A subagent listing's states (sessions' `SubagentListing.state`) that read as a
#: listing: the subagents found, and none.
LISTED, NONE = "listed", "none"

#: The reason a read with no session id is `unknown`.
NO_SESSION_YET = "no session id reported yet"

#: The record kinds the clock reads. A line that will not parse is asked for too: with
#: requests alone the read would pass it by unseen, and a read to the start past one is
#: not evidence of no request. Messages, tool calls and tool results find the input the
#: clock request answered.
KINDS = frozenset({"request", "malformed", "message", "tool_call", "tool_result"})

#: The record kinds a subagent's read asks for: its requests, and a line that will not
#: parse, for the reason the clock asks for one.
SUBAGENT_KINDS = frozenset({"malformed", "request"})


def _count(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def tier_of(request) -> int | None:
    """The lifetime, in seconds, of the cache tier a request wrote; None when it wrote
    none. The shorter when it wrote both."""
    found = [seconds for field, seconds in (TIER_5M, TIER_1H)
             if _count(getattr(request, field, None))]
    return min(found) if found else None


def _meets(record) -> bool:
    """The clock's rule: a request of the main conversation, not one Claude Code made up."""
    return (record.kind == "request" and record.sidechain is not True
            and record.synthetic is not True)


def _stamp(record) -> float | None:
    return record.time if isinstance(record.time, (int, float)) else None


def _main(record) -> bool:
    """A record of the main conversation: a subagent's line carries its id."""
    return record.agent_id is None and getattr(record, "sidechain", None) is not True


class _Input:
    """The search, newest first past the clock request, for the input it answered.

    Holds the newest input seen since the last line of the clock request; a line of it
    older than that input clears it, and the request before it ends the search."""

    def __init__(self, request_id: str):
        self.request_id = request_id
        self.found = None
        self.done = False

    def feed(self, record) -> None:
        if self.done or not _main(record):
            return
        if record.kind == "request":
            if record.request_id != self.request_id:
                self.done = True
        elif _clock.is_output(record):
            self.found = None
        elif _clock.is_input(record) and self.found is None:
            self.found = record

    def stamp(self, ended: str | None) -> float | None:
        """The input's stamp; at the read's end, only when it reached the file's start."""
        if not self.done and ended != "start":
            return None
        return None if self.found is None else _stamp(self.found)


@dataclass(frozen=True)
class Read:
    """What one backward read of a transcript found.

    `outcome` is `clock` (with `ts`, and `tier` when a request at or before the clock
    request named one), `none` (read to the start, no request meets the rule), `limit`
    (the limit stopped the read with no such request), `nostamp` (the newest such request
    has no readable stamp) or `malformed` (read to the start, no such request, and a line
    that would not parse). `tier_ended` says how the tier read ended when the clock
    request named none: `start` or `limit`. `input_ts` is the stamp of the input the clock
    request answered, None when the read found none."""

    outcome: str
    ts: float | None = None
    tier: int | None = None
    tier_ended: str | None = None
    input_ts: float | None = None


def last_request(path, *, limit: int | None = None) -> Read:
    """Read a transcript backwards to its clock request, and past it to the tier and the
    input the request answered. Raises OSError on a read that fails."""
    limit = _clock.CLOCK_SCAN_LIMIT if limit is None else limit
    malformed = False
    with records_back(Source(HARNESS, str(path), None, None), kinds=KINDS,
                      block=_clock.CLOCK_BLOCK, limit=limit) as back:
        records = iter(back)
        for record in records:
            if record.kind == "malformed":
                malformed = True
                continue
            if not _meets(record):
                continue
            ts = _stamp(record)
            if ts is None:
                return Read("nostamp")
            tier = tier_of(record)
            search = _Input(record.request_id)
            for older in records:
                search.feed(older)
                if tier is None and _meets(older):
                    tier = tier_of(older)
                if tier is not None and search.done:
                    return Read("clock", ts, tier, input_ts=search.stamp(None))
            return Read("clock", ts, tier,
                        tier_ended=back.ended if tier is None else None,
                        input_ts=search.stamp(back.ended))
        if back.ended == "limit":
            return Read("limit")
    return Read("malformed") if malformed else Read("none")


def _root(projects_root) -> Path | str:
    """The projects root to read under: the one the session stated, else sessions' root
    for a session that stated none; the reason as a string when sessions' config can't
    be read."""
    if projects_root:
        return Path(projects_root)
    from moxi.config import ConfigError

    try:
        return Path(sessions_projects_root(None))
    except ConfigError as exc:
        return f"sessions' config could not be read ({exc})"


def read(session_id, *, now: float, projects_root=None, turned: bool = True,
         new_session: bool = False) -> Clock:
    """One Claude session's clock. Raises nothing the caller does not catch."""
    if not session_id:
        if new_session:
            return Clock(FRESH)          # the caller's next delivery starts a new session
        return unknown(_clock.NO_SESSION_YET, NO_SESSION_YET)
    if not isinstance(session_id, str) or not transcripts.SAFE_ID_RE.match(session_id):
        return bad_id("session id", session_id)
    own = bool(projects_root)
    root = _root(projects_root)
    if isinstance(root, str):
        return unknown(_clock.CONFIG_ERROR, root)
    located = find(HARNESS, session_id, root=root)
    if not located.found:
        readable = located.probes[0].outcome == transcripts.MISS
        if own and readable and not turned:
            return Clock(FRESH)          # no transcript, on the session's own word
        where = root if readable else f"{root} (missing or unreadable)"
        return unknown(_clock.NO_RECORD, f"no transcript for session {session_id} under "
                                         f"{where}, and nothing shows it has made no "
                                         "request")
    try:
        found = last_request(located.hits[0].source.path)
    except OSError as exc:
        return unknown(_clock.UNREADABLE,
                       f"the transcript could not be read ({exc.strerror or exc})")
    if found.outcome == "none":
        return Clock(FRESH)              # read whole, and no request in it
    if found.outcome == "limit":
        return unknown(_clock.SCAN_LIMIT,
                       f"no request found in the last "
                       f"{_clock.CLOCK_SCAN_LIMIT // (1024 * 1024)} MB of the transcript")
    if found.outcome == "nostamp":
        return unknown(_clock.NO_STAMP, "the transcript's last request has no readable time")
    if found.outcome == "malformed":
        return unknown(_clock.MALFORMED, "the transcript has lines that will not parse and "
                                         "no request that can be read")
    skew = future_stamp(found.ts, now)
    if skew:
        return unknown(_clock.FUTURE_STAMP, skew)
    if found.tier is not None:
        ttl, source = found.tier, TTL_TIER
    else:
        from moxi.config import ConfigError

        from .settings import current

        try:
            ttl, source = current()["claude.ttl_s"], TTL_CONFIG
        except ConfigError as exc:
            return unknown(_clock.CONFIG_ERROR, f"cache's config could not be read ({exc})")
    age = max(0.0, now - found.ts)
    return Clock(COLD if age >= ttl else WARM, age_s=age, ttl_s=ttl,
                 ttl_source=source, response_s=_clock.response_span(found.ts, found.input_ts))


# --------------------------------------------------------------------- newest requests

def last_requests(session_id, *, now: float, projects_root=None) -> Requests:
    """The times of a Claude session's newest requests: its main conversation's (the
    clock's request, by `last_request` above) and each subagent's, the newest request of
    its file, read backwards through sessions (`subagents`, and `records_back` on each
    subagent's file, a synthetic request passed over as the clock passes it). Raises
    nothing the caller does not catch.

    `unknown` when a request can't be ruled out: no session id or a bad one, no
    transcript under the root (`projects_root`, else sessions' root), a transcript or a
    subagent's file that can't be read or read to a request or its start, one read to
    its start past a line that will not parse with no request, a request with no
    readable time or stamped too far after `now`, or the subagents (or a part of them)
    that can't be listed. A session with no subagents is a `read` with none."""
    if not session_id:
        return unknown_requests(_clock.NO_SESSION_YET, NO_SESSION_YET)
    if not isinstance(session_id, str) or not transcripts.SAFE_ID_RE.match(session_id):
        return unknown_requests(_clock.BAD_ID, f"the session id {session_id!r} is not one "
                                               "that can be looked up")
    root = _root(projects_root)
    if isinstance(root, str):
        return unknown_requests(_clock.CONFIG_ERROR, root)
    located = find(HARNESS, session_id, root=root)
    if not located.found:
        readable = located.probes[0].outcome == transcripts.MISS
        where = root if readable else f"{root} (missing or unreadable)"
        return unknown_requests(_clock.NO_RECORD,
                                f"no transcript for session {session_id} under {where}")
    source = located.hits[0].source
    try:
        found = last_request(source.path)
    except OSError as exc:
        return unknown_requests(_clock.UNREADABLE, f"the transcript could not be read "
                                                   f"({exc.strerror or exc})")
    if found.outcome == "limit":
        return unknown_requests(_clock.SCAN_LIMIT, "no request found in the last "
                                f"{_clock.CLOCK_SCAN_LIMIT // (1024 * 1024)} MB of the "
                                "transcript")
    if found.outcome == "nostamp":
        return unknown_requests(_clock.NO_STAMP,
                                "the transcript's last request has no readable time")
    if found.outcome == "malformed":
        return unknown_requests(_clock.MALFORMED, "the transcript has lines that will not "
                                                  "parse and no request that can be read")
    if found.outcome == "clock" and future_stamp(found.ts, now):
        return unknown_requests(_clock.FUTURE_STAMP, future_stamp(found.ts, now))
    main_at = found.ts if found.outcome == "clock" else None
    listing = sessions_subagents(source)
    if listing.state == NONE:
        return Requests(READ, main_at=main_at)
    if listing.state != LISTED:
        return unknown_requests(_clock.SUBAGENTS_UNREADABLE,
                                f"the session's subagents could not be listed "
                                f"({listing.reason or listing.state})")
    if listing.unreadable_parts:
        path, why = listing.unreadable_parts[0]
        return unknown_requests(_clock.SUBAGENTS_UNREADABLE,
                                f"part of the session's subagents could not be listed "
                                f"({path}: {why})")
    times = []
    for entry in listing:
        at = _subagent_at(entry, now)
        if isinstance(at, Requests):
            return at
        times.append(SubagentRequest(entry.agent_id, at))
    return Requests(READ, main_at=main_at, subagents=tuple(times))


def _subagent_request(entry) -> tuple[object | None, str | None, bool]:
    """A subagent file's newest request that is not synthetic (None when the read found
    none), how the read ended, and whether a line on the way would not parse. Raises
    OSError on a read that fails."""
    malformed = False
    with records_back(entry, kinds=SUBAGENT_KINDS, block=_clock.CLOCK_BLOCK,
                      limit=_clock.CLOCK_SCAN_LIMIT) as back:
        for record in back:
            if record.kind == "malformed":
                malformed = True
            elif record.synthetic is not True:
                return record, None, malformed
        return None, back.ended, malformed


def _subagent_at(entry, now: float) -> float | None | Requests:
    """One subagent's newest request time (None when its file, read to its start, holds
    none and every line of it parses), or the `unknown` its file reads."""
    try:
        request, ended, malformed = _subagent_request(entry)
    except OSError as exc:
        return unknown_requests(_clock.UNREADABLE, f"subagent {entry.agent_id}'s file "
                                                   f"could not be read ({exc.strerror or exc})")
    if request is None:
        if ended == "limit":
            return unknown_requests(_clock.SCAN_LIMIT, f"no request found in the last "
                                    f"{_clock.CLOCK_SCAN_LIMIT // (1024 * 1024)} MB of "
                                    f"subagent {entry.agent_id}'s file")
        if malformed:
            return unknown_requests(_clock.MALFORMED, f"subagent {entry.agent_id}'s file "
                                                      "has lines that will not parse and "
                                                      "no request that can be read")
        return None
    at = _stamp(request)
    if at is None:
        return unknown_requests(_clock.NO_STAMP, f"subagent {entry.agent_id}'s last request "
                                                 "has no readable time")
    skew = future_stamp(at, now)
    if skew:
        return unknown_requests(_clock.FUTURE_STAMP, skew)
    return at


__all__ = ["HARNESS", "TIER_1H", "TIER_5M", "Read", "tier_of", "last_request", "read",
           "last_requests"]
