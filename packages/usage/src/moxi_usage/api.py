"""usage's interfaces 1 to 23, the module other Moxi modules import (`moxi_usage.api`).

Interface 2 is interface 1 plus four things, each marked below: `report`'s `work_dir`
filter, the `projects` kind by folder, `saving` on a `terms` total, and `opened` on a
limits row. The names are the same under both; a caller that reads one of the four loads
usage with `interface=2`, so an older usage refuses it and does not answer without them.
Interface 3 is interface 2 plus the stop, marked below: the names of its two stamps,
`cost_multiple`, and `threshold` at a multiple `<k>x`. A caller that stamps a stop loads
usage with `interface=3`. Interface 4 is interface 3 plus `session_restart_point` and
its `SessionPoint`; a caller that reads them loads usage with `interface=4`. Interface 5
is interface 4 plus the reads usage's page makes of a window and a session, marked below:
`readings`, `per_percent`, `periods` and `session_resume`. A caller that reads one loads
usage with `interface=5`. Interface 6 is interface 5 plus the room answer, marked below:
`room`, `check_rule`, `rule`, `windows`, and the types `Room`, `WindowRoom`, `Rule`,
`LimitMark` and `RuleError`. A caller that asks whether a harness has room loads usage
with `interface=6`. Interface 7 is interface 6 plus `STATE_HOME_ENV`, the name of the
variable that moves usage's state root. A caller that gives usage a separate state root
loads usage with `interface=7`.
Interface 8 adds `session_roots` to the three session transcript reads: a mapping from
harness name to the root that launch recorded. A caller that reads a session under a
recorded root loads usage with `interface=8`.
Interface 9 adds the queue stop's stamps and way-out value, `session_readers`, and
`fired_purposes`, an independent typed read of a session's notice and queue-stop firing.
Interface 10 is interface 9 plus the `skills` report kind and `skills_answer`, marked
below: how often each skill was loaded in the last 30 days, and whether every transcript
in the window was read. A caller that reads skill loads loads usage with `interface=10`.
Interface 11 is interface 10 plus the stop's hand-in, marked below: `STOP_ROOT_ENV`,
`hand_in` with `HandIn` and `HandInStep`, and `stop_state` with `StopState`. A caller
that stamps a round folder for a stopped session, or reads a run's hand-in, loads usage
with `interface=11`.
Interface 12 is interface 11 plus the passive job-observation protocol and its launcher
account contract: `begin_job`, `finish_job`, `JobStart`, `JobResult`, `account_home`,
`state_home`, `AccountHome`, `ACCOUNT_ENV`, and `usage_account` on `limits` and `room`.
A caller that selects a usage account or brackets a queued run loads usage with
`interface=12`. Interface 13 is interface 12 plus `STOP_AT_COMMIT_ENV`, the name of the
commit switch's stamp, marked below. A caller that stamps the switch loads usage with
`interface=13`.
Interface 14 adds usage points: `usage_points`, `job_usage_points`, `usage_point_jobs`
and their result types, which now have interface 19's shape.
Interface 15 is interface 14 plus the read-only stored sign-in reads,
marked below: `signin_state`, `signin_states` and `SigninResult`. A caller that reads
account sign-in state loads usage with `interface=15`.
Interface 16 is interface 15 plus the name of the launch's `usage_cli` level stamp,
`CLI_ENV`, and its three words `CLI_OFF`, `CLI_OWN` and `CLI_ALL`, marked below. A caller
that stamps the level loads usage with `interface=16`.
Interface 17 is interface 15 plus `observed_account`, marked below: the account a
launch's own sessions root belongs to. A caller that observes a run under the account
its launch uses loads usage with `interface=17`.
Interface 18 is interface 15 plus `session_estimates` and its `SessionEstimate`, marked
below. A caller that reads which models a session was told have estimated marks loads
usage with `interface=18`.
Interface 19 is interface 15 with the usage points in their present shape: a point is one
percent of one account's window, and a job's cost is the cost tracker's price of its
requests times the window's percent per price. `job_usage_points` takes a job's request
rows, and the results carry used and left points, burn, fill and costs per window. The
fixed token bundle, its constants, the class rates and `NormalizedTokenVector` are gone,
under 14 and 15 as well. A caller that reads usage points loads usage with `interface=19`.
Interface 20 is interface 19 plus `is_mark`, marked below: whether a value is a warning
mark, one of the named marks or a percent mark `<n>%` of the context window, which the
notice's and the crossing's stamps may hold. A caller that reads or stamps a percent mark
loads usage with `interface=20`.
Interface 21 is interface 20 plus the safety limit on context, marked below:
`SAFETY_AT_ENV`, `safety_limit_percent`, `session_safety` and `SessionSafety`. A caller
that stamps the safety limit or reads a session against it loads usage with
`interface=21`.
Interface 22 is interface 15 plus `fetch_unknown_prices` and its `PriceFetch`, marked
below. A caller that has usage fetch the price table for models it lacks loads usage with
`interface=22`.
Interface 23 is interface 19 plus the labels of runs and their groups, marked below:
`group` and `part` on `begin_job`, `label_run` and `RunLabel`, `open_group`,
`close_group`, `group_openings` and `GroupOpening` with `GROUP_FINISHED` and
`GROUP_DROPPED`, and `group_usage_points` with `GroupUsagePoints`, `GroupPartPoints`
and `GroupRun`. A caller that labels a run or reads a group's usage loads usage with
`interface=23`.
Interface 24 is interface 23 plus the guess and the result saved for each opening of a
group and the usual ranges of a repo, marked below: `save_guess`, `save_result`,
`group_records`, `repo_records`, `usual_ranges`, `guess_group`, `held`,
`HELD_STATES`, `week_rates`, `week_figures`, `range_figures`, `usage_record`,
`GroupRecord`, `GroupGuess`, `GroupResult`, `Held`, `RecordEntry`, `UsageRecord`,
`UsualRange`, `UsualRanges`, `WeekFigure` and `WeekRate`. A caller that saves or reads them loads usage with `interface=24`.

Model facts (`moxi_usage.models`):

* `model_facts(model, *, provider=None, at=None)`: a model's price, cache prices, window,
  output limit and tiers (`ModelFacts`), by the lookup ladder over the shipped table, the
  snapshot layer and the config's `[[model]]` rows, with its `Provenance`. `at` is the
  request's own time in epoch seconds, which picks a dated override row's price period.
* `models()`: every row of the table in effect, each with its provenance.
* `context_window(model, reported=None)`: the window the harness reported when it gave
  one, else the table's, else `UNKNOWN`.
* `table()`: the table in effect (`Table`), for a caller that looks up many models.
* `summary(table)`: what a table is made of: its effective date, its row count, each
  layer with its date and rows, the config's `[[model]]` rows, and what was skipped.

Limits (`moxi_usage.limits`):

* `limits(*, harness=None, usage_account=None, now=None, pull=True)`: one `Row` per plan window of
  every harness in `harnesses.LIMITS`, or of one `harness`, at `now` (epoch seconds; None is the clock): its
  state (`fresh`, `reset` or `unavailable`, with a reason), percent used, reset time,
  the age of its reading, counted from the last report of those figures, when the window
  is filling, `full_at`, the time it
  reaches 100% at the recent rate, and, under interface 2, `opened`, when the window
  started (None when the readings cannot say). With `pull`, a Codex reading older than
  `limits.codex_pull_after_s` is refreshed through turns when turns is installed, and
  each harness's usage-command reader runs when its reading is due. Returns
  `Limits`, whose `pull` says what the pull did. What a reading did not say, and every
  fact of a window with no reading, is `UNKNOWN`; the state's reason says which.
* Under interface 5, `readings(harness, limit_id, minutes, *, now=None, env=None)`: one
  window's current period, picked as `limits()` picks its row, from the readings store
  as it is (nothing is created, pruned or pulled), as `Readings`: the newest reading's
  percent and time, the period's readings, when the window reached the newest percent,
  three paces (`Pace`: `recent`, the projection above, run from now; `day` and `window`,
  the rise over the last day and since the window opened, each run forward from the
  newest reading, since no reading says where the window stands after it), and the
  percent an hour that would use what is left by the reset. None when the store holds
  no reading of the window, its row is not `fresh`, or the row comes from a direct Claude
  answer. For Claude the result is also None when turns is absent and
  `limits.pull_claude` is off. Raises ValueError for a harness with no limits.

Spend against a window (`moxi_usage.spend`):

* Under interface 5, `per_percent(harness, limit_id, minutes, *, now=None, env=None)`:
  what a point of one window cost on this machine, as `PerPercent`: the window so far
  over its newest percent (`typical`), the climbs (from a reading to the next at least 3
  points higher, with what the requests between them spent), the climbs that ran at
  the lowest and the highest output a point, each with its own cost a point (`low`,
  `high`, which need two climbs), and what the points left buy at each, in output tokens
  and dollars. Spend is summed only against the harness's main limit, and with an index
  to read; elsewhere every figure is None and the reasons say why. The plan's percent
  counts the whole account and the index this machine alone, and the answer says so.
  None where `readings` answers None.
* Under interface 5, `periods(harness, limit_id, minutes, *, count=13, now=None,
  env=None)`: the last `count` (1 to 53) periods of one window, the current first, cut at
  its start and stepped back by its duration, as `Periods`: each harness's cost, output
  and requests in each period, whole and up to the same elapsed point as the current
  one, so an earlier window compares like with like with this one so far; the last
  percent the store holds of each; each harness's median over the closed periods
  (`usual`, which needs three); and `projected`, true when a period ended before the
  window's oldest stored reading. None where `readings` answers None and when the
  window's start is unknown; ValueError for a `count` outside 1 to 53.

Room (under interface 6; `moxi_usage.limits`, and `windows` from `moxi_usage.windows`):

* `room(harness, rule=None, *, usage_account=None, now=None, pull=True)`: whether `harness` has room under
  a limit rule, as a `Room`. Before marks are considered, a stored `signed-out` read at
  most two hours old has no room, reason `signed-out` (even with no rule); an older
  `signed-out` read or an `unknown` read leaves the limits decision unchanged. Otherwise
  no rule, meaning no marks and no wrap marks, is room, reason `no-rule`. A percent mark
  is over when the used percent is at or past its
  percent, and a pace mark when the used percent is strictly above its line, a reset
  still ahead, however old the reading is. A window that has reset is under. A stale
  reading under its mark, a window with no reading, or a window with no percent, is
  left to the rule's `when_unknown` (`wait` or `go`). `wrap` is true when a wrap mark
  is over, by that same test. `pull` is as in `limits()`. A harness with no reader, or
  a main window its reader does not give, answers `no-reader` and is not an error. A
  mapping whose shape `rule()` refuses raises `RuleError`. A rule may set
  `min_usage_points_left` (0 to 100) and `when_usage_points_unknown` (`wait` or `go`);
  with `work=LABEL` the floor is checked on each plan window of the account, as the
  README's "A floor of usage points" says: reason `usage-points` when the job's
  predicted share would leave a window under it, `usage-points-unknown` when a window
  can't be told, `no-rate` for a floor alone on no window with a rate ever known. The
  `Room` carries `floor_windows` and the deciding `floor_window`.
* `rule(mapping)`: the `Rule` a mapping describes. Raises `RuleError`, naming the key.
* `check_rule(harness, mapping)`: every problem with the rule's shape, and a harness
  with no reader or a main window its reader does not give. It reads no reading.
* `windows(harness)`: the main windows that harness's reader can give (`5h` and `7d`
  for Claude, Codex and Antigravity, `7d` for Muse and Grok), or none when it has no
  reader.

Passive job observations (under interface 12; `moxi_usage.jobs`):

* `begin_job(run_id, entry, harness, usage_account, work, model, started_at)`: record a
  queue run's stable identity, account source-root proof, plan epoch and nearest window
  readings not later than its start, returning a `JobStart` handle. Repeating the same
  call is harmless; changing an immutable fact is refused.
* `finish_job(start, ended_at, outcome, session_id=None)`: durably record the end first,
  index the account's sessions root, join only the exact source session, and copy its
  normalized token vectors and usable window boundaries into the compact job tables.
  The returned `JobResult` names the session and telemetry states and row counts. A
  failed read remains a recorded end and an unavailable or error state; repeating the
  same call retries safely. With no `session_id` there is nothing to join, and no index
  pass runs.

Labels and groups (under interface 23; `moxi_usage.groups`, and `group_usage_points`
from `moxi_usage.points`):

* `begin_job(..., group=None, part=None)`: the run's label, two short texts usage
  stores and does not interpret, given together or not at all: the group the run was
  made for and the run's part in it.
* `label_run(run_id, group, part)`: give a run with no label one, by its id. Returns the
  `RunLabel` (`group`, `part`) the run holds afterwards, its earlier one kept when it
  had one, or None when usage has no record of the run.
* `open_group(group, opened_at)` and `close_group(group, closed_at, *, opened_at=None,
  outcome=GROUP_FINISHED, missing_runs=0)`: record one opening of a group and end it, as
  a `GroupOpening`. A group can be opened again after it closed; a labelled run belongs
  to the opening that was open when it started. `close_group` with an `opened_at` no
  opening has records the whole opening at once. `outcome` is `GROUP_FINISHED` or
  `GROUP_DROPPED`; `missing_runs` is the number of runs made for the group that usage
  has no record of. An exact close replay with no `opened_at` returns the previous
  close even after the group reopens. An opening that would overlap another, and a
  close with other facts for the same opening, raise ValueError. An ended run of an
  open opening is kept past `points.history_days` until the opening closes.
* `group_openings(group)`: every opening of the group on record, oldest first.
* `group_usage_points(group, *, opened_at=None, now=None, env=None)`: what one opening
  used, the newest unless `opened_at` names one, as `GroupUsagePoints`: the whole and
  each part as a `GroupPartPoints` (runs counted, not counted and that started no turn,
  the cost on every window of every account, whether that cost is a lower bound, and
  the part's share of the whole), every run read as a `GroupRun`, and `is_complete` with
  the `reasons` it is not. An opening is complete only when it closed as finished, a run
  of it is counted, none is uncounted or expired and `missing_runs` is 0. Expiry leaves
  the remaining figures as lower bounds. None when the group has no such opening.

Guesses and results (under interface 24; `moxi_usage.usual`):

* `save_guess(group, opened_at, *, repo, guess)`: save a `GroupGuess` (the usual ranges
  as they stood, the whole and one part's, each a `UsualRange` with how many groups it
  rests on, and the label names of the part, `parts`) as the guess of one opening, made
  in `repo`. Saved once, while the opening is open: a guess on record is returned as it
  is, closed or not, and a first guess on a closed opening raises ValueError.
* `save_result(group, *, opened_at=None, repo=None, cloud_checks=0, now=None)`: save
  what a closed opening used as its runs stand now, as a `GroupResult`: the total and
  each part's, the runs counted and not counted, the cloud checks the caller sent that
  left no run record, whether it is complete and the accounts its counted runs ran on.
  Saved once: a result on record is returned as it is. An open opening raises
  ValueError.
* `usual_ranges(repo, *, parts)`: the repo's usual ranges as they stand, the whole and
  that of one part, as `UsualRanges`. `parts` is one label name or several that make
  the part, trimmed, without repeats, in any order; a part's size in an opening is the
  sum over those names. Each range is the 10th to the 90th percentile of the newest 40
  openings of the repo that closed as finished with a complete saved result, and
  unknown (no rough guess) while fewer than 20 are; with how many landed openings were
  looked at, how many of them were left out, how many used had a cloud check and the
  accounts they ran on.
* `guess_group(group, repo, *, opened_at, parts, now=None)`: open the group at
  `opened_at` and save the repo's ranges as they stand as its guess, with the names
  of the part it was made from.
* `held(record)`: how a `GroupRecord`'s result stands against its guess, as `Held`:
  `state` is one of `HELD_STATES`. Only a complete result with a guess whose range is
  known is judged (`is_judged`), by size alone: `inside`, `above` or `below`. An
  incomplete one is `above` when its lower bound is already over the range, else
  `not known`; then `no guess`, `no range` (the guess was saved with no range),
  `dropped` and `no result`.
* `week_rates(*, now=None)`: each account whose weekly window has a rate, as a
  `WeekRate`, with no rate and the reason `rate not steady yet` where its
  conservative rate is more than three times its optimistic one.
* `week_figures(record, rates)` and `range_figures(ranges, rates)`: a record's range
  and result, or a repo's usual range, in points of each account's week as if all of
  it ran there, as `WeekFigure`s: one per account the runs ran on that has a weekly
  rate, the range's ends rounded outward to a tenth, and no values where the rate is
  not steady.
* `usage_record(repo, *, now=None)`: the repo's record of guesses against results, as
  `UsageRecord`: each closed opening as a `RecordEntry` (its record, how it held and
  its figures), oldest first, and over the newest 40 judged how many were inside
  (`share`), with how many landed openings from the oldest of those on were left out
  as incomplete, how many of those were already above, and how many had no guess.
* `group_records(group)` and `repo_records(repo)`: each opening with its repo, guess
  and result (`GroupRecord`), oldest first. The guess and the result are kept in the
  internal size and never shown: their `as_dict` holds no figure of it.

Usage points (under interface 19; `moxi_usage.points`):

* `usage_points(*, usage_account=None, harness=None, window=None, fresh=True,
  pull=True, now=None, env=None)`: every account's windows as `UsagePoints`: the
  provider's percent, reset, age and pace, used and left points, burn per hour, fill
  time and its reason, and the rate's `Calibration`, and the account's least left.
* `job_usage_points(*, rows, usage_account=None, now=None, env=None)`: what one job
  costs on every window of every account, or of one, as `JobUsagePoints`; `rows` are its
  requests with their token classes, exact model, provider, tier and speed.
* `usage_point_jobs(*, work=None, since=None, env=None)`: one `UsagePointProfile` per
  work label and harness, its typical, low and high jobs' costs on every window, what
  keeps them unknown, and the runs read as an audit log, as `UsagePointJobs`.
* Every derived number is a `ProvenancedNumber` (value, provenance labels, uncertainty,
  absent classes); a cost is a `PointBounds` (typical, conservative, optimistic). No
  result carries a weighted size, a rate or a dollar figure.

Launcher account selection (under interface 12; `moxi_usage.client`):

* `account_home(harness, usage_account=None)`: the selected account id, source root and
  non-secret harness-home variable/value. Once the core accounts list has a row of the
  harness, an omitted id selects its default. Before then, a harness with two configured
  usage accounts needs an explicit id. A default account removes the harness-home override.
* `state_home()`: the canonical usage state directory resolved by this process.
* `ACCOUNT_ENV`: the launch stamp that records the selected account id.
* `STATE_HOME_ENV`: the locator for the installation's canonical store, never an account
  selector.

Launch account observation (under interface 17; `moxi_usage.client`):

* `observed_account(harness, *, env=None, launch_env=None)`: the account whose
  configured source root is the one sessions gives `harness` under `launch_env`, the
  environment the harness is started with (None: `env`), as an `AccountHome` with no
  variable and no value; the accounts are read under `env`. None when the root belongs
  to no account or to several, when `launch_env` stamps another account
  (`ACCOUNT_ENV`), and for a harness usage reads no sessions of. It never selects or
  changes a home, and opens no store.

Stored sign-in state (under interface 15; `moxi_usage.signin`):

* `signin_state(usage_account_id, *, now=None, env=None)`: the latest stored sign-in
  state for one account as a `SigninResult`, or None when none is stored. A stored
  `signed-out` read older than two hours counts as `unknown`. Never runs a command or
  creates a store.
* `signin_states(*, harness=None, now=None, env=None)`: every stored sign-in state
  (filtered to `harness` when given), keyed by account id, with the same two-hour rule.

Context (`moxi_usage.context`):

* `context(session_id, *, harness=None, agent_id=None)`: how full a session's context
  is, or one of its agents', from its newest request, as a `Context`: `tokens` (the
  whole prompt), `window` (the one the harness reported, else the model table's) and
  `percent`, each `UNKNOWN` with a `reason` when it cannot be said; `text()` prints
  the line with its denominator. `harness` None asks every session harness, and a
  session more than one holds is not taken: `found` is false, as for a session or agent
  not found, and `reason` names the harnesses. It reads through sessions alone, so it
  works without turns.

The restart point (`moxi_usage.thresholds`):

* `restart_point()`: the measured parameters per model and population, as a
  `RestartPoint`. The measure of past sessions is retired, so `doc` is None, `rows` is
  empty and `problem` says to ask `session_restart_point`.
* `threshold(model, mark, population="main")`: one mark's `Threshold` from that measure,
  unavailable with the same reason; `stamp()`, which changes whenever the model table
  does. Under interface 3, `mark` may be a multiple `<k>x` (k a decimal of at most two
  places, at least 1) besides the named marks, and `cost_multiple(mark)` reads its k,
  None for anything that is not one.

A session's own restart point (`moxi_usage.marks`), under interface 4:

* `session_restart_point(session_id, *, agent_id=None, harness=None)`: the restart point
  of a session, or of one of its agents, worked out live from its own calls as the
  warn-at listener works it out, as a `SessionPoint`: the harness that held it, the file
  read, and `point`, its inputs (S, P, g with the calls it counts, w, r, the restart
  interval) and each named mark's `Threshold`, or unavailable with the reason. A session
  in no harness asked or in more than one, or an agent not among its subagents, has
  `found` false with the reason. `as_dict()` is what `moxi usage restart-point SESSION
  --json` prints.

The warn-at mark (`moxi_usage.marks`; the listener is `moxi_usage.mark`):

* `mark(session_id, *, harness=None)`: the marks in force for the session's notice (a
  line to the model) and its crossing (a call of each `moxi.usage.crossings` handler
  with a `Crossing`, asked again with `is_reminder` true and the crossing's own fields
  when one of the main session's subagents ends while it stands), each mark's live
  threshold for the session, its current
  context and each purpose's state, `armed`, `fired` with when, or `off`, as a
  `MarkState`; its agents' fired notices in `agents`.
* Under interface 9, `fired_purposes(session_id, *, harness=None, env=None)`: the notice
  and queue-stop purpose as typed `PurposeFiring` values, each with its independent
  `fired_at`. A self-relaunch stop is not queue-stop evidence.
* Under interface 9, `session_readers()`: the harnesses whose context, restart point and
  fired purposes usage can read.
* `WARN_AT_ENV` and `CROSSING_AT_ENV`: the names of the launcher's stamps for the notice
  and the crossing. Under interface 3, `STOP_AT_ENV` and `STOP_HANDOFFS_ENV`: the stop's
  mark and the self-relaunch handoff folder. Interface 9 adds `STOP_HANDOFF_ENV` and
  `STOP_WAY_OUT_ENV` for a queue stop's exact hand-off file and purpose.
  Under interface 11, `STOP_ROOT_ENV`: the one round folder a stopped session may also
  write its `.md` notes in. Under interface 13, `STOP_AT_COMMIT_ENV`: the commit switch;
  stamped `1` on a marked launch, the stop latches at the run's first commit after its
  stop mark (`MOXI_USAGE_WARN_AT`).
* Under interface 16, `CLI_ENV` (`moxi_usage.access`): the name of the launcher's stamp
  of a launch's `usage_cli` level, one of `CLI_OFF`, `CLI_OWN` and `CLI_ALL`. `moxi
  usage` reads it before it runs a command: `off` refuses every one, `own` admits only
  those that name the caller's own session, `all` every one. A value it doesn't know reads
  as `off`; a process without it is not limited.
* Under interface 20, `is_mark(value)`: true for one of `MARKS` and for a percent mark
  `<n>%`, n a whole number from 1 to 90 written in ASCII digits with no leading zero,
  false for anything else (`off`, None, a multiple such as `3x`, a number). A percent mark
  in `WARN_AT_ENV` or `CROSSING_AT_ENV` fires at n% of the main session's context window,
  as `context` measures it; an agent's notice then fires at `2x`. `MARKS` stays the three
  named marks.

The safety limit (`moxi_usage.safety`), under interface 21:

* `SAFETY_AT_ENV`: the name of the launcher's stamp of the safety limit, a percent mark
  `<n>%`. A stamped main session is told once per rise past n% of its window, as a
  percent mark measures it, in one line that says how it hands off; a subagent never.
* `safety_limit_percent(*, env=None)`: this machine's `marks.safety_limit_percent`, a
  whole percent from 1 to 80, or 0 for no limit. Raises `moxi.config.ConfigError` when
  usage's config can't be read or holds a value outside 0 to 80.
* `session_safety(session_id, *, harness=None, env=None)`: a session's context against
  the safety limit `env` stamps, read from outside it under `env` and `harness`, as
  `SessionSafety`: `limit_percent` (n), `tokens`, `window` and `percent` on the window the
  listener uses with its `words` when borrowed or assumed, `is_past_lead` at or past n +
  10, `rise` (the UTC time the safety was last armed, from the session's marks file;
  `cycle-<n>`, the fold's cycle, only past n + 10 where the file holds none), `told` (in
  this rise; None with no file), `told_percent` and `reason`. None when `env` holds no
  safety stamp. It creates and changes nothing.

Estimated marks (`moxi_usage.estimates`), under interface 18:

* `session_estimates(session_id, *, harness=None, env=None)`: the models the warn-at
  listener told the session have estimated marks, oldest first, from the session's marks
  file, found as `mark` finds it, each a `SessionEstimate`: `model` (its base id), `row`,
  the table row its marks went by (None for the standing ratios), `provider` (None when
  not known), `at`, when it was told, and `words`, `estimated from <row>; <how the real
  numbers get in>` as they stand now. A model the table in effect prices now is left
  out. No file, or none told, is an empty list. It creates and changes nothing.

The price fetch for unknown models (`moxi_usage.prices`), under interface 22:

* `fetch_unknown_prices(model_ids, *, fetcher=None, now=None, env=None)`: with config
  `prices.fetch_unknown` on (it ships off), fetch the price table as `moxi usage prices
  update` does for those of `model_ids` the table in effect can't price, each at most
  once a day: the try is kept in `STATE/usage/price-fetches.json`, under a lock, before
  the fetch, and one fetch counts for every model asked about. The fetch and its
  conversion end after 60 s in all, and write nothing past it. The answer is a
  `PriceFetch`: `state` (`off`, `nothing`, `not-due`, `busy`, `fetched`, `failed` or
  `refused`), `asked`, `tried`, `priced`, `lacking`, `reason`, `update`, and `text()`,
  the fetch in one line. A failed or refused fetch changes nothing; it raises neither
  for a failed fetch nor for an unreadable config.

The stop's hand-in (`moxi_usage.stop`), under interface 11:

* `hand_in(session_id, *, harness, stamps=None, cwd=None, record_path=None, env=None,
  session_roots=None)`: the hand-in steps the run's record shows, as `HandIn`: each
  `HandInStep` (a call the stop would let a stopped run make, read by the stop's own
  allowlist with the run's hand-in roots from `stamps` and its commands) with its start,
  its end when the record holds its result, and its own limit in seconds when its words
  name one (a `timeout` duration, `moxi rounds check`'s `--timeout-s`, else 3600 s for
  the check); `open_steps` and `last_end`. A `Read`, `Skill`, `ToolSearch` or a call the
  stop would refuse is no step. `seen` is false, with the reason, for a harness whose
  tool names the allowlist doesn't know, a record with no tool calls, or one none of
  whose calls the allowlist knows by name: the caller can't tell a run's hand-in there.
* `stop_state(session_id, *, harness, stamps=None, record_path=None, env=None,
  session_roots=None)`: whether the run has passed its stop mark, as `StopState`:
  `latched` (its stop's latch is written), `past_mark` (latched, or the record holds a
  request at or past the stop mark, the `MOXI_USAGE_WARN_AT` mark `stamps` gives, in
  tokens at the session's own restart point), the newest context and the mark's tokens.

Reports (`moxi_usage.reports`):

* `report(kind, *, since=None, until=None, harness=None, project=None, model=None,
  tz=None, fresh=True, session=None, by=None, agent=None, folder=None)`: tokens and
  cost from the token index, `kind` one of `KINDS` (`daily`, `monthly`, `sessions`,
  `models`, `projects`, `session`, `terms`, `requests`), as a `Report`. With `fresh` the
  index's pass runs first. `tz` is the zone days are cut in, the shown zone when None.
  Under interface 2, `work_dir` is a folder's whole path and keeps the files whose `cwd`
  it is, whatever project key they carry, and the `projects` kind with `by="folder"`
  groups by `cwd` alone. `project` and `work_dir` each take one key or a sequence of
  them, and keep the files any of them matches.
  Cost is worked out when the report runs; tokens the table cannot price are counted in
  `unpriced_tokens`, never as $0. The `session` kind is one session, the one `session` names (an id a `sessions`
  row gives, with `harness` to tell two harnesses apart), by agent and model; it needs
  `session`. The `terms` kind prints every term of each cost, by `model` (the default),
  `day`, `month` or, with `session`, `agent` (`by`): each row's price groups with each
  token class's tokens, price and dollars, and its cost split by class and price tier;
  `session` alone narrows it to one session. Under interface 2 its total carries
  `saving`, what caching saved over the answer: an estimate, the same tokens with no
  cache at the same prices, as `{input_tokens, read_tokens, reads_at_input, reads_cost,
  write_extra, saved}`; None when the answer holds no cache read, and when a group that
  holds cache reads or writes is unpriced or lacks a price the sums need. The `requests` kind is one row per request
  of one session's agent (`session`, which it needs, and `agent`, `main` by default):
  its tokens by class, cost and its split, its context against the model's window, its
  turn, and the agent's compactions placed between the rows. A keyword a kind does not
  read is refused, so an unfiltered answer is never read as a filtered one.
  The kind `status` is the index itself: one row per lane with its state, files,
  excluded, held and duplicate counts, and the last pass and schema version in `total`;
  it takes only `harness`.
* Under interface 10, the kind `skills` (`moxi_usage.skills`): the skill loads of the
  last 30 days, today included, in `tz`, counted once per harness, main session, agent,
  turn and skill name. It takes only `tz` and `fresh`. Its rows are one per harness,
  skill name, folder and mechanism (`via`): `harness`, `name`, `dir` (the folder the
  harness loaded from, `\\` as `/`, no trailing `/`, lower-cased after a drive letter;
  None where the record gave none), `via`, `counts` (one per day), `loads`, `last_at` and
  `in` (indexes into the main sessions). Its `total` holds `days`, `sessions` (each
  `{harness, session}`), `harnesses` (those whose loads it counts), `loads`,
  `complete`, `missing` (what was not read, by code: `index`, `root`, `held`, `unread`, `old`,
  `compressed`, `kept`, `archived`, and `unsure`, the records it left out because it could
  not tell them, which alone leaves `complete` true) and `last_pass`.
  `skills_answer(report)` gives it as one object, `{tz, days, rows, sessions, harnesses,
  complete, missing, last_pass}`, what `moxi usage skills --json` prints.
* Under interface 5, `session_resume(session, *, harness=None, env=None)`: what a cold
  resume of a session would pay to write its context to the cache again, as `Resume`:
  the context's tokens (the whole prompt of the newest request of the session's main
  file) at the cache-write price of that request's model, at its time and in its tier.
  `write` is `1h`, the 1-hour price, when the 1-hour part of the main file's cache
  writes is more than half of them, else `5m`; `dollars` is None with a `reason` when
  the model has no such price. It reads the index as it is, with no pass. `harness`
  None finds the one harness that holds the session. None when the index holds no
  context for the session.

`UNKNOWN` is sessions' sentinel: a fact the table does not know. It is neither None nor
0, and refuses to be read as true or false, so an unknown price never turns into $0.
Every result has `as_dict()` for JSON, where an unknown fact is left out and named in the
object's `"unknown"` list.

Every name is imported on first use, so importing this module costs next to nothing.
"""

from __future__ import annotations

import importlib
from typing import Any

#: Each name's home module, under this package; `UNKNOWN` is sessions'.
_HOMES: dict[str, str] = {
    **dict.fromkeys(("model_facts", "models", "context_window", "table", "summary",
                     "ModelFacts", "Provenance", "Table", "STEPS"), "models"),
    **dict.fromkeys(("limits", "Limits", "Row", "Pull", "readings", "Readings", "Pace",
                     "room", "Room", "WindowRoom", "check_rule", "rule", "Rule",
                     "LimitMark", "RuleError"), "limits"),
    **dict.fromkeys(("windows",), "windows"),
    **dict.fromkeys(("report", "Report", "ReportError", "KINDS", "session_resume", "Resume",
                     "skills_answer"), "reports"),
    **dict.fromkeys(("context", "Context"), "context"),
    **dict.fromkeys(("per_percent", "PerPercent", "periods", "Periods"), "spend"),
    **dict.fromkeys(("restart_point", "RestartPoint", "threshold", "Threshold", "stamp",
                     "MARKS"), "thresholds"),
    **dict.fromkeys((
        "FiredPurposes",
        "MarkState",
        "PurposeFiring",
        "PurposeState",
        "SessionPoint",
        "fired_purposes",
        "mark",
        "session_readers",
        "session_restart_point",
    ), "marks"),
    **dict.fromkeys((
        "CROSSING_AT_ENV",
        "QUEUE_STOP_WAY_OUT",
        "SAFETY_AT_ENV",
        "STOP_AT_ENV",
        "STOP_HANDOFF_ENV",
        "STOP_HANDOFFS_ENV",
        "STOP_WAY_OUT_ENV",
        "WARN_AT_ENV",
    ), "mark"),
    **dict.fromkeys(("cost_multiple", "is_mark"), "thresholds"),
    **dict.fromkeys(("begin_job", "finish_job", "JobStart", "JobResult"), "jobs"),
    **dict.fromkeys((
        "GROUP_DROPPED",
        "GROUP_FINISHED",
        "GroupOpening",
        "RunLabel",
        "close_group",
        "group_openings",
        "label_run",
        "open_group",
    ), "groups"),
    **dict.fromkeys((
        "Calibration",
        "GroupPartPoints",
        "GroupRun",
        "GroupUsagePoints",
        "JobUsagePoints",
        "PointBounds",
        "ProfileCost",
        "ProvenancedNumber",
        "UsageAccountPoints",
        "UsagePointJobs",
        "UsagePointProfile",
        "UsagePoints",
        "UsageWindowPoints",
        "WeekRate",
        "WindowCost",
        "group_usage_points",
        "job_usage_points",
        "usage_point_jobs",
        "usage_points",
        "week_rates",
    ), "points"),
    **dict.fromkeys((
        "GroupGuess",
        "GroupRecord",
        "GroupResult",
        "HELD_STATES",
        "Held",
        "RecordEntry",
        "UsageRecord",
        "UsualRange",
        "UsualRanges",
        "WeekFigure",
        "group_records",
        "guess_group",
        "held",
        "range_figures",
        "repo_records",
        "save_guess",
        "save_result",
        "usage_record",
        "usual_ranges",
        "week_figures",
    ), "usual"),
    **dict.fromkeys(("account_home", "state_home", "AccountHome", "ACCOUNT_ENV",
                     "STATE_HOME_ENV"), "client"),
    "observed_account": "client",
    **dict.fromkeys(("signin_state", "signin_states", "SigninResult"), "signin"),
    **dict.fromkeys(("CLI_ALL", "CLI_ENV", "CLI_OFF", "CLI_OWN"), "access"),
    **dict.fromkeys(("session_estimates", "SessionEstimate"), "estimates"),
    **dict.fromkeys(("fetch_unknown_prices", "PriceFetch"), "prices"),
    **dict.fromkeys(("SessionSafety", "safety_limit_percent", "session_safety"), "safety"),
    **dict.fromkeys((
        "HandIn",
        "HandInStep",
        "STOP_AT_COMMIT_ENV",
        "STOP_ROOT_ENV",
        "StopState",
        "hand_in",
        "stop_state",
    ), "stop"),
    "Crossing": "mark",
}

__all__ = [*_HOMES, "STATE_HOME_ENV", "UNKNOWN"]


#: Names whose attribute in their home module differs from their public API name.
_ALIASES: dict[str, str] = {
    "GROUP_DROPPED": "DROPPED",
    "GROUP_FINISHED": "FINISHED",
    "SigninResult": "Result",
    "signin_state": "state_of",
    "signin_states": "stored_all",
}


def __getattr__(name: str) -> Any:
    if name == "UNKNOWN":
        from moxi_sessions.api import UNKNOWN

        unknown_value = UNKNOWN
    else:
        home = _HOMES.get(name)
        if home is None:
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
        attr = _ALIASES.get(name, name)
        unknown_value = getattr(importlib.import_module(f"{__package__}.{home}"), attr)
    globals()[name] = unknown_value              # later lookups find it without coming here
    return unknown_value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
