# Page servers: loopback

loopback (`moxi_ui.loopback`), ui's page-server base, is what every Moxi page server is
built on. A module that shows a page in the browser declares its routes as data, and
loopback serves them: it checks every request, dispatches it to the module's handler, cuts
the answer to the declared shape, serves the page's static files, and starts, idles out
and stops the server the same way for every module. Moxi's UI shell, the one origin the
browser talks to, uses the same check on its own listener and reaches each module's page
server through the runtime file and the connection functions here. It has no command and
no settings of its own.

The threat model: module pages are trusted code like their Python half; Moxi defends
against the network and other users on the machine, not a module you chose to install.

## The request check

Every request passes one check, `check(view, profile)`, before anything else sees it. A
module's page server runs it with an `upstream` profile, and the shell with a `browser`
profile:

1. **Host.** On TCP a module server accepts only `Host: 127.0.0.1:<its port>`, which holds
   against DNS rebinding.
2. **OPTIONS** is refused, so no CORS preflight ever passes.
3. **Browser headers.** A module server refuses any request that carries `Origin`,
   `Cookie` or a `Sec-Fetch-*` header: the shell strips them, so a request that still has
   one came straight from a browser. The shell's own listener applies Origin and Fetch
   Metadata rules instead.
4. **The token.** A module server needs `X-Moxi-Token`, the token in its runtime file.
5. **The table.** A path or method the page doesn't declare is an empty 404, an act
   without `Content-Type: application/json` is a 403, and so is an upload without
   `Content-Type: application/octet-stream`. A browser sends neither type to another
   site without a preflight, which gate 2 refuses.

Gates 1 and 3 don't run on a Unix socket, which no browser can open and which lives in a
directory only you can enter. Every listener binds loopback only.

### The person mark

The shell records whether the terminal that opened a browser session or paired a phone
passed the core's person test. For a marked session it adds `X-Moxi-Person: 1` to the
request it proxies to a page server. For every other session it adds nothing. A browser's
own header never reaches upstream.

ui interface 4 exposes `moxi_ui.api.person()`, which is true only while a handler serves
one marked request, and the names `PERSON_HEADER` and `PERSON_ENV`. `PERSON_ENV` is
`MOXI_UI_PERSON`, the mark Settings puts only on its own `moxi config` write child. A
page server does not infer a person from the header itself; it reads `person()`.

### The gateway profile

The UI shell's second listener, the one a tunnel forwards a phone to, runs a third
profile: `gateway(table, *, session, host, port, fallback=None)`. `host` is the name the
tunnel gives the box and `port` the outside port the phone uses.

- **Host.** Exactly one `Host` naming `host`, in any case, with no port or with `port`.
  `127.0.0.1`, `localhost` and every other name are refused, on a Unix socket too, since
  the tunnel forwards a browser's request there.
- **Origin.** An act needs `Origin: https://<host>:<port>` (no `:<port>` when it is 443)
  and, when it is sent, `Sec-Fetch-Site: same-origin`. Reads, files and navigations follow
  the shell profile's rules with that origin.
- **No token.** A request that carries `X-Moxi-Token` is refused, so no route meant for the
  CLI or the doctor answers on this listener.
- **No proxy headers.** The check reads no `X-Forwarded-*`, `Forwarded` or `Tailscale-*`
  header: any local process can send those straight to the listener.
- The session callable and the fallback work as on the shell's profile.
- **The marked refusal.** When the session callable turns a request down, `guard`'s 403
  carries `Moxi-Refused: session`. No other refusal carries it, on this profile or
  another, and the gateway's router takes the header out of every answer it sends, a
  module's included. A page on the phone can so tell a session that ended from one read
  that was refused.

A host that is not a DNS name, or is `localhost`, a `.localhost` name or an address, and
a port outside 1 to 65535 raise `ValueError` when the profile is built.

Every answer the base sends, refusals and 500s included, carries one fixed header set: a
strict Content-Security-Policy, `nosniff`, `no-referrer`, same-origin opener and resource
policies, a Permissions-Policy that turns off the camera, microphone, location, USB and
payment, and `Cache-Control`. Two answers uvicorn sends on its own carry none of it: its
400 for a request it can't parse, and its 503 when all 128 of a server's connections are
open. The shell adds whatever header of the set an answer lacks before the browser sees it.

`response_headers(..., policy="gateway")` gives the same set with the policy the phone's
listener uses: the fixed policy plus `manifest-src 'self'` and `worker-src 'self'`, and
nothing else, so the phone can install the app and register its worker. `policy="page"`,
the default, is the fixed policy. A `Content-Security-Policy` in `extra` is refused under
either, so no caller writes or rewrites a policy of its own.

## Declaring a page

A module announces its page with one line in its announcement (the module named by its
`moxi.modules` entry point):

```python
PAGE = "moxi_usage.page:PAGE"
```

and declares it in a module that reaches only this base, through ui's API:

```python
# moxi_usage/page.py
from moxi import modules

_ui = modules.load("ui", interface=3)
if not _ui.ok:
    raise ImportError(f"usage's page needs the ui module: {_ui.reason}")
lb = _ui.api.loopback

PAGE = lb.Page(
    routes=(
        lb.Route("/api/summary", "read", "moxi_usage.pagehandlers:summary",
                 query={"days": lb.Field("int", required=False, max=366)},
                 returns={"total": lb.Out("int"), "log": lb.Out("string", mark="path")}),
        lb.Route("/api/refresh", "act", "moxi_usage.pagehandlers:refresh",
                 body={"force": lb.Field("bool", required=False)},
                 returns={"ok": lb.Out("bool")}),
        lb.Route("/api/events", "read", "moxi_usage.pagehandlers:events", stream=True,
                 topics={"today": lb.Out("table", items={"total": lb.Out("int")})}),
    ),
    assets="web",
    health="moxi_usage.pagehandlers:health",
)
```

- A path is literal and matched exactly. A `read` is a GET, an `act` is a POST with a
  JSON object body, and an `upload` is a POST whose body is a file (see "Upload routes"),
  so no GET ever acts.
- Every query and body key is declared by a `Field`. An unknown or mistyped key is a 400
  that names the key and never repeats the value.
- Every answer is cut to `returns` before it is sent, at every depth. A key the handler
  added but `returns` doesn't declare is dropped and logged. A `null` is sent only for a
  key declared with `nullable=True`. A `null` for any other key, or a value of the wrong
  type, is refused rather than cut, and the request gets a 500.
- An `Out` may carry a mark, which only the gateway acts on, on the way to the phone:
  `redact` sends `null`, `path` sends a handle that shows the path's last segment, and
  `scrub` sends the text with each host path in it cut to its last component
  (`hooks /home/you/code/app` reaches the phone as `hooks app`, `run:/home/you/bin/x` as
  `run:x`, and `hooks C:\Users\you\code\app` as `hooks app`). `path` and `scrub` go on a
  string. A path `scrub` finds starts with `/`, `\` (a UNC path `\\server\share\x`, a
  rooted `\x`), `~`, or a drive letter with its separator (`C:\`, `c:/`), at the start of
  the text or after a character that isn't a letter, a digit, `_`, `.` or `-` (so after
  whitespace, `:`, `=`, a quote or a bracket). The forms are the same on every system.
  Since a folder name may hold spaces, a path runs through the end of the last later word
  in the text that holds a `/` or `\`, and, when no later word holds one, to the end of its
  own word. That costs words, on every field the mark is on, prose as much as names:
  everything from a host path through the text's last word holding a separator goes,
  other paths and plain words between them included. `hooks /a/x and /b/y` sends `hooks
  y`, and `Should the hook at ~/.claude/hooks/x.py read/write the cache?` sends `Should
  the hook at write the cache?`. A sentence may lose words; no piece of a path reaches the
  phone. Weigh that before you put `scrub` on a field of sentences. A relative path, a
  variable (`$HOME/x`) and a path glued to a letter, a digit, `_`, `.` or `-` (`-I/usr/x`)
  are sent as they are, unless a host path before them in the text takes them. Mark a
  value `redact` when it may hold a path in another form.
- Handlers are `"package.module:function"` strings, so the shell and tests read the table
  without importing handler code. A handler is `def fn(call) -> dict` or
  `async def fn(call) -> dict`. A plain `def` runs on a worker thread. `call` carries the
  checked `query` and `body`, the module name, and `busy(name)`, which holds the idle exit
  while work runs. A handler may return `Accepted(status_path)` (202), or raise
  `Conflict(text)` (409), `Refused(text)` (422) or `BadRequest(key, reason)` (400, for a
  body its `Field`s can't refuse alone, such as two lists of unequal length; it names the
  key, never the value). Anything else it raises is a 500.
- `assets` names one flat directory of static files in the page module's package. That is
  the package whose code builds the `Page`, so a page built by a helper in another package
  names its own with `Page(..., package="moxi_usage")`; without it the base looks in the
  helper's package. `/` serves its `index.html`. A page's own files use relative URLs, so
  they work under the shell's `/m/<module>/`.
- A page has at most one stream route. It sends server-sent events for the declared
  `topics`: the current value of each topic first, then each later change. Handlers feed
  it through `Topics(...).publish(name, value)`, and `Snapshot` rebuilds a topic's value
  once for a burst of changes and publishes it only when it changed.
- `idle_s` (default 300) is how long the server stays up with nothing open. `budget`
  (default `{"rss": "120M", "fds": 64}`) is carried in the export for whoever watches the
  process. On Windows the shell samples a page server's open handles, not its fds, and
  never compares them with `fds`.

### Confirmed acts

An act that changes something the user should confirm twice, such as stopping a service,
is declared as a confirmed act. It runs at most once for each key its caller sends:

```python
Route("/api/status", "read", "moxi_usage.pagehandlers:status",
      query={"job": Field("string")}, returns={"state": Out("string")}),
Route("/api/stop", "act", "moxi_usage.pagehandlers:stop",
      body={"name": Field("string")}, returns={},
      confirmed=True, status="/api/status"),
```

- `confirmed=True` is allowed only on an act, and a confirmed act names `status`: a read
  route of the same page, not a stream, whose query declares a string `job` key. If the
  gateway reaches the act (`gateway=True`), it must reach the status route too, so a phone
  that started an act can see how it went. A desk-only act may name a status route of
  either reach. `Page` refuses a page that breaks any of this.
- Each request to a confirmed act carries one `Idempotency-Key` header: exactly 43
  characters of letters, digits, `-` and `_`, the shape `secrets.token_urlsafe(32)` makes.
  A missing key, a key sent twice or a key of another shape is a 400 that names the
  header, `{"error": "missing header: Idempotency-Key"}` (or `repeated header`, `malformed
  header`), and never repeats the value.
- The handler gets the key as `call.key` and returns `Accepted(f"/api/status?job={id}")`,
  which is sent as 202 `{"status": "/api/status?job=..."}`. A confirmed act that returns
  anything else, a plain dict included, is a 500 and is logged.
- The base keeps a map of the keys it has run, for the server's life. A key reaches its
  handler at most once while the map holds it. The same key sent again while the first
  request still runs is a 409, `{"conflict": "this act is still running"}`. Sent again
  after it finished, with the same path and body, it gets the first answer again, a 202,
  4xx or 500, and no handler runs. Sent with another path or another body, it is a 422,
  `{"refused": "this Idempotency-Key was used for another request"}`. The map keeps the
  1,024 most recently finished keys; an older one is a new key again, and the module's own
  job records say what a second run does.
- A request answered before its handler would run (a 503 when 32 requests are already
  in, a 413 or 400 for its body, a 400 for its key) claims nothing, so the same key sent
  again is judged as new. A handler cut short by a stop keeps its key, with a 500, since it
  may have acted.
- The export carries `confirmed` and `status` for every route, so the shell reads them as
  data. A plain act may also carry one key of the same shape. The base checks it and puts
  it in `call.key`, but keeps no replay result; the handler owns any replay rule. Without
  the header, a plain act gets `call.key = None` and works as before.

### Jobs

A handler has to start its answer within the 30 seconds the shell gives a page server.
An act that may wait longer, on a lock, a supervisor or the network, runs as a job: the
handler hands it to a thread of the page server's own and answers 202 at once, and the
page reads the job through its status route. ui's interface 5 adds the runner,
`moxi_ui.loopback.jobs`, which a page module reaches as
`moxi.modules.load("ui", interface=5).api.loopback.jobs`:

```python
lb = moxi.modules.load("ui", interface=5).api.loopback
JOBS = lb.jobs.Jobs(lb.busy, name="moxi.usage.page")

def _stop(report, name):
    report({"step": "stopping"})
    ...
    return lb.jobs.Ended("done", {"step": "stopped"})

def stop(call):                                  # the confirmed act
    name = call.body["name"]
    try:
        JOBS.submit(call.key, "stop", name, lambda report: _stop(report, name))
    except lb.jobs.JobReused:
        raise lb.Refused("this press was already used for another act") from None
    return lb.Accepted(f"/api/status?job={call.key}")

def status(call):                                # its status route
    found = JOBS.get(call.query["job"])
    return {"state": found.state if found else "unknown"}
```

- `Jobs(hold, *, name, keep=1024)`. `hold` is the base's `busy`, so each job holds the
  idle exit from `submit` until it ends, a job waiting behind another too, and the server
  never stops between a 202 and the act. `name` names the job thread and the logger.
- One thread runs the jobs, one at a time, in the order they came. It starts with the
  first job and stays for the process's life.
- `submit(job, act, ident, work, *, single=False)` returns `(record, queued)`. `job` is
  the job's id, for which a confirmed act has `call.key`; `act` and `ident` say what it
  does and to what (`ident` may be None). An id the runner holds already, sent for the
  same `act` and `ident`, gives that job's record and queues nothing, so a second press
  runs nothing. Sent for another act or `ident`, it raises `JobReused`, and nothing is
  queued. With `single=True`, while a job of the same `act` still waits or runs, that
  job's record is returned and nothing is queued: one check at a time, whoever asks.
- `work(report)` runs on the job thread and returns `Ended(state, value)`. `state` is
  `done`, `failed` or `refused` (nothing was changed), and `value` a mapping of the act's
  own, of values the status route can send. `report(value)` replaces the record's value
  while the work runs, so the page can show each step as it is taken.
- Work that raises, or returns anything but an `Ended`, ends `failed`. The record keeps
  the value reported last and carries the exception's class name in `raised`. The
  exception's text goes to the log only, since it may hold a path or a secret.
- `get(job)` returns the record, a `Job`, or None: `job`, `act`, `ident`, `state`
  (`running` from `submit`, then how it ended), `value` and `raised`; `as_dict()` gives
  the six as a dict. Records live in memory for the server's life: every running job and
  the 1,024 that ended last. An older id is a new job again.
- A server that stops while a job runs abandons it, and no record is left. An act is
  therefore a row of steps that each leave a true state, and the page reads that state
  again when its status route answers `unknown`.
- `close(wait_s)` ends the thread once the jobs queued before it have run. It is for
  tests, so that no job runs on into the next test.

### Upload routes

A route whose body is a file, such as an export a person drops on a page, is an upload
route:

```python
Route("/api/uploads/file", "upload", "moxi_usage.pagehandlers:take_file",
      query={"run": Field("string", max=64), "n": Field("int", max=100000)},
      returns={"size_bytes": Out("int")},
      upload_cap_bytes=2048 * 1024 * 1024, upload_dir="incoming"),
```

- `upload_cap_bytes` is required: a whole number of bytes, at least 1, with no default,
  no unlimited value and no 1 MiB ceiling. A body is a 413 as soon as it passes the cap,
  or at once when its `Content-Length` says it will.
- `upload_dir` names the route's folder by one segment of lower-case words joined by `-`,
  never by a path. The base makes it under the module's own state directory with
  `moxi.files.private_dir`: mode 0700 on Linux and macOS, and on Windows an access list
  that grants only you, protected from its parent's, passed on to what is made inside, and
  read back. A folder that can't be made private refuses the upload (500) with nothing
  written.
- The request is a POST with `Content-Type: application/octet-stream` and the file as its
  whole body. The base writes the body, as it arrives, to a new file in the folder,
  created there and never opened over one that exists (0600 on Linux and macOS, the
  folder's list on Windows), so the body is never held whole.
- A page sends it with `upload(module, path, file, onProgress)` from `/m/ui/client.js`:
  the query goes in `path` (`"api/uploads/file?run=...&n=1"`), the file is a `Blob`, and
  `onProgress(sent, total)` hears the bytes sent as the body goes. It sends the key and
  the Content-Type above and resolves as `api` does, with the status and the answer's
  JSON (status 0 when no answer came).
- The handler gets `call.upload`, an `Upload` with the file's `path` and `size_bytes`,
  and the checked query. The file is the handler's from then on: it moves or removes it.
- Nothing is left behind: a body refused with 413, a client that goes away mid-body, a
  body that ends short of its `Content-Length` (400) and a handler that raises each have
  their file removed before the answer; a handler cancelled when the server stops has its
  file removed too.
- An upload route takes no `body` fields and no `body_cap`, is never confirmed, never
  streams, and has its gates as an act's: the shell needs your sign-in and its key.
- The gateway never reaches an upload route: `Page` refuses one with `gateway=True`, with
  no setting or flag to change that, so a phone uploads nothing. The shell's proxy sends
  the body to the page server as it arrives, and counts its 30 s to the answer's first
  byte from the body's end.
- The export carries each route's `upload_cap_bytes`, null on every other kind, so a page
  can refuse a file past the cap before sending it.

A page module reaches this as `moxi.modules.load("ui", interface=3).api.loopback`, and
imports nothing else outside the standard library and the core.

The runner and the export command load each page through `moxi.modules.load`, which
imports the module's package `__init__`, its announcement and its `API` module, and listing
the assets imports the package `__init__` again. So a page module keeps its handler imports
out of its package's `__init__`, its announcement and its `API` module. Otherwise reading
the page's table imports its handlers too.

`gate_matrix(page)` is a test helper. It sends each route the requests the base must
refuse (the wrong method, an unknown key, no token, an act without JSON, an upload
without `application/octet-stream`, and a request refused at the Host, OPTIONS and Origin
gates), checks each status, runs no handler and makes no upload folder.

## Running a page server

A page server is started one way:

```sh
python -P -m moxi_ui.loopback.serve <module>
```

with the environment's own Python, from a working directory that exists and that only you
can write. The shell starts it on the first request for the module's page. `-P` keeps the
working directory off the import path, so a planted `moxi_ui/` or `uvicorn/` there is
never loaded. Started without `-P`, the runner exits 3 before it imports anything outside
the standard library.

- It creates the module's runtime directory, private, and works from there. On Linux and
  macOS it listens on a Unix socket in that directory. On Windows it listens on TCP on
  `127.0.0.1`, on a port the system picks, with `SO_EXCLUSIVEADDRUSE` so no other user can
  bind over it. `--tcp` gives the Windows listener on Linux and macOS, for debugging.
- It holds `page.lock` for its whole life, so only one server per module runs. It writes
  `page.json`, readable only by you, with a fresh token, the socket or port, and a fresh
  `server_id`. Then it prints one line, `ready <server_id>`, and from then on its stdout
  goes to stderr.
- stdin is its lifeline: when the starter closes it, the server stops. `--no-lifeline`
  is for running it by hand, and `--idle-s SECONDS` shortens the idle exit for tests.
- stderr is its log. `MOXI_<MODULE>_LOG_LEVEL=info` shows the start and stop lines, and
  `debug` one line per request, never with a query string or a header value.
- Exit codes: 0 for a stop, 1 for an error (or a stop the watchdog had to end), 2 for
  usage, 3 when refused (no `-P`, a runtime directory that isn't private, a page that
  can't be served), and 75 when another server holds the lock.

It stops when nothing has been open for the page's `idle_s`, when its lifeline closes, or
on SIGTERM, Ctrl-C or Ctrl-Break, and every stop is bounded. From the stop decision it
answers no new proof (below) and closes its listener. It still serves one request: the
next one on a connection whose proof it answered in the last 0.5 s. Every connection is
closed by 1.5 s after the decision, and the process is gone by 2.5 s, which is inside the
3 s a new server waits for the lock. A plain `def` handler still running at the stop is
abandoned, not waited for, so work that must outlive a stop doesn't belong in a page
handler.

### Connecting to one

`call(info, method, path, body=None, *, timeout=5.0)` sends one JSON request and returns
`(status, data)`. `open_connection(info)` returns an asyncio stream pair. `info` is the
`RuntimeInfo` that `read_runtime(module)` gives. Both first prove the server: they send
`GET /api/prove` with a fresh nonce and no token, and the server answers with an HMAC,
keyed by its token, of the nonce and its `server_id`. Only on a match do they send the
request, with the token.
Otherwise they raise `NotOurServer` and send nothing, so a stranger who binds a dead
server's TCP port learns nothing. `call` sends at once. A caller of `open_connection`
sends its first request within 0.25 s of the return, or opens a new connection, so it
falls inside the 0.5 s a stopping server keeps for it.

### In process

The shell serves its own page with the same parts, without a runner: `app(page, module=...,
server_id=..., prefix=...)` is a page's whole server as an ASGI app, `guard(inner,
profile)` runs the check in front of it, and `serve(app, sockets, should_exit=...)` runs
uvicorn on sockets the caller bound. `app` answers 403 to any request `guard` didn't pass.
`serve(..., head_limit=...)` raises how much of an unfinished request head the listener
buffers (h11's 16 KiB by default). The shell's browser listener raises it to 4 MiB, and
each connection holding an unfinished head may then cost that much memory: 128
connections at 4 MiB is up to 512 MiB.

A process with two listeners has one signal owner. `serve` points SIGTERM, SIGINT and
SIGBREAK at its own `should_exit` and puts the old handlers back when it returns; a
second listener's `serve(..., signals=False)` installs no handler and restores none, so
starting or stopping it leaves the first listener's signal handling as it was. Its caller
sets that listener's `should_exit` itself.

`serve(..., peer=True)` tells each request which process is at the other end of its
connection. The peer credential is read once, when the connection is made, and every
request on that connection gets the scope key `"moxi.peer"`, `{"uid": <int or None>}`. The
uid is the peer process's on a Unix socket on Linux (`SO_PEERCRED`) and macOS
(`LOCAL_PEERCRED`); it is None on TCP, on Windows and when the read fails. Each connection
keeps its own copy, apart from the state uvicorn shares between connections, so no
request sees another connection's peer, and nothing a client sends sets the key. Without
`peer=True` the scope has no such key.

A listener's socket comes from `bind_unix(path)`, which first checks the socket's own
directory with `check_private_dir(path)` (owned by you, no group or other bits, not a
link; `NotPrivate` otherwise) and unlinks a stale socket, or from `bind_tcp(port)` on
`127.0.0.1`, with `SO_EXCLUSIVEADDRUSE` on Windows and `SO_REUSEADDR`, never
`SO_REUSEPORT`, elsewhere, so no second socket can hold its port.

## The export command

```sh
python -P -m moxi_ui.loopback.export <module>...
```

prints one JSON object, keyed by module: `{"ok": true, "export": {...}}` with the module's
routes, their fields and shapes, whether each is a confirmed act and its status route, its
topics, its asset names and its budget, or `{"ok":
false, "error": "..."}` for a module with no `PAGE`, a broken target, a refused
declaration or a refused asset table. It exits 0 when every module was read, 3 when any
was refused, and 2 with no module named. The shell runs it in a fresh process to learn
every module's table without importing any module's code into itself. It builds the table
with the same function the runner serves from, and resolves no handler.

## Limits

On Windows, or with `--tcp`, another user on the machine can open connections to a page
server's port. Nothing they send keeps a server alive or stretches a stop. But while a
server runs they can fill its 128 connections, and it then answers 503. The shell reads
that as a server that is stopping and starts another, which exits 75 because the lock is
still held. So the page is down for as long as they hold the connections. And if the
server's event loop, or the caller's own, stalls past 0.25 s just as an idle stop is
decided, an act sent on a just-proved connection can be dropped unread, and the page shows
a failure for an act that never ran. Neither leaks data or runs code as you.

## Platforms

Linux, with Python 3.12 or later. The server also has macOS and Windows code, which
nobody runs yet: treat both as untested. Linux and macOS serve on a Unix socket; Windows
serves on loopback TCP.

## Install

It comes with moxi-ui.

## License

MIT. See [LICENSE](../LICENSE).
