# B1 build: small fixes of rounds (cloud session)

Branch `claude/cloud-build-fxr4-b1`, base `31bb5db6db14cd71b4c433e99c226afad73e36fd`.
The brief's report is `b1-build.md` in the round folder. In this cloud session it is this
file, CLOUD-REPORT.md, at the root of the moxi repository. No slice was committed on the
branch before this build (`git log 31bb5db..HEAD` was empty at the start).

## Slice 1 (B1): the 3 fixes of small-fixes.md

I made one commit per fix and pushed each once its tests were green. All changes are in
packages/rounds.

| # | Fix | Result | Commit |
|---|-----|--------|--------|
| 1 | rounds-killed-holder-tests-race-on-windows | made | 9d0b943a5 |
| 2 | fix-list-holds-a-packages-fixes-until-the-open-groups-round-closes | made, under the lead's ruling | 708d9e33d |
| 3 | lander-asks-for-old-target-runs-beside-a-waiting-batch | left out | none |

### 1. rounds-killed-holder-tests-race-on-windows: made (9d0b943a5)

Files: packages/rounds/tests/test_check_slots.py, packages/rounds/tests/test_check_driver.py,
as the fix names them.

- After the kill, both tests now wait until the process named in the holder's record has
  ended (`ended`, polling `proc.alive` on the record's pid and start time, bounded by
  `PROC_WAIT_S`). They no longer stop waiting when the launcher they started ends.
  - In test_check_slots.py the process comes from the holder record (`named_by`).
  - In test_check_driver.py it is the `own_pid` the lock records, read through
    `proc.identity` before the kill.
- The Linux stand-in: the spacing test has a third case, `behind a launcher` (POSIX
  only).
  - The holder runs as the child of a stand-in launcher (`LAUNCHER`).
  - The child ends 0.3 s after it sees its launcher is gone (`ENDS_AFTER_ITS_LAUNCHER`),
    the way the real Python outlives a killed venv launcher on Windows.
  - Without the new wait, this case fails here with the Windows error, `NotFree: ...
    held by proj-a/parts B1 ...; waiting between starts`. With the wait it passes.
  - The stand-in's 0.3 s is how long the stand-in's child outlives its launcher. It is
    not a wait in the test: the test itself polls for the end of the process.
- The case ids `nothing left` and `its run still runs` are unchanged.
- Tests:
  - both whole files at -n 2: 439 passed, 1 skipped.
  - the two tests, 4 cases in all, five times at -n 2: 4 passed each time.
- No CHANGELOG entry: the change is to tests only.

### 2. fix-list-holds-a-packages-fixes-until-the-open-groups-round-closes: made (708d9e33d)

Files: packages/rounds/src/moxi_rounds/small_fixes.py, packages/rounds/tests/test_small_fixes.py,
and two more, each for the reason given:
- packages/rounds/src/moxi_rounds/cli.py: `_small_fixes_note`, the lines `commission`
  prints about a group, also prints `small_fixes.left_out_lines`. Ruling 3 has the
  commission name the fixes it leaves out, and this is where the commission prints its
  small-fix lines.
- packages/rounds/CHANGELOG.md: one bullet.

Built as the lead's rulings say:
1. `outcome` reads a group as `LANDED` once its round's log holds `queue.landed` for a
   stage, with or without a `finish.done` after it.
2. A new outcome, `DROPPED`: the last `build.commissioned`/`build.dropped` of the round
   is a `build.dropped` and the round is still open.
   - It is not an open claim, so it holds no fix of its packages.
   - Its fixes read as waiting, and the reason is "its group X's build was dropped".
   - `moxi rounds fix list` prints `back: <that reason>` under each of them
     (`Fix.dropped_from`).
3. A fix is in one group at a time.
   - The fold lets a claim take a fix out of another group that has not landed. A claim
     is written only for fixes that wait (`_claim`'s gate under the project lock), so
     the other group's build was dropped when it was written.
   - When the dropped stage is commissioned again, the round reads `BUILDING`, so the
     hold is back. The group holds again the fixes no other group took.
   - The commission prints one `small fix left out: NAME, in a group ROUND` line for
     each of the others.
4. Tests in test_small_fixes.py:
   - `test_a_groups_build_holds_its_packages_other_fixes_only_while_it_is_open`, with
     cases `finished`, `merged by the lander` and `dropped`. A waiting fix is held while
     the build is open and groups once the build has ended that way, with the round
     still open.
   - `test_a_dropped_builds_fixes_wait_again_and_the_list_says_so_beside_each`.
   - `test_a_dropped_stage_commissioned_again_holds_only_its_fixes_no_group_took`: a
     second group takes fix-a alone. When the first stage is commissioned again,
     fix-a stays in the second group and is named on the commission's output. fix-b and
     fix-c are back in the first group, and both groups' claims are open.
   - Without the source change, 4 of the 5 new cases fail. The `finished` case passes
     at the base as well, as the earlier builder found.
- Tests: test_small_fixes.py, 130 passed. The other test files that use small fixes
  (lane_doctor, module, notice_passes, notice_timer, project_settings, queue_telling,
  settings), with test_commission.py and test_build_drop.py: 693 passed, 2 skipped.
- None of the new tests waits on time, a process or a socket, so they need no five
  repeats.

### 3. lander-asks-for-old-target-runs-beside-a-waiting-batch: left out

The rule can't hold beside what `head_state` does today until two things are decided:
- **Whose reading it is.** For the red batch's exception, the lander asks at `M` only
  for that batch's red jobs. Is the reading this gives recorded as the target's reading
  at `M`?
  - That reading is `main_read`, read back as `queue.main_at(M)`. Every other batch reads
    it, and so does the red-spell logic. `ci.failures` would count the target's
    cancelled jobs that were not asked for as failures there.
  - The other choice is to keep it as that batch's own result. `failing.comparison`
    today takes only the target's event at `M`.
- **Whether it still runs.** While a batch waits, `head_state` holds back the rerun of
  the whole run. Does it then report that head's run as still going? `push_head` pushes
  no newer owed head while an older head's run reads as going.

What I found, for whoever builds it:
- The whole-run rerun is `head_state`'s `self.ci.rerun(..., failed=True)`.
  - `head_state` runs for every owed head at the pass's end (`main_afterwards`) and for
    a red batch's `M` (`target_failures`).
  - Neither path looks at whether a batch waits.
- `rerun_cancelled_jobs` counts a job as asked only when the ask returned code 0. A
  refused ask is asked again at every pass, with no end. `rerun_untried_jobs` stops
  after `UNTRIED_REFUSALS_MAX`.
- "The last finished result of that job at that commit" has to come from the lander's
  own records: `before_jobs` and the per-job records' `conclusion`. `queue_ci` reads
  only each run's latest attempt (`latest_jobs`).

Back to wait, before the finish:
`moxi rounds fix back moxi lander-asks-for-old-target-runs-beside-a-waiting-batch --reason "the per-job reading at M for one red batch: the target's reading at M or that batch's own; and whether a whole rerun held back beside a waiting batch reads as going for push_head"`

### Tests and checks for the slice

- Each fix's own files, before its commit, as its section says.
- The whole rounds suite at 708d9e33d, -n 2, detached (browser tests deselected by
  default): 68 failed, 13065 passed, 7 skipped in 1599 s.
  - All 68 failures are in test_rule.py, red at the base as well. With the base's
    cli.py and small_fixes.py put back in this checkout, test_rule.py gave 68 failed,
    102 passed.
  - Each fails with `moxi rounds: error: unrecognized arguments: Q1`, as the earlier
    build found. It is not in any fix, so I did not mend it.
- rounds' browser tests in Chromium (`-m browser`, -n 2), in two parts:
  - test_browser_page, home_questions, round and answers: 175 passed in 445 s.
  - test_browser_rounds, home_feed, home_pins and acts: 53 passed in 300 s.
  - No page file changed (web/, page.py, pagehandlers.py), so no render test is owed.
- `moxi-dev check --only names packages/rounds` before each commit: exit 0.
- ruff on each touched file: pass.
- `moxi-dev check --static` at 708d9e33d: exit 0. Every step it runs passes: tags, refs,
  names, ruff, release, pronouns, machine, times, reads and starts.
- `moxi-dev check --only lint packages/rounds`: sync pass, lint pass (import contracts,
  deptry), exit 0.
- Changed test files, for the lead's Windows and macOS runs:
  - packages/rounds/tests/test_check_slots.py
  - packages/rounds/tests/test_check_driver.py
  - packages/rounds/tests/test_small_fixes.py
  - test_queue_batch.py is unchanged: fix 3 is out.

## Decisions the design left open

- Fix 1: the stand-in launcher's child outlives it by 0.3 s after it sees that its
  parent is gone, so the case shows the race every time.
  - Weight: small.
  - It forecloses nothing.
- Fix 2: a fix is "its group's" on a second commission when it has stayed in the
  group's claim since the drop. One that went into another group is left out and
  named, even if it has waited again since (sent back from the second group, or that
  group ended).
  - Weight: medium.
  - It forecloses nothing: a later change can have the commission write a new claim
    instead.
- Fix 2: the left-out fixes are named on `commission`'s printed output only. The round's
  `small-fixes.md` note is not rewritten, and the `commission` API (`Commissioned`) does
  not carry them.
  - Weight: small.
  - The builder of a stage commissioned again still reads every original fix in the
    note.
- Fix 2: nothing refuses a dropped stage's second commission when every fix of the
  group went elsewhere. It builds nothing, and the commission names each fix as left
  out. Only a group emptied before its first commission is refused, as before.
  - Weight: small.
- Fix 3 is left out, for the reason in its section.
- No switch, no deploy step and no setting were added.

## The cloud session

- The notes copy was at /home/user/moxi-notes, beside the moxi checkout: 766M, 36908
  files, not counting .git. I can't tell how long its clone took: it was there at my
  first command.
- Files of it I read, all in notes/designs/fixes-rounds-4:
  - cloud-prompt-b1.md
  - brief-b1-build-1.md
  - base-b1-1.md
  - small-fixes.md
  - lead-notes.md (one line, no lead call for B1)
  - round-note.md
  - slices-b1.txt
  - note-b1.md (the lead note, the same text the brief carries)
- Also read: notes/designs/fixes-rounds-3/b1-build.md, its sections 3 and 8 and its
  tests section, as the lead note asks.
- Not read: queue-fxr4-b1-vb1.md (the checker's brief) and small-fixes.md.bak-*.
- Files I was sent to that were not there:
  - Fix 1 names "small-fixes.md, rounds-killed-holder-spaces-start-test-windows" for its
    cause and probe. No small-fixes.md in the copy holds that entry. I could go on
    without it: the fix's text and the code gave the cause.
  - The `see:` pointers (two comms messages and a GitHub run log) are on the lead's
    computer. I went on from the fixes' text.
  - The brief's b1-build.md for this round and earlier stages' reports don't exist: B1
    is the first stage.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): there is no
    round store here. No switch was added, so none is owed.
  - the test machines: no Windows run on mini-2, no macOS run on mac-1, and no `moxi
    remote run`.
  - the commit step: no `moxi repo rules`, so there is no Commit-Check trailer. Commits
    use the repo's subject and body form, end in `[skip ci]`, and are made under this
    sandbox's identity.
  - skills: there is no commit or module-shaping skill here. From CONTRIBUTING.md I
    decided:
    - no new public surface: `DROPPED`, `LANDED_BY_THE_LANDER` and `left_out_lines` are
      module names of small_fixes, and small_fixes has no `__all__`.
    - one CHANGELOG bullet at the top of rounds' `## Unreleased` for fix 2, and none for
      the test-only fix 1.
  - Firefox and WebKit browser runs, and a render set.
- What I had to install or work around:
  - setup, about 1 minute in all: /etc/uv/uv.toml `native-tls = true`, the `checker`
    user, uv and the CA bundle in /usr/local, the checkout given to checker, and
    safe.directory.
  - tini from apt: under 1 minute.
  - `uv sync --locked --all-packages` as checker: about 1 minute.
  - Chromium: Playwright asks for revision 1248. I linked /opt/pw-browsers/chromium-1243
    and chromium_headless_shell-1243 under those names in
    /home/checker/.cache/ms-playwright. This took seconds.
  - Every `uv run` rebuilds the 29 workspace packages, a few seconds each time.
- Times (UTC): first command 13:00:30; last push at this report's commit, about 14:03.
  - Test and check runs took about 50 minutes of the wall time: the whole suite 27 min,
    the browser tests 12.5 min, static and lint about 5 min, and the per-fix runs,
    base comparisons and repeats about 5 min.
- My own token count, taken at 14:01:28 UTC from this session's transcript (the newest
  .jsonl under /root/.claude/projects/-home-user/), each assistant message counted once
  by its id:
  - input_tokens 140
  - cache_read_input_tokens 9550796
  - cache_creation_input_tokens 167011
  - output_tokens 50329
  - requests 74

  The report's commit came after these figures were taken.

## Hand-in

state: done
left: fix 3, lander-asks-for-old-target-runs-beside-a-waiting-batch, left out until two terms are decided (see its section); back to wait with moxi rounds fix back moxi lander-asks-for-old-target-runs-beside-a-waiting-batch --reason TEXT
left: the killed-holder race seen fixed on Windows on mini-2: uv run --locked moxi-dev check --full --package rounds --test-file test_check_slots.py --test-file test_check_driver.py
owed: Windows run of the changed test files on mini-2: uv run --locked moxi-dev check --full --package rounds --test-file test_check_slots.py --test-file test_check_driver.py --test-file test_small_fixes.py
owed: macOS run of the same on mac-1: uv run --locked moxi-dev check --full --package rounds --test-file test_check_slots.py --test-file test_check_driver.py --test-file test_small_fixes.py
owed: rounds' browser tests in Firefox and WebKit (none changed): uv run --locked python -m pytest -n 2 -m browser packages/rounds/tests --ui-browser firefox, then the same with --ui-browser webkit
owed: test_rule.py's 68 failures, red at the base too: uv run --locked python -m pytest packages/rounds/tests/test_rule.py on the lead's computer
owed: the scoped check at the tip: moxi rounds check moxi/fixes-rounds-4 B1 --wait

Fixes 1 and 2 are made, in 9d0b943a5 and 708d9e33d. Fix 3 is left out, with what has to
be decided. Nothing is in the tree uncommitted. test_queue_batch.py is unchanged, so its
long Windows run is not owed for this build. No switch, setting or deploy step was added.
No page file changed, so no render test is owed. This build runs no finish: the lead
queues it.
