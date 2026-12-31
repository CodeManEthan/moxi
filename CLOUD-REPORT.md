# B1 build: what moxi memory reindex says about dropping sessions holds for the rebuild it starts

Cloud build of round slice B1, one package: packages/memory. Branch `claude/cloud-build-rwg-b1`, base
f621d796121235551e8f5f9aa79fc283b11cc64b.

## Slice 1: B1, the whole of scope.md

Commit: 8f58d05a0 `memory: say what a reindex behind another rebuild drops` (an earlier commit, 54a4354b0, holds
only notes for this report).

### What changed

- `packages/memory/src/moxi_memory/cli.py`
  - `_reindex`: if the rebuild asked for doesn't join the removal of old sessions, the command now records it
    in the state store itself (new `_ask_rebuild`, which reads the waiting request and records this one in one
    transaction). It used to rely on the child recording it once that process starts. `_ask_rebuild` returns
    whether a rebuild or a relabel was already asked for and hasn't begun. The command then looks for a running
    rebuild (`search.rebuilding()`, which reads the rebuild lock) once, and passes what it found to `_asked` so
    both paragraphs rest on the same reading.
  - When the index is behind the installed redact version and another rebuild is going or asked for, the
    version paragraph ("It drops no session ...", or the removal's "keeps each row it can tell ...") is
    replaced by one line:
    - going, no removal joined: "A rebuild is going already, and this one runs after it. If that one finishes,
      this one drops " + today's ordinary words (each session whose transcript is gone from every folder of its
      harness ...).
    - asked for and not begun: "A rebuild is asked for already. If this one runs after it, rather than with it,
      it drops " + the same words.
    - going, and this one joins the removal of old sessions: "A rebuild is going already. If this one runs after
      it, rather than being it, it drops each newer session whose transcript is gone."
    - With old sessions off, the words after "drops" are "each newer session whose transcript is gone." (the
      words that rebuild uses today). The line about what stays from before the moment is unchanged.
  - In every other case the words are today's, unchanged. The ordinary rebuild's sentence is now built from a
    constant `_DROPS`, and its text is the same. `_asked` gains a keyword, `running`, which defaults to looking
    the rebuild up itself, as before.
- `packages/memory/README.md`: the paragraph on what `reindex` says after a redact change now says that a
  reindex typed behind another rebuild makes none of the version rebuild's promises.
- `packages/memory/CHANGELOG.md`: one Unreleased entry.
- `moxi memory status` and the doctor were read. The doctor's `index` row says "run `moxi memory reindex` once
  to redact them again" and its retention row says a rebuild drops sessions whose transcripts were deleted. Both
  are true, so neither changed. Status prints past rebuilds' reports and makes no promise. README line ~1277
  describes the version rebuild itself and is true.
- packages/turns, packages/comms and packages/moxi are not touched.

### How a running rebuild, and one asked for, can be seen from the command, and the gaps

- **Running:** `index.rebuild_running()` reads `rebuild.lock`, which `Writer.rebuilding()` holds from the
  rebuild's start to its end. A child that dies frees the lock with its process, so a stale rebuild entry or
  unfinished note fools nothing. A test holds this (below).
- **Asked for and not begun:** the `request` row in the state store (`state.read_request`). Before this change
  only the child wrote it, at its start, so between the command and the child's first statement (the child's
  process start-up) nothing could be seen. That is the case the scope shows, and the command now closes it by
  writing the row itself. The child's own `state.ask` then merges into the same row (higher kind, earlier time),
  so nothing about how rebuilds wait changes.
- **Gap that stays:** inside the child, between `_take` (the request is cleared, under the writer lock) and
  `w.rebuilding()` in `_rebuild` taking the rebuild lock. That is normally a few milliseconds, at most
  `REBUILD_LOCK_WAIT` (10 s) while a reader holds the rebuild lock for its instant. A reindex typed inside that
  window sees neither the row nor the lock and gives today's version words, though it runs after that rebuild.
  Only the writer lock is held then, and the command can't tell it from a walk without a new trace. Closing the
  gap would mean changing the order inside `ingest.run`, which the scope rules out ("how rebuilds wait" stays
  as it is).
- **Not a gap:** a running rebuild that has already switched has stored the installed redact version, so the
  command reads the index as current and gives the ordinary words, which are true of its own rebuild.

### Tests (names; red at the base, green after)

In `packages/memory/tests/test_cli.py`:
- `test_two_reindex_typed_back_to_back_each_say_what_its_rebuild_drops[reindex]`: red, then green.
- `test_two_reindex_typed_back_to_back_each_say_what_its_rebuild_drops[reindex --relabel]`: red, then green.
  The test types two commands with nothing run yet, then runs both rebuilds and holds what each said against
  what it dropped: 3 sessions, then 3 after the first rebuild (0 dropped), then 2 after the second (1 dropped,
  the gone one).
- `test_reindex_typed_while_the_first_runs_says_it_comes_after_it`: red, then green.
- `test_reindex_typed_once_the_first_is_through_says_what_a_rebuild_drops`: green at the base and after (today's
  ordinary words).
- `test_a_rebuild_that_died_leaves_no_trace_that_a_later_reindex_waits_on`: green at the base and after. A stale
  entry with a dead pid and an unfinished note stay, the lock is free, and two later reindexes each give
  today's version words, which their version rebuilds then make true (0 dropped).

In `packages/memory/tests/test_old_sessions.py` (old sessions left out):
- `test_two_reindex_typed_back_to_back_with_the_switch_off_say_what_each_drops`: red, then green.
- `test_reindex_typed_while_a_rebuild_runs_with_the_switch_off_says_it_comes_after`: red, then green.
- `test_reindex_typed_once_the_version_rebuild_is_through_with_the_switch_off`: green at the base and after.
- `test_reindex_that_joins_a_removal_while_a_rebuild_runs_says_no_more_than_holds`: red, then green.
- The case of one command alone, with today's words unchanged, is held by the existing
  `test_reindex_over_rows_an_older_redact_stored_says_what_it_keeps` and
  `test_a_rebuild_after_a_redact_change_with_the_switch_off_says_it_drops_none`, which pass unchanged. The new
  back-to-back tests also assert today's words for the first command.

The red runs at the base used the base `cli.py` with the new tests (6 failed, 3 passed, run on the cloud
sandbox, Linux, 4 cores). No older assertion changed; the test diff only adds lines. No new test waits on time,
a process or a socket (the lock is held in-process and there is no wait), so no five-repeat runs are owed.

### Runs (all Linux, cloud sandbox, Python 3.12, as a non-root user)

- New and nearby tests: test_cli.py `-k "reindex or died or request"`: 17 passed. test_old_sessions.py
  `-k "reindex or redact or removal"`: 176 passed.
- Whole memory suite, `-n 2`: **2247 passed, 6 skipped, 0 failed** in 301 s.
- Browser tests: memory has none (`-m browser --co`: no tests collected).
- `moxi-dev check --only names packages/memory`: exit 0. `ruff check` on the touched files: all checks passed.
  `moxi-dev check --only lint packages/memory`: `sync pass | lint pass | exit 0`.
  `moxi-dev check --static`: every step passed or wasn't run, exit 0. It ran on the uncommitted tree just
  before the commit; the commit holds the same files.

### What the next slice must know

There is no next slice. A builder who reads cli.py again should know that `_reindex` now writes the state
store's `request` row before it spawns the child. The child's `--rebuild` and `--relabel` arguments are
unchanged.

## Decisions the scope left open

1. **The command records the request itself** (weight: moderate). Without it, "two typed one after the other
   with nothing run yet" can't be seen at all. The row is the same one the child writes a moment later, and the
   kinds merge, so how rebuilds wait doesn't change. One side effect: if spawning the child fails, the request
   now stays and the next child runs it, where today it was lost. That matches how a request behaves behind a
   held lock. A command run before setup or over an imported index refuses earlier, as it does today, and
   records nothing. This forecloses nothing.
2. **The words change only when the index is behind the redact version** (weight: low). When it isn't, today's
   ordinary words are already true behind any other rebuild, and `_asked` already says the rebuild is queued.
   They stay as they are, so the command's words stay "the same as today's wherever today's are true". This
   forecloses nothing.
3. **"If that one finishes" for a running rebuild** (weight: low). A running rebuild that stops (switched off,
   or killed) leaves the old index, and then this one is a version rebuild that drops none. The scope's "comes
   after it" is kept, and the drop is said under that condition so the line holds in both cases. This
   forecloses nothing.
4. **Joining a removal while a rebuild runs: words true both ways** (weight: low). The command can't tell for
   certain whether the running rebuild is the removal itself, which then does this one too, or an earlier
   rebuild. A `tried` note from a removal that died would make a guess wrong. Joining a removal with nothing
   running keeps today's words: the removal note is a single rebuild, and a second join merges into it. This
   forecloses nothing.
5. **No redact-version sentence in the "after" line** (weight: low), to keep it short. The doctor's `index` row
   still names the versions.
6. **The gap between `_take` and the rebuild lock is left open** (above), since closing it changes how
   rebuilds wait. It is a question for the lead, not the operator.

No switch was added. There is no deploy step.

## The cloud session

- **The notes copy:** /home/user/moxi-notes, beside the checkout. 836M and 39739 files (outside `.git`). How
  long its clone took isn't known: it was there at the first command. Read: cloud-prompt-b1.md,
  brief-b1-build-1.md, base-b1-1.md, note-b1.md, scope.md, lead-notes.md, slices-b1.txt, round-note.md,
  shown.md. No file named was missing (there is no design.md, and the prompt says so). queue-rwg-b1-vb1.md
  wasn't read: it is the verifier's brief.
- **What this session couldn't do that a builder on the lead's computer does:**
  - The `moxi rounds` commands (claim, next, check, merge-target, finish, switch): no round store here.
  - Runs on mini-2 (Windows) and mac-1 (macOS): no such machines here.
  - The commit step's `moxi repo rules` and its Commit-Check trailer: commits carry `[skip ci]` and no trailers.
  - Skills: none are here. CONTRIBUTING.md was read for the changelog rule and naming, and `moxi-dev check
    --only names` and `lint` stood in for them. Without the module-shaping skill: the change adds no public
    surface (`_ask_rebuild` and `_DROPS` are private to cli.py).
  - No render set and no picture: none is owed, since no page changed.
- **Installed or worked around:**
  - /etc/uv/uv.toml native-tls, the checker user, uv and the CA bundle copied, the checkout chowned,
    safe.directory, and tini from apt: about 30 s.
  - `uv sync --locked --all-packages --all-extras` as checker, in the background: about 1 to 2 min.
  - Long runs went in the background with logs under /home/checker.
- **Times (UTC):** first command 14:53:28. Code push 15:15:28. Last push: the push of this report, a few
  minutes after 15:16. Test and check runs took about 13 minutes of the wall time: the suite 5 min, static
  about 4.5 min, the rest in short runs.
- **Tokens** (transcript /root/.claude/projects/-home-user/<session>.jsonl, summed once per message id, taken at
  15:15:34 UTC): input_tokens 83, cache_read_input_tokens 4718166, cache_creation_input_tokens 117083,
  output_tokens 37384, requests 44.

## Hand-in

state: done
left: none
owed:
owed: Windows run of the changed test files on mini-2: uv run --locked python -m pytest packages/memory/tests/test_cli.py and, separately, uv run --locked python -m pytest packages/memory/tests/test_old_sessions.py
owed: macOS run of the same two files on mac-1: uv run --locked python -m pytest packages/memory/tests/test_cli.py and, separately, uv run --locked python -m pytest packages/memory/tests/test_old_sessions.py
owed: the scoped check at the tip: moxi rounds check moxi/reindex-says-what-goes B1 --wait

The whole slice is in commit 8f58d05a0 on claude/cloud-build-rwg-b1, and nothing is uncommitted. The brief says
the builder finishes. This build hands in all the same, and the lead queues the finish. Firefox and WebKit runs
aren't owed: memory has no browser tests.
