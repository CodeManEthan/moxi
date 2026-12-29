# B5 build

Built in a cloud session, on branch `claude/cloud-build-nls-b5`, from base
`7c5c05e0b7811c08c3660d1b4498bdacf241a294`. Both slices are committed and pushed. No
earlier slice was on the branch, and the notes copy held no `b5-build.md`.

## Slice 1

Commit `8461d892` on `claude/cloud-build-nls-b5`.

**What it built.** The box's model for the seat a project applies.

- `packages/launcher/web/src/preset-model.ts`: `lineSeat(presets, applied, pick, filled, off)`
  gives the seat whose comms name the project on the line has filled, found as the name's
  own address finds it (`seatOfName`). It gives none while a preset is applied, off a
  project, on the project a seat was taken off on by hand, with no name filled, and for a
  name that is no one seat's. `afterPick` takes a third, optional value, the key of the
  project whose name applied the seat: such a seat goes when another project is picked,
  and a seat picked in its palette stays as before.
- `packages/launcher/web/src/prompt.ts`: once the fill from the last launch is made
  (`#settle`), and not before the presets have answered once, `#applyLineSeat` applies that
  seat and leaves the line where it is. It runs once for each fill. It covers a project
  just picked, the project Home opened on, and a project address, since all three fill
  through the same read. `No seat preset` records the project it was pressed on, and that
  project applies none again until another place is picked. A seat picked in the palette
  clears the mark that says a project applied it, so it stays through later picks. The
  button stays off between the fill and the look for its seat, so a press can't start the
  bare name in that gap. The box beside a sheet address applies none, as before.
- The header comments of both files say the new rule in place of "a place picked applies
  no preset".
- The built page (`src/moxi_launcher/web/prompt.js`, `build-stamp.txt`) is rebuilt in this
  commit. The brief lists the built page under slice 2; a commit with changed sources and
  an old stamp fails `moxi-dev stamp`, so it went in here. Slice 2 changes no web source.

**Tests and checks.**

- Node v22.24.0. `node --test test/presets.test.mjs` in `packages/launcher/web`: 27 passed
  (two new tests: the seat a project applies, and which pick takes it off).
- `npm test` in `packages/launcher/web`: 712 passed.
- `tsc --noEmit -p packages/launcher/web`: clean. `npm run build`, then `npm run check`:
  "13 package(s), types and built files match". Only launcher's built files changed.
- `uv run --locked moxi-dev check --only names packages/launcher`: exit 0.
- `git diff --cached --check` over `packages/launcher/web`: clean. Over the built file it
  reports trailing whitespace inside the minified bundle, which the build writes; the base's
  built file has the same.
- The eight new browser tests of slice 2 were written and passed in Chromium against this
  tree before the commit (8 passed, 146 s).

**What slice 2 must know.** `Start a session` on a project's page is a link to
`/m/ui/box/project/<key>`, which already goes through the rule. Slice 2 needs no web code.

## Slice 2

Commit `f9e0d9e4` on `claude/cloud-build-nls-b5`.

**What it built.**

- `packages/launcher/tests/test_browser_home_line_seat.py`, eight browser tests, each with
  a shell of its own (comms and projects installed, fake slots, a fake `claude`), so none
  writes into a shell another reads:
  - a project picked applies its lead's seat, with the line still on the project; another
    project takes it off and applies its own; a project that fills no name applies none;
    picked again, the first applies its seat again;
  - `No seat preset` takes it off, the lead's name still fills as a bare name, and the seat
    stays off on that project until another place is picked;
  - a seat picked by hand stays through projects picked, and a seat a project applied that
    is then picked in the palette stays too;
  - Home opened on the project used last applies its lead's seat;
  - a project whose last launch bound another agent's name fills that name and applies
    none;
  - `Start a session` on the project's page (the real Projects page, its real link) opens
    the box with the lead's seat, and `No seat preset` takes it off there;
  - a project's address applies the seat, marked `render`, and calls `ui_render`;
  - a project's address with no lead's seat applies none.
- `packages/launcher/src/moxi_launcher/projects_link.py`: the answer ends at "a session
  running now keeps what it started with." The sentence "Start it by its name under Agents
  to use them." is gone. `tests/test_projects_link.py` asserts the new ending in both
  places that pinned the old one, and that "under Agents" is absent.
- `packages/launcher/README.md`: the lead-settings paragraph, Home's preset paragraph, the
  address paragraph, and one word in the project facts line ("a project preset applies
  only when it is picked").
- `packages/launcher/CHANGELOG.md`: one bullet at the top of `## Unreleased`.

**Tests and checks,** all at the tree of this commit. No code or test changed after them.

- Launcher, browser, Chromium, `-n 2 -m 'browser and not live' --ui-browser chromium`, in
  eight parts of five files, each under `timeout -s INT -k 30 1500`: 116, 41, 100, 84, 79,
  72, 33 and 21 passed. **546 passed, 0 failed, 0 skipped.** The longest part took 714 s.
  No existing browser test needed a change.
- Launcher, not browser, `-n 2 -m 'not browser and not live'`, in four parts: 4,103 passed
  and 7 skipped; 2,982 passed and 1 skipped; 4,260 passed; 3,242 passed and 2 skipped.
  **14,587 passed, 10 skipped, 0 failed.** The skips' reasons were not read. One pytest
  warning in part 3, not read; the fourth build's report names one for
  `tests/test_relaunch.py::test_env`.
- The new browser file five times under `-n 2`: 8 passed each time (97, 96, 97, 91, 91 s).
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release,
  pronouns, machine, times, reads and starts pass; 224 s).
- `uv run --locked moxi-dev check --only lint packages/launcher`: both import contracts
  kept, no undeclared dependency, exit 0.
- `uv run --locked moxi-dev stamp`: pass. `npm run check`: types and built files match.
  `npm test --workspaces --if-present`: every workspace passed (launcher 712).
- `ruff check` on the three Python files touched: clean.
- No test was red, so none is compared with the base. No timed test failed on its bound.

Nothing was run a second time after passing, but the new browser file, which ran before
slice 1's commit, inside the whole suite, and in its five repeats.

## Decisions the design left open

1. **Where the rule runs.** At the fill from the last launch, once for each fill, and not
   before the presets have answered once. The button is off in between. Weight: low.
   Forecloses nothing. A seat made later in the side sheet for a name already filled is
   not applied under the reader's hands; the next pick or reload applies it.
2. **Which seat a name is.** Only a seat whose `identity` is the filled name, found by
   `seatOfName`: exact, or the one seat with that bare name in any scope. A seat that sets
   no identity and is merely named like the lead is not applied, though its name's address
   opens it. Weight: low to medium. Forecloses nothing: `unnamedSeatOf` can be added, with
   the name held as the address holds it. The offer of the fourth build writes `identity`,
   so its seats are found.
3. **A folder, Scratch or a new inbox folder picked** leaves a seat a project applied, as
   it leaves any preset. The design names only "another project picked". Weight: low to
   medium. Forecloses nothing. The seat then starts in that folder; if that reads wrong on
   the page, `afterPick` is the one place to change.
4. **`No seat preset` holds for that project until another place is picked.** Nothing is
   stored: a reload applies the seat again. Weight: low. Forecloses nothing.
5. **A project preset taken off on a project** lets the project fill the name, so the
   lead's seat is then applied. The design does not speak of it; it follows from the rule.
   Weight: low.
6. **Every projects row follows the rule,** an agent home and a topic among them. The old
   comment "an agent home applies no seat" is replaced. An agent home fills its own key,
   so a seat whose comms name is that key is applied. Weight: low. The existing agent-home
   browser tests pass unchanged.
7. **The filled value is read as filled,** also where the launch target's mode draws no
   identity row. Weight: low.
8. **The box beside a sheet address applies none,** as its comment already said.
   Weight: low.
9. **Not in this build: three lines in the projects package now say less than the truth.**
   `packages/projects/web/src/page.ts:55` and `:1148`, and
   `packages/projects/README.md:236`, say `Start a session` "applies no preset". The stage
   is the launcher alone, and a change there needs projects' page rebuilt, so they are
   left. Weight: low; the lead's call whether a small follow-up rewords them.
10. **Without the module-shaping skill** I checked the public surface by hand against
    CONTRIBUTING.md. The build adds no Python name, config key, flag, route, environment
    variable, event or interface entry. It adds one exported web function, `lineSeat`, and
    one optional parameter to `afterPick`; the import list in `prompt.ts` took `lineSeat` at
    its sorted place. No pinned set changed.
11. **Without the commit skill** each commit has a short subject, a plain body and
    `[skip ci]` as its last line, with no trailers and no `Commit-Check` line, under the
    identity this place has.

No switch: the build adds no setting and needs no step after landing. No deploy step: the
built page is committed.

No new restriction and no lost capability is shipped. The one changed default is the
design's own: a project on the line now applies its lead's seat.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout. 714M with its
`.git` (144M), 570M without; 34,078 files outside `.git`. The folder was made at
06:00:07 to 06:00:13 UTC on 2026-12-28, about 6 s, and brought up to date as this session
started, 01:05:40 to 01:05:48 UTC, about 8 s; its tip is `09820b42`. Nothing in it was
changed and nothing was pushed to it.

Read:

- `notes/designs/new-lead-settings/brief-b5-build-1.md`, whole
- `notes/designs/new-lead-settings/base-b5-1.md`, whole
- `notes/designs/new-lead-settings/b4-build.md`, whole
- `notes/designs/new-lead-settings/design.md`: sections 1, 5, 6 and 7, the B5 stage block
  and the trace and `exists` blocks that name B5; not the rest
- `notes/designs/new-lead-settings/lead-notes.md`: the lines that name B5 and the two
  sections around them; not the rest
- the listing of the round folder

Not read, though the brief's repo lines send a builder to them: `b1-build.md`,
`b2-build.md`, `b3-build.md` and `b6-build.md`. They are in the copy. B5 builds on the
fourth build's seat and on Home's box, and I went on without them.

Sent to and not there:

- `~/tmp/moxi-lead/nls/b5-slices.txt` and `b5-note.md`, named in `lead-notes.md`
  (the B5 lines of 7:40 AM and 2:00 PM). Their content is the brief's Slices and Lead
  note. I could go on.
- The module-shaping skill, named in the commission block's checklist line and in the
  repo's lines. Not in the copy or the session. I went on with CONTRIBUTING.md.
- The commit skill, named in the repo's lines. Not here. I went on with the prompt's rule.
- `b5-build.md`, which the brief says to read for earlier slices. Not there, and no slice
  was committed on the branch, so nothing was missing.

One thing seen in `lead-notes.md` and not acted on: at 20:02Z on 2026-12-28 a first check,
nls-b5-vb1, was queued at base `7c5c05e` in the lead's worktree. This build knows nothing
of that worktree's state.

**What this session could not do that a builder on the lead's computer does.**

- The rounds commands (claim, next, check, merge-target, finish, switch): no round store.
  No switch was needed.
- The test machines: no mini-2, no mac-1, no `moxi remote run`. No remote job folder was
  made, so none is left.
- The commit step: no `moxi repo rules`, so no `Commit-Check` line.
- Skills: module-shaping and commit were not here.
- Firefox and WebKit runs, a render set, and a look at the picture `ui_render` writes.
- main was not merged in: the base is the commit the prompt named.

**Installed or worked around.**

- `/etc/uv/uv.toml` with `native-tls = true`, the `checker` user, uv and the certificate
  bundle copied, the checkout handed to checker, tini from apt: about 25 s together.
- `uv sync --locked` as checker: under 3 minutes, in the background while I read.
- `npm ci` for the web toolchain, as checker with `NODE_EXTRA_CA_CERTS` set: 2 s.
- Chromium: Playwright 1.64.1 asks for revision 1248; `/opt/pw-browsers` holds 1243. I
  linked `chromium-1248`, `chromium_headless_shell-1248` and `ffmpeg-1011` under
  `/home/checker/.cache/ms-playwright`: under a minute. Every browser test ran on it.
- My first `--static` run carried `--base`, which the command refuses; run again without
  it, after the repeats: one more run of under 4 minutes.
- My first commit command stopped at `git diff --cached --check` on the minified built
  file, and the push after it sent the branch at its base, with no commit. The next
  command made the commit and pushed it. Nothing was forced or amended.
- A seeded launch in one new test lacked `sources`, so the page did not count it; one
  extra run of the file, 2.5 minutes.

**Times (UTC, 2026-12-29).** First command 01:05:51. Slice 1 pushed about 01:20; slice 2
pushed about 02:33. The last push is the one that carries this report, a minute or two
after 02:35. Of about 90 minutes, about 75 were test and check runs: the browser suite
43 minutes (01:21:24 to 02:04:45), the other tests 13 (02:05:32 to 02:18:40), lint and the
five repeats 9, the static check 4, and the new file's two early runs 5.

**Tokens.** From the one transcript under `/root/.claude/projects`, each assistant message
counted once by its id, taken at 02:33:31 UTC, before this report was written:

- input_tokens: 150
- cache_read_input_tokens: 15,800,668
- cache_creation_input_tokens: 235,308
- output_tokens: 54,485
- requests: 80

## Hand-in

state: done
left: Firefox run of the new browser tests: `uv run --locked python -m pytest packages/launcher/tests/test_browser_home_line_seat.py -m browser --ui-browser firefox -n 2`
left: WebKit run of the new browser tests: `uv run --locked python -m pytest packages/launcher/tests/test_browser_home_line_seat.py -m browser --ui-browser webkit -n 2`
left: a look at the picture the new render test writes: `uv run --locked python -m pytest packages/launcher/tests/test_browser_home_line_seat.py -m 'browser and render' --ui-browser chromium -k renders`
left: the render set: `uv run --locked moxi-dev shots --since 7c5c05e0b7811c08c3660d1b4498bdacf241a294` (the form is from moxi-dev's README; not run here)
left: three lines in the projects package that still say `Start a session` applies no preset (decision 9): none to run; the lead's call
owed: Windows run, from `packages/launcher` in a job folder on mini-2: `uv run --locked --all-packages --all-extras pytest -n 2 -q --tb=short tests/test_projects_link.py tests/test_contract.py`
owed: macOS run, from `packages/launcher` in a job folder on mac-1: `uv run --locked --all-packages --all-extras pytest -n 2 -q --tb=short tests/test_projects_link.py tests/test_contract.py`
owed: the Node tests on Windows and macOS: `npm test --workspace packages/launcher/web`
owed: the cloud check, the first check, the render step and the finish, by the lead or the queue: `moxi rounds check moxi/new-lead-settings B5 --wait`
owed: main brought into the branch if it has moved past `7c5c05e`: `moxi rounds merge-target`

Both slices are built: slice 1 in `8461d892`, slice 2 in `f9e0d9e4`, on
`claude/cloud-build-nls-b5`, pushed. The tree was clean before this report, and no process
of mine is running. The new browser file is Linux-only by its marker, as the other Home
browser files are, so on Windows and macOS only `tests/test_projects_link.py` of the
changed tests runs. Chromium proved the build here: 546 browser tests and 14,587 others
passed, none failed. The builder does not finish: the lead queues it.
