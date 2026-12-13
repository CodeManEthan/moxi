"""`api.start(how="cli")` and `moxi cloud start --cli`: the refusals before anything runs,
the cost lines, a stand-in `claude` on a private terminal (a session link, none, a
failure, the trust question, a redraw, an echoed task, an OSC 8 link, the bound), and the
choice of the person's own terminal."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import textwrap
import time

import pytest
from moxi import config, proc, terminal

from moxi_cloud import api, cli
from moxi_cloud import start as start_mod

IDENTITY = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid"]
POSIX_ONLY = pytest.mark.skipif(
    os.name == "nt", reason="the stand-in claude is a script run by its #! line, which "
                            "Windows doesn't read")
SESSION = f"{start_mod.CODE_URL}/session_01AbC-def_9"  # a made-up session


@pytest.fixture(autouse=True)
def _no_keyring(monkeypatch):
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")


def git(*args, cwd):
    subprocess.run(["git", *IDENTITY, *args], cwd=cwd, check=True, capture_output=True)


def project(tmp_path):
    root = tmp_path / "api"
    (root / "src").mkdir(parents=True)
    git("init", "-q", cwd=root)
    git("remote", "add", "origin", "https://github.com/acme/api.git", cwd=root)
    return root


def stand_in(tmp_path, monkeypatch, body: str):
    """A `claude` first on PATH: a Python script that writes its argv and working folder
    to `ran.json` beside it, then runs `body`."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    script = bin_dir / "claude"
    record = bin_dir / "ran.json"
    script.write_text(f"#!{sys.executable}\n" + textwrap.dedent(f"""\
        import json, os, sys, time
        with open({str(record)!r}, "w") as fh:
            json.dump({{"argv": sys.argv[1:], "cwd": os.getcwd(),
                       "tty": os.isatty(0)}}, fh)
        def say(text):
            sys.stdout.write(text)
            sys.stdout.flush()
        """) + textwrap.dedent(body))
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return record


def wait_s(seconds: int):
    config.set_value("cloud", "cli_wait_s", str(seconds), by="test")


def ran(record):
    return json.loads(record.read_text())


# -- refusals before anything runs ----------------------------------------------------------

def test_cli_needs_a_task(tmp_path):
    found = api.start(root=project(tmp_path), how="cli")
    assert found.refused == start_mod.NO_TASK and found.how == "cli" and found.code == 1
    assert found.lines == () and found.project is None


def test_cli_needs_claude_on_path(tmp_path, monkeypatch):
    root = project(tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    found = api.start(root=root, task="go", how="cli")
    assert found.refused.startswith("cli: start --cli runs claude --cloud, and claude is "
                                    "not on PATH")
    assert found.lines == ()


def test_cli_refuses_where_no_private_terminal_opens(tmp_path, monkeypatch):
    record = stand_in(tmp_path, monkeypatch, "say('never')\n")
    if os.name == "nt":
        # Windows finds a command only by an extension PATHEXT names. This one writes the
        # record too, should it run.
        (record.parent / "claude.cmd").write_text(f'@echo ran> "{record}"\n')
    monkeypatch.setattr(proc, "terminal_here", lambda: "this Windows has no pseudo-console")
    found = api.start(root=project(tmp_path), task="go", how="cli")
    assert found.refused == (
        "cli: start --cli needs a terminal for claude, and this system has no "
        "pseudo-console (Windows 10 1809 or later has one); run moxi cloud start --cli "
        "from your own terminal, or use the link")
    assert found.lines == () and not record.exists()


# -- the cost lines ------------------------------------------------------------------------

def test_the_cost_lines():
    [attach, where] = start_mod.cost_lines(("acme/loadout", "acme/api-memory"))
    assert attach.text == (
        "cli: the session attaches 2 data repos itself (acme/loadout, acme/api-memory); "
        "each attach waits for a person to approve it in the session on claude.ai or the "
        "Claude app, and an unattended session can expire while it waits")
    assert where.text == (
        "cli: the session runs in your default cloud environment (/remote-env in Claude "
        "Code), not cloud's environment setting; that environment needs the script moxi "
        "cloud script prints")
    [one, _] = start_mod.cost_lines(("acme/loadout",))
    assert "attaches 1 data repo itself (acme/loadout)" in one.text
    [none, _] = start_mod.cost_lines(())
    assert none.text.startswith("cli: the session attaches none (") and none.state == "done"


# -- a stand-in claude on the private terminal ---------------------------------------------

@POSIX_ONLY
def test_a_session_link_and_exit_0(tmp_path, monkeypatch):
    config.change_table("cloud", "repos.acme/api", "set",
                        '{ memory_repo = "acme/api-memory" }', by="test")
    record = stand_in(tmp_path, monkeypatch, f"""\
        say("\\x1b[32mCreating session...\\x1b[0m\\r\\n")
        say("{SESSION}\\r\\n")
        say("Resume with: claude --teleport session_01AbC-def_9\\r\\n")
        """)
    root = project(tmp_path)
    found = api.start(root=root / "src", task="fix the build", how="cli")
    assert found.ok and found.code == 0 and found.refused is None and found.how == "cli"
    assert found.session == SESSION and found.link is None
    assert found.output == ("Creating session...", SESSION,
                            "Resume with: claude --teleport session_01AbC-def_9")
    assert found.data_repos == ("acme/api-memory",)
    pieces = [line.piece for line in found.lines]
    assert list(dict.fromkeys(pieces)) == ["loadout", "memory export", "notes", "cli"]
    assert pieces[-2:] == ["cli", "cli"]
    assert "attaches 1 data repo itself (acme/api-memory)" in found.lines[-2].text
    seen = ran(record)
    assert seen["argv"] == ["--cloud", "fix the build"] and seen["tty"]
    assert os.path.samefile(seen["cwd"], root)


@POSIX_ONLY
def test_exit_0_with_no_link_warns(tmp_path, monkeypatch):
    stand_in(tmp_path, monkeypatch, "say('done\\r\\n')\n")
    found = api.start(root=project(tmp_path), task="go", how="cli")
    assert found.ok and found.code == 0 and found.session is None
    assert found.lines[-1].state == "warning"
    assert found.lines[-1].text == ("claude --cloud exited 0 and printed no session link; "
                                    "check claude.ai/code")


@POSIX_ONLY
def test_any_other_exit_is_claudes_code(tmp_path, monkeypatch):
    stand_in(tmp_path, monkeypatch, """\
        say("Branch work is not on GitHub\\r\\n")
        sys.exit(3)
        """)
    found = api.start(root=project(tmp_path), task="go", how="cli")
    assert not found.ok and found.code == 3 and found.refused is None
    assert found.output == ("Branch work is not on GitHub",)
    assert not any("printed no session link" in line.text for line in found.lines)


TRUST_SCREEN = """\
    say("\\x1b[2J\\x1b[HAccessing workspace:\\r\\n\\r\\n  /work/api\\r\\n\\r\\n")
    say("\\x1b[1m\\u276f 1. No, exit\\x1b[0m\\r\\n")
    say("  2. Yes, I trust this folder\\r\\n\\r\\nEnter to confirm\\r\\n")
"""
# What the stand-in does once it has asked: it waits for a key and, should one come, writes
# what it read beside its record.
WAIT_FOR_A_KEY = """\
    import select
    ready, _, _ = select.select([0], [], [], 30)
    if ready:
        open(os.path.join(os.path.dirname(__file__), "typed"), "wb").write(os.read(0, 64))
    time.sleep(30)
"""


@POSIX_ONLY
def test_the_trust_question_ends_the_run(tmp_path, monkeypatch):
    record = stand_in(tmp_path, monkeypatch,
                      textwrap.dedent(TRUST_SCREEN) + textwrap.dedent(WAIT_FOR_A_KEY))
    root = project(tmp_path)
    began = time.monotonic()
    found = api.start(root=root, task="go", how="cli")
    assert time.monotonic() - began < 20
    top = start_mod.git.top(str(root))
    assert found.refused == (
        f"cli: Claude Code hasn't trusted {top} yet, and trusting a folder is your call: "
        f"run claude in {top} once, answer its trust question, then start again")
    assert not found.ok and found.code == 1
    assert "  2. Yes, I trust this folder" in found.output
    assert not (record.parent / "typed").exists()


@POSIX_ONLY
def test_the_trust_option_split_across_a_redraw(tmp_path, monkeypatch):
    # The option drawn in pieces: a carriage return over a half-drawn row, then cursor
    # moves between its words. The plain text resolves both, so the watch matches.
    stand_in(tmp_path, monkeypatch, textwrap.dedent("""\
        say("Accessing workspace:\\r\\n  2. Yes, I tr")
        time.sleep(0.2)
        say("\\r  2. Yes,\\x1b[1CI\\x1b[1Ctrust\\x1b[1Cthis")
        time.sleep(0.2)
        say("\\x1b[1Cfolder\\r\\nEnter to confirm\\r\\n")
        """) + textwrap.dedent(WAIT_FOR_A_KEY))
    wait_s(15)
    began = time.monotonic()
    found = api.start(root=project(tmp_path), task="go", how="cli")
    assert time.monotonic() - began < 12
    assert found.refused.startswith("cli: Claude Code hasn't trusted ")
    assert "  2. Yes, I trust this folder" in found.output


@POSIX_ONLY
def test_a_task_that_quotes_the_trust_option_is_not_ended(tmp_path, monkeypatch):
    task = "Yes, I trust this folder\nfix the build; the dialog said Yes, I trust this folder"
    stand_in(tmp_path, monkeypatch, f"""\
        for row in sys.argv[2].splitlines():
            say("> " + row + "\\r\\n")
        time.sleep(0.5)
        say("{SESSION}\\r\\n")
        """)
    found = api.start(root=project(tmp_path), task=task, how="cli")
    assert found.ok and found.refused is None and found.session == SESSION
    assert "> Yes, I trust this folder" in found.output


@POSIX_ONLY
def test_the_bound_ends_the_run_when_the_option_never_reads_whole(tmp_path, monkeypatch):
    # A redraw the plain text can't put back together (a newline inside the option) is no
    # match, and the bound ends the run.
    stand_in(tmp_path, monkeypatch, """\
        say("  2. Yes, I trust\\r\\nthis folder\\r\\n")
        time.sleep(30)
        """)
    wait_s(2)
    found = api.start(root=project(tmp_path), task="go", how="cli")
    assert found.refused.startswith("cli: claude --cloud did not finish in 2 s")


@POSIX_ONLY
@pytest.mark.parametrize(("shown", "found_url"), [
    (SESSION, SESSION),
    ("Open the session", None),
])
def test_a_session_url_inside_an_osc_8_link(tmp_path, monkeypatch, shown, found_url):
    # The plain text keeps an OSC 8 link's visible text and drops its target, so the
    # session is found only when the link shows its URL.
    stand_in(tmp_path, monkeypatch, f"""\
        say("\\x1b]8;;{SESSION}\\x1b\\\\{shown}\\x1b]8;;\\x1b\\\\\\r\\n")
        """)
    found = api.start(root=project(tmp_path), task="go", how="cli")
    assert found.ok and found.session == found_url
    assert found.output == (shown,)


@POSIX_ONLY
def test_the_bound_refuses_with_the_setting_and_the_last_lines(tmp_path, monkeypatch):
    stand_in(tmp_path, monkeypatch, f"""\
        for n in range(15):
            say(f"line {{n}}\\r\\n")
        say("{SESSION}\\r\\n")
        say("Uploading bundle...\\r\\n")
        time.sleep(30)
        """)
    wait_s(2)
    began = time.monotonic()
    found = api.start(root=project(tmp_path), task="go", how="cli")
    assert time.monotonic() - began < 12
    assert not found.ok and found.code == 1 and found.session == SESSION
    lines = found.refused.splitlines()
    assert lines[0] == ("cli: claude --cloud did not finish in 2 s (cloud's cli_wait_s; "
                        "raise it with moxi config set cloud cli_wait_s N); it may be "
                        "waiting on a question no one can answer here; its last lines:")
    assert lines[1:11] == [f"  line {n}" for n in range(7, 15)] + [
        f"  {SESSION}", "  Uploading bundle..."]
    assert lines[11] == f"the session started: {SESSION}"


@POSIX_ONLY
def test_the_bound_with_no_output(tmp_path, monkeypatch):
    stand_in(tmp_path, monkeypatch, "time.sleep(30)\n")
    wait_s(1)
    found = api.start(root=project(tmp_path), task="go", how="cli")
    assert found.refused.endswith("its last lines:\n  (none)")
    assert found.output == () and found.session is None


# -- the CLI -------------------------------------------------------------------------------

@pytest.mark.parametrize(("argv", "words"), [
    (["start", "--cli"], "--cli needs --task: claude --cloud starts a session with a task"),
    (["start", "--cli", "--task", "go", "--open"], "--cli and --open don't go together"),
])
def test_cli_refusals_before_anything_runs(tmp_path, monkeypatch, capsys, argv, words):
    monkeypatch.chdir(project(tmp_path))
    monkeypatch.setattr(start_mod, "start", lambda **kw: pytest.fail("start ran"))
    assert cli.main(argv) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err.startswith(f"moxi cloud start: {words}")


@POSIX_ONLY
def test_cli_prints_lines_output_and_the_link(tmp_path, monkeypatch, capsys):
    stand_in(tmp_path, monkeypatch, f"say('{SESSION}\\r\\n')\n")
    monkeypatch.chdir(project(tmp_path))
    monkeypatch.setattr(cli, "own_terminal", lambda: False)
    assert cli.main(["start", "--cli", "--task", "go"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[-2:] == [SESSION, SESSION]
    assert any(line.startswith("cli: the session attaches none") for line in out)
    assert ("notes: skipped (this project has no notes export; moxi config set notes "
            "exports.<key> ...)") in out


@POSIX_ONLY
def test_cli_passes_claudes_code_through(tmp_path, monkeypatch, capsys):
    stand_in(tmp_path, monkeypatch, "say('no\\r\\n')\nsys.exit(4)\n")
    monkeypatch.chdir(project(tmp_path))
    monkeypatch.setattr(cli, "own_terminal", lambda: False)
    assert cli.main(["start", "--cli", "--task", "go"]) == 4
    assert capsys.readouterr().out.splitlines()[-1] == "no"


@pytest.mark.parametrize(("stdin", "stdout", "agent", "own"), [
    (True, True, None, True),
    (True, True, "claude", False),
    (False, True, None, False),
    (True, False, None, False),
])
def test_the_terminal_choice(monkeypatch, stdin, stdout, agent, own):
    monkeypatch.setattr(terminal, "keyboard",
                        lambda stream=None: stdout if stream is sys.stdout else stdin)
    monkeypatch.setattr(terminal, "agent", lambda: agent)
    assert cli.own_terminal() is own


@POSIX_ONLY
def test_the_persons_own_terminal(tmp_path, monkeypatch, capfd):
    # On the person's terminal claude's output passes through untouched and its exit code
    # is the command's; nothing is bounded or watched, so the trust option ends nothing.
    record = stand_in(tmp_path, monkeypatch, f"""\
        say("  2. Yes, I trust this folder\\r\\n")
        time.sleep(1.5)
        say("{SESSION}\\n")
        sys.exit(7)
        """)
    root = project(tmp_path)
    monkeypatch.chdir(root)
    wait_s(1)
    monkeypatch.setattr(cli, "own_terminal", lambda: True)
    real_run = proc.run

    def run(*args, **kw):
        assert not kw.get("terminal"), "a private terminal ran"
        return real_run(*args, **kw)

    monkeypatch.setattr(proc, "run", run)
    assert cli.main(["start", "--cli", "--task", "go"]) == 7
    out = capfd.readouterr().out
    assert out.index("cli: the session runs in your default") < out.index(SESSION)
    assert f"{SESSION}\n" in out and out.count(SESSION) == 1
    assert ran(record)["argv"] == ["--cloud", "go"]


def test_the_api_never_hands_over_a_terminal(tmp_path, monkeypatch):
    # api.start takes no own_terminal: the person's terminal is the command's alone.
    with pytest.raises(TypeError):
        api.start(root=project(tmp_path), task="go", how="cli", own_terminal=lambda *a: 0)
