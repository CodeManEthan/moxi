# Cloud build report: Pi's root, header, setting, api name and guard row (sessions)

## Start point

- Branch `claude/cloud-pi-b14-sessions-root`, fetched and checked out; `git rev-parse HEAD`
  was `14b4528bea798a4b3eb35f45260b16c250a02a40`, as required. Built on top of it.

## Commits

1. `57f87cc4f` sessions: Pi's root, its header, the pi.root setting and api.pi (slice 1)
   - `src/moxi_sessions/source.py`: `pi_root(env=None)` (config `pi.root` when env is
     None, else `PI_CODING_AGENT_SESSION_DIR`, else the agent folder's `settings.json`
     `sessionDir` when a non-empty string, else `own_dir("pi", env)/sessions`; the agent
     folder from the core row via `harness_table.own_dir`); `_pi_settings_dir` (never
     raises; missing / unreadable / non-UTF-8 / non-JSON / non-object / bad `sessionDir`
     give None); `pi_header(source, handle, end)`; module docstring roots paragraph;
     `Header` docstring gains Pi's line; `pi_root` and `pi_header` in `__all__`. Not in
     `FILE_HEADERS`, `ROOT_KEYS`, `root()`, `root_origin`, `roots()`.
   - `src/moxi_sessions/settings.toml`: `[pi.root]` after `[antigravity.sessions]`, type
     path, default "", read use, label "Pi sessions", doc in the rule's order; no `common`.
   - `src/moxi_sessions/api.py`: `pi` in `_HOMES`' module names; docstring names `pi` among
     interface 8's names and gains the `pi` line in "Each harness's mapping".
   - `.refs-allow`: two lines for source.py (`PI_CODING_AGENT_SESSION_DIR`, `sessionDir`).
   - tests: test_pi.py, test_api.py, test_settings.py (below).
2. `8f3e50064` sessions: the transcript-read guard judges Pi's tools (slice 2)
   - `readguard.py`: `CALLS["pi"] = ("read", "grep", "find", "ls", "bash", "powershell")`
     after codex; `_named(harness, ...)` dispatches Pi's calls to `_pi_named` by the call's
     harness (so Claude's capitalised tools and Pi's lower-case ones never cross);
     `read` by `path` (reaches_below False), `grep`/`find`/`ls` by `path` or cwd
     (reaches_below True; `find`'s pattern not joined), `bash` via `commands(text, "sh")`,
     `powershell` via `commands(text, "powershell")`; the shell-word judging is factored
     into `_shell_named`, used by Claude's/Codex's `Bash` unchanged. Module docstring
     ("What it refuses", the Cowork paragraph) names Pi's tools and codemode.
   - `guards.py`: registration (below); docstring and `doc=` name Pi's tools.
   - README.md and CHANGELOG.md for the whole stage; tests/test_guard.py.
3. `95a8aebf2` sessions: Pi's session folder is placed under the home by pi.home_placed
   - A fix for the static `renames` step (see Static steps). The `~` helper moved from
     source.py into `pi.home_placed(value, env)` (pi.py, added to its `__all__`), so
     source.py and tests/test_pi.py no longer import `moxi.paths`; test_pi patches
     `"moxi.paths._WINDOWS"` by its string target. One test name in test_guard.py said
     "working_directory" (names step MX3); renamed to `..._work_dir`. Made as its own
     commit since slice 1's commit was sealed once slice 2 started.
4. `cloud report [skip ci]` (this file), to be dropped by the lead.

## Tests added or changed

tests/test_pi.py (slice 1):
- `test_the_root_is_the_agent_dirs_sessions_by_default`: default `~/.pi/agent/sessions` under
  the env's HOME; `PI_CODING_AGENT_DIR` set gives `<it>/sessions`; empty reads as unset.
- `test_the_variable_wins_over_pis_settings_and_an_empty_one_reads_as_unset`: variable wins
  over `sessionDir`; empty variable falls to settings; `~/x` and bare `~` under env's home.
- `test_a_session_dir_in_pis_settings_wins_over_the_default`: absolute, `~/`, and a
  relative `sessionDir` (taken as given, as Pi does).
- `test_a_bad_settings_file_falls_through_to_the_default` (8 cases): garbled, list,
  string, empty / int / null / list `sessionDir`, no `sessionDir`.
- `test_a_missing_or_unreadable_settings_file_falls_through`: missing, non-UTF-8, a folder
  where the file would be.
- `test_a_projects_own_pi_settings_are_not_read`: cwd with `.pi/settings.json` ignored.
- `test_the_configured_root_wins_over_the_variable` (`own_config`): `pi.root` wins over the
  variable with no env handed in; an env handed in reads the rule alone.
- `test_the_root_on_windows` (`moxi.paths._WINDOWS` patched true, USERPROFILE): default
  under USERPROFILE (HOME ignored), `~\` expansion in variable and `sessionDir`, drive and
  UNC paths in both taken as given.
- `test_the_research_pairs_headers`: parent and fork give harness, session id, cwd,
  started, parent (None / "parent1"), version UNKNOWN, `extra`; `as_dict()` JSON-ready.
- `test_a_header_takes_the_session_id_from_the_head_when_the_source_names_none`.
- `test_an_unreadable_head_names_the_harness_and_ids_alone` (no JSON, not a session line,
  newer version): `Header(harness="pi", session_id=..., agent_id=None)`; JSON-ready.

tests/test_api.py: schema key list gains `pi.root` after `antigravity.sessions` and the
path-key loop checks it (path, "", use, env None); new
`test_interface_8_holds_pis_session_file_reader` (`api.pi is moxi_sessions.pi`, `"pi" in
api.__all__`). Interface pins unchanged.

tests/test_settings.py: `COMMON` unchanged; new
`test_pis_root_has_its_label_and_shows_under_more` (label, not common, count within
`COMMON_MAX`).

tests/test_guard.py (slice 2):
- `test_the_guard_is_declared_as_turns_reads_it` (existing) also asserts
  `readguard.CALLS["pi"]`; its `g.calls == {claude, codex}` and `problems() == []` pin
  today's turns. The loader tests are unchanged and pass.
- `test_the_pi_row_is_declared_once_turns_guard_table_lists_pi`: monkeypatches
  `moxi_turns.guards.HARNESSES` to add "pi", reloads `moxi_sessions.guards`: `calls` holds
  the Pi row and `problems() == []`; then undoes and reloads, back to no Pi row.
- `test_pis_read_under_any_root_is_refused_and_elsewhere_runs`: Claude transcript (no
  `--harness`), Codex rollout (`--harness codex`), OpenCode db (`--harness opencode`),
  `~` path refused; elsewhere, settings.json, and no `path` allowed.
- `test_pis_grep_find_and_ls_are_judged_by_path_or_work_dir` (x3): by path, by cwd when no
  path, elsewhere allowed, a path above a root passes.
- `test_a_pi_find_is_judged_by_its_path_alone`.
- `test_pis_bash_and_powershell_commands_are_judged`: `cat <path>`, `bash -lc`,
  `Get-Content <path>` refused (refusal names `moxi sessions read <session>`, and
  `--harness codex` for a rollout); `moxi sessions find ...` escaped in both dialects.
- `test_each_harness_s_tools_are_its_own`: Claude's names under "pi" and Pi's names under
  "claude" and "codex" are not judged; `codemode` is not judged.

No test waits on time, a process or a socket, so no five-times runs were needed.

## Suites run (as an unprivileged user, UV_PYTHON=3.12, -n 4)

While building: the slice files plus test_harnesses, test_source, test_grok_source,
test_grok_consumers, test_archives, test_cowork_guard: 195 passed (last run, 3.5 s).
test_harnesses.py passes unchanged.

Whole default suite at `95a8aebf2`, three runs, 79 files, every file in exactly one run:

| run | passed | failed | skipped | errors | wall |
| --- | --- | --- | --- | --- | --- |
| tests/test_[a-f]*.py | 490 | 0 | 8 | 0 | 9 s |
| tests/test_[g-o]*.py | 265 | 0 | 1 | 0 | 3 s |
| tests/test_[p-z]*.py | 1064 | 0 | 0 | 0 | 7 s |

The 9 skips are Windows-only tests (test_archives_windows.py, test_opencode.py's Windows
long paths). No failures, so nothing to put down to the sandbox.

## Static steps

`uv run --locked moxi-dev check --static` from the repo root (root's git given the
checkout as safe.directory):
- First run at `8f3e50064`: names fail (MX3, a test name with "directory") and renames fail
  ("string lookup still names 'HOME'" in source.py and test_pi.py). The renames step
  flags `"HOME"` string literals in any file that imports `moxi.paths` (the core's row
  renaming its `HOME` constant to `HOME_ENV`) unless renames.tsv (in moxi-dev) holds a
  keep row. source.py's two existing `"HOME"` lookups (`_home`, `grok_root`) were flagged
  only because slice 1 made source.py import `moxi.paths`. Fixed in commit 3 without
  touching moxi-dev: the helper moved to pi.py (no `"HOME"` literal there).
- Second run at `95a8aebf2`: exit 0. tags, refs, names, ruff, renames, release, pronouns,
  machine, times, reads all pass; lock, stamps, web, sync, lint "not run" (the --static
  shape).

## Scan

See the final message for the scan's exit code (run after this commit, over
`14b4528..HEAD`).

## Pi's package

`npm pack @earendil-works/pi-coding-agent@1.9.0` succeeded (scratch folder outside the
checkout). What it shows:
- main.js: `sessionDir = --session-dir ?? (env PI_CODING_AGENT_SESSION_DIR ?
  expandTildePath(it)) ?? settingsManager.getSessionDir()`; an empty variable is skipped.
- settings-manager.js: `getSessionDir()` returns `normalizePath(sessionDir)` when truthy;
  settings are `<agentDir>/settings.json` deep-merged with `<cwd>/.pi/settings.json`.
- utils/paths.js `normalizePath`: `~` alone becomes the home; `~/` (and `~\` on win32)
  joined under `homedir()`; a `file://` URL becomes its path; on win32 an MSYS/WSL drive
  path (`/c/...`, `/mnt/c/...`) becomes `C:\...`; anything else, a relative path too, is
  returned as given (so a relative `sessionDir` is relative to Pi's own working directory).
- sessions follows this, with two differences, both minor: the home is the env's
  (`moxi.paths.home(env)`), not the reading process's, as the design asks; and a
  `file://` value or an MSYS-style drive path on Windows is taken as given, not converted
  (the design said "any other value is taken as given"). A relative `sessionDir` is taken
  as given, as Pi takes it.

## The guard's registration

guards.py reads `importlib.import_module("moxi_turns.guards").HARNESSES` when it is
imported (as doctor.py already reads turns' loader) and declares
`DECLARED_CALLS = {h: tools for h, tools in CALLS.items() if h in that table}`. Today that
is the Claude and Codex rows, so the guard loads with no problems and every harness keeps
its guard. `readguard.CALLS` keeps the Pi row and `decide` judges by it. When turns adds
`pi` to `moxi_turns.guards.HARNESSES` (and hands Pi's calls to its guards), the Pi row is
declared with no change to sessions' code. Plainly: the Pi row is live only once turns'
guard table also lists `pi`, not on the day this stage lands. On that day the existing
`test_the_guard_is_declared_as_turns_reads_it` assertion `g.calls == {claude, codex}`
pins today's turns and will need the Pi row added (a test change only).

## Layout record

None is kept: nothing in this stage reads which layout the root holds.

## Decisions

- `pi.root` not common (minor): sessions already has 7 common keys (`COMMON_MAX`); it shows
  under More. No other key demoted. Forecloses nothing.
- `api.pi` joins interface 8 with no bump (minor, the lead's decision, followed): docstring
  and CHANGELOG Unreleased name it; INTERFACES, module.py and version 0.2.11 unchanged.
- Header `version` UNKNOWN; `extra` holds `format_version` (line 1's format version) and,
  for a fork, `parent_session` (the parent's file as written) (minor). `parent` is the
  parent's session id. Forecloses nothing; the names are new keys in `extra`.
- Guard registration filtered by turns' table at import (major-ish, the lead's decision,
  followed). A turns that lists `pi` in its table before it can hand Pi calls over would
  simply declare a row that is never called.
- `pi.home_placed` (minor): the `~` helper lives in pi.py as a public name (in
  `pi.__all__`) rather than in source.py, to keep source.py clear of `moxi.paths` and the
  renames step's `"HOME"` rule without adding keep rows to moxi-dev's renames.tsv. It
  reads the core's private `moxi.paths._home_relative` so that `~\` follows the core's
  Windows flag exactly as `own_dir` does. If the lead prefers it in source.py, the
  alternative is keep rows for source.py's and test_pi.py's `"HOME"` lines in
  packages/moxi-dev/renames.tsv.
- `pi_root` uses the literal `"PI_CODING_AGENT_SESSION_DIR"` (as `grok_root` uses
  `"GROK_HOME"`), with no `_ENV` constant in sessions: the variable is Pi's, and
  CONTRIBUTING puts a non-Moxi variable's constant in the core.
- The settings doc for `pi.root` adds that a project's `.pi/settings.json` or a one-run
  folder is not read; it doesn't name Pi's `--session-dir` flag, since the refs check
  refuses a `--flag` the repo doesn't define.
- README: the "Four settings name the first root" paragraph was already incomplete (no
  muse/antigravity); I added a sentence for `pi.root` and left its count alone.

## Files

13 files: the 11 named, plus `.refs-allow` (two lines for source.py) and
`src/moxi_sessions/pi.py` (`home_placed`, its import of `moxi.paths`, `__all__`).
settings.py was not changed: its docstring doesn't claim a complete list of root keys.
No other package changed.

## Left / not built (by design)

Pi in `HARNESSES` and the 14 per-harness tables, Pi's listing, `root()`/`root_origin`/
`roots()` for Pi, doctor/CLI/page/connector, turns' Pi support and any Pi launch, and the
live proof of a refused Pi read are later stages. No deploy step for the lead.

## Environment notes

Tests ran as an unprivileged user with uv trusting the system certificates and
UV_PYTHON=3.12, as instructed. No sandbox-caused failures occurred.
