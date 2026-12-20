"""The identities comms' provider acts as, each with a binding, tools and a ringer of its
own.

`Identities` holds the bound set: the default identity, from the provider's start to its
stop, and each name of the last set the connector pushed (`push`, the identities of its
live sign-ins and keys) that comms takes (`app_names.refusal`). A name enters the set when
a push or a call first needs it and leaves it when a push no longer has it: its ringer is
stopped, then its link, and its mail waits at the daemon as any standing name's does. Its
address file stays, so a later sign-in takes the name again.

One lock guards the set, held only to look at it and to start a link with no wait, so a
name never has two links. Whether comms takes the name, its address file and the wait for
the first bind are outside it. A name comms doesn't take is kept in `_unused` with why,
and looked at again at each push and each call.

A ringer runs on the connector's loop, which `start` is called on; every other method here
but `stop` is called from a thread off it.
"""

from __future__ import annotations

import asyncio
import functools
import logging
import threading
from collections.abc import Callable, Iterable
from concurrent.futures import Future, TimeoutError as FutureTimeout
from dataclasses import dataclass

from .. import app_names
from .. import chat_address as address_mod
from .. import ring as ring_mod
from ..config import CommsConfig
from .link import FIRST_WAIT, Link
from .ringer import Ringer
from .tools import Tools

log = logging.getLogger("comms.connector.identities")

#: Seconds a departing identity's ringer may take to stop before its link is closed anyway.
RINGER_STOP_WAIT = 5.0


@dataclass(eq=False)
class Bound:
    """One identity of the set. `closed` is set before its ringer is stopped, so a start
    still queued on the loop starts nothing."""

    identity: str
    link: Link
    tools: Tools
    closed: bool = False
    ringer_stop: Future[None] | None = None
    link_stopped: bool = False


class Identities:
    """The bound set. `make_link(identity, operator=...)` builds a link and
    `make_tools(link, default)` its tools; `rings` is whether mail rings a chat at
    all."""

    def __init__(self, cfg: CommsConfig, env: dict[str, str], *, make_link: Callable,
                 make_tools: Callable, rings: bool):
        self.cfg = cfg
        self.env = env
        self.default: str = cfg.connector.identity
        self.make_link = make_link
        self.make_tools = make_tools
        self.rings = rings
        self._unused: dict[str, str] = {}
        self._lock = threading.Lock()
        self._bound: dict[str, Bound] = {}
        self._departing: set[Bound] = set()
        self._stopped = False
        self._loop: asyncio.AbstractEventLoop | None = None

    # ---------------------------------------------------------------- lifecycle
    async def start(self) -> None:
        """Bind the default identity, waiting for its first bind's answer."""
        self._loop = asyncio.get_running_loop()
        await asyncio.to_thread(self.take, None)

    async def stop(self) -> None:
        """Stop every ringer, then every link. Nothing is bound afterwards."""
        with self._lock:
            self._stopped = True
            gone = [*self._bound.values(), *self._departing]
        for one in gone:
            one.closed = True
            if one.ringer_stop is not None:
                await asyncio.wrap_future(one.ringer_stop)
                one.tools.ringer = None
            elif one.tools.ringer is not None:
                await one.tools.ringer.stop()
                one.tools.ringer = None
        await asyncio.gather(*(asyncio.to_thread(one.link.stop) for one in gone))

    # ---------------------------------------------------------------- reads
    def get(self, identity: str | None) -> Bound | None:
        """The bound identity `identity` (None: the default), or None."""
        with self._lock:
            return self._bound.get(identity or self.default)

    def all(self) -> list[Bound]:
        """Every bound identity, the default first, then by name."""
        with self._lock:
            held = list(self._bound.values())
        return sorted(held, key=lambda one: (one.identity != self.default, one.identity))

    def refusals(self) -> list[tuple[str, str]]:
        """Each name a live sign-in has that comms doesn't take, with why."""
        with self._lock:
            return sorted(self._unused.items())

    # ---------------------------------------------------------------- the set
    def refusal(self, identity: str) -> str | None:
        """Why comms doesn't take `identity`, or None. Changes nothing."""
        return app_names.refusal(identity, self.cfg, env=self.env)

    def take(self, identity: str | None, wait_s: float = FIRST_WAIT
             ) -> tuple[Bound | None, str | None]:
        """`identity` (None: the default), bound: the one in the set, else a new one, once
        its first bind has an answer or `wait_s` has passed. `(None, why)` when comms
        doesn't take the name, or the provider has stopped."""
        name = identity or self.default
        one = self.get(name)
        if one is None:
            why = self.refusal(name) or self._make_file(name)
            if why is not None:
                with self._lock:
                    if self._unused.get(name) != why:
                        log.warning("the identity %s isn't used: %s", name, why)
                    self._unused[name] = why
                return None, why
            one = self._enter(name)
            if one is None:
                return None, "comms' tools have stopped"
        one.link.wait_first(wait_s)
        return one, None

    def push(self, ids: Iterable[str | None]) -> None:
        """Make the set the default identity and each name of `ids` comms takes."""
        wanted = {self.default} | {name for name in ids if name is not None}
        with self._lock:
            if self._stopped:
                return
            gone = [self._bound.pop(name) for name in list(self._bound)
                    if name not in wanted]
            for one in gone:
                self._begin_leave(one)
            for name in set(self._unused) - wanted:
                del self._unused[name]
        for one in gone:
            if one.ringer_stop is not None:
                one.ringer_stop.add_done_callback(
                    functools.partial(self._on_ringer_stopped, one))
            self._leave(one)
        for name in sorted(wanted):
            self.take(name, 0)

    def _make_file(self, name: str) -> str | None:
        """Write `name`'s address file, which says the name is comms' own, and close a ring
        attempt an earlier process left open. Returns why that failed, for a name other
        than the default, which needs no file to be bound."""
        try:
            address_mod.ensure(name, self.env)
            if self.rings:
                ring_mod.close_open(self.env, identity=name)
        except OSError as exc:
            log.warning("the address file of %s couldn't be written: %s", name, exc)
            if name != self.default:
                return "its address file couldn't be written"
        return None

    def _enter(self, name: str) -> Bound | None:
        """The set's `name`, its link started when it had none; None once stopped."""
        with self._lock:
            if self._stopped:
                return None
            self._unused.pop(name, None)
            one = self._bound.get(name)
            if one is not None:
                return one
            link = self.make_link(name, operator=self.cfg.provision.operator)
            one = Bound(name, link, self.make_tools(link, default=name == self.default))
            if self.rings:
                connector = self.cfg.connector
                one.tools.ringer = Ringer(
                    one.tools, identity=name, carries_text=connector.ring_text,
                    claude=connector.claude, env=self.env)
            link.start(0)
            self._bound[name] = one
        if one.tools.ringer is not None:
            self._on_loop(functools.partial(self._start_ringer, one))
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
        """Mark `one` departing and schedule its ringer stop without waiting."""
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
        """Run `fn` soon on the connector's loop. False when that loop has closed."""
        try:
            self._loop.call_soon_threadsafe(fn)
        except RuntimeError:
            return False
        return True


__all__ = ["Bound", "Identities", "RINGER_STOP_WAIT"]
