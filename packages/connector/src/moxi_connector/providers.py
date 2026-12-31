"""Loading the providers of `moxi.connector.providers`, running their start and stop, and
the tool table the door serves.

`load()` reads the group through `moxi.modules.extensions` and imports each entry's
target, and nothing else of the providing module. An entry is refused, and named in the
providers' status, when its name is not the module of the distribution that declares it,
when its target can't be imported, or when it is not a `Provider`.

`Registry` holds what loaded. `start(env)` runs every provider's start, each bounded by
`START_WAIT`; a provider whose start raises or takes longer loads no tools and gets a
`fail` row, and the others serve. `tools()` is the table the door serves: every tool of
every started provider, less each name two providers declare, which is refused for both
and named in a `fail` row, and less each name of `withheld` (the setting
`tools.withheld`), which the door serves to no grant: absent from `tools/list`, and a call
to it answers as a call to a tool that doesn't exist. The table is data built from the
providers, so it is filtered without touching the provider interface.

The connector's own tool, `startup` (`moxi_connector.startup`), is one more name in that
table, first, with `connector` as its provider. It is served while at least one started
provider declares a section the connector takes (`sections()`) or layered instructions
are enabled, and `withheld` doesn't name it. Its name wins: while it is served, a
provider's tool named `startup` is left out,
and a `warn` row says so. A section whose kind or title is out of bounds
(`moxi_connector.provider.section_problem`) is refused: a `warn` row says why, and the
provider's tools still serve. The `startup` row says which kinds are served, or why the
tool isn't. The same holds for interface 3's two fields and interface 6's one: a note out
of bounds (`moxi_connector.provider.note_problem`), an `on_chat_session` that can't be
called and an `on_identified_session` that can't be called are each refused with a `warn`
row, and the rest of the provider serves. Where the hand-off selects
`on_identified_session`, the provider is handed the session id through it alone: its
`on_chat_session` is not called. When that function can't be called, and the provider
has no callable `on_chat_session_as`, it is handed no session id.

The connector's second tool of its own, `facilitate` (`moxi_connector.facilitate`), the
switch of facilitate mode, follows `startup` in the table, with `connector` as its
provider. It is served unless `withheld` names it, and while it is served a provider's tool
named `facilitate` is left out, with a `warn` row.

**Reply lines (interface 9).** A started provider may declare one fixed `reply_key` and
one plain `reply_line(identity)` function. The registry starts all eligible functions
together after a tool answers and waits 0.2 seconds in all. Answers under one identity
that ask while the same function runs share its one result, each within 0.2 seconds of its
own; identities never share. A run past its 0.2 seconds is waited for no more and not
started again until it ends, so a hung function holds one thread for each identity, and
at most `REPLY_LATE_MAX` threads for one provider. A late, raised or invalid answer adds
nothing, and each such fault of a provider is logged once in a connector run.

**Status off the loop.** `status_rows()` reads every provider's `status()` where it is
called. The control socket reads them through `read_status()`, which keeps the event loop
that serves the chats free: each started provider's `status()` runs in a thread of its
own, all of them together, and a read waits `STATUS_WAIT_S` seconds in all. A provider's
`status()` still running from an earlier read is waited for again, never started a second
time, so a hung one holds one thread. A provider that hasn't answered by then gives a
`warn` row `<module> status` that says its rows weren't read, and is named among the
modules not read.

**Identities (interface 8).** A grant is *bound* when it is a key or names an identity
(`moxi_connector.signin.Grant.bound`). To a bound grant the registry serves only
providers that declare `identity` (`moxi_connector.provider.declares_identity`): the
tables `tools`, `sections` and `takers` take `bound=True` and leave the others out, and a
`warn` row names each started provider whose declaration is refused, and, while a live
grant is bound (the last set pushed names an identity), each that declares nothing.
`push_identities(ids)` hands the identity of every live grant to each started
"caller" provider's `on_identities`, each in a thread of its own; one that raises is
logged and counted on its `identities` row.

**Session hand-off by grant (interface 11).** A provider that declares `identity` is
handed a chat's session id by the calling grant. A grant that names an identity goes to
`on_chat_session_as(session, identity)` when the provider declares one that can be
called, and otherwise to `on_identified_session` or else `on_chat_session`. A grant that
names none goes to `on_identified_session(identifier, session)` when the provider
declares one, and otherwise to `on_chat_session_as(session, None)` when it declares
that, or else to `on_chat_session`. A provider that does not declare `identity` is
handed the id as before: `on_identified_session`, or else `on_chat_session`. A provider
that declares `identity` but not `on_chat_session_as` is handed the id that same way for
every grant. The hand-off does not fail for want of the missing function.
`on_chat_session_as` may answer False, as `on_identified_session` may: the call counts
that as not taken, not as failed, and logs nothing.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import functools
import importlib
import logging
import re
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field

from moxi import modules, names

from . import facilitate as facilitate_mod
from . import startup as startup_mod
from .provider import (GROUP, LEVELS, Provider, Section, StatusRow, Tool,
                       declares_identity, identity_problem, note_problem,
                       reply_line_problem, reply_problem, section_problem)

log = logging.getLogger("moxi.connector.providers")

#: Seconds a provider's start may take before it counts as failed.
START_WAIT = 30.0
#: Seconds a provider's stop may take before the process goes on without it.
STOP_WAIT = 5.0
#: Seconds all providers' reply-line functions get together.
REPLY_WAIT_S = 0.2
#: Reply-line runs of one provider, each for another identity, that may be past their wait
#: before the provider is asked nothing more until one ends.
REPLY_LATE_MAX = 4
#: Seconds all providers' `status()` get together in one `read_status`: under the control
#: socket's wait (`moxi_connector.checks.ASK_WAIT`), so the answer comes in time.
STATUS_WAIT_S = 1.5


@dataclass
class Loaded:
    """One provider entry and what became of it. `state` is `loaded` (not yet started),
    `started`, `failed` (its start raised or timed out) or `refused` (the entry is bad);
    `why` says why for the last two."""

    module: str
    distribution: str
    provider: Provider | None
    state: str
    why: str | None = None


@dataclass(eq=False)
class _ReplyRun:
    """One run of a provider's reply-line function for one identity. `result` is set to
    whether it returned, and what it returned or raised."""

    module: str
    key: str
    identity: str | None
    started: float
    result: concurrent.futures.Future = field(default_factory=concurrent.futures.Future)


def _taker(provider: Provider, identity: str | None = None
           ) -> Callable[[str, str], bool | str | None] | None:
    """`provider`'s session taker as a function of the identifier and the session id, or
    None when it takes none.

    A provider that declares `identity` and a callable `on_chat_session_as` is handed the
    id by the grant: `on_chat_session_as(session, identity)` when the grant names an
    identity, and, when it names none, `on_identified_session` when that is declared,
    else `on_chat_session_as(session, None)`. Every other provider goes to
    `on_identified_session` when declared, else `on_chat_session`.
    `on_chat_session_as` and `on_identified_session` may answer False, which means not
    taken. A word is text. Any other answer of `on_chat_session` is dropped."""
    take_as = getattr(provider, "on_chat_session_as", None)
    identified = getattr(provider, "on_identified_session", None)
    if declares_identity(provider) and callable(take_as) and identity is not None:
        return _taking_as(take_as, identity)
    if identified is not None:
        return identified if callable(identified) else None
    if declares_identity(provider) and callable(take_as):
        return _taking_as(take_as, None)
    take = getattr(provider, "on_chat_session", None)
    if not callable(take):
        return None

    def given_the_session(_identifier: str, session: str) -> str | None:
        return _said(take(session))

    return given_the_session


def _dist_module(distribution: str) -> str | None:
    """The module a distribution named `moxi-<module>` holds, else None."""
    normal = re.sub(r"[-_.]+", "-", distribution).lower()
    prefix = f"{names.NAMESPACE}-"
    if not normal.startswith(prefix):
        return None
    module = normal[len(prefix):]
    return module if names.is_module_name(module) else None


def _import(target: str) -> object:
    module_name, _, attr = target.partition(":")
    module = importlib.import_module(module_name.strip())
    value: object = module
    for part in attr.strip().split(".") if attr.strip() else ():
        value = getattr(value, part)
    return value


def load() -> list[Loaded]:
    """Every entry of `moxi.connector.providers`, imported or refused. Never raises."""
    out: list[Loaded] = []
    for ext in modules.extensions(GROUP):
        owner = _dist_module(ext.distribution)
        if owner is None or ext.name != owner:
            out.append(Loaded(ext.name, ext.distribution, None, "refused",
                              f"its name {ext.name!r} is not the module of "
                              f"{ext.distribution}"))
            continue
        try:
            value = _import(ext.target)
        except Exception as exc:  # noqa: BLE001 - a broken provider is a row, not a crash
            log.exception("the provider %s couldn't be imported", ext.name)
            out.append(Loaded(ext.name, ext.distribution, None, "refused",
                              f"{ext.target} couldn't be imported: {type(exc).__name__}"))
            continue
        if not isinstance(value, Provider):
            out.append(Loaded(ext.name, ext.distribution, None, "refused",
                              f"{ext.target} is not a moxi_connector.provider.Provider"))
            continue
        out.append(Loaded(ext.name, ext.distribution, value, "loaded"))
    return out


@dataclass
class Registry:
    """The providers this process loaded, and the tools it serves from them."""

    entries: list[Loaded] = field(default_factory=list)
    #: The tool names the door serves to no grant, whichever provider declares them.
    withheld: frozenset[str] = frozenset()
    #: The connector's own tool over the sections, made with the registry.
    startup: startup_mod.Startup = field(init=False, repr=False)
    #: The connector's own switch of facilitate mode, made with the registry.
    facilitate: facilitate_mod.Facilitate = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.startup = startup_mod.Startup(self.sections, notes=self.notes,
                                           takers=self.takers)
        self.facilitate = facilitate_mod.Facilitate()
        self._identity_lock = threading.Lock()
        #: Per module: how many of its `on_identities` calls raised, and the last error.
        self._identity_errors: dict[str, tuple[int, str]] = {}
        #: Whether the last set `push_identities` was given names an identity.
        self._bound_live = False
        self._reply_lock = threading.Lock()
        #: The reply-line runs that haven't ended, by module and identity.
        self._reply_runs: dict[tuple[str, str | None], _ReplyRun] = {}
        #: Each reply-line fault already logged, by module.
        self._reply_faults: set[tuple[str, str]] = set()
        #: The providers' `status()` runs that haven't ended, by module.
        self._status_runs = Runs("moxi-connector-status")

    @classmethod
    def from_group(cls, *, withheld: Iterable[str] = ()) -> Registry:
        return cls(load(), frozenset(withheld))

    @classmethod
    def of(cls, providers: Mapping[str, Provider], *, withheld: Iterable[str] = ()
           ) -> Registry:
        """A registry of `providers` by module name, as if each had loaded (tests)."""
        return cls([Loaded(name, f"moxi-{name}", p, "loaded") for name, p in providers.items()],
                   frozenset(withheld))

    async def start(self, env: Mapping[str, str], *, wait: float = START_WAIT) -> None:
        """Run each loaded provider's start once, in name order."""
        for entry in self.entries:
            if entry.state != "loaded" or entry.provider is None:
                continue
            try:
                await asyncio.wait_for(entry.provider.start(dict(env)), timeout=wait)
            except TimeoutError:
                entry.state, entry.why = "failed", f"its start took longer than {wait:g} s"
                log.error("the provider %s didn't start within %g s", entry.module, wait)
            except Exception as exc:  # noqa: BLE001 - a provider's fault stays its own
                entry.state, entry.why = "failed", f"its start failed: {type(exc).__name__}"
                log.exception("the provider %s failed to start", entry.module)
            else:
                entry.state = "started"

    async def stop(self, *, wait: float = STOP_WAIT) -> None:
        """Run each started provider's stop once, in reverse order. Never raises."""
        for entry in reversed(self.entries):
            if entry.state != "started" or entry.provider is None:
                continue
            entry.state = "stopped"
            try:
                await asyncio.wait_for(entry.provider.stop(), timeout=wait)
            except TimeoutError:
                log.warning("the provider %s didn't stop within %g s", entry.module, wait)
            except Exception:  # noqa: BLE001 - the process's stop goes on
                log.exception("the provider %s failed while stopping", entry.module)

    def clashes(self) -> dict[str, list[str]]:
        """Each tool name more than one started provider declares, with those providers."""
        by_name: dict[str, list[str]] = {}
        for entry in self.entries:
            if entry.state != "started" or entry.provider is None:
                continue
            for name in {t.name for t in entry.provider.tools}:
                by_name.setdefault(name, []).append(entry.module)
        return {name: mods for name, mods in by_name.items() if len(mods) > 1}

    def _started(self, *, bound: bool = False) -> list[Loaded]:
        """The started providers; with `bound`, only those that declare `identity`."""
        return [e for e in self.entries if e.state == "started" and e.provider is not None
                and (not bound or declares_identity(e.provider))]

    def sections(self, *, bound: bool = False) -> list[tuple[str, Section]]:
        """Each started provider's section the connector takes, with its module, in the
        order `startup` shows them; with `bound`, only providers that declare
        `identity`."""
        return startup_mod.ordered([
            (e.module, e.provider.section) for e in self._started(bound=bound)
            if getattr(e.provider, "section", None) is not None
            and section_problem(e.provider.section) is None])

    def notes(self) -> list[tuple[str, str]]:
        """Each started provider's note the connector takes, with its module, in
        module-name order."""
        return sorted((e.module, e.provider.note) for e in self._started()
                      if getattr(e.provider, "note", None) is not None
                      and note_problem(e.provider.note) is None)

    def takers(self, *, bound: bool = False, identity: str | None = None
               ) -> list[tuple[str, Callable[[str, str], bool | str | None]]]:
        """Each started provider's session taker, with its module, in module-name order:
        a function of the call's identifier and the chat's session id. A provider that
        declares `identity` and `on_chat_session_as` is handed the id by the grant:
        `on_chat_session_as(session, identity)` when `identity` is not None, and, when it
        is None, `on_identified_session` when declared, else
        `on_chat_session_as(session, None)`. Any other provider is its
        `on_identified_session` when that can be called, or its `on_chat_session` given
        the session id alone. With `bound`, only providers that declare `identity`."""
        out = []
        for entry in self._started(bound=bound):
            take = _taker(entry.provider, identity)
            if take is not None:
                out.append((entry.module, take))
        return sorted(out, key=lambda pair: pair[0])

    def serves_startup(self) -> bool:
        """Whether the door serves `startup`: context or layered instructions are
        available, and the tool is not withheld."""
        return (startup_mod.TOOL_NAME not in self.withheld
                and (bool(self.sections()) or startup_mod.settings.instructions_enabled()))

    def serves_facilitate(self) -> bool:
        """Whether the door serves `facilitate`: unless it is withheld."""
        return facilitate_mod.TOOL_NAME not in self.withheld

    def label_refusal(self, records: Mapping[str, Mapping], *, label: str | None,
                      kind: str, now: float, days: int) -> str | None:
        """Why a mint of `kind` with `label` would lose what a label holds, or None: the
        labels whose facilitate switch is on, and the live sign-ins on by id alone
        (`facilitate.label_refusal`). `records` is every grant the grants file keeps."""
        return facilitate_mod.label_refusal(self.facilitate.switches.view(), records,
                                            label=label, kind=kind, now=now, days=days)

    def reply_keys(self) -> tuple[str, ...]:
        """The fixed keys of valid declarations on started providers."""
        return tuple(sorted({entry.provider.reply_key for entry in self._started()
                             if reply_problem(entry.provider) is None
                             and entry.provider.reply_key is not None}))

    async def reply_lines(self, identity: str | None, *, wait_s: float = REPLY_WAIT_S
                          ) -> dict[str, str]:
        """Valid reply lines from all declared providers for `identity`, asked together
        within `wait_s`."""
        loop = asyncio.get_running_loop()
        asked: list[tuple[_ReplyRun, asyncio.Future]] = []
        for entry in self._started():
            if reply_problem(entry.provider) is not None or entry.provider.reply_key is None:
                continue
            run = self._reply_run(entry, identity, wait_s)
            if run is not None:
                asked.append((run, _settled_in(loop, run.result)))
        if not asked:
            return {}
        await asyncio.wait([future for _run, future in asked], timeout=wait_s)
        out: dict[str, str] = {}
        for run, future in asked:
            if not future.done():
                self._reply_fault(run.module, _late(wait_s))
                continue
            returned, value = future.result()
            if not returned:
                self._reply_fault(run.module, f"it raised {type(value).__name__}")
                continue
            if value is None:
                continue
            problem = reply_line_problem(value)
            if problem is not None:
                self._reply_fault(run.module, problem)
                continue
            out.setdefault(run.key, value)
        return out

    def _reply_run(self, entry: Loaded, identity: str | None, wait_s: float
                   ) -> _ReplyRun | None:
        """The run of `entry`'s reply-line function to wait for: the one going for
        `identity`, else a new one in a thread of its own. None when that one is past
        `wait_s`, when `REPLY_LATE_MAX` of the provider's are, or when no thread
        starts."""
        provider = entry.provider
        now = time.monotonic()
        with self._reply_lock:
            run = self._reply_runs.get((entry.module, identity))
            late = [r for r in self._reply_runs.values()
                    if r.module == entry.module and now - r.started >= wait_s]
            if run is not None and run not in late:
                return run
            skipped = run is not None or len(late) >= REPLY_LATE_MAX
            if not skipped:
                run = _ReplyRun(entry.module, provider.reply_key, identity, now)
                self._reply_runs[entry.module, identity] = run
        if skipped:
            self._reply_fault(entry.module, _late(wait_s))
            return None
        thread = threading.Thread(target=self._call_reply, args=(run, provider.reply_line),
                                  daemon=True, name=f"moxi-connector-reply-{entry.module}")
        try:
            thread.start()
        except Exception:  # noqa: BLE001 - one provider never costs the answer
            self._end_reply(run, (True, None))
            self._reply_fault(entry.module, "its thread couldn't start")
            return None
        return run

    def _call_reply(self, run: _ReplyRun, fn: Callable[[str | None], str | None]) -> None:
        try:
            outcome = (True, fn(run.identity))
        except BaseException as exc:  # noqa: BLE001 - handed back to the requests
            outcome = (False, exc)
        self._end_reply(run, outcome)

    def _end_reply(self, run: _ReplyRun, outcome: tuple[bool, object]) -> None:
        with self._reply_lock:
            del self._reply_runs[run.module, run.identity]
        run.result.set_result(outcome)

    def _reply_fault(self, module: str, why: str) -> None:
        with self._reply_lock:
            if (module, why) in self._reply_faults:
                return
            self._reply_faults.add((module, why))
        log.warning("the reply line of %s added nothing: %s", module, why)

    def tools(self, *, bound: bool = False) -> dict[str, tuple[str, Tool]]:
        """The tools served: name to (provider module, tool), `startup` first while it is
        served, `facilitate` next while it is served, then in provider and tool order,
        every clashing name and every withheld name left out. With `bound`, the tools of
        providers that don't declare `identity` are left out too."""
        left_out = set(self.clashes()) | self.withheld
        out: dict[str, tuple[str, Tool]] = {}
        if self.serves_startup():
            out[startup_mod.TOOL_NAME] = (startup_mod.OWNER, self.startup.tool)
        if self.serves_facilitate():
            out[facilitate_mod.TOOL_NAME] = (facilitate_mod.OWNER, self.facilitate.tool)
        for entry in self._started(bound=bound):
            for tool in entry.provider.tools:
                if tool.name not in left_out and tool.name not in out:
                    out[tool.name] = (entry.module, tool)
        return out

    def callers(self) -> list[tuple[str, Provider]]:
        """Each started provider that acts as the caller's identity, with its module."""
        return [(e.module, e.provider) for e in self._started(bound=True)
                if e.provider.identity == "caller"]

    def push_identities(self, ids: frozenset[str | None]) -> list[threading.Thread]:
        """Hand `ids` to each caller provider's `on_identities`, each in a thread of its
        own. Returns the threads started. Never raises."""
        self._bound_live = any(i is not None for i in ids)
        started = []
        for module, provider in self.callers():
            thread = threading.Thread(target=self._push, args=(module, provider, ids),
                                      daemon=True, name=f"moxi-connector-identities-{module}")
            try:
                thread.start()
            except Exception:  # noqa: BLE001 - counted like a call that raised
                self._count_error(module, "the thread couldn't start")
                continue
            started.append(thread)
        return started

    def _push(self, module: str, provider: Provider, ids: frozenset[str | None]) -> None:
        try:
            provider.on_identities(ids)  # type: ignore[misc]
        except Exception as exc:  # noqa: BLE001 - a provider's fault stays its own
            log.exception("the on_identities of %s failed", module)
            self._count_error(module, type(exc).__name__)

    def _count_error(self, module: str, why: str) -> None:
        with self._identity_lock:
            count, _ = self._identity_errors.get(module, (0, ""))
            self._identity_errors[module] = (count + 1, why)

    def gates(self) -> list[tuple[str, object]]:
        """Each started provider's mint gate, with its module."""
        return [(e.module, e.provider.gate) for e in self.entries
                if e.state == "started" and e.provider is not None
                and e.provider.gate is not None]

    def status_rows(self) -> list[StatusRow]:
        """The providers' own rows: one per entry that failed or was refused, one per
        clashing tool name, then each started provider's `status()`, its names prefixed
        with the module. A `status()` that raises is a `fail` row of its own."""
        rows = self._entry_rows()
        for entry in self._started():
            rows.extend(self._provider_rows(entry))
        rows.extend(self._own_rows())
        return rows

    async def read_status(self, *, wait_s: float = STATUS_WAIT_S
                          ) -> tuple[list[StatusRow], list[str]]:
        """`status_rows()` with every provider's `status()` run off the loop, together,
        within `wait_s`; and the modules whose `status()` didn't answer in that time, each
        of which gives one `warn` row in place of its own."""
        asked = [(entry, self._status_runs.awaitable(
                     entry.module, functools.partial(self._provider_rows, entry)))
                 for entry in self._started()]
        if asked:
            await asyncio.wait([future for _entry, future in asked], timeout=wait_s)
        rows = self._entry_rows()
        unread = []
        for entry, future in asked:
            if not future.done():
                unread.append(entry.module)
                rows.append(StatusRow(f"{entry.module} status", "warn",
                                      f"not read: its status took longer than {wait_s:g} "
                                      "s, so its own rows are left out of this answer"))
                continue
            returned, value = future.result()
            if returned:
                rows.extend(value)
            else:
                rows.append(StatusRow(entry.module, "fail",
                                      f"its status failed: {type(value).__name__}"))
        rows.extend(self._own_rows())
        return rows, unread

    def _entry_rows(self) -> list[StatusRow]:
        """A `fail` row per entry that failed or was refused, and one per clashing tool
        name."""
        rows: list[StatusRow] = []
        for entry in self.entries:
            if entry.state in ("failed", "refused"):
                rows.append(StatusRow(entry.module, "fail", entry.why or entry.state))
        for name, mods in sorted(self.clashes().items()):
            rows.append(StatusRow(f"tool {name}", "fail",
                                  f"declared by {' and '.join(mods)}; served by neither"))
        return rows

    def _provider_rows(self, entry: Loaded) -> list[StatusRow]:
        """The rows of `entry`'s `status()`, its names prefixed with the module; one
        `fail` row when it raises."""
        rows: list[StatusRow] = []
        try:
            for row in entry.provider.status():
                row = StatusRow(*row)
                level = row.level if row.level in LEVELS else "fail"
                rows.append(StatusRow(f"{entry.module} {row.name}", level, str(row.text)))
        except Exception as exc:  # noqa: BLE001
            return [StatusRow(entry.module, "fail", f"its status failed: {type(exc).__name__}")]
        return rows

    def _own_rows(self) -> list[StatusRow]:
        """The rows of the connector's own reading of the providers' declarations."""
        return [*self._identity_rows(), *self._startup_rows(), *self._reply_rows()]

    def _reply_rows(self) -> list[StatusRow]:
        """A warning for each started provider whose reply declaration is refused."""
        rows = []
        for entry in self._started():
            problem = reply_problem(entry.provider)
            if problem is not None:
                rows.append(StatusRow(f"{entry.module} reply line", "warn", problem))
        return rows

    def _identity_rows(self) -> list[StatusRow]:
        """A row per started provider whose identity declaration is refused, one per
        provider that declares none while a bound grant is live, and one per caller
        provider whose `on_identities` raised."""
        rows: list[StatusRow] = []
        for entry in self._started():
            problem = identity_problem(entry.provider)
            if problem is not None:
                rows.append(StatusRow(f"{entry.module} identity kind", "warn",
                                      f"its identity is read as unset: {problem}; keys "
                                      "and sign-ins that name an identity don't reach it"))
            elif self._bound_live and not declares_identity(entry.provider):
                rows.append(StatusRow(f"{entry.module} identity kind", "warn",
                                      "built before sign-ins had identities: keys and "
                                      "sign-ins that name an identity don't reach its "
                                      "tools, section or session hand-off; upgrade it"))
        with self._identity_lock:
            errors = sorted(self._identity_errors.items())
        for module, (count, why) in errors:
            rows.append(StatusRow(f"{module} identities", "warn",
                                  f"its on_identities failed {count} "
                                  f"{'time' if count == 1 else 'times'}, last: {why}"))
        return rows

    def _startup_rows(self) -> list[StatusRow]:
        """A row per refused section, note, `on_chat_session` and
        `on_identified_session`, one per provider tool `startup` or `facilitate` leaves
        out, and the `startup` row."""
        rows: list[StatusRow] = []
        served = self.serves_startup()
        facilitate_served = self.serves_facilitate()
        for entry in self._started():
            section = getattr(entry.provider, "section", None)
            problem = section_problem(section) if section is not None else None
            if problem is not None:
                rows.append(StatusRow(f"{entry.module} section", "warn",
                                      f"its section isn't shown: {problem}"))
            note = getattr(entry.provider, "note", None)
            problem = note_problem(note) if note is not None else None
            if problem is not None:
                rows.append(StatusRow(f"{entry.module} note", "warn",
                                      f"its note isn't shown: {problem}"))
            identified = getattr(entry.provider, "on_identified_session", None)
            take = getattr(entry.provider, "on_chat_session", None)
            take_as = getattr(entry.provider, "on_chat_session_as", None)
            still = declares_identity(entry.provider) and callable(take_as)
            if identified is not None and not callable(identified):
                if still:
                    text = ("its on_identified_session can't be called, so a grant that "
                            "names no identity is handed no session id")
                else:
                    text = ("its on_identified_session can't be called, so it "
                            "is handed no session id")
                rows.append(StatusRow(f"{entry.module} session", "warn", text))
            elif identified is None and take is not None and not callable(take):
                if still:
                    text = ("its on_chat_session can't be called, so the id is handed "
                            "through on_chat_session_as")
                else:
                    text = ("its on_chat_session can't be called, so it is "
                            "handed no session id")
                rows.append(StatusRow(f"{entry.module} session", "warn", text))
            if served and any(t.name == startup_mod.TOOL_NAME for t in entry.provider.tools):
                rows.append(StatusRow(f"{entry.module} tool {startup_mod.TOOL_NAME}", "warn",
                                      "left out: the connector serves its own startup"))
            if facilitate_served and any(t.name == facilitate_mod.TOOL_NAME
                                         for t in entry.provider.tools):
                rows.append(StatusRow(f"{entry.module} tool {facilitate_mod.TOOL_NAME}",
                                      "warn",
                                      "left out: the connector serves its own facilitate"))
        name = startup_mod.TOOL_NAME
        if name in self.withheld:
            rows.append(StatusRow(name, "warn", "startup is withheld"))
            return rows
        sections = self.sections()
        instructions_enabled = startup_mod.settings.instructions_enabled()
        if not sections and not instructions_enabled:
            rows.append(StatusRow(name, "warn",
                                  "startup isn't served: no module gives a section"))
            return rows
        parts = []
        if instructions_enabled:
            parts.append("serves layered instructions")
        if sections:
            parts.append("serves the sections " + ", ".join(
                f"{section.kind} ({module})" for module, section in sections))
        text = "; ".join(parts)
        hung = self.startup.reads.running_longer(startup_mod.HUNG_READ_S)
        if hung:
            rows.append(StatusRow(name, "warn", text + "; " + "; ".join(
                f"the {kind} section's read from {module} has run {age:.0f} s, so it shows "
                f"late until that read ends or the connector restarts"
                for module, kind, age in hung)))
        else:
            rows.append(StatusRow(name, "ok", text))
        return rows


def _said(answer: object) -> str | None:
    """A session taker's answer when it is text, the only kind that says something."""
    return answer if isinstance(answer, str) else None


def _taking_as(take_as: Callable[[str, str | None], bool | str | None],
               identity: str | None) -> Callable[[str, str], bool | str | None]:
    """Call `take_as` with the session id and `identity`. False means not taken. A word
    is text. Any other answer is dropped."""

    def take(_identifier: str, session: str) -> bool | str | None:
        answer = take_as(session, identity)
        if answer is False:
            return False
        return _said(answer)

    return take


class Runs:
    """Calls run in threads of their own, one at a time for each key: a key whose call
    hasn't ended is handed that call's future in place of a new call. Each future ends
    with `(True, value)`, or `(False, exc)` for a call that raised."""

    def __init__(self, name: str):
        self.name = name
        self._lock = threading.Lock()
        self._runs: dict[str, concurrent.futures.Future] = {}

    def start(self, key: str, fn: Callable[[], object]) -> concurrent.futures.Future:
        """The future of `fn()` under `key`: the running one, or a new one in a thread."""
        with self._lock:
            run = self._runs.get(key)
            if run is not None:
                return run
            run = self._runs[key] = concurrent.futures.Future()
        thread = threading.Thread(target=self._call, args=(key, run, fn), daemon=True,
                                  name=f"{self.name}-{key}")
        try:
            thread.start()
        except Exception as exc:  # noqa: BLE001 - handed back as a call that raised
            self._end(key, run, (False, exc))
        return run

    def awaitable(self, key: str, fn: Callable[[], object]) -> asyncio.Future:
        """`start(key, fn)` as a future of the running loop. Giving it up leaves the call,
        which later readers may wait for, as it is."""
        return _settled_in(asyncio.get_running_loop(), self.start(key, fn))

    def running(self) -> list[str]:
        """The keys whose call hasn't ended."""
        with self._lock:
            return sorted(self._runs)

    def _call(self, key: str, run: concurrent.futures.Future, fn: Callable[[], object]
              ) -> None:
        try:
            outcome = (True, fn())
        except BaseException as exc:  # noqa: BLE001 - handed back to the readers
            outcome = (False, exc)
        self._end(key, run, outcome)

    def _end(self, key: str, run: concurrent.futures.Future,
             outcome: tuple[bool, object]) -> None:
        with self._lock:
            self._runs.pop(key, None)
        run.set_result(outcome)


def _late(wait_s: float) -> str:
    return f"it took longer than {wait_s:g} s"


def _settled_in(loop: asyncio.AbstractEventLoop, result: concurrent.futures.Future
                ) -> asyncio.Future:
    """A future of `loop` that gets `result`'s value. Giving it up leaves `result`, which
    other answers wait for too, as it is."""
    future = loop.create_future()

    def settle(value: object) -> None:
        if not future.done():
            future.set_result(value)

    def ended(done: concurrent.futures.Future) -> None:
        try:
            loop.call_soon_threadsafe(settle, done.result())
        except RuntimeError:
            pass  # the loop closed while the function ran

    result.add_done_callback(ended)
    return future


__all__ = ["Loaded", "REPLY_LATE_MAX", "REPLY_WAIT_S", "Registry", "Runs", "START_WAIT",
           "STATUS_WAIT_S", "STOP_WAIT", "load"]
