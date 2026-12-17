"""The OpenCode composer: a launch's values in, its argv and stamped environment out.

The mode follows from the target: `interactive` (`opencode`, its TUI) in this
terminal or a slot, `run` (`opencode run`) headless. A host mode under turns'
OpenCode host is not built yet: with turns installed a launch runs in one of
these two modes and says so in one warning line.

    interactive  opencode <cwd> [--prompt <first turn>] [-m M] [--agent A] [--auto]
                 env: OPENCODE_CONFIG_CONTENT=<config>
    run          opencode run <first turn> --dir <cwd> [-m M] [--agent A]
                 [--variant V] [--format F] [--title T] [--auto]
                 env: as interactive

**The config object.** One JSON object is built from the `config` row's items,
underneath the config rows (`catalog.Row.config_path`): a row wins over the same
path in `config`. Its bytes are written with sorted keys and go in
`OPENCODE_CONFIG_CONTENT`. A `config` item whose key a row, the posture or an
owner sets is refused (`catalog.refuse_config_keys`). A row whose path names
`<agent>` (`steps`, and `variant` outside `run`) composes only when the `agent`
row is set (`NeedsAgent`): the agent OpenCode would run is the user's
`default_agent`, else `build`, read from files the launcher does not merge, and
a guessed name could set the wrong agent. `variant` in `run` goes on `--variant`
and needs no agent. `mcp_off` sets `enabled = false` under each named server.

**The first turn.** `interactive` takes it on `--prompt`; `run` as the message
words. The posture line goes on its second line, as Codex's non-host modes do.
A headless launch with no first turn is refused (`NoBrief`).

**What these modes can't carry.** Standing instructions (the `instructions` and
`instructions_file` rows, read into the context) are refused (`NotCarried`),
naming the host mode as the way: OpenCode has no channel for them here. A comms
name (`identity`, `scope`, `director`) is refused too, naming `moxi comms
opencode`: comms' OpenCode wrapper does not run on turns' host yet. A `skills`
keep-list is refused until it maps to `permission.skill`. A resume or a fork is
refused through `catalog.not_reached`, as the `resume` and `fork` traits say.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from .. import catalog
from . import common
from .common import Composition, Context, NoBrief

HARNESS = "opencode"
#: The environment name the composed config object goes in.
CONFIG_ENV = "OPENCODE_CONFIG_CONTENT"
#: The environment name that keeps OpenCode from reading Claude Code's files.
DISABLE_CLAUDE_CODE_ENV = "OPENCODE_DISABLE_CLAUDE_CODE"
#: The warning a launch with turns gets while there is no host mode.
HOST_WARNING = ("turns' OpenCode host can't start here, so this OpenCode launch "
                "runs without turns")
#: The flag rows in the order they are composed, after the mode's own words.
ORDER = ("model", "variant", "agent", "auto_approve", "title", "output_format")


class NotCarried(catalog.Refused):
    """A row set for an OpenCode launch that these modes can't carry."""

    code = "not-carried"


class NeedsAgent(catalog.Refused):
    """A config row whose path names the launch's agent, set with no `agent` row."""

    code = "needs-agent"

    def __init__(self, row: str):
        super().__init__(row, f"{row} sets a setting of the launch's agent, and no "
                              "agent row names one",
                         "set agent too, or leave " + row + " out")


def mode_of(target: str, *, identity: str | None = None, turns: bool = False
            ) -> tuple[str, bool, list[str]]:
    """The command an OpenCode launch composes, whether it goes with turns, and any
    warning line: `run` headless, else `interactive`; never with turns yet, with
    one warning line when turns is installed. A launch with a comms name is
    refused (`NotCarried`), naming `moxi comms opencode`."""
    if identity:
        raise NotCarried("identity", "an OpenCode launch takes no comms name yet",
                         "give an OpenCode session a name with moxi comms opencode, "
                         "or launch without an identity")
    mode = "run" if target == "headless" else "interactive"
    return mode, False, [HOST_WARNING] if turns else []


def _set(obj: dict, parts: tuple[str, ...], value: object) -> None:
    """Set `value` at the dotted `parts` in `obj`, making tables on the way; a
    later set at the same path wins."""
    cur = obj
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = value


def config_object(values: Mapping[str, object], mode: str) -> dict:
    """The one config object a launch composes: the `config` row's items
    underneath the config rows, which win at the same path. Raises `ConfigKey`
    for a refused `config` key and `NeedsAgent` for an `<agent>` row set with no
    `agent` row (`variant` in `run` is a flag and takes part in neither)."""
    cat = catalog.load(HARNESS)
    items = [str(item) for item in values.get("config") or ()]
    catalog.refuse_config_keys(HARNESS, items)
    obj: dict = {}
    for item in items:
        parts, value = catalog.parse_setting(item, "config")
        _set(obj, parts, value)
    agent = str(values.get("agent") or "")
    for row in cat:
        path = row.config_path
        if path is None or row.name == "config":
            continue
        value = values.get(row.name)
        if not row.sets(value):
            continue
        if row.name == "variant" and mode == "run":
            continue
        parts = tuple(path.split("."))
        if "<item>" in parts:
            for item in value:  # type: ignore[union-attr]
                _set(obj, tuple(str(item) if part == "<item>" else part
                                for part in parts), value=False)
            continue
        if "<agent>" in parts:
            if not agent:
                raise NeedsAgent(row.name)
            parts = tuple(agent if part == "<agent>" else part for part in parts)
        if row.name == "permission":
            table: dict = {}
            for item in value:  # type: ignore[union-attr]
                item_parts, item_value = catalog.parse_setting(item, row.name)
                _set(table, item_parts, item_value)
            _set(obj, parts, table)
        elif row.type == "list":
            _set(obj, parts, [str(item) for item in value])  # type: ignore[union-attr]
        else:
            _set(obj, parts, value)
    return obj


def compose(values: Mapping[str, object], ctx: Context) -> Composition:
    """Compose one OpenCode launch. Pure: reads only `values` and `ctx`."""
    cat = catalog.load(HARNESS)
    values = common.with_defaults(HARNESS, values)
    asked = values
    if ctx.resume:
        raise catalog.not_reached(HARNESS, "resume")
    if ctx.fork_of:
        raise catalog.not_reached(HARNESS, "fork")
    for name, words in (("identity", "a comms name"), ("scope", "a comms scope"),
                        ("director", "comms directors")):
        if catalog.is_set(values.get(name)):
            raise NotCarried(name, f"an OpenCode launch takes no {words} yet",
                             "give an OpenCode session a name with moxi comms "
                             "opencode, or launch without one")
    if ctx.instructions or catalog.is_set(values.get("instructions")) \
            or catalog.is_set(values.get("instructions_file")):
        raise NotCarried("instructions", "an OpenCode launch in this mode takes no "
                         "standing instructions", "launch under turns' OpenCode "
                         "host, which carries them in its instructions file")
    if catalog.is_set(values.get("skills")):
        raise NotCarried("skills", "an OpenCode launch keeps no skills by name yet",
                         "leave skills out of an OpenCode launch")
    target = str(values.get("target") or "terminal")
    mode = "run" if target == "headless" else "interactive"
    if ctx.mode is not None and ctx.mode != mode:
        raise ValueError(f"opencode composes {target} launches in mode {mode}, "
                         f"not {ctx.mode}")
    cwd = common.cwd_of(values)
    text = common.first_turn(ctx.actor, brief=ctx.brief,
                             handoff=values.get("handoff") or None,
                             handoff_text=ctx.handoff_text, relaunched=ctx.relaunched,
                             handoff_to=values.get("handoff_to") or None,
                             context_handoff=ctx.context_handoff,
                             posture=ctx.posture_of(values))
    if target == "headless" and text is None:
        raise NoBrief("brief", "a headless launch needs a brief or a handoff to run",
                      "give it --brief, --brief-file or --handoff")
    fit = catalog.fit(HARNESS, mode, {**values, "cwd": cwd}, ctx.chosen)
    extra = [str(token) for token in values.get(catalog.EXTRA) or ()]
    catalog.refuse_passthrough(HARNESS, extra, mode)
    obj = config_object(values, mode)
    rows = cat.rows
    flags: list[str] = []
    for name in ORDER:
        if name == "variant" and mode != "run":
            continue
        if name in fit.applied:
            flags += rows[name].tokens(mode, fit.applied[name], cwd=cwd)
    if mode == "run":
        argv = ["opencode", "run", *([text] if text is not None else []),
                "--dir", cwd, *flags, *extra]
    else:
        argv = ["opencode", cwd, *(["--prompt", text] if text is not None else []),
                *flags, *extra]
    warnings = [HOST_WARNING] if "turns" in ctx.modules else []
    env = common.stamps(ctx.request_id, turns=False, options=ctx.options(values))
    env[CONFIG_ENV] = json.dumps(obj, sort_keys=True)
    if values.get("read_claude_code") is False:
        env[DISABLE_CLAUDE_CODE_ENV] = "1"
    recorded = common.recorded(HARNESS, asked, mode, fit.not_applied)
    common.check_sizes(argv, values=recorded, brief=ctx.brief, env=env, prompt=text,
                       is_windows=ctx.windows)
    unset = tuple(name for name in cat.env_remove if name not in env)
    return Composition(harness=HARNESS, mode=mode, target=target, argv=tuple(argv),
                       env=env, values=recorded, prompt=text, brief=ctx.brief,
                       not_applied=fit.not_applied, unset_env=unset,
                       warnings=tuple(warnings))


__all__ = ["CONFIG_ENV", "DISABLE_CLAUDE_CODE_ENV", "HARNESS", "HOST_WARNING",
           "ORDER", "NeedsAgent", "NotCarried", "compose", "config_object", "mode_of"]
