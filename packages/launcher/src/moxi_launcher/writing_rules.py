"""The writing rules guard and its per-agent read marks."""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import sqlite3
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from moxi import files, modules
from moxi.paths import Layout, pi_path

if TYPE_CHECKING:
    from . import skills

NAME = "writing-rules"
WRITING_SKILL_ENV = "MOXI_LAUNCHER_WRITING_SKILL"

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
    "opencode": ("bash", "shell"),
    "pi": ("bash", "powershell"),
}
_WRITES = {
    "antigravity": ("edit_file", "write_file"),
    "claude": ("Edit", "MultiEdit", "NotebookEdit", "Write"),
    "codex": ("apply_patch",),
    "copilot": ("Edit", "Write"),
    "grok": ("search_replace", "write"),
    "muse": ("edit_file", "write_file"),
    "opencode": ("apply_patch", "edit", "patch", "write"),
    "pi": ("edit", "write"),
}
CALLS = {
    harness: tuple(sorted({
        *tools, *_WRITES[harness],
        *(tool for owner, tool in (*_READ_FIELDS, *_SKILL_FIELDS) if owner == harness),
    }))
    for harness, tools in _SHELLS.items()
}
_COPY = frozenset({"copy", "copy-item", "cp", "cpi", "xcopy"})
_MOVE = frozenset({"mi", "move", "move-item", "mv", "ren", "rename", "rename-item", "rni"})
_BARE_PATHS = _COPY | _MOVE | frozenset({
    "ac", "add-content", "clear-content", "clc", "del", "erase", "install", "md", "mkdir",
    "new-item", "ni", "out-file", "rd", "remove-item", "ri", "rm", "rmdir", "sc", "set-content",
    "tee", "tee-object", "touch",
})
_DRAFT_PLACES = frozenset({"drafts", "code commit", "code pull-request", "code comment",
                           "code release"})
_GIT_VALUE_OPTIONS = ("-C", "-c", "--config-env", "--git-dir", "--namespace", "--work-tree")
_HOST_VALUE_OPTIONS = ("-R", "--repo")
_CODE_ACTIONS = {
    ("gh", "discussion", "comment"): "code comment",
    ("gh", "issue", "comment"): "code comment",
    ("gh", "pr", "comment"): "code comment",
    ("gh", "pr", "create"): "code pull-request",
    ("gh", "pr", "edit"): "code pull-request",
    ("gh", "pr", "new"): "code pull-request",
    ("gh", "pr", "review"): "code comment",
    ("gh", "release", "create"): "code release",
    ("gh", "release", "edit"): "code release",
    ("gh", "release", "new"): "code release",
    ("glab", "mr", "approve"): "code comment",
    ("glab", "mr", "create"): "code pull-request",
    ("glab", "mr", "new"): "code pull-request",
    ("glab", "mr", "update"): "code pull-request",
    ("glab", "release", "create"): "code release",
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
    raw = env.get(WRITING_SKILL_ENV)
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
    based = _absolute(base, call.cwd)
    cwd = str(based) if based is not None else call.cwd
    if isinstance(command, (list, tuple)) and all(isinstance(word, str) for word in command):
        return ((shlex.join(command), "sh", cwd),)
    if not isinstance(command, str):
        return ()
    if call.tool.lower().startswith("powershell"):
        dialects = ("powershell",)
    elif os.name == "nt" and call.harness == "opencode":
        dialects = ("powershell", "cmd")
    elif os.name == "nt" and call.harness in {"antigravity", "codex", "copilot", "grok"}:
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
        from . import skills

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
            value = pi_path(value, call.env, tool=True)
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
    def record(_old):
        if not session_dir.exists():
            _sweep(root, now=time.time())
        files.private_dir(mark_dir)
        for page in opened:
            files.atomic_write(_marker(mark_dir, page), os.fsencode(_path_key(page)))
        os.utime(session_dir, None)
        return b""

    files.update(root / ".marks", record)


def on_ready(event) -> None:
    """Forget the main agent's reads when turns reports a compaction."""
    if event.source != "compact" or not event.env.get(WRITING_SKILL_ENV):
        return
    mark_dir = _mark_dir(event.session_id, None, event.env)
    if mark_dir is None or not mark_dir.parent.parent.is_dir():
        return

    def clear(_old):
        try:
            shutil.rmtree(mark_dir)
        except FileNotFoundError:
            pass
        return b""

    files.update(mark_dir.parent.parent / ".marks", clear)


def on_for(env) -> bool:
    """The stamp opts in this session when sessions' path reader is available."""
    return bool(env.get(WRITING_SKILL_ENV)) and modules.available("sessions")


def _given_main(call) -> bool:
    from moxi import store as core_store

    from . import listeners, skills, store

    request = call.env.get(listeners.REQUEST_ENV)
    if not request or not call.session_id or call.agent_id is not None:
        return False
    try:
        with store.reading(timeout=0.1, env=call.env) as conn:
            if conn is None:
                return False
            row = store.get(conn, request)
            return (row is not None and row.values.get(skills.WRITING_GIVEN) is True
                    and (row.session_id == call.session_id
                         or any(sid == call.session_id
                                for sid, _ in store.session_ids(conn, request))))
    except (OSError, sqlite3.Error, core_store.StoreError):
        return False


def draft_pages(pages) -> tuple[skills.WritingPage, ...]:
    """Pages whose places give them a folder covered by this guard."""
    return tuple(page for page in pages if _DRAFT_PLACES.intersection(page.places))


def uncovered_drafts(drafts_dir: Path | None, pages) -> tuple[str, ...]:
    """Existing drafts folders that this guard leaves free."""
    from . import skills

    guarded = draft_pages(pages)
    uncovered = skills.uncovered_drafts(drafts_dir, guarded)
    if sys.platform == "darwin":
        covered = {page.name.casefold() for page in guarded}
        return tuple(path for path in uncovered if Path(path).name.casefold() not in covered)
    return uncovered


def _relative(path: Path, root: Path) -> tuple[str, ...] | None:
    """Path components under the drafts root, by spelling or the resolved path."""
    fold = str.casefold if os.name == "nt" or sys.platform == "darwin" else str
    for target, base in ((path, root), (path.resolve(), root.resolve())):
        size = len(base.parts)
        if tuple(map(fold, target.parts[:size])) == tuple(map(fold, base.parts)):
            return target.parts[size:]
    return None


def _direct_paths(call, drafts_dir: Path, turns):
    if call.tool not in _WRITES.get(call.harness, ()):
        return ()
    read_call = call
    if call.harness == "opencode" and call.tool in ("apply_patch", "patch"):
        read_call = replace(call, harness="codex", tool="apply_patch")
    if call.harness == "grok":
        path = _absolute(call.input.get("file_path"), call.cwd)
        return ((path, False, False),) if path is not None else ()
    if call.tool == "NotebookEdit" and call.input.get("edit_mode") == "delete":
        path = _absolute(call.input.get("notebook_path"), call.cwd)
        return ((path, False, False),) if path is not None else ()
    link = modules.load("sessions")
    if not link.ok or link.api is None:
        raise LookupError("the writing rules guard needs sessions")
    if not link.api.named_under(read_call, (drafts_dir,)):
        return ()

    paths = []
    former = None
    for touched in turns.touched_files(read_call):
        value = pi_path(touched.path, call.env, tool=True) if call.harness == "pi" else touched.path
        path = _absolute(value, call.cwd)
        if path is None:
            continue
        rename = touched.kind == "moved-to" and _legacy_file(former, drafts_dir)
        paths.append((path, rename, False))
        former = path if touched.kind == "moved-from" else None
    return paths


def _legacy_file(path: Path | None, drafts_dir: Path) -> bool:
    if path is None:
        return False
    parts = _relative(path, drafts_dir)
    return parts is not None and len(parts) == 1 and path.is_file()


def _shell_paths(call, shell, drafts_dir: Path, turns):
    home = call.env.get("HOME") or call.env.get("USERPROFILE")
    for text, dialect, cwd in shell:
        read = turns.shell_paths(text, dialect=dialect, cwd=cwd, home=home)
        by_command = {}
        for item in (*read.written, *read.resolved):
            parts = by_command.setdefault(id(item.command), (item.command, {}))[1]
            parts.setdefault((item.word, item.redirect, item.path), item)
        for command, found in by_command.values():
            argv = _argv(command, dialect, turns)
            name = _leaf(argv[0]) if argv else ""
            if name in _COPY or name in _MOVE:
                operands = [word for word in command.words if word.text in argv[1:]
                            and not word.text.startswith("-")]
                if len(operands) >= 2:
                    sources = tuple(dict.fromkeys(Path(item.path) for item in found.values()
                                                  if item.word in operands[:-1]
                                                  and item.redirect is None))
                    destinations = tuple(dict.fromkeys(Path(item.path) for item in found.values()
                                                       if item.word == operands[-1]
                                                       and item.redirect is None))
                    for dest in destinations:
                        if _relative(dest, drafts_dir) == ():
                            for source in sources:
                                yield dest / source.name, False, source.is_dir()
                        else:
                            rename = (name in _MOVE and len(sources) == 1
                                      and _legacy_file(sources[0], drafts_dir))
                            yield dest, rename, any(source.is_dir() for source in sources)
                    if destinations:
                        # A copy only reads its sources. Moves may also remove a source.
                        if name in _MOVE:
                            yield from ((source, False, False) for source in sources)
                        found = {key: item for key, item in found.items()
                                 if item.redirect is not None}
            reading = bool(argv) and turns.read_only_command(name, argv[1:])
            for item in found.values():
                if item.redirect is not None:
                    if ">" in item.redirect and item.redirect not in (">&", ">>&"):
                        yield Path(item.path), False, False
                elif not reading and (not item.bare or name in _BARE_PATHS):
                    makes_dir = name in {"md", "mkdir"} or (
                        name in {"new-item", "ni"} and "directory" in map(str.lower, argv[1:]))
                    yield Path(item.path), False, makes_dir


def _draft_requirements(call, shell, drafts_dir: Path, pages, turns):
    """Draft pages required by the call, and an invalid target when it names one."""
    if shell:
        targets = _shell_paths(call, shell, drafts_dir, turns)
    else:
        targets = _direct_paths(call, drafts_dir, turns)
    fold = str.casefold if os.name == "nt" or sys.platform == "darwin" else str
    by_name = {}
    for page in draft_pages(pages):
        by_name.setdefault(fold(page.name), []).append(page)
    required = set()
    for path, rename, makes_dir in targets:
        parts = _relative(path, drafts_dir)
        if not parts:
            continue
        first = drafts_dir / parts[0]
        matching = by_name.get(fold(parts[0]))
        if first.is_dir() or len(parts) > 1 or makes_dir:
            if matching:
                required.update(matching)
            elif not first.is_dir() and not rename:
                return (), path
        elif not first.exists() and not rename:
            return (), path
    return required, None


def _past_options(args: tuple[str, ...], value_options: tuple[str, ...]) -> tuple[str, ...]:
    """Skip options before a subcommand, including their separate values."""
    index = 0
    while index < len(args) and args[index].startswith("-"):
        option = args[index]
        if option in ("--", "--exec-path", "--help", "--html-path", "--info-path",
                      "--man-path", "--version", "-h", "-v"):
            return ()
        index += 2 if option in value_options else 1
    return args[index:]


def _past_repo(args: tuple[str, ...]) -> tuple[str, ...]:
    """Skip repository selection between words of a host command."""
    index = 0
    while index < len(args):
        option = args[index]
        if option in _HOST_VALUE_OPTIONS:
            index += 2
        elif option.startswith(("-R", "--repo=")):
            index += 1
        else:
            break
    return args[index:]


def _action_flags(args: tuple[str, ...], value_options: tuple[str, ...]) -> set[str]:
    """Read flags without mistaking a message or path for a flag."""
    flags = set()
    words = iter(args)
    for word in words:
        if word == "--":
            break
        if word.startswith("-"):
            flags.add(word.removesuffix("=true"))
            if word in value_options:
                next(words, None)
    return flags


def _code_place(argv: tuple[str, ...]) -> str | None:
    """The place named by a direct code-site command that writes."""
    if not argv:
        return None
    name = _leaf(argv[0])
    if name == "git":
        action = _past_options(argv[1:], _GIT_VALUE_OPTIONS)
        if action[:1] != ("commit",):
            return None
        flags = _action_flags(action[1:], (
            "-C", "-F", "-c", "-m", "-t", "--author", "--cleanup", "--date",
            "--file", "--fixup", "--message", "--pathspec-from-file", "--reedit-message",
            "--reuse-message", "--squash", "--template", "--trailer",
        ))
        if flags.isdisjoint({"-h", "-z", "--dry-run", "--help", "--long",
                             "--null", "--porcelain", "--short"}):
            return "code commit"
        return None
    if name not in ("gh", "glab"):
        return None
    group = _past_repo(argv[1:])
    action = _past_repo(group[1:])
    if not action:
        return None
    flags = _action_flags(action[1:], (
        *_HOST_VALUE_OPTIONS, "-F", "-N", "-b", "-m", "-n", "-t", "--body", "--body-file",
        "--description", "--description-file", "--message", "--name", "--notes",
        "--notes-file", "--title",
        *(("-d",) if name == "glab" else ()),
    ))
    if flags.intersection({"-h", "--help"}):
        return None
    key = (name, group[0], action[0])
    if name == "gh" and action[0] == "comment" and flags.intersection(
            {"--delete", "--delete-last", "--web", "-w"}):
        return None
    if group[0] in ("pr", "mr") and action[0] in ("create", "new") and flags.intersection(
            {"--dry-run", "--web", "-w"}):
        return None
    if name == "glab" and group[0] in ("issue", "mr") and action[0] in ("comment", "note"):
        sub = _past_repo(action[1:])
        if sub[:1] == ("draft",):
            draft = _past_repo(sub[1:])
            return "code comment" if draft[:1] in (("create",), ("publish",), ("update",)) else None
        if sub[:1] in (("delete",), ("list",), ("resolve",), ("reopen",)):
            return None
        return "code comment"
    return _CODE_ACTIONS.get(key)


def requirements(call, shell, drafts_dir, pages, turns):
    """Pages a write requires, with an invalid draft target when one is named."""
    required = set()
    if drafts_dir is not None:
        required, invalid = _draft_requirements(call, shell, drafts_dir, pages, turns)
        if invalid is not None:
            return (), invalid
    places = {
        _code_place(_argv(command, dialect, turns))
        for text, dialect, _cwd in shell
        for command in turns.read_shell(text, dialect=dialect).commands
    }
    return tuple(page for page in pages if page in required or places.intersection(page.places)), None


def judge(call):
    """Read the whole call before giving credit for any page it reads."""
    if not on_for(call.env):
        return None
    from . import skills

    skill_dir, drafts_dir = _stamp(call.env)
    main = skill_dir / skills.SKILL_FILE
    pages, _invalid = skills.writing_pages(skill_dir)
    turns = _turns()
    shell = _shell(call)
    asked, invalid = requirements(call, shell, drafts_dir, pages, turns)
    if invalid is not None:
        names = ", ".join(sorted({page.name for page in draft_pages(pages)})) or "none"
        return turns.Deny(f"Save new drafts in a page's folder under {drafts_dir}. "
                          f"{invalid} has no page folder. Available pages: {names}.")
    read = _read_paths(call, main, draft_pages(pages), shell)
    scope = _mark_dir(call.session_id, call.agent_id, call.env)
    if asked:
        if not _given_main(call):
            paths = (main, *(page.path for page in asked))
        else:
            paths = tuple(page.path for page in asked)
        missing = [str(path) for path in paths if not _has_read(scope, path)]
        if missing or read:
            needed = ", ".join(missing or map(str, read))
            return turns.Deny("Read the writing rules in a separate tool call before writing. "
                              f"Pages: {needed}.")
    _mark_read(scope, read)
    return None
