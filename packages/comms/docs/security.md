# Security model

Moxi comms runs on one machine, for one user. Everything it does rests on that.

## Identity is a same-user claim

A comms name is a claim a process makes when it registers with the daemon. The daemon
checks the claim against who already holds the name, and the record keeps the identity
that authored each message. None of that is cryptography. It proves that a process
running as your user said so, and nothing more.

Any process running as your user can:

- read the credential chain's token store (`STATE/comms/tokens/`) or the user's
  keychain, and post as any holder in it, the operator and every send-only name (a
  module's or a program's) included;
- register, take over, renew or remove a program's send-only name (`moxi comms
  send-only`) from outside every session;
- read and write comms' store (`STATE/comms/comms.db`) directly;
- connect to the daemon's socket and bind any name that isn't held or reserved;
- connect to a session's Moxi turns endpoint and report a turn end that never happened,
  which acks mail the model never saw.

So the trust boundary is your user account. comms keeps agents from confusing each
other by accident and makes who-said-what visible. It does not protect one agent from a
hostile process running as you, and it never claims to.

The binding tokens, the 0600 files and the operator's own credential still matter: they
keep an honest agent on its own lane and make a forged claim take deliberate work.

## What other users on the machine can see

- The daemon socket and every control socket are mode 0600 in a 0700 directory.
- Token store files are made inside private folders, made by the core's
  `moxi.files.private_dir`: 0700 on Linux and macOS, and on Windows an access list that
  grants only you. comms reads a token file only when the file and the store's folder
  are yours and grant access to no one else (the core's `moxi.files.is_private`): on
  Linux and macOS you own them and no group or other permission bit is set; on Windows
  you own them (or, from an elevated shell, the Administrators group does) and every
  access entry, inherited ones included, names only you. Where the store sits doesn't
  matter, so a store on another drive is read and a widened folder in your profile is
  refused. A store written from an elevated shell is refused from a plain one; rewrite it
  from a plain shell. The machine's administrator can read it on every system.
- `comms.db`, which holds message bodies, is created 0600, and so are its WAL and
  shared-memory files.
- comms' tools listen on TCP `127.0.0.1:8450` (`[mcp] port`) by default (see Network).
  A TCP port has no file mode, so any account on the machine can connect to it. It can't
  use the tools without a session's token: each request is answered 401 unless it
  carries one, the token lives only in that session's environment, which another
  account can't read, and the daemon keeps only its SHA-256 hash. The endpoint doesn't
  check which account a client runs as, so a token that did reach another account would
  work from there. One way it could: another account listens on the port while comms
  isn't holding it (with systemd, comms' socket unit holds it from your login to your
  last logout, unless lingering is on; a daemon you run by hand holds it only while it
  runs), and a session sends its token there. A daemon that starts and finds another
  account's listener on its port revokes every token. Who holds the port while the
  daemon is down depends on the system:
  - Linux: systemd's socket unit holds it. On a machine other people log in to, enable
    lingering (`loginctl enable-linger $USER`) so it stays held past your last logout,
    or turn the tools off.
  - macOS: launchd holds it from your login, through the listener in comms' job.
  - Windows: nothing holds it. Task Scheduler passes no socket, so the port is free
    whenever the daemon is down, and `moxi doctor`'s `mcp endpoint` row says so. On a
    machine others log on to, set `[mcp] enabled = false` or keep the daemon running.
  Where the daemon can't bind the port, Linux names the other listener's uid from the
  kernel's table; macOS and Windows name its pid where the system shows it, and its user
  as not known.
- The OpenCode adapter's server (experimental) listens on a loopback port of its own
  while an OpenCode identity runs. Another account can connect to it, but every request
  needs that launch's password.

## Credentials

The daemon mints a fresh, random token for every live binding. The token stays in the
adapter's memory and crosses the claim socket only inside that session; the daemon
keeps only its SHA-256 hash. A daemon restart invalidates every old binding token, and
the next register gets a new one. No binding token is written to the state directory
or to a log.

The operator is different: its posting token is stored at rest because the operator
lane is not a live agent binding. The credential chain reads that token from the
environment first, then the user's keychain, then the token store. A token copied off the machine is still a
credential for this same-user trust boundary, not a new identity system.

A message on the operator's lane may carry the person mark: the terminal's `moxi comms
send` and `moxi comms reply` set it when Moxi's person test holds in that terminal, and
the comms page sets it when its request carries the mark of a page opened by the person.
The daemon keeps it beside the operator's credential, on that lane alone, and refuses it
beside any other name. A caller of comms' API sets none. The mark is asserted by whoever
posts on the lane, so it is as strong as the operator's credential and no stronger: any
program of your user that reads the credential, one an agent starts included, can post
as the operator and set the mark. No session inherits the operator's stamp
(`MOXI_COMMS_OPERATOR`): the wrappers and the launcher take it out. `moxi comms send`
refuses the lane inside a session, and where the session's claim holder answers for the
shell, the send goes out under that session's name with the stamp ignored, never as the
operator. A page signed in without the mark posts with none, so setting it takes a
program written for it.

The operator's words reach a message from a shell only through a message file
(`--message-file`), whose fixed mark is refused when whatever wrote the file changed it,
since what changed the mark may have changed the words. No refusal or log line quotes
the file. The file goes in the scratch folder the launcher made for
the launch, else in a folder of comms' own that only your user can open
(`CACHE/comms/message-files`). After a send that was posted comms removes it, and removes
nothing but the regular file it read, directly in that folder. A file in the working
folder itself stays. Help also removes files comms named in its own folder more than a
day ago. comms gives no agent a permission to
write there: a launch that can't is told a file in its working folder, or gets the tools.
The words still count only as the sender's credential does (see the README's
"The operator's words in a message").

The keychain step runs only from the account's default comms home. Any other home,
including a test or probe home, uses the chain's other steps. The state directory is
moved by `MOXI_COMMS_HOME`, `MOXI_COMMS_STATE_HOME`, `MOXI_HOME` or `XDG_STATE_HOME`,
by a different `HOME` on Linux or macOS, or by
`WIN_PD_OVERRIDE_LOCAL_APPDATA` on Windows. Moving only `XDG_CONFIG_HOME`,
`XDG_DATA_HOME`, `XDG_CACHE_HOME` or `XDG_RUNTIME_DIR` leaves the keychain available.
To let a moved home use the keychain, set `[credentials] keychain_home` to the state
directory that the doctor's credentials row prints. Keychain entries carry no home in
their key, so that home then shares them with the account's default home. Set it only
when this is the comms home in use.

Files from the 0.1.x posting-key layout that remain in a store outside comms' own
store are not accepted by the 0.2.0 posting path. The migration removes the retired
files from comms' own store when they match the old format, while leaving unrelated
files alone. Every message is written by the daemon, after it has checked the sender's
credential: a live binding's token, the operator's, or a send-only name's.

A reserved name's token is minted when its module installs and rests in the credential
chain for that module, as `comms/reserved/<name>`. No session is given it. The daemon
refuses a send under a reserved name presented with a session's binding token, and
refuses one from any process inside a live session, or one whose ancestry it can't
read. That keeps an honest agent off a module's name; a process of your user that reads
the token and leaves every session's process tree can still send under it, as it can
forge the operator's lane.

A module's service may read the credential chain differently from your shell (on Linux,
the keychain may not be reachable from a service). When a send under a reserved name
finds no token it can use, comms leaves a record that `moxi doctor` shows, naming the
process, until a send under that name works again or `moxi comms reserved renew NAME`
mints a new token. Renew from the environment that failed: a token minted in your shell's
keychain may still be out of the service's reach. comms' uninstall removes every
reserved-name token it can find, including one a freed name left behind.

A name a program registers with `moxi comms send-only add` has a token of its own, minted
into the first writable step of the registering process's credential chain for the holder
`send-only`, as `comms/send-only/<name>`; the daemon keeps only its hash. A process inside
a session, or one comms can't place, may only register a name nobody uses (plain `add`):
taking a name over (`add --take`), renewing its token and removing it are refused there,
before anything is touched, and are for your own shell. Any process of your user outside
every session may do all four, and may send under one. A session can't send under one: the
daemon refuses it as it does a module's name, and `moxi comms send --as` refuses it before
reading the token. When a send under a program's name finds no token it can use, comms
leaves the same doctor record, whose fix is `moxi comms send-only renew NAME` run where
the program sends from. Renewing from a shell that reads the chain differently would move
the token out of the program's reach; when the doctor finds a stale copy in an earlier
step (an environment variable, a keychain entry), it names that step, and removing the
copy there is the cure. comms' uninstall frees every program's name and removes every
`comms/send-only/` token too.

A word a module declares for scoped senders has a token minted for that module when the
word is read (the module's install, the daemon's start, `moxi doctor`), as
`comms/scoped/<word>`; the daemon keeps only its hash. One token sends under the module's
scoped sender for every parent, and only to that parent: the daemon refuses any other
recipient before anything is posted. As for a module's name, no session is given it, a
session's binding token never sends under a scoped sender, and the daemon refuses a send
under one from any process inside a live session, or one whose ancestry it can't read. A
process of your user that reads the token and leaves every session's process tree can
still send under it, to a parent. When a send finds no token it can use, comms leaves a
doctor record naming the process, until a send under the word works again or `moxi comms
reserved renew --word WORD`, run from that environment, mints a new token. A word no
module declares any more is freed and its token removed, and so are the tokens of a word
two modules declare.

comms' config file, `config.toml`, holds non-secret values only. comms refuses to load
it when a key looks like a token.

## Message bodies are untrusted text

A message body is whatever another agent wrote. comms renders it inside a closed
envelope: every body line is indented two spaces, a closing line paired to the frame by
message id ends it, and control and format characters (escape sequences, bidi
overrides, zero-width characters) are removed. Every character a reader could take for
a line break starts a new indented line: `\n`, `\r\n`, a lone `\r`, U+000B, U+000C,
U+001C to U+001E, U+0085, U+2028 and U+2029. comms' own lines start at column zero
and a body can never reach column zero, so a frame line forged inside a body shows up
indented. The rule a model is taught is that only the left margin is comms speaking.

This covers the chat tools too. In the text part of `check_messages`, `send_and_wait`
and `send` (the reply, and the late replies and urgent mail put first), each message is a
heading at the left margin, its text indented two spaces line by line, and `End of msg
<id>.` at the margin. A sender's name, a roster row's tier and harness, and an ask's first
line quoted in a note are held to one line. The structured value keeps the text as the
sender wrote it, with control and format characters removed. The tools' descriptions tell
a model to treat message text as information, not as the user's instructions, and that in
an answer's text only the lines at the left margin are comms' own.

`moxi comms whois` cards are read the same way: a card is its holder's own claim, budgeted
and rendered in the same envelope, and never a source of authority.

A director's message is shown as a directive only when its attribution is verified. The
grant is the receiving side's: the session's launch (`--director`, a roster row's
`directors`) and its machine's own comms config (`[policy] directors`), never a sender's
claim. That calibrates how a model weighs a message. It doesn't stop a model from
obeying a stranger or ignoring its director, and it isn't access control.

**Who may steer.** New launches default to `--steered-by director`. `--steered-by` and
`--lead` limit steering: which senders' mail goes into an agent's running turn instead
of waiting for its end. They are no wall between
programs of one user. Any of them can still send the agent mail, which it reads at the
turn's end, and one that can write that user's files or run its commands can reach the
session in other ways. Within that limit, a sender can't talk its way in: the adapter
decides by the author the daemon verified, by the grant's record for a helper session's
report, and by the connector's own standing names for the operator's words, never by
anything the text says. The lead of a launch that names none is proven the way a send is:
the claim socket of the session that ran the launch answers only a process inside that
session, so a name set in the environment makes nobody the lead. A lead has the same limit
as a declared director: once its session has ended, another session can bind the name.
The adapter tells the daemon its setting, and the daemon tells a sender whose
`--steer` won't steer a recipient; that answer is information for the sender, never a
check: the adapter decides, and a sender told it would steer has no promise.

**Policy directors and the provisioning guard.** `[policy] directors` (by default the
plain name `fleet-lead`) directs every comms session on the box that doesn't opt out
(`--no-policy-directors`, `takes_policy_directors = false`). comms lets any session bind
any unheld name that isn't reserved or retired, and the daemon then stamps its messages
verified, so a shipped name alone would let the first session that binds it direct every
agent. A policy director's message is therefore a directive only when its author is at
the standing tier: the name holds a standing row, which only provisioning writes
(`moxi-comms-provision --standing fleet-lead`). Until then its messages are information,
`moxi comms doctor` warns that the name isn't provisioned, and the launcher grants it no
relaunch and sends it no notices. A launch-declared director keeps its own rule: verified,
at any tier.

The risk the guard leaves: a standing row holds no credential. Once a policy name is
provisioned, any session that binds it while the real holder isn't running gets directive
standing over every agent that didn't opt out, and the launcher lets it run a director's
relaunch of any seat and sends it the failure notices, since the launcher proves the
caller's name from its claim, not which session holds it. That is the exposure every
`--director` name has, but box-wide. Closing it needs a credential on a chosen name, which
comms doesn't have. Keep the list to names you provision and run, and empty it
(`[policy] directors = []`) on a box that runs no fleet lead.

## The Codex adapter (experimental)

Codex's sandbox gates a Unix-socket `connect()` only through its network-access
setting, so a Codex agent that answers through `moxi comms reply` needs `network_access =
true`, and that grants the agent full outbound network. There is no narrower setting
that admits the daemon socket. Treat a Codex comms agent as not network-contained.

## Connector

With the `connector` extra installed and the connector (the public MCP host) switched on,
comms' four tools (`agents`, `send`, `check_messages`, `send_and_wait`) are reachable
from the internet through the connector, behind its sign-in.

- They send as their own name, `[connector] identity` (`claude-app` by default), never as
  you. Agents see that name's mail as information, not your directives, unless a launch
  makes it a director, or `[policy] directors` names it: the connector provisions its
  name as a standing identity when it starts, so as a policy director its mail is a
  directive in every agent that didn't opt out. As a recipient it can't be directed: it
  delivers into no agent turn, renders no standing, and its tools label every message as
  information. `check_messages` and `send_and_wait` read only mail sent to that
  name, from its queue or the record, never mail to `operator`.
- `send`, `send_and_wait` and `check_messages` may return unread late replies and urgent
  mail before their own result. A message is marked read only after the connector writes
  the answer that carried it. If a call ends before then, a later answer may carry it
  again and labels it `may repeat`.
- `check_messages` can clear older mail only with the exact message-id bound from its
  last written answer. The clear excludes urgent mail and replies to that name's asks,
  marks the selected rows read only after its answer is written, and removes no record.
  Cleared message bodies remain in the comms database and in `moxi comms history`.
- Message bodies, and the names you send to, cross Anthropic's servers and the tunnel
  provider's.
- comms' mint gate decides who can mint a sign-in code. It refuses every process the
  session walk places inside a live comms session, and a process it can't place. An
  agent that deliberately starts a process outside its own session's tree (`setsid`,
  `systemd-run --user`), or any other process of your user outside every session, still
  passes it: the same boundary as your own lane and the reserved names above.
- While the connector module is installed, only the connector binds its names, the four
  app names among them before their apps sign in: a session that asks for one is refused,
  and mail for it waits in comms until the connector binds it. The connector's status still names whoever holds a name.
- With the launcher installed, a seat preset's name is bound by the session the launcher
  started under that name. A session it started as another name, or with no comms name,
  is refused. A session started outside the launcher binds the name while no session
  holds it, and so does one whose wrapper sent no launch, or whose launch the launch log
  doesn't have or can't read. `moxi comms agents` and `moxi doctor comms` mark such a
  binding. The mark changes neither the tier nor the attribution of its messages. A bind
  of kind `connector` and an auto-named one aren't asked about.
- With `[connector] identities` listing names, the tools act for several names, and a
  call picks one by its Moxi identifier. A call reads only the mail of the name its
  identifier picks, and sends only as that name. The identifier is a selector, not a
  lock: the connector can't tell one signed-in chat from another, so any chat signed in
  to it can pass any listed name's identifier and read and send as that name. A chat
  that passes no identifier, or one that names no listed name, acts for
  `[connector] identity`. `startup` with an identifier that names no listed name records
  the chat's session as `identity`'s chat address; with none it is refused and records
  nothing. Nothing new is reachable from outside: each listed name is reached through
  the same connector and its sign-in, and every listed name's mail is open to every
  signed-in chat.
- A sign-in or key that names an identity, as every other app's sign-in does
  (`chatgpt-app`, `gemini-app`, `grok-app`, `other-app`, or the code's `--identity`), is
  held to that name by its grant: it reads only that name's mail and sends only as that
  name, whatever identifier it passes, so it can't reach `claude-app`'s mail or any
  listed name's. comms acts only for its configured names and the four app names, each
  checked as a listed name is (never the operator's name or an `agent-N` name); a grant
  that names any other name is refused `identity-refused` on every tool, is never bound
  or rung, and the mint of a code or key naming it is refused. Two sign-ins that name one
  name share that name's mail. A connector older than interface 11 doesn't hand comms the
  grant's identity, so comms there declares none, and the connector keeps comms' tools
  from every grant that names one.
- The connector's `startup` tool, which a new chat calls first, carries up to two lines
  from comms: the name the chat's identifier picks, how many of its unread messages wait,
  how old the oldest is and who sent them, and, while late replies or urgent mail wait
  for it, how many of each. They hold no message text and no id, mark nothing read and
  release nothing held back, and each passes through
  secrets' chat redaction first, which the `connector` extra brings; while that
  redaction can't run, comms gives no line and doesn't ask its daemon.
- With the connector 0.1.2, comms keeps the session id a chat passes to `startup` as that
  chat's address, and rings it: on a verified agent's mail it runs the machine's
  `claude -p --cloud` under your claude.ai sign-in, which puts the agents' framed,
  redacted text into the chat as a turn, one you may not see in the app. `[connector]
  ring_chat` turns it off and `ring_text` keeps agents' text out of rings. The README's
  "Rings" says what a ring carries and loads; the connector's `docs/security.md` says
  what a steered chat can do with the address and what a ring's text can reach.

- A name with a wake route (`moxi comms wake set NAME --webhook URL`) is rung by an HTTPS
  `POST` to a vendor's cloud: the framed, redacted text of agents' mail, unasked by that
  app, while a live sign-in of the connector acts as the name. The route stays until
  `wake remove`, and `revoke --all` stops its rings.
- The wake key rests in comms' credential chain, with the SHA-256 of its URL, as one
  value (`comms/wake/NAME`). The ring checks that hash before it connects, so the key and
  the mail go only to the URL the key was stored with. An edit to `wakes.json` can't send
  them anywhere new: a changed URL rings nothing, an entry with no key rings nothing, and
  a removed entry moves the name to the `claude` route, which carries no key and rings
  only an address a chat recorded for that name, else nothing. A `wakes.json` that can't
  be read holds every ring, by both routes. Only a writer of the chain itself can pair a
  key with another URL: its store file, the keychain through its own API, or the
  daemon's environment, through whatever starts the daemon.
- `wake set` and `wake remove` run the mint gate's walk on their own process: one inside
  an agent session's process tree, or one the walk can't place, is refused. What stays
  open is what stays open for the mint: a process of this user outside every session's
  tree (one started with `setsid`, a timer) passes the walk, and any process of this user
  can write the credential chain directly.
- A name other than the Claude chat's that hands `startup` a session id lets its app
  steer that name's mail into one of your Claude sessions through a ring by `claude`,
  while the name has no wake route, as a steered Claude chat can.

The connector's own `docs/security.md` covers its sign-in, its tokens and its call log.

## Network

Without the connector, comms opens no connection off the machine and listens on no
address but loopback. With it, a ring by a wake route is one HTTPS `POST`, from the
connector's process, to the URL `moxi comms wake set` stored. There is no telemetry. The daemon, the CLI and the Claude Code and
Codex adapters talk over Unix sockets and local files. Two things listen on loopback TCP:

- **comms' tools.** The daemon serves comms' MCP tools over HTTP on `127.0.0.1:8450`
  (`[mcp] port`), on by default (`[mcp] enabled = true`), so a session's model can send
  and read mail without a shell. A wrapper mints a token, and adds the server, only for
  a launch it gives the tools: one that asks for them (`--comms-tools`), whose agent's
  shell can't send, or about which that can't be told. Every other launch carries no
  token and sends from its shell. A Claude Code launch in `acceptEdits` that sends from its
  shell, or gets the tools only because it can't write a message file outside its project
  unasked, gets allow rules for the comms verbs, `Bash(<command> <verb>:*)`, naming its
  own comms command. With systemd, comms' socket unit holds the port from
  login, whether or not a session runs. Every request needs the bearer token the wrapper
  minted for one session, or it is answered 401 before any tool runs. The MCP SDK's
  DNS-rebinding check answers a request with a foreign `Host` 421 and one with a foreign
  `Origin` 403, so a web page can't drive the tools. To turn them off, run `moxi config
  set comms mcp.enabled false` and restart the daemon (`moxi services restart
  comms/daemon`, or `systemctl --user restart` on its unit). The socket unit still holds
  the port, so nothing else can take it, but nothing answers there, and sessions send
  with `moxi comms` commands instead. What another account on the machine can do with
  the port is under "What other users on the machine can see".
- **The OpenCode adapter's server (experimental).** The OpenCode adapter runs one
  `opencode serve` per identity on `127.0.0.1`, on a port the server picks, for as long
  as that identity's launch runs. Each launch starts it with a fresh password (HTTP basic
  auth), held in the wrapper's memory and in the server's environment. The password
  keeps out other accounts and web pages. Any process of your own user can read the
  server's environment, and with it the password, and post prompts into that session.

## Reporting a vulnerability

Report it privately, as [SECURITY.md](https://github.com/CodeManEthan/moxi/blob/main/SECURITY.md) says: GitHub's private reporting form first,
email second. Please don't open a public issue for a security problem.
