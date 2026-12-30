# B4 build (previous-panel), cloud session

Stage B4 of moxi/relaunch-and-previous, built in one cloud session on branch
`claude/cloud-build-rap-b4`, from de0848a2b0a40b49076b34d2586be879501f83b6. Three slices,
in the brief's order, each committed and pushed with its tests green. This file stands in
for the round folder's b4-build.md.

## S1: the plugin of its own, loaded only on a Claude Code that has panes

Commit cb4daa521 (turns: a third Claude plugin, loaded only on a Claude Code with panes).

What it built:
- `packages/turns/src/moxi_turns/claude/moxi-turns-previous/`: its manifest (version 0.1.0,
  `dependencies: ["moxi-turns"]`), `hooks/hooks.json` naming `./register.tsx`, a module
  that only passes the session's start in this slice, and its own test file. The
  marketplace file lists it third.
- The version rule in one place, `claude_setup.has_panes(version_text)`: `PANES_CLAUDE =
  (2, 1, 351)` or newer; a version that can't be read (no `X.Y.Z`, a failed or timed-out
  `claude --version`) counts as older. `claude_has_panes(claude)` runs `claude --version`
  bounded by 10 s.
- What turns places and loads: SETUP (`install_plugins`) installs the runner and the
  gate as before and `moxi-turns-previous@moxi-turns` only on a Claude Code with panes;
  elsewhere it prints one line, "skipped moxi-turns-previous@moxi-turns: this Claude Code
  has no panes (they need 2.1.351), so /previous is left out". A launch
  (`launch_additions("claude", ...)`) adds a third `--plugin-dir` only when the `claude`
  the launch's `PATH` finds (else this process's) has panes:
  `claude_plugin_dirs(claude=None)` keeps its two folders for callers that name no
  program (the headless host's `guard_check` among them, unchanged). A placed copy that
  lacks the folder loads the two, with a warning in the log.
- `volatile_paths` and the doctor's rows count the third plugin: a row
  `claude plugin moxi-turns-previous` whose detail ends "loaded only on Claude Code
  2.1.351 or newer", and the not-installed rows name it.
- The wheel: the hatch config already ships `claude/` whole but each plugin's tests;
  a test pins that config, and a build test reads the built wheel's names.
- The runner and the gate are unchanged, and a test pins that neither names a `ui.`
  event.
- comms' tests (conftest's `turns_plugins`, `test_claude_launch.py`,
  `test_roster_snapshot.py`) read the plugin-dir words from turns' additions
  (`turns_plugin_words`) instead of naming two folders, since on a machine whose
  `claude` has panes they are three.

Tests added or changed: `test_additions.py`
(`test_claude_gets_the_previous_plugin_only_on_a_claude_code_with_panes` x6,
`test_claude_reads_the_version_of_the_claude_on_the_launchs_path`,
`test_claude_without_a_readable_version_gets_the_runner_and_the_gate`);
`test_claude_setup.py` (`test_claude_plugin_dirs_adds_the_previous_plugin_for_a_claude_code_with_panes`
x3, `test_claude_plugin_dirs_on_a_copy_without_the_previous_plugin_loads_the_two`,
`test_claude_has_panes_is_false_for_a_program_that_cant_run`,
`test_setup_installs_the_previous_plugin_only_on_a_claude_code_with_panes`,
`test_the_version_rule_counts_one_that_cant_be_read_as_older` x10; the volatile-paths,
row and call-list tests updated: the stand-in's `--version` call is filtered out of the
call lists); `test_claude_plugins.py` (three plugins in the marketplace,
`test_only_the_previous_plugin_names_a_pane_event`,
`test_the_wheel_keeps_every_plugin_but_their_tests`); `test_doctor.py` (the not-installed
rows); `test_install_without_claude.py`
(`test_the_turns_wheel_carries_all_three_claude_plugins_and_none_of_their_tests`, marked
build); conftest's test marketplace holds the third plugin.

Runs (this cloud machine, Linux, 4 cores, -n 2): turns' `test_additions.py`,
`test_claude_setup.py`, `test_claude_plugins.py`, `test_doctor.py`: 304 passed, 8 skipped;
`test_claude_plugins.py` with Claude Code 2.1.358 on PATH and `-m 'slow or not slow'`
(`claude plugin validate` and `claude plugin test` on each plugin): 16 passed; the
wheel test with `-m build -k wheel_carries`: 1 passed; comms' `test_claude_launch.py` and
`test_roster_snapshot.py`, once with no `claude` on PATH and once with 2.1.358 on it:
120 passed, 5 skipped each. `moxi-dev check --only` names, refs, ruff, pronouns, machine,
times and starts on turns and comms: clean.

For the next slice: the plugin's module is `register.tsx` (JSX for the pane); the
endpoint knows nothing of it yet.

## S2: /previous

Commit bb374984c (turns: /previous opens the session this one replaced in Claude Code's
panel).

What it built:
- Registered only where sessions is installed: a new mod.sock path, `/ask/previous`
  (`claude_leg.PATH_PREVIOUS`, in `PATHS`, documented in the leg's docstring), answered by
  `claude_endpoint.previous_programs()`: `{moxi_command, launcher, memory, sessions}`, the
  absolute `paths.script("moxi")` only with sessions installed. The plugin asks it at
  each session start once the runner's `endpoint` mark is in `$.state` (it looks every
  500 ms, 60 times), and registers `/previous` (`immediate: true`) only for an absolute
  command with sessions. An older endpoint answers 400 there: nothing is registered. The
  leg number is unchanged: the runner does not use the path.
- Which session: `[moxi, launcher, previous, --json]` by the absolute command, read by
  its `session_id` (a non-empty string), never by the answer being there. `order-unknown`
  is one line and opens nothing; another reason is one line too. Only a none with no
  reason, or no launcher, runs `[moxi, memory, list, --limit, 1, --json]` and reads its
  first `sessions` entry (its `harness` passed on as `--harness`). With neither: "No
  earlier session of this seat is known." A refusal (exit not 0) answers with the first
  line the program said on stderr: the launcher's own words for a caller it does not
  know. A program that can't be run (`$.process.run` rejects) is one line.
- What is shown: `[moxi, sessions, read, ID, --turns, N]`'s stdout. The lines before the
  first blank line are the read's header; the rows after it are drawn as plain `Text`
  rows, one line each, under one bold header row: the read's first line (which names the
  harness, the session and its title) and "last row TIME", the time of the last row on
  the page. The reader's stderr lines (a read not redacted says so) and its size-limit
  line are dim rows under it. A reader that refuses answers the command with its words
  and opens nothing.
- Open and close: opened with `{id, title}` only, no placement, then `$.ui.scroll({in,
  to: 'end'})`; a scroll Claude Code refuses is logged, not an error. Typed again with the
  panel listed in `$.ui.panes()`, it closes; no flag of the plugin's says whether it is
  open. On the main screen (`presentation.isFullscreen === false`) the answer has a
  second line: "It is a box above the prompt because this session is on Claude Code's
  main screen; "tui": "fullscreen" in your Claude Code settings.json puts it beside the
  transcript from the next start." It does not name `/tui`; Moxi sets nothing.
- It starts no turn: the command answers itself, never calls `next`, and submits no
  prompt.

Tests: `moxi-turns-previous/tests/previous.test.ts` (20 under `claude plugin test`: where
it is registered, x4; each answer for which session; the drawing as plain rows with no
Markdown and no Input; open, close, and open again after a close by the mark; the
main-screen line; words after it; no turn); `test_claude_life.py`
(`test_the_previous_ask_names_the_moxi_command_only_with_sessions` x4,
`test_the_previous_ask_names_no_command_where_no_moxi_script_is_installed`).

Runs: `test_claude_life.py`, `test_claude_plugins.py` (with Claude Code, slow included),
`test_claude_endpoint.py`, `test_guard_run.py`: 410 passed, 7 skipped. `claude plugin
test` of the plugin: 20 pass. The `--only` checks on turns: clean (one names finding in a
test's name, fixed before the commit).

For the next slice: the page read was a fixed `--turns 5`; the drawing has no controls.

## S3: paging, README and CHANGELOG

Commit 5c0a705fe (turns: /previous pages the session back and forward, 80,000 characters
at a time).

What it built:
- A page (`fit`): the most whole turns, counted back from a position, whose rows fit in
  80,000 characters. It reads 5 turns, then asks again with fewer (a page too big) or
  more (a page that fits while earlier turns exist), scaled by the size it got, never
  past 50 (the reader's cap) or a count known not to fit, in at most 6 reads. A read is
  always of a number of turns, never `--all`. A single turn longer than a page: its last
  80,000 characters, from a line's start, under the line "The start of this turn is cut:
  it holds N characters, and the last M are shown. moxi sessions read ID --turns 1
  [--before-position P] [--harness H] prints it whole."
- Paging: "Earlier turns" (a Button keyed `earlier`, at the top, when the read printed a
  `position`) and `/previous earlier` read the page before that position; "Later turns"
  (keyed `later`, at the bottom, when a later page was left) goes back to the page it
  came from, from a stack of the positions read before. One page is held and drawn at a
  time. Where a page starts: after Earlier, scrolled to its end, where it meets the page
  just read; after Later, scrolled to its top (`to: {key: 'top'}`, the header's Box).
  `/previous earlier` with the panel closed says so and opens nothing; at the first page
  it says no turns are earlier.
- The session is fixed while the panel is open: the page and its session live in the
  module, not in `$.state`, so a `/clear` (which empties `$.state`) changes nothing of it,
  and paging never asks the launcher again. A change of page bumps the plugin's one
  `$.state` value, `drawn`, which the pane reads, so a typed `/previous earlier` draws it
  again; the value is declared in the plugin's types contract (`types/index.d.ts`), as
  `claude plugin validate` asks.
- README: three paragraphs after `/relaunch`'s, and the install and launch paragraphs.
  CHANGELOG: one bullet.

Tests: `moxi-turns-previous/tests/paging.test.ts` (8: the page is the most whole turns
that fit, for three sessions of different turn sizes, against an independent count;
back to the first page and forward again, the pages together the whole session in order
with no turn twice or left out; `/previous earlier`; earlier with the panel closed; the
long turn's cut line, its kept end and the whole turns of the page before it; paging after
a `/clear` reads the first session and asks the launcher once). The kit moved to
`tests/world.ts`, shared by both test files.

Runs: `claude plugin test` of the plugin: 28 pass. `test_claude_plugins.py` with Claude
Code, slow included: 16 passed (`claude plugin validate` failed once on the undeclared
state value; fixed before the commit). The `--only` checks on turns: clean.

## Hand-in runs

All on this cloud machine (Linux, 4 cores), at -n 2, one run at a time, at the tip
5c0a705fe:
- turns, whole suite: 8035 passed, 45 skipped, 0 failed (10:49). At the base, before any
  change: 8004 passed, 44 skipped (11:16).
- comms, whole suite: 8918 passed, 76 skipped, 0 failed (13:14).
- turns, `-m browser` in Chromium: 86 passed (3:15).
- comms, `-m browser` in Chromium: 135 passed (8:17).
- `moxi-dev check --only lint packages/turns packages/comms`: pass (import rules kept,
  deptry clean).
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine,
  times, reads, starts pass). It compared against the clone's local `main`, which is
  older than this build's base, so it read more than this build.
- The plugins' own tests under `claude plugin test` (Claude Code 2.1.358 here): runner and
  gate as before, `moxi-turns-previous` 28 pass; `claude plugin validate` passes on the
  marketplace and each plugin. A plain run of turns' suite skips these, since its
  `PATH` held no `claude`; they ran through `test_claude_plugins.py` with Claude Code put
  on `PATH`.
- No timed test was added or changed: the five repeats are not owed. No test was red.

## Decisions the design left open

- **Where `/previous`'s plugin gets the Moxi command: a new mod.sock path,
  `/ask/previous`, answered by the runner's endpoint.** The design says the command is
  started by the absolute path the endpoint gives, and the runner names no new event.
  The plugin reads the runner's mod.sock path from the runner's `$.state`, as the gate
  does. Weight: minor; a new leg path with no new leg number. Forecloses nothing: an
  older endpoint answers 400 and the plugin registers nothing.
- **Registration waits for the endpoint.** The plugin asks at each start until the
  runner's mark is there (up to 30 s), so `/previous` appears a moment after the session
  starts, not with it. Minor.
- **The runner is unchanged, so its own-command rule does not name `/previous`.** The
  slice list says the runner and the gate stay unchanged, and T9 found a command a
  plugin answers with text raises no `prompt.submit` in another plugin's hook. So no turn
  is pinned from the plugin's side (it answers itself and submits nothing), not by a line
  in the runner. Not known: whether Claude Code raises the classic `UserPromptSubmit` for
  a plugin's command; if it does, the runner would count `/previous` as the person's line
  and end a standing `/relaunch` ask. Weight: major until the live check below says it
  does not; the fix, if needed, is one name in the runner's `ownCommand` and a runner
  version bump. Forecloses nothing.
- **The header row** is the read's first line (harness, session id, title) and the time
  of the last row on the page; the read's `directory`, `read from`, `showing` and
  `position` lines are not drawn. Minor.
- **A reader that gives nothing** (exit not 0) answers the command with its words and
  opens no panel, rather than a panel holding only them. Minor.
- **The main-screen line** is given for `presentation.isFullscreen === false` alone, not
  for a fullscreen session under 110 columns (also a box above the prompt there, but not
  because of the account's layout). Minor.
- **Where a page starts** after paging: Earlier at its end, Later at its top (the note
  asked for the choice to be said).
- **`/previous earlier` with the panel closed** says so and opens nothing, rather than
  opening the page before the last. Minor.
- **The launch reads the version of the `claude` its environment's `PATH` finds**, which
  is the program the launcher starts there (`targets.py` looks it up the same way). Comms'
  wrapper given `--claude PATH` still has turns read the one on `PATH`; where those differ,
  the third folder follows `PATH`'s. Minor; forecloses nothing.
- **comms' tests changed** (three files, tests only) so they hold on a machine whose
  `claude` has panes. The brief keeps this build to turns; the note names comms' tests
  among the files to go through.
- No switch: nothing added is off by default, and nothing needs a step after landing
  beyond `moxi install turns`, which installs the third plugin at user scope on a new
  enough Claude Code.

## Owed

- The live proof (the lead's machine): in a throwaway fullscreen session at 200 columns,
  type `/previous`: the panel opens on the right at the end of the replaced session;
  press "Earlier turns" twice and "Later turns" once, type `/previous earlier`, then
  `/previous` to close; keep the screen text. The same at 100 columns (a box above the
  prompt), and in a session on the main screen (the answer's second line). In the same
  session, with `/relaunch` typed first, check that `/previous` adds no turn to the
  endpoint's record and leaves the ask standing (`Session.relaunch_ask`). A Claude Code
  older than 2.1.351 (2.1.296): `moxi install turns` says it skipped the plugin, a launch
  names two `--plugin-dir`, and turns' guards and deliveries run as before.
- Windows (mini-2), from the checkout:
  `uv run --locked python -m pytest packages/turns/tests/test_additions.py packages/turns/tests/test_claude_setup.py packages/turns/tests/test_claude_plugins.py packages/turns/tests/test_claude_life.py packages/turns/tests/test_doctor.py -m "slow or not slow" -n 2`,
  then `uv run --locked python -m pytest packages/comms/tests/test_claude_launch.py packages/comms/tests/test_roster_snapshot.py -n 2`,
  and one `/previous` open and close in a Claude Code session there.
- macOS (mac-1): the same two commands, and one open and close.
- Firefox and WebKit runs and a render set: none owed by this build; it changes no page's
  files (no `web/`, `page.py` or `pagehandlers.py`).

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the checkout; 761M, 36,678 files. Its
  clone came with the session, so its time can't be told. Read: `cloud-prompt-b4.md`,
  `brief-b4-build-1.md`, `note-b4.md`, `slices-b4.txt`, `design.md` (sections 1, 5, 6, 7
  and the data block), `facts.md` (F38 to F54, F62 to F66), `live-try-1.md` (whole),
  `turns-read-v1.md` ("Where the sections are wrong"), `lead-notes.md` (the lines on B4),
  `round-note.md` (the lines on B4), and the head of `base-b4-1.md`. Every file I was
  sent to was there; no picture was named.
- Not done here that a builder on the lead's machine does: no `moxi rounds` command
  (claim, next, check, merge-target, finish, switch); no run on mini-2 or mac-1 and no
  `moxi remote run`; the commit step without `moxi repo rules` and its Commit-Check
  trailer (messages in the repo's style, ending `[skip ci]`); no skill (CONTRIBUTING.md
  read in place of the commit and module-shaping skills: names, comments, the CHANGELOG
  rule, unmarked lists added to as written); no live Claude Code session.
- Installed or worked around: uv's `native-tls` and a `checker` user for the tests, tini
  (apt), about 2 minutes; Playwright's Chromium 1248 linked to the preinstalled 1243,
  under a minute. Claude Code's plugin API types are not in the repo or laid by
  `claude plugin test`: I read the pane API from the facts and from the examples inside
  the Claude Code binary, and tried the test kit in a throwaway mod in scratch, about 15
  minutes. The kit has no answer for `$.ui.scroll`, so the plugin treats a refused
  scroll as a logged miss and no test sees the scroll. `moxi-dev check --static` takes no
  `--base`, and the local `main` is older than the base.
- Times (UTC): first command 10:04:32; last push at the end of this report's commit,
  about 11:28. Test and check runs: about 55 minutes of the wall time (two of them, the
  baseline and the S1 checks, ran beside reading and writing).
- Tokens (summed once per message id from this session's transcript, at 11:26 UTC):
  input 366, cache read 42,326,754, cache creation 311,628, output 121,261; 194
  requests.

## Hand-in

state: done
left: none
owed: the live proof in a Claude Code session: the panel opened, paged back and forward and closed in a fullscreen session at 200 and at 100 columns and in a main-screen session, with the screen text kept, and that a typed /previous adds no turn to the endpoint's record and leaves a standing /relaunch ask (steps under Owed)
owed: a Claude Code older than panes (2.1.296) loads turns without the plugin: moxi install turns says it skipped moxi-turns-previous, a launch names two --plugin-dir, guards and deliveries run as before
owed: Windows (mini-2): uv run --locked python -m pytest packages/turns/tests/test_additions.py packages/turns/tests/test_claude_setup.py packages/turns/tests/test_claude_plugins.py packages/turns/tests/test_claude_life.py packages/turns/tests/test_doctor.py -m "slow or not slow" -n 2; uv run --locked python -m pytest packages/comms/tests/test_claude_launch.py packages/comms/tests/test_roster_snapshot.py -n 2; one /previous open and close
owed: macOS (mac-1): the same two commands and one /previous open and close
owed: moxi rounds check moxi/relaunch-and-previous B4 --wait at the tip, then the finish by the queue

The three slices are built and pushed on `claude/cloud-build-rap-b4`: S1 cb4daa521, S2
bb374984c, S3 5c0a705fe, over the notes commit 9b2677393. Nothing is left in the tree
uncommitted but this report, which is its own last commit. The one decision to weigh
before the live proof is the runner left unchanged (Decisions, third item): if Claude
Code raises the classic `UserPromptSubmit` for a plugin's command, `/previous` would end
a standing `/relaunch` ask, and the runner's `ownCommand` needs the name.
