"""tunnel's doctor rows: `DOCTOR = "moxi_tunnel.doctor:rows"`.

The core calls `rows()` with no arguments, in a worker thread with ten seconds; a target
that overruns becomes one `fail` row with none of its detail. So one run sets one
deadline, `BUDGET` seconds from its start, and every wait in it is cut to what is left:

- the local rows come first: the record, the declarations, the Cloudflare rows (files,
  and the core's unit status, waited for at most `READ_WAIT`) and a connect to each
  recorded target's loopback port or socket, each waiting at most `CONNECT_WAIT`;
- then the `tailscale` reads, each run once and shared by every row and by the entries'
  comparison: `version`, `status --json`, `serve status --json` and `debug prefs`, each
  waiting at most `READ_WAIT`;
- the first read that times out makes its row `fail`, "tailscale did not answer", with
  `tailscale status` to try by hand, and no further `tailscale` read runs: a hung
  tailscaled answers none;
- a row whose read was skipped, or not reached by the deadline, is `warn`, "not checked".

Each `warn` or `fail` row opens with a sentence of what is wrong, or of what could not be
checked and why: a row whose read failed, timed out or was skipped never says the thing
it would check is wrong. The row that owns a failed or hung read carries its remedy, and
the rows behind it name that row; a row the deadline cut has no remedy.

After the deadline only rows are built, so every row, with its detail, comes back inside
the core's ten seconds. The rows about Tailscale are `off` while no Tailscale target is
recorded, and run no `tailscale` command then; `moxi tunnel add` checks Tailscale's
readiness itself before it records the first one. While the record can't be read, those
rows and the Cloudflare ones are `warn`, not checked, beside the record's `fail`.

The waits and the clock are arguments, so a test can make them short.
"""

from __future__ import annotations

import socket
import sys
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from moxi.doctor import Row
from moxi.terminal import pasted_line

from . import acts, api, cloudflare as cf_, declare, own, record, settings
from . import tailscale as ts_
from .errors import ReadError, Refused, TunnelError
from .record import Entry, Record

MODULE = "tunnel"
#: Seconds one run may take, of the core's ten.
BUDGET = 8.0
#: Seconds each `tailscale` read may take.
READ_WAIT = 2.0
#: Seconds each connect to a target's loopback port may take.
CONNECT_WAIT = 0.5
#: The oldest Tailscale whose `serve` and `funnel` take the forms tunnel runs.
MIN_VERSION = (1, 52)
#: The first Tailscale whose tailscaled renews its certificates in the background.
RENEWAL_VERSION = (1, 102, 5)

#: The rows about Tailscale, in the order they are shown.
TAILSCALE_ROWS = ("tailscale CLI", "certificate renewal", "logged in", "HTTPS certificates",
                  "Funnel allowed", "may change serve config", "shields up")

_NO_ANSWER = "tailscale did not answer"
_NO_RECORD = "not checked: the record can't be read"
#: The sentence of a row the doctor's deadline cut before it was checked.
_RAN_OUT = "Not checked, as the doctor's time ran out before this check"
#: The read each row about Tailscale owns, for a row behind it to name.
_OWNERS = {"version": "tailscale CLI", "status": "logged in"}


def _ran_out(budget: float) -> str:
    return f"the doctor's {budget:g} s ran out"


def _hung(binary: str) -> dict:
    """The sentence and remedy of the row that owns a `tailscale` read that timed out."""
    return dict(problem="Tailscale did not answer in time, so the doctor stopped asking it",
                fix_words="See whether Tailscale answers when asked by hand",
                fix_command=[binary, "status"])


@dataclass
class _Read:
    """One `tailscale` read's outcome: `ok` (with `value`), `error` (it failed at once,
    `text` says how), `timeout` (it did not answer in its wait) or `skipped` (not run,
    `text` says why)."""

    kind: str
    value: object = None
    text: str = ""


class _Reads:
    """The run's `tailscale` reads, made once each, in order, inside the deadline."""

    def __init__(self, ts: ts_.Tailscale, *, wait: float, deadline: float, budget: float,
                 clock: Callable[[], float]):
        self.ts = ts
        self.wait = wait
        self.deadline = deadline
        self.budget = budget
        self.clock = clock
        self.stopped: str | None = None
        self.got: dict[str, _Read] = {}
        #: The row that owns each read, by the read's name.
        self.owners: dict[str, str] = dict(_OWNERS)
        #: Whether the `tailscale.binary` setting names the missing program.
        self.named = False
        #: The row that owns the read that timed out, once one has.
        self.hung_row: str | None = None

    @property
    def binary(self) -> str:
        """The program used for the reads, once the CLI has been found."""
        binary = self.ts.binary()
        assert binary is not None
        return binary

    def read(self, name: str, fn: Callable[[], object]) -> _Read:
        if self.stopped is not None:
            got = _Read("skipped", text=self.stopped)
        elif self.deadline - self.clock() <= 0:
            self.stopped = _ran_out(self.budget)
            got = _Read("skipped", text=self.stopped)
        else:
            cut = self.deadline - self.clock() < self.wait
            try:
                got = _Read("ok", fn())
            except ReadError as exc:
                if not exc.timeout:
                    got = _Read("error", text=exc.reason)
                elif cut:
                    # The deadline, not tailscale, cut this read short.
                    self.stopped = _ran_out(self.budget)
                    got = _Read("skipped", text=self.stopped)
                else:
                    self.stopped = _NO_ANSWER
                    self.hung_row = self.owners.get(name)
                    got = _Read("timeout", text=f"tailscale did not answer in "
                                                f"{self.wait:g} s")
            except TunnelError as exc:
                got = _Read("error", text=exc.reason)
        self.got[name] = got
        return got


def _guard(name: str, fn: Callable[[], list[Row]]) -> list[Row]:
    """`fn()`'s rows, or one `fail` row naming `name` when it raised: one broken row never
    hides the others. A tunnel refusal's own fix goes with it."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - the doctor reports, it never raises
        reason = exc.reason if isinstance(exc, TunnelError) else f"{type(exc).__name__}: {exc}"
        fix = exc.fix if isinstance(exc, TunnelError) else None
        return [Row(MODULE, name, "fail", f"could not be checked: {reason}", fix,
                    problem="Tunnel could not finish this check, so its state is not known")]


def _public(entry: Entry) -> bool:
    """True for a Tailscale entry on Funnel: a public one, or the old Tailscale entry of a
    switch that has not settled, when that one was public."""
    old = entry if entry.provider == "tailscale" else record.old_tailscale(entry)
    return old is not None and old.reach == "public"


def rows(*, budget: float = BUDGET, read_wait: float = READ_WAIT,
         connect_wait: float = CONNECT_WAIT,
         clock: Callable[[], float] = time.monotonic) -> list[Row]:
    """Every row of tunnel's doctor, inside `budget` seconds of `clock`."""
    deadline = clock() + budget

    # -- the local rows ---------------------------------------------------------------
    rec, record_rows = _record_rows()
    decls, decl_rows = _declaration_rows()
    entries = dict(rec.entries) if rec is not None else {}
    answers = _answer_rows(entries, connect_wait=connect_wait, deadline=deadline,
                           budget=budget, clock=clock)
    if rec is None:
        # With no record, "nothing recorded" would be a guess: the rows that hang on what
        # is recorded say they were not checked, beside the record's own `fail`.
        return [*record_rows, *decl_rows, *answers,
                *(Row(MODULE, name, "warn", _NO_RECORD,
                      problem="Not checked, as tunnel's record of what it applied can't be "
                              "read",
                      fix_words="Mend the record first, as the record row says")
                  for name in (*TAILSCALE_ROWS, "cloudflare", "cloudflare in step"))]
    cloudflare = _guard("cloudflare", lambda: [_setup_row(entries)])
    in_step = _guard("cloudflare in step",
                     lambda: [_in_step_row(wait=read_wait, deadline=deadline, budget=budget,
                                           clock=clock)])

    # -- the tailscale reads, then the rows that need them ----------------------------
    tailscale_keys = sorted(k for k, e in entries.items()
                            if e.provider == "tailscale" or record.old_tailscale(e))
    public = any(_public(e) for e in entries.values())
    reads = None
    if tailscale_keys:
        ts = ts_.Tailscale(deadline=deadline, wait=read_wait, clock=clock)
        reads = _read_tailscale(ts, public=public, wait=read_wait, deadline=deadline,
                                budget=budget, clock=clock, owner=tailscale_keys[0])
        tailscale = _tailscale_rows(reads, public=public)
    else:
        tailscale = [Row(MODULE, name, "off", "no Tailscale target is recorded")
                     for name in TAILSCALE_ROWS]
    entry_rows = _entry_rows(rec, decls, tailscale_keys, reads)

    return [*record_rows, *decl_rows, *tailscale, *entry_rows, *answers, *cloudflare,
            *in_step]


# -- the record and the declarations -------------------------------------------------------

def _record_rows() -> tuple[Record | None, list[Row]]:
    try:
        rec = record.read()
    except Refused as exc:
        return None, [Row(MODULE, "record", "fail", exc.reason, exc.fix,
                          problem="Tunnel's record of the addresses it applied can't be "
                                  "read")]
    if rec.exists and not rec.writable:
        return rec, [Row(MODULE, "record", "fail",
                         f"{record.record_path()} has format {rec.format!r}, which this "
                         "version reads as far as it can and never writes",
                         problem="Tunnel's record is in a format this version doesn't "
                                 "write, so tunnel changes nothing in it",
                         fix_words="Upgrade moxi-tunnel to a version that writes this "
                                   "format")]
    count = len(rec.entries)
    detail = ("nothing recorded yet" if count == 0 else
              f"{count} {'address' if count == 1 else 'addresses'} recorded")
    return rec, [Row(MODULE, "record", "ok", detail)]


def _declaration_rows() -> tuple[declare.Declarations, list[Row]]:
    try:
        decls = declare.read()
    except Exception as exc:  # noqa: BLE001 - the doctor reports, it never raises
        return (declare.Declarations(targets={}, bad=()),
                [Row(MODULE, "declarations", "fail", f"could not be read: {exc}",
                     problem="Tunnel could not read the targets other modules declare")])
    return decls, [Row(MODULE, f"declaration {bad.entry}", "fail",
                       f"bad declaration from {bad.distribution}: {bad.reason}", bad.fix,
                       problem="An installed package declares a tunnel target tunnel "
                               "can't use")
                   for bad in decls.bad]


# -- Cloudflare ----------------------------------------------------------------------------

def _in_step_row(*, wait: float, deadline: float, budget: float,
                 clock: Callable[[], float]) -> Row:
    """The `cloudflare in step` row, which reads the unit's install state from the core's
    `moxi.units.status`: a supervisor call with a limit of its own, longer than this run's.
    So it runs in a thread and is waited for at most `wait`, cut to what is left of the
    deadline; past that the row is `warn`, not checked."""
    name = "cloudflare in step"
    left = min(wait, deadline - clock())
    if left <= 0:
        return Row(MODULE, name, "warn", f"not checked: {_ran_out(budget)}",
                   problem=_RAN_OUT)
    got: dict[str, object] = {}

    def read() -> None:
        try:
            got["row"] = cf_.in_step_row()
        except Exception as exc:  # noqa: BLE001 - handed to the caller's guard
            got["error"] = exc

    worker = threading.Thread(target=read, name="tunnel-doctor-unit-state", daemon=True)
    worker.start()
    worker.join(left)
    if worker.is_alive():
        return Row(MODULE, name, "warn", f"not checked: the cloudflared unit's state did not "
                   f"come back in {left:g} s",
                   problem="Not checked, as the user's unit manager did not say in time "
                           "whether cloudflared is installed",
                   fix_words="Run moxi doctor tunnel again once the user's unit manager "
                             "answers")
    if "error" in got:
        raise got["error"]
    return got["row"]


def _setup_row(entries: Mapping[str, Entry]) -> Row:
    if not any(e.provider == "cloudflare" for e in entries.values()):
        return Row(MODULE, "cloudflare", "off", "no Cloudflare target is recorded")
    return cf_.setup_row()


# -- each target answers -------------------------------------------------------------------

def _answer_rows(entries: Mapping[str, Entry], *, connect_wait: float, deadline: float,
                 budget: float, clock: Callable[[], float]) -> list[Row]:
    out = []
    for key in sorted(entries):
        entry = entries[key]
        if not entry.known:
            continue
        name = f"{key} answers"
        module = key.partition("/")[0]
        unix = entry.form == "unix"
        where = str(entry.target) if unix else f"127.0.0.1:{entry.target}"
        left = deadline - clock()
        if left <= 0:
            out.append(Row(MODULE, name, "warn", f"not checked: {_ran_out(budget)}",
                           problem=_RAN_OUT))
            continue
        detail = (f"nothing answers on {where}: {module} is not serving it, so the address "
                  "answers 502")
        fix_words, fix_command = f"See why {module} is not serving it", ["moxi", "doctor",
                                                                          module]
        if own.is_own(key):
            detail = (f"nothing answers on {where}: {key} isn't running, so the address "
                      "answers 502 until it runs again")
            fix_words = f"Start it: moxi services start {own.name_of(key)}"
            fix_command = ["moxi", "services", "start", own.name_of(key)]
        if unix and getattr(socket, "AF_UNIX", None) is None:
            out.append(Row(MODULE, name, "warn", detail,
                           problem="Tunnel can't check this target's socket, as this system "
                                   "has no Unix sockets"))
            continue
        try:
            if unix:
                _connect_unix(str(entry.target), min(connect_wait, left))
            else:
                with socket.create_connection(("127.0.0.1", entry.target),
                                              timeout=min(connect_wait, left)):
                    pass
        except OSError:
            out.append(Row(MODULE, name, "warn", detail,
                           problem=("Nothing answers on the socket this address forwards to"
                                    if unix else "Nothing answers on the local port this "
                                    "address forwards to"),
                           fix_words=fix_words, fix_command=fix_command))
            continue
        out.append(Row(MODULE, name, "ok", f"{where} answers"))
    return out


def _connect_unix(path: str, timeout: float) -> None:
    """Connect to the Unix socket `path` and close; raises `OSError` when nothing answers
    there, or the system has no Unix sockets."""
    family = getattr(socket, "AF_UNIX", None)
    if family is None:
        raise OSError("this system has no Unix sockets")
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        sock.connect(path)


# -- Tailscale -----------------------------------------------------------------------------

#: Each `tailscale` read in everyday words, for the sentence of a row behind it.
_READ_WORDS = {"version": "Tailscale's version", "status": "Tailscale's status",
               "serve": "what Tailscale serves", "prefs": "Tailscale's settings"}


def _read_tailscale(ts: ts_.Tailscale, *, public: bool, wait: float, deadline: float,
                    budget: float, clock: Callable[[], float], owner: str) -> _Reads:
    reads = _Reads(ts, wait=wait, deadline=deadline, budget=budget, clock=clock)
    reads.owners = {**_OWNERS, "serve": owner,
                    "prefs": next((n for n in ("may change serve config", "shields up")
                                   if _off(n, public=public) is None), "shields up")}
    if ts.binary() is None:
        missing = ts._missing()
        reads.stopped = "no tailscale CLI"
        reads.got["binary"] = _Read("error", text=missing.reason, value=missing.fix)
        reads.named = bool(settings.load()["tailscale.binary"])
        return reads
    reads.read("version", ts.version)
    reads.read("status", ts.status)
    reads.read("serve", ts.serve_config)
    if sys.platform.startswith("linux") or public:
        reads.read("prefs", ts.prefs)
    return reads


def _no_cli() -> dict:
    """The sentence and remedy of a row behind the missing `tailscale` program."""
    return dict(problem="Not checked, as the tailscale program is missing",
                fix_words="Install Tailscale first, as the tailscale CLI row says")


def _tailscale_rows(reads: _Reads, *, public: bool) -> list[Row]:
    got = reads.got
    if "binary" in got:
        miss = got["binary"]
        # The fix is the provider's own, which names the setting when one is set.
        return [Row(MODULE, "tailscale CLI", "fail", miss.text, str(miss.value),
                    problem="The tailscale program that tunnel's settings name is not there"
                            if reads.named else "Tunnel can't find the tailscale program, "
                            "so it can't use Tailscale"),
                *(_off_row(name, public=public) or
                  Row(MODULE, name, "warn", "not checked: no tailscale CLI", **_no_cli())
                  for name in TAILSCALE_ROWS[1:])]
    out = []
    version, status = got["version"], got["status"]
    prefs = got.get("prefs")
    update = f"Update Tailscale, from {ts_.INSTALL}"

    # the CLI and its version
    if version.kind == "ok":
        text = str(version.value)
        number = ts_.version_tuple(text)
        if number is None or number < MIN_VERSION:
            out.append(Row(MODULE, "tailscale CLI", "fail",
                           f"tailscale {text} is older than "
                           f"{'.'.join(map(str, MIN_VERSION))}, whose serve and funnel "
                           "forms tunnel runs",
                           problem="Tunnel can't tell which version of Tailscale this is"
                                   if number is None else
                                   "This Tailscale is too old for the serve and funnel "
                                   "commands tunnel runs",
                           fix_words=update))
        else:
            out.append(Row(MODULE, "tailscale CLI", "ok",
                           f"tailscale {text} at {reads.binary}"))
        if number is not None and number >= RENEWAL_VERSION:
            out.append(Row(MODULE, "certificate renewal", "ok",
                           "tailscaled renews its certificates in the background"))
        else:
            out.append(Row(MODULE, "certificate renewal", "warn",
                           f"tailscale {text} does not renew its certificates in the "
                           f"background (from {'.'.join(map(str, RENEWAL_VERSION))} it "
                           "does), so an address can lapse",
                           problem="Tunnel can't tell whether this Tailscale renews its "
                                   "HTTPS certificates by itself" if number is None else
                                   "This Tailscale does not renew its HTTPS certificates "
                                   "by itself, so an address can stop working",
                           fix_words=update))
    else:
        out.append(_owner("tailscale CLI", version, reads,
                          problem="The tailscale program failed when asked its version",
                          fix_words="Make sure the tailscale program runs here, as its "
                                    "error says"))
        out.append(_behind("certificate renewal", version, "tailscale version", reads,
                           "version"))

    # logged in, HTTPS certificates, Funnel allowed: tailscale status
    if status.kind == "ok":
        out += _status_rows(reads, status.value, public=public)
    else:
        up = pasted_line([reads.binary, "up"])
        out.append(_owner("logged in", status, reads,
                          problem="Tailscale could not say whether it is logged in and "
                                  "running",
                          fix_words=f"Start Tailscale, then run {up}, which logs this "
                                    "machine in to your tailnet and connects it"))
        out.append(_behind("HTTPS certificates", status, "tailscale status", reads,
                           "status"))
        out.append(_off_row("Funnel allowed", public=public) or
                   _behind("Funnel allowed", status, "tailscale status", reads, "status"))

    # may change serve config, shields up: tailscale debug prefs
    out += _prefs_rows(prefs, reads, public=public)
    return out


def _off(name: str, *, public: bool) -> str | None:
    """Why row `name` does not apply here, or None when it does."""
    if name in ("Funnel allowed", "shields up") and not public:
        return "no public Tailscale target is recorded"
    if name == "may change serve config" and not sys.platform.startswith("linux"):
        return "only Linux keeps an operator for the serve config"
    return None


def _off_row(name: str, *, public: bool) -> Row | None:
    why = _off(name, public=public)
    return Row(MODULE, name, "off", why) if why else None


def _skipped(got: _Read, reads: _Reads) -> dict:
    """The sentence and remedy of a row whose read was skipped: behind a read that hung,
    the row that owns that one is named; the deadline gives no remedy."""
    if got.text == _NO_ANSWER and reads.hung_row is not None:
        return dict(problem="Not checked, as Tailscale did not answer an earlier question",
                    fix_words=f"Try again once Tailscale answers, as the {reads.hung_row} "
                              "row says")
    return dict(problem=_RAN_OUT)


def _owner(name: str, got: _Read, reads: _Reads, *, problem: str, fix_words: str) -> Row:
    """The row a read belongs to: `fail` when the read failed or timed out, `warn` when
    it was skipped. `problem` and `fix_words` are the failed read's."""
    if got.kind == "timeout":
        return Row(MODULE, name, "fail", got.text, **_hung(reads.binary))
    if got.kind == "error":
        return Row(MODULE, name, "fail", f"tailscale could not be read: {got.text}",
                   problem=problem, fix_words=fix_words)
    return Row(MODULE, name, "warn", f"not checked: {got.text}", **_skipped(got, reads))


def _behind(name: str, got: _Read, what: str, reads: _Reads, read: str) -> Row:
    """A row behind read `read`, which gave nothing: `warn`, not checked. It names the row
    that owns the read, when one does."""
    if got.kind == "timeout":
        return Row(MODULE, name, "warn", f"not checked: {_NO_ANSWER}",
                   problem="Not checked, as Tailscale did not answer in time",
                   fix_words=f"Try again once Tailscale answers, as the {reads.hung_row} "
                             "row says")
    if got.kind == "error":
        owner = _OWNERS.get(read)
        return Row(MODULE, name, "warn", f"not checked: {what} could not be read",
                   problem=f"Not checked, as {_READ_WORDS[read]} could not be read",
                   fix_words=f"Mend the {owner} row first, which says why" if owner
                   else None)
    return Row(MODULE, name, "warn", f"not checked: {got.text}", **_skipped(got, reads))


def _status_rows(reads: _Reads, status: object, *, public: bool) -> list[Row]:
    ts = reads.ts
    status = status if isinstance(status, dict) else {}
    out = []
    state = status.get("BackendState")
    if state == "Running":
        out.append(Row(MODULE, "logged in", "ok", "Tailscale is logged in and running"))
    else:
        out.append(Row(MODULE, "logged in", "fail",
                       f"Tailscale is not logged in and running (its state is {state!r})",
                       problem="Tailscale is not logged in and running, so tunnel can't "
                               "serve through it",
                       fix_words="Bring Tailscale up, which logs this machine in to your "
                                 "tailnet and connects it",
                       fix_command=[reads.binary, "up"]))
    tailnet = status.get("CurrentTailnet")
    magic = isinstance(tailnet, dict) and tailnet.get("MagicDNSEnabled") is True
    domains = [d for d in status.get("CertDomains") or [] if isinstance(d, str)]
    caps = ts.capmap()
    missing = [what for what, ok in (("MagicDNS is off", magic),
                                     ("the machine has no certificate domain", bool(domains)),
                                     ("HTTPS is not in the machine's capabilities",
                                      "https" in caps)) if not ok]
    if missing:
        out.append(Row(MODULE, "HTTPS certificates", "fail", "; ".join(missing),
                       problem="The tailnet gives this machine no HTTPS certificates, which "
                               "tunnel's Tailscale addresses need",
                       fix_words=f"Turn on MagicDNS and HTTPS certificates in the tailnet's "
                                 f"admin console, at {ts_.ADMIN_DNS}"))
    else:
        out.append(Row(MODULE, "HTTPS certificates", "ok",
                       f"MagicDNS and HTTPS certificates are on ({', '.join(domains)})"))
    off = _off_row("Funnel allowed", public=public)
    if off is not None:
        out.append(off)
    elif "funnel" in caps and ts.funnel_ports() is not None:
        ports = ", ".join(map(str, ts.funnel_ports() or ()))
        out.append(Row(MODULE, "Funnel allowed", "ok",
                       f"Funnel is allowed{f' on ports {ports}' if ports else ''}"))
    else:
        out.append(Row(MODULE, "Funnel allowed", "fail",
                       "Funnel is not allowed for this machine",
                       problem="This machine may not use Funnel, which a recorded Funnel "
                               "address needs",
                       fix_words=f"Add the funnel node attribute for this machine to the "
                                 f"tailnet policy file, at {ts_.ADMIN_POLICY}, which lets "
                                 "the machine serve addresses anyone on the internet can "
                                 "reach"))
    return out


def _prefs_rows(prefs: _Read | None, reads: _Reads, *, public: bool) -> list[Row]:
    out = []
    owned = False
    for name in ("may change serve config", "shields up"):
        off = _off_row(name, public=public)
        if off is not None:
            out.append(off)
            continue
        if prefs is None or prefs.kind == "skipped":
            out.append(Row(MODULE, name, "warn",
                           f"not checked: {prefs.text if prefs else 'not read'}",
                           **(_skipped(prefs, reads) if prefs else
                              dict(problem="Not checked, as Tailscale's settings were "
                                           "not read"))))
            continue
        if prefs.kind == "timeout":
            # The first row that reads the prefs owns the read that timed out.
            out.append(_behind(name, prefs, "tailscale debug prefs", reads, "prefs")
                       if owned else Row(MODULE, name, "fail", prefs.text,
                                         **_hung(reads.binary)))
            owned = True
            continue
        value = prefs.value if prefs.kind == "ok" else None
        if name == "may change serve config":
            out.append(_operator_row(value, reads.binary))
        else:
            out.append(_shields_row(value, reads.binary))
    return out


def _operator_row(prefs: object, binary: str) -> Row:
    name = "may change serve config"
    if not isinstance(prefs, dict) or "OperatorUser" not in prefs:
        return Row(MODULE, name, "off", "tailscale debug prefs does not say who may")
    if ts_._is_root():
        return Row(MODULE, name, "ok", "tunnel runs as root")
    user = ts_._this_user()
    operator = prefs["OperatorUser"]
    if operator == user:
        return Row(MODULE, name, "ok", f"{user} is Tailscale's operator")
    detail = (f"{user or 'this user'} is not Tailscale's operator, so it may not change "
              "the serve config")
    problem = ("This user is not Tailscale's operator, so tunnel can't change what "
               "Tailscale serves")
    gives = ("which lets that user change Tailscale's settings and what it serves without "
             "root")
    if operator:
        return Row(MODULE, name, "fail", detail, problem=problem,
                   fix_words=f"Make {user or 'this user'} Tailscale's operator, {gives}. "
                             f"The current operator, {operator}, loses that role")
    if user:
        return Row(MODULE, name, "fail", detail, problem=problem,
                   fix_words=f"Make {user} Tailscale's operator, {gives}",
                   fix_command=["sudo", binary, "set", f"--operator={user}"])
    sudo = pasted_line(["sudo", binary, "set"])
    return Row(MODULE, name, "fail", detail, problem=problem,
               fix_words=f"Make this user Tailscale's operator with {sudo} "
                         f"--operator=$USER, {gives}")


def _shields_row(prefs: object, binary: str) -> Row:
    name = "shields up"
    if not isinstance(prefs, dict) or "ShieldsUp" not in prefs:
        return Row(MODULE, name, "off", "tailscale debug prefs does not say")
    if prefs.get("ShieldsUp") is True:
        return Row(MODULE, name, "fail", "shields are up, so Funnel can't take connections",
                   problem="Tailscale's shields are up, so Funnel can't take connections",
                   fix_words="Lower the shields, which lets other devices on the "
                             "tailnet, and Funnel, connect to this machine",
                   fix_command=[binary, "set", "--shields-up=false"])
    return Row(MODULE, name, "ok", "shields are down")


# -- each entry ----------------------------------------------------------------------------

class _NotChecked(Exception):
    def __init__(self, row: Row):
        super().__init__(row.detail)
        self.row = row


#: The everyday name of each provider, for a sentence.
_PROVIDERS = {"tailscale": "Tailscale", "cloudflare": "Cloudflare"}


def _entry_problem(state: acts.EntryState, *, unread: bool) -> str:
    """The sentence of an entry's row that is not `ok`, by what its check found."""
    provider = _PROVIDERS.get(state.entry.provider, "its provider")
    if state.check == "orphan" and own.is_own(state.target):
        return ("The service this address was made for is gone, or services can't say, but "
                "tunnel still keeps its address")
    if state.check == "changed" and not state.entry.known:
        return "A newer tunnel recorded this address, so this version can't check it"
    if state.check == "changed" and unread:
        return f"Not checked, as tunnel could not read what {provider} serves now"
    if state.check == "changed":
        return (f"What {provider} serves for this address no longer matches what tunnel "
                "applied")
    return {
        "orphan": "The module that declared this address is gone, but tunnel still keeps it",
        "half": "A change to this address stopped part way",
        "renamed": "This machine's name changed, so the address still uses the old name",
        "missing": "What tunnel applied for this address is no longer live",
        "clash": "Another target uses this target's local port, so an address may reach the "
                 "wrong service",
        "moved": "The target moved, so this address still forwards to where it was",
    }.get(state.check, "This address is not as tunnel recorded it")


def _entry_rows(rec: Record, decls: declare.Declarations, tailscale_keys: list[str],
                reads: _Reads | None) -> list[Row]:
    decls = own.declared(rec, decls)
    now = acts._now(rec, decls)
    clash = declare.clashes(acts._ports(now))
    bad = acts._bad_keys(decls)
    cloud = acts._Live()
    owner = tailscale_keys[0] if tailscale_keys else None
    out = []
    for key in sorted(rec.entries):
        entry = rec.entries[key]
        unread: list[bool] = []

        def live(e: Entry, key: str = key, unread: list[bool] = unread) -> str | None:
            if e.provider != "tailscale":
                got = cloud(e)
                unread.append(isinstance(got, acts._Unread))
                return got
            return _tailscale_live(e, reads, owner=key == owner, name=key)

        try:
            state = acts._state(key, entry, decls, bad, now, clash, live)
        except _NotChecked as exc:
            out.append(exc.row)
            continue
        except Exception as exc:  # noqa: BLE001 - the doctor reports, it never raises
            out.append(Row(MODULE, key, "fail", f"could not be checked: {exc}",
                           problem="Tunnel could not check this address against what is "
                                   "live"))
            continue
        if state.check == "ok":
            url = api.url(entry.host, entry.port)
            out.append(Row(MODULE, key, "ok", f"{url} ({entry.provider}) is live as recorded"))
        else:
            # The fix is the entry state's own, which the verbs print too.
            out.append(Row(MODULE, key, "fail", f"{state.check}: {state.detail}", state.fix,
                           problem=_entry_problem(state, unread=any(unread))))
    return out


def _tailscale_live(entry: Entry, reads: _Reads | None, *, owner: bool, name: str) -> str | None:
    if reads is None:
        raise _NotChecked(Row(MODULE, name, "warn", "not checked: tailscale was not read",
                              problem="Not checked, as Tailscale was not asked"))
    status = reads.got.get("status")
    serve = reads.got.get("serve")
    for got, what, read in ((status, "tailscale status", "status"),
                            (serve, "tailscale serve status", "serve")):
        if got is None:
            raise _NotChecked(Row(MODULE, name, "warn", "not checked: no tailscale CLI",
                                  **_no_cli()))
        if got.kind == "ok":
            continue
        if got.kind == "timeout" and what == "tailscale serve status" and owner:
            raise _NotChecked(Row(MODULE, name, "fail", got.text, **_hung(reads.binary)))
        raise _NotChecked(_behind(name, got, what, reads, read))
    try:
        host = reads.ts.host()
    except ReadError as exc:
        return exc.reason
    return ts_.live_state(serve.value, entry, host)


__all__ = ["BUDGET", "READ_WAIT", "CONNECT_WAIT", "MIN_VERSION", "RENEWAL_VERSION",
           "TAILSCALE_ROWS", "rows"]
