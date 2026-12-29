# B16 slots doctor rows

## Slice

Commit `2c520295c742dd8bb7a8af82825335e0f093337e` on `claude/cloud-build-dw-b16`, from base `236aa494cafedd43f5c8199bbb1876299e8bec41`. No slice was on the branch before it. Main was not merged in: the cloud session has no `moxi rounds merge-target`.

Every failing or warning row slots shows the doctor, on tmux (Linux, macOS, WSL2) and on WezTerm (native Windows), and the server's health row on each, now starts with one plain sentence, and its remedy is words, with a command only where one command runs on its own and leaves nothing worse. Each command is a list from the start and goes through the core's `pasted_line`. A remedy that removes a slot, stops the server or shuts WSL down says that it ends what runs there, and has no command. The settings layer's own `ConfigError.fix` stays a ready-made `fix` beside its sentence. `detail`, name, state and order of every row are as before; no row's warn or fail moved.

Slots writes no doctor record (`git grep` finds no `record(` in the package), and there is no other doctor row in it: `registry.Row` and `BackendRow` are the registry's, and were left alone.

`SHORT_SUMMARY` is `numbered terminals to launch sessions into` (41 characters), from facts.md. `ANNOUNCES` is 6, and the server daemon has `title`, `purpose` and `needed_by`; none names tmux or WezTerm, since the unit shows on every system. A test holds that the digest is the same with and without the words, and that it is the base declaration's digest (`5b4de670...12a73`, computed from the base `module.py`). The waiting list `tests/rows-pending.txt` is gone, so contract check 10 reads all three files.

To tell a tmux or WezTerm that did not run from one that is too old, each backend's `Version` gains `ran` (default True; False on a timeout, an `OSError` or a non-zero exit). That is why `tmux.py` is in the diff: the old row said "`<path>` is `<path>` could not be run; slots needs tmux 3.2 or newer", whose remedy (install a newer tmux) fits only the too-old state.

No page file changed, so this stage adds no render test. No switch, migration or deploy step.

### Row ledger

`none` means the field is absent. `<...>` is filled from the row's subject at run time. `INSTALL` stands for the command `moxi install slots`. "tmux words" are: `Install slots again, which runs its setup and records where tmux is. If tmux is missing, install it first with <install hint>` (the hint is setup's `INSTALL` for the system: brew/port on macOS, the package manager on Linux and WSL2). "WezTerm words" are: `Install slots again, which runs its setup and records where WezTerm is. If WezTerm is missing, install it first, for example with winget install wez.wezterm`. "Newer WezTerm words" are: `Install WezTerm <floor> or newer, for example with winget install wez.wezterm, then install slots again with moxi install slots, so its setup records it`.

**doctor.py: rows on every system** (system, memory cap, max_slots, mismatches, registry, holds; server mode's no-supervisor form)

| Row or case | Old remedy | Problem | Words | Command |
| --- | --- | --- | --- | --- |
| memory cap, limit could not be checked | none | Slots could not check the memory limit of the sessions in them | none | none |
| max_slots outside 1 to 999 | `moxi config set slots max_slots <used>` | The most slots there can be is set outside 1 to 999, so slots uses the nearest end | Set it to `<used>`, the number slots uses now | `moxi config set slots max_slots <used>` |
| server mode, no supervisor (not WSL2) | none | No supervisor runs the slots server here, so nothing restarts it if it stops | none | none |
| mismatches folder unreadable | none | Slots cannot read the folder where it keeps screens it misread | none | none |
| registry unreadable | none | Slots cannot read its record of the slots | none | none |
| registry, server could not be read | none | Slots could not read its server, so it cannot compare the slots with its record | none | none |
| registry drift, no session | `moxi slots create N, or moxi slots remove N` | Slot `<n>` is in the record, but its terminal is gone | Make slot `<n>` again, or take it out of the record with moxi slots remove `<n>` | `moxi slots create <n>` |
| registry drift, no row | `moxi slots remove N (it kills the session)` | Slot `<n>`'s terminal runs, but it is not in the record | Remove it with moxi slots remove `<n>` if nothing in it is needed: that ends whatever runs in it | none |
| registry drift, two run windows (tmux) | none | Slot `<n>` has more than one window for its runs | none | none |
| holds, one ran out | the next change drops it, or `` `moxi slots release N --holder H` `` | A hold on a slot has run out, so the slot is no longer held | Nothing needs doing: the next change to the slots drops it. To drop it now, release it | `moxi slots release <n> --holder <holder>` |
| holds, several ran out | same | Holds on some slots have run out, so those slots are no longer held | Nothing needs doing: the next change to the slots drops them. To drop them now, release each, starting with slot `<n>`'s | the first hold's release |

**doctor.py and health.py: tmux only** (Linux, macOS, WSL2)

| Row or case | Old remedy | Problem | Words | Command |
| --- | --- | --- | --- | --- |
| tmux, settings unreadable | none | Slots' settings cannot be read | none; `ConfigError.fix` stays `fix` | none |
| tmux, path not recorded | install tmux if missing (hint), then `moxi install slots` | Slots has no record of where tmux is | tmux words | INSTALL |
| tmux, recorded file gone or not runnable | same | The tmux that slots recorded can no longer be run | tmux words | INSTALL |
| tmux did not run for `-V` (`ran` False) | install a newer tmux (hint), then `moxi install slots` | The tmux that slots recorded did not answer when asked its version | tmux words | INSTALL |
| tmux too old or version unreadable | same | Slots needs tmux 3.2 or newer, and the tmux it recorded is not | Install a newer tmux with `<hint>`, then install slots again with moxi install slots, so its setup records it | none (the first step is the install) |
| server mode, WSL2 without systemd | put `[boot]` and `systemd=true` in /etc/wsl.conf, `wsl --shutdown`, then `moxi install slots` | Without systemd, the slots server stops with WSL and ends every session in every slot | Turn systemd on: put [boot] and systemd=true in /etc/wsl.conf, then run wsl --shutdown from Windows, which stops WSL and ends every session in every slot, then install slots again with moxi install slots | none |
| linger, loginctl not on PATH | none | Slots cannot tell whether its server keeps running after you log out | none | none |
| linger, loginctl failed or timed out | none | the same | Ask loginctl yourself whether linger is on | `loginctl show-user <user> --property=Linger` |
| linger, no Linger value | none | the same | the same | the same |
| linger off | `loginctl enable-linger <user>` | Linger is off, so the slots server and every session in it stop when you last log out | Turn linger on for your account | `loginctl enable-linger <user>` |
| options could not be read | none | Slots could not read the tmux options it sets on its server | none | none |
| options, one changed | remove it from your tmux config, or `tmux -S <socket> set-option` by hand | A tmux option slots sets has been changed, so a slot may end early or a pane escape its memory cap | Set it back by hand with tmux -S `<socket>` set-option and the value the detail names, and take out what changes it in your tmux config. A restart of the slots server also sets it back, but it ends every session in every slot | none |
| options, several changed | same | Tmux options slots sets have been changed, so a slot may end early or a pane escape its memory cap | the same, with "them" | none |
| socket, mode open | `chmod 700 <dirs>` | The folder that holds the slots server's socket is open to other accounts (folders: are) | Make it private to you (them) | `chmod 700 <dirs>` |
| socket, owned by another account | the same chmod | The folder that holds the slots server's socket belongs to another account | Have the account that owns `<dir>` or an administrator remove it, and slots makes it again, private to you, when it next needs it | none (chmod can't help) |
| socket, unreadable | the same chmod | Slots cannot read the folder that holds the slots server's socket | Find out why `<dir>` cannot be read: slots cannot tell who else may reach it | none |
| socket, faults of two kinds | the same chmod | Slots cannot be sure that the folders that hold the slots server's socket are private to you | each kind's words, joined; the open-mode part ends `with chmod 700 <dirs>` | none |
| launch files, not private | `chmod 700 <launch dir>` | The folder that holds each launch's environment is open to other accounts (and the owner and unreadable forms above) | as for socket | as for socket |
| launch files, stale ones removed | none | A launch that did not finish left its environment behind, and the doctor removed it. Several: Launches that did not finish left their environments behind, and the doctor removed them | none | none |
| trampoline missing | `reinstall: moxi install slots` | The program slots starts each launch with is not installed | Install slots again, which puts its programs back | INSTALL |
| hooks log unreadable | none | Slots cannot read its log of the run ends it failed to record | none | none |
| hooks, failed run-end writes | each run it missed reads crashed after the next server start; `<log>` has every one | Slots could not record how a run ended, so it reads as crashed after the next server start. Several: ...how some runs ended, so they read as crashed... | See each run it missed, and why, in `<log>` | none |
| health, tmux cannot be run | `moxi install slots` | Slots could not run tmux to ask after its server | tmux words | INSTALL |
| health, no answer | none | The slots server does not answer | none | none |
| health, no pid to compare | none | A tmux server answers for slots, but slots cannot tell whether it is its own | none | none |
| health, another pid | none | Another tmux server holds the slots server's socket | none | none |

**wezterm.py: native Windows only**

| Row or case | Old remedy | Problem | Words | Command |
| --- | --- | --- | --- | --- |
| system, build below ConPTY | upgrade to Windows 10 build 17763 or newer | This Windows is too old for slots, which needs Windows 10 build `<min>` or newer | Upgrade to Windows 10 build `<min>` or newer | none |
| health, socket path too long | none | The path of the slots server's socket is too long for this system | Set a shorter MOXI_HOME or MOXI_SLOTS_RUNTIME_DIR | none |
| health, WezTerm not recorded | `moxi install slots` | Slots has no record of where WezTerm is | WezTerm words | INSTALL |
| health, mux server not recorded | `moxi install slots` | Slots has no record of where WezTerm's mux server is | WezTerm words | INSTALL |
| health, no answer | none | The slots server does not answer | none | none |
| health, mux not alive | none | The slots server runs, but the WezTerm mux server it holds has stopped | none | none |
| health, no pid to compare | none | A slots server answers, but slots cannot tell whether it is the one it expects | none | none |
| health, another pid | none | The slots server that answers is not the one slots expects | none | none |
| wezterm, settings unreadable | none | Slots' settings cannot be read | none; `ConfigError.fix` stays `fix` | none |
| wezterm, not recorded | `moxi install slots` | Slots has no record of where WezTerm is | WezTerm words | INSTALL |
| wezterm, not runnable | `moxi install slots` | The WezTerm that slots recorded can no longer be run | WezTerm words | INSTALL |
| wezterm did not run for `--version` | `moxi install slots` | The WezTerm that slots recorded did not answer when asked its version | WezTerm words | INSTALL |
| wezterm too old | `moxi install slots` | Slots needs WezTerm `<floor>` or newer, and the WezTerm it recorded is not | Newer WezTerm words | none |
| wezterm, feature probe timed out | none ("try again" in the detail) | WezTerm did not answer in time, so slots could not check what it can do | Check slots again | `moxi doctor slots` |
| wezterm, feature probe could not run | `moxi install slots` | Slots could not ask the recorded WezTerm what it can do | WezTerm words | INSTALL |
| wezterm, features missing | `moxi install slots` | The recorded WezTerm lacks commands or options slots needs | Newer WezTerm words | none |
| mux server not recorded | `moxi install slots` | Slots has no record of where WezTerm's mux server is | WezTerm words | INSTALL |
| server mode, unit state unread | none | Slots could not read the state of its server's unit | none | none |
| server mode, unit missing (not editable) | `moxi install slots` | The slots server has no unit, so its supervisor does not run it | Install slots again, which writes the server's unit | INSTALL |
| server mode, unit not active | none | The slots server is not running under its supervisor | none | none |
| socket, path too long | set a shorter MOXI_HOME or MOXI_SLOTS_RUNTIME_DIR | The path of the slots server's socket is too long for this system | Set a shorter MOXI_HOME or MOXI_SLOTS_RUNTIME_DIR | none |
| socket, runtime folder not private | stop the server, remove `<runtime>`, start it again | The folder that holds the slots server's socket is not private to you | Stop the slots server, which ends every session in every slot, remove `<runtime>`, and start the server again: it makes the folder private | none (stops the server) |
| ipc, run workers silent | the next launch or respawn in that slot makes a fresh run worker tab | A slot's run worker does not answer. Several: The run workers of some slots do not answer | Nothing needs doing now: the next launch or respawn in that slot (each of those slots) makes a fresh run worker tab | none |
| configs missing | `moxi install slots` | A WezTerm config that slots writes is missing. Both: The WezTerm configs that slots writes are missing | Install slots again, which runs its setup and writes it (them) | INSTALL |
| shell, settings unreadable | `WINDOWS_SHELL_FIX` | Slots' settings cannot be read, so no slot's home tab can start | none; `ConfigError.fix` stays `fix` | none |
| shell, windows_shell not found or not executable | `WINDOWS_SHELL_FIX` (set PATH, or unset) | The shell set for slots' home tabs cannot be started, so no home tab starts | Unset windows_shell, so slots uses COMSPEC, then cmd.exe, or set it to the full path of a program with moxi config set slots windows_shell PATH | `moxi config unset slots windows_shell` |
| shell, children unreadable | none | Slots cannot see what the home shell runs, so every home tab reads busy | Set windows_shell to the full path of cmd.exe, PowerShell or another shell slots can read, with moxi config set slots windows_shell PATH. Until then a slot is only removed with --force, which ends whatever runs in it | none (needs a path filled in) |
| run worker missing | `reinstall: moxi install slots` | The program that runs each launch in a slot is not installed | Install slots again, which puts its programs back | INSTALL |
| run worker, stale | the next respawn makes a fresh run worker tab | A slot's run worker has stopped. Several: The run workers of some slots have stopped | Nothing needs doing now: the next respawn in that slot (each of those slots) makes a fresh run worker tab | none |
| jobs, held | running `moxi slots jobs` cleans up held job records and tabs | A job's worker has stopped, but its record and tab are kept. Several: Some jobs' workers have stopped, but their records and tabs are kept | List the jobs, which clears the kept records and their tabs | `moxi slots jobs` |
| home tabs, gone | recreate with `moxi slots remove N --force` then `moxi slots create N` | A slot's home tab is gone. Several: The home tabs of some slots are gone | Make slot `<n>` again with moxi slots remove `<n>` --force, then moxi slots create `<n>`. Several: Make each slot whose home tab is gone again, as for slot `<n>` with .... Then: Removing a slot ends whatever runs in it | none |
| home tabs, home shell not found | if exited, remove --force then create; if WEZTERM_PANE changed, set it back | Slots cannot find a slot's home shell. Several: Slots cannot find the home shells of some slots | per slot: If slot `<n>`'s home shell has exited, make the slot again with moxi slots remove `<n>` --force, then moxi slots create `<n>`, which ends whatever runs in it. If WEZTERM_PANE was changed in that shell, set it back to `<pane>` | none |
| home tabs, read failed | none | Slots could not read what a slot's home shell runs. Several: ...the home shells of some slots run | none | none |
| home tabs, shell has children | none | A slot's home shell runs programs of its own, so the slot reads busy. Several: The home shells of some slots run programs of their own, so they read busy | none | none |
| home tabs, faults of two or more kinds | the joined fixes | The home tabs of some slots are gone or cannot be read as idle | each kind's words, joined | none |
| run ends, log unreadable | none | Slots cannot read its log of failed run ends and home moves | none | none |
| run ends, writes | inspect `<log>` for every failure | Slots could not record how a run ended. Several: Slots could not record how some runs ended | See each failure, and why, in `<log>` | none |
| run ends, home moves | same | Slots could not bring a window back to its slot's home tab after a run. Several: Slots could not bring windows back to their slots' home tabs after runs | same | none |
| run ends, both | same | Slots could not record how some runs ended, nor bring windows back to their home tabs | same | none |

The longest fixed sentence is 98 characters (the two options sentences).

### Coverage

Every changed row is reached by a test that asserts its `problem`, its whole `fix_words` and its command line (compared with `moxi.terminal.pasted_line` of the list, so the same test holds on PowerShell). These branches have no assertion of their own text:

- `wezterm.py`, the run worker row (section 9): several stale workers, `The run workers of some slots have stopped` and its "each of those slots" words. One is asserted.
- `wezterm.py`, the jobs row (section 10): several held records, `Some jobs' workers have stopped, but their records and tabs are kept`. One is asserted.
- `doctor.py`, `linger_row`: `subprocess.TimeoutExpired` from loginctl. It is the same `except` as the `OSError` that is asserted.
- `doctor.py`, `memory_cap_row`: a `ConfigError`, `OSError` or `ValueError`. They take the same sentence as the `PaneCapError` that is asserted.
- `doctor.py`, `socket_row` reaching the owner and unreadable forms through a real `os.stat`: a test can't own a folder by another uid. `_open_row` is asserted directly for each kind, for two folders, and for mixed kinds; `socket_row` and `launch_files_row` are asserted for the open mode, and the socket command for a path with a space and one with a backslash.
- `wezterm.py`, the home tabs row reached through the whole doctor with two kinds at once: `_home_tabs_problem` and `_home_tabs_words` are asserted for each kind, several, and mixed kinds; the row itself for one of each kind.

`test_live_slots.py` was not changed: no changed row reaches it.

### Decisions

The design's done line left no choice open. These are calls made while applying sections 2 and 3. None changes when a row warns or fails, and none forecloses a later stage.

- **`Version.ran`, minor.** The tmux and WezTerm version rows had one sentence for a program that did not run and one that is too old, and the remedy "install a newer one" fits only the second. Each backend's `Version` gains `ran`, default True, so every other caller is unchanged. It puts `tmux.py` in the diff (one file past the note's list).
- **No command where the first step is an install, minor.** "Install a newer tmux/WezTerm, then install slots again" has no command: the first step is the package manager's, which this row can't write as one list for every system. Where `moxi install slots` itself is the fix (path not recorded, program gone, did not answer, configs or programs missing, unit missing), it is the command and the words say to install tmux or WezTerm first if it is missing. Running it alone leaves nothing worse: setup says what is missing and writes nothing.
- **Nothing that ends a session is a command, minor.** The no-row drift (`moxi slots remove N`), the home tab ways out (`remove --force` then `create`), the Windows socket folder (stop the server) and WSL's `wsl --shutdown` are words only, and each says it ends what runs there. The old no-row fix had `moxi slots remove N` as a copyable command.
- **Options words, minor.** The old remedy put "remove the setting from your tmux config" first. `server.conf` sets these options after the user's config, so a changed live value is set back by hand first; the words then name the config, and say that a server restart also sets them back but ends every session. No command: the value of `default-command` is slots' own shell command, and the words already name the value the detail gives.
- **Socket and launch folder faults, minor.** `_private` now says which fault it found (`Open`): open mode, another owner, unreadable. Only the open mode gets `chmod 700` as the command; `chmod` can't help a folder another account owns. Two kinds at once get one sentence that holds for both and each kind's words.
- **Rows with no remedy, minor.** Rows whose old remedy was none and that have no step a person can take (the server does not answer, a pid that differs, the memory limit unreadable, a log or folder unreadable, two run windows) get a sentence and no words. Adding remedies there would be new advice the design didn't ask for.
- **`ConfigError.fix` stays ready-made, minor.** The settings rows (tmux, wezterm, Windows shell) hand on the settings layer's own fix as `fix`, beside the sentence, as loadout does. The Windows shell row now reads the setting itself first, so a settings error is told from a shell that is not found.
- **Holds, minor.** The command is the release of the first hold that ran out, with its holder as the person's own word (quoted whole by `pasted_line`; tested with a space, an apostrophe and a `$`). The words say nothing needs doing, since the next registry change drops it.
- **Feature probe timeout, minor.** The command is `moxi doctor slots`, which checks again; the old detail said "try again".
- **The daemon's words, minor.** `purpose` and `needed_by` name neither tmux nor WezTerm, since the services page shows them on every system. `needed_by` says the slots stay empty until it runs again, which is true whether a supervisor runs it or it starts on first use.

Found and left alone (not this stage's): on Windows, with slots' settings unreadable, `registry_rows` raises the `ConfigError` that `reconcile` meets reading `windows_shell`, since it catches only `TryAgain` and `TmuxError`; the rows after the shell row are then not made. It was so at the base. The new shell settings test takes the shell row as the generator gives it for that reason.

### Other packages' tests

`git grep` over every package's tests for slots' server unit by its present name (`slots/server`, `"slots", "server"`, `the multiplexer server that holds the slots`, `slots server`): services' `test_browser_page.py`, `test_browser_phone.py`, `test_browser_slots_names.py`, `test_cli_slots.py`, `test_page.py`, `test_page_slots.py` and core's `test_memgate.py` name it by id (`slots/server`) and build their own fake slots announcement (`services/tests/fake_slots.py`, `site.module`), so none reads the real title. No test elsewhere follows the new title, and none was changed. The tests that import `moxi_slots` itself were run: launcher's `test_doctor.py` (slots' memory cap row, unchanged), `test_quiet.py`, `test_slot.py`, `test_tick.py`, `test_browser_slot.py` in Chromium, and moxi-dev's `test_install_questions.py`.

### Test runs

Linux (this cloud sandbox, 4 cores), from the repository root as `uv run --locked python -m pytest <paths>`, as a non-root user, the package's own fence in place, no `--basetemp`, one pytest at a time, `-n 2`.

- Slots, whole default suite, at the base: 902 passed (three runs).
- Slots, whole default suite, on the committed tree: 929 passed in one run; in four others 928 passed and `test_live_launch.py::test_a_missing_cwd_or_unknown_program_fails_and_never_starts` failed with `dead_status` None where 127 was expected (a live tmux pane whose death was not yet read). **It is red at the base as well**: with `test_live_launch.py` and `test_doctor.py` together under `-n 2`, the base failed it 3 times in 8 and the tip once in 5; `test_live_launch.py` alone passed 8 times in 8. It is a timing race under load in a file this stage doesn't touch, not mended here.
- `test_doctor.py`, `test_wezterm.py` and `test_contract.py` together: 120 passed (`test_contract.py` reads all three files now that the waiting list is gone).
- The tests that run a process (`-k 'tmux_row or linger or options or socket or launch_files or hooks'` of `test_doctor.py`, which start the fake `tmux -V` and `loginctl` scripts): five times under `-n 2`, 15 passed each time.
- Slots has no browser, slow or build tests (`-o addopts= -m 'slow and not browser and not live and not build'` collects none). Its two `live`-marked files are not run: `test_claude_live.py` starts Claude Code, a harness, which this place never starts; `test_live_pane_cap.py` needs a systemd user manager with memory delegation.
- Other packages' tests that import slots: launcher's `test_doctor.py`, `test_quiet.py`, `test_slot.py`, `test_tick.py`: 602 passed, 1 skipped; moxi-dev's `test_install_questions.py`: 14 passed; launcher's `test_browser_slot.py -m browser` in Chromium: 4 passed.
- `moxi-dev check --only names packages/slots`: pass, after renaming one local and two tests that used "folder". `ruff check packages/slots`: pass.
- `moxi-dev check --static` from the repository root: exit 0 (names, ruff, release, pronouns, machine, times, reads, starts, tags, refs pass), 180.4 s, after marking two Windows-only `winget` lines `noqa: MX6 -- Windows` (one in `wezterm.py`'s words, one in `test_wezterm.py`). Its note on slots' operating-system classifier is a note, not a failure.
- `moxi-dev check --only lint`: slots passes (import contracts and deptry, inside and outside tests). The run exits 1 on moxi-dev alone: deptry finds `_wmi` imported in `packages/moxi-dev/tests/test_kit.py:960` and not declared. That file is untouched here, so it is the same at the base; I did not run lint at the base to show it.
- The cloud check (`moxi rounds check moxi/doctor-words B16 --wait`) was not run: it is the lead's or the queue's.

### Native test files

- `packages/slots/tests/test_doctor.py`
- `packages/slots/tests/test_wezterm.py`
- `packages/slots/tests/test_contract.py` (unchanged; it reads the three files now)

Most of `test_wezterm.py`'s new tests are written for Windows paths and run on every system with the Windows backend faked; on Windows itself the command lines are compared with `pasted_line`'s PowerShell form. The POSIX-only tests skip on Windows.

### Native commands still owed

Run from `packages/slots` in the isolated checkout. On Windows, `$timebound` is Git for Windows' `usr/bin/timeout.exe`.

```powershell
$env:PYTHON_KEYRING_BACKEND = 'keyring.backends.null.Keyring'
Remove-Item Env:MOXI_USAGE_STATE_HOME -ErrorAction SilentlyContinue
Remove-Item Env:CLAUDE_CONFIG_DIR -ErrorAction SilentlyContinue
& $timebound -s INT -k 30 300 uv run --locked pytest -q -n 2 -p no:cacheprovider tests/test_doctor.py tests/test_wezterm.py tests/test_contract.py
```

```sh
env -u MOXI_USAGE_STATE_HOME -u CLAUDE_CONFIG_DIR PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring timeout -s INT -k 30 300 uv run --locked pytest -q -n 2 -p no:cacheprovider tests/test_doctor.py tests/test_wezterm.py tests/test_contract.py
```

### Deploy

No switch, migration, or manual deployment step.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the checkout; 735M on disk (`du -sh`, its `.git` included), 35,313 files (35,280 outside `.git`). Its clone was in place before my first command, so I can't tell how long it took; its last commit is dated 2026-12-29 08:57:40 -0600. Read: `notes/designs/doctor-words/cloud-prompt-b16.md`, `brief-b16-build-1.md`, `base-b16-1.md`, `note-b16.md`, `slices-b16.txt`, `design.md` (sections 1 to 9 and its B16 stage, R6 and E7 records), `b25-build.md` (its first 150 lines: the ledger, coverage, decisions and hand-in), `verify-b12-dw-b12-vb1.md`, `verify-b13-dw-b13-vb1.md` and the head of `verify-b28-dw-b28-vb1.md`, the lines of `facts.md` and `lead-notes.md` that name slots, B16 or B25 (by grep), and section 7 of `notes/designs/ui-services-facts/design.md`. Files I was sent to that were not there: the commit skill and the module-shaping skill (no skills are in the copy; I read CONTRIBUTING.md instead, and went without them as said below). Every other file named was there.
- **What this session could not do that a builder on the lead's computer does:**
  - The rounds commands (`claim`, `next`, `check`, `merge-target`, `finish`, `switch`): no round store here. No switch was needed; main was not merged in.
  - The test machines: no mini-2 (Windows) or mac-1 (macOS) runs, and no `moxi remote run`; both are owed above.
  - The commit step: no `moxi repo rules` and no Commit-Check trailer; the commit has a plain message ending `[skip ci]`, under this place's git identity.
  - Skills: no commit skill and no module-shaping skill. Without module-shaping I kept the public surface to what the stage needs: `Version.ran` with a default, `doctor.INSTALL_AGAIN`, `doctor.tmux_setup_words`, `doctor.Open`, and the words constants in `wezterm.py`, each in its own package and in `__all__` where the module has one.
  - Firefox, WebKit, a render set and a look at a render test's picture: none applies to this stage, which changes no page.
- **Installed or worked around, with the time each cost:** `native-tls = true` in `/etc/uv/uv.toml`, the `checker` user, `uv` and the CA bundle copied, the checkout given to `checker` and marked safe for git, and `tini` from apt: about 1 minute together. Playwright asked for Chromium revision 1248 and the preinstalled one is 1243: symlinked under `/home/checker/.cache/ms-playwright`, about 1 minute. `moxi-dev check --static` and `--only lint` run past the 10-minute foreground bound risk, so they ran detached with `setsid nohup` and logs under `/home/checker`; nothing was still running at the end. Files edited as root were given back to `checker` before each run.
- **Times (UTC):** first command 15:08:39; the slice was pushed at 15:51:45; the last push is this report's commit, a few minutes after 15:52. Test and check runs took about 25 minutes of the wall time (three static checks of about 3 minutes each, one lint run, about ten whole or partial slots runs of under a minute, the launcher and moxi-dev reader runs, and the repeats).
- **Token count**, from this session's transcript (`/root/.claude/projects/-home-user/<session>.jsonl`), each assistant message counted once by id, taken at 15:51:51: input 265, cache read 28,651,350, cache creation 275,852, output 106,237, over 139 requests.

## Hand-in

state: done
left: none
owed: Windows and macOS runs of slots' test_doctor.py, test_wezterm.py and test_contract.py (commands above); the lead's cloud check `moxi rounds check moxi/doctor-words B16 --wait`, the merge of main and the finish

The slice is `2c520295c742dd8bb7a8af82825335e0f093337e` on `claude/cloud-build-dw-b16`, from base `236aa494cafedd43f5c8199bbb1876299e8bec41`, with this report as the commit after it. Linux slots suite green but for a live-launch timing race that is red at the base too; static check passed; slots' lint passed (moxi-dev's own `_wmi` deptry finding is outside this stage). This session does not run the cloud check or finish: the lead queues them.
