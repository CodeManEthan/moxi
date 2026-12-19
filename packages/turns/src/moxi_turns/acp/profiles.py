"""ACP harness profiles: the differences the shared host does not guess."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from moxi_turns.additions import McpServer


Command = Callable[[Mapping[str, object], Mapping[str, str]], tuple[str, ...]]
PromptContext = Callable[[str | None], str]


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


@dataclass(frozen=True)
class Profile:
    """One harness's ACP command and protocol differences."""

    name: str
    title: str
    command: Command
    tested: str
    version_cmd: tuple[str, ...]
    server_name: str | None = None
    #: Variables set in the agent's environment, and in the doctor's version command's.
    env: Mapping[str, str] = field(default_factory=dict)
    #: The flag that names the agent's own log file, which goes in turns' state folder.
    log_flag: str | None = None
    #: The flag that adds one more folder the session's tools may reach.
    add_dir_flag: str | None = None
    #: What to do when the agent answers that it is not signed in.
    sign_in_fix: str | None = None
    client_meta: Mapping[str, object] = field(default_factory=dict)
    session_meta: Callable[[Mapping[str, object]], Mapping[str, object]] = \
        lambda _launch: {}
    #: `session`, `first-prompt`, or `none`: the harness has no channel for it. A launch
    #: that brings instructions is refused under `none`, and start context is left out.
    instructions: str = "session"
    start_context: str = "session"
    prompt_context: PromptContext = lambda _sign_in: "inline"
    self_start: bool = False
    idle_signal: str | None = None
    #: A prompt sent while a turn runs joins it: the running prompt returns first, and the
    #: steer's own request when the work ends.
    steer: bool = False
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
    own_cli: tuple[str, str] | None = None
    bundled_command: tuple[str, ...] | None = None
    mcp: Mcp = field(default_factory=Mcp)
    #: The harness's own tool name for one tool call, or None to match `calls.acp`.
    tool_name: Callable[[Mapping[str, object]], str | None] | None = None
    #: A call's input with the fields Moxi's guards read added.
    tool_input: Callable[[str, Mapping[str, object]], Mapping[str, object]] | None = None
    #: The subagent a call belongs to, where the harness sends it under its parent's session.
    call_agent: Callable[[Mapping[str, object]], str | None] | None = None
    #: The guards among the entries given that would miss otherwise askable calls in a
    #: mode and environment, by id, with which calls and why. The host refuses a launch
    #: that has any.
    guard_gaps: Callable[[Iterable, str, Mapping[str, str]], Mapping[str, str]] | None = None
    #: One plain line shown at launch and by the doctor about calls interaction-time
    #: guards cannot inspect.
    guard_notice: str | None = None
    #: What the doctor says of the harness beyond its command and version.
    notes: tuple[str, ...] = ()
    #: The tool name a question is judged as at the ask step.
    question_tool: str | None = None
    #: What a deny answers when no `reject_once` option is offered.
    reject_fallback: str = "cancelled"
    #: Whether the pre-tool hook sees every call and a deny stops it.
    pre_tool_complete: bool = False
    #: Kinds of work the harness never reports over ACP; they never keep it busy.
    agents: tuple[str, ...] = ()
    #: Private methods that open interactions, keyed by method name.
    extensions: Mapping[str, object] = field(default_factory=dict)

    def argv(self, settings: Mapping[str, object], env: Mapping[str, str]) -> tuple[str, ...]:
        """The profile command, with an exact settings override when present."""
        commands = settings["acp.commands"] if "acp.commands" in settings else {}
        if isinstance(commands, dict):
            override = commands.get(self.name)
            if isinstance(override, (list, tuple)) and override \
                    and all(isinstance(word, str) and word for word in override):
                return tuple(override)
        return self.command(settings, env)


_PROFILES: dict[str, Profile] = {}


def register(profile: Profile) -> None:
    """Register a profile. Harness stages call this as their modules load."""
    if profile.name in _PROFILES:
        raise ValueError(f"an ACP profile named {profile.name!r} is already registered")
    _PROFILES[profile.name] = profile


def _load() -> None:
    """Register the profiles turns ships, once."""
    from . import antigravity

    for profile in (antigravity.PROFILE,):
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
    "Mcp",
    "McpReference",
    "Profile",
    "Sessions",
    "acp_command",
    "acp_profile",
    "get",
    "names",
    "register",
    "test_profile",
]
