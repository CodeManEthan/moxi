# B7 build: comms says that the Codex wrapper runs on Windows

Stage B7 of codex-host-windows, built in a cloud session on branch
`claude/cloud-build-chw-b7` from base `ccdc120276c9c1ae4d0bf856d93adb2022609384`. Package
comms only. One slice, S1.

**First, as the note asks:** the wrapper's code needs no change. `codex_wrapper._host_refusal`
already asks `moxi_turns.codex_host_refusal` through `getattr` and repeats its sentence; the
doctor's `codex` row does the same. `src/moxi_comms/cli.py` needs no change either: its two
lines under `codex` are the refusal (turns' sentence) and `CODEX_SANDBOX_UNPROVED`, which
stays by the note. So five of section 8's six files changed; `cli.py` didn't.

## S1: comms says that the Codex wrapper runs on Windows

Commit `5b34e6821` (`comms: say that the Codex wrapper runs on Windows`).

### What changed

- `packages/comms/README.md`, three places, read as they stand at the base:
  - The Windows paragraph under Install: the wrapper runs on Linux, macOS and Windows; it runs
    under turns' Codex host, so on Windows it starts with a moxi-turns whose README says that host
    runs there; where turns says its host can't start, `moxi comms codex` exits 1 with turns'
    reason and the doctor gives it under `codex`. Mail reaches a Codex session on Windows at turn
    boundaries. The sandbox sentence stays as it was.
  - Status table, "Windows: the Codex wrapper": `experimental, with a turns whose Codex host runs
    there: mail reaches the session; the agent's shell reaching comms' pipe from Codex's sandbox
    isn't proved yet` (was `not yet: ...`).
  - Command table, `moxi comms codex`: `(experimental; on Windows with a turns whose Codex host
    runs there)` (was `for Windows see the status table`).
  - comms names no Windows release, no Codex version and no path length: it points to turns.
- `packages/comms/CHANGELOG.md`, Unreleased: the entry on Claude Code mail on Windows no longer
  lists the Codex wrapper as unavailable (that entry is unreleased, so it is corrected in place);
  a new entry says `moxi comms codex` starts on Windows with such a turns, mail reaches the session,
  the refusal is turns' reason on every system, and the doctor's sandbox line still stands.
  Released "Known problem" entries are untouched.
- `packages/comms/tests/test_doctor.py`: the refusal stand-in is `STAND_IN_REFUSAL`, a reason that
  names no system (was "it doesn't run on Windows yet"); new
  `test_the_codex_row_says_nothing_of_a_refusal_where_turns_gives_none`: with turns giving None,
  the doctor prints no refused line, on every system, and the line after `codex` is the sandbox
  line on Windows alone.
- `packages/comms/tests/test_codex_wrapper.py`: the same stand-in in
  `test_a_turns_host_refusal_stops_before_the_extra_question` and
  `test_the_wrapper_prints_turns_host_refusal_and_exits_error`. The other Windows tests
  (`test_on_windows_the_wrapper_starts_the_host_through_its_launcher_and_finds_it`, the spec and
  adapter tests) already take a host on Windows; `run_wrapper` keeps its stand-ins for
  `codex_host_available` and `codex_host_refusal`, since the test supplies its own host and must
  not depend on the test machine's Codex.
- `packages/comms/tests/test_codex_turns_host.py`: the file-wide Windows skip ("the Codex wrapper
  forks its adapter, and turns' Codex host serves Unix sockets, which Python has none of there")
  was no longer true on either count (the wrapper spawns and waits on Windows; turns' host has
  its Winsock link). Each test now carries its own skip, built from three named reasons:
  - all four: the stand-in Codex (`fake_codex.install`) is a `#!/bin/sh` script, and its
    app-server listens on a Python `AF_UNIX` socket, which Python on Windows lacks;
  - all four: they stop the wrapper with SIGTERM and want exit 0, which Windows' TerminateProcess
    doesn't give (exit 1);
  - `test_mail_sent_through_the_daemon_reaches_the_hosted_thread_and_settles` and
    `test_a_launch_without_comms_start_text_starts_its_thread_and_takes_mail` also end the turn
    through the stand-in's control socket (`control_call`), another Python `AF_UNIX` socket.
  - `test_the_wrapper_runs_turns_real_host_and_passes_the_roster_options` and
    `test_a_launch_told_to_resume_resumes_the_thread_under_the_same_name`: the first two reasons.
  None can run on Windows as the file stands. Making them run needs comms' `tests/fake_codex.py`
  to serve its app-server through turns' Winsock link (as turns' own stand-in does) and a Windows
  stop (a console break or the lifeline) in place of SIGTERM: `fake_codex.py` is not among the
  stage's six files, so that is left (see Decisions).

### Tests and checks (sandbox, Linux, Python 3.12, user checker, -n 2)

| Run | Result |
|---|---|
| comms whole suite at the base `ccdc120` | 8928 passed, 76 skipped, 791 s |
| the three touched test files at the tip | 121 passed, 3 skipped, 19 s |
| `test_codex_turns_host.py` + the new doctor test, five times | 5 passed each run (10 to 22 s) |
| comms whole suite at the tip `5b34e6821` | 8929 passed, 76 skipped, 802 s |
| comms browser tests, Chromium, part 1 (six `test_browser_*` files) | 96 passed, 320 s |
| comms browser tests, Chromium, part 2 (five files) | 39 passed, 137 s |
| `moxi-dev check --only names/refs/pronouns/machine/ruff packages/comms` | all clean |
| `moxi-dev check --static` (local `main` pointed at the base, see the cloud section) | tags, refs, names, ruff, release, pronouns, machine, times, reads, starts pass; exit 0 |
| `moxi-dev check --only lint packages/comms` | sync pass, lint pass, exit 0 |

No test is red, at the base or the tip.

### What the next slice must know

There is none. The live proof B7.W1 decides two endings, below.

## If mail doesn't arrive (B7.W1's first half fails), sentence by sentence

- README, Windows paragraph: "The Codex wrapper runs on Linux, macOS and Windows." stays.
  "It runs under turns' Codex host, so on Windows it starts with a moxi-turns whose README says
  that host runs there; where turns says its host can't start, ..." stays. "Mail reaches a Codex
  session on Windows at turn boundaries, as it does on Linux and macOS." becomes "Mail into a
  Codex session on Windows has not been seen working yet." The sandbox sentence stays.
- README status row: `experimental, with a turns whose Codex host runs there: mail reaches the
  session; ...` becomes `experimental, with a turns whose Codex host runs there: the session
  starts, but mail into it is unproved; the agent's shell reaching comms' pipe from Codex's
  sandbox isn't proved yet`.
- README command line: stays (it claims only that it starts).
- CHANGELOG new entry: "... and mail reaches the session at turn boundaries." becomes "...; mail
  into the session there has not been seen working yet." The rest stays.
- Tests: none asserts README prose; nothing changes.

## The doctor's sandbox line: both endings, ready to use

**If the agent's shell reaches comms' pipe from Codex's sandbox:**
- `src/moxi_comms/cli.py`: remove `CODEX_SANDBOX_UNPROVED` and its two lines
  (`if sys.platform == "win32": row("", CODEX_SANDBOX_UNPROVED)`).
- `tests/test_doctor.py`: remove
  `test_on_windows_the_codex_row_says_its_sandbox_reaching_the_pipe_is_unproved`; in
  `test_the_codex_row_says_nothing_of_a_refusal_where_turns_gives_none` drop the last two lines
  (the `after` check), or assert `after` is not indented under `codex`.
- README Windows paragraph: "Codex's sandbox isn't proved to let the agent's shell reach comms'
  pipe (it was refused when checked over SSH)." becomes "The agent's shell reaches comms' pipe
  from Codex's sandbox." Status row: drop "; the agent's shell reaching comms' pipe from Codex's
  sandbox isn't proved yet". CHANGELOG: the last sentence of the new entry becomes "The agent's
  shell reaches comms' named pipe from Codex's sandbox, so the doctor no longer warns about it."

**If it doesn't:**
- `cli.py`: `CODEX_SANDBOX_UNPROVED` is renamed `CODEX_SANDBOX_REFUSED` with the text
  `"on Windows, Codex's sandbox doesn't let the agent's shell reach comms' named pipe: send with
  comms' tools, or run the session with sandbox danger-full-access"` (the fix wording is the
  lead's call; the tools route is what holds); its comment "#: The doctor's line under `codex` on
  Windows: what a real machine showed." The test renames to
  `test_on_windows_the_codex_row_says_its_sandbox_doesnt_reach_the_pipe` and reads the new name.
- README: "Codex's sandbox doesn't let the agent's shell reach comms' pipe, so the agent sends
  with comms' tools there." Status row: "...; the agent's shell can't reach comms' pipe from
  Codex's sandbox". CHANGELOG last sentence: "The doctor says that Codex's sandbox doesn't let the
  agent's shell reach comms' named pipe."

## Decisions the design left open

1. **`cli.py` unchanged** (light; forecloses nothing). The design names it among six files; the
   note keeps the sandbox line, and the refusal line already repeats turns. Nothing else in it
   takes Windows for a system without the host.
2. **The refusal stand-in names no system** (light). "it doesn't run on Windows yet" was turns'
   sentence before B6; the tests prove only that comms repeats turns' sentence, so the stand-in is
   now neutral (`the app-server's socket path is too long here`).
3. **`test_codex_turns_host.py` stays skipped on Windows, test by test** (medium; forecloses
   nothing). Running it there needs `tests/fake_codex.py` (outside the six files) to listen
   through turns' Winsock link and a stop Windows gives cleanly. Left for a follow-up; the reasons
   are in each skip.
4. **README for the pass case** (per the note); the fail texts are above.
5. **The unreleased CHANGELOG entry corrected in place** (light): it said the Codex wrapper is
   unavailable on Windows, which this stage makes untrue, and it is not released.

No switch, no deploy step.

## The cloud session

- **The notes copy**: `/home/user/moxi-notes`, 769M, 37065 files (git ls-files, the same count
  on disk). Its clone time can't be told from here. Read: `notes/designs/codex-host-windows/`
  `cloud-prompt-b7.md`, `brief-b7-build-2.md`, `base-b7-2.md` (its head), `note-b7.md`,
  `design.md` (sections 1 to 3, 7 and 8), `b6-build.md` (headings and its last hand-in and fix
  pass), `lead-notes.md` (the B7 lines). Missing: nothing I was sent to. The brief's
  `b7-build.md` doesn't exist yet (this report stands for it).
- **What this session could not do**:
  - the rounds commands (claim, next, check, merge-target, finish, switch);
  - the test machines mini-2 and mac-1, and `moxi remote run`;
  - the commit skill's step (`moxi repo rules`, its Commit-Check trailer): committed in the
    repo's style with no trailers, last line `[skip ci]`;
  - skills (module-shaping, commit): CONTRIBUTING.md read instead; no public surface is added or
    moved, so module-shaping has nothing to shape here;
  - the live proof B7.W1 (a signed-in Codex on Windows).
- **Installed or worked around**: uv native-tls config, user `checker`, uv and the CA bundle
  copied, safe.directory, tini from apt (about 1 min together); the venv's first build (about
  1 min, inside the baseline run); Chromium 1243 symlinked as Playwright's 1248 and headless
  shell (under 1 min); `moxi-dev check --static` takes no `--base` and the clone's `main` is
  GitHub's old main, so the local `main` ref was pointed at the base (never pushed; 1 min).
- **Times (UTC)**: first command 16:26:48; last push at the report commit, about 17:10. Test and
  check runs took about 37 minutes of the 44 (baseline 13, tip suite 13, browser 8, static 3,
  the rest under 2).
- **Tokens** (taken 17:08 UTC, from
  `/root/.claude/projects/-home-user/<session>.jsonl`, once per message id): input 96,
  cache read 5,343,750, cache creation 112,915, output 22,454, requests 51.

## Hand-in

state: done
left: none
owed: B7.W1 on mini-2, signed in: a comms message reaches a live Codex session under `moxi comms codex`, and the agent's shell reaches comms' pipe from Codex's sandbox; then apply one ending of each of the two sections above
owed: Windows run (mini-2): `uv run --locked python -m pytest packages/comms/tests/test_doctor.py packages/comms/tests/test_codex_wrapper.py packages/comms/tests/test_codex_turns_host.py -n 2` (expect the four turns-host tests skipped with their reasons)
owed: macOS run (mac-1): the same command
owed: Windows and macOS comms whole suite: `uv run --locked python -m pytest packages/comms -n 2`
owed: Firefox and WebKit runs of comms' browser tests: `uv run --locked python -m pytest packages/comms -m browser --browser firefox --browser webkit -n 2`
owed: the scoped cloud check: `moxi rounds check moxi/codex-host-windows B7 --wait`

The slice is in `5b34e6821`. No page changed, so no render test is owed. The build's finish
waits on B7.W1 (an open blocker in the check, by the design). The lead queues the finish.
