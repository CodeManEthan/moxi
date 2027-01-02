"""The announcement of Moxi's rounds module, which moxi.modules reads.

It offers interfaces 1 to 14, the read API in `moxi_rounds.api` (interface 2 adds
`queue_work` and `step_launch`, interface 3 `check_runs`, interface 4 `check_due`,
interface 5 `stage_build`, interface 6 `check_requests`, interface 7 adds an open
build's `worktree` and `scratch` to `stage_build`, interface 8 adds
`make_step_scratch`, interface 9 adds `reading`, interface 10 adds `launch_results`,
interface 11 `levels` and `build_levels`, interface 12 adds `check_due`'s
`check-waits-verdict` and `early`, interface 13 `next_line`, interface 14 the driver's
`drive_due`), the verb `moxi rounds`, with
ui its page in the browser UI shell, and with the connector the questions section of the
connector's startup tool.
"""

ANNOUNCES = 6
INTERFACES = frozenset({1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14})
API = "moxi_rounds.api"
#: What `moxi rounds` runs, in process, as `main(argv, prog="moxi rounds")`.
CLI = "moxi_rounds.cli:main"
SUMMARY = ("A piece of work tracked from design to landing: its questions, rulings, "
           "builds and gates.")
SHORT_SUMMARY = "work tracked from design to landing"
OPTIONAL = {
    "ui": "The rounds page in the browser UI shell: every open round as a line of its "
          "steps.",
    "notes": "Gives the default notes folder of a project that names none, for a "
             "relative rounds folder, and the notes root the chat's open_questions "
             "gives a question's file references from, so read_note opens them.",
    "turns": "Runs the leftover sweep at a session's start too, beside the hourly "
             "timer, unless sweep.at_start or sweep.armed is set to false, and the "
             "watched-paths guard, when watched_paths_guard.enabled is on.",
    "comms": "The merge queue's lander tells builders, leads and the project's director "
             "what became of their builds and of main, a finish that puts a build on "
             "its target sends the Landed line to the project's landed_to names, and a "
             "check that waits too long in the machine's check line tells its round's "
             "lead, under the send-only name rounds. Without it, moxi rounds next and "
             "moxi rounds queue are the only places that news shows, a plain finish "
             "warns that its Landed line was not sent, and a long wait is said in the "
             "check's own output.",
    "repo": "A merge rounds rebuilds the generated files of carries the Commit-Check "
            "line moxi repo rules gives for its staged tree, in a repo where repo's "
            "commit-proof piece is registered.",
    "cloud": "Starts a project's check in a Claude cloud session, through the cloud task "
             "its cloud_check.start names. Without it, or with one that doesn't offer "
             "interface 3, a waiting check of such a project refuses before it pushes "
             "anything; every other check runs as it does without it.",
    "usage": "Reads the week of usage of the account a project's cloud_build.account "
             "names, where its cloud_build.week_stop is above 0, for moxi rounds place, "
             "which previews where a build of the project would be placed; nothing routes "
             "a build by it yet. Without it, or with one that doesn't offer interface 12, "
             "the preview says such a project's builds would be placed here, and why. "
             "Saves the usual usage ranges of a build's repo as its guess at its "
             "commission, closes its group with the runs made for it at its landing or "
             "drop and saves what it used, and moxi rounds show prints an open build's "
             "usual usage to a person, never to a launched agent; the Rounds page shows "
             "each repo's usual usage and the range saved for each open build. Without it "
             "nothing is saved, printed or shown.",
    "connector": "What waits on your answer in the Claude apps: the questions section of "
                 "the connector's startup tool, the open questions and decisions, served "
                 "by the connector. It brings the secrets and sessions extras with it; "
                 "while either can't run, the section is off.",
    "secrets": "The chat redaction every line of the startup section passes through, with "
               "its personal-data set. Without it the section is off.",
    "machines": "Lanes: a project's check sent to another machine of the machines record "
                "over ssh, and the test machine a stage's target system names in its "
                "commission block. Without it no lane is used, a plain check runs here, "
                "--lane is refused, and the block names no machine.",
    "sessions": "Settles which agent of a session ran a claim or a commission from the "
                "session's own records, and cuts local paths before the startup section "
                "shows them. Without it a build records the session only and the "
                "startup section is off.",
    "launcher": "Gives claims the name of the launcher's request-id stamp so each claim "
                "records the launch that started its session, and tells the launcher's "
                "run queue when a check in a queued command job waits for the check "
                "lock and when it runs; moxi rounds next and the notice pass read its "
                "queue's jobs. Without it claims record no launch id, a waiting check "
                "stays in the queue's command count, and moxi rounds next says the "
                "queue was not read.",
}
GATED = {}
#: The install lists the watched-paths guard, which defaults to off.
QUESTIONS = {
    "watched_paths_guard.enabled": "the watched-paths guard (one line after an agent "
                                   "writes a file a project's watched_paths name, with "
                                   "the skills to load; it never refuses, and turns "
                                   "enforces it)",
}
#: The send-only comms name the lander's messages go out under.
RESERVED_NAMES = ["rounds"]
#: rounds reads its root locators through `moxi.paths`, and one launcher stamp beside
#: them; its own internal variable is the quiet gate's ticket a gated process passes to
#: the commands it runs.
INTERNAL_ENV = {
    "MOXI_LAUNCHER_QUEUE_RUN": "launcher stamp: the request id of the queued command "
                               "run this process belongs to, read by a waiting check "
                               "to tell the queue when it leaves and rejoins the "
                               "command count",
    "MOXI_ROUNDS_CHECK_BEGAN": "check stamp: the round, the stage and the round's last "
                               "event as a check began, given to the fresh process that "
                               "takes its place after an update of the install, so a "
                               "result recorded meanwhile still ends it",
    "MOXI_ROUNDS_QUIET_TICKET": "quiet gate stamp: the live ticket file of the gated "
                                "rounds process that started this one, so a gated "
                                "verb it runs writes no ticket of its own",
}
#: rounds stamps no variable on a session.
SESSION_ENV = {}
#: The config schema; every key is read at its use.
SETTINGS = "settings.toml"
#: The module's whole loader over a config text.
CONFIG_CHECK = "moxi_rounds.settings:check_text"
#: What a change of the config does that only the person at the keyboard may: taking off
#: the rule that small fixes go in as a group.
CONFIG_FENCE = "moxi_rounds.small_fixes:rule_taken_off"
#: One short pass retries pending lander notices and finds unchanged round obligations.
TIMERS = {"notices": {"command": "moxi-rounds-notices", "args": [], "every": "15m",
                       "switch": "notices.timer",
                       "doc": "retry queue notices and tell the owner about stalled rounds",
                       "title": "Rounds notices",
                       "purpose": "Advances rounds when their next step is due, retries queue "
                                  "notices and reports stalls."}}
#: The sweep's timer (`sweep`, every hour, `moxi-rounds-sweep`), declared at run time
#: because it has no switch: an install sets a switched timer off, and this one reads
#: `sweep.armed` and `sweep.at_start` itself at each run.
UNITS_FROM = "moxi_rounds.sweep_timer:declared"
#: The module's own doctor checks: git, each project's rounds folder, each log, the
#: index, CI, finish locks and the sweep's dry run.
DOCTOR = "moxi_rounds.doctor:rows"
#: The one shipped skill, moxi-rounds, one subfolder: the judgment a round leaves to its
#: lead and checkers, placed for each harness at install. It holds no command manual,
#: since the verbs print their own commands.
SKILLS = "skills"
SETUP = None
SEGMENT = None
#: The stores: the CI run timings of each queue project, a cache of what GitHub says of
#: its runs' jobs, read again when missing; the index, a cache of what the rounds' logs
#: say, made by the first write and built again from the logs whenever it is missing; the
#: sweep's log, its account of each folder it removed, which nothing else holds, kept to a
#: size; the shots, the screenshots and index of each set `moxi rounds render` takes,
#: kept while their build is open and removed by its finish or drop, with no age limit
#: since nothing sweeps them; the stall record, which the notice pass writes and which
#: nothing rebuilds; `notices.jsonl`, an old store nothing reads or writes, kept so
#: uninstalling rounds still removes it; the trial merges' kept answers, which a finish
#: runs again whenever it reads one, kept to a size; the cloud sessions, one small
#: file a project with a row for each check's session this machine has going, which only
#: bounds how many go at once; the passes, one small file a loop (a repo's lander)
#: with how many of its passes failed in a row, which starts again at 0 when lost; the
#: record of the questions a chat app held that were let go, with the message each
#: putter is owed, which nothing rebuilds; and the held set's cache of what each round's
#: log says of its puts, read again from the logs when missing. The
#: logs themselves are the user's files, in the folders
#: the user chose, and the lock files hold nothing, so neither is a store.
STORES = {"app_holds": {"root": "state", "path": "app-holds.jsonl", "kind": "jsonl",
                        "private": True, "retention": "keep", "rebuildable": False,
                        "lazy": True},
          "app_holds_cache": {"root": "cache", "path": "app-holds-cache.json",
                              "kind": "file", "private": True, "retention": "keep",
                              "rebuildable": True, "lazy": True},
          "ci_times": {"root": "cache", "path": "ci-times", "kind": "dir", "private": True,
                       "retention": "keep", "rebuildable": True, "lazy": True},
          "cloud_sessions": {"root": "state", "path": "cloud-sessions", "kind": "dir",
                             "private": True, "retention": "keep", "rebuildable": False,
                             "lazy": True},
          "index": {"root": "data", "path": "index.db", "kind": "sqlite", "private": True,
                    "retention": "keep", "rebuildable": True, "lazy": True},
          "passes": {"root": "state", "path": "passes", "kind": "dir", "private": True,
                     "retention": "keep", "rebuildable": True, "lazy": True},
          "shots": {"root": "data", "path": "shots", "kind": "dir", "private": True,
                    "rebuildable": True, "lazy": True},
          "stalls": {"root": "state", "path": "stalls.jsonl", "kind": "jsonl",
                     "private": True, "retention": "keep", "rebuildable": False,
                     "lazy": True},
          "sweeps": {"root": "state", "path": "sweep.jsonl", "kind": "jsonl",
                     "private": True, "retention": "2M", "rebuildable": False,
                     "lazy": True},
          "notices": {"root": "state", "path": "notices.jsonl", "kind": "jsonl",
                      "private": True, "retention": "keep", "rebuildable": False,
                      "lazy": True},
          "trials": {"root": "cache", "path": "trial.jsonl", "kind": "jsonl",
                     "private": True, "retention": "2M", "rebuildable": True,
                     "lazy": True}}
#: rounds' page server, which the browser UI shell starts. Nothing here imports it.
PAGE = "moxi_rounds.page:PAGE"
#: What rounds offers the browser UI shell: its page; the round block, one round as the
#: page draws it; the round pin, the kind of pin `round`, keyed by a round's name, which
#: draws a pinned round's row on Home's left side and offers the rounds to the shell's
#: finder; the answers block, open questions answered into the page's tray, each
#: block placed by attributes; the Questions row on Home, the open questions and the
#: decisions put to the operator, one item each; rounds' part of Home's right side, its
#: Live tile and its feed items; and the session facts on Home, which build a session
#: works on and which rounds a lead leads.
COMPONENTS = {
    "page": {"script": "page.js", "title": "Rounds", "contract": 1, "place": "page",
             "group": "daily", "order": 45,
             "doc": "Every open round as a line of its steps: what waits on you, the "
                    "builds in flight, and each step's record."},
    "round": {"script": "round.js", "title": "Round", "contract": 1, "place": "block",
              "doc": "One round as the Rounds page draws it: its lines, its open questions "
                     "and the step opened, with a link to the page",
              "attributes": {
                  "round": {"type": "string", "required": True,
                            "doc": "the round, as <project>/<slug>"},
                  "stage": {"type": "string",
                            "doc": "a stage whose line it shows, opened at its step"},
              }},
    "round-pin": {"script": "round-pin.js", "title": "Rounds", "contract": 1,
                  "place": "block", "pin_kind": "round", "icon": "round",
                  "doc": "A pinned round: its step, the questions that wait on the operator, "
                         "and closed once it closes; with find, the rounds that can be pinned",
                  "attributes": {
                      "key": {"type": "string", "doc": "the round, as <project>/<slug>"},
                      "find": {"type": "string",
                               "doc": "the text typed in the finder; the shell filters by it"},
                  }},
    "answers": {"script": "answers.js", "title": "Answers", "contract": 1, "place": "block",
                "doc": "The operator's open questions of one agent, or one question, each "
                       "with its options to pick or own words, kept in the Rounds page's "
                       "tray and sent together",
                "attributes": {
                    "name": {"type": "string",
                             "doc": "the agent whose questions it holds, as comms "
                                    "qualifies the name; the answers go to it"},
                    "since": {"type": "string",
                              "doc": "with name, the earliest a question was asked, an "
                                     "ISO time, UTC when it names no zone"},
                    "until": {"type": "string",
                              "doc": "with name, the latest a question was asked, an "
                                     "ISO time, UTC when it names no zone"},
                    "question": {"type": "string",
                                 "doc": "one question, as <round>/<id>"},
                }},
    "panel-feed": {"script": "panel-feed.js", "title": "Rounds", "contract": 1,
                   "place": "block", "panel": "right", "order": 100, "icon": "round",
                   "doc": "Rounds' part of Home's right side: the Live tile, the lines "
                          "with an open build, and the feed's questions and decisions "
                          "and the builds' events of the last day"},
    "questions": {"script": "questions.js", "title": "Questions", "contract": 1,
                  "place": "block", "home": True, "home_as": "row", "order": 150,
                  "doc": "The questions and decisions that wait on the operator, one item "
                         "each, and in which rounds, for Home's row"},
    "session-facts": {"script": "session-facts.js", "title": "Rounds", "contract": 1,
                      "place": "block", "home": True, "home_as": "facts",
                      "about": "session", "order": 40,
                      "doc": "Which build a session works on, and which rounds a lead "
                             "leads, for Home's facts"},
}
