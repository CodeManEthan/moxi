"""An install asks only where something of the person's own would change.

Settling every present module, with a person at the keyboard and Enter for each
question, meets the five questions when a Claude Code settings file, a status line of
their own, a notes directory that holds a file, and a foreign skill are there. The same
notes question when that directory is a git repo with a commit and an unfinished file.
Nothing of the person's: no question. The packages come from the workspace.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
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
    staged.mkdir()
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


def _settle(monkeypatch, capsys, tmp_path) -> list[tuple[str, str]]:
    """Settle every present module with a person there and Enter for each question.
    Returns each question with the module whose settle asked it."""
    import sys

    # Statusline compiles what a render loads at every install. The bytecode goes under
    # the test's tmp, which is where the fence allows a write.
    compiled = tmp_path / "pyc"
    compiled.mkdir()
    sys.pycache_prefix = str(compiled)
    sys.dont_write_bytecode = False
    monkeypatch.setenv("PYTHONPYCACHEPREFIX", str(compiled))
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)
    from moxi import _settle, modules

    monkeypatch.setattr("moxi._install_person.person", lambda: True)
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
    # That is the answer, not a settle that failed for another reason.
    kept = "was kept" in captured.out or "was kept" in captured.err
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
