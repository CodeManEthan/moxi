"""What each of publishing's secrets scans refuses, masks and allows, line for line: the
content pre-commit gate, the push gate's content, commit, header and message judges, and
`moxi publishing scan --from` with and without `--ci`. Each test feeds a fixed input and
holds the exact lines printed, so a change to where the scans read their material from
shows here as a changed line."""

from __future__ import annotations

import pytest
from conftest import commit, fingerprint, git, public_repo, token, write_config

from moxi_publishing import cli

CONTENT = "publishing/content"
PUSH = "publishing/push"
#: A session pointer, joined at run time so no file spells one whole.
POINTER = "0123abcd9" + "@" + "2026-01-02"
#: The identity of the repo's own commits, as the `names` fixture sets it.
OWN = "operator <operator@example.test> 1700000000 +0000"
NEXT_STEP = ("Nothing was committed. Take those out and commit again; or, where one is "
             "meant to stand, allow it: a credential in .secrets-allow, a provenance text "
             "in .residue-allow (stage the file you change), a private name in "
             "secrets-allow-private in the repo's git directory.")


def stage(repo, name, text):
    """Write `text` to `name` as UTF-8 with LF line ends on every system, and stage it."""
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    git(repo, "add", "--", name)


def made(repo, message, name, text):
    """`stage` `text` at `name`, then commit it with `message`."""
    stage(repo, name, text)
    git(repo, "commit", "-q", "-m", message)


def allow_line(path, which, match):
    return "\t".join((path, which, match, "2026-01-02", "made-up reason")) + "\n"


def head(repo, rev="HEAD"):
    return git(repo, "rev-parse", rev).stdout.strip()


def refusal(done, piece: str, opening: str) -> list[str]:
    """The lines a refused hook printed under its opening line, in order."""
    assert done.returncode != 0, done.stderr
    lines = done.stderr.splitlines()
    first = f"repo: {piece} refused by {opening}"
    assert first in lines, (first, done.stderr)
    out = []
    for line in lines[lines.index(first) + 1:]:
        if not line.startswith("  "):
            break
        out.append(line[2:])
    return out


def commit_refusal(done) -> list[str]:
    out = refusal(done, "pre-commit", f"{CONTENT}: this repo keeps a clean history, and "
                                      "what this commit adds can't be published:")
    assert out[-1] == NEXT_STEP
    return out[:-1]


def push_refusal(done) -> list[str]:
    out = refusal(done, "pre-push", f"{PUSH}: this repo is public, and this push can't go:")
    assert out[-1] == "Nothing was pushed."
    return out[:-1]


def push(repo, *args):
    return git(repo, "push", "-q", "origin", *args, check=False)


def craft(repo, extra: str, message: str, *, author: str = OWN) -> str:
    """A commit on HEAD's tree whose headers after `committer` are `extra` (each line
    ending in a newline), with `message`; main moves to it."""
    body = (f"tree {head(repo, 'HEAD^{tree}')}\nparent {head(repo)}\n"
            f"author {author}\ncommitter {OWN}\n{extra}\n{message}")
    # From a file written as bytes: a text pipe would end each line in CRLF on Windows.
    path = repo.parent / "commit-object"
    path.write_bytes(body.encode("utf-8"))
    sha = git(repo, "hash-object", "-t", "commit", "-w", str(path)).stdout.strip()
    git(repo, "update-ref", "refs/heads/main", sha)
    return sha


@pytest.fixture
def staged_repo(repo, names):
    return public_repo(repo, CONTENT)


@pytest.fixture
def pushed_repo(repo, names, remote):
    return public_repo(repo, PUSH, sets=("main=main",))


# -- pub-precommit: the content pre-commit gate ---------------------------------------------

def test_precommit_refuses_a_credential_a_name_and_a_provenance_line(staged_repo):
    value = token(41)
    stage(staged_repo, "README.md", f"proj-a\nkey = {value}\n")
    stage(staged_repo, "docs/café bobsecret.md", "plain\n")
    stage(staged_repo, "notes/n.md", f"see {POINTER} key {value}\n")
    stage(staged_repo, "z.md", "ask bob@private.example.test\n")
    done = git(staged_repo, "commit", "-q", "-m", "Add", check=False)
    assert commit_refusal(done) == [
        "README.md:2: credentials/github-pat",
        "docs/café [private-name].md (path name): private-names/private-name",
        "notes/n.md:1: credentials/github-pat",
        f"notes/n.md:1: session-pointer: see {POINTER} key [github-pat]",
        "z.md:1: private-names/private-email",
    ]
    assert value not in done.stderr and "bobsecret" not in done.stderr


def test_precommit_lets_an_allowed_credential_and_residue_text_through(staged_repo):
    value = token(42)
    stage(staged_repo, ".secrets-allow",
          allow_line("a.ini", "credentials/*", fingerprint(value)))
    stage(staged_repo, ".residue-allow", f"a.ini\t{POINTER}\tmade-up reason\n")
    stage(staged_repo, "a.ini", f"key = {value}\nsee {POINTER}\n")
    stage(staged_repo, "b.ini", f"key = {value}\nsee {POINTER}\n")
    done = git(staged_repo, "commit", "-q", "-m", "Add", check=False)
    assert commit_refusal(done) == [
        "b.ini:1: credentials/github-pat",
        f"b.ini:2: session-pointer: see {POINTER}",
    ]
    git(staged_repo, "rm", "-q", "--cached", "b.ini")
    assert git(staged_repo, "commit", "-q", "-m", "Add", check=False).returncode == 0


def test_precommit_in_a_merge_judges_only_what_each_parent_lacks(repo, names):
    stage(repo, "doc.md", "base\n")
    git(repo, "commit", "-q", "-m", "Base")
    git(repo, "switch", "-q", "-c", "side")
    stage(repo, "doc.md", "base\nside names bobsecret\n")
    stage(repo, "side-bobsecret.md", "from the side\n")
    git(repo, "commit", "-q", "-m", "Side")
    git(repo, "switch", "-q", "main")
    stage(repo, "main.md", "main\n")
    git(repo, "commit", "-q", "-m", "Main")
    public_repo(repo, CONTENT)
    git(repo, "merge", "-q", "--no-commit", "--no-ff", "side")
    stage(repo, "doc.md", "base\nside names bobsecret\nresolved by laterword\n")
    write_config("secrets", '[private_names]\nwords = ["bobsecret", "laterword"]\n'
                            '[author]\nname = "operator"\n'
                            'email = "operator@example.test"\n')
    done = git(repo, "commit", "-q", "--no-edit", check=False)
    assert commit_refusal(done) == ["doc.md:3: private-names/private-name"]


# -- pub-content: the push gate's added lines and new names ---------------------------------

def test_push_content_reads_each_commits_own_allowlist(pushed_repo):
    value = token(43)
    made(pushed_repo, "Add a key", "a.ini", f"key = {value}\n")
    without = head(pushed_repo)
    stage(pushed_repo, ".secrets-allow",
          allow_line("a.ini", "credentials/*", fingerprint(value)))
    made(pushed_repo, "Add it again", "a.ini", f"key = {value}\nkey2 = {value}\n")
    made(pushed_repo, "Add a name", "docs/bobsecret notes.md", "plain\n")
    named = head(pushed_repo)
    done = push(pushed_repo, "main")
    # The commits a push sends are judged newest first.
    assert push_refusal(done) == [
        f"{named[:12]} docs/[private-name] notes.md (path name): "
        "private-names/private-name",
        f"{without[:12]} a.ini:1: credentials/github-pat",
    ]
    assert value not in done.stderr and "bobsecret" not in done.stderr
    git(pushed_repo, "reset", "-q", "--hard", "HEAD~3")
    stage(pushed_repo, ".secrets-allow",
          allow_line("a.ini", "credentials/*", fingerprint(value)))
    made(pushed_repo, "Add with its allowance", "a.ini", f"key = {value}\n")
    assert push(pushed_repo, "main").returncode == 0


def test_push_content_reads_a_merge_by_what_it_adds_against_every_parent(pushed_repo):
    made(pushed_repo, "Base", "doc.md", "base\n")
    git(pushed_repo, "switch", "-q", "-c", "side")
    stage(pushed_repo, "doc.md", "base\nside names bobsecret\n")
    made(pushed_repo, "Side", "side-bobsecret.md", f"see {POINTER}\n")
    side = head(pushed_repo)
    git(pushed_repo, "switch", "-q", "main")
    made(pushed_repo, "Main", "main.md", "main\n")
    git(pushed_repo, "merge", "-q", "--no-commit", "--no-ff", "side")
    stage(pushed_repo, "doc.md",
          "base\nside names bobsecret\nresolved by bob@private.example.test\n")
    git(pushed_repo, "commit", "-q", "--no-edit")
    merge = head(pushed_repo)
    # A path in a file's line is printed as it is, as it is today.
    assert push_refusal(push(pushed_repo, "main")) == [
        f"{merge[:12]} doc.md:3: private-names/private-email",
        f"{side[:12]} doc.md:2: private-names/private-name",
        f"{side[:12]} side-[private-name].md (path name): private-names/private-name",
        f"{side[:12]} side-bobsecret.md:1: session-pointer: see {POINTER}",
    ]


# -- pub-commits and pub-message: the push gate's messages ----------------------------------

def test_push_message_masks_a_credential_in_a_provenance_line(pushed_repo):
    value = token(44)
    commit(pushed_repo, f"Add\n\nsee {POINTER} key {value}\nnamed for bobsecret\n")
    sha = head(pushed_repo)
    done = push(pushed_repo, "main")
    assert push_refusal(done) == [
        f"{sha[:12]} message line 3, session-pointer: see {POINTER} key [github-pat]",
        f"{sha[:12]} message line 3, credentials/github-pat",
        f"{sha[:12]} message line 4, private-names/private-name",
    ]
    assert value not in done.stderr and "bobsecret" not in done.stderr


def test_push_message_trailers_and_commit_rules(repo, names, remote):
    public_repo(repo, PUSH, "repo/commit-rules",
                sets=("main=main", "refused-trailer=Round"))
    git(repo, "config", "moxi-repo.piece.publishing/message.pass-trailer", "Commit-Check")
    git(repo, "config", "moxi-repo.piece.publishing/message.drop-trailer", "Claude-Session")
    commit(repo, f"Add\n\nBody.\n\nCommit-Check: {POINTER}\n", flags=("--no-verify",))
    passed_key = head(repo)
    commit(repo, "More\n\nBody.\n\nClaude-Session: abc\nRound: proj-a/one\n",
           flags=("--no-verify",))
    dropped_key = head(repo)
    alice = {"GIT_COMMITTER_NAME": "alice", "GIT_COMMITTER_EMAIL": "alice@example.test"}
    commit(repo, f"Theirs\n\nBody.\n\nCommit-Check: {POINTER}\n", flags=("--no-verify",),
           env=alice)
    theirs = head(repo)
    # The pass-trailer line's pointer is no provenance hit; a foreign commit's leftover
    # key passes.
    out = push_refusal(push(repo, "main"))
    assert out == [
        f"{dropped_key[:12]} message line 5: Claude-Session is still there, so a "
        "commit-msg hook didn't run on this commit; reword it",
        f"{dropped_key[:12]} message: refused trailer: line 6 has Round, which this repo "
        "refuses; remove it",
        f"{passed_key[:12]} message line 5: Commit-Check is still there, so a commit-msg "
        "hook didn't run on this commit; reword it",
    ]
    assert not any(line.startswith(theirs[:12]) for line in out)


# -- pub-headers: every header but tree and parent, no allowlist ----------------------------

def test_push_headers_judge_a_signature_and_a_merged_tags_message(pushed_repo):
    tag = (f"mergetag object {head(pushed_repo)}\n type commit\n tag docs/a\n"
           f" tagger {OWN}\n \n see {POINTER}\n")
    signature = ("gpgsig -----BEGIN SSH SIGNATURE-----\n signed for bobsecret\n"
                 " -----END SSH SIGNATURE-----\n")
    sha = craft(pushed_repo, tag + signature, "Merge\n")
    done = push(pushed_repo, "main")
    assert push_refusal(done) == [
        f"{sha[:12]} mergetag message line 1, session-pointer: see {POINTER}",
        f"{sha[:12]} gpgsig header: private-names/private-name",
    ]
    assert "bobsecret" not in done.stderr


def test_push_headers_and_messages_take_no_allowlist(pushed_repo):
    value = token(45)
    stage(pushed_repo, ".secrets-allow", allow_line("*", "credentials/*", fingerprint(value)))
    made(pushed_repo, "Allow", "a.ini", f"key = {value}\n")
    sha = craft(pushed_repo, f"x-note {value}\n", f"Add\n\nkey {value}\n",
                author="carol <carol@example.test> 1700000000 +0000")
    done = push(pushed_repo, "main")
    assert push_refusal(done) == [
        f"{sha[:12]} x-note header: credentials/github-pat",
        f"{sha[:12]} message line 3, credentials/github-pat",
    ]
    assert value not in done.stderr


def test_push_headers_read_an_encoded_commit_as_stored(pushed_repo):
    sha = craft(pushed_repo, "encoding ISO-8859-1\n", "Add\n\nnamed for bobsecret\n",
                author="bobsecret <bob@example.test> 1700000000 +0000")
    assert push_refusal(push(pushed_repo, "main")) == [
        f"{sha[:12]} author header: private-names/private-name",
        f"{sha[:12]} message line 3, private-names/private-name",
    ]


# -- pub-history and pub-ci: moxi publishing scan --from -------------------------------------

def scan(capsys, *args):
    code = cli.main(["scan", *args])
    out = capsys.readouterr()
    return code, out.out.splitlines(), out.err


@pytest.fixture
def history(repo, names):
    base = head(repo)
    value = token(46)
    git(repo, "commit", "-q", "--allow-empty", "-m", "Add",
        "-m", f"see {POINTER} key {value}", env={"GIT_AUTHOR_NAME": "bobsecret"})
    first = head(repo)
    git(repo, "commit", "-q", "--allow-empty", "-m", f"More\n\nkey {value}\nbobsecret")
    return repo, base, first, head(repo), value


def test_scan_from_reads_each_commits_headers_and_message(history, capsys):
    repo, base, first, second, value = history
    code, out, err = scan(capsys, str(repo), "--from", base)
    assert code == 3
    assert out == [
        f"{second[:12]} message line 3, credentials/github-pat",
        f"{second[:12]} message line 4, private-names/private-name",
        f"{first[:12]} author header: private-names/private-name",
        f"{first[:12]} message line 3, session-pointer: see {POINTER} key [github-pat]",
        f"{first[:12]} message line 3, credentials/github-pat",
    ]
    assert err == "moxi publishing: 5 hit(s) a public repo can't hold\n"
    assert value not in "\n".join(out) + err and "bobsecret" not in "\n".join(out) + err


def test_scan_from_with_ci_masks_and_scans_credentials_only(history, capsys):
    repo, base, first, second, value = history
    code, out, err = scan(capsys, str(repo), "--from", base, "--ci")
    assert code == 3
    assert out == [
        f"{second[:12]} message line 3, credentials/github-pat",
        f"{first[:12]} message line 3, session-pointer: see {POINTER} key [github-pat]",
        f"{first[:12]} message line 3, credentials/github-pat",
    ]
    assert err == "moxi publishing: 3 hit(s) a public repo can't hold\n"
    assert value not in "\n".join(out) + err
    assert scan(capsys, str(repo), "--from", second, "--ci")[:2] == (0, [])
