"""The relaunch verbs against fakes of turns, slots, comms and cache: each refusal with
nothing written, the handoff checks, the armed text, the run row and its job, a job that
does not start, the director's held call, following a run, status, and repair."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules, proc
from moxi.paths import Layout
from moxi_dev.testing import PROC_WAIT_S, wait_for

from moxi_launcher import job as job_module
from moxi_launcher import relaunch, store, target

SID = "5f6e7d8c-9b0a-4c1d-8e2f-3a4b5c6d7e8f"
CLEARED = "6a7b8c9d-0e1f-4a2b-9c3d-4e5f6a7b8c9d"
SCRIPT = Path("/opt/env/bin/moxi-launcher-job")
SETTINGS = {"relaunch.person_s": 120, "relaunch.follow_s": 300}
LONG_AGO = "2026-01-01T00:00:00.000000Z"


def me() -> str:
    ident = proc.identity(os.getpid())
    return f"{ident.pid}@{ident.started:.6f}"


def agent(kind="subagent", state="running", *, final=False, description=None,
          last_write_at=None, agent_id="a1", is_fork=False):
    return SimpleNamespace(id=agent_id, kind=kind, state=state, final=final,
                           description=description, last_write_at=last_write_at,
                           is_fork=is_fork)


class FakeSession:
    def __init__(self, *, session_id=SID, capabilities=("exit",), turn_open=False,
                 number=4, agents=(), complete=True, judged=True):
        self.session_id, self.endpoint_pid, self.pid = session_id, os.getpid(), os.getppid()
        self.capabilities = frozenset(capabilities)
        self.turn_open, self.number = turn_open, number
        self.entries, self.complete, self.judged = list(agents), complete, judged
        self.closed = 0

    def facts(self):
        return SimpleNamespace(turn_open=self.turn_open, turn=None, turn_number=self.number,
                               draft=False, stale=False)

    def agents(self):
        return SimpleNamespace(complete=self.complete, entries=self.entries,
                               judged=self.judged)

    def close(self):
        self.closed += 1


class FakeTurns:
    def __init__(self, session):
        self.session, self.asked = session, []

    def find(self, *, session_id=None, pid=None):
        self.asked.append({"session_id": session_id, "pid": pid})
        return self.session


def slot_view(state="ended", hold=None, chain=None):
    last = None if chain is None else SimpleNamespace(meta={"chain": chain,
                                                            "request_id": "r9"})
    return SimpleNamespace(created=1.0, state=state, hold=hold, last=last)


class FakeSlots:
    class SlotsError(Exception):
        pass

    class TryAgain(SlotsError):
        pass

    def __init__(self, *, ok=True, why="", exec_state="started", exec_line="", start_error=None,
                 alive=(), shown=None, show_error=None, pane=None):
        self.ok, self.why = ok, why
        self.exec, self.exec_line, self.start_error = exec_state, exec_line, start_error
        self.alive, self.shown, self.show_error = set(alive), shown, show_error
        self.pane = pane or SimpleNamespace(pane_id="%9", pane_in_mode=False,
                                            client_activity=None, pane_activity=None)
        self.started, self.shows = [], []

    def supported(self):
        return SimpleNamespace(ok=self.ok, why=self.why)

    def show(self, slot):
        self.shows.append(slot)
        if self.show_error is not None:
            raise self.show_error
        return self.shown

    def pane_use(self, slot):
        return self.pane

    def run_job(self, name, argv, *, env, cwd):
        self.started.append(SimpleNamespace(name=name, argv=argv, env=env, cwd=cwd))
        if self.start_error is not None:
            raise self.start_error
        return SimpleNamespace(exec=self.exec, exec_line=self.exec_line)

    def job(self, name):
        return object() if name in self.alive else None


class DaemonOffline(Exception):
    pass


class FakeComms:
    GLOBAL = "global"

    def __init__(self, caller="boss", bound=None, error=None):
        self.caller, self.bound, self.error = caller, dict(bound or {}), error

    def caller_identity(self, env=None):
        if isinstance(self.caller, Exception):
            raise self.caller
        return self.caller

    def session_of(self, identity):
        if self.error is not None:
            raise self.error
        return self.bound.get(identity)

    def qualify(self, name, scope):
        return name if scope == self.GLOBAL else f"{name}@{scope}"

    def split_tag(self, tag):
        name, sep, scope = tag.partition("@")
        return name, scope if sep else None


class FakeCache:
    def __init__(self, kind="cold", error=None):
        self.kind, self.error, self.asked = kind, error, []

    def read(self, harness, session_id):
        self.asked.append((harness, session_id))
        if self.error is not None:
            raise self.error
        return SimpleNamespace(kind=self.kind)


class Clock:
    """A monotonic clock a second apart on each read; `on_sleep` runs at each poll."""

    def __init__(self, on_sleep=None):
        self.now, self.slept, self.on_sleep = 0.0, [], on_sleep

    def __call__(self):
        self.now += 1.0
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds
        if self.on_sleep is not None:
            self.on_sleep(len(self.slept))


@pytest.fixture(autouse=True)
def without_notes(monkeypatch):
    """notes not installed, whatever this environment holds, so a handoff may sit anywhere;
    the test that means notes installed says so itself."""
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))


class Checks:
    """The launch check stood in for: every request it is asked about, and the refusal
    it answers (None: the launch would be accepted)."""

    def __init__(self):
        self.asked, self.refusal = [], None

    def __call__(self, request, env=None):
        self.asked.append(request)
        return self.refusal


@pytest.fixture(autouse=True)
def checks(monkeypatch):
    """The launch check passes, unless a test says otherwise."""
    found = Checks()
    monkeypatch.setattr(job_module, "launch_check", found)
    return found


@pytest.fixture(autouse=True)
def script(monkeypatch):
    monkeypatch.setattr(relaunch.paths, "script", lambda name: SCRIPT.with_name(name))


@pytest.fixture
def conn(tmp_path):
    conn = store.connect(tmp_path / "launcher.db")
    launched(conn)
    yield conn
    conn.close()


def launched(conn, *, request_id="r1", target_name="slot", session_id=SID, scope=None,
             directors=("boss",), relaunch_of=None, base_env=None, recycle="relaunch",
             identity="planner", **more):
    values = {"model": "opus", "director": list(directors), "warn_at": "2x", **more}
    if recycle is not None:
        values["recycle_at_limit"] = recycle
    store.insert(conn, request_id=request_id, by="ann", harness="claude",
                 base_env=base_env,
                 target=target_name, cwd="/work",
                 values=values, argv=["claude"],
                 env={}, posture="operator", session_id=session_id,
                 slot="3" if target_name == "slot" else None, identity=identity,
                 scope=scope, relaunch_of=relaunch_of)
    store.set_facts(conn, request_id, pane_id="%9")
    conn.execute("UPDATE launches SET endpoint = ? WHERE request_id = ?", (me(), request_id))
    conn.execute("UPDATE session_ids SET seen_at = ? WHERE request_id = ?",
                 (LONG_AGO, request_id))


def handoff(tmp_path, text="state of the work; next step", name="handoff.md"):
    path = tmp_path / name
    path.write_text(text)
    return path


#: The handoff a director's call carries unless a test gives its own (`given_handoff`).
GIVEN: dict[str, str] = {}


@pytest.fixture(autouse=True)
def given_handoff(tmp_path):
    """A handoff written now, after the session began, that `call` passes as --handoff
    unless the test passes its own (None: no --handoff)."""
    GIVEN["path"] = str(handoff(tmp_path, name="director-handoff.md"))
    yield
    GIVEN.clear()


def test_env(**extra):
    return {**os.environ, **extra}


def arm(conn, path, *, session=None, slots_api=None, settings=None, **kw):
    session = session or FakeSession()
    slots_api = slots_api if slots_api is not None else FakeSlots()
    result = relaunch.arm_self(str(path), conn=conn, turns=FakeTurns(session),
                               slots_api=slots_api, settings={**SETTINGS, **(settings or {})},
                               caller_env=kw.pop("env", test_env()), **kw)
    return result


def call(conn, which=SID, *, session=None, slots_api=None, comms=None, cache=None,
         settings=None, turns=None, **kw):
    kw.setdefault("handoff", GIVEN.get("path"))
    return relaunch.call_director(
        which, conn=conn, turns=turns or FakeTurns(session or FakeSession()),
        slots_api=slots_api if slots_api is not None else FakeSlots(),
        comms=comms if comms is not None else FakeComms(), cache=cache,
        settings={**SETTINGS, **(settings or {})}, caller_env=test_env(), **kw)


def runs(conn):
    return store.runs(conn)


def nothing_written(conn, slots_api, before=0):
    assert len(runs(conn)) == before
    assert slots_api.started == []


def ended(conn, outcome, *, mode="self", word=None, events=(), request_id="r1",
          repair_of=None, slot="3", handoff_path="/work/h.md"):
    run = store.insert_run(conn, kind="relaunch", mode=mode, request_id=request_id,
                           session_id=SID, by="planner", handoff_path=handoff_path,
                           slot=slot, pane_id="%9", turn_number=4, repair_of=repair_of,
                           job="slots:relaunch-x")
    for kind in events:
        store.add_run_event(conn, run.run_id, kind, {})
    store.end_run(conn, run.run_id, outcome, word=word or outcome)
    return store.get_run(conn, run.run_id)


# -- the self arm -------------------------------------------------------------------------


def test_a_self_arm_writes_its_run_starts_its_job_and_prints_the_armed_text(conn, tmp_path):
    path = handoff(tmp_path)
    session, slots_api = FakeSession(), FakeSlots()
    env = test_env(CLAUDECODE="1", CLAUDE_CODE_ENTRYPOINT="cli", AI_AGENT="claude",
                  CLAUDE_CONFIG_DIR="/cfg", PATH="/usr/bin", MOXI_LAUNCHER_REQUEST="r0",
                  MOXI_TURNS_COMMANDS="exit")
    result = arm(conn, path, session=session, slots_api=slots_api, env=env)
    assert result.exit_code == 0 and result.data["outcome"] == "armed"
    run = store.get_run(conn, result.data["run_id"])
    assert result.run == run
    assert (run.kind, run.mode, run.state) == ("relaunch", "self", "armed")
    assert run.session_id == SID and run.request_id == "r1"
    assert run.handoff_path == str(path) and run.slot == "3" and run.pane_id == "%9"
    assert run.turn_number == 4 and run.actor
    # The run is written with its job's name, the id the job is started with.
    assert run.job == f"slots:relaunch-{run.run_id}"
    [job] = slots_api.started
    assert job.name == f"relaunch-{run.run_id}"
    assert job.argv == [str(SCRIPT), "relaunch", run.run_id]
    assert job.cwd == str(Layout(store.MODULE).state_dir(env))
    # The job takes this process's environment less every session's stamps.
    assert "CLAUDECODE" not in job.env and "CLAUDE_CODE_ENTRYPOINT" not in job.env
    assert "AI_AGENT" not in job.env
    assert "MOXI_LAUNCHER_REQUEST" not in job.env and "MOXI_TURNS_COMMANDS" not in job.env
    assert job.env["CLAUDE_CONFIG_DIR"] == "/cfg" and job.env["PATH"] == "/usr/bin"
    assert result.lines == tuple(relaunch.ARMED.format(
        run=run.run_id, slot="3", person="2 minutes", model="opus", how="the row's").splitlines())
    assert result.lines[0].startswith(f"armed {run.run_id}: this session exits")
    assert "on opus (the row's)." in result.lines[2]
    assert "Any turn after this one" in " ".join(result.lines)
    assert result.lines[-1] == "End your turn now and make no further tool call."
    assert session.closed == 1


def test_the_self_arm_finds_the_session_above_this_process(conn, tmp_path):
    turns = FakeTurns(FakeSession())
    relaunch.arm_self(str(handoff(tmp_path)), conn=conn, turns=turns, slots_api=FakeSlots(),
                      settings=SETTINGS, caller_env=test_env(), pid=4321)
    assert turns.asked == [{"session_id": None, "pid": 4321}]


@pytest.mark.parametrize("seconds, words", [(120, "2 minutes"), (60, "1 minute"),
                                            (90, "90 seconds")])
def test_the_armed_text_names_the_person_window(conn, tmp_path, seconds, words):
    result = arm(conn, handoff(tmp_path), settings={"relaunch.person_s": seconds})
    said = " ".join(result.lines)
    assert f"nobody has used its pane for {words}; a turn a person opened leaves them " \
           f"{words} from its end. Then it comes back in slot 3" in said


@pytest.mark.parametrize("opening, command, no_delivery", [
    (None, None, True), (SimpleNamespace(id="d-1"), None, False), (None, "compact", False)])
def test_a_self_arm_records_whether_a_delivery_opened_the_turn_it_was_asked_in(
        conn, tmp_path, opening, command, no_delivery):
    session = FakeSession(turn_open=True)
    read = session.facts()
    read.turn = SimpleNamespace(opening=opening, command=command, started_at=1.0)
    session.facts = lambda: read
    result = arm(conn, handoff(tmp_path), session=session)
    [event] = store.run_events(conn, result.run.run_id)
    assert event.kind == relaunch.ASKED_IN
    assert event.detail == {"turn_number": 4, "no_delivery": no_delivery}


@pytest.mark.parametrize("turn_open", [True, False])
def test_a_self_arm_whose_turn_is_not_tied_yet_records_its_opener_as_not_known(
        conn, tmp_path, turn_open):
    result = arm(conn, handoff(tmp_path), session=FakeSession(turn_open=turn_open))
    [event] = store.run_events(conn, result.run.run_id)
    assert event.detail == {"turn_number": 4, "no_delivery": None}


def test_a_dry_run_arm_writes_nothing(conn, tmp_path):
    slots_api = FakeSlots()
    result = arm(conn, handoff(tmp_path), slots_api=slots_api, dry_run=True)
    assert result.exit_code == 0 and result.data["outcome"] == "dry-run"
    assert "would arm a relaunch of session" in result.lines[0]
    nothing_written(conn, slots_api)


# -- the dry run with no handoff ----------------------------------------------------------


def probe(conn, *, session=None, slots_api=None, **kw):
    """`--self --dry-run` with no `--handoff`."""
    return relaunch.arm_self(None, dry_run=True, conn=conn,
                             turns=FakeTurns(session or FakeSession()),
                             slots_api=slots_api if slots_api is not None else FakeSlots(),
                             **kw)


def test_a_dry_run_with_no_handoff_says_the_session_can_relaunch_and_no_run_is_open(conn):
    slots_api = FakeSlots()
    result = probe(conn, slots_api=slots_api)
    assert result.exit_code == 0
    assert result.data == {"session_id": SID, "request_id": "r1", "slot": "3",
                           "outcome": "dry-run", "run_open": False, "run_id": None}
    assert result.lines == (f"session {SID} can relaunch itself in slot 3; no relaunch run "
                            "is open",)
    nothing_written(conn, slots_api)


def test_a_dry_run_with_no_handoff_says_a_run_is_open(conn, tmp_path):
    slots_api = FakeSlots()
    armed = arm(conn, handoff(tmp_path), slots_api=slots_api)
    slots_api.alive.add(armed.run.job.removeprefix("slots:"))
    result = probe(conn, slots_api=slots_api)
    assert result.data["run_open"] is True and result.data["run_id"] == armed.run.run_id
    assert f"run {armed.run.run_id} is open" in result.lines[0]
    assert len(runs(conn)) == 1


def test_a_dry_run_with_no_handoff_counts_a_run_whose_job_is_gone_as_not_open(conn):
    run = store.insert_run(conn, kind="relaunch", mode="self", request_id="r1",
                           session_id=SID, by="planner", handoff_path="/work/h.md", slot="3",
                           pane_id="%9", turn_number=4, job="slots:relaunch-gone",
                           at=LONG_AGO)
    assert probe(conn).data["run_open"] is False
    assert store.get_run(conn, run.run_id).open


def test_a_dry_run_with_no_handoff_checks_no_open_turn_and_no_subagents(conn):
    session = FakeSession(turn_open=True, agents=[agent()])
    result = probe(conn, session=session)
    assert result.data["outcome"] == "dry-run"
    assert session.closed == 1


@pytest.mark.parametrize("value", [None, "off"])
def test_a_dry_run_with_no_handoff_refuses_a_launch_not_set_to_relaunch(conn, value):
    unset_recycle(conn, value)
    slots_api = FakeSlots()
    with pytest.raises(relaunch.Refused) as refused:
        probe(conn, slots_api=slots_api)
    assert refused.value.code == "no-self-recycle"
    assert "recycle_at_limit relaunch" in refused.value.hint
    nothing_written(conn, slots_api)


def test_a_dry_run_with_no_handoff_refuses_a_launch_not_in_a_slot(tmp_path):
    conn = store.connect(tmp_path / "launcher.db")
    launched(conn, target_name="terminal")
    with pytest.raises(relaunch.Refused) as refused:
        probe(conn)
    conn.close()
    assert refused.value.code == "not-slot"


def test_an_arm_with_no_handoff_that_is_not_a_dry_run_is_a_bug(conn):
    with pytest.raises(ValueError):
        relaunch.arm_self(None, conn=conn, turns=FakeTurns(FakeSession()),
                          slots_api=FakeSlots())


# -- the self-recycle gate ----------------------------------------------------------------


def unset_recycle(conn, value, source=None):
    """Set r1's `recycle_at_limit` to `value` (None: leave it out), with `source` recorded
    as where it came from (None: no `sources` recorded, a row from before they were)."""
    row = store.get(conn, "r1")
    values = {k: v for k, v in row.values.items() if k not in ("recycle_at_limit", "sources")}
    if value is not None:
        values["recycle_at_limit"] = value
    if source is not None:
        values["sources"] = {"recycle_at_limit": source}
    conn.execute("UPDATE launches SET values_json = ? WHERE request_id = 'r1'",
                 (json.dumps(values),))


def set_values(conn, **more):
    row = store.get(conn, "r1")
    conn.execute("UPDATE launches SET values_json = ? WHERE request_id = 'r1'",
                 (json.dumps({**row.values, **more}),))


@pytest.mark.parametrize("value, source, words", [
    (None, None, "launch r1 has no recycle_at_limit, so it can't relaunch itself"),
    # The shipped off, recorded by a launch from before relaunch was a setting or since,
    # opts out as any other off does.
    ("off", None, "launch r1 has recycle_at_limit off, so it can't relaunch itself"),
    ("off", "shipped", "launch r1 has recycle_at_limit off, so it can't relaunch itself"),
    ("off", "typed", "launch r1 has recycle_at_limit off, so it can't relaunch itself"),
    ("off", "preset", "launch r1 has recycle_at_limit off, so it can't relaunch itself"),
    ("off", "defaults", "launch r1 has recycle_at_limit off, so it can't relaunch itself"),
    ("off", "left-out", "launch r1 holds recycle_at_limit off, so it can't relaunch itself"),
    ("compact", "preset", "launch r1 was launched with recycle_at_limit compact, which no "
                          "longer acts, so it can't relaunch itself")])
@pytest.mark.parametrize("dry_run", [False, True])
def test_a_launch_that_opted_out_refuses_the_self_arm(conn, tmp_path, value, source, words,
                                                      dry_run):
    unset_recycle(conn, value, source)
    slots_api = FakeSlots()
    with pytest.raises(relaunch.Refused) as refused:
        arm(conn, handoff(tmp_path), slots_api=slots_api, dry_run=dry_run)
    assert refused.value.code == "no-self-recycle" and refused.value.exit_code == 3
    assert refused.value.problem == words
    assert refused.value.hint == ("finish the work and stop; a launch with recycle_at_limit "
                                  "relaunch can recycle itself")
    nothing_written(conn, slots_api)


@pytest.mark.parametrize("dry_run", [False, True])
def test_an_older_scratch_row_set_to_relaunch_refuses_the_self_arm(conn, tmp_path,
                                                                    dry_run):
    # Recorded before a scratch launch was refused recycle_at_limit = relaunch.
    set_values(conn, scratch=True)
    slots_api = FakeSlots()
    with pytest.raises(relaunch.Refused) as refused:
        arm(conn, handoff(tmp_path), slots_api=slots_api, dry_run=dry_run)
    assert refused.value.code == "no-self-recycle" and refused.value.exit_code == 3
    assert refused.value.problem == ("launch r1 works in a scratch folder, and a scratch "
                                     "launch can't recycle itself")
    assert refused.value.hint == ("finish the work and stop; set recycle_at_limit off, or "
                                  "launch in a directory")
    nothing_written(conn, slots_api)


def test_a_scratch_row_held_off_by_the_launcher_is_refused_for_its_scratch(conn, tmp_path):
    # A [defaults] relaunch the launcher held off on a scratch names the scratch.
    unset_recycle(conn, "off", "left-out")
    set_values(conn, scratch=True)
    with pytest.raises(relaunch.Refused) as refused:
        arm(conn, handoff(tmp_path))
    assert refused.value.code == "no-self-recycle"
    assert "works in a scratch folder" in refused.value.problem


@pytest.mark.parametrize("mark", [None, "off", ""])
def test_a_relaunch_launch_warned_at_no_mark_may_still_recycle_itself(conn, tmp_path, mark):
    # Never told, since no mark is set, but its self relaunch is armed and accepted.
    row = store.get(conn, "r1")
    values = {k: v for k, v in row.values.items() if k != "warn_at"}
    if mark is not None:
        values["warn_at"] = mark
    conn.execute("UPDATE launches SET values_json = ? WHERE request_id = 'r1'",
                 (json.dumps(values),))
    assert arm(conn, handoff(tmp_path)).data["outcome"] == "armed"


def test_a_slot_check_comes_before_the_self_recycle_gate(tmp_path):
    conn = store.connect(tmp_path / "launcher.db")
    launched(conn, target_name="terminal", recycle=None)
    with pytest.raises(relaunch.Refused) as refused:
        arm(conn, handoff(tmp_path))
    assert refused.value.code == "not-slot"


def test_a_directors_call_needs_no_self_recycle(conn):
    unset_recycle(conn, None)
    result = call(conn, follow=False)
    assert result.data["outcome"] == "started"


# -- the model pin ------------------------------------------------------------------------


class PinSessions:
    """sessions' `find` and `records_back`, the newest request naming `model`."""

    def __init__(self, model):
        self.model, self.asked = model, []

    def find(self, harness, session_id, *, root=None):
        self.asked.append(session_id)
        return SimpleNamespace(hits=(SimpleNamespace(source="s0", compressed=False),))

    def records_back(self, source, *, kinds=None):
        return iter([SimpleNamespace(model=self.model, response_model=None, time=1.0)])


def drop_model(conn):
    row = store.get(conn, "r1")
    values = {k: v for k, v in row.values.items() if k != "model"}
    conn.execute("UPDATE launches SET values_json = ? WHERE request_id = 'r1'",
                 (json.dumps(values),))


@pytest.mark.parametrize("dry_run", [False, True])
def test_the_arm_says_the_model_the_relaunch_comes_back_on(conn, tmp_path, dry_run):
    drop_model(conn)
    seen = PinSessions("claude-fable-5-2")
    result = arm(conn, handoff(tmp_path), sessions=seen, dry_run=dry_run)
    assert (result.data["model"], result.data["model_how"]) == ("claude-fable-5-2", "pinned")
    assert seen.asked == [SID]
    if not dry_run:
        assert "on claude-fable-5-2 (pinned from your transcript)." in " ".join(result.lines)


def test_the_armed_text_names_the_default_model_when_none_is_read(conn, tmp_path):
    drop_model(conn)
    result = arm(conn, handoff(tmp_path), sessions=None)
    assert ("on the harness's default model (default: no-sessions)."
            in " ".join(result.lines))


def test_the_arm_of_a_row_naming_a_model_reads_no_transcript(conn, tmp_path):
    seen = PinSessions("claude-fable-5-2")
    result = arm(conn, handoff(tmp_path), sessions=seen)
    assert (result.data["model"], result.data["model_how"]) == ("opus", "row")
    assert seen.asked == []


@pytest.mark.parametrize("dry_run", [False, True])
def test_the_call_says_the_model_the_relaunch_comes_back_on(conn, dry_run):
    drop_model(conn)
    result = call(conn, follow=False, dry_run=dry_run, sessions=None)
    assert (result.data["model"], result.data["model_how"]) == (None, "default:no-sessions")


# -- the launch check ---------------------------------------------------------------------


def refusing(checks):
    checks.refusal = SimpleNamespace(code="identity-taken", problem="identity planner is "
                                     "held by claude session x", hint="pick another")


@pytest.mark.parametrize("dry_run", [False, True])
def test_a_self_arm_whose_launch_would_be_refused_touches_nothing(conn, tmp_path, checks,
                                                                  dry_run):
    refusing(checks)
    slots_api = FakeSlots()
    with pytest.raises(relaunch.Refused) as refused:
        arm(conn, handoff(tmp_path), slots_api=slots_api, dry_run=dry_run)
    assert refused.value.code == "launch-check" and refused.value.exit_code == 3
    assert "(identity-taken): identity planner is held" in refused.value.problem
    nothing_written(conn, slots_api)


def test_the_arm_checks_its_own_launch_replacing_its_session_on_its_pin(conn, tmp_path,
                                                                        checks):
    drop_model(conn)
    arm(conn, handoff(tmp_path), sessions=PinSessions("claude-fable-5-2"))
    [asked] = checks.asked
    assert asked.replacing == SID and asked.model_pin == "claude-fable-5-2"
    assert asked.respawn and asked.slot == "3" and asked.relaunch_of == "r1"
    assert asked.handoff == str(handoff(tmp_path))


def test_a_dry_run_prints_the_model_and_the_checks_verdict(conn, tmp_path):
    result = arm(conn, handoff(tmp_path), dry_run=True)
    assert result.lines[1] == "it would come back on opus (the row's); its launch check passes"
    assert result.data["launch_check"] == "passes"
    called = call(conn, dry_run=True)
    assert called.lines[1] == "it would come back on opus (the row's); its launch check passes"


@pytest.mark.parametrize("dry_run", [False, True])
def test_a_directors_call_whose_launch_would_be_refused_touches_nothing(conn, checks,
                                                                        dry_run):
    refusing(checks)
    slots_api = FakeSlots()
    with pytest.raises(relaunch.Refused) as refused:
        call(conn, slots_api=slots_api, dry_run=dry_run)
    assert refused.value.code == "launch-check"
    assert checks.asked[0].director and checks.asked[0].handoff == GIVEN["path"]
    nothing_written(conn, slots_api)


def test_a_repair_whose_launch_would_be_refused_writes_nothing(conn, checks):
    failed = ended(conn, "relaunch-failed", events=("exit",))
    refusing(checks)
    slots_api = FakeSlots(shown=slot_view())
    with pytest.raises(relaunch.Refused) as refused:
        repair(conn, failed.run_id, slots_api=slots_api)
    assert refused.value.code == "launch-check"
    assert "repair can be repeated" in refused.value.hint
    assert len(runs(conn)) == 1 and slots_api.started == []
    [asked] = checks.asked
    assert asked.replacing is None and asked.hold == failed.run_id


def test_a_repair_checks_its_launch_on_the_original_runs_pin(conn, checks):
    drop_model(conn)
    failed = ended(conn, "relaunch-failed", events=("exit",))
    store.add_run_event(conn, failed.run_id, "model", {"model": "claude-fable-5-2",
                                                       "how": "pinned", "read": None})
    repair(conn, failed.run_id)
    assert checks.asked[0].model_pin == "claude-fable-5-2"


# -- the handoff --------------------------------------------------------------------------


def _missing(tmp_path):
    return tmp_path / "nowhere.md"


def _handoff_dir(tmp_path):
    (tmp_path / "dir").mkdir()
    return tmp_path / "dir"


def _empty(tmp_path):
    return handoff(tmp_path, "")


def _blank(tmp_path):
    return handoff(tmp_path, " \n\t\n")


def _not_utf8(tmp_path):
    path = tmp_path / "handoff.md"
    path.write_bytes(b"state of the work \xff\xfe next step")
    return path


def _too_big(tmp_path):
    return handoff(tmp_path, "x" * (relaunch.HANDOFF_CAP + 1))


def _fifo(tmp_path):
    path = tmp_path / "pipe"
    os.mkfifo(path)
    return path


@pytest.mark.parametrize("make, words", [
    (_missing, "can't be read"),
    (_handoff_dir, "is not a regular file"),
    pytest.param(_fifo, "is not a regular file",
                 marks=pytest.mark.skipif(sys.platform == "win32",
                                          reason="Windows: no named pipe made by mkfifo")),
    (_empty, "is empty"),
    (_blank, "is blank"),
    (_not_utf8, "is not UTF-8 text"),
    (_too_big, f"bytes, past the {64 * 1024} a relaunch carries"),
])
def test_a_handoff_that_is_not_a_readable_nonempty_small_file_is_refused(conn, tmp_path,
                                                                         make, words):
    slots_api = FakeSlots()
    with pytest.raises(relaunch.Refused) as caught:
        arm(conn, make(tmp_path), slots_api=slots_api)
    assert caught.value.code == "handoff" and caught.value.exit_code == 3
    assert words in caught.value.problem
    nothing_written(conn, slots_api)


def test_a_handoff_at_the_cap_is_taken(conn, tmp_path):
    path = handoff(tmp_path, "x" * relaunch.HANDOFF_CAP)
    assert arm(conn, path).data["outcome"] == "armed"


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="needs a file mode "
                    "that denies reading")
def test_a_handoff_that_cannot_be_opened_is_refused(conn, tmp_path):
    path = handoff(tmp_path)
    path.chmod(0)
    try:
        with pytest.raises(relaunch.Refused) as caught:
            arm(conn, path)
    finally:
        path.chmod(0o600)
    assert caught.value.code == "handoff" and "can't be read" in caught.value.problem


def test_a_handoff_written_before_the_session_began_is_stale(conn, tmp_path):
    path = handoff(tmp_path)
    seen = store.now()
    conn.execute("UPDATE session_ids SET seen_at = ?", (seen,))
    before = store.parse_time(seen).timestamp() - 30
    os.utime(path, (before, before))
    slots_api = FakeSlots()
    with pytest.raises(relaunch.Refused) as caught:
        arm(conn, path, slots_api=slots_api)
    assert caught.value.code == "handoff" and "it is stale" in caught.value.problem
    nothing_written(conn, slots_api)


@pytest.mark.parametrize("session_id", [None, "never-seen"])
def test_with_no_seen_time_the_stale_check_reads_the_launchs_own_time(conn, tmp_path,
                                                                     session_id):
    path = handoff(tmp_path)
    made = store.now()
    conn.execute("UPDATE launches SET created_at = ? WHERE request_id = 'r1'", (made,))
    row = store.get(conn, "r1")
    before = store.parse_time(made).timestamp() - 30
    os.utime(path, (before, before))
    with pytest.raises(relaunch.Refused) as caught:
        relaunch.check_handoff(str(path), conn, row, session_id)
    assert caught.value.code == "handoff" and "it is stale" in caught.value.problem
    after = store.parse_time(made).timestamp() + 30
    os.utime(path, (after, after))
    assert relaunch.check_handoff(str(path), conn, row, session_id) == path


def test_the_stale_check_reads_the_sessions_current_id(conn, tmp_path):
    # Written after the launch's first id but before a clear gave it a new one.
    path = handoff(tmp_path)
    written = path.stat().st_mtime
    store.learn_session(conn, "r1", CLEARED, "clear")
    later = store.stamp(datetime.fromtimestamp(written + 60, timezone.utc))
    conn.execute("UPDATE session_ids SET seen_at = ? WHERE session_id = ?", (later, CLEARED))
    with pytest.raises(relaunch.Refused) as caught:
        arm(conn, path, session=FakeSession(session_id=CLEARED))
    assert "stale" in caught.value.problem


class BeganSessions:
    """sessions' `find` and `records`: the id's main transcript, whose first records have
    no time and then `first`, beside a subagent's that began earlier."""

    def __init__(self, first):
        self.first, self.asked = first, []

    def find(self, harness, session_id, *, root=None):
        self.asked.append(session_id)
        return SimpleNamespace(hits=(
            SimpleNamespace(source=SimpleNamespace(name="agent", agent_id="a1"),
                            compressed=False),
            SimpleNamespace(source=SimpleNamespace(name="main", agent_id=None),
                            compressed=False)))

    def records(self, source, *, kinds=None):
        if source.name == "agent":
            return iter([SimpleNamespace(time=self.first - 3600)])
        return iter([SimpleNamespace(time=object()),  # sessions' UNKNOWN
                     SimpleNamespace(time=self.first), SimpleNamespace(time=self.first + 9)])


def test_an_id_the_launch_never_learned_began_at_its_transcripts_first_record(conn,
                                                                             tmp_path):
    # A session found by its process: the stale test reads when its own transcript began,
    # not when the launch was made.
    path = handoff(tmp_path)
    written = path.stat().st_mtime
    conn.execute("UPDATE launches SET created_at = ? WHERE request_id = 'r1'",
                 (store.stamp(datetime.fromtimestamp(written - 3600, timezone.utc)),))
    row = store.get(conn, "r1")
    later = BeganSessions(written + 60)
    with pytest.raises(relaunch.Refused) as caught:
        relaunch.check_handoff(str(path), conn, row, CLEARED, sessions=later)
    assert "stale" in caught.value.problem and later.asked == [CLEARED]
    assert relaunch.check_handoff(str(path), conn, row, CLEARED,
                                  sessions=BeganSessions(written - 60)) == path


@pytest.mark.parametrize("sessions", [None, "unread"])
def test_with_no_transcript_read_an_unlearned_id_began_with_the_launch(conn, tmp_path,
                                                                       sessions):
    path = handoff(tmp_path)
    written = path.stat().st_mtime
    conn.execute("UPDATE launches SET created_at = ? WHERE request_id = 'r1'",
                 (store.stamp(datetime.fromtimestamp(written + 60, timezone.utc)),))
    row = store.get(conn, "r1")
    if sessions == "unread":
        sessions = SimpleNamespace(find=lambda *a, **k: (_ for _ in ()).throw(OSError("no")))
    with pytest.raises(relaunch.Refused) as caught:
        relaunch.check_handoff(str(path), conn, row, CLEARED, sessions=sessions)
    assert "stale" in caught.value.problem


def test_a_relative_handoff_is_read_from_the_working_dir(conn, tmp_path):
    handoff(tmp_path)
    row = store.get(conn, "r1")
    found = relaunch.check_handoff("handoff.md", conn, row, SID, cwd=str(tmp_path))
    assert found == tmp_path / "handoff.md"


def test_with_notes_installed_the_handoff_must_be_in_the_launchs_dir(conn, tmp_path,
                                                                        monkeypatch):
    handoff_dir = tmp_path / "handoffs"
    handoff_dir.mkdir()
    available = relaunch.modules.available
    monkeypatch.setattr(relaunch.modules, "available",
                        lambda name: name == "notes" or available(name))
    monkeypatch.setattr(relaunch.handoffs, "handoff_dir_of_row",
                        lambda row, create=True: handoff_dir)
    monkeypatch.setattr(relaunch.handoffs, "handoff_dir",
                        lambda cwd, **kw: handoff_dir)
    with pytest.raises(relaunch.Refused) as caught:
        arm(conn, handoff(tmp_path))
    assert caught.value.code == "handoff"
    assert "not in this launch's handoff folder" in caught.value.problem
    assert arm(conn, handoff(handoff_dir)).data["outcome"] == "armed"


def test_with_notes_installed_a_launch_with_no_notes_dir_is_refused(conn, tmp_path,
                                                                    monkeypatch):
    # A launch with no notes directory has no handoff folder, so its session can't recycle
    # itself: the self arm is refused before a handoff is read from anywhere.
    available, load = relaunch.modules.available, relaunch.modules.load
    homeless = SimpleNamespace(state=relaunch.modules.PRESENT, ok=True, reason="",
                               api=SimpleNamespace(handoffs_dir=lambda path, *, create=False,
                                                   override=None: None))
    monkeypatch.setattr(relaunch.modules, "available",
                        lambda name: name == "notes" or available(name))
    monkeypatch.setattr(relaunch.modules, "load", lambda name, interface=None:
                        homeless if name == "notes" else load(name, interface=interface))
    with pytest.raises(relaunch.Refused) as caught:
        arm(conn, handoff(tmp_path))
    assert caught.value.code == "no-self-recycle"
    assert caught.value.problem == ("launch r1 has no notes directory (no notes_dir and none "
                                    "for /work), so it has no handoffs/ to read from")
    assert caught.value.hint.endswith("launch it with notes_dir set, or in a folder notes "
                                      "keeps notes for")
    assert not relaunch.handoffs.own_handoffs_dir(create=False).exists()


# -- subagents ----------------------------------------------------------------------------


@pytest.mark.parametrize("entries, complete", [
    ([agent()], True),
    ([agent("teammate", "waiting")], True),
    ([agent(state="unknown")], True),
    ([], False),
])
def test_a_live_subagent_or_an_unread_agent_list_refuses_the_arm(conn, tmp_path, entries,
                                                                 complete):
    slots_api = FakeSlots()
    with pytest.raises(relaunch.Refused) as caught:
        arm(conn, handoff(tmp_path), slots_api=slots_api,
            session=FakeSession(agents=entries, complete=complete))
    assert caught.value.code == "subagents" and caught.value.exit_code == 3
    nothing_written(conn, slots_api)


@pytest.mark.parametrize("entry", [agent("shell"), agent(final=True),
                                   agent(state="done")])
def test_a_shell_or_a_finished_agent_never_refuses(conn, tmp_path, entry):
    result = arm(conn, handoff(tmp_path), session=FakeSession(agents=[entry]))
    assert result.data["outcome"] == "armed"


# -- what relaunch is offered for -----------------------------------------------------------


def test_without_slots_relaunch_is_not_offered(conn, tmp_path, monkeypatch):
    monkeypatch.setattr(relaunch.slots, "api", lambda: None)
    monkeypatch.setattr(target.slots, "api", lambda: None)
    with pytest.raises(relaunch.Refused) as caught:
        relaunch.arm_self(str(handoff(tmp_path)), conn=conn, turns=FakeTurns(FakeSession()),
                          settings=SETTINGS, caller_env=test_env())
    assert caught.value.code == "no-slots" and "not installed" in caught.value.problem


def test_slots_that_do_not_run_here_refuse(conn, tmp_path):
    slots_api = FakeSlots(ok=False, why="no tmux")
    with pytest.raises(relaunch.Refused) as caught:
        arm(conn, handoff(tmp_path), slots_api=slots_api)
    assert caught.value.code == "no-slots" and "no tmux" in caught.value.problem
    nothing_written(conn, slots_api)


def test_a_launch_not_in_a_slot_is_refused(tmp_path):
    conn = store.connect(tmp_path / "launcher.db")
    launched(conn, target_name="terminal")
    with pytest.raises(relaunch.Refused) as caught:
        arm(conn, handoff(tmp_path))
    conn.close()
    assert caught.value.code == "not-slot" and "runs in its terminal" in caught.value.problem


def test_a_harness_turns_cannot_exit_is_refused(conn, tmp_path):
    session = FakeSession(capabilities=())
    with pytest.raises(relaunch.Refused) as caught:
        arm(conn, handoff(tmp_path), session=session)
    assert caught.value.code == "no-exit"
    assert session.closed == 1


def test_a_session_that_is_not_live_is_refused(conn):
    with pytest.raises(relaunch.Refused) as caught:
        call(conn, turns=FakeTurns(None))
    assert caught.value.code == "not-live" and "resume it" in caught.value.hint


def test_the_target_finders_refusals_pass_through(conn, tmp_path):
    with pytest.raises(target.NotLaunched):
        arm(conn, handoff(tmp_path), session=FakeSession(session_id="someone-else"))


# -- one open run -------------------------------------------------------------------------


def test_an_open_run_whose_job_runs_refuses_naming_it(conn, tmp_path):
    other = store.insert_run(conn, kind="relaunch", mode="director", request_id="r1",
                             session_id=SID, by="boss", job="slots:relaunch-live")
    slots_api = FakeSlots(alive={"relaunch-live"})
    with pytest.raises(store.RunOpen) as caught:
        arm(conn, handoff(tmp_path), slots_api=slots_api)
    assert caught.value.run.run_id == other.run_id
    assert caught.value.exit_code == 3 and other.run_id in str(caught.value)
    nothing_written(conn, slots_api, before=1)


def test_an_open_run_whose_job_is_gone_is_ended_and_the_arm_goes_on(conn, tmp_path):
    stale = store.insert_run(conn, kind="relaunch", mode="self", request_id="r1",
                             session_id=SID, by="planner", job="slots:relaunch-dead",
                             at=LONG_AGO)
    result = arm(conn, handoff(tmp_path))
    assert result.data["outcome"] == "armed"
    old = store.get_run(conn, stale.run_id)
    assert (old.outcome, old.word) == ("error", "job-gone")


def test_a_run_opened_after_the_early_check_still_loses_at_insert(conn, tmp_path,
                                                                 monkeypatch):
    store.insert_run(conn, kind="exit", mode="director", request_id="r1", session_id=SID,
                     by="boss", job="slots:exit-live")
    monkeypatch.setattr(relaunch, "_no_open_run", lambda *a: None)
    slots_api = FakeSlots(alive={"exit-live"})
    with pytest.raises(store.RunOpen):
        arm(conn, handoff(tmp_path), slots_api=slots_api)
    nothing_written(conn, slots_api, before=1)


# -- a job that does not start -----------------------------------------------------------------


@pytest.mark.parametrize("slots_api, words", [
    (FakeSlots(exec_state="failed", exec_line="failed: cwd: no such folder"), "failed: cwd"),
    (FakeSlots(start_error=FakeSlots.SlotsError("job-running")), "job-running"),
])
def test_a_job_that_does_not_start_ends_the_run_not_started(conn, tmp_path, slots_api,
                                                            words):
    result = arm(conn, handoff(tmp_path), slots_api=slots_api)
    assert result.exit_code == 1 and result.data["outcome"] == "not-started"
    run = result.run
    assert not run.open and run.outcome == "not-started" and words in run.detail
    assert [e.kind for e in store.run_events(conn, run.run_id)] == ["asked-in", "ended"]
    assert words in result.lines[0]
    # The run is not left open: the session can arm again at once.
    assert arm(conn, handoff(tmp_path)).data["outcome"] == "armed"


def test_a_job_script_not_installed_ends_the_run_not_started(conn, tmp_path, monkeypatch):
    def missing(name):
        raise FileNotFoundError(f"{name} is not installed in this environment")

    monkeypatch.setattr(relaunch.paths, "script", missing)
    slots_api = FakeSlots()
    result = arm(conn, handoff(tmp_path), slots_api=slots_api)
    assert result.exit_code == 1 and "is not installed" in result.run.detail
    assert slots_api.started == []


def test_an_unconfirmed_start_counts_as_started(conn, tmp_path):
    result = arm(conn, handoff(tmp_path), slots_api=FakeSlots(exec_state="unconfirmed"))
    assert result.exit_code == 0 and result.run.open


# -- the director's call --------------------------------------------------------------------


def test_a_directors_call_writes_its_run_and_starts_its_job(conn):
    slots_api = FakeSlots()
    result = call(conn, slots_api=slots_api, session=FakeSession(number=7), follow=False)
    assert result.exit_code == 0 and result.data["outcome"] == "started"
    run = result.run
    assert (run.mode, run.actor, run.handoff_path) == ("director", "boss", GIVEN["path"])
    assert run.turn_number == 7 and run.job == f"slots:relaunch-{run.run_id}"
    [job] = slots_api.started
    assert job.argv == [str(SCRIPT), "relaunch", run.run_id]
    assert f"--status {run.run_id}" in result.lines[0]


def test_a_director_names_the_session_by_its_bound_comms_name(conn):
    result = call(conn, "planner@work", comms=FakeComms(bound={"planner@work": SID}),
                  follow=False)
    assert result.run.session_id == SID


@pytest.mark.parametrize("comms, code, exit_code", [
    (FakeComms(), "not-bound", 3),
    (FakeComms(error=DaemonOffline("daemon down")), "comms-offline", 75),
    (FakeComms(error=RuntimeError("bad answer")), "comms-failed", 1),
])
def test_a_name_comms_cannot_turn_into_a_session_is_refused(conn, comms, code, exit_code):
    slots_api = FakeSlots()
    with pytest.raises(relaunch.Refused) as caught:
        call(conn, "nobody", comms=comms, slots_api=slots_api)
    assert caught.value.code == code and caught.value.exit_code == exit_code
    nothing_written(conn, slots_api)


@pytest.mark.parametrize("which", ["0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d",
                                   "0A1B2C3D-4E5F-4A6B-8C7D-9E0F1A2B3C4D"])
def test_an_unknown_session_id_is_not_launched_and_comms_is_never_asked(conn, which):
    class Unasked(FakeComms):
        def session_of(self, identity):
            raise AssertionError("comms was asked about a session id")

    slots_api = FakeSlots()
    with pytest.raises(target.NotLaunched):
        call(conn, which, comms=Unasked(), slots_api=slots_api)
    nothing_written(conn, slots_api)


def test_a_session_id_the_launch_never_learned_is_found_by_its_claude_process(conn,
                                                                            tmp_path):
    class Unasked(FakeComms):
        def session_of(self, identity):
            raise AssertionError("comms was asked about a session id")

    ident = proc.identity(os.getppid())
    conn.execute("UPDATE launches SET pid = ?, pid_started = ?", (ident.pid, ident.started))
    before = store.session_ids(conn, "r1")
    # The unlearned id began with the launch, just made: its handoff is written after.
    later = handoff(tmp_path, name="after.md")
    began = store.parse_time(store.get(conn, "r1").created_at).timestamp()
    os.utime(later, (began + 1, began + 1))
    result = call(conn, CLEARED, session=FakeSession(session_id=CLEARED), comms=Unasked(),
                  follow=False, handoff=str(later))
    assert result.run.request_id == "r1" and result.run.session_id == CLEARED
    assert store.session_ids(conn, "r1") == before


def test_a_name_that_is_not_a_session_id_goes_to_comms_even_when_a_launch_holds_it(tmp_path):
    conn = store.connect(tmp_path / "launcher.db")
    launched(conn, request_id="r1", session_id="planner")
    launched(conn, request_id="r2", session_id=SID)
    try:
        result = call(conn, "planner", comms=FakeComms(bound={"planner": SID}),
                      follow=False)
    finally:
        conn.close()
    assert result.run.request_id == "r2" and result.run.session_id == SID


@pytest.mark.parametrize("text, shaped", [
    (SID, True), (SID.upper(), True), ("planner", False), ("planner@work", False),
    (SID.replace("-", ""), False), ("{" + SID + "}", False), (SID + "x", False),
    ("urn:uuid:" + SID, False), ("", False),
])
def test_what_reads_as_a_session_id(text, shaped):
    assert target.session_id_shaped(text) is shaped


def test_without_comms_there_is_no_directors_call(conn):
    with pytest.raises(relaunch.Refused) as caught:
        relaunch.call_director(SID, conn=conn, comms=None, settings=SETTINGS)
    assert caught.value.code == "no-comms" and "--self" in caught.value.hint


@pytest.mark.parametrize("caller", [None, "", RuntimeError("socket gone")])
def test_a_caller_with_no_proven_identity_is_refused(conn, caller):
    with pytest.raises(relaunch.Refused) as caught:
        call(conn, comms=FakeComms(caller=caller))
    assert caught.value.code == "no-identity"


@pytest.mark.parametrize("scope, caller, code", [
    (None, "planner", "self"),
    ("work", "planner@work", "self"),
    # The global planner is not the planner of scope work: it is no director either.
    ("work", "planner", "not-director"),
])
def test_the_caller_as_its_own_target_is_refused(tmp_path, scope, caller, code):
    conn = store.connect(tmp_path / "launcher.db")
    launched(conn, scope=scope)
    with pytest.raises(relaunch.Refused) as caught:
        call(conn, comms=FakeComms(caller=caller))
    conn.close()
    assert caught.value.code == code


@pytest.mark.parametrize("directors, scope, caller, allowed", [
    (("boss",), None, "boss", True),
    # A plain director name is read in the target launch's own scope.
    (("boss",), None, "boss@work", False),
    (("boss",), "work", "boss@work", True),
    (("boss",), "work", "boss", False),
    (("boss",), "work", "boss@home", False),
    # A director named with a scope admits that qualified name only.
    (("boss@work",), None, "boss@work", True),
    (("boss@work",), None, "boss", False),
    (("boss@work",), None, "boss@home", False),
    (("boss@work",), "home", "boss@home", False),
    (("boss@global",), None, "boss", True),
    (("boss@global",), "work", "boss", True),
    (("boss@global",), None, "boss@work", False),
    (("boss@work", "boss"), None, "boss@home", False),
    (("boss@work", "boss"), "home", "boss@home", True),
    (("boss",), None, "intruder", False),
    (("boss",), None, "intruder@boss", False),
    ((), None, "boss", False),
])
def test_only_a_director_the_launch_named_may_call(tmp_path, directors, scope, caller,
                                                    allowed):
    conn = store.connect(tmp_path / "launcher.db")
    launched(conn, directors=directors, scope=scope)
    slots_api = FakeSlots()
    try:
        if allowed:
            assert call(conn, comms=FakeComms(caller=caller), slots_api=slots_api,
                        follow=False).exit_code == 0
        else:
            with pytest.raises(relaunch.Refused) as caught:
                call(conn, comms=FakeComms(caller=caller), slots_api=slots_api,
                     follow=False)
            assert caught.value.code == "not-director"
            nothing_written(conn, slots_api)
    finally:
        conn.close()


class PolicyComms(FakeComms):
    """comms with policy directors: `policy` is what `policy_directors()` answers (the
    names provisioned now, qualified), or an exception it raises."""

    def __init__(self, policy=("fleet-lead",), **kw):
        super().__init__(**kw)
        self.policy, self.reads = policy, 0

    def policy_directors(self):
        self.reads += 1
        if isinstance(self.policy, Exception):
            raise self.policy
        return tuple(self.policy)


@pytest.mark.parametrize("named, policy, scope, caller, allowed", [
    ((), ("fleet-lead",), None, "fleet-lead", True),
    # A policy name is comms' qualified spelling: never read in the target's scope.
    ((), ("fleet-lead",), "work", "fleet-lead", True),
    ((), ("fleet-lead",), "work", "fleet-lead@work", False),
    ((), ("lead@ops",), "work", "lead@ops", True),
    ((), ("lead@ops",), None, "lead", False),
    (("boss",), ("fleet-lead",), "work", "boss@work", True),
    (("boss",), (), None, "fleet-lead", False),
])
def test_is_director_takes_the_policy_names_as_their_own_list(named, policy, scope, caller,
                                                              allowed):
    got = relaunch.is_director(FakeComms(), caller, list(named), scope, policy=policy)
    assert got is allowed


@pytest.mark.parametrize("scope, caller", [(None, "fleet-lead"), ("work", "fleet-lead")])
def test_a_policy_director_may_call_a_seat_with_no_director_of_its_own(tmp_path, scope,
                                                                        caller):
    conn = store.connect(tmp_path / "launcher.db")
    launched(conn, directors=(), scope=scope)
    comms = PolicyComms(caller=caller)
    try:
        assert call(conn, comms=comms, slots_api=FakeSlots(),
                    follow=False).exit_code == 0
        assert comms.reads == 1
    finally:
        conn.close()


@pytest.mark.parametrize("launch, policy", [
    ({"takes_policy_directors": False}, ("fleet-lead",)),
    ({"identity": None}, ("fleet-lead",)),
    ({}, OSError("config unreadable")),
    # Not provisioned: comms' policy_directors() leaves the name out.
    ({}, ()),
], ids=["opted-out", "no-comms-identity", "unreadable", "unprovisioned"])
def test_a_policy_director_is_refused_where_the_policy_does_not_reach(tmp_path, launch,
                                                                      policy):
    conn = store.connect(tmp_path / "launcher.db")
    launched(conn, directors=(), **launch)
    slots_api = FakeSlots()
    try:
        with pytest.raises(relaunch.Refused) as caught:
            call(conn, comms=PolicyComms(policy=policy, caller="fleet-lead"),
                 slots_api=slots_api, follow=False)
        assert caught.value.code == "not-director"
        assert "policy director" in caught.value.hint
        nothing_written(conn, slots_api)
    finally:
        conn.close()


def test_an_opted_out_seat_keeps_its_own_director(tmp_path):
    conn = store.connect(tmp_path / "launcher.db")
    launched(conn, directors=("fleet-lead",), takes_policy_directors=False)
    try:
        assert call(conn, comms=PolicyComms(caller="fleet-lead"), slots_api=FakeSlots(),
                    follow=False).exit_code == 0
    finally:
        conn.close()


@pytest.mark.parametrize("kind", ["warm", "fresh"])
def test_a_session_whose_cache_is_warm_is_refused_mail_it(conn, kind):
    cache, slots_api = FakeCache(kind), FakeSlots()
    with pytest.raises(relaunch.Refused) as caught:
        call(conn, cache=cache, slots_api=slots_api)
    assert caught.value.code == "warm" and caught.value.hint == "mail it"
    assert cache.asked == [("claude", SID)]
    nothing_written(conn, slots_api)


def test_the_warm_check_reads_the_cache_under_the_launchs_own_config_dir(tmp_path):
    class Rooted(FakeCache):
        def __init__(self):
            super().__init__("warm")
            self.roots = []

        def read(self, harness, session_id, **options):
            self.roots.append(options)
            return super().read(harness, session_id)

        @staticmethod
        def projects_root(env):
            return str(Path(env["CLAUDE_CONFIG_DIR"]) / "projects")

    conn = store.connect(tmp_path / "rooted.db")
    try:
        launched(conn, base_env={"CLAUDE_CONFIG_DIR": "/seat"})
        cache = Rooted()
        with pytest.raises(relaunch.Refused) as caught:
            call(conn, cache=cache, slots_api=FakeSlots())
        assert caught.value.code == "warm"
        assert cache.roots == [{"projects_root": str(Path("/seat") / "projects")}]
    finally:
        conn.close()


@pytest.mark.parametrize("cache", [FakeCache("cold"), FakeCache(error=OSError("no store"))])
def test_a_cold_or_unread_cache_leaves_the_call(conn, cache):
    assert call(conn, cache=cache, follow=False).exit_code == 0


@pytest.mark.parametrize("session, slots_api, word", [
    (FakeSession(turn_open=True), FakeSlots(), "turn"),
    (FakeSession(agents=[agent()]), FakeSlots(), "subagents"),
    (FakeSession(), FakeSlots(pane=SimpleNamespace(pane_id="%9", pane_in_mode=True,
                                                   client_activity=None,
                                                   pane_activity=None)), "person"),
])
def test_a_hold_now_ends_the_call_held_with_nothing_written(conn, session, slots_api, word):
    result = call(conn, session=session, slots_api=slots_api)
    assert result.exit_code == 75 and result.run is None
    assert result.data["outcome"] == "held" and result.data["word"] == word
    assert result.lines[0].startswith(f"held: {word}: ")
    nothing_written(conn, slots_api)


def test_a_dry_run_call_writes_nothing(conn):
    slots_api = FakeSlots()
    result = call(conn, slots_api=slots_api, dry_run=True)
    assert result.exit_code == 0 and result.data["outcome"] == "dry-run"
    assert result.data["handoff"] == GIVEN["path"]
    assert result.lines[0].endswith(f"handoff {GIVEN['path']}")
    nothing_written(conn, slots_api)


# -- the held words and an endpoint that doesn't judge --------------------------------------


def judging(**kw):
    """A session whose endpoint judges stale subagents."""
    return FakeSession(capabilities=("exit", relaunch.STALE_AGENTS), **kw)


def test_the_held_words_name_a_live_subagent_with_its_last_write_and_stale_time(
        conn, monkeypatch):
    monkeypatch.setattr(relaunch.quiet, "turns_stale_after_s", lambda: 3600.0)
    wrote = datetime.now(timezone.utc).timestamp() - 1500
    session = judging(agents=[agent(state="waiting", description="build check",
                                    last_write_at=wrote)])
    result = call(conn, session=session)
    assert result.exit_code == 75 and result.data["word"] == "subagents"
    stale_at = relaunch.quiet._shown(wrote + 3600.0)
    line = result.lines[0]
    assert line.startswith('held: subagents: 1 still working: "build check" (subagent, '
                           'waiting, last wrote 25 min ago, reads stale at '
                           f"{stale_at}); keep-warm is off")
    assert result.data["detail"] in line
    assert line.count("Don't message the session or end its shells: either wakes it") == 1


def test_the_held_words_say_keep_warm_is_off_for_the_session(conn):
    result = call(conn, session=judging(agents=[agent()]))
    assert "keep-warm is off for this session, so nothing kept it warm" in result.lines[0]


def test_the_held_words_say_keep_warm_should_have_kept_it_warm(tmp_path):
    conn = store.connect(tmp_path / "warm.db")
    try:
        launched(conn, keep_warm="on")
        result = call(conn, session=judging(agents=[agent()]))
        assert result.lines[0].endswith(
            '"a1" (subagent, running); keep-warm should have kept the session warm; '
            "nothing was done. "
            "Next: run the relaunch again once they finish, or after the stale time each "
            "one names. Don't message the session or end its shells: either wakes it; if "
            "the session went cold while one of these was still writing, send this, with "
            "its session or run id, to the launcher's owner too")
        assert result.data["next"] in result.lines[0]
    finally:
        conn.close()


@pytest.mark.parametrize("entries", [
    [agent(state="waiting")],
    [agent(state="waiting"), agent(state="waiting"), agent(kind="shell")],
])
def test_an_endpoint_that_does_not_judge_held_by_waiting_subagents_is_refused(
        conn, entries):
    slots_api = FakeSlots()
    with pytest.raises(relaunch.Refused) as caught:
        call(conn, session=FakeSession(agents=entries, complete=True), slots_api=slots_api)
    refused = caught.value
    count = sum(1 for a in entries if a.kind == "subagent")
    assert refused.code == "old-endpoint" and refused.exit_code == 3
    assert refused.problem == (
        f"session {SID}'s turns endpoint started before the stale-subagent judgment was "
        f"installed, so it can't tell its {count} waiting subagent"
        f"{'s' if count != 1 else ''} from working ones, and trying again won't change "
        "that")
    assert refused.hint == (
        "send this, with its session or run id, to the launcher's owner: reloading turns' "
        "plugin in the session gives it an endpoint that judges, with no turn; don't wake "
        "the session or ask anyone to")
    nothing_written(conn, slots_api)


@pytest.mark.parametrize("entries", [
    [agent(state="waiting")],
    [agent(state="waiting"), agent(state="waiting", agent_id="a2"), agent(kind="shell")],
])
def test_a_judging_endpoint_that_could_not_judge_its_waiting_subagents_is_refused(
        conn, entries):
    slots_api = FakeSlots()
    with pytest.raises(relaunch.Refused) as caught:
        call(conn, session=judging(agents=entries, judged=False), slots_api=slots_api)
    refused = caught.value
    count = sum(1 for a in entries if a.kind == "subagent")
    assert refused.code == "unjudged" and refused.exit_code == 3
    assert refused.problem == (
        f"session {SID}'s turns endpoint could not judge its {count} waiting subagent"
        f"{'s' if count != 1 else ''} (it knows no transcript for the session), so it "
        "can't tell a stale one from a working one, and trying again won't change that")
    assert refused.hint == ("send this, with its session or run id, to the launcher's "
                            "owner; don't wake the session or ask anyone to")
    assert "keep-warm" not in refused.problem + refused.hint
    nothing_written(conn, slots_api)


def test_the_unjudged_refusal_counts_the_subagents_turns_could_not_judge_not_a_fork(conn):
    session = judging(agents=[agent(state="waiting"),
                              agent(state="waiting", agent_id="f1", is_fork=True)],
                      judged=False)
    reading = relaunch.quiet.judge(None, session.agents(), None, now=0.0,
                                   stale_after_s=None)
    assert "the 1 waiting subagent is stale" in reading.first.detail
    with pytest.raises(relaunch.Refused) as caught:
        call(conn, session=session)
    assert caught.value.code == "unjudged"
    assert "could not judge its 1 waiting subagent (" in caught.value.problem


def test_an_unjudged_list_beside_a_running_subagent_holds_with_honest_words(tmp_path):
    conn = store.connect(tmp_path / "warm.db")
    try:
        launched(conn, keep_warm="on")
        session = judging(agents=[agent(state="waiting"),
                                  agent(state="running", agent_id="a2")], judged=False)
        result = call(conn, session=session)
        assert result.exit_code == 75 and result.data["word"] == "subagents"
        assert "turns could not judge whether the 1 waiting subagent is stale" \
            in result.data["detail"]
        assert "keep-warm" not in result.lines[0]
    finally:
        conn.close()


def passed(conn, run):
    return [e.detail for e in store.run_events(conn, run.run_id)
            if e.kind == relaunch.PASSED_STALE]


def test_a_subagent_turns_judged_stale_is_passed_with_no_flag_and_recorded(conn):
    wrote = datetime.now(timezone.utc).timestamp() - 2 * 3600
    session = judging(agents=[agent(state="idle", description="probe", last_write_at=wrote),
                              agent(state="idle", agent_id="a2"),
                              agent(kind="shell", state="running", agent_id="b1")])
    result = call(conn, session=session, follow=False)
    assert result.exit_code == 0 and result.data["outcome"] == "started"
    [run] = runs(conn)
    assert passed(conn, run) == [{"id": "a1", "description": "probe",
                                  "last_write_at": relaunch.quiet._utc(wrote),
                                  "why": "judged stale by turns"}]
    shown = relaunch.status(run.run_id, conn=conn, slots_api=FakeSlots())
    assert any("passed-stale id a1, description probe" in line
               and "why judged stale by turns" in line for line in shown.lines)


def test_a_list_read_in_part_of_waiting_subagents_is_held_not_refused(conn):
    slots_api = FakeSlots()
    session = FakeSession(agents=[agent(state="waiting"), agent(state="waiting")],
                          complete=False)
    result = call(conn, session=session, slots_api=slots_api)
    assert result.exit_code == 75 and result.data["outcome"] == "held"
    assert result.data["word"] == "subagents"
    assert result.data["detail"] == "the agent list could not be read whole"
    nothing_written(conn, slots_api)


@pytest.mark.parametrize("session", [
    FakeSession(agents=[agent(state="waiting"), agent(state="running")]),
    FakeSession(agents=[agent(state="pending")]),
    FakeSession(agents=[agent(kind="teammate", state="waiting")]),
    FakeSession(agents=[agent(state="waiting")], turn_open=True),
    judging(agents=[agent(state="waiting")]),
])
def test_a_working_entry_or_a_judging_endpoint_gets_the_held_words(conn, session):
    slots_api = FakeSlots()
    result = call(conn, session=session, slots_api=slots_api)
    assert result.exit_code == 75 and result.data["outcome"] == "held"
    nothing_written(conn, slots_api)


def test_a_cold_session_with_background_shells_listed_goes_ahead(conn):
    session = FakeSession(agents=[agent(kind="shell", state="running"),
                                  agent(kind="shell", state="waiting")])
    result = call(conn, session=session, follow=False)
    assert result.exit_code == 0 and result.data["outcome"] == "started"
    [run] = runs(conn)
    assert run.mode == "director" and run.open


# -- the handoff a director's call carries --------------------------------------------------


def cache_kinds(conn, run):
    return [e.detail for e in store.run_events(conn, run.run_id) if e.kind == "cache"]


@pytest.mark.parametrize("cache, kind", [(FakeCache("cold"), "cold"),
                                         (FakeCache("unknown"), "unknown"),
                                         (FakeCache(error=OSError("no store")), None)])
def test_a_directors_run_carries_its_handoff_and_the_cache_kind_it_read(conn, cache, kind):
    result = call(conn, cache=cache, follow=False)
    assert result.exit_code == 0
    [run] = runs(conn)
    assert run.handoff_path == GIVEN["path"]
    assert cache_kinds(conn, run) == [{"kind": kind}]


def test_the_directors_handoff_is_checked_against_the_targets_launch(conn, checks):
    call(conn, follow=False)
    [request] = checks.asked
    assert request.handoff == GIVEN["path"]
    assert request.posture == f"relaunched (handoff: {GIVEN['path']})"


@pytest.mark.parametrize("make, words", [
    (_blank, "is blank"),
    (_too_big, f"past the {relaunch.HANDOFF_CAP} a relaunch carries"),
    (_missing, "can't be read"),
])
def test_a_directors_handoff_that_is_not_a_small_text_file_is_refused(conn, tmp_path,
                                                                      make, words):
    slots_api = FakeSlots()
    with pytest.raises(relaunch.Refused) as caught:
        call(conn, handoff=str(make(tmp_path)), slots_api=slots_api)
    assert caught.value.code == "handoff" and words in caught.value.problem
    nothing_written(conn, slots_api)


def test_a_directors_handoff_older_than_the_session_is_stale(conn, tmp_path):
    path = handoff(tmp_path)
    old = datetime(2025, 12, 31, tzinfo=timezone.utc).timestamp()
    os.utime(path, (old, old))
    slots_api = FakeSlots()
    with pytest.raises(relaunch.Refused) as caught:
        call(conn, handoff=str(path), slots_api=slots_api)
    assert caught.value.code == "handoff"
    assert caught.value.problem == (f"the handoff {path} was last written before session "
                                    f"{SID} began ({LONG_AGO}): it is stale")
    assert caught.value.hint == "write a handoff for it since it began, then relaunch it again"
    nothing_written(conn, slots_api)


def test_a_directors_relative_handoff_is_read_from_its_own_dir_and_stored_absolute(
        conn, tmp_path, monkeypatch):
    handoff(tmp_path, name="rel.md")
    monkeypatch.chdir(tmp_path)
    call(conn, handoff="rel.md", follow=False)
    [run] = runs(conn)
    assert run.handoff_path == str(tmp_path / "rel.md")


def test_with_notes_a_directors_handoff_must_be_in_the_targets_handoff_dir(conn, tmp_path,
                                                                    monkeypatch):
    handoff_dir = tmp_path / "handoffs"
    handoff_dir.mkdir()
    available = relaunch.modules.available
    monkeypatch.setattr(relaunch.modules, "available",
                        lambda name: name == "notes" or available(name))
    monkeypatch.setattr(relaunch.handoffs, "handoff_dir_of_row",
                        lambda row, create=True: handoff_dir)
    slots_api = FakeSlots()
    with pytest.raises(relaunch.Refused) as caught:
        call(conn, slots_api=slots_api)
    assert caught.value.code == "handoff"
    assert caught.value.problem == (f"the handoff {GIVEN['path']} is not in launch r1's "
                                    f"handoff folder, {handoff_dir.resolve()}")
    assert caught.value.hint == ("write it there (moxi launcher handoffs --key planner "
                                 "lists that folder's handoffs)")
    nothing_written(conn, slots_api)
    inside = handoff(handoff_dir, name="2026-11-24-planner.md")
    assert call(conn, handoff=str(inside), follow=False).exit_code == 0


def waiting_in(monkeypatch, tmp_path):
    """The seat's handoff folder, notes not installed: the launcher's own, stood in."""
    handoff_dir = tmp_path / "seat-handoffs"
    handoff_dir.mkdir()
    monkeypatch.setattr(relaunch.handoffs, "handoff_dir_of_row",
                        lambda row, create=True, **kwargs: handoff_dir)
    return handoff_dir


def test_with_no_handoff_given_the_seats_fresh_waiting_one_is_used(conn, tmp_path,
                                                                   monkeypatch):
    handoff_dir = waiting_in(monkeypatch, tmp_path)
    older = handoff(handoff_dir, name="2026-11-20-planner.md")
    newest = handoff(handoff_dir, name="2026-11-24-planner.md")
    handoff(handoff_dir, name="2026-11-25-someone.md")
    assert older.exists()
    result = call(conn, handoff=None, follow=False)
    assert result.exit_code == 0 and result.data["handoff"] == str(newest)
    [run] = runs(conn)
    assert run.handoff_path == str(newest)


@pytest.mark.parametrize("sessions_installed, hint", [
    (True, f"write one and pass --handoff FILE; moxi sessions read {SID} shows how it ended"),
    (False, "write one and pass --handoff FILE"),
])
@pytest.mark.parametrize("written", ["none", "stale"])
def test_with_no_handoff_given_and_none_fresh_waiting_the_call_is_refused(
        conn, tmp_path, monkeypatch, sessions_installed, hint, written):
    handoff_dir = waiting_in(monkeypatch, tmp_path)
    if written == "stale":
        old = datetime(2025, 12, 31, tzinfo=timezone.utc).timestamp()
        path = handoff(handoff_dir, name="2025-12-31-planner.md")
        os.utime(path, (old, old))
    available = relaunch.modules.available
    monkeypatch.setattr(relaunch.modules, "available",
                        lambda name: sessions_installed if name == "sessions"
                        else available(name))
    slots_api = FakeSlots()
    with pytest.raises(relaunch.Refused) as caught:
        call(conn, handoff=None, slots_api=slots_api)
    assert caught.value.code == "handoff"
    assert caught.value.problem == f"session {SID} has no handoff written since it began"
    assert caught.value.hint == hint
    nothing_written(conn, slots_api)


@pytest.mark.parametrize("entries, named", [
    (["command:moxi sessions read"], False),
    (["command:moxi memory search"], True),
])
def test_the_refusals_hint_leaves_out_sessions_read_for_a_caller_refused_it(
        conn, tmp_path, monkeypatch, entries, named):
    real = pytest.importorskip("moxi_turns")
    if not hasattr(real, "refused_command"):
        pytest.skip("this turns has no refused_command")
    monkeypatch.setattr(relaunch.parent_refuse, "_api", lambda: real)
    monkeypatch.setenv(real.REFUSE_ENV, real.refuse_stamp([("helper", entries)]))
    waiting_in(monkeypatch, tmp_path)
    available = relaunch.modules.available
    monkeypatch.setattr(relaunch.modules, "available",
                        lambda name: True if name == "sessions" else available(name))
    with pytest.raises(relaunch.Refused) as caught:
        call(conn, handoff=None, slots_api=FakeSlots())
    assert caught.value.code == "handoff"
    assert ("moxi sessions read" in caught.value.hint) is named


def test_a_waiting_handoff_already_given_is_not_used_again(conn, tmp_path, monkeypatch):
    handoff_dir = waiting_in(monkeypatch, tmp_path)
    given = handoff(handoff_dir, name="2026-11-24-planner.md")
    store.insert(conn, request_id="r0", by="ann", harness="claude", target="slot",
                 cwd="/work", values={}, argv=["claude"], env={}, posture="operator",
                 session_id=CLEARED, slot="3", identity="planner", handoff_path=str(given),
                 handoff_key="planner")
    with pytest.raises(relaunch.Refused) as caught:
        call(conn, handoff=None, slots_api=FakeSlots())
    assert caught.value.code == "handoff"


# -- outside handoff -------------------------------------------------------------------------


def test_an_outside_relaunch_uses_the_newest_self_handoff(conn, tmp_path, monkeypatch):
    handoff_dir = waiting_in(monkeypatch, tmp_path)
    older = handoff(handoff_dir, name="2026-11-23-planner.md")
    newest = handoff(handoff_dir, name="2026-11-24-planner.md")
    ended(conn, "not-exited", mode="self", handoff_path=str(older))
    ended(conn, "not-exited", mode="self", handoff_path=str(newest))

    chosen = relaunch.prepare_outside_handoff(
        conn, store.get(conn, "r1"), SID, sessions=None)

    assert chosen == newest


def test_an_invalid_newest_self_handoff_falls_through_to_the_waiting_handoff(
        conn, tmp_path, monkeypatch):
    handoff_dir = waiting_in(monkeypatch, tmp_path)
    older = handoff(handoff_dir, name="2026-11-23-planner.md")
    waiting = handoff(handoff_dir, name="2026-11-25-planner.md")
    ended(conn, "not-exited", mode="self", handoff_path=str(older))
    ended(conn, "not-exited", mode="self",
          handoff_path=str(handoff_dir / "2026-11-24-planner.md"))

    chosen = relaunch.prepare_outside_handoff(
        conn, store.get(conn, "r1"), SID, sessions=None)

    assert chosen == waiting


def test_an_outside_relaunch_uses_the_fresh_waiting_handoff(conn, tmp_path,
                                                             monkeypatch):
    handoff_dir = waiting_in(monkeypatch, tmp_path)
    chosen = handoff(handoff_dir, name="2026-11-24-planner.md")

    assert relaunch.prepare_outside_handoff(
        conn, store.get(conn, "r1"), SID, sessions=None) == chosen


def test_an_outside_relaunch_writes_a_checked_pointer_handoff(conn, tmp_path,
                                                               monkeypatch):
    handoff_dir = waiting_in(monkeypatch, tmp_path)
    earlier = handoff(handoff_dir, name="2025-12-31-planner.md")
    old = datetime(2025, 12, 31, tzinfo=timezone.utc).timestamp()
    os.utime(earlier, (old, old))
    available = relaunch.modules.available
    monkeypatch.setattr(relaunch.modules, "available",
                        lambda name: True if name == "sessions" else available(name))

    chosen = relaunch.prepare_outside_handoff(
        conn,
        store.get(conn, "r1"),
        SID,
        stopped_at="2026-12-12T17:30:00Z",
        sessions=None,
    )

    assert chosen.parent == handoff_dir
    assert relaunch.check_handoff(str(chosen), conn, store.get(conn, "r1"), SID,
                                  sessions=None, by_director=True) == chosen
    text = chosen.read_text(encoding="utf-8")
    assert f"newest earlier handoff is {earlier}" in text
    assert f"`moxi sessions read {SID}`" in text


def test_an_outside_pointer_leaves_out_sessions_read_when_the_launch_refuses_it(
        conn, tmp_path, monkeypatch):
    real = pytest.importorskip("moxi_turns")
    if not hasattr(real, "refused_command"):
        pytest.skip("this turns has no refused_command")
    monkeypatch.setattr(relaunch.parent_refuse, "_api", lambda: real)
    handoff_dir = waiting_in(monkeypatch, tmp_path)
    available = relaunch.modules.available
    monkeypatch.setattr(relaunch.modules, "available",
                        lambda name: True if name == "sessions" else available(name))
    row = store.get(conn, "r1")
    refusing = replace(row, values_json=json.dumps(
        {**row.values,
         "children": [{"preset": "helper", "parent_refuse": ["command:moxi sessions read"]}]}))
    monkeypatch.setattr(relaunch, "check_handoff", lambda path, *_args, **_kw: Path(path))

    chosen = relaunch.prepare_outside_handoff(
        conn, refusing, SID, stopped_at="2026-12-12T17:30:00Z", sessions=None)

    assert chosen.parent == handoff_dir
    text = chosen.read_text(encoding="utf-8")
    assert "moxi sessions read" not in text
    assert f"session {SID} stopped taking input" in text


def test_an_outside_relaunch_with_no_handoff_dir_leaves_the_job_to_hold(
        conn, monkeypatch):
    def no_handoff_dir(*args, **kwargs):
        raise relaunch.handoffs.NoNotesDir("/work")

    monkeypatch.setattr(relaunch.handoffs, "handoff_dir_of_row", no_handoff_dir)

    assert relaunch.prepare_outside_handoff(
        conn, store.get(conn, "r1"), SID, sessions=None) is None


# -- following the run ------------------------------------------------------------------------


def finishing(conn, outcome, at=2, **values):
    """A poll hook that ends the only open run with `outcome` at poll `at`."""

    def hook(polls):
        if polls == at:
            [run] = [r for r in runs(conn) if r.open]
            store.end_run(conn, run.run_id, outcome, word=outcome, **values)

    return hook


@pytest.mark.parametrize("outcome, code", [("relaunched", 0), ("held", 75),
                                           ("not-exited", 1), ("relaunch-failed", 1)])
def test_the_directors_call_follows_its_run_to_its_outcome(conn, outcome, code):
    values = {"new_request_id": "r2"} if outcome == "relaunched" else {}
    clock = Clock(finishing(conn, outcome, **values))
    result = call(conn, clock=clock, sleep=clock.sleep)
    assert result.exit_code == code and result.data["outcome"] == outcome
    assert len(clock.slept) == 2
    if outcome == "relaunched":
        assert result.data["new_request_id"] == "r2"
        assert "new launch r2" in result.lines[0]


def test_a_run_still_going_past_the_follow_bound_exits_75_naming_status(conn):
    clock = Clock()
    result = call(conn, clock=clock, sleep=clock.sleep, settings={"relaunch.follow_s": 10})
    run_id = result.run.run_id
    assert result.exit_code == 75 and result.data["outcome"] == "armed"
    assert f"--status {run_id}" in result.lines[0]
    assert 0 < len(clock.slept) <= 10


def test_a_job_that_did_not_start_is_not_followed(conn):
    clock = Clock()
    result = call(conn, slots_api=FakeSlots(exec_state="failed"), clock=clock, sleep=clock.sleep)
    assert result.exit_code == 1 and result.data["outcome"] == "not-started"
    assert clock.slept == []


# -- status -----------------------------------------------------------------------------------


def test_status_shows_the_run_the_latest_wait_first_then_every_event(conn):
    run = store.insert_run(conn, kind="relaunch", mode="self", request_id="r1",
                           session_id=SID, by="planner", slot="3", job="slots:x")
    store.add_run_event(conn, run.run_id, "wait", {"word": "turn", "detail": "turn 4 is open"})
    store.add_run_event(conn, run.run_id, "wait", {"word": "person",
                                                   "detail": "a client was active 40 s ago"})
    result = relaunch.status(run.run_id, conn=conn)
    # An open run exits 75, as a call still following it would.
    assert result.exit_code == 75
    assert result.lines[0] == f"run {run.run_id}: relaunch (self) of session {SID} in slot 3: " \
                              "armed"
    assert result.lines[1].startswith("waiting on: person: a client was active 40 s ago")
    assert [line.split(" wait ", 1)[1] for line in result.lines[2:]] == [
        "word turn, detail turn 4 is open",
        "word person, detail a client was active 40 s ago"]
    assert result.data["outcome"] == "armed" and result.data["wait"]["word"] == "person"
    assert [e["kind"] for e in result.data["events"]] == ["wait", "wait"]


def test_status_of_an_ended_run_names_its_outcome_and_new_launch(conn):
    run = store.insert_run(conn, kind="relaunch", mode="director", request_id="r1",
                           session_id=SID, by="boss", slot="3", job="slots:x")
    store.end_run(conn, run.run_id, "relaunched", word="relaunched", new_request_id="r2")
    result = relaunch.status(run.run_id, conn=conn)
    assert result.lines[0].endswith(": relaunched (relaunched), new launch r2")
    assert not any(line.startswith("waiting on") for line in result.lines)
    assert result.data["outcome"] == "relaunched" and result.data["wait"] is None


@pytest.mark.parametrize("outcome, code", [
    ("relaunched", 0), ("held", 75), ("not-exited", 1), ("refused", 1), ("stopped", 1),
    ("relaunch-failed", 1)])
def test_status_of_an_ended_run_exits_by_its_outcome(conn, outcome, code):
    run = store.insert_run(conn, kind="relaunch", mode="self", request_id="r1",
                           session_id=SID, by="planner", slot="3", job="slots:x")
    store.end_run(conn, run.run_id, outcome, word="w")
    assert relaunch.status(run.run_id, conn=conn).exit_code == code


def came_back(conn, *, state="held", word=None, detail=None, model="claude-opus-5-5",
              how="pinned", identity="planner", new_session="new-sid"):
    run = store.insert_run(conn, kind="relaunch", mode="director", request_id="r1",
                           session_id=SID, by="boss", slot="3", job="slots:x")
    store.end_run(conn, run.run_id, "relaunched", word=word, detail=detail,
                  new_request_id="r2")
    store.add_run_event(conn, run.run_id, "ended", {
        "outcome": "relaunched", "word": word, "detail": detail, "new_request_id": "r2",
        "session_id": new_session, "identity": identity, "posture": "with:boss",
        "model": model, "model_how": how, "identity_state": state})
    return run


def test_a_directors_relaunch_says_what_came_back(conn):
    run = came_back(conn)
    line = (f"run {run.run_id}: relaunched planner in slot 3 as session new-sid, posture "
            "with:boss, model claude-opus-5-5 (pinned from its transcript); comms bound; "
            "new launch r2")
    assert relaunch.status(run.run_id, conn=conn).lines[0] == line
    followed = relaunch.follow_run(conn, run.run_id, 0)
    assert followed.exit_code == 0 and followed.lines == (line,)


def test_a_directors_relaunch_line_says_when_comms_has_not_bound_the_name(conn):
    run = came_back(conn, state="free", word="no-ready", detail="no ready in 60 s",
                    model=None, how="default:no-model-line", identity=None,
                    new_session=None)
    assert relaunch.status(run.run_id, conn=conn).lines[0] == (
        f"run {run.run_id}: relaunched session {SID} in slot 3 as session not known yet, "
        "posture with:boss, model the harness's default model (default: no-model-line); "
        "comms not yet bound; flagged no-ready: no ready in 60 s; new launch r2")


def test_a_directors_relaunch_line_says_when_comms_could_not_be_read(conn):
    run = came_back(conn, state="unreadable: the daemon is down", how="row")
    line = relaunch.status(run.run_id, conn=conn).lines[0]
    assert "model claude-opus-5-5 (the row's); comms unreadable (the daemon is down);" in line
    assert "not yet bound" not in line


def test_a_directors_relaunch_without_comms_names_no_bind(conn):
    run = came_back(conn, state=None)
    assert "comms" not in relaunch.status(run.run_id, conn=conn).lines[0]


def test_an_outside_relaunch_status_says_what_came_back(conn):
    run = store.insert_run(conn, kind="relaunch", mode="outside", request_id="r1",
                           session_id=SID, by="launcher", slot="3", job="slots:x")
    store.end_run(conn, run.run_id, "relaunched", new_request_id="r2")
    store.add_run_event(conn, run.run_id, "ended", {
        "outcome": "relaunched", "word": None, "detail": None,
        "new_request_id": "r2", "session_id": "new-sid", "identity": "planner",
        "posture": "relaunched (handoff: /work/h.md)", "model": "opus",
        "model_how": "row", "identity_state": "held",
    })

    assert relaunch.status(run.run_id, conn=conn).lines[0] == (
        f"run {run.run_id}: relaunched planner in slot 3 as session new-sid, posture "
        "relaunched (handoff: /work/h.md), model opus (the row's); comms bound; new "
        "launch r2")


def test_an_outside_answer_needs_no_next_step_and_other_holds_name_theirs(conn):
    answered = ended(conn, "held", mode="outside", word="answered")
    person = ended(conn, "held", mode="outside", word="person")
    subagents = ended(conn, "held", mode="outside", word="subagents")

    assert "Next:" not in relaunch.run_line(answered)
    assert "once they've left" in relaunch.run_line(person)
    assert "once they finish" in relaunch.run_line(subagents)


def stale_run(conn, *, mode="self", exited=True):
    run = store.insert_run(conn, kind="relaunch", mode=mode, request_id="r1",
                           session_id=SID, by="planner", slot="3", job="slots:relaunch-x",
                           at="2026-10-31T10:00:00.000000Z")
    store.add_run_event(conn, run.run_id, "wait", {"word": "turn", "detail": "a turn"})
    if exited:
        store.add_run_event(conn, run.run_id, "exit", {"turn_number": 4})
    return run


def test_status_of_an_open_run_whose_job_is_gone_says_it_has_no_end(conn):
    run = stale_run(conn)
    result = relaunch.status(run.run_id, conn=conn, slots_api=JobSlots(None))
    assert result.exit_code == 1 and result.data["job_gone"] is True
    assert result.lines[1:3] == (
        "the run has no end and its job slots:relaunch-x is not running",
        f"its record shows an exit: moxi launcher relaunch --from-record {run.run_id} "
        "launches the session again once it has exited")
    assert not any(line.startswith("waiting on") for line in result.lines)


def test_status_of_a_stale_run_that_never_exited_names_no_repair(conn):
    run = stale_run(conn, exited=False)
    result = relaunch.status(run.run_id, conn=conn, slots_api=JobSlots(None))
    assert result.exit_code == 1
    assert result.lines[1] == "the run has no end and its job slots:relaunch-x is not running"
    assert not any("--from-record" in line for line in result.lines)


def test_status_of_an_open_run_whose_job_runs_still_exits_75(conn):
    run = stale_run(conn)
    result = relaunch.status(run.run_id, conn=conn,
                             slots_api=JobSlots(running_job(os.getpid())))
    assert result.exit_code == 75 and result.data["job_gone"] is False
    assert result.lines[1].startswith("waiting on: turn")


def test_status_of_an_exit_pending_run_names_the_repair(conn):
    run = store.insert_run(conn, kind="relaunch", mode="self", request_id="r1",
                           session_id=SID, by="planner", slot="3", job="slots:x")
    store.end_run(conn, run.run_id, "exit-pending", word="person")
    result = relaunch.status(run.run_id, conn=conn)
    assert result.exit_code == 1
    assert result.lines[1] == (
        f"the session was left at its exit dialog: moxi launcher relaunch --from-record "
        f"{run.run_id} launches it again once a person has answered the dialog and the "
        "session has exited")


def test_status_of_no_such_run_is_refused(conn):
    with pytest.raises(relaunch.Refused) as caught:
        relaunch.status("feedfacecafebeef", conn=conn)
    assert caught.value.code == "no-run" and caught.value.exit_code == 3


# -- stop -------------------------------------------------------------------------------------


class JobSlots:
    """slots' `job`, answering one job by name."""

    def __init__(self, found=None, error=None):
        self.found, self.error, self.asked = found, error, []

    def job(self, name):
        self.asked.append(name)
        if self.error is not None:
            raise self.error
        return self.found


def running_job(pid, *, running=True):
    return SimpleNamespace(name="relaunch-x", running=running, pane_pid=pid)


@pytest.fixture
def child():
    import subprocess
    import sys

    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    yield process
    if process.poll() is None:
        process.kill()
    process.wait(PROC_WAIT_S)


def open_relaunch(conn, *, kind="relaunch", mode="self", job="slots:relaunch-x"):
    return store.insert_run(conn, kind=kind, mode=mode, request_id="r1", session_id=SID,
                            by="planner", slot="3", job=job)


def test_a_stop_sends_the_runs_job_sigterm_and_says_what_it_does(conn, child):
    run = open_relaunch(conn)
    api = JobSlots(running_job(child.pid))
    result = relaunch.stop_run(run.run_id, conn=conn, slots_api=api)
    assert result.exit_code == 0 and api.asked == ["relaunch-x"]
    assert result.lines == (f"stop sent to run {run.run_id}: it ends stopped before the "
                            "exit; from the exit on, it ends after the relaunch is tried",)
    assert result.data == {"run_id": run.run_id, "outcome": "stop-sent", "pid": child.pid}
    # Windows ends it outright, with the signal's number as its exit code.
    assert child.wait(PROC_WAIT_S) == (relaunch.STOP_SIGNAL if sys.platform == "win32"
                                       else -relaunch.STOP_SIGNAL)


def test_a_repair_run_is_stopped_too(conn, child):
    run = open_relaunch(conn, mode="repair", job="slots:repair-x")
    sent = []
    result = relaunch.stop_run(run.run_id, conn=conn,
                               slots_api=JobSlots(running_job(child.pid)),
                               kill=lambda pid, sig: sent.append((pid, sig)))
    assert sent == [(child.pid, relaunch.STOP_SIGNAL)]
    assert result.lines == (f"stop sent to run {run.run_id}: its session is down already, "
                            "so the stop is recorded and the run ends after the launch is "
                            "tried",)


def test_a_stop_of_no_run_another_kind_or_an_ended_run_is_refused(conn):
    def refused(run_id):
        with pytest.raises(relaunch.Refused) as caught:
            relaunch.stop_run(run_id, conn=conn, slots_api=JobSlots(),
                              kill=lambda *a: pytest.fail("nothing is sent"))
        assert caught.value.exit_code == 3
        return caught.value.code

    assert refused("feedfacecafebeef") == "no-run"
    compact = open_relaunch(conn, kind="compact", mode="self", job="proc:1@1.0")
    assert refused(compact.run_id) == "not-relaunch"
    store.end_run(conn, compact.run_id, "compacted")
    run = open_relaunch(conn)
    store.end_run(conn, run.run_id, "relaunched")
    assert refused(run.run_id) == "not-open"


@pytest.mark.parametrize("api", [
    JobSlots(None),
    JobSlots(running_job(None)),
    JobSlots(running_job(os.getpid(), running=False)),
    JobSlots(error=RuntimeError("slots broke")),
    None,
], ids=["no-job", "no-pid", "pane-dead", "unreadable", "no-slots"])
def test_a_stop_whose_job_is_gone_is_refused_and_sends_nothing(conn, api, monkeypatch):
    monkeypatch.setattr(relaunch.slots, "api", lambda: None)
    run = open_relaunch(conn)
    with pytest.raises(relaunch.Refused) as caught:
        relaunch.stop_run(run.run_id, conn=conn, slots_api=api,
                          kill=lambda *a: pytest.fail("nothing is sent"))
    assert caught.value.code == "job-gone" and store.get_run(conn, run.run_id).open


def test_a_stop_whose_pid_has_ended_is_refused(conn, child):
    child.kill()
    child.wait(PROC_WAIT_S)
    run = open_relaunch(conn)
    with pytest.raises(relaunch.Refused) as caught:
        relaunch.stop_run(run.run_id, conn=conn, slots_api=JobSlots(running_job(child.pid)))
    assert caught.value.code == "job-gone"


@pytest.mark.skipif(sys.platform == "win32", reason="a zombie is POSIX")
def test_a_stop_whose_job_ended_but_is_still_listed_is_refused(conn, child):
    import psutil

    def sent(pid, sig):
        raise AssertionError("a stop was sent to an ended job")

    child.kill()  # not reaped: psutil still lists it, as a zombie
    wait_for(lambda: psutil.Process(child.pid).status() == psutil.STATUS_ZOMBIE,
             PROC_WAIT_S, what="the killed child to be a zombie")
    run = open_relaunch(conn)
    with pytest.raises(relaunch.Refused) as caught:
        relaunch.stop_run(run.run_id, conn=conn, slots_api=JobSlots(running_job(child.pid)),
                          kill=sent)
    assert caught.value.code == "job-gone" and store.get_run(conn, run.run_id).open


def test_a_stop_this_user_may_not_send_is_refused_and_leaves_the_run_open(conn, child):
    def denied(pid, sig):
        raise PermissionError(13, "Access is denied")

    run = open_relaunch(conn)
    with pytest.raises(relaunch.Refused) as caught:
        relaunch.stop_run(run.run_id, conn=conn, slots_api=JobSlots(running_job(child.pid)),
                          kill=denied)
    assert caught.value.code == "stop-denied" and store.get_run(conn, run.run_id).open
    assert child.poll() is None


# -- repair -----------------------------------------------------------------------------------


def repair(conn, run_id, *, slots_api=None, **kw):
    kw.setdefault("follow", False)
    kw.setdefault("turns", None)
    return relaunch.from_record(run_id, conn=conn,
                                slots_api=slots_api if slots_api is not None else FakeSlots(
                                    shown=slot_view()),
                                settings=SETTINGS, caller_env=test_env(), **kw)


def test_a_repair_writes_its_own_run_and_starts_its_job(conn):
    failed = ended(conn, "relaunch-failed", events=("exit",))
    slots_api = FakeSlots(shown=slot_view())
    result = repair(conn, failed.run_id, slots_api=slots_api)
    assert result.exit_code == 0 and result.data["outcome"] == "started"
    run = result.run
    assert (run.kind, run.mode, run.repair_of) == ("relaunch", "repair", failed.run_id)
    assert run.request_id == "r1" and run.session_id == SID and run.slot == "3"
    assert run.handoff_path == "/work/h.md" and run.pane_id == "%9"
    assert run.job == f"slots:repair-{run.run_id}"
    [job] = slots_api.started
    assert job.name == f"repair-{run.run_id}"
    assert job.argv == [str(SCRIPT), "repair", run.run_id]
    assert slots_api.shows == ["3"]


@pytest.mark.parametrize("outcome, events", [("relaunch-failed", ()), ("gone", ()),
                                             ("error", ("exit",)), ("error", ("respawn",)),
                                             ("exit-pending", ("exit",))])
def test_each_run_that_left_its_session_down_is_repairable(conn, outcome, events):
    failed = ended(conn, outcome, events=events)
    assert repair(conn, failed.run_id).exit_code == 0


class FindingTurns:
    def __init__(self, found=None, error=None):
        self.found, self.error, self.asked = found, error, []

    def find(self, *, session_id=None, pid=None):
        self.asked.append(session_id)
        if self.error is not None:
            raise self.error
        return self.found


def test_a_repair_of_a_session_still_live_is_refused(conn):
    # A refused exit sent the self run back to its wait, then its job died: the session
    # still runs, and a repair would start a second copy of the seat.
    failed = ended(conn, "relaunch-failed", events=("exit",))
    slots_api = FakeSlots(shown=slot_view())
    turns = FindingTurns(found=SimpleNamespace(close=lambda: None))
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, failed.run_id, slots_api=slots_api, turns=turns)
    assert caught.value.code == "live" and turns.asked == [SID]
    assert slots_api.started == [] and store.runs(conn, request_id="r1")[0].run_id == \
        failed.run_id


def test_a_run_whose_exit_dialog_waits_for_a_person_is_refused_while_its_session_runs(conn):
    # exit-pending is repairable once a person answered the dialog; until then the
    # session is live, and the repair says so.
    failed = ended(conn, "exit-pending", events=("exit",))
    turns = FindingTurns(found=SimpleNamespace(close=lambda: None))
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, failed.run_id, slots_api=FakeSlots(shown=slot_view()), turns=turns)
    assert caught.value.code == "live"


def test_a_repair_whose_liveness_cant_be_read_is_refused(conn):
    failed = ended(conn, "relaunch-failed", events=("exit",))
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, failed.run_id, turns=FindingTurns(error=RuntimeError("no answer")))
    assert caught.value.code == "liveness-unread" and caught.value.exit_code == 1


def test_a_repair_of_a_repair_acts_as_the_original_run(conn):
    root = ended(conn, "relaunch-failed", events=("exit",), slot="3")
    first = ended(conn, "relaunch-failed", mode="repair", repair_of=root.run_id, slot="5",
                  handoff_path=None)
    hold = SimpleNamespace(holder=root.run_id)
    slots_api = FakeSlots(shown=slot_view(state="free", hold=hold))
    result = repair(conn, first.run_id, slots_api=slots_api)
    assert result.run.repair_of == first.run_id
    assert result.run.slot == "3" and result.run.handoff_path == "/work/h.md"
    assert slots_api.shows == ["3"]


def test_a_run_not_started_by_a_repair_leaves_the_original_repairable(conn):
    failed = ended(conn, "relaunch-failed", events=("exit",))
    result = repair(conn, failed.run_id, slots_api=FakeSlots(shown=slot_view(),
                                                             exec_state="failed"))
    assert result.exit_code == 1 and result.run.outcome == "not-started"
    assert repair(conn, failed.run_id).exit_code == 0


def test_a_repair_follows_its_run(conn):
    failed = ended(conn, "relaunch-failed", events=("exit",))
    clock = Clock(finishing(conn, "relaunched", at=1, new_request_id="r2"))
    result = repair(conn, failed.run_id, follow=True, clock=clock, sleep=clock.sleep)
    assert result.exit_code == 0 and result.data["new_request_id"] == "r2"


def test_repairing_no_such_run_is_refused(conn):
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, "feedfacecafebeef")
    assert caught.value.code == "no-run"


def test_a_run_of_another_kind_is_not_repaired(conn):
    run = store.insert_run(conn, kind="exit", mode="director", request_id="r1",
                           session_id=SID, by="boss", job="slots:x")
    store.end_run(conn, run.run_id, "error")
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, run.run_id)
    assert caught.value.code == "not-relaunch"


def test_an_open_run_is_not_repaired(conn):
    run = store.insert_run(conn, kind="relaunch", mode="self", request_id="r1",
                           session_id=SID, by="planner", job="slots:x")
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, run.run_id)
    assert caught.value.code == "run-open" and f"--status {run.run_id}" in caught.value.hint


@pytest.mark.parametrize("outcome, events", [("relaunched", ()), ("expired", ()),
                                             ("not-exited", ("exit",)), ("error", ()),
                                             ("held", ())])
def test_a_run_that_did_not_leave_its_session_down_is_not_repairable(conn, outcome, events):
    run = ended(conn, outcome, events=events)
    slots_api = FakeSlots(shown=slot_view())
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, run.run_id, slots_api=slots_api)
    assert caught.value.code == "not-repairable"
    nothing_written(conn, slots_api, before=1)


def test_a_run_repaired_already_is_refused(conn):
    root = ended(conn, "relaunch-failed", events=("exit",))
    done = ended(conn, "relaunched", mode="repair", repair_of=root.run_id)
    store.end_run(conn, done.run_id, "relaunched")  # already ended: a no-op
    conn.execute("UPDATE runs SET new_request_id = 'r2' WHERE run_id = ?", (done.run_id,))
    failed_repair = ended(conn, "relaunch-failed", mode="repair", repair_of=root.run_id)
    for run in (root, failed_repair):
        with pytest.raises(relaunch.Refused) as caught:
            repair(conn, run.run_id)
        assert caught.value.code == "repaired" and done.run_id in caught.value.problem


def test_a_repair_without_slots_running_is_refused(conn):
    failed = ended(conn, "relaunch-failed", events=("exit",))
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, failed.run_id, slots_api=FakeSlots(ok=False))
    assert caught.value.code == "no-slots"


def test_a_repair_of_a_launch_the_log_no_longer_holds_is_refused(conn, monkeypatch):
    failed = ended(conn, "relaunch-failed", events=("exit",))
    monkeypatch.setattr(relaunch.store, "get", lambda c, request_id: None)
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, failed.run_id)
    assert caught.value.code == "no-launch"


@pytest.mark.parametrize("error, code, exit_code", [
    (FakeSlots.TryAgain("lock held"), "slots-busy", 75),
    (FakeSlots.SlotsError("registry unreadable"), "slots-failed", 1),
])
def test_a_slot_that_cannot_be_read_refuses_the_repair(conn, error, code, exit_code):
    failed = ended(conn, "relaunch-failed", events=("exit",))
    slots_api = FakeSlots(show_error=error)
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, failed.run_id, slots_api=slots_api)
    assert caught.value.code == code and caught.value.exit_code == exit_code
    nothing_written(conn, slots_api, before=1)


def test_a_slot_running_a_session_of_the_chain_refuses_the_repair(conn):
    failed = ended(conn, "relaunch-failed", events=("exit",))
    slots_api = FakeSlots(shown=slot_view(state="occupied", chain="r1"))
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, failed.run_id, slots_api=slots_api)
    assert caught.value.code == "occupied-by-chain" and caught.value.exit_code == 3
    assert "attach to slot 3" in caught.value.hint
    nothing_written(conn, slots_api, before=1)


def test_the_chain_is_the_first_launch_of_the_relaunches(conn):
    launched(conn, request_id="r2", session_id=CLEARED, relaunch_of="r1")
    failed = ended(conn, "relaunch-failed", events=("exit",), request_id="r2")
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, failed.run_id, slots_api=FakeSlots(
            shown=slot_view(state="occupied", chain="r1")))
    assert caught.value.code == "occupied-by-chain"


@pytest.mark.parametrize("view", [slot_view(state="occupied", chain="other"),
                                  slot_view(hold=SimpleNamespace(holder="someone")),
                                  None])
def test_a_slot_taken_outside_the_chain_or_missing_still_repairs(conn, view):
    failed = ended(conn, "relaunch-failed", events=("exit",))
    result = repair(conn, failed.run_id, slots_api=FakeSlots(shown=view))
    assert result.exit_code == 0 and result.run.slot == "3"


def died(conn, *, events=("exit",)):
    """A run whose job died: still open, its job gone, past the insert's grace."""
    run = store.insert_run(conn, kind="relaunch", mode="self", request_id="r1",
                           session_id=SID, by="planner", handoff_path="/work/h.md",
                           slot="3", pane_id="%9", turn_number=4, job="slots:relaunch-dead",
                           at=LONG_AGO)
    for kind in events:
        store.add_run_event(conn, run.run_id, kind, {})
    return run


def test_a_run_whose_job_died_after_the_exit_is_repaired_and_ended_job_gone(conn):
    run = died(conn)
    result = repair(conn, run.run_id)
    assert result.exit_code == 0 and result.run.repair_of == run.run_id
    old = store.get_run(conn, run.run_id)
    assert (old.outcome, old.word) == ("error", "job-gone")


def test_a_run_whose_job_died_after_respawn_meets_its_chain_in_the_slot(conn):
    run = died(conn, events=("exit", "respawn"))
    slots_api = FakeSlots(shown=slot_view(state="occupied", chain="r1"))
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, run.run_id, slots_api=slots_api)
    assert caught.value.code == "occupied-by-chain"
    # Refused with nothing written: the run is left for the next insert to end.
    assert store.get_run(conn, run.run_id).open
    nothing_written(conn, slots_api, before=1)


def test_a_run_whose_job_died_before_acting_is_not_repairable(conn):
    run = died(conn, events=())
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, run.run_id)
    assert caught.value.code == "not-repairable"
    assert store.get_run(conn, run.run_id).open


def test_an_open_run_whose_job_still_runs_is_not_repaired(conn):
    run = died(conn)
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, run.run_id, slots_api=FakeSlots(shown=slot_view(),
                                                     alive={"relaunch-dead"}))
    assert caught.value.code == "run-open"


def died(conn, *, events=("exit",)):
    """A run whose job died: still open, its job gone, past the insert's grace."""
    run = store.insert_run(conn, kind="relaunch", mode="self", request_id="r1",
                           session_id=SID, by="planner", handoff_path="/work/h.md",
                           slot="3", pane_id="%9", turn_number=4, job="slots:relaunch-dead",
                           at=LONG_AGO)
    for kind in events:
        store.add_run_event(conn, run.run_id, kind, {})
    return run


def test_a_run_whose_job_died_after_the_exit_is_repaired_and_ended_job_gone(conn):
    run = died(conn)
    result = repair(conn, run.run_id)
    assert result.exit_code == 0 and result.run.repair_of == run.run_id
    old = store.get_run(conn, run.run_id)
    assert (old.outcome, old.word) == ("error", "job-gone")


def test_a_run_whose_job_died_after_respawn_meets_its_chain_in_the_slot(conn):
    run = died(conn, events=("exit", "respawn"))
    slots_api = FakeSlots(shown=slot_view(state="occupied", chain="r1"))
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, run.run_id, slots_api=slots_api)
    assert caught.value.code == "occupied-by-chain"
    # Refused with nothing written: the run is left for the next insert to end.
    assert store.get_run(conn, run.run_id).open
    nothing_written(conn, slots_api, before=1)


def test_a_run_whose_job_died_before_acting_is_not_repairable(conn):
    run = died(conn, events=())
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, run.run_id)
    assert caught.value.code == "not-repairable"
    assert store.get_run(conn, run.run_id).open


def test_an_open_run_whose_job_still_runs_is_not_repaired(conn):
    run = died(conn)
    with pytest.raises(relaunch.Refused) as caught:
        repair(conn, run.run_id, slots_api=FakeSlots(shown=slot_view(),
                                                     alive={"relaunch-dead"}))
    assert caught.value.code == "run-open"


# -- every refusal names a next step --------------------------------------------------------

OWNER = "send this, with its session or run id, to the launcher's owner"


def _wakes(text):
    """Whether `text` tells the caller to wake the session, or to mail or message it."""
    lowered = text.lower()
    told = lowered.replace("don't wake", "").replace("don't message", "").replace(
        "rather than waking", "").replace("message it if it is warm", "")
    return any(word in told for word in ("wake it", "wake the session", "waking",
                                         "mail its session", "with a message"))


@pytest.mark.parametrize("hold, step", [
    (relaunch.quiet.Hold("turn", "turn 4 is open"), "wait for the turn to end"),
    (relaunch.quiet.Hold("subagents", "x"), "run the relaunch again once they finish"),
    (relaunch.quiet.Hold("subagents", "x", relaunch.quiet.INCOMPLETE),
     f"run the relaunch again in a moment; if it repeats, {OWNER}. Don't message the "
     "session or end its shells: either wakes it"),
    (relaunch.quiet.Hold("subagents", "x", relaunch.quiet.UNJUDGED),
     f"trying again won't help: {OWNER}. Don't wake the session or ask anyone to"),
    (relaunch.quiet.Hold("draft", "x"), "if the draft stays, " + OWNER),
    (relaunch.quiet.Hold("person", "x"), "once they've left it"),
    (relaunch.quiet.Hold("unreadable", "x"), "run moxi doctor, then send this"),
])
def test_each_held_word_names_its_next_step_and_none_says_to_wake(hold, step):
    for keep_warm in (True, False, None):
        said = relaunch.held_next(hold, keep_warm=keep_warm)
        assert step in said and not _wakes(said)
    assert ("keep-warm" in relaunch.held_next(hold, keep_warm=True)
            or "cold while one of these" in relaunch.held_next(hold, keep_warm=True)) \
        == (hold.word == "subagents" and hold.case is None)


@pytest.mark.parametrize("word", ["draft", "person", "unreadable"])
def test_a_held_call_prints_its_next_step(conn, monkeypatch, word):
    hold = relaunch.quiet.Hold(word, "it holds")
    monkeypatch.setattr(relaunch.quiet, "read", lambda *a, **kw: relaunch.quiet.Reading(
        (hold,), None, None, None))
    result = call(conn)
    assert result.exit_code == 75
    assert result.lines[0] == (f"held: {word}: it holds; nothing was done. Next: "
                               f"{relaunch.held_next(hold)}")


@pytest.mark.parametrize("outcome, word, step", [
    ("held", "warm", "mail it"),
    ("held", "busy-turn", "wait for the turn to end"),
    ("held", "busy-agents", "run the relaunch again once they finish"),
    ("held", "try-again", f"run the relaunch again in a moment; if it repeats, {OWNER}"),
    ("not-exited", "unsupported", f"the launcher could not exit this session: {OWNER}"),
])
def test_a_run_ended_held_or_not_exited_says_its_next_step_on_its_status_line(
        conn, outcome, word, step):
    run = ended(conn, outcome, mode="director", word=word)
    line = relaunch.run_line(run)
    assert ". Next: " in line and step in line.partition(". Next: ")[2]
    assert not _wakes(line)


def test_an_expired_run_names_no_next_step(conn):
    assert "Next:" not in relaunch.run_line(ended(conn, "expired"))


def test_the_target_refusals_name_the_launchers_owner_and_never_a_wake():
    changed = target.Changed("r1", "100@1", "200@2", reclaim_pending=False)
    unclaimed = target.Unclaimed("r1")
    failed = target.TurnsFailed(OSError("no socket"))
    for refused in (changed, unclaimed, failed):
        assert "the launcher's owner" in refused.hint and not _wakes(refused.hint)
    assert "moxi doctor`'s output" in failed.hint


def test_a_non_director_is_told_to_ask_a_director_not_to_mail_the_session(conn):
    with pytest.raises(relaunch.Refused) as caught:
        call(conn, comms=FakeComms(caller="stranger@global"))
    hint = caught.value.hint
    assert caught.value.code == "not-director"
    assert "ask one of them to relaunch it" in hint and OWNER in hint
    assert not _wakes(hint)
