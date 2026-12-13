"""Home's facts join in a browser: facts components placed once and never shown, their
reports merged by key and handed as the `facts` property to every row component that takes
facts of the same kind, the lower `order` winning a field, and a harness's figures from
every row report that names it.

The shell serves `ui` and the `fixture` module installed with its facts components
(tests/fixture/moxi_fixture/web/facts.js): `facts-one` (order 10) and `facts-two` (order
20), both about sessions. Its row `row-one` takes session facts and `row-two` harness
facts; each draws what it was handed as sorted JSON (tests/fixture/moxi_fixture/web/rows.js).
"""

from __future__ import annotations

import json

import pytest
from moxi import modules
from playwright.sync_api import expect

import fixture_kit

pytestmark = [pytest.mark.browser, pytest.mark.timeout(90, method="thread")]

_SAY = """([row, report]) => window.dispatchEvent(
  new CustomEvent("moxi-fixture-row", {detail: {row, report}}))"""

_TELL = """([facts, report]) => window.dispatchEvent(
  new CustomEvent("moxi-fixture-facts", {detail: {facts, report}}))"""


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory):
    site = fixture_kit.install(tmp_path_factory.mktemp("facts-site"), facts=True)
    others = [found.name for found in modules.scan() if found.name != "ui"]
    return {"site": [site], "leave_out": others}


@pytest.fixture
def home(ui_page):
    ui_page.goto("/m/ui/")
    found = ui_page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")
    for name in ("facts-one", "facts-two", "row-one", "row-two"):
        expect(found.locator(f"moxi-fixture-{name}")).to_be_attached()
    return found


def _tell(home, facts: str, report) -> None:
    """Have the fixture's facts component `facts` report `report` to Home."""
    home.page.evaluate(_TELL, [facts, report])


def _handed(home, row: str):
    """Where the fixture's row `row` draws the facts Home handed it."""
    return home.locator(f"moxi-fixture-{row}").get_by_test_id("facts")


def _json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def test_facts_components_are_placed_hidden_and_each_row_that_takes_facts_starts_with_none(home):
    for name in ("facts-one", "facts-two"):
        component = home.locator(f"moxi-fixture-{name}")
        expect(component).to_have_count(1)
        expect(component).to_be_hidden()
    expect(_handed(home, "row-one")).to_have_text("{}")
    expect(_handed(home, "row-two")).to_have_text("{}")
    # A facts component is no block of the modules view, and is no row.
    expect(home.locator(".entry[data-row^='fixture.facts']")).to_have_count(0)
    home.page.goto("/m/ui/modules")
    blocks = home.page.locator("#moxi-panel > moxi-ui-page #home section[data-block]")
    named = blocks.evaluate_all("all => all.map((one) => one.dataset.block)")
    assert not {"fixture.facts-one", "fixture.facts-two"} & set(named)
    card = home.page.locator("#moxi-panel > moxi-ui-page .card[data-module=fixture]")
    expect(card).to_contain_text("Fixture facts one")


def test_session_facts_reach_the_row_about_sessions_merged_by_key_the_lower_order_winning(home):
    _tell(home, "facts-two", {"facts": [{"key": "s1", "name": "later", "mark": "idle", "words": "quiet"},
                                        {"key": "s2", "name": "only two"}]})
    expect(_handed(home, "row-one")).to_have_text(_json({
        "s1": {"name": "later", "mark": "idle", "words": "quiet"}, "s2": {"name": "only two"}}))
    _tell(home, "facts-one", {"facts": [{"key": "s1", "name": "planner", "mark": "working"}]})
    expect(_handed(home, "row-one")).to_have_text(_json({
        "s1": {"name": "planner", "mark": "working", "words": "quiet"}, "s2": {"name": "only two"}}))
    # The row about harnesses takes none of it.
    expect(_handed(home, "row-two")).to_have_text("{}")
    # A report replaces the component's last; null is nothing to report.
    _tell(home, "facts-one", None)
    expect(_handed(home, "row-one")).to_have_text(_json({
        "s1": {"name": "later", "mark": "idle", "words": "quiet"}, "s2": {"name": "only two"}}))
    _tell(home, "facts-two", {"facts": []})
    expect(_handed(home, "row-one")).to_have_text("{}")


def test_a_harness_takes_every_figure_that_names_it_from_any_row_report(home):
    codex = {"label": "Codex weekly", "value": 92, "unit": "%", "max": 100, "tick": 61, "harness": "codex"}
    home.page.evaluate(_SAY, ["row-one", {"parts": [{"text": "2 running"}],
                                          "figures": [codex, {"label": "jobs", "value": 2}]}])
    read = {**codex, "harness_label": None}
    expect(_handed(home, "row-two")).to_have_text(_json({"codex": {"figures": [read]}}))
    expect(_handed(home, "row-one")).to_have_text("{}")
    home.page.evaluate(_SAY, ["row-one", None])
    expect(_handed(home, "row-two")).to_have_text("{}")


def test_facts_are_handed_again_only_when_they_change(home):
    row = home.locator("moxi-fixture-row-one")
    expect(_handed(home, "row-one")).to_have_text("{}")
    before = row.evaluate("(el) => el.handedTimes")
    report = {"facts": [{"key": "s1", "name": "planner"}]}
    _tell(home, "facts-one", report)
    expect(_handed(home, "row-one")).to_have_text(_json({"s1": {"name": "planner"}}))
    _tell(home, "facts-one", report)
    home.page.evaluate(_SAY, ["row-two", {"parts": [{"text": "a line"}]}])
    expect(home.locator(".entry[data-row='fixture.row-two']")).to_be_visible()
    assert row.evaluate("(el) => el.handedTimes") == before + 1
