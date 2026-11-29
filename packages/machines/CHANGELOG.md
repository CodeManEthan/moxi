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
  case) and `RecordError`.
