"""The OpenCode composer: a launch's values in, its argv and stamped environment out.

The mode follows from the target and turns:

| | in this terminal or a slot | headless |
|---|---|---|
| turns absent, or its OpenCode host can't start | `interactive` (`opencode`) | `run` (`opencode run`) |
| turns present, host can start | `host`, with a window | `host`, no window |
| a comms identity | `host` (comms' OpenCode wrapper) | `host`, with the wrapper's headless flags |

    interactive  opencode <cwd> [--prompt <first turn>] [-m M] [--agent A] [--auto]
                 env: OPENCODE_CONFIG_CONTENT=<config>
    run          opencode run <first turn> --dir <cwd> [-m M] [--agent A]
                 [--variant V] [--format F] [--title T] [--auto]
                 env: as interactive
    host         moxi-turns-opencode-host --cwd <cwd> [--model M] [--agent A]
                 --options-file <file> [--instructions-file F]
                 [--auto-approve] [--resume SESSION | --fork SESSION] [--no-window]
    host, comms  moxi comms opencode --name N [--scope S] [--director D ...]
                 [--no-policy-directors] [--steered-by WHO] [--lead=NAME]
                 [--comms-tools] [--model M] [--agent A]
                 --options-file <file> [--instructions-file F]
                 [--auto-approve] [--resume SESSION | --fork SESSION]
                 [--headless [--exit W ...] --brief <first turn>]

`--steered-by` and `--lead` are who may steer the session and its lead, and
`--comms-tools` gives it comms' message tools even where its shell can send, where comms'
wrapper takes them (`common.wrapper_words`).

A launch with a comms identity runs comms' OpenCode wrapper, which takes the
host's flags and execs the host, so it needs the host too. The instructions
file and the options file it would give the host go to the wrapper as
`--instructions-file` and `--options-file`; the wrapper builds the host's
`--cwd` from its own directory, so it gets none and is started in the launch's
directory. A headless one gives the wrapper `--headless`, one `--exit` per
`headless_exit` value and its first turn on `--brief`, and is refused where
comms' wrapper takes no headless flags (`Context.comms_headless`). comms'
wrapper takes its own grammar and nothing past it, so a launch with an
identity passes no extra flags on: it is refused when it has any
(`catalog.WrapperFlags`).

Until turns' host can start (its entry installed and an `opencode` binary
resolving), a launch with turns runs as one without it (`interactive`, or
`run` headless) and says so in one warning line. Flags passed on
(`extra_flags`) go to the OpenCode command in `interactive` and `run`; the
host takes only its own flags, so a launch under it with flags passed on is
refused (`NotCarried`), never dropped.

**The config object.** One JSON object is built from the `config` row's items,
underneath the config rows (`catalog.Row.config_path`): a row wins over the same
path in `config`. Its bytes are written with sorted keys. In `interactive` and
`run` they go in `OPENCODE_CONFIG_CONTENT`; in `host` they go in a private run
file the host reads (`--options-file`), since turns' host owns that variable. The
`instruction_files` row is carried separately as repeatable `--instruction-file`
flags because the host owns the config object's `instructions` key; turns puts its
own instructions file first, then these.
A `config` item whose key a row, the posture or an
owner sets is refused (`catalog.refuse_config_keys`). A row whose path names
`<agent>` (`steps`, and `variant` outside `run`) composes only when the `agent`
row is set (`NeedsAgent`): the agent OpenCode would run is the user's
`default_agent`, else `build`, read from files the launcher does not merge, and
a guessed name could set the wrong agent. `variant` in `run` goes on `--variant`
and needs no agent. `mcp_off` sets `enabled = false` under each named server.
While `compaction.enabled` is off, the object also sets
`compaction.auto = false` and the mode's catalog control stamps
`OPENCODE_DISABLE_AUTOCOMPACT=1`; the environment switch wins over every config
source. With the setting on, neither is set.
A `skills` keep-list and a `permission` item at `skill` or below it are refused
together: both set `permission.skill`, so silently choosing either would lose the
other row's policy.

**The first turn.** `interactive` takes it on `--prompt`; `run` as the message
words; `host` delivers it through turns once the session is ready
(`Composition.first`), as the launcher does for Codex's host. In `interactive`
and `run` the posture line goes on its second line, as Codex's non-host modes
do; in `host` it goes in the instructions file. A headless launch with no first
turn is refused (`NoBrief`). A headless host launch has no prompt on its argv,
so the deliverer that sends its first turn ends the host once that turn ends.

**Instructions and the identity block.** In `host` mode they go in the host's
`--instructions-file` (the identity block, the seat's instructions and the
posture line), which turns names in OpenCode's `instructions`. `interactive`
and `run` can't carry them: a seat with instructions there is refused
(`NotCarried`), naming the host as the way.

**Keep-warm and recycle on expiry.** `keep_warm` on and `recycle_on_expiry` set
need turns' host and no window (`refuse_cache_rows`): outside host mode nothing
asks about the session, and in a window turns can't see a half-typed prompt, so
it holds every act; both are refused (`NotCarried`) there, by the rule Codex's
composer shares (`common.cache_row_problem`). One set in `[defaults]` is left out
of such a launch by the resolver, with a warning, before it gets here. A host launch grants
turns `clear` or `compact` as `recycle_on_expiry` names (`common.commands`).
Where the launch names a model that a row it sets can never act on, by cache's
lifetime for it, one warning line says so and the launch goes on (`lifetime_line`).

**What no mode carries yet.** A `skills` keep-list maps to
`permission.skill`, denying every name and allowing each kept name. A resume
(`Context.resume`) or a fork (`Context.fork_of`) goes through the host's
`--resume` or `--fork` (the wrapper's, on a launch with a comms name); in
another mode it is refused (`NotYet`), naming turns' OpenCode host. What
refuses a name on OpenCode is what refuses one on Codex: comms not installed
(the name is ignored, one warning line), a comms whose `WRAPPERS` lacks
`opencode` (`NotYet`, naming the upgrade of moxi-comms), turns' host unable
to start (`NotYet`, naming the reason), and a headless launch where comms'
`HEADLESS` lacks `opencode`.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from moxi import modules

from .. import catalog, skills
from . import common
from .common import Composition, Context, NoBrief, NotYet, PromptFile

HARNESS = "opencode"
#: The environment name the composed config object goes in, outside host mode.
CONFIG_ENV = "OPENCODE_CONFIG_CONTENT"
#: The environment name that switches off OpenCode's automatic compaction.
DISABLE_AUTOCOMPACT_ENV = "OPENCODE_DISABLE_AUTOCOMPACT"
#: The environment name that keeps OpenCode from reading Claude Code's files.
DISABLE_CLAUDE_CODE_ENV = "OPENCODE_DISABLE_CLAUDE_CODE"
#: The warning a launch with turns gets when its OpenCode host can't start.
HOST_WARNING = ("turns' OpenCode host can't start here, so this OpenCode launch "
                "runs without turns")
#: The flag rows in the order they are composed, after the mode's own words.
ORDER = ("model", "variant", "agent", "auto_approve", "title", "output_format")
#: The rows the host spells as its own flags, in argv order.
HOST_ORDER = ("cwd", "model", "agent", "auto_approve")


class NotCarried(catalog.Refused):
    """A row set for an OpenCode launch that its mode can't carry."""

    code = "not-carried"


class NeedsAgent(catalog.Refused):
    """A config row whose path names the launch's agent, set with no `agent` row."""

    code = "needs-agent"

    def __init__(self, row: str):
        super().__init__(row, f"{row} sets a setting of the launch's agent, and no "
                              "agent row names one",
                         "set agent too, or leave " + row + " out")


#: How the cache-timer rows' refusal names an OpenCode launch (`refuse_cache_rows`).
CACHE_WORDS = common.CacheWords(
    launch="an OpenCode launch", host="turns' OpenCode host",
    install="install moxi-turns with its OpenCode host",
    window=("OpenCode's window doesn't show Moxi a half-typed prompt, so turns would "
            "hold every clear, compact and nudge there"))


def cache_row_problem(row: str, mode: str, target: str) -> tuple[str, str] | None:
    """Why an OpenCode launch in `mode` on `target` can't take the cache-timer row `row`
    set, or None (`common.cache_row_problem`)."""
    return common.cache_row_problem(row, mode=mode, target=target, words=CACHE_WORDS)


def refuse_cache_rows(values: Mapping[str, object], mode: str, target: str) -> None:
    """Refuse (`NotCarried`) `keep_warm` on or `recycle_on_expiry` set where neither can
    act (`cache_row_problem`): outside host mode no turns session exists to ask about,
    and in a window (a terminal or slot target) turns holds every clear, compact and
    nudge, since OpenCode's window can't show what is typed in its prompt."""
    for row in common.cache_rows_set(values):
        found = cache_row_problem(row, mode, target)
        if found is not None:
            raise NotCarried(row, *found)


def lifetime_line(values: Mapping[str, object]) -> str | None:
    """One warning line for a launch whose `model` a cache-timer row it sets can never act
    on, by cache's lifetime for that model (`lifetime_s`), or None. With no lifetime, or on
    a free model, no row acts; on a lifetime that leaves keep-warm no window, `keep_warm`
    and `recycle_on_expiry` compact don't, and clear does. None too when the launch names
    no model, or cache can't say."""
    rows = common.cache_rows_set(values)
    model = str(values.get("model") or "")
    provider, _, name = model.partition("/")
    if not rows or not provider or not name:
        return None
    try:
        found = modules.load("cache", interface=1)
        if not found.ok:
            return None
        seconds = found.api.lifetime_s(HARNESS, provider, name)
    except Exception:  # noqa: BLE001  (a cache that can't say warns of nothing)
        return None
    if seconds is None:
        why = ("cache has no lifetime for that model (a [[lifetime]] row in cache's "
               "config adds one)")
    elif seconds == 0:
        why = "the model is free, so cache counts no lifetime for it"
    else:
        from .. import keepwarm

        if not keepwarm.no_window(seconds):
            return None
        if values.get("recycle_on_expiry") == "clear":
            rows = tuple(row for row in rows if row != "recycle_on_expiry")
        if not rows:
            return None
        why = (f"its cache lasts {seconds} s, and acting before it expires needs more "
               f"than {keepwarm.SHUT_S:g} s")
    named = " and ".join("recycle_on_expiry compact"
                         if row == "recycle_on_expiry" and seconds else row for row in rows)
    return f"{named} can't act on {model}: {why}"


def comms_identity(values: Mapping[str, object], ctx: Context) -> str | None:
    """The launch's comms name, when it has one and comms is installed."""
    identity = values.get("identity")
    return str(identity) if identity and "comms" in ctx.modules else None


def mode_of(target: str, *, identity: str | None = None, turns: bool = False,
            host_available: bool = False
            ) -> tuple[str, bool, list[str]]:
    """The command an OpenCode launch composes, whether it goes with turns, and any
    warning line: `host` with turns when turns' OpenCode host can start, else
    `run` headless or `interactive`, with one warning line when turns is
    installed but the host can't start. A launch with a comms name is `host`:
    it runs comms' OpenCode wrapper, which execs turns' host (the resolver
    refuses it where comms offers no such wrapper or the host can't start)."""
    if identity:
        return "host", True, []
    if turns and host_available:
        return "host", True, []
    mode = "run" if target == "headless" else "interactive"
    return mode, False, [HOST_WARNING] if turns else []


def _mode(values: Mapping[str, object], ctx: Context,
          identity: str | None) -> str:
    """The launch's mode: the resolver's when the context carries it, else
    `host` for a launch with a comms name or with turns and its host, `run`
    headless, else `interactive`."""
    target = str(values.get("target") or "terminal")
    if ctx.mode is not None:
        if ctx.mode not in catalog.MODES[HARNESS]:
            raise ValueError(f"opencode has no mode {ctx.mode!r}")
        if ctx.mode == "host" and not ctx.host:
            raise ValueError("an OpenCode launch in host mode needs turns' "
                             "OpenCode host")
        return ctx.mode
    if identity or ("turns" in ctx.modules and ctx.host):
        return "host"
    return "run" if target == "headless" else "interactive"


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


def config_object(values: Mapping[str, object], mode: str, *,
                  compaction_enabled: bool = True) -> dict:
    """The one config object a launch composes: the `config` row's items
    underneath the config rows, which win at the same path. Raises `ConfigKey`
    for a refused `config` key and `NeedsAgent` for an `<agent>` row set with no
    `agent` row (`variant` in `run` is a flag and takes part in neither). With
    automatic compaction off, the launcher's setting owns `compaction.auto`. A
    `skills` keep-list together with a `permission` item at `skill` or below it is
    refused at the `skills` row because both set `permission.skill`."""
    cat = catalog.load(HARNESS)
    items = [str(item) for item in values.get("config") or ()]
    catalog.refuse_config_keys(HARNESS, items)
    obj: dict = {}
    keep = skills.kept_names(values)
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
        if row.name == "instruction_files" and mode == "host":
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
                if keep and item_parts[0] == "skill":
                    raise catalog.Refused(
                        "skills",
                        "the skills row and the permission row both set "
                        "permission.skill",
                        "set skill permissions with the skills row, or leave skills "
                        "out and set them with the permission row")
                _set(table, item_parts, item_value)
            _set(obj, parts, table)
        elif row.type == "list":
            _set(obj, parts, [str(item) for item in value])  # type: ignore[union-attr]
        else:
            _set(obj, parts, value)
    if not compaction_enabled:
        _set(obj, ("compaction", "auto"), value=False)
    if keep:
        _set(obj, ("permission", "skill"),
             {"*": "deny", **dict.fromkeys(keep, "allow")})
    return obj


def compose(values: Mapping[str, object], ctx: Context) -> Composition:
    """Compose one OpenCode launch. Pure: reads only `values` and `ctx`."""
    cat = catalog.load(HARNESS)
    values = common.with_defaults(HARNESS, values)
    asked = values
    identity = comms_identity(values, ctx)
    warnings: list[str] = []
    if values.get("identity") and not identity:
        warnings.append(f"identity {values['identity']} is ignored: comms is not installed")
    target = str(values.get("target") or "terminal")
    if identity:
        if not ctx.comms_wrapper:
            from ..presets import needed

            raise NotYet("identity", "an OpenCode launch with an identity needs "
                         "comms' OpenCode wrapper (moxi comms opencode), which this "
                         "comms does not offer",
                         f"install {needed('comms')}, or leave the identity out")
        if not ctx.host:
            raise NotYet("identity", "an OpenCode launch with an identity runs under "
                         "turns' OpenCode host, which can't start here",
                         "install moxi-turns with its OpenCode host, or leave the "
                         "identity out")
        if target == "headless" and not ctx.comms_headless:
            raise NotYet("identity", "a headless OpenCode launch with an identity "
                         "needs comms' headless wrapper flags, which this comms does "
                         "not take yet", "leave the identity out, or launch in this "
                         "terminal or a slot")
    scope = (str(values.get("scope") or "") or None) if identity else None
    mode = _mode(values, ctx, identity)
    host = mode == "host"
    if ctx.resume and ctx.fork_of:
        raise ValueError("a launch is a resume or a fork, not both")
    if (ctx.resume or ctx.fork_of) and not host:
        act = "resume" if ctx.resume else "fork"
        raise NotYet(act, f"only turns' OpenCode host {act}s an OpenCode session, "
                     f"and this launch runs in {mode} mode",
                     "install moxi-turns with its OpenCode host, or launch without turns")
    if ctx.resume and not ctx.session_id:
        raise ValueError("an OpenCode resume needs the session id it resumes")
    has_instructions = bool(ctx.instructions and ctx.instructions.strip()) \
        or catalog.is_set(values.get("instructions")) \
        or catalog.is_set(values.get("instructions_file"))
    refuse_cache_rows(values, mode, target)
    line = lifetime_line(values)
    if line is not None:
        warnings.append(line)
    if has_instructions and not host:
        raise NotCarried("instructions", "an OpenCode launch in this mode takes no "
                         "standing instructions", "launch under turns' OpenCode "
                         "host, which carries them in its instructions file")
    cwd = common.cwd_of(values)
    posture = ctx.posture_of(values)
    text = common.first_turn(ctx.actor, brief=ctx.brief,
                             handoff=values.get("handoff") or None,
                             handoff_text=ctx.handoff_text, relaunched=ctx.relaunched,
                             handoff_to=values.get("handoff_to") or None,
                             context_handoff=ctx.context_handoff,
                             posture=None if host else (posture or None))
    if target == "headless" and text is None:
        raise NoBrief("brief", "a headless launch needs a brief or a handoff to run",
                      "give it --brief, --brief-file or --handoff")
    fit = catalog.fit(HARNESS, mode, {**values, "cwd": cwd}, ctx.chosen)
    extra = [str(token) for token in values.get(catalog.EXTRA) or ()]
    catalog.refuse_wrapper_flags(HARNESS, identity, extra)
    catalog.refuse_passthrough(HARNESS, extra, mode,
                               off_posture=bool(values.get("off_posture")))
    if host and extra and not identity:
        raise NotCarried(catalog.EXTRA,
                         "an OpenCode launch under turns' host takes no flags "
                         "passed on: the host takes only its own flags",
                         "leave the extra flags out, or launch without turns so "
                         "they go to OpenCode itself")
    control = None if ctx.compaction_enabled else cat.modes[mode].compaction_off
    obj = config_object(values, mode, compaction_enabled=ctx.compaction_enabled)
    obj_text = json.dumps(obj, sort_keys=True)
    config_hash = skills.digest(obj_text)
    rows = cat.rows
    options_file: PromptFile | None = None
    instructions_file: PromptFile | None = None
    if host:
        flags: list[str] = []
        for name in HOST_ORDER:
            if name in fit.applied and not (identity and name == "cwd"):
                flags += rows[name].tokens(mode, fit.applied[name], cwd=cwd)
        options_file = PromptFile(skills.settings_path(ctx.skills_dir, obj_text), obj_text)
        block = common.identity_block(
            cwd=cwd, project_key=ctx.project_key, handoff_dir=ctx.handoff_dir,
            agent_role=common.agent_role(str(values.get("agent") or ""),
                                         found=ctx.role_found),
            keep_warm=values.get("keep_warm") == "on")
        seat = common.seat_text(block, ctx.instructions, writing=ctx.writing_rules)
        if posture:
            seat = f"{seat}\n\nstart posture: {posture}" if seat \
                else f"start posture: {posture}"
        instructions_file = PromptFile(
            common.instructions_path(ctx.runs_dir, ctx.request_id), seat)
        headless = bool(identity) and target == "headless"
        if identity:
            argv: list[str] = [ctx.moxi, "comms", HARNESS, "--name", identity]
            if scope:
                argv += ["--scope", scope]
            argv += common.wrapper_words(values, ctx, wrapper=HARNESS)
            argv += flags
            argv += ["--options-file", options_file.path,
                     "--instructions-file", instructions_file.path]
        else:
            argv = [str(ctx.host), *flags,
                    "--options-file", options_file.path,
                    "--instructions-file", instructions_file.path]
        for path in values.get("instruction_files") or ():
            argv += ["--instruction-file", str(path)]
        if ctx.resume:
            argv += ["--resume", str(ctx.session_id)]
        if ctx.fork_of:
            argv += ["--fork", str(ctx.fork_of)]
        if headless:
            argv += common.headless_words(values, str(text))
            prompt, first = text, None
        else:
            if target == "headless":
                argv += ["--no-window"]
            prompt, first = None, text
    else:
        flags = []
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
        prompt, first = text, None
    if not host and "turns" in ctx.modules:
        warnings.append(HOST_WARNING)
    env = common.stamps(ctx.request_id, turns=host, granted=common.commands(values),
                        options=ctx.options(values))
    if control is not None:
        env.update(control.env)
    if not host:
        env[CONFIG_ENV] = obj_text
    if values.get("read_claude_code") is False:
        env[DISABLE_CLAUDE_CODE_ENV] = "1"
    recorded = common.recorded(HARNESS, asked, mode, fit.not_applied)
    recorded[skills.DIGEST] = config_hash
    common.check_sizes(argv, values=recorded, brief=ctx.brief, env=env,
                       prompt=prompt, is_windows=ctx.windows)
    unset = tuple(name for name in cat.env_remove if name not in env)
    return Composition(harness=HARNESS, mode=mode, target=target, argv=tuple(argv),
                       env=env, values=recorded, prompt=prompt, first=first,
                       brief=ctx.brief, options_file=options_file,
                       instructions_file=instructions_file,
                       not_applied=fit.not_applied, unset_env=unset,
                       warnings=tuple(warnings),
                       compaction_controlled=control is not None,
                       skills_hash=config_hash)


__all__ = [
    "CACHE_WORDS",
    "CONFIG_ENV",
    "DISABLE_AUTOCOMPACT_ENV",
    "DISABLE_CLAUDE_CODE_ENV",
    "HARNESS",
    "HOST_ORDER",
    "HOST_WARNING",
    "ORDER",
    "NeedsAgent",
    "NotCarried",
    "cache_row_problem",
    "comms_identity",
    "compose",
    "config_object",
    "lifetime_line",
    "mode_of",
    "refuse_cache_rows",
]
