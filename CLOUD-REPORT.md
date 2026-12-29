# B18 cloud doctor rows

## Slice 1: B18, the whole stage

Commit `fb18b54a` on `claude/cloud-build-dw-b18`, from base `236aa494cafedd43f5c8199bbb1876299e8bec41`. No slice was on the branch before it. Main was not merged in: there are no rounds commands here, and the base is the commission's base.

Every warning and failure `moxi doctor cloud` shows now has a sentence, and its remedy is words plus a command only where one command is safe to run alone. Each command is a list of words from the start, which `Row` quotes with `moxi.terminal.pasted_line`, so a path with a space or with backslashes stays one word. A command that a remedy writes into its words, behind another fault's or as the other half of an `or`, goes through `pasted_line` too. `SHORT_SUMMARY` is `Claude Code cloud sessions with your modules` (44 characters), as facts.md has it, and cloud announces no `SHOWN_ON`. `tests/rows-pending.txt` is gone, because its one line, `doctor.py`, was its whole list. Ok and off rows are unchanged, and no row's name, state, order, or detail changed. When a row warns or fails is unchanged too.

`git grep` for a doctor `Row(` or a `record()` elsewhere in the package found nothing else. `repos.py`'s `Row` is a row of the repos setting. `gate.py` and `ledger.py` have functions named `record` that write cloud's own files. I left all three alone.

The files are `doctor.py`, `module.py`, `watch.py`, the changelog, the waiting list, and three test files. `watch.py` is a third source file, which the note's size count did not list. The reason: the notes watcher row needs to tell a stopped watcher from notes held back, and the row only gets the lines `watch.report()` gives it. I didn't want to match the line's text, so `Said` gained a field, `off_reason`, set only on the line that says the watcher is off, plus one constant, `NOT_RUNNING`. Nothing else in `watch.py` changed. No page file changed, so this stage adds no render test. No switch, migration, or deploy step.

### Row ledger

`none` means the field is absent. "ready-made" means the fix the row was handed stays whole as `fix`, beside the sentence. Where a row gathers several faults, the several-faults line gives the sentence, the words joined in order, and the command.

| Row or case | Old remedy | Problem | Words | Command |
| --- | --- | --- | --- | --- |
| settings and repos, settings unreadable | `moxi config cloud` | Cloud's settings cannot be read | none; `ConfigError.fix` ready-made. If the error has no fix: See cloud's settings and what each holds | none; with the fallback `moxi config cloud` |
| settings and repos, one refused repos row | `moxi config set cloud repos.<owner>/<name> '{ ... }', or moxi config unset cloud repos.<owner>/<name>` | A row of cloud's repos setting is refused | Correct the refused row with moxi config set cloud repos.<owner>/<name> '{ ... }', or remove it with moxi config unset cloud repos.<owner>/<name> | none (fill-ins) |
| settings and repos, several refused rows | same | Some rows of cloud's repos setting are refused | Correct each refused row with … (the same) | none |
| loadout folder, cloud settings unreadable | `moxi config cloud` | Cloud's settings cannot be read, so the loadout folder is not checked | ready-made `exc.fix` | none |
| loadout folder, no loadout_repo | `moxi config set cloud loadout_repo <owner>/<name>` | No loadout repo is set, so a session gets no skills or global instructions | Name the GitHub repo that holds your loadout folder with moxi config set cloud loadout_repo <owner>/<name> | none |
| loadout folder, loadout's settings unreadable (ConfigError) | `moxi doctor loadout` | Loadout's settings cannot be read, so the loadout folder is not checked | ready-made `exc.fix` | none |
| loadout folder, loadout does not load (LookupError) | `moxi doctor loadout` | same | See why loadout cannot be read | `moxi doctor loadout` |
| loadout folder, source empty | `moxi config set loadout source <folder>` | Loadout's source setting is empty, so cloud cannot check the loadout folder | Name your loadout folder with moxi config set loadout source <folder> | none |
| loadout folder, git gives no work tree | `moxi doctor cloud` | Git did not say whether the loadout folder is a clone, so it is not checked | Check that git runs here, then check again | `moxi doctor cloud` |
| loadout folder, in no work tree | `make it a clone of <repo>` | The loadout folder is not in a git clone, so a session cannot get it from GitHub | Make the loadout folder a clone of <repo> | none |
| loadout folder, remotes unreadable | `moxi doctor cloud` | Git did not list the loadout folder's remotes, so it is not checked | Check that git runs here, then check again | `moxi doctor cloud` |
| loadout folder, no remote for the repo | `git -C <top> remote add origin https://github.com/<repo>.git` (unquoted) | The loadout folder has no remote for the loadout repo, so your changes do not reach sessions | Add the loadout repo as the folder's remote origin, or under another name if origin is taken | `git -C <top> remote add origin https://github.com/<repo>.git`, a list |
| loadout push, loadout does not load | `moxi doctor loadout` | Loadout cannot be loaded, so the loadout push is not checked | See why loadout will not load | `moxi doctor loadout` |
| loadout push, push state raises | `moxi doctor loadout` | Loadout could not read whether the loadout folder can be pushed | See what loadout's own rows say | `moxi doctor loadout` |
| loadout push, off, loadout gives `state.fix` | `state.fix` | The loadout push is off, so the folder reaches GitHub only by your own push, unscanned | ready-made `state.fix` | none |
| loadout push, off, no `state.fix` | `moxi install loadout --with repo,secrets` | same | Install loadout with repo and secrets, which turns its push on | `moxi install loadout --with repo,secrets` |
| loadout push, last refused | `last.next_step() or last.fix or moxi loadout push` | The last push of the loadout folder was refused | ready-made `last.next_step()` or `last.fix`. When neither: Try the push again | the fallback: `moxi loadout push` |
| loadout push, last failed | same | The last push of the loadout folder did not succeed | same | same |
| notes, exports unreadable | `moxi doctor notes` | Notes' exports cannot be read, so what a session gets of them is not checked | See what notes' own rows say | `moxi doctor notes` |
| notes, one export with a problem | none | A notes export cannot be used, so a session does not get its notes | Mend each export the detail names, as notes' own rows say | `moxi doctor notes` |
| notes, several such exports | none | Some notes exports cannot be used, so a session does not get their notes | same | same |
| notes, modules lists notes | none | Cloud's modules setting lists notes, so notes written in a session are lost with it | Take notes off cloud's modules setting, so a session gets notes by the exports alone | none |
| notes, a GitHub token in env | none | Cloud's env setting holds a GitHub token, which widens what a session can reach | Take the token out of cloud's env setting and out of the cloud environment's variables | none |
| notes, several of these | none | More than one thing about notes in cloud sessions needs you | each fault's words, in order, joined with `. ` | the export's `moxi doctor notes` when an export is at fault, else none |
| memory export, repos unreadable | `moxi config cloud` | Cloud's repos setting cannot be read, so memory's exports are not checked | ready-made `exc.fix` | none |
| memory export, memory's settings (ConfigError) | `moxi doctor memory` | Memory's settings cannot be read, so its exports are not checked | ready-made `exc.fix` | none |
| memory export, memory does not load (LookupError) | `moxi doctor memory` | same | See why memory cannot be read | `moxi doctor memory` |
| memory export, git can't list remotes | `moxi doctor cloud` | Git did not list the remotes of a memory export folder, so the exports are not checked | Check that git runs here, then check again | `moxi doctor cloud` |
| memory export, one repo missing | `clone each repo, then name the clone … (moxi config memory)` | A project's memory repo has no export folder, so its sessions get no past sessions | Clone the repo, then name the clone as the project's folder in memory's export.dirs with moxi config memory | none |
| memory export, several missing | same | Some projects' memory repos have no export folder, so their sessions get no past sessions | Clone each repo, then … (the same) | none |
| terminal start, no claude | `install Claude Code` | Claude Code is not on PATH, so a cloud session starts from here only by its link | Install Claude Code, or start sessions by their link | none |
| terminal start, not signed in | `run claude and sign in` | Claude Code is not signed in, so a cloud session starts from here only by its link | Run claude and sign in | none |
| terminal start, auth status timed out or could not run | `run claude and sign in` | Claude Code did not say whether it is signed in, so a session starts only by its link | Check that claude runs here and is signed in | none |
| terminal start, no private terminal | none | Moxi cannot open a private terminal here, so a terminal start runs only in your own terminal | Run moxi cloud start --cli from your own terminal | none |
| install_from, settings unreadable | `moxi config cloud` | Cloud's settings cannot be read | ready-made `exc.fix` | none |
| install_from, not a git URL | `moxi config set cloud install_from git+https://github.com/<owner>/<repo>@<ref>` | Where sessions install Moxi from is not a git URL they can use | Set a git URL with moxi config set cloud install_from git+https://github.com/<owner>/<repo>@<ref>, or empty it so sessions install released versions | none (fill-ins) |
| session guards, settings unreadable | `moxi config cloud` | Cloud's settings cannot be read, so the session guards are not checked | ready-made `exc.fix` | none |
| session guards, making the script raised | none | Cloud could not make the setup script, so the guards it carries are not checked | Mend what the error in the detail names, then print and paste moxi cloud script again | none |
| session guards, refused for the guards | `moxi config set cloud session_guards.enabled false` | The setup script would be refused for the guards it would carry | Turn the session guards off, which leaves cloud sessions without your guards, or mend what the detail names | `moxi config set cloud session_guards.enabled false` |
| session guards, refused for something else | `fix that, then print and paste moxi cloud script again` | The setup script would be refused, so it cannot be printed for a new session | Mend what the detail names, then print and paste moxi cloud script again | none |
| session guards, install_from at a commit | `leave install_from empty for released versions, or name a branch` | Sessions install Moxi at a fixed commit, so they get no fix made after it | Empty install_from so sessions install released versions, or name a branch in it, then print and paste moxi cloud script again | `moxi config unset cloud install_from` |
| trigger gate, settings unreadable | `moxi config cloud` | Cloud's settings cannot be read, so the trigger gate is not checked | ready-made `exc.fix` | none |
| trigger gate, turns missing | `moxi install turns` | Turns is not installed, so the trigger gate does not run | Install turns, which runs the gate | `moxi install turns` |
| trigger gate, rounds not installed | `moxi install rounds, or moxi config set cloud triggers_guard.round false` | Rounds is not installed, so the trigger gate refuses every cloud build | Install rounds, or turn the round check off with moxi config set cloud triggers_guard.round false, which removes that guard | `moxi install rounds` |
| trigger gate, rounds will not load at the interface | same | The trigger gate cannot load rounds, so it refuses every cloud build | See why rounds will not load, or turn the round check off with … (the same), which removes that guard | `moxi doctor rounds` |
| trigger gate, turns and rounds both | the two joined with `; ` | The trigger gate lacks modules it needs, so it does not work as set | Install turns, which runs the gate. Install rounds with moxi install rounds, or turn … (or `See why rounds will not load with moxi doctor rounds, or turn …`) | `moxi install turns` |
| trigger setup checks, settings unreadable | `moxi config cloud` | Cloud's settings cannot be read, so the trigger setup checks are not checked | ready-made `exc.fix` | none |
| trigger setup checks, no loadout_repo | `moxi config set cloud loadout_repo <owner>/<name>` | The trigger loadout check is off, because no loadout repo is set | Name the loadout repo with moxi config set cloud loadout_repo <owner>/<name>, which turns the check on | none |
| trigger setup checks, environment empty | `moxi config set cloud environment env_<id>` | The trigger environment check is off, because no environment id is set | Set the environment's id with moxi config set cloud environment env_<id>, which turns the check on | none |
| trigger setup checks, environment is a name | same | The trigger environment check is off, because the environment is not an id | same | none |
| trigger setup checks, both | the two joined with `; ` | Both trigger setup checks are off, because their settings are not set as they need | the two words joined with `. ` | none |
| trigger ledger, row not registered | `moxi install cloud, to install it again` | Cloud's after-tool row is not registered with turns, so the trigger ledger gets nothing | Install cloud again, which registers the row | `moxi install cloud` |
| trigger ledger, newest line unread | `run RemoteTrigger list again; if … moxi install turns` | The trigger ledger could not read the newest trigger result, so it may be out of date | Run RemoteTrigger list again in a session, and if its input and result still do not reach the row, install turns again with moxi install turns | none (RemoteTrigger list is a tool call, not a command) |
| trigger ledger drops, one | `remove the triggers you no longer need, so a list page fits in 4 MiB` | A trigger list result was too large for turns, so the ledger lacks its triggers | Remove the triggers you no longer need, so a list page fits in 4 MiB | none |
| trigger ledger drops, several | same | Some trigger list results were too large for turns, so the ledger lacks their triggers | same | none |
| notes watcher, not running | none | The notes watcher is not running, so notes written here stay in this session | Start the notes watcher | `moxi cloud watch` (it runs in a cloud session, the only place this row shows) |
| notes watcher, off for a missing module | none | The notes watcher is off, so notes written here stay in this session | Install the module the detail names, then start the notes watcher again with moxi cloud watch | none |
| notes watcher, running, something warns | none | Something keeps notes written in this session from being saved | Mend what each warning in the detail names, and the watcher saves those notes on a later pass | none |

The longest fixed sentences are 92 characters: the private-terminal one and the no-remote one. Every sentence starts with a capital, has no full stop, and holds no command, semicolon, or backtick.

**Remedies with nothing true to add.** A clone that is gone with notes it never pushed is one of the notes watcher's warnings. For it, "mend what each warning names" has nothing to mend, and those notes are lost. The detail says so. I found no truer remedy, and the row's single sentence fits every warning the running watcher gives. Each of the other rows that had no remedy now has words that can be followed. The notes export's own problem says to mend the export the detail names, and points at notes' own rows (`moxi doctor notes`).

### Coverage

Every changed branch has a test that asserts its `problem`, its whole `fix_words`, and its command (`parts()` and `ready_made()` in test_doctor.py), with these exceptions. Each one uses a sentence or a helper that another branch's test asserts.

- `doctor.py:165`: loadout's `source` raises `ConfigError`, so its `fix` goes on ready-made. The `LookupError` half of the branch is asserted.
- `doctor.py:380-382`: cloud's repos setting cannot be read in the memory export row. `_unread`, which builds it, is asserted from five other rows and on its own.
- `doctor.py:390`: memory's settings raise `ConfigError`. The `LookupError` half is asserted.
- `doctor.py:244`: a refused last push with `last.fix` and no next step. The ready-made path is asserted with a next step for a refusal, and with `last.fix` for a failure.
- The setup checks with both faults at once, where the environment is a name rather than empty. Both-at-once is asserted with the environment empty, and the name form is asserted on its own.
- The notes row with a token alone beside an export fault, so without the modules fault. The join is asserted for all three faults and for the modules and token pair.

The folder in the `git -C <folder> remote add …` command is tested against a real clone whose name has a space, and on Linux and macOS one whose name has a backslash. The line a POSIX shell runs is parsed back to the same words and run. It adds the remote, and the row then reads ok. A stubbed work tree checks the POSIX and PowerShell lines written out for `C:\Users\you\load out` and `/home/you/load\out`. The notes watcher's sentences are held to the real `watch.report()` in test_watch.py: a watcher that is not running, one off because secrets is missing, and a running one whose last pass is over a minute old.

### Tests and checks

Linux, in this sandbox, from the checkout's root as user `checker`, one pytest at a time, `-n 2`, no `--basetemp`.

- **Base, before any edit.** The whole cloud suite: 2 failed, 1988 passed, 71 skipped in 262.7 s. The two failures were `test_notes.py::test_a_staging_run_holds_its_dir_and_cleanup_leaves_it` (`AttributeError: 'types.SimpleNamespace' object has no attribute 'code'`) and `test_script.py::test_odd_values_and_names_arrive_byte_for_byte[--]` (`moxi config set` usage text on the setup script's stderr). Neither touches a doctor row.
- **Committed tree.** The whole cloud suite: 2 failed, 2017 passed, 71 skipped in 265.1 s. The two failures are the same ones, red at the base too.
- **The four changed or contract test files** (test_contract, test_doctor, test_git_calls, test_watch): 313 passed, 1 skipped in 103.0 s.
- **Timing tests, five runs each under `-n 2`, all passed.** These are the tests I changed that wait on time or a process: `test_terminal_start_bounds_claude_auth_status`, `test_terminal_start_when_claude_auth_status_cannot_run`, `test_the_row_warns_while_no_watcher_runs` and `test_the_row_warns_of_a_last_pass_a_minute_ago[True/False]`.
- **Browser tests.** cloud has none, so `-m browser` has nothing to run.
- **Checks.** `uv run --locked moxi-dev check --only names packages/cloud` passed after two test names that said "folder" were renamed. `ruff check packages/cloud` passed. `uv run --locked moxi-dev check --only lint packages/cloud` gave `packages: cloud | sync pass | lint pass | exit 0`. `moxi-dev check --static` passed, `exit 0`, in 185.5 s: tags, refs, names, ruff, release, pronouns, machine, times, reads and starts all passed. It ran on the uncommitted tree, against a local `main` set to the base (`packages: none`, as in B25's report).

The cloud check was not run. The lead queues `moxi rounds check moxi/doctor-words B18 --wait`, then the finish.

### Changed test files, for Windows and macOS

- `packages/cloud/tests/test_doctor.py`
- `packages/cloud/tests/test_git_calls.py`
- `packages/cloud/tests/test_watch.py`

Run from the repository root in the isolated checkout. On Windows, `$timebound` is Git for Windows' `usr/bin/timeout.exe`.

```powershell
$env:PYTHON_KEYRING_BACKEND = 'keyring.backends.null.Keyring'
Remove-Item Env:MOXI_USAGE_STATE_HOME -ErrorAction SilentlyContinue
Remove-Item Env:CLAUDE_CONFIG_DIR -ErrorAction SilentlyContinue
& $timebound -s INT -k 30 600 uv run --locked python -m pytest -q -n 2 -p no:cacheprovider packages/cloud/tests/test_doctor.py packages/cloud/tests/test_git_calls.py packages/cloud/tests/test_watch.py packages/cloud/tests/test_contract.py
```

```sh
env -u MOXI_USAGE_STATE_HOME -u CLAUDE_CONFIG_DIR PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring timeout -s INT -k 30 600 uv run --locked python -m pytest -q -n 2 -p no:cacheprovider packages/cloud/tests/test_doctor.py packages/cloud/tests/test_git_calls.py packages/cloud/tests/test_watch.py packages/cloud/tests/test_contract.py
```

### What the next slice must know

There is no next slice in this stage. B30, browsers, shares no file with this one.

### Decisions

The design's done line left no choice open. These are the calls I made while applying the sentence rules. None of them changes when a row warns, and none forecloses a later stage.

- **A field on `watch.Said`, minor.** `off_reason` is set on the watcher's off line, and `NOT_RUNNING` names the plain not-running case. The doctor reads the field, not the line's words. That puts a third source file in the stage, `watch.py`, adding three lines and one keyword.
- **Settings errors stay ready-made, minor.** I followed loadout's B25 call: `ConfigError.fix` goes on whole as `fix`, beside the sentence, and the old `moxi config cloud` is no longer attached. `_unread` falls back to words plus `moxi config cloud` only when an error has no fix. A `LookupError` (a module that won't load) gets words and `moxi doctor <module>`.
- **Several faults in one row, minor.** `_joined` follows sessions' decision 5, which the B28 check found sound (its L8). One fault keeps its own sentence and remedy. Several get one sentence that is true of all of them, and the words of each fault joined in order. The row's command is the first fault's command. Every other fault's command is written into its own words, through `pasted_line`, at a `{run}` mark or at the end. The trigger gate's both-faults words therefore read "Install rounds with moxi install rounds, or turn the round check off with …".
- **Rounds split in two, minor.** Before, `moxi install rounds` was the remedy for both a missing rounds and a rounds that won't load at the gate's interface. For the second, that is the wrong step, so it now gets "See why rounds will not load" and `moxi doctor rounds`. Which of the two applies comes from `modules.available("rounds")`, the same test `gate.stage_reader` makes first.
- **Terminal start split by state, minor.** "Not signed in" is said only when `claude auth status` exited non-zero. A timeout or an `OSError` gets a sentence and words that hold either way.
- **install_from at a commit, minor.** Of the two alternatives, emptying `install_from` is named first and is the command (`moxi config unset cloud install_from`). Naming a branch is in the words. Running the command alone leaves sessions on released versions, which is nothing worse. The words also say to print and paste the script again.
- **Removing a guard is said, minor.** The session-guards-off command's words say it leaves cloud sessions without your guards. The round-check-off alternative's words say it removes that guard.
- **No command in these words, minor.** The `remote add` command can fail when origin is already taken. The words name the other way, and the command leaves nothing worse. The notes watcher's off-for-a-module case has no command, because the module's name sits only in the detail's text.

## The cloud session

- **The notes copy.** It is at `/home/user/moxi-notes`, beside the moxi checkout: 736M and 35,327 files. I can't tell how long its clone took, since it was there before my first command. Files I read: `notes/designs/doctor-words/cloud-prompt-b18.md`, `brief-b18-build-1.md`, `base-b18-1.md`, `note-b18.md`, `design.md` (sections 1 to 9 and the B18 stage block), `facts.md` (the cloud lines, by grep), `b25-build.md` (most of it), `lead-notes.md` (the B17/B18 split and the B25 lead read, by grep), `verify-b12-dw-b12-vb1.md`, `verify-b13-dw-b13-vb1.md` and `verify-b28-dw-b28-vb1.md` (their findings). Files I was sent to that were not there: none. The module-shaping skill and the commit skill are skills, not files, and neither is here: see below.
- **What this session could not do that a builder on the lead's computer does:**
  - The rounds commands: claim, next, check, merge-target, finish and switch. There is no round store, and no switch was needed.
  - The test machines: no Windows run on mini-2 and no macOS run on mac-1. Both are owed, with the commands above.
  - The commit step: `moxi repo rules` and its Commit-Check trailer. I committed plainly, under the sandbox's identity, with `[skip ci]` as the last line.
  - Skills: module-shaping and the commit skill. I read CONTRIBUTING.md in their place. The one new public name is `SHORT_SUMMARY`. `watch.Said.off_reason` and `watch.NOT_RUNNING` are internal to the package. A bool parameter of my own is passed by keyword, and the test names avoid "folder".
- **What I had to install or work around:**
  - About 1 min: uv's `native-tls` in `/etc/uv/uv.toml`, the `checker` user, `uv` and the CA bundle copied into place, and tini from apt.
  - No Playwright symlink was made. cloud has no browser tests, so none was needed.
  - A `uv run` with a different HOME reinstalled the workspace's 29 editable packages each time. I kept such runs out of the way of the test runs, apart from one help call while the whole suite ran, and that suite's result matched the base.
  - `--static` cannot take `--base`, so I set a local `main` to the base commit. It was not pushed.
- **Times (UTC).** First command at 15:14:37. The slice was pushed at about 15:41; this report's push, at 15:43, is the last. Test and check runs took about 19 minutes of the wall time: two whole suites of about 4.5 minutes each, the changed files, the repeats, and the static, lint and names checks.
- **Tokens.** Taken at 15:42:15 UTC from `/root/.claude/projects/-home-user/2dcd8f8a-def3-56e7-887d-a461dde713ab.jsonl`, once per message id: input_tokens 130, cache_read_input_tokens 10,214,523, cache_creation_input_tokens 178,673, output_tokens 62,902, over 69 requests.

## Hand-in

state: done
left: none
owed: Windows run of the changed cloud test files, `& $timebound -s INT -k 30 600 uv run --locked python -m pytest -q -n 2 -p no:cacheprovider packages/cloud/tests/test_doctor.py packages/cloud/tests/test_git_calls.py packages/cloud/tests/test_watch.py packages/cloud/tests/test_contract.py`
owed: macOS run of the same files, `env -u MOXI_USAGE_STATE_HOME -u CLAUDE_CONFIG_DIR PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring timeout -s INT -k 30 600 uv run --locked python -m pytest -q -n 2 -p no:cacheprovider packages/cloud/tests/test_doctor.py packages/cloud/tests/test_git_calls.py packages/cloud/tests/test_watch.py packages/cloud/tests/test_contract.py`
owed: the lead's cloud check, `moxi rounds check moxi/doctor-words B18 --wait`, then the finish

The slice is `fb18b54a`. The Linux cloud suite passed apart from two tests that are red at the base as well. Static, lint and names passed. This session runs neither the cloud check nor the finish. No Firefox, WebKit or render set is owed, because cloud has no browser or render test and no page file changed.
