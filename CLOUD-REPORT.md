# B1 build: the test of a hanging Codex waits for the end of what it started

Stage B1, one slice, package turns. Base d03aff27304395d995a51aeb8f04875740880af3, branch
claude/cloud-build-cht-b1. This build ran in a cloud sandbox (Linux, 4 cores, as root
with tests run as a non-root user), not on the lead's computer: see "The cloud session".

No slice was committed on the branch before this build (`git log d03aff2..HEAD` was empty).

## S1: the test waits, with a bound, and the docstring says when the processes are gone

Commit: e8e1f4b80 `turns tests: the hanging Codex test waits for what it started to end`.

### What was built

- `packages/turns/tests/test_codex_host_entry.py`,
  `test_a_codex_that_hangs_is_ended_at_the_time_limit`: the one look
  `assert _running(records) == []` is replaced by
  `wait_for(lambda: not _running(records), timeout=PROC_WAIT_S, what=...)`, from
  `moxi_dev.testing`, as test_doctor.py of turns does. The `what` is a callable, read
  only at the bound, so the failure names the pids still running:
  `timed out after 20s waiting for the recorded processes to end: [<pid>] run`.
  `took` is measured before the wait, as before, and `assert took < 2.0 + PROC_WAIT_S`
  now stands before the wait, so the wait adds nothing to it; the read's bound is
  unchanged. The test's docstring says that on Windows the job's processes end a
  moment after the read returns. `wait_for` was added to the file's existing import
  from `moxi_dev.testing`.
- `packages/turns/src/moxi_turns/codex_host.py`, docstring of `_version_output`: "so
  nothing it started outlives the read, at the time limit too. Elsewhere ...
  `moxi.proc.run` ends what it started the same way" now reads "... closed once the
  read ends, at the time limit too: Windows then ends what it started, which may run a
  moment past the read's return. Elsewhere, where a test stands Windows in,
  `moxi.proc.run` ends what it started before it returns." No code changed.

What is true on each path, read from the code at the base:

- Windows (`_IN_JOB`): the stub is started by `moxi.proc.tie`, whose lifeline is a
  kill-on-close `moxi._win.Job`. `Job.close()` only closes the handles; Windows then
  begins to end the job's processes. On a time-out the read then waits up to
  `KILL_GRACE` for its direct child (`child.communicate`), not for the child's own
  descendants; on a normal end it waits for nothing more. So what it started may run a
  moment past the return. (`Job.end`, which does wait, is what `run` uses; the read
  does not call it, and the scope rules out changing that.)
- Elsewhere (`moxi.proc.run(..., end_leftovers=True)`): on POSIX `_end_run` sends the
  first signal to every member of the run's process group and every process carrying
  the run's tag, waits the grace, SIGKILLs what is left and waits up to five seconds
  more (`moxi._watch.end`), and `run` returns once none is left. So "before it
  returns" is what the code does.

Other sentences of turns' docs: README.md's Codex host lines say only "read within 5
seconds and once for each program file"; codex_appserver.py's and codex_window.py's
module docstrings speak of the app-server's and window's jobs ending with the host, not
of the version read. None says the read's processes are gone at its return; none
changed.

### Older assertions that changed

- `assert _running(records) == []` (one look at once) became the bounded wait above.
  No other assertion changed; `assert took < 2.0 + PROC_WAIT_S` only moved above the
  wait, with the same bound.

### Tests and checks (all on this cloud Linux sandbox, Python 3.12)

- `tests/test_codex_host_entry.py` whole, `-n 2`, at the tree that became the tip:
  143 passed in 22.21 s.
- The changed test ten times in a row, each a run of its own with `-n 2`: 10 passed,
  10 runs, 2.72 to 3.63 s each. (This covers the five repeats the repo's lines ask of a
  test that waits on a process.)
- Red at the bound, shown once: a temporary edit of `tests/fake_codex.py` (reverted
  with `git checkout`, not committed) started the stub's child with
  `start_new_session=True` and without `MOXI_RUN_TAG` in its environment, so neither
  the run's process group nor its tag reached it and `moxi.proc.run` left it alive.
  The changed test then failed after 20 s:
  `AssertionError: timed out after 20s waiting for the recorded processes to end: [10816] run`
  (1 failed in 22.36 s). The test's `finally: end_recorded(records)` ended it; `ps -p
  10816` found nothing after. Not kept as a test: keeping it costs a 20 s red-path test
  and a stub variable, which the scope says to keep only if it costs nothing.
- `moxi-dev check --only names packages/turns`: pass. `ruff check` on both touched
  files: all checks passed. `moxi-dev check --only lint packages/turns`: lint pass,
  deptry no issues. `moxi-dev check --static`: exit 0 (tags, refs, names, ruff,
  release, pronouns, machine, times, reads, starts pass), 220.7 s.
- turns' whole suite was not run: the lead's note says it is not needed for this
  change. No page file changed, so no browser or render test is due.
- Nothing was red at the base in what ran; the base was not run on its own, as nothing
  at the tip was red.

### What a next slice must know

There is none. The test now depends on `PROC_WAIT_S` for its wait as well as for the
read's bound.

## Decisions the scope left open

- The wait's bound is `PROC_WAIT_S` (20 s), not "a few seconds": the lead's note names
  `wait_for` and `PROC_WAIT_S`, and `moxi_dev.testing` says a positive wait on a
  process passes `timeout=PROC_WAIT_S`. A passing wait returns at once; only the red
  path costs the 20 s. Weight: light. Forecloses nothing; a tighter bound is one
  argument.
- No CHANGELOG line: CONTRIBUTING.md asks one for a change to a package, and the
  change is a test and a private function's docstring, with no change in behaviour;
  the branch's recent test-only commits in turns and moxi add none either. Weight:
  light. Forecloses nothing.
- The red-at-bound showing is not kept as a test (above). Weight: light.
- `assert took < ...` moved above the wait, rather than staying below it, so it reads
  as the measure of the read alone. Same bound. Weight: none.

No switch, no deploy step.

## The cloud session

- The notes copy: at /home/user/moxi-notes, beside the moxi checkout; 844M, 40,091
  files (git ls-files and find agree). Its clone was made before the session started,
  so how long it took can't be told. Files read, all in
  notes/designs/codex-hang-test-waits-for-the-end: cloud-prompt-b1.md,
  brief-b1-build-1.md, base-b1-1.md, note-b1.md, scope.md, slices-b1.txt,
  round-note.md, lead-notes.md (holds no lead calls beyond a header). Not read:
  queue-cht-b1-vb1.md (the checker's queue brief, not the builder's). Files I was sent
  to that were missing: none. There were no earlier build reports (b1-build.md did not
  exist) to read.
- Not done here that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
  - mini-2 (Windows) and mac-1 (macOS) runs, and `moxi remote run`: no such machines;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: committed in the
    repo's style with `[skip ci]` instead;
  - the commit and module-shaping skills: none here; CONTRIBUTING.md read for the
    CHANGELOG rule and the naming checks run in their place;
  - Firefox, WebKit and render runs: none due, as no page changed.
- Installed or worked around: uv's native-tls setting, a `checker` user, uv and the CA
  bundle copied for it, a safe.directory entry, tini from apt: about 1 minute in all.
  Playwright's Chromium was not needed (no browser tests due).
- Times (UTC, 2027-01-01): first command 03:34:57; the slice pushed 03:41:25; this
  report's push follows at about 03:47. Test and check runs: about 6 minutes of the
  about 12 minutes of wall time (file 27 s, ten repeats 34 s, red showing 26 s, names
  and lint about 1 minute, static 3 min 43 s).
- Token count, taken 03:45:17 UTC from
  /root/.claude/projects/-home-user/3a0c06e2-8c29-516b-a183-e710bc6a23e3.jsonl, summed
  once per message id over 30 requests: input_tokens 56, cache_read_input_tokens
  2,050,624, cache_creation_input_tokens 66,709, output_tokens 9,911.

## Hand-in

state: done
left: none
owed:
- macOS, the file once: `uv run --locked python -m pytest packages/turns/tests/test_codex_host_entry.py -n 2` (bound by `timeout -s INT -k 30 600`)
- Windows, the file once: `uv run --locked python -m pytest packages/turns/tests/test_codex_host_entry.py -n 2`
- Windows, the changed test ten times in a row: `1..10 | ForEach-Object { uv run --locked python -m pytest "packages/turns/tests/test_codex_host_entry.py::test_a_codex_that_hangs_is_ended_at_the_time_limit" -n 2 }`
- the queue's scoped check of the tip: `moxi rounds check moxi/codex-hang-test-waits-for-the-end B1 --wait`

S1 is built in e8e1f4b80 on claude/cloud-build-cht-b1. The test is green on Linux here,
ten times in a row, and red at its bound with the pid named when a process is left
alive on purpose. The lead queues the check and the finish.
