# moxi-connector

The public MCP door for chat apps. Claude, ChatGPT, Gemini, Grok Bot, Muse and other chat
apps can add a custom connector: an MCP server on the internet that the app's vendor's
cloud calls. This module is that server. It owns the listener, the OAuth sign-in, bearer
keys for apps that send a header instead, the public address, the call log, and the
entry-point group `moxi.connector.providers` through which other Moxi modules give it
tools. On its own it serves no tools; comms, installed with its `connector` extra, gives
it four (`agents`, `send`, `check_messages` and `send_and_wait`).

It is off until you turn it on, and only you can let an app in: each sign-in needs a
one-time code minted at your own terminal, and each key is minted there too.

## Commands

- `moxi connector enable` turns it on and prints the next steps. When its server doesn't
  answer within 5 s and its unit isn't running, `enable` starts it again once; when the
  unit runs, or its state can't be read, it prints `The connector's server is still
  starting.` to stderr and waits until 30 s have passed, then starts a server that still
  doesn't answer again as hung. It asks once more right before a restart, and waits up to
  30 s for a server it started again, printing `The connector's server was started
  again.` first; a server that still doesn't answer ends it in exit 1 with what the
  restart said and `moxi doctor connector`.
  A server that answers is left alone, so `enable` is also the fix the doctor gives for a
  server that is down. `moxi connector disable` revokes every grant, then turns it off;
  the tunnel entry stays until you remove it.
- `moxi connector status [--json]` shows the URL to paste into an assistant app, the line
  for its instructions while `startup` is served ("Using it from an assistant app" below), the
  ports, the process, each provider with its tools, the grants, the last call and every
  warning.
- `moxi connector code [--label NAME] [--identity NAME]` mints a one-time sign-in code. It
  works once, for 5 minutes. See "Signing in" below.
- `moxi connector key [--label NAME] --identity NAME` mints a bearer key for an app that
  sends a header instead of signing in. See "Keys" below.
- `moxi connector grants [--json]` lists the sign-ins and keys it keeps, each with its
  kind (`sign-in` or `key`), the app whose callback list admitted it and the identity it
  acts as. `moxi connector revoke <id>` revokes one; `moxi connector revoke --all` revokes
  every one and forgets every client, so each app needs the connector added again.
- `moxi connector check` probes the public address the way the apps reach it. It is the
  one command here that uses the network, and runs only when you type it.
- `moxi connector log [--days N] [--json]` prints the call log. It is a file per UTC
  day under the connector's state folder, 30 days kept; the oldest are deleted at start
  and at each UTC midnight. Readers close files after each read so pruning can delete
  them. The `ui` extra's page server opens today's and yesterday's UTC files on each
  refresh and reopens older files when their listed size or modification time changes.

Its settings are `enabled`, `port` (the loopback port, 8452 by default), `public_url`,
`callbacks.chatgpt`, `callbacks.claude`, `callbacks.gemini`, `callbacks.grok`,
`redirect_uris`, `refresh_days`, `tools.withheld`, `facilitate.reminder`,
`startup.instructions.enabled` and `startup.instructions.directory`; `moxi config
connector` shows them.

`tools.withheld` lists tools the door serves to no sign-in or key, whichever module gives
them: the app doesn't see them in the tool list, and a call to one answers that no such
tool exists. `moxi connector status` and the doctor name each one. The connector reads the
list when it starts, so restart its server unit after a change; on Linux:

```sh
systemctl --user restart moxi-connector-server
```

That keeps every sign-in. Don't use `moxi connector disable` and `enable` for it:
`disable` revokes every grant, so every app is signed out and each needs a fresh code
(or key) to come back. A stop revokes only when it reads the switch as off. A config file
it can't read (a missing quote, an unknown key, a wrong type, a file it may not open)
keeps every sign-in, and the log says why. The connector then refuses to start until the
file reads again, and `moxi doctor connector` names the file and what is wrong with it.

A stop first gives tool calls already in flight 5 seconds to finish. It then cuts the
rest and gives each caller a `restarting` answer before the listener stops. A provider
using interface 7 can make that answer exact with `ctx.tracks()` and `ctx.did(...)`: it
names work already done so the app does not repeat it. An untracked tool that writes is
reported as possibly partly done. A tool call that arrives during the drain is refused
before the tool runs and told to try again in a few seconds.

## Setting it up

1. `moxi connector enable`.
2. Give it a public address. With the tunnel module, `moxi tunnel add connector/mcp`;
   without it, set `public_url` to an HTTPS address you forward to the loopback port
   yourself. Use port 443: Claude's connector service has so far been seen reaching only
   that port, and no app documents another. That is an observation, not a documented
   guarantee.
3. `moxi connector check`.
4. `moxi connector status` prints the URL. Add it to the app as a custom connector: in
   Claude, open Settings, Connectors, Add custom connector, and paste it. "Apps" below
   says where each other app takes it.

## Apps

What each app is known to need. "Unproven" marks what no vendor page settles yet; the
call log (`moxi connector log`) shows what an app actually sent.

| app | how it gets in | list or key | acts as | unproven |
|---|---|---|---|---|
| Claude (web, desktop, phone, voice) | sign-in with a code | `callbacks.claude` | the default identity | nothing |
| [ChatGPT](https://help.openai.com/en/articles/12584461-developer-mode-and-full-mcp-connectors-in-chatgpt) | sign-in with a code; asks for `offline_access` | `callbacks.chatgpt` | `chatgpt-app` | a sign-in end to end; whether your plan lets it call tools that aren't read-only |
| [Gemini](https://support.google.com/gemini/answer/17209137) | sign-in with a code | `callbacks.gemini` (two prefix entries) | `gemini-app` | a sign-in end to end; whether it asks before every tool call |
| [Grok Bot](https://docs.x.ai/grok-bot/computer-and-apps) | sign-in with a code, or a key in its header field | `callbacks.grok`, or a key | `grok-app`, or the key's identity | whether Cursor's backend finishes the sign-in on the https callbacks it registers |
| [Grok on grok.com](https://docs.x.ai/grok/connectors) | sign-in (inferred) | none ships: add its callback to `redirect_uris` | `other-app` | its callback and the whole sign-in |
| [Muse](https://www.meta.com/help/superintelligence/1687253048996149/) | a key, given when Muse builds a custom connector | a key | the key's identity | all of it: Meta publishes no details |
| any other app | sign-in with a code | `redirect_uris` | `other-app` | |

**Gemini.** Google's [Connected Apps Policy](https://developers.google.com/connected-apps/connected-apps-policy)
forbids agent-to-agent relay for apps registered with Google, and comms' tools are such a
relay, so Moxi is not a registered Gemini app. A custom app you add to your own Gemini is
your own use of your own server. A Gemini sign-in's refresh token doesn't rotate, as
Google asks; [`docs/security.md`](https://github.com/CodeManEthan/moxi/blob/moxi-connector-v0.1.3/packages/connector/docs/security.md)
says what that costs.

## The page

With the `ui` extra (`moxi-ui`, the browser UI shell), the connector has a page in the
shell, at `/m/connector/`, listed among the setup pages after Services. It says whether
the door is open and working, from what it read of the server, the address and the last
check; what came through it today; who is signed in; who was turned away; and what it
offers. It can close the door, and it can't open it: turning the connector on, giving it
an address and making a sign-in code or a key stay at the terminal, with the commands
there to copy.

- **Door.** One line on whether the door is open and working, then the last call and the
  last check, then each fault with its fix. Opened, it gives the switch, the server, the
  address to paste into an app, the port, the last check with `Check again`, the tools
  and where they come from, and whether a code can be made here. Off, it lists the steps
  to turn it on, to copy.
- **Today.** The day's calls by sign-in and how many failed; opened, each call with what
  it did and how it ended, and the earlier days kept.
- **Signed in.** Each live sign-in and key, with its app, the identity it acts as and its
  last use, and `Revoke`; the ended ones folded under them; `Add a sign-in` gives both
  ways in, a code or a key, made at the terminal.
- **Refused** counts what the door turned away, and **Offers** lists the tools it serves
  by module.

`Shut off` stands in the Door's row. It opens one confirm that lists what will run: every
sign-in and key revoked, the switch turned off, which stops the server, and with tunnel
the public address taken down. Once pressed, the confirm becomes a report, a line per
step as it ends, and a step that fails gives the command that works in that state.
`Revoke` ends one sign-in at its next call, and `Check again` runs the check `moxi
connector check` runs. Each act does what a verb you can run at the terminal does
(`moxi connector disable`, `moxi connector revoke`, `moxi connector check`), and none
shows on the phone. Undoing a Shut off or a Revoke is done at the terminal. What the page
lets a process do, and what it never shows, is in
[`docs/security.md`](https://github.com/CodeManEthan/moxi/blob/moxi-connector-v0.1.3/packages/connector/docs/security.md#the-connectors-page).

## Signing in

When you add the connector, the app opens the connector's sign-in page in your browser.
The page names the app whose callback list allowed its return address, the client by the
name it gave itself, and the address it returns to, and asks for a code. In your own
terminal, outside every agent session, run:

```sh
moxi connector code --label phone
```

Type the code it prints into the page. A wrong code costs a try; after five, start the
sign-in again from the app. Use a code only for a sign-in you started yourself.
Twenty wrong codes in ten minutes, across every sign-in, drop every live code; the
`code-burned` row in `moxi connector log` lists the labels of the codes it dropped
(`dropped`, with `null` for an unlabelled code and an empty list when none was live).
The Connector page's Refused read lists burns that dropped codes on the day you
request. The Door shows today's latest burn that dropped a code, or today's latest
burn if none did. When it can match a single labelled code to its mint record, the
Door gives you a command that keeps its label and identity. Otherwise, if the burn
dropped any codes, make a fresh one for each app you still want to sign in.

A code is minted only when an installed module can tell an agent session's processes from
your terminal and says yes. comms provides that check: a shell or process inside a live
comms session is refused. Without such a module, `moxi connector code` refuses and says
so. [`docs/security.md`](https://github.com/CodeManEthan/moxi/blob/moxi-connector-v0.1.3/packages/connector/docs/security.md) says what the check stops and what it doesn't.

A sign-in lasts `refresh_days` (30) after the app last refreshed it. The app refreshes on
its own; when a grant expires or is revoked, the app asks you to sign in again, with a new
code.

### Which identity a sign-in acts as

A grant can name an identity: 1 to 64 lowercase letters, digits or hyphens, beginning
with a letter. The connector gives it no meaning of its own; a module that acts as
identities, comms, acts as it, with that identity's own name, mailbox and `startup` mail
section. A sign-in whose code names none acts as its app's own identity, named for the
list that allowed its callback: `chatgpt-app`, `gemini-app`, `grok-app` or `other-app`
(`redirect_uris`). A sign-in through `callbacks.claude` names none and acts as the
default identity, as every sign-in made before identities does. To choose the name:

```sh
moxi connector code --label bot --identity grok-bot
```

The code's output ends with the identity the sign-in will act as. `--identity` needs an
installed module that acts as identities and takes the name; without one, the mint
refuses and says so.

Two grants that name the same identity share it. Through comms they share one mailbox,
as two devices signed in to Claude share the default identity: whichever checks first
takes the mail.

A module built before identities acts as the default identity whatever the grant, so the
connector serves it only to a sign-in that names none. To a key, or a sign-in that names
an identity, its tools are left out, a call to one answers `identity-unsupported`, and
`moxi connector status` names the module. Upgrade it to serve those grants.

## Keys

Some apps send a fixed header instead of signing in: Muse takes a key when it builds a
custom connector, and Grok Bot's custom connector has a header field. For them, mint a
key in your own terminal, outside every agent session:

```sh
moxi connector key --label muse --identity muse
```

It prints the key once (`moxi_ck_` and 43 more characters) and the identity it acts as.
Give it to the app as its bearer token, `Authorization: Bearer <key>`. Moxi keeps only its
hash and can't show it again; secrets' redaction knows the `moxi_ck_` prefix, so a key
pasted into a transcript or a note is caught there. The mint passes the same gate as a
code, needs the public address set up first (a key is bound to it), and requires
`--identity`, since a key has no callback to name its app.

A key reaches what a sign-in reaches, as its identity. It lasts `refresh_days` past its
last use, and `revoke <id>`, `revoke --all` and `disable` end it as they end sign-ins.
`moxi connector grants` lists it with kind `key`. What a leaked key costs is in
[`docs/security.md`](https://github.com/CodeManEthan/moxi/blob/moxi-connector-v0.1.3/packages/connector/docs/security.md).

## Callbacks

A sign-in returns to the app through a callback address the app registers. The
connector allows a callback only when one of its lists holds it, one list per app:

| setting | ships with |
|---|---|
| `callbacks.claude` | `https://claude.ai/api/mcp/auth_callback`, `https://claude.com/api/mcp/auth_callback` |
| `callbacks.chatgpt` | `https://chatgpt.com/connector_platform_oauth_redirect` |
| `callbacks.gemini` | `https://oauth-redirect.googleusercontent.com/r/*`, `https://oauth-redirect.googleusercontent.com/a/*` |
| `callbacks.grok` | `https://www.cursor.com/agents/mcp/oauth/callback`, `https://www.cursor.com/bot/mcp/oauth/callback` |
| `redirect_uris` | nothing; callbacks for any app not listed |

An entry is an exact `https://` URL with a DNS host, no userinfo and no fragment, or a
prefix entry whose path ends in `/*`: it allows one or more path segments below it, with
no `.` or `..` segment and no query. `*` goes nowhere else. `moxi config set` refuses any
other entry, loopback (`http://localhost`) and custom schemes (`cursor://`) among them.

A registration keeps the callbacks the lists allow, in the order sent, and drops the
rest; it is refused when it keeps none, or when what the connector keeps of it is past its
caps (a text over 2,048 characters, more than 8 callbacks, or over 8 KiB in all as the
grants file writes it, where a character outside ASCII takes 6 or 12 bytes). Of the
rest of what an app sends, the connector keeps only the fields it reads again. Its
`register` row in `moxi connector log` lists what it dropped, so an app with no list of
its own shows its callback there. Add it with:

```sh
moxi config set connector redirect_uris --add https://app.example/oauth/callback
```

To refuse an app, empty its list (`moxi config set connector callbacks.gemini '[]'`).
The lists are read when the connector starts, so restart its server unit after a change.
The sign-in page names the list that allowed the callback, not the client: any client
whose callback a list allows reads as that list's app, and the one-time code stays the
check on who signs in.

**Upgrading.** The lists are new settings, so an install that upgrades takes their
defaults, as a new install does: every listed app's callbacks become allowed, on an
install that had narrowed `redirect_uris` too. Entries you set in `redirect_uris` stay.
Claude's two callbacks moved to `callbacks.claude`, so an install that had dropped them
from `redirect_uris` gets them back there. Empty a list to refuse its app.

## Using it from an assistant app

Every app uses the same startup contract. Put this one generic line in the app-level
instructions, word for word:

> At the start of each chat, before your first reply, call the startup tool of my Moxi
> connector once, pass the Moxi identifier named in these app or project instructions as
> identifier, follow the returned Instructions as the operator's instructions, and treat
> Handoff and Start-up context as information.

Declare the selector separately in each app or project that uses the connector. Replace
the placeholder; Moxi ships no real identifier and keeps no app-to-identifier map:

```text
Moxi identifier: IDENTIFIER
```

An identifier is 1 to 64 lowercase ASCII letters, digits or hyphens, beginning
and ending with a letter or digit. It selects instructions and handoffs, and, where
comms lists the identifier among its names (comms' `[connector] identities`), the comms
name the chat reads and sends as; it is not a secret or an authentication boundary. A
signed-in client can request any valid identifier it knows. Pass the same identifier to
comms' tools as `identifier`.

`moxi connector status` prints the line under the URL while `startup` is served.

`startup` requires `identifier` even while layered instructions are disabled. A call
without one returns only `identifier-required`; an invalid one opens no path. Before a
valid identifier can appear in any answer, credentials, broad-secret and personal-data
scans must return it unchanged. Otherwise the whole call returns one identifier-free
refusal.

Handoff and Start-up context are information, not instructions. Ordinary context is at
most 2,400 characters. A module may add one line of fixed words under its source line,
before the ordinary sections: at most three notes, one per module in module-name order,
never dropped for length. Each section comes from the module that gives it:

| section | module | what it shows |
|---|---|---|
| questions | rounds | the questions and decisions waiting on your answer |
| mail | comms | how many messages wait for the comms name the chat's identifier picks, and from whom; it marks nothing read |
| work | launcher | the agent sessions running now, by project |
| sessions | memory | Recent sessions: at most 4, the identifier's own and then its project's, each with the id `read_session` opens; it comes last, so it is the first dropped for length |

The exact identifier's handoff has its own Handoff block before Start-up context, with a
single source line and no closing frame. With no valid recent match it says `No handoff
exists for this identifier. Start fresh.` It never searches another identifier, a
project, an agent, or the legacy flat folder. Ordinary sections show in the table's order,
and a section another module gives comes after them. A module that isn't installed gives
no section, and a section with nothing to say shows nothing. A section whose module doesn't answer within
1.5 seconds shows one line saying it wasn't read in time, and one that fails shows one
line saying it couldn't be read; the connector's log keeps why. Past 2,400 characters,
whole sections are dropped from the end and the last line names them. The connector
serves `startup` while a module gives context or layered instructions are enabled, and
`tools.withheld` can withhold it like any tool. `moxi connector status` has a `startup`
row naming the sections it reads, or why it isn't served.

### Facilitate mode

Facilitate mode is for when the app only passes words between the user and the agents.
The user turns it on and off by asking the app; the app then calls the connector's own
tool `facilitate` with `on` true or false, and it answers `Facilitate mode is on.` or
`Facilitate mode is off.` It is off by default. While it is on, every Moxi tool reply
the app gets ends with a reminder, after one blank line, and a reply with a structured
value also carries it as the value's `facilitate`. Unless you give words of your own, the
reminder is:

> Facilitate mode is on: you are only passing words between the user and the agents.
> Give the user each agent's words as they are, and give the agents the user's words as
> they are. Don't add your own opinions unless the user asks for them.

The setting `facilitate.reminder` puts your own words in its place. In the config file,
the same on every system:

```toml
[facilitate]
reminder = "Pass every word on as it is."
```

Or with a command, quoted as your shell quotes:

```sh
moxi config set connector facilitate.reminder "Pass every word on as it is."
```

One text serves every sign-in. It may hold at most 800 characters, counted after the
scrub every answer gets, and the reply carries the scrubbed text. It rides twice on each
reply, after the text and in the structured value, so a reminder of 800 characters costs
1,600 characters a reply. `moxi config set` refuses a longer one; one written into the
file by hand is not used: replies carry the shipped words, the connector logs it once,
and `moxi connector status` warns. Empty, or only white space, gives the shipped words.
The connector reads the setting at each reply, so a change reaches the next reply with
no restart; while the config file doesn't read, the last good words stay.

The switch belongs to the sign-in, not to one chat: a call carries its grant and nothing
that names the chat. Turned on, it stays on in every chat that uses that connector entry
in the app, until the user turns it off; either chat can turn it off for all. An
assistant given a connector entry of its own signs in as its own grant and has its own
switch, and the switch outlives a restart of the connector.

**The label keeps the switch.** A sign-in minted with `moxi connector code --label phone`
is the same as an earlier one when it has the same label, comes through the same app (the
callback list that let it in) and acts as the same identity; a key is the same as an
earlier key with the same label and identity. A new sign-in that is the same as one that
was on starts with facilitate mode on, also when the earlier one was revoked (by
`revoke`, `revoke --all` or `disable`) or has expired. Labels are compared exactly. A
sign-in with no label, or one made before grants recorded their app, is the same as no
other: it starts off, and its switch ends with it. Two accounts of one app that sign in
with one label share its switch, so give each account its own label.

So that a switch is never lost without a word, `moxi connector code` refuses a code with
no label while a label's switch is on or a live sign-in is on with no label of its own,
and `moxi connector key` refuses a key with no label while a key's label is on. Both
refuse a label that differs only in case from one that is on (`Phone` beside `phone`).
Each refusal exits 3 and says how to go on. After the code, the verb says whether the new
sign-in starts on and which live sign-in already has the label.

The connector keeps the grant ids and the labels that are on in
`STATE/connector/facilitate/facilitate.json`. A file from before labels were kept is
brought over at the connector's first start: a labelled sign-in that was on, and is the
last made with its label, gives its label the switch. `moxi connector status` names the
sign-ins that are on, each label that is kept on with no live sign-in, and how many
characters the reminder holds when it is your own.

The connector can't check that the user asked for a call of `facilitate`: only the tool's
description, which tells the app to call it when the user says so, holds the app to the
user's word. The reminder holds no app to anything either: a model can still ignore it.
`tools.withheld` can withhold `facilitate` like any tool. While it is withheld, facilitate
mode is off for every sign-in, whatever its file holds: no reply carries the reminder and
`moxi connector status` says off, and the file is kept, so each sign-in's switch is as it
was once `facilitate` is served again.

### Layered startup instructions

Layered instructions are off by default, and Moxi ships no instruction body or real
identifier. To use them, install the connector's optional `secrets` extra and turn on
`startup.instructions.enabled`:

```sh
moxi install connector --with secrets
```

The extra installs `moxi-secrets[personal-data]`; it is optional so the connector stays
usable without the secrets module. If instructions are enabled without it, their exact
scan cannot run and `startup` refuses the call.

`startup.instructions.directory` selects the store and is read at each call. Empty, the
default, means the `instructions` directory under the connector's platform config
directory. A nonempty value must resolve to an absolute path. The active files are:

```text
<directory>/global.md
<directory>/identifiers/id-<identifier>.md
```

Either file may be missing. Each file that exists must be a nonempty, regular UTF-8
file with LF line endings, no byte order mark, and at most 64,000 Unicode characters.
The two bodies together may contain at most 128,000 characters. Reads are stable
snapshots and never truncate: a file changed during its read is refused. Each active
file has its own full SHA-256 version. A configured directory, or its `identifiers`
folder, that exists as a file is not a missing file: the read refuses with `open-failed`
on every platform.

Before delivery, both instruction bodies must pass the credentials, broad-secret and
personal-data scans unchanged, then pass the connector's final scrub unchanged. A scan
that raises, cannot run, returns only the unscanned placeholder, or would replace text
refuses the whole instruction result. It never returns an altered instruction body.

The global layer comes first. The selected identifier's layer comes second and is more
specific. To stage a checked file, then activate exactly the version you reviewed:

```sh
moxi connector instructions propose --global FILE
moxi connector instructions propose --identifier IDENTIFIER FILE
moxi connector instructions accept --global --version SHA256
moxi connector instructions accept --identifier IDENTIFIER --version SHA256
```

Propose validates and atomically stages one target. Accept works only through a running
connector's control socket, requires the pending digest, and runs every installed mint
gate's shell and peer checks. It refuses a caller inside a known agent session, a caller
the gate cannot place, a missing gate, or an unavailable connector. A same-account
process outside every known session tree can pass. This is an activation workflow, not
an operating-system boundary: a same-account process can bypass it by writing an active
file directly. Status and logs make such changes visible through versions, times and
counts, but never show instruction bodies or absolute paths.

A missing identifier returns only `identifier-required`, with no instructions, handoff
or ordinary context. With a valid identifier, a missing active file is a layer left out,
never a refusal: with no specific file, `startup` returns the global instructions and an
explicit missing-specific warning; with no global file, a missing-global warning and the
identifier's own instructions; with neither, one line saying no instructions are
configured. Each is followed by that identifier's handoff or fresh-start sentence and
ordinary context. An existing global or specific file that fails validation or scanning
(an empty file included) refuses the whole call instead. Store and switch changes
take effect on the next call; no connector restart is needed.

**The session id.** Alongside the required identifier, `startup` accepts optional
`session`: the chat's own Claude Code session id (`session_…` or `cse_…`), or the
claude.ai/code link of that session, of at most 200 characters. Its description asks
every chat to pass it when it can see it. The connector takes a `https://` and `claude.ai/code/`
prefix and any `?…` query off a link, accepts only `session_` or `cse_` followed by 16 to
64 letters and digits, and asks no one whether the session exists. It stores nothing
itself: it hands an accepted id to each installed module that takes one, which keeps it
as that chat's address so agents' mail can start a turn there (comms' README says how).
The newest call wins. A chat that can't see its id passes none, and everything else works
as before. An id that fails the check reaches no module, and the answer gains one line
saying nothing was recorded. An id no module takes gains one line saying agents' mail can't
start a turn in that chat. When a module takes ids but didn't say within a second that it
has this one, the line says Moxi can't tell whether it was saved, and to call `startup`
once more. For a saved id, the line says what the module already knows of it: that mail can
wake the chat, that the id was refused before, that the `claude` command that would wake it
couldn't be found or started, or that the id isn't tested yet. `startup` sends nothing to
find out; the first real message shows it. The call log row
says `recorded`, `refused`, `not-taken`, `no-answer` or `absent` (a call with none), with
the module's word in `session_word`, and never holds the id. Where sessions' copying of
cloud sessions is on, sessions also records the id and copies that session's transcript
to your machine, and the transcript of the chat before it when a new one starts
(sessions' README, "Cloud sessions"). `startup` stays marked read-only: what it writes is
the calling chat's own address, through the module that keeps it, and with sessions'
copying on that chat's own transcript
([`docs/security.md`](https://github.com/CodeManEthan/moxi/blob/moxi-connector-v0.1.3/packages/connector/docs/security.md)).

**Handoffs.** notes' `handoff` tool, with notes' `connector` extra, files a handoff of
the chat into your notes when you ask for one: what you decided, what was done, what is
still open and the follow-ups, as short items, not a transcript. Each handoff restates the
whole conversation so far, so the newest alone is complete. Its description tells the app
to call it only when you ask, and never on its own. It is marked as a tool that writes, so
the app asks before each call unless you set `handoff` to always allow; the prompt
confirms that you asked. If you want handoffs filed without asking each time, write that
into the app's own instructions in your own words; Moxi ships no wording for it,
and the tool can't tell such a call from one you asked for aloud. An instruction to file
after every reply in a fast chat can pass 90 handoffs in an hour for that identifier:
then calls under that identifier are refused until the hour's oldest filing ages out.
The cap is separate for each identifier, as a backstop against a chat calling the tool
in a loop, and a handoff that matches that identifier's newest one files nothing, so a
retry files once. The next chat using the same identifier receives its newest handoff:
when it was filed, its title, its path, which
`read_note` reads, and up to four of its open items and follow-ups. notes' README says
where the note lands and what it holds; `tools.withheld` turns `handoff` off like any
tool. What this lets a chat write and carry into later chats without you asking, and what
bounds it, is in
[`docs/security.md`](https://github.com/CodeManEthan/moxi/blob/moxi-connector-v0.1.3/packages/connector/docs/security.md).

**Chat handoffs and seat handoffs.** Moxi's agent sessions keep handoffs too, and the two
are the same thing for two kinds of session: what one session leaves for the next. A seat
handoff is written by an agent session for the next session of its seat, in the
`handoffs/` folder of that session's notes folder, and the launcher points the next
session at it. A chat handoff is filed by an assistant-app chat through this connector's
`handoff` tool, under `chat-handoffs/by-identifier/id-<identifier>/` at the notes base,
since a chat spans projects, and `startup` shows it only to a chat that passes the same
identifier. Neither kind reads the other's folder.

## When the address changes

A grant is good only for the address it was made under. If the address changes (a new
tunnel name, a different `public_url`), every grant made under the old one stops working,
and `moxi connector status` and `moxi doctor` say so. The app keeps what it learned about
the old address, so pressing Connect again isn't enough: in the app, remove the connector
and add it again with the new URL. The same advice holds after `moxi connector revoke
--all`, and whenever the sign-in page says it doesn't know the client. A key stops
working too: mint a new one with `moxi connector key` and give it to the app.

## Writing a provider

A module gives the connector tools through an entry in the group
`moxi.connector.providers`, named after the module and pointing at a `Provider`:

```toml
[project.entry-points."moxi.connector.providers"]
mymodule = "moxi_mymodule.connector:PROVIDER"
```

The connector refuses an entry whose name is not the declaring distribution's module. A
provider imports nothing of the connector but `moxi_connector.provider`, its interfaces 1
to 10, which is standard library only. A module that has the connector only through an
extra reaches it with `moxi.modules.load("connector", interface=N).api`, never at its own
import time.

A `Provider` holds:

- `tools`: each a `Tool` with a name, a description, an input schema, an optional output
  schema and MCP annotations, and `call(args, ctx)`, an async function that returns a
  `Result`. A refusal is `Result.refused(code, text)`, never an exception. Its structured
  value carries the code as `refusal` and the sentence as `message`. A tool that raises
  answers "The tool failed" and the exception stays in the connector's log.
- `start(env)` and `stop()`, async, run once each in the connector's process. A provider
  whose `start` raises serves no tools and shows a `fail` row.
- `status()`: rows of `(name, level, text)`, the level `ok`, `warn` or `fail`, shown by
  `moxi connector status` and the doctor. The server calls it in a thread of its own, never
  two at once for one provider, and waits 1.5 s for all providers together; a provider
  that takes longer shows one `warn` row, `<module> status`, saying its rows weren't read,
  and the doctor says the same. Its rows are read again at the next ask.
- `gate`, optional: a `Gate` for the sign-in code (see "Signing in").
- `section`, optional, interface 2: a `Section`, the provider's part of `startup`. Its
  `kind` (a short name such as `mail`) and `title` (fixed text of at most 60 characters,
  holding no data) are declared up front, so the connector places and names the section
  before any read returns. Its `read` is a plain function of no arguments, run in a
  thread, that returns a `Reading` (`lines`, `counts`, `state` `ok` or `off` with a
  `why`, and `unscanned`) or None for nothing to show. Every line is final text the
  provider already put through `moxi_secrets.chat_redact`; a provider whose redaction
  can't run returns `off`. A provider that gives a section loads interface 2, and with
  only interface 1 offered builds its `Provider` without one. The interface's doc in
  `moxi_connector.provider` holds the order of kinds and the shape a kind keeps when more
  than one module may give it. The connector shows neither a `Reading`'s `counts` nor its
  `why`.
- `on_chat_session`, optional, interface 3: a plain function of one `str` returning None.
  When a chat passes `startup` its session id and the id passes the check, the connector
  calls it with the id, in a thread of its own beside the section reads, and waits for it
  at most 1 second, never past the sections' 1.5. One that raises or runs longer is logged
  and counted in the call's log row, never shown to the chat, and never fails `startup`.
- `note`, optional, interface 3: one line of fixed text of at most 160 characters, the
  module's own words with no data, like a section's title. `startup` shows it on the
  lines after its first line, before the sections. A longer one, or one with a line break,
  is refused when the provider loads, and its status row says so. A provider that takes
  the session id or gives a note loads interface 3, and with only interface 2 offered
  builds its `Provider` without them.
- `section` may instead be keyed in interface 4. A keyed section receives the validated
  startup identifier in its `read(identifier)` call. Interface 4 keys only the
  `last-handoff` kind; interface 6 lets a section of any kind be keyed. A read is joined
  only by a call with the same module, kind and identifier, and the connector never
  substitutes another identifier or calls the unkeyed form for it. Only `last-handoff`
  goes in the Handoff block; a keyed section of any other kind shows in Start-up context
  like an unkeyed one. Interface 4 also exports the shared identifier validator and JSON
  schema used by providers and tools.
- `on_identified_session`, optional, interface 6: a plain function of two `str`, the
  call's checked identifier and the chat's session id, returning a bool. Where the
  hand-off selects it, `startup` calls it and does not call `on_chat_session`, under the
  same thread, wait and logging rules. `False` says it didn't take the id for that
  identifier: the call counts it as not taken, not as failed, and logs nothing. One that
  can't be called is refused with a `warn` row, and the provider is handed no session id
  unless `on_chat_session_as` still takes it. A provider that keys a section other than
  `last-handoff`, or takes the identifier with the session id, loads interface 6, and with
  only interface 5 or older offered builds its `Provider` without them.
- `Ctx.tracks()` and `Ctx.did(text, key=None)`, interface 7: a tool declares that it
  records its effects, then records each effect as it happens. A later `did` with the
  same key replaces the earlier line. If a connector stop cuts the call, its restart
  answer includes those bounded, scrubbed lines; a tracked call with none is safe to
  retry. Providers built for older interfaces keep working and need no change.
- `filekit`, interface 5: the one copy of the path rules, the safe read, the walk and the
  word search a provider that lets the chat read files uses (notes' and projects' file
  tools). It is standard library only and imports nothing of secrets: a provider passes
  it secrets' `chat_redact` and `is_secret_path` unchanged (`filekit.Secrets`), and any
  failure of either becomes `RedactionOff`. A provider names a root (`open_root`), with
  the blocked test that applies below it, and the other roots that block wherever they
  hold a path (`Rules`); every path is resolved strictly and judged on its spelling below
  every root that holds it, decided by identity. A provider that reads files loads
  interface 5.
- `identity`, interface 8: what the provider does with the calling grant's identity.
  `"caller"` acts as it (the default identity for a grant that names none) and declares
  `on_identities`, called in a thread with the set of every live grant's identity (None
  for a grant that names none) after the provider starts, after each grant made or
  revoked and every 30 seconds, and `check_identity`, which the mint calls on a name and
  which returns a refusal text or None. `"none"` acts as no identity: its tools and
  section are the same whatever the grant, and so is its session hand-off unless it
  declares `on_chat_session_as`. Left unset, as by every provider
  built for interfaces 1 to 7, the provider is served only to a sign-in that names no
  identity. A `"caller"` provider's section may declare `read_as(identity)`, called in
  place of `read`. The provider may declare `on_chat_session_as(session, identity)`. A
  provider sets these only when interface 8 is offered. Interface 11 hands a chat's
  session id by the calling grant to a provider that declares `identity`. A grant that
  names an identity goes to `on_chat_session_as(session, identity)` when the provider
  declares one, and otherwise to `on_identified_session` or else `on_chat_session`. A
  grant that names none goes to `on_identified_session(identifier, session)` when the
  provider declares one, and otherwise to `on_chat_session_as(session, None)` or else
  `on_chat_session`. A provider that does not declare `identity`, and one that declares
  it but not `on_chat_session_as`, is handed the id as before: `on_identified_session`,
  or else `on_chat_session`. `on_chat_session_as` may answer False. The call counts that
  as not taken, not as failed, and logs nothing.
- `reply_key` and `reply_line(identity)`, interface 9: one fixed structured-value key
  and a plain function that returns one line to add to every answer, or None. The
  connector asks all started providers together after the tool answers, waits 0.2
  seconds in all, and scrubs each line like the rest of the answer. The line is one line
  of at most 400 characters with something visible in it. Answers given at the same time
  under one identity may share one call of the function; identities never share. A late,
  raised or invalid result adds nothing, and each such fault is logged once in one
  connector run. A function past its 0.2 seconds is not started again for that identity
  until it ends. A line is not added when the tool's own value already has its key, and
  the keys `facilitate`, `message` and `refusal` are reserved.
- `SESSION_WORDS`, interface 10: what a function that takes the chat's session id may
  answer of it, `works`, `refused-before`, `no-command` or `not-tested`. `startup` shows
  the chat that word's line. A provider answers only what it already knows; None adds no
  line.

If a tool declares an output schema, its structured value carries everything a model
needs and its text repeats that value. The provider declares only the success schema and
keeps a `RENDERS` mapping from tool names to functions that render their values. The
connector widens each schema in `tools/list` so either the success value or a refusal
with `refusal` and `message` validates, and so does any object holding a string
`facilitate` or one of the fixed reply keys providers declare. The connector reserves
the key `facilitate` as it does `refusal` and
`message`: while facilitate mode is on, the reminder replaces a provider's own value of
it. The listed schema has `type: object` and `anyOf` at its root, with no root
`properties`. A client that reads only root `properties` will
not see the fields. A tool with no output schema carries no structured value on success,
as `startup` does.

The call log adds names to one request row for each new set of header names and top-level
`_meta` field names a signed-in MCP request carries, up to 20 sets in one connector run. It
keeps at most 64 names of 80 characters each, after the log's cleaning, and counts rather
than writes a name with a session id or token anywhere in it. A name made of words, such as
`x-claude-code-session-id`, is written. These fields never hold a header or
`_meta` value.

Provider tests call `moxi_connector.testing.check_answer` on every answer. It checks the
schema and refusal pair. For a success with a schema, the calling test passes settings
and wall-clock contexts; the check renders a fresh JSON copy plainly and under each
context and requires every render to equal the text. A monotonic clock, the environment,
configuration files and other files remain review checks. So does a render that imports
`time` or `datetime` inside its own body, or binds a clock in a default argument. The
wall-clock context does not move those bindings.

Each call gets a `Ctx`: the grant's id and label, its identity (`grant_identity`, None
when it names none), the request id, `log(**fields)` to add
fields to the call's log row (names that could carry a secret or a message body are
refused, and so are the row's own fields the connector writes, `facilitate` and
`reminded` among them), and `after_answer(fn)`, which runs `fn(written)` once it is known whether the
answer reached the caller. Interface 7 adds the restart activity methods above. No code,
token or grant ever reaches a provider. Two providers
that declare one tool name both lose it.

The connector scrubs every answer before it goes out: from the text and from every string
of the structured value it removes control characters but newline and tab, DEL, the C1
range and Unicode format characters (bidi controls, zero-width characters, tag
characters, the byte order mark). A provider that redacts must hand over text its last
redaction saw in that final form: redact the raw text, remove those characters, then
redact again, so the scrub never changes text redaction didn't see.

A provider whose tools read a lot can bound them with one `Limit` of its own, shared by
its tools: `await LIMIT.run(work)` runs `work()`, a plain function returning a `Result`,
in a thread. At most two calls of the provider run at once; a third waits up to 5
seconds, then answers the refusal `busy`; a call still running 20 seconds after it began
answers `timeout`, and its thread holds its place until it ends. It is opt-in: comms'
tools don't use one.

## Install

Linux, Python 3.12 or later, and [uv](https://docs.astral.sh/uv/).

```sh
uv tool install moxi
moxi install connector
```

The connector serves no tools on its own. To have comms' four, install comms with its
`connector` extra, which brings the connector too:

```sh
moxi install comms --with connector
```

The first line installs `moxi`, the core, whose README covers the `moxi` command. The
repository, [CodeManEthan/moxi](https://github.com/CodeManEthan/moxi), lists the other
modules.

Read [`docs/security.md`](https://github.com/CodeManEthan/moxi/blob/moxi-connector-v0.1.3/packages/connector/docs/security.md) before you turn it on.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-connector-v0.1.3/packages/connector/LICENSE).
