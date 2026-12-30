"""The announcement Moxi reads for Tracker."""

CLI = "moxi_tracker.cli:main"
CONFIG_FENCE = "moxi_tracker.settings:person_only"
#: The door runs behind its switch. Its socket unit holds the port during restarts.
DAEMONS = {"door": {"command": "moxi-tracker-door",
                    "doc": "the door that takes in reports from your phone",
                    "socket": {"addresses": ["127.0.0.1"],
                               "setting": "door.port", "start": "login"},
                    "switch": "door.enabled"}}
DOCTOR = "moxi_tracker.doctor:rows"
INTERNAL_ENV = {
    "MOXI_COMMS_NAME": "comms stamp: the agent identity carried by a launch",
    "MOXI_LAUNCHER_QUEUE_RUN": "launcher stamp: the queue run that started the shell",
    "MOXI_LAUNCHER_REQUEST": "launcher stamp: the request that names the launch",
    "MOXI_TRACKER_ACCESS": "launcher stamp: whether this launch may use the tracker",
}
OPTIONAL = {
    "comms": "Tells an agent once, on its ask with moxi tracker notify add, when you leave "
             "or arrive at a place, start driving or wake up. Without comms, notify "
             "says so and does nothing.",
    "launcher": "Names the launch that added a report and carries requests for your "
                "approval to remove reports, places and stored addresses and to change keys. "
                "Without launcher, reports use "
                "the agent identity stamp or launch request, and you remove them from "
                "your own terminal.",
    "tunnel": "Gives the door an address your phone can reach away from home, on your "
              "private network or on the internet.",
    "turns": "Gives a launch switched on for the tracker one line at its start that says "
             "where to read your place and whether you are asleep or driving.",
}
#: The send-only name an ask's telling goes under, through comms' teller.
RESERVED_NAMES = ["tracker"]
SESSION_ENV = {
    "MOXI_TRACKER_ACCESS": "launcher stamp: whether this launch may use the tracker",
}
SETTINGS = "settings.toml"
#: Run at every install, upgrade and `--setup-only`: the first install in a home puts
#: tracker at the end of a turns start list the person set.
SETUP = "moxi_tracker.setup:setup"
#: The marker that the first install's start-list step has run in this home: nothing
#: else holds what it says, so it is kept and can't be rebuilt.
#: The timer the core writes once its switch is on: one pass that ends and tells asks.
TIMERS = {"notify": {"command": "moxi-tracker-notify", "args": [], "every": "5m",
                     "switch": "notify.enabled",
                     "doc": "end the asks whose change came or whose hours ran out, "
                            "and tell each agent once"}}
STORES = {
    "reports": {"root": "data", "path": "reports.db", "kind": "sqlite", "private": True,
                "retention": "keep", "rebuildable": False, "lazy": True},
    "start-list": {"root": "state", "path": "start-list.json", "kind": "file",
                   "private": False, "retention": "keep", "rebuildable": False,
                   "lazy": True},
}
SUMMARY = "A private store on your computer for phone reports about your place, driving and sleep"
