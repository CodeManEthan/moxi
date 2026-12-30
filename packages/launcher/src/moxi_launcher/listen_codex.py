"""The seat listener: a Codex session's identity block, launch lines and, where its
launch did not give them to the host, seat instructions, and an ACP session's launch
lines, in start context.

A Claude session carries both in the system prompt file its launch appends. A Codex session
under turns' host gets them from this `start` row instead, at every source (startup,
resume, clear, compaction), as Claude's appended prompt holds across all of them. A
Codex launch that gave its seat's instructions to the host as the thread's developer
instructions records that (`compose.common.INSTRUCTIONS_HOSTED`), and this row then
holds only the identity block and the launch lines; a launch without the record, one
made before the launcher recorded it or one whose comms' wrapper takes no instructions
file, gets the instructions here. A launch
on the `acp` target, of any harness, has its standing instructions (the identity block,
the seat's instructions and the posture line) in the host's instructions file already, so
this row gives it only what that file can't hold: the session id the agent named. It
answers only for a launch this endpoint holds (`listeners.claim`), and None for a Claude
launch on another target and for an endpoint that did not claim.

The instructions are the launch's `instructions` value, or the text of its
`instructions_file`, read at each start. turns cuts start context at the launcher's share
and marks the cut. The cut takes the end, so here the launch lines (session id and start
posture) come right after the identity block and the instructions last; Claude's prompt
file, which nothing cuts, puts the launch lines last.

turns imports this module in the endpoint process at its first `start` ask, inside that
ask's share of the listeners' time, and asks it at every start of every session, Claude's
included. So it imports only the claim's module at the top; the composer's text helpers,
which load the composer and the presets with them, and the handoff folders are imported
once a launch is held. A start of a harness other than Codex reads the launch log first, to
see whether its launch runs on the `acp` target.
"""

from __future__ import annotations

import contextlib
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import listeners

log = logging.getLogger("moxi.launcher.listeners")


def instructions(values, *, warn: bool = True) -> str | None:
    """The seat's instructions: inline, or read from its file now. A file that can't be
    read gives None, logged where `warn` is true."""
    text = values.get("instructions")
    if text:
        return str(text)
    name = values.get("instructions_file")
    if not name:
        return None
    path = Path(str(name)).expanduser()
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        if warn:
            log.warning("the seat's instructions file %s can't be read: %s", path, exc)
        return None


def answer(event) -> str | list | None:
    """The identity block and instructions of a held Codex launch, the launch lines of a
    held ACP launch, or None."""
    if event.event != "start":
        return None
    conn = listeners.open_store()
    if conn is None:
        return None
    try:
        if event.harness != "codex" and not _on_acp(event, conn):
            return None
        row = listeners.claim(event, conn)
        if row is None:
            return None
        seat = held_text(row, session_id=getattr(event, "session_id", None) or row.session_id)
        if row.target == "acp" or getattr(event, "agent_id", None) is not None:
            return seat
        return _with_writing(seat, row, listeners.event_env(event), conn)
    finally:
        conn.close()


@dataclass(frozen=True)
class WritingAnswer:
    text: str
    kept: bool
    given: bool
    plan: Any


def writing_answer(seat: str, main: Path, text: str | None, pages, drafts_dir: Path | None,
                   values, env) -> WritingAnswer:
    """Budget the seat and writing text as one kept answer, before the children's kept
    answer. Admit the whole main page only if the seat still fits in the plain share
    it would get after reserving the writing text and the children's instructions."""
    from . import children, listen_children, skills, start_text

    child_text = children.parent_instructions(listen_children.children_on(values))
    off = start_text.names(values)

    def plan_for(*parts):
        length = len("\n\n".join(part for part in parts if part))
        plan = children.kept_start_plan("codex", length, env=env, off=off)
        entry = next((e for e in plan.entries if e.name == children.START_ENTRY), None) \
            if plan is not None else None
        return plan, entry, length

    if text and text.strip() and len(text) <= skills.WRITING_MAIN_CHARS:
        rules = skills.writing_start(main, text, pages, drafts_dir)
        _, entry, _ = plan_for(rules, child_text)
        if entry is not None and len(seat) <= entry.share:
            joined = f"{seat}\n\n{rules}"
            plan, entry, length = plan_for(joined, child_text)
            if entry is not None and entry.kept_chars == length:
                return WritingAnswer(joined, kept=True, given=True, plan=plan)

    reference = skills.writing_start(main, None, pages, drafts_dir)
    joined = f"{seat}\n\n{reference}"
    plan, entry, length = plan_for(joined, child_text)
    if entry is not None and entry.kept_chars == length:
        return WritingAnswer(joined, kept=True, given=False, plan=plan)
    plan, _, _ = plan_for(child_text)
    return WritingAnswer(joined, kept=False, given=False, plan=plan)


def _with_writing(seat, row, env, conn) -> str | list | None:
    from . import children, skills, store

    stamp = row.env.get(skills.WRITING_SKILL_ENV)
    if not stamp or not seat:
        return seat
    dirs = json.loads(stamp)
    skill_dir = Path(dirs["skill_dir"])
    drafts_dir = Path(dirs["drafts_dir"]) if dirs["drafts_dir"] is not None else None
    main = skill_dir / skills.SKILL_FILE
    text = None
    try:
        text = main.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        log.warning("the writing skill's main page %s can't be read: %s", main, exc)
    pages, _ = skills.writing_pages(skill_dir)
    answer = writing_answer(seat, main, text, pages, drafts_dir, row.values, env)
    if row.values.get(skills.WRITING_GIVEN) is not answer.given:
        store.add_values(conn, row.request_id, **{skills.WRITING_GIVEN: answer.given})
    if answer.kept:
        return [children.kept_api().KeptText(answer.text)]
    return answer.text


def held_text(row, *, session_id: str | None, handoff_dir_of=None,
              warn: bool = True) -> str | None:
    """What `answer` gives for the launch `row` once it holds it: an ACP launch's launch
    lines, else a Codex launch's identity block, launch lines and instructions, the
    instructions left out for a launch that gave them to the host
    (`compose.common.INSTRUCTIONS_HOSTED` true in its values); None for
    an ACP launch with no line. `row` needs `target`, `cwd`, `project_key`, `identity`,
    `scope`, `posture` and `values` (and what `handoffs.key_of_row` reads).
    `handoff_dir_of(row)` gives the block's handoff folder, or None; by default the row's
    own where it has a key (`handoffs.handoff_dir_of_row`). `warn` logs an instructions
    file that can't be read."""
    if row.target == "acp":
        return _launch_lines(session_id=session_id, posture="") or None
    from .compose.common import INSTRUCTIONS_HOSTED, identity_block, seat_text

    handoff_dir = (_handoff_dir_of if handoff_dir_of is None else handoff_dir_of)(row)
    block = identity_block(cwd=row.cwd, project_key=row.project_key, identity=row.identity,
                           scope=row.scope, handoff_dir=handoff_dir)
    launch = _launch_lines(session_id=session_id, posture=row.posture)
    # The launch lines go ahead of the instructions here, unlike in Claude's prompt file:
    # turns cuts an answer past the launcher's share from its end, and the session id and
    # posture must outlive that cut.
    hosted = row.values.get(INSTRUCTIONS_HOSTED) is True
    return seat_text(f"{block}\n\n{launch}" if launch else block,
                     None if hosted else instructions(row.values, warn=warn))


def _handoff_dir_of(row):
    """The launch's own handoff folder where it has a key, made where it is missing; None
    with no key or no notes directory."""
    from . import handoffs

    if not handoffs.key_of_row(row):
        return None
    with contextlib.suppress(handoffs.NoNotesDir):
        return handoffs.handoff_dir_of_row(row)
    return None


def _on_acp(event, conn) -> bool:
    """Whether the launch the event's session is stamped with runs on the `acp` target."""
    from . import store

    request_id = listeners.event_env(event).get(listeners.REQUEST_ENV)
    row = store.get(conn, request_id) if request_id else None
    return row is not None and row.target == "acp"


def _launch_lines(*, session_id: str | None, posture: str) -> str:
    """The launch lines (`compose.common.launch_lines`), imported once a launch is held."""
    from .compose.common import launch_lines as lines

    return lines(session_id=session_id, posture=posture)


__all__ = ["answer", "held_text", "instructions"]
