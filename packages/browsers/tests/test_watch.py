"""The watch of an agent's pages, driven message by message with a stand-in DevTools
connection: what it turns on in each page, and what it makes of each document."""

from __future__ import annotations

import json
import queue
import time
from types import SimpleNamespace

import pytest

from moxi_browsers import audit, holds, launch, watch

WHO = audit.Who(by="agent-a", session="s1", harness="claude")
HOME = "https://example.com/"


class FakeConn:
    """A DevTools connection that keeps what is sent and gives what the test queues. With
    `answer`, it answers each command at once, and a browser-level `setAutoAttach` with
    one page."""

    def __init__(self, *, answer=False, page=True):
        self.sent = []
        self.inbox = queue.Queue()
        self.closed = False
        self.answer = answer
        self.page = page

    def send(self, text):
        message = json.loads(text)
        self.sent.append(message)
        if self.answer:
            self.inbox.put(json.dumps({"id": message["id"], "result": {}}))
            if (message["method"] == "Target.setAutoAttach" and "sessionId" not in message
                    and self.page):
                self.inbox.put(json.dumps(attached_message("S1", "T1")))

    def recv(self, timeout=None):
        try:
            found = self.inbox.get(timeout=timeout)
        except queue.Empty:
            raise TimeoutError from None
        if isinstance(found, BaseException):
            raise found
        return found

    def close(self):
        self.closed = True

    def methods(self, session=None):
        return [one["method"] for one in self.sent
                if session is None or one.get("sessionId") == session]

    def last(self, method):
        return [one for one in self.sent if one["method"] == method][-1]

    def for_request(self, request_id):
        return [one["method"] for one in self.sent
                if one["params"].get("requestId") == request_id]


def attached_message(session, target, kind="page", parent=None):
    message = {"method": "Target.attachedToTarget", "params": {
        "sessionId": session, "waitingForDebugger": True,
        "targetInfo": {"targetId": target, "type": kind, "url": ""}}}
    if parent:
        message["sessionId"] = parent
    return message


@pytest.fixture
def config(account_places, make_store):
    """Writes browsers' config with profile `work` (sites example.com) and the extra
    lines given; returns the writer."""
    store = make_store(account_places.home / "stores" / "work")

    def write(extra="", profile=""):
        account_places.config_file.parent.mkdir(parents=True, exist_ok=True)
        account_places.config_file.write_text(
            f"{extra}\n[profiles.work]\nengine = \"chrome\"\ndir = {json.dumps(str(store))}\n"
            f"sites = [\"example.com\"]\n{profile}\n", encoding="utf-8")
    write("[pace]\nmin_gap_s = 0\n")
    return write


@pytest.fixture
def watched(account_places, config, monkeypatch):
    """A watch of profile `work` over a `FakeConn`, with its first page `S1` (target
    `T1`) attached and every command answered; its clock is `watched.now`."""
    marks = []
    monkeypatch.setattr(launch, "mark_open", lambda places, name: marks.append(name))
    conn = FakeConn()
    now = [100.0]
    found = watch.Watch(account_places, name="work", generation="g1", who=WHO, conn=conn,
                        clock=lambda: now[0])
    attach(found, "S1", "T1")
    found.now = now
    found.marks = marks
    return found


def settle(found, error=None):
    """Answer every command still waiting for its answer: {} or `error`."""
    for number in list(found._replies):
        found.handle({"id": number, **({"error": {"message": error}} if error else
                                       {"result": {}})})


def attach(found, session, target, kind="page", parent=None, error=None):
    found.handle(attached_message(session, target, kind, parent))
    settle(found, error)


def paused(found, url, *, frame="T1", request="R1", redirected=None, answer=True):
    """A document request paused at the browser's level, which names no session; with
    `answer`, a question about a frame the watch hasn't met is answered: no target."""
    params = {"requestId": request, "frameId": frame, "resourceType": "Document",
              "request": {"url": url, "method": "GET"}}
    if redirected:
        params["redirectedRequestId"] = redirected
    found.handle({"method": "Fetch.requestPaused", "params": params})
    if answer:
        settle(found, "No target with given id found")


def navigations(found):
    return [(one.result, one.url, one.detail) for one in
            audit.read_history(found.places).lines if one.act == "navigate"]


# -- what the watch turns on --------------------------------------------------------------

def test_it_intercepts_documents_and_asks_for_every_target_at_the_browsers_level(
        account_places, config):
    conn = FakeConn()
    found = watch.Watch(account_places, name="work", generation="g1", who=WHO, conn=conn)
    found.start()
    found.close()
    first, second = conn.sent[:2]
    assert first["method"] == "Fetch.enable" and "sessionId" not in first
    assert first["params"]["patterns"] == [
        {"urlPattern": "*", "resourceType": "Document", "requestStage": "Request"}]
    assert second["method"] == "Target.setAutoAttach" and "sessionId" not in second
    assert second["params"]["waitForDebuggerOnStart"] and second["params"]["flatten"]
    assert {"type": "tab", "exclude": True} in second["params"]["filter"]
    found.handle(attached_message("S1", "T1"))
    assert conn.methods("S1") == ["Page.enable", "Target.setAutoAttach",
                                  "Runtime.runIfWaitingForDebugger"]
    assert conn.last("Target.setAutoAttach")["params"]["waitForDebuggerOnStart"]
    assert not found.wait_attached(0.01) and found.first_page == "S1"
    settle(found)
    assert found.wait_attached(0.01) and found.kinds["T1"] == "page"


def test_a_frame_of_another_site_is_followed_and_a_worker_only_let_run(watched):
    attach(watched, "S2", "F1", kind="iframe", parent="S1")
    assert watched.conn.methods("S2") == ["Page.enable", "Target.setAutoAttach",
                                          "Runtime.runIfWaitingForDebugger"]
    attach(watched, "S3", "W1", kind="service_worker")
    assert watched.conn.methods("S3") == ["Runtime.runIfWaitingForDebugger"]
    assert watched.kinds["F1"] == "iframe" and watched.kinds["W1"] == "service_worker"
    assert watched.first_page == "S1" and watched.problem() == ""


@pytest.mark.parametrize("which, why", [
    (0, "the browser refused interception of its pages (no)"),
    (1, "the browser refused the watch (no)"),
])
def test_a_browser_that_refuses_interception_or_the_watch_fails_it(account_places, config,
                                                                   which, why):
    conn = FakeConn()
    found = watch.Watch(account_places, name="work", generation="g1", who=WHO, conn=conn)
    found.start()
    try:
        found.handle(attached_message("S1", "T1"))
        found.handle({"id": conn.sent[which]["id"], "error": {"message": "no"}})
        assert found.problem() == why
        assert not found.wait_attached(0.01)
    finally:
        found.close()


def test_a_frame_the_watch_hasnt_met_is_asked_about_before_it_is_judged(watched):
    paused(watched, "https://other.test/", frame="T9", answer=False)
    paused(watched, "https://other.test/2", frame="T9", request="R2", answer=False)
    asked = [one for one in watched.conn.sent if one["method"] == "Target.getTargetInfo"]
    assert len(asked) == 1 and asked[0]["params"] == {"targetId": "T9"}
    assert "sessionId" not in asked[0] and watched.conn.for_request("R1") == []
    watched.handle({"id": asked[0]["id"], "result": {"targetInfo": {
        "targetId": "T9", "type": "page"}}})
    assert watched.conn.for_request("R1") == ["Fetch.failRequest"]
    assert watched.conn.for_request("R2") == ["Fetch.failRequest"]
    assert all("frame" not in one[2] for one in navigations(watched))
    paused(watched, "https://other.test/", frame="F9", request="R3")
    assert watched.kinds["F9"] == "frame"
    assert watched.conn.for_request("R3") == ["Fetch.continueRequest"]


# -- what it judges ---------------------------------------------------------------------

def test_an_allowed_top_page_goes_on_with_one_line(watched):
    paused(watched, HOME + "a")
    assert watched.conn.for_request("R1") == ["Fetch.continueRequest"]
    assert navigations(watched) == [("done", HOME + "a", {"generation": "g1"})]
    assert watched.navigations == 1 and watched.marks == ["work"]
    line = audit.read_history(watched.places).lines[-1]
    assert (line.by, line.session, line.harness) == ("agent-a", "s1", "claude")


def test_a_denied_page_fails_its_request_and_the_browser_stays(watched, config):
    config("[pace]\nmin_gap_s = 0\n[deny]\nurls = [\"/private\"]\n")
    paused(watched, HOME + "settings/security")
    paused(watched, HOME + "private/x", request="R2")
    paused(watched, "https://mail.google.com/", frame="sub", request="R3")
    for request in ("R1", "R2", "R3"):
        assert watched.conn.for_request(request) == ["Fetch.failRequest"]
    assert watched.conn.last("Fetch.failRequest")["params"]["errorReason"] == \
        watch.BLOCKED
    found = navigations(watched)
    assert [one[0] for one in found] == ["refused"] * 3
    assert "a page agents never open" in found[0][2]["why"]
    assert found[2][2]["frame"] is True
    assert watched.problem() == "" and watched.navigations == 0
    assert not holds.standing(watched.places, "work")


def test_the_sites_count_for_the_top_page_only(watched):
    paused(watched, "https://other.test/")
    paused(watched, "https://cdn.other.test/embed", frame="sub", request="R2")
    attach(watched, "S2", "F1", kind="iframe", parent="S1")
    paused(watched, "https://video.other.test/", frame="F1", request="R3")
    assert watched.conn.for_request("R1") == ["Fetch.failRequest"]
    assert watched.conn.for_request("R2") == ["Fetch.continueRequest"]
    assert watched.conn.for_request("R3") == ["Fetch.continueRequest"]
    assert "none of profile work's sites" in navigations(watched)[0][2]["why"]
    assert len(navigations(watched)) == 1


@pytest.mark.parametrize("url, frame", [
    ("https://example.com/sorry/index", "T1"),
    ("https://www.google.com/recaptcha/api2/anchor", "sub"),
    ("https://example.com/verify", "T1"),
])
def test_a_challenge_holds_the_profile_and_closes_the_browser(watched, config, url, frame):
    config("[pace]\nmin_gap_s = 0\n[challenge]\nurls = [\"example.com/verify\"]\n")
    paused(watched, url, frame=frame)
    assert watched.conn.for_request("R1") == ["Fetch.failRequest"]
    standing = holds.standing(watched.places, "work")
    assert len(standing) == 1 and "is a challenge page" in standing[0].reason
    assert watched.problem().startswith("profile work is held: ")
    paused(watched, "https://hcaptcha.com/x", frame="sub", request="R2")
    assert len(holds.standing(watched.places, "work")) == 1
    hold_line = [one for one in audit.read_history(watched.places).lines
                 if one.act == "hold"][-1]
    assert hold_line.by == "agent-a" and hold_line.url == url


def test_a_config_that_cant_be_read_allows_nothing(watched):
    watched.places.config_file.write_text("[profiles.work\n", encoding="utf-8")
    paused(watched, HOME)
    assert watched.conn.for_request("R1") == ["Fetch.failRequest"]
    assert "the config can't be read" in navigations(watched)[0][2]["why"]


def test_a_retired_profile_allows_nothing(watched, config):
    config("[pace]\nmin_gap_s = 0\n", profile="retired = true")
    paused(watched, HOME)
    assert watched.conn.for_request("R1") == ["Fetch.failRequest"]
    assert "no longer registered" in navigations(watched)[0][2]["why"]


# -- redirects and the count ----------------------------------------------------------------

def test_each_redirect_step_is_judged_and_they_count_as_one_navigation(watched):
    paused(watched, HOME + "start")
    paused(watched, HOME + "next", request="R2", redirected="R1")
    paused(watched, "https://other.test/", request="R3", redirected="R2")
    assert watched.conn.for_request("R2") == ["Fetch.continueRequest"]
    assert watched.conn.for_request("R3") == ["Fetch.failRequest"]
    assert watched.navigations == 1
    found = navigations(watched)
    assert [one[0] for one in found] == ["done", "done", "refused"]
    assert found[1][2]["redirect"] is True


def test_a_redirect_to_a_challenge_holds(watched):
    paused(watched, HOME + "start")
    paused(watched, "https://example.com/checkpoint/1", request="R2", redirected="R1")
    assert watched.conn.for_request("R2") == ["Fetch.failRequest"]
    assert "is held" in watched.problem()


def test_navigations_past_the_profiles_most_are_refused(watched, config):
    config("[pace]\nmin_gap_s = 0\nnavigations_max = 2\n")
    for number in range(3):
        paused(watched, HOME + str(number), request=f"R{number}")
    assert watched.conn.for_request("R1") == ["Fetch.continueRequest"]
    assert watched.conn.for_request("R2") == ["Fetch.failRequest"]
    assert "has had its 2 navigations in this open" in navigations(watched)[-1][2]["why"]
    paused(watched, "https://cdn.example.com/f", frame="sub", request="R9")
    assert watched.conn.for_request("R9") == ["Fetch.continueRequest"]


# -- pace -------------------------------------------------------------------------------------

def test_a_navigation_inside_the_gap_waits_on_the_shared_clock(watched, config, monkeypatch):
    config("[pace]\nmin_gap_s = 10\n")
    asked = []
    monkeypatch.setattr(launch, "pace_left",
                        lambda places, name, gap: asked.append(gap) or 4.0)
    paused(watched, HOME + "a")
    assert asked == [10] and watched.conn.for_request("R1") == []
    watched.now[0] += 3.9
    watched.pump()
    assert watched.conn.for_request("R1") == [] and watched.marks == []
    watched.now[0] += 0.1
    watched.pump()
    assert watched.conn.for_request("R1") == ["Fetch.continueRequest"]
    assert watched.marks == ["work"] and navigations(watched)[-1][2]["waited_s"] == 4
    paused(watched, HOME + "b", request="R2")
    assert watched.conn.for_request("R2") == []
    watched.now[0] += 10.0
    watched.pump()
    assert watched.conn.for_request("R2") == ["Fetch.continueRequest"]


def test_two_waiting_navigations_keep_the_gap_between_them(watched, config, monkeypatch):
    config("[pace]\nmin_gap_s = 10\n")
    monkeypatch.setattr(launch, "pace_left", lambda places, name, gap: 0.0)
    paused(watched, HOME + "a")
    paused(watched, HOME + "b", request="R2")
    assert watched.conn.for_request("R1") == ["Fetch.continueRequest"]
    assert watched.conn.for_request("R2") == []
    watched.now[0] += 10.0
    watched.pump()
    assert watched.conn.for_request("R2") == ["Fetch.continueRequest"]


def test_a_wait_longer_than_the_most_is_refused(watched, config, monkeypatch):
    config("[pace]\nmin_gap_s = 600\n")
    monkeypatch.setattr(launch, "pace_left", lambda places, name, gap: 300.0)
    paused(watched, HOME + "a")
    assert watched.conn.for_request("R1") == ["Fetch.failRequest"]
    assert "navigates again in 300 seconds" in navigations(watched)[-1][2]["why"]
    assert watched.navigations == 0


def test_the_opens_own_first_page_waits_for_no_gap(watched, config, monkeypatch):
    config("[pace]\nmin_gap_s = 10\n")
    monkeypatch.setattr(launch, "pace_left", lambda places, name, gap: 10.0)
    watched.go(HOME + "start")
    assert watched.conn.last("Page.navigate") == {
        "id": watched.conn.last("Page.navigate")["id"], "method": "Page.navigate",
        "params": {"url": HOME + "start"}, "sessionId": "S1"}
    paused(watched, HOME + "start")
    assert watched.conn.for_request("R1") == ["Fetch.continueRequest"]
    paused(watched, HOME + "next", request="R2")
    assert watched.conn.for_request("R2") == []


def test_a_go_with_no_page_fails_the_watch(account_places, config):
    found = watch.Watch(account_places, name="work", generation="g1", who=WHO,
                        conn=FakeConn())
    found.go(HOME)
    assert found.problem() == "the browser has no page to load the address in"


# -- address changes with no request -----------------------------------------------------

def test_a_history_change_to_a_denied_page_sends_its_tab_to_a_blank_page(watched):
    watched.handle({"method": "Page.navigatedWithinDocument", "sessionId": "S1",
                    "params": {"frameId": "T1", "url": HOME + "settings/security"}})
    assert watched.conn.last("Page.navigate")["params"] == {"url": watch.BLANK}
    assert watched.conn.last("Page.navigate")["sessionId"] == "S1"
    found = navigations(watched)[-1]
    assert found[0] == "refused" and "sent to a blank page" in found[2]["why"]
    count = len(watched.conn.sent)
    watched.handle({"method": "Page.navigatedWithinDocument", "sessionId": "S1",
                    "params": {"frameId": "T1", "url": HOME + "fine"}})
    watched.handle({"method": "Page.frameNavigated", "sessionId": "S1", "params": {
        "frame": {"id": "T1", "url": "chrome-error://chromewebdata/"}}})
    assert len(watched.conn.sent) == count


def test_a_page_from_the_back_forward_cache_is_judged(watched):
    watched.handle({"method": "Page.frameNavigated", "sessionId": "S1", "params": {
        "type": "BackForwardCacheRestore",
        "frame": {"id": "T1", "url": "https://other.test/"}}})
    assert watched.conn.last("Page.navigate")["params"] == {"url": watch.BLANK}
    watched.handle({"method": "Page.frameNavigated", "sessionId": "S1", "params": {
        "frame": {"id": "sub", "parentId": "T1", "url": "https://other.test/embed"}}})
    assert len([one for one in watched.conn.sent if one["method"] == "Page.navigate"]) == 1


def test_a_challenge_shown_with_no_request_holds(watched):
    watched.handle({"method": "Page.frameNavigated", "sessionId": "S1", "params": {
        "frame": {"id": "T1", "url": "https://example.com/challenge"}}})
    assert "is held" in watched.problem()


# -- the loop, attach and the seams ----------------------------------------------------------

def test_a_lost_connection_fails_the_watch(account_places, config):
    conn = FakeConn()
    found = watch.Watch(account_places, name="work", generation="g1", who=WHO, conn=conn)
    found.start()
    conn.inbox.put(ConnectionError("gone"))
    found._thread.join(timeout=5)
    assert found.problem() == "the watch of its pages was lost (ConnectionError)"
    found.close()
    assert conn.closed


def test_a_judge_that_breaks_fails_the_watch(account_places, config, monkeypatch):
    conn = FakeConn(answer=True)
    found = watch.Watch(account_places, name="work", generation="g1", who=WHO, conn=conn)
    found.start()
    try:
        assert found.wait_attached(5)
        monkeypatch.setattr(found, "judge", lambda url, top: 1 / 0)
        conn.inbox.put(json.dumps({"method": "Fetch.requestPaused", "params": {
            "requestId": "R1", "frameId": "T1", "request": {"url": HOME}}}))
        found._thread.join(timeout=5)
        assert found.problem().startswith("the watch of its pages failed (")
    finally:
        found.close()


def test_the_loop_runs_a_waiting_navigation_when_it_is_due(account_places, config,
                                                           monkeypatch):
    config("[pace]\nmin_gap_s = 1\n")
    monkeypatch.setattr(launch, "pace_left", lambda places, name, gap: 0.3)
    monkeypatch.setattr(launch, "mark_open", lambda places, name: None)
    conn = FakeConn(answer=True)
    found = watch.Watch(account_places, name="work", generation="g1", who=WHO, conn=conn)
    found.start()
    try:
        assert found.wait_attached(5)
        conn.inbox.put(json.dumps({"method": "Fetch.requestPaused", "params": {
            "requestId": "R1", "frameId": "T1", "request": {"url": HOME}}}))
        deadline = time.monotonic() + 5
        while "Fetch.continueRequest" not in conn.for_request("R1"):
            assert time.monotonic() < deadline
            time.sleep(0.02)
    finally:
        found.close()


def test_attach_returns_once_a_page_is_under_the_watch(account_places, config, tmp_path):
    store = tmp_path / "store"
    store.mkdir()
    (store / launch.DEVTOOLS_FILE).write_text("4321\n/devtools/browser/abc\n",
                                              encoding="utf-8")
    assert watch.browser_socket(store, "http://127.0.0.1:4321") == \
        "ws://127.0.0.1:4321/devtools/browser/abc"
    asked = []
    conn = FakeConn(answer=True)
    found = watch.attach(account_places, name="work", generation="g1", who=WHO, store=store,
                         endpoint="http://127.0.0.1:4321",
                         connect=lambda url: asked.append(url) or conn, timeout_s=5)
    record = SimpleNamespace(generation="g1")
    try:
        assert asked == ["ws://127.0.0.1:4321/devtools/browser/abc"]
        assert found.first_page == "S1"
        assert watch.check(account_places, record) == ""
        assert watch.check(account_places, None) == ""
        found.fail("the watch of its pages was lost (ConnectionClosed)")
        assert watch.check(account_places, record) == found.problem()
    finally:
        found.close()
    assert watch.check(account_places, record) == "" and conn.closed


def test_attach_fails_when_no_page_comes_or_the_socket_doesnt_answer(account_places,
                                                                     config, tmp_path):
    store = tmp_path / "store"
    store.mkdir()
    with pytest.raises(watch.WatchFailed, match="can't be read"):
        watch.browser_socket(store, "http://127.0.0.1:1")
    (store / launch.DEVTOOLS_FILE).write_text("4321\n", encoding="utf-8")
    with pytest.raises(watch.WatchFailed, match="names no browser socket"):
        watch.browser_socket(store, "http://127.0.0.1:1")
    (store / launch.DEVTOOLS_FILE).write_text("4321\n/devtools/browser/abc\n",
                                              encoding="utf-8")
    conn = FakeConn(answer=True, page=False)
    with pytest.raises(watch.WatchFailed, match="no page came under the watch within 0.3"):
        watch.attach(account_places, name="work", generation="g1", who=WHO, store=store,
                     endpoint="http://127.0.0.1:4321", connect=lambda url: conn,
                     timeout_s=0.3)
    assert conn.closed

    def refuse(url):
        raise OSError("refused")
    with pytest.raises(watch.WatchFailed, match="doesn't answer"):
        watch.attach(account_places, name="work", generation="g1", who=WHO, store=store,
                     endpoint="http://127.0.0.1:4321", connect=refuse, timeout_s=0.3)


def test_ready_needs_the_websockets_package(account_places, monkeypatch):
    assert watch.ready(account_places, None) == ""
    real = watch.importlib.util.find_spec
    monkeypatch.setattr(watch.importlib.util, "find_spec",
                        lambda name: None if name == "websockets" else real(name))
    assert "needs the websockets package" in watch.ready(account_places, None)
