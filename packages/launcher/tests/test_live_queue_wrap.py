"""Live: a private queue switches off while a headless run sleeps, then follows the
wrap-up steer through turns.

Marked ``live``, deselected by a plain run, and run only with ``MOXI_TEST_LIVE=1``
(``pytest -m live``). The queue, launcher database, comms daemon and comms record all
use the test fence's own ``MOXI_HOME``. The harness alone gets the real home so it can
read its sign-in. A private comms daemon is started for the wrapper's transient name.

Claude and Codex run through their comms wrappers and turns hosts. OpenCode is a named
case but skipped: its launcher composer does not yet reach turns, so its launches carry
no comms identity or turns steer.

The brief runs a tokened Python sleep in one tool call, then ``true``, then answers. Once
the process table shows the sleep, the queue switch goes off. The probe reads the
first wrap event, the delivery by ref after the initial 30-second wait, the host log,
the stream's ``command_lifecycle`` rows by message UUID, and the transcript. It prints
one compact evidence object for the build report.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
from moxi import config, proc
from moxi_dev.testing import wait_for
from test_live import CLAUDE_MODEL, live_env, needs, work  # noqa: F401
from test_live_acts import last_tool, processes_running, wait_code, wait_command

from moxi_launcher import (catalog, compose, first, presets, queue, queue_store, signin,
                           store, targets, tick, waiter, wrapup)

sessions = pytest.importorskip("moxi_sessions.api", reason="needs sessions' transcript reader")

pytestmark = [pytest.mark.live,
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="turns' Claude host has no Windows port")]

# Read before conftest's test fence replaces the reaper.
REAL_REAP = proc.reap
REAL_UNDER_WAITER = targets._under_waiter
RUN_S = 120
PROBE_S = 300
JOB = "queue-wrap-live"
IDENTITY = "queue-wrap-live"
SCOPE = "launcher-live"


@pytest.fixture(scope="session")
def real_home() -> str:
    """The account home the harness alone gets while pytest starts under an isolated
    home. This live probe is skipped on Windows, where `pwd` is unavailable."""
    import pwd

    return pwd.getpwuid(os.getuid()).pw_dir


def _job() -> queue_store.Job:
    conn = store.connect()
    try:
        return queue_store.find(conn, JOB)
    finally:
        conn.close()


def _row(request_id: str) -> store.LaunchRow | None:
    conn = store.connect(create=False)
    try:
        return store.get(conn, request_id)
    finally:
        conn.close()


def _wraps(seq: int) -> list[dict[str, Any]]:
    conn = store.connect(create=False)
    try:
        return [dict(event.detail) for event in queue_store.events(conn, seq)
                if event.kind == wrapup.EVENT]
    finally:
        conn.close()


def _two_wraps(seq: int) -> list[dict[str, Any]] | None:
    rows = _wraps(seq)
    return rows if len(rows) >= 2 else None


def _ended(request_id: str) -> bool:
    conn = store.connect(create=False)
    try:
        return waiter.ended_event(conn, request_id) is not None
    finally:
        conn.close()


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _transcript(harness: str, session_id: str, env: dict[str, str]) -> Path | None:
    found = sessions.find(harness, session_id, root=sessions.root(harness, env))
    return Path(found.hits[0].source.path) if found.hits else None


def _has_value(value: Any, wanted: str) -> bool:
    if isinstance(value, str):
        return value == wanted
    if isinstance(value, dict):
        return any(_has_value(item, wanted) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_has_value(item, wanted) for item in value)
    return False


def _has_tool_command(harness: str, session_id: str, env: dict[str, str],
                      command: str) -> bool:
    found = sessions.find(harness, session_id, root=sessions.root(harness, env))
    if not found.hits:
        return False
    try:
        records = sessions.records(found.hits[0].source, kinds={"tool_call"})
        encoded = json.dumps(command)
        return any(_has_value(record.input, command)
                   or (record.name == "exec" and isinstance(record.input, str)
                       and (f'"cmd":{encoded}' in record.input
                            or f'"cmd": {encoded}' in record.input))
                   for record in records)
    except (OSError, ValueError):
        return False


def _transcript_evidence(harness: str, session_id: str,
                         env: dict[str, str]) -> list[dict[str, Any]]:
    found = sessions.find(harness, session_id, root=sessions.root(harness, env))
    if not found.hits:
        return []
    evidence = []
    for record in sessions.records(found.hits[0].source,
                                   kinds={"message", "tool_call", "tool_result"}):
        if record.kind == "tool_call":
            evidence.append({"kind": record.kind, "at": str(record.time),
                             "name": str(record.name), "input": record.input})
        elif record.kind == "tool_result":
            evidence.append({"kind": record.kind, "at": str(record.time),
                             "is_error": (record.is_error
                                          if isinstance(record.is_error, bool) else None),
                             "output": record.output[-2000:]})
        elif wrapup.STEER.split(" ({why})", 1)[0] in record.text:
            evidence.append({"kind": record.kind, "at": str(record.time),
                             "role": str(record.role), "text": record.text})
    return evidence


def _last_tool(harness: str, session_id: str | None,
               env: dict[str, str]) -> str:
    if not session_id:
        return "last tool call: None; last tool result: None"
    found = sessions.find(harness, session_id, root=sessions.root(harness, env))
    if not found.hits:
        return "last tool call: None; last tool result: None"
    return last_tool(sessions, found.hits[0].source)


def _readiness_failure(harness: str, request_id: str, env: dict[str, str],
                       token: str, why: str) -> str:
    current = _row(request_id)
    session_id = ((current.newest_session_id or current.session_id)
                  if current is not None else None)
    return (f"wait process {token!r} {why}; "
            f"{_last_tool(harness, session_id, env)}")


def _wait_process(harness: str, request_id: str, env: dict[str, str], code: str,
                  token: str, turns: Any, *, timeout_s: float) -> list[int]:
    """Wait only on the process table, failing when the run has already ended."""
    host_seen = False

    def running() -> list[int] | None:
        nonlocal host_seen
        pids = processes_running(code)
        if pids:
            return pids
        current = _row(request_id)
        session_id = ((current.newest_session_id or current.session_id)
                      if current is not None else None)
        if _ended(request_id) or (current is not None and current.state == "failed"):
            pytest.fail(_readiness_failure(
                harness, request_id, env, token, "is absent and the launch has ended"))
        if session_id:
            try:
                session = turns.find(session_id=session_id)
            except Exception:  # noqa: BLE001 -- an unread host is not proof the run ended
                session = None
            if session is None and host_seen:
                pytest.fail(_readiness_failure(
                    harness, request_id, env, token, "is absent and the host has no run"))
            if session is not None:
                host_seen = True
                session.close()
        return None

    return wait_for(
        running, timeout=timeout_s, interval=0.5,
        what=lambda: _readiness_failure(
            harness, request_id, env, token, "to appear before the readiness timeout"))


def _json_lines(text: str) -> list[dict[str, Any]]:
    found = []
    for line in text.splitlines():
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            found.append(value)
    return found


def _lifecycle(text: str) -> list[dict[str, Any]]:
    return [line for line in _json_lines(text)
            if line.get("type") == "command_lifecycle"
            and isinstance(line.get("command_uuid"), str)]


def _late_wrap_failure(seq: int, request_id: str, log_path: Path) -> str:
    """All waiter and command-lifecycle evidence for a late-wrap timeout."""
    text = _read(log_path)
    waiter_prefix = f"launch {request_id}:"
    waiter_lines = [line for line in text.splitlines() if line.startswith(waiter_prefix)]
    lifecycle_lines = []
    for line in text.splitlines():
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict) and value.get("type") == "command_lifecycle":
            lifecycle_lines.append(line)
    return (f"a late started wrap; wraps={_wraps(seq)!r}; "
            f"waiter lines={waiter_lines!r}; "
            f"command_lifecycle lines={lifecycle_lines!r}")


def _host_lines(text: str) -> list[str]:
    """The host's own log lines, apart from the stream JSON it copies to stdout."""
    out = []
    for line in text.splitlines():
        try:
            json.loads(line)
        except ValueError:
            if line.strip():
                out.append(line.strip())
    return out


def _shown(value: Any) -> dict[str, Any]:
    return {"kind": getattr(value, "KIND", type(value).__name__.lower()),
            "reason": getattr(value, "reason", None),
            "delivery": getattr(value, "delivery", None),
            "turn_id": getattr(value, "turn_id", None)}


def _wait_ref(turns: Any, ref: str, session_id: str) -> dict[str, Any]:
    try:
        return _shown(turns.wait_ref(ref, session_id=session_id, until="started",
                                    timeout_s=0))
    except TimeoutError:
        return {"kind": "pending", "reason": None, "delivery": None, "turn_id": None}


def _scope_waiters() -> dict[str, dict[str, Any]]:
    """The account's job scopes and whether each recorded waiter is live."""
    if not sys.platform.startswith("linux") or shutil.which("systemctl") is None:
        return {}
    listed = subprocess.run(
        ["systemctl", "--user", "list-units", "moxi-job-*", "--all", "--plain",
         "--no-legend", "--no-pager"], capture_output=True, text=True, timeout=30)
    units = [line.split()[0] for line in listed.stdout.splitlines() if line.strip()]
    if listed.returncode != 0 or not units:
        return {}
    shown = subprocess.run(
        ["systemctl", "--user", "show", "--property=Id,Description", *units],
        capture_output=True, text=True, timeout=30)
    if shown.returncode != 0:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for block in shown.stdout.split("\n\n"):
        values = dict(line.partition("=")[::2] for line in block.splitlines() if line)
        unit = values.get("Id", "")
        description = values.get("Description", "")
        fields = ([part.strip() for part in description[len("moxi cap; "):].split(";")]
                  if description.startswith("moxi cap; ") else [])
        if not unit.startswith("moxi-job-"):
            continue
        waiter = (fields[-1][len("waiter "):]
                  if fields and fields[-1].startswith("waiter ") else None)
        live = False
        if waiter:
            pid, _, ticks = waiter.partition(":")
            try:
                stat = Path(f"/proc/{pid}/stat").read_bytes()
            except OSError:
                stat = b""
            parts = stat[stat.rfind(b")") + 2:].split()
            started = parts[19].decode() if len(parts) >= 20 else None
            live = pid.isdigit() and ticks.isdigit() and started == ticks
        out[unit] = {"waiter": waiter, "live": live}
    return out


def _preset(harness: str) -> str:
    if harness == "claude":
        posture = (f'model = "{CLAUDE_MODEL}"\n'
                   'permission_mode = "bypassPermissions"\n')
    else:
        posture = ('sandbox = "danger-full-access"\n'
                   'trust_cwd = true\n')
    return (f"[project.{JOB}]\n"
            f'harness = "{harness}"\n'
            f'identity = "{IDENTITY}"\n'
            f'scope = "{SCOPE}"\n'
            f"{posture}\n"
            f"[rotation.{JOB}]\n"
            f'harness = "{harness}"\n'
            f'preset = "project.{JOB}"\n'
            "off_posture = true\n"
            "max_running = 1\n"
            'target = "headless"\n'
            f"wall_clock_s = {PROBE_S}\n")


def _needs_hosted(harness: str, env: dict[str, str]) -> None:
    needs(harness)
    if harness == "opencode":
        assert catalog.traits(harness).turns == "none"
        pytest.skip("the launcher does not yet reach turns' OpenCode host")
    turns = first.turns_api(quiet=True)
    if turns is None:
        pytest.skip("needs turns")
    api_ = presets.comms_api()
    if api_ is None or harness not in presets.comms_headless(api_):
        pytest.skip(f"needs comms' headless {harness} wrapper")
    if harness == "claude":
        host = shutil.which("moxi-turns-claude-host", path=str(Path(sys.executable).parent))
        if host is None:
            pytest.skip("needs turns' Claude host")
    elif compose.host_script() is None:
        pytest.skip("needs turns' Codex host")
    reading = signin.read(harness, env)
    if reading.state not in (signin.SIGNED_IN, signin.SIGNED_IN_KEYCHAIN):
        pytest.skip(f"{harness} is not signed in here: {reading.state} ({reading.why})")


@pytest.fixture
def private_comms():
    api_ = presets.comms_api()
    if api_ is None:
        pytest.skip("needs comms")
    script = Path(sys.executable).with_name("moxi-comms-daemon")
    if not script.is_file():
        pytest.skip("needs moxi-comms-daemon beside this Python")
    socket = Path(api_.daemon_socket())
    log = targets.runs_dir() / "private-comms.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("wb") as log_fh:
        daemon = subprocess.Popen([str(script)], env=dict(os.environ),
                                  stdin=subprocess.DEVNULL, stdout=log_fh,
                                  stderr=subprocess.STDOUT)
        try:
            wait_for(socket.exists, timeout=30,
                     what=lambda: f"private comms daemon at {socket}; log: {_read(log)}")
            yield daemon
        finally:
            if daemon.poll() is None:
                line = proc.cmdline(daemon.pid)
                assert line and any("moxi-comms-daemon" in arg for arg in line), line
                daemon.terminate()
                try:
                    daemon.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    line = proc.cmdline(daemon.pid)
                    assert line and any("moxi-comms-daemon" in arg for arg in line), line
                    daemon.kill()
                    daemon.wait(timeout=15)


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode"])
def test_a_private_queue_wrap_reaches_a_headless_run_after_its_sleep(
        harness, live_env, work, private_comms, monkeypatch):
    _needs_hosted(harness, live_env)
    monkeypatch.setattr(config, "apply_units", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(targets, "_under_waiter", REAL_UNDER_WAITER)
    presets_file = presets.path()
    presets_file.parent.mkdir(parents=True, exist_ok=True)
    presets_file.write_text(_preset(harness), encoding="utf-8")
    config.set_value("launcher", "queue.enabled", value=True, by="launcher live test")
    config.set_value("launcher", "queue.on_switch_off", "wrap", by="launcher live test")

    reaped = []

    def reap():
        ended = REAL_REAP()
        reaped.extend(ended)
        return ended

    monkeypatch.setattr(proc, "reap", reap)
    before_scopes = _scope_waiters()
    token = f"moxi-queue-wrap-{uuid.uuid4().hex}"
    code = wait_code(RUN_S, token)
    command = wait_command(RUN_S, token)
    brief_text = (f"Run the shell command `{command}` in one tool call. After it finishes, "
                  "run the shell command `true` in a second tool call. Then reply with "
                  "only `done`.")
    brief = work / "brief.md"
    brief.write_text(brief_text + "\n", encoding="utf-8")
    queue.add(queue.Asked(brief_file=str(brief), cwd=str(work), caller_cwd=str(work),
                          harness=harness, job_id=JOB, notify="probe-owner",
                          wall_clock_s=PROBE_S), env=live_env, comms=None, rounds=None)
    turns = first.turns_api(quiet=True)
    assert turns is not None
    request_id = ""
    try:
        launched = tick.tick(env=live_env, room_api=None, teller=None, rounds_api=None,
                             check_api=None)
        launched_job = _job()
        failed_request = str(launched_job.request_id or "")
        failed_row = _row(failed_request) if failed_request else None
        failed_log = (_read(targets.run_log(failed_request, live_env))
                      if failed_request else "")
        assert launched.data["launched"], json.dumps({
            "lines": launched.lines, "data": launched.data,
            "job": launched_job.as_json(),
            "row": failed_row.as_json() if failed_row is not None else None,
            "run_log": failed_log[-8000:]}, default=str, sort_keys=True)
        job = launched_job
        request_id = str(job.request_id)
        row = wait_for(lambda: _row(request_id), timeout=30,
                       what=f"launch row {request_id}")
        log_path = targets.run_log(request_id, live_env)

        _wait_process(harness, request_id, live_env, code, token, turns, timeout_s=180)

        def session_and_transcript():
            current = _row(request_id)
            sid = (current.newest_session_id or current.session_id) if current else None
            path = _transcript(harness, sid, live_env) if sid else None
            return (sid, path) if sid and path is not None else None

        session_id, transcript = wait_for(
            session_and_transcript, timeout=30, interval=0.5,
            what=lambda: f"the wait's transcript; run log: {_read(log_path)[-4000:]}")
        lifecycle_before = {line["command_uuid"] for line in _lifecycle(_read(log_path))}
        config.set_value("launcher", "queue.enabled", value=False, by="launcher live test")

        first_wrap = wait_for(
            lambda: (rows := _wraps(job.seq)) and rows[0], timeout=75, interval=0.5,
            what=lambda: f"the first wrap event; run log: {_read(log_path)[-4000:]}")
        assert first_wrap["outcome"] in ("unconfirmed", "started"), first_wrap
        current = _row(request_id)
        ref = str(first_wrap.get("ref") or f"queue-wrap:{request_id}")
        follow_session = str(first_wrap.get("session_id")
                             or (current.newest_session_id or current.session_id))
        after_initial_wait = _wait_ref(turns, ref, follow_session)
        if first_wrap["outcome"] == "unconfirmed":
            assert after_initial_wait["kind"] == "pending", after_initial_wait
            wraps = wait_for(
                lambda: _two_wraps(job.seq),
                timeout=RUN_S + 90, interval=0.5,
                what=lambda: _late_wrap_failure(job.seq, request_id, log_path))
            assert [row["outcome"] for row in wraps[:2]] == ["unconfirmed", "started"], wraps
        else:
            assert after_initial_wait["kind"] == "started", after_initial_wait
            wraps = [first_wrap]
        after_start = _wait_ref(turns, ref, follow_session)
        assert after_start["kind"] == "started", after_start

        steer_text = wrapup.STEER.split(" ({why})", 1)[0]
        transcript_text = wait_for(
            lambda: (text if steer_text in (text := _read(transcript)) else None),
            timeout=60, interval=0.5,
            what=lambda: f"the steer in {transcript}; saw {_read(transcript)[-5000:]}")
        wait_for(
            lambda: (_has_tool_command(harness, session_id, live_env, "true")
                     or _ended(request_id)),
            timeout=RUN_S + 90, interval=0.5,
            what=lambda: f"the second tool or launch end; transcript: "
                        f"{_read(transcript)[-5000:]}")
        second_tool_ran = _has_tool_command(harness, session_id, live_env, "true")

        if harness == "claude":
            late = wait_for(
                lambda: (rows if any(line.get("state") == "started" for line in rows)
                         else None)
                if (rows := [line for line in _lifecycle(_read(log_path))
                             if line["command_uuid"] not in lifecycle_before]) else None,
                timeout=60, interval=0.5,
                what=lambda: f"the steer lifecycle; run log: {_read(log_path)[-5000:]}")
            steer_ids = sorted({line["command_uuid"] for line in late})
        else:
            late = []
            steer_ids = [str(after_start["delivery"])]
        log_text = _read(log_path)
        if harness == "claude":
            assert all(uuid.UUID(value) for value in steer_ids)
        else:
            assert all(steer_ids)
        hosts = _host_lines(log_text)
        if harness == "claude":
            assert any("run 1 started" in line for line in hosts), hosts
        else:
            assert any("hosting Codex thread" in line for line in hosts), hosts

        state_after_delivery = _job().state
        ended_by_probe = second_tool_ran
        if ended_by_probe:
            queue.remove(JOB, end=True, env=live_env)
        ended = wait_for(lambda: _ended(request_id),
                         timeout=90, interval=0.5,
                         what=lambda: f"launch {request_id} to end; log: {log_text[-4000:]}")
        assert ended

        def settled_job():
            tick.tick(env=live_env, room_api=None, teller=None, rounds_api=None,
                      check_api=None)
            current = _job()
            return current if current.state not in ("launching", "running") else None

        final = wait_for(settled_job, timeout=30, interval=0.2,
                         what=lambda: f"queue settlement; job={_job().as_json()!r}")
        assert final.state in ("continuing", "done", "removed"), final.as_json()
        if final.state == "continuing":
            assert final.reason == "left", final.as_json()

        reaped_names = [item.unit for item in reaped]
        wrongly_reaped = [name for name in reaped_names
                          if before_scopes.get(name, {}).get("live")]
        assert not wrongly_reaped, {"before": before_scopes, "reaped": reaped_names}
        evidence = {
            "harness": harness,
            "request": request_id,
            "session": session_id,
            "wraps": wraps[:2],
            "delivery_after_30_s": after_initial_wait,
            "delivery_after_start": after_start,
            "steer_ids": steer_ids,
            "lifecycle": [line for line in late
                          if line["command_uuid"] in steer_ids],
            "host_lines": [line for line in hosts
                           if "run " in line or "steer " in line
                           or "hosting Codex thread" in line],
            "transcript": str(transcript),
            "transcript_evidence": _transcript_evidence(harness, session_id, live_env),
            "second_tool_ran": second_tool_ran,
            "state_after_delivery": state_after_delivery,
            "ended_by_probe": ended_by_probe,
            "job_state": final.state,
            "scopes_before": before_scopes,
            "scopes_reaped": reaped_names,
        }
        print("QUEUE_WRAP_PROBE " + json.dumps(evidence, sort_keys=True))
    finally:
        if request_id and not _job().ended:
            with contextlib.suppress(Exception):
                queue.remove(JOB, end=True, env=live_env)
