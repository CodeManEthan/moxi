"""The order of OpenCode's permission rules, worked out on plain values: what `entries`
reads from `opencode.json` and from the ledger. Nothing here reads or writes a file.
"""

from __future__ import annotations

#: The kind of an entry in OpenCode's `permission`, and where its shell rules are.
OPENCODE_RULE = "opencode-permission"
BASH = ["permission", "bash"]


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


def strictness(value) -> int:
    """0 for an allow, 2 for a deny, 1 for an ask or a table of several."""
    actions = list(value.values()) if isinstance(value, dict) else [value]
    return next((rank for rank, action in ((0, "allow"), (2, "deny"))
                 if all(a == action for a in actions)), 1)


def strictest_first(want: list) -> list:
    """`want` with the strictest entry first among those for one key of OpenCode's
    `permission`, so that the entry which leads there is never the laxer one."""
    first: dict[tuple, int] = {}
    keyed = []
    for i, e in enumerate(want):
        rule = e.kind == OPENCODE_RULE
        keyed.append((first.setdefault(e.location(), i) if rule else i,
                      -strictness(e.value) if rule else 0, i, e))
    return [e for *_, e in sorted(keyed, key=lambda k: k[:3])]


def ordered(node: dict, own: set) -> list:
    """`node`'s keys in the order that holds, `own` the ones placed as loadout's."""
    rest = [k for k in node if k not in own]
    if "*" in own:
        rest.insert(0, "*")
    after = rest.index("*") + 1 if "*" in rest else 0
    ranked: list[list] = [[], [], []]
    for k in node:
        if k in own and k != "*":
            ranked[strictness(node[k])].append(k)
    return rest[:after] + ranked[0] + ranked[1] + rest[after:] + ranked[2]
