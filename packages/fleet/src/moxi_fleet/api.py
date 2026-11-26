"""fleet's library for other modules.

`LEAD_ENV` is the variable that makes a session the fleet lead: the launcher's
`lead_fleet` row stamps it, or a person sets it by hand on a launch.
"""

#: Set to 1 in a session's environment, it makes the session the fleet lead.
LEAD_ENV = "MOXI_FLEET_LEAD"

__all__ = ["LEAD_ENV"]
