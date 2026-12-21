"""`moxi comms acp` (and `moxi-comms-acp`) -- the wrapper: one command starts an ACP
session with a comms identity, through turns' ACP host (`moxi-turns-acp-host`).

    moxi comms acp --harness H --name NAME [--scope SCOPE | --global]
                   [--project KEY] [--director NAME]... [--no-policy-directors]
                   [--cwd DIR] [--resume SESSION] [--instructions-file F]
                   [--mode MODE] [--keep-stricter] [--needs-guards]
                   [--agent-arg WORD]... [--dry-run]

The person sits in the session through the Sessions page chat. comms binds the name with
the daemon before `moxi-turns-acp-host` starts, forks `AcpAdapter` to deliver mail and
handle stops through turns, and execs the host (on Windows, spawns the adapter and the
host as the session's root). Unanswered binds end with `moxi.exit.TEMPFAIL` (75) and
never start the host.

Layer one is written to a private instructions file (`0600`) for every harness but
Claude Code, which receives layer one and per-prompt roster deltas from comms' turns
listener (`moxi_comms.listener:answer`). Any caller `--instructions-file` is joined
after layer one so a seat's text never hides it.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from moxi import exit as moxi_exit
from moxi import files as moxi_files
from moxi import paths as moxi_paths

from .. import directors as directors_mod
from ..claimhold import CLAIM_SOCKET_ENV
from ..config import ConfigError
from ..context import BARE_COMMS, COMMAND_ENV, PATH_CLASS_ENV, layer_one_form, own_comms
from ..mcp.additions import TOKEN_ENV
from ..scoping import GLOBAL, NAME_RE, qualify
from . import acp as acp_mod
from . import codex as codex_mod
from . import hosted_wrapper
from .acp import AcpAdapter, AcpAgent
from .harness import plan_comms, plan_head
from .hosted_wrapper import _open_log
from .session import MINTED_AT_LAUNCH, stamp_tools, tools_endpoint, tools_off
from .word import BOUND, FAILED, await_word, exit_of, teller

PROG = "moxi-comms-acp"
#: turns' ACP host, the console script this wrapper execs.
HOST = "moxi-turns-acp-host"
#: How long the wrapper waits for the adapter's word, in seconds.
READY_WAIT_S = 15.0
#: Layer one's file, in the session's runtime directory.
INSTRUCTIONS_NAME = "instructions.md"

log = logging.getLogger("comms.acp.wrapper")


class Refused(Exception):
    """The launch is refused before anything starts: `code` is its exit code."""

    def __init__(self, text: str, code: int = moxi_exit.USAGE):
        super().__init__(text)
        self.code = code


@dataclass
class Launch(hosted_wrapper.HostedLaunch):
    """Everything one ACP launch needs, written down in one place."""

    #: The caller's own instructions text, joined after layer one; None for none.
    caller_instructions: str | None = None
    #: The caller's instructions file path, kept when layer one is not written here.
    caller_instructions_path: str | None = None

    KIND = "acp"
    INSTRUCTIONS_NAME = INSTRUCTIONS_NAME

    @property
    def writes_layer_one(self) -> bool:
        """Claude Code sessions receive layer one through comms' turns listener; every
        other ACP harness receives it in the host's instructions file."""
        return self.agent.harness != "claude"

    def host_argv(self, host) -> list[str]:
        argv = [str(host), "--harness", self.agent.harness, "--cwd", self.cwd,
                *self.flags]
        if self.writes_layer_one:
            argv += ["--instructions-file", str(self.instructions)]
        elif self.caller_instructions_path is not None:
            argv += ["--instructions-file", self.caller_instructions_path]
        return argv

    def env(self, base=None) -> dict:
        """The host's environment: `base` with comms variables scrubbed, the identity
        and claim socket stamped, and no inherited lifeline."""
        from moxi import proc as moxi_proc

        env = self.agent.env(os.environ if base is None else base)
        env[CLAIM_SOCKET_ENV] = str(self.claim_socket)
        if self.comms_path:
            env[COMMAND_ENV] = self.comms_path
        if self.comms_path_class:
            env[PATH_CLASS_ENV] = self.comms_path_class
        env.pop(moxi_proc.LIFELINE_ENV, None)
        return env


def build_parser(prog: str = PROG) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog=prog,
        description="start an ACP session with a comms identity through turns' ACP host",
    )
    ap.add_argument("--harness", required=True,
                    help="the ACP harness profile name (e.g. opencode, muse, copilot)")
    ap.add_argument("--name", required=True,
                    help="claim this chosen (or standing) comms name")
    where = ap.add_mutually_exclusive_group()
    where.add_argument("--scope", help="a project scope (default: global)")
    where.add_argument("--global", dest="global_", action="store_true",
                       help="the global scope (the default)")
    ap.add_argument("--project", help="override the session's project key")
    ap.add_argument("--director", action="append", default=[],
                    help="declare a director for this session (repeatable)")
    ap.add_argument("--no-policy-directors", action="store_true",
                    help="take none of the box's policy directors for this session")
    ap.add_argument("--cwd", help="working directory for the ACP session (default: here)")
    ap.add_argument("--resume", metavar="SESSION",
                    help="resume this ACP session id instead of starting a new one")
    ap.add_argument("--instructions-file", metavar="F",
                    help="instructions file joined after comms layer one")
    ap.add_argument("--mode", help="session mode to set, by the launcher's name")
    ap.add_argument("--keep-stricter", action="store_true",
                    help="leave a stricter mode the person set in the harness")
    ap.add_argument("--needs-guards", action="store_true",
                    help="refuse start when the session would read interaction-guards")
    ap.add_argument("--agent-arg", action="append", default=[], metavar="WORD",
                    help="a word for the agent's own command line; repeatable")
    ap.add_argument("--dry-run", action="store_true",
                    help="prepare the session directory and print the launch line")
    return ap


def _check_profile(harness: str, mode: str | None) -> None:
    """Verify `harness` is a registered ACP profile and `mode`, when given, is one of
    its modes. Raises `Refused` before anything starts."""
    import moxi_turns

    profile = moxi_turns.acp_profile(harness)
    if profile is None:
        raise Refused(f"turns has no ACP profile for {harness!r}, so it can't start it")
    if mode is not None and mode not in profile.modes:
        choices = ", ".join(profile.modes) or "none"
        raise Refused(f"{profile.title} has no session mode {mode!r} "
                      f"(expected one of: {choices})")


def _host_flags(args) -> list[str]:
    flags: list[str] = []
    if args.resume is not None:
        flags += ["--resume", args.resume]
    if args.mode is not None:
        flags += ["--mode", args.mode]
    if args.keep_stricter:
        flags.append("--keep-stricter")
    if args.needs_guards:
        flags.append("--needs-guards")
    for word in args.agent_arg:
        flags += ["--agent-arg", word]
    return flags


def plan(args, *, cwd: str | None = None, endpoint=None,
         check_profile=_check_profile) -> Launch:
    """Validate `args` and build one `Launch`. Raises `Refused` before anything starts."""
    from ..config import load

    if not NAME_RE.match(args.name):
        raise Refused(f"--name {args.name!r} is not a name. A comms identity is "
                      f"{NAME_RE.pattern} -- letters, digits, dot, underscore, hyphen. "
                      "The scope half goes in --scope or --global, never in the name.")
    if args.scope is not None and not NAME_RE.match(args.scope):
        raise Refused(f"--scope {args.scope!r} is not a scope")
    if args.project is not None and not NAME_RE.match(args.project):
        raise Refused(f"--project {args.project!r} is not a project key")
    check_profile(args.harness, args.mode)
    scope = GLOBAL if args.global_ or not args.scope else args.scope
    qualified = qualify(args.name, scope)
    takes = not args.no_policy_directors
    try:
        cfg = load()
        directors, policy = directors_mod.effective(
            args.director, cfg, own=qualified, use_policy=takes)
    except (ConfigError, directors_mod.BadDirector) as exc:
        raise Refused(str(exc)) from None
    caller_text = None
    caller_path = None
    if args.instructions_file:
        caller_path = os.path.abspath(args.instructions_file)
        try:
            caller_text = Path(caller_path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise Refused(f"--instructions-file {args.instructions_file}: can't read it "
                          f"({exc})") from None
    work_dir = os.path.abspath(args.cwd if args.cwd else (cwd or os.getcwd()))
    agent = AcpAgent(
        qualified=qualified, name=args.name, scope=scope, cwd=work_dir,
        harness=args.harness, directors=list(directors),
        policy_directors=list(policy), project=args.project,
        resume=args.resume or None,
    )
    comms_path = own_comms() or BARE_COMMS
    tools_url, tools_why = (endpoint() if endpoint is not None else (None, ""))
    return Launch(
        agent=agent, source="cli", cwd=work_dir, flags=_host_flags(args),
        options={"harness": args.harness, "mode": args.mode},
        window=False, comms_path=comms_path, tools_url=tools_url,
        tools_why=tools_why, resume=args.resume or None,
        caller_instructions=caller_text, caller_instructions_path=caller_path,
    )


def render_instructions(item: Launch, roster_info, *, form: str | None) -> str:
    """Layer one for an ACP launch, followed by the caller's instructions when given."""
    declared = directors_mod.launch_declared(item.agent.directors,
                                             item.agent.policy_directors)
    layer = codex_mod.layer_one_text(
        roster_info, comms=item.comms_path or BARE_COMMS, directors=declared,
        form=form, path_class=item.comms_path_class)
    if item.caller_instructions:
        return f"{layer}\n\n{item.caller_instructions}"
    return layer


def print_plan(item: Launch, host_line: list[str], *, say=print) -> None:
    """Describe one ACP launch in the same lines the other hosted wrappers print."""
    agent = item.agent
    session_note = (f"resumes session {item.resume}" if item.resume is not None
                    else "a new session at this launch")
    plan_head(agent, SimpleNamespace(source=item.source), say,
              record=f"  acp        {agent.harness} ({session_note})")
    plan_comms(item.comms_path, say)
    if item.tools_url is not None:
        say(f"  tools      {item.tools_url} (token in {TOKEN_ENV}, minted at launch)")
    say(f"  claim      {item.claim_socket}")
    say(f"  adapter    log {item.log_path()}")
    if item.caller_instructions is not None:
        say(f"  instructions  caller file ({len(item.caller_instructions)} chars)")
    say("  launch     " + " ".join(host_line))


def adapter_spec(agent: AcpAgent, item: Launch, root_pid: int, root_started) -> dict:
    """What the Windows adapter needs, as JSON with no environment or secrets."""
    spec_agent = dataclasses.asdict(agent)
    spec_agent.pop("base_env", None)
    return {
        "agent": spec_agent,
        "key": item.key,
        "comms_path": item.comms_path,
        "comms_path_class": item.comms_path_class,
        "writes_layer_one": item.writes_layer_one,
        "root": [root_pid, repr(root_started)],
    }


def agent_of_spec(spec: dict, env: dict) -> AcpAgent:
    """Rebuild `AcpAgent` from `adapter_spec` with the spawned process's environment."""
    data = dict(spec["agent"])
    data["base_env"] = dict(env)
    return AcpAgent(**data)


def _adapter_process(item: Launch, agent: AcpAgent, env: dict, harness_pid: int,
                     handle, ready_fd: int, *, launched=None,
                     stdin_lifeline: bool = False) -> int:  # pragma: no cover - forked
    """The forked adapter: install stdio/log, bind through `AcpAdapter`, and serve."""
    hosted_wrapper.adapter_stdio(env, item.log_path(), stdin_lifeline=stdin_lifeline)
    tell = teller(ready_fd)

    def say(code: str, reason: str = "") -> bool:
        return tell(code, reason)

    adapter = AcpAdapter(
        agent, harness_pid=harness_pid, claim_socket=item.claim_socket,
        comms_path=item.comms_path, comms_path_class=item.comms_path_class,
        layer_one=item.writes_layer_one, resume=item.resume, launched=launched,
    )
    try:
        return acp_mod.serve(adapter, handle, say=say)
    finally:
        say(FAILED, "the adapter ended")
        from ..claimhold import remove_socket

        shutil.rmtree(item.dir, ignore_errors=True)
        remove_socket(item.claim_socket)


#: How the Windows wrapper starts the session's adapter.
ADAPTER_CODE = ("from moxi_comms.adapters.acp_wrapper import adapter_main; "
                "raise SystemExit(adapter_main())")


def adapter_main(argv=None) -> int:  # pragma: no cover - Windows
    """Windows: the session's adapter, started by `_spawn_and_wait` with its spec."""
    import ctypes

    from moxi.proc import Handle

    from .session import LaunchedLine, RootWatch, _started

    spec = json.loads((argv if argv is not None else sys.argv[1:])[0])
    ctypes.WinDLL("kernel32").FreeConsole()
    ready_fd = os.dup(1)
    env = dict(os.environ)
    agent = agent_of_spec(spec, env)
    item = Launch(agent=agent, source="cli", cwd=agent.cwd, flags=[], options={},
                  window=False, comms_path=spec.get("comms_path"),
                  comms_path_class=spec.get("comms_path_class"),
                  key=spec["key"], resume=agent.resume)
    line = LaunchedLine(0)
    pid, started = int(spec["root"][0]), spec["root"][1]
    try:
        handle = Handle.open(pid, _started(started))
    except (OSError, ValueError) as exc:
        teller(ready_fd)(FAILED, f"its process could not be watched: {exc}")
        return moxi_exit.ERROR
    return _adapter_process(item, agent, env, pid, RootWatch(handle, line), ready_fd,
                            launched=line.launched, stdin_lifeline=True)


def _spawn_and_wait(item: Launch, agent: AcpAgent, host: str, argv: list[str],
                    env: dict, *, prog: str = PROG,
                    ready_wait_s: float = READY_WAIT_S,
                    after_bind=None) -> int:  # pragma: no cover - Windows
    """Windows: the wrapper stays as the session's root, starting the adapter and then
    `moxi-turns-acp-host` as its child."""
    import signal
    import subprocess

    from moxi import proc as moxi_proc

    from .session import _quiet

    for sig_name in ("SIGINT", "SIGBREAK"):
        signal.signal(getattr(signal, sig_name), _quiet)
    root = moxi_proc.identity(os.getpid())
    if root is None:
        print(f"{prog}: this process could not read its own start time", file=sys.stderr)
        return moxi_exit.ERROR
    spec = adapter_spec(agent, item, root.pid, root.started)
    log_path = item.log_path()
    moxi_files.private_dir(log_path.parent)
    log_fd = _open_log(log_path)
    try:
        try:
            adapter = moxi_proc.spawn(
                [sys.executable, "-c", ADAPTER_CODE, json.dumps(spec)],
                lifeline="stdin", stdout=subprocess.PIPE, stderr=log_fd, env=env)
        except OSError as exc:
            print(f"{prog}: the adapter could not be started: {exc}", file=sys.stderr)
            return moxi_exit.ERROR
    finally:
        os.close(log_fd)
    word = await_word(adapter.stdout.fileno(), ready_wait_s, notice=lambda: print(
        f"{prog}: waiting for the comms daemon to bind {agent.qualified} "
        f"(up to {ready_wait_s:g}s)", file=sys.stderr, flush=True))
    adapter.stdout.close()
    if word is None or word[0] != BOUND:
        adapter.lifeline.close()
        if word is None:
            print(f"{prog}: {agent.qualified} was not launched: the comms daemon did not "
                  f"answer in {ready_wait_s:g}s (its log: {log_path})", file=sys.stderr)
            return moxi_exit.TEMPFAIL
        code, why = word
        print(f"{prog}: {agent.qualified} was not launched: "
              f"{why or 'the adapter ended before it bound'} (its log: {log_path})",
              file=sys.stderr)
        return exit_of(code)
    if after_bind is not None:
        after_bind()
    try:
        launched = moxi_proc.spawn([host, *argv[1:]], lifeline="watch", env=env)
    except OSError as exc:
        adapter.lifeline.close()
        print(f"{prog}: {host} could not be started: {exc}", file=sys.stderr)
        return moxi_exit.ERROR
    started = moxi_proc.identity(launched.pid)
    try:
        adapter.stdin.write(f"{launched.pid} "
                            f"{repr(started.started) if started else '-'}\n".encode())
        adapter.stdin.flush()
    except OSError:
        pass
    try:
        return launched.wait()
    finally:
        launched.lifeline.close()
        adapter.lifeline.close()


def start(item: Launch, host: str, *, prog: str = PROG, ready_wait_s: float = READY_WAIT_S,
          exec_=os.execve, roster=None) -> int:
    """Prepare the session directory, bind the comms name through `AcpAdapter`, write
    layer one when needed, and start `moxi-turns-acp-host`."""
    item.write()
    env = item.env()
    stamp_tools(env, item.tools_url)
    item.agent.base_env = dict(env)
    argv = item.host_argv(host)
    if item.tools_url is None and item.tools_why:
        print(f"{prog}: {tools_off(item.tools_why)}", file=sys.stderr)
    form = layer_one_form(env)

    def write_layer() -> None:
        if not item.writes_layer_one:
            return
        info = codex_mod.fetch_roster() if roster is None else roster
        item.write_instructions(render_instructions(item, info, form=form))

    return hosted_wrapper.launch(
        item, host, argv, env,
        adapter_process=lambda harness_pid, handle, ready_fd: _adapter_process(
            item, item.agent, env, harness_pid, handle, ready_fd),
        who=item.agent.qualified, prog=prog, ready_wait=ready_wait_s,
        exec_=exec_, after_bind=write_layer,
        spawn_and_wait=lambda: _spawn_and_wait(
            item, item.agent, host, argv, env, prog=prog,
            ready_wait_s=ready_wait_s, after_bind=write_layer),
    )


def main(argv=None, prog: str = PROG) -> int:
    args = build_parser(prog).parse_args(argv)
    try:
        item = plan(args, endpoint=tools_endpoint)
    except Refused as exc:
        print(f"{prog}: {exc}", file=sys.stderr)
        return exc.code
    host = moxi_paths.script(HOST)
    host_str = str(host) if host is not None else HOST
    if args.dry_run:
        item.write()
        if item.writes_layer_one:
            env = item.env()
            stamp_tools(env, item.tools_url, token=MINTED_AT_LAUNCH)
            item.write_instructions(
                render_instructions(item, None, form=layer_one_form(env)))
        print_plan(item, item.host_argv(host_str))
        return moxi_exit.OK
    if host is None:
        print(f"{prog}: {HOST} is not installed in this Moxi environment",
              file=sys.stderr)
        return moxi_exit.ERROR
    print_plan(item, item.host_argv(host_str))
    sys.stdout.flush()
    sys.stderr.flush()
    return start(item, host_str, prog=prog)


__all__ = [
    "ADAPTER_CODE",
    "HOST",
    "INSTRUCTIONS_NAME",
    "Launch",
    "PROG",
    "READY_WAIT_S",
    "Refused",
    "adapter_main",
    "adapter_spec",
    "agent_of_spec",
    "build_parser",
    "main",
    "plan",
    "print_plan",
    "render_instructions",
    "start",
]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
