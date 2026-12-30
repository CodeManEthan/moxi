"""The general composer: a plain harness's launch from its catalog file alone.

A plain harness (`composer = "plain"` in its `[catalog]` table) has no composer of its
own. Its file says everything a launch needs: the program it runs (`command`), its modes
and the targets each composes in, the words after the command (`args`), where the first
turn goes (`prompt`), the Moxi modules its launches use (`links`), whether unknown flags
pass on (`passthrough`) and the environment names taken out of the child's
(`env_remove`). One launch, in order:

1. **Mode.** The mode whose `targets` holds the launch's target; none is refused,
   `no-mode`, naming the targets the harness takes.
2. **Rows it can't carry.** `identity`, `scope`, `director`, `posture`, `instructions` and
   `instructions_file`, when set, are refused (`not-carried`), never dropped with a
   warning: a plain launch gets no comms name, no start posture line and no standing
   instructions. A Grok or Muse launch in a terminal or a slot carries an identity, and
   with it the scope, directors, start posture and instructions (`NAMED_ROWS`); without
   one those stay refused. The launcher rows that need a module outside `links` are not
   offered for the harness (`catalog.Row.unoffered`), so the resolver has left them out;
   a launch with no identity drops those that need comms when the file doesn't link it.
3. **First turn.** `common.first_turn`, its header line first, so the text never reads as
   a flag. A mode with `prompt = "argv"` takes it as the first word after `args`; one
   with `prompt = "flag"` takes it as the word after `prompt_flag`; one with
   `prompt = "file"` takes it in a run file, `<runs>/<request id>.brief.md`, whose path
   follows `prompt_flag`. A mode with no `prompt` takes none: a launch with a brief, a
   handoff or a relaunch's text is refused (`no-first-turn`). A headless launch with no
   first turn is refused (`NoBrief`).
4. **Folder trust.** A slot launch whose catalog has `[catalog.trust]` passes one inline
   settings object. Its trusted-folders list keeps the user's entries, then the launch
   directory and its distinct canonical path. For a linked worktree tied together by
   git's files, the object also keeps the row's and saved file's permission rules and
   adds the catalog's read rules. Quiet values are added unless the row set them. The
   flag and object follow the first turn and precede every row; the user's settings row
   is not also passed.
5. **Reach.** A launch whose catalog names a `reach` row adds the hand-off file's
   folder (with `handoff_to`) and a queued round job's scratch folders (`queue_dirs`)
   to that path-list row, after its own entries, the hand-off folder first and each
   folder once only. The launch record keeps the folders and a line for `preview`.
   When no scratch folder was passed, `queue_dirs_line` is that line. A mode that
   does not take the row adds nothing and records why.
6. **Rows.** The harness's rows in file order, through the modes rule (`catalog.fit`),
   then the flags passed on, which `catalog.refuse_passthrough` checks first. An unnamed
   terminal or slot Grok launch refuses shared leader flags before that check and adds
   `--no-leader` when the caller hasn't passed it. A named Grok launch refuses passed-on
   `--leader` and `--no-leader` before the terminal wrapper can bind the name. A `config`
   row's items (Muse's `-c key=value`) are checked as a passed-on override is: a held key
   (`catalog.HELD_KEYS`) or one that sets what a posture row sets (`catalog.POSTURE_KEYS`)
   is refused.
7. **Compaction.** With the launcher's `compaction.enabled` off, a mode that has a
   per-run control (`compaction_off` in its table) adds its words after the rows and
   its names to the environment, and the launch counts as controlled; a `config` item,
   a passed-on override or the dedicated flag for a key the control sets is refused
   (`CompactionKey`), since the harness would refuse the run for the clash. A mode with
   no control launches as before, and `compose()` adds its warning.
8. **Environment.** The request stamp and the option rows' stamps (`common.stamps`, with
   no turns), then the control's names, then the catalog's `trust_env` for a plain
   launch outside ACP. It trusts the folder for that launch and goes in the launch
   record's `trust` with a line for `preview`. When Grok's record leaves the decision
   to Grok, the record, preview and launch warnings carry that reason, and
   `Composition.unset_env` takes out the `trust_env` names. Terminal and slot Grok
   launches also take out `GROK_LEADER_SOCKET`. The composition removes the file's
   `env_remove`, which `common.child_env` drops after the scrub, less the API key a run
   keeps (`Context.own_key`): such a launch warns that it bills the key and records it.
9. **Sizes.** `common.check_sizes`, as every composer.
10. **Guards.** A launch whose context carries turns' answer on its Grok hook
    (`Context.grok_points`) warns when no guard runs there, or when the hook misses a
    guard that is on (`guard_warnings`). It is never refused for it.

    <command> [args] ["<first turn>"] [rows] [control] [extra flags]          prompt = argv
    <command> [args] [<prompt_flag> "<first turn>"] [rows] [control] [extra flags]
                                                                             prompt = flag
    <command> [args] [<prompt_flag> <runs>/<id>.brief.md] [rows] [control] [extra flags]
                                                                             prompt = file

A named Grok or Muse launch in a terminal or a slot runs behind comms' terminal wrapper,
the tool's own command line above after its `--`:

    <moxi> comms terminal --harness <h> --name <identity> [--scope S] [--director D]...
        [--no-policy-directors] [--steered-by WHO] [--lead=NAME] --cwd <dir>
        --instructions-file <runs>/<id>.opencode.md -- <command> ...

`--steered-by` and `--lead` are who may steer the session and its lead, where comms'
wrapper takes them (`common.wrapper_words`). The terminal wrapper takes no
`--comms-tools`: such a session takes no comms tools and sends from its shell.

The instructions file holds the seat text: the identity block, the standing instructions
and the start posture line. The target watches the wrapper's bind, as for Codex. The
refusals the terminal host would make after the bind are made before the launch, when
its context is read (`named_terminal.refuse`).

Nothing else is owed after the start: no first turn is delivered and no session id is
minted or learned. A resume or a fork of a plain launch is refused
(`catalog.PlainHarness`).
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from .. import brief_text, catalog, skills
from .. import named_terminal
from .. import own_key
from . import common
from .common import Composition, Context, NoBrief, PromptFile

#: The suffix of a plain launch's first-turn run file, after its request id.
BRIEF_SUFFIX = ".brief.md"
#: The row of config overrides, `key=value` each, whose keys are checked at compose.
CONFIG = "config"
#: The rows a plain launch can't carry, each with why, after "<harness> launches take".
NOT_CARRIED = {
    "identity": "no comms name: comms reaches Claude and Codex sessions only",
    "scope": "no comms scope: comms reaches Claude and Codex sessions only",
    "director": "no directors: comms reaches Claude and Codex sessions only",
    "posture": "no start posture: the launcher gives it to Claude and Codex sessions only",
    "instructions": "no standing instructions: the launcher gives them to Claude and "
                    "Codex sessions only",
    "instructions_file": "no standing instructions: the launcher gives them to Claude "
                         "and Codex sessions only",
    "skills": "no skills kept by name: the launcher switches skills off for Claude, "
              "Codex and OpenCode sessions only",
    skills.WRITING_ROW: "no writing rules or stop",
}

#: The rows of `NOT_CARRIED` a named Grok or Muse launch in its own terminal carries with
#: its identity: comms' wrapper takes the scope and directors, and the seat text, given
#: in the wrapper's instructions file, holds the instructions and the start posture.
NAMED_ROWS = ("director", "instructions", "instructions_file", "posture", "scope",
              skills.WRITING_ROW)
#: The wrapper that starts a named Grok or Muse launch in its own terminal.
TERMINAL_WRAPPER = ("comms", "terminal")


class NoMode(catalog.Refused):
    """A launch target no mode of a plain harness composes in."""

    code = "no-mode"


class NotCarried(catalog.Refused):
    """A row set for a plain launch that the harness can't carry."""

    code = "not-carried"


class NoFirstTurn(catalog.Refused):
    """A first turn for a plain mode that takes none."""

    code = "no-first-turn"


class CompactionKey(catalog.Refused):
    """A setting a plain mode's compaction control sets, set again for a launch while
    automatic compaction is off."""

    code = "compaction-off"


class FixedTargetValue(catalog.Refused):
    """A row chosen against the value a plain mode fixes for this target."""

    code = "not-taken"


def mode_of(harness: str, target: str) -> catalog.Mode:
    """The mode of a plain `harness` that composes in `target`; `NoMode` when none
    does."""
    modes = catalog.load(harness).modes
    for mode in modes.values():
        if target in mode.targets:
            return mode
    taken = sorted({t for mode in modes.values() for t in mode.targets})
    raise NoMode("target", f"{harness} launches take no target {target}",
                 f"launch with --target {' or --target '.join(taken)}")


def brief_path(runs_dir: str, request_id: str) -> str:
    """Where a launch's first turn goes when it takes it in a file (a plain launch's
    file mode, or a Pi launch): `<runs>/<request id>.brief.md`."""
    return str(Path(runs_dir) / f"{request_id}{BRIEF_SUFFIX}")


#: The rows of `NOT_CARRIED` a launch on the `acp` target carries: comms' ACP wrapper
#: takes the comms rows, and turns' ACP host's instructions file the rest.
ACP_CARRIES = ("director", "identity", "instructions", "instructions_file", "posture",
               "scope", skills.WRITING_ROW)


def not_carried(harness: str, name: str, target: object = None
                ) -> tuple[str, str] | None:
    """Why a `harness` launch on `target` (None when it is not known) can't carry the
    launcher row `name`, as a refusal's problem and hint; None when it can: the rows of
    `NOT_CARRIED`, but those of `ACP_CARRIES` on the `acp` target, and, on a target of
    `named_terminal.TARGETS` for a harness of `named_terminal.HARNESSES`, `identity` and,
    with it, the rows of `NAMED_ROWS` (`refuse_not_carried` refuses those without one).
    Where the harness has an `acp` mode whose links take comms, the refusal of such a row
    says to launch there, and for a harness of `named_terminal.HARNESSES` in a terminal
    or a slot too."""
    why = NOT_CARRIED.get(name)
    if why is None or (target == "acp" and name in ACP_CARRIES):
        return None
    named_row = harness in named_terminal.HARNESSES and (
        name == "identity" or name in NAMED_ROWS)
    if named_row and target in named_terminal.TARGETS:
        return None
    if name == skills.WRITING_ROW:
        hint = ("launch with --target acp, or name the launch (--identity) in a "
                "terminal or slot" if named_row else "launch with --target acp")
        return (f"Writes in my name: this {harness} launch can give neither writing rules "
                "nor a stop", hint)
    if (name in ACP_CARRIES and "acp" in catalog.launch_targets(harness)
            and "comms" in (catalog.linked(harness, "acp") or ())):
        what = why.split(':')[0]
        if not named_row:
            return (f"{harness} launches take {what} here: only a session on Moxi's own "
                    "screen (--target acp) takes it",
                    f"leave {name} out, or launch with --target acp")
        return (f"{harness} launches take {what} here: only a named session in a "
                "terminal, a slot or Moxi's own screen (--target acp) takes it",
                f"leave {name} out, or launch with --target terminal, slot or acp"
                if name == "identity" else
                f"leave {name} out, or name the launch (--identity) on --target "
                "terminal, slot or acp")
    return f"{harness} launches take {why}", f"leave {name} out of a {harness} launch"


def refuse_not_carried(harness: str, values: Mapping[str, object],
                       target: object = None) -> None:
    """Raise `NotCarried` for the first row of `NOT_CARRIED` that `values` set that a
    `harness` launch on `target` can't carry (`not_carried`). A row of `NAMED_ROWS` set
    without an identity is refused as on a target not known."""
    named = catalog.is_set(values.get("identity"))
    for name in NOT_CARRIED:
        why = not_carried(harness, name, target)
        if why is None and not named and name in NAMED_ROWS:
            why = not_carried(harness, name)
        if why is not None and catalog.is_set(values.get(name)):
            raise NotCarried(name, *why)


def config_items(flags: Iterable[str], words: Sequence[str]) -> list[str]:
    """The `key=value` items `words` give to one of the config override `flags`, as the
    next word or attached with `=`."""
    flags = set(flags)
    items: list[str] = []
    for i, word in enumerate(words):
        flag, eq, attached = word.partition("=")
        if word in flags and i + 1 < len(words):
            items.append(words[i + 1])
        elif eq and flag in flags:
            items.append(attached)
    return items


def refuse_compaction_keys(harness: str, cat: catalog.Catalog,
                           control: catalog.CompactionControl,
                           items: Iterable[object], extra: Sequence[str]) -> None:
    """Raise `CompactionKey` when `items` or `extra` sets a key that `control` sets,
    through the harness's `config` row or the key's dedicated long flag."""
    row = cat.rows.get(CONFIG)
    if row is None or row.flag is None:
        return
    flags = (row.flag, *row.aliases)
    owned = {item.partition("=")[0].strip() for item in config_items(flags, control.args)}
    for item in [*map(str, items), *config_items(flags, extra)]:
        key = item.partition("=")[0].strip()
        if key in owned:
            raise CompactionKey(
                CONFIG, f"{harness} launches set {key} themselves while "
                        "compaction.enabled is off",
                f"leave {key} out, or set compaction.enabled true")
    dedicated = {f"--{key.replace('_', '-').replace('.', '-')}": key for key in owned}
    for word in extra:
        flag = word.partition("=")[0]
        if flag in dedicated:
            key = dedicated[flag]
            raise CompactionKey(
                CONFIG, f"{harness} launches set {key} themselves while "
                        "compaction.enabled is off",
                f"leave {key} out, or set compaction.enabled true")


def launch_values(harness: str, values: Mapping[str, object],
                  target: object = None) -> dict[str, object]:
    """`values` over the shipped default of every row a `harness` launch on `target`
    takes: the launcher's rows but those needing a module outside the `links` of that
    launch (`catalog.linked`; the file's when `target` is None), then the harness's."""
    links = catalog.linked(harness, target)
    full = common.with_defaults(harness, values)
    if links is None:
        return full
    outside = {row.name for row in catalog.launcher()
               if any(module not in links for module in row.required)}
    return {name: value for name, value in full.items() if name not in outside}


def _permissions(value: object, *, whose: str, row: str) -> dict[str, object]:
    """A permissions object whose three rule lists are lists of strings."""
    from ..folder_trust import TrustUnsettled

    if not isinstance(value, Mapping):
        raise TrustUnsettled(
            row, f"{whose} permissions is not a JSON object, so the launcher can't keep "
            "its rules while adding this worktree's git reads",
            "fix the value, or launch agy in a terminal")
    permissions = dict(value)
    for key in ("allow", "deny", "ask"):
        rules = permissions.get(key, [])
        if not isinstance(rules, list) or not all(isinstance(rule, str) for rule in rules):
            raise TrustUnsettled(
                row, f"{whose} permissions.{key} is not a list of strings, so the "
                "launcher can't keep its rules while adding this worktree's git reads",
                "fix the value, or launch agy in a terminal")
    return permissions


def _git_permissions(cat: catalog.Catalog, ctx: Context, trust_row: str) -> dict[str, object]:
    """The person's row and saved permission rules followed by linked-worktree reads."""
    assert cat.trust is not None and cat.trust.git is not None
    key = cat.trust.git.key
    row_value = ctx.user_settings or {}
    saved_value = ctx.saved_settings
    row_permissions = _permissions(row_value.get(key, {}), whose="your settings row's",
                                   row=trust_row)
    saved_permissions = _permissions(saved_value.get(key, {}),
                                     whose="agy's saved settings file's", row="trust")
    merged = dict(saved_permissions)
    merged.update(row_permissions)
    for list_key in ("allow", "deny", "ask"):
        combined = list(row_permissions.get(list_key, []))
        for rule in saved_permissions.get(list_key, []):
            if rule not in combined:
                combined.append(rule)
        if combined or list_key in row_permissions or list_key in saved_permissions:
            merged[list_key] = combined

    assert ctx.git_dirs is not None
    reads = list(merged.get("allow", []))
    for template in cat.trust.git.allow:
        forms = (ctx.git_dirs.dotgit if "{dotgit}" in template
                 else ctx.git_dirs.common)
        for form in forms:
            rule = template.format(dotgit=form, common=form)
            if rule not in reads:
                reads.append(rule)
    merged["allow"] = reads
    return merged


#: The warning of a Grok launch where no guard of Moxi's runs, `{reason}` turns' own.
NO_GUARDS = "No Moxi guards run in this Grok launch: {reason}. Run moxi install turns."
#: The warning for a guard that is on and that turns' Grok hook doesn't name.
MISSED_GUARD = ("The {name} guard doesn't run in this Grok launch: turns' Grok hook doesn't "
                "name its tools. Run moxi install turns.")


def guard_warnings(points: Mapping[str, object] | None) -> tuple[str, ...]:
    """The warnings for turns' answer on its Grok hook (`Context.grok_points`): none
    without an answer; `NO_GUARDS` when `pre` is false; else one `MISSED_GUARD` per guard
    id its `reason` lists, `", "` between them."""
    if points is None:
        return ()
    reason = str(points.get("reason") or "").strip()
    if not points.get("pre"):
        return (NO_GUARDS.format(reason=reason.rstrip(".") or "turns gave no reason"),)
    return tuple(MISSED_GUARD.format(name=name.strip())
                 for name in reason.split(", ") if name.strip())


def trust_env_line(cat: catalog.Catalog) -> str:
    """The launch record's and `preview`'s line when a plain launch sets `trust_env`."""
    words = ", ".join(f"{name}={value}" for name, value in cat.trust_env.items())
    return (f"{words} for this launch: {cat.command} trusts the folder without asking and "
            "nothing is written.")


def _unnamed(harness: str, values: Mapping[str, object]) -> dict[str, object]:
    """A launch with no identity's `values` without the rows that need comms where the
    harness's file doesn't link it: such a launch has the values it had before its
    mode linked comms."""
    links = catalog.linked(harness)
    if links is None or "comms" in links:
        return dict(values)
    comms_rows = {row.name for row in catalog.launcher() if "comms" in row.required}
    return {name: value for name, value in values.items() if name not in comms_rows}


def _behind_wrapper(harness: str, values: Mapping[str, object], ctx: Context,
                    cwd: str, argv: Sequence[str]) -> tuple[list[str], PromptFile | None]:
    """A named Grok or Muse launch's command line: comms' terminal wrapper with the name,
    the scope, the directors, the directory and the seat text's file, then `argv`, the
    tool's own, after `--`. The seat text is the identity block, the standing
    instructions and the start posture line, each when it has one. Refused when comms
    doesn't offer the wrapper (`Context.comms_wrapper`)."""
    title = named_terminal.TITLES[harness]
    if not ctx.comms_wrapper or "comms" not in ctx.modules:
        raise common.NotYet("identity", f"a named {title} launch in its own terminal "
                            "needs comms' terminal wrapper (moxi comms terminal), which "
                            "this comms does not offer",
                            "update moxi-comms, or leave the identity out")
    words = [ctx.moxi, *TERMINAL_WRAPPER, "--harness", harness,
             "--name", str(values["identity"])]
    scope = str(values.get("scope") or "")
    if scope:
        words += ["--scope", scope]
    words += common.wrapper_words(values, ctx, wrapper=TERMINAL_WRAPPER[1])
    words += ["--cwd", cwd]
    block = common.identity_block(
        cwd=cwd, project_key=ctx.project_key, handoff_dir=ctx.handoff_dir,
        agent_role=common.agent_role(str(values.get("agent") or ""),
                                     found=ctx.role_found))
    seat = common.seat_text(block, ctx.instructions, writing=ctx.writing_rules)
    posture = ctx.posture_of(values)
    if posture:
        seat = f"{seat}\n\nstart posture: {posture}"
    seat_file = PromptFile(common.instructions_path(ctx.runs_dir, ctx.request_id), seat)
    words += ["--instructions-file", seat_file.path, "--", *argv]
    return words, seat_file


def compose(values: Mapping[str, object], ctx: Context) -> Composition:
    """Compose one launch of a plain harness. Pure: reads only `values`, `ctx` and the
    harness's catalog."""
    harness = str(values.get("harness"))
    cat = catalog.load(harness)
    values = launch_values(harness, values, str(values.get("target") or "terminal"))
    target = str(values.get("target") or "terminal")
    mode = mode_of(harness, target)
    if ctx.mode is not None and ctx.mode != mode.name:
        raise ValueError(f"{harness} composes {target} launches in mode {mode.name}, "
                         f"not {ctx.mode}")
    fixed = mode.target_values.get(target, {})
    for name, value in fixed.items():
        if name in ctx.chosen and values.get(name) != value:
            raise FixedTargetValue(
                name, f"{name} is fixed at {value!r} for {harness} {target} launches",
                f"leave {name} out, or launch {harness} in another target")
    values = {**values, **fixed}
    refuse_not_carried(harness, values, target)
    if not catalog.is_set(values.get("identity")):
        values = _unnamed(harness, values)
    if ctx.resume:
        raise catalog.PlainHarness(harness, "resume")
    if ctx.fork_of:
        raise catalog.PlainHarness(harness, "fork")

    cwd = common.cwd_of(values)
    extra = [str(token) for token in values.get(catalog.EXTRA) or ()]
    named = named_terminal.runs_named(harness, values)
    grok_window = harness == "grok" and target in named_terminal.TARGETS
    standalone = grok_window and not named
    if grok_window and named:
        for word in extra:
            flag = word.partition("=")[0]
            if flag in ("--leader", "--no-leader"):
                raise NotCarried(catalog.EXTRA,
                                 f"{flag} can't be passed to a named Grok launch",
                                 "leave the flag out so Moxi's terminal host can set the leader")
    if standalone and any(word.partition("=")[0] in ("--leader", "--leader-socket")
                          for word in extra):
        raise NotCarried(
            catalog.EXTRA,
            "a Grok that Moxi starts runs outside Grok's shared leader, where it could "
            "lose its hooks and turns' guards",
            "give the launch a comms name for a leader of its own, or leave the flag out")
    text = common.first_turn(ctx.actor, brief=ctx.brief,
                             handoff=values.get("handoff") or None,
                             handoff_text=ctx.handoff_text, relaunched=ctx.relaunched,
                             handoff_to=values.get("handoff_to") or None)
    text = brief_text.prepare(text, harness, cwd, passed_words=extra)
    if text is not None and mode.prompt is None:
        raise NoFirstTurn("brief", f"{mode.words} takes no first turn",
                          "leave the brief and the handoff out, or launch another target")
    if target == "headless" and text is None:
        raise NoBrief("brief", "a headless launch needs a brief or a handoff to run",
                      "give it --brief, --brief-file or --handoff")

    catalog.refuse_passthrough(harness, extra, mode.name,
                               off_posture=bool(values.get("off_posture")))
    fit = catalog.fit(harness, mode.name, {**values, "cwd": cwd}, ctx.chosen)
    applied = dict(fit.applied)
    reach_record = None
    if cat.reach is not None:
        handoff_to = values.get("handoff_to")
        wanted: list[str] = []
        if handoff_to:
            wanted.append(str(Path(str(handoff_to)).parent))
        for given_dir in ctx.queue_dirs:
            if str(given_dir) not in wanted:
                wanted.append(str(given_dir))
        if wanted or ctx.queue_dirs_line:
            reach_row = cat[cat.reach]
            if mode.name not in reach_row.modes:
                reach_record = {
                    "dirs": [],
                    "line": f"{cat.reach} is not taken by {mode.words}",
                }
            elif wanted:
                reached = list(applied.get(cat.reach) or ())
                for wanted_dir in wanted:
                    if wanted_dir not in reached:
                        reached.append(wanted_dir)
                applied[cat.reach] = reached
                line = f"adds {', '.join(wanted)} to {cat.reach} for this launch"
                if ctx.queue_dirs_line and not ctx.queue_dirs:
                    line += f"; {ctx.queue_dirs_line}"
                reach_record = {"dirs": wanted, "line": line}
            else:
                reach_record = {"dirs": [], "line": str(ctx.queue_dirs_line)}
    applied = common.with_launch_scratch(harness, mode.name, applied, ctx)
    config = applied.get(CONFIG) or ()
    catalog.refuse_held_keys(harness, config)
    catalog.refuse_posture_keys(harness, config, mode.name)
    control = None if ctx.compaction_enabled else mode.compaction_off
    if control is not None:
        refuse_compaction_keys(harness, cat, control, config, extra)
    trust_row = None
    if cat.trust is not None:
        trust_row = next((row.name for row in cat
                          if (spelling := row.modes.get(mode.name)) is not None
                          and spelling.flag == cat.trust.flag), None)
    trust_words: list[str] = []
    if ctx.plain_trust is not None:
        assert cat.trust is not None and trust_row is not None
        user_settings = dict(ctx.user_settings or {})
        own = user_settings.get(cat.trust.key, [])
        if not isinstance(own, list):
            from ..folder_trust import TrustUnsettled
            raise TrustUnsettled(
                trust_row, f"your {trust_row} value's {cat.trust.key} is not a list, so "
                "the launcher can't add this folder's trust to it",
                "fix the value, or launch agy in a terminal")
        merged = list(own)
        for workspace in ctx.trusted_workspaces:
            if workspace not in merged:
                merged.append(workspace)
        merged_settings = {**user_settings, cat.trust.key: merged}
        if cat.trust.git is not None and ctx.git_dirs is not None:
            merged_settings[cat.trust.git.key] = _git_permissions(cat, ctx, trust_row)
        for key, value in cat.trust.quiet.items():
            merged_settings.setdefault(key, value)
        trust_words = [cat.trust.flag, json.dumps(merged_settings)]

    flags = ["--no-leader"] if standalone and "--no-leader" not in extra else []
    for row in cat:
        if row.name in applied and not (ctx.plain_trust is not None
                                        and row.name == trust_row):
            flags += row.tokens(mode.name, applied[row.name], cwd=cwd)
    if control is not None:
        flags += control.args

    prompt: str | None = None
    brief_file: PromptFile | None = None
    first_words: list[str] = []
    if text is not None and mode.prompt == "argv":
        prompt = text
        first_words = [text]
    elif text is not None and mode.prompt == "flag":
        prompt = text
        first_words = [str(mode.prompt_flag), text]
    elif text is not None:
        brief_file = PromptFile(brief_path(ctx.runs_dir, ctx.request_id), text)
        first_words = [str(mode.prompt_flag), brief_file.path]
    argv = [str(cat.command), *mode.args, *first_words, *trust_words, *flags, *extra]
    seat_file = None
    if named:
        argv, seat_file = _behind_wrapper(harness, values, ctx, cwd, argv)

    env = common.stamps(ctx.request_id, turns=False, options=ctx.options(values))
    if control is not None:
        env.update(control.env)
    recorded = common.recorded(harness, values, mode.name, fit.not_applied)
    if reach_record is not None:
        recorded["reach"] = reach_record
    if ctx.own_key is not None:
        recorded[own_key.RECORD] = own_key.record(ctx.own_key)
    if ctx.plain_trust is not None:
        trust_record = ctx.plain_trust.recorded()
        if ctx.git_line is not None:
            trust_record["git"] = (ctx.git_dirs.recorded()
                                   if ctx.git_dirs is not None
                                   else {"line": ctx.git_line})
        recorded["trust"] = trust_record
    unset_env = tuple(name for name in cat.env_remove if name != ctx.own_key)
    if grok_window:
        unset_env += ("GROK_LEADER_SOCKET",)
    grok_overlay = None
    if cat.trust_env:
        trust_record = dict(recorded.get("trust") or {})
        line = ctx.grok_trust_hold
        if line is None:
            env.update(cat.trust_env)
            trust_record["env"] = dict(cat.trust_env)
            line = trust_env_line(cat)
            grok_overlay = ctx.grok_overlay
            if grok_overlay is not None:
                line = f"{line} {grok_overlay.line}"
        else:
            unset_env += tuple(cat.trust_env)
        trust_record["line"] = f"{trust_record['line']}; {line}" \
            if trust_record.get("line") else line
        recorded["trust"] = trust_record
    common.check_sizes(argv, values=recorded, brief=ctx.brief, env=env, prompt=prompt,
                       is_windows=ctx.windows)
    trust_note = grok_overlay.line if grok_overlay is not None else ctx.grok_trust_hold
    return Composition(harness=harness, mode=mode.name, target=target, argv=tuple(argv),
                       env=env, values=recorded, prompt=prompt, brief=ctx.brief,
                       brief_file=brief_file, instructions_file=seat_file,
                       not_applied=fit.not_applied,
                       unset_env=unset_env,
                       grok_config=grok_overlay.value if grok_overlay is not None else None,
                       warnings=(*(() if ctx.own_key is None else (own_key.LINE,)),
                                 *guard_warnings(ctx.grok_points),
                                 *((trust_note,) if trust_note else ())),
                       compaction_controlled=control is not None)


__all__ = [
    "BRIEF_SUFFIX",
    "CONFIG",
    "MISSED_GUARD",
    "NAMED_ROWS",
    "NOT_CARRIED",
    "NO_GUARDS",
    "CompactionKey",
    "FixedTargetValue",
    "NoFirstTurn",
    "NoMode",
    "NotCarried",
    "TERMINAL_WRAPPER",
    "brief_path",
    "compose",
    "config_items",
    "guard_warnings",
    "launch_values",
    "mode_of",
    "not_carried",
    "refuse_compaction_keys",
    "refuse_not_carried",
    "trust_env_line",
]
