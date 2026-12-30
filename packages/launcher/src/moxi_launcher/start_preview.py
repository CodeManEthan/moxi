"""The launcher's start preview: what a launch's agent would get of the launcher at its
start, for turns' start count (the group `moxi.turns.start_previews`), worked out before
the launch.

Standard library only when imported: turns imports the entry in a thread of its own at
each count, and `preview` loads the rest at its call. It gives turns' own part type,
`StartPart`, from `moxi.modules.load("turns", interface=17)`, and None with no turns of
that interface.

A `PreviewRequest` alone can't say what the launcher composed, so `api.preview` puts a
`LaunchStart` on the composition (`launch_start`) and `api.start_count` hands it on in the
request's `settings` under `SETTING`. Without one `preview` raises `LookupError`: the
launcher can't tell, and turns shows its row as unknown. The rest of the settings are
the launch's values (`target`, `cwd`, `notes_dir`, `handoff`, `children`, `skills`,
`instructions` and `instructions_file` among them).

The parts, each only where it has text, in the order of the launcher's `start` rows; None
with none:

- **the seat text** (route `launch`): the text of the composition's `instructions_file`
  where it has one (over ACP, under turns' OpenCode host, behind comms' terminal
  wrapper), else of its `prompt_file` (Claude Code's and Pi's system prompt file). Under
  turns' Codex host that file holds the seat's instructions alone, which the host gives
  as the thread's developer instructions, and the part's note is `HOSTED_NOTE`;
- **a Codex session's block**, with its instructions where the launch did not give them
  to the host, under turns' host, and **an ACP session's
  launch lines**, by the function the seat listener's `start` row uses
  (`listen_codex.held_text`). The session id isn't known before the launch, so it is
  `NO_SESSION_ID`, of a UUID's length: a tool whose ids have another length gets a text
  that differs by those few characters;
- **the handoff lines** (`listen_handoff`'s `_lines`), where start-list text reaches a
  launch that isn't headless, a fork or a relaunch (`RELAUNCH_ENV` in the request's
  environment). The key is the launch's (`handoffs.key_of_row`, a bad key not logged
  again), the folder its handoff folder (`handoffs.handoff_dir`, made nowhere and logged
  nowhere), and the launch log is read read-only, at most `LOG_WAIT_S` for its lock.
  The handoff the launch is given
  counts as picked, as it does once its row is written. No handoff folder, or a notes
  that can't be read: no lines, as at a start. No launch log, or one from before
  handoffs were recorded: nothing was picked. A log locked past the wait, broken or
  written by a newer launcher raises;
- **the helpers' `parent_instructions`**, as kept text, and **a line for each helper that
  starts only when asked** (`listen_children.start_texts`);
- **the skill `moxi-handoff`**: `- <name>: <description>` from the front matter of the
  `SKILL.md` placed for the tool, by the rules rounds' preview uses for its own skill: the
  tool's skills folder of `moxi.place.harnesses`, in the request's environment, and for
  OpenCode also `.claude/skills` in the home unless one of OpenCode's switches is `1` or
  `true`. A launch whose `skills` setting lists skills and not this one has no part, and
  neither has one where the skill isn't placed. `name` and `description` are read as one
  line each; a placed file that doesn't give both that way raises.

An empty request environment means this process's. The preview starts no program, writes
no file, claims no launch, binds no name, logs nothing and uses no network; SQLite can
create the launch log's WAL and SHM sidecars, and the log's own bytes stay.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field

#: turns' interface whose start count this preview answers.
TURNS_INTERFACE = 17
#: The request setting that carries the launch's `LaunchStart`.
SETTING = "launch_start"
#: The session id the Codex and ACP texts carry before the launch has one.
NO_SESSION_ID = "00000000-0000-0000-0000-000000000000"
#: The skill the launcher ships, and its file.
SKILL = "moxi-handoff"
SKILL_FILE = "SKILL.md"
#: How long the launch log's lock is waited for, in seconds.
LOG_WAIT_S = 1.0
#: The notes of the seat text's parts: the block with the instructions, the
#: instructions a Codex launch gave turns' host, and the block such a launch's start row
#: keeps.
SEAT_NOTE = "its name and instructions"
HOSTED_NOTE = "its instructions"
NAME_NOTE = "its name"
#: The launch settings this preview reads.
SKILLS_SETTING = "skills"
TARGET_SETTING = "target"
#: OpenCode's switches that turn off its read of Claude Code's skills folder.
OPENCODE_DISABLE_CLAUDE_CODE_ENV = "OPENCODE_DISABLE_CLAUDE_CODE"
OPENCODE_DISABLE_CLAUDE_CODE_SKILLS_ENV = "OPENCODE_DISABLE_CLAUDE_CODE_SKILLS"
OPENCODE_DISABLE_EXTERNAL_SKILLS_ENV = "OPENCODE_DISABLE_EXTERNAL_SKILLS"
#: What turns on one of OpenCode's switches.
_SWITCHED = frozenset({"1", "true"})
#: What may not open a front matter value read as one line: YAML's quotes, block scalars,
#: flow collections, anchors, tags and other indicators.
_NOT_PLAIN = tuple("\"'|>[]{}&*!%@`#,?:-")


@dataclass(frozen=True)
class LaunchStart:
    """What the launcher composed for one launch's start, as `api.preview` gives it on the
    composition: the seat text (`seat_text`, kept out of the `repr`), the launch's comms
    name and scope, its project key, its preset's kind and name, its start posture, the
    mode its composer built, whether it is a fork and whether start-list text reaches it."""

    seat_text: str = field(repr=False)
    identity: str | None
    scope: str | None
    project_key: str | None
    preset_kind: str | None
    preset_name: str | None
    posture: str
    composed_mode: str
    is_fork: bool
    start_list_reached: bool = field(repr=False)
    writing_start: str | None = field(default=None, repr=False)
    keeps_writing_start: bool = False


def launch_start(composition, resolved, *, is_fork: bool) -> LaunchStart:
    """The `LaunchStart` of `composition`, using `resolved` (`presets.Resolved`) and
    `start_text.reached`."""
    from . import start_text

    run_file = composition.instructions_file or composition.prompt_file
    return LaunchStart(
        seat_text=run_file.text if run_file is not None else "",
        identity=getattr(resolved, "identity", None),
        scope=getattr(resolved, "scope", None),
        project_key=getattr(resolved, "project_key", None),
        preset_kind=getattr(resolved, "preset_kind", None),
        preset_name=getattr(resolved, "preset_name", None),
        posture=str(getattr(resolved, "posture", None) or ""),
        composed_mode=composition.mode, is_fork=is_fork,
        start_list_reached=start_text.reached(composition),
        writing_start=composition.writing_start, keeps_writing_start=composition.keeps_writing_start)


def preview(request) -> list | None:
    """The launcher's parts of a launch's start (module text), or None with none or with
    no turns of `TURNS_INTERFACE`. Raises `LookupError` without a `LaunchStart` in the
    request's settings."""
    settings = getattr(request, "settings", None) or {}
    start = settings.get(SETTING)
    if not isinstance(start, LaunchStart):
        raise LookupError("the request carries no LaunchStart: the launcher can't tell "
                          "what its launch would start with")
    from moxi import modules

    found = modules.load("turns", interface=TURNS_INTERFACE)
    if not getattr(found, "ok", False) or found.api is None:
        return None
    part = found.api.StartPart
    env = dict(getattr(request, "env", None) or {}) or dict(os.environ)
    harness = str(getattr(request, "harness", "") or "")
    out = []
    hosted = _instructions_hosted(settings)
    if start.seat_text:
        out.append(part(kind="text", text=start.seat_text, route="launch",
                        note=HOSTED_NOTE if hosted else SEAT_NOTE))
    held = _held(harness, start, settings, env)
    if held is not None:
        text, note = held
        out.append(part(kind="text", text=text, note=note, kept=start.keeps_writing_start))
    lines = _handoff_lines(start, settings, env)
    if lines:
        out.append(part(kind="text", text=lines, note="waiting handoffs"))
    from . import listen_children

    instructions, asked = listen_children.start_texts(
        listen_children.children_on(settings))
    if instructions:
        out.append(part(kind="text", text=instructions, kept=True,
                        note="its helpers' instructions"))
    if asked:
        out.append(part(kind="text", text=asked, note="the helpers it can start"))
    skill = _skill(harness, env, settings)
    if skill is not None:
        out.append(part(kind="skill", text=skill, note="a skill's name and line"))
    return out or None


def _row(start: LaunchStart, settings: Mapping[str, object], cwd: str):
    """The launch row the seat listener would hold, as far as its texts read it."""
    from types import SimpleNamespace

    return SimpleNamespace(
        target=settings.get(TARGET_SETTING), cwd=cwd, project_key=start.project_key,
        identity=start.identity, scope=start.scope, posture=start.posture,
        preset_kind=start.preset_kind, preset_name=start.preset_name, values=settings)


def _cwd(settings: Mapping[str, object]) -> str:
    return str(settings.get("cwd") or "")


def _handoffs_dir(start: LaunchStart, settings: Mapping[str, object], env):
    """The launch's handoff folder as `handoffs.handoff_dir` names it, made nowhere and
    logged nowhere. Raises `handoffs.NoNotesDir` as that does."""
    from . import handoffs

    return handoffs.handoff_dir(_cwd(settings), notes_dir=settings.get("notes_dir") or None,
                                env=env, create=False, warn=False)


def _held(harness: str, start: LaunchStart, settings: Mapping[str, object],
          env) -> tuple[str, str] | None:
    """An ACP launch's launch lines, or a Codex host launch's block and instructions,
    with the row's note; None for any other launch and for no text."""
    from . import handoffs, listen_codex

    target = settings.get(TARGET_SETTING)
    if target == "acp":
        note = "its session id"
    elif harness == "codex" and start.composed_mode == "host":
        note = NAME_NOTE if _instructions_hosted(settings) else SEAT_NOTE
        if start.writing_start is not None:
            return start.writing_start, note
    else:
        return None

    def handoff_dir_of(row):
        if not handoffs.key_of_row(row, warn=False):
            return None
        try:
            return _handoffs_dir(start, settings, env)
        except handoffs.NoNotesDir:
            return None

    text = listen_codex.held_text(_row(start, settings, _cwd(settings)),
                                  session_id=NO_SESSION_ID, handoff_dir_of=handoff_dir_of,
                                  warn=False)
    return (text, note) if text else None


def _instructions_hosted(settings: Mapping[str, object]) -> bool:
    """Whether the launch gave its seat's instructions to turns' Codex host
    (`compose.common.INSTRUCTIONS_HOSTED`, which only a Codex launch records)."""
    from .compose.common import INSTRUCTIONS_HOSTED

    return settings.get(INSTRUCTIONS_HOSTED) is True


def _handoff_lines(start: LaunchStart, settings: Mapping[str, object], env) -> str:
    """The handoff lines a start of the launch would show (`listen_handoff`), joined."""
    from . import handoffs, listen_handoff, listeners

    if (not start.start_list_reached or settings.get(TARGET_SETTING) == "headless"
            or start.is_fork
            or env.get(listeners.RELAUNCH_ENV)):
        return ""
    key = handoffs.key_of_row(start, warn=False)
    try:
        where = _handoffs_dir(start, settings, env)
    except handoffs.NoNotesDir:
        return ""
    handoff = settings.get("handoff")
    given = (str(handoff),) if handoff else ()
    return "\n".join(_log_read(env, lambda conn: listen_handoff._lines(
        conn, where, key, given=given)))


def _log_read(env, read):
    """`read` of the launch log opened read-only, without migrating it, its lock waited
    for at most `LOG_WAIT_S`; `read(None)` with no launch log, an empty one, or one at
    version 0. Raises `store.Busy` for a lock held past the wait,
    `moxi.store.StoreTooNew` for a log a newer launcher wrote, and SQLite's own error for
    a broken one."""
    import sqlite3

    from moxi import store as core_store

    from . import store

    db = store.path(env)
    if not db.exists():
        return read(None)
    try:
        conn = core_store.connect_read_only(db, timeout_s=LOG_WAIT_S)
    except core_store.StoreError:
        if not db.exists():
            return read(None)
        raise
    try:
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        if version > len(store.STEPS):
            raise core_store.StoreTooNew(str(db), version, len(store.STEPS))
        if version == 0:
            return read(None)
        tables = {name for (name,) in conn.execute(
            "SELECT name FROM sqlite_schema WHERE type = 'table'")}
        missing = {"launches", "picks"} - tables
        if missing:
            raise sqlite3.DatabaseError(
                f"the launch log is missing required tables: {', '.join(sorted(missing))}")
        return read(conn)
    except sqlite3.OperationalError as exc:
        if store._busy(exc):
            raise store.Busy(f"the launch log is busy: {exc}") from exc
        raise
    finally:
        conn.close()


# -- the skill ---------------------------------------------------------------------------


def _skill(harness: str, env, settings: Mapping[str, object]) -> str | None:
    """The skill's line as the tool `harness` lists it, or None where the launch keeps
    other skills or it is not placed for that tool."""
    kept = settings.get(SKILLS_SETTING)
    if isinstance(kept, str):
        kept = [kept]
    if kept and SKILL not in kept:
        return None
    file = _placed(harness, env)
    if file is None:
        return None
    return skill_line(file.read_text(encoding="utf-8"))


def _placed(harness: str, env):
    """The `SKILL.md` of the skill placed for `harness`, or None: in the tool's skills
    folder, and for OpenCode under `.claude/skills` in the home unless its switches turn
    that read off."""
    from moxi import paths, place

    table, _skipped = place.harnesses(env=env)
    row = table.get(harness)
    skill_dirs = [row.skills] if row is not None and row.skills is not None else []
    if harness == "opencode" and not any(
            str(env.get(name, "")).strip().lower() in _SWITCHED
            for name in (OPENCODE_DISABLE_CLAUDE_CODE_ENV,
                         OPENCODE_DISABLE_CLAUDE_CODE_SKILLS_ENV,
                         OPENCODE_DISABLE_EXTERNAL_SKILLS_ENV)):
        skill_dirs.append(paths.home(env) / ".claude" / "skills")
    for skills_dir in skill_dirs:
        file = skills_dir / SKILL / SKILL_FILE
        if file.exists():
            return file
    return None


def skill_line(text: str) -> str:
    """`- <name>: <description>` from the front matter of a `SKILL.md`, each read as the
    text after its key on one line of its own. Raises `ValueError` where the block isn't
    closed or doesn't give both that way: a value missing, quoted, opening a block or
    another YAML form, holding a comment or a mapping, or going on to the next line."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("the skill has no front matter")
    end = next((i for i, line in enumerate(lines[1:], start=1) if line.rstrip() == "---"),
               None)
    if end is None:
        raise ValueError("the skill's front matter isn't closed")
    block = lines[1:end]
    found: dict[str, str] = {}
    for position, line in enumerate(block):
        key, colon, value = line.partition(":")
        if not colon or key not in ("name", "description"):
            continue
        value = value.strip()
        after = block[position + 1] if position + 1 < len(block) else ""
        if (not value or value.startswith(_NOT_PLAIN) or " #" in value or ": " in value
                or value.endswith(":") or (after[:1] in (" ", "\t") and after.strip())):
            raise ValueError(f"the skill's {key} isn't one line of plain text")
        found[key] = value
    if set(found) != {"name", "description"}:
        raise ValueError("the skill's front matter needs a name and a description")
    return f"- {found['name']}: {found['description']}"


__all__ = ["NO_SESSION_ID", "SETTING", "SKILL", "TURNS_INTERFACE", "LaunchStart",
           "launch_start", "preview", "skill_line"]
