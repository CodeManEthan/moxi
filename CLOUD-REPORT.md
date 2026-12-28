# Cloud build report: fewer install questions, memory and sessions

Branch `claude/cloud-build-fiq-b2`, started at `3534031782e7e8eb00ab51a7578de10a3a662dbd`
(found after the `ci/*` fetch; no unshallow was needed). `CONTRIBUTING.md` was read and
followed. There is no `AGENTS.md` anywhere in the repository.

## Slices

Four slices, and three small commits that put right what a slice's commit left wrong.
Nothing in the core or in any other package was changed. 18 files in all.

| Commit | What |
|---|---|
| `5f57f5253` | Slice 1: `moxi memory auto-memory enable` and `disable` |
| `9e4dd37d0` | Slice 2: memory's setup and sessions' |
| `7468cc4b8` | Fix for slices 1 and 2: memory's `test_contract.py` was red (see Failures) |
| `4a8302116` | Slice 3: memory's `CHOICES`, the timer's label, the extras' openings |
| `e21a6c164` | Slice 4: the words |
| `6c3589b2e` | Slice 4, one README sentence I had missed |
| `8208d85f7` | Fix for slice 2: the lint's dependency step refused the test kit's `import psutil` |

### Slice 1 (`5f57f5253`)

- `packages/memory/src/moxi_memory/setup.py`: `write_off(path)` became
  `write_auto_memory(path, *, on)`, which keeps the file's mode, a link and every other
  key, as before. New `set_auto_memory(env, *, on)`, which the verbs call: it returns the
  file and whether it was written, leaves a file that says so already alone, and raises
  `NoClaudeCode` (new) where neither the file nor its folder exists. New constants
  `AUTO_MEMORY_DISABLE_LINE` and `AUTO_MEMORY_ENABLE_LINE`.
- `packages/memory/src/moxi_memory/cli.py`: the verb `auto-memory` with `enable` and
  `disable`, its place in `_VERBS`, in the parser and in the module text.
- `packages/memory/tests/test_cli.py`: 13 tests of the verbs.

### Slice 2 (`9e4dd37d0`)

- `packages/memory/src/moxi_memory/setup.py`: `setup()` lost its `ask` argument and its
  `isatty` test. `auto_memory(out, env)` looks first, then asks with
  `moxi.choices.ask_own("memory", QUESTION, suggest=False)` and nothing else. After a
  no, no answer or nobody it prints nothing. A yes that can't be written says why and
  setup returns 1. `retention_lines(out)` prints memory's two sentences and names
  `moxi doctor sessions`; sessions' lines are gone from it. The Codex line stays, and its
  timer line reads "Turn it on with: moxi config set memory ingest.timer.enabled true".
  The first read's words are untouched. `confirm` stays for `old-sessions remove`.
- `packages/sessions/src/moxi_sessions/setup.py`: no line of Cowork while it is off.
- `packages/memory/tests/test_setup.py`: rewritten around a stand-in person
  (`moxi._install_person.person` and `input`).
- `packages/memory/tests/memory_install_env.py` and `test_install_question.py`, new: a
  real `moxi install memory` in an environment, a home and a terminal of its own.
- `packages/sessions/tests/test_retention.py`: setup's last line is no longer Cowork's.

### Slice 3 (`4a8302116`)

- `packages/memory/src/moxi_memory/setup.py`: `own_lines(env)`, the `CHOICES` target, and
  `auto_memory_line(env)`.
- `packages/memory/src/moxi_memory/module.py`: `CHOICES`, and the new openings in
  `OPTIONAL`. comms now opens "Each agent's own recent sessions at its start" and secrets
  "Redacting personal data by name". What follows each opening says all it said.
- `packages/memory/src/moxi_memory/settings.toml`: `ingest.timer.enabled` has the label
  "Hourly catch-up read" and a line, as the one other labelled key of the file has.
- Tests in `test_setup.py` and `test_install_question.py`.
- sessions' extras: none changed. Each opening already says something to a person.

### Slice 4 (`e21a6c164`, `6c3589b2e`)

- memory: `README.md` (Setup, the commands table, the retention section), `module.py`
  (the comments on `SETUP` and `TIMERS`), the top of `setup.py`, `pyproject.toml` (the
  comment names `moxi.choices` beside `moxi.proc.lower_priority`; the floor is unchanged),
  `CHANGELOG.md` (four entries).
- sessions: `README.md` (Cowork, cloud sessions, the transcript-read guard), `module.py`
  (the module text and the comment on `QUESTIONS`; the texts in `QUESTIONS` stay),
  `readguard.py`, `guards.py` (it carried the same sentence as `readguard.py`),
  `CHANGELOG.md` (one entry). The top of `setup.py` was done in slice 2.

## Tests added and taken away

Added, `test_cli.py` (13): the verbs set the one key and keep the mode; a link's target is
written; a file that says so already is left byte for byte (3 cases); a folder without a
settings file; no Claude Code makes no folder (2); a file that can't be parsed (2); a
write that fails; the variable; no question and no `harnesses` test.

Added, `test_setup.py`: the question's exact text and when it is asked; no question where
`harnesses` leaves out claude; nothing written and nothing said without a yes (5 cases);
byte for byte with nobody there (3); a file that can't be parsed; an update asks nothing;
a yes that can't be written fails the setup; the lines of the list (9 tests); the timer's
label; each extra's opening.

Added, `test_install_question.py` (5): Enter, then an update with the same person there;
a yes; nobody there (no terminal, and a harness's mark), then again; the typed command.

Taken away, all from `test_setup.py`, each because what it tested is gone:

- `test_the_retention_lines_come_from_sessions`: memory no longer prints sessions' lines.
  Two tests took its place: one that memory prints its two sentences and none of
  sessions' lines, and one that kept its second half (a harness is named once it has a
  store here).
- `test_a_setup_that_is_not_interactive_writes_nothing`: it asserted the hint setup
  printed with no terminal. The byte-for-byte test with nobody there replaces it.
- `test_no_setting_is_written_without_a_yes`, `test_auto_memory_is_offered_only_when_it_is_on`,
  `test_auto_memory_is_offered_where_claude_codes_dir_exists_without_settings`,
  `test_a_settings_file_that_does_not_parse_is_not_written`: each asserted text setup no
  longer prints ("auto memory stays on", "setup won't change it", the key to set) or drove
  the `ask` argument. Each has a successor with the same subject.
- The class `Asker`, which stood in for the `ask` argument.

Changed: `sessions/tests/test_retention.py::test_setup_prints_every_line_and_asks_nothing`
expected Cowork's line last; it now expects none. No other test was loosened or skipped.

## Suites run

All as the user `checker`, from the repository's root.

| Run | At | Passed | Failed | Skipped | Wall |
|---|---|---|---|---|---|
| memory, whole suite, every tier (`MOXI_TEST_TIERS=all`) | `4a8302116` | 2156 | 0 | 6 | 8m01 |
| memory, the same | `6c3589b2e` | 2155 | 1 | 6 | 8m13 |
| memory, the same, again | `6c3589b2e` | 2155 | 1 | 6 | 8m27 |
| memory, the same, with nothing else running | `8208d85f7` | 2155 | 1 | 6 | 7m24 |
| memory `test_old_sessions.py` alone | `8208d85f7` | 471 | 0 | 0 | 4m06 |
| memory `test_old_sessions.py` alone | base | 470 | 1 | 0 | 4m04 |
| `test_install_question.py`, five times | `8208d85f7` | 3 each | 0 | 2 each | 20s each |
| sessions, plain | `6c3589b2e` | 3194 | 1 | 13 | 2m02 |
| sessions, `-m slow` | `6c3589b2e` | 7 | 1 | 0 | 27s |
| sessions, `-m browser`, part 1 of 3 | `6c3589b2e` | 150 | 0 | 8 | 12m33 |
| sessions, `-m browser`, part 2 of 3 | `6c3589b2e` | 150 | 0 | 8 | 10m00 |
| sessions, `-m browser`, part 3 of 3 | `6c3589b2e` | 150 | 0 | 8 | 10m40 |
| ui `test_browser_settings.py`, `test_browser_home.py`, `test_browser_shell.py`, `-m browser` | `4a8302116` | 160 | 0 | 0 | 13m12 |
| core `test_choices.py`, `test_announcement.py` | `4a8302116` | 260 | 0 | 0 | 11s |
| core `test_install_person.py` | base | 0 | 0 | 50 | 8s |
| `moxi-dev check --static` | `6c3589b2e` | pass | | | 3m38 |
| `moxi-dev check --only lint` | `6c3589b2e` | | memory, moxi-dev | | 1m06 |
| `moxi-dev check --only lint packages/memory packages/sessions` | `8208d85f7` | pass | | | about 1m |
| `moxi-dev check --only names packages/memory packages/sessions` | `8208d85f7` | pass | | | 1m10 |

`8208d85f7` differs from `6c3589b2e` in `tests/memory_install_env.py` alone.

## Failures and their causes

1. **memory `test_contract.py`, red in my first two commits, fixed in `7468cc4b8`.** The
   verb read the environment by a constant of another module, and a test imported the
   core's private `_settle`. I had not run `test_contract.py` before those two commits,
   and I committed slice 2 without reading the result of its test run, which had stopped
   at a collection error (two packages' `test_contract.py` in one pytest run). Mine.
2. **lint, memory: `tests/memory_install_env.py` imported `psutil`**, which memory doesn't
   declare. Fixed in `8208d85f7`. Mine.
3. **lint, moxi-dev: `tests/test_kit.py:960` imports `_wmi`.** A file I didn't touch. Not
   run at the base.
4. **sessions `test_cloud_pull.py::test_the_pull_env_drops_moxi_and_session_names_and_takes_the_record`.**
   Red at the base as well. The environment it checks holds `MOXI_REAL_PLACES`, which the
   test kit sets in this sandbox.
5. **sessions `test_bench.py`, the OpenCode whole read: 52.3 ms against a bound of 50 ms.**
   At the base it passed once and failed once (50.1 ms). This sandbox's speed.
6. **memory `test_old_sessions.py::test_an_unfinished_walk_pauses_turn_walks_for_an_hour`**
   (one of its four cases). Red at the base as
   well: the case `[3300-3600-2]` failed there in a run of the whole file, and it failed in
   three of my four runs of the whole suite and passed in the first. Run by itself it
   passed at the tip and at the base, and so did the whole file once at the tip. It
   compares a faked clock against a pause of exactly 3600 seconds, and nothing this build
   touches is near it. I did not look further.
7. **Skips.** The two cases of `test_install_question.py` with a person, and all 50 of the
   core's `test_install_person.py`: the whole sandbox runs under a `claude` process, and
   no process can start free of it, so nobody can be made a person here. Four of memory's
   `test_snapshot_sandbox_run.py`: `bwrap` is not installed. sessions' are Windows-only
   cases and browser cases that need launcher, usage or cache.

## Decisions where the design left something open

- **The heading after a yes whose write failed (major, forecloses nothing).** The core at
  the base can't show it rightly, and I changed nothing in the core. `ask_own` notes
  `yes` as it returns, before setup writes. When the write then fails, the list says:

      Needs a look
        memory    its setup failed; see above
                  run again: moxi install memory
      Yours, changed as you said
        memory    Claude Code's auto memory is on
                  turn it off: moxi memory auto-memory disable

  The only way for memory to take the answer back is `moxi._choice_list.note`, a private
  module the contract check refuses. What the core needs is one of: a public way for a
  setup to say that the person's yes was not carried out; or the list not putting a
  module whose setup failed under "changed as you said". Until then the row on top does
  say that memory's setup failed, and the line under the wrong heading is true.
- **A config that can't be read (minor).** `own_lines` raises `ConfigError`, and the core
  prints `memory: its own entries can't be read: <reason>` in place of both of memory's
  lines. The auto-memory line goes too, since whether `harnesses` names claude can't be
  known then.
- **"becomes the command alone" (minor).** The sentence now reads "the ingest timer runs
  that walk every hour. Turn it on with: <command>".
- **A yes, then a file that can no longer be parsed (minor).** This also fails the setup;
  it used to return 0. I read "a yes that can't be written fails the setup" as covering it.
- **Already so (minor).** `enable` counts a file without the key, and no file in an
  existing folder, as on already, and writes nothing. `disable` with the variable set
  still writes its key.
- **Where Claude Code's settings file is found (minor).** `own_lines` uses the function
  setup and the verbs use, through sessions' `retention()`, so all three name one file.
  That reads a few small files of each harness and lists Codex's archive folder. In a
  fresh process the whole call took 0.1 s here.
- **`guards.py` in sessions (minor).** Not in the list of files; it carried the sentence
  `readguard.py` did.
- **memory's own doctor has a `retention` row too.** Setup names `moxi doctor sessions`,
  as the design says; the README names both.

## Where the design didn't hold in the code

- There is no `AGENTS.md`.
- The design counts "about 14 files"; the build has 18, the two new test files and
  `guards.py` among them. I stopped at 18.
- `packages/rounds/src/moxi_rounds/guards.py` line 8 still says "which the install asks
  about". Another package, so left.
- One commit per slice didn't hold: three fixes followed, as the table shows. Nothing was
  force-pushed.

## Left or owed

- **With a person, through a real install.** Not run here (Failures, 7). On a machine
  where the run is not under an agent or a unit:

      uv run --locked python -m pytest packages/memory/tests/test_install_question.py -rs

  Both cases must run, not skip. By hand in this sandbox, with the copied core's person
  test replaced by `return True` in a throwaway environment, the question, the three
  headings and the update that asks nothing all came out as the design gives them.
- **macOS**, the same command, and
  `uv run --locked python -m pytest packages/memory/tests/test_setup.py packages/memory/tests/test_cli.py packages/sessions/tests/test_retention.py`.
- **Windows**: `uv run --locked python -m pytest packages/memory/tests/test_setup.py packages/memory/tests/test_cli.py packages/sessions/tests/test_retention.py`.
  `test_install_question.py` skips there by design, so the question inside a real install
  is owed by hand: `moxi install memory` typed in a terminal, Enter, then
  `moxi memory auto-memory disable` and `enable`.
- The core's change for the heading after a failed yes (Decisions).

## The two texts of the list

From a throwaway home that holds `~/.claude/settings.json` with `{"theme": "dark"}`, in an
environment with the core, memory, secrets, sessions and turns. The core prints the rows
that aren't memory's.

With Enter at the question (by hand, as said under Left or owed):

    On
      memory    Reading your past sessions
                off: moxi memory old-sessions disable
      turns     Removal guard: refuses removals Claude Code would stop for approval
                off: moxi config set turns guards.removal false
    Yours, left as it was
      memory    Claude Code's auto memory is on
                turn it off: moxi memory auto-memory disable
    Off. Turn one on: moxi config set MODULE KEY true
      memory    ingest.timer.enabled      Hourly catch-up read
      sessions  cloud.enabled             Cloud session transcripts
      sessions  cowork.enabled            Claude Desktop Cowork sessions
      sessions  guard.transcript_read     Transcript-read guard
      turns     guards.no_nested_agents   No nested agents
      turns     guards.question_mode      Question mode
      turns     kill_guard.enabled        Kill guard
    Not installed. Add one: moxi install NAME
      connector  Searching your past sessions in the Claude apps
      launcher   Chat recall
      notes      Your notes beside past sessions in a recall
      projects   A project's own sessions in the Claude apps
      repo       Committing and pushing a project's memory export
      Also: cache, cloud, directories, fleet, loadout, machines, publishing, remote,
            rounds, services, slots, tunnel, ui, usage

    This list again: moxi modules --choices     What each package adds: moxi modules

With nobody there (a real install, which `test_install_question.py` asserts): the same,
but for the heading:

    Yours. Nobody was there to ask, so it was left as it was
      memory    Claude Code's auto memory is on
                turn it off: moxi memory auto-memory disable

After a yes (by hand):

    Yours, changed as you said
      memory    Claude Code's auto memory is off
                turn it back on: moxi memory auto-memory enable

An update with a person there printed `Nothing changed. All of it: moxi modules --choices
memory` and no question.

## For the people who set up this sandbox

What I had to install or work around before tests ran, with the time each cost:

- `apt-get install -y tini` failed until `apt-get update` had run. 10 s.
- The scratchpad is under `/tmp/claude-0`, which is mode 0700 and root's, and a `chmod` of
  it doesn't last between commands. `checker` can't read a script there. I moved my probe
  scripts to `/home/checker`. About 3 minutes.
- Files I edit are root's; each needs a `chown` to `checker` before a test run, or uv
  can't rebuild the package. A few seconds each time, and one confusing rebuild of all 28.
- `PLAYWRIGHT_BROWSERS_PATH` is preset to `/opt/pw-browsers`, which holds revision 1243,
  and Playwright here asks for 1248. The symlinks under `checker`'s cache are only found
  with `PLAYWRIGHT_BROWSERS_PATH=/home/checker/.cache/ms-playwright` set for the run.
  About 2 minutes.
- The system Python brings its own `sitecustomize` (`/usr/lib/python3.12`), which hides
  one a test puts in an environment's site-packages. The core's `test_install_person.py`
  places its stand-in backend that way. My kit uses a path file. About 3 minutes.
- The whole session runs under a `claude` process, so every test of a person at a
  terminal skips (Failures, 7). No way round it from inside.
- `bwrap` is not installed: four skips.
- The machine has 4 cores, and the 50 ms bound of sessions' bench sits right at its speed
  (Failures, 5).
- Two packages' `test_contract.py` can't be given to one pytest run (a collection error).

Wall time from my first command to my last push: about 97 minutes (01:25 to the push of this report, UTC). Of that, some 75 minutes were test runs: memory's whole suite four times, sessions' 474 browser tests, ui's 160.

## Hand-in

state: done

- Branch `claude/cloud-build-fiq-b2`; the code's tip is `8208d85f7`, and this report is
  the one commit after it.
- Installing memory asks only about Claude Code's auto memory, and never at an update;
  the list names it and the read of past sessions; `moxi memory auto-memory enable` and
  `disable` set it.
- Not shown here, and owed: the question put to a real person through a real install,
  which this sandbox can't make (Left or owed).
- For a reader to decide: the heading after a yes whose write failed needs a change in
  the core (Decisions).
- Three failures remain in the suites, none from this build: sessions' `test_cloud_pull`
  and `test_bench`, and memory's `test_old_sessions` pause case. The lint's moxi-dev
  finding is in a file this build didn't touch.
