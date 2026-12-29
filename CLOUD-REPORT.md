# B2 build report: phone gate pages (cloud session)

The stage's three slices are built, tested and pushed on `claude/cloud-build-upp-b2`.
The base is `793369dd1c802ffcb6672ac7ac750dce69ff4c7e`, with no commit of this build on it
before this session. One package changes: ui.

Machine for every run below: the cloud sandbox (Linux, 4 cores, Chromium 159 from
`/opt/pw-browsers`, Python 3.12, Node 22), tests run as the user `checker` under `tini`
and `timeout`.

## S1: the frame and the computer's name

Commit `01870b466`, "ui: give the phone's gate pages their frame, theme colour and words
for any status".

What it built:
- `web/src/gateway-page.ts`: the gate pages' sheet, re-set to the drawing. It has the top
  line (`.top`: `Moxi` as text, the plain name dim), one column `min(400px, 100% - 32px)`,
  heavy (`strong`, 600), plain (`.say`) and dim (`.dim`) lines, the field and buttons at
  46 px, the accent only on `button.go` (text in `on-accent`), and a plain button in
  `border-strong`. It adds `frame(main, name)`, which draws the top line and sets the
  title `<name> - Moxi`. It adds `paragraph`/`show`, which draw a line list and keep
  `Settings › ui › Pair a phone` on one line (`.place`, nowrap; the policy forbids inline
  style).
- `web/src/gate-model.ts` (new): the pages' words as lines with a weight. `computer(host)`
  gives a `.ts.net` name's first label and any other host whole. `statusLines(status,
  host)` gives the 503, no-answer and any-other-status lines. No answer text reaches a
  page, because `errorText` is gone.
- `web/pair.html`, `web/signin.html`: no `h1`, titles `Pair this phone - Moxi` and
  `Sign in - Moxi`, and a `<!-- theme-color -->` line. `web/gen.mjs` now writes both pages
  (`GATE_PAGES`, `gatePage`), with one `theme-color` meta per scheme from the default
  theme's `bg`. `web/build.json` no longer copies them.
- `src/moxi_ui/document.py`: `theme_bg(name)` and `theme_metas(mode, name)`, read from
  the built `theme.css`. `src/moxi_ui/gateway/router.py`: `document()` puts the metas of
  the theme it is rendered in into the head: one per scheme for `system`, one with no
  `media` when the mode is forced. The desk document is unchanged.
- `src/moxi_ui/testing/phone.py`: `pair_page` waits for the new title, and its signature
  is unchanged. `gateway_shell` merges a caller's `leave_out` with the tunnel module, so
  a test can start the small install.
- README (gateway section) and CHANGELOG.

Tests:
- `tests/test_browser_gate_pages.py` (new): `test_each_gate_page_has_the_top_line_its_plain_name_one_column_and_a_theme_colour_per_scheme` (360, 400), `test_the_one_button_is_in_the_accent_and_the_dark_scheme_takes_the_dark_colours`, `test_no_answer_a_503_and_another_status_say_their_lines_and_the_button_stays` (0, 500, 503). Each runs on the full install (fixture module) and the small one (core and ui), with no console or policy error, and runs `check_clipped` at the width.
- `tests/test_gateway_pages.py`: `test_the_pages_are_titled_by_their_plain_name_have_no_heading_and_carry_the_default_themes_colour`.
- `tests/test_gateway_pwa.py`: `test_the_gateways_document_carries_the_theme_colour_of_the_theme_it_is_rendered_in` (every theme, each mode; the desk document has none).
- `web/test/passkey.test.mjs`: the computer's name, the status lines, `gatePage`, and the sheet's colours (`border-strong`, `on-accent` added).
- `tests/test_browser_gateway.py`: titles updated.

Runs: gate pages browser 12 passed; `test_browser_gateway.py` 22 passed, 2 skipped (the
socket tests, as at base); `test_gateway_pages.py`, `test_gateway_pwa.py`, `test_web.py`
(node suite included) and `test_gateway_phone.py` 43 passed. Checks: `moxi-dev check
--only` names, refs, ruff, pronouns, machine, times and starts all clean; `npm run check`
says types and built files match.

For the next slice: words go in `gate-model.ts` as `Line`s. A page draws them with `show`.
`say-box` is the class of a screen's sentence block, and `lines` with `role=status` is the
status box under the button.

## S2: pairing (4.1)

Commit `54e3db537`, "ui: check a phone's pairing link before a name is typed".

What it built:
- `web/src/pair.ts`, rewritten. It takes the code from the fragment, drops it from the
  address, and calls `POST /api/pair/check`. With no code, or `live: false`, it shows the
  expired screen (`PAIR_EXPIRED`) before a name is typed. No answer or another status
  leaves it to begin. Screen 1 (`pairStart`) has the computer's sentence, the name field
  as filled before, `Continue` in the accent, and the two dim lines. "unlock" replaces
  the drawing's "fingerprint". Screen 2 (`pairSecond`) says `The link is good. Name:
  <name>.`, then `Create a passkey` with its dim line, or, with no platform passkey, the
  no-passkey sentence, `Pair without a passkey` and its dim line. Finish signs in and
  opens Home.
- `web/src/gate-model.ts`: `pairRefusal(step, status, host)` returns `{lines, ends}` for
  every row of the table. Begin 403 gives the expired screen. Begin 400 gives the name
  rule. Finish 403 and finish 409 give their words and end the pairing with no button.
  Everything else gives `statusLines`, and the button stays. There is also `NAME_EMPTY`.
  Storage refused and a prompt that threw keep today's words.

Tests, all in `tests/test_browser_gate_pages.py`, full and small install:
- `test_a_spent_link_shows_the_expired_screen_before_a_name_is_typed` (360, 400): the check spends nothing (a second open still asks for the name); the spent link, `/pair` with no code and a reload each show the expired screen with no field and no button; the code leaves the address.
- `test_a_link_spent_after_its_check_shows_the_expired_screen_at_continue` (begin 403)
- `test_a_check_with_no_answer_or_another_status_leaves_it_to_begin` (0, 500)
- `test_an_empty_name_and_a_refused_name_keep_the_field_and_continue` (empty, begin 400)
- `test_a_begin_with_no_answer_a_503_or_another_status_keeps_continue` (0, 500, 503)
- `test_without_a_platform_passkey_the_second_step_pairs_without_one_and_opens_home` (360, 400)
- `test_with_a_platform_passkey_the_second_step_makes_one_and_opens_home` (360, 400; CDP virtual authenticator)
- `test_a_passkey_prompt_that_threw_says_todays_words_and_keeps_the_button`
- `test_a_finish_refused_or_over_twenty_phones_ends_on_its_words_with_no_button` (403, 409)
- `test_a_finish_with_no_answer_keeps_its_button_and_one_with_no_key_says_todays_words`
- `web/test/passkey.test.mjs`: every screen's words and every row of `pairRefusal`.

The page's own route plays the answers a gateway doesn't give on cue: a status, no answer,
finish 403 and 409, and a 200 with no key. The contexts block service workers, so a
route sees every request.

Runs: gate pages browser 46 passed, then with `test_browser_gateway.py` 68 passed and 2
skipped. `services/tests/test_browser_phone.py`, which uses `pair_page`, gave 25 passed.
Node `passkey.test.mjs` 13 passed. The same checks are clean, and `npm run check` matches.

For the next slice: `ended(lines)` (whole screen, no button) and `box()` are the pattern;
`SHOWN` marks are not used by pairing.

## S3: sign-in (4.2)

Commit `b22ca0f49`, "ui: tell a removed phone on its sign-in page, before any tap".

What it built:
- `web/src/signin.ts`, rewritten. Begin runs as the page loads. If `ended` is
  `"removed"`, the page shows `removed(host)` with no button before any tap. Finish's
  `reason: "removed"` shows the same screen. Before either shows it, the page marks its
  history entry with `moxi-removed`, and a load of a marked entry ignores `ended`. So a
  reload offers the sign-in again, as the table asks. Otherwise the page shows the
  signed-out screen (`signedOut`). It has the computer's sentence, `Sign in with a
  passkey` in the accent, and the 7 days / 12 hours line and the paired-without line.
  Any other finish 403 shows the refused screen (`SIGNIN_REFUSED`), whose plain `Try
  again` fetches a new challenge and runs the prompt. A browser with no
  `PublicKeyCredential` shows `NO_PASSKEYS` with no button. A prompt that threw, storage
  refused, and an unreadable 200 keep today's words. Other statuses give `statusLines`,
  and the button stays.
- README and CHANGELOG.

Tests, in `tests/test_browser_gate_pages.py`, full and small install:
- `test_a_signed_out_phone_sees_the_sign_in_with_one_button` (360, 400)
- `test_a_revoked_phones_sign_in_page_shows_the_removed_screen_with_no_tap` (360, 400): it pairs, is revoked at the desk, opens `/signin`, and sees the removed screen with one begin and no tap; a reload shows the sign-in.
- `test_a_removed_passkey_shows_the_removed_screen_from_finishs_reason`: it pairs with a passkey and is revoked; with no cookie the tap's finish says `removed`.
- `test_a_refused_passkey_shows_try_again_which_prompts_with_a_new_challenge`: Try again is plain, and it fetches a new challenge and signs in.
- `test_a_browser_with_no_passkeys_says_so_and_the_pair_again_line_with_no_button`
- `test_a_prompt_that_threw_and_a_browser_that_keeps_nothing_say_todays_words`
- `test_a_finish_with_no_answer_a_503_or_another_status_keeps_the_button` (0, 500, 503)
- `web/test/passkey.test.mjs`: each sign-in screen's words.

Runs: gate pages browser 68 passed; `test_browser_gateway.py` 22 passed, 2 skipped; node
14 passed. Checks are clean and `npm run check` matches.

### The fix after the hand-in runs

Commit `c6f10f0fe`, "ui: hold the gate pages' borders and a revoked phone's sign-in to
what they draw now". The whole browser run found two problems.
- `test_browser_borders.py::test_gateway_page_borders` (light and dark) pinned the old
  sheet: the field in `border`, and every button in the accent. It now reads the field
  and a plain button in `border-strong`, and `button.go` in the accent. 18 passed.
- `test_a_revoked_phones_sign_in_page_shows_the_removed_screen_with_no_tap` failed in 6
  of 20 runs of the whole file. The cause: the signed-in shell page the revoke ended was
  still open, and its refused requests reached the console list. The test now leaves
  that page (`about:blank`) and clears the list before it opens `/signin`. It was never
  the sign-in page.

## Whole suites and checks before hand-in

All runs below were on the tip before the fix commit, unless the line says otherwise.
- ui, everything but browser tests (`-n 2`): 2290 passed, 15 skipped (195 s).
- ui browser tests in Chromium, in parts: borders, box, confirm, fetch_read and harness
  gave 42 passed and 2 failed (the borders test above; passed after the fix). home,
  home_facts, kinds, kit and meter gave 107 passed. modules, panels, pins, place and
  popover gave 162 passed. push, rail, reading and row gave 63 passed. settings and
  settings_timed gave 79 passed. shell, shots, squat, tabs and toggle gave 67 passed and
  7 skipped. testing and testing_first_load gave 68 passed. The gateway part ran as
  above: 22 passed, 2 skipped.
- Five repeats of `test_browser_gate_pages.py` at `-n 2`. Before the fix they gave 1, 1,
  2, 2 and 0 failures, all in the revoke test above. After the fix all five gave 68
  passed.
- `moxi-dev check --static`: exit 0. Every step run passed (tags, refs, names, ruff,
  release, pronouns, machine, times, reads, starts).
- `moxi-dev check --only lint packages/ui`: exit 0. Both contracts were kept and deptry
  found no issue.
- A red test at base: none of mine. The first base run of the ui suite showed 2 node
  failures, because it ran while I was editing `passkey.ts`. The node suite at the base
  commit, run alone, gave 624 passed, 0 failed.

## Decisions the design left open

1. **The words live in a new `gate-model.ts`.** They are not in `passkey.ts`, and the old
   `pairRefusal`, `signinRefusal`, `errorText` and `PAIR_AGAIN` left `passkey.ts`.
   Removing them still shifted esbuild's minified names in `client.js`, which imports
   `freshN` from `passkey.ts`. So `client.js` is rebuilt, and the built set is 8 files
   (`client.js` beside the design's 7), with no change in behaviour. Weight: minor.
   Forecloses nothing.
2. **The file count is over the design's estimate.** It is 27 files, 8 of them built, so
   19 by hand against the design's 11. The extra are the words module, the new browser
   test file, `build.json`, `document.py`, the testing kit, `test_browser_borders.py`,
   and the separate node, pages and PWA test edits. Weight: notable for the cap's
   accounting, which the lead keeps. Forecloses nothing.
3. **The gate pages' `theme-color`** comes from the build. `gen.mjs` writes `pair.html`
   and `signin.html` from their sources, rather than copying them, so the colour comes
   from `tokens.json` and not from a hex value typed into a page. B3 can do the same for
   `offline.html`. Weight: minor.
4. **The shell document's colours** are read by Python from the built `theme.css`
   (`document.theme_bg`), since `tokens.json` isn't shipped. If the theme file can't be
   read, the document gets no meta. Weight: minor.
5. **"The computer answered <status>." is heavy**, as the reason line is in the other two
   cases. Weight: minor.
6. **Finish 403 and finish 409 end the pairing with no button.** The table gives their
   words and the pairing state is spent. Weight: minor. A button could be added later.
7. **A reload of the removed screen offers sign-in again** through a history-state mark.
   Clear-Site-Data leaves the cookie, so begin would say `removed` again on every
   reload. Weight: medium. Forecloses nothing: the mark lives only in that history entry.
8. **The no-passkeys screen comes after begin**, so a removed phone with no passkeys sees
   the removed screen. Its sentence is heavy, and "the pair-again line" is the signed-out
   screen's `Paired without a passkey? Pair again at the desk: Settings › ui › Pair a
   phone.` Weight: minor.
9. **The progress lines are dropped** ("Checking the pairing code…", "Pairing…",
   "Signing in…"). They are not in the drawing; the button is disabled while a step
   runs. Weight: minor.
10. **Left for B3:** the `.problem` rule and the `error` colour stay in the sheet, unused
    by these pages, and so do the `h1` rule and the button-row spacing that the offline
    page still uses. `offline.html` is not touched.
11. **No `render`-marked shot of the gate pages.** `ui_render` takes only a page from
    `ui_contexts` (a shell page by module and route), not a gateway page reached through
    the phone bridge. Each new screen instead runs `check_clipped` at 360 and 400 px in
    its browser test. A shot needs the kit to learn gateway pages, which would be a
    second mechanism, so it is left (see Hand-in). Weight: medium for the picture set.

No question for the operator. No switch was added. No deploy step.

## The cloud session

- The notes copy was at `/home/user/moxi-notes`, beside `/home/user/moxi`. Size 742M,
  35,672 files outside `.git`. Its clone time can't be told: it was there at my first
  command.
- Files of it I read: `notes/designs/ui-page-phone/cloud-prompt-b2.md`,
  `brief-b2-build-1.md`, `note-b2.md`, `slices-b2.txt`, and `design.md` (§1, §2.1–2.3,
  §4 opening, 4.1, 4.2, §7 and the data block). In `design-records.md` I read the parts
  on the gate pages, `<computer>`, the theme metas and the file counts. In
  `lead-notes.md` I read the B2 lines (grep). From `drawing-gate-pages/` I read
  `notes.md` and the bodies and gate CSS of `final-pair`, `final-pair-passkey`,
  `final-pair-no-passkey`, `final-pair-expired`, `final-signin`,
  `final-signin-refused` and `final-revoked`.
- Not read: `base-b2-1.md`. The brief names it as its base, but it holds the same
  standing rules this brief repeats, and the cloud prompt overrides them here. No
  earlier stage's build report for this round (`b1-build.md` is the other round's B1;
  this round's B1 is in the base). No file I was sent to was missing.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
  - Windows (mini-2) and macOS (mac-1) runs;
  - Firefox and WebKit browser runs, a render set, and a look at rendered pictures;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: commits carry no
    trailers and end with `[skip ci]`;
  - the module-shaping skill: none here. Without it I read CONTRIBUTING.md and kept to
    it. The one public surface added is `document.theme_bg` and `theme_metas` (in
    `__all__`) and `gateway_shell`'s `leave_out`.
- What I installed or worked around:
  - uv's native TLS config, the `checker` user, uv and the CA bundle copied, tini from
    apt: under 1 minute.
  - Playwright wants revision 1248 and the sandbox has 1243. I symlinked
    `chromium-1248` and `chromium_headless_shell-1248` to the 1243 folders under
    `/home/checker/.cache/ms-playwright`: about 1 minute.
  - `gateway_shell` passes its own `leave_out`, so the small install needed the kit to
    merge one: part of S1.
  - A foreground command here ends at about 2 minutes, not 10. Long runs went into one
    detached script with a log (`/home/checker/handin.sh`): no cost beyond waiting.
- Times (UTC): first command 20:14:38. Last code push 21:23:04; this report's push
  follows it. Test and check runs took about 45 minutes of the roughly 70 minutes of
  wall time (the hand-in script alone ran 20:49 to 21:14).
- My token count, taken at 21:23:11 UTC from
  `/root/.claude/projects/-home-user/30f074fc-a975-526b-b812-ce0fc200d041.jsonl`, one
  record per message id: input_tokens 250, cache_read_input_tokens 22,738,809,
  cache_creation_input_tokens 230,246, output_tokens 91,243, requests 132.

## Hand-in

state: done
left: a render-marked shot of each new gate screen, for the picture set: `ui_render` takes no gateway page reached through the phone bridge, so the kit needs a way to shoot one first
owed: Windows run (mini-2): `uv run --locked python -m pytest packages/ui -n 2`, then `uv run --locked python -m pytest packages/ui/tests/test_browser_gate_pages.py packages/ui/tests/test_browser_gateway.py packages/ui/tests/test_browser_borders.py -m browser -n 2`
owed: macOS run (mac-1): the same two commands
owed: Firefox: `uv run --locked python -m pytest packages/ui/tests/test_browser_gate_pages.py packages/ui/tests/test_browser_gateway.py packages/ui/tests/test_browser_borders.py -m browser --ui-browser firefox -n 2`
owed: WebKit: the same with `--ui-browser webkit`
owed: the render set at the tip, and the build verification's comparison of each `final-*` screen in both themes
owed: the scoped check, `moxi rounds check moxi/ui-page-phone B2 --wait`, queued by the lead

All three slices are committed and pushed: S1 `01870b466`, S2 `54e3db537`, S3 `b22ca0f49`,
and the test fix `c6f10f0fe`. Nothing is uncommitted. The changed test files, for the
owed runs, are `tests/test_browser_gate_pages.py` (new), `tests/test_browser_gateway.py`,
`tests/test_browser_borders.py`, `tests/test_gateway_pages.py`, `tests/test_gateway_pwa.py`
and `web/test/passkey.test.mjs`. In Firefox and WebKit the passkey tests skip, as in
`test_browser_gateway.py`. The brief has the builder finish, but a builder here hands
in, and the lead queues the finish.
