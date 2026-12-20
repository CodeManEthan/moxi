"""The rules a project's key, root, agent names and kind names follow.

A key is what other modules store to name a project, and some of them use it as a folder
name. So a key is refused if Linux, macOS or Windows would read it as a folder name other
than as spelled: it holds only letters, digits, `.`, `_` and `-`; it starts with a letter
or a digit; it does not end with `.` (Windows drops a trailing dot, so `proj.` and `proj`
would share a folder); and it is not a Windows device name (`con`, `nul`, `com1` and the
rest), with or without an extension (`con.txt`). Keys are also unique ignoring case, and
looked up ignoring case, which the store enforces, so two keys never share a folder on a
case-insensitive disk.

A root is an absolute path, stored normalized (`os.path.normpath`) with its symlinks left
as written, so the user sees what they typed. Roots are unique after `os.path.normcase`,
which the store enforces. A root that doesn't exist yet is allowed: a project may be added
before it is cloned.

An agent name is a non-empty string with no whitespace or control characters, stored as
given and matched exactly. Whether it is a live identity anywhere is not projects'
question.

A kind name follows the key's alphabet: letters, digits, `.`, `_` and `-`, starting with a
letter or digit.

A directory entry's name (the keys of `Project.dirs`) is a lower-case letter, then
lower-case letters, digits, `-` and `_`, at most 32 characters; `notes` is reserved while
`notes_root` is its own field. A stored directory path is absolute, or relative with no
`..` part; `--dir NAME=PATH` on the command line takes an absolute path (`~` expanded).
"""

from __future__ import annotations

import os
import re
import unicodedata

from moxi import names

from .errors import Refused

#: A kind name's alphabet, which is a key's.
_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

#: A directory entry's name: a lower-case letter, then lower-case letters, digits, `-`
#: and `_`, at most 32 characters.
DIR_NAME = re.compile(r"[a-z][a-z0-9_-]{0,31}")

#: Directory entry names kept for a field of their own.
RESERVED_DIR_NAMES = frozenset({"notes"})

#: The names Windows keeps for devices, with or without an extension: the core's.
DEVICE_NAMES = names.DEVICE_NAMES

_KEY_RULE = ("a key holds only letters, digits, '.', '_' and '-', starts with a letter or "
             "a digit and doesn't end with '.'")

_DIR_NAME_RULE = ("a directory name is a lower-case letter, then lower-case letters, "
                  "digits, '-' and '_', at most 32 characters")


def check_key(key: object) -> str:
    """`key` when it is a valid key; else `Refused`, saying which rule it breaks. The rule
    is the core's portable-name rule (`moxi.names.portable_fault`)."""
    if not isinstance(key, str) or not key:
        raise Refused("a project needs a key", _KEY_RULE)
    fault = names.portable_fault(key)
    if fault is None:
        return key
    stem = key.split(".", 1)[0]
    # A device-name stem breaks only the device part, so the key breaks that part alone
    # when its fault is the stem's.
    if stem.lower() in DEVICE_NAMES and fault == names.portable_fault(stem):
        raise Refused(f"{key!r} is not a valid project key: {fault}", "pick another key")
    raise Refused(f"{key!r} is not a valid project key", _KEY_RULE)


def absolutize(path: str, cwd: str | None = None) -> str:
    """`path` as a command line means it: `~` expanded, made absolute against `cwd` (the
    working directory by default) and normalized. Symlinks are left as written."""
    path = os.path.expanduser(os.fspath(path))
    if not os.path.isabs(path):
        path = os.path.join(cwd if cwd is not None else os.getcwd(), path)
    return os.path.normpath(path)


def check_root(root: object, what: str = "root") -> str:
    """`root` normalized, when it is an absolute path; else `Refused`. `what` names the
    field in the message (`root` or `notes_root`)."""
    if not isinstance(root, str) or not root or "\0" in root:
        raise Refused(f"a project's {what} is a path", f"give the {what} as a directory")
    if not os.path.isabs(root):
        raise Refused(f"the {what} {root!r} is not an absolute path",
                      f"give the {what} as an absolute path")
    return os.path.normpath(root)


def same_root(a: str, b: str) -> bool:
    """Whether two stored roots are one root by the store's uniqueness rule."""
    return os.path.normcase(a) == os.path.normcase(b)


def _bad_char(ch: str) -> bool:
    return ch.isspace() or unicodedata.category(ch) in ("Cc", "Cf", "Cs")


def check_agent(name: object, what: str = "agent") -> str:
    """`name` when it is a valid agent name; else `Refused`. `what` names the role in the
    message (`agent` or `lead`)."""
    if not isinstance(name, str) or not name:
        raise Refused(f"the {what} needs a name", "give a name with no spaces")
    if any(_bad_char(ch) for ch in name):
        raise Refused(f"the {what} name {name!r} holds whitespace or a control character",
                      "give a name with no spaces or control characters")
    return name


def check_kind_name(name: object) -> str:
    """`name` when it is a valid kind name; else `Refused`."""
    if not isinstance(name, str) or not _KEY.fullmatch(name):
        raise Refused(f"{name!r} is not a valid kind name",
                      "a kind name holds only letters, digits, '.', '_' and '-' and "
                      "starts with a letter or a digit")
    return name


def check_dir_name(name: object) -> str:
    """`name` when it is a valid directory entry name and not reserved; else `Refused`."""
    if not isinstance(name, str) or not name:
        raise Refused("a directory entry needs a name", _DIR_NAME_RULE)
    if name in RESERVED_DIR_NAMES:
        raise Refused(f"the directory name {name!r} is reserved while notes_root is "
                      "its own field", "use --notes-root and --no-notes-root for notes")
    if not DIR_NAME.fullmatch(name):
        raise Refused(f"{name!r} is not a valid directory name", _DIR_NAME_RULE)
    return name


def check_dir_path(path: object, name: str = "", *, relative_ok: bool = True) -> str:
    """`path` normalized, when it is an absolute path or (with `relative_ok`) a relative
    path with no `..` part; else `Refused`."""
    label = f"directory {name!r}" if name else "a directory"
    if not isinstance(path, str) or not path or "\0" in path:
        raise Refused(f"{label} needs a path", "give a path")
    drive, rest = os.path.splitdrive(path)
    # Windows reads a path that starts with one slash from whichever drive is current, and
    # Python 3.12 still calls it absolute there.
    rooted = os.name == "nt" and not drive and rest.startswith(("/", "\\"))
    if os.path.isabs(path) and not rooted:
        return os.path.normpath(path)
    if not relative_ok:
        raise Refused(f"the path {path!r} for {label} is not an absolute path",
                      "give an absolute path, or one starting with ~")
    if drive or rooted:
        raise Refused(f"the path {path!r} for {label} is not an absolute or relative path",
                      "give an absolute path, or a relative path with no '..' part")
    parts = (rest.replace("\\", "/") if os.name == "nt" else rest).split("/")
    if ".." in parts:
        raise Refused(f"the path {path!r} for {label} holds a '..' part",
                      "give an absolute path, or a relative path with no '..' part")
    return os.path.normpath(path)


def expand_dir_path(path: str, name: str = "") -> str:
    """`path` as `--dir NAME=PATH` means it: `~` expanded, must be absolute, normalized
    with symlinks left as written."""
    if not isinstance(path, str) or not path or "\0" in path:
        return check_dir_path(path, name, relative_ok=False)
    return check_dir_path(os.path.expanduser(path), name, relative_ok=False)


__all__ = [
    "DEVICE_NAMES",
    "DIR_NAME",
    "RESERVED_DIR_NAMES",
    "absolutize",
    "check_agent",
    "check_dir_name",
    "check_dir_path",
    "check_key",
    "check_kind_name",
    "check_root",
    "expand_dir_path",
    "same_root",
]
