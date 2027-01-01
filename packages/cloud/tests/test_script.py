"""`moxi cloud script`: the refusals, the script's text, its bytes, and the script run
against stand-in `uv` and `moxi` commands; with `session_guards.enabled` off, today's text;
with it on, what it carries, what the user is told, its refusals, guard files and odd
values as they arrive, and the whole script run in a clean home, then each of its steps
made to fail in turn."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest
from moxi import config, modules
from moxi.paths import HOME_ENV, Layout, home

from moxi_cloud import block, cli, notestree, repos, script, settings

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
    assert f'rm -rf "$cloud_state/{notestree.TREES_DIR}"' in text.splitlines()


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


# -- the switch off: today's text -------------------------------------------------------------

def pinned_world(loadout_clone, monkeypatch, *, install_from: str, notes: bool) -> None:
    """The settings today's text below was made from, with every distribution naming
    itself (and cloud loadout) and an empty catalogue, so no metadata plays a part."""
    from moxi import catalogue

    monkeypatch.setattr(catalogue, "load",
                        lambda *args, **kwargs: catalogue.parse("version = 1\n"))
    monkeypatch.setattr(script, "distributions", lambda module, extras=(): [
        f"moxi-{module}", *(["moxi-loadout"] if module == "cloud" else [])])
    monkeypatch.setattr(script, "_notes_catalogue",
                        (lambda: [{"name": "api"}]) if notes else (lambda: None))
    write_config(f'install_from = "{install_from}"\nloadout_repo = "acme/loadout"\n'
                 'modules = ["memory"]\n')
    config.change_table("cloud", "repos.acme/api", "set",
                        '{ memory_repo = "acme/api-memory", environment = "env \\"one\\"" }',
                        by="test")


#: The notes watcher's three installs as they are with `install_from` set: each with its
#: `--from` line now.
NOTES_FROM = {
    f"moxi install {name} --none --no-skills || ":
        f"moxi install {name} --none --no-skills --from 'moxi-{name} @ {FROM}"
        f"#subdirectory=packages/{name}' || "
    for name in ("repo", "secrets", "turns")}


def without_notes(text: str) -> str:
    return text[:text.index("\n\n# notes' catalogue")] + text[text.index("\n\nexit 0\n"):]


@pytest.mark.parametrize("install_from", [FROM, ""])
@pytest.mark.parametrize("notes", [True, False])
def test_with_the_switch_off_the_text_is_todays(loadout_clone, monkeypatch, install_from,
                                                notes):
    pinned_world(loadout_clone, monkeypatch, install_from=install_from, notes=notes)
    want = TODAY_FROM if install_from else TODAY_INDEX
    if install_from:
        for old, new in NOTES_FROM.items():
            assert want.count(old) == 1
            want = want.replace(old, new)
    if not notes:
        want = without_notes(want)
    made = script.make(made="2026-12-08T10:00:00Z")
    assert made.text == want
    assert made.told == () and made.carried is None
    write_config(f'install_from = "{install_from}"\nloadout_repo = "acme/loadout"\n'
                 'modules = ["memory"]\n[session_guards]\nenabled = false\n')
    assert script.make(made="2026-12-08T10:00:00Z").text == want


def test_a_module_the_session_installs_is_not_installed_again(loadout_clone, monkeypatch):
    pinned_world(loadout_clone, monkeypatch, install_from=FROM, notes=True)
    write_config(f'install_from = "{FROM}"\nloadout_repo = "acme/loadout"\n'
                 'modules = ["turns", "repo"]\nextras = { secrets = ["x"] }\n')
    lines = script.make(made="2026-12-08T10:00:00Z").text.splitlines()
    installs = [line.split()[2] for line in lines if line.startswith("moxi install ")]
    assert installs == ["cloud", "loadout", "turns", "repo", "secrets"]
    secrets = next(line for line in lines if line.startswith("moxi install secrets "))
    assert "--with x --from 'moxi-secrets @ " in secrets
    assert secrets.endswith("say 'installing secrets failed; the notes watcher is off'")


@pytest.mark.parametrize("notes", [False, True])
def test_a_module_the_guards_need_says_so_wherever_it_is_installed(notes):
    cloud = settings.Cloud(modules=("memory", "rounds"), extras={}, install_from="",
                           environment="", loadout_repo="", env={}, cli_wait_s=1)
    says = {i.module: i.fails for i in script._installs(
        cloud, notes=notes, guards=("rounds", "turns", "usage"))}
    assert says["memory"] == "the session goes on without it"
    assert says["rounds"] == ("the session goes on without it, and your guards allow "
                              "nothing")
    assert says["usage"] == "your guards allow nothing in this session"
    assert says["turns"] == ("the notes watcher's hook is off, and your guards allow nothing"
                             if notes else "your guards allow nothing in this session")
    assert "guards" not in " ".join(i.fails for i in script._installs(cloud, notes=notes))


# -- your guards in the session ---------------------------------------------------------------

MADE = "2026-12-08T10:00:00Z"
#: A guard file of the user's own: it refuses a call that holds "secret".
OWN = '''from moxi_turns.guards import Deny, Guard


def judge(call):
    return Deny("not that") if "secret" in str(call.input) else None


GUARDS = (Guard(name="own", calls={"claude": ("*",)}, judge=":judge", deadline_ms=2500),)
'''
LS = {"command": "ls"}
SECRET = {"command": "echo secret"}


def turns_api():
    return modules.load("turns", interface=script.TURNS_INTERFACE).api


def write_module_config(module: str, text: str) -> Path:
    path = Layout(module).config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def own_file(name: str, text: str = OWN) -> Path:
    path = home() / "guards of mine" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


#: The module guards the made-up user has on.
USER_GUARDS = ("cloud.triggers", "notes.home-paths", "turns.removal")


def user(loadout_clone, monkeypatch, *, files=(), env_name="env_0123", more=""):
    """A made-up user whose guards all have settings off their defaults: turns' removal
    guard and its wait, cloud's trigger gate by both halves, notes' home-paths guard with
    its prefix, and guard files of their own (`OWN` by default). A guard that is on by
    default where its module is installed (launcher's wake guard) is turned off."""
    monkeypatch.setattr(script, "_notes_catalogue", lambda: None)
    paths = [own_file(*f) if isinstance(f, tuple) else own_file(f)
             for f in (files or ["own.py"])]
    write_module_config("turns", "[guards]\nremoval = true\nmax_wait_ms = 2500\nrun = "
                        + json.dumps([str(p) for p in paths]) + "\n")
    write_module_config("notes", 'prefix = "work"\n[guard]\nhome_paths = true\n')
    write_module_config("launcher", "[wake_guard]\nenabled = false\n")
    write_config(f'install_from = "{FROM}"\nloadout_repo = "acme/loadout"\n'
                 f"environment = {json.dumps(env_name)}\n{more}"
                 "[triggers_guard]\nround = true\nsetup = true\n"
                 "[session_guards]\nenabled = true\n")
    config.change_table("cloud", "repos.acme/api", "set",
                        '{ memory_repo = "acme/api-memory" }', by="test")
    return paths


def test_the_script_carries_the_guards_after_everything_else(loadout_clone, monkeypatch):
    (own,) = user(loadout_clone, monkeypatch)
    made = script.make(made=MADE)
    assert made.refused is None, made.refused
    text, carried = made.text, made.carried
    lines = text.splitlines()
    assert lines[0] == f"{script.HEAD} {MADE}"
    assert lines[-1] == "exit 0" and text.endswith("\nexit 0\n")
    assert carried.guards == USER_GUARDS
    # What the user is told, on the script's first lines.
    told = [f"# {line}" for line in made.told]
    assert lines[1:1 + len(told)] == told and lines[1 + len(told)] == script.ENV_HEAD
    assert f"# {script.SELF_HOSTED}" in lines and f"# {script.READABLE}" in lines
    for guard in carried.guards:
        assert f"#   guard: {guard}" in lines
    assert any(line.startswith(f"#   guard file: {own}, written as guards/1/own.py")
               for line in lines)
    for setting in carried.settings:
        assert f"#   setting: {setting.module} {setting.key}" in lines
    # The guards part comes after the session record, in its order.
    part = lines[lines.index("END_OF_SESSION_RECORD"):]
    installs = [line.split()[2] for line in part if line.startswith("moxi install ")]
    assert installs == ["turns", *sorted(set(carried.modules) - {"cloud", "turns"})]
    assert "notes" in installs
    assert all(" --from 'moxi-" in line for line in part if line.startswith("moxi install "))
    sets = [line for line in part if line.startswith(script.GUARD_SET + " ")]
    keys = [tuple(shlex.split(line)[6:8]) for line in sets]
    assert keys == [(s.module, s.key) for s in carried.settings
                    if (s.module, s.key) not in script.SET_ALREADY]
    assert ("cloud", "loadout_repo") not in keys
    assert sum("loadout_repo" in line for line in lines if "moxi config set" in line) == 1
    assert ("turns", "guards.run") not in keys
    enable = next(line for line in part if "cloud-hook enable" in line)
    assert part[-3] == enable and part[-2:] == ["", "exit 0"]
    assert shlex.split(enable)[2] == carried.expectations
    run = next(line for line in part if " turns guards.run " in line)
    assert json.dumps(list(carried.guards)) in run
    assert "--add=\"$turns_dir\"/guards/1/own.py -- turns guards.run" in run


def test_the_cli_says_what_is_carried_on_stderr_and_prints_the_script_alone(
        loadout_clone, monkeypatch, capfd):
    user(loadout_clone, monkeypatch)
    assert cli.main(["script"]) == 0
    out, err = capfd.readouterr()
    assert out.startswith(script.HEAD) and out.endswith("\nexit 0\n")
    told = err.splitlines()
    assert script.SELF_HOSTED in told and script.READABLE in told
    assert ("This script is for Claude's hosted environments. Run on a computer of your own "
            "that serves cloud sessions (a self-hosted runner), it opens that computer: "
            "sessions there run what your guards don't refuse, without asking.") in told
    assert "  guard: cloud.triggers" in told and "  setting: cloud environment" in told
    assert [f"# {line}" for line in told] == out.splitlines()[1:1 + len(told)]


def test_a_comment_never_spans_lines_whatever_a_name_holds():
    api = turns_api()
    carried = api.CloudGuards(
        guards=("a.b\nexit 1",), modules=("turns",),
        settings=(api.CarriedSetting("x\ny", "k\rz", "v"),),
        files=(api.CarriedFile("/home/you/a\nb.py", "guards/1/a\nb.py", ""),),
        expectations='{"files": [{"path": "guards/1/a\\nb.py", "guards": ["f\\nx"]}]}')
    for line in script.told(carried):
        assert "\n" not in line and "\r" not in line
    assert "  guard: a.b exit 1" in script.told(carried)


def test_a_guard_on_only_by_its_sessions_function_is_carried_by_id(loadout_clone,
                                                                  monkeypatch):
    user(loadout_clone, monkeypatch)
    text = Layout("cloud").config_file().read_text().replace("round = true",
                                                             "round = false")
    Layout("cloud").config_file().write_text(text)
    made = script.make(made=MADE)
    assert "cloud.triggers" in made.carried.guards
    run = next(line for line in made.text.splitlines() if " turns guards.run " in line)
    assert '"cloud.triggers"' in run
    assert ("cloud", "triggers_guard.setup", "true") in {
        (s.module, s.key, s.text) for s in made.carried.settings}


# -- the refusals ------------------------------------------------------------------------------

def test_it_refuses_when_cloud_guards_does_with_each_reason_on_a_line(loadout_clone,
                                                                      monkeypatch, capfd):
    user(loadout_clone, monkeypatch, files=[("a.py", "x = 1\n"), ("b.py", "x = 2\n")])
    for name in ("a.py", "b.py"):
        (home() / "guards of mine" / name).write_bytes(b"\xff\xfe not text\n")
    made = script.make(made=MADE)
    assert made.text is None and made.refused_for_guards
    lines = made.refused.splitlines()
    assert lines[0] == ("session_guards.enabled is on, and your guards can't go into a "
                        "cloud session whole:")
    assert [line.partition(": the file does not load: ")[0] for line in lines[1:-1]] == [
        f"  {home() / 'guards of mine' / name}" for name in ("a.py", "b.py")]
    assert lines[-1] == ("Fix each, or turn it off: moxi config set cloud "
                         "session_guards.enabled false")
    assert cli.main(["script"]) == 1
    out, err = capfd.readouterr()
    assert out == "" and err.startswith("moxi cloud script: session_guards.enabled is on")


def found(state, **more):
    return modules.Found(name="turns", state=state, **more)


@pytest.mark.parametrize("plain, at_11, words", [
    (found(modules.ABSENT, reason="not installed"), None,
     "turns is not installed, so no guard of yours can decide in a cloud session: install "
     "it with moxi install cloud --with turns"),
    (found(modules.BROKEN, reason="it broke"), None,
     "turns doesn't load (it broke), so no guard of yours can go into a cloud session: "
     "install it again with moxi install turns"),
    (found(modules.PRESENT, version="0.2.11", interfaces=frozenset({10}),
           api=object()),
     found(modules.BROKEN, reason="moxi-turns 0.2.11 offers interfaces {10}; the caller "
           "speaks 11"),
     "turns 0.2.11 has no interface 11, which carries your guards into a cloud session "
     "(moxi-turns 0.2.11 offers interfaces {10}; the caller speaks 11): install a newer "
     "one with moxi install turns"),
])
def test_it_refuses_without_a_turns_that_carries_guards(loadout_clone, monkeypatch, plain,
                                                        at_11, words):
    user(loadout_clone, monkeypatch)
    real = modules.load

    def load(name, *, interface=None):
        if name != "turns":
            return real(name, interface=interface)
        return (at_11 or plain) if interface == script.TURNS_INTERFACE else plain

    monkeypatch.setattr(modules, "load", load)
    made = script.make(made=MADE)
    assert made.text is None and made.refused_for_guards
    assert made.refused == (f"session_guards.enabled is on and {words}, or turn it off: "
                            "moxi config set cloud session_guards.enabled false")


def test_unreleased_counts_the_guards_modules_and_not_the_notes_watchers(loadout_clone,
                                                                        monkeypatch):
    from moxi import catalogue

    user(loadout_clone, monkeypatch)
    rows = "".join(f'[[module]]\nname = "{name}"\ndistribution = "moxi-{name}"\n'
                   'summary = "A module"\nunreleased = true\n' for name in ("notes", "repo"))
    listed = catalogue.parse("version = 1\n" + rows)
    monkeypatch.setattr(catalogue, "load", lambda *args, **kwargs: listed)
    write_config(Layout("cloud").config_file().read_text().replace(f'"{FROM}"', '""'))
    made = script.make(made=MADE)
    held = made.refused.partition(" not on the package index")[0]
    assert made.text is None and "notes" in held
    monkeypatch.setattr(script, "_notes_catalogue", lambda: [{"name": "api"}])
    text = Layout("cloud").config_file().read_text().replace("enabled = true",
                                                             "enabled = false")
    write_config(text)
    assert script.make(made=MADE).text is not None


def padded(n: int, last: str = "x") -> str:
    return OWN + "#" + "x" * (n - 1) + last + "\n"


def test_the_size_just_under_and_just_over_the_box(loadout_clone, monkeypatch):
    (own,) = user(loadout_clone, monkeypatch)
    own.write_text(padded(1))
    base = len(script.make(made=MADE).text.encode("utf-8")) - 1
    own.write_text(padded(script.BOX_MAX_BYTES - base))
    under = script.make(made=MADE)
    assert under.text is not None and len(under.text.encode("utf-8")) == 64_000
    own.write_text(padded(script.BOX_MAX_BYTES - base + 1))
    over = script.make(made=MADE)
    assert over.text is None and over.refused_for_guards
    assert over.refused.startswith(
        "the script would be 64,001 bytes, more than the 64,000 the cloud environment's "
        f"Setup script box takes from a file; your guard file {own} takes the most room (")
    assert over.refused.endswith("moxi config set cloud session_guards.enabled false")
    # A letter counts as its UTF-8 bytes: 64,000 letters, 64,001 bytes.
    own.write_text(padded(script.BOX_MAX_BYTES - base, last="é"), encoding="utf-8")
    assert script.make(made=MADE).refused.startswith("the script would be 64,001 bytes")


# -- guard files and values as they arrive ------------------------------------------------------

def written(text: str, turns_dir: Path) -> None:
    """Run the script's guard file lines in Bash with `turns_dir` as turns' folder."""
    bash = working_bash()
    if bash is None or os.name == "nt":
        pytest.skip("the file lines run in the cloud VM's Bash")
    lines = [line for line in text.splitlines()
             if line.startswith('[ -n "$turns_dir" ] && mkdir -p ')]
    done = subprocess.run([bash, "-c", "\n".join([
        "say() { printf '%s\\n' \"$*\" >&2; exit 1; }", *lines])],
        env={**os.environ, "turns_dir": str(turns_dir)}, capture_output=True, check=False)
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize("name, body", [
    ("quotes.py", OWN + "# 'single' \"double\" $HOME `id` \\ end"),
    ("crlf.py", OWN.replace("\n", "\r\n")),
    pytest.param("it's a \"name\".py", OWN, marks=pytest.mark.skipif(
        os.name == "nt", reason="Windows takes no double quote in a file name")),
    ("it's a name.py", OWN),
    ("-dash $x `y`.py", OWN),
])
def test_a_guard_file_arrives_as_its_text(loadout_clone, monkeypatch, tmp_path, name, body):
    (own,) = user(loadout_clone, monkeypatch, files=[(name, body)])
    made = script.make(made=MADE)
    (file,) = made.carried.files
    assert file.source == str(own) and file.path == f"guards/1/{name}"
    turns_dir = tmp_path / "vm turns"
    written(made.text, turns_dir)
    got = (turns_dir / "guards" / "1" / name).read_bytes()
    assert got == body.replace("\r\n", "\n").encode("utf-8") == file.text.encode("utf-8")


def test_two_guard_files_of_one_name_go_to_two_places(loadout_clone, monkeypatch, tmp_path):
    other = OWN.replace('name="own"', 'name="other"')
    first, second = (own_file(f"{where}/own.py", text)
                     for where, text in (("a", OWN), ("b", other)))
    user(loadout_clone, monkeypatch, files=["c/x.py"])
    write_module_config("turns", "[guards]\nremoval = true\nmax_wait_ms = 2500\nrun = "
                        + json.dumps([str(first), str(second)]) + "\n")
    made = script.make(made=MADE)
    went = {f.source: f.path for f in made.carried.files}
    assert set(went) == {str(first), str(second)}
    assert sorted(went.values()) == ["guards/1/own.py", "guards/2/own.py"]
    turns_dir = tmp_path / "vm"
    written(made.text, turns_dir)
    assert (turns_dir / went[str(first)]).read_text() == OWN
    assert (turns_dir / went[str(second)]).read_text() == other
    run = next(line for line in made.text.splitlines() if " turns guards.run " in line)
    assert run.count("--add=") == 2


@pytest.fixture
def peer(monkeypatch):
    """A module `peer` with one guard, which names a path setting."""
    import importlib
    import types

    from moxi import config as moxi_config

    turns_guards = importlib.import_module("moxi_turns.guards")

    guard = turns_api().Guard(name="watch", calls={"claude": ("*",)}, switch="watch.enabled",
                              judge="moxi_turns.guards.removal:judge")
    target = types.SimpleNamespace(GUARDS=(guard,),
                                   SETTING_KEYS={"watch": ("watch.enabled", "watch.place")})
    schema = moxi_config.Schema.parse(
        '[watch.enabled]\ntype = "bool"\ndefault = false\ndoc = "On."\nread = "use"\n'
        '[watch.place]\ntype = "path"\ndefault = ""\ndoc = "A place."\nread = "use"\n')
    real, real_schema = modules.extensions, turns_guards._schema_of
    monkeypatch.setattr(modules, "extensions", lambda group: [
        *real(group), *([types.SimpleNamespace(name="peer", load=lambda: target)]
                        if group == turns_guards.GROUP else [])])
    monkeypatch.setattr(turns_guards, "_schema_of",
                        lambda module: schema if module == "peer" else real_schema(module))
    real_change = moxi_config._schema_of
    monkeypatch.setattr(moxi_config, "_schema_of", lambda module: (
        (schema, None) if module == "peer" else real_change(module)))
    return target


def test_a_home_path_is_carried_as_turns_reads_it_and_one_outside_is_refused(
        loadout_clone, monkeypatch, peer):
    user(loadout_clone, monkeypatch)
    # As this system writes a path under the home folder, a step out and back included.
    place = os.path.join(str(home()), "a", os.pardir, "b c")
    write_module_config("peer", "[watch]\nenabled = true\nplace = " + json.dumps(place) + "\n")
    made = script.make(made=MADE)
    assert made.refused is None, made.refused
    line = next(line for line in made.text.splitlines() if " peer watch.place " in line)
    assert shlex.split(line)[6:] == ["peer", "watch.place", "~/b c", "||", "say",
                                     "setting peer watch.place failed"]
    outside = os.path.join(os.path.dirname(str(home())), "elsewhere")
    write_module_config("peer", "[watch]\nenabled = true\nplace = " + json.dumps(outside)
                        + "\n")
    made = script.make(made=MADE)
    assert made.text is None and made.refused_for_guards
    assert any(line.startswith("  peer.watch: its setting watch.place is ")
               and line.endswith("which isn't under your home folder, so a cloud session "
                                 "can't have it") for line in made.refused.splitlines())


# -- the whole script, run ----------------------------------------------------------------------

#: The system files the notes part writes; no test may change them.
SYSTEM_FILES = ("/etc/profile.d/moxi-notes-watch.sh", "/etc/bash.bashrc")


def system_files() -> dict[str, bytes | None]:
    out = {}
    for name in SYSTEM_FILES:
        try:
            out[name] = Path(name).read_bytes()
        except OSError:
            out[name] = None
    return out


class Session:
    """A cloud session's VM in a clean home: the script run in Bash with stand-in `uv`
    and `moxi install`, every other `moxi` command the real one of this checkout."""

    def __init__(self, root: Path):
        self.root = root
        self.home = root / "vm home"
        stubs = root / "stubs"
        for made_dir in (self.home, stubs):
            made_dir.mkdir(parents=True)
        real = shutil.which("moxi") or str(Path(sys.executable).with_name("moxi"))
        (stubs / "uv").write_text(f'#!/bin/sh\n[ "$1 $2" = "tool dir" ] && echo '
                                  f'{shlex.quote(str(stubs))}\nexit 0\n')
        (stubs / "moxi").write_text(f'#!/bin/sh\n[ "$1" = install ] && exit 0\n'
                                    f'exec {shlex.quote(real)} "$@"\n')
        for stub in stubs.iterdir():
            stub.chmod(0o755)
        import importlib

        names_location = importlib.import_module("moxi_turns.claude_cloud").names_location
        self.env = {k: v for k, v in os.environ.items()
                    if not names_location(k) and k != "USERPROFILE"}
        self.env.update(
            HOME=str(self.home), MOXI_HOME=str(self.home / "moxi"),
            CLAUDE_CONFIG_DIR=str(self.home / ".claude"),
            XDG_CONFIG_HOME=str(self.home / ".config"),
            XDG_DATA_HOME=str(self.home / ".local" / "share"),
            XDG_STATE_HOME=str(self.home / ".local" / "state"),
            XDG_CACHE_HOME=str(self.home / ".cache"),
            PATH=f"{stubs}{os.pathsep}{os.environ['PATH']}")

    def run(self, text: str) -> subprocess.CompletedProcess:
        assert "/etc/" not in text
        path = self.root / "setup.sh"
        path.write_text(text, encoding="utf-8")
        return subprocess.run(["bash", str(path)], cwd=self.root, env=self.env,
                              capture_output=True, timeout=600, check=False)

    def hook(self) -> str | None:
        """The placed hook's command, or None with no hook."""
        try:
            data = json.loads((self.home / ".claude" / "settings.json").read_text())
        except OSError:
            return None
        groups = data.get("hooks", {}).get("PreToolUse", [])
        return groups[-1]["hooks"][0]["command"] if groups else None

    def ask(self, tool_input, tool="Bash") -> dict | None:
        """What the placed hook answers, run as Claude Code runs it in a cloud session."""
        command = self.hook()
        if command is None:
            return None
        done = subprocess.run(
            ["/bin/sh", "-c", command], capture_output=True, timeout=60, cwd=self.root,
            env={**self.env, "CLAUDE_CODE_REMOTE": "true"},
            input=json.dumps({"session_id": "s-1", "hook_event_name": "PreToolUse",
                              "tool_name": tool, "tool_input": tool_input,
                              "cwd": str(self.root), "permission_mode": "default"}).encode())
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout)["hookSpecificOutput"] if done.stdout else None

    def decision(self, tool_input) -> str | None:
        return (self.ask(tool_input) or {}).get("permissionDecision")

    def state(self):
        return turns_api().cloud_hook(env={**self.env, "CLAUDE_CODE_REMOTE": "true"})


needs_bash = pytest.mark.skipif(os.name == "nt" or shutil.which("bash") is None,
                                reason="the script runs in the cloud VM's Bash")


@pytest.fixture
def session_root():
    from moxi_dev.testing import short_dir

    before = system_files()
    with short_dir("cs-") as root:
        yield root
    assert system_files() == before


@needs_bash
def test_the_whole_script_runs_and_the_guards_decide(loadout_clone, monkeypatch,
                                                     session_root):
    user(loadout_clone, monkeypatch)
    made = script.make(made=MADE)
    text = made.text
    started = time.monotonic()
    vm = Session(session_root)
    done = vm.run(text)
    took = time.monotonic() - started
    assert done.returncode == 0, done.stderr
    assert b"moxi cloud script:" not in done.stderr, done.stderr
    assert vm.decision(LS) == "allow"
    refused = vm.ask(SECRET)
    assert refused["permissionDecision"] == "deny"
    assert refused["permissionDecisionReason"] == "not that"
    state = vm.state()
    assert state.is_placed and state.is_deciding, state.why
    sets = sum("moxi config set" in line for line in text.splitlines())
    print(f"\nscript: {len(text.encode('utf-8'))} bytes, {sets} moxi config set lines, "
          f"ran in {took:.1f} s")


#: The steps whose failure leaves the made-up user's allow standing here, by their failure
#: line, and why.
NOT_NEEDED = {
    "installing the core failed; moxi cloud setup won't run":
        "the stand-in uv installs nothing either way, and this checkout's moxi is on PATH; "
        "in a session no core means no moxi, and the last step can't run",
    "installing cloud failed; the session goes on without it, and your guards allow nothing":
        "moxi install is a stand-in here; a module that isn't there leaves its guard "
        "unloaded, which the seal sees",
    "installing loadout failed; the session goes on without it": "moxi install is a "
        "stand-in here",
    "installing turns failed; your guards allow nothing in this session": "moxi install "
        "is a stand-in here; without turns the last step can't run",
    "installing notes failed; your guards allow nothing in this session": "moxi install "
        "is a stand-in here",
    "writing the block failed": "the block only tells the agent to run moxi cloud setup",
    "setting the repos row acme/api failed": "the repos rows aren't settings: a missing "
        "row only makes the gate refuse more",
    "writing the session record failed": "the session record is setup's, not a guard's",
}


def steps(text: str) -> dict[str, tuple[int, str]]:
    """Each step of the script by its failure line: the line's index and the line with
    its command made to fail, a heredoc it starts kept."""
    out = {}
    lines = text.splitlines()
    for i, line in enumerate(lines):
        found = re.fullmatch(r"(\s*)(.*) \|\| say ('(?:[^']|'\"'\"')*')", line)
        if found is None:
            continue
        name = shlex.split(found.group(3))[0]
        heredoc = re.search(r"<<'[A-Z_]+'", found.group(2))
        failing = " ".join(["false", *([heredoc.group(0)] if heredoc else [])])
        assert name not in out, name
        out[name] = (i, f"{found.group(1)}{failing} || say {found.group(3)}")
    return out


def failing(text: str, index: int, line: str) -> str:
    lines = text.splitlines()
    lines[index] = line
    return "\n".join(lines) + "\n"


@needs_bash
def test_each_step_fails_in_turn(loadout_clone, monkeypatch, session_root):
    from concurrent.futures import ThreadPoolExecutor

    user(loadout_clone, monkeypatch)
    text = script.make(made=MADE).text
    found = steps(text)
    assert set(NOT_NEEDED) <= set(found), set(NOT_NEEDED) - set(found)
    assert len(found) > len(NOT_NEEDED) + 5

    def run(item):
        n, (name, (index, line)) = item
        vm = Session(session_root / f"step {n}")
        done = vm.run(failing(text, index, line))
        return name, done, vm.decision(LS), vm.decision(SECRET), vm.state()

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(run, enumerate(found.items())))
    wrong = []
    for name, done, harmless, refused, state in results:
        if done.returncode != 0 or name.encode() not in done.stderr:
            wrong.append(f"{name}: the script ended {done.returncode}: {done.stderr!r}")
        if refused == "allow":
            wrong.append(f"{name}: the refused call was allowed")
        if name in NOT_NEEDED and (harmless != "allow" or not state.is_deciding):
            wrong.append(f"{name}: no guard needs it, and the harmless call got {harmless} "
                         f"({state.why})")
        if name not in NOT_NEEDED and (harmless == "allow" or state.is_deciding):
            wrong.append(f"{name}: a guard needs it, and the harmless call was allowed")
    assert not wrong, "\n".join(wrong)


#: Values that hold quotes, newlines, a leading dash, `$` and backticks.
ODD = "-n 'one' \"two\" $HOME `id` $(id)\nsecond line \\ end"


@needs_bash
@pytest.mark.parametrize("value", [ODD, "-x", "--"])
def test_odd_values_and_names_arrive_byte_for_byte(loadout_clone, monkeypatch,
                                                   session_root, value):
    name = "-it's a \"guard\" $x `y`.py"
    body = OWN + "# 'q' \"d\" $HOME `id`\r\n# no last newline"
    user(loadout_clone, monkeypatch, files=[(name, body)], env_name=value)
    made = script.make(made=MADE)
    assert ("cloud", "environment", value) in {(s.module, s.key, s.text)
                                             for s in made.carried.settings}
    vm = Session(session_root)
    done = vm.run(made.text)
    assert done.returncode == 0, done.stderr
    assert b"moxi cloud script:" not in done.stderr, done.stderr
    env = {**vm.env}
    assert settings.read(env).environment == value
    turns_dir = Path(subprocess.run(["moxi", "config", "turns", "path"], env=vm.env,
                                    capture_output=True, text=True, check=True)
                     .stdout.strip()).parent
    arrived = (turns_dir / "guards" / "1" / name).read_bytes()
    assert arrived == body.replace("\r\n", "\n").encode("utf-8")
    assert vm.state().is_deciding, vm.state().why
    assert vm.decision(LS) == "allow"


# -- today's text, made with the settings of pinned_world -----------------------------------

TODAY_FROM = r'''# moxi cloud script, made 2026-12-08T10:00:00Z
# Environment variables (paste these into the environment's Environment variables box):
#   CLAUDE_CODE_PROMPT_CACHE_TTL=1h

# A step that fails prints its line and the script goes on: a setup script that
# exits non-zero fails the session.
say() { printf 'moxi cloud script: %s\n' "$*" >&2; }

# The core, with uv on Python 3.12.
uv tool install --python 3.12 'moxi @ git+https://github.com/acme/moxi@main#subdirectory=packages/moxi' || say 'installing the core failed; moxi cloud setup won'"'"'t run'
bin_dir="$(uv tool dir --bin 2>/dev/null)" && export PATH="$bin_dir:$PATH"

# cloud and the session's modules; loadout places the skills in the session.
moxi install cloud --none --no-skills --from 'moxi-cloud @ git+https://github.com/acme/moxi@main#subdirectory=packages/cloud' --from 'moxi-loadout @ git+https://github.com/acme/moxi@main#subdirectory=packages/loadout' || say 'installing cloud failed; the session goes on without it'
moxi install loadout --none --no-skills --from 'moxi-loadout @ git+https://github.com/acme/moxi@main#subdirectory=packages/loadout' || say 'installing loadout failed; the session goes on without it'
moxi install memory --none --no-skills --from 'moxi-memory @ git+https://github.com/acme/moxi@main#subdirectory=packages/memory' || say 'installing memory failed; the session goes on without it'

# The block that tells the session's agent to run moxi cloud setup.
claude_dir="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
if ! grep -qxF '<!-- moxi cloud setup block: moxi cloud setup takes it out -->' "$claude_dir/CLAUDE.md" 2>/dev/null; then
  mkdir -p "$claude_dir" && cat >> "$claude_dir/CLAUDE.md" <<'END_OF_CLOUD_BLOCK' || say 'writing the block failed'
<!-- moxi cloud setup block: moxi cloud setup takes it out -->
Before the task, run `moxi cloud setup`. If it prints `attach:` lines, add each repository they name to this session, then run `moxi cloud setup` again. Then read each file its `read:` lines name and follow it.
<!-- moxi cloud setup block end -->
END_OF_CLOUD_BLOCK
fi

# cloud's settings in the session: the loadout repo, the repos table and the
# session record.
moxi config set cloud loadout_repo acme/loadout --by 'moxi cloud script' || say 'setting loadout_repo failed'
moxi config set cloud repos.acme/api '{ memory_repo = "acme/api-memory", environment = "env \"one\"" }' --by 'moxi cloud script' || say 'setting the repos row acme/api failed'
cloud_config="$(moxi config cloud path)" && cloud_dir="$(dirname "$cloud_config")" && mkdir -p "$cloud_dir" && cat > "$cloud_dir/session.toml" <<'END_OF_SESSION_RECORD' || say 'writing the session record failed'
made = "2026-12-08T10:00:00Z"
loadout_path = "dotfiles/loadout"
END_OF_SESSION_RECORD

# notes' catalogue, judged on the machine, for names in the session.
cloud_state="${MOXI_HOME:+$MOXI_HOME/state/cloud}"; [ -n "$cloud_state" ] || cloud_state="${XDG_STATE_HOME:-$HOME/.local/state}/moxi/cloud"; export cloud_state; mkdir -p "$cloud_state" && cat > "$cloud_state/notes-catalogue.json" <<'END_OF_NOTES_CATALOGUE' || say 'writing the notes catalogue failed'
{"made": "2026-12-08T10:00:00Z", "catalogue": [{"name": "api"}]}
END_OF_NOTES_CATALOGUE

# The notes watcher: repo and secrets beside cloud, turns for its hook.
moxi install repo --none --no-skills || say 'installing repo failed; the notes watcher is off'
moxi install secrets --none --no-skills || say 'installing secrets failed; the notes watcher is off'
moxi install turns --none --no-skills || say 'installing turns failed; the notes watcher'"'"'s hook is off'
moxi cloud watch || say 'starting the notes watcher failed'
# A shell starter for shells that read the system-wide start files.
printf '%s\n' 'moxi cloud watch >/dev/null 2>&1 &' > /etc/profile.d/moxi-notes-watch.sh 2>/dev/null || true
grep -qxF 'moxi cloud watch >/dev/null 2>&1 &' /etc/bash.bashrc 2>/dev/null || printf '%s\n' 'moxi cloud watch >/dev/null 2>&1 &' >> /etc/bash.bashrc 2>/dev/null || true
# No watcher pid, state, hook file or work tree in the cached snapshot.
rm -f "$cloud_state/watch.pid" "$cloud_state/watch.json" "$cloud_state/watch-hook.json"
rm -rf "$cloud_state/notes-trees"

exit 0
'''

TODAY_INDEX = r'''# moxi cloud script, made 2026-12-08T10:00:00Z
# Environment variables (paste these into the environment's Environment variables box):
#   CLAUDE_CODE_PROMPT_CACHE_TTL=1h

# A step that fails prints its line and the script goes on: a setup script that
# exits non-zero fails the session.
say() { printf 'moxi cloud script: %s\n' "$*" >&2; }

# The core, with uv on Python 3.12.
uv tool install --python 3.12 moxi || say 'installing the core failed; moxi cloud setup won'"'"'t run'
bin_dir="$(uv tool dir --bin 2>/dev/null)" && export PATH="$bin_dir:$PATH"

# cloud and the session's modules; loadout places the skills in the session.
moxi install cloud --none --no-skills || say 'installing cloud failed; the session goes on without it'
moxi install loadout --none --no-skills || say 'installing loadout failed; the session goes on without it'
moxi install memory --none --no-skills || say 'installing memory failed; the session goes on without it'

# The block that tells the session's agent to run moxi cloud setup.
claude_dir="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
if ! grep -qxF '<!-- moxi cloud setup block: moxi cloud setup takes it out -->' "$claude_dir/CLAUDE.md" 2>/dev/null; then
  mkdir -p "$claude_dir" && cat >> "$claude_dir/CLAUDE.md" <<'END_OF_CLOUD_BLOCK' || say 'writing the block failed'
<!-- moxi cloud setup block: moxi cloud setup takes it out -->
Before the task, run `moxi cloud setup`. If it prints `attach:` lines, add each repository they name to this session, then run `moxi cloud setup` again. Then read each file its `read:` lines name and follow it.
<!-- moxi cloud setup block end -->
END_OF_CLOUD_BLOCK
fi

# cloud's settings in the session: the loadout repo, the repos table and the
# session record.
moxi config set cloud loadout_repo acme/loadout --by 'moxi cloud script' || say 'setting loadout_repo failed'
moxi config set cloud repos.acme/api '{ memory_repo = "acme/api-memory", environment = "env \"one\"" }' --by 'moxi cloud script' || say 'setting the repos row acme/api failed'
cloud_config="$(moxi config cloud path)" && cloud_dir="$(dirname "$cloud_config")" && mkdir -p "$cloud_dir" && cat > "$cloud_dir/session.toml" <<'END_OF_SESSION_RECORD' || say 'writing the session record failed'
made = "2026-12-08T10:00:00Z"
loadout_path = "dotfiles/loadout"
END_OF_SESSION_RECORD

# notes' catalogue, judged on the machine, for names in the session.
cloud_state="${MOXI_HOME:+$MOXI_HOME/state/cloud}"; [ -n "$cloud_state" ] || cloud_state="${XDG_STATE_HOME:-$HOME/.local/state}/moxi/cloud"; export cloud_state; mkdir -p "$cloud_state" && cat > "$cloud_state/notes-catalogue.json" <<'END_OF_NOTES_CATALOGUE' || say 'writing the notes catalogue failed'
{"made": "2026-12-08T10:00:00Z", "catalogue": [{"name": "api"}]}
END_OF_NOTES_CATALOGUE

# The notes watcher: repo and secrets beside cloud, turns for its hook.
moxi install repo --none --no-skills || say 'installing repo failed; the notes watcher is off'
moxi install secrets --none --no-skills || say 'installing secrets failed; the notes watcher is off'
moxi install turns --none --no-skills || say 'installing turns failed; the notes watcher'"'"'s hook is off'
moxi cloud watch || say 'starting the notes watcher failed'
# A shell starter for shells that read the system-wide start files.
printf '%s\n' 'moxi cloud watch >/dev/null 2>&1 &' > /etc/profile.d/moxi-notes-watch.sh 2>/dev/null || true
grep -qxF 'moxi cloud watch >/dev/null 2>&1 &' /etc/bash.bashrc 2>/dev/null || printf '%s\n' 'moxi cloud watch >/dev/null 2>&1 &' >> /etc/bash.bashrc 2>/dev/null || true
# No watcher pid, state, hook file or work tree in the cached snapshot.
rm -f "$cloud_state/watch.pid" "$cloud_state/watch.json" "$cloud_state/watch-hook.json"
rm -rf "$cloud_state/notes-trees"

exit 0
'''


def test_a_sessions_repo_installs_sessions_with_secrets_and_carries_the_row(loadout_clone):
    ready(loadout_clone)
    plain = script.make(made="2026-12-08T10:00:00Z").text
    assert not any(line.startswith("moxi install sessions ") for line in plain.splitlines())
    config.change_table("cloud", "repos.acme/api", "set",
                        '{ sessions_repo = "acme/api-sessions", sessions_folders = '
                        '["/home/you/api", "C:\\\\Users\\\\you\\\\api"], sessions_most = 30, '
                        'sessions_days = 14 }', by="test")
    made = script.make(made="2026-12-08T10:00:00Z")
    # The key sessions_most took the place of is said once and left out of the row.
    assert made.told == (repos.replaced_line(repos.find("acme/api")),)
    text = made.text
    [install] = [line for line in text.splitlines()
                 if line.startswith("moxi install sessions ")]
    assert "--with secrets" in install and "#subdirectory=packages/sessions'" in install
    [row_line] = [line for line in text.splitlines()
                  if line.startswith("moxi config set cloud repos.acme/api ")]
    value = shlex.split(row_line)[5]
    assert tomllib.loads(f"row = {value}")["row"] == {
        "sessions_repo": "acme/api-sessions",
        "sessions_folders": ["/home/you/api", "C:\\Users\\you\\api"], "sessions_most": 30}


def test_sessions_comes_once_with_the_configured_extras(loadout_clone):
    ready(loadout_clone, 'modules = ["sessions"]\nextras = { sessions = ["ui"] }\n')
    config.change_table("cloud", "repos.acme/web", "set",
                        '{ sessions_repo = "acme/web-sessions" }', by="test")
    text = script.make(made="2026-12-08T10:00:00Z").text
    [install] = [line for line in text.splitlines()
                 if line.startswith("moxi install sessions ")]
    assert "--with ui,secrets" in install
