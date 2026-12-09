# Cloud report: clear-unanswered evidence (slots capture, turns command record)

## Start commit

`da392d295119456040dc0111e300152585266f15` (present after fetching the `ci/` branches).
Branch: `claude/cloud-cu-b4-clear-unanswered-evidence`. Build commit: see the final message (amended once, below).

## What was built, file by file

### packages/slots
- `src/moxi_slots/model.py`: new frozen dataclass `Capture(slot, pane_id, text=None,
  dead=False, why="")`, with a `rows` property (the text's rows, top to bottom) and
  `to_json`. Added to `__all__`.
- `src/moxi_slots/answer.py`: `capture(slot)`. It finds the run pane with the same
  `_run_pane` that `read_screen` uses, then reads through `backend.current().open_pane(...).read()`,
  the same backend read `read_screen` makes: tmux `capture-pane -p` (the `TmuxPane.read`
  call, with no `-e`), or WezTerm `get-text --pane-id` (`worker.WezTermPane.read`, with no
  `--escapes`). If the slot has no run pane it returns `Capture(n, None, why="slot n has no run pane")`.
  If the pane is gone before the read it returns no text, `dead=True` and
  `why="the run pane is gone"`. Neither case raises. An unknown slot is refused `no-slot`,
  the same way `read_screen` refuses it. `capture` sends nothing, keeps nothing and
  redacts nothing. The module docstring describes it.
- `src/moxi_slots/api.py`: exports `capture` and `Capture`, and the docstring line
  describes them.
- `src/moxi_slots/module.py`: `INTERFACES` is now `{1, 2}`. Interface 2 adds `capture`
  (see the decisions section).
- `README.md`, `CHANGELOG.md` (Unreleased): describe `capture`. The version is not bumped,
  because the repo keeps new work under `## Unreleased`.
- `tests/test_capture.py`: new tests, listed below.

**On Windows**, slots runs on WezTerm. There, `capture` reads the pane through
`wezterm cli get-text --pane-id <id>`, which gives the pane's visible viewport as plain
text, with the width taken from `wezterm cli list`. `capture` does not refuse anything on
Windows. A pane that `list` no longer shows, or a CLI call that hits `TryAgain`, counts as
"the run pane is gone". `dead` comes from the worker's child liveness, as it does for
`read_screen`.

### packages/turns
- `src/moxi_turns/commandlog.py` (new): the `CommandLog` writer.
  - `taken(request, session_id)` writes a `taken` line.
  - `settled(request, result)` writes a `settled` line with the result's wire form.
    It writes to the same file as the taken line and writes nothing for a command this
    writer never took.
  - Each write goes through `moxi.files.update`, so it is atomic and locked per file, and
    each file keeps its newest `KEEP_LINES = 500` lines.
  - Before each write, `remove_old` removes the `*.jsonl` and `*.jsonl.lock` files whose
    mtime is older than `KEEP_DAYS = 14` days.
  - A write that fails costs a warning log line and never raises.
  - The file is `commands/<session id>.jsonl` under `Layout("turns").state_dir()`. A
    session id that is not a plain file name gets `id-<sha256 prefix>.jsonl`, and a
    missing one gets `no-session.jsonl`.
- `src/moxi_turns/claude_endpoint.py`: `ClaudeHarness` gets a `command_log` parameter;
  when none is given, `attach` makes one from the endpoint's env. `command()` writes the
  taken line before the command's line goes to the runner, using the session id from
  `endpoint.ledger.session_id`. The new `on_command_settled` writes the settled line. The
  module docstring describes the record.
- `src/moxi_turns/harness.py`: a new no-op hook, `Harness.on_command_settled(request, result)`.
- `src/moxi_turns/endpoint.py`: the core's `_settle_command` calls the hook, inside a
  try/except that logs. Every way a command settles is recorded this way: the gate's
  refusal or pass, `command.done`, a compaction's Ready, the core's expiry bound, and an
  adapter failure.
- `src/moxi_turns/module.py`: a new `commands` store in `STORES`:
  `{"root": "state", "path": "commands", "kind": "dir", "private": True, "retention": "14d", "rebuildable": False, "lazy": True}`.
- `README.md`: names the file and gives its line format, with an example. `CHANGELOG.md`
  (Unreleased) records the change.
- `tests/test_commandlog.py` (new), plus 3 new tests in `tests/test_claude_endpoint.py`.

Line format (one JSON object per line):
```
{"at": <epoch s>, "line": "taken", "request": "<id>", "command": "clear|exit|compact", "stop_shells": false, "session": "<id>"}
{"at": <epoch s>, "line": "settled", ..., "result": {"kind": "ran|passed|failed|refused", ...}}
```

## Tests added and what each proves

slots `tests/test_capture.py`:
- `test_capture_on_tmux_reads_capture_pane_plain`: on tmux, `capture` makes one tmux call
  ending in `capture-pane -p -t %7` with no `-e`, and gives back the text and rows.
- `test_capture_on_tmux_keeps_a_dead_panes_last_screen`: a dead pane's last screen is
  returned with `dead=True`.
- `test_capture_on_tmux_of_a_gone_pane_says_so`: a pane tmux can't find gives no text and
  a `why`, with no exception.
- `test_capture_on_wezterm_reads_get_text_plain`: on WezTerm (fake `wezterm.cli`),
  `capture` reads `get-text --pane-id 22` without `--escapes`.
- `test_capture_on_wezterm_of_a_pane_not_listed_says_so`: a pane missing from WezTerm's
  list counts as gone.
- `test_capture_of_a_slot_with_no_run_pane_answers_plainly`: a slot with no run pane gives
  `why="slot 3 has no run pane"`, and no pane is opened.

turns `tests/test_commandlog.py`:
- A command writes a taken line, then a settled line with its result.
- Each result kind (passed, failed, refused) is kept in its wire form.
- A command that never settles leaves only its taken line.
- A settle for a command that was never taken writes nothing.
- The settled line goes to the file the taken line went to.
- Each session's file keeps its newest 500 lines, and other sessions' files are not
  affected.
- Files older than 14 days (and their locks) are removed at the next write and not
  before; fresh files and files that are not records are kept.
- A write that fails is logged and does not raise.
- File names: the session id, a digest of an unsafe id, or `no-session`.
- The store is declared, and `store_dir` sits under turns' state home.

turns `tests/test_claude_endpoint.py`, through the real leg with a stand-in runner:
- `test_the_command_record_has_a_taken_and_a_settled_line_per_command`: for a clear, the
  taken line is on disk before the gate answers; after the SessionStart the record holds a
  settled `ran` line with the new session's id.
- `test_a_command_the_runner_never_runs_leaves_only_its_taken_line`: a compaction that
  passes the gate but never gets its Ready leaves only its taken line.
- `test_a_command_refused_at_the_gate_settles_refused_in_the_record`: a draft refusal is
  recorded as `refused`/`draft`.

## Suites run (sandbox, as a non-root user, `-n 4`)

| Suite | Passed | Failed | Skipped | Wall |
|---|---|---|---|---|
| slots, whole suite | 606 | 5 | 0 | 69 s |
| turns, whole suite | 3158 | 1 | 11 | 121 s |

All the failures come from the sandbox, not from this change:
- **slots:** `test_live_slots.py::test_remove_kills_only_idle_unoccupied_unheld_slots`,
  `::test_remove_all_free_skips_and_says_why` and `::test_the_teardown_refuses_while_a_slot_is_busy`
  fail the same way on the start commit with this change stashed:
  `timed out waiting for sleep in the home pane`. These are live tmux tests that wait for
  a process in the home pane, which this container's tmux/shell does not give them.
  `test_live_launch.py::test_a_missing_slot_comes_before_a_free_higher_one` and
  `test_live_runs.py::test_a_late_hook_of_the_run_before_writes_nothing` failed only under
  the full `-n 4` load; they passed in 3 of 3 later runs with this change and in the
  baseline run. None of these tests touch `capture`.
- **turns:** `test_claude_host.py::test_a_host_ended_by_sigterm_leaves_no_endpoint_fifo_or_lock`
  is flaky on the start commit too: 1 of 6 runs failed with this change stashed, and 1 of
  3 failed with it. The test sends no command, and fails on a check of the runtime folder
  before SIGTERM.

Static steps: `moxi-dev check --only {refs,names,ruff,renames,pronouns,machine,times,lint} packages/slots packages/turns`
all came back clean. Lint ended with "packages: turns, slots | sync pass | lint pass | exit 0".
Contract tests for both packages passed.

## Five-times runs (tests that wait on a socket or a queue)

`pytest -n 2 tests/test_claude_endpoint.py tests/test_commandlog.py -k "command_record or never_runs or refused_at_the_gate_settles or commandlog"`
(14 tests) five times: 14 passed each time (1.28 s, 1.41 s, 2.24 s, 1.38 s, 1.44 s).
slots' capture tests use fakes only and do not wait.

## Scan

The first scan exited 2 with one hit: `session-link` on the build commit's message, line
19. That line was the `Claude-Session:` session URL trailer, which this session's commit
attribution adds. The repo's own provenance rule refuses that trailer, and none of the
repo's commits carry trailers. I amended the build commit to drop the `Claude-Session:`
line, kept `Co-Authored-By:`, which the scan allows, and kept `[skip ci]` as the last
line. Then I re-made the report commit and scanned again; the final message gives the
second scan's result. Note that the scan's hit exit code here was 2, not the 3 the brief
expected.

## Decisions the design left open

1. **Where the settled line is written (minor).** The design names "turns' endpoint". The
   Claude endpoint (`ClaudeHarness`) writes the taken line, but some settles happen only in
   the core endpoint: a compaction's Ready, the core's expiry bound, and an adapter
   failure. So the core's `_settle_command` calls a new no-op hook,
   `Harness.on_command_settled`, which only `ClaudeHarness` implements. Codex and OpenCode
   write nothing. This forecloses nothing: another harness can turn on the record by
   implementing the hook.
2. **When "taken" happens (minor).** The taken line is written when the Claude endpoint
   is handed the command, just before its line goes to the runner, not when the core
   first accepts it. A command that expires before the hand-off has neither line.
3. **Which file a clear's settled line goes to (minor).** It goes to the file of the
   session the clear was taken in, and the result names the new session id.
4. **Slots interface 2 (minor).** I added interface 2 to slots so the launcher's later
   use can load slots with `interface=2` and know `capture` is there. Interface 1 is
   kept, so `services`' `load("slots", interface=1)` is unaffected. If the lead prefers
   slots' earlier practice of adding to its API under interface 1, the launcher would
   check with `hasattr` instead.
5. **Line format (minor):** JSON lines with `"line": "taken"|"settled"` and the result's
   `to_wire()` form, which includes `shells: null` for a `ran`.
6. **Age bound by file mtime (minor):** a session file not written for 14 days is
   removed whole; lines inside a newer file are bounded only by the 500-line limit.

## Deploy steps

None. No settings or config. The `commands` store is lazy and is made at the first write.

## Before the local checks

- The core endpoint (`endpoint.py`) now calls `harness.on_command_settled` while it holds
  its lock. For Claude, that is one small atomic file write under `moxi.files.update`.
- Nothing in `packages/launcher` was changed.
