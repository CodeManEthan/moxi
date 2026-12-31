## Fix pass (upc-b8-f1)

The fix pass of B8, made in a cloud session on `claude/cloud-build-upc-b8-f1`, from the first
builder's tip `58a31c2b5490c10d9949cae399f0bbf22fc6f4d6` (the same files as `bc702698f5` on
the lead's computer). One fix commit, then this report. One package changes: connector.

- Fix commit: `baabebbe7691` connector: an act's outcome stays once its row or line is gone
- New tip: this report's commit, `cloud report [skip ci]`, right after `baabebbe7691`.

**Merge**: none. The brief's lead note says no merge of main, and the cloud prompt says
never to fetch or merge it. `moxi rounds merge-target` was not run (no round store here).

### L1 (minor): Revoke's `already` and `unknown` outcomes leave with their row — fixed

- **The cause**, as the check report has it: `#liveRow` drew Revoke's outcome under the row
  of its grant, and the re-read that the press's end starts drops a grant that is already
  revoked or no longer kept, so `It was already revoked.` and `That sign-in is no longer
  kept.` went with the row.
- **What changed**:
  - `web/src/acts.ts`: `outcomePlace(press, outcome, drawn)`, where a press's outcome is
    drawn: `here`, under its row or line while the page draws that; `apart`, in a place of
    its group, otherwise; null when there is nothing to say (a revoke that took, whose row
    leaves, still says nothing).
  - `web/src/page.ts`: Revoke's outcome goes under its row while that row is among the live
    rows drawn, and otherwise at the foot of the Signed in group, headed by the sign-in's
    name (kept by the page at the press: `data-line="about"`). If Signed in isn't shown at
    all (a Door that is off with no sign-in left), it goes under the Door's row instead. It
    stays until its `Close`; a new Revoke press replaces it, as before. The rule of the
    lead's note, "stays readable until the person closes it or presses something else", is
    held by keeping it until `Close` or the next press of the same act: no other press
    clears it (that would change the other acts' behaviour, which the slice doesn't ask).
  - **Check again**, as the lead's note asked me to look: its outcome could be lost the same
    way. It is drawn on the opened Door's Checked line, and a re-read that takes that line
    away (the Door read failing or answering `error`, or the page server found reading
    another home, which also closes the Door as no longer openable) took the words with it;
    a refusal starts no re-read, so the 30 s read or the tab being shown again did it. A
    Door that is turned off keeps its Checked line (tried: the line stays), so that case
    was not a loss. The fix is the same: on the Checked line while it is drawn, else under
    the Door's row, until `Close`.
  - The built page (`src/moxi_connector/web/page.js`, `build-stamp.txt`) made by
    `npm run build`; `npm run check`: 14 packages, types and built files match.
- **Tests** (each fails without the fix):
  - Node, `web/test/acts.test.mjs`: `an outcome is drawn under its row while the row is
    drawn, else apart, so it outlives the row` — `already` and `unknown` go apart once the
    row isn't drawn, a revoke that took says nothing either way, a failure, a refusal and a
    `maybe` go apart, a running one stays here, and Check again's refusal goes apart once
    its line is gone. (Without the fix `outcomePlace` doesn't exist.)
  - Browser, `tests/test_browser_page.py`:
    `test_revoke_of_one_gone_at_the_terminal_meanwhile_says_so_after_its_row_left[already|unknown]`
    replaces `test_revoke_of_one_revoked_at_the_terminal_meanwhile_says_so`: the grant is
    revoked, or taken out of the grants file, at the terminal after the page read it; after
    the press the row leaves, and the test waits for `It was already revoked.` or `That
    sign-in is no longer kept.` in Signed in under the name `laptop`, checks the status said
    `already` or `unknown`, makes one more read (the tab shown again) and finds the words
    still there, then `Close` takes them away.
    `test_check_again_refused_stays_after_a_read_takes_its_line_away`: Check again pressed
    while the page server reads another home is refused with the verb; the next read draws
    the Door as elsewhere with no Checked line, and the refusal and `moxi connector check`
    stay under the Door until `Close`.
  - Red without the fix: with the built page of the base put back (and the fixed one
    restored after), all six browser cases failed (both installs; `already`, `unknown` and
    the check case), each at the words after the row or line left.
- No Citations rows moved. No switch, no restriction or lost capability, no deploy step.

### Runs, all here (Linux cloud sandbox, x86_64, 4 cores, Python 3.12, Chromium 1243 served as the 1248 Playwright asks for)

- Node (`npm test` in `packages/connector/web`): 96 passed (95 + 1).
- connector pytest, plain: 1433 passed (-n 2, 44 s), the same count as the first builder's.
- `tests/test_contract.py`: 7 passed.
- connector browser and render, Chromium, whole: 63 passed (-n 2, 163 s): 59 before, the
  old revoke test's 2 cases out, 4 + 2 new in.
- Five repeats of the new browser tests, -n 2: 6 passed each time (24.3, 24.4, 24.4, 25.3,
  25.8 s).
- `moxi-dev check --only names packages/connector`: exit 0; `--only ruff packages/connector`
  exit 0; `ruff check` on the test file: pass. (`ruff format --check` would reformat the
  test file, and also the base's copy of it: the repo doesn't use ruff format.)
- `moxi-dev check --static`: exit 1, with one fail, `machine`, at `CLOUD-REPORT.md:279`, the
  first builder's report, which names this sandbox's home folder. It was red at the base
  the same way; this report replaces that file and names no home folder. Every other part
  passed (tags, refs, names, ruff, release, pronouns, times, reads, starts).
- `uv run --locked moxi-dev check --only lint`: exit 0 (every package's import rules and
  deptry).

### Decisions

1. **The name above an outcome drawn apart** — light. Once the row is gone the words alone
   don't say which sign-in; the page shows the sign-in's name above them, as the row named
   it. The design gives no words for this.
2. **Only `Close` or the next press of the same act takes an outcome away** — light. The
   lead's rule allows a press of something else to clear it too; keeping it longer loses
   nothing, and clearing on other presses would change Shut off's report and the other acts.
3. **Revoke's outcome goes under the Door when Signed in isn't shown** — light: the one case
   where Signed in has no place for it.

## The cloud session

- **The notes copy**: `/home/user/moxi-notes`, beside the checkout, 807M and 38,818 files;
  it was in place before my first command, so its clone time can't be told. Read:
  `notes/designs/ui-page-connector/cloud-prompt-upc-b8-f1-fix.md` (whole),
  `cloud-brief-upc-b8-f1-fix.md` (whole), `verify-b8-upc-b8-vb1.md` (whole), `b8-build.md`
  (whole). Named and not there: the check report's probes (the lead note says "with its
  probes"; the report itself says it ran none, so there were none to read); the comms
  messages and logs the brief cites; the commit and module-shaping skills. I went on
  without each.
- **What this session could not do** that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
    no switch was added;
  - `moxi repo rules` and its Commit-Check trailer: commits end with `[skip ci]` and carry no
    trailer, as the cloud prompt says;
  - mini-2, mac-1, mini-1 and mac1-vm: every Windows and macOS run is owed below;
  - Firefox, WebKit, the render set and a look at its pictures: owed below;
  - the commit skill: CONTRIBUTING.md and the branch's own log gave the message's style
    (`connector: ...`, a plain body); the module-shaping skill wasn't needed (no module's
    shape changed).
- **Installed or worked around**, each with its time: uv trusting the system certificates
  and a non-root test user (under 1 min); tini from apt (under 1 min); `uv sync --locked
  --all-packages` and `npm ci` in the background (about 1 min); Chromium 1243 linked as the
  1248 Playwright asks for (1 min). Every moxi command outside pytest ran with HOME,
  MOXI_HOME, the XDG folders and MOXI_ANCHOR_HOME in the scratch folder.
- **Times (UTC)**, 2026-12-31: first command 05:21:43; the fix pushed 05:33:56; last push:
  this report's commit, about 05:49. Of the about 28 minutes, about 18 were test and check
  runs (the focused browser runs and the red-at-base run, about 4; npm check and names, 2;
  the plain suite, contract, browser suite and five repeats, about 6; static and lint, about
  6.5).
- **Tokens** (this session's transcript, summed once per message id, taken 05:47:38 UTC):
  input 100; cache read 6,063,118; cache creation 118,476; output 26,669; 53 requests.

## Hand-in

state: done
left: none
owed: Windows runs of the changed connector test files (`uv run --locked python -m pytest -n 2 packages/connector/tests`; `npm test` in `packages\connector\web`)
owed: macOS runs of the same (`uv run --locked python -m pytest -n 2 packages/connector/tests`; `cd packages/connector/web && npm test`)
owed: Firefox and WebKit runs of the changed browser file (`uv run --locked python -m pytest -m browser packages/connector/tests/test_browser_page.py --ui-browser firefox`, and `--ui-browser webkit`)
owed: the render set (`uv run --locked python -m pytest -m render packages/connector/tests/test_browser_render.py --ui-shots <DIR>`) and a look at a Revoke outcome drawn apart
owed: the page opened on mini-2 and mac-1, as b8-build.md's Owed has it
owed: the queue's check (`moxi rounds check moxi/ui-page-connector B8 --wait`)

L1 is fixed in `baabebbe7691`, with Check again's outcome, which could be lost the same
way, fixed with it. Nothing is left in the tree uncommitted, and nothing of this session
is left running. The commission says the builder finishes; this hands in all the same, and
the lead queues the finish.
