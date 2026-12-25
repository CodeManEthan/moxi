effort: high

# New agent: an agent's own folder

Start commit: `418dc17c0114805a85ec326dfb22c8a0cdee8dc4` ("Merge branch
'loadout-asks-the-placer'"). One build commit sits on top of it, then this report.

## What was built

New agent on Home's Agents row has an `Its own folder` choice. One press makes three
things: the folder `<agents_dir>/<name>`, a projects row of kind `agent` at it, and the
seat preset `{identity = name, project = name}`. If any of the three fails, the ones
already made are taken back, and the answer says what, if anything, stays.

### Files

| File | New or changed | What it holds |
|---|---|---|
| `packages/projects/src/moxi_projects/agent_projects.py` | new | `agents_dir()`, `make_agent_project(key, *, from_page=False)`, `check_inside`, `take_back(made)`, and the order of the checks and writes |
| `packages/projects/src/moxi_projects/api.py` | changed | Interface 4: the `AgentsDir` and `MadeProject` records, and `agents_dir`, `make_agent_project`, `take_back`, which load `agent_projects` late, as `kinds()` does |
| `packages/projects/src/moxi_projects/module.py` | changed | `INTERFACES = frozenset({1, 2, 3, 4})`; docstring and the SETTINGS comment |
| `packages/projects/src/moxi_projects/settings.toml` | changed | `[agents_dir]` (type path, default "", label "Agents folder"), above `[chat.read]` |
| `packages/projects/src/moxi_projects/settings.py` | changed | `agents_dir()`, right after `read()`: the normalised path, or None when unset |
| `packages/projects/README.md`, `CHANGELOG.md` | changed | Interface 4, and the section "An agent's own folder" |
| `packages/launcher/src/moxi_launcher/new_agent.py` | new | `GET /api/agents-dir` (`read_agents_dir`) and `POST /api/new-agent` (`save_new_agent`) |
| `packages/launcher/src/moxi_launcher/page.py` | changed | The two routes, with the shapes `AGENTS_DIR`, `NEW_AGENT`, `NEW_AGENT_MADE` (path marks on paths, scrub marks on texts), and the docstring's route list |
| `packages/launcher/src/moxi_launcher/module.py` | changed | The OPTIONAL clause for projects gains "and New agent can make an agent its own folder" |
| `packages/launcher/web/src/agents-model.ts` | changed | `Where`, `AgentsDir`, `parseAgentsDir`, `ownUsable`, `whereChoices`, `firstWhere`, `WHERE_LABELS`, `whereLine`, `folderProblem`, `newAgentPost`, `newAgentOutcome` |
| `packages/launcher/web/src/agents.ts` | changed | The form: the "Where it works" radiogroup, both reads on open, the own-folder save, the `data-folder` line with `Open Settings`, Cancel disabled while saving |
| `packages/launcher/src/moxi_launcher/web/agents.js`, `build-stamp.txt` | rebuilt | By `npm run build` |
| `packages/launcher/README.md`, `CHANGELOG.md` | changed | The New agent sentence, and a paragraph on the two routes |

No `web/src` file outside `agents.ts` and `agents-model.ts` changed, so there are no
unforeseen web/src files. None of these were touched: launcher `pagehandlers.py`
(only read and called), `filtered`, `FILTERS`, `#allView`, `#openAll`, `project-facts.ts`,
`facts-model.ts`, `facts-reads.ts`, and projects' `page.py`, `pagehandlers.py` and `web/`.

### How one press runs

1. launcher reaches projects only via `moxi.modules.load("projects", interface=4)`,
   after `available`. If projects is missing, older or broken, `own_folder` is false and
   the form is exactly as before.
2. Presets are read and the seat is checked. A seat whose name or identity matches the
   name in any case refuses. `check_preset` runs on the seat; the project it names
   doesn't exist yet, so that one problem is filtered out.
3. projects runs `make_agent_project(name, from_page=True)`:
   - the page check against the core's terminal record;
   - projects' name rule;
   - the agents folder, read with a direct stat;
   - `plan_add` and `check_inside`;
   - free of every project's key and root, and of every entry of the agents folder, in
     any case;
   - `os.mkdir` of the agents folder if only its last part is missing, then
     `os.mkdir(root)`;
   - the insert, in one store transaction that checks the key and the root again.
4. `presets.save("seat", name, ..., create=True)`. If it raises anything, even an
   interrupt, `take_back` runs before the refusal goes back or the interrupt is raised
   again.

Folders are only ever taken back with `os.rmdir`.

## Tests and what each proves

### projects `tests/test_agent_projects.py` (new; 46 tests with parameters)

- `test_one_act_makes_the_dir_and_an_agent_project_at_it_and_no_repository`: the folder
  is made, the row has kind `agent`, there is no `.git`, and the record is read-only.
- `test_a_contributions_notes_default_applies_and_its_preset_answer_is_not_acted_on`:
  defaults from `prepare` apply. A contribution's preset answer is not acted on (its
  marker file is absent).
- `test_a_contribution_whose_defaults_raise_stops_the_act_before_anything_is_made`:
  gives `Broken`; the tree and the store are unchanged.
- `test_an_absent_agents_dir_is_made_when_its_parent_is_there` and
  `test_an_agents_dir_whose_parent_is_absent_is_not_made`: only the last part is ever
  made.
- `test_a_tilde_in_the_setting_is_the_home_dir`: `~` is read through HOME and USERPROFILE.
- Refused with the tree and the store compared before and after:
  - `test_no_setting_is_no_agents_dir_and_nothing_is_made`
  - `test_a_setting_that_cant_be_read_is_refused_in_its_own_words` (a relative path)
  - `test_an_agents_dir_that_is_a_file_is_refused`
  - `test_an_agents_dir_that_doesnt_answer_is_refused`
  - `test_no_name_is_refused` ("" and spaces)
  - `test_a_name_that_cant_be_a_dir_on_every_system_is_refused` (`../x`, `a/b`, `a\b`,
    `C:x`, `two words`, `con`, `nul.txt`, `x.`, `.x`)
- `test_a_root_outside_the_agents_dir_is_refused_by_the_check`: `check_inside`, called
  directly.
- `test_a_name_a_project_holds_in_another_case_is_refused` and
  `test_a_root_a_project_holds_is_refused`.
- `test_an_entry_of_the_agents_dir_in_another_case_is_refused_and_stays`: an empty
  folder, a file, and a broken link (skipped where no link can be made) are refused and
  left as they were.
- `test_a_dir_that_cant_be_made_is_refused_with_the_systems_words` (EACCES, ENOSPC,
  ENAMETOOLONG) and `test_an_agents_dir_that_cant_be_made_is_refused_and_nothing_is_made`.
- Insert failures, with the agents folder there before or made by the act; the agent's
  folder (and an agents folder the act made) is taken back:
  - `test_a_locked_store_takes_the_dir_back` (Busy, in projects' words)
  - `test_a_name_taken_at_the_last_moment_takes_the_dir_back`
  - `test_an_interrupt_in_the_insert_takes_the_dir_back_and_is_raised_again`
- `test_twenty_acts_at_once_with_one_name_in_two_spellings_make_one`: 20 threads at a
  barrier with Tax-Helper and tax-helper. Exactly one is made; the rest are refused.
- `take_back`:
  - `test_take_back_takes_the_project_and_its_dir`
  - `test_take_back_leaves_a_dir_with_something_in_it_and_says_so`
  - `test_take_back_leaves_a_row_changed_since_with_its_dir`
  - `test_take_back_on_a_locked_store_keeps_both`
  - `test_take_back_of_a_row_already_gone_takes_the_dir`
  - `test_take_back_leaves_an_agents_dir_it_made_that_holds_another_agent`
- `test_from_the_page_a_terminal_whose_config_dir_differs_refuses` and
  `test_without_from_page_the_page_check_is_not_asked`.
- `test_the_module_offers_interface_4_with_the_agent_calls`: through `moxi.modules.load`.

### launcher `tests/test_new_agent.py` (new; 19 tests)

- `test_one_press_makes_the_dir_the_agent_project_and_the_seat_that_starts_there`:
  through the loopback routes. Covers the read, the answer, the folder (no `.git`), the
  project's kind and root, the seat TOML, the `resolve(...).cwd` of the seat (equal to
  the root), and `/api/agents` reporting `works: "own"`.
- Seat refusals, with nothing made:
  - `test_a_seat_holding_the_name_in_another_case_refuses`
  - `test_a_seat_whose_identity_is_the_name_refuses`
- `test_a_name_only_a_project_preset_knows_is_no_refusal`.
- `test_a_presets_file_that_is_not_toml_refuses_and_nothing_is_made`.
- `test_a_name_projects_refuses_keeps_projects_words` ("", "a b", "con").
- `test_no_agents_dir_set_is_said_by_the_read_and_refused_by_the_act`.
- `test_a_dir_already_there_refuses_and_stays`.
- A preset save that fails takes back both, and the presets file stays byte for byte:
  - `test_a_preset_save_refused_takes_back_the_dir_and_the_project` (busy)
  - `test_a_preset_save_that_raises_takes_back_both_and_is_answered_as_unexpected`
  - `test_an_interrupt_in_the_preset_save_takes_back_both_and_is_raised_again`
- `test_a_seat_saved_by_another_between_the_project_and_the_preset_stays`.
- `test_what_the_take_back_leaves_comes_in_left`.
- `test_without_projects_at_interface_4_there_is_no_own_dir_and_presets_save_as_before`:
  projects absent, older or broken.
- `test_the_gateway_reaches_neither_route_and_the_act_holds_the_preset_hold`.

### Node `web/test/agents.test.mjs` (changed; 5 tests added, 20 in all)

- The choices while the agents folder can be used, with and without projects.
- A folder that can't be used: today's choices, plus the line.
- No projects at the interface, or a failed read: today's form.
- Which route each choice posts to.
- The outcome words: a refusal with and without `left`, no answer, and a save with a
  warning.

### Browser `tests/test_browser_agents.py` (changed; 8 tests added, 14 in all)

These run through a real ui shell, with fixtures and fakes only.

- `test_its_own_place_makes_the_dir_and_the_tile_and_all_agents_say_so`: the radiogroup,
  the picked choice, the line naming the path, the folder on disk, the status naming it,
  the seat TOML, and All agents' "Works in" saying `own folder`. Then the tile says
  `own folder` once one ended launch is seeded through the kit, so the tile fits the
  row.
- `test_a_dir_already_there_is_refused_and_the_form_stays_filled`.
- `test_a_double_press_sends_one_request`.
- `test_two_pages_with_one_name_at_once_make_it_once`: one status, one alert, one folder.
- `test_with_no_agents_dir_set_the_form_is_todays_and_open_settings_leads_there`.
- `test_a_dropped_answer_says_it_isnt_known_whether_it_was_saved`: an aborted request.
- `test_the_keyboard_alone_gets_through_the_form`.
- `test_new_agent_with_a_long_agents_dir_cuts_off_no_text_at_any_width` (render): the form
  open on a long agents folder path, with `ui_clip_check` at 390, 1280, 1440 and 1920 px
  in light and dark.

The fixture `set_agents_dir` writes `agents_dir` into the shell's projects config and
records the shell's terminal environment. Afterwards it removes the setting, restores the
presets file and removes the `agent` projects. The folders stay under the shell's temp
home.

## Suites

All runs use umask 022, as a non-root user, through `uv run --locked --all-packages pytest`
in each package's folder.

| Suite | Passed | Failed | Skipped | Wall |
|---|---|---|---|---|
| projects, whole (`-n 4`) | 787 | 0 | 5 (Windows-only) | 21 s |
| launcher, whole, 6 parts of 40 files (`-n 4`) | 15366 (811 + 3094 + 2048 + 2989 + 2399 + 2025) | 0 | 8 | 497 s (31 + 78 + 136 + 86 + 92 + 74) |
| ui `test_settings.py`, `test_settings_save.py` (`-n 4`) | 117 | 0 | 0 | 71 s |
| ui `test_browser_settings.py`, `test_browser_settings_timed.py` (`-m browser -n 4`), first run | 71 | 1 | 0 | 307 s |
| the same, third run | 72 | 0 | 0 | 292 s |
| launcher `tests/test_browser_agents.py` (`-m browser -n 2`) | 14 | 0 | 0 | 72 s |
| Node `agents.test.mjs` | 20 | 0 | 0 | under 1 s |

Total, each suite at its last run: 16376 passed, 0 failed, 13 skipped.

After the whole suites ran, test functions and one fixture were renamed for the naming
rule, and the render test moved from a direct import to the `ui_clip_check` fixture. The
files touched by that were run again: projects `test_agent_projects.py` with `test_api.py`
(60 passed), launcher `test_new_agent.py` with `test_page.py` (126 passed), and the
browser file (14 passed).

### Five runs under `-n 2`

| Run | Browser agents (14) | projects `test_agent_projects.py` (46) | launcher `test_new_agent.py` (19) |
|---|---|---|---|
| 1 | passed, 100 s | passed, 8.5 s | passed, 6.7 s |
| 2 | passed, 113 s | passed, 7.8 s | passed, 6.0 s |
| 3 | passed, 113 s | passed, 9.4 s | passed, 6.5 s |
| 4 | passed, 113 s | passed, 8.0 s | passed, 6.1 s |
| 5 | passed, 110 s | passed, 7.8 s | passed, 5.8 s |

### Every failure and its cause

- **ui settings browser files, first run: one test failed.** Its name was not kept: the
  output was filtered to the count line. Re-running the last-failed test passed, and a
  third whole run of both files passed 72 of 72. The cause is not known. Those files
  read projects' settings, which now include `agents_dir`, but none of my lines are named
  in them.
- **While writing the tests:**
  - The 20-thread test read "can't be read now". `pagestat.look` answers None for a path
    whose earlier stat is still out in another thread. The act now stats directly in its
    own thread.
  - The two-pages test's first wait used a selector of its own. It now waits on a
    locator for the status or the alert.
  - The tile check found no tile: an agent that never started is last, and the row caps
    at 1120 px. One ended launch is now seeded.
- **`moxi-dev check --static`, first run: exit 1** on MX3, "uses folder or directory", for
  42 identifiers in my files. Fixed by renaming.
- **`moxi-dev check --only lint`, first run: exit 1.** In launcher:
  `tests.test_browser_agents -> moxi_ui`. Fixed with the `ui_clip_check` fixture. The
  moxi-dev failure (below) was there before.

## Checks

- `uv run --locked moxi-dev check --static`, from the repo root: **exit 0**.
  `tags pass | refs pass | names pass | ruff pass | release pass | pronouns pass | machine pass | times pass | reads pass | starts pass | total 296.1s | exit 0`.
  Its "reads: unread in ..." lines say "which fails nothing" and come from many packages.
- `uv run --locked moxi-dev check --only lint`, from the repo root: **exit 1**, failing on
  moxi-dev only:
  `tests/test_kit.py:960:12: DEP001 '_wmi' imported but missing from the dependency definitions`.
  That file is not mine and is unchanged from the start commit. launcher and projects
  pass.
- `npm ci`, then `npm run build` (only launcher's built files changed), then
  `npm run check`: "13 package(s), types and built files match".
- The publishing scan: see the final message of the session.

## Choices

Weights: small means local and easy to change; medium means it shapes an answer others
read.

- **The act stats the agents folder directly in its own thread, not through
  `pagestat.look`.** Medium. The bounded look answers None for a path whose earlier stat
  is still out, and that made concurrent acts refuse with "can't be read now". The read
  route still uses the bounded look. Forecloses nothing.
- **launcher's seat check drops `check_preset`'s `project`/`no-project` problem and its
  key-less `bad-name` problem.** Small. The project doesn't exist until step 3, and
  projects' name rule refuses more than the preset rule does, so the name is refused in
  projects' words. Forecloses nothing.
- **`warnings` carry only the plan's warnings, not the preset's** (such as "identity is
  ignored without comms"). Small. Forecloses nothing; adding them later is one line.
- **Every refusal from projects is `Refused`, and Busy keeps its type**, which launcher
  answers with code `busy`. Small.
- **The page-check line becomes `Refused(line)` with no fix, so its hint is "".** Small.
- **A ConfigError from the presets file reads "The agent's settings could not be saved:
  the presets file ..."**, and step 2's preset refusals use the same opening. Small.
- **A parent of the agents folder that is a file counts as "neither is the folder it
  would go in".** Small.
- **An agents folder that is no folder answers `exists: false`.** Small.
- **`AgentsDir` and `MadeProject` live in `api.py` and are in `__all__`.** Medium. They
  are part of interface 4's records from now on.
- **A name of only spaces counts as no name.** Small.
- **If `take_back` itself raises, launcher answers with one sentence:** "The project NAME
  and its folder PATH may still be there. Look on the Projects page." Small.
- **The tile test seeds one ended launch**, since the row shows a never-started agent
  last. Small, tests only.
- **Test names say `dir` where the prose says folder**, as the repo's naming rule asks.
  Small.

## Deploy

1. Release moxi-projects (interface 4) with moxi-launcher, or before it. A launcher
   without projects at interface 4 shows today's form.
2. Update both on the machine, then restart their page servers so the routes and
   settings load.
3. In Settings → Projects, set **Agents folder**. Until it is set, New agent shows the
   reason and `Open Settings`.

## Part 5's texts, as built

**`/api/agents-dir`** (reason, then fix; "Settings, under Projects" in each fix):

| Case | Reason | Fix |
|---|---|---|
| Unset | No agents folder is set, so Moxi has no place for this agent's folder. | Name one in Settings, under Projects. |
| Unreadable setting | The agents folder can't be read from projects' settings: KEY PROBLEM. | Correct it in Settings, under Projects. |
| Not a folder | The agents folder PATH is not a folder. | Name another in Settings, under Projects. |
| Parent missing | The agents folder PATH isn't there, and neither is the folder it would go in. | Make that folder or connect its drive, or name another in Settings, under Projects. |
| No answer | The agents folder PATH can't be read now. | Check its drive and your access to it, or name another in Settings, under Projects. |

**Refusals of the act:**

| Case | Problem | Hint |
|---|---|---|
| No name | An agent needs a name. | Give it one. |
| Name not portable | The name NAME can't be a folder's name on every system: FAULT. | the name rule |
| Taken by a project | The name NAME is taken by the project KEY. | Pick another name. |
| Taken by a seat (launcher) | The name NAME is taken by the seat preset SEAT. | Pick another name. |
| Entry already there | The agents folder already holds ENTRY, and Moxi leaves what it didn't make alone. | Pick another name, or add that folder yourself on the Projects page. |
| Folder not made | The folder PATH could not be made: WHY. | Check your access to PARENT, or name another in Settings, under Projects. |
| Store busy | The projects list is in use by another process. | Try again in a moment. |
| Preset save failed (launcher) | The agent's settings could not be saved: … | |
| No projects at interface 4 | An agent with its own folder needs Moxi's projects module, at a version that can make one. | Install or update it with moxi install projects. |

**`left` sentences:**

- `The project NAME is still in projects: WHY. Remove it on the Projects page.`
- `The folder PATH is still there: WHY. Remove it yourself if you don't need it.`

**The page:**

- Labels: `Where it works`, `Its own folder`, `No set place`, `In one of my projects`,
  `Open Settings`.
- The line under the choices:
  - "Moxi makes a folder with its name in PATH, and each launch starts there."
  - When the agents folder is absent: "Moxi makes PATH and in it a folder with its name,
    and each launch starts there."
- A save: "Saved NAME. Its folder is PATH. Start it from its tile." followed by any
  warnings.
- No answer: "Moxi didn't answer, so it isn't known whether NAME was saved. Look in All
  agents before you try again."

## What each failing step leaves

| Step that fails | What is left |
|---|---|
| Any check before the first mkdir (name, setting, folder, plan, free name, page check) | nothing |
| mkdir of the agents folder | nothing |
| mkdir of the agent's folder | nothing (an agents folder this act made is taken back) |
| The store insert, including Busy and interrupts | nothing (the agent's folder, and an agents folder this act made, are taken back). If that `os.rmdir` itself fails, the empty folder stays, and this answer doesn't say so. |
| The preset save | nothing when `take_back` succeeds. Otherwise the `left` sentences: the project if its row changed or the store is busy; the folder if it isn't empty or can't be removed. |

## Pinned test lines changed

- `packages/projects/tests/test_api.py:24`
  - old: `assert module.INTERFACES == frozenset({1, 2, 3})`
  - new: `assert module.INTERFACES == frozenset({1, 2, 3, 4})`
- `packages/launcher/tests/test_page.py`: lines added only.
  - `ROUTES` gains `"/api/agents-dir",` after `"/api/agents",`, and `"/api/new-agent",`
    after `"/api/name",`.
  - The act set gains `"/api/new-agent",` after `"/api/launch",`.
- `packages/launcher/tests/test_browser_agents.py`, the module docstring:
  - old: `only the box's comms name. New agent saves a seat preset under the name.`
  - new: `only the box's comms name. New agent saves a seat preset under the name, and, with an` /
    `agents folder set in projects' settings, makes the agent its own folder in one press.`
  - `test_new_agent_saves_a_seat_preset_in_a_project` is unchanged. Each added test that
    sets the agents folder removes the setting afterwards.
- `packages/launcher/web/test/agents.test.mjs`, the import list:
  - old: `actOf, allLabel, NAME_ONLY, editable, filtered, fitting, helpersOf, markOf, nameProblem, newAgentBody, ordered, parseAgents,` / `placeWords, projectChoices, rowReport, stateWord, twinLines, whereWords,`
  - new: `actOf, allLabel, NAME_ONLY, editable, filtered, firstWhere, fitting, folderProblem, helpersOf, markOf, nameProblem,` / `newAgentBody, newAgentOutcome, newAgentPost, ordered, parseAgents, parseAgentsDir, placeWords, projectChoices, rowReport,` / `stateWord, twinLines, WHERE_LABELS, whereChoices, whereLine, whereWords,`

## Tests whose claim changed

- `test_api.py::test_the_module_offers_interface_2_with_for_paths`: it now also claims
  interface 4 is offered.
- `test_page.py`'s route-table tests: they now claim the two routes, and that
  `/api/new-agent` is an act. The gateway set is unchanged.
- No existing assertion was weakened or removed.

## Test files for Windows and macOS runs

- `packages/projects/tests/test_agent_projects.py`. The broken-link case skips where no
  link can be made. The ENOSPC, ENAMETOOLONG and EACCES cases use stand-ins for
  `os.mkdir`. `~` is set through both HOME and USERPROFILE. On a filesystem that ignores
  case, the entry case is still refused by the case-folded listing.
- `packages/projects/tests/test_api.py`
- `packages/launcher/tests/test_new_agent.py`
- `packages/launcher/tests/test_page.py`
- `packages/launcher/tests/test_browser_agents.py` (marked `browser`)
- `packages/launcher/web/test/agents.test.mjs`
