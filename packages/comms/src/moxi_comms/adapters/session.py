"""`moxi comms claude` (and `moxi-comms-claude`) -- the wrapper: one command starts a
Claude Code session with a comms identity.

It stamps the session's identity into the environment, makes the session's RUNTIME
directory, forks the session's adapter, and execs `claude`:

  * **The adapter** (`claude_adapter`) is a comms process, one per session. The wrapper
    reads its own start time (the pid `claude` keeps once this process execs it), forks,
    the child takes its handle on that pid and start time, and detaches (its own session, its standard streams to
    comms' log) with the environment `claude` gets. Before `claude` starts it binds the
    name with the daemon and listens on the claim socket, `MOXI_COMMS_CLAIM_SOCKET`, with
    the `claude` process as the claim's root: the wrapper waits for its ready byte, so an
    in-session `moxi comms send` is answered from the session's first command. It then
    finds the session's turns endpoint and delivers through it, and ends when `claude`
    exits.
  * **No session starts under a name it doesn't hold.** The wrapper waits at most
    `READY_WAIT` seconds for the adapter's word, and says it is waiting once two seconds
    have passed. A bind that isn't answered in that time ends the launch: the wrapper
    prints why, exits `moxi.exit.TEMPFAIL` (75), and never starts `claude`. Its adapter
    then finds nobody waiting for its word and lets the name go, so a bind answered late
    never serves a session.
  * **No hooks, no settings file, no plugin of comms' own.** turns is the one interface
    to the session: its plugins are the ones a session loads, and comms' context (layer
    one, the roster and its deltas) reaches the session through comms' listener, which
    turns asks (`moxi_comms.listener`). This wrapper writes no `--settings` file and
    no MCP config of its own: comms' tools reach the session through turns' additions.
  * **comms' tools.** Before it asks turns and before it forks the adapter, the wrapper
    asks the daemon whether it serves comms' tools (`tools_endpoint`), and keeps that,
    served, apart from given: whether this agent gets them. They are given where they
    are served and the launch passes `--comms-tools`, or its agent's shell can't be
    shown to send (`shell_send.answer`, which reads the launch's own words before the
    saved settings). Only given mints the session's token and stamps it,
    `MOXI_COMMS_MCP_TOKEN`, with the URL the daemon answered, `MOXI_COMMS_MCP_URL`
    (`stamp_tools`); comms' contribution to turns' additions (`moxi_comms.mcp.additions`)
    then adds the server, which turns renders naming the variable, never its value, and
    the start text is the tools form. Served and not given, no token is stamped, the
    agent sends from its shell, and the launch print says so and how to give it the
    tools; in `acceptEdits` the wrapper passes comms' allow rules for the shell verbs
    (`shell_allow_rules`), also beside the tools where the agent gets them only because it
    can't write a message file outside its project unasked. Not served, the session starts
    without the tools, and the wrapper says so in one line. A launch that ends with
    neither the tools nor a shell shown to send is stamped to keep its message files in
    its working folder (`stamp_message_file_dir`).
  * **turns' launch additions.** The wrapper is the one caller of
    `moxi_turns.launch_additions("claude", ...)` on this launch path: a launcher that
    goes through it adds none itself. Their words (turns' plugins as `--plugin-dir DIR`,
    and any module's tool permissions) go after the wrapper's own `--session-id` and
    before the passthrough, less any flag and value the passthrough already gives; their
    variables (`MOXI_TURNS_ENDPOINT`, the endpoint command turns' runner spawns, among
    them) go over the stamped environment. Asking writes nothing into turns' package.
    When turns cannot give them (its Claude plugin folder is missing or it has no
    endpoint command), the launch is refused before anything starts, with
    `moxi.exit.ERROR`.

**A headless launch** (`--headless`) runs the session with nobody in it, through turns'
Claude host: the wrapper execs `moxi-turns-claude-host --cwd <cwd> --session-id <U> --
<turns' additions> <passthrough> -n <label>` (found by `moxi.paths.script`, never on
PATH), which runs each turn as one `claude -p` run on the session. It hands the session
its brief (`--brief TEXT`, or `--brief-file F`) as its first turn, writing it to
`brief.md` (0600) in the session's runtime directory, and ends by its exit rule (`--exit
WHEN`, repeatable: `done`, `cold`, `idle=<D>`, `after=<D>`; `done` when none is given;
`headless.launch_plan` reads them as the Codex wrapper does), by `moxi comms
exit-session`, or when its host or its adapter ends. The host holds a lifeline whose
other end only the adapter holds (`moxi.proc.exec_env`). The session id is the host's
own flag: a new session's, the one `launch_session_id` names; a continued one's, the
`--resume U` the passthrough holds, which goes to the host whole; a fork's, the
wrapper's, with the passthrough's `--resume R --fork-session` going to the host whole.
The `--session-id U` the wrapper adds to a plain launch's passthrough is not added here.
Refused with exit 2 before anything starts: `--exit`, `--brief` and `--brief-file`
without `--headless`; `--headless` without a brief or with both; anything
`headless.parse_exit` refuses; a resume with no session id; and every line turns' host
would refuse (`turns.claude_host_refusal`). A host that `moxi.paths.script` can't find
ends the launch with `moxi.exit.ERROR`. A rule with `idle=` or `after=` and no `cold`
gets one warning line.

It also passes the session's NATIVE LABEL: `-n`, rendered here by `native_name()`
(see there for the spelling). Two flags, two namespaces -- `--agent` carries a ROLE file
and is whoever launches the session's to pass, `-n` carries the label and is comms' to
render, because only this process knows both halves of the identity. See
`Session.claude_argv`. Everything after `--` reaches `claude` exactly as given.

`stamped_env` scrubs only comms' own variables (`INHERITED_COMMS_ENV`, a fixed list), so
whatever else the caller's environment carries reaches the session: a
`MOXI_TURNS_COMMANDS` grant a launcher stamps, for one, which the wrapper binds to the
session id it names to `claude` (`additions_for`).

The identity is stamped into the session's environment at launch (`MOXI_COMMS_NAME` /
`MOXI_COMMS_SCOPE` / `MOXI_COMMS_GLOBAL`, and `MOXI_COMMS_PROJECT`),
beside the adapter's claim socket (`MOXI_COMMS_CLAIM_SOCKET`). `moxi comms send` inside that
session reads who it is speaking as from the claim socket; the stamp alone sends nothing.

The wrapper compares its own `moxi` script with the launching PATH and stamps the chosen
`MOXI_COMMS_COMMAND` and `MOXI_COMMS_PATH_CLASS`. comms' listener renders their path line.
When both paths identify the same script, the command is bare and the line is absent.

`--director <name>` (repeatable) declares this session's directors. The names are
qualified HERE -- bare -> the global identity, `name@scope` explicit, `name@global`
renders bare -- and go two places, both of them already-qualified: `MOXI_COMMS_DIRECTORS` in
the session environment (beside the identity stamp) and the adapter's claim, which is
what makes the frame line say `directive from`. The box's `[policy] directors` join them
here, after the launch's own (`directors.effective`), unless `--no-policy-directors`
opts this session out; `MOXI_COMMS_POLICY_DIRECTORS` and the claim carry which they are.
Authority is the recipient's grant -- its launch and its machine's config, never a
sender's -- it is invisible on the wire, and it dies with the session.

`--steered-by anyone|director|nobody` says whose message, sent with `--steer`, goes into
the session's running turn (`directors.may_steer`), and `--lead NAME` who leads a session
whose launch declares no director. Without `--lead`, a wrapper typed in an agent's shell
takes that agent (`lead_for`). Both go to the adapter and into the session's
environment, as `MOXI_COMMS_STEERED_BY` and `MOXI_COMMS_LEAD`. The launch stamps
`director` when `--steered-by` is absent.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from moxi import exit as moxi_exit

from .. import directors as directors_mod
from ..constants import (CLAIM_SOCKET_ENV, CLAUDE_READY_WAIT_S, COMMAND_ENV, GLOBAL_ENV,
                         MESSAGE_FILE_CWD, MESSAGE_FILE_DIR_ENV,
                         NAME_ENV, PATH_CLASS_ENV, PROJECT_ENV, SCOPE_ENV, SHIM_SOCKET_ENV)
from ..context import POSIX, comms_command, own_script
from ..mcp import additions as mcp_additions
from ..paths import claim_socket, log_dir
from ..scoping import GLOBAL, NAME_RE, project_key, qualify
from . import headless as headless_mod
from . import hosted_wrapper
from .cmdline import batch_refusal
from .hosted_wrapper import _open_log
from .word import BOUND, FAILED, STARTING, await_word, exit_of, teller

#: The old wrapper stamp, scrubbed from a child's environment so a nested session
#: does not inherit its parent's (no comms code reads it).
SOCKET_ENV = SHIM_SOCKET_ENV

#: How long the wrapper waits for the adapter's ready byte. The bind and listen take well
#: under a second; a launch whose bind isn't answered in this time ends with
#: `moxi.exit.TEMPFAIL` and never starts `claude`.
READY_WAIT = CLAUDE_READY_WAIT_S
#: The separator the native layer wears where the comms identity wears `@`.
NATIVE_AT = "-at-"
#: turns' Claude host, the console script a headless launch execs.
HOST = "moxi-turns-claude-host"
#: A headless launch's brief, in the session's runtime directory.
BRIEF_NAME = "brief.md"


def native_name(name: str, scope: str) -> str:
    """The session's NATIVE label -- what `-n` carries, and nothing else.

    **Why `-at-`.** `-n` cannot carry the qualified comms identity verbatim,
    `name@scope`: the harness's own SendMessage reserves `@` in its address grammar -- a
    live probe to `charset-probe@nonexistent` was REFUSED ("to must be a bare teammate
    name -- there is only one team per session") -- so a project-scoped session labelled
    that way would be natively unaddressable. A project-scoped identity therefore renders
    `{name}-at-{scope}`; a GLOBAL identity renders bare.

    This changes the HARNESS-FACING LABEL and nothing else. The comms identity, the
    machine-line tags, the directory, attribution, `moxi comms agents`, every wire surface
    keeps its `@` spelling untouched -- `scoping.qualify()` is still the one render of
    the identity, and this function is not a second one.

    **One-way, by construction.** Nothing may
    ever infer a comms identity FROM a native label, and there is no reverse index. So
    there is deliberately NO parse-back helper here and none anywhere else: `-at-` is
    written and never read. Do not add one -- render from the two halves you already
    hold (`name`, `scope`), the way this function does, or do without.

    **Declared ambiguity, not solved.** A GLOBAL identity
    literally named `x-at-y` renders the same native label as project-scoped `x@y`. The
    harness auto-renames native collisions and nobody parses labels back, so the
    collision costs a rename and no identity confusion. It is declared, not defended
    against; no machinery here guards it.

    The renderer lives HERE, in the wrapper, rather than beside `qualify()`, because
    the native label is a harness artifact with exactly one writer -- this process, at
    launch. Keeping it out of `scoping` keeps the identity module free of a spelling no
    comms surface should ever be tempted to consume.
    """
    return name if scope == GLOBAL else f"{name}{NATIVE_AT}{scope}"


def sessions_dir(env=None) -> Path:
    """RUNTIME/comms/comms-sessions: one directory per session this wrapper starts,
    holding its roster memory. Its claim socket is beside it in RUNTIME/comms
    (`paths.claim_socket(<session id>)`), where the core's short path takes over when
    the session directory would make a socket path too long."""
    return hosted_wrapper.sessions_dir(env)


# Every variable comms sets on a session. A child's comms identity is composed ONLY of
# what its caller stamps, so all of these come off first -- see `stamped_env`.
#: The claim socket: a session never inherits its wrapper's.
#: comms' tools' stamps are among them: a wrapper run inside a session that mints nothing
#: must never pass the outer session's token or URL on, or the inner session would send
#: as the outer identity.
#: The operator's stamp (`MOXI_COMMS_OPERATOR`) is typed in the operator's own terminal
#: and never reaches a session: a wrapper started from that terminal passes it on to no
#: agent.
INHERITED_COMMS_ENV = (NAME_ENV, SCOPE_ENV, GLOBAL_ENV,
                       "MOXI_COMMS_DIRECTORS", "MOXI_COMMS_POLICY_DIRECTORS", SOCKET_ENV, "MOXI_COMMS_SOCKET",
                       PROJECT_ENV, CLAIM_SOCKET_ENV, COMMAND_ENV, PATH_CLASS_ENV,
                       directors_mod.STEERED_BY_ENV, directors_mod.LEAD_ENV,
                       MESSAGE_FILE_DIR_ENV,
                       "MOXI_COMMS_OPERATOR", *mcp_additions.STAMPS)


def stamped_env(base=None, **claim) -> dict:
    """An environment for a child, carrying THIS identity's stamp and no other's.

    **Scrub, then stamp.** `identity_env` is an overlay, and
    an overlay only sets the keys it has a value for: an identity with no declared
    directors stamps no `MOXI_COMMS_DIRECTORS`, a global one stamps no `MOXI_COMMS_PROJECT`,
    a scoped one stamps no `MOXI_COMMS_GLOBAL`. Overlay those gaps onto an inherited
    environment and they fill with whoever launched the process.

    Without the scrub, a child launched from inside a session comes out holding the
    PARENT session's `MOXI_COMMS_SHIM_SOCKET`, pointed at the control socket of the
    session that launched it. The socket is the visible symptom; the one that
    matters is `MOXI_COMMS_DIRECTORS` (and `MOXI_COMMS_POLICY_DIRECTORS` beside it),
    because authority is granted by the recipient's own side -- its launch and its
    machine's config -- and nobody may be handed one by proximity. An agent that
    declared no directors would have inherited its wrapper's and rendered another
    agent's mail as `directive from`.

    Every stamp site goes through here -- `Session.env`, the codex roster and the
    opencode roster -- because the leak was in the pattern, not in any one of them.
    """
    env = dict(os.environ if base is None else base)
    for var in INHERITED_COMMS_ENV:
        env.pop(var, None)
    env.update(identity_env(**claim))
    return env


def stamp_command(env: dict, comms: str | None, path_class: str | None) -> None:
    """Stamp the comms command layer one names, `MOXI_COMMS_COMMAND`, and the class of the
    agent shell's bare lookup beside it, `MOXI_COMMS_PATH_CLASS`, into `env`; nothing for
    no command, and no class for none."""
    if comms:
        env[COMMAND_ENV] = comms
        if path_class:
            env[PATH_CLASS_ENV] = path_class


def identity_env(*, name=None, scope=None, global_=False,
                 project=None, directors=(), policy_directors=(),
                 steered_by=None, lead=None) -> dict:
    """The claim, stamped where the CLI reads it.

    `MOXI_COMMS_DIRECTORS` rides beside it: the qualified, comma-separated list this
    session was launched with, its launch's own then the box's policy directors it
    takes, and `MOXI_COMMS_POLICY_DIRECTORS` the part of it only the policy gave. They
    are a declaration, not a credential -- nothing downstream authorizes on them; the
    adapter renders with them. Beside them stand who may steer the session and its lead
    (`directors.steer_stamp`), when its launch says so.
    """
    env = {}
    env.update(directors_mod.stamp(directors, policy_directors))
    env.update(directors_mod.steer_stamp(steered_by, lead))
    if name:
        env[NAME_ENV] = name
    if global_:
        env[GLOBAL_ENV] = "1"
        env[SCOPE_ENV] = GLOBAL
    elif scope:
        env[SCOPE_ENV] = scope
    if project:
        env[PROJECT_ENV] = project
    return env


class Session:
    """Everything one launched session needs, written down in one place."""

    def __init__(self, session_id: str, *, name=None, scope=None,
                 global_=False, project=None, directors=(), native=None, comms=None,
                 path_class=None, policy_directors=(),
                 exit_rule: headless_mod.ExitRule | None = None,
                 brief: str | None = None, harness: str = "claude",
                 steered_by: str | None = None, lead: str | None = None):
        self.id = session_id
        #: The harness this launch runs (`claude`, or `pi` for a Pi launch).
        self.harness = harness
        #: A headless launch's exit rule and brief; None for a launch with a person.
        self.exit_rule = exit_rule
        self.brief = brief
        #: How the launching install's comms is run (`context.own_comms`), stamped as
        #: `MOXI_COMMS_COMMAND` for the listener to name in layer one; None stamps none.
        self.comms = comms
        #: How the agent shell's bare moxi lookup compared with `self.comms`.
        self.path_class = path_class
        #: The session id this launch names to `claude`, or None for an
        #: unnamed resume, which states none until the adapter's first look.
        self.stated_id: str | None = None
        self.name = name
        # The caller's LABEL for `-n` (`--native-name`).
        # None = the identity spelling, `native_name()`, as before.
        self.native = native
        # Neither `--scope` nor `--global` is exactly `--global`: a session binds in a
        # project scope only when its launch names one. The project still feeds the
        # session's environment; it is not the scope.
        self.global_ = bool(global_ or not scope)
        self.project = project or project_key()
        self.scope = GLOBAL if self.global_ else scope
        # Qualified HERE and nowhere else, by the one rule: a bare director is the
        # global identity. `directors` is the whole list the launch runs with
        # (`directors.effective`, in `main`, never here: a respawn rebuilds a Session
        # from the stamp and must not merge again), `policy_directors` the part of it
        # only the box's `[policy] directors` gave.
        self.directors = directors_mod.declare(directors)
        self.policy_directors = [name for name in directors_mod.validated(policy_directors)
                                 if name in self.directors]
        #: Who may steer the session (`directors.STEERED_BY`), None for a launch that
        #: doesn't say, and its lead, qualified (`lead_for`).
        self.steered_by = steered_by
        self.lead = lead
        self.dir = sessions_dir() / session_id
        #: The adapter's claim socket, keyed by the session id as its claim file is.
        self.claim_socket = claim_socket(session_id)

    @property
    def headless(self) -> bool:
        return self.exit_rule is not None

    @property
    def brief_path(self) -> Path:
        return self.dir / BRIEF_NAME

    # ------------------------------------------------------------------ pieces
    def env(self, base=None) -> dict:
        """The session's environment: the identity stamp, the claim socket and the
        wrapper's comms command, over a scrubbed `base`."""
        env = stamped_env(base, name=self.name, scope=self.scope,
                          global_=self.global_, project=self.project,
                          directors=self.directors,
                          policy_directors=self.policy_directors,
                          steered_by=self.steered_by, lead=self.lead)
        env[CLAIM_SOCKET_ENV] = str(self.claim_socket)   # scrubbed above; this session's
        stamp_command(env, self.comms, self.path_class)  # scrubbed above too
        return env

    def write(self) -> Path:
        """Make the session's RUNTIME directory (0700) and return it. It holds the
        listener's roster memory, and nothing else: no
        settings file. Files a launch by an earlier comms left under this session id
        (`mcp.json`, `settings.json`) are removed rather than left to mislead."""
        from moxi import files as moxi_files

        moxi_files.private_dir(self.dir.parent)
        moxi_files.private_dir(self.dir)
        for stale in ("mcp.json", "settings.json"):
            (self.dir / stale).unlink(missing_ok=True)
        return self.dir

    def write_brief(self) -> Path:
        """Write a headless launch's brief to its 0600 file in the session's directory."""
        from moxi import files as moxi_files

        moxi_files.atomic_write(self.brief_path, self.brief or "", mode=0o600)
        return self.brief_path

    def log_path(self) -> Path:
        """Where the session's adapter writes its log."""
        return log_dir() / f"{self.harness}-{self.id}.log"

    def host_argv(self, host, extra=(), *, cwd: str, claude: str = "claude") -> list[str]:
        """A headless launch's line: turns' Claude host with the session's working
        directory and id, then `--` and what each run of `claude` gets, the passthrough
        and the native label as `claude_argv` renders them. The id is the host's own
        flag, never a passthrough word: the host refuses `--session-id` there."""
        line = [str(host), "--cwd", cwd, "--session-id", self.id]
        if claude != "claude":
            line += ["--claude", claude]
        return [*line, "--", *self.claude_argv(extra)[1:]]

    def claude_argv(self, extra=(), claude: str = "claude") -> list[str]:
        """The `claude` argv, ending in the native ADDRESS this session answers to.

        Two flags, two namespaces. `--agent` carries the ROLE file and is the caller's
        to pass; `-n` carries the native label, rendered here and never reimplemented
        elsewhere, because this is the only process that knows both halves of the
        identity.

        `native_name()` spells a project-scoped identity `name-at-scope`, because the
        harness reserves `@` in its own address grammar and a `name@scope` label is
        unaddressable. Global still renders bare. See `native_name`.

        Position is deliberate: the render goes AFTER `*extra`, the wrapper
        passthrough, so a stale wrapper that still passes `-n` is overridden by
        position. A repeated `-n` is LAST-WINS -- measured, not assumed
        (`claude --bg -n first -n second` -> session store `name`
        `second`, banner and `claude agents --json` agreeing; Claude Code
        2.1.235). This is override, not belt-and-braces: on a comms-holding session
        the label is not the passthrough's to choose, because the claim is the
        identity and the label mirrors it one way. `extra` is still never inspected
        or stripped.

        `-n` rides the CLAUDE process only; the adapter's claim never carries it, so the
        claim gate is untouched.

        Fenced on `self.name`: `main()` refuses a nameless launch (twice
        test-pinned), so the unnamed arm is CLI-unreachable -- but `__init__`
        accepts `name=None` and this method is public, and an unfenced render would
        hand `os.execve` a `-n "None-at-proj"` or a literal `None`.

        **`--native-name` overrides the render.** A caller that names the session
        (a wrapper with its own session-name field) hands the name here as
        `--native-name`. When one is given it is what `-n` carries, verbatim; the identity
        spelling (`native_name()`) remains the render when no label is given, so a bare
        `moxi-comms-claude --name x` still comes up as `x`. The position (last, after the
        passthrough) and the fence on `self.name` are unchanged.
        """
        argv = [claude, *extra]
        # The label goes LAST, after the passthrough. See the docstring.
        if self.name:
            argv += ["-n", self.native_label()]
        return argv

    def native_label(self) -> str:
        """What `-n` carries: the wrapper's label or the identity spelling."""
        return self.native or native_name(self.name, self.scope)


# --------------------------------------------------------------------------- main

def split_passthrough(argv) -> tuple[list[str], list[str]]:
    """The wrapper's own arguments, and everything after the first `--`, which goes to
    `claude` exactly as given (a later `--` included)."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--" in argv:
        at = argv.index("--")
        return argv[:at], argv[at + 1:]
    return argv, []


def _is_uuid(value) -> bool:
    import uuid
    try:
        return str(uuid.UUID(str(value))) == str(value).lower()
    except ValueError:
        return False


#: Claude Code flags that resume a session without naming its id.
RESUMES_UNNAMED = ("--continue", "-c", "--from-pr", "--teleport")


def _flag_value(passthrough, *names):
    """(present, value) of the first of `names` in `passthrough`: `--x V`, `--x=V`, or
    `--x` with no value (the next token is absent or another flag)."""
    for i, tok in enumerate(passthrough):
        for name in names:
            if tok == name:
                nxt = passthrough[i + 1] if i + 1 < len(passthrough) else None
                return True, (nxt if nxt is not None and not nxt.startswith("-") else None)
            if tok.startswith(name + "="):
                return True, tok[len(name) + 1:]
    return False, None


def _claim_socket_is_live(path) -> bool:
    """True when another launch of the same session id still serves its claim socket
    (`claimfile.serves`). A stale socket file or none at all is False."""
    from .. import claimfile

    return claimfile.serves(path)


def launch_session_id(passthrough, own=None):
    """(the id this launch names to `claude`, the argv to add for it).

    The adapter states that id from its bind, so a session whose turns endpoint is not up
    yet still gets a cache verdict.

    An id the passthrough names is the id: `--session-id U`, or `--resume U` / `-r U`
    with `U` a UUID and no `--fork-session`. A launch that resumes without naming one
    (`--continue`, `-c`, `--resume` with no UUID, `--from-pr`, `--teleport`) and does not
    fork passes through unchanged and names none: (None, []). Otherwise the wrapper
    names one, its own `--session-id` or a fresh UUID, and adds `--session-id U`.
    Raises ValueError when the wrapper's own `--session-id` or the passthrough's is not
    a UUID, or the two differ.

    The id comes back in lowercase, the spelling `claude` and turns report it in and
    the transcript's file name carries, whatever spelling the caller gave. A
    passthrough is never rewritten, so a `--resume U` keeps the caller's spelling in
    `claude`'s argv."""
    import uuid
    if "--" in passthrough:
        # What follows claude's own `--` is its positional arguments, not flags.
        passthrough = passthrough[:passthrough.index("--")]
    if own is not None and not _is_uuid(own):
        raise ValueError(f"--session-id {own!r} is not a UUID; it is the id `claude` "
                         "gets, so it must be one")
    fork = "--fork-session" in passthrough
    has_sid, sid = _flag_value(passthrough, "--session-id")
    has_resume, resumed = _flag_value(passthrough, "--resume", "-r")
    named = sid if has_sid else (resumed if has_resume and not fork
                                  and _is_uuid(resumed) else None)
    if named is not None:
        if not _is_uuid(named):
            raise ValueError(f"--session-id {named!r} after -- is not a UUID, which claude "
                             "refuses; the session's comms directory is named by it")
        if own is not None and own.lower() != named.lower():
            raise ValueError(f"--session-id {own} differs from the id the passthrough "
                             f"names to claude ({named})")
        return named.lower(), []
    unnamed = (any(t in RESUMES_UNNAMED or t.startswith(("--from-pr=", "--teleport="))
                   for t in passthrough) or has_resume)
    if unnamed and not fork:
        return None, []
    named = (own or str(uuid.uuid4())).lower()
    return named, ["--session-id", named]


def additions_for(session: Session, env: dict, cwd=None, harness: str | None = None):
    """turns' launch additions for this launch: `moxi_turns.launch_additions` with
    the stamped environment, the launch's working directory and the id it names to
    the harness (None for an unnamed resume). `harness` is the launch's harness
    (`session.harness` when not given). Raises what that call raises
    (`moxi_turns.TurnsError`, `ValueError`).

    **The grant is bound to the id this wrapper passes to `claude`.** A launcher that
    grants session commands stamps `MOXI_TURNS_COMMANDS` in the wrapper's environment as
    the bare list, since it is not the one that names the session to `claude`; this
    wrapper is. So the commands that list grants (`granted_commands`) go to turns with
    the id, and turns' bound grant, `<session id>:<commands>`, replaces the stamp. A
    `claude` started by hand inside the session then gets nothing from it. With no id
    (an unnamed resume) the grant stays bare. A grant that is already bound passes
    whole."""
    import moxi_turns
    return moxi_turns.launch_additions(harness or session.harness,
                                       cwd=os.getcwd() if cwd is None else cwd,
                                       env=env, session_id=session.stated_id,
                                       commands=granted_commands(env))


def granted_commands(env) -> tuple[str, ...]:
    """The session commands a bare `MOXI_TURNS_COMMANDS` in `env` grants, in turns'
    order; a name that is not a session command is dropped, as turns drops it. A bound
    grant (`<id>:<commands>`), or none, gives none: it is left as it is."""
    import moxi_turns

    stamp = env.get(moxi_turns.COMMANDS_ENV) or ""
    if ":" in stamp:
        return ()
    names = {part.strip() for part in stamp.split(",")}
    return tuple(c for c in moxi_turns.COMMANDS if c in names)


# ------------------------------------------------------------------- comms' tools

#: How long a wrapper waits for the daemon's answer about comms' tools. It never waits
#: for a daemon that isn't there: a socket nobody listens on refuses at once.
ENDPOINT_WAIT = 2.0
#: What a launch shows for the token's value where it would show one: a dry run mints
#: nothing.
MINTED_AT_LAUNCH = "<minted at launch>"
#: The daemon's reasons for not serving the tools, said the way a launch says them.
_NOT_SERVED = {
    "disabled": "comms' daemon doesn't serve them ([mcp] enabled is false, or it started "
                "without them)",
    "bind-failed": "comms' daemon couldn't take its port for them",
    "failed": "comms' daemon couldn't start them",
}


def tools_endpoint(socket_path=None, timeout: float = ENDPOINT_WAIT
                   ) -> tuple[str | None, str]:
    """(the URL comms' tools answer at, why not): the daemon's `mcp_endpoint` read. The
    URL is None, with the reason, when the daemon doesn't serve them, is a comms that
    has no such read, or doesn't answer."""
    from ..client import DaemonClient

    try:
        client = DaemonClient(socket_path, timeout=timeout).connect()
    except Exception:                                            # noqa: BLE001
        return None, "comms' daemon isn't running"
    try:
        answer = endpoint_answer(client)
        return answer.url, answer.why
    except Exception as exc:                                       # noqa: BLE001
        return None, f"comms' daemon didn't say whether it serves them: {exc}"
    finally:
        client.close()


@dataclass(frozen=True)
class EndpointAnswer:
    """Where the tools are served, why they are off, and their description inputs."""

    url: str | None = None
    why: str = ""
    description_inputs: tuple[str, bool] | None = None


def endpoint_answer(client, *, timeout_s: float | None = None) -> EndpointAnswer:
    """Read `mcp_endpoint` on a connected `DaemonClient`. `timeout_s` bounds the read
    (None: the client's own). Raises what `DaemonClient.call` raises."""
    if "mcp" not in client.capabilities:
        return EndpointAnswer(why="comms' daemon is a comms without them")
    answer = client.call("mcp_endpoint", timeout=timeout_s)
    url = answer.get("url")
    if answer.get("served") and isinstance(url, str) and url:
        expiry, teaches_questions = answer.get("expiry"), answer.get("teaches_questions")
        inputs = ((expiry, teaches_questions)
                  if isinstance(expiry, str) and isinstance(teaches_questions, bool) else None)
        return EndpointAnswer(url=url, description_inputs=inputs)
    why = answer.get("why")
    return EndpointAnswer(why=_NOT_SERVED.get(why, f"comms' daemon doesn't serve them ({why})"))


def tools_off(why: str) -> str:
    """The one line a launch says when its session gets no comms tools."""
    return f"comms' tools are off for this session: {why}; `moxi comms send` still works"


def tools_given(url: str | None, *, asked: bool, answer) -> bool:
    """Whether a launch gives its agent comms' tools: the daemon serves them (`url`), and
    the launch asked for them (`--comms-tools`) or its agent's shell can't be shown to
    send (`answer`, `shell_send.answer`'s; None where it wasn't asked)."""
    return url is not None and (asked or answer is None or answer.needs_tools)


def tools_note(*, asked: bool, answer) -> str:
    """What a launch's tools line adds after the token: ` (asked for)`, or why the agent
    gets them."""
    if asked:
        return " (asked for)"
    return "" if answer is None else f" ({answer.why})"


def tools_line(url: str, *, asked: bool, answer) -> str:
    """A launch print's line for comms' tools given at `url`."""
    return (f"  tools      {url} (token in {mcp_additions.TOKEN_ENV}, minted at launch)"
            f"{tools_note(asked=asked, answer=answer)}")


def shell_line(answer) -> str:
    """A launch print's line for an agent the tools are served to and not given: it
    sends from its shell, and the flag gives it the tools."""
    return (f"  tools      none: the agent sends from its shell ({answer.why}); "
            f"{COMMS_TOOLS_FLAG} gives it them")


#: The flag that gives an agent comms' tools although its shell can send.
COMMS_TOOLS_FLAG = "--comms-tools"


def add_comms_tools_flag(ap: argparse.ArgumentParser) -> None:
    """The flag every wrapper in `COMMS_TOOLS_WRAPPERS` takes."""
    ap.add_argument(COMMS_TOOLS_FLAG, dest="comms_tools", action="store_true",
                    help="give THIS agent comms' six message tools although its shell "
                         "can send (where comms' daemon serves them)")


def stamp_tools(env: dict, url: str | None, *, token: str | None = None) -> bool:
    """Stamp comms' tools into a launch's environment when the daemon answered `url`:
    the session's token, freshly minted unless `token` is given (a dry run's
    placeholder), and the URL. With no URL nothing is stamped, and whatever was
    inherited was scrubbed already (`stamped_env`). True when the pair is stamped.

    The token's value goes into this environment and nowhere else: never into argv,
    which every local user can read, and never into a file. turns renders the server
    with the variable's name."""
    if not url:
        return False
    if token is None:
        from ..mcp import tokens

        token = tokens.mint()
    env[mcp_additions.TOKEN_ENV] = token
    env[mcp_additions.URL_ENV] = url
    return True


def stamp_message_file_dir(env: dict, *, given: bool, answer) -> None:
    """Stamp `MOXI_COMMS_MESSAGE_FILE_DIR=cwd` on a launch that carries no comms tools
    (`given`) and isn't shown to write a words file unasked in the folder comms names for
    them (`answer`, `shell_send.answer`'s; None where it wasn't asked): it keeps writing
    them in its working folder. Nothing for any other launch; an inherited stamp was
    scrubbed already (`stamped_env`)."""
    if not given and (answer is None or answer.needs_tools):
        env[MESSAGE_FILE_DIR_ENV] = MESSAGE_FILE_CWD


def not_given(additions, passthrough) -> list[str]:
    """The additions' words less those the passthrough already gives.

    The words are read as flags, each with its value when the next word is not a flag
    (`--plugin-dir DIR`) or joined to it (`--allowedTools=RULE`). A flag and value are
    already given when the passthrough, before any `--` of claude's own, carries the same
    pair in either spelling; a bare flag, when it carries the flag."""
    given = list(passthrough)
    if "--" in given:
        given = given[:given.index("--")]
    pairs = set()
    for i, tok in enumerate(given):
        if tok.startswith("-") and "=" in tok:
            pairs.add(tuple(tok.split("=", 1)))
            pairs.add((tok.split("=", 1)[0], None))
        elif tok.startswith("-"):
            nxt = given[i + 1] if i + 1 < len(given) else None
            pairs.add((tok, None))
            if nxt is not None and not nxt.startswith("-"):
                pairs.add((tok, nxt))
    words = list(additions)
    out: list[str] = []
    i = 0
    while i < len(words):
        tok = words[i]
        if tok.startswith("-") and "=" in tok:
            unit, key = [tok], tuple(tok.split("=", 1))
            i += 1
        elif (tok.startswith("-") and i + 1 < len(words)
              and not words[i + 1].startswith("-")):
            unit, key = [tok, words[i + 1]], (tok, words[i + 1])
            i += 2
        else:
            unit, key = [tok], (tok, None)
            i += 1
        if key not in pairs:
            out += unit
    return out


def shell_allow_rules(url: str | None, *, given: bool, answer, command: str | None
                      ) -> list[str]:
    """comms' allow rules for a Claude Code launch in `acceptEdits` the tools are served to
    (`shell_send.allow_rules`, naming `command`), where they aren't given, or are only
    because it can't write a words file in the folder for them: `moxi comms send` typed in
    its shell runs unasked either way. None otherwise."""
    from . import shell_send

    if url is None or answer is None or not command \
            or answer.mode != shell_send.ACCEPT_EDITS \
            or (given and not answer.lacks_only_dir):
        return []
    return shell_send.allow_rules(command)


def directors_line(directors, policy=(), *, opted_out: bool = False) -> str | None:
    """A launch print's directors line (`directors.describe`), each policy name marked,
    and whether it holds a standing row now (`directory.provisioned`)."""
    from ..directory import provisioned

    return directors_mod.describe(directors, policy, provisioned(policy),
                                  opted_out=opted_out)


def add_steering_flags(ap: argparse.ArgumentParser) -> None:
    """The two flags every wrapper in `STEERED_BY_WRAPPERS` takes."""
    ap.add_argument("--steered-by", choices=directors_mod.STEERED_BY,
                    help="whose message, sent with --steer, goes into THIS session's "
                         "running turn: anyone (verified), director (its directors, or "
                         "its lead when the launch declares none) or nobody. The operator "
                         "may always steer. Messages that can't steer wait for the turn's end. "
                         "Default: director.")
    ap.add_argument("--lead", metavar="NAME",
                    help="who leads THIS session when it declares no --director "
                         "(bare -> the global identity, name@scope explicit; \"\" for "
                         "nobody). Absent, it is the agent whose "
                         "session this command runs in, if any.")


def lead_for(steered_by: str | None, lead: str | None, directors=(),
             policy=()) -> str | None:
    """The launch's lead, qualified, or None: `lead` as `--lead` gave it, where it counts
    (`directors.lead_beside`); an empty one is no lead. With none given, a launch that
    says who may steer it and declares no director is led by the agent whose session runs
    this process, which that session's claim holder proves
    (`session_names.caller_identity`): a name in the environment proves nothing, and a
    person's own terminal has none. Raises `BadDirector` for a name that can't be one."""
    if lead is not None:
        name = (directors_mod.qualify_director(lead, what="lead") if lead.strip()
                else None)
        return directors_mod.lead_beside(name, directors, policy)
    if steered_by is None or directors_mod.launch_declared(directors, policy):
        return None
    from .. import session_names

    return session_names.caller_identity()


def harness_steers(harness: str) -> bool | None:
    """Whether turns' adapter for `harness` takes a message in the middle of its turn
    (`steer` among its capabilities), or None where this turns can't say."""
    import moxi_turns

    capabilities = getattr(moxi_turns, "adapter_capabilities", None)
    if capabilities is None:
        return None
    return "steer" in capabilities(harness)


def steering_line(steered_by, directors, policy=(), *, lead: str | None = None,
                  steers: bool | None = None, headless: bool = False) -> str | None:
    """A launch print's line on who may steer the session (`directors.describe_steering`),
    None when the launch doesn't say. It adds what the session makes of such a message,
    by the caller's answer `steers`: that it takes none mid-turn where `steers` is False
    (None, a turns that can't say, adds nothing), or, for a `headless` Claude Code run,
    that `claude -p` acts on it only once its turn is done. Each wrapper asks its own
    host: `harness_steers` for a harness's own adapter."""
    if not steered_by:
        return None
    from ..directory import provisioned

    said = directors_mod.describe_steering(steered_by, directors, policy,
                                           provisioned(policy), lead=lead)
    if steers is False:
        return f"{said}; takes no message mid-turn"
    if headless_mod.reads_steer_at_next_turn(headless=headless):
        return f"{said}; read at the next turn"
    return said


def _claude_comms(env=None, *, find_script=None, which=shutil.which):
    """This install's command and Claude Code's launching-PATH classification.

    Claude Code may prepend another install through the user's shell snapshot after
    launch; that residual is documented in comms' README. The wrapper changes no PATH.
    """
    effective = os.environ if env is None else env
    path = own_script(find_script)
    if path is None:
        return None
    try:
        found = which("moxi", path=effective.get("PATH"))
    except Exception:  # noqa: BLE001 -- lookup failures are the unavailable class
        found = None
    return comms_command(path, POSIX, found)


def build_parser(prog: str = "moxi-comms-claude") -> argparse.ArgumentParser:
    """The wrapper's own flags: everything before the first `--`."""
    ap = argparse.ArgumentParser(
        prog=prog,
        description="start a Claude Code session with a comms identity",
        epilog="anything after -- is passed to claude unchanged")
    ap.add_argument("--name", help="claim this chosen (or standing) name")
    ap.add_argument("--comm-slot", dest="retired_slot", help=argparse.SUPPRESS)
    ap.add_argument("--scope", help="a project scope, only to keep apart two agents of one "
                                    "name in different projects (default: global)")
    ap.add_argument("--global", dest="global_", action="store_true")
    ap.add_argument("--project", help="override the computed project key")
    ap.add_argument("--director", action="append", default=[],
                    help="declare a director for THIS session (repeatable): messages "
                         "from that identity, verified, render as directives. Qualified "
                         "here like any other name (bare -> the global identity, "
                         "name@scope explicit). One hop, no transitivity.")
    ap.add_argument("--no-policy-directors", action="store_true",
                    help="take none of the box's policy directors ([policy] directors in "
                         "comms' config) for THIS session; --director still declares")
    add_steering_flags(ap)
    add_comms_tools_flag(ap)
    ap.add_argument("--native-name", dest="native",
                    help="the label Claude Code shows for this session (-n), verbatim: "
                         "for a caller that names its sessions. Absent, -n is the "
                         "identity spelling "
                         "(bare for global, name-at-scope for a project scope).")
    ap.add_argument("--session-id", help="the session id (a UUID) this launch names to "
                                         "claude, which also names its runtime dir")
    ap.add_argument("--claude", default="claude", help="the claude binary")
    ap.add_argument("--dry-run", action="store_true",
                    help="make the session directory and print the launch line; fork and exec nothing")
    nobody = ap.add_argument_group("a headless launch",
                                   "a session nobody sits in, ended by its exit rule")
    nobody.add_argument("--headless", action="store_true",
                        help="no window: turns' Claude host runs each turn as a claude -p "
                             "run on the session, the brief is the first turn, mail "
                             "starts turns while the cache is warm, and the session ends "
                             "by --exit")
    nobody.add_argument("--exit", action="append", default=[], metavar="WHEN",
                        help="when the session ends (repeatable, the first to fire wins): "
                             "done, cold, idle=<D>, after=<D>, D like 90m or 2h "
                             "(default: done)")
    nobody.add_argument("--brief", metavar="TEXT", help="the session's first turn")
    nobody.add_argument("--brief-file", metavar="F",
                        help="a file whose text is the session's first turn")
    return ap


def main(argv=None, prog: str = "moxi-comms-claude") -> int:
    own, passthrough = split_passthrough(argv)
    ap = build_parser(prog)
    args = ap.parse_args(own)
    from ..config import ConfigError, load
    try:
        cfg = load()            # a bad config file fails here, before claude starts
    except ConfigError as exc:
        print(f"{prog}: {exc}", file=sys.stderr)
        return 2

    if args.retired_slot is not None:
        print(f"{prog}: --comm-slot is retired; remove it: comms has no slots.",
              file=sys.stderr)
        return 2
    if not args.name:
        # A claim is a NAME. An auto-named claim resolves to `agent-N` only when the shim
        # registers, which happens after this process has already handed the environment
        # to claude, so there is no honest MOXI_COMMS_NAME to stamp.
        print(f"{prog}: pass --name <name>.\n"
              "  A claim is a name: it is what the record shows, what a recipient's frame\n"
              "  line says, and what `moxi comms send` speaks as. `agent-N` is minted by the\n"
              "  daemon at register time — after this wrapper has handed the session its\n"
              "  environment — so there is no identity to stamp into it. Add --name.",
              file=sys.stderr)
        return 2
    if not NAME_RE.match(args.name):
        # The grammar was never checked on this path, so `--name 'bad name@x!'` was
        # accepted in full and rendered into the address as `-n 'bad name@x!@proj-a'`.
        # It then failed at REGISTER time, inside the session, where the shim's refusal
        # goes to a debug log nobody reads.
        # NAME_RE is comms' own; this is the wrapper consulting it, not a second copy.
        print(f"{prog}: --name {args.name!r} is not a name. A comms identity is "
              f"{NAME_RE.pattern} -- letters, digits, dot, underscore, hyphen. The scope "
              "half goes in --scope or --global, never in the name.", file=sys.stderr)
        return 2

    try:
        exit_rule, brief = headless_mod.launch_plan(
            headless=args.headless, exit_values=args.exit, brief=args.brief,
            brief_file=args.brief_file, harness="claude")
    except ValueError as exc:
        print(f"{prog}: {exc}", file=sys.stderr)
        return 2

    import uuid
    try:
        stated, named_argv = launch_session_id(passthrough, args.session_id)
    except ValueError as exc:
        print(f"{prog}: {exc}", file=sys.stderr)
        return 2
    if stated is None and sys.platform == "win32":
        # Windows keeps no pid across a launch, so only the id says which session is
        # this launch's (`claude_adapter`).
        print(f"{prog}: on Windows a resumed session must be named: use --resume "
              "<session id>", file=sys.stderr)
        return 2
    if exit_rule is not None and stated is None:
        print(f"{prog}: --headless continues a session only by its id, and this "
              "passthrough resumes one without naming it; give --resume <session id>",
              file=sys.stderr)
        return 2
    # An unnamed resume states no id until the look; its runtime dir is still named, by
    # the wrapper's own --session-id when it has one, in lowercase as a stated id is.
    session_id = stated or (args.session_id or "").lower() or uuid.uuid4().hex[:8]
    own = qualify(args.name, args.scope if args.scope and not args.global_ else GLOBAL)
    try:
        # The box's policy directors join the launch's own here, once (`effective`).
        full, policy = directors_mod.effective(
            args.director, cfg, own=own, use_policy=not args.no_policy_directors)
        choice = _claude_comms()
        steered_by = directors_mod.launch_steered_by(args.steered_by)
        session = Session(session_id, name=args.name,
                          scope=args.scope, global_=args.global_,
                          project=args.project,
                          directors=full, policy_directors=policy,
                          native=args.native,
                          comms=None if choice is None else choice.command,
                          path_class=None if choice is None else choice.path_class,
                          exit_rule=exit_rule, brief=brief,
                          steered_by=steered_by,
                          lead=lead_for(steered_by, args.lead, full, policy))
    except directors_mod.BadDirector as exc:
        print(f"{prog}: {exc}", file=sys.stderr)
        return 2
    session.stated_id = stated
    if _claim_socket_is_live(session.claim_socket):
        # `claude --resume U` can be open in two terminals. A second launch would take the
        # first's claim socket and share its session dir, which either adapter's end
        # removes under the other.
        print(f"{prog}: session {session.id} is already running under comms; "
              "its claim socket answers", file=sys.stderr)
        return 2
    env = session.env()
    # comms' tools: served is the daemon's answer; given, whether this agent gets them,
    # by the flag or by whether its shell can send (`shell_send`). Only given mints and
    # stamps the pair, before turns is asked and before the adapter forks, so both see
    # it. A dry run mints nothing; it stamps a placeholder, so its line shows the entry.
    # The test is asked where the tools aren't served too: a launch left with neither them
    # nor a yes keeps its words files in its working folder.
    tools_url, tools_why = tools_endpoint()
    answer = None
    if tools_url is None or not args.comms_tools:
        from . import shell_send

        answer = shell_send.answer("claude", cwd=os.getcwd(), env=env, command=session.comms,
                                   flags=passthrough)
    given = tools_given(tools_url, asked=args.comms_tools, answer=answer)
    stamp_tools(env, tools_url if given else None,
                token=MINTED_AT_LAUNCH if args.dry_run else None)
    stamp_message_file_dir(env, given=given, answer=answer)
    import moxi_turns
    try:
        additions = additions_for(session, env)
    except (moxi_turns.TurnsError, ValueError) as exc:
        # Before the session directory, the adapter and `claude`: nothing has started.
        print(f"{prog}: turns cannot give this launch its additions, so claude was not "
              f"started: {exc}", file=sys.stderr)
        return moxi_exit.ERROR
    if tools_url is None:
        print(f"{prog}: {tools_off(tools_why)}", file=sys.stderr)
    # In `acceptEdits` a shell command that no rule allows is asked about: comms' allow
    # rules for its verbs (`shell_allow_rules`).
    added = [*additions.argv, *shell_allow_rules(tools_url, given=given, answer=answer,
                                                 command=session.comms)]
    for note in additions.notes:
        print(f"{prog}: {note}", file=sys.stderr)
    env.update(additions.env)
    host = None
    if session.headless:
        # turns' Claude host takes the id as its own flag, so the `--session-id` this
        # wrapper adds for a new or forked session is not a passthrough word; a resume
        # or a fork in the passthrough goes to the host whole.
        from moxi import paths as moxi_paths

        try:
            host = moxi_paths.script(HOST)
        except FileNotFoundError:
            host = None
        cmd = session.host_argv(host or HOST, [*not_given(added, passthrough),
                                               *passthrough],
                                cwd=os.getcwd(), claude=args.claude)
        refusal = moxi_turns.claude_host_refusal(cmd[1:], env=env)
        if refusal is not None:
            print(f"{prog}: turns' Claude host would refuse this launch: {refusal}",
                  file=sys.stderr)
            return 2
    else:
        # The named id goes first, ahead of any `--` in the passthrough; turns' additions
        # follow the wrapper's own flags and come before the passthrough.
        cmd = session.claude_argv([*named_argv, *not_given(added, passthrough),
                                   *passthrough], claude=args.claude)
    session.write()

    print(f"session {session.id}")
    print(f"  identity   {session.name} @ {session.scope}")
    # The native label is worth saying out loud: it is the caller's label when one was
    # given, else the identity spelling.
    print(f"  native -n  {session.native_label()}")
    said = directors_line(session.directors, session.policy_directors,
                          opted_out=args.no_policy_directors)
    if said:
        print(f"  directors  {said}")
    steering = (steering_line(session.steered_by, session.directors,
                              session.policy_directors, lead=session.lead,
                              steers=harness_steers("claude"), headless=session.headless)
                if session.steered_by else None)
    if steering:
        print(f"  steered by {steering}")
    print(f"  claim      {session.claim_socket}")
    print(f"  adapter    log {session.log_path()}")
    if given:
        print(tools_line(tools_url, asked=args.comms_tools, answer=answer))
    elif tools_url is not None:
        print(shell_line(answer))
    if session.headless:
        print(f"  headless   no window; ends on {', '.join(session.exit_rule.values)}, "
              "exit-session, or its host or adapter ending")
        print(f"  brief      {session.brief_path} ({len(session.brief)} chars, the first "
              "turn)")
    print("  launch     " + " ".join(cmd))
    if session.headless and session.exit_rule.cold_gap:
        print(f"{prog}: {headless_mod.COLD_GAP}", file=sys.stderr)
    if args.dry_run:
        return 0
    if session.headless:
        if host is None:
            print(f"{prog}: turns' Claude host ({HOST}) is not installed in this "
                  "environment; install moxi-turns here, the turns that has it",
                  file=sys.stderr)
            return moxi_exit.ERROR
        binary = str(host)
    else:
        from moxi import paths as moxi_paths

        binary = moxi_paths.which(args.claude, env)
        if binary is None:
            print(f"{prog}: no {args.claude!r} on PATH", file=sys.stderr)
            return 2
        # The user's words: the passthrough, then the label `-n` carries, last.
        label = 1 if session.name else 0
        first = len(cmd) - 2 * label - len(passthrough)
        words = list(enumerate(passthrough, start=first))
        if label:
            words.append((len(cmd) - 1, cmd[-1]))
        refusal = batch_refusal(binary, words)
        if refusal is not None:
            print(f"{prog}: {refusal}", file=sys.stderr)
            return 2
    sys.stdout.flush()
    sys.stderr.flush()
    return launch(session, binary, cmd, env, prog=prog)


# ----------------------------------------------------------------- the adapter fork

def launch(session: Session, binary: str, cmd: list[str], env: dict, *,
           prog: str = "moxi-comms-claude", ready_wait: float = READY_WAIT,
           exec_=os.execve):
    """Fork the session's adapter, wait for its word, and exec `claude`.

    This process reads its own start time first: it becomes `claude` at the exec,
    keeping its pid, so the adapter takes its handle on this pid after the fork and
    checks it against that start time (`claude_adapter.watch_root`), and a reused pid
    cannot stand in for `claude`. The adapter is forked twice over (its first parent leaves at once),
    so it is never `claude`'s child and is not left a zombie under it, and it runs in a
    session of its own. The wrapper waits for its word (`adapters.word`), at most
    `ready_wait` seconds, and says once that it is waiting when the word hasn't come
    after `word.NOTICE_AFTER`. Any word but `BOUND` ends the launch here, before `claude`
    starts, with its reason on stderr and its exit code: a refusal (the name held by
    another session, or reserved) is `REFUSED`, a daemon that is not running is
    `TEMPFAIL`. No word in `ready_wait` ends it too, with `TEMPFAIL`: `claude` never
    starts under a name the daemon hasn't bound. The wrapper closes its end of the pipe
    and exits, so the adapter's `BOUND`, if it comes, reaches nobody, and the adapter
    stops.

    On Windows, which has no fork and no pid-keeping exec, `spawn_and_wait` does it.

    A headless launch writes its brief first, and execs turns' Claude host (`binary`,
    `cmd` its line) holding a lifeline: a pipe made before the fork whose write end only
    the adapter keeps (close-on-exec, so nothing it starts holds it) and whose read end
    the host gets (`moxi.proc.exec_env`). The host ends when the adapter does, by any
    death."""
    if session.headless:
        session.write_brief()
    who = qualify(session.name, session.scope) if session.name else "the session"
    return hosted_wrapper.launch(
        session, binary, cmd, env,
        adapter_process=lambda harness_pid, handle, ready_fd: _adapter_process(
            session, env, harness_pid, handle, ready_fd),
        who=who, prog=prog, ready_wait=ready_wait, exec_=exec_,
        spawn_and_wait=lambda: spawn_and_wait(
            session, binary, cmd, env, prog=prog, ready_wait=ready_wait))


def _adapter_process(session: Session, env: dict, harness_pid: int, handle,
                     ready_fd: int, *, respawned: bool = False,
                     on_word=None, launched=None,
                     stdin_lifeline: bool = False, tell=None, joined_with=None,
                     on_shim=None, leave=None) -> int:  # pragma: no cover - forked
    """The forked adapter: the session's environment, standard streams to its log, then
    `claude_adapter.serve` until `claude` has ended. `respawned` is a new adapter for a
    session whose adapter is gone (`respawn`). `on_word(code, reason)` is called with
    every word before it is told (a respawn's `note_writer`).

    At its end the adapter removes the session's directory (the roster memory's) and
    sweeps its claim socket. A respawned one does so only once `claude` has ended: one
    that ends while `claude` runs, its bind refused, leaves the directory and its memory
    for the adapter that binds next.

    `launched()` names the process the wrapper ran (Windows; None: the root itself).
    With `stdin_lifeline` fd 0 is the wrapper's lifeline and is left as it is.

    A joined session's adapter (`joined`) gives its word through `tell(code, reason)`
    instead of `ready_fd`, and its claim carries `joined_with`; `on_shim(shim)` is called
    with its shim before it serves. Its `leave` event, once set, ends it as the end of
    `claude` would."""
    import logging

    log_path = session.log_path()
    hosted_wrapper.adapter_stdio(env, log_path, stdin_lifeline=stdin_lifeline)

    from . import claude_adapter
    from .respawn import write_note
    tell = tell or teller(ready_fd)

    def say(code: str, reason: str = "") -> bool:
        if on_word is not None:
            try:
                on_word(code, reason)
            except Exception:                              # noqa: BLE001
                logging.getLogger("comms.claude.respawn").exception(
                    "the session's note could not be written")
        return tell(code, reason)

    try:
        extra = {} if joined_with is None else {
            "joined_with": joined_with, "work_dir": joined_with.get("work_dir")}
        shim = adapter_shim(session, harness_pid, **extra)
        if on_shim is not None:
            on_shim(shim)
        return claude_adapter.serve(shim, harness_pid, handle, say=say,
                                    respawned=respawned, brief=session.brief,
                                    exit_rule=session.exit_rule, launched=launched,
                                    unplaced=lambda line: write_note(session.dir, line),
                                    leave=leave)
    finally:
        say(FAILED, "the adapter ended")
        if (not respawned or claude_adapter.ended(handle)
                or (leave is not None and leave.is_set())):
            # The session has ended: its directory goes with it, and its claim socket
            # if the adapter did not close it.
            from ..claimhold import remove_socket

            shutil.rmtree(session.dir, ignore_errors=True)
            remove_socket(session.claim_socket)


# ------------------------------------------------------------- Windows: spawn and wait

#: How the Windows wrapper starts the session's adapter: this interpreter, the spec as
#: its one argument (`adapter_main`).
ADAPTER_CODE = ("from moxi_comms.adapters.session import adapter_main; "
                "raise SystemExit(adapter_main())")


def _quiet(*_args) -> None:
    """A console signal handler that does nothing: Ctrl-C and Ctrl-Break are the
    program's, never the wrapper's."""


def spawn_and_wait(session: Session, binary: str, cmd: list[str], env: dict, *,
                   prog: str = "moxi-comms-claude",
                   ready_wait: float = READY_WAIT) -> int:     # pragma: no cover - Windows
    """Windows: the wrapper stays for the session as its root. It starts the adapter
    holding a stdin lifeline, waits for its word on the adapter's stdout as `launch`
    waits on its pipe, then starts the program as a plain child in the same console in
    a kill-on-close job (`spawn(lifeline="watch")`), names that launched process on the
    adapter's stdin, waits for it and exits with its code. An adapter that ends while
    the program runs is replaced (`Keeper`). A headless launch's host holds a lifeline
    of its own (`lifeline="fd"`), which the wrapper closes when the adapter ends, so the
    host stops then too. Ctrl-C and Ctrl-Break go to the program:
    the wrapper's own handlers do nothing, and a Python handler isn't passed to a
    child."""
    import json
    import signal
    import subprocess

    from moxi import files as moxi_files
    from moxi import proc as moxi_proc

    for name in ("SIGINT", "SIGBREAK"):
        signal.signal(getattr(signal, name), _quiet)
    root = moxi_proc.identity(os.getpid())
    if root is None:
        print(f"{prog}: the session was not launched: this process could not read its "
              "own start time", file=sys.stderr)
        return moxi_exit.ERROR
    spec = {"key": session.id, "stated": session.stated_id,
            "root": [root.pid, repr(root.started)],
            "exit": list(session.exit_rule.values) if session.headless else None}
    log_path = session.log_path()
    moxi_files.private_dir(log_path.parent)

    def start_adapter(**extra):
        log_fd = _open_log(log_path)
        try:
            return moxi_proc.spawn(
                [sys.executable, "-P", "-c", ADAPTER_CODE, json.dumps({**spec, **extra})],
                lifeline="stdin", stdout=subprocess.PIPE, stderr=log_fd, env=env)
        finally:
            os.close(log_fd)

    adapter = start_adapter()
    who = qualify(session.name, session.scope) if session.name else "the session"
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
        return exit_of(code)
    argv = [binary, *cmd[1:]]
    try:
        launched = moxi_proc.spawn(argv, lifeline="fd" if session.headless else "watch",
                                   env=env)
    except OSError as exc:
        adapter.lifeline.close()
        print(f"{prog}: {binary} could not be started: {exc}", file=sys.stderr)
        return moxi_exit.ERROR
    started = moxi_proc.identity(launched.pid)
    named = f"{launched.pid} {repr(started.started) if started else '-'}\n".encode()

    def name_launched(proc) -> None:
        try:
            proc.stdin.write(named)
            proc.stdin.flush()
        except OSError:
            pass                                # the adapter has ended; the program runs on

    def respawn(stopped_at: str):
        new = start_adapter(respawn=stopped_at)
        name_launched(new)
        return new

    name_launched(adapter)
    keeper = Keeper(session.id, respawn, log_path=log_path, note_dir=session.dir)
    adapters = [adapter]
    try:
        while launched.poll() is None:
            if adapter is not None and adapter.poll() is not None:
                if session.headless:
                    # The host ends when its adapter does, by any death.
                    launched.lifeline.close()
                    break
                adapter = keeper.lost(f"{time.time():.0f}", ended=adapter)
                if adapter is not None:
                    adapters.append(adapter)
            if keeper.take_ask():
                if adapter is None:
                    adapter = keeper.asked()
                    if adapter is not None:
                        adapters.append(adapter)
            time.sleep(WRAPPER_POLL_S)
        return launched.wait()
    finally:
        launched.lifeline.close()
        for each in adapters:
            each.lifeline.close()


#: How often the Windows wrapper reads whether its program or its adapter has ended.
WRAPPER_POLL_S = 0.2
#: The logger name of the Windows wrapper's lines in the session's log.
WRAPPER_LOG = "comms.claude.wrapper"


class Keeper:
    """Windows: the wrapper replaces its session's adapter when it is lost while the
    program runs. The wrapper is the session's root, outside the daemon's job, and holds
    the session's environment, its root, the launched process and the named id in
    memory, so `start(stopped_at)` starts a new adapter as the launch's (a `Popen` with
    the word's pipe on its stdout), marked a respawn: it holds the session's respawn
    lock and leaves the session's note at its first word. The wrapper writes its lines
    and the new adapter's word to the session's log (`log_path`) and prints nothing:
    the program owns the console. `note_dir` is the session's directory, where its note
    goes.

    No new one is started when the adapter let its claim go (the claim file is gone,
    or is another kind's), or when its bind is refused. At most `RESPAWN_CAP` unattended
    replacements start in `RESPAWN_WINDOW_S`; past that the wrapper replaces it no more
    by itself. A start or prompt can ask for one more through `respawn.ASK`; that start is
    outside the cap, and `asked` re-reads only the claim file and ignores `done`."""

    def __init__(self, key: str, start, *, log_path, note_dir, clock=time.monotonic,
                 word_wait_s: float | None = None):
        from .respawn import WORD_WAIT_S

        self.key = key
        self.start = start
        self.log_path = Path(log_path)
        self.note_dir = Path(note_dir)
        self.clock = clock
        self.word_wait_s = WORD_WAIT_S if word_wait_s is None else word_wait_s
        self._times: list[float] = []
        self._hearers: dict[int, threading.Thread] = {}
        self._words: dict[int, tuple[str, str] | None] = {}
        self.done = False

    def lost(self, stopped_at: str, *, ended=None):
        """The adapter ended while the program runs, at `stopped_at` (epoch seconds): a
        new one, or None when none is started (then or ever again)."""
        from .. import claimfile
        from .respawn import CLAUDE_KIND, RESPAWN_CAP, RESPAWN_WINDOW_S
        from .word import REFUSED, TRY_AGAIN

        ended_word = self.word_of(ended)
        if ended_word is not None and ended_word[0] in (REFUSED, TRY_AGAIN):
            self.say(f"the new comms adapter of claim {self.key} was refused its bind, "
                     "so this wrapper starts none until the session's next start or "
                     "prompt asks for one")
            return None

        if self.done:
            return None
        record = claimfile.read(self.key)
        if record is None or record.get("kind") != CLAUDE_KIND:
            self.done = True
            self.say(f"the comms adapter of claim {self.key} ended and let its claim go; "
                     "no new one is started")
            return None
        who = (record.get("claim") or {}).get("qualified") or "this session"
        now = self.clock()
        recent = [t for t in self._times if now - t < RESPAWN_WINDOW_S]
        why = None
        if len(recent) >= RESPAWN_CAP:
            why = (f"it was replaced {RESPAWN_CAP} times in "
                   f"{RESPAWN_WINDOW_S / 60:.0f} minutes, so its wrapper replaces it no "
                   "more by itself")
        else:
            self._times = [*recent, now]
            self.say(f"the comms adapter of claim {self.key} is gone while the session "
                     "runs; this wrapper starts a new one")
            try:
                new = self.start(stopped_at)
            except OSError as exc:
                why = f"a new one can't be started: {exc}"
        if why is not None:
            self.done = True
            self._stopped(who, why)
            return None
        self._listen(new)
        return new

    def take_ask(self) -> bool:
        """Take one prompt or start's ask from the session directory."""
        from ..listener import take_file
        from .respawn import ASK

        return take_file(self.note_dir, ASK) is not None

    def asked(self):
        """Start the one adapter a prompt or start asked for, outside the cap.

        This re-reads only the claim file and ignores `done`: the cap and a failed start
        stop unattended replacements, while every later prompt may ask once more.
        """
        from .. import claimfile
        from .respawn import CLAUDE_KIND

        record = claimfile.read(self.key)
        if record is None or record.get("kind") != CLAUDE_KIND:
            return None
        who = (record.get("claim") or {}).get("qualified") or "this session"
        self.say(f"the session asked for a new comms adapter of claim {self.key}; this "
                 "wrapper starts one")
        try:
            new = self.start("-")
        except OSError as exc:
            self.done = True
            self._stopped(who, f"a new one can't be started: {exc}")
            return None
        self._listen(new)
        return new

    def _listen(self, proc) -> None:
        if getattr(proc, "stdout", None) is None:
            return
        hearer = threading.Thread(target=self._hear, args=(proc,), daemon=True,
                                  name="comms-claude-respawn-word")
        self._hearers[id(proc)] = hearer
        hearer.start()

    def _hear(self, proc) -> None:
        try:
            heard = await_word(proc.stdout.fileno(), self.word_wait_s)
        finally:
            proc.stdout.close()
        self._words[id(proc)] = heard
        self.say("the new comms adapter gave no word in time" if heard is None else
                 f"the new comms adapter says {heard[0]!r} {heard[1]}".rstrip())

    def word_of(self, proc):
        """The kept word of `proc`, once; None for the launch's original adapter."""
        if proc is None:
            return None
        hearer = self._hearers.pop(id(proc), None)
        if hearer is None:
            return None
        hearer.join()
        return self._words.pop(id(proc), None)

    def _stopped(self, who: str, why: str) -> None:
        """Leave the refusal note before logging the mail-stopped line."""
        from moxi import files as moxi_files

        from .. import listener
        from .respawn import REFUSED_NOTE, write_note

        line = listener.mail_stopped_line(who, why, then=listener.TRIES_AGAIN)
        moxi_files.private_dir(self.note_dir)
        write_note(self.note_dir, line, name=REFUSED_NOTE)
        self.say(line)

    def say(self, text: str) -> None:
        """One line in the session's log, in the adapter's format."""
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")  # noqa: MX7 -- the log's asctime form
        line = f"{stamp} {WRAPPER_LOG} INFO {text}\n"  # noqa: MX7 -- the log's asctime form
        try:
            out = _open_log(self.log_path)
        except OSError:
            return
        try:
            os.write(out, line.encode())
        except OSError:
            pass
        finally:
            os.close(out)


class LaunchedLine:
    """Windows: the adapter's stdin, the wrapper's lifeline, read on a thread from the
    adapter's start. Its first line names the launched process (`launched()`); its end,
    before or after that line, means the wrapper is gone (`gone`)."""

    def __init__(self, fd: int = 0):
        self.pid: int | None = None
        self.gone = threading.Event()
        threading.Thread(target=self._read, args=(fd,), daemon=True,
                         name="comms-claude-lifeline").start()

    def launched(self) -> int | None:
        return self.pid

    def _read(self, fd: int) -> None:
        buf = b""
        try:
            while True:
                chunk = os.read(fd, 256)
                if not chunk:
                    return
                if self.pid is None:
                    buf += chunk
                    if b"\n" in buf:
                        first = buf.split(b"\n", 1)[0].split()
                        try:
                            self.pid = int(first[0]) if first else None
                        except ValueError:
                            self.pid = None
        except OSError:
            return
        finally:
            self.gone.set()


class RootWatch:
    """Windows: the adapter's watch on its session, in the shape of a
    `moxi.proc.Handle`. The session has ended when the root (the wrapper) has ended,
    when the wrapper's lifeline has closed, or when a headless ending asked for it:
    `end` ends only this adapter, and the wrapper, which sees it end, stops the host."""

    def __init__(self, handle, line: LaunchedLine):
        self.handle = handle
        self.line = line
        self._ending = threading.Event()

    def ended(self) -> bool:
        return (self._ending.is_set() or self.line.gone.is_set()
                or self.handle.ended())

    def wait(self, timeout_s: float | None = None) -> bool:
        deadline = None if timeout_s is None else time.monotonic() + timeout_s
        while not self.ended():
            left = 0.1 if deadline is None else min(0.1, deadline - time.monotonic())
            if left <= 0:
                return False
            self.handle.wait(left)
        return True

    def end(self, grace_s: float = 0.0) -> None:
        self._ending.set()

    def close(self) -> None:
        self.handle.close()


def adapter_main(argv=None) -> int:                                 # pragma: no cover
    """Windows: the session's adapter, started by `spawn_and_wait` with its spec (the
    session's key, the id the launch named, the root's pid and start time, a headless
    launch's exit rule) as its one argument. It leaves the console first, so no console
    event reaches it, takes its stdout off fd 1 to tell its word on, reads the launched
    process from its stdin, takes its handle on the root and serves. A spec with
    `respawn` (the old adapter's stop, epoch seconds) is a new adapter the wrapper
    started for a lost one (`Keeper`): it holds the session's respawn lock for its life,
    remakes the session's directory and leaves the session's note at its first word."""
    import contextlib
    import ctypes
    import json

    from moxi import files as moxi_files
    from moxi.proc import Handle

    from .respawn import lock_path, note_writer, session_of

    spec = json.loads((argv if argv is not None else sys.argv[1:])[0])
    ctypes.WinDLL("kernel32").FreeConsole()
    ready_fd = os.dup(1)
    env = dict(os.environ)
    session = session_of(spec["key"], env)
    session.stated_id = spec.get("stated")
    if spec.get("exit") is not None:
        session.exit_rule = headless_mod.parse_exit(spec["exit"], harness="claude")
        session.brief = session.brief_path.read_text(encoding="utf-8")
    stopped_at = spec.get("respawn")
    line = LaunchedLine(0)
    pid, started = int(spec["root"][0]), spec["root"][1]
    with contextlib.ExitStack() as held:
        if stopped_at is not None:
            try:
                held.enter_context(moxi_files.lock(lock_path(spec["key"]), timeout_s=0))
            except moxi_files.LockTimeout:
                teller(ready_fd)(STARTING)
                return 0
            session.write()
        try:
            handle = Handle.open(pid, _started(started))
        except (OSError, ValueError) as exc:
            teller(ready_fd)(FAILED, f"its process could not be watched: {exc}")
            return moxi_exit.ERROR
        on_word = (None if stopped_at is None
                   else note_writer(spec["key"], session.dir, stopped_at))
        return _adapter_process(session, env, pid, RootWatch(handle, line), ready_fd,
                                respawned=stopped_at is not None, on_word=on_word,
                                launched=line.launched, stdin_lifeline=True)


def _started(text: str):
    """A start time as `repr` wrote it: a float, or the text itself."""
    try:
        return float(text)
    except ValueError:
        return text


def adapter_shim(session: Session, harness_pid: int, **extra):
    """The session's `ClaudeShim`: its claim (name, scope, both director lists) keyed by
    the session id, who may steer it and its lead, its claim socket in the session's
    directory with the `claude` process as the claim's root, and its supervisor on. The
    session id is the one the launch named to `claude`, stated from the bind until the
    first look replaces it; an unnamed resume states none. Never an inherited
    `CLAUDE_CODE_SESSION_ID` (a wrapper run inside another session carries that
    session's). A name another session holds is refused, not waited for: the wrapper
    ends that launch before `claude` starts. A headless launch's claim records
    `headless` and its exit rule as `exit`."""
    from ..membership import TREE, root_of
    from .claude_shim import ClaudeShim

    root = root_of(harness_pid, TREE)
    shim = ClaudeShim(name=session.name, scope=None if session.global_ else session.scope,
                      global_=session.global_, project=session.project,
                      directors=session.directors,
                      policy_directors=session.policy_directors,
                      steered_by=session.steered_by, lead=session.lead,
                      autoreconnect=True,
                      session_id="", claim_key=session.id,
                      claim_socket=session.claim_socket,
                      claim_roots=[root] if root else [], listen_claims=True,
                      headless_exit=(session.exit_rule.values if session.headless
                                     else None), **extra)
    shim.session_id = session.stated_id
    shim.WAIT_WHEN_HELD = False
    return shim


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
