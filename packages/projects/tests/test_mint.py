"""`add --create`: the mint refuses before it makes anything, makes the root before the row,
and never leaves a row whose root it failed to make.

git is faked by a script on PATH, so these run without git; two tests run the real one, one
of them in the slow tier.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import time

import pytest

from moxi_projects import acts, api, cli, store
from moxi_projects.errors import MintFailed, Refused

posix_only = pytest.mark.skipif(sys.platform == "win32",
                                reason="the fake git is a POSIX shell script")

KINDS = '''
INTERFACE = 2
KINDS = {
    "topic": ("a notes topic", lambda fields: None, "dir"),
    "remote": ("a place made elsewhere", lambda fields: None, "refuse"),
    "repo": ("a repository", lambda fields: None),
}
'''


def rooted(path: str) -> str:
    """`path`, written from the root, as an absolute path on this system: on Windows
    the current drive first and its own separators, elsewhere `path` itself."""
    return os.path.splitdrive(os.getcwd())[0] + path.replace("/", os.sep)


def fake_git(bin_dir, body: str) -> str:
    """A `git` script holding `body`. Returns PATH with its directory first."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / "git"
    script.write_text("#!/bin/sh\n" + body + "\n")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return os.pathsep.join([str(bin_dir), "/usr/bin", "/bin"])


@pytest.fixture
def git_ok(tmp_path, monkeypatch):
    """A git that makes `.git` in its last argument and records its arguments."""
    log = tmp_path / "git.log"
    monkeypatch.setenv("PATH", fake_git(tmp_path / "bin", f'echo "$@" >> "{log}"\n'
                                                          'mkdir -p "$2/.git"\nexit 0'))
    return log


@pytest.fixture
def no_git(tmp_path, monkeypatch):
    empty = tmp_path / "nothing-here"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))


def run(capsys, *argv):
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


# --- the git mint ------------------------------------------------------------------------

@posix_only
def test_a_git_mint_makes_the_root_with_its_parents_runs_git_init_then_adds_the_row(
        tmp_path, git_ok, capsys):
    root = tmp_path / "a" / "b" / "web"
    code, out, err = run(capsys, "add", "web", "--root", str(root), "--create")
    assert code == 0, err
    assert root.is_dir() and (root / ".git").is_dir()
    assert git_ok.read_text().splitlines()[0] == f"init {root}"
    assert f"made {tmp_path / 'a'}" in err and "git init" in err
    assert api.get("web").root == str(root)
    assert out.splitlines()[0] == "web"


@posix_only
def test_a_git_mint_onto_an_empty_dir(tmp_path, git_ok):
    root = tmp_path / "empty"
    root.mkdir()
    added = acts.add("e", root=str(root), create=True)
    assert (root / ".git").is_dir()
    assert added.notes == [f"ran git init in {root}, which was empty"]


def test_git_missing_refuses_and_makes_nothing(tmp_path, no_git, capsys):
    root = tmp_path / "a" / "web"
    code, _out, err = run(capsys, "add", "web", "--root", str(root), "--create")
    assert code == 3 and "git is not on PATH" in err and "fix:" in err
    assert not (tmp_path / "a").exists()
    assert api.list_projects() == []


@pytest.mark.parametrize("kind", ["project", "topic"])
def test_a_non_empty_dir_refuses_and_is_left_alone(tmp_path, site, git_ok, kind):
    site.contribution("notes", KINDS)
    root = tmp_path / "full"
    root.mkdir()
    (root / "keep.txt").write_text("mine")
    with pytest.raises(Refused) as caught:
        acts.add("full", root=str(root), kind=kind, create=True)
    assert caught.value.exit_code == 3
    assert "not empty" in caught.value.reason and "without --create" in caught.value.fix
    assert os.listdir(root) == ["keep.txt"]
    assert api.list_projects() == []


def test_a_file_where_the_root_goes_refuses(tmp_path, git_ok):
    (tmp_path / "f").write_text("x")
    with pytest.raises(Refused, match="not a directory"):
        acts.add("f", root=str(tmp_path / "f"), create=True)


@posix_only
def test_a_failing_git_leaves_the_dir_it_made_and_no_row(tmp_path, monkeypatch,
                                                                capsys):
    monkeypatch.setenv("PATH", fake_git(tmp_path / "bin",
                                        'echo "fatal: no space" >&2\nexit 128'))
    root = tmp_path / "new" / "web"
    code, out, err = run(capsys, "add", "web", "--root", str(root), "--create")
    assert code == 1 and out == ""
    assert "fatal: no space" in err
    assert f"{tmp_path / 'new'} is left as made" in err
    assert f"git init {root}" in err and f"moxi projects add web --root {root}" in err
    assert root.is_dir()
    assert api.list_projects() == []


@posix_only
def test_a_git_that_runs_past_the_given_timeout_is_stopped_and_leaves_no_row(
        tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", fake_git(tmp_path / "bin", "sleep 30"))
    root = tmp_path / "slow"
    started = time.monotonic()
    with pytest.raises(MintFailed) as caught:
        acts.add("slow", root=str(root), create=True, git_timeout=0.3)
    # Stopped at its own timeout, well before the 30 s git sleeps or the verb's bound.
    assert time.monotonic() - started < 10
    assert caught.value.exit_code == 1 and "ran past 0.3 s" in caught.value.reason
    assert caught.value.left == str(root)
    assert f"git init {root}" in caught.value.fix
    assert f"moxi projects add slow --root {root}" in caught.value.fix
    assert root.is_dir() and api.list_projects() == []


@posix_only
@pytest.mark.parametrize("body, why", [
    ("exit 3", "git exited 3"),
    ("echo 'hint: a' >&2; echo 'fatal: b' >&2; exit 128", "exit 128: hint: a fatal: b"),
    ("kill -TERM $$", "git was ended by SIGTERM"),
])
def test_a_git_that_fails_is_quoted_with_how_it_ended(tmp_path, monkeypatch, body, why):
    monkeypatch.setenv("PATH", fake_git(tmp_path / "bin", body))
    root = tmp_path / "web"
    with pytest.raises(MintFailed) as caught:
        acts.add("web", root=str(root), create=True)
    assert f"`git init {root}` failed ({why}); " in caught.value.reason
    assert api.list_projects() == []


@posix_only
def test_a_git_that_can_not_start_is_said_to_be_that(tmp_path, monkeypatch):
    path = fake_git(tmp_path / "bin", "exit 0")
    (tmp_path / "bin" / "git").write_text("#!/no/such/shell\n")
    monkeypatch.setenv("PATH", path)
    with pytest.raises(MintFailed, match=r"failed \(git could not run: "):
        acts.add("web", root=str(tmp_path / "web"), create=True)
    assert api.list_projects() == []


def test_the_verb_gives_git_init_its_own_longer_bound(tmp_path, monkeypatch, capsys):
    import inspect

    assert acts.GIT_TIMEOUT == 30
    assert inspect.signature(acts.add).parameters["git_timeout"].default == acts.GIT_TIMEOUT
    seen = {}

    def add(key, **named):
        seen.update(named)
        raise Refused("stop here")

    monkeypatch.setattr(acts, "add", add)
    run(capsys, "add", "web", "--root", str(tmp_path / "web"), "--create")
    assert seen["create"] is True and "git_timeout" not in seen


@posix_only
def test_a_row_lost_after_a_git_mint_leaves_the_dir_and_names_the_add(
        tmp_path, git_ok, monkeypatch, capsys):
    mint = acts._mint

    def overtaken(planned, git, command, **named):
        made = mint(planned, git, command, **named)
        store.write(lambda conn: store.insert(conn, key="web", root=rooted("/srv/elsewhere")))
        return made

    monkeypatch.setattr(acts, "_mint", overtaken)
    root = tmp_path / "web"
    code, _out, err = run(capsys, "add", "web", "--root", str(root), "--create")
    assert code == 3 and "taken" in err
    assert f"made {root} and ran git init" in err and "is left as it is" in err
    assert f"moxi projects add web --root {root}` adds its row" in err
    assert (root / ".git").is_dir()
    assert api.get("web").root == rooted("/srv/elsewhere")


@posix_only
def test_a_row_write_locked_out_after_the_mint_is_exit_75_naming_the_add(
        tmp_path, git_ok, monkeypatch):
    def busy(fn, where=None):
        raise api.Busy(where)

    monkeypatch.setattr(store, "write", busy)
    root = tmp_path / "web"
    with pytest.raises(api.Busy) as caught:
        acts.add("web", root=str(root), create=True)
    assert caught.value.exit_code == 75
    assert f"moxi projects add web --root {root}" in caught.value.fix
    assert root.is_dir()


@posix_only
def test_a_taken_key_or_root_refuses_before_anything_is_made(tmp_path, golden_copy, git_ok):
    with pytest.raises(Refused, match="taken"):
        acts.add("ALPHA", root=str(tmp_path / "x"), kind="agent", create=True)
    with pytest.raises(Refused, match="already project 'gamma'"):
        acts.add("other", root=os.path.join(golden_copy, "gamma"), create=True)
    assert not (tmp_path / "x").exists() and not git_ok.exists()
    assert not os.path.exists(os.path.join(golden_copy, "gamma"))


# --- the dir and refuse mints ------------------------------------------------------------

def test_a_dir_mint_makes_only_the_dir_with_git_off_path(tmp_path, site, no_git):
    site.contribution("notes", KINDS)
    root = tmp_path / "notes" / "t1"
    added = acts.add("t1", root=str(root), kind="topic", create=True)
    assert root.is_dir() and os.listdir(root) == []
    assert added.project.kind == "topic"
    assert added.notes == [f"made {tmp_path / 'notes'}"]


def test_a_refuse_kind_is_refused_before_anything_is_made(tmp_path, site, git_ok, capsys):
    site.contribution("other", KINDS)
    root = tmp_path / "r"
    code, _out, err = run(capsys, "add", "r", "--root", str(root), "--kind", "remote",
                          "--create")
    assert code == 3
    assert "'remote' (other)" in err and "without --create" in err
    assert not root.exists() and not git_ok.exists()
    assert api.list_projects() == []
    assert run(capsys, "add", "r", "--root", str(root), "--kind", "remote")[0] == 0


@posix_only
def test_a_two_element_kind_mints_with_git(tmp_path, site, git_ok):
    site.contribution("other", KINDS)
    acts.add("rp", root=str(tmp_path / "rp"), kind="repo", create=True)
    assert (tmp_path / "rp" / ".git").is_dir()


def test_a_dir_mint_onto_a_non_empty_dir_refuses(tmp_path, site, no_git):
    site.contribution("notes", KINDS)
    root = tmp_path / "t"
    root.mkdir()
    (root / "a").write_text("x")
    with pytest.raises(Refused, match="not empty"):
        acts.add("t", root=str(root), kind="topic", create=True)


def test_a_mint_with_a_defaulted_root(tmp_path, site, no_git):
    base = tmp_path / "notes"
    site.contribution("notes", KINDS.replace("INTERFACE = 2", f'''INTERFACE = 2

def prepare(fields):
    if fields["kind"] == "topic":
        return {{"root": {str(base)!r} + "/" + fields["key"]}}
    return None
'''))
    added = acts.add("t2", kind="topic", create=True)
    assert added.project.root == str(base / "t2")
    assert (base / "t2").is_dir()


def test_a_mkdir_that_fails_leaves_no_row_and_nothing_made(tmp_path, no_git, site, capsys):
    site.contribution("notes", KINDS)
    (tmp_path / "file").write_text("in the way")
    root = tmp_path / "file" / "t"
    code, _out, err = run(capsys, "add", "t", "--root", str(root), "--kind", "topic",
                          "--create")
    assert code == 1
    assert "could not be made" in err and "nothing was made" in err
    assert f"moxi projects add t --root {root} --kind topic" in err
    assert api.list_projects() == []


def test_a_mkdir_that_fails_part_way_names_the_topmost_dir_left(
        tmp_path, no_git, site, monkeypatch):
    site.contribution("notes", KINDS)
    root = tmp_path / "top" / "mid" / "t"

    def part_way(path, *, exist_ok=False):
        os.mkdir(tmp_path / "top")
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(acts.os, "makedirs", part_way)
    with pytest.raises(MintFailed) as caught:
        acts.add("t", root=str(root), kind="topic", create=True)
    assert caught.value.exit_code == 1
    assert caught.value.left == str(tmp_path / "top")
    assert f"{tmp_path / 'top'} is left as made" in caught.value.reason
    assert api.list_projects() == []


def test_a_row_lost_after_a_dir_mint_leaves_the_dir(tmp_path, site, no_git,
                                                          monkeypatch):
    site.contribution("notes", KINDS)
    mint = acts._mint

    def overtaken(planned, git, command, **named):
        made = mint(planned, git, command, **named)
        store.write(lambda conn: store.insert(conn, key="t", root=rooted("/srv/other")))
        return made

    monkeypatch.setattr(acts, "_mint", overtaken)
    root = tmp_path / "t"
    with pytest.raises(Refused) as caught:
        acts.add("t", root=str(root), kind="topic", create=True)
    assert f"made {root}, and is left as it is" in caught.value.reason
    assert f"moxi projects add t --root {root} --kind topic" in caught.value.fix
    assert root.is_dir() and not (root / ".git").exists()


# --- the real git ------------------------------------------------------------------------

@pytest.mark.slow
@pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
def test_a_real_add_create_makes_a_git_repository(tmp_path, capsys):
    root = tmp_path / "real" / "repo"
    code, _out, err = run(capsys, "add", "real", "--root", str(root), "--create")
    assert code == 0, err
    done = subprocess.run(["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"],
                          capture_output=True, text=True, check=False)
    assert done.stdout.strip() == "true"
    assert api.get("real").root == str(root)


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
def test_a_git_dir_in_the_shell_does_not_draw_the_new_repository_away(tmp_path, monkeypatch):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setenv("GIT_DIR", str(elsewhere / ".git"))
    root = tmp_path / "web"
    acts.add("web", root=str(root), create=True)
    assert (root / ".git" / "HEAD").is_file()
    assert os.listdir(elsewhere) == []


# --- the first commit ---------------------------------------------------------------------

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
#: The variables that give git a name or an email without its config.
IDENT_ENV = ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME",
             "GIT_COMMITTER_EMAIL", "EMAIL")


def own_git_config(tmp_path, monkeypatch, text: str) -> None:
    """The person's own git config for this test: `text` as the global file, no system
    file, and no name or email from the environment."""
    config = tmp_path / "own.gitconfig"
    config.write_text(text)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in IDENT_ENV:
        monkeypatch.delenv(name, raising=False)


def git_says(root, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                          check=False, timeout=60)


def no_commit_line(root, why: str | None = None) -> str:
    """The warning of a mint that made no first commit in `root`: for no name and email,
    or with git's own words `why`."""
    by_hand = f'`git -C {acts._quote(str(root))} commit --allow-empty -m "First commit"`'
    if why is None:
        return (f"No first commit was made in {root}, because Git doesn't know your name "
                "and email. Set them with `git config --global user.name` and `git config "
                f"--global user.email`, then run {by_hand}.")
    return (f"No first commit was made in {root}, because {why}. Once that is put right, "
            f"run {by_hand}.")


@needs_git
def test_a_git_mint_makes_one_empty_commit_under_the_persons_name_and_unsigned(
        tmp_path, monkeypatch):
    # The person signs every commit, with a program that isn't there: a signed commit
    # would fail, and this one is made.
    own_git_config(tmp_path, monkeypatch, "[user]\n\tname = Jane Doe\n"
                   "\temail = jane@example.com\n[commit]\n\tgpgSign = true\n"
                   "[gpg]\n\tprogram = no-such-signing-program\n")
    root = tmp_path / "code" / "robotics"
    added = acts.add("robotics", root=str(root), create=True)
    assert added.warnings == []
    assert added.notes == [f"made {tmp_path / 'code'} and ran git init in {root}"]
    assert git_says(root, "rev-list", "--count", "HEAD").stdout.strip() == "1"
    shown = git_says(root, "log", "-1", "--format=%s|%an|%ae|%cn|%ce|%G?")
    assert shown.stdout.strip() == ("First commit|Jane Doe|jane@example.com|Jane Doe|"
                                    "jane@example.com|N")
    assert git_says(root, "ls-tree", "-r", "HEAD").stdout == ""
    assert sorted(os.listdir(root)) == [".git"]
    assert git_says(root, "status", "--porcelain").stdout == ""


@needs_git
@pytest.mark.parametrize("config", ["", "[user]\n\tname = Jane Doe\n",
                                    "[user]\n\temail = jane@example.com\n"],
                         ids=["neither", "name-only", "email-only"])
def test_a_git_with_no_name_and_email_leaves_the_repo_without_a_commit_and_the_add_stands(
        tmp_path, monkeypatch, capsys, config):
    own_git_config(tmp_path, monkeypatch, config)
    root = tmp_path / "robotics"
    code, out, err = run(capsys, "add", "robotics", "--root", str(root), "--create")
    assert code == 0, err
    assert out.splitlines()[0] == "robotics"
    assert no_commit_line(root) in err
    assert api.get("robotics").root == str(root)
    assert (root / ".git" / "HEAD").is_file()
    # No commit, under a guessed name or any other.
    assert git_says(root, "rev-parse", "--verify", "--quiet", "HEAD").returncode != 0


@needs_git
def test_the_first_commit_line_is_one_of_the_adds_warnings(tmp_path, monkeypatch):
    own_git_config(tmp_path, monkeypatch, "")
    root = tmp_path / "my code" / "robotics"
    added = acts.add("robotics", root=str(root), create=True)
    assert added.warnings == [no_commit_line(root)]
    assert acts._quote(str(root)) != str(root) and acts._quote(str(root)) in added.warnings[0]


@needs_git
def test_a_name_and_email_from_the_env_are_the_persons_own(tmp_path, monkeypatch):
    own_git_config(tmp_path, monkeypatch, "")
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "Jane Doe")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "jane@example.com")
    root = tmp_path / "robotics"
    assert acts.add("robotics", root=str(root), create=True).warnings == []
    assert git_says(root, "log", "-1", "--format=%ae").stdout.strip() == "jane@example.com"


@needs_git
def test_a_hook_of_the_persons_own_that_refuses_leaves_no_commit_and_its_words(
        tmp_path, monkeypatch):
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    hook = hooks / "pre-commit"
    hook.write_text("#!/bin/sh\necho 'no commits on a Friday.' >&2\nexit 1\n", newline="\n")
    hook.chmod(hook.stat().st_mode | stat.S_IXUSR)
    own_git_config(tmp_path, monkeypatch, "[user]\n\tname = Jane Doe\n"
                   "\temail = jane@example.com\n[core]\n\thooksPath = "
                   f"{hooks.as_posix()}\n")
    root = tmp_path / "robotics"
    added = acts.add("robotics", root=str(root), create=True)
    assert added.warnings == [no_commit_line(root, "no commits on a Friday")]
    assert api.get("robotics").root == str(root)
    assert git_says(root, "rev-parse", "--verify", "--quiet", "HEAD").returncode != 0


@needs_git
def test_a_hook_of_the_persons_own_runs_at_the_first_commit(tmp_path, monkeypatch):
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    seen = tmp_path / "hook-ran"
    hook = hooks / "post-commit"
    hook.write_text(f"#!/bin/sh\necho ran > '{seen.as_posix()}'\n", newline="\n")
    hook.chmod(hook.stat().st_mode | stat.S_IXUSR)
    own_git_config(tmp_path, monkeypatch, "[user]\n\tname = Jane Doe\n"
                   "\temail = jane@example.com\n[core]\n\thooksPath = "
                   f"{hooks.as_posix()}\n")
    root = tmp_path / "robotics"
    assert acts.add("robotics", root=str(root), create=True).warnings == []
    assert seen.read_text().strip() == "ran"


@posix_only
def test_git_is_asked_for_both_names_then_told_to_commit_with_no_guess_and_no_signature(
        tmp_path, git_ok):
    root = tmp_path / "web"
    assert acts.add("web", root=str(root), create=True).warnings == []
    settings = f"-C {root} -c user.useConfigOnly=true -c commit.gpgSign=false"
    assert git_ok.read_text().splitlines() == [
        f"init {root}",
        f"{settings} var GIT_AUTHOR_IDENT",
        f"{settings} var GIT_COMMITTER_IDENT",
        f"{settings} commit --allow-empty --no-gpg-sign -m First commit",
    ]


@posix_only
def test_no_commit_is_tried_once_git_has_no_name(tmp_path, monkeypatch):
    log = tmp_path / "git.log"
    monkeypatch.setenv("PATH", fake_git(
        tmp_path / "bin", f'echo "$@" >> "{log}"\n'
                          'case " $* " in *" var "*) echo "fatal: no name" >&2; exit 128;; '
                          'esac\nexit 0'))
    root = tmp_path / "web"
    assert acts.add("web", root=str(root), create=True).warnings == [no_commit_line(root)]
    assert [line.split()[-2] for line in log.read_text().splitlines()[1:]] == ["var"]


@posix_only
def test_git_init_and_the_first_commit_share_one_time_limit(tmp_path, monkeypatch):
    import moxi.git

    # git init takes 0.3 s of the 20 the mint has; each later call gets what is left.
    monkeypatch.setenv("PATH", fake_git(
        tmp_path / "bin", 'case "$1" in init) sleep 0.3;; esac\nexit 0'))
    given: list[tuple[str, float]] = []
    real = moxi.git.run

    def spy(root, *args, timeout_s, **named):
        given.append((args[-2] if root is not None else args[0], timeout_s))
        return real(root, *args, timeout_s=timeout_s, **named)

    monkeypatch.setattr(moxi.git, "run", spy)
    assert acts.add("web", root=str(tmp_path / "web"), create=True,
                    git_timeout=20).warnings == []
    assert [what for what, _ in given] == ["init", "var", "var", "-m"]
    limits = [limit for _, limit in given]
    assert limits[0] == 20
    assert all(limit <= 20 - 0.3 for limit in limits[1:])
    assert limits == sorted(limits, reverse=True)


@posix_only
def test_a_first_commit_that_runs_out_the_shared_limit_is_stopped_and_the_add_stands(
        tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", fake_git(
        tmp_path / "bin", 'case " $* " in *" commit "*) sleep 30;; esac\nexit 0'))
    root = tmp_path / "web"
    started = time.monotonic()
    added = acts.add("web", root=str(root), create=True, git_timeout=1)
    # Stopped at the mint's own limit, well before the 30 s the commit sleeps.
    assert time.monotonic() - started < 15
    assert added.warnings == [no_commit_line(
        root, "git init and the commit ran past the 1 s they share and were stopped")]
    assert api.get("web").root == str(root)


@posix_only
def test_a_dir_mint_asks_git_nothing(tmp_path, site, git_ok):
    site.contribution("notes", KINDS)
    added = acts.add("t1", root=str(tmp_path / "t1"), kind="topic", create=True)
    assert added.warnings == [] and not git_ok.exists()


# --- the commands a message names --------------------------------------------------------

@pytest.mark.parametrize("text, quoted", [
    (r"C:\src\web", r"C:\src\web"),
    (r"C:\Users\Jane Doe\web", r'"C:\Users\Jane Doe\web"'),
    ("C:\\Program Files (x86)\\web", '"C:\\Program Files (x86)\\web"'),
    (r"C:\src\R&D", r'"C:\src\R&D"'),
    (r"\\server\share\my web", r'"\\server\share\my web"'),
    ("C:\\a&b\\", '"C:\\a&b\\\\"'),
    ("", '""'),
])
def test_a_windows_command_quotes_a_path_holding_a_space_or_special_character(
        monkeypatch, text, quoted):
    monkeypatch.setattr(os, "name", "nt")
    assert acts._quote(text) == quoted


def test_a_windows_add_command_pastes_back_a_root_with_a_space(monkeypatch):
    from moxi_projects.contributions import Planned

    row = {"key": "web", "root": r"C:\Users\Jane Doe\web", "kind": "project",
           "lead": None, "notes_root": None}
    monkeypatch.setattr(os, "name", "nt")
    assert acts._add_command(Planned(row, {}, None), None) == (
        r'moxi projects add web --root "C:\Users\Jane Doe\web"')


def test_a_posix_command_quotes_as_the_shell_does(monkeypatch):
    monkeypatch.setattr(os, "name", "posix")
    assert acts._quote("/srv/my web") == "'/srv/my web'"
    assert acts._quote("/srv/web") == "/srv/web"
