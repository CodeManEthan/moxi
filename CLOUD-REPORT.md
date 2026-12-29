# B1 build: four small fixes of memory's tests

Branch `claude/cloud-build-fxme1-b1`, base 5de951b9426803350347e05169db523fd9cf1114. One slice, the 4 fixes of small-fixes.md, in its order, one commit each. All 4 fixes are made. Only test files of memory changed. No source file of any package changed.

## B1: the four fixes of small-fixes.md

Commits, oldest first:

| fix | commit | file | made |
|---|---|---|---|
| memory-typed-open-deadline-test-crosses-its-upper-bound-on-githubs-macos | 4b9fb771 | packages/memory/tests/test_typed.py | made |
| memory-snapshot-sandbox-test-leaves-getcwd-patched-into-its-teardown-on-windows | 39c75934 | packages/memory/tests/test_snapshot_sandbox.py | made (first remedy the text names) |
| memory-start-preview-test-waits-on-the-clock | 54cb8dc4 | packages/memory/tests/test_start_preview.py | made, by stubbing the read (one of the remedies the text names) |
| memory-typed-second-try-lock-wait-test-is-timing-red-on-windows | 5a978f58 | packages/memory/tests/test_typed.py | made, with the cause traced |

Each fix touches only the file its text names.

### 1. The open's shared deadline (4b9fb771)

`test_the_lock_and_sqlites_wait_at_the_open_share_one_deadline` asserted `1.0 <= took < 1.4`. The test now spies on three things: `index._hold` (the wait it is given, and how long it took by `time.monotonic`), `store.connect_read_only`'s `timeout_s`, and `index.set_busy_wait`. It asserts:
- the search took at least the whole second;
- the lock's wait was at most 1.0;
- every SQLite wait was at most the lock's wait less the time the lock took. Because both are read from the same clock, this bound is exact. A 1e-9 margin covers float rounding.

The wall-clock ceiling is gone.

Proof, using probes kept out of the tree (pytest plugins loaded with `-p` from a scratch folder):
- With a probe that makes `index.open_read` return 0.45 s late after failing, the old test fails (`assert 1.4515 < 1.4`) and the new one passes.
- With `open_read`'s SQLite waits mutated to a fixed 1.0 (the deadline not shared), the new test fails (`[1.0, 1.0]`). So it still catches the defect it is there for.
- The new test passed 5 of 5 runs under `-n 2`.

### 2. getcwd left patched into the teardown (39c75934)

The test asks for `monkeypatch`, and so does memory's autouse `memory_is_set_up`, which is set up first. The shared fixture is therefore undone last, after the `run`, `live_index` and `short_home` teardowns (`short_home` is active on Windows only). GitHub's Windows job log (fetched with `gh api .../actions/jobs/162089467261/logs`) shows `ERROR at teardown of test_each_value_at_fault_gets_its_sentence` raised at line 368, under Python 3.12.10. The short traceback doesn't name which teardown read the working folder, and I did not guess at it.

The fix is the first remedy the text names: the stand-in now lives in a `monkeypatch.context()` block around the one look that needs it.

Proof: with a probe that calls `os.getcwd()` at the start of the test's teardown, the old test breaks (pytest INTERNALERROR, raised from the stand-in) and the new one passes. test_snapshot_sandbox.py: 27 passed.

### 3. The start preview's wait on the clock (54cb8dc4)

`test_most_chars_counts_the_join_when_the_list_exceeds_the_estimate` saved real lines through sessions. It relied on `listing.read_descriptions` answering within `listener.DESCRIPTIONS_WAIT` (0.25 s). That read also gives `{}` at once while an earlier read of the same process is still running (`_READING`).

The test now does three things:
- it stubs `listing.read_descriptions` with the lines it gives the five rows;
- it asserts the read was asked for exactly those rows;
- it counts as before.

I chose the stub over widening the bound because a wider bound still loses to the `_READING` guard and to heavy load.

Proof: with a probe that makes sessions answer 0.4 s late, the old test fails exactly as seen on mac1-vm (the list falls below `most_list_chars`, 924) and the new one passes. The new test passed 5 of 5 under `-n 2`. test_start_preview.py: 69 passed.

### 4. The second try's lock wait on Windows (5a978f58)

Cause: the search counts its deadline by `time.monotonic`. Under Python 3.12 on Windows that clock is GetTickCount64, which ticks in steps of about 15.6 ms; only 3.13 moved it to QueryPerformanceCounter. GitHub runs 3.12, while `time.sleep` is exact there. So a 0.3 s sleep can read as 0.297 s, and the second wait comes out as 0.703 s, the value seen.

The test now times its sleep by the same clock and asserts `waits[1] <= waits[0] - slept` (with a 1e-9 margin).

Proof:
- With a probe that rounds `time.monotonic` down to 15.625 ms ticks, the old test fails 5 of 5 with `assert 0.703125 <= 0.7`, the Windows figure. The new one passes 5 of 5.
- With `open_read`'s lock wait mutated to a fixed 1.0, the new test fails.
- Both timed tests of test_typed.py together passed 5 of 5 under `-n 2`. test_typed.py: 65 passed.

### Tests and checks

- memory, whole suite, at the base: 2202 passed, 6 skipped (4:05). At the tip: 2202 passed, 6 skipped (3:53). Nothing was red at either. memory has no browser tests (none is marked `browser`), so no Chromium run was due.
- `moxi-dev check --only names packages/memory`: passed before each commit. `ruff check` on each changed file: passed.
- `moxi-dev check --static`: passed (exit 0).
- `moxi-dev check --only lint`: memory passed. The run exits 1 on one finding, in moxi-dev, a package this build does not touch: `tests/test_kit.py:960:12: DEP001 '_wmi'`. This sandbox's interpreter is 3.12.3, where `_wmi` is not in `sys.stdlib_module_names` (checked). The finding is at the base and has nothing to do with this build. I did not mend it: it is outside the build's files.

### What the next slice must know

There is no next slice. Changed test files, for the lead's runs on Windows and macOS:
- packages/memory/tests/test_typed.py
- packages/memory/tests/test_snapshot_sandbox.py
- packages/memory/tests/test_start_preview.py

## Decisions

- Fix 3 stubs the sessions-lines read rather than widening `DESCRIPTIONS_WAIT`. The text allows both. Weight: minor. It forecloses nothing: the real read stays covered by test_listing.py and by the other start-preview tests, which still use real sessions lines.
- Fix 1 drops the upper bound entirely rather than loosening it. "One deadline" is now proved by the waits the code hands out, and the lower bound (the whole second is used) stays. Weight: minor. It forecloses nothing.
- Fix 2 follows the text's first remedy (undo the patch in the body). I did not identify which teardown reads the working folder on Windows: the log's traceback is short. Weight: minor.
- No setting, surface or switch was added, and there is no deploy step for the lead.
- Made without the skills (the commit skill and the module-shaping skill are not here): I read CONTRIBUTING.md, wrote commits in the repo's form (a subject starting `memory:` and a plain body), added no trailers, and ended each message with `[skip ci]`. There is no new public surface, so module shaping did not apply.

## The cloud session

- The notes copy:
  - It was at /home/user/moxi-notes. Size: 741M (`du -sh`, .git included). Files: 35,564 outside .git.
  - Its clone time can't be told: it was there before the first command.
  - Read in full: notes/designs/fixes-memory-1/cloud-prompt-b1.md, brief-b1-build-1.md, base-b1-1.md, small-fixes.md, slices-b1.txt, lead-notes.md and round-note.md. Read the opening lines only: queue-fxme1-b1-vb1.md (the checker's brief).
  - Missing from the copy, none needed: b1-build.md (no earlier slices, and this report stands in for it); the design (the brief names no design file beyond small-fixes.md); CONTRIBUTING.md is in moxi.
  - Not reachable: the comms messages 4611686018427468792 and 4611686018427469488, which fixes 3 and 4 point to. I worked from the fixes' text. The GitHub job log for fix 2 was reachable through `gh api`.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch, fix back), since there is no round store;
  - runs on mini-2 (Windows) and mac-1 (macOS), and `moxi remote run`;
  - the commit skill's `moxi repo rules` step and its Commit-Check trailer;
  - the commit and module-shaping skills (CONTRIBUTING.md was read instead);
  - Firefox and WebKit runs and the render set (none is due for this build: no page changed).
- Installed or worked around:
  - uv `native-tls`, the checker user, the CA bundle, tini and the safe.directory setting: about 1 min in all (the apt install took 5 s).
  - `uv sync`: about 5 s.
  - A probe signature bug cost about 1 min.
  - The base ref `ci/queue-5de951b94268-1111` was gone; the fetch by commit worked.
  - The final suite and checks ran detached and were waited on through the log.
- Times (UTC):
  - first command 18:32:16; first push 18:42; last fix pushed 18:51:39; the report is pushed after 19:00.
  - Test and check runs took about 17 min of the roughly 30 min of wall time: the baseline suite 4 min, the final suite 4 min, static 3 min, lint 1 min, and about 5 min of focused runs and probes.
- Token count, taken 19:00:23 UTC from /root/.claude/projects/-home-user/3988a26d-f969-5c16-9afa-33bebd33716c.jsonl, once per message id:
  - input_tokens 114
  - cache_read_input_tokens 5,342,361
  - cache_creation_input_tokens 90,335
  - output_tokens 29,890
  - requests 61

## Hand-in

state: done
left: Windows proof of the three changed test files on mini-2: `uv run --locked python -m pytest packages/memory/tests/test_typed.py packages/memory/tests/test_snapshot_sandbox.py packages/memory/tests/test_start_preview.py -n 2` (bounded with timeout, scratch homes as the commission says)
left: macOS proof of the same on mac-1: `uv run --locked python -m pytest packages/memory/tests/test_typed.py packages/memory/tests/test_snapshot_sandbox.py packages/memory/tests/test_start_preview.py -n 2`
left: five repeats under -n 2 on Windows of the two timed tests: `uv run --locked python -m pytest -n 2 "packages/memory/tests/test_typed.py::test_the_lock_and_sqlites_wait_at_the_open_share_one_deadline" "packages/memory/tests/test_typed.py::test_the_second_tries_lock_waits_only_for_what_is_left"`
owed: `moxi rounds check moxi/fixes-memory-1 B1 --wait` from the lead or the queue; then the finish, queued by the lead
owed: Firefox and WebKit runs and the render set: none is due, since no page changed and memory has no browser tests

All 4 fixes are made, each in its own commit with its file's tests green. The whole memory suite passed at the tip. No fix was left out, so no `moxi rounds fix back` is due. Nothing of this build is left uncommitted.
