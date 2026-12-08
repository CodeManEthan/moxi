"""`moxi comms codex` (and `moxi-comms-codex`) -- the Codex wrapper: one command starts a
Codex session with a comms identity, through turns' Codex host.

    moxi comms codex --name NAME [--scope SCOPE | --global] [--director NAME]...
                     [--no-policy-directors] [--model M] [--sandbox MODE | --permissions PROFILE]
                     [--option KEY=VALUE]... [--options-file F]
                     [--resume THREAD_ID] [--no-window] [--dry-run]
    moxi comms codex --name NAME [--scope SCOPE | --global] [--director NAME]...
                     [--no-policy-directors] [settings flags] --headless [--exit WHEN]...
                     (--brief TEXT | --brief-file F) [--dry-run]

    moxi-comms-codex IDENTITY [--config PATH] [--window] [--dry-run]

The settings flags are turns' Codex host grammar (`moxi-turns-codex-host`), so a launch
reads the same with or without comms. The second form is for an existing roster: it reads
the row IDENTITY names in the `[codex]` table of comms' config file (or of the file
`--config` names, checked whole) and turns the row into the same flags, so there is one
launch path. A roster launch runs with no window unless it asks for one.

**A headless launch** (`--headless`, the `--name` form only) runs with no window, as
`--no-window` does, hands the session its brief (`--brief TEXT`, or `--brief-file F`) as
its first turn, and ends by its exit rule (`--exit WHEN`, repeatable: `done`, `cold`,
`idle=<D>`, `after=<D>`; `done` when none is given; `headless.parse_exit`), by `moxi comms
exit-session`, or when its host or its adapter ends. The wrapper writes the brief to
`brief.md` (0600) in the session's runtime directory, and hands the host a lifeline whose
other end only the adapter holds (`moxi.proc.exec_env`), so the host ends when the
adapter does, by any death. A headless launch with `--window`, `--no-window`, `--resume`
or a roster IDENTITY is refused, and so are `--exit`, `--brief` and `--brief-file`
without `--headless`. A rule with `idle=` or `after=` and no `cold` gets one warning
line: mail sent once the session's cache is cold waits for the name's next holder.

A launch starts a new thread unless it is told to resume one. `--resume THREAD_ID`, in
the `--name` form only, goes to the host with the other settings, so the host resumes
that thread (`thread/resume`) instead of starting one, and the adapter reports the
launch as a resume of it, not as a new session. comms trusts the caller's id, as its
Claude wrapper trusts `--resume U`: it keeps no history of a name's threads to check it
against. A thread Codex can't resume fails in turns' host, loudly: a launch with its
window ends when the window gives up, and one run with `--no-window` keeps retrying while
the name stays bound, as a failed first start does. A roster launch always starts a new
thread.

What the wrapper does, in order:

  1. builds the host's line: `--cwd` (the current directory, or the row's), the settings
     flags, then what comms adds (below), and checks it whole with turns' own parser, so
     a flag the host would refuse refuses the launch before anything starts (exit 2).
     Before it adds comms' flags it asks the daemon whether it serves comms' tools, since
     the answer decides the network default;
  2. when the daemon serves the tools, mints the session's token and stamps it with the
     URL the daemon answered (`MOXI_COMMS_MCP_TOKEN`, `MOXI_COMMS_MCP_URL`) into the
     environment the adapter and the host get, so the host's launch additions carry
     comms' MCP server, and layer one names the tools. When it doesn't, the session
     starts without them, and the wrapper says so. When the agent's shell can't reach
     comms, it stamps `MOXI_COMMS_SHELL_REACH=off` beside them;
  3. makes the session's runtime directory (0700), which holds layer one; the claim
     socket is beside it in comms' runtime directory (`paths.claim_socket`);
  4. forks the session's adapter (`codex.CodexAdapter`). The adapter binds the name with
     the daemon and listens on the claim socket, `MOXI_COMMS_CLAIM_SOCKET`, with this
     process as the claim's root, then says so. The wrapper waits for its word, at most
     `READY_WAIT` seconds, and says once that it is waiting when two seconds pass with no
     word. A bind that isn't answered in that time ends the launch with `TEMPFAIL` (75):
     the host never starts under a name the daemon hasn't bound, and the adapter, finding
     nobody waiting for its word, lets the name go;
  5. writes layer one, the thread's developer instructions, to a 0600 file in that
     directory;
  6. execs `moxi-turns-codex-host` (found by `moxi.paths.script`, never on PATH) with
     the line and `--instructions-file`. The host keeps this process's pid, so it is the
     session's process in the terminal, and the adapter finds its session with
     `turns.wait_ready(harness_pid=<that pid>)`. A headless launch's host gets the lifeline's
     read end in `MOXI_LIFELINE_FD`.

On Windows, which has no fork and no pid-keeping exec, the wrapper stays for the session
as its root (`spawn_and_wait`): it starts the adapter holding a stdin lifeline and reads
its word from the adapter's stdout, then starts the host through its console-script
launcher in a kill-on-close job in the same console, names that launched process on the
adapter's stdin, and exits with the host's code. The adapter finds the host's endpoint
under the launcher (`codex.by_launcher`). A headless host holds a lifeline the wrapper
closes when the adapter ends.

The host is this path's one caller of turns' launch additions: the wrapper calls none,
and neither does a launcher that goes through it. The host also checks every load
answer of a thread that names a sandbox against the sandbox it asked for. The host's
environment is this process's, with the identity stamp and the claim socket over it and
comms' own variables a launch didn't stamp scrubbed first. A launch with a person gets no
lifeline, so it ends with its window, its endpoint or a signal; a headless one also ends
on its lifeline.

What comms adds to the host's settings, so the agent can use comms from its shell:

  * multi-agent off, `--option agents.enabled=false`, always: a comms identity is one
    agent among comms' agents, not the lead of a team of its own;
  * with no sandbox and no permission profile named, `--sandbox workspace-write`, a
    roster row's default;
  * on a sandbox (not a permission profile), the `workspace-write` settings: network
    access, unless the launch or its row sets it, off when the launch carries comms'
    tools (the agent sends through them; Codex's MCP client runs outside the shell's
    sandbox) and on when it doesn't (the agent's shell reaches the daemon socket only
    with it), and the directory the agent's own `comms` writes the record into added to
    the writable roots.

These give the thread parameters a roster row's `launch_options()` gives.

Exit codes are `moxi.exit`'s. A bad flag, a bad roster row or a config file that doesn't
load is `USAGE`; a name the daemon refuses (held, reserved, retired) is `REFUSED`, with
the daemon's words; a daemon that isn't running, or a bind it doesn't answer in
`READY_WAIT`, is `TEMPFAIL`; all of them before Codex starts. A host that can't start is `ERROR`. Once the host runs, its exit status is the
launch's.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shutil
import sys
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

from moxi import exit as moxi_exit
from moxi import files as moxi_files

from .. import directors as directors_mod
from ..claimhold import CLAIM_SOCKET_ENV
from ..config import ConfigError
from ..context import BARE_COMMS, comms_command, own_script
from ..mcp.additions import SHELL_REACH_ENV, SHELL_REACH_OFF, TOKEN_ENV
from ..paths import claim_socket, codex_threads_dir, log_dir
from ..scoping import GLOBAL, NAME_RE, qualify
from . import codex_roster
from . import headless as headless_mod
from .cmdline import batch_refusal
from .harness import plan_comms, plan_head
from .session import _open_log, stamp_tools, tools_endpoint, tools_off
from .word import BOUND, FAILED, await_word, exit_of, teller, word_for

PROG = "moxi-comms-codex"
#: turns' Codex host, the console script the wrapper execs.
HOST = "moxi-turns-codex-host"
#: How long the wrapper waits for the adapter's word. A launch whose bind isn't answered
#: in this time ends with `moxi.exit.TEMPFAIL` and never starts the host.
READY_WAIT = 15.0
#: The option comms always sets: Codex's multi-agent mode off.
MULTI_AGENT_OFF = "agents.enabled=false"
#: The sandbox a launch gets when it names neither a sandbox nor a profile.
DEFAULT_SANDBOX = codex_roster.DEFAULT_SANDBOX
#: Layer one's file, in the session's runtime directory.
INSTRUCTIONS_NAME = "instructions.md"
#: A headless launch's brief, in the session's runtime directory.
BRIEF_NAME = "brief.md"

log = logging.getLogger("comms.codex.wrapper")


class Refused(Exception):
    """The launch is refused before anything starts: `code` is its exit code."""

    def __init__(self, text: str, code: int = moxi_exit.USAGE):
        super().__init__(text)
        self.code = code


# --------------------------------------------------------------------------- the flags

_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")


def toml_key(part: str) -> str:
    """One part of a dotted key: bare when TOML allows it, else a quoted string."""
    return part if _BARE_KEY.fullmatch(part) else _toml_string(part)


def _toml_string(text: str) -> str:
    # A JSON string is a TOML basic string but for DEL, which TOML wants escaped.
    return json.dumps(text, ensure_ascii=False).replace("\x7f", "\\u007f")


def toml_value(value) -> str:
    """`value` written as a TOML value, the form `--option KEY=VALUE` reads."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return _toml_string(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(toml_value(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{toml_key(str(k))} = {toml_value(v)}"
                               for k, v in value.items()) + "}"
    raise ValueError(f"{value!r} has no TOML form")


def option(key: list, value) -> list[str]:
    """One `--option KEY=VALUE`, KEY a dotted key of `key`'s parts."""
    return ["--option", ".".join(toml_key(str(p)) for p in key) + "=" + toml_value(value)]


def row_flags(agent: codex_roster.CodexAgent) -> list[str]:
    """A roster row's settings as host flags: what `launch_options()` gives for the row,
    less the record's directory, which comms adds to every launch (`comms_flags`)."""
    flags: list[str] = []
    if agent.permissions:
        flags += ["--permissions", agent.permissions]
        if agent.profile:
            flags += option(["permissions", agent.permissions], dict(agent.profile))
    else:
        flags += ["--sandbox", agent.sandbox or DEFAULT_SANDBOX]
        flags += option(["sandbox_workspace_write", "writable_roots"],
                        [str(r) for r in agent.writable_roots])
        if agent.network_access is not None:
            # A row that names none leaves it to the launch (`comms_flags`).
            flags += option(["sandbox_workspace_write", "network_access"],
                            bool(agent.network_access))
    if agent.model:
        flags += ["--model", agent.model]
    return flags


def comms_flags(options: dict, added_root=None, *, allow_network: bool = True) -> list[str]:
    """What comms adds to a launch whose host flags give `options` (the thread
    parameters `turns.codex.launch_args` reads from them). See the module's docstring.
    `allow_network` is the network access a sandbox gets when the flags name none: off for a
    launch that carries comms' tools, on for one that doesn't."""
    flags: list[str] = []
    sandbox = options.get("sandbox")
    if sandbox is None and options.get("permissions") is None:
        sandbox = DEFAULT_SANDBOX
        flags += ["--sandbox", sandbox]
    if sandbox is not None:
        settings = (options.get("config") or {}).get("sandbox_workspace_write")
        settings = settings if isinstance(settings, dict) else {}
        if "network_access" not in settings:
            flags += option(["sandbox_workspace_write", "network_access"], bool(allow_network))
        roots = settings.get("writable_roots")
        roots = [str(r) for r in roots] if isinstance(roots, list) else []
        if added_root is not None:
            known = {os.path.realpath(r) for r in roots}
            if os.path.realpath(str(added_root)) not in known:
                flags += option(["sandbox_workspace_write", "writable_roots"],
                                [*roots, str(added_root)])
    return flags + ["--option", MULTI_AGENT_OFF]


def shell_reach_off(options: dict) -> bool:
    """Whether the agent's shell can't reach comms under the thread parameters
    `options`: a `read-only` sandbox, or `workspace-write` with network access off. Any
    other sandbox, and a permission profile (whose network the wrapper doesn't read),
    say nothing."""
    if options.get("permissions"):
        return False
    sandbox = options.get("sandbox")
    if sandbox == "read-only":
        return True
    if sandbox == "workspace-write":
        settings = (options.get("config") or {}).get("sandbox_workspace_write")
        settings = settings if isinstance(settings, dict) else {}
        return not settings.get("network_access")
    return False


def launch_args(argv) -> dict:
    """turns' reading of the host's flags (`turns.codex.launch_args`). Raises `Refused`
    for a flag the host refuses."""
    import moxi_turns

    try:
        return moxi_turns.codex.launch_args(argv)
    except ValueError as exc:
        raise Refused(f"the host refuses this launch's settings: {exc}") from None


# --------------------------------------------------------------------------- the launch

def sessions_dir(env=None) -> Path:
    """RUNTIME/comms/comms-sessions, which the Claude wrapper's sessions share."""
    from .session import sessions_dir as shared

    return shared(env)


@dataclass
class Launch:
    """Everything one Codex launch needs, written down in one place."""

    agent: codex_roster.CodexAgent
    #: Where the roster form's row came from, or "the command line".
    source: str
    cwd: str
    #: The host's flags after `--cwd`, comms' additions included, without
    #: `--instructions-file`.
    flags: list
    #: The thread parameters those flags give, as the host reads them.
    options: dict
    window: bool
    write_root: object = None
    write_root_reason: str = ""
    comms_path: str | None = None
    comms_path_class: str | None = None
    key: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    #: The URL comms' tools answer at, as the daemon said, or None when it serves none.
    tools_url: str | None = None
    #: Why the session gets no comms tools, when `tools_url` is None.
    tools_why: str = ""
    #: The thread the host resumes, as turns' parser read `--resume`, or None: the host
    #: starts a new thread.
    resume: str | None = None
    #: A headless launch's exit rule and brief; None for a launch with a person.
    exit_rule: headless_mod.ExitRule | None = None
    brief: str | None = None

    @property
    def headless(self) -> bool:
        return self.exit_rule is not None

    @property
    def dir(self) -> Path:
        return sessions_dir() / f"codex-{self.key}"

    @property
    def claim_socket(self) -> Path:
        """The adapter's claim socket, named for the session's directory."""
        return claim_socket(self.dir.name)

    @property
    def instructions(self) -> Path:
        return self.dir / INSTRUCTIONS_NAME

    @property
    def brief_path(self) -> Path:
        return self.dir / BRIEF_NAME

    def log_path(self) -> Path:
        """Where the session's adapter writes its log."""
        return log_dir() / f"codex-{self.key}.log"

    def host_argv(self, host) -> list[str]:
        return [str(host), "--cwd", self.cwd, *self.flags,
                "--instructions-file", str(self.instructions)]

    @property
    def shell_reach_off(self) -> bool:
        """Whether the agent's shell can't reach comms (`shell_reach_off`)."""
        return shell_reach_off(self.options)

    def env(self, base=None) -> dict:
        """The host's environment: `base` (this process's) with comms' variables the
        launch didn't stamp scrubbed, the identity stamp and the claim socket over it,
        `MOXI_COMMS_SHELL_REACH=off` when the agent's shell can't reach comms, and no
        lifeline. The tools' token and URL are stamped at the fork (`start`)."""
        from moxi import proc as moxi_proc

        env = self.agent.env(os.environ if base is None else base)
        env[CLAIM_SOCKET_ENV] = str(self.claim_socket)
        if self.shell_reach_off:
            env[SHELL_REACH_ENV] = SHELL_REACH_OFF
        env.pop(moxi_proc.LIFELINE_ENV, None)
        return env

    def write(self) -> Path:
        """Make the session's runtime directory (0700) and return it."""
        moxi_files.private_dir(self.dir.parent)
        moxi_files.private_dir(self.dir)
        return self.dir

    def write_instructions(self, text: str) -> Path:
        """Write layer one to its 0600 file in the session's directory."""
        moxi_files.atomic_write(self.instructions, text, mode=0o600)
        return self.instructions

    def write_brief(self) -> Path:
        """Write a headless launch's brief to its 0600 file in the session's directory."""
        moxi_files.atomic_write(self.brief_path, self.brief or "", mode=0o600)
        return self.brief_path


def settings_flags(args) -> list[str]:
    """The `--name` form's settings flags, as given."""
    flags: list[str] = []
    if args.model:
        flags += ["--model", args.model]
    if args.sandbox:
        flags += ["--sandbox", args.sandbox]
    if args.permissions:
        flags += ["--permissions", args.permissions]
    for item in args.option:
        flags += ["--option", item]
    if args.options_file:
        flags += ["--options-file", args.options_file]
    if args.resume is not None:
        flags += ["--resume", args.resume]
    return flags


def _named_agent(args, cwd: str) -> codex_roster.CodexAgent:
    """The `--name` form's identity as a row: the name, its scope and its directors."""
    from ..config import load

    if not NAME_RE.match(args.name):
        raise Refused(f"--name {args.name!r} is not a name. A comms identity is "
                      f"{NAME_RE.pattern} -- letters, digits, dot, underscore, hyphen. "
                      "The scope half goes in --scope or --global, never in the name.")
    if args.scope and args.global_:
        raise Refused("--scope and --global are one choice; name one")
    if args.scope is not None and not NAME_RE.match(args.scope):
        raise Refused(f"--scope {args.scope!r} is not a scope")
    scope = args.scope or GLOBAL
    qualified = qualify(args.name, scope)
    takes = not args.no_policy_directors
    try:
        cfg = load()            # a bad config file fails here, before Codex starts
        # The box's policy directors join the launch's own here, once (`effective`).
        directors, policy = directors_mod.effective(args.director, cfg, own=qualified,
                                                    use_policy=takes)
    except (ConfigError, directors_mod.BadDirector) as exc:
        raise Refused(str(exc)) from None
    return codex_roster.CodexAgent(
        qualified=qualified, name=args.name, scope=scope, cwd=cwd,
        thread_file=codex_threads_dir() / f"{qualified}.json", sandbox=None,
        directors=list(directors), policy_directors=list(policy),
        takes_policy_directors=takes)


def headless_plan(args) -> tuple:
    """A headless launch's (exit rule, brief) from `args`, or (None, None) for a launch
    with a person (`headless.launch_plan`). Raises `Refused` for the refusals the
    module's docstring names."""
    if args.headless:
        if args.identity is not None:
            raise Refused("--headless goes with --name: a roster launch is not headless")
        clash = [flag for flag, value in (("--window", args.window),
                                          ("--no-window", args.no_window),
                                          ("--resume", args.resume is not None)) if value]
        if clash:
            raise Refused(f"--headless runs no window and starts a new thread; drop "
                          f"{', '.join(clash)}")
    try:
        return headless_mod.launch_plan(headless=args.headless, exit_values=args.exit,
                                        brief=args.brief, brief_file=args.brief_file,
                                        harness="codex")
    except ValueError as exc:
        raise Refused(str(exc)) from None


def _codex_comms(agent, *, find_script=None, lookup=None):
    """This install's command classified by turns' Codex model-shell lookup."""
    path = own_script(find_script)
    if path is None:
        return None
    if lookup is None:
        import moxi_turns

        lookup = moxi_turns.codex_command_lookup
    result = lookup(agent.env())
    return comms_command(path, result.shell.kind, result.path)


def plan(args, *, cwd: str | None = None, endpoint=None) -> Launch:
    """The launch `args` asks for: its row, its host flags and their thread parameters.
    Raises `Refused`, with nothing started and nothing written.

    `endpoint()` answers whether the daemon serves comms' tools, `(url, why)` as
    `session.tools_endpoint` does; it is asked once the launch's own settings have
    passed, since its answer is the network default. None asks nothing and reads as no
    tools."""
    exit_rule, brief = headless_plan(args)
    if args.identity is not None:
        if args.name is not None:
            raise Refused("name the launch once: a roster IDENTITY or --name, not both")
        if args.resume is not None:
            raise Refused("--resume goes with --name: a roster launch starts a new thread")
        given = [flag for flag, value in (
            ("--scope", args.scope), ("--global", args.global_ or None),
            ("--director", args.director or None),
            ("--no-policy-directors", args.no_policy_directors or None),
            ("--model", args.model),
            ("--sandbox", args.sandbox), ("--permissions", args.permissions),
            ("--option", args.option or None), ("--options-file", args.options_file),
            ("--no-window", args.no_window or None)) if value is not None]
        if given:
            raise Refused(f"{', '.join(given)}: a roster launch takes its identity and "
                          "settings from its row; pass --name for a launch with its own")
        try:
            roster = codex_roster.load(path=args.config)
            agent = roster.require(args.identity)
        except ConfigError as exc:
            raise Refused(str(exc)) from None
        source, window, settings = roster.source, bool(args.window), row_flags(agent)
        cwd = str(agent.cwd)
    else:
        if args.name is None:
            raise Refused("pass --name <name>, or a roster IDENTITY. A claim is a name: "
                          "it is what the record shows and what `moxi comms send` speaks "
                          "as.")
        if args.config is not None:
            raise Refused("--config names a roster; it goes with a roster IDENTITY")
        cwd = os.getcwd() if cwd is None else cwd
        agent = _named_agent(args, cwd)
        source, window, settings = "the command line", \
            not (args.no_window or exit_rule is not None), settings_flags(args)
    asked = launch_args(["--cwd", cwd, *settings])["options"]
    write_root, reason = codex_roster.record_write_root(agent.env(), cwd)
    tools_url, tools_why = endpoint() if endpoint is not None else (None, "")
    # One fact, the stamped pair, decides the default: a launch that carries comms' tools
    # starts with the network off.
    flags = settings + comms_flags(asked, write_root, allow_network=tools_url is None)
    if not window:
        flags.append("--no-window")
    read = launch_args(["--cwd", cwd, *flags])
    choice = _codex_comms(agent)
    return Launch(agent=agent, source=source, cwd=cwd, flags=flags,
                  options=read["options"], window=window, write_root=write_root,
                  write_root_reason=reason,
                  comms_path=None if choice is None else choice.command,
                  comms_path_class=None if choice is None else choice.path_class,
                  tools_url=tools_url,
                  tools_why=tools_why, resume=read["resume"], exit_rule=exit_rule,
                  brief=brief)


def reach_note(launch: Launch) -> str | None:
    """What a launch whose agent can't reach comms from its shell, and has no tools,
    costs; None otherwise."""
    if launch.tools_url is not None or not launch.shell_reach_off:
        return None
    return ("this agent's shell can't reach the daemon socket (its sandbox has the "
            "network off) and it has no comms tools, so it cannot send or run `moxi "
            "comms reply`")


def print_plan(launch: Launch, host_line: list, out=None) -> None:
    out = out or sys.stdout

    def say(text):
        print(text, file=out)

    agent, options = launch.agent, launch.options
    thread = (f"resumes thread {launch.resume}" if launch.resume is not None
              else "a new thread at this launch")
    plan_head(agent, SimpleNamespace(source=launch.source), say,
              record=f"  thread     {codex_threads_dir() / (agent.qualified + '.json')} "
                     f"({thread})")
    settings = (options.get("config") or {}).get("sandbox_workspace_write") or {}
    if options.get("permissions"):
        say(f"  sandbox    profile {options['permissions']} (approvals never by turns)")
    else:
        network = "on" if settings.get("network_access") else "OFF"
        say(f"  sandbox    {options.get('sandbox')} (network {network}, approvals never "
            "by turns)")
        if launch.shell_reach_off and launch.tools_url is not None:
            say(f"  shell      can't reach comms; the agent sends through comms' tools "
                f"({SHELL_REACH_ENV}={SHELL_REACH_OFF})")
        if options.get("sandbox") == "workspace-write":
            for root in settings.get("writable_roots") or []:
                say(f"  writable   {root}")
            if launch.write_root is None:
                say(f"  writable   (nothing added: {launch.write_root_reason})")
    if options.get("model"):
        say(f"  model      {options['model']}")
    plan_comms(launch.comms_path, say)
    if launch.tools_url is not None:
        say(f"  tools      {launch.tools_url} (token in {TOKEN_ENV}, minted at launch)")
    say(f"  claim      {launch.claim_socket}")
    say(f"  adapter    log {launch.log_path()}")
    if launch.headless:
        say(f"  headless   no window; ends on {', '.join(launch.exit_rule.values)}, "
            "exit-session, or its host or adapter ending")
        say(f"  brief      {launch.brief_path} ({len(launch.brief)} chars, the first turn)")
    say("  launch     " + " ".join(host_line))


# --------------------------------------------------------------------------- main

def build_parser(prog: str = PROG) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog=prog, allow_abbrev=False,
        description="start a Codex session with a comms identity, through turns' Codex "
                    "host")
    ap.add_argument("identity", nargs="?",
                    help="a roster identity (e.g. planner@proj-a) whose row gives the "
                         "launch's settings, in place of --name and the settings flags")
    ap.add_argument("--name", help="claim this chosen (or standing) name")
    ap.add_argument("--scope", help="a project scope, only to keep apart two agents of one "
                                    "name in different projects (default: global)")
    ap.add_argument("--global", dest="global_", action="store_true")
    ap.add_argument("--director", action="append", default=[],
                    help="declare a director for THIS session (repeatable): messages "
                         "from that identity, verified, render as directives")
    ap.add_argument("--no-policy-directors", action="store_true",
                    help="take none of the box's policy directors ([policy] directors in "
                         "comms' config) for THIS session (with --name); --director still "
                         "declares")
    host = ap.add_argument_group("settings", "turns' Codex host's own flags")
    host.add_argument("--model", help="the model the thread runs")
    choice = host.add_mutually_exclusive_group()
    choice.add_argument("--sandbox", help="the sandbox mode")
    choice.add_argument("--permissions", metavar="PROFILE",
                        help="a named permission profile, in place of a sandbox mode")
    host.add_argument("--option", action="append", default=[], metavar="KEY=VALUE",
                      help="one Codex config override (KEY a TOML dotted key, VALUE TOML)")
    host.add_argument("--options-file", metavar="F",
                      help="a JSON object of thread parameters")
    host.add_argument("--resume", metavar="THREAD_ID",
                      help="resume this Codex thread instead of starting a new one "
                           "(with --name)")
    host.add_argument("--no-window", action="store_true",
                      help="run no Codex window in this terminal")
    nobody = ap.add_argument_group("a headless launch",
                                   "a session nobody sits in, ended by its exit rule")
    nobody.add_argument("--headless", action="store_true",
                        help="no window: the brief is the first turn, mail starts turns "
                             "while the cache is warm, and the session ends by --exit")
    nobody.add_argument("--exit", action="append", default=[], metavar="WHEN",
                        help="when the session ends (repeatable, the first to fire wins): "
                             "done, cold, idle=<D>, after=<D>, D like 90m or 2h "
                             "(default: done)")
    nobody.add_argument("--brief", metavar="TEXT", help="the session's first turn")
    nobody.add_argument("--brief-file", metavar="F",
                        help="a file whose text is the session's first turn")
    roster = ap.add_argument_group("a roster launch")
    roster.add_argument("--config", metavar="PATH",
                        help="a comms config file whose [codex] table is the roster, in "
                             "place of the box's config file's; checked whole")
    roster.add_argument("--window", action="store_true",
                        help="open the Codex window in this terminal")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the plan and the host's line; start nothing")
    return ap


def main(argv=None, prog: str = PROG) -> int:
    args = build_parser(prog).parse_args(argv)
    try:
        launch = plan(args, endpoint=tools_endpoint)
    except Refused as exc:
        print(f"{prog}: {exc}", file=sys.stderr)
        return exc.code
    from moxi import paths as moxi_paths

    try:
        host = moxi_paths.script(HOST)
    except FileNotFoundError:
        host = None
    print_plan(launch, launch.host_argv(host or HOST))
    if launch.comms_path is None:
        print(f"{prog}: this environment has no `moxi` script; layer one names a bare "
              f"`{BARE_COMMS}`, which the agent's PATH decides", file=sys.stderr)
    if launch.tools_url is None:
        print(f"{prog}: {tools_off(launch.tools_why)}", file=sys.stderr)
    note = reach_note(launch)
    if note is not None:
        print(f"{prog}: {note}", file=sys.stderr)
    if launch.headless and launch.exit_rule.cold_gap:
        print(f"{prog}: {headless_mod.COLD_GAP}", file=sys.stderr)
    if args.dry_run:
        return moxi_exit.OK
    refusal = _cannot_start(host, launch)
    if refusal is not None:
        print(f"{prog}: {refusal}", file=sys.stderr)
        return refusal.code
    sys.stdout.flush()
    sys.stderr.flush()
    return start(launch, host, prog=prog)   # pragma: no cover - replaces this process


def _cannot_start(host, launch: Launch) -> Refused | None:
    """Why the host can't start here, or None."""
    import moxi_turns

    if host is None:
        return Refused(f"turns' Codex host ({HOST}) is not installed in this environment",
                       moxi_exit.ERROR)
    if not moxi_turns.codex_host_available():
        return Refused("turns' Codex host can't start: moxi-turns needs its codex extra",
                       moxi_exit.ERROR)
    refusal = batch_refusal(str(host), enumerate(launch.host_argv(host)[1:], start=1))
    if refusal is not None:
        return Refused(refusal)
    if launch.window:
        from .terminal import in_terminal_foreground, terminal_fd

        if not in_terminal_foreground(terminal_fd()):
            return Refused("the Codex window needs the foreground of a terminal; run this "
                           "there, or pass --no-window")
    return None


# --------------------------------------------------------------------------- the fork

def start(launch: Launch, host, *, prog: str = PROG, ready_wait: float = READY_WAIT,
          exec_=os.execve, roster=None) -> int:
    """Fork the session's adapter, wait for its word, write layer one and exec the host.

    As the Claude wrapper does: this process reads its own start time first (it becomes
    the host at the exec, keeping its pid), the adapter takes its handle on this pid
    after the fork and checks it against that time (`claude_adapter.watch_root`), and
    the adapter is forked twice over, in a
    session of its own, so it is never the host's child. A refusal the adapter reports
    ends the launch here, with its exit code. No word in `ready_wait` ends it too, with
    `TEMPFAIL`, and the host never starts; the wrapper says once that it is waiting when
    the word hasn't come after `word.NOTICE_AFTER`. `roster` stands in for the daemon's
    roster in layer one. On Windows `spawn_and_wait` does it."""
    from moxi import proc as moxi_proc

    from .claude_adapter import watch_root

    env = launch.env()
    # comms' tools: minted and stamped before the adapter forks, so the adapter and the
    # host it execs (turns' one caller of the launch additions here) both see the pair.
    stamp_tools(env, launch.tools_url)
    launch.write()
    if launch.headless:
        launch.write_brief()
    if sys.platform == "win32":
        return spawn_and_wait(launch, host, env, prog=prog, ready_wait=ready_wait,
                              roster=roster)
    harness_pid = os.getpid()
    root = moxi_proc.identity(harness_pid)
    r, w = os.pipe()
    # A headless host's lifeline: the adapter keeps the write end (close-on-exec, so
    # nothing it starts holds it), the host the read end. The adapter's death closes it.
    life_r, life_w = os.pipe() if launch.headless else (None, None)
    child = os.fork()
    if child == 0:                                         # pragma: no cover - forked
        code = 70
        try:
            os.close(r)
            if life_r is not None:
                os.close(life_r)
            os.setsid()
            if os.fork() == 0:
                code = 70
                try:
                    handle = watch_root(root, w)
                    if handle is not None:
                        code = _adapter_process(launch, env, harness_pid, handle, w)
                finally:
                    os._exit(code)
            code = 0
        finally:
            os._exit(code)
    os.close(w)
    if life_w is not None:
        os.close(life_w)
    os.waitpid(child, 0)
    who = launch.agent.qualified
    word = await_word(r, ready_wait, notice=lambda: print(
        f"{prog}: waiting for the comms daemon to bind {who} (up to {ready_wait:g}s)",
        file=sys.stderr, flush=True))
    os.close(r)
    if word is None or word[0] != BOUND:
        if life_r is not None:
            os.close(life_r)
    if word is None:
        print(f"{prog}: {who} was not launched: the comms daemon did not answer in "
              f"{ready_wait:g}s; try again, or run moxi comms doctor (its log: "
              f"{launch.log_path()})", file=sys.stderr)
        return moxi_exit.TEMPFAIL
    if word[0] != BOUND:
        code, why = word
        print(f"{prog}: {launch.agent.qualified} was not launched: "
              f"{why or 'the adapter ended before it bound'} (its log: "
              f"{launch.log_path()})", file=sys.stderr)
        _remove(launch)
        return exit_of(code)
    _write_layer_one(launch, env, roster)
    argv = launch.host_argv(host)
    if life_r is not None:
        env = moxi_proc.exec_env(life_r, env)
    return exec_(str(host), argv, env)


def _write_layer_one(launch: Launch, env: dict, roster=None) -> None:
    """Layer one into the session's directory. A launch carrying comms' tools gets its
    tools form: the tools first, the CLI last as the fallback, or not at all when the
    shell can't reach comms. The director sentence keys on the launch's own directors,
    not the policy ones."""
    from ..context import layer_one_form
    from .codex import fetch_roster, layer_one_text

    info = roster if roster is not None else fetch_roster()
    declared = directors_mod.launch_declared(launch.agent.directors,
                                             launch.agent.policy_directors)
    launch.write_instructions(layer_one_text(info, launch.comms_path or BARE_COMMS,
                                             directors=declared,
                                             form=layer_one_form(env),
                                             path_class=launch.comms_path_class))


# ------------------------------------------------------------- Windows: spawn and wait

#: How the Windows wrapper starts the session's adapter: this interpreter, the spec as
#: its one argument (`adapter_main`).
ADAPTER_CODE = ("from moxi_comms.adapters.codex_wrapper import adapter_main; "
                "raise SystemExit(adapter_main())")


def launch_spec(launch: Launch) -> dict:
    """What the Windows adapter needs of `launch`, as JSON can carry it (`launch_of`)."""
    import dataclasses

    agent = dataclasses.asdict(launch.agent)
    agent["thread_file"] = None if launch.agent.thread_file is None \
        else str(launch.agent.thread_file)
    return {"agent": agent, "cwd": launch.cwd, "key": launch.key,
            "comms_path": launch.comms_path, "comms_path_class": launch.comms_path_class,
            "resume": launch.resume,
            "exit": list(launch.exit_rule.values) if launch.headless else None}


def launch_of(spec: dict) -> Launch:
    """The launch `launch_spec` wrote, as far as its adapter reads it; a headless one's
    brief from its file."""
    agent = dict(spec["agent"])
    if agent.get("thread_file") is not None:
        agent["thread_file"] = Path(agent["thread_file"])
    launch = Launch(agent=codex_roster.CodexAgent(**agent), source="", cwd=spec["cwd"],
                    flags=[], options={}, window=False, key=spec["key"],
                    comms_path=spec.get("comms_path"),
                    comms_path_class=spec.get("comms_path_class"),
                    resume=spec.get("resume"))
    if spec.get("exit") is not None:
        launch.exit_rule = headless_mod.parse_exit(spec["exit"], harness="codex")
        launch.brief = launch.brief_path.read_text(encoding="utf-8")
    return launch


def spawn_and_wait(launch: Launch, host, env: dict, *, prog: str = PROG,
                   ready_wait: float = READY_WAIT,
                   roster=None) -> int:                         # pragma: no cover - Windows
    """Windows: the wrapper stays for the session as its root, as the Claude wrapper's
    `session.spawn_and_wait` does. It starts the adapter holding a stdin lifeline, waits
    for its word on the adapter's stdout, writes layer one, then starts the host through
    its console-script launcher as a plain child in the same console in a kill-on-close
    job (`spawn(lifeline="watch")`), names that launched process on the adapter's stdin,
    waits for the host and exits with its code. A headless host holds a lifeline of its
    own (`lifeline="fd"`), which the wrapper closes when the adapter ends, so the host
    stops then too. Ctrl-C and Ctrl-Break are the host's: the wrapper's handlers do
    nothing."""
    import json
    import signal
    import subprocess
    import time

    from moxi import proc as moxi_proc

    from .session import _quiet

    for name in ("SIGINT", "SIGBREAK"):
        signal.signal(getattr(signal, name), _quiet)
    root = moxi_proc.identity(os.getpid())
    if root is None:
        print(f"{prog}: {launch.agent.qualified} was not launched: this process could "
              "not read its own start time", file=sys.stderr)
        _remove(launch)
        return moxi_exit.ERROR
    spec = {"launch": launch_spec(launch), "root": [root.pid, repr(root.started)]}
    log_path = launch.log_path()
    moxi_files.private_dir(log_path.parent)
    log_fd = _open_log(log_path)
    try:
        adapter = moxi_proc.spawn([sys.executable, "-c", ADAPTER_CODE, json.dumps(spec)],
                                  lifeline="stdin", stdout=subprocess.PIPE,
                                  stderr=log_fd, env=env)
    finally:
        os.close(log_fd)
    who = launch.agent.qualified
    word = await_word(adapter.stdout.fileno(), ready_wait, notice=lambda: print(
        f"{prog}: waiting for the comms daemon to bind {who} (up to {ready_wait:g}s)",
        file=sys.stderr, flush=True))
    adapter.stdout.close()
    if word is None or word[0] != BOUND:
        adapter.lifeline.close()
        if word is None:
            print(f"{prog}: {who} was not launched: the comms daemon did not answer in "
                  f"{ready_wait:g}s; try again, or run moxi comms doctor (its log: "
                  f"{log_path})", file=sys.stderr)
            return moxi_exit.TEMPFAIL
        code, why = word
        print(f"{prog}: {who} was not launched: "
              f"{why or 'the adapter ended before it bound'} (its log: {log_path})",
              file=sys.stderr)
        _remove(launch)
        return exit_of(code)
    _write_layer_one(launch, env, roster)
    try:
        launched = moxi_proc.spawn(launch.host_argv(host),
                                   lifeline="fd" if launch.headless else "watch", env=env)
    except OSError as exc:
        adapter.lifeline.close()
        print(f"{prog}: turns' Codex host could not be started: {exc}", file=sys.stderr)
        return moxi_exit.ERROR
    started = moxi_proc.identity(launched.pid)
    try:
        adapter.stdin.write(f"{launched.pid} "
                            f"{repr(started.started) if started else '-'}\n".encode())
        adapter.stdin.flush()
    except OSError:
        pass                                    # the adapter has ended; the host runs on
    try:
        if launch.headless:
            # The host ends when its adapter does, by any death.
            while launched.poll() is None:
                if adapter.poll() is not None:
                    launched.lifeline.close()
                    break
                time.sleep(0.2)
        return launched.wait()
    finally:
        launched.lifeline.close()
        adapter.lifeline.close()


def adapter_main(argv=None) -> int:                                 # pragma: no cover
    """Windows: the session's adapter, started by `spawn_and_wait` with its spec (the
    launch, the root's pid and start time) as its one argument. It leaves the console
    first, so no console event reaches it, takes its stdout off fd 1 to tell its word
    on, reads the launched process from its stdin, takes its handle on the root and
    serves."""
    import ctypes
    import json

    from moxi.proc import Handle

    from .session import LaunchedLine, RootWatch, _started

    spec = json.loads((argv if argv is not None else sys.argv[1:])[0])
    ctypes.WinDLL("kernel32").FreeConsole()
    ready_fd = os.dup(1)
    launch = launch_of(spec["launch"])
    line = LaunchedLine(0)
    pid, started = int(spec["root"][0]), spec["root"][1]
    try:
        handle = Handle.open(pid, _started(started))
    except (OSError, ValueError) as exc:
        teller(ready_fd)(FAILED, f"its process could not be watched: {exc}")
        return moxi_exit.ERROR
    return _adapter_process(launch, dict(os.environ), pid, RootWatch(handle, line),
                            ready_fd, launched=line.launched, stdin_lifeline=True)


class NobodyWaits(RuntimeError):
    """The wrapper stopped waiting for the adapter's word: no host will start."""


def serve(adapter, handle, *, say=None) -> int:
    """The adapter process's life: bind, say so, find the host's session and deliver
    until the session or the host ends. `say(code, reason)` gives the wrapper its word:
    `BOUND` once the bind has been answered and the claim socket listens, or why the
    bind failed. A host that ended before its session was ready ends the adapter
    quietly: the host said why on its own terminal.

    `handle` is a handle on the wrapper's own process, which becomes the host at its
    exec. A wrapper that gave up waiting has ended, so this adapter serves nobody: it
    ends without binding when the wrapper is gone before the bind starts, and when its
    `BOUND` can't be delivered (`say` returns False) it lets go of the name and ends
    with `moxi.exit.TEMPFAIL`, before it looks for a session or delivers anything. A
    `say` that returns nothing counts as delivered.

    A launch that carries comms' tools has the session's token in this process's
    environment: the adapter keeps its hash (the value leaves the environment) and
    registers it after every bind, the first before `BOUND` is said. The form of layer
    one the wrapper wrote is read first, while the token is still there to show it: the
    thread record hashes that form, and the reply reminder follows it."""
    from ..context import layer_one_form
    from .binding import ToolToken
    from .claude_adapter import ended, wait_for_exit
    from .codex import HostGone

    say = say or (lambda code, reason="": None)
    if ended(handle):
        log.info("the wrapper of %s ended before the bind; nothing to serve",
                 adapter.agent.qualified)
        return moxi_exit.TEMPFAIL

    def bound():
        if say(BOUND) is False:
            raise NobodyWaits(f"the wrapper of {adapter.agent.qualified} stopped waiting "
                              "before the bind was answered; letting the name go")

    if adapter.tool_token is None:
        adapter.layer_form = layer_one_form(os.environ)
        adapter.tool_token = ToolToken.from_env()
    stopping = adapter.exit_requested
    adapter.exit_hook = stopping.set
    adapter._on_bound = bound
    adapter._alive = lambda: not ended(handle)
    adapter.on_headless_end = lambda cause, waiting, why: headless_mod.end(
        handle, cause, waiting=waiting, why=why, say=log.info)
    try:
        try:
            adapter.start()
        except HostGone as exc:
            log.info("%s", exc)
            adapter.note_host_ended()
            return 0
        except NobodyWaits as exc:
            log.warning("%s", exc)
            return moxi_exit.TEMPFAIL
        except Exception as exc:                              # noqa: BLE001
            return _startup_failure(adapter, exc, say)
        log.info("adapter for codex host pid %s is up (pid %d)", adapter.harness_pid,
                 os.getpid())
        wait_for_exit(handle, stopping)
        log.info("the codex session of %s has ended: %s", adapter.agent.qualified,
                 adapter.gone_reason or "its host exited")
        adapter.note_host_ended()
        return 0
    finally:
        adapter.stop()


def _startup_failure(adapter, exc: BaseException, say) -> int:
    """Log an adapter startup failure with its cause and give that cause to the wrapper."""
    log.warning("the Codex adapter for %s failed during startup: %s",
                adapter.agent.qualified, exc)
    word = word_for(exc)
    say(word, str(exc))
    return exit_of(word)


def _adapter_process(launch: Launch, env: dict, harness_pid: int, handle,
                     word_fd: int, *, launched=None,
                     stdin_lifeline: bool = False) -> int:  # pragma: no cover - forked
    """The adapter process: the session's environment, standard streams to its log, then
    `serve` until the session has ended. `harness_pid` is the session's root.
    `launched()` names the host's launcher the wrapper started (Windows; None: the host
    is the root). With `stdin_lifeline` fd 0 is the wrapper's lifeline and is left as it
    is."""
    from .codex import CodexAdapter

    os.environ.clear()
    os.environ.update(env)
    log_path = launch.log_path()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    out = _open_log(log_path)
    if not stdin_lifeline:
        null = os.open(os.devnull, os.O_RDONLY)
        os.dup2(null, 0)
        os.close(null)
    os.dup2(out, 1)
    os.dup2(out, 2)
    os.close(out)
    sys.stdout = os.fdopen(1, "w", buffering=1)
    sys.stderr = os.fdopen(2, "w", buffering=1)
    logging.basicConfig(level="INFO", stream=sys.stderr, force=True,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    say = teller(word_fd)
    adapter = CodexAdapter(launch.agent, harness_pid=harness_pid,
                           claim_socket=launch.claim_socket, comms_path=launch.comms_path,
                           comms_path_class=launch.comms_path_class,
                           wait_when_held=False, resume=launch.resume,
                           brief=launch.brief, exit_rule=launch.exit_rule,
                           launched=launched)
    try:
        return serve(adapter, handle, say=say)
    finally:
        say(FAILED, "the adapter ended")
        _remove(launch)


def _remove(launch: Launch) -> None:
    """The session's runtime directory, and its claim socket if no adapter serves it."""
    from ..claimhold import remove_socket

    shutil.rmtree(launch.dir, ignore_errors=True)
    remove_socket(launch.claim_socket)


__all__ = ["ADAPTER_CODE", "BRIEF_NAME", "HOST", "Launch", "MULTI_AGENT_OFF", "NobodyWaits",
           "PROG", "READY_WAIT", "Refused", "adapter_main", "build_parser", "comms_flags",
           "headless_plan", "launch_args", "launch_of", "launch_spec", "main", "option",
           "plan", "print_plan", "reach_note", "row_flags", "serve", "shell_reach_off",
           "spawn_and_wait", "start", "toml_key", "toml_value"]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
