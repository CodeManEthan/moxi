# Cloud report: the `comms_tools` launch row

effort: high

Start commit: `2d71795e060f881eee30be609b0be9df4266873d` (Merge branch 'doctor-index-counts').
The start commit had none of this in packages/launcher: comms already had
`COMMS_TOOLS_WRAPPERS` and read `comms_tools` from the preview settings, and the launcher
had no row, no reader and no flag. Everything below is new.

## Read this first

- **Name of the `Context` field.** The set of wrappers that take the flag is carried as
  `Context.comms_tools_wrappers`, not `Context.comms_tools`. A field named `comms_tools`
  would have the same name as the row, and the test helpers that split given keys into
  row values and `Context` fields (the `steered_by` tests' pattern) could no longer tell
  them apart. The name matches the reader, `presets.comms_tools_wrappers`.
- **Rename.** `common.director_words` is now `common.wrapper_words`: it builds the
  directors' flags, the policy opt-out, the steering flags, the lead and now
  `--comms-tools`. All six composers call it under the new name; nothing outside the
  launcher called it.
- **A comms quirk seen while testing the count, not changed here (comms is not this
  stage's).** comms' start preview (`moxi_comms.start_preview._claude_flags`) turns the
  launcher's unset Claude `tools` row (`[]`) into `--tools ""`, so `shell_send` says
  "its --tools leave out the shell or Write" for every previewed Claude launch, and the
  count gives a Claude launch comms' tools with the row off too. A real Claude start
  passes no `--tools` there. The count test therefore uses a Pi launch, whose shell comms
  does find able to send. Mending it needs a change in packages/comms (read an empty
  list as no `--tools`).

## What was built, file by file

- `src/moxi_launcher/catalog/launcher.toml`: the row `comms_tools` after `steered_by`:
  `bool`, default `false`, `requires = "comms"`, `fork = "copy"`, group `seat`, sub
  `Comms`, label `Always gets comms' tools`, `shown_with = "comms"`, a one-line doc. Not
  in `PER_SEAT`, so it may stand in `[defaults]`. The typed flags `--comms-tools` and
  `--no-comms-tools`, the preset check, the Settings page's launch defaults and Home's
  side sheet all come from the row; no web code was written.
- `src/moxi_launcher/catalog.py`: the constant `COMMS_TOOLS = "comms_tools"`.
- `src/moxi_launcher/presets.py`: `comms_tools_wrappers(api)`, and one shared reader
  `_comms_wrappers(api, name)` that `comms_steered_by` now uses too (empty with no comms,
  without the name, or for a value that is no set, tuple or list; names that are no text
  are left out). `resolve`'s no-identity warning covers `comms_tools` beside `director`,
  `scope` and `steered_by` (chosen rows only, so `[defaults]` is quiet). Module text and
  `__all__` updated.
- `src/moxi_launcher/compose/common.py`: `Context.comms_tools_wrappers`;
  `wrapper_words` (was `director_words`) appends `--comms-tools` last, after the steering
  flags and the lead, when the row is true and the wrapper is in the set; nothing
  otherwise, never a refusal. `tools_warning` and its text `COMMS_TOOLS_IGNORED`
  ("comms_tools is ignored: this session takes no comms tools and sends from its
  shell"): for a row that is true and chosen (typed, seat or project preset:
  `Context.chosen`), under a comms wrapper not in a non-empty set. `steering_warning`
  and `tools_warning` share `_wrapper_of`. `__all__` updated.
- `src/moxi_launcher/compose/__init__.py`: the context reads the set for a launch with a
  comms name (empty otherwise, and when comms is gone); `compose` adds the tools warning
  beside the steering one.
- `src/moxi_launcher/compose/{acp,claude,codex,opencode,pi,plain}.py`: the call renamed,
  each usage block shows `[--comms-tools]`, and the module texts say what it does;
  plain.py says the terminal wrapper takes no `--comms-tools`.
- `README.md`: a paragraph "Always gets comms' tools" after "Who may steer it" (on and
  off, where it is set, a seat's `false` over the defaults' `true`, the next launch, a
  resume, a relaunch and a fork keep it, an older comms, a tool in its own terminal, the
  no-identity warning, and `comms_tools = true` in `[defaults]` for every agent). In the
  fork classes list it is named under `copy`, and the `drop` bullet says that of the
  comms rows it alone is copied.
- `CHANGELOG.md`: one entry at the top of Unreleased.

No source file outside those foreseen was needed. `api.compared_rows`, the replay and the
fork paths, the page's card fill and `start_count.preview_request` took the row with no
new code; tests show each.

## Tests

Added: `tests/test_comms_tools_row.py` (26 test functions, 74 cases):

- the row's fields and place, after `steered_by`, not in `PER_SEAT`;
- `--comms-tools` and `--no-comms-tools` come from the row; `--comms-tools=maybe` refused;
- the nearer layer wins: `[defaults]`, a seat's `false` over the defaults' `true`, typed
  over the seat, `--no-comms-tools` over the defaults, unset is `false`; a project preset
  over the defaults;
- a value that is no bool is refused in `[defaults]`, a seat and a project preset;
- without comms: a seat's row needs its module, as every comms row; a `[defaults]` value
  leaves the launch as today, with today's "identity ... is ignored" warning alone;
- no identity: the warning for a chosen `true`, none from `[defaults]` or for `false`;
- the Settings page's launch defaults take it and refuse a value of another kind;
- the queue's typed rows don't hold it (nor `steered_by`);
- for `acp`, `claude`, `codex`, `opencode` and `pi`: the flag stands after
  `--director`, `--no-policy-directors`, `--steered-by` (and after `--lead=`), before the
  harness's own, once; the line minus the flag is the line with the row off;
- for those five and `terminal`: with the row off or absent the whole line, environment
  and warnings equal those of a context that names no wrapper taking it;
- the real `moxi comms <wrapper>` parser of this repo parses the composed line of each of
  the five and reads `comms_tools` as asked; this repo's comms lists the five and not
  `terminal`;
- a tool in its own terminal: no flag, one warning where chosen, none where not; through
  `resolve`, a seat, a project preset and a typed flag choose it and `[defaults]` doesn't;
- a comms without the name, with a number, with a text: today's line and warnings, no
  refusal, for all six wrappers; the reader for each kind of value;
- the context reads the set only for a launch with a comms name;
- a launch with no comms name (comms present or not): today's line and warnings;
- a launch, two relaunches and a resume preview all carry the flag, and the rows record
  `true`; a launch recorded without the row relaunches twice with no flag and reads as
  off; a fork made by hand keeps it and its line carries the flag;
- `preview` and `launch` of one request compose the same line;
- `api.compared_rows` (the base reuse comparison) holds the row's value;
- the count: `preview_request` carries `comms_tools`, and this repo's comms
  (`start_preview.gives_tools`) gives the tools with the row on and not with it off, for
  a Pi launch whose shell can send.

Added to existing files:

- `tests/test_page_launch.py`: `test_always_gets_comms_tools_round_trips_through_the_form`.
- `tests/test_page_last.py`: `test_a_card_fills_always_gets_comms_tools_from_its_launch`
  (a page that fills its form from an earlier launch takes it, and its line carries the
  flag).
- `tests/test_browser_home_sheet.py`:
  `test_a_seats_sheet_draws_always_gets_comms_tools_after_who_may_steer_it_and_saves_it`
  (drawn under Comms right after `steered_by`, ticked and saved as `comms_tools = true`).

Changed because the row lists grew (each claim kept, the new row added):
`tests/test_catalog.py` (`LAUNCHER_ROWS`, the `requires` cases), `tests/test_catalog_panel.py`
(`ASSIGNED` for seat/Comms, `LABELS`, the `shown_with` map), `tests/test_page.py`
(`ACP_ROWS`, the antigravity comms-row set). No test was removed, loosened or skipped.

Red at the start commit: with the source, README and CHANGELOG changes stashed, every new
test above failed but two whose claim the start commit already holds:
`test_the_queue_takes_it_from_the_preset_or_the_defaults_only` (the queue's rows are
unchanged) and `test_a_launch_recorded_without_it_reads_as_off` (an old row relaunches
with no flag). The grown lists in test_catalog_panel.py and test_page.py failed there too.

## Suites run (sandbox, Linux, Python 3.12, as an ordinary user, umask 022)

- The whole default suite of packages/launcher, 246 files in 21 parts of 12, `-n 4`:
  **14104 passed, 10 skipped, 0 failed**, about 578 s of wall time in all. Two parts hold
  only browser files and collect nothing by default (pytest exit 5, no tests).
- Browser: `tests/test_browser_home_sheet.py -m browser -n 4`: **19 passed** in 117 s
  (Chromium through a folder of symlinks named for the build the pinned Playwright
  wants). The other browser files were not run here.
- The new browser test five times under `-n 2`: 1 passed each time (14.7 s, 15.4 s,
  13.7 s, 14.3 s, 14.1 s). The other new tests wait on no time, process or socket.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release,
  pronouns, machine, times, reads, starts pass).
- `uv run --locked moxi-dev check --only lint`: exit 1, from deptry's `_wmi` finding in
  packages/moxi-dev/tests/test_kit.py alone, known from earlier runs here; launcher's
  lint steps pass.

Not run here, as the brief says: the changed test files on Windows and macOS, the other
browser tests, and a try with real agents.

## Choices

- (minor) "A comms that has the name" is read as a comms whose `COMMS_TOOLS_WRAPPERS`
  reads as a non-empty set: the reader gives one empty set for no comms, no name and a
  value of another kind, as the brief asks, so a comms that names an empty set is quiet
  too. Forecloses nothing.
- (minor) The warning's "set by the launch, its seat or its project preset" is the
  resolver's `chosen` (typed or from the named preset). A replay's `chosen` is empty, so
  a resume or relaunch does not repeat the warning its launch gave.
- (minor) `requires = "comms"`, as asked, makes a seat, project preset or typed value
  without comms installed a `needs-module` refusal, as for every comms row; a
  `[defaults]` value is left out quietly there. "Never refuses" is kept for every case
  beside an installed comms.
- (minor) The Context field is `comms_tools_wrappers` (see above).

## For the lead

- No deploy step, no store migration, no settings change; the launcher's interface
  number is unchanged (no caller outside the launcher sees anything new; comms already
  reads `comms_tools` from the preview settings).
- The comms preview quirk above makes `moxi launcher preview` of a Claude launch show
  comms' tools with the row off too; that is comms' code.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 2d71795e060f881eee30be609b0be9df4266873d .`
over both commits and the tree: exit 0, no findings printed. My own read of
`git diff 2d71795e0..HEAD` found no home path, machine name, user name, token or key,
and neither commit message carries a session line.
