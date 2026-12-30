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
`door.port` is not among them.

## Told once, on a change

A switched-on agent can ask to be told once when you leave a place, arrive at
one, start driving or wake up. Tracker arranges nothing itself; the agent
decides what to do with what it is told.

```sh
moxi config set tracker notify.enabled true
moxi tracker notify add leaves:Work --within-hours 8
moxi tracker notify list
moxi tracker notify list --ended
moxi tracker notify remove 3
```

`notify add` takes `leaves:NAME`, `arrives:NAME`, `driving` or `awake`, and
waits 24 hours unless `--within-hours` says otherwise, at most 72. It answers
with the fact as it stands, so an agent that asks for `leaves:Work` while you
are elsewhere knows it waits for the next leaving. Only a switched-on agent
with a comms name adds an ask. You can list and remove asks from your own
terminal or scripts.

An ask ends once: at the first such change whose own time is after the ask
was made, or when its hours run out. The change's time is that of the report
that completed it, not when the report arrived. A change from before the ask
never ends it, however late your phone delivers it. A change that arrives
late but in time is told with how late it came, and one that arrives after
the ask ran out is not told. The message holds only the change that was asked
about, and it stays in comms' history, where anyone who reads that history
sees it. comms tries it for 24 hours. An ask whose last hour was more than 24
hours past before a check could tell it, while notifications were off, say,
is ended but told to no one. `notify list --ended` shows each ask that
ended in the last 30 days, what ended it and how its telling came out.

Every report that comes in runs this check. With `notify.enabled` on, the core
also installs a timer that runs it every 5 minutes, so an ask runs out, up to
5 minutes late, and an unsent message is tried again while your phone is off.
`notify.enabled` is off as shipped and only you change it. Without comms,
`moxi tracker notify` says comms isn't installed and does nothing else.

## The start line

With turns installed, a session launched with `tracker_access` on gets one line
at its start, resume, clear and compaction: that `moxi tracker now` says where
you are and whether you are asleep or driving, each with its age, and to read it
rather than assume. The line never holds a place or a state, which would grow old
in a session's start text. A session launched without the switch, a job of the
launcher's queue, and an agent you opened by hand get nothing from the tracker at
their start.

turns' default `start.order` names `tracker`, last. If you set that list
yourself, the first install of the tracker in a home adds `tracker` to its end and
prints one line saying so, with the command that takes it off:

```sh
moxi config set turns start.order --remove tracker
```

A marker in the tracker's state directory, the `start-list` store, says the step
has run. From then on the list is yours: later installs and upgrades leave it
alone, whether you took `tracker` off or wrote a new list without it. A list you
emptied stays empty. When turns' config doesn't read, the step leaves the list
alone, names `moxi doctor turns`, and the next install tries again. With a turns
whose shipped list doesn't name `tracker` yet, the step says to update turns and
runs again at the next install. A failed write of the list fails the install step
and writes no marker. Taking `tracker` off the list sets only the line's place:
`moxi config set turns start.left_out --add tracker` leaves the line out of every
session, and turns' doctor names a module with a start row that is off the list.

## Address lookup

Away from your named places, Tracker shows your distance from the nearest one.
It can instead ask a map service for the address of a place where you stopped.
The lookup is off as shipped, and Tracker ships no key. To turn it on:

```sh
moxi config set tracker lookup.enabled true
moxi tracker lookup key
moxi tracker now --address
```

`moxi tracker lookup key` reads your key at your own terminal without showing
it. It takes no key from an option or a pipe, and no agent can give one. An
agent that needs it is told the command for you to run. Tracker keeps the key
in its private store for one provider and server. After you change
`lookup.provider` or `lookup.url`, run the command again. No setting, log,
error or command output shows the key. `moxi tracker lookup key --remove`
removes it.

The default provider is [Geoapify](https://www.geoapify.com/), with a free key
you make there. The other provider is `nominatim`. Set `lookup.url` to the
reverse lookup address of a Nominatim server you run, or of a LocationIQ
account, such as `https://us1.locationiq.com/v1/reverse`. The address must
start with `https://` unless the server runs on this computer. If your server
needs no key, run `moxi tracker lookup key --none`. Tracker was tried against
a stand-in for each provider and not against LocationIQ itself. Both providers
answer from [OpenStreetMap](https://www.openstreetmap.org/copyright) and other
open data. Each address comes with its source's credit, in the text and as the
`credit` field in `--json`.

Tracker looks an address up only when you ask with `--address`, and only for
the newest usable fix when that fix shows a stop. You are away from every named
place, driving is a current no, and an earlier fix at least `lookup.stop_s`
seconds before lies within 100 m, as does every fix between them. Otherwise the
line says why there is no address, such as `no second fix yet`, `still moving`
or `driving unknown`. A phone that reports only on large movements may never
send two fixes at one stop. Have it also report on a timer if you want
addresses. `moxi tracker history --address` shows the stored address of each
past stop. Add `--lookup` to ask about up to 50 stops that have none.

One request carries the fix's latitude and longitude, rounded to 5 decimals,
and your key. It names Tracker and its version, and sends no name, time,
sender or history. The map service sees those coordinates, your key and your
computer's network address, and keeps them by its own rules. An agent that
asks with `--address` reads a street address and often a shop's name. Its
transcript then holds them, and they travel the same ways as a place name.

Tracker stores each answer with the point it was asked for and uses it again
for a fix within 30 m, for 180 days when it names a place and 30 days when it
does not. `moxi tracker lookup list` shows the stored answers.
`moxi tracker lookup remove ID` or `--all` removes them, at your own terminal
or after your approval. Removing reports leaves them. One request waits at
most 3 seconds. Tracker makes at most one request a second and
`lookup.daily_max` in any 24 hours, and counts failed requests too. After a failed
request it waits 10 minutes before the next. In each of these cases the place
reads as it does without the lookup, with a few words on why.

Beside the address Tracker gives the name of a shop or place where the map
names one. It says `at` only when the map puts the place within 25 m of a fix
good to 50 m, and `near` with the distance otherwise. With Geoapify, when the
address has no name, a second request asks for named places within 150 m.
One at the same house number and street is `at`, one at another address is
`near`, and several at one address read as `one of several places there`.
Expect this much. Inside a big shop the map mostly names it. In its parking
lot only the second request can. In a mall you get the mall, not a shop. Small
shops and small towns are patchier than big chains. A name is the map's and
can be wrong or missing. The second request is untried against Geoapify
itself. It was built from Geoapify's documentation and tried against a
stand-in.
