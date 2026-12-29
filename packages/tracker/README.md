# Moxi Tracker

Tracker keeps reports about your place, driving and sleep on your computer.
Install Tracker alongside the Moxi core to add reports and read the answers.

```sh
moxi tracker place add Gym --lat 40.11 --lon -82.99 --radius-m 150
moxi tracker add --place Gym --driving no
moxi tracker now
moxi tracker history --since "today 8:00 AM"
```

Use `moxi tracker add` with options, or pass a JSON object or array on stdin.
JSON reports need `at` in epoch seconds. A position uses `lat`, `lon` and
`accuracy_m`, optionally with `speed_mps`. `driving` and `asleep` take booleans.
`event` can be `enter`, `leave` or `at` with a `place` name. The command
also accepts OwnTracks location and transition messages on stdin. A script can
feed reports it receives from your phone. Use `moxi tracker add --help` for the
command options.

Name a place at the latest usable fix with `moxi tracker place add NAME --here`.
For a phone that sends events alone, you can add the name without a position.
Give the place a position if the phone also sends fixes. Set the radius wider
than the phone's usual error there. A reading that cannot place the whole fix
inside the radius may leave the place last known.

A passenger counts as driving. Sleep comes from the sender's own estimate.
A phone that reports only on movement or when you cross a place's edge can
leave you marked last known for much of the day while you stay put. The
age limits are `place_stale_after_s`, `driving_stale_after_s` and
`asleep_stale_after_s`. A later disagreement also makes a fact last known.

`now`, `history`, `place list` and `report list` support `--json` and show
coordinates when you add `--coordinates`. `report list` shows report IDs
and senders. Tracker keeps history indefinitely by default. If you set
`keep_days`, new reports trigger a check for older reports at most once a day.

Run `moxi tracker place remove NAME` or `moxi tracker report remove ID` at
your own terminal. For several reports, use `--before TIME`, `--sender NAME`
with an optional `--since TIME` for arrival time, or `--all`. A switched-on
agent with Launcher installed can request your approval and use it for the
exact removal. `moxi tracker status` shows the store path, privacy, counts
and switch settings. `moxi doctor tracker` checks the store's permissions.

## Agent access

Launched agents need the launcher's `tracker_access` setting switched on.
Support depends on Launcher carrying the switch into each shell. If it warns
that a settings layer could not be read, the switch may fail to reach that
session. A session already open that reads as hand-opened keeps that access
until you relaunch it.

The switch guides honest agents. It is no security boundary. An agent runs
under your account and could read the database directly. A hand-opened agent
can read Tracker as your own scripts can. Other agents can find a place an
agent mentioned through transcript search. Signed-in chat apps can read those
transcripts through the connector's session and memory tools. If you pass a
place into comms, it can be read by anyone with access to comms history. The
agent's model provider can also see what it reads.

Run `moxi config tracker` to see the settings. With Launcher installed, Moxi
asks for your approval when an agent tries to change a setting you control.
The report listener, address lookup and notifications are unavailable in this
version.
