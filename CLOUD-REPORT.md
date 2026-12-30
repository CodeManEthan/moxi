# B1 build: 3 small fixes of cloud

Branch claude/cloud-build-fxcl1-b1, from 3508609f1cdcc2f6ed72bd63aaa356d7d7650852. Two
fixes are made, one commit each. One fix is left out. The fixes are taken by fix, not in
the list's order: no fix names another (the first one's `after:` names another round).

## Slice B1: the fixes of small-fixes.md

### cloud-doctor-refused-auth-status-test-needs-a-real-claude-on-windows: made

Commit 7b6fb48e1 `cloud: find the refused auth status test's claude on every system`.
File: packages/cloud/tests/test_doctor.py.

- Cause, from the code: `doctor.terminal_start_row` finds claude with `shutil.which("claude")`
  before it calls `proc.run`. The test replaces `proc.run` with a refusal, but the
  `stand_in_claude` it gave is a file named `claude` with no extension. On Windows, `which`
  finds only names with a PATHEXT extension, so without a real Claude Code the row stopped
  at "claude is not on PATH". The run never reached the refused call.
- Fix: the test patches `doctor.shutil.which` so it names a claude path. The refused run
  starts nothing, so no stand-in file is needed. The test also checks that the refused
  run was called with `[claude, "auth", "status"]`. That is a new assertion: the test
  proves at least what it proved before.
- The test fails without the fix only on a Windows with no claude on PATH. That can't be
  seen here.
- Tests: test_doctor.py, 83 passed.

### cloud-suite-takes-most-of-an-hour-on-windows: made, in test_notesedits.py only

Commit 2ec02d9df `cloud: save and read home in one git process in the notesedits tests`.
File: packages/cloud/tests/test_notesedits.py.

- I counted the git processes each test starts with a pytest plugin of my own, kept in the
  scratch folder and loaded with `-p`. It wraps `subprocess.Popen` and counts each start
  whose program is git. Counts at the base for the three named files:
  test_notesedits.py 105,566, test_watch.py 39,310, test_notes_histories.py 6,822
  (151,698 in all). About 0.1 s a git process on the Windows machine under load explains
  the 4,038 s run in windows-durations.md. test_notesedits.py is about two thirds of the
  suite's git work, spread over 1,262 tests that are each too small to show in a top 15.
- What the test harness repeats there: `Session.save` ran 5 git processes (read-tree,
  update-index, write-tree, commit-tree, update-ref) at every look that changed home.
  `Session.at_home` / `Session.text` ran one `git cat-file blob` per note.
- Fix: `save` makes the same parentless commit on the same `refs/heads/notes-cloud/own`
  with one `git fast-import --force`. Each path is C-quoted, so names git would quote still
  work. `at_home` reads every text of home with one `git cat-file --batch`, through a new
  `Session.texts`.
- Counts after the fix: test_notesedits.py 85,810 (−19,756, −18.7 %). test_watch.py and
  test_notes_histories.py are unchanged (39,330, 6,822). The three files together go from
  151,698 to 131,962 (−13 %). On Linux the whole cloud suite at -n 2 went from 254.2 s to
  231.8 s.
- What the tests prove is unchanged: the same 1,192 pass and 70 skip. As a check, I made
  the new save a no-op and every test of the file still passed. So no test of the file
  reads the saved branch; it is there for fidelity. The old 5-process save made the same
  branch, so this was true at the base as well. I wrote this down and changed nothing
  about it.
- Not done under this fix:
  - test_watch.py: its set-up is already shared (`export` copies the exports a session
    made once), and its git work is the watcher's own (next fix).
  - test_notes_histories.py: each history's set-up is about 16 git processes of 300–600,
    and the copies would need their origin rewritten. I left it as not worth the change.
    Splitting the Windows job's groups (ci-windows-package-groups-can-pass-the-jobs-time-limit)
    is still the other remedy.

### cloud-tests-end-at-900-s-bound-on-github-windows: left out

Files read: test_watch.py, test_notes_histories.py, and in the source: watch.py `run_loop`
and its sleeps.

- What the loop tests wait on:
  - No real time. The `clock` and `loop` fixtures replace `watch.time` (time, monotonic,
    sleep), `watch.datetime` and the committer's `_now` with a `HeldClock`. Every sleep of
    `run_loop`, the last look's pause included, moves that clock. Every `time.sleep` in
    watch.py goes through it.
  - Proof: test_the_loop_pushes_again_with_no_new_change starts 911 git processes and
    runs in 1.8 s here.
- What they spend: the watcher makes a pass every 5 held seconds, and each pass starts
  about 43 git processes (rev-parse 327, config 117, ls-tree 75, ls-files 67, hash-object
  63 … in that test). The tests plan 60–100 held seconds, because the watcher's settle
  time (15 s) and push retry (60 s) are what they prove.
  - Counts at the base: the loop pushes again 901, keeps saving across a restart 862,
    keeps saving when its clone is removed 690, a failed push tried again 536.
  - Test-side git (`on_remote`, `branches`) is a few calls per test.
- Why it is left out: each likely fix in the text is either not the cause or not this fix's
  to make.
  - "sleep where a clock or an event would do": not the cause. They already use a clock.
  - Fewer git processes per pass: that is a change to watch.py and notesedits.py (the
    watcher's behaviour), outside the fix's files.
  - Ending each plan right at the pass the rule pushes in: saves about 15 % and ties each
    test to the pass cadence and settle time. That is a looser test in practice.
  - Cutting the count or size of the random histories on Windows: Windows would prove
    less, which this build may not ship.
  - A group of their own: the CI workflow, a file the fix doesn't name.
- What is left for a group: the Windows job split, or a cheaper idle pass in the watcher.
  The notesedits cut above also shortens the group-3 leg that hit the bound. It was seen
  once; I have no record of a second time.
- Back to wait: `moxi rounds fix back moxi cloud-tests-end-at-900-s-bound-on-github-windows --reason "loop tests already run on a held clock; their cost is the watcher's own git calls per pass, outside the fix's test files"`

### Tests and checks

- Whole cloud suite, at the base and at the tip (-n 2, Linux): 2 failed, 2017 passed,
  71 skipped. The 2 reds are the same at the base and at the tip, in files no fix touches:
  - test_notes.py::test_a_staging_run_holds_its_dir_and_cleanup_leaves_it (AttributeError
    `code` on a SimpleNamespace stand-in)
  - test_script.py::test_odd_values_and_names_arrive_byte_for_byte[--] (`moxi config set`
    usage line in the setup script's stderr)
- cloud has no browser tests (`-m browser` collects none).
- `moxi-dev check --only names packages/cloud`: clean. ruff on the changed files: clean.
- `moxi-dev check --static`: exit 0. `moxi-dev check --only lint packages/cloud`: exit 0.
- No timed test was added or changed, so no fivefold repeat is owed.
- Found after the runs: test_setup.py leaves a detached `moxi cloud watch --run --starter
  setup` running after the suite ends. There was one each from test_a_whole_session_then_a_second_run,
  test_an_unattached_loadout_repo…, test_no_project_without_one_clear_clone and
  test_the_mode_off_places_no_gl…, from the base run and from the tip run alike. Their
  HOME is the test's tmp. I stopped all eight by pid. This is not in any fix's scope:
  it is a note for a later fix.

## Decisions the design left open

- Fix order: done by fix, not by list order; no fix names another. Light weight;
  forecloses nothing.
- fix 3 patches `which` rather than writing a Windows-findable stand-in (`claude.cmd`).
  The refused run starts nothing, so a file that Windows finds would prove nothing more.
  Light weight; forecloses nothing.
- fix 2 is made in test_notesedits.py only. The other two named files hold no repeated set-up
  worth sharing (above). Medium weight: the Windows leg may still pass its bound until the
  groups are split.
- fix 1 is left out (above). Medium weight; it goes back to wait.
- No skill was here. I took naming and commit form from CONTRIBUTING.md and git log:
  commits are `cloud: <what>` with a plain body, and the bool and name rules held. No
  switch, no deploy step.

## The cloud session

- The notes copy: /home/user/moxi-notes, 751M, 36,226 files. The clone was there before my
  first command, so I can't tell how long it took.
  - Read: notes/designs/fixes-cloud-1/cloud-prompt-b1.md, brief-b1-build-1.md,
    base-b1-1.md, small-fixes.md, windows-durations.md, lead-notes.md, round-note.md,
    slices-b1.txt, and the headings of queue-fxcl1-b1-vb1.md.
  - Named but not there: the log of queue job main5w-cloud (~/tmp/fleet-lead/main-52593687155,
    named in small-fixes.md); comms:4611686018427467676 and 3e327fc8@2026-12-29T21:36Z; the
    GitHub run logs. I went on from the fixes' text and windows-durations.md.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch, fix back);
  - Windows runs on mini-2 and macOS runs on mac-1, and the before-and-after measure on
    mini-2;
  - `moxi repo rules` and its Commit-Check trailer (commits carry [skip ci] and no trailer);
  - the skills (commit, module-shaping);
  - writing b1-build.md in the round folder (this file stands for it).
- Installed or worked around, about 2 min in all:
  - uv's native-tls, the checker user, uv and the CA bundle copied, and tini: about 1 min;
  - the test fence refused my count plugin's per-call file writes: about 2 min, mended by
    writing once at session end.
  - No Playwright link was needed: cloud has no browser tests.
- Times (UTC, 2026-12-30): first command 04:19:14; last push 04:50 (the report commit's push).
  Test and check runs took about 22 min of the roughly 35 min wall time.
- Tokens, taken 04:49:32 UTC from
  /root/.claude/projects/-home-user/3a97c156-0fc2-5fa7-b5bc-02f940d9d856.jsonl:
  - input 108
  - cache read 5,388,949
  - cache creation 107,738
  - output 28,465
  - 57 requests

## Hand-in

state: done
left: Windows run of the changed tests: `uv run --locked python -m pytest packages/cloud/tests/test_doctor.py packages/cloud/tests/test_notesedits.py -n 4 --durations=15` on mini-2 (test_doctor.py::test_terminal_start_when_claude_auth_status_cannot_run must pass with no claude on PATH)
left: Windows whole cloud suite before and after, for the time saved: `uv run --locked python -m pytest packages/cloud -n 4 --durations=15` on mini-2, at 3508609 and at the tip
left: macOS run of the changed tests: `uv run --locked python -m pytest packages/cloud/tests/test_doctor.py packages/cloud/tests/test_notesedits.py -n 2` on mac-1
owed: `moxi rounds fix back moxi cloud-tests-end-at-900-s-bound-on-github-windows --reason "loop tests already run on a held clock; their cost is the watcher's own git calls per pass, outside the fix's test files"`
owed: the lead queues the check and the finish (`moxi rounds check moxi/fixes-cloud-1 B1 --wait`)

Two of three fixes are made, in 7b6fb48e1 (test_doctor.py) and 2ec02d9df
(test_notesedits.py). The 900 s fix is left out with its findings above. Changed test files
for the lead's Windows and macOS runs: packages/cloud/tests/test_doctor.py,
packages/cloud/tests/test_notesedits.py. No Firefox, WebKit or render runs are owed: cloud
has no browser or render tests.
