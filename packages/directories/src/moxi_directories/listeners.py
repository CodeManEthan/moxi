"""directories' registration with turns for session events (the `moxi.turns.listeners`
group).

Standard library only, and it imports nothing else of directories: turns' endpoint reads
this module when it starts, and imports each row's function in its own thread at the
function's first ask.

`start` answers each session start, resume, clear and compaction with one line per
directory kind that names a folder for the session, such as "Media directory: <path>
(...)". It reaches a session only while `directories` is on turns' `start.order`.
`fire` starts a backup pass, detached, for each kind with a backup command or a size cap
when a main-loop turn ends and when the session's endpoint is ending.
"""

LISTENERS = (
    (("start",), "moxi_directories.listener:start"),
    (("turn", "gone"), "moxi_directories.backup:fire"),
)

__all__ = ["LISTENERS"]
