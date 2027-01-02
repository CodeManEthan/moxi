"""The announcement of Moxi's memory module, which moxi.modules reads.

memory keeps a stemmed keyword index of every harness's session transcripts, read where
each harness keeps them. Its verb is `moxi memory` and its library is
`moxi_memory.api`. Through turns it gives every session one start line, a list of its
agent's last sessions with the line sessions keeps for each (or, with no name, its
project's), and a short reminder at each prompt, and starts its ingest child as sessions
run. comms, the launcher, notes and repo are optional links.
"""

# The announcement's version. It speaks schema 6, which adds the `ingest` timer's words for
# a person (`title` and `purpose` in `TIMERS`).
ANNOUNCES = 6
INTERFACES = frozenset({2, 3, 4, 5, 6})
API = "moxi_memory.api"
#: What `moxi memory` runs, in process, as `main(argv, prog="moxi memory")`.
CLI = "moxi_memory.cli:main"
SUMMARY = ("Search past sessions: a stemmed keyword index of every harness's transcripts, "
           "read where the harness keeps them")
SHORT_SUMMARY = "searches your past sessions"
OPTIONAL = {
    "comms": "Each agent's own recent sessions at its start: each session's comms "
             "identity, so the start lists show an agent its own recent sessions and "
             "name the agent behind each project session, and moxi memory list knows "
             "whose sessions to list.",
    "launcher": "Chat recall: the child preset memory ships runs through the launcher "
                "from the recall tool. A child preset of your own can use memory's recall "
                "brief. Without the launcher no recall child runs; search still works. "
                "It also gives each session's launch kind, so "
                "scratch and fork launches stay out of default search and out of the "
                "start lists, and where each fork began, so an export holds a fork's own "
                "turns; without it an export leaves every fork out.",
    "connector": "Searching your past sessions in the Claude apps: search_memory and "
                 "recall, through the connector's MCP host, each hit redacted for a chat. "
                 "The recall tool also needs the launcher, which runs its chat-recall "
                 "child.",
    "notes": "Your notes beside past sessions in a recall: the session's notes "
             "directory, or the notes root.",
    "projects": "A project's own sessions in the Claude apps: the project a chat's "
                "identifier names, so the connector's Recent sessions section lists that "
                "project's sessions beside the chat's own.",
    "repo": "Committing and pushing a project's memory export: the commit and push of "
            "moxi memory export go through repo's committer. A memory snapshot clones "
            "the repos it freezes through repo's git interface. "
            "Without it the export writes its files for you to commit, and a snapshot "
            "freezes no repo.",
    "secrets": "Redacting personal data by name: secrets' personal-data set. secrets is "
               "already one of memory's "
               "dependencies and the connector extra brings the set's validators, so "
               "search_memory redacts with every chat set without this extra.",
}
GATED = {}
#: Each variable of memory's prefix it reads outside moxi.paths and moxi.config, and why.
INTERNAL_ENV = {
    "MOXI_MEMORY_SNAPSHOT": "launch stamp: the run folder of the memory snapshot seat the "
                            "session runs in, whose protected paths the snapshot-read "
                            "guard reads",
    "MOXI_MEMORY_SNAPSHOT_SANDBOXED": "launch stamp: 1 in a seat whose shell commands run in "
                                      "the OS sandbox, where every memory command probes "
                                      "the sandbox before it runs",
}
#: The variables a launch stamps per session, which a launcher scrubs before every
#: launch so no session inherits another's seat.
SESSION_ENV = {
    "MOXI_MEMORY_SNAPSHOT": "the run folder of the memory snapshot seat the session runs in",
    "MOXI_MEMORY_SNAPSHOT_SANDBOXED": "1 when that seat's shell commands run in the OS "
                                      "sandbox",
}
#: The config schema; every key is read at its use.
SETTINGS = "settings.toml"
#: The module's whole loader over a config text: the schema, then the rules it can't say.
CONFIG_CHECK = "moxi_memory.settings:check_text"
#: Says which harness roots hold how many sessions and that nothing outlives a harness's
#: own cleanup, asks a person who typed a first install whether to turn Claude Code's auto
#: memory off, and starts the first read in the background.
SETUP = "moxi_memory.setup:setup"
#: memory's own lines in the list an install ends with: whether it reads the sessions from
#: before it was set up, and Claude Code's auto memory, which is the person's own. It only
#: reads, and opens neither the index nor a transcript. A core that doesn't know `CHOICES`
#: ignores it.
CHOICES = "moxi_memory.setup:own_lines"
#: Leaves Claude Code's settings as they are, and says so.
TEARDOWN = "moxi_memory.setup:teardown"
DOCTOR = "moxi_memory.doctor:rows"
#: The timer the core writes once its switch is on: a catch-up walk outside agent
#: sessions, for a machine where sessions end rarely or Codex runs outside turns. An
#: install leaves its switch off without asking, and the list it ends with names the
#: switch by its setting's `label`.
TIMERS = {"ingest": {"command": "moxi-memory-ingest", "args": ["--walk"], "every": "1h",
                     "switch": "ingest.timer.enabled",
                     "title": "Memory catch-up read",
                     "purpose": "Reads the session transcripts that changed since the last "
                                "walk into memory's index, so they can be searched.",
                     "doc": "read the transcripts that changed since the last walk "
                            "(sessions that run no hooks, such as Claude Desktop's Cowork "
                            "sessions, are searched only after a walk)"}}
#: The session table, which holds each session's identity and launch kind and can't be
#: rebuilt from the transcripts; the index folder, which holds the index generations,
#: their locks and the pointer, and is rebuilt with `moxi memory reindex`; and the
#: recall folder: the chat recall's state and locks, and the log earlier recalls wrote,
#: which keeps their forks' transcripts out of the index. The folder keeps the name
#: earlier versions gave it, `subconscious`, so nothing in it moves. The snapshots folder
#: holds each memory snapshot (`moxi memory snapshot add`): a frozen copy of the index,
#: the session table, a list of the transcript files and the notes as they stood at a
#: moment, which can't be cut again once its sources are gone.
STORES = {
    "sessions": {"root": "state", "path": "state.db", "kind": "sqlite", "private": True,
                 "retention": "keep", "rebuildable": False, "lazy": True},
    "index": {"root": "cache", "path": "index", "kind": "dir", "private": True,
              "retention": "keep", "rebuildable": True, "lazy": True},
    "recall": {"root": "state", "path": "subconscious", "kind": "dir", "private": True,
               "retention": "keep", "rebuildable": False, "lazy": True},
    "snapshots": {"root": "data", "path": "snapshots", "kind": "dir", "private": True,
                  "retention": "keep", "rebuildable": False, "lazy": True},
}
SEGMENT = None
