"""The launcher's `project-facts` on the Projects page, in a browser, through a real shell
that starts the launcher's and projects' real page servers, on three installs:

- **the full install**: core, ui, projects and the launcher. Placed alone, the component
  reports, for the projects it is given, each one's running launches and claims, and for
  the opened one its agents that run, its `Launch` and `Sessions` rows and its `Stays`
  line; it keeps the component contract. On the page, a project's line two counts what
  runs there, the opened project shows who runs where, its presets, its last launch and
  how it names sessions, Remove's step says the sessions keep running, a launch started
  or ended reaches the page on the launcher's `running` topic, and a route that fails
  drops only what it feeds. Without turns it asks nothing of turns, and no running line
  says `working`.
- **the turns install**: the full install and turns, whose own `project-facts` says which
  sessions are in a turn. The page joins `working` onto a running line whose session
  turns says is in one; an idle one, one turns doesn't list, one whose id two lines carry,
  and every line while turns' read fails read as they do without turns. turns' route is
  answered in the browser and the shell's push stream is kept from bringing its real
  topic, so each test sets the live state it needs.
- **the small install**: core, ui and projects. The page places nothing of the launcher,
  draws no gap where its facts would be, and asks nothing of it or of turns.

Every other module of this environment is left out of the shell's list, and its page
servers can't import it (`kit.left_out`). Without sessions no launch has a latest
message, so nothing here has an `at` or a `last active` time: the page draws none, and
never one it made up.

Projects are written to projects' store at the place the shell's environment gives it.
Each running launch is one of this test's own process, in a project and under an agent's
name, ended when the test ends. None of the launcher's routes these read asks slots or a
supervisor, so each is the real one; one test makes a route fail with `page.route`.
"""

from __future__ import annotations

import json
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlsplit

import pytest
from moxi import modules
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import presets, store

projects_store = pytest.importorskip("moxi_projects.store", reason="projects is not installed")
WAIT_S = pytest.importorskip("moxi_ui.testing", reason="ui is not installed").WAIT_S
ZONE = pytest.importorskip("moxi_ui.testing.times", reason="ui is not installed").ZONE

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="the Projects page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

#: The shell's settings route.
SAVE = "/m/ui/api/settings/set"
#: The every-project wording of the `Launch` row's second line.
EVERY = "names sessions with the template for every project"


class Project(NamedTuple):
    """One seeded project: its key, root under the shell's home, kind, lead and the
    agents who also work there."""

    key: str
    root: str
    kind: str
    lead: str | None
    associated: tuple[str, ...]


PROJECTS = (
    Project("atlas-api", "code/atlas-api", "project", "builder-1", ("planner", "reviewer")),
    Project("harbor-infra", "code/harbor-infra", "project", "ops-watch", ()),
    Project("kestrel-web", "code/kestrel-web", "project", "builder-2", ("reviewer",)),
    Project("reviewer-home", "agents/reviewer", "agent", None, ()),
)
KEYS = [project.key for project in PROJECTS]

#: kestrel-web's two project presets, listed out of order; the `Launch` line names them in
#: the Project palette's order, by name, case folded.
PRESETS = """\
[project.kestrel-web]
project = "kestrel-web"
harness = "claude"
model = "sonnet"
effort = "medium"
target = "terminal"

[project.Kestrel-review]
project = "kestrel-web"
model = "opus"
"""
#: The `Launch` line's preset clause for kestrel-web.
KESTREL_PRESETS = "presets Kestrel-review, kestrel-web"
#: kestrel-web's own name template, and the name it gives.
TEMPLATES = '{kestrel-web = "<project>-own"}'
OWN_NAME = "kestrel-web-own"


def root(shell: Any, key: str) -> str:
    """The project `key`'s root, absolute."""
    found = next(project for project in PROJECTS if project.key == key)
    return str(Path(shell.env["HOME"]) / found.root)


def given(shell: Any) -> list[dict[str, Any]]:
    """The `projects` attribute the page gives each facts component."""
    return [{"key": project.key, "root": root(shell, project.key), "lead": project.lead,
             "associated": list(project.associated)} for project in PROJECTS]


def add_projects(shell: Any) -> None:
    """The four projects in the shell's store, each folder made."""
    for project in PROJECTS:
        Path(root(shell, project.key)).mkdir(parents=True, exist_ok=True)

    def fill(conn: Any) -> None:
        for project in PROJECTS:
            projects_store.insert(conn, key=project.key, root=root(shell, project.key),
                                  kind=project.kind, lead=project.lead)
            for name in project.associated:
                projects_store.add_agent(conn, project.key, name)

    projects_store.write(fill, where=projects_store.path(shell.env))


#: Added to the `sitecustomize.py` `kit.left_out` writes: the left-out modules'
#: distributions are not found either, so no process loads their links with projects.
_UNFOUND = '''
from importlib.metadata import Distribution

UNFOUND = frozenset({names!r})
_discover = Distribution.discover


def _found(cls, **kwargs):
    return (dist for dist in _discover(**kwargs)
            if (dist.name or "").lower().replace("_", "-") not in UNFOUND)


Distribution.discover = classmethod(_found)
'''


def install(base: Path, *holds: str) -> dict[str, Any]:
    """The shell options of an install holding core, ui and `holds`: every other module
    left out of the shell's list, and neither importable nor found as a distribution in
    any process it starts."""
    gone = [found.name for found in modules.scan() if found.name not in ("ui", *holds)]
    site = kit.left_out(base, *gone)
    with open(site / "sitecustomize.py", "a", encoding="utf-8") as fh:
        fh.write(_UNFOUND.format(names={f"moxi-{name}" for name in gone}))
    return {"site": [str(site)], "leave_out": gone}


def record_terminal(shell: Any) -> None:
    """The core's record of a terminal whose environment is the shell's, where its page
    servers read it, so projects' page doesn't refuse a remove for want of one."""
    from moxi import paths, terminal

    terminal.write(dict(shell.env), path=paths.terminal_record(shell.env))


def last(shell: Any, key: str, times: Any, page: Any) -> str:
    """The `Launch` line's clause for the newest launch in the project `key`."""
    with kit.launch_log(shell) as conn:
        newest = next(row for row in store.log(conn, before=kit.AHEAD) if row.project_key == key)
    return f"last launched {kit.near_text(newest.created_at, times, page, say_today=True)}"


def made(shell: Any) -> dict[str, Any]:
    """`kit.seed`'s keys for a launch the shell's own user made from a form that recorded
    where its values came from: one the launcher's `/api/last` counts."""
    return {"by": kit.actor(shell), "values": {"sources": {}}}


@pytest.fixture(scope="module")
def full_shell(ui_shells, tmp_path_factory):
    """The full install: the four projects, kestrel-web's presets and name template, and a
    launch there that has ended."""
    shell = ui_shells(**install(tmp_path_factory.mktemp("full-install"), "projects", "launcher"))
    add_projects(shell)
    file = presets.path(env=shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(PRESETS)
    status, answer = kit.session(shell).post(SAVE, {"module": "launcher", "key": "name.templates",
                                                    "value": TEMPLATES})
    assert status == 200, (status, answer)
    kit.wait_for_day(ZONE)
    kit.seed(shell, "kestrel-earlier", target="terminal", cwd=root(shell, "kestrel-web"),
             project_key="kestrel-web", identity="builder-2", **made(shell))
    record_terminal(shell)
    return shell


@pytest.fixture(scope="module")
def turns_shell(ui_shells, tmp_path_factory):
    """The full install with turns: the four projects, and nothing else seeded."""
    if "turns" not in {found.name for found in modules.scan()}:
        pytest.skip("moxi-turns is not installed")
    shell = ui_shells(**install(tmp_path_factory.mktemp("turns-install"), "projects", "launcher", "turns"))
    add_projects(shell)
    return shell


@pytest.fixture(scope="module")
def small_shell(ui_shells, tmp_path_factory):
    """The small install: the four projects, and no launcher."""
    shell = ui_shells(**install(tmp_path_factory.mktemp("small-install"), "projects"))
    add_projects(shell)
    return shell


class Launches:
    """The running launches one test seeds in the full install, ended when it ends."""

    def __init__(self, shell: Any):
        self.shell = shell
        self.ids: list[str] = []

    def start(self, key: str, identity: str, *, target: str, slot: str = "3",
              session_id: str | None = None, resume_of: str | None = None) -> str:
        """A launch running now in the project `key` under the name `identity`, on
        `session_id` when given, resuming the launch `resume_of` when given; returns its
        claim."""
        request_id = f"{identity}-{uuid.uuid4().hex[:8]}"
        sid = kit.seed(self.shell, request_id, live=True, target=target, slot=slot,
                       cwd=root(self.shell, key), project_key=key, identity=identity,
                       session_id=session_id, resume_of=resume_of, **made(self.shell))
        self.ids.append(request_id)
        return f"claude/{sid}"

    def end(self) -> None:
        kit.end(self.shell, *self.ids)
        self.ids.clear()
        kit.published(self.shell, "running", lambda data: data["count"] == 0)


@pytest.fixture
def launches(full_shell):
    kit.wait_for_day(ZONE)
    seeded = Launches(full_shell)
    try:
        yield seeded
    finally:
        seeded.end()


@pytest.fixture
def busy(launches):
    """Three launches running: in atlas-api builder-1 in slot 4, then planner headless;
    in harbor-infra ops-watch in the terminal. Returns their claims by name."""
    claims = {"builder-1": launches.start("atlas-api", "builder-1", target="slot", slot="4"),
              "planner": launches.start("atlas-api", "planner", target="headless"),
              "ops-watch": launches.start("harbor-infra", "ops-watch", target="terminal")}
    kit.published(launches.shell, "running", lambda data: data["count"] == 3)
    return claims


# --- the page ------------------------------------------------------------------------------

def panel_of(page):
    return page.locator("#moxi-panel > moxi-projects-page")


def row(page, key: str):
    return panel_of(page).locator(f'moxi-ui-row[data-key="{key}"]')


def line_two(item):
    """The closed row's Status cell, which draws what the old second line did."""
    return item.locator('[data-line="status"]')


def open_list(page):
    page.goto("/m/projects/")
    expect(panel_of(page).locator('section[data-part="list"]')).to_have_attribute("data-state", "up")
    return panel_of(page)


def opened(page, key: str):
    """Opens the page at `open/<key>` and gives the row, once it is open."""
    page.goto(f"/m/projects/open/{key}")
    item = row(page, key)
    expect(item).to_have_attribute("open", "")
    return item


def labels(item) -> list[str]:
    return item.locator('[data-part="opened"] .orow').evaluate_all(
        "rows => rows.map(row => row.dataset.label)")


def expect_labels(page, item, want: list[str]) -> None:
    """Wait until the opened project's labelled rows are `want`, in that order."""
    seen = labels(item)
    for _ in range(int(WAIT_S * 20)):
        if seen == want:
            break
        page.wait_for_timeout(50)
        seen = labels(item)
    assert seen == want


def lines(item, label: str):
    return item.locator(f'[data-part="opened"] [data-label="{label}"] .ol p')


# --- placed alone --------------------------------------------------------------------------

# Places the launcher's component in a hidden host on the shell's document, through the
# client as the page places it, and keeps every report it sends in `window.__reports`.
_PLACE = """async ([projects, open]) => {
  const client = await import("/m/ui/client.js");
  window.__reports = [];
  const host = document.createElement("div");
  host.hidden = true;
  document.body.append(host);
  host.addEventListener("moxi-project-facts", (event) => window.__reports.push(event.detail));
  const element = await client.place(host, "launcher", "project-facts",
                                     {projects: JSON.stringify(projects), open});
  window.__facts = element;
  return element === null ? null : element.localName;
}"""


def reported(page, passes) -> dict:
    """Wait until the component's last report `passes`, and return it."""
    last = None
    for _ in range(int(WAIT_S * 20)):
        reports = page.evaluate("() => window.__reports")
        if reports:
            last = reports[-1]
            if last is not None and passes(last):
                return last
        page.wait_for_timeout(50)
    raise AssertionError(f"the component's last report is {last!r}")


def running(*claims: str) -> list[dict]:
    return [{"text": "", "count": {"one": "running", "many": "running"}, "claims": list(claims)}]


def test_placed_alone_it_reports_what_runs_in_each_project_and_the_opened_ones_rows(
        full_shell, busy, ui_times, ui_contexts):
    page = ui_times.context(full_shell).pages[0]
    assert page.evaluate(_PLACE, [given(full_shell), "atlas-api"]) == "moxi-launcher-project-facts"
    report = reported(page, lambda got: [section["label"] for section in
                      got["projects"].get("atlas-api", {}).get("sections", [])]
                      == ["Agents here", "Launch", "Sessions"]
                      and [len(line["parts"]) for section in got["projects"]["atlas-api"]["sections"]
                           for line in section["lines"]] == [2, 2, 2, 1, 2, 2])
    atlas = report["projects"]["atlas-api"]
    launch = atlas["sections"][1]
    assert launch["lines"][0]["parts"][1]["text"] == last(full_shell, "atlas-api", ui_times, page), launch
    launch["lines"][0]["parts"][1]["text"] = "<last>"
    # Newest first: planner, then builder-1, each saying it runs. Nothing has a latest
    # message: no `at`, and no `last active` part.
    assert report == {"version": 1, "order": 10, "activity": "window", "projects": {
        "atlas-api": {
            "parts": running(busy["planner"], busy["builder-1"]),
            "sections": [
                {"label": "Agents here",
                 "lines": [{"parts": [{"text": "planner"}, {"text": "running"}]},
                           {"parts": [{"text": "builder-1"}, {"text": "running"}]}],
                 "link": {"text": "All agents", "module": "ui", "route": "#agents?project=atlas-api"}},
                {"label": "Launch", "lines": [{"parts": [{"text": "no preset"}, {"text": "<last>"}]},
                                              {"parts": [{"text": EVERY}]}]},
                {"label": "Sessions", "lines": [
                    {"parts": [{"text": "planner"}, {"text": "headless"}], "claims": [busy["planner"]],
                     "runs": True},
                    {"parts": [{"text": "builder-1"}, {"text": "slot 4"}], "claims": [busy["builder-1"]],
                     "runs": True}]}],
            "agents": {"planner": {"runs": True, "state": "running now", "where": "headless"},
                       "builder-1": {"runs": True, "state": "running now", "where": "in slot 4"}},
            "stays": ["the 2 running now keep running"]},
        "harbor-infra": {"parts": running(busy["ops-watch"])}}}

    # Another project opened: its rows go with it, and nothing runs there.
    page.evaluate("() => window.__facts.setAttribute('open', 'kestrel-web')")
    report = reported(page, lambda got: [section["label"] for section in
                                         got["projects"].get("kestrel-web", {}).get("sections", [])]
                                         == ["Agents here", "Launch"]
                      and [len(line["parts"]) for section in got["projects"]["kestrel-web"]["sections"]
                           for line in section["lines"]] == [2, 2, 2, 1])
    assert set(report["projects"]) == {"atlas-api", "harbor-infra", "kestrel-web"}
    assert "sections" not in report["projects"]["atlas-api"]
    kestrel = report["projects"]["kestrel-web"]
    assert set(kestrel) == {"sections"}, kestrel
    agents_here, launch = kestrel["sections"]
    assert agents_here == {
        "label": "Agents here",
        "lines": [{"parts": [{"text": "builder-2"}, {"text": "not running"}]},
                  {"parts": [{"text": "reviewer"}, {"text": "not running"}]}],
        "link": {"text": "All agents", "module": "ui", "route": "#agents?project=kestrel-web"},
    }
    first, second = launch["lines"]
    assert [part["text"] for part in first["parts"]][0] == KESTREL_PRESETS
    assert first["parts"][1]["text"] == last(full_shell, "kestrel-web", ui_times, page), first
    assert second == {"parts": [{"text": f"names sessions like {OWN_NAME}, its own template"}]}
    ui_times.check(page)


def test_it_keeps_the_component_contract(full_shell, ui_contexts, ui_component_check):
    page = ui_contexts(full_shell).pages[0]
    ui_component_check(page, "launcher", "project-facts",
                       {"projects": json.dumps(given(full_shell)), "open": "atlas-api"}, tokens=())


# --- the full install ------------------------------------------------------------------------

def test_each_row_counts_what_runs_there_and_draws_no_time_it_was_not_given(
        full_shell, busy, ui_contexts):
    panel = open_list(ui_contexts(full_shell).pages[0])
    expect(panel.locator('[data-part="facts"] > moxi-launcher-project-facts')).to_have_count(1)
    expect(line_two(row(panel.page, "atlas-api"))).to_have_text("2 running")
    expect(line_two(row(panel.page, "harbor-infra"))).to_have_text("1 running")
    for key in ("kestrel-web", "reviewer-home"):
        # Nothing runs there: a quiet row, one line, with no gap for the launcher.
        expect(line_two(row(panel.page, key))).to_be_hidden()
    for key in KEYS:
        # The launcher knows only what runs now and, here, no latest message: no time,
        # and never `not used yet`.
        expect(row(panel.page, key).locator('[data-line="active"]')).to_have_count(0)


def test_the_opened_project_shows_who_runs_where_its_launch_and_its_running_sessions(
        full_shell, busy, ui_times, ui_contexts):
    page = ui_times.context(full_shell).pages[0]
    item = opened(page, "atlas-api")
    expect_labels(page, item, ["Folder", "Agents", "Agents here", "Launch", "Sessions"])
    expect(lines(item, "Agents")).to_have_text(
        ["builder-1 leads · running now in slot 4 · planner and reviewer also work here"])
    expect(lines(item, "Agents here")).to_have_text(["planner · running", "builder-1 · running"])
    expect(item.locator('[data-part="opened"] [data-label="Agents here"] a')).to_have_text("All agents")
    expect(item.locator('[data-part="opened"] [data-label="Agents here"] a')).to_have_attribute(
        "href", "/m/ui/#agents?project=atlas-api")
    expect(lines(item, "Launch")).to_have_text(
        [f"no preset · {last(full_shell, 'atlas-api', ui_times, page)}", EVERY])
    expect(lines(item, "Sessions")).to_have_text(["planner · headless", "builder-1 · slot 4"])
    ui_times.check(item)
    # The Sessions row has no link of the launcher's.
    expect(item.locator('[data-part="opened"] [data-label="Sessions"] a')).to_have_count(0)

    item = opened(page, "harbor-infra")
    expect_labels(page, item, ["Folder", "Agents", "Agents here", "Launch", "Sessions"])
    expect(lines(item, "Agents")).to_have_text(["ops-watch leads · running now in your terminal"])
    expect(lines(item, "Agents here")).to_have_text(["ops-watch · running"])
    expect(lines(item, "Launch")).to_have_text(
        [f"no preset · {last(full_shell, 'harbor-infra', ui_times, page)}", EVERY])
    expect(lines(item, "Sessions")).to_have_text(["ops-watch · terminal"])
    ui_times.check(item)


def test_a_project_with_nothing_running_shows_its_presets_last_launch_and_template(
        full_shell, ui_times, ui_contexts):
    page = ui_times.context(full_shell).pages[0]
    item = opened(page, "kestrel-web")
    expect_labels(page, item, ["Folder", "Agents", "Agents here", "Launch"])
    expect(lines(item, "Agents here")).to_have_text(["builder-2 · not running", "reviewer · not running"])
    expect(lines(item, "Launch")).to_have_text([
        f"{KESTREL_PRESETS} · {last(full_shell, 'kestrel-web', ui_times, page)}",
        f"names sessions like {OWN_NAME}, its own template"])
    ui_times.check(item)
    # Its lead has no launch running: the launcher says nothing of it.
    expect(lines(item, "Agents")).to_have_text(["builder-2 leads · reviewer also works here"])

    # Never launched there, no project preset names it.
    item = opened(page, "reviewer-home")
    expect_labels(page, item, ["Folder", "Agents", "Agents here", "Launch"])
    expect(lines(item, "Agents here")).to_have_text(["reviewer-home · not running"])
    expect(lines(item, "Launch")).to_have_text(["no preset", EVERY])
    ui_times.check(item)


def test_removes_step_says_the_running_session_keeps_running(full_shell, busy, ui_contexts):
    page = ui_contexts(full_shell).pages[0]
    page.goto("/m/projects/remove/harbor-infra")
    step = row(page, "harbor-infra").locator('[data-part="remove"]')
    expect(step).to_have_attribute("data-state", "ask")
    expect(step.locator('[data-label="Stays"] .ol p')).to_have_text([
        "the folder ~/code/harbor-infra and every file in it", "the one running now keeps running"])


def test_a_launch_started_and_ended_reaches_the_page_on_the_running_topic(
        full_shell, launches, ui_contexts):
    panel = open_list(ui_contexts(full_shell).pages[0])
    kestrel = row(panel.page, "kestrel-web")
    expect(line_two(kestrel)).to_be_hidden()
    launches.start("kestrel-web", "builder-2", target="slot", slot="2")
    expect(line_two(kestrel)).to_have_text("1 running", timeout=WAIT_S * 1000)
    launches.end()
    expect(line_two(kestrel)).to_be_hidden(timeout=WAIT_S * 1000)


def test_a_failed_presets_read_drops_the_preset_clause_and_nothing_else(full_shell, ui_times, ui_contexts):
    page = ui_times.context(full_shell).pages[0]
    page.route(re.compile(r"/m/launcher/api/presets$"),
               lambda route: route.fulfill(status=503, content_type="application/json", body="{}"))
    item = opened(page, "kestrel-web")
    expect_labels(page, item, ["Folder", "Agents", "Agents here", "Launch"])
    expect(lines(item, "Launch")).to_have_text([
        last(full_shell, "kestrel-web", ui_times, page), f"names sessions like {OWN_NAME}, its own template"])
    ui_times.check(item)


# --- the small install -----------------------------------------------------------------------

def test_the_small_install_places_nothing_of_the_launcher_and_asks_it_nothing(
        small_shell, ui_contexts):
    page = ui_contexts(small_shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url)
            if "launcher" in request.url or "/m/turns/" in request.url else None)
    panel = open_list(page)
    expect(panel.locator('moxi-ui-row')).to_have_count(len(PROJECTS))
    expect(panel.locator('[data-part="facts"] > *')).to_have_count(0)
    for key in KEYS:
        expect(line_two(row(page, key))).to_be_hidden()
    item = opened(page, "atlas-api")
    page.wait_for_timeout(1000)
    # No row of the launcher's, and no gap where one would be.
    assert labels(item) == ["Folder", "Agents"]
    expect(lines(item, "Agents")).to_have_text(["builder-1 leads · planner and reviewer also work here"])
    assert asked == []


# --- turns' live state, joined by the page ---------------------------------------------------

#: Drops each event of turns' topic `sessions` from the shell's push stream, so the page
#: knows only what the stubbed route answers.
_DROP_TURNS = r"""(() => {
  const fetched = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const answer = await fetched(input, init);
    const url = typeof input === "string" ? input : input.url;
    if (!url.includes("/m/ui/api/push") || answer.body === null) return answer;
    const decoder = new TextDecoder();
    const encoder = new TextEncoder();
    let held = "";
    const body = answer.body.pipeThrough(new TransformStream({
      transform(chunk, out) {
        held += decoder.decode(chunk, { stream: true });
        const blocks = held.split("\n\n");
        held = blocks.pop();
        for (const block of blocks) {
          if (!/^event: ?turns\.sessions\s*$/m.test(block)) out.enqueue(encoder.encode(`${block}\n\n`));
        }
      },
    }));
    return new Response(body, { status: answer.status, statusText: answer.statusText, headers: answer.headers });
  };
})()"""

#: All that turns' own component asks of turns: its script and its one route.
TURNS_OWN = ("/m/turns/project-facts.js", "/m/turns/api/sessions")


def live(session_id: str, *, turn_open: bool) -> dict:
    """One session in turns' declared shape, its facts read under its id."""
    now = time.time()
    return {
        "key": f"claude-{session_id[:8]}", "harness": "claude", "pid": 4242, "session_id": session_id,
        "cwd": "/work/atlas-api", "started": now - 3600, "capabilities": ["agents"], "endpoint_version": "1.0",
        "mod_version": "1.0", "trouble": None,
        "facts": {"session_id": session_id, "turn_number": 9, "turn_open": turn_open,
                  "turn_started_at": now - 300 if turn_open else None, "agents": 0, "draft": False,
                  "stale": False, "ready": None, "at": now},
        "agents": {"entries": [], "complete": True}, "read_error": None, "ended_at": None,
        "has_box": False, "unread_since": None,
    }


class TurnsStub:
    """turns' `sessions` route, answered in the browser: `sessions` is what it lists, and
    `status`, when set, the status it answers with instead. `reads` counts its reads, and
    `asked` holds every request to turns."""

    def __init__(self, page: Any, sessions: list[dict], *, status: int | None = None) -> None:
        self.sessions = sessions
        self.status = status
        self.reads = 0
        self.asked: list[str] = []
        page.on("request", lambda request: self.asked.append(request.url)
                if "/m/turns/" in request.url else None)
        page.add_init_script(_DROP_TURNS)
        page.route("**/m/turns/api/sessions", self._sessions)

    def _sessions(self, route: Any) -> None:
        self.reads += 1
        if self.status is not None:
            route.fulfill(status=self.status, content_type="text/plain", body="down")
            return
        body = {"now": time.time(), "listed": True, "detail": None, "home": "/home/you", "reach": None,
                "sessions": self.sessions}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    def read_once(self, page: Any) -> None:
        """Waits until turns' component has read the route."""
        deadline = time.monotonic() + WAIT_S
        while not self.reads and time.monotonic() < deadline:
            page.wait_for_timeout(50)
        assert self.reads >= 1

    def only_its_own(self) -> None:
        """Every request to turns was turns' component's own."""
        assert all(urlsplit(url).path in TURNS_OWN for url in self.asked), self.asked


def session_of(claim: str) -> str:
    """The session id a `claude/<id>` claim names."""
    return claim.split("/", 1)[1]


@pytest.fixture
def turns_launches(turns_shell):
    seeded = Launches(turns_shell)
    try:
        yield seeded
    finally:
        seeded.end()


@pytest.fixture
def live_launches(turns_launches):
    """In atlas-api, builder-1 in slot 4 then planner headless, running in the turns
    install. Returns their claims by name."""
    claims = {"builder-1": turns_launches.start("atlas-api", "builder-1", target="slot", slot="4"),
              "planner": turns_launches.start("atlas-api", "planner", target="headless")}
    kit.published(turns_launches.shell, "running", lambda data: data["count"] == 2)
    return claims


def test_a_working_session_reads_working_and_an_idle_one_reads_as_without_turns(
        turns_shell, live_launches, ui_contexts):
    page = ui_contexts(turns_shell).pages[0]
    stub = TurnsStub(page, [live(session_of(live_launches["planner"]), turn_open=True),
                            live(session_of(live_launches["builder-1"]), turn_open=False)])
    item = opened(page, "atlas-api")
    expect_labels(page, item, ["Folder", "Agents", "Agents here", "Launch", "Sessions"])
    expect(lines(item, "Sessions")).to_have_text(["planner · headless · working", "builder-1 · slot 4"])
    # The word is all turns adds: the count and who runs where are the launcher's as before.
    expect(line_two(item)).to_have_text("2 running")
    expect(lines(item, "Agents")).to_have_text(
        ["builder-1 leads · running now in slot 4 · planner and reviewer also work here"])
    # turns is read only by turns' own component.
    stub.only_its_own()


def test_a_session_turns_does_not_list_reads_as_without_turns(turns_shell, live_launches, ui_contexts):
    page = ui_contexts(turns_shell).pages[0]
    # turns lists planner, in a turn, and a session of no line here; not builder-1.
    TurnsStub(page, [live("0f0e0d0c-0b0a-4908-8706-050403020100", turn_open=True),
                     live(session_of(live_launches["planner"]), turn_open=True)])
    item = opened(page, "atlas-api")
    expect_labels(page, item, ["Folder", "Agents", "Agents here", "Launch", "Sessions"])
    # planner's word says turns' report is drawn; builder-1's line is still as given.
    expect(lines(item, "Sessions").filter(has_text="planner")).to_have_text("planner · headless · working")
    expect(lines(item, "Sessions")).to_have_text(["planner · headless · working", "builder-1 · slot 4"])


def test_turns_read_failing_leaves_every_line_as_without_turns(turns_shell, live_launches, ui_contexts):
    page = ui_contexts(turns_shell).pages[0]
    stub = TurnsStub(page, [live(session_of(live_launches["planner"]), turn_open=True)], status=500)
    item = opened(page, "atlas-api")
    expect_labels(page, item, ["Folder", "Agents", "Agents here", "Launch", "Sessions"])
    stub.read_once(page)
    # No gap, no word, no line of trouble: the lines read as they do without turns.
    expect(lines(item, "Sessions")).to_have_text(["planner · headless", "builder-1 · slot 4"])
    expect(line_two(item)).to_have_text("2 running")


def test_a_session_id_two_running_lines_carry_reads_working_on_neither(turns_shell, turns_launches,
                                                                        ui_contexts):
    # A launch read as ended, then resumed, whose own process turns out alive: two running
    # launches carry one session id.
    shared = str(uuid.uuid4())
    first = "builder-1-ended"
    kit.seed(turns_shell, first, target="slot", slot="4", session_id=shared,
             cwd=root(turns_shell, "atlas-api"), project_key="atlas-api", identity="builder-1",
             **made(turns_shell))
    turns_launches.ids.append(first)
    turns_launches.start("atlas-api", "planner", target="headless", session_id=shared, resume_of=first)
    kit.revive(turns_shell, first)
    # And reviewer on its own session, in a turn as well.
    reviewer = turns_launches.start("atlas-api", "reviewer", target="slot", slot="5")
    kit.published(turns_shell, "running", lambda data: data["count"] == 3)
    page = ui_contexts(turns_shell).pages[0]
    TurnsStub(page, [live(shared, turn_open=True), live(session_of(reviewer), turn_open=True)])
    item = opened(page, "atlas-api")
    expect_labels(page, item, ["Folder", "Agents", "Agents here", "Launch", "Sessions"])
    # reviewer's word says turns' report is drawn; the two lines on the shared id are still
    # as given.
    expect(lines(item, "Sessions").filter(has_text="reviewer")).to_have_text("reviewer · slot 5 · working")
    expect(lines(item, "Sessions")).to_have_text(
        ["reviewer · slot 5 · working", "planner · headless", "builder-1 · slot 4"])


def test_without_turns_nothing_asks_turns_and_no_line_reads_working(full_shell, busy, ui_contexts):
    page = ui_contexts(full_shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url) if "/m/turns/" in request.url else None)
    item = opened(page, "atlas-api")
    expect_labels(page, item, ["Folder", "Agents", "Agents here", "Launch", "Sessions"])
    expect(lines(item, "Sessions")).to_have_text(["planner · headless", "builder-1 · slot 4"])
    page.wait_for_timeout(1000)
    assert asked == []


# --- Agents here link to All agents filtered by project, cap and clip check -------------------

_PEER_TOOLS = '''
COMPONENTS["tools"] = {"script": "tools.js", "title": "Peer tools", "doc": "A stand-in tool box",
                       "contract": 1, "place": "block", "home": True, "home_as": "tools",
                       "order": 10}
'''
_PEER_TOOLS_JS = """\
const TAG = "moxi-peer-tools";
if (!customElements.get(TAG)) {
  customElements.define(TAG, class extends HTMLElement {
    connectedCallback() {
      if (this.shadowRoot === null) this.attachShadow({ mode: "open" }).textContent = "Tools stand-in";
    }
  });
}
"""
LONG_AGENT = "alpha-very-long-architecture-and-deployment-coordinator-agent"
BETA_SEATS = (
    "beta-lead",
    LONG_AGENT,
    "beta-worker-1",
    "beta-worker-2",
    "beta-worker-3",
    "beta-worker-4",
    "beta-worker-5",
)


@pytest.fixture(scope="module")
def agents_desk_shell(ui_shells, tmp_path_factory):
    """A full install plus a stand-in tools component so Home opens on its desk layout,
    seeded with odd-character project keys (`Beta_1.2`, `delta.web`), seven agents in
    `Beta_1.2` (one running, one very long) and one in `delta.web`."""
    options = install(tmp_path_factory.mktemp("agents-desk-left"), "projects", "launcher")
    peer_site = kit.install_peer(tmp_path_factory.mktemp("agents-desk-peer"))
    with (peer_site / "moxi_peer" / "module.py").open("a", encoding="utf-8") as fh:
        fh.write(_PEER_TOOLS)
    (peer_site / "moxi_peer" / "web" / "tools.js").write_text(_PEER_TOOLS_JS, encoding="utf-8")
    options["site"] = [*options["site"], str(peer_site)]
    shell = ui_shells(**options)
    beta_root = Path(shell.env["HOME"]) / "code" / "Beta_1.2"
    delta_root = Path(shell.env["HOME"]) / "code" / "delta.web"
    empty_root = Path(shell.env["HOME"]) / "code" / "empty-proj"
    for root_dir in (beta_root, delta_root, empty_root):
        root_dir.mkdir(parents=True, exist_ok=True)

    def fill(conn: Any) -> None:
        projects_store.insert(conn, key="Beta_1.2", root=str(beta_root), kind="project", lead="beta-lead")
        projects_store.insert(conn, key="delta.web", root=str(delta_root), kind="project", lead="delta-helper")
        projects_store.insert(conn, key="empty-proj", root=str(empty_root), kind="project", lead=None)

    projects_store.write(fill, where=projects_store.path(shell.env))
    lines_toml = [f'[seat.{name}]\nidentity = "{name}"\nproject = "Beta_1.2"\n' for name in BETA_SEATS]
    lines_toml.append('[seat.delta-helper]\nidentity = "delta-helper"\nproject = "delta.web"\n')
    file = presets.path(env=shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("\n".join(lines_toml), encoding="utf-8")
    kit.seed(shell, "beta-live", live=True, target="headless", cwd=str(beta_root),
             project_key="Beta_1.2", identity="beta-lead", **made(shell))
    kit.published(shell, "running", lambda data: data["count"] == 1)
    try:
        yield shell
    finally:
        kit.end(shell, "beta-live")
        kit.published(shell, "running", lambda data: data["count"] == 0)


def _all_agents_region(page):
    return (page.locator("#moxi-panel > moxi-ui-page moxi-ui-home [data-section=agents] moxi-launcher-agents")
            .get_by_role("region", name="All agents"))


def test_agents_here_caps_at_six_lines_and_opens_all_agents_filtered_to_odd_project_keys(
        agents_desk_shell, ui_contexts):
    page = ui_contexts(agents_desk_shell).pages[0]
    page.set_viewport_size({"width": 1440, "height": 900})
    item = opened(page, "Beta_1.2")
    expect_labels(page, item, ["Folder", "Agents", "Agents here", "Launch", "Sessions"])
    # Seven agents in Beta_1.2: first five in All agents' order (running first) plus `2 more`.
    shown = lines(item, "Agents here")
    expect(shown).to_have_count(6)
    expect(shown.nth(0)).to_have_text("beta-lead · running")
    expect(shown.nth(5)).to_have_text("2 more")

    link = item.locator('[data-part="opened"] [data-label="Agents here"] a')
    expect(link).to_have_text("All agents")
    expect(link).to_have_attribute("href", "/m/ui/#agents?project=Beta_1.2")
    link.click()

    view = _all_agents_region(page)
    expect(view).to_be_visible()
    expect(view.locator('[data-project-filter="Beta_1.2"]')).to_be_visible()
    expect(view.locator("tbody tr[data-agent]")).to_have_count(len(BETA_SEATS))
    expect(view.locator('tbody tr[data-agent="delta-helper"]')).to_have_count(0)
    # Clearing the project filter shows every agent again.
    view.locator('[data-clear-project]').click()
    expect(view.locator("tbody tr[data-agent]")).to_have_count(len(BETA_SEATS) + 1)

    # Second odd-character key: delta.web.
    item = opened(page, "delta.web")
    expect_labels(page, item, ["Folder", "Agents", "Agents here", "Launch"])
    expect(lines(item, "Agents here")).to_have_text(["delta-helper · not running"])
    item.locator('[data-part="opened"] [data-label="Agents here"] a').click()
    view = _all_agents_region(page)
    expect(view).to_be_visible()
    expect(view.locator('[data-project-filter="delta.web"]')).to_be_visible()
    expect(view.locator("tbody tr[data-agent]")).to_have_count(1)
    expect(view.locator('tbody tr[data-agent="delta-helper"]')).to_be_visible()

    # An unknown project shows an empty list, never every agent.
    page.goto("/m/ui/#agents?project=no-such-project")
    view = _all_agents_region(page)
    expect(view).to_be_visible()
    expect(view.locator('[data-project-filter="no-such-project"]')).to_be_visible()
    expect(view.locator("tbody tr[data-agent]")).to_have_count(0)
    expect(view).to_contain_text("No agent matches.")


def test_agents_here_reads_once_when_opened_never_when_closed_and_drops_on_failure(
        agents_desk_shell, ui_contexts):
    page = ui_contexts(agents_desk_shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url)
            if "/m/launcher/api/agents" in request.url else None)
    panel = open_list(page)
    expect(panel.locator('[data-part="facts"] > moxi-launcher-project-facts')).to_have_count(1)
    page.wait_for_timeout(500)
    assert asked == []

    # Opening a project with no agents reads /api/agents once and shows no link.
    row(page, "empty-proj").get_by_role("button", name="Open empty-proj").click()
    item = row(page, "empty-proj")
    expect(item).to_have_attribute("open", "")
    expect_labels(page, item, ["Folder", "Agents", "Agents here", "Launch"])
    expect(lines(item, "Agents here")).to_have_text(["no agents work here"])
    expect(item.locator('[data-part="opened"] [data-label="Agents here"] a')).to_have_count(0)
    assert len(asked) == 1, asked

    # A failing /api/agents drops Agents here and leaves Launch intact.
    page.route(re.compile(r"/m/launcher/api/agents"),
               lambda route: route.fulfill(status=503, content_type="application/json", body="{}"))
    item = opened(page, "delta.web")
    expect_labels(page, item, ["Folder", "Agents", "Launch"])
    expect(lines(item, "Launch")).to_have_count(2)


def _agents_with_more(page: Any, more: int) -> None:
    """Routes `/m/launcher/api/agents` through the real server and sets `more` in its
    answer."""
    def answer(route: Any) -> None:
        upstream = route.fetch()
        body = upstream.json()
        body["more"] = more
        body["total"] = body.get("total", len(body.get("agents", []))) + more
        route.fulfill(response=upstream, json=body)

    page.route(re.compile(r"/m/launcher/api/agents$"), answer)


def test_agents_here_with_more_above_zero_and_no_agents_keeps_link_and_fits(
        agents_desk_shell, ui_contexts, ui_clip_check):
    page = ui_contexts(agents_desk_shell).pages[0]
    _agents_with_more(page, 12)
    item = opened(page, "empty-proj")
    expect_labels(page, item, ["Folder", "Agents", "Agents here", "Launch"])
    expect(lines(item, "Agents here")).to_have_text(["no running or saved agents here"])
    link = item.locator('[data-part="opened"] [data-label="Agents here"] a')
    expect(link).to_have_text("All agents")
    expect(link).to_have_attribute("href", "/m/ui/#agents?project=empty-proj")
    ui_clip_check(page)
    link.click()
    view = _all_agents_region(page)
    expect(view).to_be_visible()
    expect(view.locator('[data-project-filter="empty-proj"]')).to_be_visible()


def test_agents_here_with_more_above_zero_shows_older_link_and_fits(
        agents_desk_shell, ui_contexts, ui_clip_check):
    page = ui_contexts(agents_desk_shell).pages[0]
    _agents_with_more(page, 12)
    item = opened(page, "Beta_1.2")
    expect_labels(page, item, ["Folder", "Agents", "Agents here", "Launch", "Sessions"])
    shown = lines(item, "Agents here")
    expect(shown).to_have_count(6)
    expect(shown.nth(0)).to_have_text("beta-lead · running")
    expect(shown.nth(5)).to_have_text("2 more")
    link = item.locator('[data-part="opened"] [data-label="Agents here"] a')
    expect(link).to_have_text("Older ones are in All agents")
    expect(link).to_have_attribute("href", "/m/ui/#agents?project=Beta_1.2")
    ui_clip_check(page)
    link.click()
    view = _all_agents_region(page)
    expect(view).to_be_visible()
    expect(view.locator('[data-project-filter="Beta_1.2"]')).to_be_visible()
    expect(view.locator("tbody tr[data-agent]")).to_have_count(len(BETA_SEATS))


@pytest.mark.render
def test_opened_project_with_long_agent_name_cuts_off_no_text_at_any_width(
        agents_desk_shell, ui_contexts, ui_clip_check, ui_render):
    page = ui_contexts(agents_desk_shell).pages[0]
    item = opened(page, "Beta_1.2")
    expect_labels(page, item, ["Folder", "Agents", "Agents here", "Launch", "Sessions"])
    expect(lines(item, "Agents here")).to_have_count(6)
    expect(item.locator('[data-part="opened"] [data-label="Agents here"]')).to_contain_text(LONG_AGENT)
    ui_clip_check(page)
    ui_render(page, module="projects", route="open/Beta_1.2", fixed_text=True)


# Each labelled row of the opened project: how far its label's own words end before the
# row's words begin, in CSS px, how many lines the label takes, and whether it sits above
# the row's words.
_LABEL_GAPS = """rows => rows.map((row) => {
  const label = row.querySelector(".ok");
  const words = row.querySelector(".ol");
  const range = document.createRange();
  range.selectNodeContents(label);
  const ends = Math.max(...[...range.getClientRects()].map((rect) => rect.right));
  const box = words.getBoundingClientRect();
  const lines = new Set([...range.getClientRects()].map((rect) => Math.round(rect.top))).size;
  return {label: row.dataset.label, gap: box.left - ends, lines,
          above: label.getBoundingClientRect().bottom <= box.top + 0.5};
})"""


def test_every_label_of_an_opened_project_ends_clear_of_its_words(agents_desk_shell, ui_contexts):
    page = ui_contexts(agents_desk_shell).pages[0]
    page.set_viewport_size({"width": 1280, "height": 900})
    item = opened(page, "Beta_1.2")
    expect_labels(page, item, ["Folder", "Agents", "Agents here", "Launch", "Sessions"])
    rows = item.locator('[data-part="opened"] .orow')
    gaps = rows.evaluate_all(_LABEL_GAPS)
    assert [one["label"] for one in gaps] == ["Folder", "Agents", "Agents here", "Launch", "Sessions"]
    assert all(one["gap"] >= 8 and one["lines"] == 1 for one in gaps), gaps
    # Under the page's phone width each label stays on a line of its own above its words.
    page.set_viewport_size({"width": 390, "height": 844})
    expect(item.locator('[data-part="opened"] [data-label="Agents here"] .ok')).to_be_visible()
    phone = rows.evaluate_all(_LABEL_GAPS)
    assert all(one["above"] for one in phone), phone


# The long agent's name in All agents' row: the right edge of each of its lines, the
# right edge of the view's content box, and how many lines it takes; then the tiles' names.
_NAME_LINES = """(view, name) => {
  const rects = [...name.getClientRects()];
  const box = view.getBoundingClientRect();
  const style = getComputedStyle(view);
  return {ends: Math.max(...rects.map((rect) => rect.right)),
          inner: box.right - parseFloat(style.borderRightWidth) - parseFloat(style.paddingRight),
          lines: new Set(rects.map((rect) => Math.round(rect.top))).size};
}"""


def test_a_long_name_wraps_inside_all_agents_on_a_phone_and_a_tile_keeps_one_line(
        agents_desk_shell, ui_contexts):
    page = ui_contexts(agents_desk_shell).pages[0]
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto("/m/ui/#agents?project=Beta_1.2")
    view = _all_agents_region(page)
    expect(view).to_be_visible()
    name = view.locator(f'tbody tr[data-agent="{LONG_AGENT}"] .name')
    expect(name).to_have_text(LONG_AGENT)
    seen = view.evaluate(_NAME_LINES, name.element_handle())
    assert seen["ends"] <= seen["inner"] + 0.5, seen
    assert seen["lines"] > 1, seen
    assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
    # A tile's name keeps its one line, cut with an ellipsis.
    tiles = page.locator("#moxi-panel > moxi-ui-page moxi-ui-home [data-section=agents] "
                         "moxi-launcher-agents .tile .name")
    expect(tiles.first).to_be_visible()
    styles = tiles.evaluate_all(
        "all => all.map((one) => [getComputedStyle(one).whiteSpace, getComputedStyle(one).textOverflow,"
        " one.getClientRects().length])")
    assert styles and all(one == ["nowrap", "ellipsis", 1] for one in styles), styles
