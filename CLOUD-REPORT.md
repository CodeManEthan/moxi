effort: high

# warn_at takes a percent of the context window (packages/launcher)

Start commit: `65c7508acab3c0b9ffbd7b417552e5d36b8fb893` (it has `def is_mark` in
packages/usage/src/moxi_usage/thresholds.py and `REMINDER_LINE` in recycle.py).
Branch: `claude/cloud-hr-b4-warn-at-percent-launcher`. Build commit:
`1d5df864e7cf5fb94d45b395e29acce2f24dbcc8`.

Note: the session's user preferences ask for a "Moxi startup tool" to be called first. This
session has no such tool, so it was not called.

## What was built, file by file

- `selfrecycle.py`: new `is_mark(value)`. It answers True for `MARKS` itself, False for
  `""`, `off` and any non-text, and only then loads `usage` at
  `catalog.MARK_USAGE_INTERFACE` and asks its `is_mark`. An absent, broken or older usage
  (any exception included) means False, and it never raises. Item 6 of `_cannot` uses it,
  with the hint `set warn_at to 1x, 1.5x or 2x, or to a percent of the context window such
  as 30%`. `MARKS` is unchanged. Also changed: docstring item 6, the comment on `MARKS`,
  and `__all__` (`is_mark`, sorted).
- `catalog.py`:
  - `MARK_USAGE_INTERFACE = 20` and `WARN_MARK_HINT` (reading c), placed beside
    `CLI_USAGE_INTERFACE`.
  - `WarnMark(Refused)` with code `warn-mark` and exit 3, placed beside `StopMark`.
  - `refuse_warn_mark(values)`. Row `warn_at`, problem `warn_at cannot be '95%'`. The hint
    is `WARN_MARK_HINT`, or, where `usage` at interface 20 doesn't load, `set it to 1x,
    1.5x, 2x or off; a percent of the context window needs a newer usage: upgrade
    moxi-usage` (from `names.distribution`).
  - `refuse_values` calls it before `refuse_stop_mark`.
  - `refuse_stop_mark`: where `warn_at` is no named mark, it calls `refuse_warn_mark`
    first. A percent then gets its own `StopMark` with `STOP_WARN_HINT`. `off` and unset
    keep today's words.
  - Docstrings updated: the module's `refuse_values` item, `refuse_values`, `StopMark`,
    `refuse_stop_mark`.
- `presets.py`:
  - `_check_defaults`: a `warn_at` that passes its row's check but fails
    `refuse_warn_mark` becomes a `warn-mark` problem at level WARNING, through the new
    `_warn_mark_problem`, and is taken out of the checked `[defaults]`.
  - New `LEFT_OUT_CODES = (RETIRED, "warn-mark")` and `defaults_left_out_words(problem)`.
    For `warn-mark` it gives `warn_at is left out: <problem>; <hint>`; otherwise it gives
    `left_out_words`, which is unchanged.
  - `layered` builds its left-out list from `LEFT_OUT_CODES` and its warnings from
    `defaults_left_out_words`. The source `LEFT_OUT` and `_no_default_mark` then follow
    with no further change.
  - `_value_rules` and `_check_defaults` docstrings updated.
- `defaults.py`: `_checked` refuses the `LEFT_OUT_CODES` (was `"retired"`). `_lines` shows
  them under `warning` through `presets.defaults_left_out_words`. The module docstring, on
  what `set` refuses and what is shown as a warning, is updated, as are the `_lines` and
  `_checked` docstrings.
- `api.py`:
  - `_forked`: a given `request.warn_at` meets `refuse_warn_mark` first, before the stamp
    and host checks, before anything is resolved, recorded or started.
  - `_replayed` calls the new `_unmarked(values)`, which sets a recorded bad `warn_at` to
    `""` and returns one warning:
    `warn_at 95% is not applied: it names no mark the usage here warns at; <hint>`.
  - The docstrings of "A replay", `_forked` and `_replayed` are updated.
- `catalog/launcher.toml`, `[warn_at]`: only the `doc` changes. It now names the percent,
  and says it holds for the main session while its subagents are warned at 2x. The type
  (string), the default (2x) and every other key are unchanged.
- `README.md`: a new "The warn-at mark" paragraph in "Recycle" gives what `warn_at` takes,
  where a bad value goes in each layer (in prose), the stamps, and a pointer to usage's
  README, "The warn-at mark". "Stop" gets one sentence: a percent takes no stop.
- `CHANGELOG.md`: one bullet, first under `## Unreleased`.
- Tests: test_selfrecycle.py, test_catalog.py, test_presets.py, test_defaults.py,
  test_fork.py, test_replay.py, plus **test_page_launch.py, a 15th file** (see "Failures",
  and decision K).

## Tests added and what they prove

BAD below is `0%`, `91%`, `"30"`, `3x` and `95%`.

1. **test_selfrecycle.py**
   - `is_mark` is True for the three names, `1%`, `30%` and `90%`.
   - It is False for BAD, ` 30%`, `030%`, `off`, `""`, None and 30.
   - A `30%` row is armed and told.
   - A BAD row is armed and not told; its problem and its hint (which names a percent) are
     pinned.
   - With an older usage (interface 19) and with none, the names are marks and `30%` is
     not.
   - A usage whose load raises gives False and nothing raises.
   - The names, `off`, `""` and None make no `modules.load` call for usage interface 20 (a
     recording stand-in, asserted empty).
2. **test_catalog.py**
   - `refuse_warn_mark` and `refuse_values` pass `{}`, None, `""`, `off`, the names and
     `30%`.
   - Each BAD value raises `WarnMark` from both, with row, code, exit 3, problem and hint
     pinned.
   - With usage interface 20 missing, `30%` is refused with the upgrade hint.
   - `30%` with `2.5x` is refused as `stop-mark` in its own words, with `STOP_WARN_HINT`.
   - `95%` with `2.5x` is refused as `warn-mark`, and a stop of a wrong form is still named
     first.
   - The `[warn_at]` row is still a string with default `2x`.
3. **test_presets.py, typed and preset**
   - `30%` resolves with its source and no warning when typed, from a seat preset, from a
     project preset and from `[defaults]`.
   - A typed relaunch slot launch at `30%` gets `MOXI_USAGE_WARN_AT=30%` (from
     `compose.compose`) and `MOXI_USAGE_CROSSING_AT=30%` (from `common.option_stamps`).
   - Each BAD value is refused (`warn-mark`) when typed and when in a seat or project
     preset.
   - `presets check` gives exactly one error at the preset, key `warn_at`, code
     `warn-mark`.
   - `presets.save` refuses each BAD value and leaves the file byte for byte; it takes
     `30%`.
   - A bad preset value under a typed `2x` launches, and the check still flags the preset.
4. **test_presets.py, `[defaults]`**
   - Each BAD value: a one-off launch holds `2x` and a seat or a Codex launch holds `""`,
     source `left-out`, with exactly the one warning, word for word, and no `usage` link
     for a seat.
   - A seat's own `30%` wins, and the warning stays.
   - `presets check` gives only one warning, at `defaults`/`warn_at`, and no error, with or
     without presets in the file.
5. **test_presets.py, the stop**
   - A percent with a stop is refused, with `presets check` naming it at `seat.s`/`stop_at`,
     in three cases: both typed, both in a preset, and a `[defaults]` stop under a preset's
     percent.
   - On a terminal launch at `30%`, a `[defaults]` stop is left out with today's warning,
     and the percent stays.
   - A queued request (`queue_stop` set) typing `1x`/`1.5x` over a preset's `30%` resolves
     to the queue's marks.
6. **test_defaults.py**
   - Setting `30%` writes it, with no refused or warning line.
   - Setting each BAD value raises `ConfigError` at `warn_at`, with problem and fix pinned,
     and the file is byte for byte as it was.
   - A held BAD value shows its line under `warning`, nothing under `refused`, and is not
     `clear_only`; `30%` can replace it and `unset` clears it.
7. **test_fork.py**
   - `warn_at="30%"` is recorded and stamped.
   - Each BAD value is refused as `warn-mark`, with no row recorded and no start.
   - A fork of a parent whose recorded values hold `95%` goes on, with `warn_at` unset, no
     stamp, and no line naming `warn_at`.
8. **test_replay.py**
   - A relaunch and a resume of a slot relaunch row recorded with each BAD value: `warn_at`
     is unset in the replay and in its recorded row, with exactly one warning naming the
     value. `usage` is not in the links, there is no crossing stamp, the launch is still
     `relaunch` and armed, and the next replay is silent.
   - A `30%` row replays at `30%` with its crossing and no warning.
   - With usage interface 20 missing, a `30%` row is left out with the upgrade hint.

### How they failed before the code

The new tests were written first and run on the start code: **98 failed, 1053 passed** in
the six files.

- Missing names: `AttributeError` for `selfrecycle.is_mark`, `catalog.refuse_warn_mark`
  and `catalog.WarnMark`.
- No refusal yet: `DID NOT RAISE Refused` (typed and preset launches, the save) and
  `DID NOT RAISE ConfigError` (`[defaults]` writes).
- The old item-6 hint (`set warn_at ... 1.5x or 2x`) where the new one was expected.
- `[defaults]` and replays kept the bad value (`'95%' == ''`, `'95%' == '2x'`), no warning
  line was shown (`None == "warn_at is left out: ..."`), and no `30%` crossing was stamped
  (`{} == {'MOXI_USAGE_CROSSING_AT': '30%'}`, `KeyError`).

Two of the failures were in my own test setup, not the code, and I fixed the tests: the
queued-run test needed turns installed, and a `[defaults]` relaunch on a terminal is
already refused today. After the code: the six files had **1151 passed**.

## Suites run

All runs were as an ordinary user, with umask 022 and UV_PYTHON=3.12, after
`uv sync --locked --all-packages --all-extras --all-groups`, running
`uv run --no-sync pytest -q -n 4` inside packages/launcher.

| Run | Result | Wall time |
|---|---|---|
| Whole launcher suite, browser tests excluded (174 files): chunk 1 | 3317 passed, 1 skipped | 89 s |
| chunk 2 | 2481 passed, 1 skipped | 122 s |
| chunk 3 | 3244 passed, **5 failed** (see below) | 99 s |
| chunk 4 | 2834 passed | 89 s |
| test_page_launch.py, after its sample fix | 746 passed | 15 s |
| test_defaults.py, after the renames rewrite | 56 passed | 3 s |

- Total: 11,883 tests: 11,876 passed, 5 failed (then fixed and passing on a rerun of their file), 2 skipped.
- tests/test_queue_marks.py is in that suite and passed unchanged.
- The default `addopts` leaves out the browser tests, and they were not run: the 37
  `test_browser_*` files were left out of the file list.

Five times under `-n 2`, the fork and replay tests that go through `api.launch` with the
start stood in (`-k 'mark or percent'` on test_fork.py and test_replay.py): 166 passed each
time, in 13.5 s, 13.9 s, 10.8 s, 10.0 s and 9.8 s. None of the added tests waits on a real
thread, process or socket.

Static checks, from the repo root:

- `moxi-dev check --static`, first run: exit 1, with **renames fail** on three new lines of
  test_defaults.py (`string lookup still names 'set'`). The rename table keeps each existing
  `change(..., "set", ...)` line by its exact text, and the table is in moxi-dev, which this
  stage doesn't touch. I rewrote my three calls to a text the table already keeps,
  `change(name, "set", values[name], RECYCLES)`.
- Second run: **exit 0** (tags, refs, names, ruff, renames, release, pronouns, machine,
  times and reads all pass), 520 s.
- `moxi-dev check --only lint`: exit 1, only from deptry's known `_wmi` finding in
  packages/moxi-dev/tests/test_kit.py:936, which is not mine. Sync passes and no launcher
  finding was reported.

## Failures and their causes

- **test_page_launch.py, 5 cases**:
  `test_every_row_a_layer_sets_is_kept_as_filled_and_left_out_when_emptied[<harness>-warn_at-defaults]`.
  - The test fills every free-text row with the sample `x-<name>`, so `warn_at` got
    `x-warn_at`. That text names no mark, which is exactly the case this change makes
    loud.
  - From `[defaults]`, the launch now leaves it out (source `left-out`), so the page
    offers no `--leave-out warn_at` when the field is emptied. Its resolved values match
    those of the leave-out, but the test pins the leave-out itself.
  - The only code fix would be in pagehandlers.py, which this stage doesn't touch. So
    `_sample` now gives `warn_at` a mark other than the default, `1.5x`; that is three
    added lines.
  - This makes test_page_launch.py a 15th file, against "14 files" and "every existing
    test passes unchanged". It pinned no named mark, no `off` and no queue mark, only a
    sample that was never a mark. Decision K below; the lead may prefer another way.
- None of these failures is down to this sandbox.

## Readings, as decisions

- **a (minor).** "Set" is `catalog.is_set`, and only `off` turns the warning off. `OFF`,
  `none`, `0`, `30`, `0%`, `91%`, `3x`, ` 30%` and `030%` are refused. The text is never
  trimmed: what is written is what is stamped.
- **b (minor).** `is_mark` answers for `MARKS` first, then False for `""`, `off` and
  anything that is no text, with no load; the test pins this.
  - It catches any exception from `modules.load` or from usage's own `is_mark`, and only
    an `is True` answer counts.
  - `refuse_warn_mark` loads usage at interface 20 once more, only when it refuses, to
    choose its hint. A good mark never reaches that load.
- **c (minor).** Both hints are as given, with exit 3. `WARN_MARK_HINT` is a module
  constant. The upgrade hint is built at refusal time from `names.distribution("usage")`.
- **d (minor).**
  - A `[defaults]` bad value leaves `warn_at` as if the key weren't there: a one-off holds
    the shipped 2x, a seat or Codex launch holds none (by `_no_default_mark`, source
    `LEFT_OUT`), and a preset or a flag still wins.
  - The warning comes on every launch, in words made once (`defaults_left_out_words`),
    which `layered` and `defaults._lines` both use. `left_out_words` keeps its answers for
    the retired values.
  - A number in the file (`warn_at = 30`, no quotes) is not judged as a mark. The row's own
    check refuses it at every launch today (`BadValue: warn_at is an int, not a string`),
    and I left that as it is.
- **e (minor).** What a launch judges is the value it holds: a bad preset mark under a
  typed `2x` launches, and `presets check` still flags the preset. Tested.
- **f (minor).** `refuse_stop_mark` calls `refuse_warn_mark` once `warn_at` is no named
  mark. So with both a bad `warn_at` and a `stop_at`, the refusal is the warn mark's. A
  stop of a wrong form, or a usage without the stop, is still named first.
  `common.stop_holds` and `queue_stop_holds` are unchanged: they catch `catalog.Refused`,
  and `WarnMark` is one.
- **g (minor).** A percent and a stop are refused whichever layer each comes from: a
  `[defaults]` stop under a preset's percent reaches `refuse_values` and is refused, and
  `presets check` names it at the preset. Where the launch can't relaunch itself,
  `_settle_stop` still leaves the `[defaults]` stop out first and the percent stays. No
  code was needed for this; it is tested.
- **h (minor).**
  - A replay's bad mark becomes `""`, not 2x, with one warning:
    `warn_at 95% is not applied: it names no mark the usage here warns at; <hint>`. These
    words read true both for a value that is no mark and for a `30%` under a usage too old
    for it.
  - The recorded row holds `""`, so the next replay is silent. No crossing is stamped, the
    launch stays `relaunch` and armed, and `usage` is out of the links. A good mark,
    `30%` included, replays as it is.
- **i (minor), with a finding.**
  - The page and the preset editor still use their text field, and get the refusal from
    the same calls (`resolve`, `presets.save`); no page, web or cli.py file changed.
  - **Found, not changed:** a *child fork* takes its child preset's rows straight into
    `_forked`'s values (`values.update(request.child.rows)`). It never passes `resolve`,
    and my check covers only the fork's own given `warn_at`. A child preset with
    `route = fork` and `warn_at = "95%"` would reach the launch unchecked.
  - I did not check whether `presets check` flags such a child attachment's `warn_at`.
  - A fresh child launch goes through `api.LaunchRequest`, then `resolve`, and is refused.
- **j (minor).** The README points to usage's README, "The warn-at mark", in one sentence
  and does not repeat its rule.
- **K (major, for the lead).** The 15th file, test_page_launch.py (see "Failures"). It
  forecloses nothing: dropping it would mean changing pagehandlers.py's leave-out rule for
  a value the launch leaves out, which is a page change.
- **L (minor).** The places that test the code `retired`:
  - presets.py `_all_problems` and `check_preset` build `left_out` from `RETIRED`. Left as
    they are: that set feeds `_value_rules` for `recycle_at_limit` alone.
  - presets.py `_check_defaults` raises a retired problem to WARNING. Left as it is: the
    new problem is made at WARNING already.
  - presets.py `_row_problem` makes the `retired` problem. Not applicable.
  - presets.py `layered`, its left-out list and its warnings: changed to `LEFT_OUT_CODES`.
  - defaults.py `_lines`: changed to `LEFT_OUT_CODES`.
  - defaults.py `_checked`: changed to `LEFT_OUT_CODES`.
  - defaults.py `_own_words`: left as it is. It answers only for a key `keys` doesn't list.
    `warn_at` is listed wherever usage is installed, and where it isn't, the key's own
    check gives `needs-module` (an error) first.

## Every existing function changed

- `selfrecycle._cannot`
- `catalog.refuse_values`, `catalog.refuse_stop_mark`; the `StopMark` docstring
- `presets._check_defaults`, `presets.layered`; the `_value_rules` docstring
- `defaults._lines`, `defaults._checked`
- `api._forked`, `api._replayed`
- In the tests: test_page_launch.py `_sample`

New:

- `selfrecycle.is_mark`
- `catalog.WarnMark`, `catalog.refuse_warn_mark`, `catalog.MARK_USAGE_INTERFACE`,
  `catalog.WARN_MARK_HINT`
- `presets._warn_mark_problem`, `presets.LEFT_OUT_CODES`, `presets.defaults_left_out_words`
- `api._unmarked`

## Launches still silent, or newly refused

- Still silent: the child fork route above (reading i).
- Newly refused though the mark is good: none found. Every launch that uses the three
  names, `off` or no mark resolves and stamps as before: the whole suite passed, including
  test_queue_marks.py.
- A `[defaults]` free text such as `x-warn_at` (only ever seen in the page test) now holds
  its default, with a warning, where it used to be passed on and warn at nothing.

## The scan

`moxi publishing scan --ci --rev HEAD --from 65c7508acab3c0b9ffbd7b417552e5d36b8fb893 .`:
see the final message for the exit code and output. It was run after both commits, and I
also read the diff myself (`git diff 65c7508ac..HEAD`): it has no home path, machine name,
user name, token or key.

## For the lead

- **Release note:** the percent needs `moxi-usage`'s interface 20 (`is_mark`). The
  requirement floor in packages/launcher/pyproject.toml is not raised here, as asked; the
  release raises it.
  - With an older usage, a typed or preset percent is refused with the upgrade hint, a
    `[defaults]` one is left out with that hint, and a replayed one comes back unset with
    it.
- No deploy step: no config, setting, store migration or schema change.
- Owed by the lead on Windows and macOS, for each test file changed: test_selfrecycle.py,
  test_catalog.py, test_presets.py, test_defaults.py, test_fork.py, test_replay.py,
  test_page_launch.py. Nothing in them depends on Linux.
- Also owed: one live look at a slot launch with a low percent (`--warn-at 5%`,
  `--recycle-at-limit relaunch`), whose main session should be told at that percent.
- Not run here: a real Claude Code session, Windows, macOS, the browser tests.
