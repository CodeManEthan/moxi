"""The stable command and terminal pieces of the Codex window."""

import os
import sys
import threading
import time

import pytest

from conftest import write_config
from moxi_turns import doctor
from moxi_turns.codex_window import RESTORE_SCREEN, WindowSession, ready_wait_s, window_argv


def test_window_attaches_to_the_hosts_socket_and_thread():
    assert window_argv("/bin/codex", "thread-1", "/run/app.sock") == [
        "/bin/codex", "-c", "check_for_update_on_startup=false", "resume",
        "thread-1", "--remote", "unix:///run/app.sock",
    ]


def test_the_window_passes_the_command_line_only_on_the_direct_spawn(monkeypatch):
    prepared = ["cmd.exe", "/d", "/s", "/c", '"inner"']
    monkeypatch.setattr(
        "moxi_turns.codex_window.window_argv",
        lambda binary, thread_id, socket_path: list(prepared),
    )
    seen = []

    def fake_spawn(argv, **kwargs):
        seen.append((list(argv), kwargs.get("windows_command")))
        return type("Proc", (), {"pid": 4})()

    monkeypatch.setattr("moxi_turns.codex_window.moxi_proc.spawn", fake_spawn)
    monkeypatch.setattr("moxi_turns.codex_window.Terminal.save", lambda self: None)
    monkeypatch.setattr("moxi_turns.codex_window.os.ttyname", lambda fd: "/dev/pts/9",
                        raising=False)
    monkeypatch.setattr(
        "moxi_turns.procs.shutil.which",
        lambda cmd, mode=os.F_OK, path=None: r"C:\Windows\System32\cmd.exe"
        if cmd == "cmd.exe" else None,
    )

    class Generation:
        thread_id = "thread-1"

    class Host:
        app_socket = "/run/app.sock"

    direct = WindowSession(Host(), binary="custom.cmd", cwd="/", env={}, fd=0)
    direct.spawn(Generation())
    assert seen[0] == (prepared, " ".join(prepared))

    other = WindowSession(Host(), binary="custom.cmd", cwd="/", env={}, fd=7)
    other.spawn(Generation())
    assert seen[1][1] is None
    assert seen[1][0][-len(prepared):] == prepared


def test_terminal_restore_leaves_the_alternate_screen_and_shows_the_cursor():
    assert RESTORE_SCREEN == b"\x1b[?1049h\x1b[?1049l\x1b[?25h"


def test_ready_wait_prints_once_and_gives_up_with_current_reason():
    class Host:
        generation = None

        @staticmethod
        def give_up_reason():
            return "resume settings differ"

        def window_failed(self, reason):
            self.failed = reason

    host = Host()
    said = []
    window = WindowSession(host, binary="codex", cwd="/", env={}, ready_wait=0.01,
                           fd=99, say=said.append)
    assert window._wait_ready() is None
    assert len(said) == 1 and "waiting for the Codex thread" in said[0]
    assert host.failed == "resume settings differ"


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows: the Codex window runs on a terminal (termios), which "
                           "Windows lacks, and turns' Codex host doesn't run there")
def test_exited_window_checks_generation_before_calling_it_operator_close():
    class Generation:
        ready = threading.Event()
        ended = threading.Event()
        thread_id = "thread-1"

    Generation.ready.set()

    class Host:
        generation = Generation()

        def generation_answers(self, generation, timeout):
            self.checked = (generation, timeout)
            return False

        def drop_generation(self, generation):
            self.dropped = generation
            session._stop.set()

        def window_closed(self, status):
            raise AssertionError("a lost generation is not an operator close")

    class SyntheticWindowSession(WindowSession):
        def spawn(self, generation):
            return type("Window", (), {"exit_code": 0})()

        def poll(self, window):
            return True

        def reap(self, window):
            pass

        def end(self, window):
            pass

    host = Host()
    session = SyntheticWindowSession(host, binary="codex", cwd="/", env={}, fd=99)
    session.run()
    assert host.checked[0] is host.generation
    assert host.dropped is host.generation


class _NeverReady:
    generation = None

    @staticmethod
    def give_up_reason():
        return "the thread never loaded"

    def window_failed(self, reason):
        self.failed = reason


def _waited(said) -> float:
    window = WindowSession(_NeverReady(), binary="codex", cwd="/", env=None, fd=99,
                           say=said.append)
    started = time.monotonic()
    assert window._wait_ready() is None
    assert window.host.failed == "the thread never loaded"
    return time.monotonic() - started


@pytest.mark.parametrize("written", [1, 0])
def test_codex_ready_wait_s_bounds_the_wait_and_the_line_names_it(turns_env, written):
    write_config(turns_env, f"[codex]\nready_wait_s = {written}\n")
    said: list[str] = []
    took = _waited(said)
    assert 0.9 <= took < 3
    assert said == ["waiting for the Codex thread to be ready (up to 1s, "
                    "codex.ready_wait_s; Ctrl-C stops)"]
    assert ready_wait_s() == (1, None if written == 1 else 0)
    rows = [r for r in doctor.check() if r.name == "codex.ready_wait_s"]
    if written == 1:
        assert rows == []
    else:
        (row,) = rows
        assert row.state == "warn"
        assert row.detail == "codex.ready_wait_s is written as 0 and read as 1"


def test_codex_ready_wait_s_defaults_to_180(turns_env):
    assert ready_wait_s() == (180, None)
