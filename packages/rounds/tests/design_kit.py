"""Design texts for tests: a block's round line where the design rule asks for one."""

from __future__ import annotations

import re

#: The round's own done-when line these tests give a block of two or more builds.
ROUND_LINE = 'done_when = "the round\'s builds land and its pages show them"'

_BUILD = re.compile(r"^\s*repo\s*=", re.MULTILINE)
_FENCE = "```toml rounds\n"


def with_round_line(text: str) -> str:
    """`text`, a design with its data block, with the round's done-when line at the
    top of the block where the block plans two or more builds and gives none."""
    start = text.find(_FENCE)
    if start < 0:
        return text
    body = text[start + len(_FENCE):text.find("```", start + len(_FENCE))]
    top = re.split(r"^\s*\[", body, maxsplit=1, flags=re.MULTILINE)[0]
    if len(_BUILD.findall(body)) < 2 or re.search(r"^done_when\s*=", top, re.MULTILINE):
        return text
    at = start + len(_FENCE)
    return text[:at] + ROUND_LINE + "\n" + text[at:]
