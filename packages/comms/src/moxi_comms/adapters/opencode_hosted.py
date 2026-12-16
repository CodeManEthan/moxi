"""The OpenCode adapter on turns' OpenCode host: the hosted body (`hosted.HostedAdapter`)
with OpenCode's session record, cache source and default agent's model.

What differs from Codex's adapter is data:

  * the session record is the roster's session file (`opencode_record`): the session id
    once the session is found, the launch that found it, the launch's model when the
    wrapper chose one, and the launch's notices as status lines;
  * the cache source is OpenCode's database, from `opencode db path`, and every
    `register` reports the default agent's model, from `opencode debug config`. Both
    commands run in the row's directory under the launch's environment, with
    `OPENCODE_CONFIG_CONTENT` set to what turns' host sets:
    `turns.opencode.launch_config` over the options `turns.opencode.launch_args` read
    from the host's line. A command that fails reports nothing, and the daemon reads
    what needed it as `unknown`;
  * on Windows the host is found under its console-script launcher (`by_launcher`).

A window's `/new` reaches the hosted body as turns' `Ready(clear)`, which adopts the
new session and writes its record. turns' OpenCode host offers no `steer`, so interrupt
mail waits for the turn's end.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import time

from . import headless as headless_mod
from . import opencode_record
from .codex import LAUNCHER_DEPTH, layer_one_hash
from .hosted import FIND_STEP, WAIT_RETRY, HostedAdapter

log = logging.getLogger("comms.opencode.hosted")

ADAPTER_KIND = "opencode"
#: The harness name of the sessions an OpenCode adapter takes.
HARNESS = "opencode"
#: How long one of OpenCode's own reads (`db path`, `debug config`) may run.
READ_TIMEOUT_S = 30.0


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
                 model: str | None = None, notices=(), run_opencode=None):
        self._sessions = sessions
        #: The host line's options (`turns.opencode.launch_args`) and the instructions
        #: file the host is given: what OpenCode's own reads run under.
        self.options = dict(options or {})
        self.instructions = instructions
        #: The model the wrapper chose for a roster launch, and the launch's notices.
        self.model = model
        self.notices = list(notices)
        #: `run_opencode(args)`: (exit code, stdout) of `opencode <args>` under the
        #: launch's config in the agent's directory. A test hands in its own.
        self.run_opencode = run_opencode or self._run_opencode
        self._cache_source: str | None = None
        self._agent_model: dict | None = None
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

    # ------------------------------------------------------------------ OpenCode's reads
    def _run_opencode(self, args) -> tuple:
        import moxi_turns

        env = config_env(dict(os.environ), self.options, self.instructions)
        binary = moxi_turns.opencode.resolve_binary(env.get("PATH"))
        if binary is None:
            self.log.warning("opencode %s for %s: no opencode binary resolves",
                             " ".join(args), self.agent.qualified)
            return -1, ""
        try:
            out = subprocess.run([binary, *args], capture_output=True, text=True, env=env,
                                 cwd=str(self.agent.cwd), timeout=READ_TIMEOUT_S,
                                 stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as exc:
            self.log.warning("opencode %s failed for %s: %s", " ".join(args),
                             self.agent.qualified, exc)
            return -1, ""
        return out.returncode, out.stdout

    def probe(self) -> None:
        """Ask OpenCode where its database is and which model the default agent runs on."""
        code, out = self.run_opencode(["db", "path"])
        path = out.strip().splitlines()[-1].strip() if code == 0 and out.strip() else ""
        self._cache_source = path or None
        code, out = self.run_opencode(["debug", "config"])
        named = None
        if code == 0:
            try:
                named = opencode_record.default_agent_model(json.loads(out))
            except ValueError:
                named = None
        self._agent_model = named

    def cache_source(self) -> str | None:
        """OpenCode's database, as the last `register`'s read found it."""
        return self._cache_source

    def session_report(self, *, register: bool) -> dict:
        """The hosted body's report, with the default agent's model. Each `register`
        asks OpenCode again, so a reconnect never carries an older read."""
        if register:
            self.probe()
        report = super().session_report(register=register)
        report["agent_model"] = self._agent_model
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

    def record_read(self) -> tuple:
        """Read this identity's session file."""
        return opencode_record.read_outcome(self.agent.session_file)

    def _born_with_record(self) -> dict:
        if not self.layer_one:
            return {}
        return {"layer_one": layer_one_hash(
            self.comms_path, directors=self._directors(), form=self.layer_form,
            path_class=self.comms_path_class)}

    def _record_write(self, session_id: str, born_with: dict) -> None:
        opencode_record.update_record(self.agent.session_file, session_id=session_id,
                                      identity=self.agent.qualified,
                                      cwd=str(self.agent.cwd), launch=self.launch,
                                      **born_with)


def main(argv=None) -> int:
    """Run the OpenCode wrapper."""
    from .opencode_wrapper import main as wrapper_main

    return wrapper_main(argv)


__all__ = ["ADAPTER_KIND", "HARNESS", "OpenCodeHostedAdapter", "READ_TIMEOUT_S",
           "by_launcher", "config_env", "main"]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
