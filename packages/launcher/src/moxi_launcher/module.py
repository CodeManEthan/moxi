"""The announcement of Moxi's launcher module, which moxi.modules reads.

Standard library only, and imports nothing of the launcher. The launcher is a library
with a command: `moxi launcher <verb>` runs `cli.main` in its own process, with no
service and no socket of its own. Its components and their routes are served by
loopback's page server, which the browser UI shell starts and loopback stops when idle. Every other Moxi module it works with
is an optional link, asked through `moxi.modules.load` where the feature needs it.
"""

#: The API module: `launch`, `check` and `preview`. Interface 1 is `launch_kind` and
#: `launch_kinds`: the launch kind (`fork`, `scratch`, `seat`, `project` or `one-off`) of a
#: session the launcher started, read from the launch log by session id. Interface 2 adds
#: `running`: the launches running now, read from the launch log and the process table.
#: Interface 3 adds `fork`, a new session from a copy of another's conversation, with the
#: caller's own `SESSION_ENV` stamps set on it; `exit_session`, which exits a quiet
#: launched session; and `slots_here`, whether slots run on this machine.
#: Interface 4 adds a launch request's `stamps`, under the same rule as a fork's;
#: `turn_result_path`, where its adapter records answers until the first turn error;
#: and two reads that start nothing, `child_env` (the environment a launch's harness would
#: get) and `settable_rows` (every row a request may type or leave out). Interface 5 adds
#: fresh-request reuse and the headless fork fields; `launch_child`, a child preset
#: launched for a caller with its invocation minted; `wait_report`, that child's
#: checked report read through turns; `alive`, whether a session still runs, read
#: from the launch log and the process table (None for a session no launch holds); and
#: `usage_state_home`, the usage store last observed by a queue tick.
#: Interface 6 adds `fork_points`: each fork's parent session id and when its first
#: launch was written, a resumed fork followed back to the launch that made it.
#: Interface 7 adds `stage_jobs`: every queue job still open or ended after a time, with
#: the round step it records.
#: Interface 8 adds a queued command run's wait: `QUEUE_RUN_ENV`, the stamp naming the
#: run, and `leave_count`, `rejoin_count` and `end_count_wait`, by which a process of
#: that run tells the queue it waits outside the command count, can start its work, and
#: its wait ended, each answered with a `CountAnswer`.
#: Interface 9 adds `own_sessions`: every session id of the launch a process runs in, read
#: from the launch log by its request stamp, and of every run of its queued job.
#: Interface 10 adds `seat_name`: whether a comms name is a seat's (None when no seat
#: takes it, else a `SeatName` with the seats, and `same`, `other`, `unlaunched` or
#: `unknown` for the launch a request id names, with the name it took); it raises `Busy`,
#: `moxi.store.StoreTooNew` or `moxi.config.ConfigError` when it can't read.
#: Interface 11 adds a module's request for one act of the user's (`approvals`):
#: `ask_approval`, which sends the module's words by the allow list's door, else answers
#: `no-door`; `read_approval`, its state and answer; `use_approval`, a yes used once, for
#: that module and digest and in time; and `free_approval`, a use given back. Each
#: returns an `Approval`, and none reads `allow.enabled`.
#: Interface 12 holds a module's request to who may answer it (the person test at the
#: terminal, comms' person mark on the user's own lane, the person's quoted words from any
#: other door, a typed yes found sent after the request), and adds `typed_yes`,
#: `Approval.replies` and `Approval.door`, `end_approval`, and `words_limit`.
#: Interface 13 adds `queue_notices`: every queue notice written after a time, with its
#: job's round step, who it needs (a lead, the queue's tender or nothing) and its told
#: state, filtered by `needs` when asked.
#: Interface 14 adds a request no agent asks (`ask_approval(no_agent=True)`): it goes with
#: the module's words alone under the launcher's send-only name, marked as taking replies,
#: to the chat or the operator's lane, and nobody is told of its answer; an open request is
#: found by module and digest whoever asks, and the agent that asks later becomes its
#: asker; `Approval.asker` and `Approval.later`.
#: Interface 15 adds `seat_handoff`, a seat's newest handoff file and when it was
#: written, and `start_skipped`, whether a session's start shows its seat no lines of its
#: own (a headless launch, a fork, a session started inside a launch).
#: Interface 16 adds two fields to each `stage_jobs` row: the job's `reason`, and
#: `requeues`, how many times the queue re-queued it for a reason not its work's fault.
#: Interface 17 adds two more: `requeued`, whether the job waits because the queue
#: re-queued it, for any cause, and `requeue_at`, the earliest time it may run again.
#: Interface 18 adds `saved_asking`: what a harness's own settings files hold about asking
#: (its values, its permission rules, and each file read or not), a project's files too,
#: as a `SavedReading` of `SavedValue` and `SavedRule`.
#: Interface 19 adds three more fields to each `stage_jobs` row: `run_ids`, the request
#: ids of the job's agent runs, and `brief_round` and `brief_stage`, the round and stage
#: of rounds' fixed line in the brief of a job with no round step.
INTERFACES = frozenset({1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18,
                        19})
API = "moxi_launcher.api"
#: What `moxi launcher` runs, in process, as `main(argv, prog="moxi launcher")`.
CLI = "moxi_launcher.cli:main"
SUMMARY = ("Launch Claude Code, Codex and other harnesses' sessions from presets over a "
           "per-harness flag catalog, in this terminal, headless, in a slot or through "
           "turns' ACP host, and log every launch.")
SHORT_SUMMARY = "launches sessions from presets"
OPTIONAL = {
    "turns": "Readiness and the first turn: the brief or handoff is delivered as the "
             "session's first turn once it is ready, Codex session ids are learned, a Codex "
             "seat gets its identity block in start context and its instructions as the "
             "thread's developer instructions, and a seat's waiting handoff is "
             "pointed to at its start, the line a handoff holds about its session is "
             "kept at a turn's end, and preview counts what a launch's agent reads at its "
             "start. Without it the brief is the harness's opening prompt.",
    "comms": "Identities and notices: a launch may take a comms name, a scope, directors and the "
             "with: posture, a headless one too where comms' wrapper takes it, with its "
             "headless_exit rule, and the launcher's console name is reserved; stuck-session "
             "and failed-relaunch notices go to agents and the operator through comms. "
             "Without it every launch is a plain harness launch and those notices are only "
             "recorded.",
    "slots": "Slots: a launch may start in a numbered slot (--target slot, "
             "--slot), and the startup screens it is set to answer are answered there. "
             "Without it a launch starts in this terminal or headless.",
    "projects": "Project keys: a preset, a seat's home or --project may name a project "
                "instead of a path, a launch records the key of the project its directory "
                "is in, and presets --project lists a project's agents beside their seats. "
                "The run queue shares each lane's places between the projects of its "
                "jobs' folders, and New agent can make an agent its own folder. Without "
                "it a launch's place is a path or scratch, and every queued job outside a "
                "round counts in one group.",
    "ui": "Home in the browser UI shell: launch from presets over the catalog, follow "
          "the launch log and resume past sessions there, and watch each launched "
          "session's state. Without it the launcher is its command only.",
    "notes": "Handoffs in notes: a launch's handoff folder is the one notes keeps for its "
             "directory (or its notes_dir), where the handoff pointer looks and a "
             "relaunch's handoff must be; a launch with no notes directory has no "
             "handoff folder. Without it the launcher keeps its own folder.",
    "memory": "Memory snapshot seats: the memory_snapshot row runs a launch on a memory "
              "snapshot, its memory, sessions and notes reading what stood before the "
              "snapshot's moment, in its own clone of the repo, and every launch from "
              "inside such a seat runs on the same snapshot. Without it, or with a memory "
              "that doesn't publish the seat calls, the row isn't offered.",
    "cache": "Prompt cache timing: keep_warm nudges a waiting session before its cache "
             "expires, as Keep warm on a running session's row does from the press on, "
             "and recycle_on_expiry clears an idle session once it has, or compacts it "
             "shortly before, once per idle stretch, while its cache is still warm. "
             "Without it those rows and Keep warm aren't offered.",
    "usage": "Context warnings and queue observations: warn_at sets the mark where usage "
             "warns the session and stop_at holds a self-relaunching session to wrap up; "
             "a queued Claude or build run gets a 1x notice and its harness's queue stop; "
             "a queue rotation entry may select a usage account and bracket its runs in "
             "usage's passive job log; the watch tells a launch's directors, with "
             "watch.enabled on or off, when its session runs on a model usage can't "
             "price. Without usage those context rows aren't offered, queued runs run "
             "unmarked with the gap shown, accountless queue entries still launch without "
             "observations, and nobody is told of an unknown model.",
    "sessions": "The latest thing said in each running session, on Home's Sessions row, and "
                "the line a handoff holds about its session, kept as that session's "
                "description. Without it a row shows when it was launched, and no line is "
                "kept.",
    "cloud": "The Cloud choice on Home's launch box: a Claude Code session started on "
             "claude.ai from a link, through cloud's start. Without it the box offers no "
             "Cloud choice.",
    "connector": "The work section of the connector's startup tool: a new chat in the "
                 "Claude apps is told which agent sessions run now, in which projects, "
                 "each line through secrets' chat redaction; it brings the secrets "
                 "extra with it, and while secrets can't redact the section is off.",
    "secrets": "Chat redaction with its personal-data set, for the connector's startup "
               "work section and a stuck session's pane evidence. Without it that section "
               "is off and no pane text is kept.",
    "fleet": "The fleet lead: the lead_fleet row stamps the variable that makes a launch "
             "the fleet lead, whose start text gives its role, its task paths and the "
             "Moxi modules installed. A fork drops it. Without it the row isn't offered.",
    "rounds": "Round leads for the cold-lead alert, the memory gate's check peaks, and "
              "round jobs and steps: the watch reads the open rounds' leads and tells one whose "
              "launched session went cold with work out, the queue's memory gate counts a "
              "running check's scopes up to the peak the check line expects of it, and a "
              "marked job gets its confirmed round folder as a usage stop root, while a "
              "launch or queued job for a round's step (--round, --step, --stage) runs "
              "in the step's folder on its tier's model, and a stage's check due after "
              "its build job ends is queued, and the queue walks each job at the urgency "
              "level of its build, a job with no build at its queue add --level. Without "
              "it no round stop root is stamped, the "
              "watch tells no lead, the "
              "gate counts each check's scopes up to their own bounds, --round is "
              "refused, no check follows a build, jobs walk without levels and --level "
              "is refused.",
    "machines": "Other machines: run, show, log and signins take --machine NAME, a launch "
                "handed to the launcher on that recorded machine over ssh, and log "
                "--all-machines lists every machine's launches together. Without it "
                "--machine and --all-machines are refused.",
}
GATED = {}
#: Each Moxi variable the launcher reads outside moxi.paths and moxi.config, and why: the
#: two stamps it sets on the sessions it starts, comms' identity stamp, and the two test
#: seams that let tests stand a module in for turns' and slots' APIs.
INTERNAL_ENV = {
    "MOXI_COMMS_NAME": "comms stamp: the session's comms name, the handoff key of a "
                       "session the launcher did not start",
    "MOXI_LAUNCHER_REQUEST": "launcher stamp: the request id of the launch that started "
                             "this session, read where a session finds its own launch; "
                             "cache's timer asks without it",
    "MOXI_LAUNCHER_QUEUE_JOB": "launcher stamp: the queued job a headless queue run "
                               "belongs to, read by the queue-foreground guard",
    "MOXI_LAUNCHER_RELAUNCH": "launcher stamp: the session is a relaunch, whose handoff "
                              "comes in its first turn",
    "MOXI_LAUNCHER_SCRATCH": "launcher stamp: the absolute path of the launch's own "
                             "scratch folder, for its probes, logs and test output",
    "MOXI_LAUNCHER_WRITING_SKILL": "launcher stamp: the skill and drafts folders for "
                                   "a launch with writing_skill",
    "MOXI_LAUNCHER_KEEP_WARM": "launcher stamp: the launch keeps its session warm; "
                               "cache's timer asks without it, by the launch log, and "
                               "only a user's own subscription may filter by it",
    "MOXI_LAUNCHER_RECYCLE_ON_EXPIRY": "launcher stamp: the launch clears its session "
                                       "once its cache expires, or compacts it shortly "
                                       "before; cache's timer asks without it, by the "
                                       "launch log",
    "MOXI_LAUNCHER_TURNS": "test seam: the import name of a module that stands in for "
                           "turns' API in the first-turn sender",
    "MOXI_LAUNCHER_SLOTS": "test seam: the import name of a module that stands in for "
                           "slots' API in the slot target",
}
SETTINGS = "settings.toml"
#: Holds the relaunch environment lists away from usage's store, and each
#: `declare.names` pattern to the shape `declare` reads.
CONFIG_CHECK = "moxi_launcher.settings:check"
#: The launch defaults, `[defaults]` of the user's `presets.toml`, which `moxi config
#: launcher` shows and sets as `defaults.<row>` through this hook.
CONFIG_TABLES = {"defaults": "moxi_launcher.defaults:TABLE"}
#: The install choices for answering startup screens in slot launches. Each needs slots.
#: Install records their current values with slots present and lists them at the end.
QUESTIONS = {
    "startup.trust_dialog": "answering Claude Code's folder-trust screen in a slot launch "
                            "(mark the launch folder's git root trusted in Claude Code's "
                            "~/.claude.json first, and answer the screen if it still "
                            "shows; Claude Code keeps that trust for later sessions there)",
    "startup.dev_channels_dialog": "answering Claude Code's development-channels screen in "
                                   "a slot launch, when it shows",
    "startup.bypass_warning": "answering Claude Code's bypass-permissions warning in a slot "
                              "launch (press 'Yes, I accept' when the per-launch key didn't "
                              "keep it away; Claude Code then writes "
                              "skipDangerousModePermissionPrompt: true into "
                              "~/.claude/settings.json, which turns the warning off for "
                              "every later bypass session on this machine)",
}
SETUP = None
SEGMENT = None
#: The launcher's page server: the routes its components read and the scripts they load,
#: served by loopback once the UI shell asks for them. Only that server and loopback's
#: export import it.
PAGE = "moxi_launcher.page:PAGE"
#: What the launcher offers the browser UI shell, with no panel of its own: the piece for
#: Home's main spot that starts a session, the desk's Agents section, the desk's tool boxes
#: with the sessions running now and the queued jobs (whose `tools` section puts Home in its
#: desk layout), the phone's Sessions row, the launch log in the desk's last section, the
#: run queue, the Queue row, a block for the Modules page, under the launcher's Components,
#: with each launched session's state, one session's state that any host may place, its
#: facts for the Projects page, and two components that give Home facts by session.
#: Home ranks the facts by `order`, with `session-titles` (25), then the name typed
#: in the harness from sessions (30), then `launch-names` (50). Each script is a file
#: the web build writes into the page server's assets.
COMPONENTS = {
    "prompt": {"script": "prompt.js", "title": "Launch", "contract": 1, "place": "block",
               "home": True, "home_as": "main", "order": 10,
               "doc": "Start a session: what it should do, where and with which model"},
    "agents": {"script": "agents.js", "title": "Agents", "contract": 1, "place": "block",
               "home": True, "home_as": "agents", "about": "session", "order": 10,
               "doc": "Every agent started by name, running first, with All agents and New agent"},
    "running": {"script": "running.js", "title": "Sessions", "contract": 1, "place": "block",
                "home": True, "home_as": "row", "about": "session", "order": 100,
                "doc": "The phone's sessions running now: how many, and opened, the first four",
                "attributes": {"open": {"type": "bool",
                                        "doc": "set by Home while the row is shown opened"}}},
    "launch-names": {"script": "launch-names.js", "title": "Launcher",
                     "doc": "The name of each running launch, by session, for Home",
                     "contract": 1, "place": "block", "home": True, "home_as": "facts",
                     "about": "session", "order": 50},
    "session-titles": {"script": "launch-names.js", "title": "Launcher",
                       "doc": "Saved titles of running sessions, for Home",
                       "contract": 1, "place": "block", "home": True, "home_as": "facts",
                       "about": "session", "order": 25},
    "launches": {"script": "launches.js", "title": "Launches", "contract": 1,
                 "place": "block", "home": True, "home_as": "log", "order": 999,
                 "doc": "The launch log: the newest launches that ended, each with its state, "
                        "why one failed and its folder, and every launch read in place"},
    "panel-feed": {"script": "panel-feed.js", "title": "Ended today", "contract": 1,
                   "place": "block", "panel": "right", "order": 200, "icon": "time",
                   "doc": "Today's ended sessions and the launcher activity in Home's feed"},
    "queue": {"script": "queue.js", "title": "Queue", "contract": 1,
              "place": "block", "home": True,
              "doc": "The run queue: rotation entries, queued agent and command jobs, "
                     "details and hold, release, remove and tick acts",
              "attributes": {"open": {"type": "bool",
                                      "doc": "place usage's limits block beside the queue "
                                             "on a host other than the Modules page"}}},
    "queue-row": {"script": "queue-row.js", "title": "Queue", "contract": 1, "place": "block",
                  "home": True, "home_as": "row", "order": 400,
                  "doc": "How many queued jobs run, wait and are held, as Home's figures"},
    "recent-sessions": {"script": "recent-sessions.js", "title": "Recent sessions",
                        "contract": 1, "place": "block", "panel": "left", "order": 100,
                        "icon": "time",
                        "doc": "The sessions the launcher launched, newest activity first, "
                               "for Home's left side"},
    "session-pin": {"script": "session-pin.js", "title": "Sessions", "contract": 1,
                    "place": "block", "pin_kind": "session", "icon": "start",
                    "doc": "A pinned session the launcher launched",
                    "attributes": {"key": {"type": "string",
                                           "doc": "the pin's key, <harness>/<session id>"},
                                   "find": {"type": "string",
                                            "doc": "the text to find sessions by"}}},
    "sessions": {"script": "sessions.js", "title": "Sessions", "contract": 1,
                 "place": "block", "home": True,
                 "doc": "Each launched session's recycle and keep-warm state"},
    "tools": {"script": "tools.js", "title": "Sessions", "contract": 1, "place": "block",
              "home": True, "home_as": "tools", "about": ["session", "harness"], "order": 10,
              "doc": "A box per tool: its plan meters, its running sessions and the queued "
                     "jobs for it alone"},
    "state": {"script": "state.js", "title": "Session state", "contract": 1,
              "place": "inline", "doc": "One session's state",
              "attributes": {"session": {"type": "string", "required": True,
                                         "doc": "a session id"}}},
    "project-facts": {"script": "project-facts.js", "title": "Launcher",
                      "doc": "Each project's running launches, and the opened one's preset, "
                             "last launch and session names, for the Projects page",
                      "contract": 1, "place": "inline",
                      "attributes": {"projects": {"type": "string",
                                                  "doc": "the projects the page holds, JSON"},
                                     "open": {"type": "string",
                                              "doc": "the key of the opened project"}}},
}

# The announcement's version, and the optional names it declares. Schema 3 brings a
# timer's `stop`, and schema 6 each timer's words for a person (`title` and `purpose`).
ANNOUNCES = 6
#: The run queue's tick, every minute behind its switch. What a tick starts (a run's
#: waiter and the harness under it) outlives the tick: `stop = "process"`.
TIMERS = {
    "memory": {"command": "moxi-launcher-memory", "every": "1m",
               "switch": "memory_warning.enabled", "doc": "check for a memory shortage",
               "title": "Memory shortage check",
               "purpose": "Checks every minute whether this computer is running short "
                          "of memory, and warns when it is."},
    "queue": {"command": "moxi-launcher-queue", "every": "1m",
              "switch": "queue.enabled", "stop": "process",
              "doc": "run the next queued jobs that have room",
              "title": "Run queue",
              "purpose": "Starts the next queued jobs that have room, once a minute."},
}
#: The watch's timer (`watch`, every 5 minutes) and the scratch sweep's timer (`scratch`,
#: every 15 minutes), declared at run time because neither has a switch: a config file
#: the gate can't read would stop a gated timer with the queue's, so each reads its own
#: `*.enabled` setting itself (`moxi_launcher.watch`, `moxi_launcher.scratch`). Each
#: carries its words for a person where it is declared.
UNITS_FROM = "moxi_launcher.watch:declared"
#: The launch log, the per-launch run files (prompt files and headless logs), the
#: hash-named settings files of launches that keep skills, the handoff folder used when
#: notes is absent, the queue tick's stamp, the scratch sweep's trash log and the watch's
#: record. Each is made at its first write. The run files' and settings files' age is the
#: shipped default of the `runs.keep_days` setting; the sweep that removes them reads the
#: setting, so a user who changes it keeps them that long instead.
STORES = {
    "launches": {"root": "state", "path": "launcher.db", "kind": "sqlite",
                 "private": True, "retention": "keep", "rebuildable": False,
                 "lazy": True},
    "memory-warning": {"root": "state", "path": "memory-warning.json", "kind": "file",
                       "private": True, "retention": "keep", "rebuildable": True,
                       "lazy": True},
    "runs": {"root": "state", "path": "runs", "kind": "dir",
             "private": True, "retention": "30d", "rebuildable": True, "lazy": True},
    "skills": {"root": "state", "path": "skills", "kind": "dir",
               "private": True, "retention": "30d", "rebuildable": True, "lazy": True},
    "handoffs": {"root": "data", "path": "handoffs", "kind": "dir",
                 "private": True, "retention": "keep", "rebuildable": False,
                 "lazy": True},
    "usage-store": {"root": "state", "path": "usage-store.json", "kind": "file",
                    "private": True, "retention": "keep", "rebuildable": True,
                    "lazy": True},
    "queue-tick": {"root": "state", "path": "queue-tick.json", "kind": "file",
                   "private": True, "retention": "keep", "rebuildable": True,
                   "lazy": True},
    "scratch-sweep": {"root": "state", "path": "scratch-sweep.jsonl", "kind": "jsonl",
                      "private": True, "retention": "2M", "rebuildable": False,
                      "lazy": True},
    "watch": {"root": "state", "path": "watch.json", "kind": "file",
              "private": True, "retention": "keep", "rebuildable": True, "lazy": True},
}
#: The shipped skills, one subfolder each, placed for each harness at install.
SKILLS = "skills"
#: The send-only comms name the launcher's notices go out under.
RESERVED_NAMES = ["console"]
DOCTOR = "moxi_launcher.doctor:rows"
#: The exact stamps the launcher sets on a session, so a launch from inside one scrubs
#: them. Named one by one, not by prefix, so the launcher's own configuration variables
#: are never scrubbed.
SESSION_ENV = {
    "MOXI_LAUNCHER_REQUEST": "the request id of the launch that started the session",
    "MOXI_LAUNCHER_QUEUE_JOB": "the job id of a headless queue run",
    "MOXI_LAUNCHER_RELAUNCH": "set on a relaunch with a handoff. The session's first start "
                              "shows no handoff pointer. A later clear or resume shows the "
                              "pointer if a handoff is waiting",
    "MOXI_LAUNCHER_SCRATCH": "the absolute path of the launch's own scratch folder",
    "MOXI_LAUNCHER_KEEP_WARM": "set when the launch keeps its session warm",
    "MOXI_LAUNCHER_RECYCLE_ON_EXPIRY": "set to clear or compact when the launch recycles its "
                                       "session around its cache's expiry",
    "MOXI_LAUNCHER_WRITING_SKILL": "the writing skill and drafts folders for this launch",
    "MOXI_TRACKER_ACCESS": "whether this launch may use the tracker. The launcher carries "
                           "its launch marks into Codex tool shells",
    "MOXI_USAGE_ACCOUNT": "usage's account id, set on a selected queue run; scrubbed "
                          "even without usage installed",
    "MOXI_USAGE_CLI": "usage's level of usage commands a launched agent may run, set from "
                      "usage_cli; scrubbed even without usage installed",
    "MOXI_USAGE_CROSSING_AT": "usage's crossing mark, set when the launch recycles at its "
                              "limit; scrubbed even without usage installed",
    "MOXI_USAGE_WARN_AT": "usage's warning mark, set from warn_at; scrubbed even without "
                          "usage installed",
    "MOXI_USAGE_SAFETY_AT": "this machine's safety limit on context, a percent mark set "
                            "on every launch while the limit is on; scrubbed even without "
                            "usage installed",
    "MOXI_USAGE_STOP_AT": "usage's stop mark, set from stop_at; scrubbed even without usage "
                          "installed",
    "MOXI_USAGE_STOP_AT_COMMIT": "usage's commit switch, set from stop_at_commit; scrubbed "
                                 "even without usage installed",
    "MOXI_USAGE_STOP_HANDOFF": "a queued run's exact hand-off file, set with its stop_at; "
                               "scrubbed even without usage installed",
    "MOXI_USAGE_STOP_HANDOFFS": "the handoff folder a stopped session may still write in, "
                                "set with stop_at; scrubbed even without usage installed",
    "MOXI_USAGE_STOP_ROOT": "the round folder a stopped session may still write in, set "
                            "from hand_in_root or a marked queued run's confirmed "
                            "round; scrubbed even without usage installed",
    "MOXI_USAGE_STOP_WAY_OUT": "queue on a queued run whose stop's way out is the queue's "
                               "next run; scrubbed even without usage installed",
}
