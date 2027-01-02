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
from types import SimpleNamespace

import pytest
from moxi import files, ipc, paths, proc
from moxi.config import ConfigError
from moxi.doctor import Row
from moxi.terminal import pasted_line
from moxi_slots import (backend, doctor, health, places, registry, server, settings,
                        setup as slots_setup, support, trampoline, watcher, wezterm, worker)
from moxi_slots.errors import Refused, TmuxError, TryAgain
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


def _help_output(argv=(), *, omit: str | None = None) -> str:
    """`--help` text for the `wezterm cli` argv given: `cli --help` lists the required
    subcommands and `--no-auto-start`, a subcommand's own lists its required flags;
    `omit` leaves out one subcommand or flag."""
    argv = list(argv)
    after = argv[argv.index("--no-auto-start") + 1:] if "--no-auto-start" in argv else []
    sub = after[0] if after and after[0] != "--help" else ""
    if sub:
        flags = [f for f in wezterm.REQUIRED_FLAGS[sub] if f != omit]
        return f"Usage: wezterm cli {sub} [OPTIONS]\nOptions:\n" + "\n".join(
            f"      {f} <VALUE>  an option" for f in flags)
    subs = [s for s in wezterm.REQUIRED_SUBCOMMANDS if s != omit]
    flags = [f for f in wezterm.cli_flags() if f != omit]
    return "Usage: wezterm cli [OPTIONS] <COMMAND>\nCommands:\n" + "\n".join(
        f"  {s}  subcommand" for s in subs
    ) + "\nOptions:\n" + "\n".join(f"      {f}  an option" for f in flags)


def _help_run(*, omit: str | None = None):
    """A fake `wezterm._run` answering every `--help` as `_help_output` does."""
    def run(argv, timeout_s, env, stdin_data=None):
        return subprocess.CompletedProcess(argv, 0, _help_output(argv, omit=omit).encode(),
                                           b"")
    return run


def _by_name(rows: list[Row]) -> dict[str, Row]:
    return {row.name: row for row in rows}


def _parts(row: Row) -> tuple[str | None, str | None, str | None]:
    """A row's sentence, its words and its command line."""
    return row.problem, row.fix_words, row.fix_command


#: The command line that installs slots again, and the words of the remedy that records
#: WezTerm by it.
INSTALL_AGAIN = pasted_line(["moxi", "install", "slots"])
SETUP_WORDS = ("Install slots again, which runs its setup and records where WezTerm is. If "
               "WezTerm is missing, install it first, for example with winget install "  # noqa: MX6 -- Windows
               "wez.wezterm")
NEWER_WORDS = (f"Install WezTerm {wezterm.FLOOR_TEXT} or newer, for example with winget "
               "install wez.wezterm, then install slots again with moxi install slots, so its "
               "setup records it")
HAND_SET_WORDS = (
    "This WezTerm path was set by hand and setup keeps it as it is. Clear it, then run "
    "moxi install slots to look up WezTerm on PATH. Or set the right path with "
    "moxi config set slots wezterm PATH"
)
UNSET_WEZTERM = pasted_line(["moxi", "config", "unset", "slots", "wezterm"])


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


_CLI_WORDS = ("cli", "--no-auto-start", "--prefer-mux")


def _wezterm_cli_builders(source: str, filename: str) -> list[str]:
    """Each place in `source` that builds a `wezterm cli` argv: a list or tuple holding
    `cli`, `--no-auto-start` or `--prefer-mux` as a string, or the string `wezterm` or
    `wezterm.exe`; or an `append`, `extend` or `insert` call passing one of those. The
    body of `cli_argv` in wezterm.py, the one builder, and the names in an `__all__` are
    left out."""
    tree = ast.parse(source, filename=filename)
    skipped: set[int] = set()
    for node in ast.walk(tree):
        exempt = (isinstance(node, ast.FunctionDef) and node.name == "cli_argv"
                  and os.path.basename(filename) == "wezterm.py")
        named_all = (isinstance(node, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == "__all__"
                             for t in node.targets))
        if exempt or named_all:
            skipped.update(id(inner) for inner in ast.walk(node))

    def says_wezterm(items) -> bool:
        words = [item.value for item in items
                 if isinstance(item, ast.Constant) and isinstance(item.value, str)]
        return any(w in _CLI_WORDS or w.lower() in ("wezterm", "wezterm.exe")
                   for w in words)

    found: list[str] = []
    for node in ast.walk(tree):
        if id(node) in skipped:
            continue
        if isinstance(node, (ast.List, ast.Tuple)) and says_wezterm(node.elts):
            found.append(f"{os.path.basename(filename)}:{node.lineno}")
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
              and node.func.attr in ("append", "extend", "insert")
              and says_wezterm(node.args)):
            found.append(f"{os.path.basename(filename)}:{node.lineno}")
    return found


def test_no_other_slots_code_builds_a_wezterm_cli_argv():
    """Every `wezterm cli` argv in slots comes only from `wezterm.cli_argv`."""
    src_dir = Path(wezterm.__file__).resolve().parent
    offenders: list[str] = []
    for path in sorted(src_dir.rglob("*.py")):
        offenders += _wezterm_cli_builders(path.read_text(encoding="utf-8"), str(path))
    assert offenders == []


@pytest.mark.parametrize("filename, source", [
    ("worker.py", 'argv = [settings.wezterm_path(), "cli", "list"]\n'),
    ("worker.py", 'argv = (exe, "--config-file", conf, "cli", "spawn")\n'),
    ("worker.py", 'argv = [exe] + ["--no-auto-start", "list"]\n'),
    ("worker.py", 'argv = [exe]\nargv.append("cli")\n'),
    ("worker.py", 'argv = ["wezterm", "start"]\n'),
    ("wezterm.py", 'def snapshot():\n    return [settings.wezterm_path(), "cli", "list"]\n'),
])
def test_the_builder_scan_catches_a_second_builder(filename, source):
    assert _wezterm_cli_builders(source, filename) != []


def test_the_builder_scan_leaves_out_cli_argv_and_all():
    source = (
        'def cli_argv(exe, conf, args):\n'
        '    return [exe, "--config-file", conf, "cli", "--no-auto-start", *args]\n'
        '__all__ = ["cli", "cli_argv"]\n')
    assert _wezterm_cli_builders(source, "wezterm.py") == []
    assert _wezterm_cli_builders(source, "worker.py") != []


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
    monkeypatch.setattr(wezterm, "_run", _help_run(omit="activate-pane"))
    assert slots_setup.setup() == 3
    assert "activate-pane" in capsys.readouterr().out

    # Good version & all features -> records both paths and writes generated configs.
    monkeypatch.setattr(wezterm, "_run", _help_run())
    assert slots_setup.setup() == 0
    out = capsys.readouterr().out
    assert os.path.normcase(str(exe)) in os.path.normcase(out)
    assert os.path.normcase(settings.current()["wezterm"]) == os.path.normcase(str(exe))
    assert (os.path.normcase(settings.current()["wezterm_mux_server"])
            == os.path.normcase(str(wbin / "wezterm-mux-server.exe")))
    assert settings.mux_server_path() == settings.current()["wezterm_mux_server"]
    assert places.wezterm_server_conf().is_file()
    assert places.wezterm_gui_conf().is_file()

    # An install that recorded only the WezTerm binary still finds the mux server beside it.
    from moxi import config
    config.unset(places.MODULE, "wezterm_mux_server", by=settings.SETUP_BY)
    assert settings.current()["wezterm_mux_server"] == ""
    assert (os.path.normcase(settings.mux_server_path())
            == os.path.normcase(str(wbin / "wezterm-mux-server.exe")))


def _setup_ready(fence, monkeypatch):
    """WezTerm with its mux server on PATH at a good version, on native Windows."""
    monkeypatch.setattr(support, "system", lambda *a: support.WINDOWS)
    wbin = fence.short / "wbin"
    _make_fake_wezterm(wbin, with_mux=True)
    monkeypatch.setenv("PATH", str(wbin))
    monkeypatch.setattr(wezterm, "version",
                        lambda p, **kw: wezterm.Version(f"wezterm {wezterm.FLOOR_TEXT}", ok=True))


def test_setup_wezterm_refusal_writes_no_config_and_records_nothing(fence, monkeypatch, capsys):
    _setup_ready(fence, monkeypatch)
    monkeypatch.setattr(wezterm, "_run", _help_run(omit="spawn"))
    assert slots_setup.setup() == 3
    assert "spawn" in capsys.readouterr().out
    assert not places.wezterm_server_conf().exists()
    assert not places.wezterm_gui_conf().exists()
    assert settings.current()["wezterm"] == "wezterm"
    assert settings.current()["wezterm_mux_server"] == ""


@pytest.mark.parametrize("flag", ["--no-auto-start", "--format", "--new-window", "--workspace",
                                  "--pane-id", "--no-paste", "--escapes"])
def test_setup_wezterm_refuses_a_cli_missing_a_flag_slots_passes(fence, monkeypatch, capsys,
                                                                  flag):
    _setup_ready(fence, monkeypatch)
    seen: list[list[str]] = []
    run = _help_run(omit=flag)

    def counting(argv, timeout_s, env, stdin_data=None):
        seen.append(list(argv))
        assert timeout_s == wezterm.CLI_TIMEOUT_S
        return run(argv, timeout_s, env, stdin_data)

    monkeypatch.setattr(wezterm, "_run", counting)
    assert slots_setup.setup() == 3
    out = capsys.readouterr().out
    assert flag in out and "missing required" in out
    assert all(argv[-1] == "--help" for argv in seen)
    assert len(seen) <= 1 + len(wezterm.REQUIRED_SUBCOMMANDS)


def test_setup_wezterm_says_try_again_or_could_not_run_for_an_unanswered_probe(
        fence, monkeypatch, capsys):
    _setup_ready(fence, monkeypatch)

    def timeout_run(argv, timeout_s, env, stdin_data=None):
        raise subprocess.TimeoutExpired(argv, timeout_s)

    monkeypatch.setattr(wezterm, "_run", timeout_run)
    assert slots_setup.setup() == 75
    out = capsys.readouterr().out
    assert "try" in out and "again" in out and "missing" not in out
    assert not places.wezterm_server_conf().exists()

    def oserror_run(argv, timeout_s, env, stdin_data=None):
        raise PermissionError("access is denied")

    monkeypatch.setattr(wezterm, "_run", oserror_run)
    assert slots_setup.setup() == 1
    out = capsys.readouterr().out
    assert "could not be run" in out and "missing" not in out


def test_setup_wezterm_warns_on_a_windows_shell_that_is_not_found(fence, monkeypatch, capsys):
    _setup_ready(fence, monkeypatch)
    monkeypatch.setattr(wezterm, "_run", _help_run())
    record("windows_shell", str(fence.short / "no" / "pwsh.exe"))
    assert slots_setup.setup() == 0
    out = capsys.readouterr().out
    assert "warning" in out and "not found" in out and "windows_shell" in out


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
        alive_fn=lambda ref: ref is not None and ref.pid in live_pids,
        home_fn=lambda server_now, pane_ids, shell: {
            pane_id: wezterm.HomeRead(idle=True) for pane_id in pane_ids
        })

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


def test_read_homes_matches_panes_case_insensitively_and_reads_direct_children(monkeypatch):
    mux = proc.ProcId(100, 1000.0)
    idle_shell = proc.ProcId(201, 1001.0)
    busy_shell = proc.ProcId(202, 1002.0)
    shell_child = proc.ProcId(301, 1003.0)
    background_child = proc.ProcId(302, 1004.0)
    child_reads = {
        mux: [idle_shell, busy_shell],
        idle_shell: [],
        busy_shell: [shell_child, background_child],
    }
    monkeypatch.setattr(proc, "children", child_reads.get)
    monkeypatch.setattr(proc, "process_env", lambda pid: {
        201: {"WEZTERM_PANE": "1"},
        202: {"wezterm_pane": "2"},
    }[pid])
    monkeypatch.setattr(proc, "cmdline", lambda pid: {
        301: [r"C:\\Program Files\\PowerShell\\7\\pwsh.exe", "-Command", "sleep"],
        302: [r"C:\\Windows\\System32\\PING.EXE"],
    }[pid])

    homes = wezterm.read_homes(
        ServerNow(mux.pid, mux.started, "boot1:100@1000000"),
        ["1", "2"],
        "pwsh.exe",
    )

    assert homes["1"] == wezterm.HomeRead(idle=True)
    assert homes["2"] == wezterm.HomeRead(
        idle=False,
        children=("pwsh.exe", "PING.EXE"),
    )


def test_read_homes_names_each_way_the_process_read_cannot_tell(monkeypatch):
    mux = proc.ProcId(100, 1000.0)
    first = proc.ProcId(201, 1001.0)
    second = proc.ProcId(202, 1002.0)
    third = proc.ProcId(203, 1003.0)
    unreadable = proc.ProcId(204, 1004.0)
    monkeypatch.setattr(proc, "children", lambda found: (
        [first, second, third, unreadable] if found == mux else None
    ))
    monkeypatch.setattr(proc, "process_env", lambda pid: {
        201: {"WEZTERM_PANE": "1"},
        202: {"WEZTERM_PANE": "1"},
        203: {"WEZTERM_PANE": "3"},
        204: None,
    }[pid])

    assert wezterm.read_homes(None, ["1"], "cmd.exe")["1"].why == (
        "the mux server's identity is unknown"
    )
    assert wezterm.read_homes(ServerNow(100, None), ["1"], "cmd.exe")["1"].why == (
        "the mux server's identity is unknown"
    )
    homes = wezterm.read_homes(ServerNow(100, 1000.0), ["1", "2", "3"], "cmd.exe")
    assert homes["1"].why == "two processes carry pane 1"
    assert homes["2"].why == "no process in the mux server carries pane 2"
    assert homes["2"].unmatched
    assert homes["3"].why == "the home shell's children can't be read"
    assert not homes["1"].unmatched and not homes["3"].unmatched

    monkeypatch.setattr(proc, "children", lambda found: None)
    assert wezterm.read_homes(ServerNow(100, 1000.0), ["1"], "cmd.exe")["1"].why == (
        "the mux server's children can't be read"
    )


def test_read_homes_reads_an_unproved_shell_busy_without_reading_processes(monkeypatch):
    monkeypatch.setattr(proc, "children", lambda found: pytest.fail("read processes"))
    assert wezterm.read_homes(ServerNow(100, 1000.0), ["1"], "bash.exe") == {
        "1": wezterm.HomeRead(idle=False),
    }


def test_reconcile_reads_registered_and_unregistered_homes_once_from_processes():
    srv = ServerNow(pid=100, start_time=1000.0, server_id="boot1:100@1000000")
    reg = Registry(rows={
        1: SlotRow(created=100.0,
                   backend=BackendRow(kind="wezterm", server=srv.server_id,
                                      window_id="1", home_tab_id="1", home_pane_id="1")),
    })
    panes = [
        wezterm.WezPane("1", "1", "1", "moxi-slot-1", wezterm.HOME_TITLE,
                        "a title the person set", 80, 24),
        wezterm.WezPane("2", "2", "2", "moxi-slot-2", wezterm.HOME_TITLE,
                        "cmd.exe", 80, 24),
    ]
    calls = []

    def read(server_now, pane_ids, shell):
        calls.append((server_now, tuple(pane_ids), shell))
        return {"1": wezterm.HomeRead(idle=True), "2": wezterm.HomeRead(idle=False)}

    listing = wezterm.reconcile(reg, panes, [], srv, shell="cmd.exe", home_fn=read)

    s1 = listing.find(1)
    assert s1 is not None and s1.state == FREE
    assert s1.home_runs_shell and s1.idle
    (s2,) = listing.unregistered
    assert not s2.home_runs_shell and not s2.idle
    assert calls == [(srv, ("1", "2"), "cmd.exe")]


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
    row = health.check()
    assert row.state == "fail"
    assert _parts(row) == ("Slots has no record of where WezTerm is", SETUP_WORDS,
                           INSTALL_AGAIN)

    exe, mux = _make_fake_wezterm(fence.short / "wbin")
    record("wezterm", str(exe))
    record("wezterm_mux_server", str(fence.short / "gone" / "wezterm-mux-server.exe"))
    row = health.check()
    assert row.state == "fail"
    assert _parts(row) == ("Slots has no record of where WezTerm's mux server is",
                           SETUP_WORDS, INSTALL_AGAIN)
    record("wezterm_mux_server", str(mux))

    # No server answering -> fail.
    monkeypatch.setattr(wezterm, "watcher_ping", lambda timeout_s=2.0: None)
    row = health.check()
    assert row.state == "fail"
    assert _parts(row) == ("The slots server does not answer", None, None)

    # Server answering, matching pid -> ok.
    monkeypatch.setattr(wezterm, "watcher_ping", lambda timeout_s=2.0: {
        "pid": 200, "wrapper_pid": 100, "started": 10.0,
        "server_id": "b:200@10000", "mux_alive": True})
    monkeypatch.setattr(health, "expected_pid", lambda: (100, "the supervisor's"))
    assert health.check().state == "ok"

    # Pid mismatch -> fail.
    monkeypatch.setattr(health, "expected_pid", lambda: (999, "the supervisor's"))
    row = health.check()
    assert row.state == "fail"
    assert _parts(row) == ("The slots server that answers is not the one slots expects", None,
                           None)

    # No expected pid -> warn.
    monkeypatch.setattr(health, "expected_pid", lambda: (None, "no supervisor"))
    row = health.check()
    assert row.state == "warn"
    assert _parts(row) == ("A slots server answers, but slots cannot tell whether it is the "
                           "one it expects", None, None)

    # Mux dead -> fail.
    monkeypatch.setattr(wezterm, "watcher_ping", lambda timeout_s=2.0: {
        "pid": 200, "wrapper_pid": 100, "started": 10.0,
        "server_id": "b:200@10000", "mux_alive": False})
    row = health.check()
    assert row.state == "fail"
    assert _parts(row) == ("The slots server runs, but the WezTerm mux server it holds has "
                           "stopped", None, None)


def test_health_wezterm_fails_on_a_socket_path_too_long(monkeypatch):
    monkeypatch.setattr(support, "system", lambda *a: support.WINDOWS)

    def too_long():
        raise wezterm.SocketTooLong("C:/long/wezterm.sock is 200 UTF-8 bytes")

    monkeypatch.setattr(wezterm, "reserved_socket", too_long)
    row = health.check()
    assert (row.state, row.detail) == ("fail", "C:/long/wezterm.sock is 200 UTF-8 bytes")
    assert _parts(row) == ("The path of the slots server's socket is too long for this "
                           "system", "Set a shorter MOXI_HOME or MOXI_SLOTS_RUNTIME_DIR", None)


def test_doctor_rows_wezterm_covers_every_windows_check(fence, monkeypatch):
    monkeypatch.setattr(support, "system", lambda *a: support.WINDOWS)
    monkeypatch.setattr(wezterm, "windows_build_number", lambda: 19045)
    exe, mux = _make_fake_wezterm(fence.short / "wbin")
    record("wezterm", str(exe))
    record("wezterm_mux_server", str(mux))
    wezterm.ensure_configs(shell="cmd.exe", default_cwd="/home/you")
    places.runtime_dir(create=True)
    monkeypatch.setattr(server, "supervised", lambda: True)
    monkeypatch.setattr(server, "unit_state",
                        lambda: SimpleNamespace(state="active", log=None, pid=100))
    pinged: list[tuple[str, float]] = []

    def fake_ping(endpoint, *, timeout_s=1.0):
        pinged.append((endpoint, timeout_s))
        return {"ok": True}

    monkeypatch.setattr(worker, "_worker_ping", fake_ping)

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
            return subprocess.CompletedProcess(argv, 0, _help_output(argv).encode(), b"")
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
    assert "its unit is active" in rows["server mode"].detail
    assert rows["socket"].state == "ok"
    assert rows["ipc"].state == "ok" and "1 worker endpoint" in rows["ipc"].detail
    assert [ep for ep, _ in pinged] == ["run-1"]
    assert all(0 < timeout_s <= wezterm.WORKER_PING_TIMEOUT_S for _, timeout_s in pinged)
    assert rows["configs"].state == "ok"
    assert rows["shell"].state == "ok"
    assert rows["run worker"].state == "warn" and "slot 1" in rows["run worker"].detail
    assert _parts(rows["run worker"]) == (
        "A slot's run worker has stopped",
        "Nothing needs doing now: the next respawn in that slot makes a fresh run worker tab",
        None)
    assert rows["jobs"].state == "warn" and "build" in rows["jobs"].detail
    assert _parts(rows["jobs"]) == (
        "A job's worker has stopped, but its record and tab are kept",
        "List the jobs, which clears the kept records and their tabs",
        pasted_line(["moxi", "slots", "jobs"]))
    assert rows["home tabs"].state == "warn" and "slot 1" in rows["home tabs"].detail
    assert _parts(rows["home tabs"]) == (
        "A slot's home tab is gone",
        "Make slot 1 again with moxi slots remove 1 --force, then moxi slots create 1. "
        "Removing a slot ends whatever runs in it", None)
    assert rows["run ends"].state == "warn" and "failed home move" in rows["run ends"].detail
    assert _parts(rows["run ends"]) == (
        "Slots could not bring a window back to its slot's home tab after a run",
        f"See each failure, and why, in {places.hooks_log()}", None)

    # Below ConPTY build fails system row.
    monkeypatch.setattr(wezterm, "windows_build_number", lambda: 17134)
    row = wezterm.windows_system_row()
    assert row.state == "fail"
    assert _parts(row) == (
        f"This Windows is too old for slots, which needs Windows 10 build "
        f"{wezterm.CONPTY_MIN_BUILD} or newer",
        f"Upgrade to Windows 10 build {wezterm.CONPTY_MIN_BUILD} or newer", None)


def _doctor_world(fence, monkeypatch, *, run=None, info=True):
    """A set-up native Windows home for the doctor: WezTerm and its mux server recorded,
    configs written, a private runtime directory, a supervised server whose unit is
    active, and slot 1 with run worker endpoint `run-1`."""
    monkeypatch.setattr(support, "system", lambda *a: support.WINDOWS)
    monkeypatch.delenv("COMSPEC", raising=False)
    monkeypatch.setattr(wezterm, "windows_build_number", lambda: 19045)
    exe, mux = _make_fake_wezterm(fence.short / "wbin")
    record("wezterm", str(exe))
    record("wezterm_mux_server", str(mux))
    wezterm.ensure_configs(shell="cmd.exe", default_cwd="/home/you")
    places.runtime_dir(create=True)
    sid = "b1:200@10000"
    monkeypatch.setattr(wezterm, "version",
                        lambda p, **kw: wezterm.Version(f"wezterm {wezterm.FLOOR_TEXT}", ok=True))
    monkeypatch.setattr(wezterm, "watcher_ping", lambda timeout_s=2.0: {
        "pid": 200, "wrapper_pid": 100, "started": 10.0,
        "server_id": sid, "mux_alive": True} if info else None)
    monkeypatch.setattr(wezterm, "_proc_alive", lambda ref: True)
    monkeypatch.setattr(paths, "script", lambda name: fence.short / name)
    monkeypatch.setattr(doctor, "server_mode_row",
                        lambda: Row(places.MODULE, "server mode", "ok",
                                    "supervised by Task Scheduler"))
    monkeypatch.setattr(server, "supervised", lambda: True)
    monkeypatch.setattr(server, "unit_state",
                        lambda: SimpleNamespace(state="active", log=None, pid=100))
    monkeypatch.setattr(worker, "_worker_ping", lambda endpoint, *, timeout_s=1.0: {"ok": True})

    def fake_run(argv, timeout_s, env, stdin_data=None):
        if "--help" in argv:
            return subprocess.CompletedProcess(argv, 0, _help_output(argv).encode(), b"")
        return subprocess.CompletedProcess(argv, 0, b"[]", b"")

    monkeypatch.setattr(wezterm, "_run", fake_run if run is None else run)
    registry.write(Registry(rows={
        1: SlotRow(created=10.0,
                   backend=BackendRow(kind="wezterm", server=sid, window_id="1",
                                      home_tab_id="1", home_pane_id="1",
                                      worker_endpoint="run-1",
                                      worker_proc=ProcRef(555, 10.0))),
    }))


def _doctor() -> dict[str, Row]:
    return _by_name(list(wezterm.doctor_rows_wezterm()))


@pytest.mark.parametrize(("by", "words", "command"), [
    (settings.SETUP_BY, SETUP_WORDS, INSTALL_AGAIN),
    ("test", HAND_SET_WORDS, UNSET_WEZTERM),
])
def test_doctor_wezterm_row_says_try_again_or_could_not_run_for_an_unanswered_probe(
        fence, monkeypatch, by, words, command):
    def timeout_run(argv, timeout_s, env, stdin_data=None):
        raise subprocess.TimeoutExpired(argv, timeout_s)

    _doctor_world(fence, monkeypatch, run=timeout_run, info=False)
    record("wezterm", settings.current()["wezterm"], by=by)
    row = _doctor()["wezterm"]
    assert row.state == "warn" and "try again" in row.detail and "missing" not in row.detail
    assert _parts(row) == ("WezTerm did not answer in time, so slots could not check what it "
                           "can do", "Check slots again",
                           pasted_line(["moxi", "doctor", "slots"]))

    def oserror_run(argv, timeout_s, env, stdin_data=None):
        raise PermissionError("access is denied")

    monkeypatch.setattr(wezterm, "_run", oserror_run)
    row = _doctor()["wezterm"]
    assert row.state == "fail" and "could not be run" in row.detail
    assert "missing" not in row.detail
    assert _parts(row) == ("Slots could not ask the recorded WezTerm what it can do",
                           words, command)

    monkeypatch.setattr(wezterm, "_run", _help_run(omit="--no-paste"))
    row = _doctor()["wezterm"]
    assert row.state == "fail" and "send-text --no-paste" in row.detail
    assert _parts(row) == ("The recorded WezTerm lacks commands or options slots needs",
                           NEWER_WORDS, None)


@pytest.mark.parametrize(("by", "words", "command"), [
    (settings.SETUP_BY, SETUP_WORDS, INSTALL_AGAIN),
    ("test", HAND_SET_WORDS, UNSET_WEZTERM),
])
def test_doctor_wezterm_row_says_which_fault_its_recorded_path_has(
        fence, monkeypatch, by, words, command):
    _doctor_world(fence, monkeypatch)
    record("wezterm", "wezterm.exe")
    row = _doctor()["wezterm"]
    assert row.state == "fail" and "not recorded" in row.detail
    assert _parts(row) == ("Slots has no record of where WezTerm is", SETUP_WORDS,
                           INSTALL_AGAIN)
    record("wezterm", str(fence.short / "gone" / "wezterm.exe"), by=by)
    row = _doctor()["wezterm"]
    assert row.state == "fail" and "not an executable file" in row.detail
    assert _parts(row) == ("The WezTerm that slots recorded can no longer be run", words, command)
    exe, _ = _make_fake_wezterm(fence.short / "wbin")
    record("wezterm", str(exe), by=by)
    monkeypatch.setattr(wezterm, "version",
                        lambda p, **kw: wezterm.Version("wezterm 20200101-000000", ok=False))
    row = _doctor()["wezterm"]
    assert row.state == "fail" and "20200101" in row.detail
    assert _parts(row) == (f"Slots needs WezTerm {wezterm.FLOOR_TEXT} or newer, and the "
                           "WezTerm it recorded is not", NEWER_WORDS, None)

    monkeypatch.setattr(wezterm, "version", lambda p, **kw: wezterm.Version(
        f"{p} --version gave no answer within 5 s", ok=False, ran=False))
    row = _doctor()["wezterm"]
    assert row.state == "fail" and "gave no answer" in row.detail
    assert _parts(row) == ("The WezTerm that slots recorded did not answer when asked its "
                           "version", words, command)


def test_a_wezterm_that_does_not_answer_its_version_is_told_from_one_too_old(monkeypatch):
    def timed_out(argv, timeout_s, env, stdin_data=None):
        raise subprocess.TimeoutExpired(argv, timeout_s)

    def refused(argv, timeout_s, env, stdin_data=None):
        raise PermissionError("access is denied")

    def exited(argv, timeout_s, env, stdin_data=None):
        return subprocess.CompletedProcess(argv, 1, b"", b"broken")

    def old(argv, timeout_s, env, stdin_data=None):
        return subprocess.CompletedProcess(argv, 0, b"wezterm 20200101-000000-abc", b"")

    for run in (timed_out, refused, exited):
        monkeypatch.setattr(wezterm, "_run", run)
        found = wezterm.version("C:/w/wezterm.exe")
        assert (found.ok, found.ran) == (False, False)
    monkeypatch.setattr(wezterm, "_run", old)
    found = wezterm.version("C:/w/wezterm.exe")
    assert (found.ok, found.ran) == (False, True)


def test_doctor_wezterm_row_hands_on_the_settings_own_fix(fence, monkeypatch):
    _doctor_world(fence, monkeypatch)

    def unreadable():
        raise ConfigError("C:/c/slots.toml", None, "it is not TOML", "correct the file")

    monkeypatch.setattr(settings, "current", unreadable)
    rows = _doctor()
    row = rows["wezterm"]
    assert (row.state, row.problem, row.fix) == ("fail", "Slots' settings cannot be read",
                                                 "correct the file")
    assert (row.fix_words, row.fix_command) == (None, None)


def test_doctor_keeps_checking_when_the_windows_shell_setting_cannot_be_read(fence, monkeypatch):
    _doctor_world(fence, monkeypatch)

    def unreadable():
        raise ConfigError("C:/c/slots.toml", None, "it is not TOML", "correct the file")

    monkeypatch.setattr(settings, "windows_shell", unreadable)
    rows = _doctor()
    row = rows["shell"]
    assert row.state == "fail" and "it is not TOML" in row.detail
    assert (row.problem, row.fix) == ("Slots' settings cannot be read, so no slot's home tab "
                                      "can start", "correct the file")
    assert (row.fix_words, row.fix_command) == (None, None)
    row = rows["registry"]
    assert row.state == "fail" and "it is not TOML" in row.detail
    assert row.problem == ("Slots cannot compare its record with the server because its "
                           "settings cannot be read")
    assert row.fix == "correct the file"
    assert rows["holds"].state == "ok"
    assert rows["run ends"].state == "ok"


def test_doctor_mux_server_row_reads_the_recorded_path(fence, monkeypatch):
    _doctor_world(fence, monkeypatch)
    assert _doctor()["mux server"].state == "ok"
    record("wezterm_mux_server", str(fence.short / "gone" / "wezterm-mux-server.exe"))
    row = _doctor()["mux server"]
    assert row.state == "fail" and "not an executable" in row.detail
    assert _parts(row) == ("Slots has no record of where WezTerm's mux server is",
                           SETUP_WORDS, INSTALL_AGAIN)


def test_doctor_shell_row_says_a_windows_shell_is_not_found(fence, monkeypatch):
    _doctor_world(fence, monkeypatch)
    assert _doctor()["shell"].state == "ok"
    missing = fence.short / "no" / "pwsh.exe"
    record("windows_shell", str(missing))
    row = _doctor()["shell"]
    assert row.state == "fail" and "not found" in row.detail and str(missing) in row.detail
    assert _parts(row) == (
        "The shell set for slots' home tabs cannot be started, so no home tab starts",
        "Unset windows_shell, so slots uses COMSPEC, then cmd.exe, or set it to the full path "
        "of a program with moxi config set slots windows_shell PATH",
        pasted_line(["moxi", "config", "unset", "slots", "windows_shell"]))


def test_doctor_shell_row_warns_when_slots_cannot_see_the_shells_programs(
        fence, monkeypatch):
    _doctor_world(fence, monkeypatch)
    shell = fence.short / "nu.exe"
    shell.write_text("#!/bin/sh\n", encoding="utf-8")
    shell.chmod(0o755)
    record("windows_shell", str(shell))

    row = _doctor()["shell"]

    assert row.state == "warn"
    assert str(shell) in row.detail
    assert "starts programs slots can't see" in row.detail
    assert "every home tab reads busy" in row.detail
    assert "--force" in row.detail
    assert _parts(row) == (
        "Slots cannot see what the home shell runs, so every home tab reads busy",
        "Set windows_shell to the full path of cmd.exe, PowerShell or another shell slots can "
        "read, with moxi config set slots windows_shell PATH. Until then a slot is only "
        "removed with --force, which ends whatever runs in it", None)


def _doctor_home_tabs_with_read(fence, monkeypatch, home_read, *, comspec=None):
    panes_json = json.dumps([
        {"window_id": 1, "tab_id": 1, "pane_id": 7, "workspace": "moxi-slot-1",
         "tab_title": wezterm.HOME_TITLE, "title": "person-set title",
         "size": {"cols": 80, "rows": 24}},
    ])

    def fake_run(argv, timeout_s, env, stdin_data=None):
        if "--help" in argv:
            return subprocess.CompletedProcess(argv, 0, _help_output(argv).encode(), b"")
        if "list-clients" in argv:
            return subprocess.CompletedProcess(argv, 0, b"[]", b"")
        if "list" in argv:
            return subprocess.CompletedProcess(argv, 0, panes_json.encode(), b"")
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    _doctor_world(fence, monkeypatch, run=fake_run)
    if comspec is not None:
        monkeypatch.setenv("COMSPEC", comspec)
    calls = []

    def unknown(server_now, pane_ids, shell):
        calls.append((server_now, tuple(pane_ids), shell))
        return {"7": home_read}

    monkeypatch.setattr(wezterm, "read_homes", unknown)
    return _doctor()["home tabs"], calls


def test_doctor_home_tabs_row_gives_an_unmatched_pane_both_ways_out(fence, monkeypatch):
    row, calls = _doctor_home_tabs_with_read(
        fence,
        monkeypatch,
        wezterm.HomeRead(
            idle=False,
            why="no process in the mux server carries pane 7",
            unmatched=True,
        ),
    )
    assert row.state == "warn"
    assert "slot 1: no process in the mux server carries pane 7" in row.detail
    assert calls and calls[-1][0] == ServerNow(200, 10.0, "b1:200@10000")
    assert calls[-1][1:] == (("7",), "cmd.exe")
    assert _parts(row) == (
        "Slots cannot find a slot's home shell",
        "If slot 1's home shell has exited, make the slot again with moxi slots remove 1 "
        "--force, then moxi slots create 1, which ends whatever runs in it. If WEZTERM_PANE "
        "was changed in that shell, set it back to 7", None)


def test_doctor_home_tabs_row_reads_comspec(fence, monkeypatch):
    comspec = r"C:\Windows\system32\cmd.exe"
    row, calls = _doctor_home_tabs_with_read(
        fence,
        monkeypatch,
        wezterm.HomeRead(idle=True),
        comspec=comspec,
    )

    shell_row = _doctor()["shell"]

    assert row.state == "ok"
    assert calls[-1][1:] == (("7",), comspec)
    assert shell_row.state == "ok"
    assert shell_row.detail == f"{comspec} (from COMSPEC)"


def test_doctor_home_tabs_row_gives_an_unreadable_read_no_fix(fence, monkeypatch):
    row, _ = _doctor_home_tabs_with_read(
        fence,
        monkeypatch,
        wezterm.HomeRead(idle=False, why="two processes carry pane 7"),
    )
    assert row.state == "warn"
    assert "slot 1: two processes carry pane 7" in row.detail
    assert row.fix is None
    assert _parts(row) == ("Slots could not read what a slot's home shell runs", None, None)


def test_doctor_home_tabs_row_names_busy_children_without_a_fix(fence, monkeypatch):
    row, _ = _doctor_home_tabs_with_read(
        fence,
        monkeypatch,
        wezterm.HomeRead(idle=False, children=("ssh-agent.exe", "helper.exe")),
    )
    assert row.state == "warn"
    assert "slot 1's home shell has child processes" in row.detail
    assert "ssh-agent.exe, helper.exe" in row.detail
    assert "reads busy" in row.detail
    assert row.fix is None
    assert _parts(row) == ("A slot's home shell runs programs of its own, so the slot reads "
                           "busy", None, None)


def test_the_home_tabs_sentence_names_each_fault_or_all_of_them():
    assert wezterm._home_tabs_problem(2, 0, 0, 0) == "The home tabs of some slots are gone"
    assert wezterm._home_tabs_problem(0, 2, 0, 0) == (
        "Slots cannot find the home shells of some slots")
    assert wezterm._home_tabs_problem(0, 0, 3, 0) == (
        "Slots could not read what the home shells of some slots run")
    assert wezterm._home_tabs_problem(0, 0, 0, 2) == (
        "The home shells of some slots run programs of their own, so they read busy")
    assert wezterm._home_tabs_problem(1, 0, 0, 1) == (
        "The home tabs of some slots are gone or cannot be read as idle")
    assert wezterm._home_tabs_words([], []) is None
    assert wezterm._home_tabs_words([2, 5], [(3, "9")]) == (
        "Make each slot whose home tab is gone again, as for slot 2 with moxi slots remove 2 "
        "--force, then moxi slots create 2. Removing a slot ends whatever runs in it. If slot "
        "3's home shell has exited, make the slot again with moxi slots remove 3 --force, "
        "then moxi slots create 3, which ends whatever runs in it. If WEZTERM_PANE was "
        "changed in that shell, set it back to 9")


def test_doctor_server_mode_row_reads_the_supervisors_unit_state(fence, monkeypatch):
    _doctor_world(fence, monkeypatch)
    row = _doctor()["server mode"]
    assert row.state == "ok" and "its unit is active" in row.detail
    monkeypatch.setattr(server, "unit_state",
                        lambda: SimpleNamespace(state="failed", log="C:/x/server.log", pid=None))
    row = _doctor()["server mode"]
    assert row.state == "warn" and "its unit is failed" in row.detail
    assert "C:/x/server.log" in row.detail
    assert _parts(row) == ("The slots server is not running under its supervisor", None, None)
    monkeypatch.setattr(server, "unit_state", lambda: None)
    row = _doctor()["server mode"]
    assert row.state == "warn"
    assert _parts(row) == ("Slots could not read the state of its server's unit", None, None)
    monkeypatch.setattr(server, "unit_state",
                        lambda: SimpleNamespace(state="missing", log=None, pid=None))
    monkeypatch.setattr(server, "editable", lambda: False)
    row = _doctor()["server mode"]
    assert row.state == "warn" and "its unit is missing" in row.detail
    assert _parts(row) == ("The slots server has no unit, so its supervisor does not run it",
                           "Install slots again, which writes the server's unit",
                           INSTALL_AGAIN)
    monkeypatch.setattr(server, "editable", lambda: True)
    row = _doctor()["server mode"]
    assert row.state == "ok" and "an editable install writes no unit" in row.detail


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX modes make the directory shared")
def test_doctor_socket_row_fails_when_the_runtime_dir_is_not_private(fence, monkeypatch):
    _doctor_world(fence, monkeypatch)
    assert _doctor()["socket"].state == "ok"
    places.runtime_dir().chmod(0o755)
    row = _doctor()["socket"]
    assert row.state == "fail" and "not private" in row.detail
    assert _parts(row) == (
        "The folder that holds the slots server's socket is not private to you",
        f"Stop the slots server, which ends every session in every slot, remove "
        f"{places.runtime_dir()}, and start the server again: it makes the folder private",
        None)


def test_doctor_socket_row_fails_on_a_socket_path_too_long(fence, monkeypatch):
    _doctor_world(fence, monkeypatch)
    long = places.runtime_dir() / ("x" * paths.SOCKET_MAX)
    monkeypatch.setattr(places, "wezterm_socket", lambda: long)
    row = _doctor()["socket"]
    assert row.state == "fail" and "UTF-8 bytes" in row.detail
    assert _parts(row) == ("The path of the slots server's socket is too long for this "
                           "system", "Set a shorter MOXI_HOME or MOXI_SLOTS_RUNTIME_DIR", None)


def test_doctor_configs_row_fails_on_a_missing_generated_config(fence, monkeypatch):
    _doctor_world(fence, monkeypatch)
    places.wezterm_gui_conf().unlink()
    row = _doctor()["configs"]
    assert row.state == "fail" and "missing generated config" in row.detail
    assert _parts(row) == ("A WezTerm config that slots writes is missing",
                           "Install slots again, which runs its setup and writes it",
                           INSTALL_AGAIN)
    places.wezterm_server_conf().unlink()
    row = _doctor()["configs"]
    assert _parts(row) == ("The WezTerm configs that slots writes are missing",
                           "Install slots again, which runs its setup and writes them",
                           INSTALL_AGAIN)


def test_doctor_run_worker_row_fails_without_its_script(fence, monkeypatch):
    _doctor_world(fence, monkeypatch)

    def missing(name):
        raise FileNotFoundError(f"{name} is not installed in this environment")

    monkeypatch.setattr(paths, "script", missing)
    row = _doctor()["run worker"]
    assert row.state == "fail" and "is not installed" in row.detail
    assert _parts(row) == ("The program that runs each launch in a slot is not installed",
                           "Install slots again, which puts its programs back", INSTALL_AGAIN)


def test_doctor_run_ends_row_names_writes_and_moves(fence, monkeypatch):
    _doctor_world(fence, monkeypatch)
    log = places.hooks_log()
    files.append_record(log, {"at": time.time(), "slot": 1, "run": "a", "error": "x"})
    [row] = wezterm.run_end_doctor_rows()
    assert _parts(row) == ("Slots could not record how a run ended",
                           f"See each failure, and why, in {log}", None)
    files.append_record(log, {"at": time.time(), "slot": 1, "run": "b", "error": "y"})
    [row] = wezterm.run_end_doctor_rows()
    assert row.problem == "Slots could not record how some runs ended"
    for run in ("c", "d"):
        files.append_record(log, {"at": time.time(), "slot": 1, "run": run, "kind": "move",
                                  "error": "z"})
    [row] = wezterm.run_end_doctor_rows()
    assert "2 failed run-end write(s), 2 failed home move(s)" in row.detail
    assert _parts(row) == ("Slots could not record how some runs ended, nor bring windows back "
                           "to their home tabs",
                           f"See each failure, and why, in {log}", None)
    log.unlink()
    for run in ("e", "f"):
        files.append_record(log, {"at": time.time(), "slot": 1, "run": run, "kind": "move",
                                  "error": "z"})
    [row] = wezterm.run_end_doctor_rows()
    assert row.problem == ("Slots could not bring windows back to their slots' home tabs after "
                           "runs")

    def unreadable(path):
        raise ValueError("line 1 is not JSON")

    monkeypatch.setattr(files, "read_records", unreadable)
    [row] = wezterm.run_end_doctor_rows()
    assert row.state == "warn" and "line 1 is not JSON" in row.detail
    assert _parts(row) == ("Slots cannot read its log of failed run ends and home moves", None,
                           None)


def test_doctor_ipc_row_pings_each_worker_within_a_bound(fence, monkeypatch):
    _doctor_world(fence, monkeypatch)
    monkeypatch.setattr(worker, "_worker_ping", lambda endpoint, *, timeout_s=1.0: None)
    row = _doctor()["ipc"]
    assert row.state == "warn" and "not answering: slot 1" in row.detail
    assert _parts(row) == (
        "A slot's run worker does not answer",
        "Nothing needs doing now: the next launch or respawn in that slot makes a fresh run "
        "worker tab", None)
    reg = registry.read()
    reg.rows[2] = SlotRow(created=10.0, backend=BackendRow(
        kind="wezterm", server="b1:200@10000", window_id="2", home_tab_id="2",
        home_pane_id="2", worker_endpoint="run-2", worker_proc=ProcRef(556, 10.0)))
    registry.write(reg)
    row = _doctor()["ipc"]
    assert _parts(row) == (
        "The run workers of some slots do not answer",
        "Nothing needs doing now: the next launch or respawn in each of those slots makes a "
        "fresh run worker tab", None)

    monkeypatch.setattr(wezterm, "PING_TIMEOUT_S", 0.0)
    monkeypatch.setattr(worker, "_worker_ping",
                        lambda endpoint, *, timeout_s=1.0: pytest.fail("pinged past the bound"))
    row = _doctor()["ipc"]
    assert row.state == "warn" and "not pinged" in row.detail


def _fake_mux(monkeypatch, fence, answers):
    """Record WezTerm, make the live server answer, and send each `wezterm cli` call to
    `answers(args)`, which returns `(code, out, err)`. Returns every call's args."""
    exe, mux = _make_fake_wezterm(fence.short / "wbin")
    record("wezterm", str(exe))
    record("wezterm_mux_server", str(mux))
    monkeypatch.setattr(wezterm, "live_server",
                        lambda timeout_s=2.0: ServerNow(pid=200, start_time=10.0,
                                                        server_id="b1:200@10000"))
    calls: list[list[str]] = []

    def fake_run(argv, timeout_s, env, stdin_data=None):
        args = list(argv[argv.index("--no-auto-start") + 1:])
        calls.append(args)
        code, out, err = answers(args)
        return subprocess.CompletedProcess(argv, code, out.encode(), err.encode())

    monkeypatch.setattr(wezterm, "_run", fake_run)
    return calls


@pytest.mark.parametrize("fails", ["set-tab-title", "list"])
def test_create_slot_removes_the_window_it_made_when_a_later_step_fails(
        fence, monkeypatch, fails):
    def answers(args):
        if args[0] == "spawn":
            return 0, "7\n", ""
        if args[0] == fails:
            return 1, "", "boom"
        if args[0] == "list":
            return 0, "[]", ""
        return 0, "", ""

    calls = _fake_mux(monkeypatch, fence, answers)
    reg = Registry(rows={3: SlotRow(created=1.0)})
    with pytest.raises(TmuxError):
        wezterm.WezTermBackend().create_slot(3, reg)
    assert ["kill-pane", "--pane-id", "7"] in calls
    assert reg.rows[3].backend is None


def test_create_slot_removes_its_workspace_panes_when_spawn_names_none(fence, monkeypatch):
    panes = json.dumps([
        {"window_id": 4, "tab_id": 4, "pane_id": 8, "workspace": "moxi-slot-3",
         "tab_title": "", "title": "cmd.exe", "size": {"cols": 80, "rows": 24}},
        {"window_id": 1, "tab_id": 1, "pane_id": 2, "workspace": "moxi-slot-1",
         "tab_title": "moxi-home", "title": "cmd.exe", "size": {"cols": 80, "rows": 24}},
    ])

    def answers(args):
        if args[0] == "spawn":
            return 0, "", ""
        if args[0] == "list":
            return 0, panes, ""
        return 0, "", ""

    calls = _fake_mux(monkeypatch, fence, answers)
    with pytest.raises(TmuxError):
        wezterm.WezTermBackend().create_slot(3, Registry(rows={3: SlotRow(created=1.0)}))
    kills = [args for args in calls if args[0] == "kill-pane"]
    assert kills == [["kill-pane", "--pane-id", "8"]]


@pytest.mark.parametrize(("fails", "how", "error"), [
    ("kill-pane", "timeout", TryAgain), ("kill-pane", "unrunnable", TmuxError),
    ("list", "timeout", TryAgain), ("list", "unrunnable", TmuxError)])
def test_remove_keeps_a_slot_whose_panes_were_not_closed(fence, monkeypatch, fails, how,
                                                         error):
    from moxi_slots import slots

    panes = json.dumps([
        {"window_id": 1, "tab_id": 1, "pane_id": 1, "workspace": "moxi-slot-1",
         "tab_title": "moxi-home", "title": "cmd.exe", "size": {"cols": 80, "rows": 24}},
    ])
    listed = {"n": 0}

    def answers(args):
        if args[0] == "list":
            listed["n"] += 1
            # The first list is remove's own read of the slots; the next is kill_slot's.
            if fails == "list" and listed["n"] > 1:
                raise (subprocess.TimeoutExpired(args, 1.0) if how == "timeout"
                       else OSError("no such file"))
            return 0, panes, ""
        if args[0] == fails:
            raise (subprocess.TimeoutExpired(args, 1.0) if how == "timeout"
                   else OSError("no such file"))
        return 0, "[]" if args[0] == "list-clients" else "", ""

    _fake_mux(monkeypatch, fence, answers)
    monkeypatch.setattr(support, "system", lambda *a: support.WINDOWS)
    monkeypatch.setattr(backend, "_wezterm_instance", None)
    monkeypatch.setattr(wezterm, "read_homes", lambda server_now, pane_ids, shell: {
        pane_id: wezterm.HomeRead(idle=True) for pane_id in pane_ids
    })
    registry.write(Registry(rows={1: SlotRow(created=1.0, backend=BackendRow(
        kind="wezterm", server="b1:200@10000", window_id="1", home_tab_id="1",
        home_pane_id="1"))}))
    with pytest.raises(error):
        slots.remove([1])
    assert 1 in registry.read().rows


def test_remove_refuses_a_busy_home_and_takes_an_idle_one(fence, monkeypatch):
    from moxi_slots import slots

    panes = json.dumps([
        {"window_id": 1, "tab_id": 1, "pane_id": 1, "workspace": "moxi-slot-1",
         "tab_title": wezterm.HOME_TITLE, "title": "a title slots ignores",
         "size": {"cols": 80, "rows": 24}},
    ])

    def answers(args):
        if args[0] == "list":
            return 0, panes, ""
        return 0, "[]" if args[0] == "list-clients" else "", ""

    _fake_mux(monkeypatch, fence, answers)
    monkeypatch.setattr(support, "system", lambda *a: support.WINDOWS)
    monkeypatch.setattr(backend, "_wezterm_instance", None)
    registry.write(Registry(rows={1: SlotRow(created=1.0, backend=BackendRow(
        kind="wezterm", server="b1:200@10000", window_id="1", home_tab_id="1",
        home_pane_id="1"))}))
    idle = {"value": False}
    monkeypatch.setattr(wezterm, "read_homes", lambda server_now, pane_ids, shell: {
        pane_id: wezterm.HomeRead(
            idle=idle["value"],
            children=() if idle["value"] else ("PING.EXE",),
        )
        for pane_id in pane_ids
    })

    with pytest.raises(Refused, match="not idle"):
        slots.remove([1])
    idle["value"] = True
    assert slots.remove([1]).removed == (1,)
    assert 1 not in registry.read().rows


def test_remove_drops_a_slot_when_no_server_answers_or_its_pane_is_gone(fence,
                                                                       monkeypatch):
    panes = json.dumps([
        {"window_id": 1, "tab_id": 1, "pane_id": 1, "workspace": "moxi-slot-1",
         "tab_title": "moxi-home", "title": "cmd.exe", "size": {"cols": 80, "rows": 24}},
    ])
    gone = {"server": False}

    def answers(args):
        if args[0] == "list":
            return (1, "", "failed to connect to Socket") if gone["server"] else (0, panes, "")
        if args[0] == "kill-pane":
            return 1, "", "pane 1 not found"
        return 0, "", ""

    calls = _fake_mux(monkeypatch, fence, answers)
    be = wezterm.WezTermBackend()
    be.kill_slot(1, Registry())
    assert ["kill-pane", "--pane-id", "1"] in calls
    gone["server"] = True
    calls.clear()
    be.kill_slot(1, Registry())
    assert not any(args[0] == "kill-pane" for args in calls)


def test_move_home_moves_only_to_the_confirmed_recorded_home_pane(fence, monkeypatch):
    panes = json.dumps([
        {"window_id": 1, "tab_id": 1, "pane_id": 1, "workspace": "moxi-slot-1",
         "tab_title": "moxi-home", "title": "cmd.exe", "size": {"cols": 80, "rows": 24}},
        {"window_id": 1, "tab_id": 2, "pane_id": 9, "workspace": "moxi-slot-1",
         "tab_title": "moxi-home", "title": "cmd.exe", "size": {"cols": 80, "rows": 24}},
    ])

    def answers(args):
        return (0, panes, "") if args[0] == "list" else (0, "", "")

    calls = _fake_mux(monkeypatch, fence, answers)
    backend_ = wezterm.WezTermBackend()

    def reg_with(home_pane_id):
        return Registry(rows={1: SlotRow(created=1.0, backend=BackendRow(
            kind="wezterm", server="b1:200@10000", window_id="1", home_tab_id="1",
            home_pane_id=home_pane_id))})

    assert backend_.move_home(1, reg_with("1"))
    assert calls[-1] == ["activate-pane", "--pane-id", "1"]

    # The recorded home pane is gone: a tab the person titled moxi-home takes no move.
    calls.clear()
    assert not backend_.move_home(1, reg_with("5"))
    assert not any(args[0] == "activate-pane" for args in calls)

    # No recorded home pane: no home, nobody moved.
    calls.clear()
    assert not backend_.move_home(1, Registry(rows={1: SlotRow(created=1.0)}))
    assert not any(args[0] == "activate-pane" for args in calls)
