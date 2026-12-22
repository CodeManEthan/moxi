effort: high

# Report: launcher sign-in by its status answer, and four small test fixes

Start commit: 87d4d69cde5770602a1775846aa4f6ce2ec0c346 (tip of origin/ci/main), on branch
`claude/cloud-lf-launcher-signin`. Build commit: the one after it, "launcher, slots: sign-in
by its status answer, a registry read that waits out a replace".

The start commit had mended none of the five faults. All five are in the build commit.
None was left out.

## What was built, file by file

### Item 1: a harness's sign-in read by its answer, not only by its exit code

- `packages/launcher/src/moxi_launcher/signin.py`
  - `read` now looks up `moxi.harnesses.built_in()[harness].signin_status`. If the core
    declares an answer and its `args` equal the argv the catalog runs (`asked`, after any
    model flag), the reading parses stdout as JSON and reads the declared `signed_in` field.
    This is the same reading as usage's `_run`. A boolean `true` reads `signed-in`, whatever
    the exit code. A boolean `false` goes on where a failing exit went before: the keychain
    item, then a sign-in through the environment (`unknown`), then `signed-out`.
  - Otherwise the exit code decides as before. That covers no JSON object, no boolean in the
    field, no declaration, and a status command different from the declared one.
  - `_ask` now also returns the whole stdout (a 3-tuple).
  - New `_declared_field` and `_answer` helpers.
  - The module's text is updated: states 2 and 5 now say "answers that it is (not) signed
    in", state 6 now says "its last line" (it said "its last stderr line", but `_ask` gives
    stdout's last line first). A new paragraph explains the declared answer and the plain
    `why`.
  - The bound, and a command that can't start, are unchanged (no stdout, so the exit code
    decides; `None` still goes on to the keychain, then the environment, then `unknown`).
- `why` stays plain. When stdout is JSON at all, `why` never quotes its last line. It says
  one of:
  - "claude auth status says it is not signed in"
  - "claude auth status exits N with no boolean loggedIn in its answer"

  Output that is not JSON is still quoted by its last line, as before.
- `packages/launcher/README.md`, "### Sign-ins": one sentence on how a state is read (the
  declared answer, else the exit code), and that a reading never repeats a value of that
  answer. "macOS and the login keychain" still holds and is unchanged.
- `packages/launcher/CHANGELOG.md`: one line under Unreleased.
- `packages/launcher/tests/test_signin.py`: new tests (below). Two fixtures were changed
  (see "Existing tests changed").

Harnesses whose state now reads differently than before. Only Claude Code changes, because
only it has a `signin_status` in the core's table:

| Claude Code's answer | exit | before | now |
|---|---|---|---|
| `loggedIn: true` | 1 | `signed-out` (or keychain / env first) | `signed-in` |
| `loggedIn: true` | other, not 0 | `unknown` (or keychain / env first) | `signed-in` |
| `loggedIn: false` | 0 | `signed-in` | keychain item → `signed-in-keychain`, env sign-in → `unknown`, else `signed-out` |
| `loggedIn: false` | other, not 0 or 1 | `unknown` | as the row above |
| JSON, no boolean `loggedIn` | any | same state | same state, but `why` no longer quotes the answer's last line |

Codex and Pi are unchanged. Neither has a core declaration, and Pi's status command (with
`--model`) is not a declared one anyway. A test pins this.

### Item 2: the slots registry read on Windows while the file is being replaced

- `packages/moxi/src/moxi/files.py`
  - `_windows_retry` is now the public `windows_retry`, with the same body.
  - The core's own calls in `replace` and `_append` use the new name.
  - `_windows_retry = windows_retry` stays as the name `paths.py` calls, so `paths.py` is
    not touched.
  - Added to `__all__` (in its keep-sorted place) and to the module's list of helpers.
- `packages/moxi/CHANGELOG.md`: one line under Unreleased.
- `packages/slots/src/moxi_slots/registry.py`
  - `read` reads through `files.windows_retry` (imported inside the function, as `locked`
    imports `files`).
  - The docstring and the module text now say a Windows read refused during a replace is
    tried again.
  - A refusal past the window still raises the same `RegistryError`, naming the file.
- `packages/slots/CHANGELOG.md`: one line under Unreleased.
- `packages/slots/tests/test_registry.py`: three new tests (below).

### Item 3: four child-feed tests that need turns

- `packages/launcher/tests/test_child_feed.py`: a `needs_turns` mark (skip when
  `modules.available("turns")` is false, reason "turns is not installed") on the four
  tests. No product change.

### Item 4: tests reading the launcher's own sources in the system's encoding

- `packages/launcher/tests/test_crash_discovery.py`, `test_store_v2.py` (both reads in the
  test) and `test_cli.py` (the read of cli.py): `read_text(encoding="utf-8")`.
- Also `packages/launcher/tests/test_wrapup.py:1790`: a read of the package's UTF-8 fixture
  `tests/fixtures/agy-1.5.32-quota-card.txt` with no encoding (a minor reading, below).

### Item 5: five tests defined twice in test_wrapup.py

- `packages/launcher/tests/test_wrapup.py`: the second copy (old lines 2235–2353) is
  removed. That covers the "finding the run's session" test, `busy_lock`, and the four ask
  tests.

## Causes as proved, and how each test failed before its fix

1. Read in code: `read` returned `signed-in` on `code == 0` alone, and `_ask` gave only the
   last line, which for an indented JSON answer is `}`. With the new tests run against the
   start commit's `signin.py`, 20 of them fail. These include:
   - "signed in" with exit 1 and 2
   - "not signed in" with exit 0, 1 and 2 (`why` was "… says }")
   - the no-field, no-boolean and no-object fallbacks (`why` was `}` or quoted the made-up
     address)
   - "not signed in" with exit 0 going to the keychain (all three keychain answers), and
     with an environment sign-in
   - the no-value test for exit 1 and 2 (`}` in `why`, and `["user@example.com"]` quoted)

   The Codex and Pi test passes both before and after, as it should.
2. On the old code, the new test for a read refused twice (with `files._WINDOWS` stood in
   true and a held clock) failed. It raised `RegistryError: … cannot be read: [Errno 13]` on
   the first refusal. The past-the-window test failed because the read was tried once, not
   until `REPLACE_RETRY`. The "tried once elsewhere" test passes before and after.

   I could not reproduce the Windows Errno 13 itself here. The registry's read had no retry
   while every core read of a replaced file has one (`paths.py`, `files._append`). That
   matches the reported failure, but the Windows link is not proved by a run.
3. In an install of the launcher alone (`UV_PROJECT_ENVIRONMENT` outside the checkout,
   `uv sync --locked --package moxi-launcher`), all four fail, and the missing module in
   each is **turns**:
   - `test_parent_instructions_join_the_start_context`: `listen_children.start` returns
     plain text when `children.kept_api()` (turns' `KeptText`) is absent, so the
     `kept, lines = …` unpack fails.
   - `test_feed_notice_and_ask_heading_are_added_to_an_ask_started_fork`:
     `children.can_steer("claude")` is false without turns' adapter capabilities, so no feed
     notice is added.
   - `test_preset_check_warns_when_parent_replies_have_no_feed_queue` and
     `test_preset_check_warns_that_late_report_needs_a_with_prompt_child`: the preset check
     refuses the child ("not built yet on claude, where turns cannot read the turn's text")
     before any warning.

   Proof that turns alone is enough: an install of the launcher plus turns
   (`--package moxi-launcher --package moxi-turns`; turns brings comms and notes with it)
   passes all 39. This is not a product fault: the launcher behaves as documented without
   turns. Neighbour stand-ins were not enough: test 1 needs turns' `KeptText`, and a turns
   stand-in without it reads as "turns too old".
4. Run with Python's preferred encoding set to ASCII (`LC_ALL=C LANG=C PYTHONUTF8=0
   PYTHONCOERCECLOCALE=0`; confirmed `ANSI_X3.4-1968`, utf8 mode 0):
   - The start commit's `test_the_launcher_places_into_slots_at_one_site_only` and
     `test_no_launcher_code_reads_or_writes_pending_compacts_but_prune` fail with
     UnicodeDecodeError. After the fix all three pass.
   - The `test_cli.py` one (`test_no_verb_says_it_is_not_built`) can't fail this way: cli.py
     is pure ASCII.
   - I also confirmed brief_text.py does not decode as cp1252 (byte 0x81).
5. Compared the two blocks: identical apart from two trailing blank lines. Python keeps the
   later definition, so the earlier copy never ran. The file collected 88 tests before and
   88 after, and no name is defined twice now (checked with `ast`). There is no "before"
   failure to show: removing a dead copy changes nothing that runs.

## Tests added (launcher/tests/test_signin.py, slots/tests/test_registry.py)

Every status-command run is a stand-in for `moxi.proc.run`, and the keychain read is a
stand-in too. No real program runs and nothing depends on Linux. The tests are not
`posix`-marked.

test_signin.py:
- `test_claudes_status_command_is_the_one_the_core_declares_an_answer_for`: the catalog's
  `auth status` equals the core's declared args, and the field is `loggedIn`.
- `test_claudes_answer_signed_in_reads_signed_in_whatever_the_exit_code` [0, 1, 2].
- `test_claudes_answer_not_signed_in_reads_signed_out_whatever_the_exit_code` [0, 1, 2]:
  checks the plain `why` and the fix.
- `test_an_answer_that_cant_be_read_falls_back_to_the_exit_code`, for no-json, no-field,
  no-boolean and no-object: exit 0 reads `signed-in`, exit 1 `signed-out`, exit 2
  `unknown`, each with its exact `why`.
- `test_an_answer_not_signed_in_goes_on_to_the_keychain_item`, exit 0 and 1 × keychain
  0/44/36: `signed-in-keychain` / `signed-out` / `unknown` on macOS, and `signed-out` on
  Linux.
- `test_an_answer_not_signed_in_with_a_sign_in_held_in_env_is_unknown`, exit 0 and 1.
- `test_codex_and_pi_still_go_by_the_exit_code`: a Claude-shaped JSON answer changes
  nothing for them.
- `test_no_value_of_an_answer_leaves_in_a_reading`, answer true/false/"yes"/absent × exit
  0/1/2 × linux/macos: no made-up value (`user@example.com`, an org name, an org id, a plan)
  appears in `as_dict()`, `line()` or the fix, and `}` is never in `why`.

test_registry.py (the platform check `files._WINDOWS` and the clock `files.time` are stand-ins):
- `test_a_read_refused_while_windows_replaces_the_file_is_tried_again`: refused twice, then
  read. Gives the registry after 3 tries, inside the window.
- `test_a_read_refused_past_the_retry_window_raises_naming_the_file`: `RegistryError`
  matching `slots.json`, after more than one try, once the held clock reaches
  `REPLACE_RETRY`.
- `test_a_read_refused_elsewhere_than_windows_is_tried_once`: `RegistryError` after
  exactly one try, with no clock movement.

## Existing tests changed

- test_signin.py fixtures `keychain` and `asked`: these stand in for `signin._ask`, whose
  return gained stdout. They now return a 3-tuple. They did not pin the fault; they pin the
  private helper's shape.
- test_child_feed.py (skip marks), test_crash_discovery.py, test_store_v2.py, test_cli.py
  (encoding), test_wrapup.py (the double removed, and the fixture read's encoding).

## Test files changed (the lead owes each a run on Windows and macOS)

- packages/launcher/tests/test_signin.py
- packages/launcher/tests/test_child_feed.py
- packages/launcher/tests/test_crash_discovery.py
- packages/launcher/tests/test_store_v2.py
- packages/launcher/tests/test_cli.py
- packages/launcher/tests/test_wrapup.py
- packages/slots/tests/test_registry.py
- also packages/slots/tests/test_windows_worker.py on Windows (unchanged, read only)

## Suites run

Each was run once, from its own folder, as an ordinary user, umask 022, `-n 4`, with
`PLAYWRIGHT_BROWSERS_PATH` pointing at a folder of symlinks for build 1248.

| package | result | wall time |
|---|---|---|
| launcher | 10554 passed, 2 skipped, 0 failed | 270 s |
| slots | 707 passed, 4 failed | 69 s |
| moxi (core) | 6425 passed, 185 skipped, 1 failed | 127 s |

Skips:
- launcher: "needs node and the root npm ci", and "needs git 2.48" (the git here is 2.43).
- moxi: Windows-only, macOS-only and systemd-user-manager tests.

Failures, all judged this sandbox's or a flake, none in code this change reaches:
- slots `test_live_slots.py::test_the_teardown_refuses_while_a_slot_is_busy`,
  `::test_remove_kills_only_idle_unoccupied_unheld_slots` and
  `::test_remove_all_free_skips_and_says_why`. Each times out "waiting for sleep in the home
  pane": tmux's `pane_current_command` never reads `sleep` here. The same three fail at the
  start commit with my change stashed.
- slots `test_launch_shell_hook.py::test_a_slot_whose_run_ends_shows_its_shell_window`.
  It timed out "waiting for slot 1's shell window again" under `-n 4`. The file run alone
  passes (7 passed), and it passed at the start commit too. It's a live tmux test under load
  and doesn't touch the registry's read path on Linux, where `windows_retry` is one call.
- moxi `test_proc_run_end.py::test_a_second_interrupt_during_the_grace_kills_at_once`. A
  60 s gap where under 30 s was expected, under `-n 4` load. Run alone it passes with my
  change (0.4 s) and without it (12 s). It doesn't touch files.py.

Item 3 counts for test_child_feed.py:
- whole workspace: 39 passed before, 39 passed after
- launcher alone: 35 passed and 4 failed before, 35 passed and 4 skipped after

test_wrapup.py collected 88 tests before and 88 after.

Five runs under `-n 2`. The new tests hold their own clock and stand in for processes, so
none really waits; they were run anyway:
- test_registry.py's three new tests: 3 passed in each of the 5 runs.
- test_signin.py whole file: 56 passed in each of the 5 runs.

Static checks:
- `moxi-dev check --static`, after fixing one finding of mine: exit 0, every step passes.
  The finding was MX3 on a test name that said "environment"; the test is now
  `…_held_in_env_…`.
- `moxi-dev check --only lint`: exit 1, from the known deptry `_wmi` finding in
  packages/moxi-dev/tests/test_kit.py only. Nothing in the touched packages.

## Decisions (choices the design left open)

- **Minor:** the `why` for a JSON answer. For any stdout that parses as JSON (an object
  without the field, a non-boolean field, an array), `why` gives plain words ("exits N with
  no boolean loggedIn in its answer") rather than the last line. That last line can carry
  a value, for example `["user@example.com"]` on one line. Output that is not JSON keeps
  today's last-line quote (e.g. "Not logged in"). This forecloses nothing.
- **Minor:** "the catalog's status command is the same one" is read as the full argv after
  the program, model flag included, equal to the declared `args`. The core's shipped rows
  (`built_in()`) are read, not the config-joined table, as usage does.
- **Minor:** `_ask` returns stdout as a third value. Two existing test fixtures that stand in
  for it were changed to match.
- **Minor:** the core's retry was renamed to the public `windows_retry`, and its own calls
  use that name. `_windows_retry` stays as an alias only because paths.py (which this
  change may not touch) calls it; a later change can move paths.py and drop the alias.
  No core test of the retry existed, so none was added; the slots tests cover it through a
  stand-in.
- **Major (version floor, left alone):** slots now calls `moxi.files.windows_retry`, which
  is new and not yet released. slots' requirement `moxi>=0.1.14,<0.2` was not raised, as
  the rules say. A slots installed beside an older core would fail at the registry read
  with AttributeError. The release has to raise the floor to the core version that ships
  `windows_retry`.
- **Minor:** also fixed `test_wrapup.py:1790`, a no-encoding read of the package's own UTF-8
  fixture, in the file item 5 already touches. On cp1252 it would decode to mojibake rather
  than fail.
- **Minor:** the README's "macOS and the login keychain" quotes "Not logged in"; I left it,
  since it still holds.

## Deploy steps

None. No config, settings or store migration.

## Before the local checks

- Run on Windows: all the test files listed above, plus slots' test_windows_worker.py.
- The version floor above is the release's to set.
- The four item-3 tests skip in a launcher-only install and run in the whole workspace.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from
87d4d69cde5770602a1775846aa4f6ce2ec0c346 .` ran after both commits: exit 0, with no
output besides uv's own deprecation warnings about its TLS setting. It ran again after this
section was added, also exit 0.

I also read `git diff 87d4d69..HEAD` for home paths, machine names, user names, tokens and
keys. The only token-like value is the tests' made-up `made-up-token`, and the only address
is `user@example.com`.
