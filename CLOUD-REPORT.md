# Cloud report: usage_cli launch row, its stamp, and own_sessions (launcher)

Start commit: 92a04127e1763ccb0327ab9317cceca6ec288f9a (present after the ci/ fetch).
Branch: claude/cloud-uca-b1-usage-cli-launch-row. Build commit: a8ded919f (the report is the commit after it).

The start commit had none of this work: no `usage_cli`, `MOXI_USAGE_CLI`, `CLI_ENV` or
`own_sessions` anywhere. Everything in the design for this package was built. Nothing in
packages/usage changed.

## What was built, file by file (packages/launcher)

- `src/moxi_launcher/catalog/launcher.toml`: the `[usage_cli]` row exactly as the design
  gives it, after `[tool_limit_list]` (so the Tool limit pair stays together), with a
  comment saying why it has no `requires` and why it is stamped on plain harnesses.
- `src/moxi_launcher/catalog.py`: `USAGE_CLI = "usage_cli"` and `CLI_USAGE_INTERFACE = 16`,
  right after `STOP_USAGE_INTERFACE`.
- `src/moxi_launcher/compose/common.py`: `option_stamps` ends with
  `_stamp(env, "usage", catalog.CLI_USAGE_INTERFACE, "CLI_ENV", level)`, the level being
  the values' `usage_cli` or `off` when the values hold none (an older recorded row being
  replayed). Docstring says so. Every composer reaches it through `Context.options`.
- `src/moxi_launcher/module.py`: interface 9 comment and `INTERFACES` 1 to 9;
  `MOXI_USAGE_CLI` in `SESSION_ENV` ("scrubbed even without usage installed").
- `src/moxi_launcher/api.py`: `own_sessions(env=None, *, timeout_s=1.0) ->
  frozenset[str]`, after `alive`; a line in the module docstring's call list; the name in
  the sorted `__all__`. It reads `REQUEST_ENV` from the mapping (os.environ by default),
  opens the log with `store.reading`, and unions `store.session_ids` over the request id,
  plus (via `queue_store.of_request`) every run's `request_id` and the job's current
  `request_id`. Empty set on no/blank stamp, no log, unknown id; `Busy`/`StoreTooNew`
  propagate from `store.reading`. The log's location is this process's launcher state;
  the `env` argument names only the stamp's source (passing a small mapping to
  `store.path` would have pointed it at a different home).
- `README.md`: "### Usage commands" after "### Tool limits" (levels, inheritance, the
  stamp and scrub, never limited outside a launch, stamped on plain harnesses on purpose,
  nothing stamped until usage offers interface 16, the launcher refuses nothing itself,
  not a security boundary); interface 9's `own_sessions` paragraph after interface 7's.
- `CHANGELOG.md`: one bullet first under "## Unreleased".
- Tests updated for pinned sets: `test_module.py` (INTERFACES; SESSION_ENV; its
  "interface 9 is not offered" check moved to interface 10), `test_kind.py` (interfaces;
  9 now PRESENT with `own_sessions`, 10 BROKEN), `test_compose_env.py` (SESSION_ENV),
  `test_catalog.py` (LAUNCHER_ROWS), `test_catalog_panel.py` (ASSIGNED, labels),
  `test_browser_home_options.py` (the access group's subgroups now end with
  "access/Usage commands"; found by the browser run). Grep for `tool_limit` and
  `MOXI_USAGE_STOP_AT` found no other pin this adds to: the other hits compare exact
  stamp dicts, which stay equal with today's usage (it lacks interface 16).

## Tests added

tests/test_usage_cli_row.py (28 tests):
- row shape: enum off/own/all, default off, requires nothing, fork copy, group/sub/label;
  resolves to off with nothing set;
- a bad value: refused by `--usage-cli` parse with the three values named, by
  `presets check` (`bad-value`, hint naming the values), and at launch from a preset;
- `[defaults]` sets it, a seat preset over `[defaults]`, a typed value over the preset,
  and `--usage-cli own` parses;
- stamp via `option_stamps` for each level, `off` when the values hold none;
- no stamp with a usage lacking interface 16 (option_stamps and a Claude launch);
- one test per composer kind with a stand-in usage exporting `CLI_ENV` at interface 16:
  Claude (plus resume and relaunch), Codex, OpenCode, Pi, the ACP host, a plain harness
  (Grok resolved and composed through `compose.compose`), `off` included in each;
- a plain Grok seat preset with `usage_cli = "all"`: offered, resolved, stamped `all`;
- the scrub: `MOXI_USAGE_CLI` is in the launcher's session_env; a launch inside a session
  carrying `all` gets its own `off` (with usage); without usage installed the child has
  no `MOXI_USAGE_CLI` at all;
- a fork copies each level and stamps it.

tests/test_own_sessions.py (13 tests): no stamp, blank and spaces-only stamp, unknown
request id, no launch log (and none made): empty; the default reads this process's
environment; a Claude launch's minted id (another launch's id absent); a clear's learned
id beside it; a resume's id (for the resume and the launch it resumed); a queued job's two
runs: each run's stamp gives both runs' ids, another job's launch never in the set and
vice versa; a log held past the wait: `Busy`; a newer launcher's log: `StoreTooNew`;
interface 9 loads through `moxi.modules` and answers.

## Suites run (as an ordinary user, UV_PYTHON=3.12)

- launcher whole suite, `-n 4`: 10345 passed, 1 failed, 1 skipped, 232 s (run twice, the
  second on the final code, same result). The failure:
  `test_folder_trust.py::test_a_relative_paths_worktree_opened_through_a_symlink_gets_rules`
  runs `git worktree add --relative-paths`, which this sandbox's git 2.43.0 does not know
  (exit 129, "unknown option"; the option arrived in git 2.48). Sandbox, not this change.
- launcher browser tests, `-m browser -n 4`: 310 passed, 1 failed, 669 s; the failure was
  the access-subgroup pin, fixed, and that file then passed alone (18 passed, 83 s). The
  pinned Playwright wants chromium build 1248 and the sandbox has 1243; the browser ran by
  pointing PLAYWRIGHT_BROWSERS_PATH at a folder of symlinks naming 1243 as 1248 (no
  install).
- five runs of the two new files under `-n 2`: 41 passed each time (1.8, 2.7, 1.7, 1.8,
  1.8 s). The only timed test is the `Busy` one (0.05 s wait on a held lock).
- `moxi-dev check --static`: exit 0 on the final tree (names, ruff, renames, pronouns,
  machine, times, reads all pass). Before that it found two names (MX3) in
  test_own_sessions.py and one renames leftover (a backticked `env` in api.py, where
  renames.tsv records `launch`'s `env` -> `launch_env`); fixed by renaming and rewording,
  no keep row added.
- `moxi-dev check --only lint`: launcher clean (contracts kept, no dependency issues). The
  one finding is in moxi-dev, untouched: `tests/test_kit.py:868 DEP001 '_wmi'` (a
  Windows-only module deptry flags on Linux), so this sandbox's, even with UV_PYTHON=3.12.

## The scan

`moxi publishing scan --ci --rev HEAD --from 92a04127e...` first exited with a hit on the
build commit's message: a session-link trailer line (`Claude-Session: ...`) the session's
commit-attribution note had added. That line was removed from the message (the build
commit was amended and the report re-applied); the scan then exited 0 with no output.
My own read of `git diff 92a04127e..HEAD` found no home path, machine or user name,
token or key.

## Decisions the design left open

- (minor) A replayed row recorded before this row existed holds no `usage_cli`; it is
  stamped `off`, the row's default. Forecloses nothing; nothing reads the stamp yet.
- (minor) `own_sessions` also counts the job's current `request_id` column besides each
  entry of `runs`, in case a run in flight is not yet in `runs`. Harmless if redundant.
- (minor) `own_sessions` reads the launch log at this process's launcher state; its `env`
  argument is only where the request stamp is read from.
- (minor, reported, not built) A child preset of fork kind cannot narrow `usage_cli`:
  `children.FORK_ROWS` (the non-`own` rows a fork child may set) lists only the tool and
  run limits. A fork keeps its parent's level, as the design says. Adding `usage_cli`
  there would be a separate choice.

## Deploy steps

None: no config key beyond the catalog row, no store migration, no setting. Nothing is
stamped until a usage offering interface 16 is installed.

## Before the local checks

- The only change outside the named files is `tests/test_browser_home_options.py`, an
  existing browser test pinning the access group's subgroups.
- The `test_folder_trust` relative-paths worktree test and moxi-dev's `_wmi` lint finding
  are this sandbox's (old git; Linux deptry) and should pass on the lead's machines.
