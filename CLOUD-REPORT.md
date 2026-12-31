# B8 build: the Connector page's acts, its browser tests and its announcement

Stage B8 of the Connector page, built in a cloud session on `claude/cloud-build-upc-b8`, from
the base `99780dba0f1bcccfa67ecfd17f1cdbfa091fdd60`. Four slice commits, each with its tests
green and pushed before the next began, then this report. One package changes: connector.
No commit on this branch came before the base, so no slice was already done.

Commits:

- S1 `1bbc8b4bb931f91eb1a74f15e8c505610869052c` connector: the page's Shut off, its confirm and its report
- S2 `4c1292160d7c0fffd9692a9ec4bf06e65045486c` connector: the page's Revoke and Check again
- S3 `31597fd90b39542d7c98f056f4974893f3bbf84f` connector: the page's browser tests and its render test
- S4 `e44bbbfe3ad9239b89a05d8303dec680b5311366` connector: the page announced, and its security notes

(`0c41952b1` is an early notes commit of this report, as the cloud prompt asks.)

Every run below was made here: a Linux cloud sandbox, x86_64, 4 cores, Python 3.12,
Node 22.24, Chromium 1243 (Playwright 1.64.1 looking for 1248, served by a symlink).

## S1: Shut off, its confirm, the report as each step ends, its address

Commit `1bbc8b4bb931f91eb1a74f15e8c505610869052c`.

- New `web/src/acts.ts` (no DOM, for the Node tests):
  - `jobId` (32 lower-case hex characters from 16 random bytes), `parseStatus`.
  - `Runner`: one press, one job. A second press of the same act while one is sent or
    runs sends nothing. 202 starts the status read each second; `running` goes on;
    `done`, `failed`, `refused` end it. An `unknown` phase, a 502, a 504, no answer to
    the press (status 0, see decision 3), or 30 s of status reads that fail (any answer
    that isn't a 200 status) end it as `maybe`: `It may have been done.`, and the page
    reads everything again. A 422 shows its `refused` sentence and, under it, the verb
    at the terminal (`TERMINAL_VERB`); any other answer says the page server answered
    with status N, so nothing was done. Each step's time is when the page first saw it
    end; `since` keeps when it was first seen running.
  - `shutOffered`: unless off, `nobody` and no `forwards` or `tunnel-record` fault (6.1).
  - `shutConfirm`: from the Door and sign-in reads, one line per step that will run:
    `Revokes <names>` (joined `A, B and C`) or `Revokes every sign-in` when the sign-ins
    can't be read here (a failed read, or a `grants` fault); `Turns off the switch and
    stops the connector's server`; with tunnel and an entry `Removes the public
    address`; with tunnel and a record that can't be read `Tunnel's record can't be
    read, so a public address may stay`; with a typed address `The address you typed is
    yours to take down`. Then `To reopen it, at your terminal:` and the turn-on steps
    (`turnOnSteps`, so without tunnel the second is `Set its address in Settings ›
    connector`), `Each app signs in again with a new code; an app with a key needs a new
    key.`, with comms `Agents and their mail are not touched.`, and `The apps keep the
    connector in their lists; its calls fail until you reopen it.`
  - `reportLines`: a line per step the status lists. Running: dim words (`Revoking every
    sign-in…` and so on), never failed; a switch step running 30 s or more adds `Another
    Moxi command, such as an install, may be holding this up. It goes on when that
    ends.` Done: `Every sign-in is revoked`, `The connector's server has stopped`,
    `Tunnel took the public address down`, `gone` `Tunnel no longer held an address`,
    `skipped` `Tunnel held no address` (left out without tunnel). Failed, heavy, with
    the command that works then: revoke `moxi connector disable` (it revokes the same
    way and keeps the apps' registrations), `unreadable` 6.5's words with `moxi paths
    connector`; switch `locked`/`raised` disable, `config` `moxi config connector check`
    then disable, `units` `moxi install connector`, `still-on` and `unknown` with no
    command; address: every row of section 5's table with its commands
    (`ADDRESS_FAILURES`), `half` with `moxi tunnel repair` and nothing more promised.
- `web/src/page.ts`: `Shut off` (warning colour) in the Door row's acts, opening the
  confirm in place at the address `shut`; `Shut it off` and `Leave it on`; after the
  press the address clears and the confirm becomes the report with `Close` once over.
  The report stands whatever the Door reads after, so it outlives the button. No act is
  drawn where `gateway()` is true (decision 6).
- Tests: `web/test/acts.test.mjs`, 18 Node tests: the job id; the status parse; one press
  one job; step times and settling; a 422 and another refusal; 502, 504, no answer and a
  thrown send as `maybe`; an unknown phase; 30 s of failing reads, a good read between
  starting the 30 s again; `shutOffered`; the confirm in each case; the small install
  saying nothing of tunnel or comms; the name join; the report's running lines; the 30 s
  line; each done wording; each failure's words and commands.
- Runs: Node 91/91 (`npm test` in `packages/connector/web`); `npm run check` 14 packages,
  types and built files match; connector pytest 1433 passed (-n 2, 32 s); names 0.

The next slice needed: the runner keeps the last press of each act until `clear`.

## S2: Revoke at `signed-in/<id>` and Check again on the Checked line

Commit `4c1292160d7c0fffd9692a9ec4bf06e65045486c`.

- `frame.ts`: `signed-in/<id>` parses as `{kind: "revoke", grant: id}`; it resolves only
  to an id among the live sign-ins (`Openable.grants`); `signed-in` alone still opens
  the ended ones' fold; `toggled` takes the id.
- `acts.ts`: `revokeConfirm` (`Revoke <name>?`, `It stops at its next call. The other
  sign-ins and the door stay.`, and `To let it back in, make a new code at your
  terminal.` or `… a new key …` for a key); `revokeOutcome` (none for `revoked`, as the
  row leaves; `It was already revoked.`; `That sign-in is no longer kept.`; a failure
  with `moxi connector grants`, or for `unreadable` Shut off's words); `checkOutcome`
  (`Checking…`; each refusal's words; `The check passed.`; `The check failed: <why>.`
  with the register, reach and unsigned words, `got status N` from `unsigned_status`).
- `page.ts`: `Revoke` (warning colour) at the right of each live row's last cell, the
  confirm under the row in the row's opened slot, `Revoke` and `Keep it`; the outcome
  under the row while it says something. `Check again` on the opened Door's Checked line,
  pressed at once (it only looks), its outcome under the line.
- Tests: `acts.test.mjs` +3, `frame.test.mjs` +1 (the address, its resolve, the toggle);
  one route in the old unreadable-address list moved, since `signed-in/<x>` now parses.
- Runs: Node 95/95; `npm run check` pass; connector pytest 1433 passed.

## S3: the browser tests and the render test over ui's test shell

Commit `31597fd90b39542d7c98f056f4974893f3bbf84f`.

- `tests/fake_door.py`: what the connector's page server sees in place of the machine,
  read from a world file the test writes: the control socket (`checks.ask`: answers,
  nobody, unknown; an answering server that stops once the switch reads off, or not),
  the units the switch writes (`moxi.config.apply_units`), the check's requests
  (`probe.run`, so the real `probe.check` writes its row), Tailscale inside tunnel (a
  fake provider whose remove can raise tunnel's own errors), which modules are installed
  (`moxi.modules.load` answers absent for others), and ui's place line.
- `tests/browser_kit.py`: the site whose `sitecustomize` installs that in the
  connector's page server only (as services' kit does), the seed script run with the
  shell's environment (settings, grants file or an unreadable one, call log, tunnel's
  record), reads of the grants, switch and tunnel entry, and `fresh` (a new page
  server). Until S4, the same `sitecustomize` gave the connector's announcement its page
  entry in the shell (decision 9).
- `tests/test_browser_page.py` (24 tests, each on both installs: 48): the five questions;
  Shut off end to end (confirm lines, each step done, the Door read again off, grants
  revoked by `page`, tunnel's entry gone on the full install); Shut off's failures (an
  unreadable grants file, a server that still answers, tunnel's remove raising
  `ApplyError` → `kept`); the `shut` address presses nothing; a double click sends one
  job; Revoke end to end; the Revoke address and a key's words; an id that isn't live
  (an ended one, an unknown one) opens the page as it is; a Revoke of one revoked at the
  terminal meanwhile (the status said `already`); Check again passed, three failed steps,
  refused while nobody answers; an act from a page server in another home refused with
  the verb; 390, 1280, 1440 and 1920 px, light and dark, with both confirms and an
  outcome open (`ui_width_check`), the warning colour on `Shut off`. On the small install
  each test also reads that the page says nothing of comms, tunnel, services, agents or
  mail.
- `tests/test_browser_render.py`: the render test (`render`), each of `""`, `door`,
  `shut`, `today`, `signed-in`, `signed-in/b2b2b2b2`, `add`, `refused`, `offers` on seeded
  data (`ui_render`), and the running (revoke step held behind the grants file's lock by
  a process of the test), done and failed reports with `ui_clip_check` where the test
  leaves them (decision 8).
- Runs: connector browser and render (Chromium): 58 passed in this slice's runs (32 +
  16 + 10); ruff, names, times, machine, pronouns, refs, starts 0; connector pytest 1433.

## S4: the page announced; the security notes; README; the OPTIONAL line; CHANGELOG

Commit `e44bbbfe3ad9239b89a05d8303dec680b5311366`.

- `module.py`: `PAGE = "moxi_connector.uipage:PAGE"` and `COMPONENTS` with the page
  (`page.js`, `Connector`, `place` page, `group` setup, `order` 40, after Services' 30;
  no `phone_needs`, decision 7). The browser test reads the band: `connector` right after
  `services` on the full install. ui's OPTIONAL line now says what the page is. The
  stand-in in `browser_kit` goes; `test_uipage.py`'s unannounced test becomes the
  announced one; `uipage.py`'s and `test_uipage_acts_server.py`'s docstrings say so.
- `docs/security.md`: `## The connector's page`, right before `Processes of your own
  user`, saying every point of 5.1 for any user and naming no machine or person.
- `Security notes` links: in the opened Door's last line, beside `Settings › connector`,
  and at Refused's foot; both open the security notes' section in a tab of their own.
  `Add a sign-in`'s first step links the README's `Apps` part (`Where each app takes
  it`). Decision 10 for where they point.
- `README.md`: `## The page` before `Signing in`, linking the new section.
- `CHANGELOG.md`: one line under Unreleased.
- Lists that name the page packages: none needed connector added. `tools/ci/pick.py`'s
  `BROWSER` and ui's `test_browser_settings_timed.py`'s `FULL` already name it;
  `moxi-dev/tests/test_listing.py` and `test_check.py` list other things; no ui test names
  the band's pages; `moxi-dev shots` finds pages by announcement.
- Runs: connector pytest 1433 passed (-n 2, 33 s); connector browser and render
  (Chromium) 59 passed (117 s, -n 2, the sign-in page's own test among them); Node 95/95;
  `npm run check` pass.

## Hand-in checks, at the tip

- connector pytest: 1433 passed (-n 2). The same count as at the base (1433, run first):
  this stage adds Node and browser tests, which a plain pytest deselects.
- connector browser and render (Chromium): 59 passed.
- Node (`packages/connector/web`): 95 passed.
- `npm run check`: 14 packages, types and built files match.
- `moxi-dev check --only` names, ruff, times, machine, pronouns, refs, starts on
  `packages/connector`: each exit 0.
- `moxi-dev check --static`: exit 0. `uv run --locked moxi-dev check --only lint`: exit 0
  (every package's import rules and deptry pass).
- `moxi-dev check --package connector` (the whole check with its own environment) was not
  run here; the queue's check runs it.
- Five runs of `tests/test_browser_page.py` and `tests/test_browser_render.py` together,
  -n 2, Chromium: 58 passed each time (120 s, 121 s, 118 s, 117 s, 117 s).

## Decisions the design left open

1. **`still-on` reads without `End process N`** — light. The status answer carries no
   pid, and the routes stay as they are (the lead's note), so the step's line says
   `The switch and the service are off, but a server still answers as the connector.`
   The Door, read again after the act, gives the server's own fault with `end process
   <pid>`. A question for the lead: should the status answer carry the pid?
2. **Words the design doesn't give** — light. Running steps' words (`Revoking every
   sign-in…`, `Turning off the switch and stopping the connector's server…`, `Taking
   down the public address…`, `Revoking <name>…`, `Checking…`), each failure's first
   sentence for the revoke and switch steps (6.5 gives only the commands), `To reopen
   it, at your terminal:`, Revoke's return line, Revoke's buttons `Revoke` and `Keep it`,
   `The check passed.`, `The check failed: <why>.`, `At your terminal:` under a refusal,
   and `… answered with status N, so nothing was done.` for a refusal that isn't a 422.
3. **No answer to the press (status 0) reads as `It may have been done.`** — light. 6.5
   names a 502 or 504; a request that got no answer at all may have reached the server
   just the same.
4. **No revoke line in the confirm when no one is signed in and the file reads** —
   light. The step still runs and the report still says `Every sign-in is revoked`.
5. **`Agents and their mail are not touched.` shows only with comms installed** — light:
   on core, ui and connector alone nothing may speak of comms' things.
6. **No act on the phone** — light: hidden where `gateway()` is true. The page declares
   no `phone_needs`, so the phone doesn't list it yet (section 8).
7. **The page announces no `phone_needs`** — light, forecloses nothing: the phone page
   waits (section 8).
8. **The reports aren't shot by the render test** — medium, for the render judge. A
   report lives only in the page's memory and no address opens it, while `ui_render`
   opens the page at an address for each shot. The render test shoots each address
   (each group closed and opened, both confirms); the running, done and failed reports
   get the clipped-text check at 390 to 1920 px where the browser test leaves them,
   without pictures. Giving them pictures needs an address for a report, or a render
   hook that keeps the page as it is; either is outside this stage.
9. **S3's tests announced the page in the test shell themselves** — light. The brief puts
   the browser tests before the announcement, and the shell places only an announced
   page, so until S4 the test shell's `sitecustomize` gave the announcement its page
   entry. S4 removed it.
10. **`Security notes` and the README's `Apps` part are links to the published documents
    on the project's repository** — medium. The page serves no doc and no route was to be
    added, so a link to the docs as published is the one that leads somewhere on every
    install. They point at `main`, as the page doesn't know the installed version; the
    README's own links name the release tag. A question for the lead whether the page
    should serve the section itself.
11. **`Security notes` stands in the Door's last line beside `Settings › connector`**
    under the label `Settings` — light, from 6.1's one line for both.
12. **A Check again that failed gives no command under it** — light: the Door, read
    again after it, has the check fault with its fix.

No restriction or lost capability was added. No switch was added, so none is recorded.
There is no deploy step.

## Owed

Each needs a machine this session doesn't have.

- Windows, the new and changed test files (`tests/test_browser_page.py`,
  `tests/test_browser_render.py`, `tests/test_uipage.py`, `tests/test_uipage_acts_server.py`,
  `web/test/acts.test.mjs`, `web/test/frame.test.mjs`): the browser files skip off Linux by
  their marks, so on Windows the run is the unit suite and the Node tests:
  `uv run --locked python -m pytest -n 2 packages/connector/tests` and, in
  `packages\connector\web`, `npm test`.
- macOS, the same: `uv run --locked python -m pytest -n 2 packages/connector/tests` and
  `cd packages/connector/web && npm test`.
- The page opens on Windows (`mini-2`) and macOS (`mac-1`), and one Shut off there in a
  test home: in `~/moxi-work/<job>`, with HOME, MOXI_HOME, the XDG folders and
  MOXI_ANCHOR_HOME inside it, `moxi connector enable`, `moxi ui open`, open
  `/m/connector/`, press `Shut off`, `Shut it off`, and read each step's line; then
  `moxi connector status` says off.
- A look at the page over a real connector (the design's waiting item): on a machine with
  the connector on and an address, `moxi ui open`, `/m/connector/`, each group opened,
  `Check again`, and a Revoke of a sign-in made for the look.
- Firefox and WebKit runs of the browser files:
  `uv run --locked python -m pytest -m browser packages/connector/tests --ui-browser firefox`
  and the same with `--ui-browser webkit`.
- The render set: `uv run --locked python -m pytest -m render packages/connector/tests/test_browser_render.py --ui-shots <DIR>`,
  and a look at its pictures.

## The cloud session

- **The notes copy**: `/home/user/moxi-notes`, beside the checkout, 803M and 38,357 files;
  it was in place before the first command, so its clone time can't be told. Read:
  `notes/designs/ui-page-connector/cloud-prompt-b8.md` (whole), `brief-b8-build-1.md`
  (whole), `note-b8.md` (whole), `base-b8-1.md` (whole), `design.md` (sections 1, 5 with
  5.1, 6 to 6.6, 7, 9 and the stage's data entry), `lead-notes.md` (#v7-minors, #b6-edge),
  `b5-build.md` (S2 and decisions 1 to 15), `b6-build.md` (S1 to its decisions) and
  `b7-build.md` (its decisions). Not there and named: the drawing,
  `~/crafts/moxi-ui/pages/connector/` (design.md's opening; no picture is in the copy, as
  expected); the module-shaping and commit skills (the brief's checklist and commit step).
  The work went on without them: placement followed the text and the built page.
- **What this session could not do** that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
    no switch was added, so none is owed;
  - `moxi repo rules` and its Commit-Check trailer: commits carry `[skip ci]` and no
    trailer, as the cloud prompt says;
  - `mini-2` and `mac-1`: every Windows and macOS run is under Owed;
  - Firefox, WebKit, the render set and a look at its pictures: under Owed;
  - the module-shaping skill: CONTRIBUTING.md and the other page packages' announcements
    (services, loadout, repo) were the guide for `PAGE` and `COMPONENTS`.
- **Installed or worked around**, each with its time: `uv` trusting the system
  certificates and a `checker` user (1 min); `tini` from apt (under 1 min); `uv sync
  --locked --all-packages` in the background (about 1 min); `npm ci` at the root for the
  web build (under 1 min); Chromium 1243 linked as the 1248 Playwright asks for (1 min);
  a wrapper that points HOME, MOXI_HOME, the XDG folders and MOXI_ANCHOR_HOME into
  `/home/checker/scratch` for every moxi command outside pytest (1 min). The test fence
  refused a debugging screenshot outside the test's tmp; it went to `tmp_path`.
- **Times (UTC)**: first command 2026-12-31 02:04:19; S1 pushed 02:15, S2 02:18, S3 02:39,
  S4 02:54; last push: this report's commit, after 03:06. Of the about 62 minutes, about
  32 were test and check runs (the base suite, each slice's suites, the browser runs, the
  static and lint checks, and the five repeats, about 10 minutes of them).
- **Tokens** (this session's transcript, summed once per message id, taken 2026-12-31
  03:05 UTC): input 301; cache read 35,333,089; cache creation 318,060; output 123,805;
  160 requests.

## Hand-in

state: done
left: none
owed: Windows runs of the changed connector test files (`uv run --locked python -m pytest -n 2 packages/connector/tests`; `npm test` in `packages\connector\web`)
owed: macOS runs of the same (`uv run --locked python -m pytest -n 2 packages/connector/tests`; `cd packages/connector/web && npm test`)
owed: the page opened and one Shut off in a test home on Windows (mini-2) and macOS (mac-1), as under Owed
owed: a look at the page over a real connector, as under Owed
owed: Firefox and WebKit runs (`uv run --locked python -m pytest -m browser packages/connector/tests --ui-browser firefox`, and `webkit`)
owed: the render set (`uv run --locked python -m pytest -m render packages/connector/tests/test_browser_render.py --ui-shots <DIR>`) and a look at it
owed: the queue's check (`moxi rounds check moxi/ui-page-connector B8 --wait`)

All four slices are built and pushed on `claude/cloud-build-upc-b8`: S1 `1bbc8b4bb`, S2
`4c1292160`, S3 `31597fd90`, S4 `e44bbbfe3`. Nothing is left in the tree uncommitted. Two
questions for the lead: whether the status answer should carry the pid for `still-on`'s
`End process N` (decision 1), and whether the page should serve its security section
itself rather than link the published document (decision 10). The commission says the
builder finishes; this hands in all the same, and the lead queues the finish.
