effort: high

# Stage B39: a saved Grok mode over ACP for a launch a person starts

## Start

- Start commit: `2fba9a24496970209a5e1cb07e5867509315bf56` (Merge branch 'fixes-acp-chat').
- Branch: `claude/cloud-acp-b39-grok-saved-mode`.
- Build commit: `dfa91e543645ba827d4db891c3bce14f9899764e`. 17 files, all in `packages/launcher`.

## What was built, file by file

- `src/moxi_launcher/seat_names.py`: `is_persons_launch(request, *, env=None)` beside
  `is_agent`. First match decides: a child, a queued run (`queued`, `queue_job`,
  `queue_stop`), a relaunch Moxi made (`launch_ctx`) or `remote` is no; `from_page` is
  yes; a request without `from_cli` is no; `counting.QUEUE_RUN_ENV` set is no; else
  `allow.person()` (which calls `moxi.terminal.person` as it does today), and any error
  there is no. `is_agent` is not used. The module text says what it is and how it differs
  from `quiet.person_started`.
- `src/moxi_launcher/presets.py`: `MODE_FROM_DEFAULTS` values key; `Request.from_cli`;
  `Resolved.mode_from_defaults` and `Resolved.persons_launch`; `values_json` writes the
  mark. `resolve` asks the person test only for ACP launches of a harness in
  `ACP_MODE_VALUES` and only when the saved value is `auto` or `bypassPermissions`
  (`_persons_acp`). On a yes the saved value stays as the effective default
  (`_acp_defaults`), a typed or preset mode equal to it needs no `--off-posture`, another
  one is refused naming the saved mode (`off_posture_rows`, `_check_posture_rows`), and
  the applied line is added. `_settle_acp_mode` now gives the not-applied line (nobody's,
  or no ACP form) instead of the old warning, and never twice. Docstrings of
  `off_posture_rows`, `_acp_defaults`, `_acp_mode_taken`, `_settle_acp_mode` and
  `OffPosture.taken` say what is true now.
- `src/moxi_launcher/compose/acp.py`: module text and the `ACP_MODE_VALUES` comment;
  `ACP_MODE_TITLES`; `SAVED_APPLIED`, `SAVED_UNWATCHED`, `SAVED_NOT_TAKEN`;
  `saved_mode_line` (the four lines, none for a saved shipped default); `is_loosest`;
  `_fit_mode_values` also sends an unchosen taken mode when `Context.acp_saved_mode`.
- `src/moxi_launcher/compose/common.py`: `Context.acp_saved_mode`; the
  `acp_off_posture` comment.
- `src/moxi_launcher/compose/__init__.py`: `context(..., persons=False)`; a saved
  loosest mode on a person's launch skips `check_posture_files` and sets
  `acp_off_posture`; `build` passes the mark and `persons_launch` through.
- `src/moxi_launcher/api.py`: `LaunchRequest.from_cli` and the `from_page` comment;
  `ReplayRequest.from_page` and `from_cli`; `MODE_FROM_DEFAULTS` is in `_NOT_REPLAYED`;
  `_replayed` carries the mark and asks the person test again (`_saved_mode_again`): yes
  keeps the recorded mode with the applied line, no leaves it out with the line and the
  row keeps both values; a row with `off_posture` replays its mode as before.
- `src/moxi_launcher/cli.py`: `_request` passes `from_cli=True`; `_resume` passes
  `from_cli=True` to `resume.resume`. Nothing else.
- `src/moxi_launcher/resume.py`: `resume(..., from_page=False, from_cli=False)` into the
  `ReplayRequest`.
- `src/moxi_launcher/job.py`: the page's `resume_request` passes `from_page=True`; the
  `ACP_OFF_POSTURE_HINT` comment and `_off_posture_hint` docstring say what is true now
  (no behaviour change).
- `src/moxi_launcher/pagehandlers.py`: "launch again" from recent asks
  `off_posture_rows` with the resolved `persons_launch`.
- `src/moxi_launcher/state.py`: `ModeState` and `mode_of(row)`; `moxi launcher show`
  prints `permission_mode: X; mode_from_defaults: true` (with `; not applied` when it was
  left out) and its JSON gains `mode`. The page's `SessionState` is unchanged (its
  `/api/state` shape is declared).
- `src/moxi_launcher/catalog/grok.toml`: the `permission_mode` doc line.
- `README.md`: the Grok acp paragraph: the lines, what counts as a person's start and its
  limits, replays, `show`, the file check with a saved bypass.
- `CHANGELOG.md`: one bullet at the top of `## Unreleased`.
- `tests/test_grok_acp.py`: only the old warning words in
  `test_a_mode_from_defaults_alone_is_left_out_and_recorded`.
- `tests/test_cli_acts.py`: `test_resume_hands_the_slot_and_the_warn_printer_over` pins
  the call to `resume.resume`; its expected kwargs gain `from_cli: True`.
- `tests/test_grok_saved_mode.py` (new, 60 tests).

## Tests in the new file and what each proves

The fixture writes its own `[defaults]`, stubs Grok's host and command (no real Grok),
stands in for `moxi.terminal.person` and counts its asks, and unsets
`QUEUE_RUN_ENV`, so no test depends on how it was started. Table rows, noes first:

1. `test_an_agents_launch_resume_or_relaunch_is_nobodys`: a request with no CLI or page
   mark (an agent through the API) is no, and the person test is not asked.
2. `test_a_session_relaunching_or_recycling_itself_is_nobodys`: a launcher-made relaunch
   (handoff file, `launch_ctx`) is no and nothing is asked, even with the CLI mark.
3. `test_a_job_a_child_or_a_queued_command_is_nobodys[job|child|stamped]`: a queued
   run, a child, and a CLI run with `QUEUE_RUN_ENV` set are no.
4. `test_a_service_a_timer_cron_or_a_script_with_no_terminal_is_nobodys`: the core's
   real `person` with no terminal streams says no.
5. `test_a_launch_asked_from_another_machine_is_nobodys`: `remote` is no even with the
   page mark.
6. `test_a_run_on_a_pseudo_terminal_moxi_started_is_nobodys`: on a real pty, the core's
   real `person` with a made process view whose run Moxi started is no; the same pty with
   a view placed under a shell is yes (positive control). Skipped where `os.openpty` is
   missing.
7. `test_a_process_walk_that_failed_is_nobodys[ended|loop]`: a walk that ends (parent
   started later) or loops is no with the real `person`.
8. `test_a_person_test_that_raises_is_no`.
9. `test_a_launch_typed_in_your_own_terminal_is_yours[seat|project|none]`: a CLI request
   where the person test says yes applies the saved mode with any preset.
10. `test_the_page_its_preview_and_a_recent_launch_again_are_yours`: the page's launch,
    its preview request and `job.launch_request` are yes without asking.
11. `test_your_own_resume_or_relaunch_is_yours[resume_of|relaunch_of × terminal|page]`.
12. `test_the_command_line_marks_its_run_preview_and_resume`: `cli._request` and
    `cli._resume` set `from_cli`.
13. `test_resume_and_the_pages_resume_job_pass_their_marks_on`.

Behaviour:

- `test_each_saved_value_on_a_yes_and_on_a_no[...]` (6 saved values × yes/no): the mode
  sent, the lines, the record (`mode_from_defaults`, `off_posture`) and how often the
  person test was asked.
- `test_a_mode_equal_to_the_saved_one_needs_no_off_posture_from_a_person[typed|preset ×
  auto|bypass]`: goes on a yes; refused on a no as today.
- `test_a_mode_other_than_the_saved_one_needs_off_posture_naming_the_saved_one`: refused
  naming the saved mode, goes with `--off-posture` (a typed `default` sends
  `--mode default`).
- `test_a_saved_value_with_no_acp_form_keeps_the_shipped_default`: the not-taken line
  wins.
- `test_off_posture_and_a_saved_mode_nobody_chose`.
- `test_a_relaunch_nobody_made_then_a_persons_resume[auto|bypass]`: two replays in a row:
  the first leaves the mode out with the line and keeps both values in the row, the
  second (a person's) uses the recorded mode.
- `test_the_recorded_mode_is_used_when_the_defaults_changed_since`.
- `test_a_row_that_carried_off_posture_replays_its_mode_whoever_asks[chosen|saved]`.
- `test_a_saved_bypass_skips_the_file_check_and_tells_the_host`: no file check, the host
  gets `--off-posture`, the row records `off_posture: false`; nobody's launch is still
  refused by the file.
- `test_a_saved_auto_or_default_is_still_refused_by_a_file[auto|default]`.
- `test_the_page_preview_says_the_line`, `test_a_typed_preview_answers_as_its_launch_will
  [yes|no]` (through `cli.main`), `test_an_agents_preview_through_the_api_is_nobodys`.
- `test_a_launch_says_the_line_once_with_its_warnings`: once, before the auto note.
- `test_a_launch_gives_the_line_with_its_warnings_and_records_the_mark[terminal|page]`:
  through `api.launch` with the ACP target's prepare and start stubbed.
- `test_a_named_launch_carries_the_same_flags`: comms' ACP wrapper gets the same
  `--mode bypassPermissions` and `--off-posture`.
- `test_show_prints_the_recorded_mode_and_its_mark`.

## Red at the start commit, green at mine

Run in a scratch worktree of the start commit outside the repo, with this branch's tests
and the start commit's launcher source: 63 failed, 228 passed (the new file, test_grok_acp
and test_cli_acts). Every one of the 60 new tests fails, and the two changed tests fail:

- most: `TypeError: Request.__init__() got an unexpected keyword argument 'from_cli'` at
  tests/test_grok_saved_mode.py:101 (the shared resolve helper), or the same for
  `LaunchRequest` at lines 217, 249, 258, 270, 599 and 616;
- `test_a_person_test_that_raises_is_no` (line 307) and
  `test_the_page_its_preview_and_a_recent_launch_again_are_yours` (line 333):
  `AttributeError: module 'moxi_launcher.seat_names' has no attribute 'is_persons_launch'`;
- `test_the_command_line_marks_its_run_preview_and_resume` (line 374):
  `AttributeError: 'LaunchRequest' object has no attribute 'from_cli'`;
- behaviour with no new names: `test_the_page_preview_says_the_line` line 575
  `assert (None == 'bypassPermissions')`; `test_a_typed_preview_answers_as_its_launch_will`
  line 586 (the line is missing from stderr, yes and no);
  `test_an_agents_preview_through_the_api_is_nobodys` line 593 (old words);
  `test_a_launch_gives_the_line_with_its_warnings_and_records_the_mark[page]` line 621
  `assert (0 == 1)`;
- `test_a_mode_from_defaults_alone_is_left_out_and_recorded[auto|bypassPermissions]`
  tests/test_grok_acp.py:343 `assert False` (old words);
- `test_resume_hands_the_slot_and_the_warn_printer_over`: the pinned kwargs differ by
  `from_cli`.

At the build commit all of these pass.

## Suites

- New file with test_cli_acts: 247 passed. With test_page_state and test_state: 154 passed.
  test_grok_acp, test_grok and test_compose_acp: 192 passed.
- Whole launcher suite, first run: 20 failed, 13125 passed, 8 skipped, 458 s. Causes,
  all fixed: 17 in test_page_state (a `mode` field added to the page's `SessionState`
  broke the declared `/api/state` shape; moved into `show` only), test_cli_acts' pinned
  resume kwargs, and test_contract plus test_page's launcher-without-ui test (the new
  test imported underscore names from the core; it now uses only public names).
- Whole launcher suite, final run: **13146 passed, 8 skipped, 0 failed, 411.99 s**
  (wall 414 s). Browser tests ran with Playwright (browser folder by
  `PLAYWRIGHT_BROWSERS_PATH`) and passed. Skips: node/npm ci (1), Windows-only PATH
  cases (6), git 2.48 worktree (1). Two warnings, both in tests this stage did not touch:
  `test_relaunch.py::test_env` returns a dict; a thread exception in
  `test_relaunch_old_code.py` at `store.connect` during one parametrised case, which
  still passed.
- Timing: no added test waits on time, a process, a socket or a thread, so there were no
  5× runs under `-n 2`.
- `uv run --locked moxi-dev check --static`: exit 0, 285.7 s (tags, refs, names, ruff,
  release, pronouns, machine, times, reads pass).
- `uv run --locked moxi-dev check --only lint`: exit 1 only for the known deptry
  `DEP001 '_wmi'` in packages/moxi-dev/tests/test_kit.py; the launcher's lint, import
  contracts and deptry pass.

## Scan

See the last section.

## Open decisions (all minor; none forecloses another choice)

1. A saved mode sent on a person's launch also gets `--keep-stricter`, as any unchosen
   mode does. Minor.
2. A saved value with no ACP form plus `--off-posture` on a no is now recorded as given
   with the not-applied line rather than reset to `default`; the launch sends the same
   flags. Minor.
3. `--leave-out permission_mode` on a person's launch with a saved auto or bypass now
   needs `--off-posture`, as on Grok's other targets. Minor.
4. The off-posture refusal hints over ACP still don't name `[defaults]`. Minor.
5. The CLI's relaunch only reaches slots, so no ACP relaunch carries the CLI mark today.
   `restore.resume_parked` inside `resume.resume` does not pass the mark (restore.py
   untouched; slot-only). Minor.
6. `moxi launcher show` gains a line and a JSON `mode` key; the page's session rows do
   not show the mode (that would change `/api/state`). Minor; the page could show it later.
7. Found, not changed: a replayed `off_posture` row on a profile without a file check does
   not get `Context.acp_off_posture`, so its mode would be left out. Pre-existing.

## Owed: real Grok

Agent's half: with `permission_mode = "bypassPermissions"` (then `"auto"`) under
`[defaults]` in your presets file, in a throwaway folder, have an agent run
`moxi launcher run --harness grok --target acp`. Expected: the line
`permission_mode bypassPermissions from your saved defaults is not applied: Moxi can't
tell that a person started this launch`, no `--mode` in `moxi launcher show <id>`
(`; not applied`), and Grok asks before its first tool.

Person's half: the same from the page's launch and from your own terminal. Expected:
`permission_mode bypassPermissions, from your saved defaults: Grok runs tools without
asking you` (or the auto line and its note), `show` prints
`permission_mode: bypassPermissions; mode_from_defaults: true`, and a tool runs with no
question. Then resume it from the page and from the terminal: same line, same mode.

## Owed: Windows and macOS

Run `uv run --locked pytest tests/test_grok_saved_mode.py tests/test_grok_acp.py
tests/test_cli_acts.py` in packages/launcher. On Windows the pty test skips. Then on a
real terminal: `moxi launcher preview --harness grok --target acp` shows the applied
line; on Windows, `moxi launcher preview --harness grok --target acp < NUL > NUL`
(stderr kept) shows the not-applied line (a no). On macOS the same with `/dev/null`.

## Deploy

Nothing beyond the release: no new setting, interface number, dependency or version. A
person with `permission_mode` saved as auto or bypassPermissions in `[defaults]` sees
their Grok ACP launches take it from the next release.

## Notes before local checks

- Run under a non-root user with umask 022; the sandbox's uv needed native TLS.
- Known sandbox misses: deptry `_wmi`, git 2.43 skips, the Playwright browser folder.
