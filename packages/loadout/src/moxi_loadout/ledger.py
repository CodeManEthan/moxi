"""loadout's ledger, `STATE/loadout/ledger.json`: what the last install placed, and from where.

    {"source": "<the loadout folder last installed from>",
     "placed": {<target key>: <record>},
     "entries": [...]}

- `source` is the folder the last install read. A placement loadout made stays loadout's
  after the folder moves: a link under this old folder is loadout's own.
- `placed` holds one record per placement loadout made through the core placer, keyed as
  the placer keys its ledger (`moxi.place.target_key`). A record names the manifest item
  it came from (`section`, `kind`, `item`, `harness`) and the `moxi.place.Item` last
  applied for it (`place`), so a run that can't resolve the item this time passes that
  same `Item` and the placer keeps the placement. An adopted module skill also records
  its `module` and whether the hand-over was `seeded` (placed from the manifest) or not
  (the module's own yes). A placement with no record reads unseeded.
- `entries` holds one record per harness entry loadout wrote or found already there
  (`moxi_loadout.entries`): `{item, harness, file, kind, key, written, prior}`, and `sent`
  for an MCP server written through its CLI. `prior` marks an entry the user had first,
  which loadout never removes.
- Earlier releases kept `homes` and `git` here, a record of the harness homes a page job
  compared; Moxi's own record of the terminal's environment replaced it, and the next
  write drops both keys.

While the ledger holds anything loadout placed or wrote (`holds`), or the core placer
holds a placement of loadout's, a manifest that isn't there is not an empty one:
`missing_manifest` gives the lines that refuse the run, and install, status, every
manifest write, adoption and setup use them, so a moved folder, a disk that isn't
mounted or a mistyped `source` setting takes nothing out. A `loadout.toml` that is there
and lists nothing still removes everything.

The file is written whole, through `moxi.files.atomic_write` (0600), under the core
lock: `install` reads and writes it under `install.lock` and then the core lock, and
`SETUP`, which runs under an install's claim on the core lock and never takes
`install.lock`, records the opencode row under the core lock alone. A missing file reads empty; a file that doesn't read as a JSON object raises
`LedgerError` naming the fix.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path

#: The section name a record of the user section carries.
USER = "user"
#: The placer's owner name of loadout's placements.
OWNER = "loadout"
#: Keys earlier releases wrote, which a write drops.
RETIRED = ("homes", "git")


class LedgerError(Exception):
    """The ledger can't be read."""

    exit_code = 1


def read() -> dict:
    """The ledger as plain data, with `source` (str or None), `placed` and `entries`."""
    from moxi_loadout import stores

    path = stores.ledger_path()
    try:
        data = json.loads(path.read_bytes())
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError) as exc:
        raise LedgerError(f"{path} can't be read ({exc}); move it aside and run install "
                          "again, which starts a new one") from None
    if not isinstance(data, dict):
        raise LedgerError(f"{path} is not a JSON object; move it aside and run install "
                          "again, which starts a new one")
    data.setdefault("source", None)
    placed = data.get("placed")
    data["placed"] = {k: v for k, v in placed.items() if isinstance(v, dict)} \
        if isinstance(placed, dict) else {}
    data.setdefault("entries", [])
    return data


def write(data: Mapping) -> None:
    """Write the ledger whole. The caller holds the core lock (and `install.lock`, for an
    install)."""
    from moxi.files import atomic_write

    from moxi_loadout import stores

    stores.state_dir(create=True)
    whole = {k: v for k, v in data.items() if k not in RETIRED}
    atomic_write(stores.ledger_path(),
                 json.dumps(whole, indent=1, sort_keys=True) + "\n")


def holds(data: Mapping) -> bool:
    """Whether ledger `data` records something loadout placed or wrote: a placement, or a
    harness entry that wasn't the user's first."""
    return bool(data.get("placed")) or any(
        isinstance(e, Mapping) and not e.get("prior") for e in data.get("entries") or ())


def missing_manifest(path: str | os.PathLike, data: Mapping | None = None) -> list[str]:
    """The lines that refuse a run while the manifest at `path` isn't there and loadout
    holds what it placed (`holds` over `data`, the ledger read when None, or a placement
    of loadout's in the core placer's ledger); empty when the manifest is there or loadout
    holds nothing. They name the folder, the `source` setting and what to do when the
    folder moved, when its disk isn't mounted, and to take everything out."""
    from moxi import place

    from moxi_loadout import stores

    path = Path(path)
    if os.path.exists(path):
        return []
    if data is None:
        data = read()
    if not holds(data) and not place.status(OWNER):
        return []
    loadout_dir = path.parent
    where = (f"{loadout_dir} has no {path.name}" if os.path.isdir(loadout_dir)
             else f"the loadout folder {loadout_dir} isn't there")
    setting = ("the source setting is empty, so it is loadout's default folder"
               if _same(loadout_dir, stores.default_source())
               else "the source setting names it; moxi config loadout shows it")
    return [f"{where}, and loadout holds what it placed from it: install changes nothing",
            f"  {setting}",
            "  if the folder moved: moxi config set loadout source DIR, then install again",
            "  if its disk isn't mounted: mount it, then install again",
            f"  to take out everything loadout placed: create an empty {path}, then "
            "install again"]


def _same(a: str | os.PathLike, b: str | os.PathLike) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def missing_reason(path: str | os.PathLike) -> str:
    """A row's reason for a placement or entry that stays while the manifest at `path`
    isn't there (`missing_manifest`)."""
    path = Path(path)
    where = (f"{path.parent} has no {path.name}" if os.path.isdir(path.parent)
             else "the loadout folder isn't there")
    return f"{where}; install leaves it"


def item_record(item) -> dict:
    """A `moxi.place.Item` as plain data."""
    return {"source": os.fspath(item.source), "harness": item.harness, "name": item.name,
            "kind": item.kind, "dest": None if item.dest is None else os.fspath(item.dest),
            "held": bool(item.held),
            "root": None if item.root is None else os.fspath(item.root)}


def item_of(record: Mapping):
    """The `moxi.place.Item` a record holds, or None when it holds none that reads."""
    from moxi.place import Item

    place = record.get("place")
    if not isinstance(place, dict):
        return None
    try:
        return Item(Path(place["source"]), place["harness"], place["name"],
                    place.get("kind", "skill"),
                    dest=None if place.get("dest") is None else Path(place["dest"]),
                    held=bool(place.get("held")),
                    root=None if place.get("root") is None else Path(place["root"]))
    except (KeyError, TypeError):
        return None


__all__ = ["USER", "LedgerError", "read", "write", "holds", "missing_manifest",
           "missing_reason", "item_record", "item_of"]
