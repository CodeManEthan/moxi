# moxi-browsers

Browser profiles your agents may use: register them, open them, and have your rules checked

This version registers the module with Moxi, declares its settings and checks them,
defines the records the module keeps, works out the account's folders, finds the agent
session above the process that asks, keeps each profile's state (its mutex and open
record, its holds and the audit), has the gate a person act will go through, and makes
the separate display an agent's browser runs on. Its command, `moxi browsers`,
registers, lists, shows, retires and clears profiles, opens and closes them, and reads and
repairs the audit, records the networks agents may use, watches an agent's pages and
writes the command shims. The person can open a profile on their own screen, and an
agent can open one once the person has set it up (see Letting agents open a profile).

## Letting agents open a profile

Nothing ships on: an agent's open is refused until you take these steps, in this order,
each at your own terminal (over SSH too).

1. `moxi browsers add NAME --dir DIR --engine chrome --site HOST...` registers a store
   as a profile and records this computer in its `machines`.
2. `moxi browsers open NAME URL --person` opens it on your own screen, where you sign in
   by hand; or leave it signed out.
3. To let only some agents open it, name them in its `agents` list in browsers' config
   file, under `[profiles.NAME]`: `agents = ["writer"]`. Each is a comms name, written as
   comms writes it (`writer`, or `writer@project` for a project's name). List names you
   chose: an automatic one such as `agent-7` lasts only as long as its session. Left
   empty, any agent may open it (see Settings).
4. `moxi browsers record-network NAME --label LABEL` on each network agents may use it
   on (see Networks). A profile whose sites are all on this computer needs none.
5. `moxi config set browsers guard.profile_open true` turns the profile-open guard on;
   it needs turns. A Claude Code session started or cleared after that is covered (see
   The profile-open guard).
6. A separate display: on Linux install Xvfb from your system's packages; Windows needs
   nothing more; macOS has none in this version (see Displays).
7. Optionally, `moxi browsers shim` and the PATH line it prints (see The PATH shims).

`moxi doctor browsers` shows, in its open and network rows, what is still missing and
the command for each.

## Commands

| Command | Who | What |
|---|---|---|
| `add NAME --dir DIR --engine chrome\|chromium --site HOST... [--brand B]` | the person | Registers a store as a profile, once it passes the copy checks; records this computer's id in the profile's `machines`. |
| `list` | anyone | The profiles: engine, brand, sites, hold, open and last open. |
| `show NAME [--machine-id]` | anyone | One profile, with the accounts read live from its store and its copy checks. `--machine-id` prints this computer's id alone. |
| `retire NAME` | the person | Stops the profile's use; its store is left as it is. |
| `open NAME URL` | an agent session | Opens the profile's browser for the session, on a display of its own, with its pages watched, and prints its DevTools endpoint. Refused, naming each missing piece, until the person has set it up (see Letting agents open a profile). |
| `open NAME URL --person` | the person | Opens the profile's browser on your own screen, to sign in by hand. |
| `close NAME` | the open's own session, or the person | Ends the profile's browser and releases it. |
| `clear NAME [--signed-in-by-hand]` | the person | Lifts the profile's holds; with the flag, also accepts the accounts the copy check found in your own stores, as ones you signed in to by hand. |
| `audit [NAME] [--since TIME] [--json]` | anyone | The audit's lines, times in your time settings; `--json` keeps them in UTC. |
| `record-network NAME --label LABEL` | the person | Lets agents open the profile on the network this computer is on now, by its router. Run it once on each network. |
| `repair-audit` | the person | Keeps a damaged audit and any damaged hold file, starts a new audit and holds every registered profile for review. |
| `shim` | the person | Writes the PATH shims and prints the line that puts their folder first on PATH (see below). |

Each act of the person's also takes `--request ID`: an agent's run of it asks the person,
and runs it again with the request's id after their yes (see An agent's request).

A profile is never a copy of a signed-in store: you sign in to it by hand inside that
profile, or it stays signed out. `add` and `show` read the store's own files, never its
cookie or login databases, and refuse when:

- the store holds more than one user folder, or one other than `Default` (the browser's
  `System Profile` and `Guest Profile` folders don't count);
- an account signed in there is also signed in to one of your own stores (Chrome's and
  Chromium's usual ones under your home, or on Windows under your Local AppData), unless
  you accepted it with `clear NAME --signed-in-by-hand`;
- an account signed in there is also signed in to another profile's store;
- its `Local State` or `Default/Preferences` is missing or not whole. A new, empty store
  may be registered; open it yourself once and sign in by hand before agents use it.

The browser's binary is the path `engines.<engine>.path` names, or the first of its usual
install places; it is never looked up on the PATH.

## Folders

browsers keeps its config, state and data in the account's default folders, worked out
from the account itself: on Linux and macOS from its home in the system's user database,
on Windows from the AppData folders the shell gives it. No variable, working folder or
flag moves them.

| | Linux and macOS | Windows |
|---|---|---|
| config file | `~/.config/moxi/browsers/config.toml` | `<Roaming>\moxi\config\browsers\config.toml` |
| state | `~/.local/state/moxi/browsers` | `<Local>\moxi\state\browsers` |
| data | `~/.local/share/moxi/browsers` | `<Local>\moxi\data\browsers` |

`<Roaming>` and `<Local>` are the account's Roaming and Local AppData folders.

So every process of one account meets one registry and one state. browsers works the
three folders out a second time from the environment of the process that asks, and
refuses to act while one of them is somewhere else. The refusal is one line: which folder,
where the environment places it, where it must be, and the names of the folder variables
that are set (`MOXI_HOME`, the `MOXI_BROWSERS_` folder variables, `HOME` and the
`XDG_CONFIG_HOME`, `XDG_STATE_HOME` and `XDG_DATA_HOME` variables on Linux and macOS, the
AppData overrides on Windows). A variable that is set and still places a folder where the
account's default is, or that moves none of the three, changes nothing. Folders compare as
the system does: a link to the same folder is the same folder, and on Windows and macOS so
is one in other letter case.

That has a cost: if you moved Moxi's or the XDG folders on purpose, you can't use browsers
in this version. Taking the variable away moves no data: what browsers' config, state and
data folders held under the moved place stays there, and browsers reads the default
folders above.

## Callers

browsers asks turns, its optional link, for the agent session above the process that asks:
the nearest session whose endpoint answers, walking up from the process. Without turns,
with a turns too old to ask, when the lookup fails, or when no session answers (a process
detached from its session's processes among them), the caller is unplaced, and it counts
as an agent with no session. No session found is not proof that a person asked.

An agent's open record and its audit lines carry its comms name, which comms proves for
the session that holds it. Without comms, or with no answer within 3 seconds, the name
is `unknown`. A profile's `agents` list is matched against that proven name only, never
a name the session states; an `unknown` name matches no list.

## Person acts

Some acts are the person's alone: adding, retiring or clearing a profile, recording a
network, repairing the audit, opening a profile for the person, writing the command
shims, and closing a browser another session or the person has open. A person act needs
the person's approval of that one act with its exact arguments, and the person's own
command at their own terminal is that approval: it acts at once.

Their own terminal is the one Moxi's terminal test places: a terminal on both standard
streams, and no agent and nothing Moxi started above the command. That holds over SSH too
when the login has a terminal. A command typed inside an agent's own session, such as a
`!` command, is that agent's, and so is any command run below a session turns finds. Any
other caller counts as an agent, one Moxi can't place included: it is refused with exit 3,
nothing changes, and it prints the exact command for the person to run in a terminal
window they opened themselves. A person whose terminal Moxi can't place is told the same.
The printed command is for a POSIX shell on Linux and macOS and for PowerShell on Windows,
where it reads back the same in Windows PowerShell 5.1 and in PowerShell 7. One argument
reads back the same in PowerShell 7 only: one with a space after an odd number of double
quotes that each come right after a backslash.

### An agent's request

With the launcher installed (the `launcher` extra), and comms beside it, an agent's
person act asks you instead, through the launcher's shared approval, and changes nothing:

1. The agent runs the command, such as `moxi browsers clear NAME`. browsers checks its
   arguments, reads the state the act depends on and sends the request: what the act
   does, its command, that state, and the agent's session; the launcher adds who asks,
   from which folder and computer, the request's id and until when it waits. The command
   prints the id and that nothing has changed yet, and exits 75. When the same act is
   being asked for right now, it changes nothing, says to ask again in a minute, and
   exits 75. An act that is so already asks nothing.
2. You answer in one of the ways the launcher counts: a plain yes or no where the request
   reached you, or `moxi launcher answer ID yes` (or `no`) at your own terminal.
3. The agent runs the same command with `--request ID`. With no answer yet it exits 75.
   A no, a request not answered in time, a yes past its time (the launcher's
   `allow.wait_hours`), one used already, one for another act or other arguments, and an
   id that isn't a browsers request each exit 3 with that reason.
4. After your yes it takes the act's mutexes and reads the state again. When the act, its
   arguments or the state differ from what you were asked about, it exits 3 naming what
   differs and changes nothing; the agent asks again. Else the yes is used, once, and the
   act is done. A change refused before anything of it was written gives the yes back.

The state each request holds and each use compares:

| Act | State |
|---|---|
| `add` | the name is free; the store's folder, its engine, the accounts signed in there and the copy check's result; this computer's id |
| `retire` | the profile's config entry |
| `clear` | the ids of the holds that stand, the profile's config entry and the accounts signed in there; with `--signed-in-by-hand`, the accounts it accepts |
| `open --person` | the profile's config entry, and which open, if any, is live |
| `close` | which open is live, by its generation, and who has it |
| `record-network` | the router read now for each web route, and the profile's recorded networks |
| `repair-audit` | whether the audit is missing or damaged, the damaged file's digest, the registered profiles' names, and every profile whose hold file is damaged |
| `shim` | the shim folder, and the files there now |

An `open --person` you said yes to opens on your own screen and is yours: the agent gets
no DevTools endpoint for it, and the profile-open guard goes on refusing it an attach.
The audit line of an act done on your yes keeps the request's id, your words, where you
said them, who answered and when, and names the agent that asked; a request, a refusal
of one and a stale one are kept as refused lines.

Your own command at your own terminal is unchanged: it acts at once, asks nothing and
needs neither the launcher nor comms. A request waiting for the same act is then stale.
Without the launcher, with one too old to offer the approval calls, or with no door that
can tell you, nothing waits: an agent's person act is refused as above, with the reason.
`moxi doctor browsers`' requests row says whether an agent's request can reach you.

These checks run under your own account. They guide agents that aren't trying to get
around them, and they catch mistakes and crashes. They don't stop a program that sets out
to get past them: such a program can edit the files, pose as you at a terminal, or attach
to an open browser's debugging port.

While an agent's browser is open, its DevTools port is on this computer's loopback
address, and Chrome asks for no password there. On a computer other people have accounts
on, don't let agents open a signed-in profile. `moxi doctor browsers` gives a `warn` row when agents' opens are set
up and this computer has more than one person's account (on Linux, the passwd file's
accounts with a person's user id and a login shell; on macOS, the accounts from user id
501; on Windows, the profile list's people).

## Opening a profile

`open` refuses, changing nothing, unless every check passes: the caller (an agent's
session that turns finds, or for `--person` your approval), a profile that is registered,
not retired and not held, for an agent its comms name on the profile's `agents` list when
the list names any, for an agent this computer among the profile's `machines`, a
URL on one of the profile's sites that is no page of the deny list (lifted for
`--person`) or the challenge list, a store that passes the copy checks, `extra_args`
browsers passes, and a binary it finds. An agent's open also waits out the profile's
least gap since its last open, up to 60 seconds, and refuses a longer one; after a
restart, or with no record of the last open, it waits the whole gap. Your own open
waits for no gap.

An agent's open also needs this computer on one of the profile's networks (see
Networks), the profile-open guard on and covering its session (see The profile-open
guard), and a separate display (none on macOS). Its refusal names each that is missing,
and the command you run to open the profile yourself.

An agent's first open of a profile whose store is signed in pins the store's accounts.
Each later agent open, and turns' `stop` of a session with the profile open, compares
the store's accounts with the pins: an account they don't name, added or put in place of
one, holds the profile, and closes a browser it has open. An account signed out holds
nothing. `stop` gives up the check after half a second when the profile's mutex is busy
and leaves it for the next open; it never closes a healthy browser for anything else.
A clear of that hold first shows the accounts signed in to the store and pins those, the
ones your yes covers. A store folder that is missing or empty shows "no account", and
the clear pins none, so any account signed in later holds the profile again. A store
that can't be read refuses the clear before it asks for your yes, with exit 3, naming
the file: run the clear again once it can be read. A held profile opens for no one, you
included, so a store that stays unreadable is retired (`moxi browsers retire NAME`) and
a new profile added. When, by the time of your yes, the store holds other accounts, or
can't be read, the clear is refused with exit 3, saying what differs, and nothing is
cleared or pinned. Pins that can't be read refuse an agent's open.

The browser is started as the binary itself, never through a driver, with browsers' own
switches only: the store and its one `Default` profile folder, no first-run or
default-browser prompt, the automation feature off (`--enable-automation` is never
passed), the profile's `password_store` on Linux, its `extra_args` and the URL. An
agent's open adds a debugging port the browser picks, which is its endpoint; yours
passes none. An agent's browser starts on a blank page and loads the URL only once the
watch of its pages is on (see The watch of an agent's pages). A `--password-store` in
`extra_args` is refused when it differs from the profile's `password_store`, or is
`basic` for a signed-in store whose `password_store` isn't. The browser gets no proxy
variable, and an agent's browser no display variable of whoever ran the command. An
agent's browser also starts with `--no-proxy-server`, so it uses no proxy, the one your
system's settings name included (see Networks); yours keeps your system's proxy.

Each open has a small process of its own that starts the browser and stays with it, so
the browser outlives the command. It closes the browser, and releases the profile with
a `close` line, when the browser ends, when an agent's display stops or its session's
process ends. When an agent's session ends, turns tells browsers, which closes that
session's browser. A command or process that dies partway leaves an open record the next
open recovers; no browser runs that no record names. A second open in the same agent
session reuses its browser. `close` ends the browser and releases the profile; closing
one another session or you have open is your act. `repair-audit` closes every agent's
browser before it repairs.

## Settings

Set them with `moxi config set browsers KEY VALUE`, or edit browsers' config file by hand;
`moxi config browsers check` reads the file as browsers does. Every key is read at each use.

- `guard.profile_open` (off): the switch of the profile-open guard, which turns enforces.
- `notify.to`: the comms name a hold on a profile is sent to; empty sends nothing. Once a
  hold is written, browsers sends one notice through comms under its own name,
  `browsers`, naming the reason and the clear command. Without comms nothing is sent,
  and a send that fails changes nothing.
- `deny.urls` and `challenge.urls`: URL patterns added to the built-in lists of pages
  agents may not open and of challenge pages. Config adds to those lists; it can't
  shorten them.
- `pace.min_gap_s` (20) and `pace.navigations_max` (60): the least gap between two opens
  or navigations of one profile, and the most top-level navigations in one session's
  hold of it.
- `doctor.scan_dirs`: more folders the doctor searches for browser stores.
- `[engines.<engine>]`, `chrome` or `chromium`: `path`, the browser binary, when it is not
  in its usual place.
- `[profiles.<name>]`, one table per profile: `engine`, `dir` (the store folder),
  `brand`, `sites`, `agents`, `machines`, `networks`, `password_store`, `extra_args`,
  `note`, `min_gap_s`, `navigations_max` and `retired`. `agents` names the comms names
  that may open the profile; an agent's open is refused, with a refused `open` line in
  the audit, unless the name comms proves for its session is one of them. Empty, any
  agent may. Your own open (`--person`) isn't held to it. `networks` holds the routers
  `record-network` recorded, each `{ label, link, routers, at }`: the label you gave, the
  router's link address, its IP addresses and when it was recorded.

The check refuses a profile with no site, an unknown engine, a store folder shared with
another profile or inside another's, and an `extra_args` entry browsers never passes:

- a switch that announces automation or hides the window: `--enable-automation`,
  `--headless`
- one that sets how the browser is debugged: `--remote-debugging-address`,
  `--remote-debugging-pipe`, `--remote-debugging-port`
- one that changes the store or its keychain: `--user-data-dir`, `--profile-directory`,
  `--use-mock-keychain`
- one that changes where its traffic goes: `--proxy-server`, `--proxy-pac-url`,
  `--proxy-auto-detect`, `--host-resolver-rules`
- one that opens a page: `--app`, and any entry that isn't a switch, such as an address

A switch is refused in any spelling the browser reads.

## The watch of an agent's pages

Before an agent's browser is answered ready, browsers attaches to its DevTools endpoint
and holds every page the browser asks for until it is judged: the first page and every
later one, in every tab, popup, browser context and frame, a tab a driver opens
included, and a driver's own interception doesn't get ahead of it. Only documents are
judged, never scripts or images. The deny and challenge lists count for the page and
every frame in it; the profile's sites count for the page only, since ordinary pages
embed other sites. Each step of a redirect is judged, and the steps count as one
navigation.

- A challenge page fails, holds the profile and closes the browser.
- A denied page, or a page outside the profile's sites, fails with a refused `navigate`
  line in the audit; the browser stays.
- A page past the profile's `navigations_max` in this open is refused.
- A page inside the profile's least gap waits for it, up to 60 seconds, on the same clock
  `open` uses; a longer wait is refused.
- Every allowed page gets a `navigate` line.

An address that changes with no request, such as a history change in the page or a page
shown again from the back/forward cache, is judged when the browser reports it: a denied
one sends its tab to a blank page, after it was drawn for a moment. A watch that loses
the browser, or a browser that refuses it, closes the browser. The watch can't tell
which DevTools client asked for a page, nor see a challenge drawn in a page with no
address of its own. Your own open is not watched.

## Networks

Agents open a profile only on a network you recorded for it. On any other network an
agent can't open it, and a browser an agent has open closes. A profile with no recorded
network has no agent's open. Your own `open --person` is never checked.

`moxi browsers record-network NAME --label LABEL` records the network this computer is on
now: for each address family, IPv4 and IPv6, it reads the web route, the route this
computer's own table picks for traffic to the Internet (the default route, or what a VPN
put in its place), and records its router by the router's link address, the router's own
hardware address, not your adapter's. It takes no router or address from you. Run it once
on each network, for as many as you like; a replaced router is recorded the same way. It
is your act: at your own terminal, over SSH too when the login has a terminal. On a Mac or
a Windows computer you reach only over SSH without such a terminal, the router can't be
recorded, as the command takes no router from elsewhere.

What counts:

- Cable and Wi-Fi through one router are one network: switching between them doesn't
  close a browser. A moment with no web route at all, as while one hands over to the
  other, is let pass for 10 seconds.
- Routes that don't carry web traffic, such as Tailscale's own or Docker's, don't count.
  A family with no web route isn't checked.
- A VPN that carries the web traffic is a network of its own, and can be recorded when its
  route has a router with a link address. A full-tunnel VPN or an exit node usually has
  none: it can't be recorded, and while it is on agents can't open a profile.
- A profile whose sites are all on this computer (`localhost`, 127.0.0.0/8) needs no
  network: neither an agent's open nor the watch checks it. A profile with any other site
  is checked, also for an open at `localhost`, since the browser can go on to its other
  sites between two checks; record the network, or give such work a profile whose sites
  are all on this computer. A destination on your local network, such as a dev server at
  192.168.1.50, has no router of its own, so the web route's router is checked for it as
  for any other.
- A router missing from the neighbour table, or stale there, is asked for its address (one
  empty UDP datagram to its discard port) before an open is refused. The doctor sends
  nothing and reads the table as it is.

Routes are read from the system: netlink on Linux, a routing socket on macOS, the IP
Helper functions on Windows. No outside service is asked. The check can't tell a network
made to look like one you recorded, and it says nothing of where the traffic leaves for
the Internet.

An agent's browser uses no proxy, so its traffic takes the route the check reads: it starts
with `--no-proxy-server`, which also turns off the proxy your system's settings name
(GNOME, Windows Internet settings, macOS). On a network you can leave only through a
proxy, an agent's pages then don't load. Two things win over the switch: a proxy set by a
managed Chrome policy (`ProxySettings`, or the older `ProxyMode`; Chrome's policy text
says it then ignores the command line's proxy options), and one an extension in the
profile sets through `chrome.proxy`, as Chromium ranks an extension's settings above the
command line's. Neither is read or refused.

## Records

An open's record holds its generation, its phase (opening, live or closing), the
processes it started, who owns it and its display. An audit line holds when, who, the
session and harness, the profile, the URL, the act, what came of it and the computer. A
person act's line also keeps the approval: the command and the terminal it was typed at,
or the request, the person's words, where they said them, who answered and when. A
record that doesn't hold to its shape is refused, never taken as a good one.

## State

browsers' state folder holds the audit, the accounts you accepted as signed in by hand,
each profile's pinned accounts, each profile's hold file, mutex and open record,
the damaged files a repair kept, the record of a repair owed or unfinished, and a private
folder for each separate display. Every change
to a profile's state happens under that profile's mutex, and the audit's mutex is taken
after it. A mutex held past 10 seconds refuses, naming the process that holds it.

A profile's open record names the processes of its open and who owns it. An open left
behind is recovered before the next one: busy while its owner lives, ended where its
recorded processes still run, and refused while any process uses the store outside Moxi
or the browser's own lock can't be explained (another computer's, one of no known shape,
or a process that can't be read). A stale lock of the browser's, left by a crash, is
removed; what its links point to is not.

A hold shuts a profile until the person clears it. It is kept twice, as a line of the
audit and in the profile's hold file, and stands while either names it and no clear does,
so a crash or a deleted file never opens a held profile. A clear names exactly the holds
that stand. A hold file that can't be read keeps its profile shut, and nothing writes
over it: `moxi browsers repair-audit` keeps it under a new name and holds that profile
until the person clears it.

The audit is one line per act: when, who, the session and harness, the profile, the URL,
the act, what came of it and the computer, with a person act's approval. A missing or
damaged audit refuses every open, and nothing deletes it. `moxi browsers repair-audit` is
the person's way out: it keeps the damaged file under a new name, starts a new audit and
holds every registered profile until each is cleared. A repair that stops partway keeps
the opens refused, and the next one finishes it. A state folder this account can't write
needs its access restored first.

The deny list holds sign-in, mail, recovery, password and account-security pages agents
never open; the challenge list holds captchas and verify-it's-you pages, which hold the
profile. A pattern is `[host][/path][?key]`: a host covers its subdomains and a path is a
prefix. `deny.urls` and `challenge.urls` add to the built-in lists.

An address is judged only when it reads one way, as the browser reads it. `open`
refuses, for you as for an agent, an http or https address with a space, a control
character or a backslash in it, a user part before the host, no `//` and host after the
scheme, or a host that isn't plain letters, digits, dots and hyphens; and the deny list
names such an address too. A path's `.` and `..` segments, `%2e` among them, are
resolved before the lists compare it.

## The profile-open guard

The profile-open guard is a guard of turns', `browsers.profile-open`. turns judges an
agent's tool calls with it before they run: Claude Code's Bash, Write, Edit, MultiEdit
and NotebookEdit, Codex's shell call and patches, Grok's run_terminal_command, monitor,
write and search_replace, Muse's bash, monitor, powershell, write_file and edit_file and
the text its bash_input and powershell_input type into a running shell, OpenCode's bash,
write and edit, Pi's bash, powershell, write and edit, and each one's MCP
`browser_navigate` and `browser_tabs` (Grok's through its use_tool), a subagent's calls
as well as the main agent's. Muse's bash, bash_input and monitor are read as `sh` and
its powershell and powershell_input as PowerShell on every system, in the folder a bash
call's `workdir` names. It ships off. You turn it on with
`moxi config set browsers guard.profile_open true`, or by naming it on turns'
`guards.run`. It needs turns.

What it refuses, saying why:

- a change to browsers' config file, state folder or data folder: a write, a write
  redirect, `sed -i`, a removal or move, or any program but a known reader given one of
  their paths. Reading them is fine. So is `moxi config set browsers ...` refused; your
  own `moxi browsers` commands pass to the command, whose own checks decide.
- a recursive removal, a mirror (`rsync --delete`, `robocopy /MIR`), a move, or a copy
  whose destination reaches those folders from a folder above them. A copy whose source
  gives no name (`src/`, `src/.`, a glob) reaches the whole destination. `find ... -delete`,
  `find ... -exec rm` and `find ... | xargs rm` are refused unless their name filters can't
  match a protected file in any protected folder below the search. `find` reads from left
  to right, so a filter after `-delete` or `-exec rm` filters nothing. The guard reads up
  to 200,000 names of those folders in one call, for up to a second; a store too large for
  that is refused, and the search should leave it out. `find ... | tee list | xargs rm`
  is judged by its `find`.
- in a call too long to check whole, a removal, move, copy or write redirect whose word
  only running it can place (a variable, a substitution, a relative path after `cd`),
  and an `xargs` removal. Run such a call in parts.
- a browser started on a registered profile's store, or on an engine's own store when a
  profile registers it (a plain `google-chrome` too; `--version` and `--help` pass), and a
  driver (`playwright-cli`, `npx playwright`) whose arguments
  or config file name one; an attach to a registered browser's debugging port that
  another session or you hold.
- a copy or archive of a registered store, your own store of each browser, or a
  signed-in store no profile registers.
- a held browser's navigation (`playwright-cli goto`) to a page on the deny or challenge
  list or outside its profile's sites.
- inline code (`python -c`, `node -e`, `perl -e`, `ruby -e`) whose text names a protected
  path, and a `moxi browsers` command run behind a loader variable or a namespace wrapper.
- on Antigravity: `run_command`, and the text `manage_task` types into a shell already
  running (`send_input`), each read as a shell command (in PowerShell's form too on
  Windows); a `run_workflow` whose script, given in the call or read from the file it
  names, or one of whose arguments names a protected path, and one whose script file it
  can't read or is over 256 KiB; `edit_file` and `write_file` into protected places; and
  `call_mcp_tool`, whose server and tool are read from its input, with `Arguments` given
  as an object or as a JSON string holding one (a navigation on a profile's server whose
  `Arguments` is neither is refused).
- on Antigravity, the agents a `run_workflow` script starts with `agent()`, awaited or
  called, in the `inherit` or `branch` workspace: agy runs Moxi's hook for each of their
  tool calls, and the guard judges them as the main agent's. This was run with agy 1.6.1
  offline through turns' host, a refused and an allowed `run_command` and `write_file`
  side by side, and the same for `invoke_subagent` in each `Workspace`. A workflow agent
  in the `share` workspace never starts there: agy can't share the folder Moxi's hook
  comes in by, so the workflow fails. A script's `call_tool` is not defined in 1.6.1;
  agy's guide says a pre-tool hook can deny its calls, which is read, not tried.

Unrelated work passes: throwaway browsers and ports, the same words in `rg` or a commit
message, work in your home folder, and programs that only name a folder above.

What it misses: a value set by an earlier shell call; a substitution's output; `eval`,
`iex`, aliases and functions; scripts on disk and native programs; a link made and used
in one command; unknown programs given only a folder above; archives unpacked above the
state folder (`tar xf b.tar -C ~`); a word it can't resolve at all; the names `xargs`
reads from a file (`xargs -a list rm`, `xargs rm < list`); an MCP navigation
whose server no profile is associated with (nothing records that association yet); text
typed into a program a Codex shell let open; a command Muse's bash_input or
powershell_input types in parts, since each part is judged by itself; text typed into a
running Antigravity shell in pieces, since each `send_input` is judged alone and a line
split across two passes; what a `run_workflow` script does that its text doesn't name, a
library workflow it imports, and a script file changed after the check; calls that bypass
turns; and any call it
can't check, which turns lets run with a line saying so. Code loaded before
`moxi browsers` runs its checks also gets past: the loader variables `PYTHONPATH`,
`PYTHONHOME`, `PYTHONSTARTUP`, `PYTHONUSERBASE`, `LD_PRELOAD`, `LD_LIBRARY_PATH` and
`DYLD_*`, and the namespace wrappers `bwrap`, `unshare`, `nsenter` and `firejail`. The
guard refuses the visible `moxi browsers` call made that way, but can't undo code loaded
another way before the command starts.

An agent may open a profile only from a session the guard covers: Claude Code (a session
started or cleared after the guard came on), Codex where Moxi's launcher started it, so
that typing into its running shell isn't a way round, OpenCode, Pi, and Antigravity
where turns says the session runs the guard: Moxi's hook was heard from that session and
agy is the version turns read its tools from (1.6.1). agy falls back to its own asks
without a word when the hook is lost, so an answer turns can't give refuses. Antigravity
was shown with agy itself on Linux only; on macOS and Windows only Moxi's side, with a
stand-in for agy, is tested. A Grok session is refused, saying what is missing. Its
calls reach the guard through turns' Grok hook, which must be in place and name the
guard's tools (`moxi install turns` places it again), Grok must list that hook, and Grok
must be the version turns has tested. With all three, it is still refused: Grok's model
list, which its server sends, can give the model another set of tools whose names and
fields the guard doesn't read, a Grok build may run its tools through a daemon of its
own, and nothing yet reads which toolset and which route a session runs. A Muse session
is refused too, saying what is missing: its calls reach the guard only through the hooks
Moxi's ACP host places when it starts the session, and turns says which guards such a
session runs once Moxi's hook is heard from it, but nothing reads which Muse version it
is, so browsers can't tell its tool names are the ones turns tested. A Muse in a
terminal window, or one Moxi didn't start, has no hooks at its tool calls. `moxi doctor
browsers` shows the guard's row: off, on with what it covers, or failing when turns isn't
there or can't load it.

## The PATH shims

`moxi browsers shim` writes small files named `playwright-cli`, `chrome`, `chromium`,
`chromium-browser`, `google-chrome` and `google-chrome-stable` into the `shims` folder of
browsers' data folder, one for each of those programs that is on your PATH now. A program
that isn't there gets none, so no shim claims a browser you don't have; one you install
later needs `moxi browsers shim` again. The command says what it wrote and what it left
out, and prints the line that puts the folder first on PATH: for your shell's profile on
Linux and macOS, and on Windows for PowerShell's `$PROFILE` or your user PATH. On
Windows the user PATH comes after the machine PATH, so a program on the machine PATH still
comes before the shims, and `moxi doctor browsers` shows it. It edits no profile file and
no PATH itself. It is a person act; an agent's call changes nothing.

Each shim runs the browser's own program, found in the folders PATH names past the shim
folder, and never in the current folder unless PATH names it, after the
guard's own launch and driver rules judge the run: a launch of a registered profile's
store, its default store, or a debugging port another session holds, and a driver whose
words, `PLAYWRIGHT_MCP_USER_DATA_DIR`, `PLAYWRIGHT_MCP_CDP_ENDPOINT`,
`PLAYWRIGHT_MCP_CONFIG` or config file (`--config`, `.playwright/cli.config.json` in the
working folder or in your home) names one, are refused with exit 3, naming
`moxi browsers open NAME URL` (`--person` for you). It judges everyone, you too, since a
store opened past the verb breaks the one-session rule, and it works whether the guard is
on or not. When it can't check, say because the config doesn't read, it says so in one
line and runs the program. A program that has gone since exits 127. On Linux and macOS
the shim becomes the program, so its pid, terminal and signals stay; on Windows it waits
for it and passes its exit code on. `moxi browsers open` never runs a shim: it starts the
browser by its absolute path. `moxi doctor browsers` shows whether the shims are first on
PATH.

On Linux and macOS each shim is a small `sh` script. On Windows it is a copy of the
`moxi-browsers-shim.exe` launcher that comes with browsers, named `chrome.exe` and so on:
`cmd`, Windows PowerShell and PowerShell 7 hand it the words as they hand them to any
program, and no shell reads them again on the way, so an address with `&` or `%` arrives
as typed. A real program that is a `.cmd`, as npm's `playwright-cli` is, gets each word
in double quotes through `cmd.exe`, so that it receives the words the shim got. Ctrl+C
reaches the program, and its exit code comes back.

**What the shims miss.** A program run by its full path, or under another name, reaches
none: they are a speed bump, not a wall. A batch file of the real program's own that uses
a word outside `%*` may read it again, as it would without the shim.

## Displays

An agent's browser runs headed, never headless, and never on your own screen: it gets a
display of its own, made for one open and ended with it. If this system can't make one,
an agent's open is refused, saying what is missing; nothing falls back to headless, to a
minimized or moved window, or to your screen.

- Linux: an X virtual framebuffer (Xvfb) of the open's own, found at one of its usual
  places (`/usr/bin/Xvfb` first), never on the PATH. Only a program holding the display's
  private key, kept in the open's folder under browsers' state folder, may use it, and
  the display your own session names (`DISPLAY`, `WAYLAND_DISPLAY`) is never read. With
  no Xvfb, install it from your system's packages.
- Windows: a desktop of the open's own in your session, which is never switched to, so
  its windows never show on your screen.
- macOS: none in this version. An agent's open is refused: "agent open refused: no
  separate headed display provider is available on macOS".

A display and what runs on it end when the process that made it ends, however it ends.
A display left behind by a crash is ended by its recorded process, never by its name.

`moxi doctor browsers` shows each registered profile's store, binary and copy checks,
signed-in stores beside your own or in `doctor.scan_dirs` that no profile registers, the
holds waiting for the person, live and stale opens,
whether the audit reads whole and in line with the holds, naming the command to run,
whether an agent's request for a person act can reach you (the launcher with its approval
calls, and comms), and
whether a separate display can be made here, with each one in use, whether an agent's
open may go ahead or what this computer still lacks for it, with the command for each
(the profile-open guard off among them), whether other people have accounts on this
computer while agents' opens are set up, whether
this computer is among each profile's machines and on one of its networks now, and any folder this process's environment moves. The holds and audit rows name both ways to act
while an agent's request can reach you: your own terminal, or an agent's request and your
yes. While it can't, and you can't reach a terminal of your own on this computer, a shut
profile stays shut until you can.

What these checks are for: they run under your own account, guide agents that aren't
trying to get around them, and catch mistakes and crashes. They don't stop a program set
on getting past them, which can edit the files.
