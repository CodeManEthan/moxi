# Build report: stage B5, phone-band (cloud session)

Branch `claude/cloud-build-upp-b5`, started at `b297ffe2cc9d52bcaa0c392c40161df6f6942b09`.
Three of the five slices are built, each in one commit, each pushed with its tests green.
Slices 4 and 5 are left: this session's context passed the 250k mark after slice 3's
commit (see the Hand-in section).

| slice | commit | state |
|---|---|---|
| S1 the field, the two bools and ui's own (2.6) | `68e1a1aa6` | built |
| S2 the band and the desk line (3.2 without its foot, 3.5) | `a02ea41bb` | built |
| S3 no side panels on the gateway at any width (3.1) | `c2627bf13` | built |
| S4 the foot (3.2) | none | left |
| S5 signing out and the ended session (3.6) | none | left |

Every run below was made in this cloud sandbox (Linux, 4 cores, Chromium only), as a
non-root user, bounded with `timeout -s INT -k 30`, one pytest run at a time, at most
`-n 2`. Baseline at `b297ffe`: ui's plain suite 2299 passed, 16 skipped (200 s). No test
was red at any point of this build.

## Slice 1: the field, the two bools and ui's own

Commit `68e1a1aa6`, "ui: say on each module's row whether its page is a paired phone's".

**Built**
- `snapshot.py`: `_phone_needs` keeps a page component's `phone_needs` as a list of module
  names (deduplicated, in order); any other value, or a wrong name in it, reads as None;
  a component that is not the page carries None. `_phone_reads(export)` (mounted, passes
  `gateway_problem`, has a gateway read that is no stream) and `_phone_facts` give each
  row of `modules_value` `has_phone_page` and `has_phone_acts` (the latter through
  `acts_of` over its own export and each named module's).
- `page.py`: `_COMPONENT` gains `phone_needs` (nullable list), `_MODULE` gains the two
  bools, all unmarked. `module.py`: ui's page says `"phone_needs": []`.
- `README.md` ("A module's page in the band"), `CHANGELOG.md`.

**Tests** (`tests/test_snapshot.py`): `test_a_page_keeps_the_modules_its_phone_screen_needs_and_a_wrong_value_reads_as_none`,
`test_a_page_is_the_phones_when_it_says_so_and_the_gateway_reads_it`,
`test_a_phone_page_needs_a_read_of_every_module_it_names`,
`test_a_phone_page_has_acts_when_it_or_a_module_it_names_has_one_the_gateway_reaches`,
`test_a_page_that_is_not_placed_is_no_phone_page`,
`test_uis_own_row_says_home_and_the_modules_page_are_the_phones` (ui's real export);
`phone_needs` added to the shape test's set.

**Runs**: `test_snapshot.py` 123 passed, 1 skipped; ui's whole plain suite
(`uv run --locked python -m pytest packages/ui -n 2 -q`) 2305 passed, 16 skipped, 200 s;
`moxi-dev check --only names packages/ui` exit 0; ruff clean on the four files.

**Next slice must know**: the shell reads only the two bools; `client.ts`'s published
`ComponentInfo` is unchanged (the shell's own `ModuleRow` carries `has_phone_page`).

## Slice 2: the band and the desk line

Commit `a02ea41bb`, "ui: keep the phone's band to the pages it reads, and say where the
rest open".

**Built**
- `web/src/shell.ts`: `PanelModule.hasPhonePage`; `bandEntries(modules, phone)` keeps on
  the phone only the pages whose row says it, Home and Modules by ui's own row;
  `band_unless`, groups and order unchanged, an emptied group drawn not at all (as
  `renderBand` already did). `deskLine(title)` and `atDeskOnly(phone, item)`; `drawPanel`
  on the phone leaves such a page unplaced and draws `.moxi-desk`: `<p data-line="desk">`
  with `<title> opens at the desk, on the computer's Moxi page.` and a `Home` link in a
  bar, as Settings' address does; the top line names the page and the reads-only line
  stands. `panelSignature` counts `hasPhonePage`, so a row that changes it redraws.
- `web/src/client.ts`: the row's `has_phone_page` handed to the shell. `web/shell.css`:
  the desk line's bar and link.
- Built by `npm run build` at the root: `src/moxi_ui/web/client.js`, `shell.css`,
  `build-stamp.txt` (no other package's built file changed; `npm run check` matches).
- `src/moxi_ui/testing/browser.py`: the render kit's `_open_page` takes the shell's desk
  line in place of a module's page (so a render test can show it).
- `tests/fixture/moxi_fixture/module.py`: the fixture's page says `phone_needs: []`, so
  the existing gateway tests still place it on the phone.
- `README.md`, `CHANGELOG.md`.

**Tests**
- `web/test/shell.test.mjs`: "on the phone the band keeps only the phone's pages, in the
  desk's groups and order", "on the phone the small install's band is Home and Modules,
  and an emptied group leaves none", "on the phone a placed page that isn't the phone's
  gets the desk line, and nothing else does", "a module's row that comes to say its page
  is the phone's, or no longer, changes the panel".
- `tests/test_browser_phone_band.py` (new, browser), through a real gateway and bridge:
  `test_the_full_installs_phone_band_is_home_sessions_services_and_modules` [360, 400],
  `test_without_turns_the_phone_band_has_no_sessions` [360, 400],
  `test_the_small_installs_phone_band_is_home_and_modules` [360, 400] (core and ui alone),
  `test_a_page_the_phone_does_not_read_shows_the_desk_line_and_the_way_home` [360, 400]
  (`/m/usage/`: line, top line, reads line, no `page.js` fetched, Home link),
  `test_the_phones_own_pages_show_no_desk_line` [360, 400]; each with the width check
  and no policy error. Desk: `test_the_desk_keeps_its_band_and_places_a_page_the_phone_does_not_read`.
  Render (`render`, `ui_render` on a desk shell whose documents are marked as the
  gateway's): `test_the_phones_band_cuts_off_no_text`, `test_the_desk_line_cuts_off_no_text`.

**Runs**: the new file 13 passed (28 s); ui's whole browser suite (`-m browser`, one part)
625 passed, 9 skipped, 899 s; after the `panelSignature` change (code changed, so run
again) `test_browser_phone_band.py`, `test_browser_gateway.py`, `test_browser_shell.py`
67 passed, 2 skipped; ui's whole plain suite 2306 passed, 15 skipped, 199 s; web node
tests 627 passed; `npm run check` match; names exit 0; ruff clean.

**Next slice must know**: the band's foot goes after the groups in `renderBand`.

## Slice 3: no side panels on the gateway

Commit `c2627bf13`, "ui: mount no side panel on the phone at any width".

**Built**: `shell.ts` mounts `mountPanels` only off the gateway; on it the sides are
`NO_SIDES` (nothing to seat or draw), so no `SENDERS_EVENT` listener answers Home, which
then counts for itself (`detail.count ?? countOf(senders)`), as with no shell. Built
output again; `README.md`, `CHANGELOG.md`.

**Tests** (`test_browser_phone_band.py`):
`test_a_wide_phone_page_has_no_side_panel_and_home_counts_for_itself` [1024, 1440]
(no `data-panels`, no toggle, side or held host, on Home, after Services and back),
`test_the_desk_keeps_its_side_panels_on_home` (1440 px, full install).

**Runs**: `test_browser_phone_band.py`, `test_browser_panels.py`, `test_browser_home.py`,
`test_browser_gateway.py` 144 passed, 2 skipped, 181 s; `test_web.py` 15 passed; node
628 passed; `npm run check` match; ruff clean.

## Hand-in checks

At `c2627bf13`: `uv run --locked moxi-dev check --static` exit 0 (184 s; refs, names, ruff,
release, pronouns, machine, times, reads, starts pass); `uv run --locked moxi-dev check
--only lint packages/ui` exit 0 (deptry clean). ui's whole plain suite last ran at slice 2
(slice 3 changed only web sources, built output and a browser test file); ui's whole
browser suite ran once, at slice 2, before its `panelSignature` change, with the files
that change touches run again after it.

## Decisions the design left open

1. **On the phone Home and Modules follow ui's own row**, as 3.2 says: a row that says no
   (or no modules value at all) leaves the phone's band empty. Weight: minor; forecloses
   nothing.
2. **The desk line is for modules other than ui.** ui's own page on the phone is Home and
   Modules; if ui's row said no, Home would draw a desk line whose link is Home itself.
   A module with no placed page, or one not working, keeps today's messages. Weight: minor.
3. **`phone_needs` is deduplicated, and a page may name its own module** (it counts once).
   Weight: minor.
4. **The render kit's `_open_page` accepts `.moxi-desk`** in place of `moxi-<module>-page`,
   so the desk line has a render test; this changes ui's testing kit (same package).
   Weight: minor. A shot run of `test_the_phones_band_cuts_off_no_text` opens its own
   context, so its picture shows the band as `check_clipped` toggles it.
5. **The shell's `panelSignature` counts `hasPhonePage`**: not asked by the design, but a
   module installed or removed while a page is open would otherwise leave a stale desk
   line or a page the phone can't read. Weight: minor.
6. Module-shaping skill is not in this sandbox: from `CONTRIBUTING.md`, no new public name
   in the core; ui's public additions are the Modules value's `phone_needs`,
   `has_phone_page`, `has_phone_acts` (unmarked, as 2.6 says) and the shell's exported
   helpers `deskLine` and `atDeskOnly`. No switch, no deploy step, no operator question.

## The cloud session

- **The notes copy**: `/home/user/moxi-notes`, beside the checkout; 749 MB, 36080 files
  (`.git` left out); its clone time is not known to this session. Read:
  `notes/designs/ui-page-phone/cloud-prompt-b5.md`, `brief-b5-build-1.md`, `note-b5.md`,
  `design.md` (sections 1, 2.4 to 2.6, 3.1, 3.2, 3.5, 3.6, 5, 7 and B5's data entry),
  `base-b5-1.md` (its commission and headings: it is the commission with the design),
  `b1-build.md` (slices 4 and 5, the decisions), `b4-build.md` (slices 1 and 2),
  `lead-notes.md` (lines naming B5). No file the brief or design names was missing for
  what was built; the drawing (`~/crafts/moxi-ui/pages/phone/`) is not in the copy, as
  expected, so sizes not in the design were taken from the existing shell styles.
- **Not done here that the lead's computer does**: the rounds commands (claim, next,
  check, merge-target, finish, switch); Windows (mini-2) and macOS (mac-1) runs; the
  commit step's `moxi repo rules` and its Commit-Check trailer (commits carry `[skip ci]`
  instead); the skills (module-shaping, commit); Firefox and WebKit runs; a render set.
- **Installed or worked around**: uv's native-tls config, a `checker` user, uv and the CA
  bundle copied, tini (about 1 min together); Playwright asks for Chromium 1248, linked to
  the preinstalled 1243 (under 1 min); `npm ci` at the root for the web build (under 1
  min). Every `uv run` reinstalls the workspace packages after a `chown` (seconds).
- **Times (UTC, 2026-12-30)**: first command 02:33:54; last push (this report) about
  03:23. Test and check runs took about 32 min of the wall time (baseline 3.5,
  plain suites 7, browser runs 20, the rest small).
- **Token count** (this session's transcript, summed once per message id, taken at
  03:16): input 296, cache read 28,151,272, cache creation 255,964, output 89,657, 156
  requests. The context passed 250k (286k at that point), which ended the build after
  slice 3.

## Hand-in

state: left
left: S4 the foot (3.2): `This phone is <name>` read once from `/gw/phone` at boot, and `Sign out` as the band's last stop; S5 signing out and the ended session (3.6)
owed: Windows run of ui's plain and browser suites: `uv run --locked python -m pytest packages/ui -n 2 -q` and `uv run --locked python -m pytest packages/ui/tests -m browser -n 2 -q` on mini-2
owed: macOS run of the same two commands on mac-1
owed: Firefox and WebKit runs of `packages/ui/tests/test_browser_phone_band.py` (`--ui-browser firefox` / `webkit` as the suite takes them)
owed: a picture set for `packages/ui/tests/test_browser_phone_band.py` (new file): `uv run --locked python -m pytest packages/ui/tests/test_browser_phone_band.py -m render --ui-shots <dir>`
owed: `moxi rounds check moxi/ui-page-phone B5 --wait` by the lead or the queue

Slices S1 to S3 are built and pushed in `68e1a1aa6`, `a02ea41bb` and `c2627bf13` on
`claude/cloud-build-upp-b5`; nothing of S4 or S5 is in the tree or committed. A fresh
builder goes on from `c2627bf13` with S4. Notes for it, from a draft this session made and
did not commit: the foot fits in `renderBand` after the groups (`band.replaceChildren(...groups,
foot)` on the gateway); `bandTab` needs no new argument if the Tab handler's stops are
`band.querySelectorAll("a, button")`, Sign out being the last and Settings hidden on the
phone; the name reads well through `fetched` with the key, and a `phoneLine` name is
already planned for B6, so the foot's helper wants another name (`phoneFoot`). For S5 a
shared `isSessionEnded(phone, {status, empty, marked, sent, stored})` in `push.ts` can
serve `fetched`, `upload` and `fetchOpener` (the opener puts `ended` on its ending, and
the leader signs out on `ending.ended ?? status === 403`); the router's header is
`Moxi-Refused`, to be tied to `gateway.router.REFUSED_HEADER` by a test reading
`web/src/push.ts`; the shell's `beforeunload` must let `location.replace` pass while a page
holds. No question for the operator. No switch or deploy step.
