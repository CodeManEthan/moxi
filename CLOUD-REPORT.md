## Fix pass (hd-b30-f2)

One finding, L237 of lead-finding-b30-l237.md, on branch `claude/cloud-build-hd-b30-f1-hd-b30-f2`,
started at `92d2cec50` (the second cloud builder's tip, the same files as `ad7d0e273a` on the
lead's computer). Every run below was made in this cloud sandbox: Linux, 4 cores, Chromium
only, as a non-root user, one pytest run at a time, `-n 2` at most.

**Merge:** none. The brief's note says no merge of main, and this session fetched none.

**L237 (minor), fixed in `9285a2fb3`.** Only test code changed, in six test files of
packages/launcher. No product code changed. Each of the four things now has a render test
under a page name no other render test uses. Each name is a route that really opens the page,
and each test opens the page at that address before it shoots:

1. **The queue's lanes and their setups.**
   `test_browser_queue.py::test_the_queue_with_lanes_and_their_setups_renders_whole` now opens
   and shoots `ui:modules/launcher/components/lanes`. The Modules page reads only the first
   three parts of a `modules/...` address (`openedBy` in ui's modules-model.ts), so this opens
   the launcher's Components, the same page as the sessions block's
   `ui:modules/launcher/components`, under a name of its own. Nothing was taken out of the
   sessions block's picture. The test asserts three setup lines, `project.codex-queue` on the
   codex lane and `no setup` on the plain one.

   The page is long (the shot is `cut`), so I measured where the queue block sits. Its bottom
   is at 2112 px at 390 (three tiles reach 2532) and 1519 px at 1280, 1440 and 1920 (three tiles
   reach 2700 or more). The test now asserts that the block ends inside the tiles a shot keeps.
2. **The sheet's Listed line.** New
   `test_browser_home_sheet.py::test_a_seat_sheet_at_its_top_with_its_listed_line_renders_whole`
   shoots `ui:box/edit-seat/pilot`, a seat whose `listed = false`. It asserts the sheet's
   heading, Listed reading `No`, and the Listed line in the viewport at every width and after
   every band flip: the 390 phone width and the 1280, 1440 and 1920 desk widths, light and dark.
   It copies the shape of the planner test: the start-cost routes are answered here, and the band
   isn't flipped at 720 and under, where the sheet covers its button. The planner picture
   (`ui:box/edit-seat/planner`, scrolled to "At its start") is unchanged.
3. **An open preset list beside an unlisted preset.** New
   `test_browser_home_presets.py::test_the_project_palette_open_beside_a_preset_a_lane_uses_renders_whole`
   adds the project preset `proj-a-queue` in proj-a, which a lane uses. It shoots
   `ui:box/project/proj-b` with the Project palette open at every width and band state; the
   palette opens again after each band flip. It asserts that the rows are exactly the listed
   ones, with the listed `proj-a` where `proj-a-queue` would sort, and that no
   `project:proj-a-queue` row is there. A fault would show as an extra row under proj-a. The
   test puts the module's presets file back when it ends.
4. **A queued launch beside one by hand.** New
   `test_browser_agents.py::test_all_agents_with_a_launch_the_queue_made_beside_one_by_hand_lists_only_the_one_by_hand`
   shoots `ui:#agents?queued` on a shell of its own. The shell has a lane on `project.dusk-queue`
   and two launches through that setup by the person: `dusk-queue-helper` made by the queue and
   `dusk-queue-lead` made by hand. The test asserts that All agents has exactly one agent row,
   `dusk-queue-lead`. `#agents?<anything>` opens All agents whole (`parseAgentsAddress`), as the
   `?rows`, `?none` and `?unread` pictures do.

   **Why All agents:** it is a table of one row per name, with nothing else in it on this
   shell. A queue launch let through would be a second row with its own name, on the full
   width of the page and at every width. Recents and the last launch show one entry or a few
   lines in a side panel or the box. There, a fault reads as a changed name or one line more,
   and the phone width hides the panel.

**The same trap, looked for once:** I grepped every `ui_render(` in packages/launcher/tests
for its page name. Besides `ui:modules/launcher/components`, only `ui` is shot twice: three
tests shoot Home under the bare name `ui`. They are test_browser_home_asks.py (it ran first and
kept the name), `test_browser_title.py::test_a_full_length_title_with_the_field_open_cuts_nothing_and_renders_whole`
and `test_browser_tools.py::test_the_desk_with_three_boxes_its_states_meters_a_note_and_launches_renders_whole`.
Both of those are older than this build. Each now shoots Home under a hash of its own, `#titles` and `#tools`,
and nothing else in them changed. The shell takes its route from the path alone (shell.ts
`go`, `where(location.pathname)`), so a hash opens Home. No Home part reads either hash: the
Launches part reads `#launches` and `#launch-…`, and All agents reads `#agents…`. Every other
page name in the package is shot once.

**Tests failing without the fix:** the fix is to tests, and the proof is the render run. At
the base, the lanes test fails in a render run with "another render test already shot
ui:modules/launcher/components" (the finding's own logs). My first render run here (render
run 1 below) still had the old title and tools tests, and those two failed the same way at
`ui`. After the change, no render test fails.

**Citations moved:** none.

**Runs** (Linux sandbox, Chromium, `-n 2`, each with its own `PYTEST_DEBUG_TEMPROOT`):
- The four new or changed tests, before anything else: 4 passed, 41 s.
- Render run 1: the launcher alone, every render test in one run, `-m render --ui-shots`
  into a fresh folder, before the title and tools change. 24 passed, 2 failed, 491 s. The two
  failures were the title and tools tests ("another render test already shot ui"). All four
  of this finding's pages were shot, each with 14 shots (four widths light, 1280 dark, band
  shown, hidden and again) and nothing cut off by the clipped-text check.
- Render run 2, the same way, after the title and tools change: **26 passed, 0 failed**,
  494 s, no "already shot". 23 page records, among them `ui:modules/launcher/components/lanes`,
  `ui:box/edit-seat/pilot`, `ui:box/project/proj-b`, `ui:#agents?queued`, `ui:#titles` and
  `ui:#tools`, 335 pictures.
- The changed files whole in Chromium (`-m browser`), in two parts:
  - test_browser_agents.py: 68 passed, 371 s.
  - test_browser_home_presets.py, test_browser_home_sheet.py, test_browser_queue.py,
    test_browser_title.py and test_browser_tools.py: 88 passed, 361 s.

  The second part already had the queue test's new tile assertion.
- Five repeats under `-n 2` of the six render tests I added or changed: 6 passed each of the five times (77, 74, 69, 70 and 72 s).
- The whole non-browser launcher suite, `test_contract.py` included: **15198 passed, 14 skipped, 0 failed**, 1123 s.
- `moxi-dev check --only names packages/launcher`: exit 0. `ruff check` on the six files: all
  checks passed.
- `moxi-dev check --static`: exit 1, and the only failure is `tags` on this report's own finding ids (`L237` to `L240` in CLOUD-REPORT.md; no code or test file has a hit). The brief asks the report to cite each finding by id, and the report goes to the notes, so it should not land. Every other step passed: refs, names, ruff, release, pronouns, machine, times, reads and starts.
- `moxi-dev check --only lint`: exit 0 (sync pass, lint pass).

**What the pictures show:** I didn't open them. This session can't look at a picture, so
the look is owed (Hand-in). What the run proves: each picture exists, and the clipped-text
check found nothing cut off. The test assertions hold at the moment of each shot: the queue
block inside the kept tiles at 1280, Listed in view at every width and band state, the open
palette's exact rows at every width and band state, and All agents' one row. The files a
narrow and a wide look should open:
- `ui_modules_launcher_components_lanes-af062d-390-shown-t1.png` (to -t3) and `-1280-shown-t1.png`
  (to -t2)
- `ui_box_edit-seat_pilot-55ff8b-390-shown-t1.png` and `-1280-shown.png`
- `ui_box_project_proj-b-2ed8f9-390-shown-t1.png` and `-1280-shown.png`
- `ui_agents_queued-9bcb4f-390-shown-t1.png` and `-1280-shown.png`

The six-character part of each name is a hash of the page name, so it is the same on another
machine.

**New tip:** `9285a2fb3` (the fix). This report is the commit after it.

L238, L239 and L240 are unchanged and stay open, as the brief says.

## The cloud session

- **The notes copy:** a clone of moxi-notes beside the moxi checkout, 820 MB, 39,135 files.
  It was cloned before this session started, so I can't tell how long that took. Files of it I
  read: `notes/designs/home-design/cloud-prompt-hd-b30-f2-fix.md`,
  `cloud-brief-hd-b30-f2-fix.md`, `lead-finding-b30-l237.md`, `render-b30.md` (its L237
  section with "Shoot", and the finding table) and `b30-build.md`. No file I was sent to was
  missing. The helper scripts the brief names (vm-suite.sh, vm-static.sh, mini2-turn.sh), its
  gate file and the comms messages it cites exist only on the lead's computer, and the prompt
  said so.
- **What this session could not do that a builder on the lead's computer does:**
  - The rounds commands (claim, next, check, merge-target, finish, switch): there is no round
    store here. No switch was added.
  - The test machines (mini-2 for Windows, mac-1 for macOS, mini-1, mac1-vm) and
    `moxi remote run`.
  - The commit step (`moxi repo rules` and its Commit-Check trailer): commits are in the repo's
    style, carry no trailers and end in `[skip ci]`.
  - Skills: none of the skills the brief names exist here. I followed CONTRIBUTING.md's naming
    instead, with test names that say what they check and module constants in capitals, and I
    extended each file's docstring for what it now covers.
  - Firefox and WebKit runs, the round's render set, and a look at the pictures.
- **Installed or worked around**, about 3 minutes in all:
  - uv's `native-tls` (it says the setting is deprecated, and it works).
  - A non-root `checker` user, uv and the CA bundle copied where that user can read them, and
    the checkout given to that user before each run.
  - tini from apt.
  - `uv sync`.
  - The preinstalled Chromium 1243 and its headless shell linked as the 1248 that Playwright
    asks for.
  - Long runs went detached with a log, since a foreground command here ends at 10 minutes.
  - One plain `uv run` re-linked the workspace while render run 1 was going. Every later
    command used `--no-sync`, and render run 1 showed no failure from it.
- **Times (UTC, 2026-12-31):** first command 09:05:45. First push (notes) 09:21, fix pushed
  09:46. Last push: this report's, at about 10:20. Test and check runs took about 62 of 75
  minutes of the wall time.
- **Tokens:** summed once per message id from this session's transcript (the newest .jsonl under the root user's Claude projects folder), taken at 10:18 UTC: input 203, cache read 15,609,318, cache creation 166,252, output 42,120, over 107 requests.

## Hand-in

state: done
left: none
owed: a look at the four pictures, one narrow and one wide each (files above), from a render run of the launcher alone: `uv run --locked python -m pytest packages/launcher/tests -m render -n 2 --ui-shots "$(mktemp -d)"`
owed: the same render run in Firefox and WebKit: the command above with `--ui-browser firefox`, then `--ui-browser webkit`
owed: the changed files' browser tests in Firefox and WebKit: `uv run --locked python -m pytest -m browser -n 2 --ui-browser firefox packages/launcher/tests/test_browser_agents.py packages/launcher/tests/test_browser_home_presets.py packages/launcher/tests/test_browser_home_sheet.py packages/launcher/tests/test_browser_queue.py packages/launcher/tests/test_browser_title.py packages/launcher/tests/test_browser_tools.py`, and the same with `--ui-browser webkit`
owed: the same six files on mini-2 (Windows) and on mac-1 (macOS): `uv run --locked python -m pytest -m browser -n 2` with the six paths above. The presets and sheet files skip off Linux.
owed: the round's render set at the new tip, for the picture judge: the round's render step
owed: the scoped cloud check at the new tip: `moxi rounds check moxi/home-design B30 --wait`

L237 is fixed in one commit, `9285a2fb3`, which changes test code only. Nothing is in the tree
uncommitted. The finish is the lead's to queue.
