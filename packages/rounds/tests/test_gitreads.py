"""The git reader's kept answers: a read only the commit graph decides runs git
once, however often the queue's passes ask it, and is kept until a branch leaves a
commit it names; a branch's position is read fresh every time, because it moves."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

import pytest
from conftest import GitRepo

from moxi import git as core_git
from moxi import proc
from moxi_rounds import (checking, ci_refs, cloud_check, finishing, gitreads, log, queue_ci,
                         rebuilding)
from moxi_rounds.gitreads import Git


@pytest.fixture
def counted(monkeypatch):
    calls = []
    real_run = proc.run

    def counting(argv, **kwargs):
        calls.append(list(argv))
        return real_run(argv, **kwargs)

    monkeypatch.setattr(proc, "run", counting)
    gitreads._MEMO.clear()
    yield calls
    gitreads._MEMO.clear()


def test_a_graph_read_runs_git_once(git_repo, counted):
    head = git_repo.commit("a.txt")
    git = Git(git_repo.root)
    assert git.tree(head) == git.tree(head)
    assert git.committed_at(head) == git.committed_at(head)
    assert git.parents(head) == git.parents(head)
    assert git.present([head]) == git.present([head]) == (head,)
    assert git.is_ancestor(head, head) and git.is_ancestor(head, head)
    assert git.merge_bases(head, head) == git.merge_bases(head, head)
    assert git.between(head, head) == git.between(head, head) == []
    assert git.changed_paths(head, head) == git.changed_paths(head, head)
    trees = [c for c in counted if "rev-parse" in c and any("^{tree}" in a for a in c)]
    assert len(trees) == 1, counted


def test_a_branch_position_is_read_fresh(git_repo, counted):
    git = Git(git_repo.root)
    first = git.branch("main")
    head = git_repo.commit("b.txt")
    assert git.branch("main") == head != first
    reads = [c for c in counted if "refs/heads/main^{commit}" in " ".join(c)]
    assert len(reads) == 2, counted


def test_a_commit_the_repo_lacks_is_asked_again_once_it_arrives(git_repo, counted):
    base = git_repo.rev()
    other = GitRepo(git_repo.root.parent / "other")
    shutil.copytree(git_repo.root, other.root, symlinks=True)
    later = other.commit("later.txt")
    git = Git(git_repo.root)
    assert git.present([base, later]) == (base,)
    assert git.oldest_past(base, later) is None
    git_repo.git("fetch", "-q", str(other.root), "main")
    assert git.present([base, later]) == (base, later)
    assert git.oldest_past(base, later) == later


def test_a_snapshot_answers_every_branch_from_one_git_read(git_repo, counted):
    git_repo.switch("feature/one", new_from="main")
    one = git_repo.commit("one.txt")
    git_repo.switch("main")
    git = Git(git_repo.root)
    expected = {name: git.branch(name) for name in ("main", "feature/one", "gone")}
    counted.clear()

    snapshot = git.snapshot()
    found = {name: snapshot.branch(name) for name in ("main", "feature/one", "gone")}

    assert found == expected and found["feature/one"] == one and found["gone"] is None
    assert [call[3:4] for call in counted] == [["for-each-ref"]], counted


@pytest.mark.parametrize("separator", ["\u2028", "\u0085"],
                         ids=["line-separator", "next-line"])
def test_a_snapshot_keeps_unicode_line_separators_in_branch_names(git_repo, separator):
    branch = f"feature{separator}one"
    git_repo.switch(branch, new_from="main")
    head = git_repo.commit("unicode.txt")

    snapshot = Git(git_repo.root).snapshot()

    assert snapshot.branch(branch) == head


def test_a_branch_moved_after_a_snapshot_is_read_by_the_next_one(git_repo):
    snapshot = Git(git_repo.root).snapshot()
    first = snapshot.branch("main")
    later = git_repo.commit("b.txt")

    assert snapshot.branch("main") == first != later
    assert Git(git_repo.root).snapshot().branch("main") == later
    assert gitreads.Snapshots().git(git_repo.root).branch("main") == later


def _ask_of_main(git_repo, base: str, side: str) -> None:
    """What a pass asks of a build whose target is main, as main stands."""
    git = Git(git_repo.root).snapshot()
    main = git.branch("main")
    assert git.is_ancestor(base, main) and git.merge_bases(side, main) == (base,)
    assert git.newest([base, main]) == main
    assert git.changed_paths(base, main) and git.numstat(base, main)
    assert git.between(base, main) and git.between(base, side, nor=(main,)) == [side]


def _side(git_repo) -> tuple[str, str]:
    """Main's head, and the head of a branch cut there with a commit of its own."""
    base = git_repo.rev()
    git_repo.switch("side", new_from="main")
    side = git_repo.commit("side.txt")
    git_repo.switch("main")
    return base, side


def test_answers_about_a_head_a_branch_left_do_not_pile_up(git_repo, counted):
    base, side = _side(git_repo)
    kept = []
    for n in range(4):
        git_repo.commit(f"main-{n}.txt")
        _ask_of_main(git_repo, base, side)
        kept.append(len(gitreads._MEMO))
    assert kept == kept[:1] * 4 and kept[0] >= 7


def test_a_moved_branch_leaves_the_answers_about_other_commits(git_repo, counted):
    base, side = _side(git_repo)
    left = git_repo.commit("main.txt")
    _ask_of_main(git_repo, base, side)
    git = Git(git_repo.root)
    apart = git.changed_paths(base, side)
    git_repo.commit("later.txt")
    git.snapshot()
    counted.clear()
    assert git.changed_paths(base, side) == apart
    assert counted == []
    # One about the commit main left is read once more, and then kept again.
    for _ in range(2):
        git.snapshot()
        assert git.is_ancestor(base, left)
    assert sum("--is-ancestor" in call for call in counted) == 1, counted


def test_a_branch_moved_in_one_repo_leaves_another_repo_s_answers(git_repo, counted):
    base, side = _side(git_repo)
    git_repo.commit("main.txt")
    other = GitRepo(git_repo.root.parent / "other")
    shutil.copytree(git_repo.root, other.root, symlinks=True)
    for repo in (git_repo, other):
        _ask_of_main(repo, base, side)
    git_repo.commit("later.txt")
    Git(git_repo.root).snapshot()
    counted.clear()
    _ask_of_main(other, base, side)
    assert [call for call in counted if "for-each-ref" not in call] == []


def test_snapshots_read_each_repo_once(git_repo, counted):
    snapshots = gitreads.Snapshots()
    first = snapshots.git(git_repo.root)

    assert snapshots.git(git_repo.root) is first
    assert snapshots.git(str(git_repo.root)) is first
    assert sum("for-each-ref" in call for call in counted) == 1, counted


def test_a_file_at_a_commit_is_told_from_a_tree_and_from_nothing(git_repo):
    head = git_repo.commit("src/a.txt")
    git = Git(git_repo.root)
    assert git.is_file_at(head, "src/a.txt")
    assert not git.is_file_at(head, "src")
    assert not git.is_file_at(head, "src/b.txt")


#: A file name whose bytes are not UTF-8 (`é` as Latin-1 writes it), and one that is.
ODD_NAME, UTF8_NAME = b"caf\xe9.txt", "café.txt".encode()


def git_bytes(repo: GitRepo, *args: str, stdin: bytes = b"") -> bytes:
    """Run git in `repo` with `stdin` as bytes; what it printed, as bytes."""
    done = subprocess.run(["git", "-C", str(repo.root), *args], env=repo.env(),
                          input=stdin, capture_output=True, check=True)
    return done.stdout


def with_files(repo: GitRepo, base: str, files: dict[bytes, bytes],
               message: str = "files with any name") -> str:
    """A commit on `base` whose tree is `base`'s and a file for each name of `files`,
    made through git's plumbing, so no name need be one this system's disk can hold."""
    entries = git_bytes(repo, "ls-tree", "-z", base)
    for name, data in files.items():
        blob = git_bytes(repo, "hash-object", "-w", "--stdin", stdin=data).strip()
        entries += b"100644 blob " + blob + b"\t" + name + b"\0"
    tree = git_bytes(repo, "mktree", "-z", stdin=entries).strip().decode()
    return git_bytes(repo, "commit-tree", tree, "-p", base, "-m", message).strip().decode()


def test_a_changed_path_that_is_not_utf_8_is_read_with_its_odd_bytes_written_out(
        git_repo):
    base = git_repo.rev()
    head = with_files(git_repo, base, {ODD_NAME: b"odd\n", UTF8_NAME: b"utf-8\n"})

    found = Git(git_repo.root).changed_paths(base, head)

    assert found == frozenset({"caf\\xe9.txt", "café.txt"})
    # Each can be written as UTF-8: no lone surrogate stands for a byte.
    assert [one.encode("utf-8") for one in sorted(found)] == [b"caf\\xe9.txt", UTF8_NAME]


#: Names a line-based count would read wrong: one with a space, one with a line break,
#: one that isn't ASCII and one that isn't UTF-8.
COUNTED_NAMES = (b"two words.txt", b"line\nbreak.txt", UTF8_NAME, ODD_NAME)


def test_a_commit_s_files_are_counted_one_per_name_whatever_it_holds(git_repo, counted):
    base = git_repo.rev()
    head = with_files(git_repo, base, {name: b"x\n" for name in COUNTED_NAMES})
    git = Git(git_repo.root)
    before = len(git_bytes(git_repo, "ls-tree", "-r", "-z", "--name-only", base)
                 .split(b"\0")) - 1

    assert git.file_count(head) == before + len(COUNTED_NAMES)
    counted.clear()
    assert git.file_count(head) == before + len(COUNTED_NAMES)
    assert counted == []


def test_a_file_under_a_tree_counts_and_the_tree_does_not(git_repo, counted):
    head = git_repo.commit("src/deep/a.txt")
    git = Git(git_repo.root)
    names = git_bytes(git_repo, "ls-tree", "-r", "-z", "--name-only", head).split(b"\0")
    assert b"src/deep/a.txt" in names
    assert git.file_count(head) == len([one for one in names if one])


def test_a_commit_the_repo_lacks_can_t_be_counted_and_is_asked_again(git_repo, counted):
    git = Git(git_repo.root)
    missing = "1" * 40
    with pytest.raises(gitreads.GitError):
        git.file_count(missing)
    with pytest.raises(gitreads.GitError):
        git.file_count(missing)
    assert sum("ls-tree" in call for call in counted) == 2, counted
    with pytest.raises(gitreads.GitError):
        git.file_count("main")


# -- how a call that failed is told --------------------------------------------------------

def why(root) -> str:
    """What the error of a read git gave no answer for says of git."""
    with pytest.raises(gitreads.GitError) as failed:
        Git(root).top()
    command = f"`git -C {root} rev-parse --show-toplevel` "
    assert failed.value.reason.startswith(command)
    assert failed.value.argv == ["git", "-C", str(root), "rev-parse", "--show-toplevel"]
    return failed.value.reason.removeprefix(command)


def test_no_git_is_said_and_is_no_answer(only_git, tmp_path):
    only_git(None)
    assert why(tmp_path) == "could not run: no git is on PATH"


def test_a_git_out_of_time_is_said_and_is_no_answer(only_git, tmp_path, monkeypatch):
    only_git("import time\ntime.sleep(60)\n")
    monkeypatch.setattr(gitreads, "GIT_TIMEOUT_S", 0.3)
    assert why(tmp_path) == "gave no answer in 0.3 seconds"


def test_a_git_that_refuses_is_said_with_its_code_and_words(only_git, tmp_path):
    only_git("import sys\nprint('two\\nlines ' + 'x' * 300, file=sys.stderr)\nsys.exit(3)\n")
    assert why(tmp_path) == "exited 3: two lines " + "x" * 190


def test_a_git_ended_from_outside_is_no_answer(only_git, tmp_path):
    only_git("""
import os, signal, sys
if sys.platform == "win32":
    import ctypes
    ctypes.windll.kernel32.ExitProcess(ctypes.c_uint(0xC000013A))
os.kill(os.getpid(), signal.SIGTERM)
""")
    code = 0xC000013A if sys.platform == "win32" else -15
    assert why(tmp_path) == f"exited {code}"
    assert not Git(tmp_path).answer("rev-parse", "--show-toplevel").answered


def test_a_path_outside_git_and_one_that_is_gone_are_in_no_work_tree(tmp_path):
    assert Git(tmp_path).top() is None
    assert Git(tmp_path / "gone").top() is None


def test_git_sees_no_git_variable_and_no_list_of_passed_checks(
        only_git, tmp_path, monkeypatch):
    for name in ("GIT_DIR", "GIT_CONFIG_COUNT", "GIT_SSH_COMMAND", gitreads.PASSED_ENV):
        monkeypatch.setenv(name, "0")
    only_git("import os\nprint(*sorted(name for name in os.environ if "
             f"name.startswith('GIT_') or name == {gitreads.PASSED_ENV!r}), sep=',')\n")
    assert Git(tmp_path)._run("status") == (0, "\n")


def test_text_ends_each_line_in_a_line_feed_and_bytes_are_as_written(only_git, tmp_path):
    only_git("import sys\nsys.stdout.buffer.write(b'one\\r\\ntwo\\n')\n")
    git = Git(tmp_path)
    assert git._run("status")[1] == "one\ntwo\n"
    assert git._bytes("status") == b"one\r\ntwo\n"


def test_text_that_is_not_utf_8_is_never_read_as_empty(only_git, tmp_path):
    only_git("import sys\nsys.stdout.buffer.write(b'caf\\xe9')\n")
    with pytest.raises(UnicodeDecodeError):
        Git(tmp_path)._run("status")


def test_a_path_a_commit_holds_is_told_from_one_it_lacks_and_from_no_answer(
        git_repo, tmp_path, monkeypatch):
    head = git_repo.commit("src/a.txt")
    git = Git(git_repo.root)
    assert git.holds_at(head, "src/a.txt") and git.holds_at(head, "src")
    assert not git.holds_at(head, "src/b.txt")
    for root, commit in ((git_repo.root, "1" * 40), (tmp_path, head)):
        with pytest.raises(gitreads.GitError, match="exited 128"):
            Git(root).holds_at(commit, "src/a.txt")
    with pytest.raises(gitreads.GitError, match="gave no answer in 0 seconds"):
        git.holds_at(head, "src/a.txt", timeout_s=0)


def test_a_path_whose_content_a_partial_clone_can_t_fetch_is_still_held(
        git_repo, tmp_path):
    head = git_repo.commit("src/a.txt")
    git_repo.git("config", "uploadpack.allowFilter", "true")
    clone = GitRepo(tmp_path / "partial")
    git_repo.git("clone", "-q", "--no-checkout", "--filter=blob:none",
                 git_repo.root.as_uri(), str(clone.root))
    clone.git("remote", "set-url", "origin", (tmp_path / "gone").as_uri())
    git = Git(clone.root)
    with pytest.raises(gitreads.GitError):
        git.text_at(head, "src/a.txt")

    assert git.holds_at(head, "src/a.txt") and git.holds_at(head, "src")
    assert not git.holds_at(head, "src/b.txt")


def test_a_submodule_s_path_is_held_and_a_path_inside_it_is_not(git_repo):
    git_repo.git("update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},libs/sub")
    git_repo.git("commit", "-q", "-m", "a submodule")
    git = Git(git_repo.root)

    assert git.holds_at(git_repo.rev(), "libs/sub")
    assert not git.holds_at(git_repo.rev(), "libs/sub/a.txt")


def test_a_path_is_looked_for_as_written_and_never_as_a_pattern(git_repo):
    head = with_files(git_repo, git_repo.commit("src/a.txt"),
                      {b":(glob)a": b"x\n", b"[b].txt": b"x\n", b"b.txt": b"x\n"})
    git = Git(git_repo.root)

    assert git.holds_at(head, ":(glob)a") and git.holds_at(head, "[b].txt")
    for path in (":(glob)b*", ":/src", "*.txt", "src/*", ".", "src/../b.txt", "../b.txt"):
        assert not git.holds_at(head, path), path


def test_a_commit_whose_message_is_not_utf_8_still_gives_its_date(git_repo):
    base = git_repo.rev()
    head = git_bytes(git_repo, "-c", "i18n.commitEncoding=ISO-8859-1", "commit-tree",
                     f"{base}^{{tree}}", "-p", base, stdin=b"caf\xe9\n").strip().decode()
    assert b"caf\xe9" in git_bytes(git_repo, "cat-file", "commit", head)
    git = Git(git_repo.root)
    at = int(git_repo.git("show", "-s", "--format=%ct", head))

    assert git.committed_at(head) == at
    assert checking.committed_stamp(git, head) == log.stamp(at)
    assert checking.first_commit_at(git, base, head) == log.stamp(at)


# -- the calls that reach a remote ---------------------------------------------------------

SLEEPS = "import time\ntime.sleep(60)\n"


def test_a_call_to_a_remote_starts_one_git_with_the_caller_s_variables_added(
        only_git, tmp_path, monkeypatch, counted):
    for name in ("GIT_DIR", "GIT_CONFIG_COUNT", "GIT_SSH_COMMAND", "GIT_TERMINAL_PROMPT",
                 gitreads.PASSED_ENV):
        monkeypatch.setenv(name, "0")
    only_git("import os, sys\nprint(*sys.argv[1:], sep=',')\n"
             "print(*sorted(name for name in os.environ if name.startswith(('GIT_', "
             f"'PUSH_')) or name == {gitreads.PASSED_ENV!r}), sep=',')\n")
    answer = gitreads.remote(tmp_path, "push", "origin", "main", timeout_s=60,
                             extra_env={"PUSH_WORD": "said", "GIT_TRACE": "0"})
    assert answer.ok and gitreads.printed(answer) == (
        f"-C,{tmp_path},push,origin,main\nGIT_TRACE,PUSH_WORD")
    assert len(counted) == 1  # none for the user's own ssh


def test_a_push_and_a_fetch_past_their_limit_say_so(only_git, tmp_path):
    only_git(SLEEPS)
    pushed = gitreads.remote(tmp_path, "push", "origin", "main", timeout_s=0.3)
    assert (pushed.state, pushed.answered) == (core_git.TIMED_OUT, False)
    assert gitreads.told(pushed, "push") == "git push gave no answer in 0.3 seconds"
    fetch = ["git", "fetch", "--quiet", "origin", "main"]
    with pytest.raises(cloud_check.ReadFailed) as failed:
        cloud_check._git(fetch, tmp_path, timeout_s=0.3)
    assert (failed.value.argv, failed.value.why) == (fetch, "gave no answer in 0.3 s")


def test_a_remote_ref_git_gives_no_answer_for_is_left_with_why(tmp_path, monkeypatch):
    monkeypatch.setattr(ci_refs, "TIMEOUT_S", 0)
    assert (ci_refs._listed(tmp_path, "origin", "refs/heads/ci/*")
            == "git ls-remote gave no answer in 0 seconds")


def test_no_git_is_told_apart_from_a_git_that_refused(only_git, tmp_path):
    only_git(None)
    answer = gitreads.remote(tmp_path, "push", "origin", "main", timeout_s=60)
    assert answer.state == core_git.NOT_RUN and isinstance(answer.error, FileNotFoundError)
    assert gitreads.told(answer, "push").startswith("git could not run: [Errno 2] ")
    with pytest.raises(cloud_check.ReadFailed, match="^could not run: "):
        cloud_check._git(["git", "cat-file", "-e", "HEAD"], tmp_path, ok=(0, 1, 128))
    said = queue_ci._said(["git", "push", "origin"], cwd=tmp_path, timeout_s=60)
    assert said.code == 1 and said.said.startswith("git push origin could not run: ")


def test_a_root_that_is_gone_is_told_apart_from_an_object_git_lacks(git_repo, tmp_path):
    asked = ["git", "cat-file", "-e", "1" * 40]
    assert cloud_check._git(asked, git_repo.root, ok=(0, 1, 128))[0] in (1, 128)
    gone = tmp_path / "gone"
    with pytest.raises(cloud_check.ReadFailed, match="^could not run: .*gone"):
        cloud_check._git(asked, gone, ok=(0, 1, 128))
    said = queue_ci._said(["git", "push", "origin"], cwd=gone, timeout_s=60)
    assert said.code == 1 and said.said.startswith("git push origin could not run: ")
    refused = gitreads.remote(git_repo.root, "push", "nowhere", "main", timeout_s=60)
    assert refused.code == 128 and gitreads.entered(git_repo.root, refused) is refused


REFUSED = core_git.Answer(argv=("git", "push"), state=core_git.FAILED, code=128, out=b"",
                          err=b"fatal: no", timeout_s=60)


def test_a_place_git_cannot_run_in_is_told_with_its_own_path(tmp_path):
    a_file = tmp_path / "a file"
    a_file.write_text("")
    for place in (tmp_path / "gone", a_file):
        told = gitreads.entered(place, REFUSED)
        assert (told.state, told.code) == (core_git.NOT_RUN, None)
        assert str(told.error).endswith(repr(str(place)))


@pytest.mark.skipif(sys.platform == "win32" or not hasattr(os, "geteuid")
                    or os.geteuid() == 0, reason="a folder's rights are POSIX modes")
@pytest.mark.parametrize(("mode", "enters"), [(0o400, False), (0o100, True)])
def test_a_place_counts_as_entered_by_the_right_to_enter_it(tmp_path, mode, enters):
    """Git needs the right to enter its folder, not the right to list it."""
    place = tmp_path / "kept"
    place.mkdir()
    place.chmod(mode)
    try:
        told = gitreads.entered(place, REFUSED)
    finally:
        place.chmod(0o700)
    if enters:
        assert told is REFUSED
    else:
        assert told.state == core_git.NOT_RUN and isinstance(told.error, PermissionError)


def test_what_git_printed_is_its_output_then_its_errors_with_plain_line_ends(
        only_git, tmp_path):
    only_git("import sys\nsys.stdout.buffer.write(b'one\\r\\ntwo\\n')\nsys.stdout.flush()\n"
             "sys.stderr.buffer.write(b'n\\xe3o\\rdone\\n')\nsys.exit(1)\n")
    answer = gitreads.remote(tmp_path, "push", timeout_s=60)
    assert gitreads.told(answer, "push") == "one\ntwo\nn\ufffdo\ndone"


# -- the calls that make a commit ----------------------------------------------------------

MAKES = {
    "the merge": lambda root: finishing.MergeGit(root).merge("1" * 40, "a message"),
    "the commit": lambda root: rebuilding._commit(root, "a message"),
}


@pytest.mark.parametrize("what", MAKES)
def test_a_merge_or_a_commit_past_its_limit_is_a_failure_that_says_so(
        only_git, tmp_path, monkeypatch, what):
    only_git(SLEEPS)
    monkeypatch.setattr(finishing, "MERGE_TIMEOUT_S", 0.3)
    assert MAKES[what](tmp_path) == (124, f"{what} gave no answer in 0.3 seconds")


@pytest.mark.parametrize("what", MAKES)
def test_a_merge_or_a_commit_gives_git_s_own_code_and_words(only_git, tmp_path, what):
    only_git("import sys\nprint('out')\nprint('a hook', 'said no', sep='\\n', "
             "file=sys.stderr)\nsys.exit(3)\n")
    assert MAKES[what](tmp_path) == (3, "out\na hook\nsaid no")


@pytest.mark.parametrize("what", MAKES)
def test_a_merge_or_a_commit_with_no_git_to_start_raises(only_git, tmp_path, what):
    only_git(None)
    with pytest.raises(gitreads.GitError, match="could not run: ") as failed:
        MAKES[what](tmp_path)
    assert failed.value.argv[:3] == ["git", "-C", str(tmp_path)]


def test_merges_git_gives_no_answer_for_are_not_clean(only_git, tmp_path):
    only_git(None)
    said = checking.merges_since(tmp_path, "proj-a", "1" * 40, "2" * 40, "3" * 40)
    assert said == checking.HAND


# -- a range is read as commits, never as a file name --------------------------------------

def ranged(repo: GitRepo) -> tuple[str, str, str, str]:
    """A history for the reads that take a range: `main` cut at `base`, a branch `side`
    with the commit `sided` merged into `main` after `mained`, the merge `merged`."""
    base = repo.rev()
    repo.switch("side", new_from=base)
    sided = repo.commit("side.txt")
    repo.switch("main")
    mained = repo.commit("main.txt")
    merged = repo.merge("side")
    return base, sided, mained, merged


def read_ranges(git: Git, base: str, sided: str, mained: str, merged: str) -> None:
    gitreads._MEMO.clear()
    assert git.oldest_past(base, merged) == mained
    assert git.between(base, merged) == [merged, mained, sided]
    assert git.between(base, merged, first_parent=True) == [merged, mained]
    assert git.between(base, merged, nor=[sided]) == [merged, mained]
    assert git.holds_non_merge(base, merged)
    assert git.bringing_merge(sided, merged) == merged
    gitreads._MEMO.clear()


def test_a_range_is_read_as_commits_beside_a_file_of_the_same_name(git_repo):
    base, sided, mained, merged = ranged(git_repo)
    for start, end in ((base, merged), (sided, merged)):
        (git_repo.root / f"{start}..{end}").write_text("a file, not a range\n",
                                                       encoding="utf-8")
    read_ranges(Git(git_repo.root), base, sided, mained, merged)


#: How long a repo's folder is made for the read in a long folder: short enough for git
#: to work in it on Windows without long paths, long enough that the folder and a range
#: of two full commit ids pass Windows' path limit of 260.
LONG_ROOT_CHARS = 190


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' path limit")
def test_a_range_is_read_where_the_root_and_the_range_pass_the_path_limit(
        git_repo, tmp_path):
    base, sided, mained, merged = ranged(git_repo)
    room = LONG_ROOT_CHARS - len(str(tmp_path)) - len(os.sep) * 2 - len("repo")
    if room < 1:
        pytest.skip(f"the test's folder is already longer than {LONG_ROOT_CHARS}")
    parts, left = [], room
    while left > 0:
        part = "d" * min(left, 60)
        parts.append(part)
        left -= len(part) + len(os.sep)
    root = tmp_path.joinpath(*parts, "repo")
    shutil.copytree(git_repo.root, root, symlinks=True)
    assert len(str(root)) + len(os.sep) + len(f"{base}..{merged}") > 260
    read_ranges(Git(root), base, sided, mained, merged)
