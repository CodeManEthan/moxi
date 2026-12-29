# Build report: moxi/fixes-turns-1, stage B1

Built in a cloud session on branch `claude/cloud-build-fxt1-b1`, from base
5de951b9426803350347e05169db523fd9cf1114. No slice was committed on the branch before
this build (`git log 5de951b..HEAD` was empty at the start).

## Slice 1 (B1): the 3 small fixes of small-fixes.md

Commits, one per fix that was made, each pushed when its tests were green:

- 98d839fe `turns: the one-call guard tests wait only for their own threads`
- c25dfc3d `turns: the Grok held-thread test waits for the list on any machine`

### The fixes, one line each

- **turns-codex-full-path-test-red-on-windows**: left out. The cause could not be
  established here (see below). No file changed.
- **turns-guard-test-teardown-joins-every-earlier-files-threads**: made otherwise. The
  fixture part is made in `packages/turns/tests/test_guards_one_call.py`, and the files
  that leave threads alive are named below. Their teardowns were not changed, because
  the cause is in product code: `AcpHost.close` never closes its `GuardRunner`. That
  is a product change the fix's text does not name, so it is left out and reported as
  a decision.
- **turns-grok-late-list-test-needs-no-real-clock**: made, in
  `packages/turns/tests/test_terminal_grok.py` only.

Changed test files, for the lead's Windows and macOS runs:
`packages/turns/tests/test_guards_one_call.py` and
`packages/turns/tests/test_terminal_grok.py`. No source file changed, so the CHANGELOG
was not touched. No file outside the named ones changed.

### Fix 1: turns-codex-full-path-test-red-on-windows (left out)

The test is green here on Linux: it ran in the whole suite, in both of the suite's
runs. Windows can't be run here. The code shows a possible cause, but nothing here
shows that it is the cause:

- The test's `bare_path` fixture sets `tempfile.tempdir` to
  `tempfile.mkdtemp(prefix="mtp")`. The pull (`codex_appserver._from_app_server`) then
  puts its socket at `<tempdir>/mtpXXXXXXXX/moxi-turns-limits-XXXXXXXX/app.sock`, which
  is 48 bytes past the account's temp root.
- On Windows a Unix socket path must stay under 108 bytes (`unix_link._SUN_PATH_BYTES`,
  `unix_link.refusal`). The fake app-server listens with `unix_link.listen` too. If the
  path is too long, the stub can't open its socket and the app-server exits;
  `wait_for_socket` then returns False, and `codex_rate_limits` logs the reason and
  gives None. That matches the symptom at line 90.
- The same pull in `test_codex_limits.py` passes on Windows. Its fixture uses
  `gettempdir()/"l"`, which is 38 bytes past the root. Its own comment says it keeps
  the socket under 108 bytes on Windows. So a temp root of 60 to 69 bytes on mini-2
  (for example a TEMP inside `~\moxi-work\<job id>\...`) would make this test red and
  leave that one green, every time.
- It is just as possible that the stub's `.exe` launcher, with only an empty folder on
  PATH, fails to start Python on Windows. The test's own record of the stub
  (`events.jsonl`) and the pull's INFO log would show which.

Per the brief, no fix is built by guess. The proof to run on mini-2 is in the Hand-in
section. If the logged reason names the socket path, the fix is one line in the test
file: the same short root as `test_codex_limits.py`.

### Fix 2: turns-guard-test-teardown-joins-every-earlier-files-threads (made otherwise)

What was built: the `checked` fixture takes `set(threading.enumerate())` before its
test, and its teardown joins only the `turns-guard*` threads that are not in that set.

Proof: the whole turns suite, `-n 2`, with a probe plugin of my own outside the repo
(loaded with `-p`; it logs the live `turns-guard*` threads after each test).

- Before (base 5de951b): the worker that ran the file had 74 `turns-guard*` threads
  alive from earlier files when the file began. Each `checked` test took 372 to 374 s,
  and each other test of the file took under 0.1 s. After 4,099 s, 25 of the file's 31
  tests had run, 11 of them `checked` tests. I stopped the run there with 6 `checked`
  tests left, which would have taken about 37 more minutes. The rest of the suite was
  done by then, except about 700 tests queued behind the file on that worker. Alone,
  the file takes 18.5 s.
- After (98d839fe and c25dfc3d in the tree): the same 74 threads were alive when the
  file began, and all 31 tests ran in 35.1 s. The whole suite took 643 s: 7873 passed,
  44 skipped.

The files that leave `turns-guard*` threads alive (net threads left after the file in
the base run; the same counts came from a run of the six ACP files alone):

- `tests/test_acp_antigravity.py`: 18
- `tests/test_acp_codex.py`: 4
- `tests/test_acp_copilot.py`: 8
- `tests/test_acp_grok.py`: 16
- `tests/test_acp_interactions.py`: 28
- `tests/test_acp_opencode.py`: 2
- `tests/test_grok_user.py`: 4 (`turns-guard-mine.guard`, `turns-guard-turns.removal`)
- `tests/test_claude_cloud_check.py`: 3 (`turns-guard-file:held.slow`). These are judges
  that sleep 30 s on purpose. They end on their own, so this is no lasting leak.

Cause of the ACP leaks (76 of the 83 threads): `AcpHost.close`
(`packages/turns/src/moxi_turns/acp/host.py`) never closes `self.guards`. The Codex,
OpenCode, Pi and Claude endpoints all close theirs. So every ACP host that judged a
call leaves its `turns-guard-records` thread and its idle lane threads alive. To check
this, I added `if self.guards is not None: self.guards.close()` to `AcpHost.close` for
one run only and then removed it (the tree is clean of it, and nothing of it was
committed). The six ACP files went from 76 leaked threads to 2. The 2 left are in
`test_acp_interactions.py`, whose tests put a `GuardRunner` of their own in place of
`host.guards` without closing the runner they replace.

Why the teardowns were left alone: ending these threads in each file's teardown would
mean closing `host.guards` after every launch in six ACP files. That works around a
missing product close and changes no product behaviour. Making the real fix means
changing product code the fix's text does not name. Per the lead's note, it is left
out and reported (decision 1). `test_grok_user.py` was not dug into further. The
fixture fix alone removes the stall: the file no longer waits on any of these threads.

Tests: `test_guards_one_call.py` 5 times under `-n 2`, 31 passed each time (38.3 s,
19.5 s, 19.4 s, 18.0 s, 18.0 s). The whole turns suite: 7873 passed, 44 skipped. ruff
and `moxi-dev check --only names` both pass.

### Fix 3: turns-grok-late-list-test-needs-no-real-clock (made)

What was built, in `test_terminal_grok.py`:

- `listing(way, monkeypatch)` gives the way's `_list` the test's wait (`WAIT_S`,
  30 s) in place of the deadline it is asked with. The list comes back on any machine.
  `check` then waits for the held thread's mark with the deadline it was given, which
  still holds the product's `LIST_WAIT_S` (1 s) and `PUT_IN_WAIT_S`. Nothing in the
  product changed. `LIST_WAIT_S` is not raised, so no case waits 30 s on the held
  thread.
- `late_list(fake)` uses the fake's existing `hold_list` and `release_list` controls.
  It releases the list `LIST_WAIT_S + 0.5` s after it is asked, which plays the slow
  machine. The test is parametrized on `listed` = `now` or `late`, so it has 12 cases
  where it had 6. Both puts (the first, at the still-reading line, and the second)
  meet the late list.

Proof: with `listing(...)` commented out (the old test) and the late fake, the 6 `late`
cases fail and the 6 `now` cases pass. The failure is
`assert 'still reading what Grok sent' in "Grok's session list didn't come in time"`,
the failure seen on windows-latest. With the fix, all 12 pass: 20.5 s. Then 5 repeats
under `-n 2`: 12 passed each time (20.2 to 20.5 s). The whole suite passed with it.
ruff and the names check both pass.

The release timer is how the test injects lateness, not a wait for a state. The test
passes however late the list comes, up to `WAIT_S`.

### The check (in this session)

- `moxi-dev check --static`: exit 0. It reads `main` as its base, and the local `main`
  was GitHub's old main, so I pointed the local-only `main` ref at 5de951b for the run
  and put it back after. Nothing was pushed to `main`.
- `moxi-dev check --only lint packages/turns`: sync pass, lint pass, exit 0.
- `moxi-dev check --only names packages/turns`: exit 0, before each commit.
- The whole turns suite (`-n 2`, after both fixes): 7873 passed, 44 skipped, 643 s.
  One `PytestUnhandledThreadExceptionWarning` (thread `moxi-acp-reader`) was among the
  4 warnings. I did not check whether it also shows at the base.
- turns' browser tests in Chromium (`-m browser -n 2`): 86 passed in 157 s.
- `moxi rounds check` is not run here (as the brief says); the queue sends it.

### What the next slice must know

There is no next slice. A follow-up for the ACP host's missing guard close is decision
1. With that close in place, the 2 threads `test_acp_interactions.py` leaves through
replaced runners would be the only ACP leak left.

## Decisions

1. **The ACP host does not close its guard runner** (weight: minor, but a product
   change; it forecloses nothing). Fix 2's text asks to end the threads earlier files
   leave alive. In 76 of the 83 cases, the threads come from `AcpHost.close` not calling
   `self.guards.close()`, which the other endpoints all do. A one-line product change
   (shown above to end them) is not in the fix's text, so it is left out. Leaving it
   out costs nothing in the tests now, because the fixture no longer waits on those
   threads. A long-lived process that opens many ACP hosts would keep each host's
   threads; a host process ends with its host, so in use this is likely small. It
   fits a small fix of its own.
2. **Fix 1 left out**: its cause can't be established without Windows. The possible
   cause and its proof are above. It goes back to wait:
   `moxi rounds fix back moxi turns-codex-full-path-test-red-on-windows --reason "cause not established off Windows: socket path length under mini-2's TEMP suspected; proof command in the B1 report"`.
3. **Fix 3 adds a `late` case to each of the six** (weight: minor; it forecloses
   nothing). The fix's text asks for a fake that answers the list late, to show the
   old test fails. I kept it as a permanent parametrization so the slow-machine case
   stays covered. It costs about 1.5 s per `late` case, about 10 s per run of the file.

No switch was added. There is no deploy step.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the moxi checkout. 740M, 35,497
  files (tracked and on disk alike). How long its clone took can't be told from here:
  it was there at the first command.
- Files of it I read: `notes/designs/fixes-turns-1/cloud-prompt-b1.md`,
  `brief-b1-build-1.md`, `base-b1-1.md`, `small-fixes.md`, `lead-notes.md`,
  `slices-b1.txt`, `round-note.md`. Not read: `queue-fxt1-b1-vb1.md` (the verify brief,
  not this build's).
- Named but not in the copy (I could go on without each):
  - `b1-build.md`, the brief's report. It did not exist yet; this file stands for it.
  - "the frozen design" and its builds section, named by the brief's repo lines. A fix
    round has no design file in the folder; small-fixes.md was the scope.
  - The comms messages each fix cites under `see:` (comms:4611686018427465486,
    …469109, …471119) and the windows-latest run 52549648635. I went on from the
    fixes' text.
  - The commit and module-shaping skills. I used CONTRIBUTING.md and the repo's
    `git log` style instead.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands: claim, next, check, merge-target, finish, switch, fix back;
  - Windows (mini-2) and macOS (mac-1) runs, and `moxi remote run`;
  - the commit skill's `moxi repo rules` step and its Commit-Check trailer (commits
    carry `[skip ci]` instead);
  - the commit and module-shaping skills;
  - Firefox and WebKit runs, and a render set.
- What I had to install or work around, with the time each cost:
  - uv `native-tls` in `/etc/uv/uv.toml`, the `checker` user, uv and the CA bundle
    copied, safe.directory, and tini from apt: about 1 minute.
  - The venv sync: 4 s.
  - Chromium: Playwright wants revision 1248; I linked the preinstalled 1243
    (`chromium-1248`, `chromium_headless_shell-1248`, `ffmpeg-1011`) under
    the test user's `~/.cache/ms-playwright`. About 1 minute.
  - `--static` reads `main`, and the local `main` was old: I moved the local-only ref
    to the base for that run and back after. About 1 minute.
  - The base run's stall made the "before" proof cost about 77 minutes of wall time,
    until I stopped it by its own pid. Nothing of mine still runs.
- Times (UTC): first command 17:44:25; last push at about 19:40 (the commit of this
  report). Test and check runs took about 105 of the about 115 minutes. The base
  whole-suite run alone took 77 minutes.
- My own token count, from `/root/.claude/projects/-home-user/2385a34a-3d5b-55e5-810b-c5698c243a22.jsonl`,
  taken at 19:37 UTC, summed once per message id: input_tokens 251,
  cache_read_input_tokens 16,640,652, cache_creation_input_tokens 144,419,
  output_tokens 46,323, requests 132.

## Hand-in

state: done
left: fix 1's cause on mini-2 (Windows): `python -c "import tempfile; print(tempfile.gettempdir(), len(tempfile.gettempdir()))"`, then `uv run --locked python -m pytest packages/turns/tests/test_codex_program.py::test_with_a_full_path_set_the_host_and_the_pull_run_it -o log_cli=true --log-cli-level=INFO`. The `no Codex rate limits from an app-server of its own:` line names the reason; then fix or put back with `moxi rounds fix back moxi turns-codex-full-path-test-red-on-windows --reason TEXT`.
left: the ACP host's missing `self.guards.close()` in `AcpHost.close` (decision 1), for a fix of its own.
owed: Windows (mini-2) and macOS (mac-1) runs of the changed test files: `uv run --locked python -m pytest packages/turns/tests/test_guards_one_call.py packages/turns/tests/test_terminal_grok.py -n 2`
owed: on Windows and macOS, the changed timed test five times under -n 2: `uv run --locked python -m pytest "packages/turns/tests/test_terminal_grok.py::test_a_copy_the_host_has_not_read_yet_refuses_the_text" -n 2` (5 runs)
owed: turns' browser tests in Firefox and WebKit: `uv run --locked python -m pytest packages/turns/tests -m browser -n 2 --browser firefox` and the same with `--browser webkit`
owed: the render set, if the lead's line wants one (no page file changed in this build): not run here
owed: `moxi rounds check moxi/fixes-turns-1 B1 --wait` on the tip, by the lead or the queue

The build is in: fixes 2 and 3 are committed and pushed, and fix 1 is left out with
its findings. The lead queues the finish.
