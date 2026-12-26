"""JSON with comments, as Copilot's and OpenCode's settings files write it: `//` and `/* */`
comments, trailing commas and a byte order mark."""

from __future__ import annotations

import json
from collections.abc import Mapping


def read_object(text: str) -> Mapping[str, object]:
    """The object `text` holds, its comments, trailing commas and byte order mark left
    out. Raises `ValueError` when it is not JSON or its top level is not an object."""
    text = text.removeprefix("\ufeff")
    out: list[str] = []
    at, end = 0, len(text)
    while at < end:
        char = text[at]
        if char == '"':
            after = at + 1
            while after < end and text[after] != '"':
                after += 2 if text[after] == "\\" else 1
            out.append(text[at:after + 1])
            at = after + 1
        elif text.startswith("//", at):
            after = text.find("\n", at)
            at = end if after < 0 else after
        elif text.startswith("/*", at):
            after = text.find("*/", at + 2)
            at = end if after < 0 else after + 2
        elif char == ",":
            after = at + 1
            while after < end and text[after] in " \t\r\n":
                after += 1
            rest = text[after:]
            while rest.startswith(("//", "/*")):
                mark = text.find("\n" if rest.startswith("//") else "*/", after)
                after = end if mark < 0 else mark + (1 if rest.startswith("//") else 2)
                while after < end and text[after] in " \t\r\n":
                    after += 1
                rest = text[after:]
            if not rest.startswith(("}", "]")):
                out.append(char)
            at += 1
        else:
            out.append(char)
            at += 1
    given = json.loads("".join(out))
    if not isinstance(given, dict):
        raise ValueError("the top level is not an object")
    return given


__all__ = ["read_object"]
