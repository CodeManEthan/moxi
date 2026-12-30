# B1 build: the 7 small fixes of turns and comms

Branch `claude/cloud-build-fxt3-b1`, base de0848a2b0a40b49076b34d2586be879501f83b6. Built in a
cloud session (see "The cloud session" below); this file stands in for b1-build.md.

No slice was committed on this branch before this build (`git log de0848a..HEAD` was
empty at the start).

## Slice 1: the fixes of small-fixes.md

One commit a fix, in small-fixes.md's order; five made, two left out.

| fix | result | commit |
| --- | --- | --- |
| turns-codex-full-path-test-red-on-windows | left out: cause not established here | none |
| comms-refused-delivery-test-sends-again-before-it-looks | made | ff3f388fd |
| comms-steer-tab-test-is-red-in-webkit-on-macos | made | 5c87917e7 |
| turns-grok-watcher-misses-the-turn-after-clear | made (product fix and test) | 66e733ad3 |
| comms-terminal-refusal-says-leave-the-name-out-but-needs-one | left out: needs a new turns surface | none |
| comms-tool-refusals-give-codex-only-a-code-word | made | f5b74992e |
| turns-opencode-host-waits-out-the-first-plugin-install | made | 56b309fd2 |

### turns-codex-full-path-test-red-on-windows: left out

What I found, from code alone (no Windows here):

- `codex_rate_limits` gives None, with the reason only logged, when its own app-server
  can't open its socket. On Windows `unix_link.refusal` refuses a socket path of 108 bytes
  or more (`_SUN_PATH_BYTES`) with ENAMETOOLONG, on connect and on listen alike; off
  Windows that check isn't made. The stub's listen then fails, `wait_for_socket` raises
  ENAMETOOLONG, and the pull answers None. That matches the red at line 90.
- The pull's socket is `<tempdir>/moxi-turns-limits-XXXXXXXX/app.sock`. The test's
  `bare_path` fixture moves `tempfile.tempdir` into `mkdtemp(prefix="mtp")` under the
  run's temp. The twin fixture in tests/test_codex_limits.py, whose pulls pass on
  Windows, uses a folder named `l` there instead, with the comment "on Windows the pull's
  socket path, with two random folder names more, must still stay under 108 bytes". The
  program test's path is 10 bytes longer: `mtp` and 8 random characters against `l`.
- In a run inside a marked work folder (the lead's `~/moxi-work/<job>` on mini-2), the
  fence keeps the run's TEMP as it was started (`_inside_marked_work`), so the base is
  the work folder's temp, longer than a runner's.

Whether mini-2's path actually crosses 108 bytes depends on that machine's TEMP and job
id, which I can't see, so the cause isn't established and nothing was changed. Note: a
change to `short_dir` would not shorten it there (on Windows the short root is the
system temp, the same base, with two more folders). The proof on mini-2, which logs the
pull's reason:

    uv run --locked python -m pytest packages/turns/tests/test_codex_program.py -k test_with_a_full_path_set_the_host_and_the_pull_run_it -o log_cli=true --log-cli-level=INFO -p no:randomly

If its log says "no Codex rate limits from an app-server of its own: ... 108" (the
refusal names the path and its length), the fix is the test's: a shorter folder for the
pull's temp, as test_codex_limits has. If not, the cause is elsewhere.

### comms-refused-delivery-test-sends-again-before-it-looks: made (ff3f388fd)

The adapter may hand the second message in at that point, and that is its design, not a
fault: after a refused hand-in `_on_result` settles the digest unhandled
(`_complete_turn(failed=True, hand_in_failed=True)`) and clears the boundary; the idle
loop (`tick`) then sees an idle session with mail queued and hands it in once the queue
has stood still for `idle_settle`, which the test's fixture sets to 0.05 s. The test read
`len(ep.texts) == 1` right after the refusal's frame, so a poll that came more than about
0.05 s late saw two. Reproduced here at the base exactly as CI saw it (`1 == 1 and 2 == 1`)
with a 0.3 s pause put before the assert (a probe, not committed).

The test now waits for the second message to go in at that idle boundary, alone; reads
that the refused text went in once and in no later digest (`[t for t in ep.texts if
"refused" in t] == [ep.texts[0]]`), which also catches a replay coalesced with the
second; reads that the endpoint was looked for once; and ends the turn the second message
opened with `answer`, whose frame carries no `hand_in_failed`. No wait was lengthened and
nothing retries. The second message's text is now "comes after it", as it no longer waits
for a person's turn.

- Tests: the test's three variants green, also with the 0.3 s pause probe in place;
  5 runs of them under -n 2, all green; tests/test_claude_adapter.py whole: 93 passed.
- Changed test file: packages/comms/tests/test_claude_adapter.py.
- The commit's subject runs into its body (I left out the blank line after the subject).
  It is pushed, so it stays; the lead may want to know before the merge.

### comms-steer-tab-test-is-red-in-webkit-on-macos: made (5c87917e7)

The cause is the one the fix names, and the repository confirms it already: ui's test kit
(`moxi_ui.testing.browser`, `_focus_keys` and `tab`) says WebKit on macOS follows the
system's keyboard navigation, where a plain Tab skips buttons unless Full Keyboard Access
is on and Option-Tab walks every control, and ui's own tests step with `tab()`. The test
now steps with that `tab()` (imported with `pytest.importorskip`, as the file's
`press_past_box` imports `press`). The page is unchanged. I could not run WebKit on macOS
here, so the confirmation on that system is owed (below).

- Tests: Chromium, tests/test_browser_page.py -m browser whole: 64 passed (4 min 17 s at
  -n 2).
- Changed test file: packages/comms/tests/test_browser_page.py.

### turns-grok-watcher-misses-the-turn-after-clear: made (66e733ad3)

Why the notice is missed, read from terminal/grok.py and the fake leader, then shown by a
test: Grok tells a client nothing of a session it hasn't loaded, and `/clear` opens one
silently. When a list asked before the clear (the one the second turn's idle notice
triggers) is answered after it, it shows the new session resident and idle: `_take_list`
follows it ("clear") and asks the client to load it, and with the session idle it opens
no turn. If the person types before that load is answered, the turn's
`_x.ai/queue/changed` and `turn_completed` go to no client of ours; the busy
`_x.ai/sessions/changed` still comes, but the next list skipped the session because it is
the current one (`started` leaves out `self.current`, whose notices are assumed heard),
and no list ends a turn that was never opened. The watcher then hears neither start nor
end: exactly the test's wait for the third TurnEnded. So it is a product fault, a watcher
that can miss the first turn after a clear, not only a test.

The fix: the list now treats the shown session the same way as a session followed at
that list when the client hasn't loaded it yet, no turn is open in it and this client
heard no start or end of a turn in it since the last list (a new `_heard` set, filled by
`_queue_changed`'s start and by `_turn_completed`, taken at each list as `_busy_seen` is):
a turn the list or a busy notice shows there begins unheard, and a list that shows it idle
ends it, with no stop reason of Grok's.

The test, `test_a_turn_typed_after_the_clear_before_the_client_loads_the_session_is_heard`,
holds the client's load with a new knob of the fake leader (`load_waits`, let in by
`let_load_in`), clears, has the host list (its `refresh` step), waits until it follows the
new session, and types. Red at the base (timed out waiting for the turn), green with the
fix.

Whether the two CI reds came this way I can't prove (their logs are not reachable here),
but it is the one way the code reads that loses that turn with "the loop was blocked" in
the log, as a slow loop widens the window between the list and the load.

- Files: src/moxi_turns/terminal/grok.py, tests/test_terminal_grok.py, and
  tests/fake_grok_leader.py, which the fix doesn't name: the test needs the leader to hold
  a load, and its docstring lists the new knob.
- Tests: tests/test_terminal_grok.py whole: 155 passed; the new test, the watcher test and
  the other clear tests 5 runs under -n 2, all green.

### comms-terminal-refusal-says-leave-the-name-out-but-needs-one: left out

The fix asks three things; the second needs more than its text says, so per the lead note
none was made:

1. The words. They are turns' host words, not in the files the fix names (there is no
   packages/turns/src/moxi_turns/terminal_host.py, nor packages/comms/src/moxi_comms/terminal.py):
   `REFUSE_SYSTEM` (and `REFUSE_OLD`, `REFUSE_NO_VERSION`, `REFUSE_SANDBOX`) in
   packages/turns/src/moxi_turns/terminal/grok.py and `REFUSE_WINDOWS`, `REFUSE_SYSTEM`,
   `REFUSE_OLD`, `REFUSE_NO_VERSION` in terminal/muse.py all end "leave the name out". The
   launcher's own copies in packages/launcher/src/moxi_launcher/named_terminal.py are
   right as they stand: a launcher launch can leave its name out, and it refuses before
   anything starts.
2. The order. `moxi comms terminal` is `terminal_main` in
   packages/comms/src/moxi_comms/adapters/acp_wrapper.py: `plan` checks only that comms
   has an adapter kind and that turns offers interface 12 (`_check_terminal`, whose
   docstring says "Which tools the host knows is the host's to say: it refuses the rest
   itself"), `_run` prints the plan, and `start` binds the name through
   `hosted_wrapper.launch` before turns' terminal host refuses. A refusal before the plan
   needs comms to ask turns' host words before anything starts: a new call in turns'
   API and a turns interface beyond 20 for comms to require, which is a new surface.
3. The name's release after a refused launch: in `hosted_wrapper.launch`'s bind and the
   adapter's end, not traced here.

What would make it: a turns call (for example the host's `refusal(words, env, cwd)` of
each tool, as one public function) offered under a new interface, read by comms'
`_check_terminal`; the host's words changed to "run grok by itself" / "run muse by itself";
and the release of the claim on a host that exits refused. That is a small design of its
own across two packages. `moxi rounds fix back moxi
comms-terminal-refusal-says-leave-the-name-out-but-needs-one --reason ...` is owed.

### comms-tool-refusals-give-codex-only-a-code-word: made (f5b74992e)

`refused()` in packages/comms/src/moxi_comms/mcp/tools.py now puts the refusal's text,
the cure included, in the structured part as `message`, beside the code word as
`refusal`: the same shape the connector's refusals have (`{"refusal": code, ...,
"message": text}`, as tests/test_connector_front.py's `refusal_result` mirrors). The
output schemas cover only results that aren't errors, so no schema changes. With the
sentence there, a refusal never gives a code word alone, which is the second way the fix
allows; `moxi comms help` is unchanged.

- Tests: tests/test_mcp_tools.py reads `structured_content["message"] == text_of(got)`
  for a never-bound and a too-long refusal (red at the base: no such key): 60 passed;
  tests/test_mcp_endpoint.py, test_mcp_listen.py and test_asks.py: 187 passed.
- Changed test file: packages/comms/tests/test_mcp_tools.py.

### turns-opencode-host-waits-out-the-first-plugin-install: made (56b309fd2)

The launch's session request (`POST /session`, or the resume's `GET` or the fork's
`POST`), the first HTTP request a server takes, now goes through
`OpenCodeHarness._first_answer`: the request runs with a timeout of `FIRST_START_WAIT_S`
(900 s) on a thread of its own, and the host waits for it while the server runs (`alive`,
read every 0.1 s), failing at once with "the opencode server ended before it answered
(exit N)" when the server ends, and when the launch is stopped. Once it has taken
`FIRST_START_SAY_S` (5 s, as `run_opencode`'s waiting line) the host prints once to its
stderr, its terminal: "Waiting for OpenCode to make its first session: on a first start
it installs its plugins' packages first, which can take minutes on a slow network. Moxi
waits while its server runs, up to 15 minutes." Every other request keeps
`REQUEST_TIMEOUT`, 10 s. `Http` now reads `REQUEST_TIMEOUT` when it is made rather than
binding it as a default, so a test can shorten it. packages/turns/README.md is unchanged,
as the fix says.

- Files: src/moxi_turns/opencode_server.py, src/moxi_turns/opencode.py (and its
  docstring's "The session" paragraph); tests/fake_opencode.py (a `create_gate` that holds
  `POST /session`) and tests/test_opencode_host.py, which the fix doesn't name: the tests
  live there.
- Tests: two new tests in tests/test_opencode_host.py, the first session waited for past
  the request bound and said once, and a server that ends meanwhile failing the launch;
  both red at the base, green with the fix, 5 runs under -n 2 all green;
  test_opencode_host.py, test_opencode_server.py and test_opencode_host_process.py:
  170 passed.
- The bound of 15 minutes is my choice: 60 MB at about 0.5 Mbit/s. A decision, below.

### What the next slice must know

There is no next slice. Fixes 1 and 5 go back to wait (`moxi rounds fix back`), each
with the reason above.

## The touched packages' suites and the check

All at the tip 56b309fd2, in Chromium where a browser runs, as user `checker`, at -n 2:

- turns, whole suite (no browser): 8007 passed, 44 skipped, 11 min 11 s.
- comms, whole suite (no browser): 8918 passed, 76 skipped, 13 min 22 s.
- turns, `-m browser`: 86 passed, 2 min 38 s.
- comms, `-m browser`: tests/test_browser_page.py 64 passed (run at 5c87917e7; neither it
  nor what it reads changed after), and every other browser file 71 passed, 3 min 25 s.
- `moxi-dev check --static`, with the local `main` pointed at the base for the run (this
  clone's main is GitHub's old one) and put back after: every step passes but "tags",
  which refused only a stage tag in this report's slice heading, uncommitted then; reworded, and the report is
  in a commit of its own. `moxi-dev check --only lint packages/comms packages/turns`:
  sync pass, lint pass, exit 0. Names (`--only names`) and ruff passed on each commit's
  files before it.
- No red test anywhere, so none to compare with the base.
- No page changed (no web/, page.py or pagehandlers.py), so no render test is owed.
- `moxi rounds check` was not run (the queue sends it).

## Decisions

- **The first-session bound, 15 minutes** (minor; forecloses nothing). The fix asks for
  "a bound that fits a slow network"; 900 s fits 60 MB at about 0.5 Mbit/s. It is a module
  constant, not a setting: a setting would be a new surface the fix doesn't ask for.
- **The first-session wait covers resume and fork too** (minor; forecloses nothing).
  Whichever it is, it is the first request a server takes, which OpenCode answers only
  after the install.
- **The refused-delivery test's second message goes in at the idle boundary** (minor). The
  test no longer opens a person's turn before the second goes in: the adapter's design
  hands it in at the next idle boundary, and the test now proves that and the single
  refused text, both deterministic. Coverage of "a person's turn end releases mail after
  a refusal" was incidental there and stays in the file's other turn-end tests.
- **Only the fix-named "Leave the name out" words were in scope for fix 5**, and it was
  left out whole; the other host words that end "leave the name out" (Grok's and Muse's
  version and sandbox refusals) have the same fault and belong with it.
- **Without the skills** (commit, module-shaping): commit messages follow `git log`'s
  form, a `<package>: ` subject and a plain body, ending `[skip ci]`, no trailers; no
  public surface was added beyond two module constants of turns' opencode_server, listed
  in its `__all__` (in its order, which isn't marked sorted); no `moxi repo rules` run.
- No switch was added, and there is no deploy step.

## The cloud session

- **The notes copy.** /home/user/moxi-notes, beside the moxi checkout: 760 MB, 36,681
  files. Its clone's time can't be told from here (it was there before my first command).
  Read whole: notes/designs/fixes-turns-3/cloud-prompt-b1.md, brief-b1-build-1.md,
  base-b1-1.md, small-fixes.md, lead-notes.md, round-note.md, slices-b1.txt; the heads of
  queue-fxt3-b1-vb1.md and queue-fxt3-b1-rjudge.md (the check's and the render judge's
  briefs, to see what follows); and faults 2 and 7 of
  notes/reports/comms-stranger-2026-12-30/linux.md, read after the fixes were built, to
  check them (they agree: 2 min 23 s measured, inside the 15-minute bound).
- **Named and not there.** b1-build.md in the round folder (no earlier build; this file
  stands in for it). The commit and module-shaping skills (CONTRIBUTING.md and `git log`
  instead). The comms messages the fixes cite (`comms:4611686018427465486`,
  `3e327fc8@2026-12-29T20:10Z`) and the GitHub run logs (not opened): went on from the
  fixes' texts. No frozen design: the flow is fix and the commission reads nothing. Two
  source files fix 5 names don't exist in the repository (turns' terminal_host.py,
  comms' terminal.py); the fix says to check the names, and its section names the real
  ones.
- **Not done here that a builder on the lead's computer does:**
  - the rounds commands (claim, next, check, merge-target, finish, switch, fix back);
  - Windows (mini-2) and macOS (mac-1) runs, and Firefox and WebKit runs;
  - the commit step's `moxi repo rules` and its Commit-Check trailer;
  - the skills (commit, module-shaping);
  - a render set, and a look at a render test's picture (none owed: no page changed).
- **Installed or worked around**, about 5 minutes in all: uv set to trust the system
  certificates (/etc/uv/uv.toml), a `checker` user with uv and the CA bundle, tini from
  apt (under 1 min together); Chromium for Playwright by links from
  /opt/pw-browsers/*-1243 to the 1248 names Playwright asked for (1 min);
  `uv run` rebuilds the workspace's editable packages at each call after a chown (a few
  seconds a call); the GitHub base ref named first was gone, so the commit was fetched by
  its hash; `--static` takes no `--base`, so the local `main` was pointed at the base for
  its run and put back (1 min); one browser run lost to a stray flag of mine, run again
  (no cost but its 30 s).
- **Times (UTC).** First command 09:48:14; first push 09:56:29; last code push 10:19:39;
  the report's push is the last, at about 11:00. Of the about 72 minutes, about 50 went
  to test and check runs (the whole suites 24 min, browser runs 10 min, the static check
  3 min, the rest in single files and repeats).
- **Tokens**, taken at 10:57 UTC from this session's transcript
  (/root/.claude/projects/-home-user/<session>.jsonl), each assistant message counted once
  by its id: input_tokens 263, cache_read_input_tokens 22,824,601,
  cache_creation_input_tokens 213,600, output_tokens 70,699, requests 139.

## Hand-in

state: done
left: fix turns-codex-full-path-test-red-on-windows, left out: its cause wasn't established here; on mini-2 run `uv run --locked python -m pytest packages/turns/tests/test_codex_program.py -k test_with_a_full_path_set_the_host_and_the_pull_run_it -o log_cli=true --log-cli-level=INFO -p no:randomly` and read the pull's logged reason (see its section)
left: fix comms-terminal-refusal-says-leave-the-name-out-but-needs-one, left out: it needs a new turns call and interface for comms to refuse before the plan (see its section)
left: WebKit on macOS (mac-1): `uv run --locked python -m pytest packages/comms/tests/test_browser_page.py -m browser -k tab_reaches_steer_then_send --ui-browser webkit -p no:randomly`, to see Steer and Send reached with Option-Tab
left: Windows (mini-2), each changed test file: `uv run --locked python -m pytest packages/comms/tests/test_claude_adapter.py packages/comms/tests/test_mcp_tools.py -n 2` and `uv run --locked python -m pytest packages/turns/tests/test_terminal_grok.py packages/turns/tests/test_opencode_host.py -n 2`
left: macOS (mac-1), the same two commands
owed: `moxi rounds fix back moxi turns-codex-full-path-test-red-on-windows --reason TEXT` and `moxi rounds fix back moxi comms-terminal-refusal-says-leave-the-name-out-but-needs-one --reason TEXT`, before the finish
owed: Firefox and WebKit runs of comms' and turns' browser tests (`-m browser --ui-browser firefox`, `-m browser --ui-browser webkit`), and the scoped check (`moxi rounds check moxi/fixes-turns-3 B1 --wait`)

Five fixes are built, one commit each: ff3f388fd, 5c87917e7, 66e733ad3, f5b74992e,
56b309fd2, on claude/cloud-build-fxt3-b1, all pushed; this report is the commit after
them. Nothing is in the tree uncommitted. The turns and comms suites and their Chromium
browser tests are green at the tip. Changed test files, for the lead's runs:
packages/comms/tests/test_claude_adapter.py, packages/comms/tests/test_browser_page.py,
packages/comms/tests/test_mcp_tools.py, packages/turns/tests/test_terminal_grok.py (with
packages/turns/tests/fake_grok_leader.py), packages/turns/tests/test_opencode_host.py (with
packages/turns/tests/fake_opencode.py). The brief's builder finishes; hand-in all the same:
the lead queues the check and the finish.
