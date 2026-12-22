# Cloud report: four flaky browser tests and the page faults behind them

Start commit: `a6afb15ee7e56193034b90db7648f156ccc40a96`. Branch:
`claude/cloud-fpt-b1-flaky-page-tests`. Build commit: the one before this report's.

All proofs below ran on Chromium (Playwright 1.64.1's pinned build was not downloadable;
the installed build was reached through a folder of symlinks named for the wanted build,
given as `PLAYWRIGHT_BROWSERS_PATH`). Firefox could not be installed here; every Firefox
proof is listed under "Firefox runs owed".

## The four causes, as proved

### 1. usage, `test_each_other_tab_shows_the_leading_windows_meter[12-hour-Windows]`

Cause (proved on Chromium): the limits answer draws usage's band (`#band`, here "Codex's
5-hour fills at …") above the tab strip. The strip is drawn before that answer, so it
moves 44 px down when the answer lands; the tab is the same node (checked with a node
kept on `window`), only its box moves. A press whose down came before the answer and whose
up came after it ends off the tab; the browser sends the click to a shared ancestor, and
`#click` in ui's `tabs.ts` finds no tab in its path and drops it. Of the page's first reads
only `api/limits` matters: holding `api/status` or `api/daily` across the press moves
nothing and the click counts.

Forced: `page.route` holds `api/limits`; `mouse.move` + `mouse.down` on `Windows`; the held
route is let through; the band is waited for; `mouse.up`. At the start commit:

    AssertionError: Page URL expected to be 're.compile('/m/usage/windows$')'
    Actual value: http://127.0.0.1:<port>/m/usage/

the page still on Overview, as in CI. At the tip, with the same forcing, the URL becomes
`/m/usage/windows` and `Windows` is selected, once.

Fault in the page, by name: **a press on a tab of usage's strip that straddles the limits
answer is lost.** A person who clicks a tab as the page opens sees the tab under the
pointer slide down and nothing happen; a second click works.

Fix (ui, `web/src/tabs.ts`, `web/src/tabs-model.ts`): the strip remembers the tab (or its
close button) a primary press went down on, and the box it had then. When the press comes
up off that tab, the strip itself selects it (or closes it) if the pointer came up inside
that old box, so the tab moved and the pointer stayed; a press dragged off the old box does
nothing; a press that comes up on its tab is left to the browser's own click; a click that
the browser sends in the same task after the strip acted is ignored, so nothing acts twice.
Keyboard, focus and the strip's scrolling are untouched.

Why in ui and not in usage's page: the page cannot keep the strip from moving without
holding it back until the limits are read (a control hidden while reads are out), leaving
a blank band's height reserved on every load, or drawing the band below the strip (a change
of design). None fits the bounds, so the strip keeps the press. `tabs.ts` is a file no other
open build changes.

### 2. sessions, `test_a_codex_rollout_picked_alone_is_recognised`

Cause (proved on Chromium): `render()` in `list-view.ts` returned one template while the
list was unread (`state === null`) and another after, so Lit built the line with `Upload`
again when the first `api/list` answer landed: same box (x 930.6, y 227.5, 47 × 20 before
and after), a new node. A press that went down on the old button and came up on the new one
clicks neither. Of the reads, only `api/list` matters: holding launcher's `api/running`
across the press keeps the node and the press opens the panel. A different cause from
item 1 (a replaced node in place, not a moved one), so each is fixed in its own place.

Forced: hold `api/list`, press on `Upload`, let it through, wait for the empty list to be
drawn, release. At the start commit:

    AssertionError: Locator expected to contain text 'claude-code'
    Error: element(s) not found
    waiting for locator("#moxi-panel > moxi-sessions-page moxi-sessions-list").locator("moxi-sessions-upload").locator("[data-line=\"formats\"]")

as in CI. At the tip the panel opens, `Upload` is the same node in the same box.

Fault, by name: **a press on `Upload` that straddles the empty list's first answer opens
nothing.** A person sees the button stay where it was and the panel not open.

Fix (sessions, `web/src/list-view.ts`): every state draws through one template
(`drawn(head, rest)`), so the line with `Upload` keeps its elements through the first
answer. What the page shows in each state is unchanged.

Open, not fixed (a decision, major-ish): with sessions on the list, the first answer draws
the find box and moves `Upload` into the filter line, 44 px lower, as a new node (forced the
same way: box y 227.5 to 271.5, node replaced, panel does not open). Keeping that press needs
either the find box drawn before the list is read (it would then vanish again for an empty
list, sliding `Upload` back up), or a press-keeping rule for this button like the strip's.
I left it open rather than restructure the filter line, which other builds touch.

The shell: checked with a forced hold of `/m/ui/api/settings/review`. While it is out the
panel is not drawn at all (no tab in the page); once the line is in, the panel is drawn and
the strip neither moves nor is replaced in the 1.5 s after. So the shell's line moves
nothing, as `shell.ts` says.

### 3. services, `test_a_press_that_straddles_the_list_answer_still_counts[24-hour-Start again]`

Cause (proved on Chromium): `expect_request` ends when the request is announced; the route
handler that fills `held` runs later, and `assert held` came at once. Forced by delaying the
handler's own step, not the request: the handler waits `page.wait_for_timeout(1500)` before
it holds the route. At the start commit (start's test file plus only that delay and a test
that asks for it, file `force_item3_start.py` below):

    >       assert held, "the list answer was not held"
    E       AssertionError: the list answer was not held

(and the late handler then ran into the next test's setup with "Target page, context or
browser has been closed"). At the tip, with the same delay, the test passes.

Fix (test only): the helper waits, inside Playwright calls (`page.wait_for_timeout(50)`
steps, bounded by `HELD_MS` = 10 s), for the handler to hold the route, and still fails with
its own words. `release()` sets the flag first and then empties `held` with `pop`, and a
handler that wakes after the release answers its route itself, so a route held after the
release has walked the list is answered too. The forcing is kept as a test:
`test_a_list_answer_held_by_a_late_handler_is_waited_for` (`late_ms=1500`). No page fault.

### 4. usage, `test_the_next_page_is_read_as_the_rows_drawn_near_the_end`

Which side closes, and when (proved): a raw socket to the shell's listener (the server the
browser and `route.fetch` talk to), sent one GET and then left idle, is closed by the server
after 5.001 s. The listener is uvicorn 0.54.0 through `_serve` in
`moxi_ui/loopback/serve.py`, with no keep-alive option, so uvicorn's own
`timeout_keep_alive=5` holds (read in the installed `uvicorn/config.py`). Playwright's
`route.fetch` sends through a Node `http.Agent({keepAlive: true})` (read in the driver's
`coreBundle.js`), which keeps the connection until the server closes it. The page server
behind the shell is not involved: the shell's proxy talks to it on its own pool, and its rule
sends a GET once more when a sent request gets no answer byte (`proxy.py`).

Not caught by timing alone: 48 reads sent at 4.93 to 5.07 s of idle (3 ms steps) met no
reset on this machine; the window between the server's close and the client noticing it is
too narrow to hit on purpose here. Forced instead by doing on purpose what the listener does
at that moment: a relay in front of the listener that closes a kept connection, unanswered,
as the second request arrives on it (`reset_relay.py`, `force_item4.py` below). The test's
first `top=500` read goes out on a new connection and is answered; the chip's read reuses it
and is cut. At the start commit:

    playwright._impl._errors.Error: LocatorAssertions.to_have_attribute: Route.fetch: socket hang up (ECONNRESET)
    Call log:
      - → GET http://127.0.0.1:<port>/m/usage/api/sessions?since=2026-11-23&until=2026-12-22&sort=cost&order=desc&top=60

reported from `expect(table_of(tab)).to_have_attribute("aria-rowcount", "61")`, as in CI.
At the tip, with the same relay, the test passes.

The product question: a browser meets the same close. Proved on Chromium with the same
relay in front of a small HTTP/1.1 server: a page loaded through it sent three `fetch`
reads; the relay cut all three on their reused connections, and all three resolved with the
server's answer. So Chromium sends a GET again on a fresh connection by itself when a reused
kept-alive connection closes before any answer byte; the page's `api` never sees status 0
from this, and a person sees nothing. Firefox restarts such a transaction too by its own
rule, but that is not proved here (owed). Not a finding against the product; no server's
keep-alive time changed.

Fix (tests): `moxi_ui.testing.browser.fetch_read(route, **fetch_args)` is `route.fetch` with
`max_retries=2` (Playwright retries only `ECONNRESET`, after 250 ms, then 500 ms); it raises
`ValueError` for any method but GET and HEAD, since an act goes out once. usage's five
`route.fetch` calls (`test_browser_sessions.py` two, `test_browser_overview.py` two,
`test_browser_projects.py` one) use it; all five are reads. Kept test:
`packages/ui/tests/test_browser_fetch_read.py`, with the relay: `fetch_read` gets both
answers and the relay counts one cut; `route.fetch` alone fails on the cut with `ECONNRESET`;
POST, PUT and DELETE are refused without anything sent.

## A failure in the 20-run loop, and its cause

usage's first 20-run loop failed at run 2 while lint and the static check were loading the
machine. The loop kept only the summary line (1 failed, 11 passed), so that run's text is
lost. Reproduced under load (four CPU burners) at run 103 of a second attempt:

    FAILED tests/test_browser_projects.py::test_the_places_table_fits_its_box_and_cuts_only_a_long_name[390]
    TargetClosedError: Tracing.start: "Route.fetch: Request context disposed.
      - → GET http://127.0.0.1:<port>/m/usage/api/projects?since=2026-12-18T06%3A34%3A53.164600Z
    " while running route callback.

Cause (proved): the `[1440]` case ended while a projects read the page sent again was still
in its handler's `route.fetch`; the context closed under it, and Playwright raised that into
the next call in the same worker, `[390]`'s context start. Forced by starting that later read
through `client.js`'s `api` as the test ends, with its answer held 1.5 s by a relay
(`slow_relay.py`, `force_projects.py` below): the next case fails with the same text. It does
not depend on `fetch_read` (the error is `route.fetch`'s own). Fix: the test ends with
`page.unroute_all(behavior="ignoreErrors")`; with the same forcing both cases pass.
(`behavior="wait"` was tried first: the handler then fulfils a route already settled and
fails with "Route is already handled!".) The count was then started again from run 1 and
went 20 for 20. Whether run 2's failure was this same one can't be said, its text being lost.

## Which other lost clicks these causes explain

- services `test_open_close_and_add_rewrite_the_address_and_back_leaves_the_page[24-hour]`:
  not explained by either. It waits for the list's `data-state="up"` before its first click,
  and services' rows are drawn by id with `repeat`; neither a band above a strip nor a
  template swap is in its path. Not forced; left unchanged.
- sessions' list rows: not explained by the `Upload` cause (rows are drawn by key with
  `repeat` in one template, and stay the same nodes). They can be moved by a later read
  drawn above them (the running group once launcher's running read lands, the find box and
  filter line on the first answer), the same kind as item 1. Not forced; the strip's rule
  does not reach rows.
- launcher `test_browser_home_sheet.py::test_edit_opens_the_sheet_and_save_writes_the_preset`:
  not checked (packages/launcher was out of scope). Its first click (`Options`) comes right
  after Home opens, so it may meet either kind; neither fix reaches launcher's page.

## `route.fetch` calls in other packages with item 4's exposure

Reads, which `fetch_read` fits (not changed here):
`cache/tests/page_kit.py:191`, `cache/tests/test_browser_questions.py:832`,
`launcher/tests/launcher_page_kit.py:545`, `launcher/tests/test_browser_home_address.py:113`,
`launcher/tests/test_browser_home_cloud.py:91`, `launcher/tests/test_browser_home_fill.py:378`,
`launcher/tests/test_browser_home_launch.py:828`, `launcher/tests/test_browser_home_options.py:581`,
`repo/tests/test_browser_whole.py:167`, `services/tests/test_browser_phone.py:155`,
`sessions/tests/test_browser_acp.py:359`, `sessions/tests/test_browser_acp.py:461`,
`sessions/tests/test_browser_thread.py:193`, `sessions/tests/test_browser_thread_shells.py:476`,
`sessions/tests/test_browser_upload.py:89`, `turns/tests/test_browser_states.py:179`.
(services and sessions are in this build's four packages, but the helper was asked for
usage's tests; their calls are listed, not changed.)

Acts sent once on purpose, which must keep `route.fetch`:
`launcher/tests/test_browser_home_launch.py:649-650` (sends the launch twice on purpose),
`projects/tests/test_browser_page.py:368`, `projects/tests/test_browser_remove.py:254` and
`:274`, `services/tests/test_browser_page.py:1003`.

The same hazard as the places-table failure (a handler still in `route.fetch` as a test
ends) is in every test whose page may read again after its last check.

## Files, one by one

- `packages/ui/web/src/tabs.ts`: the strip keeps a press on a tab that moved (`#down`, `#up`,
  `#acted`; `#click` ignores the browser's click after the strip acted).
- `packages/ui/web/src/tabs-model.ts`: `Box` and `pressHeld(down, x, y)`.
- `packages/ui/web/test/tabs.test.mjs`: `pressHeld` inside, on the edges and off each side.
- `packages/ui/src/moxi_ui/web/client.js`, `build-stamp.txt`: built.
- `packages/ui/src/moxi_ui/testing/browser.py`: `READ_RETRIES`, `fetch_read`, at the end of
  the file (this file is also changed by the open build on ui's modules page; the change is
  19 lines in one place).
- `packages/ui/tests/test_browser_fetch_read.py`: new (relay, helper, refusals).
- `packages/ui/CHANGELOG.md`: two bullets (the strip; the kit's `fetch_read`, "For module
  authors"), at the top of `## Unreleased`. Also changed by the other open ui build.
- `packages/sessions/web/src/list-view.ts`: one template for every state.
- `packages/sessions/src/moxi_sessions/web/page.js`, `build-stamp.txt`: built.
- `packages/sessions/tests/test_browser_upload.py`: `empty_shell`, `HELD_MS`, and
  `test_a_press_on_upload_that_straddles_the_list_answer_still_counts`.
- `packages/sessions/CHANGELOG.md`: one bullet.
- `packages/usage/tests/test_browser_frame.py`: `HELD_MS`, `until_held`, and
  `test_a_press_on_a_tab_that_straddles_the_limits_answer[where it went down|dragged off]`.
- `packages/usage/tests/test_browser_sessions.py`, `test_browser_overview.py`,
  `test_browser_projects.py`: `fetch_read`; the places-table test ends its routes.
- `packages/services/tests/test_browser_page.py`: `HELD_MS`, the helper's wait and release,
  `late_ms`, and `test_a_list_answer_held_by_a_late_handler_is_waited_for`.

No usage or services CHANGELOG bullet: usage's page code is unchanged (its fix is ui's
strip, whose bullet names usage's band), and services' change is tests only. No README
change: no sentence became wrong, and the kit's helpers such as `copied` and `tab` have no
list there. No interface number, setting, route, flag or variable added.

A build at the start commit changes no file. The build at the tip changes only ui's and
sessions' built files and stamps.

## Tests added and what each proves

- usage `test_a_press_on_a_tab_that_straddles_the_limits_answer[where it went down]`:
  holds `api/limits` across a press on `Windows`, checks the strip moved by at least the
  tab's height, and that the press selects `Windows` once. Fails at the start commit with
  CI's text.
- usage `…[dragged off]`: the same, with the pointer moved off the old box before it comes
  up: nothing is selected (passes at both commits, a guard).
- sessions `test_a_press_on_upload_that_straddles_the_list_answer_still_counts`: holds
  `api/list` across a press on `Upload`; the panel opens; same node, same box. Fails at the
  start commit with CI's text.
- services `test_a_list_answer_held_by_a_late_handler_is_waited_for` (×2, `ui_times`): the
  handler holds 1.5 s late; the helper waits for it. Fails at the start commit with CI's text
  (with only the forcing added).
- ui `test_browser_fetch_read.py`: a read cut on its kept connection is sent again
  (`fetch_read`); `route.fetch` alone fails on the cut; acts are refused.
- ui `tabs.test.mjs`: `pressHeld`.

## Runs

Each of the four, and each test added or changed, 20 runs in a row at `-n 2` on Chromium,
each run bounded (`timeout 420`), passed counts read each run, stopped at the first failure:

| package | selection | cases per run | runs | result |
| --- | --- | --- | --- | --- |
| usage | item 1's test (`12-hour-Windows`), both new strip tests, item 4's test, the other four changed tests (`a_next_page_that_failed`, `open_range_menu_keeps_its_element`, `no_fill_time_on_its_row` ×2, `long_token_kinds_line`, `places_table_fits_its_box` ×2) | 12 | 20 (after the fix above) | 240 passed, 39-49 s a run |
| sessions | item 2's test, the new Upload test | 2 | 20 | 40 passed, 9-11 s a run |
| services | `press_that_straddles_the_list_answer` (4, item 3's among them), `rises_only_after_it_closes` (2), the new late-handler test (2) | 8 | 20 | 160 passed, 21-28 s a run |
| ui | `test_browser_fetch_read.py` | 5 | 20 | 100 passed, 7-8 s a run |

These cover the five runs asked of a test that waits on time, a process or a socket.

Whole suites, once each, `-n 4`, Chromium:

| package | default | browser (`-m browser`) |
| --- | --- | --- |
| ui | 2070 passed, 1 failed, 15 skipped, 111 s | 376 passed, 9 skipped, 520 s |
| usage | 2074 passed, 3 skipped, 29 s | 190 passed, 334 s (CI's 188 + 2 new) |
| sessions | 2414 passed, 10 skipped, 27 s | 387 passed, 24 skipped, 466 s (CI's 410 + 1 new) |
| services | 962 passed, 1 skipped, 11 s | 153 passed, 209 s (CI's 151 + 2 new) |

The one ui failure is this sandbox's: `test_gateway_cli.py::test_each_failure_is_named_with_its_fix[change3-too old for the gateway-uv]`
expects the fix to name `uv`, which the doctor names only when `uv` is on `PATH`; the test
runner called `uv` by its full path. With `uv` on `PATH` the test's 15 cases pass. Not touched
by this build.

Node: `npm run check` ("13 package(s), types and built files match"); `npm test
--workspaces --if-present`: 3025 tests in 13 workspaces, all pass.

Static: `moxi-dev check --static` exit 0 (tags, refs, names, ruff, renames, release,
pronouns, machine, times, reads all pass). `moxi-dev check --only lint`: exit 1 on the known
`_wmi` finding in `packages/moxi-dev/tests/test_kit.py` alone; nothing in this build's files.

## The scan

`moxi publishing scan --ci --rev HEAD --from a6afb15ee7e56193034b90db7648f156ccc40a96 .`,
run after both commits (and again after this report was amended with this line): exit 0,
no findings printed. My own read of `git diff a6afb15ee..HEAD` found no home path, machine
name, user name, token or key (the test runs' session keys and cookies printed in Playwright's
call logs are left out of this report).

## Decisions left open

- sessions' `Upload` with sessions on the list moves into the filter line and is replaced
  by the first answer (see item 2). Weight: major for a person who clicks it while the list
  loads, minor overall. Forecloses nothing.
- The strip keeps a press by the old box, not by distance moved: a pointer that wanders
  inside the old box and comes up there still selects. This matches what a click on an
  unmoved tab does. Minor.
- The other packages' `route.fetch` reads are listed, not changed. Minor.

## Deploy steps

None: no config, setting, store or migration.

## Before the local checks

- `packages/ui/src/moxi_ui/testing/browser.py`, `packages/ui/CHANGELOG.md` and
  `packages/services/tests/test_browser_page.py` are also changed by the open build on ui's
  modules page; this build's changes there are each in one place (end of `browser.py`; top of
  `## Unreleased`; the helper near line 813 and one new test after the straddle test).
- Owed on Windows and macOS (each test file changed): `packages/ui/tests/test_browser_fetch_read.py`,
  `packages/usage/tests/test_browser_frame.py`, `packages/usage/tests/test_browser_sessions.py`,
  `packages/usage/tests/test_browser_overview.py`, `packages/usage/tests/test_browser_projects.py`,
  `packages/sessions/tests/test_browser_upload.py`, `packages/services/tests/test_browser_page.py`;
  and the Node test `packages/ui/web/test/tabs.test.mjs`. The usage, sessions and services
  files skip off Linux as before; `test_browser_fetch_read.py` uses only loopback sockets
  and threads.

## Firefox runs owed

On a machine with Firefox for Playwright 1.64.1, after `uv sync --locked --all-packages
--all-extras` at the tip of this branch. `R` below is
`uv run --locked --all-packages --all-extras pytest -m browser --ui-browser firefox`.
What may differ on Firefox: its rule for where a click goes when down and up land on
different elements (the strip acts from `pointerup` and ignores a click in the same task, so
it should not matter), its timing, and its fonts, so the boxes (the usage test asserts the
strip moved by at least the tab's height, not by 44 px).

Forcing files (save each in one folder outside the repo, `<force>`):

`<force>/reset_relay.py`:

```python
"""A relay that closes a kept connection unanswered as its second request arrives."""
import socket
import threading


class ResetRelay:
    """Relays each connection to 127.0.0.1:`port`, and closes it unanswered as a second
    request head arrives on it. `cut` counts the requests closed so."""

    def __init__(self, port: int) -> None:
        self.port = port
        self.cut = 0
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self.listener.getsockname()[1]}"
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                client, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self._relay, args=(client,), daemon=True).start()

    def _relay(self, client: socket.socket) -> None:
        upstream = socket.create_connection(("127.0.0.1", self.port))
        threading.Thread(target=self._pump, args=(upstream, client), daemon=True).start()
        heads = 0
        with client, upstream:
            while data := client.recv(65536):
                heads += data.count(b"\r\n\r\n")
                if heads >= 2:
                    self.cut += 1
                    return
                upstream.sendall(data)

    @staticmethod
    def _pump(source: socket.socket, sink: socket.socket) -> None:
        try:
            while data := source.recv(65536):
                sink.sendall(data)
        except OSError:
            pass

    def close(self) -> None:
        self.listener.close()


_relays = {}


def relay_for(port):
    if port not in _relays:
        _relays[port] = ResetRelay(port)
    return _relays[port]
```

`<force>/force_item4.py`:

```python
"""Forces item 4 on usage's tests/test_browser_sessions.py: `first_page_of` sends its
reads through a relay to the shell's listener that closes a kept connection, unanswered,
as the second request arrives on it. Run from packages/usage, on the file at either commit:
    python3 <this folder>/force_item4.py tests/test_browser_sessions.py
It loads reset_relay.py from the folder this script is in."""
import sys
from pathlib import Path

path = sys.argv[1]
s = open(path).read()
old_tip = 'route.fulfill(response=fetch_read(route, url=url.replace("top=500", f"top={rows}")))'
old_start = 'route.fulfill(response=route.fetch(url=url.replace("top=500", f"top={rows}")))'
new_call = ('route.fulfill(response={call}(url=_relayed(url.replace("top=500", f"top={{rows}}")), '
            'headers={{**route.request.headers, "host": url.split("/")[2]}}))')
if old_tip in s:
    s = s.replace(old_tip, new_call.format(call="fetch_read(route, "))
    s = s.replace("fetch_read(route, (url=", "fetch_read(route, url=")
else:
    assert old_start in s
    s = s.replace(old_start, new_call.format(call="route.fetch"))
s = s.replace("def first_page_of(rows: int):", f'''def _relayed(url):
    sys.path.insert(0, {str(Path(__file__).parent)!r})
    from reset_relay import relay_for
    host = url.split("/")[2]
    return url.replace(host, relay_for(int(host.split(":")[1])).url.split("/")[2])


def first_page_of(rows: int):''', 1)
open(path, "w").write(s)
```

`<force>/force_item3_start.py`:

```python
"""Writes services' tests/test_browser_page.py as it is at the start commit, with only the
forcing added: the helper's handler waits `late_ms` before it holds the list answer, and
one test calls the helper with late_ms=1500. Run from packages/services:
    git show a6afb15ee7e56193034b90db7648f156ccc40a96:packages/services/tests/test_browser_page.py > tests/test_browser_page.py
    python3 force_item3_start.py tests/test_browser_page.py
"""
import sys

path = sys.argv[1]
s = open(path).read()


def rep(a, b):
    global s
    assert s.count(a) == 1, a
    s = s.replace(a, b)


rep("def _failed_start_with_rows_held(ui_shell, ui_page):",
    "def _failed_start_with_rows_held(ui_shell, ui_page, *, late_ms: int = 0):")
rep("""        elif holding[0]:
            held.append(route)""", """        elif holding[0]:
            if late_ms:
                ui_page.wait_for_timeout(late_ms)
            held.append(route)""")
rep("def test_an_open_row_rises_only_after_it_closes(seeded, ui_shell, ui_page):",
    '''def test_a_list_answer_held_by_a_late_handler_is_waited_for(seeded, ui_shell, ui_page):
    panel, item, release = _failed_start_with_rows_held(ui_shell, ui_page, late_ms=1500)
    release()
    expect(item).to_have_attribute("data-verdict", "fail")
    expect(panel.locator('section[data-group="yours"] .item[data-id="services/nostart"]')).to_have_count(1)


def test_an_open_row_rises_only_after_it_closes(seeded, ui_shell, ui_page):''')
open(path, "w").write(s)
```

Commands, from the repo root at the tip unless a step says otherwise (`git checkout --`
puts each file back afterwards):

```sh
S=a6afb15ee7e56193034b90db7648f156ccc40a96
# Items 1 and 2, start: the start commit's built pages under the tip's tests.
git checkout $S -- packages/ui/src/moxi_ui/web/client.js packages/ui/src/moxi_ui/web/build-stamp.txt \
  packages/sessions/src/moxi_sessions/web/page.js packages/sessions/src/moxi_sessions/web/build-stamp.txt
(cd packages/usage && $R -n 0 tests/test_browser_frame.py -k straddles_the_limits_answer)   # [where it went down] fails
(cd packages/sessions && $R -n 0 tests/test_browser_upload.py -k upload_that_straddles)     # fails
git checkout HEAD -- packages/ui/src/moxi_ui/web packages/sessions/src/moxi_sessions/web
# Items 1 and 2, tip:
(cd packages/usage && $R -n 0 tests/test_browser_frame.py -k straddles_the_limits_answer)   # 2 pass
(cd packages/sessions && $R -n 0 tests/test_browser_upload.py -k upload_that_straddles)     # passes
# Item 3, start (forced), then tip:
(cd packages/services && git show $S:packages/services/tests/test_browser_page.py > tests/test_browser_page.py \
  && python3 <force>/force_item3_start.py tests/test_browser_page.py && $R -n 0 tests/test_browser_page.py -k late_handler)  # fails
git checkout HEAD -- packages/services/tests/test_browser_page.py
(cd packages/services && $R -n 0 tests/test_browser_page.py -k late_handler)                # passes
# Item 4, start (forced), then tip (forced):
(cd packages/usage && git show $S:packages/usage/tests/test_browser_sessions.py > tests/test_browser_sessions.py \
  && python3 <force>/force_item4.py tests/test_browser_sessions.py && $R -n 0 tests/test_browser_sessions.py -k next_page_is_read_as)  # fails
git checkout HEAD -- packages/usage/tests/test_browser_sessions.py
(cd packages/usage && python3 <force>/force_item4.py tests/test_browser_sessions.py && $R -n 0 tests/test_browser_sessions.py -k next_page_is_read_as)  # passes
git checkout HEAD -- packages/usage/tests/test_browser_sessions.py
# The browser's own resend (Firefox's answer to the product question): ui's relay test, and
# by hand a page loaded through the relay that fetches twice.
(cd packages/ui && $R -n 0 tests/test_browser_fetch_read.py)
```

20 passes at `-n 2` for each test added or changed (repeat each line 20 times; read the
passed count each time):

```sh
(cd packages/usage && $R -n 2 tests/test_browser_frame.py tests/test_browser_sessions.py tests/test_browser_overview.py tests/test_browser_projects.py \
  -k "(leading_windows_meter and 12-hour-Windows) or straddles_the_limits_answer or next_page_is_read_as or a_next_page_that_failed or open_range_menu_keeps_its_element or no_fill_time_on_its_row or long_token_kinds_line or places_table_fits_its_box")   # 12 passed
(cd packages/sessions && $R -n 2 tests/test_browser_upload.py -k "codex_rollout_picked_alone or upload_that_straddles")   # 2 passed
(cd packages/services && $R -n 2 tests/test_browser_page.py -k "press_that_straddles_the_list_answer or late_handler or rises_only_after_it_closes")   # 8 passed
(cd packages/ui && $R -n 2 tests/test_browser_fetch_read.py)   # 5 passed
```

Whole browser suites:

```sh
for p in ui usage sessions services; do (cd packages/$p && $R -n 4); done
```
