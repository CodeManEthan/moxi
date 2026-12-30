"""The announcement of Moxi's machines module, which moxi.modules reads.

machines keeps the user's record of their machines: each one's name, how Moxi reaches it
from here (over ssh, or not at all), how Moxi runs there, its system, its shell and path
form, and its roles. Its verb is `moxi machines` and its library is
`moxi_machines.api`. With turns installed, every session's start reads one line naming
the machines. With remote installed, the start text gives its command for running checks.
The watch timer, behind `watch.enabled`, asks the machines holding a watched
role whether they answer and, with comms installed, tells the queue owner of a drop and a
return. Its doctor rows (`DOCTOR`) read the
record and turns' start plan, and reach no machine.
"""

#: The announcement schema machines speaks: 6 adds the watch timer's words for a person
#: (`title` and `purpose` in `TIMERS`).
ANNOUNCES = 6
INTERFACES = frozenset({1, 2})
API = "moxi_machines.api"
#: What `moxi machines` runs, in process, as `main(argv, prog="moxi machines")`.
CLI = "moxi_machines.cli:main"
SUMMARY = ("A record of your machines: how to reach each over ssh, its system and what it "
           "is for, checked over ssh and shown to every session at its start")
SHORT_SUMMARY = "your machines and how to reach each over ssh"
OPTIONAL = {
    "comms": "The watch tells the queue owner when a watched machine stops answering, and "
             "when it answers again, under machines' reserved name; without comms the "
             "watch keeps its record and prints what it would tell.",
    "remote": "Instructions for running a check with moxi remote run in the start text "
              "for test machines.",
    "turns": "Text at every session's start naming your machines and how to run checks "
             "on them, counted by turns' start count before a "
             "launch, and the doctor's row saying whether machines is on turns' start "
             "list.",
}
GATED = {}
#: The send-only name the watch tells under, through comms' teller.
RESERVED_NAMES = ["machines"]
#: The timer the core writes once its switch is on: one pass of the watch.
TIMERS = {"watch": {"command": "moxi-machines-watch", "args": [], "every": "5m",
                    "switch": "watch.enabled",
                    "doc": "tell the queue owner when a watched machine stops answering",
                    "title": "Machine watch",
                    "purpose": "Asks the machines with a watched role whether they "
                               "answer, and with comms installed tells the queue owner "
                               "when one stops answering and when it answers again."}}
#: The config schema: the `machines` table, read at each use.
SETTINGS = "settings.toml"
#: The module's whole loader over a config text: the schema, then each machine's table.
CONFIG_CHECK = "moxi_machines.settings:check_text"
#: Run at every install, upgrade and `--setup-only`: the first install in a home puts
#: machines on a turns start list the user set, which sets the start line's place.
SETUP = "moxi_machines.setup:setup"
#: `moxi doctor machines`' rows: the record, the ssh client here, and whether turns'
#: start plan skips machines. None of them reaches a machine.
DOCTOR = "moxi_machines.doctor:rows"
#: The marker that the first install's start-list step has run in this home: nothing
#: else holds what it says, so it is kept and can't be rebuilt. The watch's record of
#: each watched machine's answers: a lost one only starts the counts again.
STORES = {
    "start-list": {"root": "state", "path": "start-list.json", "kind": "file",
                   "private": False, "retention": "keep", "rebuildable": False,
                   "lazy": True},
    "watch": {"root": "state", "path": "watch.json", "kind": "file", "private": True,
              "retention": "keep", "rebuildable": True, "lazy": True},
}
SEGMENT = None
