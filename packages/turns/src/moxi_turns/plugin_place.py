"""What turns' placed harness files share: a code file and the settings file beside it,
placed in a harness's own folder so every run of that harness on the machine loads them.

OpenCode's guards plugin (`opencode_plugin`) and Pi's extension (`pi_setup`) are each such
a pair. This module writes a pair (`write_pair`: each file only when its bytes or JSON
differ, the folder made with its parents), takes one out (`remove_pair`), reads a placed
file's bytes and a settings file's JSON (`read_bytes`, `read_json`: None when it doesn't
read), and makes the settings checks both doctor rows share (`settings_checks`). What is a
harness's own, such as how OpenCode reports a plugin active, stays in that harness's
module.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from pathlib import Path


def read_bytes(path: Path) -> bytes | None:
    """`path`'s bytes; None when it doesn't read."""
    try:
        return path.read_bytes()
    except OSError:
        return None


def read_json(path: Path):
    """`path`'s JSON; None when it doesn't read or doesn't parse."""
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None


def write_settings_file(path: Path, settings: dict) -> Path:
    """Write `settings` to `path` as indented JSON, readable by every account (mode
    0o644). Returns `path`; raises `OSError` when it can't be written."""
    from moxi import files

    files.atomic_write(path, json.dumps(settings, indent=1) + "\n", mode=0o644)
    return path


def write_pair(target_dir: Path, code_name: str, code: bytes, settings_name: str,
               settings: dict, *,
               write_settings: Callable[[], object] | None = None) -> bool:
    """Put the code file `code_name` (bytes `code`) and the settings file `settings_name`
    (JSON `settings`) in `target_dir`, making it with its parents; each is written only
    when what is there differs. `write_settings`, when given, writes the settings file in
    place of `write_settings_file`. Returns whether anything was written; raises
    `OSError` when a file can't be written."""
    from moxi import files

    target_dir.mkdir(parents=True, exist_ok=True)
    wrote = False
    target = target_dir / code_name
    if read_bytes(target) != code:
        files.atomic_write(target, code, mode=0o644)
        wrote = True
    if read_json(target_dir / settings_name) != settings:
        if write_settings is None:
            write_settings_file(target_dir / settings_name, settings)
        else:
            write_settings()
        wrote = True
    return wrote


def remove_pair(target_dir: Path, names: Iterable[str], *, drop_empty_dir: bool = False
                ) -> bool:
    """Take each file in `names` out of `target_dir`, leaving every other file in it.
    With `drop_empty_dir`, `target_dir` goes too when it is then empty; a folder that
    still holds anything stays. Returns whether a file was removed; raises `OSError` when
    one can't be."""
    removed = False
    for name in names:
        try:
            (target_dir / name).unlink()
        except FileNotFoundError:
            continue
        removed = True
    if drop_empty_dir:
        try:
            target_dir.rmdir()
        except FileNotFoundError:
            pass
        except OSError:
            if not target_dir.is_dir() or not any(target_dir.iterdir()):
                raise
    return removed


def settings_checks(path: Path, settings, *, key: str, noun: str, unguarded: str,
                    here: Callable[[], list[str] | None], record: str,
                    absolute: bool = False) -> tuple[str | None, list[str]]:
    """The checks a placed settings file `settings` (read from `path`) passes or fails in
    a doctor row: the reason it fails, or None, and its warnings.

    It fails when it doesn't read or its `key` isn't a list of words (with `absolute`,
    one whose first word is an absolute path), saying it doesn't name the `noun`, and
    when that command isn't there; each failure ends with `unguarded`, what the harness
    does then. It warns when the command differs from `here()` (this environment's, None
    when it has none) and when its `guards_seen` isn't `record`."""
    command = settings.get(key) if isinstance(settings, dict) else None
    if not (isinstance(command, list) and command
            and all(isinstance(a, str) for a in command)) \
            or (absolute and not Path(command[0]).is_absolute()):
        named = f"an absolute {noun}" if absolute else f"the {noun}"
        return f"{path} doesn't name {named}, so {unguarded}", []
    if not Path(command[0]).is_file():
        return (f"{path} names a {noun} that isn't there ({command[0]}), so "
                f"{unguarded}"), []
    warns = []
    expected = here()
    if expected is not None and command != expected:
        warns.append(f"its settings name another environment's {noun} ({command[0]})")
    if settings.get("guards_seen") != record:
        warns.append("its settings name another record of the last guard table")
    return None, warns


__all__ = ["read_bytes", "read_json", "remove_pair", "settings_checks", "write_pair",
           "write_settings_file"]
