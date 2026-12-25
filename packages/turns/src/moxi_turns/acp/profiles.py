"""ACP harness profiles: the differences the shared host does not guess."""

from __future__ import annotations

import os
import secrets
import shutil
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any


if TYPE_CHECKING:
    from moxi_turns.additions import McpServer
    from moxi_turns.guards import On


Command = Callable[[Mapping[str, object], Mapping[str, str]], tuple[str, ...]]
PromptContext = Callable[[str | None], str]
Extension = Callable[[Any, Mapping[str, object]], object]
Steer = Callable[[str, str], tuple[str, Mapping[str, object]]]


@dataclass(frozen=True)
class Sessions:
    """The session lifecycle calls a profile offers.

    A field left as None is read from the agent's capabilities at start.
    """

    resume: bool | None = None
    load: bool | None = None
    close: bool | None = None
    clear: bool = True


McpReference = Callable[[str, "McpServer"], Mapping[str, object] | None]


@dataclass(frozen=True)
class Mcp:
    """How Moxi's MCP servers reach this harness's sessions (`moxi_turns.acp.mcp`).

    `reference` is the harness's own form for a server: the entry it takes in
    `mcpServers` naming the token's variable, never its value, an empty mapping where the
    profile carries the server outside `mcpServers` (a process config), or None where it
    has no form for that server. `bridge` says the harness passes its environment to a
    stdio MCP server, so `moxi-turns-mcp-bridge` can read the token's variable there.
    `stdin` says a probe showed the harness keeps the params of the calls that carry
    `mcpServers` in memory or in files only the person can read, so the token's value may
    go on the agent's stdin as the last step before the server is skipped; off until a
    harness's probe passes. `shell_filter` says the harness keeps a token variable out of
    the shells the model runs."""

    reference: McpReference | None = None
    bridge: bool = True
    stdin: bool = False
    shell_filter: bool = False


class HookUnplaced(Exception):
    """Why a launch's hooks can't be placed, in words for the person."""


class NotInstalled(ValueError):
    """Why a harness's command is not installed here, in words for the person."""


@dataclass(frozen=True)
class HookLaunch:
    """What a hook path reads of one launch: the agent's environment, the hook folder the host
    may write in, each hook as (event, command, timeout in seconds), and the session folder."""

    env: Mapping[str, str]
    hooks_dir: str
    commands: tuple[tuple[str, str | list[str], int], ...]
    cwd: str = ""
    #: The `moxi.ipc` hook-server name, for a process hook that identifies its host.
    hooks_name: str | None = None
    #: The tools the process's own pre-tool hook judges; None places no such hook.
    pre_matcher: str | None = None
    #: A value made new for each launch, for a hook path that names its hooks per launch.
    token: str = field(default_factory=lambda: secrets.token_hex(8))

    @property
    def state_dir(self) -> str:
        """The hook folder under its older name, kept for harness profiles."""
        return self.hooks_dir


@dataclass(frozen=True)
class HookPath:
    """How turns' command hooks reach a harness for one launch. `place` returns the flags
    that name them, or raises `HookUnplaced`; `systems` holds the `sys.platform` values
    they were proved on, `shell` the shell that runs them (`hookcmd.form_command`), and
    `events` the hooks to place, `check` why the placed hooks would not run now,
    `render` their harness-specific output, and `snapshot`, where present, the placed file
    the host compares after launch. `remove` takes away what `place` made, when the
    launch ends; `protects` says why a call is refused for reaching what `place` made,
    from the call's tool and its input as the guards read it."""

    systems: tuple[str, ...]
    place: Callable[[HookLaunch], tuple[str, ...]]
    shell: str = "posix"
    pre: bool = True
    after: bool = False
    events: tuple[str, ...] = ("SessionStart", "PreToolUse")
    check: Callable[[HookLaunch], str | None] | None = None
    render: Callable[[str, dict], str | None] | None = None
    snapshot: Callable[[HookLaunch], bytes] | None = None
    remove: Callable[[HookLaunch], None] | None = None
    protects: Callable[[HookLaunch, str, Mapping[str, object]], str | None] | None = None


@dataclass(frozen=True)
class ProcessLaunch:
    """What a profile's `process_config` reads of one launch, before the agent starts:
    the agent's `argv`, its `cwd` and `env`, the host's instructions file, Moxi's MCP
    servers by name and the guard table's entries."""

    argv: tuple[str, ...]
    cwd: str
    env: Mapping[str, str]
    instructions: Path | None = None
    runtime_dir: Path | None = None
    servers: Mapping[str, McpServer] = field(default_factory=dict)
    guards: tuple = ()
    #: The mode the session is judged in, where it is not the one the launch opens in.
    mode: str | None = None
    #: The profile command before the launch's agent arguments were appended.
    command: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProcessConfig:
    """A process-wide config for one launch: the variables to take out of the agent's
    environment (`unset`), then those to set (`env`). `forced` holds the permissions set
    to ask only so the guards see the call, by the harness's agent; `unforced` each tool a
    guard covers that has no such ask, with why. `start_deadline` is the monotonic time the
    whole start must be done by, where it needs longer than the usual 30 seconds a step;
    `start_waiting` is the line said once a step has taken five seconds and
    `start_timeout_failure` the reason given past the deadline. `plugin_contact` is a path
    and a random value the agent's plugin must write before the host opens a session, and
    with one the plugin judges every call; `plugin_failure` is the refusal when it does
    not. `free` holds the forced permissions no agent the session can run asks for or
    denies any part of, and `initialize_check` reads `initialize`'s agent info and gives
    the reason to refuse the launch, or None."""

    env: Mapping[str, str] = field(default_factory=dict)
    unset: tuple[str, ...] = ()
    forced: Mapping[str, frozenset[str]] = field(default_factory=dict)
    unforced: Mapping[str, str] = field(default_factory=dict)
    start_deadline: float | None = None
    start_waiting: str | None = None
    start_timeout_failure: str | None = None
    plugin_contact: tuple[Path, str] | None = None
    plugin_failure: str | None = None
    free: frozenset[str] = frozenset()
    initialize_check: Callable[[Mapping[str, object]], str | None] | None = None
    #: A per-launch answer where guard completeness depends on the effective harness
    #: config (Codex's terminal-shell switch). None keeps the profile's declaration.
    pre_tool_complete: bool | None = None
    #: A line said at launch when that answer needs explaining.
    guard_warning: str | None = None


@dataclass(frozen=True)
class GuardReach:
    """What the guards that are on can judge on a harness: `note` says which calls no guard
    sees there, `refuse` why a session is refused, for a guard that a setting of the
    person's keeps calls from, and `said` is the launch's one line naming the guards that
    miss calls by the harness's own ways, with the reason."""

    note: str
    refuse: str | None = None
    said: str | None = None


@dataclass(frozen=True)
class Profile:
    """One harness's ACP command and protocol differences."""

    name: str
    title: str
    command: Command
    tested: str
    version_cmd: tuple[str, ...]
    #: Read `version_cmd`'s flags from the resolved launch command, for a profile whose
    #: platform command may name another executable (Muse's Windows batch launcher).
    version_from_command: bool = False
    server_name: str | None = None
    #: Whether an `initialize` answer is this agent's, for one that sends no `agentInfo`.
    is_agent: Callable[[Mapping[str, object]], bool] | None = None
    #: How to sign in, for a launch the agent refuses for want of it.
    sign_in_with: str | None = None
    #: The variables the agent reads an API key from, the one to name first.
    key_env: tuple[str, ...] = ()
    #: Variables the host sets in the agent's environment, over the launch's own, and in
    #: the doctor's version command's.
    spawn_env: Mapping[str, str] = field(default_factory=dict)
    #: The flag that names the agent's own log file, which goes in turns' state folder.
    log_flag: str | None = None
    #: The flag that adds one more folder the session's tools may reach.
    add_dir_flag: str | None = None
    #: The process-wide config the harness reads, made before the agent starts.
    process_config: Callable[[ProcessLaunch], ProcessConfig] | None = None
    #: Whether a permission request is one `process_config` forced, from its answer, the
    #: tool's name and the request's kind; with `subagent=True`, for a request a subagent
    #: sent or that can't be told from one. The host allows such a request once the
    #: call-step guards pass.
    policy_allows: Callable[..., bool] | None = None
    client_meta: Mapping[str, object] = field(default_factory=dict)
    session_meta: Callable[[Mapping[str, object]], Mapping[str, object]] = \
        lambda _launch: {}
    #: The `_meta` at the top of `initialize`'s params, beside `clientCapabilities`.
    initialize_meta: Mapping[str, object] = field(default_factory=dict)
    #: The key of a new session's `_meta` that takes the start context and the
    #: instructions as one text, start context first, in place of where `start_context` and
    #: `instructions` put them; an empty text sends no key. A resume or load puts them
    #: where those two say, and one they say is `meta` goes under the key there too. A
    #: tuple names a key nested in `_meta`, outermost first.
    rules_meta_key: str | tuple[str, ...] | None = None
    #: Whether `modes` are set as each session opens and not by an option: each value is
    #: the field of the session's `_meta` the host sets true on every session/new, resume
    #: and load of a launch in that mode, or empty for none. The host reads no mode back.
    modes_at_open: bool = False
    #: How the host stops one background shell of a session it leaves at a `clear` with
    #: `stop_shells`: the call's method and params from the session's id and the shell's,
    #: and the reader of its answer, None for a shell stopped or gone, else why it is left.
    #: With it the host offers `stop-shells`.
    stop_shell: tuple[Callable[[str, str], tuple[str, Mapping[str, object]]],
                      Callable[[object], str | None]] | None = None
    #: Why the guards can't be shown to see every call with the prompts off, in plain words,
    #: where the harness has a way past them; the launcher's refusal of prompts off says it.
    prompts_off_gap: str | None = None
    #: Whether this agent takes systemPrompt.content as ACP content blocks rather than text.
    system_prompt_blocks: bool = False
    #: Where the instructions file goes: `session`, `first-prompt`, `process-config`,
    #: `meta`, under `rules_meta_key` on every session the host opens, new or reopened, or
    #: `none`, where the harness has no channel and a launch that brings some is refused.
    #: `start_context` takes the same words but `process-config`, and `hook`.
    instructions: str = "session"
    start_context: str = "session"
    prompt_context: PromptContext = lambda _sign_in: "inline"
    self_start: bool = False
    #: Whether Cancel can't stop a turn the agent began: `session/cancel` ends only a
    #: prompt in flight, so the agent's own work may go on. On such a turn the chat says so
    #: in one line at its first Cancel, and that Release ends the turn.
    cancel_spares_own_work: bool = False
    #: The update that ends a turn the agent began, by its `sessionUpdate`.
    idle_signal: str | None = None
    #: The notification `idle_signal` comes in, when it is not `session/update`.
    idle_method: str | None = None
    #: A plain prompt sent while a turn runs joins it: the running prompt returns first,
    #: and the steer's own request when the work ends.
    steer_prompt: bool = False
    #: The prompt text that compacts the conversation, where the harness takes one.
    compact_prompt: str | None = None
    #: The mode a launch that names none is set to.
    default_mode: str | None = None
    #: A load, a resume or a clear puts the options back to the harness's defaults, so the
    #: host sets the person's picks again after each.
    keeps_options: bool = False
    late_grace_ms: int = 2000
    sessions: Sessions = field(default_factory=Sessions)
    hooks: object | None = None
    #: A process-wide hook path owns every session its private agent process opens.
    hooks_all_sessions: bool = False
    own_cli: tuple[str, str] | None = None
    #: The program to name for the person's own CLI, from where it was found on `PATH`.
    own_cli_program: Callable[[str], str] | None = None
    bundled_command: tuple[str, ...] | None = None
    mcp: Mcp = field(default_factory=Mcp)
    #: The harness's own tool name for one tool call, or None to match `calls.acp`.
    tool_name: Callable[[Mapping[str, object]], str | None] | None = None
    #: Whether the harness names a call's tool only as the title of the call's first
    #: `tool_call` update, and not in its permission request.
    names_call_by_title: bool = False
    #: A call's input as the guards read it, from its tool name and what the harness gave
    #: in its permission request or in turns' own hook. A plugin's call is read as it is.
    tool_input: Callable[[str, Mapping[str, object]], Mapping[str, object]] | None = None
    #: The subagent a call belongs to, where the harness sends it under its parent's session.
    call_agent: Callable[[Mapping[str, object]], str | None] | None = None
    #: The ACP kind of a call by the harness's tool name, for the guards matched by kind.
    tool_kind: Callable[[str], str] | None = None
    #: What the doctor says about the calls the guards don't see.
    guard_note: str | None = None
    #: The harness version whose tool names and permission behavior the guard note lists.
    guard_list_tested: str | None = None
    #: A pre-launch guard refusal the doctor can read in its own environment.
    guard_check: Callable[[ProcessLaunch], str | None] | None = None
    #: The line naming the guards whose tools turns doesn't know on the harness, or None.
    guard_unknown: Callable[[ProcessLaunch], str | None] | None = None
    #: The covered tools no permission request can be judged for by the harness's version
    #: given (None where it couldn't be read), with why, and whether turns' plugin judges
    #: them in such a launch.
    guard_gaps: Callable[[ProcessLaunch, str | None],
                         tuple[Mapping[str, str], bool]] | None = None
    #: What the guards cannot judge under the person's environment, or None.
    guard_gap: Callable[[Mapping[str, str], tuple[str, ...]], str | None] | None = None
    #: The tool name a question is judged as at the ask step.
    question_tool: str | None = None
    #: What a deny answers when no `reject_once` option is offered.
    reject_fallback: str = "cancelled"
    #: Whether the pre-tool hook sees every call and a deny stops it.
    pre_tool_complete: bool = False
    #: Whether tests showed, on the pinned version, that the guards still see every call
    #: where nobody is asked: text sent as the page's can't drop or bypass the guard hook,
    #: a call left over from before a clear is judged, a hook or ping program lost between
    #: turns stops the next prompt, and none runs unjudged when the hook is lost in the
    #: middle of a turn. With `pre_tool_complete`, it lets the launcher run an unattended
    #: launch in a mode of `no_ask_modes` without `--off-posture`.
    prompts_off_proved: bool = False
    #: The launcher's mode values in which the harness asks nobody before a tool runs.
    no_ask_modes: tuple[str, ...] = ()
    #: What the guards that are on can judge in a session in a folder, with an environment,
    #: for a harness that asks over ACP only for some of its calls.
    guard_reach: Callable[[Iterable[On], str, Mapping[str, str]], GuardReach] | None = None
    #: Why a session in a folder, with an environment, runs off the default posture by a
    #: file the harness reads; None when it doesn't. The launcher asks before a launch, and
    #: the host before each session it opens.
    off_posture: Callable[[str, Mapping[str, str]], str | None] | None = None
    #: Rows the doctor adds for an installed harness, by name.
    doctor_notes: Mapping[str, str] = field(default_factory=dict)
    #: An idle accepted form is cancelled at the harness and sent as turns' next prompt.
    idle_question_prompt: bool = False
    #: The names the harness's hook gives the tools of each ACP kind, where a guard that
    #: names only kinds is judged at the hook.
    kind_tools: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    #: On which systems the hooks were seen to judge which calls, where that isn't every
    #: kind of call on each of them.
    hook_proof: str | None = None
    #: Kinds of work the harness never reports over ACP; they never keep it busy.
    agents: tuple[str, ...] = ()
    #: Private incoming methods, keyed by method name. The profile owns their wire shapes;
    #: the shared host supplies the session mechanics they call.
    extensions: Mapping[str, Extension] = field(default_factory=dict)
    #: A private mid-turn steer, as its method and params.
    steer: Steer | None = None
    #: Private live-agent list methods and readers of their answers.
    agent_lists: Mapping[str, Callable[[object], Iterable[Any]]] = field(default_factory=dict)
    #: Plain lines said by every launch of this profile.
    launch_notes: tuple[str, ...] = ()
    #: The harness whose reading of `@` names (`moxi.mentions`) the host writes plain in
    #: every text but one typed on the page; None sends each text as it is.
    mentions: str | None = None
    #: Private session events, keyed by method name: what each tells the host of the main
    #: loop's turn and the subagents, and the subagent it is about, or None.
    signals: Mapping[str, Callable[[Mapping[str, object]],
                                   tuple[str, str | None] | None]] = field(default_factory=dict)
    #: The launcher's `session_mode` values, loosest first, each with the harness's own.
    modes: Mapping[str, str | Mapping[str, str]] = field(default_factory=dict)
    #: Whether the host sets the model again after a session opens.
    resend_model: bool = False
    #: The one exception to the rule that the offered list decides: a launch's model the
    #: harness doesn't list is set all the same, and the read-back alone says whether it
    #: was taken. Copilot doesn't list every model of a person's own provider.
    sets_unlisted_model: bool = False
    #: How long the harness may take to open a session, in seconds, where it needs longer
    #: than any other step of a start.
    open_timeout_s: float | None = None
    #: The subagent an update belongs to, where the harness marks it on the update.
    agent_of: Callable[[Mapping[str, object]], str | None] | None = None
    #: The subagent record an update or a tool call carries, where the harness marks one:
    #: the subagent's id, its title or None, and the id of the session that spawned it.
    child_of: Callable[[Mapping[str, object]],
                       tuple[str, str | None, str] | None] | None = None
    #: What an update says of the harness's retry of a failed model request: None for no
    #: such mark, `over` once the retry is under way, or the attempt's number and the
    #: failure's message.
    retry_of: Callable[[Mapping[str, object]], tuple[int, str] | str | None] | None = None
    #: The fields that differ for the agent `initialize` reports, from its `agentInfo`, by
    #: field name: the host sets them once, right after it reads that answer and before it
    #: offers its capabilities. Nothing differs where it returns none.
    agent_fields: Callable[[Mapping[str, object]], Mapping[str, object]] | None = None
    #: The subagent a main agent's tool call starts, from what the call's updates said of it
    #: so far: the subagent's id and its title or None; None for any other call.
    child_started: Callable[[Mapping[str, object]],
                            tuple[str, str | None] | None] | None = None
    #: Whether the harness tells of a subagent only during the prompt that started it: at
    #: the prompt's response, and when a turn the agent began is released, each call of a
    #: subagent still open reads `unknown`, and a question that names no call is shown under
    #: the one listed subagent whose title starts its message.
    children_told_in_prompt: bool = False
    #: Whether the agent's plugin may write its mark after `initialize` has answered: the
    #: host then opens the session and looks for the mark until the start's deadline, and
    #: sends no prompt and announces no session before it is there, whole.
    plugin_mark_late: bool = False
    #: Whether a tool call starts a subagent that may outlive it.
    starts_background: Callable[[Mapping[str, object]], bool] | None = None
    #: Why a launch is refused, from its values and its sign-in kind, or None.
    launch_rule: Callable[[Mapping[str, object], str | None], str | None] | None = None
    #: Why a session can't be resumed now, from its id and environment, or None.
    before_resume: Callable[[str, Mapping[str, str]], str | None] | None = None
    #: Whether an error means the harness took no prompt because it is still busy.
    is_busy: Callable[[Exception], bool] | None = None
    #: Whether an update says nothing about the agent's work (a hook's own run).
    is_noise: Callable[[Mapping[str, object]], bool] | None = None
    #: Why the harness refused to open a session, in plain words, or None.
    refused: Callable[[Exception], str | None] | None = None
    #: What each exit code of the agent means.
    exit_codes: Mapping[int, str] = field(default_factory=dict)
    #: What may keep MCP servers from starting, given the flags passed to the agent.
    mcp_note: Callable[[tuple[str, ...]], str | None] | None = None
    #: The harness's own doctor rows: (name, state, detail).
    doctor_rows: Callable[[Mapping[str, str]], Iterable[tuple[str, str, str]]] | None = None

    @property
    def reads_name(self) -> bool:
        """Whether guards can match the harness's own tool names."""
        return self.tool_name is not None or self.names_call_by_title

    def argv(self, settings: Mapping[str, object], env: Mapping[str, str]) -> tuple[str, ...]:
        """The profile command, with an exact settings override when present."""
        commands = settings["acp.commands"] if "acp.commands" in settings else {}
        if isinstance(commands, dict):
            override = commands.get(self.name)
            if isinstance(override, (list, tuple)) and override \
                    and all(isinstance(word, str) and word for word in override):
                resolved = shutil.which(override[0], path=env.get("PATH"))
                return (resolved or override[0], *override[1:])
        return self.command(settings, env)

    def reach(self, cwd: str, env: Mapping[str, str]) -> GuardReach | None:
        """What the guards now on by `env`'s settings can judge in a session in `cwd`, or
        None for a harness whose every call reaches them."""
        if self.guard_reach is None:
            return None
        from moxi_turns import guards

        return self.guard_reach(guards.load(env=env).on, cwd, env)


_PROFILES: dict[str, Profile] = {}


def register(profile: Profile) -> None:
    """Register a profile. Harness stages call this as their modules load."""
    if profile.name in _PROFILES:
        raise ValueError(f"an ACP profile named {profile.name!r} is already registered")
    _PROFILES[profile.name] = profile


def _load() -> None:
    """Register the profiles turns ships, once."""
    from . import antigravity, codex, copilot, grok, muse, opencode

    for profile in (antigravity.PROFILE, codex.PROFILE, copilot.PROFILE, grok.PROFILE,
                    muse.PROFILE, opencode.PROFILE):
        _PROFILES.setdefault(profile.name, profile)


def get(name: str) -> Profile:
    """The profile named ``name``."""
    _load()
    try:
        return _PROFILES[name]
    except KeyError:
        raise ValueError(f"unknown ACP harness {name!r}") from None


def names() -> tuple[str, ...]:
    _load()
    return tuple(sorted(_PROFILES))


def acp_profile(name: str) -> Profile | None:
    """The profile registered for harness ``name``, or None: the lookup turns' API gives
    another module, which reads a missing profile as a target it can't launch."""
    _load()
    return _PROFILES.get(name)


@dataclass(frozen=True)
class CallGuards:
    """The call-step guards that are on for a harness's ACP launch, by id: `judging`, those
    that judge its calls at its pre-tool hook, and `asks_only`, those that name only ACP
    kinds of call its hook gives no kind for, so they judge a call only when the harness
    asks about it."""

    judging: tuple[str, ...] = ()
    asks_only: tuple[str, ...] = ()


def acp_call_guards(name: str, env: Mapping[str, str] | None = None) -> CallGuards:
    """The call-step guards an ACP host for harness ``name`` would load, as turns' settings
    and the guard switches read in ``env`` (this process's when None) turn them on. A
    harness with no profile has none. Reads only; never raises for a guard that doesn't
    load or compile, which is left out."""
    import re

    from .. import config, guards
    from ..guards.run import entry_for

    profile = acp_profile(name)
    if profile is None:
        return CallGuards()
    settings = config.load(env)
    loaded = guards.load(list(settings[guards.ON_KEY]), env=env)
    hooked = isinstance(profile.hooks, HookPath)
    judging: list[str] = []
    asks_only: list[str] = []
    for on in loaded.on:
        try:
            entry = entry_for(on, name, int(settings[guards.MAX_WAIT_KEY]),
                              reads_name=profile.reads_name, acp_match=True)
        except re.error:
            continue
        if entry is None or entry.step != "call":
            continue
        by_kind = not on.guard.patterns(name) and bool(on.guard.patterns("acp"))
        unseen = hooked and by_kind and (
            profile.tool_kind is None
            or (bool(profile.kind_tools) and entry.by_kind and not any(
                entry.names("", kind) for kind in profile.kind_tools)))
        (asks_only if unseen else judging).append(on.id)
    return CallGuards(judging=tuple(judging), asks_only=tuple(asks_only))


def acp_command(profile: Profile, env: Mapping[str, str]) -> tuple[str, ...]:
    """The command turns' ACP host starts for ``profile``, read as the host reads it: with
    turns' ``acp.commands`` override, from the settings ``env`` names. Raises ValueError,
    naming why, for a harness turns' settings ask ACP v2 of and for an empty command, as
    the host refuses them at start."""
    from .. import config

    settings = config.load(env)
    v2 = settings["acp.v2_harnesses"] if "acp.v2_harnesses" in settings else []
    if isinstance(v2, (list, tuple)) and profile.name in v2:
        raise ValueError(f"the turns settings ask ACP v2 of {profile.name}, but turns has "
                         "only a v1 layer")
    argv = tuple(profile.argv(settings, env))
    if not argv:
        raise ValueError(f"the {profile.name} ACP command is empty")
    return argv


def test_profile(command: tuple[str, ...]) -> Profile:
    """A complete profile for host tests, never registered or shipped as a harness."""
    return Profile(
        name="test-acp",
        title="Test ACP",
        command=lambda _settings, _env: command,
        tested="1.0",
        version_cmd=(command[0], "--version"),
        server_name="moxi-test-acp",
        self_start=True,
        sessions=Sessions(resume=True, load=True, close=True),
    )


__all__ = [
    "GuardReach",
    "HookLaunch",
    "HookPath",
    "HookUnplaced",
    "Mcp",
    "McpReference",
    "NotInstalled",
    "ProcessConfig",
    "ProcessLaunch",
    "Profile",
    "Sessions",
    "acp_command",
    "acp_profile",
    "get",
    "names",
    "register",
    "test_profile",
]
