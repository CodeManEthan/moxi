"""A harness's TOML settings file, which the person and the harness write as well.

`TomlDoc` is a `moxi_loadout.harness.Doc` whose `data` is the file as `tomllib` reads it. The
writers change `data` as they change a JSON file's, and `dumps` lays what they changed over
the file's own text, through the core's one TOML editor (`moxi.files.edit_toml`) on a copy in
a temporary folder. The rest of the text comes back as it was: comments, order, unknown keys,
each line's ending, and whether the last line ends at all. A file whose `data` is as it was
read gives its own bytes. The new text is read again before anyone gets it: when it says
anything but what the file said with the change over it, the file is refused.

A comment the person wrote inside what loadout takes out stays, on a line of its own.

A section or list goes with its last entry only when loadout made it: `made` holds the key
path of each one. The ledger's records of the file carry that from run to run (`mark`), since
a comment in the file wouldn't last: Grok drops them all when it writes.
"""

from __future__ import annotations

import copy
import tempfile
import tomllib
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

from moxi_loadout import harness as hz


class TomlDoc(hz.Doc):
    """One TOML file as read. Raises `harness.Refused` for one that isn't TOML."""

    def __init__(self, path: Path):
        super().__init__(path, "text")
        self.kind = "toml"
        try:
            self._text = (self.raw or b"").decode("utf-8")
            self.data = tomllib.loads(self._text)
        except ValueError as exc:
            raise hz.Refused(f"{path} can't be read as TOML ({exc}); loadout leaves it, so its "
                             "entries for this harness are not written") from None
        self._read = copy.deepcopy(self.data)
        self.made: set[tuple[str, ...]] = set()

    @property
    def changed(self) -> bool:
        return self.data != self._read

    @property
    def empty(self) -> bool:
        return not self.data

    def dumps(self) -> bytes:
        if self.kind != "toml":   # the reader's own call, before this one has read it
            return super().dumps()
        if not self.changed:
            return self.raw or b""
        try:
            text, want = _edited(self._text, self._read, self.data)
            same = tomllib.loads(text) == want
        except Exception:  # noqa: BLE001 - whatever the editor can't do leaves the file alone
            same = False
        if not same:
            raise hz.Refused(f"{self.path} can't be edited without changing the rest of it; "
                             "loadout leaves it as it stands")
        return text.encode("utf-8")

    def made_by(self, record: dict) -> None:
        """Take over what `record`, a ledger's, says loadout made in the file."""
        self.made |= {tuple(path) for path in record.get("made") or ()}

    def written(self) -> None:
        """Say that the file now holds `data`."""
        self._read = copy.deepcopy(self.data)

    def mark(self, records: list[dict]) -> None:
        """Write into each of `records`, the ledger's of this file, what loadout made there
        that still stands in the file as it is on disk."""
        for r in records:
            self.made_by(r)
        made = sorted(list(path) for path in self.made if self._stands(path))
        for r in records:
            r.pop("made", None)
            if made:
                r["made"] = made

    def _stands(self, path: tuple[str, ...]) -> bool:
        node = self._read
        for part in path:
            if not isinstance(node, dict) or part not in node:
                return False
            node = node[part]
        return True


def _edited(text: str, before: dict, after: dict) -> tuple[str, dict]:
    """`text`, which reads as `before`, changed to hold `after`, and what it has to read as:
    `after`, a list's new members where they stand in the text."""
    from moxi.files import atomic_write, edit_toml

    with tempfile.TemporaryDirectory(prefix="moxi-loadout-") as scratch_dir:
        path = Path(scratch_dir) / "config.toml"
        atomic_write(path, text.replace("\r\n", "\n").encode("utf-8"))
        with edit_toml(path) as document:
            want = _lay(document, before, after)
        new = path.read_bytes().decode("utf-8")
    return _settled(text, new.replace("\r\n", "\n")), want


def _lay(node, before: dict, after: dict) -> dict:
    """Make `node`, the editor's table that reads as `before`, hold `after`, touching only
    what differs. Returns what it then reads as."""
    out = {}
    for key in before:
        if key not in after:
            del node[key]
    for key, value in after.items():
        old = before.get(key)
        out[key] = value
        if key not in before:
            _put(node, key, value)
        elif isinstance(old, dict) and isinstance(value, dict):
            if old != value:
                table = node[key]
                out[key] = _lay(table, old, value)
                if not value and hasattr(table, "is_super_table") and table.is_super_table():
                    # An implicit table has no header and disappears without its children.
                    _put(node, key, value)
        elif isinstance(old, list) and isinstance(value, list):
            if old != value:
                out[key] = _relist(node[key], old, value)
        elif old != value or type(old) is not type(value):
            del node[key]
            _put(node, key, value)
    return out


def _put(node, key: str, value) -> None:
    from moxi.files import toml_item

    try:
        node[key] = toml_item(value)
    except ValueError:   # inside an inline table every table is one
        node[key] = toml_item(value, inline=True)


def _relist(array, before: list, after: list) -> list:
    """Take the members `after` lacks out of `array` and add those it has more. In a list of
    several lines they go first, so that no line of the person's changes, not even by the
    comma a new last member would need before it."""
    left, kept, gone = list(after), [], []
    for i, member in enumerate(before):
        if member in left:
            left.remove(member)
            kept.append(member)
        else:
            gone.append(i)
    for i in reversed(gone):
        del array[i]
    if kept and "\n" in array.as_string():
        for i, member in enumerate(left):
            array.insert(i, member)
        return left + kept
    for member in left:
        array.append(member)
    return kept + left


def _settled(old_text: str, new_text: str) -> str:
    """`new_text`, the editor's, with each line it kept of `old_text` as that had it, and the
    file's end as it was."""
    old, new = old_text.split("\n"), new_text.split("\n")
    breaks = old_text.count("\n")
    end = "\r" if breaks and old_text.count("\r\n") == breaks else ""
    bare = [line.removesuffix("\r") for line in old]
    # A comment is the person's: loadout writes none, and Grok none either.
    if not old[-1].endswith("\r"):
        old[-1] += end   # it may no longer be the last
    lost = Counter(filter(_is_comment, bare)) - Counter(filter(_is_comment, new))
    out: list[str] = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, bare, new, autojunk=False).get_opcodes():
        if tag == "equal":
            out += old[i1:i2]
            continue
        lines, header = new[j1:j2], []
        if tag == "insert" and lines and not lines[0].strip() and i1 < len(old) \
                and bare[i1].strip():
            del lines[0]   # the editor's blank line, which a removal wouldn't take out
        if tag == "insert" and lines and lines[0].startswith("[") and i1 < len(old) \
                and bare[i1].lstrip().startswith("["):
            while out and _is_comment(out[-1]):   # it is about the section below it
                header.insert(0, out.pop())
        for line in bare[i1:i2]:
            if lost[line] > 0:
                lost[line] -= 1
                lines.append(line)
        out += [line + end for line in lines] + header
    text = "\n".join(out).rstrip("\r\n")
    if not text:
        return ""
    held = old_text.rstrip("\r\n")
    return text + (old_text[len(held):] if held else "\n")


def _is_comment(line: str) -> bool:
    return line.lstrip().startswith("#")


__all__ = ["TomlDoc"]
