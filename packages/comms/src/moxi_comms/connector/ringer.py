"""The ringer: the asyncio task comms' provider starts on the connector's loop, which rings
the connector identity's chat with the link's mail, a verified agent's (`ring`, which
holds the steps, the state, the text and the command this task runs).

It is owned by `tools.Tools` and reads that object's `waiting` and takes its `_opening`,
so no ring picks mail while a `send_and_wait` call runs. It waits for a push, a
bind or a close of the link, the end of the last running `send_and_wait` (`kick`), an
address startup's hand-off wrote (`wake`), the time the clock allows, or `IDLE_LOOK_S`;
blocking work (the file, the open and settle, `claude`, the alert) runs off the loop in
threads. Each look that doesn't go straight on to another posts the alert the address
owes (`ring.tell_owed`). `status_rows` gives the provider's `ring` row.

Each look first asks which route the name rings by (`wakes.route`, its key read from
the credential chain only for a name with an entry). A webhook name rings only by its
webhook, and only while a live sign-in can act as it (`live`); it needs no recorded
address, no `claude` command and no account, and the stale mark goes into the entry it
rang. An unreadable `wakes.json` holds every look.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import functools
import time
from collections.abc import Callable, Sequence

from .. import chat_activity
from .. import chat_address as address_mod
from .. import wakes
from ..client import DaemonError, DaemonOffline
from ..ring import (ABORT, ACCEPTED, BY_LINK, RING_BACKOFF_S, UNKNOWN, Attempt, Plan,
                    address_ok, aged_closed, attempt, clock_wait, log_attempt, notice_text,
                    open_wait, plan, resolve, ring_env, ring_identity, framed_text,
                    ringable, run_claude, shown_reason, tell_owed, view)
from ..ring import redaction as default_redaction

log = logging.getLogger("comms.connector.ringer")

#: The longest the loop waits between two looks, in seconds, so a `claude` command found
#: again, or an alert another process's ring owes, is seen without new mail.
IDLE_LOOK_S = 300

class Ringer:
    """The ringer: one asyncio task on the connector's loop, owned by `tools` (its
    `waiting` and `_opening`), ringing `identity`'s chat for the link's
    mail. `names` is every name the connector acts for, as it read them at start
    (`ConnectorConfig.names`), which picks `identity`'s address file
    (`chat_address`). `carries_text` is `[connector] ring_text`: a ring carries the mail
    in frames, or, false, only the notice. `account` is `[connector] account`, the Claude
    account the command runs as (`ring.ring_env`, read at each look). `redaction` is
    comms' `chat_redaction.redaction`; `run` the command's runner; `clock` the wall clock;
    `resolver` resolves the claude command. `live` answers whether a live sign-in can
    act as `identity` now (None: none can), which a webhook ring needs; `router` answers
    the name's route (`wakes.route` with its key) and `sender` is the webhook's step
    (`wakes.send`), for a test."""

    def __init__(self, tools, *, identity: str, names: Sequence[str],
                 carries_text: bool = True,
                 claude: str = "", account: str = "", env=None,
                 clock: Callable[[], float] = time.time,
                 run=run_claude, redaction: Callable | None = None,
                 resolver: Callable[[str | None], str | None] = resolve,
                 live: Callable[[], bool] | None = None,
                 router: Callable | None = None, sender: Callable = wakes.send):
        self.tools = tools
        self.link = tools.link
        self.identity = identity
        self.names = tuple(names)
        self.carries_text = carries_text
        self.claude_setting = claude
        self.account = account
        self.env = env
        self.clock = clock
        self.run = run
        self.redaction = redaction or default_redaction
        self.resolver = resolver
        self.live = live
        self.router = router or self._route
        self.sender = sender
        #: The last look's route (`wakes.Route`); None before the first.
        self.route: wakes.Route | None = None
        self.task: asyncio.Task | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self.cancelled = threading.Event()
        self._kick: asyncio.Event | None = None
        #: The claude path held after it couldn't be started: (path, until, why).
        self.held: tuple[str, float, str] | None = None
        self.missing = False
        #: Why the account can't be rung as (`ring.ring_env`); None when it can.
        self.account_refused: str | None = None
        #: The last attempt's end: an `Attempt`, or None before the first.
        self.last: Attempt | None = None

    # ---------------------------------------------------------------- lifecycle
    def start(self) -> None:
        self._kick = asyncio.Event()
        self.cancelled.clear()
        self.loop = asyncio.get_running_loop()
        self.task = self.loop.create_task(self._loop(), name="comms-ringer")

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
        """Look again now: the last running send_and_wait ended, or (`wake`) startup's
        hand-off wrote the address."""
        if self._kick is not None:
            self._kick.set()

    def wake(self) -> None:
        """`kick` from a thread off the loop: startup's hand-off recorded or refreshed
        the address, or cleared a stale one, so mail already waiting can ring."""
        loop = self.loop
        if loop is None or self.cancelled.is_set():
            return
        try:
            loop.call_soon_threadsafe(self.kick)
        except RuntimeError:               # the loop has closed: nothing to wake
            pass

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
                                  RING_BACKOFF_S)
                    delay = float(RING_BACKOFF_S)
                if delay == 0:
                    continue
                delay = IDLE_LOOK_S if delay is None else min(delay, IDLE_LOOK_S)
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
        """One look, then, unless the next is due now, the alert the address owes.
        Returns the seconds until the next look is due (None: only at the next wake; 0:
        now); an alert still owed is tried again within `RING_BACKOFF_S`, or at the
        next look if that comes sooner."""
        delay = await self._look_and_ring()
        if delay != 0 and await asyncio.to_thread(
                tell_owed, self.identity, names=self.names, env=self.env):
            return float(RING_BACKOFF_S) if delay is None else min(delay, RING_BACKOFF_S)
        return delay

    def _route(self) -> wakes.Route:
        return wakes.route(self.identity, env=self.env, keys=True)

    def _is_live(self) -> bool:
        try:
            return bool(self.live is not None and self.live())
        except Exception:  # noqa: BLE001 - a set that can't be read: no live sign-in
            log.exception("whether a sign-in acts as %s couldn't be read", self.identity)
            return False

    async def _look_and_ring(self) -> float | None:
        """One pass of the steps: the route, look, pick and open, then the attempt."""
        now = self.clock()
        route = await asyncio.to_thread(self.router)
        self.route = route
        if route.kind == wakes.HELD:
            return float(RING_BACKOFF_S)
        if route.kind == wakes.WEBHOOK:
            self.missing, self.account_refused, self.held = False, None, None
            if not self._is_live():
                return None
            if route.why is not None or route.key is None:
                return float(RING_BACKOFF_S)
            send = functools.partial(self.sender, route.entry["url"], route.key,
                                     cancelled=self.cancelled)
            return await self._ring(now, route=route, send=send)
        claude = self.resolver(self.claude_setting)
        self.missing = claude is None
        await asyncio.to_thread(self._command_seen, now)
        if claude is None:
            return None
        child_env, self.account_refused = await asyncio.to_thread(ring_env, self.account,
                                                                  self.env)
        if self.account_refused is not None:
            return None
        if self.held is not None:
            path, until, _why = self.held
            if path == claude and now < until:
                return until - now
            self.held = None
        return await self._ring(now, claude=claude, child_env=child_env)

    async def _ring(self, now: float, *, claude: str | None = None, child_env=None,
                    route: wakes.Route | None = None,
                    send: Callable | None = None) -> float | None:
        """The look, the pick and the attempt, by the claude route (`claude`, to the
        recorded address) or by the webhook (`send`, needing no address)."""
        doc = await asyncio.to_thread(self.look, now)
        if send is None and address_ok(doc, self.identity) is not None:
            return None
        wait = open_wait(doc, now)
        if wait is not None:
            return wait + 1
        wait = clock_wait(doc, now)
        if wait > 0:
            return wait
        if self.tools.waiting:
            return None
        async with self.tools._opening:
            if self.tools.waiting:
                return None
            awaited = self.tools.awaited
            picked = []
            try:
                has_unread = getattr(self.link, "has_unread", False)
                if has_unread:
                    front = await asyncio.to_thread(
                        self.link.unread, {"order": "newest", "front": "only",
                                           "skip_replies_to": sorted(awaited)})
                    picked = ringable(front.get("messages") or (), doc)
            except (DaemonError, DaemonOffline) as exc:
                log.warning("the ring couldn't read front mail: %s", exc)
                return None
            if not picked:
                pending = [p for p in self.link.pending()
                           if str(p.get("reply_to") or "") not in awaited]
                picked = ringable(pending, doc)
            if not picked:
                return None
            # secrets' first import, its entry-point scan and the chat sets' self-test
            chat_redact, _why = await asyncio.to_thread(self.redaction)
            the_plan = (await asyncio.to_thread(plan, picked, chat_redact) if self.carries_text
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
        ids = [*kept, *counted]
        settled: list[str] = []

        def settle(cls: str) -> None:
            settled.append(cls)
            self._settle(digest, cls, kept)

        try:
            text = await asyncio.to_thread(self._text, the_plan, kept, picked,
                                           chat_redact)
            result = await asyncio.shield(asyncio.to_thread(
                attempt, identity=self.identity, names=self.names,
                session=None if send else doc["session"], text=text, ids=ids,
                claude=claude, now=now, env=self.env, run=self.run, child_env=child_env,
                cancelled=self.cancelled, expect=doc, settle=settle, post=send))
        except asyncio.CancelledError:
            raise                          # the attempt's thread runs on and settles
        except Exception:
            # The text that failed, or a write that failed at the claim, the outcome or
            # the abort: the digest is settled unread, so check_messages returns its
            # mail. The file decides the rest: no claim written puts the ids back as they
            # were; a claim left open keeps them `open`, never rung again, until the age
            # close makes them `done`.
            if not settled:
                await asyncio.to_thread(self._settle, digest, UNKNOWN)
            raise
        if result.changed:
            return 0
        if route is not None:
            await asyncio.to_thread(self._webhook_ended, route, result)
        self._record(result, ids, picked, chat_redact, None if send else doc["session"],
                     len(kept), len(counted), claude,
                     webhook=route.host if route is not None else None)
        return 0

    def _webhook_ended(self, route: wakes.Route, result: Attempt) -> None:
        """After a webhook ring: the stale mark, into the entry it rang, for an answer
        that asks for one, and the attempt's end in the name's address file for `wake
        list`."""
        if result.status in wakes.STALE_STATUSES:
            wakes.mark_stale(self.identity, route.entry, result.status, env=self.env)
        last = {"seq": result.seq, "at": address_mod.stamp(result.at or 0),
                "cls": result.cls, "status": result.status}
        try:
            address_mod.update(lambda old: {**view(old), "webhook_last": last},
                               name=self.identity, names=self.names, env=self.env)
        except OSError as exc:
            log.warning("the webhook ring's end for %s couldn't be written: %s",
                        self.identity, exc)

    def _text(self, the_plan: Plan, kept: list[str], picked, chat_redact) -> str:
        """The ring's text, the frames `kept` or else the notice for the counted, with
        the identity redacted. Runs in a thread: redaction is blocking work."""
        identity = ring_identity(self.identity, chat_redact)
        if kept:
            return framed_text(identity, [the_plan.frames[m] for m in kept],
                             len(the_plan.counted))
        by_id = {str(p["message_id"]): p for p in picked}
        return notice_text(identity, [by_id[m] for m in the_plan.counted], chat_redact)

    def look(self, now: float) -> dict:
        """This name's file, read, with an attempt open past its age closed first (one
        write)."""
        doc = address_mod.read(name=self.identity, names=self.names, env=self.env)
        if doc is not None and open_wait(view(doc), now) == 0.0:
            doc = address_mod.update(lambda old: aged_closed(old, now),
                                     name=self.identity, names=self.names, env=self.env)
        return view(doc)

    def _command_seen(self, now: float) -> None:
        """Keep in the address's state whether the claude command was found: a write only
        when that changes it."""
        found = not self.missing

        def change(old):
            doc = dict(old or {})
            changed = address_mod.command_seen(doc, self.identity, now, found=found)
            return doc if changed else None

        if change(address_mod.read(name=self.identity, names=self.names,
                                   env=self.env)) is not None:
            address_mod.update(change, name=self.identity, names=self.names,
                               env=self.env)

    def _settle(self, digest, cls: str, carried=()) -> None:
        """Settle the ring's digest by its class `cls`. An accepted ring writes a receipt
        for `carried`, the ids whose text it carried in frames (`chat_activity.received`),
        whether or not the daemon took the settle; the ids it only counted are in no
        digest and get none."""
        if digest is None:
            return
        try:
            self.link.settle(digest, handled=cls == ACCEPTED)
        except (DaemonError, DaemonOffline) as exc:
            log.warning("the ring's digest %s couldn't be settled (%s); its messages "
                        "wait again", digest, exc)
        if cls == ACCEPTED and carried:
            chat_activity.received(self.identity, digest, carried, by=chat_activity.BY_RING,
                                   env=self.env, clock=self.clock)

    def _record(self, result: Attempt, ids, picked, redact, session, below, more,
                claude, *, webhook: str | None = None) -> None:
        if webhook is None:
            result.reason = (shown_reason(result.reason, redact) if result.cls != ABORT
                             else result.reason)
        self.last = result
        if (webhook is None and result.cls == ABORT
                and "couldn't be started" in (result.reason or "")):
            self.held = (claude, self.clock() + RING_BACKOFF_S, result.reason)
        names = sorted({str((p.get("author") or {}).get("name") or "") for p in picked
                        if str(p["message_id"]) in ids})
        log_attempt(seq=result.seq, at=result.at, by=BY_LINK, session=session,
                    carried=below, counted=more,
                    senders=", ".join(names) if redact else f"{len(names)} senders",
                    cls=result.cls, reason=result.reason, webhook=webhook)

    # ---------------------------------------------------------------- status
    def status_rows(self) -> list[tuple[str, str, str]]:
        """The `ring` row for this name. The last attempt's seq, and the backoff, come
        from this name's address file, so they hold after a restart and count
        `ring_chat`'s attempts from any process. The file keeps no attempt's outcome:
        the row gives it, with its time and reason, only for an attempt this ringer
        made; for another it says so and gives the start of the last attempt that may
        have run `claude`. The first name's row is `ring`; every other name's row
        carries its name."""
        label = "ring" if self.identity == self.names[0] else f"ring: {self.identity}"
        route = wakes.route(self.identity, env=self.env)
        if route.kind == wakes.HELD:
            return [(label, "warn", route.why)]
        if route.kind == wakes.WEBHOOK:
            return self._webhook_rows(label, route)
        if self.missing:
            return [(label, "warn", "the claude command isn't on this machine's PATH; "
                     "set [connector] claude to its path, mail waits for check_messages")]
        if self.account_refused is not None:
            return [(label, "warn", f"{self.account_refused}; set [connector] account to "
                     "a listed Claude account's id, or empty for the default; mail waits "
                     "for check_messages")]
        if self.held is not None and self.clock() < self.held[1]:
            return [(label, "warn", self.held[2])]
        doc = view(address_mod.read(name=self.identity, names=self.names, env=self.env))
        seq = int(doc.get("seq") or 0)
        opened = doc.get("attempt")
        if opened:
            return [(label, "ok", f"attempt {opened.get('seq')} open since "
                     f"{opened.get('at')}")]
        if seq == 0:
            return [(label, "ok", "on; no ring yet")]
        last = self.last
        level = "ok"
        if last is not None and last.seq == seq and last.cls is not None:
            text = f"last attempt {seq} at {address_mod.stamp(last.at or 0)}: {last.cls}" + (
                f" ({last.reason})" if last.reason else "")
            level = "ok" if last.cls == ACCEPTED and not last.late else "warn"
        else:
            text = (f"last attempt {seq}, made before this connector started or by "
                    "ring_chat: its outcome isn't known here")
            if doc.get("last_at"):
                text += f"; the last that may have run claude started {doc['last_at']}"
        fails = int(doc.get("fails") or 0)
        if fails:
            level = "warn"
            text += (f"; {fails} refused in a row, the next ring waits until "
                     f"{doc.get('next_ring_at')}")
        return [(label, level, text)]

    def _webhook_rows(self, label: str, route: wakes.Route) -> list[tuple[str, str, str]]:
        """The `ring` row of a webhook name: why it can't ring, else its last attempt."""
        where = f"by webhook to {route.host}"
        if route.why is not None:
            return [(label, "warn", route.why)]
        last = self.route
        if last is not None and last.kind == wakes.WEBHOOK and last.why is not None:
            return [(label, "warn", last.why)]
        if not self._is_live():
            return [(label, "ok", f"{where}, only while a sign-in acts as "
                     f"{self.identity}; none does now, so nothing rings")]
        doc = view(address_mod.read(name=self.identity, names=self.names, env=self.env))
        seq, result = int(doc.get("seq") or 0), self.last
        if seq == 0 or result is None or result.seq != seq or result.cls is None:
            return [(label, "ok", f"{where}; no ring yet" if seq == 0
                     else f"{where}; last attempt {seq}, its outcome isn't known here")]
        from moxi import times

        from ..ring import parse_stamp

        text = (f"{where}; last attempt {seq} at {times.moment(result.at or 0)}: "
                f"{result.cls}" + (f" ({result.reason})" if result.reason else ""))
        level = "ok" if result.cls == ACCEPTED and not result.late else "warn"
        until = parse_stamp(doc.get("next_ring_at"))
        if int(doc.get("fails") or 0) and until is not None:
            level = "warn"
            text += (f"; {doc['fails']} refused in a row, the next ring waits until "
                     f"{times.moment(until)}")
        return [(label, level, text)]



__all__ = ["Ringer"]
