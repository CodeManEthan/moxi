# B1 build: a hand-in keeps what a report owes

Round moxi/starter-cloud-first, stage B1, built in one Claude cloud session on branch
`claude/cloud-build-scf-b1` (the brief's branch is hand-in-keeps-owed), from base
`3508609f1cdcc2f6ed72bd63aaa356d7d7650852`. One slice, S1, in one code commit.

## S1: hand_in.parse keeps what a report owes

**Commit:** `4fc7bc915` (rounds: a hand-in keeps every run a report owes).

**What it built**

- `hand_in.py`. The lines after `state:` are now read item by item (`_items`, `_key_line`):
  - A key may stand under a list mark (`-`, `*`, `+`, `1.`, `1)`), in bold (`**owed:**`,
    `**owed**:`, `__owed:__`) or with a capital (`Owed:`).
  - Each key line is one item, and a key may come more than once.
  - Lines straight under a key line, with no blank line between, are its wrapped text,
    joined with a space. List items there are items of their own, so
    `owed: the far runs:` followed by `- Windows: ...` gives three items.
  - Under an empty key, its list may follow a blank line.
  - A value of `none` (also `None` or `none.`) is nothing and takes no wrapped text.
    `owed: none of the Windows runs were made` is an item.
  - The key lines end at the first line that is none of these: prose after a blank line,
    a heading, or a non-key line straight under a `none`.
  - A fence line breaks wrapped text, the way a blank line does. It is still skipped
    around the block, as before.
  - `state:` reads as before: it must be the first line, bare.
  - `Block` gains `owed_lines` (a tuple of the items). `owed` still holds them joined by
    `; `, as several `owed:` lines were joined before.
  - New `owed_lines(record)`: a record's items, or, for a record written before this
    build, its one `owed` string as one item.
  - `line(record)` names the one item, as before, or says `owed: N, each below` when
    there are several.
- `events.py`: `build.handed_in` lists the new optional field `owed_lines`, and its
  comment says so. An event written before this build lacks it and still reads.
- `showing.py` (`show`), `next_step.py` (`next` and the check brief's hand-in line) and
  `cli.py` (`hand-in`'s own output) print each item on an `owed:` line of its own under
  the hand-in line, when there are several.
- `briefing.py`, `HAND_OFF_LINE`: asks for one `owed:` line per run, or a list under an
  empty `owed:`, and puts prose after a blank line.
- `README.md` (The hand-in) and `CHANGELOG.md`: one entry each.
- Not changed: `finishing.py` (what a build leaves) reads the joined `owed`, so it now gets
  every item. The driver hands in through the same `hand_in.hand_in`.

**Tests** (`packages/rounds/tests/test_hand_in.py`)

New tests:
- `test_every_shape_of_owed_keeps_each_item`, 11 cases:
  - a list under an empty `owed:` holding `- Static check: ...` and a backticked command;
  - a list after a blank line;
  - several `owed:` lines;
  - `- **owed:** ...` and `**Owed**:`;
  - numbered `1. owed:` and `2. Owed:`;
  - `Owed:` wrapped over three lines;
  - a wrapped list item;
  - a command with `a: b` in backticks under a valued `owed:`;
  - `owed: none of the Windows runs were made`;
  - `owed: none` followed by a real item.
- `test_none_or_nothing_owes_nothing_and_takes_no_prose`, 7 cases.
- `test_left_and_files_read_in_the_same_shapes_and_the_state_line_as_before`.
- `test_a_report_with_no_hand_in_section_reads_as_before`.
- `test_owed_lines_reads_a_record_of_each_shape`.
- `test_a_hand_in_of_a_listed_owed_records_each_item_and_show_and_next_name_each`: the
  done-when, end to end through `moxi rounds hand-in`, `show` and `next`.
- `test_a_record_written_before_owed_lines_still_shows`: the event is rewritten without
  the field, and show still reads it.

Changed: `test_every_stop_line_names_the_keys_once_and_build_and_fix_ask_for_the_section`
gains one assertion on the new words. The existing hand-in tests pass unchanged.

**Runs** (this cloud session, Linux, 4 cores, all `-n 2`, each bounded by timeout):

| Run | Result |
|---|---|
| `test_hand_in.py` at the tip | 49 passed |
| rounds' whole plain suite | 12823 passed, 68 failed, 6 skipped (1544.8 s) |
| `test_rule.py` at the base, with my changes stashed | 68 failed, 102 passed |
| rounds' browser tests in Chromium, part 1 (`test_browser_acts`, `_answers`, `_home_feed`, `_home_pins`, `_home_questions`) | 47 passed (137 s) |
| rounds' browser tests in Chromium, part 2 (`test_browser_page`, `_round`, `_rounds`) | 181 passed (543 s) |

- **The 68 failures** are all in `test_rule.py`. They are red at the base too, the same 68,
  so they are not this build's. They fail on a `StopIteration` from a context manager and
  on a refusal's exit (2 where 3 is expected, `test_rule.py:1025`). Another build's report
  in the notes counts the same 68 red at an older base.
- **Static and lint:** `moxi-dev check --static` exited 0 (names, ruff, refs, release,
  pronouns, machine, times, reads and starts all pass). `moxi-dev check --only lint
  packages/rounds` exited 0. `moxi-dev check --only names packages/rounds` exited 0, and
  ruff on the touched files passes.
- **Not needed:** none of the added tests waits on time, a process or a socket, so no five
  repeats are owed. No page's files changed (`web/`, `page.py`, `pagehandlers.py`), so no
  render test is added and no render set is owed.
- **Other packages:** no other package's code or tests read `hand_in`, `build.handed_in`
  or `HAND_OFF_LINE` (I searched for them).

**What a next stage must know:** B4's take-in records through `hand_in.hand_in` and gets
`owed_lines` for free. A reader of a hand-in record should use `hand_in.owed_lines(record)`
rather than split `owed`, which is kept only for old readers.

## Decisions the design left open

1. **The record's shape.** I added the field `owed_lines` (a list) and kept `owed` as the
   joined string. Old events read through `owed_lines()` as one item, and old readers
   (finishing's leave item) keep working.
   - Weight: low. Forecloses nothing.
2. **`left:` and `files:` read the same way.** To the note's question: yes, `left:` lost
   text in the same shapes, `left:` with a capital, bold or listed, wrapped, or a list
   under an empty `left:`. The same reading mends it with no rule of its own.
   - `left` stays one joined string, with no `left_lines`.
   - `files:` is still kept as typed and is never the count.
   - `state:` is unchanged.
   - Weight: low.
3. **Prose straight under a key line.** Prose with no blank line before it is read as the
   key's wrapped text. The notes copy has such a report (`ui-side-panels/b12-build.md`):
   its owed item gains the sentence "The Comms slice is committed at ...".
   - I chose that over a sentence-end guess, so that a wrapped item never loses text (R4).
   - The words of `HAND_OFF_LINE` now ask for prose after a blank line.
   - A value of `none` never takes such a line.
   - Weight: low. It can be tightened later without changing the record.
4. **`none.` with a final full stop, and `None`, count as none.** Weight: low.
5. **A bold key with a qualifier is not read as a key.** An example is
   `- **owed, macOS (mac-1):**`. In the notes copy that shape stands only outside
   Hand-in sections.
   - Weight: low. A later change can add it.
6. **How several items show.** The hand-in line says `owed: N, each below`, and each item
   follows on an indented `owed:` line, in `show`, `next` and the `hand-in` command's own
   output. One item still prints inline as before.
   - Adding the `hand-in` command's output made `cli.py` an extra file, and
     `events.py` had to list the field.
   - Weight: low.
7. **No switch and no deploy step.** No setting was added.

## The cloud session

**The notes copy**

- Where: `/home/user/moxi-notes`, beside the checkout. It is 753M, with 36318 files, and
  was cloned before the session's first command, so I can't tell how long the clone took.
  Its tree was left unchanged.
- Read whole: `cloud-prompt-b1.md`, `brief-b1-build-1.md`, `base-b1-1.md`, `note-b1.md`
  and `slices-b1.txt`.
- Read in part: `design.md` (sections 1, 2, 7 and 13, and the data block's B1 stage, R4,
  S370 and E4) and `lead-notes.md` (grep for B1 and owed).
- Surveyed by a script: the `## Hand-in` sections of 515 reports, to find the real shapes
  of `owed:`.
- Read in part as samples: `ui-side-panels/b12-build.md`, `ui-page-connector/b5-build.md`,
  `loadout-every-harness/b1-build.md`, `ui-professional/b10-build.md`,
  `scratch-age-sweep/b8-build.md`, `schedule-guard/b18-build.md`,
  `launcher-passed-words/b2-build.md`, `flow-driver/b19-build.md` and
  `resource-guard/b2-build.md`.
- Missing: no file I was sent to was missing.
  - The design names `reports/d96-ten-cloud-builds.md` and `cloud-check-switch/design.md`.
    Both are in the copy; I didn't need them.
  - There were no earlier stage reports in the round folder, since B1 is the first stage.
  - The module-shaping and commit skills are not files of the copy. They are not here.

**What this session could not do**

- The rounds commands (claim, next, check, merge-target, finish, switch). There is no
  round store here, and no switch was needed.
- The test machines: no mini-2 (Windows), no mac-1 (macOS) and no `moxi remote run`.
- The commit step's `moxi repo rules` and its Commit-Check trailer. I committed in the
  repo's style with `[skip ci]` instead.
- Skills: module-shaping and commit.
  - Without module-shaping, I followed CONTRIBUTING.md: one new public function
    (`owed_lines`, added to `__all__` in sorted order) and one new optional field.
    No public name was renamed.
- Firefox and WebKit runs, and a render set.

**Installs and workarounds**

- uv's `native-tls`, the checker user, the uv binary, the CA bundle and tini: about 1 min.
- `uv sync --locked`: about 3 min, in the background.
- Playwright wants `chromium-1248`, and Chromium 1243 is preinstalled. I symlinked it
  (with its headless shell and ffmpeg) under `/home/checker/.cache/ms-playwright`: about
  1 min.
- The base's ci/queue ref was gone. The commit was fetched by its id, as the prompt allows.

**Times (UTC, 2026-12-30)**

- First command: 05:19:23. Last push: the report commit, 06:06.
- Test and check runs took about 42 min of about 49 min of wall time:
  - the whole suite, 26 min;
  - browser tests, 11.5 min;
  - static, 3 min;
  - small runs, about 1.5 min.

**Tokens** (this session's transcript, summed once per message id, at 06:04:46 UTC)

| Input | Cache read | Cache creation | Output | Requests |
|---|---|---|---|---|
| 129 | 7,024,780 | 115,266 | 32,606 | 68 |

These figures don't count the turns that wrote this report.

## Hand-in

state: done
left: none
owed:
- Windows run (mini-2), from the repository's root: `uv run --locked python -m pytest -n 2 packages/rounds/tests/test_hand_in.py`
- macOS run (mac-1), from the repository's root: `uv run --locked python -m pytest -n 2 packages/rounds/tests/test_hand_in.py`
- rounds' browser tests in Firefox: `uv run --locked python -m pytest -n 2 -m browser packages/rounds/tests --ui-browser firefox`
- rounds' browser tests in WebKit: `uv run --locked python -m pytest -n 2 -m browser packages/rounds/tests --ui-browser webkit`
- the scoped check at the tip, by the lead or the queue: `moxi rounds check moxi/starter-cloud-first B1 --wait`
- `test_rule.py` is red at the base and at the tip (68 failed, 102 passed); it is not this build's and needs its own fix

S1 is built in `4fc7bc915` on `claude/cloud-build-scf-b1`. Nothing is left uncommitted.
No page changed, so no render set is owed. No setting was added, so there is no switch.
There is no deploy step. The lead queues the finish.
