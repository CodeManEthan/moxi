from __future__ import annotations

import base64
import csv
import hashlib
import importlib
import importlib.metadata
import math
import os
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest

from moxi import code, proc


def digest(data: bytes) -> str:
    found = hashlib.sha256(data).digest()
    return "sha256=" + base64.urlsafe_b64encode(found).rstrip(b"=").decode()


def import_fake(fullname: str):
    """Import a distribution made by this test, not a project dependency."""
    return importlib.import_module(fullname)


class Install:
    def __init__(self, root: Path, monkeypatch):
        self.root = root
        self.infos: dict[str, Path] = {}
        monkeypatch.syspath_prepend(str(root))
        monkeypatch.setattr(code, "_all_distributions", self.distributions)
        monkeypatch.setattr(code, "_one_distribution", self.distribution)

    def put(self, name: str, files: dict[str, str], *, version: str = "1.0",
            age_s: float = 120.0, editable: bool = False) -> Path:
        normalized = name.replace("-", "_")
        for old in self.root.glob(f"{normalized}-*.dist-info"):
            for child in old.iterdir():
                child.unlink()
            old.rmdir()
        rows = []
        for relpath, text in files.items():
            path = self.root / relpath
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            data = text.encode()
            rows.append(f"{relpath},{digest(data)},{len(data)}")
        info = self.root / f"{normalized}-{version}.dist-info"
        info.mkdir()
        (info / "METADATA").write_text(
            f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n",
            encoding="utf-8")
        if editable:
            (info / "direct_url.json").write_text(
                '{"url":"file:///work","dir_info":{"editable":true}}',
                encoding="utf-8")
        rows.append(f"{info.name}/RECORD,,")
        record = info / "RECORD"
        record.write_text("\n".join(rows) + "\n", encoding="utf-8")
        then = time.time() - age_s
        os.utime(record, (then, then))
        self.infos[code._normalized(name)] = info
        importlib.invalidate_caches()
        return record

    def distributions(self):
        return [importlib.metadata.Distribution.at(info) for info in self.infos.values()]

    def distribution(self, name: str):
        info = self.infos.get(code._normalized(name))
        if info is None or not info.exists():
            raise importlib.metadata.PackageNotFoundError(name)
        return importlib.metadata.Distribution.at(info)

    def remove(self, name: str) -> tuple[Path, str]:
        info = self.infos[code._normalized(name)]
        record = info / "RECORD"
        text = record.read_text(encoding="utf-8")
        record.unlink()
        return record, text

    def uninstall(self, name: str) -> None:
        info = self.infos[code._normalized(name)]
        for child in info.iterdir():
            child.unlink()
        info.rmdir()


@pytest.fixture
def install(tmp_path, monkeypatch):
    psutil_start(monkeypatch, time.time())
    before = list(sys.meta_path)
    found = Install(tmp_path / "site", monkeypatch)
    found.root.mkdir()
    yield found
    sys.meta_path[:] = before
    for name in tuple(sys.modules):
        if name.startswith("moxi_demo"):
            sys.modules.pop(name, None)


def compared(held: code.Held) -> None:
    """Wait for the comparison that runs, if one does."""
    worker = held._comparison
    if worker is not None:
        worker.join(10)
        assert not worker.is_alive()


def test_the_loaded_moxi_files_can_be_grouped(monkeypatch, tmp_path):
    core = types.ModuleType("moxi.sample")
    core.__file__ = str(tmp_path / "moxi" / "sample.py")
    demo = types.ModuleType("moxi_demo")
    demo.__file__ = None
    other = types.ModuleType("outside")
    other.__file__ = str(tmp_path / "outside.py")
    monkeypatch.setattr(sys, "modules", {
        "moxi.sample": core,
        "moxi_demo": demo,
        "outside": other,
    })

    assert code._module_files(moxi_only=True, grouped=True,
                              include_missing=True) == {
        "moxi": (os.path.normcase(tmp_path / "moxi" / "sample.py"),),
        "moxi_demo": (None,),
    }


def settled(held: code.Held) -> dict:
    """The answer once the comparison a look starts has ended."""
    code.look(held)
    compared(held)
    return code.look(held)


def current(held: code.Held) -> bool:
    return settled(held)["state"] == "current"


class Clock:
    """Both of the module's clocks, moved by hand."""

    def __init__(self, monkeypatch):
        self.wall = time.time()
        self.monotonic = 1000.0
        monkeypatch.setattr(code, "_wall_time", lambda: self.wall)
        monkeypatch.setattr(code, "_monotonic", lambda: self.monotonic)

    def pass_s(self, seconds: float) -> None:
        self.wall += seconds
        self.monotonic += seconds


def psutil_start(monkeypatch, when: float | None) -> None:
    """Have the process start read as psutil gives it, at `when` (None: unread)."""
    monkeypatch.setattr(code, "_LINUX", False)
    monkeypatch.setattr(proc, "identity",
                        lambda pid: None if when is None else proc.ProcId(pid, when))


@pytest.fixture
def reads(monkeypatch):
    """One entry for each time a comparison read the installed records."""
    found: list[tuple[str, ...]] = []
    rediscover = code.Held._rediscover

    def counted(self, names, wall, monotonic):
        found.append(names)
        return rediscover(self, names, wall, monotonic)

    monkeypatch.setattr(code.Held, "_rediscover", counted)
    return found


def test_a_changed_loaded_file_is_old(install):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    module = import_fake("moxi_demo")
    held = code.Held()

    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 2\n"})

    assert module.VALUE == 1
    assert settled(held) | {"since": None} == {
        "state": "old", "packages": ["demo"], "since": None, "why": None}


@pytest.mark.parametrize("way", ["listener", "guard", "thread", "nested", "no-event"])
def test_a_file_first_loaded_after_the_update_is_current(install, way):
    install.put("moxi-demo", {
        "moxi_demo/__init__.py": "",
        "moxi_demo/late.py": "VALUE = 1\n",
        "moxi_demo/outer.py": "from . import late\n",
    })
    held = code.Held()
    install.put("moxi-demo", {
        "moxi_demo/__init__.py": "",
        "moxi_demo/late.py": "VALUE = 2\n",
        "moxi_demo/outer.py": "from . import late\n",
    })

    def load():
        import_fake("moxi_demo.outer" if way == "nested" else "moxi_demo.late")

    if way == "thread":
        thread = threading.Thread(target=load)
        thread.start()
        thread.join()
    elif way == "no-event":
        assert current(held)
        load()
    else:  # Listener and guard entry are ordinary late imports to the observer.
        load()

    assert import_fake("moxi_demo.late").VALUE == 2
    assert current(held)


def test_a_file_loaded_while_the_update_is_written_is_compared(install):
    install.put("moxi-demo", {
        "moxi_demo/__init__.py": "VALUE = 1\n",
        "moxi_demo/late.py": "LATE = 1\n",
    })
    module = import_fake("moxi_demo")
    held = code.Held()
    install.put("moxi-demo", {
        "moxi_demo/__init__.py": "VALUE = 2\n",
        "moxi_demo/late.py": "LATE = 2\n",
    }, age_s=0)

    late = import_fake("moxi_demo.late")
    assert module.VALUE == 1 and late.LATE == 2
    assert settled(held)["state"] == "unknown"
    record = install.infos["moxi-demo"] / "RECORD"
    then = time.time() - 120
    os.utime(record, (then, then))
    assert settled(held)["state"] == "old"


def test_two_updates_before_the_first_answer_are_one_comparison(install):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    import_fake("moxi_demo")
    held = code.Held()
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 2\n"}, age_s=0)
    assert settled(held)["state"] == "unknown"
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 3\n"})
    assert settled(held)["state"] == "old"


def test_a_second_update_after_the_first_answer_uses_the_new_baseline(install):
    install.put("moxi-demo", {
        "moxi_demo/__init__.py": "",
        "moxi_demo/late.py": "VALUE = 1\n",
    })
    held = code.Held()
    install.put("moxi-demo", {
        "moxi_demo/__init__.py": "",
        "moxi_demo/late.py": "VALUE = 2\n",
    })
    assert current(held)
    module = import_fake("moxi_demo.late")
    install.put("moxi-demo", {
        "moxi_demo/__init__.py": "",
        "moxi_demo/late.py": "VALUE = 3\n",
    })
    assert module.VALUE == 2
    assert settled(held)["state"] == "old"


@pytest.mark.parametrize("version", ["1.0", "2.0"])
def test_an_identical_reinstall_is_current(install, version):
    files = {"moxi_demo/__init__.py": "VALUE = 1\n"}
    install.put("moxi-demo", files)
    import_fake("moxi_demo")
    held = code.Held()
    install.put("moxi-demo", files, version=version)
    assert current(held)


def test_a_package_gone_for_half_a_minute_waits_then_counts_as_changed(
        install, monkeypatch):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    import_fake("moxi_demo")
    held = code.Held()
    install.uninstall("moxi-demo")
    clock = Clock(monkeypatch)
    assert settled(held)["state"] == "unknown"
    clock.pass_s(30)
    assert settled(held)["state"] == "unknown"
    clock.pass_s(31)
    assert settled(held)["state"] == "old"


def test_a_missing_record_that_returns_can_be_current(install):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    import_fake("moxi_demo")
    held = code.Held()
    record, text = install.remove("moxi-demo")
    assert settled(held)["state"] == "unknown"
    record.write_text(text, encoding="utf-8")
    then = time.time() - 120
    os.utime(record, (then, then))
    assert current(held)


@pytest.mark.parametrize("record_after_start_s", [0.001, 2.0, 5.0])
def test_a_process_started_during_an_update_is_old(
        install, monkeypatch, record_after_start_s):
    record = install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    psutil_start(monkeypatch, 100.0)
    record_mtime = 100.0 + record_after_start_s
    os.utime(record, (record_mtime, record_mtime))
    held = code.Held()
    answer = {"state": "old", "packages": ["demo"], "since": record_mtime,
              "why": None}
    assert code.look(held) == answer

    clock = Clock(monkeypatch)
    clock.pass_s(3600)
    assert code.look(held) == answer
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 2\n"})
    assert settled(held) == answer


@pytest.mark.parametrize("record_before_start_s", [0.0, 0.001])
def test_a_record_at_or_before_process_start_waits_then_is_compared(
        install, monkeypatch, record_before_start_s):
    now = time.time()
    record = install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    record_mtime = now - record_before_start_s
    os.utime(record, (record_mtime, record_mtime))
    psutil_start(monkeypatch, now)
    held = code.Held()
    clock = Clock(monkeypatch)

    assert settled(held)["state"] == "unknown"
    clock.pass_s(61)
    assert settled(held) == {
        "state": "current", "packages": [], "since": None, "why": None}


def test_an_update_after_a_start_within_a_minute_of_another_is_old(install, monkeypatch):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"}, age_s=30)
    import_fake("moxi_demo")
    now = time.time()
    psutil_start(monkeypatch, now)
    held = code.Held()
    clock = Clock(monkeypatch)
    clock.pass_s(600)
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 2\n"}, age_s=-300)
    assert settled(held)["state"] == "old"


def test_an_unreadable_process_start_is_unknown(install, monkeypatch):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    psutil_start(monkeypatch, None)
    answer = code.look(code.Held())
    assert answer["state"] == "unknown"
    assert "start time" in answer["why"]


def stat_line(ticks: int) -> str:
    """A /proc/<pid>/stat line whose command name holds spaces and parentheses."""
    return " ".join(["4242", "(a ) b) (c)", "S", *["0"] * 18, str(ticks), "0", "0"]) + "\n"


@pytest.mark.parametrize("ticks_per_s", [100, 250, 1000])
def test_the_linux_start_is_never_after_the_true_start(ticks_per_s):
    """To a wall time's float precision: every slack in this grid is above a microsecond."""
    boot = 1_700_000_000.123456
    for since_boot in (0.0, 0.004, 0.0099, 12.3456789, 86400.999999):
        for uptime_after in (0.0, 0.0001, 0.00999, 0.5, 3.141592):
            for gap in (0.0, 0.0005):
                true_start = boot + since_boot
                uptime = since_boot + uptime_after
                printed = f"{math.floor(uptime * 100) / 100:.2f} 1.00\n"
                ticks = math.floor(since_boot * ticks_per_s)
                now = true_start + uptime_after - gap
                found = code._linux_start(stat_line(ticks), printed, now, ticks_per_s)
                assert found <= true_start
                assert found >= true_start - (1 / ticks_per_s + 0.01 + gap) - 1e-6


@pytest.mark.parametrize("stat", ["", "4242 (name) S 1 2\n", "4242 (name) " + "x " * 30])
def test_an_unreadable_proc_start_falls_back_to_psutil(monkeypatch, tmp_path, stat):
    (tmp_path / "stat").write_text(stat, encoding="utf-8")
    (tmp_path / "uptime").write_text("503.00 1.00\n", encoding="ascii")
    monkeypatch.setattr(code, "_LINUX", True)
    monkeypatch.setattr(code, "_PROC_STAT", str(tmp_path / "stat"))
    monkeypatch.setattr(code, "_PROC_UPTIME", str(tmp_path / "uptime"))
    monkeypatch.setattr(os, "sysconf", lambda name: 100, raising=False)
    monkeypatch.setattr(proc, "identity", lambda pid: proc.ProcId(pid, 123.0))
    assert code._own_start() == 123.0
    monkeypatch.setattr(code, "_PROC_STAT", str(tmp_path / "missing"))
    assert code._own_start() == 123.0


@pytest.mark.parametrize(("record_after_start_s", "state"), [
    (-0.5, "current"),  # psutil's start, a second early, would call it old
    (-0.005, "old"),    # inside the floor's 10 ms: one restart that wasn't needed
    (0.001, "old"),
])
def test_a_record_is_held_against_the_start_proc_gives_on_linux(
        install, monkeypatch, tmp_path, record_after_start_s, state):
    record = install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    clock = Clock(monkeypatch)
    start = clock.wall - 3.0
    (tmp_path / "stat").write_text(stat_line(500 * 100), encoding="utf-8")
    (tmp_path / "uptime").write_text("503.00 1.00\n", encoding="ascii")
    monkeypatch.setattr(code, "_LINUX", True)
    monkeypatch.setattr(code, "_PROC_STAT", str(tmp_path / "stat"))
    monkeypatch.setattr(code, "_PROC_UPTIME", str(tmp_path / "uptime"))
    monkeypatch.setattr(os, "sysconf", lambda name: 100, raising=False)
    monkeypatch.setattr(proc, "identity", lambda pid: proc.ProcId(pid, start - 0.9))
    record_mtime = start + record_after_start_s
    os.utime(record, (record_mtime, record_mtime))
    held = code.Held()

    if state == "old":
        assert code.look(held) == {"state": "old", "packages": ["demo"],
                                   "since": record_mtime, "why": None}
        return
    assert settled(held)["state"] == "unknown"
    clock.pass_s(61)
    assert settled(held) == {
        "state": "current", "packages": [], "since": None, "why": None}


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc")
def test_a_new_process_reads_its_start_within_a_tick_of_its_fork():
    before = time.time()
    found = subprocess.run(
        [sys.executable, "-c",
         "import time; first = time.time(); from moxi import code;"
         " print(code._own_start(), first)"],
        capture_output=True, text=True, check=True, timeout=60).stdout.split()
    start, first = float(found[0]), float(found[1])
    assert before - 0.05 <= start <= first


def test_an_import_and_a_look_never_wait_for_the_comparison(install, monkeypatch):
    install.put("moxi-demo", {
        "moxi_demo/__init__.py": "",
        "moxi_demo/late.py": "VALUE = 1\n",
    })
    held = code.Held()
    install.put("moxi-demo", {
        "moxi_demo/__init__.py": "",
        "moxi_demo/late.py": "VALUE = 2\n",
    })
    entered = threading.Event()
    release = threading.Event()
    compared_on: list[int] = []
    rediscover = code.Held._rediscover

    def blocked(self, names, wall, monotonic):
        compared_on.append(threading.get_ident())
        threading.Event.set(entered)
        assert release.wait(2)
        return rediscover(self, names, wall, monotonic)

    monkeypatch.setattr(code.Held, "_rediscover", blocked)
    importer = threading.get_ident()
    assert import_fake("moxi_demo.late").VALUE == 2
    assert entered.wait(2)

    answer = code.look(held)
    assert not release.is_set()
    assert answer == {"state": "unknown", "packages": [], "since": None,
                      "why": "a Moxi update is being compared"}

    threading.Event.set(release)
    compared(held)
    assert code.look(held)["state"] == "current"
    assert compared_on and importer not in compared_on


def test_looks_within_the_minute_start_one_read_of_the_records(
        install, monkeypatch, reads):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    import_fake("moxi_demo")
    held = code.Held()
    clock = Clock(monkeypatch)
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 2\n"}, age_s=0)

    for _ in range(10):
        assert settled(held)["state"] == "unknown"
        clock.pass_s(5)
    assert len(reads) == 1

    clock.pass_s(11)
    assert settled(held)["state"] == "old"


def test_a_stamp_that_moves_within_the_minute_is_compared_at_once(
        install, monkeypatch, reads):
    files = {"moxi_demo/__init__.py": "VALUE = 1\n"}
    install.put("moxi-demo", files)
    import_fake("moxi_demo")
    held = code.Held()
    Clock(monkeypatch)
    install.put("moxi-demo", files, age_s=0)
    assert settled(held)["state"] == "unknown"
    assert len(reads) == 1

    install.put("moxi-demo", files, age_s=90)
    assert current(held)
    assert len(reads) > 1


def test_a_comparison_that_fails_is_tried_again_after_a_minute(
        install, monkeypatch, reads):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    import_fake("moxi_demo")
    held = code.Held()
    clock = Clock(monkeypatch)
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 2\n"})
    with monkeypatch.context() as patch:
        patch.setattr(code, "_read_record",
                      lambda dist: (_ for _ in ()).throw(PermissionError("refused")))
        for _ in range(10):
            assert "refused" in settled(held)["why"]
        assert len(reads) == 1
    clock.pass_s(61)
    assert settled(held)["state"] == "old"


def import_absent(*names: str) -> None:
    for name in names:
        with pytest.raises(ModuleNotFoundError):
            import_fake(name)


def test_an_import_of_a_package_not_installed_owes_no_comparison(
        install, monkeypatch, reads):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    held = code.Held()
    clock = Clock(monkeypatch)
    for _ in range(3):
        for name in ("moxi_demo_a", "moxi_demo_b", "moxi_demo_c"):
            import_absent(name)
            assert code.look(held)["state"] == "current"
        clock.pass_s(30)
    assert reads == [] and held._comparison is None


def test_a_package_dir_an_uninstall_left_behind_owes_no_comparison(install, reads):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    held = code.Held()
    (install.root / "moxi_demo_left" / "__pycache__").mkdir(parents=True)
    importlib.invalidate_caches()
    assert import_fake("moxi_demo_left").__file__ is None
    assert code.look(held)["state"] == "current"
    assert reads == []


def test_an_absent_import_during_an_update_changes_nothing_of_its_answer(
        install, monkeypatch):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    import_fake("moxi_demo")
    held = code.Held()
    clock = Clock(monkeypatch)
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 2\n"}, age_s=0)
    import_absent("moxi_demo_absent")
    assert settled(held)["why"] == "a Moxi update may still be being written"
    clock.pass_s(61)
    import_absent("moxi_demo_absent")
    assert settled(held)["state"] == "old"


def test_a_noted_package_that_is_gone_waits_its_minute_when_it_is_asked_for(
        install, monkeypatch):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    install.put("moxi-demo-gone", {"moxi_demo_gone/__init__.py": "VALUE = 1\n"})
    held = code.Held()
    clock = Clock(monkeypatch)
    install.uninstall("moxi-demo-gone")
    (install.root / "moxi_demo_gone" / "__init__.py").unlink()
    (install.root / "moxi_demo_gone").rmdir()
    importlib.invalidate_caches()
    import_absent("moxi_demo_gone")
    assert settled(held)["why"] == "a Moxi update may still be being written"
    clock.pass_s(61)
    # No file of it was loaded, so the process holds nothing old, and it's forgotten.
    assert current(held)
    import_absent("moxi_demo_gone")
    assert code.look(held)["state"] == "current"


def loose(install: Install, *names: str) -> None:
    """Packages whose files are there and whose RECORDs are not."""
    for name in names:
        (install.root / name).mkdir()
        (install.root / name / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
        (install.root / name / "late.py").write_text("LATE = 1\n", encoding="utf-8")
    importlib.invalidate_caches()


@pytest.mark.parametrize("asked_before", [False, True])
def test_files_loaded_before_their_record_wait_for_it(install, monkeypatch, asked_before):
    install.put("moxi-demo", {"moxi_demo/__init__.py": ""})
    held = code.Held()
    clock = Clock(monkeypatch)
    if asked_before:
        import_absent("moxi_demo_new")
    loose(install, "moxi_demo_new")
    module = import_fake("moxi_demo_new")
    assert settled(held)["why"] == "a Moxi update may still be being written"

    files = {"moxi_demo_new/__init__.py": "VALUE = 1\n",
             "moxi_demo_new/late.py": "LATE = 1\n"}
    clock.pass_s(30)
    install.put("moxi-demo-new", files, age_s=-30)
    assert settled(held)["state"] == "unknown"
    clock.pass_s(61)
    assert current(held)
    install.put("moxi-demo-new", files | {"moxi_demo_new/__init__.py": "VALUE = 2\n"})
    assert module.VALUE == 1
    assert settled(held)["packages"] == ["demo-new"]


def test_files_with_no_record_wait_one_minute_and_not_again(install, monkeypatch):
    install.put("moxi-demo", {"moxi_demo/__init__.py": ""})
    loose(install, "moxi_demo_one", "moxi_demo_two")
    held = code.Held()
    clock = Clock(monkeypatch)
    for name in ("moxi_demo_one", "moxi_demo_two"):
        import_fake(name)
        assert settled(held)["state"] == "unknown"
        clock.pass_s(61)
        assert current(held)
    import_fake("moxi_demo_one.late")
    assert current(held)


def test_a_package_installed_after_it_was_asked_for_is_noted_when_loaded(install):
    install.put("moxi-demo", {"moxi_demo/__init__.py": ""})
    held = code.Held()
    import_absent("moxi_demo_later")
    assert code.look(held)["state"] == "current"
    install.put("moxi-demo-later", {"moxi_demo_later/__init__.py": "VALUE = 1\n"})
    module = import_fake("moxi_demo_later")
    assert current(held)
    install.put("moxi-demo-later", {"moxi_demo_later/__init__.py": "VALUE = 2\n"})
    assert module.VALUE == 1
    assert settled(held)["packages"] == ["demo-later"]


@pytest.mark.parametrize("asked", [(), ("moxi_demo_absent",)])
def test_an_editable_install_is_unknown(install, asked):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"}, editable=True)
    held = code.Held()
    import_absent(*asked)
    answer = code.look(held)
    assert answer["state"] == "unknown"
    assert "editable" in answer["why"]


@pytest.mark.parametrize("relpath", ["moxi_demo/a file.py", "moxi_demo/café.py"])
def test_record_paths_with_spaces_and_non_ascii_are_compared(install, relpath):
    install.put("moxi-demo", {relpath: "VALUE = 1\n"})
    module = types.ModuleType("moxi_demo_held")
    module.__file__ = str(install.root / relpath)
    sys.modules[module.__name__] = module
    try:
        held = code.Held()
        install.put("moxi-demo", {relpath: "VALUE = 2\n"})
        assert settled(held)["state"] == "old"
    finally:
        sys.modules.pop(module.__name__, None)


def test_the_finder_never_changes_an_import_result(install):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 7\n"})
    held = code.Held()
    assert sys.meta_path[0] is held._finder
    assert import_fake("moxi_demo").VALUE == 7


def test_importing_code_and_a_plain_command_install_no_finder():
    script = """
import sys
import moxi.code
import moxi.cli
print(sum(type(item).__module__ == 'moxi.code' for item in sys.meta_path))
"""
    result = subprocess.run([sys.executable, "-c", script], check=True,
                            capture_output=True, text=True)
    assert result.stdout.strip() == "0"


@pytest.mark.parametrize("record_exc", [
    OSError("unreadable"),
    csv.Error("malformed"),
    PermissionError("refused"),
])
def test_record_and_finder_faults_are_unknown_and_imports_continue(
        install, monkeypatch, record_exc):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 9\n"})
    read_record = code._read_record
    monkeypatch.setattr(code, "_read_record",
                        lambda dist: (_ for _ in ()).throw(record_exc))
    failed = code.Held()
    assert type(record_exc).__name__ in code.look(failed)["why"]
    monkeypatch.setattr(code, "_read_record", read_record)

    held = code.Held()
    monkeypatch.setattr(code.Held, "_before_load",
                        lambda self, name: (_ for _ in ()).throw(RuntimeError("finder")))
    assert import_fake("moxi_demo").VALUE == 9
    answer = code.look(held)
    assert answer["state"] == "unknown" and "finder" in answer["why"]
