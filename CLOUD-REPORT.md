# Fix pass (rap-b4-f1)

The fix pass of stage B4 of moxi/relaunch-and-previous, made in one cloud session on branch
`claude/cloud-build-rap-b4-f1`. It started from the first builder's tip,
4bcc15758e669997f1118db0474c62a67e7f8ec1 (the same files as 2d8427b0d7 on the lead's
machine). It covers findings L1 to L5 of verify-b4-rap-b4-vb1.md, as the lead's note decides
them. This section goes after the first builder's b4-build.md sections.

- **Merge:** none. The lead's note says this pass takes no merge of main, and main was not
  fetched.
- **Fix commit:** e1390a7cbadfc0aa7fb37912d30d6bbbeb55f3bd (turns: /previous counts as no
  turn, draws no control codes and asks again). It is one commit for all five findings,
  since they sit in the same plugin's files and the runner's.
- **New tip:** the commit of this report, which comes after e1390a7cb.

## Findings

- **L1 (major), with M3: fixed.** `previous` is added to the runner's `ownCommand`
  (`moxi-turns/hooks/register.ts`). It is a new `PREVIOUS` constant next to `RELAUNCH`, and the
  runner moves from 0.3.23 to 0.3.24: `MOD_VERSION`, `plugin.json`, `RUNNER_VERSION_OF_LEG` in
  `test_claude_plugins.py`, and the four `mod_version` expectations in `runner.test.ts`. The
  runner has no other change. New test in `runner.test.ts`: `/relaunch > /previous and
  /previous earlier open no turn and leave a standing request`. A `/relaunch` request is
  standing; then `/previous` and `/previous earlier` pass through both `prompt.submit` and
  `classic.UserPromptSubmit`. The test checks that neither makes an `/ask/context` (so no
  turn window opens and no `submitted_at` reaches the endpoint, which is what would end the
  request) and that no report is added. An ordinary line after them still asks with `opens:
  true` and a `submitted_at`. The test fails without the fix (1 fail of 472).
  - Decision, minor: the name counts as turns' own command without any condition. The runner
    can't tell whether the `/previous` plugin registered the command (that depends on
    sessions being installed, which the runner's hello does not carry). So a `/previous`
    that the person defined themselves, as a skill, with turns installed, would also open no
    turn window. I left it like this because the note says "the rule holds even if…". If the
    lead wants a condition, it would need the hello to carry whether sessions is installed,
    which changes more of the runner than the note allows.
- **L2 (minor): fixed.** In `moxi-turns-previous/hooks/register.tsx`, `plain()` drops control
  characters from the reader's stdout and stderr before `page()` splits them. An escape
  sequence goes whole, not just its ESC: CSI (ESC [ and the one-byte CSI); OSC, DCS, SOS, PM
  and APC up to their terminator or the end of the line; and ESC with its intermediate and
  final bytes. Every other C0 or C1 character and DEL is dropped. Tab and line break stay,
  and CRLF becomes LF. New tests in `previous.test.ts`:
  - `the panel > a session's own control codes are dropped, escape sequences whole, and a
    very long line is one row`: colour, cursor moves, save and restore, a charset switch, an
    OSC title, an OSC 8 link, BEL, BS, a bare CR, the C1 CSI, a kept tab, and one line of
    60,002 characters drawn whole as one row. The reader's stderr has a colour code too.
  - `a read as the panel takes it > control characters go, an escape sequence whole; tab and
    line break stay`: an unfinished CSI at the end, an OSC with no terminator stopping at the
    line's end, and a DCS.

  Both tests fail without the fix.
- **L3 (minor): fixed.** In `claude_setup.claude_has_panes`, `claude --version` now runs
  through `moxi.proc.run(..., timeout_s=PANES_WAIT_S, end_leftovers=True)`, the same way the
  Windows plugin list does, in place of `subprocess.run`. When the time limit passes, it ends
  the program and everything it started: the job on Windows, the process group on POSIX. So
  no child left holding the pipes can make the wait go past the limit. After the limit, the
  version counts as unknown and the launch loads the runner and the gate. The version is
  still read at every launch, as the note says. New test in `test_claude_setup.py`:
  `test_the_version_read_keeps_its_bound_when_a_child_holds_the_output`, run two ways
  (`its-child-holds-the-output`, `claude-hangs`). The stand-in `claude` prints `2.1.358`,
  then leaves a child holding stdout (and in `claude-hangs` it also sleeps). The time limit
  is set to 2 s. The test checks that `claude_plugin_dirs` gives the two folders within 12 s
  and that the child is gone. It runs on all systems, using the stand-ins the reach test
  already uses on Windows.
  - Without the fix, both cases fail here on Linux because the child is left running.
    Python's `run` on POSIX only waits on the child it killed. The Windows hang the finding
    names (an unbounded `communicate()`) can't be seen here.
  - Five repeats at -n 2: 2 passed each time (2.54 s).
- **L4 (minor): fixed.** If `/ask/previous` gets no answer within `ASK_MS` (1 s), `learn()`
  logs it and asks once more `ASK_AGAIN_MS` (10 s) later, re-reading the runner's mark for its
  path. If the second ask also gets no answer, it logs that and stops: there is no loop. An
  answer that is not ok, such as an older endpoint's 400, now counts as an answer (`ask`
  returns null) and is not asked again. New tests (with a `stalls` count in `tests/world.ts`):
  - `where /previous is registered > an endpoint that misses the bound at the start is asked
    once more, later in the session`
  - `… > one that misses it twice is not asked a third time in that session`
  - `… > an older endpoint's 400 is an answer: it is not asked again`

  The first two fail without the fix. The third passes at the base as well; it guards the
  new rule.
- **L5 (minor): fixed.** The memory path in `which()` now gives a one-line answer for each way
  it can fail, the same way the launcher path does:
  - a program that can't be run: `memory list could not be run: …`;
  - a refusal: memory's first line on stderr, else `Moxi's memory refused (exit N).`;
  - an answer that can't be read: `Moxi's memory gave an answer that can't be read.`

  `NONE_KNOWN` stays only for a memory that answers with no session. New test:
  `which session it opens > a memory that refuses, can't be run or answers what can't be
  read is one line naming it`. It fails without the fix. Changed test: `without the
  launcher, memory is asked; with no session there, one line`. Its stand-in had refused
  (exit 1) and expected `NONE_KNOWN`; it now answers with no session. A memory with no
  session table refuses with exit 1 and `moxi memory list: …` on stderr (memory's
  `cli._list`), so that case now shows memory's own line.
- L6 to L8 and decisions M1, M2 and M4 to M10 stay as built, as the lead's note says.
- **Citations moved:** none. The design's citations name no line this pass moved.
- **CHANGELOG:** no new bullet. Turns' Unreleased bullet for `/previous` already covers the
  feature these fixes change, and nothing here has been released.
- **Switch:** none. Nothing added is off by default.

## Runs

All on this cloud machine (Linux, 4 cores), at -n 2, one run at a time, at e1390a7cb:

| Run | Result | Time |
|---|---|---|
| turns, whole plain suite | 8037 passed, 45 skipped, 0 failed (the base build had 8035 passed, 44 skipped) | 11:10 |
| turns, `-m browser` in Chromium | 86 passed | 2:37 |
| `test_contract.py`, `test_claude_plugins.py`, `test_claude_setup.py`, `test_additions.py`, `test_claude_life.py`, `test_doctor.py`, `-m "slow or not slow"`, Claude Code 2.1.358 on PATH | 448 passed, 11 skipped | 35 s |
| `claude plugin test` of `moxi-turns-previous` | 34 pass, 0 fail | under 1 s |
| `claude plugin test` of `moxi-turns` | 472 pass, 0 fail | 10 s |
| comms' `test_claude_launch.py` and `test_roster_snapshot.py`, with no `claude` on PATH and with 2.1.358 on it | 120 passed, 5 skipped each | 13 s each |

The plain turns suite ran with no `claude` on PATH, so it skips the plugin tests; those ran in
the two `claude plugin test` runs and the 448-test run. The `claude plugin test` runs had
`HOME`, `MOXI_HOME`, the XDG folders and `MOXI_ANCHOR_HOME` in scratch.

Without the fixes (fix code taken back, the new tests kept):

| Plugin | Result |
|---|---|
| `moxi-turns-previous` | 5 fail: L2 ×2, L4 ×2, L5 ×1 |
| `moxi-turns` | 1 fail: L1 |
| L3 test | both cases fail |

Checks:
- `moxi-dev check --only names packages/turns`: pass.
- ruff on the touched Python files: pass.
- `moxi-dev check --only lint packages/turns`: pass (contracts kept, deptry clean).
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine,
  times, reads and starts all pass).

No test was red at any point at the tip.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the checkout. It is 764M with 36,873
  files. It came with the session, so how long its clone took can't be told. I read
  `cloud-prompt-rap-b4-f1-fix.md`, `cloud-brief-rap-b4-f1-fix.md`, `verify-b4-rap-b4-vb1.md`,
  `b4-build.md` and `note-b4.md`. Files the brief names that are not in the copy: the live
  pass's report, `live-b4-rap-b4-live.md`. It is named as a job of its own and not needed
  here. The brief's comms messages are also not in the copy; I worked from the brief's text.
- **What a builder on the lead's machine does that this session could not:**
  - No `moxi rounds` command (claim, next, check, merge-target, finish, switch).
  - No run on mini-2, mac-1, mini-1 or mac1-vm, no `moxi remote run`, and no
    `vm-suite.sh` or `vm-static.sh`.
  - No `moxi repo rules` and no Commit-Check trailer. Messages follow the repo's style and
    end `[skip ci]`.
  - No skill: I read CONTRIBUTING.md in place of the commit and module-shaping skills. From
    it I kept the CHANGELOG rule (no new bullet, see above) and added the new constant in
    sorted order beside `RELAUNCH`.
  - No live Claude Code session.
- **What I installed or worked around:**
  - uv's `native-tls`, a `checker` user and tini: about 2 minutes.
  - Playwright's Chromium 1248 linked to the preinstalled 1243: under a minute.
  - A `run.sh` that starts each run with `env -i`: about 2 minutes. Root's `SSL_CERT_FILE`
    had leaked into one first check run.
  - A safety check refused one `rm -rf` of a temp folder named by command substitution; I
    removed it by its literal path instead.
- **Times (UTC):** first command 11:55:13; last push at this report's commit, about 12:27.
  Test and check runs took about 22 minutes of the wall time.
- **Tokens:** summed once per message id from this session's transcript, at 12:25 UTC:
  - input: 116
  - cache read: 7,405,047
  - cache creation: 130,773
  - output: 35,431
  - requests: 61

## Hand-in

state: done
left: none
owed: Windows (mini-2): uv run --locked python -m pytest packages/turns/tests/test_claude_setup.py -k "bound_when_a_child or panes or version" -n 2, which runs the new L3 test against the Windows job and the .cmd case the finding names; then uv run --locked python -m pytest packages/turns/tests/test_additions.py packages/turns/tests/test_claude_setup.py packages/turns/tests/test_claude_plugins.py packages/turns/tests/test_claude_life.py packages/turns/tests/test_doctor.py -m "slow or not slow" -n 2
owed: macOS (mac-1): the same two commands
owed: the whole static check and lint on the lead's machine: vm-static.sh and vm-static.sh --only lint
owed: the live pass (rap-b4-live), a job of its own: in one session, type /relaunch and then /previous and /previous earlier, and check that the endpoint's record gains no turn and Session.relaunch_ask still stands
owed: moxi rounds check moxi/relaunch-and-previous B4 --wait at the tip, then the finish by the queue

All five findings are fixed in e1390a7cb with tests that fail without the fixes, and every
run here is green. Nothing is left uncommitted in the tree but this report, which is its own
last commit. The one decision to weigh is L1's: `previous` counts as turns' own command with
no condition.
