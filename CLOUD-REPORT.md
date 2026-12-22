# Cloud report: Codex live web search without --off-posture

Start commit: 62b10f606dbd285d9f174c1478c2c3926502b0dd. Branch:
claude/cloud-lpw-b5-codex-web-search. Build commit: 7034f65de9a3c4492586ea8c9cc4215ec55ac70f
(one commit, packages/launcher only, the 8 named files). The start commit had none of this
built: `search` was a posture row, window-only, and `--search` was in `UNJUDGED_FLAGS`.

## What was built, file by file

- `src/moxi_launcher/catalog/codex.toml`: `[search]` loses `posture = true`; its doc says it
  turns on live web search and Codex searches without asking; modes are
  `{ interactive = "--search", host = { flag = "--option", value = "web_search=\"live\"" } }`.
  `profile` stays a posture row; `codex exec` and ACP take no search row.
- `src/moxi_launcher/catalog.py`: `--search` leaves `UNJUDGED_FLAGS["codex"]`, joins the codex
  table of `PASSTHROUGH_FLAG_CLASSES` as `none` in sorted place, and is the one codex `tried`
  flag in `PASSTHROUGH_REASONS`. One more change, in `_passthrough_classes` (see "Didn't fit").
- `src/moxi_launcher/compose/codex.py`: `search` in `HOST_ORDER` after `config`; constants
  `LIVE_SEARCH` (the line, exact words), `LIVE_SEARCH_VALUES` (`live`, `indexed`),
  `OVERRIDE_FLAGS` (per mode: `-c`/`--config` in the window and exec, `--option` under the
  host); `live_search(words, mode)` reads the composed flags plus passed-on words (never the
  prompt or brief) once after argv is built, and `compose` appends the warning once. Every
  option form is read (`-c k=v`, `-ck=v`, `-c=k=v`, `--config k=v`, `--config=k=v`,
  `--option k=v`, `--option=k=v`); value read as TOML, else bare text with quotes stripped;
  last override counts; window `--search` wins outright. Module docstring: the host `--option`
  part now names `search` as `web_search="live"` after the config items, and a short
  "Live web search" paragraph says what is read and what isn't.
- `README.md`: the posture sentence names `profile` alone; one new paragraph after it on
  `search`, the line, the host (`--search` the launcher's own, one after `--` refused by the
  host), the `danger-full-access` default, and (one sentence) what the line doesn't see.
- `CHANGELOG.md`: one bullet first under `## Unreleased`.
- Tests: below.

## Tests added or changed

tests/test_compose.py (new section "live web search"):
- `test_the_search_row_under_the_host_is_one_option_and_one_line[window|headless|comms]`: the
  host command holds `--option`, `web_search="live"` as two words, once, no `--search`, and the
  line once; for a window launch, a headless launch under the host (mode given in the context
  so the test doesn't depend on the system's Unix sockets) and comms' wrapper.
- `test_the_search_row_in_the_window_is_its_flag_and_one_line`: `--search` once, line once;
  `codex exec` refuses a chosen `search` (`NotTaken`).
- `test_under_the_host_the_search_row_reads_back_as_live_search`: turns' own `launch_args`
  reads `web_search` = `live` (with a `config` item of `disabled` beside it: the row wins).
- `test_a_config_item_asking_for_live_search_gives_the_line_once` (3 modes x 9 items) and
  `test_an_override_passed_on_asking_for_live_search_gives_the_line_once` (each passed-on form
  of each mode x 9 items): unquoted, both quotes, spaces, trailing comment, missing closing
  quote, `live` and `indexed`.
- `test_an_override_asking_for_no_live_search_gives_no_line`: `disabled`, `cached`, `LIVE`,
  `web_search_x`, `profiles.`, `features.`, `tools.` keys, as a config item and passed on.
- `test_a_quoted_key_is_web_search_only_under_the_hosts_option`: `"web_search"="live"` gives
  the line under the host only.
- `test_no_line_for_a_launch_that_asks_for_no_live_search`: none set, `danger-full-access`,
  and a brief holding `--search`, `-c web_search=live` and `--option web_search="live"`.
- `test_the_last_web_search_override_counts`: both orders, among config items and between a
  config item and a passed-on override.
- `test_the_windows_search_beside_a_disabled_override_gives_the_line`: before and after.
- `test_the_search_row_beside_a_disabled_config_item_gives_the_line[interactive|host]`.
- `test_an_option_passed_on_after_the_search_row_wins_under_the_host`: no line.
- `test_a_flag_the_started_program_does_not_take_gives_no_line`: `--search`, `-c`,
  `--config` passed on under the host, `--search` passed on to `codex exec`: passed, no line.
- `test_a_word_after_a_double_dash_is_not_read_for_live_search`: the reader stops at `--`
  (the launcher refuses a second `--` itself, so this is at function level).

tests/test_catalog.py: `test_only_the_posture_rows_are_posture` without `("codex", "search")`;
`CODEX_SPELLINGS["search"]` = (`--search`, None, `--option`); two `TOKENS` rows: host `True`
-> `["--option", 'web_search="live"']`, host `False` -> `[]`.

tests/test_harness_help.py: `test_the_codex_search_row_needs_no_launch_word` (typed, and from
a preset's seat, no `OffPosture`, `off_posture` false);
`test_the_codex_search_flag_passed_on_needs_no_launch_word` (no unjudged pair; its reasons are
`tried` and `row`); `test_the_codex_profile_row_still_needs_the_launchs_word`;
`test_the_flags_nobody_has_shown_harmless_are_named` now asserts `--search` is out.

Existing tests changed because they pinned the old answer:
- test_catalog.py `test_only_the_posture_rows_are_posture`, `CODEX_SPELLINGS`.
- test_compose.py `test_a_codex_row_its_mode_lacks_...` (drops `("search", True, "host")`);
  `CODEX_ROWS["host"]` gains a `search` case.
- test_harness_help.py `test_every_flag_the_table_holds_has_one_reason` (accepts `row` beside
  the one reason; otherwise as strict), `test_the_flags_nobody_has_shown_harmless_are_named`,
  `test_the_codex_search_row_needs_the_launchs_word` (replaced by its opposite).
- tests/test_cli.py's `--target headless --search --off-posture` -> `not-taken` case still
  holds (exec mode in tests), unchanged.

No test waits on time, a process or a socket, so no five-times runs were owed.

## Suites run (packages/launcher, in place, as an ordinary user, umask 022, -n 4)

- Whole suite: 10673 passed, 2 skipped, 0 failed; 265 s.
- Browser tests (`-m browser`, PLAYWRIGHT_BROWSERS_PATH a folder of symlinks naming build
  1248 for the installed 1243): 320 passed; 606 s. Three fake-harness child processes from
  that run were still alive afterwards; I ended them by pid.
- The three touched test files alone: 784 passed (+ test_cli.py: 974 passed).
- `uv run --locked moxi-dev check --static`: exit 0 (all steps pass).
- `uv run --locked moxi-dev check --only lint`: exit 1, only the known deptry `_wmi` finding in
  packages/moxi-dev/tests/test_kit.py; launcher's lint steps pass.

## By hand, through the real command

Throwaway home (HOME, MOXI_HOME, the four XDG folders under a fresh temp folder),
PYTHON_KEYRING_BACKEND null, run from a work folder outside the repo. Paths below are shortened
to `<checkout>` and `<throwaway>`.

With this checkout's `moxi` (turns' host can start: `mode host`):

```
$ moxi launcher preview --harness codex --search
warning: Codex window not raised: model <default> is not in Codex's models cache
warning: live web search is on: Codex searches the web without asking, and Moxi's guards don't check its searches
harness codex, mode host, target terminal
argv:
  <checkout>/.venv/bin/moxi-turns-codex-host --cwd <throwaway>/work --sandbox workspace-write --option check_for_update_on_startup=false --option model_auto_compact_token_limit=10000000 --option 'web_search="live"' --option 'projects."<throwaway>/work".trust_level="trusted"'
env:
  MOXI_TURNS_COMMANDS=exit
  MOXI_LAUNCHER_REQUEST=fc8fde47-b4bc-454a-8aba-656fb3e233ec
not applied in this mode: approval, access_mode
folder trust: <throwaway>/home/.codex/config.toml does not exist: <throwaway>/work runs trusted for this launch only, written nowhere
[exit 0]

$ moxi launcher preview --harness codex --config web_search="live"
warning: Codex window not raised: model <default> is not in Codex's models cache
warning: live web search is on: Codex searches the web without asking, and Moxi's guards don't check its searches
harness codex, mode host, target terminal
argv:
  <checkout>/.venv/bin/moxi-turns-codex-host --cwd <throwaway>/work --sandbox workspace-write --option check_for_update_on_startup=false --option model_auto_compact_token_limit=10000000 --option 'web_search="live"' --option 'projects."<throwaway>/work".trust_level="trusted"'
env:
  MOXI_TURNS_COMMANDS=exit
  MOXI_LAUNCHER_REQUEST=7100ad7c-a60d-4ca9-bc78-9a235f18945f
not applied in this mode: approval, access_mode
folder trust: <throwaway>/home/.codex/config.toml does not exist: <throwaway>/work runs trusted for this launch only, written nowhere
[exit 0]

$ moxi launcher preview --harness codex
warning: Codex window not raised: model <default> is not in Codex's models cache
harness codex, mode host, target terminal
argv:
  <checkout>/.venv/bin/moxi-turns-codex-host --cwd <throwaway>/work --sandbox workspace-write --option check_for_update_on_startup=false --option model_auto_compact_token_limit=10000000 --option 'projects."<throwaway>/work".trust_level="trusted"'
env:
  MOXI_TURNS_COMMANDS=exit
  MOXI_LAUNCHER_REQUEST=c18822bc-0a1b-48bd-adb9-2335c21fad2e
not applied in this mode: approval, access_mode
folder trust: <throwaway>/home/.codex/config.toml does not exist: <throwaway>/work runs trusted for this launch only, written nowhere
[exit 0]

$ moxi launcher preview --harness codex --profile x
moxi launcher preview: profile 'x' (typed) is off your default '' [off-posture]
hint: launch with --off-posture to allow it, or set it in [defaults]
[exit 3]

$ moxi launcher preview --harness codex -- --search
warning: Codex window not raised: model <default> is not in Codex's models cache
harness codex, mode host, target terminal
argv:
  <checkout>/.venv/bin/moxi-turns-codex-host --cwd <throwaway>/work --sandbox workspace-write --option check_for_update_on_startup=false --option model_auto_compact_token_limit=10000000 --option 'projects."<throwaway>/work".trust_level="trusted"' --search
env:
  MOXI_TURNS_COMMANDS=exit
  MOXI_LAUNCHER_REQUEST=67a2e5c1-7820-45bb-9983-eb3292b0ec18
not applied in this mode: approval, access_mode
folder trust: <throwaway>/home/.codex/config.toml does not exist: <throwaway>/work runs trusted for this launch only, written nowhere
[exit 0]

```

Where turns' host cannot start (a venv outside the repo with only moxi and moxi-launcher
installed from this checkout, so no moxi-turns): `mode interactive`.

```
$ moxi launcher preview --harness codex --search
warning: Codex window not raised: model <default> is not in Codex's models cache
warning: live web search is on: Codex searches the web without asking, and Moxi's guards don't check its searches
harness codex, mode interactive, target terminal
argv:
  codex -c check_for_update_on_startup=false -c model_auto_compact_token_limit=10000000 -C <throwaway>/work -s workspace-write -a on-request --search -c 'projects={"<throwaway>/work"={trust_level="trusted"}}'
env:
  MOXI_LAUNCHER_REQUEST=d445a8a6-d82d-40ca-a718-1779c4d08a71
not applied in this mode: access_mode
folder trust: <throwaway>/home/.codex/config.toml does not exist: <throwaway>/work runs trusted for this launch only, written nowhere
[exit 0]

$ moxi launcher preview --harness codex --config web_search="live"
warning: Codex window not raised: model <default> is not in Codex's models cache
warning: live web search is on: Codex searches the web without asking, and Moxi's guards don't check its searches
harness codex, mode interactive, target terminal
argv:
  codex -c check_for_update_on_startup=false -c model_auto_compact_token_limit=10000000 -C <throwaway>/work -s workspace-write -a on-request -c 'web_search="live"' -c 'projects={"<throwaway>/work"={trust_level="trusted"}}'
env:
  MOXI_LAUNCHER_REQUEST=3a9ba4e6-edfa-45c4-8dd8-3e14ce5ddf41
not applied in this mode: access_mode
folder trust: <throwaway>/home/.codex/config.toml does not exist: <throwaway>/work runs trusted for this launch only, written nowhere
[exit 0]

```

## Readings the design gave, and what I found

- Window `--search` counts whatever override stands beside it (minor): `live_search` returns
  at the first `--search` in the window. Fits the code.
- `search` after `config` in `HOST_ORDER` (minor): done; turns' reader confirms the row wins
  over a `config` item of `disabled`, and a passed-on `--option` after it wins and the line
  follows it. Fits.
- Keys read as the started program reads them (minor): `-c`/`--config` take the text before the
  first `=`, trimmed, equal to bare `web_search`; `--option` takes a TOML dotted key by
  `tomllib`, as turns' host does (`_dotted_key` mirrors the host's `_key_parts`). Fits.
- The line is read from flags and passed-on words only (minor): the composer passes
  `flags + extra`, never the prompt or `--brief`. Fits.
- Unknown values such as `LIVE` give no line and no refusal (minor). Fits.
- test_harness_help accepts `row` beside the one reason (minor). Fits.
- `-- --search` to `codex exec` passes the launcher and is refused by Codex (minor): fits; no
  launcher refusal added.
- The row plus a passed-on `--search` gives Codex two (minor): nothing is taken out. Fits.
None forecloses anything.

## Didn't fit the design as written

- Giving the bool `search` row a host spelling of `--option` made `--option` read as a flag
  that takes no value in the pass-through classes, because `_passthrough_classes` keeps the
  first row that names a flag, `[search]` stands before `[config]` in codex.toml, and a bool
  row's flag was always classed `none`. Every passed-on `--option k=v` under the host was then
  refused as a prompt word. Fix (smallest, in catalog.py, a named file): a bool row's spelling
  that carries a value is classed `one`. Weight: minor; it changes no other row's class (the
  whole suite passes), and it holds for a later switch spelled with a value.
- The reader stops at a `--`; the launcher already refuses a second `--`, so that case is
  tested at function level only.

## Owed by the lead

- Windows and macOS runs of packages/launcher, for each test file changed:
  tests/test_compose.py, tests/test_catalog.py, tests/test_harness_help.py. The tests use no
  path separators, no shell quoting, and set the host mode where it would depend on the system.
- A real Codex session was not run.
- No deploy step: no config, setting, store migration, schema number, interface number, verb or
  environment variable was added.
- Only packages/launcher changed; no file outside the 8 named.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 62b10f606dbd285d9f174c1478c2c3926502b0dd .` over both commits and the tree: exit 0, no
findings printed (its only output was uv's two deprecation warnings about the sandbox's
`native-tls` setting). Run again after this section was written, with the same result.
My own read of `git diff 62b10f606..HEAD`: no home path, machine name, user name, token or
key (the by-hand output is shortened to `<checkout>` and `<throwaway>`).
