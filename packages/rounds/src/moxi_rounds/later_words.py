"""Point out prose that may describe put-off work without an item id."""

from __future__ import annotations

import re
from pathlib import Path

WORDS = re.compile(
    r"\b(?:a\s+later\s+(?:round|stage|build|fold)|the\s+next\s+fold|left\s+for\s+later|"
    r"a\s+follow-up\s+(?:round|stage|build))\b", re.IGNORECASE)
ITEM_ID = re.compile(r"\b[DBQNCS][1-9][0-9]*\b")
FENCE = re.compile(r"^(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^#{1,6}(?:\s|$)")
LIST_ITEM = re.compile(r"^(?:[-+*]|\d+[.)])\s")
MOST = 5


def _paragraphs(text: str):
    """Each prose paragraph with its first line, leaving out code and quotes."""
    lines: list[str] = []
    first = 0
    fence = ""
    quote = False
    for number, raw in enumerate(text.splitlines(), 1):
        indented = raw.startswith(("    ", "\t")) or raw.startswith((" \t", "  \t", "   \t"))
        line = raw.strip()
        marker = FENCE.match(line) if not indented else None
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = ""
            continue
        heading = HEADING.match(line)
        item = LIST_ITEM.match(line)
        if not line or heading or item or marker:
            quote = False
        if line.startswith(">"):
            quote = True
        skip = quote or marker or heading or not line or indented
        if lines and (skip or item):
            yield first, "\n".join(lines)
            lines = []
        if marker and not quote:
            fence = marker[1]
        if not skip:
            if not lines:
                first = number
            lines.append(line)
    if lines:
        yield first, "\n".join(lines)


def _key(paragraph: str) -> str:
    return " ".join(paragraph.split())


def notes(file: Path, project: str, *, before: Path | None = None) -> list[str]:
    """Up to five lines to look at, with commands to file work. A prior version rules
    out old paragraphs even if they moved or were wrapped again."""
    try:
        after = file.read_text(encoding="utf-8")
        old = set() if before is None else {
            _key(text) for _, text in _paragraphs(before.read_text(encoding="utf-8"))}
    except (OSError, UnicodeError):
        return []
    places = []
    for first, text in _paragraphs(after):
        found = WORDS.search(text)
        if found is None or ITEM_ID.search(text) or _key(text) in old:
            continue
        line = first + text.count("\n", 0, found.start())
        places.append(f"  {file}:{line}: {' '.join(found[0].split())}")
        if len(places) == MOST:
            break
    if not places:
        return []
    return ["These passages may describe work to put off.", *places,
            f"  Put work off with moxi rounds later add {project} TEXT --until WAIT",
            "  Always put small faults on the small-fix list. "
            f"Run moxi rounds fix add {project} NAME ..."]
