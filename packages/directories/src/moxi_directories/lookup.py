"""Where a session's folder of each directory kind is: the lookup.

"A is under B" (B itself included) compares the case-folded (`os.path.normcase`)
absolute spellings of A and B, and of each one's real path; any of the four pairs that
matches by path parts counts, so a symlinked home or root resolves and Windows compares
without case.
"""

from __future__ import annotations

import os


def _parts(path: str, flavour) -> list[str]:
    """`path`'s parts: its anchor (drive and root) first, then each folder name."""
    drive, rest = flavour.splitdrive(path)
    seps = flavour.sep + (flavour.altsep or "")
    anchor = drive + (flavour.sep if rest[:1] and rest[:1] in seps else "")
    names = [p for p in rest.replace(flavour.altsep or flavour.sep, flavour.sep)
             .split(flavour.sep) if p]
    return [anchor, *names]


def _spellings(path: str, flavour, *, real: bool) -> list[str]:
    spelled = flavour.normpath(path)
    out = [spelled]
    if real:
        resolved = os.path.realpath(spelled)
        if resolved != spelled:
            out.append(resolved)
    return out


def below(path, root, *, flavour=os.path, real: bool | None = None) -> tuple[str, ...] | None:
    """The folder names of `path` below `root` (empty for `root` itself), or None when
    `path` is not under `root`. Both are absolute. The names come from `path`'s own
    spelling (or its real path's, for a pair only the real paths match).

    `flavour` is `os.path` or one of `posixpath` and `ntpath`, so another OS's path
    shapes can be compared as pure strings; real paths are read only for `os.path`
    (`real` overrides that)."""
    if real is None:
        real = flavour is os.path
    path, root = os.fspath(path), os.fspath(root)
    for p in _spellings(path, flavour, real=real):
        p_parts = _parts(p, flavour)
        p_folded = _parts(flavour.normcase(p), flavour)
        for r in _spellings(root, flavour, real=real):
            r_folded = _parts(flavour.normcase(r), flavour)
            if p_folded[:len(r_folded)] == r_folded:
                return tuple(p_parts[len(r_folded):])
    return None


def under(path, root, **kw) -> bool:
    """True when `path` is `root` or inside it (see `below`)."""
    return below(path, root, **kw) is not None


def nested(a, b, **kw) -> bool:
    """True when `a` is, contains or lies inside `b`."""
    return under(a, b, **kw) or under(b, a, **kw)


__all__ = ["below", "under", "nested"]
