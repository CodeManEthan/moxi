effort: high

# Cloud report: usage and sessions guards raise when they can't check a call

- Start commit: `0631cfc8842f6bb4fbd247728bda5786cb95a020`
- Branch: `claude/cloud-cg-b3-usage-sessions-guards`
- Build commit: `31d7792d1be8243d5919f2ea8851e2d3c01188b6` (16 files, +1507 −145)
- This report is the second commit.
- The user preference names a "Moxi startup tool" (identifier `claude-app`). This session
  has no such tool, so I went ahead without it.

## What was built, file by file

### packages/usage/src/moxi_usage/ceiling.py

- I replaced the "Fail open" docstring with a **What raises** paragraph.
- New `Unchecked(Exception)`, added to `__all__`. The judge raises it when it can't check
  a call.
- `rules(env)`: a config that doesn't read is logged once (kind `config`), and its message
  is cached. Every call after that raises `Unchecked`.
- `judge`: lets `Unchecked` through. Any other error is logged once (kind `judge`) and
  raised again.
- `decide`, plain path:
  - It reads the hard marker first. An unreadable marker is held back, not raised at once.
  - It then measures. A refusal the record shows (growth at or past `hard_tokens`) still
    refuses.
  - Only then does the held-back marker fault raise.
- `decide`, scoped path: if the record read fails, an agent already latched in this
  process stays refused. Otherwise the read raises.
- `_measure`:
  - No source yet → None (not written yet).
  - No request, with the read ended at its limit → raises.
  - No request otherwise → None.
  - Input tokens unknown, or no baseline → raises.
- `_agent_source` and the new `_find_agent` walk the subagent listing the way
  `context._agent` does. They count an unreadable or unsupported listing, or an unreadable
  part, as a problem.
  - None comes back only when all of these hold: the session's record is found, the
    listing reads whole, the agent isn't on it, and the agent hasn't been seen
    (`_seen`: a baseline, folded calls or a prompt in memory, or a marker folder on disk).
  - Every other miss raises.
- `_scope_read`:
  - An `unsized` slot on the agent is set when the newest request's `call_of` is None
    (for example, input tokens not stated).
  - A matched scope with no folded calls and `unsized` set raises.
  - A scope whose `warn_at`/`stop_at` can't be worked out carries a `fault`.
  - `_scope_decide` raises that fault only after every earned refusal has been checked:
    latched, hard crossed, compacted, committed, or current ≥ hard.
- `_hard_doc`: a missing marker is None. An unreadable one, or one that is not a JSON
  object, raises.
- `_mark`: a marker that can't be written is logged (kind `marker-write`) and its verdict
  stands.
- `_fail` attaches the exception's traceback only when there is one.

### packages/usage/src/moxi_usage/stop.py

- I replaced the "Fail open" docstring with a **What raises** paragraph.
- `judge` re-raises `Unchecked`. Any other error is logged once (kind `judge`) and raised.
- `latched()`: its docstring and log line no longer say an unreadable latch "counts as no
  latch".
- `decide`:
  - An unreadable latch is held back (`_unread_latch`) while the record is read.
  - A stop the record earns refuses even if the latch can't be written (`_latch_kept`).
    The latch body is kept in memory and the failure is logged as `latch-write`.
  - Otherwise the latch fault raises.
- `_read_cause_locked` gets two new slots. Either one raises (`mark`) when no stop has
  been earned:
  - `unworked`, set when:
    - the newest request has no input tokens,
    - there is no hard limit,
    - or a commit-switch warn limit can't be worked out.
  - `unjudged`, set when a compaction can't be judged against an unworked warn limit. It
    stays set ("sticky").
- `_record_source` raises `record` when the session isn't found.
- `_settings` is unchanged: a config fault keeps the shipped words.

### packages/usage/src/moxi_usage/guards.py

- Docstring rewritten: what raises, `on_error` allow with turns' line, the ceiling's bound,
  and `SETTING_KEYS`.
- `CEILING_DEADLINE_MS = 2000` is set on the ceiling's `Guard`. The stop keeps its default
  bound (500 ms).
- `SETTING_KEYS` sits beside `GUARDS` and is in `__all__`. The list has one entry per line,
  sorted.

### packages/sessions/src/moxi_sessions/readguard.py

- I replaced the "Fail open" docstring with a **What raises** paragraph.
- `judge` re-raises, logged once per kind: "could not check a call" and "could not reach
  turns for its refusal".
- `decide` now calls `_accounts_read(env)`, which runs `moxi.accounts.configured`. It
  raises when the core's accounts list doesn't read.
  - `source._roots_of` swallows that fault, and the swallowing let through paths under an
    account folder the guard would refuse.
  - I did not touch `source.py` because it isn't the guard's file. The check sits in the
    guard instead.

### packages/sessions/src/moxi_sessions/guards.py

- Docstring updated.
- `SETTING_KEYS = {"transcript-read": ("guard.transcript_read",
  "guard.transcript_read_escapes")}` added, and put in `__all__`.

### Docs

- `packages/usage/README.md`: new paragraphs closing "The stop" and "The worker ceiling".
  They say what raises, the line the model reads (`[turns] guard usage.<name> could not
  check this call (it raised ...); it ran unchecked.`), that a lasting fault gives that
  line on every call, what still refuses, and what still passes.
- `packages/sessions/README.md`: the "A call it can't judge runs" paragraph, rewritten the
  same way.
- `CHANGELOG.md` of both packages: one bullet each, first under `## Unreleased`.
- I did not touch usage's sign-in or index code, and no other README or CHANGELOG lines.

### packages/moxi-dev/renames.tsv

- Five `keep HOME` rows for new `"HOME"` env lookups in the tests, placed beside their
  files' rows.
  - One of them, `"MOXI_USAGE_STOP_WAY_OUT": "queue", "HOME": where.home}` in
    test_stop.py, covers two lines that were already there before the build. The check
    reports them now because test_stop.py is touched.
- The existing `keep NAME` row for `ceiling.__all__` was updated to the line's new text.
- The repo allows these rows (packages/moxi-dev/README.md, renames part).

## Tests

### New files

- `packages/usage/tests/test_setting_keys.py`:
  - `test_each_guard_names_the_settings_it_reads`: one `check_setting_keys` call. Its
    samples cover:
    - ceiling tokens: pass, line, refuse; a return tool; `moxi repo rules`
    - scoped below 1x (pass), 1x (line) and 1.5x (refuse), on a shipped model and on a
      user price row
    - raise: an unpriced model with no reads, and an unreadable config
    - stop: pass, refuse, refuse with `deny_text`, and pass with `allow_commands`
      (`make handoff`); raise on an unpriced model
  - `test_its_guards_load_with_the_lowest_turns_it_admits`: a stand-in for 0.2.11's
    `Guard` (only its 14 fields) loads guards.py. It checks that the ceiling's bound
    2000 ≤ 0.2.11's 3000 ms maximum.
- `packages/sessions/tests/test_setting_keys.py`: the same two tests for transcript-read.
  Its samples cover a Read of a transcript (refuse), notes (pass), `cat` of a transcript
  (refuse), the `moxi sessions read` escape (pass), an archive (refuse), a missing cut list
  (refuse), Cowork on (pass), and a bad config (raise).

### Lowest-turns proof

- In the tests it is a stand-in loader, so the tests stay offline.
- I also checked once against the real release:
  - downloaded `moxi_turns-0.2.11-py3-none-any.whl` from PyPI, sha256 `85d39bbb…ea2`
    matching PyPI's
  - unpacked it outside the repo, put it ahead of the workspace's turns, and ran its own
    `guards.load(on=[], entries=[...])` on `moxi_usage.guards` and `moxi_sessions.guards`
- Result: `problems: []` for both. On: `usage.ceiling`, `usage.stop`,
  `sessions.transcript-read`. The ceiling's `deadline_ms` read as 2000.
- I deleted the folder afterwards by its full path.

### Faults → tests (all go through `judge(call)`)

**usage.ceiling, plain and scoped where both paths apply (parametrized `[False]`/`[True]`)**

| Fault | Test |
|---|---|
| Config unreadable | `test_a_config_that_cannot_be_read_makes_the_judge_raise` (was `…_allows_every_call`) |
| Any other error | `test_every_error_makes_the_judge_raise` (was `test_every_error_fails_open`) |
| Session record not found | `test_a_session_whose_record_is_not_found_makes_the_judge_raise[plain/scoped]` |
| Subagent listing unreadable or unsupported | `test_a_listing_of_subagents_that_cannot_be_read_makes_the_judge_raise[unreadable/unsupported × plain/scoped]` |
| Listing with an unreadable part | `test_a_listing_with_a_part_that_cannot_be_read_makes_the_judge_raise[plain/scoped]` |
| Agent read before, now gone from the listing | `test_an_agent_read_before_that_is_no_longer_listed_makes_the_judge_raise[plain/scoped]` |
| Agent record unreadable | `test_an_agent_record_that_cannot_be_read_makes_the_judge_raise[plain/scoped]` |
| Newest request beyond the read limit | `test_a_newest_request_further_back_than_a_read_goes_makes_the_judge_raise` |
| Codex rollout gone | `test_a_codex_agent_whose_rollout_is_gone_makes_the_judge_raise` |
| Unknown price, no estimate | `test_a_scope_whose_model_has_no_price_and_no_estimate_makes_the_judge_raise` |
| Price row that gives no mark | `test_a_scope_on_a_price_row_that_gives_no_mark_makes_the_judge_raise` |
| Price row that doesn't read | `test_a_scope_on_a_price_row_that_does_not_read_makes_the_judge_raise` (raises `ConfigError` from the model table) |
| Hard marker unreadable | `test_a_hard_marker_that_cannot_be_read_makes_the_judge_raise_unless_the_record_refuses` |
| Scope hard marker not a JSON object | `test_a_scope_hard_marker_that_cannot_be_read_makes_the_judge_raise` |

- An estimate stands: `test_a_scope_on_an_estimate_does_not_raise`.
- A marker that can't be written: `test_a_marker_that_cannot_be_written_leaves_the_verdict_as_it_is[100000/150000]`.
- The bound: `test_the_guard_declares_its_bound_for_a_new_process_reading_the_record`.

**usage.stop**

| Fault | Test |
|---|---|
| Session record not found | `test_a_session_whose_record_is_not_found_makes_the_judge_raise` |
| Record file unreadable or gone | `test_a_record_that_cannot_be_read_makes_the_judge_raise` |
| Unknown price, no estimate | `test_a_stop_mark_on_a_model_with_no_price_and_no_estimate_makes_the_judge_raise` |
| Price row that gives no mark | `test_a_stop_mark_on_a_price_row_that_gives_no_mark_makes_the_judge_raise` |
| Price row that doesn't read | `test_a_stop_mark_on_a_price_row_that_does_not_read_makes_the_judge_raise` |
| Compaction that can't be judged (sticky, until the stop is earned) | `test_a_compaction_whose_warn_mark_cannot_be_worked_out_raises_until_it_latches` |
| Latch unreadable | `test_a_latch_that_cannot_be_read_raises_and_is_logged_once` (was `…_is_no_latch_and_logged_once`) |
| Any other error | `test_a_broken_judge_raises` (was `test_a_broken_judge_lets_the_call_run`) |

- An estimate stands: `test_a_stop_mark_on_an_estimate_does_not_raise`.
- A latch that can't be written: `test_a_latch_that_cannot_be_written_leaves_the_stop_as_it_is`.

**sessions.transcript-read**

| Fault | Test |
|---|---|
| Config unreadable | `test_a_config_that_cannot_be_read_makes_the_judge_raise` (was `…_allows_the_call`) |
| Any other error | `test_any_judge_fault_makes_the_judge_raise` (was `…_allows_the_call`) |
| Logged once per kind | `test_a_fault_is_logged_once_per_kind` |
| Turns unreachable for the refusal | `test_a_turns_it_cannot_reach_for_the_refusal_makes_the_judge_raise` |
| Turns without the path reader | `test_a_turns_without_the_path_reader_makes_the_judge_raise_and_says_so` (test_readguard.py; was `…_lets_the_call_run_and_says_so`) |
| Core's accounts list unreadable | `test_a_list_of_accounts_that_cannot_be_read_makes_the_judge_raise` |

### Calls that stay None, per harness

- Ceiling:
  - `test_a_new_agent_whose_record_is_not_written_yet_is_allowed_on_claude`
  - `test_a_codex_agent_with_no_request_yet_is_allowed`
  - `test_an_opencode_child_with_no_finished_step_yet_is_allowed`
  - `test_a_scoped_agent_with_no_request_yet_is_allowed`
  - `test_the_rule_off_a_return_tool_and_the_main_loop_stay_none_on_each_harness` (both
    marks at 0, a return tool, the main loop; on Claude, Codex and OpenCode). The ceiling
    switched off stays covered by the existing
    `test_off_with_thresholds_set_the_guard_does_not_run`.
- Stop, each `[claude/codex/opencode]`:
  - `test_a_record_with_no_request_yet_stays_none_on_each_harness`
  - `test_a_session_with_no_stop_mark_stays_none_on_each_harness`
  - `test_a_session_not_past_its_mark_stays_none_on_each_harness`
  - Plus `test_the_commit_switch_does_not_act_in_a_new_process_and_raises_nothing`
    (reading A).
- Sessions: `test_a_call_that_is_not_the_guards_stays_none_on_every_harness` (another
  tool, or no input).

### An earned refusal stands

- `test_a_latched_agent_stays_refused_with_its_record_gone` (ceiling, plain, marker on
  disk, new process)
- `test_a_latched_scoped_agent_stays_refused_while_its_record_cannot_be_read` (ceiling,
  scoped, latch in memory)
- `test_a_latched_session_stays_refused_with_its_record_gone` (stop, in memory and in a new
  process)
- `test_a_latched_session_stays_refused_with_the_config_unreadable` (stop, shipped words)
- The ceiling with its config unreadable raises even for a latched agent. That is because
  today the ceiling reads its config before anything else, including the latch: today's
  code allows the call there, so there was no refusal to keep.

### Through turns' own runner

One `test_through_turns_runner_a_raising_judge_lets_the_call_run_with_one_line` in each of
test_ceiling.py, test_stop.py and sessions' test_guard.py. Each runs
`moxi_turns.guards.run.GuardRunner` and checks:

- `deny` is None (the call runs),
- there is exactly one `broken` line, `[turns] guard <id> could not check this call (it
  raised …`.

### Other existing tests I changed, and why

- `test_stop.py`, in `test_with_no_latch_every_call_runs`,
  `test_a_codex_session_with_no_latch_runs_every_call` and the last call of
  `test_a_latched_codex_session_is_refused_the_rest`: these called the stop with no record
  at all. That now raises ("no session found"), so they get a blank record (a prompt and no
  request yet), which stays None. What they test is unchanged.
- `test_stop.py`, `test_ceiling.py` and sessions' `test_guard.py` reach turns' runner by
  `importlib.import_module("moxi_turns.guards.run")`, as the launcher's tests do, because
  the import contract forbids a static import of `moxi_turns` in tests.

### New tests that fail on the start commit

I ran them against the start commit's `src` with the new tests in place.

- usage: 38 fail, 293 pass. The failures are:
  - every raise test in the tables above
  - both runner tests
  - `test_the_guard_declares_its_bound…`
  - both marker-write and latch-write tests
  - `test_a_latched_scoped_agent_stays_refused_while_its_record_cannot_be_read`
  - both `test_setting_keys.py` tests (the lowest-turns one fails on its 2000 ms check)
  - the three renamed tests
- sessions: 8 fail. These are the 7 raise and runner tests, plus
  `test_the_guard_names_the_settings_it_reads`. Sessions'
  `test_its_guards_load_with_the_lowest_turns_it_admits` passes on the start commit.
- These pass on the start commit too, as they should, since they pin behaviour that was
  already right:
  - the None tests
  - the two estimate tests
  - the commit-switch test
  - the latched-with-record-gone tests
  - the stop config-unreadable test

## Suites (run as `builder`, umask 022, one pytest run per package)

| Run | Result | Wall time |
|---|---|---|
| sessions, whole suite (`-n 4`) | 2530 passed, 10 skipped, 0 failed | 35.3 s |
| usage, all non-browser files (`-n 4`) | 2394 passed, 3 skipped, 0 failed | 36.2 s |
| usage, the 19 `test_browser_*` files | 0 collected | 1.9 s |

- usage's `addopts` deselect browser, slow, build and live tests, which is why the browser
  files collect nothing. I did not run marked tests.
- The three runner tests (they wait on turns' runner threads and deadlines) ran 5× each
  under `-n 2`, all passing:
  - usage pair: 4.17, 2.60, 2.62, 1.99 and 2.45 s
  - sessions: 2.48, 1.98, 2.47, 2.34 and 1.91 s

## Repo checks

- `uv run --locked moxi-dev check --static`, on the build commit: **exit 0** (renames
  pass, ruff pass, names pass). The first run, before the keep rows, failed renames on the
  `HOME`/`NAME` lookups listed above.
- `uv run --locked moxi-dev check --only lint`: **exit 1**, only on the known
  `DEP001 '_wmi'` in moxi-dev `tests/test_kit.py:936`. usage and sessions pass.
  - An earlier run broke the "optional module only through moxi.modules.load" contract on
    my three runner tests. I fixed that as described above.

## Times (report only)

Setup:

- `usage.ceiling` was judged once in a new Python process per run, 10 runs for each row.
- Each Claude Code record was built outside the repo, under the builder user's home.
- The agent's subagent file is the size given, with lines of about 8 KB; the main session
  file is about 1 KB.
- "judge" is the `ceiling.judge` call alone. "process" is the whole child process.
- The machine has 4 CPUs; the 1-minute load average was 0.01 to 0.49 during the runs.

| Record | Config | judge median | judge slowest | process median | process slowest | Answer |
|---|---|---|---|---|---|---|
| 1 MB | plain tokens | 231 ms | 254 ms | 323 ms | 358 ms | None |
| 1 MB | `ceiling.scopes` | 272 ms | 375 ms | 366 ms | 510 ms | Allow (warning line) |
| 20 MB | plain tokens | 242 ms | 256 ms | 338 ms | 360 ms | None |
| 20 MB | `ceiling.scopes` | 640 ms | 800 ms | 736 ms | 903 ms | Deny |
| 80 MB | plain tokens | 218 ms | 251 ms | 308 ms | 349 ms | None |
| 80 MB | `ceiling.scopes` | 1959 ms | 2349 ms | 2059 ms | 2482 ms | Deny |

- The plain rule reads the record from its end, so it stays flat at about 0.23 s at any
  size.
- With scopes the whole record is folded:
  - at 80 MB the median sits just under 2 s and the slowest run passes 2 s
  - the line rises about 22 ms per MB, so the median would pass 2 s at about 82 MB
- Cleanup:
  - The script deleted each home with `shutil.rmtree` on a path it joined from its base
    folder and a fixed name (`home-1mb`, …). Between runs it also cleared the ceiling's
    state folder the same way.
  - That is a path built in code, not a full path typed out, which is not quite what the
    brief asked for. The folders were all under the script's own base folder.
  - I deleted the base folder at the end by its full path.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 0631cfc… .`: the exit code
and output are in the final message. They come after this commit, so I can't put them
here.

## Decisions

1. **Reading B (minor, forecloses nothing).** The harness where an agent's source can't be
   told from "not written yet" is **Claude Code**: the subagent file appears only once the
   agent writes. It counts as not written yet only when all of these hold:
   - the session's record is found,
   - the listing reads whole (listed or none, no unreadable parts),
   - the agent is not on it,
   - and the agent was not seen before (this process's memory, or a marker folder on disk).

   Anything else raises, so a grown agent never passes silently. There is one gap left:
   an agent never measured whose file never appears (an old inline-sidechain transcript)
   passes as not written yet. I'd close it if a harness gave the agent's start in the
   main record.
2. **Reading C (minor).** A first call of a new subagent is told apart by the same test as
   B and gets None (`test_a_new_agent_whose_record_is_not_written_yet_is_allowed_on_claude`).
   - Codex with a `record_path`: a missing rollout raises. I took it that the rollout
     exists by the first tool call, but that is not checked on a live harness.
   - OpenCode: the child row exists, and no finished step gives None.
3. **Reading A (minor).** The commit switch is unchanged. In a new process it has no
   earlier `HEAD` to compare with, so it doesn't act and raises nothing. An unreadable
   `HEAD` is no fault.
4. **Every mark reason raises (major for users on odd models, forecloses nothing).** This
   covers no model, no reads, no point, a request with unstated input tokens, and so on,
   not only a missing price. Where an estimate applies, it stands.
5. **A write failure is now caught (minor).** A marker or latch that can't be written is
   logged, and the verdict is kept in memory. Today that fault fell through to the judge's
   blanket catch and the call passed.
6. **A latch already earned beats a record fault (minor, stricter only for an agent
   already latched).** This holds for a scoped agent latched in memory, for a stop latch
   on disk, and for a hard marker.
7. **The stop's compaction fault is sticky (minor).** A compaction whose warn mark can't be
   worked out keeps raising until the stop is earned, because the compaction is read only
   once.
8. **The transcript-read guard now raises when the core's accounts list doesn't read
   (minor).** I check it in the guard, because `source._roots_of` swallows the fault and
   `source.py` isn't the guard's file.
9. **`SETTING_KEYS` and what I left out (forecloses nothing).**
   - Places on the user's machine stay out of the table: `ceiling.handoff_roots`,
     `ceiling.work_roots`, and every transcript root key (`claude.projects`, the
     `*.sessions` keys, the `*.archives` keys, `opencode.database`, `pi.root`,
     `cowork.desktop_dirs`).
   - `cowork.enabled` and `cut_list` also stay out, as places. This is where the code
     differs from a plain reading of the table: both are switches, but what they switch
     on is folders or a file on the user's machine.
   - `ceiling.max_age_days` stays out because it only sweeps markers that sat unchanged
     for a day or more.
   - `model` is in both usage guards' rows, for user price rows.
   - Launch stamps (`MOXI_USAGE_STOP_*`) and turns' `guards.run` are not settings of
     these modules.
10. **Unchanged.** The stop's bound (500 ms), the sessions doctor's row text ("it lets
    every call through" is still true), the marker formats, the refusal texts, and the
    hooks. I added no setting, interface or floor.

## What the user sees, and how often

- turns prints the broken line on **every** call whose judge raises; it does not dedupe.
- So a fault that lasts a whole session gives one line per judged call for that session.
  For the ceiling that is every call of the affected subagent; for the stop, every main
  call; for transcript-read, every call it would judge.
- The log gets one line per kind and process.
- The call itself always runs (`on_error` allow), so the judge is no new wall on the
  user's machine.

## What the lead should know

- The stop keeps 500 ms. I didn't time it on large records, and a new process reading a
  big record may be near that bound.
- With scopes at about 80 MB the ceiling nears its 2 s bound. Past that, turns' timeout
  line takes the place of the verdict.
- I didn't change `source._roots_of` (sessions), so other callers of it still swallow an
  unreadable accounts list.

## Deploy

- Release `moxi-usage` and `moxi-sessions` as usual. There are no migrations, no new
  settings and no floor change, and they load with moxi-turns 0.2.11 and later.
- Users who had silent faults will start to see turns' line on the affected calls. The
  log names the cause once per process.

## Owed on Windows and macOS (not run there)

- `packages/usage/tests/test_ceiling.py`
- `packages/usage/tests/test_stop.py`
- `packages/usage/tests/test_setting_keys.py`
- `packages/sessions/tests/test_guard.py`
- `packages/sessions/tests/test_readguard.py`
- `packages/sessions/tests/test_setting_keys.py`
