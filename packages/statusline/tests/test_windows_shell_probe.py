import os
import shutil
from pathlib import Path

from moxi_statusline import shell

START_PATH = os.environ.get("PATH", "")
START_OVERRIDE = os.environ.get("CLAUDE_CODE_GIT_BASH_PATH")
PROGRAM_FILES = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))


def test_windows_shell_probe():
    path = os.environ.get("PATH", "")
    rows = []
    for entry in path.split(os.pathsep):
        for name in ("git", "git.com", "git.exe", "git.bat", "git.cmd"):
            git = Path(entry.strip('"')) / name
            if git.is_file():
                parent = git.parent
                root = parent.parent
                if parent.name.lower() == "bin" and root.name.lower() == "mingw64":
                    root = root.parent
                bash = root / "bin" / "bash.exe"
                rows.append(f"{git} -> {bash}: {bash.is_file()}")
    standard = PROGRAM_FILES / "Git" / "bin" / "bash.exe"
    assert False, "\n" + "\n".join([
        f"PATH at collection: {START_PATH}",
        f"PATH in the test: {path}",
        f"CLAUDE_CODE_GIT_BASH_PATH at collection: {START_OVERRIDE!r}",
        f"CLAUDE_CODE_GIT_BASH_PATH in the test: {os.getenv('CLAUDE_CODE_GIT_BASH_PATH')!r}",
        f"git in PATH order: {rows}",
        f"shutil.which git: {shutil.which('git')}",
        f"{standard}: {standard.is_file()}",
        f"shell.find(): {shell.find()}",
    ])
