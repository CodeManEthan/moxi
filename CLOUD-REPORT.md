# Build report: stage B7, rounds-sweep-on (cloud session)

Branch `claude/cloud-build-sas-b7`, cut at the base `a1b34f74b9e9cf30c4f59bcb3f5304510d113dbb`.
One slice, one commit of work. This file stands in for `b7-build.md` in the round's folder.

## Slice 1: B7, the whole stage

**Commit:** `3d4b360ac29fb79131fdd954887dd4278c85efad`, "rounds: ship the sweep of leftover
folders on, with a key of its own for refs". 14 files, all in `packages/rounds`.

**What it built**

- `settings.toml`: `sweep.armed` and `sweep.at_start` default to true, with new `doc` and
  `line` texts that say how to switch each off. New key `sweep.refs_armed`, a bool that
  ships false, after `sweep.grace_hours`.
- `cli.py`, `drop --leftovers`: the settings are read once and handed to the sweep. With
  `--refs --remove`, while `sweep.armed` or `sweep.refs_armed` is false, the run is a dry
  run for folders and refs alike, prints both lists, and is refused (exit 3). The refusal
  says the removal needs both keys, says which is false, and gives the fix. Only while
  `sweep.armed` is true does it add that the same command without `--refs` removes the
  folders alone. Ref removal is also tied to `sweep.refs_armed` directly where the
  account is asked for. The dry-run headers and the `then:` lines name every key that is
  off. The verb's long text, the `drop` help and the `--remove` help no longer say "until
  sweep.armed is true". The refusal of `--remove` while `sweep.armed` is false now says
  the sweep is switched off.
- `doctor.py`: the `leftovers` row's fix is the removing command by default, and says the
  sweep is switched off, with the key, where `sweep.armed` is false.
- `module.py`: the text of the optional link to turns says the sweep runs at a session's
  start unless `sweep.at_start` or `sweep.armed` is set to false.
- `sweeping.py`, `ci_refs.py`, `listeners.py`: docstrings say what the code does now.
- `README.md`: the sweep's part opens with "on from install" and the switch
  (`moxi config set rounds sweep.armed false`), then what the switch does not cover; a
  paragraph on refs on a remote and `sweep.refs_armed`; a part "What the removal
  promises, and its limits" (rounds made it, the work ended, uncommitted work in a
  worktree is kept, the two kinds of ignored file that are lost, a scratch folder goes
  whole, a drop removes the folders of unmerged work, unreadable logs, no switch for
  finish and drop); the command table row; the `[sweep]` line under Config; the line on
  turns.
- `CHANGELOG.md`: two bullets at the top of Unreleased: the update turns the sweep on
  where the file sets neither key, the first runs take everything due, the switch to set
  before updating, `sweep.at_start = false` for by-hand use; and the new key for refs,
  with the one command for someone who armed the sweep and uses `--refs --remove`.

`listener.py` needed no code change: it already reads both keys, and now finds them true.

**Tests, by name** (all in `packages/rounds/tests`)

Changed, because they pinned "off":
- `test_settings.py`: the two tables of defaults and types (the two keys true, the new key).
- `test_sweep.py::test_the_sweep_settings_default_to_armed_at_start_two_hours_and_no_refs`
  (was `..._default_to_unarmed_and_two_hours`).
- `test_sweep.py::test_unarmed_remove_prints_the_dry_run_and_refuses_and_the_doctor_lists_the_same`
  now writes `armed = false` first.
- `test_ci_refs.py::test_the_account_keeps_owned_refs_and_names_the_rest` (the header and
  the `then:` line name `sweep.refs_armed`); its `ARMED` text sets both keys.
- `test_module.py`: the turns link text.

New:
- `test_sweep.py::test_with_nothing_set_a_session_s_start_takes_the_quiet_scratch_and_keeps_changed_work`
- `test_sweep.py::test_switched_off_by_the_config_command_a_session_s_start_takes_nothing`
  (runs `moxi config set rounds sweep.armed false`)
- `test_sweep.py::test_with_nothing_set_remove_takes_the_quiet_scratch_and_keeps_a_changed_worktree`
- `test_sweep.py::test_switched_off_in_the_file_no_run_removes_anything`
- `test_sweep.py::test_with_nothing_set_the_doctor_s_fix_is_the_removing_command`
- `test_sweep.py::test_a_file_that_sets_a_sweep_key_keeps_its_value` (2 cases)
- `test_listener.py::test_with_neither_setting_in_the_file_ready_starts_the_sweep` (2 cases)
- `test_listener.py::test_either_setting_false_in_the_file_starts_nothing` (2 cases)
- `test_listener.py::test_a_pass_started_with_nothing_set_stays_inside_the_test_s_own_home`
  (the real `moxi rounds drop --leftovers --remove`, detached, as a session's start runs it)
- `test_ci_refs.py::test_refs_with_remove_and_a_key_off_removes_no_dir_and_no_ref_and_names_the_key`
  (3 cases: nothing set; refs armed and the sweep switched off; both off)
- `test_ci_refs.py::test_refs_with_remove_and_a_key_off_says_so_in_json_and_removes_nothing`
- `test_ci_refs.py::test_with_both_keys_on_refs_with_remove_takes_the_dirs_and_the_refs`
- `test_ci_refs.py::test_without_refs_the_dirs_go_with_refs_armed_left_off`
- `test_ci_refs.py::test_the_account_of_a_sweep_switched_off_names_both_keys`

Every one runs inside the package's test fence against folders and a bare remote the test
made. No sweep, drop or other removing verb was run outside pytest.

**Runs** (all on the cloud sandbox: Linux, 4 cores, Python 3.12.3, as a non-root user, `-n 2`)

| Run | Result |
|---|---|
| Base, before any edit: `test_sweep.py test_listener.py test_ci_refs.py test_settings.py` | 225 passed, 1 skipped |
| The whole suite, `uv run --locked python -m pytest packages/rounds/tests -q -n 2` (26 min 44 s) | 12660 passed, 5 skipped, 68 failed |
| The 68: all in `test_rule.py`, which this build does not touch. `test_rule.py` at the base: 68 failed, 102 passed, the same count. Each is `moxi rounds: error: unrecognized arguments: Q1` from the argument parser | red at the base as well |
| After the last edits: `test_sweep.py test_ci_refs.py test_settings.py test_module.py test_doctor.py` | 328 passed, 1 skipped |
| After the renames: `test_ci_refs.py test_keep_sorted.py test_changelog.py` | 41 passed |
| `test_listener.py`, 25 runs in all (the new test waits on a process) | 24 passed each time |
| Browser, Chromium, `-m browser`, file by file, at the commit | 213 passed, 0 failed |

The whole suite ran on the tree before two last edits: one line in `cli.py` (ref removal
tied to `sweep.refs_armed` where the account is asked for) and three test renames in
`test_ci_refs.py`. The files those touch were run again after them, as the table says; the
whole suite was not run a second time.

Browser counts by file: acts 12, answers 12, home_feed 5, home_pins 5, home_questions 13,
page 128 (5 min 48 s), round 22, rounds 16. Command, per file:
`uv run --locked python -m pytest packages/rounds/tests/test_browser_<name>.py -m browser -q -n 2`.

One run of `test_listener.py` out of the 25 took 126.9 s where the others took 1.1 to
1.8 s; all 24 tests passed in it. It was the run straight after the tree had been
stashed and restored for the base run. 14 more runs with timings did not repeat it, and
the cause was not found. The new test in that file takes 0.35 s.

**Checks**

| Check | Result |
|---|---|
| `uv run --locked moxi-dev check --only names rounds` | exit 0 |
| `ruff check` on the 11 Python files touched | all passed |
| `uv run --locked moxi-dev check --static` | first run: names failed, MX3 on one new test's name (it held "folder"); renamed; second run exit 0, every step pass |
| `uv run --locked moxi-dev check --only lint` | rounds passes all three parts (import contracts, deptry outside tests, deptry in tests). The run exits 1 for `moxi-dev` alone: `tests/test_kit.py:960:12: DEP001 '_wmi' imported but missing`. That file is not touched by this build and is the same at the base |

**What the next stage (B8) must know**

- The defaults its timer reads are in: `sweep.armed` and `sweep.at_start` true.
- `sweep.refs_armed` is read only in `cli._leftovers`. Nothing that starts by itself
  passes `--refs`; `listener.ARGV` is unchanged and `test_the_session_start_sweep_never_reaches_a_remote` still pins it.
- `test_sweep.py` has a fixture `session_start` that runs the listener's sweep in the
  test's own process, where the test's clock reaches it. A detached child can't be given
  a quiet folder: the quiet time reads the change time, which a test can't set back.
- `_set_words` and `_held_keys` in `cli.py` build the texts that name the keys.

## Decisions the design left open

1. **Where the guard for refs lives.** In the command (`cli._leftovers`), the only caller
   of `sweeping.run` and `ci_refs.account`. `ci_refs.account(removing=True)` called from
   other code would still remove. Weight: small. Forecloses nothing; the guard can move
   into `ci_refs` later.
2. **What the refusal says with `sweep.armed` off.** The design says it "names both
   keys". The reason always says the removal needs `sweep.armed` and `sweep.refs_armed`
   both true, then says which is false; the fix names only the keys that are false.
   Weight: small.
3. **`--json` with a key off.** The account is printed as JSON with `removing: false` and
   every folder and ref `would go` or `kept`, and the command exits 3 with the refusal on
   stderr. No field was added to the JSON. Weight: small.
4. **The plain listing `--leftovers --refs`.** Its refs header now says `(dry run:
   sweep.refs_armed is false)` by default, and its `then:` line names the key. The design
   says only that it "lists, as today". Weight: small.
5. **How a key is named in the texts.** They keep the form the code had, `set armed =
   true under [sweep] in rounds' config`, and the refusal of a plain `--remove` adds
   `moxi config set rounds sweep.armed true`. Weight: small.
6. **The turns link text in `module.py`** was changed, since "when sweep.at_start is on"
   reads as something to turn on. It is shown where a module's optional links are listed.
   Weight: small.
7. **Two comments left as they were**: the comment on the `turns` extra in
   `pyproject.toml` and the docstring of `listener.py`. Neither says the sweep is off,
   and leaving them keeps the stage at 14 files.
8. **The proof that a pass with nothing set stays in the test's home** is a real detached
   `moxi` process in `test_listener.py`: the test waits for it, then finds the sweep's
   start-time file and lock under the test's own homes and nothing in the sweep's log.
   It removes nothing, as no round is there. The removal itself is shown in process, in
   `test_sweep.py`. Weight: small.

**A switch to record** (there is no round store here):
`moxi rounds switch moxi/scratch-age-sweep --key rounds:sweep.refs_armed --how "moxi config set rounds sweep.refs_armed true, on a machine that uses moxi rounds drop --leftovers --refs --remove" --needs operator --stage B7`

**Deploy step for the lead:** none that the build needs. A machine whose config sets
`sweep.armed = true` and that uses `--refs --remove` sets `sweep.refs_armed` once.

**Not decided here, without the skills:** the brief names the commit skill and the
module-shaping skill. Neither is here. The commit carries no Commit-Check line and no
trailer; its last line is `[skip ci]`. For the new key I followed CONTRIBUTING.md: a
bool, not named `on` or `enabled`, its `doc` line says what it lets happen; the new
tests' names avoid "folder", which the naming check refuses in a definition.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout. 729M; 35005
files outside `.git`, 35038 with it. How long its clone took can't be told from here: it
was there before the first command, and its git files are stamped 11:12:35 to 11:12:38.
Read in it, all in `notes/designs/scratch-age-sweep`:
- `cloud-prompt-b7.md`, whole
- `brief-b7-build-1.md`, whole
- `base-b7-1.md`: its one section is the commission block, the same text as the brief's
  (compared with diff); its head and tail were read
- `note-b7.md`, whole
- `slices-b7.txt`, whole
- `design.md`: sections 1, 2, 3, 5, 8, 9 and the data block. Sections 4, 6 and 7 were not read
- `lead-notes.md`: the lines that name B7 or the sweep

Sent to and not there:
- The earlier stages' build reports (the brief's lines for build): none is in the round's
  folder, and no `b7-build.md`. I could go on: B7 is the first stage of its line and
  waits on none.
- The module-shaping skill and the commit skill: not in the copy and not in this
  session. I went on with CONTRIBUTING.md.

**What this session could not do that a builder on the lead's computer does**
- The rounds commands (claim, next, check, merge-target, finish, switch): no round store. The switch is written above.
- The test machines: no mini-2, no mac-1, no `moxi remote run`. The runs are under owed.
- The commit step: no `moxi repo rules`, so no Commit-Check line.
- Skills: none of the ones the brief names.
- Firefox and WebKit, a render set, a look at a render picture: not tried.

**What had to be installed or worked around**
- uv's trust of the system certificates, the `checker` user, uv and the CA bundle copied, the checkout handed to `checker`, tini: 7 s in all.
- The first `uv run` built the workspace: about 4 s.
- Chromium: Playwright asks for revision 1248 and 1243 is installed. Symlinked `chromium-1248` and `chromium_headless_shell-1248` to the 1243 folders under `/home/checker/.cache/ms-playwright`. Under a minute, and every browser test passed with it.
- The whole suite ran detached with its output in a log, as it needs more than ten minutes. The browser files the same way.
- Nothing of mine is still running.

**Times (UTC)**
- First command: 2026-12-29 11:12:41.
- Push of the work commit: 12:04:52. The push of this report follows it, a few minutes after 12:18.
- Of about 65 minutes to the end of the browser runs, about 55 were test and check runs: the whole suite 27, the browser files 10, the static check twice 6, the names check twice 4, the lint check 4, the smaller runs about 4.

**Token count**, from this session's transcript (`/root/.claude/projects/-home-user/`, the newest `.jsonl`), each assistant message counted once by its id, taken at 12:18:11 UTC before this report was committed:
input_tokens 128, cache_read_input_tokens 9583816, cache_creation_input_tokens 169539, output_tokens 51190, requests 68.

## Hand-in

state: done
left: none
owed: Windows run of the touched tests (mini-2): `uv run --locked python -m pytest packages/rounds/tests/test_sweep.py packages/rounds/tests/test_listener.py packages/rounds/tests/test_ci_refs.py packages/rounds/tests/test_settings.py packages/rounds/tests/test_module.py -q -n 2`
owed: macOS run of the same (mac-1): `uv run --locked python -m pytest packages/rounds/tests/test_sweep.py packages/rounds/tests/test_listener.py packages/rounds/tests/test_ci_refs.py packages/rounds/tests/test_settings.py packages/rounds/tests/test_module.py -q -n 2`
owed: Firefox run of rounds' browser tests: `uv run --locked python -m pytest packages/rounds/tests -m browser --browser firefox -q -n 2`
owed: WebKit run of rounds' browser tests: `uv run --locked python -m pytest packages/rounds/tests -m browser --browser webkit -q -n 2`
owed: the check of the tip: `moxi rounds check moxi/scratch-age-sweep B7 --wait`, by the lead or the queue
owed: the switch for `sweep.refs_armed` recorded in the round, with the command above
owed: the whole rounds suite once more at the tip, if the lead wants it there: `uv run --locked python -m pytest packages/rounds/tests -q -n 2`

The stage is built in one commit, `3d4b360ac29fb79131fdd954887dd4278c85efad`, on
`claude/cloud-build-sas-b7`, cut at `a1b34f74b9e9cf30c4f59bcb3f5304510d113dbb`. Nothing
is in the tree uncommitted. No page and no web source changed, so no render set is owed
and no render test was added. The commission says the builder finishes; I hand in all
the same, and the lead queues the finish. I ran no `moxi rounds finish` and no check of
the tip.

Two things the lead should see before the first check. `test_rule.py` has 68 failures
on this sandbox at the base and at the tip alike, all from the argument parser refusing
a question id; I did not look for the cause, since the file is outside this stage. And
`moxi-dev check --only lint` exits 1 for the `moxi-dev` package's own tests (`_wmi`),
the same at the base.
