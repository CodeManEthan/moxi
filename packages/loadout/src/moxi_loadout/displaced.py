"""What one install run keeps under the core's `displaced/` folder, and how to put it back.

**No loadout write destroys bytes loadout cannot show it wrote.** Before a write of
loadout's goes over a file, or an entry of a file, that isn't what loadout last wrote
there, the run keeps a copy of those bytes here first; a copy that can't be made stops
that write. The core placer keeps what isn't its own the same way, by moving it here.

The folder is the core's, `DATA/moxi/displaced/`, laid out as the placer lays it:
`<UTC stamp>/<harness>/<file name>` (`copy-back` keeps the loadout folder's own files
under `folder` in place of a harness), the stamp a UTC time like 20261116T093000Z taken once per run, a
taken name followed by `-2`, `-3`. A copy is written 0600 in private folders, since a
harness file can hold a server's secrets. Nothing in loadout deletes under this folder: a
copy stays until the user deletes it.

`Keeper.kept` names each copy for the run's outcome, `{target, copy, how, id, back}`:

- `how`: `copied` (loadout wrote a copy, then wrote the target), `replaced` (the placer
  moved it aside and placed loadout's there) or `moved` (the placer moved it aside on a
  removal, and the target is now empty);
- `id`: the row's `<kind>:<name>@<harness>`, None for a harness file's copy, which can
  hold several entries, and for a file of the loadout folder `copy-back` wrote over;
- `back`: the command that puts it back, for the platform the run is on, its paths
  quoted: `cp` for `copied`, `mv` for `moved`, and for `replaced`
  `moxi loadout disable <id>` with the row's section first (`moxi loadout global remove`
  for the global file), since loadout's placement stands at the target until the item is
  off there. A `copied` one whose target's folder the run took out (`copy-back`, where the
  copy lost a folder of the source) makes that folder first: `mkdir -p <folder> && cp`.

On Windows each way back is one PowerShell line, ending `# PowerShell` so the line names
its shell: `Copy-Item` and `Move-Item` with `-Force -LiteralPath`, the folder made first
with `New-Item -ItemType Directory -Force -Path <folder> | Out-Null;`, and a step that
must succeed first joined by `; if ($?) { ... }`, which Windows PowerShell 5.1 reads as
well as PowerShell 7 (5.1 has no `&&`). PowerShell is the shell Windows Terminal opens,
and no one line holds in both it and cmd: cmd's `copy /y` and `&` don't parse there, and
a line that starts one shell from the other breaks on a `$`, `%` or `&` in a path, or
(encoded) can't be read before it is run. Paths are in single quotes, inside which PowerShell reads nothing but a
quote, so a `'` (or a typographic one, which PowerShell reads as a quote too) is doubled.
"""

from __future__ import annotations

import os
import shlex
import time
from pathlib import Path

#: How a run's stamp folder is named (UTC), as the placer names its own.
STAMP = "%Y%m%dT%H%M%SZ"
#: The values of `how`.
HOWS = ("copied", "replaced", "moved")


def root() -> Path:
    """The core's `displaced/` folder."""
    from moxi import paths

    return paths.core().data_dir() / "displaced"


def _windows() -> bool:
    return os.name == "nt"


class Keeper:
    """One run's copies and the moves the placer told the run of, in `kept`."""

    def __init__(self) -> None:
        self.kept: list[dict] = []
        self._stamp: str | None = None

    def copy(self, target: str | os.PathLike, harness: str, data: bytes, *,
             ident: str | None = None, make: str | os.PathLike | None = None,
             say=None) -> Path:
        """Keep `data`, the bytes at `target` just before a write goes over them, under
        `<stamp>/<harness>/`; say so through `say`. `make` names the folder the way back
        makes first, when the run takes out the target's folder. Raises `OSError` when the
        copy can't be made, and then the write must not be made."""
        from moxi.files import atomic_write, private_dir

        stamp = self._stamp or time.strftime(  # noqa: MX7 -- a stored UTC stamp
            STAMP, time.gmtime())
        harness_dir = private_dir(root() / stamp / (harness or "dest"))
        name = Path(target).name
        dest, n = harness_dir / name, 1
        while os.path.lexists(dest):
            n += 1
            dest = harness_dir / f"{name}-{n}"
        atomic_write(dest, data, mode=0o600)
        self._stamp = stamp
        self._add(target, dest, "copied", ident, None, make)
        if say is not None:
            say(f"kept a copy of {target} at {dest}")
        return dest

    def moved(self, target: str | os.PathLike, copy: str | os.PathLike, *, how: str,
              ident: str | None, section: str | None = None) -> None:
        """Name a move the placer made: `how` `replaced` or `moved`; `section` the row's
        section (`user` or a project section), for the way back of a `replaced` one."""
        self._add(target, copy, how, ident, section)

    def _add(self, target, copy, how: str, ident, section, make=None) -> None:
        self.kept.append({"target": os.fspath(target), "copy": os.fspath(copy),
                          "how": how, "id": ident,
                          "back": back(how, copy, target, ident=ident, section=section,
                                       make=make)})


def back(how: str, copy, target, *, ident: str | None = None,
         section: str | None = None, make=None) -> str:
    """The command that puts the copy at `copy` back at `target`, making the folder
    `make` first when given (`copied` only). See the module's docs."""
    if _windows():
        return _back_powershell(how, copy, target, ident=ident, section=section,
                                make=make)
    q = shlex.quote
    paths = f"{q(os.fspath(copy))} {q(os.fspath(target))}"
    if how == "copied":
        put = f"cp {paths}"
        return put if make is None else f"mkdir -p {q(os.fspath(make))} && {put}"
    mv = f"mv {paths}"
    if how == "moved" or ident is None:
        return mv
    return f"{_first(ident, section, q)} && {mv}"


#: What ends each way back on Windows: the shell it holds in, as a comment in it.
POWERSHELL = "# PowerShell"


def _back_powershell(how: str, copy, target, *, ident, section, make) -> str:
    q = _quote_powershell
    paths = f"-LiteralPath {q(os.fspath(copy))} -Destination {q(os.fspath(target))}"
    if how == "copied":
        line = f"Copy-Item -Force {paths}"
        if make is not None:
            line = (f"New-Item -ItemType Directory -Force -Path {q(os.fspath(make))} "
                    f"| Out-Null; {line}")
    else:
        line = f"Move-Item -Force {paths}"
        if how != "moved" and ident is not None:
            line = f"{_first(ident, section, q)}; if ($?) {{ {line} }}"
    return f"{line} {POWERSHELL}"


def _first(ident: str, section: str | None, q) -> str:
    """What turns a `replaced` row's item off where it stands, before the move back."""
    from moxi_loadout.manifest import USER

    if ident.startswith("global:"):
        return "moxi loadout global remove"
    flag = "" if section is None else (" --user" if section == USER
                                       else f" --project={q(section)}")
    return f"moxi loadout disable {q(ident)}{flag}"


#: The quotes PowerShell ends a single-quoted string at: `'` and the typographic ones.
_PS_QUOTES = "'\u2018\u2019\u201a\u201b"


def _quote_powershell(text: str) -> str:
    """`text` as one PowerShell single-quoted string: each quote doubled, nothing else
    read inside it (`$`, a backtick, `&` and `;` are plain there)."""
    return "'" + "".join(c * 2 if c in _PS_QUOTES else c for c in text) + "'"


__all__ = ["STAMP", "HOWS", "POWERSHELL", "Keeper", "root", "back"]
