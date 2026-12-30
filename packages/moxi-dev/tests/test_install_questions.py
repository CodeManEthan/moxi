"""An install asks only where something of the person's own would change.

Settling every workspace module, with a person at the keyboard and Enter for each
question, meets the five questions when each harness has a settings file of the person's,
along with a status line, a notes directory that holds a file, and a foreign skill. The same
notes question when that directory is a git repo with a commit and an unfinished file.
Nothing of the person's: no question. The same homes with nobody there ask nothing.
What they install matches the Enter run, apart from times, tokens and the five answers.
Memory's ingest diagnostic is runtime state and does not enter the comparison.
With nobody there the notes folder, plain or a repo, stays byte for byte as it was.
Questions that require a harness program on PATH are outside this test, which keeps
harness programs off PATH.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tomllib
from contextlib import closing
from importlib import metadata
from pathlib import Path

import pytest
from packaging.requirements import Requirement

from moxi_dev import check

REPO = Path(__file__).resolve().parents[3]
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


def _release_dists(projects: dict[str, dict]) -> set[str]:
    """Workspace distributions reachable from moxi-dev's wheel and its offered extras."""
    pending = [("moxi-dev", frozenset(projects["moxi-dev"].get("optional-dependencies", {})))]
    seen = set()
    while pending:
        dist, extras = pending.pop()
        if (dist, extras) in seen or dist not in projects:
            continue
        seen.add((dist, extras))
        project = projects[dist]
        requirements = list(project.get("dependencies", ()))
        for extra in extras:
            requirements.extend(project.get("optional-dependencies", {}).get(extra, ()))
        for text in requirements:
            req = Requirement(text)
            pending.append((check.normalize(req.name), frozenset(req.extras)))
    return {dist for dist, _ in seen}


@pytest.fixture
def workspace_modules(request) -> set[str]:
    """The workspace's announced modules, required outside a release test."""
    from moxi_publishing import release

    packages = check.load_workspace(REPO)
    projects = {
        package.dist: tomllib.loads((package.path / "pyproject.toml").read_text())["project"]
        for package in packages
    }
    if request.config.pluginmanager.hasplugin(release.SITE_CHECK):
        installed = {check.normalize(dist.name) for dist in metadata.distributions()}
        dev_only = (_workspace_devs() & projects.keys()) - _release_dists(projects)
        if not dev_only & installed:
            pytest.skip("release test installs no dev-only workspace packages")
    return {name for project in projects.values()
            for name in project.get("entry-points", {}).get("moxi.modules", {})}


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
    from moxi import harnesses

    programs = {name for facts in harnesses.built_in().values() for name in facts.programs}
    pathext = os.environ.get("PATHEXT") or ".COM;.EXE;.BAT;.CMD;.VBS;.JS;.WS;.MSC"
    suffixes = {"", ".ps1", *(ext.rstrip(".") for ext in pathext.split(";"))}
    blocked = {f"{program}{suffix}".casefold() for program in programs for suffix in suffixes}
    parts: list[str] = []
    for index, entry in enumerate(os.environ.get("PATH", "").split(os.pathsep)):
        entry_dir = Path(entry).absolute()
        if not entry_dir.is_dir():
            continue
        try:
            names = list(entry_dir.iterdir())
        except OSError:
            continue
        if not any(path.name.casefold() in blocked for path in names):
            parts.append(entry)
            continue
        staged = bin_dir / f"bin-{index}"
        staged.mkdir(exist_ok=True)
        for path in names:
            if path.name.casefold() in blocked:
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
        parts.append(str(staged))
    monkeypatch.setenv("PATH", os.pathsep.join(parts))
    monkeypatch.setenv("NoDefaultCurrentDirectoryInExePath", "1")
    for name in sorted(programs):
        found = shutil.which(name)
        assert found is None, found


@pytest.mark.parametrize("pathext", [None, ".EXE;.CMD;.madeup."])
def test_path_keeps_other_programs_and_hides_harnesses(monkeypatch, tmp_path, pathext):
    source = tmp_path / "source"
    source.mkdir()
    if pathext is None:
        monkeypatch.delenv("PATHEXT", raising=False)
        names = ("Claude.CoM", "CODeX.CmD", "grok.bAT")
    else:
        monkeypatch.setenv("PATHEXT", pathext)
        names = ("CoDeX.ExE", "grok.CMD", "CLAUDE.MadeUp")
    for name in (*names, "COPILOT", "pi.pS1", "git.exe", "codex-helper.exe"):
        (source / name).touch()
    monkeypatch.setenv("PATH", str(source))
    _hide_harnesses(tmp_path, monkeypatch)
    (staged,) = os.environ["PATH"].split(os.pathsep)
    assert {path.name for path in Path(staged).iterdir()} == {"git.exe", "codex-helper.exe"}


def _plant_settings() -> dict[Path, bytes]:
    """Write a settings file of the person's for each harness and return its bytes.

    Claude Code has auto memory on and a status line of the person's own. Its command
    `exit 0` finishes at once and shows nothing on sh and PowerShell.
    """
    from moxi import harnesses

    files = {
        "antigravity": ("settings.json", '{"trustedWorkspaces": []}\n'),
        "claude": ("settings.json", '{"theme": "dark", "statusLine": '
                   '{"type": "command", "command": "exit 0"}}\n'),
        "codex": ("config.toml", 'model_reasoning_effort = "medium"\n'),
        "copilot": ("settings.json", '{"experimental": false}\n'),
        "grok": ("config.toml", '[ui]\npermission_mode = "default"\n'),
        "muse": ("settings.json", '{"permissions": {"default_profile": "default"}}\n'),
        "opencode": ("opencode.json", '{"default_agent": "build"}\n'),
        "pi": ("settings.json", '{"defaultThinkingLevel": "medium"}\n'),
    }
    assert files.keys() == harnesses.built_in().keys()
    planted = {}
    for name, (filename, text) in files.items():
        settings_dir = (harnesses.own_dir("antigravity") if name == "antigravity"
                        else harnesses.config_dir(name))
        assert settings_dir is not None, name
        settings_dir.mkdir(parents=True, exist_ok=True)
        path = settings_dir / filename
        planted[path] = text.encode()
        path.write_bytes(planted[path])
    return planted


def _assert_settings_unchanged(settings: dict[Path, bytes]) -> None:
    for path, before in settings.items():
        assert path.is_file(), path
        assert path.read_bytes() == before, path


def _plant_skill() -> Path:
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
    return skill_dir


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


def _stage_wezterm(bin_dir: Path, monkeypatch) -> None:
    """Supply the Windows backend's version and help probes without starting WezTerm."""
    from moxi_slots import wezterm

    staged = bin_dir / "wezterm"
    staged.mkdir(exist_ok=True)
    exe = staged / "wezterm.exe"
    exe.touch()
    (staged / "wezterm-mux-server.exe").touch()
    monkeypatch.setenv("PATH", os.pathsep.join([str(staged), os.environ["PATH"]]))
    # Use the fence's short runtime path, as slots' own Windows tests do.
    monkeypatch.setenv("MOXI_SLOTS_RUNTIME_DIR", str(Path(os.environ["TMPDIR"]) / "rt"))

    def run(argv, timeout_s, env, stdin_data=None):
        assert Path(argv[0]) == exe, argv
        if argv[1:] == ["--version"]:
            text = f"wezterm {wezterm.FLOOR_TEXT}"
        else:
            assert argv[3:5] == ["cli", "--no-auto-start"], argv
            assert argv[-1] == "--help", argv
            args = argv[5:-1]
            if not args:
                text = " ".join([*wezterm.REQUIRED_SUBCOMMANDS, *wezterm.cli_flags()])
            else:
                (subcommand,) = args
                text = " ".join(wezterm.REQUIRED_FLAGS[subcommand])
        return subprocess.CompletedProcess(argv, 0, text.encode(), b"")

    monkeypatch.setattr(wezterm, "_run", run)


def _present_modules(expected: set[str]) -> dict:
    """Check the full workspace's announcements before settling any of them."""
    from moxi import modules

    scanned = {found.name: found for found in modules.scan()}
    present = {name: found for name, found in scanned.items()
               if found.state == modules.PRESENT}
    missing = []
    for name in sorted(expected - present.keys()):
        found = scanned.get(name) or modules.load(name)
        reason = ("missing from the module scan" if found.state == modules.PRESENT
                  else f"{found.state}: {found.reason}")
        missing.append(f"{name}: {reason}")
    unexpected = sorted(present.keys() - expected)
    assert not (missing or unexpected), "\n".join([
        *missing, *(f"{name}: present outside the workspace" for name in unexpected)])
    return present


def _kept_skill(code: int, captured, failed: list[str], skill: Path | None, *,
                person: bool) -> bool:
    """Launcher refused exactly the skill the test planted."""
    if code != 1 or skill is None or failed != ["a skill was not placed"] or captured.err:
        return False
    prefix = f"launcher: moxi-handoff for claude not replaced: {skill}"
    kept = (rf"{re.escape(prefix)} was kept" if person else
            rf"{re.escape(prefix)} differs from what would be placed "
            r"\(.+\); pass --accept-diff to replace it")
    complaints = [line for line in captured.out.splitlines()
                  if re.search(r"not replaced:|not placed:|could not | failed", line)]
    return len(complaints) == 1 and re.fullmatch(kept, complaints[0]) is not None


def test_kept_skill_does_not_hide_another_launcher_failure(capsys, tmp_path):
    skill = tmp_path / "moxi-handoff"
    print(f"launcher: moxi-handoff for claude not replaced: {skill} was kept")
    kept = capsys.readouterr()
    failed = ["a skill was not placed"]
    assert _kept_skill(1, kept, failed, skill, person=True)
    assert not _kept_skill(1, kept, [*failed, "a service or timer was not set up"],
                           skill, person=True)
    print(kept.out, end="")
    print("launcher: another-skill for claude: could not add")
    assert not _kept_skill(1, capsys.readouterr(), failed, skill, person=True)


def _settle(monkeypatch, capsys, tmp_path, expected: set[str], *,
            person: bool = True, skill: Path | None = None) -> list[tuple[str, str]]:
    """Settle every workspace module. With `person`, someone is there and Enter answers
    each question. Returns each question with the module whose settle asked it."""
    from moxi import _choice_list, _settle

    # Statusline compiles what a render loads at every install. The bytecode goes under
    # the test's tmp, which is where the fence allows a write.
    compiled = tmp_path / "pyc"
    compiled.mkdir(exist_ok=True)
    monkeypatch.setattr(sys, "pycache_prefix", str(compiled))
    monkeypatch.setattr(sys, "dont_write_bytecode", False)
    monkeypatch.setenv("PYTHONPYCACHEPREFIX", str(compiled))
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)
    monkeypatch.setattr("moxi._install_person.person", lambda: person)
    monkeypatch.setattr("moxi.terminal.keyboard", lambda stdin: True)
    monkeypatch.setattr("moxi.units._backend.backend", lambda: None)
    monkeypatch.delenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", raising=False)
    _hide_harnesses(tmp_path, monkeypatch)
    present = _present_modules(expected)
    if sys.platform == "win32":
        _stage_wezterm(tmp_path, monkeypatch)
    asked: list[tuple[str, str]] = []
    settling = {"name": ""}

    def answer(prompt: str = "") -> str:
        asked.append((settling["name"], prompt))
        return ""

    monkeypatch.setattr("builtins.input", answer)
    failed: list[str] = []
    note = _choice_list.note

    def record(kind, module, what):
        if kind == "failed":
            failed.append(what)
        note(kind, module, what)

    monkeypatch.setattr(_choice_list, "note", record)
    capsys.readouterr()
    for name in _order(present):
        settling["name"] = name
        failed.clear()
        code = _settle.settle(name, replace=True, install_skills=True)
        captured = capsys.readouterr()
        assert code == 0 or (name == "launcher" and
                             _kept_skill(code, captured, failed, skill, person=person)), (
            f"{name}: settle exited {code}, failed steps {failed}\n"
            f"{captured.out}\n{captured.err}")
    monkeypatch.setattr(_choice_list, "note", note)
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
                                                                tmp_path, workspace_modules):
    settings = _plant_settings()
    skill = _plant_skill()
    _plant_notes(repo=False)
    prompts = _expect(_settle(monkeypatch, capsys, tmp_path, workspace_modules, skill=skill),
                      _FIVE)
    _assert_settings_unchanged(settings)
    notes = next(prompt for prompt in prompts if "Look after it?" in prompt)
    assert "isn't a git repo yet" in notes


@pytest.mark.timeout(120)
def test_an_install_asks_the_same_notes_question_for_a_git_repo(monkeypatch, capsys,
                                                                tmp_path, workspace_modules):
    settings = _plant_settings()
    skill = _plant_skill()
    _plant_notes(repo=True)
    prompts = _expect(_settle(monkeypatch, capsys, tmp_path, workspace_modules, skill=skill),
                      _FIVE)
    _assert_settings_unchanged(settings)
    notes = next(prompt for prompt in prompts if "Look after it?" in prompt)
    assert "isn't a git repo yet" not in notes
    assert "Look after it?" in notes


@pytest.mark.timeout(120)
def test_an_install_asks_nothing_when_nothing_of_the_person_is_there(monkeypatch, capsys,
                                                                     tmp_path,
                                                                     workspace_modules):
    from moxi import harnesses, paths

    claude_dir = harnesses.own_dir("claude")
    assert claude_dir is not None and not claude_dir.exists()
    assert not (paths.home() / "notes").exists()
    _expect(_settle(monkeypatch, capsys, tmp_path, workspace_modules), ())


def _places() -> tuple[Path, Path]:
    """The fenced home and the short directory the fence points module homes at."""
    return Path.home(), Path(os.environ["TMPDIR"])


def _read_tree(root: Path, *, memory_doctor: Path | None = None) -> dict[str, bytes]:
    """Each file and symlink under `root`, keyed by its path relative to `root`.

    A symlink's value is the target, not the file it points at. An empty directory is
    a key that ends with a slash. What is compared is the bytes, not the file's mode.
    In install snapshots, skip memory's ingest diagnostic and the files used to write it.
    The ingest child can update it after releasing the index writer lock."""
    found: dict[str, bytes] = {}
    if not root.exists():
        return found
    for path in sorted(root.rglob("*")):
        if (memory_doctor is not None and path.parent == memory_doctor.parent
                and (path.name in (memory_doctor.name, f"{memory_doctor.name}.lock")
                     or path.match(f".{memory_doctor.name}.*.tmp"))):
            continue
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
    def remove_read_only(remove, name, exc):
        # Git writes read-only objects on Windows. Only retry those files.
        if (not isinstance(exc, PermissionError) or remove not in (os.unlink, os.remove)
                or os.path.islink(name)):
            raise exc
        mode = os.stat(name).st_mode
        if mode & stat.S_IWRITE:
            raise exc
        os.chmod(name, mode | stat.S_IWRITE)
        remove(name)

    # A process can still hold the short temp directory open on Windows. Reset the
    # contents while keeping the directory usable at the same path.
    if dest.exists():
        for path in dest.iterdir():
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path, onexc=remove_read_only)
            else:
                try:
                    path.unlink()
                except PermissionError as exc:
                    remove_read_only(os.unlink, path, exc)
    if src.exists():
        shutil.copytree(src, dest, symlinks=True, dirs_exist_ok=True)
    else:
        dest.mkdir(exist_ok=True)


#: A stored time: an ISO stamp, or a Unix time from this decade written as digits.
_TIME = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
    r"|1[7-9]\d{8}(?:\.\d+)?")
#: One line of a comms token file: the reserved name, then the secret.
_TOKEN_LINE = re.compile(r'^("(?:\\.|[^"])*") = "[^"\r\n]*"(?:\r?\n)?$')
#: A table name sqlite itself would create. Anything else is refused rather than queried.
_SQL_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _normalize(data: bytes, ids: tuple[str, ...]) -> bytes:
    """What `data` says, with times removed and device ids the two runs both minted.

    An id is removed only when it is one of `ids`. A snapshot author's address, which
    carries the id's first digits, is removed with it. Mask ids first because they can
    contain digits that match a timestamp. Other bytes stay."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    if ids:
        text = re.sub(r"\b(?:notes|memory|loadout)\+[0-9a-f]{8}@moxi\.invalid",
                      lambda match: match.group(0).split("+", 1)[0] + "+DEVICE@moxi.invalid",
                      text)
        for ident in ids:
            text = text.replace(ident, "DEVICE")
    return _TIME.sub("TIME", text).encode()


def test_normalize_masks_device_id_that_contains_a_timestamp():
    device_id = "abcd1798520143ab8defabcdefabcdef"
    assert _normalize(f"{device_id}\n1798520143\n".encode(), (device_id,)) == b"DEVICE\nTIME\n"


def _finish_memory(ingests: list[list[str]]) -> None:
    """Run the ingests setup queued and the follow-ups they queue before snapshotting."""
    from moxi_memory import ingest

    while ingests:
        ingest.main(ingests.pop(0))


def _mask_comms_tokens(name: str, columns: list[str], rows: list[tuple]) -> list[tuple]:
    """Mask the two token fields a fresh comms settle fills."""
    if name == "reserved":
        index = columns.index("token_hash")
        return [(*row[:index], "TOKEN", *row[index + 1:])
                if isinstance(row[index], str) and re.fullmatch(r"[0-9a-f]{64}", row[index])
                else row for row in rows]
    if name == "meta":
        key, value = columns.index("key"), columns.index("value")
        return [(*row[:value], "TOKEN", *row[value + 1:])
                if row[key] == "operator_token_hash" and isinstance(row[value], str)
                and re.fullmatch(r"[0-9a-f]{64}", row[value]) else row for row in rows]
    return rows


def _sqlite_says(data: bytes, dest: Path, *, ids: tuple[str, ...],
                 token_hashes: bool) -> str:
    """What a sqlite file says, with times, device ids and freshly minted tokens masked."""
    dest.write_bytes(data)
    conn = sqlite3.connect(dest)
    try:
        tables = [row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        lines = []
        for name in tables:
            if _SQL_NAME.fullmatch(name) is None:
                raise AssertionError(f"unexpected table name {name!r}")
            columns = [row[1] for row in conn.execute(f'PRAGMA table_info("{name}")')]
            rows = conn.execute(f'SELECT * FROM "{name}"').fetchall()
            lines.append(f"{name} cols={columns} rows={len(rows)}")
            if token_hashes:
                rows = _mask_comms_tokens(name, columns, rows)
            lines.extend(sorted(_normalize(repr(row).encode(), ids).decode() for row in rows))
    finally:
        conn.close()
    return "\n".join(lines)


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


def test_comms_preserves_token_names_when_windows_writes_crlf(tmp_path):
    rel = "comms/tokens/operator"
    enter = b'"operator" = "first"\r\n'
    assert _says_the_same(rel, enter, b'"operator" = "second"\r\n', tmp_path, ())
    assert not _says_the_same(rel, enter, b'"browsers" = "second"\r\n', tmp_path, ())


def test_comms_compares_rows_after_masking_only_install_token_hashes(tmp_path):
    left_path = tmp_path / "left.db"
    right_path = tmp_path / "right.db"

    for path, first, second in ((left_path, "a", "f"), (right_path, "f", "a")):
        with closing(sqlite3.connect(path, autocommit=True)) as conn:
            conn.execute("CREATE TABLE reserved (token_hash TEXT, name TEXT)")
            conn.execute("CREATE TABLE meta (key TEXT, value TEXT)")
            conn.execute("CREATE TABLE other (token_hash TEXT)")
            conn.executemany("INSERT INTO reserved VALUES (?, ?)",
                             [(first * 64, "alpha"), (second * 64, "beta")])
            conn.execute("INSERT INTO other VALUES (?)", ("b" * 64,))
            conn.executemany("INSERT INTO meta VALUES (?, ?)",
                             [("operator_token_hash", first * 64), ("content_hash", "c" * 64)])

    rel = "comms/comms.db"
    left = left_path.read_bytes()
    assert _says_the_same(rel, left, right_path.read_bytes(), tmp_path, ())
    with closing(sqlite3.connect(right_path, autocommit=True)) as conn:
        conn.execute("UPDATE meta SET value = ? WHERE key = 'content_hash'", ("d" * 64,))
    assert not _says_the_same(rel, left, right_path.read_bytes(), tmp_path, ())
    with closing(sqlite3.connect(right_path, autocommit=True)) as conn:
        conn.execute("UPDATE meta SET value = ? WHERE key = 'content_hash'", ("c" * 64,))
        conn.execute("UPDATE other SET token_hash = ?", ("e" * 64,))
    assert not _says_the_same(rel, left, right_path.read_bytes(), tmp_path, ())


def _decision(rel: str, device: str | None) -> str:
    """Why `rel` may differ between Enter and nobody, or empty when it may not.

    Each reason is one of the five answers. A file is not listed because a single
    value in it differs: times and tokens are taken out before this is asked.
    The notes folder itself is not decided here. It is compared byte for byte with
    what it was, from the home tree only, so a module whose files sit under a
    `notes` directory is still compared."""
    if device is not None and rel in (device, f"{device}.lock"):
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


def _holds(decision: str, rel: str, enter: bytes | None, nobody: bytes | None,
           notes: Path | None) -> None:
    """The difference at `rel` is the decision `_decision` names, and no other."""
    assert enter is not None and nobody is None, rel
    if decision == "device" and rel.endswith("device-id"):
        assert re.fullmatch(rb"[0-9a-f]{32}\r?\n", enter), rel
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


def _device_id(tree: dict[str, bytes], device: str) -> str:
    """The id this tree minted, or empty when none was written."""
    text = tree.get(device, b"").decode().strip()
    assert not text or re.fullmatch(r"[0-9a-f]{32}", text), device
    return text


def _differences(enter: dict[str, bytes], nobody: dict[str, bytes], scratch: Path,
                 notes: Path | None, *, planted: bool, skip_notes: bool,
                   device: str | None, ids: tuple[str, ...]) -> list[str]:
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
        if planted and (decision := _decision(rel, device)):
            _holds(decision, rel, left, right, notes)
            continue
        found.append(rel)
    return found


@pytest.mark.timeout(150)
@pytest.mark.parametrize("planted", ["plain", "repo", "empty"])
def test_nobody_there_matches_the_run_that_answered_enter(monkeypatch, capsys, tmp_path,
                                                          planted, workspace_modules):
    """Nobody there asks nothing, and the install matches Enter apart from the five answers.

    Enter on the five is no, yes, yes, no, no: auto memory stays on, notes is looked
    after, the status line runs once and is kept, and the skill file stays. Nobody
    leaves each of those as it was. `exit 0` writes nothing, so the one run of it has
    no file to differ. Memory's no and the skill's no write nothing either."""
    from moxi import config, doctor, modules, paths
    from moxi_memory import start

    # Setup can return before its child takes the index writer lock. Queue the child
    # and its follow-ups so snapshots see the index after all their writes.
    ingests: list[list[str]] = []
    monkeypatch.setattr(start, "spawn", ingests.append)

    notes = None
    skill = None
    settings = {}
    if planted == "empty":
        from moxi import harnesses

        claude_dir = harnesses.own_dir("claude")
        assert claude_dir is not None and not claude_dir.exists()
        assert not (paths.home() / "notes").exists()
    else:
        settings = _plant_settings()
        skill = _plant_skill()
        notes = _plant_notes(repo=planted == "repo")
    home, short = _places()
    device = (paths.core().state_dir() / paths.DEVICE_ID).relative_to(home).as_posix()
    memory_doctor = paths.Layout("memory").state_dir() / doctor.RECORDS_FILE
    saved = tmp_path / "saved"
    _copy_tree(home, saved / "home")
    _copy_tree(short, saved / "short")
    before = _read_tree(notes) if notes is not None else {}
    expected = () if planted == "empty" else _FIVE
    prompts = _expect(_settle(monkeypatch, capsys, tmp_path, workspace_modules, skill=skill),
                      expected)
    if planted == "plain":
        assert "isn't a git repo yet" in next(p for p in prompts if "Look after it?" in p)
    elif planted == "repo":
        asked = next(p for p in prompts if "Look after it?" in p)
        assert "isn't a git repo yet" not in asked
    _finish_memory(ingests)
    _assert_settings_unchanged(settings)
    enter_notes = _read_tree(notes) if notes is not None else {}
    enter_home = _read_tree(home, memory_doctor=memory_doctor)
    enter_short = _read_tree(short, memory_doctor=memory_doctor)
    _copy_tree(saved / "home", home)
    _copy_tree(saved / "short", short)
    config._cache.clear()
    modules.reset()
    _expect(_settle(monkeypatch, capsys, tmp_path, workspace_modules, person=False, skill=skill),
            ())
    _finish_memory(ingests)
    _assert_settings_unchanged(settings)
    if notes is not None:
        assert _read_tree(notes) == before
        assert enter_notes != before
    scratch = tmp_path / "rows"
    scratch.mkdir()
    nobody_home = _read_tree(home, memory_doctor=memory_doctor)
    # Both runs mint a device id when nothing of the person's notes was there,
    # because creating the folder writes the snapshot author. The id differs.
    # It is left out, as a token is. One run minting it and the other not is the
    # notes answer, and stays a difference.
    enter_id, nobody_id = _device_id(enter_home, device), _device_id(nobody_home, device)
    ids = (enter_id, nobody_id) if enter_id and nobody_id else ()
    planted_own = planted != "empty"
    differed = _differences(enter_home, nobody_home, scratch, notes, planted=planted_own,
                            skip_notes=notes is not None, device=device, ids=ids)
    differed += _differences(enter_short, _read_tree(short, memory_doctor=memory_doctor),
                             scratch, notes,
                             planted=planted_own, skip_notes=False, device=None, ids=ids)
    assert not differed, "\n".join(differed)
