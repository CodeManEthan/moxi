"""What a pattern finds, said for certain or not at all.

Claude reads a hook's pattern as JavaScript does and another harness as its own library does.
`Pattern` reads one into a small machine: states, and the characters that lead from one to the
next. It takes only the forms both read alike. One no harness's library reads raises
`Unreadable`, and any other form `Unsure`: a flag, a named group, a repeat of a repeat, a
class within a class, `\\A`. Whether a pattern finds a name doesn't hang on which way it tries
first, so a lazy repeat is a plain one here.

`answers` puts patterns to every name an MCP tool can have, which are without end. After any
part of a name only the set of states a pattern may be in counts, and there are finitely many
such sets. So it goes through all of them, and what no name answers there, none does.
"""

from __future__ import annotations

import re
import string
from collections import deque
from collections.abc import Iterable, Sequence

#: How large a pattern's machine may be, how deep its groups, and how many steps `answers`
#: takes: past one of these it is `Unsure`, within a few milliseconds.
_MOST_STATES = 600
_MOST_DEEP = 30
_MOST_STEPS = 12_000


class Unreadable(ValueError):
    """A harness can't read the pattern."""


class Unsure(ValueError):
    """Loadout can't tell what the pattern finds."""


def _chars(chars: str) -> int:
    """`chars` as a class, which is a number with a bit for each ASCII character it takes."""
    return sum(1 << ord(char) for char in chars)


_ANY = (1 << 128) - 1   # a line's end too, which no name holds
_WORD = _chars(string.ascii_letters + string.digits + "_")
_ESCAPES = {"d": _chars(string.digits), "w": _WORD, "s": _chars(" \t\n\r\f\v"),
            "n": _chars("\n"), "r": _chars("\r"), "t": _chars("\t"), "f": _chars("\f"),
            "v": _chars("\v")}
_ESCAPES |= {name.upper(): _ANY & ~_ESCAPES[name] for name in "dws"}

#: A piece of a pattern: a class, a place (`^`, `$`, `b`, `B`), or what holds others: `row`,
#: one after another, `either`, or `again` with the least and the most times (None: no most).
type _Piece = int | str | tuple


class _Reader:
    """Reads a pattern's text into pieces."""

    def __init__(self, text: str) -> None:
        self.text, self.position, self.depth = text, 0, 0

    def take(self, form: str) -> re.Match[str] | None:
        """What stands here of `form`, gone past; None, and nothing gone past, without it."""
        if found := re.compile(form).match(self.text, self.position):
            self.position = found.end()
        return found

    def need(self, form: str, *, else_unsure: bool = False) -> re.Match[str]:
        """`take`, where a pattern without it can't be read, or loadout doesn't know it."""
        if found := self.take(form):
            return found
        raise (Unsure if else_unsure and self.position < len(self.text) else Unreadable)(self.text)

    def refuse(self, form: str) -> None:
        """Raises `Unsure` where `form` stands here."""
        if self.take(form):
            raise Unsure(self.text)

    def whole(self) -> _Piece:
        piece = self.either()
        self.need(r"\Z")   # a `)` of no group
        return piece

    def either(self) -> _Piece:
        ways = [self.row()]
        while self.take(r"\|"):
            ways.append(self.row())
        return ("either", ways)

    def row(self) -> _Piece:
        pieces = []
        while not self.take(r"(?=[|)]|\Z)"):
            pieces.append(self.repeated(self.one()))
        return ("row", pieces)

    def repeated(self, piece: _Piece) -> _Piece:
        found = self.take(r"(?:([*+?])|\{([0-9]{1,4})(?:(,)([0-9]{1,4})?)?\})\??")
        if not found:
            return piece
        sign, least, comma, most = found.groups()
        if sign:
            low, high = int(sign == "+"), 1 if sign == "?" else None
        else:
            low = int(least)
            high = int(most) if most else None if comma else low
        if high is not None and high < low:
            raise Unreadable(self.text)
        self.refuse(r"[*+?{]")
        if isinstance(piece, str):
            raise Unsure(self.text)
        return ("again", piece, low, high)

    def one(self) -> _Piece:
        if self.take(r"\((?!\?)|\(\?:"):
            self.depth += 1
            if self.depth > _MOST_DEEP:
                raise Unsure(self.text)
            piece = self.either()
            self.need(r"\)")
            self.depth -= 1
            return piece
        if self.take(r"\(\?<?[=!]|\\[1-9]|[*+?]"):   # looks around or back, repeats nothing
            raise Unreadable(self.text)
        if self.take(r"\["):
            return self.one_of()
        if place := self.take(r"[$^]|\\[bB]"):
            return place[0][-1]
        if self.take(r"\."):
            return _ANY
        if self.take(r"\\"):
            return self.escaped()
        return _chars(self.need(r"(?![](){}[])[ -~]", else_unsure=True)[0])

    def one_of(self) -> int:
        negated = self.take(r"\^")
        self.refuse(r"\]")   # it ends the class for one library and is in it for another
        taken = 0
        while not self.take(r"\]"):
            first = last = self.member()
            if self.take(r"-(?![]-])"):
                last = self.member()
                if first.bit_count() > 1 or last.bit_count() > 1:
                    raise Unsure(self.text)
                if first > last:
                    raise Unreadable(self.text)
                first = 2 * last - first   # each bit from the one to the other
            taken |= first
        return _ANY & ~taken if negated else taken

    def member(self) -> int:
        self.refuse(r"\[|&&|--|~~")
        if self.take(r"\\"):
            return self.escaped()
        return _chars(self.need(r"[ -~]", else_unsure=True)[0])

    def escaped(self) -> int:
        """The class that what stands after a backslash is."""
        if code := self.take(r"(?:x|u00)([0-7][0-9A-Fa-f])"):
            return 1 << int(code[1], 16)
        found = self.need(r"[dDwWsSnrtfv]|[ -/:;=?@[-`{-~]", else_unsure=True)[0]
        return _ESCAPES.get(found) or _chars(found)


#: What stands before or after a place in a name: nothing, a character of a word, another.
_NOTHING, _IN_WORD, _OTHER = 0, 1, 2
_PLACES = {"^": lambda before, after: before == _NOTHING,
           "$": lambda before, after: after == _NOTHING,
           "b": lambda before, after: (before == _IN_WORD) != (after == _IN_WORD),
           "B": lambda before, after: (before == _IN_WORD) == (after == _IN_WORD)}


class Pattern:
    """A pattern as a machine: `found_in` asks it of one name, `answers` of every MCP
    tool's. Raises `Unreadable` or `Unsure` when it can't be made.

    Where it stands in a name is a number, by which `_stands` has the states it may be in
    and what comes before. It is 0 once the pattern is found."""

    def __init__(self, text: str) -> None:
        self._text = text
        #: Each state: the class or place it waits for (None: nothing), and where it leads.
        self._states: list[tuple[int | str | None, list[int]]] = [(None, [])]
        self._built = 0
        self._start = self._build(_Reader(text).whole(), 0)   # state 0: found
        self._stands: list[tuple[frozenset[int], int]] = [(frozenset([0]), _NOTHING)]
        self._numbers = {self._stands[0]: 0}
        self._opened: dict[tuple[int, int], dict[int, set[int]] | None] = {}
        self._stepped: dict[tuple[int, int], int] = {}

    def _add(self, waits_for: int | str | None, leads_to: list[int]) -> int:
        self._states.append((waits_for, leads_to))
        return len(self._states) - 1

    def _build(self, piece: _Piece, then: int) -> int:
        """Adds the states of `piece`, which leads on to the state `then`; gives its first."""
        self._built += 1
        if self._built > _MOST_STATES:
            raise Unsure(self._text)
        if not isinstance(piece, tuple):
            return self._add(piece, [then])
        kind, held, *times = piece
        if kind == "either":
            return self._add(None, [self._build(way, then) for way in held])
        if kind == "row":
            for part in reversed(held):
                then = self._build(part, then)
            return then
        least, most = times
        if most is None:
            again = [then]
            then = self._add(None, again)
            again.append(self._build(held, then))
        else:
            for _ in range(most - least):
                then = self._add(None, [self._build(held, then), then])
        for _ in range(least):
            then = self._build(held, then)
        return then

    def _number(self, states: frozenset[int], before: int) -> int:
        if (stand := (states, before)) not in self._numbers:
            self._numbers[stand] = len(self._stands)
            self._stands.append(stand)
        return self._numbers[stand]

    def size(self, stand: int) -> int:
        """How many states the machine may be in at `stand`."""
        return len(self._stands[stand][0])

    def open(self, stand: int, after: int) -> dict[int, set[int]] | None:
        """The classes that lead on from `stand`, each with the states it leads to, when
        `after` comes next; None when the pattern is found there."""
        if (key := (stand, after)) in self._opened:
            return self._opened[key]
        states, before = self._stands[stand]
        seen, left, out = set(states), list(states), {}
        while left:
            waits_for, leads_to = self._states[state := left.pop()]
            if state == 0:
                out = None
                break
            if isinstance(waits_for, int):
                out.setdefault(waits_for, set()).update(leads_to)
            elif waits_for is None or _PLACES[waits_for](before, after):
                left += (new := set(leads_to) - seen)
                seen |= new
        self._opened[key] = out
        return out

    def step(self, stand: int, char: int) -> int:
        """Where the machine stands once it has read the character with the bit `char`."""
        if (key := (stand, char)) in self._stepped:
            return self._stepped[key]
        kind = _IN_WORD if char & _WORD else _OTHER
        opened = self.open(stand, kind)
        out = 0 if opened is None else self._number(frozenset([self._start]).union(
            *(leads_to for chars, leads_to in opened.items() if chars & char)), kind)
        self._stepped[key] = out
        return out

    def read(self, text: str) -> int:
        """Where the machine stands once it has read `text`, the start of a name."""
        stand = self._number(frozenset([self._start]), _NOTHING)
        for char in text:
            stand = self.step(stand, 1 << ord(char))
        return stand

    def found_in(self, name: str) -> bool:
        """Whether the pattern is found anywhere in `name`, one of ASCII."""
        return self.open(self.read(name), _NOTHING) is None


_HYPHEN, _UNDERSCORE = _chars("-"), _chars("_")
#: How much of `<server>__<tool>` a name has after `mcp__`, by what comes next, a `_` or
#: another character: 1, a server; 2, a `_` after it; 3, both; 4, a tool too.
_PARTS = ((1, 1), (2, 1), (3, 1), (4, 4), (4, 4))


def answers(asked: Sequence[tuple[Pattern, bool]]) -> dict[tuple[bool, ...], str]:
    """Every answer the patterns `asked` give together to the name of an MCP tool, each with
    a shortest name that gets it. A pattern with True beside it is asked of the name with
    `_` for each `-`. Raises `Unsure` past `_MOST_STEPS`."""
    patterns = [pattern for pattern, _ in asked]
    hyphens = [_UNDERSCORE if spelled else _HYPHEN for _, spelled in asked]
    first = (0, tuple(pattern.read("mcp__") for pattern in patterns))
    out: dict[tuple[bool, ...], str] = {}
    told_apart: dict[tuple[int, ...], list[int]] = {}
    seen, left, steps = {first}, deque([(first, "mcp__")]), 0
    while left:
        (part, stands), name = left.popleft()
        each = list(zip(patterns, stands, hyphens, strict=True))
        if part == 4:
            out.setdefault(tuple(pattern.open(stand, _NOTHING) is None
                                 for pattern, stand, _ in each), name)
        if stands not in told_apart:
            told_apart[stands] = _told_apart(chars for pattern, stand, _ in each
                                             for chars in pattern.open(stand, _IN_WORD) or ())
            steps += sum(pattern.size(stand) for pattern, stand, _ in each)
        steps += len(told_apart[stands]) * len(each)
        if steps > _MOST_STEPS:
            raise Unsure(name)
        for char in told_apart[stands]:
            new = (_PARTS[part][char != _UNDERSCORE], tuple(
                [pattern.step(stand, hyphen if char == _HYPHEN else char)
                 for pattern, stand, hyphen in each]))
            if new not in seen:
                seen.add(new)
                left.append((new, name + chr(char.bit_length() - 1)))
    return out


def _told_apart(classes: Iterable[int]) -> list[int]:
    """A character for each kind that `classes` tell apart among those of an MCP tool's name,
    where `_` and `-` are each their own. Any character speaks for all of its kind."""
    kinds = [_WORD & ~_UNDERSCORE]
    for chars in set(classes):
        kinds = [part for kind in kinds for part in (kind & chars, kind & ~chars) if part]
    return [*(kind & -kind for kind in kinds), _UNDERSCORE, _HYPHEN]


__all__ = ["Pattern", "Unreadable", "Unsure", "answers"]
