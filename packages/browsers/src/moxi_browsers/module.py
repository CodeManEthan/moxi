"""The announcement of Moxi's browsers module, which moxi.modules reads.

browsers keeps the person's config of the browser profiles agents may use: the guard's
switch, the pace, the extra deny and challenge lists, the engines' binaries and one
table per profile, read at each use and checked by `moxi_browsers.settings`. Its record
types (`moxi_browsers.records`) are an open's record and the audit's lines. It offers no
interface, no API and no command. turns is its optional link.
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
