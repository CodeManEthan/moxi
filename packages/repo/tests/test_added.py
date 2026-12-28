"""Repo's policy-free reader of what commits and the index add."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from dataclasses import replace
from types import SimpleNamespace

import pytest

from moxi_dev.testing import need_symlinks
from moxi_repo import added, push_scan


def raw_git(
    cwd: Path, *args: str, stdin_data=None, binary: bool = True, check: bool = False
) -> subprocess.CompletedProcess:
    """Run git with bytes on stdout, in the shape ``read_added`` accepts."""
    del binary
    data = stdin_data.encode("utf-8") if isinstance(stdin_data, str) else stdin_data
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        input=data,
        capture_output=True,
        timeout=60,
        env=os.environ,
    )
    if check and done.returncode:
        raise AssertionError(done.stderr.decode("utf-8", "replace"))
    return done


def reader(repo: Path, commands: list[tuple[str, ...]] | None = None, limits=None):
    def run(*args: str, stdin_data=None, binary: bool = True, **more):
        if commands is not None:
            commands.append(args)
        if limits is not None:
            limits.append(more)
        return raw_git(repo, *args, stdin_data=stdin_data, binary=binary)

    return run


def oid(repo: Path, name: str = "HEAD") -> str:
    return raw_git(repo, "rev-parse", name, check=True).stdout.decode("ascii").strip()


def commit(repo: Path, message: str, changes: dict[str, bytes | None]) -> str:
    for name, data in changes.items():
        path = repo / name
        if data is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    raw_git(repo, "add", "-A", check=True)
    raw_git(repo, "commit", "-q", "-m", message, check=True)
    return oid(repo)


def branch(repo: Path, name: str, start: str) -> None:
    raw_git(repo, "switch", "-q", "-C", name, start, check=True)


def object_commit(repo: Path, headers: list[bytes], message: bytes) -> str:
    body = b"\n".join(headers) + b"\n\n" + message
    return (
        raw_git(
            repo,
            "hash-object",
            "-t",
            "commit",
            "-w",
            "--stdin",
            stdin_data=body,
            check=True,
        )
        .stdout.decode("ascii")
        .strip()
    )


def git_identity(
    repo: Path, commit_id: str, form: str = "%an <%ae>", to: str = "UTF-8"
) -> str:
    """One identity as ``git log`` prints it, less the newline Git adds unconverted."""
    shown = raw_git(
        repo, "log", "-1", f"--encoding={to}", f"--format={form}", commit_id, check=True
    ).stdout
    assert shown.endswith(b"\n")
    return shown[:-1].decode("utf-8", "surrogateescape")


def publishing_headers(raw: bytes) -> tuple[list[tuple[str, str]], str]:
    """Publishing's existing commit-object split, kept here as an equivalence proof."""
    text = raw.decode("utf-8", "surrogateescape")
    head, _, message = text.partition("\n\n")
    headers: list[tuple[str, str]] = []
    for line in head.split("\n"):
        if line.startswith(" ") and headers:
            name, value = headers[-1]
            headers[-1] = (name, value + "\n" + line[1:])
        elif line:
            name, _, value = line.partition(" ")
            headers.append((name, value))
    return headers, message


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A small real repo whose identity and branch do not depend on the machine."""
    path = tmp_path / "work"
    raw_git(tmp_path, "init", "-q", "-b", "main", str(path), check=True)
    raw_git(path, "config", "user.name", "operator", check=True)
    raw_git(path, "config", "user.email", "operator@example.test", check=True)
    (path / "README.md").write_bytes(b"hello\n")
    raw_git(path, "add", "README.md", check=True)
    raw_git(path, "commit", "-q", "-m", "start", check=True)
    return path


# -- patch parsing -------------------------------------------------------------------------


def test_the_patch_parser_keeps_quoted_paths_non_utf8_and_header_shaped_lines():
    patch = (
        b"diff --git a/x y.md b/x y.md\nnew file mode 100644\n"
        b"@@ -0,0 +2,2 @@\n+diff --git a/no b/no\n+@@ -9 +9 @@\n"
        b'diff --git "a/caf\\303\\251.md" "b/caf\\303\\251.md"\n'
        b"@@ -1 +1 @@\n-old\n+new\n"
        b'diff --git "a/bad\\377.md" "b/bad\\377.md"\n'
        b"@@ -0,0 +1 @@\n+raw\n"
    )
    files = added.parse_patch(patch)
    assert [(file.path, file.new, file.lines) for file in files] == [
        ("x y.md", True, [(2, "diff --git a/no b/no"), (3, "@@ -9 +9 @@")]),
        ("café.md", False, [(1, "new")]),
        ("bad\udcff.md", False, [(1, "raw")]),
    ]


def test_the_patch_parser_numbers_the_new_side_and_refuses_two_paths():
    patch = (
        b"diff --git a/f b/f\nindex 1..2 100644\n--- a/f\n+++ b/f\n"
        b"@@ -2 +2,2 @@\n-old\n+new one\n+new two\n"
        b"@@ -9,0 +11 @@\n+late\n"
    )
    [file] = added.parse_patch(patch)
    assert file.lines == [(2, "new one"), (3, "new two"), (11, "late")]
    with pytest.raises(added.ReadError, match="two different paths"):
        added.parse_patch(b"diff --git a/x b/y\n")


# -- commits and parts ---------------------------------------------------------------------


def test_roots_and_ordinary_commits_keep_revision_order_and_select_reads(repo):
    root = oid(repo)
    second = commit(repo, "second\n\nbody", {"a.md": b"one\ntwo\n"})
    third = commit(repo, "third", {"a.md": b"one\nthree\n", "empty": b""})
    commands: list[tuple[str, ...]] = []
    batches = added.read_added(
        reader(repo, commands),
        revisions=("--reverse", "HEAD"),
        want=("headers", "message", "lines", "paths"),
    )
    assert [batch.commit for batch in batches] == [root, second, third]
    assert batches[0].lines == (("README.md", 1, "hello"),)
    assert batches[1].message == "second\n\nbody\n"
    assert batches[1].lines == (("a.md", 1, "one"), ("a.md", 2, "two"))
    # A new path is numbered among the new files alone, not the changed a.md before it.
    assert batches[2].paths == ((1, "empty"),)
    assert all(batch.files == () for batch in batches)
    assert any(command[1] == "rev-list" for command in commands)
    assert not any("diff-tree" in command for command in commands)


def test_want_headers_runs_no_patch_and_want_files_runs_no_patch(repo):
    commit_id = commit(repo, "message", {"note.md": b"one\n"})
    header_commands: list[tuple[str, ...]] = []
    [headers] = added.read_added(
        reader(repo, header_commands), commits=(commit_id,), want=("headers",)
    )
    assert dict(headers.headers)["author"].startswith("operator <")
    assert headers.message == "" and headers.lines == () and headers.files == ()
    assert any("cat-file" in command for command in header_commands)
    assert not any(
        command[1] in ("diff", "diff-tree") or "-p" in command
        for command in header_commands
    )

    file_commands: list[tuple[str, ...]] = []
    [files] = added.read_added(
        reader(repo, file_commands), commits=(commit_id,), want=("files",)
    )
    assert [path for path, _ in files.files] == ["note.md"]
    assert not any(command[1] in ("log", "diff") for command in file_commands)
    assert sum(command[1] == "diff-tree" for command in file_commands) == 1
    assert "--stdin" in next(
        command for command in file_commands if "diff-tree" in command
    )

    path_commands: list[tuple[str, ...]] = []
    [paths] = added.read_added(
        reader(repo, path_commands), commits=(commit_id,), want=("paths",)
    )
    assert paths.paths == ((1, "note.md"),)
    assert any("--raw" in command for command in path_commands)
    assert not any("-p" in command or "--text" in command for command in path_commands)


def test_removed_lines_typechanges_empty_files_and_renames_are_not_hidden(repo):
    need_symlinks()
    first = commit(
        repo,
        "files",
        {
            "old.md": b"one\ntwo\n",
            "remove.md": b"one\ntwo\n",
            "type": b"target\n",
        },
    )
    del first
    raw_git(repo, "mv", "old.md", "renamed.md", check=True)
    (repo / "remove.md").write_bytes(b"one\n")
    (repo / "type").unlink()
    (repo / "type").symlink_to("target")
    (repo / "empty.md").write_bytes(b"")
    raw_git(repo, "add", "-A", check=True)
    raw_git(repo, "commit", "-q", "-m", "shape", check=True)
    [batch] = added.read_added(
        reader(repo), commits=(oid(repo),), want=("lines", "paths", "files")
    )
    assert ("renamed.md", 1, "one") in batch.lines
    assert ("renamed.md", 2, "two") in batch.lines
    assert batch.paths == ((1, "empty.md"), (2, "renamed.md"), (3, "type"))
    [metadata] = added.read_added(
        reader(repo), commits=(oid(repo),), want=("paths",)
    )
    assert metadata.paths == batch.paths
    paths = [path for path, _ in batch.files]
    assert "remove.md" in paths and "type" in paths and "renamed.md" in paths
    assert not any(path == "remove.md" for path, _, _ in batch.lines)


def test_binary_content_ignores_textconv_and_external_diff(repo):
    (repo / ".gitattributes").write_text("*.bin diff=show\n", encoding="utf-8")
    raw_git(repo, "config", "diff.show.textconv", "printf converted", check=True)
    raw_git(repo, "config", "diff.show.command", "printf external", check=True)
    (repo / "raw.bin").write_bytes(b"before\x00after\n")
    raw_git(repo, "add", ".gitattributes", "raw.bin", check=True)
    raw_git(repo, "commit", "-q", "-m", "binary", check=True)
    [batch] = added.read_added(reader(repo), commits=(oid(repo),), want=("lines",))
    assert batch.lines == (
        (".gitattributes", 1, "*.bin diff=show"),
        ("raw.bin", 1, "before\x00after"),
    )


@pytest.mark.skipif(
    os.name == "nt", reason="Windows paths cannot hold undecodable bytes"
)
def test_a_non_utf8_git_path_keeps_its_bytes(repo):
    # The commit is made through git's index, with no file of that name on disk: some
    # file systems (APFS) refuse the name, but a clone there can still hold it.
    path = os.fsdecode(b"raw-\xff.md")
    blob = raw_git(repo, "hash-object", "-w", "--stdin", stdin_data=b"line\n", check=True)
    cacheinfo = f"100644,{blob.stdout.decode().strip()},{path}"
    raw_git(repo, "update-index", "--add", "--cacheinfo", cacheinfo, check=True)
    raw_git(repo, "commit", "-q", "-m", "raw path", check=True)
    [batch] = added.read_added(
        reader(repo), commits=(oid(repo),), want=("lines", "paths", "files")
    )
    assert batch.lines == ((path, 1, "line"),)
    assert batch.paths == ((1, path),)
    assert [name for name, _ in batch.files] == [path]


def test_replacement_refs_never_replace_what_a_push_sends(repo):
    original = commit(repo, "original", {"value.txt": b"original\n"})
    branch(repo, "stand-in", f"{original}^")
    replacement = commit(repo, "replacement", {"value.txt": b"replacement\n"})
    raw_git(repo, "replace", original, replacement, check=True)
    [batch] = added.read_added(
        reader(repo), commits=(original,), want=("message", "lines")
    )
    assert batch.message == "original\n"
    assert batch.lines == (("value.txt", 1, "original"),)


# -- merges -------------------------------------------------------------------------------


def test_a_merge_keeps_only_its_own_lines_and_new_paths_with_numbering_gaps(repo):
    base = oid(repo)
    branch(repo, "side", base)
    side = commit(repo, "side", {"a-side.md": b"from side\n", "conflict.md": b"side\n"})
    branch(repo, "main", base)
    commit(repo, "main", {"conflict.md": b"main\n"})
    done = raw_git(repo, "merge", "--no-ff", "--no-commit", side)
    assert done.returncode != 0
    (repo / "conflict.md").write_bytes(b"resolved\n")
    (repo / "z-merge.md").write_bytes(b"merge only\n")
    raw_git(repo, "add", "-A", check=True)
    raw_git(repo, "commit", "-q", "-m", "merge", check=True)
    merge = oid(repo)
    [batch] = added.read_added(
        reader(repo), commits=(merge,), want=("lines", "paths", "files")
    )
    assert batch.lines == (
        ("conflict.md", 1, "resolved"),
        ("z-merge.md", 1, "merge only"),
    )
    # a-side.md is the first new file in the first-parent patch but already exists in the
    # other parent; conflict.md changes between them and is not counted.
    assert batch.paths == ((2, "z-merge.md"),)
    show = ("show", "--diff-merges=first-parent", "--no-renames", "--diff-filter=A")
    listed = raw_git(repo, *show, "--name-only", "--format=", merge, check=True).stdout
    assert listed.decode().split() == ["a-side.md", "z-merge.md"]
    [metadata] = added.read_added(
        reader(repo), commits=(merge,), want=("paths",)
    )
    assert metadata.paths == batch.paths
    assert sum(path == "z-merge.md" for path, _ in batch.files) == 2


def test_paths_without_lines_keep_full_blob_ids_and_whole_repo_paths(repo):
    base = oid(repo)
    (repo / "sub").mkdir()
    (repo / "sub" / "x").write_bytes(b"x\n")
    commit(repo, "sub", {})
    plain = commit(repo, "plain", {"b-new": b"b\n", "sub/new": b"n\n", "z-new": b"z\n"})
    branch(repo, "side", base)
    side = commit(repo, "side", {"s-side": b"s\n"})
    branch(repo, "main", plain)
    raw_git(repo, "merge", "-q", "--no-ff", side, "-m", "merge", check=True)
    merge = oid(repo)
    (repo / "order").write_bytes(b"z-new\n*\n")
    raw_git(repo, "config", "diff.relative", "true", check=True)
    raw_git(repo, "config", "diff.orderFile", str(repo / "order"), check=True)
    for cwd in (repo, repo / "sub"):
        whole = added.read_added(
            reader(cwd), commits=(plain, merge), want=("lines", "paths", "files")
        )
        names = added.read_added(
            reader(cwd), commits=(plain, merge), want=("paths", "files")
        )
        assert [batch.paths for batch in names] == [batch.paths for batch in whole]
        assert [batch.files for batch in names] == [batch.files for batch in whole]
    assert names[0].paths == ((1, "z-new"), (2, "b-new"), (3, "sub/new"))
    assert sorted(path for path, _ in names[1].files) == [
        "b-new",
        "s-side",
        "sub/new",
        "sub/x",
        "z-new",
    ]
    full = len(oid(repo))
    assert {len(blob) for batch in names for _, blob in batch.files} == {full}


def test_names_alone_read_every_first_parent_diff_in_one_log(repo):
    commits = [oid(repo)]
    for n in range(4):
        commits.append(
            commit(repo, f"c{n}", {f"n{n}.md": b"new\n", "README.md": b"%d\n" % n})
        )
    raw_git(repo, "commit", "-q", "--allow-empty", "-m", "empty", check=True)
    commits.append(oid(repo))
    # A name holding a newline and starting with a colon, made without the work tree.
    blob = (
        raw_git(repo, "hash-object", "-w", "--stdin", stdin_data=b"odd\n", check=True)
        .stdout.decode("ascii")
        .strip()
    )
    listing = raw_git(repo, "ls-tree", "-z", "HEAD", check=True).stdout
    listing += b"100644 blob " + blob.encode("ascii") + b"\t:odd\nname\0"
    tree = raw_git(repo, "mktree", "-z", stdin_data=listing, check=True).stdout
    tree_id = tree.decode("ascii").strip()
    odd = (
        raw_git(repo, "commit-tree", tree_id, "-p", "HEAD", "-m", "odd", check=True)
        .stdout.decode("ascii")
        .strip()
    )
    raw_git(repo, "update-ref", "HEAD", odd, check=True)
    commits.append(odd)
    branch(repo, "side", commits[1])
    side = commit(repo, "side", {"s-side.md": b"s\n"})
    # The merge is made without the work tree too: no Windows checkout holds the name.
    merged = raw_git(repo, "merge-tree", "--write-tree", odd, side, check=True).stdout
    merged_tree = merged.decode("ascii").split()[0]
    parents = ("-p", odd, "-p", side)
    made = raw_git(repo, "commit-tree", merged_tree, *parents, "-m", "merge", check=True)
    merge = made.stdout.decode("ascii").strip()
    raw_git(repo, "update-ref", "refs/heads/main", merge, check=True)
    commits.append(merge)

    commands: list[tuple[str, ...]] = []
    names = added.read_added(reader(repo, commands), commits=commits, want=("paths",))
    whole = added.read_added(reader(repo), commits=commits, want=("lines", "paths"))
    assert [batch.paths for batch in names] == [batch.paths for batch in whole]
    assert names[2].paths == ((1, "n1.md"),)
    assert names[5].paths == ()
    assert names[6].paths == ((1, ":odd\nname"),)
    assert names[7].paths == ()
    # One log read for every first parent, and one diff for the merge's second parent.
    raw_reads = [command for command in commands if "--raw" in command]
    assert [command[1] for command in raw_reads] == ["log", "diff"]
    assert "--stdin" in raw_reads[0]


def test_root_and_index_paths_without_lines_follow_the_patch_order(tmp_path):
    work = tmp_path / "work"
    raw_git(tmp_path, "init", "-q", "-b", "main", str(work), check=True)
    raw_git(work, "config", "user.name", "operator", check=True)
    raw_git(work, "config", "user.email", "operator@example.test", check=True)
    (work / ".git" / "order").write_bytes(b"z*\n*\n")
    raw_git(work, "config", "diff.orderFile", str(work / ".git" / "order"), check=True)
    root = commit(work, "root", {"a": b"a\n", "z": b"z\n"})
    (work / "b").write_bytes(b"b\n")
    (work / "zz").write_bytes(b"zz\n")
    raw_git(work, "add", "b", "zz", check=True)
    [root_patch] = added.read_added(
        reader(work), commits=(root,), want=("lines", "paths")
    )
    [root_names] = added.read_added(reader(work), commits=(root,), want=("paths",))
    assert root_names.paths == root_patch.paths == ((1, "z"), (2, "a"))
    [index_patch] = added.read_added(reader(work), index=True, want=("lines", "paths"))
    [index_names] = added.read_added(reader(work), index=True, want=("paths",))
    assert index_names.paths == index_patch.paths == ((1, "zz"), (2, "b"))


def test_an_octopus_is_compared_with_every_parent(repo):
    base = oid(repo)
    branch(repo, "one", base)
    commit(repo, "one", {"one.md": b"one\n"})
    branch(repo, "two", base)
    commit(repo, "two", {"two.md": b"two\n"})
    branch(repo, "main", base)
    raw_git(repo, "merge", "-q", "--no-ff", "one", "two", "-m", "octopus", check=True)
    merge = oid(repo)
    parents = (
        raw_git(repo, "show", "-s", "--format=%P", merge, check=True)
        .stdout.decode()
        .split()
    )
    assert len(parents) == 3
    [batch] = added.read_added(
        reader(repo), commits=(merge,), want=("lines", "paths", "files")
    )
    assert batch.lines == () and batch.paths == ()
    assert {path for path, _ in batch.files} == {"one.md", "two.md"}


# -- pre-push and index sources ------------------------------------------------------------


def test_ref_updates_union_several_tips_and_skip_a_delete(repo):
    base = oid(repo)
    first = commit(repo, "first", {"first.md": b"first\n"})
    second = commit(repo, "second", {"second.md": b"second\n"})
    branch(repo, "side", base)
    side = commit(repo, "side", {"side.md": b"side\n"})
    zero = "0" * 40
    updates = (
        SimpleNamespace(local_sha=second, remote_sha=first),
        SimpleNamespace(local_sha=side, remote_sha=zero),
        SimpleNamespace(local_sha=zero, remote_sha=second),
    )
    batches = added.read_added(
        reader(repo), remote="", updates=updates, want=("message",)
    )
    # The deleted ref's old tip was given too: what it reaches is there.
    assert sorted(batch.commit for batch in batches) == sorted([side])


def test_updates_without_a_configured_remote_ask_nothing(repo, tmp_path):
    base = oid(repo)
    raw_git(repo, "update-ref", "refs/remotes/origin/main", base, check=True)
    first = commit(repo, "first", {"first.md": b"first\n"})
    raw_git(repo, "commit", "-q", "--allow-empty", "-m", "empty", check=True)
    empty = oid(repo)
    unknown = "1" * 40
    updates = (SimpleNamespace(local_sha=empty, remote_sha=unknown),)
    # origin is no configured remote and no url is given: nothing is asked.
    commands: list = []
    batches = added.read_added(
        reader(repo, commands), remote="origin", updates=updates, want=("message",)
    )
    assert sorted(batch.commit for batch in batches) == sorted([empty, first, base])
    assert not any("ls-remote" in args for args in commands)

    known = (SimpleNamespace(local_sha=empty, remote_sha=first),)
    [batch] = added.read_added(
        reader(repo), remote="origin", updates=known, want=("message",)
    )
    assert batch.commit == empty and batch.message == "empty\n"


def test_url_asks_that_address_alone_with_a_limit(repo, tmp_path):
    listed = tmp_path / "listed.git"
    raw_git(tmp_path, "init", "-q", "--bare", str(listed), check=True)
    raw_git(repo, "push", "-q", str(listed), "main", check=True)
    raw_git(repo, "remote", "add", "origin", str(tmp_path / "empty.git"), check=True)
    tip = commit(repo, "more", {"more.md": b"more\n"})
    updates = (SimpleNamespace(local_sha=tip, remote_sha="0" * 40),)
    commands: list = []
    limits: list = []
    [batch] = added.read_added(
        reader(repo, commands, limits), remote="origin", updates=updates,
        url=str(listed), want=("message",),
    )
    assert batch.commit == tip
    asked = [i for i, args in enumerate(commands)
             if "ls-remote" in args and "--get-url" not in args]
    assert [commands[i][-1] for i in asked] == [str(listed)]
    assert all("timeout_s" in limits[i] for i in asked)
    with pytest.raises(ValueError, match="url is only for the updates source"):
        added.read_added(reader(repo), commits=(tip,), url=str(listed))


def test_without_url_the_callable_gets_no_limit(repo, tmp_path):
    listed = tmp_path / "listed.git"
    raw_git(tmp_path, "init", "-q", "--bare", str(listed), check=True)
    raw_git(repo, "remote", "add", "origin", str(listed), check=True)
    tip = oid(repo)
    limits: list = []
    batches = added.read_added(
        reader(repo, limits=limits), remote="origin",
        updates=(SimpleNamespace(local_sha=tip, remote_sha="0" * 40),), want=(),
    )
    assert [batch.commit for batch in batches] == [tip]
    assert limits and all(more == {} for more in limits)


def test_an_unborn_index_and_literal_path_filter_return_lines_paths_and_files(tmp_path):
    repo = tmp_path / "unborn"
    raw_git(tmp_path, "init", "-q", str(repo), check=True)
    (repo / "pick[1].md").write_bytes(b"picked\n")
    (repo / "pick1.md").write_bytes(b"other\n")
    raw_git(repo, "add", "-A", check=True)
    [batch] = added.read_added(
        reader(repo),
        index=True,
        paths=("pick[1].md",),
        want=("lines", "paths", "files"),
    )
    assert batch.commit is None
    assert batch.lines == (("pick[1].md", 1, "picked"),)
    assert batch.paths == ((1, "pick[1].md"),)
    assert [path for path, _ in batch.files] == ["pick[1].md"]


def test_a_gitlink_is_no_file_in_a_commit_or_the_index(repo):
    # A submodule's commit this repo doesn't hold, as a superproject usually doesn't.
    absent = "1234567890abcdef1234567890abcdef12345678"
    raw_git(
        repo, "update-index", "--add", "--cacheinfo", f"160000,{absent},sub", check=True
    )
    (repo / "plain.md").write_bytes(b"plain\n")
    raw_git(repo, "add", "plain.md", check=True)
    [staged] = added.read_added(reader(repo), index=True, want=("files", "paths"))
    assert [path for path, _ in staged.files] == ["plain.md"]
    raw_git(repo, "commit", "-q", "-m", "sub", check=True)
    [batch] = added.read_added(
        reader(repo), commits=[oid(repo)], want=("files", "paths")
    )
    assert [path for path, _ in batch.files] == ["plain.md"]
    assert [path for _, path in batch.paths] == ["plain.md", "sub"]


def test_an_index_with_a_further_base_keeps_only_lines_added_against_both(repo):
    base = oid(repo)
    branch(repo, "side", base)
    side = commit(repo, "side", {"side.md": b"side\n"})
    branch(repo, "main", base)
    commit(repo, "main", {"main.md": b"main\n"})
    raw_git(repo, "merge", "--no-ff", "--no-commit", side, check=True)
    (repo / "own.md").write_bytes(b"own\n")
    raw_git(repo, "add", "own.md", check=True)
    [batch] = added.read_added(
        reader(repo), index=True, bases=(side,), want=("lines", "paths")
    )
    assert batch.lines == (("own.md", 1, "own"),)
    assert batch.paths == ((1, "own.md"),)


# -- commit objects, encodings and failures ------------------------------------------------


def test_headers_match_commit_object_order_and_message_round_trips(repo):
    tree = oid(repo, "HEAD^{tree}")
    parent = oid(repo)
    headers = [
        f"tree {tree}".encode(),
        f"parent {parent}".encode(),
        "author André <andre@example.test> 1700000000 +0000".encode("latin-1"),
        "committer André <andre@example.test> 1700000000 +0000".encode("latin-1"),
        b"gpgsig -----BEGIN PGP SIGNATURE-----",
        b" pretend-signature",
        b" -----END PGP SIGNATURE-----",
        b"mergetag object 1111111111111111111111111111111111111111",
        b" type commit",
        b"mergetag object 2222222222222222222222222222222222222222",
        b" type commit",
        b"encoding ISO-8859-1",
    ]
    commit_id = object_commit(repo, headers, "café\r\ntrailing\r\n".encode("latin-1"))
    [batch] = added.read_added(
        reader(repo), commits=(commit_id,), want=("headers", "message")
    )
    raw = raw_git(repo, "cat-file", "commit", commit_id, check=True).stdout
    expected_headers, expected_message = publishing_headers(raw)
    expected_headers = [
        pair for pair in expected_headers if pair[0] not in ("tree", "parent")
    ]
    assert batch.headers == tuple(expected_headers)
    assert batch.message == expected_message
    names = [name for name, _ in batch.headers]
    assert names == [
        "author",
        "committer",
        "gpgsig",
        "mergetag",
        "mergetag",
        "encoding",
    ]
    values = [value for name, value in batch.headers if name in ("gpgsig", "mergetag")]
    assert values == [
        "-----BEGIN PGP SIGNATURE-----\npretend-signature\n-----END PGP SIGNATURE-----",
        "object 1111111111111111111111111111111111111111\ntype commit",
        "object 2222222222222222222222222222222222222222\ntype commit",
    ]
    assert batch.message == "caf\udce9\r\ntrailing\r\n"
    assert batch.converts is True
    assert added.identity(batch, "author") == git_identity(repo, commit_id)
    assert added.identity(batch, "committer") == git_identity(
        repo, commit_id, form="%cn <%ce>"
    )


@pytest.mark.parametrize(
    ("encoding", "name", "message"),
    [
        ("not-an-encoding", b"Andr\xe9", b"message\n"),
        ("EUC-JP", "\u3042".encode("euc-jp"), b"message \xff\xff\n"),
        ("unicode_escape", b"Andr\xe9", b"message\n"),
        ("latin_1", b"Andr\xe9", b"message\n"),
    ],
)
def test_git_encoding_fallback_keeps_the_whole_commit_stored(
    repo, encoding, name, message
):
    tree = oid(repo, "HEAD^{tree}")
    headers = [
        f"tree {tree}".encode(),
        b"author " + name + b" <raw@example.test> 1700000000 +0000",
        b"committer " + name + b" <raw@example.test> 1700000000 +0000",
        f"encoding {encoding}".encode(),
    ]
    commit_id = object_commit(repo, headers, message)
    [batch] = added.read_added(
        reader(repo), commits=(commit_id,), want=("headers", "message")
    )
    assert batch.converts is False
    assert added.identity(batch, "author") == git_identity(repo, commit_id)
    assert added.identity(batch, "author").encode("utf-8", "surrogateescape") == (
        name + b" <raw@example.test>"
    )


@pytest.mark.parametrize(
    ("encoding", "name"),
    [
        ("unicode-escape", b"Andr\xe9"),
        ("raw-unicode-escape", b"Andr\xe9"),
        ("mac-roman", b"Andr\x8e"),
        ("Shift_JIS", "\u3042".encode("shift_jis")),
        ("SHIFT_JIS", "\u3042".encode("shift_jis")),
        ("ISO_8859-1", b"Andr\xe9"),
        ("ISO_8859-15", b"Andr\xe9"),
    ],
)
def test_git_decides_whether_a_declared_encoding_converts(repo, encoding, name):
    tree = oid(repo, "HEAD^{tree}")
    headers = [
        f"tree {tree}".encode(),
        b"author " + name + b" <raw@example.test> 1700000000 +0000",
        b"committer " + name + b" <raw@example.test> 1700000000 +0000",
        f"encoding {encoding}".encode(),
    ]
    commit_id = object_commit(repo, headers, b"message\n")
    [batch] = added.read_added(reader(repo), commits=(commit_id,), want=("headers",))
    shown = raw_git(
        repo,
        "log",
        "-1",
        "--encoding=UTF-8",
        "--format=%an <%ae>",
        commit_id,
        check=True,
    ).stdout.rstrip(b"\n")
    assert batch.converts is (shown != name + b" <raw@example.test>")
    assert added.identity(batch, "author") == shown.decode("utf-8", "surrogateescape")


def encoded_commit(repo: Path, encoding: str, name: bytes) -> str:
    tree = oid(repo, "HEAD^{tree}")
    return object_commit(
        repo,
        [
            f"tree {tree}".encode(),
            b"author " + name + b" <raw@example.test> 1700000000 +0000",
            b"committer " + name + b" <raw@example.test> 1700000000 +0000",
            f"encoding {encoding}".encode(),
        ],
        b"message\n",
    )


@pytest.mark.parametrize(
    ("encoding", "name"),
    [
        ("VISCII", b"Andr\xe0"),
        ("ARMSCII-8", b"\xb2"),
        ("KOI8-RU", b"\xc1\xae"),
        ("EUC-TW", b"\xc4\xa1"),
        ("TCVN5712-1", b"\xe0"),
        ("ISO-8859-1//TRANSLIT", b"Andr\xe9"),
        ("latin1//IGNORE", b"Andr\xe9"),
        ("SHIFT_JIS", b"a\\b~c"),
    ],
)
def test_identity_is_gits_own_conversion_whatever_python_knows(repo, encoding, name):
    commit_id = encoded_commit(repo, encoding, name)
    [batch] = added.read_added(reader(repo), commits=(commit_id,), want=("headers",))
    assert added.identity(batch, "author") == git_identity(repo, commit_id)
    assert added.identity(batch, "committer") == git_identity(
        repo, commit_id, form="%cn <%ce>"
    )


@pytest.mark.parametrize("to", ["ISO-8859-1", "EUC-JP", "UTF-16", "not-an-encoding"])
def test_identity_in_another_output_encoding_goes_through_utf8_as_git_does(repo, to):
    commits = (
        encoded_commit(repo, "EUC-JP", "\u3042".encode("euc-jp")),
        encoded_commit(repo, "ISO-8859-1", b"Andr\xe9"),
        encoded_commit(repo, "not-an-encoding", "Andr\u00e9".encode("utf-8")),
        commit(repo, "plain", {"plain.md": b"plain\n"}),
    )
    batches = added.read_added(
        reader(repo), commits=commits + commits[:1], want=("headers",), to=to
    )
    assert [batch.commit for batch in batches] == list(commits + commits[:1])
    for batch in batches:
        for header, form in (("author", "%an <%ae>"), ("committer", "%cn <%ce>")):
            assert added.identity(batch, header) == git_identity(
                repo, batch.commit, form=form, to=to
            )


def test_identity_needs_headers_and_a_known_header(repo):
    commit_id = oid(repo)
    [batch] = added.read_added(reader(repo), commits=(commit_id,), want=("message",))
    assert batch.identities == ()
    with pytest.raises(ValueError, match="read with headers"):
        added.identity(batch, "author")
    [batch] = added.read_added(reader(repo), commits=(commit_id,), want=("headers",))
    with pytest.raises(ValueError, match="does not know header"):
        added.identity(batch, "tagger")
    [index] = added.read_added(reader(repo), index=True, want=("lines",))
    assert index.identities == ()


def test_empty_commits_and_no_change_merges_have_empty_patches(repo):
    raw_git(repo, "commit", "-q", "--allow-empty", "-m", "empty", check=True)
    empty = oid(repo)
    [batch] = added.read_added(reader(repo), commits=(empty,), want=("lines", "paths"))
    assert batch.lines == () and batch.paths == ()
    assert (
        added.read_added(
            reader(repo), revisions=("--reverse", "HEAD"), want=("lines",)
        )[-1].commit
        == empty
    )

    base = oid(repo)
    branch(repo, "side", base)
    side = commit(repo, "side", {"side.md": b"side\n"})
    branch(repo, "main", base)
    raw_git(
        repo, "merge", "-q", "-s", "ours", "--no-ff", side, "-m", "ours", check=True
    )
    [merge] = added.read_added(
        reader(repo), commits=(oid(repo),), want=("lines", "paths")
    )
    assert merge.lines == () and merge.paths == ()


@pytest.mark.parametrize(
    ("kwargs", "command"),
    [
        ({"revisions": ("HEAD",), "want": ()}, "rev-list"),
        ({"commits": ("a" * 40,), "want": ("headers",)}, "cat-file"),
        ({"commits": ("a" * 40,), "want": ("lines",)}, "log"),
        ({"commits": ("a" * 40,), "want": ("paths",)}, "log"),
        ({"commits": ("a" * 40,), "want": ("files",)}, "diff-tree"),
        ({"index": True, "want": ("lines",)}, "rev-parse"),
    ],
)
def test_every_git_failure_raises_the_readers_error(kwargs, command):
    def broken(*args, stdin_data=None, binary=True):
        del stdin_data, binary
        return subprocess.CompletedProcess(args, 23, b"", b"fatal: broke\n")

    with pytest.raises(added.ReadError, match=f"git {command} failed: fatal: broke"):
        added.read_added(broken, **kwargs)


def test_the_source_and_want_are_checked_before_a_read(repo):
    with pytest.raises(ValueError, match="exactly one source"):
        added.read_added(reader(repo), want=())
    with pytest.raises(ValueError, match="exactly one source"):
        added.read_added(reader(repo), commits=(), index=True, want=())
    with pytest.raises(ValueError, match="does not know part"):
        added.read_added(reader(repo), commits=(), want=("policy",))


# -- the push scan -------------------------------------------------------------------------


def scan_marks(text, place):
    """A small caller's scan. The hit describes the match without holding its text."""
    hits = []
    for number, line in enumerate(text.splitlines(), 1):
        if "marker" in line:
            hits.append(push_scan.ScanMatch("marked", number, matched="marker"))
    return hits, "unfinished" in text


def test_push_scan_reads_whole_files_messages_and_new_names(repo):
    commit(repo, "older", {"plan.md": b"marker\n"})
    pushed = commit(repo, "subject\n\nmarker", {
        "plan.md": b"marker\nlast line\n",
        "marker.md": b"marker\n",
    })

    result = push_scan.scan_push(reader(repo), [pushed], "origin", scan_marks)

    assert [(f.commit, f.kind, f.place, f.hit) for f in result.findings] == [
        (pushed, "file", f"path 1 of {pushed[:12]}", "marked"),
        (pushed, "file", "plan.md", "marked"),
        (pushed, "message", f"message line 3 of {pushed[:12]}", "marked"),
        (pushed, "name", f"path 1 of {pushed[:12]}", "marked"),
    ]
    assert all(f.matched == "marker" for f in result.findings)
    assert "marker" not in repr(result)
    assert all("marker" not in f.place for f in result.findings)
    assert replace(result.findings[0], matched="other") == result.findings[0]


def test_push_scan_reports_incomplete_without_a_hit(repo):
    pushed = commit(repo, "unfinished", {"plan.md": b"clean\n"})
    result = push_scan.scan_push(reader(repo), [pushed], "origin", scan_marks)
    assert result.incomplete and not result.findings


def test_push_scan_reports_an_unfinished_file_and_an_unfinished_new_name(repo):
    in_file = commit(repo, "change a file", {"plan.md": b"unfinished\n"})
    in_name = commit(repo, "add a file", {"unfinished.md": b"clean\n"})
    finished = commit(repo, "add another", {"notes.md": b"clean\n"})
    for pushed, incomplete in ((in_file, True), (in_name, True), (finished, False)):
        result = push_scan.scan_push(reader(repo), [pushed], "origin", scan_marks)
        assert result.incomplete is incomplete
        assert not result.findings


def test_push_scan_caps_blob_reads_and_can_read_uncapped(repo):
    pushed = commit(repo, "change", {"big.md": b"marker\n"})
    commands = []
    git = reader(repo, commands)
    capped = push_scan.scan_push(git, [pushed], "origin", scan_marks, max_bytes=6)
    assert [(item.commit, item.place, item.size_bytes) for item in capped.oversized] == [
        (pushed, "big.md", 7),
    ]
    assert not capped.findings
    # The only --batch read was for the commit message.
    assert sum("cat-file" in cmd and "--batch" in cmd for cmd in commands) == 1

    commands.clear()
    uncapped = push_scan.scan_push(git, [pushed], "origin", scan_marks)
    assert [item.place for item in uncapped.findings] == ["big.md"]
    assert not uncapped.oversized
    assert not any(any(arg.startswith("--batch-check") for arg in cmd) for cmd in commands)


def test_push_scan_numbers_an_oversized_file_whose_name_has_a_hit(repo):
    pushed = commit(repo, "change", {"a.md": b"clean\n", "marker.md": b"too long\n"})
    result = push_scan.scan_push(reader(repo), [pushed], "origin", scan_marks, max_bytes=6)
    place = f"path 2 of {pushed[:12]}"
    assert [(item.commit, item.place, item.size_bytes, item.path) for item in result.oversized] == [
        (pushed, place, 9, "marker.md"),
    ]
    assert [(f.kind, f.place) for f in result.findings] == [("name", place)]
    assert "marker" not in repr(result)


def test_push_scan_reads_a_repeated_blob_once_and_judges_both_paths(repo):
    first = commit(repo, "first", {"one.md": b"marker\n", "two.md": b"marker\n"})
    commit(repo, "second", {"one.md": b"other\n"})
    third = commit(repo, "third", {"one.md": b"marker\n"})
    oid_one = oid(repo, "HEAD:one.md")
    counts = []
    actual = reader(repo)

    def git(*args, **kw):
        data = kw.get("stdin_data")
        if "cat-file" in args and "--batch" in args and isinstance(data, bytes):
            counts.extend(data.decode("ascii").splitlines())
        return actual(*args, **kw)

    result = push_scan.scan_push(git, [first, third], "origin", scan_marks)
    assert [(f.commit, f.place) for f in result.findings] == [
        (first, "one.md"), (first, "two.md"),
    ]
    assert counts.count(oid_one) == 1


def test_push_scan_reads_both_parents_of_a_merge(repo):
    base = oid(repo)
    branch(repo, "side", base)
    commit(repo, "side", {"side.md": b"marker\n"})
    branch(repo, "main", base)
    commit(repo, "main", {"main.md": b"marker\n"})
    raw_git(repo, "merge", "-q", "--no-edit", "side", check=True)
    merged = oid(repo)

    result = push_scan.scan_push(reader(repo), [merged], "origin", scan_marks)
    assert sorted((f.kind, f.place) for f in result.findings) == [
        ("file", "main.md"), ("file", "side.md"),
    ]


def test_push_scan_chunks_across_200_commits_and_remembers_judged_blobs(repo, capsys):
    first = commit(repo, "first", {"plan.md": b"marker\n"})
    stream = ""
    blob = oid(repo, "HEAD:plan.md")
    for number in range(1, 201):
        parent = f"from {first}\n" if number == 1 else ""
        message = "marker\n" if number == 200 else "change\n"
        change = {1: "D plan.md\n",
                  200: f"M 100644 {blob} plan.md\n"}.get(number, "")
        stream += (f"commit refs/heads/main\ncommitter A <a@example.test> {number} +0000\n"
                   f"data {len(message)}\n{message}{parent}{change}\n")
    raw_git(repo, "fast-import", "--quiet", stdin_data=stream, check=True)
    ordered = raw_git(repo, "rev-list", "--reverse", "HEAD", f"^{first}^", "--",
                      check=True).stdout.decode("ascii").splitlines()
    sizes = []
    actual = reader(repo)

    def git(*args, **kw):
        if "diff-tree" in args:
            sizes.append(len(kw["stdin_data"].splitlines()))
        return actual(*args, **kw)

    result = push_scan.scan_push(git, ordered, "origin", scan_marks)
    assert sizes == [200, 1]
    assert [(f.commit, f.kind) for f in result.findings] == [
        (first, "file"), (ordered[-1], "message"),
    ]
    assert "checking 201 commits for origin" in capsys.readouterr().err


def test_push_scan_reports_git_read_failure(repo):
    missing = "a" * len(oid(repo))
    with pytest.raises(added.ReadError, match="git cat-file"):
        push_scan.scan_push(reader(repo), [missing], "origin", scan_marks)
    with pytest.raises(push_scan.BlobReadError, match="git has no object"):
        push_scan.read_blobs(reader(repo), [missing], max_bytes=1)


def test_push_scan_distinguishes_special_places_from_paths_named_the_same(repo):
    pushed = commit(repo, "change", {"@message": b"message\n", "@path": b"name\n"})
    calls = []

    def scan(text, place):
        calls.append((text, place))
        return [], False

    push_scan.scan_push(reader(repo), [pushed], "origin", scan)
    assert [(text, type(place)) for text, place in calls] == [
        ("message\n", str), ("name\n", str), ("change", push_scan.ScanPlace),
        ("@message", push_scan.ScanPlace), ("@path", push_scan.ScanPlace),
    ]
