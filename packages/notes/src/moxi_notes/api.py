"""The notes API, interfaces 1 to 3: where a session's notes live, its handoffs folder,
the inbox one-offs, the frontmatter reader and validation; interface 2 adds the
per-project exports, and interface 3 a notes folder as it stood at a moment.

A module reaches it through the core, `available()` first and `load()` only on yes:

    found = (moxi.modules.load("notes", interface=1)
             if moxi.modules.available("notes") else None)
    if found is None or not found.ok:
        ...  # no notes
    folder = found.api.handoffs_dir(cwd, create=True, override=notes_dir)

The calls:

- `root()`: the notes root, `~` expanded.
- `notes_dir(path, *, override=None)`: the notes directory for a session in `path`, as a
  `Resolution(dir, rule, warning)`; `dir` None means none (see `moxi_notes.resolve`).
- `handoffs_dir(path, *, create=False, override=None)`: that directory's `handoffs`
  folder, or None. `create=True` prepares it, parents included, when notes looks after
  the root or the handoffs go elsewhere.
- `notes_root_for(root, kind="project", key=None)`: the notes folder a project of `kind`
  at `root` gets by default, or None.
- `inbox_dir(slug)`, `make_inbox(slug)`, `inbox_list()`, `rename_inbox(slug, new)`: the
  inbox one-offs (see `moxi_notes.inbox`).
- `frontmatter(text)`: a note's header, as `Frontmatter(present, ok, reason, fields, order,
  start, end)`; it never raises.
- `upsert_frontmatter(text, key, value, *, order=...)`: `(text, changed)` with `key` added
  as one line when the header lacks it; a key that is there is never replaced.
- `validate()`: the read-only walk of the notes root against the types file, as a
  `Report` (`ok` False, with `reason`, when the types file can't be used).

Interface 2 is interface 1 and these; a module that calls them loads notes with
`interface=2`, so an older notes loads as `broken`:

- `exports()`: every row of the exports table as an `Export(name, folder, clone, remote,
  repo, url, include_binaries, exclude, listed, made, problem)`; it never raises for a
  bad row, whose `problem` says what is wrong.
- `export_for(root)`: the `Export` whose folder is the notes directory for `root`, or
  None.
- `export(names, *, own_root=None, push=True, inline=False)`: one export pass per row, as
  an `Exported(name, own, state, repo, url, line, files, left_out, commit)` each, in
  order; with `own_root`, the row `export_for(own_root)` gives first, as `own`, recording
  the GitHub `owner/name` of `own_root`'s `origin` as the code repo it serves. `state` is
  `done`, `clean`, `last-pushed`, `refused` or `failed`. With `inline`, a row with more
  than `export.inline_files` files to judge is `last-pushed`. It never raises for one
  row's failure (see `moxi_notes.export`).
- `catalogue()`: the judged catalogue the last export's marker carries.
- `MARKER`, `FORMAT`: the marker's file name and the format version this notes writes.

Interface 3 is interface 2 and this; a module that calls it loads notes with
`interface=3`:

- `tree_at(at, source_dir, dest, *, exclude=())`: `source_dir` as it stood just before
  `at` (epoch seconds), written read-only into `dest`, as a `TreeAt(commit, committed_at,
  lag_s, files, left_out, in_commit)`: from the last commit before `at` with nothing
  later beneath it for a folder in a git work tree, else the files with every time
  before `at`, less what the `exclude` globs match; nothing changed at or after `at`
  reaches the copy, but by the routes `moxi_notes.tree` names for a folder in no git
  work tree (one of them on FAT and exFAT), and each file the copy lacks is listed.

Nothing here reads the process environment for the override: the caller passes it, so a
launch inside an agent session never hands a child its parent's folder. Paths are
absolute; a relative one raises `ValueError`. notes' config that can't be read raises
`moxi.config.ConfigError`; a refusal raises `moxi_notes.errors.Refused`.
"""

from __future__ import annotations

import os

from . import settings as _settings
from . import export as _export
from .errors import BadSlug, NotesError, Refused
from .export import FORMAT, MARKER, Export, Exported
from .inbox import Inbox, inbox_dir, inbox_list, make_inbox, rename_inbox
from .resolve import Resolution, notes_dir, notes_root_for, under
from .tree import TreeAt

#: The folder under a notes directory that holds a project's handoffs.
HANDOFFS = "handoffs"
#: The launch override read by notes' CLI and listener.
NOTES_DIR_ENV = "MOXI_NOTES_DIR"


def _env_override() -> str | None:
    """The launch override in this process's environment, for notes' own CLI."""
    return os.environ.get(NOTES_DIR_ENV) or None


def root():
    """The notes root, `~` expanded, as a `Path`."""
    return _settings.read().root


def handoffs_dir(path, *, create: bool = False, override=None):
    """The `handoffs` folder of the notes directory for `path` and `override`, or None
    when the resolver gives none. `create` prepares the folder and its parents when
    notes looks after the root or the handoffs go elsewhere."""
    found = notes_dir(path, override=override).dir
    if found is None:
        return None
    found_dir = found / HANDOFFS
    if create:
        from .spec import AgreementUnreadable, agreed

        notes_root = _settings.read().root
        if under(found_dir, notes_root):
            try:
                if not agreed(notes_root):
                    return found_dir
            except AgreementUnreadable:
                return found_dir
        try:
            os.makedirs(found_dir, exist_ok=True)
        except FileExistsError:
            raise Refused(f"{found_dir} exists and is not a folder",
                          "move it aside so notes can make the handoffs folder") from None
    return found_dir


def frontmatter(text: str):
    """The header of a note's `text`, as a `Frontmatter`. Never raises."""
    from .frontmatter import parse

    return parse(text)


def upsert_frontmatter(text: str, key: str, value, *, order=None) -> tuple[str, bool]:
    """`(text, changed)`: `text` with `key: value` added as one line when its header
    lacks the key, or a header made to hold it. `order` is the required keys' canonical
    order (default: the five). A key that is there is never replaced, and a header that
    can't be read is never written into."""
    from .frontmatter import DEFAULT_REQUIRED, upsert

    return upsert(text, key, value, order=DEFAULT_REQUIRED if order is None else order)


def exports():
    """Every row of the exports table as an `Export`. Raises `moxi.config.ConfigError`
    when notes' config or the table can't be read."""
    from . import exports as _exports

    places = _settings.read()
    return [_export.describe(row, places) for row in _exports.rows(places=places)]


def export_for(root):
    """The `Export` whose folder is the notes directory for `root`, or None."""
    from . import exports as _exports

    places = _settings.read()
    row = _export.row_for(root, _exports.rows(places=places), places)
    return None if row is None else _export.describe(row, places)


def export(names=(), *, own_root=None, push: bool = True, inline: bool = False):
    """One export pass per row, as `Exported` records, the own row first."""
    return _export.export(names, own_root=own_root, push=push, inline=inline)


def catalogue() -> list[dict]:
    """The judged catalogue the last export's marker carries, or `[]`."""
    from . import export_state

    return export_state.catalogue()


def tree_at(at: float, source_dir, dest, *, exclude=()) -> TreeAt:
    """`source_dir` as it stood just before `at`, written read-only into `dest`."""
    from .tree import tree_at as export_at

    return export_at(at, source_dir, dest, exclude=exclude)


def validate():
    """The read-only walk of the notes root against the types file, as a `Report`."""
    from .validate import validate as walk

    return walk()


__all__ = ["HANDOFFS", "NOTES_DIR_ENV", "Resolution", "Inbox", "NotesError", "Refused", "BadSlug", "root",
           "notes_dir", "handoffs_dir", "notes_root_for", "inbox_dir", "make_inbox",
           "inbox_list", "rename_inbox", "frontmatter", "upsert_frontmatter", "validate",
           "Export", "Exported", "MARKER", "FORMAT", "exports", "export_for", "export",
           "catalogue", "TreeAt", "tree_at"]
