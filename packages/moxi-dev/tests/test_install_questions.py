"""An install asks only where something of the person's own would change.

Settling every present module, with a person at the keyboard and Enter for each
question, meets the five questions when a Claude Code settings file, a status line of
their own, a notes directory that holds a file, and a foreign skill are there. The same
notes question when that directory is a git repo with a commit and an unfinished file.
Nothing of the person's: no question. The same homes with nobody there ask nothing.
What they write matches the Enter run, apart from times, tokens and the five answers.
The notes folder, plain or a repo, stays byte for byte as it was. The packages come
from the workspace.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import time
import tomllib
from pathlib import Path

import pytest

from moxi_dev import check

REPO = Path(__file__).resolve().parents[3]
#: Programs a settle must not start. A directory on PATH that holds one is linked
#: without it, so git and the shell stay.
_HARNESS_NAMES = frozenset(
    {"agy", "claude", "codex", "grok", "muse", "opencode", "pi"})
_FIVE = ("memory", "notes", "skill", "statusline-once", "statusline-switch")
_MARKS = (
    ("memory", "Turn Claude Code's auto memory off?"),
    ("notes", "Look after it?"),
    ("statusline-once", "Run it once?"),
    ("statusline-switch", "Switch to Moxi's status line?"),
)


def _workspace_devs() -> set[str]:
    """The workspace distributions the dev group names, moxi-dev itself left out."""
    data = tomllib.loads((REPO / "packages" / "moxi-dev" / "pyproject.toml").read_text())
    named = {check.requirement_name(entry) for entry in data["dependency-groups"]["dev"]}
    return {name for name in named if name}


def test_the_dev_group_names_every_workspace_package():
    """A package added to the workspace is in the dev group, or this fails."""
    packages = check.load_workspace(REPO)
    workspace = {package.dist for package in packages} - {"moxi-dev"}
    assert _workspace_devs() & workspace == workspace


def _source(package: check.Package) -> str:
    """A setup or announcement path under `package`, else its pyproject.toml."""
    src = package.path / "src"
    for name in ("setup.py", "module.py"):
        found = next(src.rglob(name), None) if src.is_dir() else None
        if found is not None:
            return found.relative_to(REPO).as_posix()
    return f"packages/{package.dir}/pyproject.toml"


def test_a_change_to_any_package_picks_moxi_dev():
    """A change to a package's setup or announcement picks that package and moxi-dev."""
    packages = check.load_workspace(REPO)
    for package in packages:
        if package.dist == "moxi-dev":
            continue
        picked = {item.dist for item in check.pick(
            packages, [_source(package)], with_dependents=True)}
        assert package.dist in picked
        assert "moxi-dev" in picked, package.dist


def _kind(prompt: str) -> str:
    """Which of the five questions `prompt` is, or empty when it is none of them."""
    for kind, mark in _MARKS:
        if mark in prompt:
            return kind
    if "Move " in prompt and "aside and place " in prompt:
        return "skill"
    return ""


def _order(present: dict) -> list[str]:
    """Present modules, each required module before the modules that require it."""
    from moxi.cli import required_modules

    needs = {}
    for name, found in present.items():
        if not found.distribution:
            needs[name] = []
            continue
        needs[name] = [other for other in required_modules(found.distribution)
                       if other in present and other != name]
    pending = dict(needs)
    out: list[str] = []
    while pending:
        ready = sorted(name for name, reqs in pending.items()
                       if not any(req in pending for req in reqs))
        if not ready:
            ready = sorted(pending)
        out.append(ready[0])
        del pending[ready[0]]
    return out


def _hide_harnesses(bin_dir: Path, monkeypatch) -> None:
    """Point PATH at the same programs, with no harness program left on it."""
    staged = bin_dir / "bin"
    staged.mkdir(exist_ok=True)
    parts: list[str] = []
    staged_added = False
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        entry_dir = Path(entry)
        if not entry_dir.is_dir():
            continue
        try:
            names = list(entry_dir.iterdir())
        except OSError:
            continue
        stems = {path.name.lower().removesuffix(".exe") for path in names}
        if not stems & _HARNESS_NAMES:
            parts.append(entry)
            continue
        for path in names:
            if path.name.lower().removesuffix(".exe") in _HARNESS_NAMES:
                continue
            dest = staged / path.name
            if dest.exists():
                continue
            try:
                dest.symlink_to(path)
            except OSError:
                try:
                    os.link(path, dest)
                except OSError:
                    continue
        if not staged_added:
            parts.append(str(staged))
            staged_added = True
    monkeypatch.setenv("PATH", os.pathsep.join(parts))
    for name in sorted(_HARNESS_NAMES):
        found = shutil.which(name)
        assert found is None, found


def _plant_settings() -> None:
    """A Claude Code settings file with auto memory still on and a status line of the
    person's own. `exit 0` finishes at once and shows nothing, on sh and on PowerShell."""
    from moxi import harnesses

    claude_dir = harnesses.own_dir("claude")
    assert claude_dir is not None
    claude_dir.mkdir(parents=True, exist_ok=True)
    settings = {"theme": "dark", "statusLine": {"type": "command", "command": "exit 0"}}
    (claude_dir / "settings.json").write_text(json.dumps(settings) + "\n", encoding="utf-8")


def _plant_skill() -> None:
    """One foreign skill where Claude Code reads `moxi-handoff`, different from the
    packaged one, so `--skills --replace` asks once."""
    from moxi import harnesses

    claude_dir = harnesses.own_dir("claude")
    assert claude_dir is not None
    skill_dir = claude_dir / "skills" / "moxi-handoff"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: moxi-handoff\ndescription: the person's own copy\n---\n\nTheirs.\n",
        encoding="utf-8")


def _plant_notes(*, repo: bool) -> Path:
    """A notes directory that holds a file. With `repo`, a commit and an unfinished edit."""
    notes_dir = Path.home() / "notes"
    notes_dir.mkdir()
    page = notes_dir / "page.md"
    page.write_text("a note\n", encoding="utf-8")
    if not repo:
        return notes_dir
    git = ["git", "-c", "user.email=notes@example.com", "-c", "user.name=Notes"]
    subprocess.run([*git, "init", "-q", "-b", "main"], cwd=notes_dir, check=True)
    subprocess.run([*git, "add", "page.md"], cwd=notes_dir, check=True)
    subprocess.run([*git, "commit", "-q", "-m", "one"], cwd=notes_dir, check=True)
    page.write_text("a note\nunfinished\n", encoding="utf-8")
    return notes_dir


def _settle(monkeypatch, capsys, tmp_path, *, person: bool = True) -> list[tuple[str, str]]:
    """Settle every present module. With `person`, someone is there and Enter answers
    each question. Returns each question with the module whose settle asked it."""
    import sys

    # Statusline compiles what a render loads at every install. The bytecode goes under
    # the test's tmp, which is where the fence allows a write.
    compiled = tmp_path / "pyc"
    compiled.mkdir(exist_ok=True)
    sys.pycache_prefix = str(compiled)
    sys.dont_write_bytecode = False
    monkeypatch.setenv("PYTHONPYCACHEPREFIX", str(compiled))
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)
    from moxi import _settle, modules

    monkeypatch.setattr("moxi._install_person.person", lambda: person)
    monkeypatch.setattr("moxi.terminal.keyboard", lambda stdin: True)
    monkeypatch.setattr("moxi.units._backend.backend", lambda: None)
    monkeypatch.delenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", raising=False)
    _hide_harnesses(tmp_path, monkeypatch)
    present = {found.name: found for found in modules.scan()
               if found.state == modules.PRESENT}
    assert present, "the workspace installs modules; none are present"
    asked: list[tuple[str, str]] = []
    settling = {"name": ""}

    def answer(prompt: str = "") -> str:
        asked.append((settling["name"], prompt))
        return ""

    monkeypatch.setattr("builtins.input", answer)
    failed: list[str] = []
    for name in _order(present):
        settling["name"] = name
        if _settle.settle(name, replace=True, install_skills=True) != 0:
            failed.append(name)
    captured = capsys.readouterr()
    # Enter on the skill question keeps the person's file, and the step says so.
    # With nobody there the same file is refused without a question. Either line is
    # that answer, not a settle that failed for another reason. A run with someone
    # there still has to say the file was kept.
    text = captured.out + captured.err
    kept = "was kept" in text or (not person and "not replaced" in text)
    real = [name for name in failed if not (name == "launcher" and kept)]
    assert not real, f"{real}\n{captured.out}\n{captured.err}"
    return asked


def _expect(asked: list[tuple[str, str]], expected: tuple[str, ...]) -> list[str]:
    """The prompts, once `asked` is exactly `expected`. A question outside the five is
    named with the module that asked it."""
    unknown = [f"{name}: {prompt}" for name, prompt in asked if not _kind(prompt)]
    assert not unknown, "\n".join(unknown)
    kinds = [_kind(prompt) for _, prompt in asked]
    assert sorted(kinds) == sorted(expected), [
        f"{name}: {_kind(prompt) or prompt}" for name, prompt in asked]
    return [prompt for _, prompt in asked]


@pytest.mark.timeout(120)
def test_an_install_with_somebody_there_asks_the_five_questions(monkeypatch, capsys,
                                                                tmp_path):
    _plant_settings()
    _plant_skill()
    _plant_notes(repo=False)
    prompts = _expect(_settle(monkeypatch, capsys, tmp_path), _FIVE)
    notes = next(prompt for prompt in prompts if "Look after it?" in prompt)
    assert "isn't a git repo yet" in notes


@pytest.mark.timeout(120)
def test_an_install_asks_the_same_notes_question_for_a_git_repo(monkeypatch, capsys,
                                                                tmp_path):
    _plant_settings()
    _plant_skill()
    _plant_notes(repo=True)
    prompts = _expect(_settle(monkeypatch, capsys, tmp_path), _FIVE)
    notes = next(prompt for prompt in prompts if "Look after it?" in prompt)
    assert "isn't a git repo yet" not in notes
    assert "Look after it?" in notes


@pytest.mark.timeout(120)
def test_an_install_asks_nothing_when_nothing_of_the_person_is_there(monkeypatch, capsys,
                                                                     tmp_path):
    from moxi import harnesses, paths

    claude_dir = harnesses.own_dir("claude")
    assert claude_dir is not None and not claude_dir.exists()
    assert not (paths.home() / "notes").exists()
    _expect(_settle(monkeypatch, capsys, tmp_path), ())


def _places() -> tuple[Path, Path]:
    """The fenced home and the short directory the fence points module homes at."""
    return Path.home(), Path(os.environ["TMPDIR"])


def _read_tree(root: Path) -> dict[str, bytes]:
    """Each file and symlink under `root`, keyed by its path relative to `root`.

    A symlink's value is the target, not the file it points at. An empty directory is
    a key that ends with a slash. What is compared is the bytes, not the file's mode."""
    found: dict[str, bytes] = {}
    if not root.exists():
        return found
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            found[rel] = b"link:" + os.fsencode(os.readlink(path))
        elif path.is_file():
            found[rel] = path.read_bytes()
        elif path.is_dir() and not any(path.iterdir()):
            found[rel + "/"] = b""
    return found


def _copy_tree(src: Path, dest: Path) -> None:
    """Replace `dest` with a copy of `src`, links kept as links."""
    if dest.exists():
        shutil.rmtree(dest)
    if src.exists():
        shutil.copytree(src, dest, symlinks=True, copy_function=shutil.copy2)
    else:
        dest.mkdir()


#: A stored time: an ISO stamp, or a Unix time from this decade written as digits.
_TIME = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
    r"|1[7-9]\d{8}(?:\.\d+)?")
#: One line of a comms token file: the reserved name, then the secret.
_TOKEN_LINE = re.compile(r'^("(?:\\.|[^"])*") = "[^"\n]*"\n?$')
#: A table name sqlite itself would create. Anything else is refused rather than queried.
_SQL_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _normalize(data: bytes, ids: tuple[str, ...]) -> bytes:
    """What `data` says, with times removed and device ids the two runs both minted.

    An id is removed only when it is one of `ids`. A snapshot author's address, which
    carries the id's first digits, is removed with it. Other bytes stay."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    text = _TIME.sub("TIME", text)
    if ids:
        text = re.sub(r"\b(?:notes|memory|loadout)\+[0-9a-f]{8}@moxi\.invalid",
                      lambda match: match.group(0).split("+", 1)[0] + "+DEVICE@moxi.invalid",
                      text)
        for ident in ids:
            text = text.replace(ident, "DEVICE")
    return text.encode()


def _wait_for_memory() -> None:
    """Wait until memory's background read has dropped the writer lock and stayed quiet.

    Setup starts that read and returns. The files it writes are part of what the two
    runs must hold equal, so the snapshot waits until the read has stopped."""
    from moxi import files
    from moxi_memory import index

    deadline = time.monotonic() + 25
    quiet = 0
    while time.monotonic() < deadline:
        if files.lock_held(index.writer_lock_path()):
            quiet = 0
        else:
            quiet += 1
            if quiet >= 5:
                return
        time.sleep(0.1)
    raise AssertionError("memory's read did not finish")


def _sqlite_says(data: bytes, dest: Path, *, ids: tuple[str, ...],
                 token_hashes: bool) -> str:
    """What a sqlite file says: its rows, times removed.

    The page bytes are how the system stores it. With `token_hashes`, a 64-hex cell
    is a token's hash and is left out. `ids` are removed the way `_normalize` removes
    them."""
    dest.write_bytes(data)
    conn = sqlite3.connect(dest)
    try:
        tables = [row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        lines = []
        for name in tables:
            if _SQL_NAME.fullmatch(name) is None:
                raise AssertionError(f"unexpected table name {name!r}")
            info = conn.execute(f'PRAGMA table_info("{name}")')
            rows = conn.execute(f'SELECT * FROM "{name}"').fetchall()
            lines.append(f"{name} cols={[row[1] for row in info]} rows={len(rows)}")
            for row in sorted(rows, key=repr):
                text = repr(row)
                if token_hashes:
                    text = re.sub(r"[0-9a-f]{64}", "TOKEN", text)
                lines.append(text)
    finally:
        conn.close()
    return _normalize("\n".join(lines).encode(), ids).decode()


def _token_name(data: bytes) -> str | None:
    """The reserved name a comms token file assigns, or None when it is not one."""
    match = _TOKEN_LINE.fullmatch(data.decode("utf-8"))
    return None if match is None else match.group(1)


def _says_the_same(rel: str, enter: bytes, nobody: bytes, scratch: Path,
                   ids: tuple[str, ...]) -> bool:
    """Whether the two copies of `rel` say the same thing, times and tokens left out."""
    if "/comms/tokens/" in f"/{rel}":
        enter_name, nobody_name = _token_name(enter), _token_name(nobody)
        if enter_name is not None and enter_name == nobody_name:
            return True
    if enter.startswith(b"SQLite format 3") and nobody.startswith(b"SQLite format 3"):
        hashes = rel.endswith("comms/comms.db")
        return (_sqlite_says(enter, scratch / "enter.db", ids=ids, token_hashes=hashes)
                == _sqlite_says(nobody, scratch / "nobody.db", ids=ids,
                                token_hashes=hashes))
    return _normalize(enter, ids) == _normalize(nobody, ids)


def _decision(rel: str) -> str:
    """Why `rel` may differ between Enter and nobody, or empty when it may not.

    Each reason is one of the five answers. A file is not listed because a single
    value in it differs: times and tokens are taken out before this is asked.
    The notes folder itself is not decided here. It is compared byte for byte with
    what it was, from the home tree only, so a module whose files sit under a
    `notes` directory is still compared."""
    if rel.endswith("moxi/moxi/device-id") or rel.endswith("moxi/moxi/device-id.lock"):
        # The snapshot author email is this device's id, written only when notes
        # agrees to look after the folder.
        return "device"
    if rel.endswith("repo/repos.json") or rel.endswith("repo/repos.json.lock"):
        # Agreeing registers the notes repo. Nobody does not.
        return "repo"
    if rel.endswith("statusline/asked.json"):
        # Enter keeps the person's line, and that answer is recorded. Nobody is
        # not asked, so nothing is recorded. Running `exit 0` once writes no file.
        return "statusline"
    return ""


def _holds(rel: str, enter: bytes | None, nobody: bytes | None, notes: Path | None) -> None:
    """The difference at `rel` is the decision `_decision` names, and no other."""
    decision = _decision(rel)
    assert decision, rel
    assert enter is not None and nobody is None, rel
    if decision == "device" and rel.endswith("device-id"):
        assert re.fullmatch(r"[0-9a-f]{32}\n", enter.decode()), rel
    elif decision == "device":
        assert enter == b"", rel
    elif decision == "repo" and rel.endswith("repos.json"):
        assert notes is not None, rel
        saved = json.loads(enter)
        roots = [Path(entry["root"]) for entry in saved["repos"].values()]
        assert notes in roots, rel
    elif decision == "repo":
        assert enter == b"", rel
    elif decision == "statusline":
        assert json.loads(enter)["answer"] == "keep", rel


def _device_ids(tree: dict[str, bytes]) -> list[str]:
    """Device ids this tree minted, each 32 hex digits."""
    found = []
    for rel, data in tree.items():
        if not rel.endswith("moxi/moxi/device-id") or rel.endswith(".lock"):
            continue
        text = data.decode().strip()
        if re.fullmatch(r"[0-9a-f]{32}", text):
            found.append(text)
    return found


def _differences(enter: dict[str, bytes], nobody: dict[str, bytes], scratch: Path,
                 notes: Path | None, *, planted: bool, skip_notes: bool,
                 ids: tuple[str, ...]) -> list[str]:
    """Paths whose bytes differ and are not one of the five answers.

    `skip_notes` is the home tree when notes were planted: that tree is left out
    here and compared byte for byte with what it was. `planted` is false when
    nothing of the person's was there, so none of the five answers is taken and a
    file they would have written is a difference."""
    found = []
    for rel in sorted(set(enter) | set(nobody)):
        if skip_notes and (rel == "notes" or rel.startswith("notes/")):
            continue
        left, right = enter.get(rel), nobody.get(rel)
        if left == right:
            continue
        if (left is not None and right is not None
                and _says_the_same(rel, left, right, scratch, ids)):
            continue
        if planted and _decision(rel):
            _holds(rel, left, right, notes)
            continue
        found.append(rel)
    return found


@pytest.mark.timeout(150)
@pytest.mark.parametrize("planted", ["plain", "repo", "empty"])
def test_nobody_there_matches_the_run_that_answered_enter(monkeypatch, capsys, tmp_path,
                                                          planted):
    """Nobody there asks nothing, and the files match Enter apart from the five answers.

    Enter on the five is no, yes, yes, no, no: auto memory stays on, notes is looked
    after, the status line runs once and is kept, and the skill file stays. Nobody
    leaves each of those as it was. `exit 0` writes nothing, so the one run of it has
    no file to differ. Memory's no and the skill's no write nothing either."""
    from moxi import config, modules

    notes = None
    if planted == "empty":
        from moxi import harnesses, paths

        claude_dir = harnesses.own_dir("claude")
        assert claude_dir is not None and not claude_dir.exists()
        assert not (paths.home() / "notes").exists()
    else:
        _plant_settings()
        _plant_skill()
        notes = _plant_notes(repo=planted == "repo")
    home, short = _places()
    saved = tmp_path / "saved"
    _copy_tree(home, saved / "home")
    _copy_tree(short, saved / "short")
    before = _read_tree(notes) if notes is not None else {}
    expected = () if planted == "empty" else _FIVE
    prompts = _expect(_settle(monkeypatch, capsys, tmp_path, person=True), expected)
    if planted == "plain":
        assert "isn't a git repo yet" in next(p for p in prompts if "Look after it?" in p)
    elif planted == "repo":
        asked = next(p for p in prompts if "Look after it?" in p)
        assert "isn't a git repo yet" not in asked
    _wait_for_memory()
    enter_notes = _read_tree(notes) if notes is not None else {}
    enter_home, enter_short = _read_tree(home), _read_tree(short)
    _copy_tree(saved / "home", home)
    _copy_tree(saved / "short", short)
    config._cache.clear()
    modules.reset()
    _expect(_settle(monkeypatch, capsys, tmp_path, person=False), ())
    _wait_for_memory()
    if notes is not None:
        assert _read_tree(notes) == before
        assert enter_notes != before
    scratch = tmp_path / "rows"
    scratch.mkdir()
    nobody_home = _read_tree(home)
    # Both runs mint a device id when nothing of the person's notes was there,
    # because creating the folder writes the snapshot author. The id differs.
    # It is left out, as a token is. One run minting it and the other not is the
    # notes answer, and stays a difference.
    enter_ids, nobody_ids = _device_ids(enter_home), _device_ids(nobody_home)
    ids = tuple(enter_ids + nobody_ids) if enter_ids and nobody_ids else ()
    planted_own = planted != "empty"
    differed = _differences(enter_home, nobody_home, scratch, notes, planted=planted_own,
                            skip_notes=notes is not None, ids=ids)
    differed += _differences(enter_short, _read_tree(short), scratch, notes,
                             planted=planted_own, skip_notes=False, ids=ids)
    assert not differed, "\n".join(differed)
