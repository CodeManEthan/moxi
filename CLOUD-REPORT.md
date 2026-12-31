# Build report: stage B6, phone-reads-line (cloud session)

Branch `claude/cloud-build-upp-b6` (the brief's `phone-reads-line`), from base
`da7565c944532844c8d28bc18b16f7f2a4a31796`. One package changed by hand: ui; every other web
package's `build-stamp.txt` changed with the client's types, built by `npm run build`,
nothing else changed there. Every run below was made in this cloud sandbox (Linux, 4
cores, Chromium only), as the `checker` user, through `uv run --locked`, `-n 2` at most,
one pytest run at a time.

## S1: phoneLine and the shell's holding of a page's sentence

Commit `fd004f7a2`, "ui: a page adds its own sentence to the phone's reads-only line".

**Built**
- `web/src/reads-model.ts` (new): `READS_ONLY`; `within(node, page)`, which walks up
  through parents and each shadow root's host; `sentenceOf` (a string with words,
  trimmed, else null); `PageSentence`, which holds the element placed now (`hold`, which
  clears the sentence) and keeps a sentence only from that element or one inside it
  (`take`); `readsParts(shown, sentence)`, the line's parts in order.
- `web/src/client.ts`: `phoneLine(page, text)` exported; at the desk it returns at once.
  `place` now goes through `placeMade`, which hands the element to a `made` callback after
  its attributes are set and before `host.append`, so the shell holds a page before it
  connects. The shell's `place` dep takes that callback; `setPhoneLine` hands the shell
  the calls. The public `place` keeps its signature.
- `web/src/shell.ts`: `drawReads` draws `#moxi-reads` as `<span data-line="reads">` and
  `<span data-line="sentence">`; `changed()` (in place of each bare `seq += 1`) clears the
  held page and its sentence whenever the panel changes (a message, the desk line, the
  review wait, a new placing, the way to sign-in); the page's `made` holds the element
  only if its draw is still the current one. Signed out the line is hidden as before.
- Built: `src/moxi_ui/web/client.js`, `page.js`, `build-stamp.txt`; `tools/web/client.d.ts`;
  the build stamps of cache, comms, connector, launcher, loadout, projects, repo, rounds,
  services, sessions, statusline, turns and usage.

**Tests**
- `web/test/reads.test.mjs` (new): "an element is within the page placed when it is the
  page or under it, through shadow roots", "a sentence is a string with words in it,
  trimmed", "the shell keeps a sentence only from the page it placed last, or one inside
  it" (the page left behind, an unconnected element, a nested shadow root, the page
  itself before it is in the document, null, an emptied panel), "the line shows its
  words, then the page's sentence; with neither nothing shows".
- `tests/test_browser_phone_band.py` (changed, browser), through a desk shell with the
  fixture installed whose documents are marked as the gateway's, the fixture's page
  served as a page that calls `phoneLine` while it connects:
  `test_on_the_phone_a_pages_sentence_follows_the_line_and_is_its_own_alone` (set while
  connecting, from a nested shadow root, from an unconnected element, a blank text, null),
  `test_on_the_phone_a_page_left_behind_marks_no_other_page`,
  `test_at_the_desk_phone_line_does_nothing` (the line's and the panel's HTML unchanged);
  render: `test_the_reads_line_with_a_pages_sentence_cuts_off_no_text`.

**Runs**: the four new browser tests 4 passed (12 s); ui node tests 645 passed;
`npm run check` match; `test_browser_phone_band.py`, `test_browser_gateway.py`,
`test_browser_shell.py`, `test_web.py` 119 passed, 2 skipped (122 s); names exit 0; ruff
check clean.

**Next slice must know**: the stamps of the other web packages changed here already,
since the declaration file is built from `client.ts` and `phoneLine` is in it now.

## S2: the line's rule

Commit `016db7b79`, "ui: the phone's reads-only line goes where the phone can act on the
page".

**Built**
- `web/src/shell.ts`: `PanelModule.hasPhoneActs`; `ShellDeps.acts` (the document's
  `gatewayActs`); `readsLineShown(acts, placed, modules)`, the one condition: absent only
  where the acts are mounted and the placed module's row says `has_phone_acts`. `placing`
  is the module whose page is placed, set only on the placing branch and cleared by
  `changed()`, so a desk line, a message or nothing placed keeps the line. The line is
  drawn again on each modules event, so a row that comes to say it, or no longer, moves
  it at once. The sentence stands alone where the line is absent; with neither,
  `#moxi-reads` is hidden. The file's head comment says the rule.
- `web/src/client.ts`: the row's `has_phone_acts` handed to the shell, `acts: here.acts`.
- Built: `client.js`, `build-stamp.txt` (no other package's built file changed this time).

**Tests**
- `web/test/shell.test.mjs`: "the reads-only line is absent only where the acts are
  mounted and the page's row says it runs one".
- `tests/test_browser_phone_band.py`, through a real gateway and the phone bridge; the
  `phones` opener takes `acts=True`, which blocks the worker and serves every shell
  document with `data-gateway-acts="on"` (`acts_on`, as services' phone test does):
  `test_with_the_acts_on_services_and_sessions_have_no_reads_line_and_home_and_modules_do`
  [acts-off, acts-on] × [360, 400] (the stage's done-when, full install),
  `test_on_a_small_install_the_reads_line_follows_the_same_rule` [core and ui: Home and
  Modules; core, ui and services: Services; core, ui, sessions and turns: Sessions] ×
  [acts-off, acts-on] × [360, 400], `test_with_the_acts_on_a_page_the_phone_does_not_read_keeps_the_line`
  [360, 400] (`/m/usage/`); each with the width check and no policy error.
  Desk shell marked as the gateway's with acts on: `test_where_the_phone_acts_a_pages_sentence_stands_alone`;
  render: `test_a_pages_sentence_standing_alone_cuts_off_no_text`.

**Runs**: the new browser tests 20 passed (32 s); services' `test_browser_phone.py` (a
reader of ui's shell with the acts forced on) 31 passed (52 s); ui node tests 646 passed;
`npm run check` match; `test_browser_phone_band.py`, `test_browser_gateway.py`,
`test_browser_shell.py` 124 passed, 2 skipped (127 s); names exit 0; ruff clean.

## S3: Home's sentence and DESK_RUN

Commit `8176f4aaa`, "ui: Home tells the phone what stays at the desk, and a desk act says
the phone can't run it".

**Built**
- `web/src/home-model.ts`: `homeSentence(acts, hasLauncher)`: `Launch and answer at the
  desk.`, `Launch at the desk.`, or null without launcher.
- `web/src/home.ts`: on the gateway Home calls `phoneLine(this, homeSentence(gatewayActs(),
  installed("launcher")))` as it connects and whenever the modules value changes; head
  comment updated.
- `web/src/confirm-model.ts`: `DESK_RUN` is `Do this at the desk: the phone can't run it.`
- Built: `client.js`, `page.js`, `build-stamp.txt`.

**Tests**
- `web/test/home.test.mjs`: "Home's sentence for the phone says what stays at the desk,
  and none without launcher". `web/test/confirm.test.mjs`: the exact new words.
- `tests/test_browser_phone_band.py`: `test_homes_sentence_says_what_stays_at_the_desk`
  [acts-off, acts-on] × [360, 400] (and gone on Services), `test_without_launcher_home_sets_no_sentence`
  [acts-off, acts-on] × [360, 400] (small install); render: `test_homes_sentence_cuts_off_no_text`
  [acts-off, acts-on].
- `tests/test_browser_gateway.py` (changed):
  `test_on_the_phone_the_kit_takes_no_key_pops_nothing_out_and_its_sheet_points_to_the_desk`
  (the sheet's new words);
  `test_on_the_phone_home_is_the_rows_with_no_spot_and_no_act_under_the_reads_only_line`
  (Home's line now carries `Launch and answer at the desk.`; the rows start within 20 px
  under the line, wherever it ends, in place of a fixed 100 px, since the sentence can
  take the line to two lines at 400 px; on the fixture's page the line keeps its place and
  width, now without Home's sentence).
- The old words `the phone only reads here` were held nowhere outside ui: no test or doc
  of another package changed.

**Runs**: `test_browser_phone_band.py`, `test_browser_gateway.py`, `test_browser_shell.py`,
`test_browser_home.py` 185 passed, 2 skipped, 2 failed (both the Home test above, on the
old text and bound), then after the change that test 2 passed; ui node tests 647 passed;
`npm run check` match (after building again, since the stamp counts the node tests);
names exit 0; ruff clean.

## S4: the README, docs/home.md and the changelog

Commit `0f9090f8c`, "ui: say where the phone's reads-only line stands and how a page adds
its sentence".

- `README.md`, "A module's page in the band": where the line stands, `phoneLine` with an
  example, the sentence standing alone, Home's words, and the four steps by which a page
  joins the phone; `confirmRun`'s desk outcome names the sheet's words.
- `docs/home.md`, "On the phone": Home's sentence.
- `CHANGELOG.md`: four entries under Unreleased.

## Hand-in checks

At `0f9090f8c` (the docs in the tree, uncommitted, when the static check ran):
- `uv run --locked moxi-dev check --static`: exit 0 (187 s; tags, refs, names, ruff,
  release, pronouns, machine, times, reads, starts pass).
- `uv run --locked moxi-dev check --only lint packages/ui`: exit 0 (sync, lint pass).
- ui's whole plain suite (`python -m pytest packages/ui -n 2`): 2324 passed, 15 skipped, 208 s.
- ui's whole browser suite in Chromium, `-m browser -n 2`, in two parts: the settings,
  panels, pins, gateway and home files 261 passed, 2 skipped (514 s); the rest of the
  package 512 passed, 7 skipped (502 s). 773 passed, 9 skipped in all.
- The new tests that wait on the gateway (a process and a socket), five times under
  `-n 2` (`-k "sentence or left_behind or phone_line or reads_line or stands_alone or
  keeps_the_line or launcher"`, 34 tests): 34 passed each time (46, 44, 44, 42, 42 s).
- No red test; nothing was red at the base that this build met.

## Decisions the design left open

1. **The other packages' build stamps changed in S1, not S2.** The slice list puts them in
   S2, but `phoneLine` enters `client.d.ts` in S1, so the stamps change there and S1's
   `npm run check` would fail without them. Weight: minor; forecloses nothing.
2. **A blank sentence reads as none, and a text that is not a string reads as null**; the
   call never throws, on the phone or at the desk, since at the desk it must do nothing.
   Weight: minor.
3. **The line's rule reads the row of the module whose page is placed**, so a desk line,
   a shell message (not installed, no panel, did not load) or an empty panel always keeps
   the line; a page that failed to load after placing began keeps it too once the message
   replaces it. The line is drawn again on each modules event, not by a redraw of the
   panel. Weight: minor.
4. **The shell holds an element only if its draw is still the current one**, so a slow
   placing of a page left behind can't take the hold from the page shown. Weight: minor.
5. **`#moxi-reads` is drawn as two spans** (`data-line="reads"`, `data-line="sentence"`)
   joined by a space, so a test and a reader tell them apart; the element stays the
   shell's first line under the top line, and is hidden when it holds nothing. Weight:
   minor.
6. **A test bound changed**: the Home test's fixed `rows["y"] < 100` became "within 20 px
   under the line", since Home's sentence can wrap the line; the 20 px is the gap the old
   bound allowed. Weight: minor.
7. Module-shaping skill is not in this sandbox: from `CONTRIBUTING.md`, no new name in the
   core; ui's new public name is `phoneLine` in `client.js` (and the shell's exported
   `readsLineShown`); `place` keeps its signature. No switch, no deploy step, no operator
   question.

## Owed

- **Picture sets**: `tests/test_browser_phone_band.py` and `tests/test_browser_gateway.py`
  changed. Render tests added in `test_browser_phone_band.py`:
  `test_the_reads_line_with_a_pages_sentence_cuts_off_no_text`,
  `test_a_pages_sentence_standing_alone_cuts_off_no_text`,
  `test_homes_sentence_cuts_off_no_text[acts-off]`, `[acts-on]`.
- **Firefox and WebKit** for both changed files:
  `uv run --locked python -m pytest packages/ui/tests/test_browser_phone_band.py packages/ui/tests/test_browser_gateway.py -m browser --ui-browser firefox -n 2`
  and the same with `--ui-browser webkit`.
- **Windows** (mini-2) and **macOS** (mac-1): the same two files, and ui's node tests
  (`npm test` in `packages/ui/web`):
  `uv run --locked python -m pytest packages/ui/tests/test_browser_phone_band.py packages/ui/tests/test_browser_gateway.py -m browser -n 2`
  and `uv run --locked python -m pytest packages/ui -n 2`.
- **[[wait]] The live run** (the end of section 7): on a real computer and phone, pair,
  open each band page, sign out, sign in, be removed at the desk while Home is open, and
  meet both offline screens. The round stays open until its log is in.

## The cloud session

**The notes copy**: at `/home/user/moxi-notes`, beside the moxi checkout; 805 MB, 38,447
files. Its clone was made before this session started, so its time is not known here.
Read: `notes/designs/ui-page-phone/cloud-prompt-b6.md`, `brief-b6-build-1.md`,
`base-b6-1.md`, `note-b6.md`, `slices-b6.txt`, `design.md` (sections 1, 2.6, 3.1 to 3.6,
5, 6, 7 and the data block), `b5-build.md` (its first part: Slice 1, Slice 2, Slice 3,
Hand-in checks, Decisions the design left open), `lead-notes.md` (searched for B6 and the
line only). No file the brief, the note or the design sent me to was missing; the
drawing (`~/crafts/moxi-ui/pages/phone/`) is a picture set and not in the copy, which is
no fault, and nothing here needed a size or a word from it.

**What this session could not do that a builder on the lead's computer does**
- The rounds commands (claim, next, check, merge-target, finish, switch): no round store.
- mini-2 (Windows) and mac-1 (macOS) runs, and `moxi remote run`: no test machines.
- Firefox and WebKit runs, the picture set and a look at the render tests' pictures.
- The commit skill's step (`moxi repo rules` and its Commit-Check trailer): committed in
  the repo's style with `[skip ci]` as the last line, under this place's identity.
- The module-shaping skill and the other named skills: `CONTRIBUTING.md` read in their
  place (decision 7).

**Installed or worked around**
- `/etc/uv/uv.toml` with `native-tls = true`, the `checker` user, uv and the CA bundle
  copied, the checkout given to checker, `safe.directory`: about 1 minute.
- tini from apt: under 1 minute.
- `npm ci` and `uv sync --locked --all-packages` as checker: about 1 minute.
- Playwright asks for Chromium revision 1248; the preinstalled one is 1243: symlinks
  `chromium-1248` and `chromium_headless_shell-1248` (and `ffmpeg-1011`) under
  `/home/checker/.cache/ms-playwright` to `/opt/pw-browsers/*-1243`: under 1 minute.
- The `ci/queue-da7565c94453-1173` ref was gone; the base was fetched by its commit id.
- A run past 10 minutes went detached with its log under `/home/checker`; nothing of mine
  runs now.

**Times (UTC, 2026-12-31)**: first command 02:54:14; last push at the report's commit,
about 03:53. Of the wall time about 39 minutes were test and check runs (the static check
3 min, ui's plain suite 3.5 min, its browser suite 17 min in two parts, the repeats
4 min, and the slices' own runs about 11 min).

**Token count** (taken 03:50:47 UTC from this session's transcript, each assistant
message counted once by its id): input_tokens 223, cache_read_input_tokens 18,559,237,
cache_creation_input_tokens 191,335, output_tokens 62,940, 119 requests.

## Hand-in

state: done
left: none
owed: the picture set for tests/test_browser_phone_band.py and tests/test_browser_gateway.py (ui_render shots, `--ui-shots`); Firefox and WebKit runs of both files (`uv run --locked python -m pytest packages/ui/tests/test_browser_phone_band.py packages/ui/tests/test_browser_gateway.py -m browser --ui-browser firefox -n 2`, and `--ui-browser webkit`); the Windows and macOS runs of both files and of ui's plain suite (`uv run --locked python -m pytest packages/ui -n 2`); the scoped check (`moxi rounds check moxi/ui-page-phone B6 --wait`); the live run on a real computer and phone, a [[wait]] of this report

All four slices are built and committed: S1 `fd004f7a2`, S2 `016db7b79`, S3 `8176f4aaa`,
S4 `0f9090f8c`, each pushed. Nothing of the build is left in the tree uncommitted. With
the acts forced on, Services and Sessions have no reads-only line while Home and Modules
do, and with the acts off all four have it, on a full and a small install at 360 and
400 px with no policy error. The brief's builder finishes; here it hands in, and the lead
queues the check and the finish.
