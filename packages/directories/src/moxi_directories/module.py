"""The announcement of Moxi's directories module, which moxi.modules reads.

A directory kind is a set of folders, one per project, under the kind's root: media is
the first, and a user adds more with settings alone. The kinds are a table of their own,
`kinds.toml`, which `moxi config directories` shows and changes as `kinds.<kind>.<setting>`.

It offers interface 1, the API in `moxi_directories.api`: the kinds' settings and each
session's folder of them. Interface 2 adds `find_item`. Its verb is `moxi directories`.
"""

#: The announcement schema directories speaks: 6 adds the backup timer's words for a
#: person (`title` and `purpose` in `TIMERS`).
ANNOUNCES = 6
INTERFACES = frozenset({1, 2})
API = "moxi_directories.api"
#: What `moxi directories` runs, in process, as `main(argv, prog="moxi directories")`.
CLI = "moxi_directories.cli:main"
SUMMARY = ("Named directory kinds for every project, such as media: found for each "
           "session, named in its start context and backed up by a command you set.")
SHORT_SUMMARY = "named folders for every project, such as media"
OPTIONAL = {
    "projects": "A project's root anchors each kind's folder, project rows can store "
                "their own folder per directory kind (filled at add), and removing a "
                "project refuses while a kind's folder that would move holds files.",
    "notes": "A kind's root is refused when it nests with notes' root, so no file falls "
             "under two backups.",
}
GATED = {}
INTERNAL_ENV = {}
#: The config schema: the backup switches and the archive waits. Every key is read at its use.
SETTINGS = "settings.toml"
#: The kinds, in a file of their own; `moxi config` shows and changes their rows.
CONFIG_TABLES = {"kinds": "moxi_directories.kinds:TABLE"}
#: The timer the core writes (systemd, launchd or the Task Scheduler) once its switch is
#: on: a backup pass for each kind that wants one, outside agent sessions, unsettled.
TIMERS = {"backup": {"command": "moxi-directories-backup", "args": [], "every": "15m",
                     "switch": "backup.timer",
                     "doc": "back up each directory kind's root outside agent sessions",
                     "title": "Directory backups",
                     "purpose": "Backs up each directory kind's root with the command you "
                                "set, outside agent sessions, and measures each root for "
                                "its size cap."}}
SETUP = None
#: The doctor rows: the kinds file, and each kind's root, backup, folders outside the
#: root, size and export, and the backup timer.
DOCTOR = "moxi_directories.doctor:rows"
SEGMENT = None
