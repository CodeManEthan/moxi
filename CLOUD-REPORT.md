# B2 build: start-lines-block (cloud builder)

Branch `claude/cloud-build-slp-b2`, from base `a9fd9aa19d87db055505f0c1fcf971290074dc2d`.
Packages touched: `packages/turns`, and one row with its test and change note in
`packages/fleet`. All five slices are built and pushed.

| Slice | Commit | Subject |
|---|---|---|
| S1 | `e38e0057` | turns: ask every package's start row, listed or not |
| S2 | `4dfe8c8c` | turns: add start.left_out, read with a launch's stamp |
| S3 | `fbe067e8` | turns: put package lines in one block, with facts under them |
| S4 | `a7b9bf03` | turns: give the start list the first claim on the room |
| fix | `659654f1` | turns: sort Line into results' names and pin the row's option |
| S5 | `224fc35d` | turns, fleet: describe the start list as the order, and note the change |

The fix commit mends two things the whole suite found in S1 and S3 after they were
pushed (pushed commits are not amended here): `Line` out of sorted order in `results`'
marked list, and `test_shipped_guards.py` pinning turns' rows without the new option.

## S1: every start row is asked; `listed_only`

- `listeners.plan` gains `Plan.unlisted`: the packages with a `start` row that the list
  does not name, by name, each with its rows that carry no `listed_only`. `entries`,
  `skipped` and `off_list` are as before, so `start_plan`, the start count and
  `moxi doctor turns` give what they gave (they are B12's).
- `_start` asks the list's entries and then `Plan.unlisted`. Files and `run:` programs
  are entries of the list only.
- New row option `listed_only` (a bool; another value refuses the row; on a row that
  names no `start` it is ignored and named in the doctor). fleet's row and turns' own
  row (`moxi_turns.startline:answer`) carry it.
- **What today's row check does with an unknown option** (the brief asked): `_options`
  returns the unknown names, `_rows` turns each into a notice, "this turns doesn't know
  option 'listed_only' (row ...); it is ignored", and the row loads. So an older turns
  goes on asking fleet by the list, and its doctor names the option. It does not refuse
  the row. `tests/test_listeners.py::test_an_unknown_option_is_ignored_and_named` holds
  this at the base.
- The start's size record keeps only the list's entries, as before, so the start
  count's input does not change.
- Tests: new `tests/test_start_unlisted.py` (23); `test_listeners.py` and
  `test_start_sizes.py` changed where they said an unlisted row adds nothing;
  `packages/fleet/tests/test_start.py` pins the row with `listed_only`.
- Checks before the commit: names pass for turns and fleet, ruff pass.
- For the next slice: a start now waits for unlisted rows too, inside the same
  `listen.wait_ms`.

## S2: `start.left_out`

- New key in `settings.toml`, a list of strings, empty as shipped, `read = "use"`, label
  "Packages that say nothing at a start", line "Names whose start text no agent on this
  computer gets, such as machines." It has no group, so it sits behind More after
  `start.limit_chars`.
- `start_text_off(env)` returns the stamp's names and the setting's together. The setting
  is read from the config `env` places at every call (measured here: 1.6 ms a call). A
  config that does not read gives no names and is logged once.
- It may name `launcher`; nothing in turns refuses it. The launcher is not touched.
- Tests: new `tests/test_start_left_out.py` (17); `test_settings.py` lists the key.
- Checks: names pass, ruff pass.

## S3: `Line`, constant lines, the block

- `moxi_turns.Line(text)` in `results`, exported beside `KeptText`.
- **turns' interface is 19 at this base** (the base has 18). The lead notes say B10 took
  19 on main, so at the merge with main this becomes **20**, and
  `tests/test_doctor.py`'s pin and the comment in `module.py` take that number. The line
  packages name whichever number lands.
- Constant lines: `Registry.lines` maps a package to its announced line. A registry of
  the installed group reads the announcements (`modules.installed` and
  `modules.announced`, about 90 ms here) at its first start, on the endpoint's thread
  while the rows run, and keeps them; `row` and "" give none. A registry made from given
  entries has none unless `lines=` is passed. turns' test fence empties the reader, so no
  installed package's line joins a turns test when the line packages land.
- The block: header, `- <name>: <line>`, facts indented by two spaces under their line,
  single line breaks (blank lines in facts are dropped). Listed packages in list order,
  then the others by name. It stands at the first listed package with a line, ahead of
  that package's own text, and last otherwise.
- Lead calls built as written: a listed package's plain text is its own entry, also
  beside a `Line`; only an unlisted package's plain text beside a `Line` is facts.
- Tests: new `tests/test_start_block.py` (25).
- Checks: names pass (one test renamed for MX3), ruff pass.

## S4: the room

`_share_start` in `listeners.py`, with `_by_itself` for step 3.

1. Kept text of an unlisted package is fitted after the listed entries' kept text has
   its room, and stands first in the start.
2. The listed entries are shared by one call of `share_pieces` over the total less what
   step 1 took for unlisted kept text. With no unlisted kept text that is the same call
   as before the change. `share_pieces` itself is not edited.
3. Unlisted own entries share what is left through `share_pieces`; then the lines, whole,
   a prefix of the block's order; then the facts of the lines that are in, through
   `share_pieces`.
4. `[turns: no room for <names>; moxi help NAME shows each]`, last, only when a package
   of step 3 got nothing or lost its line. Its room is taken before step 3 shares, worked
   out by repeating step 3 until the names settle. Where it does not fit it is left out.

- Tests: new `tests/test_start_room.py` (28): a list that names no package, a list like
  the shipped one, a line package in the middle; none, one and several unlisted; every
  total over a range, each asserting the text is within the total and each listed piece
  equals what `share_pieces` gives the list alone; exactly full, one character short,
  less room than the mark needs; an unlisted launcher's kept text; a listed rounds after
  the launcher.
- Checks: names pass, refs pass, ruff pass.

## S5: docs, change notes, the real start

- turns' README (`start.order`, new `start.left_out`, the room, the block), the comment
  over `start.order` in `settings.toml`, turns' and fleet's `CHANGELOG.md`. The rows'
  contract in the `listeners` docstring was changed with each slice's code.
- **The real start**, Linux, in a throwaway home under `/home/checker/scratch` (HOME,
  MOXI_HOME, the XDG folders and MOXI_ANCHOR_HOME all inside it). No harness was started:
  the probe starts the real `moxi_turns.claude_endpoint` process as Claude Code's runner
  starts it, and asks it for the start context as the runner does at SessionStart
  (`/ask/context`, `ready`, source `startup`). One made-up machine was recorded with
  `moxi machines add example-box --reach none --os linux --role check-lane` so that a
  second package has something to say. In a bare home only memory and machines speak;
  comms, notes, directories, the launcher and rounds have nothing to say to a session
  that no launcher started in no project, as before the change.

  With `start.order = []`:

  ```text
  Your machines (moxi machines list). This machine runs Linux. None is a test machine reached from here (role test), so run nothing there unless the user asks.
  - example-box (Linux, roles check-lane): not reached from here

  memory: `moxi memory search "<words>"` searches past sessions in every project (`--project project` for this one). `moxi memory list` lists your own, newest first. `moxi sessions read <session>` shows part of one. Search when the task needs something from an earlier session.
  ```

  With the shipped list the same two texts came, memory first (497 characters both
  times). With `start.order = []` and `start.left_out = ["machines"]` only memory's
  text came (275 characters).

## Tests and checks at the end

- turns, whole suite at `a7b9bf03`, one run, `-n 2`, 815.89 s: 7861 passed, 44 skipped,
  2 failed. Both were mine and are mended in `659654f1`; neither is red at the base.
- turns, whole suite at `224fc35d`: one run, `-n 2`, 816.35 s: 7863 passed, 44 skipped, none failed.
- fleet, whole suite at `224fc35d`: 132 passed.
- The start tests that wait on a time or a process, five times under `-n 2`
  (`test_start_unlisted.py`, `test_start_block.py`, `test_start_room.py`,
  `test_start_left_out.py`, `test_start_sizes.py`, `test_listeners.py`): 202 passed each
  of the five times.
- `moxi-dev check --static` at `224fc35d`: exit 0 (tags, refs, names, ruff, release,
  pronouns, machine, times, reads, starts pass), 235.8 s.
- `moxi-dev check --only lint packages/turns packages/fleet`: sync pass, lint pass.
- No timed test failed on its bound here.
- Not run: the other packages' test files on B2's landing list (38 files). They are the
  lead's and the queue's; my context passed its mark before I could run them as a
  courtesy.

## Decisions the design left open

1. **Where an unlisted package's kept text stands: first in the start.** Weight: small.
   The design says it "takes room before the listed entries" and the test line says
   "whole and first". I put it ahead of every entry, so both readings hold. Its plain
   text stays with the unlisted entries, so an unlisted launcher's kept text and its own
   text are apart. Forecloses nothing.
2. **When the mark does not fit, step 3 shares all that is left.** Weight: medium. The
   design says the mark "is left out too". I read that as only the mark being absent:
   whatever of step 3 still fits arrives. The other reading (nothing of step 3 arrives)
   is one condition in `_share_start`. Forecloses nothing.
3. **One character short can cost more than one line.** Weight: medium, and it follows
   from the design's words, not from a choice of mine. The mark is about 55 characters
   and its room is taken first, so when the last line misses by one character and the
   mark is longer than that line, an earlier line goes too. Shown in
   `test_a_start_that_is_exactly_full_has_everything_and_one_short_loses_the_last_line`.
   For whoever puts Q9.
4. **A listed entry cut at its equal share can leave room that step 3 takes.** Weight:
   small. Today's sharing passes unused room forward only, so a long first entry is cut
   while room after it stays unused; step 3 now uses that room. The listed entries are
   unchanged. Forecloses nothing.
5. **A row's `Line` counts before the package's announced constant**, and a `Line` is
   taken from any package, whatever it announces. Weight: small. The contract check in
   moxi-dev holds the announcement. Forecloses nothing.
6. **A `Line` is read as one line** (runs of white space become one space) and the
   first of several counts. turns does not hold a row's line to 300 characters. Weight:
   small.
7. **A cut line inside the facts is not indented**: `[turns: services cut at N
   characters]` stands at the margin under the package's facts, because `share_pieces`
   writes it and is not edited. Weight: small.
8. **Facts are counted with a two-character separator** where the block uses one line
   break, so each package's facts may get one character less than fits. Weight: small.
9. **The size record holds only the list's entries**, and `Plan.off_list` and
   `start_plan`'s "registers a start row but is not on start.order" stay. Weight: medium
   for a reader: `moxi doctor turns` still warns that an unlisted package "adds no start
   context", which is now false until B12. B12 and B6 own those words.
10. **`start.left_out` is read at every call of `start_text_off`**, not cached. Weight:
    small; 1.6 ms a call here.
11. **A package with a constant line and no `start` row that is on the list** is still
    under `skipped` in `plan` as "registers no start row", while its line is in the
    block. Weight: small; B12's plan names it.
12. **Without the skills** (commit, module-shaping, writing): I followed
    CONTRIBUTING.md for names (keyword-only bools, `env`, `exc`, `_chars`), for sorted
    lists and for the change notes. Messages are a subject and a plain body with
    `[skip ci]` last; no Commit-Check line, since `moxi repo rules` is not here.

No new restriction and no lost capability beyond the design's own (a package left off a
person's list speaks again).

## Switches and deploy steps for the lead

- Switch to record (I could not run `moxi rounds switch`): `turns:start.left_out`, empty
  as shipped. How: `moxi config set turns start.left_out --add NAME`. Needs: operator,
  for any package the operator's own list leaves out on purpose, since that package
  speaks again when this lands. Stage B2.
- Update fleet together with turns.
- At the merge with main: turns' interface 19 becomes 20 (`module.py`,
  `tests/test_doctor.py`, `tests/test_start_block.py`, README, CHANGELOG).

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout. 713 MB with
`.git` (144 MB of it), 34,056 files outside `.git`. Its clone was done before my first
command, so I can't time it; its files are stamped 00:39:48 to 00:39:50 UTC. Read:
`brief-b2-build-1.md` (whole), `base-b2-1.md` (its commission compared with the
brief's, and its copies of the two files below), `b2-lead-brief.md`, `b2-slices.txt`,
`b2-landing-list.md`, `design-v7-b2.md`, `b1-build.md`, `code-facts.md` (section 1),
`lead-notes.md` (the B2 calls and the entries from B10's fixes on). Named and not read:
`versions/design-v7.md` (it is there; the cut for B2 was enough). No file I was sent to
was missing.

**What this session could not do.**
- rounds commands: no claim, next, check, merge-target, finish or switch; the switch is
  written above.
- Test machines: no mini-2, no mac-1. Owed, each from the repository's root at the tip,
  one call per package:
  - Windows and macOS: `uv run --locked python -m pytest packages/turns/tests/test_start_unlisted.py packages/turns/tests/test_start_left_out.py packages/turns/tests/test_start_block.py packages/turns/tests/test_start_room.py packages/turns/tests/test_listeners.py packages/turns/tests/test_start_sizes.py packages/turns/tests/test_settings.py packages/turns/tests/test_shipped_guards.py packages/turns/tests/test_doctor.py -n 2`
  - Windows and macOS: `uv run --locked python -m pytest packages/fleet/tests/test_start.py`
  - Windows and macOS: the real Claude Code start in a throwaway home whose
    `start.order` is `[]` (the lead's).
- The commit step: no `moxi repo rules`, so no Commit-Check line.
- Skills: none; see decision 12.
- The landing-list files of other packages and the cloud check: not run.

**Installed or worked around.**
- uv's `native-tls`, the `checker` user, the certificate copy, tini: 6 s.
- `uv sync --locked` as `checker`: under a minute. uv rebuilt the 28 workspace packages
  at each `uv run` after a change of file owner, a few seconds each time.
- The throwaway home's config went to `~/.config` first, while `MOXI_HOME` puts it under
  `$MOXI_HOME/config/turns`: three probe runs repeated, about 2 minutes.
- Whole-suite runs went detached with a log, since a foreground command ends at 10
  minutes.

**Times (UTC, 2026-12-29).** First command 00:39:52. Last push: S5 at 01:23:06; this report's push follows the token count below, within a minute of it. Test and
check runs took about 42 of the 66 minutes (two whole runs of turns' suite at 13.6 minutes each, the static check 4, lint 3, the names, refs and ruff checks before each commit about 7, the smaller runs and repeats the rest) of the wall time.

**Tokens** (this session's transcript, the one `.jsonl` under `/root/.claude/projects`,
each assistant message id once), taken at 01:44:23 UTC: input_tokens 150, cache_read_input_tokens 15326735, cache_creation_input_tokens 255134, output_tokens 103399, requests 79.

## Hand-in

state: done
left: none
owed: the cloud check at the tip; the changed tests on Windows and macOS and the real Claude Code start on both (commands above); the other packages' landing-list files; the switch `turns:start.left_out` recorded for the operator; interface 19 renumbered to 20 at the merge with main.

All five slices are in, in the commits of the table at the top, with one fix commit
between S4 and S5. Nothing is uncommitted but this report. The builder does not finish:
the lead queues the check and the finish.
