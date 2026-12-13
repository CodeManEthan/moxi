"""`copy-back`: a hand edit in a harness's copy of an item, copied into the loadout folder.

Where loadout places an item as a copy (skills are copied on a machine that can't link,
or `skills.form` says `copy`), an edit made where the harness reads it lands in the
harness's copy, not in the folder; and an editor that saves over loadout's link leaves a
file of its own there. `status` reads either as `blocked` with the view's `edited`. This
verb copies what stands there into the item's source in the folder:

- It acts only on a row that reads `blocked` with `edited` (`planner.edited`), named by
  `<kind>:<name>@<harness>` (one harness) in the section given, or in the one section
  that has such a row. It writes only into the loadout folder: an item whose source lies
  outside it (its own `source` key elsewhere, a project's own copy, or the file loadout
  makes for Codex or OpenCode from an agent) is refused.
- It reads the whole copy first, never following a link. A link the copy and the folder
  hold alike, at the same path with the same text, is left as it is; any other link, and
  a path that is a file in one and a folder in the other, is refused, since copying it
  would write something that isn't the copy's bytes. The copy's mark (`moxi.place.MARK`)
  and the paths the mark calls volatile are not the item's and are left out.
- Before any write, each file of the folder it writes over or takes out is kept under
  the core's `displaced/` folder, as `<stamp>/folder/<file name>`
  (`moxi_loadout.displaced`), and the outcome's `kept` names each copy with the command
  that puts it back (making its folder first when the copy lost that folder too). A copy that can't be made stops the run before anything is written.
- Then it writes each file the copy changed or added (with the copy's permission bits),
  takes out each file and empty folder the copy no longer has, and changes nothing else.

It refuses, with exit 3 and nothing written, when the row isn't `blocked` with `edited`,
the copy or the folder can't be read, the copy holds a link or a path of another kind,
or the copy holds what the folder holds already. It runs under install's locks
(`install.locks`), so it never runs beside an install.

Afterwards the harness's copy holds what the folder holds, and `status` reads the row
`stale` (`planner.Want.same_as_source`): the next install moves the copy aside under
`displaced/` and links or copies the item as usual.
"""

from __future__ import annotations

import json
import os
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from moxi.exit import ERROR, REFUSED, TEMPFAIL

from moxi_loadout import displaced, install, planner, view
from moxi_loadout.manifest import USER, ManifestError, parse_id
from moxi_loadout.planner import Scope

#: Where the folder's files a copy-back writes over are kept, in place of a harness's
#: name, under the run's stamp in `displaced/`.
KEPT_UNDER = "folder"


@dataclass(frozen=True)
class Node:
    """One path of a tree: `kind` `file` (its `data` and permission bits `mode`), `dir`,
    or `link` (its `text`)."""

    kind: str
    data: bytes | None = None
    mode: int = 0
    text: str | None = None

    def same(self, other: Node) -> bool:
        """Whether two paths hold the same: kind, bytes, link text. Modes don't count, as
        the placer's hash doesn't count them."""
        return (self.kind, self.data, self.text) == (other.kind, other.data, other.text)


class Refusal(Exception):
    """The copy-back can't be made; nothing was written. Its text is the line."""


def _is_link(path: str) -> bool:
    return os.path.islink(path) or os.path.isjunction(path)


def _skipped(path: str) -> tuple[str, ...]:
    """What a copied folder's mark says isn't the item's: the mark, and its volatile
    paths."""
    from moxi import place

    try:
        with open(os.path.join(path, place.MARK), encoding="utf-8") as fh:
            mark = json.load(fh)
    except (OSError, ValueError):
        mark = None
    volatile = mark.get("volatile") if isinstance(mark, dict) else None
    extra = tuple(v for v in volatile if isinstance(v, str)) if isinstance(volatile, list) \
        else ()
    return (place.MARK, *extra)


def read_tree(path: str | os.PathLike, *, skip: tuple[str, ...] = ()) -> dict[str, Node]:
    """Every path at and under `path` by its path relative to it (`""` for `path` itself
    when it is a file or a link), never following a link: a link is read as its text. A
    relative path `skip` names, with everything under it, is left out. Raises `OSError`
    when anything can't be read."""
    top = os.fspath(path)
    if _is_link(top):
        return {"": Node("link", text=os.readlink(top))}
    if not os.path.isdir(top):
        with open(top, "rb") as fh:
            data = fh.read()
        return {"": Node("file", data, stat.S_IMODE(os.stat(top).st_mode))}
    out: dict[str, Node] = {}

    def walk(current_dir: str, prefix: str) -> None:
        with os.scandir(current_dir) as found:
            entries = sorted(found, key=lambda e: e.name)
        for entry in entries:
            rel = prefix + entry.name
            if any(rel == s or rel.startswith(s + "/") for s in skip):
                continue
            if _is_link(entry.path):
                out[rel] = Node("link", text=os.readlink(entry.path))
            elif entry.is_dir(follow_symlinks=False):
                out[rel] = Node("dir")
                walk(entry.path, rel + "/")
            else:
                with open(entry.path, "rb") as fh:
                    data = fh.read()
                out[rel] = Node("file", data, stat.S_IMODE(os.stat(entry.path).st_mode))

    walk(top, "")
    return out


def same(target: str | os.PathLike, source: str | os.PathLike) -> bool:
    """Whether what stands at `target` holds what `source` holds: the same paths, each of
    the same kind with the same bytes or link text, a copy's mark and volatile paths left
    out. Raises `OSError` when either can't be read."""
    skip = _skipped(os.fspath(target)) if os.path.isdir(target) else ()
    theirs, ours = read_tree(target, skip=skip), read_tree(source, skip=skip)
    return theirs.keys() == ours.keys() and all(theirs[k].same(ours[k]) for k in theirs)


@dataclass
class Changes:
    """What a copy-back writes into the source: files to write (`write`, new or changed),
    files to take out (`drop`), folders to make (`make`) and to take out (`unmake`), each
    by its path relative to the source."""

    write: list[str]
    drop: list[str]
    make: list[str]
    unmake: list[str]

    def __bool__(self) -> bool:
        return bool(self.write or self.drop or self.make or self.unmake)


def changes(theirs: dict[str, Node], ours: dict[str, Node]) -> Changes:
    """What makes the source's tree `ours` hold the copy's tree `theirs`, or `Refusal`
    for a link that differs or a path whose kind differs."""
    out = Changes([], [], [], [])
    for rel in sorted(theirs.keys() | ours.keys()):
        a, b = theirs.get(rel), ours.get(rel)
        if a is not None and b is not None and a.same(b):
            continue
        shown = rel or "the item"
        if (a is not None and a.kind == "link") or (b is not None and b.kind == "link"):
            raise Refusal(f"{shown} is a link in the copy or in the folder, and they differ; "
                          "copy-back copies files and folders only, so copy it by hand")
        if a is not None and b is not None and a.kind != b.kind:
            raise Refusal(f"{shown} is a {a.kind} in the copy and a {b.kind} in the folder; "
                          "copy it by hand")
        if a is None:
            (out.unmake if b.kind == "dir" else out.drop).append(rel)
        elif a.kind == "dir":
            out.make.append(rel)
        else:
            out.write.append(rel)
    out.unmake.sort(key=lambda rel: rel.count("/"), reverse=True)
    return out


def copy_back(ident: str, scope: Scope = Scope(), *, loadout_dir=None,
              resolver=planner.resolve_key,
              say: Callable[[str], object] | None = None) -> install.Outcome:
    """Copy the edit in the harness's copy of `ident` (`<kind>:<name>@<harness>`) into its
    source in the folder, under install's locks; `scope`'s sections, when named, choose
    the row. See the module's docs. Every line lands in the outcome's `lines`; `say`, when
    given, is also told the line that it waits for the core lock, as it waits. Raises
    `ManifestError` for an id that isn't one item for one harness."""
    from moxi import files

    try:
        parsed = parse_id(ident)
    except ValueError as exc:
        raise ManifestError(None, [str(exc)]) from None
    if parsed.harness == "*":
        raise ManifestError(None, [f"{ident!r}: name one harness; copy-back copies one "
                                   "harness's copy"])
    lines: list[str] = []

    def tell(line: str) -> None:
        lines.append(line)
        if say is not None:
            say(line)

    keeper = displaced.Keeper()
    item_scope = Scope(user=scope.user, projects=scope.projects,
                       item=(parsed.kind, parsed.name))
    try:
        with install.locks(tell):
            try:
                code = _copy_back(parsed, item_scope, loadout_dir, resolver, keeper,
                                  lines.append)
            except Refusal as exc:
                lines.append(f"{ident}: {exc}; nothing was written")
                code = REFUSED
            after = install.status(item_scope, loadout_dir=loadout_dir, resolver=resolver)
    except files.LockTimeout as exc:
        lines.append(f"{exc}; an install is running, so try again later")
        return install.Outcome(lines=lines, code=TEMPFAIL, kept=keeper.kept)
    rows = [r for r in after.rows if r.harness == parsed.harness]
    return install.Outcome(rows, lines, after.notes, code, kept=keeper.kept)


def _copy_back(parsed, scope: Scope, loadout_dir, resolver, keeper: displaced.Keeper,
               say: Callable[[str], object]) -> int:
    done = install.status_plan(scope, loadout_dir=loadout_dir, resolver=resolver)
    facts = view.row_facts(done)
    found = [(row, src, fact) for row, (kind, src), fact
             in zip(done.outcome.rows, done.sources, facts)
             if kind == "want" and row.harness == parsed.harness]
    ident = str(parsed)
    if not found:
        where = _where(scope)
        raise Refusal(f"{where} lists no {parsed.kind} {parsed.name} for {parsed.harness}")
    edited = [(row, want) for row, want, fact in found if fact["edited"]]
    if not edited:
        row = found[0][0]
        state = f"{row.state} ({row.reason})" if row.reason else row.state
        raise Refusal(f"it reads {state}; copy-back copies only an edit made in "
                      "loadout's own copy or over its link, which reads blocked")
    if len(edited) > 1:
        raise Refusal("more than one section has it edited; name one with --user or "
                      "--project P")
    row, want = edited[0]
    target, source = str(row.target), os.fspath(want.item.source)
    top_dir = os.fspath(done.plan.loadout_dir)
    if not _inside(source, top_dir):
        raise Refusal(f"its source {source} is outside the loadout folder {top_dir}; "
                      "copy the edit there by hand")
    try:
        skip = _skipped(target) if os.path.isdir(target) else ()
        theirs = read_tree(target, skip=skip)
    except OSError as exc:
        raise Refusal(f"the copy at {target} can't be read ({exc.strerror or exc})") from None
    try:
        ours = read_tree(source, skip=skip)
    except OSError as exc:
        raise Refusal(f"the folder's {source} can't be read ({exc.strerror or exc})") from None
    todo = changes(theirs, ours)
    if not todo:
        raise Refusal(f"the copy at {target} holds what {source} holds already")
    paths = {rel: os.path.normpath(os.path.join(source, rel)) if rel else source
             for rel in theirs.keys() | ours.keys()}
    try:
        for rel in [*todo.write, *todo.drop]:
            if rel in ours:
                # A file taken out with its folder: its way back makes the folder first.
                up = rel.rpartition("/")[0]
                make = paths[up] if up in todo.unmake else None
                keeper.copy(paths[rel], KEPT_UNDER, ours[rel].data, make=make, say=say)
    except OSError as exc:
        raise Refusal(f"a copy of the folder's files couldn't be kept under "
                      f"{displaced.root()} ({exc.strerror or exc})") from None
    from moxi.files import atomic_write

    try:
        for rel in todo.make:
            os.makedirs(paths[rel], exist_ok=True)
        for rel in todo.write:
            atomic_write(paths[rel], theirs[rel].data, mode=theirs[rel].mode or 0o644)
        for rel in todo.drop:
            os.unlink(paths[rel])
        for rel in todo.unmake:
            os.rmdir(paths[rel])
    except OSError as exc:
        say(f"copy-back stopped writing into {source}: {exc}; the folder's files as they "
            "were are kept as said above")
        return ERROR
    count = len(todo.write) + len(todo.drop)
    say(f"copied the edit in {target} into {source}"
        + (f" ({count} files)" if count > 1 else ""))
    say(f"{ident}: the folder holds the edit now; the next install places it again")
    return 0


def _where(scope: Scope) -> str:
    named = scope.sections()
    if not named:
        return "loadout.toml"
    return " or ".join(sorted("user" if s == USER else f"project {s}" for s in named))


def _inside(path: str, top_dir: str) -> bool:
    real, top = os.path.realpath(path), os.path.realpath(top_dir)
    return real == top or real.startswith(top.rstrip(os.sep) + os.sep)


__all__ = ["KEPT_UNDER", "Node", "Refusal", "Changes", "read_tree", "same", "changes",
           "copy_back"]
