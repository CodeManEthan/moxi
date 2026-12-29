# Changelog

## Unreleased

- When an agent adds a door key with your approval, text and JSON output give
  the `moxi tracker key claim NAME` command for your own terminal, where Tracker
  shows the key once.
- Give the door a supervisor-held port under systemd and launchd. Cap the number
  of open connections and check for an HTTP answer in `moxi doctor tracker`.
- Add the door, a listener behind `door.enabled` that takes in reports sent with a key,
  and `moxi tracker key` to add, list and remove keys. Each key gives its own facts.
  Tunnel can give the door an address with `tracker/door` or `tracker/door-public`.
  An OwnTracks location with a negative `vel` is read as a fix with no speed.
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
