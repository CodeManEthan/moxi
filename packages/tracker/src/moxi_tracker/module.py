"""The announcement Moxi reads for Tracker."""

CLI = "moxi_tracker.cli:main"
CONFIG_FENCE = "moxi_tracker.settings:person_only"
#: The door, behind its switch: it runs only while `door.enabled` is on.
DAEMONS = {"door": {"command": "moxi-tracker-door",
                    "doc": "the door that takes in reports from your phone",
                    "switch": "door.enabled"}}
DOCTOR = "moxi_tracker.doctor:rows"
INTERNAL_ENV = {
    "MOXI_COMMS_NAME": "comms stamp: the agent identity carried by a launch",
    "MOXI_LAUNCHER_QUEUE_RUN": "launcher stamp: the queue run that started the shell",
    "MOXI_LAUNCHER_REQUEST": "launcher stamp: the request that names the launch",
    "MOXI_TRACKER_ACCESS": "launcher stamp: whether this launch may use the tracker",
}
OPTIONAL = {
    "launcher": "Names the launch that added a report and carries requests for your "
                "approval to remove reports and places and to change keys. Without launcher, reports use "
                "the agent identity stamp or launch request, and you remove them from "
                "your own terminal.",
    "tunnel": "Gives the door an address your phone can reach away from home, on your "
              "private network or on the internet.",
}
SESSION_ENV = {
    "MOXI_TRACKER_ACCESS": "launcher stamp: whether this launch may use the tracker",
}
SETTINGS = "settings.toml"
STORES = {
    "reports": {"root": "data", "path": "reports.db", "kind": "sqlite", "private": True,
                "retention": "keep", "rebuildable": False, "lazy": True},
}
SUMMARY = "A private store on your computer for phone reports about your place, driving and sleep"
