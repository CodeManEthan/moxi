"""The acts of the connector's page: each one only closes or looks.

    POST /api/revoke  {grant, job}   revoke one sign-in or key
    POST /api/check   {job}          the check `moxi connector check` runs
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

from . import calllog, checks, grants, probe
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


__all__ = ["ALREADY", "BY", "CHANGED_BY", "DONE", "FAILED", "JOBS", "JOB_ID", "NO_ADDRESS",
           "NO_ANSWER", "OFF", "PASSED", "RAISED", "REFUSED", "REUSED", "REVOKED", "RUNNING",
           "STATUS", "UNKNOWN", "UNREADABLE", "WRITE", "check", "check_again",
           "refuse_elsewhere", "revoke", "revoke_one", "status", "status_of"]
