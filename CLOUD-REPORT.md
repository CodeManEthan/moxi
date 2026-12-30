# B1 build: the 3 small fixes of projects

Base 31bb5db6db14cd71b4c433e99c226afad73e36fd, branch claude/cloud-build-fxpj1-b1. One
slice, B1: every fix of small-fixes.md. No slice was on the branch before this build
(`git log 31bb5db..HEAD` was empty at the start).

## Slice B1: the small fixes

Commits: d57cdc1fc (narrow list frame), 3e6e6c661 (Edit press). The hook-path budget fix
has no commit: it was left out (below).

| fix | result |
|---|---|
| projects-hook-path-budget-red-on-windows | left out: no cost came in on Linux; Windows runs owed |
| projects-narrow-list-frame-has-no-top-edge | made otherwise (d57cdc1fc) |
| projects-edit-button-press-does-nothing-in-firefox-by-chance | made in the test (3e6e6c661); the page loses no press |

### projects-hook-path-budget-red-on-windows: left out

What projects' part of the hook path imports and reads: `moxi_projects` (the package
`__init__`), `moxi_projects.module`, `moxi_projects.api`, `sqlite3`, and `moxi.store`
through which `get` and `for_path` open the store. The module test pins this set
(`ALLOWED` in test_budget.py), and it passes at the base. Between c21803777 (the last main
merge before Dec 26, 2026-12-25 17:48 -06:00) and the base, api.py gained interface 5,
`packages_left_out`, whose imports (`moxi.config`, `.settings`) sit inside the call, so not
on the read path. module.py gained only constants. paths.py and store.py changes are in the
core's part (socket paths, the terminal record) or in docstrings. Nothing new for Windows
only comes onto the read path.

Measured on Linux (4 cores, load average 0.3 to 0.4), each a whole run of
`test_projects_part_of_the_hook_path_stays_under_its_budget` (15 runs of each kind, fastest
compared):

- c21803777 (before Dec 26): 4.4, 4.0, 3.9 ms
- 31bb5db (base): 4.1, 3.6, 3.6 ms

No cost came in. The budget was left alone, as the lead's note asks. The two commands for
a quiet Windows machine (mini-2), one in a checkout at each commit, tell a new cost from a
budget that never held on Windows:

    git checkout c21803777 && uv run --locked python -m pytest packages/projects/tests/test_budget.py -m slow -s -k stays_under_its_budget
    git checkout 31bb5db6db14cd71b4c433e99c226afad73e36fd && uv run --locked python -m pytest packages/projects/tests/test_budget.py -m slow -s -k stays_under_its_budget

The same figure at both commits (about 31 ms) means the 4 ms budget never held on
Windows. Then it gets a Windows figure, with the measurement in the test's comment. A low
figure at c21803777 and a high one at the base means a cost came in. It goes back to wait:
`moxi rounds fix back moxi projects-hook-path-budget-red-on-windows --reason "no cost came in on Linux; the two Windows runs above decide"`.

### projects-narrow-list-frame-has-no-top-edge: made otherwise (d57cdc1fc)

Cause, found in Chromium at 390 px: the hidden label row draws no rule. It is
`display: none`, so the fix's first guess does not hold. The kit puts the frame's top
corners on the table's first child (`.moxi-box > .moxi-table > :first-child`). At 720 px and
under, that child is the hidden label row, so the first card has square corners. A closed card
is transparent and nothing shows. An open card has a background
(`.projects-table moxi-ui-row[open]`), and its square top paints over the inside of the
frame's rounded corners. What remains is the straight top line, with the side borders
starting below it. That is the render's "lone rule" on `open/Beta_1.2`, where the
opened project is the list's first card. Seen in a probe screenshot before and after the
change.

Mend in packages/projects/web/src/page.ts alone: in the 720 px media block, the first child
after a hidden label row (`.moxi-labels:first-child + *`) takes the frame's top radius.
Bundle rebuilt (`npm run build`; only projects' page.js and build-stamp.txt changed).
CHANGELOG entry added.

Test, another file than the one the fix names (reason: the named render test is launcher's
and only shoots the page; a check that fails without the fix needs an assertion):
packages/projects/tests/test_browser_opened.py
`test_an_open_first_card_keeps_inside_the_frames_rounded_top_on_a_phone` opens the first card at
390 px and compares its top corners with the frame's. At the base it fails
(`['0px', '0px'] == ['10px', '10px']`), with the fix it passes, in both time arrangements.

Render test that shows the page, light and dark, at 390 px:
packages/launcher/tests/test_browser_project_facts.py::test_opened_project_with_long_agent_name_cuts_off_no_text_at_any_width
(the fix names it as tests/test_browser_project_facts.py; it is launcher's). Run here in
Chromium as a plain browser test: passed. Its pictures were not made here.

### projects-edit-button-press-does-nothing-in-firefox-by-chance: made in the test (3e6e6c661)

Read and probed in Chromium:

- The page does not lose a press to a redraw. The rows are drawn with `repeat` keyed by
  project key, the foot's `Edit` is one Lit template, and a list read with the same data
  keeps every node. A probe marked the Edit button and its row, read the list again
  between mouse down and mouse up, and found both the same elements afterwards.
- What moves is the opened project. The installed modules' facts components report on
  their own after the list's read, and their rows come in above the foot. Right after the
  save, the test sees the missing folder in the Folder row. At that point the opened row was 245 px tall.
  1.5 s later it was 287 px, after launcher's "Agents here" and "Launch" rows came back.
  In one probe the Edit button moved from y 569.5 to 635.5 between the point being taken
  and the press. That press landed on the row above Edit, and the panel never came. That
  is the CI failure's shape: the row is open and shows its Edit, and the panel never comes
  within 20 s. Playwright checks the hit target first, but input dispatched after a late report
  can still land on the old point, which fits a failure that came by chance once in 183.
- That report shrinking and growing comes from the other modules' facts components
  (launcher's here), not from projects' page, so mending it is another package's work. Not done.

Mend, in packages/projects/tests/test_browser_page.py: the tests' `edit_panel` helper
presses Edit with Enter on the button (`locator.press("Enter")`) in place of a pointer
click, so no late row can move the press away. It has a comment saying why. This is
neither a wait nor a retry. A new test,
`test_a_list_read_between_the_save_and_the_press_keeps_the_edit_button`, saves a missing
folder and closes the panel. It then reads the list again (the changed event, waited on by
its `api/projects` answer and the page's `updateComplete`), checks that the row and its
Edit are the same elements, and opens the Edit panel. It passes at the base too: it shows
that the page keeps the press, which the lead's note asked to have shown. No test
here fails without the mend, because the miss is a timing chance and Firefox can't run here.

test_browser_page.py's whole browser file: 11 passed. The new test and the failing one
together, 5 runs at -n 2: 5 of 5 passed.

### Tests and checks

- packages/projects plain suite at -n 2: 953 passed, 28 skipped (after each commit).
- packages/projects browser suite in Chromium at -n 2: 185 passed in 223 s (at d57cdc1fc);
  after 3e6e6c661, test_browser_page.py again: 11 passed (the only file that changed).
- launcher test_browser_project_facts.py `-k "long_agent_name or long_name_wraps"`: 2 passed.
- `moxi-dev check --only names|refs|ruff packages/projects`: pass. `npm run check`: types
  and built files match.
- `moxi-dev check --only lint packages/projects`: import contracts kept, deptry clean, exit 0.
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine,
  times, reads, starts pass). It picked no package, because a local `main` was set to the
  base for it (GitHub's main is old).
- No red test seen.

### What the next slice must know

Nothing: this is the stage's only slice.

## Decisions

- Budget fix left out, with its reason: no cost came in on Linux, and the budget can't be
  raised on a guess. Weight: small. It forecloses nothing, and the two Windows runs above decide it.
- Narrow frame mended differently from the fix's text: the hidden label row draws no rule,
  so the first card takes the frame's top corners. Weight: small, the same look as the
  wide table. It forecloses nothing. The kit (ui's kit.ts) could do this for every page
  with the same pattern. That is another package, so it was left alone. Pages that may have the same
  open-first-card fault: any boxed `.moxi-table` with `.moxi-labels` first and an opaque
  open row. Not checked.
- The same open row at the frame's bottom: an open last card's square bottom would likewise
  cover the frame's bottom corners at any width. Seen by reading only, not in the fix's
  text, and not mended.
- Edit press mended in the test, by keyboard. The page's layout shift, where late facts rows
  move the foot, is a real effect for a person too. A page change (holding a module's rows,
  or drawing the foot above them) is a behaviour the fix doesn't name, and it touches the
  facts components' reports. Left out. Weight: small. It forecloses nothing.
- Without the commit skill: the commit form followed the repo's git log (a `projects:`
  subject, a plain body) and CONTRIBUTING.md (a CHANGELOG bullet for the page change; none
  for the test-only commit). No trailers, last line `[skip ci]`, as the cloud prompt asks.
- Deploy step for the lead: none. No switch added.

## The cloud session

- The notes copy: /home/user/moxi-notes, 766M, 36,891 files (not counting .git). Its clone
  time can't be read here; it was in place at the first command. Files read:
  notes/designs/fixes-projects-1/cloud-prompt-b1.md, brief-b1-build-1.md, base-b1-1.md,
  small-fixes.md, note-b1.md, lead-notes.md, slices-b1.txt, round-note.md,
  queue-fxpj1-b1-rjudge.md, the head of queue-fxpj1-b1-vb1.md (a checker's brief, not
  mine), and parts of notes/designs/handoff-before-expiry/render-b2.md (the report the
  narrow-frame fix names). Missing: the comms messages the fixes cite
  (comms:4611686018427466962, comms:4611686018427471384), the CI job link of the Edit fix
  (not opened), and the render pictures render-b2.md names. I went on without each. The
  fix's "tests/test_browser_project_facts.py" is not in projects; it is in launcher (and
  six other packages), and launcher's holds the named test.
- Not possible here, though a builder on the lead's computer does them:
  - moxi rounds claim, next, check, merge-target, finish and switch: there is no round store.
  - mini-2 (Windows) and mac-1 (macOS) runs.
  - the commit step's `moxi repo rules` and its Commit-Check trailer.
  - the commit and module-shaping skills.
  - Firefox and WebKit runs.
  - the render set and a look at its pictures.
- Installed or worked around: uv's native-tls config, the checker user, uv and the CA
  bundle copied, git safe.directory, and tini through apt (together about 1 min). Playwright's
  chromium-1248 and headless-shell-1248 were linked to the preinstalled 1243 builds (about 1 min). `npm ci` for the
  web build (about 1 min). A worktree at c21803777 in /home/checker/scratch/old for the
  budget measurement (removed at the end). A local `main` at the base
  for `moxi-dev check --static` (local only, not pushed).
- Times (UTC): first command 12:49:12, last push at the report's commit (about 13:16). Test and
  check runs took about 12 minutes of the roughly 27 minutes of wall time.
- Tokens, taken 13:14 UTC from /root/.claude/projects/-home-user/86b0aba0-5bbb-5625-8b42-f959bebea661.jsonl,
  each message id once: input 193, cache read 11,167,778, cache creation 137,625,
  output 37,483, requests 101.

## Hand-in

state: done
left: Windows, the budget at both commits on a quiet mini-2: `git checkout c21803777 && uv run --locked python -m pytest packages/projects/tests/test_budget.py -m slow -s -k stays_under_its_budget`, then the same at 31bb5db6db14cd71b4c433e99c226afad73e36fd
left: Windows and macOS, the changed test files: `uv run --locked python -m pytest packages/projects/tests/test_browser_opened.py packages/projects/tests/test_browser_page.py -m browser -n 2`
owed: Firefox and WebKit runs of the changed browser files: `uv run --locked python -m pytest packages/projects/tests/test_browser_opened.py packages/projects/tests/test_browser_page.py -m browser -n 2 --ui-browser firefox` (and `--ui-browser webkit`)
owed: the render set at the tip, for packages/launcher/tests/test_browser_project_facts.py::test_opened_project_with_long_agent_name_cuts_off_no_text_at_any_width, light and dark at 390 px (`moxi rounds render`)
owed: `moxi rounds fix back moxi projects-hook-path-budget-red-on-windows --reason "no cost came in on Linux; the two Windows runs decide"` before the finish
owed: the scoped cloud check at the tip (`moxi rounds check moxi/fixes-projects-1 B1 --wait`)

Two of the three fixes are built, each in its own commit. The budget fix is left out with
its measurements. The finish is the lead's to queue.
