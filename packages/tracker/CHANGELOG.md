# Changelog

## Unreleased

- Show current and last-known facts, their history and stored reports. Removing reports or
  places requires your terminal or your approval through Launcher.
- Add phone reports and named places. Replay reports to work out place, driving and sleep.
- Tracker checks how the command was started before it shows any status. A direct
  terminal and a hand-opened agent can read it. Moxi launches need tracker access.
- Declare Tracker's settings and ask the operator to approve fenced changes
  made by an agent.
- Show the private SQLite store in `moxi tracker status` and check its
  permissions in `moxi doctor tracker`.
- Added the Tracker module and the `moxi tracker` command.
