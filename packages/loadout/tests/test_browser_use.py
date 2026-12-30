"""The shelf's use pieces in a real browser, with usage installed.

The first checks read a count usage's own page server makes: a Claude Code transcript in
the seeded home loads skills, and `moxi usage index` counts it. The rest answer usage's
route with a count that is not whole, has no index or is old, to see what the shelf draws,
leaves out and asks for.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys
import time

import page_kit as kit
import pytest
from playwright.sync_api import expect

press = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed").press

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="loadout's page is checked in a browser on Linux; "
                                        "Windows and macOS runs are owed")]

SESSION = "0190b000-0000-7000-8000-0000000000aa"
LOADS = "**/m/usage/api/skill-loads*"
PASS = "**/m/usage/api/pass"


#: Placing a skill for Pi makes Pi's folder, so the seeded home has Pi.
PI_GAP = "Loads in Pi are not counted: skills placed there show no zero."


def turn(n: int, name: str, skill_dir: str) -> list[dict]:
    """One prompt whose model loads the skill `name` from `skill_dir`, as Claude Code
    records it."""
    at = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=30 - n)
    call = f"toolu_{n:04d}"
    base = {"sessionId": SESSION, "timestamp": at.isoformat().replace("+00:00", "Z"), "cwd": "/work"}
    user = {**base, "type": "user", "promptId": f"prompt-{n}"}

    def uid(part: int) -> str:
        return f"{n:08d}-0000-4000-8000-{part:012d}"

    return [
        {**user, "uuid": uid(1), "message": {"role": "user", "content": "go on"}},
        {**base, "type": "assistant", "uuid": uid(2), "message": {
            "id": f"msg_{n:04d}", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "tool_use", "id": call, "name": "Skill", "input": {"skill": name}}],
            "usage": {"input_tokens": 10, "output_tokens": 5}}},
        {**user, "uuid": uid(3), "toolUseResult": {"success": True, "commandName": name},
         "message": {"role": "user", "content": [
             {"type": "tool_result", "tool_use_id": call, "content": f"Launching skill: {name}"}]}},
        {**user, "uuid": uid(4), "isMeta": True, "sourceToolUseID": call,
         "message": {"role": "user", "content": [
             {"type": "text", "text": f"Base directory for this skill: {skill_dir}\n\n# {name}"}]}},
    ]


@pytest.fixture(scope="module")
def shell(ui_shells, tmp_path_factory):
    """The full install, seeded, its Claude Code transcript counted: tidy-notes loaded in
    two turns, a plugin's skill in one."""
    shell = ui_shells(**kit.shell_options(tmp_path_factory))
    kit.seed(shell, projects=True)
    placed = kit.target_of(shell, "skill", "tidy-notes", "claude")
    lines = [*turn(1, "tidy-notes", str(placed)), *turn(2, "tidy-notes", str(placed)),
             *turn(3, "slides:deck", "/plugins/slides/skills/deck")]
    transcript = placed.parents[1] / "projects" / "-work" / f"{SESSION}.jsonl"
    transcript.parent.mkdir(parents=True)
    transcript.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    kit.moxi(shell, "usage", "index")
    return shell


@pytest.fixture
def page(shell, ui_contexts):
    return ui_contexts(shell).pages[0]


def shelf_row(panel, name: str, section: str = "yours"):
    return kit.shelf_row(panel.locator(f'[data-shelf-section="{section}"]'), name)


def use_of(panel, name: str):
    return shelf_row(panel, name).locator('[data-part="use"]')


def answer(shell, **over) -> dict:
    """A count of 12 loads of tidy-notes, not whole unless `over` says so."""
    days = [(dt.date(2026, 11, 21) + dt.timedelta(days=n)).isoformat() for n in range(30)]
    return {"tz": "UTC", "days": days, "sessions": [{"harness": "codex", "session": "s"}],
            "harnesses": ["claude", "codex", "opencode"],
            "rows": [{"harness": "codex", "name": "tidy-notes", "via": "listed_read",
                      "dir": str(kit.target_of(shell, "skill", "tidy-notes", "codex")),
                      "counts": [0] * 29 + [12], "loads": 12, "last_at": time.time(), "in": [0]}],
            "complete": False, "missing": [], "last_pass": time.time(), "running": False, **over}


def gap(code: str, **over) -> dict:
    return {"code": code, "harness": None, "count": None, "date": None, "note": None, "name": None,
            "dir": None, **over}


def test_the_shelf_counts_each_skills_loads_and_names_the_unused(page):
    panel = kit.open_page(page)
    expect(use_of(panel, "tidy-notes")).to_have_text(re.compile(r"^\s*2 loads in 30 days$"))
    expect(use_of(panel, "tidy-notes").locator("moxi-ui-spark")).to_be_visible()
    expect(use_of(panel, "review-diff")).to_have_text("unused in 30 days")
    expect(kit.shelf_row(panel, "code-reviewer").locator('[data-part="use"]')).to_have_count(0)
    expect(panel.locator('[data-line="use-legend"]')).to_contain_text(
        "Unused in 30 days means no harness did. A skill only ever opened by its path is drawn unused.")
    expect(panel.locator('[data-line="use-gaps"]')).to_have_text(PI_GAP)
    outside = panel.locator('[data-shelf-section="outside"]')
    expect(outside).to_contain_text("Also loaded in the last 30 days, from outside your loadout")
    expect(outside.locator("li")).to_have_text(["slides:deck 1"])
    panel.get_by_label("Sort").select_option("used")
    expect(panel.locator('[data-shelf-section="yours"] moxi-ui-row[data-shelf-row]').nth(1)).to_have_attribute(
        "name", "tidy-notes")


def test_the_unused_filter_has_an_address_and_turns_off_again(page):
    panel = kit.open_page(page)
    unused = panel.get_by_role("button", name=re.compile(r"^Unused \d+$"))
    press(unused)
    expect(page).to_have_url(re.compile(r"/m/loadout/only/unused$"))
    expect(shelf_row(panel, "review-diff")).to_be_visible()
    expect(shelf_row(panel, "tidy-notes")).to_have_count(0)
    expect(panel.locator('[data-shelf-section="outside"]')).to_have_count(0)
    # review-diff, which Pi doesn't get, and the release-checklist not placed yet, each
    # described "A skill."
    expect(panel.locator('[data-line="unused"]')).to_contain_text("2 skills no harness loaded in the last 30 days.")
    expect(panel.locator('[data-line="unused"]')).to_contain_text("16 characters together.")
    page.reload()
    expect(unused).to_have_attribute("aria-pressed", "true")
    expect(shelf_row(panel, "tidy-notes")).to_have_count(0)
    press(unused)
    expect(page).to_have_url(re.compile(r"/m/loadout/?$"))
    expect(shelf_row(panel, "tidy-notes")).to_be_visible()


@pytest.mark.parametrize("width", [1280, 760])
def test_a_count_that_comes_during_a_press_moves_no_row_and_loses_no_click(page, width):
    page.set_viewport_size({"width": width, "height": 860})
    held: list = []
    page.route(LOADS, lambda route: held.append(route))
    panel = kit.open_page(page)
    row = shelf_row(panel, "tidy-notes")
    row.scroll_into_view_if_needed()
    expect(row).to_contain_text("Not committed yet")
    before = row.bounding_box()
    page.mouse.move(before["x"] + 60, before["y"] + 20)
    page.mouse.down()
    held[0].continue_()
    expect(panel.locator('[data-line="use-legend"]')).to_be_attached()
    expect(use_of(panel, "tidy-notes")).to_have_text(re.compile(r"^\s*2 loads in 30 days$"))
    assert row.bounding_box()["y"] == before["y"]
    page.mouse.up()
    expect(panel.locator('[slot="pane"]').get_by_role("heading", name="tidy-notes")).to_be_visible()


def test_the_pane_says_how_often_and_where_it_was_counted(page):
    panel = kit.open_page(page, "item/user/skill/tidy-notes")
    use = panel.locator('[data-part="pane-use"]')
    expect(use).to_contain_text("Used 2 times in the last 30 days, in 1 session; last ")
    expect(use.get_by_role("img", name="Loads a day, last 30 days")).to_be_visible()
    expect(use).to_contain_text("Counted from Claude Code.")
    expect(use).to_contain_text("Loads in Pi are not counted.")
    panel = kit.open_page(page, "item/user/skill/review-diff")
    expect(use).to_contain_text("Not used in the last 30 days.")
    expect(use).not_to_contain_text("not counted")
    panel = kit.open_page(page, "item/user/agent/code-reviewer")
    expect(panel.locator('[slot="pane"] moxi-ui-markdown')).to_be_visible()
    expect(use).to_have_count(0)


def test_a_count_that_is_not_whole_draws_no_zero_and_says_what_it_missed(shell, page):
    found = answer(shell, missing=[gap("compressed", harness="codex", count=3),
                                   gap("unsure", harness="codex", count=2, name="review-diff")])
    page.route(LOADS, lambda route: route.fulfill(json=found))
    panel = kit.open_page(page, "only/unused")
    expect(use_of(panel, "tidy-notes")).to_contain_text("12")
    expect(use_of(panel, "review-diff")).to_have_count(0)
    expect(panel.locator('[data-action="only-unused"]')).to_have_count(0)
    expect(panel.locator('[data-line="use-gaps"]')).to_have_text(
        "3 Codex rollouts are compressed and not read. "
        "2 Codex skill reads could not be told apart: those skills show no zero. " + PI_GAP)
    expect(panel.locator('[data-line="use-legend"]')).not_to_contain_text("Unused")
    # The filter comes back with a count that can say what went unused.
    found.update(complete=True, missing=[gap("unsure", harness="codex", count=2, name="review-diff")])
    page.reload()
    expect(panel.locator('[data-action="only-unused"]')).to_have_attribute("aria-pressed", "true")
    expect(shelf_row(panel, "release-checklist")).to_be_visible()
    expect(shelf_row(panel, "review-diff")).to_have_count(0)


def test_a_skill_placed_for_pi_is_never_called_unused_though_usage_has_a_lane_for_pi(page):
    with page.expect_response("**/m/usage/api/status*") as status:
        panel = kit.open_page(page)
    assert "pi" in {lane["harness"] for lane in status.value.json()["lanes"]}
    expect(use_of(panel, "review-diff")).to_have_text("unused in 30 days")
    expect(shelf_row(panel, "write-changelog")).to_be_visible()
    expect(use_of(panel, "write-changelog")).to_have_count(0)
    panel = kit.open_page(page, "item/user/skill/write-changelog")
    use = panel.locator('[data-part="pane-use"]')
    expect(use.locator("p")).to_have_text(["Loads in Pi are not counted."])


def test_codexs_own_skills_are_listed_with_those_from_outside(shell, page):
    own = kit.target_of(shell, "skill", "tidy-notes", "codex").parent / ".system" / "imagegen"
    own.mkdir(parents=True)
    (own / "SKILL.md").write_text("---\nname: imagegen\ndescription: Draw.\n---\n", encoding="utf-8")
    assert [one["name"] for one in kit.status(shell)["codex_skills"]] == ["imagegen"]
    row = {**answer(shell)["rows"][0], "name": "imagegen", "dir": str(own)}
    page.route(LOADS, lambda route: route.fulfill(json=answer(shell, rows=[row])))
    panel = kit.open_page(page)
    expect(panel.locator('[data-shelf-section="outside"] li')).to_have_text(["imagegen 12"])


def test_an_old_count_asks_usage_for_one_pass(shell, page):
    asked: list[str] = []
    found = answer(shell, missing=[gap("old")], last_pass=time.time() - 3600)

    def start(route) -> None:
        asked.append(route.request.method)
        found.update(running=True, missing=[gap("unread"), gap("old")])
        route.fulfill(json={"started": True, "running": True})

    page.route(LOADS, lambda route: route.fulfill(json=found))
    page.route(PASS, start)
    panel = kit.open_page(page)
    expect(panel.locator('[data-line="use-gaps"]')).to_have_text("Still reading transcripts. " + PI_GAP)
    expect(use_of(panel, "tidy-notes")).to_contain_text("12")
    # The pass stopped short: the same count is old still, and is not asked about again.
    found.update(running=False)
    with page.expect_response(LOADS):
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(panel.locator('[data-line="use-gaps"]')).to_contain_text("did not finish. Last counted ")
    assert asked == ["POST"]


def test_no_index_draws_only_usages_note_and_asks_for_no_pass(shell, page):
    asked: list[str] = []
    note = "there is no index yet; run `moxi usage index` to build it"
    found = answer(shell, rows=[], sessions=[], last_pass=None, missing=[gap("index", note=note), gap("old")])
    page.route(LOADS, lambda route: route.fulfill(json=found))
    page.on("request", lambda request: asked.append(request.url))
    panel = kit.open_page(page, "only/unused")
    expect(panel.locator('[data-line="use-gaps"]')).to_have_text(
        "Skill use is not counted: there is no index yet; run moxi usage index to build it.")
    expect(page).to_have_url(re.compile(r"/m/loadout/?$"))
    expect(shelf_row(panel, "tidy-notes")).to_be_visible()
    expect(panel.locator('[data-part="use"], [data-action="only-unused"], [data-line="use-legend"]')).to_have_count(0)
    expect(panel.get_by_label("Sort").locator("option")).to_have_count(2)
    assert not [url for url in asked if url.endswith("/api/pass")]


@pytest.mark.parametrize(("width", "colour"), [
    (1280, "light"), (1280, "dark"), (390, "light"), (390, "dark"),
])
def test_use_fits_the_desk_and_the_phone_width_in_both_schemes(page, width, colour):
    page.set_viewport_size({"width": width, "height": 860})
    page.emulate_media(color_scheme=colour)
    panel = kit.open_page(page)
    use_of(panel, "tidy-notes").scroll_into_view_if_needed()
    expect(use_of(panel, "tidy-notes")).to_be_in_viewport(ratio=1)
    expect(use_of(panel, "review-diff")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    press(shelf_row(panel, "tidy-notes"))
    expect(panel.locator('[data-part="pane-use"] moxi-ui-spark')).to_be_visible()
    # Beside the open pane the tools wrap inside the narrowed shelf.
    assert panel.locator(".tools").evaluate("tools => tools.scrollWidth <= tools.clientWidth")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
