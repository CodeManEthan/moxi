"""What the git hooks' history keeps of the two gates' refusals: a reason each gate
declares, a file and a line naming the rule only when the secret is in one file's
content, and never what was refused.

The gates run through real git and repo's own runner, so the history folder
(`<git common dir>/moxi-repo/hook-history/`) is really written; each test reads every
file there as bytes. Planted credentials come from `token(seed)`, built at run time.
"""

from __future__ import annotations

import ast
import inspect
import json
import sys
from pathlib import Path

import pytest

from moxi_notes import gates, gitpieces

from gate_kit import break_private_names, notes_repo, private_names, sh, token, write
from notes_kit import configure, git_env

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="git hooks through POSIX sh; the Windows run is owed")

GATE, PUSH = "notes/secret-gate", "notes/push-gate"
RULE = "credentials/github-pat"
#: A private name of the person's own list, and the made-up words of a commit message.
PRIVATE = "zarvel" + "line"
WORDS = ("Quorbatin", "marvettes", "flumbrage")


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    git_env(tmp_path, monkeypatch)


@pytest.fixture
def root() -> Path:
    return notes_repo(GATE)


@pytest.fixture
def pushing(tmp_path) -> Path:
    root = notes_repo(PUSH)
    remote = tmp_path / "remote.git"
    sh(tmp_path, "init", "-q", "--bare", str(remote))
    sh(root, "remote", "add", "origin", str(remote))
    sh(root, "push", "-q", "origin", "main")
    return root


def history_bytes(root: Path) -> bytes:
    common = sh(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    found = Path(common.stdout.strip()) / "moxi-repo" / "hook-history"
    if not found.exists():
        return b""
    return b"".join(path.read_bytes() for path in sorted(found.rglob("*")) if path.is_file())


def refusals(root: Path, piece: str) -> list[dict]:
    lines = history_bytes(root).decode("utf-8").splitlines()
    return [r for r in map(json.loads, filter(str.strip, lines))
            if r["piece"] == piece and r["ended"] == "refused"]


def absent(data: bytes, *texts: str) -> None:
    """Neither of `texts`, nor any run of six of its characters, is in `data`."""
    for text in texts:
        for start in range(max(1, len(text) - 5)):
            run = text[start:start + 6].encode("utf-8")
            assert run not in data, (run, data)


def reason_alone(record: dict, reason: str) -> None:
    assert record["reason"] == reason, record
    assert "file" not in record and "line" not in record, record


def secret(seed: int) -> str:
    return f"intro\nkey = {token(seed)}\n"


def message(seed: int) -> str:
    return f"{WORDS[0]} {WORDS[1]}\n\n{WORDS[2]} {token(seed)}\n"


def commit(root: Path, *names: str, msg: str = "hand", env: dict | None = None):
    sh(root, "add", "--", *names)
    return sh(root, "commit", "-q", "-m", msg, env=env, check=False)


# -- the pre-commit gate --------------------------------------------------------------------

def test_one_file_with_a_secret_keeps_the_reason_the_file_and_the_rule(root):
    write(root, "plan.md", secret(41))
    assert commit(root, "plan.md", msg=message(42)).returncode != 0
    [record] = refusals(root, GATE)
    assert record["reason"] == "secret"
    assert record["file"] == "plan.md"
    assert record["line"] == f"plan.md adds a {RULE}"
    absent(history_bytes(root), token(41), token(42), *WORDS)


def test_two_files_keep_the_first_ones_line_and_no_file(root):
    write(root, "a.md", secret(43))
    write(root, "b.md", secret(44))
    assert commit(root, "a.md", "b.md").returncode != 0
    [record] = refusals(root, GATE)
    assert record["reason"] == "secret" and "file" not in record
    assert record["line"] == f"a.md adds a {RULE}, and 1 more"
    absent(history_bytes(root), token(43), token(44))


def test_a_finding_of_a_files_name_keeps_the_reason_alone(root):
    write(root, "keys/alpha.p12", "anything\n")
    assert commit(root, "keys/alpha.p12").returncode != 0
    [record] = refusals(root, GATE)
    reason_alone(record, "secret")


def test_a_credential_in_the_name_of_a_file_with_a_secret_keeps_the_reason_alone(root):
    name = f"{token(45)}.md"
    write(root, name, secret(46))
    assert commit(root, name).returncode != 0
    [record] = refusals(root, GATE)
    reason_alone(record, "secret")
    absent(history_bytes(root), token(45), token(46))


def test_a_private_name_of_the_persons_own_list_is_never_kept(root):
    private_names(PRIVATE)
    name = f"people/{PRIVATE}.md"
    write(root, name, f"{PRIVATE}\n")
    assert commit(root, name).returncode != 0
    write(root, "plain.md", f"{PRIVATE}\n")
    sh(root, "rm", "-q", "--cached", name)
    assert commit(root, "plain.md").returncode != 0
    first, second = refusals(root, GATE)
    reason_alone(first, "secret")
    assert second["reason"] == "secret" and second["file"] == "plain.md"
    assert second["line"] == "plain.md adds a private-names/private-name"
    absent(history_bytes(root), PRIVATE)


def test_a_refusal_under_redact_keeps_the_file_and_the_rule(root):
    configure(action="redact")
    write(root, "plan.md", secret(47))
    write(root, "clean.md", "fine\n")
    assert commit(root, "plan.md", "clean.md").returncode != 0
    [record] = refusals(root, GATE)
    assert (record["reason"], record["file"]) == ("secret", "plan.md")
    absent(history_bytes(root), token(47))


def test_a_set_that_cant_run_names_its_reason(root):
    break_private_names()
    write(root, "clean.md", "fine\n")
    assert commit(root, "clean.md").returncode != 0
    [record] = refusals(root, GATE)
    reason_alone(record, "set-unavailable")


# -- the push gate --------------------------------------------------------------------------

def add_commit(root: Path, name: str, text: str, *, msg: str = "add",
               env: dict | None = None) -> None:
    write(root, name, text)
    sh(root, "add", "-A")
    sh(root, "commit", "-q", "-m", msg, env=env)


def push(root: Path):
    return sh(root, "push", "-q", "origin", "main", check=False)


def undo(root: Path) -> None:
    sh(root, "reset", "-q", "--hard", "origin/main")


def test_a_push_of_one_files_secret_keeps_the_file_and_the_rule(pushing):
    add_commit(pushing, "plan.md", secret(48))
    assert push(pushing).returncode != 0
    [record] = refusals(pushing, PUSH)
    assert record["reason"] == "secret" and record["file"] == "plan.md"
    assert record["line"] == f"plan.md adds a {RULE}"
    absent(history_bytes(pushing), token(48))


def test_a_push_keeps_the_reason_alone_for_a_message_a_name_and_an_author(pushing):
    add_commit(pushing, "clean.md", "fine\n", msg=message(49))
    assert push(pushing).returncode != 0
    undo(pushing)
    add_commit(pushing, f"{token(50)}.md", "fine\n")
    assert push(pushing).returncode != 0
    undo(pushing)
    add_commit(pushing, f"{token(51)}.md", secret(52))
    assert push(pushing).returncode != 0
    undo(pushing)
    private_names(PRIVATE)
    add_commit(pushing, "other.md", "fine\n", env={"GIT_AUTHOR_NAME": PRIVATE})
    assert push(pushing).returncode != 0
    undo(pushing)
    add_commit(pushing, f"people/{PRIVATE}.md", f"{PRIVATE}\n")
    assert push(pushing).returncode != 0
    found = refusals(pushing, PUSH)
    assert len(found) == 5
    for record in found:
        reason_alone(record, "secret")
    absent(history_bytes(pushing), *(token(n) for n in range(49, 53)), PRIVATE, *WORDS)


# -- every refusal names a declared reason --------------------------------------------------

#: Which gate each function of `gates` refuses for.
FOR = {
    "_judge": (GATE, PUSH),
    "_judge_pushed": (PUSH,),
    "_leave_out": (GATE,),
    "_pushed": (PUSH,),
    "_setup": (GATE, PUSH),
    "pre_commit": (GATE,),
    "pre_push": (PUSH,),
}
DECLARED = {GATE: gitpieces.SECRET_GATE["reasons"], PUSH: gitpieces.PUSH_GATE["reasons"]}


def _reasons_by_gate() -> dict[str, set[str]]:
    """The constant reason of every `refuse(...)` and `_Refusal(...)` in `gates`, by the
    gate its function refuses for; asserts each passes a reason, and that the one computed
    reason is a caught `_Refusal`'s."""
    used: dict[str, set[str]] = {GATE: set(), PUSH: set()}
    tree = ast.parse(inspect.getsource(gates))
    for func in tree.body:
        if not isinstance(func, ast.FunctionDef):
            continue
        for node in ast.walk(func):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(
                node.func, "id", None)
            if name not in ("refuse", "_Refusal"):
                continue
            given = [kw.value for kw in node.keywords if kw.arg == "reason"]
            assert given, f"line {node.lineno}: a refusal without a reason"
            assert func.name in FOR, f"{func.name} refuses for no gate this test knows"
            if isinstance(given[0], ast.Constant):
                for gate in FOR[func.name]:
                    used[gate].add(given[0].value)
            else:
                assert ast.unparse(given[0]) == "exc.reason", node.lineno
    return used


def test_every_refusal_names_a_declared_reason_and_every_reason_is_used():
    used = _reasons_by_gate()
    for gate, declared in DECLARED.items():
        assert used[gate] == set(declared), (gate, used[gate] ^ set(declared))


def test_moxi_repo_takes_both_declarations():
    from moxi_repo import api

    found = api.available()
    taken = {piece["id"]: piece for piece in found["pieces"]}
    for piece, declared in DECLARED.items():
        assert piece not in found["refused"], found["refused"].get(piece)
        assert taken[piece]["reasons"] == declared
