# Changelog

## Unreleased

- Every warning and failure of `moxi doctor machines` opens with a plain sentence about
  this computer, with the machines' names left in the detail, and gives its remedy as
  words and, where there is one, the command apart from them: `moxi doctor turns`,
  `moxi install machines` and `moxi config set turns start.order --add machines`. The
  `ssh client` row's words say how to install the client on this system, or to point
  each machine at one that is here. A check that raises and a skip that an install
  doesn't mend give a sentence and no remedy. `moxi machines check` prints as it did.
- The announcement gives the module's short line, `your machines and how to reach each
  over ssh`, and the watch timer's title and purpose for the Services page; it announces
  schema 6 for them. The timer's unit file is unchanged.
- Keep the `start.order` warning and repair in `moxi doctor machines` when an older
  turns requires machines to be listed for its start line to appear.
- `moxi doctor machines`' `start line` row no longer warns when `machines` is not on
  turns' `start.order`: turns asks machines for its start line at every start, and the
  list only sets the line's place. The row is `ok` there and says so, and its fix
  `moxi config set turns start.order --add machines` is gone. It warns only when turns'
  start plan skips machines for another reason, and gives that reason in the plan's
  words. The README says the same, and names turns' `start.left_out` as the setting
  that takes the line from every start.
- Give sessions one start text about the machines. It lists each machine's system and
  points to `moxi machines list` for ssh commands. The paragraph explains how to run
  checks with `moxi remote run` when available, or how to connect over ssh. Remote no
  longer gives its own start text. A preset with `machines` in `start_text_off` now
  leaves out all start text about the machines.
- Name Windows in the machines start line and preview without starting a shell.
- Answer turns' start count: `moxi_machines.start:preview`, in the group
  `moxi.turns.start_previews`, gives the start line the session's start would get, with a
  note counting the record's machines, and changes nothing. It needs a turns of interface
  16 and gives nothing without one.

## 0.1.1 (2026-12-24)

- On Linux and macOS a session from `ssh_argv` starts ssh with SIGHUP ignored, so a
  session through a ProxyCommand jump closes on the far machine when ssh ends. The jump
  gets a bounded grace and is ended if it stays stuck; a timeout or terminal interrupt
  reaches ssh alone first so the jump can still carry its goodbye. A supervisor killed
  outright, or with its process group, leaves no ssh or jump running.
- `moxi_machines.api`, interface 2: interface 1 plus `SSH_END_GRACE_S`, how long, in
  seconds, Moxi lets an ssh it must stop end by itself before anything stronger.

## 0.1.0 (2026-12-18)

The first version.

- The module: the record of your machines, the `machines` table of machines' config file
  (`moxi config machines path`), with its schema.
- The record's loader: each `[machines.<name>]` table holds `os`, `reach` (`ssh` or
  `none`), `host`, `ssh`, `connect_timeout_s`, `moxi`, `shell`, `path_form` (Windows
  only) and `roles`, with their defaults filled in. `moxi config machines check`, and
  every write, refuses a bad value naming its key and the fix: a name outside the core's
  portable-name rule or past 64 characters, two names equal ignoring case, an unknown
  key, an ssh key on a machine with `reach = "none"`, and each bad value.
- `moxi_machines.api`, interface 1: `Machine`, `machines()`, `machine(name)` (ignoring
  case), `ssh_argv(machine, command, options=())`, `unreached(machine, stderr=, error=)`,
  `client_found(machine)`, `check(machine)` and `RecordError`.
- `moxi machines list [--role ROLE]`, `show NAME`, `add NAME`, `set NAME` and `remove
  NAME`, each with `--json`. The writes go through `moxi.config`, one history line each.
  `add` asks a machine reached by ssh for its system and shell unless `--no-check`, and
  without `--os` refuses one that doesn't answer; `set --reach none` drops the ssh keys.
- `moxi machines check [NAME]...`: asks each machine reached by ssh, at most 8 at once,
  for its shell, its system and Moxi there, in sessions with `BatchMode=yes` ended at
  `connect_timeout_s` plus 15 s. It fails a machine that doesn't answer or answers with
  another system or shell than the record's, gives a fix of its own for no ssh client,
  a refused key and a host key never accepted, and writes nothing.
- The start line: with turns installed and `machines` on its `start.order`, every
  session's start reads one paragraph (this machine's system, which checks go to a test
  machine over ssh, that only a step needing the person is "user required", and that a
  check waits for a machine only when it doesn't answer), then one line per machine, at
  most 12. It reads the record and asks no machine; with none recorded it adds nothing.
  `moxi machines list --start-line` prints the same text, for a worker's brief; the api
  gains `start_line()`.
- `SETUP`: the first install of machines in a home adds `machines` to a turns
  `start.order` you set (after `memory`, or at the end), once, printing one line; later
  installs and upgrades leave the list alone. A marker in machines' state directory (the
  `start-list` store) says the step has run. With turns' config not reading, the list is
  left alone and the next install tries again.
- `moxi doctor machines`: a `record` row naming the machines, an `ssh client` row warning
  for a machine whose ssh client isn't found here, and a `start line` row warning, with
  `moxi config set turns start.order --add machines`, when turns is installed and
  machines isn't on its start list. No row reaches a machine.
- The watch: a five-minute timer, `moxi-machines-watch`, behind `watch.enabled` (off by
  default), asks every machine reached by ssh that holds a role of `watch.roles`
  (default `["test"]`) whether it answers. After `watch.notice_after_failures` passes in
  a row (default 2, 1 to 20) it tells comms' queue owner once per drop, with the check's
  own reason and fix, and once more when the machine answers again. It keeps
  `STATE/machines/watch.json` (the `watch` store, rebuildable) and tells under the
  reserved send-only name `machines`. `moxi machines watch [--dry-run] [--json]` runs
  one pass by hand. comms is a new optional extra (`comms`, moxi-comms 0.3.2 or newer);
  without it the watch keeps its record and prints what it would tell.
