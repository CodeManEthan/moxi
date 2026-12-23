"""The ACP composer: a launch on the `acp` target, for any harness turns has an ACP
profile for, runs turns' shared ACP host.

    acp  moxi-turns-acp-host --harness H --cwd DIR [--instructions-file F]
         [--resume SESSION] [--off-posture] [--needs-guards]

The host spawns the profile's command, speaks ACP to it and serves the session's
endpoint, so the launcher composes only the host's own flags. The standing
instructions (the identity block, the seat's instructions and the posture line) go in
the host's `--instructions-file`; the opening prompt is owed as the first turn once
the session is ready (`Composition.first`), as a Codex or OpenCode host launch's is.

The ACP adapter mints the session id, so a fresh launch carries none; a resume
(`Context.resume`) passes the stored one on `--resume`. What the host takes no flag
for is refused, never dropped: a `model` row the harness's ACP mode doesn't take, flags passed on, a fork, and a comms
name. So are `keep_warm` on and `recycle_on_expiry` set (`refuse_cache_rows`), since the
host doesn't tell cache where the session is kept.
Where the harness's catalog has an `acp` mode, its other rows are checked against
it: a row the mode takes goes to the host (`--mode`) or, by `--agent-arg`, to the agent's
own command line; one it does not take is refused when it was chosen for this launch, and
left out and recorded when it is only a default (`catalog.fit`). A mode row in
`ACP_MODE_VALUES` goes to the host only at the values named there, and unchosen only where
the launch carries `--off-posture`, as a replay of one that needed it does.
`--off-posture` goes to the host where the harness's profile reads files for its posture,
since the host reads them again before each session it opens. `--needs-guards` goes to the
host for a launch the prompts-off grant let run in a mode where nothing asks, and for a
resume or relaunch of one (its row's `needs_guards`), so the host ends it before any
prompt when its session would read `interaction-guards`.
Antigravity takes no standing instructions: its launch writes no instructions file,
records its start posture as not applied, and is refused when it brings instructions.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from .. import brief_text, catalog
from .. import own_key
from . import common, plain
from .common import Composition, Context, NotYet, PromptFile

MODE = "acp"
TARGET = "acp"
#: The harnesses turns has no channel for instructions to.
NO_INSTRUCTIONS = frozenset({"antigravity"})
#: The mode a launch that names none is started and recorded in, by harness.
DEFAULT_MODES = {"antigravity": "default"}
#: The recorded value that keeps a harness's own `mode` row, since `mode` records the
#: launcher's. A replay reads it back.
AGENT_MODE = "agent_mode"
#: Variables a harness's catalog takes out of its other launches and an ACP one keeps: no
#: row stands in for them here, and Grok without the person's sandbox would run looser.
KEPT_ENV = {"grok": frozenset({"GROK_SANDBOX"})}
#: The launcher rows a plain harness takes on no target. Its start posture and its
#: instructions do reach an ACP session, in the host's instructions file.
PLAIN_REFUSES = ("identity", "scope", "director", "skills")
# OpenCode's ACP profile resolves these itself under the same environment it gives the
# agent. The shared composer must not scrub the person's config sources first.
OPENCODE_CONFIG_ENV = frozenset({
    "OPENCODE_CONFIG",
    "OPENCODE_CONFIG_CONTENT",
    "OPENCODE_CONFIG_DIR",
    "OPENCODE_PERMISSION",
})
#: The flags that are the host's own; any other goes to the agent.
HOST_FLAGS = frozenset({"--mode", "--model"})
#: Antigravity rows carried as host options rather than words on agy's command line.
ANTIGRAVITY_HOST_FLAGS = {
    "add_dir": "--add-dir",
    "effort": "--effort",
    "mode": "--mode",
    "model": "--model",
}
#: A harness's `--mode` row that takes fewer values over ACP than in its other modes, with
#: those values. Chosen for the launch, another value is refused; from a default it is left
#: out and recorded, and so is a value where the harness asks nobody unless the launch
#: carries `--off-posture` (a resume or relaunch of a launch that chose it), so that a
#: default set for the harness's other launches never takes its asking off here.
ACP_MODE_VALUES = {"grok": ("permission_mode", ("default", "auto", "bypassPermissions"))}
#: What a launch and its preview say of a mode row's value that goes to the host.
ACP_MODE_NOTES = {("grok", "permission_mode", "auto"): (
    "permission_mode auto: Grok judges shell commands itself and refuses one it finds "
    "unsafe without asking you")}


class NotCarried(catalog.Refused):
    """A row set for an ACP launch that turns' ACP host takes no flag for."""

    code = "not-carried"


def cache_row_problem(row: str, harness: str) -> tuple[str, str]:
    """Why an ACP launch of `harness` can't take the cache-timer row `row` set: its
    problem and hint. Both rows hang on cache's timer, which reads a session's clock where
    its host reports the session's cache source, and turns' ACP host reports none. The
    composer refuses by this rule, the resolver leaves a `[defaults]` value out by it, and
    a replay leaves out a value its row holds by it."""
    return (f"{harness}'s ACP launch can't take {row}: turns' ACP host doesn't tell "
            "cache where the session is kept, so nothing would keep it warm or recycle it",
            f"leave {row} out, or launch with another target")


def refuse_cache_rows(values: Mapping[str, object], harness: str) -> None:
    """Refuse (`NotCarried`) `keep_warm` on or `recycle_on_expiry` set for an ACP launch
    of `harness` (`cache_row_problem`)."""
    for row in common.cache_rows_set(values):
        raise NotCarried(row, *cache_row_problem(row, harness))


def compose(values: Mapping[str, object], ctx: Context) -> Composition:
    """Compose one launch on the `acp` target. Pure: reads only `values` and `ctx`."""
    harness = str(values.get("harness") or "claude")
    values = common.with_defaults(harness, values)
    if not ctx.acp_host:
        raise ValueError("an ACP launch needs turns' ACP host")
    if ctx.fork_of:
        raise NotYet("fork", f"turns' ACP host does not fork a {harness} session yet",
                     "launch the fork with another target")
    if ctx.resume and not ctx.session_id:
        raise ValueError("an ACP resume needs the session id it resumes")
    if values.get("identity") and "comms" in ctx.modules:
        raise NotYet("identity", "an ACP launch with a comms name is not composed yet",
                     "leave the identity out, or launch with another target")
    cat = catalog.load(harness)
    for name in PLAIN_REFUSES if catalog.plain(harness) else ():
        why = plain.not_carried(harness, name)
        if why is not None and catalog.is_set(values.get(name)):
            raise NotCarried(name, *why)
    refuse_cache_rows(values, harness)
    extra = [str(token) for token in values.get(catalog.EXTRA) or ()]
    if extra:
        raise NotCarried(catalog.EXTRA, "turns' ACP host takes no flags passed on",
                         "leave the extra flags out, or launch with another target")
    cwd = common.cwd_of(values)
    mode = cat.modes.get(MODE)
    posture = ctx.posture_of(values)
    agent_mode = values.pop(AGENT_MODE, None)
    if harness in DEFAULT_MODES:
        agent_mode = agent_mode or values.get("mode") or DEFAULT_MODES[harness]
        values["mode"] = agent_mode
    if catalog.is_set(values.get("model")) and (
            "model" not in cat or MODE not in cat["model"].modes):
        raise NotCarried("model", f"{harness}'s ACP profile takes no model yet",
                         "leave model out, or launch with another target")
    fit = None if mode is None else catalog.fit(harness, MODE, values, ctx.chosen)
    fit = _fit_mode_values(harness, fit, ctx)
    not_applied = () if fit is None else fit.not_applied
    off = None if mode is None or ctx.compaction_enabled else mode.compaction_off
    told = harness not in NO_INSTRUCTIONS
    if ctx.instructions and not told:
        raise NotCarried("instructions", f"turns has no channel for instructions to {harness} "
                         "over ACP", "leave the instructions out, or put them in the brief")
    text = common.first_turn(ctx.actor, brief=ctx.brief,
                             handoff=values.get("handoff") or None,
                             handoff_text=ctx.handoff_text, relaunched=ctx.relaunched,
                             handoff_to=values.get("handoff_to") or None,
                             context_handoff=ctx.context_handoff, posture=None)
    text = brief_text.prepare(text, harness, cwd)
    block = common.identity_block(
        cwd=cwd, project_key=ctx.project_key, handoff_dir=ctx.handoff_dir,
        agent_role=common.agent_role(str(values.get("agent") or ""),
                                     found=ctx.role_found),
        keep_warm=values.get("keep_warm") == "on")
    seat = common.seat_text(block, ctx.instructions)
    if posture:
        seat = f"{seat}\n\nstart posture: {posture}" if seat else f"start posture: {posture}"
    instructions_file = PromptFile(
        common.instructions_path(ctx.runs_dir, ctx.request_id), seat) if seat and told else None
    argv = [str(ctx.acp_host), "--harness", harness, "--cwd", cwd]
    if instructions_file is not None:
        argv += ["--instructions-file", instructions_file.path]
    if ctx.resume:
        argv += ["--resume", str(ctx.session_id)]
    if ctx.acp_off_posture:
        argv.append("--off-posture")
    if ctx.acp_needs_guards:
        argv.append("--needs-guards")
    for name, value in () if fit is None else fit.applied.items():
        if cat[name].owned:
            continue                          # the directory, on the host's own --cwd
        host_flag = ANTIGRAVITY_HOST_FLAGS.get(name) if harness == "antigravity" else None
        if host_flag is not None:
            for one in value if isinstance(value, (list, tuple)) else (value,):
                argv += [host_flag, str(one)]
            continue
        words = cat[name].tokens(MODE, value, cwd=cwd)
        own = bool(words) and words[0] in HOST_FLAGS
        if own and words[0] == "--mode" and name not in ctx.chosen:
            words = [*words, "--keep-stricter"]
        argv += words if own else [f"--agent-arg={word}" for word in words]
    argv += [f"--agent-arg={word}" for word in (() if off is None else off.args)]
    env = common.stamps(ctx.request_id, turns=True, options=ctx.options(values))
    if off is not None:
        env = {**env, **off.env}
    if posture and not told:
        not_applied = (*not_applied, "posture")
    recorded = common.recorded(harness, values, MODE, not_applied)
    if agent_mode:
        recorded[AGENT_MODE] = agent_mode
    if ctx.own_key is not None:
        recorded[own_key.RECORD] = own_key.record(ctx.own_key)
    common.check_sizes(argv, values=recorded, brief=ctx.brief, env=env, prompt=None,
                       is_windows=ctx.windows)
    kept_env = OPENCODE_CONFIG_ENV if harness == "opencode" \
        else KEPT_ENV.get(harness, frozenset())
    unset = tuple(name for name in cat.env_remove
                  if name not in env and name not in kept_env and name != ctx.own_key)
    return Composition(harness=harness, mode=MODE, target=TARGET, argv=tuple(argv),
                       env=env, values=recorded, prompt=None, first=text,
                       brief=ctx.brief, instructions_file=instructions_file,
                       not_applied=not_applied, unset_env=unset,
                       compaction_controlled=off is not None,
                       warnings=(*ctx.acp_warnings, *_mode_notes(harness, fit),
                                 *(() if ctx.own_key is None else (own_key.LINE,))))


def _mode_notes(harness: str, fit: catalog.Fit | None) -> tuple[str, ...]:
    """The `ACP_MODE_NOTES` lines of the values this launch gives the host."""
    applied = {} if fit is None else fit.applied
    return tuple(line for (whose, name, value), line in ACP_MODE_NOTES.items()
                 if whose == harness and applied.get(name) == value)


def _fit_mode_values(harness: str, fit: catalog.Fit | None, ctx: Context
                     ) -> catalog.Fit | None:
    """`fit` with the harness's `ACP_MODE_VALUES` row left out where it carries no value
    over ACP: refused, naming the values the mode takes, when another value was chosen;
    left out and recorded as not applied when another value is a default, or a value
    where nothing asks that the launch neither chose nor carries `--off-posture` for. The
    row's own default, unchosen, is left out unrecorded: the host's default sends nothing."""
    name, taken = ACP_MODE_VALUES.get(harness, (None, ()))
    if fit is None or name is None or name not in fit.applied:
        return fit
    value = fit.applied[name]
    if name in ctx.chosen and value in taken:
        return fit
    if name in ctx.chosen:
        command = catalog.COMMANDS[harness, MODE]
        raise NotCarried(name, f"{name} {value} is not taken by {command}, which takes "
                               f"{', '.join(taken)}",
                         f"choose {' or '.join(taken)}, or launch with another target")
    shipped = catalog.load(harness)[name].default
    if value in taken and value != shipped and ctx.acp_off_posture:
        return fit
    applied = {key: one for key, one in fit.applied.items() if key != name}
    left = fit.not_applied if value == shipped else (*fit.not_applied, name)
    return catalog.Fit(fit.mode, MappingProxyType(applied), left)


__all__ = [
    "MODE",
    "NotCarried",
    "TARGET",
    "cache_row_problem",
    "compose",
    "refuse_cache_rows",
]
