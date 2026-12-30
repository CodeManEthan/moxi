"""memory's provider for the connector, the public MCP host: `search_memory`, past
sessions searched in the Claude apps, made safe for a chat, and `recall`, a chat's
subconscious (`recall`). Offered through one entry point:

    [project.entry-points."moxi.connector.providers"]
    memory = "moxi_memory.connector:PROVIDER"

Only the host loads this package, and nothing else in memory imports it. It uses nothing
of the host but its interface 1, `moxi_connector.provider`, reached through
`moxi.modules.load("connector", interface=1)` (`_interface`); no import statement in
memory names the host's package. When that load fails, importing this package raises
`ImportError` with the reason.

* The tool redacts through secrets' `chat_redact` alone and refuses `redaction-off` when
  it can't, or when memory's `redact.sets` lacks `credentials` or `broad` (`redaction`).
* At most two calls of each tool run at once, each in a thread of its own, ended at 20
  seconds: the host's `Limit`, one per tool, so a slow search never delays a `recall`.
  The walk stops itself 16 seconds after the call began (`tool.WALK_S`); a `recall`'s
  own work has `recall.CALL_BUDGET_S`.
* `start(env)` keeps the environment memory's config and index are read with, and never
  raises: a missing index or set shows in `status()`, and the tool refuses per call.
  Until it runs the provider holds no environment: the tool refuses `not-started` and
  the `search` row says it isn't checked yet, so nothing reads the index with the
  environment of the process that imported it.
* With a host that offers keyed sections of any kind (`SECTION_INTERFACE`), the provider
  gives `startup` its `Recent sessions` section, keyed by the call's identifier
  (`recent`). An older host gets the tools alone.
* `status()` gives the `search` row, the `redaction` row and the `recall` row. The tool refuses
  `no-sessions`, and the `search` row fails saying why, when the sessions installed
  doesn't offer the interface memory reads it at.
"""

from __future__ import annotations

import functools
import time
from collections.abc import Callable, Mapping
from typing import Any

from moxi import modules

from . import recall as recall_mod
from . import recent as recent_mod
from . import tool as tool_mod
from .redaction import Gate, sets_missing

#: The host's module name and the interface this provider is written against.
MODULE = "connector"
INTERFACE = 1
#: The host's interface that reads what a provider does with a grant's identity: this
#: provider acts as no identity, so its tools answer the same whatever the grant.
IDENTITY_INTERFACE = 8
#: The host's interface that keys a section of any kind, which the `Recent sessions`
#: section needs; an older host serves the tools without it.
SECTION_INTERFACE = 6

#: Each tool's structured-value render, for the connector contract's provider tests.
RENDERS = {"search_memory": tool_mod.render_search_memory,
           "recall": recall_mod.render_recall}


def _no_identity() -> dict[str, str]:
    """`identity="none"` while the host offers `IDENTITY_INTERFACE`; nothing for an older
    host, whose `Provider` has no such field."""
    return {"identity": "none"} if modules.load(MODULE, interface=IDENTITY_INTERFACE).ok else {}


def _sections_api():
    """The host's API at `SECTION_INTERFACE`, or None when it doesn't offer it."""
    found = modules.load(MODULE, interface=SECTION_INTERFACE)
    return found.api if found.ok and found.api is not None else None


def _interface():
    """The host's provider interface. Only the host loads this package, so the host is
    installed whenever this runs; a host that is missing, broken or lacks interface 1
    raises `ImportError`."""
    found = modules.load(MODULE, interface=INTERFACE)
    if not found.ok or found.api is None:
        raise ImportError(f"memory's connector provider needs the connector module, "
                          f"interface {INTERFACE}: {found.reason or found.state}")
    return found.api


class Memory:
    """The provider's state for one connector process. `gate` opens each call's
    redaction; `searcher` keyword arguments (`sessions`, `clock`) go to
    `search_memory`'s work, `recaller` ones (`budget_s`, `launcher`) to `recall`'s and
    `recent` ones (`projects`) to the section's read; `sections` is the host's API with
    keyed sections, or None for a host without them (a test hands in its own)."""

    def __init__(self, api, *, gate: Gate | None = None,
                 recaller: Mapping[str, Any] | None = None,
                 recent: Mapping[str, Any] | None = None, sections: Any = None,
                 **searcher: Any):
        self.api = api
        self.gate = gate or Gate()
        self.limit = api.Limit()
        self.recall_limit = api.Limit()
        self.env: dict[str, str] | None = None
        self.searcher = tool_mod.Searcher(api.Result, self.gate, lambda: self.env,
                                          **searcher)
        self.recaller = recall_mod.Recaller(api.Result, self.gate, lambda: self.env,
                                            **dict(recaller or {}))
        self.sections = sections
        self.recent = (None if sections is None else
                       recent_mod.Recent(sections.Reading, lambda: self.env, self.gate,
                                         **dict(recent or {})))

    async def start(self, env: Mapping[str, str]) -> None:
        self.env = dict(env)

    async def stop(self) -> None:
        return None

    def status(self):
        return [self.api.StatusRow(*search_row(self.env, sessions=self.searcher.sessions)),
                self.api.StatusRow(*self.gate.row()),
                self.api.StatusRow(*recall_mod.status_row(self.env))]

    async def search_memory(self, args: Mapping[str, Any], ctx) -> Any:
        started = self.searcher.clock()
        out = await self.limit.run(functools.partial(self.searcher, dict(args), started))
        result, logged = out if isinstance(out, tuple) else (out, {})
        ctx.log(refusal=result.refusal, **logged)
        return result

    async def recall(self, args: Mapping[str, Any], ctx) -> Any:
        started = time.monotonic()
        handing = recall_mod.Handing()
        try:
            out = await self.recall_limit.run(
                functools.partial(self.recaller, dict(args), started, handing))
        except BaseException:
            handing.abandon()
            raise
        result, logged = out if isinstance(out, tuple) else (out, {})
        if result.is_error:
            handing.abandon()
        else:
            ctx.after_answer(recall_mod.settler(handing))
        ctx.log(refusal=result.refusal, **logged)
        return result

    def provider(self):
        api = self.api
        tools = (api.Tool("search_memory", tool_mod.DESCRIPTION, tool_mod.INPUT,
                          self.search_memory, output_schema=tool_mod.OUTPUT,
                          annotations=dict(tool_mod.ANNOTATIONS), title="Search memory"),
                 api.Tool("recall", recall_mod.DESCRIPTION, recall_mod.INPUT, self.recall,
                          output_schema=recall_mod.OUTPUT,
                          annotations=dict(recall_mod.ANNOTATIONS), title="Recall"))
        extra = {}
        if self.recent is not None:
            extra["section"] = self.sections.Section(recent_mod.KIND, recent_mod.TITLE,
                                                     self.recent, keyed=True)
        return api.Provider(tools=tools, start=self.start, stop=self.stop,
                            status=self.status, **extra, **_no_identity())


def search_row(env: Mapping[str, str] | None, *,
               sessions: Callable[[], Any] = tool_mod._sessions) -> tuple[str, str, str]:
    """The `search` status row: the index's generation and rows; `warn` before `start`
    has given `env`, with no index yet, while the first read fills it, at schema 1, with
    rows with no writer that `moxi memory reindex` would give one, or with sessions
    waiting on a folder that didn't answer, which each walk reads again; the rows of
    compressed Codex rollouts, which no reindex can read, are said apart and warn of
    nothing;
    `fail` when the index or the state store can't be read, `redact.sets` lacks a set
    the stored cuts rely on, or `sessions` (sessions' API at the interface memory reads
    it at) raises `RuntimeError`, the installed sessions not offering it."""
    from .. import index, ingest, search, state
    from .tool import _sets

    if env is None:
        return ("search", "warn", "not checked yet: the provider hasn't started")
    try:
        sessions()
    except RuntimeError as exc:
        return ("search", "fail", f"{exc}; the tool refuses no-sessions")
    sets = _sets(env)
    if sets is None:
        return ("search", "fail", "memory's config can't be read; the tool refuses")
    missing = sets_missing(sets)
    if missing:
        return ("search", "fail", f"memory's redact.sets lacks {' and '.join(missing)}, "
                                  "so a stored cut could split a secret; the tool refuses")
    scope = search.old_session_scope(env)
    try:
        reader = index.open_read(env)
    except index.IndexMissing:
        reason, command = search.missing_index(scope, env)
        return ("search", "warn", f"{reason} Run {command}.")
    except index.IndexUnreadable as exc:
        return ("search", "fail", f"memory's index can't be read: {exc}")
    with reader as r:
        try:
            alias = search.STATE if r.attach_state(search.STATE) else None
            if alias:
                search._has_sessions(r.conn)
            total = r.conn.execute("SELECT count(*) FROM rows").fetchone()[0]
            unwritten = ingest.writerless(r.conn, alias)
            waiting = state.waiting_sessions(r.conn, alias) if alias else 0
            schema = index.schema_version(r.conn)
            filling = search.filling(r.conn, scope=scope)
        except Exception as exc:  # noqa: BLE001 - the row reports it
            return ("search", "fail", f"memory's index or state store can't be read: {exc}")
        generation = r.generation
    said = f"generation {generation}, {total} rows"
    warns = []
    if unwritten is None:
        warns.append(f"the index is at schema {schema}; it is updated when memory next "
                     "writes")
    elif unwritten.fixable:
        warns.append(f"{unwritten.fixable} rows stored with no writer; run moxi memory "
                     "reindex to search them from the chat")
    if waiting:
        warns.append(f"{waiting} sessions wait on a folder that didn't answer; memory "
                     "reads them again at each walk until they read cleanly, and moxi "
                     "doctor memory names the folder")
    if unwritten is not None and unwritten.compressed:
        said += (f"; {unwritten.compressed} rows of compressed Codex rollouts record no "
                 "writer and are never searched from the chat, since sessions can't "
                 "read them")
    note = scope.progress_note(filling)
    if note:
        warns.append(note)
    if warns:
        return ("search", "warn", f"{said}; " + "; ".join(warns))
    return ("search", "ok", said)


def build(api=None, **kw):
    """A provider over the interface `api` (the host's, by default), with the section
    where the host offers `SECTION_INTERFACE`: `(Memory, Provider)`."""
    if "sections" not in kw:
        kw["sections"] = _sections_api()
    memory = Memory(api or _interface(), **kw)
    return memory, memory.provider()


MEMORY, PROVIDER = build()

__all__ = ["INTERFACE", "MEMORY", "MODULE", "PROVIDER", "RENDERS", "SECTION_INTERFACE",
           "Memory", "build", "search_row"]
