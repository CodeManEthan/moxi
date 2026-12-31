<!-- claude/cloud-build-sar-b3-build-2-sar-b3-f1 -->

## Fix pass (sar-b3-f1)

From a cloud session. Branch `claude/cloud-build-sar-b3-build-2-sar-b3-f1`, cut at
`30a68571f7e34726c80f7b93a5788149ed3cccbf` (the second builder's tip; the same files as
`fc3c17f66e` on the lead's computer). Fix commit `c1923a2269daecf3d1412293cacd284d85044eec`.
This section is this pass's part alone, to go behind the builders' sections of b3-build.md.

**Merge:** none. The brief says no merge of main; none was fetched or merged, and
`moxi rounds merge-target` was not run (no round store here).

- **L41 (major), fixed.** The page draws an older session (no `Resume` box, no command, no
  turns' message box) only by what is known: `SessionView.takenOlder`, which also counted a
  refused ask with the key, is gone, and `thread-page.ts` render goes by `isOlder` alone (the
  ask with the key answered 200). A session just started, whose transcript isn't written,
  keeps all three from its first drawing on, also while the keyed refusal (a folder that
  isn't answering) stands in the status line. The asks are unchanged: two at the opening,
  then one plain ask at each read, none on the timer with the key. I took the checker's
  first option, not the second (launcher or turns showing it running): the lead's word is
  that the drawing goes by what is known, and launcher's or turns' answer comes at its own
  time, so a drawing by them would blink on a session just launched. `OlderAsk.refused`
  stays (tested, and it still says what the status line stands for).
  - Test: `test_browser_older.py::test_a_session_with_no_transcript_yet_keeps_its_resume_link_and_message_box`
    `[answering]` (a folder kept for older sessions answers, the session is in none) and
    `[away]` (the keyed reads refused with `<folder> isn't answering, so Moxi couldn't look
    there.`): the window reads counted (plain, keyed; one plain at the tab shown again; none
    keyed after), the `Resume` box and `moxi-sessions-chat` drawn after both refusals and
    after each read, no kept line, then the transcript written and `Refresh` reading it as
    always. Red at the base (both cases), green at the fix.
  - The command (`data-line="resume"`) is drawn from the session's facts, `/api/session`,
    which is refused for such a session too (the list holds no session without a
    transcript), and here stayed refused after the transcript was written until the list's
    own walk took it in; so the test checks the box and the message box, not the command.
    The command's condition is the same `!older` as the box's, so it follows the same fix.
  - Changed test: `test_the_page_says_so_when_where_it_is_kept_is_not_answering` (1280 and
    720, render). Its session IS in the folder, but the page can't know it from a refusal:
    it now checks that the server's sentence stands, no kept line is drawn, and the box is
    drawn as launcher says. Before, it checked no `Resume`, which is the drawing L41 forbids.
    **Decision (minor, forecloses nothing):** a session of an archive folder that isn't
    answering is drawn as any other while that lasts, `Resume` box from launcher included.
    The server's refusal does tell the two cases apart in its words (`The session is kept
    there; try again when it is back.` for one it knows is kept there, `so Moxi couldn't
    look there.` otherwise); a later build could give that refusal a key of its own and draw
    by it. I did not: it changes a route's answer, and the page reading words is no way.
  - README: one sentence under `Older sessions.` that only a session found there is drawn
    without them, and one found nowhere keeps its `Resume` and message box.
- **L42 (minor), fixed.** `OlderReader.hasAnswered(query)` (older.ts) is true once an ask for
  that query has had its answer, whether a newer ask for the same query runs or not (and on
  a 404, for every query). `list-view.ts` waits on it for both empty states instead of
  `answers()`, which needs no ask running. The restore still waits on `answers()`, since it
  needs the newest answer. So `No sessions yet.` and `No sessions match.` stay through each
  30 s read, and a held route after the first answer changes nothing on the page; a new
  query (a find typed) still waits for its first answer.
  - Tests, Node (`web/test/older.test.mjs`): `once a query has its answer, a later ask for it
    is not waited for; a new query's first answer is`; `somebody with no folder for older
    sessions: once answered, a held ask changes nothing` (empty `folders`, and a 404).
  - Tests, browser: `test_the_empty_state_stays_while_a_later_ask_of_the_group_is_held`
    `[none]` (no folder set up), `[no-route]` (a 404), `[empty]` (a folder with nothing);
    `test_no_sessions_match_stays_while_a_later_ask_of_the_group_is_held[empty]` (a find).
    Each answers the group's first ask of a query and holds every later one, makes a read
    of the list (the tab shown again) and checks the empty state stays. Red at the base
    (all four), green at the fix.
- **L43 (minor), test added, and it was red, so the code is mended.**
  `test_a_later_read_keeps_sixty_rows_of_the_group_and_its_opened_row[deep]`: the group
  opened to 60 rows by the address (`?more=archived:2`), its row of the older session opened
  in place and read, then a 30 s read (the tab shown again). All 60 rows stay, the row stays
  open with its kept line and its reply, the address stays `?more=archived:2`, and the row's
  session is read again with the key. At the base the last part failed: an opened row of the
  group was read once and never again (`#readOpenedOlder` skipped any row with a read). Now
  a newer answer of the group (`OlderReader.taken`, new) reads an opened row of it again by
  the rule a newer list uses for a row of its own (`readAgain`: the row shows a later change,
  or the last read gave no answer); the test's later answer shows the row changed, as a walk
  finding the copy changed would. **Decision (minor):** an opened older row that the group's
  newer answer shows unchanged is not read again, the same as a live row; "read again" is
  read as the list's rule, not as a read at every 30 s.
- **Built files:** `npm run build` in the repo root (it builds `packages/sessions/web`), then
  `npm run check`: `14 package(s), types and built files match`, at the fix. I also checked
  the base for the checker: at `30a68571f` a fresh `npm run build` gave byte-identical
  `page.js`, `window.js` and `build-stamp.txt` (no diff), and `npm run check` passed. **The
  built files match their sources at the base and at the fix.**
- **Citations moved:** none.
- **L44, L45:** no-action, left as they are.

### Runs (all on this cloud machine, Linux, 4 cores, at the fix unless said)

- Node, `node --test test/*.test.mjs` in `packages/sessions/web`: 464 passed (462 at the base).
- Python, the whole sessions suite from the root, `-n 2` (test_contract.py in it):
  3354 passed, 13 skipped (78.8 s); the same counts as at the base.
- Browser, the changed and new tests (9), Chromium, `-n 2`: 9 passed (37 s); at the base's
  sources and built files with these tests: 9 failed.
- Browser, sessions' whole browser suite in Chromium at the fix, three parts at `-n 2`
  (31 files, split by the files' order): 148 passed (11 files, 6 min 7 s); 245 passed,
  2 skipped (10 files, 10 min 14 s); 143 passed, 22 skipped (10 files, 6 min 3 s). In all
  536 passed, 24 skipped, none failed (529 and 24 at the base, with 7 new tests here). A first
  try of part 1 was cut off by a restart of the container, and was run again whole.
- The new and changed browser tests (they wait on page reads), five times under `-n 2`:
  9 passed each time (37 to 38 s).
- `moxi-dev check --only names packages/sessions`: exit 0 (after one MX3 rename of a test
  parameter). `ruff check` on `test_browser_older.py`: pass.
- `moxi-dev check --static`, from the root: exit 1 (263.7 s), its one failure `machine fail`
  on the first builder's `CLOUD-REPORT.md` (two lines naming this machine's test user's
  home), which this report replaces; every other part passed (names, ruff, tags, refs,
  release, pronouns, times, reads, starts). Nothing of the fix is in it. With this report
  in its place, `moxi-dev check --only machine`: exit 0.
- `moxi-dev check --only lint packages/sessions`: exit 0.

No switch, and no deploy step.

## The cloud session

- **The notes copy**: beside the moxi checkout, 822M, 39,163 files; how long its clone took
  can't be told from here. Read: `notes/designs/sessions-archived/cloud-prompt-sar-b3-f1-fix.md`,
  `cloud-brief-sar-b3-f1-fix.md`, `verify-b3-sar-b3-vb1.md` (whole), `b3-build.md` (whole).
  Not read: `design.md`, `note-b3.md`, `lead-notes.md` (the findings and the lead's note
  were enough for this pass). Files I was sent to that weren't there: none. The checker's
  probes were named in the brief; the report holds none beyond its text.
- **What this session couldn't do** that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): none run; no
    switch to record;
  - mini-2, mac-1, mini-1, mac1-vm and `moxi remote run`: no Windows or macOS run (owed);
  - Firefox, WebKit, the font run, the picture set and the look at it (owed);
  - the commit step's `moxi repo rules` and its Commit-Check trailer: the commit has the
    repo's style with `[skip ci]` last instead;
  - skills (the commit skill; module-shaping from the checklist): CONTRIBUTING.md's naming
    rules and `moxi-dev check --only names` stood in; the one new surface is page-side
    (`OlderReader.hasAnswered`, `OlderReader.taken`), no route or setting.
- **Installed or worked around**: uv's native TLS in /etc/uv/uv.toml, the test user, uv and
  the CA bundle copied, tini from apt, `npm ci`, Chromium 1243 and its headless shell linked
  as 1248 for Playwright: about 4 minutes. Long runs went into detached logs, since a
  foreground command past 2 minutes was moved to the background. The container restarted
  once in the middle of the browser suite, which cost its first part again (about 4 minutes).
  A test page's `page.request` is refused by the page server (no key); the test reads
  through the page's own client instead, and in the end needed no such read.
- **Times (UTC, 2026-12-31)**: first command 09:17:47; first push 09:41; last push at about
  10:21. Test and check runs took about 45 minutes of the wall time (the browser suite 22.5,
  the static check 4.5, the fix's own browser runs, the red runs at the base and the
  repeats about 12, the rest Node, Python, names and the build).
- **Tokens** (this session's transcript, summed once per message id, taken at 10:19:12
  UTC): input 190, cache read 15,201,568, cache creation 167,622, output 45,464, over 101
  requests.

## Hand-in

state: done
left: none
owed:
- Windows and macOS, from packages/sessions/web: `node --test test/older.test.mjs test/views.test.mjs test/restore.test.mjs`; and from packages/sessions: `uv run --locked python -m pytest tests/test_contract.py -n 2 -q`
- the changed browser file in Firefox and WebKit, and with the font run (DejaVu Sans): `uv run --locked python -m pytest packages/sessions/tests/test_browser_older.py -m browser --ui-browser firefox` and the same with `--ui-browser webkit`
- the picture of render case `away` again (it now draws the `Resume` box) and the look at it, 1280 and 720 px, light and dark: from packages/sessions, `uv run --locked python -m pytest tests/test_browser_older.py -m render -k not_answering --ui-shots DIR`
- the whole static check again at the tip with this report (its machine part alone was run with it, exit 0): `uv run --locked moxi-dev check --static`
- the queue's check of this branch, and the lead's claim and finish

The fix is one commit, `c1923a2269daecf3d1412293cacd284d85044eec`, on
`claude/cloud-build-sar-b3-build-2-sar-b3-f1`, on top of `30a68571f`; this report is the
commit after it. Nothing is left uncommitted. Two minor decisions are above (a folder away
draws as launcher says; an unchanged opened older row is not read again).
