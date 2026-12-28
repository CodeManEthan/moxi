"""The Claude Code composer: a launch's values in, its argv and stamped environment out.

The mode follows from the target: `interactive` (`claude`) in this terminal or a slot,
`print` (`claude -p`) headless. A headless launch with a comms identity needs comms'
headless wrapper flags, and is refused where comms' Claude wrapper takes none
(`Context.comms_headless`).

Without comms (`print` adds `-p` after `claude`):

    claude [<opening prompt>] --session-id <U> --append-system-prompt-file <F>
      [--agent R] [--model M] [--effort E] [--tools T] [--allowedTools ...]
      [--disallowedTools ...] [--plugin-dir D ...] [<other launch additions>]
      [--mcp-config ...] [--add-dir ...] [-n NAME] [--remote-control]
      --permission-mode <P> [extra flags]

With comms and an identity, comms' wrapper runs claude, with the claude argv after `--`:

    moxi comms claude --name N [--scope S] [--director D ...] [--no-policy-directors]
      [--steered-by WHO] [--lead=NAME] [--comms-tools] --session-id <U>
      [--native-name L] -- [<opening prompt>]
      --append-system-prompt-file <F> ...

`--steered-by` and `--lead` are who may steer the session and its lead, and
`--comms-tools` gives it comms' message tools even where its shell can send, where comms'
wrapper takes them (`common.wrapper_words`).

The claude argv then carries neither `-n` (the native name goes to `--native-name`) nor
turns' launch additions, which the wrapper asks for itself. A headless launch (`print`)
gives the wrapper its headless flags and carries its opening prompt on `--brief`, not in
the claude argv, which then holds no `-p` either:

    moxi comms claude --name N [--scope S] [--director D ...] [--no-policy-directors]
      [--steered-by WHO] [--lead=NAME] [--comms-tools] --session-id <U>
      [--native-name L] --headless [--exit W ...]
      --brief <opening prompt> -- --append-system-prompt-file <F> ...

**The display name** (`-n`, or the wrapper's `--native-name`) is the `native_name` row
when `[defaults]`, a preset or a flag set it, else the launch's own `name`. The launch
records each row as it was resolved, so a `native_name` nothing set stays unset there.

A resume (`Context.resume`) passes `--resume <U>` where `--session-id` goes and no
`--session-id` to claude, so the session keeps the id it resumes. With comms the wrapper
still names that same id with its own `--session-id`, which it takes from `--resume`.

A fork (`Context.fork_of`, the session it forks) passes `--session-id <U>`, the id minted
for it, then `--resume <parent> --fork-session`: Claude Code starts the new session from a
copy of the parent's conversation and leaves the parent as it is.

**A stable prefix** (`Context.stable_prefix`) keeps the system prompt file the same for
every launch of one seat: its identity block names no directory, comms name or scope,
and the launch lines go in the first turn's `THIS LAUNCH` block instead, with the comms
name as an `identity:` line. A fork's first turn adds a `forked from:` line
(`common.forked_from`) that disowns the inherited text written for the session it forks,
and that session's comms name when it differs from the fork's own. Without a stable
prefix the identity block names them all, the launch lines end the system prompt, and
the first turn carries neither line.

**Per-run settings.** With automatic compaction off, every launch carries
`autoCompactEnabled: false` and `idleCompaction: false` in a run file of its own,
`<runs>/<request id>.settings.json`, passed as `--settings <file>` after the rows. A slot
launch in `bypassPermissions` also carries `skipDangerousModePermissionPrompt: true`.
When the launch gives settings of its own, in its `settings` row or as a `--settings`
among its extra flags, the run file holds those settings with the launcher's keys laid
over them (the user's file is read, never changed), and the run file's `--settings` takes
the place of the user's, so the argv holds one. A terminal or headless launch, or one in
another mode, carries no bypass key.

**Skills kept** (`skills`, `moxi_launcher.skills`). A launch with a `skills` row passes
one settings file, `<state>/skills/<sha-256>.json`, named by the SHA-256 of its bytes: the
per-run settings above with `skillOverrides` switching off by name every skill the session
would see that the row does not keep, merged into the launch's own `skillOverrides`. It
takes the place of the run file, so every session of a role with the same installed
skills passes the same bytes. Unless the row keeps `bundled`, the file holds
`disableBundledSkills: true` and the launch stamps `CLAUDE_CODE_DISABLE_BUNDLED_SKILLS=1`.
A plugin's skills stay listed, which one warning line says. The launch records the digest
as `skills_hash`.

**Settings.** A launch gives its settings once: a `settings` row together with a passed-on
`--settings` is refused in every target, since Claude reads only one. A `settings` row
naming a file has its `~` expanded, which Claude does not do; inline JSON passes as written.

**A tool limit** (`tool_limit`, `moxi_launcher.tool_limit`) composes `--permission-mode
dontAsk` and `--allowedTools` with the tool names its list admits, over whatever the
launch's rows set, and stamps the list for turns' tool-list guard. The launch records the
rows as asked, so a fork or a replay composes the limit again.

**No positional word follows a flag.** The opening prompt comes right after the command
(and `-p`), before every flag, and begins with its header line, so no flag placed later
can take it as a value. `--remote-control`, whose value is optional, goes out as
`--remote-control=<name>` and is followed by `--permission-mode`, so no bare token ever
follows it.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping

from .. import brief_text, catalog, run_limit, skills, tool_limit
from .. import identity as identity_mod
from . import common
from .common import Composition, Context, NoBrief, NotYet, PromptFile, SettingsFile

HARNESS = "claude"
DISABLE_AUTO_COMPACT_ENV = "DISABLE_AUTO_COMPACT"
#: Where the launch additions go among the rows.
ADDITIONS = "<launch additions>"
#: The rows in the order they are composed. A launch sets one of `session_id` and
#: `resume`, the second only on a resume.
ORDER = ("session_id", "resume", "append_system_prompt_file", "agent", "model", "effort",
         "max_budget_usd", "tools",
         "allowed_tools", "disallowed_tools", "plugin_dir", ADDITIONS, "mcp_config",
         "settings", "strict_mcp_config", "add_dir", "native_name", "remote_control",
         "permission_mode")
#: Rows the comms wrapper sets itself: they leave the claude argv.
WRAPPER_ROWS = frozenset({"session_id", "native_name"})
#: The flag that makes a resume a fork: a new session from a copy of the conversation.
FORK_FLAG = "--fork-session"


def comms_identity(values: Mapping[str, object], ctx: Context) -> str | None:
    """The launch's comms name, when it has one and comms is installed."""
    identity = values.get("identity")
    return str(identity) if identity and "comms" in ctx.modules else None


def display_name(values: Mapping[str, object]) -> str:
    """The session's display name in Claude Code: the `native_name` row when it is set,
    else the launch's `name`; empty when the launch has neither."""
    return str(values.get("native_name") or values.get("name") or "")


def mode(values: Mapping[str, object], ctx: Context) -> str:
    """The launch's mode: `print` headless, else `interactive`; the resolver's when the
    context carries it."""
    if ctx.mode is not None:
        if ctx.mode not in catalog.MODES[HARNESS]:
            raise ValueError(f"claude has no mode {ctx.mode!r}")
        return ctx.mode
    if (values.get("target") or "terminal") != "headless":
        return "interactive"
    if comms_identity(values, ctx) and not ctx.comms_headless:
        raise NotYet("identity", "a headless Claude launch with an identity needs comms' "
                     "headless wrapper flags, which this comms does not take yet",
                     "leave the identity out, or launch in this terminal or a slot")
    return "print"


def compose(values: Mapping[str, object], ctx: Context) -> Composition:
    """Compose one Claude launch. Pure: reads only `values` and `ctx`."""
    values = common.with_defaults(HARNESS, values)
    asked = values
    values = tool_limit.composed(HARNESS, values)
    if catalog.is_set(values.get("resume")):
        raise catalog.Refused("resume", "resume is not a value a launch sets",
                              "resume a session with moxi launcher resume")
    if not ctx.session_id:
        raise ValueError("a Claude launch needs its session id")
    mode_ = mode(values, ctx)
    identity = comms_identity(values, ctx)
    warnings = []
    if values.get("identity") and not identity:
        warnings.append(f"identity {values['identity']} is ignored: comms is not installed")
    scope = (str(values.get("scope") or "") or None) if identity else None
    turns = "turns" in ctx.modules
    cwd = common.cwd_of(values)

    text = common.first_turn(ctx.actor, brief=ctx.brief,
                             handoff=values.get("handoff") or None,
                             handoff_text=ctx.handoff_text, relaunched=ctx.relaunched,
                             handoff_to=values.get("handoff_to") or None,
                             context_handoff=ctx.context_handoff)
    named = identity_mod.shown(identity, scope) if identity else None
    launch = common.launch_lines(
        cwd=cwd if ctx.stable_prefix else None, session_id=ctx.session_id,
        posture=ctx.posture_of(values),
        # The name, and a fork's correction, are new at each launch: under a stable
        # prefix they go in the first turn, never in the system prompt.
        identity=named if ctx.stable_prefix else None,
        fork=(common.forked_from(ctx.fork_of, ctx.fork_of_name, named)
              if ctx.stable_prefix and ctx.fork_of else None))
    if ctx.stable_prefix:
        text = common.with_launch_lines(text, launch)
    on_argv = mode_ == "print" or not turns
    if on_argv:
        text = brief_text.prepare(
            text, HARNESS, cwd,
            passed_words=tuple(str(token) for token in values.get(catalog.EXTRA) or ()),
            settings=ctx.user_settings,
        )
    prompt, first = (text, None) if on_argv else (None, text)
    if mode_ == "print" and prompt is None:
        raise NoBrief("brief", "a headless launch needs a brief or a handoff to run",
                      "give it --brief, --brief-file or --handoff")

    block = common.identity_block(
        cwd="" if ctx.stable_prefix else cwd, project_key=ctx.project_key,
        identity=None if ctx.stable_prefix else identity,
        scope=None if ctx.stable_prefix else scope,
        handoff_dir=ctx.handoff_dir,
        agent_role=common.agent_role(str(values.get("agent") or ""), found=ctx.role_found),
        keep_warm=values.get("keep_warm") == "on")
    prompt_file = PromptFile(common.prompt_path(ctx.runs_dir, ctx.request_id),
                             common.seat_text(block, ctx.instructions,
                                              "" if ctx.stable_prefix else launch,
                                              writing=ctx.writing_rules))

    owned = {"resume" if ctx.resume else "session_id": ctx.session_id,
             "append_system_prompt_file": prompt_file.path}
    if ctx.fork_of:
        if ctx.resume:
            raise ValueError("a launch is a resume or a fork, not both")
        owned["resume"] = ctx.fork_of
    shown_as = display_name(values)
    catalog.given_settings(values)
    if values.get("settings"):
        # The row's own posture gate is the resolver's; here only a key that sets
        # what a posture row sets is refused, in the settings the run file is built from.
        if ctx.settings is not None:
            ctx.settings.refuse(HARNESS, mode_, off_posture=True)
        values = {**values, "settings": common.settings_arg(str(values["settings"]))}
    fit = catalog.fit(HARNESS, mode_, {**values, "native_name": shown_as, **owned},
                      ctx.chosen)
    fit = dataclasses.replace(fit, applied=common.with_launch_scratch(HARNESS, mode_,
                                                                   fit.applied, ctx))
    additions = ctx.additions if (turns and not identity) else None
    extra = [str(token) for token in values.get(catalog.EXTRA) or ()]
    catalog.refuse_passthrough(HARNESS, extra, mode_,
                               off_posture=bool(values.get("off_posture")),
                               settings=ctx.settings)
    managed_settings: dict[str, object] = {}
    if not ctx.compaction_enabled:
        managed_settings.update({"autoCompactEnabled": False, "idleCompaction": False})
    if mode_ == "interactive" and common.skip_key_owed(HARNESS, values):
        managed_settings[common.SKIP_BYPASS_WARNING] = True
    settings_file = None
    sandboxed = bool(getattr(ctx.seat, "sandboxed", False))
    keep = skills.kept_names(values)
    skills_hash = None
    if keep:
        listing = ctx.skills or ()
        text = skills.text_of(skills.claude_settings(ctx.user_settings, managed_settings,
                                                     listing, keep))
        # A sandboxed seat's file gets its sandbox block at launch, so it is its own.
        settings_file = SettingsFile(common.settings_path(ctx.runs_dir, ctx.request_id)
                                     if sandboxed else
                                     skills.settings_path(ctx.skills_dir, text), text)
        skills_hash = skills.digest(text)
        extra = common.without_settings(extra)
        left = skills.plugin_left(listing, keep)
        if left is not None:
            warnings.append(left)
    elif managed_settings or ctx.user_settings is not None or sandboxed:
        settings_file = common.settings_file(ctx.runs_dir, ctx.request_id,
                                             ctx.user_settings, managed_settings)
        extra = common.without_settings(extra)

    rows = catalog.load(HARNESS).rows
    flags: list[str] = []
    for name in ORDER:
        if name == ADDITIONS:
            flags += list(additions.argv) if additions is not None else []
        elif (name in fit.applied and not (identity and name in WRAPPER_ROWS)
              and not (settings_file is not None and name == "settings")):
            flags += rows[name].tokens(mode_, fit.applied[name], cwd=cwd)
            if name == "resume" and ctx.fork_of:
                flags.append(FORK_FLAG)
    if settings_file is not None:
        flags += [catalog.SETTINGS_FLAG, settings_file.path]
    headless = bool(identity) and mode_ == "print"
    tail = ([prompt] if prompt is not None and not headless else []) + flags + extra

    if identity:
        argv = [ctx.moxi, "comms", HARNESS, "--name", identity]
        if scope:
            argv += ["--scope", scope]
        argv += common.wrapper_words(values, ctx, wrapper=HARNESS)
        argv += ["--session-id", ctx.session_id]
        if shown_as:
            argv += ["--native-name", shown_as]
        if headless:
            argv += common.headless_words(values, str(prompt))
        argv += ["--", *tail]
    else:
        argv = [HARNESS] + (["-p"] if mode_ == "print" else []) + tail

    if additions is not None:
        warnings += list(additions.notes)
    env = common.stamps(ctx.request_id, turns=turns, additions=additions,
                        fork_of=ctx.fork_of,
                        warn_at=str(values.get("warn_at") or "") or None,
                        notes_dir=str(values.get("notes_dir") or "") or None,
                        granted=common.commands(values),
                        options=ctx.options(values))
    if not ctx.compaction_enabled:
        env[DISABLE_AUTO_COMPACT_ENV] = "1"
    if keep and skills.BUNDLED not in keep:
        env[skills.BUNDLED_ENV] = "1"
    env.update(tool_limit.stamps(HARNESS, values, cwd))
    env.update(run_limit.stamps(values))
    recorded = common.recorded(HARNESS, asked, mode_, fit.not_applied)
    if skills_hash is not None:
        recorded[skills.DIGEST] = skills_hash
    common.check_sizes(argv, values=recorded, brief=ctx.brief, env=env, prompt=prompt,
                       is_windows=ctx.windows)
    return Composition(harness=HARNESS, mode=mode_,
                       target=str(values.get("target") or "terminal"), argv=tuple(argv),
                       env=env, values=recorded, prompt=prompt, first=first,
                       brief=ctx.brief, prompt_file=prompt_file,
                       settings_file=settings_file, not_applied=fit.not_applied,
                       warnings=tuple(warnings),
                       compaction_controlled=not ctx.compaction_enabled,
                       skills_hash=skills_hash)


__all__ = [
    "ADDITIONS",
    "DISABLE_AUTO_COMPACT_ENV",
    "FORK_FLAG",
    "HARNESS",
    "ORDER",
    "WRAPPER_ROWS",
    "comms_identity",
    "compose",
    "display_name",
    "mode",
]
