"""The lander: one per repo by its lock, the loop and its exit, the read again after the
release that keeps a member from waiting with no lander, who starts one and how, and
what `moxi rounds queue` and the doctor say."""

from __future__ import annotations

import calendar
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import psutil
import pytest
from moxi.terminal import pasted_line
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S
from test_queue_join import ROUND, configure, ready, repo, round_log  # noqa: F401 -- fixtures

from moxi_rounds import (batching, doctor, joining, lander, pass_record, queue_file,
                         queue_view, quiet, rebuilding)
from moxi_rounds.cli import main

REPO = "proj-a"


def join(name: str = ROUND, stage: str = "B1", tip: str = "a" * 40, **more) -> None:
    queue_file.append(REPO, {"event": queue_file.JOIN, "round": name, "stage": stage,
                             "tip": tip, "main": "b" * 40, "urgent": False, "by": "coder",
                             **more})


def end(name: str = ROUND, stage: str = "B1", kind: str = queue_file.LANDED) -> None:
    queue_file.append(REPO, {"event": kind, "round": name, "stage": stage,
                             "reason": "test"})


@pytest.fixture
def started(monkeypatch):
    """Every lander `start` records the repo instead of starting a process."""
    calls: list[str] = []

    def start(repo, *, env=None, spawn=None):
        calls.append(repo)
        return lander.Started("session", lander.log_file(repo))

    monkeypatch.setattr(lander, "start", start)
    return calls


# -- the kept events ---------------------------------------------------------------------

def test_a_lander_keeps_the_parsed_events_for_its_whole_run_and_lets_them_go(monkeypatch):
    join()
    parsed = []
    loads = json.loads
    monkeypatch.setattr(queue_file, "json", SimpleNamespace(
        loads=lambda raw: parsed.append(1) or loads(raw)))
    passes = []

    def step(repo):
        passes.append(len(queue_file.read(repo).events))
        if len(passes) == 3:
            end()

    assert lander.run(REPO, say=lambda _line: None, step=step, poll_s=0,
                      sleep=lambda _s: None) == "settled"
    assert passes == [1, 1, 1] and len(parsed) == 2
    parsed.clear()
    assert len(queue_file.read(REPO).events) == 2 == len(parsed)


# -- the queue file ----------------------------------------------------------------------

def test_a_batch_that_ends_without_its_member_puts_it_back_in_its_place():
    join(tip="a" * 40)
    join(stage="B2", tip="c" * 40)
    queue_file.append(REPO, {"event": queue_file.BATCH, "state": queue_file.BUILT,
                             "id": "bbb-1", "n": 1, "main": "b" * 40, "branch": "q",
                             "members": [{"round": ROUND, "stage": "B1", "tip": "a" * 40}]})
    queue = queue_file.read(REPO)
    assert queue.member(ROUND, "B1").state == queue_file.IN_BATCH
    assert [one.stage for one in queue.waiting()] == ["B2"]
    assert queue.position(ROUND, "B1") == 1 and queue.running().id == "bbb-1"
    queue_file.append(REPO, {"event": queue_file.BATCH, "state": queue_file.ENDED,
                             "id": "bbb-1", "why": "main moved"})
    queue = queue_file.read(REPO)
    assert queue.running() is None
    assert [one.stage for one in queue.waiting()] == ["B1", "B2"]


def test_a_pause_holds_until_it_is_resumed():
    queue_file.append(REPO, {"event": queue_file.PAUSED, "reason": "a scan refusal"})
    assert queue_file.read(REPO).paused == "a scan refusal"
    queue_file.append(REPO, {"event": queue_file.RESUMED, "by": "lead"})
    assert queue_file.read(REPO).paused is None


def test_an_event_of_no_known_kind_is_refused():
    with pytest.raises(ValueError):
        queue_file.append(REPO, {"event": "held"})


# -- one lander per repo -----------------------------------------------------------------

def test_a_second_lander_exits_on_the_lock(holder):
    lander.lock_file(REPO).parent.mkdir(parents=True, exist_ok=True)
    holder(lander.lock_file(REPO))
    ran = []
    assert lander.held(REPO)
    assert lander.run(REPO, step=ran.append, say=lambda _line: None) == "held"
    assert ran == []


def test_a_batch_whose_members_all_left_keeps_the_lander_until_it_ends():
    join()
    queue_file.append(REPO, {"event": queue_file.BATCH, "state": queue_file.BUILT,
                             "id": "bbb-1", "n": 1, "main": "b" * 40, "branch": "q",
                             "members": [{"round": ROUND, "stage": "B1", "tip": "a" * 40}]})
    end(kind=queue_file.LEFT)
    assert not queue_file.read(REPO).queued()
    assert not lander.settled(REPO, queue_file.read(REPO))
    queue_file.append(REPO, {"event": queue_file.BATCH, "state": queue_file.ENDED,
                             "id": "bbb-1", "why": "rebuilt without it"})
    assert lander.settled(REPO, queue_file.read(REPO))


def test_the_lander_works_until_nothing_waits():
    join()
    steps, slept, said = [], [], []

    def step(repo):
        steps.append(repo)
        if len(steps) == 2:
            end()

    assert lander.run(REPO, step=step, sleep=slept.append, poll_s=5,
                      say=said.append) == "settled"
    assert steps == [REPO, REPO] and slept == [5]
    assert not lander.held(REPO)


def test_each_lander_pass_holds_and_passes_its_own_quiet_ticket():
    join()
    tickets: list[Path] = []

    def step(_repo):
        named = quiet.ticket_name()
        assert named is not None
        path = Path(named)
        ticket = quiet.read_ticket(path)
        assert ticket is not None and ticket.alive
        assert ticket.verb == "land" and ticket.repo == REPO
        tickets.append(path)
        if len(tickets) == 2:
            end()

    assert lander.run(REPO, step=step, sleep=lambda _s: None,
                      say=lambda _line: None) == "settled"
    assert len(tickets) == 2
    assert not tickets[-1].exists()
    assert quiet.ticket_name() is None


def test_a_blocked_pass_releases_the_lock_and_starts_a_successor(monkeypatch):
    join()
    calls = []
    pending = quiet.write_pending(["update"])

    def ensure(repo, *, env=None, spawn=None):
        assert not lander.held(repo, env)
        calls.append(("ensure", repo))
        return lander.Started("session", lander.log_file(repo, env))

    def wait_clear(**_kwargs):
        calls.append(("wait", REPO))
        quiet.remove(pending.path)

    monkeypatch.setattr(quiet, "wait_clear", wait_clear)
    monkeypatch.setattr(lander, "ensure", ensure)
    ran = []

    assert lander.run(REPO, step=ran.append, say=lambda _line: None) == "updated"
    assert ran == []
    assert calls == [("wait", REPO), ("ensure", REPO)]
    assert quiet.live_tickets() == []


def test_a_changed_record_stops_the_pass_and_starts_a_successor(monkeypatch):
    join()
    stamps = iter([
        quiet.RecordStamp("done", "first", ("a" * 40,)),
        quiet.RecordStamp("done", "second", ("b" * 40,)),
    ])
    monkeypatch.setattr(quiet, "record_stamp", lambda **_more: next(stamps))
    calls = []
    monkeypatch.setattr(quiet, "wait_clear", lambda **_more: calls.append("wait"))

    def ensure(repo, *, env=None, spawn=None):
        assert not lander.held(repo, env)
        calls.append("ensure")
        return lander.Started("session", lander.log_file(repo, env))

    monkeypatch.setattr(lander, "ensure", ensure)
    ran = []

    assert lander.run(REPO, step=ran.append, say=lambda _line: None) == "updated"
    assert ran == [] and calls == ["wait", "ensure"]
    assert quiet.live_tickets() == []


def _run_once_with_gone_temp(monkeypatch, tmp_path, action) -> list[str]:
    """Start a lander after its inherited temporary folder has been removed."""
    temp_dir = tmp_path / "gone-temp"
    system_temp_dir = tmp_path / "system-temp"
    temp_dir.mkdir()
    system_temp_dir.mkdir()
    for key in ("TMPDIR", "TEMP", "TMP"):
        monkeypatch.setenv(key, str(temp_dir))
    monkeypatch.setattr(tempfile, "tempdir", None)
    assert Path(tempfile.gettempdir()) == temp_dir
    shutil.rmtree(temp_dir)
    monkeypatch.setattr(tempfile, "_candidate_tempdir_list",
                        lambda: [str(system_temp_dir)])
    join()
    said = []

    def step(_repo):
        assert not any(key in os.environ for key in ("TMPDIR", "TEMP", "TMP"))
        assert Path(tempfile.gettempdir()) == system_temp_dir
        action()
        end()

    assert lander.run(REPO, step=step, say=said.append) == "settled"
    return said


def test_a_deleted_inherited_temp_path_does_not_stop_a_generated_rebuild(
        repo, monkeypatch, tmp_path):
    repo.commit("generated.txt", "base\n")
    repo.commit("generate.py", "open('generated.txt', 'w').write('rebuilt\\n')\n")
    repo.git("checkout", "-qb", "side")
    repo.commit("generated.txt", "side\n")
    repo.git("checkout", "-q", "main")
    repo.commit("generated.txt", "main\n")
    rebuilt = []

    def action():
        subprocess.run(["git", "-C", str(repo.root), "merge", "--no-ff", "side"],
                       capture_output=True, check=False, text=True)
        rebuilt.append(rebuilding.rebuild(
            repo.root, {"paths": ["generated.txt"], "timeout_s": 60,
                        "commands": [shlex.join([sys.executable, "generate.py"])]},
            "merge side"))

    said = _run_once_with_gone_temp(monkeypatch, tmp_path, action)

    assert rebuilt[0].ok, rebuilt[0]
    assert sum("using the system temporary folder" in line for line in said) == 1


def test_a_deleted_inherited_temp_path_does_not_stop_a_merge_hook(
        repo, monkeypatch, tmp_path):
    repo.git("checkout", "-qb", "side")
    repo.commit("side.txt", "side\n")
    repo.git("checkout", "-q", "main")
    repo.commit("main.txt", "main\n")
    hooks = Path(repo.git("rev-parse", "--git-path", "hooks"))
    if not hooks.is_absolute():
        hooks = repo.root / hooks
    hooks.mkdir(parents=True, exist_ok=True)
    hook = hooks / "commit-msg"
    hook.write_text("#!/bin/sh\nset -e\nmade=$(mktemp)\nrm -f \"$made\"\n",
                    encoding="utf-8")
    hook.chmod(0o755)
    merged = []

    def action():
        merged.append(subprocess.run(
            ["git", "-C", str(repo.root), "merge", "--no-ff", "-m", "merge", "side"],
            capture_output=True, check=False, text=True))

    said = _run_once_with_gone_temp(monkeypatch, tmp_path, action)

    assert merged[0].returncode == 0, merged[0].stdout + merged[0].stderr
    assert sum("using the system temporary folder" in line for line in said) == 1


def test_a_member_that_joins_while_the_lander_exits_is_taken(monkeypatch):
    join()
    reads = []
    read = queue_file.read

    def read_and_join(repo, env=None):
        if steps == [REPO]:
            reads.append(repo)
            if len(reads) == 2:
                # The first read after the first step is the loop's own; the second is
                # the one after the lock's release.
                join(name="proj-a/b-round")
        return read(repo, env)

    steps, said = [], []

    def step(repo):
        monkeypatch.setattr(queue_file, "read", read)
        for member in read(repo).queued():
            end(member.name, member.stage)
        steps.append(repo)
        monkeypatch.setattr(queue_file, "read", read_and_join)

    assert lander.run(REPO, step=step, sleep=lambda _s: None, say=said.append) == (
        "settled")
    assert len(steps) == 2
    assert any("joined as it exited" in line for line in said), said
    assert not read(REPO).queued()


# -- who starts it -----------------------------------------------------------------------

def test_the_lander_starts_with_p_after_the_interpreter():
    assert lander.argv(REPO) == [sys.executable, "-P", "-m", "moxi", "rounds", "land",
                                 "--repo", REPO]


def test_ensure_starts_a_lander_only_when_a_member_waits_and_none_runs(holder):
    spawned = []

    def spawn(argv, env):
        spawned.append(argv)

    assert lander.ensure(REPO, spawn=spawn) is None
    join()
    lander.lock_file(REPO).parent.mkdir(parents=True, exist_ok=True)
    one = holder(lander.lock_file(REPO))
    assert lander.ensure(REPO, spawn=spawn) is None
    one.stdin.close()
    one.wait(timeout=30)


def test_ensure_starts_one_for_a_waiting_member_with_no_lander(repo):
    join()
    spawned = []
    env = {**os.environ, quiet.TICKET_ENV: "/state/rounds/quiet/holders/1.json"}
    found = lander.ensure(
        REPO,
        env=env,
        spawn=lambda argv, env: spawned.append((argv, env)),
    )
    assert found is not None
    assert len(spawned) == 1
    assert spawned[0][0][-4:] == ["rounds", "land", "--repo", REPO]
    assert spawned[0][1]["PATH"] == env["PATH"]
    assert quiet.TICKET_ENV not in spawned[0][1]


def test_finish_starts_a_lander_every_time_a_build_joins(ready, started, capsys):
    ready()
    assert main(["finish", ROUND, "B1"]) == 0
    assert main(["finish", ROUND, "B1"]) == 0
    assert started == [REPO, REPO]
    assert "lander: started (session)" in capsys.readouterr().out


def test_next_starts_a_lander_for_a_waiting_member_and_says_so(ready, started, capsys,
                                                               monkeypatch):
    ready()
    joining.join(ROUND, "B1", by="coder")
    monkeypatch.setattr(lander, "held", lambda repo, env=None: False)
    assert main(["next", ROUND]) == 0
    assert started == [REPO]
    assert f"lander: started for {REPO}" in capsys.readouterr().out


def test_queue_starts_a_lander_for_a_waiting_member_and_shows_the_queue(
        ready, started, capsys):
    tree = ready()
    joining.join(ROUND, "B1", by="coder", urgent=True)
    assert main(["queue", "--repo", REPO]) == 0
    out = capsys.readouterr().out
    assert started == [REPO]
    assert "lander: started (session), since a member waits and none ran" in out
    assert f"1. {ROUND} B1 at {tree.rev()[:12]}, urgent (by coder)" in out


def test_queue_resume_lifts_a_pause(repo, configure, capsys, started):
    queue_file.append(REPO, {"event": queue_file.PAUSED, "reason": "a run cancelled twice"})
    assert main(["queue", "--repo", REPO]) == 0
    assert "paused: a run cancelled twice" in capsys.readouterr().out
    assert main(["queue", "--repo", REPO, "--resume"]) == 0
    assert "resumed proj-a's queue, paused for: a run cancelled twice" in (
        capsys.readouterr().out)
    assert queue_file.read(REPO).paused is None


def test_the_queue_names_a_carrys_check_in_flight_and_then_the_carry_that_passed():
    head, merge = "h" * 40, "k" * 40
    batch = {"event": queue_file.BATCH, "state": queue_file.BUILT, "id": "hhh-1", "n": 1,
             "main": "b" * 40, "branch": "queue-hhh-1", "candidate": "c" * 40,
             "members": [{"round": ROUND, "stage": "B1", "tip": "t" * 40}]}
    read = {"event": queue_file.RUN, "batch": "hhh-1", "kind": "read",
            "reading": "green", "runs": ["101"]}
    check = {"event": queue_file.RUN, "batch": "hhh-1", "kind": "carry check",
             "at": "2026-12-10T05:00:00Z", "onto": head, "commit": merge,
             "base": "b" * 40, "check_kind": "scoped", "argv": ["check"],
             "place": "/q/.queue-carry", "tag": "rounds-check-1"}
    now_s = calendar.timegm((2026, 12, 10, 5, 14, 30, 0, 0, 0))

    said = queue_view.lines(queue_file.fold(REPO, [batch, read, check]),
                            lander_runs=True, now_s=now_s)

    log = queue_file.queue_dir(REPO) / "carry.log"
    assert (f"batch hhh-1 on {'b' * 12}: 1 member(s), CI green, carry check at "
            f"{merge[:12]} onto {head[:12]} running for 14m ({log})") in said
    carry = {"event": queue_file.RUN, "batch": "hhh-1", "kind": "carry",
             "carried": True, "onto": head, "commit": merge}
    said = queue_view.lines(queue_file.fold(REPO, [batch, read, check, carry]),
                            lander_runs=True, now_s=now_s)
    assert (f"batch hhh-1 on {'b' * 12}: 1 member(s), CI green, "
            f"carrying onto {head[:12]}") in said
    assert not any("carry check at" in line for line in said)


def test_the_queue_says_no_carrys_check_runs_once_its_end_or_its_landers_is_known():
    head, merge = "h" * 40, "k" * 40
    batch = {"event": queue_file.BATCH, "state": queue_file.BUILT, "id": "hhh-1", "n": 1,
             "main": "b" * 40, "branch": "queue-hhh-1", "candidate": "c" * 40,
             "members": [{"round": ROUND, "stage": "B1", "tip": "t" * 40}]}
    check = {"event": queue_file.RUN, "batch": "hhh-1", "kind": "carry check",
             "at": "2026-12-10T05:00:00Z", "onto": head, "commit": merge,
             "base": "b" * 40, "check_kind": "scoped", "argv": ["check"],
             "place": "/q/.queue-carry", "tag": "rounds-check-1"}
    ended = {"event": queue_file.RUN, "batch": "hhh-1", "kind": "carry check ended",
             "onto": head, "commit": merge, "tag": "rounds-check-1",
             "why": "the lander that started it ended"}
    now_s = calendar.timegm((2026, 12, 10, 5, 14, 30, 0, 0, 0))
    log = queue_file.queue_dir(REPO) / "carry.log"

    def line(records, *, lander_runs: bool = True) -> str:
        said = queue_view.lines(queue_file.fold(REPO, [batch, *records]),
                                lander_runs=lander_runs, now_s=now_s)
        (found,) = [one for one in said if one.startswith("batch hhh-1 ")]
        return found

    assert line([check], lander_runs=False) == (
        f"batch hhh-1 on {'b' * 12}: 1 member(s), CI not read yet, carry check at "
        f"{merge[:12]} onto {head[:12]} started 14m ago by a lander that has ended "
        f"({log})")
    assert "running" not in line([check, ended])
    assert "carry" not in line([check, ended])
    assert line([check, {**ended, "left": [4321]}]).endswith(
        f", carry held: pid 4321 of the check at {merge[:12]} still runs")
    assert "running for 14m" in line([check, {**ended, "left": [4321]}, {
        **check, "tag": "rounds-check-2"}])


@pytest.mark.parametrize("end", [
    {"kind": "local", "argv": ["ci-local"], "exit_code": 0, "duration_s": 1.0,
     "output": "local.log", "check_lock": 1},
    {"kind": "local wait", "commit": "c" * 40, "reason": "the line was not free in time"},
    {"kind": "local check ended", "commit": "c" * 40, "tag": "rounds-check-1",
     "why": "an install update ended it"}], ids=["local", "local wait", "ended"])
def test_the_queue_names_a_local_check_that_waits_or_runs_until_its_end(end):
    batch = {"event": queue_file.BATCH, "state": queue_file.BUILT, "id": "hhh-1", "n": 1,
             "main": "b" * 40, "branch": "queue-hhh-1", "candidate": "c" * 40,
             "members": [{"round": ROUND, "stage": "B1", "tip": "t" * 40}]}
    check = {"event": queue_file.RUN, "batch": "hhh-1", "kind": "local check",
             "at": "2026-12-10T05:00:00Z", "commit": "c" * 40, "argv": ["ci-local"],
             "place": "/q/.queue-local", "tag": "rounds-check-1"}
    now_s = calendar.timegm((2026, 12, 10, 5, 12, 0, 0, 0, 0))
    log = queue_file.queue_dir(REPO) / "local.log"

    def line(records, *, lander_runs: bool = True) -> str:
        said = queue_view.lines(queue_file.fold(REPO, [batch, *records]),
                                lander_runs=lander_runs, now_s=now_s)
        (found,) = [one for one in said if one.startswith("batch hhh-1 ")]
        return found

    assert line([check]) == (
        f"batch hhh-1 on {'b' * 12}: 1 member(s), CI not read yet, local check waiting "
        f"or running for 12m ({log})")
    assert line([check], lander_runs=False).endswith(
        f", local check started 12m ago by a lander that has ended ({log})")
    for lander_runs in (True, False):
        assert "local check" not in line([check, {"event": queue_file.RUN,
                                                  "batch": "hhh-1", **end}],
                                         lander_runs=lander_runs)
    assert "waiting or running for 12m" in line(
        [check, {"event": queue_file.RUN, "batch": "hhh-1", **end}, check])

def test_queue_without_a_repo_shows_every_queue_project(repo, configure, capsys):
    assert main(["queue"]) == 0
    assert "queue of proj-a" in capsys.readouterr().out


# -- how it is started -------------------------------------------------------------------

def test_the_lander_gets_the_tools_credentials_and_moxi_settings_of_its_starter():
    env = {"PATH": "/bin", "HOME": "/home/u", "SSH_AUTH_SOCK": "/run/agent",
           "GH_TOKEN": "t", "MOXI_ROUNDS_STATE_HOME": "/s",
           quiet.TICKET_ENV: "/state/rounds/quiet/holders/1.json", "OTHER": "x"}
    assert lander.lander_env(env) == {
        key: env[key] for key in env if key not in ("OTHER", quiet.TICKET_ENV)
    }


def test_the_lander_keeps_its_starters_temp_paths():
    env = {"TMPDIR": "/t", "TEMP": "/t1", "TMP": "/t2", "OTHER": "x"}
    assert lander.lander_env(env) == {"TMPDIR": "/t", "TEMP": "/t1", "TMP": "/t2"}
    assert lander.lander_env({"PATH": "/bin"}) == {"PATH": "/bin"}


def test_without_systemd_run_the_lander_starts_detached_with_no_shell(repo, monkeypatch):
    spawned = []

    def spawn(argv, **kwargs):
        spawned.append((argv, kwargs))
        return 4321

    monkeypatch.setattr(lander.shutil, "which", lambda _name: None)
    monkeypatch.setattr(proc, "spawn", spawn)
    found = lander.start(REPO, env={"PATH": "/bin", "MOXI_X": "1", "OTHER": "x"})
    assert found.how == "session" and found.log == lander.log_file(REPO)
    [(argv, kwargs)] = spawned
    assert argv == lander.argv(REPO)
    assert kwargs["detached"] is True and kwargs["output"] == found.log
    assert kwargs["env"] == {"PATH": "/bin", "MOXI_X": "1"}
    assert kwargs["cwd"] == repo.root.resolve() or str(kwargs["cwd"]) == str(repo.root)


def test_a_lander_started_with_no_shell_appends_its_output_to_its_log(repo, monkeypatch):
    log = lander.log_file(REPO)
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("before\n", encoding="utf-8")
    monkeypatch.setattr(lander.shutil, "which", lambda _name: None)
    monkeypatch.setattr(lander, "argv", lambda _repo: [
        sys.executable, "-c", "import sys; print('out'); print('err', file=sys.stderr)"])
    lander.start(REPO)
    deadline = time.monotonic() + PROC_WAIT_S
    while time.monotonic() < deadline:
        lines = log.read_text(encoding="utf-8").split()
        if "out" in lines and "err" in lines:
            break
        time.sleep(0.05)
    assert sorted(log.read_text(encoding="utf-8").split()) == ["before", "err", "out"]


def test_with_systemd_run_the_lander_starts_in_a_transient_user_unit(repo, monkeypatch):
    ran = []

    def run(argv, **kwargs):
        ran.append(argv)
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(lander.shutil, "which", lambda _name: "/usr/bin/systemd-run")
    monkeypatch.setattr(subprocess, "run", run)
    found = lander.start(REPO, env={"PATH": "/bin", "MOXI_X": "1"})
    assert found.how == "unit" and found.unit.startswith("moxi-rounds-lander-proj-a-")
    [argv] = ran
    assert argv[:4] == ["/usr/bin/systemd-run", "--user", "--collect", "--quiet"]
    assert "--setenv=PATH=/bin" in argv and "--setenv=MOXI_X=1" in argv
    assert argv[-len(lander.argv(REPO)):] == lander.argv(REPO)


# -- the doctor --------------------------------------------------------------------------

def test_a_lander_gone_during_the_command_line_read_is_not_running(
        monkeypatch, tmp_path):
    lock = tmp_path / "lander.lock"
    monkeypatch.setattr(lander, "lock_file", lambda _repo, _env=None: lock)
    lock.write_text(f"{os.getpid()}\n", encoding="utf-8")

    def gone(_process):
        raise SystemError("the process ended during the read")

    monkeypatch.setattr(psutil.Process, "cmdline", gone)

    assert not lander.seen_running(REPO)


def test_the_doctor_warns_of_a_waiting_member_with_no_lander(repo, configure):
    join()
    [row] = [one for one in doctor.rows() if one.name == f"queue {REPO}"]
    assert row.state == "warn"
    assert (row.problem, row.fix_words, row.fix_command) == (
        "Builds are waiting in the merge queue and no lander is running",
        "Start the lander for this merge queue",
        f"moxi rounds queue --repo {REPO}")


def test_the_doctor_warns_of_a_pause(repo, configure):
    queue_file.append(REPO, {"event": queue_file.PAUSED, "reason": "scan refused"})
    [row] = [one for one in doctor.rows() if one.name == f"queue {REPO}"]
    assert row.state == "warn" and "paused: scan refused" in row.detail
    assert_pause_remedy(row)


def assert_pause_remedy(row):
    command = pasted_line(["moxi", "rounds", "queue", "--repo", REPO, "--resume"])
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The merge queue is paused",
        f"Resolve the reason for the pause, then resume the queue with {command}",
        None)


# -- failed passes -----------------------------------------------------------------------

def _counting():
    """A teller over a fake comms with a queue owner, and the comms."""
    from test_pass_record import Comms

    comms = Comms(owner="queue-owner")
    return pass_record.Telling("the lander of proj-a", comms, named=lambda: ["director-a"],
                               say=lambda _line: None), comms


def _record():
    return pass_record.read(pass_record.lander_loop(REPO))


def test_a_pass_that_raises_is_counted_and_the_lander_stays_and_tries_again():
    join()
    teller, comms = _counting()
    steps, said, records = [], [], []

    def step(_repo):
        steps.append(1)
        records.append(_record().failed)
        if len(steps) <= 3:
            raise OSError("gpg failed to sign the data")
        if len(steps) == 5:
            end()
        return batching.Outcome(through=frozenset({"config", "pass"}))

    assert lander.run(REPO, step=step, sleep=lambda _s: None, say=said.append,
                      teller=teller) == "settled"
    # Three failed passes, the fourth went through, the fifth found nothing waits.
    assert records == [0, 1, 2, 3, 0]
    assert [one.key[0] for one in comms.told] == ["loop-fails", "loop-runs"]
    assert comms.told[0].to == ["director-a"] and comms.told[0].options[
        "to_queue_owner"]
    assert "OSError: gpg failed to sign the data" in comms.told[0].text
    assert comms.told[1].to == ["queue-owner", "director-a"]
    assert any("its pass failed: OSError" in line for line in said), said
    assert not _record().failing and not _record().going


def test_a_queue_file_that_cant_be_read_after_a_pass_is_a_failed_pass(monkeypatch):
    join()
    teller, comms = _counting()
    read = queue_file.read
    reads, steps = [], []

    def broken(repo, env=None):
        reads.append(1)
        if len(reads) <= 3:
            raise ValueError("line 2 is not JSON")
        return read(repo, env)

    def step(_repo):
        steps.append(_record().failed)
        if len(steps) == 4:
            end()

    monkeypatch.setattr(queue_file, "read", broken)
    assert lander.run(REPO, step=step, sleep=lambda _s: None, say=lambda _l: None,
                      teller=teller) == "settled"
    assert steps == [0, 1, 2, 3]
    assert comms.told[0].options["fields"] == {"loop": "lander-proj-a", "step": "read"}
    assert "the queue file can't be read: ValueError" in comms.told[0].text


def test_the_read_after_the_locks_release_that_fails_does_not_end_the_lander(monkeypatch):
    join()
    read = queue_file.read
    phase, said = {"n": 0}, []

    def read_once_broken(repo, env=None):
        if phase["n"] == 1:
            # The loop's own read after the first pass finds nothing waits; the read
            # after the lock's release then fails once.
            phase["n"] = 2
            return read(repo, env)
        if phase["n"] == 2:
            phase["n"] = 3
            raise ValueError("line 3 is not JSON")
        return read(repo, env)

    steps = []

    def step(_repo):
        steps.append(1)
        if len(steps) == 1:
            end()
            phase["n"] = 1

    monkeypatch.setattr(queue_file, "read", read_once_broken)
    assert lander.run(REPO, step=step, sleep=lambda _s: None, say=said.append) == (
        "settled")
    assert len(steps) == 2
    assert any("can't be read as it exits" in line for line in said), said


def test_a_pass_that_only_met_a_busy_round_lock_changes_nothing():
    join()
    teller, comms = _counting()
    seen = []

    def step(_repo):
        seen.append(_record().failed)
        if len(seen) == 1:
            raise OSError("disk full")
        if len(seen) == 3:
            end()
        return batching.Outcome(counts=False)

    lander.run(REPO, step=step, sleep=lambda _s: None, say=lambda _l: None,
               teller=teller)
    # The busy passes kept the count of the first; only the empty queue cleared it.
    assert seen == [0, 1, 1]
    assert not _record().failing and not comms.told


def test_a_lander_killed_in_a_pass_counts_one_at_the_next():
    join()
    record = pass_record.begin(pass_record.lander_loop(REPO))
    assert record.going
    seen = []

    def step(_repo):
        seen.append((_record().failed, _record().step))
        end()

    lander.run(REPO, step=step, sleep=lambda _s: None, say=lambda _l: None)
    assert seen == [(1, pass_record.ENDED_STEP)]


def test_a_config_that_cant_be_read_fails_the_pass_at_config(monkeypatch):
    from moxi_rounds import settings as own

    def broken():
        raise ValueError("settings.toml: line 3 is not TOML")

    monkeypatch.setattr(own, "load", broken)
    said = []
    outcome = batching.step(REPO, comms=None, say=said.append)
    assert outcome.failed == ("config", "rounds' config can't be read: settings.toml: "
                              "line 3 is not TOML")
    assert outcome.counts and said


def test_a_pass_that_fails_in_rounds_fails_at_pass_and_one_that_waits_doesnt_count(
        repo, configure, monkeypatch):
    from moxi_rounds.errors import RoundsError

    def fails(self):
        raise RoundsError("the round's log can't be written")

    monkeypatch.setattr(batching._Pass, "run", fails)
    outcome = batching.step(REPO, settings=_settings(), comms=None, say=lambda _l: None)
    assert outcome.failed == ("pass", "the round's log can't be written")
    assert "config" in outcome.through and "pass" not in outcome.through

    def waits(self):
        raise batching._MemberWait(SimpleNamespace(name=ROUND, stage="B1"))

    monkeypatch.setattr(batching._Pass, "run", waits)
    outcome = batching.step(REPO, settings=_settings(), comms=None, say=lambda _l: None)
    assert outcome.failed is None and not outcome.counts

    monkeypatch.setattr(batching._Pass, "run", lambda self: None)
    outcome = batching.step(REPO, settings=_settings(), comms=None, say=lambda _l: None)
    assert outcome.failed is None and outcome.through == {"config", "pass"}


def _settings():
    from moxi_rounds import settings as own

    return own.load()


def test_the_lander_tells_the_waiting_leads_with_no_owner_and_no_director(
        round_log, configure, monkeypatch):
    from moxi_rounds import leads as leading

    join()
    monkeypatch.setattr(leading, "of", lambda state, default: {"name": "lead-a"})
    teller = batching.pass_telling(REPO, comms=None)
    assert teller.named() == [] and teller.leads() == ["lead-a"]


def test_the_doctor_counts_the_landers_failed_passes(repo, configure):
    join()
    loop = pass_record.lander_loop(REPO)
    for _ in range(2):
        pass_record.begin(loop)
        pass_record.end(loop, failed=("merge", "gpg failed to sign the data"))
    [row] = [one for one in doctor.rows() if one.name == f"queue {REPO}"]
    assert row.state == "warn"
    assert "1 member(s) wait, and the lander's 2 pass(es) in a row failed" in row.detail
    assert "the step merge" in row.detail and "gpg failed to sign" in row.detail
    assert_lander_failure_remedy(row)


def assert_lander_failure_remedy(row):
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The process that lands builds has failed",
        f"Read the lander log at {lander.log_file(REPO)} and fix the reported error. "
        "The lander tries again each minute",
        None)


def test_the_doctor_names_the_settings_when_nobody_hears_the_failed_passes(
        repo, configure):
    join()
    loop = pass_record.lander_loop(REPO)
    teller = pass_record.Telling("the lander of proj-a", SimpleNamespace(
        queue_owner=lambda: "", tell=None, retry_told=None), say=lambda _l: None)
    for _ in range(3):
        pass_record.begin(loop, telling=teller)
        pass_record.end(loop, failed=("pass", "disk full"), telling=teller)
    assert _record().nobody
    [row] = [one for one in doctor.rows() if one.name == f"queue {REPO}"]
    assert "Nobody is named to hear of it" in row.detail
    assert "policy.queue_owner" in row.detail and "projects.proj-a.director" in row.detail
    assert_lander_failure_remedy(row)


def test_a_paused_queue_reads_as_paused_first(repo, configure):
    queue_file.append(REPO, {"event": queue_file.PAUSED, "reason": "scan refused"})
    loop = pass_record.lander_loop(REPO)
    pass_record.begin(loop)
    pass_record.end(loop, failed=("pass", "disk full"))
    [row] = [one for one in doctor.rows() if one.name == f"queue {REPO}"]
    assert "paused: scan refused" in row.detail and "disk full" not in row.detail
    assert_pause_remedy(row)
    said = queue_view.lines(queue_file.read(REPO), lander_runs=True,
                            passes=_record())
    paused = next(i for i, one in enumerate(said) if one.startswith("paused:"))
    failing = next(i for i, one in enumerate(said) if one.startswith("failing:"))
    assert paused < failing
    assert "1 pass(es) in a row failed, the newest at the step pass" in said[failing]


def test_the_doctor_no_longer_says_the_lander_stops_at_a_bad_line(repo, configure):
    join()
    with queue_file.queue_file(REPO).open("a", encoding="utf-8") as queue_fh:
        queue_fh.write("not json\n")
    [row] = [one for one in doctor.rows() if one.name == f"queue {REPO}"]
    assert "stops at it" not in row.detail
    assert "each pass of the lander fails at it" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The merge queue cannot advance because it cannot read an entry",
        f"Repair or remove line 2 of {queue_file.queue_file(REPO)}",
        None)


def test_moxi_rounds_queue_prints_the_landers_failed_passes(repo, configure, capsys,
                                                            started):
    join()
    loop = pass_record.lander_loop(REPO)
    pass_record.begin(loop)
    pass_record.end(loop, failed=("merge", "gpg failed to sign the data"))
    assert main(["queue", "--repo", REPO]) == 0
    out = capsys.readouterr().out
    assert "failing: the lander's 1 pass(es) in a row failed" in out
