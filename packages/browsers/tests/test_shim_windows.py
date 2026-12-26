"""The Windows PATH shims, run for real: a shim is a copy of the launcher, a program gets
the same words through it from cmd, Windows PowerShell and PowerShell 7 as it gets
without it, whether it is an .exe or an npm-style .cmd with a .ps1 beside it, a
registered store is refused, the exit code and Ctrl+C pass through, the program gets the
environment the command was given, a shim looks programs up on PATH alone, and a shim run
in its own folder, or beside a program of its name, still reaches the one on PATH."""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from moxi_browsers import shim

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows' shims")

#: The words each shell types, as the program should get them.
WORDS = ("https://x.test/?a=1&b=2&c=%41", "50%off", "%PATH%", "a b", 'say "hi"',
         "C:\\dir\\", "x^y", "a|b", "<t>", "!bang!", "")
#: How cmd types each of `WORDS` in a batch file.
CMD_WORDS = ('"https://x.test/?a=1&b=2&c=%%41"', '"50%%off"', '"%%PATH%%"', '"a b"',
             '"say \\"hi\\""', '"C:\\dir\\\\"', '"x^y"', '"a|b"', '"<t>"', '"!bang!"', '""')

_ECHO = r"""
using System;
using System.IO;
using System.Text;
using System.Threading;

class Echo {
    static int Main(string[] args) {
        string outPath = Environment.GetEnvironmentVariable("SHIM_ECHO_OUT");
        StringBuilder text = new StringBuilder();
        foreach (string word in args) {
            text.Append("w");
            text.Append(Convert.ToBase64String(Encoding.UTF8.GetBytes(word)));
            text.Append(" ");
        }
        File.AppendAllText(outPath, text.ToString().TrimEnd() + "\n");
        string envPath = Environment.GetEnvironmentVariable("SHIM_ECHO_ENV");
        if (envPath != null) {
            StringBuilder env = new StringBuilder();
            foreach (System.Collections.DictionaryEntry one in
                     Environment.GetEnvironmentVariables()) {
                string pair = one.Key + "=" + one.Value;
                env.Append(Convert.ToBase64String(Encoding.UTF8.GetBytes(pair)));
                env.Append("\n");
            }
            File.WriteAllText(envPath, env.ToString());
        }
        if (Environment.GetEnvironmentVariable("SHIM_ECHO_WAIT") != null) {
            Console.CancelKeyPress += delegate { Environment.Exit(42); };
            File.WriteAllText(outPath + ".ready", "");
            Thread.Sleep(60000);
            return 1;
        }
        string code = Environment.GetEnvironmentVariable("SHIM_ECHO_EXIT");
        return code == null ? 0 : int.Parse(code);
    }
}
"""

_NPM_CMD = '@ECHO off\r\n"%~dp0\\echo.exe" %*\r\n'
_NPM_PS1 = '& "$PSScriptRoot\\echo.exe" $args\r\nexit $LASTEXITCODE\r\n'

_START = r"""
import ctypes, subprocess, sys
ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)
hidden = subprocess.STARTUPINFO()
hidden.dwFlags |= subprocess.STARTF_USESHOWWINDOW
hidden.wShowWindow = 0
child = subprocess.Popen(sys.argv[1:], creationflags=subprocess.CREATE_NEW_CONSOLE,
                         startupinfo=hidden)
print(child.pid, flush=True)
sys.exit(child.wait())
"""
_CTRL_C = r"""
import ctypes, sys
kernel = ctypes.windll.kernel32
kernel.FreeConsole()
if not kernel.AttachConsole(int(sys.argv[1])):
    sys.exit(f"AttachConsole failed: {ctypes.GetLastError()}")
kernel.SetConsoleCtrlHandler(None, True)
if not kernel.GenerateConsoleCtrlEvent(0, 0):
    sys.exit(f"GenerateConsoleCtrlEvent failed: {ctypes.GetLastError()}")
"""


def _csc() -> Path | None:
    found = Path(os.environ.get("WINDIR", "C:\\Windows"), "Microsoft.NET", "Framework64",
                 "v4.0.30319", "csc.exe")
    return found if found.is_file() else None


@pytest.fixture
def lab(guarded, shim_env, tmp_path):
    """Real programs and the shims written for them, over `guarded`'s account: an argv
    echo `chrome.exe`, an npm-style `playwright-cli.cmd` and `.ps1` that run it, and a
    function that runs a shell script with the shims first on PATH or not."""
    csc = _csc()
    if csc is None:
        pytest.skip("no C# compiler for the echo program")
    source = tmp_path / "echo.cs"
    source.write_text(_ECHO, encoding="utf-8")
    exe_dir, npm_dir = tmp_path / "exe", tmp_path / "npm"
    exe_dir.mkdir()
    npm_dir.mkdir()
    subprocess.run([str(csc), "/nologo", f"/out:{exe_dir / 'chrome.exe'}", str(source)],
                   check=True, capture_output=True, timeout=120)
    shutil.copy(exe_dir / "chrome.exe", npm_dir / "echo.exe")
    (npm_dir / "playwright-cli.cmd").write_text(_NPM_CMD, encoding="utf-8", newline="")
    (npm_dir / "playwright-cli.ps1").write_text(_NPM_PS1, encoding="utf-8", newline="")
    shims = shim.shims_dir(guarded.places)
    system = Path(os.environ.get("SystemRoot", "C:\\Windows"))
    tail = [str(exe_dir), str(npm_dir), str(system / "System32"), str(system),
            str(system / "System32" / "WindowsPowerShell" / "v1.0")]
    pwsh = shutil.which("pwsh")
    if pwsh:
        tail.append(os.path.dirname(pwsh))
    done = shim.install(guarded.places, path=os.pathsep.join([str(shims), *tail]))
    assert {name for name, _ in done.written} == {"chrome", "playwright-cli"}
    out = tmp_path / "words.txt"

    def run(shell, lines, *, shimmed, extra=None, cwd=None, programs=True):
        script = tmp_path / ("run.bat" if shell == "cmd" else "run.ps1")
        script.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8" if shell != "cmd"
                          else "ascii", newline="")
        env = {**shim_env, "PATH": os.pathsep.join([str(shims)] * shimmed
                                                   + (tail if programs else tail[2:])),
               "PATHEXT": ".COM;.EXE;.BAT;.CMD", "SHIM_ECHO_OUT": str(out), **(extra or {})}
        command = (["cmd.exe", "/d", "/c", str(script)] if shell == "cmd" else
                   [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)])
        out.unlink(missing_ok=True)
        ran = subprocess.run(command, env=env, cwd=cwd or tmp_path, capture_output=True,
                             text=True, timeout=120)
        got = [[base64.b64decode(word[1:]).decode("utf-8") for word in line.split()]
               for line in out.read_text(encoding="utf-8").splitlines()] \
            if out.exists() else []
        return ran, got

    run.shims = shims
    run.tail = tail
    run.out = out
    run.pwsh = pwsh
    run.env = shim_env
    return run


def test_a_shim_is_a_copy_of_the_launcher(lab):
    for name in ("chrome", "playwright-cli"):
        assert (lab.shims / f"{name}.exe").read_bytes() == shim.launcher_bytes()
        assert shim.current(lab.shims / f"{name}.exe")
    assert not list(lab.shims.glob("*.cmd")) and not list(lab.shims.glob("*.ps1"))


def test_cmd_gives_the_program_the_same_words_through_the_shim(lab):
    for name in ("chrome", "playwright-cli"):
        line = [f"{name} " + " ".join(CMD_WORDS)]
        _, plain = lab("cmd", line, shimmed=False)
        ran, through = lab("cmd", line, shimmed=True)
        assert through == plain, (name, ran.stderr)
    _, plain = lab("cmd", ["chrome " + " ".join(CMD_WORDS)], shimmed=False)
    assert plain == [list(WORDS)]


@pytest.mark.parametrize("shell", ["powershell", "pwsh"])
def test_powershell_gives_the_program_the_same_words_through_the_shim(lab, shell):
    if shell == "pwsh" and not lab.pwsh:
        pytest.skip("PowerShell 7 isn't on PATH")
    typed = " ".join("'" + word.replace("'", "''") + "'" for word in WORDS)
    for name in ("chrome", "playwright-cli"):
        lines = [f"{name} {typed}"]
        _, plain = lab(shell, lines, shimmed=False)
        ran, through = lab(shell, lines, shimmed=True)
        assert through == plain, (name, ran.stdout, ran.stderr)
    found, _ = lab(shell, ["(Get-Command playwright-cli).Source"], shimmed=True)
    assert Path(found.stdout.strip()) == lab.shims / "playwright-cli.exe"


def test_a_registered_store_is_refused_from_each_shell(lab, guarded):
    store = str(guarded.store)
    ran, got = lab("cmd", [f'chrome "--user-data-dir={store}"', "exit /b %ERRORLEVEL%"],
                   shimmed=True)
    assert ran.returncode == 3 and got == [] and "moxi browsers open NAME URL" in ran.stderr
    quoted = "'" + store.replace("'", "''") + "'"
    ran, got = lab("powershell", [f"playwright-cli --user-data-dir={quoted}",
                                  "exit $LASTEXITCODE"], shimmed=True)
    assert ran.returncode == 3 and got == [] and "--person" in ran.stderr


def test_the_exit_code_passes_through(lab):
    for name in ("chrome", "playwright-cli"):
        ran, got = lab("cmd", [f"{name} x", "exit /b %ERRORLEVEL%"], shimmed=True,
                       extra={"SHIM_ECHO_EXIT": "7"})
        assert ran.returncode == 7 and got == [["x"]], ran.stderr


def _program_env(lab, dump, extra):
    """The environment the echo program got when cmd ran it with `extra`, through the
    shim and without it, each less the PATH its run was given and the mark a Moxi
    program sets for what it starts (`MOXI_STARTED_BY`)."""
    paths = (os.pathsep.join([str(lab.shims), *lab.tail]), os.pathsep.join(lab.tail))
    got = []
    for shimmed in (True, False):
        ran, words = lab("cmd", ["chrome x", "exit /b %ERRORLEVEL%"], shimmed=shimmed,
                         extra={"SHIM_ECHO_ENV": str(dump), **extra})
        assert ran.returncode == 0 and words == [["x"]], ran.stderr
        pairs = [base64.b64decode(line).decode("utf-8").split("=", 1)
                 for line in dump.read_text(encoding="utf-8").split()]
        env = {key.upper(): value for key, value in pairs}
        assert env.pop("PATH") == paths[len(got)]
        env.pop("MOXI_STARTED_BY", None)
        got.append(env)
        dump.unlink()
    return got


def test_the_program_gets_the_env_of_the_command(lab, tmp_path):
    dump = tmp_path / "env.txt"
    setting = shim._PATH_ALONE.upper()
    through, plain = _program_env(lab, dump, {"MADEUP_SETTING": "a b;c=d"})
    assert through == plain and through["MADEUP_SETTING"] == "a b;c=d"
    assert setting not in through
    through, plain = _program_env(lab, dump, {setting: "1"})
    assert through == plain and through[setting] == "1"
    through, plain = _program_env(lab, dump, {setting: "moxi"})
    assert setting not in through and plain[setting] == "moxi"
    assert through == {key: value for key, value in plain.items() if key != setting}


#: Loads the shim by a call: a `-c` text with an import statement of a Moxi package is one
#: of Moxi's own programs, which looks programs up on PATH alone from its start.
_LOOKUP = r"""
import ctypes, importlib, json, os, shutil
before = shutil.which("madeupprog")
shim = importlib.import_module("moxi_browsers.shim")
shim._path_alone()
held = ctypes.create_unicode_buffer(64)
ctypes.windll.kernel32.GetEnvironmentVariableW(shim._PATH_ALONE, held, 64)
print(json.dumps([before, shutil.which("madeupprog"), held.value,
                  os.environ.get(shim._PATH_ALONE), os.environ["PATH"]]))
"""


def test_a_shim_looks_a_program_up_on_path_alone(shim_env, tmp_path):
    here, there = tmp_path / "here", tmp_path / "there"
    here.mkdir()
    there.mkdir()
    (here / "madeupprog.exe").write_bytes(b"")
    path = os.pathsep.join([str(there), "", str(there)])
    env = {key: value for key, value in shim_env.items()
           if key.upper() != shim._PATH_ALONE.upper()}
    ran = subprocess.run([sys.executable, "-P", "-c", _LOOKUP],
                         env={**env, "PATH": path, "PATHEXT": ".COM;.EXE;.BAT;.CMD"},
                         cwd=here, capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    before, after, held, seen, left = json.loads(ran.stdout)
    assert before is not None and (here / before).parent.resolve() == here.resolve()
    assert after is None and held == "moxi" and seen is None
    assert left == os.pathsep.join([str(there), str(there)])
    (there / "madeupprog.exe").write_bytes(b"")
    ran = subprocess.run([sys.executable, "-P", "-c", _LOOKUP],
                         env={**env, "PATH": path, "PATHEXT": ".COM;.EXE;.BAT;.CMD"},
                         cwd=here, capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    assert Path(json.loads(ran.stdout)[1]).parent == there


def _reaches_only_path(lab, run_dir, monkeypatch):
    """Checks in this process that a shim run in `run_dir` finds each real program on PATH
    or none, never one in `run_dir`, before any shim runs there: a shim that found itself
    would start itself again without end."""
    monkeypatch.chdir(run_dir)
    full = os.pathsep.join([str(lab.shims), *lab.tail])
    bare = os.pathsep.join([str(lab.shims), *lab.tail[2:]])
    for name, where in (("chrome", lab.tail[0]), ("playwright-cli", lab.tail[1])):
        found = shim.real_program(name, lab.shims, path=full, pathext=".COM;.EXE;.BAT;.CMD")
        assert found is not None and Path(found).parent == Path(where), (name, found)
        assert shim.real_program(name, lab.shims, path=bare,
                                 pathext=".COM;.EXE;.BAT;.CMD") is None, name


def test_a_shim_run_with_the_shims_dir_as_cwd_reaches_the_real_program(lab, monkeypatch):
    _reaches_only_path(lab, lab.shims, monkeypatch)
    for name in ("chrome", "playwright-cli"):
        # cmd looks in the current folder first, so this runs the shim from there.
        ran, got = lab("cmd", [f"{name} x", "exit /b %ERRORLEVEL%"], shimmed=True,
                       cwd=lab.shims)
        assert ran.returncode == 0 and got == [["x"]], (name, ran.stderr)
        ran, got = lab("cmd", [f"{name} x", "exit /b %ERRORLEVEL%"], shimmed=True,
                       cwd=lab.shims, programs=False)
        assert ran.returncode == shim.NOT_FOUND and got == [], (name, ran.stderr)
        assert "isn't on PATH past the shim folder" in ran.stderr


def test_a_shim_run_beside_a_program_of_its_name_reaches_the_one_on_path(lab, tmp_path,
                                                                         monkeypatch):
    here = tmp_path / "here"
    here.mkdir()
    for name in ("chrome", "playwright-cli"):
        (here / f"{name}.cmd").write_text("@exit /b 99\r\n", encoding="ascii", newline="")
    _reaches_only_path(lab, here, monkeypatch)
    for name in ("chrome", "playwright-cli"):
        # PowerShell runs nothing from the current folder by a bare name: the shim on PATH.
        ran, got = lab("powershell", [f"{name} x", "exit $LASTEXITCODE"], shimmed=True,
                       cwd=here)
        assert ran.returncode == 0 and got == [["x"]], (name, ran.stdout, ran.stderr)
        ran, got = lab("powershell", [f"{name} x", "exit $LASTEXITCODE"], shimmed=True,
                       cwd=here, programs=False)
        assert ran.returncode == shim.NOT_FOUND and got == [], (name, ran.stderr)


def test_ctrl_c_reaches_the_program_and_its_exit_code_comes_back(lab, tmp_path):
    env = {**lab.env, "PATH": os.pathsep.join([str(lab.shims), *lab.tail]),
           "SHIM_ECHO_OUT": str(lab.out), "SHIM_ECHO_WAIT": "1"}
    starter, helper = tmp_path / "start.py", tmp_path / "ctrl_c.py"
    starter.write_text(_START, encoding="utf-8")
    helper.write_text(_CTRL_C, encoding="utf-8")
    # The starter clears the Ctrl+C ignore a session may hand down, so the shim and its
    # program get Ctrl+C in their own console as they would in a person's.
    child = subprocess.Popen([sys.executable, str(starter), str(lab.shims / "chrome.exe"),
                              "wait"], env=env, cwd=tmp_path, stdout=subprocess.PIPE,
                             text=True)
    try:
        shim_pid = int(child.stdout.readline())
        ready = Path(str(lab.out) + ".ready")
        deadline = time.monotonic() + 60
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        assert ready.exists()
        sent = subprocess.run([sys.executable, str(helper), str(shim_pid)],
                              creationflags=subprocess.DETACHED_PROCESS, capture_output=True,
                              text=True, timeout=60)
        assert sent.returncode == 0, sent.stderr
        assert child.wait(timeout=50) == 42
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=30)
        child.stdout.close()
