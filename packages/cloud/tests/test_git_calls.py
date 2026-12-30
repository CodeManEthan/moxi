"""cloud's git calls: what they pass on to git, and what each caller makes of a git that
gives no answer."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import types

import pytest
from moxi import config, modules, proc
from moxi import git as core_git
from moxi.paths import Layout
from moxi.terminal import pasted_line

from moxi_cloud import api, clones, doctor, marker, noteslink, script, watch
from moxi_cloud import git as cloud_git

IDENTITY = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid"]
SLOW = "took longer than 15 s"


def git(*args, cwd):
    done = subprocess.run(["git", *IDENTITY, *args], cwd=cwd, check=True,
                          capture_output=True)
    return done.stdout.decode().strip()


def repo(path, origin="https://github.com/acme/api.git"):
    path.mkdir(parents=True)
    git("init", "-q", "-b", "main", cwd=path)
    if origin:
        git("remote", "add", "origin", origin, cwd=path)
    return path


def broken(path):
    """A repository git refuses to work in, with an exit 128."""
    repo(path)
    (path / ".git" / "config").write_text("[core\n")
    return path


def write_config(text):
    path = Layout("cloud").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def silent(monkeypatch):
    """`silent(word, ...)`: from now on a git given one of these words runs out of time;
    `silent()` lets every git answer again."""
    real = core_git.run
    words = set()

    def run(root, *args, **options):
        if words.intersection(args):
            return core_git.Answer(("git", *args), core_git.TIMED_OUT, None, b"", b"",
                                   options["timeout_s"])
        return real(root, *args, **options)

    def choose(*given):
        words.clear()
        words.update(given)

    monkeypatch.setattr(core_git, "run", run)
    return choose


# -- the call --------------------------------------------------------------------------------

def test_settings_given_in_env_variables_reach_git(tmp_path, monkeypatch):
    root = repo(tmp_path / "api", None)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "remote.origin.url")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "https://github.com/acme/counted.git")
    assert cloud_git.origin(root) == "https://github.com/acme/counted.git"
    monkeypatch.delenv("GIT_CONFIG_COUNT")
    monkeypatch.setenv("GIT_CONFIG_PARAMETERS",
                       "'remote.origin.url'='https://github.com/acme/given.git'")
    assert cloud_git.origin(root) == "https://github.com/acme/given.git"


def test_git_works_where_it_is_asked_not_where_git_dir_says(tmp_path, monkeypatch):
    root = repo(tmp_path / "api")
    other = repo(tmp_path / "other", "https://github.com/acme/other.git")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    assert cloud_git.origin(root) == "https://github.com/acme/api.git"


def test_git_gets_clouds_settings_and_ssh_may_still_ask(tmp_path, monkeypatch):
    seen = []

    def run(argv, **options):
        seen.append((argv, options["env"]))
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(proc, "run", run)
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "1")
    assert cloud_git.run(["ls-remote", "origin"], cwd=tmp_path).ok
    (argv, env), = seen
    assert argv[1:] == ["-C", str(tmp_path), "ls-remote", "origin"]
    assert os.path.isabs(argv[0])
    assert env["GIT_TERMINAL_PROMPT"] == "0" and env["GIT_OPTIONAL_LOCKS"] == "0"
    assert "GIT_SSH_COMMAND" not in env


@pytest.mark.parametrize("where", ["gone", "a file", "no name"])
def test_a_place_git_cannot_be_started_in_is_no_answer(tmp_path, where):
    (tmp_path / "file").write_text("")
    cwd = {"gone": tmp_path / "gone", "a file": tmp_path / "file", "no name": ""}[where]
    ran = cloud_git.run(["status"], cwd=cwd)
    assert ran.code is None and ran.why.startswith("git can't be run (")
    assert not ran.answered and ran.line() == ran.why
    assert cloud_git.top(cwd) is None and cloud_git.remotes(cwd) == []


def test_without_a_git_on_path_there_is_no_answer(tmp_path, monkeypatch):
    assert cloud_git.present()
    (tmp_path / "bin").mkdir()
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    assert not cloud_git.present()
    ran = cloud_git.run(["status"], cwd=tmp_path)
    assert ran.code is None and ran.why.startswith("git can't be run (")
    assert not cloud_git.ask_top(tmp_path).answered


def test_a_git_past_its_time_is_no_answer(tmp_path):
    ran = cloud_git.run(["status"], cwd=tmp_path, timeout_s=0)
    assert ran.code is None and ran.why == "git status took longer than 0 s"
    assert not ran.answered


def test_the_text_keeps_the_line_ends_and_out_does_not(tmp_path):
    root = repo(tmp_path / "api")
    (root / "a.txt").write_bytes(b" one\r\ntwo\xff\r\n")
    git("config", "core.autocrlf", "false", cwd=root)
    blob = git("hash-object", "-w", "a.txt", cwd=root)
    ran = cloud_git.run(["cat-file", "-p", blob], cwd=root)
    assert ran.answer.out == b" one\r\ntwo\xff\r\n"
    assert ran.answer.shown == " one\r\ntwo\ufffd\r\n"
    assert ran.out == "one\r\ntwo\ufffd"


# -- what git tells of a folder --------------------------------------------------------------

def test_the_top_is_a_path_that_opens(tmp_path):
    root = repo(tmp_path / "prøve")
    (root / "src").mkdir()
    assert os.path.samefile(cloud_git.top(root / "src"), root)
    assert cloud_git.ask_prefix(root / "src").value == "src"


@pytest.mark.skipif(sys.platform != "linux",
                    reason="only Linux takes any byte in a file name")
def test_the_top_keeps_a_byte_that_is_not_utf8_and_a_space_at_the_end(tmp_path):
    root = repo(tmp_path / os.fsdecode(b"odd\xff "))
    top = cloud_git.top(root)
    assert os.path.samefile(top, root)
    assert cloud_git.origin(top) == "https://github.com/acme/api.git"


def test_none_and_not_known_are_told_apart(tmp_path, silent):
    plain = tmp_path / "plain"
    plain.mkdir()
    bare = repo(tmp_path / "api", None)
    refused = broken(tmp_path / "broken")
    assert cloud_git.ask_top(plain) == cloud_git.Told(None)
    assert cloud_git.ask_origin(bare) == cloud_git.Told(None)
    assert cloud_git.ask_remotes(bare) == cloud_git.Told(None)
    for ask in (cloud_git.ask_top, cloud_git.ask_origin, cloud_git.ask_remotes):
        told = ask(refused)
        assert told.value is None and told.unread and told.answered
    silent("rev-parse", "config")
    for ask in (cloud_git.ask_top, cloud_git.ask_origin, cloud_git.ask_remotes):
        told = ask(bare)
        assert told.value is None and SLOW in told.unread and not told.answered


# -- start, the script and the doctor --------------------------------------------------------

def test_start_says_that_git_gave_no_answer(tmp_path, silent):
    root = repo(tmp_path / "api", None)
    silent("rev-parse")
    refused = api.start(root=root).refused
    assert SLOW in refused and "is in no git work tree" not in refused
    silent("config")
    refused = api.start(root=root).refused
    assert SLOW in refused and "has no origin remote" not in refused
    silent()
    assert "has no origin remote" in api.start(root=root).refused
    refused = api.start(root=broken(tmp_path / "broken")).refused
    assert "git gives no work tree for" in refused and "config" in refused


def test_a_clone_whose_origin_is_not_known_is_skipped_with_why(tmp_path, silent):
    root = repo(tmp_path / "api")
    silent("config")
    found, skipped = clones.find([str(root)])
    assert found == [] and SLOW in skipped[0].why


def test_loadouts_source_is_not_checked_when_git_is_silent(tmp_path, silent):
    from moxi_cloud import start

    source = repo(tmp_path / "loadout", "https://github.com/acme/loadout.git")
    config.set_value("loadout", "source", str(source), by="test")
    write_config('loadout_repo = "acme/loadout"\n')
    assert doctor.loadout_dir_row().state == "ok"
    for word in ("rev-parse", "config"):
        silent(word)
        row = doctor.loadout_dir_row()
        assert row.state == "warn" and row.detail.startswith("not checked: git ")
        assert SLOW in row.detail
        assert row.problem == (
            "Git did not say whether the loadout folder is a clone, so it is not checked"
            if word == "rev-parse" else
            "Git did not list the loadout folder's remotes, so it is not checked")
        assert row.fix_words == "Check that git runs here, then check again"
        assert row.fix_command == pasted_line(["moxi", "doctor", "cloud"])
        line, = start.check_loadout("acme/loadout")
        assert line.text.startswith("loadout: not checked: git ") and SLOW in line.text


REMOTE_ADD = ["remote", "add", "origin", "https://github.com/acme/loadout.git"]


@pytest.mark.parametrize("name", ["load out", "load\\out"])
def test_the_remote_the_loadout_clone_lacks_is_added_by_one_command(tmp_path, name):
    # A folder with a space, and on Linux and macOS one with a backslash in its name: the
    # command keeps the folder one word.
    if "\\" in name and os.name == "nt":
        pytest.skip("a backslash is Windows' separator, so no name holds one")
    source = repo(tmp_path / name, None)
    config.set_value("loadout", "source", str(source), by="test")
    write_config('loadout_repo = "acme/loadout"\n')
    row = doctor.loadout_dir_row()
    top = cloud_git.top(source)
    assert row.state == "warn" and row.detail == f"{top} has no remote for acme/loadout"
    words = ["git", "-C", top, *REMOTE_ADD]
    assert row.fix_command == pasted_line(words)
    if os.name != "nt":
        # The line a POSIX shell runs adds the remote.
        import shlex

        assert shlex.split(row.fix_command) == words
        subprocess.run(row.fix_command, shell=True, check=True, capture_output=True)
        assert doctor.loadout_dir_row().state == "ok"


@pytest.mark.parametrize(("top", "posix", "powershell"), [
    ("C:\\Users\\you\\load out", "git -C 'C:\\Users\\you\\load out'",
     "git -C 'C:\\Users\\you\\load out'"),
    ("/home/you/load\\out", "git -C '/home/you/load\\out'", "git -C /home/you/load\\out"),
])
def test_the_remote_add_command_quotes_the_path_for_each_shell(monkeypatch, top, posix,
                                                               powershell):
    from moxi_cloud import script

    monkeypatch.setattr(script, "loadout_source", lambda: top)
    monkeypatch.setattr(doctor.os.path, "isdir", lambda path: True)
    monkeypatch.setattr(cloud_git, "ask_top", lambda path: cloud_git.Told(top))
    monkeypatch.setattr(cloud_git, "ask_remotes", lambda path: cloud_git.Told(
        [("origin", "https://github.com/acme/other.git")]))
    write_config('loadout_repo = "acme/loadout"\n')
    row = doctor.loadout_dir_row()
    words = ["git", "-C", top, *REMOTE_ADD]
    assert row.fix_command == pasted_line(words)
    rest = " remote add origin https://github.com/acme/loadout.git"
    assert pasted_line(words, windows=False) == posix + rest
    assert pasted_line(words, windows=True) == powershell + rest
    assert row.fix == ("Add the loadout repo as the folder's remote origin, or under another "
                       f"name if origin is taken. Run: {row.fix_command}")


def test_the_script_is_refused_with_why_when_git_is_silent(tmp_path, silent):
    source = repo(tmp_path / "loadout", "https://github.com/acme/loadout.git")
    config.set_value("loadout", "source", str(source), by="test")
    write_config('install_from = "git+https://github.com/acme/moxi@main"\n'
                 'loadout_repo = "acme/loadout"\n')
    silent("rev-parse")
    made = script.make()
    assert made.text is None and SLOW in made.refused
    assert "is in no git work tree" not in made.refused


@pytest.mark.skipif(os.name == "nt", reason="the row is off on Windows")
def test_a_memory_export_git_is_silent_about_is_not_counted_out(
        tmp_path, monkeypatch, silent):
    out_dir = repo(tmp_path / "out", "https://github.com/acme/memory.git")
    monkeypatch.setattr(modules, "available", lambda name: True)
    monkeypatch.setattr(doctor, "_export_dirs", lambda: [str(out_dir)])
    config.change_table("cloud", "repos.acme/api", "set",
                        '{ memory_repo = "acme/memory" }', by="test")
    assert doctor.memory_export_row().state == "ok"
    silent("rev-parse")
    row = doctor.memory_export_row()
    assert row.state == "warn" and SLOW in row.detail
    assert row.detail.startswith("not checked: ")
    assert row.problem == ("Git did not list the remotes of a memory export folder, so the "
                           "exports are not checked")
    assert row.fix_words == "Check that git runs here, then check again"
    assert row.fix_command == pasted_line(["moxi", "doctor", "cloud"])


def test_a_silent_git_never_lets_a_start_into_the_notes_repo(tmp_path, monkeypatch, silent):
    notes = repo(tmp_path / "notes")
    root = notes
    found = types.SimpleNamespace(ok=True, api=types.SimpleNamespace(root=lambda: root))
    monkeypatch.setattr(modules, "available", lambda name: True)
    monkeypatch.setattr(modules, "load", lambda name, interface=1: found)
    monkeypatch.setattr(noteslink, "notes_available", lambda: (None, "absent", ""))
    top = cloud_git.top(notes)
    other = cloud_git.top(repo(tmp_path / "api"))
    assert "is in your notes repo" in noteslink.notes_repo_refusal(top)
    assert noteslink.notes_repo_refusal(other) is None
    silent("rev-parse")
    refusal = noteslink.notes_repo_refusal(top)
    assert "git can't say whether" in refusal and SLOW in refusal
    root = notes / "mine"
    root.mkdir()
    assert "git can't say whether" in noteslink.notes_repo_refusal(top)
    # A repository the notes root doesn't lie in is not the notes repo, whatever git says.
    assert noteslink.notes_repo_refusal(other) is None
    # A notes root that isn't there, or that git refuses, holds nothing back.
    root = tmp_path / "gone"
    assert noteslink.notes_repo_refusal(other) is None
    silent()
    root = broken(tmp_path / "broken")
    assert noteslink.notes_repo_refusal(other) is None


# -- the notes watcher -----------------------------------------------------------------------

def export(tmp_path):
    """An export's bare remote, and a session's clone of it."""
    bare = tmp_path / "api.git"
    git("init", "-q", "--bare", "-b", "main", str(bare), cwd=tmp_path)
    clone = tmp_path / "work" / "api"
    clone.parent.mkdir()
    git("clone", "-q", str(bare), str(clone), cwd=tmp_path)
    (clone / "notes").mkdir()
    (clone / "notes" / "a.md").write_text("hello\n")
    (clone / marker.MARKER).write_text(json.dumps({
        "format": 1, "name": "api", "made": "2026-01-01T00:00:00Z", "source": "x",
        "files": 1, "left_out": 0, "include_binaries": False, "catalogue": []}))
    git("add", "-A", cwd=clone)
    git("commit", "-qm", "export", cwd=clone)
    git("push", "-q", "origin", "HEAD:main", cwd=clone)
    git("remote", "set-head", "origin", "main", cwd=clone)
    return bare, clone


def pushed(bare):
    """The notes on the remote's session branch; none without one."""
    branch = git("for-each-ref", "--format=%(refname)", "refs/heads/notes-cloud/", cwd=bare)
    return set(git("ls-tree", "-r", "--name-only", branch, "notes/", cwd=bare).split()
               ) if branch else set()


def test_a_staged_file_git_does_not_give_is_held_unscanned(tmp_path, silent):
    _, clone = export(tmp_path)
    (clone / "notes" / "b.md").write_text("written\n")
    blob = git("hash-object", "-w", "notes/b.md", cwd=clone)

    def dropped(blob):
        change = types.SimpleNamespace(status="A", path="notes/b.md", blob=blob)
        return watch.prepare(types.SimpleNamespace(root=clone, changes=[change],
                                                   git=None)).drop

    assert dropped(blob) == ()
    # git exits 128 for an object it doesn't hold.
    assert dropped("1" * len(blob)) == (("notes/b.md", "credentials/unscanned"),)
    silent("cat-file")
    assert dropped(blob) == (("notes/b.md", "credentials/unscanned"),)


def row(state, clone):
    """The watcher's row of one clone."""
    return state["clones"][os.path.realpath(clone)]


def test_a_file_held_for_a_silent_git_is_saved_by_a_later_pass(tmp_path, monkeypatch, silent):
    bare, clone = export(tmp_path)
    monkeypatch.setattr(watch, "HELD_RETRY_S", 0)
    (clone / "notes" / "b.md").write_text("written\n")
    silent("-p")  # `cat-file -p` gives the scan its text
    info = row(watch.one_pass(cwd=str(clone)), clone)
    assert [(held["path"], held["rule"]) for held in info["held"]] == [
        ("notes/b.md", "dropped: credentials/unscanned")]
    assert "notes/b.md" not in pushed(bare)
    silent()
    assert row(watch.one_pass(cwd=str(clone)), clone)["held"] == []
    assert pushed(bare) == {"notes/a.md", "notes/b.md"}


@pytest.mark.parametrize("word", ["status", "rev-list", "rev-parse"])
def test_what_waits_is_not_counted_as_nothing_when_git_is_silent(
        tmp_path, monkeypatch, silent, word):
    bare, clone = export(tmp_path)
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: True)
    (clone / "notes" / "b.md").write_text("written\n")
    os.rename(bare, tmp_path / "away.git")
    assert row(watch.one_pass(cwd=str(clone)), clone)["push_error"]
    silent(word)
    info = row(watch.one_pass(cwd=str(clone)), clone)
    assert info["push_error"] and info["push_error_since"]
    assert list(info["waiting"]) == ["notes/b.md"]
    assert f"git {word} took longer" in info.get("reason", "") + info.get("look_why", "")
    assert any(info["push_error"] in line for line in watch.doctor_lines())
    silent()
    os.rename(tmp_path / "away.git", bare)
    info = row(watch.one_pass(cwd=str(clone), last=True), clone)
    assert not {"push_error", "reason", "look_why"} & info.keys()
    assert pushed(bare) == {"notes/a.md", "notes/b.md"}
