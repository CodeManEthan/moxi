"""`moxi comms pi` (and `moxi-comms-pi`) -- the wrapper: one command starts a Pi
session with a comms identity.

It stamps the session's identity into the environment, makes the session's runtime
directory, forks the session's adapter (`pi_adapter`, a comms process per session),
and execs `pi`. The adapter binds the name with the daemon before `pi` starts, then
finds the session's turns endpoint and delivers through it: turns is the one way
into a Pi session, and comms' tools reach it through turns' launch additions for
Pi, which this wrapper is the one caller of on this launch path. They are given where
comms' daemon serves them and the launch passes `--comms-tools`, or its agent's shell
can't be shown to send (`shell_send.answer`: Pi asks before no command or write, so its
shell sends unless the launch or a saved `defaultTools` picks its tools, or the launcher
can't be asked); served and not given, the agent sends from its shell. A launch with
`--no-mcp` among its words gets no comms tools and is refused when it has a comms
name. A headless launch (`--headless`) keeps `pi` running: its adapter hands the
brief to the session once as its first turn and ends the session by its exit
rule, so later mail still reaches it. Everything after `--` reaches `pi`
unchanged, apart from turns' additions, which go before it.

It writes no layer one, and comms' listener gives a Pi session none, so its agent says
that the session goes without comms' start text (`context.gets_start_text`), and its mail
says which messages are information.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import uuid

from moxi import exit as moxi_exit

from .. import directors as directors_mod
from ..scoping import GLOBAL, NAME_RE, qualify
from . import headless as headless_mod
from . import hosted_wrapper
from .pi_adapter import PiAdapter, PiAgent
from .session import (MINTED_AT_LAUNCH, Session, add_comms_tools_flag, add_steering_flags,
                      additions_for, directors_line, harness_steers, lead_for, shell_line,
                      split_passthrough, stamp_message_file_dir, stamp_tools, steering_line,
                      tools_endpoint, tools_given, tools_line, tools_off)
from .word import FAILED, teller

PROG = "moxi-comms-pi"
READY_WAIT = 15.0
#: turns' flag that loads its extension; present in the additions of every launch.
NO_MCP = "--no-mcp"


def build_parser(prog: str = PROG) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog=prog, description="start a Pi session with a comms identity",
        epilog="anything after -- is passed to pi unchanged")
    ap.add_argument("--name", help="claim this chosen (or standing) name")
    ap.add_argument("--scope", help="a project scope (default: global)")
    ap.add_argument("--global", dest="global_", action="store_true")
    ap.add_argument("--project", help="override the computed project key")
    ap.add_argument("--director", action="append", default=[],
                    help="declare a director for this session (repeatable)")
    ap.add_argument("--no-policy-directors", action="store_true",
                    help="take none of the box's policy directors for this session")
    add_steering_flags(ap)
    add_comms_tools_flag(ap)
    ap.add_argument("--session-id", help="the session id this launch names to pi")
    ap.add_argument("--pi", default="pi", help="the pi binary")
    ap.add_argument("--dry-run", action="store_true",
                    help="make the session directory and print the launch line")
    nobody = ap.add_argument_group("a headless launch",
                                   "a session nobody sits in, ended by its exit rule")
    nobody.add_argument("--headless", action="store_true")
    nobody.add_argument("--exit", action="append", default=[], metavar="WHEN",
                        help="when the session ends (repeatable)")
    nobody.add_argument("--brief", metavar="TEXT", help="the session's first turn")
    nobody.add_argument("--brief-file", metavar="F",
                        help="a file whose text is the session's first turn")
    return ap


def _is_windows() -> bool:
    return sys.platform == "win32"


def resume_of(passthrough) -> str | None:
    """The session a passthrough resumes (`--session <id>`), or None."""
    words = list(passthrough)
    if "--session" in words:
        at = words.index("--session")
        if at + 1 < len(words):
            return words[at + 1]
    return None


def pi_argv(session: Session, additions, passthrough, *, binary: str = "pi",
            headless: bool = False) -> list[str]:
    """The `pi` argv: its session id (a resume in the passthrough keeps its own;
    a fork keeps the fork word and gains the new id beside it), turns'
    additions, then the passthrough. Print mode is never used: it ends after
    one turn, so a headless session could take neither later mail nor its exit
    rule; the adapter hands a headless brief in once instead."""
    argv = [binary]
    if session.stated_id and "--session" not in passthrough:
        argv += ["--session-id", session.stated_id]
    if additions is not None:
        argv += list(additions.argv)
    argv += list(passthrough)
    return argv


def adapter_spec(agent: PiAgent, session: Session, root_pid: int,
                 root_started) -> dict:
    """What the Windows adapter needs, as JSON can carry it: no environment.

    The launch environment (comms' minted token and every inherited secret
    included) reaches the adapter through the spawned process's environment,
    never through its argv, which every local user can read."""
    import dataclasses

    spec_agent = dataclasses.asdict(agent)
    spec_agent.pop("env", None)
    return {"agent": spec_agent, "session_id": session.id,
            "exit": list(session.exit_rule.values) if session.headless else None,
            "root": [root_pid, repr(root_started)]}


def agent_of_spec(spec: dict, env: dict) -> PiAgent:
    """The agent `adapter_spec` wrote, with the adapter process's own
    environment (the one its wrapper spawned it with)."""
    agent = dict(spec["agent"])
    agent["env"] = dict(env)
    return PiAgent(**agent)


def main(argv=None, prog: str = PROG) -> int:
    own, passthrough = split_passthrough(argv)
    args = build_parser(prog).parse_args(own)
    from ..config import ConfigError, load

    try:
        cfg = load()
    except ConfigError as exc:
        print(f"{prog}: {exc}", file=sys.stderr)
        return 2
    if not args.name:
        print(f"{prog}: pass --name <name>. A claim is a name: it is what the "
              "record shows and what `moxi comms send` speaks as.", file=sys.stderr)
        return 2
    if not NAME_RE.match(args.name):
        print(f"{prog}: --name {args.name!r} is not a name. A comms identity is "
              f"{NAME_RE.pattern} -- letters, digits, dot, underscore, hyphen. "
              "The scope half goes in --scope or --global, never in the name.",
              file=sys.stderr)
        return 2
    if NO_MCP in passthrough:
        print(f"{prog}: a launch with {NO_MCP} gets no comms tools, so it cannot "
              "hold a comms name; drop the name or the flag", file=sys.stderr)
        return 2
    try:
        exit_rule, brief = headless_mod.launch_plan(
            headless=args.headless, exit_values=args.exit, brief=args.brief,
            brief_file=args.brief_file, harness="pi")
    except ValueError as exc:
        print(f"{prog}: {exc}", file=sys.stderr)
        return 2
    if exit_rule is not None and _is_windows():
        print(f"{prog}: a headless Pi launch would run unguarded: turns is not "
              "served on this system, so it is refused at start", file=sys.stderr)
        return 2
    session_id = (args.session_id or str(uuid.uuid4())).lower()
    own_name = qualify(args.name,
                       args.scope if args.scope and not args.global_ else GLOBAL)
    try:
        full, policy = directors_mod.effective(
            args.director, cfg, own=own_name,
            use_policy=not args.no_policy_directors)
        from ..context import own_comms

        steered_by = directors_mod.launch_steered_by(args.steered_by)
        session = Session(session_id, name=args.name, scope=args.scope,
                          global_=args.global_, project=args.project,
                          directors=full, policy_directors=policy,
                          comms=own_comms(),
                          exit_rule=exit_rule, brief=brief, harness="pi",
                          steered_by=steered_by,
                          lead=lead_for(steered_by, args.lead, full, policy))
    except directors_mod.BadDirector as exc:
        print(f"{prog}: {exc}", file=sys.stderr)
        return 2
    session.stated_id = session_id
    env = session.env()
    tools_url, tools_why = tools_endpoint()
    answer = None
    if tools_url is None or not args.comms_tools:
        from . import shell_send

        answer = shell_send.answer("pi", cwd=os.getcwd(), env=env, command=session.comms,
                                   flags=passthrough)
    given = tools_given(tools_url, asked=args.comms_tools, answer=answer)
    stamp_tools(env, tools_url if given else None,
                token=MINTED_AT_LAUNCH if args.dry_run else None)
    stamp_message_file_dir(env, given=given, answer=answer)
    import moxi_turns

    try:
        additions = additions_for(session, env)
    except (moxi_turns.TurnsError, ValueError) as exc:
        print(f"{prog}: turns cannot give this launch its additions, so pi was "
              f"not started: {exc}", file=sys.stderr)
        return moxi_exit.ERROR
    if tools_url is None:
        print(f"{prog}: {tools_off(tools_why)}", file=sys.stderr)
    for note in additions.notes:
        print(f"{prog}: {note}", file=sys.stderr)
    env.update(additions.env)
    cmd = pi_argv(session, additions, passthrough, binary=args.pi,
                  headless=exit_rule is not None)
    session.write()
    if exit_rule is not None:
        session.write_brief()
    print(f"session {session.id}")
    print(f"  identity   {session.name} @ {session.scope}")
    said = directors_line(session.directors, session.policy_directors,
                          opted_out=args.no_policy_directors)
    if said:
        print(f"  directors  {said}")
    steering = (steering_line(session.steered_by, session.directors,
                              session.policy_directors, lead=session.lead,
                              steers=harness_steers("pi"))
                if session.steered_by else None)
    if steering:
        print(f"  steered by {steering}")
    if given:
        print(tools_line(tools_url, asked=args.comms_tools, answer=answer))
    elif tools_url is not None:
        print(shell_line(answer))
    print(f"  claim      {session.claim_socket}")
    print(f"  adapter    log {session.log_path()}")
    print("  launch     " + " ".join(cmd))
    if args.dry_run:
        return 0
    from moxi import paths as moxi_paths

    binary = moxi_paths.which(args.pi, env)
    if binary is None:
        print(f"{prog}: no {args.pi!r} on PATH", file=sys.stderr)
        return 2
    sys.stdout.flush()
    sys.stderr.flush()
    from ..context import gets_start_text, leaves_start_text_out

    # This wrapper writes no layer one.
    taught = gets_start_text(off=leaves_start_text_out(env), harness=session.harness,
                             writes_layer_one=False)
    agent = PiAgent(qualified=own_name, name=args.name, scope=session.scope,
                    cwd=os.getcwd(), directors=list(full),
                    policy_directors=list(policy), steered_by=session.steered_by,
                    lead=session.lead, session_id=session_id,
                    resume=resume_of(passthrough), without_start_text=not taught,
                    env=dict(env))
    return hosted_wrapper.launch(
        session, binary, cmd, env,
        adapter_process=lambda harness_pid, handle, ready_fd: _adapter_process(
            session, agent, env, harness_pid, handle, ready_fd),
        who=own_name, prog=prog, ready_wait=READY_WAIT,
        spawn_and_wait=lambda: _spawn_and_wait(session, agent, binary, cmd, env,
                                               prog=prog))


def _adapter_process(session: Session, agent: PiAgent, env: dict, harness_pid: int,
                     handle, ready_fd: int, *, launched=None,
                     stdin_lifeline: bool = False) -> int:  # pragma: no cover - forked
    """The forked adapter (and, on Windows, `adapter_main`'s): the session's environment
    and log, then `serve`. A name a live session holds ends the launch before `pi`
    starts, as on every wrapper: the adapter doesn't wait for the name."""
    hosted_wrapper.adapter_stdio(env, session.log_path(),
                                 stdin_lifeline=stdin_lifeline)
    tell = teller(ready_fd)

    def say(code: str, reason: str = "") -> bool:
        return tell(code, reason)

    adapter = PiAdapter(agent, harness_pid=harness_pid,
                        claim_socket=session.claim_socket,
                        brief=session.brief, exit_rule=session.exit_rule,
                        launched=launched, resume=agent.resume, wait_when_held=False)
    try:
        from .pi_adapter import serve

        return serve(adapter, handle, say=say)
    finally:
        say(FAILED, "the adapter ended")
        from ..claimhold import remove_socket

        shutil.rmtree(session.dir, ignore_errors=True)
        remove_socket(session.claim_socket)


#: How the Windows wrapper starts the session's adapter.
ADAPTER_CODE = ("from moxi_comms.adapters.pi_wrapper import adapter_main; "
                "raise SystemExit(adapter_main())")


def adapter_main(argv=None) -> int:  # pragma: no cover - Windows
    """Windows: the session's adapter, started by `_spawn_and_wait` with its spec."""
    import ctypes
    import json

    from moxi.proc import Handle

    from .session import LaunchedLine, RootWatch, _started

    spec = json.loads((argv if argv is not None else sys.argv[1:])[0])
    ctypes.WinDLL("kernel32").FreeConsole()
    ready_fd = os.dup(1)
    agent = agent_of_spec(spec, dict(os.environ))
    session = Session(spec["session_id"], name=agent.name, scope=agent.scope,
                      global_=agent.scope == GLOBAL, harness="pi")
    session.stated_id = spec["session_id"]
    if spec.get("exit") is not None:
        session.exit_rule = headless_mod.parse_exit(spec["exit"], harness="pi")
        session.brief = session.brief_path.read_text(encoding="utf-8")
    line = LaunchedLine(0)
    pid, started = int(spec["root"][0]), spec["root"][1]
    try:
        handle = Handle.open(pid, _started(started))
    except (OSError, ValueError) as exc:
        teller(ready_fd)(FAILED, f"its process could not be watched: {exc}")
        return moxi_exit.ERROR
    return _adapter_process(session, agent, dict(os.environ), pid,
                            RootWatch(handle, line), ready_fd,
                            launched=line.launched, stdin_lifeline=True)


def _spawn_and_wait(session: Session, agent: PiAgent, binary: str, cmd, env: dict,
                    *, prog: str = PROG,
                    ready_wait: float = READY_WAIT) -> int:  # pragma: no cover - Windows
    """Windows: the wrapper stays as the session's root, starting the adapter and
    then `pi` as its child, as the other wrappers do there."""
    import json
    import signal
    import subprocess
    import time

    from moxi import files as moxi_files
    from moxi import proc as moxi_proc

    from .hosted_wrapper import _open_log
    from .session import _quiet
    from .word import BOUND, await_word, exit_of

    for name in ("SIGINT", "SIGBREAK"):
        signal.signal(getattr(signal, name), _quiet)
    root = moxi_proc.identity(os.getpid())
    if root is None:
        print(f"{prog}: this process could not read its own start time",
              file=sys.stderr)
        return moxi_exit.ERROR
    spec = adapter_spec(agent, session, root.pid, root.started)
    log_path = session.log_path()
    moxi_files.private_dir(log_path.parent)
    log_fd = _open_log(log_path)
    try:
        try:
            adapter = moxi_proc.spawn(
                [sys.executable, "-P", "-c", ADAPTER_CODE, json.dumps(spec)],
                lifeline="stdin", stdout=subprocess.PIPE, stderr=log_fd, env=env)
        except OSError as exc:
            print(f"{prog}: the adapter could not be started: {exc}",
                  file=sys.stderr)
            return moxi_exit.ERROR
    finally:
        os.close(log_fd)
    word = await_word(adapter.stdout.fileno(), ready_wait, notice=lambda: print(
        f"{prog}: waiting for the comms daemon to bind {agent.qualified} "
        f"(up to {ready_wait:g}s)", file=sys.stderr, flush=True))
    adapter.stdout.close()
    if word is None or word[0] != BOUND:
        adapter.lifeline.close()
        if word is None:
            print(f"{prog}: {agent.qualified} was not launched: the comms daemon "
                  f"did not answer in {ready_wait:g}s (its log: {log_path})",
                  file=sys.stderr)
            return moxi_exit.TEMPFAIL
        code, why = word
        print(f"{prog}: {agent.qualified} was not launched: "
              f"{why or 'the adapter ended before it bound'} (its log: {log_path})",
              file=sys.stderr)
        return exit_of(code)
    try:
        launched = moxi_proc.spawn([binary, *cmd[1:]],
                                   lifeline="fd" if session.headless else "watch",
                                   env=env)
    except OSError as exc:
        adapter.lifeline.close()
        print(f"{prog}: {binary} could not be started: {exc}", file=sys.stderr)
        return moxi_exit.ERROR
    started = moxi_proc.identity(launched.pid)
    try:
        adapter.stdin.write(f"{launched.pid} "
                            f"{repr(started.started) if started else '-'}\n".encode())
        adapter.stdin.flush()
    except OSError:
        pass
    try:
        if session.headless:
            while launched.poll() is None:
                if adapter.poll() is not None:
                    launched.lifeline.close()
                    break
                time.sleep(0.2)
        return launched.wait()
    finally:
        launched.lifeline.close()
        adapter.lifeline.close()


__all__ = ["PROG", "READY_WAIT", "adapter_main", "adapter_spec", "agent_of_spec",
           "build_parser", "main", "pi_argv", "resume_of"]
