# Cloud report: browsers account inputs

effort: high

## Start

- Start commit: `79256da3b879879e864734477ea6dd89a5a2ce2d` (on `origin/ci/queue-79256da3b879-786`), checked out as
  `claude/cloud-brw-b10-browsers-account-inputs`.
- Already there: `settings.read(path=, env=)`, the record types, the optional `turns` extra and the conftest fixtures.
  Nothing worked out the account's folders or found a caller, so places.py and caller.py are new, and settings.py
  gains one function.

## What was built, file by file

- `packages/browsers/src/moxi_browsers/places.py` (new)
  - `account()` reads the account's facts with an empty environment: `moxi.paths.home(env={})`, plus
    `moxi.paths.windows_dirs(env={})` on Windows.
  - It raises `NoAccount` (a `PlacesError` with `reason` and `fix`) when there is no user-database entry, when the
    shell gives no AppData folders, or when a folder it names is not a folder.
  - `of_account(facts=None)` gives `Places`: `home`, `config_file`, `state_dir`, `data_dir`, and `env`.
    - `env` is built from the facts alone: `{HOME}` on POSIX; `{USERPROFILE, WIN_PD_OVERRIDE_APPDATA,
      WIN_PD_OVERRIDE_LOCAL_APPDATA}` on Windows, set to the shell's folders.
    - The folders come from `Layout("browsers")`: `config_file(env)`, `state_root(env) / "browsers"` (never
      `state_dir`) and `data_dir(env)`.
  - `moved(places, env=None)` works the three folders out again from the command's own environment, with the same
    `Layout` calls. It compares them with `moxi.accounts.path_key` and returns a `Moved(kind, now, must)` for each
    one that differs.
  - `dir_variables(env=None)` gives the names of the folder variables that are set.
  - `refuse_moved(places, env=None)` raises `MovedFolders`.
  - `for_act(env=None, *, facts=None)` does both steps: the account's places, then the refusal of a moved folder.
  - No name of the core that starts with an underscore is imported, and no variable is obeyed (`MOXI_ANCHOR_HOME`
    included).
- `packages/browsers/src/moxi_browsers/caller.py` (new)
  - `find()` loads turns with `moxi.modules.load("turns", interface=TURNS_INTERFACE)` (2, the lowest interface
    that offers `find`) and calls `api.find(pid=os.getpid())`. It closes the session object in `finally`.
  - It returns `AgentSession(session, harness)` or `Unplaced(reason, detail)`. The reason is one of `NO_TURNS`,
    `TURNS_UNUSABLE` (too old or broken), `LOOKUP_FAILED` (it raised, including turns' `VersionError`, or the
    session had no id or harness) or `NO_SESSION`.
  - `UnfencedTest` is raised on, whether it comes from the lookup, from reading the session or from the close. It
    does not import rounds. The docstring says that no session found is not proof that a person asked.
- `packages/browsers/src/moxi_browsers/settings.py`: adds `read_at(places)`, which is `read(path=places.config_file,
  env=places.env)` afresh at each call, and adds it to `__all__`. The module docstring says it keeps no last-good copy.
- `packages/browsers/tests/test_places.py`, `tests/test_caller.py` (new), and `tests/test_settings.py` (three tests
  and a fixture added).
- `packages/browsers/README.md`:
  - a "Folders" section: the default folders on each system, the refusal of a moved folder and its one line, and the
    cost (a person who moved Moxi's or the XDG folders can't use browsers in this version; removing the variable
    moves no data);
  - a "Callers" section;
  - the intro sentence updated.
  - It names no command.
- `packages/browsers/CHANGELOG.md`: one bullet, first under `## Unreleased`.
- `/.refs-allow`: unchanged. The refs step asked for nothing.
- **Outside the named files:** `packages/moxi-dev/renames.tsv` gains 7 `keep` rows, in sorted place at the top
  (browsers sorts before cache). See decision 1.

## Tests added, and what each proves

test_places.py (every account fact is given in code; the Windows form runs on any system with
`moxi.paths._WINDOWS` and `places._WINDOWS` patched):

- `test_the_default_dirs_on_linux_and_macos` and `test_the_default_dirs_on_windows`: the three folders and `env`
  in each form.
- `test_the_account_is_read_from_the_system_with_an_empty_env` and its Windows twin: the core is asked with `{}`,
  so HOME, `WIN_PD_OVERRIDE_APPDATA` and `MOXI_ANCHOR_HOME` set in the process change nothing.
- `test_an_account_with_no_entry_refuses`, `test_a_windows_account_with_no_appdata_refuses` and
  `test_an_account_home_that_is_not_a_dir_refuses`: `NoAccount`, with words for what is missing and the fix.
- `test_one_moved_dir_refuses_and_is_named` (6 cases): each of XDG_CONFIG/STATE/DATA_HOME and
  MOXI_BROWSERS_CONFIG/STATE/DATA_HOME moves only its own folder. The one-line refusal names the folder, the
  current place, the required place and the variable.
- `test_a_home_variable_moves_every_dir` (MOXI_HOME, MOXI_BROWSERS_HOME, HOME): all three are moved and `for_act`
  refuses.
- `test_the_refusal_names_the_variables_set_and_not_their_values`: the names of the set variables are listed and
  an empty variable is not. The value of a variable that moved nothing does not appear.
- `test_variables_set_to_the_default_dirs_pass` and `test_variables_that_move_none_of_the_three_dirs_pass`: these
  pass.
- `test_a_home_through_a_link_passes`.
- `test_a_dir_in_other_letter_case_passes_where_the_system_folds_case`: skipped on Linux, runs on macOS and Windows.
- `test_an_old_state_dir_under_a_host_label_is_not_picked_up`: the host-name and device-label folders exist and are
  ignored.
- `test_the_anchor_variable_changes_nothing`.
- `test_the_command_env_is_the_process_env_without_one`: `os.environ` is the default.
- `test_a_moved_windows_dir_refuses` (both AppData overrides, MOXI_HOME, MOXI_BROWSERS_STATE_HOME).
- `test_windows_home_and_xdg_variables_move_none_of_the_three_dirs`: USERPROFILE, HOMEDRIVE/HOMEPATH,
  APPDATA/LOCALAPPDATA and XDG_* pass on Windows, and are not listed.

test_caller.py (fakes for the loader and turns, plus the real turns where it is installed):

- A session found gives its id and harness. The object is closed, `find` got `pid=os.getpid()` and the loader was
  asked for interface 2.
- No turns gives `NO_TURNS`.
- A turns too old gives `TURNS_UNUSABLE`, both with a fake loader answer and through the real loader asked for an
  interface turns doesn't offer.
- A lookup that raises (three kinds) and turns' real `VersionError` give `LOOKUP_FAILED`.
- No endpoint gives `NO_SESSION`, with a fake and with the real turns.
- A session with no id or harness, or one that can't be read, gives `LOOKUP_FAILED`, and the object is still closed.
- `UnfencedTest` is passed on from the lookup and from the session, and the object is closed.
- `test_a_session_with_no_xdg_runtime_dir_is_found_by_the_real_turns`: XDG_RUNTIME_DIR and the Moxi runtime
  variables are removed, and turns' runtime folder falls back under XDG_STATE_HOME. A served endpoint there is found
  by the real `find`. **The real turns was installed in this run**, and these tests ran (none skipped).
- `test_a_detached_process_whose_parents_no_longer_lead_to_a_session_is_unplaced`: an endpoint names the test
  process, and `find()` in the test process finds it. A child forks a grandchild and exits, and the grandchild,
  reparented away, gets `NO_SESSION`.
  - A throwaway control run of the same script without the fork found the session, so the result is not trivial.
    That copy was deleted.
  - The test is POSIX only: it skips on Windows, as turns' own endpoint-server tests do.

test_settings.py:

- `test_the_policy_at_the_account_places_is_read_afresh_at_each_use`: default, then 5, then 9.
- `test_a_policy_broken_between_two_reads_refuses` (a TOML syntax error, a check failure, an unknown key): a good
  read, then `ConfigError` naming the file, with no earlier value standing in.

## Suites run (as an unprivileged user, umask 022, UV_PYTHON=3.12)

| Suite | Result | Wall time |
|---|---|---|
| packages/browsers, whole suite (`-n 4`, and again with `-m ""`) | 164 passed, 1 skipped (the case-folding test; Linux doesn't fold case) | ~1 s (2.1 s with uv) |
| packages/moxi-dev, whole suite (its renames table changed) | 2788 passed, 17 skipped | 98 s |
| browsers `tests/test_caller.py`, five times under `-n 2` (sockets and a subprocess) | 19 passed every time | 0.88 s, 0.77 s, 0.96 s, 0.80 s, 0.81 s |
| `moxi-dev check --static` | exit 0: tags, refs, names, ruff, renames, release, pronouns, machine, times and reads all pass | 452 s |
| `moxi-dev check --only lint` | browsers passes (import contracts and deptry). It fails only on the known deptry `_wmi` finding in `packages/moxi-dev/tests/test_kit.py:936` | |

No browser-tier tests are in this package yet, so there are no Playwright skips.

## Failures met and their causes (all fixed before the commit)

- names (MX3): test and helper names that said "folder" or "environment". They now say `dir` and `env`
  (`POSIX_DIR_VARIABLES`, `WINDOWS_DIR_VARIABLES` and `dir_variables` in places.py).
- renames: the core's renamed `HOME` constant makes every `"HOME"` string literal a leftover in files that import
  `moxi.paths`. The test literals were cut to the five that name the variable on purpose, and keep rows cover them
  and the two in places.py (decision 1).
- lint (import contracts): tests imported `moxi_turns` directly, and an optional module may be reached only through
  `moxi.modules.load`. The test endpoint now takes turns' runtime folder from the core's `Layout("turns")` and
  writes the `v2/<name>/hello.json` and protocol (2, 2) itself. `VersionError` comes from the loaded API.
- One zombie appeared after the five runs. It was the grandchild that is orphaned on purpose, left to this
  sandbox's pid 1, which reaped it a moment later. Nothing of mine is left running.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 79256da3b879879e864734477ea6dd89a5a2ce2d .`
gave **exit 0** with no findings on the build commit. The only output was uv's build lines. It was run again after
this report's commit, before the push (see the final message). I also read the diff myself: it has no home path but
made-up test ones, and no machine name, user name, token or key.

## Decisions the design left open

1. **Keep rows in `packages/moxi-dev/renames.tsv`** (minor; forecloses nothing). This file is outside the named
   eight. There were two other ways:
   - leave the renames step failing;
   - spell `HOME` in a way that dodges the check (`dict(HOME=...)`).

   Package commits in this repo add their own keep rows in the same way. The rows are browsers-only and sort above
   every other row, so they merge cleanly. The lead can drop them if another fix is wanted.
2. **A ninth file, `tests/test_settings.py`** (minor). The policy re-read tests live with the other settings tests.
   The brief lists that file as owed on Windows and macOS.
3. **The refusal gives the variables' names and not their values.** The only paths in it are the folder's current
   place and its required place (READING). It is one line, and several moved folders are joined with "; " in that
   line.
4. **Which variable names are listed** (minor):
   - on every system, `Layout("browsers").locators()` (the module's six locators and MOXI_HOME);
   - on Linux and macOS, also HOME, XDG_CONFIG_HOME, XDG_STATE_HOME and XDG_DATA_HOME;
   - on Windows, also the two `WIN_PD_OVERRIDE_*` AppData overrides.

   USERPROFILE, HOMEDRIVE, HOMEPATH, APPDATA and LOCALAPPDATA are not listed on Windows, because the core never
   reads them to place these folders. XDG_CACHE_HOME and XDG_RUNTIME_DIR are not listed either. Comparison is by
   results only, so HOMEDRIVE and HOMEPATH change nothing whether USERPROFILE is set or not.
5. **"A missing home"** (minor; it can be loosened). It is read as no user-database entry, or a named home or
   AppData folder that is not a folder. Both refuse with `NoAccount`.
6. **`places.env` on Windows carries the AppData overrides, set to the shell's own folders.** Layout calls under it
   then never ask the shell again, and tests can give the facts in code.
7. **caller** (minor):
   - `find()` takes no pid: it always looks from this process.
   - A found session with no id or harness is `LOOKUP_FAILED`, not `NO_SESSION`.
8. **The policy read takes the account-only `places.env`.** So config-key overrides from the command's environment,
   if the schema has any, are not read by `read_at`. This follows the design's
   `moxi.config.load(..., env=places.env)`.
9. **Where the comms name behind a session should be asked** (not here). The stage that checks a profile's
   `agents` grant should ask comms, through `moxi.modules.load("comms", ...)`, for the identity bound to the found
   `AgentSession.session` (with its harness). It should do that at the grant check in the approval gate, never from a
   supplied name, and an `Unplaced` caller matches no grant.

## Deploy steps

None. There is no config key, no setting, no store migration and no interface change. module.py, pyproject.toml and
uv.lock are unchanged.

## For the lead before the local checks

- Owed on Windows and macOS: `tests/test_places.py`, `tests/test_caller.py` and `tests/test_settings.py`.
  - The case-folding test runs only there.
  - The real-turns endpoint tests skip on Windows: turns serves no named-pipe endpoint in these tests.
  - The Windows form is otherwise covered on Linux with the platform switch patched.
- `packages/moxi-dev/renames.tsv` is touched (decision 1). Its keep rows quote lines exactly. A later edit to one of
  those seven lines must rewrite its row.
- `moxi config set browsers ...` still writes where the command's environment places the config file. Someone with
  a moved folder who uses it writes to the moved place, which browsers then refuses. The doctor stage is where that
  gets explained.
