"""What each of notes' secrets scans refuses, leaves out, allows and offers, pinned by
fixed inputs and the exact lines printed: the push gate, the commit gate, the snapshot
and export prepare steps, setup's preview and `moxi notes scan`.

Each gate is called the way repo's git hook runner calls it, with a context made here, so
the lines asserted are the gate's own and every case runs on every system.
"""

from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path

import pytest
from moxi_repo.api import HookContext

from moxi_notes import export, gates, judge, setup

from export_kit import row, world
from gate_kit import (allow_line, notes_repo, private_names, sh, snapshot,
                      staged, token, tree, write)
from notes_kit import configure, git_env, moxi_cmd, no_projects

TODAY = "2026-11-01"
FIX = ("fix: rewrite the commits that carry it, or add an allowance to .secrets-allow at "
       "the top of the work tree (credentials only) or to secrets-allow-private in the git "
       "dir (an author or committer's allowance takes the path @author), then push again")


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    git_env(tmp_path, monkeypatch)


def secret(seed: int = 1) -> str:
    return f"key = {token(seed)}\n"


def head(root: Path, rev: str = "HEAD") -> str:
    return sh(root, "rev-parse", rev).stdout.strip()


def add_commit(root: Path, name: str, text: str, *, env: dict | None = None,
               message: str | None = None) -> str:
    write(root, name, text)
    sh(root, "add", name)
    sh(root, "commit", "-q", "--no-verify", "-m", message or name, env=env)
    return head(root)


def raw_commit(root: Path, *, parents: list[str], headers: list[bytes] = (),
               author: bytes = b"sample-bot <bot@example.invalid>",
               committer: bytes = b"sample-bot <bot@example.invalid>",
               message: bytes = b"made by hand\n", tree_of: str = "HEAD") -> str:
    """A commit object written byte for byte, on `tree_of`'s tree."""
    when = b" 1700000000 +0000"
    body = b"tree " + head(root, f"{tree_of}^{{tree}}").encode("ascii") + b"\n"
    body += b"".join(b"parent " + p.encode("ascii") + b"\n" for p in parents)
    body += b"author " + author + when + b"\ncommitter " + committer + when + b"\n"
    body += b"".join(h + b"\n" for h in headers)
    body += b"\n" + message
    done = subprocess.run(["git", "hash-object", "-t", "commit", "-w", "--stdin",
                           "--literally"], cwd=root, input=body, capture_output=True,
                          timeout=60, check=True)
    return done.stdout.decode("ascii").strip()


# -- notes-push ---------------------------------------------------------------------------

@pytest.fixture
def pushing(tmp_path, monkeypatch) -> tuple[Path, Path]:
    root = notes_repo()
    remote = tmp_path / "remote.git"
    sh(tmp_path, "init", "-q", "--bare", str(remote))
    sh(root, "remote", "add", "origin", str(remote))
    sh(root, "push", "-q", "--no-verify", "origin", "main")
    sh(root, "fetch", "-q", "origin")
    monkeypatch.chdir(root)
    return root, remote


def gate_push(root: Path, remote: Path, *branches: str):
    """The push gate for a push of `branches` to `origin`, as git would call it."""
    lines = []
    for branch in branches:
        known = sh(remote, "rev-parse", "-q", "--verify", f"refs/heads/{branch}",
                   check=False).stdout.strip() or "0" * 40
        lines.append(f"refs/heads/{branch} {head(root, branch)} refs/heads/{branch} "
                     f"{known}\n")
    ctx = HookContext("pre-push", args=("origin", str(remote)),
                      stdin="".join(lines).encode("ascii"))
    return gates.pre_push(ctx)


def refused(out, n: int, *lines: str) -> None:
    assert out.kind == "refuse", out
    s = "s" if n != 1 else ""
    assert out.lines == (f"the push would carry a secret ({n} finding{s}); nothing was "
                         "pushed", *lines, FIX)


def test_push_prints_configured_findings_before_public_remote_findings(pushing, monkeypatch):
    root, remote = pushing
    configure(sets=["credentials"], max_mib=1)
    private_names("quillon")
    monkeypatch.setattr("moxi_repo.api.reads_anonymously", lambda url: True)
    add_commit(root, "plan.md", "Quillon\n" + secret())
    add_commit(root, "plan.md", "Quillon again\n" + secret(2))
    add_commit(root, "big.md", "z" * (judge.MIB + 1))

    out = gate_push(root, remote, "main")

    assert out.kind == "refuse"
    assert out.reason == "unreadable"
    cap = "  big.md notes/too-large (1 MiB, over max_mib 1; raise max_mib to judge it)"
    credentials = "  plan.md:2 credentials/github-pat"
    names = "  plan.md:1 private-names/private-name"
    assert out.lines[1:7] == (cap, cap, credentials, credentials, names, names)


def test_push_says_when_blob_sizes_could_not_be_read(pushing, monkeypatch):
    root, remote = pushing
    add_commit(root, "plan.md", "fine\n")
    git = HookContext.git

    def fail_batch_sizes(self, *args, **kwargs):
        if "--batch-check=%(objectname) %(objecttype) %(objectsize)" in args:
            return subprocess.CompletedProcess(["git", *args], 128, b"",
                                               "fatal: could not read")
        return git(self, *args, **kwargs)

    monkeypatch.setattr(HookContext, "git", fail_batch_sizes)
    out = gate_push(root, remote, "main")

    assert out.kind == "refuse"
    assert out.reason == "unreadable"
    assert out.lines == ("the files could not be judged: git cat-file exited 128: "
                         "fatal: could not read",)


def test_push_refuses_when_repo_lacks_the_shared_push_scan(pushing, monkeypatch):
    from moxi_repo import api

    root, remote = pushing
    add_commit(root, "plan.md", "fine\n")
    monkeypatch.delitem(api.REEXPORTS, "scan_push")

    out = gate_push(root, remote, "main")

    assert out.kind == "refuse"
    assert out.reason == "repo-too-old"
    assert out.lines[0].startswith("notes' push gate needs a newer moxi-repo")
    assert out.lines[1].startswith("fix: ")


def test_push_a_changed_file_whose_unchanged_line_holds_a_secret_is_refused(pushing):
    root, remote = pushing
    add_commit(root, "plan.md", secret())
    sh(root, "push", "-q", "--no-verify", "origin", "main")
    add_commit(root, "plan.md", secret() + "a new line\n")
    refused(gate_push(root, remote, "main"), 1, "  plan.md:1 credentials/github-pat")


def test_push_a_binary_blob_holding_a_credential_is_refused(pushing):
    root, remote = pushing
    (root / "blob.dat").write_bytes(b"\x00\x01\x02\n" + secret().encode("ascii") + b"\x00")
    sh(root, "add", "blob.dat")
    sh(root, "commit", "-q", "--no-verify", "-m", "binary")
    refused(gate_push(root, remote, "main"), 1, "  blob.dat:2 credentials/github-pat")


def test_push_a_merge_whose_second_parent_brings_a_file_is_judged(pushing):
    root, remote = pushing
    sh(root, "switch", "-q", "-c", "side")
    add_commit(root, "side.md", "fine\n" + secret())
    sh(root, "switch", "-q", "main")
    add_commit(root, "main.md", "main\n")
    sh(root, "merge", "-q", "--no-verify", "--no-edit", "side")
    sh(root, "branch", "-q", "-D", "side")
    refused(gate_push(root, remote, "main"), 1, "  side.md:2 credentials/github-pat")


def test_push_two_refs_with_different_remote_tips_judges_each(pushing):
    root, remote = pushing
    sh(root, "switch", "-q", "-c", "side")
    add_commit(root, "side-clean.md", "fine\n")
    sh(root, "push", "-q", "--no-verify", "origin", "side")
    add_commit(root, "side.md", secret(2))
    sh(root, "switch", "-q", "main")
    add_commit(root, "main-clean.md", "fine\n")
    sh(root, "push", "-q", "--no-verify", "origin", "main")
    add_commit(root, "main.md", "x\n" + secret(3))
    refused(gate_push(root, remote, "main", "side"), 2,
            "  main.md:2 credentials/github-pat", "  side.md:1 credentials/github-pat")


def test_push_a_private_name_in_an_author_and_a_committer_is_refused(pushing):
    root, remote = pushing
    private_names("quillon")
    one = add_commit(root, "a.md", "fine\n", env={"GIT_AUTHOR_NAME": "Quillon"})
    two = add_commit(root, "b.md", "fine\n", env={"GIT_COMMITTER_EMAIL": "quillon@x.invalid"})
    out = gate_push(root, remote, "main")
    refused(out, 2, f"  committer of {two[:12]}: private-names/private-name",
            f"  author of {one[:12]}: private-names/private-name")
    assert "Quillon" not in "\n".join(out.lines)


def test_push_a_latin_1_author_is_judged_as_git_prints_it(pushing):
    root, remote = pushing
    private_names("bjørn")
    sha = raw_commit(root, parents=[head(root)], author=b"Bj\xf8rn <b@example.invalid>",
                     headers=[b"encoding ISO-8859-1"], message=b"caf\xe9\n")
    sh(root, "update-ref", "refs/heads/main", sha)
    refused(gate_push(root, remote, "main"), 1,
            f"  author of {sha[:12]}: private-names/private-name")


def test_push_names_in_a_message_a_mergetag_and_a_new_name_and_a_mergetag_key_go(pushing):
    root, remote = pushing
    private_names("quillon")
    add_commit(root, "quillon-notes.md", "fine\n", message="notes for Quillon")
    base = head(root)
    sh(root, "switch", "-q", "-c", "side")
    add_commit(root, "side.md", "side\n")
    side = head(root)
    tag = (b"mergetag object " + side.encode("ascii") + b"\n type commit\n tag v1\n"
           b" tagger Quillon <q@example.invalid> 1700000000 +0000\n \n"
           b" signed off by Quillon, " + token(4).encode("ascii"))
    sh(root, "switch", "-q", "main")
    sha = raw_commit(root, parents=[base, side], headers=[tag], tree_of="side",
                     message=b"merge side\n")
    sh(root, "update-ref", "refs/heads/main", sha)
    sh(root, "branch", "-q", "-D", "side")
    out = gate_push(root, remote, "main")
    assert out.kind == "ok", out.lines


# -- notes-commit -------------------------------------------------------------------------

@pytest.fixture
def committing(tmp_path, monkeypatch) -> tuple[Path, dict]:
    """The notes repo and a temporary index holding `HEAD`, as a pathspec commit uses."""
    root = notes_repo()
    index = tmp_path / "index.tmp"
    env = {"GIT_INDEX_FILE": str(index)}
    sh(root, "read-tree", "HEAD", env=env)
    monkeypatch.chdir(root)
    monkeypatch.setenv("GIT_INDEX_FILE", str(index))
    return root, env


def gate_commit():
    return gates.pre_commit(HookContext("pre-commit"))


def test_commit_a_staged_secret_with_nothing_left_is_refused(committing):
    root, env = committing
    write(root, "plan.md", "intro\n" + secret())
    sh(root, "add", "plan.md", env=env)
    out = gate_commit()
    assert out.kind == "refuse"
    assert out.lines == ("every staged file holds a secret; nothing left to commit",
                         "  plan.md:2 credentials/github-pat",
                         "fix: remove the secret or add an allowance to .secrets-allow at "
                         "the top of the work tree (credentials only) or to "
                         "secrets-allow-private in the git dir, then commit again")
    assert staged(root) == {"plan.md"}


def test_commit_a_staged_secret_is_left_out_and_the_rest_commits(committing, capsys):
    root, env = committing
    write(root, "plan.md", "intro\n" + secret())
    write(root, "clean.md", "fine\n")
    sh(root, "add", "plan.md", "clean.md", env=env)
    out = gate_commit()
    assert out.kind == "ok", out.lines
    assert capsys.readouterr().err == ("notes: left out plan.md (credentials/github-pat "
                                       "line 2); remove it or add an allowance\n")
    names = sh(root, "diff", "--cached", "--name-only", env=env).stdout.split()
    assert names == ["clean.md"]


def test_commit_a_staged_secret_under_redact_is_refused(committing):
    root, env = committing
    configure(action="redact")
    write(root, "plan.md", "intro\n" + secret())
    sh(root, "add", "plan.md", env=env)
    out = gate_commit()
    assert out.kind == "refuse"
    assert out.lines == ("1 staged file holds a secret the clean filter did not redact",
                         "  plan.md:2 credentials/github-pat",
                         "fix: git add the file again so the filter redacts it, or remove "
                         "the secret, or add an allowance to .secrets-allow at the top of "
                         "the work tree (credentials only) or to secrets-allow-private in "
                         "the git dir")


def test_commit_an_added_file_left_out_holds_a_staged_deletion_back(committing, capsys):
    root, env = committing
    write(root, "old.md", "".join(f"line {i}\n" for i in range(20)))
    sh(root, "add", "old.md", env=env)
    sh(root, "commit", "-q", "--no-verify", "-m", "old", env=env)
    sh(root, "mv", "old.md", "new.md", env=env)
    with open(root / "new.md", "a", encoding="utf-8") as fh:
        fh.write(secret())
    write(root, "clean.md", "fine\n")
    sh(root, "add", "new.md", "clean.md", env=env)
    out = gate_commit()
    assert out.kind == "ok", out.lines
    assert capsys.readouterr().err == (
        "notes: left out new.md (credentials/github-pat line 21); remove it or add an "
        "allowance\n"
        "notes: held back the deletion of old.md, since an added file was left out\n")
    names = sh(root, "diff", "--cached", "--name-only", env=env).stdout.split()
    assert names == ["clean.md"]


# -- notes-snapshot and notes-export ------------------------------------------------------

def test_snapshot_a_dropped_file_gives_its_reason():
    root = notes_repo()
    write(root, "plan.md", "intro\n" + secret())
    write(root, "clean.md", "fine\n")
    result = snapshot(root)
    assert result.status == "committed"
    assert dict(result.left) == {"plan.md": "dropped: credentials/github-pat line 2"}
    assert "plan.md" not in tree(root)


def test_export_a_notes_path_allowance_passes_one_file_and_not_another(tmp_path,
                                                                     monkeypatch):
    no_projects(monkeypatch)
    root, origin, _ = world(tmp_path, {"work/api/keys.md": secret(5),
                                       "work/api/other.md": secret(6)})
    (root / ".git" / judge.PRIVATE).write_text(
        allow_line("work/api/keys.md", "credentials/github-pat"), encoding="utf-8")
    ran = export.run(row("api"))
    assert ran.line == "exported api: 1 files, 1 left out, pushed"
    assert "left out: other.md (credentials/github-pat)" in ran.lines
    pushed = sh(origin, "ls-tree", "-r", "--name-only", "HEAD").stdout.split()
    assert pushed == ["moxi-notes-export.json", "notes/keys.md"]


# -- notes-preview and notes-scan ---------------------------------------------------------

def previewed(root: Path) -> list[str]:
    found = setup.preview(root)
    out = io.StringIO()
    common = sh(root, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout
    setup.print_preview(found, action="leave-out", common_dir=common.strip(), out=out,
                        today=TODAY)
    return out.getvalue().splitlines()


def test_preview_and_scan_count_and_offer_for_a_file_and_an_author_not_a_message(
        pushing):
    root, remote = pushing
    private_names("quillon")
    add_commit(root, "paths.md", "see /work/quillon/alpha\n")
    add_commit(root, "clean.md", "fine\n", env={"GIT_AUTHOR_NAME": "Quillon"})
    add_commit(root, "said.md", "fine\n", message="as Quillon said")
    lines = previewed(root)
    assert "  paths.md  private-names/private-name line 1" in lines
    assert ("notes: 1 commit author holds a private name; the push gate refuses a push of "
            "their commits, hand commits included, until an @author allowance keeps it"
            ) in lines
    assert [line for line in lines if "\ttext:" in line] == [
        f"*\tprivate-names/private-name\ttext:quillon\t{TODAY}\tpaths in my own notes",
        f"@author\tprivate-names/private-name\ttext:quillon\t{TODAY}\tmy own commits",
    ]
    code, out, _ = moxi_cmd("notes", "scan", "--json")
    found = json.loads(out)
    assert (code, found["authors"], found["judged"]) == (1, 1, 4)
    assert [f["path"] for f in found["left_out"]] == ["paths.md"]


def test_preview_offers_nothing_for_a_name_in_a_message_and_the_gate_pushes_it(pushing):
    root, remote = pushing
    private_names("quillon")
    add_commit(root, "said.md", "fine\n", message="as Quillon said")
    lines = previewed(root)
    assert [line for line in lines if "\ttext:" in line] == []
    assert not [line for line in lines if "commit author" in line]
    assert gate_push(root, remote, "main").kind == "ok"

