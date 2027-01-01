"""Who may say yes to an act, how anyone else asks the person, and the command they run.

The person at their own terminal, the core's `moxi.terminal.person()`, is asked as before:
the act's lines, then `Go ahead? [y/N]`, and `--yes` answers for them. For any other run
`--yes` is read as nothing, and the act changes nothing until the person has said yes to
that exact act through the launcher's shared approval:

- **Asking** (`request_ask`). The words of the request are the act's lines, a question
  first, as the person would have seen them at the terminal; they are never cut. The
  digest (`digest`) is a hash of tunnel's record path, the act's command (the verb, the
  target and its options) and those words, and for an agent's own server the time its
  service was added, so a yes covers exactly what the person read, once. A new request, or the open one for the same digest given back, exits 75 with its
  id and the command to run after the yes. A request another call is still sending is
  left alone, exit 75. One that reached nobody is ended (`end_approval`), so a late yes
  can't act on it, and the act is refused (exit 3) with the person's command, as it is
  with no launcher, one older than `LAUNCHER_INTERFACE`, one that fails, and words longer
  than its `words_limit()`.
- **After the yes** (`RequestUse`), the same command with `--request ID`. The act plans
  again and the request's answer is read before the locks: no answer yet exits 75; a no,
  one out of time, a used or ended one, an unknown id and another digest (the plan
  changed) are refused, exit 3, and the agent asks again. Under the locks the plan is
  made again and, when it is the same, the yes is used (`use_approval`); an act refused
  before it changed anything gives the yes back (`free_approval`).

The check stops a slip and guides agents that follow their rules; it is no wall. Any
program that runs as this user can call the provider itself, and a run over `ssh -t`
reads as the person.
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Callable, Sequence

from moxi import exit as codes
from moxi import terminal

from .errors import Refused, TunnelError

Confirm = Callable[[list[str]], bool]

#: The words that run tunnel's command line.
PROGRAM = ("moxi", "tunnel")
#: The module tunnel asks through, the interface whose calls it uses, and the name it
#: asks as.
LAUNCHER, LAUNCHER_INTERFACE, ASKER = "launcher", 12, "tunnel"
#: The launcher's calls tunnel makes.
CALLS = ("ask_approval", "end_approval", "free_approval", "read_approval", "use_approval",
         "words_limit")
#: The launcher's lines when another call is still sending this request's parts.
SENDING_NOW = ("no-door: another call is sending this request's parts now",
               "ask again in a minute")
#: Why a request's yes can't be used, by the launcher's state.
STOPPED = {"ended": "it was ended", "expired": "it was not answered in time",
           "refused": "the person said no", "unchecked": "its yes was quoted without the "
                                                         "person's message found",
           "unknown": "it is no request of tunnel's", "used": "its yes was used already"}


class Waiting(TunnelError):
    """Nothing has changed yet: a request waits for the person's answer, or another call
    is sending it. `request` is its id, None when it has none yet."""

    exit_code = codes.TEMPFAIL

    def __init__(self, reason: str, fix: str | None = None, *, request: str | None = None):
        super().__init__(reason, fix)
        self.request = request


def command(verb: str, target: str | None = None, *, provider: str | None = None,
            port: int | None = None, hostname: str | None = None, replace: bool = False,
            forget: bool = False, loopback_port: int | None = None,
            program: Sequence[str] = PROGRAM) -> tuple[str, ...]:
    """The words of the act's command, with every option that changes what it does."""
    words = [*program, verb]
    if target is not None:
        words.append(target)
    if loopback_port is not None:
        words += ["--loopback-port", str(loopback_port)]
    if provider is not None:
        words += ["--provider", provider]
    if port is not None:
        words += ["--port", str(port)]
    if hostname is not None:
        words += ["--hostname", hostname]
    if replace:
        words.append("--replace")
    if forget:
        words.append("--forget")
    return tuple(words)


def is_person() -> bool:
    """Whether this run is the person's own, at their own terminal."""
    return terminal.person()


def theirs(words: Sequence[str], why: str | None = None) -> Refused:
    """The refusal of an act that is the person's to say yes to: nothing changed, and the
    command they run at their own terminal."""
    reason = "only the person can say yes to this, at their own terminal; nothing was changed"
    if why:
        reason += f" ({why})"
    return Refused(reason, "run at your own terminal: " + terminal.pasted_line(words))


def person_ask(*, yes: bool, out) -> Confirm:
    """The person's confirm: the lines, then `Go ahead? [y/N]`, which `yes` answers."""

    def ask(lines: list[str]) -> bool:
        for line in lines:
            print(line, file=out)
        if yes:
            return True
        if not (sys.stdin and sys.stdin.isatty()):
            raise Refused("there is no terminal to confirm on",
                          "run it again in a terminal and answer y")
        print("Go ahead? [y/N] ", end="", file=out, flush=True)
        return sys.stdin.readline().strip().lower() in ("y", "yes")

    return ask


def launcher():
    """The launcher's API at `LAUNCHER_INTERFACE` with every call tunnel makes, else None
    and why: none installed, or an older one, is a normal case."""
    from moxi import modules
    from moxi.paths import UnfencedTest

    try:
        found = modules.load(LAUNCHER, interface=LAUNCHER_INTERFACE)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- no launcher to ask is a refusal, not a crash
        return None, f"the launcher can't be loaded ({_line(exc)})"
    api = found.api if found is not None and found.ok else None
    if api is None or not all(callable(getattr(api, name, None)) for name in CALLS):
        return None, (f"no launcher at interface {LAUNCHER_INTERFACE} is installed to ask "
                      "the person through")
    return api, None


def _line(exc: BaseException) -> str:
    return " ".join(str(exc).split()) or type(exc).__name__


def digest(words: Sequence[str], text: str, bind: Sequence[str] = ()) -> str:
    """The digest of the act `words` with the request's words `text`, bound to tunnel's
    record here and to `bind`, what the act binds its yes to beside the words (an agent's
    own server's service `created` time)."""
    from . import record

    parts = [str(record.record_path()), list(words), text]
    if bind:
        parts.append(list(bind))
    payload = json.dumps(parts)
    return "tunnel:" + hashlib.sha256(payload.encode()).hexdigest()


def _after(words: Sequence[str], request: str) -> str:
    return terminal.pasted_line([*words, "--request", request])


def _sending_now(asked) -> bool:
    """Whether `asked` is another call still sending this request, not a send that failed."""
    lines = tuple(getattr(asked, "lines", ()) or ())
    return (getattr(asked, "outcome", None) == "no-door"
            and bool(getattr(asked, "later", False))
            and all(line in lines for line in SENDING_NOW))


def request_ask(words: Sequence[str], *, out,
                bind: Callable[[], Sequence[str]] = tuple) -> Confirm:
    """The confirm of a run that isn't the person's, with no `--request`: it prints the
    lines and asks the person for this exact act through the launcher, its digest bound
    to what `bind()` gives. It never says yes: it raises `Waiting` (exit 75) once a request
    waits, else the person's command (`theirs`, exit 3) with why nothing was asked."""

    def ask(lines: list[str]) -> bool:
        for line in lines:
            print(line, file=out)
        api, why = launcher()
        if api is None:
            raise theirs(words, why)
        text = "\n".join(lines)
        try:
            limit = int(api.words_limit())
        except Exception as exc:  # noqa: BLE001 -- a launcher that can't say asks nothing
            raise theirs(words, f"the launcher can't say how long a request may be "
                                f"({_line(exc)})") from None
        if len(text) > limit:
            raise theirs(words, f"the request would be {len(text)} characters, and the "
                                f"launcher takes {limit}")
        try:
            asked = api.ask_approval(ASKER, text, digest(words, text, bind()), tuple(words))
        except Exception as exc:  # noqa: BLE001 -- the launcher's refusal, said as no ask
            raise theirs(words, f"the launcher refused the request ({_line(exc)})") \
                from None
        rid = getattr(asked, "id", None)
        said = [str(one) for one in getattr(asked, "lines", ()) or ()]
        if _sending_now(asked):
            raise Waiting("the same act is being asked for right now; nothing has changed",
                          "ask again in a minute")
        if getattr(asked, "outcome", None) == "no-door" or not rid:
            reason = (rid and getattr(asked, "why", None)) or next(
                (one.removeprefix("no-door: ") for one in said
                 if one.startswith("no-door: ")), None) or "no way to reach the person"
            if rid:
                _end(api, rid, "nobody could be reached; the person runs the command "
                               "themselves")
            raise theirs(words, f"the person can't be asked: {reason}")
        for one in said:
            print(f"  {one}", file=out)
        if getattr(asked, "state", None) == "allowed":
            print("The person said yes already.", file=out)
        print("Or the person runs it at their own terminal: " + terminal.pasted_line(words),
              file=out)
        raise Waiting(f"request {rid} asks the person; nothing has changed yet",
                      f"after their yes, run: {_after(words, rid)}", request=rid)

    return ask


def _end(api, request: str, why: str) -> None:
    try:
        api.end_approval(ASKER, request, why)
    except Exception:  # noqa: BLE001, S110 -- the refusal stands without the end
        pass


class RequestUse:
    """The confirm of `--request ID`: before the locks it reads the request's answer and
    says yes only when the person said yes to these words; under the locks `take` uses the
    yes once, and `give_back` frees it when the act changed nothing."""

    def __init__(self, words: Sequence[str], request: str, *, out):
        self.words = tuple(words)
        self.request = request
        self.out = out
        self.taken = False
        #: What the act binds its yes to beside the lines; set by the act before it asks.
        self.bind: tuple = ()

    def aside(self, lines: list[str]) -> None:
        """Print the caller's own lines."""
        for line in lines:
            print(line, file=self.out)

    def _api(self):
        api, why = launcher()
        if api is None:
            raise theirs(self.words, f"request {self.request} can't be read: {why}")
        return api

    def _refused(self, why: str) -> Refused:
        return Refused(f"request {self.request} can't be used for this act: {why}; nothing "
                       "has changed", "ask again: " + terminal.pasted_line(self.words))

    def _waiting(self) -> Waiting:
        return Waiting(f"request {self.request} has no answer yet; nothing has changed",
                       f"once the person has answered, run: "
                       f"{_after(self.words, self.request)}", request=self.request)

    def __call__(self, lines: list[str]) -> bool:
        for line in lines:
            print(line, file=self.out)
        api = self._api()
        text = "\n".join(lines)
        try:
            answer = api.read_approval(ASKER, self.request)
        except Exception as exc:  # noqa: BLE001 -- a read that fails changes nothing
            raise self._refused(f"it can't be read ({_line(exc)})") from None
        state = getattr(answer, "state", None) or "unknown"
        if state in ("asked", "untold"):
            raise self._waiting()
        if state != "allowed":
            raise self._refused(STOPPED.get(state, state))
        if getattr(answer, "digest", None) != digest(self.words, text, self.bind):
            raise self._refused(_CHANGED)
        return True

    def take(self, lines: list[str]) -> None:
        """Use the yes, under the act's locks, for the plan made again there."""
        api = self._api()
        text = "\n".join(lines)
        try:
            used = api.use_approval(ASKER, self.request, digest(self.words, text, self.bind))
        except Exception as exc:  # noqa: BLE001 -- a yes that can't be used changes nothing
            raise self._refused(f"its yes can't be used ({_line(exc)})") from None
        if getattr(used, "outcome", None) == "used":
            self.taken = True
            return
        stopped = getattr(used, "stopped", None) or getattr(used, "state", None) or "unknown"
        if stopped in ("asked", "untold"):
            raise self._waiting()
        if stopped == "other-digest":
            raise self._refused(_CHANGED)
        raise self._refused(STOPPED.get(stopped, stopped))

    def give_back(self) -> None:
        """Free the yes this act used, when it was refused before it changed anything."""
        if not self.taken:
            return
        self.taken = False
        api, _ = launcher()
        if api is None:
            return
        try:
            api.free_approval(ASKER, self.request)
        except Exception:  # noqa: BLE001, S110 -- the refusal stands without the free
            pass


#: Why a yes doesn't fit the act now.
_CHANGED = "what the act would do has changed since the person said yes"


def asker(words: Sequence[str], *, yes: bool, out, request: str | None = None) -> Confirm:
    """The confirm of the act `words`: with `request`, the use of that request's yes;
    else the person's when this run is theirs, else one that asks the person through the
    launcher and changes nothing. The person test runs when the act first asks."""
    if request is not None:
        return RequestUse(words, request, out=out)
    return _Asker(words, yes=yes, out=out)


class _Asker:
    """The confirm `asker` gives with no request: the person's, or a request to them,
    chosen when the act first asks."""

    def __init__(self, words: Sequence[str], *, yes: bool, out):
        self.words = tuple(words)
        self.yes = yes
        self.out = out
        self.chosen: Confirm | None = None
        #: What the act binds its yes to beside the lines; set by the act before it asks.
        self.bind: tuple = ()

    def aside(self, lines: list[str]) -> None:
        """Print the caller's own lines."""
        for line in lines:
            print(line, file=self.out)

    def free(self, lines: list[str]) -> bool:
        """The confirm of an act anyone may do without the person: the person is asked as
        ever; any other run prints the lines and goes ahead."""
        if is_person():
            return self(lines)
        self.aside(lines)
        return True

    def __call__(self, lines: list[str]) -> bool:
        if self.chosen is None:
            self.chosen = (person_ask(yes=self.yes, out=self.out) if is_person()
                           else request_ask(self.words, out=self.out, bind=lambda: self.bind))
        return self.chosen(lines)


__all__ = ["ASKER", "CALLS", "Confirm", "LAUNCHER", "LAUNCHER_INTERFACE", "PROGRAM",
           "RequestUse", "SENDING_NOW", "STOPPED", "Waiting", "asker", "command", "digest",
           "is_person", "launcher", "person_ask", "request_ask", "theirs"]
