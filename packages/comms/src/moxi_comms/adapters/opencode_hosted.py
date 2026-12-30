"""The OpenCode adapter on turns' OpenCode host: the hosted body (`hosted.HostedAdapter`)
with OpenCode's session record, cache source and default agent's model.

What differs from Codex's adapter is data:

  * the session record is the roster's session file (`opencode_record`): the session id
    once the session is found, the launch that found it, the launch's model when the
    wrapper chose one, and the launch's notices as status lines;
  * the cache source and the default agent's model are turns' host's report: each
    `register` asks the turns session for its `session` answer again, and the report
    takes `cache_source` and `agent_model` from that answer. Before the session is
    found, or when the host read neither, the report carries neither, and the daemon
    reads what needed it as `unknown`;
  * the kind of store the session is kept in is the host's word too: once there is a
    session, the report carries `cache_store` as the `session` answer names it
    (`opencode-2` on OpenCode 2), and null when it names none, as OpenCode 1's host and a
    host older than the key do. The daemon replaces the store and the database together
    from it and compares the store with the stores cache can read;
  * on Windows the host is found under its console-script launcher (`by_launcher`).

A window's `/new` reaches the hosted body as turns' `Ready(clear)`, which adopts the
new session and writes its record. turns' OpenCode host offers no `steer`, so mail sent
to steer waits for the turn's end.
"""

from __future__ import annotations

import json
import logging
import time

from . import headless as headless_mod
from . import opencode_record
from .codex import LAUNCHER_DEPTH, layer_one_hash
from .hosted import FIND_STEP, WAIT_RETRY, HostedAdapter

log = logging.getLogger("comms.opencode.hosted")

ADAPTER_KIND = "opencode"
#: The harness name of the sessions an OpenCode adapter takes.
HARNESS = "opencode"


def by_launcher(sessions, launched: int, ancestry=None):
    """The OpenCode endpoint below a Windows console-script launcher, or None; every
    other session is closed."""
    if ancestry is None:
        from ..membership import DEFAULT_PROC

        def ancestry(pid):
            return [process for process, _ in DEFAULT_PROC.ancestry(pid)]
    found = None
    for session in sessions:
        pid = session.pid
        if (found is None and session.harness == HARNESS and isinstance(pid, int)
                and launched in ancestry(pid)[1:LAUNCHER_DEPTH + 1]):
            found = session
        else:
            session.close()
    return found


def config_env(env: dict, options: dict, instructions) -> dict:
    """`env` with `OPENCODE_CONFIG_CONTENT` as turns' OpenCode host sets it for the
    host line's `options` (`turns.opencode.launch_config`)."""
    import moxi_turns

    out = dict(env)
    out["OPENCODE_CONFIG_CONTENT"] = json.dumps(
        moxi_turns.opencode.launch_config(options, instructions))
    return out


class OpenCodeHostedAdapter(HostedAdapter):
    """A hosted adapter with OpenCode's session record, database and agent model."""

    KIND = ADAPTER_KIND
    HEADLESS_KIND = "opencode"
    HARNESS = HARNESS
    STATE_NOUN = "session file"
    log = log

    def __init__(self, agent, *, socket_path=None, find=None,
                 harness_pid: int | None = None, claim_socket=None, alive=None,
                 on_bound=None, autoreconnect: bool = True, backoff=None,
                 status_sink=None, clock=time.time, comms_path: str | None = None,
                 comms_path_class: str | None = None,
                 layer_one: bool = True, exit_hook=None, wait_retry: float = WAIT_RETRY,
                 find_step: float = FIND_STEP, wait_when_held: bool = True,
                 resume: str | None = None, brief: str | None = None,
                 exit_rule: headless_mod.ExitRule | None = None,
                 watch_clock=time.monotonic, headless_tick_s: float = headless_mod.TICK_S,
                 launched=None, sessions=None, options=None, instructions=None,
                 model: str | None = None, notices=()):
        self._sessions = sessions
        #: The host line's options (`turns.opencode.launch_args`) and the instructions
        #: file the host is given, kept as the wrapper handed them in.
        self.options = dict(options or {})
        self.instructions = instructions
        #: The model the wrapper chose for a roster launch, and the launch's notices.
        self.model = model
        self.notices = list(notices)
        super().__init__(
            agent, socket_path=socket_path, find=find, harness_pid=harness_pid,
            claim_socket=claim_socket, alive=alive, on_bound=on_bound,
            autoreconnect=autoreconnect, backoff=backoff, status_sink=status_sink,
            clock=clock, comms_path=comms_path, comms_path_class=comms_path_class,
            layer_one=layer_one, exit_hook=exit_hook, wait_retry=wait_retry,
            find_step=find_step, wait_when_held=wait_when_held, resume=resume,
            brief=brief, exit_rule=exit_rule, watch_clock=watch_clock,
            headless_tick_s=headless_tick_s, launched=launched,
            find_launched=self._find_host_pid)

    def _find_host_pid(self, launched: int) -> int | None:
        """Find and close the turns endpoint under a Windows launcher."""
        if self._sessions is None:
            import moxi_turns as turns

            self._sessions = turns.sessions
        found = by_launcher(self._sessions(), launched)
        if found is None:
            return None
        found.close()
        return found.pid

    # ------------------------------------------------------------------ the host's report
    def _host_report(self, *, refresh: bool) -> tuple:
        """`(cache_source, agent_model, cache_store)` from the turns session's `session`
        answer.

        With `refresh` the session is asked for that answer again, so a register
        never carries a read an older server start made. No session yet, a session
        that offers no fresh answer, or a host that read none of the facts gives
        `(None, None, None)`."""
        session = self.session
        if session is None:
            return None, None, None
        if refresh:
            ask = getattr(session, "refresh", None)
            if callable(ask):
                try:
                    ask()
                except Exception as exc:  # noqa: BLE001 -- the last answer stands
                    self.log.warning("the session answer could not be read again "
                                     "for %s: %s", self.agent.qualified, exc)
        source = getattr(session, "cache_source", None)
        model = getattr(session, "agent_model", None)
        info = getattr(session, "info", None)
        store = info.get("cache_store") if isinstance(info, dict) else None
        return (source if isinstance(source, str) and source else None,
                dict(model) if isinstance(model, dict) else None,
                store if isinstance(store, str) and store else None)

    def cache_source(self) -> str | None:
        """OpenCode's database, as turns' host last reported it."""
        return self._host_report(refresh=False)[0]

    def session_report(self, *, register: bool) -> dict:
        """The hosted body's report, with the host's cache source and agent model, and,
        once there is a session, the store it named (null for none), so the daemon
        replaces the store and the database together from one answer. Each `register`
        asks the turns session for its answer again, so a reconnect never carries an
        older read; where that call fails, the session's last answer stands."""
        if register:
            self._host_report(refresh=True)
        report = super().session_report(register=register)
        _, model, store = self._host_report(refresh=False)
        report["agent_model"] = model
        if self.session is not None:
            report["cache_store"] = store
        return report

    # ------------------------------------------------------------------ the record
    def start_port(self) -> None:
        """Write the launch's model and notices to the session file, then the hosted
        body's start. Until the session is found the file names no session, so it never
        pairs this launch's model with an earlier launch's session."""
        path = self.agent.session_file
        try:
            opencode_record.update_record(path, default_model=self.model, session_id=None,
                                          launch=None)
            for text in self.notices:
                opencode_record.add_status(path, f"{self.agent.qualified}: {text}")
        except OSError as exc:
            self.log.warning("could not write the session file %s: %s", path, exc)
        super().start_port()

    def _born_with_record(self) -> dict:
        if not self.layer_one:
            return {}
        return {"layer_one": layer_one_hash(
            self.comms_path, directors=self._directors(), form=self.layer_form,
            path_class=self.comms_path_class)}

    def _record_write(self, session_id: str, born_with: dict) -> None:
        # The file outlives a launch, so an earlier launch's hash goes when this one gave
        # its session no layer one.
        gone = () if "layer_one" in born_with else ("layer_one",)
        opencode_record.update_record(self.agent.session_file, remove=gone,
                                      session_id=session_id,
                                      identity=self.agent.qualified,
                                      cwd=str(self.agent.cwd), launch=self.launch,
                                      **born_with)


def main(argv=None) -> int:
    """Run the OpenCode wrapper."""
    from .opencode_wrapper import main as wrapper_main

    return wrapper_main(argv)


__all__ = [
    "ADAPTER_KIND",
    "HARNESS",
    "OpenCodeHostedAdapter",
    "by_launcher",
    "config_env",
    "main",
]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
