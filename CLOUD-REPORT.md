# B3 build report: Home's launch box shows a project added on the page

Stage B3 of the new-project form, built in a cloud session on branch
`claude/cloud-build-hpf-b3`, from base `a1b34f74b9e9cf30c4f59bcb3f5304510d113dbb`.
The build is one slice, the whole stage. It is done and pushed.

## Slice 1: B3, the whole stage

**Commit:** `d08409e7023b9f394c80668ebbf03762f8d31e3d`
(`launcher: show a project added on Home in the launch box`). It touches the launcher
package alone, nine files.

### What it built

- **The listener.** `prompt.ts` listens on `document` for `moxi-projects-added` from
  `connectedCallback` to `disconnectedCallback` (`#onAdded`). The event's name is a
  constant of the launcher's own, `PROJECT_ADDED_EVENT` in `fill-model.ts`: the launcher
  imports nothing of projects, and projects' sender is unchanged.
- **Reading the detail.** `addedProject(detail)` (`fill-model.ts`) gives `{key, lead}` or
  null. Null for no table, no `project`, a key that is no text or is empty, a lead that
  is neither text nor null. An empty lead is none. A null is passed over.
- **On an event it can read**, in the design's order:
  1. `/api/places` is read again (`#readPlaces`), and once more after the piece's
     opening read if the event came while that read was out.
  2. The project goes on the line and no preset stays applied (`#apply(NO_PRESET)`): a
     project preset comes off as with a pick by hand, and a seat too. The place a seat
     was taken off on (`#lineOff`) is forgotten, and the presets are read again, so the
     new project's lead applies its seat when it has one, by the code that is on main.
  3. The lead fills the comms name as a filled value with its `Clear`. `/api/last` is
     read for the project as for any pick; before the answer fills, `leadFirst(last,
     lead)` puts the lead in place of each harness's identity in it. So for a key that
     was a project before, the event's lead goes before the last agent's name. The read
     is made again when the line named this key already.
  4. The box's text is not touched and nothing is given the focus.
- **A name set by hand gives way.** With a lead, `#dropName` lets go of a comms name set
  in Options, one waiting for `Turn on`, and one the page's address gave (a name address,
  a seat that sets none, a project preset's name), and `#held` no longer holds the row.
  With no lead nothing is let go of, and the name stays. Every other row set by hand
  stays either way.
- **A box on something past** (`#onPast`: a resume address, an earlier launch's address)
  returns before anything is changed.
- **Without projects.** The event is passed over where the shell lists no projects
  module, and where the places read said the page server takes no project.
- **The lead stops going first** once a place or a preset is picked by hand (`#added` is
  cleared in `#choose` and `#pickPreset`): from then the project fills as its last launch
  says, like any other.
- README (a paragraph under Home's box, and the projects row of the table of what each
  module adds) and CHANGELOG.
- The built files (`prompt.js`, `project-facts.js`, `build-stamp.txt`) were made by
  `npm run build`, and `npm run check` says types and built files match.

### Tests, by name

`web/test/fill.test.mjs` (Node):
- `an added project's event gives its key and its lead, and a detail that can't be read
  gives none`
- `an added project's lead goes before the name its key last launched under`

`tests/test_browser_home_added.py` (new; Chromium, a real shell with the launcher's real
page server, comms and projects):
- `test_a_project_added_goes_on_the_line_with_its_lead_and_the_text_and_focus_stay`: the
  places are read again; project and lead on the line; the fill item lists the lead with
  `Clear`; the box's text and the focus (on a button of the test's own) stay; the preview
  names the project, the lead and the brief; the new project is in the place menu.
- `test_a_seat_and_a_project_preset_come_off` (2: a seat picked by hand, a project preset).
- `test_a_name_typed_by_hand_gives_way_to_the_lead`
- `test_a_name_typed_by_hand_stays_for_a_project_with_no_lead`
- `test_every_other_row_set_by_hand_stays`
- `test_a_name_the_address_gave_gives_way_to_the_lead_and_stays_with_none`
- `test_the_lead_goes_before_the_name_the_key_last_launched_under`: a seeded launch in
  the key under another agent's name; the lead fills; picked by hand afterwards, the
  project fills that agent's name again.
- `test_a_lead_with_a_seat_gets_its_seat`
- `test_a_box_on_a_session_to_resume_stays_as_it_is`
- `test_a_box_on_an_earlier_launch_stays_as_it_is`
- `test_an_event_whose_detail_cant_be_read_is_passed_over`: twelve details, no page
  error, and a good one after them is still taken.
- `test_a_project_added_in_homes_own_window_is_on_the_line_with_its_leads_seat`: the one
  test through projects' real add form on Home, with the lead's questions answered yes.
- `test_a_launcher_without_projects_takes_no_project`: projects left out of the shell and
  of what the page server can import.

Every browser test waits for a state (an element, an attribute, a request, the piece's
`updateComplete`), never for a time.

### Runs (all on this cloud machine, Linux, 4 cores, Chromium)

| Run | Result |
|---|---|
| `npm test --workspace packages/launcher/web` | 719 passed, 0 failed |
| `npm run build`, then `npm run check` | 13 packages, types and built files match |
| `pytest packages/launcher/tests/test_browser_home_added.py -m browser -n 2`, five times | 14 passed each time (177 s, 174 s, 171 s, 172 s, 171 s) |
| `pytest packages/launcher/tests -n 2` (the whole suite, browser tests deselected) | 14678 passed, 10 skipped, 594 s |
| launcher's browser suite, `-m browser -n 2`, in five parts by file | 570 passed, 0 failed: 105 (226 s), 125 (332 s), 127 (577 s), 115 (455 s), 98 (359 s); the new file is in the fifth part |
| `ruff check` on the new test file | passed |
| `moxi-dev check --only names` (and `refs`, `pronouns`, `machine`, `times`) on `packages/launcher` | no finding, exit 0 |
| `moxi-dev check --static` | tags, refs, names, ruff, release, pronouns, machine, times, reads, starts pass; exit 0 |
| `moxi-dev check --only lint packages/launcher` | sync pass, lint pass, exit 0 |

No test was red, at the base or after. The suites were run after the commit, on the
committed tree, and nothing changed since.

### The check

`moxi rounds check` was not run: there is no round store here, and the brief leaves the
check to the lead or the queue. The static check and the lint step above are what ran.

### What a later build must know

- moxi/new-lead-settings B5 also changes `prompt.ts`. The second to land merges; the
  built files are made again at that merge.
- The form (B2, B4) need change nothing for this: the box reads only `detail.project.key`
  and `detail.project.lead`.

## Decisions the design left open

1. **Where the lead goes first: over `/api/last`'s identities, harness by harness.**
   Minor. The design says the event's lead goes first; it does not say how. `leadFirst`
   replaces the name in each identity the answer gives and adds none. So a harness the
   page server gives no default name (Codex with no earlier launch there) is still filled
   with none, as for any project picked. It forecloses nothing: adding an identity for
   such a harness is one line in `leadFirst`.
2. **What comms says of a lead that replaced another name is not shown.** Minor. Where
   the answer's name was another agent's, the lead is filled as a default with no refusal
   and no note, since comms was asked about the other name. Where the answer's name is
   the lead already (a project never started in), its refusal and note stay. A launch
   under a held name is still refused at the press. Forecloses nothing.
3. **When `/api/last` fails or gives nothing, nothing fills.** Minor. The line still moves
   to the project and a name set by hand is still let go of (the design's order: let go,
   then fill). The box then shows no name, as any project does when that read fails.
4. **How long the lead goes first: until a place or a preset is picked by hand.** Minor.
   The design does not say. After such a pick the project fills as its last launch says.
5. **Other things the event does as a pick by hand does:** it counts as a pick for a seat
   or preset address not yet followed (the address is not followed afterwards over the
   new project), and it lets go of a `Launch` waiting on reads and of a taken-name
   relabel. Minor; each follows from "as a pick by hand does".
6. **A name address whose presets were not read yet** no longer opens its seat once a
   project with a lead was added (the seat would move the line off the new project).
   Minor, and only in the moment before the first presets read answers.
7. **An open menu is left open.** Minor. A pick by hand closes the place menu because it
   was made there; the event closes nothing, as the add window is in front.
8. **Without projects the event is passed over**, by the shell's list and by what the
   places read said. Minor: a project can't be drawn on the line there.
9. **No render test was added.** The launcher has render tests that show Home with data
   (`test_a_projects_address_applies_its_leads_seat_and_renders` shows the box on a
   project with its lead's seat), and the stage draws nothing new: the line, the fill
   item and the seat line are the ones those pictures show.
10. **Without the module-shaping skill:** the two new functions and the constant went in
    `fill-model.ts`, the launcher's own model of the fill, exported for `prompt.ts` and
    the Node tests alone. Nothing was added to the core, to any Python API, or to
    projects. No setting was added, so there is no switch to record and no deploy step.
11. **Without the commit skill:** the message follows the repo's style from `git log`
    (`launcher: ...`, a plain body), with no trailer and `[skip ci]` as its last line,
    as this session's prompt asks. It carries no `Commit-Check` line: `moxi repo rules`
    is not here.

No question for the operator came up.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout: 732M, 35135
files with `.git` (35102 without). How long its clone took can't be told from here: its
newest file is stamped 12:42:55 UTC, three seconds before this session's first command.
Read from it, all under `notes/designs/home-project-form/`: `cloud-prompt-b3.md`,
`brief-b3-build-1.md`, `base-b3-1.md`, `note-b3.md`, `slices-b3.txt`, `design.md`
(sections 1, 7, 10, 11 and the B3 entries of the data block), the B3 lines of
`lead-notes.md` and `round-note.md`, and the head of `b1-build.md` for a report's shape.
No file the brief or the design sent me to was missing. `b3-build.md` is not there, as
no slice was built before this one.

**What this session could not do that a builder on the lead's computer does.**
- The rounds commands (claim, next, check, merge-target, finish, switch): no round store.
- The test machines: no mini-2 and no mac-1, so no Windows or macOS run.
- The commit step: no `moxi repo rules`, so no `Commit-Check` line.
- Skills: neither module-shaping nor commit is here; CONTRIBUTING.md was read instead.
- Firefox and WebKit runs, the render set, its judge, the font run, and a look at any
  picture.

**What had to be installed or worked around.**
- uv's `native-tls`, the `checker` user, uv and the CA bundle copied, tini from apt: about
  10 s in all.
- `uv sync --locked`: about 10 s. `npm ci`: about 2 min.
- Chromium: Playwright asks for revision 1248 and the machine has 1243. Symlinks named
  `chromium-1248` and `chromium_headless_shell-1248` under
  `/home/checker/.cache/ms-playwright` point at the 1243 folders; it runs. Under a minute.
- Each `uv run` after an edit builds the 29 workspace packages again: a few seconds a run.
- The add through Home's real window is refused in a test shell until a terminal record
  is written (`terminal.write(..., path=paths.terminal_record(shell.env))`, as the
  launcher's and projects' own tests do); finding that cost about 6 min and four short
  runs of that one test.
- Runs longer than 10 min were started detached with their output in logs under
  `/home/checker`, and waited on.

**Times (UTC).** First command 12:42:58. The slice's commit was pushed at 13:19:32; the last push, of this report, follows 14:02:57, when this line was written. Of about 80 minutes of wall time, about 65 were test and check runs: the new browser file's first runs and its five repeats 19 min, the launcher's suite 10 min, its browser suite 33 min, the checks, the build and the Node tests 8 min (figures rounded; the runs did not overlap).

**Tokens.** Taken at 14:02:57 UTC from this session's transcript (the newest `.jsonl` under `/root/.claude/projects`), each assistant message counted once by its id: input_tokens 142, cache_read_input_tokens 12869571, cache_creation_input_tokens 216711, output_tokens 60338, requests 75. The requests after that moment are not in it.

## Hand-in

state: done
left: none
owed: Firefox, the launcher's browser suite: `timeout -s INT -k 30 2400 uv run --locked python -m pytest packages/launcher/tests -m browser -n 2 --ui-browser firefox`
owed: the picture set of Home at 390, 1280, 1440 and 1920 px, light and dark, from the launcher's render tests: `uv run --locked moxi-dev shots --since a1b34f74b9e9cf30c4f59bcb3f5304510d113dbb`, then `moxi rounds render moxi/home-project-form B3`
owed: the judge of that picture set (the render step at the tip), on the lead's computer
owed: the font run of the launcher's browser tests, on the lead's computer, by its own command (none is named in the brief or the repo's READMEs I read)
owed: macOS and Windows: nothing of this stage runs there (the new browser tests are marked Linux only, as the launcher's other tests with projects' picker are); the launcher's suite on each is the check's: `uv run --locked python -m pytest packages/launcher/tests -n 2` over `ssh mac-1` and `ssh mini-2`
owed: `moxi rounds check moxi/home-project-form B3 --wait`, by the lead or the queue
owed: the built web files are made again when this branch meets moxi/new-lead-settings B5 in `prompt.ts` (`moxi rounds merge-target`)

The stage is one slice, built in commit `d08409e7023b9f394c80668ebbf03762f8d31e3d` on
`claude/cloud-build-hpf-b3`, whose parent is the base. Nothing is left uncommitted but
this report, which is the branch's last commit. The branch is not the round's own
(`home-box-new-project`): the lead brings the commit over. No switch was added, and
there is no deploy step. The brief's commission says the builder finishes; this session
hands in and does not: the lead queues the finish.
