"""The name patterns the launcher setting `declare.names` holds, and the test
`moxi launcher declare` puts a name to against them.

    problem(pattern) -> str | None
    lanes(patterns, seat_names) -> frozenset[str]
    match(name, patterns, seat_names) -> Matched

A pattern is a name written with placeholders. Every other character stands for itself,
case and all, and the whole name (`name@scope` included) must match:

- `<lane>`: a lane, the lane of a seat in the presets file that a lane-opening pattern
  matches;
- `<lane:new>`: a lane, or a lane no seat has yet. A pattern holding it opens lanes: each
  seat whose name it matches makes the lane it matches there, and a name it matches only
  with a lane no seat makes needs a pointer to where the lane was agreed. A new lane is
  letters and digits, in words joined by single hyphens (`time-format`);
- `<n>`: a positive whole number with no leading zero (`1`, `12`; not `0` or `01`).

A pattern holds each placeholder at most once, and not both `<lane>` and `<lane:new>`.
So `<lane:new>-lead`, `<lane>-helper` and `<lane>-worker-<n>` with a seat `ops-lead` admit
`ops-lead`, `ops-helper` and `ops-worker-2`; they admit `docs-lead` only with a pointer,
since no seat makes the lane `docs`, and refuse `docs-helper` and `ops-worker-0`.

No pattern names anyone: the patterns are the user's own, in their launcher config.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass

#: The placeholders a pattern may hold.
LANE, NEW_LANE, NUMBER = "<lane>", "<lane:new>", "<n>"
PLACEHOLDERS = (LANE, NEW_LANE, NUMBER)
#: What a lane no seat has may be: words of letters and digits joined by single hyphens.
LANE_WORD = r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*"
#: What `<n>` matches: a positive whole number with no leading zero.
NUMBER_WORD = r"[1-9][0-9]*"
_PLACEHOLDER = re.compile(r"<[^<>]*>")


@dataclass(frozen=True)
class Matched:
    """How a name meets the patterns. `pattern` is the first pattern that admits it as it
    stands, else None. `new_lane` is, when none does, the first lane-opening pattern that
    matches it with a lane no seat has, and that lane; `tried` is every pattern."""

    pattern: str | None
    new_lane: tuple[str, str] | None
    tried: tuple[str, ...]

    @property
    def admitted(self) -> bool:
        """Whether a pattern admits the name with no pointer."""
        return self.pattern is not None


def problem(pattern: str) -> str | None:
    """What is wrong with `pattern`, or None when it is one `match` reads."""
    if not isinstance(pattern, str) or not pattern.strip():
        return "a pattern is empty"
    if pattern != pattern.strip() or any(ch.isspace() for ch in pattern):
        return f"the pattern {pattern!r} holds a space"
    found = _PLACEHOLDER.findall(pattern)
    for placeholder in found:
        if placeholder not in PLACEHOLDERS:
            return (f"the pattern {pattern!r} holds {placeholder}, which is not "
                    f"{', '.join(PLACEHOLDERS[:-1])} or {PLACEHOLDERS[-1]}")
        if found.count(placeholder) > 1:
            return f"the pattern {pattern!r} holds {placeholder} more than once"
    if LANE in found and NEW_LANE in found:
        return f"the pattern {pattern!r} holds both {LANE} and {NEW_LANE}"
    if any(ch in "<>" for ch in _PLACEHOLDER.sub("", pattern)):
        return f"the pattern {pattern!r} holds a < or > that opens no placeholder"
    return None


def first_problem(patterns: Iterable[str]) -> str | None:
    """The first problem of any of `patterns`, or None."""
    for pattern in patterns:
        found = problem(pattern)
        if found is not None:
            return found
    return None


def _regex(pattern: str, lane: str | None) -> re.Pattern[str]:
    """`pattern` as a regex, its lane placeholder matching `lane` (a regex) as group
    `lane`."""
    out = []
    position = 0
    for found in _PLACEHOLDER.finditer(pattern):
        out.append(re.escape(pattern[position:found.start()]))
        if found.group() == NUMBER:
            out.append(NUMBER_WORD)
        else:
            out.append(f"(?P<lane>{lane})" if lane is not None else "(?!)")
        position = found.end()
    out.append(re.escape(pattern[position:]))
    return re.compile("".join(out))


def _known(lane_names: Collection[str]) -> str | None:
    """The regex matching exactly the lanes in `lane_names`, or None when there are none."""
    if not lane_names:
        return None
    return "|".join(re.escape(lane) for lane in sorted(lane_names, key=lambda s: (-len(s), s)))


def lanes(patterns: Iterable[str], seat_names: Iterable[str]) -> frozenset[str]:
    """The lanes the seats make: for each lane-opening pattern, the lane it matches in each
    seat name it matches."""
    openers = [_regex(p, LANE_WORD) for p in patterns if NEW_LANE in p]
    found = set()
    for seat in seat_names:
        for opener in openers:
            hit = opener.fullmatch(seat)
            if hit is not None:
                found.add(hit.group("lane"))
    return frozenset(found)


def match(name: str, patterns: Iterable[str], seat_names: Iterable[str]) -> Matched:
    """How `name` meets `patterns`, given the presets file's seat names. The patterns are
    read as they come; check them with `first_problem` first."""
    tried = tuple(patterns)
    known = _known(lanes(tried, seat_names))
    new_lane = None
    for pattern in tried:
        if _regex(pattern, known).fullmatch(name) is not None:
            return Matched(pattern, None, tried)
        if new_lane is None and NEW_LANE in pattern:
            hit = _regex(pattern, LANE_WORD).fullmatch(name)
            if hit is not None:
                new_lane = (pattern, hit.group("lane"))
    return Matched(None, new_lane, tried)


__all__ = ["LANE", "LANE_WORD", "NEW_LANE", "NUMBER", "NUMBER_WORD", "PLACEHOLDERS",
           "Matched", "first_problem", "lanes", "match", "problem"]
