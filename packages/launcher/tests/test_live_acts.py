"""Live acts on launched sessions, against the real Claude Code: resume, relaunch,
exit-session, recycle and keep-warm. Marked `live`, deselected by a plain run, and run
only with `MOXI_TEST_LIVE=1` (`pytest -m live`).

They use `test_live`'s fixtures and keep its rules: the launcher's state stays in the
test's tmp; slots run on a tmux server of the test's own, its socket under a temp
`MOXI_HOME`, so the default tmux server is never reached; comms' daemon socket follows
that home, so the machine's comms daemon is never reached and no name is bound; every
Claude launch passes `--setting-sources project` on, so the user's own settings and hooks
stay out. Claude itself runs with the real home, where its sign-in is: a copy of the
sign-in in a temp home could be refreshed there and leave the real one stale.

Every act but resume needs turns, and so a Claude launch with turns. Each such test asks
turns for a launch's additions first, and is skipped, with the reason, when the test fence
refuses a write turns makes for them (an older turns wrote `endpoint.json` into its own
installed package).

cache's timers ask about a Claude session only near the end of its cache lifetime, most
often an hour after its last request, so the recycle and keep-warm tests make the ask
themselves with a stand-in for cache's read; a director's relaunch stands in for the
caller's comms identity. Everything else in them is live. The asks cache's own timer
makes, chosen by the launch record, on every system and under the supervisor, are
`test_live_timer_asks`.
"""

from __future__ import annotations

import os
import secrets
import shlex
import subprocess
import sys
import time
import types
import uuid
from pathlib import Path

import pytest
import psutil
from moxi import config, proc
from moxi_dev.testing import wait_for
from test_live import (ANSWER_S, CLAUDE_OWN, Terminal, flags, launch_row,  # noqa: F401
                       live_env, moxi_command, needs, needs_turns, own_slots, pane_text,
                       real_home, words, work)

from moxi_launcher import (api, compose, exits, first, handoffs, job, keepwarm, presets,
                           recycle, relaunch, resume, slots, store)
from moxi_launcher.compose import common

pytestmark = [pytest.mark.live,
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="these live acts drive a POSIX terminal")]

#: Why a Claude launch with turns is skipped inside the test fence.
CLAUDE_WITH_TURNS = ("turns writes endpoint.json into its own installed package at every "
                     "Claude launch, which the test fence refuses (a turns defect, "
                     "reported to turns)")
#: The tools a session that runs a command of the test's needs, as the launch's own row.
BASH_ALLOWED = {"allowed_tools": ["Bash"]}


def needs_claude_with_turns(work: Path, env: dict[str, str]) -> None:
    """Skip unless a Claude launch with turns can run here: Claude on PATH, a turns that
    offers the interface, and turns' additions given without a write the fence refuses."""
    needs("claude")
    needs_turns()
    try:
        added = compose.launch_additions(cwd=str(work), env=env,
                                         session_id=str(uuid.uuid4()))
    except Exception as exc:  # noqa: BLE001  (the fence's refusal, however turns words it)
        if "endpoint.json" in str(exc) or isinstance(exc, PermissionError):
            pytest.skip(f"{CLAUDE_WITH_TURNS}: {exc}")
        raise
    refused = [note for note in added.notes if "endpoint.json" in note]
    if refused:
        pytest.skip(f"{CLAUDE_WITH_TURNS}: {refused[0]}")


def slot_settings() -> None:
    """A slot launch answers Claude's folder-trust screen, as part 1's live tests do."""
    config.set_value("launcher", "startup.trust_dialog", value=True,
                     by="launcher live test")
    config.set_value("launcher", "startup.wait_s", 15, by="launcher live test")


def history(socket: str, pane_id: str, env: dict[str, str]) -> str:
    """The pane's screen and its scrollback, on slots' own server."""
    done = subprocess.run(["tmux", "-S", socket, "capture-pane", "-p", "-S", "-2000",
                           "-t", pane_id], capture_output=True, text=True, env=env,
                          timeout=10)
    return done.stdout


def pane_dead(socket: str, pane_id: str, env: dict[str, str]) -> bool:
    done = subprocess.run(["tmux", "-S", socket, "display-message", "-p", "-t", pane_id,
                           "#{pane_dead}"], capture_output=True, text=True, env=env,
                          timeout=10)
    return done.returncode != 0 or done.stdout.strip() == "1"


def press(socket: str, pane_id: str, env: dict[str, str], *keys: str) -> None:
    subprocess.run(["tmux", "-S", socket, "send-keys", "-t", pane_id, *keys], env=env,
                   capture_output=True, timeout=10, check=True)


def end_as_a_person(socket: str, pane_id: str, env: dict[str, str]) -> None:
    """End the Claude session in the pane as a person does: Ctrl-C, and Ctrl-C again
    while Claude says a second one exits."""
    def gone() -> bool:
        if pane_dead(socket, pane_id, env):
            return True
        press(socket, pane_id, env, "C-c")
        time.sleep(0.5)
        press(socket, pane_id, env, "C-c")
        time.sleep(1.0)
        return pane_dead(socket, pane_id, env)
    wait_for(gone, timeout=30, interval=1.0,
             what=lambda: f"the session in pane {pane_id} to end; saw "
                          f"{pane_text(socket, pane_id, env)[-1500:]}")


def kill_panes(socket: str, env: dict[str, str], *pane_ids: str | None) -> None:
    for pane_id in {p for p in pane_ids if p}:
        subprocess.run(["tmux", "-S", socket, "kill-pane", "-t", pane_id], env=env,
                       capture_output=True)


def launches() -> int:
    conn = store.connect(create=False)
    try:
        return conn.execute("SELECT count(*) FROM launches").fetchone()[0]
    finally:
        conn.close()


def runs_of(request_id: str) -> list[store.Run]:
    conn = store.connect(create=False)
    try:
        return store.runs(conn, request_id=request_id)
    finally:
        conn.close()


def run_events(run_id: str) -> list[store.RunEvent]:
    conn = store.connect(create=False)
    try:
        return store.run_events(conn, run_id)
    finally:
        conn.close()


def processes_running(code: str) -> list[int]:
    """The pids of Python ``-c`` processes running exactly `code`."""
    found = []
    for process in psutil.process_iter():
        try:
            line = process.cmdline()
        except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
            continue
        if any(arg == "-c" and index + 1 < len(line) and line[index + 1] == code
               for index, arg in enumerate(line)):
            found.append(process.pid)
    return found


def wait_code(duration_s: int, token: str) -> str:
    """The Python code for a sleep whose argv carries the run's unique `token`."""
    return f"import time; time.sleep({duration_s})  # {token}"


def wait_command(duration_s: int, token: str) -> str:
    """A Python sleep whose command line carries the run's unique `token`."""
    argv = [sys.executable, "-c", wait_code(duration_s, token)]
    return subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)


def last_tool(records_api, source) -> str:
    """The last tool call and result in `source`, for a readiness failure."""
    call = None
    result = None
    try:
        records = records_api.records(source, kinds={"tool_call", "tool_result"})
        for record in records:
            if record.kind == "tool_call":
                call = {"name": str(record.name), "input": record.input}
            else:
                result = {"is_error": record.is_error, "output": record.output[-2000:]}
    except (OSError, ValueError) as exc:
        return f"last tool call: unreadable ({exc}); last tool result: unreadable ({exc})"
    return f"last tool call: {call!r}; last tool result: {result!r}"


def _subagent_source(records_api, row: store.LaunchRow, env: dict[str, str]):
    session_id = row.newest_session_id or row.session_id
    if not session_id:
        return None
    found = records_api.find("claude", session_id,
                             root=records_api.root("claude", env))
    if not found.hits:
        return None
    listed = records_api.subagents(found.hits[0].source)
    entries = tuple(getattr(listed, "entries", ()) or ())
    return entries[-1].source if entries else found.hits[0].source


def _wait_failure(records_api, row: store.LaunchRow, env: dict[str, str], token: str,
                  why: str) -> str:
    source = _subagent_source(records_api, row, env)
    evidence = (last_tool(records_api, source) if source is not None
                else "last tool call: None; last tool result: None")
    return f"wait process {token!r} {why}; {evidence}"


def wait_for_subagent_process(row: store.LaunchRow, env: dict[str, str], code: str,
                              *, token: str, timeout_s: float) -> list[int]:
    """Wait for a subagent's tokened wait, failing when its run has ended."""
    records_api = pytest.importorskip(
        "moxi_sessions.api", reason="needs sessions' transcript reader")
    turns = first.turns_api(quiet=True)
    assert turns is not None
    host_seen = False

    def running() -> list[int] | None:
        nonlocal host_seen
        pids = processes_running(code)
        if pids:
            return pids
        session_id = row.newest_session_id or row.session_id
        try:
            session = turns.find(session_id=session_id) if session_id else None
        except Exception:  # noqa: BLE001 -- an unread host is not proof the run ended
            session = None
        if session is None and host_seen:
            pytest.fail(_wait_failure(records_api, row, env, token,
                                      "is absent and the host has no run"))
        if session is None:
            return None
        host_seen = True
        try:
            agents = tuple(getattr(session.agents(), "entries", ()) or ())
        finally:
            session.close()
        subagents = [agent for agent in agents
                     if agent.kind in ("subagent", "teammate")]
        if subagents and all(agent.final is True for agent in subagents):
            pytest.fail(_wait_failure(records_api, row, env, token,
                                      "is absent and the subagent run has ended"))
        return None

    return wait_for(
        running, timeout=timeout_s, interval=0.5,
        what=lambda: _wait_failure(records_api, row, env, token,
                                   "to appear before the readiness timeout"))


#: The person window these tests set (`relaunch.person_s`), short of the default two
#: minutes, so a hold for a person ends soon in a test.
PERSON_S = 10


def settled(row: store.LaunchRow) -> None:
    """Wait until the session's quiet read holds nothing. The answer shows in the pane
    before turns closes the turn, and an act refuses or waits on a read that holds."""
    from moxi_launcher import quiet, slots, target

    api_ = slots.api()
    held: list[str] = []

    def is_quiet() -> bool:
        found = target.find(row.session_id, slots_api=api_)
        try:
            if found.session is None:
                held[:] = ["the session is not live"]
                return False
            reading = quiet.read(found.session, slot=row.slot, slots_api=api_,
                                 person_s=PERSON_S)
            held[:] = [str(hold) for hold in reading.holds]
            return reading.quiet
        finally:
            found.close()
    wait_for(is_quiet, timeout=120, interval=1.0,
             what=lambda: f"session {row.session_id}'s quiet read to hold nothing; "
                          f"held: {'; '.join(held)}")


def claude_in_slot(work: Path, env: dict[str, str], brief: str, *, extra=(), **typed):
    """A Claude launch in a slot, as a person makes it; returns the result and its row."""
    slot_settings()
    request = api.LaunchRequest(
        typed={**flags("claude"), "target": "slot", "brief": brief, "cwd": str(work),
               **typed},
        extra=(*CLAUDE_OWN, *extra), cwd=str(work),
        off_posture=bool(typed.get("allowed_tools")))
    result = api.launch(request, env=env)
    return result, launch_row(result.request_id)


# -- resume: Claude without turns -------------------------------------------------------


def test_an_ended_claude_slot_session_resumes_in_its_slot_with_what_it_said(
        live_env, work, own_slots, monkeypatch):
    """A Claude session launched in a slot answers its brief and is ended by a person.
    The past-sessions list shows it ended and resumable; resume launches it again in the
    same slot with `--resume` and the same session id, and the resumed session shows the
    answer it gave before. While it runs, a second resume of it is refused `live` and
    writes nothing."""
    needs("claude")
    monkeypatch.setattr(first, "turns_api", lambda quiet=False: None)
    brief, answer = words()
    result, row = claude_in_slot(work, live_env, brief)
    new = None
    try:
        assert result.state == "started", result.line
        assert row.slot and row.pane_id and row.session_id, row
        wait_for(lambda: answer in pane_text(own_slots, row.pane_id, live_env),
                 timeout=ANSWER_S, interval=0.5,
                 what=lambda: f"{answer} in pane {row.pane_id}; saw "
                              f"{pane_text(own_slots, row.pane_id, live_env)[-2000:]}")
        end_as_a_person(own_slots, row.pane_id, live_env)

        [listed] = [e for e in resume.sessions(turns=None).data["sessions"]
                    if e["request_id"] == row.request_id]
        assert (listed["live"], listed["resumable"]) == (False, True), listed

        got = resume.resume(row.session_id, turns=None, caller_env=live_env)
        assert got.exit_code == 0, got.lines
        new = launch_row(got.data["request_id"])
        assert (new.resume_of, new.session_id, new.slot) == (
            row.request_id, row.session_id, row.slot), new
        assert new.argv[1:3] == ["--resume", row.session_id], new.argv
        assert "--session-id" not in new.argv
        assert all(word in new.argv for word in CLAUDE_OWN), new.argv
        wait_for(lambda: answer in history(own_slots, new.pane_id, live_env),
                 timeout=ANSWER_S, interval=0.5,
                 what=lambda: f"{answer} in the resumed pane {new.pane_id}; saw "
                              f"{history(own_slots, new.pane_id, live_env)[-2000:]}")
        conn = store.connect(create=False)
        try:
            assert store.resolve(conn, row.session_id).request_id == new.request_id
        finally:
            conn.close()

        before = launches()
        with pytest.raises(resume.Refused) as refused:
            resume.resume(row.session_id, turns=None, caller_env=live_env)
        assert refused.value.code == "live", refused.value.problem
        assert launches() == before
    finally:
        kill_panes(own_slots, live_env, row.pane_id if row else None,
                   new.pane_id if new else None)


# -- relaunch: Claude with turns --------------------------------------------------------


def arming_brief(handoff: Path, exported: str, passed: str) -> tuple[str, str]:
    """A brief that writes a handoff and arms a self relaunch with it from the session's
    own shell, exporting two variables there first; and the word the handoff asks for."""
    ask, answer = words()
    command = (f"printf '%s\\n' '{ask}' > {handoff} && export {exported}=1 {passed}=1 && "
               f"{moxi_command()} launcher relaunch --self --handoff {handoff}")
    return (f"Run this one shell command with your Bash tool, exactly as written, then "
            f"end your turn without doing anything else: {command}"), answer


def test_a_self_relaunch_of_claude_in_a_slot_comes_back_with_its_handoff_alone(
        live_env, work, own_slots, tmp_path):
    """The session, launched with `recycle_at_limit = relaunch` and a notes directory so
    it may recycle itself, writes its handoff in its handoff folder and arms its own
    relaunch. The run ends `relaunched`; the new launch is in
    the same pane, its handoff arrives as its first turn, and its environment holds the
    new launch's stamp, not the old one's, and no variable the arming shell exported but
    the one `relaunch.pass_env` names."""
    needs_claude_with_turns(work, live_env)
    tag = secrets.token_hex(3).upper()
    exported, passed = f"LIVE_ARMED_{tag}", f"LIVE_PASSED_{tag}"
    config.set_value("launcher", "relaunch.pass_env", [passed], by="launcher live test")
    config.set_value("launcher", "relaunch.person_s", 5, by="launcher live test")
    notes_dir = tmp_path / "notes"
    notes_dir.mkdir()
    handoff = handoffs.handoff_dir(work, notes_dir=str(notes_dir), create=True) / "handoff.md"
    brief, answer = arming_brief(handoff, exported, passed)
    result, row = claude_in_slot(work, live_env, brief, recycle_at_limit="relaunch",
                                 notes_dir=str(notes_dir), **BASH_ALLOWED)
    new = None
    try:
        assert result.state in ("started", "first-sent"), result.line

        def ended() -> store.Run | None:
            done = [r for r in runs_of(row.request_id) if r.kind == "relaunch"
                    and not r.open]
            return done[0] if done else None
        run = wait_for(ended, timeout=relaunch_bound(), interval=1.0,
                       what=lambda: f"the relaunch run; saw "
                                    f"{pane_text(own_slots, row.pane_id, live_env)[-2000:]}")
        assert run.outcome == "relaunched", (run, run_events(run.run_id))
        new = launch_row(run.new_request_id)
        assert (new.relaunch_of, new.slot, new.pane_id) == (row.request_id, row.slot,
                                                            row.pane_id)
        wait_for(lambda: answer in pane_text(own_slots, new.pane_id, live_env),
                 timeout=ANSWER_S, interval=0.5,
                 what=lambda: f"{answer} from the handoff; saw "
                              f"{pane_text(own_slots, new.pane_id, live_env)[-2000:]}")
        env = proc.process_env(new.pid) or {}
        assert env.get(common.REQUEST_ENV) == new.request_id
        assert env.get(common.RELAUNCH_ENV) == run.run_id
        assert exported not in env and env.get(passed) == "1", sorted(env)
    finally:
        kill_panes(own_slots, live_env, row.pane_id if row else None,
                   new.pane_id if new else None)


def relaunch_bound() -> float:
    return ANSWER_S + 120


#: The arrow key up, as a terminal sends it: copy mode moves its cursor on it.
UP = b"\x1b[A"


def prefix_keys(socket: str, env: dict[str, str]) -> bytes:
    """The bytes a terminal sends for the tmux prefix of slots' server (`C-b` unless
    the person changed it)."""
    done = subprocess.run(["tmux", "-S", socket, "show-options", "-gv", "prefix"],
                          capture_output=True, text=True, env=env, timeout=10, check=True)
    name = done.stdout.strip()
    if name in ("C-Space", "C-@"):
        return b"\x00"
    if name.startswith("C-") and len(name) == 3:
        return bytes([ord(name[2].lower()) & 0x1f])
    if name.startswith("M-") and len(name) == 3:
        return b"\x1b" + name[2].encode()
    if len(name) == 1:
        return name.encode()
    pytest.skip(f"the tmux prefix {name!r} is not one this test can type")


def in_copy_mode(socket: str, pane_id: str, env: dict[str, str]) -> bool:
    done = subprocess.run(["tmux", "-S", socket, "display-message", "-p", "-t", pane_id,
                           "#{pane_in_mode}"], capture_output=True, text=True, env=env,
                          timeout=10)
    return done.stdout.strip() == "1"


def test_a_relaunch_armed_while_a_client_types_waits_and_says_person(live_env, work,
                                                                     own_slots,
                                                                     tmp_path):
    """A tmux client attached to the slot puts the run pane in copy mode and keeps
    pressing keys there while the run waits: the run's status shows it waiting on
    `person`, and nothing is exited meanwhile. The keys go to tmux, never to Claude's
    prompt box, so no `draft` wait is recorded. `quiet` reads copy mode before a
    client's activity, so the hold this test sees is copy mode's; the client's keys
    would hold too, but copy mode names the hold. The session is launched with
    `recycle_at_limit = relaunch` and a notes directory, so it may arm its own
    relaunch, and its handoff goes in its handoff folder."""
    needs_claude_with_turns(work, live_env)
    tag = secrets.token_hex(3).upper()
    config.set_value("launcher", "relaunch.person_s", 30, by="launcher live test")
    notes_dir = tmp_path / "notes"
    notes_dir.mkdir()
    handoff = handoffs.handoff_dir(work, notes_dir=str(notes_dir), create=True) / "handoff.md"
    brief, _ = arming_brief(handoff, f"LIVE_ARMED_{tag}", f"LIVE_PASSED_{tag}")
    result, row = claude_in_slot(work, live_env, brief, recycle_at_limit="relaunch",
                                 notes_dir=str(notes_dir), **BASH_ALLOWED)
    # The fence leaves TERM out, and a tmux client with none won't open its terminal; a
    # person's terminal always sets one.
    client = Terminal(["/usr/bin/env", "tmux", "-S", own_slots, "attach", "-t",
                       row.pane_id], {**live_env, "TERM": "xterm"}, work)
    try:
        def armed() -> store.Run | None:
            found = [r for r in runs_of(row.request_id) if r.kind == "relaunch"]
            return found[0] if found else None
        run = wait_for(armed, timeout=ANSWER_S, interval=0.5,
                       what=lambda: f"the armed run; saw "
                                    f"{pane_text(own_slots, row.pane_id, live_env)[-2000:]}")

        client.press(prefix_keys(own_slots, live_env) + b"[")
        wait_for(lambda: in_copy_mode(own_slots, row.pane_id, live_env), timeout=10,
                 interval=0.5,
                 what=lambda: f"copy mode in the run pane; the client showed "
                              f"{client.text()[-300:]!r}")

        def waits() -> list[dict]:
            return [e.detail for e in run_events(run.run_id) if e.kind == "wait"]

        def says_person() -> dict | None:
            client.press(UP)
            return next((w for w in waits() if w.get("word") == "person"), None)
        person = wait_for(says_person, timeout=60, interval=2.0,
                          what=lambda: f"a wait on person; the client showed "
                                       f"{client.text()[-300:]!r}, the run's events "
                                       f"{[(e.kind, e.detail) for e in run_events(run.run_id)]}, "
                                       f"the pane "
                                       f"{pane_text(own_slots, row.pane_id, live_env)[-1500:]}")
        assert "copy mode" in person.get("detail", ""), person
        assert not [w for w in waits() if w.get("word") == "draft"], waits()
        shown = relaunch.status(run.run_id)
        assert "person" in " ".join(shown.lines), shown.lines
        current = [r for r in runs_of(row.request_id) if r.run_id == run.run_id][0]
        assert current.open and not pane_dead(own_slots, row.pane_id, live_env)
    finally:
        if row and in_copy_mode(own_slots, row.pane_id, live_env):
            subprocess.run(["tmux", "-S", own_slots, "send-keys", "-X", "-t", row.pane_id,
                            "cancel"], env=live_env, capture_output=True, timeout=10)
        client.close()
        kill_panes(own_slots, live_env, row.pane_id if row else None)


class DirectorComms:
    """comms as it is installed, but for the caller's identity: the test process holds
    no session of its own for comms' claim to prove, so it stands in as `director`."""

    def __init__(self, real, director: str):
        self._real, self.director = real, director

    def __getattr__(self, name):
        return getattr(self._real, name)

    def caller_identity(self, env=None):
        return self._real.qualify(self.director, self._real.GLOBAL)


class JobInHere:
    """slots as it is installed, but a job the call starts is kept, not run: the test
    runs it in this process, in the environment and folder slots would have given it, so
    the job's own cache read can take a stand-in."""

    def __init__(self, real):
        self._real, self.started = real, []

    def __getattr__(self, name):
        return getattr(self._real, name)

    def run_job(self, name, argv, *, env, cwd):
        self.started.append(types.SimpleNamespace(name=name, argv=list(argv), env=dict(env),
                                                   cwd=cwd))
        return types.SimpleNamespace(exec="started", exec_line=None)

    def run_kept(self, monkeypatch, **seams) -> str:
        """Run the one kept job to its end, as `moxi-launcher-job KIND RUN` would."""
        [kept] = self.started
        kind, run_id = kept.argv[-2:]
        with monkeypatch.context() as patched:
            for name in list(os.environ):
                patched.delenv(name)
            for name, value in kept.env.items():
                patched.setenv(name, value)
            patched.chdir(kept.cwd)
            return job.run(kind, run_id, **seams)


class Cache:
    """A stand-in for cache's read of a session: its kind, its age and its lifetime."""

    def __init__(self, kind: str, age: float, ttl: float = 3600.0,
                 response: float | None = 0.0):
        self.kind, self.age, self.ttl, self.response = kind, age, ttl, response

    def read(self, harness, session_id, **options):
        return types.SimpleNamespace(kind=self.kind, age_s=self.age,
                                     ttl_s=self.ttl, response_s=self.response)


def test_a_director_relaunch_of_claude_in_a_slot(live_env, work, own_slots, tmp_path,
                                                 monkeypatch):
    """A director relaunches a session that names it. The run ends `relaunched`; the new
    launch is in the same pane, posture `relaunched` with the director's handoff as its
    first turn, and
    its environment holds the new launch's stamp, of the director's shell only the name
    `relaunch.director_pass_env` lists, and none of what the session's own shell
    exported. The caller's comms identity is stood in (`DirectorComms`): proving it takes
    a director session bound on a comms daemon, and no fixture here runs one of the
    test's own. The launch has a notes directory and the handoff is in its handoff
    folder, where a director's handoff must be. The cache reads cold through a stand-in,
    since the session has just answered and a director's relaunch of a warm session is
    refused; the job reads the cache again, so the call's job runs in this process with
    the same stand-in (`JobInHere`), in the environment and folder slots gives a job."""
    needs_claude_with_turns(work, live_env)
    comms = presets.comms_api()
    if comms is None:
        pytest.skip("needs comms, which a director's relaunch asks")
    tag = secrets.token_hex(3).upper()
    shell_var, director_var, passed = (f"LIVE_SESSION_{tag}", f"LIVE_DIRECTOR_{tag}",
                                       f"LIVE_DPASSED_{tag}")
    config.set_value("launcher", "relaunch.person_s", PERSON_S, by="launcher live test")
    config.set_value("launcher", "relaunch.director_pass_env", [passed],
               by="launcher live test")
    ask, answer = words()
    brief = (f"Run the shell command `export {shell_var}=1` with your Bash tool, then: "
             f"{ask}")
    notes_dir = tmp_path / "notes"
    notes_dir.mkdir()
    result, row = claude_in_slot(work, live_env, brief, director=["boss"],
                                 notes_dir=str(notes_dir), **BASH_ALLOWED)
    new = None
    try:
        assert result.state in ("started", "first-sent"), result.line
        wait_for(lambda: answer in pane_text(own_slots, row.pane_id, live_env),
                 timeout=ANSWER_S, interval=0.5,
                 what=lambda: f"{answer} in pane {row.pane_id}; saw "
                              f"{pane_text(own_slots, row.pane_id, live_env)[-2000:]}")
        settled(row)
        handoff = handoffs.handoff_dir_of_row(row, create=True) / "director-handoff.md"
        ask, answer = words()
        handoff.write_text(ask + "\n")
        director_env = {**live_env, director_var: "1", passed: "1"}
        slots_api = JobInHere(slots.api())
        done = relaunch.call_director(row.session_id, handoff=str(handoff),
                                      caller_env=director_env, slots_api=slots_api,
                                      comms=DirectorComms(comms, "boss"),
                                      cache=Cache("cold", 4000.0), follow=False)
        assert done.exit_code == 0, done.lines
        slots_api.run_kept(monkeypatch, cache=Cache("cold", 4000.0))

        def ended() -> store.Run | None:
            finished = [r for r in runs_of(row.request_id) if r.kind == "relaunch"
                        and not r.open]
            return finished[0] if finished else None
        run = wait_for(ended, timeout=relaunch_bound(), interval=1.0,
                       what=lambda: f"the director's run; saw "
                                    f"{pane_text(own_slots, row.pane_id, live_env)[-2000:]}")
        assert (run.mode, run.outcome) == ("director", "relaunched"), (
            run, run_events(run.run_id))
        new = launch_row(run.new_request_id)
        assert (new.relaunch_of, new.slot, new.pane_id) == (row.request_id, row.slot,
                                                            row.pane_id)
        assert new.posture == f"relaunched (handoff: {handoff})", new.posture
        assert new.handoff_path == str(handoff)
        wait_for(lambda: answer in pane_text(own_slots, new.pane_id, live_env),
                 timeout=ANSWER_S, interval=0.5,
                 what=lambda: f"{answer} from the handoff; saw "
                              f"{pane_text(own_slots, new.pane_id, live_env)[-2000:]}")
        wait_for(lambda: launch_row(new.request_id).pid, timeout=60, interval=0.5,
                 what="the new launch's process")
        env = proc.process_env(launch_row(new.request_id).pid) or {}
        assert env.get(common.REQUEST_ENV) == new.request_id
        assert env.get(common.RELAUNCH_ENV) == run.run_id
        assert env.get(passed) == "1", sorted(env)
        assert director_var not in env and shell_var not in env, sorted(env)
    finally:
        kill_panes(own_slots, live_env, row.pane_id if row else None,
                   new.pane_id if new else None)


# -- exit-session: Claude with turns ----------------------------------------------------


def test_exit_session_ends_claude_through_the_exit_dialog_and_its_background_shell(
        live_env, work, own_slots):
    """The session starts a background shell and answers. A background shell holds an
    exit until the session has been idle an hour, so cache's read is a stand-in that
    reads it idle past the hour. exit-session exits it through turns and answers Claude's
    exit dialog through slots: the verdict is `exited`, the exit log holds it, the pane is
    dead, and the background shell is gone."""
    needs_claude_with_turns(work, live_env)
    config.set_value("launcher", "relaunch.person_s", PERSON_S, by="launcher live test")
    seconds = 900 + secrets.randbelow(90000)
    token = f"moxi-exit-session-{uuid.uuid4().hex}"
    code = wait_code(seconds, token)
    command = wait_command(seconds, token)
    ask, answer = words()
    brief = (f"Start the shell command `{command}` in the background with your Bash "
             f"tool's background option, then: {ask}")
    result, row = claude_in_slot(work, live_env, brief, **BASH_ALLOWED)
    try:
        wait_for(lambda: answer in pane_text(own_slots, row.pane_id, live_env)
                 and processes_running(code), timeout=ANSWER_S, interval=0.5,
                 what=lambda: f"{answer} and {token}; saw "
                              f"{pane_text(own_slots, row.pane_id, live_env)[-2000:]}")
        settled(row)
        done = exits.exit_session(row.session_id, caller_env=live_env,
                                  cache=Cache("cold", 4000.0))
        assert (done.exit_code, done.data["outcome"]) == (0, "exited"), done.lines
        assert pane_dead(own_slots, row.pane_id, live_env)
        wait_for(lambda: not processes_running(code), timeout=30, interval=0.5,
                 what=f"{token} to end")
        conn = store.connect(create=False)
        try:
            [logged] = [e for e in store.exits_log(conn) if e.request_id == row.request_id]
        finally:
            conn.close()
        assert logged.verdict == "exited"
    finally:
        for pid in processes_running(code):
            os.kill(pid, 15)
        kill_panes(own_slots, live_env, row.pane_id if row else None)


# -- recycle and keep-warm ---------------------------------------------------------------


@pytest.mark.parametrize("command", ["clear", "compact"])
def test_a_clear_and_a_compact_on_expiry(live_env, work, own_slots, command):
    """A launch with `recycle_on_expiry` cleared once its cache reads cold, and one
    compacted while its cache still reads warm in the compact window, while a background
    shell of the session runs. cache's timer asks only near or past a Claude session's
    cache lifetime (most often an hour after its last request), so the test asks itself,
    with a stand-in cache that reads cold and idle past the hour, or warm 300 s before the
    expiry. The rest is live: the launch, the quiet read against Claude's idle screen,
    turns' command and Claude's answer to it. A clear stops the background shells, where
    turns can; a compact never does."""
    needs_claude_with_turns(work, live_env)
    config.set_value("launcher", "relaunch.person_s", PERSON_S, by="launcher live test")
    if command == "compact":
        config.set_value("launcher", "compaction.enabled", value=True,
                         by="launcher live test")
    seconds = 900 + secrets.randbelow(90000)
    token = f"moxi-{command}-{uuid.uuid4().hex}"
    code = wait_code(seconds, token)
    wait = wait_command(seconds, token)
    ask, answer = words()
    brief = (f"Start the shell command `{wait}` in the background with your Bash "
             f"tool's background option, then: {ask}")
    result, row = claude_in_slot(work, live_env, brief, recycle_on_expiry=command,
                                 **BASH_ALLOWED)
    try:
        assert result.state in ("started", "first-sent"), result.line
        wait_for(lambda: answer in pane_text(own_slots, row.pane_id, live_env)
                 and processes_running(code), timeout=ANSWER_S, interval=0.5,
                 what=lambda: f"{answer} and {token}; saw "
                              f"{pane_text(own_slots, row.pane_id, live_env)[-2000:]}")
        settled(row)
        read = Cache("cold", 4000.0) if command == "clear" else Cache("warm", 3300.0)
        verdict = recycle.ask_expiry(row.session_id, cache=read, comms=None,
                                     caller_env=live_env)
        done = "cleared" if command == "clear" else "compacted"
        assert verdict.outcome == done, verdict
        [run] = [r for r in runs_of(row.request_id) if r.mode == "expiry"]
        assert (run.kind, run.outcome) == (command, done)
        [asked] = [e for e in run_events(run.run_id) if e.kind == command]
        assert not pane_dead(own_slots, row.pane_id, live_env)
        if command == "clear":
            assert asked.detail["stop_shells"] is True, asked.detail
            wait_for(lambda: not processes_running(code), timeout=60, interval=0.5,
                     what=f"{token} to be stopped by the clear")
        else:
            assert asked.detail["stop_shells"] is False, asked.detail
    finally:
        for pid in processes_running(code):
            os.kill(pid, 15)
        kill_panes(own_slots, live_env, row.pane_id if row else None)


#: How long a keep-warm test's subagent runs: long enough to be at work at the asks.
SUBAGENT_S = 240


def test_a_keep_warm_nudge_while_a_subagent_runs(live_env, work, own_slots):
    """A keep-warm launch hands a subagent work in the background and ends its turn; asked
    inside its window, the launcher nudges it, naming the subagent, and the nudge arrives
    as a turn. cache's timer asks from 15 to 6 minutes before the cache expires, most of
    an hour after the last request for a Claude session, so the test asks itself, with a
    stand-in cache that reads 50 minutes old with an hour's lifetime. The rest is live:
    turns' facts and agents, and the delivery."""
    needs_claude_with_turns(work, live_env)
    ask, answer = words()
    token = f"moxi-keep-warm-{uuid.uuid4().hex}"
    code = wait_code(SUBAGENT_S, token)
    command = wait_command(SUBAGENT_S, token)
    brief = (f"Use your Agent tool with run_in_background set to true to start one "
             f"subagent whose only task is to run the shell command `{command}` "
             f"with its Bash tool and then reply done. Do not wait for it. As soon as it "
             f"has started: {ask}")
    result, row = claude_in_slot(work, live_env, brief, keep_warm="on",
                                 allowed_tools=["Bash", "Agent", "Task"])
    try:
        assert result.state in ("started", "first-sent"), result.line
        wait_for(lambda: answer in pane_text(own_slots, row.pane_id, live_env),
                 timeout=ANSWER_S, interval=0.5,
                 what=lambda: f"{answer} in pane {row.pane_id}; saw "
                              f"{pane_text(own_slots, row.pane_id, live_env)[-2000:]}")
        wait_for_subagent_process(row, live_env, code, token=token, timeout_s=ANSWER_S)
        seen = []

        def nudged() -> keepwarm.Verdict | None:
            verdict = keepwarm.ask(row.session_id, cache=Cache("warm", 3000.0),
                                   caller_env=live_env)
            seen.append((verdict.outcome, verdict.word))
            return verdict if verdict.outcome is not None else None
        verdict = wait_for(nudged, timeout=SUBAGENT_S - 60, interval=3.0,
                           what=lambda: f"a nudge; the asks ended {seen[-5:]}; saw "
                                        f"{pane_text(own_slots, row.pane_id, live_env)[-2000:]}")
        assert verdict.outcome == "nudged", (verdict, seen)
        [run] = [r for r in runs_of(row.request_id) if r.kind == keepwarm.KIND]
        [nudge] = [e for e in run_events(run.run_id) if e.kind == "nudge"]
        assert nudge.detail.get("agents"), nudge.detail
        wait_for(lambda: "Keep-warm from launcher" in history(own_slots, row.pane_id,
                                                              live_env),
                 timeout=60, interval=0.5,
                 what=lambda: f"the nudge in pane {row.pane_id}; saw "
                              f"{pane_text(own_slots, row.pane_id, live_env)[-2000:]}")
    finally:
        for pid in processes_running(code):
            os.kill(pid, 15)
        kill_panes(own_slots, live_env, row.pane_id if row else None)


def test_a_compact_at_the_limit(live_env, work, own_slots):
    """A launch with `recycle_at_limit = compact` compacted when usage says its context
    crossed `limit_at`."""
    pytest.skip("usage is not built: recycle_at_limit is not offered, and no crossing "
                "comes")
