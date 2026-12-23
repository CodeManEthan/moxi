"""Design texts for tests: a block's round line where the design rule asks for one, and
an `[[exists]]` row for its build stages where the block has none."""

from __future__ import annotations

import re
import tomllib

#: The round's own done-when line these tests give a block of two or more builds.
ROUND_LINE = 'done_when = "the round\'s builds land and its pages show them"'

_BUILD = re.compile(r"^\s*repo\s*=", re.MULTILINE)
_FENCE = "```toml rounds\n"
_STAGE_ID = re.compile(r"B[1-9][0-9]*")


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


def with_rows(text: str) -> str:
    """`text`, a design with its data block, with one `[[exists]]` row at the end of
    the block naming every build stage it declares, where the block reads as TOML,
    declares a build stage and has no row: a mechanism built new over nothing found,
    so no commit is needed. Every line of the block before it keeps its number."""
    start = text.find(_FENCE)
    end = text.find("\n```", start + len(_FENCE) - 1) if start >= 0 else -1
    if start < 0 or end < 0:
        return text
    body = text[start + len(_FENCE):end + 1]
    try:
        data = tomllib.loads(body)
    except tomllib.TOMLDecodeError:
        return text
    stages = data.get("stage")
    if "exists" in data or not isinstance(stages, list):
        return text
    ids = list(dict.fromkeys(
        one["id"] for one in stages
        if isinstance(one, dict) and "repo" in one and "round" not in one
        and isinstance(one.get("id"), str) and _STAGE_ID.fullmatch(one["id"])))
    if not ids:
        return text
    row = ("\n[[exists]]\nid = \"E1\"\nmechanism = \"what the design adds\"\n"
           "found = []\nuse = \"new\"\nstages = [" + ", ".join(f'"{one}"' for one in ids)
           + "]")
    return text[:end] + row + text[end:]
