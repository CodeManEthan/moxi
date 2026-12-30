# Fix pass (fxr4-b1-f1)

Branch `claude/cloud-build-fxr4-b1-f1`, started at `515d80ae578df3b06dcbb4b6992e9ba4535336bd`
(the first builder's tip, the same files as ed70729a06 on the lead's computer). This
file is this pass's part of the round's `b1-build.md`: it goes behind the first
builder's sections.

## The merge

None. The brief says this fix takes no merge of main, and none was made or fetched.

## The findings

| id | severity | what changed | commit |
|----|----------|--------------|--------|
| L1 | major | a claim takes a fix out of another group however that group ends | 47e58d594 |
| L2 | minor | the two docstrings reflowed | 47e58d594 |
| L3 | note | no action, as the check says | none |

Both are in packages/rounds/src/moxi_rounds/small_fixes.py and its test file, as the
scope says. No other file changed. The CHANGELOG bullet of the first commit already says
what the fix makes true ("the group holds again only those of its fixes no other group
took"), so it is unchanged.

### L1: fixed

The cause: in `fold`, `takes` let a claim take a fix that sat in another group only
when that group's *final* outcome (from `outcome_of`, read at the end of its log) was
not `LANDED`. So when the first group's stage was commissioned again and landed, the
second group's claim, read again, no longer took the fix: it stayed in the first group
and read fixed there.

The fix: `takes` drops that test. A claim now takes a fix that waits, or one that sits
in another group, whatever that group reads now.
- Why that holds: a claim is written only under the project's lock, for fixes that wait
  then (`_claim`'s gate). A fix in another group waits only while that group's build is
  dropped or its round ended. So a claim that names it is itself the record that the
  fix waited when the claim was written. Nothing is read from how the groups ended.
- From then on the fix is the second group's: `left_in` leaves it out of the first
  group, the first group's landing does not make it fixed, and only the second group's
  landing does. If the second group is dropped or sends it back, it waits.
- `fold`'s docstring says so, and the module docstring says that a fix the second
  commission left out is never the group's again.

Tests, all in packages/rounds/tests/test_small_fixes.py. The steps up to the second
commission are now a helper, `commissioned_again`, which the first builder's test uses
too.

| lead's test | test | without the fix |
|---|---|---|
| 1 | `test_a_stage_commissioned_again_that_lands_fixes_only_what_it_held[finished]`, `[merged by the lander]` (first half) | red, both cases: fix-a reads fixed in the first group |
| 2 | the same tests (second half): the second group lands, fix-a is fixed in it | red (stops at the first half) |
| 3 | `test_a_fix_the_second_group_lets_go_waits_when_the_first_lands_after[dropped]`, `[sent back]` | red, both cases: fix-a reads fixed in the first group |
| 4 | `test_a_stage_commissioned_again_and_dropped_again_sends_back_only_what_it_held` | already right: fix-b and fix-c wait, dropped from the first group, fix-a stays in the second |
| 5 | `test_a_group_never_dropped_fixes_every_fix_it_holds_when_it_lands[finished]`, `[merged by the lander]` | already right |

`test_a_dropped_stage_commissioned_again_holds_only_its_fixes_no_group_took` (the first
builder's test) passes with and without the fix.

Does the record hold enough? For the probe and the five cases, yes: the order of the
project log's claims tells what each group holds, and the second commission takes the
fixes still in the group then. No new line is needed, and old logs fold as before: the
only claims that now read otherwise name a fix in a group that landed later, and the
gate writes such a claim only while that group's build is dropped. One gap remains that the record can't close, and this pass does not close it:
a commission does not take the project's lock. If a second group's claim is written
between the moment a dropped stage's commission is written and the moment the claim's
gate reads the round, the fold gives the fix to the second group, though the first
group's builder may build it too. The smallest line that would tell it: the names of the
small fixes a commission takes, written on that stage's `build.commissioned` (for
example a `small_fixes` field), with the fold reading a claim of a fix the commission
took as taking nothing. That is new data on an event, and so it is the lead's decision,
not this pass's.

### L2: fixed

- The module docstring's long line is reflowed into the paragraph, with the new sentence
  for L1 in it.
- The `Claim` docstring's line that passed 90 characters is reflowed.
- No line the pass wrote passes 91 characters. No test: a docs finding needs none.

### L3: no action, as the check says.

## Tests and checks of the pass

All runs on this cloud machine (Linux, 4 cores), as a user that isn't root, at -n 2.

- test_small_fixes.py at the base's source with the new tests: 4 failed, 4 passed, of
  the 8 new and helper-based cases (the red ones are named above).
- test_small_fixes.py with the fix: 137 passed.
- The other files that use small fixes, with test_contract.py: test_contract,
  test_commission, test_build_drop, test_lane_doctor, test_module, test_notice_passes,
  test_notice_timer, test_project_settings, test_queue_telling and test_settings: 694
  passed, 2 skipped.
- The whole rounds suite at 47e58d594 (browser tests deselected): 68 failed, 13072 passed, 7 skipped
  in 1659 s. All 68 are in test_rule.py, each `moxi rounds: error: unrecognized
  arguments: Q1`, the same 68 the first builder found red at the base. No other test
  failed.
- rounds' browser tests in Chromium (`-m browser`): in two parts, both green. test_browser_page,
  home_questions, round and answers: 175 passed in 443 s; test_browser_rounds,
  home_feed, home_pins and acts: 53 passed in 181 s.
- `moxi-dev check --only names packages/rounds` before the commit: exit 0.
- ruff on the two files: pass.
- `moxi-dev check --static` at 47e58d594: every step passes on the code (refs, names, ruff, release,
  pronouns, times, reads, starts). Its tags and machine steps failed only on the first
  builder's CLOUD-REPORT.md, which this file replaces; run again with this file in the
  tree: machine passes. Tags fails only on this file's finding ids
  (L1, L2, L3), which the brief asks this report to cite. No code, test or doc file is
  flagged. The check sees this report as part of the tree only because the report sits
  at the repo's root on this cloud branch; on the lead's computer the section goes in
  the round's folder.
- `moxi-dev check --only lint packages/rounds`: sync pass, lint pass (import contracts, deptry), exit 0.
- No new test waits on time, a process or a socket, so no five repeats are owed.

## Decisions

- L1: a claim is trusted as the record that its fixes waited when it was written. The
  fold reads no time and no group's end to judge it.
  - Weight: medium.
  - It leaves the commission's own race (above) open. That needs a new field, which is
    the lead's to decide.
- No switch, setting or deploy step was added.

## Skills

There is no commit skill here. From CONTRIBUTING.md and git log: one commit for both
findings (they are in the same two files), a subject `rounds: ...`, a plain body, no
trailers, and `[skip ci]` as the last line. There is no `moxi repo rules`, so there is no
Commit-Check line.

## The cloud session

- The notes copy was beside the moxi checkout, at moxi-notes: 768M, 36991 files, not
  counting .git. I can't tell how long its clone took: it was there at my first command.
- Files of it I read, all in notes/designs/fixes-rounds-4:
  - cloud-prompt-fxr4-b1-f1-fix.md
  - cloud-brief-fxr4-b1-f1-fix.md
  - verify-b1-fxr4-b1-vb1.md
  - b1-build.md
- Files I was sent to that were not there: none the work needed. The comms messages, the
  helper scripts and the logs the brief names are on the lead's computer; I went on from
  the brief's text.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): there is no
    round store here. No switch was added.
  - the test machines: no run on mini-2, mac-1, mini-1 or mac1-vm, and no `moxi remote
    run`.
  - the commit step: no `moxi repo rules`, so no Commit-Check trailer.
  - skills: none is here (see Skills).
  - Firefox and WebKit runs, a render set.
- What I had to install or work around, about 3 minutes in all:
  - uv's `native-tls` setting, the `checker` user, uv and the CA bundle under /usr/local,
    the checkout given to checker, safe.directory: under a minute.
  - tini from apt: under a minute.
  - `uv sync --locked --all-packages` as checker: about a minute (its first try failed:
    the checker's cache folder had been made by root).
  - Chromium: Playwright asks for revision 1248; I linked the preinstalled 1243 builds
    under those names in the checker's Playwright folder. Seconds.
  - The static check's tags and machine steps failed at my commit on the first
    builder's CLOUD-REPORT.md alone (a stage tag on its line 8, a home path on its line
    220). This report replaces it and is checked again below.
- Times (UTC): first command 14:26:23; first push 14:33:41; last push at this report's commit, about 15:24.
  - Test and check runs: about 47 minutes of the wall time: the whole suite 28 min,
    the browser tests 10.5 min, the static check three times at about 3.3 min each, and
    lint, names and the fix's own runs about 2 min.
- My own token count: taken at 15:22:14 UTC from this session's transcript (the newest
  .jsonl under /root/.claude/projects/-home-user/), each assistant message counted once
  by its id:
  - input_tokens 123
  - cache_read_input_tokens 6876182
  - cache_creation_input_tokens 100204
  - output_tokens 30404
  - requests 66

  The report's commit came after these figures were taken.

## Hand-in

state: done
left: none
owed: Windows run of the changed test file on mini-2: uv run --locked moxi-dev check --full --package rounds --test-file test_small_fixes.py
owed: macOS run of the same on mac-1: uv run --locked moxi-dev check --full --package rounds --test-file test_small_fixes.py
owed: rounds' plain suite and the static check on mac1-vm, as the brief's load rule says: vm-suite.sh rounds, then vm-static.sh
owed: rounds' browser tests in Firefox and WebKit (none changed): uv run --locked python -m pytest -n 2 -m browser packages/rounds/tests --ui-browser firefox, then the same with --ui-browser webkit
owed: the scoped check at the tip: moxi rounds check moxi/fixes-rounds-4 B1 --wait
owed: the lead's decision on a commission's own record of the small fixes it takes (see L1), not needed for this pass

The two findings to fix are fixed in 47e58d594, and the note needs no action. Nothing
is in the tree uncommitted. No page file changed, so no render test is owed. This pass runs no finish:
the lead queues it.
