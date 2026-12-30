# B28 build report: Run again on Home's Launches rows

Two slices on branch `claude/cloud-build-hd-b28`, base `4deba3e78` (the round's base
`793369dd` is an ancestor of it; no slice of this stage was on it). One package changed:
launcher. The machine was this cloud sandbox: Linux, 4 cores, Chromium only.

## S1: `again` on each row of /api/launches

Commit `c5351f2b3` (`launcher: say on each launch whether the reader may run it again`).

What it built:
- `pagehandlers.launch_row` gains a required `by` and adds `"again": made_again(row, by)`.
  `launches()` reads `first.actor()` once for the whole read and passes it to each row. So
  every page, the read by `?request=` and the `launches` topic (`gather_launches`, which
  calls `launches()`) carry the same value from the one rule.
- `page.py`: `LAUNCH` declares `again=Out("bool")`, so the page server keeps it in the
  route's answer and in the `/api/events` `launches` topic, which uses the same table. The
  comment over `LAUNCH` says what `again` means.
- No extra query. `made_again` reads `row.state`, `relaunch_of`, `resume_of`, `fork_of`,
  `actor` and `row.values` (`scratch`, `sources`). All of them are on the `LaunchRow` as
  `store.log`/`store.get` read it, so nothing was missing.

Tests, in `tests/test_page.py`, in a new section "again on the launch log":
- `test_each_launch_says_whether_the_reader_may_run_it_again_by_made_again`: true for the
  one launch that can run again. False for a failed, a relaunched, a resumed, a forked and
  a scratch launch, another user's, and one with no sources. Equal to `made_again` on each,
  and always a bool.
- `test_again_is_in_every_page_and_in_the_read_by_id`: two pages (`limit=3`, then `before=`)
  and each launch read by `?request=`.
- `test_the_launches_topic_carries_again_as_the_route_does`: `gather_launches()` rows. The
  `/api/events topic launches` declaration holds `again`, so the stream's cut keeps it.
- `test_again_costs_no_query_of_its_own_with_3_launches_or_300`: with the per-row run read
  stubbed, a page of 3 and a page of 300 take the same number of SELECTs.

Red at the base, green here. Each of the four fails on `KeyError: 'again'`: test_page.py:1362
(`again = {row["request_id"]: row["again"] …}`), the page test's first `row["again"]`, :1389
in the topic test, and :1415 in the query test. The query test is red at the base only
because the key is missing, not because of a query count.

Runs, all in this sandbox:
- `tests/test_page.py` whole: 114 passed.
- The launcher's whole non-browser suite at the S1 commit (`-n 2`): **14833 passed, 14
  skipped**, 595 s.
- ruff on the touched files: clean. `moxi-dev check --only names packages/launcher`: clean.

For the next slice: the row's field is `again` (bool). An older server sends none.

## S2: Run again on an ended row of Launches

Commit `090fc24d0` (`launcher: Run again on an ended row of Home's Launches list`).

What it built:
- `web/src/feed.ts`: `LaunchRow.again?: boolean`.
- `web/src/panel.ts`: `LaunchItem.again`, true only when the row's `again === true`. A
  missing value or a non-bool reads as false.
- `web/src/launches-model.ts`: `HomeLaunch.again`, the request id `Run again` opens the box
  on, else null. It comes from the new `againRequest(item)`: the row's `again`, and only
  when `stateWord` is `ended`. So a launch that is starting, ready, running, failed or of
  unknown run has none. The model doesn't repeat the server's rule: failed, command
  launches (they record no `sources`), relaunched, resumed, forked and scratch launches are
  false from `made_again`. The top comment says this.
- `web/src/launches.ts`: in `.act`, after `Resume` and before the pin, it draws
  `<a href=box/again/<request id> data-act="again" aria-label="Run again <name>">Run
  again</a>`. A plain press runs `navigate("ui", boxRoute("again", …))` with no page load. A
  press with a modifier key is left to the browser, for a new tab. This is the `#resume`
  pattern, as `#again`. The top comment and the CSS comment are updated.
- The built output is from `npm ci`, `npm run build` and `npm run check` (types and built
  files match): `launches.js`, `sessions.js` (it shares panel/feed) and `build-stamp.txt`.
- README: the **Past sessions** bullet, the part "The Launches section on Home" (what Run
  again is, the rule in words, its address, its accessible name, the press) and the
  `/api/launches` sentence (`again`; a row without it draws no link). CHANGELOG: one entry
  under Unreleased. No version or version floor changed.

Tests:
- Node, `web/test/launches.test.mjs`: `Run again shows only on an ended launch whose row
  says it can run again`. It covers ended and gone; `again` false, missing or not a bool;
  running (live or not), spawning, ready and unknown run; and both beside Resume and Resume
  alone. Red at the base: `SyntaxError: … does not provide an export named
  'againRequest'` at the file's import.
- Browser, `tests/test_browser_home_launches.py`, a new section "Run again". Its seeded rows
  are: both links, Run again alone (headless), Resume alone (another user's), and failed,
  relaunched and scratch rows with neither.
  - `test_run_again_stands_after_resume_on_an_ended_launch_that_can_run_again`: the order is
    resume then again, open or not; the href; the accessible name holds the name; failed,
    relaunched and scratch rows have none.
  - `test_a_press_on_run_again_opens_the_box_on_that_launch_and_posts_nothing`: the URL is
    `box/again/<id>`, `[data-box='again']` shows, there are no POSTs and no new launch row.
  - `test_both_links_and_a_long_name_fit_at_every_width[390|1280|1440|1920]`: a 120-character
    name with no space, on a row with both links and the pin. Every shown act is the top
    element at its middle. The name is shown whole, and `ui_width_check` passes (no sideways
    scroll).
  - `test_the_section_with_each_mix_of_resume_and_run_again_renders_whole`: marked `render`,
    with `ui_render(page, module="ui", route="#launches")`. Without `--ui-shots` that is the
    clipped-text check at 1280, 1440, 1920 and 390. The section had no render test before.
- Browser, `tests/test_browser_home_address.py`:
  `test_run_again_on_a_launches_row_opens_the_box_and_one_press_runs_that_launch`. It makes
  a real headless launch through the box, ends it, and presses Run again on its Launches
  row. The box shows its brief and nothing is posted. One press on `.go` posts the preview
  with that brief, `Started` shows, and the fake harness starts in the launch's folder.
- Red at the base, with the S2 source and built files stashed: **all 8 new browser tests
  failed**. In each, the `[data-act='again']` locator found nothing; the first is
  test_browser_home_launches.py:655 `expect(link).to_have_attribute("href", …)`. The 3 old
  Resume tests the `-k` also picked passed.

Runs, all in this sandbox:
- Node: `npm test` in packages/launcher/web: 728 passed.
- The launcher's whole browser suite in Chromium, `-m "browser or render" -n 2`, in three
  parts by file:
  - part 1, test_browser_agents … test_browser_home_launch: 256 passed, 914 s
  - part 2, …launch_names … recents: 177 passed, 645 s
  - part 3, …running … tools: 172 passed, 551 s
  - **605 passed in all**, the new tests included.
- After the last web rebuild (the stamp covers the Node test; the JS was byte-identical, by
  md5): `npm run check`, then the README and CHANGELOG readers (test_child_composed,
  test_declare_guard, test_keep_sorted) with test_page and test_page_state: 212 passed.
- `moxi-dev check --static`: exit 0.
- `moxi-dev check --only lint`: launcher passes (contracts kept, deptry clean). It **fails in
  moxi-dev**, which this build doesn't touch: `packages/moxi-dev/tests/test_kit.py:960:12:
  DEP001 '_wmi' imported but missing`, a Windows-only module deptry sees on Linux. It doesn't
  come from this change. It was not run at the base here.
- ruff on the touched Python files: clean. The names check: clean.

S2 changed no Python source, so the S1 non-browser run stands for it.

## Decisions the design left open

- **The pin at 390 px (a clash, for the lead).** The note says that at 390 px "both links
  and the pin can be pressed". The base's own CSS hides the pin at `max-width: 720px` (`.act
  moxi-ui-pin { display: none }`, from "launcher: Fit Home menus and phone launch rows"), and
  `test_browser_agents.py::test_the_phone_launches_row_fits_the_name_beside_resume` asserts
  that. I kept the base's rule. At 390 the width test asks that both links can be pressed
  and the pin is not drawn; at 1280 and up, all three can be pressed. Weight: small. It
  forecloses nothing: showing the pin narrow is one CSS line and that test's assert.
- **Resume's accessible name is left as it is.** Run again's name is `Run again <launch
  name>`, so two rows' Run again links never read the same, and it never reads like Resume.
  Point 5 of the note keeps Resume "as it is", so two rows' `Resume` links still both read
  `Resume`. Weight: small. It forecloses nothing.
- **No browser test for an older server's row.** The plan was to strip `again` from
  `/api/launches` with `page.route`. The `launches` topic's value comes through ui's stream
  and still carries it, so the test couldn't stand without going into ui's transport. The
  Node test covers a row with no `again` (no link). A row without `again` can't throw,
  because the model only compares it to `true`. Weight: small.
- **Two files beyond the note's list**: `web/src/feed.ts` and `web/src/panel.ts`, because the
  row and item types live there, plus `tests/test_browser_home_address.py`, because it has
  the fake harness that a real one-press run needs. That is 12 files besides the built
  output, under the 15 limit.
- No switch was added and no deploy step is needed.

## The cloud session

- **The notes copy:** at /home/user/moxi-notes, beside the moxi checkout. 744 MB, 35,783
  files without .git. The clone was in place before my first command, so I can't tell how
  long it took.
  - Read whole: `notes/designs/home-design/cloud-prompt-b28.md`, `brief-b28-build-1.md`,
    `note-b28.md`, `slices-b28.txt`.
  - Read in part: `design.md` (§4.3's table, §8's B28 entry, the B28 stage, R17 and E22), and
    `lead-notes.md` (its B28 line only, by grep).
  - Not read: the base brief `base-b28-1.md`, whose commission block is also inside the
    brief. Also the earlier stages' build reports (b24-build.md and others), because no slice
    of this stage was on the branch.
  - Named but not in the copy: the skills `module-shaping` and the commit skill (I followed
    CONTRIBUTING.md and the repo's git log instead), and `b28-build.md` (this file stands for
    it). Every `/home/jpluto/...` path in the brief is the lead's machine. `mockups-2/notes.md`
    is in the copy; I didn't need it.
- **What this session could not do:**
  - The `moxi rounds` commands (claim, next, check, merge-target, finish, switch): there is
    no round store here.
  - Runs on mini-2 (Windows) and mac-1 (macOS), and `moxi remote run`.
  - Firefox and WebKit runs, a render set (`--ui-shots`) and a look at its pictures.
  - The commit skill and `moxi repo rules` with its Commit-Check trailer. Commits here have
    no trailers and end in `[skip ci]`.
  - The module-shaping skill. Without it I decided: `again` is additive and optional on the
    page contract, with no new route, module or version.
- **Installs and workarounds:**
  - uv `native-tls` in /etc/uv/uv.toml, the user `checker`, uv and the CA bundle copied: about
    1 min.
  - tini from apt, in the background: about 1 min.
  - Chromium: Playwright wants revision 1248 and the image has 1243, so I symlinked
    `chromium-1248` and `chromium_headless_shell-1248` to the 1243 folders under
    /home/checker/.cache/ms-playwright. About 2 min, and every browser test ran on it.
  - Each `uv run --locked` reinstalls the 29 workspace packages. I didn't start one while a
    suite ran, and used the venv's ruff and moxi-dev directly instead: no cost.
  - A browser test that strips a field from a streamed topic was dropped, as said above:
    about 5 min.
  - This sandbox stops a foreground command after 2 minutes, so long runs went to the
    background with logs under /home/checker/logs.
- **Times (UTC):** first command 2026-12-29 23:02:15. Last push: the report commit at about
  00:14 on 2026-12-30. Test and check runs took about 60 of the roughly 72 minutes of wall
  time: Python suite 10, browser suite 35, base browser run 2.5, the checks 5, and smaller
  runs about 7.
- **Token count**, taken at 2026-12-30 00:12:19 UTC from
  /root/.claude/projects/-home-user/57075bdd-fbf5-552a-a0ea-e6a9e7ef412a.jsonl, once per
  message id:
  - input_tokens 248
  - cache_read_input_tokens 19,204,373
  - cache_creation_input_tokens 176,896
  - output_tokens 46,585
  - requests 131

## Hand-in

state: done
left: none
owed: macOS (mac-1): `uv run --locked python -m pytest packages/launcher/tests/test_page.py -q -n 2` and `uv run --locked python -m pytest packages/launcher/tests/test_browser_home_launches.py -m "browser or render" -q -n 2`, plus `node --test test/launches.test.mjs` in packages/launcher/web. test_browser_home_address.py runs on Linux only.
owed: Windows (mini-2, PowerShell): `uv run --locked python -m pytest packages/launcher/tests/test_page.py -q -n 2` and `node --test test/launches.test.mjs` in packages/launcher/web. Both changed browser files skip on win32.
owed: Firefox and WebKit: `uv run --locked python -m pytest packages/launcher/tests/test_browser_home_launches.py packages/launcher/tests/test_browser_home_address.py -m "browser or render" -n 2 --ui-browser firefox`, and the same with `--ui-browser webkit`.
owed: the render set for the new render test, and a look at its pictures: `uv run --locked python -m pytest packages/launcher/tests/test_browser_home_launches.py -m render -k resume_and_run_again --ui-shots <dir>`, light and dark at 390, 1280, 1440 and 1920.
owed: `moxi rounds check moxi/home-design B28 --wait` at the tip, by the lead or the queue. The builder doesn't run finish.
owed: a lead's call on the pin at 390 px (see the decisions).

Both slices are built and pushed: S1 in `c5351f2b3` and S2 in `090fc24d0`. Nothing of
either is left uncommitted. The lint failure in moxi-dev (`_wmi`, DEP001) doesn't come from
this build, but the queue's lint will show it if it is on main too.
