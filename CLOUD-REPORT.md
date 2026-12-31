# Fix pass (fxui4-b1-f1)

Branch `claude/cloud-build-fxui4-b1-f1`, started at `cf921e401c` (the first builder's tip of
`claude/cloud-build-fxui4-b1`, the same files as `32e4e38b0a`). Built in a cloud session in
place of the lead's computer. One slice: L11 and L12 of `lead-finding-b1-webkit.md`.

- Merge: none. The lead's note says this fix takes no merge, and main was neither fetched nor
  merged.
- Fix commit: `022dc0727` "ui: the focus checks after a mouse press hold what WebKit on macOS
  does". New tip (with this report): the commit after it, `cloud report [skip ci]`.
- Citations moved: none. No page file and no changelog line: the kit's README names none of its
  testing helpers.

## L11 (major): fixed in the tests; WebKit on macOS proof owed

What I read: `pinned.ts` `#take`/`#focusNeighbour` and the six tests. A mouse press in WebKit on
macOS leaves the focus on the nearest focusable element around the button: the fixture's
`li.row[data-key]`, or the pinned list's `li.moxi-pinned-row`, which is `row.item`. No product
code changes.

- `moxi_ui/testing/browser.py`, beside `tab`:
  - `webkit_on_macos(page)`. `_focus_keys` now uses it.
  - `expect_focused(locator, *, pressed_in=None, wait_ms=WAIT_MS)`. It waits until the page's
    focus, followed through each shadow root, is on the locator's element. It does not ask for
    `document.hasFocus()`. With `pressed_in` (the row around the pressed button), WebKit on
    macOS checks two things: that the control is attached, and that the focus is exactly on
    `pressed_in`. Every other engine checks that the focus is on the button. The docstring says
    what WebKit does.
  - The tests' own `_expect_focused` in `test_browser_pins.py` is gone. Both files call the kit's
    helper.
- The six checks, one by one:
  - **`test_pin_and_unpin_with_the_mouse`**: after a press on Pin, and after a press on Unpin. Both
    are a focus the press leaves, so both use `pressed_in=` the `li[data-key="r1"]` row.
  - **`test_while_its_request_is_out_…`**: the focus after the press uses `pressed_in=` the r2 row.
    The test's next step, Enter, has to reach the control. In WebKit on macOS it would reach the
    row, so the test calls `pin.focus()` first. Where the press already focused the button, that
    call changes nothing. The check after the answer then stays exact in every engine.
  - **`test_a_refusal_shows_its_words_in_a_toast`**: a focus the press leaves, so it uses
    `pressed_in=` the r1 row.
  - **`test_order_by_keys_and_by_dragging_…`**: the check after `.focus()` and Alt+ArrowUp stays
    exact. After a press on Unpin the page passes the focus to the neighbour (`#focusNeighbour`):
    - **What WebKit does here:** a press leaves the focus on the removed row's `li`, inside that
      row, so the page moves the focus. It moves it to the next row's `row.item`, not to its
      Remove, because `active !== focused.remove`.
    - Every other engine moves it to the next row's Remove.
    - So the two checks are `expect_focused(r2 Remove, pressed_in=_row(desk, "r2"))`, exact in
      each engine.
    - The last check (after the list empties, the focus goes to "Pin something" by `.focus()`)
      stays exact in every engine.
  - **`test_canceling_a_drag_outside_the_list_…`**: the same neighbour check as above.
  - **`test_panel_keys_work_with_focus_on_an_implicit_scroll_stop`**: it skips in WebKit on macOS,
    with its reason, and runs everywhere else. The rest of the file is untouched. The reason:
    - WebKit makes no scroll area without a `tabindex` keyboard-focusable. The lead's run fits
      that: after Option-Tab from the button just before it, the focus was on `<body>` for 3 s.
    - `.focus()` can't give a non-focusable `div` the focus either, so the case can't arise in
      that engine.
    - I could not run WebKit on macOS here. That the skip is right rests on that run and on the
      engine having no keyboard-focusable scrollers (owed run below).
- Test that fails without the fix: none can fail here. The fault shows only in WebKit on macOS
  (owed below).
  - `test_testing.py::test_expect_focused_after_a_press_holds_the_row_only_where_a_press_focuses_no_button`
    patches `webkit_on_macos` to check both branches in Chromium. With it True, the focus on the
    row passes, the focus on the button fails, and a control that is not there fails as "not
    attached". With it False, the focus on the button passes and the focus on the row fails.
  - Before the fix there was no `pressed_in`, so it fails there.
- The `to_be_focused` checks the first pass changed for no fault (31 in pins and 13 in panels, the
  six above aside) stay changed. They now call the kit's `expect_focused`, which holds where the
  page put the focus, the very thing each check asserts, whether or not the window is active.

## L12 (minor): fixed

- The fix: the wait's last look has `_LAST_LOOK_MS` = 1 s, not 1 ms. A look that gets
  Playwright's `TimeoutError` (no element answered) counts as "no focus". The `AssertionError`
  then always says where the focus is (`… never held the focus in N ms; it is on <outerHTML>`).
- Test: `test_testing.py::test_expect_focused_says_where_the_focus_is_when_it_never_comes`. It
  covers an element that is there but unfocused, and one that never comes. Both must raise the
  message naming `<li id="focus-row"`.
- Against the first pass's loop, put back for a moment and then restored, it fails in Chromium:
  `playwright._impl._errors.TimeoutError: Locator.evaluate: Timeout 1ms exceeded`. The present
  element fails too, so it shows the fault as reported. With the fix it passes.

## Runs (this sandbox: Linux, 4 cores, Chromium only, user checker, -n 2, each bounded)

| run | result |
| --- | --- |
| `test_browser_pins.py` and `test_browser_panels.py` with `-m browser` | 106 passed |
| the 8 changed and new tests, 5 times | 8 passed each time |
| ui plain suite | 2323 passed, 16 skipped |
| `tests/test_contract.py` | 1 passed |
| ui browser part A: `test_testing.py`, `test_browser_settings.py`, `test_testing_first_load.py` | 149 passed |
| ui browser part B: pins, panels, home, settings_timed | 160 passed |
| ui browser part C: shell, modules, kit, phone_band, gateway | 182 passed, 2 skipped |
| ui browser part D: the other 18 `test_browser_*.py` | 254 passed, 7 skipped |
| `moxi-dev check --only names packages/ui` | pass |
| ruff on the four touched files | pass |
| `moxi-dev check --only lint` | lint pass, sync pass, exit 0 |

The ui browser suite in all, parts A to D: 745 passed, 9 skipped.

`moxi-dev check --static`: tags, refs, names, ruff, release, pronouns, times, reads and starts
pass. `machine` failed on one line, `CLOUD-REPORT.md:228` (the first builder's report, which
named a package manager). This report replaces that file and has no such line; the fix's own
files gave no red. No red test, so there was nothing to compare with the base.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the checkout. It is 809M with 38,702 files
  outside `.git`. I can't tell how long its clone took.
  - Read: `notes/designs/fixes-ui-4/cloud-prompt-fxui4-b1-f1-fix.md`,
    `cloud-brief-fxui4-b1-f1-fix.md`, `lead-finding-b1-webkit.md`, and the headings of
    `b1-build.md`, whose text is the first builder's `CLOUD-REPORT.md`, read whole in the checkout.
  - Sent to but not there: the comms messages and the job logs the brief cites (fxui4-b1-wk,
    fxui4-b1-wk-probe). I went on from the brief's text; I didn't need them.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch)
  - the WebKit run on the macOS test machine, and any run on mini-1, mini-2 or mac1-vm (and so
    vm-suite.sh and vm-static.sh)
  - Firefox and WebKit runs at all
  - the commit skill's `moxi repo rules` step and its Commit-Check trailer
  - skills: the commit skill. In its place I read CONTRIBUTING.md and the git log, and I committed
    with a short subject, a plain body and `[skip ci]` as the last line.
- What I installed or worked around:
  - uv's native-tls setting, a `checker` user, uv and the CA bundle copied: about 1 min.
  - tini, from the system's package manager: under 1 min.
  - Chromium linked under Playwright's revision folder (1248, pointing to the preinstalled 1243):
    about 1 min.
  - A names check started while a pytest run was going re-synced the venv under it. That run
    passed all the same; I ran nothing side by side after it.
- Times (UTC): first command 04:29:20, fix pushed 04:38:34, last push at this report's commit,
  just after 05:05. Test and check runs took about 30 min of the roughly 37 min wall.
- Tokens, from this session's transcript, at 05:05:04 UTC, once per message id:
  - input 99
  - cache read 5,123,584
  - cache creation 95,427
  - output 29,225
  - requests 52

## Hand-in

state: done
left: none
owed: the WebKit run on the macOS test machine, from the worktree: `flock -w 3600 ~/tmp/moxi-lead/waits/mac-1.lock moxi remote run --system-temp --env TMPDIR=/tmp mac-1 --job w --timeout-s 1200 -- uv run --python 3.12 --locked --all-packages --all-extras --directory packages/ui pytest -q -rfE -p no:cacheprovider -n 4 -m browser --ui-browser webkit tests/test_browser_pins.py tests/test_browser_panels.py`. It is to show the five pins tests green and the scroll-stop test skipped with its reason.
owed: the kit's own tests in WebKit on macOS, the same command with `tests/test_testing.py -k expect_focused`
owed: ui's browser suite in Firefox and in WebKit on Linux, `uv run --locked python -m pytest -m browser --ui-browser firefox packages/ui/tests` (and `--ui-browser webkit`), in parts
owed: `moxi-dev check --static` through vm-static.sh, and the ui suite through vm-suite.sh on mac1-vm (here they ran on Linux only)
owed: Windows: ui's suite on mini-2, `~/tmp/queue-keeper/mini2-turn.sh moxi remote run mini-2 … pytest packages/ui/tests`

Done: L11 and L12, each with a test, in one commit, `022dc0727`. Nothing is left uncommitted.
Nothing of mine is still running. The pressed-focus rule for WebKit on macOS was not seen here:
it rests on the lead's run, and only the owed macOS run proves it.
