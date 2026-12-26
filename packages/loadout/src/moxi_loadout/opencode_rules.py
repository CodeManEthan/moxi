"""The order of OpenCode's permission rules, worked out on plain values: what `entries`
reads from `opencode.json` and from the ledger. Nothing here reads or writes a file; the
home folder, which a pattern may start with, comes from the environment.

OpenCode goes by the last rule that matches. In the order kept here the stricter of two
rules for one command holds, whoever wrote it, as in Claude and Codex.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from typing import NamedTuple

#: The kind of an entry in OpenCode's `permission`, and where its shell rules are.
OPENCODE_RULE = "opencode-permission"
BASH = ["permission", "bash"]
#: OpenCode's actions, the laxest first. Any other value counts as an ask.
ACTIONS = ("allow", "ask", "deny")


def patterns(value) -> dict:
    """A `bash` value as `{pattern: action}`: OpenCode reads one action as `"*"`'s."""
    return value if isinstance(value, dict) else {"*": value}


def by_pattern(records: list) -> list:
    """`records`, each of a whole `bash` table (as an older loadout kept an item's own)
    made one record per pattern."""
    out = []
    for r in records:
        if r.get("kind") == OPENCODE_RULE and r.get("key") == BASH:
            out += [{**r, "key": [*BASH, pattern], "written": action}
                    for pattern, action in patterns(r.get("written")).items()]
        else:
            out.append(r)
    return out


def ranks(value) -> tuple[int, int]:
    """The laxest and the strictest action in an entry, as places in `ACTIONS`."""
    found = [ACTIONS.index(a) if a in ACTIONS else 1 for a in patterns(value).values()]
    return min(found, default=0), max(found, default=0)


def strictest_first(want: list, records: list) -> list:
    """`want` with the strictest entry first among those for one key of OpenCode's
    `permission`, so that the entry which leads there is never the laxer one. One that
    `records` say stands there gives way only to a stricter one with no action laxer than
    any of its own: of two tables of actions neither need be the stricter."""
    standing = {(r.get("file"), *(r.get("key") or [])): r.get("written") for r in records
                if r.get("kind") == OPENCODE_RULE and not r.get("prior")}
    wanted = [(e.location(), e.value) for e in want if e.kind == OPENCODE_RULE]
    first: dict[tuple, int] = {}
    keyed = []
    for i, e in enumerate(want):
        if e.kind != OPENCODE_RULE:
            keyed.append((i, 0, 0, 0, i, e))
            continue
        lax, strict = ranks(e.value)
        there, turn = standing.get((e.file, *e.key)), 0
        if there is not None and (e.location(), there) in wanted:
            stricter = lax >= ranks(there)[1] and strict > ranks(there)[0]
            turn = 1 if e.value == there else 0 if stricter else 2
        keyed.append((first.setdefault(e.location(), i), turn, -lax, -strict, i, e))
    return [e for *_, e in sorted(keyed, key=lambda k: k[:5])]


class Rule(NamedTuple):
    """One action of `permission`: `key` is the path of the entry that holds it. `pattern`
    is the one OpenCode compares, the home folder filled in; `key` and `text` have it as the
    file spells it."""

    key: tuple
    tool: str
    pattern: str
    rank: int
    text: str


def rules(permission: Mapping) -> list[Rule]:
    """Every action in `permission`, in the order OpenCode reads them."""
    out = []
    for tool, value in permission.items():
        for pattern, action in patterns(value).items():
            key = (*BASH, pattern) if tool == BASH[-1] else (BASH[0], tool)
            text = (f'"{pattern}": "{action}" in {tool}' if isinstance(value, dict)
                    else f'"{tool}": "{action}"')
            out.append(Rule(key, tool, _at_home(pattern), ranks(action)[0], text))
    return out


def _at_home(pattern: str) -> str:
    """`pattern` with the home folder where OpenCode puts it, for a pattern inside a tool's
    table and not for a tool's name: for `~` alone or before a slash, and for `$HOME` at the
    start, whatever follows it. `~you` and a `~` before a backslash stay, on Windows too."""
    if pattern == "~" or pattern.startswith("~/"):
        return os.path.expanduser("~") + pattern[1:]
    if pattern.startswith("$HOME"):
        return os.path.expanduser("~") + pattern[len("$HOME"):]
    return pattern


def overlap(one: str, other: str) -> bool:
    """Whether some text matches both patterns, a tool's name or a `Rule.pattern`: `*` is
    any text, `?` one character, and a ` *` at the end also matches nothing."""
    ends = [[p, p[:-2]] if p.endswith(" *") else [p] for p in map(_folded, (one, other))]
    return any(_meet(a, b) for a in ends[0] for b in ends[1])


def _folded(pattern: str) -> str:
    """`pattern` as OpenCode compares it: a backslash as a slash, on Windows in any case."""
    pattern = pattern.replace("\\", "/")
    return pattern.lower() if os.name == "nt" else pattern


def _meet(one: str, other: str) -> bool:
    todo, seen = [(0, 0)], set()
    while todo:
        at = i, j = todo.pop()
        if at in seen:
            continue
        seen.add(at)
        a, b = one[i:i + 1], other[j:j + 1]
        if not a and not b:
            return True
        if a == "*" or b == "*":   # a star ends here, or takes one more of the other
            todo += [(i + 1, j)] if a else []
            todo += [(i, j + 1)] if b else []
        elif a and b and (a == b or "?" in (a, b)):
            todo.append((i + 1, j + 1))
    return False


def covers(one: str, other: str) -> bool:
    """Whether every text that matches `other` surely matches `one` too, read as `overlap`
    reads them. Two ways to write one pattern, such as `*?` and `?*`, can answer no."""
    ends = [[p, p[:-2]] if p.endswith(" *") else [p] for p in map(_folded, (one, other))]
    return all(any(_contains(a, b) for a in ends[0]) for b in ends[1])


def _contains(one: str, other: str) -> bool:
    todo, seen = [(0, 0)], set()
    while todo:
        i, j = pair = todo.pop()
        if pair in seen:
            continue
        seen.add(pair)
        a, b = one[i:i + 1], other[j:j + 1]
        if not a and not b:
            return True
        if a == "*":   # it ends here, or takes one more of the other, a star of its too
            todo += [(i + 1, j), (i, j + 1)] if b else [(i + 1, j)]
        elif a and b and (a == b or (a == "?" and b != "*")):
            todo.append((i + 1, j + 1))
    return False


def undoes(later: Rule, earlier: Rule) -> bool:
    """Whether `later` lifts a limit `earlier` sets. `"*"` sets none: it is the base that
    the other rules are exceptions to, in `permission` and in `bash`."""
    base = earlier.tool == "*" or (earlier.key == (*BASH, "*") and later.tool == BASH[-1])
    return (later.rank < earlier.rank and not base and overlap(later.tool, earlier.tool)
            and overlap(later.pattern, earlier.pattern))


def _deciding(one: list[Rule]) -> list[Rule]:
    """The rules of `one` entry that can decide: its `"*"` decides over all before it."""
    stars = [i for i, r in enumerate(one) if r.pattern == "*"]
    return one[stars[-1]:] if stars else one


def _lifts(rule: Rule, before: list[Rule], own: set) -> Rule | None:
    """The limit `rule` lifts when it stands after `before`: the nearest one."""
    return next(_all_lifted(rule, before, own), None)


def _all_lifted(rule: Rule, before: list[Rule], own: set) -> Iterator[Rule]:
    """Each limit `rule` lifts when it stands after `before`, the nearest first. One that a
    later rule of the person's for the whole tool decides over already is no limit."""
    for r in reversed(before):
        if undoes(rule, r):
            yield r
        if r.key not in own and r.pattern == "*" and (r.tool in ("*", rule.tool) or (
                rule.tool == BASH[-1] and overlap(r.tool, rule.tool))):
            return


def lifted(own: list[Rule], standing: Mapping) -> list[tuple[Rule, Rule]]:
    """Each rule of `own`, an agent's, that lifts a limit in the `permission` that stands,
    `standing`, with that limit: an agent's rules come after all of those. One that a later
    rule of `own` sets again isn't lifted."""
    before = rules(standing)
    return [(rule, limit) for i, rule in enumerate(own)
            for limit in _all_lifted(rule, before, set())
            if not any(r.rank >= limit.rank and covers(r.tool, limit.tool)
                       and covers(r.pattern, limit.pattern) for r in own[i + 1:])]


def _ordered(node: dict, own: set, *, shell: bool, after=frozenset()) -> list:
    """The keys of `permission`, or with `shell` of its `bash`, in the order that holds.
    `own` are the ones loadout places; the others keep their order. Those in `after` stay
    after `bash`, whatever limit of its they lift."""
    def read(key):
        return rules({BASH[-1]: {key: node[key]}} if shell else {key: node[key]})

    order = [k for k in node if k not in own]
    if "*" in own:
        order.insert(0, "*")
    start = order.index("*") + 1 if "*" in order else 0
    limits = [_deciding(read(k)) for k in order]
    if not shell and BASH[-1] in own:   # the latest place where it lifts nothing
        mine = read(BASH[-1])
        spot = next(i for i in range(len(order), start - 1, -1) if i == start or not any(
            _lifts(m, [r for x in limits[:i] for r in x], set()) for m in mine))
        order.insert(spot, BASH[-1])
        limits.insert(spot, mine)
    place: dict[str, tuple] = {}
    mine = [k for k in node if k in own and k not in order]
    # The strictest first, so that each finds the ones of loadout's it has to go before.
    for key in sorted(mine, key=lambda k: ranks(node[k])[::-1], reverse=True):
        lax, strict = ranks(node[key])
        its = read(key)
        position = start if strict == 0 else min(
            [i for i in range(start, len(order))
             if not (key in after and order[i] == BASH[-1])
             and any(undoes(m, r) for m in its for r in limits[i])]
            + [at[0] for k, at in place.items()
               if any(undoes(m, r) for m in its for r in read(k))], default=len(order))
        place[key] = position, strict, lax, mine.index(key)
    for key in sorted(mine, key=place.get, reverse=True):
        order.insert(place[key][0], key)
    return order


def loadouts_bash(permission: dict, own: set) -> bool:
    """Whether `bash` holds nothing but loadout's rules, so that loadout places it."""
    shell = permission.get(BASH[-1])
    return isinstance(shell, dict) and bool(shell) and all((*BASH, k) in own for k in shell)


def _arranged(permission: dict, own: set, *, stays: bool = False, after=frozenset()) -> dict:
    """`permission` in the order that holds. With `stays` a `bash` of loadout's keeps its
    place among the person's entries, as theirs does."""
    shell = permission.get(BASH[-1])
    if isinstance(shell, dict):
        mine = {k for k in shell if (*BASH, k) in own}
        permission = {**permission, BASH[-1]: {
            k: shell[k] for k in _ordered(shell, mine, shell=True)}}
    mine = {k for k in permission if (BASH[0], k) in own}
    if loadouts_bash(permission, own) and not stays:
        mine.add(BASH[-1])
    return {k: permission[k] for k in _ordered(permission, mine, shell=False, after=after)}


def held_back(permission: dict, own: set, free: set) -> dict[tuple, Rule]:
    """The rules in `bash` that aren't to be written, each with the limit it would lift.
    `own` are the keys of loadout's rules, `free` those of them that may be left out.

    One is a rule in a `bash` of the person's that stands after a wildcard for `bash`.
    Where one entry of theirs, in `bash` or after it, covers all it matches, the wildcard
    decides none of that already, so the rule lifts nothing and is written. The other is an
    allow without which a limit of loadout's holds: a wildcard for `bash` is a limit on one
    side of it and overrules the denies in it on the other, so where an allow and a deny in
    `bash` want different sides, the deny has its way."""
    shell = permission.get(BASH[-1])
    if not isinstance(shell, dict):
        return {}
    allows = {k for k, a in shell.items() if a == "allow" and (*BASH, k) in own & free}
    without = _arranged({**permission, BASH[-1]: {
        k: a for k, a in shell.items() if k not in allows}}, own)
    lost = [{(rule, r) for rule, later in overruled(p, own) for r in later}
            for p in (_arranged(permission, own), without)]
    placed = loadouts_bash(permission, own)
    if placed and lost[0] <= lost[1]:
        return {}
    position = list(without).index(BASH[-1])
    before = rules(dict(list(without.items())[:position]))
    # What the person has that decides after those over every command it matches.
    theirs = [] if placed else [r for r in rules(dict(list(without.items())[position:]))
                                if r.key not in own and covers(r.tool, BASH[-1])]
    found = {}
    for rule in rules({BASH[-1]: shell}):
        if rule.key in own & free and not any(
                covers(r.pattern, rule.pattern) for r in theirs):
            limit = _lifts(rule, before, own)
            if limit is not None and (rule.rank == 0 or limit.key not in own):
                found[rule.key] = limit
    return found


def put_in_order(permission: dict, own: set, added=frozenset()) -> set[tuple]:
    """Put loadout's entries in `permission` where they hold, `own` their keys' paths: its
    allows after `"*"`; its denies last; and what else it has as late as it can stand
    without lifting a limit of the person's. A `bash` with nothing but loadout's rules in it
    is loadout's to place too. Returns loadout's keys that stood wrong.

    While an allow is there that isn't to be (`held_back`; a run in a narrower scope leaves
    another item's), no place of `bash` keeps every limit. It stays where it is then, and
    so does a wildcard of loadout's after it, unless it is one of `added`, the keys this run
    adds: nothing that holds stops holding."""
    own = set(own)
    stays = any(permission[BASH[-1]][key[-1]] == "allow"
                for key in held_back(permission, own, own))
    after = set()
    if stays:
        keys = list(permission)
        after = set(keys[keys.index(BASH[-1]) + 1:]) - set(added)
    then = _arranged(permission, own, stays=stays, after=after)
    if loadouts_bash(permission, own):
        own.add(tuple(BASH))
    wrong = set()
    for path, node, new in ((BASH, permission.get(BASH[-1]), then.get(BASH[-1])),
                            (BASH[:1], permission, then)):
        if not isinstance(node, dict):
            continue
        was = {k: i for i, k in enumerate(node)}
        now = {k: i for i, k in enumerate(new)}
        wrong |= {(*path, k) for k in node if (*path, k) in own
                  and any((was[k] < was[j]) != (now[k] < now[j]) for j in node if j != k)}
        items = list(new.items())
        node.clear()
        node.update(items)
    return wrong


def overruled(permission: dict, keys: set) -> list[tuple[Rule, list[Rule]]]:
    """Each rule of the entries at `keys` that doesn't hold in full, with the laxer ones
    after it. In a table of several actions `"*"` is the base of the ones after it."""
    every = rules(permission)
    found = [(rule, [r for r in every[i + 1:] if undoes(r, rule)
                     and (r.key != rule.key or rule.pattern != "*")])
             for i, rule in enumerate(every) if rule.key in keys]
    return [(rule, later) for rule, later in found if later]


def shortfall(rule: Rule, later: list[Rule], own: set) -> str:
    """Why `rule` doesn't hold in full, naming the `later` ones, and what mends it. `own`
    are the keys of loadout's rules."""
    theirs = [r for r in later if r.key not in own]
    names = " and ".join(("your " if r in theirs else "") + r.text for r in later)
    ways = []
    if theirs:
        ways.append("move yours above it")
    if any(r.key == rule.key and r.key in own for r in later):
        ways.append("put the stricter one last in its item")
    if any(r.key != rule.key and r.key in own for r in later):
        ways.append("change one of the two in loadout.toml")
    return (f"{rule.text} doesn't hold in full: {names} "
            f"{'stands' if len(later) == 1 else 'stand'} after it, and OpenCode goes by the "
            f"last rule that matches; {'; '.join(ways)}")
