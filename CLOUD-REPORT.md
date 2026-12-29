# B24 `agent-rows-start`: build report (cloud session)

Branch `claude/cloud-build-hd-b24`, from base `d19ec98dafc193edccc01f9bc73f50f4f78b837a`. One slice, one package (launcher).

## Slice 1: B24, each row of All agents starts, edits or runs again what it names

**Commits.** `141b006e` the slice; `18458f2b` gives the render test's three states addresses of their own (a test file only). Both end in `[skip ci]` and are pushed.

**What it built.**

- `web/src/agents-model.ts`: every act is an address under Home built with `boxRoute`, and carries its own name for a screen reader (`label`).
  - Running: `Open`, its newest launch, as before.
  - A seat: `Start` to `box/seat/<seat>`, `Edit` to `box/edit-seat/<seat>`.
  - A name only a project preset starts: `Start` to `box/preset/<preset>:<name>`, `Edit` to `box/edit-preset/<preset>` (it had none).
  - Settings from the log: `Run again` to `box/again/<again>`; with `again` null, `Start` to `box/name/<name>` with the `NAME_ONLY` title.
  - Folder gone: `Edit` of the row's own preset and no `Start`, a project preset included; an agent project whose folder is gone has no act.
  - `twinLines` now gives lines with acts. A name several presets start has one line per preset, the row's own first (`settings from seat preset planner`, `also the seat preset planner-codex`, `also the project preset crew in proj-a`), each with its own `Start` and `Edit`; a project preset's `Start` is under the row's name. While the name runs a line has `Edit` alone; `folder missing` takes only the `Start` of the row's own preset. With one preset no line with acts is added.
  - Names: the row's own acts are `Start <name>`, `Edit <name>`, `Open <name>`, `Run again <name>`; a line's are `Start <name> from seat preset <seat>`, `Start <name> from project preset <preset>`, `Edit seat preset <seat>`, `Edit project preset <preset>`; a helper's are `Edit helper <name>`, `Copy helper <name>`.
  - Helpers: `helpersOf` reads origin, `user`, `shadows`, `from` and the count, and gives null when `/api/presets` could not be read; `helperWords` and `helperActs` give the palette's words and acts (Edit on the user's own; Copy and Edit on a shipped one; none on a `conflict` origin). `NEW_HELPER` and `NEW_PROJECT_PRESET` are the two New links. `allLabel(0)` is `All agents`.
- `web/src/agents.ts`: the All agents link always stands; All agents is drawn in every state (`No agents yet.`, `The agents could not be read.`, nothing in place of the list while the first read is out), with `New project preset` under its heading and `Helpers` with `New helper` at its foot, `The helpers could not be read.` when that read failed. Lines draw their words whole (`overflow-wrap: anywhere`, no clamp, no ellipsis) with their acts beside them. The tiles use the same `actOf` and `editOf`.
- `src/moxi_launcher/agents_read.py`: each agent gains `again`. `logged(conn, by)` is one SQL statement: the grouping by name it had, left-joined to a second grouping of the launches that match `AGAIN`, which is `made_again`'s rule in SQL. `gather` keeps the newest `again` over every spelling a row joins.
- `src/moxi_launcher/page.py`: `again` declared in `AGENT`, with its comment.
- README (the part "The Agents row on Home" and the paragraph on `GET /api/agents`), one CHANGELOG entry under Unreleased that says the acts need the moxi-ui released with it. No version and no floor changed.
- The built web files (`agents.js`, `project-facts.js`, `prompt.js`, `build-stamp.txt`) are rebuilt with the root's lockfile (`npm ci`, `npm run build`, `npm run check`: "13 package(s), types and built files match").

**Where note-b24.md is out of date against the base.**

1. "Never beside the pins for Home": the pins are on main at the base (merge `fc2a6cb9`, branch home-pins), and each row of All agents carries `<moxi-ui-pin>`. Nothing to stop for.
2. The three branches it waits for are on main at the base: box-addresses (`32512b53`), project-agents (`c0887397`), rename-session (`04c44d25`).
3. `boxRoute` and the address grammar live in ui (`packages/ui/web/src/box-address.ts`); launcher's `address-model.ts` re-exports `boxRoute`. The states are as the note lists them, and each did what its name says in the browser tests here. Nothing in `prompt.ts` was touched.
4. The note does not say that a press on an act draws Home anew: ui's `navigate` shows the panel again, so the Agents row is a new element and All agents, opened by a button, was closed after every press. See decision 1.
5. Edit on a shipped helper opens a sheet whose button is `Create child preset`, since saving it makes a table of the user's own; the note calls both acts "edited".
6. `settings` is `log` for a name the log and an agent project both hold (the log comes before the agent project in the sources), so "an agent project with no preset and no launch" is the only row whose settings are `agent`.
7. The README's "about 40 ms" for a read over 14,000 launches: measured here (4 cores, this sandbox) the whole read takes 21 ms at the median of 15 reads (worst 92 ms); the log query alone went from 6.6 ms at the base to 15.1 ms, since it groups the log twice. The README now says "about 20 ms". The lead's computer may give another figure: `python -P` on a script that fills `launches` with 14,000 rows over 900 names and times `agents_read.read(200)`.
8. The file list: the four built web files change too, as the note says they don't count.

**Tests and the check, with results (all in this sandbox, Linux, Chromium).**

Every run: `runuser -u checker -- env … tini -s -- timeout -s INT -k 30 N uv run --locked python -m pytest <launcher paths>` from the repository's root, one pytest at a time, `-n 2`.

| what | result |
|---|---|
| launcher's whole plain suite, `packages/launcher/tests -n 2` | 14,684 passed, 10 skipped in 606 s |
| launcher's Node tests, `npm test --workspace packages/launcher/web` | 723 passed, 0 failed |
| `npm run check` | 13 package(s), types and built files match |
| Chromium, the four files the note names (`test_browser_agents.py`, `test_browser_home_child_presets.py`, `test_browser_project_facts.py`, `test_browser_home_address.py`), `-m browser -n 2` | 170 passed in 589 s |
| Chromium, launcher's other 32 browser files, in four parts | 51, 157, 110 and 85 passed (403), in 157, 467, 409 and 237 s |
| the 28 new or changed browser tests five times under `-n 2` (they wait on timers and on a page server) | 28 passed each time, 104 to 107 s a run; the last four runs are at the second commit |
| `uv run --locked moxi-dev check --static` | exit 0: tags, refs, names, ruff, release, pronouns, machine, times, reads, starts pass |
| `uv run --locked moxi-dev check --only lint packages/launcher` | sync pass, lint pass, no dependency issues |
| ruff and `--only names` on what was touched, before each commit | pass |

- No test is red here, and no timed test failed on its bound.
- The whole plain suite, the four-file run and the 32-file runs were made at the first commit's tree; the second commit changes three address strings and a docstring in `test_browser_agents.py`, and the five-repeat runs 2 to 5 ran with it. No suite was run a second time.
- `moxi-dev check --static` compares with a branch named `main`: the local `main` of this clone was set to the base commit for it. Nothing of that was pushed.
- The first Chromium run of `test_browser_agents.py` with the change (41 tests then) had one failure, the test the note names as holding the old words; it is changed.

**Red at the base, green here.** With `packages/launcher/src` and `packages/launcher/web/src` put back to the base and the tests as committed:

- Node, `web/test/agents.test.mjs`: the whole file fails to load at its import: `SyntaxError: The requested module '../src/agents-model.ts' does not provide an export named 'ACT_WORDS'` (0 pass, 1 fail). Here: its 41 tests pass.
- Python, `tests/test_agents_read.py`: 7 failed, 15 passed.
  - `test_again_is_the_newest_launch_that_can_run_again_past_every_kind_that_cant`: `row["again"]`, `KeyError: 'again'`
  - `test_again_is_null_when_no_launch_under_the_name_can_run_again`: `KeyError: 'again'`
  - `test_again_agrees_with_made_again_on_every_launch`: `AttributeError: module 'moxi_launcher.agents_read' has no attribute 'AGAIN'`
  - `test_again_is_the_newest_over_every_spelling_a_row_joins`: `KeyError: 'again'`
  - `test_the_log_is_read_in_as_many_queries_however_many_names_it_holds[3]` and `[300]`: `TypeError: logged() takes 1 positional argument but 2 were given`
  - `test_the_log_read_is_one_pass_over_a_large_log` (changed: it passes the user now): the same `TypeError`
- Browser: all 28 new or changed tests failed at the base (28 failed in 327 s). Their failing lines:
  - `test_all_agents_lists_a_name_in_a_seat_and_a_project_preset_once`: `expect(planner.locator("[data-twin]")).to_have_text(` (AssertionError: Locator expected to have text '['settings from seat preset plann)
  - `test_run_again_opens_the_box_on_the_launch_that_can_run_again_and_posts_nothing`: `assert (drifter["last_request"], drifter["again"]) == (RESUMED, AGAIN), drifter` (KeyError: 'again')
  - `test_the_lines_of_a_running_name_have_edit_alone_and_a_dir_gone_has_no_start`: `expect(busy.locator("[data-line]").get_by_role("link")).to_have_text(["Edit", "Edit"])` (AssertionError: Locator expected to have text '['Edit', 'Edit']')
  - `test_with_no_agent_or_the_agents_unread_all_agents_opens_and_makes_a_helper_and_a_project_preset[none]`: `expect(opener).to_have_attribute("aria-expanded", "false")` (AssertionError: Locator expected to have attribute 'false')
  - `test_at_390_px_every_act_can_be_pressed_and_nothing_scrolls_sideways_or_is_cut`: `expect(view.locator(f'tr[data-helper="{CHILD}"]').get_by_role("link")).to_have_text(["Copy", "Edit"])` (AssertionError: Locator expected to have text '['Copy', 'Edit']')
  - `test_with_no_agent_or_the_agents_unread_all_agents_opens_and_makes_a_helper_and_a_project_preset[unread]`: `expect(opener).to_have_attribute("aria-expanded", "false")` (AssertionError: Locator expected to have attribute 'false')
  - `test_when_the_helpers_cant_be_read_the_foot_says_so_and_both_new_links_stand`: `expect(view.locator("[data-helpers-unread]")).to_have_text("The helpers could not be read.")` (AssertionError: Locator expected to have text 'The helpers could not be read.')
  - `test_all_agents_with_every_kind_of_row_and_helper_with_none_and_unread_cuts_off_no_text[rows]`: `expect(view.locator(f'tr[data-helper="{name}"]').get_by_role("link")).to_have_text(acts)` (AssertionError: Locator expected to have text '['Edit']')
  - `test_all_agents_with_every_kind_of_row_and_helper_with_none_and_unread_cuts_off_no_text[none]`: `expect(view.locator("[data-no-agents]" if state == "none" else "[data-agents-unread]")).to_be_visible()` (AssertionError: Locator expected to be visible)
  - `test_all_agents_with_every_kind_of_row_and_helper_with_none_and_unread_cuts_off_no_text[unread]`: `expect(view.locator(f'tr[data-helper="{CHILD}"]')).to_be_visible()` (AssertionError: Locator expected to be visible)
  - `test_from_all_agents_a_shipped_helper_is_copied_and_edited_your_own_edited_and_a_new_one_made`: `expect(shipped.get_by_role("link")).to_have_text(["Copy", "Edit"])` (AssertionError: Locator expected to have text '['Copy', 'Edit']')
  - `test_each_preset_of_a_name_starts_its_own_and_a_project_preset_under_the_rows_name` (8 cases) and `test_each_edit_opens_its_own_sheet_in_one_press` (9 cases): the link by its name is not there (`expect(link).to_have_text("Start")` / `("Edit")`, element not found).

**Done-when, one by one.**

| done-when | test |
|---|---|
| Node: each kind of row and its acts with their addresses; two seats, two project presets, a seat beside a project preset; a name with `/`, `:` or a space; `again` null | `agents.test.mjs`: "a running agent opens…", "a name only a project preset starts…", "a name only the log knows…", "a name with a slash, a colon or a space…", "a seat beside a project preset…", "a name several seats share…", "two project presets with one name…", "while a name runs…", "an agent project whose folder is gone…", the three helper tests |
| Python: `again` skips each kind, gives the newest before them, null with none, agrees with `made_again`, queries the same with 3 and 300 names | `test_agents_read.py`: the five `test_again_*` and `test_the_log_is_read_in_as_many_queries…[3|300]` |
| Browser: two seats, two project presets, a seat beside a project preset each start and edit their own; the preview has that preset and, for a project preset, the row's name | `test_each_preset_of_a_name_starts_its_own…` (8), `test_each_edit_opens_its_own_sheet_in_one_press` (9) |
| Browser: `Run again` on a name only the log knows opens the box on the right launch, nothing posted | `test_run_again_opens_the_box_on_the_launch_that_can_run_again_and_posts_nothing` |
| Browser: each Edit opens its sheet in one press | `test_each_edit_opens_its_own_sheet_in_one_press` |
| Browser: no agent, and `/api/agents` failing: All agents opens, a helper and a project preset are made | `test_with_no_agent_or_the_agents_unread_all_agents_opens_and_makes_a_helper_and_a_project_preset[none|unread]` |
| Browser: a shipped helper copied and edited, the user's own edited, a new one made, from All agents | `test_browser_home_child_presets.py::test_from_all_agents_a_shipped_helper_is_copied_and_edited_your_own_edited_and_a_new_one_made` |
| Browser at 390 px: every act pressed, no sideways scroll, `check_clipped`, a 120-character name three presets start | `test_at_390_px_every_act_can_be_pressed_and_nothing_scrolls_sideways_or_is_cut` |
| One render test: every kind of row and helper, no agent, agents unread | `test_all_agents_with_every_kind_of_row_and_helper_with_none_and_unread_cuts_off_no_text[rows|none|unread]`. Here it ran as the clipped-text check only: **no picture was written or looked at**, so "say what differs from the words above" is owed |

Tests the note says should pass unchanged: `test_all_agents_keeps_a_row_level_when_wide_and_its_words_whole_on_a_phone` passes as it is; `test_browser_project_facts.py` and `test_browser_home_address.py` pass unchanged.

**The addresses for the picture set.**

- `ui:#agents` (the earlier render test, on its own shell: a seat beside a seat and a project preset now shows three lines with acts; `kestrel-lead` has Edit).
- `ui:#agents?rows`, `ui:#agents?none`, `ui:#agents?unread`: the new render test's three states. Each opens All agents whole; the query only gives each shot a name of its own.
- `/m/ui/` itself: the tiles' acts (Run again on a name only the log knows), and `All agents` with no number on a shell with no agent.
- What a press reaches, each with All agents open under the box: `/m/ui/box/seat/<seat>`, `/m/ui/box/preset/<preset>:<name>`, `/m/ui/box/again/<launch>`, `/m/ui/box/edit-seat/<seat>`, `/m/ui/box/edit-preset/<preset>`, `/m/ui/box/edit-helper/<helper>`, `/m/ui/box/new/helper`, `/m/ui/box/new/helper/<helper>`, `/m/ui/box/new/project-preset`.

**Changed test files, to run on Windows and macOS.** `packages/launcher/web/test/agents.test.mjs`, `packages/launcher/tests/test_agents_read.py`, `packages/launcher/tests/test_browser_agents.py`, `packages/launcher/tests/test_browser_home_child_presets.py` (this last module skips on Windows as a whole, as before). The new tests in `test_browser_agents.py` use no fake harness: the preview is answered by the test, so a press starts nothing, and they have no platform skip. No path separator and no clock format is compared.

**What a next slice must know.** There is none in this stage. For B25 and B28: `actOf`, `editOf`, `twinLines`, `ownPreset` and `helperActs` in `agents-model.ts` are where an agent's acts are worked out; `again` is on every agent of `/api/agents`.

## Decisions the design and the note left open

1. **All agents stays open across a press.** A press puts Home on a box address and ui draws the page anew, so All agents was closed after every Start, Edit, Copy or New, and the helpers' acts would each have cost a press on `All agents` again. The row now remembers, for the document, whether All agents was open and on which project, and a row placed on a `/box/` address opens it so again, without scrolling to it. Any other address opens Home with it closed, as before. Weight: medium; it is behaviour nobody asked for. Forecloses nothing: it is one module-level value in `agents.ts`.
2. **All agents reads again when the pointer or the focus comes into it**, the agents at most once in 5 s (the row's own limit) and the helpers likewise. Nothing tells the row that a side sheet saved a preset or a helper (no topic; the page code of the box is not this stage's), so without it the foot showed the old helpers until All agents was opened again. Weight: small. A `presets` topic from the page server would be the better way and would replace it.
3. **A Start that applies no preset on an agent project's name has its own title**, `NAME_AND_PLACE` ("Opens the box with this name and its own folder…"), since `box/name` puts the project's place on and `NAME_ONLY` would say less than happens. Weight: small.
4. **`settings from …` for a name whose settings are the log's** says `its newest launch that can run again`, or, with `again` null, `the box, with this name alone`; it said `its last launch`, which is seldom the launch that runs. Weight: small.
5. **A name the log and an agent project hold whose folder is gone has no act**, also when a launch could run again: the note keeps "an agent project whose folder is gone still has no act", and the launch would start in the folder that is gone. Weight: small.
6. **A running row keeps `Edit` beside `Open`** at the row's own level, as before; the note speaks only of the lines.
7. **A helper's words keep `not attached`** where none attaches it (All agents said so before; the palette says nothing there), and add the origin, `replaces the shipped …` and `from …` as the palette has them. `HELPER_SHADOWS` is a constant of `agents-model.ts`, held equal to the sheet's `SHADOWS` by a Node test, so the Agents row's bundle does not take in the sheet's model.
8. **While the first read of `/api/agents` is out**, All agents shows its heading, `New project preset` and the helpers, and nothing in place of the list. The note names words only for none and for unread.
9. **`again` in one SQL statement that groups the log twice** (a join of two groupings), not one pass: SQLite gives the row of a `MAX` only when it is the one aggregate. It is still one query whatever the number of names, which the test holds, and the 15,000-launch bound of 2 s holds with wide room (see the measure above). `json_valid` guards the two `json_type` reads. `logged` takes the user as a second argument.
10. **The render test's `unread` state is a real failed read**, so a shot run shows it: its shell's launch log has its name column renamed, and every other read of that log on that Home fails too (Sessions, Launches). The picture therefore shows more red than the agents alone. A shell on which only `/api/agents` fails would need a hook in the page server, which this stage does not add. Weight: small; the lead may rather drop the state from the picture set.
11. **Without the skills** (module-shaping, the commit skill): the public surface added is one field of `/api/agents` (`again`, nullable, additive, declared in `page.py`, documented in the README) and links to addresses ui already takes; no config key, flag, verb or script. Names follow CONTRIBUTING.md (a test's name said "folder" and was renamed for the naming check). The commit has no trailers and no `Commit-Check` line: `moxi repo rules` is not here.

No switch was added: nothing is off by default and nothing needs a step after landing, beyond the moxi-ui release the CHANGELOG names.

No deploy step for the lead.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout: 726M (`du -sh`), 34,821 files outside `.git` (34,854 with it), at commit `8ac175b2`. How long its clone took can't be told from here: it was there before the first command. Read: `notes/designs/home-design/cloud-prompt-b24.md`, `brief-b24-build-1.md`, `base-b24-1.md`, `note-b24.md` (all four whole), `slices-b24.txt`, `design.md` (sections 4.1 and 4.3 around the agents list, section 8's entries for B13, B23 and B24, the stage table's B24, the rows R18, E27 and E28), `lead-notes.md` (`#b13-cut`, `#b23-b24-notes`, `#b16-cloud`, `b23-encoded-addresses`). **Not read, though the brief sends a builder there:** the earlier stages' build reports (`b*-build.md`), to keep the context for the build; the note and the code at the base were taken as enough. Sent to and not there: the module-shaping skill and the commit skill (no skill is in the copy), and `~/notes/home/moxi/reports/build-notes-home-design-b13.md`, named in `lead-notes.md#b13-cut` (its B24 scope is note-b24.md, so the build went on without it).

**What this session could not do that a builder on the lead's computer does.**

- The rounds commands (claim, next, check, merge-target, finish, switch): none run; no switch was to record.
- The test machines: no Windows run on mini-2 and no macOS run on mac-1.
- The commit step: no `moxi repo rules`, so no `Commit-Check` line; the messages are in the repository's style and end in `[skip ci]`.
- Skills: none loaded; CONTRIBUTING.md was read in their place (decision 11).
- The render set, a look at any picture, Firefox and WebKit: not made.

**What had to be installed or worked around, with the time it cost.**

- `native-tls = true` in `/etc/uv/uv.toml`, the user `checker`, copies of `uv` and the certificate bundle, `tini` from apt: under 1 minute.
- The first `uv run --locked` built the workspace's packages, and `npm ci`: about 2 minutes together, in the background.
- Chromium: Playwright here asks for revision 1248 and the sandbox has 1243; `chromium-1248` and `chromium_headless_shell-1248` under `/home/checker/.cache/ms-playwright` are links to the 1243 folders. Every browser test ran on it. Under 1 minute.
- A foreground command ends after 2 minutes here unless given a longer limit, so every long run went detached with a log, as the prompt allows; nothing of it is still running.
- Commands that run moxi code outside pytest (the checks, the measure) ran with `HOME`, `MOXI_HOME` and the XDG folders in `/home/checker/scratch/home` and `MOXI_ANCHOR_HOME` inside it.
- `git stash` of the source to show the tests red at the base printed two built files into the session: about 20k tokens of context lost, no harm to the tree.

**Times (UTC).** First command 09:27:28. First push 10:07 (`141b006e`), second 10:50 (`18458f2b`), the report's push right after 10:50:38. Of about 85 minutes of wall time, about 70 were test and check runs (the Chromium runs alone about 50).

**Token count.** From `/root/.claude/projects/-home-user/d4527fa1-6572-5f7a-8df7-8b7d57114407.jsonl`, each assistant message id once, taken at 10:50:38 UTC: `{'input_tokens': 167, 'cache_read_input_tokens': 23413796, 'cache_creation_input_tokens': 323511, 'output_tokens': 112383} requests 88`. The context passed the prompt's mark of about 250k tokens during the last test runs; the work in hand needed only its commit and this report, so it was finished and nothing new was started.

## Hand-in

state: done
left: the earlier stages' build reports in the round folder were not read
left: no picture of the render test was written or looked at, so what the pictures differ in from the note's words is not said
owed: the Windows run of the changed tests: on mini-2, in the package's folder, `uv run --locked --all-packages pytest tests/test_agents_read.py tests/test_page.py tests/test_new_agent.py -n 4` and `uv run --locked --all-packages pytest tests/test_browser_agents.py tests/test_browser_project_facts.py tests/test_browser_home_address.py tests/test_browser_home_child_presets.py -m browser -n 4`
owed: the macOS run of the same two commands, on mac-1
owed: the Firefox run: `uv run --locked python -m pytest packages/launcher/tests/test_browser_agents.py packages/launcher/tests/test_browser_home_child_presets.py -m browser -n 2 --ui-browser firefox`
owed: the WebKit run: the same command with `--ui-browser webkit`
owed: the render set at the tip: `uv run --locked python -m pytest packages/launcher/tests/test_browser_agents.py -m "browser and render" --ui-shots <folder>` (the option as ui's test kit reads it; ui's README has the lead's own command), for `ui:#agents`, `ui:#agents?rows`, `ui:#agents?none` and `ui:#agents?unread` at 390, 1280, 1440 and 1920 px, light and dark
owed: the judge of the picture set
owed: the font run
owed: the scoped check in the cloud, by the lead or the queue: `moxi rounds check moxi/home-design B24 --wait`
owed: taking the branch in: it is `claude/cloud-build-hd-b24` on GitHub, two commits on `d19ec98`, not the commission's `agent-rows-start`

The stage is built in one slice, commit `141b006e`, with `18458f2b` after it for the render test's addresses; both are pushed. Nothing is uncommitted but this report, which is the branch's last commit. Launcher's whole plain suite, its Node tests and all 36 of its browser files pass in Chromium on Linux; the static check and lint pass. The builder does not finish: the lead queues the check and the finish. Decision 1 (All agents stays open across a press) and decision 10 (how the unread picture is made) are the two a lead may want to rule on before the pictures are judged.
