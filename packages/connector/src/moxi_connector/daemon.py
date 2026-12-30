"""`moxi-connector-server`: the connector's daemon, the public MCP door.

The core writes it as a unit behind the `enabled` switch, with a socket unit that holds
`127.0.0.1:<port>` while the process restarts. Started by hand with the switch off, it
refuses and exits 3. It reads its config through one live reader
(`moxi_connector.settings.reader`): a file that doesn't read at the start refuses the start,
and the facilitate reminder's words are read through it at each reply, the last good ones
kept while the file is in error.

What one run does, in order:

1. takes its listening socket (`listen.take`): the socket unit's, else its own bound on
   `port`. A port it can't have stops it, with a doctor record naming why. Deletes the
   call log's files past 30 days;
2. serves its control socket (`control.Control`), so `status` answers from here on, and
   `mint_code` mints a sign-in code behind the providers' mint gates (`codes`);
3. loads every provider of `moxi.connector.providers` and runs each start (`Registry`),
   serving none of the tools `tools.withheld` lists, and brings a facilitate file that
   keeps no labels over (`facilitate.Facilitate.bring_over`);
4. reads the origin and builds the app from it (`origin.read`, `app.build_app`), then
   serves it (`server.Endpoint`);
5. every `origin.POLL` seconds reads the origin again and swaps the app when the swap
   rule says so (`origin.Watch`; a new app that fails to start leaves the serving one
   and its sign-in as they were, and the next read tries again), and flushes the call log (which also deletes old files
   at the first flush of a UTC day);
6. at SIGTERM, SIGINT or SIGHUP: stops listening, closes the control socket, stops the apps, reads the switch again
   and tells the sign-in (`SignIn.stopping(switch_on)`), stops the providers, closes the
   call log. Only a switch read as off is told as off: a config file that can't be read
   at the stop is told as on, so it revokes nothing, and the log says why in one line.

`Daemon` is that run without the process around it: tests drive it on their own loop.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import signal
import sys
from collections.abc import Callable, Mapping
from importlib import metadata

from moxi import aio, doctor
from moxi import exit as codes

from . import calllog, checks, facilitate, grants, instructions, listen
from .callbacks import Callbacks
from .codes import mint_key_method, mint_method
from .control import Control, Method
from . import origin as origins
from . import settings as connector_settings
from .app import Front, Host, build_app
from .providers import Registry
from .oauth import OAuth
from .server import Endpoint

log = logging.getLogger("moxi.connector")

MODULE = "connector"
#: The doctor record a run leaves when it can't listen.
LISTEN_RECORD = "listen"
_APPLY_PORT = ("run moxi install connector to apply the new port to the server. "
               "If you use tunnel, run moxi tunnel repair to forward connector/mcp to "
               "the new port")
#: A free port is the person's to choose, so the port change goes in the words alone.
_SET_PORT = ("set the connector's port to a free one with moxi config set connector port "
             f"PORT, putting the free port in place of PORT. Then {_APPLY_PORT}")
#: The record's words for each reason `listen.take` gives (`Taken.why`), as `(problem,
#: words, command)`.
LISTEN_FAULTS = {
    "port-taken": ("Another program holds the door's port, so the connector could not listen "
                   "for chat apps",
                   "Stop the program that holds the port, or " + _SET_PORT, None),
    "bind-failed": ("The door could not listen on its port, so chat apps cannot reach the "
                    "connector",
                    "If the detail names a listener that is not the connector's own server, "
                    + _SET_PORT, None),
    "supervised": ("The door was started by hand while its server holds the port, so this "
                   "start did not listen",
                   "Leave the door to its server, which holds the port. If you changed the "
                   f"connector's port, {_APPLY_PORT}", None),
    "failed": ("The door could not use the socket its server handed it, so the connector "
               "could not listen",
               "Check the server log and its socket configuration. Once the socket is fixed, "
               + checks.START_WORDS, None),
}
#: Seconds calls in flight get to finish before the stop cuts them.
DRAIN_S = 5.0
#: Seconds a cut tool gets to end before its restart answer goes out anyway.
CUT_WAIT_S = 5.0


class Daemon:
    """The door on one listening socket, run on the caller's loop.

    `read_origin()` gives O now (blocking: it reads the config file and tunnel's record);
    `switch()` the daemon switch now. `methods` are control-socket methods beyond the
    door's own (`control.Control`); `control_address` serves the control socket somewhere
    other than its usual address (tests)."""

    def __init__(self, sock, host: Host, *,
                 read_origin: Callable[[], origins.Origin | None],
                 switch: Callable[[], bool], poll: float = origins.POLL,
                 env: dict[str, str] | None = None,
                 methods: Mapping[str, Method] | None = None,
                 control_address: str | None = None):
        self.sock = sock
        self.host = host
        self.read_origin = read_origin
        self.switch = switch
        self.poll = poll
        self.env = dict(os.environ if env is None else env)
        self.front: Front | None = None
        self.endpoint: Endpoint | None = None
        self.watch: origins.Watch | None = None
        self._poller: asyncio.Task | None = None
        self.control = Control(self, methods, address=control_address)

    async def start(self) -> None:
        await self.control.start()
        await self.host.registry.start(self.env)
        # Before anything is served, so a sign-in that was on keeps its label's switch.
        await _blocking(self.host.registry.facilitate.bring_over)
        signin = self.host.signin
        if hasattr(signin, "identities"):
            loop = asyncio.get_running_loop()
            # The grants file is read off the loop: a change hands the read to a thread.
            signin.on_change = lambda: loop.run_in_executor(None, self.push_identities)
        await _blocking(self.push_identities)
        found = await _blocking(self.read_origin)
        self.watch = origins.Watch(found)
        app = build_app(found, self.host)
        await app.start()
        self.front = Front(app, self.host)
        self.endpoint = Endpoint(self.sock, self.front)
        await self.endpoint.start()
        log.info("the connector listens on 127.0.0.1:%d, origin %s", self.endpoint.port,
                 found.url if found else "none")
        self._poller = asyncio.get_running_loop().create_task(self._poll(),
                                                              name="connector-origin")

    async def _poll(self) -> None:
        while True:
            await asyncio.sleep(self.poll)
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 - one bad read never stops the door
                log.exception("the origin couldn't be read")

    def push_identities(self) -> None:
        """Hand the identity of every live grant to the caller providers. Never raises."""
        identities = getattr(self.host.signin, "identities", None)
        if identities is None:
            return
        try:
            ids = identities()
        except Exception:  # noqa: BLE001 - a grants file that can't be read waits a poll
            log.exception("the grants' identities couldn't be read")
            return
        self.host.registry.push_identities(ids)

    async def tick(self) -> None:
        """One read of the origin, and the swap it calls for; then the identities handed
        to the caller providers, and the call log's flush."""
        assert self.watch is not None and self.front is not None
        found = await _blocking(self.read_origin)
        verdict = self.watch.see(found)
        if verdict is not None:
            new = None if verdict == origins.Watch.NONE else verdict
            old = self.front.origin
            try:
                await self.front.swap(build_app(new, self.host))
            except Exception:  # noqa: BLE001 - the serving app keeps serving
                log.exception("the app for origin %s couldn't start; the app for %s "
                              "keeps serving, and the next read tries again",
                              new.url if new else "none", old.url if old else "none")
            else:
                self.watch.took(new)
                log.info("the connector's origin is now %s", new.url if new else "none")
                await _blocking(calllog.event, self.host.calllog, "origin-changed",
                                old=old.url if old else None, new=new.url if new else None)
        await _blocking(self.push_identities)
        await _blocking(self.host.calllog.flush)

    async def stop(self) -> None:
        if self._poller is not None:
            self._poller.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._poller
        if self.front is not None:
            await self.front.drain(DRAIN_S, CUT_WAIT_S)
        if self.endpoint is not None:
            await self.endpoint.stop()
        if self.front is not None:
            await self.front.close()
        try:
            switch_on = bool(await _blocking(self.switch))
        except Exception as exc:  # noqa: BLE001 - only a switch read as off revokes
            log.warning("the switch couldn't be read at the stop, so every sign-in is kept: "
                        "%s", " ".join(str(exc).split()) or type(exc).__name__)
            switch_on = True
        try:
            await self.host.signin.stopping(switch_on=switch_on)
        except Exception:  # noqa: BLE001
            log.exception("the sign-in failed at the stop")
        await self.host.registry.stop()
        with contextlib.suppress(Exception):
            await _blocking(self.host.calllog.close)
        with contextlib.suppress(Exception):
            await self.control.stop()


async def _blocking(fn, *args, **kwargs):
    return await asyncio.get_running_loop().run_in_executor(None, lambda: fn(*args, **kwargs))


def _version() -> str:
    try:
        return metadata.version("moxi-connector")
    except metadata.PackageNotFoundError:
        return ""


def _read_origin() -> origins.Origin | None:
    return origins.read(connector_settings.load()["public_url"])


def _read_resource() -> str | None:
    found = _read_origin()
    return found.resource if found is not None else None


async def _serve(daemon: Daemon) -> int:
    stopping = asyncio.Event()
    daemon.control.register("stop", _stop_method(stopping))
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT, getattr(signal, "SIGHUP", None)):
        if sig is None:
            continue
        try:
            loop.add_signal_handler(sig, stopping.set)
        except (NotImplementedError, RuntimeError):  # pragma: no cover - Windows
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stopping.set))
    try:
        await daemon.start()
    except Exception as exc:
        log.error("the connector couldn't start: %s", exc)
        await daemon.stop()
        return codes.ERROR
    await stopping.wait()
    await daemon.stop()
    return codes.OK


def _stop_method(stopping: asyncio.Event) -> Method:
    """The control method that sends this run through its normal stop path."""
    async def request(peer, params: object) -> dict[str, bool]:
        from moxi import ipc

        if params not in (None, {}):
            raise ipc.RpcError(-32602, "stop takes no parameters")
        stopping.set()
        return {"stopping": True}

    return request


def _report_config(exc: Exception) -> None:
    log.error("the config file doesn't read, so the last good settings stay: %s", exc)


def main(argv: list[str] | None = None) -> int:
    """The daemon's entry point."""
    import moxi.log

    moxi.log.setup(MODULE, "info")
    # The one live reader of the config: the start's load, then the facilitate reminder's
    # words at each reply, the last good ones kept while the file is in error.
    settings_reader = connector_settings.reader(report=_report_config)
    try:
        values = settings_reader.start()
    except Exception as exc:  # noqa: BLE001 - a config the door can't read stops it
        print(f"moxi-connector-server: {exc}", file=sys.stderr)
        return codes.ERROR
    if not values["enabled"]:
        print("moxi-connector-server: the connector is off; moxi connector enable turns it on",
              file=sys.stderr)
        return codes.REFUSED
    taken = listen.take(values["port"])
    if taken.sock is None:
        log.error("the connector can't listen (%s): %s", taken.why, taken.detail)
        problem, words, command = LISTEN_FAULTS.get(taken.why, LISTEN_FAULTS["failed"])
        with contextlib.suppress(Exception):
            doctor.record(MODULE, f"the door couldn't listen ({taken.why}): {taken.detail}",
                          key=LISTEN_RECORD, problem=problem, fix_words=words,
                          fix_command=list(command) if command else None)
        return codes.ERROR
    with contextlib.suppress(Exception):
        doctor.clear(MODULE, LISTEN_RECORD)
    calls = calllog.CallLog()
    with contextlib.suppress(Exception):
        calls.prune()
    callbacks = Callbacks.from_settings(values)
    signin = OAuth(grants.Store(days=int(values["refresh_days"])), calls,
                   callbacks=callbacks)
    host = Host(Registry.from_group(withheld=values["tools.withheld"]), signin=signin,
                calllog=calls, redirect_uris=callbacks.entries, version=_version(),
                reminder=facilitate.Reminder(
                    lambda: settings_reader.use(facilitate.REMINDER_KEY)))
    daemon = Daemon(taken.sock, host, read_origin=_read_origin,
                    switch=connector_settings.enabled,
                    methods={"mint_code": mint_method(signin, host.registry),
                             "mint_key": mint_key_method(signin, host.registry,
                                                         _read_resource),
                             "instructions_accept": instructions.accept_method(
                                 host.registry, calls)})
    return aio.run(lambda: _serve(daemon))


__all__ = ["CUT_WAIT_S", "DRAIN_S", "Daemon", "LISTEN_FAULTS", "LISTEN_RECORD", "main"]
