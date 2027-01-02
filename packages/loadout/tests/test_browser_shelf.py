"""The Loadout shelf, reading pane and desk acts in a real browser.

Each check starts the real shell and page servers against a seeded, fenced home
(`page_kit`): what needs you and the folder's lines, the shelf's notes, lens and filters,
the reading pane and its pop-out, Add with the folder's unlisted files, the confirm sheets
and Esc's order, a kept line and Dismiss, Copy your edit in the needs row and the lane,
Move in, every address the page writes and the retired ones, and every control off while a
job runs.
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import loadout_kit
import page_kit as kit
from moxi_loadout import copyback
import pytest
from playwright.sync_api import expect

press = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed").press

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="loadout's page is checked in a browser on Linux; "
                                        "Windows and macOS runs are owed")]


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory) -> dict:
    return kit.shell_options(tmp_path_factory)


@pytest.fixture
def world(ui_shells, ui_shell_options, ui_contexts):
    shell = ui_shells(**ui_shell_options)
    loadout_dir = kit.seed(shell, projects=True)
    page = ui_contexts(shell).pages[0]
    yield SimpleNamespace(shell=shell, page=page, dir=loadout_dir,
                          home=Path(shell.env["HOME"]))
    shell.stop()


def written_under_home(shell) -> None:
    """Every harness file loadout names, its placements and the global files, lies under
    the shell's home."""
    home = Path(shell.env["HOME"]).resolve()
    paths = [Path(row["target"]) for row in kit.status(shell)["rows"] if row["target"]]
    shown = json.loads(kit.moxi(shell, "loadout", "global", "show", "--json").stdout)
    paths += [Path(f["file"]) for f in shown["files"]]
    assert paths
    for path in paths:
        assert path.is_relative_to(home) or path.resolve().is_relative_to(home), path


def test_shelf_leads_with_needs_and_groups_every_source(world):
    panel = kit.open_page(world.page)
    needs = panel.locator('[data-group="placed"]')
    expect(needs).to_contain_text("What needs you")
    expect(needs.locator('[data-line="verdict"]')).to_have_text(re.compile(r"^\d+ placements need you$"))
    expect(needs.locator('[data-line="others"]')).to_have_text(
        re.compile(r"^The other \d+ are placed as you chose$"))
    expect(needs.locator('[data-line="counts"]')).to_have_count(0)
    expect(needs.locator(".prob")).to_have_count(3)
    # Codex runs a hook only once the person has trusted it there.
    hook = needs.locator('.prob[data-word="holds partly"]')
    expect(hook.locator('[data-line="sentence"]')).to_have_text(
        "The hook guard-rm is in place and holds only partly")
    expect(hook.locator('[data-line="fix"]')).to_contain_text("type /hooks and trust it there")
    expect(panel.get_by_role("heading", name="Yours")).to_be_visible()
    expect(panel.get_by_role("heading", name=re.compile("Held by projects"))).to_be_visible()
    expect(kit.shelf_row(panel, "tidy-notes")).to_contain_text("A skill.")
    expect(kit.shelf_row(panel, "tidy-notes")).to_contain_text("Not committed yet")
    expect(panel.get_by_role("button", name=re.compile("Global instructions"))).to_be_visible()
    # A note only where a harness doesn't get the item, by why.
    expect(kit.shelf_row(panel, "write-changelog")).to_contain_text("Off for Codex")
    expect(kit.shelf_row(panel, "review-diff")).to_contain_text("Claude Code and Codex only")
    expect(kit.shelf_row(panel, "write-changelog")).not_to_contain_text("Not read by")


def test_an_item_that_holds_partly_says_so_and_what_mends_it(world):
    manifest = world.dir / "loadout.toml"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace(
        '["git-reads"]', '["git-reads", "no-push"]', 1)
        + '\n[permissions.no-push]\nallow = [{ shell = ["git", "log"] }]\n'
          'deny = [{ shell = ["git", "push"] }]\n'
          'harnesses = ["opencode"]\n', encoding="utf-8")
    # The user's own: a rule in `bash`, so loadout doesn't move it, and a laxer one after it.
    path = kit.target_of(world.shell, "permissions", "git-reads", "opencode")
    config = json.loads(path.read_text(encoding="utf-8"))
    config["permission"]["bash"]["mine"] = "deny"
    config["permission"]["b*"] = "allow"
    path.write_text(json.dumps(config), encoding="utf-8")
    kit.moxi(world.shell, "loadout", "install", "--user", check=False)
    panel = kit.open_page(world.page)
    problem = panel.locator('[data-group="placed"] .prob[data-word="holds partly"]').filter(
        has_text="no-push")
    expect(problem.locator('[data-line="sentence"]')).to_have_text(
        "The permission rule no-push is in place and holds only partly")
    expect(problem.locator('[data-line="fix"]')).to_contain_text("move yours above it")
    expect(problem.get_by_role("button")).to_have_count(0)
    expect(kit.shelf_row(panel, "no-push")).to_contain_text("Holds only partly for OpenCode")
    # A kind Pi doesn't take: the shelf says who doesn't get it, and no reason.
    expect(kit.shelf_row(panel, "code-reviewer")).to_contain_text("Not for Pi")
    press(kit.shelf_row(panel, "no-push"))
    line = panel.locator('[data-part="opened"] [data-harness="opencode"]')
    expect(line.locator('[data-line="word"]')).to_have_text("holds partly")
    expect(line.locator('[data-line="why"]')).to_contain_text("doesn't hold in full")
    # Its allow, in place there too, doesn't speak for it in the lane either.
    expect(panel.locator('[data-lane="opencode"]')).to_contain_text("partly")
    expect(panel.locator('[data-lane="opencode"]')).to_contain_text("doesn't hold in full")


def test_lens_find_and_claude_only_shape_the_shelf(world):
    panel = kit.open_page(world.page)
    panel.get_by_label("Show").select_option("codex")
    expect(panel.locator(".legend")).to_have_text(
        re.compile(r"Codex gets \d+ of your \d+ skills\. Dimmed items are not given to it\."))
    expect(kit.shelf_row(panel, "write-changelog")).to_have_class(re.compile("dimmed"))
    panel.get_by_label("Find").fill("tidy")
    expect(panel.locator("moxi-ui-row[data-shelf-row]")).to_have_count(2)  # Global, then tidy-notes.
    panel.get_by_label("Find").fill("")
    press(panel.get_by_role("button", name=re.compile("Claude only")))
    expect(panel.locator("moxi-ui-row[data-shelf-row]")).to_have_count(1)  # Global stays first.
    expect(panel.locator(".empty-shelf")).to_have_text("No items match.")


def test_a_lens_route_opens_with_its_harness_chosen_in_show(world):
    for route, value, word in (("show/codex", "codex", "Show: what Codex gets"),
                               ("show/codex/only/claude", "codex", "Show: what Codex gets"),
                               ("", "", "Show: all")):
        panel = kit.open_page(world.page, route)
        expect(panel.locator(".legend")).to_have_count(1 if value else 0)
        select = panel.get_by_label("Show")
        expect(select).to_have_value(value)
        assert select.evaluate("s => s.selectedOptions[0].textContent") == word


def test_item_opens_in_the_reading_pane_with_lanes_tabs_and_document(world):
    panel = kit.open_page(world.page)
    press(kit.shelf_row(panel, "code-reviewer"))
    frame = panel.locator("moxi-ui-frame")
    expect(frame).to_have_attribute("open", "")
    pane = panel.locator('[slot="pane"]')
    expect(pane.get_by_role("heading", name="code-reviewer")).to_be_visible()
    expect(pane).to_contain_text("When agents load it")
    expect(pane.locator(".lane")).to_have_count(4)
    expect(pane.get_by_role("tab", name="Codex")).to_be_visible()
    pane.get_by_role("tab", name="Codex").click()
    expect(world.page).to_have_url(re.compile(r"/m/loadout/item/user/agent/code-reviewer/as/codex$"))
    # Codex's form is TOML, shown as it is.
    expect(pane.locator('.reader pre[data-syntax="toml"]')).to_contain_text("# generated by moxi loadout from ")
    expect(pane.locator(".reader moxi-ui-markdown")).to_have_count(0)
    pane.get_by_role("tab", name="Claude Code").click()
    expect(pane.locator(".reader moxi-ui-markdown")).to_be_visible()
    pane.get_by_role("button", name="Close").click()
    expect(frame).not_to_have_attribute("open", "")


def test_global_and_project_routes_survive_a_reload(world):
    panel = kit.open_page(world.page, "global/as/codex")
    pane = panel.locator('[slot="pane"]')
    expect(pane.get_by_role("heading", name="global", exact=True)).to_be_visible()
    expect(pane.get_by_role("tab", name="Codex")).to_be_visible()
    world.page.reload()
    expect(panel.locator("moxi-ui-frame")).to_have_attribute("open", "")

    panel = kit.open_page(world.page, "project/atlas-api")
    expect(panel.locator('[data-part="filter"]')).to_contain_text(
        "what sessions in ~/code/atlas-api load")
    expect(panel.get_by_role("heading", name=re.compile("Held by projects"))).to_be_visible()
    expect(panel.locator('[data-group="folder"]')).to_have_count(0)


def test_pop_out_route_is_the_reading_pane_without_acts(world):
    world.page.goto("/w/loadout/item/user/skill/tidy-notes")
    panel = world.page.locator("#moxi-panel > moxi-loadout-page")
    pane = panel.locator('[slot="pane"]')
    expect(pane.get_by_role("heading", name="tidy-notes")).to_be_visible()
    expect(panel.locator("moxi-ui-frame")).to_have_attribute("windowed", "")
    expect(pane.get_by_role("button", name="Pop out")).to_have_count(0)
    expect(pane.locator('[data-action="turn-off"], [data-action="remove"]')).to_have_count(0)


def test_pop_out_shows_why_grok_still_reads_a_disabled_agent(world):
    with_disabled_grok_agent(world)
    world.page.goto("/w/loadout/item/user/agent/agent-denier")
    pane = world.page.locator('moxi-loadout-page [slot="pane"]')
    lane = pane.locator('[data-lane="grok"]')
    borrowed_path = str(world.home / ".claude" / "agents" / "agent-denier.md")
    borrowing = f"Grok still reads the raw Claude agent at {borrowed_path}"
    expect(lane).to_contain_text(borrowing)
    expect(lane).to_contain_text('"agent-denier" = false under [subagents.toggle]')
    expect(pane.locator('[data-part="opened"]')).to_have_count(0)
    expect(pane.get_by_text(borrowing)).to_have_count(1)
    expect(pane).not_to_contain_text("disabled. ")


def test_add_opens_in_the_pane_and_lists_unlisted_files_first(world):
    panel = kit.open_page(world.page)
    press(panel.get_by_role("button", name="Add…"))
    pane = panel.locator('[slot="pane"]')
    expect(pane.get_by_role("heading", name="Add to loadout")).to_be_visible()
    chips = pane.locator('[data-part="unlisted"]')
    expect(pane.get_by_role("heading", name="In your folder, not listed")).to_be_visible()
    expect(chips.locator("button")).to_have_count(1)
    expect(chips.locator('[data-unlisted="skill/bump-version"]')).to_contain_text("bump-version")
    # The name field is one step down, under the files.
    chips_box = chips.bounding_box()
    name_box = pane.get_by_label("Name").bounding_box()
    assert chips_box is not None and name_box is not None
    assert name_box["y"] > chips_box["y"] + chips_box["height"]
    expect(pane.get_by_label("Kind")).to_be_visible()
    # A chip opens Add on that file, with the section picker.
    chips.locator('[data-unlisted="skill/bump-version"]').click()
    expect(world.page).to_have_url(re.compile(r"/m/loadout/add/skill/bump-version$"))
    expect(pane.get_by_role("heading", name="List bump-version")).to_be_visible()
    expect(pane.get_by_label("Add to")).to_be_visible()
    expect(pane.get_by_label("For")).to_have_value("")


def test_list_it_on_an_unlisted_file_opens_add_prefilled_and_lists_it(world):
    panel = kit.open_page(world.page)
    line = panel.locator('[data-group="folder"] [data-unlisted="skill/bump-version"]')
    expect(line).to_contain_text("in your folder, in no section")
    press(line.get_by_role("button", name="List it…"))
    pane = panel.locator('[slot="pane"]')
    expect(pane.get_by_role("heading", name="List bump-version")).to_be_visible()
    expect(pane.get_by_label("Add to")).to_have_value("")
    pane.get_by_role("button", name="Add and place").click()
    expect(panel.locator('[data-group="folder"] [data-unlisted]')).to_have_count(0, timeout=70_000)
    assert '"bump-version"' in (world.dir / "loadout.toml").read_text(encoding="utf-8")


def test_replace_remove_and_global_off_use_the_shared_confirm_sheet(world):
    panel = kit.open_page(world.page)
    press(panel.locator('[data-group="placed"] [data-action="replace"]'))
    sheet = world.page.locator("body > moxi-ui-confirm")
    expect(sheet).to_contain_text("Put loadout's version of code-reviewer back for Codex?")
    expect(world.page).to_have_url(re.compile(r"/m/loadout/?$"))
    sheet.get_by_role("button", name="Cancel").click()

    press(kit.shelf_row(panel, "tidy-notes"))
    panel.locator('[slot="pane"]').get_by_role("button", name=re.compile(r"^Remove")).click()
    expect(world.page.locator("body > moxi-ui-confirm")).to_contain_text("Remove")
    world.page.locator("body > moxi-ui-confirm").get_by_role("button", name="Cancel").click()

    panel = kit.open_page(world.page, "global")
    press(panel.locator('[slot="pane"]').get_by_role("button", name="Turn off", exact=True))
    expect(world.page.locator("body > moxi-ui-confirm")).to_contain_text("Turn off")
    world.page.locator("body > moxi-ui-confirm").get_by_role("button", name="Cancel").click()


@pytest.mark.parametrize(("width", "colour"), [
    (1280, "light"), (760, "dark"), (390, "light"), (390, "dark"),
])
def test_wide_small_desk_and_phone_width_have_no_horizontal_spill(world, width, colour):
    world.page.set_viewport_size({"width": width, "height": 860})
    world.page.emulate_media(color_scheme=colour)
    panel = kit.open_page(world.page)
    press(kit.shelf_row(panel, "tidy-notes"))
    expect(panel.locator('[slot="pane"]')).to_be_visible()
    assert world.page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if width <= 720:
        expect(panel.locator(".shelf-list")).not_to_be_visible()
        expect(panel.locator("moxi-ui-frame").get_by_role("button", name="‹ Loadout")).to_be_visible()
        expect(panel.locator(".sort")).not_to_be_visible()
    else:
        expect(panel.locator(".shelf-list")).to_be_visible()


def test_turn_off_runs_as_a_page_job_and_refreshes_the_lane(world):
    panel = kit.open_page(world.page)
    press(kit.shelf_row(panel, "tidy-notes"))
    pane = panel.locator('[slot="pane"]')
    lane = pane.locator('[data-part="opened"] .r[data-harness="codex"]')
    lane.get_by_role("button", name="Turn off").click()
    toast = world.page.locator("moxi-ui-toasts")
    expect(toast.get_by_role("button", name="Undo")).to_be_visible()
    expect(toast.locator(".said")).to_have_text(
        "moxi loadout disable skill:tidy-notes@codex --user: done")
    expect(lane.get_by_role("button", name="Turn on")).to_be_visible(timeout=70_000)
    manifest = (world.dir / "loadout.toml").read_text(encoding="utf-8")
    assert "skill:tidy-notes@codex" in manifest


JOB = "**/m/loadout/api/job?*"


def test_the_facts_line_says_when_the_item_changed_and_a_hook_shows_what_it_writes(world):
    panel = kit.open_page(world.page, "item/user/skill/tidy-notes")
    pane = panel.locator('[slot="pane"]')
    expect(pane.locator('[data-line="facts"]')).to_have_text(re.compile(r"^Yours\. Changed .+\. \d+ description"))
    panel = kit.open_page(world.page, "item/user/hook/guard-rm")
    pane = panel.locator('[slot="pane"]')
    what = pane.locator('[data-part="what"]')
    expect(what).to_contain_text("PreToolUse")
    expect(what).to_contain_text("python3 ~/my-loadout/hooks/guard_rm.py")
    # Its source is an entry in loadout.toml, not the file: no document, no manifest commits.
    expect(pane.locator("moxi-ui-markdown")).to_have_count(0)
    expect(pane.locator(".changes")).to_have_count(0)
    expect(pane).not_to_contain_text("[user]")
    expect(kit.shelf_row(panel, "guard-rm")).not_to_contain_text("Not committed yet")


def test_the_pop_out_shows_an_agents_and_the_globals_forms_side_by_side(world):
    world.page.goto("/w/loadout/item/user/agent/code-reviewer")
    panel = world.page.locator("#moxi-panel > moxi-loadout-page")
    side = panel.locator('[slot="pane"] [data-part="side-by-side"]')
    expect(side.locator("[data-form]")).to_have_count(4)
    expect(side.locator('[data-form="codex"]')).to_contain_text("Codex")
    expect(panel.locator('[slot="pane"] moxi-ui-tabs')).to_have_count(0)
    boxes = [side.locator(f'[data-form="{harness}"]').bounding_box() for harness in ("claude", "codex")]
    assert boxes[0] is not None and boxes[1] is not None
    assert boxes[1]["x"] > boxes[0]["x"] and abs(boxes[1]["y"] - boxes[0]["y"]) < 2
    # Codex's TOML form is shown as it is, its header comment no heading; the others render.
    codex = side.locator('[data-form="codex"]')
    expect(codex.locator('pre[data-syntax="toml"]')).to_contain_text("# generated by moxi loadout from ")
    expect(codex.locator("moxi-ui-markdown")).to_have_count(0)
    expect(side.locator('[data-form="claude"] moxi-ui-markdown')).to_be_visible()
    expect(side.locator("h1")).to_have_count(0)

    world.page.goto("/w/loadout/global")
    side = panel.locator('[slot="pane"] [data-part="side-by-side"]')
    expect(side.locator("[data-form]")).to_have_count(4)
    # A skill keeps Read it as in the window.
    world.page.goto("/w/loadout/item/user/skill/tidy-notes")
    expect(panel.locator('[slot="pane"] moxi-ui-tabs')).to_be_visible()
    expect(panel.locator('[slot="pane"] [data-part="side-by-side"]')).to_have_count(0)


def test_settings_in_the_header_opens_settings(world):
    panel = kit.open_page(world.page, "item/user/skill/tidy-notes")
    link = panel.locator('[data-part="header"] [data-action="settings"]')
    expect(link).to_have_attribute("href", "/m/ui/settings/loadout")
    press(link)
    expect(world.page).to_have_url(re.compile(r"/m/ui/settings/loadout$"))


def test_a_kept_line_stays_until_dismissed_and_never_takes_the_copy(world):
    panel = kit.open_page(world.page)
    press(panel.locator('[data-group="placed"] [data-action="replace"]'))
    sheet = world.page.locator("body > moxi-ui-confirm")
    sheet.get_by_role("button", name="Replace").click()
    kept = panel.locator('[data-part="kept"] .kept-line')
    expect(kept).to_have_count(1, timeout=70_000)
    expect(kept.locator('[data-line="kept"]')).to_have_text(re.compile(
        r"^Your edit to ~/.+/codex/code-reviewer\.toml is kept at ~/.+/displaced/.+/code-reviewer\.toml\s*$"))
    back = kept.locator('[data-line="back"]').inner_text()
    assert "displaced" in back
    expect(kept.get_by_role("button", name="Copy")).to_be_visible()
    # The line under the act no longer lists what was kept.
    expect(panel.locator('[data-part="job"] [data-line="kept"]')).to_have_count(0)
    # The item's lane for that harness shows the same line.
    panel = kit.open_page(world.page, "item/user/agent/code-reviewer")
    lane = panel.locator('[slot="pane"] .lane[data-lane="codex"]')
    expect(lane.locator(".kept-line")).to_have_count(1)
    expect(panel.locator('[slot="pane"] .lane[data-lane="claude"] .kept-line')).to_have_count(0)
    copy = Path(lane.locator(".kept-line").get_attribute("data-kept"))
    assert copy.exists() and str(copy) in back
    # Another act leaves it; a reload leaves it; Dismiss takes the line and leaves the copy.
    world.page.reload()
    kept = panel.locator('.shelf-list [data-part="kept"] .kept-line')
    expect(kept).to_have_count(1)
    press(kept.get_by_role("button", name="Dismiss"))
    expect(kept).to_have_count(0)
    world.page.reload()
    expect(panel.locator(".shelf-list")).to_be_visible()
    expect(panel.locator('[data-part="kept"]')).to_have_count(0)
    assert copy.exists()


def test_another_harnesss_agent_says_why_it_cant_move_in(world):
    loadout_kit.agent(world.home / ".codex" / "agents" / "loose-agent.md", "loose-agent")
    panel = kit.open_page(world.page)
    press(kit.shelf_row(panel.locator('[data-shelf-section="strays"]'), "loose-agent"))
    pane = panel.locator('[slot="pane"]')
    expect(pane.locator('[data-line="not-taken"]')).to_contain_text("its limits would be lost")
    expect(pane.get_by_role("button", name="Move into your loadout…")).to_have_count(0)


def test_move_in_lists_a_stray_for_every_harness(world):
    stray = world.home / ".claude" / "skills" / "loose-end"
    stray.mkdir(parents=True)
    (stray / "SKILL.md").write_text("---\nname: loose-end\ndescription: Loose.\n---\nBody.\n",
                                    encoding="utf-8")
    panel = kit.open_page(world.page)
    section = panel.locator('[data-shelf-section="strays"]')
    expect(section).to_contain_text("Loaded, but not in your loadout")
    press(kit.shelf_row(section, "loose-end"))
    expect(world.page).to_have_url(re.compile(r"/m/loadout/stray/claude/loose-end$"))
    pane = panel.locator('[slot="pane"]')
    pane.get_by_role("button", name="Move into your loadout…").click()
    sheet = world.page.locator("body > moxi-ui-confirm")
    expect(sheet).to_contain_text("It will be listed for every harness.")
    sheet.get_by_role("button", name="Move in").click()
    expect(panel.locator('[data-shelf-section="strays"]')).to_have_count(0, timeout=70_000)
    expect(kit.shelf_row(panel.locator('[data-shelf-section="yours"]'), "loose-end")).to_be_visible()
    manifest = (world.dir / "loadout.toml").read_text(encoding="utf-8")
    assert '"loose-end"' in manifest
    assert "loose-end@" not in manifest


def test_esc_closes_the_dialog_first_then_the_pane(world):
    panel = kit.open_page(world.page)
    press(kit.shelf_row(panel, "tidy-notes"))
    frame = panel.locator("moxi-ui-frame")
    expect(frame).to_have_attribute("open", "")
    panel.locator('[slot="pane"]').get_by_role("button", name=re.compile(r"^Remove")).click()
    sheet = world.page.locator("body > moxi-ui-confirm")
    expect(sheet.get_by_role("button", name="Cancel")).to_be_visible()
    world.page.keyboard.press("Escape")
    expect(sheet).to_have_count(0)
    expect(frame).to_have_attribute("open", "")
    world.page.keyboard.press("Escape")
    expect(frame).not_to_have_attribute("open", "")


def test_every_address_the_page_writes_loads_again_and_the_retired_ones_still_open(world):
    page = world.page

    def written() -> str:
        return page.evaluate("location.pathname")

    for route, shown in (("item/user/agent/code-reviewer/as/codex", '[slot="pane"] h2'),
                         ("show/codex/only/claude", ".legend"),
                         ("global", '[slot="pane"] h2'),
                         ("add", '[slot="pane"] [data-part="unlisted"]'),
                         ("add/skill/bump-version", '[slot="pane"] [data-line="add-to"]'),
                         ("project/atlas-api", '[data-part="filter"]')):
        panel = kit.open_page(page, route)
        expect(panel.locator(shown).first).to_be_visible()
        assert written() == f"/m/loadout/{route}"
        page.reload()
        expect(panel.locator(shown).first).to_be_visible()
        assert written() == f"/m/loadout/{route}"
    # `replace/<section>/<id>` opens the item that id names, and no dialog.
    panel = kit.open_page(page, "replace/user/agent:code-reviewer@codex")
    expect(panel.locator('[slot="pane"]').get_by_role("heading", name="code-reviewer")).to_be_visible()
    expect(page.locator("body > moxi-ui-confirm")).to_have_count(0)
    expect(page).to_have_url(re.compile(r"/m/loadout/item/user/agent/code-reviewer$"))
    # `kind/<section>/<kind>` opens the shelf at that section's heading, with nothing open.
    page.set_viewport_size({"width": 1280, "height": 400})
    panel = kit.open_page(page, "kind/atlas-api/skill")
    heading = panel.locator('[data-shelf-section="project:atlas-api"] .moxi-group')
    expect(heading).to_be_in_viewport()
    expect(panel.locator("moxi-ui-frame")).not_to_have_attribute("open", "")
    expect(page).to_have_url(re.compile(r"/m/loadout/?$"))


def test_every_control_is_off_while_a_job_runs_and_after_a_reload(world):
    page = world.page
    held = {"job": "held", "argv": ["install"], "state": "running", "exit": None,
            "outcome": None, "lines": []}
    page.route(JOB, lambda route: route.fulfill(json=held))
    panel = kit.open_page(page, "item/user/skill/tidy-notes")
    press(panel.locator('[data-group="placed"] [data-action="install"]').first)
    expect(panel.locator('[data-part="job"] [data-line="job"]').first).to_contain_text(": running")
    controls = panel.locator('[data-action="install"], [data-action="turn-off"], [data-action="turn-on"], '
                             '[data-action="remove"]')
    expect(panel.locator('[slot="pane"] [data-action="remove"]')).to_be_visible()
    assert controls.count() >= 3
    for at in range(controls.count()):
        expect(controls.nth(at)).to_be_disabled()
    page.reload()
    panel = kit.open_page(page, "item/user/skill/tidy-notes")
    expect(panel.locator('[slot="pane"] [data-action="remove"]')).to_be_visible()
    expect(panel.locator('[data-part="job"] [data-line="job"]').first).to_contain_text(": running")
    for at in range(controls.count()):
        expect(controls.nth(at)).to_be_disabled()
    page.unroute(JOB)
    expect(panel.locator('[data-part="job"] [data-line="job"]').first).not_to_contain_text(
        ": running", timeout=60_000)
    for at in range(controls.count()):
        expect(controls.nth(at)).to_be_enabled()


def needs_problem(panel, sentence: str):
    return panel.locator('[data-group="placed"] .prob').filter(has_text=sentence)


def test_copy_your_edit_copies_an_edited_copy_back_and_keeps_what_it_wrote_over(world):
    # Skills are copied on this machine; Codex's copy of review-diff is edited there.
    kit.moxi(world.shell, "config", "set", "moxi", "skills.form", "copy")
    kit.moxi(world.shell, "loadout", "install", check=False)
    target = kit.target_of(world.shell, "skill", "review-diff", "codex")
    assert target.is_dir() and not target.is_symlink()
    source = world.dir / "skills" / "review-diff" / "SKILL.md"
    was = source.read_bytes()
    with (target / "SKILL.md").open("a", encoding="utf-8") as fh:
        fh.write("Read the whole diff first.\n")
    edited = (target / "SKILL.md").read_bytes()
    panel = kit.open_page(world.page)
    changed = needs_problem(panel, "The skill review-diff was changed by hand")
    expect(changed.locator('[data-line="where"]')).to_have_text(
        "Your items · Codex · skills are copied on this machine, and Codex's copy was edited")
    expect(changed.locator('[data-line="fix"]')).to_have_text(
        "Copy your edit into the folder to keep it, or put the folder's version back")
    expect(changed.locator('[data-action="replace"]')).to_be_visible()
    # The act is on that problem alone, beside its Replace.
    expect(panel.locator('[data-group="placed"] [data-action="copy-back"]')).to_have_count(1)
    act = changed.locator('[data-action="copy-back"]')
    expect(act).to_have_text("Copy your edit into the folder")
    press(act)
    expect(world.page.locator("moxi-ui-toasts .said")).to_have_text(
        "moxi loadout copy-back skill:review-diff@codex --user: done", timeout=70_000)
    assert source.read_bytes() == edited
    [copy] = [p for p in kit.displaced(world.home, "SKILL.md") if p.parent.name == copyback.KEPT_UNDER]
    assert copy.read_bytes() == was
    kept = panel.locator('[data-part="kept"] .kept-line')
    expect(kept.locator('[data-line="kept"]')).to_have_text(
        "~/my-loadout/skills/review-diff/SKILL.md as it was is kept at "
        f"~/{copy.relative_to(world.home).as_posix()}", timeout=70_000)
    expect(kept.locator('[data-line="back"]')).to_contain_text("cp ")
    # The row is no longer changed: out of date, and Install places it again.
    expect(needs_problem(panel, "The skill review-diff is out of date")).to_be_visible()
    expect(panel.locator('[data-action="copy-back"]')).to_have_count(0)
    assert (target / "SKILL.md").read_bytes() == edited
    written_under_home(world.shell)


def save_over_the_link(world) -> None:
    target = kit.target_of(world.shell, "agent", "code-reviewer", "claude")
    text = target.read_text(encoding="utf-8")
    target.unlink()
    target.write_text(text + "Answer briefly.\n", encoding="utf-8")


def test_copy_your_edit_is_on_an_edited_copys_problem_and_no_other(world):
    panel = kit.open_page(world.page)
    expect(needs_problem(panel, "The agent code-reviewer was changed by hand")).to_be_visible()
    expect(panel.locator('[data-action="copy-back"]')).to_have_count(0)
    # A file saved over loadout's link offers it, on its problem alone.
    save_over_the_link(world)
    panel = kit.open_page(world.page)
    saved = needs_problem(panel, "The agent code-reviewer was changed by hand").filter(
        has_text="a file now stands where loadout's link was")
    expect(saved.locator('[data-action="copy-back"]')).to_have_count(1)
    expect(panel.locator('[data-group="placed"] [data-action="copy-back"]')).to_have_count(1)


def test_copy_your_edit_sits_in_the_edited_lane_beside_replace_and_runs_there(world):
    save_over_the_link(world)
    panel = kit.open_page(world.page, "item/user/agent/code-reviewer")
    opened = panel.locator('[slot="pane"] [data-part="opened"]')
    lane = opened.locator('.r[data-harness="claude"]')
    expect(lane.locator('[data-action="copy-back"]')).to_have_text("Copy your edit into the folder")
    expect(lane.locator('[data-action="replace"]')).to_be_visible()
    expect(opened.locator('[data-action="copy-back"]')).to_have_count(1)
    press(lane.locator('[data-action="copy-back"]'))
    expect(world.page.locator("moxi-ui-toasts .said")).to_have_text(
        "moxi loadout copy-back agent:code-reviewer@claude --user: done", timeout=70_000)
    assert (world.dir / "agents" / "code-reviewer.md").read_text(encoding="utf-8").endswith(
        "Answer briefly.\n")


def test_the_pop_out_offers_no_copy_your_edit(world):
    save_over_the_link(world)
    world.page.goto("/w/loadout/item/user/agent/code-reviewer")
    windowed = world.page.locator("#moxi-panel > moxi-loadout-page")
    expect(windowed.locator('[slot="pane"]').get_by_role("heading", name="code-reviewer", exact=True)).to_be_visible()
    expect(windowed.locator('[slot="pane"] [data-action="copy-back"]')).to_have_count(0)


# -- the page on the kit ----------------------------------------------------------------------

#: A skill listed in Your items whose name and description are long, so its cells wrap; it
#: is not placed, so its problem line is long too.
LONG = "a-skill-whose-name-runs-on-and-on-past-what-any-column-of-the-shelf-could-hold"
LONG_DOES = ("Reads every note in the folder, the ones under drafts and archive included, and "
             "rewrites each heading so the table of contents lines up with what the pages say.")
#: A skill file in the folder that no section lists, its name long.
UNLISTED = "an-unlisted-skill-in-the-folder-with-a-name-that-wraps-on-every-width-there-is"


def with_long_names(world) -> None:
    """The long-named skill listed for the user, and the long-named file no section lists."""
    for name, does in ((LONG, LONG_DOES), (UNLISTED, "Unlisted.")):
        (world.dir / "skills" / name).mkdir(parents=True)
        (world.dir / "skills" / name / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: {does}\n---\nBody.\n", encoding="utf-8")
    manifest = world.dir / "loadout.toml"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace(
        '"release-checklist"]', f'"release-checklist", "{LONG}"]', 1), encoding="utf-8")


def with_a_limited_agent(world) -> None:
    """An agent that may only read, placed for the user: what Codex can't take away from it
    and what a project can add to it in OpenCode are the longest reasons the page shows."""
    (world.dir / "agents" / "site-reader.md").write_text(
        "---\nname: site-reader\ndescription: Reads the site.\ntools: Read, Grep, Glob\n"
        "permissionMode: plan\nhooks:\n  PreToolUse:\n    - matcher: Read\n"
        "      hooks:\n        - type: command\n          command: 'true'\n---\n"
        "You read.\n", encoding="utf-8")
    kit.moxi(world.shell, "loadout", "add", "agent", "site-reader", "--user", check=False)
    states = {row["harness"]: row["state"] for row in kit.status(world.shell)["rows"]
              if (row["scope"], row["kind"], row["name"]) == ("user", "agent", "site-reader")}
    assert (states["codex"], states["opencode"]) == ("partly", "partly"), states


def focused_row(panel) -> str | None:
    """The name of the shelf row that has the focus, if a row has it."""
    return panel.evaluate("""(page) => {
      const row = page.shadowRoot.activeElement;
      return row?.matches("moxi-ui-row[data-shelf-row]") ? row.getAttribute("name") : null;
    }""")


def test_the_page_stands_in_the_kits_frame_with_its_header_and_a_table_per_section(world):
    panel = kit.open_page(world.page)
    page = panel.locator(".shelf-list.moxi-page")
    assert page.evaluate("(el) => el.getBoundingClientRect().width") <= 1200
    header = page.locator("header.moxi-header")
    expect(header.get_by_role("heading", level=1)).to_have_text("Loadout")
    expect(header.locator("[data-line=summary]")).to_have_text(
        re.compile(r"^\d+ items · \d+ placements? needs? you$"))
    expect(header.get_by_role("button", name="Add…")).to_be_visible()
    expect(header.get_by_role("link", name="Settings › loadout")).to_be_visible()
    # One table a section, named by its heading, with its column labels; Yours leads with
    # the global instructions.
    yours = panel.get_by_role("table", name="Yours")
    expect(yours).to_have_count(1)
    labels = [text.strip() for text in yours.get_by_role("columnheader").all_text_contents()]
    assert labels[:5] == ["Item", "Kind", "What it does", "Note", "Changed"], labels
    assert labels[-1] == "Open", labels
    rows = yours.locator("moxi-ui-row[data-shelf-row]")
    expect(rows.first).to_have_attribute("name", "Global instructions")
    for one in rows.all():
        expect(one.locator("[slot=cell][role=cell]")).to_have_count(len(labels) - 1)
    projects = panel.get_by_role("table", name="Held by projects")
    expect(projects.locator('[data-shelf-section="project:atlas-api"] .moxi-group')).to_contain_text("atlas-api")
    expect(projects.locator('[data-shelf-section="project:atlas-api"] moxi-ui-row')).to_have_count(2)
    # A row's cells: its kind for a skill too, the first sentence, the note.
    tidy = kit.shelf_row(panel, "tidy-notes")
    expect(tidy.locator(".c-kind")).to_have_text("skill")
    expect(tidy.locator(".c-does")).to_have_text("A skill.")
    expect(tidy.locator(".c-note")).to_have_text("Not committed yet")


def test_the_chevron_opens_the_item_in_the_pane_and_closes_it(world):
    panel = kit.open_page(world.page)
    tidy = kit.shelf_row(panel, "tidy-notes")
    chevron = kit.chevron(tidy)
    expect(chevron).to_have_accessible_name("Open tidy-notes")
    expect(chevron).to_have_attribute("aria-expanded", "false")
    press(chevron)
    frame = panel.locator("moxi-ui-frame")
    expect(frame).to_have_attribute("open", "")
    expect(panel.locator('[slot="pane"]').get_by_role("heading", name="tidy-notes")).to_be_visible()
    expect(tidy).to_have_attribute("open", "")
    expect(chevron).to_have_attribute("aria-expanded", "true")
    expect(chevron).to_have_accessible_name("Close tidy-notes")
    # The row's own opened part: one dim line.
    expect(tidy.locator("[data-line=row-opened]")).to_have_text(re.compile(r"^A skill\. · changed "))
    chevron.click()
    expect(frame).not_to_have_attribute("open", "")
    expect(tidy).not_to_have_attribute("open", "")
    # A press on the line opens the item too; a press on a filter opens nothing.
    tidy.locator(".c-does").click()
    expect(frame).to_have_attribute("open", "")
    expect(world.page).to_have_url(re.compile(r"/m/loadout/item/user/skill/tidy-notes$"))
    panel.get_by_role("button", name=re.compile("Claude only")).click()
    expect(panel.get_by_role("button", name=re.compile("Claude only"))).to_have_attribute("aria-pressed", "true")


def test_j_k_enter_and_escape_work_by_keyboard_alone_and_the_focus_comes_back(world):
    panel = kit.open_page(world.page)
    keys = world.page.keyboard
    keys.press("j")
    assert focused_row(panel) == "Global instructions"
    keys.press("j")
    second = focused_row(panel)
    assert second not in (None, "Global instructions"), second
    keys.press("k")
    assert focused_row(panel) == "Global instructions"
    keys.press("j")
    keys.press("Enter")
    frame = panel.locator("moxi-ui-frame")
    expect(frame).to_have_attribute("open", "")
    row = kit.shelf_row(panel, second)
    expect(row).to_have_attribute("open", "")
    keys.press("Escape")
    expect(frame).not_to_have_attribute("open", "")
    expect(row).not_to_have_attribute("open", "")
    assert focused_row(panel) == second
    # Enter on the row that the pane reads closes the pane.
    keys.press("Enter")
    expect(frame).to_have_attribute("open", "")
    keys.press("Enter")
    expect(frame).not_to_have_attribute("open", "")
    assert focused_row(panel) == second


def test_no_text_is_cut_with_long_names_and_with_the_pane_open(world, ui_clip_check):
    with_long_names(world)
    panel = kit.open_page(world.page)
    expect(kit.shelf_row(panel, LONG).locator(".c-does")).to_have_text(LONG_DOES)
    expect(panel.locator(f'[data-unlisted*="{UNLISTED}"]')).to_have_count(1)
    expect(panel.locator('[data-group="placed"] .prob')).to_have_count(4)
    ui_clip_check(world.page)
    # Stay at desk widths so the shelf is still visible beside the pane.
    press(kit.chevron(kit.shelf_row(panel, LONG)))
    frame = panel.locator("moxi-ui-frame")
    expect(frame).to_have_attribute("open", "")
    ui_clip_check(world.page, widths=(1280, 1440, 1920))
    expect(frame).to_have_attribute("open", "")
    # With a hook open, which has no tabs, at every width.
    press(kit.chevron(kit.shelf_row(panel, "guard-rm")))
    expect(panel.locator('[slot="pane"]').get_by_role("heading", name="guard-rm")).to_be_visible()
    ui_clip_check(world.page)
    expect(frame).to_have_attribute("open", "")


def test_the_long_reasons_of_a_limited_agent_are_shown_whole(world, ui_clip_check):
    with_a_limited_agent(world)
    panel = kit.open_page(world.page)
    ui_clip_check(world.page)
    press(kit.chevron(kit.shelf_row(panel, "site-reader")))
    pane = panel.locator('[slot="pane"]')
    expect(pane).to_contain_text("nothing in codex takes")
    ui_clip_check(world.page)
    expect(pane).to_contain_text("nothing in codex takes")


def with_disabled_grok_agent(world):
    manifest = world.dir / "loadout.toml"
    text = manifest.read_text(encoding="utf-8").replace(
        'agents = ["code-reviewer"', 'agents = ["code-reviewer", "agent-denier"').replace(
        '"skill:write-changelog@codex"]', '"skill:write-changelog@codex", "agent:agent-denier@grok"]')
    loadout_kit.agent(world.dir / "agents" / "agent-denier.md", "agent-denier",
                      "disallowedTools: Bash, Write\n")
    manifest.write_text(text + '\n[agent.agent-denier]\nharnesses = ["claude", "grok"]\n',
                        encoding="utf-8")
    kit.moxi(world.shell, "loadout", "install", "--user", check=False)


def with_a_hook_codex_cannot_take(world) -> None:
    """A hook listed for Codex alone, whose matcher Codex has no form for."""
    manifest = world.dir / "loadout.toml"
    text = manifest.read_text(encoding="utf-8").replace(
        'hooks = ["guard-rm"]', 'hooks = ["guard-rm", "guard-server"]')
    manifest.write_text(text + '\n[hook.guard-server]\nevent = "PreToolUse"\n'
                        'matcher = "mcp__a-b__.*"\ncommand = "true"\n'
                        'harnesses = ["codex"]\n', encoding="utf-8")


def with_grok_switch_hidden_agent(world) -> None:
    """A user agent placed for Grok and hidden by a switch in Grok's config."""
    manifest = world.dir / "loadout.toml"
    text = manifest.read_text(encoding="utf-8").replace(
        'agents = ["code-reviewer"', 'agents = ["code-reviewer", "release-reader"', 1)
    loadout_kit.agent(world.dir / "agents" / "release-reader.md", "release-reader")
    manifest.write_text(text + '\n[agent.release-reader]\nharnesses = ["grok"]\n',
                        encoding="utf-8")
    kit.moxi(world.shell, "loadout", "install", "--user", check=False)
    with (world.home / ".grok" / "config.toml").open("a", encoding="utf-8") as fh:
        fh.write("\n[subagents.toggle]\nrelease-reader = false\n")


def test_note_names_the_harness_an_item_is_not_for_once(world):
    with_a_hook_codex_cannot_take(world)
    panel = kit.open_page(world.page)
    hook = kit.shelf_row(panel, "guard-server")
    expect(hook).to_contain_text("Not for Codex")
    expect(hook).not_to_contain_text("Codex only")
    # An item listed for more than the harness that can't take it keeps both halves.
    expect(kit.shelf_row(panel, "review-diff")).to_contain_text("Claude Code and Codex only")


# The shelf and reading pane with long names, placement reasons and issues that need action.
@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_every_section_and_the_open_pane_cut_off_no_text(world, ui_render):
    loadout_kit.agent(world.home / ".grok" / "agents" / "loose-agent.md", "loose-agent")
    with_a_limited_agent(world)
    with_long_names(world)
    with_disabled_grok_agent(world)
    with_grok_switch_hidden_agent(world)
    with_a_hook_codex_cannot_take(world)
    manifest = world.dir / "loadout.toml"
    text = manifest.read_text(encoding="utf-8").replace(
        'hooks = ["guard-rm", "guard-server"]',
        'hooks = ["guard-rm", "guard-server", "guard-shell", "guard-edit"]')
    manifest.write_text(text + '\n[hook.guard-shell]\nevent = "PreToolUse"\nmatcher = "Bash"\n'
                        'command = "python3 {source}/hooks/guard_rm.py shell"\n'
                        'harnesses = ["claude", "grok"]\n'
                        '\n[hook.guard-edit]\nevent = "PreToolUse"\nmatcher = "Edit"\n'
                        'command = "python3 {source}/hooks/guard_rm.py edit"\n'
                        'harnesses = ["claude", "grok"]\n', encoding="utf-8")
    kit.moxi(world.shell, "loadout", "install", "--user", check=False)
    rows = kit.status(world.shell)["rows"]
    [hook] = [row for row in rows if row["name"] == "guard-server"]
    assert (hook["harness"], hook["state"], hook["mendable"]) == ("codex", "off", True)
    assert "mcp__a[-_]b__.*" in hook["reason"]
    [release_reader] = [row for row in rows if row["scope"] == "user"
                        and row["kind"] == "agent" and row["name"] == "release-reader"
                        and row["harness"] == "grok"]
    assert release_reader["state"] == "ok", release_reader

    panel = kit.open_page(world.page)
    needs = panel.locator('[data-group="placed"]')
    expect(needs).to_contain_text("guard-server")
    expect(needs).not_to_contain_text("agent-denier")
    denier = kit.shelf_row(panel, "agent-denier")
    borrowed_path = str(world.home / ".claude" / "agents" / "agent-denier.md")
    switch = '"agent-denier" = false under [subagents.toggle]'
    expect(denier).to_contain_text("Off for Grok Build")
    expect(denier).to_contain_text(borrowed_path)
    expect(denier).to_contain_text("Grok can give this agent every tool")
    expect(denier).to_contain_text(switch)

    press(kit.chevron(denier))
    pane = panel.locator('[slot="pane"]')
    grok = pane.locator('[data-part="opened"] .r[data-harness="grok"]')
    expect(grok.locator('[data-line="word"]')).to_have_text("off")
    expect(grok.locator('[data-line="why"]')).to_contain_text("you switched it off for Grok Build")
    expect(grok).to_contain_text(borrowed_path)
    expect(grok).to_contain_text("Grok can give this agent every tool")
    expect(grok).to_contain_text(switch)
    expect(grok.get_by_role("button", name="Turn on")).to_be_visible()
    expect(pane.get_by_text(f"Grok still reads the raw Claude agent at {borrowed_path}")).to_have_count(1)
    expect(pane).not_to_contain_text("disabled. ")
    expect(pane.locator('[data-lane="grok"]').get_by_text("disabled", exact=True)).to_be_visible()

    stray = kit.shelf_row(panel.locator('[data-shelf-section="strays"]'), "loose-agent")
    press(kit.chevron(stray))
    expect(pane.get_by_text("It can't move into your loadout:", exact=False)).to_contain_text(
        "its limits would be lost")
    expect(pane.get_by_role("button", name="Move into your loadout…")).to_have_count(0)

    press(kit.chevron(kit.shelf_row(panel, "site-reader")))
    grok_lane = pane.locator('[data-lane="grok"]')
    expect(grok_lane).to_contain_text("permissionMode: plan")
    expect(grok_lane).to_contain_text("Grok sends its own tool names in tool_name")
    expect(grok_lane).to_contain_text("read_file")
    world.page.set_viewport_size({"width": 390, "height": 844})
    picker = pane.get_by_role("combobox", name="Read it as")
    picker.select_option("grok")
    expect(world.page).to_have_url(re.compile(r"/item/user/agent/site-reader/as/grok$"))
    expect(picker).to_have_value("grok")

    release_reader_route = "item/user/agent/release-reader"
    # At this width the open pane takes the shelf's place.
    world.page.goto(f"/m/loadout/{release_reader_route}")
    expect(pane.get_by_role("heading", name="release-reader", exact=True)).to_be_visible()
    lane = pane.locator('[data-lane="grok"]')
    expect(lane.get_by_text("generated", exact=True)).to_be_visible()
    expect(lane.get_by_text(
        'Grok\'s own switch hides this agent: "release-reader" = false under [subagents.toggle] '
        "in Grok's config.toml. Remove that line to let Grok run the agent.",
        exact=True)).to_be_visible()

    ui_render(world.page, module="loadout", fixed_text=True)
    ui_render(world.page, module="loadout", route="stray/grok/loose-agent", fixed_text=True)
    ui_render(world.page, module="loadout", route="item/user/agent/site-reader", fixed_text=True)
    ui_render(world.page, module="loadout", route="item/user/hook/guard-server", fixed_text=True)
    ui_render(world.page, module="loadout", route="item/user/agent/agent-denier", fixed_text=True)
    ui_render(world.page, module="loadout", route=release_reader_route, fixed_text=True)
    for name, word in (("guard-shell", "placed"), ("guard-edit", "holds partly")):
        route = f"item/user/hook/{name}"
        world.page.set_viewport_size({"width": 1280, "height": 900})
        panel = kit.open_page(world.page, route)
        for width, height in ((1280, 900), (390, 844)):
            world.page.set_viewport_size({"width": width, "height": height})
            pane = panel.locator('[slot="pane"]')
            grok = pane.locator('[data-part="opened"] .r[data-harness="grok"]')
            expect(grok.locator('[data-line="word"]')).to_have_text(word)
            if name == "guard-edit":
                expect(grok.locator('[data-line="why"]')).to_contain_text("apply_patch sends a patch")
            expect(pane.get_by_role("heading", name="Hook from loadout.toml")).to_be_visible()
            what = pane.locator('[data-part="what"]')
            expect(what).to_contain_text(f"python3 ~/my-loadout/hooks/guard_rm.py {name.split('-')[1]}")
            expect(what).not_to_contain_text("moxi-loadout-hook")
        ui_render(world.page, module="loadout", route=route, fixed_text=True)


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_muse_agent_reasons_and_project_skill_paths(world, ui_render):
    muse_dir = Path(world.shell.env["XDG_CONFIG_HOME"]) / "muse"
    muse_dir.mkdir(parents=True)
    (muse_dir / "settings.json").write_text('{"schema_version": 1}', encoding="utf-8")
    with_a_limited_agent(world)
    kit.skill(world.dir, "shared-checklist")
    manifest = world.dir / "loadout.toml"
    contents = manifest.read_text(encoding="utf-8").replace(
        'skills = ["release-checklist"]',
        'skills = ["release-checklist", "shared-checklist"]')
    manifest.write_text(contents + '\n[skill.shared-checklist]\nharnesses = ["muse"]\n',
                        encoding="utf-8")
    kit.moxi(world.shell, "loadout", "install", check=False)
    project_dir = world.home / "code" / "atlas-api"
    agents_dir = project_dir / ".agents" / "agents"
    (agents_dir / "personal-agent-notes-link").symlink_to(world.dir / "global.md")

    desktop = {"width": 1280, "height": 900}
    world.page.set_viewport_size(desktop)
    panel = kit.open_page(world.page, "show/muse")
    expect(kit.shelf_row(panel, "site-reader")).to_contain_text("Holds only partly for")
    problem = panel.locator('[data-group="placed"] .prob').filter(has_text="api-lead")
    expect(problem.locator('[data-line="fix"]')).to_contain_text("Move the link aside")
    expect(problem.get_by_role("button", name="Replace")).to_have_count(0)
    for route, word, detail in (
        ("item/user/agent/site-reader", "holds partly", "permissionMode: plan"),
        ("item/atlas-api/agent/api-lead", "in the way", "personal-agent-notes-link is a link"),
        ("item/atlas-api/skill/release-checklist", "placed", ".codex/skills/release-checklist"),
        ("item/atlas-api/skill/shared-checklist", "placed", ".agents/skills/shared-checklist"),
    ):
        route = f"show/muse/{route}"
        world.page.set_viewport_size(desktop)
        panel = kit.open_page(world.page, route)
        muse = panel.locator('[slot="pane"] [data-part="opened"] .r[data-harness="muse"]')
        expect(muse.locator('[data-line="word"]')).to_have_text(word)
        expect(muse).to_contain_text(detail)
        ui_render(world.page, module="loadout", route=route, fixed_text=True)
    ui_render(world.page, module="loadout", route="show/muse", fixed_text=True)


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_muse_guard_and_permission_coverage(world, ui_render):
    muse_dir = Path(world.shell.env["XDG_CONFIG_HOME"]) / "muse"
    muse_dir.mkdir(parents=True)
    settings = muse_dir / "settings.json"
    settings.write_text('{"schema_version": 1}', encoding="utf-8")
    manifest = world.dir / "loadout.toml"
    contents = manifest.read_text(encoding="utf-8").replace(
        'hooks = ["guard-rm"]',
        'hooks = ["guard-rm", "guard-read", "guard-shell", "guard-write"]').replace(
        'permissions = ["git-reads"]', 'permissions = ["git-reads", "no-push", "ask-status"]')
    for name, matcher in (("guard-read", "Read"), ("guard-shell", "Bash"), ("guard-write", "Write")):
        contents += (f'\n[hook.{name}]\nevent = "PreToolUse"\nmatcher = "{matcher}"\n'
                     'command = "python3 {source}/hooks/guard_rm.py"\nharnesses = ["muse"]\n')
    contents += (
        '\n[permissions.no-push]\ndeny = [{ shell = ["git", "push"] }]\nharnesses = ["muse"]\n'
        '\n[permissions.ask-status]\nask = [{ shell = ["git", "status"] }]\nharnesses = ["muse"]\n')
    manifest.write_text(contents, encoding="utf-8")
    kit.moxi(world.shell, "loadout", "install", "--user", check=False)

    def look(kind, name, word, detail):
        route = f"show/muse/item/user/{kind}/{name}"
        world.page.set_viewport_size({"width": 1280, "height": 900})
        panel = kit.open_page(world.page, route)
        pane = panel.locator('[slot="pane"]')
        muse = pane.locator('[data-part="opened"] .r[data-harness="muse"]')
        for width, height in ((1280, 900), (390, 844)):
            world.page.set_viewport_size({"width": width, "height": height})
            expect(muse.locator('[data-line="word"]')).to_have_text(word)
            expect(muse).to_contain_text(detail)
            if kind == "hook":
                expect(pane.get_by_role("heading", name="Hook from loadout.toml")).to_be_visible()
                expect(pane.locator('[data-part="what"]')).to_contain_text(
                    "python3 ~/my-loadout/hooks/guard_rm.py")
        ui_render(world.page, module="loadout", route=route, fixed_text=True)
        return panel

    look("hook", "guard-read", "placed", "/muse/settings.json")
    look("hook", "guard-shell", "holds partly", "Text typed into a shell that is already running")
    look("permissions", "no-push", "placed", "/muse/settings.json")
    look("permissions", "ask-status", "placed", "/muse/settings.json")
    look("permissions", "git-reads", "holds partly", "Muse's allow rules leave approvals in place")

    first_group = json.loads(settings.read_text(encoding="utf-8"))["hooks"]["PreToolUse"][0]
    table = Path(shlex.split(first_group["hooks"][0]["command"])[2])
    assert table.is_relative_to(world.home)
    table.unlink()
    panel = look("hook", "guard-write", "not placed", "The Loadout hook table is missing")
    problem = panel.locator('[data-group="placed"] .prob').filter(has_text="guard-write")
    expect(problem.locator('[data-line="fix"]')).to_contain_text("Install rebuilds the table")
