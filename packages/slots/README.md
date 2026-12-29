# moxi-slots

Moxi's slots module keeps numbered persistent terminal workspaces, called slots, on one
multiplexer server of its own. You attach a terminal to a slot once, and sessions come
and go in it while your attachment stays. Other code, Moxi's launcher above all, starts a
command in a free slot whose home pane is ready for an unnamed start, and gets back
whether it started. slots is a module of
[Moxi](https://github.com/CodeManEthan/moxi), a harness for running many AI coding-agent
sessions as one system.

## The contract

- A slot is a numbered workspace, `n` from 1 to 999, with an optional name: tmux session
  `slot-<n>`, or WezTerm workspace `moxi-slot-<n>` on native Windows.
- Its home window or tab (`moxi-home` on Windows, the starting shell window on tmux)
  runs a persistent shell of its own. A launch runs in one run window or tab, and when
  that run ends the slot returns to its home shell instead of leaving you on the dead run
  pane. Windows or tabs you open yourself are yours, and slots ignores them.
- Each slot reads as `free` (no run window or tab), `occupied` (the run process is live),
  `ended` (the run process has exited and its last screen stays), or `missing` (registered,
  but the workspace is gone, as after a reboot or server restart).
- `moxi slots list --json` and `moxi slots show --json` include `home_runs_shell`:
  whether the slot's one home pane is ready for an unnamed start. On tmux, the pane is
  ready when it runs its starting shell or has died. On native Windows, the pane is ready
  only when its live, supported shell has no direct child process. An unnamed start skips
  a free or ended slot whose home pane is not ready; a named start is unchanged.
- Every launch receives its exact environment and working directory, never leaking
  caller terminal variables into the child. On every backend, terminal names are taken
  from the slot's own pane or dropped; on native Windows, caller `WEZTERM_*` and `WT_*`
  variables are stripped as well.
- A **hold** reserves a slot for a holder, a word you choose, for up to a day or until
  the holder releases it. A held slot takes a launch only from its holder, and a start by
  the holder ends the hold. A missing slot can be held too: the hold reserves the number,
  and stays when the slot is made again.
- **How many.** `max_slots` (default 999) is the most slots there may be. A launch that
  finds no slot free, `moxi slots create`, and `moxi slots attach` of a number that isn't
  a slot each refuse (`no-free-slot`) a slot that would pass it, naming the setting. A
  missing slot made again keeps its number, so the cap never stops it. Lowering the cap
  removes no slot: new slots are refused until there are fewer than it allows.
- A **job** is a detached command that outlives its caller. It runs in its own window or
  tab under `moxi-jobs`, and its window or tab is cleaned up when the job ends.
- Crash recovery: a slot reads `crashed` when its last run was going when its server went
  down (no end recorded, or ended within 120 s before the server did, without a trusted
  exit status of 0). `moxi slots list` shows it as `missing, crashed`. slots never acts
  on it; `settle(slot, why)` clears the reading without a run.

## Per-system requirements and limits

All systems require Python 3.12 or later and [uv](https://docs.astral.sh/uv/).

### Linux and WSL2

- Uses tmux 3.2 or later. `moxi install slots` looks `tmux` up on your PATH and records
  its absolute path, which every slots process then uses.
- WSL2 is Linux and uses the tmux backend, independent of native Windows slots.
- A supervisor runs `moxi-slots-server`: the systemd user manager on Linux. Where there
  is no supervisor (WSL2 without systemd, a container), the server starts on first use
  and nothing restarts it; on WSL2 it dies with the WSL VM. `moxi doctor slots` says
  which.
- On systemd, with linger off, the server and every slot stop at your last logout. The
  doctor warns and names `loginctl enable-linger`.
- Crash recovery reads `/proc/sys/kernel/random/boot_id` and `journalctl --list-boots`.

### macOS

- Uses the same tmux 3.2 or later backend, with launchd supervising `moxi-slots-server`.
  If system-wide installation is not available, a user-level Homebrew installation of
  `tmux` can be recorded via the `tmux` setting or PATH at `moxi install slots`.
- Crash recovery reads `sysctl kern.bootsessionuuid`. macOS keeps no journal of an
  earlier boot's end, so only a run with no end recorded reads `crashed` after a reboot.
- Status: live verification against tmux, launchd and the GUI keychain on macOS is still
  pending. Package classifiers remain Linux-only until that verification passes.

### Native Windows

- Native Windows is distinct from WSL2 (Linux) and Git Bash (not a supported shell for
  native-Windows WezTerm slots); run native-Windows commands from PowerShell, Command
  Prompt or WezTerm.
- Requires ConPTY-capable Windows (Windows 10 build 17763 or later) and a recorded stable
  WezTerm release (`wezterm.exe` with its sibling `wezterm-mux-server.exe`), version
  `20240203-110809-5046fc22` or later. `moxi install slots` records the absolute paths of
  both, after checking that the `wezterm cli` subcommands and flags slots uses are there,
  and never downloads an executable; when WezTerm is absent it refuses with concrete
  winget, Scoop and portable zip instructions.
- `moxi-slots-server` wraps one reserved `wezterm-mux-server.exe` listening on a private
  Unix socket under slots' short runtime directory, using generated server and GUI Lua
  configs. Every `wezterm cli` call targets only that reserved socket with
  `--no-auto-start`, never starting or reading your ordinary WezTerm mux or workspaces
  outside slots' own.
- Each slot's home shell comes from `windows_shell` when set, else `COMSPEC`, else
  `cmd.exe`. The process read supports `cmd.exe`, Windows PowerShell (`powershell.exe`)
  and PowerShell 7 (`pwsh.exe`). Git Bash and WSL shells do not expose their programs as
  direct Windows children. Any other home shell reads busy, `moxi doctor slots` warns,
  and `remove` needs `--force`.
- **Idle is read from direct child processes.** slots matches the home pane to its shell
  through `WEZTERM_PANE` and calls it idle only while that shell is alive and has no
  direct child. The tab title is ignored, so a title you changed does not make an idle
  `cmd.exe` read busy, and a program named like the shell still reads busy. A background
  child also reads busy at the prompt. An exited shell, an unreadable process, a changed
  `WEZTERM_PANE`, or any other inconclusive read stays busy; `moxi doctor slots` names
  the read problem. When no process carries the home pane, it can't tell an exited shell
  from a changed `WEZTERM_PANE`, so its fix names both: remove the slot with `--force`
  and create it again, or set `WEZTERM_PANE` back to the pane's id.
- The child read cannot see work performed inside the shell process itself. It also
  cannot see a Windows child after its parent exits, because Windows does not reparent
  that process to the home shell. Either case can read idle while work still runs.
- **Server restart loses live windows.** Stopping or restarting `moxi-slots-server` stops
  the mux server and ends every open slot window. Registered slots then read `missing`,
  and any interrupted run reads `crashed`, until recreated or settled.
- **Batch script argument check (`batch-argv`).** If a launch resolves to a `.cmd` or
  `.bat` program and any argument holds a batch special character (`&`, `|`, `<`, `>`,
  `^`, `%`, `!`, `"`, `(`, `)`, `\r`, `\n`), slots refuses with `batch-argv` before
  starting anything so `cmd.exe` cannot split or expand arguments.
- **Job-assignment interval.** Each launch runs under `moxi-slots-run`, which starts the
  child process suspended, assigns it to a kill-on-close Windows Job Object and only then
  lets it run, so the child never runs outside the job. If the worker is killed between
  the child's creation and its assignment, the child is left suspended: it never runs,
  and nothing ends it. The watcher still records an untrusted run end and moves attached
  GUIs back to `moxi-home`.
- **Client focus reading.** `wezterm cli list-clients` reports the pane a GUI client last
  chose rather than a pane selected by a server-side move. `pane_use` treats that
  conservatively: after a server-side move it may still consider a person present at the
  run pane and withhold an automated screen answer, never send an extra key. slots never
  uses `list-clients` to decide whether a return-home move succeeded.
- **Mirrored tab views.** WezTerm mirrors tab switches between GUI windows attached to
  the same mux window, so two GUIs attached to one slot share the active tab rather than
  showing independent tabs.
- **Return-home verification scope.** Automatic return to `moxi-home` on run end has been
  verified on Windows 10 build 19045 with WezTerm `20240203-110809-5046fc22`. Package
  classifiers remain Linux-only until macOS live verification also completes.

## Install

```sh
uv tool install moxi
moxi install slots
```

The first line installs `moxi`, the core. The repository lists the other modules.

**Restarting after a core or slots upgrade.** Upgrading `moxi` or `moxi-slots` rewrites
the server's daemon unit without restarting a running `moxi-slots-server`, because
stopping the server ends every live session. Restart `moxi-slots-server` at a convenient
pause after upgrading so new server, watcher or core behavior takes effect.

## What it does outside its own folders

- It installs a user daemon that runs `moxi-slots-server`.
  - On tmux, the server reads your usual tmux config, or the file in `tmux_conf`, so your
    bindings work when you attach. After that it sets `exit-empty` and `exit-unattached`
    off and the global `destroy-unattached` off, since slots rely on them, and the global
    `default-command` to `moxi-slots-shell`, which runs the `default-command` your config
    set (else your shell as a login shell) under the pane cap below. The unit runs in
    `moxi-sessions.slice` on systemd.
  - On systemd, with linger off, the server and every slot stop at your last logout. The
    doctor warns and names `loginctl enable-linger`.
  - On native Windows, `moxi-slots-server` generates private server and GUI Lua configs
    in slots' config directory. The GUI config imports your own WezTerm config if one is
    found, then binds only the reserved slots mux domain.
- It presses keys in Claude Code, on five screens only: the folder trust warning, the
  question about a directory passed with `--add-dir` (only for the one directory its caller
  names), the development channels warning, the bypass-permissions warning, and the exit
  dialog shown while background shells, monitors or scheduled tasks run. `answer_screen` presses Up,
  Down and Enter there, and only after every phrase, the option row and the marker have
  matched on settled reads. It sends no other key or text into any pane. Answering the
  bypass-permissions warning makes Claude Code write
  `skipDangerousModePermissionPrompt: true` into `~/.claude/settings.json`, which turns
  the warning off for every later bypass session on the machine. The screens are matched
  by their text, not by a version number, below the last full-width rule, a row of `─` or
  of `▔`; the test fixtures cover Claude Code 2.1.289 to 2.1.357. The exit dialog's
  background-work items are read whether or not Claude Code pads them into a table that
  wraps in a narrow pane. A screen that doesn't match is saved in slots' state directory
  (the last 20) and nothing is pressed.
- It reads three more screens and never presses a key on them: Claude Code's first-run
  theme picker and welcome screen ("Security notes ... Press Enter to continue"), which
  show in a config folder Claude Code has never run in, and its "Claude in Chrome
  extension detected" dialog, which shows once onboarding is done until it is answered
  once. A caller can tell what holds a session; a person answers them. `answer_screen`
  refuses them.
- Uninstalling stops the server, which ends every session in every slot. `moxi uninstall
  slots` refuses while any slot is occupied or not idle, or a job runs.

## Commands

| command | what it does |
|---|---|
| `moxi slots list [--json]` | every slot: state, `home_runs_shell`, hold, label, attached clients, last launch, and drift between the registry and the backend |
| `moxi slots show N\|NAME [--json]` | one slot, with its run pane, its command and its exit status |
| `moxi slots create [N ...] [--count K] [--name NAME]` | makes the slots named, or the K lowest free numbers |
| `moxi slots remove N\|NAME ... [--force] [--holder H]` | kills idle slots. `--force` takes a slot that isn't idle, never an occupied or held one |
| `moxi slots remove --all-free` | removes every free or ended slot that is idle and unheld, and lists the ones skipped |
| `moxi slots rename N\|NAME NAME`, `... --clear` | names a slot, or clears its name |
| `moxi slots attach N\|NAME [--print]` | attaches this terminal, making the slot when it has no workspace. `--print` prints the attach command instead |
| `moxi slots hold N\|NAME --holder H --for S` | holds a slot for S seconds, at most a day |
| `moxi slots hold N\|NAME --holder H --until-released` | holds a slot until `moxi slots release` ends the hold |
| `moxi slots release N\|NAME --holder H` | ends your hold |
| `moxi slots jobs [--json]` | the detached jobs |
| `moxi slots screen N\|NAME [--json]` | which known screen the slot's run pane shows, and why. It sends nothing |

Exit codes: 0 done; 1 error (backend failed, the registry can't be read); 2 usage; 3
refused (occupied, held, in use, missing, name taken, `batch-argv`, a system slots
doesn't run on), with the reason word and the command that fixes it; 75 the lock wasn't
had in 10 s, or the server isn't answering yet.

## Settings

`moxi config slots` shows them.

| key | default | what |
|---|---|---|
| `tmux` | `tmux` | the tmux binary on Linux, macOS and WSL2. `moxi install slots` writes the absolute path it found here; an absolute path you set is kept |
| `tmux_conf` | empty | a tmux config file for the slots server on tmux. Empty reads your usual one |
| `max_slots` | 999 | the most slots there may be, from 1 to 999. A value below 1 is read as 1 and one above 999 as 999, and `moxi doctor slots` warns of it |
| `wezterm` | `wezterm` | the WezTerm binary on native Windows. `moxi install slots` writes the absolute path it found here; an absolute path you set is kept. Ignored on Linux, macOS and WSL2 |
| `wezterm_mux_server` | empty | the `wezterm-mux-server.exe` beside the WezTerm binary on native Windows, recorded by `moxi install slots`; the slots server starts only this path. Ignored on Linux, macOS and WSL2 |
| `windows_shell` | empty | optional absolute executable path for the home shell on native Windows. Empty uses `COMSPEC`, then `cmd.exe`. Ignored on Linux, macOS and WSL2 |
| `memory.pane_swap_mib` | 0 | in MiB. On Linux with a systemd user manager, above 0 puts each pane slots makes in a job scope of its own (`moxi-pane-*.scope` in `moxi-sessions.slice`) with this MemorySwapMax. Windows slot runs ignore this setting and use `memory.pane_max_mib` for the job limit. A positive swap setting makes macOS, Linux without a systemd user manager, and Windows detached jobs refuse the launch and say why |
| `memory.pane_max_mib` | 0 | in MiB, the Linux scope's MemoryMax or the memory limit of a native Windows slot's job. 0 sets none |

`moxi doctor slots` suggests the limits your computer can enforce and explains how
a capped session can affect the queue's memory gate.

On native Windows, a positive `memory.pane_max_mib` caps the slot's run in a Job
Object. The limit applies to the agent and its descendants together. Tabs you open
yourself run outside that job. Windows ends the whole session at the limit, and
`moxi slots show N` gives the limit and the setting. If the worker can't create
the limit, it reports the problem and starts without a limit when
`memory_cap.required` is off. With that policy on, it refuses the start.

For a capped Linux run, slots records the pane's scope, cgroup, start time and process ID.
When the journal shows that the pane's own process reached its limit,
`moxi slots show N` names `memory.pane_max_mib` and gives the limit the pane started with.
A record for the pane's process at a group or machine limit, or a systemd-oomd record
for the whole scope, gives that cause. A kill of another process in the pane leaves
the ordinary end status.

## The Python API

`moxi_slots.api`, which another module reaches through
`moxi.modules.load("slots", interface=1).api`:

- Reads, which take no lock: `list_slots()` (never raises; `Listing.ok` says whether it
  could read), `show`, `job`, `jobs`, and `supported()`, which says whether slots runs
  here.
- Changes, each under the module lock: `create`, `remove`, `rename`, `hold`, `release`,
  `settle`, and `attach_argv` for the attach command.
- `start(slot, argv, env=, cwd=, label=, ...)` and `respawn` place a launch in a slot,
  and `run_job(name, argv, env=, cwd=)` runs a detached one. The environment goes through
  a private launch file or private per-user IPC endpoint, never through tmux or WezTerm
  command-line arguments. Each returns once the command has started or hasn't.
  `Placed.made_new` is true when a `start` with `create=True` made a new slot number for
  the launch. `wait_ended` waits for a run pane to end. The slot's `last` records each
  run's token, the server identity it was placed under and, once its run ends, how it
  ended (`ended`: when, and its exit status or signal), which `moxi slots show` prints.
  `status_trusted=False` records that a command's exit status doesn't tell a clean end
  from a kill.
- The registry stays at version 2 on Linux, macOS and WSL2; on native Windows, version 3
  adds backend identity and job records only while a slot or job carries backend state.
- Run-end write failures (and failed home moves on native Windows) are logged to
  `hooks.log` in the state directory, and `moxi doctor slots` warns of them: a run whose
  end was missed reads `crashed` after the next server start.
- `read_screen(slot, screens)` says which of `AGY_CARD`, `AGY_FILE_ACCESS`, `AGY_QUOTA`, `AGY_TRUST_DIR`,
  `CLAUDE_TRUST_DIR`, `CLAUDE_ADD_DIR`, `CLAUDE_DEV_CHANNELS`,
  `CLAUDE_BYPASS_WARNING`, `CLAUDE_EXIT_DIALOG`, `CLAUDE_THEME_PICKER`, `CLAUDE_WELCOME`
  and `CLAUDE_CHROME_DIALOG` the run pane shows. `CLAUDE_TRUST_DIR` reads Claude Code's
  folder trust screen in either wording, the older one headed "Accessing workspace:" and
  2.1.353's headed "Trust this folder?"; a `Screen`'s `other_phrases` holds the second.
  `AGY_TRUST_DIR` reads Antigravity CLI's
  folder-trust screen in panes 80 columns and wider; a phrase wrapped over two rows does
  not match. `AGY_QUOTA` reads a quota card at the transcript's foot, in either its
  1.5.x form or agy 1.6.0's form (each whole, never mixed), before
  `AGY_FILE_ACCESS` and the general
  `AGY_CARD` shape, which reads any question-and-numbered-options card. All three are
  read only.
  `answer_screen(slot, screen, wait_s)` answers one of those five Claude screens, and is
  the only call that sends a key. `CLAUDE_ADD_DIR` is Claude Code's question about a
  directory passed with `--add-dir`, asked once for each one it doesn't trust. It is
  answered only for a directory you name: `CLAUDE_ADD_DIR.for_dir(path)` fully matches only
  while the screen names exactly that path, and `answer_screen` refuses the screen without
  one. `Seen.names_own` says whether a bound screen names its directory. `pane_use` reads
  whether a person is at the pane.
- `capture(slot)` gives the run pane's visible rows as plain text (`Capture.text`, and
  `Capture.rows` top to bottom), through the same read as `read_screen`: tmux
  `capture-pane -p`, or WezTerm `get-text` on native Windows. It sends, keeps and redacts
  nothing; what is kept of it is the caller's to decide. A slot with no run pane, or a
  pane gone before the read, gives no text and says why in `Capture.why`; an unknown slot
  is refused `no-slot`, as `read_screen` refuses it. Interface 2 adds it.
- Errors are `SlotsError`s: `Refused` (with a `reason` word from `REASONS`, including
  `batch-argv`), `TryAgain`, `TmuxError`, `RegistryError`, `UsageError`, and
  `PaneCapError` when a pane cap prevents the start.

Every call reaches the server through the private runtime directory under `MOXI_HOME`, so
a caller gets a server of its own by setting `MOXI_HOME`.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-slots-v0.1.3/packages/slots/LICENSE).
