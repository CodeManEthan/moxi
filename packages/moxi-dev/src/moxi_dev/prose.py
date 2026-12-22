"""Markdown read as prose: the lines outside fenced code blocks.

The release step reads a README's links from these lines and the keep-sorted check its
headings. It imports nothing outside the standard library, so a package's own
`tests/test_keep_sorted.py` runs where moxi-dev is installed without its requirements.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

_FENCE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")


def prose_lines(text: str) -> Iterator[tuple[int, str]]:
    """(line number, line) for each line of Markdown `text` outside a fenced code block.
    A fence opens with three or more backticks or tildes and closes with a run of the same
    character at least as long; the fence lines themselves are left out."""
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        opened = _FENCE.match(line)
        if fence is not None:
            if opened and opened.group(1)[0] == fence[0] and len(opened.group(1)) >= len(fence):
                fence = None
            continue
        if opened:
            fence = opened.group(1)
            continue
        yield number, line


__all__ = ["prose_lines"]
