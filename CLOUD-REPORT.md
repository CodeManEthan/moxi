# B4 build: notify through comms (tracker)

Branch `claude/cloud-build-trk-b4`, base `b297ffe2cc9d52bcaa0c392c40161df6f6942b09`. No slice was on the branch before this build. Everything ran in a Linux cloud sandbox (4 cores), as the user `checker`, through `tini` and `timeout`.

## S1: the asks (`06af7ee32`)

What it built:
- `packages/tracker/src/moxi_tracker/notify.py` (new). It parses the kinds `leaves:NAME`, `arrives:NAME`, `driving` and `awake`, and maps each kind to the fact it waits on. `--within-hours` must be more than 0 and at most 72 (default 24). It also adds, reads and removes asks, and gives the "waits for ..." words from the value as it stands. comms is loaded at interface 4 with `tell`, `retry_told` and `told_records`. Without it, `Unavailable` is raised.
- `store.py`: schema step 5 adds the `asks` table (id, kind, place, agent, made, until, ended, ended_by, change_at, change_arrived, told) with an index on `ended`.
- `cli.py` adds the `notify add|list [--ended]|remove ID` commands, each with `--json`.
  - Who may use them: a switched-on agent may add, list and remove. The person's side (row 3) and the person present (row 4) may list and remove. Section 6 gives `notify` to row 1 alone, so an add from row 3 or 4 is refused (exit 3). Row 2 is already refused for every command.
  - The ask is kept under the agent's comms name (`MOXI_COMMS_NAME`) and answered with the fact as it stands (`fact_view` and `fact_line`) and what it waits for.
  - With `notify.enabled` off, add keeps nothing, exits 3 and gives `moxi config set tracker notify.enabled true`.
  - Without comms, every notify command prints one line and exits 1 with nothing written.
- `views.py`: `ask_view` and `ask_line`.
- `module.py`: an `OPTIONAL["comms"]` entry. `pyproject.toml`: a `comms` extra (`moxi-comms>=0.3.4,<0.4`, the same pin machines and usage use). `uv.lock` was re-locked.
- `settings.toml`: the `notify.enabled` help now says what the switch does.

Tests:
- New in `tests/test_notify.py`:
  - `test_an_agent_asks_and_is_answered_with_the_value_as_it_stands` (4 kinds)
  - `test_leaves_while_at_the_place_waits_for_this_leaving`
  - `test_an_ask_with_no_report_yet_reads_unknown`
  - `test_a_bad_ask_adds_nothing` (7 cases)
  - `test_the_longest_ask_is_72_hours`
  - `test_with_notifications_off_an_ask_adds_nothing_and_says_how`
  - `test_notifications_ship_off`
  - `test_an_agent_with_no_comms_name_cannot_ask`
  - `test_the_person_lists_and_removes_asks_but_does_not_add` (row 3 and row 4)
  - `test_a_run_that_is_not_switched_on_is_refused_every_notify_command`
  - `test_without_comms_the_command_says_so_and_does_nothing_else` (absent, and too old)
- `tests/conftest.py` gains the `comms` fixture (a stand-in teller that sends nothing) and the `agent` fixture.
- Updated: `test_store.py` (schema version 5 and the `asks` table) and `test_contract.py` (`comms` among the optional modules).

Runs:
- `uv run --locked python -m pytest packages/tracker -n 2`: 212 passed. The base had 190 passed.
- `moxi-dev check --only names packages/tracker` passed, and `ruff check packages/tracker` passed.

What the next slice needs: an ask's `told` column is what the pass sets after handing the ask to the teller. `notify.comms()` is the one way comms is loaded.

## S2: the pass (`23bdbc7ab`)

What it built:
- `notify.run_pass()`:
  - **Ending.** It runs under `store.changing()` (BEGIN IMMEDIATE) and replays the store. Each open ask ends at the first change of its fact whose own time (`Fact.changed`, the reading or word that completed it) satisfies made < at <= until, whose completing report arrived by `until`, and that matches the kind:
    - `leaves`: the value was the place before and is something else now.
    - `arrives`: the value becomes the place.
    - `driving`: driving becomes yes.
    - `awake`: asleep becomes no.

    Otherwise the ask ends when `now >= until`. The write is `UPDATE ... WHERE id = ? AND ended IS NULL`, once.
  - **Telling.** After that commit comes `teller.retry_told("tracker")`. Then each ended ask with `told IS NULL` goes through `tell("tracker", "tracker", key=("ask", id, repr(made)), to=agent, text, bound_s=86400, retry_reserved=True)` and `told` is set. The teller sends once per key, so passes side by side tell once.
  - The pass does nothing while `notify.enabled` is off, while comms is unavailable, or while the store is absent.
- `answers.py`: `Fact.by` holds the id of the stored report that completed a change. `replay` sets it. The pass uses it to find the arrival time.
- **The message.** It holds only the asked change: `tracker, ask N: the person left work at <moment> (<age> ago)`. If the change arrived 5 minutes or more after its own time, it adds `; this arrived 2h later`. For hours run out: `... no report that the person left work had arrived by <moment>, when the ask ran out.`
- `notify list --ended` lists asks ended in the last 30 days, with `told` read from the teller's record: told, being told, `not told: comms knows nobody named X`, `not told: comms refused it`, `not told within 24 hours`, or not told yet.
- **Every report runs the pass**: `cli._add` after storing, and `Door.take_in` when it stored something (`notify.after_report`). A pass that raises leaves the report kept and prints one line. `UnfencedTest` passes through.
- `module.py`: `RESERVED_NAMES = ["tracker"]`.

Tests (new in `tests/test_notify_pass.py`):
- `test_a_leaving_after_the_ask_ends_it_and_tells_the_agent_once`
- `test_a_change_from_before_the_ask_never_ends_it_however_late_it_arrives`
- `test_a_leaving_whose_second_fix_came_after_the_ask_ends_it`
- `test_a_change_that_arrives_late_says_so`
- `test_hours_run_out_end_an_ask_the_timer_tells_it`
- `test_a_change_in_the_hours_that_arrives_after_they_ran_out_is_not_told`
- `test_passes_side_by_side_end_an_ask_once` (4 threads)
- `test_with_notifications_off_the_pass_does_nothing`
- `test_a_failed_telling_keeps_the_report_and_the_next_pass_tells`
- `test_without_comms_the_report_is_kept_and_no_ask_ends`
- `test_the_ended_list_shows_how_each_telling_came_out` (4 outcomes)
- `test_an_ended_ask_is_listed_for_30_days`
- `test_a_report_through_the_door_runs_the_pass`

Runs:
- The tracker suite at -n 2: 228 passed.
- The threaded test and the door test, 5 repeats at -n 2: 2 passed each time.
- names and ruff passed.

## S3: the timer, the README, the CHANGELOG (`b5f03cb2d`)

What it built:
- `TIMERS["notify"]`: `moxi-tracker-notify`, every `5m`, switch `notify.enabled`. It is added as a new table. B6 adds no timer.
- A console script `moxi-tracker-notify = "moxi_tracker.notify:main"`. One pass prints `told AGENT of ask N` per telling. With the switch off it says so and how to turn it on. Without comms it says so. Both exit 0.
- The README gets a section "Told once, on a change". It covers the kinds, the 72 hours, the value as it stands, how an ask ends, late arrivals, what the message holds, that it stays in comms' history, comms' 24 hours, `--ended` for 30 days, the timer's 5 minutes, that the switch ships off and is the person's, and what happens without comms. The old line "Notifications are unavailable in this version" is gone.
- The CHANGELOG gets one entry at the top of Unreleased.
- The S3 commit message says "the settings help" also says the same. That help text changed in S1, not in this commit.

Tests:
- New: `test_the_timer_is_declared_behind_the_switch`, `test_the_timer_ends_and_tells_an_ask_while_no_report_comes`, `test_the_timer_with_notifications_off_or_no_comms_says_so`.
- No test turns a real timer on, writes a unit, or reaches a real comms store: every telling goes to the stand-in.

Runs:
- The whole tracker suite at -n 2: 231 passed. Tracker has no browser tests, so there was no `-m browser` run.
- names and ruff passed.
- `moxi-dev check --static` passed (exit 0, 180 s).
- `moxi-dev check --only lint` exited 1, only on `moxi-dev` (`tests/test_kit.py:960` DEP001 `_wmi`, a package this build doesn't touch; I didn't run it at the base). The tracker's import rules and deptry passed.
- Tests of other packages that read the tracker's announcement: `packages/moxi/tests/test_catalogue.py` 57 passed, and `packages/comms/tests/test_reserved.py` 42 passed.

## Decisions the design left open

1. **Only a switched-on agent adds an ask** (row 1). The design gives `notify` to row 1 and only list and remove to row 3; row 4 adds only person-only acts, and adding an ask is not one. Weight: low, and it follows the design's table. It forecloses nothing.
2. **An agent with no comms name can't ask** (exit 2, "this launch has no comms name, so nothing could tell it"). Without a name the teller has no one to tell. Weight: low. A later stage could fall back on the launch's name.
3. **The pass does nothing while `notify.enabled` is off or comms is missing.** It writes no end either, so an ask still ends by its own rule (a change in its hours, or its hours) once both are back, and is told then. The design says every report runs the pass and doesn't say what the switch does to it. Weight: medium. It forecloses nothing.
4. **A change counts as late when it arrived 5 minutes or more after its own time** (`LATE_S = 300`). Weight: low.
5. **"Arrives after the ask ran out" is judged by the completing report's arrival against `until`.** A change inside the hours whose report arrived after them does not end the ask; the ask ends by its hours. Weight: low. It is how section 9's last bullet reads.
6. **The teller key is `("ask", id, repr(made))`.** The moment the ask was made keeps a store removed and made again from reusing an old ask's key. Weight: low.
7. **Ended asks are kept in the store.** List hides them after 30 days; nothing is deleted. That matches the tracker deleting nothing by itself (section 8). Weight: low.
8. **Who may remove an ask:** any run that may list may remove any waiting ask. The design gives no narrower rule. Weight: low.
9. **The skills named (commit, module-shaping) are not here.** I followed CONTRIBUTING.md:
   - one entry per line in the shared lists I touched
   - the console script named `moxi-<module>-<key>`
   - units in names (`bound_s`, `--within-hours`)
   - `_ENV` constants with an `MX2` mark for an outside stamp, as `access.py` does

   I used the commit messages the sandbox prompt asked for, with no trailers.

No deploy step: the switch ships off. Switches to record (no rounds store here, so they are recorded here instead):
- `tracker:notify.enabled`, off as shipped. The operator turns it on with `moxi config set tracker notify.enabled true` and needs comms installed. Needs: operator.
- After landing, the core writes the `tracker/notify` timer only once the switch is on. Needs: operator.

## The cloud session

- **The notes copy.** It was at `/home/user/moxi-notes`, beside the checkout. 749M, 36113 files; how long its clone took can't be told from here.
  - Read: `notes/designs/tracker/cloud-prompt-b4.md`, `brief-b4-build-1.md`, `note-b4.md`, `base-b4-1.md`, `slices-b4.txt`, `design.md` (sections 1, 2, 5 to 12 and B4's data entry), the B4 part of `lead-notes.md`, and grep views of `b1-build.md`, `b2-build.md`, `b3-build.md`, `b5-build.md` and `b7-build.md`.
  - Missing: no file I was sent to was missing. The "E7" that note-b4.md cites is not in design.md or facts.md under that name. I went on from the comms teller's own code (`packages/comms/src/moxi_comms/teller.py`, `api/__init__.py`) and machines' watch.
- **What this session could not do that a builder on the lead's computer does:**
  - the rounds commands (claim, next, check, merge-target, finish, switch)
  - mini-2 and mac-1 runs
  - `moxi repo rules` and the Commit-Check trailer
  - the commit and module-shaping skills
  - Firefox and WebKit runs, a render set
- **What I installed or worked around:**
  - uv's `native-tls`, the `checker` user, uv and the CA bundle copied: about 1 minute.
  - tini through apt, in the background: about 1 minute.
  - The first `uv run` synced the venv: seconds.
  - `moxi-dev check --static` went past the 120 s foreground limit and the harness moved it to the background. I waited for it to finish.
- **Times (UTC, 2026-12-30):** first command 02:33:55; last push about 02:54. Test and check runs took about 7 minutes of the roughly 20 minutes of wall time (static 3 min, lint 2 min, suites under 20 s each).
- **My token count**, summed once per message id from `/root/.claude/projects/-home-user/d4c12148-c0fc-5f7b-9c37-0cf372ec4ad4.jsonl` at 02:52:46: input_tokens 146, cache_read_input_tokens 10,833,972, cache_creation_input_tokens 164,176, output_tokens 48,462, requests 77.

## Hand-in

state: done
left: none
owed: Windows run of the tracker suite, from the repository root: `uv run --locked python -m pytest packages/tracker -n 2` (changed test files: `packages/tracker/tests/conftest.py`, `test_notify.py`, `test_notify_pass.py`, `test_store.py`, `test_contract.py`)
owed: macOS run of the same: `uv run --locked python -m pytest packages/tracker -n 2`
owed: `moxi rounds check moxi/tracker B4 --wait` at the tip, queued by the lead
owed: `moxi rounds switch moxi/tracker --key tracker:notify.enabled --how "moxi config set tracker notify.enabled true, with comms installed" --needs operator --stage B4`

All three slices are built and committed in order: S1 `06af7ee32`, S2 `23bdbc7ab`, S3 `b5f03cb2d`. Each was tested green before its commit. Nothing is uncommitted. The build changes only the tracker package and the lock file. The finish is the lead's to queue.
