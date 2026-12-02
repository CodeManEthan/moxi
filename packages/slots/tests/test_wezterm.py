"""Unit tests for the native Windows WezTerm adapter, generated configs, CLI fence,
server wrapper, attach argv, reconciliation, setup, health and doctor."""

from __future__ import annotations

import ast
import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from moxi import files, ipc, paths, proc
from moxi.doctor import Row
from moxi_slots import (backend, doctor, health, places, registry, settings, setup as slots_setup,
                        support, trampoline, watcher, wezterm)
from moxi_slots.errors import TmuxError, TryAgain
from moxi_slots.model import ENDED, FREE, MISSING, OCCUPIED, Last, RunEnd
from moxi_slots.panes import ServerNow
from moxi_slots.registry import BackendRow, JobRecord, ProcRef, Registry, Row as SlotRow
from slots_kit import record


def _make_fake_wezterm(bin_dir: Path, *, with_mux: bool = True) -> tuple[Path, Path | None]:
    bin_dir.mkdir(parents=True, exist_ok=True)
    exe = bin_dir / "wezterm.exe"
    exe.write_text("#!/bin/sh\n", encoding="utf-8")
    exe.chmod(0o755)
    mux: Path | None = None
    if with_mux:
        mux = bin_dir / "wezterm-mux-server.exe"
        mux.write_text("#!/bin/sh\n", encoding="utf-8")
        mux.chmod(0o755)
    return exe, mux


def _help_output(*, omit: str | None = None) -> str:
    subs = [s for s in wezterm.REQUIRED_SUBCOMMANDS if s != omit]
    return "Usage: wezterm cli [OPTIONS] <COMMAND>\nCommands:\n" + "\n".join(
        f"  {s}  subcommand" for s in subs
    )


def _by_name(rows: list[Row]) -> dict[str, Row]:
    return {row.name: row for row in rows}


# -- backend selection & socket length ---------------------------------------------------

def test_backend_selection_picks_wezterm_on_windows_and_tmux_elsewhere(monkeypatch):
    monkeypatch.setattr(support, "system", lambda *a: support.WINDOWS)
    assert backend.current().name == "wezterm"
    for kind in (support.LINUX, support.MACOS, support.WSL2):
        monkeypatch.setattr(support, "system", lambda *a, k=kind: k)
        assert backend.current().name == "tmux"


def test_reserved_socket_enforces_socket_max_with_no_fallback(fence):
    short_sock = fence.short / "wezterm.sock"
    assert len(str(short_sock).encode("utf-8")) < paths.SOCKET_MAX
    assert wezterm.reserved_socket(short_sock) == str(short_sock)

    exact = Path("/" + "a" * (paths.SOCKET_MAX - 1))
    assert len(str(exact).encode("utf-8")) == paths.SOCKET_MAX
    with pytest.raises(wezterm.SocketTooLong) as raised:
        wezterm.reserved_socket(exact)
    msg = str(raised.value)
    assert str(exact) in msg
    assert str(paths.SOCKET_MAX) in msg
    assert "MOXI_HOME" in msg


# -- generated configs & user config lookup ----------------------------------------------

def test_server_config_lua_sets_only_reserved_keys_and_no_handlers():
    lua = wezterm.server_config_lua(r"C:\rt\wezterm.sock", r"C:\Windows\System32\cmd.exe",
                                    r"C:\Users\alice")
    assert 'name = "moxi-slots"' in lua
    assert 'socket_path = "C:\\\\rt\\\\wezterm.sock"' in lua
    assert "no_serve_automatically = true" in lua
    assert 'default_prog = { "C:\\\\Windows\\\\System32\\\\cmd.exe" }' in lua
    assert 'default_cwd = "C:\\\\Users\\\\alice"' in lua
    assert "set_environment_variables = {}" in lua
    assert 'exit_behavior = "Hold"' in lua
    assert "wezterm.on" not in lua
    assert "mux-startup" not in lua


def test_gui_config_lua_writes_no_home_path_and_overrides_domain():
    lua = wezterm.gui_config_lua(r"C:\rt\wezterm.sock", r"C:\cfg\wezterm-server.lua",
                                 r"C:\cfg\wezterm-gui.lua")
    assert "C:\\\\Users" not in lua
    assert 'own_server = "C:\\\\cfg\\\\wezterm-server.lua"' in lua
    assert 'own_gui = "C:\\\\cfg\\\\wezterm-gui.lua"' in lua
    assert 'os.getenv("WEZTERM_CONFIG_FILE")' in lua
    assert "wezterm.executable_dir" in lua
    assert "wezterm.home_dir" in lua
    assert 'os.getenv("XDG_CONFIG_HOME")' in lua
    assert 'os.getenv("XDG_CONFIG_DIRS")' in lua
    assert "package.path" in lua
    assert "pcall(dofile, user_file)" in lua
    assert 'config.default_domain = "moxi-slots"' in lua
    assert "config.default_workspace = nil" in lua
    assert "update-status" not in lua


def test_ensure_configs_skips_rewrite_when_unchanged(fence):
    server_conf, gui_conf = wezterm.ensure_configs(shell="cmd.exe", default_cwd="/home/you")
    assert server_conf.is_file() and gui_conf.is_file()
    s_stat = server_conf.stat()
    g_stat = gui_conf.stat()
    # Set distinct older mtimes so any unnecessary rewrite is visible.
    old = time.time() - 60.0
    os.utime(server_conf, (old, old))
    os.utime(gui_conf, (old, old))
    wezterm.ensure_configs(shell="cmd.exe", default_cwd="/home/you")
    assert server_conf.stat().st_mtime == pytest.approx(old, abs=0.5)
    assert gui_conf.stat().st_mtime == pytest.approx(old, abs=0.5)
    assert s_stat.st_size > 0 and g_stat.st_size > 0


def test_find_user_config_follows_wezterm_lookup_order_and_skips_own_files(tmp_path):
    own_server = tmp_path / "own" / "wezterm-server.lua"
    own_gui = tmp_path / "own" / "wezterm-gui.lua"
    own_server.parent.mkdir()
    own_server.write_text("return {}", encoding="utf-8")
    own_gui.write_text("return {}", encoding="utf-8")

    home_dir = tmp_path / "u_home"
    home_dir.mkdir()
    exe_dir = tmp_path / "portable"
    exe_dir.mkdir()
    wez_exe = exe_dir / "wezterm.exe"
    wez_exe.write_text("", encoding="utf-8")

    xdg_dir1 = tmp_path / "xdg1"
    (xdg_dir1 / "wezterm").mkdir(parents=True)
    xdg_dir_cfg = xdg_dir1 / "wezterm" / "wezterm.lua"
    xdg_dir_cfg.write_text("return {}", encoding="utf-8")

    # Own WEZTERM_CONFIG_FILE is skipped, falling through to XDG_CONFIG_DIRS.
    found = wezterm.find_user_config(
        {"WEZTERM_CONFIG_FILE": str(own_server), "XDG_CONFIG_DIRS": str(xdg_dir1)},
        wezterm_exe=str(wez_exe), home_dir=str(home_dir),
        server_conf=str(own_server), gui_conf=str(own_gui))
    assert found == str(xdg_dir_cfg)

    # ~/.config/wezterm/wezterm.lua beats XDG_CONFIG_DIRS.
    dot_cfg = home_dir / ".config" / "wezterm" / "wezterm.lua"
    dot_cfg.parent.mkdir(parents=True)
    dot_cfg.write_text("return {}", encoding="utf-8")
    assert wezterm.find_user_config(
        {"XDG_CONFIG_DIRS": str(xdg_dir1)},
        wezterm_exe=str(wez_exe), home_dir=str(home_dir),
        server_conf=str(own_server), gui_conf=str(own_gui)) == str(dot_cfg)

    # XDG_CONFIG_HOME beats ~/.config/wezterm/wezterm.lua.
    xdg_home = tmp_path / "xdg_home"
    xdg_home_cfg = xdg_home / "wezterm" / "wezterm.lua"
    xdg_home_cfg.parent.mkdir(parents=True)
    xdg_home_cfg.write_text("return {}", encoding="utf-8")
    assert wezterm.find_user_config(
        {"XDG_CONFIG_HOME": str(xdg_home), "XDG_CONFIG_DIRS": str(xdg_dir1)},
        wezterm_exe=str(wez_exe), home_dir=str(home_dir),
        server_conf=str(own_server), gui_conf=str(own_gui)) == str(xdg_home_cfg)

    # ~/.wezterm.lua beats XDG_CONFIG_HOME.
    home_dot = home_dir / ".wezterm.lua"
    home_dot.write_text("return {}", encoding="utf-8")
    assert wezterm.find_user_config(
        {"XDG_CONFIG_HOME": str(xdg_home)},
        wezterm_exe=str(wez_exe), home_dir=str(home_dir),
        server_conf=str(own_server), gui_conf=str(own_gui)) == str(home_dot)

    # Portable wezterm.lua beside wezterm.exe beats ~/.wezterm.lua.
    portable_cfg = exe_dir / "wezterm.lua"
    portable_cfg.write_text("return {}", encoding="utf-8")
    assert wezterm.find_user_config(
        {"XDG_CONFIG_HOME": str(xdg_home)},
        wezterm_exe=str(wez_exe), home_dir=str(home_dir),
        server_conf=str(own_server), gui_conf=str(own_gui)) == str(portable_cfg)

    # Explicit non-own WEZTERM_CONFIG_FILE wins over portable.
    explicit = tmp_path / "custom.lua"
    explicit.write_text("return {}", encoding="utf-8")
    assert wezterm.find_user_config(
        {"WEZTERM_CONFIG_FILE": str(explicit)},
        wezterm_exe=str(wez_exe), home_dir=str(home_dir),
        server_conf=str(own_server), gui_conf=str(own_gui)) == str(explicit)


# -- single CLI function, fence, and AST check -------------------------------------------

def test_cli_argv_and_env_enforce_reserved_socket_and_no_auto_start(fence, monkeypatch):
    exe, _ = _make_fake_wezterm(fence.short / "wbin")
    record("wezterm", str(exe))
    monkeypatch.setenv("WEZTERM_UNIX_SOCKET", "/wrong/sock")
    monkeypatch.setenv("WEZTERM_PANE", "99")
    monkeypatch.setenv("WEZTERM_CONFIG_FILE", "/wrong/conf.lua")
    monkeypatch.setenv("wezterm_executable", "/wrong/exe")
    monkeypatch.setenv("WT_SESSION", "abc")
    monkeypatch.setenv("TMUX", "/tmp/tmux")
    monkeypatch.setenv("KEEP_ME", "yes")

    seen: list[tuple[list[str], dict[str, str], float]] = []

    def fake_run(argv, timeout_s, env, stdin_data=None):
        seen.append((list(argv), dict(env), timeout_s))
        return subprocess.CompletedProcess(argv, 0, b"[]", b"")

    monkeypatch.setattr(wezterm, "_run", fake_run)
    wezterm.cli("list", "--format", "json")

    assert len(seen) == 1
    argv, env, timeout_s = seen[0]
    assert argv[:5] == [str(exe), "--config-file", str(places.wezterm_server_conf()),
                        "cli", "--no-auto-start"]
    assert argv[5:] == ["list", "--format", "json"]
    assert "--prefer-mux" not in argv
    assert "--domain" not in argv
    assert "--class" not in argv
    assert timeout_s > 0
    wez_vars = {k: v for k, v in env.items() if k.upper().startswith("WEZTERM_")}
    assert wez_vars == {"WEZTERM_UNIX_SOCKET": str(places.wezterm_socket())}
    assert not any(k.upper().startswith("WT_") for k in env)
    assert not any(k.upper() in {n.upper() for n in trampoline.TERM_NAMES} for k in env)
    assert env["KEEP_ME"] == "yes"


def test_cli_maps_timeout_and_no_server_to_try_again(fence, monkeypatch):
    exe, _ = _make_fake_wezterm(fence.short / "wbin")
    record("wezterm", str(exe))

    def timeout_run(argv, timeout_s, env, stdin_data=None):
        raise subprocess.TimeoutExpired(argv, timeout_s)

    monkeypatch.setattr(wezterm, "_run", timeout_run)
    with pytest.raises(TryAgain):
        wezterm.cli("activate-pane", "--pane-id", "1", timeout_s=0.5)

    def no_srv_run(argv, timeout_s, env, stdin_data=None):
        return subprocess.CompletedProcess(argv, 1, b"", b"failed to connect: No such file")

    monkeypatch.setattr(wezterm, "_run", no_srv_run)
    with pytest.raises(TryAgain):
        wezterm.cli("list")

    def boom_run(argv, timeout_s, env, stdin_data=None):
        return subprocess.CompletedProcess(argv, 1, b"", b"unknown subcommand")

    monkeypatch.setattr(wezterm, "_run", boom_run)
    with pytest.raises(TmuxError):
        wezterm.cli("list")


def test_no_other_slots_module_builds_a_wezterm_cli_argv():
    """Every `wezterm cli` argv in slots comes only from `wezterm.cli_argv`."""
    src_dir = Path(wezterm.__file__).resolve().parent
    offenders: list[str] = []
    for path in sorted(src_dir.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.List, ast.Tuple)):
                continue
            strings = [elt.value for elt in node.elts
                       if isinstance(elt, ast.Constant) and isinstance(elt.value, str)]
            if "cli" in strings and any("wezterm" in s.lower() or s == "--no-auto-start"
                                        or s == "--prefer-mux" for s in strings):
                if path.name != "wezterm.py":
                    offenders.append(f"{path.name}:{node.lineno}")
            if any(s in ("wezterm", "wezterm.exe") for s in strings) and path.name != "wezterm.py":
                offenders.append(f"{path.name}:{node.lineno}")
    assert offenders == []


# -- attach argv & env -------------------------------------------------------------------

def test_attach_argv_and_env_and_quoting(fence):
    exe, _ = _make_fake_wezterm(fence.short / "wbin")
    record("wezterm", str(exe))
    be = wezterm.WezTermBackend()
    argv = be.attach_argv(3, Registry())
    assert argv == [
        str(exe), "--config-file", str(places.wezterm_gui_conf()),
        "connect", "--class", wezterm.attach_class(),
        "--workspace", "moxi-slot-3", wezterm.DOMAIN,
    ]
    assert wezterm.attach_class().startswith("moxi.slots.")
    assert len(wezterm.attach_class().split(".")[-1]) == 8
    assert places.wezterm_gui_conf().is_file()

    env = be.attach_env(argv, {"WEZTERM_UNIX_SOCKET": "/a", "WEZTERM_PANE": "1",
                               "WEZTERM_CONFIG_FILE": "/u/wezterm.lua", "FOO": "bar"})
    assert "WEZTERM_UNIX_SOCKET" not in env
    assert "WEZTERM_PANE" not in env
    assert env["WEZTERM_CONFIG_FILE"] == "/u/wezterm.lua"
    assert env["FOO"] == "bar"

    quoted = be.quote_argv([r"C:\Program Files\WezTerm\wezterm.exe", "--workspace", "moxi-slot-3"])
    assert '"C:\\Program Files\\WezTerm\\wezterm.exe"' in quoted


# -- terminal names helper ---------------------------------------------------------------

def test_windows_child_env_takes_terminal_names_from_pane_only():
    launch_env = {
        "PATH": r"C:\bin",
        "TERM": "launch-term",
        "COLORTERM": "launch-color",
        "TERM_PROGRAM": "launch-prog",
        "TERM_PROGRAM_VERSION": "1",
        "TMUX": "/launch/tmux",
        "TMUX_PANE": "%99",
        "WEZTERM_PANE": "999",
        "WEZTERM_UNIX_SOCKET": r"C:\launch.sock",
        "wezterm_config_file": r"C:\launch.lua",
        "WT_SESSION": "launch-wt",
        "wt_profile_id": "launch-prof",
    }
    pane_env = {
        "TERM": "xterm-256color",
        "WEZTERM_PANE": "4",
        "WEZTERM_UNIX_SOCKET": r"C:\rt\wezterm.sock",
        "UNRELATED": "drop-me",
    }
    got = trampoline.windows_child_env(launch_env, pane_env)
    assert got == {
        "PATH": r"C:\bin",
        "TERM": "xterm-256color",
        "WEZTERM_PANE": "4",
        "WEZTERM_UNIX_SOCKET": r"C:\rt\wezterm.sock",
    }


# -- version & setup ---------------------------------------------------------------------

def test_judge_version_checks_floor():
    assert wezterm.judge_version("wezterm 20240203-110809-5046fc22").ok
    assert wezterm.judge_version("wezterm 20250101-000000-abcdef01").ok
    assert not wezterm.judge_version("wezterm 20230712-072601-f4abf8fd").ok
    assert not wezterm.judge_version("garbage").ok


def test_setup_wezterm_happy_path_and_refusals(fence, monkeypatch, capsys):
    monkeypatch.setattr(support, "system", lambda *a: support.WINDOWS)

    # Missing WezTerm prints winget, Scoop and portable zip instructions.
    monkeypatch.setenv("PATH", str(fence.short / "empty"))
    assert slots_setup.setup() == 3
    out = capsys.readouterr().out
    assert "winget" in out and "scoop" in out and "portable zip" in out

    # Missing sibling mux server is refused.
    wbin = fence.short / "wbin"
    exe, _ = _make_fake_wezterm(wbin, with_mux=False)
    monkeypatch.setenv("PATH", str(wbin))
    assert slots_setup.setup() == 3
    assert "wezterm-mux-server.exe" in capsys.readouterr().out

    # Add sibling mux server; old version is refused.
    _make_fake_wezterm(wbin, with_mux=True)
    monkeypatch.setattr(wezterm, "version",
                        lambda p, **kw: wezterm.Version("wezterm 20230712-072601-old", ok=False))
    assert slots_setup.setup() == 3
    assert wezterm.FLOOR_TEXT in capsys.readouterr().out

    # Good version, missing CLI subcommand is refused.
    monkeypatch.setattr(wezterm, "version",
                        lambda p, **kw: wezterm.Version(f"wezterm {wezterm.FLOOR_TEXT}", ok=True))
    monkeypatch.setattr(wezterm, "_run",
                        lambda argv, t, env, stdin_data=None: subprocess.CompletedProcess(
                            argv, 0, _help_output(omit="activate-pane").encode(), b""))
    assert slots_setup.setup() == 3
    assert "activate-pane" in capsys.readouterr().out

    # Good version & all features -> records path and writes generated configs.
    monkeypatch.setattr(wezterm, "_run",
                        lambda argv, t, env, stdin_data=None: subprocess.CompletedProcess(
                            argv, 0, _help_output().encode(), b""))
    assert slots_setup.setup() == 0
    out = capsys.readouterr().out
    assert os.path.normcase(str(exe)) in os.path.normcase(out)
    assert os.path.normcase(settings.current()["wezterm"]) == os.path.normcase(str(exe))
    assert places.wezterm_server_conf().is_file()
    assert places.wezterm_gui_conf().is_file()


def test_setup_wezterm_refuses_socket_too_long(fence, monkeypatch, capsys):
    monkeypatch.setattr(support, "system", lambda *a: support.WINDOWS)
    wbin = fence.short / "wbin"
    _make_fake_wezterm(wbin, with_mux=True)
    monkeypatch.setenv("PATH", str(wbin))
    monkeypatch.setattr(wezterm, "version",
                        lambda p, **kw: wezterm.Version(f"wezterm {wezterm.FLOOR_TEXT}", ok=True))
    monkeypatch.setattr(places, "wezterm_socket",
                        lambda: Path("/" + "x" * paths.SOCKET_MAX))
    assert slots_setup.setup() == 3
    assert str(paths.SOCKET_MAX) in capsys.readouterr().out


# -- workspace reconciliation ------------------------------------------------------------

def test_reconcile_ignores_default_workspace_and_checks_server_identity():
    srv = ServerNow(pid=100, start_time=1000.0, server_id="boot1:100@1000000")
    reg = Registry(rows={
        1: SlotRow(created=100.0, name="one",
                   backend=BackendRow(kind="wezterm", server=srv.server_id,
                                      window_id="1", home_tab_id="1", home_pane_id="1")),
        2: SlotRow(created=100.0,
                   last=Last(at=200.0, label="run", run="tok2", server=srv.server_id,
                             status_trusted=True),
                   backend=BackendRow(kind="wezterm", server=srv.server_id,
                                      window_id="2", home_tab_id="2", home_pane_id="2",
                                      run_tab_id="3", run_pane_id="3",
                                      worker_proc=ProcRef(20, 100.0),
                                      child_proc=ProcRef(21, 101.0))),
        3: SlotRow(created=100.0,
                   last=Last(at=200.0, label="old", run="tok3", server="boot1:99@900000"),
                   backend=BackendRow(kind="wezterm", server="boot1:99@900000",
                                      window_id="3", home_tab_id="4", home_pane_id="4")),
        4: SlotRow(created=100.0,
                   last=Last(at=200.0, label="done", run="tok4", server=srv.server_id,
                             status_trusted=False, ended=RunEnd(at=210.0, status=0, signal=None)),
                   backend=BackendRow(kind="wezterm", server=srv.server_id,
                                      window_id="4", home_tab_id="5", home_pane_id="5",
                                      run_tab_id="6", run_pane_id="6",
                                      worker_proc=ProcRef(40, 100.0))),
    })
    panes = [
        # Ignored default and user workspaces.
        wezterm.WezPane("0", "0", "0", "default", "", "cmd.exe", 80, 24),
        wezterm.WezPane("9", "9", "9", "my-other-work", "", "pwsh.exe", 80, 24),
        # Slot 1: free with home tab.
        wezterm.WezPane("1", "1", "1", "moxi-slot-1", wezterm.HOME_TITLE, "cmd.exe", 80, 24),
        # Slot 2: occupied with home + run tab.
        wezterm.WezPane("2", "2", "2", "moxi-slot-2", wezterm.HOME_TITLE, "cmd.exe", 80, 24),
        wezterm.WezPane("2", "3", "3", "moxi-slot-2", "run", "python.exe", 80, 24),
        # Slot 3 workspace exists on the NEW server, but row belongs to OLD server -> missing.
        wezterm.WezPane("3", "4", "4", "moxi-slot-3", wezterm.HOME_TITLE, "cmd.exe", 80, 24),
        # Slot 4: ended with untrusted status -> dead_status None.
        wezterm.WezPane("4", "5", "5", "moxi-slot-4", wezterm.HOME_TITLE, "cmd.exe", 80, 24),
        wezterm.WezPane("4", "6", "6", "moxi-slot-4", "done", "python.exe", 80, 24),
        # Unregistered slot 5.
        wezterm.WezPane("5", "7", "7", "moxi-slot-5", wezterm.HOME_TITLE, "cmd.exe", 80, 24),
    ]
    clients = [wezterm.WezClient(pid=500, workspace="", focused_pane_id="3", idle_s=2.0)]
    live_pids = {20, 21, 40}
    listing = wezterm.reconcile(
        reg, panes, clients, srv, shell="cmd.exe",
        alive_fn=lambda ref: ref is not None and ref.pid in live_pids)

    assert listing.ok
    s1 = listing.find(1)
    assert s1 is not None and s1.state == FREE and s1.idle and s1.home_runs_shell
    s2 = listing.find(2)
    assert s2 is not None and s2.state == OCCUPIED and s2.pane_pid == 21 and s2.attached == 1
    s3 = listing.find(3)
    assert s3 is not None and s3.state == MISSING and s3.crashed
    s4 = listing.find(4)
    assert s4 is not None and s4.state == ENDED and s4.dead_status is None
    assert [u.number for u in listing.unregistered] == [5]
    assert {d.kind for d in listing.drift} == {"no-session", "no-row"}


# -- server wrapper & IPC watcher ping ---------------------------------------------------

def test_watcher_mux_argv_and_env():
    assert watcher.mux_argv(r"C:\w\wezterm-mux-server.exe", r"C:\c\server.lua") == [
        r"C:\w\wezterm-mux-server.exe", "--config-file", r"C:\c\server.lua"]
    env = watcher.server_env({"PATH": "/bin", "WEZTERM_PANE": "1", "WT_SESSION": "x",
                              "TERM": "xterm", "KEEP": "ok"})
    assert env == {"PATH": "/bin", "KEEP": "ok"}


def test_watcher_serve_mux_answers_ping_and_stops_cleanly(fence):
    places.runtime_dir(create=True)
    mux_proc = proc.spawn([sys.executable, "-c", "import time; time.sleep(30)"],
                          lifeline="watch")
    assert isinstance(mux_proc, subprocess.Popen)
    ident = proc.identity(mux_proc.pid)
    assert ident is not None
    sid = f"test:{mux_proc.pid}@{int(round(ident.started * 1000))}"
    state = watcher.WatcherState(mux_proc=mux_proc, mux_pid=mux_proc.pid,
                                 mux_started=ident.started, server_id=sid)
    stop_holder: list[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = []
    ready = threading.Event()
    errors: list[BaseException] = []

    def run_loop():
        async def runner():
            ev = asyncio.Event()
            stop_holder.append((asyncio.get_running_loop(), ev))
            ready.set()
            return await watcher.serve_mux(mux_proc, state, stop_event=ev)

        try:
            asyncio.run(runner())
        except BaseException as exc:
            errors.append(exc)

    thread = threading.Thread(target=run_loop, daemon=True)
    thread.start()
    assert ready.wait(5.0)
    try:
        # Wait briefly for ipc.serve to bind.
        deadline = time.monotonic() + 5.0
        ping = None
        while time.monotonic() < deadline:
            ping = wezterm.watcher_ping(timeout_s=0.5)
            if ping is not None:
                break
            time.sleep(0.05)
        assert ping is not None
        assert ping["pid"] == mux_proc.pid
        assert ping["server_id"] == sid
        assert ping["mux_alive"] is True
        srv = wezterm.live_server(timeout_s=1.0)
        assert srv is not None and srv.pid == mux_proc.pid and srv.server_id == sid
    finally:
        loop, ev = stop_holder[0]
        loop.call_soon_threadsafe(ev.set)
        thread.join(timeout=5.0)
        watcher._close_mux(mux_proc)
    assert errors == []
    assert mux_proc.poll() is not None


# -- health and doctor fakes on Windows --------------------------------------------------

def test_health_wezterm_states(fence, monkeypatch):
    monkeypatch.setattr(support, "system", lambda *a: support.WINDOWS)
    # Not set up -> fail.
    assert health.check().state == "fail"

    exe, _ = _make_fake_wezterm(fence.short / "wbin")
    record("wezterm", str(exe))

    # No server answering -> fail.
    monkeypatch.setattr(wezterm, "watcher_ping", lambda timeout_s=2.0: None)
    assert health.check().state == "fail"

    # Server answering, matching pid -> ok.
    monkeypatch.setattr(wezterm, "watcher_ping", lambda timeout_s=2.0: {
        "pid": 200, "wrapper_pid": 100, "started": 10.0,
        "server_id": "b:200@10000", "mux_alive": True})
    monkeypatch.setattr(health, "expected_pid", lambda: (100, "the supervisor's"))
    assert health.check().state == "ok"

    # Pid mismatch -> fail.
    monkeypatch.setattr(health, "expected_pid", lambda: (999, "the supervisor's"))
    assert health.check().state == "fail"

    # No expected pid -> warn.
    monkeypatch.setattr(health, "expected_pid", lambda: (None, "no supervisor"))
    assert health.check().state == "warn"

    # Mux dead -> fail.
    monkeypatch.setattr(wezterm, "watcher_ping", lambda timeout_s=2.0: {
        "pid": 200, "wrapper_pid": 100, "started": 10.0,
        "server_id": "b:200@10000", "mux_alive": False})
    assert health.check().state == "fail"


def test_doctor_rows_wezterm_covers_every_windows_check(fence, monkeypatch):
    monkeypatch.setattr(support, "system", lambda *a: support.WINDOWS)
    monkeypatch.setattr(wezterm, "windows_build_number", lambda: 19045)
    exe, _ = _make_fake_wezterm(fence.short / "wbin")
    record("wezterm", str(exe))
    wezterm.ensure_configs(shell="cmd.exe", default_cwd="/home/you")

    sid = "b1:200@10000"
    monkeypatch.setattr(wezterm, "version",
                        lambda p, **kw: wezterm.Version(f"wezterm {wezterm.FLOOR_TEXT}", ok=True))
    monkeypatch.setattr(wezterm, "watcher_ping", lambda timeout_s=2.0: {
        "pid": 200, "wrapper_pid": 100, "started": 10.0,
        "server_id": sid, "mux_alive": True})
    monkeypatch.setattr(wezterm, "_proc_alive", lambda ref: False)
    monkeypatch.setattr(paths, "script", lambda name: fence.short / name)

    panes_json = json.dumps([
        {"window_id": 0, "tab_id": 0, "pane_id": 0, "workspace": "default",
         "tab_title": "", "title": "cmd.exe", "size": {"cols": 80, "rows": 24}},
        {"window_id": 1, "tab_id": 1, "pane_id": 1, "workspace": "moxi-slot-1",
         "tab_title": "other", "title": "cmd.exe", "size": {"cols": 80, "rows": 24}},
    ])

    def fake_run(argv, timeout_s, env, stdin_data=None):
        if "--help" in argv:
            return subprocess.CompletedProcess(argv, 0, _help_output().encode(), b"")
        if "list-clients" in argv:
            return subprocess.CompletedProcess(argv, 0, b"[]", b"")
        if "list" in argv:
            return subprocess.CompletedProcess(argv, 0, panes_json.encode(), b"")
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(wezterm, "_run", fake_run)

    reg = Registry(
        rows={
            1: SlotRow(created=10.0,
                       backend=BackendRow(kind="wezterm", server=sid,
                                          window_id="1", home_tab_id="1", home_pane_id="1",
                                          worker_endpoint="run-1",
                                          worker_proc=ProcRef(555, 10.0))),
        },
        jobs={
            "build": JobRecord(kind="wezterm", server=sid, tab_id="9", pane_id="9",
                               worker_proc=ProcRef(666, 10.0)),
        },
    )
    registry.write(reg)
    files.append_record(places.hooks_log(), {
        "at": time.time(), "slot": 1, "run": "tok", "kind": "move",
        "error": "activate-pane timed out"})

    rows = _by_name(list(doctor.rows()))
    assert rows["system"].state == "ok" and "19045" in rows["system"].detail
    assert rows["wezterm"].state == "ok"
    assert rows["mux server"].state == "ok"
    assert "server mode" in rows and "mux pid 200" in rows["server mode"].detail
    assert rows["socket"].state == "ok"
    assert rows["ipc"].state == "ok" and "1 worker endpoint" in rows["ipc"].detail
    assert rows["configs"].state == "ok"
    assert rows["shell"].state == "ok"
    assert rows["run worker"].state == "warn" and "slot 1" in rows["run worker"].detail
    assert rows["jobs"].state == "warn" and "build" in rows["jobs"].detail
    assert rows["home tabs"].state == "warn" and "slot 1" in rows["home tabs"].detail
    assert rows["run ends"].state == "warn" and "failed home move" in rows["run ends"].detail

    # Below ConPTY build fails system row.
    monkeypatch.setattr(wezterm, "windows_build_number", lambda: 17134)
    assert wezterm.windows_system_row().state == "fail"
