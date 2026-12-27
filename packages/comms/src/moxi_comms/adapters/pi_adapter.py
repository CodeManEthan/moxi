"""comms' Pi adapter: the process that holds one launched Pi session's comms.

`moxi comms pi` forks it before it execs `pi` (`pi_wrapper`), one per session it
launches, and it lives as long as the session's `pi` process. It is a turns caller
on the shared hosted skeleton (`HostedAdapter`): it finds the session's Pi endpoint
through turns, becomes its stop handler, watches its turn events and hands each
digest to it, named by the digest's id as its `ref`, as a `deliver`, or a `steer`
for mail sent to steer into a running turn, and settles it from the turn's outcome.
turns is the only thing that touches Pi.

Its evidence for comms' cache clock is the Pi session id its wrapper minted, the
Pi sessions root, and whether a turn of it has ended (`session_report`).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field

from moxi import exit as moxi_exit

from .hosted import HostedAdapter

log = logging.getLogger("comms.pi.adapter")

#: The adapter kind this adapter registers as, and the harness it takes.
KIND = "pi"
HARNESS = "pi"


@dataclass
class PiAgent:
    """One Pi launch's identity, as its adapter reads it."""

    qualified: str
    name: str
    scope: str
    cwd: str
    directors: list = field(default_factory=list)
    policy_directors: list = field(default_factory=list)
    #: Who may steer this agent (`directors.STEERED_BY`), None for a launch with no
    #: setting, and the launch's lead, qualified.
    steered_by: str | None = None
    lead: str | None = None
    #: Whether the session never got comms' start text (`context.gets_start_text`): its
    #: delivered mail then says which messages are information (`delivered.INFO_LINE`).
    without_start_text: bool = False
    #: The session id the launch names to Pi, or None until turns names one.
    session_id: str | None = None
    #: The session this launch resumes, or None for a fresh session.
    resume: str | None = None
    #: The launch's environment, for Pi's sessions root.
    env: dict = field(default_factory=dict)

    def env_map(self) -> dict:
        return dict(self.env or os.environ)


class PiAdapter(HostedAdapter):
    """One Pi session's comms: the hosted binding, queue and ledger, delivered
    through turns' Pi endpoint."""

    KIND = KIND
    HEADLESS_KIND = KIND
    HARNESS = HARNESS
    log = log

    def cache_source(self) -> str | None:
        """Pi's sessions root in the launch's environment: the session-dir variable
        when it is set, else the agent folder's `sessions` folder."""
        env = self.agent.env_map()
        named = env.get("PI_CODING_AGENT_SESSION_DIR")
        if named:
            return named
        from moxi.paths import pi_agent_dir

        return str(pi_agent_dir(env) / "sessions")

    def _record_write(self, session_id: str, born_with: dict) -> None:
        """Pi keeps its own session file; comms writes no record of its own."""
        self.agent.session_id = session_id


def serve(adapter: PiAdapter, handle, *, say=None) -> int:
    """The adapter process's life: bind, say so, find the Pi session and deliver
    until the session or `pi` ends. `say(code, reason)` gives the wrapper its
    word (`word.BOUND` once the bind has been answered)."""
    from ..context import layer_one_form
    from .binding import ToolToken
    from .claude_adapter import ended, wait_for_exit
    from .codex_wrapper import NobodyWaits, _startup_failure
    from .word import BOUND

    say = say or (lambda code, reason="": None)
    if ended(handle):
        log.info("the wrapper of %s ended before the bind; nothing to serve",
                 adapter.agent.qualified)
        return moxi_exit.TEMPFAIL

    def bound():
        if say(BOUND) is False:
            raise NobodyWaits(f"the wrapper of {adapter.agent.qualified} stopped "
                              "waiting before the bind was answered; letting the "
                              "name go")

    if adapter.tool_token is None:
        adapter.layer_form = layer_one_form(os.environ)
        adapter.tool_token = ToolToken.from_env()
    stopping = adapter.exit_requested
    adapter.exit_hook = stopping.set
    adapter._on_bound = bound
    adapter._alive = lambda: not ended(handle)
    from . import headless as headless_mod

    adapter.on_headless_end = lambda cause, waiting, why: headless_mod.end(
        handle, cause, waiting=waiting, why=why, say=log.info)
    try:
        try:
            adapter.start()
        except NobodyWaits as exc:
            log.warning("%s", exc)
            return moxi_exit.TEMPFAIL
        except Exception as exc:  # noqa: BLE001
            return _startup_failure(adapter, exc, say, harness="Pi")
        log.info("adapter for pi pid %s is up (pid %d)", adapter.harness_pid,
                 os.getpid())
        wait_for_exit(handle, stopping)
        log.info("the pi session of %s has ended: %s", adapter.agent.qualified,
                 adapter.gone_reason or "its process exited")
        return 0
    finally:
        adapter.stop()


__all__ = ["HARNESS", "KIND", "PiAdapter", "PiAgent", "serve"]
