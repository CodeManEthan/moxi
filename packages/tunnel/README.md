# moxi-tunnel

Moxi's tunnel module gives a loopback service an address that something off the box can
reach. A module declares a target, a loopback port held in one of its settings and a reach
(`own-devices` or `public`), and `moxi tunnel add <target>` turns it on through Tailscale
Serve, Tailscale Funnel or a Cloudflare named tunnel. Tunnel records what it applied, in
`applied.json` in its state directory, and removes only that.

| reach | default provider | who can reach it |
|---|---|---|
| `own-devices` | Tailscale Serve, on the target's own port | your tailnet |
| `public` | Tailscale Funnel, on 443, 8443 or 10000, one target per port | the internet |
| either, with `--provider cloudflare` | your Cloudflare named tunnel, on 443 | the internet |

Tunnel authenticates nothing. The module behind the address checks every call itself.

## Install

Linux, Python 3.12 or later, and [uv](https://docs.astral.sh/uv/). tunnel also has
macOS and Windows code (see Platforms below), which the repository's CI tests without
gating. On Windows, `moxi tunnel add`, `status`, `remove` and `moxi doctor tunnel` have
been run by hand with Tailscale Serve as a standard Windows user; treat macOS as
untested.

```sh
uv tool install moxi
moxi install tunnel
```

The first line installs `moxi`, the core, whose README covers the `moxi` command. The
repository, [CodeManEthan/moxi](https://github.com/CodeManEthan/moxi), lists the other
modules.

Tunnel needs only the core; an agent's own server (below) needs services too. For Tailscale it needs the `tailscale` CLI, the machine logged
in, MagicDNS and HTTPS certificates on for the tailnet, and for a public target the
`funnel` node attribute in the tailnet policy file. `moxi tunnel add` checks each of these
before it changes anything and names the fix for each one missing. On Linux, a normal user
may change the serve config only as Tailscale's operator, set once with
`sudo tailscale set --operator=$USER`.

## The verbs

| command | what it does |
|---|---|
| `moxi tunnel status [--json] [--check]` | every declared or recorded target: reach, exposure, provider, state, URL and loopback port, then the copies in `displaced/`. `--check` compares each with the live config |
| `moxi tunnel add TARGET [--provider tailscale\|cloudflare] [--port N] [--hostname H] [--replace] [--loopback-port PORT] [--yes] [--request ID]` | turns a target on. On a target already recorded with another provider, it switches provider. `--loopback-port` is for an agent's own server, `services/NAME` (below) |
| `moxi tunnel remove TARGET [--forget] [--yes] [--request ID]` | turns it off. It also removes an address whose module is gone, and undoes a replace that has not finished. `--forget` drops the entry from the record and leaves a Tailscale entry's live config as it is |
| `moxi tunnel repair [--yes] [--request ID]` | puts each recorded address right: missing, moved, renamed or left half way. It also rewrites a `cloudflared.yml` edited by hand, and brings the Cloudflare switch and the `cloudflared` unit into step with the record |

A target is named `<module>/<name>`, such as `ui/gateway`; the bare name works when only
one module declares it. Every act prints what it would change, a question first, and asks
once before it changes anything. The question names the target, its address where there
is one, and what a yes does, such as `Open ui/gateway on your own devices? A yes gives it
the address https://desk.example.ts.net:8443/.`

`--replace` takes over a port that holds Tailscale config Moxi did not apply. It shows that
config in full and asks; a copy is kept in `displaced/`, with the commands that would
restore it, and tunnel never deletes one. Removing Moxi's entry later does not bring the
old config back.

## Who says yes

Only you say yes to `add`, `remove`, `remove --forget` and `repair`, at your own terminal:
a terminal on both standard streams, with no agent harness and nothing Moxi started above
the command. There `--yes` answers for you, and the lines are still printed.

For any other run, an agent's for one, `--yes` is read as nothing and the act changes
nothing:

- With the launcher installed, tunnel asks you through the launcher's shared approval, with
  the lines you would have seen at the terminal, prints the request's ID and exits 75. Your
  yes covers exactly that act, once. After it, the same command with `--request ID` plans
  again and acts; when what it would do has changed, it refuses and the agent asks again.
  An act refused before it changed anything gives the yes back. A request nobody answers
  runs out after the launcher's `allow.wait_hours`, and asking again meanwhile gives the
  same request back.
- Where no request can be made (no launcher, one older than interface 12, nobody to reach
  you, or words longer than the launcher takes), tunnel prints the command for you to run
  at your own terminal and exits 3.

A module's own code may take its own address off with no one there, as connector's Shut
off and ui's gateway do; turning an address on, and forgetting one, are yours alone there
too. Any run may take the address of an agent's own server off,
`moxi tunnel remove services/NAME` with no `--forget`: it asks nobody, and ends with the
address off or says why it could not.

What the check is worth: it stops a slip, and guides agents that follow their rules. It
is no wall. Any program that runs as your user can call Tailscale or `cloudflared`
itself, and an agent that opens a terminal over `ssh -t` reads as you.

Exit codes: 0 ok; 1 a provider command failed, its stderr shown unchanged; 2 usage; 3
refused (a prerequisite missing, the port taken, no confirmation, a bad declaration, your
no, a request out of time, used or for another plan, or no way to ask you); 75 a lock is
busy, what you confirmed changed while tunnel waited, or a request waits for your answer.
`--json` prints `{"error": ..., "fix": ...}` on a failure, and `"request": ID` with them
while a request waits.

## An agent's own web server

An agent that made a web server registers it as a service, starts it and asks for an
address for your own devices:

```sh
moxi services add web --cwd ~/app -- npm run dev
moxi services start web
moxi tunnel add services/web --loopback-port 5173
```

The target is the service's own ID, `services/web`, so `status`, `remove` and `repair` take
it as they take any other. `--loopback-port` says where the server listens, on 127.0.0.1;
it is needed here and refused for a module's target, whose port is a setting. Once you say
yes the address is printed on a line of its own, such as `https://desk.example.ts.net:5173/`.

Before anyone is asked, tunnel checks, in this order, and refuses with the next step at the
first that fails: services is installed and new enough to say what the service is, and
`services/web` is a program that stays on, added on this system and not being removed;
no module's target names the port in its setting and no other recorded target forwards to
it; Tailscale is ready, which is yours to set up; something answers on `127.0.0.1:PORT`;
the computer's TCP listener list shows the port is loopback-only, with Tailscale's own IPs
left out where Tailscale serves that port number itself (on macOS that list shows your
own processes alone, so the server has to run under your own account and another user's
server on the same port at another address stays unseen); and the server answers the name
it would be opened under as it answers `127.0.0.1`, since some servers, Vite for one, refuse names
they don't know. A refusal may quote up to 300 characters of what the server said; that
goes to the agent, never into what you are asked.

You are asked in these words, then the line on public certificate logs the first time:

```text
Open the web server services/web on your own devices?
It runs: npm run dev, in /home/you/app
Address: https://desk.example.ts.net:5173/ (to 127.0.0.1:5173 on this computer)
Moxi adds no sign-in. Every device your Tailscale network lets reach this computer can open it and use whatever the server offers, until it is taken off: moxi tunnel remove services/web
```

Your yes is for that service: it never serves a later service added under the same name.
A service that is off still gets its address; tunnel tells the agent that it won't come
back after a restart until `moxi services enable web`, which asks you.

Own devices only: `--provider cloudflare` is refused for `services/...`, since that is the
open internet. The outside port is the server's own when it is free, else the next free
one, and never 443, 8443 or 10000 unless `--port` names it.

When the server changes:

- Stopped, crashed or turned off, the address stays and gives an error page (502) until the
  server runs again, and `moxi doctor tunnel` warns that nothing answers. Another program
  on this computer that takes the port meanwhile would be opened under the address instead.
- Keep the server on 127.0.0.1. One changed to listen on every interface keeps its address,
  but on Linux it then can't start on a port number Tailscale serves, and other devices may
  reach its plain port with no yes.
- Moved to another port, the address answers 502 until
  `moxi tunnel add services/web --loopback-port NEW`, which asks you again and sends the
  same address to the new port. Until the new config is read back, tunnel's record holds
  both ports, so an add stopped half way is finished by `moxi tunnel repair` or taken off
  by `remove`.
- Removed with `moxi services remove web`, the address goes first, with no question. If it
  can't be taken off, services keeps the service and says why, with
  `moxi tunnel remove services/web`. A service added again under the old name has no
  address until you say yes again.
- An adopted service whose file is edited after your yes keeps its address: a later edit
  is not asked about. A service Moxi wrote can't change its command without being removed.
- When services is missing, too old to say, or no longer has that service, the doctor
  shows the address as an orphan with the command that takes it off, `add` refuses it and
  `repair` leaves it; `moxi tunnel remove services/web` works without services.

## Warnings

Tunnel says these before the first change, and asks:

- HTTPS certificates publish the machine's name and the tailnet's name in public
  Certificate Transparency logs. Rename the machine first if its name says something you'd
  rather not publish. Tunnel says this once for each host.
- Paired devices keep the address. Renaming the machine or switching provider changes it,
  and every paired device pairs again. Name the machine before you pair.
- A Funnel address gets public DNS records, and anyone on the internet can reach it.
- Cloudflare ends TLS and sees every request in plain text, and the hostname is in public
  DNS. Turn off Rocket Loader, email obfuscation and auto-minify for the zone; tunnel can't
  check those. An `own-devices` target over Cloudflare is on the internet.

## For a module that declares a target

```toml
[project.entry-points."moxi.tunnel"]
"ui.gateway" = "moxi_ui.tunnel:GATEWAY"
```

```python
GATEWAY = {"reach": "own-devices",          # or "public"
           "port_setting": "gateway.port",   # an int key in this module's settings
           "doc": "the UI on your phone"}
```

The entry is named `<module>.<name>`, and the module part must be the declaring
distribution's module. The loopback port is a setting, so it stays stable while
tailscaled's config outlives the process; tunnel reads it each time it applies the target
and follows a moved port on the same address. A module reads its address with
`moxi_tunnel.address(module, name)` once `moxi.modules.available("tunnel")` is true, or
with `moxi tunnel status --json` from outside Python. It uses the URL only while `state` is
`on`. `address` gives None only when the record was read and holds no entry for the
target. It raises `Refused` for a record it can't read, and, with `upgrade moxi-tunnel` as
the fix, for an entry a newer tunnel wrote and for a record of a newer format in which it
finds no entry it knows.

`moxi tunnel status --json` prints one object, `{"targets": [...], "displaced": [...]}`.
Each item of `targets` is one declared or recorded target, with `module`, `name`, `reach`,
`exposure`, `provider`, `state` (`applying`, `on` or `removing`), `url`, `host`, `port`,
`form`, `target`, `retired`, `change`, `displaced`, `applied_at` and `detail`, each null but the first three
while the target is not recorded; with `--check` it also has `check`, the live
comparison, and `check_detail` and `fix` when that is not `ok`. Each item
of `displaced` is one file in `displaced/`: `name`, `port`, `pending`, `path`, `target` and
`settles`. A failure prints `{"error": ..., "fix": ...}` and exits with its code.

The module behind the address must itself:

- listen on `127.0.0.1` only;
- authenticate every request: Funnel and Cloudflare add no access control, and neither does
  tunnel;
- never trust `Tailscale-User-*` or `Tailscale-Funnel-Request`, and never use
  `X-Forwarded-For` as sign-in: any local process can send them to the loopback port;
- admit `Address.host`, with and without `:port`, in its Host check;
- go by `Address.exposure`, not the reach it declared;
- send a keepalive on long streams;
- keep the `Address.change` it built its Host check from, and rebuild when it reads a
  different one. A changed host or provider means its paired devices pair again.

### A target on a Unix socket, or one that needs its owner ready

A declaration in the group `moxi.tunnel.targets`, read the same way, may also name two
callables, each as `"<python module>:<callable>"`:

```toml
[project.entry-points."moxi.tunnel.targets"]
"ui.gateway" = "moxi_ui.tunnel:GATEWAY"
```

```python
GATEWAY = {"reach": "own-devices", "port_setting": "gateway.port",
           "upstream": "moxi_ui.tunnel:upstream",   # -> "unix:<path>" or "http://127.0.0.1:<port>"
           "retired": "moxi_ui.tunnel:retired"}     # -> [{"host": ..., "port": ...}, ...]
```

- `upstream()` gives what the provider forwards to, or raises `moxi_tunnel.NotReady(text)`.
  Tunnel calls it before every apply (an add, a repair's re-apply, a provider switch) and
  refuses the act with the text, applying nothing, when it raises. `check` compares the
  live entry with what it gives, so a new value reads `moved`. A `unix:` target is
  forwarded by Serve (Linux, macOS and BSD) and by `cloudflared`; Funnel takes only the
  loopback form. Such an entry has `Address.form` `unix` and its path as `Address.target`,
  and holds no loopback port.
- `retired()` gives origins the module keeps a copy of; tunnel adds them to its own list
  before it places the target, which refills the list after a `--purge`.

These keys are refused in `moxi.tunnel`, and so is a target declared in both groups. A
caller that relies on them loads tunnel with interface 2. `lifetime` is refused in either
group.

**Retired origins.** An origin is `https://<host>:<port>`. Tunnel's record keeps a list,
which only grows, of every origin at which a persistent loopback mapping has been live:
such a mapping forwards whether or not its owner runs, so another program may have
answered under it. Tunnel adds the origin before any command that can make such a mapping
live, and the origin of foreign config a `--replace` takes over; nothing takes one out, not
a remove, a forget, a switch or an uninstall without `--purge`. `Address.retired` is true
for an entry whose origin is on the list. A Unix socket target retires nothing, and its
port skips every retired one, starting from its port setting's value; a repair that puts
an entry onto a socket picks a new port when the one it would keep is retired. A
`--port` or a Cloudflare hostname you name is taken as given, with one line saying so.

Each Cloudflare rule carries `originRequest: httpHostHeader: <hostname>`, so the target
sees its own hostname as the Host.

A module may also declare `on_change(target, old, new)` in the group
`moxi.tunnel.changes`, named by the module. Tunnel calls it in the process that made the
change, after the change, once per changed address.

## Settings

`moxi config tunnel` shows them, and `moxi config tunnel path` prints the file's path.

| key | default | what |
|---|---|---|
| `tailscale.binary` | empty | the `tailscale` CLI. Empty looks on `PATH`, then in the platform's usual place |
| `cloudflare.tunnel_id` | empty | the id of the Cloudflare named tunnel you created |
| `cloudflare.credentials` | empty | the tunnel's credentials JSON. Tunnel passes the path to `cloudflared` and never reads or copies the file |
| `cloudflare.metrics_port` | 20241 | the loopback port `cloudflared` serves `/ready` on |
| `cloudflare.binary` | empty | the `cloudflared` binary. Empty looks on `PATH` |
| `cloudflare.enabled` | false | the `cloudflared` daemon's switch. Tunnel sets it: on exactly while a Cloudflare target is recorded. Don't set it by hand; `moxi tunnel repair` sets it right |

For Cloudflare you create the tunnel and its DNS routes yourself, with `cloudflared tunnel
create` and `cloudflared tunnel route dns`, then set the id and the credentials path.
Tunnel writes one `cloudflared.yml` in its state directory, 0600, covering every Cloudflare
target, and runs `cloudflared` on it as its one daemon, through the core's units. Removing
or forgetting a Cloudflare target takes its rule out of that file; the tunnel and its DNS
route in your Cloudflare account stay as they are.

## The doctor

`moxi doctor tunnel` shows these rows. The Tailscale rows are `off` while no Tailscale
target is recorded, and the doctor then runs no `tailscale` command.

| row | ok when | otherwise |
|---|---|---|
| record | `applied.json` reads, in a format this version writes | `fail`, naming the fix |
| declaration `<entry>` | (shown only for a bad one) | `fail`: the entry and what is wrong with it |
| tailscale CLI | found, version 1.52 or later | `fail`, with the install link |
| certificate renewal | version 1.102.5 or later, which renews certificates in the background | `warn`: update Tailscale |
| logged in | Tailscale is logged in and running | `fail`: `tailscale up` |
| HTTPS certificates | MagicDNS on, a certificate domain, HTTPS allowed | `fail`: the admin console step |
| Funnel allowed | Funnel and its ports allowed; only while a public Tailscale target is recorded | `fail`: the policy file's node attribute |
| may change serve config | Linux: you are Tailscale's operator, or root | `fail`: `sudo tailscale set --operator=$USER` |
| shields up | shields are down; only while a public Tailscale target is recorded | `fail`: Funnel can't take connections |
| `<target>` | the live config matches the record | `fail`, naming `repair`, `remove`, or for a clash the two settings |
| `<target>` answers | something listens on its loopback port | `warn`, naming the module: the address answers 502 |
| cloudflare | `cloudflared`, the tunnel id and the credentials are in place; only while a Cloudflare target is recorded | `fail`, with the fix |
| cloudflare in step | `cloudflared.yml`, the switch, the unit and the record agree | `fail` when the file differs from the record, `warn` when only the switch or the unit does; each names `repair` |

The doctor gives tunnel ten seconds. Tunnel keeps to eight: each `tailscale` read waits at
most 2 s and each connect 0.5 s. When tailscale does not answer, that row fails and the rows
that needed it say "not checked", so a hung tailscaled never costs the whole report.

## Uninstall

`moxi uninstall tunnel` removes every address tunnel applied before anything else goes, and
turns the Cloudflare daemon off. When an address can't be removed (its live config was
changed by hand, tailscale can't be reached), the uninstall stops before changing anything
and names each one, with the command that removes it by hand and
`moxi tunnel remove <target> --forget` for one you want to keep. A Tailscale removal that
fails part way through also stops the uninstall and names what is left, but by then the
Cloudflare addresses are already gone.
`moxi uninstall tunnel --skip-teardown` goes past it: the Tailscale addresses then stay
live, and the uninstall names each with its hand command. An agent's own server's address
left that way would also answer a later service of that name. The record stays, so reinstalling
tunnel takes them back as they were. With `--purge` too, the record goes once you say yes;
the live addresses then read as config Moxi did not apply.

Uninstalling another module removes that module's addresses without asking; uninstalling
services past its teardown takes the addresses of your own servers off the same way. One that can't
be removed stays in the record, and the doctor shows it until `moxi tunnel remove` takes it
out.

## What tunnel never does

- It never authenticates a request, and never adds an identity of its own.
- It never changes Tailscale config it did not apply, unless you confirmed a `--replace` of
  that port, and then it keeps a copy first.
- It never runs `tailscale serve reset`, which clears every entry, its own and others'.
- It never opens or copies the Cloudflare credentials file, and never changes the tunnel or
  its DNS routes in your Cloudflare account.
- It never holds a lock while it asks you, and never runs anything of its own for
  Tailscale: tailscaled keeps the config across reboots.
- It carries HTTP only. There is no media or UDP path.

## A hand check, after you install it

Run this yourself, on your own box, with a target whose reach is `public` and a phone off
your tailnet (on mobile data):

1. Run `moxi tunnel status --check`, and save `tailscale serve status --json` as the before
   state.
2. Run `moxi tunnel add <target>`, read the warnings, and confirm.
3. From the phone, open the URL `moxi tunnel status` prints: the service answers, and
   refuses a call without its sign-in.
4. Run `moxi tunnel remove <target>`, then compare `tailscale serve status --json` with the
   before state: the Funnel's `TCP`, `Web` and `AllowFunnel` keys are gone, and nothing else
   changed.
5. If a step fails, or you stop part way, end with `tailscale funnel --https=<port> off` for
   the port step 2 printed, and check that `tailscale serve status --json` no longer lists
   it.

## Platforms

Linux is the platform tunnel supports. The macOS column describes code that nobody runs
yet: treat it as untested. The Windows column has been run by hand with Tailscale Serve,
as a standard Windows user.

| | Linux | macOS | Windows |
|---|---|---|---|
| `tailscale` CLI | on `PATH` | the app's CLI in `/Applications/Tailscale.app/Contents/MacOS/Tailscale`, or `PATH` | `C:\Program Files\Tailscale\tailscale.exe`, or `PATH` |
| who may change serve config | root, or the operator set once with sudo | the app runs as you | a standard Windows user, when Tailscale runs for that user; another account on the same PC is untested |
| `cloudflared` daemon | a systemd user unit | a LaunchAgent | a Task Scheduler task |

The `tailscale.binary` setting overrides the search.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-tunnel-v0.2.2/packages/tunnel/LICENSE).
