# B1 build: a session started in a slot knows which desktop it runs beside

Build of stage B1, one slice, in packages/launcher, on branch `claude/cloud-build-skd-b1` from
base f621d796121235551e8f5f9aa79fc283b11cc64b. Built in a cloud session (Linux, 4 cores,
Python 3.12); every machine named below is that one unless it says otherwise.

## Slice 1: B1, the whole of scope.md

**Commits:**

- 17ee48e10 `launcher: a slot launch reads the desktop's names from the user manager`
- 3bd92d077 `launcher: the desktop read gives no answer in a test run with no stand-in`
  (the fix for the five launcher tests the first commit's full run failed; decision 7)
- 8e5df9f70 `launcher: a desktop names test names the mapping env` (a names-check finding)

### What changed

- `packages/launcher/src/moxi_launcher/desktop_names.py` (new): the one function that reads
  the names (`read`) and the one that puts them in (`apply`).
  - `NAMES`: the fixed list, `XDG_CURRENT_DESKTOP`, `XDG_SESSION_DESKTOP`, `DESKTOP_SESSION`,
    `KDE_FULL_SESSION`, `KDE_SESSION_VERSION`, `GNOME_DESKTOP_SESSION_ID`,
    `DBUS_SESSION_BUS_ADDRESS`, with its reason in a comment.
  - `DISPLAY_NAMES`: `DISPLAY`, `WAYLAND_DISPLAY`, `XAUTHORITY`, read only to tell that a
    desktop's screen is there, never put in; the comment says why (git's and ssh's password
    windows).
  - `read()`: `systemctl --user show-environment` through `moxi.proc.run`, read only, limit
    `TIMEOUT_S = 2.0`; on Linux only (no call on macOS, Windows or any other platform). No
    `systemctl` on `PATH`, a non-zero exit, an `OSError`, a `subprocess.TimeoutExpired`, or an
    answer `shown_env` can't read gives None. `shown_env` reads a value as systemd writes it,
    `$'...'` with C escapes included (the same rules as the core's `shown_env_value`, written
    again here, since the core's is in a private module).
  - `default_runner()` refuses with `RealCallRefused` in a test run
    (`moxi.paths.running_under_pytest()` or pytest imported), as the core's
    `units/_fence.py` `default_runner` does; `read` takes that refusal as no answer
    (decision 7). The module docstring says a public call of the
    core is to replace `read` and `shown_env`. No core module is imported but the public
    `moxi.proc` and `moxi.paths`; no lint exception.
  - `RUNNER`: the seam a test puts its stand-in manager in.
- `api.py`: `_child_base` takes the launch's `target` and, for `slot`, puts the names in
  through `_with_desktop` (new, beside it), after the fresh base or the replay base
  (`common.replay_env`, row or `job`), so the first launch, a relaunch, a resume, a fork and a
  replay of a row with no recorded base all go through the one place. Its return keeps its two
  values; the warning line leaves it through a `warn` callback. `launch` adds the line to the
  launch's warnings (after `NO_CREDENTIALS`), and `preview_resolution` to the preview's;
  `child_env` and `preview_resolution` pass the target. The module docstring's part on a
  replay's environment says so.
- `compose/common.py`: only the comment on `CALLER_FIRST_NAMES` (how a slot launch takes the
  bus). `child_env`, `base_env`, `replay_env`, `BASE_NAMES` and `BASE_PREFIXES` are
  unchanged, so a launch that isn't into a slot is exactly as before.
- `tests/conftest.py`: the autouse `no_user_manager` puts a manager that isn't there (no
  `systemctl`) in `desktop_names.RUNNER` for every test, so every other test's slot launch is
  as on a machine without systemd.
- `tests/test_desktop_names.py` (new): the scope's tests, below.
- README (a new paragraph after the slot target's, "A slot knows the desktop it runs beside")
  and a CHANGELOG line under Unreleased.

slots is not changed: its trampoline's `child_env` takes the launch's environment whole.
Nothing in packages/moxi, packages/turns or packages/comms is touched.

### What wins, and what a row made before this build does

For a launch into a slot, in the order applied:

1. the base: the caller's environment (a first launch), or the row's recorded base with the
   bus taken from the caller first and the `relaunch.pass_env` names (a replay), or the
   caller's short list for a row with no base (as today);
2. then the user manager's answer: each of `NAMES` it holds is set from it; where the answer
   names a desktop (one of the six names other than the bus, not empty), each of `NAMES` it
   doesn't hold is taken out first;
3. then, as today, the account's and profile roots (`common.launch_env`), the scrub, the
   stamps, and `unset_env`, so a value the launch, its preset or its account sets wins.

A row made before this build recorded, through `BASE_PREFIXES`, any `XDG_` name its launch
had (an old `XDG_CURRENT_DESKTOP`, or none where the slots' server had none), and the bus.
At its next relaunch, resume or fork into a slot where the manager names a desktop, those
recorded names are dropped and the manager's taken; where the manager answers but names no
desktop, the recorded names stand and only the names it holds (the bus) are replaced; where
there is no answer, the row replays exactly as today. The new row records what it was given,
under the same recording rules as before (the `XDG_` names and the bus; the `KDE_` names,
`DESKTOP_SESSION` and `GNOME_DESKTOP_SESSION_ID` are not of the recorded class and are read
fresh each time anyway).

### Tests

New, in `packages/launcher/tests/test_desktop_names.py` (39 cases):

| test | red at base | green |
|---|---|---|
| test_the_answer_is_read_as_systemd_writes_it_a_quoted_value_too | (new code) | yes |
| test_a_strange_answer_is_no_answer [4] | (new code) | yes |
| test_the_call_is_the_read_only_one_with_its_short_limit | (new code) | yes |
| test_no_systemd_a_failed_or_a_late_call_is_no_answer [no-systemd, failed, late, unstartable] | (new code) | yes |
| test_off_linux_no_call_is_made [darwin, win32, cygwin, freebsd14] | (new code) | yes |
| test_the_real_call_is_refused_in_a_test_run | (new code) | yes |
| test_the_fresh_names_win_over_the_old_ones_and_a_changed_desktop_leaves_none | (new code) | yes |
| test_a_gnome_answer | (new code) | yes |
| test_the_display_names_never_come_in_though_the_manager_holds_them | (new code) | yes |
| test_without_a_desktop_nothing_is_taken_out | (new code) | yes |
| test_no_answer_leaves_the_env_as_it_is | (new code) | yes |
| test_the_launch_and_the_account_win_over_the_fresh_names | red | yes |
| test_a_first_launch_into_a_slot_gets_the_fresh_names | red | yes |
| test_each_replay_into_a_slot_gets_the_fresh_names_never_the_recorded_ones [relaunch, resume, fork, unrecorded] | red (4) | yes |
| test_a_replay_with_no_answer_takes_its_names_as_before | green (holds today's way) | yes |
| test_the_preview_of_a_slot_launch_reads_the_names_too | red | yes |
| test_a_launch_that_isnt_into_a_slot_makes_no_call [terminal, headless] | green | yes |
| test_a_slot_launch_off_linux_makes_no_call [darwin, win32] | green | yes |
| test_the_warning_where_a_desktop_runs_and_its_names_are_missing | red | yes |
| test_no_warning_where_it_cant_matter [KDE, GNOME, headless, empty, no systemd] | green | yes |
| test_no_warning_where_the_launch_holds_the_names_itself | (new code) | yes |

"Red at base": the test file run in a second checkout at the base commit with only
`desktop_names.py` and the new conftest copied in (so the stand-in manager exists but
nothing calls it): 8 failed, 31 passed. Without the module, the whole file is red at
collection (ImportError). On the branch: 39 passed.

No older assertion changed. No pinned set changed (`test_compose_env`'s session env stamps,
interface sets and the others are untouched: no stamp, event type, extra or setting was
added).

### Runs

All on this cloud machine (Linux, 4 cores, Python 3.12, Chromium 1243 linked in as the
revision Playwright asks for), as a non-root user, each bounded with
`timeout -s INT -k 30 N`, one pytest run at a time, at most `-n 2`.

| what | at | result |
|---|---|---|
| test_desktop_names.py at base (module and conftest copied in, api not wired) | f621d79 + 2 files | 8 failed, 31 passed (the 8 named red above) |
| test_desktop_names.py | 17ee48e10 tree | 39 passed |
| test_desktop_names, test_replay, test_launch, test_compose_env, -n 2 | 17ee48e10 tree | 582 passed |
| whole launcher suite (plain), -n 2 | 17ee48e10 | 5 failed, 15162 passed, 14 skipped, 991 s |
| test_desktop_names, test_muse, test_preview, test_replay, test_launch, test_compose_env, -n 2 | 3bd92d077 tree | 716 passed |
| comms test_start_preview.py and test_seat_holders.py (read launcher), -n 2 | 3bd92d077 tree | 198 passed |
| test_desktop_names.py five times, -n 2 (its slot launches run the startup watch) | 3bd92d077 tree | 39 passed each, 8.1-9.2 s |
| test_desktop_names.py at base again (test file updated) | f621d79 + 2 files | 8 failed, 31 passed |
| whole launcher suite (plain), -n 2 | 3bd92d077 | 15167 passed, 14 skipped, 1041 s |
| launcher browser tests, `-m browser`, Chromium, -n 2, 8 parts of 5 files | 3bd92d077 | 156 + 29 + 115 + 72 + 63 + 84 + 45 + 43 = 607 passed, about 44 min |
| test_desktop_names.py after the rename | 8e5df9f70 | 39 passed |

The five failures of the first whole run, all fixed in 3bd92d077 and none red at base:
`test_muse.py::test_a_replay_gets_the_key_only_by_its_listed_name[not-listed]` and
`[listed]` unpacked `api._child_base`'s return, which the first commit had made three
values (now two again); `test_preview.py::test_preview_argv_is_the_argv_launch_hands_the_target`
`[claude in a slot]`, `[claude in a slot, with turns]` and `[codex in a slot]` run the launch
in a process of their own, where the conftest's stand-in doesn't reach and the refused real
call stopped the launch (now no answer). No older assertion was changed for either.

A first try of the browser tests in two big parts was stopped by hand at 16% of its first
part, since it would have passed the 25-minute bound; while it was stopped its job started
its second part, which overlapped the 8-part run for about 25 s before it was stopped too.
The 8-part run's results above are the ones that count.

A probe outside pytest (fenced HOME, MOXI_HOME, XDG and MOXI_ANCHOR_HOME, null keyring) of the
real `desktop_names.read()` here, where `systemctl` is installed but no user manager runs
("Failed to connect to bus"), answered None in 32 ms, and `apply` then left the environment as
it was. `systemctl --user show-environment` was run by hand once, names only; it failed the
same way. No launch into a real slot, no browser, nothing written to a user manager.

### The check

- `moxi-dev check --only names packages/launcher`: found one MX3 (a test named
  `..._the_environment_...`), fixed in 8e5df9f70; then pass.
- `moxi-dev check --only lint packages/launcher`: pass (import contracts 2 kept, 0 broken,
  "only the core's public modules are imported" kept; deptry clean in src and tests).
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine,
  times, reads, starts pass), 235 s, on the tree of 8e5df9f70.
- `ruff check packages/launcher`: all checks passed.
- `moxi rounds check` was not run (no round store here); the queue sends the tip.

(A first try passed `launcher` instead of `packages/launcher` as the PATH, which the check
reads as no package: its "pass" checked nothing, and it was run again as above.)

### What the next slice must know

There is no next slice in B1.

## Decisions the scope left open

1. **How the function knows that a desktop runs** (weight: medium; forecloses nothing).
   From the answer alone: it *names a desktop* when one of the six names other than the bus
   is there and not empty, and it *shows a screen* when `DISPLAY` or `WAYLAND_DISPLAY` is
   there and not empty (the screen names are read for this and never put in). The warning
   line goes out only where the answer shows a screen, names no desktop, and the launch's
   base after the merge names none either: that is a desktop running whose names are really
   missing. A machine without a desktop (no screen in the manager) never warns; macOS and
   Windows make no call and never warn; no systemd, a failed, late or strange answer gives no
   answer and no warning, since nothing then shows that a desktop runs. Tested both ways
   (`test_the_warning_where_a_desktop_runs_and_its_names_are_missing`,
   `test_no_warning_where_it_cant_matter`, `test_no_warning_where_the_launch_holds_the_names_itself`).
2. **A listed name the manager doesn't hold** (weight: medium; forecloses nothing). Where the
   answer names a desktop, every one of the seven it doesn't hold is dropped from the base,
   recorded or the caller's, so a desktop changed from KDE to GNOME leaves no `KDE_` name
   (and the reverse: `test_the_fresh_names_win_over_the_old_ones_and_a_changed_desktop_leaves_none`,
   `test_a_gnome_answer`). Where the answer names no desktop (a machine without one, whose
   manager holds only the bus), nothing is dropped and only the names it holds are set, so
   that machine starts as before (`test_without_a_desktop_nothing_is_taken_out`). Why: the
   manager is the one that knows the desktop as it is now; but where it knows of none, a
   name the launch holds may be the person's own, and dropping it would change a launch
   the scope says goes on as today.
3. **The time limit: 2 s** (weight: light). The manager answers from memory; the probe
   here, where there is no user manager, answered (a failure) in 32 ms. Two seconds is far
   above a loaded machine's answer and still short beside a launch's own start, and a
   manager that takes longer is stuck. `moxi launcher preview` of a slot launch reads up to
   three times (the preview, `child_env`, the start count), so a stuck manager costs a
   preview at most 6 s.
4. **`moxi launcher preview` reads the names too** (weight: light; forecloses nothing). The
   preview composes through `_child_base` like the launch, so it shows the environment the
   launch would give, and gives the warning line among its own warnings. The page's start
   count (`start_count_page`, through `api.child_env`) reads them the same way.
5. **The bus, folded** (weight: light). For a launch into a slot `DBUS_SESSION_BUS_ADDRESS`
   is one of the seven names: the manager's wins over the caller's and the row's. With no
   answer the replay keeps today's way (`CALLER_FIRST_NAMES`: the caller's bus, else the
   recorded one; `test_a_replay_with_no_answer_takes_its_names_as_before`). Every other
   launch keeps `CALLER_FIRST_NAMES` exactly as it is; only its comment changed.
6. **`relaunch.pass_env` names** (weight: light). A listed name that is one of the seven is
   read from the replaying process, which is the stale environment the scope puts below the
   fresh one, so for a slot launch the manager's value wins over it too. A value the launch,
   its preset or its account sets still wins (`test_the_launch_and_the_account_win_over_the_fresh_names`).
7. **The real call in a test run** (weight: medium; forecloses nothing). `default_runner`
   refuses it with `RealCallRefused`, as the core's fence does, and the test holds that. But
   `read` takes the refusal as no answer instead of raising it on: a launch that a test runs
   in a process of its own (`launcher_child`, used by `test_preview`), and comms' own tests
   that preview a slot launch, have no stand-in and can't be given one without touching comms,
   and the first build of this slice failed five launcher tests that way (see the runs).
   Launcher's own tests get a stand-in that finds no `systemctl` from an autouse fixture in the
   conftest. No real call is made in any test either way.
8. **Recording** (weight: light). The recorded classes are unchanged: a new row records the
   fresh `XDG_` names and the bus, as it records any `XDG_` name; `KDE_FULL_SESSION`,
   `KDE_SESSION_VERSION`, `DESKTOP_SESSION` and `GNOME_DESKTOP_SESSION_ID` are not recorded,
   since every slot replay reads them fresh. A row made before this build: see "What wins".
   A terminal replay of such a row is as today.
9. **Empty values**: a name the manager holds with an empty value is put in empty (the
   manager's word stands); it doesn't count for naming a desktop or showing a screen.
10. **No new restriction or lost capability** beyond what the scope asks; nothing is a switch;
   no deploy step.

The list against Chromium: `base/nix/xdg_util.cc` (`GetDesktopEnvironment`) at tag
144.0.7559.1 reads `XDG_CURRENT_DESKTOP` (split at `:`), then `DESKTOP_SESSION`, then
`GNOME_DESKTOP_SESSION_ID`, `KDE_FULL_SESSION` and `KDE_SESSION_VERSION` (which tells
KDE 4, 5 and 6 apart), and `components/os_crypt/sync/key_storage_util_linux.cc`
(`SelectBackend`) at the same tag maps KDE 4/5/6 to KWallet, KWallet 5 and KWallet 6, and
GNOME, Cinnamon, Deepin, Pantheon, UKUI, Unity, XFCE and COSMIC to libsecret, everything
else to no key store; both stores are reached over the session bus. So a KDE 6 session
whose slot lacks `KDE_SESSION_VERSION` reads as KDE 4 and asks the wrong wallet. Every name
Chromium reads there is on the list; `XDG_SESSION_DESKTOP` is not read by Chromium and is kept
for the other programs that read it, as the scope lists it. The GNOME case
(`test_a_gnome_answer`): a GNOME session's manager holds `XDG_CURRENT_DESKTOP=ubuntu:GNOME`,
`DESKTOP_SESSION`, `XDG_SESSION_DESKTOP`, `GNOME_DESKTOP_SESSION_ID` and the bus; the slot
gets all of them and none of an older KDE, so Chromium there picks libsecret over the bus.


## The cloud session

- **The notes copy**: at /home/user/moxi-notes, beside the moxi checkout; 835M, 39724 files.
  How long its clone took can't be told from here (it was there at the first command).
  Read: notes/designs/slot-knows-the-desktop/cloud-prompt-b1.md, brief-b1-build-2.md,
  base-b1-2.md, scope.md, note-b1.md, lead-notes.md. Sent to and not there: none that
  matters. b1-build.md (the brief's report, for earlier slices' sections) is not there, and no
  slice was committed since the base, so nothing was lost; design.md is not there, as the
  prompt says (scope.md is the whole scope).
- **Could not do here, that a builder on the lead's computer does**:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
  - Windows (mini-2) and macOS (mac-1) runs, and `moxi remote run`: no such machines;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: commits carry a plain
    message ending `[skip ci]`, under this place's own identity;
  - the skills the brief names (commit, module-shaping): CONTRIBUTING.md read in their place.
    Without module-shaping: the new module `desktop_names` is the package's own, public
    within launcher only (its `__all__` lists its names), and adds nothing to the launcher's
    API module or its interfaces; no new helper went into the core;
  - Firefox and WebKit runs, a render set and a look at a render test's picture;
  - the live look (a launch in a free slot of a real desktop machine).
- **Installed or worked around**:
  - uv's native TLS (/etc/uv/uv.toml), a `checker` user, uv and the CA bundle copied where it
    can read them, tini from apt: about 1 min;
  - Playwright's Chromium revision 1248 linked to the preinstalled 1243: under 1 min;
  - a second git worktree at the base, to see the new tests red there, removed after: 2 min;
  - the first browser split, too big for the 25-minute bound, stopped and run again in 8
    parts: about 9 min lost.
- **Times (UTC)**: first command 13:56:47; first push 14:10:15; last push: the report's
  commit, after 15:50. Test and check runs took about 100 of the roughly 115 minutes of wall
  time (two whole plain runs 34 min, browser 44 min and a stopped try 9 min, static 4 min,
  the smaller runs about 8 min).
- **Tokens** (this session's transcript, newest .jsonl under /root/.claude/projects, summed
  once per message id, taken at 15:50:25 UTC): input_tokens 210, cache_read_input_tokens
  16,889,256, cache_creation_input_tokens 180,288, output_tokens 70,115, requests 112.

## Hand-in

state: done
left: none
owed:
- the changed test files on Windows (mini-2): `uv run --locked python -m pytest packages/launcher/tests/test_desktop_names.py packages/launcher/tests/test_muse.py packages/launcher/tests/test_preview.py -n 2`
- the changed test files on macOS (mac-1): `uv run --locked python -m pytest packages/launcher/tests/test_desktop_names.py packages/launcher/tests/test_muse.py packages/launcher/tests/test_preview.py -n 2`
- the launcher browser tests in Firefox and WebKit, as the lead's computer picks the engine: `uv run --locked python -m pytest packages/launcher -m browser -n 2` under each (this cloud has only Chromium; no such run tried here)
- the render step at the tip: `moxi rounds render moxi/slot-knows-the-desktop B1`
- the scoped check at the tip: `moxi rounds check moxi/slot-knows-the-desktop B1 --wait`
- the live look (the lead's): on a desktop machine whose slots' server knows no desktop, one launch into a free slot whose harness only prints `XDG_CURRENT_DESKTOP`, `XDG_SESSION_DESKTOP`, `DESKTOP_SESSION`, `KDE_FULL_SESSION`, `KDE_SESSION_VERSION`, `GNOME_DESKTOP_SESSION_ID`, `DBUS_SESSION_BUS_ADDRESS` and whether `DISPLAY`, `WAYLAND_DISPLAY` or `XAUTHORITY` is set; its `KDE_SESSION_VERSION` the same as `systemctl --user show-environment` gives, and no display name; and one such launch on a machine without a desktop, which starts as before

The one slice of B1 is built in 17ee48e10, 3bd92d077 and 8e5df9f70 on
`claude/cloud-build-skd-b1`, with the launcher's whole plain suite and its Chromium browser
tests green on Linux here, and `moxi-dev check --static` and `--only lint` passing. Nothing of
it is in the tree uncommitted. No switch and no deploy step. The builder finishes per the
commission, but hands in: the lead queues the finish. The live look's exact command is the
lead's; it starts no browser, touches no real profile and doesn't restart the slots' server.
