# Tracker start line build (stage B6)

Branch `claude/cloud-build-trk-b6`, from base `b297ffe2cc9d52bcaa0c392c40161df6f6942b09`. I built both slices in order. Each was committed and pushed with its tests green. All runs were on Linux in this cloud sandbox (4 cores, Python 3.12), as the user `checker`, each bounded with `timeout -s INT -k 30 N`, with at most `-n 2` and one pytest run at a time.

## S1: the start line

Commit `c35bf7a2f`, `tracker: give a switched-on launch one start line`.

**What was built.**
- `packages/tracker/src/moxi_tracker/listeners.py` is new and uses only the standard library. It registers one `start` row with turns through the `moxi.turns.listeners` group.
- `packages/tracker/src/moxi_tracker/start.py` is new. `answer(event)` gives the one line `LINE` when the session's environment (`event.env`) is switched on. Every other session gets None. The line says that `moxi tracker now` tells where the person is and whether they are asleep or driving, each with its age, and to read it rather than assume. It never holds a place or a state.
- `access.switched_on(env)` is new. It is section 6's row 1: the tracker stamp is `on` or `true`, and `MOXI_LAUNCHER_QUEUE_RUN` is absent. `access.who` now uses it for its own row-1 test, so the command and the start line share one rule. The start line reads only the session's environment. It never reads the endpoint's own `os.environ`, and it runs no climb. A session without the stamp, a queued job that inherited one, and a hand-opened agent all get nothing.
- `module.py` adds `turns` to `OPTIONAL`. `pyproject.toml` adds the listener entry point, a `turns` extra (`moxi-turns>=0.2.13,<0.3`), and `moxi-turns` in the dev group. `uv.lock` is updated to match. turns is reached only through entry points and `moxi.modules`, and nothing imports it at the tracker's load.
- `tests/test_contract.py` expects `turns` among the optional modules.

**Tests.** `packages/tracker/tests/test_start.py`:
- `test_a_switched_on_launch_gets_the_one_line` (`on`, and `true` with a launch request and start mark)
- `test_every_other_session_gets_nothing` (no stamp, `off`, `false`, empty, a launch without the stamp, and a queued job that carries `on`)
- `test_the_endpoints_own_env_is_not_the_sessions`
- `test_the_line_holds_no_place_or_state`
- `test_the_row_is_registered_with_turns_and_answers_a_start` (through turns' real `load` and `ask`)

**Runs.**

| Run | Result |
|---|---|
| Tracker suite at the base | 190 passed |
| `test_start.py`, `test_contract.py`, `test_access.py` | 31 passed |
| Tracker suite with S1 | 201 passed |
| `moxi-dev check --only names packages/tracker` | pass |
| `ruff check packages/tracker` | pass |

**What the next slice must know.** At S1, turns already asks the tracker's row as an unlisted module after the list's entries. turns on main asks every installed module's `start` row, on the list or not. S1 gave the row no preview, and an unlisted row without one does not change launcher's start count. Once the tracker is on the list, it does (see S2).

## S2: the start list

Commit `c921bd8b4`, `tracker, turns: put tracker on the start list once`.

**What was built.**
- **turns:** `tracker` is last on the shipped default of `start.order` (`settings.toml`). The README's default line and `tests/test_listeners.py` (`test_the_default_order_is_the_schemas_and_an_uninstalled_module_is_skipped`) are updated. There is a CHANGELOG entry. A grep for `"machines", "fleet"` found no other test or doc that pins the shipped list.
- **tracker:** `setup.py` is new, and `module.py` declares it as `SETUP`. It follows machines' step, with these cases:
  1. With the marker present, it does nothing and prints nothing.
  2. If turns' config fails its check, or turns does not load, it leaves the list alone, writes no marker and prints one line naming `moxi doctor turns`. The next install tries again.
  3. If turns' default list does not name `tracker` (an old turns) and the person has no list of their own, it leaves the list alone, writes no marker, and prints one line that says to update turns.
  4. With turns absent, the shipped list, a list that already names `tracker`, or a list the person emptied, nothing changes and the marker is written.
  5. Otherwise it appends `tracker` at the end through `moxi.config.set_value` (`by="tracker"`). It prints one line: `tracker: added tracker to the end of turns' start.order; moxi config set turns start.order --remove tracker takes it off`. Then it writes the marker.
  6. If the write fails, `SETUP` fails with exit 1 and writes no marker.
- **The marker.** It is `start-list.json` in the tracker's state directory. It is declared in `STORES` as `start-list` (root `state`, `kind` file, not private, `keep`, not rebuildable, lazy), one entry per line after `reports`.
- **The preview.** `start.preview` is in the `moxi.turns.start_previews` group, at turns interface 16. It gives the same line for a launch request whose environment is switched on, and None otherwise.
- **Docs.** The tracker README has a new section, "The start line". Both packages have CHANGELOG entries.

**Why the preview.** With `tracker` on the default list, five launcher tests failed: `test_start_count.py::test_the_printed_rows_and_the_json_are_turns_count` and four cases of `test_page_start_count.py::test_the_figures_and_words_are_the_command_lines`. A listed entry with a `start` row and no preview makes the count a lower bound, so the output said "at least" where the tests expect "about". The same files pass with S1 alone (65 passed with S2 stashed). The preview makes the count exact again, as machines' preview does.

**Tests.**
- `packages/tracker/tests/test_setup.py`:
  - `test_the_announcement_names_the_step_and_its_marker`
  - `test_turns_ships_tracker_last_on_its_list`
  - `test_a_set_list_gains_tracker_at_its_end_once_and_says_how_to_take_it_off` (this also shows that a later run leaves a list without `tracker` alone)
  - `test_a_default_list_or_one_naming_tracker_changes_nothing_and_writes_the_marker`
  - `test_a_list_the_person_emptied_stays_empty`
  - `test_turns_absent_changes_nothing_and_writes_the_marker`
  - `test_turns_that_does_not_load_is_left_alone_and_tried_again`
  - `test_an_old_turns_with_its_default_list_is_left_alone_and_tried_again`
  - `test_turns_config_failing_its_check_is_left_alone_and_tried_again`
  - `test_a_write_that_fails_fails_setup_and_the_next_run_adds_it` (a subprocess holds the config lock)
  - `test_each_home_runs_the_step_once`
- `packages/tracker/tests/test_start.py` adds:
  - `test_the_preview_gives_the_line_answer_gives`
  - `test_a_session_with_no_line_has_no_preview`
  - `test_without_turns_at_its_interface_the_preview_gives_none`
  - `test_the_preview_is_registered_for_turns_start_count`

All of them write only inside the test fence's config roots.

**Runs.**

| Run | Result |
|---|---|
| Tracker suite, whole, final | 218 passed |
| turns suite, whole (no browser), files 1–82 | 4,223 passed, 30 skipped, 387 s |
| turns suite, whole (no browser), files 83–144 | 3,642 passed, 14 skipped, 253 s |
| turns browser tests, Chromium, `-m browser` | 86 passed, 153 s |
| Launcher: `test_writing_rules`, `test_start_kept`, `test_page_start_count`, `test_start_count`, `test_start_preview`, `test_start_text`, `test_lead_fleet` | 341 passed (5 failed before the preview, see above) |
| Machines whole suite | 194 passed |
| Machines `test_start` and `test_doctor`, after the preview | 54 passed |
| fleet `test_start` | 21 passed |
| memory `test_doctor`, `test_start_preview` | 110 passed |
| comms `test_start_preview` | passed |
| notes `test_listener` | passed |
| directories `test_listener` | 22 passed |
| rounds `test_start_preview` | 63 passed |
| projects `test_packages`, `test_page` | 233 passed, 11 skipped |
| usage `test_thresholds`, `test_mark` | 401 passed |
| `test_setup.py` and `test_start.py`, five repeats at `-n 2` (the lock test waits on a process) | 28 passed each time |
| `moxi-dev check --only names packages/tracker packages/turns` | pass |
| `ruff check` on the touched files | pass |
| `moxi-dev check --static` | exit 0, 183.2 s |
| `moxi-dev check --only lint packages/tracker packages/turns` | 2 contracts kept, deptry clean, exit 0 |

The turns suite ran before the preview was added. The preview touches only tracker files, so I did not run turns again. The tracker package has no browser tests. No test was red at the base.

## Decisions the design left open

- **Minor: the row has no `listed_only`.** turns on main asks every installed module's `start` row, on the list or not. The design's "turns asks only the modules on its `start.order`" is older than that change. I followed machines, which carries no `listed_only`. So the list sets only the line's place, and `start.left_out` is what takes the line out. The README says so. This forecloses nothing: adding `listed_only = true` later is one option on the row.
- **Minor: the line that tells the person.** It names `--remove tracker`, as machines' line does. It takes `tracker` off the list, which is what the design asks for. The README also names `start.left_out` for taking the line out entirely.
- **Minor: a list the person emptied stays empty.** machines' code would turn `[]` into `["machines"]`. I read an emptied list as the person's choice. With turns on main, the line still comes for a switched-on launch as an unlisted row. This forecloses nothing.
- **Minor: an "old turns" is one whose shipped list doesn't name `tracker`.** With no list of the person's own, the step writes nothing and leaves no marker, so it finishes at the install after turns is updated. I chose that over turning the shipped list into the person's own list. With a list of the person's own, an old turns gets `tracker` added like any other list.
- **Minor: a preview was added.** The design does not mention the start count. Without the preview, launcher's count became a lower bound, and five launcher tests failed. It is the same shape as machines' preview.
- **Not changed: fleet's README.** `packages/fleet/README.md:40` says "fleet is on turns' default `start.order`, last". That sentence is no longer true: `tracker` now comes after `fleet`. I left it, because the commission is two packages. The lead decides whether it is fixed in a later stage.
- **Commit form.** The S1 commit message has no blank line after its subject, so git reads its whole first paragraph as the subject. It is pushed, and it is not amended, per the rules. S2's message has the usual form.
- **Switches and deploy steps.** No switch was added. The line needs `tracker_access` on, which is B3's switch N11. No deploy step is needed beyond installing the new tracker and turns. The tracker's `SETUP` runs at `moxi install`, at upgrade and at `--setup-only`.

## Owed elsewhere (exact commands)

Windows (`mini-2`) and macOS (`mac-1`) runs of the changed test files:
- tracker: `tests/test_start.py`, `tests/test_setup.py`, `tests/test_contract.py`
- turns: `tests/test_listeners.py`

From each package's checkout, run `uv run --locked --all-packages --all-extras --all-groups python -m pytest -q -n 2 tests/test_start.py tests/test_setup.py tests/test_contract.py` in `packages/tracker`, and `uv run --locked --all-packages --all-extras --all-groups python -m pytest -q -n 2 tests/test_listeners.py` in `packages/turns`. Use the remote runner's work folder and bound.

Firefox and WebKit runs of turns' browser tests, from `packages/turns`: `uv run --locked --all-packages --all-extras --all-groups python -m pytest -q -n 2 -m browser --browser firefox` and the same with `--browser webkit`.

The launcher whole suite and the dependents' browser suites go to the queue's batch CI. No page files changed, so no render test is owed.

## The cloud session

**The notes copy.**
- It was at `/home/user/moxi-notes`, already cloned when the session started, so I can't tell how long the clone took. It is 749M, with 36,080 files outside `.git`.
- Files I read, all in `notes/designs/tracker/`:
  - `cloud-prompt-b6.md`
  - `brief-b6-build-1.md`
  - `base-b6-1.md`
  - `note-b6.md`
  - `design.md`: sections 1, 2, 6, 7, 8, 9, 10, 11 and 12, and the B6 entry of the data block
  - `slices-b6.txt`
  - `lead-notes.md`
  - `b5-build.md`
  - `b3-build.md`
- From the repository I read `CONTRIBUTING.md` (to "Lists that changes add to").
- Nothing I was sent to was missing. The brief's report name `b6-build.md` doesn't exist yet; that report is this file.

**What this session could not do that a builder on the lead's computer does.**
- The `moxi rounds` commands (claim, next, check, merge-target, finish, switch): there is no round store here.
- Windows (`mini-2`) and macOS (`mac-1`) runs, and `moxi remote run`.
- Firefox and WebKit runs, a render set, and looking at a rendered picture.
- The commit skill's `moxi repo rules` and its Commit-Check trailer. Commits carry `[skip ci]` and no trailers.
- The module-shaping skill. I read `CONTRIBUTING.md` instead and judged the new public surface by it: a `SETUP`, a `start-list` store, a listener, a preview and a `turns` extra. These are the same shape as machines' and add no verb, setting or flag.

**What I installed or worked around.**
- `uv` trust (`/etc/uv/uv.toml`), the `checker` user, the CA bundle and `safe.directory`: about 1 minute.
- tini from apt: about 1 minute, in the background.
- Playwright wants Chromium revision 1248, and the image has 1243. I symlinked `chromium-1243` and `chromium_headless_shell-1243` under `/home/checker/.cache/ms-playwright` as 1248: about 2 minutes, plus one run lost to a `--browser` flag that turns' pytest doesn't take.
- Ruff needs `SSL_CERT_FILE` to sync: about 1 minute.
- `uv run` re-synced the editable workspace packages on most calls, at a few seconds each. Because of that, I ran no uv commands side by side.

**Times (UTC, 2026-12-30).**
- First command: 02:33:56.
- Last code push: 03:05:19. The report push follows at about 03:18.
- About 30 minutes of the wall time was test and check runs. The turns whole suite took 11 minutes, `--static` 3, lint about 2, names about 3, browser 3, and the rest a few minutes.

**Tokens.** Taken at 03:16:54Z from `/root/.claude/projects/-home-user/1e51ffa1-9fc6-5762-90ac-3a37e23d0e6d.jsonl`, summed once per message id:

| | Count |
|---|---|
| Input tokens | 165 |
| Cache read input tokens | 11,132,177 |
| Cache creation input tokens | 142,100 |
| Output tokens | 40,478 |
| Requests | 88 |

## Hand-in

state: done
left: none
owed: Windows and macOS runs of tracker `tests/test_start.py`, `tests/test_setup.py`, `tests/test_contract.py` and turns `tests/test_listeners.py` (commands above)
owed: Firefox and WebKit runs of turns' browser tests (`-m browser --browser firefox` and `--browser webkit`, from `packages/turns`)
owed: the queue's cloud check, the build's verification and landing; whether fleet's README line about the start list is fixed is the lead's call

Both slices are in: S1 is `c35bf7a2f` and S2 is `c921bd8b4`, on `claude/cloud-build-trk-b6`. The worktree is clean apart from this report. Nothing of mine is still running.
