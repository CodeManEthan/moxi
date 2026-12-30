"""`moxi comms opencode` (and `moxi-comms-opencode`) -- the OpenCode wrapper: one command
starts an OpenCode session with a comms identity, through turns' OpenCode host.

    moxi comms opencode --name NAME [--scope SCOPE | --global] [--director NAME]...
                        [--no-policy-directors] [--steered-by WHO] [--lead NAME]
                        [--model M] [--agent A]
                        [--options-file F] [--instructions-file F]
                        [--instruction-file F]... [--auto-approve]
                        [--resume SESSION | --fork SESSION] [--no-window]
                        [--comms-tools] [--dry-run]
    moxi comms opencode --name NAME [...the same...] --headless [--exit WHEN]...
                        (--brief TEXT | --brief-file F) [--dry-run]
    moxi comms opencode IDENTITY [--config PATH] [--no-window] [--notice-hold-s S]
                        [--log-level L] [--dry-run]

The settings flags are turns' OpenCode host grammar (`moxi-turns-opencode-host`),
checked whole by turns' own parser before anything starts (exit 2 on a refusal). The
wrapper is the Codex wrapper (`codex_wrapper`) with OpenCode's host, and takes its six
steps in the same order: it builds and checks the host's line, stamps comms' tools where
the daemon serves them and the agent gets them (given: `--comms-tools`, or a shell
`shell_send.answer` doesn't show to send under the launch's options and the saved
settings), makes the session's runtime directory, forks the adapter
(`opencode_hosted.OpenCodeHostedAdapter`) and waits for its bind (`READY_WAIT`; no
answer is exit 75 and the host never starts), writes the instructions file, and execs
`moxi-turns-opencode-host` (found by `moxi.paths.script`), keeping its pid. On Windows
it spawns the host and waits for it as the session's root, as the Codex wrapper does.

Where it differs from the Codex wrapper:

  * **What comms adds to the host's line** is only `--instructions-file`: OpenCode has
    no sandbox, and subagents stay on. comms' tools reach the session through the
    host's own launch additions, from the token and URL stamped in its environment.
  * **Instructions.** The caller's `--instructions-file F` is taken, not refused: the
    wrapper writes one 0600 file in the session's runtime directory, layer one, a blank
    line, then F's text, so a seat's text can't hide layer one. Each repeatable
    `--instruction-file F` stays separate and follows that file on the host's line. A
    launch that goes without comms' start text (`context.leaves_start_text_out`) writes
    no file: the host is given F as it is, or no instructions file.
  * **`--resume SESSION` and `--fork SESSION`** pass to the host. A resume is reported
    as a resume of SESSION; a fork is a new session, the host's copy of SESSION.
  * **The window.** The `--name` form opens the host's window unless `--no-window` or
    `--headless`. The roster form opens it too, in this terminal, unless `--no-window`.
  * **The roster form** reads the row IDENTITY names in the `[opencode]` table of comms'
    config file (or of the file `--config` names). Its `cwd` is the host's, its
    directors the identity's, and its model is chosen at launch from the row's `model`
    list (`opencode_models.choose`): OpenCode refreshes its model list, the wrapper
    reads the free models offered, and the first of the row's that is offered, else a
    free OpenCode Zen model, goes to the host as `--model M` and as `small_model` in an
    options file the wrapper writes. Its notices are said, and held on screen
    `--notice-hold-s` seconds before a window opens. A model listing that fails ends
    the launch before the bind. On OpenCode 2, which gives no price before its server
    runs, a row with a model list is refused before the bind, in words that say what to
    do (`opencode_models.no_price_words`); a row with none launches. The `--name` form
    chooses no model.
  * **Where it can't run.** Where turns' OpenCode host can't start
    (`opencode_host_available()`: no `opencode` found), the launch is refused, exit 1,
    before the bind, on every system.

Exit codes are `moxi.exit`'s, as the Codex wrapper's: `USAGE` for a bad flag, row or
config file; `REFUSED` for a name the daemon refuses; `TEMPFAIL` for a daemon that isn't
running or a bind not answered in `READY_WAIT`; `ERROR` for a host that can't start or
a model listing that fails. Once the host runs, its exit status is the launch's.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

from moxi import exit as moxi_exit
from moxi import files as moxi_files

from .. import directors as directors_mod
from ..claimhold import CLAIM_SOCKET_ENV
from ..config import ConfigError
from ..constants import OPENCODE_READY_WAIT_S
from ..context import BARE_COMMS, comms_command, leaves_start_text_out, own_script
from ..scoping import GLOBAL, NAME_RE, qualify
from . import headless as headless_mod
from . import hosted_wrapper, opencode_models, opencode_roster, roster_rows
from .cmdline import batch_refusal
from .harness import plan_comms, plan_head
from .hosted_wrapper import _open_log
from .opencode_hosted import config_env
from .session import (add_comms_tools_flag, add_steering_flags, harness_steers, lead_for,
                      stamp_command, stamp_tools, tools_endpoint, tools_off)
from .word import BOUND, FAILED, await_word, exit_of, teller, word_for

PROG = "moxi-comms-opencode"
#: turns' OpenCode host, the console script the wrapper execs.
HOST = "moxi-turns-opencode-host"
#: How long the wrapper waits for the adapter's word. A launch whose bind isn't answered
#: in this time ends with `moxi.exit.TEMPFAIL` and never starts the host.
READY_WAIT = OPENCODE_READY_WAIT_S
#: How long a roster launch's notices stay on screen before its window opens.
NOTICE_HOLD_S = 5.0
#: The instructions file (layer one, then the caller's), in the session's directory.
INSTRUCTIONS_NAME = "instructions.md"
#: A headless launch's brief, in the session's runtime directory.
BRIEF_NAME = "brief.md"
#: A roster launch's options file (`small_model`), in the session's runtime directory.
OPTIONS_NAME = "options.json"

log = logging.getLogger("comms.opencode.wrapper")


class Refused(Exception):
    """The launch is refused before anything starts: `code` is its exit code."""

    def __init__(self, text: str, code: int = moxi_exit.USAGE):
        super().__init__(text)
        self.code = code


def launch_args(argv) -> dict:
    """turns' reading of the host's flags (`turns.opencode.launch_args`). Raises
    `Refused` for a flag the host refuses."""
    import moxi_turns

    try:
        return moxi_turns.opencode.launch_args(argv)
    except ValueError as exc:
        raise Refused(f"the host refuses this launch's settings: {exc}") from None


# --------------------------------------------------------------------------- the launch

@dataclass
class Launch(hosted_wrapper.HostedLaunch):
    """Everything one OpenCode launch needs, written down in one place."""

    #: The caller's own instructions, joined after layer one; None for none.
    caller_instructions: str | None = None
    #: Extra OpenCode instruction files, in the order the caller passed them.
    instruction_files: list[str] = field(default_factory=list)
    #: A roster launch's row models, from which `choose_model` picks.
    wanted: list = field(default_factory=list)
    #: The model a roster launch chose, written as `small_model` to its options file.
    small_model: str | None = None
    #: What the model choice said.
    notices: list = field(default_factory=list)
    log_level: str = "INFO"

    KIND = "opencode"
    INSTRUCTIONS_NAME = INSTRUCTIONS_NAME
    BRIEF_NAME = BRIEF_NAME

    @property
    def options_path(self) -> Path:
        return self.dir / OPTIONS_NAME

    def host_argv(self, host) -> list[str]:
        argv = super().host_argv(host)
        for path in self.instruction_files:
            argv += ["--instruction-file", path]
        if self.small_model:
            argv += ["--options-file", str(self.options_path)]
        return argv

    def env(self, base=None) -> dict:
        """The host's environment: `base` (this process's) with comms' variables the
        launch didn't stamp scrubbed, the identity stamp and the claim socket over it,
        where comms' daemon serves the tools the comms command layer one names
        (`MOXI_COMMS_COMMAND`, with its class), by which usage's stop knows it,
        `MOXI_COMMS_MESSAGE_FILE_DIR=cwd` when the agent keeps its words files in its
        working folder (`stamp_message_file_dir`), and no lifeline. The tools' token and
        URL are stamped at the fork (`start`)."""
        from moxi import proc as moxi_proc

        env = self.agent.env(os.environ if base is None else base)
        env[CLAIM_SOCKET_ENV] = str(self.claim_socket)
        if self.tools_url is not None:
            stamp_command(env, self.comms_path, self.comms_path_class)
        self.stamp_message_file_dir(env)
        env.pop(moxi_proc.LIFELINE_ENV, None)
        return env

    def write_options(self) -> Path:
        """A roster launch's options file: its chosen model as `small_model`."""
        moxi_files.atomic_write(self.options_path,
                                json.dumps({"small_model": self.small_model}), mode=0o600)
        return self.options_path


def settings_flags(args) -> list[str]:
    """The `--name` form's settings flags, as given, but `--instructions-file`, whose
    text the wrapper joins after layer one."""
    flags: list[str] = []
    if args.model:
        flags += ["--model", args.model]
    if args.agent:
        flags += ["--agent", args.agent]
    if args.options_file:
        flags += ["--options-file", args.options_file]
    if args.auto_approve:
        flags.append("--auto-approve")
    if args.resume is not None:
        flags += ["--resume", args.resume]
    if args.fork is not None:
        flags += ["--fork", args.fork]
    return flags


def _named_agent(args, cwd: str) -> opencode_roster.OpenCodeAgent:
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
        cfg = load()
        directors, policy = directors_mod.effective(args.director, cfg, own=qualified,
                                                    use_policy=takes)
        steered_by = directors_mod.launch_steered_by(args.steered_by)
        lead = lead_for(steered_by, args.lead, directors, policy)
    except (ConfigError, directors_mod.BadDirector) as exc:
        raise Refused(str(exc)) from None
    return opencode_roster.OpenCodeAgent(
        qualified=qualified, name=args.name, scope=scope, cwd=cwd,
        session_file=opencode_roster.session_path(qualified), models=[],
        directors=list(directors), policy_directors=list(policy),
        takes_policy_directors=takes, steered_by=steered_by, lead=lead)


def headless_plan(args) -> tuple:
    """A headless launch's (exit rule, brief) from `args`, or (None, None) for a launch
    with a person (`headless.launch_plan`)."""
    return hosted_wrapper.headless_plan(args, harness="opencode", refused=Refused,
                                        state_noun="session")


def _binary(env) -> str | None:
    """The `opencode` turns' host runs under `env` (`turns.opencode.resolve_binary`)."""
    import moxi_turns

    return moxi_turns.opencode.resolve_binary(env.get("PATH"))


def _opencode_comms(agent, *, find_script=None, lookup=None):
    """This install's command classified by turns' OpenCode shell lookup."""
    path = own_script(find_script)
    if path is None:
        return None
    import moxi_turns

    env = agent.env()
    binary = _binary(env)
    if binary is None:
        return None
    if lookup is None:
        lookup = moxi_turns.opencode_command_lookup
    version = moxi_turns.opencode.version_text(binary) or ""
    result = lookup(binary, version, env)
    return comms_command(path, result.shell.kind, result.path)


def plan(args, *, cwd: str | None = None, endpoint=None) -> Launch:
    """The launch `args` asks for: its row, its host flags and their options. Raises
    `Refused`, with nothing started and nothing written. `endpoint()` answers whether the
    daemon serves comms' tools, `(url, why)`, as in the Codex wrapper."""
    exit_rule, brief = headless_plan(args)
    caller_file = None
    if args.identity is not None:
        if args.name is not None:
            raise Refused("name the launch once: a roster IDENTITY or --name, not both")
        given = [flag for flag, value in (
            ("--scope", args.scope), ("--global", args.global_ or None),
            ("--director", args.director or None),
            ("--no-policy-directors", args.no_policy_directors or None),
            ("--steered-by", args.steered_by), ("--lead", args.lead),
            ("--model", args.model), ("--agent", args.agent),
            ("--options-file", args.options_file),
            ("--instructions-file", args.instructions_file),
            ("--instruction-file", args.instruction_file or None),
            ("--auto-approve", args.auto_approve or None),
            ("--resume", args.resume), ("--fork", args.fork),
            ("--comms-tools", getattr(args, "comms_tools", False) or None))
            if value is not None]
        if given:
            raise Refused(f"{', '.join(given)}: a roster launch takes its identity and "
                          "settings from its row; pass --name for a launch with its own")
        try:
            roster = opencode_roster.load(path=args.config)
            agent = roster.require(args.identity)
        except ConfigError as exc:
            raise Refused(str(exc)) from None
        agent.steered_by = directors_mod.launch_steered_by(agent.steered_by)
        agent.lead = roster_rows.row_lead(agent)
        source, window, settings = roster.source, not args.no_window, []
        cwd = str(agent.cwd)
        wanted = list(agent.models)
    else:
        if args.name is None:
            raise Refused("pass --name <name>, or a roster IDENTITY. A claim is a name: "
                          "it is what the record shows and what `moxi comms send` speaks "
                          "as.")
        given = [flag for flag, value in (
            ("--config", args.config), ("--notice-hold-s", args.notice_hold_s),
            ("--log-level", args.log_level)) if value is not None]
        if given:
            raise Refused(f"{', '.join(given)}: these go with a roster IDENTITY")
        cwd = os.getcwd() if cwd is None else cwd
        agent = _named_agent(args, cwd)
        source, window = "the command line", not (args.no_window or exit_rule is not None)
        settings, wanted = settings_flags(args), []
        caller_file = args.instructions_file
    flags = list(settings)
    if not window:
        flags.append("--no-window")
    asked = ["--cwd", cwd, *flags]
    if caller_file is not None:
        asked += ["--instructions-file", caller_file]
    for path in args.instruction_file:
        asked += ["--instruction-file", path]
    read = launch_args(asked)
    tools_url, tools_why = endpoint() if endpoint is not None else (None, "")
    choice = _opencode_comms(agent)
    comms_tools = bool(getattr(args, "comms_tools", False))
    answer = None
    if tools_url is None or not comms_tools:
        from . import shell_send

        answer = shell_send.answer("opencode", cwd=cwd, env=agent.env(),
                                   options=read["options"],
                                   command=None if choice is None else choice.command)
    return Launch(agent=agent, source=source, cwd=cwd, flags=flags,
                  tools_asked=comms_tools, shell_answer=answer,
                  options=read["options"], window=window,
                  comms_path=None if choice is None else choice.command,
                  comms_path_class=None if choice is None else choice.path_class,
                  tools_url=tools_url, tools_why=tools_why, resume=read["resume"],
                  exit_rule=exit_rule, brief=brief,
                  caller_instructions=read["instructions"],
                  caller_instructions_path=None if caller_file is None
                  else os.path.abspath(caller_file),
                  start_text_off=leaves_start_text_out(os.environ), wanted=wanted,
                  instruction_files=read["instruction_files"],
                  log_level=args.log_level or "INFO")


def choose_model(launch: Launch, *, say=None) -> None:
    """A roster launch's model (`opencode_models.choose`), in the row's directory under
    the config the host will run with; it goes on the host's line as `--model` and as
    `small_model` in the options file. Raises `Refused` (`ERROR`) when the listing
    fails."""
    import moxi_turns

    env = config_env(launch.env(), launch.options, None)
    binary = _binary(env)
    if binary is None:
        raise Refused("no opencode binary resolves", moxi_exit.ERROR)
    text = moxi_turns.opencode.version_text(binary)
    if moxi_turns.opencode.major_version(text) == 2:
        # No price can be read before the launch, and a plain `models` would start
        # OpenCode's background service: nothing more is run.
        raise Refused(f"{launch.agent.qualified} was not launched: "
                      + opencode_models.no_price_words(
                          moxi_turns.opencode.version_number(text)), moxi_exit.ERROR)
    try:
        model, notices = opencode_models.choose(launch.wanted, binary, env, launch.cwd)
    except opencode_models.ModelsUnread as exc:
        raise Refused(f"{launch.agent.qualified} was not launched: {exc}",
                      moxi_exit.ERROR) from None
    launch.notices = notices
    if model:
        launch.flags = opencode_roster.row_flags(model) + launch.flags
        launch.small_model = model
    for text in notices:
        if say is not None:
            say(text)


def print_plan(launch: Launch, host_line: list, out=None) -> None:
    out = out or sys.stdout

    def say(text):
        print(text, file=out)

    agent, options = launch.agent, launch.options
    if launch.resume is not None:
        session = f"resumes session {launch.resume}"
    elif "--fork" in launch.flags:
        session = f"a fork of session {launch.flags[launch.flags.index('--fork') + 1]}"
    else:
        session = "a new session at this launch"
    plan_head(agent, SimpleNamespace(source=launch.source), say,
              steers=lambda: harness_steers("opencode"),
              record=f"  session    {agent.session_file} ({session})")
    if launch.wanted:
        say(f"  model      {', then '.join(launch.wanted)} (the first offered free, "
            "chosen at launch from OpenCode's refreshed model list)")
    elif options.get("model"):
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
        description="start an OpenCode session with a comms identity, through turns' "
                    "OpenCode host")
    ap.set_defaults(window=False)
    ap.add_argument("identity", nargs="?",
                    help="a roster identity (e.g. coder@proj-a) whose row gives the "
                         "launch's settings, in place of --name and the settings flags")
    ap.add_argument("--name", help="claim this chosen (or standing) name")
    ap.add_argument("--scope", help="a project scope, only to keep apart two agents of one "
                                    "name in different projects (default: global)")
    ap.add_argument("--global", dest="global_", action="store_true")
    ap.add_argument("--director", action="append", default=[],
                    help="declare a director for THIS session (repeatable): messages "
                         "from that identity, verified, render as directives")
    ap.add_argument("--no-policy-directors", action="store_true",
                    help="take none of the box's policy directors for THIS session")
    add_steering_flags(ap)
    add_comms_tools_flag(ap)
    host = ap.add_argument_group("settings", "turns' OpenCode host's own flags")
    host.add_argument("--model", help="the model, as provider/model")
    host.add_argument("--agent", help="the session's default agent")
    host.add_argument("--options-file", metavar="F", help="a JSON object of OpenCode config")
    host.add_argument("--instructions-file", metavar="F",
                      help="instructions joined after comms' own")
    host.add_argument("--instruction-file", action="append", default=[], metavar="F",
                      help="an extra OpenCode instruction file")
    host.add_argument("--auto-approve", action="store_true",
                      help="with no window, answer every permission ask once")
    session = host.add_mutually_exclusive_group()
    session.add_argument("--resume", metavar="SESSION",
                         help="load this session instead of creating one")
    session.add_argument("--fork", metavar="SESSION",
                         help="fork this session into a new one")
    host.add_argument("--no-window", action="store_true",
                      help="run no OpenCode window in this terminal")
    nobody = ap.add_argument_group("a headless launch",
                                   "a session nobody sits in, ended by its exit rule")
    nobody.add_argument("--headless", action="store_true",
                        help="no window: the brief is the first turn, mail starts turns "
                             "while the cache is warm, and the session ends by --exit")
    nobody.add_argument("--exit", action="append", default=[], metavar="WHEN",
                        help="when the session ends (repeatable, the first to fire wins): "
                             "done, cold, idle=<D>, after=<D> (default: done)")
    nobody.add_argument("--brief", metavar="TEXT", help="the session's first turn")
    nobody.add_argument("--brief-file", metavar="F",
                        help="a file whose text is the session's first turn")
    roster = ap.add_argument_group("a roster launch")
    roster.add_argument("--config", metavar="PATH",
                        help="a comms config file whose [opencode] table is the roster, "
                             "in place of the box's config file's; checked whole")
    roster.add_argument("--notice-hold-s", type=float, metavar="SECONDS",
                        help="how long the launch's notices stay on screen before the "
                             f"window opens (default {NOTICE_HOLD_S:g})")
    roster.add_argument("--log-level", help="the adapter's log level (default INFO)")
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
    if launch.headless and launch.exit_rule.cold_gap:
        print(f"{prog}: {headless_mod.COLD_GAP}", file=sys.stderr)
    if args.dry_run:
        return moxi_exit.OK
    refusal = _cannot_start(host, launch)
    if refusal is None and launch.wanted:
        try:
            choose_model(launch, say=lambda text: print(
                f"{prog}: {launch.agent.qualified}: {text}", file=sys.stderr, flush=True))
        except Refused as exc:
            refusal = exc
    if refusal is not None:
        print(f"{prog}: {refusal}", file=sys.stderr)
        return refusal.code
    if launch.notices and launch.window:
        hold = NOTICE_HOLD_S if args.notice_hold_s is None else args.notice_hold_s
        if hold > 0:
            import time

            print(f"{prog}: the window opens in {hold:g}s", file=sys.stderr, flush=True)
            time.sleep(hold)
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        return start(launch, host, prog=prog)  # pragma: no cover - replaces this process
    except Refused as exc:
        print(f"{prog}: {exc}", file=sys.stderr)
        return exc.code


def _cannot_start(host, launch: Launch) -> Refused | None:
    """Why the host can't start here, or None."""
    import moxi_turns

    if host is None:
        return Refused(f"turns' OpenCode host ({HOST}) is not installed in this "
                       "environment", moxi_exit.ERROR)
    if not moxi_turns.opencode_host_available():
        return Refused("turns' OpenCode host can't start: no opencode binary is on PATH "
                       "or in OpenCode's installer directory", moxi_exit.ERROR)
    if launch.window:
        from .terminal import in_terminal_foreground, terminal_fd

        if not in_terminal_foreground(terminal_fd()):
            return Refused("the OpenCode window needs the foreground of a terminal; run "
                           "this there, or pass --no-window")
    return None


# --------------------------------------------------------------------------- the fork

def _write_files(launch: Launch) -> None:
    """The session's runtime directory, and what goes in it before the adapter starts:
    a headless launch's brief and a roster launch's options file."""
    launch.write()
    if launch.headless:
        launch.write_brief()
    if launch.small_model:
        launch.write_options()


def _prepare_host_line(host, launch: Launch) -> None:
    """Check the final host line's batch-file spelling and read its options before the
    adapter starts. The instructions file, when the host is given one, is checked with the
    whole line after bind, when it exists."""
    line = launch.host_argv(host)
    refusal = batch_refusal(str(host), enumerate(line[1:], start=1))
    if refusal is not None:
        raise Refused(refusal)
    without_instructions = line[1:]
    if launch.host_instructions is not None:
        at = without_instructions.index("--instructions-file")
        del without_instructions[at:at + 2]
    read = launch_args(without_instructions)
    launch.options = read["options"]


def _write_instructions_and_check(launch: Launch, host, env: dict, roster=None) -> None:
    """Write the instructions after bind, then have turns read the exact line the host
    will receive before that host starts."""
    _write_instructions(launch, env, roster)
    try:
        read = launch_args(launch.host_argv(host)[1:])
    except Refused:
        _remove(launch)
        raise
    if read["options"] != launch.options:                  # pragma: no cover - contract
        _remove(launch)
        raise Refused("the host read different options from its checked line")


def start(launch: Launch, host, *, prog: str = PROG, ready_wait: float = READY_WAIT,
          exec_=os.execve, roster=None) -> int:
    """Fork the session's adapter, wait for its word, write the instructions and exec
    the host, as the Codex wrapper's `start` does; on Windows `spawn_and_wait` does it.
    `roster` stands in for the daemon's roster in layer one."""
    env = launch.env()
    stamp_tools(env, launch.given_url)
    _write_files(launch)
    try:
        _prepare_host_line(host, launch)
    except Refused:
        _remove(launch)
        raise
    return hosted_wrapper.launch(
        launch, str(host), launch.host_argv(host), env,
        adapter_process=lambda harness_pid, handle, word_fd: _adapter_process(
            launch, env, harness_pid, handle, word_fd),
        who=launch.agent.qualified, prog=prog, ready_wait=ready_wait, exec_=exec_,
        after_bind=lambda: _write_instructions_and_check(launch, host, env, roster),
        on_refused=lambda: _remove(launch),
        spawn_and_wait=lambda: spawn_and_wait(
            launch, host, env, prog=prog, ready_wait=ready_wait, roster=roster))


def instructions_text(layer_one: str, caller: str | None) -> str:
    """Layer one, then, after a blank line, the caller's instructions when there are any."""
    if not caller:
        return layer_one
    return f"{layer_one.rstrip()}\n\n{caller}"


def _write_instructions(launch: Launch, env: dict, roster=None) -> None:
    """The host's one instructions file: layer one in the form the launch's tools give,
    then the caller's own. The director sentence keys on the launch's own directors.
    Nothing for a launch that goes without comms' start text."""
    if not launch.writes_layer_one:
        return
    from ..context import layer_one_form
    from .codex import fetch_roster, wrapper_layer_one

    info = roster if roster is not None else fetch_roster()
    text = wrapper_layer_one(info, launch.comms_path, self_q=launch.agent.qualified,
                             directors=launch.agent.directors,
                             policy_directors=launch.agent.policy_directors,
                             form=layer_one_form(env), path_class=launch.comms_path_class)
    launch.write_instructions(instructions_text(text, launch.caller_instructions))


# ------------------------------------------------------------- Windows: spawn and wait

#: How the Windows wrapper starts the session's adapter: this interpreter, the spec as
#: its one argument (`adapter_main`).
ADAPTER_CODE = ("from moxi_comms.adapters.opencode_wrapper import adapter_main; "
                "raise SystemExit(adapter_main())")


def launch_spec(launch: Launch) -> dict:
    """What the Windows adapter needs of `launch`, as JSON can carry it (`launch_of`)."""
    import dataclasses

    agent = dataclasses.asdict(launch.agent)
    agent["session_file"] = None if launch.agent.session_file is None \
        else str(launch.agent.session_file)
    return {"agent": agent, "cwd": launch.cwd, "key": launch.key,
            "comms_path": launch.comms_path, "comms_path_class": launch.comms_path_class,
            "resume": launch.resume, "options": launch.options,
            "small_model": launch.small_model, "notices": launch.notices,
            "log_level": launch.log_level, "start_text_off": launch.start_text_off,
            "caller_instructions_path": launch.caller_instructions_path,
            "exit": list(launch.exit_rule.values) if launch.headless else None}


def launch_of(spec: dict) -> Launch:
    """The launch `launch_spec` wrote, as far as its adapter reads it; a headless one's
    brief from its file."""
    agent = dict(spec["agent"])
    if agent.get("session_file") is not None:
        agent["session_file"] = Path(agent["session_file"])
    launch = Launch(agent=opencode_roster.OpenCodeAgent(**agent), source="",
                    cwd=spec["cwd"], flags=[], options=dict(spec.get("options") or {}),
                    window=False, key=spec["key"], comms_path=spec.get("comms_path"),
                    comms_path_class=spec.get("comms_path_class"),
                    resume=spec.get("resume"), small_model=spec.get("small_model"),
                    notices=list(spec.get("notices") or []),
                    log_level=spec.get("log_level") or "INFO",
                    start_text_off=bool(spec.get("start_text_off")),
                    caller_instructions_path=spec.get("caller_instructions_path"))
    if spec.get("exit") is not None:
        launch.exit_rule = headless_mod.parse_exit(spec["exit"], harness="opencode")
        launch.brief = launch.brief_path.read_text(encoding="utf-8")
    return launch


def spawn_and_wait(launch: Launch, host, env: dict, *, prog: str = PROG,
                   ready_wait: float = READY_WAIT,
                   roster=None) -> int:                         # pragma: no cover - Windows
    """Windows: the wrapper stays for the session as its root, as the Codex wrapper's
    `spawn_and_wait` does: the adapter holding a stdin lifeline, its word on its stdout,
    the instructions, then the host through its console-script launcher in a
    kill-on-close job in the same console, named on the adapter's stdin; the wrapper
    exits with the host's code. A headless host holds a lifeline the wrapper closes when
    the adapter ends."""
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
    try:
        _write_instructions_and_check(launch, host, env, roster)
    except Refused:
        adapter.lifeline.close()
        raise
    try:
        launched = moxi_proc.spawn(launch.host_argv(host),
                                   lifeline="fd" if launch.headless else "watch", env=env)
    except OSError as exc:
        adapter.lifeline.close()
        print(f"{prog}: turns' OpenCode host could not be started: {exc}", file=sys.stderr)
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
    """Windows: the session's adapter, started by `spawn_and_wait` with its spec as its
    one argument, as the Codex wrapper's `adapter_main` is."""
    import ctypes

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
    """The adapter process's life, as the Codex wrapper's `serve`: bind, say so, find the
    host's session and deliver until the session or the host ends. A wrapper that gave
    up waiting is served by nobody: the adapter lets the name go and ends with
    `moxi.exit.TEMPFAIL`."""
    from ..context import layer_one_form
    from .binding import ToolToken
    from .claude_adapter import ended, wait_for_exit
    from .hosted import HostGone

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
            log.warning("the OpenCode adapter for %s failed during startup: %s",
                        adapter.agent.qualified, exc)
            word = word_for(exc)
            say(word, str(exc))
            return exit_of(word)
        log.info("adapter for opencode host pid %s is up (pid %d)", adapter.harness_pid,
                 os.getpid())
        wait_for_exit(handle, stopping)
        log.info("the opencode session of %s has ended: %s", adapter.agent.qualified,
                 adapter.gone_reason or "its host exited")
        adapter.note_host_ended()
        return 0
    finally:
        adapter.stop()


def _adapter_process(launch: Launch, env: dict, harness_pid: int, handle,
                     word_fd: int, *, launched=None,
                     stdin_lifeline: bool = False) -> int:  # pragma: no cover - forked
    """The adapter process: the session's environment, standard streams to its log, then
    `serve` until the session has ended."""
    from .opencode_hosted import OpenCodeHostedAdapter

    hosted_wrapper.adapter_stdio(env, launch.log_path(), stdin_lifeline=stdin_lifeline)
    logging.getLogger().setLevel(launch.log_level.upper())
    say = teller(word_fd)
    adapter = OpenCodeHostedAdapter(
        launch.agent, harness_pid=harness_pid, claim_socket=launch.claim_socket,
        comms_path=launch.comms_path or BARE_COMMS, comms_path_class=launch.comms_path_class,
        layer_one=launch.writes_layer_one, wait_when_held=False, resume=launch.resume,
        brief=launch.brief,
        exit_rule=launch.exit_rule, launched=launched, options=launch.options,
        instructions=launch.host_instructions, model=launch.small_model,
        notices=launch.notices)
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


__all__ = [
    "ADAPTER_CODE",
    "BRIEF_NAME",
    "HOST",
    "INSTRUCTIONS_NAME",
    "Launch",
    "NOTICE_HOLD_S",
    "NobodyWaits",
    "OPTIONS_NAME",
    "PROG",
    "READY_WAIT",
    "Refused",
    "adapter_main",
    "build_parser",
    "choose_model",
    "headless_plan",
    "instructions_text",
    "launch_args",
    "launch_of",
    "launch_spec",
    "main",
    "plan",
    "print_plan",
    "serve",
    "settings_flags",
    "spawn_and_wait",
    "start",
]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
