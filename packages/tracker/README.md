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

## The door

The door lets a phone send reports while you are away from home. It is a small
listener on this computer, off as shipped. Reports still arrive through
`moxi tracker add` without it.

```sh
moxi tracker key add phone
moxi config set tracker door.enabled true
moxi tunnel add tracker/door-public
```

`moxi tracker key add NAME` prints a key once at your own terminal. Tracker keeps
only its hash. When a switched-on agent adds a key with your approval, the
text and JSON output tell you to run `moxi tracker key claim NAME` at your
own terminal. That command creates the credential and shows it once. If
the agent used `--take`, the facts move when the agent adds the key. The
sender can report with the new key after you claim it.
The sender gives the key as a bearer token, or as the password of Basic
sign-in with any user name. `moxi tracker key list` shows each key, the facts
it gives and its last report. `moxi tracker key remove NAME` ends a key. Add,
remove and `--take` need your own terminal, or your approval through Launcher
when a switched-on agent asks.

Each of the three facts comes from at most one key. `--gives place,driving,asleep`
names the facts a key gives, and all three when left out. A fact another key
gives is refused unless you add `--take`, which moves it over. A report keeps
the facts its key gave when it arrived, so removing a key or moving a fact
changes nothing already stored. `report list` shows which facts a door report
counts for. Reports added with the command count for every fact. If a key
was stolen, remove it and then run
`moxi tracker report remove --sender NAME --since TIME`.

With `door.enabled` on, Moxi runs the door as a service that listens on the
loopback port `door.port`. Systemd and launchd hold that port while the service
restarts. On Windows or in a manual run, the door binds it when it starts.
The computer must be on to hear a report. The door
takes a POST to `/` of one report, or a list of up to 500, in the JSON form
`moxi tracker add` reads, and answers `200` with `[]`. It also takes the
OwnTracks app's `location` and `transition` messages, and accepts and drops
that app's other message types. It answers nothing else to anyone: a key can
add reports and read nothing.

Each key is admitted for 120 calls a minute. Calls without a valid key share
one budget of 30 a minute and get `401`. Past a budget the answer is `429`
with `Retry-After`. A body over 256 KiB is refused. No caller is shut out by
address, and calls without a key never use up a key's budget. When all 32
connection slots are busy, the door sends an empty `429` with `Retry-After: 1`
and closes the connection before reading the key. `moxi tracker status` counts
refusals after a key check, by key and for calls with no valid key. The door
notices a key you add or remove within a second.

The door is reachable on this computer only until you give it an address.
With Tunnel installed, `moxi tunnel add tracker/door` gives it an address on
your private network, and `moxi tunnel add tracker/door-public` gives it one
on the internet. Turn on one of them. To change, run `moxi tunnel remove` for
the one and then `moxi tunnel add` for the other. The private way delivers
late while the phone runs another VPN. The address is the door's whole URL.

No phone app has been tried against the door on a real phone. OwnTracks'
HTTP mode is the form the door was written for, from that app's own
documents. Whether it delivers a backlog one message per call, and what an
iPhone sends while locked, are not known here. An OwnTracks location with no
`acc` is refused, since Tracker cannot judge a fix without its accuracy.

`moxi doctor tracker` shows whether the door is listening and when each key
last reported.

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
`door.port` is not among them. Address lookup and notifications are
unavailable in this version.
