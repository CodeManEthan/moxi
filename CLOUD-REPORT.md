## Fix pass (upc-b5-f1)

Builder: a cloud session, on branch `claude/cloud-build-upc-b5-f1`, from e4f97ad669 (the
first cloud builder's tip; the same files as ece04817a0). Two commits, then this report:

- cdd3472c5 `connector: the page acts' tests hold on Windows too` (points 1 and 2)
- 51e25a749 `connector: enable leaves a server that is still starting` (point 3)

Every change is under `packages/connector`. Nothing outside the scope was changed. Nothing
outside the scope needed changing either.

### Point 1: `b"held\n"` on Windows

`tests/test_uipage_shut.py` and `tests/test_uipage_address.py` now compare
`holder.stdout.readline().strip()` with `b"held"`. I went through every test file this
build added or changed (`git diff --name-only 4deba3e78 e4f97ad669 -- packages/connector`)
for other line compares. The only other one is `test_uipage_acts_server.py`'s
`rb"ready [0-9a-f]{32}\n"`. That line comes from ui's `loopback/serve.py`, which writes
`ready <id>` and one LF to the stdout's bytes, below the text layer, so no CR shows up on
Windows. It was not among the reds, and I left it as it is.

### Point 2: the env check on Windows (no fault of the product)

The cause: `moxi.paths` places the state folder from `MOXI_<M>_STATE_HOME`,
`MOXI_<M>_HOME` or `MOXI_HOME`, and failing those from the platform default. On Windows
that default is `<Local>\moxi\state\M`. `<Local>` is `WIN_PD_OVERRIDE_LOCAL_APPDATA`, or
else the shell's known folder (`paths.windows_dirs`; it never reads `LOCALAPPDATA`).
`XDG_STATE_HOME` is read only on Linux and macOS. ui's check (`moxi_ui.terminal.check`)
works out connector's `places` (`Layout.state_dir/config_dir/runtime_dir`) under the
recorded environment and under this process's environment, and compares the two. On
Windows a terminal whose `XDG_STATE_HOME` differs therefore places every folder in the
same spot, and 202 is the right answer. **A differing environment that matters on Windows
is not let through.** No variable that moves a folder escapes the check, because the check
compares the resolved folders, not the variables. So this is no fault of the product.

The fix: the test now sets `MOXI_HOME` to another folder in the terminal's environment.
`MOXI_HOME` places every module's folders on every system, and the test fence sets no
module home that would come before it. So the 422 is proven on Windows too. This is shown
here on Linux; the Windows run is owed (below).

### Point 3: `enable` and a server that is still starting (lead-notes #b5-slow-start)

`cli._on` now follows the ruling's four steps:
1. After it sets the switch it asks for up to `ENABLE_WAIT` = 5 s, as before.
2. With no answer it reads the unit once: `listen.server_unit_state()`, the daemon's own
   row from `moxi.units.status`, read the way `socket_unit_state` reads the socket row (a
   thread, at most `UNIT_READ_WAIT` 2 s; a raise, a timeout or no row gives `unknown`). Two
   cases:
   - `active` or `unknown`: it prints `The connector's server is still starting.`
     (`STILL_STARTING`) to stderr and asks until `STARTING_WAIT` = 30 s after step 1
     began.
   - Any other state: it goes straight on to the restart.
3. After a restart it asks for up to `RESTART_WAIT` = 30 s (was 10). With no answer it
   exits 1, as before.
4. Right before any restart, `_answers(0)` asks once more. That always makes one ask.

The clock is `cli._now`/`cli._sleep`, so tests can stand in for it. `socket_unit_state`
and the new `server_unit_state` share one reader, `listen._unit_state(kind, …)`. The
`socket_unit_state` it gives is unchanged.

Tests (`tests/test_enable.py`). They use the real 5/30/30 s, a fake clock that moves only
when `enable` sleeps between asks, and a stand-in for `moxi.units.status`:
- a running unit that answers after 12 s: no restart, no `started again` line,
  exactly one read at 5 s, exit 0
- a stopped unit: restarted once, at 5 s
- a running one that never answers: one restart, at 30 s, then exit 1 at 60 s, with
  stderr `STILL_STARTING`, the restart's line, `STILL_DOWN` and the fix
- an unreadable state (the read raises): treated as running, no restart
- a server that answers just before the restart: left alone. Two cases: a stopped unit
  whose server begins to answer while the unit is read, and a running one that begins
  after the last ask of the 30 s
- a restarted one that answers after 20 s: exit 0, at 25 s, `started again` first

In the old tests, `World` now stands in for the unit's state too: inactive for
"stopped", active for "hangs", which is given a quick `STARTING_WAIT`.

Text: cli.py's docstring now names the steps and constants, and the `enable` help
description now names 5 s, 30 s and 30 s. Before, it named no times. The README's
`enable` item and the changelog's Unreleased entry give the new times and the new line.
I did not change the design's 5.2 or section 9, and I did not run the live proof: neither
is mine.

### Runs (all on a Linux cloud sandbox, x86_64, Python 3.12, 4 cores; none on the test machines)

| run | result |
|---|---|
| `pytest packages/connector/tests/test_enable.py` | 15 passed |
| the three Windows-red files + test_enable + test_cli, `-n 2` | 100 passed |
| `pytest packages/connector -n 2` (whole plain suite) | **1212 passed**, 0 failed, 33 s |
| `pytest packages/connector -m browser -n 2` (Chromium) | **1 passed** (test_browser_signin.py), 0 failed |
| `ruff check packages/connector` | All checks passed |
| `moxi-dev check --only names packages/connector` | exit 0 |

No red anywhere, so the base needed no comparison. The static check (`moxi-dev check
--static`) and lint did not run here: the brief runs them on mac1-vm through
`vm-static.sh`. They are listed as owed.

Skills: none was here. I took CONTRIBUTING.md and `git log` for the repo's ways. The
commit messages follow the log's style (`connector: …`, a plain body, `[skip ci]` last),
with no trailers.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the moxi checkout. 752M, 36242
  files. The session started with it cloned, so I can't tell how long the clone took.
  Files I read: `notes/designs/ui-page-connector/cloud-prompt-upc-b5-f1-fix.md`,
  `cloud-brief-upc-b5-f1-fix.md`, `b5-live.md` (its fault 1 to 4 sections, and its first
  part), and `b5-build.md`'s headings. The ruling is quoted whole in the brief, so I didn't
  need lead-notes.md. Files I was sent to that weren't there: none were missing for this
  work. `verify-b5-upc-b5-vb1.md` is there; I didn't need it. The helper scripts under
  `/home/jpluto/tmp` (vm-suite.sh, vm-static.sh, mini2-turn.sh) aren't here; the prompt
  says so.
- **What this session could not do that a builder on the lead's computer does:**
  - the moxi rounds commands (claim, next, check, merge-target, finish, switch): no round
    store here
  - test machines (mini-2, mac-1, mini-1, mac1-vm) and `moxi remote run`: none reachable
  - vm-static.sh, so no `moxi-dev check --static` and no lint
  - the commit step's `moxi repo rules`: I committed in the log's style
  - skills: none here
- **Installed or worked around:**
  - `/etc/uv/uv.toml` native-tls, a `checker` user, uv and the CA bundle copied, safe
    directory: about 1 min
  - tini by apt: under 1 min
  - Chromium 1243 symlinked as revision 1248 under `/home/checker/.cache/ms-playwright`
    (both chromium and chromium_headless_shell): under 1 min
  - A safety check refused an `rm -rf` of a command substitution. I removed the temp
    folders by their literal paths instead, which cost nothing
- **Times (UTC, 2026-12-30):** first command 04:31:02. First push (the two code commits)
  04:37:40. Last push: the report's commit, right after 04:43. Test and check runs took
  about 5 of the roughly 13 minutes: the plain suite 33 s plus the uv build, the browser
  tier 3 s, and the focused runs, ruff and names under a minute each.
- **Tokens,** read at 04:42:55 from
  `/root/.claude/projects/-home-user/01966e2e-ee72-5132-9bff-c445eb7f025b.jsonl`, counted
  once per message id: input 89, cache read 3938797, cache creation 81441, output 22118,
  requests 47.

## Hand-in

state: left

left: the static check and lint on the touched files, on mac1-vm (from the worktree):
`/home/jpluto/tmp/rl-checks/vm-static.sh`
owed: Windows, the three formerly red tests and test_enable on mini-2:
`MINI2_WAIT_S=600 /home/jpluto/tmp/queue-keeper/mini2-turn.sh moxi remote run mini-2 -- uv run --locked python -m pytest packages/connector/tests/test_uipage_shut.py packages/connector/tests/test_uipage_address.py packages/connector/tests/test_uipage_acts.py packages/connector/tests/test_enable.py`
owed: the connector's whole suite on mini-2 (Windows):
`/home/jpluto/tmp/queue-keeper/mini2-turn.sh moxi remote run mini-2 -- uv run --locked python -m pytest packages/connector -n 2`
owed: the connector's whole suite on mac-1 (macOS):
`flock -w 600 -E 75 /home/jpluto/tmp/moxi-lead/waits/mac-1.lock moxi remote run mac-1 -- uv run --locked python -m pytest packages/connector -n 2`
owed: the connector's browser test in Firefox and WebKit:
`uv run --locked python -m pytest packages/connector -m browser --browser firefox --browser webkit`
owed: the live proof at this tip on mac1-vm, mac-1 and mini-2, by the ruling: on mac-1
the first `enable` after an install shows one server process and no `started again` line,
three times in a row (`b5-live/live.py` through `linux.sh`, `mac.sh`, `win.sh`)
owed: design 5.2 and section 9's `enable` line in the records (the lead's)
