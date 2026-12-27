"""The launcher's child rows: firing a launch's children at its prompts, and ending them.

Each runs in the session's turns endpoint, for a launch this endpoint holds
(`listeners.claim`):

- `start`, in a parent: the `parent_instructions` of each child on for the launch, as
  kept text turns gives whole before it shares the start; then one line for each child
  on for the launch with `trigger = "none"`, which starts only when asked, telling the
  agent it may start it with `moxi launcher child NAME "<text>"`.
- `prompt`, in a parent: each child on for the launch (its row's `children`) with
  `trigger = "prompt-submit"` whose `trigger_prompts` admits the prompt fires. The row
  mints the firing's invocation id, starts the detached firing process
  (`firing.start`), notes the firing when a status line reads it (`firing.note_fired`,
  `listen_status.noted`), and answers turns a `Fired` for it, which registers the
  invocation with this endpoint and holds the prompt as the child's `hold` says. For a
  child that lives until its report, the firing goes through the child's feed: under
  `refire = "feed"` it waits in the queue while a fork still runs, and under `replace`
  it becomes the feed's current firing (`feed.claim`), so the main agent's asks reach
  the fork it starts. `own` admits the
  person's own prompts; `own-and-deliveries` those and turns deliveries, less one whose
  every sender is a granted sender of one of this launch's children, so a child's report
  never fires a child. What only the running session can tell (the session has no comms
  name for a child that reports to it through comms, slots don't run here) prevents the
  firing. One line, `[child NAME not started: REASON]`, goes into the prompt's context
  the first time and again when the reason changes.
- the `prompt` row also adds, to each of the person's own prompts (turns' `own`), the
  `parent_reminder` text of each child on for the launch that sets one, in the order the
  launch lists them, whatever the child's trigger and whether or not it fires.
- `remind_after_tool`, in a parent: on the main loop, the `parent_reminder` text of each
  child whose `parent_reminder_calls` N is above 0, once every N tool calls of a turn,
  any turn; a subagent's calls are neither counted nor reminded. The count is the
  session's, kept under a lock since after-tool rows run on parallel lanes, and starts
  again when a turn starts: at the `turn` row of the turn before, and at the `prompt` row
  for a prompt that opens a turn (turns' `opens`); a prompt that joins an open turn
  leaves it. Its floor (`remind_floor`) is 0 for a launch with such a child and
  `listen_status.NEVER` otherwise, so turns asks it on the main loop only where it can
  answer.
- `wait_ms`, the `prompt` row's own bound, read once at the session's start: the longest
  hold among its children that fire at prompts, in milliseconds (a `timed` child's
  `hold_s`; an `until-report` child's `hold_cap_s` plus turns' flight bound).
- `turn`, in a child with `lifetime = "until-report"`, a parent's or a caller's with no
  parent: its turn ended, so the child ends (`firing.start_end`). When a child that
  reports to its parent has its report still on its way by turns' event (`report_held`:
  a candidate held, or accepted and still posting), the detached end first waits, asking
  the parent's endpoint for the child's invocation every half second, until it reads
  ended or unknown, or the child's `report_grace_s` has passed since the turn's end; with
  `report_held` false or absent it ends at once. A caller's child never waits: no
  parent's endpoint holds its invocation, so it ends at once, and a report it still
  holds is kept by its own endpoint as `unchecked`, or `passed` if its check passed
  first. In every session it starts the reminder count again.
- `invocation`, in a parent: an invocation ended; under `until-report` its child ends.
- `gone`, in a parent: each of its children still running ends.

Each child ends by `firing.end_child`, in a detached process, so the row answers at
once; ending a child already ended does nothing.

A child whose own preset turns children on (`[child.A.child.B]`) records them on its own
launch row, so in its endpoint every row above reads it as a parent to them: its `start`
line names each it may fire, its granted senders are theirs, and its `gone` ends them.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections.abc import Mapping
from typing import Any

from moxi import modules

from . import children, listeners

log = logging.getLogger("moxi.launcher.listen_children")

#: The child's trigger that fires it at a prompt.
PROMPT_SUBMIT = "prompt-submit"
#: The child's trigger that fires it only when asked.
NO_TRIGGER = "none"
#: The lifetime that ends a child with its first turn or its invocation.
UNTIL_REPORT = "until-report"

#: The reason last told for each (launch, child) whose firing failed at the trigger.
_told: dict[tuple[str, str], str] = {}
_told_lock = threading.Lock()
#: Visible reply text already fed in the current own turn, by launch and child.
_replied: dict[tuple[str, str], str] = {}
_replied_lock = threading.Lock()
#: Main-loop tool calls counted in each session's current turn, by session id, for the
#: reminder row.
_calls: dict[str, int] = {}
_calls_lock = threading.Lock()


def _children(row) -> list[dict]:
    try:
        return children_on(row.values)
    except (ValueError, AttributeError):
        return []


def children_on(values: Mapping[str, Any]) -> list[dict]:
    """The children on for a launch of `values` (its `children` row), each a dict."""
    found = values.get("children") or []
    return [c for c in found if isinstance(c, dict)]


def _name(child: Mapping[str, Any]) -> str:
    return str(child.get("name") or child.get("preset"))


def _fires(child: Mapping[str, Any]) -> bool:
    return child.get("trigger") == PROMPT_SUBMIT


def _wait_s(child: Mapping[str, Any], flight_s: float) -> float:
    """The most a child's hold keeps the prompt, in seconds: 0 when it holds nothing."""
    hold = child.get("hold")
    if hold == "timed":
        return float(child.get("hold_s") or 0)
    if hold == UNTIL_REPORT:
        return float(child.get("hold_cap_s") or 0) + flight_s
    return 0.0


def _flight_s(env: Mapping[str, str] | None) -> float:
    try:
        found = modules.load("turns")
        return float(found.api.report_flight_s(env))
    except Exception:  # noqa: BLE001 -- turns' own default stands in
        return 10.0


def wait_ms(env: Mapping[str, str]) -> int | None:
    """The `prompt` row's bound for a session: the longest hold among the children its
    launch fires at prompts, in milliseconds; None when none holds or the session is no
    launch's."""
    from . import store

    request_id = (env or {}).get(listeners.REQUEST_ENV)
    if not request_id:
        return None
    conn = listeners.open_store()
    if conn is None:
        return None
    try:
        row = store.get(conn, request_id)
    finally:
        conn.close()
    fired = [c for c in _children(row) if _fires(c)] if row is not None else []
    if not fired:
        return None
    flight_s = _flight_s(env)
    longest = max(_wait_s(c, flight_s) for c in fired)
    return int(longest * 1000) if longest > 0 else None


def recent_turns_wanted(env: Mapping[str, str]) -> int | None:
    """How many recent turns this session's prompt rows want: the most `context_turns`
    among its children on with `context = "recent-turns"`, or None when none asks."""
    from . import store

    request_id = (env or {}).get(listeners.REQUEST_ENV)
    if not request_id:
        return None
    conn = listeners.open_store()
    if conn is None:
        return None
    try:
        row = store.get(conn, request_id)
    finally:
        conn.close()
    if row is None:
        return None
    asked = [int(c.get("context_turns") or 3) for c in _children(row)
             if c.get("context") == "recent-turns"]
    return max(asked) if asked else None


def granted_names(row, names) -> frozenset[str]:
    """The granted senders' names of a launch's children (comms forms them from the
    parent's comms name and the child's word: `builder@acme` and `subconscious` make
    `builder-subconscious@acme`); empty when the launch has no comms name."""
    identity = getattr(row, "identity", None)
    if not identity:
        return frozenset()
    local, at, domain = str(identity).partition("@")
    return frozenset(f"{local}-{name}{at}{domain}" for name in names)


def admits(child: Mapping[str, Any], event, own_children: frozenset[str]) -> bool:
    """Whether the child's `trigger_prompts` admits the prompt `event`."""
    if getattr(event, "own", None):
        return True
    if child.get("trigger_prompts") != "own-and-deliveries":
        return False
    if getattr(event, "delivery_by", None) is None:
        return False
    senders = tuple(getattr(event, "delivery_senders", None) or ())
    return not (senders and all(s in own_children for s in senders))


def trigger_problem(child: Mapping[str, Any], row) -> str | None:
    """What the running session can tell keeps the child from starting now, or None."""
    report = child.get("report") or {}
    if report.get("to") == "parent" and child.get("route") == "session" \
            and not getattr(row, "identity", None):
        return "the session has no comms name for its report to reach"
    if child.get("route") == "subagent" or not child.get("target"):
        return None
    from . import catalog, firing, slots

    if firing.place(child, row.harness) is None:
        why = (catalog.CONDITIONS["slots-here"](row.harness) if slots.links("slots")
               else "slots isn't installed")
        return f"no slot can be made here: {why or 'its target names no place that runs here'}"
    return None


def _launch_s(child: Mapping[str, Any], flight_s: float) -> float:
    """The most the firing may take to give word of its launch: the brief builder's bound,
    the launcher's wait for a started session, and for an earlier child it ends first, the
    flight bound for its report and the grace it gets to end (`firing.end_grace_s`)."""
    from . import children, firing, settings

    try:
        ready_s = float(settings.current()["ready.wait_s"])
    except Exception:  # noqa: BLE001 -- the shipped default stands in
        ready_s = 60.0
    return children.brief_bound_s(child) + ready_s + flight_s + firing.end_grace_s()


def reminders(on: list[dict]) -> list[str]:
    """The `parent_reminder` texts of the children `on` that set one, in their order."""
    return [str(c["parent_reminder"]) for c in on if c.get("parent_reminder")]


def _restart_count(session_id: str | None) -> None:
    if session_id:
        with _calls_lock:
            _calls.pop(session_id, None)


def prompt(event):
    """The `prompt` row: fire the launch's children this prompt admits, and on the
    person's own prompt add each child's reminder. Answers a list of `Fired` and lines,
    or None when nothing fired and nothing is added."""
    from . import firing, listen_status

    conn = listeners.open_store()
    if conn is None:
        return None
    try:
        row = listeners.claim(event, conn)
        on = [] if row is None else _children(row)
        fired = [c for c in on if _fires(c)]
        noted = {_name(c) for c in fired if listen_status.noted(row, conn, c)}
    finally:
        conn.close()
    if row is None or not event.session_id:
        return None
    if getattr(event, "opens", None) is True:
        _restart_count(event.session_id)
    added = reminders(on) if getattr(event, "own", None) is True else []
    if not fired:
        return added or None
    fired_type = modules.load("turns").api.Fired
    own_children = granted_names(row, [_name(c) for c in _children(row)])
    flight_s = _flight_s(listeners.event_env(event))
    out: list = []
    for child in fired:
        if not admits(child, event, own_children):
            continue
        name = _name(child)
        problem = trigger_problem(child, row)
        key = (row.request_id, name)
        with _told_lock:
            if problem is None:
                _told.pop(key, None)
            elif _told.get(key) != problem:
                _told[key] = problem
                out.append(f"[child {name} not started: {problem}]")
        if problem is not None:
            continue
        invocation = uuid.uuid4().hex
        launch_s = _launch_s(child, flight_s)
        job = firing.Job(invocation=invocation, parent=event.session_id,
                         parent_request=row.request_id, harness=row.harness,
                         cwd=str(event.cwd or row.cwd), prompt=str(event.text or ""),
                         child=child, launch_s=launch_s, flight_s=flight_s,
                         api=getattr(event, "api", None),
                         failed=problem,
                         recent_turns=tuple(getattr(event, "recent_turns", None) or ()),
                         source="prompt", note_prompted=name in noted)
        queued = False
        if child.get("lifetime") == UNTIL_REPORT:
            from . import feed

            if child.get("refire") == "feed":
                queued = not feed.submit(job, feed.PROMPT,
                                         own=getattr(event, "own", None) is True,
                                         env=listeners.event_env(event))
            else:
                _claim_feed(job, event)
        if queued:
            log.info("child.queued session=%s child=%s kind=prompt", event.session_id,
                     name)
            continue
        try:
            firing.start(job, env=listeners.event_env(event))
        except OSError as exc:
            if child.get("lifetime") == UNTIL_REPORT and child.get("refire") == "feed":
                from . import feed

                feed.reset_current(job.parent, job.name, invocation,
                                   env=listeners.event_env(event))
            elif child.get("lifetime") == UNTIL_REPORT:
                _reset_feed(job, event)
            log.warning("child.not-fired session=%s child=%s: %s", event.session_id, name,
                        exc)
            continue
        if name in noted:
            firing.note_fired(row.request_id, invocation, name, prompted=True)
        log.info("child.fired session=%s child=%s invocation=%s problem=%s",
                 event.session_id, name, invocation, problem)
        hold = str(child.get("hold") or "none")
        wait_s = (float(child.get("hold_cap_s") or 0) if hold == UNTIL_REPORT
                  else float(child.get("hold_s") or 0) if hold == "timed" else 0.0)
        lost_notice = str(child.get("lost_notice") or "")
        if lost_notice and not firing.takes_keyword(fired_type, "lost_notice"):
            log.info("child.lost-notice-unknown session=%s child=%s", event.session_id,
                     name)
            lost_notice = ""
        lost = {"lost_notice": lost_notice} if lost_notice else {}
        out.append(fired_type(invocation, name, hold=hold, wait_s=wait_s, launch_s=launch_s,
                              lifetime=str(child.get("lifetime") or UNTIL_REPORT),
                              delivery=str(child.get("delivery") or "while-running"),
                              late_report=str(child.get("late_report") or "at-once"),
                              life_s=children.report_life_s(child, row.values), **lost))
    out.extend(added)
    return out or None


def start_line(child: Mapping[str, Any]) -> str:
    """The line that tells the agent it may start a child that starts only when asked."""
    name = _name(child)
    reports = (child.get("report") or {}).get("to") == "parent"
    return (f"child {name}: `moxi launcher child {name} \"<text>\"` starts it, the text "
            "as its prompt" + (", and it sends you its report" if reports else "")
            + ". It starts only when asked; each start spends tokens.")


def start(event) -> str | list | None:
    """The `start` row: the `parent_instructions` of the children on for the launch, as
    one kept text (`KeptText`) turns never cuts to share the start, then, as plain text,
    a line for each child that starts only when asked (`trigger = "none"`). None when
    there is neither. With a turns too old to keep text whole, it is all one plain text,
    the instructions first."""
    if event.event != "start":
        return None
    conn = listeners.open_store()
    if conn is None:
        return None
    try:
        row = listeners.claim(event, conn)
    finally:
        conn.close()
    if row is None:
        return None
    instructions, lines = start_texts(_children(row))
    api = children.kept_api() if instructions else None
    if api is None:
        return "\n".join(t for t in (instructions, lines) if t) or None
    kept = api.KeptText(instructions)
    return [kept] if lines is None else [kept, lines]


def start_texts(kids: list[dict]) -> tuple[str, str | None]:
    """The `start` row's two texts for a launch whose children on are `kids`: their
    `parent_instructions` (`children.parent_instructions`, empty when none sets any), and
    a line for each that starts only when asked (`start_line`), or None for none."""
    instructions = children.parent_instructions(kids)
    lines = "\n".join(start_line(c) for c in kids if c.get("trigger") == NO_TRIGGER) or None
    return instructions, lines


def _claim_feed(job, event) -> None:
    """Make a prompt's firing under `refire = "replace"` its feed's current firing
    (`feed.claim`). A feed whose state can't be written is logged; the prompt fires."""
    from . import feed

    try:
        feed.claim(job, env=listeners.event_env(event))
    except Exception as exc:  # noqa: BLE001 -- the prompt's firing never waits on the feed
        log.warning("child.feed-unwritten session=%s child=%s: %s", event.session_id,
                    job.name, exc)


def _reset_feed(job, event) -> None:
    """Clear a replace prompt's claim after its firing failed to start
    (`feed.reset_current`). A feed whose state can't be written is logged."""
    from . import feed

    try:
        feed.reset_current(job.parent, job.name, job.invocation,
                           env=listeners.event_env(event))
    except Exception as exc:  # noqa: BLE001 -- the prompt's firing never waits on the feed
        log.warning("child.feed-unwritten session=%s child=%s: %s", event.session_id,
                    job.name, exc)


def reply_text_wanted(env: Mapping[str, str]) -> bool:
    """Whether this launch has a child whose reply feed asks turns for visible text."""
    from . import store

    request_id = (env or {}).get(listeners.REQUEST_ENV)
    if not request_id:
        return False
    conn = listeners.open_store()
    if conn is None:
        return False
    try:
        row = store.get(conn, request_id)
    finally:
        conn.close()
    return bool(row is not None and any(c.get("parent_replies") != "none"
                                        for c in _children(row)))


def _reply(event, *, ending: bool) -> None:
    """Feed the unfed suffix of an own turn's visible text to each child that asks and
    takes a feed (`refire = "feed"`)."""
    if getattr(event, "own", None) is not True:
        return
    text = getattr(event, "reply_text", None)
    conn = listeners.open_store()
    if conn is None:
        return
    try:
        row = listeners.claim(event, conn)
    finally:
        conn.close()
    if row is None or not event.session_id:
        return
    from . import feed

    for child in _children(row):
        if child.get("parent_replies") == "none" or child.get("refire") != "feed":
            continue
        name = _name(child)
        key = (row.request_id, name)
        with _replied_lock:
            before = _replied.get(key, "")
            suffix = (text[len(before):] if isinstance(text, str) and text.startswith(before)
                      else text if isinstance(text, str) else "")
        if suffix and feed.append_reply(event.session_id, row.request_id, name, suffix,
                                        env=listeners.event_env(event)):
            with _replied_lock:
                _replied[key] = text
        if ending:
            with _replied_lock:
                _replied.pop(key, None)


def after_tool(event) -> None:
    """The `after-tool` row: feed newly visible own-turn reply text."""
    _reply(event, ending=False)
    return None


def _reminds_on_calls(row) -> list[dict]:
    """The children of the launch `row` that add their reminder on tool calls."""
    if row is None:
        return []
    return [c for c in _children(row) if children.reminder_calls(c) > 0]


def remind_floor(event) -> int:
    """turns' floor for the reminder row: `listen_status.NEVER` for a session with no
    launcher stamp, an unknown launch, or a launch none of whose children adds its
    reminder on tool calls; else 0, "always call". It reads the launch row and writes
    nothing. Never raises: a fault reads 0."""
    from . import listen_status, store

    try:
        request_id = listeners.event_env(event).get(listeners.REQUEST_ENV)
        if not request_id:
            return listen_status.NEVER
        conn = listeners.open_store()
        if conn is None:
            return listen_status.NEVER
        try:
            row = store.get(conn, request_id)
        finally:
            conn.close()
        return 0 if _reminds_on_calls(row) else listen_status.NEVER
    except Exception as exc:  # noqa: BLE001 -- a floor's fault is "always call"
        log.warning("reminder.floor-unread: %s", exc)
        return 0


def remind_after_tool(event) -> str | None:
    """The reminder row (`after-tool`): count a main-loop tool call of the session's turn
    and answer the reminder of each child it is due for, or None. A launch with no such
    child is left unclaimed."""
    from . import store

    if getattr(event, "agent_id", None) is not None or not event.session_id:
        return None
    request_id = listeners.event_env(event).get(listeners.REQUEST_ENV)
    if not request_id:
        return None
    conn = listeners.open_store()
    if conn is None:
        return None
    try:
        if not _reminds_on_calls(store.get(conn, request_id)):
            return None
        row = listeners.claim(event, conn)
    finally:
        conn.close()
    due = _reminds_on_calls(row)
    if not due:
        return None
    with _calls_lock:
        count = _calls.get(event.session_id, 0) + 1
        _calls[event.session_id] = count
    texts = [str(c["parent_reminder"]) for c in due
             if count % children.reminder_calls(c) == 0]
    return "\n".join(texts) or None


def _end(row, event, *, report_deadline: float | None = None) -> None:
    from . import firing

    try:
        firing.start_end(row, env=listeners.event_env(event),
                         report_deadline=report_deadline)
    except OSError as exc:
        log.warning("child.not-ended launch=%s: %s", row.request_id, exc)
        return
    log.info("child.ending launch=%s child=%s on=%s", row.request_id, row.child,
             event.event)


def _report_grace_s(row, conn) -> float:
    """The child launch `row`'s `report_grace_s`, as its parent's launch lists the child;
    the key's default when the parent lists no such child or the read fails, so the
    child's end always starts."""
    from . import store

    default = float(children.KEYS["report_grace_s"].default)
    try:
        parent = store.resolve(conn, row.child_of) if row.child_of else None
        for child in _children(parent) if parent is not None else []:
            if _name(child) == row.child and child.get("report_grace_s") is not None:
                return float(child["report_grace_s"])
    except Exception as exc:  # noqa: BLE001 -- the key's default stands in
        log.warning("child.grace-unread launch=%s: %s; %ss stands", row.request_id, exc,
                    default)
    return default


def turn(event) -> None:
    """The `turn` row: a child that lives until its report ends with its turn, a caller's
    child with no parent among them. When turns says the report of a child that reports
    to its parent is still on its way (`report_held`), its end first waits for the
    parent's invocation to end, at most the child's `report_grace_s` from now
    (`firing.wait_for_report`). A caller's child never waits: no parent's endpoint holds
    its invocation, so it ends at once, and a report it still holds is kept by its own
    endpoint as `unchecked`, or `passed` if its check passed first. Every session's
    reminder count starts again."""
    _restart_count(getattr(event, "session_id", None))
    _reply(event, ending=True)
    conn = listeners.open_store()
    if conn is None:
        return None
    deadline = None
    try:
        row = listeners.claim(event, conn)
        ends = row is not None and bool(row.child_of or row.child) \
            and row.lifetime == UNTIL_REPORT
        if ends and getattr(event, "report_held", None):
            deadline = time.time() + _report_grace_s(row, conn)
    finally:
        conn.close()
    if ends:
        _end(row, event, report_deadline=deadline)
    return None


def _children_of(row, conn, child: str | None = None) -> list:
    from . import live, store

    ids = [sid for sid, _ in store.session_ids(conn, row.request_id)]
    rows = store.children_of(conn, [row.session_id or "", *ids], child=child)
    return [r for r in rows if live.alive(r)]


def invocation(event) -> None:
    """The `invocation` row: an until-report child ends with its invocation."""
    from . import firing

    from . import feed

    if event.session_id and getattr(event, "child", None) \
            and getattr(event, "invocation", None):
        feed.ended(event.session_id, str(event.child), str(event.invocation),
                   env=listeners.event_env(event))
    conn = listeners.open_store()
    if conn is None:
        return None
    try:
        row = listeners.claim(event, conn)
        found = [] if row is None else _children_of(row, conn, getattr(event, "child", None))
    finally:
        conn.close()
    for child_row in found:
        if child_row.lifetime == UNTIL_REPORT \
                and firing.duty_of(child_row).get("invocation") == event.invocation:
            _end(child_row, event)
    return None


def gone(event) -> None:
    """The `gone` row: a parent's end ends each of its children still running."""
    conn = listeners.open_store()
    if conn is None:
        return None
    try:
        row = listeners.claim(event, conn)
        found = [] if row is None else _children_of(row, conn)
    finally:
        conn.close()
    for child_row in found:
        _end(child_row, event)
    return None


__all__ = ["NO_TRIGGER", "PROMPT_SUBMIT", "UNTIL_REPORT", "admits", "after_tool",
           "children_on", "gone", "granted_names", "invocation", "prompt",
           "recent_turns_wanted",
           "remind_after_tool", "remind_floor", "reminders", "reply_text_wanted", "start",
           "start_line", "start_texts", "trigger_problem", "turn", "wait_ms"]
