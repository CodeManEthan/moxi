# Build report: moxi/home-project-form B8 (rounds-track-only), cloud build

Branch `claude/cloud-build-hpf-b8`, from the build's base `df140c5f06b19bce6e0499a415069aa06b610766`.
Three slices, all built, in the brief's order. No slice was on the branch before this session.

Every test run below was on this cloud sandbox (Linux, 4 cores, Python 3.12, `-n 2` or one
worker), as the user `checker`, from the repository's root, through
`uv run --locked python -m pytest <one package's paths>` under `tini` and `timeout`.

## S1: the setting tracked_projects and the flow of a new round

Commit `19b237de7` (rounds: a list of the projects tracked with rounds, whose new rounds follow track).

What it built:
- `settings.toml`: the key `tracked_projects`, a list of strings, empty as shipped; label
  "Projects tracked with rounds", line "A round opened in one of these follows the flow
  track unless the project sets another." Its doc says what a project whose `small_fixes`
  is `grouped` meets at `track` (the refusal and the step up, as at `fix`). The doc and line
  of `defaults.flow` now say it is read only when the project sets no flow and isn't tracked.
- `settings.py`: `TRACKED`, `TRACK`, `is_tracked(settings, project)` (keys in any case) and
  `new_round_flow(settings, project)`: the project's own `flow` if its table sets it, else
  `track` while it is in the list, else `defaults.flow`.
- `opening.py`: a round opened with no flow named takes `new_round_flow`; a named flow is
  kept. The grouped refusal and the checklist step up are not changed.
- README (Flows and steps: "A project tracked with rounds", and the Config table), CHANGELOG.
- `--add` and `--remove` are the core's `moxi config set` on any list key; nothing new.

Tests (new `tests/test_tracked_projects.py`): `test_the_setting_ships_empty_with_its_label_and_line`,
`test_add_and_remove_change_the_list`, `test_a_key_in_the_list_matches_in_any_case`,
`test_a_new_round_takes_the_project_s_flow_then_track_then_the_default` (four cases: neither,
listed over `defaults.flow`, the project's flow over the list, the project's flow alone),
`test_the_shipped_default_is_the_flow_of_an_untracked_project`,
`test_an_opening_that_names_its_flow_keeps_it_in_a_tracked_project`,
`test_with_grouped_a_tracked_project_s_round_opens_as_one_at_fix_does`,
`test_a_round_of_a_tracked_project_closes_after_its_build_and_finish`. `tests/test_settings.py`
pins the new key in its three lists of every key (DEFAULTS, TYPES, the printed lines).

Runs: those two files, 137 passed; test_track_flow, test_small_fixes, test_checklist_step_up,
test_open*: 240 passed, 2 skipped. names and ruff pass.

What the next slice must know: the list's key and the flow name are `settings.TRACKED` and
`settings.TRACK`; `settings.is_tracked` matches in any case.

## S2: the link with projects

Commit `965c02b2b` (rounds: a project's add asks whether rounds tracks it, and a remove lets
its key go), and part of `30183c55e` (the tests below that meet the question).

What it built:
- `projects_link.py` goes from interface 1 to 3. `questions(fields)` puts one question, key
  `track`: "Keep track of this project's work with rounds?", choices yes and no, yes
  suggested, `later` `moxi config set rounds tracked_projects --add KEY`; no preset and no
  `ASKS_ON_SET`, so it is asked at an add only. `answer`: yes puts the key in the list (once,
  in any case), no takes every spelling of it out. An add with nobody to ask calls no answer,
  so nothing turns on, and projects prints the `later` line.
- `on_removed(project)` takes every spelling of the key off `tracked_projects` and leaves the
  project's `[projects.<key>]` table. Where the list can't be read or written it returns one
  sentence naming the list and `moxi config set rounds tracked_projects --remove KEY`.
- `refuse_remove` is unchanged, word for word.
- `settings.py`: `track(project, by=)` and `untrack(project, by=)`, the list's two writes,
  through `moxi.config.add_item` and `remove_item`. They are in settings because rounds'
  source scan (`test_unfenced.py`) allows `moxi.config` only there.
- `pyproject.toml`: the entry point's comment names the three things projects reads.
- README ("At a project's add"), CHANGELOG.

Tests (`tests/test_projects_link.py`, added to the refusal's tests):
`test_the_link_is_at_interface_3_with_one_question_yes_suggested`,
`test_projects_loads_the_link_with_its_question_and_on_removed`,
`test_yes_puts_the_key_in_the_list`, `test_no_leaves_the_project_off_the_list`,
`test_no_after_yes_takes_the_key_out_in_any_case`,
`test_an_add_with_nobody_to_ask_turns_nothing_on_and_names_the_command`,
`test_a_terminal_add_with_nobody_to_ask_prints_the_line`,
`test_a_removed_project_s_key_goes_and_its_own_table_stays` (and a new project of that name
starts untracked), `test_a_list_that_cannot_be_cleared_names_the_command_and_the_remove_stands`,
`test_the_refusal_is_unchanged_beside_the_question`.

Tests of other packages that pinned what an add asks (rounds, once installed, asks at every
add): publishing's `test_project_add.py` reads only publishing's lines of `asked` (a `mine`
helper); projects' `test_cli.py` gives three tests the `site` fixture, so they see no
installed contribution; projects' `test_browser_page.py` presses Add project with `ui_press`
in two tests (commit `30183c55e`), since rounds' question, drawn after the press, moved the
button. rounds' link tests reach projects' acts and contributions with
`pytest.importorskip`, as publishing's tests do: the import rule lets rounds' tests import
only `moxi_projects.api`.

Runs: the rounds suite at S2's tree, 13199 passed, 69 failed: 68 in test_rule.py (red at the
base, below) and test_unfenced's source scan, which led to `track`/`untrack` in settings;
after that move test_unfenced, test_projects_link and test_tracked_projects: 90 passed.
publishing test_project_add 24 passed; projects test_cli 79 passed, 2 skipped. The test files
of directories, launcher, notes, repo, services and tunnel that add projects: 27, 1581, 62,
20, 93 and 239 passed.

What the next slice must know: projects' registry is read only through `folders._projects`
(the same scan); config only in settings.

## S3: the lead's reading

Commit `69327ad34` (rounds: whether a session's agent is the lead of a tracked project).

What it built:
- New `tracked_leads.py` with one public function, `is_tracked_lead(env=None, *, settings=None)
  -> bool`. The agent's name is the comms name in `env` (`start_lines.COMMS_NAME_ENV`, through
  `start_lines.key_of`, so with any `@scope` off and only a name's shape taken). Yes when a
  project whose key is in `tracked_projects` (any case) has that name as its `lead`, the
  lead's own `@scope` left off, then compared as written. No without comms
  (`moxi.modules.available("comms")`), with no or a bad name, without projects, with a
  registry or rounds' config that can't be read, with an empty list, and for a tracked
  project with no lead. No folder and no stamp is read. It writes nothing.
- `folders.leads()`: each project's key and lead, through `folders._projects`.
- README ("The lead of a tracked project"), CHANGELOG.

Tests (new `tests/test_tracked_leads.py`): `test_the_lead_of_a_tracked_project_is_yes`,
`test_another_agent_there_is_no`, `test_the_lead_of_a_project_off_the_list_is_no`,
`test_a_tracked_project_with_no_lead_is_no`, `test_without_projects_it_is_no`,
`test_without_comms_it_is_no`, `test_no_comms_name_or_one_that_is_not_a_name_is_no` (none,
empty, two words, `@scope` alone), `test_a_lead_whose_project_s_key_differs_from_its_root_s_name_is_yes`,
`test_a_scope_is_left_off_on_both_sides` (scope on the session's side, on the lead's, on
both), `test_names_are_compared_as_written`, `test_an_empty_list_or_an_unreadable_config_is_no`,
`test_the_process_env_is_read_when_none_is_given`. 17 passed.

## Before hand-in

- The whole rounds suite at S3's tree (`69327ad34`): 13217 passed, 68 failed, 7 skipped
  (1639 s). All 68 failures are in `test_rule.py` and are red at the base: in a clean
  worktree at `df140c5` the same file gave 68 failed, 102 passed. They fail on
  `moxi rounds: error: unrecognized arguments: Q1` from the `rule` verb's parsing here; not
  mended, as it is not this build's.
- The whole projects suite: 953 passed, 28 skipped. The whole publishing suite: 1390 passed,
  1 skipped. (Run before `30183c55e`, which changes only a browser test of projects and an
  import in rounds' test_projects_link, run again after it: 16 passed.)
- Browser tests in Chromium, by file: rounds 228 passed (acts 12, answers 12, home_feed 5,
  home_pins 5, home_questions 13, page 128, round 22, rounds 31). projects: 211 passed and 2
  failed before `30183c55e` (`test_a_terminal_whose_store_is_elsewhere_refuses_the_add_with_the_store_line`,
  `test_a_lost_add_answer_reads_the_list_again_and_says_it_may_have_been_added`, which pass at
  the base); after it the two pass, five times under `-n 2` (2 passed each time). publishing
  has no browser tests.
- `moxi-dev check --static`: exit 0. `moxi-dev check --only lint`: exit 0 (it found the
  rounds tests' imports of projects' internals first, fixed in `30183c55e`).
  `moxi-dev check --only names` on rounds, projects and publishing, and ruff on every touched
  file: pass.

## Decisions the design left open

- **The reading's place and name: `moxi_rounds.tracked_leads.is_tracked_lead`, a module of
  rounds' own, not rounds' read API.** Minor. The text that uses it is rounds' own start
  entry, so no other package needs it, and the read API's interface stays 14. Forecloses
  nothing: an API call can wrap it later.
- **It answers yes or no, not which project.** Minor. The design asks "is this agent the
  lead"; start-line's notes (fleet-helper 469829, point 2) want the lead's text to name its
  project rather than say "This project". That wording can read `settings.is_tracked` with
  projects itself, or this function can grow a sibling that gives the keys; a question for
  the lead of that round, not taken here.
- **"Without comms" reads as comms not installed** (`moxi.modules.available("comms")`),
  besides no comms name in the environment. Minor; forecloses nothing.
- **The list's writes are recorded `by` "rounds"** in the config history. Minor.
- **Test changes in projects and publishing** (above): test files only, no source of either.
  The note says no file of projects is this build's; these are the tests that pinned the set
  of questions an add puts, which the brief's rule on pinned sets has the builder update.
  Minor; for the lead to confirm.
- **`on_removed` returns its sentence rather than raising** when the list can't be changed,
  so projects says it as written. Minor.

## What the next stage must know

- moxi/start-line-per-package B7 stands on `is_tracked_lead(env=None, *, settings=None)`,
  import path `moxi_rounds.tracked_leads` (`from moxi_rounds.tracked_leads import
  is_tracked_lead`). It takes the session's environment mapping and gives a bool.

## Switches and deploy steps

- Switch (record for the lead, as the brief's `moxi rounds switch` would):
  `--key rounds:tracked_projects --how "moxi config set rounds tracked_projects --add KEY, or tick the box on Home's new-project form" --needs operator --stage B8`.
  It ships empty; nothing was written into anyone's config.
- No deploy step: no config, preset or migration.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the moxi checkout; 780M, 37796 files; its
  clone time can't be told from here (it was there at the first command). Read:
  `notes/designs/home-project-form/cloud-prompt-b8.md`, `brief-b8-build-1.md`,
  `base-b8-1.md`, `note-b8.md`, `slices-b8.txt`, `design.md` (sections 1, 8.2, 9, 10, 11, the
  data block's B8 stage and its trace and exists rows), `lead-notes.md` (the B8 lines); and,
  for the reading's user, `notes/designs/start-line-per-package/design.md` (lines 220-235)
  and its `lead-notes.md` (the B8 lines). Missing: no file I was sent to. The commission's
  scratch folder and the round's `b8-build.md` are on the lead's computer; this file stands
  for the report.
- Not done here, that the lead's computer does: the `moxi rounds` commands (claim, next,
  check, merge-target, finish, switch); runs on mini-2 (Windows) and mac-1 (macOS); the
  commit step's `moxi repo rules` and its Commit-Check trailer; the commission's skills
  (commit, module-shaping): CONTRIBUTING.md was read in their place, and the build adds one
  setting, one module and three link functions under its rules.
- Installed or worked around: uv's native TLS, the `checker` user, uv and the CA bundle
  copied, tini (about 2 minutes together); the base ref `ci/queue-537f9e3a1f7e-1157` was
  gone, so the commit was fetched by its id (under a minute); Playwright wants Chromium 1248
  and 1243 is installed, so `chromium-1248` and `chromium_headless_shell-1248` under
  `/home/checker/.cache/ms-playwright` link to the installed ones (a minute); a clean worktree
  at the base, `/home/checker/base`, for the red-at-base runs (a minute). The first "baseline"
  of rounds ran while S1's edits were already in the tree (an editable install reads the tree),
  so it was no clean base; the reds were checked at the base worktree instead.
- Times (UTC): first command 20:28:30; last push at the end of this report's commit, about
  23:15. About 1 h 55 min of the 2 h 45 min were test and check runs: three whole rounds
  suites of about 28 minutes each, browser runs of about 18 minutes, the static and lint
  checks of about 8 minutes, the rest short runs.
- Tokens, summed once per message id over this session's transcript
  (`/root/.claude/projects/-home-user/<session>.jsonl`), at 23:11:02: input_tokens 301,
  cache_read_input_tokens 26,989,904, cache_creation_input_tokens 217,921, output_tokens
  65,062, requests 160.

## Hand-in

state: done
left: none
owed: Windows run on mini-2, one package per call: `uv run --locked python -m pytest packages/rounds -n 2`, then `packages/projects -n 2`, then `packages/publishing -n 2`
owed: macOS run on mac-1, the same three commands
owed: Firefox and WebKit runs of the touched browser tests: `uv run --locked python -m pytest packages/rounds -m browser -n 2 --ui-browser firefox` and `packages/projects -m browser -n 2 --ui-browser firefox`, and the same with `--ui-browser webkit`
owed: `moxi rounds check moxi/home-project-form B8 --wait` at the tip, by the lead or the queue
owed: the switch above recorded with `moxi rounds switch`

The three slices are built and committed: S1 `19b237de7`, S2 `965c02b2b`, S3 `69327ad34`,
and `30183c55e` for the tests of projects and rounds that meet the question. Nothing is
uncommitted. No render set is owed (design section 10: B8 owes none), and no page file
changed. The builder does not finish: the lead queues it.
