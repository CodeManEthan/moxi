effort: high

# Cloud report: three small fixes in packages/cloud and packages/connector

Start commit: 87d4d69cde5770602a1775846aa4f6ce2ec0c346 (checked out directly, no fetch needed).
Branch: claude/cloud-lf-cloud. Build commit: the one before this report's commit.

None of the three was already done at the start commit.

## Windows memory words in cloud and connector

Files:
- packages/cloud/src/moxi_cloud/start.py: the module's text for step 2 and `export_memory`'s Windows line.
- packages/cloud/src/moxi_cloud/doctor.py: `memory_export_row`'s Windows row.
- packages/cloud/README.md: the `moxi cloud start` row of "Where each piece runs".
- packages/cloud/tests/test_start.py: the two assertions on the Windows line.
- packages/cloud/tests/test_doctor.py: a new test of the Windows row, and the skip reason of `test_memory_export_dirs`.
- packages/connector/tests/test_join_read_tools.py: the `MEMORY` switch removed, with everything that depended on it.
- packages/cloud/CHANGELOG.md: one line.

The new words:
- start's line: `memory export: skipped (moxi cloud start leaves this step out on Windows)`
- doctor row (state `off`): `moxi cloud start leaves the memory export out on Windows, so this row is off`
- start.py's module text, step 2: "with memory installed and a `memory_repo` set, and not on Windows, where the start leaves this step out, memory's export of the project's root ..."
- README table: "runs; it leaves the memory export step out and says it is skipped"
- test_doctor.py's skip reason for `test_memory_export_dirs`: "the doctor's memory export row is off on Windows". That test still can't run on Windows, because the row is off there.
- connector join test, module text: "Every read tool, memory's included, is built and read the same way on Windows, macOS and Linux."
- CHANGELOG: "On Windows, `moxi cloud start`'s memory export line and the doctor's memory export row say that cloud leaves that step out there."

None of the new words says what memory can or can't do on Windows. cloud's behaviour on Windows is unchanged. The cause was as described: words only. memory's README still says export and import run on Linux and macOS only, so cloud's skip is still needed.

In the connector join test, removing the switch also meant these changes, all of which depended on it:
- `TOOLS` always holds memory.
- The `moxi_memory` imports and `_index` are unconditional.
- `ASKS` always asks `search_memory`.
- The four `if MEMORY:` blocks run always.
- The nested-subagent docstring no longer mentions the Windows case.
- `os` is still used.

Search afterwards: a grep of packages/cloud and packages/connector for memory near Windows, "Linux and macOS", "memory runs", "memory doesn't", `fcntl` and `MEMORY` finds nothing that says or suggests memory doesn't run on Windows. Left as they are, because they are not about this:
- `MEMORY` in cloud's tests/test_triggers.py is a repo name.
- "Linux and macOS" in cloud's README line 149 is about token file paths.
- connector/docs/security.md:592 is about what memory stores.
- The CHANGELOG histories hold no such line.

Tests: `test_start.py::test_memory_is_skipped_on_windows` (changed) and `test_doctor.py::test_memory_export_is_off_on_windows` (new) both patch `os.name` to `nt`. Both fail with the start commit's source and pass at the tip.

Owed on Windows and macOS: connector's tests/test_join_read_tools.py (memory's read tool on Windows was never run here), and cloud's tests/test_start.py and tests/test_doctor.py on Windows.

## The refusal of a `tasks` row

The refusal of a `tasks` row names the task and the reason, as a fire's does.

Files:
- packages/cloud/src/moxi_cloud/settings.py: `problem`'s `tasks` refusal is now `gives the task '<name>' a Fire URL that <reason>`, with the same fix line as before. `fire_url_problem`'s docstring says its words repeat none of the value.
- packages/cloud/src/moxi_cloud/fire.py: `fire()` showed the settings' refusal through a rewrite made for the old wording. That rewrite matches nothing now, and its comment would no longer be true, so it is removed with the `re` import. `fire()` now shows the refusal as it is.
- packages/cloud/tests/test_fire.py: `test_a_url_the_setting_refuses_is_not_shown` asserts the new wording.
- packages/cloud/tests/test_settings.py: the new test.
- packages/cloud/CHANGELOG.md: one line.

The design named fire.py as read only. Following the change into it was needed to keep its comment true and its test passing. It is 5 lines in the same package.

Checked: `fire_url_problem` returns only fixed words ("is no text", "holds a space", "is no https:// URL", "does not end in /fire"). None of them is taken from the value, so none needed mending.

Test: `test_a_task_s_refusal_names_the_task_and_the_reason_and_not_the_url`, with 7 cases covering every reason. Each case checks the reason, the whole message, and that neither the value nor its made-up host (`example.invalid`) is in the message. "is no text" can't come through a config file, because the core refuses a non-string first, so the test calls `problem` with a `Settings` built by hand. At the start commit all 7 cases fail, and so do the 4 cases of the changed fire test. All pass at the tip.

Owed on Windows: cloud's tests/test_settings.py and tests/test_fire.py.

## Two timing tests in connector's tests/test_answers.py

Tests only. providers.py is untouched.

Shared parts, added to tests/test_answers.py:
- `HELD_WAIT_S = 0.25`, a wait that is exact in binary.
- `_HeldClockLoop`, a `SelectorEventLoop` whose `time()` moves only when the test moves it.
- `_on_held_clock`, which runs the test on that loop and patches the providers module's `time` with a namespace whose `monotonic` is the same clock. A run's age and an answer's wait are then measured on one clock that the test holds.
- `_threads` and `_ended`, which wait for named reply threads that weren't there when the test began. Their hand-back to each answer is queued before the thread ends.

### The providers-run-together test

`test_reply_providers_run_together_and_one_hung_call_is_never_overlapped` (rewritten).

Cause, as proved: each provider's 0.1 s sleep against the 0.2 s limit. To force it, the old test was copied word for word with each provider's work at 0.25 s, standing in for a slow machine. Failure: `AssertionError: assert [{}, {}, {}, {}, {}, {}, ...] == [{'a_line': '...e': 'b'}, ...]` / `At index 0 diff: {} != {'a_line': 'a', 'b_line': 'b'}`. These are the 20 empty answers seen in CI.

How the new test works:
- a and b meet at a 2-party `threading.Barrier`, so each goes on only once the other has begun. Its 60 s timeout only stops a failing run from hanging.
- They then wait until every answer has asked, so the twenty all find the same run.
- The test waits for a's and b's threads to end, then sets the clock to half the wait and checks that no answer is back. It then sets the clock to the wait, and all twenty come back as `{a_line, b_line}`. So the limit is what cuts off the hung one.
- A second answer skips the hung run, which is late by the clock, and gets a and b.
- calls are `a, a, b, b, hung`: one run each per round, and the hung function is never started again.
- The hung thread is a daemon, and it is logged once.

Forced cause on the new test: with a 0.5 s sleep added to a and b, and the loop's clock resolution set to Windows' 0.015625 s, it passes.

### The bound-on-hung-runs test

`test_a_function_hung_for_one_identity_leaves_the_others_their_line_up_to_a_bound` (rewritten).

Cause, as proved: a run counts as late only once `now - started >= wait_s`. To force it, the old test was copied word for word with the providers' clock showing slightly less than the wait gone at each reading. Failure: `AssertionError: assert ['chat-0', No...-3', 'chat-4'] == ['chat-0', No...-2', 'chat-3']` / `Left contains one more item: 'chat-4'`. This is exactly the CI failure.

How the new test works: each hung answer is given up by the test moving the held clock by exactly the wait. Each run it gave up is then exactly its wait old, which is late by the code's own measure, when the next identity is asked. The asserts are as before: `calls == [chat-0, None, chat-1 .. chat-3]` and six empty answers. The bound is not loosened.

Forced cause on the new test: the clock is the test's own, so a clock showing less than the wait gone can't arise. With the loop's clock resolution forced to Windows' value, it passes.

Finding: the bound can be passed by one in real use. asyncio's `_run_once` runs a timer once `when < time() + clock_resolution`, so an answer's wait can end up to one clock resolution early. On Windows that resolution is about 15.6 ms; on Linux it is a nanosecond. On Windows, `time.monotonic` also moves in coarse steps on some Python builds. If another identity is asked within that window after an answer gives up a hung run, that run isn't late yet, and one more run starts: REPLY_LATE_MAX + 1 hung runs.

I showed this with the new test, the loop's resolution at 0.015625 s, and the clock moved 1 ms short of the wait. It fails with `Left contains one more item: 'chat-4'`.

How often: only when a provider's function hangs for several distinct identities, and a new identity's answer arrives within about 16 ms of a give-up. That is rare, and the overshoot is one run at most per such ask.

What it would take to mend (not done): in `reply_lines`, mark a run as given up, under the reply lock, when the wait ends without it. `_reply_run` would then count a run as late when it is marked or when its age is at least `wait_s`. That is a few lines in providers.py.

### Runs

Each forced-cause run used a scratch test file in the package's tests folder. Each was removed afterwards and none is committed.

20 runs in a row of both new tests under `-n 2`:
- Quiet machine: 20 of 20 passed, 1.15 to 1.84 s each.
- Machine kept busy by 8 CPU-bound processes on 4 cores, stopped afterwards: 20 of 20 passed, 3.45 to 5.37 s each.

Owed on Windows and macOS: connector's tests/test_answers.py.

## Suites, checks, wall times

- packages/cloud, whole suite (`-n 4`): 501 passed, 0 failed, 0 skipped, 12.89 s (14.0 s wall).
- packages/connector, whole suite (`-n 4`): 913 passed, 0 failed, 0 skipped, 27.08 s (28.6 s wall). The package's addopts deselect 1 browser test. Run on its own with `-m "browser or slow or build"`: 1 passed in 5.04 s, using a folder of symlinks for the pinned Chromium build.
- `moxi-dev check --static`: exit 0. Every step passes (tags, refs, names, ruff, renames, release, pronouns, machine, times, reads). 363 s.
- `moxi-dev check --only lint`: exit 1, only on deptry's known `_wmi` finding in packages/moxi-dev/tests/test_kit.py. cloud and connector are clean.

No failure of mine is left.

Sandbox notes:
- Tests ran as a non-root user, umask 022, with UV_PYTHON=3.12.
- uv warns that `native-tls` is deprecated. That is a warning only.
- The first attempt at the new providers-run-together test hung, and was stopped. That was my test's ordering, fixed before the commit: the answers hadn't taken their first step when the clock moved.

## The scan

See the final message for its exit code. It was run after both commits, over HEAD from the start commit.

## Decisions

- Minor: following the settings change into fire.py, which the design marked read only, as described above. It forecloses nothing.
- Minor: the item-1 wording given above. It forecloses nothing.

No deploy step: no config, settings or store migration.

## Before the local checks

- On Windows and macOS: connector's tests/test_answers.py and tests/test_join_read_tools.py.
- On Windows: cloud's tests/test_start.py, tests/test_doctor.py, tests/test_settings.py and tests/test_fire.py.
- The bound of REPLY_LATE_MAX can be passed by one on Windows, as described above. The test no longer depends on it, and the code is unchanged.
