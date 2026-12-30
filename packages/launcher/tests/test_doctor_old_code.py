"""The launcher's doctor row for a session it launched that runs old Moxi code and isn't
asked to restart only because its launch doesn't relaunch itself. turns is a stand-in
that answers its live sessions and nothing else: the row takes no turn."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from moxi import modules
from moxi.store import StoreError

from moxi_launcher import catalog, doctor, first, store

SID = "6a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
OLD = {"state": "old", "packages": ["launcher", "turns"], "since": 1_800_000_000.0,
       "why": None, "asked": [], "asks": False}


class Endpoint:
    """One live turns session as `sessions()` lists it: its `session` answer, and nothing
    that acts on it."""

    def __init__(self, info):
        self._info = info
        self.closed = False

    @property
    def info(self):
        if isinstance(self._info, Exception):
            raise self._info
        return dict(self._info)

    def close(self):
        self.closed = True

    def __getattr__(self, name):
        raise AssertionError(f"the doctor row asked the session for {name}")


class Turns:
    def __init__(self, *endpoints, fails=None):
        self.endpoints, self.fails = list(endpoints), fails

    def sessions(self):
        if self.fails is not None:
            raise self.fails
        return self.endpoints


@pytest.fixture
def launched(monkeypatch):
    """A Claude slot launch of `SID` that doesn't relaunch itself, where slots run and the
    launcher keeps the handoffs."""
    monkeypatch.setattr(catalog, "slots_here", lambda: True)
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))
    conn = store.connect()

    def launch(*, values=None, target="slot", harness="claude", session_id=SID,
               request_id="r1", child_of=None, child=None, fork_of=None):
        store.insert(conn, request_id=request_id, by="ann", harness=harness, target=target,
                     cwd="/work", values={"model": "opus", **(values or {})},
                     argv=["claude"], env={}, posture="operator", session_id=session_id,
                     slot="3", identity="planner", child_of=child_of, child=child,
                     fork_of=fork_of)

    yield launch
    conn.close()


def endpoint(code=OLD, session_id=SID):
    info = {"harness": "claude", "session_id": session_id}
    if code is not None:
        info["code"] = dict(code)
    return Endpoint(info)


def rows(turns):
    return list(doctor.old_code_rows(turns=turns))


@pytest.mark.parametrize("values", [{}, {"recycle_at_limit": "off"},
                                    {"recycle_at_limit": "compact"}])
def test_an_old_session_not_asked_only_for_its_setting_gets_the_row(launched, values):
    launched(values=values)
    found = endpoint()
    [row] = rows(Turns(found))
    assert (row.module, row.name, row.state) == ("launcher", f"old-code.{SID}", "warn")
    assert "planner (session " in row.detail and "launcher and turns changed" in row.detail
    assert 'recycle_at_limit = "relaunch" in its preset or in [defaults]' in row.detail
    assert "a fresh launch takes" in row.detail
    assert row.problem == ("A session runs Moxi code from before an update, and nothing "
                           "restarts it")
    assert row.fix_words == (f"Exit the session, then run moxi launcher resume {SID}, which "
                             "keeps the conversation")
    # Resuming a session that still runs would start it twice, so no command stands alone.
    assert row.fix == row.fix_words and row.fix_command is None
    assert found.closed


@pytest.mark.parametrize("case", [
    "asked", "relaunch-on", "current", "unknown", "no-code", "not-launched", "terminal",
    "codex", "scratch", "no-slots", "no-handoffs"])
def test_no_row_where_the_setting_alone_would_not_ask_it(launched, monkeypatch, case):
    code, session_id, values, target, harness = OLD, SID, {}, "slot", "claude"
    if case == "asked":
        code = {**OLD, "asks": True}
    elif case == "relaunch-on":
        values = {"recycle_at_limit": "relaunch"}
    elif case == "current":
        code = {"state": "current", "packages": [], "since": None, "why": None}
    elif case == "unknown":
        code = {"state": "unknown", "packages": [], "since": None,
                "why": "a Moxi update is being compared"}
    elif case == "no-code":
        code = None
    elif case == "not-launched":
        session_id = "0f0e0d0c-0b0a-4909-8807-060504030201"
    elif case == "terminal":
        target = "terminal"
    elif case == "codex":
        harness = "codex"
    elif case == "scratch":
        values = {"scratch": True}
    elif case == "no-slots":
        monkeypatch.setattr(catalog, "slots_here", lambda: False)
    elif case == "no-handoffs":
        from moxi_launcher import handoffs

        def homeless(cwd, **kw):
            raise handoffs.NoNotesDir(cwd)

        monkeypatch.setattr(handoffs, "handoff_dir", homeless)
    launched(values=values, target=target, harness=harness)
    assert rows(Turns(endpoint(code, session_id))) == []


def test_a_child_or_a_queue_run_is_told_to_set_relaunch_in_its_preset(launched):
    from moxi_launcher import queue_store

    launched(child_of="parent-sid", child="sub")
    [row] = rows(Turns(endpoint()))
    assert ('recycle_at_limit = "relaunch" in its preset, which a fresh launch takes'
            in row.detail)
    assert "[defaults]" not in row.detail

    launched(request_id="r-fork", session_id="7b1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4e",
             fork_of="old-sid", child="sub")
    [row] = rows(Turns(endpoint(
        session_id="7b1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4e")))
    assert "[defaults]" not in row.detail

    launched(request_id="r-queue", session_id="8c1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4f")
    conn = store.connect()
    job = queue_store.add(conn, job_id="job-1", by="ann", work="build", harness="claude",
                          chain="build", notify=None, cwd="/work", brief="go",
                          settings={})
    queue_store.update(conn, job.seq, request_id="r-queue")
    conn.close()
    [row] = rows(Turns(endpoint(session_id="8c1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4f")))
    assert 'recycle_at_limit = "relaunch" in its preset,' in row.detail
    assert "[defaults]" not in row.detail


def test_no_row_without_turns(launched, monkeypatch):
    launched()
    monkeypatch.setattr(first, "turns_api", lambda quiet=False: None)
    assert list(doctor.old_code_rows()) == []


def test_the_row_reads_turns_through_its_own_lookup(launched, monkeypatch):
    launched()
    monkeypatch.setattr(first, "turns_api", lambda quiet=False: Turns(endpoint()))
    assert [row.name for row in doctor.old_code_rows()] == [f"old-code.{SID}"]


@pytest.mark.parametrize("how", ["sessions", "endpoint", "log"])
def test_no_row_when_turns_or_the_log_cannot_be_read(launched, monkeypatch, how):
    launched()
    turns = Turns(endpoint())
    if how == "sessions":
        turns = Turns(fails=RuntimeError("the runtime folder can't be read"))
    elif how == "endpoint":
        turns = Turns(Endpoint(RuntimeError("the endpoint did not answer")))
    else:
        def unreadable(*a, **kw):
            raise StoreError("the launch log can't be read")

        monkeypatch.setattr(store, "reading", unreadable)
    assert rows(turns) == []


def test_no_row_with_no_launch_log(monkeypatch):
    assert rows(Turns(endpoint())) == []
