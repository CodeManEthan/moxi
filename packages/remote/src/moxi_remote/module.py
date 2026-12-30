"""The announcement of Moxi's remote module, which moxi.modules reads.

remote runs commands on machines from machines' record. Its far scripts make, mark and
remove one work directory per run, and `moxi remote sweep` removes stale marked ones. The
far machine needs only its native shell and tar. machines can ask remote's API for
instructions on running a check on a test machine.
"""

#: 6: the hourly timer carries its words for a person, `title` and `purpose`.
ANNOUNCES = 6
INTERFACES = frozenset({1})
API = "moxi_remote.api"
CLI = "moxi_remote.cli:main"
SUMMARY = ("Run commands on recorded machines, with work directories that clean up even "
           "when the sender stops")
SHORT_SUMMARY = "runs commands on your recorded machines"
OPTIONAL = {}
GATED = {}
INTERNAL_ENV = {}
SETTINGS = "settings.toml"
CONFIG_CHECK = "moxi_remote.settings:check_text"
#: The hourly sweep the core writes once its switch is on. It runs here and reaches each
#: far machine over ssh; nothing is installed on the far machines.
TIMERS = {"sweep": {"command": "moxi-remote-sweep", "args": [], "every": "1h",
                    "switch": "sweep.enabled",
                    "doc": "remove stale marked work directories on recorded machines",
                    "title": "Remote work folder sweep",
                    "purpose": "Removes the work folders that runs left behind on your "
                               "recorded machines, once they are stale."}}
SETUP = None
#: The timer switch, its last pass and any machine that pass could not sweep.
DOCTOR = "moxi_remote.doctor:rows"
#: The last timed sweep. The next pass replaces it, so it can be rebuilt.
STORES = {
    "sweep": {
        "root": "state",
        "path": "sweep.json",
        "kind": "file",
        "private": True,
        "retention": "keep",
        "rebuildable": True,
        "lazy": True,
    },
}
SEGMENT = None
