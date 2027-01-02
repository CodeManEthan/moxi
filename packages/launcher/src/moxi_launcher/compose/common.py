"""What both composers share: the shapes they take and give, the identity block and the
system prompt file, the opening prompt, the child's environment, and the size limits.

Everything here but `write_prompt` is pure: values in, text, argv and environment out.

**The child's environment is scrubbed, then stamped.** From a copy of the caller's
environment every `CLAUDE*` name but the user's own Claude configuration and sign-in
(`CLAUDE_KEEP`), `AI_AGENT`, and every name and prefix the installed modules declare in
`SESSION_ENV` (`moxi.modules.session_env()`) is removed, so a launch made from inside a
session carries none of that session's stamps. The core's `MOXI_RUN_UNIT` mark is also
removed. Then the launch's own
stamps go in: `MOXI_LAUNCHER_REQUEST` always, `MOXI_TURNS_COMMANDS=exit` when turns is
installed, the launch additions' environment, usage's warning mark and notes' directory
when those rows are set, this machine's safety limit on context while it is on
(`safety_stamp`, whatever the launch's `warn_at`), a memory snapshot seat's variables
(`memory_seat`), and `MOXI_LAUNCHER_SCRATCH`, the launch's own scratch folder
(`Context.launch_scratch_dir`), for every harness and target. `TMPDIR`, `TEMP` and `TMP`
stay as the launch's environment has them. The stamps alone are what a launch records and
`preview` shows; the whole environment goes to the child only.

**A value is never cut to fit.** A command line past the system's limit (on Windows the
whole line, elsewhere one word), or a brief, `values_json` or `argv_json` past the launch
log's cap, is refused naming what is too long.
"""

from __future__ import annotations

import getpass
import json
import logging
import os
import re
import stat
import subprocess
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from moxi import files, harnesses, modules, names, paths
from moxi.modules import CLAUDE_KEEP

from .. import catalog, store
from .. import identity as identity_mod
from .. import skills
from ..catalog import COMMS_TOOLS, STEERED_BY, TAKES_POLICY
from ..codex_trust import Trust
from ..folder_trust import GitDirs
from ..grok_config import GROK_CONFIG_ENV, Overlay
from ..listeners import RELAUNCH_ENV, REQUEST_ENV
from ..queue_foreground import QUEUE_JOB_ENV
from ..scratch import SCRATCH_ENV
from ..skills import Skill

if TYPE_CHECKING:
    from .codex import UserConfig as CodexUserConfig

_log = logging.getLogger("moxi.launcher.compose")

#: The first line of the identity block.
HEADER = "--- LAUNCH IDENTITY (stamped at launch) ---"
#: The first line of the launch lines, the values new at each launch, which close the
#: system prompt so the text before them is the same across launches of one seat.
LAUNCH_HEADER = "--- THIS LAUNCH (new at each launch) ---"
_WIDTH = len("start posture: ")

#: The commands every launch with turns grants; `commands(values)` adds those its
#: recycle rows need.
COMMANDS = ("exit",)
#: The launch's keep-warm and recycle-on-expiry options, stamped for a user's own cache
#: subscription to filter by; the launcher's own asks decide by the launch log instead.
KEEP_WARM_ENV = "MOXI_LAUNCHER_KEEP_WARM"
RECYCLE_ON_EXPIRY_ENV = "MOXI_LAUNCHER_RECYCLE_ON_EXPIRY"
#: The identity block's line on a keep-warm launch.
KEEP_WARM_LINE = ("on; subagents of yours and agents you direct at work keep you warm; "
                  'for other work you hand out, open a hold with "moxi launcher keep-warm '
                  'hold <name>" and release it when the work is done')

#: Codex's own location, configuration and sign-in names, as Codex's environment
#: variable reference documents them, with the API key its built-in OpenAI provider
#: reads. A launch never scrubs them.
CODEX_KEEP = frozenset({
    # Where its state lives.
    "CODEX_HOME", "CODEX_SQLITE_HOME",
    # Sign-in.
    "CODEX_API_KEY", "CODEX_ACCESS_TOKEN", "OPENAI_API_KEY",
    "OPENAI_FEDERATION_RULE_ID", "OPENAI_IDENTITY_TOKEN_FILE",
    "OPENAI_WORKLOAD_IDENTITY_CONTEXT",
    # How it connects.
    "CODEX_CA_CERTIFICATE",
})

#: The row a launch's scratch folder is added to, on each harness whose catalog has it.
SCRATCH_ADD_DIR = "add_dir"

#: The two classes of the keep-lists' names and the provider names, for a replay.
RECORDED, CREDENTIAL = "recorded", "credential"

#: The turns interface that exports its fork-parent session stamp.
_TURNS_FORK_INTERFACE = 3
#: The turns interface that gives a session the old-code line its launch stamped.
_TURNS_OLD_CODE_INTERFACE = 10


def _stamp(env: dict[str, str], module: str, interface: int, name: str, value: str) -> None:
    """Stamp `value` under the environment name an optional module exports as `name`.
    Nothing is stamped when the module can't be loaded here: only it reads the variable,
    and a replayed row may still carry a value for a module removed since."""
    found = modules.load(module, interface=interface)
    if found.ok and found.api is not None:
        env[getattr(found.api, name)] = value

#: Each name of the keep-lists (`CLAUDE_KEEP`, `CODEX_KEEP`), and each provider name a
#: recorded switch needs that the scrub never touches, classed once. A name is a
#: `credential` when its value can grant access or route traffic: a token, a key, a
#: secret, a password, or a proxy, endpoint or base URL. Every other name (a directory or
#: path, a user, shell or time-zone name, a region, profile or project name, an on/off
#: switch, a device label) is `recorded`. A launch records a recorded name's value and a
#: replay starts with it; a credential's value is never recorded, and reaches a replay
#: only when the user lists it in `relaunch.pass_env` or `relaunch.director_pass_env`.
ENV_CLASS = MappingProxyType({
    # Claude Code: where the configuration lives.
    "CLAUDE_CONFIG_DIR": RECORDED, "CLAUDE_CODE_PLUGIN_CACHE_DIR": RECORDED,
    "CLAUDE_CODE_PLUGIN_SEED_DIR": RECORDED, "CLAUDE_CODE_TMPDIR": RECORDED,
    # Claude Code: sign-in and the model provider.
    "CLAUDE_CODE_OAUTH_TOKEN": CREDENTIAL, "CLAUDE_CODE_OAUTH_REFRESH_TOKEN": CREDENTIAL,
    "CLAUDE_CODE_OAUTH_SCOPES": RECORDED, "CLAUDE_CODE_API_KEY_HELPER_TTL_MS": RECORDED,
    "CLAUDE_CODE_USE_BEDROCK": RECORDED, "CLAUDE_CODE_USE_VERTEX": RECORDED,
    "CLAUDE_CODE_USE_FOUNDRY": RECORDED, "CLAUDE_CODE_USE_MANTLE": RECORDED,
    "CLAUDE_CODE_USE_ANTHROPIC_AWS": RECORDED,
    "CLAUDE_CODE_SKIP_BEDROCK_AUTH": RECORDED, "CLAUDE_CODE_SKIP_VERTEX_AUTH": RECORDED,
    "CLAUDE_CODE_SKIP_FOUNDRY_AUTH": RECORDED, "CLAUDE_CODE_SKIP_MANTLE_AUTH": RECORDED,
    "CLAUDE_CODE_SKIP_ANTHROPIC_AWS_AUTH": RECORDED,
    "CLAUDE_CODE_SKIP_AWS_CRED_CACHE": RECORDED,
    "CLAUDE_CODE_AWS_CHAIN_RESOLVE_TIMEOUT_MS": RECORDED,
    "CLAUDE_CODE_DISABLE_AUTH_REFRESH_LOCK": RECORDED,
    "CLAUDE_CODE_PROVIDER_MANAGED_BY_HOST": RECORDED,
    # Claude Code: how it connects. The certificate and key are paths to files; the
    # passphrase opens the key.
    "CLAUDE_CODE_CLIENT_CERT": RECORDED, "CLAUDE_CODE_CLIENT_KEY": RECORDED,
    "CLAUDE_CODE_CLIENT_KEY_PASSPHRASE": CREDENTIAL, "CLAUDE_CODE_CERT_STORE": RECORDED,
    "CLAUDE_CODE_PROXY_RESOLVES_HOSTS": RECORDED,
    # Claude Code: security and traffic choices, its commands' wrappers, its shell.
    "CLAUDE_CODE_SUBPROCESS_ENV_SCRUB": RECORDED, "CLAUDE_CODE_SCRIPT_CAPS": RECORDED,
    "CLAUDE_CODE_MCP_ALLOWLIST_ENV": RECORDED,
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": RECORDED,
    "CLAUDE_CODE_SHELL_PREFIX": RECORDED, "CLAUDE_CODE_PROCESS_WRAPPER": RECORDED,
    "CLAUDE_CODE_SHELL": RECORDED, "CLAUDE_CODE_GIT_BASH_PATH": RECORDED,
    # Codex: where its state lives, sign-in, how it connects. The identity token file is
    # a path; the workload identity context may carry the identity itself.
    "CODEX_HOME": RECORDED, "CODEX_SQLITE_HOME": RECORDED,
    "CODEX_API_KEY": CREDENTIAL, "CODEX_ACCESS_TOKEN": CREDENTIAL,
    "OPENAI_API_KEY": CREDENTIAL, "OPENAI_FEDERATION_RULE_ID": RECORDED,
    "OPENAI_IDENTITY_TOKEN_FILE": RECORDED, "OPENAI_WORKLOAD_IDENTITY_CONTEXT": CREDENTIAL,
    "CODEX_CA_CERTIFICATE": RECORDED,
    # Muse: the person's own key, in a child only while `muse.use_api_key` is on.
    "META_API_KEY": CREDENTIAL,
    # The providers the switches above pick: their region, profile, project and resource
    # names, and their keys, tokens and endpoints.
    "AWS_REGION": RECORDED, "AWS_DEFAULT_REGION": RECORDED, "AWS_PROFILE": RECORDED,
    "ANTHROPIC_SMALL_FAST_MODEL_AWS_REGION": RECORDED,
    "CLOUD_ML_REGION": RECORDED, "ANTHROPIC_VERTEX_PROJECT_ID": RECORDED,
    "GOOGLE_CLOUD_PROJECT": RECORDED, "ANTHROPIC_FOUNDRY_RESOURCE": RECORDED,
    "AWS_ACCESS_KEY_ID": CREDENTIAL, "AWS_SECRET_ACCESS_KEY": CREDENTIAL,
    "AWS_SESSION_TOKEN": CREDENTIAL, "AWS_BEARER_TOKEN_BEDROCK": CREDENTIAL,
    "ANTHROPIC_BEDROCK_BASE_URL": CREDENTIAL, "ANTHROPIC_VERTEX_BASE_URL": CREDENTIAL,
    "ANTHROPIC_FOUNDRY_BASE_URL": CREDENTIAL, "ANTHROPIC_FOUNDRY_API_KEY": CREDENTIAL,
    "ANTHROPIC_API_KEY": CREDENTIAL, "ANTHROPIC_AUTH_TOKEN": CREDENTIAL,
    "ANTHROPIC_BASE_URL": CREDENTIAL,
})
#: Provider names classed recorded by their start: Vertex's region for one model.
RECORDED_PREFIXES = ("VERTEX_REGION_",)
#: The profile variables the core's harness rows publish. A selected `profile_dir` sets
#: one of these, and replay records it like the built-in Claude and Codex names.
PROFILE_ENVS = frozenset(row.own_dir_env for row in harnesses.built_in().values()
                         if row.own_dir_env)
#: The switches that send Claude Code to another provider, whose sign-in then comes from
#: that provider's names.
PROVIDER_SWITCHES = ("CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
                     "CLAUDE_CODE_USE_FOUNDRY", "CLAUDE_CODE_USE_MANTLE",
                     "CLAUDE_CODE_USE_ANTHROPIC_AWS")

#: The longest command line Windows takes, whole, in characters, its terminator included.
WINDOWS_LINE = 32_767
#: The longest single word (argument or environment entry) Linux and macOS take, in bytes,
#: its terminator included.
WORD = 128 * 1024


# -- refusals -------------------------------------------------------------------------

class NotYet(catalog.Refused):
    """A launch whose shape needs a flag another module does not take yet."""

    code = "not-yet"


class NoBrief(catalog.Refused):
    """A headless launch with nothing to run."""

    code = "no-brief"


class TooLong(catalog.Refused):
    """A command line past the system's limit. It is refused, never cut."""

    code = "too-long"

    def __init__(self, what: str, size: int, limit: int, unit: str):
        self.size, self.limit = size, limit
        super().__init__(None, f"{what} is {size} {unit}, past the system's limit of "
                               f"{limit}; it is refused, not cut",
                         f"make {what} shorter")


class Unreadable(catalog.Refused):
    """A file a launch names that can't be read."""

    code = "unreadable"


class TurnsAdditions(catalog.Refused):
    """turns could not give a launch its additions (an unknown harness or command, or
    turns' own file that it could not write)."""

    code = "turns-additions"


# -- the shapes -----------------------------------------------------------------------

@dataclass(frozen=True)
class Additions:
    """What turns' launch additions gave one launch: words for the harness's command line,
    variables for its environment, and one note per contributor turns skipped."""

    argv: tuple[str, ...] = ()
    env: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Context:
    """Everything a composer reads besides the resolved values.

    `request_id` and `session_id` are the request's (the session id is Claude's, minted
    when the caller gave none). `mode` is the mode the resolver chose, None to let the
    composer work it out. `modules` is the set of installed modules the launch may
    use. `chosen` names the rows whose value was chosen for this launch, typed or from the
    named preset, for the modes rule. `brief`, `handoff_text` and `instructions` are the
    texts the launch read: the brief (inline or from its file), the handoff file's text and
    the seat's instructions (inline or from their file). `handoff_dir` is the folder the
    identity block names, None without a handoff key; `role_found` is False when the
    `agent` role was asked for and did not resolve. `settings` are the settings the
    launch's own `--settings` gives, as they were read and judged (`catalog.Settings`),
    and `user_settings` their content, which the run file is built from. `plain_trust` records how a plain harness slot
    launch settled its folder trust, `trusted_workspaces` are the directory forms its
    inline settings object carries, and `saved_settings` is the saved object read without
    writing it. `git_dirs` holds a linked worktree's mutually tied paths, and
    `git_line` records those paths or why none were used. `queue_dirs` holds a queued
    round job's scratch folders and `queue_dirs_line` why none was passed, for a plain
    composer's `reach` row. `compaction_enabled` is the
    launcher's setting;
    false makes a composer apply its harness's per-run control. `own_key` names the API key
    variable the run keeps and bills (`own_key.kept`), None when it keeps none.
    `codex_context_window`
    is the launch model's full window read from Codex's models cache, or None when it
    could not be read. `codex_trust` is how a Codex launch settles its
    folder's trust (`codex_trust.Trust`), None to pass only what the `trust_cwd` row
    gives; `pi_trust` is a Pi launch's (`codex_trust.settle_pi`), None to pass nothing.
    `pi_fork_file` is the absolute session file of the session a Pi fork forks, as the
    parent's ready recorded it (`fork.recorded_file`), None when none is recorded.
    `runs_dir` holds the system prompt file and the
    settings run file. `skills` lists every skill the session would see, read when the
    launch has a `skills` row (`skills.installed`), else None; `skills_dir` is the folder
    the hash-named settings file of such a Claude launch goes in. `moxi` is the command
    comms' wrappers run under; `host` turns' host for the launch's harness (Codex's
    or OpenCode's), None when it can't start here. `comms_wrapper` says whether comms
    offers its wrapper for the launch's harness (`presets.comms_wrapper`), `comms_codex`
    and `comms_headless` say whether comms takes
    its Codex wrapper's per-launch settings and its headless flags, and
    `comms_codex_resume` whether that wrapper resumes a thread it is told to (read only
    for a resume), and `comms_codex_instructions` whether it takes the caller's
    instructions file (`presets.comms_codex_instructions`). `comms_has_policy` says
    whether comms has policy directors, so its
    wrappers take `--no-policy-directors` (`presets.comms_has_policy`).
    `comms_steered_by` names the wrappers, by the word after `moxi comms`, that take
    `--steered-by` and `--lead` (`presets.comms_steered_by`), read for a launch with a
    comms name, else empty. `lead` is the launch's lead, the agent that counts as its lead
    where it declares no director, qualified as it was found (`lead.find`); None for a
    launch with none. `comms_tools_wrappers` names the wrappers, by the word after
    `moxi comms`, that take `--comms-tools` (`presets.comms_tools_wrappers`), read for a
    launch with a comms name, else empty. `comms_acp` is the
    set of host options comms' ACP wrapper hands on (`presets.comms_acp_flags`), read for
    an ACP launch with a comms name, else None. `pi_leg` is
    turns' answer to whether it can serve a Pi run's endpoint here
    (`pi_leg_available()`), asked for a headless Pi launch with turns, else None.
    `grok_points` is turns' answer to whether its hook judges a Grok launch's calls
    (`turns.grok_points`, `{"pre", "after", "reason"}`), asked for a Grok launch that
    isn't over ACP, else None.
    `grok_trust_hold` is the line explaining why a saved no or unreadable record
    leaves the folder's trust to Grok, read for a Grok launch outside ACP, else None.
    `grok_overlay` is the read of Grok's shell exclusions for a launch that sets its
    trust variable, including the line the launcher can show.
    `is_windows` picks the command line limit.

    A replay of a stored launch sets the rest. `posture` is the start posture the
    launch lines show in place of the values' own (a relaunch's), which the values,
    and so the new row's `values_json`, never carry; None keeps the values' posture.
    `resume` says the session id is one the launch resumes, not one minted for it.
    `fork_of` is the session id a fork launch forks: the harness starts the launch's
    session from a copy of that session's conversation; `fork_of_name` is the comms name
    that session's launch ran as (`identity.shown`'s form), None when its row names
    none.
    `relaunched` marks a relaunch, whose handoff header says so. `extra_stamps` are
    stamps the replay adds to the option rows' own (`RELAUNCH_ENV`).
    """

    request_id: str
    session_id: str | None = None
    mode: str | None = None
    actor: str = ""
    modules: frozenset[str] = frozenset()
    chosen: frozenset[str] = frozenset()
    project_key: str | None = None
    preset_kind: str | None = None
    preset_name: str | None = None
    brief: str | None = None
    handoff_text: str | None = None
    instructions: str | None = None
    writing_main: Path | None = None
    writing_text: str | None = field(default=None, repr=False)
    writing_pages: tuple[skills.WritingPage, ...] = ()
    writing_invalid_places: tuple[Path, ...] = ()
    writing_drafts_dir: Path | None = None
    #: The launch's environment for reads such as fleet's settings.
    env: Mapping[str, str] | None = field(default=None, kw_only=True)
    #: Fleet's start-row stamp, or the value its API gave for instructions.
    lead_fleet_stamp: str = field(default="1", kw_only=True)
    handoff_dir: str | None = None
    role_found: bool | None = None
    additions: Additions | None = None
    settings: catalog.Settings | None = None
    user_settings: Mapping[str, object] | None = None
    plain_trust: Trust | None = None
    trusted_workspaces: tuple[str, ...] = ()
    saved_settings: Mapping[str, object] = field(
        default_factory=lambda: MappingProxyType({}))
    git_dirs: GitDirs | None = None
    git_line: str | None = None
    queue_dirs: tuple[str, ...] = ()
    queue_dirs_line: str | None = None
    compaction_enabled: bool = True
    #: `relaunch.after_update` as the launch read it: off, no launch is asked to restart
    #: after an update (`option_stamps`).
    relaunch_after_update: bool = True
    own_key: str | None = None
    codex_context_window: int | None = None
    codex_trust: Trust | None = None
    pi_trust: Trust | None = None
    pi_fork_file: str | None = None
    #: The launch's own scratch folder's absolute path (`scratch.place_of`), stamped as
    #: `SCRATCH_ENV`; None stamps nothing.
    launch_scratch_dir: str | None = None
    #: The Codex config layers read for the launch's scratch folder and tool shells
    #: (`codex.UserConfig`), None for other harnesses.
    codex_config: CodexUserConfig | None = None
    runs_dir: str = ""
    skills: tuple[Skill, ...] | None = None
    skills_dir: str = ""
    moxi: str = "moxi"
    host: str | None = None
    #: turns' shared ACP host, for a launch on the `acp` target; None elsewhere.
    acp_host: str | None = None
    #: Whether that host is told the launch allows a permission posture off the default:
    #: the launch's `--off-posture`, or the loosest mode from the person's saved
    #: defaults (`acp_saved_mode`).
    acp_off_posture: bool = False
    #: Whether the launch's mode row holds the person's saved `[defaults]` mode, marked
    #: `mode_from_defaults`, in a launch a person started (`seat_names.is_persons_launch`):
    #: the host then takes it unchosen (`compose.acp.ACP_MODE_VALUES`).
    acp_saved_mode: bool = False
    #: Whether that host is told the launch needs guards at the pre-tool point: one the
    #: prompts-off grant let run in a mode where nothing asks, or a replay of one.
    acp_needs_guards: bool = False
    #: What the launch says of the guards that miss some of the harness's calls over ACP.
    acp_warnings: tuple[str, ...] = ()
    comms_wrapper: bool = False
    comms_codex: bool = False
    comms_codex_resume: bool = False
    comms_codex_instructions: bool = False
    comms_headless: bool = False
    comms_has_policy: bool = False
    comms_steered_by: frozenset[str] = frozenset()
    lead: str | None = None
    comms_tools_wrappers: frozenset[str] = field(default=frozenset(), kw_only=True)
    comms_acp: frozenset[str] | None = None
    pi_leg: bool | None = None
    grok_points: Mapping[str, object] | None = None
    grok_trust_hold: str | None = None
    grok_overlay: Overlay | None = field(default=None, kw_only=True)
    windows: bool = os.name == "nt"
    posture: str | None = None
    resume: bool = False
    fork_of: str | None = None
    fork_of_name: str | None = None
    relaunched: bool = False
    extra_stamps: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    stable_prefix: bool = False
    context_handoff: str | None = None
    queue_stop: str | None = None
    #: A headless queued run's job id, stamped under `QUEUE_JOB_ENV` whatever its rows.
    queue_job: str | None = None
    #: The queue also starts agent runs on targets that don't carry `QUEUE_JOB_ENV`.
    queued: bool = False
    #: A launch on a memory snapshot's seat (`memory_seat.Seat`), whose stamps the option
    #: rows' carry; None for a launch on none.
    seat: Any = None

    def posture_of(self, values: Mapping[str, object]) -> str:
        """The start posture the launch shows: the replay's, else the values' own."""
        if self.posture is not None:
            return self.posture
        return str(values.get("posture") or "")

    @property
    def writing_body(self) -> str | None:
        """The main page, when it has text and fits the launcher's page limit."""
        text = self.writing_text
        return text if text and text.strip() and len(text) <= skills.WRITING_MAIN_CHARS else None

    @property
    def writing_rules(self) -> str | None:
        """The writing text for the launch's system prompt or instructions file."""
        if self.writing_main is None:
            return None
        return skills.writing_start(self.writing_main, self.writing_body,
                                    self.writing_pages, self.writing_drafts_dir)

    def options(self, values: Mapping[str, object]) -> dict[str, str]:
        """The stamps beyond the request's own: the option rows', then the replay's, then
        a memory snapshot seat's (`memory_seat.Seat.stamps`), then a queued run's job
        id, then the launch's scratch folder (`SCRATCH_ENV`). The tracker stamp
        comes from the launch's own row and is absent from a queued run."""
        job = {QUEUE_JOB_ENV: self.queue_job} if self.queue_job else {}
        seat = dict(self.seat.stamps) if self.seat is not None else {}
        scratch = {SCRATCH_ENV: self.launch_scratch_dir} if self.launch_scratch_dir else {}
        writing = {}
        if self.writing_main is not None:
            writing[skills.WRITING_SKILL_ENV] = json.dumps({
                "skill_dir": str(self.writing_main.parent),
                "drafts_dir": str(self.writing_drafts_dir) if self.writing_drafts_dir else None,
            })
        options = option_stamps(values, queue_stop=self.queue_stop,
                                after_update=self.relaunch_after_update,
                                lead_fleet_stamp=self.lead_fleet_stamp)
        env = {**options, **self.extra_stamps, **seat, **job, **scratch, **writing}
        norm = str.upper if self.windows else str
        env = {name: value for name, value in env.items()
               if norm(name) != catalog.TRACKER_ACCESS_ENV}
        if not (self.queued or self.queue_job) and catalog.TRACKER_ACCESS_ENV in options:
            env[catalog.TRACKER_ACCESS_ENV] = options[catalog.TRACKER_ACCESS_ENV]
        return env


@dataclass(frozen=True)
class PromptFile:
    """A run file a launch's harness reads: Claude's system prompt file, or a plain or
    Pi launch's first turn. Where it goes and what it holds."""

    path: str
    text: str


@dataclass(frozen=True)
class SettingsFile:
    """A per-run settings file a launch passes: where it goes and what it holds."""

    path: str
    text: str


@dataclass(frozen=True)
class Composition:
    """One composed launch.

    `argv` is what the target starts; `env` the stamped variables only (the launch records
    these and `preview` shows them), which `environment` lays over the scrubbed caller's
    environment for the child. `prompt` is the opening prompt on the argv, if any; `first`
    the text owed as the first turn once the session is ready, when it is not on the argv.
    `brief` is the brief's text as the launch read it (inline or from its file), which the
    launch log keeps for the sender. `values` are the launch's values as the launch
    records them (`values_json`): the resolved values with the `mode` and the rows
    `not_applied`. `prompt_file` is Claude's system prompt file, and `settings_file` the
    per-run settings file a launch passes, each written before the start;
    `brief_file` the run file a plain or Pi launch's first turn goes in, when it takes
    it in a file, also written before the start. `options_file` is an OpenCode host
    launch's config object file and `instructions_file` its seat text file, each
    written before the start and named on the host's argv. A Codex host launch's
    `instructions_file` holds the seat's instructions alone
    (`codex_instructions_path`). `unset_env` names the variables taken out of
    the child's environment after the scrub (the catalog's `env_remove`, less a key the
    run keeps, `Context.own_key`). `warnings` are
    one line each. `compaction_controlled` is true when the composer applied its
    harness's per-run control for a launch with automatic compaction off. `skills_hash`
    is the SHA-256 of what switches off the skills a launch's `skills` row leaves out
    (Claude's settings file, Codex's override), None without the row. `start_plan` is
    turns' start plan for the session, when a Codex host launch sets a writing skill or
    preview budgets its children's `parent_instructions`. `writing_start` is the
    planned Codex host answer for the seat's instructions and writing rules.
    `launch_start` is what the launcher's start preview reads of the launch
    (`start_preview.LaunchStart`), which only `preview` fills; it is kept out of the
    `repr`. `grok_config` is the size-checked Grok config overlay. Only `child_env`
    adds it to the environment.
    """

    harness: str
    mode: str
    target: str
    argv: tuple[str, ...]
    env: Mapping[str, str]
    values: Mapping[str, object]
    prompt: str | None = None
    first: str | None = None
    brief: str | None = None
    prompt_file: PromptFile | None = None
    settings_file: SettingsFile | None = None
    brief_file: PromptFile | None = None
    options_file: PromptFile | None = None
    instructions_file: PromptFile | None = None
    not_applied: tuple[str, ...] = ()
    unset_env: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    compaction_controlled: bool = False
    skills_hash: str | None = None
    start_plan: Any = None
    writing_start: str | None = field(default=None, repr=False)
    keeps_writing_start: bool = False
    expects_writing_main: bool = False
    launch_start: Any = field(default=None, repr=False)
    #: The memory snapshot seat the launch runs in (`memory_seat.Seat`), None for none.
    seat: Any = None
    codex_config: str | None = field(default=None, repr=False, kw_only=True)
    grok_config: str | None = field(default=None, repr=False, kw_only=True)


# -- values -----------------------------------------------------------------------------

def with_defaults(harness: str, values: Mapping[str, object]) -> dict[str, object]:
    """`values` over the shipped default of every row a user may set for a `harness`
    launch, so a value the resolver left out reads as its default."""
    defaults = {row.name: row.default for row in (*catalog.launcher(),
                                                  *catalog.load(harness))
                if row.settable}
    return {**defaults, **values}


def recorded(harness: str, values: Mapping[str, object], mode: str,
             not_applied: Sequence[str]) -> dict[str, object]:
    """The values a launch records (`values_json`): every value but the rows the
    launcher owns, with the launch's `mode` and the rows `not_applied`."""
    rows = catalog.load(harness).rows
    kept = {name: value for name, value in values.items()
            if not (name in rows and rows[name].owned and name not in catalog.launcher())}
    return {**kept, "mode": mode, "not_applied": list(not_applied)}


def with_launch_scratch(harness: str, mode: str, applied: Mapping[str, object],
                     ctx: Context) -> dict[str, object]:
    """`applied` with the launch's scratch folder (`ctx.launch_scratch_dir`) after its own
    `add_dir` entries, once, where `harness`'s catalog has the row and `mode` takes it;
    as it is otherwise. Composed only: the launch's values never hold it."""
    out = dict(applied)
    row = catalog.load(harness).rows.get(SCRATCH_ADD_DIR)
    if not ctx.launch_scratch_dir or row is None or mode not in row.modes:
        return out
    given = [str(item) for item in out.get(SCRATCH_ADD_DIR) or ()]
    if ctx.launch_scratch_dir not in given:
        given.append(ctx.launch_scratch_dir)
    out[SCRATCH_ADD_DIR] = given
    return out


def cwd_of(values: Mapping[str, object]) -> str:
    """The launch's directory, which the resolver has made absolute."""
    cwd = values.get("cwd")
    if not cwd or not os.path.isabs(str(cwd)):
        raise ValueError(f"a launch needs its directory as an absolute path, not {cwd!r}")
    return str(cwd)


# -- the identity block and the system prompt file --------------------------------------

def identity_block(*, cwd: str, project_key: str | None = None,
                   identity: str | None = None, scope: str | None = None,
                   handoff_dir: str | Path | None = None, agent_role: str | None = None,
                   keep_warm: bool = False) -> str:
    """The identity block a launched session starts with: the lines the same at every
    launch of one seat. A line appears only when it carries a value; `keep warm:` only on
    a keep-warm launch. The values new at each launch are the launch lines
    (`launch_lines`), which `seat_text` puts last."""
    named = identity_mod.shown(identity, scope) if identity else None
    lines = [("project cwd:", cwd), ("project key:", project_key),
             ("identity:", named),
             ("handoff dir:", handoff_dir), ("agent role:", agent_role),
             ("keep warm:", KEEP_WARM_LINE if keep_warm else None)]
    return "\n".join([HEADER, *_labelled(lines)])


def forked_from(fork_of: str, base_name: str | None, identity: str | None) -> str:
    """The `forked from:` line's text for a fork of session `fork_of`, which ran as
    `base_name` (None when its row names none), the fork running as `identity` (both as
    `identity.shown` gives them). It disowns what the fork inherits that was written for
    that session: always its session id, and its name only when it differs from the
    fork's own."""
    if base_name and base_name != identity:
        return (f"session {fork_of}, which ran as {base_name}; any THIS LAUNCH block, comms "
                f"name, roster or recent-sessions list written for {fork_of} or "
                f"{base_name} is that session's, not yours")
    return (f"session {fork_of}; any THIS LAUNCH block or recent-sessions list written for "
            f"{fork_of} is that session's, not yours")


def launch_lines(*, cwd: str | None = None, session_id: str | None, posture: str,
                 identity: str | None = None, fork: str | None = None) -> str:
    """The first-turn lines that vary for each launch: the directory, the session id, the
    comms name (`identity.shown`'s form), the `forked from:` line's text (`forked_from`)
    and the start posture, each when given."""
    lines = _labelled([("project cwd:", cwd), ("session id:", session_id),
                       ("identity:", identity), ("forked from:", fork),
                       ("start posture:", posture)])
    return "\n".join([LAUNCH_HEADER, *lines]) if lines else ""


def with_launch_lines(text: str | None, launch: str) -> str | None:
    """Put per-launch facts after an existing first-turn header."""
    if text is None or not launch:
        return text
    header, separator, rest = text.partition("\n")
    return f"{header}\n{launch}" + (f"{separator}{rest}" if separator else "")


def _labelled(lines: Iterable[tuple[str, object]]) -> list[str]:
    return [f"{label:<{_WIDTH}}{value}" for label, value in lines if value]


#: The suffix of a Codex host launch's instructions run file, after its request id.
CODEX_INSTRUCTIONS_SUFFIX = ".codex.md"
#: The values key a Codex launch records, true, when its seat's instructions went to
#: turns' host as the thread's developer instructions. The seat listener's start row
#: leaves the instructions out of such a launch. Every Codex compose sets it or takes it
#: out, so a replay never carries an earlier launch's.
INSTRUCTIONS_HOSTED = "instructions_hosted"


def seat_text(block: str, instructions: str | None, launch: str = "", *,
              writing: str | None = None) -> str:
    """A launched session's stable system prompt text."""
    parts = [block]
    if instructions and instructions.strip():
        parts.append(instructions.strip())
    if writing:
        parts.append(writing)
    if launch:
        parts.append(launch)
    return "\n\n".join(parts)


def agent_role(role: str | None, *, found: bool | None) -> str | None:
    """The block's agent role line: the role, marked when it was asked for and did not
    resolve."""
    if not role:
        return None
    return role if found is not False else f"{role}, requested, did not resolve"


def prompt_path(runs_dir: str | os.PathLike, request_id: str) -> str:
    """Where a launch's system prompt file goes: `<runs>/<request id>.prompt.md`."""
    return str(Path(runs_dir) / f"{request_id}.prompt.md")


def options_path(runs_dir: str | os.PathLike, request_id: str) -> str:
    """Where an OpenCode host launch's config object file goes:
    `<runs>/<request id>.opencode.json`."""
    return str(Path(runs_dir) / f"{request_id}.opencode.json")


def codex_instructions_path(runs_dir: str | os.PathLike, request_id: str) -> str:
    """Where a Codex host launch's instructions file goes:
    `<runs>/<request id>.codex.md`."""
    return str(Path(runs_dir) / f"{request_id}{CODEX_INSTRUCTIONS_SUFFIX}")


def instructions_path(runs_dir: str | os.PathLike, request_id: str) -> str:
    """Where an OpenCode host launch's instructions file goes:
    `<runs>/<request id>.opencode.md`."""
    return str(Path(runs_dir) / f"{request_id}.opencode.md")


def write_prompt(prompt_file: PromptFile) -> None:
    """Write a launch's prompt run file (Claude's system prompt, or a plain or Pi
    launch's first turn), readable by its owner only, its folder 0700."""
    files.private_dir(Path(prompt_file.path).parent)
    files.atomic_write(prompt_file.path, prompt_file.text, mode=0o600)


# -- the bypass warning's skip key ------------------------------------------------------

#: The suffix of a Claude launch's settings run file, after its request id.
SETTINGS_SUFFIX = ".settings.json"
#: The Claude Code setting that skips its bypass-permissions warning.
SKIP_BYPASS_WARNING = "skipDangerousModePermissionPrompt"
#: The permission mode whose slot launches carry it.
BYPASS = "bypassPermissions"


def settings_path(runs_dir: str | os.PathLike, request_id: str) -> str:
    """Where a launch's settings run file goes: `<runs>/<request id>.settings.json`."""
    return str(Path(runs_dir) / f"{request_id}{SETTINGS_SUFFIX}")


def skip_key_owed(harness: str, values: Mapping[str, object]) -> bool:
    """Whether a launch carries the bypass warning's skip key: a Claude launch into a slot
    whose permission mode, the one its argv passes, is `bypassPermissions`. A terminal
    launch shows the warning to the person who typed it, and a headless one shows none."""
    return (harness == "claude" and values.get("target") == "slot"
            and values.get("permission_mode") == BYPASS)


def without_settings(extra: Sequence[str]) -> list[str]:
    """`extra` with its `--settings` and that flag's value taken out."""
    kept: list[str] = []
    skip = False
    for token in extra:
        if skip:
            skip = False
        elif token == catalog.SETTINGS_FLAG:
            skip = True
        elif not token.startswith(catalog.SETTINGS_FLAG + "="):
            kept.append(token)
    return kept


def settings_arg(value: str) -> str:
    """A `--settings` value as Claude is given it: a JSON object (a value starting with
    `{`) as it is, a settings file's name with `~` expanded, which Claude does not do."""
    if value.lstrip().startswith("{"):
        return value
    return str(Path(value).expanduser())


def settings_content(given: catalog.Settings) -> dict[str, object]:
    """The settings object `given` holds. `Unreadable` when it could not be read."""
    if given.content is None:
        raise Unreadable(catalog.EXTRA, given.problem or f"--settings {given.value} was "
                         "not read", catalog.unread_hint(given.value))
    return dict(given.content)


def settings_file(runs_dir: str, request_id: str,
                  user_settings: Mapping[str, object] | None,
                  managed: Mapping[str, object] | None = None) -> SettingsFile:
    """A launch's settings run file: the user's own settings, when the launch passes
    some, with the launcher's per-run settings laid over them."""
    merged = {**dict(user_settings or {}), **dict(managed or {})}
    return SettingsFile(settings_path(runs_dir, request_id),
                        json.dumps(merged, indent=2, sort_keys=True) + "\n")


def write_settings(settings: SettingsFile) -> None:
    """Write a launch's settings run file, readable by its owner only, its folder 0700."""
    files.private_dir(Path(settings.path).parent)
    files.atomic_write(settings.path, settings.text, mode=0o600)


# -- the opening prompt -----------------------------------------------------------------

def first_turn(by: str, *, brief: str | None = None, handoff: str | None = None,
               handoff_text: str | None = None, posture: str | None = None,
               relaunched: bool = False, handoff_to: str | None = None,
               context_handoff: str | None = None) -> str | None:
    """The text of a launch's first turn, or None when it owes none: the first turn's own
    text (one header line, then the handoff's text and the brief), with the posture line
    second when `posture` is given. The header begins every first turn, so the text is
    never read as a flag or a subcommand; a relaunch's says it was relaunched."""
    from .. import first

    text = first.text(by=by, brief=brief, handoff=handoff or None,
                      handoff_text=(handoff_text or "") if handoff else None,
                      relaunched=relaunched, handoff_to=handoff_to,
                      context_handoff=context_handoff)
    if text is None or not posture:
        return text
    header, _, rest = text.partition("\n")
    return f"{header}\nstart posture: {posture}" + (f"\n{rest}" if rest else "")


#: The folder this user's scratch parent is made in, where there is a uid. Fixed: `TMPDIR`
#: is never read, since one under a folder notes keeps notes for would give every scratch
#: folder a notes home.
SCRATCH_TMP = Path("/tmp")


def scratch_root() -> Path:
    """The folder this user's scratch launches go under: `/tmp/scratch-<uid>`, by the
    numeric uid, one per user, so no other user owns it, and none can move a launch's
    folder out of it and put their own in its place. Where there is no uid (Windows) it is
    `scratch-<user name>` in the user's own temporary folder, `TEMP` or `TMP`."""
    if hasattr(os, "getuid"):
        return SCRATCH_TMP / f"scratch-{os.getuid()}"
    try:
        who = getpass.getuser()
    except Exception:  # noqa: BLE001  (no name to be had: one folder for all)
        who = "user"
    who = re.sub(r"[^A-Za-z0-9._-]", "_", who) or "user"
    temp = (os.environ.get("TEMP") or os.environ.get("TMP")
            or str(Path.home() / "AppData" / "Local" / "Temp"))
    return Path(os.path.abspath(temp)) / f"scratch-{who}"


_PLAIN_NAME = re.compile(r"[A-Za-z0-9._-]+")


def plain_name(name: str) -> bool:
    """Whether `name` is one plain file name: letters, digits, `.`, `_` and `-`, and not
    `.` or `..`."""
    return bool(_PLAIN_NAME.fullmatch(name)) and name not in (".", "..")


_FOLD_UNSAFE = re.compile(r"[^a-z0-9-]+")


def scratch_name(session_name: str) -> str:
    """The name of a scratch launch's folder: the session name folded to lowercase
    letters, digits and single dashes, at most 63 characters, or `launch` when nothing is
    left, whatever the name (`Foo_Bar` works in `foo-bar`). A folded name holds no `.`,
    `..` or separator, so the folder stays under `scratch_root()`."""
    folded = re.sub(r"-{2,}", "-", _FOLD_UNSAFE.sub("-", session_name.lower())).strip("-")
    return folded[:63].strip("-") or "launch"


def scratch_dir(session_name: str) -> Path:
    """Where a scratch launch works: a folder named by its session name, folded
    (`scratch_name`), under `scratch_root()`, always as an absolute path (a slot launch is
    refused a relative one). Only the path: the launch makes the folder, and a later
    launch under the same name works in the same one."""
    return scratch_root() / scratch_name(session_name)


def scratch_root_problem(root: Path | None = None) -> str | None:
    """Why this user's scratch launches can't go under `root` (`scratch_root()` when
    None), or None when they can. A missing folder is fine: the launch makes it, 0700.
    One that is a link, not a folder, owned by another user, or open to other users is
    not. On Windows the temporary folder is the user's own, and making the folder checks
    its access list, so nothing is read here."""
    root = scratch_root() if root is None else root
    if os.name == "nt":
        return None
    try:
        st = os.lstat(root)
    except FileNotFoundError:
        return None
    except OSError as exc:
        return f"{root} can't be read: {exc}"
    if stat.S_ISLNK(st.st_mode):
        return f"{root} is a symbolic link"
    if not stat.S_ISDIR(st.st_mode):
        return f"{root} is not a directory"
    if st.st_uid != os.getuid():
        return f"{root} is owned by another user (uid {st.st_uid})"
    if st.st_mode & 0o077:
        return (f"{root} lets other users in (mode {stat.S_IMODE(st.st_mode):o}); only "
                "its owner may use it")
    return None


# -- the child's environment ------------------------------------------------------------

def scrub(env: Mapping[str, str], session_env: frozenset[str] | set[str] = frozenset(),
          *, is_windows: bool = os.name == "nt") -> dict[str, str]:
    """A copy of `env` without the unit's run mark or any session's stamps.

    The core's `scrub_claude` removes every `CLAUDE*` name but the user's configuration
    and sign-in (`CLAUDE_KEEP`), and `AI_AGENT`; then each name in `session_env`, the
    modules' `SESSION_ENV` keys, where a key ending in `_` is a prefix, is removed.
    """
    from moxi import units

    norm = str.upper if is_windows else (lambda name: name)
    prefixes = tuple(norm(n) for n in session_env if n.endswith("_"))
    names = {norm(n) for n in session_env if not n.endswith("_")}
    if (unit_stamp := getattr(units, "RUN_UNIT_ENV", None)) is not None:
        names.add(unit_stamp)

    def scrubbed(name: str) -> bool:
        name = norm(name)
        return name in names or name.startswith(prefixes)

    kept = modules.scrub_claude(env, is_windows=is_windows)
    return {name: value for name, value in kept.items() if not scrubbed(name)}


def launch_env(values: Mapping[str, object], env: Mapping[str, str], *,
               is_windows: bool = os.name == "nt") -> dict[str, str]:
    """`env` with the launch's profile and usage roots applied under their owners'
    published names. An unset row inherits the caller's value.

    Raises `NotYet` when a set root's owner does not publish its variable here (a harness
    with no profile variable, or usage lacking interface 7).

    Windows environment names compare without case. Replacing a name there removes the
    caller's spelling before adding the owner's spelling, so the child receives one
    value for that name.
    """
    out = dict(env)

    def replace(name: str, value: object | None) -> None:
        if is_windows:
            folded = name.upper()
            for old in tuple(out):
                if old.upper() == folded:
                    out.pop(old)
        elif value is None:
            out.pop(name, None)
        if value is not None:
            out[name] = str(value)

    profile_dir = values.get("profile_dir")
    if profile_dir:
        harness = str(values.get("harness") or "claude")
        facts = harnesses.built_in().get(harness)
        if facts is None or not facts.own_dir_env:
            raise NotYet("profile_dir",
                         f"profile_dir needs {harness} to publish a profile variable",
                         "leave profile_dir out")
        replace(facts.own_dir_env, profile_dir)

    usage_state_home = values.get("usage_state_home")
    if usage_state_home:
        name = catalog.usage_state_home_env()
        if name is None:
            raise NotYet("usage_state_home",
                         "usage_state_home needs a newer usage that publishes its "
                         "state-home variable",
                         f"upgrade {names.distribution('usage')}, or leave "
                         "usage_state_home out")
        replace(name, usage_state_home)
    # Account resolution is last: a command account beats a preset profile_dir, and the
    # list's default beats a profile variable inherited from the launcher's process.
    account_env = values.get("account_env")
    if isinstance(account_env, Mapping):
        for name, value in account_env.items():
            if isinstance(name, str) and (value is None or isinstance(value, str)):
                replace(name, value)
    return out


def headless_words(values: Mapping[str, object], brief: str) -> list[str]:
    """The flags of comms' wrapper for a headless launch: `--headless`, one `--exit` per
    `headless_exit` value, in order, and `--brief` with the launch's first turn."""
    words = ["--headless"]
    for value in values.get("headless_exit") or ():
        words += ["--exit", str(value)]
    return words + ["--brief", brief]


#: The `steered_by` values a comms without `--steered-by` can't give: there every sender
#: steers, so only an unset row and `director` compose beside it.
STEERING_NEEDS_FLAG = ("anyone", "nobody")
#: The one warning of a launch set to `steered_by = director` beside such a comms.
STEERED_BY_ANYONE = ("steered_by director is not applied: anyone can steer this session "
                     "until moxi-comms is upgraded")


#: The one warning of a launch that set `comms_tools` beside a comms wrapper that takes no
#: comms tools at all (comms' terminal wrapper).
COMMS_TOOLS_IGNORED = ("comms_tools is ignored: this session takes no comms tools and "
                       "sends from its shell")


def wrapper_words(values: Mapping[str, object], ctx: Context, *,
                  wrapper: str) -> list[str]:
    """The flags comms' wrapper `wrapper` (the word after `moxi comms`) takes from the
    launch's comms rows, before the harness's own: one `--director` per `director` value,
    in order, then `--no-policy-directors` when the launch's `takes_policy_directors` is
    false, then who may steer it, then `--comms-tools`. A comms whose wrappers don't take
    `--no-policy-directors` (`Context.comms_has_policy` false) has no policy directors to
    opt out of, and such a launch is refused (`NotYet`) rather than composed with a flag
    its wrapper refuses.

    Where `wrapper` takes the steering flags (`Context.comms_steered_by`): `--steered-by`
    with the `steered_by` row's value when it is set. A launch with no declared director
    gets `--lead=NAME` with its lead (`Context.lead`) in the same argument. An empty
    `--lead=` tells the wrapper to start with no lead. Beside a wrapper that takes neither,
    an unset row and `director` add nothing (`steering_warning` says what `director` means there),
    and `anyone` or `nobody` is refused (`NotYet`).

    `--comms-tools` comes with `comms_tools` true where `wrapper` takes it
    (`Context.comms_tools_wrappers`). Off, or beside a wrapper that doesn't take it,
    nothing is added and nothing refused: comms then decides whether the agent gets its
    tools (`tools_warning` says where a wrapper takes none)."""
    words: list[str] = []
    for director in values.get("director") or ():
        words += ["--director", str(director)]
    if values.get(TAKES_POLICY) is False:
        if not ctx.comms_has_policy:
            raise NotYet(TAKES_POLICY, "takes_policy_directors = false needs comms' "
                         "policy directors, which this comms does not have",
                         "upgrade moxi-comms, or leave takes_policy_directors out")
        words.append("--no-policy-directors")
    steered = str(values.get(STEERED_BY) or "")
    if wrapper not in ctx.comms_steered_by:
        if steered in STEERING_NEEDS_FLAG:
            raise NotYet(STEERED_BY, f"steered_by = {steered} needs comms' --steered-by: "
                         "this comms can't say who may steer a session it starts",
                         "upgrade moxi-comms, or leave steered_by out")
    else:
        if steered:
            words += ["--steered-by", steered]
        if not values.get("director"):
            words.append(f"--lead={ctx.lead or ''}")
    if values.get(COMMS_TOOLS) is True and wrapper in ctx.comms_tools_wrappers:
        words.append("--comms-tools")
    return words


def steering_warning(values: Mapping[str, object], ctx: Context,
                     argv: Sequence[str]) -> str | None:
    """The warning of a launch set to `steered_by = director` whose comms wrapper takes no
    `--steered-by` (`STEERED_BY_ANYONE`), else None. The wrapper is the word after
    `<moxi> comms` that starts `argv`; a launch not under comms' wrapper gets none."""
    if values.get(STEERED_BY) != "director":
        return None
    wrapper = _wrapper_of(argv, ctx)
    if wrapper is None:
        return None
    return None if wrapper in ctx.comms_steered_by else STEERED_BY_ANYONE


def tools_warning(values: Mapping[str, object], ctx: Context,
                  argv: Sequence[str]) -> str | None:
    """The warning of a launch whose `comms_tools` is true and chosen for it (typed, or
    from its seat or project preset: `Context.chosen`), under a comms wrapper that takes
    no `--comms-tools` beside a comms that names the wrappers that do
    (`COMMS_TOOLS_IGNORED`), else None. Such a wrapper takes no comms tools at all. A
    value from `[defaults]` is quiet, and so is a comms that names no such wrappers, whose
    wrappers give every agent the tools. The wrapper is the word after `<moxi> comms`
    that starts `argv`; a launch not under comms' wrapper gets none."""
    if values.get(COMMS_TOOLS) is not True or COMMS_TOOLS not in ctx.chosen:
        return None
    if not ctx.comms_tools_wrappers:
        return None
    wrapper = _wrapper_of(argv, ctx)
    if wrapper is None or wrapper in ctx.comms_tools_wrappers:
        return None
    return COMMS_TOOLS_IGNORED


def _wrapper_of(argv: Sequence[str], ctx: Context) -> str | None:
    """The word after `<moxi> comms` that starts `argv`, or None for a launch not under
    comms' wrapper."""
    if len(argv) < 3 or argv[0] != ctx.moxi or argv[1] != "comms":
        return None
    return str(argv[2])


def commands(values: Mapping[str, object]) -> tuple[str, ...]:
    """The session commands a launch grants through turns: `exit`, then `clear` or
    `compact` exactly when `recycle_on_expiry` is that value. `recycle_at_limit` grants
    nothing: a relaunch exits through `exit`."""
    granted = list(COMMANDS)
    expiry = values.get("recycle_on_expiry")
    if expiry in ("clear", "compact"):
        granted.append(str(expiry))
    return tuple(granted)


@dataclass(frozen=True)
class CacheWords:
    """How one harness's composer names what the cache-timer rows need
    (`cache_row_problem`): the launch (`an OpenCode launch`), the host that gives the
    launcher its session, the install that brings that host, and why the harness's
    window can't take the rows."""

    launch: str
    host: str
    install: str
    window: str


def cache_rows_set(values: Mapping[str, object]) -> tuple[str, ...]:
    """The cache-timer rows `values` turns on: `keep_warm` on, `recycle_on_expiry` other
    than off, `handoff_before_expiry` on."""
    rows = []
    if values.get("keep_warm") == "on":
        rows.append("keep_warm")
    if values.get("recycle_on_expiry") not in (None, "", "off"):
        rows.append("recycle_on_expiry")
    if values.get("handoff_before_expiry") == "on":
        rows.append("handoff_before_expiry")
    return tuple(rows)


def cache_row_problem(row: str, *, mode: str, target: str, words: CacheWords,
                      sockets: bool = True) -> tuple[str, str] | None:
    """Why a launch can't take the cache-timer row `row` set (its problem and hint), or
    None when it can. Neither row can act where turns' host can't reach the session:
    where Python has no Unix sockets (`sockets` False, for a host that needs them), or
    outside host mode, where no turns session exists to ask about. Nor in a window (a
    terminal or slot target), whose half-typed prompt Moxi can't see. Each composer that
    takes the rows refuses by this rule, and the resolver leaves a `[defaults]` value
    out by it."""
    if not sockets:
        return (f"{words.launch} can't take {row} on this system: {words.host} reaches "
                "its session over Unix sockets, which Python has none of here",
                f"leave {row} out")
    if mode != "host":
        return (f"{words.launch} in {mode} mode can't take {row}: only {words.host} "
                "gives the launcher a session to keep warm or recycle",
                f"{words.install}, or leave {row} out")
    if target != "headless":
        return (f"{words.launch} with a window can't take {row}: {words.window}",
                f"launch it headless, or leave {row} out")
    return None


def option_stamps(values: Mapping[str, object], *,
                  queue_stop: str | None = None,
                  after_update: bool = True,
                  lead_fleet_stamp: str = "1") -> dict[str, str]:
    """The stamps a launch's option rows set: keep-warm on, recycle on expiry's value,
    and the crossing mark (`limit_mark`) for a `relaunch` launch only where it is told it
    may recycle itself (`selfrecycle.missing` with `told`): its arm would be accepted and
    it warns at a mark. A queued run's stop (`queue_stop_holds`, `queue_stop` its exact
    hand-off file) stamps its mark, the queue way out and that file under usage's
    variables; otherwise a stop (`stop_holds`) stamps its mark and the launch's handoff
    folder. `hand_in_root` and `stop_at_commit`, set, stamp the folder and 1 under usage's
    variables, where usage offers them. The lead_fleet row, on, stamps `lead_fleet_stamp`
    under fleet's variable, which makes the session the fleet lead. The usage_cli row's
    level, `off` included, is stamped under usage's `CLI_ENV` where the installed usage
    offers it, and so is this machine's safety limit on context while it is on
    (`safety_stamp`), read at each launch and replay. With `after_update`
    (`relaunch.after_update`), a launch that may relaunch itself (`relaunch_armed`) stamps
    the old-code line (`selfrecycle.OLD_CODE_LINE`) under turns' `OLD_CODE_LINE_ENV`, where
    turns offers it. The names the launch goes without, those of `start_text_off` and those
    its project leaves out (`start_text.names`), when there are any, are stamped as a JSON
    list under turns' `START_TEXT_OFF_ENV` on every harness, where turns offers it.
    The tracker row stamps on or off when Tracker publishes the name."""
    env: dict[str, str] = {}
    from .. import parent_refuse, start_text

    env.update(parent_refuse.stamps(values))
    if values.get("keep_warm") == "on":
        env[KEEP_WARM_ENV] = "on"
    if values.get("recycle_on_expiry") in ("clear", "compact"):
        env[RECYCLE_ON_EXPIRY_ENV] = str(values["recycle_on_expiry"])
    if relaunch_holds(values):
        _stamp(env, "usage", 1, "CROSSING_AT_ENV", limit_mark(values))
    if after_update and relaunch_armed(values):
        from .. import selfrecycle

        _stamp(env, "turns", _TURNS_OLD_CODE_INTERFACE, "OLD_CODE_LINE_ENV",
               selfrecycle.OLD_CODE_LINE)
    if queue_stop_holds(values, queue_stop):
        found = modules.load("usage", interface=QUEUE_STOP_USAGE_INTERFACE)
        if found.ok and found.api is not None:
            env[found.api.STOP_AT_ENV] = str(values[catalog.STOP_AT])
            env[found.api.STOP_WAY_OUT_ENV] = str(found.api.QUEUE_STOP_WAY_OUT)
            env[found.api.STOP_HANDOFF_ENV] = str(queue_stop)
    elif stop_holds(values):
        from .. import handoffs

        _stamp(env, "usage", catalog.STOP_USAGE_INTERFACE, "STOP_AT_ENV",
               str(values[catalog.STOP_AT]))
        _stamp(env, "usage", catalog.STOP_USAGE_INTERFACE, "STOP_HANDOFFS_ENV", str(
            handoffs.handoff_dir(str(values.get("cwd") or "."),
                                 notes_dir=str(values.get("notes_dir") or "") or None,
                                 create=False, create_own=False)))
    if catalog.is_set(values.get(catalog.HAND_IN_ROOT)):
        _stamp(env, "usage", catalog.STOP_ROOT_USAGE_INTERFACE, "STOP_ROOT_ENV",
               str(values[catalog.HAND_IN_ROOT]))
    if values.get(catalog.STOP_AT_COMMIT) is True:
        _stamp(env, "usage", catalog.STOP_AT_COMMIT_USAGE_INTERFACE,
               "STOP_AT_COMMIT_ENV", "1")
    if values.get("lead_fleet") is True:
        _stamp(env, "fleet", 1, "LEAD_ENV", lead_fleet_stamp)
    if catalog.TRACKER_ACCESS_ENV in modules.announced("tracker").session_env:
        env[catalog.TRACKER_ACCESS_ENV] = (
            "on" if values.get(catalog.TRACKER_ACCESS) is True else "off")
    _stamp(env, "usage", catalog.CLI_USAGE_INTERFACE, "CLI_ENV",
           str(values.get(catalog.USAGE_CLI) or "off"))
    text_off = start_text.stamp_value(values)
    if text_off is not None:
        _stamp(env, "turns", start_text.TURNS_INTERFACE, "START_TEXT_OFF_ENV", text_off)
    env.update(safety_stamp())
    return env


def safety_stamp() -> dict[str, str]:
    """This machine's safety limit on context as a launch stamps it: `<n>%` under usage's
    `SAFETY_AT_ENV`, read now (`safety_limit_percent`), whatever the launch's harness,
    preset and `warn_at`. Nothing at 0, where usage lacks the safety (interface
    `catalog.SAFETY_USAGE_INTERFACE`), or when the read fails, which is logged and lets
    the launch go on."""
    found = modules.load("usage", interface=catalog.SAFETY_USAGE_INTERFACE)
    if not found.ok or found.api is None:
        return {}
    try:
        limit = int(found.api.safety_limit_percent())
    except Exception as exc:  # noqa: BLE001 -- the launch goes on, unstamped
        _log.warning("the safety limit on context is not stamped: %s",
                     str(exc) or type(exc).__name__)
        return {}
    return {str(found.api.SAFETY_AT_ENV): f"{limit}%"} if limit > 0 else {}


def relaunch_holds(values: Mapping[str, object]) -> bool:
    """Whether a launch of `values` (its `harness`, `target`, `cwd` and the rest, as the
    composer has them) is set to `recycle_at_limit = relaunch`, can recycle itself and is
    told it may at its warn-at mark, by `selfrecycle.missing` with `told`; a launch not yet
    placed in a slot counts as in one when its target is a slot."""
    from .. import selfrecycle

    if values.get("recycle_at_limit") != "relaunch":
        return False
    target = values.get("target")
    return selfrecycle.missing(
        harness=str(values.get("harness") or "claude"), target=str(target or ""),
        in_slot=target == "slot", cwd=str(values.get("cwd") or "") or None,
        values=values, source=None, told=True) is None


def relaunch_armed(values: Mapping[str, object]) -> bool:
    """Whether a launch of `values` may relaunch itself, by `selfrecycle.missing` without
    `told`: set to relaunch, a Claude slot launch where slots run, not in a scratch folder,
    with a handoff folder, with or without a warn-at mark. A launch not yet placed in a
    slot counts as in one when its target is a slot."""
    from .. import selfrecycle

    target = values.get("target")
    return selfrecycle.missing(
        harness=str(values.get("harness") or "claude"), target=str(target or ""),
        in_slot=target == "slot", cwd=str(values.get("cwd") or "") or None,
        values=values, source=None) is None


def stop_holds(values: Mapping[str, object]) -> bool:
    """Whether a launch of `values` takes its `stop_at`: one is set, the launch is told it
    may relaunch itself at its warn-at mark (`relaunch_holds`, the stop's way out), and the
    mark lies past `warn_at` (`catalog.refuse_stop_mark`). A launch is refused before it
    gets here otherwise; a replay whose relaunch no longer holds stamps no stop."""
    if not catalog.is_set(values.get(catalog.STOP_AT)) or not relaunch_holds(values):
        return False
    try:
        catalog.refuse_stop_mark(values)
    except catalog.Refused:
        return False
    return True


#: usage's interface that takes a queued run's stop: the way-out and hand-off-file stamps.
QUEUE_STOP_USAGE_INTERFACE = 9


def queue_stop_holds(values: Mapping[str, object], queue_stop: str | None) -> bool:
    """Whether a launch of `values` takes its `stop_at` as a queued run's stop: the queue
    gave the run's hand-off file (`queue_stop`), a `stop_at` is set, and the mark lies
    past `warn_at` (`catalog.refuse_stop_mark`). Its way out is the queue's next run, so
    it needs no self relaunch."""
    if not queue_stop or not catalog.is_set(values.get(catalog.STOP_AT)):
        return False
    try:
        catalog.refuse_stop_mark(values)
    except catalog.Refused:
        return False
    return True


def limit_mark(values: Mapping[str, object]) -> str:
    """The mark a launch that relaunches itself is stamped to cross at, read when the
    launch is composed: its `warn_at`, the mark usage warns it at, so the relaunch line
    rides on that warning. `relaunch_holds` has made sure it is a mark."""
    return str(values.get("warn_at") or "")


def stamps(request_id: str, *, turns: bool = False, additions: Additions | None = None,
           fork_of: str | None = None,
           warn_at: str | None = None, notes_dir: str | None = None,
           granted: Sequence[str] = COMMANDS,
           options: Mapping[str, str] | None = None) -> dict[str, str]:
    """The variables a launch stamps into its session's environment. `granted` is the
    commands turns grants (`commands(values)`), and must be the ones turns' launch
    additions were asked with, whose own render of the grant lands over this one;
    `options` the option rows' stamps and any a replay adds."""
    env: dict[str, str] = {}
    if turns:
        _stamp(env, "turns", 2, "COMMANDS_ENV", ",".join(granted))
    if additions is not None:
        env.update(additions.env)
    if fork_of:
        _stamp(env, "turns", _TURNS_FORK_INTERFACE, "FORK_OF_ENV", fork_of)
    if warn_at:
        _stamp(env, "usage", 1, "WARN_AT_ENV", str(warn_at))
    if notes_dir:
        _stamp(env, "notes", 1, "NOTES_DIR_ENV", str(notes_dir))
    env.update(options or {})
    env[REQUEST_ENV] = request_id
    return env


def child_env(caller_env: Mapping[str, str], composition: Composition,
                session_env: frozenset[str] | set[str] = frozenset(), *,
                is_windows: bool = os.name == "nt") -> dict[str, str]:
    """Scrub the caller's environment, add the stamps and harness overlays, and drop
    `unset_env`. On Windows, replacements and removals match without regard to case."""
    configured = launch_env(composition.values, caller_env, is_windows=is_windows)
    env = scrub(configured, session_env, is_windows=is_windows)
    stamps = dict(composition.env)
    if composition.codex_config is not None:
        from .codex import ACP_CONFIG_ENV

        stamps[ACP_CONFIG_ENV] = composition.codex_config
    if composition.grok_config is not None:
        stamps[GROK_CONFIG_ENV] = composition.grok_config
    if is_windows:
        stamped = {name.upper() for name in stamps}
        env = {name: value for name, value in env.items() if name.upper() not in stamped}
    env.update(stamps)
    if composition.unset_env:
        norm = str.upper if is_windows else (lambda name: name)
        dropped = {norm(name) for name in composition.unset_env}
        env = {name: value for name, value in env.items() if norm(name) not in dropped}
    return env


#: The short list of names a launch records from its child's environment
#: (`launches.base_env_json`): the ones slots' server keeps, `TMPDIR`, the private
#: temporary directory the harness and its tools write to, and `CALLER_FIRST_NAMES`.
#: Besides these names, every name starting with one of `BASE_PREFIXES`. A row made
#: before the base was recorded takes these alone from the replaying process (and on
#: Windows `WINDOWS_BASE_NAMES`).
BASE_NAMES = ("HOME", "USER", "LOGNAME", "SHELL", "PATH", "LANG", "TZ", "TMPDIR",
              "DBUS_SESSION_BUS_ADDRESS")
#: The recorded names a replay takes from the replaying process when it holds them, and
#: from the record only when it doesn't: the user's session bus, which can move at each
#: login. On Linux the system keychain is reached over it, so a session without it can't
#: read a secret kept there. Elsewhere the name is absent and adds nothing. A launch into
#: a slot then takes the bus with the desktop's other names from the user manager, over
#: both, where the manager answers (`desktop_names.NAMES`).
CALLER_FIRST_NAMES = ("DBUS_SESSION_BUS_ADDRESS",)
BASE_PREFIXES = ("LC_", "XDG_")
#: The names a launch on Windows records besides those: the system's own locations and
#: names, which a process there needs to start (`SYSTEMROOT` above all), and the user's
#: profile, data and temp folders. Paths and plain names, never a secret.
WINDOWS_BASE_NAMES = (
    "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "OS",
    "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "COMPUTERNAME",
    "USERPROFILE", "USERNAME", "USERDOMAIN", "HOMEDRIVE", "HOMEPATH",
    "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "PUBLIC", "ALLUSERSPROFILE", "PROGRAMDATA",
    "WIN_PD_OVERRIDE_APPDATA", "WIN_PD_OVERRIDE_LOCAL_APPDATA",
    "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432",
    "COMMONPROGRAMFILES", "COMMONPROGRAMFILES(X86)", "COMMONPROGRAMW6432",
)
#: The caller's terminal names, which a resume into the caller's own terminal adds.
TERMINAL_NAMES = ("TERM", "COLORTERM", "TERM_PROGRAM", "TERM_PROGRAM_VERSION")

#: The core's locators: its home and device label, and each module's per-root and device
#: names (`MOXI_<M>_HOME`, `MOXI_<M>_STATE_HOME` and the other roots, `MOXI_<M>_DEVICE`),
#: built from the core's own constants.
_HARNESS = names.HARNESS.upper() + "_"
_LOCATOR = re.compile(re.escape(_HARNESS) + "[A-Z0-9_]+_(?:" + "|".join(
    re.escape(n) for n in (*paths.LOCATORS, paths.DEVICE_ENV.removeprefix(_HARNESS))) + ")")


def locator(name: str) -> bool:
    """Whether `name` is one of the core's locators."""
    return name in (paths.HOME_ENV, paths.DEVICE_ENV) or bool(_LOCATOR.fullmatch(name))


def env_class(name: str) -> str | None:
    """`name`'s class for a replay (`RECORDED` or `CREDENTIAL`, from `ENV_CLASS` and
    `RECORDED_PREFIXES`), or None for a name of neither."""
    if (found := ENV_CLASS.get(name)) is not None:
        return found
    if name in PROFILE_ENVS:
        return RECORDED
    return RECORDED if name.startswith(RECORDED_PREFIXES) else None


def _short(name: str, *, is_windows: bool) -> bool:
    return (name in BASE_NAMES or name.startswith(BASE_PREFIXES)
            or (is_windows and name in WINDOWS_BASE_NAMES))


def base_env(env: Mapping[str, str], *,
             is_windows: bool = os.name == "nt") -> dict[str, str | None]:
    """What a launch records of its child's environment `environ`: the value of each name
    of the recorded class that is set (the short list, `BASE_NAMES` and `BASE_PREFIXES`;
    the core's locators; the names `ENV_CLASS` classes recorded; on Windows
    `WINDOWS_BASE_NAMES`), and each credential that is set with None in place of its
    value, which is never recorded. Each is kept under the name as `environ` spells it.
    Windows reads names without case, so there they are matched so too."""
    out: dict[str, str | None] = {}
    for name, value in env.items():
        key = name.upper() if is_windows else name
        kind = env_class(key)
        if kind == CREDENTIAL:
            out[name] = None
        elif kind == RECORDED or _short(key, is_windows=is_windows) or locator(key):
            out[name] = value
    return out


def short_env(env: Mapping[str, str], *,
              is_windows: bool = os.name == "nt") -> dict[str, str]:
    """The short list alone (`BASE_NAMES`, `BASE_PREFIXES`) of `environ`, and on Windows
    the names a process there needs to start (`WINDOWS_BASE_NAMES`): the base of a replay
    of a row made before the base was recorded."""
    norm = str.upper if is_windows else (lambda name: name)
    return {name: value for name, value in env.items() if _short(norm(name), is_windows=is_windows)}


def replay_env(base: Mapping[str, str | None], caller_env: Mapping[str, str],
               pass_env: Sequence[str] = (), *,
               terminal: bool = False) -> dict[str, str]:
    """The environment a replay's child is built from, before the scrub and the stamps:
    `base` (the row's recorded values; a credential recorded as set has no value and
    adds nothing), with each of `CALLER_FIRST_NAMES` that `environ`, the replaying
    process's environment, holds taken from it instead; then each name `pass_env` lists
    that `environ` holds; for a resume into the caller's own terminal (`terminal`), the
    caller's terminal names it holds (`TERMINAL_NAMES`). Nothing else of `environ` comes
    in."""
    env = {name: value for name, value in base.items() if value is not None}
    env.update({name: caller_env[name] for name in CALLER_FIRST_NAMES
                if caller_env.get(name)})
    if terminal:
        env.update({name: caller_env[name] for name in TERMINAL_NAMES if name in caller_env})
    env.update({name: caller_env[name] for name in pass_env if name in caller_env})
    return env


def no_credentials(base: Mapping[str, str | None], passed: Sequence[str]) -> bool:
    """Whether a replay starts with no sign-in it may need: the recorded base shows a
    provider switch on, or a credential that was set at launch, and `passed` (the names
    the replay's pass list carried) is empty."""
    if passed:
        return False
    switched = any((base.get(name) or "").strip().lower() not in ("", "0", "false")
                   for name in PROVIDER_SWITCHES)
    return switched or any(value is None for value in base.values())


#: The start posture of a self relaunch, which names its handoff.
RELAUNCHED = "relaunched (handoff: {path})"


# -- sizes ------------------------------------------------------------------------------

def encode(value: object) -> str:
    """`value` as the launch log stores it."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def check_sizes(argv: Sequence[str], *, values: Mapping[str, object],
                brief: str | None = None, env: Mapping[str, str] | None = None,
                prompt: str | None = None, is_windows: bool = os.name == "nt") -> None:
    """Refuse a launch past a limit: `store.TooLarge` for a brief, `values_json` or
    `argv_json` past the launch log's cap, `TooLong` for a command line or, on
    Windows, an environment variable past the system's. A `values_json` refusal
    names its largest value too, which is the one to shorten (an inline brief or
    instructions, most often)."""
    for name, text in (("brief", brief), ("values_json", encode(dict(values))),
                       ("argv_json", encode(list(argv)))):
        if text is not None and (size := len(text.encode("utf-8"))) > store.CAP:
            largest = None
            if name == "values_json" and values:
                largest = max(((key, len(encode(value).encode("utf-8")))
                               for key, value in values.items()), key=lambda kv: kv[1])
            raise store.TooLarge(name, size, largest)
    if is_windows:
        line = subprocess.list2cmdline(list(argv))
        if len(line) + 1 > WINDOWS_LINE:
            raise TooLong("the command line", len(line) + 1, WINDOWS_LINE, "characters")
        for name, value in (env or {}).items():
            word = f"{name}={value}"
            if len(word) + 1 > WINDOWS_LINE:
                raise TooLong(f"variable {name}", len(word) + 1, WINDOWS_LINE,
                              "characters")
        return
    words = [(word, "the opening prompt" if prompt is not None and word == prompt
              else f"argument {i}") for i, word in enumerate(argv)]
    words += [(f"{name}={value}", f"variable {name}") for name, value in (env or {}).items()]
    for word, what in words:
        if (size := len(word.encode("utf-8", "surrogateescape")) + 1) > WORD:
            raise TooLong(what, size, WORD, "bytes")


# -- a sandboxed memory snapshot seat ---------------------------------------------------

@dataclass(frozen=True)
class Sandbox:
    """How a harness puts a sandboxed memory snapshot seat's shell calls in an operating
    system sandbox: `mechanism`, what carries it, and `minimum`, the oldest version of the
    harness whose mechanism the launch checks take; or, for a harness with none, `missing`,
    why it has none."""

    mechanism: str = ""
    minimum: str = ""
    missing: str = ""


#: Each harness's mechanism for the `memory_snapshot_sandboxed` row. Claude Code's own
#: command sandbox alone carries it; a harness not named here has no command sandbox of
#: its own either.
SANDBOXES: Mapping[str, Sandbox] = MappingProxyType({
    "claude": Sandbox(mechanism="Claude Code's own command sandbox", minimum="2.1.323"),
    "codex": Sandbox(missing="its sandbox modes leave reads open across the disk, so they "
                             "can't hide a live folder"),
    "opencode": Sandbox(missing="it has no command sandbox of its own"),
    "pi": Sandbox(missing="it has no command sandbox of its own"),
})
#: A harness the table doesn't name.
NO_SANDBOX = Sandbox(missing="it has no command sandbox of its own")
#: Claude Code's shell-call prefix, which a sandboxed seat refuses from the launch's
#: environment: it would wrap the agent's commands with a program the sandbox doesn't know.
SHELL_PREFIX_ENV = "CLAUDE_CODE_SHELL_PREFIX"
#: The systems a sandboxed seat runs on, as `sys.platform` starts.
SANDBOX_SYSTEMS = ("darwin", "linux")


class SandboxRefused(catalog.Refused):
    """A sandboxed memory snapshot seat that can't start as asked: the system, the
    harness, a launch check, or a setting and its file."""

    code = "memory-snapshot-sandboxed"


def sandbox_of(harness: str) -> Sandbox:
    """`harness`'s row of the sandbox table."""
    return SANDBOXES.get(harness, NO_SANDBOX)


def refuse_sandbox(harness: str, env: Mapping[str, str], *,
                   system: str | None = None) -> Sandbox:
    """The mechanism of a sandboxed seat on `harness`, launched from `env`. Raises
    `SandboxRefused` on a system other than Linux and macOS, for a harness with no
    mechanism (a limit of this version), and when `env` carries its own
    `CLAUDE_CODE_SHELL_PREFIX`."""
    row = "memory_snapshot_sandboxed"
    system = sys.platform if system is None else system
    if not system.startswith(SANDBOX_SYSTEMS):
        raise SandboxRefused(row, f"a seat's OS sandbox runs on Linux and macOS, not "
                                  f"{system}; here the snapshot-read guard and the "
                                  "after-run check stand alone",
                             "launch the seat with memory_snapshot_sandboxed off")
    found = sandbox_of(harness)
    if not found.mechanism:
        raise SandboxRefused(row, f"a {harness} seat can't be sandboxed in this version: "
                                  f"{found.missing}",
                             "launch it with memory_snapshot_sandboxed off, or launch a "
                             "claude seat")
    if (env.get(SHELL_PREFIX_ENV) or "").strip():
        raise SandboxRefused(row, f"the launch's environment sets {SHELL_PREFIX_ENV}, "
                                  "which would wrap the seat's commands with a program "
                                  "the sandbox doesn't know",
                             f"unset {SHELL_PREFIX_ENV} for the launch, or launch with "
                             "memory_snapshot_sandboxed off")
    return found


__all__ = ["BASE_NAMES", "BASE_PREFIXES", "CALLER_FIRST_NAMES", "CODEX_KEEP", "COMMANDS",
           "COMMS_TOOLS_IGNORED",
           "CREDENTIAL", "ENV_CLASS", "HEADER", "KEEP_WARM_ENV", "KEEP_WARM_LINE",
           "PROFILE_ENVS", "PROVIDER_SWITCHES", "RECORDED", "RECORDED_PREFIXES",
           "RECYCLE_ON_EXPIRY_ENV",
           "RELAUNCH_ENV", "RELAUNCHED", "REQUEST_ENV",
           "TERMINAL_NAMES",
           "WINDOWS_BASE_NAMES", "WINDOWS_LINE", "WORD", "Additions", "Composition",
           "BYPASS",
           "CacheWords",
           "NO_SANDBOX", "SANDBOXES", "SANDBOX_SYSTEMS", "SHELL_PREFIX_ENV",
           "Sandbox", "SandboxRefused", "refuse_sandbox", "sandbox_of",
           "CODEX_INSTRUCTIONS_SUFFIX", "INSTRUCTIONS_HOSTED", "codex_instructions_path",
           "Context", "NoBrief", "NotYet", "PromptFile", "SETTINGS_SUFFIX",
           "SKIP_BYPASS_WARNING", "STEERED_BY_ANYONE", "STEERING_NEEDS_FLAG",
           "SettingsFile", "TooLong", "TurnsAdditions",
           "Unreadable", "agent_role", "base_env",
           "cache_row_problem",
           "cache_rows_set",
           "check_sizes", "commands",
           "encode",
           "env_class", "child_env", "first_turn", "forked_from",
           "headless_words", "identity_block",
           "LAUNCH_HEADER", "launch_lines",
           "instructions_path", "limit_mark", "locator", "no_credentials", "option_stamps",
           "options_path", "prompt_path", "relaunch_armed", "relaunch_holds", "stop_holds",
           "launch_env", "replay_env",
           "safety_stamp",
           "scratch_dir", "scratch_name", "scratch_root",
           "SCRATCH_ADD_DIR", "with_launch_scratch",
           "scratch_root_problem", "scrub", "seat_text",
           "settings_arg",
           "settings_content", "settings_file", "settings_path",
           "short_env",
           "skip_key_owed", "stamps", "steering_warning", "tools_warning",
           "without_settings", "wrapper_words",
           "write_prompt", "write_settings"]
