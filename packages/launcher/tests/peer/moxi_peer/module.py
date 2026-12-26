"""The announcement of peer: one row on Home, ordered above the launcher's Sessions row,
that says `quiet` and needs nothing until a test sends it another report, and facts about
sessions, which report what a test sends them and stand, by their `order`, where sessions'
own do: before the names the launcher gives."""

INTERFACES = frozenset({1})
SUMMARY = "A module the launcher's browser tests install"
PAGE = "moxi_peer.page:PAGE"
COMPONENTS = {
    "row": {"script": "row.js", "title": "Peer", "doc": "A row for Home that needs nothing",
            "contract": 1, "place": "block", "home": True, "home_as": "row", "order": 50},
    "facts": {"script": "facts.js", "title": "Peer facts", "doc": "Facts about sessions a test sends",
              "contract": 1, "place": "block", "home": True, "home_as": "facts", "about": "session",
              "order": 30},
}
