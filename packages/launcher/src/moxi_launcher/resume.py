"""`moxi launcher sessions` and `moxi launcher resume`: past sessions, and one launched
again where it left off.

    sessions()                     # sessions: one entry per launch, newest first
    resume(session_id)             # resume SESSION_ID [--slot N] [--brief TEXT | --brief-file
                                   #   FILE | --plain]: launch it again, resumed

**The list** is the launch log's, one entry per launch, newest first, each with the id the
launch was last known by (after a clear or a compaction it is not the one it started
with), whether its session is live, and whether it can be resumed, with the reason when it
can't. Live is read from turns first (`find` by that id), then from the launch's own
process (`moxi.proc.alive` on the pid and start time the row recorded). A read that fails
marks only its own entry: its liveness is unread, and it is not offered for resume.

**A resume** launches the row again from its stored values (`api.ReplayRequest`, no
preset read), with the row's own environment rule and the posture the launch was
configured with (a relaunch's row shows its own in its `posture` column, which the resumed
launch does not take), `resume_of` naming the launch it resumes, and the harness told to resume the session: Claude's `--resume <id>`, turns'
hosts' `--resume <session id>`. It sends no first turn of the row's: the row's brief
is not sent again. A brief given to the resume (`--brief` or `--brief-file`, one of them) is
its first turn, sent as a launch sends its own (`first`). The start posture rules it as it
rules a launch's (`presets.check_resume_brief`): a resume of a `go` launch needs one, since
a resumed session does not wake itself either, and a resume under `with:<identity>` takes
none. A caller that asks for a plain resume (`plain`: the command line's `--plain`, which
takes no brief, and what Home's `Continue the last session` sends with an empty box)
resumes a `go` launch with no brief too, and with no first turn. It keeps the session id it resumes,
and that id then belongs to the new launch, so every later act on the id finds the new
launch. A Codex launch with a comms name resumes like any other: its replay runs
comms' Codex wrapper with the wrapper's own flags and then `--resume <thread id>`, and the
wrapper binds the name to that thread and continues it. Only a resume passes `--resume`: a
relaunch, a repair and a recycle start a new thread.

It is refused, with nothing written, when:

- no launch holds the id (`not-launched`);
- the launch ran headless (`headless`): there is nothing to resume it into;
- the launch has no session id (`no-session-id`): a host launch made without turns'
  host never learned its session id, so the harness resumes it outside the launcher;
- its harness is no longer one the launcher launches (`not-catalogued`);
- its harness's traits don't let the launcher resume its sessions (`catalog.traits`,
  `resume`): `plain-harness` for a plain one, whose sessions the launcher doesn't know,
  `harness-not-reached` for any other; the harness's own command resumes it. A launch
  on the `acp` target is resumed by turns' ACP host whatever the traits say, and
  refused `harness-not-reached` only when turns has no ACP profile for the harness any
  more or the profile offers neither resume nor load (`acp_resumes`);
- it is a launch with a comms name on a harness that binds its name through comms'
  wrapper (its `identity` trait), and that wrapper here can't resume a session
  (`not-yet`): an older comms' Codex wrapper starts a new thread at every launch;
  upgrading moxi-comms lets it resume. OpenCode's wrapper takes `--resume` from the
  start. Whether comms can is read once per list, not once per entry;
- its session is live now (`live`): attach to it instead; liveness is read again at the
  call, whatever the list said;
- its liveness can't be read (`liveness-unread`, exit 1);
- the brief doesn't fit: both `--brief` and `--brief-file` given, a brief file's path not
  absolute, no brief for a `go` launch (a `go` launch that relaunched itself too) unless
  the resume is `plain`, or a brief under `with:<identity>` (`posture-brief`). A brief file that can't be read is refused as a launch's is, when
  the resume composes.

The check that the session is not live is made again as the new launch's row is written,
in the same store transaction: while another launch of the session is still starting, or
its process runs, the resume is refused `live` and writes nothing. So two resumes of one
session at once launch it once.

**Where it goes is the original's target.** A launch in this terminal resumes in this
terminal (on Linux and macOS the process becomes the harness, so `resume` does not
return). A slot launch goes back to its slot when that slot is launchable, else to the
lowest launchable one, with a line saying why; a slot that went missing is made again
first (`create`), and a slot slots won't make again, or one another holder holds (a
park's reservation for another session, say), falls back to the lowest too. `slot`
names the slot to use in place of the original's: a missing one is made first, and any
other is passed as it is, so a slot that is taken is refused by the launch's own check.

A slot launch's resume runs crash discovery first (`parks.discover_before_launch`), so a
session whose slot crashed gets its park entry before the resume looks for one.

**A parked session** (one with an open park entry) is resumed as `restore` resumes it
(`restore.resume_parked`): under the park lock, into its reserved slot with the
reservation as the launch's own hold, or elsewhere with the reservation released and the
entry closed. A resume made under the park lock already (restore's own) is not sent
there again.
"""

from __future__ import annotations

import os
import sqlite3
import uuid
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from functools import cache
from typing import Any

from moxi import exit as codes
from moxi import proc
from moxi import times

from . import catalog, first, names, parks, presets, relaunch, slots, store, target

LOOK = relaunch.LOOK
Refused = relaunch.Refused
Result = relaunch.Result

#: The live session's hint: where to reach it instead of resuming it.
ATTACH_SLOT = "attach to it instead: moxi slots attach {slot}"
ATTACH_TERMINAL = "it runs in its own terminal; go there instead"


@dataclass(frozen=True)
class Past:
    """One launch in the past-sessions list.

    `session_id` is the id the launch was last known by. `live` is True or False, or None
    when it could not be read (`unread` says why). `resumable` is whether `resume` would
    take it now, `why` the reason when it would not, and `hint` what to do instead.
    `held_by` names a later launch that holds the same session id (a resume of it), which
    is the one a resume of that id acts on. `project_key` is the project the launch ran
    in, None for a launch in a folder alone, and `actor` who made it. `parked` is the
    slot an open park entry keeps for the session, None when none does. `name` is what
    the launch is called wherever it is listed (`names.shown`), and `title` the title
    the user gave its session, None when none was given. `scope` is the recorded
    scope of its Comms identity."""

    request_id: str
    created_at: str
    harness: str
    target: str
    slot: str | None
    cwd: str
    project_key: str | None
    actor: str
    identity: str | None
    state: str
    session_id: str | None
    live: bool | None
    resumable: bool
    why: str | None = None
    hint: str | None = None
    unread: str | None = None
    held_by: str | None = None
    resume_of: str | None = None
    relaunch_of: str | None = None
    parked: int | None = None
    name: str = ""
    title: str | None = None
    scope: str | None = None

    def as_json(self) -> dict[str, Any]:
        return asdict(self)


# -- the list ---------------------------------------------------------------------------


def sessions(*, limit: int | None = None, before: str | datetime | None = None,
             turns: Any = LOOK, conn: sqlite3.Connection | None = None,
             by: str | None = None, with_session: bool = False) -> Result:
    """The past-sessions list, newest first: one line per launch, and `--json`'s
    entries (`data["sessions"]`). `turns` stands in for turns' API (None: no turns).
    `by` and `with_session` keep the launches `store.log` keeps for them."""
    api = _turns(turns)
    codex_resume = cache(_codex_resume)
    acp_resume = cache(_acp_resume)
    try:
        with relaunch._store(conn) as c:
            entries = [entry(c, row, api, codex_resume=codex_resume, acp_resume=acp_resume)
                       for row in store.log(c, limit=limit, before=before, by=by,
                                                   with_session=with_session)]
    except target.NotLaunched:
        entries = []
    lines = tuple(session_line(e) for e in entries) or ("no sessions",)
    return Result(codes.OK, lines, data={"sessions": [e.as_json() for e in entries]})


def entry(conn: sqlite3.Connection, row: store.LaunchRow, turns: Any | None, *,
          codex_resume: Callable[[], bool] | None = None,
          acp_resume: Callable[[], bool] | None = None) -> Past:
    """`row`'s entry in the list, its liveness read now. `codex_resume` and `acp_resume`
    are as `static_refusal`'s."""
    known = store.session_ids(conn, row.request_id)
    newest = known[-1][0] if known else row.session_id
    holder = store.resolve(conn, newest) if newest else None
    held_by = (holder.request_id if holder is not None
               and holder.request_id != row.request_id else None)
    # A later launch's session is not this launch's to read: only its own process is.
    live, unread = liveness(row, None if held_by else newest, turns)
    refused = static_refusal(row, newest, codex_resume=codex_resume, acp_resume=acp_resume)
    if refused is None and held_by:
        refused = Refused("held-by", f"launch {held_by} resumed session {newest} since",
                          f"resume it as that launch's: moxi launcher resume {newest}")
    if refused is None:
        refused = live_refusal(row, newest, live=live, unread=unread)
    parked = store.entries_of(conn, [row.request_id],
                              [newest] if newest and not held_by else [])
    return Past(
        request_id=row.request_id, created_at=row.created_at, harness=row.harness,
        target=row.target, slot=row.slot, cwd=row.cwd, project_key=row.project_key,
        actor=row.actor, identity=row.identity, state=row.state, session_id=newest,
        live=live, resumable=refused is None,
        why=None if refused is None else refused.problem,
        hint=None if refused is None else refused.hint, unread=unread, held_by=held_by,
        resume_of=row.resume_of, relaunch_of=row.relaunch_of,
        parked=parked[0].slot if parked else None, name=names.shown(row), title=row.title,
        scope=row.scope)


def session_line(past: Past) -> str:
    """One line for a past-sessions entry."""
    where = f"slot {past.slot}" if past.target == "slot" and past.slot else past.target
    said = (f"{times.moment(past.created_at)} {past.harness} in {where}, "
            f"launch {past.request_id}, "
            f"session {past.session_id or '(none)'}")
    said += {True: ", live", False: ", ended", None: ", liveness unread"}[past.live]
    if past.parked is not None:
        said += f", parked in slot {past.parked}"
    said += ": resumable" if past.resumable else f": not resumable, {past.why}"
    return said


# -- liveness and the refusals -----------------------------------------------------------


def liveness(row: store.LaunchRow, session_id: str | None,
             turns: Any | None) -> tuple[bool | None, str | None]:
    """Whether `row`'s session is live, and, when that can't be read, why: turns' `find`
    by `session_id` first, then the row's own process. A turns read that fails falls back
    to the process; with no process recorded either, liveness is unread (None)."""
    failed = None
    if turns is not None and session_id:
        try:
            session = turns.find(session_id=session_id)
        except Exception as exc:  # noqa: BLE001  (a failed read marks only this row)
            failed = f"turns could not be asked: {exc}"
        else:
            if session is not None:
                _close(session)
                return True, None
    if row.pid:
        if row.pid_started is None:
            return proc.identity(row.pid) is not None, None
        return proc.alive(proc.ProcId(row.pid, row.pid_started)), None
    if failed is not None:
        return None, failed
    return False, None


def static_refusal(row: store.LaunchRow, session_id: str | None, *,
                   codex_resume: Callable[[], bool] | None = None,
                   acp_resume: Callable[[], bool] | None = None
                   ) -> catalog.Refused | None:
    """The refusal a resume of `row` meets whatever its session's state, or None.

    `codex_resume` answers whether comms' Codex wrapper resumes a thread, asked only for
    a launch with a comms name off the `acp` target on a harness that binds its name
    through comms' wrapper; `acp_resume` whether comms' ACP wrapper hands `--resume` on
    to turns' ACP host, asked only for a launch with a comms name on the `acp` target,
    whatever its harness. The list passes ones that read comms once for all its entries.
    None reads it now (`presets.comms_codex_resume`, `presets.comms_acp_flags`)."""
    if row.harness not in catalog.HARNESSES:
        return Refused("not-catalogued", f"the launcher no longer launches {row.harness}",
                       f"resume it with {row.harness} itself")
    if row.target == catalog.ACP_TARGET:
        if not acp_resumes(row.harness):
            return catalog.not_reached(row.harness, "resume")
    elif not catalog.traits(row.harness).resume:
        return catalog.not_reached(row.harness, "resume")
    if row.target == "headless":
        return Refused("headless", f"launch {row.request_id} ran headless, so there is "
                                   "nothing to resume it into",
                       "launch it again in a terminal or a slot")
    if not session_id:
        command = ("opencode --session <id>" if row.harness == "opencode"
                   else f"{row.harness} resume")
        return Refused("no-session-id", f"launch {row.request_id} has no session id to "
                                        "resume",
                       f"a {row.harness} launch made without turns' host never "
                       f"learned its session id: use {command}")
    if row.target == catalog.ACP_TARGET:
        if row.identity and slots.links("comms") and not (acp_resume or _acp_resume)():
            return Refused("not-yet", f"launch {row.request_id} runs {row.harness} on "
                                      f"turns' ACP host as comms name {row.identity}, and "
                                      "comms' ACP wrapper here can't resume a session",
                           "upgrade moxi-comms")
    elif (catalog.names_by(row.harness, row.target) == "wrapper" and row.identity
            and slots.links("comms")
            and not _wrapper_resumes(row.harness, codex_resume or _codex_resume)):
        label = "Codex" if row.harness == "codex" else row.harness
        return Refused("not-yet", f"launch {row.request_id} runs {label} as comms name "
                                  f"{row.identity}, and comms' {label} wrapper here can't "
                                  "resume a thread", "upgrade moxi-comms")
    return None


def acp_resumes(harness: str) -> bool:
    """Whether turns' ACP host can resume a `harness` session: its profile is there and
    offers `session/resume` or `session/load`, or leaves both to the agent's
    capabilities, which the host reads at start and refuses there when neither is
    offered."""
    profile = presets.acp_profile(harness)
    if profile is None:
        return False
    sessions = getattr(profile, "sessions", None)
    return not (sessions is not None and sessions.resume is False
                and sessions.load is False)


def _wrapper_resumes(harness: str, codex_resume: Callable[[], bool]) -> bool:
    """Whether comms' wrapper for `harness` resumes a session it is told to: Codex's
    says so in comms' API (`codex_resume`); OpenCode's takes `--resume` from the
    start, so it always does."""
    return codex_resume() if harness == "codex" else True


def live_refusal(row: store.LaunchRow, session_id: str | None, *, live: bool | None,
                 unread: str | None) -> Refused | None:
    """The refusal a live session, or one whose liveness is unread, meets, or None."""
    if live is None:
        return Refused("liveness-unread", f"whether session {session_id} is live can't be "
                                          f"read: {unread}",
                       "check `moxi doctor`, then try again", codes.ERROR)
    if live:
        hint = (ATTACH_SLOT.format(slot=row.slot) if row.target == "slot" and row.slot
                else ATTACH_TERMINAL)
        return Refused("live", f"session {session_id} is live", hint)
    return None


# -- resume -----------------------------------------------------------------------------


def resume(session_id: str, *, slot: int | str | None = None,
           brief: str | None = None, brief_file: str | None = None,
           plain: bool = False,
           request_id: str | None = None, caller_env: Mapping[str, str] | None = None,
           turns: Any = LOOK, slots_api: Any = LOOK,
           launch: Callable[..., Any] | None = None,
           warn: Callable[[str], None] | None = None,
           conn: sqlite3.Connection | None = None, hold: str | None = None,
           from_page: bool = False, from_cli: bool = False) -> Result:
    """Launch the session `session_id` again, resumed. Raises a refusal with nothing
    written (`store.RunOpen` while a run on the launch is open and its job runs); returns the new launch's outcome. A launch in this terminal does not return
    on Linux and macOS.

    `slot` is the slot to use in place of the original's; `brief` or `brief_file` the
    brief sent as the resumed session's first turn (`checked_brief` checks them, with
    `plain`, which lets a `go` launch resume with neither); `request_id` the new launch's
    (minted when None), its idempotency key. `hold` is the slot hold the resume has, which
    lets it into the slot it holds and ends with the start. `from_page` and `from_cli`
    mark the resume the launcher page or `moxi launcher resume` asks for
    (`api.ReplayRequest`); a caller that sets neither makes a resume nobody is shown to
    have started. `turns`, `slots_api` and `launch` stand in for turns' and slots' APIs
    (None: not installed) and `api.launch`."""
    env = dict(os.environ if caller_env is None else caller_env)
    with relaunch._store(conn) as c:
        row = store.resolve(c, session_id)
        if row is None:
            raise target.NotLaunched()
        newest = row.newest_session_id or row.session_id
        if row.target == "slot" and hold is None and parks.held_here() is None:
            # Crashed slots become park entries first, this session's own among them, so
            # a crashed session is resumed by its entry and the slot it wanted is seen
            # reserved.
            parks.discover_before_launch(by=first.actor(env), turns=_turns(turns),
                                         api=_slots(slots_api), conn=c)
        if hold is None and parks.held_here() is None and store.entries_of(
                c, request_ids=[row.request_id], session_ids=[newest] if newest else []):
            from . import restore

            # Crash discovery above has run already, under the park lock it takes around
            # itself, and may have reserved crashed slots. The brief is checked here,
            # before `restore.resume_parked` takes the whole-run park lock and before the
            # entry's slot is touched.
            checked_brief(row, brief, brief_file, plain=plain)
            return restore.resume_parked(
                session_id, slot=slot, request_id=request_id, caller_env=caller_env,
                turns=turns, slots_api=slots_api, launch=launch, warn=warn, conn=conn,
                brief=brief, brief_file=brief_file, plain=plain)
        refused = static_refusal(row, newest)
        if refused is None:
            live, unread = liveness(row, newest, _turns(turns))
            refused = live_refusal(row, newest, live=live, unread=unread)
        if refused is not None:
            raise refused
        brief, brief_file = checked_brief(row, brief, brief_file, plain=plain)
        # A relaunch, exit or recycle under way owns the session: between its exit and
        # its respawn the session reads not live, and a resume then would run a second.
        slots_found = _slots(slots_api)
        relaunch._no_open_run(c, row, slots_found)
    # The store is closed before the launch: in this terminal the launch never returns.
    chosen = slot
    elsewhere: list[str] = []
    if row.target == "slot":
        chosen = choose_slot(slots_found, row, slot, hold=hold, say=elsewhere.append)
    from . import api

    request = api.ReplayRequest(row, resume_of=row.request_id,
                                request_id=request_id or str(uuid.uuid4()),
                                session_id=newest, actor=first.actor(env), slot=chosen,
                                hold=hold, brief=brief, brief_file=brief_file,
                                from_page=from_page, from_cli=from_cli)
    try:
        if launch is None:
            result = api.launch(request, env=caller_env, warn=warn)
        else:
            result = launch(request, env=caller_env, warn=warn)
    except store.SessionLive as exc:
        raise met_refusal(exc) from None
    lines = (*elsewhere, result.line)
    if result.outcome is not None and result.outcome.line() != result.line:
        lines += (result.outcome.line(),)
    return Result(result.exit_code, lines, data={
        "outcome": "resumed" if result.exit_code == codes.OK else "failed",
        "state": result.state, "reason": result.reason, "request_id": result.request_id,
        "session_id": result.session_id, "resume_of": row.request_id,
        "target": result.target, "slot": result.slot,
        "slot_made": bool(getattr(result, "slot_made", False)), "duplicate": result.duplicate})


def checked_brief(row: store.LaunchRow, brief: str | None, brief_file: str | None, *,
                  plain: bool = False) -> tuple[str | None, str | None]:
    """The brief and brief file a resume of `row` sends, checked: a brief file's path as a
    launch's is (absolute, `~` expanded), and the start posture's rule for the brief
    (`presets.check_resume_brief`, which `plain` lets a `go` launch pass with neither). The posture is the one the launch was configured with,
    which its values keep: a relaunch's row shows its own in the `posture` column
    (`relaunched (handoff: ...)`, `with:<director>`), and a `go` launch that relaunched
    itself still needs a brief to resume. Raises the refusal they meet; each one not given
    is None."""
    brief = brief or None
    if catalog.is_set(brief_file):
        brief_file = catalog.row(row.harness, "brief_file").check(brief_file)
    brief_file = brief_file or None
    presets.check_resume_brief(str(row.values.get("posture") or ""), brief=brief or "",
                               brief_file=brief_file or "", plain=plain)
    return brief, brief_file


def met_refusal(met: store.SessionLive) -> Refused:
    """The `live` refusal of a resume that met, as it wrote its row, another launch of
    the session still starting or running (two resumes at once, say)."""
    holder = met.holder
    if met.how == "starting":
        return Refused("live", f"session {met.session_id} is being launched again by launch "
                               f"{holder.request_id}, which is still starting",
                       "wait for it to start, then attach to it")
    hint = (ATTACH_SLOT.format(slot=holder.slot) if holder.target == "slot" and holder.slot
            else ATTACH_TERMINAL)
    return Refused("live", f"session {met.session_id} is live, run by launch "
                           f"{holder.request_id}", hint)


def choose_slot(api: Any | None, row: store.LaunchRow, asked: int | str | None, *,
                hold: str | None = None,
                say: Callable[[str], None] | None = None) -> int | str | None:
    """The slot a resume of the slot launch `row` asks for: `asked` when given (a
    missing one made first unless another holder holds it), else the row's own when it
    takes the resume (a missing one made first), else "" (the lowest launchable). The row's
    own takes it when launchable, or when it is free, ended or missing with no hold or
    with `hold`, the resume's own. When the row's own is passed over, `say` is told why.
    With slots not installed or not running here, `asked` or the row's own, which the
    launch then refuses with its words. Raises a refusal when slots can't be asked."""
    if api is None or not _running(api):
        return asked if asked is not None else row.slot
    wanted = asked if asked is not None else row.slot
    if wanted is None or not str(wanted).strip():
        return ""

    def lowest(why: str) -> str:
        if say is not None:
            say(f"slot {wanted} {why}; resuming into the lowest slot that takes it")
        return ""

    try:
        found = api.show(wanted)
        held = found.hold if found is not None else None
        if held is not None and held.holder != hold and (
                found.created is None or found.state == "missing"):
            # Held by another, a park's reservation for its own session among them: the
            # slot is not made again for this one.
            return asked if asked is not None else lowest(f"is held by {held.holder}")
        if found is None or found.created is None or found.state == "missing":
            number = _number(found, wanted)
            if number is not None and _create(api, number):
                return wanted
            return wanted if asked is not None else lowest("could not be made again")
    except api.TryAgain as exc:
        raise Refused("slots-busy", f"slots did not answer about slot {wanted}: {exc}",
                      "try again in a moment", codes.TEMPFAIL) from None
    except api.SlotsError as exc:
        if asked is not None:  # the launch's own check gives slots' words for it
            return asked
        raise Refused("slots-failed", f"slots could not show slot {wanted}: {exc}",
                      "moxi slots list shows the slots", codes.ERROR) from None
    ours = held is not None and held.holder == hold and found.state in ("free", "ended")
    if asked is not None or found.launchable or ours:
        return wanted
    if held is not None and found.state in ("free", "ended"):
        return lowest(f"is held by {held.holder}")
    return lowest(f"is {found.state}")


def _create(api: Any, number: int) -> bool:
    """Make the missing slot `number` again; False when slots refuses it (taken by a
    session with no registry row, say), which falls back."""
    try:
        api.create([number])
    except api.TryAgain:
        raise
    except api.SlotsError:
        return False
    return True


def _number(found: Any | None, wanted: int | str) -> int | None:
    if found is not None and getattr(found, "number", None) is not None:
        return int(found.number)
    text = str(wanted).strip()
    return int(text) if text.isdigit() else None


def _running(api: Any) -> bool:
    try:
        return bool(api.supported().ok)
    except Exception:  # noqa: BLE001  (slots that can't say: the launch's check says)
        return False


def _codex_resume() -> bool:
    return presets.comms_codex_resume()


def _acp_resume() -> bool:
    """Whether comms' ACP wrapper hands `--resume` on to turns' ACP host: it is in the
    wrapper's `ACP_WRAPPER_FLAGS` (`presets.comms_acp_flags`). False with no comms, or one
    with no such set."""
    return "--resume" in (presets.comms_acp_flags(presets.comms_api()) or frozenset())


def _turns(given: Any) -> Any | None:
    return first.turns_api(quiet=True) if given is LOOK else given


def _slots(given: Any) -> Any | None:
    return slots.api() if given is LOOK else given


def _close(session: Any) -> None:
    try:
        session.close()
    except Exception:  # noqa: BLE001  (closing a read's connection never fails the read)
        pass


__all__ = ["ATTACH_SLOT", "ATTACH_TERMINAL", "Past", "Refused", "Result", "checked_brief",
           "choose_slot", "entry", "live_refusal", "liveness", "met_refusal", "resume",
           "session_line", "sessions", "static_refusal"]
