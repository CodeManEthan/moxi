# B11 build: services and cache doctor rows

Round moxi/doctor-words, stage B11, built in one cloud session on branch
`claude/cloud-build-dw-b11`, from base `5194f7fe8d5a109912af94e7653d90a2f95b13c0`.

## Slice 1: the whole stage

Commit `be4c2771cbed7cecb70a28b336b04fbe6942394d`.

### What was built

- `packages/services/src/moxi_services/doctor.py`: every row that can be `warn` or `fail`
  gives `problem`, and its remedy as `fix_words` with `fix_command` where one command runs
  on its own. The file's own `_command` helper (shlex or `list2cmdline`) is gone: the
  core quotes the list. A user row's sentence comes from its verdict's cause
  (`_VERDICT_PROBLEMS`, one sentence per cause and, where the fault differs, per state).
- `packages/cache/src/moxi_cache/health.py`: the watcher's health row, the same way. The
  public texts other packages read (`RESTART`, `NO_CLAUDE_CODE`, `UNREAD_FIX`,
  `UNLISTED_FIX`, `uncovered_fix`, `entries_fix`) are unchanged.
- `packages/services/src/moxi_services/module.py`: `SHORT_SUMMARY = "every daemon and
  timer on the machine"`, `ANNOUNCES = 6`, and the alert timer's `title` ("Services
  alerts") and `purpose`.
- `packages/services/src/moxi_services/watch.py`: the approval watch is a run-time
  declaration, so its `title` ("Approval watch") and `purpose` are in `entry()` and in
  `watch_row()`. This is a third source file of services, beside the two the note names.
- `packages/cache/src/moxi_cache/module.py`: `SHORT_SUMMARY = "when a session's prompt
  cache goes cold"`, `ANNOUNCES = 6`, and the watcher's `title` ("Cache watcher"),
  `purpose` and `needed_by`.
- Both `tests/rows-pending.txt` are removed, and each package's changelog has its line.
- Row names, states, order and `detail` are unchanged. No page file changed, so no render
  test was added.

### The units' words

| unit | title | purpose | needed_by |
| --- | --- | --- | --- |
| services timer `alerts` | Services alerts | Tells the queue owner when a check or a timer's run starts failing, reminds daily and says when it clears. | (timer) |
| services timer `approvals` (run-time) | Approval watch | Turns off an approved timer that was changed, holds back a changed daemon, and tells the operator. | (timer) |
| cache daemon `watch` | Cache watcher | Keeps a clock for each live session's prompt cache, and acts when one is about to go cold. | Session cache clocks stand still, and no session is kept warm or recycled when its cache expires. |

A test in each package proves the unit's digest is the same with and without the words.

### Services rows

`none` is an empty field. "kept" means the row still passes that ready-made text as `fix`.
`<id>`, `<name>`, `<key>`, `<ref>` stand for values the check has.

| Row | Old remedy | Problem | Words | Command |
| --- | --- | --- | --- | --- |
| `store`, too new (fail) | the error's `fix`: upgrade it with \`moxi install services\` | The services list was written by a newer version of services, so this one cannot read it | none (fix kept) | none |
| `store`, busy (warn) | the error's `fix`: try again in a moment | Another process kept the services list locked, so its rows were not checked | none (fix kept) | none |
| `store`, upgrade refused (fail) | the refusal's own text | Moxi refused to upgrade the services list, so its rows were not checked | none (fix kept) | none |
| `store`, any other error (fail) | the error's `fix` | The services list could not be read, so its rows were not checked | none (fix kept) | none |
| `services/<name>`, cause `removing` | the verdict's `fix` | The removal of this daemon was started and never finished | none (fix kept) | none |
| cause `unknown` | none | Services could not read this daemon's state, so it is not known whether it runs | none | none |
| cause `missing`, on (fail) | the verdict's `fix` | This daemon is on, but its unit is missing from the system, so it does not run | none (fix kept) | none |
| cause `missing`, off (warn) | the verdict's `fix` | This daemon's unit is missing from the system | none (fix kept) | none |
| cause `not-wrapped` | the verdict's `fix` | This adopted timer lost the wrapper services gave it, so its runs are neither held nor recorded | none (fix kept) | none |
| cause `stopped` | the verdict's `fix` | This daemon was stopped by hand and has not been started again | none (fix kept) | none |
| cause `not-running` | the verdict's `fix` | This daemon is on, but it is not running | none (fix kept) | none |
| cause `no-login` | the verdict's `fix` | This daemon runs now, but it will not start at the next login | none (fix kept) | none |
| cause `running-off` | the verdict's `fix` | This daemon is off, but it still runs until the next login | none (fix kept) | none |
| cause `login-off` | the verdict's `fix` | This daemon is off, but it is still set to start at login | none (fix kept) | none |
| cause `armed-off` | the verdict's `fix` | This timer is off, but its schedule is still armed, so it keeps running | none (fix kept) | none |
| cause `not-armed` | the verdict's `fix` | This timer is on, but its schedule is not armed, so it never runs | none (fix kept) | none |
| cause `schedule-failed` | the unit's log, or the verdict's `fix` | This timer's schedule failed, so it does not run | none (fix kept) | none |
| cause `paused`, record unreadable (fail) | the verdict's `fix` | This timer's pause record could not be read, so it is not known whether it is paused | none (fix kept) | none |
| cause `paused`, kept (warn) | the verdict's `fix` | This timer is kept off by a pause that ends only when someone resumes it | none (fix kept) | none |
| cause `last-run` | the unit's log | The last run of this timer failed (or "service" for a triggered one) | none (fix kept) | none |
| cause `health`, fail | the unit's log | This daemon is running, but its health check fails | none (fix kept) | none |
| cause `health`, warn | none | This daemon is running, but its health check gives a warning | none | none |
| `services/<name>` hidden by services' own unit | `moxi services remove <name>` | A row you added has the name of one of services' own units, so it never shows | Remove the row you added | `moxi services remove <name>` |
| `project keys` | the error's `fix` | Projects could not be read, so the rows' project keys were not checked | none (fix kept) | none |
| `project:<key>` | add it with \`moxi projects add <key> --root DIR\`, or remove those rows and add them again without --project | Some services rows name a project that projects does not have | Add it with moxi projects add <key> --root DIR, giving the project's folder, or remove those rows and add them again without --project | none |
| `timer:<ref>` | `moxi services add <name> --unit <ref> --timer --enable` | A timer is armed on this account that the services list does not hold | Add it to the services list as <name>, which leaves it on | `moxi services add <name> --unit <ref> --timer --enable` |
| `timer inventory`, timed out | none | The read of this account's armed timers timed out, so one that no row holds may be missing | none | none |
| `timer inventory`, read in part | none | Some of this account's armed timers could not be read, so one that no row holds may be missing | none | none |
| `approvals`, one row | the operator approves each at their own terminal: moxi services approve ID | A timer or daemon runs without the operator's approval | Approve it at the operator's own terminal | `moxi services approve <id>` |
| `approvals`, several | the same | Some timers or daemons run without the operator's approval | Approve each one at the operator's own terminal: the first with this command, the others the same way with their own ids | `moxi services approve <first id>` |
| `approval:<id>` | moxi services show <id> shows it; moxi services approve <id> approves it as it is now | A timer or daemon was changed after the operator approved it | Look at it as it is now; if the change is wanted, approve it with moxi services approve <id> | `moxi services show <id>` |
| `message:<id>` (fail) | the next moxi services command or pass of the approval watch delivers it through comms; moxi doctor comms shows whether comms can | A message from services has not reached the operator yet | Check whether comms can deliver it; the next moxi services command or pass of the approval watch sends it again | `moxi doctor comms` |
| `approval watch`, missing (fail) | any moxi services command that changes something puts it back, or moxi install services | The approval watch is missing while something is approved, so no change is caught or reported | Install services again, which puts the approval watch back; any moxi services command that changes something does so too | `moxi install services` |
| `approval watch`, off (fail) | the same | The approval watch is off while something is approved, so no change is caught or reported | the same | `moxi install services` |
| `alerts`, services' config unreadable | the config error's `fix` | Services' settings could not be read, so it is not known whether alerts are on | none (fix kept) | none |
| `alerts`, comms absent | `moxi install comms` | Alerts are on, but comms is not installed, so nobody is told of a failing check | Install comms | `moxi install comms` |
| `alerts`, no queue owner | `moxi config set comms policy.queue_owner NAME` | Alerts are on, but comms has no queue owner, so nobody is told of a failing check | Name the queue owner: moxi config set comms policy.queue_owner NAME | none |
| `alerts`, queue owner unreadable | the same | Alerts are on, but comms' queue owner could not be read, so nobody is told of a failing check | the same | none |
| `alerts`, comms' config unreadable | the config error's `fix` | Alerts are on, but comms' settings could not be read, so nobody is told of a failing check | none (fix kept) | none |
| `alerts`, record unreadable | moxi services alerts runs a pass now | The alert pass's record could not be read, so the next pass starts its counts again | Run an alert pass now, which writes the record again | `moxi services alerts` |
| `alerts`, ring off | open a Claude chat with the Moxi connector so its startup records the address, or moxi config set comms connector.ring_chat true | Ringing the operator's chat is off, so an alert nobody read waits in the comms mail | Open a Claude chat with the Moxi connector so its startup records the address, or turn ringing on with moxi config set comms connector.ring_chat true | none |
| `alerts`, ring failed | the next pass rings again; moxi doctor comms shows the connector's ring | The last ring of the operator's chat failed | Check the connector's ring in comms' checks; the next alert pass rings again | `moxi doctor comms` |
| `schedule guard`, turns broken | `moxi doctor turns` | Turns is broken, so a shell command that turns on a timer is not refused | Run turns' checks to see what is wrong with it | `moxi doctor turns` |
| `schedule guard`, config unreadable | the config error's `fix` | Services' settings could not be read, so it is not known whether the schedule guard is on | none (fix kept) | none |
| `schedule guard`, the loader reports a problem | `moxi doctor turns` | The schedule guard is on, but turns reports a problem with it | Run turns' checks to see what its guard loader reports | `moxi doctor turns` |
| `schedule guard`, a guard is missing in turns | `moxi doctor turns` | The schedule guard is on, but turns does not run every part of it | the same | `moxi doctor turns` |

In the verdict rows the sentence says "daemon", "timer" or "service" by the row's kind.
A cause the file doesn't know still gets a sentence ("This daemon is not as it should be"
for `warn`, "This daemon does not work as it should" for `fail`), never None.

### Cache rows (`daemon watch health`)

| Case | Old remedy | Problem | Words | Command |
| --- | --- | --- | --- | --- |
| not reading, the unit has a log (fail) | `<log>; <NO_CLAUDE_CODE>` | The cache watcher runs but cannot list Claude's sessions, so their clocks stand still | Read the watcher's log to see why: <log>; <NO_CLAUDE_CODE> | none |
| not reading, no log (fail) | `moxi cache doctor; <NO_CLAUDE_CODE>` | the same | Run cache's own checks to see why; <NO_CLAUDE_CODE> | `moxi cache doctor` |
| stopped (fail) | `RESTART`: moxi services restart cache/watch, or without services stop moxi cache watch and start it again | The cache watcher has stopped, so session clocks stand still and nothing acts when a cache expires | Restart the cache watcher; without services, stop moxi cache watch and start it again | `moxi services restart cache/watch` |
| active long, no reading (warn) | `RESTART` | The cache watcher has run for a while without writing what it reads, so it may be stuck | the same | `moxi services restart cache/watch` |
| two or more old sessions with no clock (fail) | `moxi cache read <session>`, then the unread and uncovered fixes, joined by `; ` | Several long-running sessions have no cache clock, so nothing keeps them warm or acts at expiry | Read the clock record of <session> to see why it has no clock, then the same fixes joined by `; ` | `moxi cache read <session>` |
| one old session with no clock (warn) | the same | A long-running session has no cache clock, so nothing keeps it warm or acts at expiry | the same | `moxi cache read <session>` |
| unread accounts alone (warn) | `UNREAD_FIX` | The cache watcher cannot list one watched account's live sessions, so their clocks stand still | `UNREAD_FIX` with a capital: Check the account's home in the core's accounts list (moxi config moxi) and that claude agents --json runs with its CLAUDE_CONFIG_DIR | none |
| uncovered sessions alone (warn) | `uncovered_fix(...)` | Live Claude sessions run in an account the cache watcher does not watch, so they have no clock | that text with a capital | none |
| both (warn) | both, joined by `; ` | The cache watcher cannot list one account's sessions, and others run in an account it does not watch | both, joined by `; `, with a capital | none |

`<NO_CLAUDE_CODE>` is the constant's text, unchanged: "where Claude Code isn't used the
watcher has nothing to list: stop it with moxi services stop cache/watch until the next
login, or turn it off for good with moxi uninstall cache; either one also stops keep-warm
and recycle on expiry for OpenCode and Codex launches".

### What an alert prints, before and after

Alerts tell only `fail` rows, as `<module>  <name>: <detail>  fix: <fix>`.

- services, `message:7`. Before:
  `services  message:7: the operator hasn't been told that services/x was turned off  fix: the next moxi services command or pass of the approval watch delivers it through comms; moxi doctor comms shows whether comms can`.
  After:
  `services  message:7: the operator hasn't been told that services/x was turned off  fix: Check whether comms can deliver it; the next moxi services command or pass of the approval watch sends it again. Run: moxi doctor comms`.
- cache, `daemon watch health`, the watcher stopped. Before:
  `cache  daemon watch health: the watcher stopped at <time>; ...  fix: moxi services restart cache/watch, or without services stop moxi cache watch and start it again`.
  After:
  `cache  daemon watch health: the watcher stopped at <time>; ...  fix: Restart the cache watcher; without services, stop moxi cache watch and start it again. Run: moxi services restart cache/watch`.

`alerts.py` and services' list (`state.py`) needed no change. A user row's alert
(`services <id> last run`) reads the verdict directly and is unchanged.

### Tests and checks

All on Linux in this sandbox, one pytest run at a time, at most `-n 2`.

- services, whole suite at the final tree: 2209 passed, 1 skipped (74 s).
- cache, whole suite at the final tree: 1011 passed, 8 skipped (19 s).
- Both whole suites were run twice: once before and once after the last edits (four
  shortened sentences, the pause sentence, the test of every cause, the browser test).
  The first runs: services 2187 passed, 1 skipped; cache 1011 passed, 8 skipped.
- cache browser tests, Chromium, `-m browser`: 86 passed (236 s).
- services browser tests, Chromium, `-m browser`: `test_browser_page.py` 114 passed and
  6 failed at first (three tests, both clock settings). They held the drawn name of the
  `cache/watch` row against its name, and the row is now drawn "Cache watcher". Mended as
  the lead ruled for the same case in another stage (b15-fix-3-note.md): the test reads
  `title or name`, in three places (`test_moxis_own_rows_are_one_group_by_module`,
  `test_a_moxi_row_opened_links_its_module_and_settings`,
  `test_a_moxi_daemon_stopped_by_hand_reads_so_and_does_not_rise`). Run again with
  `-k "moxis_own_rows or moxi_row_opened or stopped_by_hand"`: 8 passed. The other eleven
  browser files: 97 passed (220 s). The whole `test_browser_page.py` was not run again
  after the mend: only those three tests changed.
- Not red at the base: those six failures come from this build's title, not the base.
- The changed tests that wait on time or a process (`test_doctor.py`, `-k "inventory or
  never_returns or wedged or failing_health"`): five runs at `-n 2`, 7 passed each.
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine,
  times, reads and starts pass).
- `uv run --locked moxi-dev check --only lint packages/services packages/cache`: exit 0.
- `moxi-dev check --only names` on both packages and ruff on every touched file: pass.
- Each package's `test_contract.py` passes with its waiting list gone.

Each doctor test that reaches a changed row asserts its `problem`, its whole `fix_words`
and its command. New tests: every verdict cause's sentence, and that the table of
sentences holds exactly the causes that can warn or fail; the refused store upgrade; an
unreadable queue owner; unreadable services settings (alerts row and guard row); turns
broken; one unapproved row; each announcement's short line and unit words.

**A row no test reaches:** the `approval watch` row's "off" sentence,
`packages/services/src/moxi_services/doctor.py:240`. Its "missing" twin is asserted in
`tests/test_watch.py`; no existing test turns the watch off while something is approved.

### Changed test files, for Windows and macOS (owed)

services: `tests/test_browser_page.py`, `tests/test_declared.py`, `tests/test_doctor.py`,
`tests/test_schedule_guard.py`, `tests/test_told.py`, `tests/test_watch.py`.
cache: `tests/test_health.py`.

### What the next slice must know

There is no next slice. A later stage that gives another module's unit a `title` will
meet the same three browser tests no more: they now read the title.

## Decisions the design left open

1. **A user row's remedy stays the verdict's `fix`, ready-made.** Weight: medium. The
   verdict (`verdict.py`) is read by the list, `show`, the page and the alert pass, and
   is not on the waiting list. Its `fix` is another object's text, so the row passes it
   as `fix` beside `problem`. Giving those remedies in parts would mean a new shape for
   `Verdict` and its readers. Forecloses nothing: a later stage can add parts to the
   verdict.
2. **Cache's not-reading row with a unit log gives the log inside the words, with no
   `fix`.** Weight: medium, the lead's to confirm. The contract check refuses a `fix`
   written as `f"{unit.log}; {NO_CLAUDE_CODE}"` beside a problem. The two forms it takes
   are the log alone as `fix` with words above it, or everything in the words. The first
   leaves the stop advice out of `fix`, so an alert for this failing row would read worse
   than before. The second keeps the whole remedy in `fix`, so it was built. Its cost: on
   the page the log has no `Copy` of its own. Before, `Copy` took the log and the prose
   together, which ran as no command. Forecloses nothing.
3. **Cache's restart always gives `moxi services restart cache/watch` as the command.**
   Weight: small. Of the two ways `RESTART` names, the first is the command and the words
   name the other. Asking whether services is installed would need a new `services` extra
   in cache (contract check 9), which is new public surface. Without services the command
   fails and leaves nothing worse.
4. **The approvals row gives `moxi services approve <first id>` as its command.** Weight:
   small. The old remedy held `ID` to fill in; the row knows the ids. An approval run
   anywhere but the operator's own terminal is refused, so the command leaves nothing
   worse. If the lead wants no one-step approval offered here, the words alone remain
   true with the command taken out.
5. **Which error's `fix` is ready-made.** Weight: small. Services' own `TooNew` and `Busy`
   write their `fix` in `errors.py`, yet they reach the row as an exception's `fix`, so
   they stay whole, as the note says for an exception's fix. The alerts row tells the
   comms config error from the other owner faults by `owner.fix` differing from
   `alerts.OWNER_FIX`.
6. **`RING_OFF_FIX` and `RING_FAILED_FIX` changed their text** (a capital, and the second
   now leads with what its command does). Weight: small. Both are in `doctor.__all__` and
   only this file and its tests read them.
7. **Off rows are untouched** (alerts off, guard off, turns absent): the stage is the rows
   that can warn or fail.
8. **No skill was here.** In place of module-shaping I read CONTRIBUTING.md and kept new
   names private (`_VERDICT_PROBLEMS`, `_KIND_WORDS`, `_verdict_problem`, `_TITLE`,
   `_PURPOSE`, `_RESTART_WORDS`, `_RESTART_COMMAND`); no public name was added or removed.
   In place of the commit skill: a message in the repo's style with no trailers.

No switch was added and no deploy step is needed. No setting, store or migration changed.

**Size:** the commit is 16 files: five source files, seven test files, two changelogs and
two removed waiting lists. That is one past "about 15". I did not cut by package, since
the sixteenth file is the browser test the title made red, and without it services would
land with a red test.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout. 719M by
`du -sh`; 34,396 files outside `.git` (34,429 with it). How long its clone took can't be
told from here; its folder was made at 06:27:10Z, three seconds before my first command.
Files read, all under `notes/designs/`:

- `doctor-words/cloud-prompt-b11.md`, `brief-b11-build-1.md`, `base-b11-1.md`,
  `note-b11.md`, `design.md`, `slices-b11.txt`: whole.
- `doctor-words/lead-notes.md`: its first 150 lines and lines 265 to 285, and a search
  for B11. `lead-notes-later-stages.md`: whole. `facts.md`: lines 100 to 125 and a search
  for services and cache. `b10-build.md`: its first 140 lines. `b15-fix-3-note.md`: whole.
- `ui-services-facts/design.md`: section 7, for the units' words.

Not read: `b1-build.md`, `b2-build.md`, `b4-build.md` (the note names them for the
fields; the core's own docstrings said the same) and `queue-dw-b11-vb1.md`.
No file I was sent to was missing.

**What this session could not do that a builder on the lead's computer does.**

- The rounds commands (claim, next, check, merge-target, finish, switch): none run. No
  switch was needed.
- The test machines: no Windows run and no macOS run.
- The commit step: no `moxi repo rules`, so no Commit-Check line.
- Skills: module-shaping and the commit skill were not here (decision 8).
- Firefox and WebKit runs, a render set and a look at a rendered picture.

**What I had to install or work around.**

- uv's system certificates, the `checker` user, uv and the CA bundle copied, tini from
  apt: about 15 s in all.
- Chromium: Playwright asks for revision 1248 and 1243 is installed; symlinked
  `chromium-1248` and `chromium_headless_shell-1248` to the 1243 folders. Under a minute.
- A foreground command ends after 10 minutes, so the whole suites and browser runs went
  detached with logs under `/home/checker`. Nothing of mine still runs.
- One slip: an early check of the contract findings ran `python -c` on `moxi_dev.contract`
  as the `checker` user without the homes pointed into the scratch folder. It reads source
  files only and wrote nothing; every later command outside pytest used the scratch homes.
- One slip: I gave pytest the contract tests of both packages in one run. It stopped at
  collection and ran nothing; I ran them apart after that.

**Times (UTC).** First command 06:27:13. Slice commit pushed 06:57:31. The report's push
follows this file. Of about 31 minutes of wall time, about 20 were test and check runs
(browser runs 12, whole suites 3, the static check 3, lint and the small runs 2).

**Token count,** from `/root/.claude/projects/-home-user/ba4db139-8d83-5edb-9fff-0cbb9ad0716c.jsonl`,
each assistant message id counted once, taken at 06:57:40Z: input 155; cache read
14,782,280; cache creation 228,071; output 67,688; 81 requests.

## Hand-in

state: done
left: none
owed: Windows, the changed services test files, from `packages/services`: `timeout -s INT -k 30 900 uv run --locked pytest -n 2 tests/test_declared.py tests/test_doctor.py tests/test_schedule_guard.py tests/test_told.py tests/test_watch.py`
owed: Windows, the changed cache test file, from `packages/cache`: `timeout -s INT -k 30 600 uv run --locked pytest -n 2 tests/test_health.py`
owed: macOS, the same two commands
owed: Firefox and WebKit, services' browser tests, from the repository's root: `timeout -s INT -k 30 1500 uv run --locked python -m pytest packages/services/tests/test_browser_page.py -n 2 -m browser`, and the same for the other `packages/services/tests/test_browser_*.py` files and for `packages/cache/tests`, with the browser chosen as the lead's computer chooses it
owed: Chromium, `test_browser_page.py` whole once more at the tip (only its three changed tests ran after the mend): `timeout -s INT -k 30 1500 uv run --locked python -m pytest packages/services/tests/test_browser_page.py -n 2 -m browser`
owed: the render set and a look at its pictures; no page file changed
owed: the queue's scoped check at the tip, which also runs the other packages' tests that read services or cache
owed: the lead's word on decision 2 (the log inside the words) and decision 4 (the approve command)

The stage is built in one commit, `be4c2771cbed`, on `claude/cloud-build-dw-b11`, pushed.
The quoted command of the `timer:<ref>` row is now the core's (`pasted_line`); before, on
Windows it was `list2cmdline`'s. The test asserts it through `pasted_line` and holds the
quoted unit name as it is on Linux and macOS (`'Nightly Reports.timer'`), so on Windows
that one assertion in `test_each_armed_timer_no_row_holds_warns_with_its_register_line`
is the first place to look if PowerShell's quoting differs.
