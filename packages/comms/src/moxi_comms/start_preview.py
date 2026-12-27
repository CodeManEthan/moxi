"""comms' answer to turns' start count (the group `moxi.turns.start_previews`): what an
agent with a comms name reads of comms at its start, and comms' six message tools.

`preview(request)` takes turns' `PreviewRequest` and gives a list of `StartPart`s, or
None for a session comms gives nothing: one with no name (`request.name`). The name is
qualified with the setting `scope` as a wrapper qualifies it. Which parts a session gets
goes by its harness and the setting `target`, as the launcher sends it through comms'
wrappers:

    harness                         text                     tools
    claude, on every target         start-list               where given
    codex, opencode, every target   launch                   where given
    pi                              none                     where given
    another with an adapter, acp    launch                   where given
    grok, muse on any other target  launch, command line     no
    anything else                   nothing at all

**Served and given** are kept apart as the wrappers keep them. Served is whether comms'
daemon serves the tools; given, whether this agent gets them: served, and the setting
`comms_tools` true (the wrapper's `--comms-tools`), a launch on the ACP host, or an agent
whose shell `adapters.shell_send.answer` doesn't show to send. That is the wrappers' own
test, asked with the launch the launcher's rows describe, turned into what the wrapper
would get: Claude Code's `permission_mode`, `settings`, `tools`, `disallowed_tools`,
`add_dir`, `agent`; Pi's `tools` and `exclude_tools`;
Codex's `sandbox`, `add_dir` and `config`, with the network default served decides
(`codex_wrapper.preview_options`); OpenCode's `agent`, `permission` and `config`; and for
each `extra_flags`. A row the request doesn't hold, or holds as an empty list, is unset.
The folder and the environment are the request's. What the test can't tell gives the
tools here too.

The scratch folder of a previewed launch, where its words files will go, isn't there yet
and is in none of its rows. A request of the launcher's is known by its row
`launch_start`: for one the test takes the path the launch's environment names as the
folder, and adds it where the launcher will, to Claude Code's `add_dir` and to Codex's
writable folders (`_codex_roots`).

**The text** is built by the code a start runs. On Claude Code it is
`shim_roster.render_snapshot` (what comms' listener answers at a start, through turns'
start list) with the environment its wrapper stamps: the name, the directors, the comms
command and its class, and the tools pair with the dry run's placeholder for the token
(`session.MINTED_AT_LAUNCH`), stamped only where the tools are given. On the others it is
`codex.wrapper_layer_one`, what their wrapper writes into the session's instructions;
the person's own instructions after it are not comms' text. The form follows the wrapper
(`context.layer_one_form`): the tools form where the tools are given, and the form for a
shell that can't reach comms as the wrapper judges it (`codex_wrapper.shell_reach_off`
of the previewed thread parameters, or `acp_wrapper.SANDBOXED_SHELL`). A launch on turns'
terminal host gets no tools, so its text is the command line form. The directors are those
of the setting `director` and the machine's policy ones (`directors.effective`), by comms'
config read with `request.env`; only a launch-declared one adds the director's sentence.

**The command line.** The Claude wrapper looks `moxi` up on the `PATH` with no shell
(`session._claude_comms`), and so does the preview, with `request.env`'s `PATH`, for
Claude Code, Codex and OpenCode alike. The Codex and OpenCode wrappers ask the agent's
own shell, which the preview never starts, so on those two the one sentence that names
which comms to run can differ from the start's. The ACP and terminal wrappers name this
install's own command, and so does the preview.

**The roster** is the daemon's `agents` answer. A real start finds the agent itself in
it, since its adapter binds before the session starts, so where its name isn't there the
preview adds its row as the daemon gives one for a fresh bind of that harness's adapter,
with who may steer it and its lead as the adapter's bind tells them (the settings
`steered_by` and `lead`).
A daemon that isn't there, refuses this comms' version, or answers something comms can't
read as a roster gives what a start gives then: the command line form with the offline
line.

**The tools** are one `tools` part, route `launch`: their names as the agent's tool lists
them (`- mcp__comms` on Codex, `mcp__comms__send` and the rest on every other), and their
definitions as the daemon serves them (`mcp.definitions`), one compact JSON object to a
line. With the daemon on there is a part only where it serves the tools and they are
given; with it off, comms' `[mcp] enabled` stands for served, a part needs it and given,
and the note says so. The daemon gives the settings it
used for its descriptions. An offline preview uses the launch's settings.

**A preview changes nothing.** It writes no file, starts no process and no shell, binds no
name, makes no token, sends nothing, prints nothing and logs nothing. It talks to nobody
but comms' daemon on this computer, and only reads there: one connection, its `agents`
and `mcp_endpoint` reads, all of it, the connecting included, within `DAEMON_WAIT_S`. It
never starts the daemon. A busy refusal, a daemon that doesn't answer in time or serves
tools without reporting their description settings, unreadable config, or an invalid
name or director makes the preview raise. Turns shows the row as unknown. Stamps of
another session in `request.env` are scrubbed as a wrapper scrubs them (`session.stamped_env`).
"""

from __future__ import annotations

import functools
import json
import threading
import time
from collections.abc import Mapping
from pathlib import Path

#: How long the preview's reads of the daemon take at most, together, the connecting
#: included, in seconds.
DAEMON_WAIT_S = 1.2

#: The rows' notes, and what the agent misses without the text.
TEXT_NOTE = "how it uses its mail"
TEXT_IF_OFF = "it won't be told how to use its mail"
#: Only Claude Code is told of joins and leaves, at its prompts.
CLAUDE_TEXT_IF_OFF = "it won't be told how to use its mail, or who joins and leaves"
TOOLS_NOTE = "its six message tools"
TOOLS_NOTE_OFF = "its six message tools, once comms runs"

#: The `target` values of the launcher's rows that the preview tells apart: the ACP host,
#: and the one where nobody sits. A named launch on any other target of a tool on turns'
#: terminal host goes through `moxi comms terminal`.
ACP_TARGET = "acp"
HEADLESS_TARGET = "headless"
#: The tools turns' terminal host takes, which the launcher sends through `moxi comms
#: terminal` with a comms name. turns' API offers no list of them to ask.
TERMINAL_HOST_HARNESSES = ("grok", "muse")

#: The row the launcher puts in every request of its own, and no other caller does.
LAUNCH_START = "launch_start"

#: The launcher's rows the preview reads, each with its default.
_DEFAULTS: dict[str, object] = {
    "add_dir": (),
    "agent": "",
    "comms_tools": False,
    "config": (),
    "director": (),
    "disallowed_tools": (),
    "exclude_tools": (),
    "extra_flags": (),
    "lead": "",
    "mode": "",
    "permission": None,
    "permission_mode": "",
    "sandbox": "",
    "scope": "",
    "settings": "",
    "steered_by": "",
    "takes_policy_directors": True,
    "target": "terminal",
    "tools": None,
}

#: turns' two routes (`moxi_turns.StartPart`): text through its start list, and what comms
#: puts in another way. Its API names them in words only.
START_LIST = "start-list"
LAUNCH = "launch"

#: How each harness gets comms' text: through turns' start list, or the wrapper's
#: instructions; and by which wrapper.
_CLAUDE, _CODEX, _OPENCODE, _PI, _ACP, _TERMINAL = (
    "claude", "codex", "opencode", "pi", "acp", "terminal")


def gives(harness: str, target: str) -> str | None:
    """Which way a session of `harness` on `target` gets comms: `claude`, `codex`,
    `opencode`, `pi`, `acp` or `terminal`, as the module's table reads; None for one comms
    gives nothing."""
    from .adapters.acp import HARNESS_KINDS

    if harness == _CLAUDE:
        return _CLAUDE
    if harness in (_CODEX, _OPENCODE):
        return _ACP if target == ACP_TARGET else harness
    if harness == _PI:
        return _PI
    if target == ACP_TARGET and harness in HARNESS_KINDS:
        return _ACP
    if harness in TERMINAL_HOST_HARNESSES and target not in (ACP_TARGET, HEADLESS_TARGET):
        return _TERMINAL
    return None


def _setting(settings: Mapping[str, object], key: str):
    value = settings.get(key)
    return _DEFAULTS[key] if value is None else value


def _names(value) -> list[str]:
    if isinstance(value, str):
        return [value] if value.strip() else []
    return [str(v) for v in value or ()]


# ----------------------------------------------------------------------------- the daemon

class _Answer:
    """What the daemon said: `online` whether it answered the hello in this comms'
    version, `roster` its `agents` answer (None for none), and `endpoint` its tools
    endpoint answer (None when there is no answer)."""

    def __init__(self, *, online: bool, roster=None, endpoint=None):
        self.online = online
        self.roster = roster
        self.endpoint = endpoint

    @property
    def tools_url(self) -> str | None:
        return self.endpoint.url if self.endpoint is not None else None


_OFF = _Answer(online=False)


def read_daemon(socket_path, *, wait_s: float = DAEMON_WAIT_S) -> _Answer:
    """The daemon's `agents` and `mcp_endpoint` reads on one connection, within `wait_s`
    in all, the connecting included. Nothing there, a refused version or a connection that
    ends reads as off. Raises `TimeoutError` when the daemon hasn't answered in `wait_s`,
    and `DaemonError` when it refuses the read because it is busy."""
    deadline = time.monotonic() + wait_s
    got: dict = {}

    def run() -> None:
        try:
            got["answer"] = _ask(socket_path, deadline)
        except BaseException as exc:  # noqa: BLE001 - handed to the caller whole
            got["error"] = exc

    reader = threading.Thread(target=run, name="comms-start-preview", daemon=True)
    reader.start()
    reader.join(max(0.0, deadline - time.monotonic()))
    if "error" in got:
        raise got["error"]
    if "answer" not in got:
        raise TimeoutError(f"comms' daemon didn't answer in {int(wait_s * 1000)} ms")
    return got["answer"]


def _left(deadline: float) -> float:
    return max(0.001, deadline - time.monotonic())


def _ask(socket_path, deadline: float) -> _Answer:
    from moxi import ipc

    from . import wire
    from .adapters.session import endpoint_answer
    from .client import DaemonClient, DaemonError, DaemonOffline, DaemonTimeout

    late = TimeoutError("comms' daemon didn't answer in time")
    try:
        client = DaemonClient(socket_path, timeout=_left(deadline), retry_busy=False).connect()
    except DaemonOffline as exc:
        cause = exc.__cause__
        if isinstance(cause, ipc.Timeout):
            raise late from None
        if isinstance(cause, ipc.RpcError) and cause.code == wire.BUSY:
            raise DaemonError(cause.message, cause.code) from exc
        return _OFF
    try:
        try:
            roster = client.call("agents", timeout=_left(deadline))
        except DaemonTimeout:
            raise late from None
        except DaemonError as exc:
            if exc.code == wire.BUSY:
                raise
            roster = None
        try:
            endpoint = endpoint_answer(client, timeout_s=_left(deadline))
        except DaemonTimeout:
            raise late from None
        except DaemonError as exc:
            if exc.code == wire.BUSY:
                raise
            endpoint = None
    except DaemonOffline:
        return _OFF
    finally:
        client.close()
    return _Answer(online=True, roster=roster, endpoint=endpoint)


def with_own_row(info, *, qualified: str, name: str, scope: str, adapter: str,
                 asks: bool = False, steered_by: str | None = None,
                 lead: str | None = None, directors=(), policy=()):
    """`info`, the daemon's `agents` answer, with the session's own row in its bindings
    when it isn't there, as the daemon gives it for a fresh bind of `adapter`: its tier
    `standing` when the answer lists a standing row of the name, else `chosen`; who may
    steer it (`steered_by`) and its lead where it counts beside its `directors` and
    `policy` ones (`directors.lead_beside`), as the bind tells them, and nothing yet
    told of whether its session takes a message mid-turn. An answer comms can't read as
    a roster is given back as it is."""
    from . import directors as directors_mod

    from .adapters.shim_roster import usable
    from .attribution import TIER_CHOSEN, TIER_STANDING
    from .directory import KIND_AGENT

    if not usable(info) or any(isinstance(b, dict) and b.get("qualified") == qualified
                               for b in info["bindings"]):
        return info
    standing = info.get("standing")
    is_standing = any(isinstance(s, dict) and s.get("kind") == KIND_AGENT
                      and s.get("qualified") == qualified
                      for s in (standing if isinstance(standing, list) else ()))
    row = {"qualified": qualified, "name": name, "scope": scope,
           "tier": TIER_STANDING if is_standing else TIER_CHOSEN, "adapter": adapter,
           "endpoint": None, "endpoint_since": None, "handed": 0, "asks": asks,
           "seat_mark": None, "unsent_reason": None,
           "steered_by": steered_by or None,
           "lead": directors_mod.lead_beside(lead or None, directors, policy),
           "takes_steer": None, "steering_told": True}
    bindings = sorted([*info["bindings"], row], key=lambda b: str(b.get("qualified")))
    return {**info, "bindings": bindings}


# ----------------------------------------------------------------------------- the parts

def text_of(way: str, request, *, qualified: str, name: str, scope: str, directors,
            policy, answer: _Answer, carries: bool, steering=(None, None)) -> str:
    """comms' start text for a session that gets it `way` (`gives`), by the code its
    start runs. `carries` is whether its launch carries the tools (given, and served by
    the daemon that answered); `steering` who may steer it and its lead, as its bind
    tells them."""
    from .adapters import acp, acp_wrapper, codex, session, shim_roster
    from .context import layer_one_form
    from .mcp.additions import SHELL_REACH_ENV, SHELL_REACH_OFF
    from .scoping import GLOBAL

    settings = request.settings
    env = session.stamped_env(request.env, name=name, scope=scope,
                              global_=scope == GLOBAL, directors=directors,
                              policy_directors=policy)
    comms, path_class = _comms_of(way, request)
    if carries:
        session.stamp_tools(env, answer.tools_url, token=session.MINTED_AT_LAUNCH)
    if way == _CODEX:
        from .adapters import codex_wrapper

        options = _codex_options(request, served=answer.tools_url is not None)
        if codex_wrapper.shell_reach_off(options):
            env[SHELL_REACH_ENV] = SHELL_REACH_OFF
    elif _setting(settings, "target") == ACP_TARGET:
        mode = _setting(settings, "mode") or None
        if carries and (request.harness, mode) == acp_wrapper.SANDBOXED_SHELL:
            env[SHELL_REACH_ENV] = SHELL_REACH_OFF
    steered_by, lead = steering
    roster = with_own_row(answer.roster, qualified=qualified, name=name, scope=scope,
                          adapter=acp.kind_for(request.harness),
                          asks=way == _TERMINAL, steered_by=steered_by, lead=lead,
                          directors=directors, policy=policy)
    if way == _CLAUDE:
        session.stamp_command(env, comms, path_class)
        text, _online = shim_roster.render_snapshot(roster, env=env)
        return text
    return codex.wrapper_layer_one(roster, comms, directors=directors,
                                   policy_directors=policy, form=layer_one_form(env),
                                   path_class=path_class)


def _comms_of(way: str, request) -> tuple[str | None, str | None]:
    """The comms command the start text names for `way`, and its class: the ACP and
    terminal wrappers' own command with no class, and the others' as the Claude wrapper
    looks `moxi` up."""
    from .adapters import session
    from .context import BARE_COMMS, own_comms

    if way in (_ACP, _TERMINAL) or _setting(request.settings, "target") == ACP_TARGET:
        return own_comms() or BARE_COMMS, None
    if way == _PI:
        return own_comms(), None
    choice = session._claude_comms(request.env)
    return (None, None) if choice is None else (choice.command, choice.path_class)


def _words(value) -> list[str]:
    """A row's value as words: a list as it is, text as one word, nothing for none."""
    if value is None or value == "":
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        return []
    return [str(v) for v in value]


def _codex_options(request, *, served: bool) -> dict:
    """The thread parameters a previewed Codex launch runs with
    (`codex_wrapper.preview_options`). Raises `codex_wrapper.Refused` for rows the host
    refuses."""
    from . import message_dir
    from .adapters import codex_wrapper

    settings = request.settings
    config = _words(_setting(settings, "config"))
    if (scratch := _launch_scratch(request)) is not None:
        _flag, item = codex_wrapper.option(
            ["shell_environment_policy", "set", message_dir.LAUNCHER_SCRATCH_ENV],
            str(scratch))
        config = [*config, item]
    if roots := _codex_roots(request):
        # Before the row's own items, as the launcher writes them: one of those wins.
        _flag, item = codex_wrapper.option(["sandbox_workspace_write", "writable_roots"],
                                           roots)
        config = [item, *config]
    return codex_wrapper.preview_options(
        _setting(settings, "sandbox"), config,
        served=served, extra=_words(_setting(settings, "extra_flags")))


def _launch_scratch(request) -> Path | None:
    """The scratch folder a launch of the launcher's will have, which isn't there yet when
    it is previewed; None for any other request, whose folder is judged as it is."""
    from . import message_dir

    if LAUNCH_START not in request.settings:
        return None
    return message_dir.launcher_scratch(request.env, must_exist=False)


def _codex_roots(request) -> list[str]:
    """The writable folders a previewed launch gives Codex, as the launcher's Codex
    composer does (`compose.codex.scratch_rows`): its `add_dir` row, then the launch's
    scratch folder. Without that row the person's own list comes first, which the launch's
    would replace; where it can't be read the scratch folder is left out, and so is it
    under a read-only sandbox."""
    settings = request.settings
    given = _words(_setting(settings, "add_dir"))
    scratch = _launch_scratch(request)
    if scratch is None or _setting(settings, "sandbox") == "read-only":
        return given
    if not given:
        own = _codex_own_roots(request)
        if own is None:
            return []
        given = own
    return [*given, str(scratch)]


def _codex_own_roots(request) -> list[str] | None:
    """The person's own `writable_roots`, as the launcher reads them for a launch, or None
    where it can't."""
    from moxi import modules

    from .adapters.shell_send import LAUNCHER_INTERFACE

    found = modules.load("launcher", interface=LAUNCHER_INTERFACE)
    if not found.ok:
        return None
    try:
        user = found.api.compose.codex.user_config(
            request.env, cwd=request.cwd or None,
            profile=request.settings.get("profile") or None)
        return None if user.problem is not None else [str(r) for r in user.writable_roots]
    except Exception:  # noqa: BLE001 - an older launcher, or a config it can't read
        return None


def _claude_flags(request) -> list[str]:
    """A previewed Claude Code launch's own words, from its rows, with the scratch folder
    the launcher adds to its `add_dir`. An empty list is a row nobody set."""
    settings = request.settings
    scratch = _launch_scratch(request)
    add_dirs = [*_words(_setting(settings, "add_dir")),
                *([] if scratch is None else [str(scratch)])]
    flags = [f"--add-dir={add_dir}" for add_dir in add_dirs]
    mode = _setting(settings, "permission_mode")
    if mode:
        flags += ["--permission-mode", str(mode)]
    if _setting(settings, "settings"):
        flags += ["--settings", str(_setting(settings, "settings"))]
    tools = _words(_setting(settings, "tools"))
    if tools:
        flags += ["--tools", ",".join(tools)]
    disallowed = _words(_setting(settings, "disallowed_tools"))
    if disallowed:
        flags += ["--disallowedTools", *disallowed]
    if _setting(settings, "agent"):
        flags += ["--agent", str(_setting(settings, "agent"))]
    return flags + _words(_setting(settings, "extra_flags"))


def _pi_flags(settings) -> list[str]:
    """A previewed Pi launch's own words, from its rows."""
    flags: list[str] = []
    for row, flag in (("tools", "--tools"), ("exclude_tools", "--exclude-tools")):
        listed = _words(_setting(settings, row))
        if listed:
            flags += [flag, ",".join(listed)]
    return flags + _words(_setting(settings, "extra_flags"))


def _opencode_options(settings) -> dict | None:
    """Use the launcher's OpenCode options composer, then apply the host's agent flag."""
    from moxi import modules

    from .adapters.shell_send import LAUNCHER_INTERFACE

    found = modules.load("launcher", interface=LAUNCHER_INTERFACE)
    if not found.ok or _words(settings.get("extra_flags")):
        return None
    try:
        compose = found.api.compose
        values = compose.common.with_defaults("opencode", settings)
        for row in ("config", "permission"):
            if isinstance(values.get(row), str):
                values[row] = [values[row]]
        options = compose.opencode.config_object(values, "host")
    except Exception:  # noqa: BLE001 - unavailable composer or settings we can't compose
        return None
    if agent := values.get("agent"):
        options["default_agent"] = str(agent)
    return options


def gives_tools(way: str, request, *, served: bool):
    """Whether a previewed launch gives its agent comms' tools (given), its wrappers'
    test asked as `shell_send.answer` with the launch its rows describe; False where they
    aren't served, and for a launch on turns' terminal host."""
    from .adapters import shell_send

    settings = request.settings
    if not served or way == _TERMINAL:
        return False
    if _setting(settings, "comms_tools") is True:
        return True
    if way == _ACP:
        return shell_send.on_acp_host().needs_tools
    comms, _class = _comms_of(way, request)
    env = dict(request.env)
    answer = functools.partial(shell_send.answer, cwd=request.cwd, env=env, command=comms,
                               files_dir=_launch_scratch(request))
    if way == _CODEX:
        found = answer("codex", options=_codex_options(request, served=served))
    elif way == _OPENCODE:
        options = _opencode_options(settings)
        if options is None:
            return True
        found = answer("opencode", options=options)
    elif way == _CLAUDE:
        found = answer("claude", flags=_claude_flags(request))
    else:
        found = answer("pi", flags=_pi_flags(settings))
    return found.needs_tools


def tools_part(request, cfg, answer: _Answer, *, given: bool = True):
    """comms' tools as a `StartPart`, or None for a launch that carries none: one the
    daemon doesn't serve them to (with it off, `[mcp] enabled` off), or that doesn't
    give them (`given`)."""
    from moxi_turns import StartPart

    from . import asks
    from .mcp.additions import CLAUDE_RULES, SERVER
    from .mcp.definitions import definitions

    if not given:
        return None
    if answer.online:
        if answer.tools_url is None:
            return None
        inputs = answer.endpoint.description_inputs
        if inputs is None:
            raise ValueError("comms' daemon did not report the settings for its tool descriptions")
        expiry, taught = inputs
        note = TOOLS_NOTE
    else:
        if not cfg.mcp.enabled:
            return None
        expiry, taught = cfg.delivery.expiry, asks.taught(request.env)
        note = TOOLS_NOTE_OFF
    names = (f"- mcp__{SERVER}" if request.harness == _CODEX else "\n".join(CLAUDE_RULES))
    later = "\n".join(json.dumps(one, ensure_ascii=False, separators=(",", ":"))
                      for one in definitions(expiry, taught=taught))
    return StartPart(kind="tools", text=names, later_text=later, route=LAUNCH, note=note)


def preview(request) -> list | None:
    """turns' start preview for comms: the text and the tools a launch of `request` gets
    from comms, as the module text says, or None for a session comms gives nothing.
    Changes nothing. Raises for what it can't tell."""
    from moxi_turns import StartPart

    from . import config, directors as directors_mod
    from .paths import daemon_socket
    from .scoping import GLOBAL, NAME_RE, qualify

    name = request.name
    if not name:
        return None
    settings = request.settings
    way = gives(request.harness, str(_setting(settings, "target")))
    if way is None:
        return None
    scope = str(_setting(settings, "scope") or GLOBAL)
    if not NAME_RE.match(name) or not NAME_RE.match(scope):
        raise ValueError("the name or its scope is not one comms takes")
    qualified = qualify(name, scope)
    cfg = config.load(request.env)
    directors, policy = directors_mod.effective(
        _names(_setting(settings, "director")), cfg, own=qualified,
        use_policy=bool(_setting(settings, "takes_policy_directors")))
    lead = str(_setting(settings, "lead") or "").strip()
    steered_by = directors_mod.launch_steered_by(
        str(_setting(settings, "steered_by") or "") or None)
    steering = (steered_by,
                directors_mod.qualify_director(lead, what="lead") if lead else None)
    takes_tools = way != _TERMINAL
    answer = read_daemon(daemon_socket(request.env, make=False))
    # Served, as the wrappers keep it apart from given: the daemon's answer, or, with it
    # off, `[mcp] enabled`.
    served = (answer.tools_url is not None) if answer.online else bool(cfg.mcp.enabled)
    given = takes_tools and gives_tools(way, request, served=served)
    parts = []
    if way != _PI:
        carries = given and answer.tools_url is not None
        text = text_of(way, request, qualified=qualified, name=name, scope=scope,
                       directors=directors, policy=policy, answer=answer, carries=carries,
                       steering=steering)
        parts.append(StartPart(
            kind="text", text=text, route=START_LIST if way == _CLAUDE else LAUNCH,
            note=TEXT_NOTE, if_off=CLAUDE_TEXT_IF_OFF if way == _CLAUDE else TEXT_IF_OFF))
    if takes_tools:
        tools = tools_part(request, cfg, answer, given=given)
        if tools is not None:
            parts.append(tools)
    return parts


__all__ = ["ACP_TARGET", "CLAUDE_TEXT_IF_OFF", "DAEMON_WAIT_S", "HEADLESS_TARGET", "LAUNCH",
           "START_LIST", "TERMINAL_HOST_HARNESSES", "TEXT_IF_OFF", "TEXT_NOTE", "TOOLS_NOTE",
           "TOOLS_NOTE_OFF", "gives", "gives_tools", "preview", "read_daemon", "text_of",
           "tools_part", "with_own_row"]
