"""The acts of the connector's page: each one only closes or looks.

    POST /api/revoke  {grant, job}   revoke one sign-in or key
    POST /api/check   {job}          the check `moxi connector check` runs
    POST /api/shut-off {job}         close the door: revoke, switch, address
    GET  /api/status?job=            how a press's job stands

`job` is 32 hex characters the page makes per press. A handler checks the body, then asks
ui's place check (`uipagehandlers.elsewhere`, over the same `places` the Door reads) and
refuses with its line, 422, when this page server's environment places the connector,
the core or tunnel where the terminal doesn't: a Revoke in another Moxi home would say
`revoked` and revoke nothing. Check again is asked too, since it writes its row to the
call log. Then it submits the job to ui's job runner and answers 202 with the status
link. The step the page draws in place is the confirmation, so no route is confirmed in
ui's sense, which would ask twice; none needs the person mark.

**Revoke** decides inside one `grants.Store.change`: no such grant, or no file,
`unknown`; one revoked already, `already`, left as it is; else revoked with `revoked_by`
`page`, and a `revoke` row in the call log. These end the job `done`. It fails as
`unreadable` (the file doesn't parse), `write` (it can't be written) or `raised`.

**Check again** asks the control socket for the server's own address, so it doesn't read
tunnel's record. It is refused (`refused`) as `off` (the switch is off), `no-answer`
(nobody listens), `unknown` (no answer in time) or `no-address` (the server has none);
else it runs `probe.check` and ends `done`, `passed` or `failed`, with the first failed
step, what the call without a sign-in got and each step.

**Shut off** is three steps, each run whatever the one before did, each reported as it
starts and from what its call returned: `revoke` (every sign-in and key, `revoked_by`
`page`; `unreadable`, `write`, `raised`); `switch` (`shut.switch_off`, then the control
socket asked for up to `SWITCH_WAIT` seconds, done only when nobody listens; `locked`,
`config`, `units`, `still-on`, `unknown`, `raised`); and `address` (tunnel's record read
as the Door reads it: an entry removed, answering yes, none `skipped`, one that can't be
read `record`). When tunnel's remove raises, the record is read again before a code is
chosen, and an entry that is gone is `done` with the code `gone`, but for a Cloudflare one
whose removal itself failed (`unit`); else, first match: `locked` or `busy`, `half` (the
entry is left `removing`), `unread`, `kept`, `refused`, `raised`. `ADDRESS_FIXES` gives
the commands that work in each of those states.

The status answer is `{job, act, phase, outcome, code, refusal, passed, failed,
unsigned_status, steps}`; `phase` is `running`, `done`, `failed`, `refused`, or `unknown`
for a job this server doesn't hold. Each of `steps` is `{step, state, code}`. It carries
codes and step names, never an exception's text: the page words them.

Like `uipage`, this module reaches loopback only through `moxi.modules.load`.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Mapping
from typing import Any

from moxi import modules

from . import calllog, checks, grants, probe, shut
from . import origin as origins
from . import uipagehandlers as reads

_ui = modules.load("ui", interface=5)
if not _ui.ok:
    raise ImportError(f"the connector's page needs the ui module: {_ui.reason}")
lb = _ui.api.loopback

log = logging.getLogger("moxi.connector.page")

#: The job runner of this page server.
JOBS = lb.jobs.Jobs(lb.busy, name="moxi.connector.page")
#: The status route, and the link a 202 gives.
STATUS = "/api/status"
#: A job id: 32 hex characters.
JOB_ID = re.compile(r"[0-9a-f]{32}")
#: What `revoked_by` the page's acts write.
BY = "page"
#: The `by` of the config change the page's acts make.
CHANGED_BY = "the connector's page"

#: A job's phases, as the status route gives them.
RUNNING = "running"
DONE = "done"
FAILED = "failed"
REFUSED = "refused"
UNKNOWN = "unknown"

#: Revoke's outcomes.
REVOKED = "revoked"
ALREADY = "already"
#: The failure codes of a write to the grants file.
UNREADABLE = "unreadable"
WRITE = "write"
RAISED = "raised"
#: Check again's refusals.
OFF = "off"
NO_ANSWER = "no-answer"
NO_ADDRESS = "no-address"
#: Check again's outcomes.
PASSED = "passed"
#: A Shut off step that didn't run, as it has no reason to: tunnel holds no address.
SKIPPED = "skipped"
#: The switch step's failure codes.
LOCKED = "locked"
CONFIG = "config"
UNITS = "units"
STILL_ON = "still-on"
#: The address step's codes, in the order the first match is taken once tunnel's remove
#: raised and the record was read again; `gone` is a done step's, the entry gone already.
RECORD = "record"
UNIT = "unit"
BUSY = "busy"
HALF = "half"
UNREAD = "unread"
KEPT = "kept"
ADDRESS_REFUSED = "refused"
GONE = "gone"
#: The commands that work in the state each address code is given in, in order: each
#: ends that state, or names what does.
ADDRESS_FIXES: dict[str, tuple[str, ...]] = {
    ADDRESS_REFUSED: (reads.TUNNEL_DOCTOR, reads.TUNNEL_REMOVE),
    BUSY: (reads.TUNNEL_REMOVE,),
    HALF: (reads.TUNNEL_REPAIR,),
    KEPT: (reads.TUNNEL_REMOVE,),
    LOCKED: (reads.TUNNEL_REMOVE,),
    RAISED: (reads.TUNNEL_DOCTOR,),
    RECORD: (reads.TUNNEL_DOCTOR,),
    UNIT: (reads.TUNNEL_REPAIR,),
    UNREAD: (reads.TUNNEL_REMOVE,),
}
#: How long the switch step asks the control socket before it gives up, in seconds.
SWITCH_WAIT = 5.0
#: How often it asks again.
SWITCH_POLL = 0.1

#: The words of a job id sent again for another act.
REUSED = "This press was already used for another act; press again."


def _job(body: Mapping[str, Any]) -> str:
    job = body["job"]
    if not JOB_ID.fullmatch(job):
        raise lb.BadRequest("job", "a job is 32 hex characters")
    return job


def refuse_elsewhere() -> None:
    """Raise `Refused` with ui's line when this page server's environment places the
    connector's folders where the terminal doesn't, or when the check can't run."""
    line = reads.elsewhere()
    if line is not None:
        raise lb.Refused(line)


def _submit(job: str, act: str, ident: str | None, work: Callable[[Any], Any], *,
            single: bool = False) -> Any:
    try:
        JOBS.submit(job, act, ident, work, single=single)
    except lb.jobs.JobReused:
        raise lb.Refused(REUSED) from None
    return lb.Accepted(f"{STATUS}?job={job}")


def _value(**parts: Any) -> dict[str, Any]:
    return {"outcome": None, "code": None, "refusal": None, "passed": None, "failed": None,
            "unsigned_status": None, "steps": [], **parts}


def _ended(state: str, **parts: Any) -> Any:
    return lb.jobs.Ended(state, _value(**parts))


# -- Revoke ------------------------------------------------------------------------------

class _Unchanged(Exception):
    """Raised inside a change that leaves the file as it is, so nothing is written."""

    def __init__(self, outcome: str):
        super().__init__(outcome)
        self.outcome = outcome


def _write_failure(exc: BaseException) -> str:
    if isinstance(exc, ValueError):
        return UNREADABLE
    if isinstance(exc, OSError):
        return WRITE
    return RAISED


def revoke_one(gid: str, *, now: Callable[[], float] = time.time) -> Any:
    """Revoke grant `gid` for the page: the job's `Ended`."""
    store = grants.Store()
    if not store.exists():
        return _ended(DONE, outcome=UNKNOWN)
    at = now()

    def change(data: dict[str, Any]) -> str:
        grant = data["grants"].get(gid)
        if not isinstance(grant, dict):
            raise _Unchanged(UNKNOWN)
        if grant.get("revoked"):
            raise _Unchanged(ALREADY)
        grant["revoked"], grant["revoked_by"] = at, BY
        return REVOKED

    try:
        outcome = store.change(change)
    except _Unchanged as exc:
        return _ended(DONE, outcome=exc.outcome)
    except Exception as exc:  # noqa: BLE001 - every failure is a code, its text logged
        code = _write_failure(exc)
        if code == RAISED:
            log.error("revoke failed (%s)", type(exc).__name__, exc_info=exc)
        return _ended(FAILED, code=code)
    try:
        calllog.event(calllog.CallLog(), "revoke", grant=gid, by=BY)
    except Exception as exc:  # noqa: BLE001 - the revoke stands without its row
        log.warning("the revoke couldn't be written to the call log (%s)", type(exc).__name__)
    return _ended(DONE, outcome=outcome)


def revoke(call: Any) -> Any:
    """`POST /api/revoke {grant, job}`."""
    job = _job(call.body)
    gid = call.body["grant"]
    refuse_elsewhere()
    return _submit(job, "revoke", gid, lambda report: revoke_one(gid))


# -- Check again -------------------------------------------------------------------------

def check_again(*, ask: Callable[..., Any] | None = None,
                fetch: probe.Fetch | None = None) -> Any:
    """What `moxi connector check` does, on the address the answering server gives as its
    own: the job's `Ended`."""
    from moxi import ipc

    ask = ask or checks.ask
    if not bool(reads.read_settings()["enabled"]):
        return _ended(REFUSED, refusal=OFF)
    server, answer = reads.ask_server(lambda: ask("status", wait=checks.ASK_WAIT))
    if server == reads.NOBODY:
        return _ended(REFUSED, refusal=NO_ANSWER)
    if server != reads.ANSWERS or answer is None:
        return _ended(REFUSED, refusal=UNKNOWN)
    url = answer.get("url")
    if not isinstance(url, str) or not url:
        return _ended(REFUSED, refusal=NO_ADDRESS)
    found = origins.parse(url)
    try:
        done = probe.check(found, ask=lambda method, params: ask(method, params),
                           fetch=fetch or probe.fetch)
    except ipc.NotServing:
        return _ended(REFUSED, refusal=NO_ANSWER)
    except ipc.IpcError:
        return _ended(REFUSED, refusal=UNKNOWN)
    if done.row_error is not None:
        log.warning("the check's row couldn't be written to the call log (%s)",
                    type(done.row_error).__name__)
    steps = [{"step": s.name, "state": "note" if s.name == "note" else
              PASSED if s.passed else FAILED, "code": None} for s in done.steps]
    return _ended(DONE, outcome=PASSED if done.passed else FAILED, passed=done.passed,
                  failed=done.failed, unsigned_status=done.unsigned_status, steps=steps)


def check(call: Any) -> Any:
    """`POST /api/check {job}`."""
    job = _job(call.body)
    refuse_elsewhere()
    return _submit(job, "check", None, lambda report: check_again(), single=True)


# -- Shut off ---------------------------------------------------------------------------

def _step(step: str, state: str, code: str | None = None) -> dict[str, Any]:
    return {"step": step, "state": state, "code": code}


def revoke_step() -> dict[str, Any]:
    """Every sign-in and key revoked by the page (`shut.revoke_every_grant`)."""
    try:
        shut.revoke_every_grant(by=BY)
    except Exception as exc:  # noqa: BLE001 - every failure is a code, its text logged
        code = _write_failure(exc)
        if code == RAISED:
            log.error("shut off's revoke failed (%s)", type(exc).__name__, exc_info=exc)
        return _step("revoke", FAILED, code)
    return _step("revoke", DONE)


def switch_step(*, ask: Callable[[], Any] | None = None) -> dict[str, Any]:
    """The switch set false (`shut.switch_off`), then the control socket asked for up to
    `SWITCH_WAIT` seconds: done only when nobody listens there."""
    from moxi.config import ConfigError

    try:
        applied = shut.switch_off(by=CHANGED_BY)
    except ConfigError as exc:
        return _step("switch", FAILED, LOCKED if exc.exit_code == 75 else CONFIG)
    except Exception as exc:  # noqa: BLE001 - every failure is a code, its text logged
        log.error("shut off's switch failed (%s)", type(exc).__name__, exc_info=exc)
        return _step("switch", FAILED, RAISED)
    if any(not getattr(one, "ok", True) for one in applied or ()):
        return _step("switch", FAILED, UNITS)
    deadline = time.monotonic() + SWITCH_WAIT
    while True:
        server, _ = reads.ask_server(ask)
        if server == reads.NOBODY:
            return _step("switch", DONE)
        if time.monotonic() >= deadline:
            return _step("switch", FAILED, STILL_ON if server == reads.ANSWERS else UNKNOWN)
        time.sleep(SWITCH_POLL)


def _yes(lines: list[str]) -> bool:
    log.info("shut off removes the public address: %s", "; ".join(lines))
    return True


def _names(exc: BaseException) -> set[str]:
    """The class names of `exc` and its bases: tunnel's errors are known by name, since
    the connector reaches tunnel only through its interface."""
    return {cls.__name__ for cls in type(exc).__mro__}


#: tunnel's errors the address table names, and the core's lock timeout.
_KNOWN = {"ApplyError", "Busy", "LockTimeout", "ReadError", "Refused"}


def address_failure(exc: BaseException, before: Any) -> dict[str, Any]:
    """The address step after tunnel's remove raised `exc` over entry `before`: the record
    is read again first, then the first row of the address table that matches."""
    names = _names(exc)
    after = reads.tunnel_read()
    unexpected = not names & _KNOWN
    if after == reads.UNREADABLE:
        code = RECORD
    elif after == reads.NONE:
        if getattr(before, "provider", None) == "cloudflare" and (
                "ApplyError" in names or unexpected):
            code = UNIT
        else:
            return _step("address", DONE, GONE)
    elif "LockTimeout" in names:
        code = LOCKED
    elif "Busy" in names:
        code = BUSY
    elif str(getattr(after, "state", "")) == "removing":
        code = HALF
    elif "ReadError" in names:
        code = UNREAD
    elif "ApplyError" in names:
        code = KEPT
    elif "Refused" in names:
        code = ADDRESS_REFUSED
    else:
        code = RAISED
    if code in (RAISED, UNIT, RECORD):
        log.error("shut off's address removal failed (%s)", type(exc).__name__, exc_info=exc)
    return _step("address", FAILED, code)


def address_step() -> dict[str, Any]:
    """Tunnel's record read as the Door reads it: an entry is removed, answering yes;
    none is skipped; a record that can't be read is a failure."""
    found = reads.tunnel_read()
    if found == reads.NONE:
        return _step("address", SKIPPED)
    if found == reads.UNREADABLE:
        return _step("address", FAILED, RECORD)
    tunnel = modules.load("tunnel", interface=1)
    try:
        tunnel.api.remove(*origins.TARGET, confirm=_yes)
    except Exception as exc:  # noqa: BLE001 - every raise is read again, then coded
        return address_failure(exc, found)
    return _step("address", DONE)


#: Shut off's steps, in order; each runs whatever the one before did.
SHUT_STEPS: tuple[tuple[str, Callable[[], dict[str, Any]]], ...] = (
    ("revoke", lambda: revoke_step()),
    ("switch", lambda: switch_step()),
    ("address", lambda: address_step()),
)


def shut_off(report: Callable[[Mapping[str, Any]], None]) -> Any:
    """Shut off's three steps, each reported as it starts and as it ends: the job's
    `Ended`, `failed` when any step failed."""
    steps: list[dict[str, Any]] = []
    for name, run in SHUT_STEPS:
        steps.append(_step(name, RUNNING))
        report(_value(steps=[dict(s) for s in steps]))
        try:
            steps[-1] = run()
        except Exception as exc:  # noqa: BLE001 - a step that raises fails, the next runs
            log.error("shut off's %s step raised (%s)", name, type(exc).__name__, exc_info=exc)
            steps[-1] = _step(name, FAILED, RAISED)
        report(_value(steps=[dict(s) for s in steps]))
    failed = any(s["state"] == FAILED for s in steps)
    return _ended(FAILED if failed else DONE, steps=steps)


def shut_off_route(call: Any) -> Any:
    """`POST /api/shut-off {job}`."""
    job = _job(call.body)
    refuse_elsewhere()
    return _submit(job, "shut-off", None, shut_off, single=True)


# -- the status route ----------------------------------------------------------------------

def status_of(job: str) -> dict[str, Any]:
    """The status answer of `job`, without the common keys."""
    found = JOBS.get(job)
    if found is None:
        return {"job": job, "act": None, "phase": UNKNOWN, **_value()}
    value = _value(**dict(found.value))
    if found.state == FAILED and found.raised is not None and value["code"] is None:
        value["code"] = RAISED
    return {"job": job, "act": found.act, "phase": found.state, **value}


def status(call: Any) -> dict[str, Any]:
    """`GET /api/status?job=`."""
    job = call.query["job"]
    if not JOB_ID.fullmatch(job):
        raise lb.BadRequest("job", "a job is 32 hex characters")
    return reads._answer(**status_of(job))


__all__ = ["ADDRESS_FIXES", "ADDRESS_REFUSED", "ALREADY", "BUSY", "BY", "CHANGED_BY",
           "CONFIG", "DONE", "FAILED", "GONE", "HALF", "JOBS", "JOB_ID", "KEPT", "LOCKED",
           "NO_ADDRESS", "NO_ANSWER", "OFF", "PASSED", "RAISED", "RECORD", "REFUSED",
           "REUSED", "REVOKED", "RUNNING", "SHUT_STEPS", "SKIPPED", "STATUS", "STILL_ON",
           "SWITCH_POLL", "SWITCH_WAIT", "UNIT", "UNITS", "UNKNOWN", "UNREAD", "UNREADABLE",
           "WRITE", "address_failure", "address_step", "check", "check_again",
           "refuse_elsewhere", "revoke", "revoke_one", "revoke_step", "shut_off",
           "shut_off_route", "status", "status_of", "switch_step"]
