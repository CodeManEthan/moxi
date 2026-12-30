# B7 build: a launch goes without what its project leaves out

Stage B7, branch `claude/cloud-build-hpf-b7` (the brief's `launch-project-packages`), from
4deba3e786c73e6bd26651a0b2cd5288feddd501. Two slices, both built, in the brief's order. Every
run below was made in this cloud sandbox (Linux, 4 cores, as user `checker`, Chromium for the
browser tests).

Base: the ref `ci/queue-f833b971895e-1120` was gone; the commit was fetched by its id and the
branch started at it. No slice was on the branch before this build.

Baseline at the base, the whole launcher suite (`pytest packages/launcher -n 2`): 14829 passed,
14 skipped, 634 s. It started before the first edit, so its workers imported the base's code.

## S1: the project's names carried on the resolution and stamped with the launch's own

Commit `3ff347b33` (launcher: a launch goes without what its project leaves out).

What it built:

- `start_text.py`: `project_off(project_key)` asks projects at interface 5
  (`PROJECTS_INTERFACE`) for `packages_left_out(key)` and gives a `ProjectOff`: the names
  each once in the order written, the launcher's entry taken out into `passed`, and a
  `warning` when the call raises. No key, no projects, a projects too old for interface 5
  or one whose API lacks the function: nothing left out, as today. projects is loaded through
  `moxi.modules.load` only, never imported, so a missing or old projects can't fail a launch.
  `own_names` is the launch's own row, `project_names` the project's (`PROJECT_ROW`,
  `start_text_off_project` in the composed values, the launcher's entry never among them),
  and `names` the two together, the launch's own first. `stamp_value` stamps `names`, so the
  project's list and the launch's are stamped as one list. `refuse` reads only the launch's
  own list: a launch's own `launcher` is refused as before; a project's is passed over.
  `warnings` names an unknown name of the launch's own list only: a project's name may be a
  package that isn't installed, and that is no fault of the launch.
- `presets.py`: `Resolved.project_off`, read once in `presets.resolve` for the launch's
  project. This is "carried on the resolution".
- `compose/__init__.py`: `compose.build` puts the names under `PROJECT_ROW`, in place of any
  the stored row holds, from `resolved.project_off`, or, where the resolution carries none (a
  replay's `Replayed`, which every resume, relaunch and fork builds from the stored row),
  read now for the row's project key. So each road reads the list as it is at that moment.
  The warning for a list that can't be read goes on the composition's warnings.
- `compose/common.py`: the docstring of `option_stamps` says what is stamped now.

The roads, found in the code: every launch goes through `api.launch` -> `api._resolve`
(`presets.resolve` for a fresh launch, `_replayed`/`_forked` for a replay) -> `compose.build`
-> each composer's `common.stamps` -> `option_stamps` -> `start_text.stamp_value`. That holds
for `moxi launcher run`, Home and the page (`job.placed` then `api.launch`), the queue
(`job` calls `api.launch` with a `LaunchRequest`), a child (`fork.start` with a `ChildMark`,
a replay of the parent's row), a resume (`resume.resume` and `ReplayRequest(resume_of=)`)
and a relaunch (`relaunch`, `recycle`, `ReplayRequest(relaunch_of=)`). No road stamps
`START_TEXT_OFF_ENV` by itself: `compose/common.py` is the only place that stamps it, through
`start_text.stamp_value`. Two places read the names for room and not for the stamp
(`listen_codex.writing_answer`, `api`'s `children.seat_start`); both read `start_text.names`
and so count the project's names too.

Tests: `packages/launcher/tests/test_start_text_project.py`, new, 21 at this commit:
`test_the_projects_names_join_the_launchs_own_each_once`,
`test_an_empty_launch_list_brings_none_of_the_projects_back` (3 cases),
`test_the_launchers_entry_in_a_projects_list_is_passed_over_and_refuses_nothing`,
`test_a_project_name_that_is_not_installed_warns_of_nothing`,
`test_the_list_is_read_from_projects`, `test_a_projects_too_old_leaves_nothing_out` (2),
`test_no_projects_leaves_nothing_out`,
`test_a_config_that_cant_be_read_leaves_nothing_out_and_says_why`,
`test_a_run_in_the_project_goes_without_what_it_leaves_out`,
`test_start_text_off_empty_on_the_launch_still_leaves_the_projects_out`,
`test_the_launcher_in_the_projects_list_is_passed_over_and_the_launch_goes_on`,
`test_a_queued_run_reads_the_list`, `test_a_launch_outside_every_project_reads_no_list`,
`test_a_resume_and_a_relaunch_read_the_list_as_it_is_then`,
`test_a_child_reads_the_list_as_it_is_then`,
`test_a_config_that_cant_be_read_warns_and_the_launch_goes_on`,
`test_an_older_projects_launches_as_before`, `test_the_row_is_no_catalog_row`. The road
tests use the installed projects with its real config file in the test's home
(`packages.left_out_by_project`), and change the list between launches.

Runs (cloud sandbox):

- the new file: 21 passed, 3 s;
- `test_start_text.py test_start_count.py test_replay.py test_fork.py test_start_preview.py
  test_new_agent.py test_launch.py test_page_start_count.py`, -n 2: 670 passed, 52 s;
- the whole launcher suite, -n 2: 14850 passed, 14 skipped, 620 s;
- `moxi-dev check --only names|refs|ruff|pronouns|machine` on packages/launcher: clean.

What S2 needed to know: the preview's line and the start count read `composition.values`,
which now hold `PROJECT_ROW`; the project's key is `values["project"]`.

## S2: preview and the page's start count name what comes from the project

Commit `fa55b167d` (launcher: preview and the start count say what the project leaves out).

What it built:

- `start_text.line`: the launch's own names, then the project's after `PROJECT_OFF`, a name
  both hold named once under the project: `start text off: notes; from project Kestrel:
  machines`, or `start text off: from project Kestrel: machines`. `NOTHING` and the old-turns
  and old-comms rules hold for both lists.
- `start_text.passed_line`: one line, `project Kestrel leaves out launcher, which is passed
  over: its text tells the agent who it is and what it was started for`; `moxi launcher
  preview` prints it after the start text line (`cli.py`).
- `start_count.Asked`: `project_off` and `project_key`. `counted(off)`, which the page calls
  with its switches' own list in place of the launch's, keeps the project's names off, so
  no switch brings one back in the count either.
- `start_count_page.py`: a row whose name the project leaves out has no switch; its `fixed`
  is `FROM_PROJECT`, "left out by project Kestrel". The page draws `fixed` already (no switch,
  the words in the row's note), so no web source changed and no built file either. The answer
  gained no key: the route's shape in `page.py` is unchanged.
- README: the `start_text_off = []` line now reads "a seat or project preset that holds it
  gets every start text its project doesn't leave out, whatever `[defaults]` names"; a new
  bullet says what a project's list does, on which roads, and what happens without projects
  or with a config it can't read; the preview paragraph and its example lines name the
  project's part and the passed-over line; the start count paragraph says such a row has no
  switch. CHANGELOG: one bullet at the top of `## Unreleased`.

Tests, added at this commit:

- `test_start_text_project.py` (31 in all now):
  `test_a_preview_names_what_comes_from_the_project` (6 cases),
  `test_a_preview_where_no_start_text_reaches_has_nothing_to_take_away`,
  `test_the_passed_over_launcher_is_one_line`, and
  `test_moxi_launcher_preview_in_the_project_says_it_leaves_machines_out` (2 cases: no
  `start_text_off`, and `start_text_off = []` in `[defaults]`). That last one is the
  done-when: a real `moxi launcher preview` (`cli.main(["preview"])`) in the project's folder
  with the installed projects and turns, which prints `start text off: from project Kestrel:
  machines`, the passed-over line once, and `MOXI_TURNS_START_TEXT_OFF='["machines"]'` in the
  session's environment, so turns drops machines' text from that session.
- `test_page_start_count.py`:
  `test_what_the_project_leaves_out_has_no_switch_and_stays_off`, through the page server:
  the project's row has `fixed` "left out by project Kestrel", and turns' count is asked with
  the project's name off for a body `off` of `[]` and of `["comms"]`.

Runs (cloud sandbox):

- `test_start_text_project.py test_page_start_count.py test_start_text.py
  test_start_count.py`, -n 2: 143 passed, 16 s;
- the whole launcher suite, -n 2: 14861 passed, 14 skipped, 637 s;
- launcher's browser tests in Chromium (`-m browser -n 2`), all 597, in three parts by file:
  199 passed in 510 s; 199 passed in 893 s; 199 passed in 601 s (the files of each part are
  listed under owed: in the Hand-in section's commands);
- `moxi-dev check --only names|refs|ruff|pronouns|machine|times|starts` on
  packages/launcher: clean;
- `moxi-dev check --only lint packages/launcher` (import rules and deptry): pass;
  `moxi-dev check --static`: every step passes for the code (tags, refs, names, ruff,
  release, pronouns, times, reads, starts); its machine-text step refused only a home folder
  this report named before it was committed, now written without one.

No render test: this stage changes no page's files (web/, page.py or pagehandlers.py). No
timed test was added or changed, so none needed five repeats.

## Decisions the design left open

- **A projects config that can't be read: the launch goes on, leaving nothing out, and
  warns.** Weight: minor. Section 8.3 says launches are "as today" without projects or with
  one too old; a config that can't be read is treated the same, since refusing would stop
  every launch in every project for a typo in a file, and a text that stays does no harm. A
  person learns of it from the launch's warning, printed by `moxi launcher run` and preview
  and carried on the launch's result (`the packages project K leaves out can't be read, so
  it leaves none out: <projects' reason>; <its fix>`), and from the launcher's log. It
  forecloses nothing: refusing instead is a change in `start_text.project_off`'s caller.
- **The project's names are kept in the composed values under `start_text_off_project`**,
  which the launch row records, and a replay replaces them with the list read then. Weight:
  minor. It gives the launch log what the session went without; it is no catalog row and no
  preset can set it.
- **The order of the stamp is the launch's own names, then the project's.** Weight: minor;
  turns reads it as a set. It keeps every existing stamp as it was.
- **An unknown name in a project's list is not warned of; one in the launch's own list still
  is.** Weight: minor. The note says a name may be one that isn't installed; warning at every
  launch for a package the person unticked and later removed would be noise.
- **The page shows a project's text as a row with no switch, "left out by project K", and no
  new key in the answer.** Weight: minor. It names what comes from the project with no change
  to the page's sources or the route's shape. A line of its own on the page (as "off for
  every agent" has) would need a web change and a render test; it forecloses nothing.
- **A launch from the page compares its resolution with the box's (`launch_resolution`);
  the project's list is not in that digest.** Weight: minor. A list changed between the box
  and the press is read at the launch itself, so the session gets the list as it is then;
  the box just doesn't say "what will run has changed" for it.
- No switch was added; nothing to record with `moxi rounds switch`. No deploy step.

## The cloud session

- The notes copy: `moxi-notes`, in the folder that holds the moxi checkout; 746M, 35928 files outside
  `.git`. It was already cloned when this session's first command ran (its folder was made
  at 00:19:24 UTC, six seconds before), so its clone time can't be told from here. Files read:
  `notes/designs/home-project-form/cloud-prompt-b7.md`, `brief-b7-build-1.md`,
  `base-b7-1.md`, `note-b7.md`, `slices-b7.txt`, `design.md` (sections 8 to 11 and its data
  block), `lead-notes.md` and `round-note.md` (the B7 lines, by grep). No file the brief, the
  note or the design sent me to was missing. No earlier stage's report was read: none is B7's,
  and the brief names none for this stage.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
  - Windows (mini-2) and macOS (mac-1) runs: no test machines here;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: no repo rules here;
    commits carry `[skip ci]` and no trailers;
  - the commit and module-shaping skills: not here. From CONTRIBUTING.md: the new public
    names in `start_text` (`PROJECT_OFF`, `PROJECT_ROW`, `PROJECTS_INTERFACE`, `PASSED`,
    `UNREAD`, `ProjectOff`, `own_names`, `passed_line`, `project_names`, `project_off`) are
    in its `__all__` in sorted order; no new environment variable, config key, flag or verb;
    `Resolved` gained one field with a default; no new import of projects;
  - Firefox and WebKit browser runs, a render set, and a look at a render test's picture.
- What I installed or worked around, each with its time: `native-tls` for uv and a `checker`
  user with uv, the CA bundle and the checkout's ownership (under 1 minute); tini from apt
  (about 1 minute); Playwright wanted Chromium revision 1248 and the sandbox has 1243, linked
  under that name in checker's cache (1 minute); `uv run` re-synced the venv after a `chown`,
  so the checks ran with `--no-sync` to keep a running test suite's venv still (no time
  lost); a foreground command ends at 10 minutes here, so the suites and browser parts ran
  detached with logs in the test user's home (none of mine still runs).
- Times (UTC, 2026-12-30): first command 00:19:30; last push of code 01:43:45, of this report just after 01:44. Test and check runs
  took about 75 of the 85 minutes of wall time, with my own work done while they ran: the baseline suite 10.6 min, the two whole suites
  10.3 and 10.6 min, the browser parts 8.5, 14.9 and 10.0 min, `--static` 3.1 min, the smaller runs
  and checks about 5 min.
- My token count, taken at 01:43:52 UTC from this session's transcript (the newest `.jsonl` under
  root's `.claude/projects`), each assistant record once per message id: input_tokens 274,
  cache_read_input_tokens 25,395,002, cache_creation_input_tokens 216,421, output_tokens
  66,641, in 146 requests.

## Hand-in

state: done
left: none
owed: Windows run of the launcher suite on mini-2, from the repository's root: uv run --locked python -m pytest packages/launcher -n 2
owed: macOS run of the launcher suite on mac-1, from the repository's root: uv run --locked python -m pytest packages/launcher -n 2
owed: launcher's browser tests in Firefox and in WebKit, from the repository's root, each with the engine picked as the ui README's `--browser` row says (not checked here): uv run --locked python -m pytest packages/launcher -m browser -n 2 --browser firefox, then the same with --browser webkit
owed: the scoped check of the tip by the lead or the queue: moxi rounds check moxi/home-project-form B7 --wait
owed: the Commit-Check trailers of moxi repo rules, which this sandbox can't run: the commits carry none

Both slices are built and pushed on `claude/cloud-build-hpf-b7`: S1 in `3ff347b33`, S2 in
`fa55b167d`, this report in the commit after them. Nothing is left uncommitted. The launcher's
whole suite (14861 passed, 14 skipped) and all 597 of its browser tests in Chromium pass at
`fa55b167d`, run here on Linux. The Chromium runs were made in three parts by file:

- uv run --locked python -m pytest packages/launcher/tests/test_browser_agents.py packages/launcher/tests/test_browser_home_launches.py packages/launcher/tests/test_browser_tools.py packages/launcher/tests/test_browser_home_running.py packages/launcher/tests/test_browser_home_cloud.py packages/launcher/tests/test_browser_start_cost.py packages/launcher/tests/test_browser_title.py packages/launcher/tests/test_browser_phone_running.py packages/launcher/tests/test_browser_home_launch_names.py packages/launcher/tests/test_browser_home_steady.py packages/launcher/tests/test_browser_components.py packages/launcher/tests/test_browser_home_asks.py -m browser -n 2
- uv run --locked python -m pytest packages/launcher/tests/test_browser_home_address.py packages/launcher/tests/test_browser_home_options.py packages/launcher/tests/test_browser_home_where.py packages/launcher/tests/test_browser_home_plus.py packages/launcher/tests/test_browser_home_preset_names.py packages/launcher/tests/test_browser_home_added.py packages/launcher/tests/test_browser_home_fill.py packages/launcher/tests/test_browser_home_title.py packages/launcher/tests/test_browser_home_panel_feed.py packages/launcher/tests/test_browser_home_recent_sessions.py packages/launcher/tests/test_browser_home_band.py packages/launcher/tests/test_browser_home_beside_usage.py packages/launcher/tests/test_browser_queue_counts.py -m browser -n 2
- uv run --locked python -m pytest packages/launcher/tests/test_browser_home_launch.py packages/launcher/tests/test_browser_home_sheet.py packages/launcher/tests/test_browser_project_facts.py packages/launcher/tests/test_browser_home_child_presets.py packages/launcher/tests/test_browser_home_presets.py packages/launcher/tests/test_browser_home_preview.py packages/launcher/tests/test_browser_home_recents.py packages/launcher/tests/test_browser_home_line_seat.py packages/launcher/tests/test_browser_home_name.py packages/launcher/tests/test_browser_home_agent_names.py packages/launcher/tests/test_browser_queue.py packages/launcher/tests/test_browser_slot.py packages/launcher/tests/test_browser_home_clip.py -m browser -n 2

No render set is owed: the stage changes no page's files. The finish is the lead's to
queue; nothing of the round store was run here.
