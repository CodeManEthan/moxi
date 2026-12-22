"""Helpers the directories tests share: the kinds file, the CLI in process, and projects.

Every test runs inside the test kit's fence, which points `HOME` into the test's tmp, so
`~` below is the test's own home.
"""

from __future__ import annotations

import io
import subprocess
import sys
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path

import moxi.cli
import moxi.config

from moxi_directories import kinds


def home() -> Path:
    return Path.home()


def set_row(row: str, value) -> tuple[bool, list[str]]:
    """Set `kinds.<row>` through `moxi config`'s table path."""
    return moxi.config.change_table("directories", f"kinds.{row}", "set", value,
                                    by="test")


def unset_row(row: str) -> tuple[bool, list[str]]:
    return moxi.config.change_table("directories", f"kinds.{row}", "unset", by="test")


def write_kinds(text: str) -> Path:
    """Write the kinds file by hand, as a user's editor would."""
    file = kinds.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    return file


def moxi_cmd(*argv: str) -> tuple[int, str, str]:
    """Run `moxi <argv>` in process: its exit code, stdout and stderr."""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = moxi.cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def git(*args: str, cwd: Path | None = None) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          timeout=30, check=True)
    return done.stdout


def git_env(tmp_path: Path, monkeypatch) -> None:
    """A git identity and a global config file of the test's own."""
    config = tmp_path / "gitconfig"
    config.write_text("[init]\n\tdefaultBranch = main\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "sample-bot")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "bot@example.invalid")


def repo(path: Path, *, commit: bool = False) -> Path:
    """A git repo at `path`, with one commit when `commit`."""
    path.mkdir(parents=True, exist_ok=True)
    git("init", "-q", str(path))
    if commit:
        (path / "README.md").write_text("alpha\n", encoding="utf-8")
        git("add", "README.md", cwd=path)
        git("commit", "-q", "-m", "first", cwd=path)
    return path


def add_project(key: str, root: Path, *extra: str) -> None:
    code, out, err = moxi_cmd("projects", "add", key, "--root", str(root), *extra)
    assert code == 0, out + err


def hide_module(monkeypatch, name: str) -> None:
    """Make module `name` look not installed."""
    import moxi.modules

    real = moxi.modules.available
    monkeypatch.setattr(moxi.modules, "available",
                        lambda module: False if module == name else real(module))


#: The audit events that start another process.
_STARTS = ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn",
           "os.fork", "os.forkpty", "os.startfile", "pty.spawn")
_guard = {"on": False, "started": []}
_hooked = []


def _no_start(event: str, args: tuple) -> None:
    if _guard["on"] and event in _STARTS:
        _guard["started"].append(event)
        raise RuntimeError(f"no process may start here: {event}")


@contextmanager
def no_subprocess():
    """Fail any process start in the block. The audit hook can't be removed, so it
    checks a flag this sets for the block; the block fails when something started."""
    if not _hooked:
        sys.addaudithook(_no_start)
        _hooked.append(True)
    _guard["on"], _guard["started"] = True, []
    try:
        yield
    finally:
        _guard["on"] = False
    assert not _guard["started"], _guard["started"]
