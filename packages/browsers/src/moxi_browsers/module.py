"""The announcement of Moxi's browsers module, which moxi.modules reads.

browsers keeps the person's config of the browser profiles agents may use: the guard's
switch, the pace, the extra deny and challenge lists, the engines' binaries and one
table per profile, read at each use and checked by `moxi_browsers.settings`. Its record
types (`moxi_browsers.records`) are an open's record and the audit's lines. Its state
(`STORES`) is the audit, the accounts the person accepted as signed in by hand, the
accounts each profile's first signed-in agent open pinned, the damaged files a repair kept, each profile's hold file, its mutex and open record, the
record of a repair owed or unfinished, the private folder of each separate display an
agent's browser runs on, each open's handshake folder and each profile's last agent
open; its doctor rows (`DOCTOR`) read them, with rows of the registered profiles,
unregistered signed-in stores, whether an agent's open may go ahead and moved folders.
Its command, `moxi browsers` (`CLI`), registers, lists, shows, retires, clears, opens and
closes profiles and reads and repairs the audit. It offers no interface and no API.
comms, the launcher and turns are its optional links: through the launcher an agent's
person act asks the person and is done once after their yes (`moxi_browsers.requests`).
"""

INTERFACES = frozenset()
API = None
CLI = "moxi_browsers.cli:main"
SUMMARY = ("Browser profiles your agents may use: register them, open them, and have your "
           "rules checked")
SHORT_SUMMARY = "browser profiles your agents may use"
OPTIONAL = {
    "comms": "An agent's open and its audit lines name the agent by the comms name its "
             "session holds, and a hold sends one notice to `notify.to` under browsers' "
             "reserved name; without comms an agent is named unknown and a hold shows in "
             "the audit, the commands and doctor alone.",
    "launcher": "An agent's person act asks the person through the launcher's shared "
                "approval and is done once, after their yes, with `--request ID`; without "
                "the launcher, or with one too old to offer it, an agent's person act is "
                "refused and names the command the person runs at their own terminal.",
    "turns": "Finding the agent session a browsers command runs in, through turns; without "
             "turns every caller counts as an agent with no session.",
}
GATED = {}
#: The send-only name a hold's notice goes under.
RESERVED_NAMES = ["browsers"]
INTERNAL_ENV = {}
#: The config schema, read at each use.
SETTINGS = "settings.toml"
#: The module's whole loader over a config text: the schema, then the engines' and the
#: profiles' tables.
CONFIG_CHECK = "moxi_browsers.settings:check_text"
SETUP = None
SEGMENT = None
#: `moxi doctor browsers`' rows: the registered profiles' stores, binaries and copy
#: checks, signed-in stores no profile registers, holds waiting for the person, live and
#: stale opens, the audit's state, whether a separate display can be made, whether an
#: agent's open may go ahead, whether an agent's request can reach the person, and moved
#: folders. None opens a browser or a display or changes a profile.
DOCTOR = "moxi_browsers.doctor:rows"
#: The accounts folder holds, per profile, the accounts the person accepted as signed in
#: by hand. The audit is the one history of every profile and is never rebuilt; the files a repair
#: kept are history too. A hold file stands beside the audit and may hold what the audit
#: lost. The pins folder holds, per profile, the accounts its first signed-in agent open
#: found, which later opens and turns' stop compare. The locks folder holds each profile's mutex and open record. The repair record
#: keeps opens refused until a repair is done. The displays folder holds one private
#: folder per separate display, with its access key, removed when the display ends.
#: The launch folder holds each open's handshake with its supervisor, removed once the
#: open is live or has failed. The pace folder holds each profile's last agent open; a
#: lost one counts as an open now.
STORES = {
    "accounts": {"root": "state", "path": "accounts", "kind": "dir", "private": True,
                 "retention": "keep", "rebuildable": False, "lazy": True},
    "audit": {"root": "state", "path": "audit.jsonl", "kind": "jsonl", "private": True,
              "retention": "keep", "rebuildable": False, "lazy": True},
    "displays": {"root": "state", "path": "displays", "kind": "dir", "private": True,
                 "retention": "keep", "rebuildable": True, "lazy": True},
    "holds": {"root": "state", "path": "holds", "kind": "dir", "private": True,
              "retention": "keep", "rebuildable": False, "lazy": True},
    "kept": {"root": "state", "path": "kept", "kind": "dir", "private": True,
             "retention": "keep", "rebuildable": False, "lazy": True},
    "launch": {"root": "state", "path": "launch", "kind": "dir", "private": True,
               "retention": "keep", "rebuildable": True, "lazy": True},
    "locks": {"root": "state", "path": "locks", "kind": "dir", "private": True,
              "retention": "keep", "rebuildable": False, "lazy": True},
    "pace": {"root": "state", "path": "pace", "kind": "dir", "private": True,
             "retention": "keep", "rebuildable": True, "lazy": True},
    "pins": {"root": "state", "path": "pins", "kind": "dir", "private": True,
             "retention": "keep", "rebuildable": False, "lazy": True},
    "repair": {"root": "state", "path": "repair.json", "kind": "file", "private": True,
               "retention": "keep", "rebuildable": False, "lazy": True},
}
