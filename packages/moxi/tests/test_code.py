from __future__ import annotations

import base64
import csv
import hashlib
import importlib
import importlib.metadata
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
    before = list(sys.meta_path)
    found = Install(tmp_path / "site", monkeypatch)
    found.root.mkdir()
    yield found
    sys.meta_path[:] = before
    for name in tuple(sys.modules):
        if name.startswith("moxi_demo"):
            sys.modules.pop(name, None)


def current(held: code.Held) -> bool:
    return code.look(held)["state"] == "current"


def test_a_changed_loaded_file_is_old(install):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    module = importlib.import_module("moxi_demo")
    held = code.Held()

    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 2\n"})

    assert module.VALUE == 1
    assert code.look(held) | {"since": None} == {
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
        importlib.import_module("moxi_demo.outer" if way == "nested" else "moxi_demo.late")

    if way == "thread":
        thread = threading.Thread(target=load)
        thread.start()
        thread.join()
    elif way == "no-event":
        assert current(held)
        load()
    else:  # Listener and guard entry are ordinary late imports to the observer.
        load()

    assert importlib.import_module("moxi_demo.late").VALUE == 2
    assert current(held)


def test_a_file_loaded_while_the_update_is_written_is_compared(install):
    install.put("moxi-demo", {
        "moxi_demo/__init__.py": "VALUE = 1\n",
        "moxi_demo/late.py": "LATE = 1\n",
    })
    module = importlib.import_module("moxi_demo")
    held = code.Held()
    install.put("moxi-demo", {
        "moxi_demo/__init__.py": "VALUE = 2\n",
        "moxi_demo/late.py": "LATE = 2\n",
    }, age_s=0)

    late = importlib.import_module("moxi_demo.late")
    assert module.VALUE == 1 and late.LATE == 2
    assert code.look(held)["state"] == "unknown"
    record = install.infos["moxi-demo"] / "RECORD"
    then = time.time() - 120
    os.utime(record, (then, then))
    assert code.look(held)["state"] == "old"


def test_two_updates_before_the_first_answer_are_one_comparison(install):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    importlib.import_module("moxi_demo")
    held = code.Held()
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 2\n"}, age_s=0)
    assert code.look(held)["state"] == "unknown"
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 3\n"})
    assert code.look(held)["state"] == "old"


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
    module = importlib.import_module("moxi_demo.late")
    install.put("moxi-demo", {
        "moxi_demo/__init__.py": "",
        "moxi_demo/late.py": "VALUE = 3\n",
    })
    assert module.VALUE == 2
    assert code.look(held)["state"] == "old"


@pytest.mark.parametrize("version", ["1.0", "2.0"])
def test_an_identical_reinstall_is_current(install, version):
    files = {"moxi_demo/__init__.py": "VALUE = 1\n"}
    install.put("moxi-demo", files)
    importlib.import_module("moxi_demo")
    held = code.Held()
    install.put("moxi-demo", files, version=version)
    assert current(held)


def test_a_package_gone_for_half_a_minute_waits_then_counts_as_changed(
        install, monkeypatch):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    importlib.import_module("moxi_demo")
    held = code.Held()
    install.uninstall("moxi-demo")
    clock = iter((100.0, 130.0, 161.0))
    monkeypatch.setattr(code, "_monotonic", lambda: next(clock))
    assert code.look(held)["state"] == "unknown"
    assert code.look(held)["state"] == "unknown"
    assert code.look(held)["state"] == "old"


def test_a_missing_record_that_returns_can_be_current(install):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    importlib.import_module("moxi_demo")
    held = code.Held()
    record, text = install.remove("moxi-demo")
    assert code.look(held)["state"] == "unknown"
    record.write_text(text, encoding="utf-8")
    then = time.time() - 120
    os.utime(record, (then, then))
    assert current(held)


def test_a_process_started_during_an_update_is_old(install, monkeypatch):
    record = install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    os.utime(record, (200.0, 200.0))
    monkeypatch.setattr(proc, "identity", lambda pid: proc.ProcId(pid, 100.0))
    held = code.Held()
    assert code.look(held)["state"] == "old"


def test_process_and_record_times_too_close_to_order_are_unknown(install, monkeypatch):
    record = install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    os.utime(record, (102.0, 102.0))
    monkeypatch.setattr(proc, "identity", lambda pid: proc.ProcId(pid, 100.0))
    answer = code.look(code.Held())
    assert answer["state"] == "unknown"
    assert "too close to order" in answer["why"]


def test_an_unreadable_process_start_is_unknown(install, monkeypatch):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"})
    monkeypatch.setattr(proc, "identity", lambda pid: None)
    answer = code.look(code.Held())
    assert answer["state"] == "unknown"
    assert "start time" in answer["why"]


def test_record_comparison_runs_away_from_import_and_answer_threads(install, monkeypatch):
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
        entered.set()
        assert release.wait(2)
        return rediscover(self, names, wall, monotonic)

    monkeypatch.setattr(code.Held, "_rediscover", blocked)
    importer = threading.get_ident()
    assert importlib.import_module("moxi_demo.late").VALUE == 2
    assert entered.wait(2)

    answers = []
    answerer = threading.Thread(target=lambda: answers.append(code.look(held)))
    answerer.start()
    time.sleep(0.02)
    assert answerer.is_alive()
    release.set()
    answerer.join(2)
    assert not answerer.is_alive()
    assert answers[0]["state"] == "current"
    assert compared_on and importer not in compared_on and answerer.ident not in compared_on


def test_an_editable_install_is_unknown(install):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 1\n"}, editable=True)
    answer = code.look(code.Held())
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
        assert code.look(held)["state"] == "old"
    finally:
        sys.modules.pop(module.__name__, None)


def test_the_finder_never_changes_an_import_result(install):
    install.put("moxi-demo", {"moxi_demo/__init__.py": "VALUE = 7\n"})
    held = code.Held()
    assert sys.meta_path[0] is held._finder
    assert importlib.import_module("moxi_demo").VALUE == 7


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
    assert importlib.import_module("moxi_demo").VALUE == 9
    answer = code.look(held)
    assert answer["state"] == "unknown" and "finder" in answer["why"]
