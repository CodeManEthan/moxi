# b6-build: stage B6, the packages list (projects)

Built in a cloud session on branch `claude/cloud-build-hpf-b6`, from the base
df140c5f06b19bce6e0499a415069aa06b610766. Three slices, in the brief's order, each
committed and pushed with its tests green. Every run below is in this sandbox (Linux, 4
cores, Chromium 1243 via Playwright), as user `checker`, at most `-n 2`, under
`tini -s -- timeout -s INT -k 30 N`.

Baseline at the base: `pytest packages/projects -n 2`: 953 passed, 28 skipped.

## S1: the list on the form

Commit `175ee1124` (projects: the packages list under More settings on Home's add form).

What it built:

- `web/src/packages-model.ts` (new): the list's model. `parsePackages`, `parseLeftOut`;
  `packageWords` (ui's rule, as ui's Installed table: `short_summary || summary`);
  `ownQuestions` and `shownRows` (a package that puts a question of its own on the form
  isn't in the form's list); `addList` (the list an add writes: the unticked shown rows,
  plus `rounds` when the answers hold `rounds.<key>=no`; null, so nothing at all, without
  a read, without the mark, or with no package listed; empty when all are ticked, so no
  write); `editList` and `ticksChanged` (for S2); `moreSettingsLine`; `listNotWritten`;
  the words (`What its agents are told about`, `Each of these adds a few lines when an
  agent starts here.`, Edit's two lines).
- `web/src/packages.ts` (new): `PackagesList`, the read of `/api/packages` and the ticks,
  kept by the form that holds it so they survive More settings folding; its drawing (the
  tick and the name on one line, the words under them dim over the whole width, wrapped
  and never cut, the whole row the label; boxes off with the note on a page without the
  mark); `PACKAGES_STYLES`.
- `web/src/add.ts`: the list under More settings; More settings' own line gains "what its
  agents are told about" while the list has rows; after an add that was made, the list is
  written with `/api/packages-set` before `ADDED_EVENT` goes out. A list that can't be
  written leaves the project: the form keeps the window open and says, as warning lines,
  "`KEY` was added, but which packages its agents are told about wasn't saved.", the
  reason, and "Change it in Edit on the Projects page."
- The built files (`add.js`, `home-projects.js`, the stamp); `CHANGELOG.md`.
- The rounds parts of S3 that live in this code (the form not repeating a package with its
  own question, and `rounds` written when its question is answered no) were built here,
  since they are the same function; S3 kept their tests.

Tests:

- `web/test/packages-model.test.mjs` (new, 9 tests): words by ui's rule; parse; the form
  leaving out a package with its own question; an add writing the unticked rows and
  nothing when all are ticked; rounds written when answered no, not when yes; no list,
  rounds included, without the mark, a read or a package; Edit's list with names sent back;
  More settings' line; the line for a list not written. `npm test` in `packages/projects/web`:
  245 pass.
- `tests/test_browser_packages.py` (new), S1's tests:
  `test_each_package_shows_ui_pages_words_and_rounds_is_not_repeated`,
  `test_an_unticked_box_at_the_add_writes_the_projects_list`,
  `test_an_add_with_all_ticked_leaves_no_entry`,
  `test_the_rounds_box_writes_rounds_into_the_list_only_when_unticked[unticked|ticked]`,
  `test_a_page_without_the_mark_draws_the_boxes_off_and_writes_nothing` (rounds unticked
  there too, and nothing written), `test_a_list_that_cant_be_written_leaves_the_project_and_says_so`,
  `test_a_package_installed_later_is_ticked`,
  `test_the_longest_summary_stands_whole_at_390_px_under_the_name` (under the name, from
  the tick's left edge, inside 390 px, wrapped, not clipped, and the clipped-text check at
  390). The shell's site holds stand-in packages (`boxes` with a 142-character summary and
  no short one, `recall` with a short one, `lyre` installed later), a stand-in `rounds`
  whose projects link asks "Keep track of this project's work with rounds?" yes/no,
  suggested yes, a stand-in start plan (`start.json`) and a stand-in person mark, both set
  by files in the site. 9 passed.
- `pytest packages/projects -n 2`: 953 passed, 28 skipped. `moxi-dev check --only names`,
  `refs`, `pronouns`, `machine`, `times` on `packages/projects`: clean; `ruff check
  packages/projects`: clean. `npm run build` and `npm run check`: types and built files
  match.

What the next slice must know: `PackagesList.read(key)` reads one project's list; `editList`
needs the route to give the project's whole list.

## S2: the list in Edit, and a remove's warnings

Commit `14b2dd3c8` (projects: the packages list in Edit, and a remove's warnings drawn).

What it built:

- `page.py`, `pagehandlers.py`: `GET /api/packages` gives `left_out`, every name the
  project's entry holds, in the order kept, those it doesn't show (not installed, no text
  at a start, `launcher`) among them; empty without `key`. One field each, in one place.
- `web/src/panel.ts`: Edit draws the list below the name, every package, rounds among them,
  ticked unless the list leaves it out, with "It counts from an agent's next start." and
  "An agent you start without Moxi's launcher is still told about all of them." A changed
  tick enables Save; Save writes the list last (`#saveList`), as the whole list: the
  unticked boxes, then the names the page doesn't show, so nothing left out comes back by
  itself. A refused write says what was saved before it, as Edit's other steps do; the
  list is read again after it is saved. Without the mark the boxes are off with the note.
- `web/src/feed.ts`, `opened-model.ts`, `page.ts`: a remove's `warnings` are parsed
  (`RemoveStatus.warnings`, `Pressed.removed.warnings`) and drawn under the removed line,
  "Warning: …" each (`data-line="remove-warning"`).
- The built files (`page.js`, `picker.js`, the stamp); `CHANGELOG.md`.

Tests:

- `tests/test_page.py`: the two exact answers of `/api/packages` gain `left_out`;
  new `test_the_list_gives_back_every_name_the_projects_entry_holds_shown_or_not`.
- `web/test/feed.test.mjs`, `opened-model.test.mjs`: warnings parsed, an older answer
  without them, a wrong shape refused; a press's warnings.
- `tests/test_browser_packages.py`:
  `test_edit_lists_every_package_as_the_list_holds_it_and_saves_it_whole` (recall
  unticked and `audio`, not shown, kept; recall ticked and rounds unticked; the request is
  `{"key": "zebra-mid", "left_out": ["rounds", "audio"]}`; read back as kept),
  `test_edit_without_the_mark_draws_the_boxes_off`,
  `test_a_remove_that_cant_let_go_draws_its_warning` (the stand-in rounds link's
  `on_removed` returns its sentence). 12 passed.
- The whole browser suite of projects, `pytest packages/projects -m browser -n 2`: 206
  passed in 227 s. Plain suite: 954 passed, 28 skipped. ruff, names, refs, pronouns: clean.

## S3: the rounds box and the list, the docs, the proof, the pictures

Commit `2e05385af` (projects: the list's docs say a launch reads it, and its pictures).

What it built:

- `settings.toml`: the doc line of `packages.left_out_by_project` says that Moxi's launcher
  reads it at each launch, resume and relaunch in the project, and that an agent started
  without the launcher is still told about all of them.
- `README.md`: the same, plus that it counts from an agent's next start, how the list is
  picked (the form's boxes, every one ticked at first, and Edit), the form leaving out a
  package with its own question and writing `rounds` when rounds' question is answered no,
  no list from a terminal or a page without the mark, and `left_out` in the route's answer.
- `CHANGELOG.md`.
- Two render tests in `tests/test_browser_packages.py`:
  `test_the_form_with_more_settings_open_renders_at_phone_and_desktop_widths` (Home,
  `ui:#projects-add-packages`) and `test_edit_with_the_list_renders_at_phone_and_desktop_widths`
  (`projects:edit/Beta_1.2`), each with a ticked and an unticked package and the longest
  summary. Without `--ui-shots` each runs the clipped-text check at 1280, 1440, 1920 and
  390 px: both pass.

The rounds box (sections 9.3, 9.4): built in S1 and tested there with the stand-in question
of a package named rounds, read by what the questions route gives (its `module`). The
question itself is B8's and is not in the base.

**The preview proof (done-when, last half).** A throwaway home under the scratch folder
(HOME, MOXI_HOME, the XDG folders and MOXI_ANCHOR_HOME all inside it, keyring null,
MOXI_USAGE_STATE_HOME and CLAUDE_CONFIG_DIR unset), with the repository's environment:
`moxi projects add robotics --root ~/code/robotics`, then `moxi launcher preview` in that
folder: `memory about 90 past sessions and how to search them`, nothing off from the
project. The project's list was then written as the page writes it
(`[packages.left_out_by_project] robotics = ["memory"]`, by hand in that home's
`projects/config.toml`, since a `moxi config set` from a run with no terminal becomes a
request; `moxi config projects check`: ok), and `moxi launcher preview` again:

    MOXI_TURNS_START_TEXT_OFF='["memory"]'
    start text off: from project robotics: memory
    at its start, about 180 tokens on claude (estimate; start text 75 of 3,170):
      memory       off        it won't be told that it can search past sessions

With the browser tests, which show an unticked box on the form and in Edit writing that
very entry, this closes the chain: unticked on the form or the page, missing from the next
agent's start.

Tests and checks at the tip:

- `tests/test_browser_packages.py -m browser -n 2`, five times (they wait on a shell, a
  process and its socket): 14 passed each time (13.6 s, 13.7 s, 13.7 s, 12.9 s, 13.5 s).
- `pytest packages/projects -n 2`: 954 passed, 28 skipped.
- Readers of projects in other packages: `packages/launcher/tests/test_browser_home_added.py
  -m browser`: 14 passed; `packages/moxi-dev/tests/test_page_readers.py`: 22 passed.
- `moxi-dev check --static`: exit 0. `moxi-dev check --only lint`: exit 0.
- Nothing is red, here or at the base.

## Decisions the design left open

None forecloses anything unless it says so.

1. **The add writes the list with a second request after `/api/add`,** not inside the add.
   The design says the list is written after the project's row and that the project stays
   when it can't be. The page's two routes give that without a change to `/api/add`, which
   B4 changes beside this stage. Small.
2. **`/api/packages` gives `left_out`, the project's whole list.** Edit has to send back the
   names the page doesn't show, and no route gave them. One field, additive. Small; public
   surface of the page route.
3. **"A package that has its own question on the form"** is read as any question whose
   `module` is that package's name, a tick box or not. Small.
4. **`rounds` is written when any question of the module named rounds is answered `no`**
   (`rounds.<key>=no` in the answers). B8's question isn't in the base; this reads it by
   the questions route alone, so its key may be anything. Small.
5. **No list is written where the form lists no package** (no turns, or a plan that can't
   be read), and so no `rounds` either, as for a page without the mark: "where no list is
   written, nothing about rounds is written either". Small; with no turns an unticked
   rounds box leaves the project's agents rounds' line. Forecloses nothing: turns is what
   gives a start text at all.
6. **Edit saves the list with Save, as its last step,** not at each tick: Edit's other
   fields wait for Save, and a refusal then says what was saved before it. Small.
7. **More settings' line keeps B2's "a different name"**: "Kind, a different name, notes
   folder, what its agents are told about" (section 1 shows "Kind, notes folder, what its
   agents are told about", from before B2 added the other name). The part shows only while
   the list has rows. Small.
8. **A list that can't be read** says "Which packages its agents are told about couldn't
   be read right now." in place of the list, and an add then writes none. Small.
9. **A remove's warnings are drawn as "Warning: …" lines** under the removed line. Only the
   remove's own answer has them (B5 keeps none with the outcome), so a page that lost the
   answer and read `/api/remove-status` shows none. Small.
10. **The browser tests' stand-ins:** the start plan and the person mark are set through
    the site's `sitecustomize.py`, which patches `pagehandlers.start_packages` and
    `moxi_ui.api.person` in the page server as they are imported; the tests import three
    helpers from `test_browser_home_projects.py` rather than copy Home's desk stand-in.
    Small.
11. **The design says none of the packages sets `SHORT_SUMMARY`;** on main they all do now,
    so the form shows the short lines. That is the rule (ui's), not a choice; the longest
    words are a stand-in's 142-character summary.

Without the module-shaping skill (not here), I went by CONTRIBUTING.md: new names are
kept in the package that uses them (`packages-model.ts`, `packages.ts`), the bool fields
are states (`changeable`, `ticked`), the new route field is a list named as the
setting's values are (`left_out`), and the shared files B4 also changes (`page.py`,
`pagehandlers.py`, `add.ts`) carry small edits, each in one place; `views.ts` is unchanged.

No switch was added: nothing new is off by default, and no step is needed after landing.
No deploy step.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the moxi checkout, 780M, 37763 files.
  Its clone time can't be told here (it was there at the first command). Files read, in
  `notes/designs/home-project-form/`: `cloud-prompt-b6.md`, `brief-b6-build-1.md`,
  `base-b6-1.md`, `note-b6.md`, `design.md` (sections 1, 8, 9.3, 9.4, 10, 11, the data
  block's B6 entries), `lead-notes.md` (its B6 lines), `b5-build.md` (the next stages'
  notes and its decisions), `b7-build.md` (its preview proof). No file the brief or the
  design names was missing; no picture was needed.
- Not done here that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
  - Windows (mini-2) and macOS (mac-1) runs: no such machines;
  - Firefox and WebKit runs, and the render set with its shots: not made here;
  - the commit step's `moxi repo rules` and Commit-Check trailer: none here; commits carry
    no trailer and end with `[skip ci]`;
  - the module-shaping and commit skills: not here (CONTRIBUTING.md followed).
- Installed or worked around: `/etc/uv/uv.toml` with `native-tls`, user `checker`, uv,
  the CA bundle and tini (about 1 minute); `uv sync --all-packages` and `npm ci` (about
  1 minute, in the background); Playwright asked for revision 1248 and the image has 1243:
  symlinks under `/home/checker/.cache/ms-playwright` (about 1 minute); the
  `ci/queue-537f9e3a1f7e-1157` ref was gone, the base fetched by its commit.
- Times (UTC): first command 20:28:30; last push at the report's commit (about 21:09).
  Test and check runs took about 20 minutes of the 41 minutes of wall time (the five
  repeats, the 227 s browser suite and the static check the longest).
- Tokens, taken at 21:07:37 UTC from this session's transcript (one count per message id):
  input 228, cache read 21,118,489, cache creation 231,500, output 67,511, over 121
  requests.

## Hand-in

state: done
left: none
owed: Windows run on mini-2, in the checkout: `uv run --locked python -m pytest packages/projects -n 2` (the browser tests skip off Linux)
owed: macOS run on mac-1, in the checkout: `uv run --locked python -m pytest packages/projects -n 2`
owed: Firefox run: `uv run --locked python -m pytest packages/projects/tests/test_browser_packages.py packages/projects/tests/test_browser_home_projects.py packages/projects/tests/test_browser_panel.py packages/projects/tests/test_browser_remove.py -m browser -n 2 --ui-browser firefox`
owed: WebKit run: the same command with `--ui-browser webkit`
owed: the render set at the tip, and a look at its pictures: in `packages/projects`, `uv run --locked python -m pytest -m render --ui-shots DIR` (or `moxi rounds render` for the round), which shoots `ui:#projects-add-packages` and `projects:edit/Beta_1.2` at 390, 1280, 1440 and 1920 px, light and dark
owed: the check at the tip: `moxi rounds check moxi/home-project-form B6 --wait`

Built in three commits on `claude/cloud-build-hpf-b6`: `175ee1124` (S1, the list on the
form), `14b2dd3c8` (S2, Edit and a remove's warnings), `2e05385af` (S3, docs, the
preview proof, render tests). Nothing is left uncommitted. The brief says the builder
finishes; this hands in, and the lead queues the finish. The scratch folder and its
throwaway home stay in this sandbox and go with it; nothing of them is cited but what is
written above.
