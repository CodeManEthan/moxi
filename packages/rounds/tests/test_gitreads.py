"""The git reader's kept answers: a read only the commit graph decides runs git
once, however often the queue's passes ask it, and is kept until a branch leaves a
commit it names; a branch's position is read fresh every time, because it moves."""

from __future__ import annotations

import shutil
import subprocess
import sys

import pytest
from conftest import GitRepo

from moxi import proc
from moxi_rounds import checking, gitreads, log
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
