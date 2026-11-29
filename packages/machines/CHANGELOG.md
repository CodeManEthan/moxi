# Changelog

## 0.1.0 (unreleased)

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
