"""The watch of an agent's pages: every document the browser asks for is judged first.

An agent's browser starts on a blank page. Before the supervisor answers that the browser
is ready, it attaches one `Watch` to the browser's DevTools endpoint (`attach`) and turns
on interception at the browser's own level (`Fetch.enable` in the browser's session), so
every document request of every page, popup, tab a driver opens, browser context and
frame is paused for the watch, a new tab's very first one included. A tab's own
interception would come too late for that one: a tab opened at an address asks for it
before anything attached to the tab can act. The watch also attaches to each page and
frame as it starts (`waitForDebuggerOnStart`), to hear of the addresses it shows. Only
then does the supervisor load the requested address (`Watch.go`), after the open is
published.

What is judged: document requests only (resource type `Document`), never a script or an
image. A request is the top page's when its frame is a page target's own; the watch asks
the browser about a frame it hasn't met. Each address is read through `urls.py` alone. The deny and
challenge lists count for the top page and every frame; the profile's sites count for the
top page only, since ordinary pages embed other hosts. Each step of a redirect is judged,
and the steps count as one navigation.

What follows:

- a page of the challenge list: the request fails, the profile is held (`holds.hold`) and
  the watch's `problem` says so, which closes the browser;
- a denied page, or a top page outside the profile's sites: the request fails, one
  refused `navigate` line goes in the audit, and the browser stays;
- a top-level navigation past the profile's `navigations_max` in this open: refused;
- one inside the profile's least gap (`launch.pace_left`, the clock `open` shares): the
  request waits, up to `launch.PACE_WAIT_MAX_S`; a longer wait is refused. The open's own
  first page is the open's, so it waits for no gap;
- an allowed top-level navigation: one `navigate` line, and `launch.mark_open`.

An address that changes with no request (a history change in a page, a page shown again
from the back/forward cache) is judged when the browser reports it; a denied one sends
that tab to a blank page, so it was drawn for a moment (a miss). A lost connection, or a
browser that refuses interception, is a `problem` too: the browser closes.

`ready(places, session)` and `check(places, record)` are the seams the supervisor and
`open` read (`launch.READINESS`, `launch.WATCHES`). Misses: the watch can't tell which
DevTools client caused a request, nor see a challenge drawn in a page with no address of
its own.
"""

from __future__ import annotations

import contextlib
import heapq
import importlib.util
import itertools
import json
import threading
import time
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import audit, holds, settings, urls
from .places import Places

#: How long `attach` waits for the browser's first page to be under the watch.
ATTACH_S = 10.0
#: How often the watch's loop wakes with nothing to read, in seconds.
TICK_S = 0.1
#: The page a denied address change sends its tab to.
BLANK = "about:blank"
#: Why a failed request failed, as the browser shows it.
BLOCKED = "BlockedByClient"
#: Target types the browser-level attach leaves out: the browser itself and the tab
#: wrapper, whose page is attached in its place.
_FILTER = [{"type": "browser", "exclude": True}, {"type": "tab", "exclude": True}, {}]
#: What the browser pauses for the watch: each document, before it is asked for.
_PATTERNS = [{"urlPattern": "*", "resourceType": "Document", "requestStage": "Request"}]
#: The targets that show documents, whose addresses the watch follows.
_DOCUMENT_TARGETS = frozenset({"iframe", "page"})
#: What a frame that is no target of its own is, for `Watch.kinds`.
_FRAME = "frame"

#: The watch attached in this process, by the open's generation.
_ATTACHED: dict[str, Watch] = {}


class WatchFailed(Exception):
    """A watch that couldn't be attached; the text says why."""


def ready(places: Places, session) -> str:
    """Why an agent's pages can't be watched in this install, or ""."""
    if importlib.util.find_spec("websockets") is None:
        return "the watch of an agent's pages needs the websockets package; reinstall moxi-browsers"
    return ""


def check(places: Places, record) -> str:
    """The supervisor's poll: why the open of `record` must end, or ""."""
    if record is None:
        return ""
    found = _ATTACHED.get(record.generation)
    return "" if found is None else found.problem()


def browser_socket(store: Path, endpoint: str) -> str:
    """The browser-level DevTools socket of the browser on `store`: the port of
    `endpoint` and the path the browser wrote under it in `DevToolsActivePort`."""
    from .launch import DEVTOOLS_FILE

    try:
        lines = (store / DEVTOOLS_FILE).read_text(encoding="utf-8").split("\n")
    except (OSError, UnicodeDecodeError) as exc:
        raise WatchFailed(f"the browser's {DEVTOOLS_FILE} can't be read ({exc})") from None
    path = lines[1].strip() if len(lines) > 1 else ""
    if not path.startswith("/devtools/browser/"):
        raise WatchFailed(f"the browser's {DEVTOOLS_FILE} names no browser socket")
    port = urllib.parse.urlsplit(endpoint).port
    return f"ws://127.0.0.1:{port}{path}"


def attach(places: Places, *, name: str, generation: str, who: audit.Who, store: Path,
           endpoint: str, connect: Callable | None = None, timeout_s: float = ATTACH_S
           ) -> Watch:
    """Attach a watch to the browser on `store` at `endpoint` and start its loop; returns
    once the browser's pages are under it. Raises `WatchFailed`."""
    url = browser_socket(store, endpoint)
    if connect is None:
        from websockets.sync.client import connect as ws_connect

        def connect(address):
            return ws_connect(address, open_timeout=timeout_s, max_size=None,
                              compression=None, proxy=None, legacy=True)
    try:
        conn = connect(url)
    except Exception as exc:  # noqa: BLE001 - websockets raises several kinds
        raise WatchFailed(f"the browser's DevTools socket doesn't answer ({exc})") from None
    found = Watch(places, name=name, generation=generation, who=who, conn=conn)
    found.start()
    if not found.wait_attached(timeout_s):
        problem = found.problem() or f"no page came under the watch within {timeout_s:g} seconds"
        found.close()
        raise WatchFailed(problem)
    _ATTACHED[generation] = found
    return found


@dataclass
class _Target:
    session: str
    target: str
    kind: str
    watched: bool = False


@dataclass(frozen=True)
class Verdict:
    """What the watch makes of one address: `allow`, `deny` or `challenge`, and why."""

    kind: str
    why: str = ""


class Watch:
    """One browser's watch. `handle` takes one DevTools message; `run` reads them from
    the connection until it closes. Commands go out through `conn.send`."""

    def __init__(self, places: Places, *, name: str, generation: str, who: audit.Who,
                 conn, clock: Callable[[], float] = time.monotonic):
        self.places = places
        self.name = name
        self.generation = generation
        self.who = who
        self.conn = conn
        self.clock = clock
        self._ids = itertools.count(1)
        self._replies: dict[int, Callable[[dict], None]] = {}
        self._targets: dict[str, _Target] = {}
        #: The kind of each target and frame met, by its id: a page's id is its top
        #: frame's.
        self.kinds: dict[str, str] = {}
        self._asking: dict[str, list[dict]] = {}
        self._intercepting = False
        self._timers: list[tuple[float, int, Callable[[], None]]] = []
        self._problem = ""
        self._attached = threading.Event()
        self._thread: threading.Thread | None = None
        self._stopping = False
        self._send_lock = threading.Lock()
        self.first_page: str = ""
        self._first_go: str = ""
        self.navigations = 0
        self._last_due = float("-inf")
        self._held = False

    # -- the loop ------------------------------------------------------------------------

    def start(self) -> None:
        """Turn on interception and ask for every target at the browser's level, then read
        in a thread of its own."""
        self.send("Fetch.enable", {"patterns": _PATTERNS}, reply=self._intercepted)
        self.send("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": True,
                                           "flatten": True, "filter": _FILTER},
                  reply=self._browser_attached)
        self._thread = threading.Thread(target=self.run, name=f"browsers-watch-{self.name}",
                                        daemon=True)
        self._thread.start()

    def run(self) -> None:
        while not self._stopping:
            try:
                text = self.conn.recv(timeout=self._wait())
            except TimeoutError:
                text = None
            except Exception as exc:  # noqa: BLE001 - a closed or broken socket
                if not self._stopping:
                    self.fail(f"the watch of its pages was lost ({type(exc).__name__})")
                return
            try:
                if text is not None:
                    self.handle(json.loads(text))
                self.pump()
            except Exception as exc:  # noqa: BLE001 - a judge that fails closes the open
                self.fail(f"the watch of its pages failed ({exc})")
                return

    def _wait(self) -> float:
        if not self._timers:
            return TICK_S
        return max(0.0, min(TICK_S, self._timers[0][0] - self.clock()))

    def pump(self) -> None:
        """Run each timer that is due."""
        while self._timers and self._timers[0][0] <= self.clock():
            _, _, action = heapq.heappop(self._timers)
            action()

    def later(self, due: float, action: Callable[[], None]) -> None:
        heapq.heappush(self._timers, (due, next(self._ids), action))

    def wait_attached(self, timeout_s: float) -> bool:
        return self._attached.wait(timeout_s) and not self._problem

    def problem(self) -> str:
        return self._problem

    def fail(self, why: str) -> None:
        if not self._problem:
            self._problem = why
        self._attached.set()

    def close(self) -> None:
        self._stopping = True
        _ATTACHED.pop(self.generation, None)
        with contextlib.suppress(Exception):
            self.conn.close()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=2.0)

    def send(self, method: str, params: dict | None = None, *, session: str = "",
             reply: Callable[[dict], None] | None = None) -> int:
        number = next(self._ids)
        message = {"id": number, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        if reply is not None:
            self._replies[number] = reply
        with self._send_lock:
            self.conn.send(json.dumps(message))
        return number

    def go(self, url: str) -> None:
        """Load the open's own address in the browser's first page."""
        target = self._targets.get(self.first_page)
        if target is None:
            self.fail("the browser has no page to load the address in")
            return
        self._first_go = target.target
        self.send("Page.navigate", {"url": url}, session=self.first_page)

    # -- messages -------------------------------------------------------------------------

    def handle(self, message: dict) -> None:
        if "id" in message:
            reply = self._replies.pop(message["id"], None)
            if reply is not None:
                reply(message)
            return
        method = message.get("method", "")
        params = message.get("params") or {}
        session = message.get("sessionId", "")
        if method == "Target.attachedToTarget":
            self._on_attached(params)
        elif method == "Target.detachedFromTarget":
            self._targets.pop(params.get("sessionId", ""), None)
        elif method == "Fetch.requestPaused":
            self._on_paused(params)
        elif method == "Page.navigatedWithinDocument":
            self._on_shown(session, params.get("frameId", ""), params.get("url", ""))
        elif method == "Page.frameNavigated":
            frame = params.get("frame") or {}
            self._on_shown(session, frame.get("id", ""),
                           str(frame.get("url", "")) + str(frame.get("urlFragment", "")),
                           top=not frame.get("parentId"))

    def _intercepted(self, reply: dict) -> None:
        """The browser's answer to interception; with a first page it completes the
        attach."""
        if "error" in reply:
            self.fail("the browser refused interception of its pages "
                      f"({reply['error'].get('message', '')})")
            return
        self._intercepting = True
        if self.first_page:
            self._attached.set()

    def _browser_attached(self, reply: dict) -> None:
        if "error" in reply:
            self.fail(f"the browser refused the watch ({reply['error'].get('message', '')})")

    def _on_attached(self, params: dict) -> None:
        info = params.get("targetInfo") or {}
        session = str(params.get("sessionId", ""))
        target = _Target(session=session, target=str(info.get("targetId", "")),
                         kind=str(info.get("type", "")))
        self._targets[session] = target
        self.kinds[target.target] = target.kind
        if target.kind in _DOCUMENT_TARGETS:
            self.send("Page.enable", session=session)
            self.send("Target.setAutoAttach", {
                "autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True},
                session=session)
        self.send("Runtime.runIfWaitingForDebugger", session=session)
        target.watched = True
        if target.kind == "page" and not self.first_page:
            self.first_page = session
            if self._intercepting:
                self._attached.set()

    # -- judging --------------------------------------------------------------------------

    def judge(self, url: str, *, top: bool) -> Verdict:
        """The verdict on `url` as a top page or a frame, by the config read now."""
        from .launch import url_problem

        try:
            policy = settings.read_at(self.places)
        except Exception as exc:  # noqa: BLE001 - a config that can't be read allows nothing
            return Verdict("deny", f"the config can't be read ({exc})")
        profile = policy.profile(self.name)
        if profile is None or profile.retired:
            return Verdict("deny", f"profile {self.name} is no longer registered for agents")
        found = urls.challenge_match(url, policy.challenge_urls)
        if found:
            return Verdict("challenge", f"{url} is a challenge page ({found}), which the "
                                        "person deals with")
        if top:
            problem = url_problem(url, profile, policy, person=False)
            return Verdict("deny", problem) if problem else Verdict("allow")
        found = urls.deny_match(url, policy.deny_urls)
        if found:
            return Verdict("deny", f"{url} is a page agents never open ({found})")
        return Verdict("allow")

    def _policy_numbers(self) -> tuple[float, int]:
        policy = settings.read_at(self.places)
        profile = policy.profile(self.name)
        return policy.min_gap_s(profile), policy.navigations_max(profile)

    def _on_paused(self, params: dict) -> None:
        """A paused request: judged now when its frame is known, else once the browser
        says what the frame is."""
        frame = str(params.get("frameId", ""))
        if frame in self.kinds:
            self._on_request(params)
            return
        if frame in self._asking:
            self._asking[frame].append(params)
            return
        self._asking[frame] = [params]

        def told(reply: dict) -> None:
            info = (reply.get("result") or {}).get("targetInfo") or {}
            self.kinds.setdefault(frame, str(info.get("type", "")) or _FRAME)
            for one in self._asking.pop(frame, []):
                self._on_request(one)
        self.send("Target.getTargetInfo", {"targetId": frame}, reply=told)

    def _on_request(self, params: dict) -> None:
        session = ""
        request = params.get("request") or {}
        url = str(request.get("url", "")) + str(request.get("urlFragment", ""))
        request_id = params.get("requestId", "")
        frame = str(params.get("frameId", ""))
        top = self.kinds.get(frame) == "page"
        verdict = self.judge(url, top=top)
        if verdict.kind == "challenge":
            self._fail_request(session, request_id)
            self._hold(verdict.why, url)
            return
        if verdict.kind == "deny":
            self._fail_request(session, request_id)
            self._log(url, "refused", verdict.why, top=top)
            return
        if not top:
            self._continue(session, request_id)
            return
        if params.get("redirectedRequestId"):
            self._continue(session, request_id)
            self._log(url, "done", "", top=True, redirect=True)
            return
        gap, most = self._policy_numbers()
        if self.navigations >= most:
            self._fail_request(session, request_id)
            self._log(url, "refused", f"profile {self.name} has had its {most} navigations "
                                      "in this open; the agent closes it and opens it again",
                      top=True)
            return
        first = self._first_go and frame == self._first_go
        if first:
            self._first_go = ""
            due = self.clock()
        else:
            from .launch import PACE_WAIT_MAX_S, pace_left

            now = self.clock()
            due = max(now + (pace_left(self.places, self.name, gap) if gap else 0.0),
                      self._last_due + gap)
            if due - now > PACE_WAIT_MAX_S:
                self._fail_request(session, request_id)
                self._log(url, "refused", f"profile {self.name} navigates again in "
                                          f"{due - now:.0f} seconds, its least gap", top=True)
                return
        self.navigations += 1
        self._last_due = due
        waited = max(0.0, due - self.clock())

        def go_on() -> None:
            from .launch import mark_open

            mark_open(self.places, self.name)
            self._continue(session, request_id)
            self._log(url, "done", "", top=True,
                      **({"waited_s": round(waited)} if round(waited) else {}))

        if waited > 0:
            self.later(due, go_on)
        else:
            go_on()

    def _on_shown(self, session: str, frame: str, url: str, *, top: bool | None = None
                  ) -> None:
        """An address the browser shows: judged when it is http or https."""
        try:
            if urls.read(url) is None:
                return
        except urls.AddressError:
            pass
        target = self._targets.get(session)
        if top is None:
            top = target is not None and target.kind == "page" and frame == target.target
        verdict = self.judge(url, top=bool(top))
        if verdict.kind == "allow":
            return
        if verdict.kind == "challenge":
            self._hold(verdict.why, url)
            return
        page = self._page_of(session)
        if page:
            self.send("Page.navigate", {"url": BLANK}, session=page)
        self._log(url, "refused", verdict.why + "; its tab was sent to a blank page",
                  top=bool(top))

    def _page_of(self, session: str) -> str:
        target = self._targets.get(session)
        if target is not None and target.kind in _DOCUMENT_TARGETS:
            return session
        return ""

    def _fail_request(self, session: str, request_id: str) -> None:
        self.send("Fetch.failRequest", {"requestId": request_id, "errorReason": BLOCKED},
                  session=session)

    def _continue(self, session: str, request_id: str) -> None:
        self.send("Fetch.continueRequest", {"requestId": request_id}, session=session)

    def _log(self, url: str, result: str, why: str, *, top: bool, **detail) -> None:
        detail = {"generation": self.generation, **({"why": why} if why else {}),
                  **({} if top else {"frame": True}), **detail}
        with contextlib.suppress(OSError):
            audit.append(self.places, audit.line("navigate", result, self.who,
                                                 profile=self.name, url=url, detail=detail))

    def _hold(self, why: str, url: str) -> None:
        """Hold the profile for a challenge, then close the browser by `problem`."""
        if self._held:
            return
        self._held = True
        try:
            holds.hold(self.places, self.name, why, self.who, url=url)
        except holds.NotLogged:
            pass
        except Exception as exc:  # noqa: BLE001 - the browser closes either way
            why = f"{why}; the hold couldn't be written ({exc})"
        self.fail(f"profile {self.name} is held: {why}")


__all__ = [
    "ATTACH_S",
    "BLANK",
    "BLOCKED",
    "Verdict",
    "Watch",
    "WatchFailed",
    "attach",
    "browser_socket",
    "check",
    "ready",
]
