# B13 launcher doctor rows

## Slice 1: the whole stage

Commit `9a631e0de0f58de5af24ec12b448ce50c22a4cdb` on `claude/cloud-build-dw-b13`, from base `5194f7fe8d5a109912af94e7653d90a2f95b13c0`.

Every warning and failure the launcher shows the doctor now has a sentence, and its remedy is words plus a command only where one command runs as it stands. `SHORT_SUMMARY` is `launches sessions from presets`. The four timers (memory, queue, watch, scratch) each have a `title` and a `purpose`, and the announcement is at schema 6. The waiting list `tests/rows-pending.txt` is gone. Each row's name, state, order and `detail` are as they were, and so is when a row warns or fails.

No page file changed, so this stage adds no render test. No switch, no migration, no deploy step.

One thing in this report needs the lead's eye before the rest: **the stage is 18 files, not 14**. See "Decisions", first entry.

### What was built

- `packages/launcher/src/moxi_launcher/doctor.py`: 44 calls converted (41 `Row` calls that can warn or fail, and the helper `_unread`, which three faults reach). Three calls were already converted before this stage and are unchanged: the two `memory.warning` rows and the scratch scan that did not finish in time. `git grep` found no `doctor.record()` and no core `Row` made anywhere else in the package (`connector.py` makes the connector's own `StatusRow`, which is not the doctor's).
- `module.py`: `SHORT_SUMMARY`, `ANNOUNCES = 6`, and `title` and `purpose` on the `memory` and `queue` timers.
- `watch.py` and `scratch.py`: `title` and `purpose` on the `watch` and `scratch` timers, which are declared there at run time (`UNITS_FROM`) and not in `module.py`.
- `CHANGELOG.md`: one entry.
- Twelve test files, listed under "Native test files".

comms (`checks.py`) and usage (`module.py`) name the launcher's doctor but read no row's `fix`: comms only gives `moxi doctor launcher` as a command, and usage's line is prose. Nothing was changed there.

### Row ledger

`none` means the field is absent. Text in angle brackets is filled in at run time. `<Harness>` is the harness's display name (`Claude Code`, `Codex`), or its own name when the harness table has no row for it.

| Row or case | Old remedy | Problem | Words | Command |
| --- | --- | --- | --- | --- |
| `asking.<harness>`, a saved value lets calls run | `set <key> to "<value>" in <file>`, or `take <key> out of <file>` | `<Harness>'s saved settings let calls run that it would otherwise ask you about` | `Set <key> to "<value>" in <file>`, or `Take <key> out of <file>` | none |
| `asking.<harness>`, the value is in a file the administrator keeps | the same, then `; that is the administrator's to change` | `A setting your administrator keeps lets <Harness> run calls it would otherwise ask you about` | `Ask your administrator to set <key> to "<value>" in <file>` | none |
| `asking.<harness>`, the value is in another harness's file (Grok reading Claude Code's) | `set <key> to "<value>" in <file>` | `A <Other> setting that <Harness> also reads lets calls run that it would otherwise ask you about` | `Set <key> to "<value>" in <file>` | none |
| `asking.<harness>`, a file does not parse | none | `A file of <Harness>'s saved settings does not parse, so whether it still asks is not known` | `Correct <file> so that it parses` | none |
| `asking.<harness>`, a file can't be read | none | `A file of <Harness>'s saved settings could not be read, so whether it still asks is not known` | `See that <file> is a file you can read` | none |
| `asking.<harness>`, something else where a table belongs | none | `<Harness>'s saved settings hold something else where a table belongs, so whether it asks is not known` | `Correct <file> so that <key part> sits in a table` | none |
| `asking.<harness>`, no place for its files | none | `Where <Harness> keeps its saved settings can't be told, so whether it still asks is not known` | none | none |
| `memory cap`, can't be checked | none | `Session memory limits could not be checked` | none | none |
| `old-code.<session>` | `exit the session, then moxi launcher resume <id>, which keeps the conversation` | `A session runs Moxi code from before an update, and nothing restarts it` | `Exit the session, then run moxi launcher resume <id>, which keeps the conversation` | none |
| `scratch`, settings can't be read | none | `The launcher's settings can't be read, so the scratch sweep can't tell what to remove` | `Check the launcher's settings` | `moxi config launcher check` |
| `scratch`, the sweep's own error | `check the launcher's cache and state files, then run it again` (the error's `hint`) | `The scratch folders could not be looked at, so what waits to be removed isn't known` | `Check the launcher's cache and state files, then run the launcher checks again` | none |
| `scratch`, the store or the root can't be read | none | `Scratch folders could not be checked, so what waits to be removed isn't known` | none | none |
| `scratch`, removable folders over a day old | `moxi launcher scratch remove` | `A scratch folder that could be removed has waited over a day`. Several: `Scratch folders that could be removed have waited over a day` | `Remove what is due and finish what is half removed` | `moxi launcher scratch remove` |
| `scratch`, owner gone | `moxi launcher scratch remove --owner-gone` | `A scratch folder is left whose owner is gone`. Several: `Scratch folders are left whose owner is gone` | `Remove what is due and the folders whose owner is gone, and finish what is half removed` | `moxi launcher scratch remove --owner-gone` |
| `scratch`, unfinished trash | `moxi launcher scratch remove` | `A scratch folder is only half removed`. Several: `Scratch folders are only half removed` | `Remove what is due and finish what is half removed` | `moxi launcher scratch remove` |
| `scratch`, two or three of those together | the command of the case, with `--owner-gone` when any owner is gone | `Scratch folders wait to be removed, for more than one reason` | the words of the case, as above | the command of the case |
| `usage.store` | `remove MOXI_USAGE_STATE_HOME from launcher service and relaunch env` | `The run queue last found usage's store in another folder than usage uses here` | `Remove MOXI_USAGE_STATE_HOME from the launcher's service environment and from the relaunch pass lists` | none |
| `account.defaults`, account and profile folder disagree | `add this harness's accounts to moxi.accounts, then make the pins agree` | `The launch defaults pin an account and a profile folder that name different accounts` | `Add this harness's accounts to the core's accounts list, moxi.accounts, then make the two pins name the same account` | none |
| `account.defaults`, an account alone | `add this harness's accounts to moxi.accounts` | `The launch defaults name an account still looked up through usage, not the core's accounts list` | `Add this harness's accounts to the core's accounts list, moxi.accounts` | none |
| `account.defaults`, a profile folder alone | the same | `The launch defaults pick an account by profile folder, and the core's accounts list isn't set up yet` | the same | none |
| `account.<preset>`, account and profile folder disagree | `add this harness's accounts to moxi.accounts, then make the pins agree` | `A preset pins an account and a profile folder that name different accounts` | `Add this harness's accounts to the core's accounts list, moxi.accounts, then make the two pins name the same account` | none |
| `account.<preset>`, an account alone | the same old text | `A preset names an account still looked up through usage, not the core's accounts list` | `Add this harness's accounts to the core's accounts list, moxi.accounts` | none |
| `account.<preset>`, a profile folder alone | the same old text | `A preset picks an account by profile folder, and the core's accounts list isn't set up yet` | the same | none |
| `account.rotation.<entry>`, the entry and its preset name different accounts | the same old text | `A queue rotation entry names one account and its preset pins another` | `Add this harness's accounts to the core's accounts list, moxi.accounts, then make the entry and its preset agree` | none |
| `account.rotation.<entry>`, they agree, or the entry has no preset pin | the same old text | `A queue rotation entry's account is still looked up through usage, not the core's accounts list` | `Add this harness's accounts to the core's accounts list, moxi.accounts` | none |
| `account.relaunch-pass-env` | `remove CLAUDE_CONFIG_DIR from relaunch.pass_env and relaunch.director_pass_env` | `A relaunch pass list names Claude Code's folder variable, which does not change a relaunch's account` | `Take CLAUDE_CONFIG_DIR out of <first list that has it>`, and when both have it `, then from relaunch.director_pass_env the same way` | `moxi config set launcher <first list that has it> --remove CLAUDE_CONFIG_DIR` |
| `account.service-env` | `remove CLAUDE_CONFIG_DIR from the launcher or queue service environment, then reinstall or restart that service` | `A launcher service sets Claude Code's folder, so every launch it starts would use one profile` | `Remove CLAUDE_CONFIG_DIR from that service's environment, then install the launcher again or restart the service` | none |
| `scratch.codex-policy`, an include-only policy | `to let them have it, include MOXI_LAUNCHER_SCRATCH in that policy, and fix a file that can't be read` | `Codex's shell environment policy keeps a session's scratch folder from its tool shells` | `To let them have it, include MOXI_LAUNCHER_SCRATCH in that policy` | none |
| `scratch.codex-policy`, a file can't be read | the same old text | `A Codex settings file can't be read, so whether its tool shells get their scratch folder isn't known` | `Correct the file that can't be read` | none |
| `scratch.codex-policy`, both | the same old text | `Codex's tool shells don't get their scratch folder, and a Codex settings file can't be read` | `To let them have it, include MOXI_LAUNCHER_SCRATCH in that policy, and correct the file that can't be read` | none |
| `muse.api-key` | `to have Muse runs bill the key: moxi config set launcher muse.use_api_key true` | `A Meta API key is set here, but Muse launches don't get it and use the signed-in account` | `Only if Muse runs should bill the key, turn that on` | `moxi config set launcher muse.use_api_key true` |
| `child.<request>` | `moxi launcher end-child <request>` | `A child session still runs though the session that started it has ended` | `End the child session` | `moxi launcher end-child <request>` |
| `catalog.<harness>.table` | none (the detail ends with the line to type) | `No harnesses row names this harness's programs, so its shells can't be told from yours` | `Add a row that names its programs: moxi config set moxi harnesses --add '{name = "<harness>", programs = [...]}'` | none |
| `catalog.<harness>`, a flag the launcher sets is gone (fail) | `update moxi-launcher, or install the harness version its catalog was checked against` | `<Harness> no longer has a flag the launcher sets, so a launch that sets it would be refused` | `Update moxi-launcher, or install the harness version its catalog was checked against` | none |
| `catalog.<harness>`, the help could not be read | none | `<Harness>'s help could not be read, so its flags were not checked against the launcher's catalog` | none | none |
| `catalog.<harness>`, flags the catalog doesn't know | `nothing to do now: an unknown flag needs --off-posture`, or `... is refused` | `<Harness> has flags the launcher's catalog does not know yet` | `Nothing to do now: an unknown flag needs --off-posture`, or `Nothing to do now: an unknown flag is refused` | none |
| `catalog.<harness>`, a recorded flag no launch sets is gone | the same old text | `<Harness> no longer has a flag the launcher's catalog lists, one no launch sets` | the same | none |
| `catalog.<harness>`, another value shape | the same old text | `<Harness> takes another kind of value for a flag than the launcher's catalog holds` | the same | none |
| `catalog.<harness>`, two or three of those | the same old text | `<Harness>'s flags differ from the launcher's catalog in more than one way` | the same | none |
| `queue`, settings can't be read | none | `The launcher's settings can't be read, so the run queue's timer runs nothing` | `Check the launcher's settings` | `moxi config launcher check` |
| `queue`, the newest tick failed | none, or the remedy of who hears | `The run queue's last tick failed`. Several in a row: `The run queue's newest ticks failed, one after another`. When nobody would hear of a stop either, the sentence ends `, and nobody is told if the queue stops` | none, or the words of who hears, below | none, or the command of who hears, below |
| `queue`, the notice is switched off | `moxi config set launcher watch.queue_stop true` | `Nobody is told if the run queue stops, because that notice is switched off` | `Turn the notice of a stopped queue back on` | `moxi config set launcher watch.queue_stop true` |
| `queue`, nobody is named | `moxi config set comms policy.queue_owner NAME` | `Nobody is named to hear if the run queue stops` | `Name the queue's owner with moxi config set comms policy.queue_owner NAME, or add a name to the launcher's watch.queue_stop_to` | none |
| `queue.put-aside`, the launch log can't be read | none | `The launch log can't be read, so jobs the queue put aside can't be listed` | none | none |
| `queue.put-aside`, one job | `moxi launcher queue release <id>` | `The queue put a job aside after it faulted three ticks in a row, and it won't run until released` | `Release the job so the queue tries it again` | `moxi launcher queue release <id>` |
| `queue.put-aside`, several jobs | `moxi launcher queue release ID, for each` | `The queue put jobs aside after each faulted three ticks in a row, and they won't run until released` | `Release the first job so the queue tries it again, then each other one the same way with its own id` | `moxi launcher queue release <first id>` |
| `relaunch.fallback`, settings can't be read | none | `The launcher's settings can't be read, so who hears of a failed relaunch isn't known` | `Check the launcher's settings` | `moxi config launcher check` |
| `relaunch.fallback`, a live launch reaches only itself | `moxi config set launcher relaunch.fallback NAME` | `A failed relaunch of a live session would reach no awake agent, only the operator's mail` | `Name an agent to tell instead: moxi config set launcher relaunch.fallback NAME` | none |
| `queue.path`, the timer's PATH can't be told | none | `Where the queue's timer looks for programs can't be told, so it may not find your harnesses` | none | none |
| `queue.path`, the timer would not find a harness | the system's fix from `units.search_path`, or the launcher's own text for a folder units left out, joined with `; ` | `The queue's timer would not find a harness that your terminal finds` | none when only the system's fix applies, which stays `fix`. For a folder units left out: `Put <command> in a folder that is a full path, exists and isn't a virtual environment's, since <folder> is left out of units' PATH (<why>), then type moxi modules in your own terminal and run moxi install launcher` | none |
| `queue.path`, the timer would start another file | the same | `The queue's timer would start another copy of a harness than your terminal does` | the same | none |
| `queue.path`, both | the same | `The queue's timer would miss one harness and start another copy of one than your terminal does` | the same | none |
| `keep-warm.timer`, cache has no `asking` | none (the detail says to upgrade) | `The installed cache is too old to say whether launched sessions are kept warm` | `Upgrade moxi-cache, then restart its watcher` | none |
| `keep-warm.timer`, `asking` answers null | none (the detail says to upgrade) | `The installed cache is too old to keep launched sessions warm on this system` | `Upgrade moxi-cache, then restart its watcher` | none |
| `keep-warm.timer`, cache refuses the subscription | `moxi cache timers` | `Cache refuses the launcher's keep-warm request, so no launched session is kept warm` | `See the reason, listed under refused` | `moxi cache timers` |
| `keep-warm.timer`, the watcher is older than cache | `moxi services restart cache/watch, or without services stop moxi cache watch and start it again` | `Cache's watcher was started before cache was upgraded, so launched sessions are not kept warm` | `Restart cache's watcher, or without services stop moxi cache watch and start it again` | `moxi services restart cache/watch` |
| `keep-warm.timer`, the launch log can't be read | none | `The launch log could not be read, so whether launched sessions are kept warm is not known` | none | none |
| `keep-warm.timer`, the watcher doesn't ask about launched sessions | the restart text above | `Cache's watcher does not ask about a launched session, so keep-warm does nothing for it`. Several: `Cache's watcher does not ask about some launched sessions, so keep-warm does nothing for them` | the restart words above | `moxi services restart cache/watch` |
| `session.clock`, the launch log can't be read | none | `The launch log could not be read, so whether cache's watcher covers the live launches is not known` | none | none |
| `session.clock`, cache has no `uncovered` | none (the detail says to upgrade) | `The installed cache is too old to say whether keep-warm and expiry settings act on live launches` | `Upgrade moxi-cache` | none |
| `session.clock`, the watcher isn't reading | `moxi cache doctor` | `Cache's watcher isn't reading, so whether it covers the live launches' sessions is not known` | `See cache's own checks, which say why` | `moxi cache doctor` |
| `session.clock`, an uncovered session (fail) | `cache.uncovered_fix(...)`, cache's own text | `Cache's watcher doesn't cover a live launch's session, so its keep-warm or expiry setting can't act` | none: cache's fix stays whole in `fix` | none |

The longest fixed sentences are 100 characters (the relaunch pass list, and the Codex file that can't be read). The contract check refuses only past 100.

### The units' words

| Timer | Declared in | `title` | `purpose` |
| --- | --- | --- | --- |
| `memory` | `module.py` | `Memory shortage check` | `Checks every minute whether this computer is running short of memory, and warns when it is.` |
| `queue` | `module.py` | `Run queue` | `Starts the next queued jobs that have room, once a minute.` |
| `watch` | `watch.py` | `Launcher watch` | `Tells someone when the run queue stops, a round's lead goes cold with work out, keep-warm can't read a session, or a launch's model can't be priced.` |
| `scratch` | `scratch.py` | `Scratch folder sweep` | `Removes the scratch folders of ended launches and queue jobs once their keep and quiet time have passed.` |

The launcher has no daemon, so nothing has `needed_by`. Each `doc` is as it was. `test_each_timer_has_its_words_and_no_unit_changes_by_them` (`tests/test_module.py`) holds that each timer's digest is the same with and without the words, that no key was added but the two, and that the queue timer's digest equals the digest of its declaration as it was before this stage.

### Coverage

Every `Row` call that can warn or fail has a test that asserts its sentence, its whole words and its command (or that it has none). These branches of a sentence or of the words have no assertion of their own text:

- `doctor.py` line 385, `Ask your administrator to take <key> out of <file>`: only Claude Code has a file the administrator keeps, and its key has a value to put back, so no state reaches the `take ... out` form there today. The `set` form is asserted.
- `doctor.py` lines 777 to 778: the pair "owner gone and unfinished trash" and all three faults together. One of each alone, two of each alone, "overdue and owner gone" and "overdue and unfinished" are asserted, and one line builds the general sentence for every pair.
- `doctor.py` line 1176, `Nothing to do now: an unknown flag is refused` beside the "gone" and "another value shape" sentences: it is asserted beside "has flags the catalog does not know yet" only.
- `doctor.py` line 1243, the failed tick together with "nobody is named": the failed tick together with the switched-off notice is asserted, and the same line adds the clause.

### Tests and checks

All on Linux in this sandbox, as the user `checker`, from the repository's root, one pytest at a time, `-n 2`, no `--basetemp`.

| Run | Result |
| --- | --- |
| Base, before any edit: the ten test files the note names and `test_contract.py` | 580 passed |
| The whole launcher suite, default tier, on the finished source (`packages/launcher/tests`) | 14685 passed, 14 skipped, in 583 s |
| The slow tier (`-o addopts= -m 'slow and not browser and not live and not build'`) | no test selected: the launcher has none marked slow |
| Browser tests in Chromium (`-o addopts= -m browser --dist loadgroup`), the 36 `test_browser*.py` files in four parts by file name | 142, 169, 125 and 110 passed: 546 passed, none failed, in 548, 511, 403 and 298 s |
| The twelve changed test files and `test_contract.py`, at the committed tree | 935 passed, 1 skipped |
| `ruff check packages/launcher` | pass |
| `moxi-dev check --only names packages/launcher` | pass |
| `moxi-dev check --only lint packages/launcher` | `packages: launcher \| sync pass \| lint pass \| exit 0` |
| `moxi-dev check --static` | exit 0: tags, refs, names, ruff, release, pronouns, machine, times, reads and starts pass; its summary says `packages: none` and `no suites run`, as it does for a static run |

Nothing was red, at the base or after.

The whole suite ran once, before four tests were added that cover sentences no test reached (the two-fault `queue.path` row, the plural and paired `scratch` sentences, the Codex policy beside an unreadable file, and the `asking` row with no place). Only tests changed after that run, plus one paragraph of `doctor.py`'s module description, so the whole suite was not run again: the twelve changed files and the contract test were, at the committed tree. The browser tests ran on the finished source; no page file changed.

No test added or changed here waits on time, a process or a socket, so none was repeated five times.

The cloud check was not run here. `moxi rounds check` and `finish` are the queue's.

### What the next slice must know

There is no next slice: the stage is one slice.

## Decisions

The design left no choice open for this stage beyond applying sections 2 and 3 row by row. These are the calls made while doing that.

- **The stage is 18 files, past the cap of about 15. Major for the process, minor for the code. Forecloses nothing.** The note counted 14: two source files, ten test files, the changelog and the waiting list. Four more were needed. `watch.py` and `scratch.py`, because two of the launcher's four timers are declared there at run time and not in `module.py`, and the stage's done line says the units of launcher have their words. `tests/test_module.py` and `tests/test_tick.py`, because each pins `ANNOUNCES == 3`, which schema 6 changes. The note says that past about 15 the rows are converted in the file's order and the file stays on the waiting list. That cut can't shrink this stage: all the rows are in one file, which is either on the list or off it, and the four extra files come from the timers' words, not from the rows. The other way to get under the cap is to leave the words of `watch` and `scratch` to a later stage, which saves two files and leaves the done line untrue. So the stage was built whole, in one commit. If the lead wants it under the cap, the clean cut is: revert the two hunks in `watch.py` and `scratch.py` with the `watch` and `scratch` entries of the test in `test_module.py` and the `title` and `purpose` lines in `test_watch.py`. Nothing else depends on them.
- **`old-code`: no command. Minor.** The remedy is to exit the session and then run `moxi launcher resume`. Run alone, while the session still runs, the resume would start the same session twice. So both steps are in the words.
- **`account.relaunch-pass-env`: a command where there was none. Minor.** `moxi config set launcher relaunch.pass_env --remove CLAUDE_CONFIG_DIR` takes the entry out and leaves nothing worse. When both lists hold it, the command is for the first and the words name the second. The variable's name reaches the command through a constant (`PROFILE_ENV`), since the contract check reads a word all in capitals written out in a command as something to fill in. It is the real word here, not a placeholder.
- **The watcher restart keeps both ways. Minor.** `moxi services restart cache/watch` is the command and the words name the other way, as section 3 says for `A, or B`. The command fails harmlessly where services isn't installed. Choosing by whether services is installed, as comms does, would need a link from the launcher to services that the package doesn't declare, so it was left out.
- **`queue`, a failed tick: no remedy of its own. Minor.** The row had none before, and nothing in the launcher repairs a failing tick by one command. The words and command are those of "who hears", when that part of the row also warns.
- **`queue.path`: the system's fix stays `fix`; the launcher's own text goes in the words. Minor.** `units.search_path`'s fix is ready-made. The text for a folder that units left out is the launcher's own, so it is `fix_words`, reworded to start with what to do. When a row has both kinds, the words stand above the ready-made fix, which is the shape the core's `Row` describes for words over a ready-made text. Its old `; ` between the folder and what to do about it became `since ...` inside one sentence.
- **`scratch`, the sweep's own error: the words are the row's, not the error's `hint`. Minor.** `ScratchError.hint` is the package's own constant, and it says `run it again`, meaning the sweep. The row says to run the launcher checks again. The hint itself is unchanged for the sweep's command line.
- **Rows that can't read the launcher's settings get `moxi config launcher check`. Minor.** `queue`, `relaunch.fallback` and `scratch` had no remedy. The `memory.warning` row, converted before this stage, already gives this command for the same fault. The settings error's own text and fix stay in the detail.
- **`keep-warm.timer` and `session.clock` on an old cache: `Upgrade moxi-cache` as words. Minor.** The detail already said so and the row had no fix. There is no one command that upgrades a module here, so there is none.
- **`muse.api-key`: the words say what the switch costs. Minor.** The command makes Muse runs bill the person's Meta API key, so the words are `Only if Muse runs should bill the key, turn that on`.
- **Sentences for several faults at once. Minor.** `scratch`, `catalog.<harness>` and `queue.path` can hold two or three faults in one row. One fault gets its own sentence. Several get one general sentence, and the detail lists each.
- **`asking`, the administrator's file. Minor.** The words are `Ask your administrator to ...` in place of the old `...; that is the administrator's to change`.
- **A test's stand-in was widened. Minor.** `tests/test_harness_homes.py` replaced `harness_table.known` with a function that took no argument. The catalog rows now ask the table for the harness's display name, which passes the environment, so the stand-in takes it.

**Without the skills.** The brief names the commit skill and module-shaping, and neither is here. In place of the commit skill's step I read `git log` for the message's shape and ran ruff and `moxi-dev check --only names` before the commit; there is no `Commit-Check` trailer, since `moxi repo rules` doesn't run here. In place of module-shaping I read CONTRIBUTING.md and kept to what the stage adds to public surface: one announcement name the core already reads (`SHORT_SUMMARY`), the unit words the core already reads at schema 6, and four module-level constants in `doctor.py` (`ACCOUNTS_LIST`, `CHECK_SETTINGS`, `PROFILE_ENV`, `RESTART_COMMAND`). `doctor.RESTART` keeps its name and now holds the words of the restart, not the command; a search of the repository found no reader of it outside the launcher's own tests.

**Switches.** None to record: the stage adds no setting and needs no step after landing.

## Native test files

Changed in this stage, for Windows and macOS:

- `packages/launcher/tests/test_compose_scratch.py`
- `packages/launcher/tests/test_doctor.py`
- `packages/launcher/tests/test_doctor_asking.py`
- `packages/launcher/tests/test_doctor_old_code.py`
- `packages/launcher/tests/test_harness_homes.py`
- `packages/launcher/tests/test_memory_warning.py`
- `packages/launcher/tests/test_module.py`
- `packages/launcher/tests/test_muse.py`
- `packages/launcher/tests/test_plain_acts.py`
- `packages/launcher/tests/test_scratch.py`
- `packages/launcher/tests/test_tick.py`
- `packages/launcher/tests/test_watch.py`

Commands asserted as text are built with `moxi.terminal.pasted_line` wherever a word could be quoted differently on Windows. The plain ones (`moxi install comms`, `moxi config launcher check`, `moxi config set launcher muse.use_api_key true`) are compared as written, as the tests before this stage did.

### Native commands still owed

Neither Windows nor macOS has run these. From `packages/launcher` in the isolated checkout. On Windows, `$timebound` is Git for Windows' `usr/bin/timeout.exe`.

```powershell
$env:PYTHON_KEYRING_BACKEND = 'keyring.backends.null.Keyring'
Remove-Item Env:MOXI_USAGE_STATE_HOME -ErrorAction SilentlyContinue
Remove-Item Env:CLAUDE_CONFIG_DIR -ErrorAction SilentlyContinue
& $timebound -s INT -k 30 600 uv run --locked pytest -q -n 2 -p no:cacheprovider tests/test_compose_scratch.py tests/test_doctor.py tests/test_doctor_asking.py tests/test_doctor_old_code.py tests/test_harness_homes.py tests/test_memory_warning.py tests/test_module.py tests/test_muse.py tests/test_plain_acts.py tests/test_scratch.py tests/test_tick.py tests/test_watch.py tests/test_contract.py
```

```sh
env -u MOXI_USAGE_STATE_HOME -u CLAUDE_CONFIG_DIR PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring timeout -s INT -k 30 600 uv run --locked pytest -q -n 2 -p no:cacheprovider tests/test_compose_scratch.py tests/test_doctor.py tests/test_doctor_asking.py tests/test_doctor_old_code.py tests/test_harness_homes.py tests/test_memory_warning.py tests/test_module.py tests/test_muse.py tests/test_plain_acts.py tests/test_scratch.py tests/test_tick.py tests/test_watch.py tests/test_contract.py
```

## Deploy

No switch, migration or manual step.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout: 720M by `du -sh`, 34,433 files outside `.git` (34,466 with it). It was cloned before the session's first command, so how long the clone took can't be told from here. Read from it, all under `notes/designs/`:

- `doctor-words/cloud-prompt-b13.md`, `brief-b13-build-1.md`, `base-b13-1.md`, `note-b13.md`, `slices-b13.txt` and `design.md`, each whole
- `doctor-words/b25-build.md`, whole (the landed loadout row stage the note names)
- `doctor-words/facts.md`, its first 80 lines and its lines on launcher
- `doctor-words/lead-notes.md`, its headings and the lines that name B13 or launcher, not the whole file
- `doctor-words/b13-commission.txt`, its first five lines (the brief carries the same block)
- `ui-services-facts/design.md`, section 7 (what a unit's `title`, `purpose` and `needed_by` must be)

No file the brief, the note or the design sent me to was missing. Not read: the earlier stages' build reports other than B25's, and `lead-notes.md` beyond the lines above; the brief asks for both, and I kept to what bears on this stage to stay inside the context mark. The loadout history the note points to (`git log main -- packages/loadout/...`) was read as B25's report and as the landed comms commit `d2608a0d` in the moxi checkout, whose test of the daemon's words and digest this stage's timer test follows.

**What this session could not do that a builder on the lead's computer does.**

- The rounds commands (claim, next, check, merge-target, finish, switch): not run; there is no round store here. No switch needed recording.
- The test machines: no run on mini-2 (Windows) or mac-1 (macOS); both are owed, with their commands above.
- The commit step: no `moxi repo rules` and no `Commit-Check` trailer; the commit was made under this place's own identity with a message in the repo's style, ending `[skip ci]`.
- Skills: neither the commit skill nor module-shaping is here; "Decisions" says what was decided without them.
- Firefox and WebKit runs, a render set, and a look at a render test's picture: not made.
- Main was not merged into the branch: the branch stands on `5194f7fe`.

**What had to be installed or worked around.** The setup the prompt lists took about 15 seconds in all:

- `native-tls = true` in `/etc/uv/uv.toml`; uv calls the key deprecated on every run and works.
- The user `checker`, uv and the CA bundle copied for it, the checkout given to it, `safe.directory` set for root.
- `tini`, by apt.
- Chromium: Playwright asks for revision 1248 and this place holds 1243. `/opt/pw-browsers/chromium-1243` and `chromium_headless_shell-1243` were linked as `chromium-1248` and `chromium_headless_shell-1248` under `/home/checker/.cache/ms-playwright`. All 546 browser tests passed on it. A few seconds.
- `moxi-dev check --static` refuses `--base`, so it ran against its default base. One failed start, a few seconds.
- The first whole-suite run and the browser parts each need more than a foreground command's ten minutes, so they ran detached with their output in logs under `/home/checker`, and I waited on the logs. Nothing of mine was running when this report was written.
- The static check, which runs moxi code outside pytest, ran with `HOME`, `MOXI_HOME` and the XDG folders pointed into `/home/checker/scratch/home` and `MOXI_ANCHOR_HOME` set inside it.

**Times (UTC, 2026-12-29).** First command 06:42:02. The slice's push 07:40:40; the report's push follows it by a few minutes and is the last. Of about 59 minutes to the slice's push, about 44 were test and check runs: the whole suite 10, the browser parts 29, the static check 3, and the smaller runs 2.

**Token count.** From this session's transcript, the one `.jsonl` under `/root/.claude/projects`, summed once per message id, taken at 07:40:43 UTC, before this report was written:

- input_tokens: 153
- cache_read_input_tokens: 16,269,848
- cache_creation_input_tokens: 278,882
- output_tokens: 93,650
- requests: 79

## Hand-in

state: done
left: none
owed: Windows run of the twelve changed launcher test files and test_contract.py on mini-2, with the PowerShell command under "Native commands still owed"
owed: macOS run of the same files on mac-1, with the sh command under "Native commands still owed"
owed: Firefox and WebKit runs of launcher's browser tests; from packages/launcher: `timeout -s INT -k 30 2400 uv run --locked pytest -q -n 2 -p no:cacheprovider -o addopts= -m browser --dist loadgroup --browser firefox tests` and the same with `--browser webkit` (the flag as the repo's browser tests take it on the lead's computer; not tried here)
owed: a render set at the tip and a look at its pictures, on the lead's computer; this stage changed no page file and adds no render test
owed: the lead's or the queue's `moxi rounds check moxi/doctor-words B13 --wait`, then finish
owed: the lead's word on the stage's size, 18 files against the cap of about 15 (first entry under "Decisions")

The stage is one commit, `9a631e0de0f58de5af24ec12b448ce50c22a4cdb`, on `claude/cloud-build-dw-b13`, from base `5194f7fe8d5a109912af94e7653d90a2f95b13c0`; this report is the commit after it. Every failing or warning row of the launcher's doctor has its sentence and its fix in parts, the launcher has its short line, and its four timers have their words. On Linux the whole launcher suite, its browser tests in Chromium, ruff, names, lint and the static check passed. Main is not merged in. The builder does not finish: the queue sends the check.
