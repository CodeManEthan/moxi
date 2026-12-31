"""`moxi comms codex` (and `moxi-comms-codex`) -- the Codex wrapper: one command starts a
Codex session with a comms identity, through turns' Codex host.

    moxi comms codex --name NAME [--scope SCOPE | --global] [--director NAME]...
                     [--no-policy-directors] [--steered-by WHO] [--lead NAME]
                     [--model M] [--sandbox MODE | --permissions PROFILE]
                     [--option KEY=VALUE]... [--options-file F]
                     [--instructions-file F]
                     [--resume THREAD_ID] [--no-window] [--comms-tools] [--dry-run]
    moxi comms codex --name NAME [--scope SCOPE | --global] [--director NAME]...
                     [--no-policy-directors] [settings flags] --headless [--exit WHEN]...
                     (--brief TEXT | --brief-file F) [--dry-run]

    moxi-comms-codex IDENTITY [--config PATH] [--window] [--dry-run]

The settings flags are turns' Codex host grammar (`moxi-turns-codex-host`), so a launch
reads the same with or without comms. The second form is for an existing roster: it reads
the row IDENTITY names in the `[codex]` table of comms' config file (or of the file
`--config` names, checked whole) and turns the row into the same flags, so there is one
launch path. A roster launch runs with no window unless it asks for one.

`--instructions-file F`, in the `--name` form only, is the caller's own text for the
thread's developer instructions, the channel the host's `--instructions-file` fills. The
wrapper reads F when it plans the launch (a file that can't be read refuses it, exit 2)
and joins that text after layer one (step 5 below). A roster launch refuses the flag.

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
  2. keeps two facts apart: served, whether the daemon serves the tools, and given,
     whether this agent gets them: served, and `--comms-tools` passed or the agent's
     shell not shown to send under the settings as the host will run them, the network
     default included (`shell_send.answer`). Given, it mints the session's token and
     stamps it with the URL the daemon answered (`MOXI_COMMS_MCP_TOKEN`,
     `MOXI_COMMS_MCP_URL`) into the environment the adapter and the host get, so the
     host's launch additions carry comms' MCP server, and layer one names the tools.
     Served and not given, the agent sends from its shell and the plan says so. Not
     served, the session starts without them, and the wrapper says so. When the agent's
     shell can't reach comms, it stamps `MOXI_COMMS_SHELL_REACH=off`; where the tools
     are served, it stamps the comms command layer one names, `MOXI_COMMS_COMMAND`; and
     where the agent has neither the tools nor a shell shown to send, it stamps
     `MOXI_COMMS_MESSAGE_FILE_DIR=cwd`: its message files stay in its working folder;
  3. makes the session's runtime directory (0700), which holds layer one; the claim
     socket is beside it in comms' runtime directory (`paths.claim_socket`);
  4. forks the session's adapter (`codex.CodexAdapter`). The adapter binds the name with
     the daemon and listens on the claim socket, `MOXI_COMMS_CLAIM_SOCKET`, with this
     process as the claim's root, then says so. The wrapper waits for its word, at most
     `READY_WAIT` seconds, and says once that it is waiting when two seconds pass with no
     word. A bind that isn't answered in that time ends the launch with `TEMPFAIL` (75):
     the host never starts under a name the daemon hasn't bound, and the adapter, finding
     nobody waiting for its word, lets the name go;
  5. writes the thread's developer instructions to a 0600 file in that directory:
     layer one, then, after a blank line, the text of the caller's
     `--instructions-file F` when the launch names one, so a seat's text can't hide
     layer one. A launch that goes without comms' start text
     (`context.leaves_start_text_out`) gets no file of the wrapper's: its host is given
     F as it is, or no instructions file;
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
    access, unless the launch or its row sets it, off where comms' daemon serves the
    tools (the agent then sends through them; Codex's MCP client runs outside the
    shell's sandbox) and on where it doesn't (the agent's shell reaches the daemon socket
    only with it), and the directory the agent's own `comms` writes the record into added to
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
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from moxi import exit as moxi_exit
from moxi import files as moxi_files

from .. import directors as directors_mod
from ..claimhold import CLAIM_SOCKET_ENV
from ..config import ConfigError
from ..constants import CODEX_READY_WAIT_S
from ..context import BARE_COMMS, comms_command, leaves_start_text_out, own_script
from ..mcp.additions import SHELL_REACH_ENV, SHELL_REACH_OFF
from ..paths import claim_socket, codex_threads_dir, log_dir
from ..scoping import GLOBAL, NAME_RE, qualify
from . import codex_roster
from . import headless as headless_mod
from . import hosted_wrapper, roster_rows
from .cmdline import batch_refusal
from .harness import plan_comms, plan_head
from .hosted_wrapper import _open_log
from .session import (add_comms_tools_flag, add_steering_flags, harness_steers, lead_for,
                      stamp_command, stamp_tools, tools_endpoint, tools_off)
from .word import BOUND, FAILED, await_word, exit_of, teller, word_for

PROG = "moxi-comms-codex"
#: turns' Codex host, the console script the wrapper execs.
HOST = "moxi-turns-codex-host"
#: How long the wrapper waits for the adapter's word. A launch whose bind isn't answered
#: in this time ends with `moxi.exit.TEMPFAIL` and never starts the host.
READY_WAIT = CODEX_READY_WAIT_S
#: The option comms always sets: Codex's multi-agent mode off.
MULTI_AGENT_OFF = "agents.enabled=false"
#: The sandbox a launch gets when it names neither a sandbox nor a profile.
DEFAULT_SANDBOX = codex_roster.DEFAULT_SANDBOX
#: Layer one's file, in the session's runtime directory.
INSTRUCTIONS_NAME = "instructions.md"
#: A headless launch's brief, in the session's runtime directory.
BRIEF_NAME = "brief.md"

log = logging.getLogger("comms.codex.wrapper")
#: The logger of what the wrappers share, which names no harness.
_shared_log = logging.getLogger("comms.wrapper")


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
    launch comms' daemon serves the tools to, on for one it doesn't."""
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


def _thread_override_flags(sandbox, config, *, permissions=None) -> list[str]:
    flags: list[str] = []
    if sandbox:
        flags += ["--sandbox", sandbox]
    if permissions:
        flags += ["--permissions", permissions]
    for item in config:
        flags += ["--option", item]
    return flags


def preview_options(sandbox, config, *, served: bool, extra=()) -> dict:
    """The thread parameters a previewed launch runs with: its sandbox, its config
    overrides and its `extra` host flags, then what comms adds, with the network default
    `served` decides. Raises `Refused` for a flag the host refuses."""
    # These flags carry only thread options. The host parser requires an existing cwd,
    # and a launch's own directory may not exist yet.
    flags = ["--cwd", os.curdir, *_thread_override_flags(sandbox, config), *extra]
    asked = launch_args(flags)["options"]
    flags += comms_flags(asked, allow_network=not served)
    return launch_args(flags)["options"]


def preview_shell_reach_off(sandbox, config, *, carries_tools: bool) -> bool:
    """Whether the wrapper's network settings keep a previewed shell from reaching comms,
    the network default as for a launch comms' daemon serves the tools to when
    `carries_tools`."""
    return shell_reach_off(preview_options(sandbox, config, served=carries_tools))


# --------------------------------------------------------------------------- the launch

def sessions_dir(env=None) -> Path:
    """RUNTIME/comms/comms-sessions, which the Claude wrapper's sessions share."""
    return hosted_wrapper.sessions_dir(env)


@dataclass
class Launch(hosted_wrapper.HostedLaunch):
    """Everything one Codex launch needs, written down in one place."""

    write_root: object = None
    write_root_reason: str = ""
    #: The caller's own instructions, joined after layer one; None for none.
    caller_instructions: str | None = None

    KIND = "codex"
    INSTRUCTIONS_NAME = INSTRUCTIONS_NAME
    BRIEF_NAME = BRIEF_NAME

    @property
    def shell_reach_off(self) -> bool:
        """Whether the agent's shell can't reach comms (`shell_reach_off`)."""
        return shell_reach_off(self.options)

    def env(self, base=None) -> dict:
        """The host's environment: `base` (this process's) with comms' variables the
        launch didn't stamp scrubbed, the identity stamp and the claim socket over it,
        where comms' daemon serves the tools the comms command layer one names
        (`MOXI_COMMS_COMMAND`, with its class), by which usage's stop knows it,
        `MOXI_COMMS_SHELL_REACH=off` when the agent's shell can't reach comms, and no
        lifeline. `MOXI_COMMS_MESSAGE_FILE_DIR=cwd` when the agent keeps its words files in
        its working folder (`stamp_message_file_dir`). The tools' token and URL are stamped
        at the fork (`start`)."""
        from moxi import proc as moxi_proc

        env = self.agent.env(os.environ if base is None else base)
        env[CLAIM_SOCKET_ENV] = str(self.claim_socket)
        if self.tools_url is not None:
            stamp_command(env, self.comms_path, self.comms_path_class)
        if self.shell_reach_off:
            env[SHELL_REACH_ENV] = SHELL_REACH_OFF
        self.stamp_message_file_dir(env)
        env.pop(moxi_proc.LIFELINE_ENV, None)
        return env

def settings_flags(args) -> list[str]:
    """The `--name` form's settings flags, as given."""
    flags: list[str] = []
    if args.model:
        flags += ["--model", args.model]
    flags += _thread_override_flags(args.sandbox, args.option, permissions=args.permissions)
    if args.options_file:
        flags += ["--options-file", args.options_file]
    if args.resume is not None:
        flags += ["--resume", args.resume]
    return flags


def _named_agent(args, cwd: str) -> codex_roster.CodexAgent:
    """The `--name` form's identity as a row: the name, its scope, its directors, who may
    steer it and its lead."""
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
        steered_by = directors_mod.launch_steered_by(args.steered_by)
        lead = lead_for(steered_by, args.lead, directors, policy)
    except (ConfigError, directors_mod.BadDirector) as exc:
        raise Refused(str(exc)) from None
    return codex_roster.CodexAgent(
        qualified=qualified, name=args.name, scope=scope, cwd=cwd,
        thread_file=codex_threads_dir() / f"{qualified}.json", sandbox=None,
        directors=list(directors), policy_directors=list(policy),
        takes_policy_directors=takes, steered_by=steered_by, lead=lead)


def headless_plan(args) -> tuple:
    """A headless launch's (exit rule, brief) from `args`, or (None, None) for a launch
    with a person (`headless.launch_plan`). Raises `Refused` for the refusals the
    module's docstring names."""
    return hosted_wrapper.headless_plan(args, harness="codex", refused=Refused,
                                        state_noun="thread")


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
    caller_file = None
    if args.identity is not None:
        if args.name is not None:
            raise Refused("name the launch once: a roster IDENTITY or --name, not both")
        if args.resume is not None:
            raise Refused("--resume goes with --name: a roster launch starts a new thread")
        given = [flag for flag, value in (
            ("--scope", args.scope), ("--global", args.global_ or None),
            ("--director", args.director or None),
            ("--no-policy-directors", args.no_policy_directors or None),
            ("--steered-by", args.steered_by), ("--lead", args.lead),
            ("--model", args.model),
            ("--sandbox", args.sandbox), ("--permissions", args.permissions),
            ("--option", args.option or None), ("--options-file", args.options_file),
            ("--instructions-file", args.instructions_file),
            ("--no-window", args.no_window or None),
            ("--comms-tools", getattr(args, "comms_tools", False) or None))
            if value is not None]
        if given:
            raise Refused(f"{', '.join(given)}: a roster launch takes its identity and "
                          "settings from its row; pass --name for a launch with its own")
        try:
            roster = codex_roster.load(path=args.config)
            agent = roster.require(args.identity)
        except ConfigError as exc:
            raise Refused(str(exc)) from None
        agent.steered_by = directors_mod.launch_steered_by(agent.steered_by)
        agent.lead = roster_rows.row_lead(agent)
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
        caller_file = args.instructions_file
    asked = launch_args(["--cwd", cwd, *settings])["options"]
    write_root, reason = codex_roster.record_write_root(agent.env(), cwd)
    tools_url, tools_why = endpoint() if endpoint is not None else (None, "")
    # Served decides the default: a launch the daemon serves comms' tools to starts with
    # the network off, unless it names its own.
    flags = settings + comms_flags(asked, write_root, allow_network=tools_url is None)
    if not window:
        flags.append("--no-window")
    # The caller's file is read here, with the line, and never goes among the flags: the
    # host's line names one instructions file, the wrapper's own or the caller's.
    read = launch_args(["--cwd", cwd, *flags,
                        *([] if caller_file is None
                          else ["--instructions-file", caller_file])])
    choice = _codex_comms(agent)
    comms_tools = bool(getattr(args, "comms_tools", False))
    answer = None
    if tools_url is None or not comms_tools:
        # Given goes by the settings as the host will run them, that default included.
        from . import shell_send

        answer = shell_send.answer("codex", cwd=cwd, env=agent.env(), options=read["options"],
                                   command=None if choice is None else choice.command)
    return Launch(agent=agent, source=source, cwd=cwd, flags=flags,
                  tools_asked=comms_tools, shell_answer=answer,
                  options=read["options"], window=window, write_root=write_root,
                  write_root_reason=reason,
                  comms_path=None if choice is None else choice.command,
                  comms_path_class=None if choice is None else choice.path_class,
                  tools_url=tools_url,
                  tools_why=tools_why, resume=read["resume"], exit_rule=exit_rule,
                  brief=brief,
                  caller_instructions=None if caller_file is None else read["instructions"],
                  caller_instructions_path=None if caller_file is None
                  else os.path.abspath(caller_file),
                  start_text_off=leaves_start_text_out(os.environ))


def reach_note(launch: Launch, *, platform: str | None = None) -> str | None:
    """What a launch whose agent can't reach comms from its shell, and has no tools,
    costs, on `platform` (None: `sys.platform`); None otherwise."""
    from . import shell_send

    if launch.gives_tools:
        return None
    if launch.shell_reach_off:
        return ("this agent's shell can't reach the daemon socket (its sandbox has the "
                "network off) and it has no comms tools, so it cannot send or run `moxi "
                "comms reply`")
    if shell_send.codex_shell_kept_from_pipe(launch.options, platform):
        return (f"this agent's shell can't send ({shell_send.CODEX_WINDOWS_SANDBOX}) and "
                "it has no comms tools, so it cannot send or run `moxi comms reply`")
    return None


def print_plan(launch: Launch, host_line: list, out=None) -> None:
    out = out or sys.stdout

    def say(text):
        print(text, file=out)

    agent, options = launch.agent, launch.options
    thread = (f"resumes thread {launch.resume}" if launch.resume is not None
              else "a new thread at this launch")
    plan_head(agent, SimpleNamespace(source=launch.source), say,
              steers=lambda: harness_steers("codex"),
              record=f"  thread     {codex_threads_dir() / (agent.qualified + '.json')} "
                     f"({thread})")
    settings = (options.get("config") or {}).get("sandbox_workspace_write") or {}
    if options.get("permissions"):
        say(f"  sandbox    profile {options['permissions']} (approvals never by turns)")
    else:
        network = "on" if settings.get("network_access") else "OFF"
        say(f"  sandbox    {options.get('sandbox')} (network {network}, approvals never "
            "by turns)")
        if launch.shell_reach_off and launch.gives_tools:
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
    if launch.start_text_off:
        say(hosted_wrapper.START_TEXT_OFF_LINE)
    for line in launch.tools_lines():
        say(line)
    say(f"  claim      {launch.claim_socket}")
    say(f"  adapter    log {launch.log_path()}")
    if launch.caller_instructions is not None:
        whose = "layer one, then the caller's" if launch.writes_layer_one else "the caller's"
        say(f"  instructions  {whose} ({len(launch.caller_instructions)} chars)")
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
    add_steering_flags(ap)
    add_comms_tools_flag(ap)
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
    host.add_argument("--instructions-file", metavar="F",
                      help="a file whose text follows comms' own in the thread's "
                           "developer instructions (with --name)")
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
    if launch.comms_path is None and launch.writes_layer_one:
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


def _host_refusal(env=None) -> str | None:
    """turns' reason its Codex host can't start, or None beside an older turns."""
    import moxi_turns

    host_refusal = getattr(moxi_turns, "codex_host_refusal", None)
    return None if host_refusal is None else host_refusal(env)


def _cannot_start(host, launch: Launch) -> Refused | None:
    """Why the host can't start here, or None."""
    import moxi_turns

    reason = _host_refusal(launch.env())
    if reason is not None:
        return Refused(f"turns' Codex host can't start here: {reason}", moxi_exit.ERROR)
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
    env = launch.env()
    # comms' tools: minted and stamped before the adapter forks, so the adapter and the
    # host it execs (turns' one caller of the launch additions here) both see the pair.
    stamp_tools(env, launch.given_url)
    launch.write()
    if launch.headless:
        launch.write_brief()
    return hosted_wrapper.launch(
        launch, str(host), launch.host_argv(host), env,
        adapter_process=lambda harness_pid, handle, word_fd: _adapter_process(
            launch, env, harness_pid, handle, word_fd),
        who=launch.agent.qualified, prog=prog, ready_wait=ready_wait, exec_=exec_,
        after_bind=lambda: _write_layer_one(launch, env, roster),
        on_refused=lambda: _remove(launch),
        spawn_and_wait=lambda: spawn_and_wait(
            launch, host, env, prog=prog, ready_wait=ready_wait, roster=roster))


def instructions_text(layer_one: str, caller: str | None) -> str:
    """Layer one, then, after a blank line, the caller's instructions when there are any."""
    if not caller:
        return layer_one
    return f"{layer_one.rstrip()}\n\n{caller}"


def _write_layer_one(launch: Launch, env: dict, roster=None) -> None:
    """The host's one instructions file into the session's directory: layer one, then
    the caller's own (`instructions_text`). A launch carrying comms' tools gets layer
    one's tools form: the tools first, the CLI last as the fallback, or not at all when
    the shell can't reach comms. The director sentence keys on the launch's own directors,
    not the policy ones. Nothing for a launch that goes without comms' start text."""
    if not launch.writes_layer_one:
        return
    from ..context import layer_one_form
    from .codex import fetch_roster, wrapper_layer_one

    info = roster if roster is not None else fetch_roster()
    text = wrapper_layer_one(
        info, launch.comms_path, self_q=launch.agent.qualified,
        directors=launch.agent.directors,
        policy_directors=launch.agent.policy_directors, form=layer_one_form(env),
        path_class=launch.comms_path_class)
    launch.write_instructions(instructions_text(text, launch.caller_instructions))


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
            "resume": launch.resume, "start_text_off": launch.start_text_off,
            "caller_instructions_path": launch.caller_instructions_path,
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
                    resume=spec.get("resume"),
                    start_text_off=bool(spec.get("start_text_off")),
                    caller_instructions_path=spec.get("caller_instructions_path"))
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
        adapter = moxi_proc.spawn([sys.executable, "-P", "-c", ADAPTER_CODE, json.dumps(spec)],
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
            return _startup_failure(adapter, exc, say, harness="Codex")
        log.info("adapter for codex host pid %s is up (pid %d)", adapter.harness_pid,
                 os.getpid())
        wait_for_exit(handle, stopping)
        log.info("the codex session of %s has ended: %s", adapter.agent.qualified,
                 adapter.gone_reason or "its host exited")
        adapter.note_host_ended()
        return 0
    finally:
        adapter.stop()


def _startup_failure(adapter, exc: BaseException, say, *, harness: str) -> int:
    """Log an adapter startup failure with its cause and give that cause to the wrapper.
    `harness` is the name a person knows the adapter's harness by; the wrappers share
    this, so it logs under a logger that names none."""
    _shared_log.warning("the %s adapter for %s failed during startup: %s", harness,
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

    log_path = launch.log_path()
    hosted_wrapper.adapter_stdio(env, log_path, stdin_lifeline=stdin_lifeline)
    say = teller(word_fd)
    adapter = CodexAdapter(launch.agent, harness_pid=harness_pid,
                           claim_socket=launch.claim_socket, comms_path=launch.comms_path,
                           comms_path_class=launch.comms_path_class,
                           layer_one=launch.writes_layer_one,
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
           "headless_plan", "instructions_text", "launch_args", "launch_of", "launch_spec", "main", "option",
           "plan", "preview_options", "print_plan", "reach_note", "row_flags", "serve",
           "shell_reach_off", "spawn_and_wait", "start", "toml_key", "toml_value"]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
