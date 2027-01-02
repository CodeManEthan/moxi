"""rounds' Questions row on Home in a browser, through a real shell that starts rounds' real
page server over `page_kit`'s rounds, of two projects. The shell has only ui, rounds and
projects, so Home is its rows. The row says how many questions wait on the operator and in
which rounds, and reports them to Home with `needs` 20, the figure `open questions` and one
item for every question, its rounds named as `<project>/<slug>` since the open rounds are
of two projects; a click opens the Rounds page; a question asked while Home is open shows
without a reload; a route that answers 404 reports null, so the row leaves Home; and the
clipped-text check passes over Home at 1280, 1440, 1920 and 390 px with the band hidden,
shown, and hidden and shown again; with `--ui-shots` that test shoots Home instead. A shell
whose rounds hold only a job, and then a decision put to the operator too, shows no
Questions row.

On the desk layout, in a shell with a small seeded module whose `tools` component keeps the
facts Home hands it: `N need you` is the open list's items, which are the questions and the
decisions put to the operator, by name; `also` stands at the list's end and is not counted;
a route that fails gives `couldn't read Questions` until the next good read, and so does a
server still reading its first board; and the seeded component is handed rounds' `work` facts. With only a job there is no button and no list.

On a phone, through a gateway-mode shell with every module, Home shows no Questions row and
the page reads nothing of rounds'; and under `gateway()` the component itself reads nothing
and reports nothing."""

from __future__ import annotations

import re
import time
from pathlib import Path

import pytest
from playwright.sync_api import expect

import page_kit
from moxi import modules
from moxi_rounds import asking, leads, opening
from page_kit import BUSY

pytest.importorskip("moxi_ui.testing", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread")]

#: The modules the shell keeps: a small install.
SMALL = ("ui", "rounds", "projects")
QUESTIONS, HEALTH = "rounds.questions", "ui.health"

#: Keeps the last report each row component sent Home, by its element's name, in
#: `window.homeRows`. Home stops the event at the row's host, so it is heard on its way
#: down, at the window.
ROWS = """window.homeRows = {};
window.addEventListener("moxi-home-row", (event) => {
  window.homeRows[event.composedPath()[0].localName] = event.detail;
}, true);"""

#: Keeps every path the page fetches, in `window.fetched`, before a worker sees it.
FETCHED = """window.fetched = [];
const fetchAs = window.fetch;
window.fetch = function (input, init) {
  window.fetched.push(new URL(input instanceof Request ? input.url : String(input), location.href).pathname);
  return fetchAs.call(this, input, init);
};"""


@pytest.fixture(scope="module")
def ui_shell_options():
    return {"leave_out": [found.name for found in modules.scan() if found.name not in SMALL]}


@pytest.fixture(scope="module")
def shell(ui_shell):
    with page_kit.under(ui_shell):
        page_kit.seed(page_kit.shell_home(ui_shell) / "notes")
    return ui_shell


@pytest.fixture
def home(shell, ui_contexts):
    """A signed-in page on Home that keeps what each row reports."""
    context = ui_contexts(shell)
    context.add_init_script(ROWS)
    page = context.pages[0]
    page.goto("/m/ui/")
    return page


def _home(page):
    return page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")


def _line(page):
    return _home(page).locator(f".entry[data-row='{QUESTIONS}'] .row")


def _open(shell) -> list[dict]:
    """The open questions as rounds' route gives them, in its order."""
    status, data = shell.session().get("/m/rounds/api/rounds")
    assert status == 200, data
    return data["waiting"]["questions"]


def _report(page) -> dict:
    return page.evaluate("window.homeRows['moxi-rounds-questions']")


def _key(kind: str, entry: dict) -> str:
    """An item's key, its address on the Rounds page, as `addressRoute` spells it for the
    ids and names these rounds hold."""
    project, _, slug = entry["holder"].partition("/")
    return f"{kind}/{project}/{slug or '-'}/{entry['id']}"


def seed_job(notes_root: Path) -> Path:
    """`kestrel` with one round, `billing-export`, whose B1 waits on one job of the
    operator's and on nothing else of theirs; returns the rounds folder."""
    page_kit.add_project("kestrel", notes_root)
    opening.open_round(BUSY, description="billing export", by="planner")
    busy = notes_root / "rounds" / "billing-export"
    page_kit.append(busy, "build.commissioned", stage="B1", repo="kestrel", branch="branch-b1",
                    base=page_kit.BASE, target="main", builder="builder-1",
                    build="0123456789abcdef", worktree="/w/B1")
    page_kit.append(busy, "verdict.recorded", kind="build", verdict="publishable", stage="B1",
                    head=page_kit.TIP, by="checker", model="m", report="report-2.md",
                    waits=[{"id": "W1", "text": "Say whether the old format may go."}])
    return notes_root / "rounds"


def _first_report(page):
    """What the Questions component reported after its first read of the board."""
    page_kit.wait_for(lambda: page.evaluate("'moxi-rounds-questions' in window.homeRows"), 30,
                      what="the Questions component's first report")
    return _report(page)


@pytest.fixture(scope="module")
def job_shell(ui_shells):
    """A shell of the same modules whose rounds hold only a job of the operator's."""
    shell = ui_shells(leave_out=[found.name for found in modules.scan() if found.name not in SMALL])
    with page_kit.under(shell):
        seed_job(page_kit.shell_home(shell) / "notes")
    return shell


def test_a_board_with_only_a_job_or_only_a_decision_shows_no_questions_row(job_shell, ui_contexts):
    context = ui_contexts(job_shell)
    context.add_init_script(ROWS)
    page = context.pages[0]
    page.goto("/m/ui/")
    expect(_home(page).locator(f".entry[data-row='{HEALTH}']")).to_be_visible()
    assert _first_report(page) is None
    expect(_home(page).locator(f".entry[data-row='{QUESTIONS}']")).to_be_hidden()
    # A decision put to the operator, and the job: still no question, so no row.
    with page_kit.under(job_shell):
        page_kit.seed_ruled_round(page_kit.shell_home(job_shell) / "notes" / "rounds")
    status, data = job_shell.session().get("/m/rounds/api/rounds")
    assert status == 200 and data["counted"]["decisions"] and data["counted"]["jobs"] == 1, data
    assert data["waiting"]["questions"] == []
    page.reload()
    expect(_home(page).locator(f".entry[data-row='{HEALTH}']")).to_be_visible()
    assert _first_report(page) is None
    expect(_home(page).locator(f".entry[data-row='{QUESTIONS}']")).to_be_hidden()


# --- on the desk ---------------------------------------------------------------------------

#: A module the desk's tests seed: one `tools` component, which turns on the desk layout and
#: keeps the session facts Home hands it in `window.seededFacts`.
DESK_MODULE = {
    "__init__.py": '"""rdesk: a module the browser tests of rounds seed, with a tools component."""\n',
    "module.py": '''"""rdesk's announcement: one component in Home's tools section, about sessions."""

INTERFACES = frozenset({1})
SUMMARY = "A module rounds' browser tests seed"
PAGE = "moxi_rdesk.page:PAGE"
COMPONENTS = {
    "tools": {"script": "tools.js", "title": "Seeded tools", "doc": "Keeps the facts it is handed",
              "contract": 1, "place": "block", "home": True, "home_as": "tools",
              "about": "session", "order": 50},
}
''',
    "page.py": '''"""rdesk's page server: no route, only its component's script in `web/`."""

from moxi import modules

_ui = modules.load("ui", interface=3)
if not _ui.ok:
    raise ImportError(f"rdesk's page needs the ui module: {_ui.reason}")

PAGE = _ui.api.loopback.Page(routes=(), assets="web")
''',
    "web/tools.js": '''// <moxi-rdesk-tools>: keeps the facts Home hands it in `window.seededFacts`.
const TAG = "moxi-rdesk-tools";
if (!customElements.get(TAG)) {
  customElements.define(TAG, class extends HTMLElement {
    connectedCallback() {
      if (this.shadowRoot === null) this.attachShadow({ mode: "open" }).textContent = "Seeded tools";
    }
    get facts() { return this.handed; }
    set facts(value) { this.handed = value; window.seededFacts = value; }
  });
}
''',
}


def desk_site(site: Path) -> Path:
    """`site` holding the seeded module as an installed one."""
    for name, text in DESK_MODULE.items():
        path = site / "moxi_rdesk" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    info = site / "moxi_rdesk-0.1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: moxi-rdesk\nVersion: 0.1.0\n")
    (info / "entry_points.txt").write_text("[moxi.modules]\nrdesk = moxi_rdesk.module\n")
    return site


#: The session that holds `billing-export`'s B1 in the desk's rounds.
SESSION = "claude/0190b000-0000-7000-8000-000000000001"


def _desk_shell(ui_shells, tmp_path_factory, seed):
    site = desk_site(tmp_path_factory.mktemp("desk-site"))
    shell = ui_shells(site=[str(site)],
                      leave_out=[found.name for found in modules.scan() if found.name not in SMALL])
    with page_kit.under(shell):
        seed(page_kit.shell_home(shell) / "notes")
    return shell


def seed_desk(notes_root: Path) -> None:
    """`page_kit`'s rounds, with a decision put to the operator and the fix a rejected one
    owes (`seed_ruled_round`), a switch, a lead of `billing-export` and a claim of its
    B1."""
    rounds_dir = page_kit.seed(notes_root)
    page_kit.seed_ruled_round(rounds_dir)
    busy = rounds_dir / "billing-export"
    page_kit.append(busy, "switch.recorded", id="N1", what="a row in the billing table",
                    how="fill it in", needs="lead", stage="B3")
    leads.mark(BUSY, "kestrel-lead", by="planner")
    harness, session = SESSION.split("/")
    page_kit.append(busy, "build.claimed", stage="B1", build="0123456789abcdef", role="builder",
                    harness=harness, session=session, act="act-1")


@pytest.fixture(scope="module")
def desk_shell(ui_shells, tmp_path_factory):
    return _desk_shell(ui_shells, tmp_path_factory, seed_desk)


@pytest.fixture(scope="module")
def desk_job_shell(ui_shells, tmp_path_factory):
    return _desk_shell(ui_shells, tmp_path_factory, seed_job)


def _on_desk(shell, ui_contexts, *, board=None):
    """Home on the desk layout; `board`, when given, answers rounds' board route."""
    context = ui_contexts(shell)
    context.add_init_script(ROWS)
    page = context.pages[0]
    if board is not None:
        page.route("**/m/rounds/api/rounds", board)
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto("/m/ui/")
    expect(_home(page).locator("moxi-rdesk-tools")).to_be_attached()
    return page


def _count(page):
    return _home(page).locator("moxi-ui-home-count").get_by_test_id("count")


def test_on_the_desk_the_number_is_the_list_of_questions_and_decisions_and_also_ends_it(
        desk_shell, ui_contexts):
    status, data = desk_shell.session().get("/m/rounds/api/rounds")
    assert status == 200, data
    counted, waiting = data["counted"], data["waiting"]
    assert counted["decisions"] and (counted["jobs"], counted["switches"]) == (1, 1)
    # A decision not put to the operator rides on the board too, and is not counted.
    assert len(waiting["decisions"]) > len(counted["decisions"])
    keys = ([_key("question", one) for one in counted["questions"]]
            + [_key("decision", one) for one in counted["decisions"]])
    page = _on_desk(desk_shell, ui_contexts)
    home = _home(page)
    report = page_kit.wait_for(lambda: page.evaluate(
        "window.homeRows['moxi-rounds-questions']"), 30, what="the Questions report")
    assert [one["key"] for one in report["items"]] == keys
    button = home.get_by_role("button", name=re.compile(r"^\d+ needs? you$"))
    expect(button).to_be_visible()
    every = int(button.inner_text().split()[0])
    button.click()
    needs = home.get_by_test_id("needs")
    # The number is the list: every item it counts is in it, and nothing more.
    expect(needs.locator("[data-item]")).to_have_count(every)
    group = needs.locator(f"[data-group='{QUESTIONS}']")
    assert group.locator("[data-item]").evaluate_all(
        "all => all.map((one) => one.dataset.item)") == keys
    expect(group.locator(".gh")).to_have_text(f"Questions{len(keys)}")
    titles = group.locator("[data-item] .title")
    expect(titles.last).to_have_text("Tallies round down.")
    expect(group.locator(f"[data-item='{keys[-1]}']")).to_contain_text("waits for your ruling")
    expect(group.locator(f"[data-item='{keys[0]}']")).to_contain_text("waits for your answer")
    # Also is the list's last line, a link to the Rounds page, never counted.
    assert needs.evaluate("list => list.lastElementChild.className") == "also"
    also = needs.locator(".also a")
    expect(also).to_have_text("1 job and 1 switch also wait on the Rounds page")
    expect(also).to_have_attribute("href", "/m/rounds/")


def test_on_the_desk_a_route_that_fails_says_it_couldnt_read_questions_until_a_good_read(
        desk_shell, ui_contexts):
    page = _on_desk(desk_shell, ui_contexts)
    count = _count(page)
    expect(count).to_contain_text("need you")
    expect(count).not_to_contain_text("couldn't read Questions")
    page.route("**/m/rounds/api/rounds", lambda route: route.fulfill(
        status=500, content_type="application/json", body='{"error": "broken"}'))
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(count).to_contain_text("couldn't read Questions")
    # The last good report stands, so its items are still counted.
    expect(count).to_contain_text("need you")
    page.unroute("**/m/rounds/api/rounds")
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(count).not_to_contain_text("couldn't read Questions")


def test_on_the_desk_questions_are_unread_while_the_server_reads_its_first_board(
        desk_shell, ui_contexts):
    held = {"on": True}

    def board(route):
        if held["on"]:
            route.fulfill(json={"mark": "0f0f0f0f.0", "behind": False,
                                "reading": {"done": 1, "of": 3}, "now": time.time()})
        else:
            route.continue_()

    page = _on_desk(desk_shell, ui_contexts, board=board)
    assert page_kit.wait_for(lambda: _report(page), 30, what="the Questions report") == {
        "parts": [], "unread": True}
    expect(_count(page)).to_contain_text("couldn't read Questions")
    # The row reads again by itself, and gets the whole board.
    held["on"] = False
    expect(_count(page)).not_to_contain_text("couldn't read Questions", timeout=15_000)
    expect(_count(page)).to_contain_text("need you")
    report = _report(page)
    assert report["items"] and "unread" not in report


def test_on_the_desk_the_seeded_component_is_handed_rounds_work_facts(desk_shell, ui_contexts):
    status, data = desk_shell.session().get("/m/rounds/api/rounds")
    assert status == 200, data
    work = {one["key"]: one for one in data["work"]}
    assert work[SESSION]["text"].startswith("billing-export B1 · ")
    assert work["@kestrel-lead"]["text"] == "billing-export · 1 build"
    page = _on_desk(desk_shell, ui_contexts)
    facts = page_kit.wait_for(lambda: page.evaluate(
        "window.seededFacts && window.seededFacts[" + repr(SESSION) + "]"), 30,
        what="the session's fact")
    line = work[SESSION]
    assert facts["work"] == {
        "text": line["text"],
        "href": f"/m/rounds/step/kestrel/billing-export/{line['column']}/B1"}
    lead = page.evaluate("window.seededFacts['@kestrel-lead']")
    assert lead["work"] == {"text": "billing-export · 1 build",
                            "href": "/m/rounds/round/kestrel/billing-export"}


def test_on_the_desk_with_only_a_job_there_is_no_button_and_no_list(desk_job_shell, ui_contexts):
    page = _on_desk(desk_job_shell, ui_contexts)
    report = page_kit.wait_for(lambda: page.evaluate(
        "window.homeRows['moxi-rounds-questions']"), 30, what="the Questions report")
    assert report == {"parts": [], "also": {"text": "1 job also waits on the Rounds page",
                                            "href": "/m/rounds/"}}
    home = _home(page)
    expect(_count(page)).to_contain_text("Nothing needs you")
    expect(home.get_by_role("button", name=re.compile("need"))).to_have_count(0)
    expect(home.get_by_test_id("needs")).to_have_count(0)
    expect(_count(page)).not_to_contain_text("couldn't read Questions")


def test_open_questions_need_the_user_with_their_count_an_item_each_and_their_rounds(shell, home):
    open_ = _open(shell)
    assert len(open_) >= 3
    n = len(open_)
    holders = list(dict.fromkeys(one["holder"] for one in open_))
    line = _line(home)
    expect(line.locator(".label")).to_have_text("Questions")
    expect(line.locator(".fact .heavy")).to_have_text(f"{n} questions")
    expect(line.locator(".fact")).to_contain_text(f"{n} questions wait on you · {holders[0]}")
    # It waits for the user, so it sits above Health.
    rows = _home(home).locator(".entry:not([hidden])").evaluate_all(
        "entries => entries.map((entry) => entry.dataset.row)")
    assert rows.index(QUESTIONS) < rows.index(HEALTH), rows
    report = _report(home)
    assert report["needs"] == 20
    assert report["figures"] == [{"label": "open questions", "value": n}]
    assert "unread" not in report
    # One item per question, each linked to it; two projects' rounds are open, so each
    # round is named with its project.
    assert [(one["key"], one["words"], one["detail"], one["href"]) for one in report["items"]] == [
        (_key("question", one), "waits for your answer", one["holder"],
         f"/m/rounds/{_key('question', one)}") for one in open_]
    assert BUSY in [one["detail"] for one in report["items"]]
    # A question's words are an excerpt, never the whole of a long one.
    assert all(len(one["title"]) <= 121 for one in report["items"]), report["items"]


def test_a_click_on_the_questions_row_opens_the_rounds_page(shell, home):
    _line(home).click()
    expect(home).to_have_url(f"{shell.url}/m/rounds/")
    expect(home.locator("#moxi-panel > moxi-rounds-page")).to_be_attached()


def test_a_question_asked_while_home_is_open_shows_without_a_reload(shell, home):
    before = len(_open(shell))
    expect(_line(home).locator(".fact .heavy")).to_have_text(f"{before} questions")
    with page_kit.under(shell):
        asking.ask(BUSY, "Does the export keep its footer?", by="scout", origin=page_kit.PTR)
    expect(_line(home).locator(".fact .heavy")).to_have_text(f"{before + 1} questions")
    assert _report(home)["figures"] == [{"label": "open questions", "value": before + 1}]


def test_a_route_that_answers_404_reports_null_and_the_row_leaves_home(home):
    expect(_line(home).locator(".fact .heavy")).to_have_text(re.compile(r"^\d+ questions$"))
    # rounds went away while Home was open: its route answers 404 from now on.
    home.route("**/m/rounds/api/rounds", lambda route: route.fulfill(
        status=404, content_type="application/json", body='{"error": "not found"}'))
    home.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(_home(home).locator(f".entry[data-row='{QUESTIONS}']")).to_be_hidden()
    assert home.evaluate("'moxi-rounds-questions' in window.homeRows")
    assert _report(home) is None


@pytest.mark.render
def test_home_with_the_questions_row_cuts_off_no_text_at_any_width(home, ui_render):
    expect(_line(home).locator(".fact .heavy")).to_have_text(re.compile(r"^\d+ questions$"))
    ui_render(home, module="ui", fixed_text=True)


# --- on a phone ----------------------------------------------------------------------------

def phone_kit():
    """ui's phone test kit, reached by name, so the phone test skips where it is missing."""
    return pytest.importorskip("moxi_ui.testing.phone")


@pytest.fixture(scope="module")
def gw(tmp_path_factory):
    """A gateway-mode shell holding its TCP endpoint, and the bridge a phone reaches it
    through."""
    kit = phone_kit()
    shell = kit.gateway_shell(tmp_path_factory.mktemp("gw"))
    bridge = None
    try:
        bridge = kit.PhoneBridge(shell.home, shell.gateway_port).start()
        yield shell, bridge
    finally:
        if bridge is not None:
            bridge.stop()
        shell.stop()


def _reads_of_rounds(page) -> list[str]:
    """The paths of rounds' routes the page read: Home's try at the component's file on the
    phone is not one."""
    return [path for path in page.evaluate("window.fetched") if path.startswith("/m/rounds/api/")]


def test_on_the_phone_home_shows_no_questions_row_and_reads_nothing_of_rounds(gw, ui_browser):
    kit = phone_kit()
    shell, bridge = gw
    browser = bridge.launch(ui_browser.browser_type)
    try:
        context = browser.new_context(**kit.PhoneBridge.context_args(ui_browser.browser_type.name))
        context.set_default_timeout(pytest.importorskip("moxi_ui.testing").WAIT_MS)
        context.add_init_script(ROWS)
        context.add_init_script(FETCHED)
        page = kit.pair_page(context, shell)
        expect(_home(page).locator(f".entry[data-row='{HEALTH}']")).to_be_visible()
        expect(_home(page).locator(f".entry[data-row='{QUESTIONS}']")).to_be_hidden()
        # The page's reads go through the wrapper: Health's own read is among them.
        assert "/m/ui/api/checks" in page.evaluate("window.fetched")
        assert _reads_of_rounds(page) == []
        assert not page.evaluate("'moxi-rounds-questions' in window.homeRows")
    finally:
        browser.close()
        # Every connection through the bridge ends inside the test that opened it.
        bridge.cut()


#: A bare document marked as the gateway's, on the desk's origin, that loads the component
#: alone: the gateway serves no file of rounds', so the phone never loads it itself.
UNDER_GATEWAY = """<!doctype html>
<html lang="en" data-gateway="on" data-gateway-acts="off"><head><meta charset="utf-8">
<script type="module" src="/m/rounds/questions.js"></script></head><body></body></html>"""

#: Attaches the component and gives what it reported once every read it began has had its
#: turn: the reports, the paths of rounds' routes it read, and whether `gateway()` held.
ATTACH = """async () => {
  await customElements.whenDefined("moxi-rounds-questions");
  const { gateway } = await import("/m/ui/client.js");
  const reports = [];
  document.addEventListener("moxi-home-row", (event) => reports.push(event.detail));
  document.body.append(document.createElement("moxi-rounds-questions"));
  await new Promise((done) => setTimeout(done, 0));
  const reads = window.fetched.filter((path) => path.startsWith("/m/rounds/api/"));
  return { gateway: gateway(), reports, reads };
}"""


def test_under_gateway_the_component_reads_nothing_and_reports_nothing(shell, ui_contexts):
    context = ui_contexts(shell)
    context.add_init_script(FETCHED)
    page = context.pages[0]
    page.route(re.compile(r".*/m/ui/under-gateway$"), lambda route: route.fulfill(
        status=200, content_type="text/html; charset=utf-8", body=UNDER_GATEWAY))
    page.goto("/m/ui/under-gateway")
    assert page.evaluate(ATTACH) == {"gateway": True, "reports": [], "reads": []}
