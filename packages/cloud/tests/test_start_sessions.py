"""`api.start(how="cli")` hands the session link `claude` printed to sessions' list of cloud
sessions: once, with its source, whatever the end; and never changes the start's result
but for one warning line when sessions refuses or fails. A stand-in `claude` runs on the
private terminal and a stand-in sessions takes the link; nothing starts a real `claude`,
a model or a cloud session."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
import textwrap
from types import SimpleNamespace

import pytest
from moxi import config, modules

from moxi_cloud import api
from moxi_cloud import start as start_mod

IDENTITY = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid"]
POSIX_ONLY = pytest.mark.skipif(
    os.name == "nt", reason="the stand-in claude is a script run by its #! line, which "
                            "Windows doesn't read")
SESSION = f"{start_mod.CODE_URL}/session_01AbCdEfGhIjKlMnOpQr"  # a made-up session


@pytest.fixture(autouse=True)
def _no_keyring(monkeypatch):
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")


def project(tmp_path):
    root = tmp_path / "api"
    (root / "src").mkdir(parents=True)
    for args in (["init", "-q"], ["remote", "add", "origin", "https://github.com/acme/api.git"]):
        subprocess.run(["git", *IDENTITY, *args], cwd=root, check=True, capture_output=True)
    return root


def stand_in(tmp_path, monkeypatch, body: str) -> None:
    """A `claude` first on PATH that runs `body`, with `say(text)` to print."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    script = bin_dir / "claude"
    script.write_text(f"#!{sys.executable}\n" + textwrap.dedent("""\
        import sys, time
        def say(text):
            sys.stdout.write(text)
            sys.stdout.flush()
        """) + textwrap.dedent(body))
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


class Sessions:
    """A stand-in sessions: `found` is what `modules.load("sessions", ...)` gives, and
    `calls` every `cloud_add` it took."""

    def __init__(self, *, is_installed: bool = True, ok: bool = True,
                 raises: BaseException | None = None):
        self.calls: list[tuple[str, dict]] = []
        self.is_installed = is_installed
        self.raises = raises
        self.asked: list[int | None] = []
        self.found = SimpleNamespace(ok=ok, api=SimpleNamespace(cloud_add=self.cloud_add)
                                     if ok else None, reason=None if ok else "too old")

    def cloud_add(self, session, **kw):
        self.calls.append((session, kw))
        if self.raises is not None:
            raise self.raises
        return {"key": "session_01AbCdEfGhIjKlMnOpQr"}


@pytest.fixture
def sessions(monkeypatch):
    """Install a stand-in sessions; a test may replace it with `install(Sessions(...))`."""
    real_load, real_available = modules.load, modules.available
    held: dict[str, Sessions] = {}

    def load(name, *, interface=None):
        if name == "sessions":
            held["now"].asked.append(interface)
            return held["now"].found
        return real_load(name, interface=interface)

    def available(name):
        if name == "sessions":
            return held["now"].is_installed
        return real_available(name)

    monkeypatch.setattr(modules, "load", load)
    monkeypatch.setattr(modules, "available", available)

    def install(made: Sessions) -> Sessions:
        held["now"] = made
        return made

    install(Sessions())
    return install


def start(tmp_path):
    return api.start(root=project(tmp_path), task="go", how="cli")


def without_sessions_lines(found) -> tuple:
    return tuple(line for line in found.lines if line.piece != "sessions")


@POSIX_ONLY
def test_a_link_found_is_handed_over_once_with_its_source(tmp_path, monkeypatch, sessions):
    made = sessions(Sessions())
    stand_in(tmp_path, monkeypatch, f'say("Creating session...\\r\\n{SESSION}\\r\\n")\n')
    found = start(tmp_path)
    assert found.ok and found.code == 0 and found.session == SESSION
    assert made.calls == [(SESSION, {"source": "cloud-cli"})]
    assert made.asked == [start_mod.SESSIONS_INTERFACE] == [18]
    assert without_sessions_lines(found) == found.lines


@POSIX_ONLY
def test_a_link_found_before_a_bad_end_is_handed_over(tmp_path, monkeypatch, sessions):
    made = sessions(Sessions())
    stand_in(tmp_path, monkeypatch, f'say("{SESSION}\\r\\n")\nsys.exit(3)\n')
    found = start(tmp_path)
    assert not found.ok and found.code == 3 and found.session == SESSION
    assert made.calls == [(SESSION, {"source": "cloud-cli"})]


@POSIX_ONLY
def test_a_link_found_before_the_bound_is_handed_over(tmp_path, monkeypatch, sessions):
    made = sessions(Sessions())
    stand_in(tmp_path, monkeypatch, f'say("{SESSION}\\r\\n")\ntime.sleep(30)\n')
    config.set_value("cloud", "cli_wait_s", "2", by="test")
    found = start(tmp_path)
    assert found.code == 1 and found.refused.startswith("cli: claude --cloud did not finish")
    assert found.refused.endswith(f"the session started: {SESSION}")
    assert made.calls == [(SESSION, {"source": "cloud-cli"})]


@POSIX_ONLY
def test_no_link_hands_nothing_over(tmp_path, monkeypatch, sessions):
    made = sessions(Sessions())
    stand_in(tmp_path, monkeypatch, 'say("Creating session...\\r\\n")\n')
    found = start(tmp_path)
    assert found.ok and found.session is None
    assert made.calls == [] and made.asked == []


@POSIX_ONLY
@pytest.mark.parametrize("made", [Sessions(is_installed=False), Sessions(ok=False)],
                         ids=["no-sessions", "older-sessions"])
def test_without_sessions_or_with_an_older_one_nothing_is_said(tmp_path, monkeypatch,
                                                              sessions, made):
    sessions(made)
    stand_in(tmp_path, monkeypatch, f'say("{SESSION}\\r\\n")\n')
    found = start(tmp_path)
    assert found.ok and found.code == 0 and found.session == SESSION
    assert made.calls == []
    assert [line for line in found.lines if line.piece == "sessions"] == []


@POSIX_ONLY
@pytest.mark.parametrize("exc", [ValueError("'x' is not a cloud session id Moxi can pull"),
                                 OSError("made-up: the list can't be written"),
                                 RuntimeError()])
def test_a_raising_sessions_is_one_warning_line(tmp_path, monkeypatch, sessions, exc):
    made = sessions(Sessions(raises=exc))
    stand_in(tmp_path, monkeypatch, f'say("{SESSION}\\r\\n")\n')
    found = start(tmp_path)
    assert found.ok and found.code == 0 and found.session == SESSION
    assert found.refused is None
    assert made.calls == [(SESSION, {"source": "cloud-cli"})]
    said = [line for line in found.lines if line.piece == "sessions"]
    assert len(said) == 1 and said[0].state == api.WARNING
    assert said[0].text.startswith("sessions: the session wasn't recorded for copying (")
    assert (str(exc) or type(exc).__name__) in said[0].text


def test_the_optional_link_and_its_extra_name_sessions():
    from moxi_cloud import module

    assert "sessions" in module.OPTIONAL
