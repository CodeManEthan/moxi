## Fix pass (lnh-b4-f1)

The fix pass for the open findings of `verify-b4-lnh-b4-vb1.md`, made in a cloud session
on branch `claude/cloud-build-lnh-b4-f1` from `cfe39feec2488341e1869fea43fe03ef6e34409d`
(the first builder's tip; it holds the same files as `9fde2a34ed`). Every run below was
on this cloud machine (Linux, 4 cores), as the non-root user `checker`, one pytest run at
a time, at most `-n 2`.

**Merge:** none. The prompt for this session forbids merging or fetching main, so no
merge was made. Nothing new came in to touch a finding's code.

**Commits:** `6cd0d0a6c` ("launcher: the catalog's limit plans come from usage's check":
the four findings) and `f92adbb52` ("launcher: a limit test takes no fixture it does not
use": a test I had just added asked for `capsys` and never read it). Both are inside
`packages/launcher`, in files the build already changed, plus `tests/test_catalog.py`.

### L14: `limit.plan`'s values come from usage's check

- `rotation.LIMIT_KEYS["plan"]` no longer lists values itself. Its `KeySpec` has no
  `values`, and its doc line says the values are the ones usage reads.
- The new `rotation.plan_values(check_rule=None)` asks usage's public `check_rule`
  through `room.rule_checker` (with `room.usage_api`). It asks once for each harness of
  the catalog, with `{"plan": HARNESS}`, and keeps the harnesses that come back with no
  problem. If usage isn't installed (`UsageMissing`), it returns no list with the reason
  `needs usage, which is not installed`. If the check fails or times out, it returns no
  list with `usage's check did not answer: ...`. It never raises. It reads no private
  name of usage, and `packages/usage` is unchanged.
- `cli._preset_keys` fills `limit.plan`'s `values` from that answer and adds an
  `unlisted` field, the reason, or null. `cli._facts` prints
  `values: not listed here (WHY)` when there is no list. With usage installed, the line
  now reads `values: antigravity, claude, codex, grok, muse`; copilot, opencode and pi
  are gone.
- Speed: usage's check is pure and answers at once. `room.rule_checker` caps each ask at
  `ASK_S` (10 s). A check that hangs ends the asking at its first timeout, so it costs
  10 s at most, and the catalog still prints.
- README (the catalog paragraph) and CHANGELOG (the Unreleased catalog entry) each gained
  one sentence about it.
- Tests, in `tests/test_cli.py`:
  - `test_the_plans_printed_for_a_limit_are_those_usages_check_takes`: for every harness
    of the catalog, printed if and only if usage's real `check_rule` takes it; `--json`
    gives the same list with `unlisted` null.
  - `test_the_plans_of_a_limit_are_not_listed_and_say_why_without_usage`:
    `room.usage_api` patched to None, so the line says why. A check that raises
    `TimeoutError` gives no list and the reason.
  - `test_every_limit_value_and_bound_printed_is_one_usages_check_takes`: every
    `LIMIT_KEYS` key is one usage knows, and a made-up key is refused as unknown. Every
    printed value, both ends of every bound, every default, and every `marks` and
    `wrap_marks` example (read as TOML) passes. One value outside the values or bounds
    is refused.
  - `test_every_rotation_value_and_bound_printed_is_one_the_rotation_check_takes`: the
    same test, asked of `rotation.check_entry`. It covers each entry key with values or
    bounds (`harness`, `in_rotation`, `max_running`, `target`, `wall_clock_s`) and
    `fork_base.builds_per_day`.
- These tests reach usage the way the launcher's tests already reach an optional module:
  `pytest.importorskip("moxi_usage.api", reason="usage is not installed")`, then
  `room.usage_api()`. They skip only where usage isn't installed. **They ran here; none
  skipped.**
- **Red before the fix:** the test files at the tip, run against the base source (`src`
  stashed): 3 failed. One was
  `AssertionError: ('copilot', ["plan: 'copilot' is not a harness whose plan limits usage reads"])`.
  The limit-values test failed on `('plan', 'copilot')`, and the "without usage" test
  failed because the line still printed all eight. The rotation-values test passed at
  the base. It guards values that were already right.
- They go through a bounded thread call, so I ran the four of them five times under
  `-n 2`: 4 passed each time (0.69 to 0.72 s).

### L15: the look-up test's skip works

- `names_of_modules()` now reads the core's public `modules.installed()`.
- `module_of(command)` gives the module a `moxi` look-up belongs to. It uses
  `names.is_module_name` and `names.is_reserved`, so it gives None for a core verb such
  as `config`.
- `ask_help` runs each look-up with `--help` and skips one whose module isn't installed.
- `test_every_look_up_that_starts_with_moxi_answers_help` no longer takes the unused
  `monkeypatch`.
- New test: `test_a_look_up_of_a_module_not_installed_is_skipped_and_one_present_is_asked`.
  With `projects` taken out of the installed set and `moxi.cli.main` patched to answer
  0, it checks that `moxi projects list` is skipped and that `moxi slots list` and
  `moxi config moxi` are asked.
- **Red under the report's mutation:** with the old `names_of_modules` body put back
  (`modules.known()`, which the core lacks, so an empty set), the new test fails with
  `assert {'projects', 'slots'} <= set()`.

### L16: Home's form and the printed text hold every value the check takes

- `tests/test_page_child_preset.py` gains these helpers:
  - `source_words`: every short word in `children`' source.
  - `defined_values`: a key's `KeySpec` values, examples and default, or its catalog
    row's values, retired values and default.
  - `closed_lists(harness, start)`: each key, or `report.KEY`, that the real check
    refuses `not-a-value-x` for but takes some value tried. It maps each such key to the
    values taken, each tried one at a time on the whole preset of that start.
  - `refused_as_no_value`: a value refused in the same words as the outsider, so a
    refusal that comes from a rule between two keys doesn't count.
- On claude fresh, 20 keys have closed lists, among them the enum rows, `status`,
  `report.to` and `report.at_limit`.
- New test: `test_every_value_the_child_check_takes_is_in_homes_child_form[START-HARNESS]`
  (14 cases). Every value taken must be in the key's Home descriptor, and no value in a
  descriptor may be refused as none of the key's.
- `tests/test_cli.py`: `test_every_value_the_child_check_takes_is_printed_with_its_key`
  is now parametrized the same way (14 cases: fork and fresh, on the harnesses the key
  test covers). It reads the printed `values:` list and holds it against
  `closed_lists`, in both directions. The values tried come from the definitions and
  the check's source, not from the printed text.
- **Red under mutation:**
  - Home's `child_field` with `timed` dropped from a spec's values: 14 failed,
    `hold: timed is taken, not on the form`.
  - Home's `child_field` with `bogus` added to every spec's values: 14 failed (`context`
    and `delivery`: `bogus is on the form, refused as no value of it`).
  - `cli._facts` printing values without `timed`: 14 failed,
    `hold: timed is taken, not printed`.
  - `cli._facts` printing `bogus` with every list: 14 failed (`effort`,
    `handoff_before_expiry`, `approval_judge`, ...).
- Each mutation was put back by copying the file back, and `git diff` showed it clean.

### L17: tests for `catalog._row`'s `look_up`

- In `tests/test_catalog.py`:
  - `test_a_look_up_that_is_not_one_line_of_a_command_is_refused`, in 5 cases: a
    number, a list, blank, spaces only, and two lines. Each is refused with
    `which is not one line of a command`.
  - `test_a_look_up_of_one_line_is_taken_and_described`: a good one-line look-up is
    taken onto the row and into `catalog.describe`, and a row without one has None.
- **Red under mutation:** with the refusal's condition replaced by `if False:`, 5 failed
  and 1 passed (the good one).

### Runs (all on this cloud machine)

- Launcher plain suite at `6cd0d0a6c`'s tree, `-n 2`: **15218 passed, 14 skipped**, 1
  warning, 914.9 s. The 14 skips are tests that need a harness or a system this machine
  lacks, the same 14 as the first builder's runs. `tests/test_contract.py` is in it.
- Launcher browser tests (`-m browser`, Chromium 1243 linked under the revision 1248 that
  Playwright asks for), in six parts of at most 125 tests, split by file:
  - 88 passed (281 s)
  - 124 passed (583 s)
  - 107 passed (344 s)
  - 116 passed (452 s)
  - 125 passed (394 s)
  - 47 passed (140 s)

  **607 passed, none failed.** They ran at the first commit's tree; the second commit
  touches no browser test or code.
- After `f92adbb52`: `test_cli.py` with `test_contract.py`, 243 passed. Ruff on
  `test_cli.py`: clean.
- Ruff on the five touched source and test files: clean. `moxi-dev check --only names
  packages/launcher`: exit 0.
- `moxi-dev check --static`: exit 1. The only failure is `tags`, on this report's
  earlier notes file (`CLOUD-REPORT.md:4: tag 'L14'`, and the same for L15 to L17).
  The prompt requires the report to name each finding by its id. No code, test or
  commit message carries a tag. Every other step passed: refs, names, ruff, release,
  pronouns, machine, times, reads, starts. Like this one, the final report names the
  findings, so `tags` will flag it the same way.
- `moxi-dev check --only lint packages/launcher`: sync pass, lint pass, exit 0.

**Test files changed**, for the Windows and macOS runs: `tests/test_catalog.py`,
`tests/test_cli.py` and `tests/test_page_child_preset.py`.

**What I decided without the skill:** there is no module-shaping or commit skill here.
From CONTRIBUTING.md:
- `plan_values` is a public name of `rotation`, documented where it is defined and added
  to `__all__` in sorted order. The launcher's `cli` reads it, so it isn't a private
  helper.
- `unlisted` is a new field of one `--json` entry, `limit.plan`, and nothing else
  changes shape.
- The broad `except Exception` in `plan_values` carries a `noqa: BLE001` with its
  reason, as the launcher's other such catches do.

No restriction is added, no switch, no deploy step. L18 and L19 stay no-action, and the
decisions M1 and M2 are as they were.

## The cloud session

- **The notes copy** was at `/home/user/moxi-notes`, beside the checkout: 840M, 39,942
  files, all tracked. How long its clone took can't be told from here.
- **Read in the copy**, in `notes/designs/launch-helper`:
  - `cloud-prompt-lnh-b4-f1-fix.md`
  - `cloud-brief-lnh-b4-f1-fix.md`
  - `verify-b4-lnh-b4-vb1.md`
  - `b4-build.md`
- **Named but not in the copy**, each on the lead's computer. I went on without each:
  - the helper scripts `vm-suite.sh`, `vm-static.sh` and `mini2-turn.sh`: the suite and
    the checks ran here instead;
  - the gate file `no-lane-here`: the prompt allows browser tests here;
  - the comms messages the brief cites: I went by the brief's text.
- **What this session could not do** that a builder on the lead's computer does:
  - the rounds commands (`claim`, `next`, `check`, `merge-target`, `finish`, `switch`):
    there is no round store here, and no switch was added;
  - runs on mini-2 (Windows), mac-1 (macOS), mini-1 and mac1-vm: owed below;
  - Firefox and WebKit browser runs, the render step and a look at its pictures: owed
    below;
  - the commit skill's step (`moxi repo rules` and its Commit-Check trailer): I
    committed by hand under this place's identity, with `[skip ci]` as the last line;
  - the module-shaping skill: none here; I read CONTRIBUTING.md instead (see above).
- **Installed or worked around**, about 2 minutes in all:
  - uv set to the system certificates;
  - the user `checker`, with its copies of uv and the CA bundle;
  - tini from apt;
  - the checkout handed to `checker` before each run;
  - Chromium 1243 linked under the name of revision 1248;
  - a scratch-home wrapper for the one by-hand `moxi launcher catalog presets` run.

  `uv run` rebuilt the workspace packages before each run, a few seconds each. The
  10-minute limit on a foreground command meant the suite and the browser parts ran in
  the background, each with a log.
- **Times (UTC):** first command 19:20:23. Last push: this report's commit, just after
  20:33. About 62 minutes of the wall time were test and check runs:
  - the plain suite, 15.3 minutes;
  - the browser parts, 36.9 minutes;
  - `--static`, 3.3 minutes;
  - lint, 0.3 minutes;
  - short runs and mutations, about 6 minutes.
- **Tokens**, from this session's transcript
  (`/root/.claude/projects/-home-user/<session>.jsonl`), summed once per message id at
  20:32:08: input 150; cache read 9,807,723; cache creation 131,789; output 39,842; 80
  requests.

## Hand-in

state: done
left: none
owed: a Windows run of the launcher suite on mini-2, the changed test files first: `uv run --locked python -m pytest packages/launcher/tests/test_catalog.py packages/launcher/tests/test_cli.py packages/launcher/tests/test_page_child_preset.py -n 2 -q`, then `uv run --locked python -m pytest packages/launcher/tests -n 2 -q`
owed: a macOS run of the launcher suite on mac-1, the same two commands
owed: the launcher browser tests in Firefox and WebKit: `uv run --locked python -m pytest packages/launcher/tests -m browser -n 2 -q --browser firefox --browser webkit`
owed: the render step at the tip and a look at its pictures: `moxi rounds render moxi/launch-helper B4`
owed: the scoped check in the cloud: `moxi rounds check moxi/launch-helper B4 --wait`

All four findings, L14 to L17, are fixed, each with tests that are red at the base or
under the mutation named above. Nothing is uncommitted. The new tip is this report's
commit, which follows `f92adbb52`. The finish is the lead's to queue.
