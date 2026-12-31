# Build report: rounds ideas, stage B1 (cloud session)

Built in a cloud sandbox on the branch `claude/cloud-build-ide-b1`, from the base
f621d796121235551e8f5f9aa79fc283b11cc64b. It stands in for b1-build.md in the round
folder, which this session can't write. All three slices are built, each in one commit.
The machine for every run below is this cloud sandbox: Linux, 4 cores, Python 3.12,
tests run as a non-root user under tini.

## Before the first edit: what ruling.py and pointers.py take today

- `pointers.py` takes five shapes, checking the shape only: `comms:<digits>`;
  `<8 or more hex digits>@<UTC time>` (to the minute or the second); an `https://` URL;
  `file:<path>#<anchor>`; and `page:<page>/<act id>@<UTC time to the second>`, with an
  act id of 8 to 64 letters, digits, `_` and `-`.
- `ruling.rule` refuses a ruling with no pointer or one of no known shape
  (`has_a_pointer`). A ruling given with `--text` also needs the person's words: read
  from the message for a `comms:` pointer (`heard.of_message`, `said_from = message`),
  otherwise `--said`, marked `said_from = typed`.
- So the go's pointer is always one of those shapes: `--record`, else
  `<session>@<time>` where the session id is hex (8 or more digits), else
  `page:rounds/<act id>@<time>` with an act id from `acts.new_act()` (16 hex digits).
  A Claude Code session id is a UUID with dashes, so it never fits the session shape
  and takes the page shape. That is as the design says ("a session whose id has
  another shape").

## S1: the idea in the log (commit 616230897)

What it built:
- `state.py`: the status `IDEA`, the helper `state.ended(status)` (true for closed and
  dropped only), and three new fields of `State`: `idea` (whose: person or agent),
  `notes` (the `idea.noted` events, oldest first) and `started` (the go's event).
  `round.opened` with `idea` folds to `IDEA`. `round.started` opens an idea with the
  flow and steps it recorded; it changes nothing on a round that is no idea, or on a
  second go.
- `events.py`, all in one place, right after `round.opened`: the fields `idea` and
  `whose` of `round.opened`; `idea.noted`, `idea.later` and `round.started`; and
  `go.tried` and `go.told` with the fields from section 1's table. Nothing writes
  `idea.later`, `go.tried` or `go.told` yet.
- `opening.py`: `open_round(..., idea=WHOSE, entries=...)` opens an idea with its first
  note in the same append. It skips the checklist and small fixes gates and refuses
  `--checklist`, `--broken`, `--proof`, `--asked` and a group beside it, naming
  `moxi rounds go`. A round that is already an idea is not opened again, and the
  refusal names the go.
- `write.py`: the write gate, which goes by event type and runs with the other gates:
  - `ON_IDEA` lists the types an idea takes: notes, put-off, go, `go.tried`, ruling,
    tags, lead, finished line and drop.
  - `record(..., writes=TYPES)` declares a verb's types up front. A verb with an act
    that declares nothing is refused before its act.
  - The entries are checked against the same set before the append.
  - A question gets its own words: "put it in the idea's next thing to settle, or say
    go first". Every other write gets "say go first: moxi rounds go NAME".
- `ruling.py`, one line: `rule` declares `writes=("ruling.recorded",)` (named below as a
  file beyond the 17).
- `index.py`: the item kind `index.IDEA` (`ideas.item`), no `STEP` item for an idea,
  and `DERIVED` 53 to 54.
- `board.py`: the act words for the new types, with `round.started` as "go recorded".
  `EVENT_STEPS` has rows for the five new types, and the strip's `closed` asks
  `states.ended`.
- `ideas.py` (new): `item`.

Tests, all new in `tests/test_ideas.py` except where named:
- `test_only_a_closed_or_dropped_round_has_ended`
- `test_an_idea_folds_to_its_status_with_its_notes_and_its_go_opens_it`
- `test_an_idea_opens_with_its_first_note_in_the_same_append`
- `test_an_idea_opens_past_the_gates_of_starting_work` (checklist, grouped)
- `test_an_idea_takes_the_gates_flags_only_at_its_go`
- `test_an_idea_is_not_opened_again_and_the_refusal_names_the_go`
- `test_whose_is_a_person_or_an_agent`
- `test_a_write_an_idea_takes_goes_in`
- `test_every_other_write_on_an_idea_is_refused_naming_the_go`
- `test_a_verb_whose_act_runs_first_is_refused_before_its_act`: a bare act, and
  `freezing.freeze`, which writes its version file before its event. No `versions/`
  folder is left.
- `test_a_verb_that_names_its_types_runs_its_act_when_they_are_an_ideas`
- `test_a_question_on_an_idea_is_refused_with_its_own_words`
- `test_an_idea_never_closes_itself`
- `test_the_index_keeps_an_ideas_entry_and_status_and_no_step`
- `test_a_round_that_is_no_idea_has_no_ideas_item`
- `test_the_types_of_asking_for_a_worker_and_telling_are_declared_with_their_fields`
- `test_events.py::test_the_types_are_the_ones_a_log_holds`: the five types added.

Older assertions changed:
- `test_events.py::test_an_unknown_type_is_refused` used `round.started` as its example
  of a type that doesn't exist. It now uses `round.begun`.
- `test_references.py` pins `index.DERIVED == 54`.
- `test_state.py::NOT_APPLIED_HERE` leaves out `idea.noted` and `round.started`, which
  change the state.

Runs:
- `test_ideas`, `test_board`, `test_open`, `test_write`, `test_fold`, `test_state`,
  `test_index`, `test_rebuild`, `test_small_fixes`, `test_drop`, `test_references`,
  `test_leads`, `test_checklist_marks`, `test_events`, `test_closing`, `test_list` and
  `test_show` at -n 2: **1371 passed**.
- `test_keep_sorted`, `test_changelog` and `test_contract`: 6 passed.
- `moxi-dev check --only names`, `ruff`, `refs`, `pronouns`, `machine` and `times` on
  packages/rounds: all pass.

For the next slice: `ideas.py` is there for the helper. `opening.open_round` takes
`entries` for the first note.

## S2: moxi rounds idea, the drop of an idea, the bare go (commit 46b463bd5)

What it built:
- `ideas.py`:
  - `Words` (said, record, typed) and `pointer`. The order is: `--record`; a door's
    act, `page:<door>/<act>@<time>`, there for the app (B5); the session above the
    command when its id is hex; else `page:rounds/<act>@<time>`.
  - `words` reads a `comms:` message's words, and then they are not typed. It keeps
    the given words, typed, when the message can't be read or carries none. With no
    words at all, it refuses and writes nothing.
  - `note` opens the idea with its first note, or adds one. `--asked` makes it the
    agent's idea and needs the person's words beside it.
  - `drop` keeps the words as a note, then drops the idea as the operator's drop
    (`dropping.drop`).
  - `go` records `ruling.recorded` (C<n>, of substance, every stage, with `said` and
    `said_from`) and `round.started` in one append. `round.started` carries the
    project's flow and steps at that moment, `marked`, the small fixes fields, and the
    go's own pointer as `asked` where the flow has no design step and the project keeps
    small fixes on its list. When the marks step the round up, a `flow.changed` comes
    after the go in the same append.
  - A second go writes nothing and gives the same answer.
  - `went_lines` gives the answer. It never says "started".
- `opening.py`: `starting_unmet` holds the gates of starting work (checklist marks, step
  up, small fixes) for both open and go. Each fix names the command given, so go's
  refusals name `moxi rounds go NAME --said TEXT` with the missing flag, never `open`.
- `write.py`: an idea's types are held only up to `round.started` in the same append
  (`GO`).
- `cli.py`:
  - `idea ROUND [--description] (--said | --record) [--asked] [--so-far] [--next]`
  - `go ROUND (--said | --record) [--checklist] [--broken --proof]`
  - `drop ROUND --said TEXT [--record PTR]`, for an idea only.

The answer of the bare go, as tested:

```text
Go is recorded: proj-a/voice-package. Nobody is on it yet.
Next: take the design in this session: moxi rounds claim proj-a/voice-package --step design
What the design needs: moxi rounds next proj-a/voice-package
```

For a flow whose first step belongs to a stage (fix, track), the second line reads
`Next: its first step, build, is a stage's: what it needs: moxi rounds next NAME`.

Tests (`tests/test_ideas.py`):
- `test_the_words_alone_are_enough_in_a_session_at_a_terminal_and_with_any_id`, in
  three cases:
  - a hex session id gives a `<session>@<time>` pointer;
  - no session (the person's own terminal) gives `page:rounds/...`;
  - a UUID session id gives `page:rounds/...`.

  In each case `idea` and `go` both pass.
- `test_a_pointer_given_stands_beside_the_words`
- `test_the_words_are_required_and_nothing_is_written_without_them`
- `test_words_read_from_a_message_are_not_typed`
- `test_a_message_that_cant_be_read_keeps_the_words_given_typed`
- `test_a_pointer_of_no_shape_is_refused`
- `test_an_idea_is_written_with_the_persons_words`
- `test_an_agents_own_idea_needs_what_it_asked_and_the_persons_answer`
- `test_a_second_mention_adds_a_note_and_the_newest_stands`
- `test_an_idea_without_its_line_at_its_first_mention_is_refused`
- `test_a_round_that_is_no_idea_takes_no_note`
- `test_an_idea_is_dropped_with_the_persons_words`
- `test_said_drops_only_an_idea`
- `test_the_go_is_recorded_as_a_ruling_and_round_started`
- `test_a_second_go_gives_the_same_answer_and_writes_nothing`
- `test_a_go_takes_what_the_projects_checklist_asks_and_names_the_go`
- `test_a_project_that_keeps_small_fixes_on_its_list_never_refuses_the_go`
- `test_a_go_with_broken_takes_its_proof`
- `test_a_go_on_a_round_that_is_no_idea_is_refused`
- `test_after_the_go_the_round_takes_every_write`

Runs:
- `test_ideas`, `test_drop`, `test_open`, `test_skill`, `test_module`, `test_contract`,
  `test_api`, `test_write`, `test_pointers`, `test_small_fixes`, `test_events`,
  `test_state`, `test_board` and `test_page_drop` at -n 2: **1105 passed, 2 skipped**.
- After the refactor of `opening.py`, the open, small fixes, checklist and track-flow
  tests: 353 passed.
- names, ruff, refs, pronouns, machine, times and starts all pass. The times step found
  three pointer stamps in `ideas.py`. Each now carries
  `noqa: MX7 -- a stored pointer, no shown time`.

For the next slice: the index item carries the idea's description too (added in S3).

## S3: the readers, README and CHANGELOG (commit a7eaa2eab)

What it built, reader by reader against section 13's table:
- `listing.py:331`: an idea is in neither the open nor the ended listing. "Is it
  over?" is now asked of `states.ended`. `rounds(..., ideas=True)` lists the ideas from
  the index's item, with no log read, and `list --ideas` prints them. `--ideas` with
  `--closed` is refused. `api.py` and `connector.py` go through `listing.py`, so other
  modules' `rounds()` and the app's `list_rounds` leave an idea out without a change.
- `board.py:1209`: done in S1 (`states.ended`). An idea has no build, so no card comes
  of it.
- `pagehandlers.py:989`: one place. Only an ended round goes among the closed rounds,
  and an idea is skipped.
- `showing.py`:
  - `show` gives the data key `idea`, with whose it is and its notes. An idea is at no
    step and has no close conditions.
  - The text prints its entry: the newest words with their pointer and whether they
    were typed, how far it got, what's next, the number of earlier notes, and the go.
  - The history prints `round.started` as "go recorded" (`HISTORY_WORDS`).
- `next_step.py`: `read` and `next_line` for an idea say "an idea, nobody works on it.
  Next to settle: ... When the person says build it: moxi rounds go NAME", in place of
  a step or "the round is closed".
- Left unchanged, as the table says: `showing.py:556`, `next_step.py:1009`,
  `next_step.py:1250`, `step_launch.py`, `levels.py`, `cloud_check.py`, `small_fixes.py`
  and `start_lines.py`. `reaching.py`, `export.py`, `later.py`, `needs.py` and
  `connector.py:1214` are B3's and B5's.
- `README.md`: rows in the command table for `idea`, `go`, `list --ideas` and
  `drop --said`, a section "Ideas", and a line under Pointers.
- `CHANGELOG.md`: one entry under Unreleased, with the install note (below).

Tests (`tests/test_ideas.py`):
- `test_list_ideas_shows_an_idea_and_the_open_and_ended_lists_do_not`
- `test_list_ideas_says_when_there_is_none_and_takes_no_closed`
- `test_an_idea_that_had_its_go_is_an_open_round`
- `test_show_prints_the_entry_and_no_step`
- `test_the_history_prints_the_go_as_go_recorded`
- `test_next_says_an_idea_has_nobody_on_it_and_names_the_go`
- `test_the_board_makes_no_card_of_an_idea_and_the_page_no_closed_round`, through the
  page's app with `page_kit`'s board. It ran here and was not skipped.

Older assertion changed: `test_show.py::test_a_round_just_opened_is_shown_with_what_it_is_for_and_its_flow`
pins the order of `show`'s data keys. `idea` now stands after `status`, and the
compared slice grew from 29 keys to 30.

Runs:
- `test_ideas`, `test_list`, `test_show`, `test_next`, `test_page`, `test_page_gather`,
  `test_page_gather_work`, `test_board`, `test_changelog`, `test_keep_sorted`,
  `test_skill`, `test_module`, `test_connector_rounds`, `test_api`, `test_ready_list`
  and `test_start_lines` at -n 2: 868 passed, 2 skipped and 1 failed, the `test_show`
  key pin above. After that fix, `test_show`: 53 passed.
- The checks on packages/rounds: names, ruff, refs, pronouns, machine, times and starts
  pass. `moxi-dev check --only lint packages/rounds` passes (import contracts kept,
  deptry clean).
- `moxi-dev check --static` passes, exit 0. It ran against the local `main`, which is
  older than the base, so it read more than this build.
- No new render test: the rounds page already has render tests
  (`test_browser_rounds.py`, `test_browser_page.py`). The change keeps an idea off the
  page; the page's own list of ideas is B9's.

## The whole suite

The whole of packages/rounds ran once, at the tip of S3 (a7eaa2eab), in one run at
-n 2 with no browser tests, started detached as the cloud prompt says: **69 failed,
13529 passed, 7 skipped, in 2662 s**.
- 68 failures are in `test_rule.py`, red at the base as well (below).
- 1 was this build's: `test_log.py::test_an_event_the_check_refuses_is_not_written`
  used `round.started` as its example of a type that doesn't exist. It now uses
  `round.begun`, in a commit of its own (b975dd283), the one older assertion changed
  after the slices. `test_log.py` then passed, 47 tests.

So, beside the red that predates it, the suite is green with this build.

Red at the base as well: `tests/test_rule.py` has 68 failures at
f621d796121235551e8f5f9aa79fc283b11cc64b with nothing of this build in the tree
(`68 failed, 102 passed`, the same count with the build). They come from `rule ... Q1`
answers, where argparse says `unrecognized arguments: Q1`. This build changes nothing
there.

## Decisions the design left open

1. **Where `ended` lives.** The design names `states.ended(status)`. rounds has no
   `states.py`, and `state` is imported as `states` throughout, so it is
   `state.ended`, read as `states.ended`. Weight: minor. Forecloses nothing.
2. **How the write gate knows a verb's types before its act.** The design says it goes
   by event type and runs with the other gates. `write.record` gained
   `writes=TYPES`: on an idea, a verb with an act that declares nothing is refused
   before its act, and every verb's entries are checked against `ON_IDEA` before the
   append. Of the verbs an idea takes, only `rule` has an act, so `ruling.py` declares
   its type. Weight: minor. Forecloses nothing: a later verb that should work on an
   idea declares its types.
3. **`ON_IDEA` holds `ruling.tagged` and `go.tried` beside the design's list.**
   `ruling.tagged` because tags are a ruling's. `go.tried` because B2 writes it in the
   go's own append. Weight: minor.
4. **The drop of an idea is two writes.** The person's words go into a note, then
   `dropping.drop` runs as the operator's drop with their pointer. `round.dropped` has
   no field for words, and adding one would open a second place in `events.py`.
   Weight: minor. A drop stopped between the two leaves a note and an idea; run again,
   it drops.
5. **The ruling's sentence.** The go's ruling reads `Go: <the idea's line>`, of
   substance, for every stage. The design gives no sentence. Weight: minor.
6. **No `STEP` item for an idea in the index.** An idea is at no step until its go, so
   no reader of the index sees a design step due. Weight: minor.
7. **`go`'s fixes for a step-up that is none still name `open --flow`**, as the
   opening's own refusal does. go takes no `--flow`. This only happens where the config
   has no `full` flow. Weight: minor. Question for the lead: should go take `--flow`?
8. **The small fixes readers** (`small_fixes.broken_of` and `asked_of`, the listing's
   `broken` and `asked`) read the opening event. A go's `broken`, `proof` and `asked`
   are recorded on `round.started` and are not shown by those readers yet. That is a
   gap for the lead: nothing in B1's table names those readers.

## Files beyond the 17, and why

- `src/moxi_rounds/ruling.py`: one line, `writes=("ruling.recorded",)`, so a ruling
  passes the write gate on an idea before its act (decision 2).
- `tests/test_state.py`: pins `state._HANDLERS` against the types it applies.
- `tests/test_show.py`: pins `show`'s data keys.

## Install note, for the lead

After this lands, restart any server that keeps running, such as the connector or the
ui shell, and update rounds on every other machine. Until then they show an idea as an
open round at its design step. It is in the CHANGELOG. `index.DERIVED` went up, so rows
an older rounds wrote are made again on the first read. No config, preset or migration
step is owed. No switch was added.

## The cloud session

- **The notes copy:**
  - It was at `/home/user/moxi-notes`, beside the checkout: 828M and 39,347 files (git's
    count and the file count agree). The clone was there when the session began, so
    its time can't be told.
  - Read, in `notes/designs/ideas/`: `cloud-prompt-b1.md`, `brief-b1-build-1.md`,
    `note-b1.md`, `fold-v3.md`, `fold-v4.md`, `base-b1-1.md`, `lead-notes.md` and
    `design.md` (sections 1, 2, 4 to its end, 12 and 13).
  - The brief also names files on the lead's machine: the scratch folder, the worktree
    and the round store. They aren't in the copy and weren't needed. Every file the
    brief and design named inside the round folder was there. No earlier build report
    (`b1-build.md`) existed.
- **What this session could not do that a builder on the lead's computer does:**
  - It ran none of the rounds commands (claim, next, check, merge-target, finish,
    switch).
  - It had no Windows or macOS test machine (mini-2, mac-1) and no moxi remote run.
  - It made no Firefox or WebKit runs, and no render set.
  - It didn't use the commit skill or `moxi repo rules`. Commits use the repo's style
    with `[skip ci]`.
  - The module-shaping and commit skills aren't here. CONTRIBUTING.md was read
    instead: the new public names follow its rules (keyword-only bools, `--so-far`,
    no shown times). The new constants are `ideas.PERSON`, `ideas.AGENT` and
    `ideas.DOOR`, and the new verbs are `idea` and `go`.
- **Installed or worked around:**
  - uv's native-tls setting, the `checker` user, uv and the CA bundle copied, tini from
    apt, and the Playwright Chromium symlink: about 2 minutes all told.
  - The first baseline run of the whole rounds suite was stopped at 11% after 6 minutes
    (by its own pid), so the targeted runs weren't blocked. Reds were then checked at
    the base file by file, with `git stash`.
- **Times (UTC):** first command 10:16:54. The first push, slice 1, was at 10:37. The
  last push is the report's, at about 11:48. About 20 minutes of the wall time went to targeted test
  and check runs, and about 55 to the whole-suite run.
- **Tokens:** taken at 11:48 UTC from this session's transcript, once per message id: input_tokens 312, cache_read_input_tokens 32925291, cache_creation_input_tokens 287195, output_tokens 105827, requests 163.

## Hand-in

state: done
owed: the browser tests of packages/rounds in Chromium, not run here for want of context (the session passed 250k tokens), in parts: uv run --locked python -m pytest packages/rounds -m browser -n 2 (give it at least 1,200 s, or split by file: test_browser_page.py, test_browser_rounds.py, test_browser_round.py, test_browser_acts.py, test_browser_answers.py, test_browser_home_feed.py, test_browser_home_pins.py, test_browser_home_questions.py)
owed: Firefox and WebKit runs of the same browser tests, on the lead's computer
owed: a Windows run on mini-2: uv run --locked python -m pytest packages/rounds/tests/test_ideas.py packages/rounds/tests/test_events.py packages/rounds/tests/test_references.py packages/rounds/tests/test_state.py packages/rounds/tests/test_show.py -n 2
owed: a macOS run on mac-1 of the same command
owed: moxi rounds check moxi/ideas B1 --wait, by the lead or the queue

Built in three commits on claude/cloud-build-ide-b1: 616230897 (S1), 46b463bd5 (S2) and
a7eaa2eab (S3), then b975dd283, the one test fix the whole-suite run found. The lead queues the finish. The rule failures in test_rule.py are red at
the base too. The open points for the lead are decisions 7 and 8 above.
