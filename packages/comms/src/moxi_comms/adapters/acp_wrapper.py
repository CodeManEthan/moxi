"""`moxi comms acp` (and `moxi-comms-acp`) -- the wrapper: one command starts an ACP
session with a comms identity, through turns' ACP host (`moxi-turns-acp-host`); and
`moxi comms terminal` (and `moxi-comms-terminal`), the same wrapper with turns' terminal
host (`moxi-turns-terminal-host`) behind it.

    moxi comms acp --harness H --name NAME [--scope SCOPE | --global]
                   [--project KEY] [--director NAME]... [--no-policy-directors]
                   [--steered-by WHO] [--lead NAME]
                   [--cwd DIR] [--resume SESSION] [--instructions-file F]
                   [--mode MODE] [--keep-stricter] [--needs-guards]
                   [--model M] [--effort E] [--add-dir D]... [--off-posture]
                   [--agent-arg WORD]... [--comms-tools] [--dry-run]

    moxi comms terminal --harness H --name NAME [--scope SCOPE | --global]
                        [--project KEY] [--director NAME]... [--no-policy-directors]
                        [--steered-by WHO] [--lead NAME]
                        [--cwd DIR] [--instructions-file F] [--dry-run]
                        -- COMMAND...

The host is a value of the launch (`Host`): its console script, the words the wrapper
gives it, and, for the terminal host, the tool's own command line after `--`, passed on
untouched. Both commands share the plan, the bind, the claim, the 15 s wait and the exit
codes.

`--steered-by anyone|director|nobody` and `--lead NAME` are comms' own options on both,
as on the other wrappers (`session.add_steering_flags`): who may steer the session, whose
message sent with `--steer` goes into its running turn (`directors.may_steer`), and
who leads it where the launch declares no director. Without `--lead`, a launch typed in
an agent's shell is led by that agent (`session.lead_for`). The wrapper finds the lead
in `plan` before anything starts. Neither option goes to the host. Both reach the
adapter and the session's environment (`MOXI_COMMS_STEERED_BY`, `MOXI_COMMS_LEAD`), and
the plan prints who they come to. On `acp` a message goes in mid-turn only where turns'
ACP host offers `steer`, which it does for a harness whose profile has `steer` or
`steer_prompt` (`acp_steers`); elsewhere every message waits for the turn's end. On
`terminal` both stand before the `--`; the tool's own words after it are untouched.
The terminal adapter puts one message at a time in and none into a running turn, so
there the setting is kept, stamped and printed, and decides nothing. `--resume` keeps
what its own launch line names: comms stores no launch.

On `acp` the person sits in the session through the Sessions page chat. comms binds the
name with the daemon before `moxi-turns-acp-host` starts, forks `AcpAdapter` to deliver
mail and handle stops through turns, and execs the host (on Windows, spawns the adapter
and the host as the session's root). Unanswered binds end with `moxi.exit.TEMPFAIL` (75)
and never start the host, and a name another session holds ends the launch with
`moxi.exit.REFUSED` (3) and the daemon's words, before the host starts. The host's own options (`ACP_WRAPPER_FLAGS`) are handed on as
given, each `--agent-arg` as one word (`--agent-arg=WORD`) so that a word starting with a
dash reaches the agent; the host judges them and refuses what it doesn't take in its own
words. Every launch on `acp` that comms' daemon serves the tools to gets them
(`shell_send.on_acp_host`: its modes can change in the session, and its host may put
each call to a person); `--comms-tools` asks for them all the same. An Antigravity launch
that asks for its `auto` mode and carries comms' tools is
stamped `MOXI_COMMS_SHELL_REACH=off`: that mode runs shell commands in the OS sandbox, so
the session is taught comms' tools only.

On `terminal` the tool opens in the person's own terminal. The forked adapter is
`terminal_session.TerminalAdapter`, which binds with `asks: true` and puts one message
at a time into the conversation the terminal shows, asking the daemon before each step.
A daemon that doesn't answer the bind with `asks: true` is older: the launch ends with
75 before the host starts. The host adds no comms tools to the session, so the launch
stamps no tools address and no token, and layer one is in its command line form. A
flag, a version, a system or a sandbox profile the host refuses ends the launch with the
host's own words and exit code, after the bind; the adapter then lets the name go.

Layer one is written to a private instructions file (`0600`) for every harness but
Claude Code on `acp`, which receives layer one and per-prompt roster deltas from comms'
turns listener (`moxi_comms.listener:answer`). Any caller `--instructions-file` is joined
after layer one so a seat's text never hides it. A launch that goes without comms' start
text (`context.leaves_start_text_out`) gets no such file: the host is given the caller's
own file as it is, or none.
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
from ..constants import ACP_READY_WAIT_S, ACP_WRAPPER_FLAGS
from ..context import (BARE_COMMS, COMMAND_ENV, PATH_CLASS_ENV, layer_one_form,
                       leaves_start_text_out, own_comms)
from ..mcp.additions import SHELL_REACH_ENV, SHELL_REACH_OFF
from ..scoping import GLOBAL, NAME_RE, qualify
from . import acp as acp_mod
from . import codex as codex_mod
from . import hosted_wrapper
from .acp import AcpAdapter, AcpAgent
from .harness import plan_comms, plan_head
from .hosted_wrapper import _open_log
from .session import (MINTED_AT_LAUNCH, add_comms_tools_flag, add_steering_flags, lead_for,
                      stamp_tools, tools_endpoint, tools_off)
from .word import BOUND, FAILED, await_word, exit_of, teller

PROG = "moxi-comms-acp"
#: turns' ACP host, the console script this wrapper execs.
HOST = "moxi-turns-acp-host"
#: `moxi comms terminal`'s own command, and turns' terminal host, the script it execs.
TERMINAL_PROG = "moxi-comms-terminal"
TERMINAL_HOST = "moxi-turns-terminal-host"
#: The turns interface the terminal host's calls (`Session.put_in`, `Session.shown`) need.
TERMINAL_TURNS_INTERFACE = 12
#: How long the wrapper waits for the adapter's word, in seconds.
READY_WAIT_S = ACP_READY_WAIT_S
#: Layer one's file, in the session's runtime directory.
INSTRUCTIONS_NAME = "instructions.md"
#: The harness and the mode whose shell can't be shown to reach comms: a launch of
#: them that carries comms' tools is taught the tools only.
SANDBOXED_SHELL = ("antigravity", "auto")

log = logging.getLogger("comms.acp.wrapper")


class Refused(Exception):
    """The launch is refused before anything starts: `code` is its exit code."""

    def __init__(self, text: str, code: int = moxi_exit.USAGE):
        super().__init__(text)
        self.code = code


@dataclass(frozen=True)
class Host:
    """The turns host a launch runs behind: its console script (`script`), the name of
    the launch's directory and log (`kind`), the wrapper's own command (`prog`), and
    whether the tool's own command line follows the host's words after `--` (`tail`).
    A host with a tail is the terminal host: its session asks the daemon before each
    text it puts in."""

    script: str
    kind: str
    prog: str
    tail: bool = False


#: The two hosts: turns' ACP host, and its terminal host.
ACP = Host(HOST, "acp", PROG)
TERMINAL = Host(TERMINAL_HOST, "terminal", TERMINAL_PROG, tail=True)


@dataclass
class Launch(hosted_wrapper.HostedLaunch):
    """Everything one ACP or terminal launch needs, written down in one place."""

    #: The caller's own instructions text, joined after layer one; None for none.
    caller_instructions: str | None = None
    #: The host the launch runs behind.
    host: Host = ACP
    #: The tool's own command line, passed to the terminal host after `--` untouched.
    tail: list = dataclasses.field(default_factory=list)

    KIND = "acp"
    INSTRUCTIONS_NAME = INSTRUCTIONS_NAME

    def __post_init__(self) -> None:
        # The launch's directory and log are named for its host.
        self.KIND = self.host.kind
        super().__post_init__()

    @property
    def writes_layer_one(self) -> bool:
        """Claude Code sessions on the ACP host receive layer one through comms' turns
        listener; every other session receives it in the host's instructions file, unless
        the launch goes without it."""
        return super().writes_layer_one and (
            self.host.tail or self.agent.harness != "claude")

    def host_argv(self, host) -> list[str]:
        argv = [str(host), "--harness", self.agent.harness, "--cwd", self.cwd,
                *self.flags, *self.instructions_args]
        if self.host.tail:
            argv += ["--", *self.tail]
        return argv

    @property
    def shell_reach_off(self) -> bool:
        """Whether the session is taught comms' tools only: an Antigravity launch that
        asks for its `auto` mode and carries comms' tools. It goes by the mode the launch
        asks for; a mode picked later in the session isn't followed."""
        return (not self.host.tail and self.gives_tools
                and (self.agent.harness, self.options.get("mode")) == SANDBOXED_SHELL)

    def env(self, base=None) -> dict:
        """The host's environment: `base` with comms variables scrubbed, the identity
        and claim socket stamped, `MOXI_COMMS_SHELL_REACH=off` when the session is
        taught the tools only (`shell_reach_off`), `MOXI_COMMS_MESSAGE_FILE_DIR=cwd` when
        it carries no tools (`stamp_message_file_dir`), and no inherited lifeline."""
        from moxi import proc as moxi_proc

        env = self.agent.env(os.environ if base is None else base)
        env[CLAIM_SOCKET_ENV] = str(self.claim_socket)
        if self.shell_reach_off:
            env[SHELL_REACH_ENV] = SHELL_REACH_OFF
        self.stamp_message_file_dir(env)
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
    add_steering_flags(ap)
    add_comms_tools_flag(ap)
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
    ap.add_argument("--model", metavar="M",
                    help="the model the host asks the session for, as given")
    ap.add_argument("--effort", metavar="E",
                    help="the reasoning effort the host asks the session for, as given")
    ap.add_argument("--add-dir", action="append", default=[], metavar="D",
                    help="a further folder the host gives the session, as given; "
                         "repeatable")
    ap.add_argument("--off-posture", action="store_true",
                    help="passed to the host, which says what it allows")
    ap.add_argument("--agent-arg", action="append", default=[], metavar="WORD",
                    help="a word for the agent's own command line; repeatable")
    ap.add_argument("--dry-run", action="store_true",
                    help="prepare the session directory and print the launch line")
    return ap


def build_terminal_parser(prog: str = TERMINAL_PROG) -> argparse.ArgumentParser:
    """`moxi comms terminal`'s options. Its `parse_args` takes the words before `--`;
    `terminal_args` splits them off the tool's command line."""
    ap = argparse.ArgumentParser(
        prog=prog,
        usage=f"{prog} --harness H --name NAME [options] -- COMMAND...",
        description="start a tool in this terminal with a comms identity, through turns' "
                    "terminal host; the tool's own command line follows --",
    )
    ap.add_argument("--harness", required=True,
                    help="the tool's harness name, as turns' terminal host knows it "
                         "(e.g. grok)")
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
    add_steering_flags(ap)
    ap.add_argument("--cwd", help="working directory for the tool (default: here)")
    ap.add_argument("--instructions-file", metavar="F",
                    help="instructions file joined after comms layer one")
    ap.add_argument("--dry-run", action="store_true",
                    help="prepare the session directory and print the launch line")
    return ap


def terminal_args(argv, prog: str = TERMINAL_PROG):
    """`moxi comms terminal`'s words: the options before the first `--`, parsed, and
    everything after it, the tool's own command line, as `command`, untouched. No
    command after `--` is a usage error (exit 2)."""
    ap = build_terminal_parser(prog)
    words = list(argv)
    if "--" in words:
        at = words.index("--")
        head, command = words[:at], words[at + 1:]
    else:
        head, command = words, []
    args = ap.parse_args(head)
    if not command:
        ap.error("name the tool's command line after --")
    args.command = command
    return args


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


def _check_terminal(harness: str, mode: str | None) -> None:
    """Verify comms has an adapter kind for `harness` and turns offers the terminal
    host's calls (its interface `TERMINAL_TURNS_INTERFACE`). Which tools the host knows
    is the host's to say: it refuses the rest itself. Raises `Refused` before anything
    starts."""
    from moxi import modules

    if harness not in acp_mod.HARNESS_KINDS:
        raise Refused(f"comms has no adapter for {harness!r}, so it can't start it in "
                      "a terminal")
    found = modules.load("turns", interface=TERMINAL_TURNS_INTERFACE)
    if not found.ok:
        raise Refused("turns' terminal host needs turns' interface "
                      f"{TERMINAL_TURNS_INTERFACE}, and this turns doesn't offer it "
                      f"({found.reason}). Update moxi-turns, then launch again.",
                      code=moxi_exit.ERROR)


def _host_flags(args) -> list[str]:
    flags: list[str] = []
    if getattr(args, "resume", None) is not None:
        flags += ["--resume", args.resume]
    if getattr(args, "mode", None) is not None:
        flags += ["--mode", args.mode]
    if getattr(args, "keep_stricter", False):
        flags.append("--keep-stricter")
    if getattr(args, "needs_guards", False):
        flags.append("--needs-guards")
    if getattr(args, "model", None) is not None:
        flags += ["--model", args.model]
    if getattr(args, "effort", None) is not None:
        flags += ["--effort", args.effort]
    for added_dir in getattr(args, "add_dir", ()):
        flags += ["--add-dir", added_dir]
    if getattr(args, "off_posture", False):
        flags.append("--off-posture")
    # One word each, so that a word starting with a dash isn't read as an option.
    for word in getattr(args, "agent_arg", ()):
        flags.append(f"--agent-arg={word}")
    return flags


def plan(args, *, cwd: str | None = None, endpoint=None,
         check_profile=_check_profile, host: Host = ACP) -> Launch:
    """Validate `args` and build one `Launch` behind `host`. Raises `Refused` before
    anything starts. A terminal launch (`host` with a tail) takes `args.command` as the
    tool's command line and asks for no comms tools: `endpoint` is not asked."""
    from ..config import load

    if not NAME_RE.match(args.name):
        raise Refused(f"--name {args.name!r} is not a name. A comms identity is "
                      f"{NAME_RE.pattern} -- letters, digits, dot, underscore, hyphen. "
                      "The scope half goes in --scope or --global, never in the name.")
    if args.scope is not None and not NAME_RE.match(args.scope):
        raise Refused(f"--scope {args.scope!r} is not a scope")
    if args.project is not None and not NAME_RE.match(args.project):
        raise Refused(f"--project {args.project!r} is not a project key")
    mode = getattr(args, "mode", None)
    resume = getattr(args, "resume", None) or None
    check_profile(args.harness, mode)
    scope = GLOBAL if args.global_ or not args.scope else args.scope
    qualified = qualify(args.name, scope)
    takes = not args.no_policy_directors
    try:
        cfg = load()
        directors, policy = directors_mod.effective(
            args.director, cfg, own=qualified, use_policy=takes)
        steered_by = directors_mod.launch_steered_by(getattr(args, "steered_by", None))
        lead = lead_for(steered_by, getattr(args, "lead", None), directors, policy)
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
        resume=resume, steered_by=steered_by, lead=lead,
    )
    comms_path = own_comms() or BARE_COMMS
    tools_url, tools_why = (endpoint() if endpoint is not None and not host.tail
                            else (None, ""))
    comms_tools = bool(getattr(args, "comms_tools", False))
    if tools_url is not None and not comms_tools:
        from .shell_send import on_acp_host

        answer = on_acp_host()
    else:
        answer = None
    return Launch(
        tools_asked=comms_tools, shell_answer=answer,
        agent=agent, source="cli", cwd=work_dir, flags=_host_flags(args),
        options={"harness": args.harness, "mode": mode},
        window=False, comms_path=comms_path, tools_url=tools_url,
        tools_why=tools_why, resume=resume,
        caller_instructions=caller_text, caller_instructions_path=caller_path,
        start_text_off=leaves_start_text_out(os.environ),
        host=host, tail=list(getattr(args, "command", None) or ()) if host.tail else [],
    )


def render_instructions(item: Launch, roster_info, *, form: str | None) -> str:
    """Layer one for an ACP launch, followed by the caller's instructions when given."""
    layer = codex_mod.wrapper_layer_one(
        roster_info, item.comms_path, self_q=item.agent.qualified,
        directors=item.agent.directors,
        policy_directors=item.agent.policy_directors, form=form,
        path_class=item.comms_path_class)
    if item.caller_instructions:
        return f"{layer}\n\n{item.caller_instructions}"
    return layer


def acp_steers(harness: str) -> bool | None:
    """Whether turns' ACP host takes a message mid-turn for `harness`: it offers `steer`
    where the harness's ACP profile (`moxi_turns.acp_profile`) has `steer` or
    `steer_prompt` set. None for no profile, and for a turns whose profiles have neither
    field. It reads the profile, not `moxi_turns.adapter_capabilities`, which speaks of
    the harness's own host."""
    import moxi_turns

    find = getattr(moxi_turns, "acp_profile", None)
    profile = find(harness) if find is not None else None
    if profile is None or not (hasattr(profile, "steer")
                               or hasattr(profile, "steer_prompt")):
        return None
    return (getattr(profile, "steer", None) is not None
            or bool(getattr(profile, "steer_prompt", False)))


def print_plan(item: Launch, host_line: list[str], *, say=print) -> None:
    """Describe one ACP or terminal launch in the same lines the other hosted wrappers
    print."""
    agent = item.agent
    session_note = (f"resumes session {item.resume}" if item.resume is not None
                    else "a new session at this launch")
    if item.host.tail:
        session_note = f"in this terminal, {session_note}"
    plan_head(agent, SimpleNamespace(source=item.source), say,
              record=f"  {item.host.kind:<10} {agent.harness} ({session_note})",
              steers=lambda: False if item.host.tail else acp_steers(agent.harness))
    plan_comms(item.comms_path, say)
    if item.start_text_off:
        say(hosted_wrapper.START_TEXT_OFF_LINE)
    for line in item.tools_lines():
        say(line)
    if item.shell_reach_off:
        say(f"  shell      can't reach comms; the agent sends through comms' tools "
            f"({SHELL_REACH_ENV}={SHELL_REACH_OFF})")
    say(f"  claim      {item.claim_socket}")
    say(f"  adapter    log {item.log_path()}")
    if item.caller_instructions is not None:
        say(f"  instructions  caller file ({len(item.caller_instructions)} chars)")
    say("  launch     " + " ".join(host_line))


def adapter_spec(agent: AcpAgent, item: Launch, root_pid: int, root_started) -> dict:
    """What the Windows adapter needs, as JSON with no environment or secrets. A
    terminal launch's spec says so (`terminal`), and so does one that goes without comms'
    start text (`start_text_off`); any other launch's has no such key. The agent's
    `steered_by` and `lead` stand in it where the launch set them."""
    spec_agent = dataclasses.asdict(agent)
    spec_agent.pop("base_env", None)
    # Who may steer the agent travels only where the launch says it.
    for key in ("steered_by", "lead"):
        if spec_agent.get(key) is None:
            spec_agent.pop(key, None)
    spec = {
        "agent": spec_agent,
        "key": item.key,
        "comms_path": item.comms_path,
        "comms_path_class": item.comms_path_class,
        "writes_layer_one": item.writes_layer_one,
        "root": [root_pid, repr(root_started)],
    }
    if item.host.tail:
        spec["terminal"] = True
    if item.start_text_off:
        spec["start_text_off"] = True
    return spec


def agent_of_spec(spec: dict, env: dict) -> AcpAgent:
    """Rebuild `AcpAgent` from `adapter_spec` with the spawned process's environment. A
    spec without `steered_by` or `lead` reads as a launch that set neither."""
    data = dict(spec["agent"])
    data["base_env"] = dict(env)
    return AcpAgent(**data)


def launch_of(spec: dict, env: dict) -> Launch:
    """The launch `adapter_spec` wrote, as far as its adapter reads it."""
    agent = agent_of_spec(spec, env)
    return Launch(agent=agent, source="cli", cwd=agent.cwd, flags=[], options={},
                  window=False, comms_path=spec.get("comms_path"),
                  comms_path_class=spec.get("comms_path_class"),
                  key=spec["key"], resume=agent.resume,
                  host=TERMINAL if spec.get("terminal") else ACP,
                  start_text_off=bool(spec.get("start_text_off")))


def make_adapter(item: Launch, agent: AcpAgent, harness_pid: int, *, launched=None):
    """The launch's adapter: `AcpAdapter` behind the ACP host, `TerminalAdapter` behind
    the terminal host. Neither waits for a name another session holds: the bind's
    refusal ends the launch with 3 before its host starts."""
    if item.host.tail:
        from .terminal_session import TerminalAdapter

        return TerminalAdapter(
            agent, harness_pid=harness_pid, claim_socket=item.claim_socket,
            comms_path=item.comms_path, comms_path_class=item.comms_path_class,
            layer_one=item.writes_layer_one, launched=launched)
    return AcpAdapter(
        agent, harness_pid=harness_pid, claim_socket=item.claim_socket,
        comms_path=item.comms_path, comms_path_class=item.comms_path_class,
        layer_one=item.writes_layer_one, resume=item.resume, launched=launched,
        wait_when_held=False,
    )


def _adapter_process(item: Launch, agent: AcpAgent, env: dict, harness_pid: int,
                     handle, ready_fd: int, *, launched=None,
                     stdin_lifeline: bool = False) -> int:  # pragma: no cover - forked
    """The forked adapter: install stdio/log, bind through the launch's adapter
    (`make_adapter`), and serve. Its standard streams are its log, and it runs in a
    session of its own, so nothing it says reaches the person's terminal and a Ctrl-C
    typed there doesn't reach it; it ends when the host it watches ends."""
    hosted_wrapper.adapter_stdio(env, item.log_path(), stdin_lifeline=stdin_lifeline)
    tell = teller(ready_fd)

    def say(code: str, reason: str = "") -> bool:
        return tell(code, reason)

    adapter = make_adapter(item, agent, harness_pid, launched=launched)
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
    item = launch_of(spec, env)
    line = LaunchedLine(0)
    pid, started = int(spec["root"][0]), spec["root"][1]
    try:
        handle = Handle.open(pid, _started(started))
    except (OSError, ValueError) as exc:
        teller(ready_fd)(FAILED, f"its process could not be watched: {exc}")
        return moxi_exit.ERROR
    return _adapter_process(item, item.agent, env, pid, RootWatch(handle, line), ready_fd,
                            launched=line.launched, stdin_lifeline=True)


def _spawn_and_wait(item: Launch, agent: AcpAgent, host: str, argv: list[str],
                    env: dict, *, prog: str = PROG,
                    ready_wait_s: float = READY_WAIT_S,
                    after_bind=None) -> int:  # pragma: no cover - Windows
    """Windows: the wrapper stays as the session's root, starting the adapter and then
    the launch's host as its child."""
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
                [sys.executable, "-P", "-c", ADAPTER_CODE, json.dumps(spec)],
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
    """Prepare the session directory, bind the comms name through the launch's adapter,
    write layer one when needed, and start the launch's host (`host`, its script)."""
    item.write()
    env = item.env()
    stamp_tools(env, item.given_url)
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
    return _run(item, args, prog)


def terminal_main(argv=None, prog: str = TERMINAL_PROG) -> int:
    """`moxi comms terminal` (and `moxi-comms-terminal`). See the module's docstring."""
    args = terminal_args(sys.argv[1:] if argv is None else argv, prog)
    try:
        item = plan(args, check_profile=_check_terminal, host=TERMINAL)
    except Refused as exc:
        print(f"{prog}: {exc}", file=sys.stderr)
        return exc.code
    return _run(item, args, prog)


def _run(item: Launch, args, prog: str) -> int:
    """A planned launch: its dry run, or its start behind its host."""
    host = moxi_paths.script(item.host.script)
    host_str = str(host) if host is not None else item.host.script
    if args.dry_run:
        item.write()
        if item.writes_layer_one:
            env = item.env()
            stamp_tools(env, item.given_url, token=MINTED_AT_LAUNCH)
            item.write_instructions(
                render_instructions(item, None, form=layer_one_form(env)))
        print_plan(item, item.host_argv(host_str))
        return moxi_exit.OK
    if host is None:
        print(f"{prog}: {item.host.script} is not installed in this Moxi environment",
              file=sys.stderr)
        return moxi_exit.ERROR
    print_plan(item, item.host_argv(host_str))
    sys.stdout.flush()
    sys.stderr.flush()
    return start(item, host_str, prog=prog)


__all__ = [
    "ACP",
    "ACP_WRAPPER_FLAGS",
    "ADAPTER_CODE",
    "HOST",
    "Host",
    "INSTRUCTIONS_NAME",
    "Launch",
    "PROG",
    "READY_WAIT_S",
    "Refused",
    "SANDBOXED_SHELL",
    "TERMINAL",
    "TERMINAL_HOST",
    "TERMINAL_PROG",
    "TERMINAL_TURNS_INTERFACE",
    "acp_steers",
    "adapter_main",
    "adapter_spec",
    "agent_of_spec",
    "build_parser",
    "build_terminal_parser",
    "launch_of",
    "main",
    "make_adapter",
    "plan",
    "print_plan",
    "render_instructions",
    "start",
    "terminal_args",
    "terminal_main",
]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
