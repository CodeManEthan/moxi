# B1 build: moxi/fixes-rounds-5 (cloud session)

The report the brief names as b1-build.md, written here as CLOUD-REPORT.md. Branch
`claude/cloud-build-fxr5-b1`, base `df140c5f06b19bce6e0499a415069aa06b610766`. No slice was
committed on the branch before this build started.

The one slice holds four fixes, one commit each:

| fix | state | commit |
| --- | --- | --- |
| render-verdict-counts-for-the-set-its-judge-read | made | `6f16ee27a` |
| rounds-doctor-says-gh-not-logged-in-for-an-old-second-account | made | `239fddab6` |
| render-step-test-moves-a-worktree-across-disks | made | `3b5423967` |
| cloud-send-refusal-tests-stand-still-on-windows | made: the tests were doing too much work, so the tests changed, not rounds | `940b0e8e3` |

Commit order: the third fix went first, then the second, the fourth and the first. That
is not the order small-fixes.md gives, and it is the one decision of mine on order (see
Decisions). Each fix touches only its own files, so the order changes none of them.

## Slice B1: the four small fixes

### render-step-test-moves-a-worktree-across-disks: made, `3b5423967`

- Built: in `test_a_kept_worktree_that_fails_the_proof_is_never_moved_or_removed[other
  checkout]` the other worktree is now made at its final place with `git worktree add
  ... <kept> main`. Before, it was made under tmp_path and moved there with `git worktree
  move`. Nothing is moved any more, so the test never crosses disks.
- File: packages/rounds/tests/test_render_step.py only.
- Tests: all three cases of the test are green here (in the run of test_ci.py plus that
  test: 258 passed). The red needs two disks, and here the temporary folder and the
  kit's cache are on one, so I could not show the old red. The change takes out the
  `move` that the fix's text names as the cause.

### rounds-doctor-says-gh-not-logged-in-for-an-old-second-account: made, `239fddab6`

- Built: `_CiAuth.logged_in` (doctor.py) runs `gh auth status --active`, plus
  `--hostname <host>` when `GH_HOST` names the host CI is read from. If gh refuses the
  flag (stderr `unknown flag: --active`, exit 1), it asks again with plain `gh auth
  status`, which is the old reading. The warning row names the command that was
  actually read (`gh auth status --active does not exit 0: gh's active account is not
  logged in to the repo's host...`). `gh_auth._needs_keyring` follows the argv: with
  `--active`/`-a` it checks only that each host's active token (`oauth_token`) is on
  disk, and no longer every stored user. The doctor docstring, the README's doctor row
  and the CHANGELOG say so.
- The version that brought `--active`: I could not pin it from here. gh 2.89.0 has the
  flag. A search found the packaged manual of gh 2.49.2 (openSUSE Leap 15.6) without it
  and later manuals with it. That is a reading of packaged manuals, not a changelog.
  The code does not depend on a version number: it falls back to plain `gh auth status`
  whenever gh refuses the flag. The lead can confirm the version from the gh
  changelog.
- "the host CI is read from": the CI row has no host of its own, and one `_CiAuth` serves
  every repo. I took `GH_HOST`, which gh itself reads, as "the host when it is known".
  Without it, `--active` alone reads each host's active account.
- Files: doctor.py, gh_auth.py, README.md, CHANGELOG.md, tests/test_ci.py. The fix names
  test_doctor.py, but the CI doctor rows' tests and fixtures (`gh_on_path`, `default_ci`,
  `ci_rows`, the keyring table) all live in test_ci.py, and test_doctor.py holds no CI
  test. So the new tests go beside the old ones there, and test_doctor.py is unchanged.
- Tests (test_ci.py): active good and second bad = ok, with argv `auth status --active`;
  active bad and second good = warn, with `--hostname git.example` from `GH_HOST`; a gh
  without `--active`, logged in = ok and not logged in = warn, each asked twice (with
  the flag, then without); three keyring rows for `--active`. The hang test's fake gh
  now accepts any `auth status` argv. Each new test fails on the old code (the fake gh
  answers 1 to a plain `auth status` when the second account is bad). test_ci.py: 258
  passed together with the third fix's test.

### cloud-send-refusal-tests-stand-still-on-windows: made, `940b0e8e3`

What I found first, as the note asks. I counted with a pytest plugin of my own, loaded
from my scratch folder with `-p`, which wraps `write.record`, `rendering.on_append`,
`rendering._put`, `rendering._log_bytes`, `rendering.note`, `log.parse_round` and
`files.atomic_write`:

| test | records | renders (`_put`) | log reads | log bytes read | atomic writes | time here |
| --- | --- | --- | --- | --- | --- | --- |
| earlier_run_s_refusals_..._don_t (before) | 71 | 71 | 142 | 942,017 | 185 | 5.48 s |
| old_refusal_never_ends_a_fresh_one_s_tries (before) | 75 | 75 | 150 | 1,046,521 | 193 | 5.72 s |
| puts_every_start_off_ends_with_75_after_wait_s | 10 | 10 | 20 | 29,641 | 28 | 1.46 s |
| start_the_service_puts_off_is_tried_again | 8 | 8 | 16 | 20,975 | 21 | 0.79 s |
| the_time_the_lock_took_counts_against_... | 38 | 17 | 34 | 69,971 | 44 | 1.25 s |
| no_result_in_wait_s_ends_with_75_... | 14 | 13 | 26 | 44,216 | 36 | 3.32 s |
| a_send_a_person_must_fix_ends_with_3_... | 6 | 6 | 12 | 13,825 | 18 | 0.64 s |
| the two, after the fix | 11 and 23 | 11 and 23 | 22 and 46 | 34,097 and 118,217 | 31 and 63 | 1.39 s and 2.81 s |

- Verdict: a test doing very much slow work, not a hang of rounds. Every record costs
  about the same in every test of the file (about 75 ms here). The two tests made 71 and
  75 records, where no other test in the file makes more than 17 renders. Their 429s
  named no `retry_after_s`, so a waiting check tried again at every 60 s poll
  (`_wait_to_try`) through four windows of 1000 s. Each refused try records its sending
  and its outcome, and each record renders the round's note again. The note's history
  grows with every event, so the render is not needless work. Nothing in that path waits
  on real time against the test's faked clock: only `cloud_send._monotonic`, `_now`,
  `_sleep` and `log.stamp` are faked, and the file locks use real time. If a record
  costs about 3 s on the Windows machine, 71 of them is the 200 s seen, and a neighbour
  with 10 records would take about 30 s there. I can't measure that here. It is the
  first thing the lead's Windows run should look at (owed below).
- The stack in `rendering._put`'s `read_bytes` under `write.record` fits that reading:
  that is where every one of those renders spends its time. I saw no sign of a read
  that blocks.
- Mended in the test, as the counts say: those two tests' 429s now carry
  `retry_after_s=250`, so the same 1000 s windows hold four tries. The proofs are
  unchanged: refusals of an earlier run in the same row count, older ones don't, and an
  old 401 never ends a fresh row. One figure moves with the spacing: the first test's
  earlier run now ends 350 s into its row (five sleeps of a 250 s wait), so the next
  run waits the 650 s left, not 600. rendering.py and write.py are unchanged.
- Tests: both tests 5 times under -n 2, all green (5.0, 4.7, 4.3, 4.3, 4.4 s for the
  pair). test_check_in_cloud_send.py whole: 255 passed in 81 s. There was no red to show
  without the fix: the test did not fail here, it was slow.

### render-verdict-counts-for-the-set-its-judge-read: made, `6f16ee27a`

- (1) The mark: `render_step.set_mark(shots_dir, index)` is the first 16 hex digits of
  the SHA-256 of the index as JSON with sorted keys, then the name and SHA-256 of each
  tile its pictures name, in name order. It is None if a tile can't be read. A run that
  takes a set records it in `render.ran` as `mark` (None with no set; the event type
  gains the field). `moxi rounds next` prints it in the render step's `reads` (`the set
  in <dir> has the mark <m>: the report names it with set = "<m>"`, after the picture
  lines) and in the `then` line that sends the judge (`writes render-B<n>.md naming set
  = "<m>", then: moxi rounds verdict ...`). The judge's brief is built from `next`'s
  group (`step_launch` calls `next_step.group`), so it carries both lines.
- (2) The report's block takes `set` (16 hex digits), an optional key of a step report
  that a render report alone may give (`report_block._of_step` refuses it on another
  step). The verdict event keeps it as `set`, and `states.Verdict.set_mark` reads it. A
  verdict that names a mark counts for a set of that mark alone (`counts_for`), in
  `is_judged` (the finish gate through `owed`, and `move`), in `move`'s reading of
  whether the last verdict read the tip, and in `logged`. If a newer set serves by the
  time it lands, it is still recorded and leaves the step open, and `moxi rounds
  verdict` prints a `set:` line at once: `it counts for the set <a> alone: a newer set,
  <b>, at <tip>, waits for a judge, so the step is not closed by it`.
- (3) A report with no `set` counts as before, and the verb prints `set: the report
  names no set: it counts for the set that serves its head, as a report with no set
  always did`. A mark that matches no `render.ran` of the build is refused (`the report
  names the set <m>, and no set of B<n> on record has that mark`).
- (4) Tests (test_render_step.py): `test_a_verdict_counts_for_the_set_its_judge_read`.
  The judge reads a set (shot with a failed base half, so a retry may run at the same
  tip), the retry publishes a differing set at that tip, and the verdict naming the
  first set lands: the step still waits and the log's own reading still owes it. With
  an equal set from the retry the verdict counts. Also `set_mark`'s own reading (same
  content, same mark; a changed tile or index, another; a missing tile, None).
  test_verdict.py: the mark kept, the newer-set line, the no-set line, and the refusal
  of an unknown mark (the log unchanged). test_report_block.py: `set` refused on
  another step and read on a render report; the empty block's fill table gains `set`.
  Two tests of `next` that pin the `then` line now expect the mark. Every new test fails
  on the code without the fix (checked by stashing the source: 6 failed).
- Files beyond the fix's list, each for its reason: report_block.py (the block's new
  key), state.py (the Verdict field), events.py (the two event fields), verdicts.py (the
  refusal, the event field, the verb's line), cli.py (printing it), next_step.py (`next`
  and the judge's brief print the mark), README.md and CHANGELOG.md. All are in rounds.
  The fix's own text asks for each of these surfaces (the mark printed by `next` and the
  brief, the block carrying it, the verdict command's words), so none is a capability it
  did not ask for. test_verdict.py was named; test_report_block.py was needed for the
  new key.
- Tests run: test_report_block, test_verdict, test_render_step, test_render_owed,
  test_render_rule, test_render_heads, test_render_runner, test_datablock and test_next
  together: 551 passed.

### The check, for the slice

- `moxi-dev check --only names packages/rounds`: exit 0 before each commit.
  `--only refs`: exit 0. `ruff check packages/rounds`: all checks passed.
- The whole rounds suite: at the code tip `6f16ee27a`, `-n 2`, run detached: 13,194 passed, 7 skipped, 68 failed in 1,676 s. All 68 reds are in tests/test_rule.py, and the same 68 are red at the base `df140c5` (run there alone: 68 failed, 102 passed). The cause is in this sandbox: `moxi rounds rule ROUND --text ... --record ... Q1` exits 2 with `unrecognized arguments: Q1`. The optional `ITEM` positional comes after the options, and the system Python here, 3.12.3, has an argparse that does not take it there. None of my commits touches `rule`. I did not mend it: it is outside this build and is not seen on the lead's machines.
- The browser tests of rounds (Chromium): `-m browser -n 2`, run detached: 228 passed in 669 s. No page file changed, so no render test is owed under the brief's rule.
- `moxi-dev check --static`: exit 0: tags, refs, names, ruff, release, pronouns, machine, times, reads and starts pass. I ran it against a local `main` set to the base for the run and set back after: this clone's `main` is GitHub's old one.
- `moxi-dev check --only lint`: rounds: sync pass, lint pass (deptry: no dependency issues), exit 0.

What a next slice must know: there is none in this build. The mark is in `render.ran`
from now on. A set recorded before this has no mark, so a report naming a mark can't
name it. The judge of such a set writes no `set`, and its verdict counts as before.

## Decisions

- Commit order (minor, forecloses nothing): I committed the third fix, then the second,
  the fourth and the first. That is against the lead note's "small-fixes.md's order".
  The reason: the first is far the largest, and I put the three small ones on the branch
  first so that running out of context could not cost them. The fixes touch separate
  code. One overlap: the third fix's test file (test_render_step.py) also gains the first
  fix's tests, in a later commit.
- Fourth fix mended in the tests, not in rounds (minor, forecloses nothing): the counts
  show no needless work per event in rounds. Every record renders the note once, and
  the note shows each event. A slower render path on Windows, if the lead's run finds
  one, is a separate fix.
- The mark's form (minor, forecloses nothing): 16 hex digits of a SHA-256 over the index
  (sorted-key JSON) and each tile's name and SHA-256. An index that holds a run's own
  time or path would give an equal set a new mark. The stand-in index holds neither,
  and a project's command should keep its index free of them for the equal case to
  hold.
- A verdict naming a mark counts by mark, and still by line and head (minor): a verdict
  counts for a set when it is newer than the set, names its commit or the tip, and names
  its mark (or none). I did not make an older verdict count for a later set of the same
  mark: the fix asks for a verdict that counts for its set alone, not for one that
  counts again.
- "the host CI is read from" is read as `GH_HOST` (minor, forecloses nothing): see the
  second fix.
- test_ci.py in place of test_doctor.py for the second fix's tests (minor): see there.

No switch was added, and there is no deploy step.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the checkout. 780M, 37,763 files
  (`git ls-files` and `find` both give 37,763). How long its clone took I can't tell: it
  was there when the session began. The files I read: notes/designs/fixes-rounds-5/
  cloud-prompt-b1.md, brief-b1-build-1.md, base-b1-1.md, note-b1.md, lead-notes.md,
  slices-b1.txt, round-note.md, and the head of queue-fxr5-b1-vb1.md (its commission
  block). small-fixes.md's text is in base-b1-1.md, and I read it there. The files I was
  sent to that were not there: the frozen design and earlier stages' build reports
  (none exist for this fix flow); the comms messages each fix cites
  (comms:4611686018427473899, ...3992, ...4346), which are not in the copy, and I went
  on from the fixes' text; the skills the brief names (commit, module-shaping), which
  are not here (see below). I could go on without each.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round
    store here;
  - Windows (mini-2) and macOS (mac-1) runs: owed below;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: commits carry a
    plain message ending in `[skip ci]`;
  - the skills: none is here. For the commit form I followed git log's style (`rounds:
    <what>`, a plain body). For CHANGELOG, naming and lists I followed CONTRIBUTING.md:
    an Unreleased bullet at the top, `_s` units, and new `__all__` entries at their
    sorted place in the keep-sorted block of render_step.py;
  - Firefox and WebKit runs, the render set, and a look at a render test's picture.
- What I installed or worked around, with the time each cost: `native-tls` in
  /etc/uv/uv.toml, the user `checker`, uv and the CA bundle copied, the checkout chowned,
  and git `safe.directory` (about 1 min); tini from apt (under 1 min); the base commit
  was not on the named ci/ ref and was fetched by its hash (under 1 min); a symlink of
  the preinstalled Chromium 1243 under the revision Playwright 1248 asks for (1 min);
  my count plugin first tripped the test fence by writing a file, so it reports through
  pytest's terminal summary instead (1 min). I stopped a first full baseline run of
  rounds after 2.5 min to keep to one pytest run at a time while I worked. Instead I
  ran each red at the base by itself (see the suite line above).
- Times (UTC): first command 20:28:30; last push 21:38 (the report commit at 21:37, then this correction of its push time). Test and check runs took
  about 50 of the 71 minutes (the full suite 28 min, browser 11 min, static 3 min, the rest in short runs). Most of it ran detached while I worked, and nothing of mine was left running of the wall time.
- My own token count: taken at 21:36 UTC from /root/.claude/projects/-home-user/<session>.jsonl, summing each assistant message id once: input_tokens 253; cache_read_input_tokens 20,184,024; cache_creation_input_tokens 211,802; output_tokens 71,048; 133 requests.

## Hand-in

state: done
left: the Windows run of the two cloud-send tests and the whole changed files: `uv run --locked python -m pytest packages/rounds/tests/test_check_in_cloud_send.py -k "earlier_run_s_refusals or old_refusal_never" -n 2` on mini-2, then that file whole, and the time each of the two takes beside a neighbour (`test_a_service_that_puts_every_start_off_ends_with_75_after_wait_s`)
owed: Windows (mini-2) and macOS (mac-1) runs of every changed test file: `uv run --locked python -m pytest packages/rounds/tests/test_ci.py packages/rounds/tests/test_render_step.py packages/rounds/tests/test_check_in_cloud_send.py packages/rounds/tests/test_verdict.py packages/rounds/tests/test_report_block.py -n 2`
owed: `test_an_earlier_run_s_refusals_in_the_same_row_count_and_its_older_ones_don_t` and `test_an_old_refusal_never_ends_a_fresh_one_s_tries` on Windows, alone: `uv run --locked python -m pytest "packages/rounds/tests/test_check_in_cloud_send.py::test_an_earlier_run_s_refusals_in_the_same_row_count_and_its_older_ones_don_t" "packages/rounds/tests/test_check_in_cloud_send.py::test_an_old_refusal_never_ends_a_fresh_one_s_tries"`
owed: the third fix's red on two disks: `uv run --locked python -m pytest "packages/rounds/tests/test_render_step.py::test_a_kept_worktree_that_fails_the_proof_is_never_moved_or_removed"` with the temporary folder on a /tmp in memory and the cache on /var/tmp
owed: Firefox and WebKit runs of rounds' browser tests: `uv run --locked python -m pytest packages/rounds -m browser --browser firefox --browser webkit -n 2`
owed: the scoped check in the cloud: `moxi rounds check moxi/fixes-rounds-5 B1 --wait`

All four fixes are made and pushed, one commit each, and the report is the last commit. The whole rounds suite is green but for test_rule.py's 68, which are red at the base as well (this sandbox's Python 3.12.3 argparse). Rounds' Chromium browser tests, `--static` and lint pass. The proofs the fixes ask for on Windows and macOS, and the cross-disk red, are the lead's runs above. The finish is the lead's to queue; I ran no rounds command. Changed test files, for the lead's Windows and macOS runs: packages/rounds/tests/test_ci.py, test_render_step.py, test_check_in_cloud_send.py, test_verdict.py and test_report_block.py.
