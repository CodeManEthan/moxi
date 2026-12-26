effort: high

# Launch row `steered_by` and a launch's lead

Start commit: 81614b35cde2a56167e0268e92c90a6772576f75 ("Merge branch
'running-read-live-rows'"). Branch: claude/cloud-steer-b3-launch-row. Build
commit: b6f99cc2ad880567bdb265535d799d9af20757a1 (one commit, packages/launcher
only, no versions changed).

## What was built, file by file

- `src/moxi_launcher/catalog/launcher.toml`: new row `[steered_by]` after
  `[takes_policy_directors]`: enum anyone | director | nobody, default "" (unset),
  requires comms, fork drop, group seat, sub Comms, label "Who may steer it",
  shown_with comms. It may stand in `[defaults]` and in a seat. It is not a
  per-seat-only key.
- `src/moxi_launcher/catalog.py`: `STEERED_BY` name.
- `src/moxi_launcher/presets.py`: the warning for a launch without an identity
  now covers steered_by, alongside director and scope. New
  `comms_steered_by(api)` reads comms' `STEERED_BY_WRAPPERS`, or gives an empty
  set for an older comms. The module text says this.
- `src/moxi_launcher/compose/common.py`: `Context` gains `comms_steered_by` and
  `lead`. `director_words(values, ctx, *, wrapper)` composes after the
  directors' flags: `--steered-by VALUE` where it is set, and where no director
  is declared, `--lead NAME` or `--lead=`. For a wrapper the installed comms
  can't steer: unset and director compose as today, and anyone or nobody raise
  NotYet on row steered_by with the hint "upgrade moxi-comms, or leave
  steered_by out". New `steering_warning`: director on such a comms warns
  "steered_by director is not applied: anyone can steer this session until
  moxi-comms is upgraded".
- `src/moxi_launcher/compose/__init__.py`: `context()` and `build()` take
  `lead`, read comms' wrappers only for a launch with a comms name, and
  `compose()` adds the warning.
- `compose/acp.py`, `claude.py`, `codex.py`, `opencode.py`, `pi.py`, `plain.py`
  (terminal): each passes its wrapper word to `director_words`. Each module
  text shows `[--steered-by WHO] [--lead NAME | --lead=]`.
- `src/moxi_launcher/lead.py` (new): `find(request, resolved, *, env, comms)`
  covers each case:
  - no comms name: none, and nothing is asked;
  - a replay without fork_of: the recorded lead;
  - a declared director: none;
  - queued: the name the job notifies, through `notified`; its own name or a
    name comms rejects gives none, and `caller_identity` is never asked;
  - from the page or remote: none, and nothing is asked;
  - anything else: `caller_identity` over the asking process's env.
  
  Any error gives none, so finding the lead never fails a launch. The file also
  holds `recorded`, `proven`, `notified` and `comms_name` (moved here from
  watch).
- `src/moxi_launcher/watch.py`: `safety_recipients` uses `lead.notified`, so
  the queue and the watch judge a notified name the same way. The said lines
  are unchanged.
- `src/moxi_launcher/tick.py`: a run's launch request carries `notify` from its
  job.
- `src/moxi_launcher/api.py`:
  - `LaunchRequest.notify` is new.
  - The lead is found once in launch and in preview, after the rows are
    resolved, and passed to compose.
  - It is recorded under the values key `lead`, which is in `_NOT_REPLAYED`.
  - `Replayed.lead` brings it back for a relaunch or resume. A fork finds its
    own.
  - The module text has a new "A launch's lead" paragraph.
- `README.md`: new paragraphs "Who may steer it" and "Who leads it", a table
  for older comms, and updated text for the fork drop list, the terminal and
  ACP wrapper lines, and the wrapper paragraph.
- `CHANGELOG.md`: one entry at the top of Unreleased.

## Tests added and what each proves

`tests/test_steered_by.py` (20 functions, 83 cases):

- `test_the_row_is_an_enum_of_three_unset_by_default_beside_the_directors`:
  the row's shape, place and label.
- `test_the_typed_flag_comes_from_the_row`: the typed flag comes from the row.
- `test_each_later_layer_wins`: precedence of defaults, then seat, then typed.
- `test_a_project_preset_sets_it_over_the_defaults`: a project preset sets it
  over the defaults.
- `test_a_value_that_is_none_of_the_three_is_refused_in_each_place`: a bad
  value is refused in defaults, a seat and a project.
- `test_without_comms_the_row_needs_its_module`: without comms, the row needs
  its module.
- `test_a_launch_without_an_identity_that_chose_it_is_warned_as_director_and_scope_are`:
  a launch without an identity is warned for steered_by, as for director and
  scope.
- `test_the_settings_pages_launch_defaults_take_it_and_refuse_a_fourth_value`:
  the Settings table takes it and refuses a fourth value.
- `test_the_queue_takes_it_from_the_preset_or_the_defaults_only`: the queue's
  typed rows are unchanged.
- `test_the_flags_stand_after_the_directors_and_before_the_wrappers_own`
  (x6): the flags stand after the directors and before the wrapper's own
  flags, in each wrapper.
- `test_an_unset_row_passes_no_steered_by_and_still_the_lead`: an unset row
  passes no `--steered-by` and still passes the lead.
- `test_a_launch_that_declares_a_director_passes_no_lead`: a declared director
  means no lead is passed.
- `test_a_lead_lies_in_the_values_of_no_composition`: the lead is never in a
  composition's values.
- `test_comms_own_wrapper_parses_the_composed_line`: each real comms wrapper
  parser accepts the composed line, and `session.lead_for` reads `--lead=` as
  nobody.
- `test_an_older_comms_composes_unset_and_director_as_today`: unset and
  director compose as today, with the warning, where comms has no name for the
  wrapper or lacks it.
- `test_an_older_comms_refuses_anyone_and_nobody`: such a comms refuses anyone
  and nobody, with the row and the hint.
- `test_the_wrappers_that_take_the_flags_are_read_from_comms`: the probe's
  cases.
- `test_the_context_reads_them_only_for_a_launch_with_a_comms_name`: comms'
  wrappers are read only for a launch with a comms name.
- `test_a_launch_with_no_comms_name_is_composed_as_today`: a launch without a
  comms name is composed as today.
- `test_a_named_grok_launch_without_comms_installed_is_refused_as_before`: that
  launch is refused as before.

`tests/test_lead.py` (23 functions, 30 cases):

- `test_a_launch_typed_in_an_agents_session_names_that_agent_with_its_scope`:
  a launch typed in an agent's session names that agent with its scope.
- `test_a_launch_in_a_persons_terminal_has_no_lead`: a launch in a person's
  terminal composes `--lead=`.
- `test_an_env_that_only_claims_a_name_proves_none`: an env that only claims a
  name proves none, through the real comms.
- `test_a_proof_that_raises_gives_none_and_the_launch_goes_on`: a proof that
  raises gives none, and the launch goes on.
- `test_a_comms_without_the_proof_gives_none`: a comms without
  `caller_identity` gives none.
- `test_a_launch_with_no_comms_name_asks_nothing`: a launch without a comms
  name asks nothing.
- `test_a_declared_director_gives_no_lead_asks_nothing_and_records_nothing`:
  a declared director gives no lead, asks nothing and records nothing.
- `test_a_machine_wide_director_alone_leaves_the_lead_there`: a policy director
  alone keeps the lead, with takes_policy_directors true and false.
- `test_a_queued_run_is_led_by_the_name_its_job_notifies`: a queued run is led
  by the name its job notifies; its own name and a non-name give none, and
  nothing is asked.
- `test_the_queue_and_the_watch_judge_a_notified_name_alike`: the queue and the
  watch judge a notified name the same way.
- `test_a_queued_launch_records_its_notified_lead`: a queued launch records its
  notified lead.
- `test_a_launch_from_the_page_has_none_and_asks_nothing`: a launch from the
  page has none and asks nothing.
- `test_a_launch_asked_from_another_machine_has_none_and_asks_nothing`: the
  same for a remote launch, through preview.
- `test_a_relaunch_and_a_resume_by_another_agent_keep_the_recorded_lead`: a
  relaunch or resume by another agent keeps the recorded lead.
- `test_a_relaunch_of_a_launch_recorded_before_the_lead_has_none`: a launch
  recorded before this change relaunches with `--lead=` and no `--steered-by`.
- `test_an_older_comms_records_the_lead_for_a_relaunch_after_an_update`: an
  older comms records the lead, and a relaunch after an update passes it.
- `test_an_older_comms_refuses_a_replay_of_nobody_with_nothing_started`: an
  older comms refuses a replay of nobody, and nothing starts.
- `test_a_fork_made_by_another_agent_is_led_by_it_and_takes_no_steered_by`: a
  fork made by another agent is led by it and takes no steered_by.
- `test_a_fork_from_a_persons_terminal_has_no_lead`: a fork from a person's
  terminal has no lead.
- `test_a_child_with_a_comms_name_is_led_where_it_can_be_proven`: a child is
  led where its lead can be proven, and has none otherwise.
- `test_preview_and_launch_compose_the_same_flags`: preview and launch compose
  the same flags.
- `test_the_base_reuse_comparison_takes_steered_by_and_not_the_lead`: the
  comparison rows include steered_by and not the lead.
- `test_the_lead_has_no_directors_right_or_notice`: the lead gets no director's
  right or notice.

Added to existing files:

- `test_tick.py::test_a_run_carries_the_name_its_job_notifies_as_its_lead`: a
  run carries the name its job notifies as its lead.
- `test_round_step.py::test_a_steps_run_is_led_by_the_steps_lead`: a step's run
  is led by the step's lead.
- `test_page_last.py::test_a_card_fills_who_may_steer_it_as_the_directors_and_never_the_lead`:
  a card fills who may steer it, as it does the directors, and never the lead.
- `test_page_launch.py::test_who_may_steer_it_round_trips_through_the_form`:
  the value round-trips through the form.
- `test_browser_home_sheet.py::test_a_seats_sheet_draws_who_may_steer_it_beside_the_directors_and_saves_it`:
  a seat's sheet draws who may steer it beside the directors and saves it.

## Tests whose claim changed

None was removed, loosened or skipped. These changed because the new row or
field made them untrue:

- `test_catalog.py`: `LAUNCHER_ROWS`, `FORK_DROPPED` and the requires-comms
  cases add steered_by.
- `test_catalog_panel.py`: the seat/Comms set, `LABELS` and the shown_with map
  add steered_by.
- `test_page.py`: `ACP_ROWS` and the Antigravity row set add steered_by.
- `test_page_last.py`: three stand-ins for `api._recorded` take `**_`, because
  it now has a `lead` keyword.
- `test_queue_foreground.py`: the fake job in `_job` gains `notify=None`.
  `tick.launch_request` now reads `job.notify`.

## Suites

From packages/launcher I ran `uv run --locked --all-packages pytest -n 4` over
the whole suite in 20 parts of 12 files each, 533 s wall in all. Results:
13,896 passed, 2 failed and 10 skipped.

- The 2 failures were in `test_queue_foreground` (the fake job had no
  `notify`). After the fix that file passed 36 of 36, and its part passed 624.
  The non-browser total is therefore 13,898 passed and 10 skipped.
- Browser tests (`-m browser`, all `tests/test_browser_*.py`, `-n 4`, 1439 s
  wall): 400 passed, 1 failed. The failure is
  `test_browser_agents.py::test_a_read_that_never_answers_counts_as_failed_past_its_limit_and_its_late_answer_is_dropped[agents-dir]`.
  It is flaky before this work too: on a clean worktree of the start commit it
  failed 2 of 3 runs, and with this work it failed 4 of 5 runs alone under
  `-n 2`. It is a 300 ms read limit in the agents form, which this work does
  not touch.
- `test_lead.py`, re-run after its last rename: 30 passed.
- Repo root `moxi-dev check --static`: exit 0, all checks pass. The first run
  found MX3 (the word "environment" in a test name in `test_lead.py`), and I
  fixed it.
- Repo root `moxi-dev check --only lint`: launcher passes. Exit 1 comes only
  from the known sandbox `_wmi` DEP001 in moxi-dev `tests/test_kit.py`.

## Timing tests, 5x under -n 2

No test I added waits on time, a process or a socket. The new browser test ran
5x under `-n 2`: 5 of 5 passed, each in about 12 s.

## Publishing scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD
--from 81614b35cde2a56167e0268e92c90a6772576f75 .` on the build commit: exit 0,
with no output beyond uv's two deprecation warnings. It runs again on this
report commit before the push.

My own read of the diff (`git diff 81614b35..HEAD`) found no home paths,
machine names, user names, tokens or keys.

## Choices

- The stored values key is named `lead`. The request field is
  `LaunchRequest.notify`, which only the queue sets, so the interface number
  was not raised.
- steered_by is not added to the terminal's `NOT_CARRIED`, so there is no new
  refusal there.
- The older-comms warning is raised in `compose()`, from the wrapper word in the
  composed argv, so every wrapper gets it once.
- The lead is passed only where no director is declared. A policy (machine-wide)
  director alone does not count as declared.
- `comms_name` moved from watch into `lead.py`, and watch uses
  `lead.notified`, so the two can't drift apart.

## Open decisions

- Minor, forecloses nothing: whether the page should show a launch's lead. It
  is recorded but not drawn.
- Minor, forecloses nothing: whether a fork should copy the parent's
  steered_by. Today it drops it, as the brief says.

## Deploy steps

Install this launcher with a moxi-comms whose wrappers take `--steered-by` and
`--lead`. With an older comms, unset and director work as before (director with
a warning), and anyone or nobody are refused until comms is upgraded.

## Notes for the lead

- The flaky browser test above predates this work and deserves its own look.
- The deptry `_wmi` finding in moxi-dev and the Playwright Chromium build
  mismatch (worked around with a symlinked browsers folder) are sandbox issues.
