"""The PATH shims: small files named for a browser or its driver that judge each run before
the real program runs.

`NAMES` are the programs a shim may stand in for: `playwright-cli` and the engines'
`chrome`, `chromium`, `chromium-browser`, `google-chrome` and `google-chrome-stable`.
`install(places)` writes one into the shim folder (`shims_dir(places)`, the data folder's
`shims`) for each name whose real program is on PATH past that folder, and leaves the
others out, so that no shim claims a browser that isn't there; a program installed later
needs `moxi browsers shim` again. It removes a shim of its own whose program has gone, and
no other file. On Linux and macOS a shim is a `sh` script that names this Python by its
absolute path, since an agent's PATH may lack Moxi's own folder, and runs
`python -P -m moxi_browsers.shim SHIMS_DIR NAME ARGS`. On Windows it is a copy of the
`moxi-browsers-shim.exe` launcher beside this Python, named `NAME.exe`: the launcher names
its Python by its absolute path too, and hands the program's words on as they came, so no
shell reads them again on the way (`entry`).

`main(argv)` is that run. It finds the real program in the folders PATH names, never the
current folder unless PATH names it, leaving out every entry that is the shim folder by
its real path, so that no shim runs itself (`real_program`); with none, it exits 127 and
says so. It judges the run with the guard's own rules (`guard.judge_program`), for
everyone, the person too, whether or not `guard.profile_open` is on: installing the shims
is the person's own yes. A refusal exits 3 and names `moxi browsers open NAME URL`. When it
can't check (the config can't be read, the account has no home), it says so in one line
on standard error and runs the program, as the guard's `on_error` does. On Linux and macOS
it replaces itself with the program (`exec`), so that the pid, the terminal and signals
stay; on Windows it runs the program with the environment the command was given, ignores
Ctrl+C while it runs and passes its exit code on. A `.cmd` or `.bat` program, as npm's
are, runs through `cmd.exe /d /s /c`, named by its full path (`cmd_exe`), with each word
in double quotes, a double quote in it doubled and a `%` outside the quotes, as `^%`, so
that `cmd.exe` hands the batch file the words it was given.

**What it misses.** A program run by its full path, or by a name the shims don't hold,
reaches no shim. A batch file's own lines may still read a word again where they use it
outside `%*`.
"""

from __future__ import annotations

import ntpath
import os
import signal
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from moxi import exit as codes

#: The programs a shim may stand in for.
NAMES = (
    "chrome",
    "chromium",
    "chromium-browser",
    "google-chrome",
    "google-chrome-stable",
    "playwright-cli",
)
#: The shim folder's name in browsers' data folder.
DIR_NAME = "shims"
#: The line each shim carries, by which `install` knows its own files.
MARKER = "moxi browsers shim:"
#: The console script a Windows shim is a copy of.
LAUNCHER = "moxi-browsers-shim"
#: The exit code of a program that isn't there, as a shell gives it.
NOT_FOUND = 127
#: The open the refusal names.
OPEN = "moxi browsers open NAME URL"

_WINDOWS = sys.platform == "win32"
#: The Windows setting under which a program named without a folder is looked up on PATH
#: alone, and the value this shim gives it.
_PATH_ALONE = "NoDefaultCurrentDirectoryInExePath"
_PATH_ALONE_VALUE = "moxi"


@dataclass(frozen=True)
class Installed:
    """What `install` did: the shim folder, the names written with each real program,
    the names left out, and the files of its own it removed."""

    shims_dir: Path
    written: tuple[tuple[str, str], ...]
    left_out: tuple[str, ...]
    removed: tuple[str, ...]


def shims_dir(places) -> Path:
    """The shim folder: `shims` in browsers' data folder."""
    return Path(places.data_dir) / DIR_NAME


def real_program(name: str, shim_dir, *, path: str | None = None,
                 pathext: str | None = None) -> str | None:
    """The program `name` is on `path` (PATH by default) past every entry that is
    `shim_dir` by its real path, as an absolute path, or None. Only the folders `path`
    names are searched, one by one: never the current folder, unless `path` names it, as
    Windows' own search would; on Windows each takes `name` with each of `pathext`'s
    endings (PATHEXT by default) as well. The shim, `install` and the doctor all read the
    real program here."""
    names = [name]
    if _WINDOWS:
        text = pathext if pathext is not None else os.environ.get("PATHEXT", "")
        exts = [ext for ext in (text or ".COM;.EXE;.BAT;.CMD").split(";") if ext]
        lower = name.lower()
        names = ([name] if any(lower.endswith(ext.lower()) for ext in exts) else []) + [
            name + ext for ext in exts]
    for entry in _entries(path):
        if _same(entry, shim_dir):
            continue
        for one in names:
            candidate = os.path.join(entry, one)
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return os.path.abspath(candidate)
    return None


def install(places, *, path: str | None = None, python: str | None = None) -> Installed:
    """Writes the shims (module doc) and returns what it did. `path` is the PATH searched
    (this process's by default) and `python` the interpreter a `sh` shim names (this
    one). On Windows, with no launcher (`launcher`), it raises `FileNotFoundError` and
    writes nothing."""
    body = launcher_bytes() if _WINDOWS else b""
    shim_dir = shims_dir(places)
    shim_dir.mkdir(parents=True, exist_ok=True)
    python = os.path.abspath(python or sys.executable)
    written, left_out = [], []
    for name in NAMES:
        real = real_program(name, shim_dir, path=path)
        if real is None:
            left_out.append(name)
            continue
        written.append((name, real))
        _write(shim_dir / file_name(name), _body(name, shim_dir, python, body))
    keep = {file_name(name) for name, _ in written}
    removed = []
    for one in sorted(shim_dir.iterdir()):
        if one.name in keep or not ours(one):
            continue
        one.unlink()
        removed.append(one.name)
    return Installed(shim_dir, tuple(written), tuple(left_out), tuple(removed))


def path_lines(shim_dir, *, windows: bool | None = None) -> list[tuple[str, str]]:
    """`(where, line)` pairs: the line that puts `shim_dir` first on PATH, for each place
    this system's shells read one from."""
    text = os.fspath(shim_dir)
    if not (_WINDOWS if windows is None else windows):
        quoted = "'" + text.replace("'", "'\\''") + "'"
        return [("your shell's profile (~/.profile, ~/.bashrc or ~/.zshrc)",
                 f'export PATH={quoted}:"$PATH"')]
    ps = "'" + text.replace("'", "''") + "'"
    return [("PowerShell's $PROFILE", f"$env:PATH = {ps} + ';' + $env:PATH"),
            ("your Windows user PATH, from PowerShell",
             "[Environment]::SetEnvironmentVariable('Path', " + ps + " + ';' + "
             "[Environment]::GetEnvironmentVariable('Path', 'User'), 'User')")]


def first_on_path(shim_dir, *, path: str | None = None) -> bool:
    """Whether `shim_dir` is the first entry of `path` (PATH by default)."""
    entries = _entries(path)
    return bool(entries) and _same(entries[0], shim_dir)


# --- a run ---------------------------------------------------------------------------------

def main(argv: Sequence[str] | None = None) -> int:
    """One shim's run: `SHIMS_DIR NAME ARGS` (module doc)."""
    words = list(sys.argv[1:] if argv is None else argv)
    if len(words) < 2:
        print("moxi browsers shim: usage: python -m moxi_browsers.shim SHIMS_DIR NAME ARGS",
              file=sys.stderr)
        return codes.USAGE
    shim_dir, name, args = words[0], words[1], words[2:]
    real = real_program(name, shim_dir)
    if real is None:
        print(f"moxi browsers shim: {name} isn't on PATH past the shim folder {shim_dir}; "
              "it may have been removed since the shims were written. Run `moxi browsers "
              "shim` again to update them.", file=sys.stderr)
        return NOT_FOUND
    reason = _judge(name, args)
    if reason is not None:
        print(f"{reason}\nA registered profile opens through `{OPEN}`, and the person's "
              f"own through `{OPEN} --person`.", file=sys.stderr)
        return codes.REFUSED
    return run(real, args)


def entry() -> int:
    """The `moxi-browsers-shim` console script, run as a Windows shim's copy of it: the
    shim folder and the name come from the copy's own path."""
    if _WINDOWS:
        _path_alone()
    me = Path(sys.argv[0])
    if me.stem.casefold() == LAUNCHER:
        print(f"moxi browsers shim: {LAUNCHER} runs as a copy named for a program; "
              "`moxi browsers shim` writes them", file=sys.stderr)
        return codes.USAGE
    return main([os.fspath(me.parent), me.stem, *sys.argv[1:]])


def _path_alone() -> None:
    """Has this process look up a program named without a folder on PATH alone, as on
    Linux and macOS, and leaves the environment the real program gets as the command gave
    it: a `_PATH_ALONE` of this shim's value that came from above leaves `os.environ`; with
    none there now, the setting goes into this process alone (`os.putenv`), so `os.environ`
    and so the real program never hold it, while one the person set stays and is passed on;
    and PATH loses its empty entries. `entry` calls it on Windows."""
    if os.environ.get(_PATH_ALONE) == _PATH_ALONE_VALUE:
        del os.environ[_PATH_ALONE]
    if _PATH_ALONE not in os.environ:
        os.putenv(_PATH_ALONE, _PATH_ALONE_VALUE)
    path = os.environ.get("PATH")
    if path is not None and "" in path.split(os.pathsep):
        os.environ["PATH"] = os.pathsep.join(entry for entry in path.split(os.pathsep)
                                             if entry)


def account_places():
    """The account's places the run is judged on; a test replaces it."""
    from .places import of_account

    return of_account()


def _judge(name: str, args: list[str]) -> str | None:
    from . import caller, guard

    try:
        found = caller.find()
        session = found.session if isinstance(found, caller.AgentSession) else None
    except Exception:  # noqa: BLE001 - no session found is no holder
        session = None
    try:
        return guard.judge_program(name, args, env=os.environ, cwd=os.getcwd(),
                                   session=session, places=account_places())
    except Exception as exc:  # noqa: BLE001 - can't check: say so and run, as on_error does
        print(f"moxi browsers shim: can't check this {name} run ({exc}); running it "
              "unchecked", file=sys.stderr)
        return None


def run(real: str, args: Sequence[str]) -> int:
    """Runs `real` with `args`: by `exec` on Linux and macOS, as a child on Windows."""
    if not _WINDOWS:
        try:
            os.execv(real, [real, *args])
        except OSError as exc:
            print(f"moxi browsers shim: can't run {real}: {exc}", file=sys.stderr)
            return NOT_FOUND
    command = windows_command(real, args)
    previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        try:
            child = subprocess.Popen(command, env=dict(os.environ))  # noqa: S603 - as asked
        except OSError as exc:
            print(f"moxi browsers shim: can't run {real}: {exc}", file=sys.stderr)
            return NOT_FOUND
        return child.wait()
    finally:
        signal.signal(signal.SIGINT, previous)


def windows_command(real: str, args: Sequence[str]):
    """What Windows runs for `real` and `args`: the argv for a program, or for a `.cmd`
    or `.bat` the one line `cmd.exe /d /s /c` runs (module doc)."""
    if Path(real).suffix.lower() not in (".cmd", ".bat"):
        return [real, *args]
    inner = " ".join(cmd_word(word) for word in (real, *args))
    return f'"{cmd_exe()}" /d /s /c "{inner}"'


def cmd_exe() -> str:
    """`cmd.exe` by its full path, so that Windows never looks for it in the current
    folder: `%ComSpec%` where that is a full path, else System32's under `%SystemRoot%`."""
    spec = os.environ.get("ComSpec", "")
    if ntpath.splitdrive(spec)[0] and ntpath.isabs(spec):
        return spec
    root = os.environ.get("SystemRoot") or "C:\\Windows"
    return ntpath.join(root, "System32", "cmd.exe")


def cmd_word(word: str) -> str:
    """`word` in double quotes for `cmd.exe` and the program a batch file hands it to: a
    double quote doubled, backslashes before one or before the closing quote doubled, and
    each `%` outside the quotes as `^%`, since cmd expands it even inside them."""
    out, slashes = ['"'], 0
    for char in word:
        if char == "\\":
            slashes += 1
            continue
        if char == '"':
            out.append("\\" * (slashes * 2) + '""')
        elif char == "%":
            out.append("\\" * slashes + '"^%"')
        else:
            out.append("\\" * slashes + char)
        slashes = 0
    out.append("\\" * (slashes * 2) + '"')
    return "".join(out)


# --- the files -----------------------------------------------------------------------------

def file_name(name: str) -> str:
    """The file of `name`'s shim: `name` itself, or `name.exe` on Windows."""
    return f"{name}.exe" if _WINDOWS else name


def launcher() -> Path:
    """The `moxi-browsers-shim.exe` launcher a Windows shim is a copy of: in this Python's
    scripts folder, or beside this Python."""
    import sysconfig

    exe = f"{LAUNCHER}.exe"
    for scripts_dir in (sysconfig.get_path("scripts"), os.path.dirname(sys.executable)):
        if scripts_dir and os.path.isfile(os.path.join(scripts_dir, exe)):
            return Path(scripts_dir, exe)
    raise FileNotFoundError(f"{exe} isn't in this Python's scripts folder "
                            f"({sysconfig.get_path('scripts')}); install moxi-browsers again")


def launcher_bytes() -> bytes:
    """The launcher's bytes (`launcher`)."""
    return launcher().read_bytes()


def _body(name: str, shim_dir: Path, python: str, launcher_body: bytes) -> bytes:
    if _WINDOWS:
        return launcher_body
    return ("#!/bin/sh\n"
            f"# {MARKER} {name}\n"
            f"exec {_sh(python)} -P -m moxi_browsers.shim {_sh(os.fspath(shim_dir))} "
            f"{_sh(name)} \"$@\"\n").encode("utf-8")


def _write(target: Path, body: bytes) -> None:
    from moxi import files

    files.atomic_write(target, body, mode=0o644 if _WINDOWS else 0o755)


def ours(path: Path) -> bool:
    """Whether `path` is a shim file `install` wrote: on Windows an `.exe` named for one of
    `NAMES` (the shim folder is browsers' own), elsewhere one with the marker line."""
    if not path.is_file():
        return False
    if _WINDOWS:
        return path.suffix.lower() == ".exe" and path.stem.casefold() in NAMES
    return MARKER.encode() in _head(path)


def current(path: Path) -> bool:
    """Whether the shim file `path` runs this install's Moxi: on Windows it is a copy of
    this Python's launcher (`launcher`), elsewhere the Python it names is still a file."""
    if _WINDOWS:
        try:
            return path.read_bytes() == launcher_bytes()
        except OSError:
            return False
    for line in _head(path).decode("utf-8", "replace").splitlines():
        if "moxi_browsers.shim" in line and "'" in line:
            return os.path.isfile(line.split("'")[1])
    return False


def _head(path: Path) -> bytes:
    try:
        with path.open("rb") as fh:
            return fh.read(4096)
    except OSError:
        return b""


def _sh(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"


def _entries(path: str | None) -> list[str]:
    text = os.environ.get("PATH", "") if path is None else path
    return [entry for entry in text.split(os.pathsep) if entry]


def _same(entry: str, shim_dir) -> bool:
    try:
        one, two = os.path.realpath(entry), os.path.realpath(os.fspath(shim_dir))
    except (OSError, ValueError):
        return False
    if _WINDOWS or sys.platform == "darwin":
        return os.path.normcase(one).casefold() == os.path.normcase(two).casefold()
    return one == two


__all__ = [
    "DIR_NAME",
    "Installed",
    "LAUNCHER",
    "MARKER",
    "NAMES",
    "NOT_FOUND",
    "OPEN",
    "account_places",
    "cmd_exe",
    "cmd_word",
    "current",
    "entry",
    "file_name",
    "first_on_path",
    "install",
    "launcher",
    "launcher_bytes",
    "main",
    "ours",
    "path_lines",
    "real_program",
    "run",
    "shims_dir",
    "windows_command",
]


if __name__ == "__main__":
    raise SystemExit(main())
