"""Commit proof for the Git paths not covered by the smaller hook tests."""

from __future__ import annotations

import shlex
import sys

import pytest

from conftest import change, commit, git, head

from moxi_repo import api, proof_record

pytestmark = pytest.mark.skipif(
    sys.platform == "win32",
    reason="exercises repo's POSIX shell hook launcher and Git editor commands",
)

PIECE = "repo/commit-proof"


def _message(repo, subject: str = "change") -> str:
    return f"{subject}\n\n{api.rules(repo)[-1]}"


def _proved(repo, name: str) -> str:
    change(repo, name)
    done = commit(repo, message=_message(repo, name))
    assert done.returncode == 0, done.stderr
    return head(repo)


def _editor(path, action: str, *, occurrence: int = 0) -> str:
    path.write_text(
        "import pathlib, sys\n"
        "path = pathlib.Path(sys.argv[1])\n"
        "lines = path.read_text(encoding='utf-8').splitlines()\n"
        "seen = 0\n"
        "for number, line in enumerate(lines):\n"
        "    if line.startswith('pick '):\n"
        f"        if seen == {occurrence}:\n"
        f"            lines[number] = {action!r} + line[4:]\n"
        "            break\n"
        "        seen += 1\n"
        "path.write_text('\\n'.join(lines) + '\\n', encoding='utf-8')\n",
        encoding="utf-8",
    )
    return shlex.join([sys.executable, str(path)])


def test_git_c_commit_reads_line(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    change(repo, "through-c.txt")

    done = git(demo.tmp, "-C", str(repo), "commit", "-q", "-m", _message(repo))

    assert done.returncode == 0
    assert api.proof(repo, "HEAD").commits[0].how == "line"


def test_rebase_apply_preserves_proof(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    git(repo, "switch", "-q", "-c", "side")
    original = _proved(repo, "side.txt")
    git(repo, "switch", "-q", "main")
    change(repo, "main.txt")
    git(repo, "commit", "-q", "--no-verify", "-m", "main")
    git(repo, "switch", "-q", "side")

    git(repo, "rebase", "--apply", "main")

    assert head(repo) != original
    assert api.proof(repo, "HEAD").commits[0].how == "replay"


@pytest.mark.parametrize("unproved_member", [False, True])
def test_interactive_squash_needs_every_member_proved(demo, unproved_member):
    repo = demo.repo()
    api.add(repo, [PIECE])
    base = head(repo)
    _proved(repo, "one.txt")
    change(repo, "two.txt")
    if unproved_member:
        git(repo, "commit", "-q", "--no-verify", "-m", "two")
    else:
        done = commit(repo, message=_message(repo, "two"))
        assert done.returncode == 0, done.stderr
    sequence = _editor(demo.tmp / "squash.py", "squash", occurrence=1)

    git(repo, "rebase", "-i", base,
        env={"GIT_SEQUENCE_EDITOR": sequence, "GIT_EDITOR": "true"})

    expected = "unproved" if unproved_member else "replay"
    assert api.proof(repo, "HEAD").commits[0].how == expected


def test_rebase_of_a_no_verify_commit_stays_unproved(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    git(repo, "switch", "-q", "-c", "side")
    change(repo, "side.txt")
    git(repo, "commit", "-q", "--no-verify", "-m", "side")
    git(repo, "switch", "-q", "main")
    change(repo, "main.txt")
    git(repo, "commit", "-q", "--no-verify", "-m", "main")
    git(repo, "switch", "-q", "side")

    git(repo, "rebase", "main")

    assert api.proof(repo, "HEAD").commits[0].how == "unproved"


def test_changed_conflict_resolution_is_unproved_until_amended_with_the_line(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    git(repo, "switch", "-q", "-c", "side")
    (repo / "README.md").write_text("side\n", encoding="utf-8")
    git(repo, "add", "README.md")
    assert commit(repo, message=_message(repo, "side")).returncode == 0
    git(repo, "switch", "-q", "main")
    (repo / "README.md").write_text("main\n", encoding="utf-8")
    git(repo, "commit", "-q", "--no-verify", "-am", "main")
    git(repo, "switch", "-q", "side")
    assert git(repo, "rebase", "main", check=False).returncode != 0
    (repo / "README.md").write_text("different resolution\n", encoding="utf-8")
    git(repo, "add", "README.md")

    git(repo, "-c", "core.editor=true", "rebase", "--continue")

    unproved = api.proof(repo, "HEAD").commits[0]
    assert unproved.how == "unproved" and "git commit --amend" in unproved.fix
    done = commit(repo, "--amend", message=_message(repo, "fixed"))
    assert done.returncode == 0, done.stderr
    assert api.proof(repo, "HEAD").commits[0].how == "line"


def test_git_am_reads_a_recorded_change_as_replay(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    base = head(repo)
    original = _proved(repo, "mail.txt")
    patch = git(repo, "format-patch", "-1", "--stdout", original).stdout
    git(repo, "switch", "-q", "-c", "mailed", base)
    change(repo, "nearby.txt")
    git(repo, "commit", "-q", "--no-verify", "-m", "nearby")

    git(repo, "am", stdin_data=patch)

    assert api.proof(repo, "HEAD").commits[0].how == "replay"


def test_merge_squash_then_commit_reads_line(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    git(repo, "switch", "-q", "-c", "side")
    change(repo, "side.txt")
    git(repo, "commit", "-q", "--no-verify", "-m", "side")
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "--squash", "side")

    done = commit(repo, message=_message(repo, "squashed"))

    assert done.returncode == 0, done.stderr
    assert api.proof(repo, "HEAD").commits[0].how == "line"


def test_fast_forward_keeps_each_commits_existing_proof(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    git(repo, "switch", "-q", "-c", "side")
    proved = _proved(repo, "side.txt")
    git(repo, "switch", "-q", "main")

    git(repo, "merge", "--ff-only", "side")

    assert head(repo) == proved
    assert api.proof(repo, "HEAD").commits[0].how == "line"


def test_commit_tree_reads_a_recorded_change_as_replay(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    base = head(repo)
    original = _proved(repo, "plumbing.txt")
    tree = git(repo, "rev-parse", f"{original}^{{tree}}").stdout.strip()
    made = git(repo, "commit-tree", tree, "-p", base, "-m", "plumbing").stdout.strip()
    git(repo, "update-ref", "refs/heads/plumbing", made)
    git(repo, "switch", "-q", "plumbing")

    assert api.proof(repo, "HEAD").commits[0].how == "replay"


def test_interactive_reword_reads_replay(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    base = head(repo)
    original = _proved(repo, "reword.txt")
    sequence = _editor(demo.tmp / "reword.py", "reword")
    message_editor = demo.tmp / "message.py"
    message_editor.write_text(
        "import pathlib, sys\n"
        "path = pathlib.Path(sys.argv[1])\n"
        "path.write_text('reworded\\n', encoding='utf-8')\n",
        encoding="utf-8",
    )

    git(repo, "rebase", "-i", base,
        env={"GIT_SEQUENCE_EDITOR": sequence,
             "GIT_EDITOR": shlex.join([sys.executable, str(message_editor)])})

    assert head(repo) != original
    assert api.proof(repo, "HEAD").commits[0].how == "replay"


def test_interactive_edit_amended_with_the_line_reads_line(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    base = head(repo)
    _proved(repo, "edit.txt")
    sequence = _editor(demo.tmp / "edit.py", "edit")

    git(repo, "rebase", "-i", base, env={"GIT_SEQUENCE_EDITOR": sequence})
    done = commit(repo, "--amend", message=_message(repo, "edited"))
    assert done.returncode == 0, done.stderr
    git(repo, "rebase", "--continue")

    assert api.proof(repo, "HEAD").commits[0].how == "line"


def test_a_later_no_verify_commit_can_take_a_stale_pending_pass(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    change(repo, "stale.txt")
    tree = git(repo, "write-tree").stdout.strip()
    proof_record.write_pending(repo / ".git", {
        "tree": tree,
        "how": "line",
        "head": head(repo),
        "at": "2026-01-01T00:00:00+00:00",
    })

    git(repo, "commit", "-q", "--no-verify", "-m", "takes stale pass")

    assert api.proof(repo, "HEAD").commits[0].how == "line"


def test_a_change_moved_within_its_file_reads_replay(demo):
    repo = demo.repo()
    (repo / "list.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    git(repo, "add", "list.txt")
    git(repo, "commit", "-q", "-m", "list")
    api.add(repo, [PIECE])
    git(repo, "switch", "-q", "-c", "side")
    (repo / "list.txt").write_text("one\nTWO\nthree\n", encoding="utf-8")
    git(repo, "add", "list.txt")
    assert commit(repo, message=_message(repo, "middle")).returncode == 0
    git(repo, "switch", "-q", "main")
    (repo / "list.txt").write_text("zero\none\ntwo\nthree\n", encoding="utf-8")
    git(repo, "commit", "-q", "--no-verify", "-am", "nearby")
    git(repo, "switch", "-q", "side")

    git(repo, "rebase", "main")

    assert api.proof(repo, "HEAD").commits[0].how == "replay"
