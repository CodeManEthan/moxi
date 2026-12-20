"""A child launched by a caller, and its report read back (interface 5).

    launch_child(name, *, parent=None, text=None) -> LaunchResult
    wait_report(request_id, *, timeout_s) -> Report

**A caller's child.** A caller with no session of its own (memory's recall tool answering
a chat) launches a child preset by name with `launch_child`, giving the context `text`
itself. The child is the saved preset `name` (its `from` taken in) under
`[defaults.child.NAME]`, checked as a launch checks a child, with a caller: a child that
reports to its caller passes the check only here (`child-no-caller` everywhere else). For
such a child `[defaults.child.NAME]` is this layer alone: it turns the child on for no
launch, so a user changes a shipped caller's child there without restating it.
With no `parent`, a fork, a child that lives with its parent and a child that reports
to a parent are refused (`child-no-parent`); a child that reports to a parent is refused with a parent too
(`child-key`), since its report goes to the caller that launched it or nowhere. A
subagent route is refused (`child-key`): it runs inside a parent's own process.

It runs on the harness its preset names; else, for a fresh child, on the one the launch's
rows resolve to (`[defaults]`, then the catalog's default), and a fork on its parent's. It
goes to the first place of its `target` list that runs here (`firing.place`). Its brief is
built as a firing's is, with `text` as the prompt and the caller's text; a fresh child
whose `context` is `prompt` gets `text` ahead of its brief. `launch_child` mints the
child's invocation and stamps turns' report duty (`MOXI_TURNS_REPORT`, target `caller`,
naming the parent when there is one), so the child's own endpoint keeps the end of its
report for the caller. A headless child is bounded by its `hold_cap_s`, the most a
report is waited for: its waiter ends its process tree past it.

The result is the launch's `LaunchResult` with `invocation` set. A decline of its brief
builder, a builder that failed, a launch refused after the child's check and a launch
that failed are each a result at once, with `end` `declined` or `launch-failed` and the
reason; a refusal of the child itself (an unknown name, a key, an unmet need, no parent)
raises it, with nothing launched.

**Its report** is read with `wait_report`, through turns' kept end of the invocation
(`turns.kept_report`), until `timeout_s`: `passed` with the report's text,
`unchecked` with the report's text headed by turns' line saying its check was not settled
(the child's session or turn ended first, or its check refused it or had not finished),
`nothing-found`, `failed`, `child-gone` (the launch ended with no kept end), or `pending`
when the child still runs at the timeout. A kept end read is acked, so it is read once:
a later `wait_report` of the same launch answers `child-gone`. A launch that is no
caller's child is refused (`not-a-caller-child`).
"""

from __future__ import annotations

import dataclasses
import logging
import os
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from . import catalog, children, firing, store

log = logging.getLogger("moxi.launcher.caller")

#: The report target `launch_child` stamps.
CALLER = "caller"
#: How often `wait_report` reads for a kept end, in seconds.
POLL_S = 0.2
#: The outcomes `wait_report` answers.
PASSED, NOTHING_FOUND, FAILED, CHILD_GONE, PENDING, UNCHECKED = (
    "passed", "nothing-found", "failed", "child-gone", "pending", "unchecked")
OUTCOMES = (PASSED, NOTHING_FOUND, FAILED, CHILD_GONE, PENDING, UNCHECKED)
#: The ends `launch_child` answers at once.
DECLINED, LAUNCH_FAILED = firing.DECLINED, firing.LAUNCH_FAILED


class NotACallerChild(catalog.Refused):
    """`wait_report` of a launch no caller's `launch_child` made."""

    code = "not-a-caller-child"


@dataclass(frozen=True)
class Report:
    """What `wait_report` read for a caller's child: `outcome` (one of `OUTCOMES`), the
    report's `text` when it passed or came `unchecked` (headed by turns' unchecked line),
    the `reason` turns kept or the wait's, and the launch's `invocation` and
    `request_id`."""

    outcome: str
    text: str | None = None
    reason: str | None = None
    invocation: str | None = None
    request_id: str = ""


def _refuse(code: str, name: str, problem: str, hint: str) -> children.ChildRefused:
    return children.ChildRefused(code, name, problem, hint)


def _parent_row(parent: str, env: Mapping[str, str] | None) -> store.LaunchRow:
    from . import target

    with store.reading(env=env) as conn:
        row = store.resolve(conn, parent) if conn is not None else None
    if row is None:
        raise target.NotLaunched()
    return row


def resolve(name: str, *, parent_row: store.LaunchRow | None,
            env: Mapping[str, str] | None = None,
            available: Callable[[str], bool] | None = None) -> tuple[children.Child, str]:
    """The child preset `name` resolved and checked for a caller's launch, and the
    harness it runs on. Raises `ChildRefused`."""
    from . import presets, slots

    found = presets.read(env=env)
    cat = children.Catalogue.of(found.children)
    saved = cat.resolved(name)
    values = children.merge(saved.values, dict(found.default_children).get(name, {}))
    start_kind = str(values.get("start") or children.KEYS["start"].default)
    own = values.get("harness")
    if isinstance(own, str) and own:
        harness = own
    elif parent_row is not None and start_kind == "fork":
        harness = parent_row.harness
    else:
        harness = str(found.defaults.get("harness")
                      or catalog.launcher()["harness"].default)
    child = children.check_child(
        name, values, harness, available=available or slots.links,
        conditions=lambda condition: catalog.CONDITIONS[condition](harness) is None,
        parent=parent_row is not None, caller=True,
        has_parent_name=bool(parent_row.identity) if parent_row is not None else None,
        origin=saved.origin)
    settings = child.settings
    if settings["report"]["to"] == "parent":
        raise _refuse("child-key", name, f"child.{name} reports to its parent, and a "
                      "child a caller launches reports to its caller or nowhere",
                      "set report.to to caller or none")
    if settings["route"] == "subagent":
        raise _refuse("child-key", name, f"child.{name} runs as a subagent, which runs "
                      "inside a parent's own process, not as a caller's launch",
                      "set route = \"session\"")
    if start_kind == "fork" and parent_row is None:
        raise _refuse("child-no-parent", name, f"child.{name} forks its parent, and "
                      "this launch has no parent session",
                      "launch it with a parent, or set start = \"fresh\"")
    if settings["lifetime"] == firing.WITH_PARENT and parent_row is None:
        raise _refuse("child-no-parent", name, f"child.{name} lives with its parent, "
                      "and this launch has no parent session",
                      "launch it with a parent, or set lifetime = \"until-report\"")
    return child, harness


def _duty(turns: Any, child: children.Child, invocation: str,
          parent: str | None) -> dict[str, str]:
    """turns' report duty for a child that reports to its caller, else no stamp."""
    report = child.settings.get("report") or {}
    if report.get("to") != CALLER:
        return {}
    if turns is None:
        raise firing.LaunchFailed("turns can't be loaded, so no report can be kept "
                                  "for the caller")
    duty = turns.Duty(child=child.name, parent=parent, invocation=invocation,
                      target=CALLER, grant=None,
                      fields=tuple(str(f) for f in report.get("fields") or ()),
                      references=tuple(str(r) for r in report.get("references") or ()),
                      checklist=tuple(str(item) for item in report.get("checklist") or ()),
                      tries=int(report.get("tries") or 1),
                      nothing_found=str(report.get("nothing_found") or ""),
                      deliver_nothing_found=bool(report.get("deliver_nothing_found")),
                      stream_findings=bool(report.get("stream_findings")),
                      group_by_topic=bool(report.get("group_by_topic")),
                      at_limit=str(report.get("at_limit") or "checked"))
    return {str(turns.REPORT_ENV): duty.stamp()}


def _ended_at_once(request_id: str, harness: str, target: str, invocation: str,
                   end: str, reason: str | None) -> Any:
    from . import api

    return api.LaunchResult(request_id=request_id, harness=harness, target=target,
                            state=end, exit_code=1 if end == LAUNCH_FAILED else 0,
                            reason=reason, line=f"child {end}: {reason}" if reason
                            else f"child {end}", invocation=invocation, end=end)


def launch_child(name: str, *, parent: str | None = None, text: str | None = None,
                 cwd: str | None = None, env: Mapping[str, str] | None = None,
                 turns: Any = None, launch: Callable[..., Any] | None = None,
                 start: Callable[..., Any] | None = None,
                 available: Callable[[str], bool] | None = None,
                 slots_api: Any = None) -> Any:
    """Launch the child preset `name` for a caller (see the module's text), with
    `parent` the session it is a child of, if any, and `text` its context. Runs in `cwd`,
    else its parent's folder, else this process's. A `slot` list takes its first free
    slot, and is dropped headless (`firing.with_free_slot`); with none free the launch
    ends `launch-failed` naming them. Returns its `api.LaunchResult` with
    `invocation` set, `end` set when it ended at once. Raises `ChildRefused`, or
    `target.NotLaunched` for a parent no launch holds. `launch` stands in for
    `api.launch`, `start` for `fork.start`, `slots_api` for slots' API."""
    from . import api, fork

    parent_row = _parent_row(parent, env) if parent else None
    child, harness = resolve(name, parent_row=parent_row, env=env, available=available)
    settings = child.settings
    place = firing.place(settings, harness) or "headless"
    work_dir = cwd or (str(parent_row.cwd) if parent_row is not None else os.getcwd())
    invocation = uuid.uuid4().hex
    request_id = str(uuid.uuid4())
    parent_sid = (parent_row.newest_session_id or parent_row.session_id
                  if parent_row is not None else None)
    job = firing.Job(invocation=invocation, parent=parent_sid or "",
                     parent_request=parent_row.request_id if parent_row else "",
                     harness=harness, cwd=work_dir, prompt=text or "",
                     child=child.as_json(), launch_s=0.0, flight_s=0.0)
    facts = children.BriefFacts(prompt=text or "", session=parent_sid, harness=harness,
                                cwd=work_dir, child=child.name, caller_text=text)
    brief = children.build_brief(child, facts)
    if brief.outcome == children.DECLINED:
        return _ended_at_once(request_id, harness, place, invocation, DECLINED, None)
    if brief.outcome != children.BUILT:
        return _ended_at_once(request_id, harness, place, invocation, LAUNCH_FAILED,
                              brief.reason)
    turns = firing._turns(turns)
    bound_s = int(settings.get("hold_cap_s") or 0) if place == "headless" else None
    try:
        rows = firing.with_free_slot(dict(settings.get("rows") or {}), place,
                                     slots_api=slots_api)
        stamps = _duty(turns, child, invocation, parent_sid)
        rows = {**rows,
                **children.tool_rows(settings, parent_row.values if parent_row else None)}
        parent_name = str(parent_row.values.get("name") or "") if parent_row else ""
        mark = api.ChildMark(
            of=parent_sid or "", name=child.name,
            lifetime=str(settings.get("lifetime") or ""),
            session_name=children.session_name(child.name, parent_name),
            rows=rows, stamps=stamps)
        if str(settings.get("start")) == "fresh":
            typed = {**rows, "target": place, "cwd": work_dir, "name": mark.session_name,
                     "brief": firing.first_turn(job, brief.text or "")}
            if parent_row is not None and not rows.get("harness"):
                typed["harness"] = harness
            request = api.LaunchRequest(typed=typed, cwd=work_dir, request_id=request_id,
                                        child=mark, wall_clock_s=bound_s or None)
            result = (launch or api.launch)(request, env=env)
        else:
            result, _ = (start or fork.start)(str(parent), target=place,
                                              request_id=request_id, child=mark,
                                              brief=brief.text or "",
                                              wall_clock_s=bound_s or None)
    except catalog.Refused as exc:
        log.info("caller.launch-refused child=%s invocation=%s: %s", child.name,
                 invocation, exc)
        return _ended_at_once(request_id, harness, place, invocation, LAUNCH_FAILED,
                              str(exc) or type(exc).__name__)
    except Exception as exc:  # noqa: BLE001 -- every failure is the launch's end
        log.warning("caller.launch-failed child=%s invocation=%s: %s", child.name,
                    invocation, exc)
        return _ended_at_once(request_id, harness, place, invocation, LAUNCH_FAILED,
                              str(exc) or type(exc).__name__)
    if getattr(result, "exit_code", 1) != 0:
        firing._end_failed_launch(result, None, turns, None)
        return dataclasses.replace(result, invocation=invocation, end=LAUNCH_FAILED)
    log.info("caller.launched child=%s invocation=%s launch=%s target=%s", child.name,
             invocation, result.request_id, place)
    return dataclasses.replace(result, invocation=invocation)


def _kept(turns: Any, invocation: str, sids: list[str]) -> tuple[str, dict] | None:
    for sid in sids:
        try:
            found = turns.kept_report(invocation, session_id=sid)
        except Exception as exc:  # noqa: BLE001 -- read again at the next poll
            log.warning("caller.kept-unreadable invocation=%s session=%s: %s",
                        invocation, sid, exc)
            continue
        if found:
            return sid, found
    return None


def wait_report(request_id: str, *, timeout_s: float, env: Mapping[str, str] | None = None,
                turns: Any = None, clock: Callable[[], float] = time.monotonic,
                sleep: Callable[[float], None] = time.sleep) -> Report:
    """The report of the caller's child `request_id`, waited for up to `timeout_s` (see
    the module's text). Raises `NotACallerChild`."""
    from . import live

    turns = firing._turns(turns)

    def read() -> tuple[store.LaunchRow | None, list[str]]:
        with store.reading(env=env) as conn:
            if conn is None:
                return None, []
            row = store.get(conn, request_id)
            ids = [sid for sid, _ in store.session_ids(conn, request_id)] if row else []
        if row is None:
            return None, []
        return row, list(dict.fromkeys([s for s in (row.session_id, *ids) if s]))

    row, sids = read()
    duty = firing.duty_of(row, turns) if row is not None and turns is not None else {}
    if row is None or not row.child or duty.get("target") != CALLER \
            or not duty.get("invocation"):
        raise NotACallerChild("request", f"launch {request_id} is no child a caller "
                              "launched with launch_child",
                              "wait for a request id launch_child returned")
    invocation = str(duty["invocation"])
    deadline = clock() + max(float(timeout_s), 0.0)
    while True:
        found = _kept(turns, invocation, sids)
        if found is not None:
            sid, kept = found
            try:
                turns.ack(invocation, session_id=sid)
            except Exception as exc:  # noqa: BLE001 -- turns' sweep removes it
                log.warning("caller.ack-failed invocation=%s: %s", invocation, exc)
            end = str(kept.get("end") or FAILED)
            return Report(end if end in OUTCOMES else FAILED,
                          text=kept.get("text") if end in (PASSED, UNCHECKED) else None,
                          reason=kept.get("reason"), invocation=invocation,
                          request_id=request_id)
        if row.state == "failed" or (row.pid and not live.alive(row)):
            # The child keeps its end before its stop passes, so before its process
            # ends: one more read settles a race with that write.
            found = _kept(turns, invocation, sids)
            if found is None:
                return Report(CHILD_GONE, reason="the child ended with no kept end",
                              invocation=invocation, request_id=request_id)
            continue
        if clock() >= deadline:
            return Report(PENDING, invocation=invocation, request_id=request_id)
        sleep(POLL_S)
        row, sids = read()
        if row is None:
            return Report(CHILD_GONE, reason="the launch is no longer recorded",
                          invocation=invocation, request_id=request_id)


__all__ = ["CALLER", "CHILD_GONE", "DECLINED", "FAILED", "LAUNCH_FAILED", "NOTHING_FOUND",
           "NotACallerChild", "OUTCOMES", "PASSED", "PENDING", "POLL_S", "Report",
           "UNCHECKED", "launch_child", "resolve", "wait_report"]
