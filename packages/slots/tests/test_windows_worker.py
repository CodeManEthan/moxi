"""Unit tests for the native Windows run worker, watcher return-home rule, respawn after
worker death, detached jobs, screen answers and client use."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from moxi import config, ipc, proc
from moxi_slots import (answer, places, registry, runs, support, watcher, wezterm, worker)
from moxi_slots.errors import PaneCapError, Refused, TmuxError, TryAgain
from moxi_slots.model import ENDED, FAILED, STARTED, UNCONFIRMED, Last, RunEnd
from moxi_slots.panes import ServerNow
from moxi_slots.registry import BackendRow, JobRecord, ProcRef, Registry, Row as SlotRow
from slots_kit import record, wait_for


def _start_async_thread(coro_factory):
    """Run an asyncio coroutine in a background daemon thread; return `(thread, stop_fn, errors)`."""
    ready = threading.Event()
    holder: list[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = []
    errors: list[BaseException] = []

    def target():
        async def runner():
            stop = asyncio.Event()
            holder.append((asyncio.get_running_loop(), stop))
            ready.set()
            return await coro_factory(stop)

        try:
            asyncio.run(runner())
        except BaseException as exc:
            errors.append(exc)

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    assert ready.wait(5.0)

    def stop_fn():
        loop, stop = holder[0]
        try:
            loop.call_soon_threadsafe(stop.set)
        except RuntimeError:
            pass
        thread.join(timeout=5.0)

    return thread, stop_fn, errors


def _wait_ipc(endpoint: str, timeout_s: float = 5.0) -> None:
    addr = ipc.address(places.MODULE, endpoint)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with ipc.connect(addr, timeout_s=0.3) as client:
                client.call("ping", {}, timeout_s=0.3)
                return
        except (ipc.IpcError, OSError):
            time.sleep(0.03)
    raise AssertionError(f"IPC endpoint {endpoint} did not answer within {timeout_s} s")


# -- batch rule and command lookup -------------------------------------------------------

@pytest.mark.parametrize("special", sorted(worker.BATCH_ARGV_SPECIAL))
@pytest.mark.parametrize("ext", [".cmd", ".bat", ".CMD", ".BAT"])
def test_batch_rule_refuses_every_special_char_on_batch_files(special, ext):
    ok, why = worker.check_batch_argv(rf"C:\tools\run{ext}", ["run", f"a{special}b"])
    assert not ok
    assert "batch file" in why


@pytest.mark.parametrize("ext", [".cmd", ".bat"])
def test_batch_rule_allows_safe_arguments(ext):
    ok, _ = worker.check_batch_argv(
        rf"C:\tools\run{ext}",
        ["run", "hello world", "café-日本語", "trailing\\"],
    )
    assert ok


def test_batch_rule_allows_all_characters_for_exe():
    ok, _ = worker.check_batch_argv(
        r"C:\tools\app.exe",
        ["app.exe", 'a "quoted" b\\', "x%PATH%&echo hi|cat>out^(1)!\n"],
    )
    assert ok


def test_resolve_command_joins_relative_path_to_launch_cwd_and_searches_path_only(tmp_path,
                                                                                  monkeypatch):
    worker_dir = tmp_path / "worker_cwd"
    launch_dir = tmp_path / "launch_cwd"
    path_dir = tmp_path / "path_bin"
    (launch_dir / "sub").mkdir(parents=True)
    worker_dir.mkdir()
    path_dir.mkdir()

    rel_tool = launch_dir / "sub" / "mytool.cmd"
    rel_tool.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
    rel_tool.chmod(0o755)

    # A bare executable sitting ONLY in launch_cwd or worker_cwd must NOT be found.
    cwd_only = launch_dir / "bareonly.cmd"
    cwd_only.write_text("#!/bin/sh\n", encoding="utf-8")
    cwd_only.chmod(0o755)
    worker_only = worker_dir / "bareonly.cmd"
    worker_only.write_text("#!/bin/sh\n", encoding="utf-8")
    worker_only.chmod(0o755)

    path_tool = path_dir / "onpath.cmd"
    path_tool.write_text("#!/bin/sh\n", encoding="utf-8")
    path_tool.chmod(0o755)

    monkeypatch.chdir(worker_dir)
    launch_env = {"PATH": str(path_dir)}

    assert worker.resolve_command("sub/mytool.cmd", str(launch_dir), launch_env) == str(rel_tool)
    assert worker.resolve_command("bareonly.cmd", str(launch_dir), launch_env) is None
    assert worker.resolve_command("onpath.cmd", str(launch_dir), launch_env) == str(path_tool)


# -- return-home rule in watcher (all 7 points & retry/timeout behavior) -----------------

def test_watcher_return_home_once_only_settling_and_decoupled_writes(fence):
    alive: dict[int, bool] = {101: True, 201: True}
    moves: list[tuple[int, str]] = []
    writes: list[tuple[int, str]] = []
    failures: list[tuple[int, str, str, str]] = []

    state = watcher.WatcherState(
        mux_proc=None, mux_pid=50, mux_started=100.0, server_id="b:50@100000",
        alive_fn=lambda ref: ref is not None and alive.get(ref.pid, False),
        move_home_fn=lambda s, tok: (moves.append((s, tok)) or (True, None)),
        write_untrusted_fn=lambda s, tok: (writes.append((s, tok)) or True),
        log_failure_fn=lambda s, tok, kind, err: failures.append((s, tok, kind, err)),
    )

    async def scenario():
        # 1. Worker + run 1 + child 201 registered; child exits -> moves home ONCE.
        await state.handle(None, "register_worker",
                           {"slot": 1, "endpoint": "ep1", "pane_id": "10",
                            "pid": 101, "started": 1.0})
        await state.handle(None, "register_run", {"slot": 1, "token": "tok-1"})
        await state.handle(None, "register_child",
                           {"slot": 1, "token": "tok-1", "pid": 201, "started": 2.0})
        alive[201] = False
        await state.check_processes()
        await state.wait_pending()
        assert moves == [(1, "tok-1")]
        assert writes == []  # child exit; worker still alive writes trusted end

        # 2. Repeated report of the SAME end moves NOBODY.
        ans = await state.handle(None, "report_end", {"slot": 1, "token": "tok-1"})
        assert ans == {"ok": True, "moved": False}
        assert moves == [(1, "tok-1")]

        # 3. Failed lookup / spawn reported directly by worker moves once, repeat moves nobody.
        await state.handle(None, "register_run", {"slot": 1, "token": "tok-2"})
        ans1 = await state.handle(None, "report_end", {"slot": 1, "token": "tok-2"})
        ans2 = await state.handle(None, "report_end", {"slot": 1, "token": "tok-2"})
        assert ans1["moved"] is True and ans2["moved"] is False
        assert moves == [(1, "tok-1"), (1, "tok-2")]

        # 4. Worker death (killed or closed tab, even when its Job also ended its child) ->
        #    untrusted RunEnd write AND one home move.
        alive[203] = True
        await state.handle(None, "register_run", {"slot": 1, "token": "tok-3"})
        await state.handle(None, "register_child",
                           {"slot": 1, "token": "tok-3", "pid": 203, "started": 3.0})
        alive[101] = False
        alive[203] = False
        await state.check_processes()
        await state.wait_pending()
        assert moves == [(1, "tok-1"), (1, "tok-2"), (1, "tok-3")]
        assert writes == [(1, "tok-3")]

        # 5. Point 6: register_run settles previous dead run BEFORE accepting next token.
        alive[102] = True
        alive[202] = True
        await state.handle(None, "register_worker",
                           {"slot": 2, "endpoint": "ep2", "pane_id": "20",
                            "pid": 102, "started": 1.0})
        await state.handle(None, "register_run", {"slot": 2, "token": "s2-old"})
        await state.handle(None, "register_child",
                           {"slot": 2, "token": "s2-old", "pid": 202, "started": 2.0})
        alive[202] = False
        # Without running check_processes first, register_run for s2-new must settle s2-old!
        await state.handle(None, "register_run", {"slot": 2, "token": "s2-new"})
        assert (2, "s2-old") in moves
        assert state.slot_watch(2).current_token == "s2-new"
        # A late report of s2-old now moves nobody off s2-new.
        ans_late = await state.handle(None, "report_end", {"slot": 2, "token": "s2-old"})
        assert ans_late["moved"] is False

    asyncio.run(scenario())
    assert failures == []


def test_watcher_decouples_end_write_and_move_failures(fence):
    moves: list[int] = []
    writes: list[int] = []
    failures: list[tuple[int, str, str, str]] = []

    def failing_write(slot: int, tok: str) -> bool:
        writes.append(slot)
        raise RuntimeError("lock busy")

    def failing_move(slot: int, tok: str) -> tuple[bool, str | None]:
        moves.append(slot)
        return False, "activate-pane timed out"

    state = watcher.WatcherState(
        mux_proc=None, mux_pid=50, mux_started=100.0, server_id="b:50@100000",
        alive_fn=lambda ref: False,
        move_home_fn=failing_move,
        write_untrusted_fn=failing_write,
        log_failure_fn=lambda s, tok, kind, err: failures.append((s, tok, kind, err)),
    )

    async def scenario():
        await state.handle(None, "register_worker",
                           {"slot": 1, "endpoint": "ep1", "pane_id": "10",
                            "pid": 101, "started": 1.0})
        await state.handle(None, "register_run", {"slot": 1, "token": "tok-f"})
        await state.check_processes()
        await state.wait_pending()

    asyncio.run(scenario())
    # Failing write did NOT stop move; failing move did NOT stop write; both logged.
    assert writes == [1]
    assert moves == [1]
    assert {f[2] for f in failures} == {"write", "move"}


def test_move_home_once_retries_within_bound_and_handles_missing_home(fence, monkeypatch):
    calls: list[tuple[str, ...]] = []
    attempts = {"n": 0}
    panes_json = json.dumps([
        {"window_id": 1, "tab_id": 1, "pane_id": 11, "workspace": "moxi-slot-1",
         "tab_title": wezterm.HOME_TITLE, "title": "cmd.exe", "size": {"cols": 80, "rows": 24}},
    ])

    def fake_cli(*args, timeout_s=5.0, check=True, **kw):
        calls.append(args)
        if args[0] == "list":
            return wezterm.CliResult(args, 0, panes_json, "")
        if args[0] == "activate-pane":
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise TryAgain("stalled GUI")
            return wezterm.CliResult(args, 0, "", "")
        return wezterm.CliResult(args, 0, "", "")

    monkeypatch.setattr(wezterm, "cli", fake_cli)
    # With no recorded home pane, a tab titled like the home tab takes no move.
    ok, err = watcher.move_home_once(1, sleep=lambda _s: None)
    assert ok and err is None and attempts["n"] == 0
    registry.write(Registry(rows={1: SlotRow(created=1.0, backend=BackendRow(
        kind="wezterm", server="b:1@1", home_pane_id="11"))}))
    ok, err = watcher.move_home_once(1, sleep=lambda _s: None)
    assert ok and err is None
    assert attempts["n"] == 3

    # When all 3 attempts fail, returns (False, error) and stops at 3 tries.
    attempts["n"] = 0

    def always_timeout(*args, timeout_s=5.0, check=True, **kw):
        if args[0] == "list":
            return wezterm.CliResult(args, 0, panes_json, "")
        attempts["n"] += 1
        raise TryAgain("timed out")

    monkeypatch.setattr(wezterm, "cli", always_timeout)
    ok, err = watcher.move_home_once(1, sleep=lambda _s: None)
    assert not ok and "timed out" in (err or "")
    assert attempts["n"] == 3

    # When home tab is gone, returns (True, None) without calling activate-pane.
    no_home_json = json.dumps([
        {"window_id": 1, "tab_id": 2, "pane_id": 22, "workspace": "moxi-slot-1",
         "tab_title": "run", "title": "python", "size": {"cols": 80, "rows": 24}},
    ])
    act_calls: list[tuple[str, ...]] = []

    def no_home_cli(*args, timeout_s=5.0, check=True, **kw):
        if args[0] == "list":
            return wezterm.CliResult(args, 0, no_home_json, "")
        act_calls.append(args)
        return wezterm.CliResult(args, 0, "", "")

    monkeypatch.setattr(wezterm, "cli", no_home_cli)
    ok, err = watcher.move_home_once(1, sleep=lambda _s: None)
    assert ok and err is None and act_calls == []


# -- RunWorker over real core IPC --------------------------------------------------------

def test_run_worker_auth_exact_argv_env_terminal_names_and_trusted_end(fence, tmp_path):
    places.runtime_dir(create=True)
    sid = "b1:500@100000"
    endpoint = "run-1-test"
    watcher_events: list[tuple[str, dict]] = []
    events_lock = threading.Lock()

    def fake_watcher(method: str, params: dict[str, object]) -> dict:
        with events_lock:
            watcher_events.append((method, dict(params)))
        return {"ok": True}

    def seen() -> list[tuple[str, dict]]:
        """A copy of the watcher calls so far; the worker makes them from its own threads."""
        with events_lock:
            return list(watcher_events)

    def forget() -> None:
        with events_lock:
            watcher_events.clear()

    pane_env = {"TERM": "xterm-pane", "WEZTERM_PANE": "77",
                "WEZTERM_UNIX_SOCKET": "/pane/wez.sock", "PANE_ONLY": "must-not-leak"}
    rw = worker.RunWorker(
        endpoint=endpoint, server_id=sid, slot=1, pane_id="77",
        pane_env=pane_env, watcher_call_fn=fake_watcher,
    )
    _t, stop_worker, errors = _start_async_thread(lambda ev: rw.serve(stop_event=ev))
    try:
        _wait_ipc(endpoint)
        # The worker registers on a thread of its own once its endpoint is up, so the
        # endpoint can answer before the registration reaches the watcher.
        wait_for(lambda: any(m == "register_worker" for m, _ in seen()),
                 what="the worker to register with the watcher")
        assert any(m == "register_worker" and p["slot"] == 1 for m, p in seen())

        # Write registry row with tok-good.
        reg = Registry(rows={
            1: SlotRow(
                created=10.0,
                last=Last(at=10.0, label="work", run="tok-good", server=sid, status_trusted=True),
                backend=BackendRow(kind="wezterm", server=sid, window_id="1",
                                   home_tab_id="1", home_pane_id="1",
                                   run_tab_id="2", run_pane_id="77",
                                   worker_endpoint=endpoint, worker_token="tok-good"),
            ),
        })
        registry.write(reg)

        addr = ipc.address(places.MODULE, endpoint)
        # Wrong token is rejected.
        with ipc.connect(addr, timeout_s=2.0) as client:
            with pytest.raises(ipc.RpcError):
                client.call("launch", {
                    "slot": 1, "server": sid, "token": "tok-wrong",
                    "argv": [sys.executable, "-c", "pass"],
                    "env": {"PATH": os.environ.get("PATH", "")},
                    "cwd": str(tmp_path),
                }, timeout_s=2.0)

        # Batch-argv refusal registers NOTHING with the watcher.
        batch = tmp_path / "bad.cmd"
        batch.write_text("#!/bin/sh\n", encoding="utf-8")
        batch.chmod(0o755)
        forget()
        with ipc.connect(addr, timeout_s=2.0) as client:
            ans = client.call("launch", {
                "slot": 1, "server": sid, "token": "tok-good",
                "argv": [str(batch), "hello & calc"],
                "env": {"PATH": str(tmp_path)},
                "cwd": str(tmp_path),
            }, timeout_s=2.0)
        assert ans["status"] == "refused" and ans["reason"] == "batch-argv"
        assert seen() == []

        # Missing command registers run, answers failed, writes end and reports end.
        with ipc.connect(addr, timeout_s=2.0) as client:
            ans = client.call("launch", {
                "slot": 1, "server": sid, "token": "tok-good",
                "argv": ["no-such-binary-xyz"],
                "env": {"PATH": str(tmp_path)},
                "cwd": str(tmp_path),
            }, timeout_s=2.0)
        assert ans["status"] == "failed" and "no-such-binary-xyz" in ans["line"]
        assert [m for m, _ in seen()] == ["register_run", "report_end"]

        # Exact argv (quotes, trailing backslash, %, &, spaces, non-ASCII), cwd & env.
        out_file = tmp_path / "captured.json"
        launch_cwd = tmp_path / "dir with space café"
        launch_cwd.mkdir()
        weird_args = ['a "b" c\\', "%VAR%&echo|1", "spaces and 日本語"]
        script_code = (
            "import json, os, sys; "
            f"open({str(out_file)!r}, 'w', encoding='utf-8').write("
            "json.dumps({'argv': sys.argv[1:], 'cwd': os.getcwd(), "
            "'env': dict(os.environ)})); sys.exit(7)"
        )
        reg.rows[1].last = Last(at=11.0, label="work2", run="tok-real",
                                server=sid, status_trusted=True)
        registry.write(reg)
        forget()

        with ipc.connect(addr, timeout_s=2.0) as client:
            ans = client.call("launch", {
                "slot": 1, "server": sid, "token": "tok-real",
                "argv": [sys.executable, "-c", script_code, *weird_args],
                "env": {
                    "PATH": os.environ.get("PATH", ""),
                    "SENTINEL": "keep-this",
                    "TERM": "wrong-term",
                    "WEZTERM_PANE": "999",
                    "WEZTERM_CONFIG_FILE": "/wrong/cfg.lua",
                    "WT_SESSION": "wrong-wt",
                },
                "cwd": str(launch_cwd),
            }, timeout_s=5.0)
        assert ans["status"] == "started" and isinstance(ans["pid"], int)

        # Wait for the child to exit and report its trusted exit code 7.
        wait_for(lambda: any(m == "report_end" for m, _ in seen()),
                 what="the worker to report the child's end")
        assert any(m == "report_end" and p["status"] == 7 for m, p in seen())

        captured = json.loads(out_file.read_text(encoding="utf-8"))
        assert captured["argv"] == weird_args
        assert captured["cwd"] == str(launch_cwd)
        cenv = captured["env"]
        assert cenv["SENTINEL"] == "keep-this"
        assert cenv["TERM"] == "xterm-pane"
        assert cenv["WEZTERM_PANE"] == "77"
        assert cenv["WEZTERM_UNIX_SOCKET"] == "/pane/wez.sock"
        assert "WEZTERM_CONFIG_FILE" not in cenv
        assert "WT_SESSION" not in cenv
        assert "PANE_ONLY" not in cenv

        # Trusted RunEnd was written with exit status 7 and signal None.
        reg_after = registry.read()
        assert reg_after.rows[1].last is not None
        assert reg_after.rows[1].last.ended is not None
        assert reg_after.rows[1].last.ended.status == 7
        assert reg_after.rows[1].last.ended.signal is None
    finally:
        stop_worker()
    assert errors == []


# -- respawn after worker death returns a new pane id ------------------------------------

def test_respawn_after_worker_death_makes_new_tab_kills_old_after_launch_and_returns_new_pane(
        fence, tmp_path, monkeypatch):
    sid = "b1:700@100000"
    be = wezterm.WezTermBackend()
    monkeypatch.setattr(support, "system", lambda *a: support.WINDOWS)
    monkeypatch.setattr(wezterm, "live_server",
                        lambda timeout_s=2.0: ServerNow(700, 100.0, sid))
    monkeypatch.setattr(watcher, "ensure", lambda wait_s=5.0: 700)
    monkeypatch.setattr(worker, "_worker_script", lambda: "moxi-slots-run")

    # Slot 1 has an ENDED run whose old worker (pid 999999) is dead, held on pane "20".
    reg = Registry(rows={
        1: SlotRow(
            created=10.0,
            last=Last(at=10.0, label="old", run="tok-old", server=sid,
                      ended=RunEnd(at=15.0, status=None, signal=None)),
            backend=BackendRow(
                kind="wezterm", server=sid, window_id="1",
                home_tab_id="1", home_pane_id="10",
                run_tab_id="2", run_pane_id="20",
                worker_endpoint="run-1-dead", worker_token="tok-old",
                worker_proc=ProcRef(999999, 1.0),
            ),
        ),
    })
    registry.write(reg)

    events: list[str] = []
    spawns: list[tuple[str, ...]] = []
    panes_state = [
        {"window_id": 1, "tab_id": 1, "pane_id": 10, "workspace": "moxi-slot-1",
         "tab_title": wezterm.HOME_TITLE, "title": "cmd.exe", "size": {"cols": 80, "rows": 24}},
        {"window_id": 1, "tab_id": 2, "pane_id": 20, "workspace": "moxi-slot-1",
         "tab_title": "old", "title": "moxi-slots-run", "size": {"cols": 80, "rows": 24}},
    ]

    def fake_cli(*args, timeout_s=5.0, check=True, **kw):
        if args[0] == "list":
            return wezterm.CliResult(args, 0, json.dumps(panes_state), "")
        if args[0] == "list-clients":
            return wezterm.CliResult(args, 0, "[]", "")
        if args[0] == "spawn":
            events.append("spawn-worker")
            spawns.append(args)
            panes_state.append({
                "window_id": 1, "tab_id": 3, "pane_id": 30, "workspace": "moxi-slot-1",
                "tab_title": "", "title": "moxi-slots-run", "size": {"cols": 80, "rows": 24},
            })
            return wezterm.CliResult(args, 0, "30\n", "")
        if args[0] == "kill-pane":
            events.append(f"kill-pane:{args[2]}")
            return wezterm.CliResult(args, 0, "", "")
        return wezterm.CliResult(args, 0, "", "")

    def fake_watcher(method: str, params: dict[str, object], *, timeout_s: float = 5.0):
        if method == "wait_worker":
            events.append("wait-worker")
            return {"ready": True, "pid": 888, "started": 200.0, "pane_id": "30"}
        return {"ok": True}

    def fake_worker_call(endpoint: str, method: str, params: dict[str, object], *,
                         timeout_s: float = 5.0):
        if method == "launch":
            events.append(f"launch:{endpoint}")
            return {"status": "started", "pid": 999, "started": 201.0, "line": "exec"}
        return {"ok": True}

    monkeypatch.setattr(wezterm, "cli", fake_cli)
    monkeypatch.setattr(worker, "_watcher_call", fake_watcher)
    monkeypatch.setattr(worker, "_worker_call", fake_worker_call)
    monkeypatch.setattr(worker, "_proc_alive", lambda ref: False)

    placed = be.respawn_run(1, [sys.executable, "-c", "pass"],
                            env={"PATH": ""}, cwd=str(tmp_path), label="newrun",
                            meta=None, hold=None, status_trusted=True)
    assert placed.pane_id == "30"
    assert placed.pane_id != "20"
    assert placed.exec == STARTED
    # The new run tab is spawned beside the home pane, and the launch is sent only once
    # its worker is ready.
    assert len(spawns) == 1 and spawns[0][:3] == ("spawn", "--pane-id", "10")
    launch_idx = next(i for i, e in enumerate(events) if e.startswith("launch:"))
    assert events.index("spawn-worker") < events.index("wait-worker") < launch_idx
    # Old held pane 20 was removed ONLY AFTER launch succeeded.
    kill_idx = events.index("kill-pane:20")
    assert kill_idx > launch_idx
    row_after = registry.read().rows[1]
    assert row_after.backend is not None
    assert row_after.backend.run_pane_id == "30"
    assert row_after.backend.child_proc == ProcRef(999, 201.0)


# -- jobs: one-shot job worker, held cleanup, old-server drop ----------------------------

def test_job_worker_lifecycle_and_held_job_cleanup(fence, tmp_path, monkeypatch):
    places.runtime_dir(create=True)
    sid = "b1:800@100000"
    killed_panes: list[str] = []

    endpoint = "job-test-ep"
    token = "jtok-1"
    jw = worker.RunWorker(
        endpoint=endpoint, server_id=sid, job_name="build", pane_id="44",
        pane_env={"TERM": "xterm-job"},
        kill_pane_fn=lambda pid: killed_panes.append(pid),
    )
    _t, stop_jw, errors = _start_async_thread(lambda ev: jw.serve(stop_event=ev))
    try:
        _wait_ipc(endpoint)
        reg = Registry(jobs={
            "build": JobRecord(kind="wezterm", server=sid, window_id="9", tab_id="9",
                               pane_id="44", worker_endpoint=endpoint, worker_token=token),
        })
        registry.write(reg)
        addr = ipc.address(places.MODULE, endpoint)
        with ipc.connect(addr, timeout_s=2.0) as client:
            ans = client.call("launch", {
                "job": "build", "server": sid, "token": token,
                "argv": [sys.executable, "-c", "import time; time.sleep(0.05)"],
                "env": {"PATH": os.environ.get("PATH", "")},
                "cwd": str(tmp_path),
            }, timeout_s=5.0)
        assert ans["status"] == "started"

        # Wait for the one-shot job worker to remove its record and kill its own tab.
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if "build" not in registry.read().jobs and "44" in killed_panes:
                break
            time.sleep(0.03)
        assert "build" not in registry.read().jobs
        assert killed_panes == ["44"]
    finally:
        stop_jw()
    assert errors == []

    # Held job (dead worker) and old-server job are cleaned up by list_jobs().
    monkeypatch.setattr(wezterm, "live_server",
                        lambda timeout_s=2.0: ServerNow(800, 100.0, sid))
    cleaned_kills: list[str] = []
    panes_json = json.dumps([
        {"window_id": 9, "tab_id": 12, "pane_id": 55, "workspace": wezterm.JOBS_WORKSPACE,
         "tab_title": "held-job", "title": "moxi-slots-run", "size": {"cols": 80, "rows": 24}},
    ])

    def fake_cli(*args, timeout_s=5.0, check=True, **kw):
        if args[0] == "list":
            return wezterm.CliResult(args, 0, panes_json, "")
        if args[0] == "kill-pane":
            cleaned_kills.append(args[2])
            return wezterm.CliResult(args, 0, "", "")
        return wezterm.CliResult(args, 0, "", "")

    monkeypatch.setattr(wezterm, "cli", fake_cli)
    my_ident = proc.identity(os.getpid())
    assert my_ident is not None
    live_ref = ProcRef(my_ident.pid, my_ident.started)
    registry.write(Registry(jobs={
        "old-srv": JobRecord(kind="wezterm", server="old:1@1", tab_id="1", pane_id="1"),
        "held-job": JobRecord(kind="wezterm", server=sid, tab_id="12", pane_id="55",
                              worker_proc=ProcRef(999999, 1.0)),
        "live-job": JobRecord(kind="wezterm", server=sid, tab_id="13", pane_id="56",
                              worker_proc=live_ref, child_proc=live_ref),
    }))
    listed = worker.list_jobs()
    assert [j.name for j in listed] == ["live-job"]
    assert listed[0].pane_pid == live_ref.pid
    assert cleaned_kills == ["55"]
    remaining = registry.read().jobs
    assert set(remaining) == {"live-job"}


# -- screens, answers, and pane_use ------------------------------------------------------

def test_wezterm_pane_read_send_no_key_when_dead_and_pane_use(fence, monkeypatch):
    sid = "b1:900@100000"
    my_ident = proc.identity(os.getpid())
    assert my_ident is not None
    live_ref = ProcRef(my_ident.pid, my_ident.started)

    reg = Registry(rows={
        1: SlotRow(
            created=10.0,
            last=Last(at=10.0, label="a", run="t1", server=sid),
            backend=BackendRow(kind="wezterm", server=sid, window_id="1",
                               home_tab_id="1", home_pane_id="1",
                               run_tab_id="2", run_pane_id="22",
                               worker_proc=live_ref, child_proc=live_ref),
        ),
    })
    registry.write(reg)

    sent: list[tuple[tuple[str, ...], str | bytes | None]] = []
    panes_json = json.dumps([
        {"window_id": 1, "tab_id": 2, "pane_id": 22, "workspace": "moxi-slot-1",
         "tab_title": "a", "title": "claude", "size": {"cols": 100, "rows": 30}},
    ])
    clients_json = json.dumps([
        {"pid": 1234, "workspace": "", "focused_pane_id": 22,
         "idle_time": {"secs": 3, "nanos": 500_000_000}},
        {"pid": 5678, "workspace": "moxi-slot-1", "focused_pane_id": 1,
         "idle_time": {"secs": 1, "nanos": 0}},
    ])

    def fake_cli(*args, timeout_s=5.0, stdin_data=None, check=True, **kw):
        if args[0] == "list":
            return wezterm.CliResult(args, 0, panes_json, "")
        if args[0] == "list-clients":
            return wezterm.CliResult(args, 0, clients_json, "")
        if args[0] == "get-text":
            return wezterm.CliResult(args, 0, "hello screen\n", "")
        if args[0] == "send-text":
            sent.append((args, stdin_data))
            return wezterm.CliResult(args, 0, "", "")
        return wezterm.CliResult(args, 0, "", "")

    monkeypatch.setattr(wezterm, "cli", fake_cli)

    pane = worker.WezTermPane(1, "22")
    frame = pane.read()
    assert frame is not None
    assert frame.text == "hello screen\n"
    assert frame.width == 100
    assert frame.dead is False
    assert frame.in_mode is False

    pane.send("Down")
    pane.send("Up")
    pane.send("Enter")
    assert sent == [
        (("send-text", "--pane-id", "22", "--no-paste"), "\x1b[B"),
        (("send-text", "--pane-id", "22", "--no-paste"), "\x1b[A"),
        (("send-text", "--pane-id", "22", "--no-paste"), "\r"),
    ]
    with pytest.raises(ValueError):
        pane.send("Space")

    # Client use reads focused_pane_id idle_time and attached count, no output activity.
    use = worker.pane_use(1, "22", now=1000.0)
    assert use.pane_id == "22"
    assert use.pane_in_mode is False
    assert use.attached == 2
    assert use.client_activity == pytest.approx(996.5)
    assert use.pane_activity is None

    # Once child is dead (ended), read() reports dead=True and send() sends NOTHING.
    reg.rows[1].last = Last(at=10.0, label="a", run="t1", server=sid,
                            ended=RunEnd(at=12.0, status=0, signal=None))
    registry.write(reg)
    sent.clear()
    frame_dead = pane.read()
    assert frame_dead is not None and frame_dead.dead is True
    pane.send("Enter")
    assert sent == []


def test_start_run_batch_argv_rolls_back_and_timeout_is_unconfirmed(fence, tmp_path, monkeypatch):
    sid = "b1:950@100000"
    be = wezterm.WezTermBackend()
    my_ident = proc.identity(os.getpid())
    assert my_ident is not None
    live_ref = ProcRef(my_ident.pid, my_ident.started)

    monkeypatch.setattr(support, "system", lambda *a: support.WINDOWS)
    monkeypatch.setattr(wezterm, "live_server",
                        lambda timeout_s=2.0: ServerNow(950, 100.0, sid))
    monkeypatch.setattr(watcher, "ensure", lambda wait_s=5.0: 950)

    panes_json = json.dumps([
        {"window_id": 1, "tab_id": 1, "pane_id": 10, "workspace": "moxi-slot-1",
         "tab_title": wezterm.HOME_TITLE, "title": "cmd.exe", "size": {"cols": 80, "rows": 24}},
        {"window_id": 1, "tab_id": 2, "pane_id": 20, "workspace": "moxi-slot-1",
         "tab_title": "", "title": "moxi-slots-run", "size": {"cols": 80, "rows": 24}},
    ])

    def fake_cli(*args, timeout_s=5.0, check=True, **kw):
        if args[0] == "list":
            return wezterm.CliResult(args, 0, panes_json, "")
        if args[0] == "list-clients":
            return wezterm.CliResult(args, 0, "[]", "")
        return wezterm.CliResult(args, 0, "", "")

    monkeypatch.setattr(wezterm, "cli", fake_cli)
    monkeypatch.setattr(worker, "_worker_ping",
                        lambda ep, timeout_s=1.0: {"ok": True, "busy": False})

    registry.write(Registry(rows={
        1: SlotRow(
            created=10.0,
            backend=BackendRow(kind="wezterm", server=sid, window_id="1",
                               home_tab_id="1", home_pane_id="10",
                               run_tab_id="2", run_pane_id="20",
                               worker_endpoint="ep-live", worker_proc=live_ref),
        ),
    }))

    # batch-argv refusal leaves the slot FREE (last stays None).
    monkeypatch.setattr(worker, "_worker_call", lambda ep, m, p, timeout_s=5.0: {
        "status": "refused", "reason": "batch-argv", "words": "unsafe batch arg"})
    with pytest.raises(Refused) as raised:
        be.start_run(1, ["bad.cmd", "a&b"], env={"PATH": ""}, cwd=str(tmp_path),
                     label="lbl", meta=None, hold=None, create=False, status_trusted=True)
    assert raised.value.reason == "batch-argv"
    assert registry.read().rows[1].last is None

    # IPC timeout produces UNCONFIRMED verdict.
    def timeout_call(ep, m, p, timeout_s=5.0):
        raise ipc.Timeout("no answer")

    monkeypatch.setattr(worker, "_worker_call", timeout_call)
    placed = be.start_run(1, ["prog.exe"], env={"PATH": ""}, cwd=str(tmp_path),
                          label="lbl", meta=None, hold=None, create=False, status_trusted=True)
    assert placed.exec == UNCONFIRMED
    assert placed.pane_id == "20"
    # The unanswered launch is closed, untrusted, so the worker never starts it later.
    closed = registry.read().rows[1]
    assert closed.last is not None and closed.last.ended is not None
    assert closed.last.status_trusted is False
    assert closed.backend is not None and closed.backend.exec_outcome == UNCONFIRMED

    # wait_ended reads trusted dead_status from the registry.
    reg_now = registry.read()
    tok = "tok-trusted"
    reg_now.rows[1].last = Last(at=time.time(), label="lbl", run=tok, server=sid)
    registry.write(reg_now)
    runs.write_ended(1, tok, 0, None, time.time())
    ended = worker.wait_ended(1, pane_id="20", timeout_s=1.0)
    assert ended.ended is True and ended.dead_status == 0 and ended.gone is False



# -- placing a launch: one slot, one launch ----------------------------------------------

def _one_slot_world(monkeypatch, sid: str, *, worker_proc: ProcRef | None,
                    calls: list[tuple[str, ...]] | None = None) -> wezterm.WezTermBackend:
    """Slot 1 with a home tab (pane 10) and a run tab (pane 20) on server `sid`."""
    monkeypatch.setattr(support, "system", lambda *a: support.WINDOWS)
    monkeypatch.setattr(wezterm, "live_server", lambda timeout_s=2.0: ServerNow(1, 100.0, sid))
    monkeypatch.setattr(wezterm, "read_homes", lambda server_now, pane_ids, shell: {
        pane_id: wezterm.HomeRead(idle=True) for pane_id in pane_ids
    })
    monkeypatch.setattr(watcher, "ensure", lambda wait_s=5.0: 1)
    panes_json = json.dumps([
        {"window_id": 1, "tab_id": 1, "pane_id": 10, "workspace": "moxi-slot-1",
         "tab_title": wezterm.HOME_TITLE, "title": "cmd.exe", "size": {"cols": 80, "rows": 24}},
        {"window_id": 1, "tab_id": 2, "pane_id": 20, "workspace": "moxi-slot-1",
         "tab_title": "", "title": "moxi-slots-run", "size": {"cols": 80, "rows": 24}},
    ])

    def fake_cli(*args, timeout_s=5.0, check=True, **kw):
        if calls is not None:
            calls.append(tuple(args))
        if args[0] == "list":
            return wezterm.CliResult(args, 0, panes_json, "")
        if args[0] == "list-clients":
            return wezterm.CliResult(args, 0, "[]", "")
        return wezterm.CliResult(args, 0, "", "")

    monkeypatch.setattr(wezterm, "cli", fake_cli)
    registry.write(Registry(rows={
        1: SlotRow(
            created=10.0,
            backend=BackendRow(kind="wezterm", server=sid, window_id="1",
                               home_tab_id="1", home_pane_id="10",
                               run_tab_id="2", run_pane_id="20",
                               worker_endpoint="ep-live", worker_proc=worker_proc),
        ),
    }))
    return wezterm.WezTermBackend()


def _live_ref() -> ProcRef:
    ident = proc.identity(os.getpid())
    assert ident is not None
    return ProcRef(ident.pid, ident.started)


@pytest.mark.parametrize(("entry", "new_tab"), [
    ("start_run", True), ("respawn_run", True), ("respawn_run", False),
])
def test_slot_cap_refusal_restores_the_claim_and_removes_only_a_new_tab(
        monkeypatch, tmp_path, entry, new_tab):
    sid = "b1:984@100000"
    calls: list[tuple[str, ...]] = []
    live = _live_ref()
    be = _one_slot_world(monkeypatch, sid, worker_proc=None if new_tab else live, calls=calls)
    reg = registry.read()
    if entry == "respawn_run":
        reg.rows[1].last = Last(at=1.0, label="old", run="tok-old", server=sid,
                                ended=RunEnd(2.0, 0, None))
        registry.write(reg)
    before = registry.read()
    config.set_value("moxi", "memory_cap.required", value=True, by="test")
    endpoint = "ep-new" if new_tab else "ep-live"
    pane_id = "30" if new_tab else "20"
    moved = []

    def move_home(slot, token):
        moved.append((slot, token))
        return True, None

    watch = watcher.WatcherState(mux_proc=None, mux_pid=1, mux_started=100.0,
                                 server_id=sid, move_home_fn=move_home)
    watch.slot_watch(1).worker_endpoint = endpoint

    def watch_call(method, params):
        return asyncio.run(watch.handle(None, method, params))

    def spawn(*args, **kwargs):
        pytest.fail("the required memory limit is missing")

    rw = worker.RunWorker(endpoint=endpoint, server_id=sid, slot=1, pane_id=pane_id,
                          watcher_call_fn=watch_call, spawn_fn=spawn)

    def call(ep, method, params, *, timeout_s):
        assert (ep, method) == (endpoint, "launch")
        assert registry.read().rows[1].backend.run_pane_id == pane_id
        return rw._handle_launch_sync(params)

    monkeypatch.setattr(worker, "_worker_ping", lambda *a, **kw: {"ok": True, "busy": False})
    monkeypatch.setattr(worker, "_spawn_slot_worker",
                        lambda *a: worker._SpawnedWorker("3", "30", "ep-new", live))
    monkeypatch.setattr(worker, "_worker_call", call)

    options = {"create": False} if entry == "start_run" else {}
    with pytest.raises(PaneCapError, match=r"requires a memory cap .* set memory.pane_max_mib"):
        getattr(be, entry)(1, [sys.executable], env={"PATH": ""}, cwd=str(tmp_path),
                           label="new", meta=None, hold=None, status_trusted=True, **options)
    assert [args for args in calls if args[0] == "kill-pane"] == (
        [("kill-pane", "--pane-id", "30")] if new_tab else [])
    assert registry.read() == before
    token = watch.slot_watch(1).current_token
    assert token and token != "tok-old"
    assert moved == [(1, token)]
    assert watch_call("report_end", {"slot": 1, "token": token}) == {"ok": True, "moved": False}
    assert registry.read() == before


def test_concurrent_starts_never_place_two_launches_in_one_slot(fence, tmp_path, monkeypatch):
    sid = "b1:960@100000"
    be = _one_slot_world(monkeypatch, sid, worker_proc=_live_ref())
    monkeypatch.setattr(worker, "_worker_ping",
                        lambda ep, timeout_s=1.0: {"ok": True, "busy": False})
    in_launch = threading.Event()
    release = threading.Event()
    launches: list[str] = []

    def slow_launch(ep, m, p, timeout_s=5.0):
        launches.append(p["token"])
        in_launch.set()
        assert release.wait(5.0)
        return {"status": "started", "pid": os.getpid(), "started": _live_ref().started,
                "line": "exec"}

    monkeypatch.setattr(worker, "_worker_call", slow_launch)
    results: list[object] = []

    def first():
        try:
            results.append(be.start_run(None, ["prog.exe"], env={"PATH": ""},
                                        cwd=str(tmp_path), label="one", meta=None,
                                        hold=None, create=False, status_trusted=True))
        except BaseException as exc:  # noqa: BLE001 -- handed to the test thread
            results.append(exc)

    thread = threading.Thread(target=first, daemon=True)
    thread.start()
    try:
        assert in_launch.wait(5.0)
        # While the first launch is being placed, the slot reads occupied.
        assert be.snapshot(registry.read()).find(1).state == "occupied"
        with pytest.raises(Refused) as raised:
            be.start_run(None, ["prog.exe"], env={"PATH": ""}, cwd=str(tmp_path),
                         label="two", meta=None, hold=None, create=False,
                         status_trusted=True)
        assert raised.value.reason == "no-free-slot"
        with pytest.raises(Refused) as named:
            be.start_run(1, ["prog.exe"], env={"PATH": ""}, cwd=str(tmp_path),
                         label="three", meta=None, hold=None, create=False,
                         status_trusted=True)
        assert named.value.reason == "occupied"
    finally:
        release.set()
        thread.join(5.0)
    assert len(launches) == 1
    assert results and getattr(results[0], "exec", None) == STARTED
    assert registry.read().rows[1].last.run == launches[0]


def test_a_start_whose_worker_waits_for_the_watcher_past_the_plain_bound_still_starts(
        fence, tmp_path, monkeypatch):
    # The worker's wait for the watcher to take the run (which settles the previous run's
    # home move first) runs longer than the plain launch bound, and inside its own bound.
    monkeypatch.setattr(worker, "LAUNCH_BOUND_S", 0.3)
    monkeypatch.setattr(worker, "REGISTER_RUN_S", 3.0)
    places.runtime_dir(create=True)
    sid = "b1:962@100000"
    be = _one_slot_world(monkeypatch, sid, worker_proc=_live_ref())
    registered = threading.Event()

    def watcher_call(method, params):
        if method == "register_run":
            time.sleep(0.8)
            registered.set()
        return {"ok": True}

    rw = worker.RunWorker(endpoint="ep-live", server_id=sid, slot=1, pane_id="20",
                          pane_env={}, watcher_call_fn=watcher_call)
    _t, stop_rw, errors = _start_async_thread(lambda ev: rw.serve(stop_event=ev))
    try:
        _wait_ipc("ep-live")
        # The child outlives the caller's record of it: the module lock is not shared
        # between threads of one process, so its end record waits until then.
        placed = be.start_run(1, [sys.executable, "-c", "import time; time.sleep(1.0)"],
                              env={"PATH": os.environ.get("PATH", "")}, cwd=str(tmp_path),
                              label="next", meta=None, hold=None, create=False,
                              status_trusted=True)
        assert registered.is_set()
        assert placed.exec == STARTED
        row = registry.read().rows[1]
        assert row.backend is not None and row.backend.child_proc is not None
    finally:
        stop_rw()
        for thread in rw._wait_threads:
            thread.join(5.0)
    assert errors == []


def test_reconcile_reads_a_launch_being_placed_as_occupied_until_its_bound():
    sid = "b1:961@100000"
    panes = wezterm.parse_panes(json.dumps([
        {"window_id": 1, "tab_id": 1, "pane_id": 10, "workspace": "moxi-slot-1",
         "tab_title": wezterm.HOME_TITLE, "title": "cmd.exe", "size": {"cols": 80, "rows": 24}},
    ]))

    def listing(at: float, **be_fields) -> str:
        reg = Registry(rows={1: SlotRow(
            created=1.0,
            last=Last(at=at, label="x", run="tok", server=sid),
            backend=BackendRow(kind="wezterm", server=sid, home_pane_id="10",
                               run_pane_id="20", worker_proc=ProcRef(5, 1.0), **be_fields),
        )})
        return wezterm.reconcile(
            reg, panes, [], ServerNow(1, 1.0, sid), now=1000.0, shell="cmd.exe",
            alive_fn=lambda ref: ref is not None,
            home_fn=lambda server_now, pane_ids, shell: {
                pane_id: wezterm.HomeRead(idle=True) for pane_id in pane_ids
            },
        ).find(1).state

    assert listing(990.0) == "occupied"
    assert listing(1000.0 - wezterm.LAUNCH_IN_FLIGHT_S - 1) == "ended"
    assert listing(990.0, exec_outcome=FAILED) == "ended"


def test_worker_starts_no_child_for_a_withdrawn_launch_and_records_its_child(fence, tmp_path):
    places.runtime_dir(create=True)
    sid = "b1:962@100000"
    spawned: list[list[str]] = []

    def fake_spawn(argv, *, lifeline, cwd, env):
        spawned.append(list(argv))
        return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.3)"])

    rw = worker.RunWorker(endpoint="run-1-commit", server_id=sid, slot=1, pane_id="20",
                          pane_env={}, watcher_call_fn=lambda m, p: {"ok": True},
                          spawn_fn=fake_spawn)

    def row(ended: RunEnd | None) -> Registry:
        return Registry(rows={1: SlotRow(
            created=1.0, last=Last(at=1.0, label="x", run="tok", server=sid, ended=ended),
            backend=BackendRow(kind="wezterm", server=sid, run_pane_id="20",
                               worker_token="tok"),
        )})

    payload = {"slot": 1, "server": sid, "token": "tok", "argv": [sys.executable],
               "env": {"PATH": os.environ.get("PATH", "")}, "cwd": str(tmp_path)}
    registry.write(row(RunEnd(2.0, None, None)))
    ans = rw._handle_launch_sync(dict(payload))
    assert ans["status"] == "failed" and "withdrawn" in ans["line"]
    assert spawned == []

    registry.write(row(None))
    ans = rw._handle_launch_sync(dict(payload))
    assert ans["status"] == "started"
    be_after = registry.read().rows[1].backend
    assert be_after is not None and be_after.child_proc is not None
    assert be_after.child_proc.pid == ans["pid"] and be_after.exec_outcome == STARTED
    for thread in rw._wait_threads:
        thread.join(5.0)


def test_unanswered_launch_whose_child_the_worker_recorded_reads_started(
        fence, tmp_path, monkeypatch):
    sid = "b1:963@100000"
    be = _one_slot_world(monkeypatch, sid, worker_proc=_live_ref())
    monkeypatch.setattr(worker, "_worker_ping",
                        lambda ep, timeout_s=1.0: {"ok": True, "busy": False})
    child = _live_ref()

    def recorded_then_lost(ep, m, p, timeout_s=5.0):
        # The worker recorded its child, then its answer was lost.
        reg = registry.read()
        reg.rows[1].backend.child_proc = child
        reg.rows[1].backend.exec_outcome = STARTED
        reg.rows[1].backend.exec_line = "exec"
        registry.write(reg)
        raise ipc.Timeout("no answer")

    monkeypatch.setattr(worker, "_worker_call", recorded_then_lost)
    placed = be.start_run(1, ["prog.exe"], env={"PATH": ""}, cwd=str(tmp_path), label="l",
                          meta=None, hold=None, create=False, status_trusted=True)
    assert placed.exec == STARTED
    assert be.snapshot(registry.read()).find(1).state == "occupied"

    # A lost answer of any other kind (the connection refused or broken) is unconfirmed.
    def broken(ep, m, p, timeout_s=5.0):
        raise ipc.IpcError("the connection broke")

    registry.write(Registry(rows={1: SlotRow(
        created=10.0,
        backend=BackendRow(kind="wezterm", server=sid, home_pane_id="10", run_tab_id="2",
                           run_pane_id="20", worker_endpoint="ep-live",
                           worker_proc=_live_ref()),
    )}))
    monkeypatch.setattr(worker, "_worker_call", broken)
    placed = be.start_run(1, ["prog.exe"], env={"PATH": ""}, cwd=str(tmp_path), label="l",
                          meta=None, hold=None, create=False, status_trusted=True)
    assert placed.exec == UNCONFIRMED
    assert be.snapshot(registry.read()).find(1).state == "ended"


def test_respawn_never_ends_a_worker_that_still_runs_a_child(fence, tmp_path, monkeypatch):
    sid = "b1:964@100000"
    calls: list[tuple[str, ...]] = []
    be = _one_slot_world(monkeypatch, sid, worker_proc=_live_ref(), calls=calls)
    reg = registry.read()
    reg.rows[1].last = Last(at=1.0, label="old", run="tok-old", server=sid,
                            ended=RunEnd(2.0, 0, None))
    registry.write(reg)
    monkeypatch.setattr(worker, "_worker_ping",
                        lambda ep, timeout_s=1.0: {"ok": True, "busy": True})
    monkeypatch.setattr(worker, "_worker_call", lambda *a, **k: pytest.fail("no launch"))
    with pytest.raises(Refused) as raised:
        be.respawn_run(1, ["prog.exe"], env={"PATH": ""}, cwd=str(tmp_path), label="new",
                       meta=None, hold=None, status_trusted=True)
    assert raised.value.reason == "live-pane"
    assert not any(c[0] in ("spawn", "kill-pane") for c in calls)
    assert registry.read().rows[1].last.run == "tok-old"


def test_a_stalled_cli_after_the_run_started_keeps_the_started_verdict(
        fence, tmp_path, monkeypatch):
    sid = "b1:965@100000"
    be = _one_slot_world(monkeypatch, sid, worker_proc=_live_ref())
    monkeypatch.setattr(worker, "_worker_ping",
                        lambda ep, timeout_s=1.0: {"ok": True, "busy": False})
    monkeypatch.setattr(worker, "_worker_call", lambda ep, m, p, timeout_s=5.0: {
        "status": "started", "pid": os.getpid(), "started": _live_ref().started})
    real_cli = wezterm.cli

    def stalled(*args, **kw):
        if args[0] in ("set-tab-title", "activate-pane", "kill-pane"):
            raise TryAgain("wezterm cli got no answer")
        return real_cli(*args, **kw)

    monkeypatch.setattr(wezterm, "cli", stalled)
    placed = be.start_run(1, ["prog.exe"], env={"PATH": ""}, cwd=str(tmp_path), label="l",
                          meta=None, hold=None, create=False, status_trusted=True)
    assert placed.exec == STARTED and placed.pane_id == "20"


def test_cli_without_check_returns_a_timeout_instead_of_raising(fence, monkeypatch):
    def hang(argv, timeout_s, env, stdin_data=None):
        raise subprocess.TimeoutExpired(argv, timeout_s)

    monkeypatch.setattr(wezterm, "_run", hang)
    result = wezterm.cli("activate-pane", "--pane-id", "1", check=False,
                         wezterm_exe="wezterm.exe", server_conf="s.lua", socket_path="sock")
    assert not result.ok and result.code == -1 and "no answer" in result.err
    with pytest.raises(TryAgain):
        wezterm.cli("activate-pane", "--pane-id", "1",
                    wezterm_exe="wezterm.exe", server_conf="s.lua", socket_path="sock")


def test_job_worker_answers_a_refused_or_quick_launch_before_it_stops(fence, tmp_path):
    places.runtime_dir(create=True)
    sid = "b1:966@100000"
    batch = tmp_path / "bad.cmd"
    batch.write_text("#!/bin/sh\n", encoding="utf-8")
    batch.chmod(0o755)
    for round_no in range(5):
        for kind in ("refused", "quick"):
            endpoint = f"job-stop-{kind}-{round_no}"
            token = f"jtok-{kind}-{round_no}"
            jw = worker.RunWorker(endpoint=endpoint, server_id=sid, job_name="j",
                                  pane_id="44", pane_env={}, kill_pane_fn=lambda pid: None)
            with registry.locked():
                registry.write(Registry(jobs={"j": JobRecord(
                    kind="wezterm", server=sid, pane_id="44", worker_endpoint=endpoint,
                    worker_token=token)}))
            _t, stop_jw, errors = _start_async_thread(lambda ev, jw=jw: jw.serve(stop_event=ev))
            try:
                _wait_ipc(endpoint)
                argv = ([str(batch), "a&b"] if kind == "refused"
                        else [sys.executable, "-c", "pass"])
                with ipc.connect(ipc.address(places.MODULE, endpoint), timeout_s=2.0) as client:
                    ans = client.call("launch", {
                        "job": "j", "server": sid, "token": token, "argv": argv,
                        "env": {"PATH": str(tmp_path) + os.pathsep + os.environ.get("PATH", "")},
                        "cwd": str(tmp_path),
                    }, timeout_s=5.0)
                assert ans["status"] == ("refused" if kind == "refused" else "started")
            finally:
                stop_jw()
                for thread in jw._wait_threads:
                    thread.join(5.0)
            assert errors == []


# -- the watcher settles a run's end before it takes the next run ------------------------

def _watcher_state(moves: list, *, move_fn=None, write_fn=None, alive=None):
    alive = {} if alive is None else alive
    return watcher.WatcherState(
        mux_proc=None, mux_pid=50, mux_started=100.0, server_id="b:50@100000",
        alive_fn=lambda ref: ref is not None and alive.get(ref.pid, False),
        move_home_fn=move_fn or (lambda s, tok: (moves.append((s, tok)) or (True, None))),
        write_untrusted_fn=write_fn or (lambda s, tok: True),
        log_failure_fn=lambda s, tok, kind, err: None,
    )


def test_next_run_waits_for_the_previous_runs_home_move_to_finish(fence):
    moving = threading.Event()
    release = threading.Event()
    moves: list[tuple[int, str]] = []

    def slow_move(slot, tok):
        moving.set()
        assert release.wait(5.0)
        moves.append((slot, tok))
        return True, None

    alive = {101: True, 201: True}
    state = _watcher_state(moves, move_fn=slow_move, alive=alive)

    async def scenario():
        await state.handle(None, "register_worker", {"slot": 1, "endpoint": "ep1",
                                                     "pane_id": "10", "pid": 101,
                                                     "started": 1.0})
        await state.handle(None, "register_run", {"slot": 1, "token": "a", "endpoint": "ep1"})
        await state.handle(None, "register_child", {"slot": 1, "token": "a", "pid": 201,
                                                    "started": 2.0})
        alive[201] = False
        await state.check_processes()
        assert await asyncio.to_thread(moving.wait, 5.0)
        nxt = asyncio.create_task(state.handle(None, "register_run",
                                               {"slot": 1, "token": "b", "endpoint": "ep1"}))
        await asyncio.sleep(0.2)
        # The move of run a is still on its way: run b is not taken yet.
        assert not nxt.done()
        assert state.slot_watch(1).current_token == "a"
        release.set()
        assert (await asyncio.wait_for(nxt, 5.0))["ok"] is True
        assert moves == [(1, "a")]
        assert state.slot_watch(1).current_token == "b"
        await state.wait_pending()

    asyncio.run(scenario())


def test_home_move_does_not_wait_for_the_untrusted_end_write(fence):
    writing = threading.Event()
    release = threading.Event()
    moves: list[tuple[int, str]] = []

    def slow_write(slot, tok):
        writing.set()
        assert release.wait(5.0)
        return True

    state = _watcher_state(moves, write_fn=slow_write, alive={})

    async def scenario():
        await state.handle(None, "register_worker", {"slot": 1, "endpoint": "ep1",
                                                     "pane_id": "10", "pid": 101,
                                                     "started": 1.0})
        await state.handle(None, "register_run", {"slot": 1, "token": "a", "endpoint": "ep1"})
        await state.check_processes()  # the worker is dead: write and move
        deadline = time.monotonic() + 2.0
        while not moves and time.monotonic() < deadline:
            await asyncio.sleep(0.02)
        assert moves == [(1, "a")]
        assert writing.is_set() and not release.is_set()
        release.set()
        await state.wait_pending()

    asyncio.run(scenario())


def test_a_run_that_is_not_current_moves_nobody_and_never_becomes_current(fence):
    moves: list[tuple[int, str]] = []
    alive = {101: True, 102: True, 201: True}
    state = _watcher_state(moves, alive=alive)

    async def scenario():
        await state.handle(None, "register_worker", {"slot": 1, "endpoint": "ep1",
                                                     "pane_id": "10", "pid": 101,
                                                     "started": 1.0})
        # A run worker that is not the slot's registered one places nothing.
        refused = await state.handle(None, "register_run",
                                     {"slot": 1, "token": "stale", "endpoint": "ep-old"})
        assert refused["ok"] is False
        await state.handle(None, "register_run", {"slot": 1, "token": "b", "endpoint": "ep1"})
        await state.handle(None, "register_child", {"slot": 1, "token": "b", "pid": 201,
                                                    "started": 2.0})
        # A late end report of another run moves nobody off run b.
        ans = await state.handle(None, "report_end", {"slot": 1, "token": "stale"})
        assert ans["moved"] is False and moves == []
        assert state.slot_watch(1).child_proc is not None
        # Run b ends; a late register of it never makes it current again.
        await state.handle(None, "report_end", {"slot": 1, "token": "b"})
        await state.handle(None, "register_run", {"slot": 1, "token": "c", "endpoint": "ep1"})
        again = await state.handle(None, "register_run",
                                   {"slot": 1, "token": "b", "endpoint": "ep1"})
        assert again["ok"] is False and state.slot_watch(1).current_token == "c"
        await state.wait_pending()

    asyncio.run(scenario())
    assert moves == [(1, "b")]


# -- the run worker starts a child only for a run the watcher took -----------------------

def _launch_row(sid: str) -> Registry:
    return Registry(rows={1: SlotRow(
        created=1.0, last=Last(at=1.0, label="x", run="tok", server=sid),
        backend=BackendRow(kind="wezterm", server=sid, run_pane_id="20", worker_token="tok"),
    )})


def _launch_payload(sid: str, tmp_path) -> dict:
    return {"slot": 1, "server": sid, "token": "tok", "argv": [sys.executable],
            "env": {"PATH": os.environ.get("PATH", "")}, "cwd": str(tmp_path)}


def test_worker_starts_no_child_when_the_watcher_does_not_take_the_run(fence, tmp_path):
    places.runtime_dir(create=True)
    sid = "b1:967@100000"
    spawned: list[list[str]] = []
    calls: list[str] = []

    def watcher_call(method, params):
        calls.append(method)
        return None if method == "register_run" else {"ok": True}

    rw = worker.RunWorker(endpoint="run-1-unreg", server_id=sid, slot=1, pane_id="20",
                          pane_env={}, watcher_call_fn=watcher_call,
                          spawn_fn=lambda argv, **options: spawned.append(argv))
    registry.write(_launch_row(sid))
    ans = rw._handle_launch_sync(_launch_payload(sid, tmp_path))
    assert ans["status"] == "failed" and "did not take the run" in ans["line"]
    assert spawned == []
    assert registry.read().rows[1].last.ended is not None


def test_worker_keeps_a_started_child_whose_record_could_not_be_written(
        fence, tmp_path, monkeypatch):
    places.runtime_dir(create=True)
    sid = "b1:968@100000"
    order: list[str] = []

    def watcher_call(method, params):
        order.append(method)
        return {"ok": True}

    def fake_spawn(argv, *, lifeline, cwd, env):
        order.append("spawn")
        return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.3)"])

    rw = worker.RunWorker(endpoint="run-1-write", server_id=sid, slot=1, pane_id="20",
                          pane_env={}, watcher_call_fn=watcher_call, spawn_fn=fake_spawn)
    registry.write(_launch_row(sid))
    real_write = registry.write
    failed = {"n": 0}

    def failing_once(reg, path=None):
        if not failed["n"]:
            failed["n"] += 1
            raise OSError("disk full")
        return real_write(reg, path)

    monkeypatch.setattr(registry, "write", failing_once)
    ans = rw._handle_launch_sync(_launch_payload(sid, tmp_path))
    assert ans["status"] == "started"
    assert order[:3] == ["register_run", "spawn", "register_child"]
    for thread in rw._wait_threads:
        thread.join(5.0)


def test_worker_pings_busy_while_a_launch_is_being_handled(fence, tmp_path):
    places.runtime_dir(create=True)
    sid = "b1:969@100000"
    in_register = threading.Event()
    release = threading.Event()

    def watcher_call(method, params):
        if method == "register_run":
            in_register.set()
            assert release.wait(5.0)
            return {"ok": False, "why": "test"}
        return {"ok": True}

    endpoint = "run-1-busy"
    rw = worker.RunWorker(endpoint=endpoint, server_id=sid, slot=1, pane_id="20",
                          pane_env={}, watcher_call_fn=watcher_call)
    registry.write(_launch_row(sid))
    _t, stop_rw, errors = _start_async_thread(lambda ev: rw.serve(stop_event=ev))
    answers: list[dict] = []
    try:
        _wait_ipc(endpoint)
        addr = ipc.address(places.MODULE, endpoint)

        def launch():
            with ipc.connect(addr, timeout_s=2.0) as client:
                answers.append(client.call("launch", _launch_payload(sid, tmp_path),
                                           timeout_s=5.0))

        thread = threading.Thread(target=launch, daemon=True)
        thread.start()
        assert in_register.wait(5.0)
        assert worker._worker_ping(endpoint)["busy"] is True
        release.set()
        thread.join(5.0)
        assert answers and answers[0]["status"] == "failed"
        assert worker._worker_ping(endpoint)["busy"] is False
    finally:
        release.set()
        stop_rw()
    assert errors == []


# -- the run worker's child spawn --------------------------------------------------------

def test_the_run_worker_flushes_console_input_then_spawns_under_a_watch_lifeline(
        fence, tmp_path, monkeypatch):
    places.runtime_dir(create=True)
    record("memory.pane_max_mib", 0)
    record("memory.pane_swap_mib", 0)
    sid = "b1:970@100000"
    order: list[object] = []

    def fake_spawn(argv, *, lifeline, cwd, env):
        order.append(("spawn", argv, lifeline, cwd, env))
        return subprocess.Popen([sys.executable, "-c", "pass"])

    monkeypatch.setattr(worker, "flush_console_input", lambda: order.append("flush"))
    monkeypatch.setattr(proc, "spawn", fake_spawn)
    monkeypatch.setattr(worker, "resolve_command", lambda argv0, cwd, env: argv0)
    rw = worker.RunWorker(endpoint="run-1-spawn", server_id=sid, slot=1, pane_id="20",
                          pane_env={}, watcher_call_fn=lambda m, p: {"ok": True})
    registry.write(_launch_row(sid))
    ans = rw._handle_launch_sync(_launch_payload(sid, tmp_path))
    assert ans["status"] == "started"
    assert order == ["flush", ("spawn", [sys.executable], "watch", str(tmp_path),
                              _launch_payload(sid, tmp_path)["env"])]
    for thread in rw._wait_threads:
        thread.join(5.0)


class _ExitedChild:
    pid = 12345

    def __init__(self, status):
        self.status = status

    def wait(self):
        return self.status


@pytest.mark.parametrize("status", [0xC0000017, 1])
def test_slot_worker_records_its_job_limit_and_end(tmp_path, status):
    sid = "b1:981@100000"
    record("memory.pane_max_mib", 256)
    record("memory.pane_swap_mib", 128)
    registry.write(_launch_row(sid))
    cap_calls = []

    def spawn(argv, *, lifeline, cwd, env, cap):
        assert lifeline == "watch"
        cap_calls.append(cap)
        return _ExitedChild(status)

    rw = worker.RunWorker(endpoint="job-cap", server_id=sid, slot=1, pane_id="20",
                          watcher_call_fn=lambda m, p: {"ok": True}, spawn_fn=spawn)
    assert rw._handle_launch_sync(_launch_payload(sid, tmp_path))["status"] == "started"
    for thread in rw._wait_threads:
        thread.join(5.0)
        assert not thread.is_alive()

    assert cap_calls == [proc.Cap(256, 128, group="sessions", kind="job",
                                  name="pane", waiter=False)]
    last = registry.read().rows[1].last
    assert last.ended.status == status
    record("memory.pane_max_mib", 512)
    if status == 0xC0000017:
        assert runs.memory_end_words(last) == (
            "ended: it reached its memory limit (256 MiB). Windows ended the whole session. "
            "Change the limit: moxi config set slots memory.pane_max_mib N"
        )
    else:
        assert runs.memory_end_words(last) is None


def _windows_error(message):
    error = PermissionError(13, message)
    error.winerror = 5
    return error


@pytest.mark.parametrize("error", [
    proc.CapError("no job backend"),
    _windows_error("SetInformationJobObject failed: Access is denied."),
    _windows_error("putting process 12345 in a job failed: Access is denied."),
])
@pytest.mark.parametrize("required", [False, True])
def test_slot_worker_retries_without_a_failed_job_limit_only_when_optional(
        tmp_path, capsys, error, required):
    sid = "b1:982@100000"
    record("memory.pane_max_mib", 256)
    config.set_value("moxi", "memory_cap.required", value=required, by="test")
    registry.write(_launch_row(sid))
    spawns = []

    def spawn(argv, *, lifeline, cwd, env, **kwargs):
        spawns.append(kwargs)
        if kwargs:
            raise error
        return _ExitedChild(0xC0000017)

    rw = worker.RunWorker(endpoint="job-cap", server_id=sid, slot=1, pane_id="20",
                          watcher_call_fn=lambda m, p: {"ok": True}, spawn_fn=spawn)
    ans = rw._handle_launch_sync(_launch_payload(sid, tmp_path))
    for thread in rw._wait_threads:
        thread.join(5.0)
        assert not thread.is_alive()

    assert spawns[0]["cap"].max_mib == 256
    assert spawns[0]["cap"].swap_max_mib == 0
    assert runs.memory_end_words(registry.read().rows[1].last) is None
    why = f"no memory limit could be made here: {error}"
    if required:
        assert ans["status"] == "cap-error"
        assert "this machine requires a memory cap (memory_cap.required)" in ans["words"]
        assert why in ans["words"]
        assert len(spawns) == 1
        assert capsys.readouterr().err == ""
    else:
        assert ans["status"] == "started"
        assert spawns[1:] == [{}]
        assert capsys.readouterr().err.splitlines() == [f"moxi-slots-run: {why}"]


@pytest.mark.parametrize("required", [False, True])
def test_slot_worker_does_not_retry_a_process_creation_error(tmp_path, capsys, required):
    sid = "b1:985@100000"
    record("memory.pane_max_mib", 256)
    config.set_value("moxi", "memory_cap.required", value=required, by="test")
    registry.write(_launch_row(sid))
    error = _windows_error("Access is denied.")
    spawns = []
    ends = []

    def spawn(argv, *, lifeline, cwd, env, **kwargs):
        spawns.append(kwargs)
        raise error

    def watch_call(method, params):
        if method == "report_end":
            ends.append(params)
        return {"ok": True}

    rw = worker.RunWorker(endpoint="job-cap", server_id=sid, slot=1, pane_id="20",
                          watcher_call_fn=watch_call, spawn_fn=spawn)
    ans = rw._handle_launch_sync(_launch_payload(sid, tmp_path))
    assert ans == {"status": "failed", "line": f"failed: {error}"}
    assert spawns == [{"cap": proc.Cap(256, 0, group="sessions", kind="job",
                                       name="pane", waiter=False)}]
    assert ends == [{"slot": 1, "token": "tok", "reason": "spawn-failed"}]
    assert registry.read().rows[1].backend.child_proc is None
    assert capsys.readouterr().err == ""


def test_slot_worker_warns_once_and_spawns_uncapped_with_only_swap_set(tmp_path, capsys):
    record("memory.pane_swap_mib", 128)
    spawns = []
    child = _ExitedChild(0)

    def spawn(argv, *, lifeline, cwd, env):
        spawns.append((argv, lifeline, cwd, env))
        return child

    rw = worker.RunWorker(endpoint="job-cap", server_id="b1:986@100000", slot=1,
                          pane_id="20", spawn_fn=spawn)
    argv, cwd, env = [sys.executable], str(tmp_path), {"PATH": ""}
    assert rw._spawn_slot(argv, cwd, env) == (child, None)
    assert spawns == [(argv, "watch", cwd, env)]
    assert capsys.readouterr().err.splitlines() == [
        "moxi-slots-run: Windows slot runs ignore memory.pane_swap_mib. "
        "Set memory.pane_max_mib to limit this slot's memory."
    ]


def test_slot_worker_requires_a_memory_figure_when_the_policy_is_on(tmp_path):
    sid = "b1:983@100000"
    record("memory.pane_swap_mib", 128)
    config.set_value("moxi", "memory_cap.required", value=True, by="test")
    registry.write(_launch_row(sid))

    def spawn(*args, **kwargs):
        pytest.fail("required memory limit is missing")

    rw = worker.RunWorker(endpoint="job-cap", server_id=sid, slot=1, pane_id="20",
                          watcher_call_fn=lambda m, p: {"ok": True}, spawn_fn=spawn)
    ans = rw._handle_launch_sync(_launch_payload(sid, tmp_path))
    assert ans["status"] == "cap-error"
    assert "requires a memory cap" in ans["words"]
    assert "set memory.pane_max_mib" in ans["words"]


# -- waiting for a run's end -------------------------------------------------------------

def _ended_world(monkeypatch, sid: str, alive: dict[int, bool]) -> None:
    """Slot 1 runs `tok` in pane 20 with worker 101 and child 201, as `alive` says."""
    monkeypatch.setattr(wezterm, "live_server", lambda timeout_s=2.0: ServerNow(1, 100.0, sid))
    monkeypatch.setattr(worker, "_proc_alive",
                        lambda ref: ref is not None and alive.get(ref.pid, False))
    registry.write(Registry(rows={1: SlotRow(
        created=1.0,
        last=Last(at=1.0, label="x", run="tok", server=sid, status_trusted=True),
        backend=BackendRow(kind="wezterm", server=sid, home_pane_id="10", run_pane_id="20",
                           worker_proc=ProcRef(101, 1.0), child_proc=ProcRef(201, 2.0)),
    )}))


def test_wait_ended_waits_for_the_workers_end_record_after_its_child_died(fence,
                                                                         monkeypatch):
    sid = "b1:971@100000"
    _ended_world(monkeypatch, sid, {101: True, 201: False})
    monkeypatch.setattr(worker, "_watcher_call", lambda *a, **k: pytest.fail("no wait"))
    # The worker's trusted end write waits on the lock, and lands after a while.
    writer = threading.Thread(
        target=lambda: (time.sleep(0.4), runs.write_ended(1, "tok", 0, None, time.time())),
        daemon=True)
    writer.start()
    try:
        ended = worker.wait_ended(1, pane_id="20", timeout_s=0.1)
    finally:
        writer.join(5.0)
    assert ended.ended is True and ended.dead_status == 0 and ended.gone is False


def test_wait_ended_stops_waiting_for_an_end_record_once_the_worker_is_dead(fence,
                                                                           monkeypatch):
    sid = "b1:972@100000"
    alive = {101: True, 201: False}
    _ended_world(monkeypatch, sid, alive)
    killer = threading.Thread(target=lambda: (time.sleep(0.2), alive.update({101: False})),
                              daemon=True)
    began = time.monotonic()
    killer.start()
    try:
        ended = worker.wait_ended(1, pane_id="20", timeout_s=0.1)
    finally:
        killer.join(5.0)
    assert ended.ended is True and ended.dead_status is None
    assert time.monotonic() - began < worker.END_RECORD_WAIT_S / 2


def test_wait_ended_paces_its_reads_when_the_watcher_answers_at_once(fence, monkeypatch):
    sid = "b1:973@100000"
    _ended_world(monkeypatch, sid, {101: True, 201: True})
    asked: list[str] = []

    def at_once(method, params, *, timeout_s=5.0):
        asked.append(method)
        return {"ended": True}

    monkeypatch.setattr(worker, "_watcher_call", at_once)
    ended = worker.wait_ended(1, pane_id="20", timeout_s=0.5)
    assert ended.ended is False
    assert 0 < len(asked) <= 0.5 / worker.END_POLL_S + 2


def test_wait_ended_reads_gone_with_no_server_another_pane_or_a_dead_worker(fence,
                                                                           monkeypatch):
    sid = "b1:974@100000"
    alive = {101: True, 201: True}
    _ended_world(monkeypatch, sid, alive)
    assert worker.wait_ended(1, pane_id="21", timeout_s=0.1).gone is True
    alive[101] = False
    assert worker.wait_ended(1, pane_id="20", timeout_s=0.1).gone is True
    monkeypatch.setattr(wezterm, "live_server", lambda timeout_s=2.0: None)
    assert worker.wait_ended(1, pane_id="20", timeout_s=0.1).gone is True


# -- jobs: placing, the launch rules, lost answers and reads -----------------------------

def _jobs_world(monkeypatch, sid: str, calls: list[tuple[str, ...]], *,
                on_call=None) -> None:
    """A WezTerm server `sid` whose `moxi-jobs` tabs a fake CLI makes as panes 40, 41,
    ...; each call is kept in `calls`, and `on_call(args)` may answer one instead."""
    places.runtime_dir(create=True)
    monkeypatch.setattr(support, "system", lambda *a: support.WINDOWS)
    monkeypatch.setattr(wezterm, "live_server", lambda timeout_s=2.0: ServerNow(1, 100.0, sid))
    monkeypatch.setattr(watcher, "ensure", lambda wait_s=5.0: 1)
    monkeypatch.setattr(worker, "_worker_script", lambda: "moxi-slots-run")
    panes: list[dict] = []

    def fake_cli(*args, timeout_s=5.0, check=True, **kw):
        calls.append(tuple(args))
        if on_call is not None:
            answered = on_call(args)
            if answered is not None:
                return answered
        if args[0] == "list":
            return wezterm.CliResult(args, 0, json.dumps(panes), "")
        if args[0] == "spawn":
            pane = 40 + len(panes)
            panes.append({"window_id": 9, "tab_id": pane, "pane_id": pane,
                          "workspace": wezterm.JOBS_WORKSPACE, "tab_title": "",
                          "title": "moxi-slots-run", "size": {"cols": 80, "rows": 24}})
            return wezterm.CliResult(args, 0, f"{pane}\n", "")
        return wezterm.CliResult(args, 0, "", "")

    monkeypatch.setattr(wezterm, "cli", fake_cli)


def _kills(calls: list[tuple[str, ...]]) -> list[str]:
    return [c[2] for c in calls if c[0] == "kill-pane"]


def test_a_job_being_placed_is_neither_cleaned_nor_started_twice(fence, tmp_path,
                                                                 monkeypatch):
    sid = "b1:975@100000"
    calls: list[tuple[str, ...]] = []
    _jobs_world(monkeypatch, sid, calls)
    pinged = threading.Event()
    release = threading.Event()

    def slow_ping(endpoint, timeout_s=1.0):
        pinged.set()
        if not release.is_set():
            time.sleep(0.02)
            return None
        return {"ok": True, "pid": os.getpid(), "started": _live_ref().started}

    monkeypatch.setattr(worker, "_worker_ping", slow_ping)
    monkeypatch.setattr(worker, "_worker_call", lambda ep, m, p, timeout_s=5.0: {
        "status": "started", "pid": os.getpid(), "started": _live_ref().started})
    results: list[object] = []

    def place():
        try:
            results.append(worker.run_job("build", ["prog.exe"], env={"PATH": ""},
                                          cwd=str(tmp_path)))
        except BaseException as exc:  # noqa: BLE001 -- handed to the test thread
            results.append(exc)

    thread = threading.Thread(target=place, daemon=True)
    thread.start()
    try:
        assert pinged.wait(5.0)
        # While its worker has not answered yet, the job's record and tab stay.
        assert worker.list_jobs() == []
        assert "build" in registry.read().jobs
        assert _kills(calls) == []
        with pytest.raises(Refused) as raised:
            worker.run_job("build", ["prog.exe"], env={"PATH": ""}, cwd=str(tmp_path))
        assert raised.value.reason == "job-running"
        assert sum(1 for c in calls if c[0] == "spawn") == 1
    finally:
        release.set()
        thread.join(5.0)
    assert results and getattr(results[0], "exec", None) == STARTED
    assert [j.name for j in worker.list_jobs()] == ["build"]

    # A record whose worker never answered within the bound reads held, and is cleaned.
    registry.write(Registry(jobs={"stale": JobRecord(
        kind="wezterm", server=sid, tab_id="40", pane_id="40",
        placed_at=time.time() - worker.JOB_STARTING_S - 1)}))
    calls.clear()
    assert worker.list_jobs() == []
    assert registry.read().jobs == {}
    assert _kills(calls) == ["40"]


def test_list_jobs_with_no_server_answer_removes_no_record(fence, monkeypatch):
    sid = "b1:976@100000"
    calls: list[tuple[str, ...]] = []
    _jobs_world(monkeypatch, sid, calls)
    monkeypatch.setattr(wezterm, "live_server", lambda timeout_s=2.0: None)
    live = _live_ref()
    registry.write(Registry(jobs={
        "held-job": JobRecord(kind="wezterm", server=sid, tab_id="12", pane_id="55",
                              worker_proc=ProcRef(999999, 1.0)),
        "live-job": JobRecord(kind="wezterm", server=sid, tab_id="13", pane_id="56",
                              worker_proc=live, child_proc=live),
    }))
    listed = worker.list_jobs()
    assert [(j.name, j.pane_pid) for j in listed] == [("live-job", live.pid)]
    assert set(registry.read().jobs) == {"held-job", "live-job"}
    assert _kills(calls) == []


def test_an_unanswered_job_launch_is_started_only_when_its_child_is_recorded(
        fence, tmp_path, monkeypatch):
    sid = "b1:977@100000"
    calls: list[tuple[str, ...]] = []
    record_at_kill: list[bool] = []

    def on_call(args):
        if args[0] == "kill-pane":
            record_at_kill.append("build" in registry.read().jobs)
        return None

    _jobs_world(monkeypatch, sid, calls, on_call=on_call)
    live = _live_ref()
    monkeypatch.setattr(worker, "_worker_ping", lambda ep, timeout_s=1.0: {
        "ok": True, "pid": live.pid, "started": live.started})

    def recorded_then_lost(ep, m, p, timeout_s=5.0):
        # The worker recorded its child, then its answer was lost.
        with registry.locked():
            reg = registry.read()
            reg.jobs["build"].child_proc = live
            registry.write(reg)
        raise ipc.Timeout("no answer")

    monkeypatch.setattr(worker, "_worker_call", recorded_then_lost)
    job = worker.run_job("build", ["prog.exe"], env={"PATH": ""}, cwd=str(tmp_path))
    assert job.exec == STARTED and job.pane_pid == live.pid
    assert registry.read().jobs["build"].child_proc == live
    assert _kills(calls) == []

    # A lost answer of any other kind with no child recorded is unconfirmed: the record
    # goes first, so the worker starts nothing, then the tab.
    registry.write(Registry())
    calls.clear()

    def broken(ep, m, p, timeout_s=5.0):
        raise ipc.IpcError("the connection broke")

    monkeypatch.setattr(worker, "_worker_call", broken)
    job = worker.run_job("build", ["prog.exe"], env={"PATH": ""}, cwd=str(tmp_path))
    assert job.exec == UNCONFIRMED
    assert "build" not in registry.read().jobs
    assert _kills(calls) == [job.pane_id] and record_at_kill == [False]


def test_a_job_tab_is_removed_when_a_step_after_its_spawn_fails(fence, tmp_path,
                                                                monkeypatch):
    sid = "b1:978@100000"
    calls: list[tuple[str, ...]] = []
    spawned = {"n": 0}

    def list_fails_after_spawn(args):
        if args[0] == "spawn":
            spawned["n"] += 1
        if args[0] == "list" and spawned["n"]:
            raise TryAgain("wezterm cli got no answer")
        return None

    _jobs_world(monkeypatch, sid, calls, on_call=list_fails_after_spawn)
    monkeypatch.setattr(worker, "_worker_call", lambda *a, **k: pytest.fail("no launch"))
    with pytest.raises(TryAgain):
        worker.run_job("build", ["prog.exe"], env={"PATH": ""}, cwd=str(tmp_path))
    assert _kills(calls) == ["40"]
    assert registry.read().jobs == {}

    # A spawn that names no pane: the worker gives its pane once it answers.
    calls.clear()

    def no_pane_id(args):
        if args[0] == "spawn":
            return wezterm.CliResult(args, 0, "", "")
        return None

    _jobs_world(monkeypatch, sid, calls, on_call=no_pane_id)
    monkeypatch.setattr(worker, "_worker_ping",
                        lambda ep, timeout_s=1.0: {"ok": True, "pane_id": "77"})
    with pytest.raises(TmuxError, match="no pane id"):
        worker.run_job("build", ["prog.exe"], env={"PATH": ""}, cwd=str(tmp_path))
    assert _kills(calls) == ["77"]
    assert registry.read().jobs == {}


def _serve_job_worker_on_spawn(sid: str, workers: list):
    """An `on_call` for `_jobs_world` that serves the spawned job worker in this process."""
    def on_call(args):
        if args[0] != "spawn":
            return None
        argv = list(args)
        name, endpoint = argv[argv.index("--job") + 1], argv[argv.index("--endpoint") + 1]
        jw = worker.RunWorker(endpoint=endpoint, server_id=sid, job_name=name,
                              pane_id="40", pane_env={}, kill_pane_fn=lambda pid: None)
        workers.append((jw, *_start_async_thread(lambda ev: jw.serve(stop_event=ev))[1:]))
        return None
    return on_call


def test_run_job_takes_the_launch_rules_from_its_worker(fence, tmp_path, monkeypatch):
    sid = "b1:979@100000"
    batch = tmp_path / "tool.cmd"
    batch.write_text("#!/bin/sh\n", encoding="utf-8")
    batch.chmod(0o755)
    workers: list = []
    calls: list[tuple[str, ...]] = []
    _jobs_world(monkeypatch, sid, calls, on_call=_serve_job_worker_on_spawn(sid, workers))
    try:
        with pytest.raises(Refused) as raised:
            worker.run_job("build", [str(batch), "a&b"], env={"PATH": str(tmp_path)},
                           cwd=str(tmp_path))
        assert raised.value.reason == "batch-argv"
        assert "build" not in registry.read().jobs
        assert _kills(calls) == ["40"]

        calls.clear()
        job = worker.run_job("build", ["no-such-moxi-tool"], env={"PATH": str(tmp_path)},
                             cwd=str(tmp_path))
        assert job.exec == FAILED and "command not found: no-such-moxi-tool" in job.exec_line
        assert "build" not in registry.read().jobs
        assert _kills(calls) == ["41"]
    finally:
        for jw, stop_jw, errors in workers:
            stop_jw()
            for thread in jw._wait_threads:
                thread.join(5.0)
            assert errors == []


# -- the pane cap on WezTerm -------------------------------------------------------------

def test_the_pane_cap_still_refuses_detached_wezterm_jobs_before_any_tab_or_token(
        fence, tmp_path, monkeypatch):
    sid = "b1:980@100000"
    calls: list[tuple[str, ...]] = []
    _one_slot_world(monkeypatch, sid, worker_proc=_live_ref(), calls=calls)
    monkeypatch.setattr(worker, "_worker_script", lambda: "moxi-slots-run")
    reg = registry.read()
    reg.rows[1].last = Last(at=1.0, label="old", run="tok-old", server=sid,
                            ended=RunEnd(2.0, 0, None))
    registry.write(reg)
    before = registry.read()
    argv = [sys.executable, "-c", "pass"]
    def place():
        return worker.run_job("build", argv, env={"PATH": ""}, cwd=str(tmp_path))

    # The pane figures on, where the only cap plan is a Windows job object.
    record("memory.pane_swap_mib", 2560)
    monkeypatch.setattr(proc, "cap_plan",
                        lambda cap, env=None: proc.CapPlan(cap, "job", "a job object"))
    with pytest.raises(PaneCapError, match="its job backend makes no pane cap"):
        place()
    assert calls == [] and registry.read() == before

    # A detached job still needs a cap when the core requires one.
    record("memory.pane_swap_mib", 0)
    config.set_value("moxi", "memory_cap.required", value=True, by="test")
    with pytest.raises(PaneCapError, match=r"requires a memory cap .* no cap above"):
        place()
    assert calls == [] and registry.read() == before

    # With the pane cap off and none required, a launch's argv is left as it is.
    config.set_value("moxi", "memory_cap.required", value=False, by="test")
    argv = [sys.executable, "-c", "pass"]
    assert worker._pane_argv(argv, {"PATH": os.environ.get("PATH", "")}, os.getcwd()) == argv
    record("memory.pane_max_mib", 256)
    assert worker._pane_argv(argv, {"PATH": os.environ.get("PATH", "")}, os.getcwd()) == argv
