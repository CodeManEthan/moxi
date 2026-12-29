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
The report listener and notifications are unavailable in this version.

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
