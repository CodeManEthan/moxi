# Configuration

Every setting, environment variable and file location Moxi comms reads, in one place.
The commands run as `moxi comms <verb>`; the internal entry points are
`moxi-comms-daemon`, `moxi-comms-claude` and the like; the Python package is
`moxi_comms`. `moxi install comms` puts the entry points in the `moxi` tool's environment,
and uv puts none of them on PATH, so run one by its path: `"$(uv tool dir)/moxi/bin/<script>"`,
or on Windows, in PowerShell, `& "$(uv tool dir)\moxi\Scripts\<script>.exe"`.

Most installs set nothing at all. With no config file and no variables, comms runs on
the `local` backend. `moxi install comms` provisions it (the operator identity) before
it starts the daemon, and moves comms 0.2's files when it finds them; a move it refuses
fails the install with the reason. While comms 0.2's daemon still runs, the new daemon's
first start does both instead.
`moxi comms doctor` prints what this box resolved and where each answer came from, and
`moxi config comms` prints every key with its value and source.

## Where files live

comms keeps its files in its own five directories under Moxi's roots:

| directory | default on Linux and macOS | holds |
|---|---|---|
| DATA/comms | `~/.local/share/moxi/comms/` | `cards/` |
| STATE/comms | `~/.local/state/moxi/comms/` | `comms.db`, `tokens/`, `codex/`, `opencode/`, `logs/` |
| CONFIG/comms | `~/.config/moxi/comms/` | `config.toml` |
| CACHE/comms | `~/.cache/moxi/comms/` | `message-files/`: message files of sessions with no scratch folder of the launcher's, each removed once it is sent, or after a day |
| RUNTIME/comms | `$XDG_RUNTIME_DIR/moxi/comms/` | `daemon.sock`, each adapter's claim socket (`claim-<key>.sock`), session directories, `opencode/` launch files |

On Windows, DATA, STATE, CACHE and RUNTIME are `moxi\data`, `moxi\state`, `moxi\cache` and
`moxi\runtime` in your local application data folder, usually `%LOCALAPPDATA%`. CONFIG is
`moxi\config` in the roaming one, usually `%APPDATA%`. The sockets are named pipes there,
not files.

On Linux and macOS, with no `XDG_RUNTIME_DIR` and no `MOXI_COMMS_RUNTIME_DIR`, the runtime
root is under the state root, `runtime/`. State and cache directories left under a host
folder by an older layout (`~/.local/state/moxi/<host>/comms/`) are read where they are; a
later release of moxi moves them. `moxi paths comms` prints every directory.

`comms.db` is comms' one store: the record of messages, each name's waiting mail and
cursor, the binding history and the session spans, the identities and the reserved
names. An install that
still has comms 0.2's files (`record.db`, `cursors/`, and `directory.db` and
`bindings.db` under DATA) moves them into it at the first open, and renames each to
`<name>.0.2-moved` in place; `moxi comms migrate --dry-run` says what it would move, and
`moxi doctor` lists the leftovers until you remove them. The move bounds what a name
with no cursor gets by comms 0.2's `[replay] messages` and `hours` when your config sets
them; nothing else reads those keys, and once the files have moved `moxi doctor` shows a
row asking you to remove them.

| variable | what it does |
|---|---|
| `MOXI_COMMS_HOME` | puts all five roots under one directory: `data`, `state`, `cache`, `config` and `runtime` in it |
| `MOXI_HOME` | the same for every Moxi module at once |
| `MOXI_COMMS_DATA_HOME` | the data root |
| `MOXI_COMMS_STATE_HOME` | the state root |
| `MOXI_COMMS_CACHE_HOME` | the cache root |
| `MOXI_COMMS_CONFIG_HOME` | the config root |
| `MOXI_COMMS_RUNTIME_DIR` | the runtime root |
| `MOXI_COMMS_DEVICE` | this device's label in comms' output; it moves no directory |
| `XDG_DATA_HOME`, `XDG_STATE_HOME`, `XDG_CONFIG_HOME`, `XDG_CACHE_HOME`, `XDG_RUNTIME_DIR` | the usual XDG bases, used when the variables above are unset |

A per-root variable wins over `MOXI_COMMS_HOME`, which wins over `MOXI_HOME`, which wins
over XDG.

comms' sockets are `RUNTIME/comms/daemon.sock` and one `RUNTIME/comms/claim-<key>.sock`
per adapter, each replaced by Moxi's short socket path for it when its path is too long
for a Unix socket (a long runtime root, or macOS's long `$TMPDIR`); no variable moves
them. A `MOXI_COMMS_CLAIM_SOCKET` that names a socket anywhere else, or a short path that
no claim file of this comms records as its socket, is refused, naming the variable and
the directory.

## The config file

One file, `CONFIG/comms/config.toml`. Every key is optional, and so is the whole file.
`moxi config comms init` writes it with every key commented out at its default, and
`moxi config comms check` exits non-zero when it does not load. A malformed file, a
retired key or a value of the wrong type is refused with the file, the key and the
fix. An unknown key is refused the same way, unless another copy of comms installed
on this machine declares it: then the key is left out with a warning, and this copy
runs without it. Every other unknown key, a typo included, is still refused. The
daemon refuses to start on a file it refuses. Once it runs, a file that
stops loading leaves it on its last good settings: it logs the error once for each
change of the file, and picks the file up again when it loads.

It holds non-secret values only: comms refuses a file with a key that looks like a
credential (`token`, `secret_value`, `password`, `webhook_url`). Credentials live in the
token store.

```toml
backend = "local"                     # local or mock

[local]
record      = "/path/to/comms.db"     # empty: STATE/comms/comms.db
retain_days = 0                       # keep every message

[threads]
reply_cap = 8                         # replies an open thread takes before it closes

[credentials]
chain = ["env", "keychain", "store"]  # the credential chain, in order
store = "/path/to/tokens"             # empty: STATE/comms/tokens
roles = ["calendar"]                  # role holders this box adds

[policy]
cache_callers = ["operator", "planner@proj"]
labels = { "notifier@proj" = "the notifier, which only sends" }
directors = ["fleet-lead"]            # direct every session that doesn't opt out

[provision]
operator = "operator"                 # the human's identity name

[delivery]
expiry = "24h"                        # how long a send waits before it is dropped

[asks]
person_answers = "require"            # require or off
```

| key | default | override | what it does |
|---|---|---|---|
| `backend` | `local` | `MOXI_COMMS_BACKEND` | which record backend every comms process on this box uses: `local` (a SQLite record) or `mock` (a JSON test double) |
| `[local] record` | `STATE/comms/comms.db` | `MOXI_COMMS_LOCAL_RECORD` | where comms' store lives |
| `[local] retain_days` | `0` | `MOXI_COMMS_LOCAL_RETAIN_DAYS` | `0` keeps every message. Set a positive number of days to trim older messages at daemon start and once a day. Messages with a queue row stay until handled. |
| `[threads] reply_cap` | `8` | | how many replies a thread opened with `moxi comms send --posture open` takes before it closes, unless its opener set its own with `--cap N` or `--no-cap`. A whole number, 1 or more. The send verb reads it at each reply. |
| `[credentials] chain` | `["env", "keychain", "store"]` | | the order the credential chain tries. The steps are `env`, `keychain` (the user's keychain through `keyring`; it runs from the account's default comms home or the moved home named by `[credentials] keychain_home`, and a box with no usable backend misses here) and `store`; anything else, or an empty list, is refused. A write goes to the keychain when it is available, else the store. A file that still has the old `[secrets]` table is refused. |
| `[credentials] keychain_home` | `""` | | a moved comms home that may use the keychain: its state directory, as the credentials row of `moxi comms doctor` prints it. Empty means only the account's default home uses the keychain. Keychain entries carry no home in their key, so the opted-in home shares entries with the account's default home; use `[credentials] keychain_home` only when that home is the comms home in use. |
| `[credentials] store` | `STATE/comms/tokens` | `MOXI_COMMS_TOKEN_STORE` | the token store's directory |
| `[credentials] roles` | `[]` | | role holders this box adds to comms' own four (`reader`, `daemon`, `provisioner`, `operator`). Each keys the token store under its own name; a role not listed is unknown. |
| `[policy] cache_callers` | `["operator"]` | | the identities `moxi comms cache` answers, by qualified name. The list is whole: a box that adds a caller lists `operator` too. |
| `[policy] directors` | `["fleet-lead"]` | | names that direct every comms session on this box that doesn't opt out (`--no-policy-directors`, a roster row's or a launcher seat's `takes_policy_directors = false`), after its launch's own directors. Each directs only while it holds a standing row (`moxi-comms-provision --standing NAME`); `moxi comms doctor` warns for one that doesn't. Written as `--director` is: a bare name is the global identity, `name@scope` is that scope's. A session takes the list as it stands at its launch. Empty turns it off. |
| `[policy] labels` | `{}` | | send-only identities by qualified name, each mapped to the words the send and reply verbs use when they refuse it as a recipient. Without a label it is "a send-only identity". |
| `[provision] operator` | `operator` | | the human's identity name, provisioned at first start |
| `[delivery] expiry` | `24h` | `MOXI_COMMS_DELIVERY_EXPIRY` | how long a sent message may wait undelivered before it is dropped, when the send names no `--expires`: a whole number with `s`, `m`, `h` or `d` (`30m`, `6h`, `3d`), or `never`. The send verb writes the expiry on the message's first line, so a change touches only later sends. Nothing goes back to the sender when a message expires; `moxi comms explain` says `expired`. Read at each send. |
| `[cache] required` | `false` | | makes the daemon refuse to start when the cache module is absent or broken (`moxi install comms --with cache` installs it, once the moxi-cache version it asks for is on PyPI), so the cold-send hold cannot switch off without a word. With it on, a send whose read finds the cache module absent under a running daemon is refused `cache-unread` (exit 75), read at each send. With this off, an absent or broken cache makes every agent read as having no cache: its mail goes at once and the send reports it `unchecked`. Read at the daemon's start, and at each send. |
| `[mcp] enabled` | `true` | | serve comms' tools to sessions over MCP, from the daemon, on `127.0.0.1`. Off, the daemon loads nothing of the MCP libraries and launches get no tools. On, a launch gets them where its agent needs them: it asks with `--comms-tools`, its shell can't send, or that can't be told (README, "Which sessions get comms' tools"); every other launch sends from its shell. Read at the daemon's start; launches follow what the running daemon serves, not the file. |
| `[mcp] port` | `8450` | | the loopback port the tools are served on, 1 to 65535. The address is always `127.0.0.1`. Read at the daemon's start; a launch uses the address the running daemon answers. |
| `[connector] identity` | `claude-app` | | the default name comms' tools in a chat app send and receive as, through the connector: a call that passes no `identifier`, or one that names no listed name, acts for it. A global name, provisioned as a standing name when the connector starts them; never the operator's name. While `identities` lists names it must be a Moxi identifier too. While the connector module is installed, only the connector binds it: a session of another kind that asks for it is refused, and its mail waits. Read at the connector's start, and by the daemon at each bind. |
| `[connector] identities` | `[]` | | more global names the connector acts for beside `identity`, at most 7, each a Moxi identifier (lowercase letters, digits and inner hyphens): not `identity`, the operator's name, an `agent-N` name or a Windows device name. A tool call whose `identifier` is a listed name acts for that name. Each is provisioned as a standing name and bound on its own. `startup` shows the mail line of the name the chat's identifier picks and records its session as that name's chat address. The identifier picks the name; it is not a lock. A name taken out stays a standing name, its mail waiting. While the connector module is installed, only the connector binds these names. Read at the connector's start, and by the daemon at each bind. |
| `[connector] wait_default_s` | `45` | | how many seconds `send_and_wait` waits for a reply when the call names none; 1 to `wait_max_s` |
| `[connector] wait_max_s` | `90` | | the longest a `send_and_wait` call waits, 1 to 99 seconds (Cloudflare ends an answer at 100); a call that asks longer waits this long |
| `[connector] ring_chat` | `true` | | ring the chat's recorded address when a verified agent's mail reaches the identity: one `claude -p --cloud` run starts a turn in that chat with the mail, at most one every ten seconds (README, "Rings"). A ring is a turn of the chat, counted toward your usage. Off, nothing rings, `startup` shows no `[comms]` note, and the mail waits for `check_messages`. Read at the connector's start; `ring_chat` in comms' API reads it at each call. |
| `[connector] steer_words` | `true` | | a message the connector's `send` sends with the operator's own words (its `words` input) goes into the recipient agent's running turn, between two of its tool calls, as mail sent with `--steer` does (README, "The operator's words in a message"). Off, it waits until that turn ends, as everything else a chat writes does; `send`'s `steer: false` makes one message wait whatever this says. Read at each send. |
| `[connector] ring_text` | `true` | | a ring carries the messages' text in comms' frame, redacted and capped. Off, a ring carries only Moxi's fixed notice (how many messages wait and from whom), and the chat reads them with `check_messages`. Read at the connector's start. |
| `[connector] claude` | `""` | | the `claude` command a ring runs, or its path. Empty: `claude` on PATH, searched at each look. Set it where the connector's service environment has no `claude` on PATH. Read at the connector's start. |
| `[connector] ring_alert_to` | `[]` | | names told, besides `[policy] queue_owner`, when mail can no longer wake the chat: its session was refused as archived or not found, rings to it fail, or the `claude` command can't be found or started (README, "Rings"). One message each time, and never to `[connector] identity` itself. A bare name is global, `name@scope` names that scope. Read at each alert. |
| `[words] from` | `[]` | | names, besides the connector's (`[connector] identity` and `identities`), whose messages may carry the operator's own words on a `::words` line (README, "The operator's words in a message"). A name counts only for a message it sent while bound as a standing identity (`moxi-comms-provision --standing NAME`). A bare name is global, `name@scope` names that scope. Read at each use. |
| `[replay] messages` | `50` | | read only when comms 0.2's files move: a name with no cursor gets at most this many of its messages as waiting mail; 1 or more |
| `[replay] hours` | `24` | | read only when comms 0.2's files move: a name with no cursor gets none of its messages older than this; 0 or more |
| `[archive] record` | `""` | | an older comms' record file (its `record.db`), read in place and never written. `moxi comms history` and a session's `history` tool list its `#names` messages before comms.db's (the tool's state for one is `archived`, and its `skip` pages back past the name's newest messages), and `reply` and every read of one message by id find a message whose id comms.db skipped for it: at its start the daemon moves comms.db's message counter past the older record's last id once, and records the range in comms.db. `moxi comms explain <name> <id>` of such a message, once the older record holds it as a `#names` message, reads the older record's queue for the name and the name's cursor file beside it (`cursors/local/<name>.json`, read only), says whether that cursor stood at or past the message or short of it, and says that the older daemon's memory of its delivery is gone. An older id that comms.db had already used before the move names comms.db's own message by id: `reply`, `explain` and every other read by that id reach comms.db's message, and a reply copies its audience. The older message under such an id is reached through `history` only. Read at the daemon's start, and by each verb. |
| `[archive] identities` | `""` | | an older comms' identities file (its `directory.db`), read in place and never written: every identity it marks retired is refused at bind and as a recipient, as one comms.db retired is. Read at the daemon's start, and by each verb. |
| `[asks] person_answers` | `require` | | while a module answers `moxi.comms.asks` (one that keeps questions, such as Moxi rounds): `require` refuses a send or reply to a person other than the chat whose typed `--posture` is `once`, `open` or `optional` and that names no question with `--ask` or `--asks`, where its project keeps questions. After a reply posts, comms hands it to the module when a person sent it or it carries the operator's words, whoever sent it. Comms teaches the two options in its context block, its tools and `--help`. `off` does none of that, and `--ask` and `--asks` are refused. Read at each send; the tools' descriptions at the daemon's start. |
| `block` | `false` | | stops all routing: while it is true the daemon neither delivers to nor routes from any identity, and `moxi comms send` says so and sends nothing. Read at every use, so a change needs no restart. |
| `[codex] defaults`, `[codex] agents` | `{}` | | the Codex roster (experimental, below) |
| `[opencode] defaults`, `[opencode] agents` | `{}` | | the OpenCode roster (experimental, below) |

Retired keys, still declared so a file that sets one is told what to do: `[claude]
channel` (comms passes Claude Code no channel),
`[policy] never_held` (no sender is exempt from the cold-cache hold) and
`[policy] next_turn_refused` (`--held` is accepted for every recipient).
The old `[provision] slots` key and roster `slot` key are also retired; remove them.
Remove all retired keys. `[connector] wait_default` and `wait_max` are renamed
`wait_default_s` and `wait_max_s`; a file that sets an old name is refused, naming the new
one.

### Choosing the backend

The backend is the first of: a command's `--backend` flag, `MOXI_COMMS_BACKEND`,
`backend` in the config file, then `local`. `mock` is a test fake; nothing picks it
unless you name it, and it needs `MOXI_COMMS_MOCK_BACKEND`.

`moxi-comms-daemon` refuses to start when its `--backend` flag names a different backend
from the one the environment and config resolve, because every other comms process
resolves without a flag. The exception is `--backend mock --backend-store <file>`.

A daemon on `local` whose store isn't provisioned provisions it before it listens:
the operator identity `[provision] operator`, which is what
`moxi-comms-provision` makes with no flags. A token store that has lost tokens
the store expects is a refusal, not a first start (see [security.md](security.md)).

### The Codex and OpenCode rosters (experimental)

The Codex and OpenCode adapters each read a roster of the identities they run, from the
config file's `[codex]` and `[opencode]` tables:

```toml
[codex.defaults]
sandbox = "workspace-write"

[codex.agents."planner@proj-a"]
cwd  = "/home/me/proj-a"

[opencode.defaults]
model = "opencode/big-pickle"

[opencode.agents."reviewer@proj-a"]
cwd  = "/home/me/proj-a"
```

On Windows, write a roster folder in single quotes (a TOML literal string) or with
forward slashes. If its name contains an apostrophe, use forward slashes.

A row's `takes_policy_directors = false` opts that agent out of `[policy] directors`; it
keeps its own `directors`. A roster launch takes `[policy] directors` from the box's own
config even when `--config PATH` names another file.

A row's `steered_by` says whose mail sent with `--steer` goes into that agent's running turn:
`"anyone"`, `"director"` (the default) or `"nobody"`, as `--steered-by` does on a launch.
Any other value (another word or case, an empty
text, a list, `true`) is refused by `moxi config set` and `check`, and by a launch from a
file edited by hand, before anything starts. The row's `directors` lead it. A row with
none of its own is led by the agent whose session ran the roster launch, if any.
OpenCode takes no message mid-turn, so there the row's setting is kept, stamped
and printed, and every message waits for the turn's end. An older comms refuses a row
that carries `steered_by`, as it refuses any key it doesn't know.

```toml
[codex.agents."planner@proj-a"]
cwd        = "/home/you/proj-a"
directors  = ["main"]
steered_by = "director"
```

`[codex.defaults]` holds only `sandbox`, and `[opencode.defaults]` only `model`; a row
that names its own takes none from the defaults. Every other key, `directors`,
`takes_policy_directors` and `steered_by` included, is set on each row: each is one
recipient's grant. The key lists are in `adapters/codex_roster.py` and
`adapters/opencode_roster.py`.

An OpenCode row cannot name `binary`, and the wrapper has no `--opencode` flag. Moxi
turns finds `opencode` on PATH and then in OpenCode's installer directory. To pin a
version, put it first on PATH. The OpenCode wrapper's bind wait is fixed; it has no
`--ready-wait-s` flag.

## Other variables

| variable | | what it does |
|---|---|---|
| `MOXI_COMMS_OPERATOR` | public | set in your own terminal to send as the operator, the human. Its value is the operator's user id, `pr-` included, which `moxi install comms` prints on its `operator:` line each time it runs (`moxi install comms --setup-only` prints it and installs nothing). The lane also needs the operator token in the store. No session inherits it: the comms wrappers and the launcher take it out of the environment they start. A shell that also carries `MOXI_COMMS_NAME`, or that runs inside an agent's session, is refused, except where that session's claim holder answers that the shell is inside it: the send then goes out as that session's name, the stamp is ignored, and the command says so. `moxi comms whoami` prints `operator` where the lane would send. The page's send box reads it from the page server's environment, and without it sends as the one operator comms' directory holds (see the README's "Who the page's send box trusts"). |
| `MOXI_COMMS_SECRET_<KEY>` | public | the `env` step of the credential chain. `<KEY>` is the secret id upper-cased, with every run of non-alphanumerics folded to one underscore: `comms/operator/token` reads `MOXI_COMMS_SECRET_COMMS_OPERATOR_TOKEN`. |
| `MOXI_COMMS_MOCK_BACKEND` | test | the JSON store of the `mock` backend |
| `CLAUDE_CONFIG_DIR` | Claude Code's | where a reader finds Claude Code's transcripts (`projects/` in it); default `~/.claude` |

## The identity stamp

The wrappers stamp these into the process they start. A send's identity comes from
the session's claim socket, `MOXI_COMMS_CLAIM_SOCKET`, and from nothing else: only a live
session holding a name sends under it. `MOXI_COMMS_NAME` and the variables beside it are
read by `whois`, `explain`, `cache` and comms' listener when there is no claim socket,
and by a refused send to name the identity the stamp claims; a stamp alone sends
nothing. You don't set these by hand, except to drive a test identity from a shell.

| variable | what it does |
|---|---|
| `MOXI_COMMS_CLAIM_SOCKET` | the session's claim socket, served by its adapter (the Claude shim, `moxi-comms-codex`, `moxi-comms-opencode`) or by a module's own process that holds a binding. `moxi comms send`, `moxi comms reply` and `moxi comms whoami` read the identity there, and only from a process inside that session |
| `MOXI_COMMS_NAME` | the identity's name |
| `MOXI_COMMS_SCOPE` | its scope (a project name), or `global` |
| `MOXI_COMMS_GLOBAL` | `1` for a global identity |
| `MOXI_COMMS_DIRECTORS` | the identity's directors, qualified, comma-separated: its launch's own, then the box's policy directors it takes |
| `MOXI_COMMS_POLICY_DIRECTORS` | the part of `MOXI_COMMS_DIRECTORS` only `[policy] directors` gave |
| `MOXI_COMMS_STEERED_BY` | whose mail sent with `--steer` goes into the session's running turn: `anyone`, `director` or `nobody`. New launches stamp one and default to `director`. An older session without a stamp keeps the behavior it launched with |
| `MOXI_COMMS_LEAD` | the session's lead, qualified, from `--lead` or the agent whose session ran the launch command; unset when there is none, or when the launch declared a director. It counts for steering alone |
| `MOXI_COMMS_PROJECT` | the project key the wrapper computed; also an override of it |
| `MOXI_COMMS_MESSAGE_FILE_DIR` | `cwd` when the session writes its message files in its working folder: it has no comms tools and isn't shown to write outside its project unasked. Unset, they go in the launcher's scratch folder or comms' own |

A Claude session's adapter states the session id the launch named to `claude` from the
moment it binds, and takes the id Moxi turns reports from its first look at the session's
endpoint on; it never takes an inherited `CLAUDE_CODE_SESSION_ID`. A launch that resumes a
session without naming its id states none until that look.

## Moxi turns' settings comms depends on

comms' listener gives a Claude session its start context and roster changes through Moxi
turns, which waits at most its `listen.wait_ms` (2000 by default) for every listener of an
event and drops a late answer. The listener's own answer, its query to comms' daemon and
any wait for a new adapter's word together, takes at most 1.5 s, so keep
`listen.wait_ms` above 1500. Set lower, a slow or stopped daemon costs a
session its whole start context, where it would have had the context block and a line
saying comms was offline.
