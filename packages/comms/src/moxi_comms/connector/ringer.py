"""The ringer: the asyncio task comms' provider starts on the connector's loop, which rings
the connector identity's chat with the link's mail, a verified agent's (`ring`, which
holds the steps, the state, the text and the command this task runs).

It is owned by `tools.Tools` and reads that object's `waiting`, takes its `_opening` and
adds to its `consumed`, so no ring picks mail while a `send_and_wait` call runs and a
message the ring carried is never shown again by a later wait. It waits for a push, a
bind or a close of the link, the end of the last running `send_and_wait` (`kick`), or the
time the clock allows; blocking work (the file, the open and settle, `claude`) runs off
the loop in threads. `status_rows` gives the provider's `ring` row.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Callable

from .. import chat_address as address_mod
from ..client import DaemonError, DaemonOffline
from ..ring import (ABORT, ACCEPTED, RING_GAP_S, Attempt, Plan, address_ok, aged_closed,
                    attempt, clock_wait, form, notice_text, open_wait, plan, resolve,
                    ring_identity, ring_text, ringable, run_claude, say, view)
from ..ring import redaction as default_redaction

log = logging.getLogger("comms.connector.ringer")


class Ringer:
    """The ringer: one asyncio task on the connector's loop, owned by `tools` (its
    `waiting`, `_opening` and `consumed`), ringing `identity`'s chat for the link's
    mail. `redaction` is comms' `chat_redaction.redaction`; `run` the command's runner;
    `clock` the wall clock; `resolver` resolves the claude command."""

    def __init__(self, tools, *, identity: str, text: bool = True, claude: str = "",
                 env=None, clock: Callable[[], float] = time.time, run=run_claude,
                 redaction: Callable | None = None,
                 resolver: Callable[[str | None], str | None] = resolve):
        self.tools = tools
        self.link = tools.link
        self.identity = identity
        self.text = text
        self.claude_setting = claude
        self.env = env
        self.clock = clock
        self.run = run
        self.redaction = redaction or default_redaction
        self.resolver = resolver
        self.task: asyncio.Task | None = None
        self.cancelled = threading.Event()
        self._kick: asyncio.Event | None = None
        #: The claude path held after it couldn't be started: (path, until, why).
        self.held: tuple[str, float, str] | None = None
        self.missing = False
        #: The last attempt's end: an `Attempt`, or None before the first.
        self.last: Attempt | None = None

    # ---------------------------------------------------------------- lifecycle
    def start(self) -> None:
        self._kick = asyncio.Event()
        self.cancelled.clear()
        self.task = asyncio.get_running_loop().create_task(self._loop(),
                                                           name="comms-ringer")

    async def stop(self) -> None:
        self.cancelled.set()
        if self.task is not None:
            self.task.cancel()
            try:
                await self.task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self.task = None

    def kick(self) -> None:
        """Look again now: the last running send_and_wait ended."""
        if self._kick is not None:
            self._kick.set()

    async def _loop(self) -> None:
        while not self.cancelled.is_set():
            event = self.link.waiter()
            self._kick.clear()
            try:
                try:
                    delay = await self.once()
                except asyncio.CancelledError:
                    raise
                except Exception:  # noqa: BLE001 - the ring never stops the connector
                    log.exception("the ringer's look failed; it looks again in %s s",
                                  RING_GAP_S)
                    delay = float(RING_GAP_S)
                if delay == 0:
                    continue
                waits = [asyncio.ensure_future(event.wait()),
                         asyncio.ensure_future(self._kick.wait())]
                try:
                    await asyncio.wait(waits, timeout=delay,
                                       return_when=asyncio.FIRST_COMPLETED)
                finally:
                    for w in waits:
                        w.cancel()
            finally:
                self.link.forget(event)

    # ---------------------------------------------------------------- one look
    async def once(self) -> float | None:
        """One pass of the steps: look, pick and open, then the attempt. Returns the
        seconds until the next look is due (None: only at the next wake; 0: now)."""
        now = self.clock()
        claude = self.resolver(self.claude_setting)
        self.missing = claude is None
        if claude is None:
            return None
        if self.held is not None:
            path, until, _why = self.held
            if path == claude and now < until:
                return until - now
            self.held = None
        doc = await asyncio.to_thread(self.look, now)
        if address_ok(doc, self.identity) is not None:
            return None
        wait = open_wait(doc, now)
        if wait is not None:
            return wait + 1
        wait = clock_wait(doc, now)
        if wait > 0:
            return wait
        if self.tools.waiting or not ringable(self.link.pending(), doc):
            return None
        async with self.tools._opening:
            if self.tools.waiting:
                return None
            picked = ringable(self.link.pending(), doc)
            if not picked:
                return None
            chat_redact, _why = self.redaction()
            the_plan = (await asyncio.to_thread(plan, picked, chat_redact) if self.text
                        else Plan(counted=[str(p["message_id"]) for p in picked]))
            digest, kept = None, []
            if the_plan.frames:
                try:
                    answer = await asyncio.to_thread(self.link.open_digest,
                                                     list(the_plan.frames))
                except (DaemonError, DaemonOffline) as exc:
                    log.warning("the ring's digest couldn't be opened: %s", exc)
                    return None
                digest = answer.get("digest")
                got = {str(i) for i in answer.get("ids") or ()}
                kept = [mid for mid in the_plan.frames if mid in got]
        counted = the_plan.counted
        if not kept and not counted:
            await asyncio.to_thread(self._settle, digest, ABORT)
            return None
        frames_ids = kept
        if kept:
            text = ring_text(ring_identity(self.identity, chat_redact), [
                the_plan.frames[m] for m in kept], len(counted))
        else:
            by_id = {str(p["message_id"]): p for p in picked}
            text = notice_text(ring_identity(self.identity, chat_redact),
                               [by_id[m] for m in counted], chat_redact)
        ids = [*frames_ids, *counted]
        loop = asyncio.get_running_loop()

        def settle(cls: str) -> None:
            self._settle(digest, cls)
            if cls == ACCEPTED and digest is not None:
                loop.call_soon_threadsafe(self._consumed, list(kept))

        result = await asyncio.shield(asyncio.to_thread(
            attempt, identity=self.identity, session=doc["session"], text=text, ids=ids,
            claude=claude, now=now, env=self.env, run=self.run, cancelled=self.cancelled,
            expect=doc, settle=settle))
        if result.changed:
            return 0
        self._record(result, ids, picked, chat_redact, doc["session"], len(kept),
                     len(counted), claude)
        return 0

    def look(self, now: float) -> dict:
        """The file, read, with an attempt open past its age closed first (one write)."""
        doc = address_mod.read(self.env)
        if doc is not None and open_wait(view(doc), now) == 0.0:
            doc = address_mod.update(lambda old: aged_closed(old, now), self.env)
        return view(doc)

    def _settle(self, digest, cls: str) -> None:
        if digest is None:
            return
        try:
            self.link.settle(digest, handled=cls == ACCEPTED)
        except (DaemonError, DaemonOffline) as exc:
            log.warning("the ring's digest %s couldn't be settled (%s); its messages "
                        "wait again", digest, exc)

    def _consumed(self, ids) -> None:
        from .tools import SHOWN_MAX

        for mid in ids:
            self.tools.consumed[mid] = None
        while len(self.tools.consumed) > SHOWN_MAX:
            self.tools.consumed.popitem(last=False)

    def _record(self, result: Attempt, ids, picked, redact, session, below, more,
                claude) -> None:
        result.reason = say(result.reason, redact) if result.cls != ABORT else result.reason
        self.last = result
        if result.cls == ABORT and "couldn't be started" in (result.reason or ""):
            self.held = (claude, self.clock() + RING_GAP_S, result.reason)
        names = sorted({str((p.get("author") or {}).get("name") or "") for p in picked
                        if str(p["message_id"]) in ids})
        log.info("ring attempt %s at %s to a %s session: %d carried, %d counted, from %s: "
                 "%s%s", result.seq, address_mod.stamp(result.at or 0), form(session),
                 below, more, ", ".join(n for n in names) if redact else f"{len(names)} "
                 "senders", result.cls, f" ({result.reason})" if result.reason else "")

    # ---------------------------------------------------------------- status
    def status_rows(self) -> list[tuple[str, str, str]]:
        if self.missing:
            return [("ring", "warn", "the claude command isn't on this machine's PATH; "
                     "set [connector] claude to its path, mail waits for check_messages")]
        if self.held is not None and self.clock() < self.held[1]:
            return [("ring", "warn", self.held[2])]
        last = self.last
        if last is None or last.cls is None:
            return [("ring", "ok", "on; no ring since the connector started")]
        when = address_mod.stamp(last.at or 0)
        text = f"last attempt {when}: {last.cls}" + (
            f" ({last.reason})" if last.reason else "")
        return [("ring", "ok" if last.cls == ACCEPTED else "warn", text)]




__all__ = ["Ringer"]
