"""The doctor's lane row, `lane <name>`, with no ssh: the lane's `ssh` words are a
stand-in that drops ssh's options and host and relays the session to a real `moxi
rounds serve --probe` with a state and cache folder of its own, as another machine
would have. The stand-in can spoil the session the way a bad ssh would: change a byte
of what it passes, or never pass on stdin's end. And the check lock row's holder and
waiter name the machine a run came from. A lane whose machine the machines record lacks or
doesn't reach gets a warn row with its fix, and with machines absent one `lanes` row warns."""

from __future__ import annotations

import atexit
import hashlib
import json
import os
import shlex
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path
from unittest.mock import Mock

import pytest
from moxi import proc
from moxi.cli import main as moxi_main
from moxi.doctor import Row
from moxi_dev.testing import PROC_WAIT_S, wait_for

from moxi_rounds import check_line, checking, doctor, frames, paths, sending, serving, sweeping
from moxi_rounds.errors import UnfencedTest

from lane_record import MachinesRecord

PY = sys.executable

#: The far side: `serve --probe` when the session's far word asks for it, with the
#: probe's wait for stdin's end cut short when the mode is "noeof".
FAR = textwrap.dedent("""
    import sys
    from moxi_rounds import cli, serving
    mode, far_word = sys.argv[1:3]
    if mode == "noeof":
        serving.PROBE_EOF_WAIT_S = 1.0
    probe = ["--probe"] if far_word.endswith(" --probe") else []
    sys.exit(cli.main(["serve", *probe]))
    """)

#: The stand-in for ssh: its own arguments are the far home, the mode and the record
#: file; the rest are the session's words. It reads the whole of stdin, changes its last
#: byte when the mode is "flip", passes it to the far side, and passes on stdin's end
#: unless the mode is "noeof"; with "nogit" the far side has no git on its PATH. Then it
#: notes the words it was given.
RELAY = textwrap.dedent("""
    import json, os, subprocess, sys
    far_home, mode, record = sys.argv[1:4]
    if sys.platform == "win32":
        import msvcrt
        msvcrt.setmode(0, os.O_BINARY)
    env = {key: value for key, value in os.environ.items() if key not in LOCATORS}
    env[HOME] = far_home
    if mode == "nogit":
        empty = os.path.join(far_home, "empty-bin")
        os.makedirs(empty, exist_ok=True)
        env["PATH"] = empty
    child = subprocess.Popen([sys.executable, "-c", FAR, mode, sys.argv[-1]],
                             stdin=subprocess.PIPE, env=env)
    data = bytearray()
    while True:
        chunk = os.read(0, 65536)
        if not chunk:
            break
        data += chunk
    if mode == "flip" and data:
        data[-1] ^= 0xFF
    child.stdin.write(bytes(data))
    child.stdin.flush()
    if mode != "noeof":
        child.stdin.close()
    code = child.wait()
    with open(record, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"words": sys.argv[4:]}) + "\\n")
    sys.exit(code)
    """).replace("LOCATORS", repr(tuple(paths.LOCATOR_ENVS))).replace(
    "HOME]", f"{paths.HOME_ENV!r}]").replace("FAR,", f"{FAR!r},")


def stand_in(code: int, said: str) -> list[str]:
    """An ssh that writes `said` to stderr and exits `code`."""
    return [PY, "-c", f"import sys; sys.stderr.write({said!r} + '\\n'); sys.exit({code})"]


class Far:
    """The lane `far`, through the stand-in, its far side's folders under `home`: the
    machine `far` of the test's machines record, which the project `proj-a` names."""

    def __init__(self, write_config, tmp_path: Path):
        self.write_config = write_config
        self.home = tmp_path / "far"
        self.relay_log = tmp_path / "relay.jsonl"
        env = {key: value for key, value in os.environ.items()
               if key not in paths.LOCATOR_ENVS}
        env[paths.HOME_ENV] = str(self.home)
        self.env = env
        self.lock = checking.lock_file(env)

    def holds_repo(self, git_repo) -> Path:
        """Give the lane a bare repository of proj-a, as a check sent from a machine
        `near-test` leaves it, with the test repo's `main`; that repository."""
        bare = serving.repo_dir("near-test", "proj-a", env=self.env)
        bare.parent.mkdir(parents=True, exist_ok=True)
        git_repo.git("init", "--quiet", "--bare", str(bare))
        git_repo.git("push", "--quiet", str(bare), "main:main")
        return bare

    def ssh(self, mode: str = "plain") -> list[str]:
        return [PY, "-c", RELAY, str(self.home), mode, str(self.relay_log)]

    def configure(self, *, ssh: list[str] | None = None, mode: str = "plain",
                  preflight: list[str] | None = None, moxi: str = "",
                  recorded: bool = True) -> None:
        preflight_line = ("" if preflight is None
                          else f"preflight = {json.dumps(preflight)}\n")
        if recorded:
            MachinesRecord().add("far", host="far-test", ssh=ssh or self.ssh(mode),
                                 **({"moxi": moxi} if moxi else {}))
        self.write_config(
            f"[projects.proj-a]\ncheck = {{ command = \"run the check\" }}\n"
            f"[projects.proj-a.lanes.far]\n{preflight_line}")

    def relayed(self) -> list[dict]:
        if not self.relay_log.exists():
            return []
        return [json.loads(line) for line in self.relay_log.read_text().splitlines()]


@pytest.fixture
def far(write_config, tmp_path, fenced):
    return Far(write_config, tmp_path)


def lane_rows() -> list[Row]:
    return [asked.row() for asked in doctor._ask_lanes()]


def lane_row() -> Row:
    [row] = lane_rows()
    assert isinstance(row, Row) and (row.module, row.name) == ("rounds", "lane far")
    return row


def line(*words: str) -> str:
    return shlex.join([PY, "-c", *words])


# -- ok ----------------------------------------------------------------------------------

def test_a_lane_that_answers_the_probe_is_ok_and_says_what_the_far_side_has(far):
    far.configure(preflight=[line("print('ready')")])

    row = lane_row()

    assert row.state == "ok", row
    assert row.detail.startswith(f"{serving.host_name()}: version {frames.VERSION}, "
                                 f"{os.cpu_count()} CPUs, ")
    assert "git version" in row.detail
    assert "its check lock: free, 0 waiting" in row.detail
    assert row.detail.endswith("the probe's 256 bytes and their end came through; the "
                               "preflight of proj-a passes there")
    [relayed] = far.relayed()
    assert relayed["words"][-2:] == ["far-test", "moxi rounds serve --probe"]
    assert "ControlMaster=no" in relayed["words"] and "BatchMode=yes" in relayed["words"]


def test_no_lane_is_no_row(write_config, fenced):
    write_config("[projects.proj-a]\ncheck = { command = \"run the check\" }\n")

    assert lane_rows() == []


def test_the_lane_row_is_among_the_doctors_rows(far, add_project):
    add_project("proj-a")
    far.configure()

    names = [row.name for row in doctor.rows()]

    assert names.index("lane far") == names.index("check lock") + 1


def test_the_far_check_locks_holder_is_named_with_the_machine_it_came_from(far):
    far.configure()
    check_line.write_holder(far.lock, {**check_line.me(), "round": "proj-a/x",
                                       "stage": "B1", "step": "check", "repo": "proj-a",
                                       "from_host": "near-box", "output": "x.log"})

    row = lane_row()

    assert row.state == "ok", row
    assert ("its check lock: held (proj-a/x B1, repo proj-a, from near-box) for 0 min, "
            "0 waiting") in row.detail



def assert_remedy(row, problem, words=None, command=None):
    assert (row.problem, row.fix_words, row.fix_command) == (problem, words, command)


# -- each warn -----------------------------------------------------------------------------

def test_no_ssh_client_here_is_a_warn_naming_it(far):
    far.configure(ssh=["no-such-ssh-client-anywhere"])

    row = lane_row()

    assert row.state == "warn"
    assert row.detail.startswith("no ssh client here: 'no-such-ssh-client-anywhere'")
    assert row.fix.endswith("or moxi machines set far --ssh <the client's path>")
    assert_remedy(row, "Rounds cannot find the SSH client configured for this lane")
    assert far.relayed() == []


def test_a_host_not_reached_is_a_warn_with_ssh_s_words(far):
    far.configure(ssh=stand_in(255, "ssh: connect to host far-test port 22: timed out"))

    row = lane_row()

    assert row.state == "warn"
    assert row.detail == ("lane far: ssh could not reach far-test: ssh: connect to host "
                          "far-test port 22: timed out")
    assert row.fix == ("check that ssh far-test works here with no prompt, or moxi "
                       "machines set far --host <host>")
    assert_remedy(row, "The lane did not return a usable response to the test over SSH")


def test_serve_missing_there_is_a_warn_with_the_fix(far):
    far.configure(ssh=stand_in(127, "bash: moxi: command not found"))

    row = lane_row()

    assert row.state == "warn"
    assert row.detail.startswith("lane far: moxi rounds serve is missing on far-test")
    assert row.fix == ("install Moxi on far-test, or moxi machines set far --moxi <the "
                       "command that runs it there>")
    assert_remedy(row, "The lane did not return a usable response to the test over SSH")


def test_serve_failing_to_start_there_gives_its_last_stderr_lines(far):
    far.configure(ssh=stand_in(1, "ImportError: cannot import name 'frames'"))

    row = lane_row()

    assert row.state == "warn"
    assert row.detail.startswith("lane far: moxi rounds serve failed to start on far-test")
    assert "ImportError: cannot import name 'frames'" in row.detail
    assert row.fix == serving.fix_line("far-test")
    assert_remedy(row, "The lane did not return a usable response to the test over SSH")


def test_serve_of_another_version_there_is_a_warn_naming_both(far, monkeypatch):
    far.configure()
    monkeypatch.setattr(frames, "VERSION", frames.VERSION + 1)

    row = lane_row()

    assert row.state == "warn"
    assert row.detail.startswith("lane far: far-test refused the probe: ")
    assert str(frames.VERSION) in row.detail and str(frames.VERSION - 1) in row.detail
    assert row.fix == serving.fix_line(serving.host_name())
    assert_remedy(row, "The lane did not return a usable response to the test over SSH")


def test_a_session_that_passes_too_few_bytes_is_a_warn(far, monkeypatch):
    far.configure()
    monkeypatch.setattr(sending, "probe", Mock(return_value={"length": 255}))

    row = lane_row()

    assert row.state == "warn"
    assert "the far side read 255 bytes of the 256 sent" in row.detail
    assert_remedy(row, "The lane received a different amount of input than SSH sent",
                  "Use an SSH client and server for far-test that pass input unchanged and "
                  "signal its end, or set the client's words with moxi machines set far "
                  "--ssh followed by the SSH command words")


def test_a_session_that_changes_a_byte_is_a_warn(far):
    far.configure(mode="flip")

    row = lane_row()

    assert row.state == "warn"
    assert row.detail.startswith("the ssh session here does not carry binary stdin or its "
                                 "end: the 256 bytes the far side read differ from those "
                                 "sent; ")
    assert_remedy(row, "The input reached the lane with different bytes than were sent over SSH",
                  "Use an SSH client and server for far-test that pass input unchanged and "
                  "signal its end, or set the client's words with moxi machines set far "
                  "--ssh followed by the SSH command words")


def test_a_session_that_does_not_pass_on_stdin_s_end_is_a_warn(far):
    far.configure(mode="noeof")

    row = lane_row()

    assert row.state == "warn"
    assert row.detail.startswith("the ssh session here does not carry binary stdin or its "
                                 "end: the far side did not see stdin's end after the "
                                 "payload; ")
    assert_remedy(row, "The lane did not see the end of its input over SSH",
                  "Use an SSH client and server for far-test that pass input unchanged and "
                  "signal its end, or set the client's words with moxi machines set far "
                  "--ssh followed by the SSH command words")


def test_no_git_there_is_a_warn(far):
    far.configure(mode="nogit")

    row = lane_row()

    assert row.state == "warn"
    assert row.detail.startswith(f"no git on {serving.host_name()}, which a lane's run "
                                 "needs there; ")
    assert_remedy(row, "Git is missing from the lane's SSH session",
                  f"Install Git on {serving.host_name()} and put it on the PATH used by SSH sessions")


def test_a_failing_preflight_line_is_a_warn_naming_the_project_and_line(far, git_repo):
    failing = line("print('node is missing'); raise SystemExit(3)")
    far.configure(preflight=[line("print('fine')"), failing])
    far.holds_repo(git_repo)

    row = lane_row()

    assert row.state == "warn"
    assert row.detail.startswith(f"project proj-a's preflight fails on "
                                 f"{serving.host_name()}: the preflight line {failing!r} "
                                 "exited 3; its output ended: node is missing")
    assert_preflight_remedy(row)


def assert_preflight_remedy(row):
    assert_remedy(row, "A project's preflight check failed on this lane",
                  f"Fix the reported problem on {serving.host_name()} or correct the preflight "
                  "line under [projects.proj-a.lanes.far]")


def test_a_missing_preflight_result_is_a_warn(far, monkeypatch):
    far.configure(preflight=["run the preflight"])
    monkeypatch.setattr(sending, "probe", Mock(return_value={
        "length": len(sending.PROBE_PAYLOAD),
        "sha256": hashlib.sha256(sending.PROBE_PAYLOAD).hexdigest(),
        "eof": True,
        "git": "git version 2.50.0",
    }))

    row = lane_row()

    assert row.state == "warn"
    assert "it gave no result for this project's lines" in row.detail
    assert_remedy(row, "The lane did not report the result of a project's preflight check",
                  "Fix the reported problem on far-test or correct the preflight "
                  "line under [projects.proj-a.lanes.far]")


def test_a_preflight_a_check_got_through_there_lately_is_not_run_again(far, git_repo):
    from moxi_rounds import preflight_passes

    failing = line("raise SystemExit(3)")
    far.configure(preflight=[failing])
    far.holds_repo(git_repo)
    preflight_passes.passed("far", "far-test", "proj-a", [failing])

    row = lane_row()

    assert row.state == "ok", row
    assert "the preflight of proj-a is not run again: a check got through it there at " \
        in row.detail

    far.configure(preflight=[failing, line("print('new')")], recorded=False)
    row = lane_row()
    assert row.state == "warn" and "proj-a's preflight fails" in row.detail


def test_a_kept_preflight_pass_stands_for_its_lines_host_and_hours_alone():
    from moxi_rounds import preflight_passes as passes

    passes.passed("far", "far-test", "proj-a", ["one", "two"])
    now = time.time()
    assert passes.stands("far", "far-test", "proj-a", ["one", "two"], now=now + 60)
    assert passes.stands("far", "far-test", "proj-a", ["one"], now=now + 60) is None
    assert passes.stands("far", "other", "proj-a", ["one", "two"], now=now + 60) is None
    late_s = now + passes.STANDS_S + 60
    assert passes.stands("far", "far-test", "proj-a", ["one", "two"], now=late_s) is None

    passes.failed("far", "far-test", "proj-a")
    assert passes.stands("far", "far-test", "proj-a", ["one", "two"], now=now) is None
    passes.failed("far", "far-test", "proj-a")

    where = passes.path("far", "far-test", "proj-a")
    for kept in ("not json", "[]", '{"lines": ["one"], "at": 5}'):
        where.write_text(kept, encoding="utf-8")
        assert passes.stands("far", "far-test", "proj-a", ["one"], now=now) is None


#: A preflight line that passes only in a tree of the test repo: it reads a file `main`
#: tracks.
NEEDS_TREE = line("open('README').read()")


def test_a_line_that_needs_the_tree_passes_in_a_tree_of_the_lanes_repository(far,
                                                                             git_repo):
    far.configure(preflight=[NEEDS_TREE])
    far.holds_repo(git_repo)

    row = lane_row()

    assert row.state == "ok", row
    assert row.detail.endswith("; the preflight of proj-a passes there, in a tree of its "
                               "branch main")


def test_a_line_that_needs_the_tree_is_not_tried_where_the_lane_holds_none(far):
    far.configure(preflight=[line("print('fine')"), NEEDS_TREE])

    row = lane_row()

    assert row.state == "ok", row
    assert row.detail.endswith(f"; the preflight line {NEEDS_TREE!r} of proj-a is not "
                               "tried: it needs the repo's tree, and the lane holds none "
                               "yet")


def test_a_preflight_line_whose_program_is_missing_is_still_a_warn(far):
    missing = "no-such-program-of-the-probe --version"
    far.configure(preflight=[missing])

    row = lane_row()

    assert row.state == "warn"
    assert row.detail.startswith(f"project proj-a's preflight fails on "
                                 f"{serving.host_name()}: the preflight line {missing!r} "
                                 "could not start: ")
    assert "it ran in an empty folder there, as the lane holds none yet; " in row.detail
    assert_preflight_remedy(row)


def test_a_failing_line_in_the_lanes_tree_names_the_private_files_it_lacks(far, git_repo):
    failing = line("raise SystemExit(open('.env').read())")
    far.configure(preflight=[failing])
    far.holds_repo(git_repo)

    row = lane_row()

    assert row.state == "warn"
    assert ("; it ran in a tree of its branch main there, which holds none of the "
            "private files a check brings; ") in row.detail
    assert_preflight_remedy(row)


@pytest.mark.parametrize("failed", [None, {"reason": "the preflight line 'x' exited 3",
                                           "line": "x", "exit_code": 3, "tail": ""}],
                         ids=["passes", "fails"])
def test_an_answer_of_an_older_far_side_reads_as_before(far, monkeypatch, failed):
    from moxi_rounds import sending

    far.configure(preflight=["x"])
    probe = sending.probe

    def older(name, lane, preflight):
        found = probe(name, lane, preflight)
        del found["preflight_where"]
        return {**found, "preflight": {"proj-a": failed}}

    monkeypatch.setattr(sending, "probe", older)

    row = lane_row()

    if failed is None:
        assert row.state == "ok"
        assert row.detail.endswith("; the preflight of proj-a passes there")
    else:
        assert row.state == "warn"
        assert row.detail.startswith(f"project proj-a's preflight fails on "
                                     f"{serving.host_name()}: the preflight line 'x' "
                                     f"exited 3; {serving.host_name()}: version ")
        assert_preflight_remedy(row)


# -- several lanes --------------------------------------------------------------------------

@pytest.fixture
def two_lanes(write_config, add_project, fenced, monkeypatch):
    """proj-a names the lanes `first` and `second`. A probe of either says it began, waits
    for its lane's `go`, and then finds the lane down; the rows need no far side."""
    add_project("proj-a")
    for name in ("first", "second"):
        MachinesRecord().add(name, host=f"{name}-test", ssh=[PY])
    write_config("[projects.proj-a]\ncheck = { command = \"run the check\" }\n"
                 "[projects.proj-a.lanes.first]\n[projects.proj-a.lanes.second]\n")
    began = {name: threading.Event() for name in ("first", "second")}
    go = {name: threading.Event() for name in began}

    def probe(name, lane, preflight):
        began[name].set()
        go[name].wait(PROC_WAIT_S)
        raise sending.Unreachable(name, f"lane {name} is down", "look at it")

    monkeypatch.setattr(sending, "probe", probe)
    yield began, go
    for one in go.values():
        one.set()


def test_the_lanes_are_asked_side_by_side_and_their_rows_keep_the_named_order(two_lanes):
    began, go = two_lanes
    asked = doctor._ask_lanes()
    # Both are under way with neither answered, and the second answers first.
    assert began["first"].wait(PROC_WAIT_S) and began["second"].wait(PROC_WAIT_S)
    go["second"].set()
    assert asked[1].row().name == "lane second"
    go["first"].set()

    assert [(row.name, row.detail) for row in (one.row() for one in asked)] == [
        ("lane first", "lane first is down"), ("lane second", "lane second is down")]


def test_lanes_that_answer_stand_after_the_check_lock_in_the_named_order(two_lanes):
    _, go = two_lanes
    for one in go.values():
        one.set()

    names = [row.name for row in doctor.rows()]

    at = names.index("check lock")
    assert names[at + 1:at + 3] == ["lane first", "lane second"]


def test_a_late_lane_that_answers_before_the_deadline_gives_its_row(two_lanes,
                                                                  monkeypatch):
    _, go = two_lanes
    monkeypatch.setattr(doctor, "LANES_WAIT_S", 0.2)
    monkeypatch.setattr(doctor, "LANES_DEADLINE_S", 2.0)
    go["second"].set()
    rows, names = doctor.rows(), []
    while "private files" not in names:
        names.append(next(rows).name)

    assert "lane first" not in names
    go["first"].set()
    [row] = [row for row in rows if row.name == "lane first"]
    assert row.detail == "lane first is down"


@pytest.fixture
def one_ready_lane(two_lanes, monkeypatch):
    _, go = two_lanes
    asked = doctor._ask_lanes()
    go["second"].set()
    assert asked[1].row().name == "lane second"
    monkeypatch.setattr(doctor, "_ask_lanes", lambda: asked)
    monkeypatch.setattr(doctor, "LANES_WAIT_S", 0.0)
    monkeypatch.setattr(doctor, "LANES_DEADLINE_S", 0.0)
    return asked, go


def test_the_core_doctor_keeps_rounds_rows_with_an_unanswered_leftovers_scan(
    one_ready_lane, monkeypatch, capsys,
):
    started, release, finished = (threading.Event() for _ in range(3))
    original_index = doctor._index

    def scan(**kwargs):
        started.set()
        try:
            release.wait(PROC_WAIT_S)
            return Mock(clear=True)
        finally:
            finished.set()

    def index_after_scan_started(homes):
        assert started.wait(PROC_WAIT_S), "the scan waits for the index row"
        return original_index(homes)

    monkeypatch.setattr(sweeping, "account", scan)
    monkeypatch.setattr(doctor, "_index", index_after_scan_started)
    monkeypatch.setattr(doctor, "_legacy", lambda: iter([Row("rounds", "bookkeeping", "ok", "")]))
    monkeypatch.setattr(doctor, "_small_fixes", lambda: iter([Row("rounds", "small fixes", "ok", "")]))
    capsys.readouterr()
    try:
        moxi_main(["doctor", "rounds", "--json"])
        rows = [row for row in json.loads(capsys.readouterr().out) if row["module"] == "rounds"]
        names = [row["name"] for row in rows]
        assert "DOCTOR" not in names
        assert names[names.index("check lock") + 1:] == [
            "lane second", "bookkeeping", "private files", "small fixes", "lane first", "leftovers"]
        [late] = [row for row in rows if row["name"] == "leftovers"]
        assert late["state"] == "warn"
        assert "scan had not finished" in late["problem"].lower()
        assert late["fix_words"] and late["fix_command"] == "moxi doctor rounds"
    finally:
        release.set()
        if started.is_set():
            assert finished.wait(PROC_WAIT_S)


@pytest.mark.parametrize("error", [ValueError, UnfencedTest])
def test_the_leftovers_scan_error_comes_after_the_late_lane(one_ready_lane, monkeypatch, error):
    failure = error("scan broke")
    monkeypatch.setattr(doctor, "_leftovers", Mock(side_effect=failure))
    monkeypatch.setattr(doctor, "LANES_DEADLINE_S", 0.3)
    rows = doctor.rows()
    while next(rows).name != "check lock":
        pass

    assert [next(rows).name for _ in range(3)] == ["lane second", "private files", "lane first"]
    with pytest.raises(error) as raised:
        next(rows)
    assert raised.value is failure


def test_a_small_fixes_error_comes_after_the_rows_already_read(one_ready_lane, monkeypatch):
    monkeypatch.setattr(doctor, "_small_fixes", Mock(side_effect=ValueError("small fixes broke")))
    rows = doctor.rows()
    while next(rows).name != "check lock":
        pass

    assert [next(rows).name for _ in range(2)] == ["lane second", "private files"]
    with pytest.raises(ValueError, match="small fixes broke"):
        next(rows)


def test_a_lane_answer_after_the_deadline_is_used_if_its_row_is_still_unread(one_ready_lane):
    asked, go = one_ready_lane
    rows = doctor.rows()
    while next(rows).name != "private files":
        pass

    go["first"].set()
    asked[0].row()
    [row] = [row for row in rows if row.name == "lane first"]
    assert row.detail == "lane first is down"


def test_the_core_doctor_keeps_rounds_rows_with_an_unanswered_lane(
    write_config, add_project, fenced, monkeypatch, capsys,
):
    add_project("proj-a")
    machines = MachinesRecord()
    machines.add("slow", host="slow-test",
                 ssh=[PY, "-c", "from threading import Event; Event().wait()"])
    machines.add("failed", host="failed-test",
                 ssh=stand_in(255, "ssh: connect to host failed-test: Connection refused"))
    write_config('[projects.proj-a]\ncheck = { command = "run the check" }\n'
                 '[projects.proj-a.lanes.slow]\n[projects.proj-a.lanes.failed]\n')
    monkeypatch.setattr(doctor, "LANES_WAIT_S", 0.05)
    monkeypatch.setattr(doctor, "LANES_DEADLINE_S", 2.0)
    probes = sending._Probes()
    monkeypatch.setattr(sending, "_probes", probes)
    capsys.readouterr()
    try:
        moxi_main(["doctor", "rounds", "--json"])
    finally:
        probes.end_all()
        atexit.unregister(probes.end_all)

    rows = json.loads(capsys.readouterr().out)
    names = [row["name"] for row in rows if row["module"] == "rounds"]
    doctor_rows = {row["name"]: row for row in rows if row["module"] == "rounds"}
    assert "DOCTOR" not in names, doctor_rows.get("DOCTOR")
    for name in ("git", "rounds folders", "logs", "index", "finish locks", "check lock",
                 "private files", "leftovers", "lane slow", "lane failed"):
        assert names.count(name) == 1, rows
    assert names.index("lane slow") > names.index("private files")
    slow, failed = doctor_rows["lane slow"], doctor_rows["lane failed"]
    assert slow["state"] == failed["state"] == "warn"
    assert "had not answered yet" in slow["detail"]
    assert "whether the lane works" in slow["detail"]
    assert (slow["problem"], slow["fix_words"], slow["fix_command"]) == (
        "The lane had not answered when the doctor stopped waiting",
        "Try the rounds checks again. If this persists, test SSH to the lane's host from this machine",
        "moxi doctor rounds")
    assert "Connection refused" in failed["detail"]
    assert "had not answered yet" not in failed["detail"]
    assert failed["problem"] == "The lane did not return a usable response to the test over SSH"
    assert failed.get("fix_words") is None and failed.get("fix_command") is None


@pytest.mark.parametrize("error", [ZeroDivisionError, UnfencedTest])
def test_a_lane_whose_row_breaks_raises_where_its_row_stands(two_lanes, monkeypatch, error):
    failure = error("second")

    def broken(name, lane, preflight):
        if name == "second":
            raise failure
        raise sending.Unreachable(name, f"lane {name} is down", "look at it")

    monkeypatch.setattr(sending, "probe", broken)
    rows = doctor.rows()
    while next(rows).name != "check lock":
        pass

    assert next(rows).name == "lane first"
    with pytest.raises(error) as raised:
        next(rows)
    assert raised.value is failure


@pytest.fixture
def probe_processes(monkeypatch):
    monkeypatch.setattr(sending.atexit, "register", Mock())
    processes = [Mock(spec=subprocess.Popen), Mock(spec=subprocess.Popen)]
    for popen in processes:
        popen.poll.return_value = None
    monkeypatch.setattr(sending, "_Session", Mock(side_effect=[
        Mock(popen=popen) for popen in processes]))
    probes = sending._Probes()
    for _ in processes:
        probes.start(["ssh"])
    return probes, processes


def test_an_interrupt_in_the_grace_wait_kills_every_open_probe(probe_processes):
    probes, processes = probe_processes
    for popen in processes:
        popen.wait.side_effect = KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        probes.end_all()

    for popen in processes:
        popen.terminate.assert_called_once_with()
        popen.kill.assert_called_once_with()


def test_a_probe_signal_error_does_not_strand_other_probes(probe_processes):
    probes, processes = probe_processes
    first_term = Mock(side_effect=[PermissionError, None])
    first_kill = Mock(side_effect=[PermissionError, None])
    for popen in processes:
        popen.terminate.side_effect = first_term
        popen.wait.side_effect = subprocess.TimeoutExpired("ssh", 0)
        popen.kill.side_effect = first_kill

    probes.end_all()

    for popen in processes:
        popen.terminate.assert_called_once_with()
        popen.kill.assert_called_once_with()


def test_exit_refuses_a_probe_before_the_first_session_starts(monkeypatch):
    register = Mock()
    session = Mock()
    monkeypatch.setattr(sending.atexit, "register", register)
    monkeypatch.setattr(sending, "_Session", session)

    probes = sending._Probes()

    register.assert_called_once_with(probes.end_all)
    register.call_args.args[0]()
    with pytest.raises(RuntimeError, match="no probe starts"):
        probes.start(["ssh"])
    session.assert_not_called()


#: Asks the lanes and ends once the stand-in for ssh has written its pid.
LEAVES = textwrap.dedent("""
    import pathlib, sys, time
    from moxi_rounds import doctor
    asked = doctor._ask_lanes()
    until = time.monotonic() + 60
    while not pathlib.Path(sys.argv[1]).exists() and time.monotonic() < until:
        time.sleep(0.02)
    print(len(asked), asked[0].answered(0))
    """)


def test_a_probe_still_waiting_ends_with_the_process_that_asked(far, tmp_path):
    pid_file = tmp_path / "ssh.pid"
    # It heeds neither its stdin nor the end of it, as an ssh that is still connecting.
    far.configure(ssh=[PY, "-c", "import os, pathlib, sys, time\n"
                       "part = pathlib.Path(sys.argv[1] + '.part')\n"
                       "part.write_text(str(os.getpid()))\n"
                       "part.rename(sys.argv[1])\n"
                       "time.sleep(600)", str(pid_file)])

    done = subprocess.run([PY, "-c", LEAVES, str(pid_file)], capture_output=True, text=True,
                          timeout=PROC_WAIT_S * 2)

    assert (done.returncode, done.stdout.split()) == (0, ["1", "False"]), done.stderr
    pid = int(pid_file.read_text())
    wait_for(lambda: (found := proc.identity(pid)) is None or not proc.alive(found), PROC_WAIT_S,
             what="the stand-in for ssh, gone")


# -- a lane whose machine can't be used ------------------------------------------------------

def test_a_lane_whose_machine_the_record_lacks_is_a_warn_with_the_fix(far):
    far.configure(recorded=False)

    row = lane_row()

    assert (row.state, row.detail, row.fix) == (
        "warn", "the machines record has no machine far", "moxi machines add far")
    assert_remedy(row, "The lane has no machine that Rounds can use over SSH")
    assert far.relayed() == []


def test_a_lane_on_a_machine_not_reached_is_a_warn_with_the_fix(far):
    far.configure(recorded=False)
    MachinesRecord().add("far", reach="none", os="windows")

    row = lane_row()

    assert row.state == "warn" and "reach none" in row.detail
    assert row.fix == "moxi machines set far --reach ssh --host <host>"
    assert_remedy(row, "The lane has no machine that Rounds can use over SSH")


def test_a_lane_with_an_unreadable_machines_record_warns_with_the_fix(far):
    far.configure(recorded=False)
    MachinesRecord().write_text('[machines.far]\nos = "plan9"\n')

    row = lane_row()

    assert row.state == "warn"
    assert row.detail.startswith("the machines record can't be read: ")
    assert "plan9" in row.detail
    assert_remedy(row, "Rounds could not read the machines record, so it cannot use this lane",
                  "Check the machines configuration and correct the reported error",
                  "moxi config machines check")
    assert far.relayed() == []


def test_with_machines_absent_one_lanes_row_warns(far, machines_absent):
    far.configure(recorded=False)

    [row] = lane_rows()

    assert (row.name, row.state) == ("lanes", "warn")
    assert_remedy(row, "Rounds cannot use the configured lanes without the machines module",
                  "Install the machines module to use the lanes", "moxi install machines")
    assert row.detail == "machines isn't installed, so no lane is used (the projects name far)"


def test_a_lane_on_a_machine_with_no_role_is_probed_and_no_row_reads_roles(far):
    far.configure()
    assert MachinesRecord().machine("far").roles == ()

    rows = lane_rows()

    assert [row.state for row in rows] == ["ok"]
    assert not any("role" in f"{row.name} {row.detail} {row.fix}" for row in rows)


# -- the check lock row here ---------------------------------------------------------------

def test_the_check_lock_row_names_the_machine_a_holder_and_waiter_came_from(fenced,
                                                                            tmp_path):
    output = tmp_path / "check-1.log"
    output.write_text("running\n", encoding="utf-8")
    check_line.write_holder(checking.lock_file(), {
        **check_line.me(), "round": "proj-a/x", "stage": "B1", "step": "check",
        "repo": "proj-a", "from_host": "near-box", "output": str(output)})
    check_line.take(checking.lock_file(), {
        **check_line.me(), "round": "proj-a/y", "stage": "B2", "step": "check",
        "repo": "proj-a", "from_host": "other-box"})

    row = doctor._check_lock()

    pid = os.getpid()
    assert row.detail.startswith(f"held by pid {pid} (proj-a/x B1, repo proj-a, from "
                                 "near-box) for 0 min; ")
    assert row.detail.endswith(f"1 waiting: 1. pid {pid} proj-a/y B2 from other-box for "
                               "0 min")
