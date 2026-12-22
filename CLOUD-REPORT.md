# Cloud report: old-code line for turns (packages/turns)

Start commit: `088fc7e45fea773276b686eaeb8b1e67dbaf3bc9` (found after the ci/ fetch;
`--unshallow` was needed only to read the earlier form at `a56d9b248`).
Branch: `claude/cloud-aonv-b4-old-code-line`. Build commit: the one before this report.

## What the start commit already had

`code.py`, `Endpoint._code`, `refresh_code`, `code` in `session` with `asked` always `[]`,
doctor's old-session rows with the restart fix, and the wake items with their loan.
Nothing of the line, its floor row, `asks` or interface 10 was there; all of that was
built here. Nothing at the start commit conflicted with this work.

## What was built, file by file

- `src/moxi_turns/old_code.py` (new): `OLD_CODE_LINE_ENV`, `SECOND_AFTER_S` (2 h), `MOST`
  (2); `harness_above(harness_pid, env, view=None)` runs the core's agent test
  (`moxi.terminal.agent`) on a `terminal.Run` at the session's harness pid, with no tool
  marks or start mark of this process and the env's `MOXI_TEST_RUN_PID`; any exception
  reads as "nothing above" (keeps the line). `read_line` returns the stamp unless unset,
  empty, or a harness is above. `Line` keeps old (final), lent, asked, and the floor's
  last presence; `owed()`, `take()`, `given()`, `back()`; its clock is injectable.
- `endpoint.py`: imports `old_code` at module load. `OLD_CODE_FLOOR_ROW = "turns.old-code"`
  beside `WAKE_FLOOR_ROW`. `AnswerLoan(wake, old_code)` (frozen dataclass). Constructor:
  only two attributes, below the untouched `self._code` line (`_old_code`, a `Line`, and
  `_old_code_loan`); its parameters are unchanged. `refresh_code` adds `asked` and `asks`
  and sends the floor map (outside the lock) when the row came or went; `_look_code`
  never raises and keeps `old`. `prompt` gains `answer_loan=False` and `passed_on=True`;
  each of its three returns ends with `_finish_old_code_prompt` (the line goes last,
  only inside `prompt_wait_s` + margin; given now, or lent with `answer_loan`).
  `after_tool` gives it with a main-loop call only (`_finish_old_code_tool`, same time
  test as wake items), on both of its paths. `detach_wake_loan` now returns an
  `AnswerLoan` (or None); new `accept_wake_loan` counts the line as given;
  `restore_wake_loan` puts back wake items and the line. `gate_floors` looks (cached,
  1/s) and adds the row at 0 while owed. `__all__` gains `AnswerLoan`,
  `OLD_CODE_FLOOR_ROW`.
- `claude_endpoint.py`: docstring's floors paragraph; `_ContextTask.loan` is an
  `AnswerLoan` (imported under `TYPE_CHECKING`, so the guards-only start still doesn't load
  the endpoint); the prompt ask passes `answer_loan=True`; a fetched answer calls
  `accept_wake_loan` (abandon, cancel and failure already called `restore_wake_loan`).
- `claude/moxi-turns/hooks/register.ts`: the two floors comments only.
- `doctor.py`: `_asking_words` adds one of the three phrases only when `code.asks is true`;
  an absent or false `asks` keeps today's words. The fix (how to restart) is unchanged.
- `__init__.py`: `OLD_CODE_LINE_ENV` in the module doc, `_WHERE` and `__all__`.
- `module.py`: the interface comment, `INTERFACES` gains 10, `MOXI_TURNS_OLD_CODE_LINE`
  in `INTERNAL_ENV` and `SESSION_ENV`.
- README.md: the held-code paragraph (`asks`, `asked`, doctor's new words) and a new
  paragraph on the line, with the per-host choices and the known tool-result edge.
- contracts/socket-protocol.md: `code` gains `asks`; `asked` described.
- CHANGELOG.md: one bullet, first under "## Unreleased". No older bullet became untrue.

### Files outside the named list (why)

- `src/moxi_turns/opencode.py` (`_submit`, `_prompted`, the `replace` import): the
  OpenCode host's prompt path can learn its answer was lost (the delivery not posted:
  refused busy/agents/draft, expired, gone), so the design's point 4 asks it to put the
  line back there. It now asks with `answer_loan=True`, detaches the loan, accepts it
  when posted and puts back only the line otherwise (its wake items behave as before).
- `src/moxi_turns/acp/host.py` (two calls): both stop paths call `prompt(reason, "stop")`
  and discard the answer, so a line taken there would be lost for good; they now pass
  `passed_on=False`.
- `src/moxi_turns/pi_endpoint.py` (`PiHarness.handle`, one line): `ep.refresh_code()` at
  each runner request, as Claude's `handle` already does, so Pi's runner learns of the
  floor row while a turn runs. Without it the row reached Pi only at the next prompt.
  This is not the `run` function the parallel build changes.
- `tests/test_opencode_host.py`: the OpenCode put-back test sits beside its fixtures.

## The harness pid each turns process walks from (point 2)

| process | `harness.pid` | what is above it |
|---|---|---|
| Claude endpoint (live and `--headless`) | `os.getppid()`: the runner is a plugin inside `claude`, so the parent is `claude` itself | the walk starts at `claude` and reads only its ancestors |
| Pi endpoint | `os.getppid()`: the extension runs inside `pi` | same, from `pi` |
| headless Claude host (`claude_host`) | `os.getpid()`, the host is the harness | its `claude` runs are children, never above |
| Codex host (`codex.py`) | `os.getpid()` | app-server is a child |
| OpenCode host | `os.getpid()` | server is a child |
| ACP host | `os.getpid()` | agent is a child |
| a headless Claude endpoint under a host (`GuardsOnly`) | no `Endpoint`, no line | n/a |

The walk (`_Walk.harness_above`) reads the run's pid itself, then goes up from its
parent, so the session's own harness is never counted. The test kit's
`MOXI_TEST_RUN_PID` is passed from the session's env so a test run stops at its pytest
process as everywhere else in the core.

Windows (read, not run): `WindowsView` reads parents from one Toolhelp snapshot and
process facts through psutil. A parent that started after its child, or a pid with no
process, ends the walk (no harness, line kept); psutil missing or refusing raises, which
`harness_above` turns into "keep". The Claude and Pi endpoints don't run on Windows (the
leg is a Unix socket), so there only the hosts walk, each from its own pid. Whether a
Windows Claude Code shows as `claude`/`claude.exe` in that tree is the core's harness
table's matter; owed to the lead on a real Windows process tree.

## Decisions (point 4 and others)

1. **Prompt paths with no loan** (minor, forecloses nothing):
   - Claude endpoint (live and headless): polled answer, loan; given on fetch, put back
     on late/abandoned/cancelled/failed.
   - Pi endpoint: one HTTP request answered whole; the shared leg server swallows a
     failed write (`claude_leg._send`), so the loss can't be seen: given when the answer
     returns in time.
   - Codex host and headless Claude host (`codex_hooks.answer_hook`): the IPC path calls
     `on_sent` before its reply goes, and the socket path has no failure callback: given
     when it returns in time.
   - OpenCode host: put back when the delivery is not posted (above).
   - ACP host `submit`: the context goes inside `session/prompt`; a later failure of that
     request doesn't say the agent never read it, so it counts as given in time.
   - ACP host stop paths: `passed_on=False`, no line.
2. **`asks`** (minor): `code.asks` is always sent, true while the process holds a line
   (set and not dropped by the walk), false otherwise; doctor reads absent as false.
   `asked` stays the list of given times, at most two.
3. **`detach_wake_loan` returns an `AnswerLoan`** instead of a list (minor): only
   `claude_endpoint` used it.
4. **Floor-row presence is tracked on the `Line`** (minor): `gate_floors` records what it
   handed out; `refresh_code` sends only when that changes.
5. **The line goes last** in a prompt answer and after the listeners' text in a tool
   result (minor).
No new restriction or lost capability was added.

## Tests added (all in packages/turns)

tests/test_claude_endpoint.py (skips itself on Windows):
- `test_the_old_code_line_rides_a_main_agent_tool_result_and_never_an_agents`: floor row
  at 0 published once old; an agent's call leaves it owed; the main call with only the
  row gets the line and no listener is asked for it; the row goes; `asked` has one time.
- `test_the_old_code_line_is_given_twice_at_most_the_second_two_hours_on`: test-set clock;
  nothing at 2 h − 1 s, row and line at 2 h, never a third (tool or prompt); `asked`
  exact.
- `test_the_old_code_line_comes_last_with_the_next_prompt[typed|delivered]`: a person's
  prompt and a delivered one, through `/ask/context`; line last, counted on fetch, row
  gone, next prompt without it.
- `test_a_lost_prompt_answer_puts_the_old_code_line_back[late|abandoned|cancelled|failed]`:
  line back, `asked` empty, row back; then given with the next prompt, once.
- `test_a_tool_result_past_the_runners_wait_leaves_the_line_owed`.
- `test_wake_items_and_the_old_code_line_go_together_each_counted[False|True]`: both in
  one wake answer, each counted; an abandoned answer puts both back, the next tool
  result carries both.
- `test_an_idle_old_session_opens_no_turn_for_the_line_and_doctor_takes_none`: doctor's
  row says "it will be asked when it next runs"; only floors lines, no submit, no turn,
  no delivery; line still owed.

tests/test_code.py:
- `test_the_old_code_line_is_a_per_launch_stamp_at_interface_10`: env in `INTERNAL_ENV`
  and `SESSION_ENV`, `modules.load("turns", interface=10)` present, `session_env` holds it.
- `test_with_no_line_stamped_nothing_is_ever_asked[None|""]`.
- `test_a_prompt_answered_with_no_loan_gives_the_line_when_it_returns_in_time` (the
  Pi/Codex/ACP choice, and `passed_on=False` for a stop reason).
- `test_a_late_no_loan_prompt_answer_leaves_the_line_owed`.
- `test_a_session_that_is_not_old_owes_no_line`.
- `test_a_harness_above_the_sessions_own_drops_the_line[claude|codex|opencode]`.
- `test_the_walk_starts_at_the_sessions_own_harness_not_at_the_turns_process`: the run
  handed to the agent test is the harness pid, not this process, with no tool marks.
- `test_a_process_tree_that_cant_be_read_drops_nothing`.
- `test_the_walk_is_asked_only_with_a_line_stamped`.
- `test_an_endpoint_looks_above_its_harness_once_as_it_starts`.
- `test_the_line_is_owed_twice_at_most_by_the_clock_given` (the `Line` alone).
- `test_doctor_words_what_became_of_an_old_sessions_line[5 cases]`: none given, one, two,
  `asks` false, and no `asks` (a process from before it).
- `test_an_endpoint_whose_turns_files_break_still_looks_and_gives_the_line`: a child
  Python runs an endpoint from a copy of the package in tmp, replaces every module file
  of the copy with one that raises, and still looks (reading turns old after the break)
  and gives the line by a tool result. The checkout is never touched.
- the existing `test_each_long_lived_process_reports_its_code` now expects `asks: false`.

tests/test_opencode_host.py:
- `test_a_delivery_left_unposted_puts_the_old_code_line_back`.

tests/test_doctor.py: the pinned interface set now holds 10.

after-tool.test.ts: `the old-code row passes the gate at 1200 tokens` and `at 50000
tokens` (listener row at 60 000 skipped, the ask names only `turns.old-code`).

The walk tests stub the public `moxi.terminal.agent`; a hand-made process view would
need the core's private `moxi.terminal._view`, which the module contract refuses.

Grep of every package's tests for a pinned list of turns' interfaces or stamps: only
packages/turns/tests/test_doctor.py pins the set (updated). usage's pinned sets are
usage's own. Nothing outside packages/turns broke.

## Runs (this sandbox, Linux, Python 3.12, as an ordinary user, umask 022)

- Whole packages/turns suite, final: **5474 passed, 14 skipped, 0 failed, 267 s**
  (`-n 4`, with `claude` on PATH so the plugin checks run). Skips: no Codex/OpenCode/
  zsh/pwsh here, Windows-only and one macOS/Linux start variant.
  An earlier full run (before two test-side fixes) had 2 failures from the contract check
  (my test imported `moxi.terminal._view`; rewritten) and one OpenCode test race (fixed,
  below).
- Browser tier (`-m browser`, Playwright via a symlink folder named for build 1248):
  **72 passed, 71 s**.
- `claude plugin test` (slow tier, `tests/test_claude_plugins.py -m 'slow or not slow'`):
  11 passed; the runner plugin's own output: **408 pass, 0 fail**, including both new
  old-code gate tests. They run here with `/opt/node22/bin` on PATH; without it they skip.
- Five times under `-n 2`, the new tests that wait on threads, sockets or a child
  process (14 tests: test_claude_endpoint old-code tests, the OpenCode put-back test, the
  broken-files test): **14/14 passed in each of the 5 runs** (3.4–17.9 s).
  An earlier 5× run showed a test race in the lost-answer and wake tests (a check that the
  line was owed could pass before the answer thread took it); they now wait for the
  restore itself. After the fix: 5/5 clean, and 10 more rounds of those tests clean.
  The OpenCode test failed once in the full suite (it read `asked` before `_submit`
  counted the line); it now waits for the count; 5/5 clean after.
- `uv run --locked moxi-dev check --static`: **exit 0** (first run found two ruff FBT001
  in my new helper, fixed by making its flags keyword-only).
- `uv run --locked moxi-dev check --only lint`: only the known deptry `_wmi` finding in
  packages/moxi-dev/tests/test_kit.py; everything else passes.

## Owed to the lead

- Windows and macOS runs of tests/test_code.py, tests/test_doctor.py and
  tests/test_claude_endpoint.py (the last skips itself on Windows), and of
  tests/test_opencode_host.py's new test.
- The walk above the harness on a real Windows process tree.
- No deploy step, setting, store migration or version change. Nothing sets
  `MOXI_TURNS_OLD_CODE_LINE` yet (the launcher's half is a later stage), so nobody meets
  a change until then.

## Merging with the parallel `--plugin-file` build

The `Endpoint.__init__` parameters and the `self._code` line are untouched; the two new
attributes sit just below it. `claude_endpoint.main`, `pi_endpoint.run`,
`code.Held.__init__` and register.ts's argv are untouched. Expect hand merges in
tests/test_code.py (imports at the top and appended tests), README.md (the held-code
paragraph) and CHANGELOG.md (both add a first bullet under Unreleased).

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 088fc7e45fea773276b686eaeb8b1e67dbaf3bc9 .`
exit **0**, no findings printed (only uv's deprecation warnings about the sandbox's
`native-tls` setting). Run over both commits and the tree; run again after this section
was added, also exit 0. My own read of `git diff 088fc7e45..HEAD`: no home path,
machine name, user name, token or key (the only "token" hits are context-token counts in
the runner's test).
