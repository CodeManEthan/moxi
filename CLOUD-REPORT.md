# B1 build: usage's Projects tab, the range menu above the charts and the table

Branch `claude/cloud-build-ura-b1`, base 84833db5b80aefafe7ee90ec7de4b481bbd3523e. One
slice, built in this one cloud session.

## S1: the range menu and its two dates on a line of their own

Commit 790020c4a (`usage: the Projects range menu on a line above both sections`).

### What changed

- `packages/usage/web/src/projects.ts`: the range select is in a
  `div.moxi-toolbar.ptop[data-part=range-line]`, the first child of
  `div[data-part=projects]`, so it comes before both sections in the markup, in reading
  order and in the keyboard's order. The two days of a range of one's own
  (`form[data-part=custom]`) follow it directly. The two sections now sit in a new inner
  `div.pgrid` that holds the two-column grid (one column under 720 px), so the line stands
  above both sections at every width, with the sections side by side or stacked. The table
  section's head keeps its words and loses the empty `moxi-section-acts` holder. The line
  is drawn whenever the tab is drawn: while it reads, with no place in the range and with no
  chart. The head comment says where each part stands now. `#range` drops the parameter it
  no longer used.
- Styles: the line and the two days use the Prices tab's spacing (`margin: 0 0 16px` on the
  toolbar, `-8px 0 16px` on the form) and the kit's `moxi-toolbar`. I added no new look.
  The grid's rules moved from `.prj` to `.pgrid`.
- Built files `packages/usage/src/moxi_usage/web/page.js` and `build-stamp.txt`, made with
  `npm run build` (only usage's files changed).
- `packages/usage/README.md`: the Projects paragraph says the select stands on a line of its
  own above the charts and the table at every width, with the two days directly under it.
- `packages/usage/CHANGELOG.md`: a bullet at the top of Unreleased.
- `packages/usage/tests/test_browser_projects.py`, the browser tests:
  - new `test_the_range_menu_stands_before_the_charts_and_the_table[projects|folders-1440|390]`
    (4 cases). The line is the tab's first child and the select comes first in the
    keyboard's order. It comes before the charts section, the places section, the first
    chart and the table in document order. It is not inside either section, and the places
    head has no acts holder. On the page it sits wholly above both sections, and the select
    sits above the first chart and the table. At 1440 px the sections sit side by side; at
    390 px they are stacked. The table heading's words are unchanged. Choosing Last 30 days
    from the line changes both headings and the table's rows. Runs with projects installed
    (`shell`) and without (`small`, the Folders tab).
  - new `test_the_two_days_stand_under_the_menu_above_both_sections[1440|390]`. The form is
    the line's next sibling, under the line and above both sections. `Set` takes both
    headings to the days. Over days with no place and no chart, the menu and the two days
    stay first and above both. Choosing Last 30 days afterwards closes the form and both
    sections follow.
  - changed `test_the_places_of_this_window_are_listed_dearest_first_and_the_range_widens_them`:
    it used to find the select inside the places section; now it finds it in
    `[data-part=range-line]`. Its asserts are unchanged.
  - changed `test_projects_with_its_tables_open_cuts_off_no_text_at_any_width`: it also opens
    the two days under the menu, so the clipped-text check reads the new line with its form.
  - changed `test_projects_cuts_off_no_text_at_any_width` (render): it asserts the line's
    select is shown before the clipped-text read. The read covers the whole page, so the new
    line is included.
  - the module docstring says what the file covers now.
- No other package's tests look for this menu. I grepped `packages/*/tests` for
  `range-line`, `data-part=places` and the Range combobox, and only usage's tests have them.
  Inside usage, `test_browser_borders.py::test_projects_table` finds `[data-part=range]` and
  `[data-part=custom]` by the tab view, so it holds unchanged and passed.

### Tests and checks (Linux, Chromium, 4 cores, -n 2)

- `test_browser_projects.py -m browser`: 18 passed (84.9 s), before the commit.
- `test_browser_borders.py test_browser_phone.py -m browser`: 14 passed (115.6 s), before
  the commit.
- Usage's whole plain suite (`pytest packages/usage -n 2`): 3424 passed, 5 skipped (112 s).
- Usage's whole browser suite, `-m browser` in two parts by file: the first 11 files
  passed 125 (412 s), the other 10 passed 115 (392 s). That is 240 passed, 0 failed.
- The three new or changed tests that wait on the browser and its server, five times under
  -n 2 (`-k "range_menu_stands or two_days_stand or tables_open"`): 7 passed each time, 5 of 5.
- `npm run check`: 14 packages, types and built files match. `npm test -w
  packages/usage/web`: 486 passed.
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine,
  times, reads and starts pass).
- `moxi-dev stamp`: pass.
- `moxi-dev check --only lint`: sync pass, lint pass, exit 0.
- `moxi-dev check --only names packages/usage`: exit 0. `ruff check` on the test file: pass.
- Nothing ran red, so no red-at-base question arises.

### What the next slice must know

There is no next slice. The scope asks that the page's pictures are shot again and judged.
The render test is unchanged in what it shoots, but the page has changed, so the render set
is owed (see Hand-in).

## Decisions the scope left open

- **An inner grid `div.pgrid` instead of making the line span the one grid** (light). With a
  spanning line, the line-to-sections gap would have been the grid's 32 px row gap, and
  changing that gap would also change the gap between the stacked sections on a phone,
  which the scope keeps. The inner grid keeps both gaps as they were. `div[data-part=projects]`
  keeps its name and holds the line, so every test that scopes to it holds. It forecloses
  nothing.
- **The line uses the Prices tab's toolbar and spacing** (light). The note asks for the
  page's own look. Prices already has a range line above its sections (`moxi-toolbar`,
  16 px under it, the two days 8 px under the line), so Projects now matches it. It
  forecloses nothing.
- **The places head keeps the `moxi-section-head` div, holding only its `h2`** (light). Only
  the empty acts holder goes, as the note says. The head's 36 px min-height stays, so the
  two sections' heads still line up side by side.
- **The clipped-text test with the tables open now opens the two days as well** (light),
  rather than adding another 16-read test. The line and the form are then read at every
  width in one run.
- No switch, no deploy step, no new restriction.

## The cloud session

- The notes copy was at `/home/user/moxi-notes`, beside the checkout: 809M, 38913 files. I
  can't tell how long its clone took, because it was in place before my first command. I
  read, in `notes/designs/usage-range-above/`: `cloud-prompt-b1.md`, `brief-b1-build-1.md`,
  `base-b1-1.md`, `note-b1.md`, `scope.md`, `lead-notes.md`, `round-note.md` and
  `slices-b1.txt`, plus the headings and some lines of `queue-ura-b1-vb1.md` and
  `queue-ura-b1-rjudge.md`. No file I was sent to was missing: the round has no
  `design.md`, as the prompt says, and there are no earlier build reports (`b1-build.md`
  absent, since this is the first build).
- The ref `ci/queue-84833db5b80a-1178` was gone. The fetch of the commit by its id worked.
- What this session could not do that a builder on the lead's computer does:
  - moxi rounds claim, next, check, merge-target and finish: there is no round store here.
  - mini-2 (Windows) and mac-1 (macOS) runs: there are no such machines here.
  - Firefox and WebKit runs, the render set (`moxi rounds render` / `moxi-dev shots`) and a
    look at its pictures.
  - The commit skill's `moxi repo rules` and Commit-Check trailer: I committed with a plain
    message ending `[skip ci]`, as the prompt says.
  - The commit and module-shaping skills are not here. I followed CONTRIBUTING.md instead.
    The CHANGELOG bullet is at the top of Unreleased, no version is touched, and no public
    surface is added or moved.
- What I installed or worked around:
  - The `checker` user, uv in `/usr/local/bin`, the CA bundle and uv's native-tls: under 1
    minute.
  - tini through apt, in the background: about 1 minute.
  - `npm ci` and `uv sync`: about 10 seconds.
  - The Playwright 1248 folder names, symlinked to the preinstalled 1243 Chromium and
    headless shell: under 1 minute. The tests ran on it without trouble.
  - Long runs went in the background under setsid with logs under `/home/checker`. They all
    ended before this report.
- Times (UTC): first command 2026-12-31 05:37:53. Slice pushed 05:48:08. Last push: the
  report commit, about 06:12. Test and check runs took about 28 of the roughly 34 minutes
  of wall time (unit 2 min, browser 16 min, repeats 3.5 min, static 4 min, lint 1.3 min,
  plus the earlier targeted runs, some of them side by side with the static check).
- Token count, taken 2026-12-31 06:11 UTC from
  `/root/.claude/projects/-home-user/<session>.jsonl`, each message id once:
  - input_tokens 111
  - cache_read_input_tokens 5,698,527
  - cache_creation_input_tokens 97,612
  - output_tokens 20,384
  - requests 59

## Hand-in

state: done
left: none
owed: Windows run of usage's tests on mini-2, `moxi remote run mini-2 -- uv run --locked --all-packages pytest packages/usage/tests -n 2 -q -p no:cacheprovider`
owed: macOS run of usage's tests on mac-1, `moxi remote run --system-temp --env UV_PYTHON=3.12 mac-1 -- uv run --locked --all-packages pytest packages/usage/tests -n 4 -q -p no:cacheprovider`
owed: usage's browser tests in Firefox and WebKit, `uv run --locked python -m pytest packages/usage/tests/test_browser_projects.py -m browser --browser firefox --browser webkit -n 2 -p no:cacheprovider` (or the repo's own way of choosing the engine)
owed: the render set at the tip and its judging, `moxi rounds render moxi/usage-range-above B1` (the page's pictures shot again, as the scope's "done when" asks)
owed: the cloud check, `moxi rounds check moxi/usage-range-above B1 --wait`, then the finish, which the lead queues

S1 is built in 790020c4a on `claude/cloud-build-ura-b1`. Usage's plain and browser suites
are green in Chromium on Linux, and so are the static, stamp, web and lint checks. The
browser tests on Linux skip on Windows and macOS by their own mark, so the runs owed there
are of the plain suite. Nothing is uncommitted.
