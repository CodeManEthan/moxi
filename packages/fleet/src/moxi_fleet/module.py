"""The announcement of Moxi's fleet module, which moxi.modules reads.

fleet gives a session launched as the fleet lead its role, its five task paths and the
list of Moxi modules installed here, without the packages turns gives a line of their
own at that start. The text travels with the launch's instructions
where supported, or in one turns start row. Fleet requires turns and imports no other
module.
"""

INTERFACES = frozenset({1, 2})
API = "moxi_fleet.api"
#: What `moxi fleet` runs, in process, as `main(argv, prog="moxi fleet")`.
CLI = "moxi_fleet.cli:main"
SUMMARY = ("A fleet lead: a session over the other agents, given its role, its task paths "
           "and the Moxi modules installed, with its launch instructions or at start")
OPTIONAL = {}
GATED = {}
SESSION_ENV = {"MOXI_FLEET_LEAD": "makes the session the fleet lead"}
INTERNAL_ENV = {"MOXI_FLEET_LEAD": "set by the launcher's lead_fleet row to instructions "
                "when it carries the text, or to 1 for the start row, which you can set by hand"}
#: The config schema: `launcher_owner`, read at each use.
SETTINGS = "settings.toml"
#: The module's whole loader over a config text: the schema, then the owner's bound.
CONFIG_CHECK = "moxi_fleet.settings:check"
SEGMENT = None
