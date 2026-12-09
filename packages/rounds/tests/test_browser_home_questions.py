"""rounds' Questions row on Home in a browser, through a real shell that starts rounds' real
page server over `page_kit`'s rounds, of two projects. The shell has only ui, rounds and
projects. The row says how many questions wait on the operator and in which rounds, and
reports them to Home with `needs` 20, the figure `open questions` and one item for every
question, its rounds named as `<project>/<slug>` since the open rounds are of two projects;
a click opens the Rounds page; a question asked while Home is open shows without a reload;
and the clipped-text check passes over Home at 1280, 1440, 1920 and 390 px with the band
hidden, shown, and hidden and shown again; with `--ui-shots` that test shoots Home
instead."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect

import page_kit
from moxi import modules
from moxi_rounds import asking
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


def test_open_questions_need_the_user_with_their_count_one_item_and_their_rounds(shell, home):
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
    [item] = report["items"]
    assert (item["key"], item["title"], item["words"]) == (
        "questions", f"{n} questions", f"{n} questions wait on you")
    # Two projects' rounds are open, so each round is named with its project; the first two
    # questions are spelled out, the rest counted.
    first, second = open_[0], open_[1]
    assert item["detail"].startswith(f"{first['holder']}: "), item["detail"]
    assert f" · {second['holder']}: " in item["detail"], item["detail"]
    assert item["detail"].endswith(f" · and {n - 2} more"), item["detail"]
    assert BUSY in item["detail"]
    # A question's words are an excerpt, never the whole of a long one.
    assert len(item["detail"]) < 400, item["detail"]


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


@pytest.mark.render
def test_home_with_the_questions_row_cuts_off_no_text_at_any_width(home, ui_render):
    expect(_line(home).locator(".fact .heavy")).to_have_text(re.compile(r"^\d+ questions$"))
    ui_render(home, module="ui")
