"""What keeping one refusal in the git hooks' history adds to a git hook, on every system.

The runner starts as git starts it, `python -I -m moxi_repo.run`, in an environment of the
test's own: a virtual environment whose site sees this workspace and a module that
declares one piece. It starts without the variables that mark a test run, since with them
the core's write guard judges a plain file write too and the test would measure the
guard. Those variables also arm the fence that keeps a test out of the real folders, so
the fixture points Moxi's folders and git's config into the test's temporary folder
itself.
"""

from __future__ import annotations

import os
import statistics
import subprocess
import sys
import sysconfig
import time
import venv
from pathlib import Path

import pytest
from moxi_dev.testing import timed_slack

from moxi_repo import _history

PIECE = '''
import sys

import moxi_repo

GATE = {"event": "pre-commit", "target": "timed_pieces:refuse", "fail": "closed",
        "doc": "Refuses every commit.", "reasons": {"named": "a staged file is named"}}


def refuse(ctx):
    return moxi_repo.Outcome.refuse("timed/gate says no", reason="named", file="note.md",
                                    history_line="note.md is named")


def refuse_unkept(ctx):
    # The same refusal with the history's write stubbed out in the runner itself.
    sys.modules["__main__"]._keep_history = lambda *args, **kwargs: None
    return refuse(ctx)
'''

#: The variables that mark a test run, which the runner starts without.
RUN_MARKS = ("PYTEST_CURRENT_TEST", "PYTEST_VERSION", "MOXI_TEST_RUN_PID")
#: The added time a kept refusal may cost, as the median of 15 runs, in ms. Windows takes
#: about 160: some 115 of it starts git twice, for the common dir and the file's name.
LIMIT_MS = 250 if sys.platform == "win32" else 50


class Rig:
    def __init__(self, python: str, repo: Path, env: dict[str, str]):
        self.python, self.repo, self.env = python, repo, env

    def git(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env,
                              capture_output=True, text=True, timeout=60, check=True)

    def target(self, name: str) -> None:
        self.git("config", "moxi-repo.piece.timed/gate.target", f"timed_pieces:{name}")

    def run(self) -> subprocess.CompletedProcess:
        return subprocess.run([self.python, "-I", "-m", "moxi_repo.run", "pre-commit"],
                              cwd=self.repo, env=self.env, capture_output=True, text=True,
                              timeout=60)

    def common(self) -> Path:
        return Path(self.git("rev-parse", "--path-format=absolute",
                             "--git-common-dir").stdout.strip())


@pytest.fixture
def rig(tmp_path) -> Rig:
    site = tmp_path / "site"
    site.mkdir()
    (site / "timed_pieces.py").write_text(PIECE, encoding="utf-8")
    info = site / "moxi_timed-0.1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: moxi-timed\n"
                                   "Version: 0.1.0\n", encoding="utf-8")
    (info / "entry_points.txt").write_text(
        "[moxi.repo.git_hooks]\ntimed.gate = timed_pieces:GATE\n", encoding="utf-8")
    env_dir = tmp_path / "env"
    venv.create(env_dir, with_pip=False, symlinks=sys.platform != "win32")
    python = str(env_dir / ("Scripts/python.exe" if sys.platform == "win32"
                            else "bin/python"))
    packages = subprocess.run([python, "-I", "-c",
                               "import sysconfig; print(sysconfig.get_path('purelib'))"],
                              capture_output=True, text=True, timeout=60, check=True)
    lines = [f"import site; site.addsitedir({sysconfig.get_path('purelib')!r})", str(site)]
    (Path(packages.stdout.strip()) / "moxi-timed.pth").write_text("\n".join(lines) + "\n",
                                                                  encoding="utf-8")
    home = tmp_path / "runner-home"
    home.mkdir()
    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text("[user]\n\tname = sample-bot\n\temail = bot@example.invalid\n"
                         "[init]\n\tdefaultBranch = main\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in RUN_MARKS}
    env.update({
        "HOME": str(home), "USERPROFILE": str(home), "MOXI_HOME": str(home / "moxi"),
        "XDG_CONFIG_HOME": str(home / "config"), "XDG_STATE_HOME": str(home / "state"),
        "XDG_DATA_HOME": str(home / "data"), "XDG_CACHE_HOME": str(home / "cache"),
        "APPDATA": str(home / "AppData" / "Roaming"),
        "LOCALAPPDATA": str(home / "AppData" / "Local"),
        "GIT_CONFIG_GLOBAL": str(gitconfig), "GIT_CONFIG_NOSYSTEM": "1",
    })
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], env=env, capture_output=True,
                   timeout=60, check=True)
    out = Rig(python, repo, env)
    for key, value in (("event", "pre-commit"), ("target", "timed_pieces:refuse"),
                       ("fail", "closed")):
        out.git("config", f"moxi-repo.piece.timed/gate.{key}", value)
    (repo / "note.md").write_text("a note\n", encoding="utf-8")
    out.git("add", "note.md")
    return out


def test_the_real_runner_keeps_a_refusal_with_its_reason_file_and_line(rig):
    done = rig.run()
    assert done.returncode == 3, done.stderr
    assert done.stderr.splitlines() == ["repo: pre-commit refused by timed/gate: "
                                        "timed/gate says no"]
    (day,) = _history.days(rig.common())
    (record,) = _history.read_day(rig.common(), day)[0]
    assert {k: v for k, v in record.items() if k != "at"} == {
        "event": "pre-commit", "piece": "timed/gate", "ended": "refused", "reason": "named",
        "file": "note.md", "line": "note.md is named"}
    rig.target("refuse_unkept")
    assert rig.run().returncode == 3
    assert len(_history.read_day(rig.common(), day)[0]) == 1


@pytest.mark.timed
def test_keeping_one_refusal_adds_under_the_limit(rig, timed_reading):
    def median_ms(target: str) -> float:
        rig.target(target)
        runs = []
        for _ in range(15):
            start = time.perf_counter()
            done = rig.run()
            runs.append((time.perf_counter() - start) * 1000)
            assert done.returncode == 3, done.stderr
        return statistics.median(runs)

    # The suite's other workers can load the machine, so a reading over the limit is
    # measured again, twice.
    for _attempt in range(3):
        added = median_ms("refuse") - median_ms("refuse_unkept")
        if added < LIMIT_MS:
            break
        time.sleep(1)
    timed_reading(added, LIMIT_MS, "ms")
    assert added < LIMIT_MS * timed_slack(), added
