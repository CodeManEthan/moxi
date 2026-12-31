## Fix pass (upc-b8-f2)

The second fix pass of B8, made in a cloud session on
`claude/cloud-build-upc-b8-f1-upc-b8-f2`, from the first fix pass's tip
`0d7f7b5ffb85e425d0ca365243e0c05c10205e9c` (the same files as `f0a1980cd1` on the lead's
computer). One fix commit, then this report. One package changes: connector.

- Fix commit: `addc3d1dabab` connector: pressing another act ends what the last one ended in
- New tip: this report's commit, `cloud report [skip ci]`, right after `addc3d1dabab`.

**Merge**: none. The lead note says no merge of main, and the cloud prompt says never to
fetch or merge it. `moxi rounds merge-target` was not run (there is no round store here).

### L4 (minor): a settled Revoke or Check again outcome stays when a different act is pressed — fixed

- **The cause**, as the check report has it: `Runner` keeps one press per act, `clear`
  (the page's `#dismiss`) drops only the act it is given, and `press` touched no other
  act, so a settled outcome stayed until its `Close` or the next press of the same act.
  The first pass did this on purpose (its decision 2); the lead's note rules that reading
  out.
- **What changed**:
  - `web/src/acts.ts`, `Runner.press`: once a press passes the busy check and is about to
    be sent, every other act's press that is no longer `sending` or `running` is
    forgotten, in the same step that stores the new press and calls `changed()`, so the
    old words go in the same draw that shows the new press running. A press of another
    act that still runs stays, with its report. A press refused before it starts (a
    second press of an act under way, or after `close`: `press` gives null) clears
    nothing. A question answered with no (`Keep it`, `Leave it on`) and opening a confirm
    call no `press`, so they clear nothing. A read by itself clears nothing, as before.
    A press that ends `refused` (a 422) or `maybe` counts as settled and goes too.
  - **Shut off's report**: the design's words on it (6.5) are that after the press the
    confirm becomes the report, a line per step as it ends; they say nothing about it
    staying past another act, and the first build's note that it "stands whatever the
    Door reads after" is about reads, not presses. So it follows the same rule once it
    has ended; while it runs it stays.
  - Revoke on one row then Revoke on another: a settled Revoke was already replaced by
    the next Revoke (one press per act), so that part held before; what changes is that
    the second Revoke now also takes away the other acts' settled outcomes.
  - `web/src/page.ts`: its head comment now says an outcome stays until it is closed or
    something else is pressed. No drawing code changed.
  - The built page (`src/moxi_connector/web/page.js`, `build-stamp.txt`) made by
    `npm run build`; `npm run check`: 14 packages, types and built files match; only the
    connector's two built files changed.
- **Tests** (Node, `web/test/acts.test.mjs`), each red without the fix unless said:
  - `a press of another act ends what Revoke ended in: Revoke, then Check again` — red.
  - `a press of another act ends what Check again ended in: Check again, then Shut off` —
    red.
  - `Revoke on another row ends what the first Revoke and the other acts ended in` — red
    (by its Check again part: Revoke on the first row must take Check again's outcome
    away; the second row's Revoke replacing the first held already).
  - `a refused press, a 422, is settled: the next press of another act ends it` — red.
  - `a press that still runs stays when another act is pressed; one refused before it
    starts clears nothing` — green without the fix too: it guards the two exceptions.
- **Test** (browser, `tests/test_browser_page.py`):
  `test_a_revoke_outcome_goes_when_check_again_is_pressed_and_not_on_a_no` (both installs):
  `laptop` is revoked at the terminal after the page read it, Revoke is pressed, and
  `It was already revoked.` shows in Signed in; another row's Revoke question answered
  `Keep it` leaves the words; then the Door is opened, Check again is pressed, the test
  waits for the Revoke outcome to be gone and for `The check passed.` on the Checked line.
  Red without the fix: with the base's built page put back (the fixed one restored after),
  both cases failed at the wait for the Revoke outcome to be gone (count 1, not 0).
- The first pass's tests are unchanged and green: a re-read still clears nothing.
- No Citations rows moved. No switch, no restriction or lost capability, no deploy step.

### Runs, all here (Linux cloud sandbox, x86_64, 4 cores, Python 3.12, Chromium 1243 served as the 1248 Playwright asks for)

- Node (`npm test` in `packages/connector/web`): 101 passed (96 + 5).
- connector pytest, plain: 1433 passed (-n 2, 45 s), the same count as the last pass.
- `tests/test_contract.py`: 7 passed.
- connector browser and render, Chromium, whole: 65 passed (-n 2, 170 s): 63 before, + 2.
- Five repeats of the new browser test, -n 2: 2 passed each time (14.3, 14.2, 13.8, 13.7,
  12.9 s).
- `moxi-dev check --only names packages/connector`: exit 0; `ruff check` on the test file:
  pass.
- `moxi-dev check --only lint`: exit 0 (every package's import rules, deptry, sync).
- `moxi-dev check --static`: exit 1, one part failing, `tags`, only at `CLOUD-REPORT.md`
  (the last pass's report, lines naming its finding id). It was red at the base the same
  way. This report names its finding's id too, as the re-check needs it, so `tags` will
  flag this file's lines the same way; no code, test or commit message holds a tag. Every
  other part passed (refs, names, ruff, release, pronouns, machine, times, reads, starts).

### Decisions

1. **A press that ends refused or maybe is settled** — light. It is no longer running, so
   another act's press takes it away like any other outcome.
2. **The clearing is in the runner, not the page** — light: the runner already holds each
   act's press, so the rule holds wherever an outcome is drawn, here or apart, and the
   Node tests reach it.
3. **Shut off's report follows the rule once ended** — light: the design gives it no
   longer life (6.5).

### Without the commit skill

CONTRIBUTING.md read for the naming rules; the commit follows the repo's log: a
`connector:` subject, a plain body, no trailers, `[skip ci]` last. `moxi repo rules` was
not run (not here), so there is no Commit-Check line.

## The cloud session

- **The notes copy**: `/home/user/moxi-notes`, beside the checkout, 810M and 38,892 files;
  it was in place before my first command, so its clone time can't be told. Read:
  `notes/designs/ui-page-connector/cloud-prompt-upc-b8-f2-fix.md` (whole),
  `cloud-brief-upc-b8-f2-fix.md` (whole), `recheck-b8-upc-b8-f1.md` (whole), `b8-build.md`
  (the parts on Shut off's report, the first fix pass and its decisions), `design.md`
  (sections 5 and 6.5, and a search for Close and the report's lifetime). Files named but
  not in the copy: none needed. The brief's helper scripts (vm-suite.sh, vm-static.sh,
  mini2-turn.sh) and its gate file are on the lead's computer only, as the prompt said.
- **Not done here that a builder on the lead's computer does**:
  - the rounds commands (claim, next, check, merge-target, finish, switch);
  - runs on mini-2, mac-1, mini-1 and mac1-vm;
  - the commit step's `moxi repo rules` and its Commit-Check trailer;
  - the skills the brief names (commit, module-shaping): CONTRIBUTING.md was read instead.
- **Installed or worked around**: uv's native-tls in `/etc/uv/uv.toml`, a `checker` user,
  uv and the CA bundle copied, tini from apt (about 1 min together); `uv sync` (about
  1 min); `npm ci` at the root for the build (under 1 min); Chromium 1243 linked as the
  1248 Playwright asks for (seconds).
- **Times (UTC)**: first command 06:16:35; fix pushed 06:24:11; last push: this report's,
  just after 06:40. Test and check runs: about 17 of the 24 minutes (browser 7, static 9).
- **Tokens** (taken 06:39:51 UTC, from this session's transcript, once per message id):
  input 73, cache read 3,634,523, cache creation 96,705, output 16,095; 39 requests.

## Hand-in

state: done
left: none
owed: Firefox and WebKit runs of the connector browser tests, on the lead's computer: `uv run --locked python -m pytest packages/connector/tests/test_browser_page.py -m browser -n 2` with each of `--browser firefox` and `--browser webkit`
owed: the render set of the connector page, and a look at the pictures its render test writes (`packages/connector/tests/test_browser_render.py -m browser`)
owed: Windows run on mini-2: `mini2-turn.sh moxi remote run mini-2 uv run --locked python -m pytest packages/connector/tests/test_browser_page.py -m browser -k "check_again_is_pressed or revoke or check_again"`
owed: macOS run on mac-1: `moxi remote run mac-1 uv run --locked python -m pytest packages/connector/tests/test_browser_page.py -m browser -k "check_again_is_pressed or revoke or check_again"`
owed: `moxi rounds check moxi/ui-page-connector B8 --wait` by the lead or the queue, and finish after it

The fix is in the runner: a press that is sent takes away what the other acts ended in,
unless one still runs. One commit, `addc3d1dabab`, pushed; this report follows it.
