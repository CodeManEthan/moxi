"""What machines' tests share: the record written to the test's config root."""

from __future__ import annotations

from pathlib import Path

from moxi import paths


def config_file() -> Path:
    """machines' config file in this test's config root."""
    return paths.Layout("machines").config_file()


def write_record(text: str) -> Path:
    """Write `text` as machines' config file and return its path."""
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path
