"""`moxi.git`: one way of running git, and an answer that says what happened."""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from moxi import git, paths, proc
from moxi_dev.testing import PROC_WAIT_S, console_script

POSIX = pytest.mark.skipif(sys.platform == "win32", reason="git for Windows brings its own ssh")

#: A stand-in git that notes that it ran, beside itself.
NOTES_ITS_RUN = """
import pathlib, sys
pathlib.Path(__file__).with_name("ran.txt").write_text(" ".join(sys.argv[1:]))
print("the stand-in")
"""


@pytest.fixture(autouse=True)
def own_config(tmp_path, monkeypatch):
    """No config of the account's, and a name to commit under."""
    if shutil.which("git") is None:
        pytest.skip("no git")
    for name in (*git.LOCAL_VARS, *git.PATHSPEC_VARS, "GIT_SSH", "GIT_SSH_COMMAND"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "test@example.com")


def must(root, *args, **options) -> git.Answer:
    answer = git.run(root, *args, **options)
    assert answer.ok, answer.said
    return answer


def new_repo(path: Path, *, branch: str = "main") -> Path:
    path.mkdir(parents=True)
    must(path, "init", "-q", "-b", branch)
    return path


@pytest.fixture
def repo(tmp_path) -> Path:
    """A repository with one commit on `main`."""
    root = new_repo(tmp_path / "repo")
    (root / "a.txt").write_bytes(b"a\n")
    must(root, "add", ".")
    must(root, "commit", "-q", "-m", "start")
    return root


class Calls(list):
    """The options of each `proc.run` the module made, its command as `argv`."""


@pytest.fixture
def calls(monkeypatch) -> Calls:
    """`proc.run` replaced by one that notes the call and exits 0, or gives the next of
    `calls.ends`: an exception to raise, or an exit code with its stderr."""
    seen = Calls()
    seen.ends = []

    def run(argv, **options):
        seen.append({"argv": argv, **options})
        end = seen.ends.pop(0) if seen.ends else (0, b"")
        if isinstance(end, BaseException):
            raise end
        return subprocess.CompletedProcess(argv, end[0], b"", end[1])

    monkeypatch.setattr(proc, "run", run)
    return seen


# -- the five answers ----------------------------------------------------------------------

def test_a_git_that_exits_0_is_ok(repo):
    answer = git.run(repo, "rev-parse", "--abbrev-ref", "HEAD")
    assert (answer.state, answer.code, answer.ok, answer.answered) == (git.OK, 0, True, True)
    assert (answer.out, answer.text, answer.shown, answer.line) == (
        b"main\n", "main\n", "main\n", "main")
    assert answer.said == ""
    assert os.path.isabs(answer.argv[0])
    assert answer.argv[1:] == ("-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD")


def test_any_other_exit_is_failed_and_keeps_its_code_and_words(repo):
    no = git.run(repo, "config", "--get", "no.such")
    assert (no.state, no.code, no.ok, no.answered) == (git.FAILED, 1, False, True)
    assert no.said == "git exited 1"
    bad = git.run(repo, "rev-parse", "--verify", "no-such-branch")
    assert (bad.state, bad.code) == (git.FAILED, 128)
    assert bad.said == " ".join(bad.err.decode().split())


def test_a_place_outside_git_is_no_repo_only_when_asked_for(tmp_path):
    assert git.run(tmp_path, "rev-parse", "HEAD").state == git.FAILED
    answer = git.run(tmp_path, "rev-parse", "HEAD", tell_no_repo=True)
    assert (answer.state, answer.code, answer.ok, answer.answered) == (
        git.NO_REPO, 128, False, True)
    assert answer.argv[-2:] == ("rev-parse", "HEAD")


def test_a_git_ended_before_it_finished_gave_no_answer(tmp_path):
    program = console_script(tmp_path, "git", """
import os, signal, sys
print("half", file=sys.stderr, flush=True)
if sys.platform == "win32":
    import ctypes
    ctypes.windll.kernel32.ExitProcess(ctypes.c_uint(0xC000013A))
os.kill(os.getpid(), signal.SIGTERM)
""")
    answer = git.run(tmp_path, "status", program=program)
    code, how = ((0xC000013A, "with code 0xC000013A") if sys.platform == "win32"
                 else (-15, "by SIGTERM"))
    assert (answer.state, answer.code, answer.ok, answer.answered) == (
        git.FAILED, code, False, False)
    assert answer.said == f"git was ended {how}: half"
    assert answer.completed().returncode == code


def test_at_the_limit_git_and_what_it_started_are_gone(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    program = console_script(bin_dir, "git", """
import pathlib, subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
here = pathlib.Path(__file__)
here.with_name("child.tmp").write_text(str(child.pid))
here.with_name("child.tmp").replace(here.with_name("child.pid"))
print("half", flush=True)
time.sleep(120)
""")
    marker = bin_dir / "child.pid"
    for limit_s in (3.0, 20.0):  # the longer one for a machine too busy to start it in 3
        answer = git.run(tmp_path, "status", timeout_s=limit_s, program=program)
        assert (answer.state, answer.code, answer.ok, answer.answered) == (
            git.TIMED_OUT, None, False, False)
        assert answer.said == f"git gave no answer in {limit_s:g} seconds"
        if marker.exists():
            break
    pid = int(marker.read_text())
    end = time.monotonic() + PROC_WAIT_S
    while (left := proc.identity(pid)) is not None and proc.alive(left):
        assert time.monotonic() < end, "the child git started still runs"
        time.sleep(0.05)


def test_a_missing_git_is_not_run_and_one_right_here_is_left_alone(
        tmp_path, monkeypatch):
    here = tmp_path / "here"
    empty = tmp_path / "empty"
    here.mkdir()
    empty.mkdir()
    console_script(here, "git", NOTES_ITS_RUN)
    monkeypatch.chdir(here)
    monkeypatch.setenv("PATH", str(empty))
    answer = git.run(here, "status")
    assert (answer.state, answer.code, answer.ok, answer.answered) == (
        git.NOT_RUN, None, False, False)
    assert answer.said == "no git is on PATH"
    assert git.find() is None
    assert not (here / "ran.txt").exists()


def test_a_git_the_system_cannot_start_is_not_run(tmp_path):
    answer = git.run(tmp_path, "status", program=tmp_path / "gone" / "git")
    assert answer.state == git.NOT_RUN
    assert answer.said.startswith("git could not run: ")
    with pytest.raises(OSError):
        answer.completed()


# -- the look ------------------------------------------------------------------------------

def test_git_answers_in_the_users_language_and_the_look_still_tells(tmp_path, monkeypatch):
    plain = git.run(tmp_path, "rev-parse", "HEAD", extra_env={"LC_ALL": "C"})
    for name, value in (("LANGUAGE", "de"), ("LANG", "de_DE.UTF-8"),
                        ("LC_ALL", "de_DE.UTF-8")):
        monkeypatch.setenv(name, value)
    answer = git.run(tmp_path, "rev-parse", "HEAD", tell_no_repo=True)
    if answer.err == plain.err:
        pytest.skip("no German git here")
    assert answer.state == git.NO_REPO
    assert b"not a git repository" not in answer.err


def test_the_look_finds_the_repository_of_a_git_dir_option(tmp_path, repo):
    lead = ("--git-dir", repo / ".git")
    answer = git.run(tmp_path, *lead, "rev-parse", "--verify", "no-such", tell_no_repo=True)
    assert (answer.state, answer.code) == (git.FAILED, 128)


def test_the_look_finds_a_bare_repository_and_an_unborn_branch(tmp_path):
    bare = tmp_path / "bare.git"
    must(None, "init", "-q", "--bare", bare)
    assert git.run(bare, "rev-parse", "--show-toplevel", tell_no_repo=True).state == git.FAILED
    unborn = new_repo(tmp_path / "unborn")
    assert git.run(unborn, "rev-parse", "--verify", "HEAD",
                   tell_no_repo=True).state == git.FAILED


def test_a_root_that_is_gone_is_failed(tmp_path):
    answer = git.run(tmp_path / "gone", "rev-parse", "HEAD", tell_no_repo=True)
    assert (answer.state, answer.code) == (git.FAILED, 128)


@pytest.mark.parametrize("end", [
    subprocess.TimeoutExpired(["git"], 1), OSError("no more processes"),
    (128, b"fatal: detected dubious ownership"), (0, b"")])
def test_a_look_that_does_not_find_out_leaves_the_first_answer(calls, tmp_path, end):
    calls.ends[:] = [(128, b"the first words"), end]
    answer = git.run(tmp_path, "status", tell_no_repo=True)
    assert (answer.state, answer.code, answer.err) == (git.FAILED, 128, b"the first words")
    assert answer.argv[-1] == "status"
    assert len(calls) == 2


def test_the_look_keeps_the_options_and_env_and_spends_what_is_left(
        calls, tmp_path, monkeypatch):
    calls.ends[:] = [(128, b""), (128, b"fatal: not a git repository")]
    first = proc.run

    def slow(argv, **options):
        time.sleep(0.05)
        return first(argv, **options)

    monkeypatch.setattr(proc, "run", slow)
    lead = ["-c", "a.b=c", "--git-dir", "x", "--no-pager"]
    answer = git.run(tmp_path, *lead, "log", "-1", tell_no_repo=True, timeout_s=9,
                     extra_env={"ONLY": "here"})
    assert answer.state == git.NO_REPO
    one, look = calls
    assert look["argv"] == [one["argv"][0], "-C", str(tmp_path), *lead, "rev-parse",
                            "--git-dir"]
    assert look["env"] == {**one["env"], "LC_ALL": "C"}
    assert one["env"].get("LC_ALL") == os.environ.get("LC_ALL")
    assert one["timeout_s"] == 9
    assert 0 < look["timeout_s"] <= 9 - 0.04


def test_no_look_follows_another_exit_or_a_call_that_did_not_ask(calls, tmp_path):
    calls.ends[:] = [(1, b""), (128, b"")]
    assert git.run(tmp_path, "status", tell_no_repo=True).code == 1
    assert git.run(tmp_path, "status").code == 128
    assert len(calls) == 2


@pytest.mark.parametrize("args", [
    ("version",), ("--version",), (), ("init",), ("clone", "x"), ("push",),
    ("remote", "-v", "update"), ("-c", "a.b=c", "ls-remote"),
    ("diff", "--no-index", "a", "b")])
def test_tell_no_repo_is_refused_where_128_says_nothing_of_the_root(calls, tmp_path, args):
    with pytest.raises(ValueError, match="tell_no_repo"):
        git.run(tmp_path, *args, tell_no_repo=True)
    assert not calls


# -- which repository ----------------------------------------------------------------------

def test_the_root_given_wins_over_the_env(tmp_path, repo, monkeypatch):
    other = new_repo(tmp_path / "other", branch="elsewhere")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    ask = ("symbolic-ref", "--short", "HEAD")
    assert git.run(repo, *ask).line == "main"
    assert git.run(repo, *ask, env=dict(os.environ)).line == "main"
    assert git.run(repo, *ask, clean_env=False).line == "elsewhere"
    assert git.run(repo, *ask, extra_env={"GIT_DIR": str(other / ".git")}).line == "elsewhere"


def test_names_outside_ascii_are_read_back_and_opened(tmp_path):
    root = new_repo(tmp_path / "Käse-文", branch="ärger-枝")
    assert git.run(root, "symbolic-ref", "--short", "HEAD").line == "ärger-枝"
    top = Path(git.run(root, "rev-parse", "--show-toplevel").line)
    assert top.samefile(root)


def test_every_name_the_installed_git_gives_is_in_the_list():
    named = must(None, "rev-parse", "--local-env-vars").text.split()
    assert named
    assert set(named) <= set(git.LOCAL_VARS)


def test_no_root_gives_no_c_option(calls):
    git.run(None, "version")
    assert calls[0]["argv"][1:] == ["version"]


# -- the environment -----------------------------------------------------------------------

def test_the_env_is_built_in_order(calls, tmp_path):
    given = {"PATH": os.environ["PATH"], "KEPT": "1", "GIT_DIR": "x",
             "GIT_LITERAL_PATHSPECS": "1", "GIT_CONFIG_COUNT": "0",
             "GIT_TERMINAL_PROMPT": "1"}
    before = dict(given)
    rest = {"PATH": given["PATH"], "KEPT": "1"}

    def built(**options) -> dict:
        git.run(tmp_path, "status", env=given, **options)
        return calls[-1]["env"]

    assert built() == {**rest, "GIT_CONFIG_COUNT": "0", "GIT_TERMINAL_PROMPT": "0"}
    assert built(keep_config=False) == {**rest, "GIT_TERMINAL_PROMPT": "0"}
    assert built(asks=True) == {**rest, "GIT_CONFIG_COUNT": "0", "GIT_TERMINAL_PROMPT": "1"}
    assert built(clean_env=False) == {**given, "GIT_TERMINAL_PROMPT": "0"}
    extra = {"GIT_TERMINAL_PROMPT": "7", "GIT_DIR": "y", "KEPT": "2"}
    assert built(extra_env=extra) == {"PATH": given["PATH"], "GIT_CONFIG_COUNT": "0", **extra}
    assert given == before


@pytest.mark.parametrize("options", [{}, {"clean_env": False},
                                     {"clean_env": False, "asks": True}])
def test_git_always_gets_the_env_the_call_built(calls, tmp_path, options):
    before = dict(os.environ)
    calls.ends[:] = [(128, b""), (0, b"")]
    git.run(tmp_path, "status", tell_no_repo=True, **options)
    assert len(calls) == 2
    for call in calls:
        assert isinstance(call["env"], dict)
        assert call["env"]["PATH"] == os.environ["PATH"]
    assert dict(os.environ) == before


def test_the_functions_that_give_an_env_give_a_new_one_each_time(monkeypatch):
    monkeypatch.setenv("GIT_DIR", "x")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "0")
    before = dict(os.environ)
    less = {name: value for name, value in before.items() if name != "GIT_DIR"}
    assert git.without_repo() == less
    assert git.env() == {**less, "GIT_TERMINAL_PROMPT": "0"}
    assert git.env(clean_env=False, asks=True) == before
    assert "GIT_CONFIG_COUNT" not in git.without_repo(keep_config=False)
    assert git.without_repo({"GIT_DIR": "x", "A": "b"}) == {"A": "b"}
    for made in (git.env(), git.env(clean_env=False, asks=True), git.without_repo()):
        made["NEW"] = "1"
    assert dict(os.environ) == before


def test_on_windows_a_name_counts_whatever_its_case(monkeypatch):
    monkeypatch.setattr(git, "_WINDOWS", True)
    given = {"Path": "p", "Git_Dir": "x", "git_terminal_prompt": "1"}
    assert git.without_repo(given) == {"PATH": "p", "GIT_TERMINAL_PROMPT": "1"}
    assert git.env(given, extra_env={"path": "q"}) == {"PATH": "q",
                                                       "GIT_TERMINAL_PROMPT": "0"}


# -- finding git ---------------------------------------------------------------------------

def test_git_is_looked_up_on_the_path_it_will_get(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    program = console_script(bin_dir, "git", NOTES_ITS_RUN)
    env = {**os.environ, "PATH": str(bin_dir)}
    assert Path(git.find(env)) == program
    assert git.run(None, "one", env=env).line == "the stand-in"
    assert git.run(None, "two", extra_env={"PATH": str(bin_dir)}).line == "the stand-in"
    monkeypatch.chdir(tmp_path)
    found = git.find({**env, "PATH": "bin"})
    assert os.path.isabs(found)
    assert Path(found).samefile(program)


def test_a_program_given_is_started_by_its_full_path(tmp_path, monkeypatch, calls):
    monkeypatch.chdir(tmp_path)
    git.run(None, "status", program=os.path.join("bin", "git"))
    assert calls[0]["argv"][0] == os.path.join(os.getcwd(), "bin", "git")


def test_a_program_given_by_its_bare_name_is_looked_up(tmp_path, monkeypatch, calls):
    monkeypatch.chdir(tmp_path)
    console_script(tmp_path, "git", NOTES_ITS_RUN)
    empty = tmp_path / "empty"
    empty.mkdir()
    answer = git.run(None, "status", program="git", extra_env={"PATH": str(empty)})
    assert answer.state == git.NOT_RUN
    assert not calls


# -- questions and windows -----------------------------------------------------------------

@pytest.mark.parametrize(("args", "options", "batch", "hidden"), [
    (("status",), {}, False, True),
    (("fetch",), {}, True, True),
    (("-c", "a.b=c", "fetch"), {}, True, True),
    (("remote", "-v", "update"), {}, True, True),
    (("remote", "get-url", "origin"), {}, False, True),
    (("remote", "add", "x", "url"), {}, False, True),
    (("remote", "add", "-f", "x", "url"), {}, True, True),
    (("remote", "-v", "add", "x", "url", "--fetch"), {}, True, True),
    (("remote", "add", "-ft", "main", "x", "url"), {}, True, True),
    (("push",), {}, True, False),
    (("pull",), {}, True, False),
    (("commit",), {}, False, False),
    (("tag", "v1"), {}, False, False),
    (("status",), {"asks": True}, False, False),
    (("fetch",), {"asks": True}, False, False),
    (("-c", "Core.SSHCommand=mine", "fetch"), {}, False, False),
])
def test_what_git_may_ask_and_whether_its_window_is_hidden(calls, tmp_path, args, options,
                                                           batch, hidden):
    calls.ends[:] = [(1, b"")] if batch else []  # no core.sshCommand
    git.run(tmp_path, *args, **options)
    assert len(calls) == 1 + batch
    assert calls[-1]["env"].get("GIT_SSH_COMMAND") == (git.BATCH_SSH if batch else None)
    assert calls[-1]["no_window"] is hidden


@pytest.mark.parametrize("how", ["env", "extra_env", "GIT_SSH", "config", "counted config"])
def test_the_users_own_ssh_is_kept_and_its_window_shown(repo, monkeypatch, how):
    options = {}
    if how == "env":
        monkeypatch.setenv("GIT_SSH_COMMAND", "mine")
    elif how == "GIT_SSH":
        monkeypatch.setenv("GIT_SSH", "mine")
    elif how == "extra_env":
        options["extra_env"] = {"GIT_SSH_COMMAND": "mine"}
    elif how == "config":
        must(repo, "config", "core.sshCommand", "mine")
    else:
        monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
        monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.sshCommand")
        monkeypatch.setenv("GIT_CONFIG_VALUE_0", "mine")
    real, seen = proc.run, []

    def run(argv, **given):
        if "config" in argv:
            return real(argv, **given)
        seen.append(given)
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(proc, "run", run)
    git.run(repo, "fetch", **options)
    (call,) = seen
    assert call["env"].get("GIT_SSH_COMMAND") == ("mine" if "env" in how else None)
    assert call["no_window"] is False


@pytest.mark.parametrize("where", ["env", "extra_env"])
@pytest.mark.parametrize("users", [None, "config", "option", "GIT_SSH"])
def test_the_batch_command_is_never_taken_for_the_users_own_ssh(repo, monkeypatch, where,
                                                                users):
    lead = ["-c", "core.sshCommand=mine"] if users == "option" else []
    if users == "config":
        must(repo, "config", "core.sshCommand", "mine")
    elif users == "GIT_SSH":
        monkeypatch.setenv("GIT_SSH", "mine")
    batch = {"GIT_SSH_COMMAND": git.BATCH_SSH}
    options = {"extra_env": batch} if where == "extra_env" else {
        "env": {**os.environ, **batch}}
    real, seen = proc.run, []

    def run(argv, **given):
        if "--get" in argv:
            return real(argv, **given)
        seen.append(given)
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(proc, "run", run)
    git.run(repo, *lead, "fetch", **options)
    (call,) = seen
    assert call["env"].get("GIT_SSH_COMMAND") == (None if users else git.BATCH_SSH)
    assert call["no_window"] is (users is None)


def test_an_empty_ssh_command_in_extra_env_stays(calls, tmp_path):
    calls.ends[:] = [(1, b"")]  # no core.sshCommand
    git.run(tmp_path, "fetch", extra_env={"GIT_SSH_COMMAND": ""})
    assert len(calls) == 2
    assert calls[-1]["env"]["GIT_SSH_COMMAND"] == ""


@POSIX
@pytest.mark.parametrize("asks", [False, True])
def test_ssh_is_told_to_ask_nothing_unless_a_person_may_answer(tmp_path, repo, asks):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    console_script(bin_dir, "ssh", NOTES_ITS_RUN)
    path = str(bin_dir) + os.pathsep + os.environ["PATH"]
    git.run(repo, "ls-remote", "ssh://host.invalid/x", asks=asks, extra_env={"PATH": path})
    assert ("BatchMode=yes" in (bin_dir / "ran.txt").read_text()) is not asks


@pytest.mark.parametrize(("end", "state"), [
    (subprocess.TimeoutExpired(["git"], 5), git.TIMED_OUT), (OSError("x"), git.NOT_RUN)])
def test_a_read_of_the_users_ssh_without_an_answer_starts_no_push(calls, tmp_path, end,
                                                                  state):
    calls.ends[:] = [end]
    answer = git.run(tmp_path, "push", timeout_s=5)
    assert (answer.state, answer.timeout_s, answer.argv[-1]) == (state, 5, "push")
    assert len(calls) == 1


def test_a_read_of_the_users_ssh_that_was_ended_starts_no_push(calls, tmp_path):
    code = 0xC000013A if sys.platform == "win32" else -15
    calls.ends[:] = [(code, b"")]
    answer = git.run(tmp_path, "push")
    assert (answer.state, answer.code, answer.answered) == (git.FAILED, code, False)
    assert answer.argv[-1] == "push"
    assert len(calls) == 1


def test_a_push_gets_the_time_the_read_of_the_users_ssh_left(calls, tmp_path, monkeypatch):
    first = proc.run

    def slow(argv, **options):
        time.sleep(0.05)
        return first(argv, **options)

    monkeypatch.setattr(proc, "run", slow)
    calls.ends[:] = [(1, b"")]  # no core.sshCommand
    git.run(tmp_path, "push", timeout_s=9)
    read, push = calls
    assert read["timeout_s"] == 9
    assert 0 < push["timeout_s"] <= 9 - 0.04


# -- the call itself -----------------------------------------------------------------------

def test_the_options_reach_the_run(calls, tmp_path):
    git.run(tmp_path, "hash-object", "--stdin", stdin_data="ä\udcff\n", timeout_s=7,
            grace_s=0.5)
    assert calls[0]["stdin_data"] == b"\xc3\xa4\xff\n"
    assert (calls[0]["timeout_s"], calls[0]["grace_s"]) == (7, 0.5)


def test_no_time_left_starts_nothing(calls, tmp_path):
    answer = git.run(tmp_path, "status", timeout_s=0)
    assert (answer.state, answer.said) == (git.TIMED_OUT, "git gave no answer in 0 seconds")
    assert not calls


def test_the_test_fences_refusal_goes_through(calls, tmp_path):
    calls.ends[:] = [paths.UnfencedTest("no fence")]
    with pytest.raises(paths.UnfencedTest):
        git.run(tmp_path, "status")


def test_stdin_is_fed_or_closed(repo):
    blob = must(repo, "hash-object", "-w", "--stdin", stdin_data="fed\n").line
    assert git.run(repo, "cat-file", "blob", blob).out == b"fed\n"
    assert git.run(repo, "hash-object", "--stdin", timeout_s=20).ok


# -- the words -----------------------------------------------------------------------------

def said(err: bytes = b"", *, state: str = git.FAILED, code: int | None = 3,
         **rest) -> git.Answer:
    return git.Answer(("/bin/git", "x"), state, code, b"", err, 1, **rest)


def test_said_is_one_line_and_the_raw_words_stay():
    raw = "one\r\n two\u2028three\x85four\x0b\tfive\n".encode()
    answer = said(raw)
    assert answer.said == "one two three four five"
    assert answer.err == raw
    long = said(b"word " * 100).said
    assert len(long) == git.SAID_CHARS
    assert said().said == "git exited 3"
    assert said(b"a\xffb").said == "a\ufffdb"
    assert said(state=git.TIMED_OUT, code=None).said == "git gave no answer in 1 second"
    broken = OSError(8, "Exec format\nerror")
    assert (said(state=git.NOT_RUN, code=None, error=broken).said
            == "git could not run: Exec format error")


@pytest.mark.parametrize(("windows", "code", "how"), [
    (False, -15, "by SIGTERM"), (False, -99, "by signal 99"),
    (True, 0xC0000005, "with code 0xC0000005"), (True, 0xC0000000, "with code 0xC0000000")])
def test_said_tells_what_ended_git_and_then_its_words(monkeypatch, windows, code, how):
    monkeypatch.setattr(git, "_WINDOWS", windows)
    assert not said(code=code).answered
    assert said(code=code).said == f"git was ended {how}"
    assert said(b"one\n two", code=code).said == f"git was ended {how}: one two"
    assert len(said(b"word " * 100, code=code).said) == git.SAID_CHARS


@pytest.mark.parametrize(("windows", "code"), [
    (False, 1), (False, 255), (True, 1), (True, 0xBFFFFFFF)])
def test_any_other_code_is_an_answer(monkeypatch, windows, code):
    monkeypatch.setattr(git, "_WINDOWS", windows)
    assert said(code=code).answered
    assert said(code=code).said == f"git exited {code}"


def test_odd_bytes_are_kept_in_text_and_can_be_stored_as_shown():
    answer = git.Answer(("/bin/git",), git.OK, 0, b"b\xffr\n", b"", 1)
    assert os.fsencode(answer.line) == b"b\xffr" or sys.platform == "win32"
    assert answer.text == "b\udcffr\n"
    with sqlite3.connect(":memory:") as conn:
        assert conn.execute("select ?", (answer.shown,)).fetchone() == ("b\ufffdr\n",)
    conn.close()


def test_completed_gives_the_process_or_raises_what_stopped_it(repo, tmp_path):
    done = must(repo, "rev-parse", "--abbrev-ref", "HEAD").completed()
    assert (done.returncode, done.stdout, done.stderr) == (0, "main\n", "")
    assert git.run(repo, "show", "HEAD:a.txt").completed(binary=True).stdout == b"a\n"
    failed = git.run(repo, "rev-parse", "--verify", "no-such").completed()
    assert failed.returncode == 128
    assert isinstance(failed.stderr, str)
    with pytest.raises(subprocess.TimeoutExpired) as late:
        git.run(repo, "status", timeout_s=0).completed()
    assert late.value.timeout == 0
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(FileNotFoundError):
        git.run(repo, "status", extra_env={"PATH": str(empty)}).completed()
