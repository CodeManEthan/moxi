"""A process of Moxi's own makes no WMI query through `platform`, whoever asks
(`moxi._mark`, No WMI query).

The refusal runs in child processes, since pytest's process must keep the `platform` it
has. On every system a child loads `_mark.py` by its file, without the core, and puts a
stand-in for `_wmi` in place of Windows' own, so the test sees whether `platform` reaches
it. On Windows a real start of Moxi's own asks `platform` every question with the real
`_wmi`'s `exec_query` watched.
"""

from __future__ import annotations

import importlib.metadata
import json
import os
import subprocess
import sys
import textwrap
import tomllib
from pathlib import Path

import pytest

from moxi import _mark

WINDOWS = sys.platform == "win32"
ON_WINDOWS = pytest.mark.skipif(not WINDOWS, reason="Python asks WMI on Windows only")
PY = sys.executable
MARK_FILE = Path(_mark.__file__)

#: A child that loads `_mark.py` alone, puts a stand-in `_wmi` in place, calls
#: `no_wmi()` with `platform` loaded or not (or never, to show the stand-in is reached),
#: then has `platform` ask WMI and reports what happened.
STAND_IN = textwrap.dedent(r'''
    import importlib.util, json, os, sys, types
    step, mark_file = sys.argv[1], sys.argv[2]
    loaded_at_start = "platform" in sys.modules
    spec = importlib.util.spec_from_file_location("mark_alone", mark_file)
    mark = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mark)
    asked = []
    stand_in = types.ModuleType("_wmi")
    def exec_query(text):
        asked.append(text)
        return "Architecture=9\0Manufacturer=Made\0Caption=Up"
    stand_in.exec_query = exec_query
    sys.modules["_wmi"] = stand_in
    if step == "after":
        import platform
    if step != "never":
        mark.no_wmi()
    import platform
    try:
        answer = list(platform._wmi_query("CPU", "Architecture"))
    except OSError:
        answer = "refused"
    os.environ["PROCESSOR_IDENTIFIER"] = "made-up processor"
    print(json.dumps({
        "loaded_at_start": loaded_at_start, "answer": answer,
        "processor": platform._Processor.get_win32(), "asked": asked,
        "wmi_module": "none" if sys.modules.get("_wmi") is None else "a module",
    }))
''')


def _stand_in(step: str) -> dict:
    done = subprocess.run([PY, "-I", "-c", STAND_IN, step, str(MARK_FILE)],
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


# -- the refusal, on every system ----------------------------------------------------------

def test_the_stand_in_is_reached_without_the_refusal():
    seen = _stand_in("never")
    assert seen["loaded_at_start"] is False
    assert seen["answer"] == ["9"] and seen["processor"] == "Up, Made"
    assert seen["asked"] == ["SELECT Architecture FROM Win32_Processor",
                             "SELECT Manufacturer,Caption FROM Win32_Processor"]
    assert seen["wmi_module"] == "a module"


@pytest.mark.parametrize("step", ["before", "after"])
def test_platform_asks_no_wmi_once_refused(step):
    """Before: `platform` isn't loaded yet and finds no `_wmi`, though one was loaded.
    After: `platform` is loaded with the stand-in, and its query is replaced."""
    seen = _stand_in(step)
    assert seen["loaded_at_start"] is False
    assert seen["answer"] == "refused" and seen["asked"] == []
    assert seen["processor"] == "made-up processor"
    assert seen["wmi_module"] == "none"


# -- when note() refuses -------------------------------------------------------------------

#: The module state `note()` sets, put back after each test.
NOTED = ("_noted", "started_by", "start_names", "test_run_pid", "program", "start_env",
         "pytest_frame_at_start", "start_dir", "own_program")


@pytest.mark.parametrize("system, own, refuses", [
    ("win32", True, True),
    ("win32", False, False),
    ("linux", True, False),
    ("darwin", True, False),
])
def test_note_refuses_on_windows_in_a_process_of_moxi_s_own(monkeypatch, system, own,
                                                             refuses):
    for name in NOTED:
        monkeypatch.setattr(_mark, name, getattr(_mark, name))
    monkeypatch.setattr(_mark, "_noted", False)
    monkeypatch.setattr(_mark, "own", lambda: own)
    called = []
    monkeypatch.setattr(_mark, "no_wmi", lambda: called.append("no_wmi"))
    monkeypatch.setattr(_mark, "path_alone", lambda: called.append("path_alone"))
    monkeypatch.setenv(_mark.STARTED_BY_ENV, _mark.program)
    monkeypatch.delenv(_mark.PATH_ALONE_ENV, raising=False)
    monkeypatch.setattr(sys, "platform", system)
    _mark.note()
    assert ("no_wmi" in called) is refuses


# -- the core is in before anything asks -------------------------------------------------

#: The workspace's root, whose pyproject names every package; None outside a checkout.
ROOT = next((root_dir for root_dir in Path(__file__).resolve().parents
             if (root_dir / "pyproject.toml").is_file() and "[tool.uv.workspace]" in
             (root_dir / "pyproject.toml").read_text(encoding="utf-8")), None)


def _console_scripts() -> list[tuple[str, str, str]]:
    """Each console script a package of the workspace declares: `(package, script,
    module)`, in the order the workspace names its members."""
    if ROOT is None:
        return []
    with (ROOT / "pyproject.toml").open("rb") as toml_fh:
        members = tomllib.load(toml_fh)["tool"]["uv"]["workspace"]["members"]
    scripts = []
    for member in members:
        with (ROOT / member / "pyproject.toml").open("rb") as toml_fh:
            project = tomllib.load(toml_fh)["project"]
        for script, target in sorted(project.get("scripts", {}).items()):
            scripts.append((project["name"], script, target.split(":")[0].strip()))
    return scripts


#: A child that traces each question `platform` answers through WMI on Windows, imports
#: a console script's module, and reports each question asked from outside `platform`, by
#: whom, and whether the core had noted this process by then (`moxi._mark.note`). `_wmi`
#: is refused first, so the child itself asks WMI nothing.
ORDER = textwrap.dedent(r'''
    import sys
    sys.modules["_wmi"] = None
    import importlib, json, platform
    asked, inside = [], []

    def traced(name, real):
        def question(*args, **kwargs):
            if inside:
                return real(*args, **kwargs)
            caller = sys._getframe(1).f_globals.get("__name__")
            mark = sys.modules.get("moxi._mark")
            asked.append([name, caller, bool(getattr(mark, "_noted", False))])
            inside.append(name)
            try:
                return real(*args, **kwargs)
            finally:
                inside.pop()
        return question

    for name in ("machine", "node", "platform", "processor", "release", "system",
                 "uname", "version", "win32_ver"):
        setattr(platform, name, traced(name, getattr(platform, name)))
    importlib.import_module(sys.argv[1])
    print(json.dumps(asked))
''')

#: Who may ask before the core is in: the standard `uuid`, which asks `platform.system()`
#: as it is imported off Windows and macOS alone, where `platform` makes no WMI query.
EARLY_OFF_WINDOWS = frozenset({"uuid"})


@pytest.mark.skipif(ROOT is None, reason="no workspace checkout around the tests")
@pytest.mark.parametrize("package, script, module", _console_scripts(),
                         ids=[script for _, script, _ in _console_scripts()])
def test_no_console_script_asks_platform_before_the_core_is_in(package, script, module):
    try:
        importlib.metadata.distribution(package)
    except importlib.metadata.PackageNotFoundError:
        pytest.skip(f"{package} isn't installed here")
    done = subprocess.run([PY, "-I", "-c", ORDER, module], capture_output=True, text=True,
                          timeout=120)
    assert done.returncode == 0, done.stderr
    asked = json.loads(done.stdout.strip().splitlines()[-1])
    early = [one for one in asked if not one[2]
             and not (one[1] in EARLY_OFF_WINDOWS and not WINDOWS)]
    assert early == [], f"{script} ({module})"


def test_the_workspace_s_console_scripts_are_read():
    if ROOT is None:
        pytest.skip("no workspace checkout around the tests")
    assert ("moxi", "moxi", "moxi.cli") in _console_scripts()


# -- on Windows, in real child processes ----------------------------------------------------

#: A probe that watches the real `_wmi.exec_query`, loads the core and `platform` in the
#: order given, asks every question `platform` answers through WMI, and reports them.
WATCHED = textwrap.dedent(r'''
    import json, sys
    import _wmi
    asked = []
    real = _wmi.exec_query
    def watched(text):
        asked.append(text)
        return real(text)
    _wmi.exec_query = watched
    if ORDER == "platform first":
        import platform
    import moxi
    import platform
    answers = {
        "system": platform.system(), "node": platform.node(),
        "machine": platform.machine(), "version": platform.version(),
        "release": platform.release(), "processor": platform.processor(),
        "uname": list(platform.uname()), "win32_ver": list(platform.win32_ver()),
        "platform": platform.platform(),
    }
    print(json.dumps({"asked": asked, "answers": answers,
                      "wmi_refused": "_wmi" in sys.modules and
                                     sys.modules["_wmi"] is None}))
''')


def _watched(tmp_path: Path, order: str) -> dict:
    module = tmp_path / "moxi_madeupwmiprobe.py"
    module.write_text(f"ORDER = {order!r}\n" + WATCHED, encoding="utf-8")
    env = {name: value for name, value in os.environ.items() if name != "PYTHONPATH"}
    env["PYTHONPATH"] = str(tmp_path)
    done = subprocess.run([PY, "-P", "-m", "moxi_madeupwmiprobe"], cwd=tmp_path, env=env,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


@ON_WINDOWS
@pytest.mark.parametrize("order", ["core first", "platform first"])
def test_a_start_of_moxi_s_own_answers_every_question_without_wmi(tmp_path, order):
    seen = _watched(tmp_path, order)
    assert seen["asked"] == [] and seen["wmi_refused"] is True
    answers = seen["answers"]
    assert answers["system"] == "Windows" and answers["uname"][0] == "Windows"
    assert answers["release"] and answers["version"] and answers["machine"]
    assert answers["win32_ver"][0] == answers["release"]
    assert answers["node"] and answers["processor"] and answers["platform"]


@ON_WINDOWS
def test_a_program_of_the_user_s_that_imports_the_core_keeps_platform_s_query(tmp_path):
    code = textwrap.dedent('''
        import json, sys
        import moxi
        import platform
        print(json.dumps({"wmi_refused": "_wmi" in sys.modules and
                          sys.modules["_wmi"] is None,
                          "query": platform._wmi_query.__module__}))
    ''')
    done = subprocess.run([PY, "-c", code], cwd=tmp_path, capture_output=True, text=True,
                          timeout=120)
    assert done.returncode == 0, done.stderr
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    assert seen == {"wmi_refused": False, "query": "platform"}
