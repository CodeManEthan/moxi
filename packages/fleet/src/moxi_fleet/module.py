"""The announcement of Moxi's fleet module, which moxi.modules reads.

fleet gives a session launched as the fleet lead its role, its five task paths and the
list of Moxi modules installed here, in one turns start row. It requires turns and
imports no other module.
"""

INTERFACES = frozenset({1})
API = "moxi_fleet.api"
SUMMARY = ("A fleet lead: a session over the other agents, given its role, its task paths "
           "and the Moxi modules installed, at every start")
OPTIONAL = {}
GATED = {}
SESSION_ENV = {"MOXI_FLEET_LEAD": "makes the session the fleet lead"}
INTERNAL_ENV = {"MOXI_FLEET_LEAD": "set by the launcher's lead_fleet row, or by hand"}
SEGMENT = None
