## Fix pass (upp-b3-f1)

The pass starts at `404d38fdcf`, which holds the same files as the tip the brief names
(`7aa4af2851`). It has one code commit, `e11a73689`, "ui: draw the phone's offline page's
last answer as a facts row". One package changes: ui. Every run below was on the cloud
sandbox: Linux, 4 cores, Chromium (revision 1243, linked as the one Playwright asks for),
Python 3.12 and Node 22. Tests ran as an unprivileged user under `tini` and `timeout`, at
`-n 2`, one run at a time.

**The merge.** None. The brief says no merge of main, and this session fetched no main.

### The findings

- **L31, fixed.** When Moxi last answered is now a facts row, as the drawing has it
  (`drawing-gate-pages` notes, row 23, and its `.facts` rules). The row has the dim key
  `Moxi last answered` on the left and the day and time on the right, for example `today
  18:52` or `yesterday 08:29`. It has a rule above and below, a 12 px by 2 px pad and 14 px
  type, and sits between the reason and `Try again`. With no last answer, the row and its
  rules are left out whole.
  - The model now has `offlineLines(reach, host)`, which returns the reason only. It also
    has `lastAnswered(last, times)`, which returns the value or null, and `LAST_ANSWERED`,
    the key.
  - `bandText` still gives the band its one line: the reason and `Moxi last answered
    <value>.`, the same text as before.
  - The rules use the theme's `border` colour, the theme's colour for the drawing's
    `--line`. The sheet's `Colour` names gain `border`.
- **L32, fixed.** The retry line is in `.under`, 10 px under `Try again`. It used to be in
  `.after`, 22 px under.
- **L33, fixed.** The page ends with the dim line `Nothing from Moxi is kept on this phone,
  so its pages show again when it answers.` It sits in `.after`, 22 px under the retry
  line. The band does not show it.
- **L34, fixed.** The README's gate-page paragraph is rewrapped to about 90 characters. Its
  offline paragraph now describes the row, the line under the button and the last line.
  There is also a CHANGELOG line.

### Tests

Each change has an assertion that fails without it, at 360 and 400 px, on the full install
and on the small one.

- `tests/test_browser_gate_pages.py`:
  - `test_the_offline_page_says_its_case_and_yesterday_for_a_last_answer_a_day_back`
    (away and down, at both widths). It reads the paragraphs `[heavy, plain, retry, last
    line]`, which covers L33.
  - `_facts_row` checks L31: the key and the value, the key at the row's left and the
    value at its right on one baseline, the key dim and the value not, a solid 1 px rule
    above and below, and the row between the reason and the button.
  - `_under_and_after` checks L32 and L33's place: 10 px from the button to the retry line,
    and 22 px from the retry line to the last line.
  - `test_the_offline_page_with_no_last_answer_leaves_its_row_out_and_try_again_loads_it_again`
    is renamed from `…leaves_its_line_out…` and now runs at both widths. It checks that
    there is no `.facts` and no element with a top rule, plus `_under_and_after` and the
    last line, before and after the reload.
- `tests/test_browser_gateway.py`:
  - `_expect_answered`, used by the stopped-shell, off-answer and no-answer test through
    the real worker, now reads the row's key and value.
  - The band test also checks that the band's one line holds no part of the last line.
- `tests/test_browser_settings.py`: the zone and clock test reads the row's value.
- `web/test/gateway.test.mjs`: `offlineLines` without the time, `LAST_ANSWERED`,
  `lastAnswered` for today, yesterday and null, no provider in the band, and the band's
  one line unchanged.
- The built files come from `npm run build`, which writes `build-stamp.txt` last. `npm run
  check` gives 13 packages, types and built files match.

Fail without the fix: with the web sources and built files put back to `404d38fdc` and the
new tests kept, the offline tests of the gate pages and gateway files gave 14 failed and 5
passed. The failures were all twelve gate-page offline cases and both stopped-shell cases.
The band test passes there too, as it should: the band's text doesn't change.

### Runs (cloud sandbox, Linux, Chromium)

- The new and changed offline tests: 12 passed, then 19 passed.
- `test_browser_gate_pages.py` and `test_browser_gateway.py`, whole: 104 passed, 2 skipped
  (the socket tests, as at base).
- The settings zone and clock test: 2 passed.
- Node tests (`npm test` in `packages/ui/web`): 630 passed.
- ui without browser tests: 2302 passed, 15 skipped (199 s). That run includes
  `tests/test_contract.py`.
- ui's browser tests, in parts:
  - borders, box, confirm, fetch_read, harness: 44 passed
  - home, home_facts, kinds, kit, meter: 107 passed
  - modules, panels, pins, place, popover: 162 passed
  - push, rail, reading, row: 63 passed
  - settings, settings_timed: 79 passed
  - shell, shots, squat, tabs, toggle: 67 passed, 7 skipped
  - testing, testing_first_load: 68 passed
  - gate_pages and gateway: as above
- Five repeats of the offline and band tests (`-k "offline or band"` over the gate pages
  and gateway files), which wait on a process and the network: 19 passed each time.
- `moxi-dev check --only names packages/ui`: exit 0. ruff on the touched test files:
  clean.
- `moxi-dev check --only lint packages/ui`: exit 0, with 2 contracts kept and no deptry
  issue.
- `moxi-dev check --static` at `e11a73689`: exit 1. Every failure is in the first
  builder's CLOUD-REPORT.md text, which this report replaces: tags (section signs and one
  phrase) and machine (a sandbox home path). The code passes names, ruff, release,
  pronouns, times, reads, refs and starts. The re-run on this report's text is described
  in the cloud-session section below.
- Red at base: none seen.

### Decisions as built, and where this pass changes them

- Decision 3 (the last answer as a dim sentence) is replaced by the facts row (L31). The
  band keeps the sentence form, as the lead's note asks.
- Decision 4 (`offlineLines` holding all the page's lines, and the band joining them)
  changes: `offlineLines` holds the reason only, and `bandText` adds the fact as a
  sentence. The page and the band still read the same model, so they can't drift apart.
- Decision 2 (the retry line in the drawing's words) stands, now at the drawing's place.
- The others stand: 1 (`Try again` in the accent, M16), 5 to 9.
- New, minor: the rules use the theme's `border` token, the theme's name for the drawing's
  `--line`.
- New, minor: the value keeps `tabular-nums` and sits at the right with a 16 px gap, so a
  long 12-hour value at 360 px stays on the key's line.

No switch, no deploy step, and no question for the operator. Citations moved: none.

New tip: `e11a73689`, before this report's commit.

## The cloud session

- **The notes copy.** It was at `moxi-notes`, beside the moxi checkout: 759M and 36,602
  files. I can't tell how long its clone took, because it was already there at my first
  command.
- **Files of it I read:**
  - `notes/designs/ui-page-phone/cloud-prompt-upp-b3-f1-fix.md` and
    `cloud-brief-upp-b3-f1-fix.md`, whole.
  - `verify-b3-upp-b3-vb1.md`, whole.
  - `design.md`'s section 4.3 and section 7.
  - `drawing-gate-pages/notes.md`, whole.
  - The sheet in `drawing-gate-pages/final-revoked.html`, for the drawing's `.facts`,
    `.under` and `.after` rules.
- **Files I was sent to that were not there:**
  - The pictures `final-offline-away` and `final-offline-down`, and their dark twins. The
    report's measures and the drawing's sheet stood in for them.
  - `b3-build.md` in the copy has the lead's text of the first build. Its cloud text is
    the `CLOUD-REPORT.md` of the start, which I read.
  - None of the lead's logs or comms messages are here. I could go on without each of
    them.
- **What this session could not do that a builder on the lead's computer does:**
  - the rounds commands (merge-target, check, finish, switch);
  - the mini-2, mac-1, mini-1 and mac1-vm runs, and `vm-suite.sh` and `vm-static.sh`;
  - Firefox and WebKit runs, the render set, and a look at the pictures;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: the commit has no
    trailers and ends with `[skip ci]`;
  - the module-shaping skill. Without it, I read CONTRIBUTING.md's rules as the brief
    relays them. The pass adds no Python surface. It adds two exports to a web model
    module and changes `offlineLines`, whose only callers are the page and `bandText`.
- **What I installed or worked around:**
  - uv's native-TLS setting, an unprivileged test user, uv and the CA bundle copied, and
    tini from apt: about 1 minute.
  - `npm ci` and the first `uv` sync: about 1 minute.
  - Chromium 1243 linked under the names Playwright asks for: under a minute.
  - Foreground commands end at about 2 minutes here, so the longer runs went detached with
    a log. That cost only the waiting.
- **Times (UTC):** the first command was at 09:02:56. The code push was at 09:13:34, and
  this report's push follows at about 09:50. Test and check runs took about 37 of the
  roughly 47 minutes.
- **Static check on this report's text:** I re-ran `moxi-dev check --static` with this
  report in the tree. Machine now passes. Tags fails only on the finding ids in this
  report (`L31` to `L34`). The brief asks for those ids, and the re-check reads them. No
  code, test or doc file has a tag. Every other check passes.
- **My token count,** taken at 09:42:47 UTC from this session's transcript under
  `~/.claude/projects`, counting each message id once:

  | count | value |
  |---|---|
  | input_tokens | 111 |
  | cache_read_input_tokens | 6,234,441 |
  | cache_creation_input_tokens | 107,331 |
  | output_tokens | 24,109 |
  | requests | 59 |

## Hand-in

state: done
left: none
owed: Windows run (mini-2): `uv run --locked python -m pytest packages/ui -n 2`, then `uv run --locked python -m pytest packages/ui/tests/test_browser_gate_pages.py packages/ui/tests/test_browser_gateway.py packages/ui/tests/test_browser_settings.py -m browser -n 2`
owed: macOS run (mac-1): the same two commands
owed: Firefox: `uv run --locked python -m pytest packages/ui/tests/test_browser_gate_pages.py packages/ui/tests/test_browser_gateway.py packages/ui/tests/test_browser_settings.py -m browser --ui-browser firefox -n 2`
owed: WebKit: the same with `--ui-browser webkit`
owed: the render set at the tip, and a look at the offline page beside `final-offline-away` and `final-offline-down`, in both themes, at 360 and 400 px
owed: the scoped check, `moxi rounds check moxi/ui-page-phone B3 --wait`, queued by the lead

The fix is committed and pushed as `e11a73689`. Nothing is left uncommitted. The changed
test files, for the owed runs, are:
- `tests/test_browser_gate_pages.py`
- `tests/test_browser_gateway.py`
- `tests/test_browser_settings.py`
- `web/test/gateway.test.mjs`

The brief has the builder finish, but a builder here hands in, and the lead queues the
finish.
