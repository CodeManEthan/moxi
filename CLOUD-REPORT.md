# Cloud report: accounts-list B1 (core accounts setting)

Start commit: `7b8491c9dd51f0e08a6d0833e2d9593ba053274f` (present; branched from it).
Branch: `claude/cloud-al-b1-accounts-list-core`.

## What was built, file by file

- `packages/moxi/src/moxi/settings.toml`: new core key `accounts` (type list, default `[]`,
  after `harnesses`), with a comment block giving each field.
- `packages/moxi/src/moxi/_harness_rows.py`: every shipped row gains `accounts` (claude and
  codex true, the rest false) and `signin_status` (claude:
  `{"args": ("auth", "status"), "signed_in": "loggedIn", "tier": "subscriptionType",
  "plan_id": "planTier"}`; the rest None). Docstring updated.
- `packages/moxi/src/moxi/harnesses.py`: `Facts` gains keyword-only `accounts` and
  `signin_status` (from the shipped row only; a setting row gives neither; `table()` carries
  them onto a shipped harness's joined row). New `SigninStatus` dataclass. New
  `install_place(name, env)` (home from `moxi.paths.home(env)` + `.local/bin/<program>`,
  `.exe` on Windows; only claude has an install folder, in `_INSTALL_DIRS`) and
  `binary(name, env)` (first program on `env`'s PATH via `shutil.which`, else the install
  place when it is an executable file; else None), matching cache's `claude_binary` /
  `install_place`. Cache is untouched.
- `packages/moxi/src/moxi/accounts.py` (new public module): `Account` dataclass (`id`,
  `harness`, `name`, `home` as written, `home_dir` resolved, `default`, `configured`);
  `configured()` with all the row checks (raises `ConfigError` naming row + fix);
  `listed(harness=None, env=None)`, `default(harness)`, `by_id(account_id)`,
  `account_for_path(harness, path)` (deepest home that holds the path, by `path_key`; homes
  only), `env_for(account)` (`{own_dir_env: home}` or `{own_dir_env: None}` for
  `home = "default"`; `{}` for a harness without a variable), `path_key(path, env)` (the one
  compare rule: `~` from env's home, abspath, realpath, casefold on Windows/macOS). Implicit
  accounts for every harness in the table that has no configured row: id = harness name,
  home = the process's own variable's value or "default", home_dir = `harnesses.own_dir`.
- `packages/moxi/src/moxi/place.py`: `Harness` gains keyword-only `more_skills` /
  `more_agents` and `account_dirs(kind)`; `harnesses()` fills them for a kind whose folder is
  the built-in one, from `accounts.listed`, deduped by `path_key` (realpath) against the
  row's own folder and each other. `plan()` adds, after the items' own steps and before the
  removals, one step per item per extra account folder (`_Planner.account_steps`; the step's
  `item` is the original item, no `dest`, so the ledger entry is a normal harness placement).
  A refused `accounts` setting gives no extras. Module and `plan` docs updated.
- `packages/moxi/src/moxi/_settle.py`: the install's skills step keeps the account steps
  (it previously kept only removals after `len(items)`), and "the module already has
  placements" now reads from the removals rather than `len(steps) > len(items)`.
- `packages/moxi/src/moxi/_guard_impl.py`: `places_of` adds a HARNESS place for each
  configured account's home read from that env's core config (`_listed_homes`; never raises).
- `packages/moxi/src/moxi/doctor/_run.py`: `_account_rows()` in check 10 on module `moxi`:
  a `warn` for a refused setting (problem + fix + file), and per configured account a
  `warn` when its folder is gone, is not a folder, can't be read, or can't be placed. Never
  `fail`. No rows when there are no configured rows. Doc list updated.
- `packages/moxi/README.md`: harness table gains the two facts and which rows have them;
  `binary`/`install_place`; new "Accounts" section (format, checks, path rule, shipped
  default, placer/doctor behaviour, the `moxi.accounts` readers); the "outside its own
  folders" bullet names account folders.
- `packages/moxi/CHANGELOG.md`: Unreleased entries. Version not bumped (the repo keeps
  changes under Unreleased).
- Tests: `packages/moxi/tests/test_accounts.py` (new); `test_config_page.py` and
  `test_config_set.py` (core key list pins gain `accounts`; default `[]` asserted).
- `packages/ui/tests/test_browser_settings.py` (outside packages/moxi, one line): the core's
  "More" line pin becomes `"12 settings: memory caps, memory gate, how skills are placed,
  harnesses, accounts"` (follows from `moreWords` in `web/src/settings-model.ts`: groups,
  then ungrouped labels in schema order). The repo rule says to update every test pinning
  the set; leaving it would break the browser tier. Lead: drop it if you prefer a ui stage.

14 files in all, under the ~15 cap.

## Tests added (test_accounts.py, 42 tests) and what they prove

- no rows: one implicit account per harness at its own folder, default, env_for removes the
  variable; implicit follows the process's `CLAUDE_CONFIG_DIR` and env_for sets it; by_id.
- configured rows replace the implicit account of their harness; `~`, relative and
  "default" homes; sole row is default; default/by_id/env_for; "default" home ignores the
  process's variable.
- 16 parametrized refusals: bad ids, repeated id, opencode/grok refused with "its home
  variable does not separate transcripts and sign-in", unknown harness, second default,
  several rows no default, same home, nested both ways, `~/.claude/` vs default, unknown key
  (`plan`), non-bool default, missing name, non-table row. Homes of two harnesses are not
  compared. Homes reached through a link are the same home.
- path_key: `~`, relative, symlinks; case folding toggled; shipped fold only on Windows/macOS.
- account_for_path: containing home, the home itself, `~` path, outside → None, other
  harness → None, through a link.
- shipped facts: only claude/codex have `accounts`; only claude `signin_status` with its
  fields; a setting row gives neither.
- binary: none → install place → PATH wins; harness without an install place on PATH only;
  unknown harness None.
- placer: a skill goes to both listed claude accounts, then keeps; removing an account from
  the list removes its placement; an account `skills` folder linked to another's is placed
  once and the link stays; a row with its own folder gets no account dirs for that kind; a
  refused setting places as before.
- guard: listed account homes are HARNESS places and guard a file inside; a refused setting
  adds none.
- doctor: nothing with no rows; gone folder warns (not fail); a file in place of a folder;
  an unreadable folder (skipped on Windows or when the user reads everything); refused
  setting warns with the fix.

No added test waits on time, a process or a socket, so no five-times runs were needed.

## Suites run (as an unprivileged user, `-n 4`)

- packages/moxi full suite, final: **5589 passed, 2 failed, 163 skipped, 66 s** (wall 68 s).
  The 2 failures are `test_units_systemd.py::test_systemd_analyze_verifies_every_generated_file`
  and `::test_systemd_analyze_reads_the_path_line`: `systemd-analyze` prints "Failed to
  connect to system bus: No such file or directory" — the sandbox has no system bus. Not
  this change's.
- First full run also failed `test_config_page`/`test_config_set` key-list pins; fixed.
- Targeted: test_accounts, test_config_page, test_config_set, test_place, test_settle,
  test_harnesses, test_doctor_run: 754 passed.
- ui browser test (`-m browser`) could not run: the repo's Playwright wants
  `chromium_headless_shell-1248`, not the sandbox's build. Not run; the edit is by reading.
- Static: `moxi-dev check --only refs|names|ruff|renames|pronouns|machine|times` all clean
  after fixes (MX3 folder names, renames' `"HOME"` literal — the new test reads the fence's
  home via `moxi.paths.home()` instead). `--only lint`: everything kept except
  moxi-dev's own tests (`tests/test_kit.py:820 DEP001 '_wmi'`), a file this change does not
  touch — pre-existing / Linux sandbox (Windows-only module).

## Scan

`moxi publishing scan --ci --rev HEAD --from 7b8491c9d .`: first run exit 3, one hit:
the build commit's `Claude-Session:` trailer ("session-link"). I removed that trailer from
the build commit message (kept `Co-Authored-By`) and re-ran: **exit 0**, no output beyond
uv's build lines. My own read of `git diff 7b8491c9d..HEAD` found no home path, machine
or user name, token or key.

## Decisions the design left open

- `signin_status` field mapping (minor): the design gives `loggedIn`,
  `subscriptionType`/`planTier` for "signed in, tier and provider plan id"; I took tier =
  `subscriptionType`, plan id = `planTier`. B6 can swap it in the shipped row alone.
- `by_id(account_id)` returns None for no match, `default()` None for an unknown harness
  (minor). The parameter is `account_id`, not `id` (repo rule on shadowing builtins).
- `env_for` returns a one-entry mapping `{variable: value or None}`, None meaning remove
  (minor; usage's `AccountHome` keeps `variable`/`value` separately).
- Implicit accounts exist for every harness in the table, including ones with no folder
  (`home_dir` None) so "every harness has a default account" holds (minor).
- The setting is refused whole on any bad row (as usage does); readers that must not fail
  (placer, guard) treat a refused setting as no rows; the doctor names it (minor).
- Placer extras come after all item steps rather than interleaved, so `steps[:len(items)]`
  stays one per item for existing callers. Loadout (`planner.py`) only applies its items'
  own steps and removals, so loadout does not yet place into extra account folders: a later
  stage (or a loadout change) should apply `steps[len(items):]` non-remove steps (major-ish
  for loadout users with several accounts; forecloses nothing).
- The install folder is a constant in `harnesses.py` (`_INSTALL_DIRS`), not a row fact,
  since the design names only two new facts (minor).
- The guard reads only configured accounts (implicit ones are the process's own folders,
  already guarded). It reads the core config at guard init (a read, under pytest only).

## Deploy steps

None: nothing ships with a row. To try it, add `[[accounts]]` rows to the core config
(`moxi config moxi path`).

## For the lead before the local checks

- One edit outside packages/moxi: `packages/ui/tests/test_browser_settings.py` line 196.
- Run the ui browser tier locally to confirm that line.
- The moxi-dev `_wmi` DEP001 lint failure is not from this change.
