"""A one-off job in the user's desktop session (`moxi.units.start_in_session`,
`has_session`), driven through a stand-in `launchctl`; nothing here runs a real one."""

from __future__ import annotations

import os
import plistlib
import time

import pytest

from moxi import units
from moxi.units import _backend, _session
from moxi.units._launchd import LaunchdBackend

pytestmark = pytest.mark.usefixtures("default_home")

UID = 501
DOMAIN = f"gui/{UID}"


class Launchctl:
    """The `gui/<uid>` domain as far as these calls go: `loaded` maps a label to its pid
    (None once its run ended); `refuse` makes a bootstrap fail; `no_domain` makes `print`
    fail, as it does with no one logged in at the desktop."""

    def __init__(self):
        self.loaded: dict[str, int | None] = {}
        self.calls: list[tuple[str, ...]] = []
        self.refuse = False
        self.no_domain = False

    def __call__(self, cmd, *, env=None, timeout=None):
        args = tuple(cmd[1:])
        self.calls.append(args)
        verb = args[0]
        if verb == "print":
            if self.no_domain:
                return _done(113, "", "Could not find domain for user gui: 501")
            lines = [f"\t\t{pid or '-'}\t0\t{label}" for label, pid in self.loaded.items()]
            return _done(0, "gui/501 = {\n\tservices = {\n" + "\n".join(lines)
                         + "\n\t}\n}\n")
        if verb == "bootstrap":
            if self.refuse:
                return _done(5, "", "Bootstrap failed: 5: Input/output error")
            with open(args[2], "rb") as fh:
                self.loaded[plistlib.load(fh)["Label"]] = 4242
            return _done(0)
        if verb == "bootout":
            self.loaded.pop(args[1].rsplit("/", 1)[1], None)
            return _done(0)
        raise AssertionError(f"unexpected launchctl {args}")


def _done(code, out="", err=""):
    from types import SimpleNamespace

    return SimpleNamespace(returncode=code, stdout=out, stderr=err)


@pytest.fixture
def mac(tmp_path):
    ctl = Launchctl()
    with _backend.use(LaunchdBackend(agents=tmp_path / "agents", uid=UID, runner=ctl)):
        yield ctl


def test_a_job_is_written_private_and_bootstrapped_into_the_desktop_session(mac, tmp_path):
    job = units.start_in_session("launcher-r1", ["/bin/waiter", "r1"],
                                 env={"PATH": "/usr/bin"}, cwd=str(tmp_path),
                                 output=str(tmp_path / "r1.log"))
    assert job.label == "moxi.session.launcher-r1"
    assert job.plist.parent == _session.jobs_dir()
    if os.name != "nt":
        assert job.plist.stat().st_mode & 0o777 == 0o600
    body = plistlib.loads(job.plist.read_bytes())
    assert body["ProgramArguments"] == ["/bin/waiter", "r1"]
    assert body["EnvironmentVariables"] == {"PATH": "/usr/bin"}
    assert body["WorkingDirectory"] == str(tmp_path)
    assert body["StandardOutPath"] == body["StandardErrorPath"] == str(tmp_path / "r1.log")
    assert body["RunAtLoad"] is True and body["AbandonProcessGroup"] is True
    assert "KeepAlive" not in body
    assert mac.calls[-1] == ("bootstrap", DOMAIN, str(job.plist))


def test_ended_jobs_are_booted_out_and_removed_at_the_next_start(mac, tmp_path):
    first = units.start_in_session("a", ["x"], env={}, cwd=str(tmp_path),
                                   output=str(tmp_path / "a.log"))
    running = units.start_in_session("b", ["x"], env={}, cwd=str(tmp_path),
                                     output=str(tmp_path / "b.log"))
    mac.loaded[first.label] = None
    _written_ago(first.plist, _session.START_GRACE_S + 1)
    _written_ago(running.plist, _session.START_GRACE_S + 1)
    units.start_in_session("c", ["x"], env={}, cwd=str(tmp_path),
                           output=str(tmp_path / "c.log"))
    assert ("bootout", f"{DOMAIN}/{first.label}") in mac.calls
    assert not first.plist.exists() and running.plist.exists()


def test_a_job_not_yet_spawned_is_left_at_the_next_start(mac, tmp_path):
    waiting = units.start_in_session("a", ["x"], env={}, cwd=str(tmp_path),
                                     output=str(tmp_path / "a.log"))
    mac.loaded[waiting.label] = None
    units.start_in_session("b", ["x"], env={}, cwd=str(tmp_path),
                           output=str(tmp_path / "b.log"))
    assert ("bootout", f"{DOMAIN}/{waiting.label}") not in mac.calls
    assert waiting.plist.exists()


def _written_ago(path, seconds):
    then = time.time() - seconds
    os.utime(path, (then, then))


def test_a_refused_bootstrap_raises_with_the_supervisors_words(mac, tmp_path):
    mac.refuse = True
    with pytest.raises(units.SessionStartFailed, match="Input/output error") as raised:
        units.start_in_session("a", ["x"], env={}, cwd=str(tmp_path),
                               output=str(tmp_path / "a.log"))
    assert isinstance(raised.value, OSError)
    assert not list(_session.jobs_dir().glob("*.plist"))


def test_has_session_reads_the_domain(mac):
    assert units.has_session() is True
    mac.no_domain = True
    assert units.has_session() is False


def test_off_launchd_there_is_no_desktop_session_job(tmp_path, monkeypatch):
    monkeypatch.setattr(_session, "_impl", lambda: None)
    assert units.has_session() is False
    with pytest.raises(units.SessionUnavailable):
        units.start_in_session("a", ["x"], env={}, cwd=str(tmp_path),
                               output=str(tmp_path / "a.log"))


def test_a_name_a_label_cannot_carry_is_refused(mac, tmp_path):
    with pytest.raises(ValueError, match="not a job name"):
        units.start_in_session("../a", ["x"], env={}, cwd=str(tmp_path),
                               output=str(tmp_path / "a.log"))
