"""The app names comms' provider acts as, each with a binding, tools and a ringer of its
own while a sign-in acts as it.

`Apps` holds the bound app names: each of comms' app names (`ConnectorConfig.name_set`
past the configured names, which the provider binds itself) that the last set the
connector pushed (`push`, the identities of its live sign-ins and keys) holds, or that a
call first needs (`take`). A name joins when a push or a call first needs it: its link
starts, which provisions it as a standing name when missing, and its tools and, while
ringing is on, its ringer start with it. It leaves when a push no longer has it: its
ringer is stopped, then its link, and its mail waits at the daemon as any standing
name's does. Its address file stays, so a later sign-in takes the name again.

One lock guards the set, held only to look at it and to start a link with no wait, so a
name never has two links. The close of a ring attempt left open and the wait for the
first bind are outside it. A name outside the app names is never bound: `take` answers
None for it and touches nothing.

A ringer runs on the connector's loop, which `start` is called on; every other method here
but `stop` is called from a thread off it. A departing name's ringer stop stays owned
until it ends, also when the provider stops meanwhile.
"""

from __future__ import annotations

import asyncio
import functools
import logging
import threading
from collections.abc import Callable, Iterable
from concurrent.futures import Future, TimeoutError as FutureTimeout
from dataclasses import dataclass

from .. import ring as ring_mod
from ..config import CommsConfig
from .link import FIRST_WAIT, Link
from .ringer import Ringer
from .tools import Tools

log = logging.getLogger("comms.connector.identities")

#: Seconds a departing name's ringer may take to stop before its link is closed anyway.
RINGER_STOP_WAIT = 5.0


@dataclass(eq=False)
class Bound:
    """One bound app name. `closed` is set before its ringer is stopped, so a start still
    queued on the loop starts nothing."""

    identity: str
    link: Link
    tools: Tools
    closed: bool = False
    ringer_stop: Future[None] | None = None
    link_stopped: bool = False


class Apps:
    """The bound app names. `make_link(identity, operator=...)` builds a link and
    `make_tools(link)` its tools; `rings` is whether mail rings a chat at all;
    `live_for(name)` whether a live sign-in can act as `name`, which a webhook ring
    needs."""

    def __init__(self, cfg: CommsConfig, env: dict[str, str], *, make_link: Callable,
                 make_tools: Callable, rings: bool,
                 live_for: Callable[[str], bool] | None = None):
        self.cfg = cfg
        self.env = env
        connector = cfg.connector
        #: Every name comms acts for, and the app names among them this set binds.
        self.name_set: tuple = connector.name_set
        self.names: frozenset = frozenset(connector.name_set) - frozenset(connector.names)
        self.make_link = make_link
        self.make_tools = make_tools
        self.rings = rings
        #: Whether a live sign-in can act as a name now, for a webhook ring.
        self.live_for = live_for
        self._lock = threading.Lock()
        self._bound: dict[str, Bound] = {}
        self._departing: set[Bound] = set()
        self._stopped = False
        self._loop: asyncio.AbstractEventLoop | None = None

    # ---------------------------------------------------------------- lifecycle
    async def start(self) -> None:
        """Note the connector's loop, which each ringer runs on. Binds nothing: a name
        joins at a push or a call."""
        self._loop = asyncio.get_running_loop()

    async def stop(self) -> None:
        """Stop every ringer, then every link, a departing name's included. Nothing is
        bound afterwards."""
        with self._lock:
            self._stopped = True
            gone = [*self._bound.values(), *self._departing]
            self._bound = {}
        for one in gone:
            one.closed = True
            if one.ringer_stop is not None:
                try:
                    await asyncio.wrap_future(one.ringer_stop)
                except Exception:
                    log.exception("the ringer of %s failed while stopping", one.identity)
                one.tools.ringer = None
            elif one.tools.ringer is not None:
                await one.tools.ringer.stop()
                one.tools.ringer = None
        await asyncio.gather(*(asyncio.to_thread(one.link.stop) for one in gone))
        with self._lock:
            self._departing.clear()

    # ---------------------------------------------------------------- reads
    def get(self, identity: str) -> Bound | None:
        """The bound app name `identity`, or None."""
        with self._lock:
            return self._bound.get(identity)

    def all(self) -> list[Bound]:
        """Every bound app name, by name."""
        with self._lock:
            held = list(self._bound.values())
        return sorted(held, key=lambda one: one.identity)

    # ---------------------------------------------------------------- the set
    def take(self, identity: str, wait_s: float = FIRST_WAIT) -> Bound | None:
        """`identity` bound: the one in the set, else a new one, once its first bind has
        an answer or `wait_s` has passed. None for a name outside the app names, and once
        the provider has stopped."""
        if identity not in self.names:
            return None
        one = self.get(identity)
        if one is None:
            if self.rings:
                self._close_open(identity)
            one = self._enter(identity)
            if one is None:
                return None
        one.link.wait_first(wait_s)
        return one

    def push(self, ids: Iterable[str | None]) -> None:
        """Make the set each app name of `ids`: the others leave, the new ones join."""
        wanted = {name for name in ids if name in self.names}
        with self._lock:
            if self._stopped:
                return
            gone = [self._bound.pop(name) for name in list(self._bound)
                    if name not in wanted]
            for one in gone:
                self._begin_leave(one)
        for one in gone:
            if one.ringer_stop is not None:
                one.ringer_stop.add_done_callback(
                    functools.partial(self._on_ringer_stopped, one))
            self._leave(one)
        for name in sorted(wanted):
            self.take(name, 0)

    def _close_open(self, name: str) -> None:
        """Close a ring attempt an earlier process left open in `name`'s address file."""
        try:
            ring_mod.close_open(name=name, names=self.name_set, env=self.env)
        except OSError as exc:
            log.warning("the address file of %s couldn't be read or written: %s", name, exc)

    def _enter(self, name: str) -> Bound | None:
        """The set's `name`, its link started when it had none; None once stopped."""
        with self._lock:
            if self._stopped:
                return None
            one = self._bound.get(name)
            if one is not None:
                return one
            link = self.make_link(name, operator=self.cfg.provision.operator)
            one = Bound(name, link, self.make_tools(link))
            if self.rings:
                connector = self.cfg.connector
                one.tools.ringer = Ringer(
                    one.tools, identity=name, names=self.name_set,
                    carries_text=connector.ring_text, claude=connector.claude,
                    account=connector.account, env=self.env,
                    live=(functools.partial(self.live_for, name)
                          if self.live_for is not None else None))
            link.start(0)
            self._bound[name] = one
        if one.tools.ringer is not None:
            self._on_loop(functools.partial(self._start_ringer, one))
        log.info("a sign-in acts as %s: it is bound", name)
        return one

    @staticmethod
    def _start_ringer(one: Bound) -> None:
        if not one.closed and one.tools.ringer is not None:
            one.tools.ringer.start()

    def _leave(self, one: Bound) -> None:
        """Stop `one`'s ringer, then its link. Its mail waits at the daemon."""
        future = one.ringer_stop
        if future is not None:
            try:
                future.result(RINGER_STOP_WAIT)
            except FutureTimeout:
                log.warning("the ringer of %s didn't stop within %g s", one.identity,
                            RINGER_STOP_WAIT)
            except Exception:
                log.exception("the ringer of %s failed while stopping", one.identity)
        one.link.stop()
        with self._lock:
            one.link_stopped = True
            if future is None or future.done():
                self._departing.discard(one)
        log.info("no sign-in acts as %s any more: its binding is closed", one.identity)

    def _begin_leave(self, one: Bound) -> None:
        """Mark `one` departing and schedule its ringer stop without waiting. Called with
        the lock held."""
        one.closed = True
        ringer = one.tools.ringer
        loop = self._loop
        if ringer is None or loop is None:
            return
        ringer.cancelled.set()
        stop = ringer.stop()
        try:
            one.ringer_stop = asyncio.run_coroutine_threadsafe(stop, loop)
        except RuntimeError:
            stop.close()
            return
        self._departing.add(one)

    def _on_ringer_stopped(self, one: Bound, _future: Future[None]) -> None:
        """Forget a departure once both its ringer and link have stopped."""
        with self._lock:
            one.tools.ringer = None
            if one.link_stopped:
                self._departing.discard(one)

    def _on_loop(self, fn: Callable[[], None]) -> bool:
        """Run `fn` soon on the connector's loop. False when there is none, or it has
        closed."""
        loop = self._loop
        if loop is None:
            return False
        try:
            loop.call_soon_threadsafe(fn)
        except RuntimeError:
            return False
        return True


__all__ = ["Apps", "Bound", "RINGER_STOP_WAIT"]
