"""comms' ACP adapter: the process that holds one ACP session's comms identity.

`moxi comms acp` (and `moxi-comms-acp`) forks this adapter before it execs
`moxi-turns-acp-host`, one per launched session, and it lives as long as the host
process. It runs on the shared hosted body (`HostedAdapter`): it binds the comms name
with the daemon, listens on the session's claim socket, finds the session's turns
endpoint, becomes its stop handler where offered, watches its turn events, delivers mail
through turns (`deliver`, and `steer` for mail sent to steer where offered), and settles
each digest from the turn's outcome. Where the launch says who may steer the agent
(`AcpAgent.steered_by`, `lead`), the hosted body asks the rule before a steer; turns' ACP
host offers `steer` where the harness's profile takes one.

Interactions (permission prompts and questions) are never answered through comms: answers
belong to the Sessions page and turns' own policy. When an interaction opens, comms'
turns listener (`moxi_comms.listener:on_interaction`) sends the session's directors one
notice naming the page address.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass, field

from moxi import exit as moxi_exit
from moxi import harnesses as harness_table

from .. import cache
from ..scoping import GLOBAL
from .codex import LAUNCHER_DEPTH
from .hosted import FIND_STEP, WAIT_RETRY, HostedAdapter

log = logging.getLogger("comms.acp.adapter")

#: How long each read of OpenCode's cache evidence may take, in seconds.
OPENCODE_READ_S = 10.0

#: Each ACP harness's comms adapter kind.
HARNESS_KINDS = {
    "antigravity": "antigravity",
    "claude": "claude-shim",
    "codex": "codex",
    "copilot": "copilot",
    "grok": "grok",
    "muse": "muse",
    "opencode": "opencode",
}


def kind_for(harness: str) -> str:
    """The comms adapter kind for an ACP harness name."""
    return HARNESS_KINDS.get(harness, harness)


def by_launcher(sessions, launched: int, *, harness: str, ancestry=None):
    """Find the turns endpoint of `harness` below a Windows console-script launcher;
    every other session is closed."""
    if ancestry is None:
        from ..membership import DEFAULT_PROC

        def ancestry(pid):
            return [process for process, _ in DEFAULT_PROC.ancestry(pid)]
    found = None
    for session in sessions:
        pid = session.pid
        if (found is None and session.harness == harness and isinstance(pid, int)
                and launched in ancestry(pid)[1:LAUNCHER_DEPTH + 1]):
            found = session
        else:
            session.close()
    return found


#: The kind of store an OpenCode 2 session is kept in, as turns' OpenCode host names it.
OPENCODE_2_STORE = "opencode-2"

#: A version and nothing else, as OpenCode prints and reports it: `1.19.6`, `v2.7.0`,
#: `opencode 2.7.0`, a pre-release or build after it.
_VERSION = re.compile(r"(?:opencode\s+)?v?(\d+)(?:\.\d+)+(?:-[0-9A-Za-z.-]+)?"
                      r"(?:\+[0-9A-Za-z.-]+)?", re.IGNORECASE)
#: The endings a command's file name may have on Windows.
_LAUNCHER_ENDINGS = (".exe", ".cmd", ".bat", ".ps1")


def _version_major(text) -> int | None:
    """The major version of `text` when it is a version and nothing else, else None."""
    found = _VERSION.fullmatch(text.strip()) if isinstance(text, str) else None
    return int(found.group(1)) if found else None


def _printed_major(out: str) -> int | None:
    """The major version in what `opencode --version` printed: of the lines that are a
    version and nothing else, on whichever line they stand, the one major they agree on.
    A notice line (`update 2.8.1 available`) doesn't count; no such line, or two with
    different majors, is None."""
    majors = {major for line in out.splitlines()
              if (major := _version_major(line)) is not None}
    return majors.pop() if len(majors) == 1 else None


def _is_opencode(command: str) -> bool:
    """Whether a command's first word is OpenCode itself (`opencode`, a path to it, or
    its Windows launcher), not another program that starts it."""
    name = re.split(r"[\\/]", command)[-1].lower()
    for ending in _LAUNCHER_ENDINGS:
        if name.endswith(ending):
            name = name[:-len(ending)]
            break
    return name == "opencode"


def _opencode_major(binary: str, agent_version, *, run, env, cwd) -> int | None:
    """The major version of the OpenCode the ACP host runs: the version the agent itself
    reported (`agent_version`, from its `initialize` answer), or, when it reported none
    and the configured command is OpenCode itself, what `opencode --version` prints.
    None when neither tells."""
    if isinstance(agent_version, str) and agent_version:
        return _version_major(agent_version)
    if not _is_opencode(binary):
        log.info("OpenCode is started through %s and reported no version of its own: "
                 "its version is not asked", binary)
        return None
    code, out = run(binary, ["--version"], env=env, cwd=cwd, timeout_s=OPENCODE_READ_S)
    return _printed_major(out) if code == 0 else None


def opencode_evidence(env, cwd: str, *, run=None, agent_version=None,
                      ) -> tuple[str | None, dict | None, str | None]:
    """`(database path, default agent's model, store)`, the evidence cache reads an
    OpenCode session by, asked of the OpenCode command turns' ACP host starts; None for
    each that could not be read or was not asked. turns' ACP host reports none of them.

    The version comes first, from the agent itself (`agent_version`, what its `initialize`
    answer reported) or, only where it reported none, from `opencode --version`
    (`_opencode_major`), since on OpenCode 2 `debug config` starts a background service
    that outlives it. OpenCode 1 is asked `db path` and `debug config`, as before; without
    both the session's cache reads `unknown`, which refuses every send to it. OpenCode 2
    names its store (`OPENCODE_2_STORE`) and is asked only what starts no background
    service (`_opencode_2_evidence`): the database from `debug paths`, the default agent's
    model from `--standalone debug agents` and `--standalone debug config`. The daemon
    reads it `no-cache` unless cache lists the store and the database was read. A version that
    can't be told, or another major, is asked nothing more and names
    `cache.UNKNOWN_OPENCODE`: its cache reads `unknown`, and a send to it is refused in
    words that say comms couldn't tell which OpenCode it is."""
    import moxi_turns

    opencode = moxi_turns.opencode
    run = run or opencode.run_opencode
    try:
        binary = moxi_turns.acp_command(moxi_turns.acp_profile("opencode"), env)[0]
        major = _opencode_major(binary, agent_version, run=run, env=env, cwd=cwd)
        if major == 2:
            return (*_opencode_2_evidence(opencode, binary, run=run, env=env, cwd=cwd),
                    OPENCODE_2_STORE)
        if major != 1:
            log.warning("OpenCode's version could not be told as 1.x or 2.x (it reported "
                        "%s): nothing more is asked of it, and its cache reads unknown",
                        agent_version or "none")
            return None, None, cache.UNKNOWN_OPENCODE
        code, out = run(binary, ["db", "path"], env=env, cwd=cwd,
                        timeout_s=OPENCODE_READ_S)
        lines = out.strip().splitlines() if code == 0 else []
        source = lines[-1].strip() or None if lines else None
        code, out = run(binary, ["debug", "config"], env=env, cwd=cwd,
                        timeout_s=OPENCODE_READ_S)
        model = opencode.default_agent_model(json.loads(out)) if code == 0 else None
    except (OSError, ValueError) as exc:
        log.warning("OpenCode's cache evidence could not be read: %s", exc)
        return None, None, None
    if source is None or model is None:
        log.warning("OpenCode's cache evidence is incomplete (database %s, default agent "
                    "%s): its cache reads unknown", "read" if source else "unread",
                    "read" if model else "unread")
    return source, model, None


def _opencode_2_evidence(opencode, binary: str, *, run, env, cwd
                         ) -> tuple[str | None, dict | None]:
    """`(database path, default agent's model)` of an OpenCode 2, each None when it can't
    be read: the `db` line of `opencode debug paths`, and the default agent of
    `opencode --standalone debug agents` and `--standalone debug config`
    (`moxi_turns.opencode.agent_model_2`). None of them starts OpenCode's background
    service. A read that fails is said in one log line and stops nothing."""
    database_of = getattr(opencode, "database_of", None)
    agent_model_2 = getattr(opencode, "agent_model_2", None)
    if database_of is None or agent_model_2 is None:
        log.info("this turns can't read OpenCode 2's database or agents: neither is "
                 "asked")
        return None, None
    code, out = run(binary, ["debug", "paths"], env=env, cwd=cwd,
                    timeout_s=OPENCODE_READ_S)
    source = database_of(out) if code == 0 else None
    model = None
    code, agents = run(binary, ["--standalone", "debug", "agents"], env=env, cwd=cwd,
                       timeout_s=OPENCODE_READ_S)
    if code == 0:
        code, documents = run(binary, ["--standalone", "debug", "config"], env=env,
                              cwd=cwd, timeout_s=OPENCODE_READ_S)
        if code == 0:
            try:
                model = agent_model_2(json.loads(agents), json.loads(documents))
            except ValueError:
                model = None
    if source is None or model is None:
        log.info("OpenCode 2's cache evidence is incomplete (database %s, default agent "
                 "%s)", "read" if source else "unread", "read" if model else "unread")
    return source, model


@dataclass
class AcpAgent:
    """One ACP launch's comms identity, as its adapter and wrapper read it."""

    qualified: str
    name: str
    scope: str
    cwd: str
    harness: str
    directors: list = field(default_factory=list)
    policy_directors: list = field(default_factory=list)
    project: str | None = None
    #: The session id turns' ACP host opened, once known.
    session_id: str | None = None
    #: The session this launch resumes, or None for a fresh session.
    resume: str | None = None
    #: Whether the session never got comms' start text (`context.gets_start_text`): its
    #: delivered mail then says which messages are information (`delivered.INFO_LINE`).
    without_start_text: bool = False
    #: The launch's base environment, for harness-specific cache paths.
    base_env: dict = field(default_factory=dict)
    #: Who may steer this agent (`directors.STEERED_BY`), None for a launch with no
    #: setting, and the launch's lead, qualified (`session.lead_for`). The hosted body
    #: asks the rule with both (`HostedAdapter.flush_interrupt`).
    steered_by: str | None = None
    lead: str | None = None

    def env(self, base=None) -> dict:
        """The launch environment with comms' variables scrubbed and this identity
        stamped (`session.stamped_env`), who may steer it and its lead beside it."""
        from .session import stamped_env

        source = os.environ if base is None else base
        project = self.project or (None if self.scope == GLOBAL else self.scope)
        return stamped_env(source, name=self.name, scope=self.scope,
                           global_=self.scope == GLOBAL, project=project,
                           directors=self.directors,
                           policy_directors=self.policy_directors,
                           steered_by=self.steered_by, lead=self.lead)

    def env_map(self) -> dict:
        return dict(self.base_env or os.environ)


class AcpAdapter(HostedAdapter):
    """One ACP session's comms: the hosted binding, queue, ledger and stop handler,
    delivered through turns' ACP host endpoint."""

    STATE_NOUN = "session record"
    log = log

    def __init__(self, agent: AcpAgent, *, socket_path=None, find=None,
                 harness_pid: int | None = None, claim_socket=None, alive=None,
                 on_bound=None, autoreconnect: bool = True, backoff=None,
                 status_sink=None, clock=time.time, comms_path: str | None = None,
                 comms_path_class: str | None = None,
                 layer_one: bool = True, exit_hook=None, wait_retry_s: float = WAIT_RETRY,
                 find_step_s: float = FIND_STEP, wait_when_held: bool = True,
                 resume: str | None = None, brief: str | None = None,
                 exit_rule=None, watch_clock=time.monotonic,
                 headless_tick_s: float = 5.0, launched=None, sessions=None,
                 read_opencode=opencode_evidence):
        self.KIND = kind_for(agent.harness)
        self.HEADLESS_KIND = agent.harness
        self.HARNESS = agent.harness
        self._sessions = sessions
        self._read_opencode = read_opencode
        #: OpenCode's database, default agent's model and store, read once its session
        #: is found (`opencode_evidence`); None before.
        self._opencode: tuple | None = None
        super().__init__(
            agent, socket_path=socket_path, find=find, harness_pid=harness_pid,
            claim_socket=claim_socket, alive=alive, on_bound=on_bound,
            autoreconnect=autoreconnect, backoff=backoff, status_sink=status_sink,
            clock=clock, comms_path=comms_path, comms_path_class=comms_path_class,
            layer_one=layer_one, exit_hook=exit_hook, wait_retry=wait_retry_s,
            find_step=find_step_s, wait_when_held=wait_when_held, resume=resume,
            brief=brief, exit_rule=exit_rule, watch_clock=watch_clock,
            headless_tick_s=headless_tick_s, launched=launched,
            find_launched=self._find_host_pid)

    def _find_host_pid(self, launched: int) -> int | None:
        """Find and close the turns endpoint under a Windows launcher."""
        if self._sessions is None:
            import moxi_turns as turns

            self._sessions = turns.sessions
        found = by_launcher(self._sessions(), launched, harness=self.HARNESS)
        if found is None:
            return None
        found.close()
        return found.pid

    def find_session(self):
        """The host's session. OpenCode's evidence is read before the session is first
        reported, so no report names an OpenCode session whose cache can't be read. The
        version it is read by is the agent's own, from the host's `session` answer
        (`agent_version`)."""
        session = super().find_session()
        if self.HARNESS == "opencode":
            info = getattr(session, "info", None)
            version = info.get("agent_version") if isinstance(info, dict) else None
            self._opencode = self._read_opencode(
                self.agent.env_map(), self.agent.cwd,
                agent_version=version if isinstance(version, str) and version else None)
        return session

    def cache_source(self) -> str | None:
        """The harness's cache source where cache reads one, else None."""
        if self.HARNESS == "codex":
            home = harness_table.own_dir("codex", self.agent.env_map())
            return str(home / "sessions") if home is not None else None
        if self.HARNESS == "opencode":
            return self._opencode[0] if self._opencode else None
        return None

    def session_report(self, *, register: bool) -> dict:
        """The hosted report, with Claude's projects root or OpenCode's default agent's
        model and the store it named. OpenCode's report carries `cache_store` once its
        evidence is read, null for none, so the daemon replaces the store and the database
        together. A harness cache has no clock for reports no evidence and reads
        `no-cache`."""
        report = super().session_report(register=register)
        if self.HARNESS == "claude":
            root = cache.projects_root(self.agent.env_map())
            if root:
                report["projects_root"] = root
        elif self.HARNESS == "opencode":
            _, model, store = self._opencode or (None, None, None)
            report["agent_model"] = model
            if self._opencode is not None:
                report["cache_store"] = store
        return report

    def _record_write(self, session_id: str, born_with: dict) -> None:
        """The ACP host owns its session id; comms writes no record file of its own."""
        self.agent.session_id = session_id


def serve(adapter: AcpAdapter, handle, *, say=None) -> int:
    """The adapter process's life: bind, say so, find the ACP session through turns and
    deliver until the session or its host ends."""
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
    try:
        try:
            adapter.start()
        except NobodyWaits as exc:
            log.warning("%s", exc)
            return moxi_exit.TEMPFAIL
        except Exception as exc:  # noqa: BLE001
            return _startup_failure(adapter, exc, say,
                                    harness=harness_table.display_name(adapter.HARNESS))
        log.info("adapter for acp %s pid %s is up (pid %d)", adapter.HARNESS,
                 adapter.harness_pid, os.getpid())
        wait_for_exit(handle, stopping)
        log.info("the acp session of %s has ended: %s", adapter.agent.qualified,
                 adapter.gone_reason or "its process exited")
        return 0
    finally:
        adapter.stop()


__all__ = [
    "AcpAdapter",
    "AcpAgent",
    "HARNESS_KINDS",
    "OPENCODE_2_STORE",
    "by_launcher",
    "kind_for",
    "opencode_evidence",
    "serve",
]
