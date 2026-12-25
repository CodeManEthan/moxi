"""The order of OpenCode's permission rules, worked out on plain values: what `entries`
reads from `opencode.json` and from the ledger. Nothing here reads or writes a file.

OpenCode goes by the last rule that matches. In the order kept here the stricter of two
rules for one command holds, whoever wrote it, as in Claude and Codex.
"""

from __future__ import annotations

import os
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
    """One action of `permission`: `key` is the path of the entry that holds it."""

    key: tuple
    tool: str
    pattern: str
    rank: int
    text: str


def rules(permission: dict) -> list[Rule]:
    """Every action in `permission`, in the order OpenCode reads them."""
    out = []
    for tool, value in permission.items():
        for pattern, action in patterns(value).items():
            key = (*BASH, pattern) if tool == BASH[-1] else (BASH[0], tool)
            text = (f'"{pattern}": "{action}" in {tool}' if isinstance(value, dict)
                    else f'"{tool}": "{action}"')
            out.append(Rule(key, tool, pattern, ranks(action)[0], text))
    return out


def overlap(one: str, other: str) -> bool:
    """Whether some text matches both patterns: `*` is any text, `?` one character, and a
    ` *` at the end also matches nothing."""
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


def undoes(later: Rule, earlier: Rule) -> bool:
    """Whether `later` lifts a limit `earlier` sets. `"*"` sets none: it is the base that
    the other rules are exceptions to, in `permission` and in `bash`."""
    base = earlier.tool == "*" or (earlier.key == (*BASH, "*") and later.tool == BASH[-1])
    return (later.rank < earlier.rank and not base and overlap(later.tool, earlier.tool)
            and overlap(later.pattern, earlier.pattern))


def _ordered(node: dict, own: set, *, shell: bool) -> list:
    """The keys of `permission`, or with `shell` of its `bash`, in the order that holds.
    `own` are the ones loadout places; the others keep their order."""
    def read(key):
        return rules({BASH[-1]: {key: node[key]}} if shell else {key: node[key]})

    order = [k for k in node if k not in own]
    if "*" in own:
        order.insert(0, "*")
    start = order.index("*") + 1 if "*" in order else 0
    limits = [read(k) for k in order]
    placed = []
    for key in node:
        if key not in own or key == "*":
            continue
        lax, strict = ranks(node[key])
        mine = read(key)
        position = start if strict == 0 and (shell or key != BASH[-1]) else next(
            (i for i in range(start, len(order))
             if any(undoes(m, r) for m in mine for r in limits[i])), len(order))
        placed.append((position, strict, lax, len(placed), key))
    for position, *_, key in sorted(placed, reverse=True):
        order.insert(position, key)
    return order


def put_in_order(permission: dict, own: set) -> set[tuple]:
    """Put loadout's entries in `permission` where they hold, `own` their keys' paths: its
    allows after `"*"`; its denies last; and what else it has as late as it can stand
    without lifting a limit of the person's. A `bash` with nothing but loadout's rules in it
    is loadout's to place too. Returns loadout's keys that stood wrong."""
    shell = permission.get(BASH[-1])
    own = set(own)
    if isinstance(shell, dict) and shell and all((*BASH, k) in own for k in shell):
        own.add(tuple(BASH))
    wrong = set()
    for path, node in ((BASH, shell), (BASH[:1], permission)):
        if not isinstance(node, dict):
            continue
        mine = {k for k in node if (*path, k) in own}
        order = _ordered(node, mine, shell=path == BASH)
        now = {k: i for i, k in enumerate(node)}
        then = {k: i for i, k in enumerate(order)}
        wrong |= {(*path, k) for k in mine
                  if any((now[k] < now[j]) != (then[k] < then[j]) for j in node if j != k)}
        items = [(k, node[k]) for k in order]
        node.clear()
        node.update(items)
    return wrong


def lifted(permission: dict, own: set) -> dict[tuple, Rule]:
    """The limit of the person's that each of loadout's rules in `own` lifts where it stands.
    In the order that holds, that is only a rule in a `bash` of the person's which stands
    after their own wildcard for `bash`."""
    found = {}
    every = rules(permission)
    for i, rule in enumerate(every):
        if rule.key not in own:
            continue
        for r in reversed(every[:i]):
            if r.key in own:
                continue
            if undoes(rule, r):
                found[rule.key] = r
                break
            if r.pattern == "*" and r.tool in ("*", rule.tool):   # decides over all before it
                break
    return found


def overruled(permission: dict, keys: set) -> list[tuple[Rule, list[Rule]]]:
    """Each rule of the entries at `keys` that doesn't hold in full, with the laxer ones
    after it."""
    every = rules(permission)
    found = [(rule, [r for r in every[i + 1:] if r.key != rule.key and undoes(r, rule)])
             for i, rule in enumerate(every) if rule.key in keys]
    return [(rule, later) for rule, later in found if later]
