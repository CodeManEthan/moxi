"""The Pi composer: a launch's values in, its argv and stamped environment out.

The mode follows from the target: `interactive` (`pi`, its TUI) in this terminal or a
slot, `print` (`pi -p`) headless. With comms and an identity, comms' Pi wrapper runs
`pi`, with the `pi` argv after `--`:

    moxi comms pi --name N [--scope S] [--director D ...] [--no-policy-directors]
      [--steered-by WHO] [--lead=NAME] [--comms-tools] --session-id <U>
      [--headless [--exit W ...] --brief <first turn>] -- [pi flags]

`--steered-by` and `--lead` are who may steer the session and its lead, and
`--comms-tools` gives it comms' message tools even where its shell can send, where comms'
wrapper takes them (`common.wrapper_words`).

The wrapper asks turns for its additions itself, so the `pi` argv then carries
neither `--session-id` nor them.

    pi [-p] --session-id <U> --append-system-prompt <F> [--model M] [--thinking T]
      [--tools A,B] [--exclude-tools C] [--no-context-files] [--no-skills]
      [--no-prompt-templates] [--no-mcp] [--session-dir D] [-e <turns' extension>]
      [extra flags] [-- <first-turn line> @<first-turn file>]

**The session id** is minted before the start and passed as `--session-id`, so the
launch is found by it from the first moment. A resume (`Context.resume`) passes
`--session <U>` in its place, which opens the session it names. A fork
(`Context.fork_of`) passes `--fork <parent file> --session-id <U>`: the parent's absolute
session file as its ready recorded it (`Context.pi_fork_file`), never its id; with none
recorded it is refused `no-record-file`.

**Folder trust** is settled on the argv (`Context.pi_trust`, `codex_trust.settle_pi`):
`--approve` with `trust_cwd` on or no saved decision for the folder, nothing when Pi's
`trust.json` saves one. The case and what was passed are recorded as the launch's `trust`
value. The launcher never writes `trust.json`.

**The first turn** (`common.first_turn`, its header line first) goes in a run file,
`<runs>/<request id>.brief.md`, passed as its own `@<file>` word after `--` on every
system. Pi reads a text `@<file>` into its first prompt, so the whole multi-line turn
reaches Pi as its first turn; no word of it rides the command line, where a Windows
batch command (`pi.cmd`) would cut it at its first newline. Pi sends it as the
session's first turn in both modes; a headless launch with none is refused (`NoBrief`).
Pi wraps the file's text as an attached `<file>` and puts a positional word after it in
the same message, so one plain line (`FIRST_TURN_LINE`, before the file word) tells the
model the file above is its request. The line holds no newline and none of cmd.exe's
metacharacters, so it reaches Pi whole on every system.

**The seat** (the identity block, the instructions and the launch lines) goes in the
system prompt file, `<runs>/<request id>.prompt.md`, written before the start and passed
as `--append-system-prompt <file>`.

**turns.** With turns installed, its launch additions for Pi (the `-e` that loads its
extension, the endpoint and the guard table's record in the environment) go after the
rows. A headless launch is refused at start where turns can't serve a Pi run's endpoint
(`Context.pi_leg`, turns' own answer, false on Windows): it would run unguarded.

**Compaction.** With the launcher's `compaction.enabled` off, the mode's control
(`compaction_off` in Pi's catalog) is stamped, and the launch counts as controlled only
when turns' additions load the extension that reads it (`-e`); otherwise `compose()`
adds its warning and the launch goes ahead.
"""

from __future__ import annotations

from collections.abc import Mapping

from .. import catalog, run_limit, tool_limit
from . import common, plain
from .common import Composition, Context, NoBrief, NotYet, PromptFile

HARNESS = "pi"
#: The flag that opens a session by id: a resume's, in the place of `--session-id`.
RESUME_FLAG = "--session"
#: The flag that starts a session from a copy of the parent's session file.
FORK_FLAG = "--fork"
#: The flag that trusts the project's own files for this run.
APPROVE_FLAG = "--approve"
#: The row a launch turns folder trust on with, and the value its trust is recorded as.
TRUST_ROW = "trust_cwd"
TRUST = "trust"
#: The flag that gives Pi the seat's system prompt file.
PROMPT_FLAG = "--append-system-prompt"
#: The word that ends Pi's flags; the first turn follows it.
END = "--"
#: The plain line sent with the first-turn file: Pi joins it after the file's text in one
#: message. No newline and no cmd.exe metacharacter (& | % ^ < > " !).
FIRST_TURN_LINE = ("The file above is your first turn: act on it as the request of the "
                   "person who launched you.")
#: turns' flag that loads its extension, which reads the compaction control.
EXTENSION_FLAG = "-e"
#: The rows in the order they are composed.
ORDER = ("session_id", "model", "thinking", "tools", "exclude_tools", "context_files",
         "skill_discovery", "prompt_templates", "mcp", "session_dir")
#: What a headless launch where turns can't serve Pi's endpoint is refused with.
UNSERVED = ("a headless Pi launch would run unguarded: turns can't serve a Pi run's "
            "endpoint on this system")
UNSERVED_HINT = "launch Pi in a terminal or a slot, where it runs with turns' notice"


def mode(values: Mapping[str, object], ctx: Context) -> str:
    """The launch's mode: `print` headless, else `interactive`; the resolver's when the
    context carries it."""
    if ctx.mode is not None:
        if ctx.mode not in catalog.MODES[HARNESS]:
            raise ValueError(f"pi has no mode {ctx.mode!r}")
        return ctx.mode
    return "print" if (values.get("target") or "terminal") == "headless" else "interactive"


def compose(values: Mapping[str, object], ctx: Context) -> Composition:
    """Compose one Pi launch. Pure: reads only `values` and `ctx`."""
    values = common.with_defaults(HARNESS, values)
    asked = values
    values = tool_limit.composed(HARNESS, values)
    if not ctx.session_id:
        raise ValueError("a Pi launch needs its session id")
    fork = bool(ctx.fork_of) and not ctx.resume
    if fork and not ctx.pi_fork_file:
        raise catalog.Refused("fork", f"session {ctx.fork_of} has recorded no Pi session "
                              "file to fork (no-record-file)",
                              "the parent has not started a Pi session yet")
    identity = str(values["identity"]) if values.get("identity") and "comms" in ctx.modules else None
    scope = (str(values.get("scope") or "") or None) if identity else None
    if values.get("skills"):
        raise NotYet("skills", "a Pi launch keeps no skills by name",
                     "leave skills out, or set skill_discovery off")
    mode_ = mode(values, ctx)
    turns = "turns" in ctx.modules
    if mode_ == "print" and turns and ctx.pi_leg is False:
        raise NotYet("target", UNSERVED, UNSERVED_HINT)
    warnings = []
    if values.get("identity") and not identity:
        warnings.append(f"identity {values['identity']} is ignored: comms is not installed")
    cwd = common.cwd_of(values)

    text = common.first_turn(ctx.actor, brief=ctx.brief,
                             handoff=values.get("handoff") or None,
                             handoff_text=ctx.handoff_text, relaunched=ctx.relaunched,
                             handoff_to=values.get("handoff_to") or None,
                             context_handoff=ctx.context_handoff)
    launch = common.launch_lines(cwd=cwd if ctx.stable_prefix else None,
                                 session_id=ctx.session_id,
                                 posture=ctx.posture_of(values))
    if ctx.stable_prefix:
        text = common.with_launch_lines(text, launch)
    if mode_ == "print" and text is None:
        raise NoBrief("brief", "a headless launch needs a brief or a handoff to run",
                      "give it --brief, --brief-file or --handoff")

    block = common.identity_block(
        cwd="" if ctx.stable_prefix else cwd, project_key=ctx.project_key,
        handoff_dir=ctx.handoff_dir,
        agent_role=common.agent_role(str(values.get("agent") or ""), found=ctx.role_found),
        keep_warm=values.get("keep_warm") == "on")
    prompt_file = PromptFile(common.prompt_path(ctx.runs_dir, ctx.request_id),
                             common.seat_text(block, ctx.instructions,
                                              "" if ctx.stable_prefix else launch,
                                              writing=ctx.writing_rules))

    owned = {} if ctx.resume else {"session_id": ctx.session_id}
    fit = catalog.fit(HARNESS, mode_, {**values, **owned}, ctx.chosen)
    extra = [str(token) for token in values.get(catalog.EXTRA) or ()]
    catalog.refuse_passthrough(HARNESS, extra, mode_,
                               off_posture=bool(values.get("off_posture")))
    additions = ctx.additions if (turns and not identity) else None

    rows = catalog.load(HARNESS).rows
    flags: list[str] = [RESUME_FLAG, ctx.session_id] if ctx.resume else []
    if fork:
        flags += [FORK_FLAG, str(ctx.pi_fork_file)]
    for name in ORDER:
        if name in fit.applied:
            flags += rows[name].tokens(mode_, fit.applied[name], cwd=cwd)
    flags += [PROMPT_FLAG, prompt_file.path]
    trust = ctx.pi_trust
    if trust is not None and trust.level is not None:
        flags.append(APPROVE_FLAG)
    if additions is not None:
        flags += list(additions.argv)
    brief_file = (PromptFile(plain.brief_path(ctx.runs_dir, ctx.request_id), text)
                  if text is not None else None)
    if identity:
        tail = []
        skip = False
        for token in flags:
            if skip:
                skip = False
                continue
            if token == "--session-id":
                skip = True
                continue
            tail.append(token)
        tail += extra
        if brief_file is not None and mode_ != "print":
            tail += [END, FIRST_TURN_LINE, f"@{brief_file.path}"]
        argv = [ctx.moxi, "comms", HARNESS, "--name", identity]
        if scope:
            argv += ["--scope", scope]
        argv += common.wrapper_words(values, ctx, wrapper=HARNESS)
        argv += ["--session-id", ctx.session_id]
        if mode_ == "print":
            argv += common.headless_words(values, text or "")
        argv += ["--", *tail]
    else:
        argv = [HARNESS] + (["-p"] if mode_ == "print" else []) + flags + extra
        if brief_file is not None:
            argv += [END, FIRST_TURN_LINE, f"@{brief_file.path}"]

    if additions is not None:
        warnings += list(additions.notes)
    env = common.stamps(ctx.request_id, turns=turns, additions=additions,
                        warn_at=str(values.get("warn_at") or "") or None,
                        notes_dir=str(values.get("notes_dir") or "") or None,
                        granted=common.commands(values),
                        options=ctx.options(values))
    controlled = False
    if not ctx.compaction_enabled:
        control = catalog.load(HARNESS).modes[mode_].compaction_off
        if control is not None:
            env.update(control.env)
            controlled = bool(identity) or (additions is not None and EXTENSION_FLAG in additions.argv)
    env.update(tool_limit.stamps(HARNESS, values, cwd))
    env.update(run_limit.stamps(values))
    recorded = common.recorded(HARNESS, asked, mode_, fit.not_applied)
    if trust is not None:
        recorded[TRUST] = trust.recorded()
    common.check_sizes(argv, values=recorded, brief=ctx.brief, env=env, prompt=text,
                       is_windows=ctx.windows)
    return Composition(harness=HARNESS, mode=mode_,
                       target=str(values.get("target") or "terminal"), argv=tuple(argv),
                       env=env, values=recorded, brief=ctx.brief,
                       prompt_file=prompt_file, brief_file=brief_file,
                       not_applied=fit.not_applied,
                       warnings=tuple(warnings), compaction_controlled=controlled)


__all__ = ["APPROVE_FLAG", "END", "EXTENSION_FLAG", "FIRST_TURN_LINE", "FORK_FLAG",
           "HARNESS", "ORDER", "PROMPT_FLAG", "RESUME_FLAG", "TRUST", "TRUST_ROW", "UNSERVED",
           "UNSERVED_HINT", "compose", "mode"]
