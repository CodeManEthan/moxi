# B2 build: the relaunch the person asked for (cloud session)

Branch `claude/cloud-build-rap-b2`, from base `4deba3e786c73e6bd26651a0b2cd5288feddd501`. The
four slices of the brief were built in its order and committed one by one, each pushed with
`[skip ci]`. Only the launcher package was touched. turns was read and left alone: B1's
`Session.relaunch_ask` is on the base under interface 22, not the 21 the design names.

The tests ran in this sandbox (Linux, 4 cores, Python 3.12, as a non-root user `checker`,
at most `-n 2`, one pytest run at a time).

## S1: relaunch --self --dry-run with no handoff (commit e256398a6)

**What it built.** `relaunch.may_arm`: `arm_self(None, dry_run=True)` hands off to it, and
the CLI accepts `--self --dry-run` without `--handoff`. `--self` with no `--handoff` and no
`--dry-run` is still refused with exit 2. The function finds the caller as the arm does
(`target.caller`), then runs `offered` and `may_recycle` and nothing else, so it refuses
with their codes (`no-slots`, `not-slot`, `not-live`, `no-exit`, `no-self-recycle`, and
before them a harness the launcher doesn't resume) and writes nothing. It answers exit 0
with the JSON `{"session_id", "request_id", "slot", "outcome": "dry-run", "run_open": bool,
"run_id": str|null}` and a single line. This is the shape B1's decision M1 fixed: exit 0,
`outcome` `dry-run`, boolean `run_open`. A refusal goes out through the CLI's normal stderr
path (`moxi launcher relaunch: … [code]` plus a `hint:` line), and the runner prints that
as it stands. An open run whose job is gone (`store.run_stale`) counts as not open, which is
how the arm's own `_no_open_run` counts it. The module docstring, the CLI usage line,
`--dry-run`'s help and `__all__` were updated.

**Files.** `packages/launcher/src/moxi_launcher/relaunch.py`, `cli.py`,
`tests/test_relaunch.py`, `tests/test_cli_acts.py`.

**Tests added.**
- In `test_relaunch.py`:
  - `test_a_dry_run_with_no_handoff_says_the_session_can_relaunch_and_no_run_is_open`
  - `test_a_dry_run_with_no_handoff_says_a_run_is_open`
  - `test_a_dry_run_with_no_handoff_counts_a_run_whose_job_is_gone_as_not_open`
  - `test_a_dry_run_with_no_handoff_checks_no_open_turn_and_no_subagents`
  - `test_a_dry_run_with_no_handoff_refuses_a_launch_not_set_to_relaunch[None|off]`
  - `test_a_dry_run_with_no_handoff_refuses_a_launch_not_in_a_slot`
  - `test_an_arm_with_no_handoff_that_is_not_a_dry_run_is_a_bug`
- In `test_cli_acts.py`:
  - a new `PARSES` row
  - `test_relaunch_self_dry_run_without_a_handoff_asks_whether_it_can`
  - `test_relaunch_self_dry_run_without_a_handoff_refuses_in_the_launchers_words`

**Runs.** `test_relaunch.py` and `test_cli_acts.py`, with the page test below and the first
draft of S2's file: 483 passed. ruff clean. `moxi-dev check --only names packages/launcher`
exit 0.

**For the next slice.** The answer is read at the moment of the probe. It says nothing of
the person's ask, which is turns' to keep.

## S2: the ask at each read of the wait (commit 47d0227ce)

**What it built.**

In `quiet.judge` and `_person`:
- New keyword `person_asked`. When it is true, neither a client's activity nor a turn no
  delivery opened holds. Copy mode still holds.
- New function `quiet.asked(reading, person_s=)`, which judges a reading again from what
  it read, at its own time, with `person_asked`.

In `job.py`:
- New `ASK_INTERFACE = 22`, the turns interface that has `relaunch_ask`.
- New `person_ask(session, session_id)`. It returns None when the turns is older than that
  interface (`modules.load("turns", interface=22)`; a stand-in turns set through
  `TURNS_ENV` answers through its sessions), when the session object has no read, when the
  read fails, and when the answer is not a number.
- New `RelaunchJob.read_ask()` and `_asked()`. `_read_whole` and the wait's person-only
  re-read both pass through `_asked`. For a self run, the ask is read after each quiet
  read, and while one stands that read is judged again with no sign of the person.
- The run writes an `asked` event (`asked_at`) each time it reads an ask it has not
  already read, and an `ask-ended` event when a later read finds it gone. The constants
  are `relaunch.ASKED` and `relaunch.ASK_ENDED`.
- The windows of a session on old code fall away together with the signs, since they are
  those signs' windows. The old-code wait bound (`OLD_WAIT_S`) stays as it is.
- A director's run reads no ask.
- The job's step 1 docstring and quiet's module docstring now say all of this.

**Files.** `job.py`, `quiet.py`, `relaunch.py` (the two event names), and the new
`tests/test_relaunch_asked.py`.

**Tests** (`tests/test_relaunch_asked.py`; each case runs with an ask and without one):
- `test_a_client_at_the_pane_holds_only_a_run_not_asked_for[asked|not-asked]`
- `test_a_persons_recent_turn_holds_only_a_run_not_asked_for[asked|not-asked]`
- `test_an_old_sessions_longer_window_holds_no_run_asked_for`
- `test_every_other_hold_still_holds_a_run_asked_for[turn|subagents|draft|unreadable|code-unsettled × asked|not-asked]`
- `test_copy_mode_still_holds_a_run_asked_for[asked|not-asked]`
- `test_turns_pace_still_holds_a_run_asked_for[asked|not-asked]`
- `test_an_ask_that_ended_while_the_run_waited_counts_no_more`
- `test_an_ask_made_while_the_run_held_for_a_person_lets_it_go`
- `test_an_ask_turns_cannot_give_is_no_ask[older-turns|no-read|read-fails|not-a-time]`
- `test_a_directors_run_reads_no_ask`
- `test_the_ask_is_offered_by_turns_at_its_interface`

**Runs.**
- `test_relaunch_asked.py`: 27 passed.
- `test_relaunch_job.py`, `test_quiet.py`, `test_relaunch_called_off.py`,
  `test_relaunch_old_code.py`, `test_relaunch_flags.py`, `test_relaunch.py`,
  `test_park.py` and `test_page.py::test_the_launcher_works_without_the_ui`: 670 passed.
- ruff clean on the whole package. names exit 0.
- The first full run (below) caught one fault in my own S2 draft, an environment read by
  `first.TURNS_ENV`, which fails contract check 5. It was fixed before the commit by
  importing `TURNS_ENV` at module level.

**For the next slice.** `read_ask()` records its events itself, so the dialog calls it once.

## S3: the ask at the exit dialog, and --status (commit 3ac7c9bfc)

**What it built.**
- `RelaunchJob.answer` reads the ask right before it answers, after the pane read. The
  pane check then runs with `person_asked`: copy mode still holds, a client's activity
  does not. An ask that ended since the wait counts no more.
- The dialog's turn check (a turn that is new or open) is unchanged and still holds.
- `relaunch.status` adds `; asked for by the person at <moment>` to the `waiting on:` line
  while the run is open and the ask its job last read stands, meaning the last ask event
  is `asked` and not `ask-ended`. An open run with no `wait` event gets that text as a line
  of its own.
- The JSON gains `asked_at` (None otherwise), through the new helper `_asked_at`.
- The step 4 docstring and `status`'s docstring were updated.

**Tests** (added to `tests/test_relaunch_asked.py`):
- `test_a_client_at_the_dialog_holds_only_a_run_not_asked_for[asked|not-asked]`
- `test_copy_mode_at_the_dialog_still_holds_a_run_asked_for[asked|not-asked]`
- `test_a_new_turn_at_the_dialog_still_holds_a_run_asked_for[asked|not-asked]`
- `test_an_ask_that_ended_before_the_dialog_counts_no_more`
- `test_status_says_a_run_is_asked_for_by_the_person`
- `test_status_says_nothing_of_an_ask_that_ended`
- `test_status_says_nothing_of_an_ask_once_the_run_ended`
- `test_status_of_a_run_asked_for_past_its_wait_says_so_on_a_line`

**Runs.**
- `test_relaunch_asked.py`: 38 passed.
- The relaunch, quiet, park and notices files with `test_cli_acts.py`: 877 passed.
- ruff and names clean.

## S4: the handoff skill, README and CHANGELOG (commit b1add849f)

**What it built.**

The shipped `moxi-handoff` skill:
- Its description adds "when Moxi says the person typed /relaunch".
- "Recycling yourself" now gives three reasons. The third: recycle now, at the end of a
  task too; write the handoff and run the command as your last act; if that is under way,
  write nothing twice; if the command ran after the handoff was written, nothing is left
  to do. It says what still holds the restart and that a line of the person's takes the
  request back.
- The rule to recycle only mid-work now covers the first two reasons.
- The command still appears once, as the existing test requires.

These words follow the prompt that B1's endpoint hands in (`relaunch_ask.PROMPT`).

README:
- A paragraph "When the person types `/relaunch`" under "Acting on launched sessions". It
  covers what the ask drops, what still holds, the `asked` and `ask-ended` events,
  `--status`, that nothing of the launcher makes an ask, and what faking one gains (C1's
  limit as far as the launcher goes; turns' README states the guard's limits, which is
  B5's).
- The handoff-less dry run with its JSON and its two main refusals.
- A row for it in the commands table.

CHANGELOG: one bullet at the top of `## Unreleased`.

**Test:** `test_skill.py::test_the_skill_says_what_to_do_when_the_person_typed_relaunch`.

**Runs.** `test_skill.py`, `test_keep_sorted.py` and `test_cli_acts.py`: 198 passed. names
exit 0.

## Decisions the design left open

1. **The ask is read after the quiet read, not before it.** Weight: minor. A line of the
   person's that the read saw has then already ended the ask, so a draft that was just sent
   can't be judged with an ask that was still standing. Forecloses nothing.
2. **The events are `asked` (once for each ask time read) plus `ask-ended`.** The design
   says "one event that says so". Weight: minor, additive. `ask-ended` lets `--status` say
   only of an ask that still stands that the run is "asked for by the person", without
   reading turns. A run whose read fails on and off writes `ask-ended`/`asked` pairs. They
   are bounded by the reads, one pair at most per change. Forecloses nothing.
3. **The dry run's JSON carries `run_id`, `session_id`, `request_id` and `slot`** beside the
   `outcome` and `run_open` that M1 fixed. A run whose job is gone counts as not open, as
   the arm counts it. Weight: minor, additive.
4. **The ask is read at the interface number main has, 22, not the design's 21.** The note
   said to do this. Weight: none.
5. **A director's run reads no ask.** The design names self runs only. The old-code wait
   bound of an hour is not shortened by an ask: only the person windows go, as section 4
   says. Weight: minor.
6. **`--status` names the ask only for an open run.** Once a run has ended, the ask says
   nothing of what it waits on. Weight: minor.

No new restriction or lost capability. No switch was added (no setting). No deploy step.

## Tests and checks at the tip

All of these ran at tip `b1add849f`, in this sandbox (Linux, Chromium only):

- The whole launcher suite, browser tests left out: 14879 passed and 14 skipped in 604 s
  (`-n 2`).
- The launcher's browser tests (`-m browser`) in Chromium, in two parts split by file: 316
  passed in 940 s and 281 passed in 1020 s, so all 597 passed. No page's files changed;
  they ran because the brief has the touched package's browser tests run.
- The five repeats of the new timed file `test_relaunch_asked.py` under `-n 2`: 38 passed
  each time (14.0 s, 14.7 s, 14.8 s, 14.0 s, 14.0 s).
- `moxi-dev check --static`: exit 1. Its only failure was machine text in this report's
  draft, which named the sandbox's home folders; that is fixed in the committed report.
  Every other step passed: tags, refs, names, ruff, release, pronouns, times, reads and
  starts.
- `moxi-dev check --only lint`: the launcher's import contracts were kept and deptry found
  nothing in src or tests. The run exits 1 on `packages/moxi-dev/tests/test_kit.py:960`
  (deptry DEP001, `_wmi`, a Windows-only module). This branch does not touch moxi-dev, so
  the same red is at the base.
- Baseline: the first whole run was started at the base but ran while S1 and S2 were being
  edited in the tree. It counted 14828 passed, 14 skipped and 1 failed in 608 s. The one
  red, `test_page.py::test_the_launcher_works_without_the_ui`, came from my own S2 draft
  (contract check 5) and is not red at the base. It passes since the fix.

## The cloud session

- **The notes copy:**
  - It was at `moxi-notes`, beside the moxi checkout: 746M and 35952 files. Its clone
    was made before the session, so its time is not known here.
  - Read whole: `cloud-prompt-b2.md`, `brief-b2-build-1.md`, `base-b2-1.md`, `note-b2.md`,
    `slices-b2.txt` and `design.md` (sections 1 to 7 and the data block).
  - Read in part, by search: `lead-notes.md` (its B2 lines) and `b1-build.md` (M1 and the
    B2 handoff).
  - Not read: `facts.md`, `live-try-1.md`, `design-verify-*.md` and `turns-read-v1.md`.
    The design cites them, and they are present.
  - Missing: none of the files the brief or design sent me to. `b2-build.md` did not exist
    yet: no slice was on the branch before this session. There were no pictures, as
    expected.
  - The skills the brief names (module-shaping, commit) are not files here. Instead I
    followed CONTRIBUTING.md: units in names, keyword-only bools, constants `_ENV`,
    `__all__` entries in place, a CHANGELOG bullet at the top of Unreleased, no version
    change.
- **What this session could not do** that a builder on the lead's computer does:
  - the `moxi rounds` commands (claim, next, check, merge-target, finish, switch): there is
    no round store here;
  - mini-2 (Windows) and mac-1 (macOS) runs;
  - `moxi repo rules` and its Commit-Check trailer: commits are plain, ending `[skip ci]`;
  - the skills;
  - Firefox and WebKit runs, and a render set;
  - a live slot with Claude Code for the live proof.
- **Installs and workarounds:**
  - `native-tls` in `/etc/uv/uv.toml`, the `checker` user, uv and the CA bundle copied: about
    1 minute.
  - tini through apt, in the background: about 1 minute.
  - Playwright wants chromium-1248, and the preinstalled one is 1243. It was symlinked under
    the test user's `~/.cache/ms-playwright`: about 1 minute.
  - The fetch of the queue ref failed (gone), so the commit was fetched by its id: seconds.
  - S1 had to be committed apart from S2's hunks that were already in the tree: a few
    minutes.
- **Times (UTC, 2026-12-30):**
  - first command 00:06:14;
  - first push 00:22:46; all four slices were pushed by 00:30:59; the last push is this
    report's commit, at about 01:24;
  - wall time was about 78 minutes, of which about 65 were test and check runs: 10 for the
    baseline, about 5 for the slice runs, 10 for the full suite, 5 for static and lint, 33
    for the browser runs, and 1 for the repeats. Most of these ran while I read or wrote.
- **Tokens:** taken from this session's transcript under `~/.claude/projects/` at 01:22
  UTC, summed once per message id: input_tokens 255, cache_read_input_tokens 24,356,828,
  cache_creation_input_tokens 226,478, output_tokens 69,403, requests 136.

## Hand-in

state: done
owed: Windows (mini-2), changed tests: `uv run --locked python -m pytest packages/launcher/tests/test_relaunch_asked.py packages/launcher/tests/test_relaunch.py packages/launcher/tests/test_cli_acts.py packages/launcher/tests/test_skill.py packages/launcher/tests/test_relaunch_job.py packages/launcher/tests/test_quiet.py -n 2`
owed: macOS (mac-1), the same command
owed: the queue's scoped check of the tip: `moxi rounds check moxi/relaunch-and-previous B2 --wait`
owed: live proof, asked: in a Claude Code slot launch with `recycle_at_limit = relaunch` and a client attached and typing at the pane, have the agent arm `moxi launcher relaunch --self --handoff FILE`, type `/relaunch` once the turn is over, and confirm that the run's `--status` shows "asked for by the person", that it exits and comes back with the handoff while the client is active, and that the run log holds `asked`
owed: live proof, unarmed: the same slot with no run armed; type `/relaunch` and confirm that the agent gets the handoff prompt, writes the handoff, arms, and that the session restarts once that turn is over with the client active; keep the run log
owed: Firefox and WebKit browser runs: `uv run --locked python -m pytest packages/launcher -m browser --browser firefox --browser webkit -n 2`
left: none

All four slices are built, committed and pushed. Each slice's tests were green before its
commit. No page's files changed, so no render test was added and no render set is owed. The
brief says the builder finishes, but the lead queues the finish: I ran no `moxi rounds
finish`.
