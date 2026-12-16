"""What `moxi loadout push` refuses, allows and advises, held fixed for every kind of line
its scan judges: an outgoing commit's added file lines, its author and committer, its
message and the names of the files it adds, and what a committer pass stages.

Each test builds a work tree with a bare remote, plants what the scan must find, and
asserts the exact `refused:` line, the `--json` hits, the advice and the allowlist lines
the push prints. A planted credential is put together at run time, so no test file holds
one. The pushes run the real repo committer and secrets scan, so the tests skip where
either isn't installed.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import string
import subprocess
import time
from pathlib import Path

import loadout_kit as kit
import pytest

from moxi_loadout import cli

GLOBS = ("packages/loadout/src/moxi_loadout/push*.py",
         "packages/loadout/tests/test_push_equivalence.py",
         "packages/repo/src/moxi_repo/added.py")

pytestmark = [pytest.mark.slow, pytest.mark.touches(*GLOBS)]

CREDENTIAL = "credentials/github-pat"
NAME = "private-names/private-name"


def token(seed: int) -> str:
    """A credential the `credentials` set finds (`github-pat`), made at run time."""
    r = random.Random(seed)
    return "gh" + "p_" + "".join(r.choice(string.ascii_letters + string.digits)
                                 for _ in range(36))


def fp(text: str) -> str:
    """Secrets' fingerprint of a match: `sha256:` and 16 hex digits of its UTF-8 bytes."""
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def run(where: Path, *args: str, env: dict | None = None, data: bytes | None = None) -> str:
    return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True,
                          input=data, env={**os.environ, **(env or {})}).stdout.decode(
                              "utf-8", "surrogateescape")


def private_names(*words: str) -> None:
    from moxi import config

    config.set_value("secrets", "private_names.words", list(words), by="test")


class World:
    """A work tree whose `loadout/` folder is the loadout folder, and a bare remote."""

    def __init__(self, tmp_path: Path):
        pytest.importorskip("moxi_repo")
        pytest.importorskip("moxi_secrets")
        self.remote = tmp_path / "remote.git"
        self.work = tmp_path / "work"
        run(tmp_path, "init", "-q", "--bare", "-b", "main", str(self.remote))
        run(tmp_path, "init", "-q", "-b", "main", str(self.work))
        run(self.work, "remote", "add", "origin", str(self.remote))
        self.loadout_dir = kit.configure(self.work / "loadout")
        self.write("global.md", "Be brief.\n")
        (self.work / "elsewhere.md").write_text("not the loadout folder\n", encoding="utf-8")
        self.first = self.commit("start")

    def write(self, name: str, text: str) -> None:
        path = self.loadout_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, message: str, env: dict | None = None, *, amend: bool = False) -> str:
        run(self.work, "add", "-A")
        run(self.work, "commit", "-q", "--allow-empty", *(["--amend"] if amend else []),
            "-m", message, env=env)
        return self.head()

    def head(self) -> str:
        return run(self.work, "rev-parse", "HEAD").strip()

    def raw_commit(self, author: bytes, message: bytes, encoding: bytes) -> str:
        """A commit of the index on HEAD whose author, encoding header and message are
        these bytes exactly, made the branch's tip."""
        run(self.work, "add", "-A")
        tree = run(self.work, "write-tree").strip()
        body = (b"tree " + tree.encode() + b"\nparent " + self.head().encode()
                + b"\nauthor " + author + b" 1700000000 +0000\ncommitter " + author
                + b" 1700000000 +0000\nencoding " + encoding + b"\n\n" + message)
        sha = run(self.work, "hash-object", "-t", "commit", "-w", "--stdin",
                  data=body).strip()
        run(self.work, "update-ref", "refs/heads/main", sha)
        return sha

    def remote_tip(self) -> str | None:
        done = subprocess.run(["git", "-C", str(self.remote), "rev-parse", "-q", "--verify",
                               "refs/heads/main"], capture_output=True, text=True)
        return done.stdout.strip() or None


@pytest.fixture
def world(tmp_path) -> World:
    return World(tmp_path)


def pushed(capsys) -> tuple[int, dict]:
    code = cli.main(["push", "--json"])
    return code, json.loads(capsys.readouterr().out)


def hit(commit, path, line, rule, fingerprint) -> dict:
    return {"commit": commit, "path": path, "line": line, "rule": rule,
            "fingerprint": fingerprint}


def allow_lines(data: dict, *keys: tuple[str, str, str]) -> list[str]:
    today = time.strftime("%Y-%m-%d", time.localtime(data["at"]))
    return [f"a hit that is no secret: add its line to {data['allow_file']} (path, rule, "
            "fingerprint, date, why, tab-separated), then push again:",
            *("  " + "\t".join((*key, today, "<why it is no secret>")) for key in keys)]


def assert_refused(world: World, code: int, data: dict, line: str, hits: list[dict],
                   advice: list[str], roots: list[str] = ()) -> None:
    assert (code, data["status"]) == (3, "refused")
    assert data["line"] == line
    assert data["hits"] == hits
    assert data["advice"] == advice
    assert data["roots"] == list(roots)
    assert Path(data["allow_file"]).resolve() == (
        world.work / ".git" / "secrets-allow-private").resolve()
    assert world.remote_tip() is None


def rewrite(sha: str) -> str:
    return ("a hit in a commit stays in that commit after the file is fixed, and the push "
            "would send it: rewrite the commit (git rebase -i --rebase-merges "
            f"{sha} and edit it, or git commit --amend when it is the newest), then run "
            "moxi loadout push again; revoke a real secret too")


# -- outgoing commits -------------------------------------------------------------------------

def test_a_credential_in_a_hand_commits_file_line(world, capsys):
    secret = token(3)
    world.write("global.md", f"Be brief.\nkey {secret}\n")
    bad = world.commit("a hand commit")
    code, data = pushed(capsys)
    assert_refused(
        world, code, data,
        f"refused: not pushed: {bad[:12]} loadout/global.md line 2 {CREDENTIAL}",
        [hit(bad, "loadout/global.md", 2, CREDENTIAL, fp(secret))],
        [rewrite(f"{bad[:12]}~1"),
         *allow_lines(data, ("loadout/global.md", CREDENTIAL, fp(secret)))])
    assert secret not in json.dumps(data)


def test_a_private_name_in_an_author_a_committer_a_message_and_a_new_files_name(
        world, capsys):
    private_names("quillfeather")
    world.write("a.md", "plain\n")
    world.write("global.md", "Be brief.\nAnd kind.\n")
    world.write("skills/quillfeather-notes/SKILL.md", "plain text\n")
    bad = world.commit("a note\n\nabout quillfeather", env={
        "GIT_AUTHOR_NAME": "Quillfeather Jones", "GIT_AUTHOR_EMAIL": "aj@example.invalid",
        "GIT_COMMITTER_NAME": "sample-user", "GIT_COMMITTER_EMAIL":
        "quillfeather@example.invalid"})
    c = bad[:12]
    code, data = pushed(capsys)
    # The new file's name is the second of the two files the commit adds; the file it
    # changes between them is not counted.
    assert_refused(
        world, code, data,
        f"refused: not pushed: {c} path 2 {NAME}; {c} author {NAME}; {c} committer "
        f"{NAME}; {c} message line 3 {NAME}",
        [hit(bad, "@path", 2, NAME, fp("quillfeather")),
         hit(bad, "@author", 1, NAME, fp("Quillfeather")),
         hit(bad, "@author", 2, NAME, fp("quillfeather")),
         hit(bad, "@message", 3, NAME, fp("quillfeather"))],
        ["a hit in an author or committer line: set user.name and user.email to what may "
         "go out, rewrite those commits with it (git rebase --rebase-merges --exec 'git "
         f"commit --amend --no-edit --reset-author --allow-empty' {c}~1), then run moxi "
         "loadout push again",
         f"a hit in a commit's message: reword the commit (git rebase -i --rebase-merges "
         f"{c}~1 and reword it, or git commit --amend when it is the newest), then run "
         "moxi loadout push again; revoke a real secret too",
         "a hit in a file's name: path N is the Nth name git show --diff-merges=first-parent "
         f"--no-renames --diff-filter=A --name-only --format= {c} lists; rename the file in "
         f"the commit that adds it (git rebase -i --rebase-merges {c}~1 and edit it, or git "
         "commit --amend when it is the newest), then run moxi loadout push again",
         *allow_lines(data, ("@path", NAME, fp("quillfeather")),
                      ("@author", NAME, fp("Quillfeather")),
                      ("@author", NAME, fp("quillfeather")),
                      ("@message", NAME, fp("quillfeather")))])
    assert "quillfeather" not in data["line"].casefold()
    named = run(world.work, "show", "--diff-merges=first-parent", "--no-renames",
                "--diff-filter=A", "--name-only", "--format=", bad).split()
    assert named[1] == "loadout/skills/quillfeather-notes/SKILL.md"


def test_a_merge_that_drops_a_name_keeps_its_place_as_a_gap(world, capsys):
    private_names("quillfeather")
    run(world.work, "checkout", "-q", "-b", "side")
    world.write("a-side.md", "from side\n")
    world.write("global.md", "Be brief.\nFrom side.\n")
    side = world.commit("side")
    run(world.work, "checkout", "-q", "main")
    world.write("main.md", "main\n")
    main = world.commit("main")
    done = subprocess.run(["git", "-C", str(world.work), "merge", "-q", "--no-ff",
                           "--no-commit", "side"], capture_output=True)
    assert done.returncode == 0, done.stderr
    world.write("quillfeather.md", "merge only\n")
    merge = world.commit("the merge")
    assert run(world.work, "rev-parse", "HEAD^1", "HEAD^2").split() == [main, side]
    m = merge[:12]
    code, data = pushed(capsys)
    # The merge adds a-side.md against its first parent alone: it is not the merge's own,
    # so its number stays empty and the merge's own new file is path 2.
    assert_refused(
        world, code, data,
        f"refused: not pushed: {m} path 2 {NAME}",
        [hit(merge, "@path", 2, NAME, fp("quillfeather"))],
        ["a hit in a file's name: path N is the Nth name git show --diff-merges=first-parent "
         f"--no-renames --diff-filter=A --name-only --format= {m} lists; rename the file in "
         f"the commit that adds it (git rebase -i --rebase-merges {m}~1 and edit it, or git "
         "commit --amend when it is the newest), then run moxi loadout push again",
         *allow_lines(data, ("@path", NAME, fp("quillfeather")))])
    named = run(world.work, "show", "--diff-merges=first-parent", "--no-renames",
                "--diff-filter=A", "--name-only", "--format=", merge).split()
    assert named == ["loadout/a-side.md", "loadout/quillfeather.md"]


def test_a_hit_in_the_root_commit_says_to_rewrite_from_the_root(world, capsys):
    secret = token(5)
    world.write("global.md", f"key {secret}\n")
    root = world.commit("start", amend=True)
    world.write("later.md", "later\n")
    world.commit("later")
    code, data = pushed(capsys)
    assert_refused(
        world, code, data,
        f"refused: not pushed: {root[:12]} loadout/global.md line 1 {CREDENTIAL}",
        [hit(root, "loadout/global.md", 1, CREDENTIAL, fp(secret))],
        [rewrite("--root"), *allow_lines(data, ("loadout/global.md", CREDENTIAL,
                                                fp(secret)))],
        roots=[root])


def test_a_latin_1_commit_is_judged_as_git_shows_it(world, capsys):
    private_names("gärtner")
    world.write("plain.md", "plain\n")
    bad = world.raw_commit("Gärtner Smith <g@example.invalid>".encode("latin-1"),
                           "über\n\nthe gärtner says\n".encode("latin-1"), b"ISO-8859-1")
    c = bad[:12]
    code, data = pushed(capsys)
    assert_refused(
        world, code, data,
        f"refused: not pushed: {c} author {NAME}; {c} committer {NAME}; {c} message line 3 "
        f"{NAME}",
        [hit(bad, "@author", 1, NAME, fp("Gärtner")),
         hit(bad, "@author", 2, NAME, fp("Gärtner")),
         hit(bad, "@message", 3, NAME, fp("gärtner"))],
        ["a hit in an author or committer line: set user.name and user.email to what may "
         "go out, rewrite those commits with it (git rebase --rebase-merges --exec 'git "
         f"commit --amend --no-edit --reset-author --allow-empty' {c}~1), then run moxi "
         "loadout push again",
         f"a hit in a commit's message: reword the commit (git rebase -i --rebase-merges "
         f"{c}~1 and reword it, or git commit --amend when it is the newest), then run "
         "moxi loadout push again; revoke a real secret too",
         *allow_lines(data, ("@author", NAME, fp("Gärtner")),
                      ("@message", NAME, fp("gärtner")))])


def test_a_commit_naming_an_unknown_encoding_is_judged_as_stored(world, capsys):
    private_names("gärtner")
    world.write("plain.md", "plain\n")
    # git can't convert from an encoding it doesn't know, so it shows the bytes as stored:
    # the UTF-8 name is found; the Latin-1 byte is no letter and finds nothing.
    bad = world.raw_commit("sample-user <s@example.invalid>".encode(),
                           "one gärtner\ntwo g".encode() + b"\xe4rtner\n",
                           b"x-no-such-encoding")
    c = bad[:12]
    code, data = pushed(capsys)
    assert_refused(
        world, code, data,
        f"refused: not pushed: {c} message line 1 {NAME}",
        [hit(bad, "@message", 1, NAME, fp("gärtner"))],
        [f"a hit in a commit's message: reword the commit (git rebase -i --rebase-merges "
         f"{c}~1 and reword it, or git commit --amend when it is the newest), then run "
         "moxi loadout push again; revoke a real secret too",
         *allow_lines(data, ("@message", NAME, fp("gärtner")))])


def test_a_hit_the_private_allowlist_keeps_is_pushed(world, capsys):
    secret = token(7)
    world.write("global.md", f"sample {secret}\n")
    world.commit("a sample")
    code, data = pushed(capsys)
    assert code == 3
    line = data["advice"][-1].strip()
    assert line.startswith(f"loadout/global.md\t{CREDENTIAL}\t{fp(secret)}\t")
    Path(data["allow_file"]).write_text(line.replace("<why it is no secret>", "a sample")
                                        + "\n", encoding="utf-8")
    code, data = pushed(capsys)
    assert (code, data["status"], data["line"]) == (0, "pushed",
                                                     "pushed 2 commits to origin main")
    assert (data["hits"], data["advice"]) == ([], [])
    assert world.remote_tip() == world.head()


# -- what a committer pass stages --------------------------------------------------------------

def test_a_staged_hit_in_a_line_and_in_a_name_and_none_elsewhere(world, capsys):
    private_names("quillfeather")
    secret, outside = token(9), token(10)
    world.write("global.md", "Be brief.\nAnd kind.\n")
    world.write("key.md", f"key {secret}\n")
    world.write("quillfeather.md", "plain\n")
    (world.work / "elsewhere.md").write_text(f"key {outside}\n", encoding="utf-8")
    code, data = pushed(capsys)
    # The changed global.md comes first in git's order; only the two new files count.
    assert_refused(
        world, code, data,
        f"refused: not pushed: staged loadout/key.md line 1 {CREDENTIAL}; staged path 2 "
        f"{NAME}",
        [hit(None, "loadout/key.md", 1, CREDENTIAL, fp(secret)),
         hit(None, "@path", 2, NAME, fp("quillfeather"))],
        ["a staged hit is in a file not yet committed: fix the file, then run moxi loadout "
         "push again",
         "a staged hit in a file's name (path N is the Nth new file under the loadout "
         "folder, in git's path order): rename the file, then run moxi loadout push again",
         *allow_lines(data, ("loadout/key.md", CREDENTIAL, fp(secret)),
                      ("@path", NAME, fp("quillfeather")))])
    assert outside not in json.dumps(data)
    assert world.head() == world.first
