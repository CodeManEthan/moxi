"""The door's two tunnel targets, read by tunnel from `moxi.tunnel`.

Both name the door's one loopback port, and tunnel refuses a second target on a port, so
a person turns on one reach: `tracker/door` on their private network, or
`tracker/door-public` at an address on the internet.
"""

DOOR = {"reach": "own-devices", "port_setting": "door.port",
        "doc": "the door for your phone's reports, on your private network"}
DOOR_PUBLIC = {"reach": "public", "port_setting": "door.port",
               "doc": "the door for your phone's reports, at an address on the internet"}
