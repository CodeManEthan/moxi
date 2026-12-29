# Build report: stage B5, the guard on keys into the session's own pane

Branch `claude/cloud-build-rap-b5`, started at
`a1b34f74b9e9cf30c4f59bcb3f5304510d113dbb`. The stage is one slice; it is built, committed
and pushed.

## Slice 1: B5, the whole stage

Commit `7638656b` ("turns: refuse keys an agent sends to its own pane").

**What it built.**

- `packages/turns/src/moxi_turns/guards/own_pane.py` (new): the guard `turns.own-pane-keys`.
  - `classify` reads a shell call's command with turns' shell reader, as the kill guard
    does (substitutions and text handed to another shell included, in `sh`, PowerShell
    and cmd text), and finds tmux's `send-keys` (`send`) and `paste-buffer` (`pasteb`),
    under any prefix tmux takes for them and in any command of a `\;` sequence, and
    `wezterm cli send-text`.
  - `decide` refuses a form aimed at the session's own pane, with the reason, and lets
    one aimed at another pane run. The own pane is `TMUX_PANE` on the server `TMUX`
    names, and `WEZTERM_PANE`, read from the call's environment (the launch's).
  - tmux resolves the target itself (`PaneView.tmux_pane`): one read-only
    `capture-pane` of one line, then `display-message`, on the server the command names
    or the session's own. So a session's name, `{last}`, or no `-t` at all (tmux then
    takes the active pane of the session's current window, not `TMUX_PANE`) reads as it
    would when the command runs. A target tmux does not find runs.
  - WezTerm: `--pane-id` against `WEZTERM_PANE`, as numbers; none given is the own pane.
  - `runs(env)` is the guard's `sessions` function: True unless turns' setting
    `guards.own_pane_keys_allowed` reads true; a config that does not read leaves it on.
- `guards/__init__.py`: the `Guard` entry (Claude Code's `Bash`, `Monitor`, `PowerShell`;
  Pi's `bash`, `powershell`; `sessions=...:runs`, no switch, `cloud_carried=False`,
  `on_error="allow"`, 2000 ms), its pre-filter `OWN_PANE_KEYS_MATCH` built from
  `OWN_PANE_KEYS_COMMAND_WORDS`, and its `SETTING_KEYS` row.
- `settings.toml`: `guards.own_pane_keys_allowed`, a bool, false as shipped, read at a
  session's start, with page fields (`hurts` when turned on).
- `doctor.py`: the guard is on the `guards` row with no setting; off, its row names the
  setting and offers `moxi config set turns guards.own_pane_keys_allowed false`.
- `README.md`: the guard beside the others, what it cannot catch (a script file that
  makes the call, a tmux command tmux itself runs later, another multiplexer or way to
  type, another agent typing into this session's pane, a program on the endpoint's
  socket as the same user), and what faking the person's ask gains. The settings list
  names the key. `CHANGELOG.md`: one entry.

**Done-when, against the commission.** Denied with the reason on tmux and on WezTerm:
yes, by test and by the probe below. One aimed at another pane is not: yes. On with no
setting and off by its one setting: yes. The README says what the guard cannot catch:
yes.

**Tests added** (`packages/turns/tests/test_own_pane_guard.py`, 97 tests): the
declaration; on with no setting, off by the setting, a config that does not read; each
form with its target; targets fed at run time; commands that are no form; PowerShell
text; tmux by a table of panes (own pane refused, another pane runs, the same pane id on
another server, a socket named by another path, a target tmux does not find, a lookup
that does not finish, a session outside tmux); WezTerm (own, default, another, run-time
target, a session outside WezTerm, PowerShell on Windows by `system="win32"`); and
`test_a_real_tmux_resolves_the_target_and_nothing_is_typed`, against a tmux server of
the test's own, skipped where tmux is absent. Also
`test_shipped_guards.py::test_with_no_setting_the_table_holds_own_pane_keys_and_it_judges`
(through a Claude endpoint and the real loader) and
`test_doctor.py::test_with_no_setting_own_pane_keys_is_on_and_its_setting_turns_it_off`.

**Tests changed, because they pin the guard table or the settings set** (each now names
the new guard, or sets the setting where the test is about an empty table):
`test_shipped_guards.py` (6), `test_guard_run.py` (12), `test_claude_process.py` (4),
`test_settings.py` (2), `test_setting_keys.py` (samples for the guard),
`test_doctor.py` (1), `test_cloud_seal.py` (1), `test_acp_antigravity.py` (1).

**Runs** (this sandbox, Linux, 4 cores, Python 3.12.3, tmux 3.4; every run `-n 2`).

- turns, whole suite at the commit's code: 7,238 passed, 38 skipped, 0 failed. Not one
  unbroken run: the whole-suite run gave 7,224 passed, 38 skipped, 0 failed and then
  stood still inside `test_guards_one_call.py` after 17 of that file's 31 tests, so it
  was stopped; that file run alone gave 31 passed in 25 s. The same standstill, at the
  same place, happened at the base commit (below). After that run only comment and
  docstring lines were rewrapped; the seven nearest files were run again (756 passed, 1
  skipped).
- turns, browser tests in Chromium (`-m browser`): 86 passed in 149 s.
- The new process-backed tests five times and more: 11 runs of 99 tests, all passed (one
  run took 40 s of start-up; no test in it was slow).
- At the base: a whole-suite run reached 91% with no failure and stood still in the same
  file; it was stopped there. No test is red at this commit, so no red needed comparing
  in turns.
- Other packages' test files that read turns' guards or doctor (one run a package):
  memory 227 passed, 2 skipped; services 533; usage 1,421; sessions 535, 1 skipped;
  launcher 3,194, 2 skipped; browsers 162, 2 skipped; comms 372, 9 skipped; rounds 164,
  1 skipped; notes 25; moxi 915, 8 skipped; moxi-dev 495; ui 173; loadout 44; machines
  16; cache 36; directories 22; cloud 254 passed, 2 failed.
- The two cloud reds are red at the base as well (run there with the change stashed):
  `test_notes.py::test_a_staging_run_holds_its_dir_and_cleanup_leaves_it` and
  `test_script.py::test_odd_values_and_names_arrive_byte_for_byte[--]`.
- First run with the guard naming OpenCode too: 204 failed, 176 of them in
  `test_acp_opencode.py`. See decision 1.

**Checks.**

- `uv run --locked moxi-dev check --static`: tags, refs, names, ruff, release, pronouns,
  machine, times, reads and starts all pass (run three times, the last on the committed
  tree).
- `uv run --locked moxi-dev check --only lint`: turns passes (2 contracts kept, no
  dependency issue). The command ends 1 on moxi-dev, a package this branch does not
  touch: `tests/test_kit.py:960 DEP001 '_wmi' imported but missing from the dependency
  definitions`. Not run at the base; the file is the base's.
- `ruff check packages/turns`: passes.
- `moxi rounds check`: not run (not this session's to run).

**A probe in a real pane** (no harness; all state under `/home/checker/scratch/probe`,
with `HOME`, `MOXI_HOME`, the XDG folders and `MOXI_ANCHOR_HOME` there). A tmux server
of its own, two sessions; in one pane `moxi-turns-ping --guards-only --harness claude`
was asked about four `Bash` calls with no turns config at all:

- `tmux send-keys -t %1 /relaunch Enter` (its own pane): `permissionDecision: deny`,
  "Refused before it ran (turns own-pane-keys guard): `tmux send-keys` would type into
  this session's own pane (%1). Keys typed into this pane read as the person's. To type
  into another pane, name it by itself, as tmux or WezTerm lists it."
- `tmux send-keys /relaunch Enter` (no target): the same refusal.
- `tmux send-keys -t %0 hello Enter` (the other pane): no output, the call runs.
- `tmux list-panes`: no output.

The first try of the probe refused nothing: this sandbox is itself a Claude Code cloud
session (`CLAUDE_CODE_REMOTE` is set), and the guard is held out there. With the
`CLAUDE*` variables unset the answers were as above.

**What the next stage must know.**

- The guard is in every table the real loader makes for Claude Code and Pi. A test that
  pins a whole table lists `turns.own-pane-keys` last, or sets
  `guards.own_pane_keys_allowed = true`.
- `/relaunch` is not in the tree at this base, so the README's paragraph on what faking
  the ask gains is worded as a condition ("Where a session lets the person ask for its
  relaunch by typing at its terminal"). B1 or B2 can name the command there.

## Decisions the design left open

1. **Which harnesses the guard names: Claude Code and Pi only.** Weight: major. The
   design says a shell command of an agent, in every session. On with no setting, a
   pattern for Codex's `Bash` brings the plain-shell check to every Codex the launcher
   started (`guards/run.py`, `_plain_shell_check`), and a pattern for OpenCode makes
   turns' ACP host refuse an OpenCode launch where the OpenCode plugin is not placed
   ("guard turns.own-pane-keys needs turns' OpenCode plugin because a subagent's calls
   would go unchecked"). Each is a restriction the design did not ask for, so both are
   left out and said in the README. The person's ask exists only in Claude Code. It
   forecloses nothing: a harness is one entry in `calls`.
2. **A target fed at run time is refused** (`tmux send-keys -t "$PANE"`, `--pane-id
   $(...)`), in a session that is in a pane of that kind. Weight: major. It follows the
   kill guard, which refuses a stop target it can't check; letting it run would leave
   `-t "$TMUX_PANE"` open. The cost: an agent that drives another pane must write that
   pane's id as a literal. It is a restriction beyond the design's words; the lead may
   want it the other way. One branch in `_tmux` and `_wezterm` decides it.
3. **Not carried into a Claude Code cloud session** (`cloud_carried=False`). Weight:
   medium. A cloud session has no pane of the person's, and carrying an always-on guard
   would put turns into every cloud setup. Forecloses nothing.
4. **A break lets the call run** (`on_error="allow"`), while a tmux lookup that does not
   finish in 1.5 s is refused by the judge itself. Weight: medium. The kill guard fails
   closed, but it is switched on by choice; this one runs for everyone, and a fault in
   it would otherwise refuse every command that names `tmux` or `wezterm`.
5. **The setting**: `guards.own_pane_keys_allowed`, bool, false as shipped, `read =
   "start"`. Weight: minor. Named for what it allows, since a key may not be named for
   turning something off. A config that does not read leaves the guard on.
6. **tmux resolves the target, not turns' own matcher** (`kill_stop._tmux_matches`).
   Weight: medium. The design says "reading a pane target the way `turns.kill` does";
   the guard reads the command the same way and asks tmux for the pane, which is exact
   for relative targets and for the default. Found on the way: `display-message` alone
   answers for a missing target with the pane it falls back to, hence the `capture-pane`
   first; and tmux's default target is the active pane of the session's current window,
   not `TMUX_PANE`.
7. **Forms**: `send-keys` and `paste-buffer` as the design names them, by tmux's prefix
   rule. Not `send-prefix`, `pipe-pane`, or a command tmux runs itself (`run-shell`,
   `if-shell`, a binding); the README lists the last among what it cannot catch.
   Weight: minor.
8. **Two things every user now sees, which follow from "on by the `sessions`
   function"** and were left as they are. Weight: medium, for the lead. (a) turns' ACP
   host prints at each start of a harness with a hook path, "turns.own-pane-keys name no
   Antigravity tool, so they judge none of this session's calls" (the test in
   `test_acp_antigravity.py` now expects it). (b) `moxi doctor`'s `guards` row is never
   "no guard is on" unless the setting is true, and it gains an information row for each
   harness the guard covers no call on. Changing either is in the ACP host or the
   doctor's rules, beyond turns' guards.
9. **No interface number changed.** The guard, its id, the setting and two names in
   `moxi_turns.guards.__all__` (`OWN_PANE_KEYS_MATCH`, `OWN_PANE_KEYS_COMMAND_WORDS`) are
   new public surface; turns' API (`moxi_turns/__init__.py`) is unchanged.

**A switch, recorded here instead of `moxi rounds switch`:** key
`turns:guards.own_pane_keys_allowed`; how: `moxi config set turns
guards.own_pane_keys_allowed true` turns the guard off for sessions started after it;
needs: operator; stage B5. Nothing needs setting for the work to run as built.

**Deploy step for the lead:** none. No config, preset or migration.

## The cloud session

- **The notes copy**: `/home/user/moxi-notes`, 729M, 35,005 files outside `.git`
  (35,038 with it). Its clone ended at 11:12:38 UTC, three seconds before this session's
  first command; how long it took can't be told from here. Read, in
  `notes/designs/relaunch-and-previous`: `cloud-prompt-b5.md`, `brief-b5-build-1.md`,
  `base-b5-1.md`, `note-b5.md`, `slices-b5.txt`, `b5-commission.txt`, `design.md` (all
  whole), the lines of `lead-notes.md` and `round-note.md` that name B5 or the guard, and
  the head of `b3-build.md`.
- **Sent to and not there**: the module-shaping skill (the commission's checklist and
  the brief name it; the copy holds only a proposed draft under
  `notes/reports/2026-11-05-conformance/`, not read) and the commit skill. I went on
  without both: names follow CONTRIBUTING.md (the key is not named for turning a thing
  off, the bool reads as a state, the new list is one entry a line, the changelog entry
  is the top bullet), and the commit has a short subject, a plain body and no trailers.
  `facts.md`, `live-try-1.md` and the design-verify files the design cites are there and
  were not needed.
- **What this session could not do that a builder on the lead's computer does**:
  - the rounds commands (claim, next, check, merge-target, finish, switch): none run;
  - mini-2 and mac-1: no Windows or macOS run;
  - the commit step (`moxi repo rules`, a Commit-Check trailer): not there;
  - skills: none of the named ones;
  - a harness: none started, so no live denial inside a real Claude Code session.
- **Installed or worked around**: uv's `native-tls`, the `checker` user, uv and the CA
  bundle copies, tini (about 5 s together); tmux was already installed; Chromium linked
  from `/opt/pw-browsers/chromium-1243` to the revision Playwright asks for, 1248 (under
  a minute). The whole-suite run that stands still in `test_guards_one_call.py`, at base
  and tip alike, cost about 25 minutes of waiting over four runs; the file passes alone.
  Pytest's quiet output names no failed test when a run is stopped, which cost one more
  whole-suite run in verbose form (about 20 minutes).
- **Times (UTC)**: first command 11:12:41; first push 13:17:00; the push of this report
  is the last. About 115 minutes of the wall time were test and check runs.
- **Tokens**, summed once per message id from the one transcript under
  `/root/.claude/projects`, taken at 13:17:26 UTC, before this report was written:
  input 255; cache read 29,894,047; cache creation 313,321; output 104,569; 133
  requests.

## Hand-in

state: done
left: none
owed: the live denial in a real session. In a Claude Code session Moxi started in a tmux slot, with no turns setting changed, have the agent run `echo $TMUX_PANE`, then `tmux send-keys -t %N hello` with that id written out, then `tmux send-keys hello`: each is refused with "would type into this session's own pane (%N)".
owed: Windows (mini-2, PowerShell), the changed tests: `uv run --locked python -m pytest packages/turns/tests/test_own_pane_guard.py packages/turns/tests/test_shipped_guards.py packages/turns/tests/test_guard_run.py packages/turns/tests/test_doctor.py packages/turns/tests/test_settings.py packages/turns/tests/test_setting_keys.py packages/turns/tests/test_claude_process.py packages/turns/tests/test_cloud_seal.py packages/turns/tests/test_acp_antigravity.py -n 2`
owed: macOS (mac-1), the same command, bounded: `timeout -s INT -k 30 1200 uv run --locked python -m pytest packages/turns/tests/test_own_pane_guard.py packages/turns/tests/test_shipped_guards.py packages/turns/tests/test_guard_run.py packages/turns/tests/test_doctor.py packages/turns/tests/test_settings.py packages/turns/tests/test_setting_keys.py packages/turns/tests/test_claude_process.py packages/turns/tests/test_cloud_seal.py packages/turns/tests/test_acp_antigravity.py -n 2`
owed: Firefox: `timeout -s INT -k 30 1200 uv run --locked python -m pytest packages/turns -m browser --browser firefox -n 2`
owed: WebKit: `timeout -s INT -k 30 1200 uv run --locked python -m pytest packages/turns -m browser --browser webkit -n 2`
owed: the render set, though no page file changed: `pytest -m render --ui-shots DIR` in `packages/turns`
owed: one unbroken whole-suite run of turns on the lead's computer: `timeout -s INT -k 30 2400 uv run --locked python -m pytest packages/turns -n 2`
owed: the check at the tip, which the queue sends: `moxi rounds check moxi/relaunch-and-previous B5 --wait`

The stage is built in one commit, `7638656b`, on `claude/cloud-build-rap-b5`; this report
is the commit after it. Nothing is in the tree uncommitted. The builder does not run
`moxi rounds finish`: the lead queues it. The lead's calls are decisions 1, 2 and 8: the
guard names Claude Code and Pi only, refuses a pane target it can't read, and shows up as
a line at each ACP host start and on the doctor's `guards` row.
