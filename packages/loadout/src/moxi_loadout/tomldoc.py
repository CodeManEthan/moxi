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
import re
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
        except OSError as exc:
            raise hz.Refused(f"temporary TOML edit failed for {self.path} ({exc})") from exc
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
        normalized = text.replace("\r\n", "\n")
        atomic_write(path, normalized.encode("utf-8"))
        with edit_toml(path) as document:
            dotted = _dotted_additions(document, before, after)
            if not dotted:
                want = _lay(document, before, after)
        if dotted:
            prefix = _dotted_text(dotted)
            atomic_write(path, (prefix + normalized).encode("utf-8"))
            with edit_toml(path) as document:
                want = _lay(document, tomllib.loads(prefix + normalized), after)
        new = path.read_bytes().decode("utf-8")
    return _settled(text, new.replace("\r\n", "\n")), want


def _table(document, path: tuple[str, ...]):
    node = document
    for key in path:
        node = node[key]
    return node


def _lay(document, before: dict, after: dict, path: tuple[str, ...] = ()) -> dict:
    """Make the table at `path` hold `after`, touching only what differs."""
    out = {}
    for key in before:
        if key not in after:
            # Each dotted assignment can be a separate part of the same table.
            # Removing a part invalidates the editor's view of its siblings.
            _drop(_table(document, path), key)
    for key, value in after.items():
        old = before.get(key)
        out[key] = value
        if key not in before:
            _put(_table(document, path), key, value)
        elif isinstance(old, dict) and isinstance(value, dict):
            if old != value:
                out[key] = _lay(document, old, value, (*path, key))
                if not value:
                    # Once the dotted siblings are gone, the editor exposes the empty
                    # implicit table directly. Give it a header so it still exists on disk.
                    node = _table(document, path)
                    if getattr(node.get(key), "is_super_table", lambda: False)():
                        _put(node, key, value)
        elif isinstance(old, list) and isinstance(value, list):
            if old != value:
                out[key] = _relist(_table(document, path)[key], old, value)
        elif old != value or type(old) is not type(value):
            _drop(_table(document, path), key)
            _put(_table(document, path), key, value)
    return out


def _dotted_additions(document, before: dict, after: dict) -> dict[tuple[str, str], object]:
    """Keep additions to dotted tables or an implicit permission parent headerless."""
    additions = {}
    for key, table in document.body:
        if key is None:
            continue
        name = key.key
        old, new = before.get(name), after.get(name)
        if not isinstance(old, dict) or not isinstance(new, dict):
            continue
        implicit_rules = name == "permission" and "rules" in old \
            and getattr(table, "is_super_table", lambda: False)()
        if key.is_dotted() or implicit_rules:
            additions.update({(name, child): value
                              for child, value in new.items() if child not in old})
    return additions


def _dotted_text(additions: dict[tuple[str, str], object]) -> str:
    """Render root assignments to put before the file's first section."""
    from moxi.files import toml_item

    lines = []
    for path, value in additions.items():
        key = ".".join(part if re.fullmatch(r"[a-zA-Z0-9_-]+", part)
                       else toml_item(part).as_string() for part in path)
        lines.append(f"{key} = {toml_item(value, inline=True).as_string()}\n")
    return "".join(lines)


def _put(node, key: str, value) -> None:
    from moxi.files import toml_item

    body = _inline_body(node)
    if body is None:
        node[key] = toml_item(value)
        return
    # Add the new key before the whitespace at the closing brace.
    end = len(body)
    while end and body[end - 1][0] is None and not body[end - 1][1].as_string().strip():
        end -= 1
    padding = body[end:]
    del body[end:]
    node[key] = toml_item(value, inline=True)
    body.extend(padding)


def _drop(node, key: str) -> None:
    body = _inline_body(node)
    if body is None:
        del node[key]
        return
    item = node[key]
    position = next((i for i, (_, value) in enumerate(body) if value is item), None)
    del node[key]
    if position is None:
        return
    # The editor leaves a removed key's separator behind as whitespace.
    left = next((i for i in range(position - 1, -1, -1) if body[i][0] is not None), None)
    right = next((i for i in range(position + 1, len(body)) if body[i][0] is not None), None)
    start, end = (left + 1, position) if left is not None else (position + 1, right)
    if end is not None:
        body[start:end] = [body[position]] * (end - start)


def _inline_body(node):
    """The editor's key and whitespace slots for an inline table."""
    if hasattr(node, "as_string") and node.as_string().startswith("{"):
        return node.value.body
    return None


def _relist(array, before: list, after: list) -> list:
    """Remove unwanted members and put new ones first so the last member's comma stays."""
    left, kept, gone = list(after), [], []
    for i, member in enumerate(before):
        if member in left:
            left.remove(member)
            kept.append(member)
        else:
            gone.append(i)
    one_line = "\n" not in array.as_string()
    for i in reversed(gone):
        if one_line:
            _drop_list_member(array, i)
        else:
            del array[i]
    if kept:
        for i, member in enumerate(left):
            array.insert(i, member)
        return left + kept
    for member in left:
        array.append(member)
    return kept + left


def _drop_list_member(array, position: int) -> None:
    """Remove one value without changing its neighbours' indentation or trailing comma."""
    groups = array._value
    following = groups[array._index_map[position] + 1:]
    indent = following[0].indent if following else None
    last = groups[-1]
    comma = last.comma
    del array[position]
    if following:
        following[0].indent = indent
    last.comma = comma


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
        endings = {line.partition("=")[0]: original[len(line):]
                   for line, original in zip(bare[i1:i2], old[i1:i2], strict=True) if "=" in line}
        out += [line + endings.get(line.partition("=")[0], end) for line in lines] + header
    joined = "\n".join(out)
    text = joined.rstrip("\r\n")
    if not text:
        return joined.removesuffix("\r")
    held = old_text.rstrip("\r\n")
    return text + (old_text[len(held):] if held else end + "\n")


def _is_comment(line: str) -> bool:
    return line.lstrip().startswith("#")


__all__ = ["TomlDoc"]
