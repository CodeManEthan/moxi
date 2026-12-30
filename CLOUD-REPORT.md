# S4 and S5, on the lead's computer (here: the second cloud build)

Branch `claude/cloud-build-upp-b5-build-2`, started from `9cae64991` (the first cloud
builder's tip, the same files as `efd3439260`). This session built S4 and S5 of B5, each
in one commit, and mended one fault from slice 3 in a commit of its own.

| slice | commit | state |
|---|---|---|
| S4 the foot (3.2) | `d266f0d70` | built |
| S5 signing out and the ended session (3.6) | `5b09b3d6b` | built |
| slice 3 fault: the pins test still looked for side panels on the gateway | `6b3854d47` | mended |

Every run below was made in this cloud sandbox (Linux, 4 cores, Chromium only), as a
non-root user, bounded with `timeout -s INT -k 30`, one pytest run at a time, at most
`-n 2`. Baseline at `9cae64991`: ui's plain suite 2306 passed, 15 skipped (208 s);
`test_browser_phone_band.py` 16 passed.

## S4: the foot

Commit `d266f0d70`, "ui: end the phone's band with its name and Sign out".

**Built**
- `web/src/shell.ts`: `phoneFoot(name)` (`This phone is <name>`, or null) and
  `phoneNameOf(status, data)` (a 200's `name`, trimmed; anything else, an unmarked 403
  among them, is null). `ShellDeps.phoneName()`. On the gateway `renderBand` puts the
  foot after the groups: `<div class="moxi-pages-foot">` with `<p data-line="phone">` when
  there is a name, then the `Sign out` button. The name is read once at boot. The Tab
  handler counts `a, button` in the band, so `Sign out` is the last stop and Tab from it
  closes the band (Settings is hidden on the phone; `bandTab` itself is unchanged). At the
  desk the band has no foot.
- `web/src/client.ts`: `phoneName` reads `GET /gw/phone` through `fetched` with the key.
- `web/shell.css`: the foot. The name is dim, and `Sign out` is in the accent at 600,
  since it is the band's one act (C21). At a phone's width the foot is a block under a
  1 px edge, 32 px lines. Wider (a tablet on the gateway), it sits at the band's end.
- Built by `npm run build`: `src/moxi_ui/web/client.js`, `shell.css`, `build-stamp.txt`.
- `README.md` ("The band of pages"), `CHANGELOG.md`.

**Tests**
- `web/test/shell.test.mjs`: "the phone's foot names the phone when /gw/phone gave a name,
  and is Sign out alone without one"; "on the phone Sign out is the band's last stop, and
  Tab from it closes the band".
- `tests/test_browser_phone_band.py`:
  `test_the_phones_band_ends_with_its_name_and_sign_out` [360, 400] (full install, real
  gateway; the name compared to `/gw/phone`'s, the foot the band's last child, width check,
  no policy error); `test_the_small_installs_foot_names_the_phone_too` [360, 400];
  `test_tab_walks_the_band_to_sign_out_and_from_it_closes_the_band`;
  `test_with_no_name_from_the_gateway_the_foot_is_sign_out_alone` (unmarked 403 from
  `/gw/phone`, on a desk shell marked as the gateway's, since the real gateway's worker
  answers before a Playwright route can); `test_the_desks_band_has_no_foot`; render:
  `test_the_phones_band_with_its_foot_cuts_off_no_text`.
- `tests/test_browser_gateway.py`: the Tab test is rewritten for the new last stop and
  renamed `test_on_the_phone_tab_from_the_bands_sign_out_closes_it_where_settings_is_hidden`
  (from the last name Tab goes to `Sign out`, and from it the band closes).

**Runs**: node 630 passed; `npm run check` match; `test_browser_phone_band.py` 24 passed;
`test_browser_shell.py`, `test_browser_gateway.py`, `test_browser_panels.py`,
`test_web.py` 121 passed, 2 skipped, 1 failed: the old Tab test, then rewritten, 3 of 3
Tab tests passed; names exit 0; ruff clean.

**Next slice must know**: in this commit `Sign out` has no handler yet. S5 wires it.

## S5: signing out and the ended session

Commit `5b09b3d6b`, "ui: on the phone, sign out, and leave a session that ended".

**Built**
- `web/src/push.ts`: `REFUSED_HEADER = "Moxi-Refused"`, `refusalMarked(headers)`, and the
  one rule `endsSession(phone, {status, empty, marked, sent, stored})`. A refusal of a key
  replaced since (`isOldKey`) never ends the session. Otherwise, on the phone, only a
  marked 403 ends it, and at the desk an empty 403 does, as before. `fetchOpener(key,
  phone)` puts `ended` on a status ending on the phone (true with no key). The `Leader`
  signs out on a 403 unless `ended === false`, so the desk's rule is unchanged. On the
  phone an unmarked 403 waits and opens again, as a failure does.
- `web/src/client.ts`: `fetched` (so `api`, `gatewayPost`, `confirm` and the name read)
  and `upload` both use `endsSession`. The push is opened with `fetchOpener(key, true)` on
  the gateway. `signOut()` posts `/api/signout` with the key and gives the status (0 for no
  answer). With no key it counts the session ended.
- `web/src/shell.ts`: `signOutLine(status, host)` and `signInPath(n)`. On 200 or 403
  `Sign out` goes to `/signin?n=<new>`. On any other answer the band stays open with
  `<p data-line="not-signed-out">`: `Not signed out: no answer from the computer.`,
  `Not signed out: Moxi on <host> has no address for phones right now.` (503) or
  `Not signed out: the computer answered <status>.`, and the focus stays on `Sign out`.
  On the gateway an ended session (`onSession(false)`) clears the panel and calls
  `location.replace(/signin?n=<new>)`. `beforeunload` lets that pass while a page holds.
  At the desk the notice and its rule are unchanged.
- Built: `client.js`, `build-stamp.txt`, and `sw.js` and `offline.js`, which bundle a
  piece of `push.ts` and so come out differently minified. No other package's built file
  or `tools/web/client.d.ts` changed (`npm run check` matches).
- `README.md` (Sign out's answers; the ended-session rule; `holdLeave`'s exception),
  `CHANGELOG.md`.

**Tests**
- `web/test/push.test.mjs`, the shared rule: "on the phone only a marked 403 of the key
  stored now ends the session; at the desk an empty 403 does" (one table: marked,
  unmarked empty, unmarked with a body, marked for a replaced key, marked for a removed
  key, 401, 200, 503, no answer); "the mark is the gateway's Moxi-Refused: session, read
  by its name"; "on the phone the stream's refusal says whether it ends the session, by
  the shared rule" (the same table through `fetchOpener` with a stubbed fetch, and no
  key); "a stream refusal that doesn't end the session waits and opens again, and doesn't
  sign out".
- `web/test/shell.test.mjs`: "Sign out goes to the sign-in page on 200 or 403, and
  otherwise says why not".
- `tests/test_gateway_redact.py`: `test_the_client_reads_the_mark_by_the_routers_name`.
  It reads `REFUSED_HEADER` and the value `refusalMarked` compares out of `web/src/push.ts`,
  checks them against the router's `REFUSED_HEADER` and the mark's value, and checks that
  the built `client.js` holds the name.
- `tests/test_browser_phone_band.py`:
  - `test_sign_out_reaches_the_sign_in_page`: real gateway, full install, 360 px.
  - `test_a_revoke_while_home_is_open_reaches_the_sign_in_page`: real gateway, 400 px. The
    desk's `/m/ui/api/gateway/revoke` runs while Home is open, and Home is gone after.
  - `test_on_the_phone_only_a_marked_refusal_of_the_key_stored_now_ends_the_session`:
    3 ways × 3 refusals. The ways are `api`, `upload` and the push stream; the refusals
    are unmarked, marked, and marked for a key replaced since. Only the marked one goes to
    `/signin`; with the others the page, the URL and the hidden notice stay. The push
    cases wait for the stream's second request, a state and not a time.
  - `test_an_ended_session_goes_to_sign_in_past_a_pages_hold`: `holdLeave` held, no
    dialog.
  - `test_sign_out_that_isnt_answered_keeps_the_band_open_and_says_why`: no answer, 503
    and 500.
  - `test_sign_out_answered_200_or_403_goes_to_sign_in`.
  - Render: `test_each_not_signed_out_line_cuts_off_no_text`, for the three lines.
  - The routed cases run on a desk shell marked as the gateway's, with no worker.
- The desk's own notice and rule: the existing
  `test_a_shell_refusal_of_the_key_shows_the_signed_out_notice` and
  `test_a_push_refusal_of_the_key_stored_now_shows_the_signed_out_notice`
  (`test_browser_shell.py`) pass unchanged. So do the desk's band and side panels
  (`test_the_desk_keeps_its_band_and_places_a_page_the_phone_does_not_read`,
  `test_the_desk_keeps_its_side_panels_on_home`).

**Runs**
- node 635 passed; `npm run check` match.
- `test_browser_phone_band.py` 44 passed.
- `test_browser_shell.py`, `test_browser_gateway.py`, `test_browser_push.py`,
  `test_browser_panels.py`, `test_browser_home.py` and `test_browser_phone_band.py`:
  213 passed, 2 skipped, 239 s.
- ui's whole plain suite: 2307 passed, 15 skipped, 195 s. Six `ResourceWarning`s
  surfaced by gc in `test_testing.py`, which nothing here touches. The baseline run showed
  none.
- `test_gateway_redact.py -k mark` 93 passed; names exit 0; ruff clean.

## Fault mended from slice 3

`test_browser_pins.py::test_on_the_phone_home_has_no_sides_at_390_and_the_gateway_only_reads_pins`
was red at `9cae64991` as well (checked: 1 failed). It opened a paired phone at 1280 px and
looked for `#moxi-side-left .moxi-pinned`, which 3.1 removes (no side panels on the gateway
at any width). The first builder's slice 3 runs did not include that file. Commit
`6b3854d47` rewrites it to the rule, as
`test_on_the_phone_home_has_no_sides_at_any_width_and_the_gateway_changes_no_pin`. At 1280
px the phone has no `data-panels`, no side, no Pinned section and no pin control, and the
kept pins are unchanged. The README's pins paragraph now says the phone shows no pins.
Runs: `test_browser_pins.py` 53 passed; ruff clean.

## Hand-in checks

At `5b09b3d6b` (before the pins fix): ui's whole browser suite, one part, 655 passed,
9 skipped, 1 failed (the pins test above), 905 s. After the fix, `test_browser_pins.py`
53 passed.

At `6b3854d47`:
- `uv run --locked moxi-dev check --static` exit 0 (183 s; tags, refs, names, ruff,
  release, pronouns, machine, times, reads, starts pass).
- `uv run --locked moxi-dev check --only lint packages/ui` exit 0 (deptry clean).
- `test_browser_phone_band.py`, the five repeats at `-n 2`: 44, 44, 44, 44 passed, then
  43 passed and 1 failed (57 s against about 43 s for the others). That run's output was
  cut to its last line, so which test failed is not known. Seven more runs, with failures
  printed, all passed 44 (12 runs, 1 failure). I did not guess at a cause or change
  anything for it. It is owed below as five repeats on the lead's computer.

## Decisions the design left open

1. **`<computer>` in the 503 line is `location.hostname`**, the address the phone uses, as
   the reach band names the computer. B2's computer name isn't on this branch. Weight:
   minor; it forecloses nothing, and B2's name can take its place.
2. **`Sign out` goes past a page's hold, as an ended session does.** It asks nothing
   first, since after the 200 nothing held can be sent. Weight: minor.
3. **On the phone the push stream's unmarked 403 waits and opens again**, with the same
   backoff as a failure; the design says only that the page stays. Weight: minor.
4. **On the phone the signed-out notice no longer shows**: an ended session goes straight
   to `/signin`, as 3.6 asks. The gateway's notice text and `Sign in` link are still set
   up, unused there. Weight: minor; B2/B3 can drop them.
5. **A `/gw/phone` name is trimmed, and an empty one is no name.** Weight: minor.
6. **S4's commit has `Sign out` with no handler**, so each slice tests on its own. S5's
   commit wires it. Weight: none once both land.
7. **The routed refusal proofs run on a desk shell marked as the gateway's.** On the real
   gateway its worker answers the page's fetches before a Playwright route can. Sign out,
   a revoke and the foot are proven on the real gateway. Weight: minor.
8. **Built outputs**: `sw.js` and `offline.js` changed too, being rebuilt over the changed
   `push.ts` (the design counts 3 built files). Weight: minor.
9. No module-shaping skill here. From `CONTRIBUTING.md`: nothing new in the core. ui's new
   exports are the shell's `phoneFoot`, `phoneNameOf`, `signOutLine`, `signInPath` and
   push's `REFUSED_HEADER`, `refusalMarked`, `endsSession`, `Refusal`, none of them in the
   published client types. No switch, no deploy step, no operator question.

Picture sets owed for changed browser test files: `tests/test_browser_phone_band.py`,
`tests/test_browser_gateway.py`, `tests/test_browser_pins.py`.

## The cloud session

- **The notes copy**: `/home/user/moxi-notes`, beside the checkout; 752 MB, 36263 files
  (`find -type f`, `.git` included); its clone time is not known to this session.
  - Read: `notes/designs/ui-page-phone/cloud-prompt-upp-b5-build-2.md`,
    `cloud-brief-upp-b5-build-2.md`, `b5-build.md`, and `design.md` (sections 1, 2.1 to
    2.6, 3 whole, 5, 7 and the start of the data block).
  - Not read, though the brief names them: `lead-notes.md`, `b1-build.md`, `b4-build.md`
    and `design-records.md`. I relied on `b5-build.md`, the design and the code.
  - Named but not in the copy: the drawing `~/crafts/moxi-ui/pages/phone/` (its
    `notes.md` and `final-*.html`), named in `design.md`'s head. Sizes not in the design
    were taken from the shell's existing styles. I could go on without it.
  - Also named but not here: the lead's helper scripts `/home/jpluto/tmp/rl-checks/vm-suite.sh`
    and the others, and the comms messages the rulings cite. I went on from the brief's
    text.
- **Not done here that the lead's computer does**:
  - the rounds commands (claim, next, check, merge-target, finish, switch);
  - the Windows (mini-2) and macOS (mac-1) runs;
  - the commit step's `moxi repo rules` and its Commit-Check trailer (commits carry
    `[skip ci]` instead);
  - the skills (module-shaping, commit);
  - Firefox and WebKit runs, a render set, and a look at the pictures.
- **Installed or worked around**, about 3 min in all:
  - uv's native-tls config, a `checker` user, uv and the CA bundle copied, tini: about
    1 min;
  - Playwright asks for Chromium 1248, linked to the preinstalled 1243: under 1 min;
  - `npm ci` at the root: under 1 min.
  - This session's foreground commands end at 2 min, so long runs went to the background
    under `setsid` with logs in `/home/checker`, waited on in short sleeps.
- **Times (UTC, 2026-12-30)**: first command 04:53:12; last push (this report) about
  05:58. Test and check runs took about 48 min of the wall time, most of it while I worked:
  - baseline plain suite 3.5 min;
  - plain suite 3.3 min;
  - ui's whole browser suite 15 min;
  - other browser runs about 12 min;
  - repeats and reruns about 9 min;
  - static and lint about 3 min;
  - names checks about 2 min.
- **Token count** (this session's transcript, summed once per message id, taken at
  05:55:38): input 216, cache read 16,912,056, cache creation 171,362, output 58,848,
  115 requests.

## Hand-in

state: done
owed: Windows run of ui's plain and browser suites on mini-2: `uv run --locked python -m pytest packages/ui -n 2 -q` and `uv run --locked python -m pytest packages/ui/tests -m browser -n 2 -q`
owed: macOS run of the same two commands on mac-1
owed: Firefox and WebKit runs of the changed browser files: `uv run --locked python -m pytest packages/ui/tests/test_browser_phone_band.py packages/ui/tests/test_browser_gateway.py packages/ui/tests/test_browser_pins.py -m browser -n 2 --ui-browser firefox` and the same with `--ui-browser webkit`
owed: a picture set for `test_browser_phone_band.py`, `test_browser_gateway.py` and `test_browser_pins.py`: `uv run --locked python -m pytest packages/ui/tests/test_browser_phone_band.py packages/ui/tests/test_browser_gateway.py packages/ui/tests/test_browser_pins.py -m render --ui-shots <dir>`, and a look at the foot, the desk line and the three "Not signed out" lines in it
owed: five repeats of `test_browser_phone_band.py` on the lead's computer, since one of twelve runs here failed with its name unseen: `uv run --locked python -m pytest packages/ui/tests/test_browser_phone_band.py -m browser -n 2 -q` five times
owed: `moxi rounds check moxi/ui-page-phone B5 --wait` by the lead or the queue

All five slices of B5 are built: S1 to S3 by the first cloud builder (`68e1a1aa6`,
`a02ea41bb`, `c2627bf13`) and S4 and S5 here (`d266f0d70`, `5b09b3d6b`), with the slice 3
test fault mended in `6b3854d47`. All of it is on `claude/cloud-build-upp-b5-build-2`, and
nothing is uncommitted. The done-when holds in Chromium here:
- a full install's band is Home, Sessions, Services, Modules, and without turns it has no
  Sessions;
- `/m/usage/` shows the desk line;
- Sign out and a revoke while Home is open both reach `/signin`;
- an unmarked 403 doesn't;
- a 1024 px phone page has no side panel.

No question for the operator. No switch, no deploy step.
