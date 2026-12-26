"""The launcher's `launch-names` in a browser, through a real shell: on Home at the desk
the tool boxes are handed each running launch's name by its session's claim, after the
name typed in the harness that sessions gives, and draw the names they drew without it; and
placed alone it takes no room, reads only the launcher's running route, reports only what
changed, and reads nothing while the page is hidden.

Each launch is a slot launch whose process is this test's own. The name typed in the
harness is in a transcript `moxi_sessions.testing` writes under the Claude Code home the
shell's environment names.
"""

from __future__ import annotations

import re
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from moxi import modules
from moxi_dev.testing import wait_for
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import store

pytest.importorskip("moxi_sessions.api", reason="sessions is not installed")
# ui is the launcher's optional module: its test kit is taken only where it is installed.
WAIT_S = pytest.importorskip("moxi_ui.testing", reason="ui is not installed").WAIT_S

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="a launch's process is read through the process table")]

RUNNING = "/m/launcher/api/running"
SCRIPT = "/m/launcher/launch-names.js"

# Places the component in a hidden host on the shell's document, through the client as Home
# places it, and keeps every report it sends in `window.__reports`.
_PLACE = """async () => {
  const client = await import("/m/ui/client.js");
  window.__reports = [];
  const host = document.createElement("div");
  host.hidden = true;
  document.body.append(host);
  host.addEventListener("moxi-home-facts", (event) => window.__reports.push(event.detail));
  const element = await client.place(host, "launcher", "launch-names", {});
  return element === null ? null : element.localName;
}"""


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory):
    return {"env": {"CLAUDE_CONFIG_DIR": str(tmp_path_factory.mktemp("claude-home"))}}


@pytest.fixture
def running(ui_shell):
    """`running(name=None, **seed_args)`: a launch running now, named `name` when given;
    returns its request id and its session's claim. Each is ended when the test ends."""
    ids: list[str] = []

    def start(name: str | None = None, **seed_args) -> tuple[str, str]:
        request_id = f"names-{uuid.uuid4().hex[:8]}"
        session_id = kit.seed(ui_shell, request_id, live=True, cwd="/work/kestrel",
                              values={"name": name} if name else None, **seed_args)
        ids.append(request_id)
        return request_id, f"claude/{session_id}"

    try:
        yield start
    finally:
        kit.end(ui_shell, *ids)
        kit.published(ui_shell, "running", lambda data: data["count"] == 0)


def _typed(shell, claim: str, name: str) -> None:
    """`name` typed in Claude Code for the session of `claim`."""
    testing = modules.load("sessions", interface=2).api.testing
    written = testing.ClaudeTranscript(Path(shell.env["CLAUDE_CONFIG_DIR"]) / "projects",
                                       session_id=claim.split("/")[1], cwd="/work/kestrel",
                                       project="-work-kestrel")
    written.user("Do the thing.", origin="human")
    written.title(name)
    written.assistant("Done.")
    written.write()


def _seen(page, *, visible: bool) -> None:
    """The document reads as shown or hidden, and says so as a browser does."""
    page.evaluate("""(visible) => {
      Object.defineProperty(document, "visibilityState",
                            {configurable: true, get: () => (visible ? "visible" : "hidden")});
      document.dispatchEvent(new Event("visibilitychange"));
    }""", visible)


def _count(shell, count: int) -> None:
    kit.published(shell, "running", lambda data: data["count"] == count)


def test_home_hands_each_launchs_name_on_after_a_typed_one_and_the_boxes_read_the_same(
        ui_shell, ui_contexts, running):
    _, draft = running("20261201-1614-hd-draft")
    _, lead = running("20261201-1615-kestrel-x", identity="fleet-lead")
    _, renamed = running("queue-lead")
    _typed(ui_shell, renamed, "release notes")
    running()
    # Two running launches of one session: the second resumed it from the first, which read
    # as ended and turns out to run.
    first, twins = running("first twin")
    kit.end(ui_shell, first)
    second, _ = running("second twin", session_id=twins.split("/")[1], resume_of=first)
    kit.revive(ui_shell, first)
    _count(ui_shell, 6)

    page = ui_contexts(ui_shell).pages[0]
    page.goto("/m/ui/")
    tools = page.locator("#moxi-panel > moxi-ui-page moxi-ui-home").locator("moxi-launcher-tools")
    lines = tools.locator("section.box[data-tool='claude'] ul.lines > li")
    expect(lines).to_have_count(6)

    def names() -> dict[str, str]:
        return tools.evaluate("""(el) => Object.fromEntries(Object.entries(el.facts ?? {})
          .filter(([, fact]) => fact.name !== undefined).map(([key, fact]) => [key, fact.name]))""")

    def handed(want: dict[str, str]) -> None:
        wait_for(lambda: names() == want, WAIT_S, interval=0.1,
                 what=lambda: f"{want}; last {names()}")

    named = {draft: "hd-draft", lead: "fleet-lead", renamed: "release notes"}
    handed(named)
    for name in (*named.values(), "first twin", "second twin"):
        expect(lines.filter(has_text=name)).to_have_count(1)
    # The one with no name keeps its folder and the time it started.
    expect(lines.filter(has_text=re.compile(r"kestrel (· )?\d{1,2}:\d{2}"))).to_have_count(1)
    expect(lines.filter(has_text="queue-lead")).to_have_count(0)

    # With one of the two launches of one session ended, the other's name is that session's.
    kit.end(ui_shell, second)
    _count(ui_shell, 5)
    handed({**named, twins: "first twin"})
    expect(lines).to_have_count(5)


@pytest.mark.parametrize("typed_name", [None, "typed planner"], ids=["launch-name", "typed-name"])
def test_home_hands_on_the_title_then_restores_the_name_when_cleared(
        ui_shell, ui_contexts, running, typed_name):
    request_id, claim = running("planner")
    if typed_name is not None:
        _typed(ui_shell, claim, typed_name)
    title = "Review release notes"
    with kit.launch_log(ui_shell) as conn:
        store.set_title(conn, request_id, title)
    kit.published(ui_shell, "running", lambda data: any(
        row["title"] == title for row in data["sessions"]))

    page = ui_contexts(ui_shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.goto("/m/ui/")
    tools = page.locator("moxi-launcher-tools")
    line = tools.locator(f"li[data-request='{request_id}']")

    def named(name: str) -> None:
        expect(line.get_by_role("link", name=name, exact=True)).to_be_visible()
        page.wait_for_function(
            "([el, claim, name]) => el.facts?.[claim]?.name === name",
            arg=[tools.element_handle(), claim, name], timeout=WAIT_S * 1000)

    named(title)
    line.hover()
    line.get_by_role("button", name=f"Rename {title}").click()
    field = line.get_by_role("textbox")
    field.fill("")
    field.press("Enter")
    named(typed_name or "planner")


def test_a_running_sessions_title_also_names_its_open_question(ui_shell, ui_contexts, running):
    if "asks" not in modules.announced("turns").components:
        pytest.skip("turns' Home asks row is not installed")
    request_id, claim = running("planner")
    _typed(ui_shell, claim, "typed planner")
    with kit.launch_log(ui_shell) as conn:
        store.set_title(conn, request_id, "Review release notes")
    kit.published(ui_shell, "running", lambda data: any(
        row["title"] == "Review release notes" for row in data["sessions"]))

    # The shell serves the real turns row. Give it one endpoint with an open question.
    session_id = claim.split("/")[1]
    key = "claude-endpoint"
    page = ui_contexts(ui_shell, viewport={"width": 1440, "height": 900}).pages[0]

    def keep_other_topics(route) -> None:
        url = urlsplit(route.request.url)
        query = parse_qs(url.query)
        topics = query.get("topics", [""])[0].split(",")
        # The mocked turns reads own these values. Keep Home's other subscriptions live.
        kept = [topic for topic in topics if topic not in {"turns.sessions", "turns.interactions"}]
        if kept == topics:
            route.continue_()
        elif kept:
            query["topics"] = [",".join(kept)]
            route.continue_(url=url._replace(query=urlencode(query, doseq=True)).geturl())
        else:
            route.fulfill(content_type="text/event-stream", body="")

    page.route("**/m/ui/api/push?*", keep_other_topics)
    page.route("**/m/turns/api/sessions", lambda route: route.fulfill(json={
        "listed": True, "now": time.time(),
        "sessions": [{"key": key, "session_id": session_id, "harness": "claude",
                      "cwd": "/work/kestrel", "started": None, "typed_name": None}],
    }))
    page.route("**/m/turns/api/interactions", lambda route: route.fulfill(json={
        "interactions": [{"interaction": "review", "session_key": key, "session_id": session_id,
                          "title": "Review the draft?", "opened_at": time.time() - 5}],
    }))
    page.goto("/m/ui/")
    tools = page.locator("moxi-launcher-tools")
    expect(tools.get_by_role("link", name="Review release notes")).to_be_visible()
    home = page.locator("moxi-ui-home-count")
    home.get_by_role("button", name="1 needs you").click()
    question = home.get_by_test_id("needs").locator(".item")
    expect(question.get_by_text("Review release notes", exact=True)).to_be_visible()
    expect(question.get_by_text("Review the draft?", exact=False)).to_be_visible()


@pytest.mark.parametrize("first", ["row", "facts"])
def test_the_tool_box_keeps_its_launch_name_when_a_resume_reaches_one_reader_first(
        ui_shell, ui_contexts, first):
    context = ui_contexts(ui_shell)
    kit.split_running(context, "tools")
    page = context.pages[0]
    page.goto("/m/ui/")
    tools = page.locator("moxi-launcher-tools")
    kit.expect_handed_name(tools, "planner")
    expect(tools.locator("li[data-request='planner']").get_by_role(
        "link", name="planner", exact=True)).to_be_visible()

    _seen(page, visible=False)
    page.evaluate("first => window.runningSnapshots[first] = 'reviewer'", first)
    _seen(page, visible=True)
    row, fact = ("reviewer", "planner") if first == "row" else ("planner", "reviewer")
    kit.expect_handed_name(tools, fact)
    expect(tools.locator(f"li[data-request='{row}']").get_by_role(
        "link", name=row, exact=True)).to_be_visible()


def test_placed_alone_it_reads_one_route_reports_changes_only_and_rests_while_hidden(
        ui_shell, ui_contexts, running):
    first, claim = running("planner")
    _count(ui_shell, 1)
    page = ui_contexts(ui_shell).pages[0]
    # A page of the shell without Home, whose own pieces read the launcher too.
    page.goto("/m/ui/modules")
    asked: list[str] = []
    page.on("request", lambda request: asked.append(urlsplit(request.url).path))

    def reports() -> list:
        return page.evaluate("() => window.__reports")

    def reported(want: list) -> None:
        wait_for(lambda: reports() == want, WAIT_S, interval=0.1,
                 what=lambda: f"{want}; last {reports()}")

    assert page.evaluate(_PLACE) == "moxi-launcher-launch-names"
    assert page.locator("moxi-launcher-launch-names").evaluate(
        "(el) => getComputedStyle(el).display") == "none"
    alone = {"facts": [{"key": claim, "name": "planner"}]}
    reported([alone])
    assert {path for path in asked if path.startswith("/m/") and not path.startswith("/m/ui/")} == {
        SCRIPT, RUNNING}, asked

    # Hidden, it takes nothing the topic brings; shown again, it reads once and says it.
    _seen(page, visible=False)
    _, other = running("reviewer")
    _count(ui_shell, 2)
    before = asked.count(RUNNING)
    assert reports() == [alone]
    with page.expect_response(lambda answer: urlsplit(answer.url).path == RUNNING):
        _seen(page, visible=True)
    both = {"facts": [{"key": other, "name": "reviewer"}, {"key": claim, "name": "planner"}]}
    reported([alone, both])
    assert asked.count(RUNNING) == before + 1

    # A read that says the same reports nothing; one that fails takes the names back, and
    # the next good one gives them again.
    def read_again() -> None:
        _seen(page, visible=False)
        with page.expect_response(lambda answer: urlsplit(answer.url).path == RUNNING):
            _seen(page, visible=True)

    read_again()
    page.route(f"**{RUNNING}", lambda route: route.fulfill(status=500, body="{}"))
    read_again()
    reported([alone, both, None])
    page.unroute(f"**{RUNNING}")
    read_again()
    reported([alone, both, None, both])


@pytest.mark.parametrize("case", ["busy", "queued"])
def test_hiding_during_a_read_stops_the_retry_or_queued_read_until_shown(
        ui_shell, ui_contexts, running, case):
    _, claim = running("planner")
    snapshot = kit.published(ui_shell, "running", lambda data: data["count"] == 1)
    page = ui_contexts(ui_shell).pages[0]
    page.goto("/m/ui/modules")
    page.clock.install()
    page.evaluate("""(path) => {
      const real = window.fetch;
      window.__reads = [];
      window.fetch = (target, init) => new URL(target, location.href).pathname === path
        ? new Promise((resolve) => window.__reads.push(resolve))
        : real(target, init);
      window.__answer = ([status, data]) => window.__reads.at(-1)({
        status, headers: new Headers({"Content-Type": "application/json"}),
        text: async () => JSON.stringify(data),
      });
    }""", RUNNING)
    assert page.evaluate(_PLACE) == "moxi-launcher-launch-names"
    page.wait_for_function("() => window.__reads.length === 1")
    if case == "queued":
        page.clock.fast_forward("00:30")
        assert page.evaluate("() => window.__reads.length") == 1

    _seen(page, visible=False)
    page.evaluate("answer => window.__answer(answer)",
                  [503, {}] if case == "busy" else [200, snapshot])
    page.clock.run_for(1_000)
    assert page.evaluate("() => window.__reads.length") == 1

    _seen(page, visible=True)
    page.wait_for_function("() => window.__reads.length === 2")
    page.evaluate("answer => window.__answer(answer)", [200, snapshot])
    page.wait_for_function(
        "claim => window.__reports.at(-1)?.facts[0]?.key === claim", arg=claim,
    )
