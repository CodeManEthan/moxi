# B2 build report: Home's new-project form

Stage B2 of the home-project-form design, built in a cloud session on branch
`claude/cloud-build-hpf-b2`, from base `5de951b9426803350347e05169db523fd9cf1114`. No
slice was on the branch before this session. All three slices are built, each in one
commit, in the brief's order. Package touched: projects alone.

Machine for every run below: the cloud sandbox (Linux, 4 cores, Python 3.12, Node
22.24, Chromium 1243 served under Playwright's 1248 name). Every pytest run was one at a
time, at most `-n 2`, under `timeout -s INT -k 30`.

## S1: one name and where it goes

Commit `6dbacb44` (projects: Open Home's add form on a new folder in the projects folder).

What it built:

- `views.ts`: `AddForm` now holds `create`, `parent`, `name`, `folder`, `otherName`,
  `lead`, `leadTyped`, `kind`, `notesRoot` (the old `key`, `root` and `named` are gone).
  `rootOf(form, separator)` joins parent and name with the server's separator and adds
  none after a parent that ends in one; `keyOf(form)` is the different name, else the
  new folder's name, else the folder's last part. `shownForm` keeps "A new folder" only
  for a kind whose folder may be made. Lines: `parentLine` ("Pick the folder your
  projects live in." / "That folder doesn't exist yet. It will be made too."),
  `makesLine`, `filledLine` (a new folder there with files in it), `newNameLine`,
  `folderNameLine` ("Moxi will call it X."), `otherNameLine`; `defaultShown` for "Make
  this my default"; `parseNewDir`; `drawnAsTick`. `addBody` takes the separator.
- `panel-model.ts`: `AtPath` and `parseAtPath` read `is_empty`.
- `add.ts`: the form opens on "A new folder"; reads `/api/new-folder` and `/api/projects`
  at connect; reads `/api/folder` for the parent and for the folder it makes or takes
  (a small `FolderLook` per box, dropping answers for another value); "Make this my
  default" posts `/api/projects-dir` and says "Saved. New projects start in this folder."
  or the refusal in its place; "Use that folder" goes over to "One I already have" with
  the path and the lead kept; a folder whose name can't be used opens More settings by
  itself; Browse fills the box it is beside; a yes or no question with a suggested
  answer is drawn as a tick box.
- README (the projects folder section, the Home form and Browse lines, the components
  table) and CHANGELOG. `projects_dir`'s words in `settings.toml` are now true as written.
- Tests. Node: new `web/test/add-form.test.mjs` (rootOf with both separators and a
  drive root, keyOf, shownForm, Make this my default, the parent's lines, makesLine, a
  new folder with files, a name with a space and one taken, the existing folder's name
  and a different name, the tick box, parseNewDir); `views.test.mjs` and
  `panel-model.test.mjs` updated; the old AddForm tests in `home-projects.test.mjs`
  removed. Browser (`test_browser_home_projects.py`):
  `test_add_project_from_home_makes_the_named_root_in_the_parent_and_updates_the_row`
  (no setting, a missing parent, Make this my default, the folder made with its Git repo
  and its first commit, the next form starting in the saved folder),
  `test_a_new_root_with_files_in_it_stops_and_use_that_one_goes_over`,
  `test_a_new_roots_name_that_cant_be_used_or_is_taken_says_so`; the questions test
  checks the tick box; the Browse, focus and empty-install tests follow the new form.
  `test_browser_components.py`: `test_the_add_form_takes_the_name_of_a_root_that_exists`
  replaces the fill-from-folder test; the picker and warning tests make a new folder.

Runs: Node 231 pass. Browser, projects whole (`-m browser -n 2`): 184 passed in 214 s.
Python, projects whole: 895 passed, 28 skipped in 22 s. `moxi-dev check --only names
packages/projects` pass, ruff pass, `npm run check` (types and built files) pass.

For the next slice: the lead was still under More settings here; `leadTyped` was held
but nothing filled the lead.

## S2: a folder that doesn't exist

Commit `0c9a7a07` (projects: Stop Home's add at a folder that doesn't exist and offer to
make it).

What it built:

- `views.ts`: `AddForm.made`, the path marked by Make it, which counts only while
  `folder` holds it; `createOf(form, kinds)` (a new folder, or one marked, of a kind
  that may be made) feeds the questions route and `addBody`; `missingLine` gives "That
  folder doesn't exist. Make it?" with the button, "It will be made, with a Git repo in
  it." / "It will be made." once marked, and "That folder doesn't exist. Make it
  yourself, then add it." with no button for a kind Moxi may not make a folder for. A
  folder that didn't answer (`exists` null) is not missing.
- `add.ts`: the missing line under the path, with the path as typed; `#makeIt` marks the
  path and goes through the same press as Add project, so the questions for a made
  folder show first; a changed path, Browse or Use that folder takes the mark off; the
  press waits for the folder's read when it is out, and sends nothing while the folder
  is missing and unmarked, moving the focus to Make it.
- The fixture's link (tests only) asks one more question when the add makes the folder
  (`mint` set), so a test can see the new questions come first.
- README and CHANGELOG.
- Tests. Node: three tests in `add-form.test.mjs` (the hold and the mark, a changed path
  taking it off, the body's `create`; a plain folder's line; a kind with no button; a
  folder that didn't answer). Browser:
  `test_home_add_of_a_missing_root_stops_is_made_and_shows_its_new_questions_first`
  (Enter and click send nothing, Make it is focused, Make it reads the questions with
  `create=true` and focuses them, a changed path takes the mark off, the add makes the
  folder with its Git repo and sends the new answer) and
  `test_home_add_of_a_root_that_didnt_answer_goes_ahead_as_it_is`.

Runs: Node 234 pass. Browser, projects whole: 184 passed, 2 failed in 216 s, both
`test_home_add_waits_for_the_typed_leads_questions` (an older test): it read the held
route right after the request was seen, before its route handler had run. Fixed in the
test with a bounded wait for the handler to hold it; that test and the two new ones then
passed five times in a row under `-n 2`. Python whole: 895 passed, 28 skipped. Names,
ruff, `npm run check` pass.

For the next slice: the press now waits on `FolderLook.settled`.

## S3: the lead

Commit `b2c54f57` (projects: Put the lead under the name in Home's add form, prefilled).

What it built:

- `views.ts`: `withLead(form, kinds)` (the rule: until typed, the project's name and
  `-lead`, empty with no name; once typed, kept, cleared included), `nameTyped`,
  `otherNameTyped`, `folderFilled` (which also takes Make it's mark off) and `leadTyped`,
  each returning the form with its lead already in it; `LEAD_SAYS`.
- `add.ts`: "Lead agent" right under the name (or the path), with "The agent in charge
  of it. Clear this for a project with no lead."; out of More settings, whose line now
  reads "Kind, a different name, notes folder". Every change goes through those
  functions, so the questions route carries the prefilled lead and `QuestionPreview`
  reads its questions as for a typed one. The new-folder press no longer waits on a
  disabled button while the folder's read is out: the press itself waits for the read,
  so a press right after the name is typed shows the lead's questions and sends nothing.
- README and CHANGELOG.
- Tests. Node: two tests in `add-form.test.mjs` (each row of section 5's table, a typed
  lead kept, a cleared one staying empty and sent as no lead). Browser:
  `test_the_lead_box_follows_the_name_until_typed_in_and_a_cleared_one_stays_empty`,
  `test_a_press_right_after_the_name_sends_nothing_until_the_prefilled_leads_questions_show`
  (Enter and click),
  `test_a_lead_cleared_while_its_questions_are_read_drops_them_and_sends_no_lead`, and a
  render test, `test_home_add_of_a_new_root_with_its_lead_renders_at_phone_and_desktop_widths`
  (parent, name, prefilled lead, the makes line, Make this my default and the lead's
  questions as tick boxes). The component tests press once to see the questions the add
  puts and once to send.

Runs: Node 236 pass. Browser, projects whole: 189 passed, 2 failed in 229 s, both in
`test_browser_components.py` (the picker and warning tests): with the press no longer
held by a disabled button, their single press showed the repo link's questions and sent
nothing, which is the rule; the tests now press past the questions, and that file then
passed whole (16). The four new or changed timed lead tests passed five times in a row
under `-n 2`. Python whole: 895 passed, 28 skipped in 21 s. Names, ruff, `npm run check`
pass. Hand-in: `moxi-dev check --static` exit 0 (names, refs, ruff, pronouns, machine,
times, reads, starts pass); `moxi-dev check --only lint`: projects passes, and the run
fails on one deptry line in moxi-dev's own `tests/test_kit.py:960` (`_wmi`, a Windows
module), a file this build doesn't touch, so it is the same at the base.

## Decisions the design left open

- A different name's "taken" check reads the projects' keys (`/api/projects`) once when
  the form opens; the other boxes use `/api/folder`'s `taken`. Weight: small. Forecloses
  nothing.
- A name's own rule (letters, first character, a `.` at the end) is checked in the page
  for an instant line; the device names come from `/api/folder`'s `key`, and a different
  name with a device name is refused by the add. Small; nothing foreclosed.
- A taken name says so but doesn't hold Add project; the server's refusal shows. The
  design names a hold for a name that can't be used only. Small.
- Under a missing folder, Add project stays pressable: a press sends nothing and moves
  the focus to Make it. A disabled button would stop Enter from pressing at all. Small.
- More settings' line reads "Kind, a different name, notes folder" (without notes,
  "Kind, a different name"); the design's "what its agents are told about" is B6's.
  Small; B6 extends the line.
- The radio's "A new folder" keeps its kind line (`createLine`). Small.
- While the kinds are unknown the form draws the mode as picked (a new folder), so the
  focus Home gives on open lands on the parent box. Small.
- The fixture's link asks a README question when the add makes the folder (tests only).

No new restriction or switch was added; no deploy step.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the checkout; 740M, 35,546 files. Its
  clone time can't be told here (it was there at 18:15:14, the time of the first command).
  Read: `notes/designs/home-project-form/cloud-prompt-b2.md`, `brief-b2-build-1.md`,
  `base-b2-1.md`, `note-b2.md`, `slices-b2.txt`, `design.md` (sections 1 to 5, 9.1 and
  9.2, 10, 11 and the data block), `lead-notes.md`. Missing from the copy: none that I
  was sent to. `b2-build.md`, the report's name, isn't there (this file stands for it);
  the commit skill and the module-shaping skill are not in the copy (CONTRIBUTING.md was
  read in their place: no public name added beyond the page's own form fields, and the
  commits follow the repo's style).
- Not done here that a builder on the lead's computer does: the rounds commands (claim,
  next, check, merge-target, finish, switch), none run and no switch to record; the
  Windows (mini-2) and macOS (mac-1) runs; `moxi repo rules` and its Commit-Check line
  (commits carry `[skip ci]` instead); the skills; Firefox and WebKit runs, the render
  set and a look at the render test's picture.
- Installed or worked around: uv's native TLS, the `checker` user, uv and the CA bundle
  copied, tini, the venv synced (about 1 min, 18:15 to 18:16, in the background while
  reading); `npm ci` at the root (seconds); Chromium 1243 linked under Playwright's 1248
  names (about 1 min). A brief detour in S2: S3 edits had begun before S2's run finished,
  so they were set aside and restored around S2's commit (about 3 min).
- Times (UTC): first command 18:15:14; last push 19:10 (the report commit). Test and
  check runs took about 30 min of the wall time (three whole browser runs of about 4 min
  each, the smaller reruns, Python runs, the names checks, `--static` 3 min, lint 1 min).
- Tokens, taken at 19:09:46 UTC from this session's transcript, summed once per message
  id: input_tokens 251, cache_read_input_tokens 26,277,006, cache_creation_input_tokens
  251,679, output_tokens 104,849, requests 133. The context passed about 250k during S3;
  S3 was in hand and needed only its runs, so it was finished and committed, and the
  session ends here.

## Hand-in

state: done
left: none
owed: Windows run of the stage's real add of a new folder, with Git, on mini-2: `uv run --locked python -m pytest packages/projects/tests -n 2` and a live add from Home's form (a new folder in a parent under `D:\` and under `~\`, with and without a Git name)
owed: macOS run on mac-1: `uv run --locked python -m pytest packages/projects/tests -n 2`
owed: Firefox and WebKit: `uv run --locked python -m pytest packages/projects/tests -m browser -n 2 --browser firefox` and `--browser webkit`
owed: the render set for the projects page and Home, light and dark, at 390, 1280, 1440 and 1920 px: `uv run --locked moxi-dev shots --root . --since 5de951b9426803350347e05169db523fd9cf1114 --pages projects --out <dir>`, and a look at the pictures of `test_home_add_of_a_new_root_with_its_lead_renders_at_phone_and_desktop_widths`
owed: `moxi rounds check moxi/home-project-form B2 --wait` at the tip, then the queue's finish

The three slices are on `claude/cloud-build-hpf-b2`: S1 `6dbacb44`, S2 `0c9a7a07`, S3
`b2c54f57`, then this report. Nothing is uncommitted. The lead's computer runs what is
owed above before the first check.
