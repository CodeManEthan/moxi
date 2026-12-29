# B1 build: the start-cost tests take a held route only once it is held

Build of stage B1, one slice, built in a cloud sandbox (Linux, 4 cores, Chromium).
Branch `claude/cloud-build-lsc-b1`, base `8c36520cd3348fb98016409280e2dfe0c242b46f`.

## Slice 1: B1, the whole stage

Commit `034c105b7902ec90119dcfc6720c30e868f32bd0`, "launcher: Take a held start-cost route
only once it is held". One file changed: `packages/launcher/tests/test_browser_start_cost.py`.
No shipped code changed, so no CHANGELOG entry.

### The cause

The test stored held routes from a route handler (`page.route(TEXTS, lambda route:
names.append(route))`, line 117 at the base) and popped one on the line after
`with page.expect_request(TEXTS): element.evaluate(reconnect)` (lines 158 to 160 at the
base: `names.pop().fulfill(...)`). `expect_request` resumes the test when Playwright's
client gets the request event. The route comes to the client as a message of its own, and
the client does not call the handler when it reads that message: it starts a task for it
(`playwright/_impl/_page.py`, the `"route"` channel line: `self._loop.create_task(
self._on_route(...))`), and the task runs on a later turn of the loop. Nothing puts the
handler before the test's resumption, so when the route message is read later than the
request event, the test resumes with `names` still empty and `pop` raises IndexError. It
is a fault of the test's order, not of the machine's speed and not of shipped code.

### What was built

A small class in the test file, `_Held(page, url)`, which routes the URL to itself and
keeps the routes its handler stores. Two reads, and both wait until the handler has stored
a route:

- `take()`: the oldest held route, removed from the holder.
- `routes()`: every held route, oldest first (for the tests that count them or read one
  without answering it).

The wait is driven by the handler: the handler sets an `asyncio.Event` when it stores a
route, and the read waits on that event on Playwright's own loop, so it returns as soon as
the route is stored. There is no sleep and no poll. The one bound, `HELD_TIMEOUT_S = 30`,
only ends a wait for a request that never comes, with an assertion that names the URL.

Every place in the file that popped a held route, or read the list of them, now goes
through the holder. That is the reconnect test (`names` and `counts`, three takes) and
three other tests with the same weakness:

- `test_start_cost_shows_counting_while_the_first_names_read_is_out` (one take),
- `test_start_cost_keeps_the_switch_and_announces_only_the_last_of_three_presses` (three
  takes, and three reads that were `assert len(held) == 1` or `held[0]` right after
  `expect_request` and so had the same race),
- `test_start_cost_moves_focus_to_the_next_switch_when_the_focused_row_goes` (one take).

The `expect_request` blocks stay where they were; they are harmless now.

### The proof

The old code fails on purpose: with the base's file and the handler slowed before it
stores the route (`page.route(TEXTS, lambda route: (page.wait_for_timeout(200),
names.append(route)))` on line 117), the reconnect test failed 5 of 5 with IndexError
(at line 138, the first pop, since a 200 ms delay outlasts the lines before it). With the
new file and the same delay in the new handler (`self._page.wait_for_timeout(200)` before
the append in `_Held._store`), the reconnect test passed 5 of 5 and the whole file passed
12 of 12. Neither slowed variant is committed.

Repeats of the one test on the committed file: passed 50 of 50, one pytest at a time.

### Tests and checks

All on this sandbox, Chromium only, as the test user, one pytest at a time.

| run | result |
|---|---|
| the file at the base, `-m browser` | 12 passed |
| the file after the change, `-m browser` | 12 passed |
| the one test, 50 single runs | 50 passed of 50 |
| the file, 5 runs under `-n 2`, `-m browser` | 12 passed, five times |
| launcher's whole plain suite, `-n 2` | 14673 passed, 14 skipped (634 s) |
| launcher's browser suite, `-m browser -n 2`, three parts | 223 + 197 + 126 = 546 passed (967 s, 702 s, 444 s) |
| `ruff check` on the file | passed |
| `moxi-dev check --only names` | exit 0 |
| `moxi-dev check --static` | exit 0: tags, refs, names, ruff, release, pronouns, machine, times, reads, starts all pass |
| `moxi-dev check --only lint` | exit 1, from moxi-dev only; launcher passes |

The lint step's one failure is deptry on `packages/moxi-dev/tests/test_kit.py:960`,
`DEP001 '_wmi' imported but missing from the dependency definitions`. That file is the
same at the base, this build does not touch moxi-dev, and launcher's import rules and
deptry both pass. It is red at the base on this sandbox; I left it alone.

No timed test failed on its bound. No test was skipped, marked or mended to get green.

### What the next slice must know

There is no next slice. A later test in this file that holds a route should use `_Held`.

## Decisions

1. **The wait uses two private names of Playwright's sync API** (`page._sync` to run a
   wait on Playwright's loop; the event itself is plain asyncio). Weight: small, but it is
   the one real choice here. The sync API has no public call that waits on something
   Python sets: its waits are for browser events, and `expect_request` with a predicate
   is asked once, when the request is seen, which is the race itself. The public
   alternatives were a loop of `page.wait_for_timeout` (a poll, which the brief rules
   out) or a signal sent through the page (the handler calling `page.evaluate` and the
   test waiting with `wait_for_function`, which polls in the page and adds a round trip
   to every held request). `_sync` is what every sync Playwright call goes through, and
   the lock pins Playwright 1.64.1; if a later version renames it, the file fails at once
   with AttributeError on every held route, not by chance. It forecloses nothing: the
   wait is one line inside `_Held.routes`, and swapping it changes no test.
2. **`take()` gives the oldest held route; the old code popped the newest.** Weight:
   trivial. At every place a test takes a route exactly one is held, so the answer is the
   same. Forecloses nothing.
3. **The helper stays in the test file**, as the brief asks (one file, no second
   package). Other browser test files in the repository may have the same pattern; I did
   not look past this file and changed none. Forecloses nothing.
4. **Without the commit skill**: I read CONTRIBUTING.md and `git log` for the message's
   shape (package prefix, short subject, plain body), ran the names check and ruff before
   the commit, and wrote no trailers; the message ends with `[skip ci]` as the cloud
   prompt requires. There is no Commit-Check line, since `moxi repo rules` is not here.
5. **Without the module-shaping skill**: nothing to decide, the stage adds no public
   surface.

No switch was added: no setting, no step after landing. No deploy step for the lead.
No render test was added: the stage changes no page file.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the moxi checkout. 717M by `du -sh`,
  34309 files (outside `.git`). Its clone took about 7 s by the timestamps in its `.git`
  folder (05:12:18 to 05:12:25 UTC). Files read, all in
  `notes/designs/listed-fixes-start-cost-route/`: `cloud-prompt-b1.md`,
  `brief-b1-build-1.md`, `base-b1-1.md`, `round-note.md`, `lead-notes.md`. Not read:
  `queue-lsc-b1-vb1.md` (the checker's brief, not mine).
- Files I was sent to that were not there: a frozen design with a builds section (the
  brief's repo lines name one; this round has only `round-note.md`, and the brief's lead
  note carries the scope, so I went on without it); earlier stages' build reports (there
  is no earlier stage); the commit skill and the module-shaping skill (decisions 4 and 5).
- Could not do here: the rounds commands (claim, next, check, merge-target, finish,
  switch): none run, no round store.
- Could not do here: Windows and macOS runs (no mini-2, no mac-1, no `moxi remote run`).
- Could not do here: the commit step's `moxi repo rules` and its Commit-Check line.
- Could not do here: skills (commit, module-shaping): CONTRIBUTING.md read in their place.
- Could not do here: Firefox and WebKit runs, a render set, a look at a render picture.
- Installed or worked around: `native-tls = true` in `/etc/uv/uv.toml`, the `checker`
  user, uv and the CA bundle copied, tini from apt, the checkout handed to checker: 5 s
  together. `uv sync --locked`: 4 s. Chromium: Playwright asks for revision 1248 and this
  place has 1243, so `chromium-1248` and `chromium_headless_shell-1248` under
  `/home/checker/.cache/ms-playwright` are symlinks to the 1243 folders: under a minute.
  Every test ran in that Chromium 1243 build, not Playwright's own 1248.
- Worked around: no repeat plugin is installed (`--count` is refused), so the 50 repeats
  are 50 pytest runs in a shell loop: no time lost.
- Worked around: `moxi-dev check` refuses `--package` with `--only`, so the names check
  ran over the whole tree (about 1 minute).
- Long runs (launcher's plain suite and its browser suite) ran detached with logs under
  `/home/checker/logs`, and I waited on the logs. Nothing of mine still runs.
- font probe: [780, 862, 1144]
- `fc-match sans-serif`: `Inter-Regular.otf: "Inter" "Regular"`; `fc-list | wc -l`: 119.
- Times (UTC, 2026-12-29): first command 05:12:28; the fix's push 05:39:52; the last
  push is the report's, right after this file is written (about 06:35). Of about 83
  minutes of wall time, about 64 were test and check runs: the repeats 12, the five
  `-n 2` runs 5.5, the plain suite 10.5, the browser suite 35.5, static, names and lint
  about 7, the base and slowed runs about 4.
- Token count, taken at 06:31:28 UTC from the newest transcript under
  `/root/.claude/projects`, summed once per message id: input_tokens 66,
  cache_read_input_tokens 3181521, cache_creation_input_tokens 86539, output_tokens
  25988, requests 35. The report's own writing and its push come after that reading.

## Hand-in

state: done
cause: the test popped a held route right after `expect_request` returned, but Playwright's client reports the request first and runs the route handler in a later task of its loop, so the list could still be empty (IndexError, pop from empty list); the test's order was wrong, not the machine's speed and not shipped code.
repeats: passed 50 of 50, on this Linux sandbox (4 cores, Chromium 1243 through Playwright 1.64.1), 50 runs one at a time of `uv run --locked python -m pytest 'packages/launcher/tests/test_browser_start_cost.py::test_start_cost_keeps_figures_and_defaults_when_it_connects_again' -m browser -q -p no:cacheprovider`; with the handler slowed by 200 ms before it stores the route the old code failed 5 of 5 and the new code passed 5 of 5.
left: none
owed: Firefox run of the file on the lead's computer: `uv run --locked python -m pytest packages/launcher/tests/test_browser_start_cost.py -m browser --ui-browser firefox -n 2`.
owed: WebKit run of the file on the lead's computer: `uv run --locked python -m pytest packages/launcher/tests/test_browser_start_cost.py -m browser --ui-browser webkit -n 2`.
owed: Windows run of the file on mini-2: `uv run --locked python -m pytest packages/launcher/tests/test_browser_start_cost.py -m browser -n 2`.
owed: macOS run of the file on mac-1: `uv run --locked python -m pytest packages/launcher/tests/test_browser_start_cost.py -m browser -n 2`.
owed: the 50 repeats on GitHub's Linux runner, where it went red, if the lead wants them there; here they ran on the nearest machine at hand.
owed: the render step at the tip (no render set can be made here); this build changes no page file.
owed: the scoped check in the cloud (`moxi rounds check moxi/listed-fixes-start-cost-route B1 --wait`), sent by the lead or the queue; not run here.
owed: the commit's Commit-Check line from `moxi repo rules`, which is not here; the commit carries no trailers.

The build is one commit, `034c105b`, on `claude/cloud-build-lsc-b1`, plus this report's
commit. The builder does not finish: the lead queues the finish. The lint step's red in
moxi-dev (`_wmi` in `tests/test_kit.py`) is at the base and outside this build; the lead
may want to know it shows on a Linux sandbox. This file, `CLOUD-REPORT.md`, sits at the
repository's root only to carry the report out of the sandbox and should not land on main.
