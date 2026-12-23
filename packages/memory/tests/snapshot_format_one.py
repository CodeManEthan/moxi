"""A snapshot of format 1 for the tests, made from a new one: its cut list put back under
the old name, the manifest's format set back to 1 and the sessions config copy pointed at
the old file, as an earlier memory cut it. The names are written out here, not taken from
memory's constants."""

import os
import tomllib
from pathlib import Path

OLD = "cut-list.jsonl"
NEW = "sessions.jsonl"


def _writable(path: Path) -> None:
    os.chmod(path, 0o700 if path.is_dir() else 0o600)


def make_format_one(snapshot_dir) -> Path:
    """Turn the snapshot in `snapshot_dir` into format 1, and give the old list's path."""
    top = Path(snapshot_dir)
    _writable(top)
    os.replace(top / NEW, top / OLD)
    manifest = top / "snapshot.toml"
    _writable(manifest)
    text = manifest.read_text(encoding="utf-8")
    assert "format = 2\n" in text
    manifest.write_text(text.replace("format = 2\n", "format = 1\n", 1), encoding="utf-8")
    config = top / "config" / "sessions" / "config.toml"
    _writable(config.parent)
    _writable(config)
    lines = config.read_text(encoding="utf-8").splitlines(keepends=True)
    lines = [line.replace(NEW, OLD) if line.startswith("cut_list") else line
             for line in lines]
    config.write_text("".join(lines), encoding="utf-8")
    with open(config, "rb") as fh:
        assert tomllib.load(fh)["cut_list"] == str(top / OLD)
    return top / OLD
