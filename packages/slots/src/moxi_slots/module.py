"""The announcement of Moxi's slots module, which moxi.modules reads.

Standard library only, and imports nothing of slots: it loads on every system.
"""

#: Schema 4: the server's daemon names its slice. Schema 6: its words for a person
#: (`title`, `purpose` and `needed_by` in `DAEMONS`).
ANNOUNCES = 6
#: Interface 2 adds `capture`, a run pane's visible rows as plain text.
INTERFACES = frozenset({
    1,
    2,
})
#: The module other code calls.
API = "moxi_slots.api"
#: What `moxi slots` runs, in process, as `main(argv, prog="moxi slots")`.
CLI = "moxi_slots.cli:main"
SUMMARY = "Numbered persistent terminal workspaces for launching sessions."
SHORT_SUMMARY = "numbered terminals to launch sessions into"
OPTIONAL = {}
GATED = {}
INTERNAL_ENV = {}
SETTINGS = "settings.toml"
#: Records the platform multiplexer's absolute path and writes any generated server config.
SETUP = "moxi_slots.setup:setup"
#: Refuses an uninstall while any slot is occupied or not idle, or a job runs: stopping
#: the server ends every session in every slot and every job.
TEARDOWN = "moxi_slots.setup:teardown"
SEGMENT = None
#: The multiplexer server, in the foreground under the supervisor. Stopping it ends every
#: session in every slot, so an install or upgrade rewrites its unit but never restarts
#: a running one. It runs in Moxi's sessions slice (systemd only), where tmux puts each
#: pane it makes, so a pane with a command of its own is counted as Moxi's.
DAEMONS = {"server": {"command": "moxi-slots-server", "args": [], "stop": "group",
                      "doc": "the multiplexer server that holds the slots",
                      "title": "Slots server",
                      "purpose": "Keeps the numbered terminals that sessions are launched "
                                 "into, and every session running in them.",
                      "needed_by": "Every session in a slot ends when it stops, and the slots "
                                   "stay empty until it runs again.",
                      "platforms": ["linux", "darwin", "win32"], "upgrade": "keep",
                      "slice": "moxi-sessions.slice"}}
HEALTH = {"server": "moxi_slots.health:check"}
DOCTOR = "moxi_slots.doctor:rows"
#: The registry holds only what tmux can't know; the launch files hold a launch's
#: environment until the trampoline takes it; the mismatched screen regions are kept to be
#: read and added as fixtures (slots itself keeps the last 20: a retention here is a size
#: or an age); a server started on demand logs to server.log; the pane-died hook logs a
#: run end it could not write to hooks.log.
STORES = {"registry": {"root": "state", "path": "slots.json", "kind": "file",
                       "private": True, "retention": "keep", "rebuildable": False,
                       "lazy": True},
          "mismatches": {"root": "state", "path": "mismatches", "kind": "dir",
                         "private": True, "retention": "keep", "rebuildable": True,
                         "lazy": True},
          "launch": {"root": "runtime", "path": "launch", "kind": "dir", "private": True,
                     "retention": "keep", "rebuildable": True, "lazy": True},
          "server-log": {"root": "state", "path": "server.log", "kind": "file",
                         "private": True, "retention": "10M", "rebuildable": True,
                         "lazy": True},
          "hooks-log": {"root": "state", "path": "hooks.log", "kind": "file",
                        "private": True, "retention": "1M", "rebuildable": True,
                        "lazy": True}}
#: The server's idle CPU, as a share of one core.
BUDGETS = {"idle_cpu": 0.03}
