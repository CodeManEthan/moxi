# Changelog

## Unreleased

- On Windows, `moxi doctor slots` reports when unreadable settings prevent the registry
  check and continues with the remaining checks.
- Slots recognizes Antigravity CLI 1.6.7 command permission cards again.
- Every failing or warning row of `moxi doctor slots`, and the server's health row, starts
  with one plain sentence saying what is wrong, and gives its remedy as words, with a
  command to copy where one command runs on its own. A remedy that removes a slot or
  stops the server says that it ends what runs there, and has no command of its own.
- The tmux and WezTerm rows tell a program that did not answer when asked its version
  from one that is too old (`Version.ran`).
- The announcement gives the short line `numbered terminals to launch sessions into`,
  and the server's title, purpose and what stops without it, at schema 6. Its unit file
  and digest are as before.

- On Windows, `moxi doctor slots` recommends only the slot memory limit. A slot
  with only swap configured warns and can start uncapped. Process creation
  errors are reported once as launch failures.
- On native Windows, `memory.pane_max_mib` caps a slot's run and its descendants
  in a Job Object. At the limit Windows ends the whole session. `moxi slots show`
  explains the end, and `moxi doctor slots` suggests a limit.
- Recognize systemd-oomd records stamped up to five seconds after a pane ends.
- Recognize a pane's own memory kill when the journal records it just after the pane ends.
- `moxi doctor slots` suggests a pane memory limit where slots can enforce it.
- `moxi slots show` explains a capped pane's end when the system journal names
  its process or scope. An end at the pane's limit names `memory.pane_max_mib`.

## 0.1.3 (2026-12-24)

- `CLAUDE_ADD_DIR` recognizes the question Claude Code 2.1.357 asks before it starts about
  each directory passed with `--add-dir` that it doesn't trust. `answer_screen` answers it
  only bound to one directory (`Screen.for_dir`), while the screen names exactly that one,
  checked on every read a key is decided on. `Screen` takes `named_dir` and `own_dirs`,
  and `Seen` says `names_own`; each `to_json` gives them.
- `CLAUDE_TRUST_DIR` recognizes Claude Code 2.1.353's folder trust screen, headed "Trust
  this folder?" with an "enter to confirm" foot, beside the older wording. A `Screen`
  takes `other_phrases`, other wordings that each stand for `phrases` whole; `to_json`
  gives them under `other_phrases` and keeps `phrases` as before.
- On Windows a read of the registry (`slots.json`) refused while another process replaces
  it is tried again for up to a second, as the core's own reads are; a refusal that
  outlasts that still fails as "cannot be read".
- `moxi slots create` returns only once each new slot's own shell runs, so a slot just made
  is never refused as "not idle" while it is still starting.
## 0.1.2 (2026-12-18)

- `AGY_QUOTA` recognizes Antigravity CLI's quota card at the transcript's foot, in
  both its 1.5.x form (`Individual quota reached`, `Resets in`) and agy 1.6.0's form
  (`You've reached your ... quota limit`, a `Resets` clock time), each whole.
  `read_screen` can report it, while `answer_screen` refuses it because the card is read
  only.
- The exit dialog's background-work table is read when Claude Code pads it and wraps it
  in a narrow pane.
- `AGY_CARD` recognizes any Antigravity CLI card by its question, numbered options,
  navigation row and cancel footer. `read_screen` can report it, while `answer_screen`
  refuses it because only a person answers the card.
- `capture(slot)` gives a slot's run pane's visible rows as plain text, a `Capture`
  (`text`, `rows`, `dead`, `pane_id`, `why`), through the backend's read that
  `read_screen` uses: tmux `capture-pane -p`, or WezTerm `get-text` on native Windows.
  A slot with no run pane, or a pane gone before the read, answers with no text and says
  why, with nothing to catch. It sends, keeps and redacts nothing. Interface 2 adds it;
  interface 1 is unchanged.
- `AGY_FILE_ACCESS` names Antigravity CLI's file-access card. `read_screen` can report
  it, while `answer_screen` refuses it because only a person answers that choice.
- `AGY_TRUST_DIR` names Antigravity CLI's folder-trust screen in panes 80 columns and
  wider. `read_screen` and `moxi slots screen` can report it, while `answer_screen`
  refuses it because only a person answers that choice.
- The live respawn regression row keeps its first pane running until the row releases
  it, so the row no longer depends on a fixed process lifetime on a slow machine.

- The exit dialog's item rows may list a scheduled task (`scheduled task · ...`), as
  well as shells and monitors: `CLAUDE_EXIT_DIALOG` matches it in full and `answer_screen`
  answers it with Enter on "Exit and stop tasks", which stops the task with the session.
  A dialog that lists any other kind (a subagent, anything unknown) still doesn't match,
  and nothing is pressed. The dialog's top rule may be a row of `─` or of `▔`: Claude Code
  2.1.340 draws it below a row of `▔` and no `─` row, and the last full-width row of
  either is the rule the region starts below.

- On macOS a run ended by a signal is recorded with that signal again. tmux there prints
  `#{pane_dead_signal}` as a name (`hup`, `term`) where Linux tmux prints the number, and
  the run-end hook read only numbers, so such a run was recorded with no signal. The hook
  now reads a name too, case-blind with or without `SIG`, and records its number.

- Every pane slots makes can run in a memory-capped job scope of its own, off as shipped.
  Two new settings, `memory.pane_swap_mib` and `memory.pane_max_mib` (MiB, both 0): with
  the swap figure above 0, `start`, `respawn` and `run_job` write the launch under
  `systemd-run --user --scope` in `moxi-sessions.slice` (unit `moxi-pane-*.scope`,
  MemorySwapMax the swap figure, MemoryMax the max figure where it is above 0,
  `OOMPolicy=continue`), so past its MemoryMax the kernel ends the pane's largest process.
  The pane's pid is still the command's own. A cap that is on and can't be made (macOS,
  Linux without a systemd user manager) refuses the launch with the new `PaneCapError`, a
  `SlotsError`, before any pane is made; so does the core's `memory_cap.required` with the
  pane figures at 0 and no cap above the server's panes, or with no max figure.
- A new console script, `moxi-slots-shell`, is the server's `default-command`, so a pane
  tmux makes with no command (a slot's shell window, `moxi-jobs`' shell, a window made by a
  key binding) runs under the same cap. It runs the `default-command` your own tmux config
  set (kept as `@moxi_user_command`), else your shell as a login shell, and plainly while
  the figures are 0. Where its cap can't be made it prints why in the pane and starts
  nothing. It reads only the pane figures, `tmux` and the core's `memory_cap.required`,
  so another key a config file gets wrong leaves the shell starting. `moxi doctor slots` checks the option with the others. `create` returns once
  each new slot's home pane is past this start (at most 2 s).
- The server's unit runs in `moxi-sessions.slice` (announcement schema 4), where tmux also
  puts each pane it makes.

- A private multiplexer backend protocol separates slots' contract from tmux. Linux,
  WSL2 and macOS continue on the tmux backend; native Windows uses a recorded stable
  WezTerm release (`wezterm.exe` and sibling `wezterm-mux-server.exe`, version
  `20240203-110809-5046fc22` or later, on ConPTY-capable Windows 10 build 17763+)
  wrapped by `moxi-slots-server` on a reserved private Unix socket, with `moxi-slots-run`
  hosting each launch and job over private per-user IPC.
- Registry version 3 adds optional per-slot backend identity and Windows job records so
  backend IDs and reused PIDs cannot cross a mux-server restart. Version 3 is written
  only while a slot or job carries a backend record, so Linux, WSL2 and macOS registries
  stay at version 2. Version 1, 2 and 3 registries are all read.
- The `moxi_slots.api` surface stays compatible (`supported()`, `list_slots`, `show`,
  `create`, `remove`, `rename`, `hold`, `release`, `settle`, `attach_argv`, `start`,
  `respawn`, `wait_ended`, `job`, `jobs`, `run_job`, `read_screen`, `answer_screen`,
  `pane_use`). `REASONS` gains `batch-argv`: on native Windows, a launch whose resolved
  program is a `.cmd` or `.bat` script and whose arguments contain a batch special
  character is refused before anything starts.
- New settings `wezterm` and `wezterm_mux_server` (both recorded by `moxi install slots`
  on native Windows) and `windows_shell` (optional absolute path for the Windows home
  shell; defaults to `COMSPEC`, then `cmd.exe`), all ignored on Linux, macOS and WSL2.
- On native Windows, `moxi install slots` refuses with concrete winget, Scoop and
  portable zip instructions when WezTerm is absent and does not download executables.
  `moxi doctor slots` checks the Windows build, WezTerm version and CLI features, sibling
  mux server, server wrapper, reserved socket length, IPC endpoints, generated configs,
  home shell, stale workers, held jobs, home tabs, registry drift, holds and run-end or
  home-move failures. On macOS, missing-tmux setup guidance also names a user-level
  Homebrew installation.
- Return-to-home on run end on native Windows has been verified on Windows 10 build
  19045 with WezTerm `20240203-110809-5046fc22`. Live macOS verification against tmux,
  launchd and the GUI keychain is still pending, so package operating-system classifiers
  remain Linux-only until that verification passes.
- Native Windows now reads a home tab idle by matching its `WEZTERM_PANE` to the home
  shell and checking that shell's direct children. The read supports `cmd.exe`,
  `powershell.exe` and `pwsh.exe`; Git Bash, WSL and other shells read busy and the doctor
  warns. A changed title no longer changes the result. A shell-named program, a
  background child and an exited home shell read busy. Where no process carries a home
  pane, `moxi doctor slots` gives the fix for both causes it can't tell apart: an exited
  shell (remove with `--force`, then create) and a changed `WEZTERM_PANE` (set it back).
- The Windows child read cannot see work performed inside the shell process or an
  orphaned child whose parent exited, so either can read idle while work still runs.
- `Slot.home_runs_shell` is public and appears in `moxi slots list --json` and `show
  --json`; it says whether the slot's one home pane is ready for an unnamed start. On
  tmux, a dead home pane is ready; on native Windows, only a live supported shell with no
  direct child is ready. An unnamed start skips a free or ended slot whose home pane is
  not ready. Named starts are unchanged.
- When a run ends, its slot switches to its shell window instead of leaving the dead
  run window selected.

- The times slots shows follow the core's time settings (`time.zone`, `time.clock`)
  through `moxi.times`: `list`'s and `show`'s hold, last launch, end and creation, and a
  hold's "until" in refusals and launch notices, to the second. The registry and
  `--json` keep epoch seconds. slots requires `moxi>=0.1.12`.
- The package metadata records why its operating-system support remains Linux-only.
- A new setting, `max_slots` (1 to 999, default 999), caps how many slots there may be.
  Under the module lock, a start with `create=True` that finds no slot to take,
  `create`, and `attach_argv` for a number that isn't a slot refuse `no-free-slot` when
  a new number would put more slots in the registry than it allows, naming the setting
  and the value that would let it in. A missing slot made again adds no number and is
  never stopped. Lowering it removes no slot. A value outside 1 to 999 is read as the
  nearest end, not as unset, and `moxi doctor` gives a `max_slots` warning row naming
  the value written and the value used.

- `Placed` gains `made_new`, a keyword-only bool: true when the start added a new slot
  number for the launch, false when it took a registered slot (made again when it was
  missing) and for every `respawn`. `to_json()` carries it.


- The registry moves to version 2 at the first change this version makes (a hold, a
  start, a create). An older slots refuses a version 2 registry, so restart every
  process that uses slots (the launcher's page, its jobs) with the update.

- Each slot reads `crashed` (`Slot.crashed`): its last run was going when its tmux
  server went down. It is not occupied, its last run was placed under another server
  than the one answering now, it did not end by itself (status 0, no signal, a trusted
  status), it was not settled, and either no end was recorded or it ended within 120 s
  before its server's end. A server's end is, within one boot, the start of the server
  answering now, or the boot's last journal entry for an earlier boot (`journalctl
  --list-boots`); where that can't be read only a run with no end recorded is crashed,
  and with no server answering nothing is. `moxi slots list` and `show` print it in the
  state, as `missing, crashed`. slots itself never acts on it. `settle(slot, why)` ends
  a slot's crashed reading by recording why in place of an end, and refuses an occupied
  slot. The reading needs the boot's id: `/proc/sys/kernel/random/boot_id` on Linux,
  `sysctl kern.bootsessionuuid` on macOS, where with no journal of an earlier boot's end
  only a run with no end recorded reads crashed.

- Each run records how it ended. Every `start` and `respawn` writes a fresh run token
  (`Last.run`) and the tmux server's id (`Last.server`, `<boot id>:<tmux pid>`) into the
  slot's last launch, and sets a `pane-died` hook on the run window that writes
  `Last.ended` (a `RunEnd`: the pane's death time, its exit status, the signal that
  ended it) for that token only, so a late hook of an earlier run writes nothing. The
  hook waits up to 60 s for the module lock; a write it fails, or a hook that does
  not start (its Python moved) or that a signal ends, goes as a line to `hooks.log` in
  the state directory, and `moxi doctor` warns of it, since the run it missed reads
  crashed later. `start` and `respawn` take `status_trusted` (default True), kept as
  `Last.status_trusted`, for a command whose exit status doesn't tell a clean end from
  a kill. `moxi slots show` prints `ended`.

- `start(None, ..., create=True)` takes the lowest registered slot with no session
  running that it may use, a missing one included when it has no hold but the caller's,
  and makes that slot's session again with a new run window. Its name, hold and last
  launch stay. A new number is made only when no registered slot takes the launch, so
  after a reboot launches no longer climb past the missing numbers. Without `create`,
  `start(None)` still skips missing slots.

- A hold can last until its holder releases it: `hold(slot, holder)` with no `seconds`,
  or `moxi slots hold N --holder H --until-released`. Its `Hold.until` is None, and
  `list` and `show` print it as `until released by hand`. A missing slot can now be held
  (the `missing` refusal is gone), and the hold stays when the slot is made again.
  `hold(..., expect=REQUEST_ID)` holds only while the slot's last launch carries that
  `request_id` in its meta, else it is refused with the new reason `changed`. The
  registry file moves to version 2, which an older slots refuses by its version; this
  one reads version 1 files.

- Three screens slots reads and never answers, from Claude Code 2.1.326:
  `CLAUDE_THEME_PICKER` and `CLAUDE_WELCOME`, the first-run theme picker and welcome
  screen, and `CLAUDE_CHROME_DIALOG`, the "Claude in Chrome extension detected" dialog.
  `read_screen` names them; `answer_screen` refuses them with a `UsageError`. A `Screen`
  gains `ruled` (False: drawn with no full-width rule, read over the whole pane) and
  `answerable` (False: never answered, and no marked row needed for a full match).

- A new screen, `CLAUDE_BYPASS_WARNING`: the warning Claude Code draws before a
  `bypassPermissions` session starts, answered with "Yes, I accept". Answering it makes
  Claude Code write `skipDangerousModePermissionPrompt: true` into its user settings, so
  slots presses it only when a caller asks.

- Both settings carry page fields, which `moxi config slots show --json` prints and
  the settings page draws: a plain label and a line. slots needs moxi 0.1.9 or later.

## 0.1.0 (2026-11-08)

- Public names renamed for the naming rules (callers passing the old keyword or reading
  the old name must change): `moxi_slots.api.answer_screen`: `wait` is now `wait_s`;
  `moxi_slots.api.wait_ended`: `timeout` is now `timeout_s`; `moxi_slots.api`:
  `CLAUDE_TRUST_FOLDER` is now `CLAUDE_TRUST_DIR`.

The first public release.

- Numbered tmux sessions, slots 1 to 999, on one tmux server of the module's own, run
  under the systemd user manager or launchd, or started on first use where neither runs.
- `moxi slots` with `list`, `show`, `create`, `remove`, `rename`, `attach`, `hold`,
  `release`, `jobs` and `screen`.
- The Python API: `start`, `respawn` and `run_job` place a launch with exactly the
  environment given, which never passes through tmux; `wait_ended`, holds, and the
  listing with its drift rows.
- `read_screen` and `answer_screen` for Claude Code's folder trust warning, development
  channels warning and exit dialog, matched by their text.
- `moxi doctor slots` rows for the system, tmux, the server mode, linger, the server's
  options, the socket, launch files, the trampoline, saved mismatches, the registry and
  holds.
- Linux and WSL2; macOS is untested; refused on native Windows. Needs tmux 3.2 or
  later.
- Requires moxi 0.1.6 or later.
- A README for someone new to Moxi.
