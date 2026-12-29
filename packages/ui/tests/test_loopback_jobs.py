"""The job runner (`moxi_ui.loopback.jobs`, ui's interface 5).

First the table on its own, with a fake hold that counts what is open: the record from
submit to end, what the work reports and ends with, the order jobs run in, a job id sent
again, `single`, what is kept, work that raises, and `close`. Then a fixture page that
reaches the runner as a page module does and is driven in process through `guard` and
`app`: its act answers 202 at once, its status route reads running and then done, and a
second press of the same job runs nothing.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import logging
import secrets
import sys
import textwrap
import threading
import time

import pytest
from moxi import modules
from moxi_dev.testing import PROC_WAIT_S

from asgi_kit import PORT, SERVER_ID, TOKEN, drive, scope
from moxi_ui.loopback import api, jobs, server
from moxi_ui.loopback.check import upstream
from moxi_ui.loopback.jobs import Ended
from moxi_ui.loopback.routes import Field, Out, Page, Route, build_table
from moxi_ui.loopback.server import app, guard, prove

NAME = "moxi.ui.test.jobs"


class Holds:
    """A stand-in for the base's `busy`: how many holds of each name are open."""

    def __init__(self):
        self.open: dict[str, int] = {}
        self._lock = threading.Lock()

    @contextlib.contextmanager
    def __call__(self, name: str):
        with self._lock:
            self.open[name] = self.open.get(name, 0) + 1
        try:
            yield
        finally:
            with self._lock:
                self.open[name] -= 1

    def held(self) -> int:
        with self._lock:
            return self.open.get(jobs.HOLD, 0)


@pytest.fixture
def table():
    holds = Holds()
    found = jobs.Jobs(holds, name=NAME)
    found.holds = holds
    yield found
    found.close()


def done(report=None, **value) -> Ended:
    return Ended("done", value)


def until(check, within: float = PROC_WAIT_S) -> None:
    deadline = time.monotonic() + within
    while not check():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.005)


def ended(table: jobs.Jobs, job: str) -> jobs.Job:
    until(lambda: table.get(job) is not None and table.get(job).state != "running")
    return table.get(job)


# --- how a page module reaches it ---------------------------------------------------


def test_ui_at_interface_5_reaches_the_runner_through_loopback():
    from moxi_ui import module as ui_module

    assert 5 in ui_module.INTERFACES
    modules.reset()
    found = modules.load("ui", interface=5)
    assert found.ok, found
    assert found.api.loopback.jobs is jobs and api.jobs is jobs
    modules.reset()


def test_the_runner_imports_only_the_standard_library():
    code = ("import sys\n"
            "before = set(sys.modules)\n"
            "import moxi_ui.loopback.jobs\n"
            "new = {m.split('.')[0] for m in set(sys.modules) - before}\n"
            "print(sorted(new - set(sys.stdlib_module_names)))\n")
    import subprocess

    out = subprocess.run([sys.executable, "-P", "-c", code], capture_output=True, text=True,
                         timeout=60, check=True)
    assert out.stdout.strip() == "['moxi_ui']", out.stdout + out.stderr


def test_the_states_are_named():
    assert jobs.STATES == ("running", "done", "failed", "refused")
    assert jobs.ENDED == ("done", "failed", "refused")
    assert jobs.KEEP == server.KEYS_KEPT == 1024


# --- the record ---------------------------------------------------------------------


def test_a_job_is_running_from_submit_and_ends_with_its_value(table):
    gate = threading.Event()
    record, queued = table.submit(
        "j", "stop", "web", lambda report: gate.wait(30) and done(lines=["web stopped"]))
    assert queued and record.state == "running"
    assert table.get("j").as_dict() == {"job": "j", "act": "stop", "ident": "web",
                                        "state": "running", "value": {}, "raised": None}
    gate.set()
    found = ended(table, "j")
    assert found.as_dict() == {"job": "j", "act": "stop", "ident": "web", "state": "done",
                               "value": {"lines": ["web stopped"]}, "raised": None}


@pytest.mark.parametrize("state", ["done", "failed", "refused"])
def test_the_work_says_how_its_act_ended(table, state):
    table.submit("j", "start", None, lambda report: Ended(state, {"code": "no-supervisor"}))
    found = ended(table, "j")
    assert (found.state, found.value, found.raised, found.ident) == (
        state, {"code": "no-supervisor"}, None, None)


def test_an_end_is_one_of_the_three_states_and_its_value_a_mapping():
    with pytest.raises(ValueError, match="done, failed or refused"):
        Ended("running")
    with pytest.raises(ValueError, match="'finished'"):
        Ended("finished", {})
    with pytest.raises(TypeError, match="a mapping, not list"):
        Ended("done", ["x"])
    assert Ended("done").value == {}


def test_an_end_keeps_a_copy_of_its_value(table):
    value = {"steps": 1}
    end = Ended("done", value)
    value["steps"] = 2
    assert end.value == {"steps": 1}


def test_a_report_replaces_the_value_while_the_work_runs(table):
    first, second, gate = threading.Event(), threading.Event(), threading.Event()

    def work(report):
        report({"step": "revoked"})
        first.set()
        gate.wait(30)
        told = {"step": "switched", "left": 1}
        report(told)
        told["left"] = 0
        second.set()
        gate.wait(30)
        return Ended("done", {"step": "stopped"})

    table.submit("j", "shut", None, work)
    assert first.wait(PROC_WAIT_S)
    assert (table.get("j").state, table.get("j").value) == ("running", {"step": "revoked"})
    gate.set()
    assert second.wait(PROC_WAIT_S)
    # The record holds what was reported, not the mapping the work went on changing.
    assert table.get("j").value in ({"step": "switched", "left": 1}, {"step": "stopped"})
    assert ended(table, "j").value == {"step": "stopped"}


def test_a_report_after_the_end_changes_nothing(table):
    kept = []
    table.submit("j", "stop", None, lambda report: kept.append(report) or done(step="end"))
    ended(table, "j")
    kept[0]({"step": "late"})
    assert table.get("j").value == {"step": "end"}


# --- the thread ---------------------------------------------------------------------


def test_each_job_holds_the_idle_exit_from_submit_until_it_ends(table):
    first, second = threading.Event(), threading.Event()
    table.submit("a", "stop", "a", lambda report: first.wait(30) and done())
    table.submit("b", "stop", "b", lambda report: second.wait(30) and done())
    # The second waits behind the first and holds the exit already.
    assert table.holds.held() == 2
    first.set()
    ended(table, "a")
    until(lambda: table.holds.held() == 1)
    second.set()
    ended(table, "b")
    until(lambda: table.holds.held() == 0)


def test_jobs_run_one_at_a_time_in_the_order_they_came(table):
    order, running, most = [], [0], [0]
    lock = threading.Lock()

    def work(n):
        def run(report):
            with lock:
                running[0] += 1
                most[0] = max(most[0], running[0])
            time.sleep(0.01)
            order.append(n)
            with lock:
                running[0] -= 1
            return done()
        return run

    for n in range(5):
        table.submit(f"j{n}", "stop", "web", work(n))
    ended(table, "j4")
    assert order == [0, 1, 2, 3, 4] and most[0] == 1


def test_the_thread_carries_the_name_it_was_given(table):
    seen = []
    table.submit("j", "stop", None,
                 lambda report: seen.append(threading.current_thread()) or done())
    ended(table, "j")
    assert seen[0].name == NAME and seen[0].daemon
    assert seen[0] is not threading.main_thread()


# --- a job id sent again ------------------------------------------------------------


def test_a_second_submit_of_a_held_id_gives_its_record_and_queues_nothing(table):
    ran = []
    first, queued = table.submit("j", "stop", "web", lambda report: ran.append(1) or done())
    again, second = table.submit("j", "stop", "web", lambda report: ran.append(2) or done())
    assert (queued, second) == (True, False) and again.job == first.job == "j"
    ended(table, "j")
    # After it ended too: the id stays the one job's.
    after, third = table.submit("j", "stop", "web", lambda report: ran.append(3) or done())
    assert (after.state, third) == ("done", False)
    table.submit("last", "stop", "web", done)
    ended(table, "last")
    assert ran == [1] and table.holds.held() == 0


@pytest.mark.parametrize(("act", "ident"), [("start", "web"), ("stop", "api"), ("stop", None)])
def test_a_held_id_sent_for_another_act_or_ident_is_refused(table, act, ident):
    ran = []
    table.submit("j", "stop", "web", lambda report: ran.append(1) or done())
    with pytest.raises(jobs.JobReused):
        table.submit("j", act, ident, lambda report: ran.append(2) or done())
    ended(table, "j")
    assert ran == [1]
    until(lambda: table.holds.held() == 0)


def test_single_gives_the_job_of_the_same_act_that_still_waits_or_runs(table):
    gate, ran = threading.Event(), []

    def work(n):
        return lambda report: gate.wait(30) and (ran.append(n) or done())

    table.submit("other", "stop", None, work("other"))
    first, queued = table.submit("a", "check", None, work("a"), single=True)
    # `a` waits behind `other`; a second check, under another id, is given `a`.
    again, second = table.submit("b", "check", None, work("b"), single=True)
    assert (queued, second) == (True, False) and again.job == "a"
    assert table.get("b") is None and table.holds.held() == 2
    # Another act is its own job, and so is the same act without `single`.
    assert table.submit("c", "revoke", "k", work("c"), single=True)[1] is True
    assert table.submit("d", "check", None, work("d"))[1] is True
    gate.set()
    ended(table, "d")
    assert ran == ["other", "a", "c", "d"]
    # Once it ended, the next check is a new job.
    assert table.submit("e", "check", None, work("e"), single=True)[1] is True
    ended(table, "e")
    assert ran[-1] == "e"


def test_single_still_refuses_a_held_id_sent_for_another_act(table):
    gate = threading.Event()
    table.submit("a", "check", None, lambda report: gate.wait(30) and done(), single=True)
    try:
        with pytest.raises(jobs.JobReused):
            table.submit("a", "revoke", None, done, single=True)
    finally:
        gate.set()


# --- what is kept -------------------------------------------------------------------


def test_the_table_keeps_the_newest_ended_jobs_and_every_running_one():
    table = jobs.Jobs(Holds(), name=NAME, keep=2)
    gate = threading.Event()
    try:
        table.submit("slow", "stop", "web", lambda report: gate.wait(30) and done())
        for n in range(4):
            table.submit(f"j{n}", "stop", "web", done)
        assert [j for j in ("slow", "j0", "j1", "j2", "j3") if table.get(j)] == [
            "slow", "j0", "j1", "j2", "j3"]
        gate.set()
        ended(table, "j3")
        assert [j for j in ("slow", "j0", "j1", "j2", "j3") if table.get(j)] == [
            "j2", "j3"]
    finally:
        gate.set()
        table.close()


def test_a_dropped_id_is_a_new_job_again():
    table = jobs.Jobs(Holds(), name=NAME, keep=1)
    ran = []
    try:
        table.submit("old", "stop", None, lambda report: ran.append("old") or done())
        table.submit("new", "stop", None, done)
        ended(table, "new")
        assert table.get("old") is None
        assert table.submit("old", "start", None,
                            lambda report: ran.append("again") or done())[1] is True
        ended(table, "old")
        assert ran == ["old", "again"]
    finally:
        table.close()


# --- work that raises ---------------------------------------------------------------


def test_work_that_raises_ends_failed_with_its_class_and_the_thread_runs_on(table, caplog):
    def broken(report):
        report({"step": "revoked"})
        raise RuntimeError("/home/someone/secret")

    with caplog.at_level(logging.ERROR, logger=NAME):
        table.submit("bad", "stop", "web", broken)
        table.submit("next", "stop", "web", done)
        found = ended(table, "bad")
        assert ended(table, "next").state == "done"
    # The record names the class and keeps what the work reported last; the text is in
    # the log alone.
    assert found.as_dict() == {"job": "bad", "act": "stop", "ident": "web",
                               "state": "failed", "value": {"step": "revoked"},
                               "raised": "RuntimeError"}
    assert "secret" not in repr(found)
    logged = [r for r in caplog.records if r.name == NAME]
    assert len(logged) == 1 and "secret" in str(logged[0].exc_info[1])
    until(lambda: table.holds.held() == 0)


@pytest.mark.parametrize("exc_class", [SystemExit, KeyboardInterrupt])
def test_base_exception_fails_the_job_and_releases_both_holds(exc_class):
    holds = Holds()
    table = jobs.Jobs(holds, name=NAME)

    def broken(report):
        raise exc_class()

    try:
        table.submit("bad", "stop", "web", broken)
        table.submit("next", "stop", "web", done)
    finally:
        table.close(wait_s=PROC_WAIT_S)

    record = table.get("bad")
    assert (record.state, record.raised) == ("failed", exc_class.__name__)
    assert table.get("next").state == "done"
    assert holds.held() == 0


@pytest.mark.parametrize(("work", "raised"), [
    (lambda report: {"state": "done"}, "TypeError"),
    (lambda report: None, "TypeError"),
    (lambda report: Ended("finished"), "ValueError"),
    (lambda report: report(["not", "a", "mapping"]), "TypeError"),
])
def test_work_that_ends_in_no_end_is_failed(table, work, raised):
    table.submit("j", "stop", None, work)
    found = ended(table, "j")
    assert (found.state, found.raised, found.value) == ("failed", raised, {})


# --- close --------------------------------------------------------------------------


def test_close_waits_for_the_jobs_queued_before_it_and_its_thread_to_end():
    table = jobs.Jobs(Holds(), name=NAME)
    gate = threading.Event()
    ran: list[int] = []
    table.submit("slow", "stop", "web", lambda report: gate.wait(30) and done())
    table.submit("next", "stop", "web", lambda report: ran.append(1) or done())
    threading.Timer(0.2, gate.set).start()
    table.close()
    assert ran == [1] and table.get("next").state == "done"
    assert not table._thread.is_alive()


def test_close_says_so_when_a_job_never_ends():
    table = jobs.Jobs(Holds(), name=NAME)
    gate = threading.Event()
    table.submit("stuck", "stop", "web", lambda report: gate.wait(30) and done())
    try:
        with pytest.raises(TimeoutError, match="never ended"):
            table.close(0.2)
    finally:
        gate.set()
        table.close()


def test_close_of_a_table_that_ran_nothing_returns():
    jobs.Jobs(Holds(), name=NAME).close(0.1)


# --- a fixture page -----------------------------------------------------------------

PACKAGE = "lbjobs"

HANDLERS = '''
import threading

from moxi import modules

_ui = modules.load("ui", interface=5)
if not _ui.ok:
    raise ImportError(f"the page needs the ui module: {_ui.reason}")
lb = _ui.api.loopback

#: Made by the test for each run, and closed by it.
JOBS = None
STARTED = threading.Event()
GATE = threading.Event()
RAN = []
REACHED = []


def _add(report, by):
    report({"step": "started", "by": by})
    STARTED.set()
    if not GATE.wait(30):
        raise RuntimeError("the test never opened the gate")
    RAN.append(by)
    return lb.jobs.Ended("done", {"step": "added", "by": by})


def _submit(call):
    REACHED.append(call.key)
    by = call.body.get("by", 1)
    try:
        JOBS.submit(call.key, "add", str(by), lambda report: _add(report, by))
    except lb.jobs.JobReused:
        raise lb.Refused("this press was already used for another act") from None
    return lb.Accepted(f"/api/status?job={call.key}")


def add(call):
    return _submit(call)


def again(call):
    if call.key is None:
        raise lb.Refused("a press carries its key")
    return _submit(call)


def status(call):
    job = call.query["job"]
    found = JOBS.get(job)
    if found is None:
        return {"job": job, "state": "unknown", "step": "", "by": 0}
    return {"job": job, "state": found.state, "step": found.value.get("step", ""),
            "by": found.value.get("by", 0)}
'''

H = f"{PACKAGE}.handlers"
BODY = {"by": Field("int", required=False)}
JOB_PAGE = Page(routes=(
    Route("/api/status", "read", f"{H}:status", query={"job": Field("string")},
          returns={"job": Out("string"), "state": Out("string"), "step": Out("string"),
                   "by": Out("int")}),
    # A confirmed act, whose key the base runs at most once.
    Route("/api/add", "act", f"{H}:add", body=BODY, returns={}, confirmed=True,
          status="/api/status"),
    # A plain act that carries a key: every press reaches the handler, and the runner
    # alone decides what a second one runs.
    Route("/api/again", "act", f"{H}:again", body=BODY, returns={}),
))


@pytest.fixture(scope="session")
def jobs_package(tmp_path_factory):
    root = tmp_path_factory.mktemp("jobs")
    pkg = root / PACKAGE
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "handlers.py").write_text(textwrap.dedent(HANDLERS))
    sys.path.insert(0, str(root))
    return importlib.import_module(H)


@pytest.fixture
def h(jobs_package):
    jobs_package.JOBS = jobs_package.lb.jobs.Jobs(jobs_package.lb.busy, name=NAME)
    jobs_package.RAN.clear()
    jobs_package.REACHED.clear()
    jobs_package.STARTED.clear()
    jobs_package.GATE.clear()
    yield jobs_package
    jobs_package.GATE.set()
    jobs_package.JOBS.close()


def served():
    inner = app(JOB_PAGE, module="fixture", server_id=SERVER_ID, strict=True)
    table, _ = build_table(inner.page)
    profile = upstream(table, token=TOKEN, port=PORT)
    return guard(prove(inner, token=TOKEN, server_id=SERVER_ID), lambda: profile)


def key() -> str:
    return secrets.token_urlsafe(32)


def post(path: str, key_: str | None):
    headers = [(b"content-type", b"application/json")]
    if key_ is not None:
        headers.append((b"idempotency-key", key_.encode("ascii")))
    return scope("POST", path, headers=headers)


async def read(asgi, job: str) -> dict:
    answer = await drive(asgi, scope("GET", "/api/status", query=f"job={job}".encode()))
    assert answer.status == 200, answer.body
    return answer.json()


async def reads(asgi, job: str, state: str) -> dict:
    """The status route's answer once it reads `state`, failing the test after
    `PROC_WAIT_S` rather than hanging."""
    async with asyncio.timeout(PROC_WAIT_S):
        while True:
            found = await read(asgi, job)
            if found["state"] == state:
                return found
            await asyncio.sleep(0.005)


async def flag(event: threading.Event) -> None:
    assert await asyncio.to_thread(event.wait, PROC_WAIT_S)


def test_the_fixture_page_reaches_the_runner_as_a_page_module_does(h):
    assert h.lb is api and isinstance(h.JOBS, jobs.Jobs)
    assert api.gate_matrix(JOB_PAGE)


@pytest.mark.parametrize("path", ["/api/add", "/api/again"])
def test_a_page_act_answers_202_at_once_and_its_status_reads_running_then_done(h, path):
    async def go():
        asgi, job = served(), key()
        # The act's work waits on the gate, and the answer does not wait for it.
        async with asyncio.timeout(PROC_WAIT_S):
            answer = await drive(asgi, post(path, job), b'{"by":3}')
        assert answer.status == 202
        assert answer.json() == {"status": f"/api/status?job={job}"}
        assert h.RAN == [] and not h.GATE.is_set()
        assert (await read(asgi, job))["state"] == "running"
        # The idle exit is held from the 202 on.
        assert server._HOLDS.names() == [jobs.HOLD]
        await flag(h.STARTED)
        assert await read(asgi, job) == {"job": job, "state": "running", "step": "started",
                                         "by": 3}
        h.GATE.set()
        assert await reads(asgi, job, "done") == {"job": job, "state": "done",
                                                  "step": "added", "by": 3}
        assert h.RAN == [3]

    asyncio.run(go())
    until(lambda: server._HOLDS.names() == [])


@pytest.mark.parametrize("path", ["/api/add", "/api/again"])
def test_a_second_press_of_the_same_job_runs_nothing(h, path):
    async def go():
        asgi, job = served(), key()
        first = await drive(asgi, post(path, job), b'{"by":2}')
        # Pressed again while it runs, and again after it ended.
        await flag(h.STARTED)
        second = await drive(asgi, post(path, job), b'{"by":2}')
        h.GATE.set()
        await reads(asgi, job, "done")
        third = await drive(asgi, post(path, job), b'{"by":2}')
        assert [first.status, second.status, third.status] == [202, 202, 202]
        assert first.body == second.body == third.body
        # A job behind it runs, so nothing of the second or third press is still queued.
        last = key()
        assert (await drive(asgi, post(path, last), b'{"by":5}')).status == 202
        await reads(asgi, last, "done")
        assert h.RAN == [2, 5]

    asyncio.run(go())
    # The confirmed act's later presses are answered by the base; the plain act's reach
    # the handler, and the runner gives them the first press's record.
    assert len(h.REACHED) == (2 if path == "/api/add" else 4)
    until(lambda: server._HOLDS.names() == [])


def test_a_job_sent_again_for_another_act_is_refused_and_runs_nothing(h):
    async def go():
        asgi, job = served(), key()
        h.GATE.set()
        assert (await drive(asgi, post("/api/again", job), b'{"by":2}')).status == 202
        await reads(asgi, job, "done")
        answer = await drive(asgi, post("/api/again", job), b'{"by":7}')
        assert answer.status == 422
        assert answer.json() == {"refused": "this press was already used for another act"}
        assert await read(asgi, job) == {"job": job, "state": "done", "step": "added",
                                         "by": 2}
        assert h.RAN == [2]

    asyncio.run(go())


def test_a_job_the_page_never_ran_reads_unknown(h):
    async def go():
        job = key()
        assert await read(served(), job) == {"job": job, "state": "unknown", "step": "",
                                             "by": 0}

    asyncio.run(go())


def test_jobs_from_the_page_run_in_the_order_they_were_pressed(h):
    async def go():
        asgi, pressed = served(), [key() for _ in range(4)]
        for n, job in enumerate(pressed):
            assert (await drive(asgi, post("/api/add", job),
                                b'{"by":%d}' % (n + 1))).status == 202
        # Each waits behind the first, running, and holds the idle exit.
        assert [(await read(asgi, job))["state"] for job in pressed] == ["running"] * 4
        assert h.RAN == []
        h.GATE.set()
        await reads(asgi, pressed[-1], "done")
        assert h.RAN == [1, 2, 3, 4]

    asyncio.run(go())
    until(lambda: server._HOLDS.names() == [])
