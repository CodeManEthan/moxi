effort: high

# Report: a Claude turn's end is one release point

Start commit: `114ec17c953c16f4d7a7e6d99c3d2110d7472c38` (on `origin/ci/queue-c61c7d6221e7-800`).
Branch: `claude/cloud-ctt-b1-comms-turn-end-twice`. Build commit: `5b5c03b04`, one commit.

The start commit did none of this: `_turn_ended` had no check for a turn the wait had
already reported. The rule held as given and needed no daemon change.

## What was built, file by file

`packages/comms/src/moxi_comms/adapters/claude_adapter.py`
- `ClaudeAdapter._reported_turn_id` holds the id of the last turn whose end went to
  the daemon. Whichever report comes first sets it, the wait (`_on_result`, `Ended`) or
  the watch (`_turn_ended`, `TurnEnded`), and only with an id that is not None.
- `_end_reported(turn_id)` is True only when `turn_id` is not None and equals the
  remembered id. A missing id on either side never matches, so that end is handled as
  it was before.
- `_settle_reported(hands, handled=...)`, under the lock, settles what is left of a
  turn that was already reported. It settles the boundary digest
  (`shim._settle_awaiting`) and steered digests (`shim.settle_steered`), sends one
  `turn_ended` marked `hand_in_failed` (it carries an owed real boundary, as every such
  frame does), and, when a boundary digest settled, flushes the queue so the next
  digest goes in. With nothing to settle it sends nothing.
- `_turn_ended`: when the event's turn was already reported, it still clears
  `turn_open`, feeds the exit watch, records the headless turn result, clears the
  turn's block, notes `turned` and applies the limit hold (already deduplicated by
  `_hold_armed_turn_id`). Every hand it names then settles through `_settle_reported`.
  It makes no second release point.
- `_on_result` (`Ended`): when its turn was already reported (by the watch, or by
  another digest's wait in the same turn), the hand settles through
  `_settle_reported`. Otherwise nothing changes: a boundary digest calls
  `on_turn_boundary`, and a steered one calls `settle_steered` plus an unmarked
  `_send_turn`.
- `_drop_endpoint` (the endpoint's loss, and `stop`) forgets the remembered id.
- The module docstring (release points, Settling) and the docstrings of `_turn_ended`
  and `_on_result` describe this.

`packages/comms/tests/test_claude_adapter.py`: new tests and helpers (below). The
module docstring gains one bullet, and `import itertools` is added at the top.

`packages/comms/CHANGELOG.md`: one bullet at the top of `## Unreleased`.

The README and docs/adapters.md say nothing this makes untrue, so they are unchanged.
No interface number or version changed.

### Where this differs from the text, and why

- The id is remembered from the watch's report too, not only from `_on_result`. That
  is what covers a turn with two digests: the wait of one digest can come after the
  watch, or after the other digest's wait. `_on_result` checks the same id, so a
  steered digest's wait no longer sends its own unmarked frame once the opening
  digest's wait (or the watch) reported the turn. At the start commit that frame was a
  second release point, even with the watch out of the picture.
- When the opening (boundary) digest settles late, `_settle_reported` flushes the queue
  as a boundary does, so mail released by the first report goes in at once rather than
  waiting for the idle tick. The frame it sends stays marked `hand_in_failed`.

### When an id is missing, and what happens then

`TurnEnded.turn_id` and `Ended.turn_id` are `str | None`. turns' ledger takes the id
the Claude runner sends (Claude Code's own turn id, from its hook events), and the
runner can send none. When either side has no id, the two reports aren't matched, and
that turn's end goes out as at the start commit: a second frame, and a second release
point when the wait reported first. An end with no id also leaves the remembered id as
it is.

### When the remembered id is forgotten (rule 5)

- **The endpoint's loss or replacement:** forgotten in `_drop_endpoint`. A new endpoint
  reports only turns open at its look or later, so no end the old one reported comes
  again. Its turn ids can repeat for other turns, though: the test endpoint numbers
  turns `t1`, `t2` and so on per endpoint. Keeping the id across a loss could hide a
  real end, and forgetting it hides nothing.
- **A new session (`Ready`):** kept. A compaction can come in the middle of a turn, so
  its `Ready` can be read off the watch after the wait has reported the turn and before
  the watch's `TurnEnded`. Forgetting the id there would bring the second release point
  back. Keeping it could hide a real end only if one endpoint gave a later turn the same
  id. That is the same assumption `_hold_armed_turn_id` already makes, which is also
  kept across a `Ready`.
- **A restart:** a new adapter process starts with nothing remembered.

## Tests added (tests/test_claude_adapter.py)

Helpers:
- `Reports` forces the order of a turn's reports. It holds the opening digest's wait,
  a steered digest's wait and the watch's `TurnEnded`, each until the ones named
  before it have returned. `done()` says when all have returned. Since frames are
  recorded as they are sent, the frame count is final at that point and needs no sleep.
- `release_points(frames)` lists the `turn_ended` frames not marked `hand_in_failed`.
- `wake_backoff(rig)` has the daemon's back-off releases read the rig's clock now.
  Moving the clock wakes nothing.

Tests:
- a. `test_a_turn_end_heard_from_the_wait_and_the_watch_is_one_release_point[wait|watch]`:
  one `turn_ended`, and the digest handled, in both orders.
- b. `test_the_message_of_a_turn_the_person_stopped_waits_for_the_next_turn_end[wait|watch × ran_s 1|30]`:
  after `end_turn("aborted")` there is one release point, and the message is named
  unhandled once. It doesn't go in again at once (a bounded 1 s wait). It doesn't go in
  when its back-off ends either: the rig clock moves past
  `UNHANDLED_BACKOFF_START_S`, the back-off loop is woken, and a bounded 1 s wait
  follows. Its row is still `waiting`, and it goes in after the person's next turn
  ends.
- c. `test_a_turn_with_two_digests_settles_each_once_at_one_release_point[<6 orders>]`:
  one opening digest and one steered interrupt digest, in every order of the two waits
  and the watch. Both messages are handled, each once, none unhandled, one release
  point, nothing handed in again.
- d. `test_the_end_of_the_turn_after_one_the_wait_reported_is_reported`: two digest
  turns in a row, each ended wait first, give two release points with both digests
  handled. A person's own turn after them (watch only) gives a third.
- e. `test_a_turn_end_still_under_way_is_not_sent_again_by_the_tick` and
  `test_a_waits_ended_frame_never_reports_a_failed_hand_in` are unchanged and pass.

No count in an existing test was loosened. The only waits in the new tests are the two
bounded 1 s `wait_until` checks in b, which show that something does not happen.
Nothing in the new tests depends on Linux.

### The new tests at the start commit (the start commit's adapter, the new tests)

```
FAILED ...test_the_message_of_a_turn_the_person_stopped_waits_for_the_next_turn_end[wait-1]
FAILED ...test_a_turn_end_heard_from_the_wait_and_the_watch_is_one_release_point[wait]
FAILED ...test_a_turn_with_two_digests_settles_each_once_at_one_release_point[opening-steered-watch]
FAILED ...test_the_message_of_a_turn_the_person_stopped_waits_for_the_next_turn_end[wait-30]
FAILED ...test_a_turn_with_two_digests_settles_each_once_at_one_release_point[opening-watch-steered]
FAILED ...test_a_turn_with_two_digests_settles_each_once_at_one_release_point[steered-opening-watch]
FAILED ...test_a_turn_with_two_digests_settles_each_once_at_one_release_point[steered-watch-opening]
FAILED ...test_the_end_of_the_turn_after_one_the_wait_reported_is_reported
8 failed, 5 passed
```

Every case where a wait reports before the watch fails. The watch-first cases pass. The
wait-first a and b cases alone, five runs under `-n 2` at the start commit:
`3 failed, 1 passed` in each of the five. The one pass is a[watch], which the `-k`
filter also matched because the test's name contains "wait".

## Suites run (umask 022, as an unprivileged user, UV_PYTHON=3.12)

| run | result | wall |
|---|---|---|
| new tests plus the two named existing ones, `-n 2`, five times | 15 passed ×5 | 8.2–8.6 s each |
| `tests/test_claude_adapter.py`, `-n 4` (final tree) | 93 passed | 23.7 s |
| whole packages/comms suite, `-n 4` | 7003 passed, 54 skipped, 2 failed | 406 s |
| `moxi-dev check --static` (repo root) | exit 0: every step passes | 313 s |
| `moxi-dev check --only lint` (repo root) | exit 1: comms clean; fails only in moxi-dev | ~100 s |

### Failures, and their causes (both are this sandbox's)

- `tests/test_mcp_launch.py::test_the_contributor_and_listener_import_light`
  (a `timed` test) measured an import time of 11.1–11.6 ms against its 10 ms bound. Run
  alone it fails the same way with the start commit's adapter (10.7 ms), so this
  machine is too slow for it; nothing in this change touches those imports.
- `tests/test_page_messages.py::test_no_connection_stays_open_after_the_read_answers`:
  psutil's `open_files` met the suite's own output file, which I had redirected into a
  directory the test user can't read (`PermissionError`). Run alone with output
  somewhere readable, it passes.
- Lint: deptry's `_wmi` finding in `packages/moxi-dev/tests/test_kit.py`, known from
  earlier runs. Nothing in comms.

The 54 skips are the suite's own platform, browser and tier skips.

## The scan

The output of `moxi publishing scan --ci --rev HEAD --from 114ec17c9... .` is appended
below the line at the end of this file, after the report commit.

## Decisions the text left open

- The id is remembered from either report, not only `_on_result` (minor; forecloses
  nothing). Reason above.
- The remembered id is forgotten at the endpoint's loss and kept across a `Ready`
  (minor; forecloses nothing). Reason above. If Claude turn ids could repeat within one
  endpoint, the change would be to forget it at a `Ready` read while no turn is open.
- A boundary digest that settles late flushes the queue (minor). This is the same
  hand-in a boundary makes. No release point is made.

## For the lead

- No deploy step: no config, setting or store migration.
- Owed on Windows and macOS: `packages/comms/tests/test_claude_adapter.py`.
- The commit messages carry `[skip ci]` and no session line. The second commit (this
  report) is to be dropped.

---

Scan (`moxi publishing scan --ci --rev HEAD --from 114ec17c953c16f4d7a7e6d99c3d2110d7472c38 .`): exit 0, no findings (its only output was uv's own deprecation warnings about the sandbox's TLS setting). Re-run after this amend: exit 0. My own read of `git diff 114ec17c9..HEAD` and both messages: no home path, machine or user name, token or key.
