# Changelog

## Unreleased

- On macOS the loopback-only check reports link-local IPv6 listeners with their
  interface scope.
- On macOS the loopback-only check for an agent's own server reads its listening
  sockets with `/usr/sbin/lsof`, which shows the person's own processes without
  root; another user's server on the same port at another address stays unseen.
- The loopback-only check for an agent's own server now reads the computer's TCP
  listeners. A loopback server no longer fails because a different local IP times out.
- `moxi tunnel add services/NAME --loopback-port PORT` gives an agent's own web server,
  registered with `moxi services`, an address for your own devices once you say yes.
  Before anyone is asked it checks that the service is a daemon of this system, that no
  Moxi target holds the port, that Tailscale is ready, that the server answers on
  127.0.0.1 and on no other address of the computer, and that it takes the address's
  name; each refusal names the next step, and a check that can't be completed refuses
  too. The server's answer has 30 seconds in all. Every yes for an act on such an entry
  (add, a new port, repair, remove, `--forget`) is bound to the service's `created` time,
  and an add whose outside port changes while it waits is refused with "run it again".
  `--provider cloudflare` is refused for these, by any name of the target, and 443, 8443
  and 10000 are never taken without `--port`. A new `--loopback-port` keeps the address after a new yes; the
  record holds both ports until the new config is read back, and every check of whether a
  live config is Moxi's takes either. The address goes before its service is removed,
  through services' removal listeners; any run may take it off with
  `moxi tunnel remove services/NAME`. It reads orphan when services is missing, too old or
  no longer has that service. Needs the new `services` extra, and now psutil.
- Only the person at their own terminal says yes to `add`, `remove`, `remove --forget` and
  `repair`, and `--yes` answers only for them. Any other run changes nothing: it asks the
  person through the launcher's shared approval, prints the request's ID and exits 75,
  and acts with `--request ID` once the person said yes to that exact act; where no
  request can be made it prints the person's command and exits 3. Every act's lines
  start with a question that names the target, its address and what a yes does.
  `api.add` and `api.remove(forget=True)` are refused for any other run; `api.remove`
  stays open to every caller. The check stops a slip; any program of the user can still
  call the provider itself.
- `address` raises `Refused`, with `upgrade moxi-tunnel` as its fix, for an entry a newer
  tunnel wrote and for a record of a newer format in which it finds no entry for the
  target, where it gave None. None now means only that the record was read and holds no
  entry. An entry it knows is given whatever the record's format.
- Doctor remedies use the Tailscale executable tunnel found. If another user holds
  the Tailscale operator role, the remedy explains who loses it and leaves the change
  as instructions.
- Every failing and warning doctor row opens with one plain sentence of what is wrong,
  or of what could not be checked and why, and gives its remedy as words with, where one
  command alone does it, that command apart. A row behind a Tailscale read that failed,
  hung or was cut by the doctor's time names the row that owns it. The `cloudflare` row
  gives each fault its own sentence and remedy, and several one sentence with the words
  of each. Over a `cloudflared.yml` edited by hand, `moxi tunnel repair` stays in the
  words with what it takes away.
- The `cloudflare in step` row gives the render's own fix when tunnel's settings stop
  `cloudflared.yml` being written, where it named `moxi tunnel repair`, which can't.
- tunnel's line on the Modules page: an address off the machine for a local service.
- The Cloudflare daemon has a title, a purpose and what stops without it, for the
  services page. Its unit file is unchanged. tunnel announces schema 6.

## 0.2.2 (2026-12-24)

- Tunnel's lock no longer gives up a few milliseconds before its timeout on Windows
  under Python 3.13 and later.

## 0.2.1 (2026-12-18)

- The hung-tailscale doctor rows record what the doctor asks in the test
  itself, so a stand-in killed before it can record its call no longer
  fails them; a new row holds the fake's state lock to pin that case.
- The package metadata names Linux, macOS and Windows as the systems CI covers.
- Every setting carries page fields, which `moxi config tunnel show --json` prints
  and the settings page draws: a plain label, and a line where the label can't carry
  it. `cloudflare.enabled` names the commands that turn it on and off, `moxi tunnel
  add <target> --provider cloudflare` and `moxi tunnel remove <target>`, so the page
  shows it without a switch to flip. tunnel needs moxi 0.1.9 or later.

## 0.2.0 (2026-11-08)

The first public release.

- `moxi tunnel status`, `add`, `remove` and `repair` give a module's loopback service an
  address through Tailscale Serve (your own devices), Tailscale Funnel (public) or a
  Cloudflare named tunnel (either). Tunnel records what it applied in `applied.json` and
  removes only that.
- Interface 2: declarations in `moxi.tunnel.targets` may name `upstream`, for a target on
  a Unix socket or one that needs its owner ready (`NotReady`), and `retired`. Tunnel
  keeps a list of retired origins and gives a socket target a port that is not on it.
  `Address.form` and `Address.retired` are new.
- Each Cloudflare rule carries `originRequest: httpHostHeader: <hostname>`.
- `moxi doctor tunnel` rows for the record, the declarations, Tailscale, Cloudflare and
  each target.
- `moxi tunnel --help` names Cloudflare beside Tailscale.
- Linux; macOS and Windows are untested.
- Requires moxi 0.1.6 or later.
- The README installs from PyPI, and its links work on PyPI.

### From an earlier, unpublished moxi-tunnel 0.1

Version 0.1 was never published; these notes matter only to a machine that ran it.

- `upstream` and `retired` are refused in `moxi.tunnel`, and so is a target declared in
  both groups, since tunnel 0.1 reads only `moxi.tunnel` and would apply such a target as
  a plain loopback port.
- After the upgrade, the doctor's `cloudflare in step` row fails, `cloudflared.yml` being
  behind the record, until you run `moxi tunnel repair`.
