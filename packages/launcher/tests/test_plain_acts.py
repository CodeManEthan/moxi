"""A plain harness's launch met by the launcher's acts and readers: every act on a
launched session refuses it (`plain-harness`), park leaves it alone, the readers that
assume Claude say they know nothing of it, the lists that assumed two harnesses leave it
out, and both launch forms leave out the rows it can't carry."""

from __future__ import annotations

import os
import subprocess
import sys
from types import SimpleNamespace

import launcher_plain_kit as kit
import pytest
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S

from moxi_launcher import (catalog, defaults, doctor, exits, first, fork,
                           joiner, keepwarm, park, pagehandlers, recycle, relaunch, resume,
                           state, store, target, targets, waits)

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"


@pytest.fixture(autouse=True)
def toy(monkeypatch):
    return kit.install(monkeypatch)


@pytest.fixture
def conn():
    conn = store.connect()
    yield conn
    conn.close()


def toy_row(**more) -> store.LaunchRow:
    return store.LaunchRow(**{**dict.fromkeys(store.COLUMNS), "request_id": "r1",
                              "harness": "toy", "target": "slot", "slot": "3",
                              "values_json": "{}", **more})


def plain_refused(refused, act: str) -> bool:
    return (isinstance(refused, catalog.PlainHarness) and refused.code == "plain-harness"
            and refused.problem == f"the launcher doesn't {act} toy sessions"
            and "toy" in refused.hint)


def test_the_refusal_names_the_harness_command_and_exits_refused():
    refused = catalog.PlainHarness("toy", "resume")
    assert refused.exit_code == catalog.Refused.exit_code
    assert refused.hint == "a toy session is toy's own: use toy itself in a terminal"
    assert plain_refused(catalog.not_reached("toy", "resume"), "resume")
    assert catalog.not_reached("claude", "resume").code == "harness-not-reached"


# -- the acts -------------------------------------------------------------------------------


def test_resume_refuses_a_plain_launch():
    assert plain_refused(resume.static_refusal(toy_row(), SID), "resume")


def test_fork_refuses_a_plain_launch():
    assert plain_refused(fork.refusal(toy_row(), SID), "fork")


def test_relaunch_refuses_a_plain_launch_before_asking_slots():
    asked = []
    api = SimpleNamespace(supported=lambda: asked.append(1))
    with pytest.raises(catalog.PlainHarness) as caught:
        relaunch.offered(SimpleNamespace(row=toy_row()), api)
    assert plain_refused(caught.value, "relaunch") and not asked


def test_exit_session_ends_a_plain_launch_by_its_request_id(conn):
    store.insert(conn, request_id="r1", by="ann", harness="toy", target="slot", slot="3",
                 cwd="/work", values={}, argv=["toy"], env={}, posture="")
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        ident = proc.identity(child.pid)
        store.set_state(conn, "r1", "started", pid=child.pid, pid_started=ident.started)
        result = exits.exit_session(
            "r1", conn=conn, turns=SimpleNamespace(find=lambda **kw: None), slots_api=None,
            settings={})
        assert result.exit_code == 0 and result.data["outcome"] == "exited"
        assert child.wait(timeout=PROC_WAIT_S) is not None
        [row] = store.exits_log(conn)
        assert (row.verdict, row.word, row.session_id, row.run_id) == (
            "exited", "ended", "", None)
        assert store.runs(conn) == []
    finally:
        if child.poll() is None:
            child.kill()


def test_a_plain_exit_reports_not_exited_when_its_tree_outlives_the_bound(monkeypatch, conn):
    row = toy_row(pid=123, pid_started=1.0)
    now, waits = [0.0], []

    def clock():
        return now[0]

    def sleep(seconds):
        waits.append(seconds)
        now[0] += seconds

    monkeypatch.setattr(exits.proc, "alive", lambda _root: True)
    monkeypatch.setattr(exits.proc, "end_tree", lambda _root: None)
    result = exits.end_plain(conn, row, clock=clock, sleep=sleep)

    assert result.data["outcome"] == "not-exited"
    assert result.data["detail"].endswith("it still runs")
    assert sum(waits) == pytest.approx(exits.PLAIN_STOP_S)


def test_a_plain_exit_reports_ended_when_its_tree_dies_within_the_bound(monkeypatch, conn):
    row = toy_row(pid=123, pid_started=1.0)
    now, waits = [0.0], []

    def clock():
        return now[0]

    def sleep(seconds):
        waits.append(seconds)
        now[0] += seconds

    monkeypatch.setattr(exits.proc, "alive", lambda _root: now[0] < 0.2)
    monkeypatch.setattr(exits.proc, "end_tree", lambda _root: None)
    result = exits.end_plain(conn, row, clock=clock, sleep=sleep)

    assert result.data["outcome"] == "exited"
    assert waits == [exits._PLAIN_POLL_S, exits._PLAIN_POLL_S]


def test_a_dry_run_of_a_plain_exit_ends_nothing(conn):
    store.insert(conn, request_id="r1", by="ann", harness="toy", target="slot", slot="3",
                 cwd="/work", values={}, argv=["toy"], env={}, posture="")
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        ident = proc.identity(child.pid)
        store.set_state(conn, "r1", "started", pid=child.pid, pid_started=ident.started)
        result = exits.exit_session(
            "r1", dry_run=True, conn=conn,
            turns=SimpleNamespace(find=lambda **kw: None), slots_api=None, settings={})
        assert result.exit_code == 0 and "would end launch r1" in result.lines[0]
        assert child.poll() is None and store.exits_log(conn) == []
    finally:
        if child.poll() is None:
            child.kill()


def test_a_plain_launch_without_a_process_is_refused_no_process(conn):
    store.insert(conn, request_id="r1", by="ann", harness="toy", target="slot", slot="3",
                 cwd="/work", values={}, argv=["toy"], env={}, posture="")
    with pytest.raises(exits.Refused) as caught:
        exits.exit_session(
            "r1", conn=conn, turns=SimpleNamespace(find=lambda **kw: None), slots_api=None,
            settings={})
    assert caught.value.code == "no-process"
    [row] = store.exits_log(conn)
    assert (row.verdict, row.word) == ("refused", "no-process")


def test_a_plain_exit_reports_not_exited_when_its_ender_raises(monkeypatch, conn):
    store.insert(conn, request_id="r1", by="ann", harness="toy", target="slot", slot="3",
                 cwd="/work", values={}, argv=["toy"], env={}, posture="")
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        ident = proc.identity(child.pid)
        store.set_state(conn, "r1", "started", pid=child.pid, pid_started=ident.started)

        def fail(_root):
            raise RuntimeError("ender failed")

        monkeypatch.setattr(proc, "end_tree", fail)
        result = exits.exit_session(
            "r1", conn=conn, turns=SimpleNamespace(find=lambda **kw: None), slots_api=None,
            settings={})
        assert result.exit_code == exits.EXIT_CODES["not-exited"]
        assert result.data["outcome"] == "not-exited"
        [row] = store.exits_log(conn)
        assert (row.verdict, row.word) == ("not-exited", "failed")
    finally:
        if child.poll() is None:
            child.kill()


def test_a_plain_launch_whose_process_is_gone_is_refused_not_live(conn):
    store.insert(conn, request_id="r1", by="ann", harness="toy", target="slot", slot="3",
                 cwd="/work", values={}, argv=["toy"], env={}, posture="")
    store.set_state(conn, "r1", "started", pid=os.getpid(), pid_started=1.0)
    with pytest.raises(exits.Refused) as caught:
        exits.exit_session(
            "r1", conn=conn, turns=SimpleNamespace(find=lambda **kw: None), slots_api=None,
            settings={})
    assert caught.value.code == "not-live"
    [row] = store.exits_log(conn)
    assert (row.verdict, row.word) == ("refused", "not-live")


def test_keep_warm_refuses_a_plain_launch(monkeypatch, conn):
    monkeypatch.setattr(target, "resolve", lambda c, sid, turns=None, **kw: toy_row())
    verdict = keepwarm.ask(SID, conn=conn, turns=None, slots_api=None)
    assert verdict.word == "plain-harness"
    assert verdict.detail == "the launcher doesn't keep warm toy sessions"


def test_clear_expired_refuses_a_plain_launch(monkeypatch, conn):
    monkeypatch.setattr(target, "resolve", lambda c, sid, turns=None, **kw: toy_row())
    verdict = recycle.ask_expiry(SID, conn=conn, turns=None, slots_api=None)
    assert verdict.word == "plain-harness"
    assert verdict.detail == "the launcher doesn't recycle toy sessions"


def test_park_leaves_a_plain_slot_launch_alone_with_no_entry(conn):
    store.insert(conn, request_id="r1", by="ann", harness="toy", target="slot", cwd="/w",
                 values={}, argv=["toy"], env={}, posture="", session_id=None, slot="3")
    slot = SimpleNamespace(state="occupied", number=3,
                           last=SimpleNamespace(meta={"request_id": "r1"}))
    api = SimpleNamespace(list_slots=lambda: SimpleNamespace(ok=True, slots=[slot]))
    found, said = park._find(conn, api)
    assert found == []
    [one] = said
    assert (one.slot, one.outcome, one.request_id, one.harness) == (3, "left-alone", "r1",
                                                                    "toy")
    assert one.why == park.PLAIN.format(harness="toy") and one.entry_id is None


# -- the readers ----------------------------------------------------------------------------


def test_show_reaches_a_plain_launch_by_its_request_id(conn):
    store.insert(conn, request_id="r1", by="ann", harness="toy", target="slot", slot="3",
                 cwd="/work", values={}, argv=["toy"], env={}, posture="")
    got = state.show("r1", conn=conn, slots_api=None, cache=None,
                     turns=SimpleNamespace(find=lambda **kw: None))
    assert got.exit_code == 0
    assert got.lines[0].startswith("launch r1 (no session id): ")


def test_waits_never_counts_a_plain_session_at_work():
    facts = SimpleNamespace(turn_open=True)
    assert waits.works(facts, "toy", [object()]) is False
    assert waits._lists(SimpleNamespace(turn_open=False), "toy") is False
    assert waits._lists(SimpleNamespace(turn_open=False), "claude") is True


def test_the_ready_wait_knows_no_plain_session():
    turns = SimpleNamespace(wait_ready=lambda **kw: pytest.fail("asked turns"))
    said = first._wait_ready(turns, toy_row(session_id=SID), 1, 1.0)
    assert said == "turns reads no toy session"


def test_the_recycle_cache_read_reads_nothing_for_a_plain_launch():
    cache = SimpleNamespace(read=lambda *a, **k: pytest.fail("asked cache"))
    assert recycle.cache_read(cache, toy_row(), SID, {}) is None


def test_the_joiner_knows_nothing_of_a_plain_launch():
    assert joiner.transcripts_root(object(), toy_row(), {}) is None
    clock = SimpleNamespace(kind="warm", ttl_s=300, age_s=10, basis="measured",
                            ttl_source="config")
    assert joiner.cache_fact("toy", clock, 1000.0) is None
    assert joiner.cache_fact("claude", clock, 1000.0) is not None
    launch = SimpleNamespace(session_id=SID, row=toy_row())
    assert joiner.work(SimpleNamespace(), launch) == {}


def test_a_plain_slot_launch_has_no_ready_wait_and_no_seed(conn):
    comp = SimpleNamespace(harness="toy", mode="interactive", env={})
    launch = SimpleNamespace(composition=comp)
    turns = SimpleNamespace(wait_ready=lambda **kw: pytest.fail("asked turns"))
    assert targets._ready(turns, launch, toy_row(session_id=SID), 42) is None
    assert targets._seed(conn, "r1", launch, None) == {}
    assert targets._startup_list(comp, object(), {}) == []


# -- the lists --------------------------------------------------------------------------------


def test_a_page_form_fills_no_default_identity_for_a_plain_harness():
    assert "toy" not in pagehandlers.default_harnesses()
    assert "claude" in pagehandlers.default_harnesses()
    assert "codex" not in pagehandlers.default_harnesses()


NOT_CARRIED = ("identity", "scope", "posture", "instructions", "instructions_file", "skills")


def everything(module: str) -> bool:
    return True


@pytest.mark.parametrize("harness", ["toy", "antigravity"])
def test_the_launch_form_leaves_out_the_rows_a_plain_launch_cant_carry(harness):
    # Home's options panel reads `/api/catalog`'s fields and drops a row marked
    # needs_absent.
    got = {f["name"]: f for f in pagehandlers.fields(harness, everything)}
    for name in NOT_CARRIED:
        assert got[name]["needs_absent"] is True, name
        assert got[name]["shown"] is False, name
        assert got[name]["note"].startswith(f"{harness} launches take no "), name
    # director needs comms, outside the harness's links: that reason comes first.
    assert got["director"]["needs_absent"] is True
    assert got["director"]["note"] == f"director is not taken by {harness} launches"
    assert got["model"]["needs_absent"] is False and got["model"]["note"] is None
    described = catalog.describe(catalog.launcher()["posture"], everything, harness)
    if harness == "toy":
        assert described["unoffered"] == got["posture"]["note"]
        return
    # Grok's acp mode links comms: a launch there carries the posture, as the catalog
    # command and the form's answer for that target both say.
    assert described["offered"] is True and described["targets"] == ["acp"]
    assert got["posture"]["targets"]["acp"]["needs_absent"] is False


@pytest.mark.parametrize("harness", ["grok", "muse"])
def test_a_named_grok_or_muse_form_shows_comms_rows_on_terminal_and_slot(harness):
    # A named launch in the tool's own terminal or a slot runs behind comms' wrapper, and
    # one on acp behind comms' ACP wrapper.
    got = {f["name"]: f for f in pagehandlers.fields(harness, everything)}
    for name in ("identity", "scope", "posture", "instructions", "director"):
        assert set(got[name]["targets"]) == {"acp", "slot", "terminal"}, name
        assert got[name]["targets"]["terminal"]["shown"] is True, name
    assert got["skills"]["needs_absent"] is True


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_claude_and_codex_forms_offer_every_row_their_modules_allow(harness):
    got = pagehandlers.fields(harness, everything)
    for name in (*NOT_CARRIED, "director"):
        row = next(f for f in got if f["name"] == name)
        assert row["needs_absent"] is False and row["note"] is None, name
    for sent in got:
        row = catalog.row(harness, sent["name"])
        assert sent["needs_absent"] is (row.unoffered(everything, harness) is not None)


def test_a_shared_row_line_names_the_harnesses_that_have_it():
    assert defaults.read_by(["claude", "codex"]) == (
        "Claude Code and Codex launches both read it.")
    # A harness with no row in the harness table is named by its own name.
    assert defaults.read_by(["claude", "codex", "toy"]) == (
        "Claude Code, Codex and toy launches all read it.")


@pytest.mark.parametrize("meta, hint", [
    ("", "Nothing to do now: an unknown flag needs --off-posture"),
    ("passthrough = false\n", "Nothing to do now: an unknown flag is refused")])
def test_the_doctor_hint_follows_passthrough(monkeypatch, meta, hint):
    kit.install(monkeypatch, meta=meta)
    gone = SimpleNamespace(command="toy --help", added=("--new",), gone=(), removed=(),
                           mismatched=(), error=None)
    diff = SimpleNamespace(harness="toy", missing=False, errors=(), helps=(gone,),
                           version=None, problems=(), not_found=False)
    monkeypatch.setattr(doctor, "_version", lambda d: "")
    row = doctor.catalog_row(diff)
    assert row.state == "warn"
    assert row.problem == "toy has flags the launcher's catalog does not know yet"
    assert row.fix_words == hint and row.fix == hint and row.fix_command is None
    gone_only = SimpleNamespace(command="toy --help", added=(), gone=("--old",),
                                removed=(), mismatched=(), error=None)
    gone_diff = SimpleNamespace(harness="toy", missing=False, errors=(),
                                helps=(gone_only,), version=None, problems=(),
                                not_found=False)
    gone_row = doctor.catalog_row(gone_diff)
    assert gone_row.problem == ("toy no longer has a flag the launcher's catalog "
                                "lists, one no launch sets")
    assert gone_row.fix_words == "Nothing to do now"
    assert gone_row.fix == "Nothing to do now" and gone_row.fix_command is None


def test_the_page_offers_no_resume_for_a_plain_launch(conn):
    # The page draws a past launch's Resume only when the entry is resumable.
    store.insert(conn, request_id="r1", by="ann", harness="toy", target="slot", cwd="/w",
                 values={}, argv=["toy"], env={}, posture="", session_id=None, slot="3")
    past = resume.entry(conn, store.get(conn, "r1"), turns=None)
    assert past.resumable is False
    assert past.why == "the launcher doesn't resume toy sessions"
