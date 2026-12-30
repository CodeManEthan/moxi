# Changelog

## Unreleased

- With turns installed, a session launched with tracker access on gets one start
  line that says to read `moxi tracker now` for your place, driving and sleep. Every
  other session gets none. The first install in a home adds `tracker` to the end of
  a turns start list you set, once, and says how to take it off.
- Add `moxi tracker notify` for a switched-on agent to be told once, through
  comms, when you leave or arrive at a place, start driving or wake up. Each ask
  waits up to 72 hours and ends once, at a change later than the ask or when
  its hours run out. `notify list --ended` shows how each telling came out.
  Every report runs the check, and with `notify.enabled` on a timer runs it
  every 5 minutes. Notifications are off until you turn them on.
- Pause address lookups for ten minutes after an unreadable map response, including
  JSON that lacks the expected address fields. Approval requests use the same wording
  for stored addresses as the removal command.
- Look up the address of a stop at a place with no name. The lookup is off until you set
  `lookup.enabled` and type your own map service key with `moxi tracker lookup key`.
  `now --address` and `history --address` show the address, a place the map names there
  and the source's credit. Tracker stores each answer and uses it again.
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
