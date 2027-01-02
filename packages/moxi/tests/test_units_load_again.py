"""launchd: the whole put-back of a plist, the mark that it is to be loaded again, and the
restart that loads it again from a detached process of its own (`moxi.units._load_again`).

Every supervisor call goes to `fake_launchctl`, whose state is a file, so the detached
process, started for real, calls the same fake through its `--launchctl` argument. These
run on every system; no test reaches a real supervisor."""

from __future__ import annotations

import json
import os
import plistlib
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest

from fake_launchctl import SharedLaunchctl
from moxi import units
from moxi.units import _apply, _backend, _load_again, _written
from moxi.units._backend import UnitRef
from moxi.units._fence import Fence
from moxi.units._launchd import LaunchdBackend
from moxi.units._types import UnitChange
from moxi_dev.testing import PROC_WAIT_S

pytestmark = pytest.mark.usefixtures("default_home")

GATE = "/opt/moxi/bin/moxi"
LABEL = "moxi.demo.relay"
TESTS = Path(__file__).resolve().parent


@pytest.fixture
def mac(tmp_path, monkeypatch):
    """A LaunchAgents folder, the shared fake launchctl and the backend over both."""
    agents = tmp_path / "LaunchAgents"
    agents.mkdir()
    fake = SharedLaunchctl(tmp_path / "launchctl.json")
    fake.reset()
    backend = LaunchdBackend(agents=agents, uid=501, gate=GATE, runner=fake,
                             launchctl=fake.argv())
    # A label the fake keeps listed is waited for this long here, not the real bound.
    monkeypatch.setattr(_load_again, "UNLOADED_WAIT_S", 0.3)
    monkeypatch.setattr(_load_again, "POLL_S", 0.01)
    with _backend.use(backend):
        yield types.SimpleNamespace(agents=agents, fake=fake, backend=backend, tmp=tmp_path,
                                    fence=Fence("launchd", fake))


def _body(argv=("/opt/relay",), **more) -> dict:
    return {"Label": LABEL, "ProgramArguments": [GATE, "run", "--record", "demo/relay", "--",
                                                 *argv],
            "RunAtLoad": True, **more}


def _recorded(mac, argv=("/opt/relay",), **more) -> tuple[Path, dict]:
    """A daemon written and recorded as Moxi writes it, and loaded."""
    path = mac.agents / f"{LABEL}.plist"
    body = _body(argv, **more)
    text = plistlib.dumps(body).decode()
    path.write_text(text)
    _written.record(UnitChange("demo", "relay", "daemon", "add", None, (path,), text, "test",
                               texts=(text,), entry={"argv": list(argv)},
                               program=tuple(argv)))
    mac.fake.change(loaded={LABEL: {"pid": 77, "args": body["ProgramArguments"]}})
    return path, body


def _edited(mac, path: Path, argv=("/opt/edited",)) -> None:
    """The plist changed outside Moxi, and loaded so."""
    body = _body(argv)
    path.write_bytes(plistlib.dumps(body))
    mac.fake.change(loaded={LABEL: {"pid": 77, "args": body["ProgramArguments"]}})


def _unit(path: Path) -> UnitRef:
    return UnitRef("demo", "relay", "daemon", (LABEL,), (path,))


def _put_back(mac, **kw):
    return units.put_back("demo", "relay", keep=mac.tmp / "keep", **kw)


def _verbs(mac) -> list[str]:
    return [call[1] if call[0] == "launchctl" else call[0] for call in mac.fake.read()["calls"]]


def _mark(mac) -> dict | None:
    return _written.row("demo", "relay").get("load_again")


def _wait_for(check, what: str):
    deadline = time.monotonic() + PROC_WAIT_S
    while time.monotonic() < deadline:
        found = check()
        if found:
            return found
        time.sleep(0.05)
    raise AssertionError(f"{what} did not happen within {PROC_WAIT_S:g} s")


# -- the reading and the whole put-back -------------------------------------------------------

def test_a_plist_rewritten_in_binary_with_the_same_values_is_no_difference(mac):
    path, body = _recorded(mac)
    path.write_bytes(plistlib.dumps(body, fmt=plistlib.FMT_BINARY))
    diff = units.differs("demo", "relay")
    assert diff.ok and diff.files == () and not diff.changed
    assert _verbs(mac) == []  # no mark: no supervisor call


def test_differs_then_the_whole_put_back_then_differs_names_nothing(mac):
    path, body = _recorded(mac)
    changed = {**body, "EnvironmentVariables": {"LEVEL": "9"}}
    path.write_bytes(plistlib.dumps(changed))
    before = units.differs("demo", "relay")
    assert [item.path for item in before.files] == [path]
    assert 'EnvironmentVariables={"LEVEL":"9"}' in before.files[0].now
    assert not any(line.startswith("EnvironmentVariables")
                   for line in before.files[0].recorded)
    without = _put_back(mac)  # the program is the same: without whole, nothing
    assert without.ok and without.restored == () and _mark(mac) is None
    result = _put_back(mac, whole=True)
    assert result.ok and result.restored == (path,)
    assert result.copied == ((path, result.copies[0]),)
    assert plistlib.loads(result.copies[0].read_bytes()) == changed
    assert plistlib.loads(path.read_bytes()) == body
    after = units.differs("demo", "relay")
    assert after.files == () and not after.changed and after.load_again
    assert "bootstrap" not in _verbs(mac) and "bootout" not in _verbs(mac)


def test_the_whole_put_back_of_nothing_differing_copies_and_marks_nothing(mac):
    _recorded(mac)
    result = _put_back(mac, whole=True)
    assert result.ok and result.copies == () and result.restored == ()
    assert _mark(mac) is None and not (mac.tmp / "keep").exists()


def test_a_whole_put_back_whose_copy_fails_changes_nothing(mac):
    path, body = _recorded(mac)
    _edited(mac, path)
    keep = mac.tmp / "keep"
    keep.write_text("a file, not a folder")
    result = _put_back(mac, whole=True)
    assert not result.ok and "keep" in result.problem
    assert plistlib.loads(path.read_bytes())["ProgramArguments"][-1] == "/opt/edited"
    assert _mark(mac) is None


def test_a_whole_put_back_whose_write_fails_names_what_it_did_not_reach(mac, monkeypatch):
    import moxi.files

    path, _ = _recorded(mac)
    _edited(mac, path)
    real = moxi.files.atomic_write
    monkeypatch.setattr(moxi.files, "atomic_write", lambda target, data, **kw: (
        (_ for _ in ()).throw(OSError("read-only")) if target == path
        else real(target, data, **kw)))
    result = _put_back(mac, whole=True)
    assert not result.ok and "read-only" in result.problem
    assert result.left == (path,) and result.restored == () and len(result.copied) == 1


def test_a_plist_that_cannot_be_read_is_a_problem_and_the_act_changes_nothing(mac):
    path, _ = _recorded(mac)
    path.write_bytes(b"<plist><dict><key>Label")
    diff = units.differs("demo", "relay")
    assert not diff.ok and str(path) in diff.problem and diff.files == ()
    result = _put_back(mac, whole=True)
    assert not result.ok and result.copies == () and _mark(mac) is None
    assert path.read_bytes() == b"<plist><dict><key>Label"


def test_a_unit_with_no_write_record_differs_in_nothing(mac):
    diff = units.differs("demo", "relay")
    assert diff.ok and not diff.changed and diff.files == () and not diff.load_again


# -- the mark and the restart -----------------------------------------------------------------

def test_with_no_mark_a_restart_is_kickstart_as_before(mac):
    path, _ = _recorded(mac)
    acted = mac.backend.act("restart", _unit(path), mac.fence)
    assert acted.ok and _verbs(mac) == ["kickstart"]


def test_a_put_back_marks_the_row_and_a_restart_loads_the_plist_again(mac):
    path, body = _recorded(mac)
    _edited(mac, path)
    result = _put_back(mac)  # without whole: a changed program
    assert result.ok and result.restored == (path,)
    mark = _mark(mac)
    assert mark["boot"] == "6F1A2B3C-0000-4000-8000-000000000001"
    assert mark["asid"] == "100008" and len(mark["id"]) == 32
    assert units.differs("demo", "relay").load_again
    acted = mac.backend.act("restart", _unit(path), mac.fence)
    assert acted.ok, acted.lines
    verbs = _verbs(mac)
    assert "kickstart" not in verbs
    assert verbs.index("bootout") < verbs.index("bootstrap")
    assert mac.fake.read()["loaded"][LABEL]["args"] == body["ProgramArguments"]
    assert _mark(mac) is None
    diff = units.differs("demo", "relay")
    assert not diff.load_again and diff.load_try is None


def test_a_restart_whose_bootstrap_fails_keeps_the_mark_and_says_it_is_not_loaded(mac):
    path, _ = _recorded(mac)
    _edited(mac, path)
    _put_back(mac)
    mac.fake.change(fail={"bootstrap": "Bootstrap failed: 5: Input/output error"})
    acted = mac.backend.act("restart", _unit(path), mac.fence)
    assert not acted.ok, acted.lines
    assert any(f"{LABEL} is not loaded" in line for line in acted.lines), acted.lines
    assert LABEL not in mac.fake.read()["loaded"]
    diff = units.differs("demo", "relay")
    assert diff.load_again and diff.load_try is not None and not diff.load_try.ok
    assert "Input/output error" in diff.load_try.answer


def test_already_loaded_right_after_the_bootout_is_a_failure_and_keeps_the_mark(mac):
    path, _ = _recorded(mac)
    _edited(mac, path)
    _put_back(mac)
    mac.fake.change(ghost=True)
    acted = mac.backend.act("restart", _unit(path), mac.fence)
    assert not acted.ok and _mark(mac) is not None
    assert units.differs("demo", "relay").load_try.ok is False


def test_a_turn_on_told_already_loaded_keeps_the_mark(mac):
    path, _ = _recorded(mac)
    _edited(mac, path)
    _put_back(mac)
    acted = mac.backend.act("enable", _unit(path), mac.fence)
    # The job stays listed through the wait for a label on its way out: it stays loaded.
    assert acted.ok and [v for v in _verbs(mac) if v != "print"][-1] == "bootstrap"
    assert _mark(mac) is not None


def test_a_start_that_loads_the_plist_takes_the_mark_off(mac):
    path, _ = _recorded(mac)
    _edited(mac, path)
    _put_back(mac)
    mac.fake.change(loaded={})
    acted = mac.backend.act("start", _unit(path), mac.fence)
    assert acted.ok and _mark(mac) is None


def _change(path: Path, text: str, action: str, **entry) -> UnitChange:
    return UnitChange("demo", "relay", "daemon", action, None, (path,), text, "test",
                      texts=(text,), entry={"argv": ["/opt/relay"], **entry},
                      enabled_before=True, program=("/opt/relay",))


def test_an_install_that_loads_the_plist_takes_the_mark_off(mac):
    path, body = _recorded(mac)
    _edited(mac, path)
    _put_back(mac)
    text = plistlib.dumps({**body, "ThrottleInterval": 2}).decode()
    io = _apply._io(mac.backend, mac.fake, lambda line: None, replace=False)
    mac.backend.apply([_change(path, text, "change")], restart=False, io=io)
    assert not io.failed and "bootstrap" in _verbs(mac)
    assert _mark(mac) is None


def test_an_install_that_writes_the_plist_without_loading_it_keeps_the_mark(mac):
    path, body = _recorded(mac)
    _edited(mac, path)
    _put_back(mac)
    mark = _mark(mac)
    text = plistlib.dumps({**body, "ThrottleInterval": 2}).decode()
    io = _apply._io(mac.backend, mac.fake, lambda line: None, replace=False)
    mac.backend.apply([_change(path, text, "change", upgrade="keep")], restart=False, io=io)
    assert not io.failed and "bootstrap" not in _verbs(mac)
    assert plistlib.loads(path.read_bytes())["ThrottleInterval"] == 2
    assert _mark(mac) == mark


def test_an_upgrades_restart_of_a_daemon_it_did_not_change_loads_it_again(mac):
    path, body = _recorded(mac)
    _edited(mac, path)
    _put_back(mac)
    io = _apply._io(mac.backend, mac.fake, lambda line: None, replace=False)
    mac.backend.apply([_change(path, plistlib.dumps(body).decode(), "keep")], restart=True,
                      io=io)
    assert not io.failed, io.lines
    assert "kickstart" not in _verbs(mac) and "bootstrap" in _verbs(mac)
    assert mac.fake.read()["loaded"][LABEL]["args"] == body["ProgramArguments"]
    assert _mark(mac) is None


def test_a_mark_of_another_login_counts_for_nothing(mac):
    path, _ = _recorded(mac)
    _edited(mac, path)
    _put_back(mac)
    mac.fake.change(asid="100009")
    assert not units.differs("demo", "relay").load_again
    acted = mac.backend.act("restart", _unit(path), mac.fence)
    assert acted.ok and "kickstart" in _verbs(mac) and "bootout" not in _verbs(mac)


@pytest.mark.parametrize("when", ["then", "now"])
def test_a_login_that_cannot_be_read_counts(mac, when):
    path, body = _recorded(mac)
    _edited(mac, path)
    if when == "then":
        mac.fake.change(boot=None)
        _put_back(mac)
        assert _mark(mac)["boot"] is None
        mac.fake.change(boot="6F1A2B3C-0000-4000-8000-000000000002")
    else:
        _put_back(mac)
        mac.fake.change(asid=None)
    assert units.differs("demo", "relay").load_again
    acted = mac.backend.act("restart", _unit(path), mac.fence)
    assert acted.ok and "kickstart" not in _verbs(mac)
    assert mac.fake.read()["loaded"][LABEL]["args"] == body["ProgramArguments"]


# -- the caller gone ---------------------------------------------------------------------------

CALLER = """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from fake_launchctl import SharedLaunchctl
from moxi.units._backend import UnitRef
from moxi.units._fence import Fence
from moxi.units._launchd import LaunchdBackend

state, agents, label, plist = sys.argv[2:6]
fake = SharedLaunchctl(Path(state))
fake.change(kill=os.getpid())
backend = LaunchdBackend(agents=Path(agents), uid=501, runner=fake, launchctl=fake.argv())
unit = UnitRef("demo", "relay", "daemon", (label,), (Path(plist),))
backend.act("restart", unit, Fence("launchd", fake))
print("the caller lived on")
"""


def _caller(mac, path: Path) -> subprocess.CompletedProcess:
    """A restart run by a process the `bootout` ends, as a page's server living inside
    the job is ended by it."""
    script = mac.tmp / "caller.py"
    script.write_text(CALLER)
    return subprocess.run([sys.executable, "-P", str(script), str(TESTS),
                           str(mac.fake.state), str(mac.agents), LABEL, str(path)],
                          capture_output=True, text=True, timeout=PROC_WAIT_S)


def test_a_restart_whose_caller_the_bootout_ends_still_loads_the_plist(mac):
    path, body = _recorded(mac)
    _edited(mac, path)
    _put_back(mac)
    done = _caller(mac, path)
    assert done.returncode != 0 and "lived on" not in done.stdout
    _wait_for(lambda: _mark(mac) is None, "the mark coming off")
    assert mac.fake.read()["loaded"][LABEL]["args"] == body["ProgramArguments"]
    assert units.differs("demo", "relay").load_try is None


def test_a_failed_bootstrap_with_the_caller_gone_is_on_record(mac):
    path, _ = _recorded(mac)
    _edited(mac, path)
    _put_back(mac)
    mac.fake.change(fail={"bootstrap": "Bootstrap failed: 5: Input/output error"})
    done = _caller(mac, path)
    assert done.returncode != 0
    _wait_for(lambda: _written.row("demo", "relay").get("load_tried"), "the outcome")
    diff = units.differs("demo", "relay")
    assert diff.load_again and diff.load_try is not None and not diff.load_try.ok
    assert "Input/output error" in diff.load_try.answer and diff.load_try.at


def test_a_second_put_back_while_the_process_runs_keeps_its_own_mark(mac):
    path, body = _recorded(mac)
    _edited(mac, path)
    _put_back(mac)
    first = _mark(mac)
    go = mac.tmp / "go"
    mac.fake.change(hold=str(go))
    pid, _ = _load_again.launch(mac.backend, module="demo", name="relay", label=LABEL,
                                path=path, mark=first["id"],
                                login=mac.backend.login(mac.fence))
    _wait_for(lambda: mac.fake.read().get("holding"), "the bootstrap waiting")
    path.write_bytes(plistlib.dumps(_body(("/opt/again",))))  # the job stays unloaded
    assert _put_back(mac).ok
    second = _mark(mac)
    assert second["id"] != first["id"]
    go.write_text("")
    tried = _wait_for(lambda: _written.row("demo", "relay").get("load_tried"), "the outcome")
    assert tried["ok"] is True and tried["mark"] == first["id"]
    assert _mark(mac) == second
    assert units.differs("demo", "relay").load_again
    _wait_for(lambda: _ended(pid), "the process ending")


def _ended(pid: int) -> bool:
    from moxi import proc

    try:
        return proc.status(pid) is not None
    except LookupError:
        return True


def test_the_process_calls_only_the_program_it_is_given(mac, tmp_path):
    """The detached process's `--launchctl` is the one way to point it at a fake: given
    `launchctl` itself under a test, the fence's own runner refuses the call, and the
    process ends having called nothing, with the mark kept."""
    path, _ = _recorded(mac)
    _edited(mac, path)
    _put_back(mac)
    mark = _mark(mac)
    record = _written.path()
    calls = mac.fake.read()["calls"]
    done = subprocess.run(
        [sys.executable, "-P", "-m", "moxi.units._load_again", "--record", str(record),
         "--unit", "demo/relay", "--label", LABEL, "--domain", "gui/501", "--plist",
         str(path), "--mark", mark["id"], "--try", "t1", "--boot", "", "--asid", "",
         "--launchctl", json.dumps(["launchctl"])],
        capture_output=True, text=True, timeout=PROC_WAIT_S,
        env={**os.environ, "PATH": str(tmp_path / "nothing")})
    assert done.returncode != 0 and "SupervisorRefused" in done.stderr
    assert mac.fake.read()["calls"] == calls
    assert _mark(mac) == mark
