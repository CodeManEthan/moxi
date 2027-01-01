# B1 build: a mail is tied to the turn of a prompt the person typed

Branch claude/cloud-build-omt-b1, base 601cb5061fb12a533e06b38cbb5101e5c1046ca4. One
slice, in packages/turns. Machine for every run: the Linux cloud sandbox (4 cores).

## S1: the reconcile judges from its own reading whether a step ran in the open turn

Commit dad3e1a30.

### What changed

- `packages/turns/src/moxi_turns/opencode.py`:
  - `_mark_steps_before_locked` (new): when the reconcile finds the host's post among
    the messages, the open turn is held and its item is in the reading, older than the
    post, every assistant message between the two is a step of the open turn.
    `_stepped` is set and `_finish` is the newest one's finish. `_delivered_locked` then
    ends the open turn with that finish and opens the post's own turn. With no assistant
    message between them nothing changes, and the post is tied as before.
  - `_reconcile_2` calls it just before `_delivered_locked(post.mid)`. While a post is
    out and the open turn is held, it passes the open turn's id to `_messages_2` as
    `back_to`.
  - `_messages_2(..., back_to=None)`: the reading goes on, within `MESSAGE_PAGES`, until
    it also holds `back_to`. The `shown` answer means what it did (want or since
    satisfied, or the session's beginning reached). Reading past those points no longer
    turns a True into a False.
  - `_earlier_steps` (new): the ids of the assistant messages the reading placed in the
    turn it ended. A later `step` fact with one of those ids does not set
    `_stepped`/`_finish` on the turn that is open then. Its error words and its context
    are still taken. The id is dropped once seen, and the next marking replaces the set.
  - Docstrings of `_messages_2` and `_reconcile_2` now say what they do.
- `packages/turns/CHANGELOG.md`: one line under Unreleased.
- `packages/turns/tests/test_opencode_host_2.py`: a helper and three tests, placed after
  `test_a_post_delivered_after_a_step_ends_the_open_turn_and_opens_its_own`. They are in
  the OpenCode 2 file, not tests/test_opencode_host.py, which the other branch changes.
  `test_a_delete_that_always_fails_...` is in test_opencode_host_2.py too (the scope
  says test_opencode_host.py). It is unchanged.

### The tests, red and green

The order of events is forced in each test. `stream_held_at_the_first_step` wraps the
host's `on_event` so the stream stops before it handles the first
`session.step.ended`, until the test lets it go. It then signals once that step has
been handled. None of the three waits on a timer to decide anything. The only waits are
on events and on the fake's state (`until`).

| test | at the base (601cb50) | at dad3e1a30 |
|---|---|---|
| `test_a_reading_that_shows_a_step_before_the_post_ends_the_open_turn_first` (the report's probe: held stream, reconcile reads, stream goes on) | red 10 of 10, plus 1 in the first run: the mail's `Started` opener is the delivery on the person's turn (`opener(person) == d.id`) | green 10 of 10 alone, 5 of 5 with the other two under -n 2 |
| `test_a_reading_that_shows_no_step_before_the_post_ties_it_to_the_open_turn` (the mail moved into the messages before any step) | green | green (5 of 5 under -n 2) |
| `test_a_late_step_of_the_earlier_turn_leaves_the_posts_own_turn_unstepped` | red: the mail's turn id was the typed prompt's (the fault of item 1 comes first) | green (5 of 5 under -n 2) |

The first test also checks:
- the person's turn ends `refusal`, from the reading's `content-filter` finish;
- the mail's turn is its own, it ends `answer` and it ran once;
- it was posted once;
- after the stream's late `delivered` of the mail, `turn_number == 2` and no turn is
  open, so that `delivered` opened and ended nothing a second time.

No older assertion changed.

### Runs (Linux cloud sandbox)

- The three new tests: see above.
- test_opencode_host_2.py, test_opencode_host.py, test_opencode_wire.py and
  test_opencode_2_shapes.py at -n 2: 307 passed, in 102 s.
- turns' whole suite at dad3e1a30, -n 2: **8262 passed, 45 skipped, 0 failed**, in
  869 s.
- turns' browser tests (`-m browser`) in Chromium, -n 2: 86 passed, in 181 s.
- `moxi-dev check --static`: exit 0. It covers names, ruff, refs, tags, pronouns,
  machine, times, reads, starts and release.
- `moxi-dev check --only lint packages/turns`: exit 0 (sync, lint, deptry).
- `moxi-dev check --only names packages/turns` and `ruff check` on both touched .py
  files before the commit: pass.

### What the late `step` carries, and how it is placed

- `session.step.ended` and `.failed` carry `sessionID`, `assistantMessageID`, `finish`,
  `cost`, `tokens`, `files`, `snapshot`, `native` and `rawFinish`, as 2.7.0's
  description (tests/opencode_2_openapi.json) has them. None of them names the inbox
  item or the user message the step answered.
- The assistant message (`Session.Message.Assistant`) carries `id`, `agent`, `content`,
  `cost`, `credentialID`, `error`, `finish`, `metadata`, `model`, `native`,
  `rawFinish`, `retry`, `snapshot`, `time`, `tokens` and `type`. It has no `parentID`.
- So the only tie is the order of the messages, together with the step's
  `assistantMessageID`. The reading places an assistant message between the turn's item
  and the post in the earlier turn. The step whose `assistantMessageID` is that
  message's id is then recognized by that id. No count of events and no wait is used.

### The other ways into the same fault (checked by reading, one by test)

- **A late `delivered` of the post after the reconcile opened the post's turn.**
  `_post` is already None and a turn is open, so `_delivered_locked` opens and ends
  nothing. The first test asserts this (turn_number 2).
- **Two prompts typed before the mail goes in.** The turn opens under the first
  prompt's item, and both prompts' steps are assistant messages between it and the
  post. The turn ends with the newest one's finish, as the stream would end it.
- **The open turn's item further back than the pages read.** The reading goes back up
  to `MESSAGE_PAGES` pages. If it still lacks the item it shows nothing about a step,
  and the host does what it did before: it judges by the stream's `_stepped`. The mail
  is tied or gets its own turn either way, and `shown` still answers for the post alone,
  so the bookkeeping of lost or unsettled posts is unchanged. Mail is not lost by this.
- **A turn the host opened itself.** A turn tied to a delivery is not held, and it
  ends at the post's delivery as before. A held post's turn (`_held_mids`) opens under
  the held post's id, which is a message, so it is judged the same way.
- **A compaction between the two.** A compaction item opens no turn, and 2.7.0 has no
  compaction message type. An assistant message a compaction writes would count as a
  step, just as its `step` event would on the stream's road.

### No mail lost, run twice or left waiting

- The change alters only which turn a post found in the messages is tied to. The post
  is still cleared from `_post` at that point by `_delivered_locked`, as before.
- Nothing in the posting, repost, sweep or `decide` paths changed. `shown` keeps its
  meaning, so the judgment of an uncertain post is as before.
- The tests check `ran(...) == 1`, one post per mail and the mail's end `answer`.
- All inbox, delete, repost and reconcile tests in test_opencode_host_2.py are green,
  and so is the whole suite.

### What a next slice must know

There is none. The step fact's `id` (`assistantMessageID`) is now read by the host.

### Decisions the scope did not make

- **Where the reading is not enough, the stream's word stands.** This covers a turn
  item not found, or a turn item newer than the post. Weight: small. It forecloses
  nothing, and more pages would only widen what the reading settles.
- **The finish of the ended turn is the newest assistant message's before the post.**
  The scope says "that message's finish". With several steps, the newest is the last
  step's, as `outcome_2` reads it. Weight: small.
- **A late step still gives its error words and its context.** Only `_stepped` and
  `_finish` are kept from it. Both other values are about the session, not the turn.
  Weight: small.
- **The new tests went in test_opencode_host_2.py**, where the fault and the existing
  test live, not in test_opencode_host.py.
- **The commit message has no blank line after its first line**, so git reads the
  whole first paragraph as the subject. It was pushed that way. Amending a pushed
  commit is forbidden here, so it stays. The lead may want to reword it when it lands.

No switch was added, and there is no deploy step.

## The cloud session

- **The notes copy** was at /home/user/moxi-notes: 843M, 40094 files. How long its
  clone took can't be told: it was there before my first command.
  - Read: notes/designs/opencode-mail-tied-to-the-typed-turn/cloud-prompt-b1.md,
    brief-b1-build-1.md, base-b1-1.md, note-b1.md, scope.md, small-pass-report.md (whole),
    lead-notes.md, round-note.md and slices-b1.txt.
  - Not read: queue-omt-b1-vb1.md (the checker's brief).
  - Not there, and not needed: the commit and module-shaping skills. The slice adds no
    public surface, and commits follow git log's style with [skip ci] as the last line.
  - No earlier build report exists (b1-build.md), and the round has no design.md,
    since scope.md is the scope.
- **What this session could not do:**
  - The moxi rounds commands: claim, next, check, merge-target, finish, switch.
  - `moxi repo rules` and its Commit-Check trailer.
  - Runs on mini-2 (Windows) and mac-1 (macOS).
  - Firefox and WebKit runs, and the render step.
  - Skills.
- **What I installed or worked around:**
  - uv native-tls, the checker user, and uv and the CA bundle copied: about 1 min.
  - tini from apt: under 1 min.
  - Playwright's Chromium revision 1248, symlinked to the preinstalled 1243: about 1
    min.
  - The whole suite and the browser run went to the background through setsid, with
    their logs under /home/checker.
- **Times (UTC, this sandbox's clock):** first command 2027-01-01 01:10:40; last push
  after 01:45 (this report). About 27 min of the wall time was test and check runs:
  - the suite: 14.5 min;
  - the browser run: 3 min;
  - `--static` and lint: 4.4 min;
  - the smaller runs: about 5 min.
- **Token count**, taken at 01:44:55 from
  /root/.claude/projects/-home-user/d7bd3923-63da-5da5-bbea-1b0d4de7a12b.jsonl, once per
  message id:
  - input_tokens 94
  - cache_read_input_tokens 5341798
  - cache_creation_input_tokens 120940
  - output_tokens 29223
  - requests 50

## Hand-in

state: done
left: none
owed:
owed: Windows (mini-2): `uv run --locked python -m pytest packages/turns/tests/test_opencode_host_2.py -n 2`
owed: macOS (mac-1): `uv run --locked python -m pytest packages/turns/tests/test_opencode_host_2.py -n 2`
owed: Firefox: `uv run --locked python -m pytest packages/turns -m browser --ui-browser firefox`
owed: WebKit: `uv run --locked python -m pytest packages/turns -m browser --ui-browser webkit`
owed: the scoped check: `moxi rounds check moxi/opencode-mail-tied-to-the-typed-turn B1 --wait`

S1 is built in dad3e1a30, with its three tests and the changelog line. turns' whole
suite is green at the tip on Linux, and so are the browser tests in Chromium. The
slice changes no page, so no render test is owed. The brief says the builder finishes,
but I hand in all the same: the lead queues the finish.
