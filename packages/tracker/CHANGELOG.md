# Changelog

## Unreleased

- Pause address lookups for ten minutes after an unreadable map response, including
  JSON that lacks the expected address fields. Approval requests use the same wording
  for stored addresses as the removal command.
- Look up the address of a stop at a place with no name. The lookup is off until you set
  `lookup.enabled` and type your own map service key with `moxi tracker lookup key`.
  `now --address` and `history --address` show the address, a place the map names there
  and the source's credit. Tracker stores each answer and uses it again.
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
