"""What the git hooks' history keeps of the publishing pieces' refusals: the key of a
reason each piece declares, and never what was refused.

The pieces run through real git and repo's own runner, so the history folder
(`<git common dir>/moxi-repo/hook-history/`) is really written; each test reads every
file there as bytes. Planted credentials come from `token(seed)`, built at run time.
"""

from __future__ import annotations

import ast
import importlib
import inspect
import json
import re
from pathlib import Path

import pytest
from conftest import commit, git, public_repo, token, write_config

from moxi_publishing import approval, content, message, push

#: A session pointer, joined at run time so no file spells one whole.
POINTER = "0123abcd9" + "@" + "2026-01-02"
#: A private name of the person's own list, and the made-up words of a commit message.
PRIVATE = "zarvel" + "line"
WORDS = ("Quorbatin", "marvettes", "flumbrage")
#: The shape of a reason's key.
KEY = re.compile(r"[a-z][a-z0-9-]*")
#: Each piece's module and declaration.
PIECES = {
    "publishing/content": (content, content.CONTENT),
    "publishing/message": (message, message.MESSAGE),
    "publishing/push": (push, push.PUSH),
    "publishing/approval": (approval, approval.APPROVAL),
}


@pytest.fixture
def private(names) -> None:
    """secrets' private names: the made-up `PRIVATE` of the person's own list."""
    write_config("secrets", f'[private_names]\nwords = ["{PRIVATE}"]\n'
                            '[author]\nname = "operator"\nemail = "operator@example.test"\n')


def history_dir(repo: Path) -> Path:
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return Path(common.stdout.strip()) / "moxi-repo" / "hook-history"


def history_bytes(repo: Path) -> bytes:
    found = history_dir(repo)
    if not found.exists():
        return b""
    return b"".join(path.read_bytes() for path in sorted(found.rglob("*")) if path.is_file())


def records(repo: Path) -> list[dict]:
    return [json.loads(line) for line in history_bytes(repo).decode("utf-8").splitlines()
            if line.strip()]


def refusals(repo: Path, piece: str) -> list[dict]:
    return [r for r in records(repo) if r["piece"] == piece and r["ended"] == "refused"]


def absent(data: bytes, *texts: str) -> None:
    """Neither of `texts`, nor any run of six of its characters, is in `data`."""
    for text in texts:
        for start in range(max(1, len(text) - 5)):
            run = text[start:start + 6].encode("utf-8")
            assert run not in data, (run, data)


def reason_alone(record: dict, piece: str) -> None:
    """The record names a reason of the piece's declaration, and no file or line."""
    assert record["reason"] in PIECES[piece][1]["reasons"], record
    assert "file" not in record and "line" not in record, record


def planted_message(seed: int) -> str:
    return f"{WORDS[0]} {WORDS[1]}\n\n{WORDS[2]} {token(seed)}\n"


def commit_named(repo: Path, name: str, text: str, msg: str = "Add a file"):
    return commit(repo, msg, name=name, text=text)


def leave_unscanned(monkeypatch, where):
    """Make the fallback fail only on the text selected by `where`."""
    engine = importlib.import_module("moxi_secrets.engine")
    fallback = importlib.import_module("moxi_secrets.fallback")
    monkeypatch.setattr(engine, "_active", engine.python())

    def scan(text, sets, path, **kwargs):
        return {name: None if where(text.text, path) else [] for name in sets}

    monkeypatch.setattr(fallback, "scan", scan)


def assert_unscanned(outcome, reason: str) -> None:
    assert outcome.kind == "refuse"
    assert any("credentials/unscanned" in line for line in outcome.lines)
    assert outcome.reason == reason
    assert outcome.file is None and outcome.history_line is None


# -- the content piece ----------------------------------------------------------------------

def test_content_keeps_the_reason_alone_for_a_planted_credential(repo, names):
    public_repo(repo, "publishing/content")
    done = commit(repo, planted_message(30), name="conf/app.ini",
                  text=f"key = {token(31)}\n")
    assert done.returncode != 0
    git(repo, "reset", "-q", "--hard")
    done = commit_named(repo, f"docs/{token(32)}.md", "plain\n")
    assert done.returncode != 0
    found = refusals(repo, "publishing/content")
    assert [r["reason"] for r in found] == ["credential", "path-name"]
    for record in found:
        reason_alone(record, "publishing/content")
    absent(history_bytes(repo), token(30), token(31), token(32), *WORDS)


def test_content_keeps_the_reason_alone_for_a_provenance_text(repo, names):
    public_repo(repo, "publishing/content")
    assert commit(repo, "Add", text=f"see {POINTER} for why\n").returncode != 0
    [record] = refusals(repo, "publishing/content")
    assert record["reason"] == "provenance"
    reason_alone(record, "publishing/content")
    absent(history_bytes(repo), POINTER)


def test_content_keeps_no_private_name_of_the_persons_own_list(repo, private):
    public_repo(repo, "publishing/content")
    done = commit_named(repo, f"people/{PRIVATE}.md", f"met {PRIVATE}\n")
    assert done.returncode != 0
    git(repo, "reset", "-q", "--hard")
    done = commit_named(repo, "people/plain.md", f"{PRIVATE}\n")
    assert done.returncode != 0
    found = refusals(repo, "publishing/content")
    assert [r["reason"] for r in found] == ["path-name", "private-name"]
    for record in found:
        reason_alone(record, "publishing/content")
    absent(history_bytes(repo), PRIVATE)


def test_content_without_a_flag_names_no_flag(repo, names):
    from moxi_repo import api

    api.add(repo, "publishing/content")
    assert commit(repo, "Add").returncode != 0
    [record] = refusals(repo, "publishing/content")
    assert record["reason"] == "no-flag"


@pytest.mark.parametrize("path", ["plan.md", content.NAME_PATH])
def test_content_names_an_unscanned_line_or_path(repo, names, monkeypatch, path):
    from moxi_repo.api import HookContext

    public_repo(repo, "publishing/content")
    (repo / "plan.md").write_text("plain text\n", encoding="utf-8")
    git(repo, "add", "plan.md")
    monkeypatch.chdir(repo)
    leave_unscanned(monkeypatch, lambda text, at_path: at_path == path)
    assert_unscanned(content.pre_commit(HookContext("pre-commit")), "unscannable")


# -- the message piece ----------------------------------------------------------------------

@pytest.mark.parametrize(("text", "reason"), [
    (None, "credential"),
    (f"Add\n\nsee {POINTER}\n", "provenance"),
    (f"Add notes from {PRIVATE}\n", "private-name"),
])
def test_message_keeps_the_reason_alone(repo, private, text, reason):
    public_repo(repo, "publishing/message")
    done = commit(repo, text if text is not None else planted_message(33))
    assert done.returncode != 0
    [record] = refusals(repo, "publishing/message")
    assert record["reason"] == reason
    reason_alone(record, "publishing/message")
    absent(history_bytes(repo), token(33), POINTER, PRIVATE, *WORDS)


def test_message_without_a_flag_names_no_flag(repo, names):
    from moxi_repo import api

    api.add(repo, "publishing/message")
    assert commit(repo, "Add").returncode != 0
    [record] = refusals(repo, "publishing/message")
    assert record["reason"] == "no-flag"


def test_message_names_an_unscanned_message(repo, names, monkeypatch, tmp_path):
    from moxi_repo.api import HookContext

    public_repo(repo, "publishing/message")
    message_file = tmp_path / "message.txt"
    message_file.write_text("Add a note\n", encoding="utf-8")
    monkeypatch.chdir(repo)
    leave_unscanned(monkeypatch, lambda text, path: "Add a note" in text)
    outcome = message.commit_msg(HookContext("commit-msg", args=(str(message_file),)))
    assert_unscanned(outcome, "unchecked")


# -- the push piece -------------------------------------------------------------------------

@pytest.fixture
def pub(repo, private, remote):
    return public_repo(repo, "publishing/push", sets=("main=main",))


def pushed(repo: Path, *args: str, env=None):
    return git(repo, "push", "-q", *args, check=False, env=env)


def test_push_keeps_the_reason_alone_for_planted_credentials(pub):
    commit(pub, "Add a key", name="conf/app.ini", text=f"key = {token(34)}\n")
    assert pushed(pub, "origin", "main").returncode != 0
    git(pub, "reset", "-q", "--hard", "origin/main")
    commit_named(pub, f"docs/{token(35)}.md", "plain\n")
    assert pushed(pub, "origin", "main").returncode != 0
    git(pub, "reset", "-q", "--hard", "origin/main")
    commit(pub, planted_message(36))
    assert pushed(pub, "origin", "main").returncode != 0
    found = refusals(pub, "publishing/push")
    assert [r["reason"] for r in found] == ["content", "content", "message"]
    for record in found:
        reason_alone(record, "publishing/push")
    absent(history_bytes(pub), token(34), token(35), token(36), *WORDS)


def test_push_keeps_no_private_name_of_a_file_or_a_branch(pub):
    commit_named(pub, f"people/{PRIVATE}.md", f"met {PRIVATE}\n")
    assert pushed(pub, "origin", "main").returncode != 0
    git(pub, "reset", "-q", "--hard", "origin/main")
    assert pushed(pub, "origin", f"main:refs/heads/{PRIVATE}").returncode != 0
    found = refusals(pub, "publishing/push")
    assert [r["reason"] for r in found] == ["content", "ref-name"]
    for record in found:
        reason_alone(record, "publishing/push")
    absent(history_bytes(pub), PRIVATE)


def test_push_names_the_rule_a_ref_broke(pub):
    commit(pub, "Add")
    assert pushed(pub, "origin", "main").returncode == 0
    git(pub, "reset", "-q", "--hard", "HEAD~1")
    commit(pub, "Other")
    assert pushed(pub, "-f", "origin", "main").returncode != 0
    [record] = refusals(pub, "publishing/push")
    assert record["reason"] == "rewrite"
    reason_alone(record, "publishing/push")


@pytest.mark.parametrize("path", [push.REF_PATH, push.AUTHOR_PATH, None, "plan.md",
                                 content.NAME_PATH, "README.md"])
def test_push_names_an_unscanned_input(pub, remote, monkeypatch, path):
    from moxi_repo.api import HookContext

    assert commit_named(pub, "plan.md", "plain text\n").returncode == 0
    head = git(pub, "rev-parse", "HEAD").stdout.strip()
    old = git(pub, "rev-parse", "origin/main").stdout.strip()
    update = f"refs/heads/main {head} refs/heads/main {old}\n"
    monkeypatch.chdir(pub)
    leave_unscanned(monkeypatch, lambda text, at_path: at_path == path)
    outcome = push.pre_push(HookContext("pre-push", args=("origin", str(remote)),
                                        settings={"main": ["main"]}, stdin=update.encode()))
    assert_unscanned(outcome, "unchecked")


# -- the approval piece ---------------------------------------------------------------------

def test_approval_keeps_the_reason_alone_and_never_the_word(repo, private, remote):
    approval.enable(repo, ["main"])
    commit_named(repo, f"docs/{token(37)}.md", f"key = {token(38)}\n",
                 msg=planted_message(39))
    agent = {"CLAUDECODE": "1"}
    done = git(repo, "push", "-q", "origin", "main", check=False,
               env={**agent, push.WORD_ENV: ""})
    assert done.returncode != 0
    done = git(repo, "push", "-q", "origin", "main", check=False,
               env={**agent, push.WORD_ENV: f"{token(40)} {WORDS[0]}"})
    assert done.returncode != 0
    found = refusals(repo, "publishing/approval")
    assert [r["reason"] for r in found] == ["no-word", "word-pattern"]
    for record in found:
        reason_alone(record, "publishing/approval")
    absent(history_bytes(repo), *(token(n) for n in range(37, 41)), *WORDS)


# -- every refusal names a declared reason --------------------------------------------------

#: The one computed `reason=` each module passes, which carries a key worked out above it.
COMPUTED = {
    content: {"refused[0][0]"},
    message: {"judged.reasons[0]"},
    push: {"push.keys[0]"},
    approval: {"reason"},
}
#: The functions whose string constants are the keys a computed reason can carry.
PRODUCERS = {
    content: ("_judge_reasons", "_secret_reason"),
    message: ("judge",),
    push: (),
    approval: ("_judge_reason",),
}


def _tree(module) -> ast.Module:
    return ast.parse(inspect.getsource(module))


def _refusal_reasons(tree) -> tuple[set[str], set[str]]:
    """(the constant keys of every `refuse(...)`, the source of each computed one);
    asserts every such call passes a `reason`."""
    constants, computed = set(), set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "refuse"):
            continue
        given = [kw.value for kw in node.keywords if kw.arg == "reason"]
        assert given, f"line {node.lineno}: a refusal without a reason"
        if isinstance(given[0], ast.Constant):
            constants.add(given[0].value)
        else:
            computed.add(ast.unparse(given[0]))
    return constants, computed


def _produced(tree, module) -> set[str]:
    """The keys a computed reason can carry: in push, the first argument of each `add`;
    elsewhere, the key-shaped strings of the producer functions' tuples, conditional
    expressions and returns."""
    out = set()
    for node in ast.walk(tree):
        if (module is push and isinstance(node, ast.Call) and isinstance(
                node.func, ast.Attribute) and node.func.attr == "add" and node.args):
            key = node.args[0]
            values = [key.body, key.orelse] if isinstance(key, ast.IfExp) else [key]
            out.update(value.value for value in values if isinstance(value, ast.Constant))
        if isinstance(node, ast.FunctionDef) and node.name in PRODUCERS[module]:
            for inner in ast.walk(node):
                values = []
                if isinstance(inner, ast.Tuple):
                    values = inner.elts
                elif isinstance(inner, ast.IfExp):
                    values = [inner.body, inner.orelse]
                elif isinstance(inner, ast.Return) and inner.value is not None:
                    values = [inner.value]
                elif isinstance(inner, ast.Assign):
                    values = [inner.value]
                out |= {v.value for v in values if isinstance(v, ast.Constant)
                        and isinstance(v.value, str) and KEY.fullmatch(v.value)}
    return out


def _calls(tree, name: str) -> bool:
    return any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
               and node.func.id == name for node in ast.walk(tree))


@pytest.mark.parametrize("piece", sorted(PIECES))
def test_every_refusal_names_a_declared_reason_and_every_reason_is_used(piece):
    module, declared = PIECES[piece]
    tree = _tree(module)
    constants, computed = _refusal_reasons(tree)
    assert computed == COMPUTED[module]
    produced = _produced(tree, module)
    used = constants | produced | ({"no-flag"} if _calls(tree, "no_flag") else set())
    assert used <= set(declared["reasons"]), used - set(declared["reasons"])
    assert set(declared["reasons"]) <= used, set(declared["reasons"]) - used


def test_no_flag_names_its_shared_reason():
    constants, computed = _refusal_reasons(ast.parse(inspect.getsource(message.no_flag)))
    assert (constants, computed) == ({"no-flag"}, set())
    for piece in ("publishing/content", "publishing/message", "publishing/push"):
        assert "no-flag" in PIECES[piece][1]["reasons"]


def test_moxi_repo_takes_every_declaration():
    from moxi_repo import api

    found = api.available()
    taken = {piece["id"]: piece for piece in found["pieces"]}
    for piece, (_, declared) in PIECES.items():
        assert piece not in found["refused"], found["refused"].get(piece)
        assert taken[piece]["reasons"] == declared["reasons"]
