# B1 build: 3 small fixes of projects

The build's report, written here in place of the round folder's b1-build.md. Base
cb0340c765781b159cb203a2b050484eb4f98d5f, branch claude/cloud-build-fxp2-b1.

## Slice 1 (B1): every fix of small-fixes.md

Commits, oldest first:

- d6bcc4943 `projects: the list's last card takes the frame's bottom corners`
- 3787b7318 `projects tests: the Edit panel's Save is pressed once its reads are in`

small-fixes.md lists the budget fix first. It is left out, so nothing of it is committed.
The other two fix different files and name no order between them.

### projects-hook-path-budget-red-on-windows: left out

The fix asks for two runs on a quiet mini-2, one at main and one at a commit from before
Dec 26. Windows can't be run here, so the cause can't be established. What I could run and read:

- Linux, 4 cores, load average 0.9 to 1.4, 10 whole runs of
  `test_projects_part_of_the_hook_path_stays_under_its_budget` at each commit. This VM is
  noisy, so a single run can pass or fail:
  - c21803777 (before Dec 26): 4.5, 3.6, 5.4, 5.1, 4.5, 1.6, 3.4, 3.8, 2.1 ms. One of the 10
    runs printed no figure.
  - cb0340c (base): 5.4, 6.1, 3.5, 1.2, 3.6, 4.0, 8.2, 1.3, 3.9, 4.1 ms.
  - The medians are about 3.8 and 3.9 ms. No cost came in on Linux.
- A Windows-only lead I read and ruled out. df6a0aaa3 (Dec 25, 20:11 −06:00, the night
  before the first red run) makes `platform` give up its WMI query in Moxi's own Windows
  processes. `platform` then falls back to the `ver` command, a child process, which would
  cost tens of ms. The timed child is `python -I -c` with code that imports moxi, so it is
  one of Moxi's own. But nothing on projects' part of the path asks `platform` anything:
  api.py, module.py, moxi.store and moxi.modules import no `platform`. The sibling test
  `test_the_reads_add_only_projects_sqlite3_and_the_store_helper` pins the modules that
  part may add, and `platform` is not among them. If that test is green on Windows, this
  lead is out.
- Between c21803777 and the base, projects' read path changed in moxi/modules.py (reading
  announcements: 9bbcf34fe, 9bc7637b6, 65dee87e3), projects/api.py and module.py
  (f7a8c86bd, 6e7fdff33) and moxi/store.py (279bec9ef). None of them is Windows-only as
  far as I can read, and Linux shows no cost.

The budget is not raised on a guess. It goes back to wait:
`moxi rounds fix back moxi projects-hook-path-budget-red-on-windows --reason "no cost came in on Linux (medians 3.8 ms before Dec 26, 3.9 ms at base); the two quiet Windows runs decide"`.
The Windows runs are under owed below.

### projects-open-last-card-covers-the-frames-bottom-corners: made (d6bcc4943)

The cause, read and then shown in Chromium: the kit gives the frame (`.moxi-box`) its
rounded corners, and the table's first child its top corners. Nothing gives the last
row its bottom corners. An open card has an opaque background
(`.projects-table moxi-ui-row[open]`), so as the last card its square bottom paints over
the inside of the frame's rounded bottom border, at every width.

The mend is in packages/projects/web/src/page.ts. It is a rule outside the media blocks,
so it holds at any width: `.moxi-box > .moxi-table:last-child > :last-child` takes the
frame's bottom radii as longhands. So:

- a lone card keeps the top corners the narrow rule gives it;
- a table with something drawn after it in its frame (the folders box's More row) is left
  alone;
- the Earlier box's table, last in its box, gets the same corners.

I rebuilt the bundle with `npm run build`. Only projects' page.js and build-stamp.txt
changed. I added a CHANGELOG entry.

The test, in packages/projects/tests/test_browser_opened.py:
`test_an_open_last_card_keeps_inside_the_frames_rounded_bottom_at_any_width[390|1280]`.
It opens the last card at 390 px and at 1280 px, checks the card is painted and ends the
frame, and compares its bottom radii with the frame's.

- At the base it fails at both widths: `['0px', '0px'] == ['10px', '10px']`.
- With the fix it passes at both widths, in both time arrangements.

### projects-edit-save-answer-never-shows-in-firefox-by-chance: made in the test (3787b7318)

The fix asks which of two causes it is: a press lost to a redraw, or an answer whose
line is dropped. It is the first.

- **A probe in Chromium:** I watched Save's place on every frame. The Edit panel showed at
  57 ms. At 86 ms its packages list (`.pkp`, with its notes) came in above the buttons, and
  Save moved from y 532 to y 1243. The packages read starts when the panel connects and
  lands after the panel is drawn. The panel's `api/where` note line is drawn above Save too.
- **Why a press is lost:** the test fills Folder, chooses Kind and clicks Save at once. If
  the list lands between Playwright taking Save's point and the press, the press goes where
  Save was. Then no save is sent, no said line is drawn, and the row keeps its old folder
  with the panel open and Edit pressed. That is the CI snapshot.
- **Why the second cause does not fit:** no save reached the store, since the list read after
  a save would have drawn the new folder. Also, nothing in panel.ts drops `#said` on a read:
  `willUpdate` touches `#edit` only, and only an input or change event clears `#said`.

The test pressed too early, so the mend is in packages/projects/tests/test_browser_page.py.
The Edit panel's presses on Save go through `ui_press`: it clicks once the page root has no
layout-deciding read out, as the file's Add panel presses on Add project already do. A
comment at the named test says why. That is the named test's two presses and the same
press in three more tests of the file. The one press whose questions preview is held back
on purpose stays a plain click, because `ui_press` would never settle while it is held.
There is no sleep, no retry and no loosened assertion.

No test here fails without the mend. The miss comes by chance, and Firefox can't run here.
panel.ts is not changed (see Decisions).

Runs: test_browser_page.py whole, 11 passed. Its edit and lead tests (4) at -n 2, 5 runs:
5 of 5 passed, 18.8 to 19.9 s each.

### Tests and checks

All runs are in Chromium on Linux, at -n 2, after both commits.

- packages/projects plain suite: 954 passed, 28 skipped in 30 s.
- packages/projects browser suite (`-m browser`): 214 passed in 287 s.
- test_browser_opened.py whole: 23 passed. The new test fails at the base, as above.
- `moxi-dev check --only names packages/projects`: exit 0. ruff on both test files: pass.
  `npm run check`: types and built files match.
- `moxi-dev check --static`: exit 0. Its line:
  `commit 3787b7318ddd | packages: none | lock not run | tags pass | refs pass | names pass | ruff pass | release pass | pronouns pass | machine pass | times pass | reads pass`.
  It picked no package even though a local `main` was set to the base.
- `moxi-dev check --only lint packages/projects`: 2 contracts kept, deptry clean, exit 0.
- No red test seen, beyond the budget test's noisy single runs described above.
- Render: test_browser_whole.py and others in projects, and launcher's
  test_browser_project_facts.py, already show the page with data through `ui_render`, so no
  render test was added. No pictures were made here.

### What the next slice must know

Nothing: this is the stage's only slice.

## Decisions

- **Budget fix left out.** Its cause can't be established without Windows, and the budget
  isn't raised on a guess. Weight: small. It forecloses nothing.
- **Bottom corners mended at any width, in projects' page.ts.** ui's kit.ts could do the
  same for every boxed table. That is another package, so I left it alone. Weight: small.
  It forecloses nothing. Seen by reading, not mended: the row's own hover background
  (`.line:hover` in ui's row.ts) on a closed last card is square too, so it may show the
  same corner fault on hover.
- **Save mend in the test, not the page.** The late packages list moving Save by some
  700 px is real for a person as well: a click in the first tens of ms can miss. A page
  change would change behaviour the fix doesn't name, for example holding the panel until
  its reads are in, or drawing the packages list below the buttons. Left out, as the lead's
  note asks. Weight: small. It forecloses nothing.
- **Without the commit skill:** the commit form follows the repo's git log (a `projects:` or
  `projects tests:` subject, a plain body) and CONTRIBUTING.md (a CHANGELOG entry for the
  page change, none for the test-only commit). No trailers; the last line is `[skip ci]`.
- **Switches:** none.
- **Deploy steps:** none.

## The cloud session

- **The notes copy:** /home/user/moxi-notes, beside the moxi checkout: 845 MB, 40,134 files.
  Its clone time can't be told from here.
- **Files read:**
  - in fixes-projects-2: cloud-prompt-b1.md, brief-b1-build-1.md, base-b1-1.md,
    small-fixes.md, lead-notes.md, round-note.md, slices-b1.txt,
    queue-fxp2-b1-vb1.md, queue-fxp2-b1-rjudge.md;
  - in fixes-projects-1: verify-b1-fxpj1-b1-vb1.md (its L1) and part of b1-build.md.
- **Named but not there:**
  - comms:4611686018427466962 and comms:4611686018427473889 (named in small-fixes.md);
  - the CI job log in the third fix (not opened);
  - a design.md (the brief names the design; this round has none, and small-fixes.md was
    the scope).

  I went on without all of them.
- **What this session could not do**, that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch);
  - mini-2, mac-1 and the Firefox and WebKit runs;
  - the commit step's `moxi repo rules` and its Commit-Check trailer;
  - the commit and module-shaping skills (CONTRIBUTING.md and git log stood in);
  - a render set.
- **What I installed or worked around:**
  - uv's native-tls setting, a checker user, tini, a copy of the CA bundle: about 1 min;
  - Playwright asked for revision 1248 of Chromium and the headless shell, so I linked both
    names to the preinstalled 1243: about 1 min;
  - `npm ci` for the web build: under 1 min;
  - foreground commands here end after 120 s, not 10 min, so the long runs went to the
    background with a log and I waited on the log.
- **Times (UTC, 2027-01-01):** first command 04:25:50; last push about 05:01.
  - Test and check runs took about 20 of the 35 min: browser suite 5 min, static check and
    lint 5 min, names checks about 1 min each, the rest short.
- **Tokens**, taken 04:58:54 UTC from /root/.claude/projects/-home-user/<session>.jsonl,
  counted once per message id:

  | Figure | Tokens |
  | --- | --- |
  | input_tokens | 133 |
  | cache_read_input_tokens | 7,757,887 |
  | cache_creation_input_tokens | 116,962 |
  | output_tokens | 26,152 |

  Requests: 71.

## Hand-in

state: done
left: projects-hook-path-budget-red-on-windows, left out: the two quiet Windows runs decide it; then `moxi rounds fix back moxi projects-hook-path-budget-red-on-windows --reason "no cost came in on Linux; the two Windows runs decide"`
owed: mini-2, at c21803777: `uv run --locked python -m pytest packages/projects/tests/test_budget.py -m slow -s -k stays_under_its_budget`
owed: mini-2, at main: `uv run --locked python -m pytest packages/projects/tests/test_budget.py -m slow -s -k stays_under_its_budget`, and `-k reads_add_only` to confirm no `platform` is added there
owed: Firefox: `uv run --locked python -m pytest packages/projects/tests/test_browser_page.py packages/projects/tests/test_browser_opened.py -m browser -n 2 --ui-browser firefox`
owed: WebKit: `uv run --locked python -m pytest packages/projects/tests/test_browser_page.py packages/projects/tests/test_browser_opened.py -m browser -n 2 --ui-browser webkit`
owed: Windows (mini-2) and macOS (mac-1): `uv run --locked python -m pytest packages/projects/tests/test_browser_page.py packages/projects/tests/test_browser_opened.py -m browser -n 2`. Both files skip off Linux, so these only confirm they collect and skip.
owed: the render set of projects' page at the tip (`moxi rounds render`), and the scoped check `moxi rounds check moxi/fixes-projects-2 B1 --wait`

Changed test files for the lead's runs: packages/projects/tests/test_browser_opened.py and
packages/projects/tests/test_browser_page.py. The bundle and stamp were rebuilt with
`npm run build`. The lead queues the finish; this build does not run it.
