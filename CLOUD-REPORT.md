# Cloud report: launcher seat names

Start commit: `70bf32a6adc089b9177c0de19c17b4896c8c8833` (reachable from the newest
`origin/ci/queue-*` branches). Branch: `claude/cloud-hn-b2-launcher-seat-names`.

The start commit had none of this work (no `seat_names`, `SeatName`, `seat_name`,
`from_page` or `seat-name` code), so all of it is built here. Nothing there stands against
it.

## What was built, file by file (packages/launcher)

- `src/moxi_launcher/seat_names.py` (new): `SeatName` (frozen dataclass: `seats`,
  `launched_as`, `launched_name`); `seats_taking(found, qualified)`, the seat presets whose
  `identity`, qualified in the scope a launch of it binds (`agent_names.launch_scope` with
  `[defaults]`), is the qualified name; `seat_name(name, scope, request_id, *, timeout_s,
  env)`, the read (presets first, then `store.reading` and `store.get`); `is_agent(env)`,
  the one public test of an agent's process (`moxi.terminal.agent()` names a harness, or
  `QUEUE_RUN_ENV` not empty); `SeatNameTaken`, a `Refused` with code `seat-name`, row
  `identity`; and `refusal(request, resolved, caller, *, env)`, the launch check asking
  the five questions in order (typed, a seat's, not through that seat, not Home/replay/
  child, an agent's), the agent test last.
- `src/moxi_launcher/api.py`: `LaunchRequest.from_page: bool = False`; `_check` takes the
  request (keyword `request=`, plus `env=`) and gives the seat refusal in place of comms'
  identity ask, so comms is not asked when it refuses; `launch` and `check` pass both;
  `SeatName` alias and `seat_name(name, scope=None, request_id=None, *, timeout_s=1.0)`;
  `SeatName` and `seat_name` in `__all__` (sorted); the module docstring's list line and two
  paragraphs (interface 10, and the check); `check`'s docstring names the new refusal;
  `from . import seat_names` in the sorted import block.
- `src/moxi_launcher/identity.py`: the `reserved` hint reads `pick another identity: no
  session binds this name`; the table's `reserved` row reads `a send-only name, or one
  comms holds for a module`.
- `src/moxi_launcher/module.py`: `INTERFACES` is 1 to 8 and 10; the comment says what
  interface 10 adds and that this version offers no interface 9.
- `src/moxi_launcher/pagehandlers.py`: `launch_request` sets `from_page=True` (the
  preview, a recent launch and the ticketed launch all go through it).
- `src/moxi_launcher/job.py`: `launch_request` sets `from_page=True`.
- `README.md`: a paragraph "A seat's name typed by an agent" just before "Project preset
  agent names" (what is refused, the two printed lines, what is never refused), and the
  interface 10 paragraph after interface 7's paragraphs.
- `CHANGELOG.md`: one new bullet first under `## Unreleased`; no other line changed.
- `tests/test_seat_names.py` (new), `tests/test_module.py`, `tests/test_page_launch.py`
  (tests below), and `tests/test_kind.py` (one line: its pinned interface set gains 10).

No setting, table, environment variable or command-line flag is added; Home's copied
command is unchanged. Nothing outside packages/launcher changed.

## Tests added and what each proves

tests/test_seat_names.py (39 tests):
- the read: `a_name_no_seat_takes_answers_none_and_opens_no_log` (None, and no launch log
  is made); `a_project_presets_drawn_name_is_no_seats_name`; `a_seat_that_sets_no_identity_
  takes_no_name`; `no_request_id_reads_unlaunched` (None and ""); `an_id_with_no_log_or_no_
  row_reads_unknown`; `the_launch_that_took_the_name_reads_same`; `a_launch_under_another_
  name_reads_other_with_that_name` (`builder@team`); `a_launch_that_took_no_name_reads_
  other_with_none`; `a_scoped_seats_name_is_its_name_in_its_scope_only` (also the
  `name@scope` form); `two_seats_with_one_name_are_both_named`; `a_seat_in_the_global_
  scope_is_its_bare_name[preset|defaults]` (scope None, "", `global`, and `planner@global`
  all read `same`); `a_broken_presets_file_raises_config_error`; `a_busy_log_raises_busy`
  (a stand-in `store.reading` raising `Busy`); `a_log_a_newer_launcher_wrote_raises_store_
  too_new`; `interface_10_offers_the_read`.
- the check: `an_agents_launch_typing_a_seats_name_is_refused` (`launch`: the message and
  hint, exit 3, row `identity`, no row and no run folder, comms not asked);
  `check_lists_the_refusal_alone_and_asks_comms_nothing`; `the_refusal_names_the_qualified_
  name_and_the_first_seat` (`builder@team`, seat `architect` before `builder`);
  `the_cli_prints_the_refusal_in_order_and_exits_3`; `the_queue_stamp_on_a_command_job_
  makes_the_process_an_agents` (no harness above, stamp set: refused; stamp empty: not);
  `a_name_in_another_scope_is_not_the_seats`; `an_agents_launch_through_the_seat_goes_
  through`; `a_launch_through_one_seat_typing_anothers_name_is_refused`;
  `a_name_a_preset_or_defaults_gives_goes_through`; `a_project_preset_that_draws_a_seats_
  name_goes_through` (drawn `planner-lead`, a seat's name, source `filled`);
  `a_persons_launch_goes_through`; `the_command_home_copies_goes_through_for_a_person` (the
  words `pagehandlers.launch_request` gives, run through `cli.main`);
  `a_process_whose_walk_cant_go_on_is_a_persons` (the core's real agent test, over a run
  whose process has ended); `a_replay_an_agent_makes_is_not_refused[relaunch|resume|
  restore|fork]`; `a_child_launch_is_not_refused`; `a_queue_run_under_a_seats_name_is_not_
  refused` (the tick's request shape, with the queue's stamp set and an agent above);
  `a_queue_job_types_no_identity` (`queue.TYPED_ROWS` holds no `identity` or `scope`);
  `a_launch_asked_on_home_is_not_refused`; `the_agent_is_asked_only_when_every_earlier_
  question_answers_yes` (call counts 0, then 1); `a_broken_presets_file_adds_no_refusal_of_
  the_check`.
- The core's agent test names no harness inside a test run, so the tests stand in for its
  answer (`terminal.agent` monkeypatched), as asked.

tests/test_module.py: `the_launcher_offers_a_seats_name_on_interface_10_and_not_9_or_11`
(10 loads with `seat_name`, 9 and 11 don't); the interface-7 test's set reads 1-8 and 10.

tests/test_page_launch.py (6 cases, each as a person and as an agent: a harness above the
page server and the job, and the queue's stamp): `a_launch_from_home_under_a_seats_name_
goes_through[project|agent-home]` (preview with no refusal, the ticketed launch, and the
job's request through `job.run_request` meeting no refusal); `a_recent_launch_under_a_
seats_name_goes_through` (a stored launch handed back by `request_of`, previewed and
launched again). A mutation check (dropping `from_page` from the check) fails the agent
cases, so the tests hold the field's effect.

## Suites run (as user `builder`, umask 022, UV_PYTHON=3.12)

- packages/launcher, whole suite (`pytest -q -n 4`), final tree: 10396 passed, 1 skipped,
  1 failed, 250 s. The failure is
  `test_folder_trust.py::test_a_relative_paths_worktree_opened_through_a_symlink_gets_rules`:
  `git worktree add --relative-paths` exits 129 on this sandbox's git 2.43.0 (the known
  older-git failure). An earlier whole-suite run before two fixes had 4 failures: that same
  one, `test_kind.py` (pinned interface set, now updated), and `test_contract.py` /
  `test_page.py::test_the_launcher_works_without_the_ui` (my test imported the core's
  private `moxi.terminal._view`; it now uses no private name).
- packages/launcher browser tests (`pytest -m browser -n 4`, with a
  `PLAYWRIGHT_BROWSERS_PATH` folder of symlinks naming build 1248 for the installed 1243):
  311 passed, 678 s. Three fake-harness processes (`fake-harness/bin/claude plugin list
  --json`, under `test_a_past_slot_session_resum*` and `fake-harness2`) were left running
  after that run by existing browser tests; they were stopped by pid. Not from tests
  added here.
- Five runs under `-n 2` of `tests/test_seat_names.py` and the matching page tests
  (`-k seat`, 349 tests, one test starts a process): 349 passed each time (15.9 s,
  4.1 s, 3.9 s, 4.3 s, 4.0 s).
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames,
  release, pronouns, machine, times, reads pass).
- `uv run --locked moxi-dev check --only lint`: exit 1 only for deptry's known `_wmi`
  finding in packages/moxi-dev/tests/test_kit.py; the launcher's contracts and both deptry
  scans pass.

## The real run (this sandbox)

HOME, MOXI_HOME and every XDG folder in a fresh temporary folder; presets file with
`[seat.planner] harness = "claude" identity = "planner"`; a stand-in shell script named
`claude` first on PATH. The shell I work in is a coding agent's: `moxi.terminal.agent()`
printed `claude`, so no queue stamp was set. Printed (temporary paths shortened to
`<tmp>`):

    terminal.agent(): claude
    comms available: True
    --- moxi launcher run --identity planner
    moxi launcher run: planner is the name of seat planner [seat-name]
    hint: launch it with: moxi launcher run --seat planner, or pick another name
    exit: 3
    launch log exists: False
    --- moxi launcher run --seat planner
    moxi launcher run: the comms daemon can't be asked about identity planner: comms offline: <tmp>/moxi/runtime/comms/daemon.sock: nothing is serving at <tmp>/moxi/runtime/comms/daemon.sock: No such file or directory [try-again]
    hint: try again once the comms daemon runs; moxi doctor shows what is wrong with comms
    exit: 75
    --- api.check of both
    {'typed': {'identity': 'planner', ...}} -> [('seat-name', 'planner is the name of seat planner')]
    {'seat': 'planner', ...} -> [('try-again', "the comms daemon can't be asked about identity planner: comms offline: ...")]

The `--seat planner` launch gets past the seat check and is stopped by comms' own
offline-daemon refusal (no comms daemon runs in that private home); `api.check` shows
that refusal is comms', not `seat-name`.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from
70bf32a6adc089b9177c0de19c17b4896c8c8833 .`: exit 0, no output beyond uv's own
deprecation notices about this sandbox's TLS setting. My own read of `git diff
70bf32a6a..HEAD` found no home path, machine name, user name, token or key.

## Decisions (where the design was silent)

- `SeatName` carries `launched_name` (minor; forecloses nothing): a caller can say under
  which name the session was launched without a second read.
- An empty `request_id` counts as none given (`unlaunched`); no launch log reads
  `unknown` (minor).
- Where several seats take the name, the refusal names the first in sorted order (minor).
- The refusal's code is `seat-name`, and it is given in place of comms' identity ask, so
  comms is not asked and only one refusal of the name is given (minor).
- A launch through one seat that types another seat's name counts as not going through
  that other seat, and is refused (minor).
- A launch from another machine (`request.remote`) gets the same five questions, nothing
  added (minor).
- `_check` takes the request as a keyword-only `request=None` (with `env=None`) rather
  than a new first positional parameter, so its existing direct callers in
  `tests/test_replay.py` (`api._check(replayed, {})`) stay unchanged; with no request the
  seat check is not asked (minor; forecloses nothing).
- `seat_names.seat_name` also takes `env=` (keyword) for the other module's tests and the
  check; `api.seat_name` keeps exactly the asked signature (minor).
- A replay's resolved values carry no sources, so question (a) already lets it through;
  question (d) is still tested on its own (minor).

## Owed by the lead

- Windows and macOS runs of: `tests/test_seat_names.py`, `tests/test_page_launch.py`,
  `tests/test_module.py`, `tests/test_kind.py`. Nothing in them depends on Linux (no
  paths, no `/proc`; the walk test uses `sys.executable` and the core's own view).
- The same two launches (`moxi launcher run --identity planner` and `--seat planner`) from
  a real signed-in agent session, in a private Moxi home.

## Deploy steps

None: no setting, store migration or config change.

## Before the local checks

- Two other open branches change module.py, api.py, README.md and CHANGELOG.md of this
  package; each change here is small and in one place (the `INTERFACES` line and its
  comment, the docstring list line and paragraph, the README paragraph after interface
  7's, one CHANGELOG bullet). The interface-9 branch will meet the `INTERFACES` line and
  `tests/test_module.py`'s and `tests/test_kind.py`'s pinned sets.
- Run the packages/launcher suite in place (its conftest arms the test fence).
