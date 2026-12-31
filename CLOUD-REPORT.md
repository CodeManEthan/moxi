<!-- claude/cloud-build-sar-b3-build-2-sar-b3-f1-sar-b3-f2 -->

## Fix pass (sar-b3-f2)

From a cloud session. Branch `claude/cloud-build-sar-b3-build-2-sar-b3-f1-sar-b3-f2`, cut at
`de61736739d9aeb7b59707f81c81ea55f3ba3003` (the first fix pass's tip; the same files as
`666de55749` on the lead's computer). Fix commits `10dea727f` (L46, L47, built files) and
`8889291ea` (one older page test brought in line with L46's fix). This section is this pass's
part alone, to go behind the earlier sections of b3-build.md.

**Merge:** none. The brief says no merge of main; none was fetched or merged, and
`moxi rounds merge-target` was not run (there is no round store here).

- **L46 (major): the code mends it.** On the session's page the Subagents box is now drawn
  only beside turns that were read. While the turns' read is refused (an older session
  whose folder isn't answering, or a session the server can't find), or not read yet, the
  subagents' refusal comes from the same lookup. The status line already says it, and no
  box is drawn (`thread-page.ts`, `renderSubagents`, through `SessionView.listingRefused`,
  new, in `view.ts`). I took "draw no box" over a plain-words line because that is what the
  page's other parts do in this state: the facts, the kept line and Background all draw
  nothing when their reads are refused. A plain line would only say again what the status
  line says. A subagents refusal beside turns that were read is a refusal of its own and
  still shows. I checked the other places on the page that read through the same way in:
  the facts (`/api/session`) and Background (`/api/shells`) draw nothing on a refusal, and
  the reading pane opened at a subagent's address under the refused session shows no raw
  text (the new test's `[subagent]` case checks this). The window block is not the page
  and is unchanged.
  - Test: `test_browser_older.py::test_a_refused_older_session_shows_no_subagents_box`
    `[session-away]` and `[subagent-away]`. It opens the older session's page (or its
    subagent's address) with the keyed reads refused by `<folder> isn't answering`. It
    checks that the subagents read was refused (422), the status line has the server's
    sentence, no Subagents box is drawn, the page's text holds no `was found (`, `: miss`,
    `list holds no` and no live root path, and after `Refresh` there is still no box.
    Both cases were red at the base (the box was drawn) and are green at the fix.
  - Changed test: `test_browser_page.py::test_a_session_the_page_server_cannot_find_shows_why`
    (`[12-hour]`, `[24-hour]`) used to check that the Subagents box was drawn `refused`
    beside the same refusal in the status line. That is the duplicate this fix removes, so
    it now checks that no box is drawn. The whole browser suite turned it up (red at the
    first fix commit); it is green at the tip.
  - Seen and not changed: for a session the server can't find in any folder, the status
    line still shows the server's own sentence with its roots
    (`Moxi couldn't read the session: no claude session … was found (<root>: miss)`). That is
    older than B3, `test_an_older_server_that_knows_no_such_key_keeps_the_first_refusal`
    pins it, and it is no older-session state. A plainer wording there would change the
    page's main refusal, so I left it for the lead to decide.
- **L47 (minor): the code mends it.** At 390 px the older group's heading
  (`Older sessions, kept in 2 other folders`) was 298 px wide and the column 326 px, so
  heading, gap and chip did not fit and the flex row wrapped the chip onto its own line.
  `#head` in `list-view.ts` takes `{ long: true }` for the older group. It holds the words
  and the chip in one `.s-title` (inline flex, `min-width: 0`, chip `flex: none`, aligned to
  the words' last line). When they don't fit, the words wrap and the chip stays after their
  last line, inside the column. The dim note still wraps as it did. The other groups'
  headings are drawn as before (their markup and their pictures don't change). Where the
  heading fits with its chip, the layout matches theirs: the chip is centred on the line, as
  `align-items: center` places it, through `flex-end` with `margin-bottom: -1px` (22 px chip,
  20 px line).
  - Test: `test_browser_older.py::test_the_count_of_the_older_group_follows_its_heading_at_390`
    `[open-two]` (the judge's case: the heading fits, the chip dropped), `[closed-one]` (a
    path heading over three lines), `[long]`. At 390 px, for both `Active recently` and
    the older group, it checks that the chip is on the line of the heading's last words,
    after them, and inside the column. All three were red at the base (chip top 768.5 against
    the last line's bottom 759.5 on open-two) and are green at the fix.
- **L48 to L52: nothing changed**, as the lead's note says. They are the picture kit's cut
  of a sticky head (small fix ui-shot-tiles-lose-the-band-under-a-sticky-element). This pass
  touches neither the thread head nor the kit.
- **For the re-check:** list L46 to L52 `open` with `goes = "later"`. The code mends L46 and
  L47 as above; the judge at the new tip closes them.
- **Built files:** `npm run build` at the repo root rebuilt only sessions' `page.js`,
  `window.js` (`view.ts` is shared) and `build-stamp.txt`. These are committed with the fix.
  `npm run check`: `14 package(s), types and built files match`.
- **README** (`Older sessions.`): a refused page draws no `Subagents` box of the same refusal.
  **CHANGELOG:** one bullet.
- **Citations moved:** none. **Switches, deploy steps:** none.
- **Without the skills** (commit, module-shaping): I followed CONTRIBUTING.md. The bool is a
  keyword option (`{ long }`), the getter's name reads as a question of state
  (`listingRefused`), and `moxi-dev check --only names` passes. No route, setting or public
  name was added.

### Runs (all on this cloud machine, Linux, 4 cores, Chromium; at the tip unless said)

- Node, `node --test test/*.test.mjs` in `packages/sessions/web`: 464 passed (464 at the base).
- Python, the whole sessions suite from the root, `-n 2` (test_contract.py in it):
  3354 passed, 13 skipped (105 s), the same counts as at the base.
- New tests at the base's sources and built files (with the L47 and L46 fixes left out in
  turn): `follows_its_heading` 3 failed; `shows_no_subagents_box` 2 failed. At the fix: 5 passed.
- Browser, `test_browser_older.py` whole at the first fix commit: 62 passed (221 s).
- Browser, sessions' whole browser suite at the first fix commit, three parts at `-n 2`
  (31 files, split in their sorted order 11/10/10): 294 passed, 2 skipped (704 s);
  116 passed, 2 failed (379 s; the two cases of the changed page test above); 129 passed,
  22 skipped (487 s). After the test change, `test_browser_page.py` whole: 16 passed (42 s).
  In all, at the tip: 541 passed and 24 skipped (536 and 24 at the base, with the 5 new
  tests here).
- The new and changed browser tests (they wait on page reads), five times under `-n 2`:
  5 + 2 passed each time (41 to 54 s a round).
- `moxi-dev check --only names packages/sessions`: exit 0. `ruff check` on both touched
  test files: pass.
- `moxi-dev check --static`, from the root, at `8889291ea` (362 s): exit 1. Its one failing part is `tags`, and only on `CLOUD-REPORT.md` (the finding ids a report names: the first pass's report then, this one at the tip). Every other part passed (names, ruff, refs, release, pronouns, machine, times, reads, starts). Nothing of the fix is in it.
- `moxi-dev check --only lint packages/sessions`: exit 0.

## The cloud session

- **The notes copy**: beside the moxi checkout, 832M, 39,529
  files. I can't tell from here how long its clone took. Read:
  `notes/designs/sessions-archived/cloud-prompt-sar-b3-f2-fix.md`, `cloud-brief-sar-b3-f2-fix.md`
  (whole), `render-b3.md` (whole), and from `b3-build.md` the second builder's slice 3
  section and the whole `Fix pass (sar-b3-f1)` section with its cloud session and hand-in.
  Not read: `design.md`, the judge's look notes `render-b3-look-*.md`, and
  `designs/ui-page-phone/lead-notes.md` (it is there; L48 names it, and L48 is not this
  pass's work). Files I was sent to that weren't there: `render-4.log` (named by
  render-b3.md; not needed). The lead's comms messages and helper scripts the brief names
  are on the lead's computer; I went on from the brief's text.
- **What this session couldn't do** that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): none run, and
    there was no switch to record;
  - mini-2, mac-1, mini-1, mac1-vm, `vm-suite.sh`, `vm-static.sh` and `moxi remote run`:
    the suite and the static check ran here instead; Windows and macOS are owed;
  - Firefox, WebKit, the font run, the picture set and the look at it (owed);
  - the commit step's `moxi repo rules` and its Commit-Check trailer: the commits follow
    the repo's style, with `[skip ci]` as the last line instead;
  - skills (commit, module-shaping): CONTRIBUTING.md and `moxi-dev check --only names`
    stood in.
- **Installed or worked around**: uv's native TLS in /etc/uv/uv.toml, the test user, uv
  and the CA bundle copied, tini from apt, `uv sync` and `npm ci`, and Chromium 1243 with
  its headless shell linked as 1248 for Playwright. All of that took about 3 minutes. A
  foreground command past 2 minutes was moved to the background, so long runs went into
  detached logs.
- **Times (UTC, 2026-12-31)**: first command 11:47:11; first push 12:07; last push
  at about 12:50 (this report). Test and check runs took about 45 minutes of the wall time (the browser
  suite 26, the repeats and page file 5, the plain suite 2, the older file 4, the static
  check and lint 6, the rest the red runs, names, Node and builds).
- **Tokens** (this session's transcript, summed once per message id, taken at 12:50:03 UTC):
  input 181, cache read 12,125,335, cache creation 143,060, output 39,997, over 95 requests.

## Hand-in

state: done
left: none
owed:
- Windows and macOS, from packages/sessions: `uv run --locked python -m pytest tests/test_contract.py -n 2 -q`; and from packages/sessions/web: `node --test test/*.test.mjs`
- the changed browser files in Firefox and WebKit, and with the font run (DejaVu Sans): `uv run --locked python -m pytest packages/sessions/tests/test_browser_older.py packages/sessions/tests/test_browser_page.py -m browser --ui-browser firefox`, and the same with `--ui-browser webkit`
- the render set at the new tip and the judge's look at it, which settles L46 to L52 (the older group's pages at 390 px for L47; `claude/0190d000-0000-7000-8000-00000000a001#older-away`, now drawn without its Subagents box, for L46): `moxi rounds render moxi/sessions-archived B3`
- the queue's check of this branch, and the lead's claim and finish

The fix is two commits on `claude/cloud-build-sar-b3-build-2-sar-b3-f1-sar-b3-f2`, on top of
`de6173673`: `10dea727f` (L46, L47, the built files, README, CHANGELOG, the new tests) and
`8889291ea` (the page test brought in line). This report is the commit after them, and
nothing is left uncommitted. One decision is open for the lead: the status line of a session
found in no folder still shows the server's own sentence (L46, "Seen and not changed").
