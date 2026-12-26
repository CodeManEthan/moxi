"""comms' answer to turns' start count (the group `moxi.turns.start_previews`): what an
agent with a comms name reads of comms at its start, and comms' six message tools.

`preview(request)` takes turns' `PreviewRequest` and gives a list of `StartPart`s, or
None for a session comms gives nothing: one with no name (`request.name`). The name is
qualified with the setting `scope` as a wrapper qualifies it. Which parts a session gets
goes by its harness and the setting `target`, as the launcher sends it through comms'
wrappers:

    harness                         text                     tools
    claude, on every target         start-list               yes
    codex, opencode, every target   launch                   yes
    pi                              none                     yes
    another with an adapter, acp    launch                   yes
    grok, muse on any other target  launch, command line     no
    anything else                   nothing at all

**The text** is built by the code a start runs. On Claude Code it is
`shim_roster.render_snapshot` (what comms' listener answers at a start, through turns'
start list) with the environment its wrapper stamps: the name, the directors, the comms
command and its class, and the tools pair with the dry run's placeholder for the token
(`session.MINTED_AT_LAUNCH`). On the others it is `codex.wrapper_layer_one`, what their
wrapper writes into the session's instructions; the person's own instructions after it
are not comms' text. The form follows the wrapper (`context.layer_one_form`): the tools
form while the daemon serves the tools and the launch carries them, and the form for a
shell that can't reach comms as the wrapper judges it (`codex_wrapper.preview_shell_reach_off`,
including launch config overrides, or `acp_wrapper.SANDBOXED_SHELL`). A launch on turns'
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
preview adds its row as the daemon gives one for a fresh bind of that harness's adapter.
A daemon that isn't there, refuses this comms' version, or answers something comms can't
read as a roster gives what a start gives then: the command line form with the offline
line.

**The tools** are one `tools` part, route `launch`: their names as the agent's tool lists
them (`- mcp__comms` on Codex, `mcp__comms__send` and the rest on every other), and their
definitions as the daemon serves them (`mcp.definitions`), one compact JSON object to a
line. With the daemon on there is a part only when it serves the tools; with it off,
comms' `[mcp] enabled` decides, and the note says so. The daemon gives the settings it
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

import json
import threading
import time
from collections.abc import Mapping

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

#: The launcher's rows the preview reads, each with its default.
_DEFAULTS: dict[str, object] = {
    "config": (),
    "director": (),
    "mode": "",
    "sandbox": "",
    "scope": "",
    "takes_policy_directors": True,
    "target": "terminal",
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
                 asks: bool = False):
    """`info`, the daemon's `agents` answer, with the session's own row in its bindings
    when it isn't there, as the daemon gives it for a fresh bind of `adapter`: its tier
    `standing` when the answer lists a standing row of the name, else `chosen`. An answer
    comms can't read as a roster is given back as it is."""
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
           "seat_mark": None, "unsent_reason": None}
    bindings = sorted([*info["bindings"], row], key=lambda b: str(b.get("qualified")))
    return {**info, "bindings": bindings}


# ----------------------------------------------------------------------------- the parts

def text_of(way: str, request, *, qualified: str, name: str, scope: str, directors,
            policy, answer: _Answer, carries: bool) -> str:
    """comms' start text for a session that gets it `way` (`gives`), by the code its
    start runs."""
    from .adapters import acp, acp_wrapper, codex, codex_wrapper, session, shim_roster
    from .context import BARE_COMMS, layer_one_form, own_comms
    from .mcp.additions import SHELL_REACH_ENV, SHELL_REACH_OFF
    from .scoping import GLOBAL

    settings = request.settings
    env = session.stamped_env(request.env, name=name, scope=scope,
                              global_=scope == GLOBAL, directors=directors,
                              policy_directors=policy)
    if way in (_ACP, _TERMINAL) or _setting(settings, "target") == ACP_TARGET:
        # The ACP and terminal wrappers name this install's own command, with no class.
        comms, path_class = own_comms() or BARE_COMMS, None
    else:
        choice = session._claude_comms(request.env)
        comms = None if choice is None else choice.command
        path_class = None if choice is None else choice.path_class
    if carries:
        session.stamp_tools(env, answer.tools_url, token=session.MINTED_AT_LAUNCH)
    if way == _CODEX:
        if codex_wrapper.preview_shell_reach_off(
                _setting(settings, "sandbox"), _setting(settings, "config"),
                carries_tools=carries):
            env[SHELL_REACH_ENV] = SHELL_REACH_OFF
    elif _setting(settings, "target") == ACP_TARGET:
        mode = _setting(settings, "mode") or None
        if carries and (request.harness, mode) == acp_wrapper.SANDBOXED_SHELL:
            env[SHELL_REACH_ENV] = SHELL_REACH_OFF
    roster = with_own_row(answer.roster, qualified=qualified, name=name, scope=scope,
                          adapter=acp.kind_for(request.harness),
                          asks=way == _TERMINAL)
    if way == _CLAUDE:
        session.stamp_command(env, comms, path_class)
        text, _online = shim_roster.render_snapshot(roster, env=env)
        return text
    return codex.wrapper_layer_one(roster, comms, directors=directors,
                                   policy_directors=policy, form=layer_one_form(env),
                                   path_class=path_class)


def tools_part(request, cfg, answer: _Answer):
    """comms' tools as a `StartPart`, or None for a launch that carries none."""
    from moxi_turns import StartPart

    from . import asks
    from .mcp.additions import CLAUDE_RULES, SERVER
    from .mcp.definitions import definitions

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
    takes_tools = way != _TERMINAL
    answer = read_daemon(daemon_socket(request.env, make=False))
    parts = []
    if way != _PI:
        carries = takes_tools and answer.tools_url is not None
        text = text_of(way, request, qualified=qualified, name=name, scope=scope,
                       directors=directors, policy=policy, answer=answer, carries=carries)
        parts.append(StartPart(
            kind="text", text=text, route=START_LIST if way == _CLAUDE else LAUNCH,
            note=TEXT_NOTE, if_off=CLAUDE_TEXT_IF_OFF if way == _CLAUDE else TEXT_IF_OFF))
    if takes_tools:
        tools = tools_part(request, cfg, answer)
        if tools is not None:
            parts.append(tools)
    return parts


__all__ = ["ACP_TARGET", "CLAUDE_TEXT_IF_OFF", "DAEMON_WAIT_S", "HEADLESS_TARGET", "LAUNCH",
           "START_LIST", "TERMINAL_HOST_HARNESSES", "TEXT_IF_OFF", "TEXT_NOTE", "TOOLS_NOTE",
           "TOOLS_NOTE_OFF", "gives", "preview", "read_daemon", "text_of", "tools_part",
           "with_own_row"]
