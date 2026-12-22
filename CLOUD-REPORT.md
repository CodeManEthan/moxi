# Cloud report: ACP launches refuse the cache-timer rows

Start commit: `a6afb15ee7e56193034b90db7648f156ccc40a96` (present in the clone; no extra fetch needed).
Branch: `claude/cloud-acp-b36-launcher-cache-rows`. Build commit: the one before this report.

Nothing of this was at the start commit: `compose/acp.py` had no cache-row rule,
`_settle_cache_rows` returned early for mode `acp`, and `_unoffered_option` had no ACP case.
All of it is built here.

## What was built, file by file (all under packages/launcher)

- `src/moxi_launcher/compose/acp.py`
  - `cache_row_problem(row, harness)`: the one place the words stand. Problem
    `{harness}'s ACP launch can't take {row}: turns' ACP host doesn't tell cache where the
    session is kept, so nothing would keep it warm or recycle it`, hint
    `leave {row} out, or launch with another target`.
  - `refuse_cache_rows(values, harness)`: raises the module's `NotCarried` for the first row
    of `common.cache_rows_set(values)`. No list of harnesses, no exception.
  - `compose` calls it in one line, directly before `extra = [str(token) ...`.
  - Both names in `__all__` (now one entry per line, sorted by code point).
  - Module docstring: one sentence in the "The ACP adapter mints the session id" paragraph,
    right after "What the host takes no flag for is refused ...", not at the paragraph's end.
- `src/moxi_launcher/presets.py`
  - `_cache_row_rule(harness, mode)`: for mode `acp` it returns the ACP composer's rule
    (whatever the harness); otherwise Codex's or OpenCode's, as before. Docstring follows.
  - `_settle_cache_rows`: the early return for `acp` is gone; it asks `_cache_row_rule(harness,
    mode)`. Uses the existing `CACHE_ROW_LEFT_OUT` and `LEFT_OUT`. The docstring's last
    sentence ("An ACP launch has a composer of its own, which this leaves alone") is removed.
    `resolve`'s docstring sentence stays true, so it is unchanged.
- `src/moxi_launcher/api.py`
  - `_unoffered_option`: after the install's own reasons (row not offered, or its value's
    need unmet), on target `acp` and a cache row set on, the reason is
    `acp.cache_row_problem(name, harness)`. `recycle_at_limit` is not a cache row and is
    untouched. The import is local to the function, so the module's import block is not touched.
- `tests/test_compose_acp.py`, `tests/test_presets.py`, `tests/test_replay.py`: below.
- `README.md`: two sentences in "**The ACP target.**"; "; an ACP launch refuses both (above)"
  in the "Keep-warm and recycle on expiry are offered ..." paragraph; `acp` added to the
  "A launch without the host (`exec`, `interactive` or `acp`)" list in "On Codex both rows ...".
- `CHANGELOG.md`: one bullet, first under "## Unreleased".

No interface number, setting, environment variable or catalogue `version` added. No other
file or package touched.

## The exact words a person sees

1. Typed, picked on the page, or set by the launch's preset (refusal, code `not-carried`, row the setting), e.g. opencode:
   problem `opencode's ACP launch can't take keep_warm: turns' ACP host doesn't tell cache where the session is kept, so nothing would keep it warm or recycle it`;
   hint `leave keep_warm out, or launch with another target`.
2. From `[defaults]` (warning, launch goes on):
   `keep_warm on is left out: opencode's ACP launch can't take keep_warm: turns' ACP host doesn't tell cache where the session is kept, so nothing would keep it warm or recycle it`
   (and `recycle_on_expiry clear is left out: opencode's ACP launch can't take recycle_on_expiry: ...` as a second line when both are set).
3. Resume, relaunch or restore of an ACP row holding it (warning, not refused):
   `keep_warm on is not applied: codex's ACP launch can't take keep_warm: turns' ACP host doesn't tell cache where the session is kept, so nothing would keep it warm or recycle it`.
   Where this install doesn't offer the row (codex with a cache that doesn't name it), the
   install's reason stays first, as before: `keep_warm on is not applied: keep_warm needs cache to time codex sessions, ...`.

## Tests added or changed

tests/test_compose_acp.py
- `test_a_cache_timer_row_set_for_an_acp_launch_is_refused` (codex, opencode, claude x
  keep_warm on, recycle_on_expiry clear, compact): `NotCarried`, code, row, exact problem and hint.
- `test_cache_timer_rows_off_or_unset_compose_with_no_keep_warm_line_or_stamp` (the same
  harnesses, both off or unset): composes; no `keep warm:` line in the instructions file,
  neither `KEEP_WARM_ENV` nor `RECYCLE_ON_EXPIRY_ENV` in the environment.
- Changed: `test_a_replay_keeps_the_rows_values_target_and_off_posture` (resume and relaunch):
  target, mode, posture and off-posture kept; `keep_warm` now `off` with the ACP warning
  (it pinned `on`). It now stands in for `catalog.cache_timed`.

tests/test_presets.py (fixture `acp_hosts`: builds on `timed_hosts`, stands in a profile for
each harness but claude and antigravity, the ACP host, and `compaction.enabled = true`)
- `test_a_cache_row_chosen_for_an_acp_launch_is_kept_for_the_composer_to_refuse` (codex,
  opencode x three values x typed, preset): value kept, no warning, composing it is refused
  with the exact words.
- `test_a_cache_row_from_defaults_is_left_out_of_an_acp_launch`: `off`, `LEFT_OUT`, exactly
  one warning with the exact words; composes with no `keep warm:` line and no stamp.
- `test_both_cache_rows_from_defaults_give_an_acp_launch_two_warnings`.
- `test_a_cache_row_typed_over_defaults_is_refused_on_acp_and_off_launches_quietly`: a typed
  `recycle_on_expiry` over a `[defaults]` keep_warm is refused; a typed `on` over a
  `[defaults]` `off` is refused; a typed `off` over `[defaults]` `on` launches, no warning.
- `test_codex_on_acp_where_cache_does_not_time_it_offers_no_cache_row`: typed `needs-module`;
  from `[defaults]` no value, no warning.
- `test_a_harness_that_offers_no_keep_warm_refuses_it_typed_on_acp` (copilot, muse, grok,
  antigravity): `needs-module`.
- `test_a_harness_that_offers_no_keep_warm_drops_it_from_defaults_on_acp` (copilot, muse,
  grok): no value, no warning.
- `test_claude_on_acp_without_a_profile_is_still_not_yet`.
- `test_keep_warm_typed_for_another_target_resolves_for_its_hosts_composer` (codex,
  opencode): headless under the host takes it; with a window it reaches the host composer.
  The window refusal's own words are already pinned, so no second test was added:
  `tests/test_compose.py::test_a_codex_launch_with_a_window_refuses_the_cache_rows_naming_why`
  and `tests/test_opencode.py::test_a_host_launch_with_a_window_refuses_the_cache_rows_naming_why`;
  headless from `[defaults]` by
  `tests/test_presets.py::test_a_cache_row_from_defaults_stays_on_a_headless_host_launch`.

tests/test_replay.py (directly after `test_an_option_the_install_no_longer_offers_is_not_replayed`;
fixture `acp_rig` gives turns back through its seam, stands in cache's names, the ACP
profile, command and host (`sys.executable`, never started), and the host's start and ready)
- `test_an_acp_rows_cache_settings_are_left_out_of_its_replay` (codex, opencode x resume,
  relaunch), through `api.launch`: started, both off on the new row's values, exactly two
  warnings with the ACP reason, neither stamp in the environment handed to the host.
- `test_an_acp_codex_row_replayed_where_cache_does_not_time_codex_says_so`: the install's
  reason ("needs cache to time codex sessions").
- `test_a_headless_host_rows_cache_settings_are_kept_on_its_replay` (codex, opencode x
  resume, relaunch), through `api._replayed`: both kept, no warning.

Restore: `restore.resume_parked` calls `resume.resume`, which builds
`api.ReplayRequest(row, resume_of=...)` and calls `api.launch` (resume.py, the block after
the `restore.resume_parked` branch), the same path as a resume. No separate test.

Existing tests that pinned an old answer: only the claude replay test above. No other test
in the package pinned an ACP launch taking either row.

## Runs (as an ordinary user, umask 022, UV_PYTHON=3.12)

- The three changed files, cache as at the start commit: 623 passed, 6.98 s.
- The same with `TIMED_HEADLESS_HARNESSES = ("codex",)` added to
  packages/cache/src/moxi_cache/api.py (editable install, confirmed): 623 passed, 6.68 s.
  Line taken out again; `git status` shows nothing in packages/cache.
- Whole packages/launcher suite, `-n 4`: 10547 passed, 2 skipped, 0 failed, 251 s.
- Browser tests (`-m browser`, Chromium 1243 under a symlink folder named for 1248):
  319 passed, 1 failed, 756 s. The failure,
  `test_browser_home_options.py::test_a_value_that_can_do_harm_the_form_is_filled_with_stays_after_a_launch`,
  was `Route.fetch: read ECONNRESET` under load on a Claude terminal launch; it passed when
  run alone (15 s). Judged this sandbox's, not this change's.
- The new replay tests five times under `-n 2` (they stand in the host's start; no real
  wait): 9 passed each run (11.2, 2.3, 1.4, 1.5, 1.6 s).
- `moxi-dev check --static`: exit 0, every step pass (tags, refs, names, ruff, renames,
  release, pronouns, machine, times, reads).
- `moxi-dev check --only lint`: exit 1 on moxi-dev's known `_wmi` deptry finding
  (packages/moxi-dev/tests/test_kit.py:868) alone; launcher lint passes.

## Readings a to g

a. One warning per setting: both in `[defaults]` give two lines; both on a replayed row give
   two. Pinned by tests. Minor; forecloses nothing.
b. Openings kept: "is left out:" from `[defaults]`, "is not applied:" on a replay; the problem
   after the colon is the one text. Minor.
c. Earlier refusals keep their place: `catalog.refuse_values` (`needs-module`) runs in
   `resolve` before `mode_of` (`not-yet`), and both before the composer. Pinned. Minor.
d. Claude: the composer refuses too; the claude replay test changed to expect `off` with the
   warning. Minor.
e. `presets check` does not flag a `target = "acp"` preset with these settings: nothing in
   it was changed, and `_settle_cache_rows` runs only in `resolve`. Left so. Not probed by a
   new test. Minor.
f. No page file changed; the page shows the rows and the launch's refusal as for a windowed
   launch. Minor.
g. A running launch with the setting on its row is not touched: nothing here reads running
   launches. Minor.

None turned out wrong against the code.

## Other decisions and notes for the lead

- `_cache_row_rule` gained a `mode` argument (it had one caller, `_settle_cache_rows`). For
  ACP it returns a small lambda over `acp.cache_row_problem`, keeping the `(row, mode,
  target)` shape the other rules have. Minor.
- `compose/acp.py`'s `__all__` was one line; adding two names made it one entry per line, as
  CONTRIBUTING asks. A build adding to the same list will meet this. Minor.
- In the README ACP paragraph, the line "now, never dropped. A harness with an `acp` mode ..."
  was split to put the new sentences after "never dropped."; the rest of the paragraph is
  not reflowed. In the keep-warm paragraph the line "names neither. A value from your
  `[defaults]` ..." was split the same way.
- `test_replay.py` imports `sys` (for a host path that exists on every system).
- No deploy step: no config, setting or store migration.
- Owed by the lead on Windows and macOS: tests/test_compose_acp.py, tests/test_presets.py,
  tests/test_replay.py. Nothing in the new tests depends on Linux (paths come from
  `tmp_path`, `rooted` or `sys.executable`; no sockets, no file times).
- The design's facts matched the code as probed.

## Scan

`moxi publishing scan --ci --rev HEAD --from a6afb15ee7e56193034b90db7648f156ccc40a96 .`:
exit 0, no findings printed (run over both commits, before and after this section was
written). Own read of the diff: no home path, machine name, user name, token or key.
