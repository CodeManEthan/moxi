"""A failed pass of the tick: a step that belongs to no job and raises fails the pass and
the later steps still run; a job's fault with no other job through its step fails it too;
a store that can't be used ends it without raising; the pick runs when the rotation
can't be read; one fork-base ask that breaks holds up no other; and the stamp keeps the
first fault, the launches and the passes in a row that failed, with exit 0 while
`watch.queue_stop` is on and 1 while it is off."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from moxi import exit as codes

from moxi_launcher import counting, forkbase, queue, rotation, store, tick

from test_forkbase import asked, base_job, builds, world  # noqa: F401 -- a fixture
from test_forkbase import run as run_bases
from test_tick import Launcher, Usage, add, find, write_rotation
from test_tick_guard import Raising


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)


@pytest.fixture
def usage():
    return Usage()


@pytest.fixture
def brief(tmp_path):
    path = tmp_path / "job.md"
    path.write_text("Do the work.\n")
    return path


def ticked(usage, launcher=None):
    return tick.tick(room_api=usage, teller=None, launch=launcher or Launcher())


def broken_marks(monkeypatch):
    def sweep(conn):
        raise RuntimeError("the marks can't be swept")

    monkeypatch.setattr(counting, "sweep_marks", sweep)


def test_a_step_of_no_job_that_raises_fails_the_pass_and_the_rest_runs(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "good")
    broken_marks(monkeypatch)
    done = ticked(usage)
    assert find("good").state == "running"
    assert done.exit_code == codes.OK
    assert done.data["outcome"] == "raised"
    assert done.data["fault"] == {"step": "marks", "words": "the marks can't be swept"}
    assert "fault at marks: the marks can't be swept" in done.lines
    assert done.lines[-1] == ("this tick failed at marks: the marks can't be swept; it "
                              "still launched 1 job(s)")
    stamp = tick.read_stamp()
    assert {k: stamp[k] for k in ("outcome", "step", "words", "launched",
                                  "failed_passes")} == {
        "outcome": "raised", "step": "marks", "words": "the marks can't be swept",
        "launched": 1, "failed_passes": 1}


def test_a_failed_pass_exits_1_while_the_watch_tells_no_stop(usage, brief, tmp_path,
                                                             monkeypatch):
    write_rotation(("a1", "claude", 2))
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True,
                                                    "watch.queue_stop": False})
    broken_marks(monkeypatch)
    assert ticked(usage).exit_code == codes.ERROR


def test_the_stamp_counts_the_failed_passes_in_a_row(usage, brief, tmp_path,
                                                     monkeypatch):
    write_rotation(("a1", "claude", 2))
    broken_marks(monkeypatch)
    ticked(usage)
    ticked(usage)
    assert tick.read_stamp()["failed_passes"] == 2
    monkeypatch.undo()
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)
    done = ticked(usage)
    assert done.data["outcome"] == "ticked"
    stamp = tick.read_stamp()
    assert (stamp["outcome"], stamp["failed_passes"]) == ("ticked", 0)
    assert "step" not in stamp


def test_a_lone_jobs_fault_fails_the_pass_and_one_beside_a_job_through_does_not(
        usage, brief, tmp_path):
    write_rotation(("a1", "claude", 3))
    add(brief, tmp_path, "--id", "bad")
    done = ticked(usage, Raising("bad", RuntimeError("the adapter broke")))
    # The words name the job whose fault is the pass's.
    assert done.data["fault"] == {"step": "start claude",
                                  "words": "the adapter broke (job bad)"}
    assert find("bad").state == "launching"

    add(brief, tmp_path, "--id", "other-bad")
    add(brief, tmp_path, "--id", "good")
    done = ticked(usage, Raising("other-bad", RuntimeError("the adapter broke")))
    assert find("good").state == "running"
    assert done.data["outcome"] == "ticked"
    assert done.exit_code == codes.OK


def test_a_store_that_cant_be_used_fails_the_pass_without_raising(usage, brief, tmp_path):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad", "--notify", "lead-b")
    add(brief, tmp_path, "--id", "good")
    done = ticked(usage, Raising("bad", store.Busy("the launch log's write lock was held")))
    assert (find("bad").state, find("good").state) == ("launching", "waiting")
    assert done.data["fault"] == {"step": "start claude",
                                  "words": "the launch log's write lock was held"}
    # Telling is passed over with every later step.
    assert done.data["told"] == 0
    assert tick.read_stamp()["step"] == "start claude"


def test_a_tick_that_raises_out_stamps_its_error_and_raises(usage, brief, tmp_path,
                                                            monkeypatch):
    write_rotation(("a1", "claude", 2))

    def connect(**kwargs):
        raise RuntimeError("no launch log here")

    monkeypatch.setattr(store, "connect", connect)
    with pytest.raises(RuntimeError):
        ticked(usage)
    stamp = tick.read_stamp()
    assert (stamp["outcome"], stamp["step"], stamp["words"], stamp["failed_passes"]) == (
        "raised", "tick", "no launch log here", 1)


def test_the_pick_runs_when_the_rotation_cant_be_read(usage, brief, tmp_path,
                                                      monkeypatch):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "agent")

    def entries(found):
        raise RuntimeError("the rotation can't be read")

    monkeypatch.setattr(rotation, "entries", entries)
    done = ticked(usage)
    assert done.data["fault"] == {"step": "rotation", "words": "the rotation can't be read"}
    # As with a presets.toml that can't be read: what needs an entry waits.
    assert find("agent").state == "waiting"
    # The walk ran: it wrote why the job waits.
    assert find("agent").reason == "no-entry-accepts build"


def test_one_fork_base_ask_that_breaks_holds_up_no_other(world, monkeypatch):  # noqa: F811
    world.write(table=world.table(model="opus") + world.table(model="sonnet"))
    world.add("opus-ask", model="opus")
    world.add("sonnet-ask", model="sonnet")
    real = forkbase.Bases.table_for_key

    def table_for_key(self, item, work, common, model, named=None):
        if model == "opus":
            raise RuntimeError("the opus table broke")
        return real(self, item, work, common, model, named)

    monkeypatch.setattr(forkbase.Bases, "table_for_key", table_for_key)
    done = run_bases()
    assert [(base.model, base.state) for base in builds()] == [("sonnet", "building")]
    assert base_job() is not None and base_job().settings["model"] == "sonnet"
    assert "opus" in {demand.model for demand in asked()}
    assert done.data["fault"] == {"step": "base", "words": "the opus table broke"}


def test_the_stamp_keeps_when_the_failed_passes_began_and_what_they_launched():
    def stamp(outcome, launched):
        tick.write_stamp(SimpleNamespace(data={
            "outcome": outcome, "enabled": True, "launched": ["j"] * launched,
            "fault": {"step": "marks", "words": "w"}}))
        return tick.read_stamp()

    first = stamp("raised", 1)
    assert (first["since"], first["launched_in_row"]) == (first["at"], 1)
    second = stamp("raised", 0)
    third = stamp("raised", 2)
    assert second["since"] == third["since"] == first["at"]
    assert (third["failed_passes"], third["launched"], third["launched_in_row"]) == \
        (3, 2, 3)
    clean = stamp("ticked", 1)
    assert "since" not in clean and "launched_in_row" not in clean
    again = stamp("raised", 0)
    assert again["since"] == again["at"] and again["launched_in_row"] == 0
