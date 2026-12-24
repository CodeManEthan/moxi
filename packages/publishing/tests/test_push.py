"""The push piece, against real repos and a bare remote: the word, each rule for a ref,
what is new to the remote and how it is judged, and the log."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import commit, fingerprint, git, public_repo, token, write_config

PIECE = "publishing/push"
POINTER = "0123abcd9" + "@" + "2026-01-02"
#: A ruling-shaped tag, joined at run time so no file spells one whole.
TAG = "[" + "Q7" + "]"


@pytest.fixture
def pub(repo, names, remote):
    return public_repo(repo, PIECE, sets=("main=main",))


def push(repo, *args, env=None):
    return git(repo, "push", "-q", *args, check=False, env=env)


def refused(done, *texts):
    assert done.returncode != 0, done.stderr
    for text in texts:
        assert text in done.stderr, (text, done.stderr)


def passed(done):
    assert done.returncode == 0, done.stderr


def log_lines():
    from moxi_publishing import push as piece

    path = piece.log_path()
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def head(repo, rev="HEAD"):
    return git(repo, "rev-parse", rev).stdout.strip()


# -- the word -------------------------------------------------------------------------------

def test_the_push_piece_asks_for_no_word_and_logs_one_given(repo, names, remote):
    public_repo(repo, PIECE, sets=("main=main",))
    commit(repo, "Add")
    passed(push(repo, "origin", "main"))
    assert log_lines()[-1]["word"] is None
    commit(repo, "Again")
    passed(push(repo, "origin", "main", env={"MOXI_PUBLISHING_PUSH_WORD": "two words"}))
    assert log_lines()[-1]["word"] == "two words"


def test_a_leftover_word_required_refuses_every_push(repo, names, remote):
    public_repo(repo, PIECE, sets=("main=main",))
    git(repo, "config", "moxi-repo.piece.publishing/push.word-required", "true")
    commit(repo, "Add")
    refused(push(repo, "origin", "main", env={"MOXI_PUBLISHING_PUSH_WORD": "comms:1"}),
            "still holds word-required = true")
    git(repo, "config", "moxi-repo.piece.publishing/push.word-required", "false")
    passed(push(repo, "origin", "main"))


# -- branches -------------------------------------------------------------------------------

def test_a_branch_moved_forward_or_created_passes_and_is_logged(pub, remote):
    commit(pub, "Add")
    passed(push(pub, "origin", "main"))
    git(pub, "switch", "-q", "-c", "topic")
    commit(pub, "More")
    passed(push(pub, "origin", "topic"))
    last = log_lines()[-1]
    assert last["remote"] == "origin" and last["url"] == str(remote)
    assert last["refs"][0]["remote_ref"] == "refs/heads/topic"
    assert last["commits"] == [head(pub)]
    assert Path(last["repo"]) == pub  # git names the work tree with `/` on Windows


def test_a_branch_is_never_rewritten(pub):
    commit(pub, "Add")
    passed(push(pub, "origin", "main"))
    git(pub, "commit", "-q", "--amend", "-m", "Changed")
    refused(push(pub, "-f", "origin", "main"), "never rewritten")


def test_main_and_a_protected_branch_are_never_deleted(repo, names, remote):
    public_repo(repo, PIECE, sets=("main=main", "protected=keep"))
    git(repo, "branch", "keep")
    passed(push(repo, "origin", "keep"))
    refused(push(repo, "origin", ":keep"), "keep is never deleted")
    refused(push(repo, "origin", ":main"), "main is never deleted")


def test_a_branch_is_deleted_only_once_merged_into_main(pub):
    git(pub, "switch", "-q", "-c", "topic")
    commit(pub, "Topic")
    passed(push(pub, "origin", "topic"))
    refused(push(pub, "origin", ":topic"), "not merged into main as last fetched",
            "if it was merged on the remote since, fetch first (git fetch origin)")
    git(pub, "switch", "-q", "main")
    git(pub, "merge", "-q", "--no-ff", "-m", "Merge topic", "topic")
    passed(push(pub, "origin", "main"))
    passed(push(pub, "origin", ":topic"))


def test_a_deletion_whose_tip_is_not_here_says_fetch_first(pub, remote, tmp_path):
    git(pub, "branch", "topic")
    passed(push(pub, "origin", "topic"))
    other = tmp_path / "proj-b"
    git(tmp_path, "clone", "-q", str(remote), str(other))
    git(other, "switch", "-q", "topic")
    commit(other, "Elsewhere")
    git(other, "push", "-q", "origin", "topic")
    refused(push(pub, "origin", ":topic"), "fetch first")


def test_a_deletion_without_a_tracking_ref_of_main_says_fetch_first(pub):
    git(pub, "branch", "topic")
    passed(push(pub, "origin", "topic"))
    git(pub, "update-ref", "-d", "refs/remotes/origin/main")
    refused(push(pub, "origin", ":topic"), "fetch first")


# -- tags and other refs --------------------------------------------------------------------

def test_a_tag_needs_free_ref_and_a_release_tag_is_never_freed(repo, names, remote):
    public_repo(repo, PIECE, sets=("main=main", "free-ref=refs/tags/docs/*",
                                   "free-ref=refs/notes/*"))
    git(repo, "tag", "plain")
    refused(push(repo, "origin", "plain"), "free-ref")
    git(repo, "tag", "docs/one")
    passed(push(repo, "origin", "docs/one"))
    commit(repo, "Add")
    git(repo, "tag", "-f", "docs/one")
    passed(push(repo, "-f", "origin", "docs/one"))
    passed(push(repo, "origin", ":refs/tags/docs/one"))
    git(repo, "tag", "proj-a-v0.1.0")
    refused(push(repo, "origin", "proj-a-v0.1.0"), "shaped like a release tag")
    # A pattern written by hand that names release tags still frees none of them.
    git(repo, "config", "--add", "moxi-repo.piece.publishing/push.free-ref", "refs/tags/*")
    refused(push(repo, "origin", "proj-a-v0.1.0"), "shaped like a release tag")
    refused(push(repo, "origin", ":refs/tags/proj-a-v0.0.9"), "never moved or deleted")


def test_another_ref_needs_free_ref(repo, names, remote):
    git(repo, "notes", "add", "-m", "a note")
    public_repo(repo, PIECE, sets=("main=main",))
    refused(push(repo, "origin", "refs/notes/commits"), "free-ref")
    git(repo, "config", "--add", "moxi-repo.piece.publishing/push.free-ref", "refs/notes/*")
    passed(push(repo, "origin", "refs/notes/commits"))


def test_a_ref_outside_the_commit_and_tag_chain_is_refused(repo, names, remote):
    public_repo(repo, PIECE, sets=("main=main", "free-ref=refs/notes/*"))
    tree = head(repo, "HEAD^{tree}")
    refused(push(repo, "origin", f"{tree}:refs/notes/tree"), "not a commit")
    git(repo, "tag", "-a", "-m", "a tree", "docs/tree", tree)
    git(repo, "config", "--add", "moxi-repo.piece.publishing/push.free-ref",
        "refs/tags/docs/*")
    refused(push(repo, "origin", "docs/tree"), "not a commit")


@pytest.mark.parametrize("count", [2, 3, 4])
def test_a_push_creating_more_than_one_tag_is_refused_naming_the_count(
        repo, names, remote, count):
    public_repo(repo, PIECE, sets=("main=main", "free-ref=refs/tags/docs/*"))
    for n in range(count):
        git(repo, "tag", f"docs/t{n}")
    done = push(repo, "origin", *[f"docs/t{n}" for n in range(count)])
    refused(done, f"the push creates {count} tags; a push creates at most one tag, so "
                  "each gets its own push event and release run: push them one at a time")
    assert git(remote, "tag", "--list").stdout == ""
    assert log_lines() == []
    # One at a time, each passes.
    for n in range(count):
        passed(push(repo, "origin", f"docs/t{n}"))


def test_one_tag_per_push_counts_tags_of_every_kind(repo, names, remote):
    public_repo(repo, PIECE, sets=("main=main", "free-ref=refs/tags/docs/*",
                                   "free-ref=refs/tags/note-*"))
    git(repo, "tag", "docs/light")
    git(repo, "tag", "-a", "-m", "annotated", "note-annotated")
    refused(push(repo, "origin", "docs/light", "note-annotated"), "creates 2 tags")


def test_one_tag_per_push_counts_only_tags_it_creates(repo, names, remote):
    public_repo(repo, PIECE, sets=("main=main", "free-ref=refs/tags/docs/*"))
    for name in ("docs/old", "docs/moved"):
        git(repo, "tag", name)
    passed(push(repo, "origin", "docs/old"))
    passed(push(repo, "origin", "docs/moved"))
    commit(repo, "Add")
    git(repo, "tag", "-f", "docs/moved")
    git(repo, "tag", "docs/new")
    # One created, one moved, one deleted, and a branch: one tag created, so it passes.
    passed(push(repo, "-f", "origin", "main", "docs/new", "docs/moved", ":refs/tags/docs/old"))
    assert sorted(git(remote, "tag", "--list").stdout.split()) == ["docs/moved", "docs/new"]


def test_a_ref_name_holding_a_private_name_is_refused(pub):
    git(pub, "branch", "fix-bobsecret")
    done = push(pub, "origin", "fix-bobsecret")
    refused(done, "refs/heads/fix-[private-name]: private-names/private-name")
    assert "bobsecret" not in done.stderr


# -- what is new to the remote --------------------------------------------------------------

def test_a_remote_with_no_tracking_refs(repo, names, remote, tmp_path):
    public_repo(repo, PIECE, sets=("main=main",))
    commit(repo, "Add")
    # A push to a bare URL asks that URL for its branches and tags.
    passed(push(repo, str(remote), "main"))
    assert log_lines()[-1]["commits"] == [head(repo)]
    empty = tmp_path / "empty.git"
    git(tmp_path, "init", "-q", "--bare", str(empty))
    commit(repo, "A name", text="bobsecret\n")
    done = push(repo, str(empty), "main")
    refused(done, "note.md:2: private-names/private-name")
    git(repo, "reset", "-q", "--hard", "HEAD~1")
    passed(push(repo, str(empty), "main"))
    assert set(log_lines()[-1]["commits"]) == set(
        git(repo, "rev-list", "HEAD").stdout.split())


def planted_on_origin(repo) -> str:
    """A made-up private name committed, then taken out, both on `origin` before any piece
    runs: the commit that holds it."""
    commit(repo, "A name", name="planted.md", text="bobsecret\n")
    planted = head(repo)
    (repo / "planted.md").write_text("clean\n", encoding="utf-8")
    git(repo, "commit", "-q", "-am", "Clean")
    git(repo, "push", "-q", "origin", "main")
    return planted


def bare(tmp_path, name):
    path = tmp_path / name
    git(tmp_path, "init", "-q", "--bare", str(path))
    return path


def tip_of(remote) -> str:
    return git(remote, "rev-parse", "-q", "--verify", "refs/heads/main",
               check=False).stdout.strip()


def test_a_remote_at_a_new_address(repo, names, remote, tmp_path):
    planted = planted_on_origin(repo)
    public_repo(repo, PIECE, sets=("main=main",))
    new = bare(tmp_path, "new.git")
    git(repo, "remote", "set-url", "origin", str(new))
    refused(push(repo, "origin", "main"),
            f"{planted[:12]} planted.md:1: private-names/private-name")
    assert tip_of(new) == ""
    # The address the push goes to lists the commits: the same push passes.
    git(repo, "remote", "set-url", "origin", str(remote))
    commit(repo, "Add")
    passed(push(repo, "origin", "main"))
    assert log_lines()[-1]["commits"] == [head(repo)]


def test_a_separate_push_address(repo, names, remote, tmp_path):
    planted = planted_on_origin(repo)
    public_repo(repo, PIECE, sets=("main=main",))
    new = bare(tmp_path, "new.git")
    git(repo, "remote", "set-url", "--push", "origin", str(new))
    refused(push(repo, "origin", "main"),
            f"{planted[:12]} planted.md:1: private-names/private-name")
    assert tip_of(new) == ""


def test_two_push_addresses_each_get_an_answer(repo, names, remote, tmp_path):
    planted = planted_on_origin(repo)
    public_repo(repo, PIECE, sets=("main=main",))
    new = bare(tmp_path, "new.git")
    git(repo, "remote", "set-url", "--add", "--push", "origin", str(remote))
    git(repo, "remote", "set-url", "--add", "--push", "origin", str(new))
    commit(repo, "Add")
    done = push(repo, "origin", "main")
    refused(done, f"{planted[:12]} planted.md:1: private-names/private-name")
    # git runs the hook once for each address: the one that lists the history takes the
    # new commit alone, and the other is refused.
    assert tip_of(remote) == head(repo) and tip_of(new) == ""
    assert log_lines()[-1]["commits"] == [head(repo)]


def in_hook(repo, url, line, monkeypatch, *, remote="origin"):
    """The piece as git's pre-push hook runs it in `repo`, pushing `line` to `url`."""
    from moxi_repo import outgoing
    from moxi_repo.api import HookContext

    from moxi_publishing import push as piece

    monkeypatch.setattr(outgoing, "_sleep", lambda s: None)
    monkeypatch.chdir(repo)
    return piece.pre_push(HookContext("pre-push", args=(remote, url),
                                      settings={"main": ["main"]},
                                      stdin=(line + "\n").encode()))


def test_no_answer_names_no_commit_or_path(repo, names, remote, tmp_path, monkeypatch):
    public_repo(repo, PIECE, sets=("main=main",))
    commit(repo, "A name", name="planted.md", text="bobsecret\n")
    gone = tmp_path / "gone.git"
    outcome = in_hook(repo, str(gone),
                      f"refs/heads/main {head(repo)} refs/heads/topic {'0' * 40}",
                      monkeypatch, remote=str(gone))
    said = "\n".join(outcome.lines)
    assert outcome.kind == "refuse"
    assert f"can't tell what {gone} already has: " in said, said
    assert f"Push again once it answers; git ls-remote {gone} shows what git says" in said
    assert head(repo)[:7] not in said and "planted.md" not in said, said
    assert not log_lines()


def test_no_answer_on_a_branch_moved_on_checks_beyond_its_old_tip(repo, names, remote,
                                                                  tmp_path, monkeypatch):
    public_repo(repo, PIECE, sets=("main=main",))
    old = head(repo)
    commit(repo, "A name", name="planted.md", text="bobsecret\n")
    planted = head(repo)
    gone = tmp_path / "gone.git"
    outcome = in_hook(repo, str(gone), f"refs/heads/main {planted} refs/heads/main {old}",
                      monkeypatch, remote=str(gone))
    said = "\n".join(outcome.lines)
    assert outcome.kind == "refuse"
    assert f"{planted[:12]} planted.md:1: private-names/private-name" in said, said
    assert f"{gone} gave no answer: " in said
    assert "so commits it may already have were checked too" in said


def older_repo(monkeypatch):
    """moxi-repo as a release without `outgoing` offers it."""
    from moxi_repo import api

    monkeypatch.delitem(api.REEXPORTS, "outgoing")
    monkeypatch.delattr(api, "outgoing", raising=False)


def test_an_older_repo_refuses_in_plain_words(repo, names, remote, monkeypatch):
    public_repo(repo, PIECE, sets=("main=main",))
    commit(repo, "Add")
    older_repo(monkeypatch)
    outcome = in_hook(repo, str(remote), f"refs/heads/main {head(repo)} refs/heads/main "
                      f"{head(repo, 'HEAD~1')}", monkeypatch)
    assert outcome.kind == "refuse"
    assert outcome.lines[0] == ("publishing's push piece needs a newer moxi-repo, one "
                                "that asks the push address what it has")
    assert outcome.lines[1].startswith("fix: ") and "disable" not in "\n".join(outcome.lines)
    assert not log_lines()


def test_push_approval_with_an_older_repo_refuses_in_plain_words(repo, names, remote,
                                                                 monkeypatch):
    from moxi_repo.api import HookContext

    from moxi_publishing import approval

    older_repo(monkeypatch)
    monkeypatch.chdir(repo)
    outcome = approval.pre_push(HookContext(
        "pre-push", args=("origin", str(remote)), settings={"branch": ["other"]},
        stdin=f"refs/heads/main {head(repo)} refs/heads/main {'0' * 40}\n".encode()))
    assert outcome.kind == "refuse"
    assert outcome.lines[0].startswith("publishing's push approval needs a newer moxi-repo")
    assert not log_lines()


def empty_commits(repo, n):
    """`n` commits on `main` that change nothing, made at once by `git fast-import`."""
    script = []
    for i in range(n):
        message = f"Step {i}\n"
        script.append(f"commit refs/heads/main\ncommitter operator <operator@example.test> "
                      f"{1700000000 + i} +0000\ndata {len(message)}\n{message}"
                      + (f"from {head(repo)}\n" if i == 0 else "") + "\n")
    subprocess.run(["git", "-C", str(repo), "fast-import", "--quiet"],
                   input="".join(script).encode(), check=True, capture_output=True)


def test_a_long_push_is_judged_in_parts(pub, remote):
    empty_commits(pub, 230)
    done = push(pub, "origin", "main")
    passed(done)
    assert "checking 230 commits for " in done.stderr, done.stderr
    assert len(log_lines()[-1]["commits"]) == 230


def with_userinfo(scheme: str, secret: str, rest: str) -> str:
    """A URL whose userinfo carries `secret`, joined from parts so this file never holds
    one whole."""
    return f"{scheme}:/" + f"/alice:{secret}@{rest}"


def on_localhost(path) -> str:
    """`localhost` and `path` as a file URL's path (`/C:/...` on Windows)."""
    return "localhost" + Path(path).as_uri()[len("file://"):]


def test_a_urls_userinfo_is_never_printed_or_logged(repo, names, remote, tmp_path,
                                                    monkeypatch):
    secret = token(13)
    public_repo(repo, PIECE, sets=("main=main",))
    commit(repo, "Add")
    # The piece asks the bare URL for its branches and tags. Git for Windows reads no file
    # URL with a host and names the URL whole in its error, which the piece relays
    # cleaned; elsewhere the remote answers.
    url = with_userinfo("file", secret, on_localhost(remote))
    shown = f"file://{on_localhost(remote)}"
    outcome = in_hook(repo, url, f"refs/heads/main {head(repo)} refs/heads/topic {'0' * 40}",
                      monkeypatch, remote=url)
    said = "\n".join(outcome.lines)
    assert secret not in said, said
    if os.name == "nt":
        assert outcome.kind == "refuse"
        assert f"can't tell what {shown} already has: " in said, said
        assert not log_lines()
        pytest.skip("Git for Windows reads no file URL with a host, so no push through one "
                    "reaches the piece: git refuses it first, in its own words")
    assert outcome.kind == "ok", said
    logged = log_lines()[-1]
    assert logged["url"] == logged["remote"] == shown
    done = push(repo, with_userinfo("file", secret, on_localhost(remote)), "main")
    passed(done)
    assert secret not in done.stderr
    logged = log_lines()[-1]
    assert logged["url"] == logged["remote"] == shown and secret not in json.dumps(logged)


def test_an_intermediate_commits_lines_are_read(pub):
    a = commit(pub, "Add a name", text="bobsecret\n")
    assert a.returncode == 0
    sha = head(pub)
    commit(pub, "Take it out", text="")
    (pub / "note.md").write_text("clean\n", encoding="utf-8")
    git(pub, "commit", "-q", "-am", "Clean")
    refused(push(pub, "origin", "main"), f"{sha[:12]} note.md:1: private-names/private-name")


def test_a_diff_attribute_hides_nothing(pub):
    (pub / ".gitattributes").write_text("*.md -diff\n", encoding="utf-8")
    git(pub, "add", ".gitattributes")
    git(pub, "commit", "-q", "-m", "Attributes")
    commit(pub, "Add", name="doc.md", text=f"key = {token(31)}\n")
    refused(push(pub, "origin", "main"), "doc.md:1: credentials/")


def test_the_allowlists_are_read_from_the_pushed_commit(pub):
    value = token(32)
    allow = "\t".join(("a.ini", "credentials/*", fingerprint(value), "2026-01-02", "why"))
    (pub / ".secrets-allow").write_text(allow + "\n", encoding="utf-8")
    commit(pub, "Add", name="a.ini", text=f"key = {value}\n")
    refused(push(pub, "origin", "main"), "a.ini:1: credentials/")
    # An allowance committed later doesn't reach back: it must be in the commit judged.
    git(pub, "add", ".secrets-allow")
    git(pub, "commit", "-q", "-m", "Allow")
    refused(push(pub, "origin", "main"), "a.ini:1: credentials/")
    git(pub, "reset", "-q", "--soft", "HEAD~2")
    git(pub, "commit", "-q", "-m", "Add with its allowance")
    passed(push(pub, "origin", "main"))


# -- merges ---------------------------------------------------------------------------------

def test_a_merge_resolution_line_committed_without_hooks_is_refused(pub):
    commit(pub, "Base", name="doc.md", text="base\n")
    git(pub, "switch", "-q", "-c", "side")
    (pub / "doc.md").write_text("side\n", encoding="utf-8")
    git(pub, "commit", "-q", "-am", "Side")
    git(pub, "switch", "-q", "main")
    (pub / "doc.md").write_text("main\n", encoding="utf-8")
    git(pub, "commit", "-q", "-am", "Main")
    git(pub, "merge", "-q", "side", check=False)
    (pub / "doc.md").write_text("side\nresolved by bobsecret\n", encoding="utf-8")
    git(pub, "add", "doc.md")
    git(pub, "commit", "-q", "--no-verify", "--no-edit")
    done = push(pub, "origin", "main")
    refused(done, f"{head(pub)[:12]} doc.md:2: private-names/private-name")
    assert f"{head(pub)[:12]} doc.md:1:" not in done.stderr


def test_a_merge_of_a_public_branch_does_not_re_read_it(pub):
    git(pub, "switch", "-q", "-c", "side")
    commit(pub, "Side", name="side.md", text="side says laterword\n")
    passed(push(pub, "origin", "side"))
    git(pub, "switch", "-q", "main")
    commit(pub, "Main", name="main.md", text="main\n")
    git(pub, "merge", "-q", "--no-ff", "-m", "Merge side", "side")
    later_names()
    # With main's record equal to the list, only what is new is scanned.
    git(pub, "config", "moxi-publishing.main.names-scanned", names_fingerprint())
    passed(push(pub, "origin", "main"))


# -- whole trees once the private names change ----------------------------------------------

def later_names(*allowed: str) -> None:
    """secrets' list with `laterword` added, and `allowed` allowed."""
    write_config("secrets", '[private_names]\nwords = ["bobsecret", "laterword"]\n'
                            f"allowed = {json.dumps(list(allowed))}\n"
                            '[author]\nname = "operator"\n'
                            'email = "operator@example.test"\n')


def names_fingerprint() -> str:
    from moxi_secrets import names_fingerprint as fingerprint_now

    return fingerprint_now()


def recorded(repo, branch: str = "main") -> str | None:
    done = git(repo, "config", "--get", f"moxi-publishing.{branch}.names-scanned",
               check=False)
    return done.stdout.strip() or None


def test_a_word_added_later_refuses_a_push_until_it_is_taken_out(pub):
    commit(pub, "Old", name="old.md", text="written by laterword\n")
    passed(push(pub, "origin", "main"))
    first = recorded(pub)
    assert first == names_fingerprint()
    later_names()
    commit(pub, "Unrelated", name="other.md", text="other\n")
    done = push(pub, "origin", "main")
    refused(done, "the private names changed since the last whole-tree scan of a branch",
            "refs/heads/main at", "old.md:1: private-names/private-name",
            "already public in earlier commits", "private_names.allowed")
    assert "laterword" not in done.stderr
    assert recorded(pub) == first
    refused(push(pub, "origin", "main"), "old.md:1: private-names/private-name")
    (pub / "old.md").write_text("written by someone\n", encoding="utf-8")
    git(pub, "commit", "-q", "-am", "Take the name out")
    passed(push(pub, "origin", "main"))
    assert recorded(pub) == names_fingerprint() != first
    assert "laterword" not in recorded(pub)


def test_a_word_allowed_lets_the_whole_tree_pass(pub):
    commit(pub, "Old", name="old.md", text="written by laterword.example\n")
    passed(push(pub, "origin", "main"))
    later_names()
    commit(pub, "Unrelated", name="other.md", text="other\n")
    refused(push(pub, "origin", "main"), "old.md:1: private-names/private-name")
    later_names("laterword.example")
    passed(push(pub, "origin", "main"))
    assert recorded(pub) == names_fingerprint()


def test_every_branch_tip_pushed_is_scanned_whole(pub):
    git(pub, "switch", "-q", "-c", "topic")
    commit(pub, "Old", name="old.md", text="written by laterword\n")
    passed(push(pub, "origin", "topic"))
    later_names()
    git(pub, "switch", "-q", "main")
    commit(pub, "Main", name="main.md", text="main\n")
    git(pub, "switch", "-q", "topic")
    commit(pub, "Topic", name="topic.md", text="topic\n")
    done = push(pub, "origin", "main", "topic")
    refused(done, "refs/heads/topic at", "old.md:1: private-names/private-name")
    assert "refs/heads/main at" not in done.stderr


def test_each_branch_keeps_its_own_record(pub):
    # main's tree holds the word; topic's doesn't. A push of topic alone scans only
    # topic, so main still owes its own scan at its next push.
    commit(pub, "Old", name="old.md", text="written by laterword\n")
    passed(push(pub, "origin", "main"))
    git(pub, "switch", "-q", "-c", "topic")
    git(pub, "rm", "-q", "old.md")
    git(pub, "commit", "-q", "-m", "Drop old")
    passed(push(pub, "origin", "topic"))
    later_names()
    commit(pub, "Topic", name="topic.md", text="topic\n")
    passed(push(pub, "origin", "topic"))
    assert recorded(pub, "topic") == names_fingerprint() != recorded(pub, "main")
    git(pub, "switch", "-q", "main")
    commit(pub, "Main", name="main.md", text="main\n")
    done = push(pub, "origin", "main")
    refused(done, "refs/heads/main at", "old.md:1: private-names/private-name")
    assert recorded(pub, "main") != names_fingerprint()


def test_a_branch_with_dots_and_slashes_keeps_its_record_whole(pub):
    from moxi_publishing import push as piece

    commit(pub, "Add")
    passed(push(pub, "origin", "main"))
    git(pub, "branch", "ci/v1.2")
    passed(push(pub, "origin", "ci/v1.2"))
    assert piece.names_scanned_key("ci/v1.2") == "moxi-publishing.ci/v1.2.names-scanned"
    assert recorded(pub, "ci/v1.2") == names_fingerprint()
    # A push that deletes the branch drops its record.
    passed(push(pub, "origin", ":ci/v1.2"))
    assert recorded(pub, "ci/v1.2") is None


def test_a_delete_or_tag_only_push_scans_no_whole_tree(repo, names, remote):
    public_repo(repo, PIECE, sets=("main=main", "free-ref=refs/tags/docs/*"))
    commit(repo, "Old", name="old.md", text="written by laterword\n")
    git(repo, "switch", "-q", "-c", "topic")
    passed(push(repo, "origin", "main", "topic"))
    later_names()
    passed(push(repo, "origin", ":topic"))
    git(repo, "tag", "docs/one")
    passed(push(repo, "origin", "docs/one"))
    assert recorded(repo) != names_fingerprint()
    refused(push(repo, "origin", "HEAD:refs/heads/again"), "old.md:1:")
    assert recorded(repo, "again") is None


def test_scan_owed_follows_the_record(pub):
    from moxi_publishing import push as piece

    assert piece.scan_owed(str(pub)) is True
    commit(pub, "Add")
    passed(push(pub, "origin", "main"))
    assert piece.scan_owed(str(pub)) is False
    later_names()
    # Owed while any branch's record differs, though another's matches.
    git(pub, "switch", "-q", "-c", "topic")
    passed(push(pub, "origin", "topic"))
    assert recorded(pub, "topic") == names_fingerprint()
    assert piece.scan_owed(str(pub)) is True
    git(pub, "switch", "-q", "main")
    commit(pub, "More", name="more.md")
    passed(push(pub, "origin", "main"))
    assert piece.scan_owed(str(pub)) is False
    write_config("secrets", "[private_names\n")
    assert piece.scan_owed(str(pub)) is None


def test_scan_owed_reads_only_the_branches_the_repo_still_holds(pub, remote):
    from moxi_publishing import push as piece

    commit(pub, "Add")
    git(pub, "branch", "gone")
    passed(push(pub, "origin", "main", "gone", "main:refs/heads/ci/main"))
    later_names()
    commit(pub, "More", name="more.md")
    passed(push(pub, "origin", "main"))
    git(remote, "branch", "-D", "gone")
    git(pub, "branch", "-D", "gone")
    # ci/main is held as origin's branch only, yet its record still counts.
    assert recorded(pub, "main") == names_fingerprint()
    assert piece.scan_owed(str(pub)) is True
    passed(push(pub, "origin", "main:refs/heads/ci/main"))
    assert recorded(pub, "ci/main") == names_fingerprint()
    # gone's record differs, but the branch went outside a push, here and on origin.
    git(pub, "fetch", "-q", "--prune", "origin")
    assert recorded(pub, "gone") is not None
    assert recorded(pub, "gone") != names_fingerprint()
    assert piece.scan_owed(str(pub)) is False


# -- messages and headers -------------------------------------------------------------------

def test_a_message_is_judged_as_at_commit(pub):
    commit(pub, f"Add\n\nsee {POINTER}\n")
    refused(push(pub, "origin", "main"), "message line 3, session-pointer")


def test_a_provenance_line_at_push_masks_a_credential(pub):
    secret = token(12)
    commit(pub, f"Add\n\nsee {POINTER} key {secret}\n", text=f"see {POINTER} {secret}\n")
    done = push(pub, "origin", "main")
    refused(done, f"message line 3, session-pointer: see {POINTER} key [github-pat]",
            f"note.md:1: session-pointer: see {POINTER} [github-pat]")
    assert secret not in done.stderr


def test_commit_rules_are_applied_at_push(repo, names, remote):
    public_repo(repo, PIECE, "repo/commit-rules",
                sets=("main=main", "refused-trailer=Round",
                      "tag-pattern=" + r"\[[A-Z][0-9]+\]"))
    commit(repo, "Add\n\nBody.\n\nRound: proj-a/one\n", flags=("--no-verify",))
    refused(push(repo, "origin", "main"), "Round")
    git(repo, "reset", "-q", "--hard", "HEAD~1")
    commit(repo, f"Fix {TAG}\n", flags=("--no-verify",))
    refused(push(repo, "origin", "main"), TAG)
    git(repo, "reset", "-q", "--hard", "HEAD~1")
    # -m keeps a comment-prefixed line, so it is the commit's own and is judged.
    git(repo, "commit", "-q", "--allow-empty", "-m", "Fix it", "-m", f"# per {TAG}")
    refused(push(repo, "origin", "main"), TAG)


def test_commit_rules_reach_the_trailers_at_push_as_the_repo_sets(repo, names, remote):
    public_repo(repo, PIECE, "repo/commit-rules",
                sets=("main=main", "tag-pattern=" + r"\[[A-Z][0-9]+\]"))
    commit(repo, f"Add\n\nBody.\n\nNote: see {TAG}\n", flags=("--no-verify",))
    passed(push(repo, "origin", "main"))
    git(repo, "config", "moxi-repo.piece.repo/commit-rules.tag-check-trailers", "true")
    commit(repo, f"Add more\n\nBody.\n\nNote: also {TAG}\n", flags=("--no-verify",))
    refused(push(repo, "origin", "main"), TAG)


@pytest.mark.parametrize("setting, key", [("drop-trailer", "Claude-Session"),
                                          ("pass-trailer", "Commit-Check")])
def test_a_leftover_key_in_the_repos_own_commit_is_refused(repo, names, remote, setting,
                                                           key):
    public_repo(repo, PIECE, sets=("main=main",))
    git(repo, "config", f"moxi-repo.piece.publishing/message.{setting}", key)
    commit(repo, f"Add\n\nBody.\n\n{key}: abc\n", flags=("--no-verify",))
    refused(push(repo, "origin", "main"), f"{key} is still there")


def test_a_foreign_commits_leftover_key_passes_but_its_text_is_still_read(repo, names,
                                                                         remote):
    public_repo(repo, PIECE, sets=("main=main",))
    git(repo, "config", "moxi-repo.piece.publishing/message.drop-trailer", "Co-authored-by")
    alice = {"GIT_COMMITTER_NAME": "alice", "GIT_COMMITTER_EMAIL": "alice@example.test",
             "GIT_AUTHOR_NAME": "alice", "GIT_AUTHOR_EMAIL": "alice@example.test"}
    commit(repo, "Add\n\nBody.\n\nCo-authored-by: carol <carol@example.test>\n", env=alice)
    passed(push(repo, "origin", "main"))
    commit(repo, "Add\n\nBody.\n\nCo-authored-by: bobsecret <carol@example.test>\n",
           env=alice)
    refused(push(repo, "origin", "main"), "private-names/private-name")


def test_ownership_is_read_from_the_committer_not_the_author(repo, names, remote):
    public_repo(repo, PIECE, sets=("main=main",))
    git(repo, "config", "moxi-repo.piece.publishing/message.drop-trailer", "Co-authored-by")
    alice = {"GIT_COMMITTER_NAME": "alice", "GIT_COMMITTER_EMAIL": "alice@example.test",
             "GIT_AUTHOR_NAME": "alice", "GIT_AUTHOR_EMAIL": "alice@example.test"}
    git(repo, "switch", "-q", "-c", "topic")
    commit(repo, "Add\n\nBody.\n\nCo-authored-by: carol <carol@example.test>\n", env=alice)
    git(repo, "switch", "-q", "main")
    # A cherry-pick keeps alice as the author and makes the repo's identity the committer.
    git(repo, "cherry-pick", "topic")
    assert git(repo, "log", "-1", "--format=%ae %ce").stdout.split() == [
        "alice@example.test", "operator@example.test"]
    refused(push(repo, "origin", "main"), "Co-authored-by is still there")
    # The other way round: the repo's identity authored it, alice committed it.
    git(repo, "reset", "-q", "--hard", "HEAD~1")
    commit(repo, "Add\n\nBody.\n\nCo-authored-by: carol <carol@example.test>\n",
           env={"GIT_COMMITTER_NAME": "alice", "GIT_COMMITTER_EMAIL": "alice@example.test"})
    passed(push(repo, "origin", "main"))


@pytest.mark.parametrize("env, header", [
    ({"GIT_AUTHOR_NAME": "bobsecret"}, "author header"),
    ({"GIT_COMMITTER_EMAIL": "bob@private.example.test"}, "committer header"),
])
def test_author_and_committer_headers_are_read(pub, env, header):
    commit(pub, "Add", env=env)
    done = push(pub, "origin", "main")
    refused(done, f"{header}: private-names/")
    assert "bobsecret" not in done.stderr and "bob@private" not in done.stderr


def test_the_repos_own_author_email_is_not_a_hit(pub):
    commit(pub, "Add", env={"GIT_AUTHOR_EMAIL": "operator@example.test"})
    passed(push(pub, "origin", "main"))


SCISSORS = "# " + "-" * 24 + " >8 " + "-" * 24


def test_text_below_a_scissors_line_is_read_at_push(repo, names, remote):
    public_repo(repo, PIECE, sets=("main=main", "free-ref=refs/tags/docs/*"))
    # Only an edited message is cut there; -F, -m and a verbatim tag keep every line.
    commit(repo, f"Add\n\n{SCISSORS}\nnamed for bobsecret\nkey {token(3)}\n")
    refused(push(repo, "origin", "main"), "message line 4, private-names/",
            "message line 5, credentials/")
    git(repo, "reset", "-q", "--hard", "HEAD~1")
    git(repo, "commit", "-q", "--allow-empty", "-m", "Add", "-m", SCISSORS,
        "-m", f"named for bobsecret, key {token(3)}")
    refused(push(repo, "origin", "main"), "message line 5, private-names/",
            "message line 5, credentials/")
    git(repo, "reset", "-q", "--hard", "HEAD~1")
    git(repo, "tag", "-a", "--cleanup=verbatim", "-m", f"Docs\n{SCISSORS}\nkey {token(3)}",
        "docs/a")
    refused(push(repo, "origin", "docs/a"), "tag refs/tags/docs/a message line 3, credentials/")


def test_tag_objects_are_read_down_the_chain(repo, names, remote):
    public_repo(repo, PIECE, sets=("main=main", "free-ref=refs/tags/docs/*"))
    git(repo, "tag", "-a", "-m", "fine", "docs/a")
    passed(push(repo, "origin", "docs/a"))
    git(repo, "tag", "-a", "-m", "named for bobsecret", "docs/inner")
    git(repo, "tag", "-a", "-m", "outer", "docs/outer", "docs/inner")
    git(repo, "tag", "-d", "docs/inner")
    refused(push(repo, "origin", "docs/outer"), "tag refs/tags/docs/outer message line 1")
    git(repo, "tag", "-a", "-m", "fine", "docs/b", env={"GIT_COMMITTER_NAME": "bobsecret"})
    refused(push(repo, "origin", "docs/b"), "tagger header: private-names/")


@pytest.mark.skipif(shutil.which("ssh-keygen") is None,
                    reason="a signed tag here is signed with an ssh key")
def test_a_merged_signed_tags_header_is_read(pub, tmp_path):
    key = tmp_path / "signing-key"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "operator",
                    "-f", str(key)], check=True, capture_output=True, timeout=60)
    git(pub, "config", "gpg.format", "ssh")
    git(pub, "config", "user.signingKey", str(key))
    git(pub, "switch", "-q", "-c", "side")
    commit(pub, "Side", name="side.md")
    git(pub, "tag", "-s", "-m", "release by bobsecret", "docs/side")
    git(pub, "switch", "-q", "main")
    commit(pub, "Main", name="main.md")
    done = git(pub, "merge", "-q", "--no-ff", "-m", "Merge", "docs/side", check=False)
    assert done.returncode == 0, done.stderr
    assert "\nmergetag " in git(pub, "cat-file", "commit", "HEAD").stdout
    refused(push(pub, "origin", "main"), "mergetag message line 1")


# -- the log --------------------------------------------------------------------------------

def test_a_log_that_cannot_be_written_refuses(pub):
    from moxi_publishing import push as piece

    path = piece.log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.mkdir()
    commit(pub, "Add")
    refused(push(pub, "origin", "main"), "push log can't be written")


def test_the_piece_without_the_flag_refuses(pub):
    git(pub, "config", "--unset", "moxi-publishing.public")
    refused(push(pub, "origin", "main"), "isn't marked public")


# -- what the push and the history scan read ------------------------------------------------

def test_the_history_scan_reads_headers_and_messages_and_no_patch(repo, names):
    from moxi_publishing import push as piece
    from moxi_publishing import tags

    base = head(repo)
    commit(repo, f"Add\n\nsee {POINTER}\n", env={"GIT_AUTHOR_NAME": "bobsecret"})
    run, calls = tags.repo_git(str(repo)), []

    def recording(*args, stdin_data=None, timeout_s=None):
        calls.append(args)
        return run(*args, stdin_data=stdin_data, timeout_s=timeout_s)

    reasons = piece.judge_history(recording, "HEAD", base)
    short = head(repo)[:12]
    assert reasons == [f"{short} author header: private-names/private-name",
                       f"{short} message line 3, session-pointer: see {POINTER}"]
    assert ("rev-list", f"{base}..HEAD", "--") in calls
    assert not any("-p" in call or call[0] in ("diff", "diff-tree") for call in calls)
