# B1 build: fixes-statusline-2 (cloud session)

Branch `claude/cloud-build-fxst2-b1`, base 5de951b9426803350347e05169db523fd9cf1114. No slices were already on the branch past the base (`git log 5de951b..HEAD` was empty at the start).

## Slice B1: the three small fixes

| fix | outcome | commit |
|---|---|---|
| statusline-git-bash-under-ucrt64 | **left out**: its first step is to watch Claude Code on a Windows machine whose first git is `Git\ucrt64\bin\git.exe`. That can't be done here | none |
| statusline-detect-collide-test-follows-the-real-clock | **made otherwise**: the read that wasn't held is pytest's numbered temp folder, not the clock | 1c527d429 |
| statusline-detect-kill-test-leaves-its-throwaway-folder-on-windows | **left out**: the likely cause is in `detect.py` or the core's `proc.run`, not in the test file the fix names, and only Windows can show it | none |

### statusline-git-bash-under-ucrt64: left out

The fix's text says to make no change to `shell.find()` until someone has watched Claude Code, running a status line, on a machine whose first git on PATH is `Git\ucrt64\bin\git.exe`, and seen which shell it uses. This sandbox runs Linux and has no Claude Code status-line run on Windows, so that step can't happen here. Nothing was changed in `packages/statusline/src/moxi_statusline/shell.py`. As the text asks, the fix goes back to wait:
`moxi rounds fix back moxi statusline-git-bash-under-ucrt64 --reason "needs the observation on a ucrt64-git Windows machine first"`.

### statusline-detect-collide-test-follows-the-real-clock: made otherwise (1c527d429)

**The cause.** The test forces the first two-digit values that are not among the held clock's numbers. In UTC these are 11, 12 and 13 (cost, lines and the third two-digit draw). The test then held the clock, but its throwaway folder sat under pytest's numbered temp root: `.../pytest-of-<user>/pytest-N/test_digits_inside_a_longer_t1/throwaway/<letters>`. When N is 11, 12 or 13, `pytest-N` contains a forced value as a whole token. `Plan.clash()` then finds it in the folder paths and draws again, so the queued draws no longer match `draw.number_calls`. N goes up by one with each pytest run, so three runs in a row fail (N = 11, 12, 13) and every run after that passes. That matches the report of three failures followed by six passes. The clock was held all along: `detect(now=...)`, `plan` and `clock_numbers` read only the held time, and the line script reads no clock.

**The old failure, shown.** At the base, with a fixed basetemp under the scratch folder:
- `--basetemp=/home/checker/scratch/bt12/pytest-12` → **FAILED**: `Left contains 7 more items, first extra item: (11, 49, 33)`, at test_detect.py:209.
- `--basetemp=.../bt14/pytest-14` → passed.

With the fix, pytest-11, -12, -13 and -14 all pass.

**The fix** (packages/statusline/tests/test_detect.py only). The test changes into the throwaway folder (`monkeypatch.chdir`) and calls `detect.detect(..., tmp=".")`, so the root is `./<letters>` and holds no digit. `test_a_collision_every_time_detects_nothing` already does the same. There is no retry and no sleep. This is "made otherwise" because the fix's text expected a clock read to hold. The read that wasn't held is the temp folder's run number.

**Tests.**
- statusline suite, `-n 2`: 347 passed, 4 skipped.
- statusline browser tests, `-m browser` in Chromium, `-n 2`: 12 passed.
- test_detect.py five times under `-n 2`: 44 passed, 3 skipped each time.
- Checks: `moxi-dev check --only names packages/statusline` exit 0; ruff on test_detect.py passed; `moxi-dev check --static` exit 0 (names, ruff, refs, tags, release, pronouns, machine, times, reads, starts all pass); `moxi-dev check --only lint packages/statusline` exit 0.
- The skips need Windows (PowerShell or Git Bash) or a terminal.
- No test was red at the base apart from the shown collision.

**Changed test file for the lead's Windows and macOS runs:** packages/statusline/tests/test_detect.py.

### statusline-detect-kill-test-leaves-its-throwaway-folder-on-windows: left out

**What I found, from reading the code.**
- `detect.run` calls `proc.run(..., end_tree=True)`. On Windows, `end_tree` ends what the script left running with `_end_left` → `job.terminate()` (`TerminateJobObject`). The docstring in `proc.run` says terminating "only starts its processes' ending". Only `end_leftovers=True` then waits up to `grace_s` for the job to empty.
- So on Windows, `run` can return while the test's child is still exiting. The child's working directory is `work_dir`, which is inside the throwaway root.
- `detect.remove(root)` then calls `shutil.rmtree`, whose `onexc` handler swallows the `OSError`. The folder stays behind, and the `throwaway` fixture's teardown fails on it.
- `_gone(pid_file)` runs only after `detect` has returned, so the child is gone by the test's own check, but the folder isn't.

**Why it is left out.**
- The fix's text names only `tests/test_detect.py`. The change this cause points to is in `src/moxi_statusline/detect.py`: `end_leftovers=True`, or a wait before `remove`. That is a product behaviour change, and on POSIX `end_leftovers` also signals the run's tag.
- The cause is likely but not shown. Only a Windows run can show it, and a test of mine could not fail against the base here.
- A test-only change, such as waiting for the child before teardown, would hide a real leak: `detect` would still leave its throwaway folder in the system temp on Windows.

As the text asks:
`moxi rounds fix back moxi statusline-detect-kill-test-leaves-its-throwaway-folder-on-windows --reason "cause likely in detect.run: Windows job terminate does not wait before rmtree; needs a change in detect.py and a Windows proof"`.

**For the next round:** on Windows, run `uv run --locked python -m pytest packages/statusline/tests/test_detect.py -k what_a_line_leaves_running -n 2` repeatedly to reproduce. Then try `end_leftovers=True` in `detect.run`.

## Decisions

- **Fix 2 was made on a cause other than the one its text names** (the temp folder's number, not a clock read). Weight: low, test-only. It forecloses nothing.
- **Fix 3 was left out instead of changed in `detect.py`.** Weight: medium. It forecloses nothing; the probable cause is written above.
- **Fix 1 was left out because its first step can't happen here.** Weight: low.
- No skills were here. I read CONTRIBUTING.md. The commit follows the repo's `package: lowercase subject` form with a plain body.
- No switch was added. There is no deploy step.

## The cloud session

**The notes copy**
- It was at /home/user/moxi-notes: 742M, 35,636 files (git ls-files). I can't tell how long its clone took; it was already there.
- Files I read, all in notes/designs/fixes-statusline-2: cloud-prompt-b1.md, brief-b1-build-1.md, base-b1-1.md, small-fixes.md, lead-notes.md, round-note.md, slices-b1.txt, and the first 50 lines of queue-fxst2-b1-vb1.md (the checker's brief, not mine).
- Files I was sent to that were not there:
  - b1-build.md: earlier slices' sections, named in the brief. None existed, since no slices were on the branch.
  - the frozen design, named in the repo's lines. The round has none, and small-fixes.md is its scope.
  - The `comms:` messages the fixes name are not here either. I went on from the fixes' text.

**What this session could not do that a builder on the lead's computer does**
- the moxi rounds commands: claim, next, check, merge-target, finish, switch, fix back
- Windows runs (mini-2) and macOS runs (mac-1), and moxi remote run
- the commit step's `moxi repo rules` and its Commit-Check trailer
- the commit and module-shaping skills
- Firefox and WebKit browser runs, a render set, and a look at render pictures
- watching Claude Code's shell choice on a ucrt64-git Windows machine (fix 1)

**What I installed or worked around, with the time each cost**
- uv native-tls, the checker user, tini and the CA bundle: about 1 min.
- Chromium symlinks (1243 → the 1248 Playwright asks for): about 1 min.
- My first baseline test run ran as root, because a shell variable didn't carry over between commands. It was rerun as checker. Cost: under 1 min.
- `moxi-dev check --static` ran past the 2-minute foreground limit, and the harness moved it to the background. I waited on it before going on.

**Times (UTC)**
- First command: 19:49:18.
- First push: 19:54:41.
- Last push: the report commit, about 20:02.
- Test and check runs took about 6 minutes of roughly 13 minutes of wall time (the static check alone took 184 s).

**Tokens**, taken 20:00:04 UTC from /root/.claude/projects/-home-user/b10830f6-….jsonl, once per message id:

| figure | count |
|---|---|
| input_tokens | 58 |
| cache_read_input_tokens | 2,459,746 |
| cache_creation_input_tokens | 74,665 |
| output_tokens | 15,270 |
| requests | 31 |

## Hand-in

state: done
left: statusline-git-bash-under-ucrt64 not built; its first step needs Claude Code observed on a Windows machine whose first git is Git\ucrt64\bin\git.exe, then `moxi rounds fix back moxi statusline-git-bash-under-ucrt64 --reason "..."`
left: statusline-detect-kill-test-leaves-its-throwaway-folder-on-windows not built; likely cause in detect.run (end_tree's Windows job terminate doesn't wait before rmtree), then `moxi rounds fix back moxi statusline-detect-kill-test-leaves-its-throwaway-folder-on-windows --reason "..."`
owed: Windows run of the changed test file: `uv run --locked python -m pytest packages/statusline/tests/test_detect.py -n 2` on mini-2
owed: macOS run of the changed test file: `uv run --locked python -m pytest packages/statusline/tests/test_detect.py -n 2` on mac-1
owed: Firefox and WebKit runs of statusline's browser tests: `uv run --locked python -m pytest packages/statusline -m browser --browser firefox --browser webkit -n 2`
owed: `moxi rounds check moxi/fixes-statusline-2 B1 --wait` at the tip
owed: the commit step's `moxi repo rules` Commit-Check trailer, which isn't on 1c527d429 (made here without it)

The one built fix is in 1c527d429, and the statusline suite and browser tests are green in Chromium. The other two fixes are left out, with what was found, above.
