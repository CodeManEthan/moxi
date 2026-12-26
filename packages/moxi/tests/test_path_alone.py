"""Which processes are Moxi's own, and how a program named without a folder is found in
one on Windows: on `PATH` alone, as on Linux and macOS (`moxi._mark`).

The lookups run in child processes: pytest's process is not one of Moxi's own, so it never
changes. The program is made up (`madeupprog.exe`, a copy of a small system program).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi import _mark

WINDOWS = sys.platform == "win32"
ON_WINDOWS = pytest.mark.skipif(not WINDOWS, reason="the lookup changes on Windows only")
PY = sys.executable
VAR = _mark.PATH_ALONE_ENV
NAME = "madeupprog"

#: What a child reports: each lookup of the program, whether `os.environ` holds the
#: variable, its `PATH`, and whether a child given a copy of `os.environ`, or nothing,
#: holds the variable.
PROBE = textwrap.dedent(r'''
    import asyncio, json, os, shutil, subprocess, sys
    NAME = "madeupprog"
    VAR = "NoDefaultCurrentDirectoryInExePath"
    QUIET = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}

    def bare(**options):
        try:
            subprocess.run([NAME], stdin=subprocess.DEVNULL, **QUIET, **options)
        except OSError:
            return "not found"
        return "ran"

    async def by_exec():
        try:
            child = await asyncio.create_subprocess_exec(NAME, stdin=subprocess.DEVNULL,
                                                         **QUIET)
        except OSError:
            return "not found"
        await child.wait()
        return "ran"

    async def by_shell():
        child = await asyncio.create_subprocess_shell(NAME, stdin=subprocess.DEVNULL,
                                                      **QUIET)
        return "ran" if await child.wait() == 0 else "not found"

    def child_holds(env):
        code = f"import os, sys; sys.exit(3 if {VAR!r} in os.environ else 0)"
        return subprocess.run([sys.executable, "-I", "-c", code], env=env).returncode == 3

    print(json.dumps({
        "which": shutil.which(NAME),
        "which_path": shutil.which(NAME, path=os.environ.get("PATH", "")),
        "none": bare(), "copy": bare(env=dict(os.environ)), "cwd": bare(cwd=os.getcwd()),
        "exec": asyncio.run(by_exec()), "shell": asyncio.run(by_shell()),
        "held": VAR in os.environ, "value": os.environ.get(VAR),
        "path": os.environ.get("PATH"),
        "copy_child": child_holds(dict(os.environ)), "none_child": child_holds(None),
    }))
''')
#: What each lookup answers in a process of Moxi's own when `PATH` doesn't have the program.
ON_PATH_ALONE = {"which": None, "which_path": None, "none": "not found",
                 "copy": "not found", "cwd": "not found", "exec": "not found",
                 "shell": "not found"}


# -- the sign ------------------------------------------------------------------------------

@pytest.mark.parametrize("name, own", [
    ("moxi", True),
    ("moxi.exe", True),
    ("MOXI.EXE", True),
    ("moxi-dev", True),
    ("moxi-comms-adapter.exe", True),
    ("moxi-script.py", True),
    ("moxi-dev-script.pyw", True),
    ("moxi-backup.py", False),
    ("moxi-backup.pyw", False),
    ("moxi.py", False),
    ("moxify", False),
    ("pytest", False),
    ("user_tool.py", False),
])
def test_a_script_is_moxi_s_own_by_its_name(name, own):
    assert _mark.own_script(name) is own


@pytest.mark.parametrize("name, own", [
    ("moxi", True),
    ("moxi.run", True),
    ("moxi_repo.run", True),
    ("moxi_comms.cli", True),
    ("moxify", False),
    ("pytest", False),
    ("backup_tool", False),
])
def test_a_module_run_with_m_is_moxi_s_own_by_its_name(name, own):
    assert _mark.own_module(name) is own


@pytest.mark.parametrize("argv, orig, safe, own", [
    (["/venv/bin/moxi", "modules"], ["/venv/bin/python", "/venv/bin/moxi", "modules"],
     False, True),
    ([os.path.join("venv", "Scripts", "moxi-dev.exe")],
     [os.path.join("venv", "Scripts", "moxi-dev.exe")], False, True),
    (["/w/moxi-backup.py"], ["python3", "/w/moxi-backup.py"], False, False),
    (["/w/user_tool.py"], ["python3", "/w/user_tool.py"], False, False),
    (["/lib/moxi_repo/run.py"], ["python3", "-I", "-m", "moxi_repo.run"], True, True),
    (["/lib/moxi/__main__.py"], ["python3", "-P", "-m", "moxi", "run"], True, True),
    (["/lib/backup_tool.py"], ["python3", "-m", "backup_tool"], False, False),
    (["/lib/pytest/__main__.py"], ["python3", "-m", "pytest"], False, False),
    (["-c"], ["python3", "-P", "-c", "import sys; from moxi.cli import main"], True, True),
    (["-c"], ["python3", "-I", "-c", "import sys\nimport moxi_comms\n"], True, True),
    (["-c"], ["python3", "-X", "utf8", "-P", "-c", "import moxi"], True, True),
    (["-c"], ["python3", "-c", "import moxi"], False, False),
    (["-c"], ["python3", "-P", "-c", "import json"], True, False),
    (["-c"], ["python3", "-P", "-c", "import moxify"], True, False),
    (["-c"], ["python3", "-c", "from multiprocessing.spawn import spawn_main"], False, False),
])
def test_a_process_is_moxi_s_own_by_how_it_started(monkeypatch, argv, orig, safe, own):
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(sys, "orig_argv", orig)
    monkeypatch.setattr(sys, "flags", SimpleNamespace(safe_path=safe))
    assert _mark.own() is own


def test_pytest_s_process_is_not_moxi_s_own():
    assert _mark.own_program is False


# -- PATH ----------------------------------------------------------------------------------

@pytest.mark.parametrize("given, kept", [
    ("{a}", "{a}"),
    ("{sep}{a}{sep}{b}", "{a}{sep}{b}"),
    ("{a}{sep}{sep}{b}", "{a}{sep}{b}"),
    ("{a}{sep}{b}{sep}", "{a}{sep}{b}"),
    ("{a}{sep}.{sep}{b}", "{a}{sep}.{sep}{b}"),
])
def test_path_alone_drops_only_the_empty_entries_of_path(monkeypatch, tmp_path, given, kept):
    put = []
    monkeypatch.setattr(os, "putenv", lambda name, value: put.append((name, value)))
    monkeypatch.delenv(VAR, raising=False)
    words = {"a": str(tmp_path / "a"), "b": str(tmp_path / "b"), "sep": os.pathsep}
    monkeypatch.setenv("PATH", given.format(**words))
    _mark.path_alone()
    assert os.environ["PATH"] == kept.format(**words)
    assert [one for one in put if one[0] == VAR] == [(VAR, _mark.PATH_ALONE_VALUE)]
    assert VAR not in os.environ


def test_path_alone_keeps_a_value_already_there_and_a_missing_path(monkeypatch):
    put = []
    monkeypatch.setattr(os, "putenv", lambda name, value: put.append((name, value)))
    monkeypatch.setenv(VAR, "1")
    monkeypatch.delenv("PATH", raising=False)
    _mark.path_alone()
    assert [one for one in put if one[0] == VAR] == []
    assert os.environ[VAR] == "1" and "PATH" not in os.environ


# -- on Windows, in child processes ---------------------------------------------------------

@pytest.fixture
def places(tmp_path):
    """The folders of a test: `work`, `tools`, which goes on `PATH`, and `own`, for the
    child's own scripts and modules."""
    work, tools, own = tmp_path / "work", tmp_path / "tools", tmp_path / "scripts"
    for made_dir in (work, tools, own):
        made_dir.mkdir()
    system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "whoami.exe"
    shutil.copy(system, work / f"{NAME}.exe")
    return SimpleNamespace(work=work, tools=tools, own=own)


def _env(path: str, **more: str) -> dict[str, str]:
    """This process's environment less the variable, with `path` as `PATH` and the
    system's folders after it."""
    system = os.environ.get("SystemRoot", r"C:\Windows")
    env = {name: value for name, value in os.environ.items() if name.upper() != VAR.upper()}
    env["PATH"] = path + os.pathsep + os.pathsep.join([str(Path(system) / "System32"),
                                                       system])
    env.update(more)
    return env


def _probe(argv: list[str], places, env: dict[str, str]) -> dict:
    done = subprocess.run(argv, cwd=places.work, env=env, capture_output=True, text=True,
                          timeout=120)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def _own_starts(places) -> dict[str, list[str]]:
    """Each kind of start of Moxi's own, running the probe after importing the core."""
    body = "import moxi\n" + PROBE
    (places.own / "moxi_madeupprobe.py").write_text(body, encoding="utf-8")
    script = places.own / "moxi-madeup-script.py"
    script.write_text(body, encoding="utf-8")
    return {"-c": [PY, "-P", "-c", body], "-I -c": [PY, "-I", "-c", body],
            "-m": [PY, "-P", "-m", "moxi_madeupprobe"], "script": [PY, "-P", str(script)]}


@ON_WINDOWS
def test_each_start_of_moxi_s_own_finds_programs_on_path_alone(places):
    env = _env(str(places.tools), PYTHONPATH=str(places.own))
    for kind, argv in _own_starts(places).items():
        seen = _probe(argv, places, env)
        assert {key: seen[key] for key in ON_PATH_ALONE} == ON_PATH_ALONE, kind
        assert seen["held"] is False and seen["copy_child"] is False, kind
        assert seen["none_child"] is True, kind


@ON_WINDOWS
@pytest.mark.parametrize("shape", ["start", "middle", "end"])
def test_an_empty_path_entry_is_dropped_in_a_process_of_moxi_s_own(places, shape):
    tools = str(places.tools)
    sep = os.pathsep
    path = {"start": sep + tools, "middle": tools + sep + sep + tools,
            "end": tools + sep}[shape]
    seen = _probe([PY, "-P", "-c", "import moxi\n" + PROBE], places, _env(path))
    assert {key: seen[key] for key in ON_PATH_ALONE} == ON_PATH_ALONE
    assert "" not in seen["path"].split(sep)


@ON_WINDOWS
def test_a_dot_written_into_path_stays(places):
    seen = _probe([PY, "-P", "-c", "import moxi\n" + PROBE], places,
                  _env(os.pathsep.join([str(places.tools), "."])))
    assert "." in seen["path"].split(os.pathsep)
    assert seen["which"] is not None and seen["none"] == "ran"


@ON_WINDOWS
def test_a_value_the_user_set_stays_and_is_passed_on(places):
    seen = _probe([PY, "-P", "-c", "import moxi\n" + PROBE], places,
                  _env(str(places.tools), **{VAR: "1"}))
    assert seen["held"] is True and seen["value"] == "1" and seen["copy_child"] is True
    assert seen["which"] is None and seen["none"] == "not found"


@ON_WINDOWS
def test_a_child_of_moxi_s_own_that_inherited_the_value_finds_programs_on_path_alone(places):
    inner = "import moxi\n" + PROBE
    outer = ("import subprocess, sys\nimport moxi\n"
             f"sys.exit(subprocess.run([sys.executable, '-P', '-c', {inner!r}]).returncode)")
    seen = _probe([PY, "-P", "-c", outer], places, _env(str(places.tools)))
    assert {key: seen[key] for key in ON_PATH_ALONE} == ON_PATH_ALONE
    assert seen["held"] is False and seen["copy_child"] is False


@ON_WINDOWS
def test_a_program_of_the_user_s_that_imports_the_core_is_unchanged(places):
    body = "import moxi\n" + PROBE
    (places.own / "backup_tool.py").write_text(body, encoding="utf-8")
    script = places.own / "moxi-backup.py"
    script.write_text(body, encoding="utf-8")
    env = _env(str(places.tools) + os.pathsep, PYTHONPATH=str(places.own))
    for kind, argv in {"script": [PY, str(script)], "-m": [PY, "-m", "backup_tool"],
                       "-c": [PY, "-c", body]}.items():
        seen = _probe(argv, places, env)
        assert seen["which"] is not None and seen["none"] == "ran", kind
        assert seen["shell"] == "ran" and seen["held"] is False, kind
        assert "" in seen["path"].split(os.pathsep), kind


@ON_WINDOWS
def test_moxi_s_own_starts_give_the_child_a_copy_without_the_value(places):
    code = textwrap.dedent(f'''
        import json, os, subprocess, sys
        import moxi
        from moxi import proc
        holds = [sys.executable, "-I", "-c",
                 "import os, sys; sys.exit(3 if {VAR!r} in os.environ else 0)"]
        out = {{"run": proc.run(holds, timeout_s=60).returncode}}
        child = proc.spawn(holds)
        out["spawn"] = child.wait(60)
        child.lifeline.close()
        tied = proc.tie(holds)
        out["tie"] = tied.wait(60)
        tied.lifeline.close()
        out["copy"] = subprocess.run(holds, env=dict(os.environ)).returncode
        out["none"] = subprocess.run(holds).returncode
        print(json.dumps(out))
    ''')
    seen = _probe([PY, "-P", "-c", code], places, _env(str(places.tools)))
    assert seen == {"run": 0, "spawn": 0, "tie": 0, "copy": 0, "none": 3}
