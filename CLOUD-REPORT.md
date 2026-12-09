# Cloud report: a queued run stopped by its run limit

## Start commit

`05a4c2844034c7d5d476cbeb483ab7aa6ae283c7` ("Merge branch 'home-questions-row'"). It was present after fetching the `ci/*` branches. Branch: `claude/cloud-cp-b2-run-limit-settle`. Build commit: `d26ecfb1e47b2dcdc92370ac48d2c3ff174c2808`.

## What was built

The settle table is `settle()` in `packages/launcher/src/moxi_launcher/tick.py`. The queued run's waiter (`tick.py`, around line 2876) and the tick's reap both call it with the launch row.

- **`packages/launcher/src/moxi_launcher/run_limit.py`**
  - New `reached(harness, session_ids) -> bool | None`. It asks turns' `run_limit_reached` about each session id, skipping duplicates and empty ids.
    - True if any answer is True.
    - False only if every answer is False.
    - Otherwise None: turns is missing, the function is missing, there is no id, a call raises, or an answer is None.
  - Added it to `__all__` and gave it a docstring line.
- **`packages/launcher/src/moxi_launcher/tick.py`**
  - New constant `RUN_LIMIT = "run-limit"` for the new end cause and reason.
  - `run_limit` is added to the package import.
  - New helpers:
    - `_run_limited(job, row)`: `run_limit.is_limited(row.values)`, falling back to the job's settings when no row is known.
    - `_session_ids(conn, row)`: the row's `session_id`, its `newest_session_id`, and every id in `store.session_ids()` for the launch.
  - In `settle()`:
    - **The question to turns.** It is asked only for an agent job whose launch set a run limit. `limit_refused` is true when the answer is not False, so None counts as a refusal.
    - **Done row.** A hand-off of `state: done` is still `done`, at any of its existing places. When the run limit refused (or turns can't tell), the tell becomes "ended done: the run limit stopped it after it said it was done." For None it reads "ended done: it said it was done, and turns can't tell whether its run limit stopped it after."
    - **Completed-turn done row.** This row (the agent's status-0 row) now skips a refused run that wrote no hand-off.
    - **Usage cut-off row.** It now also requires that the turn did not complete. For any run without a refusal, a completed turn has already settled `done` above, so this changes nothing for them.
    - **New row.** After the cut-off row and before the final exit row: a refused run with no hand-off becomes `failed` `run-limit`. It is told through the same `notices()` path as other failures, with the held-behind chain and the run log.
    - **Recorded answer.** When a refusal (or None) was counted, the run's `end` records `"run-limit": "refused" | "unknown"`.
  - The module docstring's outcome list is updated.
- **`packages/launcher/README.md`**: the waiter's outcome paragraph now describes the run-limit rows.
- **`packages/launcher/CHANGELOG.md`**: a new Unreleased entry. The launcher's version is not bumped, because the other Unreleased entries don't bump it either.
- **`packages/launcher/tests/test_tick_run_limit.py`**: the new tests, listed below.

## Tests added and the row each one proves

All of these fake turns by monkeypatching `run_limit._turns`; no harness is started. The launch row records `run_limit_calls=40`.

| Test | Row it proves |
|---|---|
| `test_off_branch_comes_first` | off-branch (unchanged) |
| `test_removed_by_hand_stays_removed` | `queue remove --end` gives removed |
| `test_a_run_with_no_end_written_is_lost` | no end written gives continuing, lost |
| `test_a_blocked_hand_off_fails_blocked` | blocked |
| `test_a_wrap_up_the_queue_asked_for_is_not_a_self_hand_off` | queue-asked wrap-up: continuing, not counted, even after 2 unasked hand-offs |
| `test_a_run_limit_stop_that_hands_off_counts_toward_the_loop` | a run-limit stop with `state: left` is a self hand-off; the third in a row fails `hand-off-loop` |
| `test_a_run_limit_stop_that_hands_off_once_continues` | a self hand-off continues |
| `test_a_cut_off_with_no_hand_off_stays_a_cut_off` | non-zero with usage at its limit stays a cut-off even with a refusal |
| `test_done_after_a_refusal_is_done_and_told` | NEW: refusal + `state: done` gives done, with the told text |
| `test_a_refusal_with_no_hand_off_fails_run_limit_and_is_told[0,1]` | NEW: refusal + no hand-off gives failed `run-limit`, told, at status 0 and 1 |
| `test_a_none_answer_counts_as_a_refusal` | None answer gives failed `run-limit` |
| `test_turns_missing_counts_as_a_refusal` | turns absent counts as None |
| `test_a_none_answer_with_state_done_is_done` | None + `state: done` gives done, told |
| `test_a_session_id_learned_after_the_launch_is_asked_too` | the refusal is found on a later session id |
| `test_status_0_with_no_refusal_is_done` | status 0 gives done (unchanged) |
| `test_non_zero_with_no_refusal_fails_with_its_exit` | non-zero gives failed `exit <n>` (unchanged) |
| `test_a_launch_with_no_run_limit_never_asks_turns` | turns is asked only for a limited launch |
| `test_reached_reads_every_session_id` (4 cases) | `run_limit.reached` combines answers |
| `test_reached_is_none_with_no_session_id_or_a_turns_that_raises` | `reached` returns None |

## Suites run

All runs were as user `builder`, not root.

- **New file:** 23 passed.
- **Launcher package, whole suite** (`uv run --locked pytest -q -n 4`, bounded by `timeout 1500`): **7540 passed, 1 skipped, 0 failed**, 110 s wall time. The one warning is an existing `PytestReturnNotNoneWarning` in `test_relaunch.py::test_env`.
- **`moxi-dev check --static`** over the whole repository: every step passed (tags, refs, names, ruff, renames, release, pronouns, machine, times), exit 0, about 207 s.
- **turns:** not touched, so its suite was not run.

## Failures and causes

There were no product failures. Sandbox notes:

- `uv` lives under `/root/.local/bin` and the proxy's CA bundle under `/root/.ccr`, and the `builder` user can read neither. I copied both to readable places (`/usr/local/bin/uv` and a CA copy passed as `SSL_CERT_FILE`).
- While I wrote the new tests, four assertions failed because the tick relaunches a job it has just made continuing. They now read the job's `ended` event instead. This was a mistake in the test, not a product bug.

## Item 2 (L1 refusals at queue add and presets set rotation)

These are **already on main**, so I added nothing:

- `queue.py` line ~672 calls `run_limit.refuse` for each typed row at add.
- `rotation.py`'s `run_limit_unreachable` refuses the preset at `presets set rotation`.
- The CHANGELOG's existing Unreleased entry lists both.

## Decisions the design left open

1. **Minor.** Where the done-after-refusal row sits. The code already had a `state: done` row *before* the usage cut-off row. The design's table places the new done row after the cut-off row, but its outcome is the same as the existing row, so I kept the existing row's place and only changed the tell. A refused run with `state: done` that also ended non-zero at a usage limit is therefore `done`, as before, not a cut-off. This forecloses nothing.
2. **Minor.** How the done-after-refusal end is told. It goes through the ordinary done path, so with `--notify-on failed` it goes to the queue owner alone, like any done end. If the lead wants it always told to the notify name, that is a one-line change (`owner_alone`).
3. **Minor.** For a None answer with `state: done`, the tell is worded as unknown ("turns can't tell whether its run limit stopped it after") rather than claiming the limit stopped it.
4. **Minor.** Which session ids turns is asked about: every id the launch was known by (row, newest, and the `session_ids` table). Any True answer is a refusal. If no id is known at all, the answer is None.
5. **Minor.** I added the recorded `end["run-limit"]` field (`refused` / `unknown`) for diagnosis. Nothing reads it.
6. **Minor.** With a refusal and a `state: left` hand-off whose turn did *not* complete (and was not reported as an error), the run falls through to the exit rows, exactly as before. The new rows handle only "no hand-off".

## Before the local checks

- **Codex session ids.** A limited Codex queued run whose launch has no session id recorded gets a None answer, so with no hand-off it fails `run-limit`. That is correct per the design ("None counts as true"). But the live proof should confirm that headless Codex runs record their session id (row or `session_ids`) so that turns' True/False can actually be read.
- **Default unchanged.** Moxi still ships with no run limit turned on: both rows stay 0 by default, so no default queued run ever asks turns.
- **Commit message order.** The build commit's message ends with the attribution trailer and then `[skip ci]` as its very last line.
