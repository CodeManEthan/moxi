# B1 build: small fixes of rounds (cloud session)

Branch `claude/cloud-build-fxr3-b1`, base `bc7b1b1857862ac5aba9492e69a305f738f0fd41`.
The brief's report is `b1-build.md` in the round folder; in this cloud session it is this
file, CLOUD-REPORT.md, at the root of the moxi repository.

## Slice 1 (B1): the 10 fixes of small-fixes.md

One commit per fix made, each pushed once its tests were green. All changes are in
packages/rounds; no other package was touched.

| # | Fix | Result | Commit |
|---|---|---|---|
| 1 | render-base-set-page-newer-than-base | made | 640b7a0e2, 8d6853426 |
| 2 | rounds-rest-leg-passes-its-54-minute-bound-on-githubs-windows | left out: base already holds the split | none |
| 3 | fix-list-holds-a-packages-fixes-until-the-open-groups-round-closes | left out: cause not found in the code | none |
| 4 | driver-check-job-may-run-on-the-harness-that-built-or-fixed | left out: needs launcher's rotation, another package | none |
| 5 | rounds-step-launch-snapshot-test-red-when-gits-maintenance-lock-comes-or-goes | made | b4450470d |
| 6 | rounds-far-check-sends-a-test-file-that-skips-the-target-system | left out: no far test-file run in the named file | none |
| 7 | rounds-ci-refs-account-removes-without-reading-the-refs-key | made | 76dcecf39 |
| 8 | lander-asks-for-old-target-runs-beside-a-waiting-batch | left out: the rule as written stalls a red batch | none |
| 9 | lander-green-notice-still-asks-the-director-for-a-fix | made | a2a3092e0 |
| 10 | rounds-user-without-a-name-is-a-500-on-windows | made | 447c7a94f |

Fixes 10, 5, 7 and 9 were done before 1: none of them names another as `after`, and none
shares a file with fix 1, so the order changes nothing.

### 1. render-base-set-page-newer-than-base: made (640b7a0e2, then 8d6853426)

`render_step.render` at the base now calls `_lay_tip_tests` once the detached base
worktree is made, before the render command runs. It reads the tip set's
`index.json` (version 1, `at = "tip"`) and, for each page shot at the base, the test node
id that index names (`tests/test_x.py::test_y`). It finds that file in the tip's tree under
the folder of one of the index's run packages (`<...>/<package>/<file>`; exactly one match,
else nothing). Where the base lacks the file, or holds it without a `def`/`class` of the
test's names, it writes the tip's blob over the base worktree and says which files it
laid. The base's product code is not touched. moxi-dev's base run (since 41b1f6636) then
finds the test at the base and shoots the page with it, as it does for a test the base
already holds. This takes the first of the fix's two options ("render --at base can shoot
such a page by the tip's test file over the base's product code"). verdicts.py needed no
change: a base set made this way meets the verdict's existing check that a base set shows
the page.
- Files: packages/rounds/src/moxi_rounds/render_step.py, packages/rounds/tests/test_render_step.py,
  packages/rounds/CHANGELOG.md.
- Tests: `test_a_base_run_shoots_a_page_by_the_tip_s_test_the_base_lacks` (fails without
  the fix: the base worktree lacks the file) and
  `test_a_base_run_keeps_the_base_s_own_test_where_it_holds_the_one_named` (the base's own
  version stays where it holds the test). test_render_step.py and test_render_owed.py: 96
  passed; test_render_heads/rule/runner, test_rendering, test_verdict: 151 passed.
- 8d6853426: the whole suite's test_contract.py (check 8) refused the bare `write_bytes`.
  The laid file is now written with `moxi.files.atomic_write` (mode 0644);
  test_contract.py and test_render_step.py: 75 passed.
- What the next slice must know: the laid files are said on `say`, not recorded in
  `render.ran`. A field there would change the `render.ran` event type (events.py and the
  tests that pin event types), which the fix's text does not ask for. A tip test that needs
  tip-only fixtures or kits still fails at the base, and the run says so as before.

### 2. rounds-rest-leg-passes-its-54-minute-bound-on-githubs-windows: left out

The fix says "If a second uncancelled run does the same, the rest leg is too large for
that runner and needs another split". The run it cites is of main 838ea22c7f
(2026-12-28). The base already holds a4dd30010 ("ci: give rounds' Windows check a third
leg and end its long legs early", 2026-12-29), which comes after 838ea22c7f. That commit
gave rounds-windows a `third` leg, and both phases the fix names, test_check_cloud_choice
and test_critical_hold, are now in that leg's `--test-file` list, out of `rest`. No second
uncancelled run is on record here, and queue.yml was not changed. Back to wait with:
`moxi rounds fix back moxi rounds-rest-leg-passes-its-54-minute-bound-on-githubs-windows --reason "the base's third Windows leg (a4dd30010) already moved the named files out of rest; wait for a second uncancelled overrun"`.

### 3. fix-list-holds-a-packages-fixes-until-the-open-groups-round-closes: left out

I could not establish the cause from the code. `small_fixes.outcome` reads a group
`LANDED` as soon as its round's log holds a `finish.done` of a stage
(`questions.finished_stages`), whatever the round's status, and `Listing.open_claims`
holds only `OPEN` and `BUILDING` claims. So a finished build already ends the hold while
the round stays open on a switch. The test the fix asks for (a fix held while the group
builds, grouped once it has landed with the round open on a `switch.recorded`) passes at
the base unchanged; I kept it out of the commits (diff in the session's scratch only). Two
cases are still held while the round is open, and the code shows them:
(a) a build that was dropped (`build.dropped` with the round open reads `BUILDING`), and
(b) a build merged by the lander whose `finish_member` was refused after the merge, so its
log has `queue.landed` and no `finish.done`. The fleet lead's words ("finished or dropped")
may mean (a), and the Dec 29 case may have been (b). Changing either needs a decision the
text does not make (what becomes of a dropped group's fixes, and whether `queue.landed`
counts as landed), so I built neither. Back to wait with:
`moxi rounds fix back moxi fix-list-holds-a-packages-fixes-until-the-open-groups-round-closes --reason "a finish.done already ends the hold at the base; the seen case was likely a dropped build or a merge with no finish.done, which needs a ruling"`.

### 4. driver-check-job-may-run-on-the-harness-that-built-or-fixed: left out

The driver marks its check step queued through `step_workers.mark` with no `harness`, so
launcher's pull (`round_pull._add`) takes any rotation entry. A step's `harness` is an
allow-list of names from `catalog.HARNESSES` (launcher's `queue` parses it); there is no
form that leaves one harness out. To leave out the builder's or fixer's harness (which
rounds does have, in `build.claimed`/`step.claimed`'s `harness`) "whenever another harness
can take the job", the driver would need to know which harnesses launcher's rotation can
run. That is launcher's config, in another package. The alternative, an exclude form in the
queue row, is a launcher change. Both go past the file the fix names (driving.py), and
the driver's own rule says it "gives no harness". Back to wait with:
`moxi rounds fix back moxi driver-check-job-may-run-on-the-harness-that-built-or-fixed --reason "needs launcher to say which harnesses can take a job, or an exclude form in the queue row"`.

### 5. rounds-step-launch-snapshot-test-red-when-gits-maintenance-lock-comes-or-goes: made (b4450470d)

The `project_env` fixture of test_step_launch.py sets `maintenance.auto false` and
`gc.auto 0` in the project repo's own config, as moxi-dev's repo fixture does. The repo
config also covers the commission's worktrees of that repo. Its docstring says why.
- Files: packages/rounds/tests/test_step_launch.py.
- Tests: new `test_the_project_s_repo_turns_git_s_background_work_off` (fails without the
  fix: `git config --local --get` finds no key). test_step_launch.py: 78 passed at -n 2.
- No CHANGELOG line: a test-only change, as the repo's other test-only commits do.

### 6. rounds-far-check-sends-a-test-file-that-skips-the-target-system: left out

check_places.py, the file the fix names, decides which places (here, cloud, lanes) a whole
check may run at, by the packages of its pick. It knows no lane's system and sends no
test files. I found no code in rounds that sends a far run of chosen test files to a
macOS or Windows machine's line: rounds' `--test-file` use is only in queue.yml's legs,
and the test-file split itself is moxi-dev check's (`--test-file`/`--leave-out-test-file`).
The run in the text (fixes-loadout-1 B1, test_browser_shelf.py on the Windows machine) was
probably a proof by hand or through `moxi remote run`, which is the remote package. I could
not establish where the far step lives from what I can read, so I built nothing. Back to
wait with:
`moxi rounds fix back moxi rounds-far-check-sends-a-test-file-that-skips-the-target-system --reason "check_places sends no test files and knows no lane's system; the far step that does needs naming"`.

### 7. rounds-ci-refs-account-removes-without-reading-the-refs-key: made (76dcecf39)

`ci_refs.account` now removes only while `sweep.armed` and `sweep.refs_armed` are both
true in the settings it is given (`_REMOVES_WITH`), whatever `removing` says. While
either is false, each candidate comes back as would-go and nothing is removed. The command
(`cli._leftovers`) still passes its own guard, so nothing changes for it. The module
docstring says the account reads the keys itself.
- Files: packages/rounds/src/moxi_rounds/ci_refs.py, packages/rounds/tests/test_ci_refs.py,
  packages/rounds/CHANGELOG.md.
- Tests: `test_an_account_asked_to_remove_with_a_key_off_removes_nothing` (refs key off,
  sweep off, both off; all three fail without the fix) and
  `test_an_account_asked_to_remove_with_both_keys_on_removes_the_stale_refs`.
  test_ci_refs.py and test_sweep.py: 108 passed, 1 skipped.
- Decision: the account reads `sweep.armed` as well as `sweep.refs_armed`. The text names
  "the key", but the setting's own doc and the command both say a removal needs both, so
  reading only one would let a second caller remove with the sweep switched off. Weight:
  small; it forecloses nothing, since the command already needed both.

### 8. lander-asks-for-old-target-runs-beside-a-waiting-batch: left out

The prerequisite named in `after` (9b1fe3ed3, "spare full target runs and fit red notices
to comms") is at the base. What I found:
- The whole-run rerun is `head_state`'s first `self.ci.rerun(..., failed=True)` for a red
  or cancelled head with no rerun on record. `head_state` is also how a running red batch
  reads the target's full run at its `M` (`target_failures`). The rule "the rerun waits
  until no batch waits or runs" would make that batch wait on a rerun that waits on the
  batch, so neither ever ends. The text does not say what should happen there (an
  exception for the batch that needs `M`, or reading `M` red without its rerun). That is a
  behaviour it does not name, so I built nothing.
- A likely cause of "the 14th time": `rerun_cancelled_jobs` counts a job as asked only
  when an ask returned code 0. An ask the host refuses is asked again at every pass, with
  no end, while `rerun_untried_jobs` stops after `UNTRIED_REFUSALS_MAX` refusals. The rule
  "a single job has an end to its tries" fits there, but making only that part would
  half-make the fix.
- Back to wait with:
  `moxi rounds fix back moxi lander-asks-for-old-target-runs-beside-a-waiting-batch --reason "a red batch reads its M through head_state, so the rerun rule needs a ruling on that batch; refused job reruns in rerun_cancelled_jobs have no end"`.

### 9. lander-green-notice-still-asks-the-director-for-a-fix: made (a2a3092e0)

`tell_main`'s green branch now goes through `reach_owner` with `about` `GREEN_ABOUT`.
`tell_no_session` then passes `green=True` to `director_notice`, which for green says only
the text (main is green again, the spell is over) and "Nothing is owed: no fix to give and
no lead to bring back.". It has no owner advice, no launch line, no red-main commission
and no "keeps landing" line. The short summary goes the same way, and so does
`reread_owner`'s later try, where the owner's green notice (`about == "green"`) finds the
owner without a session.
- Files: packages/rounds/src/moxi_rounds/batching.py, packages/rounds/tests/test_queue_main.py
  (not named by the fix: it holds the spell's red and green notice tests, beside which the
  new ones sit), packages/rounds/CHANGELOG.md.
- Tests: `test_a_director_told_main_is_green_again_is_owed_nothing` and
  `test_a_retry_of_main_green_again_tells_the_director_nothing_is_owed` (both fail without
  the fix). test_queue_main.py, test_queue_telling.py and test_notice_timer.py: 151 passed.

### 10. rounds-user-without-a-name-is-a-500-on-windows: made (447c7a94f)

`actors.default` catches `ImportError` (and so `ModuleNotFoundError`) beside `KeyError` and
`OSError` from `getpass.getuser()`, and its docstring says when each comes.
- Files: packages/rounds/src/moxi_rounds/actors.py, packages/rounds/tests/test_actors.py
  (new, as the fix names it), packages/rounds/CHANGELOG.md.
- Tests: test_actors.py, 4 tests. The `ModuleNotFoundError` case fails without the fix.
  test_page_acts.py, with its own actor tests: 37 passed with test_actors.py.

### Tests and checks for the slice

- Each fix's own files, as written in its section, before its commit; each new test
  fails without its fix, as its section says (fix 5's assertion fails by construction
  without the config lines).
- The whole rounds suite, once at 640b7a0e2 (all five fixes in), at -n 2, detached
  (`pytest -n 2 packages/rounds/tests`, browser tests deselected by default): 69 failed,
  12841 passed, 7 skipped in 1604 s.
  - 1 in test_contract.py: my own write in `_lay_tip_tests` (check 8). Fixed in 8d6853426;
    test_contract.py then passed.
  - 68 in test_rule.py: red at the base as well. I ran test_rule.py at bc7b1b1 in the
    same checkout and got 68 failed, 102 passed; at the tip, the same. Each fails with
    `moxi rounds: error: unrecognized arguments: Q1`: the tests give the positional `Q1`
    after `--text/--said/--record`, and argparse on this sandbox's Python 3.12.3 refuses
    it. I did not mend it: it is not in any fix, and it may pass on the lead's
    Python.
- rounds' browser tests in Chromium (`-m browser`, -n 2), in two parts: test_browser_page,
  home_questions, round, answers: 175 passed in 436 s; test_browser_rounds, home_feed,
  home_pins, acts: 53 passed in 184 s. No browser test changed, and no page file
  (web/, page.py, pagehandlers.py) was touched, so no render test is owed.
- Five repeats at -n 2 of the 13 new or changed tests (they run git and a stand-in
  command): 13 passed each time.
- `moxi-dev check --only names` on rounds before each commit: pass. ruff on each touched
  file: pass. `moxi-dev check --only refs packages/rounds` after fix 1: pass.
- `moxi-dev check --static` at 8d6853426: exit 0 (tags, refs, names, ruff, release,
  pronouns, machine, times, reads, starts pass). Its default base is this clone's local
  `main` (1395e2aa1, older than the build's base), since `--static` takes no `--base`.
- `moxi-dev check --only lint packages/rounds`: import contracts 3 kept, deptry clean
  in src and tests, exit 0.
- Changed test files, for the lead's Windows and macOS runs: packages/rounds/tests/test_actors.py
  (new), test_step_launch.py, test_ci_refs.py, test_queue_main.py, test_render_step.py.

## Decisions the design left open

- Fix 1: the base run lays the tip's test file over the base. It does not take a named
  set made by hand, which was the fix's second option. Weight: medium. It forecloses
  nothing: the verdict's gate is unchanged, so a named-set option can still be added.
- Fix 1: the laid files are said on the run's output and not recorded in `render.ran`.
  Weight: small. A later change can add a field; it would touch the event type's pins.
- Fix 7: the account reads both sweep keys, not only `sweep.refs_armed`. Weight: small;
  forecloses nothing.
- Fixes 3, 4, 6 and 8 are left out, each for the reason in its section. Each needs a ruling
  or a file of another package before it can be built as its text asks.
- No switch, no deploy step and no setting were added.

## The cloud session

- The notes copy was at /home/user/moxi-notes, beside the moxi checkout: 756M, 36437
  files (not counting .git). I can't tell how long its clone took: it was there at my
  first command (its folder dated 07:01:18 UTC, five seconds before it).
- Files of it I read: notes/designs/fixes-rounds-3/cloud-prompt-b1.md,
  brief-b1-build-1.md, base-b1-1.md, small-fixes.md, round-note.md, lead-notes.md (one
  line, no lead call for B1) and slices-b1.txt. Not read: queue-fxr3-b1-vb1.md (the
  checker's brief, not mine).
- Files I was sent to that were not there: none. The brief's "earlier stages' build
  reports" and b1-build.md don't exist (B1 is the round's first stage, and no slice was
  committed since the base). The `see:` pointers of the fixes (comms messages, one GitHub
  run log) are on the lead's computer, and I went on from the fixes' text. The module-
  shaping and commit skills are not here (see below).
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round
    store here; no switch was added, so none is owed;
  - the test machines: no Windows run on mini-2 and no macOS run on mac-1, and no
    `moxi remote run`;
  - the commit step: no `moxi repo rules`, so no Commit-Check trailer; commits use the
    repo's subject/body form, end in `[skip ci]` and are made under this sandbox's own
    identity;
  - skills: no commit or module-shaping skill. From CONTRIBUTING.md I decided: no new
    public surface (both new names, `_lay_tip_tests` and `_REMOVES_WITH`, are private;
    `GREEN_ABOUT` is a module constant of batching beside its other `*_WHY` constants and
    is not in `__all__`); a CHANGELOG bullet at the top of rounds' `## Unreleased` for
    each behaviour change and none for the test-only fix 5; bool parameters keyword-only
    (`green=`).
  - Firefox and WebKit browser runs and a render set.
- What I had to install or work around:
  - /etc/uv/uv.toml `native-tls = true`, the `checker` user, uv and the CA bundle in
    /usr/local, the checkout given to checker, and safe.directory: about 1 minute.
  - tini from apt: under 1 minute.
  - `uv sync --locked --all-packages` as checker: about 1 minute.
  - Chromium: Playwright 1.64.1 asks for revision 1248; I symlinked
    /opt/pw-browsers/chromium-1243 and chromium_headless_shell-1243 under those names in
    /home/checker/.cache/ms-playwright. It took seconds, and the browser tests ran on it.
  - Every `uv run` rebuilds the 29 workspace packages (about 30 s each time), which
    roughly doubled the cost of short runs. I did not chase why.
  - A foreground command here ends after 120 s, not 10 minutes. The long runs went
    detached with logs under /home/checker, and I polled them.
  - `moxi-dev check --static` refuses `--base`, so it ran against the clone's old local
    `main`.
- Times (UTC): first command 07:01:23; last push 08:17:04 (this report's commit). Test and check runs took
  about 55 minutes of the wall time: the whole suite 27 min, the browser tests 10 min,
  static and lint 4 min, and the per-fix runs, base comparisons and repeats about 14 min.
- My own token count, taken at 08:16:56 UTC from this session's transcript
  (/root/.claude/projects/-home-user/<session>.jsonl), each assistant message counted once
  by its id: input_tokens 332, cache_read_input_tokens 29154440, cache_creation_input_tokens
  240025, output_tokens 70192, requests 175.


## Hand-in

state: done
left: fix-list-holds-a-packages-fixes-until-the-open-groups-round-closes: left out, cause not found in the code (its section); back to wait with its moxi rounds fix back line
left: driver-check-job-may-run-on-the-harness-that-built-or-fixed: left out, needs launcher's rotation or an exclude form (its section); back to wait with its line
left: rounds-far-check-sends-a-test-file-that-skips-the-target-system: left out, no such far step in check_places.py (its section); back to wait with its line
left: lander-asks-for-old-target-runs-beside-a-waiting-batch: left out, its rule stalls a red batch reading its M (its section); back to wait with its line
left: rounds-rest-leg-passes-its-54-minute-bound-on-githubs-windows: left out, the base's third Windows leg already holds the named files (its section); back to wait with its line
left: Windows proof of the unnamed user: on mini-2, uv run --locked moxi-dev check --full --package rounds --test-file test_actors.py (and by hand, with USERNAME, USER, LOGNAME and LNAME unset, a page act answers the refusal and not a 500)
owed: Windows run of the changed test files on mini-2: uv run --locked moxi-dev check --full --package rounds --test-file test_actors.py --test-file test_step_launch.py --test-file test_ci_refs.py --test-file test_queue_main.py --test-file test_render_step.py
owed: macOS run of the same files on mac-1: uv run --locked moxi-dev check --full --package rounds --test-file test_actors.py --test-file test_step_launch.py --test-file test_ci_refs.py --test-file test_queue_main.py --test-file test_render_step.py
owed: rounds' browser tests in Firefox and WebKit (none changed): uv run --locked python -m pytest -n 2 -m browser packages/rounds/tests --ui-browser firefox, then the same with --ui-browser webkit
owed: test_rule.py's 68 failures (red at the base too, on Python 3.12.3 here): uv run --locked python -m pytest packages/rounds/tests/test_rule.py on the lead's computer, to see whether they are this sandbox's alone
owed: the scoped check at the tip: moxi rounds check moxi/fixes-rounds-3 B1 --wait

Five of the ten fixes are made, in six commits on claude/cloud-build-fxr3-b1 from
bc7b1b1: 447c7a94f (fix 10), b4450470d (fix 5), 76dcecf39 (fix 7), a2a3092e0 (fix 9),
640b7a0e2 and 8d6853426 (fix 1). Five are left out, each with its reason and its
`moxi rounds fix back` line in its section above; those go back to wait before the finish.
Nothing is in the tree uncommitted. No switch, setting or deploy step was added. No render
test is owed: no page file changed. This builder runs no finish; the lead queues it.

