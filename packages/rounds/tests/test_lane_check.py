"""`check` with lanes: where a run of the repo's check goes (here, a lane that is free
now, or here waiting), `--urgent` and `--lane`, which checks may go, the record of a run
on a lane, and the gate and its readers. The lane is the stand-in transport of
`test_lane_send`: a `serve` on this machine with folders of its own, so the far side has
its own check lock, apart from this machine's."""

from __future__ import annotations

import json
import re
import shlex
import sys
import threading
import time
import types
from pathlib import Path

import pytest
from moxi_dev.testing import PROC_WAIT_S, wait_for
from test_check import PY, ROUND, build, folded, ran, ran_at_tip, repo  # noqa: F401 -- fixtures
from test_lane_send import Lane

from moxi_rounds import (board, builds, check_line, checking, places, sending, serving,
                         showing, write)
from moxi_rounds import settings as own
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, Refused

#: The check: prints, as JSON, its words, its folder, and whether this machine's check
#: lock is free and holds no ticket while it runs.
SCRIPT = """
import json, os, sys
from moxi import files
from moxi_rounds import check_line
lock = sys.argv[1]
try:
    with files.lock(lock, timeout_s=0):
        free = True
except Exception:
    free = False
print(json.dumps({"words": sys.argv[2:], "cwd": os.getcwd(), "here_free": free,
                  "tickets": len(check_line.tickets(__import__("pathlib").Path(lock)))}))
sys.exit(int(os.environ.get("CHECK_EXIT", "0")))
"""

UNREACHABLE = [PY, "-c", "import sys; sys.stderr.write('no route to host\\n'); "
               "sys.exit(255)"]
#: The same, ending only after a check's line poll has passed, as an ssh on a loaded
#: machine may.
SLOW_UNREACHABLE = [PY, "-c", "import sys, time; sys.stderr.write('no route to host\\n'); "
                    "sys.stderr.flush(); time.sleep(1.0); sys.exit(255)"]


class Lanes:
    """The project `proj-a`'s check, the script above, and the lane `far`, a machine of
    the test's machines record (unless `recorded` is false)."""

    def __init__(self, write_config, tmp_path: Path):
        self.write_config = write_config
        self.lane = Lane(tmp_path, grace_s=checking.GRACE_S)
        self.script = tmp_path / "lane_check.py"
        self.script.write_text(SCRIPT, encoding="utf-8")
        self.words = [PY, str(self.script), str(checking.lock_file())]

    def configure(self, *, lane: str = "", project: str = "", machine: str = "",
                  ssh: list[str] | None = None, check: str = "", named: bool = True,
                  scoped: bool = False, recorded: bool = True) -> None:
        """Write rounds' config: `machine` is what `[lanes.far]` holds (none when
        empty), `lane` what the project's lane table holds (none with `named` false)."""
        if ssh is not None:
            self.lane.ssh = ssh
        if recorded:
            assert self.lane.table["machine"].roles == ()
        command = shlex.join([*self.words, "here", "{root}"])
        more = "" if not scoped else (
            f', scoped = {json.dumps(shlex.join([*self.words, "scoped", "{base}"]))}')
        lane_table = "" if not named else f"\n[projects.proj-a.lanes.far]\n{lane}\n"
        lanes_table = f"[lanes.far]\n{machine}\n" if machine else ""
        self.write_config(
            f"{lanes_table}"
            f"[projects.proj-a]\ncheck = {{ command = {json.dumps(command)}{more}"
            f"{check} }}\n{project}\n{lane_table}")

    def out(self, event: dict) -> dict:
        return json.loads(Path(places.expand_home(event["output"])).read_text()
                          .strip().splitlines()[-1])


@pytest.fixture
def lanes(write_config, tmp_path, fenced):
    return Lanes(write_config, tmp_path)


#: The line a check says once it waits in line here, and the one a lane relays once the
#: check waits in that lane's line.
WAITING_HERE = "waiting for the machine's check lock"
WAITING_THERE = "lane far: waiting for the machine's check lock"


def free_when(held, waiting: str, said: list[str] | None = None):
    """A `say` for `checking.check` that keeps each line in `said` and lets `held`'s
    lock go once a line starting with `waiting` comes: the lock is freed at the step the
    row waits for, however long the steps before it take."""
    said = [] if said is None else said

    def say(line: str) -> None:
        said.append(line)
        if line.startswith(waiting) and not held.stdin.closed:
            held.stdin.close()
    return say


@pytest.fixture(params=[0.0, 3.0], ids=["lane-step-now", "lane-step-slow"])
def lane_step_s(request, monkeypatch):
    """How long a send to a lane takes before it starts: a slow step stands in for a
    lane that is slow to start, as one on Windows is."""
    if request.param:
        real = sending.send

        def slow(*args, **kwargs):
            time.sleep(request.param)
            return real(*args, **kwargs)
        monkeypatch.setattr(sending, "send", slow)
    return request.param


def free_later(held, after_s: float = 2.0) -> None:
    threading.Timer(after_s, held.stdin.close).start()


def free_once_tried(held, said: list[str], lane: str = "far",
                    after_s: float = PROC_WAIT_S):
    """A `say` for `checking.check` that keeps each line in `said` and lets `held`'s
    lock go once the lane `lane` has been tried (its first `lane <lane>:` line, whatever
    its words), or after `after_s` at the latest: a lane slow to answer is still tried
    before the place here frees, and a line in other words fails the row rather than
    hanging it."""
    def free() -> None:
        if not held.stdin.closed:
            held.stdin.close()

    timer = threading.Timer(after_s, free)
    timer.daemon = True
    timer.start()

    def say(line: str) -> None:
        said.append(line)
        if line.startswith(f"lane {lane}:"):
            timer.cancel()
            free()
    return say


def release_after_line(held, said: list[str], marker: str):
    """Keep `held` until `marker` has been reported, then release it."""
    def say(line: str) -> None:
        said.append(line)
        if marker in line:
            held.stdin.close()

    return say


# -- where a run goes --------------------------------------------------------------------

def test_with_a_place_free_here_the_check_runs_here_and_asks_no_lane(build, lanes):
    path, _tree, _made = build
    lanes.configure()

    done = checking.check(ROUND, "B1", by="coder")

    [event] = ran(path)
    assert done.passed and done.lane is None
    assert event["check_lock"] == 1 and "lane" not in event
    assert event["place"] == "here"
    assert event["declared"] == [*[places.contract_home(word) for word in lanes.words],
                                 "here", "{root}"]
    assert lanes.lane.relayed() == []


def test_with_this_machine_busy_the_check_goes_to_a_free_lane(build, lanes, holder, repo):
    path, tree, _made = build
    lanes.configure(lane="command = " + json.dumps(
        shlex.join([*lanes.words, "lane", "{root}", "{tip}", "{workers}"]))
        + "\nworkers = 2")
    held = holder(checking.lock_file())
    said: list[str] = []

    done = checking.check(ROUND, "B1", by="coder", say=said.append)
    held.stdin.close()

    [event] = ran(path)
    assert done.passed and (done.lane, done.lane_host) == ("far", serving.host_name())
    assert (event["lane"], event["lane_host"], event["lane_check_lock"]) == (
        "far", serving.host_name(), 1)
    assert event["place"] == "far" and "declared" not in event
    assert "check_lock" not in event
    assert (event["workers"], event["argv"][-1]) == (2, "2")
    # The record holds the lane's words filled with this machine's root and the lane's
    # workers; the far side ran them with its own tree's.
    assert event["argv"] == [*[places.contract_home(word) for word in lanes.words],
                             "lane", str(repo.root), tree.rev(), "2"]
    found = lanes.out(event)
    assert found["words"][:2] == ["lane", found["cwd"]]
    assert Path(found["cwd"]).parent == lanes.lane.trees
    assert Path(event["output"]).name == "check-1.log"
    assert len(lanes.lane.relayed()) == 1


def test_a_run_sent_to_a_lane_holds_no_place_here(build, lanes):
    path, _tree, _made = build
    lanes.configure()

    done = checking.check(ROUND, "B1", by="coder", lane="far")

    found = lanes.out(ran(path)[0])
    assert done.lane == "far"
    assert found["here_free"] and found["tickets"] == 0
    assert check_line.holder(checking.lock_file()) is None


def test_a_busy_lane_is_passed_over_and_the_check_waits_here(build, lanes, holder,
                                                             lane_step_s):
    path, _tree, _made = build
    lanes.configure()
    held = holder(checking.lock_file())
    holder(lanes.lane.lock)
    said: list[str] = []
    say = release_after_line(held, said, "lane far (far-test) is busy")

    done = checking.check(ROUND, "B1", by="coder", say=say)

    [event] = ran(path)
    assert done.passed and done.lane is None and event["check_lock"] == 1
    assert any(line.startswith("lane far (far-test) is busy") for line in said)
    assert any(line.startswith("waiting for the machine's check lock") for line in said)


@pytest.mark.parametrize("ssh", [UNREACHABLE, SLOW_UNREACHABLE], ids=["quick", "slow"])
def test_a_lane_that_can_t_be_reached_is_passed_over_with_a_line(build, lanes, holder,
                                                                 ssh):
    path, _tree, _made = build
    lanes.configure(ssh=ssh)
    held = holder(checking.lock_file())
    said: list[str] = []
    say = free_once_tried(held, said)

    done = checking.check(ROUND, "B1", by="coder", say=say)

    assert done.passed and done.lane is None
    assert any("ssh could not reach far-test" in line and "no route to host" in line
               for line in said), said


def test_with_no_wait_and_nothing_free_the_check_is_refused_with_nothing_sent(
        build, lanes, holder):
    path, _tree, made = build
    lanes.configure()
    held = holder(checking.lock_file())
    holder(lanes.lane.lock)

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder", wait=False)
    held.stdin.close()

    [unmet] = caught.value.unmet
    assert unmet.reason.startswith("another check holds or waits for the machine's check")
    assert "lane far (far-test) is busy" in unmet.reason
    assert "leave --no-wait out" in unmet.fix
    assert ran(path) == []
    [relayed] = wait_for(lambda: lanes.lane.relayed(), timeout=PROC_WAIT_S)
    assert relayed["bytes"] < 4096


def test_a_held_shared_lock_makes_the_lane_busy_for_a_plain_check(
        build, lanes, holder, tmp_path):
    path, _tree, _made = build
    shared = tmp_path / "scheduled.lock"
    lanes.configure(machine=f"shared_lock = {json.dumps(str(shared))}")
    held = holder(checking.lock_file())
    holder(shared)

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder", wait=False)
    held.stdin.close()

    assert "lane far (far-test) is busy" in caught.value.unmet[0].reason
    assert ran(path) == []


def test_urgent_keeps_the_check_here_and_asks_no_lane(build, lanes, holder):
    path, _tree, _made = build
    lanes.configure()
    held = holder(checking.lock_file())

    done = checking.check(ROUND, "B1", by="coder", urgent=True,
                          say=free_when(held, WAITING_HERE))

    assert done.passed and done.lane is None and ran(path)[0]["check_lock"] == 1
    assert lanes.lane.relayed() == []


def test_lane_sends_the_check_there_waiting_in_its_line(build, lanes, holder,
                                                        lane_step_s):
    path, _tree, _made = build
    lanes.configure()
    far = holder(lanes.lane.lock)
    said: list[str] = []
    done = checking.check(ROUND, "B1", by="coder", lane="far",
                          say=free_when(far, WAITING_THERE, said))

    assert done.passed and ran(path)[0]["lane"] == "far"
    assert any(line.startswith(WAITING_THERE) for line in said)


def test_lane_with_no_wait_is_refused_while_that_lane_is_busy(build, lanes, holder):
    path, _tree, _made = build
    lanes.configure()
    holder(lanes.lane.lock)

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder", lane="far", wait=False)

    assert caught.value.unmet[0].reason.startswith("lane far (far-test) is busy")
    assert ran(path) == []


def test_lane_is_refused_when_the_lane_can_t_be_reached(build, lanes):
    path, _tree, _made = build
    lanes.configure(ssh=UNREACHABLE)

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder", lane="far")

    [unmet] = caught.value.unmet
    assert "ssh could not reach far-test" in unmet.reason and "ssh far-test" in unmet.fix
    assert "moxi machines set far --host" in unmet.fix
    assert ran(path) == []


def test_a_plain_check_passes_over_a_lane_whose_machine_is_absent_with_one_line(
        build, lanes, holder):
    path, _tree, _made = build
    lanes.configure(recorded=False)
    held = holder(checking.lock_file())
    said: list[str] = []
    free_later(held)

    done = checking.check(ROUND, "B1", by="coder", say=said.append)

    assert done.passed and done.lane is None and ran(path)[0]["check_lock"] == 1
    assert said.count("lane far: the machines record has no machine far; "
                      "moxi machines add far") == 1
    assert lanes.lane.relayed() == []


def test_a_plain_check_passes_over_every_lane_with_machines_absent(
        build, lanes, machines_absent):
    path, _tree, _made = build
    lanes.configure(recorded=False)
    said: list[str] = []

    done = checking.check(ROUND, "B1", by="coder", say=said.append)

    assert done.passed and done.lane is None
    assert said[0] == ("lane far: machines isn't installed, so no lane is used; "
                       "moxi install machines")


@pytest.mark.parametrize("absent, reason, fix", [
    ("unrecorded", "the machines record has no machine far", "moxi machines add far"),
    ("reach none", "the machine far has reach none, so Moxi doesn't reach it from here",
     "moxi machines set far --reach ssh --host <host>"),
    ("not installed", "machines isn't installed, so no lane is used",
     "moxi install machines")])
def test_lane_on_an_absent_machine_is_refused_with_nothing_sent(
        build, lanes, monkeypatch, machines_record, absent, reason, fix):
    path, _tree, _made = build
    lanes.configure(recorded=False)
    if absent == "reach none":
        machines_record.add("far", reach="none", os="linux")
    if absent == "not installed":
        monkeypatch.setattr(own, "machines_api", lambda: None)

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder", lane="far")

    [unmet] = caught.value.unmet
    assert (unmet.reason, unmet.fix) == (f"lane far: {reason}", fix)
    assert ran(path) == [] and lanes.lane.relayed() == []


def test_lane_is_refused_when_that_lane_is_not_ready(build, lanes):
    path, _tree, _made = build
    lanes.configure(lane=f"preflight = [{json.dumps(shlex.join([PY, '-c', 'raise SystemExit(3)']))}]")

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder", lane="far")

    assert "is not ready" in caught.value.unmet[0].reason
    assert ran(path) == [] and lanes.lane.tree_dirs() == []


GONE = """
import json, sys
out = sys.stdout.buffer
line = sys.stdin.buffer.readline()
sys.stdin.buffer.read(int(line.split()[1]))
body = json.dumps({"check_lock": 1}).encode()
out.write(b"placed %d\\n" % len(body) + body)
out.flush()
"""


def test_a_lane_lost_after_its_place_records_nothing_and_never_falls_back(
        build, lanes, holder):
    path, _tree, _made = build
    lanes.configure(ssh=[PY, "-c", GONE])
    held = holder(checking.lock_file())
    said: list[str] = []

    def say(line: str) -> None:
        # The coordinated wait keeps saying the local reason while the lane is tried.
        said.append(line)

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder", say=say)
    held.stdin.close()

    [unmet] = caught.value.unmet
    assert "was lost mid-run" in unmet.reason and "it may have run there" in unmet.fix
    assert ran(path) == []
    assert any(line.startswith("waiting for the machine's check lock") for line in said)


@pytest.mark.parametrize("wait", [True, False], ids=["waiting", "no-wait"])
def test_if_due_yields_to_a_check_recorded_while_a_lane_placed_it(
        build, lanes, holder, monkeypatch, tmp_path, wait):
    path, tree, made = build
    lanes.configure()
    held = holder(checking.lock_file())
    hand: list[dict] = []
    real_read = sending.PollSession.read

    def read(poll, until):
        # Another caller's check records its run at the tip as the lane places this one.
        answer = real_read(poll, until)
        if answer is not None and answer[0] == "placed" and not hand:
            hand.append(ran_at_tip(path, tree.rev(), 5, tmp_path))
        return answer
    monkeypatch.setattr(sending.PollSession, "read", read)

    done = checking.check(ROUND, "B1", by="coder", wait=wait, if_due=True)
    held.stdin.close()

    assert hand and isinstance(done, checking.NotRun)
    assert done.run["n"] == hand[0]["n"] and done.exit_code == 5
    assert [one["n"] for one in ran(path)] == [hand[0]["n"]]
    assert not list(made.scratch.glob("check-*.log"))
    assert check_line.tickets(checking.lock_file()) == []
    assert wait_for(lambda: check_line.holder(lanes.lane.lock) is None,
                    timeout=PROC_WAIT_S)
    assert lanes.lane.tree_dirs() == []


def test_lane_naming_a_lane_the_project_does_not_send_to_is_refused(build, lanes):
    path, _tree, _made = build
    lanes.configure(named=False)

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder", lane="far")

    assert caught.value.unmet[0].reason == (
        "proj-a sends no check to a lane far: its lanes are none")
    assert lanes.lane.relayed() == []


def test_urgent_with_lane_and_a_step_with_lane_are_refused(build, lanes):
    lanes.configure()
    with pytest.raises(BadArgument, match=r"--here \(or --urgent\) keeps the check on this machine"):
        checking.check(ROUND, "B1", by="coder", urgent=True, lane="far")
    with pytest.raises(BadArgument, match="a command step of your own runs here"):
        checking.check(ROUND, "B1", by="coder", step="staging", lane="far")
    assert main(["check", ROUND, "B1", "--urgent", "--lane", "far"]) != 0


class FreeOnceWaiting:
    """A stderr that passes on what is written and lets `held`'s lock go once a line says
    that the check waits for the lock, or after `after_s` at the latest: a check that is
    slow to reach the lock still finds it held."""

    def __init__(self, held, to, after_s: float = PROC_WAIT_S):
        self.held, self.to, self.text = held, to, ""
        self.timer = threading.Timer(after_s, self.free)
        self.timer.daemon = True
        self.timer.start()

    def free(self) -> None:
        self.timer.cancel()
        if not self.held.stdin.closed:
            self.held.stdin.close()

    def write(self, text: str) -> int:
        self.text += text
        if "waiting for the machine's check lock" in self.text:
            self.free()
        return self.to.write(text)

    def __getattr__(self, name):
        return getattr(self.to, name)


def test_here_and_urgent_each_keep_the_check_here_with_the_same_output(
        build, lanes, holder, capsys, monkeypatch):
    path, _tree, _made = build
    lanes.configure()
    said = {}
    for flag in ("--here", "--urgent"):
        held = holder(checking.lock_file())
        with monkeypatch.context() as patch:
            patch.setattr(sys, "stderr", FreeOnceWaiting(held, sys.stderr))
            assert main(["check", ROUND, "B1", flag]) == 0
        found = capsys.readouterr()
        said[flag] = [re.sub(r"pid [0-9]+|[0-9.]+ s|check-[0-9]+\.log|after .*", "N", line)
                      for line in (found.out + found.err).splitlines()]
    assert said["--here"] == said["--urgent"]
    assert [one["check_lock"] for one in ran(path)] == [1, 1]
    assert not any("lane" in one for one in ran(path))
    assert lanes.lane.relayed() == []


@pytest.mark.parametrize("flag", ["--here", "--urgent"])
def test_here_and_urgent_are_each_refused_beside_lane(build, lanes, capsys, flag):
    from moxi_rounds import cloud_check

    path, _tree, _made = build
    lanes.configure()
    assert main(["check", ROUND, "B1", flag, "--lane", "far"]) == 2
    err = capsys.readouterr().err
    assert ("--here (or --urgent) keeps the check on this machine, and --lane sends it "
            "to another") in err
    assert ran(path) == [] and lanes.lane.relayed() == []
    with pytest.raises(BadArgument, match=r"takes no --here \(or --urgent\) or --lane"):
        cloud_check.refuse_elsewhere(urgent=True, lane=None)


# -- which checks may go -----------------------------------------------------------------

def test_a_check_by_ci_runs_here_and_lane_refuses_it(build, lanes, holder):
    path, _tree, _made = build
    lanes.configure(project='ci = { workflows = ["a.yml"], local = "none" }')

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder", lane="far")

    [unmet] = caught.value.unmet
    assert unmet.reason == ("a check by CI runs here: its local part reads this "
                            "machine's CI state; --full can go to a lane")
    assert unmet.fix.endswith("--full --lane far")
    assert lanes.lane.relayed() == []


def test_full_in_a_project_with_ci_may_go_to_a_lane(build, lanes):
    path, _tree, _made = build
    lanes.configure(project='ci = { workflows = ["a.yml"], local = "none" }')

    done = checking.check(ROUND, "B1", by="coder", full=True, lane="far")

    assert done.passed and ran(path)[0]["lane"] == "far"


def test_a_queue_project_s_scoped_check_goes_with_its_base_filled(build, lanes, repo):
    path, _tree, _made = build
    lanes.configure(project='land = "queue"', scoped=True)

    done = checking.check(ROUND, "B1", by="coder", lane="far")

    event = ran(path)[0]
    assert done.passed and event["lane"] == "far"
    assert event["argv"] == [*[places.contract_home(word) for word in lanes.words],
                             "scoped", repo.rev("main")]
    assert lanes.out(event)["words"] == ["scoped", repo.rev("main")]


def test_a_scoped_check_that_goes_to_a_lane_carries_its_pick(
        build, lanes, holder, monkeypatch):
    path, _tree, _made = build
    pick = shlex.join([PY, "-c", "print('{\"packages\": [\"a\"]}')"])
    lanes.configure(project='land = "queue"', scoped=True,
                    check=f", pick = {{ command = {json.dumps(pick)} }}")
    tickets: list[dict] = []
    original_take = check_line.take

    def take(lock_path, fields):
        tickets.append(dict(fields))
        return original_take(lock_path, fields)

    monkeypatch.setattr(check_line, "take", take)
    held = holder(checking.lock_file())

    done = checking.check(ROUND, "B1", by="coder")
    held.stdin.close()

    [ticket] = tickets
    assert ticket["lanes"] == ["far"]
    assert (ticket["pick"], ticket["pick_folder"]) == (["a"], "{name}")
    [event] = ran(path)
    assert done.passed and event["lane"] == "far"
    assert (event["pick"], event["pick_folder"]) == (["a"], "{name}")


def far_admits_by_package(lanes: Lanes, held) -> None:
    """The far side's settings, two places that admit by package, with proj-a's repo
    figure 64 MiB and the package `a`'s far past any memory; its place 1 held by
    `held`."""
    from moxi import proc

    config = Path(checking.paths.LAYOUT.config_file(lanes.lane.env))
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("[check_lock]\nat_once = 2\nneed_mib = 64\nby_package = true\n"
                      "peak_min_runs = 1\n", encoding="utf-8")
    lock = lanes.lane.lock
    check_line.peaks_file(lock, check_line.system_measure()).write_text(json.dumps({"proj-a": {"check": [64]}}),
                                           encoding="utf-8")
    check_line.package_peaks_file(lock, check_line.system_measure()).write_text(
        json.dumps({"proj-a": {"check": {"a": [1_000_000_000]}}}), encoding="utf-8")
    check_line.write_holder(lock, {
        "pid": held.pid, "created": proc.identity(held.pid).started, write.ROUND: "p/held",
        "stage": "B1", "step": "check", "repo": "p", "check_lock": 1, "memory_mib": 64})


def test_a_far_side_that_reads_no_pick_in_the_request_admits_by_its_repo_figure(
        build, lanes, holder, monkeypatch):
    from moxi_rounds import sending

    path, _tree, _made = build
    pick = shlex.join([PY, "-c", "print('{\"packages\": [\"a\"]}')"])
    lanes.configure(project='land = "queue"', scoped=True,
                    check=f", memory_mib = 64, pick = {{ command = {json.dumps(pick)} }}")
    held = holder(lanes.lane.lock)
    far_admits_by_package(lanes, held)

    # Sent with its pick, the far side admits by the pick's estimate, and is busy.
    with pytest.raises(Refused) as refused:
        checking.check(ROUND, "B1", by="coder", lane="far", wait=False)
    assert "its pick's estimate 976562.5G" in str(refused.value)
    assert ran(path) == []

    # A near side of older Moxi sends no pick: the far side's repo figure admits it.
    original = sending.request_of
    sent: list[dict] = []

    def older(**given):
        request = {key: value for key, value in original(**given).items()
                   if key not in ("pick", "pick_folder", "workers")}
        sent.append(request)
        return request

    monkeypatch.setattr(sending, "request_of", older)
    done = checking.check(ROUND, "B1", by="coder", lane="far", wait=False)
    held.stdin.close()

    assert "pick" not in sent[0]
    [event] = ran(path)
    assert done.passed and event["lane"] == "far" and event["lane_check_lock"] == 2
    assert event["pick"] == ["a"]


# -- the lane's words --------------------------------------------------------------------

def test_the_lane_s_memory_is_its_table_s_else_the_check_s_else_kept(write_config):
    def words(lane: str, check: str = "") -> list[str]:
        write_config('[projects.proj-a]\ncheck = { command = '
                     f'"run {{memory_mib}}"{check} }}\n[projects.proj-a.lanes.far]\n{lane}\n')
        return checking.lane_words(own.load(), "proj-a", "far", "command")

    assert words("memory_mib = 512", ", memory_mib = 4096") == ["run", "512"]
    assert words("", ", memory_mib = 4096") == ["run", "4096"]
    assert words("") == ["run", "{memory_mib}"]
    assert words('command = "lane {memory_mib}"\nmemory_mib = 256') == ["lane", "256"]


def test_the_lane_s_time_limit_ends_its_run(build, lanes):
    path, _tree, _made = build
    lanes.words = [PY, "-c", "import time; time.sleep(60)", str(checking.lock_file())]
    lanes.configure(lane="timeout_s = 1", check=", timeout_s = 600")

    done = checking.check(ROUND, "B1", by="coder", lane="far")

    assert done.exit_code is None and ran(path)[0]["exit_code"] is None


# -- the gate and its readers ------------------------------------------------------------

def seen(path: Path, repo) -> object:
    return checking.seen_of(folded(path), ROUND, settings=own.load())["B1"]


def met(path: Path, repo) -> bool:
    return checking.met(folded(path), "B1", seen(path, repo))


def test_a_lane_pass_meets_the_gate_after_its_words_change_and_the_lane_is_gone(
        build, lanes, repo):
    path, _tree, _made = build
    lanes.configure(lane=f"command = {json.dumps(shlex.join([*lanes.words, 'lane']))}")
    checking.check(ROUND, "B1", by="coder", lane="far")
    assert met(path, repo)

    lanes.configure(lane=f"command = {json.dumps(shlex.join([*lanes.words, 'lane', '-v']))}")
    assert met(path, repo)

    lanes.configure(named=False)
    assert met(path, repo)


def test_a_run_here_then_on_a_lane_are_both_read_beside_this_machine_s_words(
        build, lanes, repo):
    path, _tree, _made = build
    lanes.configure(lane=f"command = {json.dumps(shlex.join([*lanes.words, 'lane']))}")
    checking.check(ROUND, "B1", by="coder")
    assert seen(path, repo).check == (*lanes.words, "here", str(repo.root))
    assert met(path, repo)

    checking.check(ROUND, "B1", by="coder", lane="far")
    assert seen(path, repo).check == (*lanes.words, "here", str(repo.root))
    assert met(path, repo)


def test_show_s_and_the_board_s_check_lines_name_the_lane(build, lanes):
    path, _tree, _made = build
    lanes.configure()
    checking.check(ROUND, "B1", by="coder", lane="far")
    state = folded(path)
    build_now = builds.current(state, "B1")

    run = showing.check_run(state, build_now)
    assert run["lane"] == "far"
    assert showing.check_line(run).endswith(" on lane far")
    part = types.SimpleNamespace(state=state)
    assert [one["lane"] for one in board._runs(part, "check", "B1")] == ["far"]


def test_the_verb_says_the_lane_the_check_ran_on(build, lanes, capsys):
    lanes.configure()

    assert main(["check", ROUND, "B1", "--lane", "far"]) == 0

    said = capsys.readouterr().out
    assert f" on lane far ({serving.host_name()}): passed" in said.splitlines()[0]
