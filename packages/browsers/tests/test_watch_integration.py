"""The watch of an agent's pages against a real Chrome or Chromium, headed on a separate
display of its own, browsing a local server only. The server keeps every path it is
asked for, so a page the watch refused is one the server never saw.

The test plays the agent's driver over the browser's DevTools endpoint: it opens a tab
of its own, with interception of its own, a popup, a new browser context and a page
with frames of another site, and follows redirects. Skipped where no separate display
or no Chrome is to be had."""

from __future__ import annotations

import contextlib
import json
import os
import queue
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from moxi import proc

from moxi_browsers import audit, display, engines, holds, launch, lock, records, settings, watch
from moxi_browsers.records import OpenRecord, Owner, stamp

pytestmark = [pytest.mark.browser, pytest.mark.timeout(240, method="thread")]

DISPLAY = display.status()
SLEEPS = "import time\ntime.sleep(300)\n"
DENIED = "/settings/security"


def until(check, timeout_s=20.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        found = check()
        if found:
            return found
        time.sleep(0.05)
    return check()


class Site(BaseHTTPRequestHandler):
    """The local server's pages; `server.hits` keeps each path asked for."""

    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802 -- the handler's own name
        self.server.hits.append(self.path)
        port = self.server.server_address[1]
        path = self.path.partition("?")[0]
        moves = {"/redirect": "/hop", "/hop": "/two", "/redirect-deny": DENIED}
        if path in moves:
            self.send_response(302)
            self.send_header("Location", moves[path])
            self.end_headers()
            return
        body = f"<title>{path}</title><p>{path}</p>"
        if path == "/frames":
            body += (f'<iframe src="http://localhost:{port}/embed"></iframe>'
                     f'<iframe src="http://localhost:{port}{DENIED}?frame"></iframe>')
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    server.hits = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    server.base = f"http://127.0.0.1:{server.server_address[1]}"
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def chrome(account_places):
    for engine in ("chrome", "chromium"):
        for path in engines.usual_binaries(engine, account_places):
            if path.is_file():
                return path
    pytest.skip("no Chrome or Chromium is installed in its usual places")


class Driver:
    """The agent's own DevTools client: commands by number, events kept, and each
    request paused in a session of `intercepting` continued."""

    def __init__(self, url):
        from websockets.sync.client import connect

        self.conn = connect(url, max_size=None, compression=None, proxy=None, legacy=True)
        self.ids = iter(range(1, 1_000_000))
        self.answers: dict[int, queue.Queue] = {}
        self.events: list[dict] = []
        self.intercepting: set[str] = set()
        self.continued: list[str] = []
        self.lock = threading.Lock()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        with contextlib.suppress(Exception):
            for text in self.conn:
                message = json.loads(text)
                if "id" in message:
                    self.answers.setdefault(message["id"], queue.Queue()).put(message)
                    continue
                self.events.append(message)
                session = message.get("sessionId", "")
                if (message.get("method") == "Fetch.requestPaused"
                        and session in self.intercepting):
                    self.continued.append(message["params"]["request"]["url"])
                    self.send("Fetch.continueRequest",
                              {"requestId": message["params"]["requestId"]},
                              session=session, wait=False)

    def send(self, method, params=None, *, session="", wait=True):
        with self.lock:
            number = next(self.ids)
        box = self.answers.setdefault(number, queue.Queue())
        message = {"id": number, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        self.conn.send(json.dumps(message))
        if not wait:
            return None
        found = box.get(timeout=20)
        assert "error" not in found, (method, found)
        return found.get("result", {})

    def attach(self, target):
        return self.send("Target.attachToTarget", {"targetId": target,
                                                   "flatten": True})["sessionId"]

    def pages(self):
        return [one for one in self.send("Target.getTargets")["targetInfos"]
                if one["type"] == "page"]

    def close(self):
        with contextlib.suppress(Exception):
            self.conn.close()


@pytest.fixture
def opened(account_places, make_store, tmp_path, site, chrome):
    """An agent's open of profile `work` (sites 127.0.0.1) at `site/ok` under a real
    supervisor in a thread of this process; returns the supervisor, its thread and
    result, and a driver on its endpoint. Everything it starts ends after the test."""
    if not DISPLAY.available:
        pytest.skip(f"no separate display can be made here: {DISPLAY.detail}")
    store = tmp_path / "store"
    account_places.config_file.parent.mkdir(parents=True, exist_ok=True)
    account_places.config_file.write_text(
        "[pace]\nmin_gap_s = 0\n\n[profiles.work]\nengine = \"chrome\"\n"
        f"dir = {json.dumps(str(store))}\nsites = [\"127.0.0.1\"]\n"
        "extra_args = [\"--disable-background-networking\", \"--disable-component-update\"]\n",
        encoding="utf-8")
    profile = settings.read_at(account_places).profile("work")
    session = subprocess.Popen([sys.executable, "-c", SLEEPS])
    assert until(lambda: proc.identity(session.pid) is not None)
    owner = Owner("agent", session="s1", harness="claude", comms="agent-a",
                  session_proc=proc.identity(session.pid))
    command = proc.identity(os.getpid())
    handshake_dir = launch.launch_dir(account_places, "work", "g1")
    handshake_dir.mkdir(parents=True)
    spec = {"places": launch.places_dict(account_places), "profile": "work",
            "generation": "g1", "argv": launch.browser_argv(str(chrome), profile, "", agent=True),
            "env": launch.browser_env(os.environ, agent=True), "owner": owner.to_dict(),
            "command": records.proc_dict(command), "ready_s": 30.0, "approval": None,
            "url": site.base + "/ok"}
    opening = OpenRecord(profile="work", generation="g1", phase="opening", command=command,
                         owner=owner, opened_at=stamp(time.time()))
    with lock.profile_mutex(account_places, "work"):
        lock.publish(account_places, opening)
    one = launch.Supervisor(json.loads(json.dumps(spec)), handshake_dir)
    result = []
    thread = threading.Thread(target=lambda: result.append(one.run()), daemon=True)
    thread.start()
    driver = None
    try:
        ready = launch.await_ready(account_places, "work", "g1", command)
        with lock.profile_mutex(account_places, "work"):
            lock.publish(account_places, OpenRecord(
                profile="work", generation="g1", phase="live", command=command, owner=owner,
                opened_at=opening.opened_at, browser=ready.browser, display=ready.display,
                endpoint=ready.endpoint, live_at=stamp(time.time())))
        hits_before = list(site.hits)
        launch.commit(account_places, "work", "g1")
        driver = Driver(watch.browser_socket(one.store, ready.endpoint))
        yield one, thread, result, driver, hits_before
    finally:
        if driver is not None:
            driver.close()
        session.kill()
        session.wait()
        thread.join(timeout=30)
        one._end()


def navigations(found):
    return [one for one in audit.read_history(found).lines if one.act == "navigate"]


def refused(found, path):
    return [one for one in navigations(found) if one.result == "refused" and path in one.url]


def test_the_watch_holds_every_page_a_driver_reaches(account_places, site, opened):
    one, thread, result, driver, hits_before = opened
    # The open's own page loads only after the commit, through the browser-level
    # attach of the blank page the browser started on.
    assert hits_before == []
    assert until(lambda: "/ok" in site.hits)
    first = until(lambda: [page for page in driver.pages()
                           if page["url"].endswith("/ok")])
    assert first, driver.pages()
    tab = driver.attach(first[0]["targetId"])

    # Each redirect step is paused and judged, and they count as one navigation.
    driver.send("Page.navigate", {"url": site.base + "/redirect"}, session=tab)
    assert until(lambda: "/two" in site.hits)
    steps = [(line.url.rpartition("/")[2], line.detail.get("redirect", False))
             for line in navigations(account_places)]
    assert steps[-3:] == [("redirect", False), ("hop", True), ("two", True)]
    driver.send("Page.navigate", {"url": site.base + "/redirect-deny"}, session=tab)
    assert until(lambda: refused(account_places, DENIED))
    assert "/redirect-deny" in site.hits

    # A tab the driver opens straight at a denied page, and one with interception of its
    # own.
    driver.send("Target.createTarget", {"url": site.base + DENIED + "?direct"})
    assert until(lambda: refused(account_places, "?direct"))
    own = driver.send("Target.createTarget", {"url": "about:blank"})["targetId"]
    own_session = driver.attach(own)
    driver.intercepting.add(own_session)
    driver.send("Fetch.enable", {"patterns": [{"urlPattern": "*"}]}, session=own_session)
    driver.send("Page.navigate", {"url": site.base + "/three"}, session=own_session)
    assert until(lambda: "/three" in site.hits)
    driver.send("Page.navigate", {"url": site.base + DENIED + "?own"}, session=own_session)
    assert until(lambda: refused(account_places, "?own"))
    assert any(url.endswith("?own") for url in driver.continued)

    # A popup the page opens, from an allowed page again: the refused redirect left the
    # tab on the browser's error page.
    driver.send("Page.navigate", {"url": site.base + "/back"}, session=tab)
    assert until(lambda: any(page["url"].endswith("/back") for page in driver.pages()))
    driver.send("Runtime.evaluate", {"expression": f"window.open('{DENIED}?popup')",
                                     "userGesture": True}, session=tab)
    assert until(lambda: refused(account_places, "?popup"))
    driver.send("Runtime.evaluate", {"expression": "window.open('/four')",
                                     "userGesture": True}, session=tab)
    assert until(lambda: "/four" in site.hits)

    # A new browser context.
    context = driver.send("Target.createBrowserContext")["browserContextId"]
    driver.send("Target.createTarget", {"url": site.base + DENIED + "?context",
                                        "browserContextId": context})
    assert until(lambda: refused(account_places, "?context"))
    driver.send("Target.createTarget", {"url": site.base + "/five",
                                        "browserContextId": context})
    assert until(lambda: "/five" in site.hits)

    # Frames of another site: they need not be the profile's sites, but the deny list
    # counts for them.
    driver.send("Page.navigate", {"url": site.base + "/frames"}, session=tab)
    assert until(lambda: "/embed" in site.hits)
    framed = until(lambda: refused(account_places, "?frame"))
    assert framed and framed[0].detail["frame"] is True

    # An address changed with no request sends its tab to a blank page.
    driver.send("Runtime.evaluate", {"expression": f"history.pushState({{}}, '', "
                                                   f"'{DENIED}?history')"}, session=tab)
    assert until(lambda: refused(account_places, "?history"))
    assert until(lambda: any(page["targetId"] == first[0]["targetId"]
                             and page["url"] == watch.BLANK for page in driver.pages()))

    assert not [hit for hit in site.hits if hit.startswith(DENIED)]
    assert one.watcher.problem() == "" and thread.is_alive()
    lines = navigations(account_places)
    assert {line.by for line in lines} == {"agent-a"}

    # A challenge holds the profile and closes the browser.
    browser = one.child.proc
    driver.send("Page.navigate", {"url": site.base + "/sorry/index"}, session=tab)
    thread.join(timeout=30)
    assert result == [0] and not proc.alive(browser)
    assert "/sorry/index" not in site.hits
    standing = holds.standing(account_places, "work")
    assert len(standing) == 1 and "is a challenge page" in standing[0].reason
    closed = [line for line in audit.read_history(account_places).lines
              if line.act == "close"][-1]
    assert closed.detail["why"].startswith("profile work is held: ")
    assert lock.read_open(account_places, "work") is None
