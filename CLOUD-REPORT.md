# B8 build report: rounds-sweep-timer (cloud session)

Build of stage B8, the sweep's hourly timer, in two slices, on branch
`claude/cloud-build-sas-b8` from base `f833b971895e8cd7b4736ef4e3eb3e548318ea63`. Machine for
every run: the cloud sandbox (Linux, 4 cores, no systemd user manager), as user `checker`,
under `tini` and `timeout`.

## S1: the command moxi-rounds-sweep

**Commit** `fa56ece3e` rounds: moxi-rounds-sweep, one run of the sweep of leftover folders.

**What it built**

- `packages/rounds/src/moxi_rounds/sweep_timer.py` (new): `main`, the command. It reads
  rounds' settings; a config it can't read removes nothing, says so on stderr, exit 1. With
  `sweep.armed` or `sweep.at_start` false it does nothing, names the false key(s), exit 0.
  Within `listener.EVERY_S` (600 s) of a removing run by any route, as `sweep.started`
  says (`listener.due`, the guard a session's start uses), it does nothing, exit 0.
  Otherwise it calls `sweeping.run(remove=True)` in its own process and returns when the
  pass is done: it starts no process. A held lock (`sweeping.Running`) stops it, naming the
  holder, exit 75. It takes no arguments, so `--refs` is a usage error (exit 2), and it never
  calls `ci_refs`. It prints the account lines and one tally line
  (`moxi-rounds-sweep: removed N, kept N, left N`).
- `packages/rounds/pyproject.toml`: the console script `moxi-rounds-sweep =
  "moxi_rounds.sweep_timer:main"`.
- `packages/rounds/tests/test_sweep.py`: a section "the hourly timer's run", with fixtures
  `no_turns` and `no_refs`, and these tests:
  - `test_with_nothing_set_and_turns_not_installed_a_timer_run_takes_the_quiet_scratch`
    (also: no process is spawned; the worktree with an uncommitted change stays)
  - `test_with_either_key_off_a_timer_run_removes_nothing_and_says_so[armed]`, `[at_start]`
  - `test_switched_off_by_the_config_command_a_timer_run_removes_nothing`
  - `test_within_ten_minutes_of_a_removing_pass_by_any_route_a_timer_run_does_nothing`
    `[session start]`, `[timer]`, `[by hand]` (and that past ten minutes it runs again)
  - `test_while_another_pass_holds_the_lock_a_timer_run_removes_nothing`
  - `test_a_timer_run_never_passes_refs_even_with_refs_armed`
  - `test_with_a_config_it_can_t_read_a_timer_run_removes_nothing_and_fails`

**Tests and checks** (cloud sandbox)

| Run | Result |
|---|---|
| base, `test_sweep.py test_settings.py test_module.py test_listener.py`, -n 2 | 227 passed, 2 skipped |
| S1 gate: those four and `test_contract.py test_keep_sorted.py test_setting_keys.py test_unfenced.py test_changelog.py`, -n 2 | 308 passed, 2 skipped |
| the new tests (`-k timer`), five times under -n 2 (they wait on a lock-holding process) | 10 passed each time (2.2 s to 10.5 s) |
| `moxi-dev check --only names rounds` | exit 0 |
| `ruff check` on the touched files | all passed |

**What the next slice must know**: the command exists and is tested in process; the timer
declaration and its words were S2's.

## S2: the timer sweep, every hour, declared at run time with no switch

**Commit** `e2b28e8f4` rounds: the sweep's hourly timer, declared at run time with no switch.
**Commit** `30ff5b3fe` rounds: tests for the sweep's command keep to the module contract (the
fix the whole-suite run and lint asked for, below).

**What it built**

- `sweep_timer.py`: `declared()`, the run-time declaration `{"timers": {"sweep": {command
  moxi-rounds-sweep, every 1h, doc, title "Rounds sweep", purpose}}}`, with no switch; the
  module docstring says how the two install routes treat it.
- `module.py`: `UNITS_FROM = "moxi_rounds.sweep_timer:declared"` with its comment; the
  `turns` extra's sentence says the session's start runs the sweep too, beside the timer.
- `settings.toml`, `sweep.at_start`: `doc`, `label` and `line` cover both routes (the
  hourly timer, and with turns each session's start). The key keeps its name.
- `README.md`, the sweep's part: the first lines name both routes; `sweep.at_start = false`
  stops both; a list of the two routes, the timer's exits, its install by a full install
  and by `--units-only`.
- `CHANGELOG.md`: one bullet at the top of Unreleased, with the switch to set before an
  update.
- `tests/test_module.py`:
  - `test_the_sweep_timer_is_declared_at_run_time_every_hour_with_no_switch` (also the
    console script, and that `notices` keeps its switch)
  - `test_an_install_plans_the_sweep_timer_s_unit_with_its_command` (skips where no unit
    renderer exists: it skipped here)
  - `test_no_install_sets_the_sweep_timer_off_since_neither_key_is_its_switch[sweep.armed]`,
    `[sweep.at_start]`
  - the existing `test_the_announcement_names...` pin of the `turns` sentence, updated; the
    notice timer's planned-unit test now plans with `units_from=None`, so it still plans
    `notices` alone.
- `tests/test_api.py`: the pin of rounds' console scripts names `moxi-rounds-sweep`
  (`test_the_package_registers_its_module_its_listener_its_refusal_and_no_git_hook`).
- `tests/test_sweep.py` (in `30ff5b3fe`): the turns-not-installed test asks `moxi.modules`
  whether turns is there, in place of a bare `import moxi_turns`, which the import contract
  "an optional module is reached only through moxi.modules.load" refused.

**Tests and checks** (cloud sandbox)

| Run | Result |
|---|---|
| S2 gate: S1's set and `test_doctor.py test_references.py`, -n 2 | 431 passed, 3 skipped |
| whole rounds suite at `e2b28e8f4`, -n 2, 1525.8 s | 69 failed, 12760 passed, 7 skipped |
| of those: `test_api.py` (1) | this build's: the console-script pin; fixed in `30ff5b3fe` |
| of those: `test_rule.py` (68) | red at the base as well: at `f833b9718` the file gives 68 failed, 102 passed, the same as at the tip. The CLI refuses `Q1`, `park:Q1`, `withdraw:Q1` as unrecognized arguments. Not this build's; not mended |
| after the fix: `test_api.py test_sweep.py test_contract.py test_module.py`, -n 2 | 136 passed, 3 skipped |
| the timer tests (`test_sweep.py -k timer`) five times again under -n 2, since the file changed | 10 passed each time (2.1 s to 2.6 s) |
| rounds' browser tests, `-m browser`, Chromium, -n 2, 619 s | 228 passed |
| `moxi-dev check --static` at `e2b28e8f4` | exit 0, every step pass |
| `moxi-dev check --only lint`, whole repo, at `e2b28e8f4` | exit 1: rounds broke "an optional module is reached only through moxi.modules.load" (`tests/test_sweep.py`, fixed in `30ff5b3fe`); moxi-dev's `tests/test_kit.py:960:12: DEP001 '_wmi'`, the same at the base and noted by B7 |
| `moxi-dev check --only lint packages/rounds` at `30ff5b3fe`'s tree | exit 0: all three contracts kept, deptry clean in and outside tests |
| `moxi-dev check --only names rounds`, `ruff check` on the touched files | exit 0; all passed |

The whole suite was not run again after `30ff5b3fe`: that commit changes two test files
only, and both were run again with their neighbours above.

Skipped here, for want of a unit renderer (no systemd user manager in the sandbox):
`test_an_install_plans_the_sweep_timer_s_unit_with_its_command` and the existing
`test_the_notice_timer_words_do_not_change_its_planned_unit_files`.

## Decisions the design left open

1. **The pass runs in the command's own process, by `sweeping.run`, not as a child
   `moxi rounds drop --leftovers --remove`.** Section 4 says "in its own process and waits
   for it ... it starts nothing". Read as: the timer's process is the pass's process.
   Weight: small. Forecloses nothing: the account and the removal are the same code the
   typed command runs.
2. **Exit codes.** Keys off and the ten-minute guard exit 0 (nothing is wrong, and a
   non-zero exit marks the unit failed); a held lock exits 75 (`TEMPFAIL`), as the
   launcher's scratch timer does for a held lock; an unreadable config exits 1, as the
   launcher's does. Weight: small; forecloses nothing.
3. **The install routes are proved by the declaration, not by a rounds test that runs
   the core's install step.** The core's own tests prove what a full install and
   `--units-only` do with a timer that has no switch
   (`packages/moxi/tests/test_settle.py`: `test_a_switchless_timer_waits_for_the_person_and_is_written_on_a_yes`,
   `test_a_declined_switchless_timer_is_not_written_and_exits_0`,
   `test_units_only_marks_only_a_persons_yes_to_a_switchless_timer`,
   `test_with_services_a_held_switchless_timer_names_the_approval_path`; `moxi.units._apply`:
   "A switchless timer has no entry and is written by any caller"). rounds' tests prove
   the timer is such a timer (no switch, and neither sweep key switches any timer) and,
   where a renderer exists, that its planned unit runs `moxi-rounds-sweep`. A rounds test
   that drove `moxi._settle` directly was written and taken out: the module contract
   (check 1) refuses a module's test importing the core's private `_settle`. A real
   install of rounds into a home of a test's own, as memory's and turns' install tests
   do, would be a test kit of its own, outside this stage's size. Weight: medium: the
   end-to-end "a full moxi install rounds installs the timer, on" is shown by parts, not by
   one run. Forecloses nothing: such a test can be added later.
4. **The `turns` extra's sentence** was changed to say the session's start runs the sweep
   "too, beside the hourly timer". The design names only `sweep.at_start`'s words;
   the old sentence was still true but read as if turns were the only route. Weight: small.
5. **No CHANGELOG line in S1.** The slice list puts the CHANGELOG in S2; the S2 bullet
   covers the command too.
6. **What the timer writes when it does nothing**: one line on stdout naming the false key
   or the recent run ("says so in its log": the supervisor's log of the unit). Weight:
   small.

## Deploy step for the lead

None in the repo. On a machine that updates with `moxi install rounds --units-only` and
nobody at the keyboard, the new timer is held, as for every timer with no switch: it needs
`moxi services enable rounds/sweep` (the operator's approval) or the operator's own run of
`moxi install rounds --units-only` at their terminal. That step is the operator's; no timer
was installed anywhere by this build.

No switch was added: the timer has none, and the keys it reads ship on (B7).

## Questions for the lead

None.
## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout: 746M, 35961
files. Its clone time can't be told from here (it was cloned before the session's first
command). Files read: `notes/designs/scratch-age-sweep/cloud-prompt-b8.md` (whole),
`brief-b8-build-1.md` (whole), `note-b8.md` (whole), `slices-b8.txt`, `design.md`
(sections 1 to 4, 8 and 9 with its data block; section 5 to 7 not read, as the note sends
no builder there), `b7-build.md` (its hand-off to B8 and its decisions, by search),
`lead-notes.md` and `round-note.md` (searched for B8 and the timer only). Not read:
`base-b8-1.md`, the base brief, whose rules the brief carries in its commission block.
Files I was sent to that were not in the copy: none. The brief names the module-shaping
and commit skills, which are not here (below).

**What this session could not do that a builder on the lead's computer does**
- The rounds commands (claim, next, check, merge-target, finish, switch): no round store
  here. No switch was added, so none is owed.
- The test machines: no Windows run (mini-2), no macOS run (mac-1), no `moxi remote run`.
- The commit step: no `moxi repo rules`, so no Commit-Check line; commits carry a plain
  message ending `[skip ci]`.
- Skills: no module-shaping skill and no commit skill. Without module-shaping I followed
  CONTRIBUTING.md and the launcher's own run-time timer as the pattern: the timer's
  command is `moxi-rounds-sweep` (`moxi-<module>-<key>`), its declaration is a
  `declared()` behind `UNITS_FROM`, its new names are in a marked `__all__`.
- Firefox and WebKit browser runs, a render set, and a look at a render test's picture.
- A real unit renderer: two planned-unit tests skip here.

**What I installed or worked around**
- uv's trust of the system certificates (`/etc/uv/uv.toml`), the user `checker`, uv and
  the CA bundle copied for it, `tini`: about 1 minute.
- The ref `ci/queue-f833b971895e-1120` was gone; the base commit was fetched by its id:
  under a minute.
- The first venv build inside the baseline run: about 1 minute.
- The whole rounds suite takes about 25 minutes here; a first start under a 3000 s bound
  looked slower at its start, and was stopped at 8% (by its own process id) to gate S1 on
  the touched files instead: about 7 minutes lost.
- Each `uv run` as `checker` after a `chown` rebuilt the 29 editable packages (seconds);
  checks during the long suite were run from `.venv/bin` directly so as not to resync
  under it.
- The core's private install step can't be imported by a module's tests (contract check
  1), so the install-route tests were reworked to the public declaration: about 10
  minutes.
- Playwright asked for Chromium revision 1248; the preinstalled 1243 was linked under
  that name in `/home/checker/.cache/ms-playwright`, and the browser suite passed on it.

**Times (UTC).** First command 2026-12-30 00:21:26. Last push: the report commit, just
after 01:27. Test and check runs took about 55 minutes of the 66 of wall time, most of it
in the background beside the writing: the whole suite 25.5 min, the browser suite 10.3
min, the stopped first whole run 7 min, `--static` 3 min, whole-repo lint about 5 min, and
the gate, repeat and base runs the rest.

**Token count**, taken 2026-12-30 01:25:24 UTC from this session's transcript, summed once
per message id over 136 requests: input 257, cache read 22,167,902, cache creation
208,728, output 57,834.

## Hand-in

state: done
left: none
owed: Windows run on mini-2, in the checkout: uv run --locked python -m pytest -n 2 packages/rounds/tests/test_sweep.py packages/rounds/tests/test_module.py packages/rounds/tests/test_api.py packages/rounds/tests/test_listener.py
owed: macOS run on mac-1, in the checkout (there the planned-unit test runs under launchd): uv run --locked python -m pytest -n 2 packages/rounds/tests/test_sweep.py packages/rounds/tests/test_module.py packages/rounds/tests/test_api.py packages/rounds/tests/test_listener.py
owed: rounds' browser tests in Firefox: uv run --locked python -m pytest -n 2 -m browser packages/rounds/tests --ui-browser firefox
owed: rounds' browser tests in WebKit: uv run --locked python -m pytest -n 2 -m browser packages/rounds/tests --ui-browser webkit
owed: the scoped check at the tip: moxi rounds check moxi/scratch-age-sweep B8 --wait
owed: test_rule.py is red at the base (68 failed, 102 passed at f833b9718) and at the tip; it is not this build's and needs its own fix

Both slices are built: S1 in `fa56ece3e`, S2 in `e2b28e8f4`, and the test fix the whole
suite and lint asked for in `30ff5b3fe`, on `claude/cloud-build-sas-b8`. Nothing is left
uncommitted. No page changed, so no render set is owed. No timer was installed on any
machine, and the sweep and its command were run only inside the package's test fence. The
lead queues the finish.
