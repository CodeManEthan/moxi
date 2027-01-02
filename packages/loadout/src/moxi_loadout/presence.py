"""Which harnesses are here, and what a run leaves alone of one that isn't.

Claude Code, Codex and OpenCode get every item with no `harnesses` list, whether or not
they are on the machine, and so does a harness of the user's own. Every other row of
loadout's table names the folders its presence is asked of (`presence_dirs` in
`moxi_loadout.takes`): such a harness is present while one of them holds something loadout
didn't put there. A folder that holds only loadout's own things says nothing about the
harness, since an earlier install made it. Antigravity has two such folders, its config
folder and its program's own folder, and either one counts.

What loadout put there is known from the placer's records and loadout's ledger, never from
a name: a placement with all it holds, loadout's ignore files, and a file that holds
nothing once loadout's entries are taken out of it. An entry the user had first (`prior`)
is the user's. One of the files loadout writes entries into that is empty (or holds an
empty object) holds nothing, as an earlier install leaves it. A folder that can't be read
counts as holding something.

A harness that isn't present gets no item but one that names it: no row, no file, no
folder. What the ledger holds for it stands as it is, placements and entries alike
(`stands`), so a home that is gone for a while loses nothing. Two things still go: what an
item that names the harness no longer wants there, and what a run for that one item takes
out (`moxi loadout remove`, `disable`, `global mode off`).

The folder is the one the run writes to, by the harness's own variables. Reads only.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping
from pathlib import Path

from moxi_loadout import takes


def absent(names: Iterable[str], data: Mapping) -> frozenset[str]:
    """Which of `names` get no item but one that names them, as loadout's ledger `data`
    and the disk stand now."""
    return frozenset(name for name in names
                     if name in takes.ROWS and takes.ROWS[name].presence_dirs
                     and not is_present(name, data))


def is_present(harness: str, data: Mapping | None = None,
               env: Mapping[str, str] | None = None) -> bool:
    """Whether one of `harness`'s folders holds something loadout didn't put there.
    `data` is loadout's ledger, read when not given."""
    from moxi import place

    from moxi_loadout import harness as hz
    from moxi_loadout import ledger

    if data is None:
        try:
            data = ledger.read()
        except ledger.LedgerError:
            data = {}
    records = [r for r in data.get("entries", []) if isinstance(r, dict) and r.get("file")]
    placed = {str(p.path) for p in place.status(ledger.OWNER)} | {
        place.target_key(r["file"]) for r in records if r.get("kind") == "ignore-file"}
    written: dict[str, list] = {place.target_key(path): []
                                for path in hz.entry_files(harness, env)}
    for r in records:
        if r.get("harness") == harness:
            written.setdefault(place.target_key(r["file"]), []).append(r)
    return any(_holds_more(hz.where(harness, name, env), placed, written)
               for name in takes.ROWS[harness].presence_dirs)


def _holds_more(presence_dir: Path, placed: set[str], written: dict[str, list]) -> bool:
    """Whether `presence_dir` holds a file or link that isn't loadout's, at any depth."""
    from moxi import place

    try:
        found = sorted(os.scandir(presence_dir), key=lambda e: e.name)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return True
    for entry in found:
        key = place.target_key(entry.path)
        if key in placed:
            continue
        if entry.is_symlink() or entry.is_junction():
            return True
        if entry.is_dir(follow_symlinks=False):
            if _holds_more(Path(entry.path), placed, written):
                return True
        elif key not in written or not _only_loadouts(Path(entry.path), written[key]):
            return True
    return False


def _only_loadouts(path: Path, records: list) -> bool:
    """Whether the file at `path` holds nothing but what loadout's `records` of it name."""
    from moxi_loadout import entries
    from moxi_loadout import harness as hz
    from moxi_loadout import muse_servers, pi_files

    if path == pi_files.index_file():
        try:
            return path.read_text(encoding="utf-8") == pi_files.source_text()
        except (OSError, UnicodeDecodeError):
            return False

    try:
        if not path.read_bytes().strip():
            return True
        first = records[0] if records else {}
        doc = entries.read_file(path, first.get("kind", ""), first.get("harness", ""))
        for r in records:
            if not r.get("prior"):
                if r.get("kind") == muse_servers.KIND:
                    servers = doc.data.get(muse_servers.SERVERS_KEY, {})
                    if not isinstance(servers, dict) or servers.get(r["key"][-1]) != r["written"]:
                        continue
                entries.take_out(doc, r)
        if any(r.get("harness") == "muse" and r.get("created_file") for r in records) \
                and muse_servers.only_schema(doc.data):
            return True
        left = doc.kind == "toml" and doc.dumps().strip()   # a comment is the person's too
    except (OSError, hz.Refused, AttributeError, KeyError, TypeError):
        return False   # not the shape loadout writes
    return not (doc.data.strip() if isinstance(doc.data, str) else doc.data or left)


def stands(manifest, scope, section: str | None, kind: str, name: str, harness: str) -> bool:
    """Whether what the ledger holds of `kind` `name` for `harness`, one that isn't
    present, is left as it is in a run over `scope`. `section` is the manifest section it
    was placed from."""
    from moxi_loadout.manifest import USER

    if harness in (manifest.harnesses(kind, name) or ()):
        return False
    if scope.item != (kind, name):
        return True
    if kind == "global":
        return manifest.global_mode != "off"
    return any(s.lists_item(kind, name) and not s.is_disabled(kind, name, harness)
               for s in manifest.sections() if (USER if s.is_user else s.name) == section) \
        and manifest.harnesses(kind, name) is None


__all__ = ["absent", "is_present", "stands"]
