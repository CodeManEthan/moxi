# B1 build: four tests that go red by chance

Branch `claude/cloud-build-trc-b1`, from base 84833db5b80aefafe7ee90ec7de4b481bbd3523e.
Built in a cloud session on Linux (4 cores), Chromium 159 (Playwright's preinstalled
build, revision 1243, linked under the revision 1248 that the locked Playwright asks
for). Tests alone are changed: nothing under `packages/*/src` or `packages/*/web`. No
changelog line: no package's rule asks for one for a change in tests (the repo's
test-only commits carry none). No switch was added.

Every red below was brought about on purpose with a try put into the tree and taken out
again (`git diff` of each slice's commit holds none of it). "Busy" means three spinning
shell workers (`while :; do :; done`) on the 4 cores beside the run.

## S1: ui's two tests

Commit b17b6c0a0 (`ui: the phone band and sign-in tests wait for the state they read`),
in `packages/ui/tests/test_browser_phone_band.py` and
`packages/ui/tests/test_browser_gate_pages.py`.

### The phone band's refused stream

`test_on_the_phone_only_a_marked_refusal_of_the_key_stored_now_ends_the_session[marked, of a key replaced since-push]`

**Cause.** `client.ts` starts the push stream (`push.start()`) when `client.js` loads,
before the shell's script has imported the ui page's `page.js` and appended
`<moxi-ui-page>` (`placeElement` in `client.ts` appends the element only after the
import and `whenDefined`). With a key replaced since, the refusal swaps the key and the
stream opens again at once with the new key, so `window.moxiPushes >= 2` can hold before
the page is placed; the test then read `#moxi-panel > moxi-ui-page` at once and found
none. The scope's first guess is right.

**Shown on purpose.** A try held the answer of `/m/ui/page.js` until the stream's route
had answered twice. Before the change: `assert False` at
`assert page.evaluate("document.querySelector('#moxi-panel > moxi-ui-page') !== null")`,
for `[marked, of a key replaced since-push]` and for `[unmarked-push]` (the neighbour
that takes the same branch: the same line of code, so the same mend). After the change,
with the try holding `page.js` until the stream's first request reached the route:
green, 3 runs of the three push cases.

**Change.** Where the page stays (an unmarked refusal, or one of a key replaced since),
the route holds the stream's answers until `#moxi-panel > moxi-ui-page` is attached, then
answers the held ones with the same handler; the rest of the test is as it was. So the
order the test means is made: the page placed, then the refusal taken in (the second
open, `moxiPushes >= 2`), then the page read at once, which now proves it stayed. The
marked refusal of the key stored now (which goes to sign-in) holds nothing.

### The revoked phone's sign-in

`test_a_revoked_phones_sign_in_page_shows_the_removed_screen_with_no_tap[full-360]`

**Cause.** The revoke (`Access.revoke`, `end_owners` in `session.py`) ends the phone's
session and fires the session's watches, which end the page's open push stream; the
stream opened again is refused with the gateway's mark, so the shell runs
`location.replace(signInPath(freshN()))` (`shell.ts`), to `/signin?n=<16 hex>`. The test
went to `about:blank` right after the revoke's answer; when that refusal reached the old
page while the test was leaving it, the page's own move to `/signin?n=` came on top of
the test's next `page.goto("/signin")`. The scope's first guess is right.

**Shown on purpose.** A try routed the page's `/api/push` requests after the pairing,
held them across the revoke for 1.5 s, and answered them (to the real gateway) right
before `page.goto("about:blank")`. Before the change: red 3 times in 24 runs (1 of 4,
then 2 of 20), each `Page.goto: Navigation to "https://gw.moxi.test/signin" is interrupted
by another navigation to "https://gw.moxi.test/signin?n=<hex>"` (seen on `[full-360]`
and `[small-360]`). After the change, with the same try: green 16 of 16 seen.

**Does it always happen, so the wait can't hang?** Yes, on a page signed in through the
gateway: the shell's client opens the stream at every load, the revoke's ended session
fires its watch, and the reopened stream gets the marked 403, which on the phone always
ends the session (`endsSession`). With the try's held stream the move still came once the
held request was answered. The wait is `page.wait_for_url`, bounded by the context's
`WAIT_MS` as every other wait there.

**Change.** `_revoke(page, shell, device)` now waits until the page has gone to the sign-in
page by itself (`/signin?n=<hex>`, or `/signin` once the page has taken its `n` off with
`history.replaceState`) before it returns. `test_a_removed_passkey_shows_the_removed_screen_from_finishs_reason`
revokes the same way, through the same line, and then went to `/signin` with no wait:
the same mistake, mended by the same helper.

### Runs (Chromium, this cloud machine)

- `-k "only_a_marked_refusal and push"` of the band file (3 cases each run): 20 of 20
  green alone, 20 of 20 green busy.
- `-k "revoked_phones_sign_in or removed_passkey"` of the gate file (5 cases plus one
  Chromium-only case each run, `6 passed`): 20 of 20 green alone, 20 of 20 green busy.
- Both files whole at `-n 2`: 124 passed in 84 s.
- `moxi-dev check --only names|ruff|refs|pronouns|machine` over ui, usage and turns: no
  finding; `ruff check` of the touched test files: all passed.

### What the next slice must know

Nothing of S1 reaches usage or turns.

## S2: usage's places table

Commit 480cdb6ed (`usage: measure the places table once its last read is drawn`), in
`packages/usage/tests/test_browser_projects.py`.

`test_the_places_table_fits_its_box_and_keeps_a_long_name_whole[1440]`

**Cause.** The red of GitHub run 52644201892 (job 162913481321, read from its log) was
`AssertionError: {'text': '~/work/scratch', 'name': True, 'left': 0, 'right': 0, ...}` /
`assert (not True)` at the `clipped`/`cut` line: the `~/work/scratch` name cell measured
with a text box of 0 and its computed style empty (`overflowX` reads "" on a cell out of
the document, so `clipped` is true). That is a cell taken out of the table between
finding the cells and measuring them: Playwright's `evaluate_all` makes two steps, a
query that resolves the cells to handles and then the call of the function on them
(`_evalOnSelectorAll` in the driver's `coreBundle.js`).

The rows are drawn anew there because the tab reads its range twice. While the leading
window's opening is not known yet (`api/limits` not answered), This window reads the last
30 days (`rangeInForce`), and that table has three places, `~/work/scratch` last. Once
the window is known the tab reads `since=<opening>`, which has two places, and Lit's row
list drops the last row. The test's wait, the first row's cost `at least $6,130`, is met
by both answers, since its route gives every answer of the places the long name first.
A probe in Chromium showed the 30-day read first and then the window's, with 3 rows at the
cost wait and 2 later. So of the scope's two guesses it is the second: the rows were drawn
anew between two reads (the query and the measure), not a table not laid out.

**Shown on purpose.** A try held the first `api/limits` answer until the cost was shown
(so the first table is the 30 days', as when the limits come late), then answered it, and
split the measure into its two steps with a pause between: `element_handles()`, 1.5 s,
then the same function over those handles. Before the change: both widths red with the
same message as the CI's, `{'text': '~/work/scratch', 'name': True, 'left': 0, 'right': 0,
...}` / `assert (not True)`. After the change, with the same try: both green.

**Change.** `settled(page)` (ui's testing kit: no read that decides the page's layout is
out, the page root's `data-reading` mark gone) before the cells are found. The client
marks each `api` read until its answer is drawn, and the tab starts the window's read in
the drawing of the limits' answer, so once the mark is gone the table is its last drawing.
The measuring itself is unchanged.

**Neighbours.** The other `evaluate_all` reads of the same file read attributes or text
after a wait for the drawing they read (`max` of the sparks after their count, the charts
table's header after its text, the sparks' `values` after every chart has one); none
measures layout after a wait an earlier answer can meet, so none is changed.

### Runs (Chromium, this cloud machine)

- `-k places_table_fits` (both widths each run): 20 of 20 green alone, 20 of 20 green busy.
- The file whole at `-n 2`: 12 passed in 43 s.
- `moxi-dev check --only names|ruff|refs|pronouns|machine`: no finding; ruff: all passed.

### What the next slice must know

Nothing of S2 reaches turns.

## S3: turns' OpenCode fork

Commit d924e8d0a (`turns: the fork's mail waits until the ledger names the fork`), in
`packages/turns/tests/test_opencode_host_2.py`.

`test_a_fork_made_in_the_window_is_followed_and_takes_mail`

**The way of a delivery with `only_if_idle`, beside the follow.**

1. `Endpoint.deliver` (`endpoint.py`), under the endpoint's lock: the ledger alone
   decides (`_busy_refusal`), and the reading's version is kept, `d.version_seen`. The
   hand-off goes to the worker.
2. The host's `_submit_text` (`opencode.py`), on the worker: `endpoint.entering(d.id)`,
   under the endpoint's lock, compares the ledger now with `version_seen`
   (`_moved`): a moved ledger refuses `stale-turn`. Then the status read and the post.
3. The follow of a window's fork, on the host's event thread: `_new_session_locked` and
   `_follow_locked` run under the host's own lock, not the endpoint's, and set the host's
   `session_id`. Only after the host's lock is let go does `_ready_event("clear", ...)` call
   `endpoint.ready`, whose `_learn_session` moves the ledger to the fork (version + 1)
   and raises `Ready(clear)` in the same hold of the endpoint's lock.

So a delivery whose reading falls between steps 3a and 3b holds a reading of the old
session, and its `entering` after the move refuses it `stale-turn`. The test waited for
the host's `session_id`, which is set before the ledger moves, and delivered at once.

**Can a sender outside the tests meet it for the follow alone?** No. A sender sees the
session through the endpoint: its ledger, its `Ready(clear)`, the session id it answers.
A sender whose reading is older than the ledger's move holds a reading of the old
session, exactly as one that delivered a moment before the person forked, and the
ledger's contract refuses it on purpose (`ledger.py`: "a delivery that checked one
reading and lands at another knows the ledger moved under it"). The follow moves the
ledger once, and nothing it does afterwards moves it again: the listeners' context it may
post at `clear` goes in under a message id the host keeps as its own, which
`_delivered_locked` skips. A sender with a reading after the ledger named the fork is not
refused by the follow. Only the host's attribute, which no sender reads, runs ahead of
the ledger. So the product is not at fault, and the test waits until the follow is over.

**Shown on purpose.** A try put two pauses into `opencode.py`, taken out again: 0.2 s in
`_ready_event` before `endpoint.ready` at `clear`, and 0.5 s in `_submit_text` before
`entering`. Before the change: `assert isinstance(started, Started)` failed with
`Refused(reason='stale-turn', ...)`, the CI's red. After the change, with the same
pauses: green. (A pause before `endpoint.ready` alone kept the old test green: the
delivery's `entering` then ran before the move as well.)

**Change.** The test waits until `h.endpoint.ledger.read().session_id` is the fork, then
asserts the host's `session_id` is too, and delivers. The change is the two lines in place
of the old wait; nothing else in the file moves.

**Neighbours.** `test_a_fork_of_another_session_is_not_followed` and
`test_the_shells_are_the_sessions_own_and_not_those_left_by_new` wait for the host's
`session_id` the same way but deliver nothing after it, so the ledger's move does not
matter to what they read; neither is changed.

### Runs (this cloud machine)

- `-k fork_made_in_the_window`: 20 of 20 green alone, 20 of 20 green busy.
- The file whole at `-n 2`: 123 passed in 49 s.
- `moxi-dev check --only names|ruff|refs|pronouns|machine`: no finding; ruff: all passed.

## The touched packages' whole suites (before hand-in)

All at `-n 2`, Chromium for the browser tiers, at the tip d924e8d0a, one run at a time:

- ui, plain: 2323 passed, 16 skipped, 223 s.
- ui, `-m browser`, its 29 browser files in two parts: 393 passed, 2 skipped (439 s);
  277 passed, 7 skipped (559 s).
- usage, plain: 3424 passed, 5 skipped, 75 s.
- usage, `-m browser`: 234 passed, 597 s.
- turns, its 147 test files in two parts: 4355 passed, 31 skipped (405 s); 3763 passed,
  14 skipped (305 s).
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine,
  times, reads and starts pass). `moxi-dev check --only lint` over ui, usage and turns:
  sync pass, lint pass, exit 0.

No red anywhere, so none was run at the base.

## Decisions the scope did not make

1. **The phone band: the stream's answers are held, not a wait added after.** The note asks
   that the page be placed before the refusal, so that the read after it proves it
   stayed; the shell opens the stream before it places the page, so only holding the
   stream's answers in the test's route puts the two in that order. Light; forecloses
   nothing.
2. **The unmarked push case takes the same hold.** It runs the same branch and the same
   read, so it had the same mistake on the same line. Light.
3. **`_revoke` takes the page and waits for its move.** The revoke helper is the one line
   both revoking tests go through, so the wait went there, and the removed passkey's test,
   which made the same mistake, is mended by it. Light; a later test that revokes a phone
   whose page is not signed in through the gateway would need a helper of its own.
4. **The places table waits with ui's `settled`.** Not a wait for a row count or for the
   table's class: the fixture's row counts are not what the test means, and `stale` is off
   on the first, 30 days' table too. `settled` is the kit's state of "no read that decides
   the layout out", which the file's render test uses already. Light.
5. **The fork's test reads the endpoint's ledger.** It is the state a sender is judged by;
   other turns tests read `endpoint.ledger` the same way. Light.
6. **The S3 try put pauses into `src` for the try alone.** Taken out before the commit
   (`opencode.py` is as at the base), as the scope allows ("a pause put in for the try
   and taken out again").

No product fault was found: nothing goes under left: for one.

## Owed elsewhere

- Firefox, the two browser files that were red there, whole and the test 20 times in a
  row, alone and beside three busy workers:
  - `timeout -s INT -k 30 1500 uv run --locked python -m pytest packages/ui/tests/test_browser_phone_band.py -m browser --ui-browser firefox -n 2`
  - `timeout -s INT -k 30 300 uv run --locked python -m pytest packages/ui/tests/test_browser_phone_band.py -m browser --ui-browser firefox -k "only_a_marked_refusal and push"` (20 times)
  - `timeout -s INT -k 30 1500 uv run --locked python -m pytest packages/usage/tests/test_browser_projects.py -m browser --ui-browser firefox -n 2`
  - `timeout -s INT -k 30 300 uv run --locked python -m pytest packages/usage/tests/test_browser_projects.py -m browser --ui-browser firefox -k places_table_fits` (20 times)
- WebKit: not run here; the lead's computer runs what it runs before the first check.
- Windows (mini-2) and macOS (mac-1): the turns test, which runs on every OS:
  `timeout -s INT -k 30 300 uv run --locked python -m pytest packages/turns/tests/test_opencode_host_2.py -k fork_made_in_the_window` (20 times), and the file whole:
  `timeout -s INT -k 30 900 uv run --locked python -m pytest packages/turns/tests/test_opencode_host_2.py -n 2`. The usage browser file skips off Linux.
- No render test was added and no render set was made: no page's files changed.

No deploy step.

## The cloud session

- **The notes copy.** At `/home/user/moxi-notes`, beside the checkout: 807 MB, 38,788
  files (`.git` left out of the count). Its clone time can't be told from here (it was
  there before the first command). Read: `notes/designs/tests-red-by-chance/`
  `cloud-prompt-b1.md`, `brief-b1-build-1.md`, `base-b1-1.md`, `note-b1.md`, `scope.md`,
  `lead-notes.md`, `slices-b1.txt`, `round-note.md`, and the head of
  `queue-trc-b1-vb1.md`. Sent to and not there: `design.md` (the round has none, scope.md
  is the whole scope: no loss); earlier stages' build reports (`b1-build.md`: none, this is
  the first build: no loss); the commit skill and the module-shaping skill (not in the
  copy: CONTRIBUTING.md read in their place; the stage adds no public surface).
- **What a builder on the lead's computer does that this session did not.**
  - The rounds commands (claim, next, check, merge-target, finish, switch): no round store
    here; no switch to record.
  - Windows and macOS runs on mini-2 and mac-1: owed, above.
  - Firefox and WebKit runs: owed, above.
  - The commit step (`moxi repo rules`, its Commit-Check trailer): commits carry a plain
    message in the repo's style ending in `[skip ci]`, under this place's identity.
  - Skills: none here; CONTRIBUTING.md decided naming and the changelog (test-only
    changes take no line, as the repo's own test-only commits show).
- **Installed or worked around.**
  - uv's `native-tls = true`, the `checker` user, uv and the CA bundle copied for it:
    about 1 minute.
  - tini from apt: under a minute, in the background.
  - Playwright's Chromium: the locked Playwright asks for revision 1248 and the machine
    has 1243; linking 1243's folders (`chromium-1248`, `chromium_headless_shell-1248`)
    under `/home/checker/.cache/ms-playwright` made it launch (Chromium 159): about
    2 minutes.
  - No pytest-repeat in the lock: the 20-in-a-row runs are a shell loop, one pytest run
    each, the busy ones beside three spinning shells: about 2 minutes.
  - A foreground command ends here after 2 minutes, not 10: every longer run went to a
    detached shell with its log under `/home/checker`, and was waited on.
- **Times (UTC, 2026-12-31).** First command 05:21:44; last push 07:13 (this report's push). Of the
  about 111 minutes, a test or check run was going for about 100: the tries and the
  20-in-a-row runs about 55, the whole suites 43, `--static` 4.
- **Tokens.** From this session's transcript
  (`/root/.claude/projects/-home-user/<session>.jsonl`), each assistant message counted
  once by its id, taken at 07:10 UTC: input 323, cache read 27,600,108, cache creation
  202,643, output 75,954, in 171 requests.

## Hand-in

state: done
left: none
owed: the Firefox runs of the phone band file and the projects file, whole and each test 20 times, alone and busy (commands under Owed elsewhere)
owed: the turns test on Windows and macOS, 20 times and its file whole (commands under Owed elsewhere)
owed: WebKit, as the lead's computer runs it before the first check

The three slices are built, each in its own commit, in the brief's order: S1 in
b17b6c0a0 (ui), S2 in 480cdb6ed (usage), S3 in d924e8d0a (turns). Each cause was brought
about on purpose with the CI's message and is green under the same try after the change;
each of the four tests is green 20 times in a row alone and 20 beside three busy workers,
in Chromium for the browser ones. The touched packages' whole suites, `--static` and lint
are green at the tip. The turns fork's refusal is the ledger's contract, not a product
fault. Nothing is uncommitted. The lead queues the check and the finish.
