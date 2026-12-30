# Build report: the connector's three small fixes (stage B1), cloud session

This is the report the brief asks for in the round folder as b1-build.md. It is written
here because the build ran in a cloud sandbox. Branch `claude/cloud-build-fxcn1-b1`, base
d9466695ac5c05be58dd5199259a2047b6556480. No slice was on the branch before this build.

## Slice 1 (B1): every fix of small-fixes.md

Commits, one per fix, in the order small-fixes.md gives them. Each was pushed once its
tests passed:

| fix | commit | outcome |
|---|---|---|
| join-read-tools-temp-path-redacted-on-far-machines | 5efedbe7f | made |
| connector-check-names-the-command-that-starts-a-stopped-door | 1ad6fa4c7 | made (one file beyond those named, see below) |
| connector-walk-stat-test-reads-the-run-folders-own-name | 9a2bee155 | made |

### join-read-tools-temp-path-redacted-on-far-machines: made

- **Cause, shown here.** The model's turn in `world` named `{home}/work/proj-a/docs/deploy-log.md`
  and read `{home}/work/proj-a/src/widget.py`, and `{home}` is the fence's home inside the
  run's temp folder. secrets' broad rule `high-entropy-slash-run` matches a run of
  `[A-Za-z0-9+/]{40,}` that starts after whitespace or a quote and holds an upper-case
  letter, a lower-case letter and a digit. A macOS temp root such as
  `/private/var/folders/x7/<random>/T/pytest` is such a run. `chat_redact` runs the cut
  as its `between`, but the redaction had already turned the path's start into
  `[REDACTED:high-entropy-slash-run]`. That leaves no root for `cut_local` to find, so
  the snippet read `Logged to [REDACTED:high-entropy-slash-run]_each_read_tool_answers_th0deploy-log.md`.
- **How I reproduced it.** I ran with `--basetemp` set to a fresh `mktemp -d /tmp/mxXXXXXX`
  folder plus `folders/x7/q3kz9w1n5b2m8r4t6y0vh8j0000gn/T/b`. Result: 1 failed and 5 passed,
  as on mac-1 and mini-2. On that fix alone the `Read(widget.py)` assertion failed next,
  for the same reason, so both planted paths had to move.
- **Fix.** The test now names both files under a made-up home, `NAMED_HOME = "/home/you"`.
  `/home/` is one of the cut's `SYSTEM_ROOTS` on every system. The test also asserts that
  `NAMED_HOME` never comes back. The session's cwd stays under the real test home.
- **Tests.** The file gives 6 passed under the random-looking basetemp and 6 passed under
  the usual one.
- **Not reproduced: Windows.** I could not establish the Windows cause here. The fix makes
  the planted paths independent of the run's home on every OS, which should cover it, but
  only a run on mini-2 can show that.
- **Found, not fixed (product).** When a home folder itself looks random, the redaction
  takes the path's start, the cut no longer finds the root, and the path's tail leaks
  (`..._each_read_tool_answers_th0deploy-log.md`, in this case with the separators lost).
  A real user's home on macOS is `/Users/<name>` and wouldn't trigger this. A temp-folder
  path would. That is sessions' and secrets' code (`pathcut.py`, `chat.py`), outside this
  fix's files, so I left it for the lead to decide whether it gets a fix of its own.

### connector-check-names-the-command-that-starts-a-stopped-door: made

- **What was already true at the base.** At d946669 the refusals no longer said
  `moxi install connector`: b02313ee8 had set `checks.RESTART = "moxi connector enable"`.
  The doctor's process row, in the work after doctor-words, already gave each silence its
  own fix through `checks.SILENCES`. But `check` (when the process doesn't answer, and
  when it stops answering during the check) and `code`/`key` (when they can't reach the
  process) printed `checks.RESTART` for every silence. The doctor said something
  different for `late`, `odd` and `broken`, and the cold-row special case was written
  twice, once in `checks.health` and once in `doctor.build`.
- **Fix.** `checks.silence_row(name, detail, kind)` is now the one place that makes the
  fail row for a silence: `RESTART` as the fix of `cold`, and the kind's own words and
  command for the rest. `checks.silence_fix(kind)` gives that row's `fix`. `health`, the
  doctor's process row and the three refusals all use them. The fix strings for `check`,
  `code` and `key` are now exactly the doctor row's `fix` text:
  - `cold`: `moxi connector enable`
  - `late` and `broken`: words, then `Run: moxi doctor connector`
  - `odd`: words alone
- **Files beyond the two the fix names, each with its reason:**
  - `doctor.py`: its process row had its own copy of the cold case. It now calls
    `checks.silence_row`, so the rule isn't written twice, as the fix's text requires.
  - `CHANGELOG.md`: one Unreleased line for the change the user can see.
  - `tests/test_cli.py`, `tests/test_cli_mint.py`: the new tests.
- **Tests.** New tests compare each refusal's fix with the doctor's fix for the same
  silence:
  - `test_check_with_a_silent_socket_gives_the_doctors_fix_for_that_silence` (4 kinds)
  - `test_check_whose_socket_falls_silent_midway_gives_the_doctors_fix` (4 kinds)
  - `test_a_mint_the_process_cant_answer_gives_the_doctors_fix` (code and key × 4 kinds)

  With the source change taken out (only the two helpers shimmed in, to compute the
  expected values), 12 fail: late, odd and broken for each of the three paths. The full
  version passes. `test_cli`, `test_cli_mint`, `test_doctor`, `test_enable` and
  `test_control` give 182 passed at -n 2.
- **Commit message.** A builder after this one should know that 5efedbe7f's commit message
  has no blank line after its subject, so git reads the whole paragraph as its subject. I
  could not amend it after the push.

### connector-walk-stat-test-reads-the-run-folders-own-name: made

- **Cause, shown here.** The walk stats the root and each of its ancestors up to `/`
  (I saw it in the list of stats), so a temp folder above the root whose name ends in
  d0…d4 matched the old `endswith` test.
- **Fix.** The test collects the paths given to `os.stat`, normalises each one
  (`normcase(normpath(fspath))`), and asserts that none of them is the whole path of one
  of the five folders it made. It is parametrised to run under no extra folder, under
  `r2493eed0`, and under `r2493eed0/d0`.
- **Tests.** With the old assertion, `[r2493eed0]` and `[r2493eed0/d0]` fail on Linux. The
  new form passes all three, and the whole file gives 50 passed.

### Tests and checks for the slice

- **Whole connector suite**, in one detached run (so tests that need a terminal ran too),
  -n 2: 1297 passed in 34 s.
- **Browser tests** (`-m browser`, Chromium): 1 passed.
- `uv run --locked moxi-dev check --static`: exit 0. It reported `packages: none`, since
  it counts from `main`, which is old here; every step it ran passed (tags, refs, names,
  ruff, release, pronouns, machine, times, reads).
- `uv run --locked moxi-dev check --only lint packages/connector`: exit 0 (import
  contracts 2 kept, deptry clean).
- `--only names`, `refs`, `pronouns` and `machine` on `packages/connector`: each 0. ruff
  on the touched files: clean.
- No red test, so I needed no comparison with the base.
- No test I added waits on time, a process or a socket, so the five repeats aren't owed.

### What the next slice must know

There is no next slice.

## Decisions the design left open

1. **Join test: where the planted paths live** (light; forecloses nothing). Both planted
   paths moved under a made-up `/home/you` rather than staying under the run's home.
   This test no longer shows the cut taking the root named by the environment's `HOME`;
   pathcut's own tests in sessions cover that. The planted path still shows a full path
   under a home cut to its last segment, through the door, on every OS.
2. **Fix 2: what the refusal says, not only its fix** (light; forecloses nothing). The
   refusals keep their reason sentences ("the connector's process doesn't answer: …") and
   take the doctor's fix only. The fix's text is about the fix the refusals name. Taking
   the doctor's `problem` sentence too would be a further change.
3. **Fix 2: `doctor.py` touched** (light; needed for "one place"). See its section.
4. **Product finding, left out**: the random-looking-home leak described under fix 1. It
   is for the lead, in sessions and secrets.

No switch was added. There is no deploy step.

## The cloud session

- **The notes copy.** It was at `/home/user/moxi-notes`, beside the checkout: 764M,
  36,819 files. Its clone was there before my first command, so I can't tell how long it
  took.
  - Files I read: `cloud-prompt-b1.md`, `brief-b1-build-1.md`, `base-b1-1.md`,
    `small-fixes.md`, `slices-b1.txt`, `lead-notes.md`, `round-note.md`, and the start of
    `queue-fxcn1-b1-vb1.md` (the checker's brief; I read no further).
  - Files I was sent to that were not there: none. The comms messages the fixes point
    to (`comms:4611686018427469885`, `comms:4611686018427471226`) are not in the copy. I
    worked from the fixes' text.
- **What this session could not do that the lead's builder does:**
  - The rounds commands (claim, next, check, merge-target, finish, switch, and
    `fix back` for any fix left out; none was left out).
  - The Windows and macOS runs on mini-2 and mac-1.
  - The commit step with `moxi repo rules`, and its Commit-Check trailer. I committed in
    the repo's style with `[skip ci]` instead.
  - The commit and module-shaping skills. I read CONTRIBUTING.md instead; no new public
    surface beyond the two `checks` helpers, which are added to `__all__` in sorted
    order.
  - Firefox and WebKit runs, the render set, and looking at a rendered picture.
- **What I had to install or work around, each with its time:**
  - uv `native-tls`, the `checker` user, copying uv and the CA bundle, chown: about 1 min.
  - tini through apt, in the background: about 1 min.
  - Chromium: Playwright asks for revision 1248 and 1243 is preinstalled, so I symlinked
    1243 as 1248 under `/home/checker/.cache/ms-playwright`: about 1 min.
  - The moxi-dev test temp root ignores `TMPDIR` on Linux (it uses `/var/tmp`), so the
    macOS-shaped temp path needed a `--basetemp` under a fresh `mktemp -d /tmp/mxXXXXXX`:
    about 3 min.
- **Times (UTC).** First command 11:41:39. Last push: the time of the commit of this
  report, about 12:08. Test and check runs took about 9 of the roughly 27 minutes.
- **Tokens**, taken 12:05:23 from `/root/.claude/projects/-home-user/301d4dc1-….jsonl`,
  each assistant message id counted once:
  - input_tokens: 157
  - cache_read_input_tokens: 8,567,571
  - cache_creation_input_tokens: 125,733
  - output_tokens: 39,923
  - requests: 83

## Hand-in

state: done
left: Windows proof that the join-read-tools fix holds: on mini-2, `uv run --locked python -m pytest packages/connector/tests/test_join_read_tools.py -p no:cacheprovider` under a far run's temp folder (moxi remote run)
left: macOS proof of the same: on mac-1, `uv run --locked python -m pytest packages/connector/tests/test_join_read_tools.py -p no:cacheprovider` under a far run's temp folder (moxi remote run)
left: Windows and macOS runs of the other changed test files: `uv run --locked python -m pytest packages/connector/tests/test_cli.py packages/connector/tests/test_cli_mint.py packages/connector/tests/test_filekit.py packages/connector/tests/test_doctor.py -p no:cacheprovider -n 2` on mini-2 and on mac-1
owed: Firefox and WebKit runs of the connector's browser tests: `uv run --locked python -m pytest packages/connector/tests -m browser -n 2` with each engine, on the lead's computer
owed: the scoped cloud check, `moxi rounds check moxi/fixes-connector-1 B1 --wait`, from the lead or the queue
owed: none of the fixes was left out, so no `moxi rounds fix back` is due

All three fixes are made, each in its own commit, with its tests. The changed test files
for the lead's Windows and macOS runs are `test_join_read_tools.py`, `test_cli.py`,
`test_cli_mint.py` and `test_filekit.py`. `test_doctor.py` is unchanged but reads the
changed `doctor` and `checks`. I did not run the finish; the lead queues it. One product
finding, described under fix 1, is the lead's to place: a home folder that looks random
lets a path's tail leak past the cut.
