"""Rebuilding the generated files of a merge that stopped on them, in a real git repo
whose build is a small Python script."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from types import SimpleNamespace

import pytest

import generated_kit as kit
import settled_kit
from moxi_rounds import rebuilding

NO_HOOKS = pytest.mark.skipif(sys.platform == "win32",
                              reason="the test's hook is a script git runs by its #! line")


@pytest.fixture
def no_repo(monkeypatch):
    """The repo module reads as not installed."""
    from moxi import modules

    monkeypatch.setattr(modules, "available", lambda name: name != "repo")


def fake_repo(monkeypatch, rules):
    """The repo module reads as installed, its `rules` being `rules`."""
    from moxi import modules

    monkeypatch.setattr(modules, "available", lambda name: True)
    real = modules.load

    def load(name, **kwargs):
        if name != "repo":
            return real(name, **kwargs)
        return SimpleNamespace(ok=True, reason=None, api=SimpleNamespace(rules=rules))

    monkeypatch.setattr(modules, "load", load)


def parents(repo, commit: str) -> list[str]:
    return repo.git("rev-list", "--parents", "-n", "1", commit).split()[1:]


# -- a generated-only conflict -------------------------------------------------------------

def test_a_conflict_on_generated_files_alone_is_rebuilt_into_the_merge_commit(git_repo,
                                                                             no_repo):
    side = kit.diverge(git_repo)
    main = git_repo.rev()
    assert kit.merge(git_repo, side) != 0
    assert rebuilding.unmerged(rebuilding.Git(git_repo.root)) == [kit.STAMP]
    done = rebuilding.rebuild(git_repo.root, kit.generated_files(), kit.MESSAGE)
    assert done.ok, done
    assert done.generated_paths == (kit.STAMP,) and kit.STAMP in done.staged
    assert done.no_line == "the repo module is not installed"
    assert parents(git_repo, done.commit) == [main, side]
    assert git_repo.git("log", "-1", "--format=%B", done.commit) == kit.MESSAGE
    assert kit.status(git_repo) == ""
    before = (git_repo.root / kit.STAMP).read_bytes()
    kit.build(git_repo)
    assert (git_repo.root / kit.STAMP).read_bytes() == before
    assert (git_repo.root / "out" / "a.gen").read_text(encoding="utf-8") == "SIDE'S A\n"


def test_two_commands_run_in_order_and_a_rebuilt_path_named_with_no_ascii_is_staged(
        git_repo, no_repo):
    side = kit.diverge(git_repo)
    assert kit.merge(git_repo, side) != 0
    done = rebuilding.rebuild(git_repo.root, kit.generated_files("nothing", "build"),
                              kit.MESSAGE)
    assert done.ok and done.staged == (kit.STAMP,)
    assert git_repo.git("show", "--format=", "--name-only", "-c", done.commit,
                        "-z").split("\0")[0] == kit.STAMP


def test_a_source_conflict_runs_nothing_and_leaves_the_generated_paths(git_repo, no_repo):
    side = kit.diverge(git_repo, same_source=True)
    assert kit.merge(git_repo, side) != 0
    stamp = (git_repo.root / kit.STAMP).read_bytes()
    done = rebuilding.rebuild(git_repo.root, kit.generated_files(), kit.MESSAGE)
    assert done.state == rebuilding.SOURCE
    assert done.sources == ("src/a.txt",)
    assert set(done.generated_paths) == {kit.STAMP, "out/a.gen"}
    assert (git_repo.root / kit.STAMP).read_bytes() == stamp
    assert b"<<<<<<<" in stamp


# -- failures ------------------------------------------------------------------------------

def test_a_command_that_writes_a_source_fails_the_rebuild(git_repo, no_repo):
    side = kit.diverge(git_repo)
    assert kit.merge(git_repo, side) != 0
    done = rebuilding.rebuild(git_repo.root, kit.generated_files("source"), kit.MESSAGE)
    assert done.state == rebuilding.FAILED
    assert done.failure == ("a command wrote a path outside generated_files.paths: "
                            "src/extra.txt")
    assert done.step == rebuilding.CHECK_STEP
    assert rebuilding.unmerged(rebuilding.Git(git_repo.root)) == [kit.STAMP]


@pytest.mark.parametrize("mode, wrote", [("stage-source", "src/extra.txt"), ("add", None)])
def test_a_command_that_stages_a_source_fails_the_rebuild_and_one_staging_outputs_passes(
        git_repo, no_repo, mode, wrote):
    side = kit.diverge(git_repo)
    main = git_repo.rev()
    assert kit.merge(git_repo, side) != 0
    done = rebuilding.rebuild(git_repo.root, kit.generated_files(mode), kit.MESSAGE)
    if wrote is None:
        assert done.ok, done
        assert kit.STAMP in done.staged and parents(git_repo, done.commit) == [main, side]
        return
    assert done.state == rebuilding.FAILED and done.step == rebuilding.CHECK_STEP
    assert done.failure == f"a command wrote a path outside generated_files.paths: {wrote}"
    assert git_repo.rev() == main


def test_commands_that_leave_a_conflicted_path_as_it_was_fail_the_rebuild(git_repo,
                                                                         no_repo):
    side = kit.diverge(git_repo)
    assert kit.merge(git_repo, side) != 0
    done = rebuilding.rebuild(git_repo.root, kit.generated_files("nothing"), kit.MESSAGE)
    assert done.state == rebuilding.FAILED
    assert done.failure == ("the commands left a conflicted path as git's merge left it: "
                            f"{kit.STAMP}")


def test_a_conflicted_path_already_holding_the_rebuilt_bytes_is_rebuilt(git_repo,
                                                                        no_repo):
    side = kit.diverge(git_repo)
    main = git_repo.rev()
    assert kit.merge(git_repo, side) != 0
    kit.build(git_repo)  # a hand build, or a rebuild killed before its commit
    rebuilt = (git_repo.root / kit.STAMP).read_bytes()
    assert rebuilding.unmerged(rebuilding.Git(git_repo.root)) == [kit.STAMP]
    done = rebuilding.rebuild(git_repo.root, kit.generated_files(), kit.MESSAGE)
    assert done.ok, done
    assert parents(git_repo, done.commit) == [main, side]
    assert git_repo.git("show", f"{done.commit}:{kit.STAMP}").encode() + b"\n" == rebuilt
    assert kit.status(git_repo) == ""


def test_bytes_left_in_a_conflicted_path_before_the_rebuild_count_for_nothing(git_repo,
                                                                             no_repo):
    side = kit.diverge(git_repo)
    assert kit.merge(git_repo, side) != 0
    kit.build(git_repo)
    done = rebuilding.rebuild(git_repo.root, kit.generated_files("nothing"), kit.MESSAGE)
    assert done.failure == ("the commands left a conflicted path as git's merge left it: "
                            f"{kit.STAMP}")
    assert rebuilding.has_conflict_markers((git_repo.root / kit.STAMP).read_bytes())


def test_commands_that_leave_conflict_markers_fail_the_rebuild(git_repo, no_repo):
    side = kit.diverge(git_repo)
    assert kit.merge(git_repo, side) != 0
    done = rebuilding.rebuild(git_repo.root, kit.generated_files("append"), kit.MESSAGE)
    assert done.state == rebuilding.FAILED
    assert done.failure == ("the commands left conflict markers in a conflicted path: "
                            f"{kit.STAMP}")


@pytest.mark.parametrize(("data", "marked"), [
    (b"<<<<<<< HEAD\na\n=======\nb\n>>>>>>> side\n", True),
    (b"x\r\n<<<<<<< ours\r\na\r\n>>>>>>> theirs\r\n", True),
    (b"<<<<<<<<<< a\n>>>>>>>>>> b\n", True),
    (b"Title\n=======\ntext\n", False),
    (b">>>>>>> before\n<<<<<<< after\n", False),
    (b"a <<<<<<< b\nc >>>>>>> d\n", False),
])
def test_conflict_markers_are_a_line_opening_and_a_later_line_closing(data, marked):
    assert rebuilding.has_conflict_markers(data) is marked


def test_a_command_that_fails_names_its_first_line_and_keeps_its_output(git_repo,
                                                                        no_repo):
    side = kit.diverge(git_repo)
    assert kit.merge(git_repo, side) != 0
    done = rebuilding.rebuild(git_repo.root, kit.generated_files("fail"), kit.MESSAGE)
    assert done.state == rebuilding.FAILED
    assert done.failure == (f"{kit.command('fail')!r} exited 3: broken build: src/a.txt "
                            "does not parse")
    assert "broken build" in done.output
    assert done.step == rebuilding.COMMANDS_STEP
    assert not done.refused


def test_a_command_not_on_path_or_past_the_time_limit_fails_the_rebuild(git_repo,
                                                                        no_repo):
    side = kit.diverge(git_repo)
    assert kit.merge(git_repo, side) != 0
    missing = dict(kit.generated_files(), commands=["no-such-tool-for-rounds build"])
    done = rebuilding.rebuild(git_repo.root, missing, kit.MESSAGE)
    assert done.failure == ("'no-such-tool-for-rounds build' can't start: "
                            "no-such-tool-for-rounds is not found on PATH")
    done = rebuilding.rebuild(git_repo.root, kit.generated_files("sleep", timeout_s=1),
                              kit.MESSAGE)
    assert done.failure == f"{kit.command('sleep')!r} ran past the commands' 1 s"
    assert not (rebuilding.git_dir(git_repo.root) / rebuilding.TAG_FILE).exists()


@NO_HOOKS
def test_a_hook_that_refuses_the_commit_fails_the_rebuild_with_its_output(git_repo,
                                                                          no_repo):
    side = kit.diverge(git_repo)
    assert kit.merge(git_repo, side) != 0
    kit.hook(git_repo, "pre-commit", 'import sys\nprint("scan refused: a secret")\n'
                                     "sys.exit(1)")
    done = rebuilding.rebuild(git_repo.root, kit.generated_files(), kit.MESSAGE)
    assert done.state == rebuilding.FAILED
    assert done.failure == ("the commit was refused: scan refused: a secret (the repo "
                            "module is not installed)")
    assert (done.step, done.code, done.refused) == (rebuilding.COMMIT_STEP, 1, True)
    assert rebuilding.Git(git_repo.root)._run(
        "rev-parse", "--verify", "--quiet", "MERGE_HEAD", ok=(0, 1))[0] == 0


def test_a_file_error_or_a_process_error_fails_the_rebuild_with_the_merge_under_way(
        git_repo, no_repo, monkeypatch):
    import psutil

    side = kit.diverge(git_repo)
    assert kit.merge(git_repo, side) != 0

    def no_tag(path, *args, **kwargs):
        raise PermissionError(13, "Permission denied", str(path))

    with monkeypatch.context() as patch:
        patch.setattr(rebuilding.files, "atomic_write", no_tag)
        done = rebuilding.rebuild(git_repo.root, kit.generated_files(), kit.MESSAGE)
    assert done.state == rebuilding.FAILED
    assert done.failure.startswith("the rebuild could not read or write a file: "
                                   "[Errno 13] Permission denied")
    assert done.generated_paths == (kit.STAMP,)
    assert done.step == rebuilding.COMMANDS_STEP

    def unreadable(place):
        raise psutil.AccessDenied(4321)

    monkeypatch.setattr(rebuilding, "end_leftovers", unreadable)
    done = rebuilding.rebuild(git_repo.root, kit.generated_files(), kit.MESSAGE)
    assert done.state == rebuilding.FAILED
    assert done.failure.startswith("the processes of an earlier rebuild could not be read "
                                   "or ended: ")
    assert rebuilding.Git(git_repo.root)._run(
        "rev-parse", "--verify", "--quiet", "MERGE_HEAD", ok=(0, 1))[0] == 0


# -- the commit line -----------------------------------------------------------------------

REFUSE_NO_LINE = (
    "import sys\n"
    "text = open(sys.argv[1], encoding='utf-8').read()\n"
    "if 'Commit-Check: 0123456789ab' not in text.splitlines():\n"
    "    print('commit-proof: no Commit-Check line'); sys.exit(1)")


@NO_HOOKS
def test_a_repo_with_the_proof_gets_its_line_in_the_rebuilt_merge(git_repo, monkeypatch):
    asked = []

    def rules(path):
        asked.append(str(path))
        return [f"commit rules for {path}", "- a rule line", "Commit-Check: 0123456789ab"]

    fake_repo(monkeypatch, rules)
    side = kit.diverge(git_repo)
    assert kit.merge(git_repo, side) != 0
    kit.hook(git_repo, "commit-msg", REFUSE_NO_LINE)
    done = rebuilding.rebuild(git_repo.root, kit.generated_files(), kit.MESSAGE)
    assert done.ok, done
    assert asked == [str(git_repo.root)]
    assert git_repo.git("log", "-1", "--format=%B", done.commit) == (
        f"{kit.MESSAGE}\n\nCommit-Check: 0123456789ab")


def test_a_repo_without_the_proof_piece_commits_with_no_line(git_repo, monkeypatch):
    fake_repo(monkeypatch, lambda path: [f"no commit rules for {path}"])
    side = kit.diverge(git_repo)
    assert kit.merge(git_repo, side) != 0
    done = rebuilding.rebuild(git_repo.root, kit.generated_files(), kit.MESSAGE)
    assert done.ok
    assert done.no_line == "moxi repo rules gives no Commit-Check line in this repo"
    assert git_repo.git("log", "-1", "--format=%B", done.commit) == kit.MESSAGE


@NO_HOOKS
def test_rules_that_raise_give_no_line_and_name_why_when_a_hook_refuses(git_repo,
                                                                        monkeypatch):
    def rules(path):
        raise RuntimeError(f"{path} is in no indexed repo")

    fake_repo(monkeypatch, rules)
    side = kit.diverge(git_repo)
    assert kit.merge(git_repo, side) != 0
    kit.hook(git_repo, "commit-msg", REFUSE_NO_LINE)
    done = rebuilding.rebuild(git_repo.root, kit.generated_files(), kit.MESSAGE)
    assert done.state == rebuilding.FAILED
    assert done.failure == (
        "the commit was refused: commit-proof: no Commit-Check line (moxi repo rules gave "
        f"no line: {git_repo.root} is in no indexed repo)")


NEEDS_REPO = pytest.mark.skipif(
    importlib.util.find_spec("moxi_repo") is None,
    reason="moxi-repo (the repo extra) is not installed, so there is no commit-proof "
           "piece to commit the rebuilt merge through")
REPO_HOOKS = pytest.mark.skipif(sys.platform == "win32",
                                reason="repo's git hooks are POSIX sh scripts here")


@NEEDS_REPO
@REPO_HOOKS
def test_a_rebuilt_merge_passes_repos_real_commit_proof_with_its_line_and_not_without(
        git_repo, monkeypatch):
    from moxi import cli

    side = kit.diverge(git_repo)
    main = git_repo.rev()
    assert cli.main(["repo", "git-hooks", "add", str(git_repo.root),
                     "repo/commit-proof"]) == 0
    assert kit.merge(git_repo, side) != 0
    with monkeypatch.context() as patch:
        patch.setattr(rebuilding, "commit_line", lambda place: (None, "withheld here"))
        done = rebuilding.rebuild(git_repo.root, kit.generated_files(), kit.MESSAGE)
    assert done.state == rebuilding.FAILED
    assert done.failure.startswith("the commit was refused: ")
    assert "repo/commit-proof" in done.failure and "Commit-Check" in done.output
    assert done.failure.endswith("(withheld here)")
    git_repo.git("merge", "--abort")
    assert kit.merge(git_repo, side) != 0
    done = rebuilding.rebuild(git_repo.root, kit.generated_files(), kit.MESSAGE)
    assert done.ok, done
    assert done.no_line is None
    assert parents(git_repo, done.commit) == [main, side]
    assert git_repo.git("log", "-1", "--format=%B", done.commit) == kit.MESSAGE
    assert kit.status(git_repo) == ""


# -- leftovers -----------------------------------------------------------------------------

@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows ends a run's processes with its job, not by its tag")
def test_a_tagged_leftover_of_a_killed_rebuild_is_ended_before_the_next_run(git_repo):
    from moxi import proc
    from moxi_dev.testing import PROC_WAIT_S

    tag_file = rebuilding.git_dir(git_repo.root) / rebuilding.TAG_FILE
    tag_file.write_text("rounds-rebuild-left\n", encoding="utf-8")
    left = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"],
                            env={**kit.os.environ, proc.RUN_TAG_ENV: "rounds-rebuild-left"})
    try:
        from moxi_dev.testing import wait_for

        wait_for(lambda: (proc.process_env(left.pid) or {}).get(proc.RUN_TAG_ENV)
                 == "rounds-rebuild-left", PROC_WAIT_S, what="the leftover's environment")
        assert rebuilding.end_leftovers(git_repo.root) == []
        assert left.wait(timeout=PROC_WAIT_S) is not None
        assert not tag_file.exists()
    finally:
        if left.poll() is None:
            left.kill()
            left.wait()


def test_with_no_tag_file_there_is_nothing_to_end(git_repo):
    assert rebuilding.end_leftovers(git_repo.root) == []


# -- the install in a check's worktree ---------------------------------------------------

INSTALL = ("import pathlib, sys; "
           "open(sys.argv[1], 'a', encoding='utf-8').write(pathlib.Path.cwd().name + '\\n')")


def installs(tmp_path, code: str = INSTALL) -> tuple[dict, object]:
    """A `generated_files` table whose first command runs `code`, which logs to a file
    outside the repo, and whose second would fail; and the log."""
    import shlex

    log = tmp_path / "install.log"
    first = shlex.join([sys.executable, "-c", code, str(log)])
    return {"paths": ["out/*"], "commands": [first, kit.command("fail")],
            "timeout_s": 60}, log


def ran(log) -> int:
    return len(log.read_text(encoding="utf-8").splitlines()) if log.exists() else 0


def test_the_install_runs_the_first_command_alone_and_again_only_for_new_lockfiles(
        git_repo, tmp_path):
    generated, log = installs(tmp_path)
    (git_repo.root / "web").mkdir()
    git_repo.commit("web/yarn.lock", "one")
    assert rebuilding.install(git_repo.root, generated) == (None, "")
    assert ran(log) == 1
    marker = rebuilding.git_dir(git_repo.root) / rebuilding.INSTALLED_FILE
    assert marker.read_text(encoding="utf-8") == rebuilding.lockfiles(git_repo.root)
    assert rebuilding.lockfiles(git_repo.root).endswith(" web/yarn.lock\n")

    git_repo.commit("notes.txt", "not a lockfile")
    assert rebuilding.install(git_repo.root, generated) == (None, "")
    assert ran(log) == 1

    git_repo.commit("web/yarn.lock", "two")
    assert rebuilding.install(git_repo.root, generated) == (None, "")
    assert ran(log) == 2


def test_a_failed_install_keeps_no_mark_and_runs_again(git_repo, tmp_path):
    generated, log = installs(tmp_path, INSTALL + "; sys.exit(5)")
    why, _output = rebuilding.install(git_repo.root, generated)
    assert why is not None and "exited 5" in why
    assert not (rebuilding.git_dir(git_repo.root) / rebuilding.INSTALLED_FILE).exists()
    rebuilding.install(git_repo.root, generated)
    assert ran(log) == 2


def test_with_no_command_the_install_runs_nothing(git_repo):
    assert rebuilding.install(git_repo.root, {"paths": [], "commands": [],
                                              "timeout_s": 60}) == (None, "")
    assert not (rebuilding.git_dir(git_repo.root) / rebuilding.INSTALLED_FILE).exists()


def test_the_way_to_merge_the_target_names_merge_target_only_with_generated_files():
    assert rebuilding.merge_way("main", has_merge_target=True) == (
        "moxi rounds merge-target in the build's worktree")
    assert rebuilding.merge_way("main", has_merge_target=False) == (
        "git merge --no-ff main in the build's worktree")


# -- the settled files ---------------------------------------------------------------------

def settling(repo, mode: str) -> dict:
    """A merge of `side` into `main` stopped before its commit, both having changed the
    news since they parted: the `settled_files` table it owes, with the command `mode`."""
    settled_kit.start(repo)
    repo.switch("side", new_from=repo.rev())
    side = repo.commit("news.txt", settled_kit.news("side"))
    repo.switch("main")
    main = repo.commit("news.txt", settled_kit.news("main"))
    repo.git("merge", "--no-ff", "--no-commit", "-q", "side")
    table = {"paths": ["news.txt"], "commands": [settled_kit.command(mode)],
             "timeout_s": 60}
    owed = rebuilding.to_settle(rebuilding.Git(repo.root), table, target=main, tip=side)
    assert owed is not None
    return owed


@pytest.mark.parametrize("mode, text", [
    ("stage", "# main | side\nmain\nold\nside\n"),
    ("remove", None),
], ids=["staged", "removed with git rm"])
def test_a_path_of_paths_a_command_staged_or_removed_itself_is_settled(git_repo, no_repo,
                                                                      mode, text):
    table = settling(git_repo, mode)
    main, side = git_repo.rev(), git_repo.rev("side")
    done = rebuilding.rebuild(git_repo.root, None, kit.MESSAGE, settled_files=table)
    assert done.ok, done
    assert done.settled == ("news.txt",) and done.staged == ("news.txt",)
    assert parents(git_repo, done.commit) == [main, side]
    listed = git_repo.git("ls-tree", "--name-only", done.commit).splitlines()
    if text is None:
        assert "news.txt" not in listed
    else:
        assert git_repo.git("show", f"{done.commit}:news.txt") + "\n" == text
    assert kit.status(git_repo) == ""


def test_a_command_that_stages_a_path_outside_paths_fails_the_settling(git_repo, no_repo):
    table = settling(git_repo, "stage-other")
    main = git_repo.rev()
    done = rebuilding.rebuild(git_repo.root, None, kit.MESSAGE, settled_files=table)
    assert done.unsettled
    assert done.failure == "a command wrote a path outside settled_files.paths: extra.txt"
    assert git_repo.rev() == main and done.moved_from is None


@pytest.mark.parametrize("mode", ["commit", "commit-fail"])
def test_a_command_that_commits_fails_the_settling_first_whatever_it_exits(git_repo,
                                                                          no_repo, mode):
    table = settling(git_repo, mode)
    main, side = git_repo.rev(), git_repo.rev("side")
    done = rebuilding.rebuild(git_repo.root, None, kit.MESSAGE, settled_files=table)
    made = git_repo.rev()
    assert made != main and done.unsettled and done.moved_from == main
    assert done.failure == ("a command committed or ended the merge: "
                            f"HEAD was {main} and is {made}; MERGE_HEAD was {side} and is "
                            "none")
    assert ("the news can't be sorted" in done.output) == (mode == "commit-fail")
