"""The announcement of Moxi's directories module, which moxi.modules reads.

A directory kind is a set of folders, one per project, under the kind's root: media is
the first, and a user adds more with settings alone. The kinds are a table of their own,
`kinds.toml`, which `moxi config directories` shows and changes as `kinds.<kind>.<setting>`.
"""

INTERFACES = frozenset()
API = None
CLI = None
SUMMARY = ("Named directory kinds for every project, such as media: found for each "
           "session, named in its start context and backed up by a command you set.")
OPTIONAL = {
    "projects": "A project's root anchors each kind's folder for every session inside "
                "it, whichever subfolder or worktree it starts in.",
    "notes": "A kind's root is refused when it nests with notes' root, so no file falls "
             "under two backups.",
}
GATED = {}
INTERNAL_ENV = {}
#: The config schema: the two backup switches. Every key is read at its use.
SETTINGS = "settings.toml"
#: The kinds, in a file of their own; `moxi config` shows and changes their rows.
CONFIG_TABLES = {"kinds": "moxi_directories.kinds:TABLE"}
#: The timer the core writes (systemd, launchd or the Task Scheduler) once its switch is
#: on: a backup pass for each kind that wants one, outside agent sessions, unsettled.
TIMERS = {"backup": {"command": "moxi-directories-backup", "args": [], "every": "15m",
                     "switch": "backup.timer",
                     "doc": "back up each directory kind's root outside agent sessions"}}
SETUP = None
SEGMENT = None
