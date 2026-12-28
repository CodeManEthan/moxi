"""Read marks for the writing rules carried by a launch."""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import sys
import time
from pathlib import Path

from moxi import files, modules
from moxi.paths import Layout

from . import skills

_READ_COMMANDS = frozenset({
    "bat", "cat", "gc", "get-content", "head", "less", "more", "nl", "sed", "tail", "type",
})
_READ_FIELDS = {
    ("antigravity", "read_file"): ("Path",),
    ("claude", "Read"): ("file_path",),
    ("copilot", "Read"): ("path", "file_path"),
    ("grok", "Read"): ("file_path",),
    ("grok", "hashline_read"): ("target_file",),
    ("grok", "read_file"): ("target_file", "file_path"),
    ("muse", "read_file"): ("path",),
    ("opencode", "read"): ("filePath", "path"),
    ("pi", "read"): ("path",),
}
_SKILL_FIELDS = {("claude", "Skill"): "skill", ("opencode", "skill"): "name"}
_SHELLS = {
    "antigravity": ("manage_task", "run_command"),
    "claude": ("Bash", "PowerShell"),
    "codex": ("Bash",),
    "copilot": ("Bash", "PowerShell"),
    "grok": ("Bash", "PowerShell", "Shell", "monitor", "run_terminal_command"),
    "muse": ("bash", "bash_input", "monitor", "powershell", "powershell_input"),
    "opencode": ("bash",),
    "pi": ("bash", "powershell"),
}
_KEEP_S = 30 * 24 * 60 * 60


def _turns():
    link = modules.load("turns")
    if not link.ok or link.api is None:
        raise LookupError("the writing rules guard needs turns")
    return link.api


def _absolute(value, base: str | None = None) -> Path | None:
    if not isinstance(value, str) or not value:
        return None
    path = Path(value)
    if not path.is_absolute() and base:
        path = Path(base) / path
    return Path(os.path.normpath(path)) if path.is_absolute() else None


def _stamp(env) -> tuple[Path, Path | None] | None:
    raw = env.get(skills.WRITING_SKILL_ENV)
    if not raw:
        return None
    stamp = json.loads(raw)
    skill_dir = _absolute(stamp["skill_dir"])
    drafts_dir = _absolute(stamp["drafts_dir"])
    if skill_dir is None or (stamp["drafts_dir"] is not None and drafts_dir is None):
        raise ValueError("the writing rules stamp needs absolute paths")
    return skill_dir, drafts_dir


def _path_key(path: Path) -> str:
    text = os.path.normcase(os.path.realpath(path))
    return text.casefold() if sys.platform == "darwin" else text


def _leaf(value: str) -> str:
    return os.path.basename(value.replace("\\", "/")).lower().removesuffix(".exe")


def _argv(command, dialect, turns) -> tuple[str, ...]:
    index = turns.command_word_index(command, dialect=dialect)
    if index is None:
        return ()
    return tuple(word.text for word in command.words[index:])


def _shell(call) -> tuple[tuple[str, str, str | None], ...]:
    if call.tool not in _SHELLS.get(call.harness, ()):
        return ()
    given = call.input
    command = given.get("command")
    if command is None and call.harness == "antigravity":
        command = given.get("CommandLine", given.get("Input"))
    base = given.get("workdir", given.get("working_directory", given.get("Cwd")))
    cwd = _absolute(base, call.cwd) or call.cwd
    if isinstance(command, (list, tuple)) and all(isinstance(word, str) for word in command):
        return ((shlex.join(command), "sh", cwd),)
    if not isinstance(command, str):
        return ()
    if call.tool.lower().startswith("powershell"):
        dialects = ("powershell",)
    elif os.name == "nt" and call.harness in {
        "antigravity", "codex", "copilot", "grok", "opencode",
    }:
        dialects = ("sh", "powershell")
    else:
        dialects = ("sh",)
    return tuple((command, dialect, cwd) for dialect in dialects)


def _read_paths(call, main: Path, pages, shell=()) -> tuple[Path, ...]:
    """Which page files the call tries to read, as opposed to search or list."""
    given = call.input
    key = call.harness, call.tool
    hint = given.get(_SKILL_FIELDS.get(key, ""))
    if key in _SKILL_FIELDS and isinstance(hint, str):
        name = skills.front_matter_value(main, "name") or main.parent.name
        selected = skills.writing_main(hint, call.harness, call.cwd or "", call.env)
        if selected is not None:
            return (main,) if _path_key(selected) == _path_key(main) else ()
        if call.harness == "opencode" and hint == name:
            return (main,)

    candidates = {}
    for field in _READ_FIELDS.get(key, ()):
        value = given.get(field)
        if call.harness == "pi" and isinstance(value, str):
            value = value.removeprefix("@")
        path = _absolute(value, call.cwd)
        if path is not None:
            candidates[_path_key(path)] = path
    if shell:
        turns = _turns()
        for command, dialect, _cwd in shell:
            for part in turns.read_shell(command, dialect=dialect).commands:
                argv = _argv(part, dialect, turns)
                if not argv:
                    continue
                name = _leaf(argv[0])
                if name not in _READ_COMMANDS or not turns.read_only_command(name, argv[1:]):
                    continue
                for arg in argv[1:]:
                    path = _absolute(arg)
                    if path is not None:
                        candidates[_path_key(path)] = path
    return tuple(path for path in (main, *(page.path for page in pages))
                 if _path_key(path) in candidates)


def _safe_id(value) -> bool:
    return (isinstance(value, str) and 0 < len(value) <= 200 and value[0] != "."
            and all(char.isalnum() or char in "._-" for char in value))


def _mark_dir(session_id, agent_id, env) -> Path | None:
    if not _safe_id(session_id) or (agent_id is not None and not _safe_id(agent_id)):
        return None
    root = Layout("launcher").state_dir(env) / "writing-rules"
    return root / f"s-{session_id}" / ("main" if agent_id is None else f"a-{agent_id}")


def _marker(mark_dir: Path, page: Path) -> Path:
    key = hashlib.sha256(os.fsencode(_path_key(page))).hexdigest()
    return mark_dir / key


def _has_read(mark_dir: Path | None, page: Path) -> bool:
    if mark_dir is None:
        return False
    try:
        return _marker(mark_dir, page).read_bytes() == os.fsencode(_path_key(page))
    except FileNotFoundError:
        return False


def _sweep(root: Path, *, now: float) -> None:
    for path in root.iterdir():
        if not path.name.startswith("s-") or path.is_symlink():
            continue
        try:
            if path.is_dir() and path.stat().st_mtime < now - _KEEP_S:
                shutil.rmtree(path)
        except OSError:
            continue


def _mark_read(mark_dir: Path | None, paths: tuple[Path, ...]) -> None:
    if mark_dir is None or not paths:
        return
    opened = []
    for page in paths:
        try:
            with page.open("rb") as fh:
                fh.read(1)
        except OSError:
            continue
        opened.append(page)
    if not opened:
        return
    session_dir = mark_dir.parent
    root = files.private_dir(session_dir.parent)
    with files.lock(root / ".lock", timeout_s=0.2):
        if not session_dir.exists():
            _sweep(root, now=time.time())
        files.private_dir(mark_dir)
        for page in opened:
            files.atomic_write(_marker(mark_dir, page), os.fsencode(_path_key(page)))
        os.utime(session_dir, None)


def on_ready(event) -> None:
    """Forget the main agent's reads when turns reports a compaction."""
    if event.source != "compact" or not event.env.get(skills.WRITING_SKILL_ENV):
        return
    mark_dir = _mark_dir(event.session_id, None, event.env)
    if mark_dir is None or not mark_dir.exists():
        return
    with files.lock(mark_dir.parent.parent / ".lock", timeout_s=0.2):
        try:
            shutil.rmtree(mark_dir)
        except FileNotFoundError:
            pass
