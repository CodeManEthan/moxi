"""Codex-specific data and lookup for the adapter shared by hosted sessions."""

from __future__ import annotations

import logging
import time

from moxi import harnesses as harness_table

from .. import codex_threads
from ..client import DaemonClient
from ..context import BARE_COMMS, MOXI_COMMS_PATH_LINE, layer_one_form  # noqa: F401
from . import codex_roster
from . import headless as headless_mod
from .hosted import (ANSWER, FIND_STEP, FLUSH_RETRY, MCP_TOKEN_CAPABILITY, RELOAD_JOIN,
                     RELOAD_WAIT, SOURCE_CLEAR, STEER_FALLBACK, WAIT_RETRY, Hand,
                     HandInFailed, HostGone, HostedAdapter, _hand_args, _turns_find,
                     _Unsent)

log = logging.getLogger("comms.codex")

ADAPTER_KIND = "codex"
#: The harness name of the sessions a Codex adapter takes.
HARNESS = "codex"


def layer_one_text(roster_info, comms: str = BARE_COMMS, *, self_q: str | None = None,
                   directors=(), form: str | None = None, path_class: str | None = None) -> str:
    """Render Codex layer one from the context, comms command and roster snapshot."""
    from ..context import layer_one
    from .shim_roster import OFFLINE, roster_text, usable

    roster = roster_text(roster_info, self_q=self_q) if usable(roster_info) else OFFLINE
    return layer_one(roster, directors=directors, comms=comms, form=form,
                     path_class=path_class)


def wrapper_layer_one(roster_info, comms: str | None, *, self_q: str, directors=(),
                      policy_directors=(), form: str | None = None,
                      path_class: str | None = None) -> str:
    """Layer one as the Codex, OpenCode, ACP and terminal wrappers write it into a
    session's instructions: `layer_one_text` with `comms` (the bare `moxi comms` for
    none), the director sentence keyed on the launch's own directors (`directors` less
    those only `policy_directors` gave, `directors.launch_declared`), and `form`."""
    from .. import directors as directors_mod

    declared = directors_mod.launch_declared(directors, policy_directors)
    return layer_one_text(roster_info, comms or BARE_COMMS, self_q=self_q, directors=declared,
                          form=form, path_class=path_class)


def layer_one_hash(comms: str = BARE_COMMS, *, directors=(), form: str | None = None,
                   path_class: str | None = None) -> str:
    """Return the hash stored for the fixed part of a Codex thread's layer one."""
    import hashlib

    from ..context import layer_one_fixed

    text = layer_one_fixed(directors=directors, comms=comms, form=form,
                           path_class=path_class)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def fetch_roster(socket_path=None, timeout: float = 2.0):
    """Read the daemon's roster for layer one, or None when it does not answer."""
    try:
        client = DaemonClient(socket_path, timeout=timeout).connect()
        try:
            return client.call("agents")
        finally:
            client.close()
    except Exception as exc:                                  # noqa: BLE001
        log.warning("roster for layer one unavailable: %s", exc)
        return None


LAUNCHER_DEPTH = 2


def by_launcher(sessions, launched: int, ancestry=None):
    """Find the Codex endpoint below a Windows console-script launcher."""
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


class CodexAdapter(HostedAdapter):
    """A hosted adapter with Codex's thread record, cache and launcher lookup."""

    KIND = ADAPTER_KIND
    HEADLESS_KIND = "codex"
    HARNESS = HARNESS
    STATE_NOUN = "thread-id file"
    log = log

    def __init__(self, agent: codex_roster.CodexAgent, *, socket_path=None, find=None,
                 harness_pid: int | None = None, claim_socket=None, alive=None,
                 on_bound=None, autoreconnect: bool = True, backoff=None,
                 status_sink=None, clock=time.time, comms_path: str | None = None,
                 comms_path_class: str | None = None,
                 layer_one: bool = True, exit_hook=None, wait_retry: float = WAIT_RETRY,
                 find_step: float = FIND_STEP, wait_when_held: bool = True,
                 resume: str | None = None, brief: str | None = None,
                 exit_rule: headless_mod.ExitRule | None = None,
                 watch_clock=time.monotonic, headless_tick_s: float = headless_mod.TICK_S,
                 launched=None, sessions=None):
        self._sessions = sessions
        super().__init__(
            agent, socket_path=socket_path, find=find, harness_pid=harness_pid,
            claim_socket=claim_socket, alive=alive, on_bound=on_bound,
            autoreconnect=autoreconnect, backoff=backoff, status_sink=status_sink,
            clock=clock, comms_path=comms_path or BARE_COMMS,
            comms_path_class=comms_path_class, layer_one=layer_one, exit_hook=exit_hook,
            wait_retry=wait_retry, find_step=find_step, wait_when_held=wait_when_held,
            resume=resume, brief=brief, exit_rule=exit_rule, watch_clock=watch_clock,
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

    def cache_source(self) -> str:
        """Return Codex's rollout directory in the environment the session gets."""
        home = harness_table.own_dir("codex", self.agent.env())
        assert home is not None
        return str(home / "sessions")

    def _born_with_record(self) -> dict:
        if not self.layer_one:
            return {}
        return {"layer_one": layer_one_hash(
            self.comms_path, directors=self._directors(), form=self.layer_form,
            path_class=self.comms_path_class)}

    def _record_write(self, session_id: str, born_with: dict) -> None:
        codex_threads.write(self.agent.qualified, session_id,
                            identity=self.agent.qualified, cwd=str(self.agent.cwd),
                            launch=self.launch, **born_with)


def main(argv=None) -> int:
    """Run the Codex wrapper."""
    from .codex_wrapper import main as wrapper_main

    return wrapper_main(argv)


__all__ = ["ADAPTER_KIND", "CodexAdapter", "FIND_STEP", "HostGone", "LAUNCHER_DEPTH",
           "MCP_TOKEN_CAPABILITY", "RELOAD_WAIT", "by_launcher", "layer_one_hash",
           "layer_one_text", "main", "wrapper_layer_one"]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
