"""The ACP composer: a launch on the `acp` target, for any harness turns has an ACP
profile for, runs turns' shared ACP host.

    acp  moxi-turns-acp-host --harness H --cwd DIR [--instructions-file F]
         [--resume SESSION]

The host spawns the profile's command, speaks ACP to it and serves the session's
endpoint, so the launcher composes only the host's own flags. The standing
instructions (the identity block, the seat's instructions and the posture line) go in
the host's `--instructions-file`; the opening prompt is owed as the first turn once
the session is ready (`Composition.first`), as a Codex or OpenCode host launch's is.

The ACP adapter mints the session id, so a fresh launch carries none; a resume
(`Context.resume`) passes the stored one on `--resume`. What the host takes no flag
for is refused, never dropped: flags passed on, a fork, and a comms name.

A harness whose catalog has an `acp` mode has its rows read against it: a row the mode
takes goes on the host's own flag (`HOST_FLAGS`), one chosen for this launch that the mode
doesn't take is refused, and one that is only a default is left out and recorded
(`catalog.fit`). Any other harness has no row carried, and its `model` row is refused.
Antigravity (`NO_INSTRUCTIONS`) takes no standing instructions: its launch writes no
instructions file, records its start posture as not applied, and is refused when it brings
instructions of its own.
"""

from __future__ import annotations

from collections.abc import Mapping

from .. import catalog
from . import common
from .common import Composition, Context, NotYet, PromptFile

MODE = "acp"
TARGET = "acp"
#: The harness rows the host takes, each with its flag there.
HOST_FLAGS = {"model": "--model", "effort": "--effort", "mode": "--mode",
              "add_dir": "--add-dir"}
#: The harnesses turns has no channel for instructions to.
NO_INSTRUCTIONS = frozenset({"antigravity"})
#: The mode a launch that names none is started and recorded in, by harness.
DEFAULT_MODES = {"antigravity": "default"}
#: The recorded value that keeps a harness's own `mode` row, since `mode` records the
#: launcher's. A replay reads it back.
AGENT_MODE = "agent_mode"


class NotCarried(catalog.Refused):
    """A row set for an ACP launch that turns' ACP host takes no flag for."""

    code = "not-carried"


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
    takes_rows = MODE in catalog.load(harness).modes
    if catalog.is_set(values.get("model")) and not takes_rows:
        raise NotCarried("model", "turns' ACP host takes no model yet",
                         "leave model out, or launch with another target")
    extra = [str(token) for token in values.get(catalog.EXTRA) or ()]
    if extra:
        raise NotCarried(catalog.EXTRA, "turns' ACP host takes no flags passed on",
                         "leave the extra flags out, or launch with another target")
    cwd = common.cwd_of(values)
    posture = ctx.posture_of(values)
    agent_mode = values.pop(AGENT_MODE, None)
    if harness in DEFAULT_MODES:
        agent_mode = agent_mode or values.get("mode") or DEFAULT_MODES[harness]
        values["mode"] = agent_mode
    fitted = catalog.fit(harness, MODE, values, ctx.chosen) if takes_rows else None
    told = harness not in NO_INSTRUCTIONS
    if ctx.instructions and not told:
        raise NotCarried("instructions", f"turns has no channel for instructions to {harness} "
                         "over ACP", "leave the instructions out, or put them in the brief")
    text = common.first_turn(ctx.actor, brief=ctx.brief,
                             handoff=values.get("handoff") or None,
                             handoff_text=ctx.handoff_text, relaunched=ctx.relaunched,
                             handoff_to=values.get("handoff_to") or None,
                             context_handoff=ctx.context_handoff, posture=None)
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
    for row, value in (fitted.applied if fitted is not None else {}).items():
        if row in HOST_FLAGS:
            for one in value if isinstance(value, (list, tuple)) else (value,):
                argv += [HOST_FLAGS[row], str(one)]
    env = common.stamps(ctx.request_id, turns=True, options=ctx.options(values))
    not_applied = fitted.not_applied if fitted is not None else ()
    if posture and not told:
        not_applied = (*not_applied, "posture")
    recorded = common.recorded(harness, values, MODE, not_applied)
    if agent_mode:
        recorded[AGENT_MODE] = agent_mode
    common.check_sizes(argv, values=recorded, brief=ctx.brief, env=env, prompt=None,
                       is_windows=ctx.windows)
    unset = tuple(name for name in catalog.load(harness).env_remove if name not in env)
    return Composition(harness=harness, mode=MODE, target=TARGET, argv=tuple(argv),
                       env=env, values=recorded, prompt=None, first=text,
                       brief=ctx.brief, instructions_file=instructions_file,
                       not_applied=not_applied, unset_env=unset)


__all__ = ["MODE", "NotCarried", "TARGET", "compose"]
