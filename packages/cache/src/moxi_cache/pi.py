"""The Pi clock: the start of a session's last request, read from its own session file.

cache finds the file through sessions (`find`): under the Pi sessions root the caller
names (`cache_source`, the root a launcher reports), else under every root sessions knows
for Pi. It reads the file backwards (`records_back`), an unterminated last line included,
and judges each record itself.

**The last request** is the newest request in file order, whatever branch of the
session's tree it is on, that sent this session's context with caching on: an assistant
message that did not end in error, or a `usage` entry of kind `cache_warm` (Pi's cache
warming writes one for each refresh, and a refresh renews the cache's lifetime). Every
other request is passed over, here and in the searches for its API and tier below: a
compaction or branch summary (Pi sends it under a prompt of its own with caching off),
a `usage` entry of any other kind (an extension's, such as a subagent's run in its own
session), and an assistant message that ended in error. A fork's file starts with its
parent's entries, copied; a carried request counts here as the fork's own, since a
fork's cache is the prefix its parent wrote, so a fork that has sent nothing yet reads by
its parent's last request.

**The stamp** is the request's start where Pi records one: an assistant message's own
time, which Pi takes before it sends the request, so the clock errs old. A `usage` entry
records only the time it was written, after its response ended; a refresh asks for one
output token, so that stamp is young by little more than the round trip. Declared.
`response_s` is not given: the stamp is already the request's start.

**Which requests have a lifetime.** Only a request sent through Pi's
`anthropic-messages` API to the `anthropic` provider, Anthropic's own API, whose
lifetimes Anthropic documents: five minutes, or an hour for a cache written for an hour
(Pi's `PI_CACHE_RETENTION=long`). Every other API or provider, Anthropic's models through
a gateway or another host among them, has no documented lifetime here and reads
`no-cache`, code `no-row`, as a model with no lifetime row reads for Codex and OpenCode.
A request that names no API (a warming entry) is judged by the newest
assistant message before it that did not end in error, the request a refresh repeats: its API, and its provider and
model where the request names none. A request whose API can't be read that way reads
`no-row` too.

**The lifetime** comes from the cache tier the requests wrote, as Claude's clock reads
it: sessions splits Pi's `cacheWrite` by its `cacheWrite1h`, which Pi fills from the
API's own count of tokens written for an hour. The lifetime is the tier of the newest
request that names one, at or before the clock request, the shorter when a request
wrote both; a request that only read the cache names none, and the read goes on past it
within the same byte limit. With no tiered request it is five minutes, Pi's default
(`ttl_source` `default`): a clock never counts an hour without a request that wrote one.
cache can't see the session's environment, so Pi's retention setting itself is never read.
A request that neither read nor wrote the cache (caching off from an SDK caller, or a
prompt under the cacheable minimum) still reads on the five-minute default, as Claude's
clock reads on its config lifetime.

**The next pair.** Pi writes a `model_change` entry when the session's model changes. One
newer than the last request that names another provider or model reads `cold`, code
`changed`: the next request starts a cache of its own. One that can't be read is
`unknown`, code `no-pair`. A compaction newer than the last request also reads `cold`
`changed`, as Codex's clock treats one as breaking continuation: the next prompt starts
from the summary. So does a `thinking_level_change` newer than it, since a change of
thinking parameters invalidates the cached messages on Anthropic's API.

**`fresh` needs positive evidence**, as on every clock: with no session id, the caller's
word that its next delivery starts a new session (`new_session`); or a session file read
whole to its start, every line one the reader knows and none a request (a request
passed over above included), while no prompt
or turn end has been seen in the session (`turned` false). Pi writes no file until the
session's first prompt, so a missing file says nothing either way and is `unknown`
(`no-record`). A read that reaches its byte limit before the evidence it needs is
`unknown`, never `fresh`.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from moxi_sessions.api import UNKNOWN, Source, find, records_back
from moxi_sessions.api import claude as transcripts
from moxi_sessions.api import pi as reader

from . import clock as _clock
from .claude import tier_of
from .clock import (COLD, FRESH, NO_CACHE, TTL_TIER, WARM, Clock, bad_id, future_stamp, no_row,
                    unknown)

HARNESS = "pi"

#: The one API and provider whose requests have a lifetime: Anthropic's own Messages API.
API = "anthropic-messages"
PROVIDER = "anthropic"

#: Pi's default cache lifetime, with its long retention not asked for: five minutes.
DEFAULT_TTL_S = 300

#: Where a Pi read's lifetime came from when no request read named a tier.
TTL_DEFAULT = "default"

#: The kind of `usage` entry Pi's cache warming writes, the one kind that renews the cache.
WARMING = "cache_warm"
#: Pi's entry for a change of the session's thinking level.
THINKING_CHANGE = "thinking_level_change"

NO_SESSION_YET = "no session id reported yet"
NO_REQUEST = "this session shows no request, but nothing confirms it has made none"
CHANGED = ("the model or provider changed since the last request, so the next request "
           "starts a cache of its own")
NO_PAIR = ("a model change after the last request names no model that can be read, so "
           "which model the next request will use cannot be told")
SPLIT = "more than one Pi session file holds this session"
COMPACTED = ("the session was compacted since the last request, so the next request "
             "starts a cache of its own")
RETHOUGHT = ("the thinking level changed since the last request, so the next request "
             "misses the cached messages")


@dataclass(frozen=True)
class Read:
    """What one backward read of a session file found.

    `outcome` is `clock` (with the request, its stamp `ts`, the `tier` when a request at
    or before it named one, `api`, `provider` and `model` as judged, `change`, the
    newest `model_change` newer than it, and whether a compaction (`compacted`) or a
    thinking level change (`rethought`) is newer than it), `none` (read to the start, no
    request, with `unrecognised` when an entry was not known or a request was passed
    over), `limit`
    (the limit stopped the read before a request, or before the API of a request that
    names none), `nostamp` (the newest request has no readable time) or `malformed`
    (read to the start, no request, and a line that would not parse)."""

    outcome: str
    ts: float | None = None
    tier: int | None = None
    api: object = UNKNOWN
    provider: object = UNKNOWN
    model: object = UNKNOWN
    change: object = None
    unrecognised: bool = False
    compacted: bool = False
    rethought: bool = False


def _named(value) -> bool:
    return isinstance(value, str) and bool(value)


def _stamp(record) -> float | None:
    """The request's start where Pi records one, else the time its entry was written."""
    for value in (record.start_time, record.time):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
    return None


def _is_change(record) -> bool:
    return record.kind == "marker" and record.marker == "settings"


def _renews(record) -> bool:
    """Whether a request sent this session's context with caching on: an assistant
    message that did not end in error, or a warming entry."""
    extra = record.extra if isinstance(record.extra, dict) else {}
    if record.raw_kind == "message/assistant":
        return extra.get("stopReason") != "error"
    if record.raw_kind == "usage":
        return extra.get("kind") == WARMING
    return False


def last_request(path, *, limit: int | None = None) -> Read:
    """Read a session file backwards to its last request, and past it to the tier and,
    for a request that names no API, the assistant message before it. Raises OSError on
    a read that fails."""
    limit = _clock.CLOCK_SCAN_LIMIT if limit is None else limit
    malformed = unrecognised = compacted = rethought = False
    change = None
    with records_back(_source(path), block=_clock.CLOCK_BLOCK, limit=limit) as back:
        records = iter(back)
        for record in records:
            if record.kind == "malformed":
                malformed = True
                continue
            if _is_change(record):
                change = record if change is None else change
                continue
            if record.kind == "marker" and record.marker == "compaction":
                compacted = True
            if record.kind == "other" and record.raw_kind == THINKING_CHANGE:
                rethought = True
            if record.kind == "other" and record.recognised is not True:
                unrecognised = True
            if record.kind != "request":
                continue
            if not _renews(record):
                unrecognised = True      # a request was made, so never fresh
                continue
            ts = _stamp(record)
            if ts is None:
                return Read("nostamp")
            tier = tier_of(record)
            api, provider, model = reader.request_api(record), record.provider, record.model
            source = None if api is not UNKNOWN else record
            for older in records:
                if older.kind != "request" or not _renews(older):
                    continue
                if tier is None:
                    tier = tier_of(older)
                if source is not None and reader.request_api(older) is not UNKNOWN:
                    api = reader.request_api(older)
                    if not (_named(provider) and _named(model)):
                        provider, model = older.provider, older.model
                    source = None
                if tier is not None and source is None:
                    break
            if source is not None and back.ended == "limit":
                return Read("limit")
            return Read("clock", ts, tier, api, provider, model, change,
                        compacted=compacted, rethought=rethought)
        if back.ended == "limit":
            return Read("limit")
    if malformed:
        return Read("malformed")
    return Read("none", unrecognised=unrecognised)


def _source(path) -> Source:
    """sessions' source for a Pi session file at `path`."""
    return Source(HARNESS, str(path), reader.session_id_of(path))


def read(session_id, *, cache_source=None, turned: bool = True, new_session: bool = False,
         now: float) -> Clock:
    """One Pi session's clock. Raises nothing the caller does not catch."""
    if not session_id:
        if new_session:
            return Clock(FRESH)          # the caller's next delivery starts a new session
        return unknown(_clock.NO_SESSION_YET, NO_SESSION_YET)
    if not isinstance(session_id, str) or not transcripts.SAFE_ID_RE.match(session_id):
        return bad_id("session id", session_id)
    root = Path(cache_source) if cache_source else None
    if root is None:
        from moxi.config import ConfigError

        try:
            located = find(HARNESS, session_id)
        except ConfigError as exc:
            return unknown(_clock.CONFIG_ERROR, f"sessions' config could not be read ({exc})")
    else:
        located = find(HARNESS, session_id, root=root)
    if not located.found:
        return _missing(located, session_id)
    if len(located.hits) > 1:
        return unknown(_clock.SPLIT, SPLIT)
    try:
        found = last_request(located.hits[0].source.path)
    except OSError as exc:
        return unknown(_clock.UNREADABLE,
                       f"the session file could not be read ({exc.strerror or exc})")
    return _judge(found, turned=turned, now=now)


def _missing(located, session_id) -> Clock:
    """No file for the session: `unknown`, `no-record` when a root was read and holds
    none, `source-unreadable` when no root is a folder that could be read."""
    where = ", ".join(probe.root for probe in located.probes) or "no Pi sessions root"
    if any(probe.outcome == transcripts.MISS and Path(probe.root).is_dir()
           for probe in located.probes):
        return unknown(_clock.NO_RECORD, f"no session file for session {session_id} under "
                                         f"{where}, and nothing shows it has made no "
                                         "request")
    return unknown(_clock.SOURCE_UNREADABLE,
                   f"the Pi sessions root {where} is missing or unreadable")


def _judge(found: Read, *, turned: bool, now: float) -> Clock:
    if found.outcome == "none":
        if turned or found.unrecognised:
            return unknown(_clock.NO_REQUEST, NO_REQUEST)
        return Clock(FRESH)              # read whole, every line known, and no request
    if found.outcome == "limit":
        return unknown(_clock.SCAN_LIMIT,
                       f"no request found in the last "
                       f"{_clock.CLOCK_SCAN_LIMIT // (1024 * 1024)} MB of the session file")
    if found.outcome == "nostamp":
        return unknown(_clock.NO_STAMP,
                       "the session file's last request has no readable time")
    if found.outcome == "malformed":
        return unknown(_clock.MALFORMED, "the session file has lines that will not parse "
                                         "and no request that can be read")
    skew = future_stamp(found.ts, now)
    if skew:
        return unknown(_clock.FUTURE_STAMP, skew)
    age = max(0.0, now - found.ts)
    if found.compacted:
        return Clock(COLD, age_s=age, reason=COMPACTED, code=_clock.CHANGED)
    if found.rethought:
        return Clock(COLD, age_s=age, reason=RETHOUGHT, code=_clock.CHANGED)
    provider, model = found.provider, found.model
    if found.change is not None:
        upcoming = (found.change.provider, found.change.model)
        if not all(_named(each) for each in upcoming):
            return unknown(_clock.NO_PAIR, NO_PAIR)
        if upcoming != (provider, model):
            return Clock(COLD, age_s=age, reason=CHANGED, code=_clock.CHANGED)
    if found.api != API or provider != PROVIDER or not _named(model):
        return Clock(NO_CACHE, age_s=age, code=_clock.NO_ROW,
                     reason=no_row(provider if _named(provider) else "an unnamed provider",
                                   model if _named(model) else "an unnamed model"))
    ttl, source = ((found.tier, TTL_TIER) if found.tier is not None
                   else (DEFAULT_TTL_S, TTL_DEFAULT))
    return Clock(COLD if age >= ttl else WARM, age_s=age, ttl_s=ttl, ttl_source=source,
                 key=f"{HARNESS} {provider}/{model}", basis="documented",
                 provider=provider, model=model)


__all__ = ["HARNESS", "API", "PROVIDER", "DEFAULT_TTL_S", "TTL_DEFAULT", "WARMING",
           "THINKING_CHANGE", "Read",
           "last_request", "read"]
