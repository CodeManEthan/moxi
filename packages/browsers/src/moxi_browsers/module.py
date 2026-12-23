"""The announcement of Moxi's browsers module, which moxi.modules reads.

browsers keeps the person's config of the browser profiles agents may use: the guard's
switch, the pace, the extra deny and challenge lists, the engines' binaries and one
table per profile, read at each use and checked by `moxi_browsers.settings`. Its record
types (`moxi_browsers.records`) are an open's record and the audit's lines. Its state
(`STORES`) is the audit, the damaged files a repair kept, each profile's hold file, its
mutex and open record, and the record of a repair owed or unfinished; its doctor rows
(`DOCTOR`) read them. It offers no interface, no API and no command. turns is its
optional link.
"""

INTERFACES = frozenset()
API = None
CLI = None
SUMMARY = ("Browser profiles your agents may use: register them, open them, and have your "
           "rules checked")
OPTIONAL = {
    "turns": "Finding the agent session a browsers command runs in, through turns; without "
             "turns every caller counts as an agent with no session.",
}
GATED = {}
INTERNAL_ENV = {}
#: The config schema, read at each use.
SETTINGS = "settings.toml"
#: The module's whole loader over a config text: the schema, then the engines' and the
#: profiles' tables.
CONFIG_CHECK = "moxi_browsers.settings:check_text"
SETUP = None
SEGMENT = None
#: `moxi doctor browsers`' rows: holds waiting for the person, live and stale opens, and
#: the audit's state. None opens a browser or changes a profile.
DOCTOR = "moxi_browsers.doctor:rows"
#: The audit is the one history of every profile and is never rebuilt; the files a repair
#: kept are history too. A hold file stands beside the audit and may hold what the audit
#: lost. The locks folder holds each profile's mutex and open record. The repair record
#: keeps opens refused until a repair is done.
STORES = {
    "audit": {"root": "state", "path": "audit.jsonl", "kind": "jsonl", "private": True,
              "retention": "keep", "rebuildable": False, "lazy": True},
    "holds": {"root": "state", "path": "holds", "kind": "dir", "private": True,
              "retention": "keep", "rebuildable": False, "lazy": True},
    "kept": {"root": "state", "path": "kept", "kind": "dir", "private": True,
             "retention": "keep", "rebuildable": False, "lazy": True},
    "locks": {"root": "state", "path": "locks", "kind": "dir", "private": True,
              "retention": "keep", "rebuildable": False, "lazy": True},
    "repair": {"root": "state", "path": "repair.json", "kind": "file", "private": True,
               "retention": "keep", "rebuildable": False, "lazy": True},
}
