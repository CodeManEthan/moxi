"""The scan of a build's settings: each key it adds with an off default, or whose
default it turns off, which its build report's switches must name.

`scan(git, head, base)` reads with git each `settings.toml` that changed between `base`
and `head` and sits in a package whose `pyproject.toml` at `head` declares a
`moxi.modules` entry point for it, so another project's look-alike file is never read.
The nearest `pyproject.toml` above the file is the package's; the entry point whose
package is the file's folder names the module. An entry point's package is the core's:
the announcement itself when it is a package, else the package it sits in. Each side is parsed with the core's own
reader, `moxi.config.Schema.parse`, so a key is what the core calls a key, and a
retired key is skipped.

A default is off when it is `false`, `0`, `""`, `[]`, `{}`, or, for an enum, `"off"`
or `"none"`. A new switch table is one key (its default is `{}`). Entries of a switch
table named in code, units and install steps are not in `settings.toml`, and the scan
does not see them.

It reads only: nothing is written.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass

from .gitreads import Git

#: The file the scan reads.
SETTINGS = "settings.toml"
#: The entry point group a package's module is declared under.
ENTRY_POINTS = "moxi.modules"
#: The enum values that are off.
OFF_WORDS = ("off", "none")


@dataclass(frozen=True)
class Off:
    """A key the build leaves off by default: `key` as `MODULE:KEY`, the `file` it is
    declared in, its `default`, and whether it is `new` (else its default became
    off)."""

    key: str
    file: str
    default: object
    new: bool


@dataclass(frozen=True)
class Unreadable:
    """A `settings.toml` of a module the core's reader refuses at `commit`, with the
    reader's words (`said`)."""

    file: str
    commit: str
    said: str


@dataclass(frozen=True)
class Scanned:
    """What the scan found: the keys left off, and the files it could not read."""

    off: tuple[Off, ...] = ()
    unreadable: tuple[Unreadable, ...] = ()


def is_off(key) -> bool:
    """Whether the declared `key` (a `moxi.config.Key`) has an off default."""
    default = key.default
    if isinstance(default, bool):
        return default is False
    if isinstance(default, (int, float)):
        return default == 0
    if isinstance(default, (str, list, dict)) and not default:
        return True
    return key.type == "enum" and default in OFF_WORDS


def module_of(git: Git, head: str, path: str) -> str | None:
    """The module whose settings the file `path` holds at `head`: the `moxi.modules`
    entry point of the nearest `pyproject.toml` above it whose package (the
    announcement when it is a package, else the package it sits in) is the file's
    folder. None when there is none."""
    parts = path.split("/")[:-1]
    for cut in range(len(parts), -1, -1):
        text = git.text_at(head, "/".join([*parts[:cut], "pyproject.toml"]))
        if text is None:
            continue
        try:
            declared = tomllib.loads(text)
        except tomllib.TOMLDecodeError:
            return None
        points = ((declared.get("project") or {}).get("entry-points") or {}).get(
            ENTRY_POINTS) or {}
        inside = "/".join(parts[cut:])
        for name, target in points.items():
            if _holds(git, head, "/".join(parts), inside, str(target).partition(":")[0]):
                return str(name)
        return None
    return None


def _under(inside: str, dotted: str) -> bool:
    """Whether the folder `inside` (from its `pyproject.toml`) ends in the folders of
    the dotted name `dotted`."""
    tail = dotted.replace(".", "/")
    return bool(dotted) and (inside == tail or inside.endswith("/" + tail))


def _holds(git: Git, head: str, file_dir: str, inside: str, target: str) -> bool:
    """Whether `file_dir` (from the repo's top; `inside` from its `pyproject.toml`) is
    the package of the announcement `target` at `head`, by the core's rule: the
    announcement itself when it is a package (its folder holds `__init__.py`), else the
    package it sits in."""
    parent, _dot, last = target.rpartition(".")
    if _under(inside, target):
        return git.text_at(head, f"{file_dir}/__init__.py") is not None
    return _under(inside, parent) and git.text_at(
        head, f"{file_dir}/{last}/__init__.py") is None


def _schema(git: Git, commit: str, path: str, unreadable: list[Unreadable]):
    """The schema of `path` at `commit`, None when the commit has no such file or the
    reader refuses it (then named in `unreadable`)."""
    from moxi.config import ConfigError, Schema

    text = git.text_at(commit, path)
    if text is None:
        return None
    try:
        return Schema.parse(text, source=path)
    except ConfigError as exc:
        unreadable.append(Unreadable(file=path, commit=commit, said=str(exc)))
        return None


def scan(git: Git, head: str, base: str) -> Scanned:
    """The keys of the modules' `settings.toml` files changed from `base` to `head`
    that are new at `head` with an off default, or whose default became off."""
    off: list[Off] = []
    unreadable: list[Unreadable] = []
    changed = sorted(path for path in git.changed_paths(base, head)
                     if path.rpartition("/")[2] == SETTINGS)
    for path in changed:
        module = module_of(git, head, path)
        if module is None:
            continue
        now = _schema(git, head, path, unreadable)
        if now is None:
            continue
        was = _schema(git, base, path, unreadable)
        for key in now.live():
            if not is_off(key):
                continue
            before = None if was is None else was.keys.get(key.name)
            new = before is None or before.retired is not None
            if new or not is_off(before):
                off.append(Off(key=f"{module}:{key.name}", file=path,
                               default=key.default, new=new))
    return Scanned(off=tuple(off), unreadable=tuple(unreadable))


__all__ = ["ENTRY_POINTS", "OFF_WORDS", "SETTINGS", "Off", "Scanned", "Unreadable",
           "is_off", "module_of", "scan"]
