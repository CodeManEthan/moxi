from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from moxi import paths

from moxi_remote import cli, run

FAKE_SSH = Path(__file__).with_name("fake_ssh.py")


def write(module: str, text: str) -> Path:
    path = paths.Layout(module).config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def configured(tmp_path: Path) -> tuple[Path, Path]:
    log = tmp_path / "ssh.log"
    work_dir = tmp_path / "far-home" / "moxi-work"
    system = ("windows" if sys.platform == "win32" else
              "macos" if sys.platform == "darwin" else "linux")
    shell = "powershell" if system == "windows" else "posix"
    ssh = json.dumps([sys.executable, str(FAKE_SSH), str(log)])
    write("machines", f"[machines.box]\nos = {system!r}\nshell = {shell!r}\n"
                      f"ssh = {ssh}\n")
    write("remote", f"[machines.box]\nwork_dir = {str(work_dir)!r}\n"
                    "[sweep]\nage_hours = 1\n")
    return work_dir, log


def test_no_tree_run_streams_output_and_removes_its_run_dir(tmp_path, capfd):
    work_dir, log = configured(tmp_path)
    answer = "a b '$`;&|%!^\nnon-ascii-\u2603"
    code = cli.main(["run", "box", "--job", "a job", "--no-tree",
                     "--env", f"ANSWER={answer}", "--env", "RUN_HOME={work}",
                     "--", sys.executable, "-c",
                     "import os; print(repr(os.environ['ANSWER'])); "
                     "print(os.environ['RUN_HOME']); "
                     "print(os.environ.get('TMPDIR') or os.environ['TEMP'])"])
    assert code == 0
    out, err = capfd.readouterr()
    assert repr(answer) in out
    assert str(work_dir) in out
    assert "folder removed" in err
    assert not list(work_dir.glob("a_job-*"))
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(calls) == 3
    commands = [call[-1] for call in calls]
    assert len(set(commands)) == 1


def test_failing_command_returns_its_code_and_still_removes(tmp_path):
    work_dir, _ = configured(tmp_path)
    code = cli.main(["run", "box", "--no-tree", "--", sys.executable, "-c",
                     "raise SystemExit(23)"])
    assert code == 23
    assert not [path for path in work_dir.iterdir() if path.is_dir()]


def test_line_form_uses_the_far_shell(tmp_path, capfd):
    configured(tmp_path)
    line = ("Write-Output line-ok" if sys.platform == "win32" else "printf 'line-ok\\n'")
    assert cli.main(["run", "box", "--no-tree", "--line", line]) == 0
    assert "line-ok" in capfd.readouterr().out


def test_far_time_limit_returns_124_and_removes_the_run_dir(tmp_path):
    work_dir, _ = configured(tmp_path)
    code = cli.main(["run", "box", "--no-tree", "--timeout-s", "0.2", "--",
                     sys.executable, "-c", "import time; time.sleep(60)"])
    assert code == 124
    assert not [path for path in work_dir.iterdir() if path.is_dir()]


def test_tree_contains_tracked_and_unignored_files_only(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".gitignore").write_text("ignored\n")
    (repo / "tracked").write_text("old")
    (repo / "untracked").write_text("new")
    (repo / "ignored").write_text("no")
    subprocess.run(["git", "-C", str(repo), "add", ".gitignore", "tracked"], check=True)
    request = run.Request(name="box", job=None, from_dir=str(repo), no_tree=False, env=(),
                          system_temp=False, timeout_s=1, command=("true",), line=None,
                          cwd=str(repo))
    tree = run._tree(request)
    import tarfile
    with tarfile.open(fileobj=tree.archive_fh) as archive_fh:
        assert set(archive_fh.getnames()) == {".gitignore", "tracked", "untracked"}
    tree.archive_fh.close()


def test_prepare_failure_never_opens_the_run_session(tmp_path, monkeypatch):
    configured(tmp_path)
    monkeypatch.setattr(run, "_prepare", lambda *args: (_ for _ in ()).throw(
        run.RemoteError("prepare failed", exit_code=1)))
    monkeypatch.setattr(run, "_session", lambda *args: pytest.fail("opened run session"))
    request = run.Request(name="box", job=None, from_dir=None, no_tree=True, env=(),
                          system_temp=False, timeout_s=1, command=("true",), line=None,
                          cwd=os.getcwd())
    with pytest.raises(run.RemoteError):
        run.run(request)


def test_remove_session_runs_from_the_near_side_finally(tmp_path, monkeypatch):
    configured(tmp_path)
    monkeypatch.setattr(run, "_prepare", lambda *args: "/made/moxi-work/job-12345678")
    monkeypatch.setattr(run, "_session", lambda *args: 19)
    removed = []
    monkeypatch.setattr(run, "_remove", lambda *args: (removed.append(args) or (True, "")))
    request = run.Request(name="box", job=None, from_dir=None, no_tree=True, env=(),
                          system_temp=False, timeout_s=1, command=("true",), line=None,
                          cwd=os.getcwd())
    assert run.run(request) == 19
    assert len(removed) == 1
