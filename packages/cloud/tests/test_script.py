"""`moxi cloud script`: the refusals, the script's text, its bytes, and the script run
against stand-in `uv` and `moxi` commands."""

from __future__ import annotations

import os
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
from moxi import config
from moxi.paths import HOME_ENV, Layout

from moxi_cloud import block, cli, script

FROM = "git+https://github.com/acme/moxi@main"


def write_config(text):
    path = Layout("cloud").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def loadout_clone(tmp_path):
    """A git repo whose `dotfiles/loadout` folder is loadout's source."""
    repo = tmp_path / "loadout-repo"
    loadout_dir = repo / "dotfiles" / "loadout"
    loadout_dir.mkdir(parents=True)
    git("init", "-q", cwd=repo)
    config.set_value("loadout", "source", str(loadout_dir), by="test")
    return loadout_dir


def ready(loadout_clone, extra=""):
    write_config(f'install_from = "{FROM}"\nloadout_repo = "acme/loadout"\n{extra}')
    config.change_table("cloud", "repos.acme/api", "set",
                        '{ memory_repo = "acme/api-memory", environment = "env \\"one\\"" }',
                        by="test")


def test_it_refuses_unreleased_modules_without_install_from(loadout_clone, monkeypatch):
    from moxi import catalogue

    rows = "".join(f'[[module]]\nname = "{name}"\ndistribution = "moxi-{name}"\n'
                   'summary = "A module"\nunreleased = true\n' for name in ("cloud", "loadout"))
    listed = catalogue.parse("version = 1\n" + rows)
    monkeypatch.setattr(catalogue, "load", lambda *args, **kwargs: listed)
    write_config('loadout_repo = "acme/loadout"\n')
    made = script.make()
    assert made.text is None
    assert "cloud" in made.refused and "loadout" in made.refused
    assert "moxi config set cloud install_from" in made.refused


def test_it_refuses_without_a_loadout_repo(loadout_clone):
    write_config(f'install_from = "{FROM}"\n')
    made = script.make()
    assert made.text is None and "moxi config set cloud loadout_repo" in made.refused


def test_it_refuses_a_loadout_source_outside_git(tmp_path):
    write_config(f'install_from = "{FROM}"\nloadout_repo = "acme/loadout"\n')
    plain = tmp_path / "plain"
    plain.mkdir()
    config.set_value("loadout", "source", str(plain), by="test")
    made = script.make()
    assert made.text is None and "no git work tree" in made.refused


def test_the_script_text(loadout_clone):
    ready(loadout_clone, 'modules = ["memory"]\nextras = { memory = [] }\n')
    text = script.make(made="2026-12-08T10:00:00Z").text
    lines = text.splitlines()
    assert lines[0] == "# moxi cloud script, made 2026-12-08T10:00:00Z"
    assert lines[1] == script.ENV_HEAD
    assert lines[2] == "#   CLAUDE_CODE_PROMPT_CACHE_TTL=1h"
    assert lines[-1] == "exit 0"
    assert "\r" not in text
    assert ("uv tool install --python 3.12 'moxi @ git+https://github.com/acme/moxi@main"
            "#subdirectory=packages/moxi'") in text
    install = next(line for line in lines if line.startswith("moxi install cloud "))
    assert "--none --no-skills" in install
    assert ("--from 'moxi-cloud @ git+https://github.com/acme/moxi@main"
            "#subdirectory=packages/cloud'") in install
    assert "#subdirectory=packages/loadout'" in install
    memory = next(line for line in lines if line.startswith("moxi install memory "))
    for needed in ("memory", "turns", "sessions", "secrets"):
        assert f"#subdirectory=packages/{needed}'" in memory
    assert block.START in lines and block.END in lines
    assert "moxi config set cloud loadout_repo acme/loadout --by 'moxi cloud script'" in text
    assert 'loadout_path = "dotfiles/loadout"' in lines


def test_the_notes_script_uses_moxi_home_and_keeps_the_live_lock(loadout_clone,
                                                                 monkeypatch):
    ready(loadout_clone)
    monkeypatch.setattr(script, "_notes_catalogue",
                        lambda: [{"name": "api", "made": "2026-01-01T00:00:00Z"}])
    text = script.make(made="2026-12-08T10:00:00Z").text
    assert '${MOXI_HOME:+$MOXI_HOME/state/cloud}' in text
    assert "moxi install repo --none --no-skills" in text
    assert "moxi install secrets --none --no-skills" in text
    assert "moxi install turns --none --no-skills" in text
    assert f"printf '%s\\n' {script.shlex.quote(script.SHELL_STARTER)}" in text
    cleanup = next(line for line in text.splitlines() if line.startswith("rm -f "))
    assert "watch.pid" in cleanup and "watch.json" in cleanup
    assert "watch-hook.json" in cleanup and "watch.lock" not in cleanup


@pytest.mark.skipif(os.name == "nt" or shutil.which("bash") is None,
                    reason="the shell starter runs in the cloud VM's Bash")
def test_the_shell_starter_starts_when_no_watcher_holds_a_lock(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls"
    stub = bin_dir / "moxi"
    stub.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> {log}\n")
    stub.chmod(0o755)
    env = {HOME_ENV: str(tmp_path), "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    done = subprocess.run(["bash", "-c", script.SHELL_STARTER + " wait"], env=env,
                          capture_output=True, check=False)
    assert done.returncode == 0
    assert log.read_text().splitlines() == ["cloud watch"]


def working_bash() -> str | None:
    """A `bash` that runs a script. On Windows the `bash` on PATH can be WSL's launcher,
    which with no Linux distribution installed fails every script, so Git for Windows'
    own `bash.exe`, in the `bin` folder above `git`'s, comes next."""
    found = [shutil.which("bash")]
    git_exe = shutil.which("git")
    if os.name == "nt" and git_exe:
        found += [str(parent / "bin" / "bash.exe") for parent in Path(git_exe).parents]
    for bash in found:
        if bash and Path(bash).is_file() and subprocess.run(
                [bash, "-c", "exit 0"], capture_output=True, check=False).returncode == 0:
            return bash
    return None


def test_bash_reads_the_script(loadout_clone):
    bash = working_bash()
    if bash is None:
        pytest.skip("needs a bash that runs")
    ready(loadout_clone)
    text = script.make().text
    assert subprocess.run([bash, "-n"], input=text.encode(), check=False).returncode == 0


@pytest.mark.skipif(os.name == "nt" or shutil.which("bash") is None,
                    reason="the script runs in the cloud VM's Bash")
def test_the_script_runs_through_failures_and_writes_once(loadout_clone, tmp_path):
    ready(loadout_clone)
    text = script.make(made="2026-12-08T10:00:00Z").text
    stubs, home = tmp_path / "stubs", tmp_path / "vm-home"
    stubs.mkdir()
    home.mkdir()
    log = tmp_path / "calls.log"
    (stubs / "uv").write_text(f'#!/bin/sh\necho "uv $*" >> {log}\n'
                              f'[ "$1 $2" = "tool dir" ] && echo {stubs}\nexit 0\n')
    (stubs / "moxi").write_text(
        f'#!/bin/sh\necho "moxi $*" >> {log}\n'
        f'if [ "$1 $2 $3" = "config cloud path" ]; then echo {home}/cfg/cloud/config.toml;'
        f' exit 0; fi\nexit 1\n')
    for stub in stubs.iterdir():
        stub.chmod(0o755)
    env = {"PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}", "HOME": str(home)}
    for _ in range(2):
        done = subprocess.run(["bash", "-c", text], env=env, capture_output=True,
                              check=False)
        assert done.returncode == 0, done.stderr
    assert b"installing cloud failed" in done.stderr
    claude_md = (home / ".claude" / "CLAUDE.md").read_text()
    assert claude_md == block.text()
    record = tomllib.loads((home / "cfg" / "cloud" / "session.toml").read_text())
    assert record == {"made": "2026-12-08T10:00:00Z", "loadout_path": "dotfiles/loadout"}
    calls = log.read_text()
    assert "moxi config set cloud repos.acme/api" in calls
    assert 'environment = "env \\"one\\""' in calls


def test_the_cli_writes_utf8_bytes_with_lf(loadout_clone, capfdbinary):
    ready(loadout_clone)
    config.set_value("cloud", "environment", "env-é", by="test")
    assert cli.main(["script"]) == 0
    out = capfdbinary.readouterr().out
    assert out.startswith(b"# moxi cloud script, made ")
    assert b"\r\n" not in out
    out.decode("utf-8")


def test_a_refusal_prints_nothing_on_stdout(capfd):
    assert cli.main(["script"]) == 1
    out, err = capfd.readouterr()
    assert out == "" and err.startswith("moxi cloud script: ")


def test_env_prints_the_lines(capfdbinary):
    write_config('env = { CLAUDE_CODE_PROMPT_CACHE_TTL = "1h", A_B = "x y" }\n')
    assert cli.main(["script", "--env"]) == 0
    assert capfdbinary.readouterr().out == b"CLAUDE_CODE_PROMPT_CACHE_TTL=1h\nA_B=x y\n"


def test_cloud_needs_loadout_from_the_same_source():
    found = script.distributions("cloud")
    assert found[0] == "moxi-cloud" and "moxi-loadout" in found and "moxi" not in found
    assert script.distributions("cloud", ("memory",))[-1] != "moxi-cloud"
    assert "moxi-memory" in script.distributions("cloud", ("memory",))
