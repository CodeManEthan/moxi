"""What the git hooks' history keeps of the two gates' refusals: a reason each gate
declares, a line naming the rule for a safely named file, and the file when only one
is involved. The history keeps none of what the gates refused.

The gates run through real git and repo's own runner, so the history folder
(`<git common dir>/moxi-repo/hook-history/`) is really written; each test reads every
file there as bytes. Planted credentials come from `token(seed)`, built at run time.
"""

from __future__ import annotations

import ast
import importlib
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
SSN = "-".join(("123", "45", "6789"))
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
    write(root, "plan.md", token(41))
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


def test_history_wording_cannot_repeat_a_refused_value(root):
    value = "plan.md adds a"
    private_names(value)
    write(root, "plan.md", f"entry {value}\n")
    done = commit(root, "plan.md")
    assert done.returncode != 0 and "private-names/private-name" in done.stderr
    assert value.encode() not in history_bytes(root)
    [record] = refusals(root, GATE)
    reason_alone(record, "secret")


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
    add_commit(pushing, "plan.md", token(48))
    assert push(pushing).returncode != 0
    [record] = refusals(pushing, PUSH)
    assert record["reason"] == "secret" and record["file"] == "plan.md"
    assert record["line"] == f"plan.md adds a {RULE}"
    absent(history_bytes(pushing), token(48))


def test_a_push_of_two_files_keeps_the_first_line_without_a_file(pushing):
    add_commit(pushing, "b.md", secret(53))
    add_commit(pushing, "a.md", secret(54))
    assert push(pushing).returncode != 0
    [record] = refusals(pushing, PUSH)
    assert record["reason"] == "secret" and "file" not in record
    assert record["line"] == f"a.md adds a {RULE}, and 1 more"
    absent(history_bytes(pushing), token(53), token(54))


@pytest.mark.parametrize("piece", [GATE, PUSH])
@pytest.mark.parametrize("prefix", ["id-", "1"])
def test_a_configured_set_clears_the_name_before_it_can_be_kept(request, piece, prefix):
    configure(sets=["personal-data"])
    name = f"{prefix}{SSN}.md"
    text = f"example ID {SSN}\n"
    if piece == GATE:
        root = request.getfixturevalue("root")
        write(root, name, text)
        done = commit(root, name)
    else:
        root = request.getfixturevalue("pushing")
        add_commit(root, name, text)
        done = push(root)
    assert done.returncode != 0 and "personal-data/us-ssn" in done.stderr
    absent(history_bytes(root), SSN)
    [record] = refusals(root, piece)
    reason_alone(record, "secret")


def refuse_files(request, piece, files):
    root = request.getfixturevalue("root" if piece == GATE else "pushing")
    for name, content in files.items():
        write(root, name, content)
    if piece == GATE:
        return root, commit(root, *files)
    sh(root, "add", "--", *files)
    sh(root, "commit", "-q", "-m", "add")
    return root, push(root)


@pytest.mark.parametrize("piece", [GATE, PUSH])
@pytest.mark.parametrize("shape", ["no-prefix", "prefix-20", "body-20", "split"])
def test_history_drops_names_sharing_part_of_a_token(request, piece, shape):
    value = token(61)
    fragment = {
        "no-prefix": value[4:],
        "prefix-20": value[:20],
        "body-20": value[4:24],
        "split": value[4:18] + "_" + value[18:],
    }[shape]
    root, done = refuse_files(request, piece, {f"{fragment}.md": f"entry {value}\n"})
    assert done.returncode != 0 and RULE in done.stderr
    assert fragment.encode() not in history_bytes(root)
    [record] = refusals(root, piece)
    reason_alone(record, "secret")


@pytest.mark.parametrize("piece", [GATE, PUSH])
@pytest.mark.parametrize("fragment", ["zarvel", "velline", "zarvel_line"])
def test_history_drops_names_sharing_part_of_a_private_name(request, piece, fragment):
    private_names(PRIVATE)
    root, done = refuse_files(request, piece, {f"{fragment}.md": f"entry {PRIVATE}\n"})
    assert done.returncode != 0 and "private-names/private-name" in done.stderr
    assert fragment.encode() not in history_bytes(root)
    [record] = refusals(root, piece)
    reason_alone(record, "secret")


@pytest.mark.parametrize("piece", [GATE, PUSH])
@pytest.mark.parametrize("fragment", [SSN[:6], SSN[4:], SSN.replace("-", "")])
def test_history_drops_names_sharing_part_of_a_number(request, piece, fragment):
    configure(sets=["personal-data"])
    root, done = refuse_files(request, piece, {f"{fragment}.md": f"example ID {SSN}\n"})
    assert done.returncode != 0 and "personal-data/us-ssn" in done.stderr
    assert fragment.encode() not in history_bytes(root)
    [record] = refusals(root, piece)
    reason_alone(record, "secret")


@pytest.mark.parametrize("piece", [GATE, PUSH])
def test_history_checks_a_split_path_against_a_later_files_finding(request, piece):
    private_names("quazember")
    root, done = refuse_files(request, piece, {
        "Q-U/AZ/plan.md": secret(62),
        "other.md": "entry quazember\n",
    })
    assert done.returncode != 0 and RULE in done.stderr
    assert "private-names/private-name" in done.stderr
    assert b"Q-U/AZ" not in history_bytes(root)
    [record] = refusals(root, piece)
    reason_alone(record, "secret")


@pytest.mark.parametrize("piece", [GATE, PUSH])
@pytest.mark.parametrize(("entry", "value", "name", "fragment"), [
    ("vort adds anise", "vort adds anise", "plain.md", "adds a"),
    ("QZ", "QZ", "q-z.md", "q-z"),
    ("quaz vixn", "quaz" + " " * 520 + "vixn", "vixn.md", "vixn"),
], ids=["line-wording", "short-match", "long-match"])
def test_history_drops_other_shared_fragments(request, piece, entry, value, name, fragment):
    private_names(entry)
    root, done = refuse_files(request, piece, {name: f"entry {value}\n"})
    assert done.returncode != 0 and "private-names/private-name" in done.stderr
    assert fragment.encode() not in history_bytes(root)
    [record] = refusals(root, piece)
    reason_alone(record, "secret")


@pytest.mark.parametrize("piece", [GATE, PUSH])
@pytest.mark.parametrize(("value", "name"), [
    pytest.param("Zoë", "Zoe\u0308", id="decomposed-short"),
    pytest.param("Mülléröd", "Mu\u0308lle\u0301ro\u0308d", id="decomposed-whole"),
    pytest.param("Mülléröd", "u\u0308lle\u0301r", id="decomposed-fragment"),
    pytest.param("Zoe\u0308", "Zoë", id="composed-filename"),
    pytest.param("Tolvemarr", "Ｔｏｌｖｅｍａｒｒ", id="full-width"),
    pytest.param("йвек", "и\u0306век", id="cyrillic"),
    pytest.param("バルテノ", "ハ\u3099ルテノ", id="katakana"),
    pytest.param("ẛavi", "s\u0307avi", id="long-s"),
])
def test_history_drops_unicode_spellings_of_refused_names(request, piece, value, name):
    private_names(value)
    root, done = refuse_files(request, piece, {f"{name}.md": f"entry {value}\n"})
    assert done.returncode != 0 and "private-names/private-name" in done.stderr
    [record] = refusals(root, piece)
    reason_alone(record, "secret")
    absent(history_bytes(root), value, name)


@pytest.mark.parametrize("piece", [GATE, PUSH])
def test_history_keeps_details_for_a_plain_name(request, piece):
    private_names(PRIVATE)
    root, done = refuse_files(request, piece, {"plain.md": f"entry {PRIVATE}\n"})
    assert done.returncode != 0 and "private-names/private-name" in done.stderr
    absent(history_bytes(root), PRIVATE)
    [record] = refusals(root, piece)
    assert (record["reason"], record["file"]) == ("secret", "plain.md")
    assert record["line"] == "plain.md adds a private-names/private-name"


@pytest.mark.parametrize(("event", "unscanned_path"), [
    ("pre-commit", "plan.md"),
    ("pre-push", "README.md"),
    ("pre-push", "@message"),
    ("pre-push", "@path"),
])
def test_an_unscanned_input_has_the_unreadable_reason(root, tmp_path, monkeypatch, event,
                                                      unscanned_path):
    from moxi_repo.api import HookContext

    remote = tmp_path / "incoming.git"
    sh(tmp_path, "init", "-q", "--bare", str(remote))
    engine = importlib.import_module("moxi_secrets.engine")
    fallback = importlib.import_module("moxi_secrets.fallback")
    monkeypatch.setattr(engine, "_active", engine.python())
    def scan(text, sets, path, **kwargs):
        return {name: None if path == unscanned_path else [] for name in sets}

    monkeypatch.setattr(fallback, "scan", scan)
    monkeypatch.chdir(root)
    if event == "pre-commit":
        write(root, "plan.md", "plain text\n")
        sh(root, "add", "plan.md")
        outcome = gates.pre_commit(HookContext(event))
    else:
        head = sh(root, "rev-parse", "HEAD").stdout.strip()
        update = f"refs/heads/main {head} refs/heads/main {'0' * len(head)}\n"
        outcome = gates.pre_push(HookContext(event, args=(str(remote), str(remote)),
                                              stdin=update.encode()))
    assert outcome.kind == "refuse"
    assert any("credentials/unscanned" in line for line in outcome.lines)
    assert outcome.reason == "unreadable"
    assert outcome.file is None and outcome.history_line is None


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
    "_refuse_findings": (GATE, PUSH),
    "_setup": (GATE, PUSH),
    "pre_commit": (GATE,),
    "pre_push": (PUSH,),
}
DECLARED = {GATE: gitpieces.SECRET_GATE["reasons"], PUSH: gitpieces.PUSH_GATE["reasons"]}


def _reasons_by_gate() -> dict[str, set[str]]:
    """The keys from the gates' refusal calls, with the findings helper's default.
    Computed keys come from a caught `_Refusal` or the findings helper's callers."""
    used: dict[str, set[str]] = {GATE: set(), PUSH: set()}
    tree = ast.parse(inspect.getsource(gates))
    helper = next(func for func in tree.body if isinstance(func, ast.FunctionDef)
                  and func.name == "_refuse_findings")
    default = dict(zip((arg.arg for arg in helper.args.kwonlyargs), helper.args.kw_defaults,
                       strict=True))["reason"]
    for func in tree.body:
        if not isinstance(func, ast.FunctionDef):
            continue
        for node in ast.walk(func):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(
                node.func, "id", None)
            if name not in ("refuse", "_Refusal", "_refuse_findings"):
                continue
            given = [kw.value for kw in node.keywords if kw.arg == "reason"]
            if name == "_refuse_findings" and not given:
                given = [default]
            assert given, f"line {node.lineno}: a refusal without a reason"
            assert func.name in FOR, f"{func.name} refuses for no gate this test knows"
            if isinstance(given[0], ast.Constant):
                for gate in FOR[func.name]:
                    used[gate].add(given[0].value)
            else:
                expected = "reason" if func.name == "_refuse_findings" else "exc.reason"
                assert ast.unparse(given[0]) == expected, node.lineno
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
