# B12 build, second part: the lost refusals and Muse's entries (cloud session)

Branch `claude/cloud-build-leh-b12-2`, started at `4b549517` (the first builder's last code commit), build base `c8606453674171f77c2b6a291c7bbf4991dbc972`. Two of the four pieces of this brief are built: the six refusals (M1 to M6) and slice 3, the entries. Slices 4 and 5 are left: my context had passed the 150k mark after slice 3, and slice 4 works in another area (turns' reader, the rules' line in the runner).

## The six refusals (M1 to M6)

Commit `37121ad2` (loadout: refusals of Muse's hooks that got lost).

What it built:
- **M1.** `CALLS["monitor"]` names `("Bash", "Monitor")`: a guard on `Bash` gets a `monitor` call, handed over as `Bash`. The same on Windows. (In slice 3 `monitor` was also marked not shown to hit by Muse's own name, so an entry that means it takes every call.)
- **M2.** `muse_calls.TYPED`, Codex's words as a sentence: "Text typed into a shell that is already running doesn't reach it". The reach puts it in a hook's reason whenever the matcher means `Bash` and not the typing tool's own name, on all three systems; on Windows after "Muse sends PowerShell commands to the hook". `Read`, `Write` and `Edit` stay `ok`. `chars` is never handed over as a command; with no matcher the call arrives under Muse's own name.
- **M3.** `_start_dir`: a guard starts in the call's folder, else the session's, else the runner's own (`cwd=None`); the `cwd` it is told stays the call's.
- **M4.** `_muse_long` turns `\\?\UNC\server\share\p` into `\\server\share\p` (either case of `UNC`).
- **M5.** `_muse_refusal`: before a call a refusal goes out only as `hookEventName`, `permissionDecision: deny` and the reason, from `_denied`; `decision: block` becomes the same; an empty reason there becomes "A hook refused the call without giving a reason". At other events a block is rebuilt as `decision`/`reason` alone, its reason as given.
- **M6.** `_muse_permission`: at `PermissionRequest` a `decision` with `behavior: allow` and `updatedInput` is left out (the answer is `{}` if nothing else is in it). A `deny` goes on as it is.

Tests:
- `test_hook_reach.py`: `test_muse_shell_and_file_tools_hold_before_a_call` became `test_muse_file_tools_hold_before_a_call` (Read, Write, Edit, on all three systems) and `test_muse_shell_misses_typed_text_on_every_system`. New: typed text with no matcher, Windows' two sentences in order, monitor reaching a hook on Bash.
- `test_muse_runner.py`: the monitor row now arrives as `Bash`. `bash` left the parametrization of `test_a_tool_whose_reach_is_ok_arrives_with_claudes_fields_alone`, since its row is no longer `ok`. No test went. New, through the program itself: for each of Muse's shell tools a refusing guard on `Bash` refuses the call, or the row names what doesn't reach it (the other direction of the reach test); monitor to a hook on `Bash` and on `Monitor`; typed text with no matcher; a `workdir` that is gone; a session folder that is gone; the UNC path; three refusal forms coming out as one; refusals without words; PermissionRequest `allow` with a changed input and `deny`.
- Reach, runner and Grok runner tests: 489 passed. Names check and ruff clean.

## Slice 3. The entries

Commit `4b8d133b` (loadout: Muse's hooks go in its settings.json through the runner).

What it built:
- `takes`: Muse's hook `Kind` is `muse-hooks`; the line "loadout doesn't place hooks for Muse yet" is gone. The permissions line stays until slice 4.
- `hook_files`:
  - `caret()` as in `facts-win-forms.md` section 1; `posix_word()`, which quotes so that sh, bash, zsh and fish read the same (an apostrophe or backslash in double quotes, the rest in single quotes); `table_arg()` (base64url, no `=`).
  - `muse_command(name, windows=...)`: on POSIX the runner, `muse`, the table and the name as such words; on Windows `cd /d <caret(runner folder)>&&.\moxi-loadout-hook.exe muse <base64url> <name>`, no quotes. A runner on a network path raises, and the row reads `off`.
  - `muse_group()` and `muse_matcher()`: the matcher lists Muse's own names only where every call the matcher means has been shown to hit (`native`); `Bash` (which means `monitor` too), MCP, patterns, `TodoWrite` and the "none" tools get no matcher, so the entry takes every call and the runner sorts. Tool events only; `SubagentStart`/`SubagentStop` get `SUBAGENT_ID`; every other event none. Timeout: the runner's, rounded up, plus 1 s.
  - The table: `TABLE_KEYS = {"grok": "hooks", "muse": "muse"}`. `_ledger_hooks`, `_installed_hooks`, `_referenced_hooks`, `prepare_table` and `write_table` work per harness, so a write for one keeps the other's lines. `_write_hooks` keeps the `rules` that stand and writes the file while any of Grok's lines, Muse's lines or rules is left. `muse_servers` is written from Muse's `settings.json` (`a_b` → `a-b`; two names that come out the same get no line). `_referenced_hooks("muse")` reads Muse's entries in both forms.
  - `table_problems(wanted, harness)` checks Muse's lines with Muse's events.
- `entries`:
  - `_muse_hook` writer: Muse's home missing → `missing`; runner missing → `missing` with `RUNNER_MISSING`; else a `hook` entry in Muse's `settings.json` with `runner_hook` and the reach's `partly`.
  - `_grok_hooks` takes Grok's entries alone. `row` (stale when the line changed) and `_hook_table_rows` (missing when the table lacks the line) cover both harnesses. `apply` prepares the table for both.
  - `read_file` opens Muse's `settings.json` with `muse_servers.Settings` for every kind (`_muse_settings`), so the first entry read can't pick the loose reader; `_check_shape` and `_set` test the reader, not the kind. `_edit` adds `schema_version: 1` to a file it makes for a hook.
  - `MUSE_SETTINGS_KINDS` and `muse_settings_record()`: a hook record in Muse's file carries `created_file` like a server's, so the file goes at the last removal in either order. `presence` reads that too.
- `doctor._hooks` names Muse or Grok in its warning.
- `hook_runner`: text each part of an edit adds after the call is joined (the slice-3 note).
- README: a section "Muse's manifest hooks" (which hooks work, what a hook doesn't get, `ask` with approvals off, Windows, the variables, doubles, missing runner, how to take it out) and the list of what each harness gets. CHANGELOG: one entry.

Tests (`test_muse_hooks.py`, new; `test_muse_runner.py`, `test_takes.py`):
- The entry and the table line, status `ok`; the 16 hard names through `cmd.exe` (skipped here, Windows only); `caret`; `posix_word` read back in each shell present; the real runner started by the entry's own string from paths with a space, an apostrophe and non-ASCII letters in every shell present (here sh and bash: zsh and fish aren't installed); the matcher table; a file loadout made, with a hook and a server leaving in either order; a file the person had keeps their keys; a file that isn't strict JSON is refused and untouched; status `ok` after a rewrite like Muse's, and uninstall keeps Muse's keys; two installs write nothing; a changed matcher keeps the old pair in the table until the last write; table gone → `missing`, the doctor's warning and its fix command run; runner gone → `missing`, nothing written; no Muse → nothing made; Claude's, Codex's and Grok's files, Grok's line and Grok's rows byte for byte the same when a hook starts going to Muse; `disable hook:guard@muse` leaves Grok's line and file; uninstall; `muse_servers`.
- `test_takes.py`: `NAMED_OUTSIDE` gains `("hook_files.py", "muse")`, for `TABLE_KEYS`.
- The whole loadout suite at the tip, without browser tests: **2838 passed, 20 skipped** (122 s, `-n 2`). The 20 skipped are the 16 Windows names and the earlier 4. `moxi-dev check --only names packages/loadout`, ruff and `moxi-dev check --only lint packages/loadout` pass. No test was red.

What the next slice must know:
- The rules' line belongs under `rules` in the same table; `_write_hooks` already keeps what stands there, and `_installed_rules` reads it. The rules' entry in Muse's file will be a `hook` record with harness `muse` too, so `created_file` already covers it.
- `muse_matcher` gives `""` for the shell, so the rules' entry takes every call, as the note for slice 4 asks.

## Decisions

- **Muse is absent while its folder holds only a `settings.json` loadout made** (weight: low; it forecloses nothing). That is presence's existing rule. A manifest that drops a hook then leaves the entry standing until Muse has a file of its own; the tests give Muse a file of its own. No change made.
- **A hand-written entry with the same command is not told apart** (weight: medium; left for the lead). Muse runs doubles, and the brief asks the row to say that the hook runs twice. The planner takes an equal group for loadout's (`ok`) and a near one for `blocked`, as for Claude. I didn't build the "runs twice" reason, and the README tells the person not to list it twice.
- **Windows: a runner on a network path reads `off`** (weight: low). `cmd.exe` refuses one as its folder.
- **`posix_word` quotes `%` too, and puts `'` and `\` in double quotes** (weight: low), so that fish reads it as sh does.
- **The "installed for Muse alone, then for Grok alone" test** was built as `disable` for one harness plus the byte-for-byte comparison of Grok's file, line and rows. A scope of one harness doesn't exist in `Scope`.
- **No switch was added.**

## Picture step

No page file changed. The page's words are slice 5's. What changes on the page already: Muse's hook rows read `ok`, `partly`, `missing` or `off` with the reach's reason in place of "loadout doesn't place hooks for Muse yet". A picture has to show a hook item's pane with a Muse row in each of those, at 390 px and wide.

## The cloud session

- **The notes copy** was at `/home/user/moxi-notes`, beside the checkout: 738 MB and 35,388 files, excluding `.git`. I can't tell how long its clone took.
  - I read `cloud-prompt-b12-2.md`, `brief-b12-build-2.md`, `brief-b12-note-2.md` and `b12-build.md` whole, and the lead's note in `brief-b12-build-1.md`. I read in part: `facts-hooks-muse.md` (sections 1, 3 to 6), `facts-win-forms.md` (sections 1 and 4), `facts-hooks-muse-win.md` ("The Windows entry"), `facts-muse.md` ("Hooks"), `facts-claude-hooks.md` (fields and matchers), and the heading list of `versions/design-v14.md`.
  - I didn't read `base-b12-2.md`, `b3-build.md`, `b5-build.md`, `fix-note-b5.md`, `live-b5.md` or `lead-notes.md`, because slices 4 and 5 weren't reached. Every file I was sent to was there.
- **What this session could not do:**
  - The rounds commands (claim, next, check, merge-target, finish, switch).
  - The test machines (mini-2, mac-1, mac1-vm) and `moxi remote run`.
  - The commit step (`moxi repo rules` and its Commit-Check trailer). I committed in the repo's style with `[skip ci]` last.
  - The skills (`commit`, `module-shaping`, `browser-tests`). Without `module-shaping` I added public names in the modules that use them, by CONTRIBUTING's naming rules: in `hook_files` `caret`, `posix_word`, `table_arg`, `muse_command`, `muse_group`, `muse_matcher`, `TABLE_KEYS`; in `muse_calls` `TYPED`; in `entries` `MUSE_SETTINGS_KINDS`, `muse_settings_record`. The names check passes.
- **Installs and workarounds:**
  - `/etc/uv/uv.toml`, the `checker` user, uv and the CA bundle, and `tini`: about 1 minute, in the background beside the reading.
  - `uv sync`: about 2 minutes in the background.
  - A wrapper `/home/checker/run.sh` for the test environment.
  - No Chromium link, since no browser test or page file was touched.
  - Two stalls of my own: a probe left `cat` waiting on stdin (stopped after 2 minutes), and a `sleep` that ran over the foreground limit.
- **Times (UTC):** first command at 16:28:34, last push at about 16:58. Test and check runs took about 9 of the 30 minutes: two whole-suite runs of about 2 minutes each, the rest short runs.
- **Tokens**, from `/root/.claude/projects/-home-user/82ffad25-ce1e-5c26-aaae-0dc4daa3693d.jsonl` at 16:56:22 UTC: input 196, cache read 18,563,970, cache creation 224,673, output 61,401, over 102 requests.

## Hand-in

state: left
left: slice 4, the permission rules through the runner, with turns' reader (nothing of it is in the tree)
left: slice 5, the page's words and the before and after on a real loadout (`b3-build.md`); the README and CHANGELOG for what is built are in
left: the row reason that a hook the person also wrote by hand in Muse's settings runs twice
owed: on Windows (mini-2), the 16 folder names through cmd.exe and the changed test files: uv run --locked python -m pytest -n 2 packages/loadout/tests/test_muse_hooks.py packages/loadout/tests/test_muse_runner.py packages/loadout/tests/test_hook_reach.py packages/loadout/tests/test_hook_runner.py, with a --timeout-s of 600; it passes when all pass, the 16 `test_the_windows_entry_starts_the_runner_in_each_hard_dir` cases included. test_muse_hooks.py and test_muse_runner.py have never run on Windows. What could differ first: the quoting of the `cmd.exe /C` line in that test, and `_python` in test_muse_runner
owed: on macOS (mac-1), the same four files: uv run --locked python -m pytest -n 4 packages/loadout/tests/test_muse_hooks.py packages/loadout/tests/test_muse_runner.py packages/loadout/tests/test_hook_reach.py packages/loadout/tests/test_hook_runner.py; it passes when all pass, the entry started from its own string in zsh included
owed: browser tests: none touched and no page file changed; the loadout browser suite need not be run for these two commits
owed: the five repeats of a timed test: none of the new tests waits on a time bound; the runner's timed tests are as the first builder ran them

The six refusals are in `37121ad2` and slice 3 is in `4b8d133b`. Slices 4 and 5 are left, and nothing of them is in the tree. A fresh builder starts at slice 4 from `4b8d133b`: put the rules under `rules` in the table, which `_write_hooks` keeps; write one Muse entry for all rules, with no matcher; and read commands with turns' public reader. Until then Muse's permission rows read `off` as before, and no row reads `ok` that the notes call otherwise.
