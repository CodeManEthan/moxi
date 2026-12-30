"""The announcement of Moxi's usage module, which moxi.modules reads."""

#: Interface 2 is interface 1 plus `report`'s `work_dir` filter, the `projects` report by
#: folder, `saving` on a `terms` total and `opened` on a limits row. Interface 3 is 2 plus
#: the stop: its stamps' names, `cost_multiple` and `threshold` at a multiple `<k>x`.
#: Interface 4 is 3 plus `session_restart_point`, a session's own restart point.
#: Interface 5 is 4 plus the page's reads of a window and a session: `readings`,
#: `per_percent`, `periods` and `session_resume`. Interface 6 is 5 plus the room answer:
#: `room`, `check_rule`, `rule`, `windows`, and the types `Room`, `WindowRoom`, `Rule`,
#: `LimitMark` and `RuleError`. Interface 7 is 6 plus `STATE_HOME_ENV`, the name that
#: moves usage's state root. Interface 8 adds `session_roots` to `context`, `mark` and
#: `session_restart_point`, so a caller can read a launch under its recorded transcript
#: root. Interface 9 adds the queue stop's stamps and public fired-purpose reading.
#: Interface 10 adds the `skills` report kind and `skills_answer`: each skill's loads in
#: the last 30 days and whether every transcript was read. Interface 11 is 10 plus the
#: stop's hand-in: `STOP_ROOT_ENV`, the round folder a
#: stopped session may still write in, `hand_in`, the hand-in steps a run's record shows,
#: and `stop_state`, whether a run has passed its stop mark. Interface 12 is 11 plus the
#: passive job-observation protocol and launcher account contract: `begin_job`,
#: `finish_job`, `JobStart`, `JobResult`, `account_home`, `state_home`, `AccountHome`,
#: `ACCOUNT_ENV`, and `usage_account` on `limits` and `room`. Interface 13 is 12 plus
#: `STOP_AT_COMMIT_ENV`, the commit switch's stamp. Interface 14 is 13 plus the usage
#: points: `usage_points`, `job_usage_points`, `usage_point_jobs` and their result types.
#: Interface 15 is 14 plus the read-only stored sign-in reads: `signin_state`,
#: `signin_states` and `SigninResult`.
#: Interface 16 is 15 plus `CLI_ENV`, the name of the launch's `usage_cli` level stamp,
#: and its three words `CLI_OFF`, `CLI_OWN` and `CLI_ALL`.
#: Interface 17 is 15 plus `observed_account`, the account a launch's own sessions root
#: belongs to.
#: Interface 18 is 15 plus `session_estimates` and its `SessionEstimate`: the models a
#: session was told have estimated marks.
#: Interface 19 is 15 with the usage points in their present shape, a point being one
#: percent of one account's window and a job's cost its priced requests times the
#: window's rate; what 14 added has that shape under 14 and 15 too.
#: Interface 20 is 19 plus `is_mark`: a warning mark is a named mark or a percent mark
#: `<n>%` of the context window.
#: Interface 21 is 20 plus the safety limit on context: `SAFETY_AT_ENV`,
#: `safety_limit_percent`, `session_safety` and `SessionSafety`.
#: Interface 22 is 15 plus `fetch_unknown_prices` and its `PriceFetch`: the price table
#: fetched, at most once a day per model, for models it lacks.
#: Interface 23 is 19 plus the labels of runs and their groups: `group` and `part` on
#: `begin_job`, `label_run`, `open_group`, `close_group`, `group_openings`,
#: `group_usage_points` and their types.
#: Interface 24 is 23 plus the guess and the result saved for each opening of a group:
#: `save_guess`, `save_result`, `group_records`, `repo_records`, and a repo's usual
#: ranges, `usual_ranges` and `guess_group`, whether a result held (`held`) and the
#: figures in points of an account's week (`week_rates`, `week_figures`,
#: `range_figures`), and a repo's record of guesses against results (`usage_record`),
#: with their types.
#: A caller that needs a name asks for the interface that adds it: a later number
#: doesn't promise it, as 17 to 24 don't promise 16's names. One written against 1
#: still loads.
INTERFACES = frozenset({
    1,
    2,
    3,
    4,
    5,
    6,
    7,
    8,
    9,
    10,
    11,
    12,
    13,
    14,
    15,
    16,
    17,
    18,
    19,
    20,
    21,
    22,
    23,
    24,
})
API = "moxi_usage.api"
CLI = "moxi_usage.cli:main"
SUMMARY = ("How much of each plan window is used, whether a harness has room under a "
           "limit rule, how full a session's context is, what the tokens cost and how "
           "often each skill is loaded, from each harness's own records.")
SHORT_SUMMARY = "plan limits, context and what the tokens cost"
OPTIONAL = {
    "turns": "Claude session limit reports, Codex limits from the app-server, the warn-at mark, the "
             "worker ceiling and the stop",
    "projects": "the token index records each session's project, so the projects report "
                "and --project keep one project across worktrees and harnesses",
    "ui": "the usage page, with its limits and cost blocks and its row on Home, in the "
          "browser UI shell",
    "connector": "refresh_usage in the Claude apps, through the connector's MCP host; it "
                 "brings the secrets extra with it",
    "secrets": "refresh_usage names today's dearest sessions, each name and folder "
               "through secrets' chat redaction; without it the sessions are left out. "
               "The connector extra brings it",
    "comms": "limit notices are delivered under usage's reserved name; without it each "
             "firing is recorded and sent to no one",
    "launcher": "the store doctor compares the launcher's last queue observation, and "
                "usage_cli = own reads the caller's own sessions from the launch log; "
                "without it the canonical usage store is still shown, and own admits "
                "only --help",
}
GATED = {}
#: The launcher stamps these per launch; usage reads them in the session's listener, and
#: `MOXI_USAGE_CLI` in its command line.
INTERNAL_ENV = {
    "MOXI_USAGE_ACCOUNT": "launcher stamp: the usage account selected for this launch",
    "MOXI_USAGE_CLI": "launcher stamp: the launch's usage_cli level, off, own or all",
    "MOXI_USAGE_CROSSING_AT": "launcher stamp: the mark whose crossing goes to crossing "
                              "handlers",
    "MOXI_USAGE_SAFETY_AT": "launcher stamp: the machine's safety limit on context, a "
                            "percent mark <n>%",
    "MOXI_USAGE_STOP_AT": "launcher stamp: the launch's stop mark, a multiple <k>x",
    "MOXI_USAGE_STOP_AT_COMMIT": "launcher stamp: 1 latches the stop at the first commit "
                                 "after the stop mark",
    "MOXI_USAGE_STOP_HANDOFF": "launcher stamp: a queue run's exact hand-off file",
    "MOXI_USAGE_STOP_HANDOFFS": "launcher stamp: the handoff folder a stopped session may "
                                "still write in",
    "MOXI_USAGE_STOP_ROOT": "launcher stamp: the round folder a stopped session may still "
                            "write in",
    "MOXI_USAGE_STOP_WAY_OUT": "launcher stamp: queue when the queue owns the next run",
    "MOXI_USAGE_WARN_AT": "launcher stamp: the launch's warn-at mark",
}
#: Per-session variables a launcher stamps for usage, so it scrubs them from what a launch
#: inherits.
SESSION_ENV = {
    "MOXI_USAGE_ACCOUNT": "launcher stamp: the usage account selected for this launch",
    "MOXI_USAGE_CLI": "launcher stamp: the launch's usage_cli level, off, own or all",
    "MOXI_USAGE_CROSSING_AT": "launcher stamp: the mark whose crossing goes to crossing "
                              "handlers",
    "MOXI_USAGE_SAFETY_AT": "launcher stamp: the machine's safety limit on context, a "
                            "percent mark <n>%",
    "MOXI_USAGE_STOP_AT": "launcher stamp: the launch's stop mark, a multiple <k>x",
    "MOXI_USAGE_STOP_AT_COMMIT": "launcher stamp: 1 latches the stop at the first commit "
                                 "after the stop mark",
    "MOXI_USAGE_STOP_HANDOFF": "launcher stamp: a queue run's exact hand-off file",
    "MOXI_USAGE_STOP_HANDOFFS": "launcher stamp: the handoff folder a stopped session may "
                                "still write in",
    "MOXI_USAGE_STOP_ROOT": "launcher stamp: the round folder a stopped session may still "
                            "write in",
    "MOXI_USAGE_STOP_WAY_OUT": "launcher stamp: queue when the queue owns the next run",
    "MOXI_USAGE_WARN_AT": "launcher stamp: the launch's warn-at mark",
}
SETTINGS = "settings.toml"
#: The send-only name the notice timer uses through comms' teller.
RESERVED_NAMES = ["usage"]
#: The timer the core writes once its switch is on: one read-only check of the limits
#: readings store outside agent sessions.
TIMERS = {"notice": {"command": "moxi-usage-notice", "args": [], "every": "5m",
                     "switch": "notices.enabled",
                     "title": "Usage limit notices",
                     "purpose": "Tells those each notice row names when a usage limit "
                                "passes a configured mark or resets.",
                     "doc": "announce configured limit marks and resets"}}
#: The install's one choice: the worker ceiling's switch, which an install leaves off and
#: lists, asking nothing.
QUESTIONS = {
    "ceiling.enabled": "the worker ceiling (warn a subagent, then refuse its tools except to "
                  "hand off, once its context grows past ceiling.warn_tokens and "
                  "ceiling.hard_tokens)",
}
SETUP = None
#: The status line segment: Claude's plan limits from the status line's own input.
SEGMENT = "moxi_usage.segment"
#: usage's page server, which the browser UI shell starts. Nothing here imports it.
PAGE = "moxi_usage.page:PAGE"
#: What usage offers the browser UI shell: its panel, two blocks for the Modules page, and
#: its row on Home, which reads `/api/summary`. `session-facts` draws nothing: it tells Home
#: how full each recent session's context is, by session claim, for the rows that draw
#: sessions.
COMPONENTS = {
    "page": {"script": "page.js", "title": "Usage", "contract": 1, "place": "page",
             "group": "daily", "order": 30,
             "doc": "Tokens and cost by day, session, project and model, with the limits"},
    "limits": {"script": "limits.js", "title": "Limits", "contract": 1, "place": "block",
               "home": True,
               "doc": "Each plan window: how much is used, when it resets and when it fills"},
    "cost": {"script": "cost.js", "title": "Cost", "contract": 1, "place": "block",
             "home": True, "doc": "Cost and tokens today and over the last 7 days"},
    "row": {"script": "row.js", "title": "Usage", "contract": 1, "place": "block",
            "home": True, "home_as": "row", "order": 300,
            "doc": "How full the plan windows are and today's cost, on one line"},
    "project-facts": {"script": "project-facts.js", "title": "Usage",
                      "doc": "Each project's cost, for the Projects page",
                      "contract": 1, "place": "inline",
                      "attributes": {"projects": {"type": "string",
                                                  "doc": "the projects the page holds, JSON"},
                                     "open": {"type": "string",
                                              "doc": "the key of the opened project"}}},
    "session-facts": {"script": "session-facts.js", "title": "Usage",
                      "doc": "How full each recent session's context is, by session, for Home",
                      "contract": 1, "place": "block", "home": True, "home_as": "facts",
                      "about": "session", "order": 40},
}
# The announcement's version, and the optional names it declares. It speaks schema 6,
# which adds the `notice` timer's words for a person (`title` and `purpose` in `TIMERS`).
ANNOUNCES = 6
# The config file's whole check: the `[[model]]` override rows hold more rules than the
# schema's list type can say.
CONFIG_CHECK = "moxi_usage.settings:check"
#: What usage keeps, for `moxi paths usage`, the doctor's checks and `moxi uninstall
#: --purge`. Each is made by its first write. The index and the model snapshot can be
#: made again (a rebuild, `moxi usage prices update`), and so can the price fetches'
#: tries, which only hold a fetch back for a day. Limits readings, fired marks, the
#: ceiling's markers, stop's latches and notice firings are history no harness file holds
#: whole, so nothing rebuilds them. The index's lock is declared beside it so `--purge` takes it
#: with the index, and the price fetches' lock beside their tries. `restart_point` is the file the measure of past sessions wrote; nothing
#: writes it now, and it stays declared so `--purge` removes one an earlier usage left.
STORES = {
    "index": {"root": "state", "path": "index.db", "kind": "sqlite", "private": True,
              "retention": "keep", "rebuildable": True, "lazy": True},
    "index_lock": {"root": "state", "path": "index.lock", "kind": "file", "private": True,
                   "retention": "keep", "rebuildable": True, "lazy": True},
    "readings": {"root": "state", "path": "readings.db", "kind": "sqlite", "private": True,
                 "retention": "90d", "rebuildable": False, "lazy": True},
    "notices": {"root": "state", "path": "notices.json", "kind": "file", "private": True,
                "retention": "8d", "rebuildable": False, "lazy": True},
    "marks": {"root": "state", "path": "marks", "kind": "dir", "private": True,
              "retention": "7d", "rebuildable": False, "lazy": True},
    "ceiling": {"root": "state", "path": "ceiling", "kind": "dir", "private": True,
                "retention": "7d", "rebuildable": False, "lazy": True},
    "stop": {"root": "state", "path": "stop", "kind": "dir", "private": True,
             "retention": "7d", "rebuildable": False, "lazy": True},
    "restart_point": {"root": "state", "path": "restart-point.json", "kind": "file",
                      "private": True, "retention": "keep", "rebuildable": True,
                      "lazy": True},
    "snapshot": {"root": "data", "path": "models-snapshot.json", "kind": "file",
                 "private": True, "retention": "keep", "rebuildable": True, "lazy": True},
    "price_fetches": {"root": "state", "path": "price-fetches.json", "kind": "file",
                      "private": True, "retention": "8d", "rebuildable": True,
                      "lazy": True},
    "price_fetches_lock": {"root": "state", "path": "price-fetches.lock", "kind": "file",
                           "private": True, "retention": "keep", "rebuildable": True,
                           "lazy": True},
}
#: usage's own checks: the model table's age and gaps, the token index, Codex's imports,
#: the sweep of fired marks, ceiling markers and stop latches, and what usage registers
#: with turns.
DOCTOR = "moxi_usage.doctor:rows"
#: No daemon, so no idle CPU, memory or fd budget; a hook may cost the agent at most twice
#: the floor, `python -I -c pass`.
BUDGETS = {"hook_ms": 2.0}
