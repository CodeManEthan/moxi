"""The rounds page's rows of boxes, on a small install (ui, rounds and projects only).

A row opens in place and stays there when a later board sorts differently and adds an
ask above it. At the top of the page that update does not move the scroll. A `round/`
address opens the row, and the card opens from it and returns to it. A `card/` address
opens the card and the row. The keyboard opens a row, and Escape leaves it open. The
project picker narrows Right now and the rows, and leaves the strip and the foot's
parked questions. Expand all, when it sits below the fold, is wheeled into view before
it is pressed.

An open round shows its bar of time under its path, with the longest thing named, and
each build's time on a click, in both themes at desk and phone width, for a round with
one, six and twelve builds. The box of usual times opens and closes by keyboard alone.
The bar, each build's time and the box stay open and in place when a board arrives.
"""

from __future__ import annotations

import re
import time

import design_kit
import pytest
from playwright.sync_api import expect

import page_kit
from moxi import modules
from moxi_rounds import asking, freezing, log, opening, ruling, verdicts

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread")]

SMALL = ("ui", "rounds", "projects")
BUSY = page_kit.BUSY
NEST = page_kit.SMALL


@pytest.fixture(scope="module")
def ui_shell_options():
    return {"leave_out": [found.name for found in modules.scan() if found.name not in SMALL]}


@pytest.fixture(scope="module")
def shell(ui_shell):
    """The shell, with `page_kit`'s rounds under its home."""
    with page_kit.under(ui_shell):
        page_kit.seed(page_kit.shell_home(ui_shell) / "notes")
    return ui_shell


@pytest.fixture
def times_page(ui_times, ui_contexts):
    """Open pages with the browser and root in opposite time arrangements."""
    opened = []

    def open_(shell, **options):
        page = ui_times.context(shell, **options).pages[0]
        opened.append(page)
        return page

    yield open_
    for page in opened:
        ui_times.check(page)


@pytest.fixture
def ui_page(shell, times_page):
    return times_page(shell)


def panel_of(page):
    page.goto("/m/rounds/")
    return page.locator("#moxi-panel > moxi-rounds-page")


def own_shell(ui_shells, ui_shell_options):
    """A shell of its own, so a test that writes a round changes no other test's board."""
    own = ui_shells(**ui_shell_options)
    with page_kit.under(own):
        page_kit.seed(page_kit.shell_home(own) / "notes")
    return own


def test_an_open_round_stays_put_when_a_later_board_sorts_differently(
        ui_shells, ui_shell_options, times_page):
    # The small install has no sessions, so an open door draws no session link.
    own = own_shell(ui_shells, ui_shell_options)
    page = times_page(own, viewport={"width": 1280, "height": 800})
    panel = panel_of(page)
    billing = panel.locator(f'[data-round-btn="{BUSY}"]')
    expect(billing).to_be_visible()
    expect(panel.locator("a.session")).to_have_count(0)
    billing.click()
    expect(billing).to_have_attribute("aria-expanded", "true")
    expect(page).to_have_url(re.compile(r"/m/rounds/$"))
    nest = panel.locator(f'[data-round-btn="{NEST}"]')
    nest.click()
    expect(nest).to_have_attribute("aria-expanded", "true")
    # Opening a row below the fold scrolls it into view. The top of the page is the
    # case where a later board must not pull the scroll back down.
    page.evaluate(
        """async () => {
          const host = document.querySelector("#moxi-panel > moxi-rounds-page");
          if (host && host.updateComplete) await host.updateComplete;
          window.scrollTo(0, 0);
        }""")
    page.wait_for_function("() => window.scrollY === 0")

    asks = panel.locator(".nowasks .nowhead .n")
    expect(asks).to_have_text("4")
    with page_kit.under(own):
        asking.ask("kestrel/ledger", "Which ledger comes first?", by="scout", origin="comms:1")
    expect(asks).to_have_text("5", timeout=20_000)
    assert page.evaluate("() => window.scrollY") == 0

    row = panel.locator(f'[data-round-row="{BUSY}"]')
    desc = row.locator(".desc")
    expect(desc).to_have_text("billing export")
    page.wait_for_function(
        """(el) => { el.scrollIntoView({ block: "center" }); return window.scrollY > 0; }""",
        arg=row.element_handle())
    billing.focus()
    expect(billing).to_be_focused()
    selected = desc.evaluate(
        """(el) => {
          const range = document.createRange();
          range.selectNodeContents(el);
          const root = el.getRootNode();
          const sel = root.getSelection ? root.getSelection() : window.getSelection();
          sel.removeAllRanges();
          sel.addRange(range);
          return sel.toString();
        }""")
    assert selected == "billing export"
    top = row.evaluate("(el) => el.getBoundingClientRect().top")

    with page_kit.under(own):
        name = "kestrel/aaa-first"
        notes = page_kit.shell_home(own) / "notes"
        opening.open_round(name, description="a first round", by="planner", flow="staged")
        round_dir = notes / "rounds" / "aaa-first"
        page_kit.design(round_dir, name, page_kit.stage("B1"))
        page_kit.append(round_dir, "build.commissioned", stage="B1", repo="kestrel",
                        branch="branch-b1", base=page_kit.BASE, target="main",
                        builder="builder-1", build="aaaafirst00000001", worktree="/w/aaa")
        asking.ask(name, "What comes first?", by="scout", origin="comms:2")

    arrived = panel.locator('[data-round-row="kestrel/aaa-first"]')
    expect(arrived).to_be_attached(timeout=20_000)
    page.wait_for_function(
        """([sel, was]) => {
          const host = document.querySelector("#moxi-panel > moxi-rounds-page");
          const el = host && host.shadowRoot.querySelector(sel);
          return !!el && Math.abs(el.getBoundingClientRect().top - was) < 2;
        }""",
        arg=[f'[data-round-row="{BUSY}"]', top], timeout=20_000)
    expect(billing).to_be_focused()
    expect(nest).to_have_attribute("aria-expanded", "true")
    expect(billing).to_have_attribute("aria-expanded", "true")
    kept = desc.evaluate(
        """(el) => {
          const root = el.getRootNode();
          const sel = root.getSelection ? root.getSelection() : window.getSelection();
          return sel ? sel.toString() : "";
        }""")
    assert kept == "billing export"
    expect(panel.locator(".rowbtn").last).to_have_attribute("data-round-btn", "kestrel/aaa-first")


def test_a_focused_toolbar_control_stays_put_when_an_ask_arrives(
        ui_shells, ui_shell_options, times_page):
    own = own_shell(ui_shells, ui_shell_options)
    page = times_page(own, viewport={"width": 1280, "height": 420})
    panel = panel_of(page)
    expand = panel.get_by_role("button", name="Expand all")
    billing = panel.locator(f'[data-round-btn="{BUSY}"]')
    expect(billing).to_be_visible()
    billing.evaluate("(el) => el.click()")
    expect(billing).to_have_attribute("aria-expanded", "true")
    asks = panel.locator(".nowasks .nowhead .n")
    expect(asks).to_have_text("4")
    top = expand.evaluate("""(el) => {
      el.scrollIntoView({ block: "center" });
      el.focus({ preventScroll: true });
      return el.getBoundingClientRect().top;
    }""")
    expect(expand).to_be_focused()
    expect(expand).to_be_in_viewport()
    page.wait_for_function("() => window.scrollY > 0")

    with page_kit.under(own):
        asking.ask("kestrel/ledger", "Which ledger comes first?", by="scout", origin="comms:1")
    expect(asks).to_have_text("5", timeout=20_000)
    assert expand.evaluate("(el) => el.getBoundingClientRect().top") == pytest.approx(top, abs=1)
    expect(expand).to_be_focused()
    expect(billing).to_have_attribute("aria-expanded", "true")


def test_a_round_address_opens_the_row_and_the_card_returns_to_it(shell, ui_page):
    ui_page.goto(f"/m/rounds/round/{BUSY}")
    panel = ui_page.locator("#moxi-panel > moxi-rounds-page")
    billing = panel.locator(f'[data-round-btn="{BUSY}"]')
    expect(billing).to_have_attribute("aria-expanded", "true")
    expect(panel.locator(".pop .title")).to_have_count(0)
    expect(panel.locator("[data-designing]")).to_contain_text("ledger")
    card = panel.locator(f'[data-card-for="{BUSY}"]')
    card.click()
    expect(ui_page).to_have_url(re.compile(rf"/m/rounds/card/{re.escape(BUSY)}$"))
    expect(panel.locator(".pop .title")).to_have_text("billing-export")
    ui_page.keyboard.press("Escape")
    expect(ui_page).to_have_url(re.compile(rf"/m/rounds/round/{re.escape(BUSY)}$"))
    expect(card).to_be_focused()
    expect(billing).to_have_attribute("aria-expanded", "true")
    expect(panel.locator(".pop .title")).to_have_count(0)


def test_a_round_link_clears_the_project_picker_when_it_hides_the_round(shell, ui_page):
    panel = panel_of(ui_page)
    picker = panel.get_by_label("Project")
    billing = panel.locator(f'[data-round-btn="{BUSY}"]')
    expect(billing).to_be_visible()
    picker.select_option("osprey")
    expect(billing).to_have_count(0)

    # Set the route on the existing panel, where the picker selection is still in effect.
    panel.evaluate('(el, route) => el.setAttribute("route", route)', f"round/{BUSY}")

    expect(picker).to_have_value("")
    expect(billing).to_have_attribute("aria-expanded", "true")
    expect(billing).to_be_in_viewport()
    expect(billing).to_be_focused()


def test_a_card_address_opens_the_card_and_its_row(shell, ui_page):
    ui_page.goto(f"/m/rounds/card/{BUSY}")
    panel = ui_page.locator("#moxi-panel > moxi-rounds-page")
    expect(panel.locator(f'[data-round-btn="{BUSY}"]')).to_have_attribute("aria-expanded", "true")
    expect(panel.locator(".pop .title")).to_have_text("billing-export")


def test_the_keyboard_opens_a_row_and_escape_leaves_it_open(shell, ui_page):
    panel = panel_of(ui_page)
    billing = panel.locator(f'[data-round-btn="{BUSY}"]')
    billing.focus()
    ui_page.keyboard.press("Enter")
    expect(billing).to_have_attribute("aria-expanded", "true")
    expect(ui_page).to_have_url(re.compile(r"/m/rounds/$"))
    # The row's pin follows its button in the header line, then the open part.
    ui_page.keyboard.press("Tab")
    expect(panel.get_by_role("button", name="Pin billing-export", exact=True)).to_be_focused()
    ui_page.keyboard.press("Tab")
    expect(panel.locator(f'[data-card-for="{BUSY}"]')).to_be_focused()
    ui_page.keyboard.press("Escape")
    expect(billing).to_have_attribute("aria-expanded", "true")
    expect(ui_page).to_have_url(re.compile(r"/m/rounds/$"))

    ui_page.keyboard.press("Tab")
    expect(panel.get_by_role("region", name="Build path for billing-export")).to_be_focused()
    ui_page.keyboard.press("Tab")
    design = panel.get_by_role("button", name="Design", exact=True)
    expect(design).to_be_focused()
    ui_page.keyboard.press("Enter")
    expect(panel.locator(".pop .title")).to_have_text("design")
    expect(ui_page).to_have_url(re.compile(r"/m/rounds/step/kestrel/billing-export/design$"))
    ui_page.keyboard.press("Escape")
    expect(design).to_be_focused()
    expect(billing).to_have_attribute("aria-expanded", "true")
    expect(ui_page).to_have_url(re.compile(r"/m/rounds/round/kestrel/billing-export$"))


def test_the_project_picker_narrows_the_rows_and_leaves_the_strip_and_the_foot(
        ui_shells, ui_shell_options, times_page):
    own = own_shell(ui_shells, ui_shell_options)
    with page_kit.under(own):
        ruling.rule(BUSY, item="park:Q1", record=page_kit.PTR, by="lead")
    page = times_page(own, viewport={"width": 1280, "height": 900})
    panel = panel_of(page)
    parked = panel.get_by_role("button", name="1 parked question")
    expect(parked).to_be_visible()
    panel.get_by_label("Project").select_option("osprey")
    expect(panel.locator(f'[data-round-row="{BUSY}"]')).to_have_count(0)
    expect(panel.locator(f'[data-round-row="{NEST}"]')).to_be_visible()
    expect(panel.locator(".strip")).to_contain_text("billing-export")
    expect(panel.locator(".nowasks")).not_to_contain_text("Which name does the export keep?")
    expect(parked).to_be_visible()


def test_expand_all_below_the_fold_is_wheeled_into_view_before_it_is_pressed(
        ui_shells, ui_shell_options, times_page):
    # One round puts the control below the fold and within a single wheel step.
    own = ui_shells(**ui_shell_options)
    with page_kit.under(own):
        page_kit.seed_small(page_kit.shell_home(own) / "notes")
    page = times_page(own, viewport={"width": 1280, "height": 420})
    panel = panel_of(page)
    expand = panel.get_by_role("button", name="Expand all")
    row = panel.locator(f'[data-round-btn="{NEST}"]')
    expect(expand).to_be_visible()
    expect(panel.locator("[data-line=reading]")).to_have_count(0)
    expect(row).to_have_attribute("aria-expanded", "false")
    expect(expand).not_to_be_in_viewport()
    viewport = page.viewport_size
    page.mouse.move(viewport["width"] / 2, viewport["height"] / 2)
    page.mouse.wheel(0, viewport["height"])
    expect(expand).to_be_in_viewport()
    expand.click()
    expect(row).to_have_attribute("aria-expanded", "true")


# --- the time parts ---------------------------------------------------------------------

ONE_BUILD = "kestrel/time-one"
SIX_BUILDS = "kestrel/time-six"
TWELVE_BUILDS = "kestrel/time-twelve"
FEW_BUILDS = "osprey/time-few"
HOUR_S = 3600
#: Each round's builds: `landed` ones, each commissioned an hour after the one before
#: it and landed six hours later; then one commissioned three days ago with nothing
#: recorded since (`stuck`); then one a builder claimed a while ago (`running`); the rest
#: of `planned` are not started. `opened` is how many hours ago the round opened.
TIME_BOARD = {
    ONE_BUILD: {"planned": 1, "landed": 0, "stuck": False, "running": True, "opened": 30},
    SIX_BUILDS: {"planned": 6, "landed": 3, "stuck": True, "running": True, "opened": 124},
    TWELVE_BUILDS: {"planned": 12, "landed": 10, "stuck": False, "running": True, "opened": 200},
    FEW_BUILDS: {"planned": 2, "landed": 1, "stuck": False, "running": False, "opened": 50},
}


def seed_times(own) -> None:
    """`TIME_BOARD` under `own`'s home, every record at a time of its own before now,
    half a minute past its minute so a read in the next half minute words it the same.
    Each landed build took five and a half hours from its builder's claim."""
    now = time.time() - 30

    def at(hours_ago: float) -> str:
        return log.stamp(now - hours_ago * HOUR_S)

    with page_kit.under(own):
        home = page_kit.shell_home(own)
        for project in ("kestrel", "osprey"):
            page_kit.add_project(project, home / f"{project}-notes")
        for name, plan in TIME_BOARD.items():
            project, slug = name.split("/")
            opened = plan["opened"]
            opening.open_round(name, description="a round with times", by="planner", flow="full",
                               at=at(opened))
            round_dir = home / f"{project}-notes" / "rounds" / slug
            (round_dir / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(
                "# A design\n\n```toml rounds\n" + "\n".join(
                    f'[[stage]]\nid = "B{n}"\nrepo = "{project}"\nbranch = "{slug}-build-{n}"\n'
                    f'done_when = "tests"\nafter = {["B1"] if n > 3 else []!r}\n'.replace("'", '"')
                    for n in range(1, plan["planned"] + 1)) + "```\n")), encoding="utf-8")
            freezing.freeze(name, by="lead", at=at(opened - 3))
            report = round_dir / "report-1.md"
            report.write_text('# Report\n\n```toml rounds\nverdict = "publishable"\npass = "full"\n'
                              'by = "checker"\nmodel = "m"\nkind = "design"\ndesign = 1\n'
                              'exists = "searched"\n```\n', encoding="utf-8")
            verdicts.record(name, report, by="checker", at=at(opened - 4))
            path = log.round_log(round_dir)

            def record(event_type, hours_ago, fields, path=path):
                log.append(path, event_type, fields, by="lead", at=at(hours_ago))

            def commission(n, hours_ago, record=record, project=project, slug=slug):
                record("build.commissioned", hours_ago, {
                    "stage": f"B{n}", "repo": project, "branch": f"{slug}-build-{n}",
                    "base": page_kit.BASE, "target": "main", "builder": "builder-1",
                    "build": f"{n:016x}", "worktree": f"/w/{slug}-{n}"})

            def claim(n, hours_ago, role, record=record):
                record("build.claimed", hours_ago, {"stage": f"B{n}", "build": f"{n:016x}",
                                                    "role": role, "act": f"act-{role}-{n}"})

            n = 0
            for n in range(1, plan["landed"] + 1):
                start = opened - 5 - n
                stage = f"B{n}"
                # A tip of its own: the wait to be merged starts at the landed tip's check.
                tip = f"{n:040x}"
                commission(n, start)
                claim(n, start - 0.5, "builder")
                record("build.handed_in", start - 2.5, {"stage": stage, "state": "done",
                                                        "block": "state: done", "tip": tip})
                record("check.ran", start - 3.5, {
                    "stage": stage, "step": "check", "commit": tip, "argv": ["true"],
                    "exit_code": 0, "duration_s": HOUR_S // 2, "output": "/scratch/check.log"})
                claim(n, start - 3.75, "checker")
                record("verdict.recorded", start - 4.25, {
                    "kind": "build", "verdict": "publishable", "stage": stage,
                    "head": tip, "by": "checker", "model": "m", "report": "report-2.md"})
                record("finish.done", start - 6, {"stage": stage, "tip": tip})
            if plan["stuck"]:
                n += 1
                commission(n, 72)
            if plan["running"]:
                n += 1
                commission(n, 3)
                claim(n, 2, "builder")


def time_panel(page, route):
    page.goto(f"/m/rounds/{route}")
    return page.locator("#moxi-panel > moxi-rounds-page")


#: Whether the page scrolls sideways, and each time part that runs past its round's row.
FITS = """(panel) => {
  const root = panel.shadowRoot;
  const wide = [];
  for (const row of root.querySelectorAll("[data-round-row][data-open]")) {
    const frame = row.getBoundingClientRect();
    for (const one of row.querySelectorAll(".tround, .teach, .tline, .tname, .ttook, .tlongest")) {
      const box = one.getBoundingClientRect();
      if (box.left < frame.left - 0.5 || box.right > frame.right + 0.5) wide.push(one.className);
    }
  }
  const page = document.scrollingElement;
  return { sideways: page.scrollWidth - page.clientWidth, wide };
}"""

#: The round bar's track and marked part: their heights, tops and colours.
MARKED = """(bar) => {
  const track = bar.querySelector(".ttrack").getBoundingClientRect();
  const mark = bar.querySelector(".tpart.mark");
  const box = mark.getBoundingClientRect();
  const parts = [...bar.querySelectorAll(".tpart:not(.mark)")].map((one) => one.getBoundingClientRect());
  return {
    taller: box.height - track.height, above: track.top - box.top,
    inside: box.left >= track.left - 0.5 && box.right <= track.right + 0.5,
    filled: getComputedStyle(mark).backgroundColor,
    pale: getComputedStyle(bar.querySelector(".ttrack")).backgroundColor,
    text: getComputedStyle(bar).color,
    covered: parts.reduce((sum, one) => sum + one.width, 0) - track.width,
  };
}"""


@pytest.fixture(scope="module")
def times_shell(ui_shells, ui_shell_options):
    """A shell holding only `TIME_BOARD`, shared by the tests that write nothing."""
    own = ui_shells(**ui_shell_options)
    seed_times(own)
    return own


@pytest.mark.timeout(300, method="thread")
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_an_open_round_shows_its_bar_and_each_builds_time_on_a_click(times_shell, times_page,
                                                                     theme, width, height):
    page = times_page(times_shell, viewport={"width": width, "height": height})
    for name, plan in TIME_BOARD.items():
        if name == FEW_BUILDS:
            continue
        panel = time_panel(page, f"round/{name}")
        page.emulate_media(color_scheme=theme)
        row = panel.locator(f'[data-round-row="{name}"]')
        bar = row.locator("[data-round-time]")
        expect(bar).to_be_visible()
        # Work is left in each, so the bar runs to now: 30 hours, 124 and 200.
        opened = plan["opened"]
        took = f"{opened // 24}d {opened % 24}h" if opened % 24 else f"{opened // 24}d"
        expect(bar.locator(".ttook")).to_have_text(f"Has taken {took} so far")
        longest = bar.locator(".tlongest")
        expect(longest).to_have_text(re.compile(r"^Longest: \S.*\d(m|h|d)$"))
        expect(bar.get_by_role("img")).to_have_attribute(
            "aria-label", re.compile(rf"^{took}\. Longest: .+\.$"))

        marked = bar.evaluate(MARKED)
        # The longest thing is filled with the text colour, 4 px taller than the bar.
        assert abs(marked["taller"] - 4) < 0.6 and abs(marked["above"] - 2) < 0.6, marked
        assert marked["inside"] and abs(marked["covered"]) < 1.5, marked
        assert marked["filled"] == marked["text"] != marked["pale"], marked

        # Under the path: the bar, then the builds still with their builder, then the door
        # to each build's time.
        each = row.locator("[data-each-time]")
        show = each.get_by_role("button", name="Show each build's time")
        usual = row.locator(".path-usual")
        # The builds still with their builder, then each stage not yet commissioned.
        started = plan["landed"] + plan["stuck"] + plan["running"]
        expect(usual.locator("p")).to_have_count(plan["stuck"] + plan["running"]
                                                 + plan["planned"] - started)
        expect(usual).to_contain_text(re.compile(r"started 2h( \d\dm)? ago"))
        tops = [one.bounding_box()["y"] for one in (row.locator(".path-frame"), bar, usual, show)]
        assert tops == sorted(tops), tops

        expect(show).to_have_attribute("aria-expanded", "false")
        expect(each.locator(".trow")).to_have_count(0)
        show.click()
        hide = each.get_by_role("button", name="Hide each build's time")
        expect(hide).to_have_attribute("aria-expanded", "true")
        started = plan["landed"] + plan["stuck"] + plan["running"]
        rows = each.locator(".trow")
        # The design and each started build, the longest first, on one scale.
        expect(rows).to_have_count(started + 1)
        widths = rows.evaluate_all(
            "(found) => found.map((one) => one.querySelector('.ttrack').getBoundingClientRect().width)")
        assert widths == sorted(widths, reverse=True) and widths[0] > widths[-1], widths
        slug = name.split("/")[1]
        expect(each.locator('[data-time-of="design"] .tname')).to_have_text("the design")
        for n in range(1, started + 1):
            expect(each.locator(f'[data-time-of="B{n}"] .tname')).to_have_text(f"{slug}-build-{n}")
        if plan["landed"]:
            first = each.locator('[data-time-of="B1"]')
            expect(first.locator(".ttook")).to_have_text("6h")
            expect(first.locator(".tlongest")).to_have_text(re.compile(r"^Longest: \S.*, \d"))
            expect(first.locator(".tpart.mark")).to_have_count(1)
        if plan["stuck"]:
            stuck = each.locator(f'[data-time-of="B{plan["landed"] + 1}"]')
            expect(stuck.locator(".ttook")).to_have_text("3d")
            expect(stuck.locator(".tlongest")).to_have_text("Longest: nothing has happened, 3d")
            expect(stuck.locator('.tpart[data-part="quiet"]')).to_have_count(1)

        fits = panel.evaluate(FITS)
        assert fits == {"sideways": 0, "wide": []}, (name, fits)
        hide.click()
        expect(show).to_have_attribute("aria-expanded", "false")
        expect(each.locator(".trow")).to_have_count(0)
        expect(bar).to_be_visible()


def test_the_box_of_usual_times_opens_and_closes_by_keyboard_alone(times_shell, times_page):
    page = times_page(times_shell, viewport={"width": 1280, "height": 800})
    panel = time_panel(page, "")
    link = panel.get_by_role("button", name="How long does a build usually take?")
    expect(link).to_be_visible()
    expect(link).to_have_attribute("aria-expanded", "false")
    box = panel.locator(".usualbox")
    expect(box).to_have_count(0)
    # It stands beside the sentence and its controls, before them for the keyboard.
    expand = panel.get_by_role("button", name="Expand all")
    assert abs(link.bounding_box()["y"] - expand.bounding_box()["y"]) < 12
    panel.locator(".running").first.wait_for()
    page.locator("body").press("Tab")
    for _press in range(200):
        if link.evaluate("(el) => el.getRootNode().activeElement === el"):
            break
        page.keyboard.press("Tab")
    expect(link).to_be_focused()

    page.keyboard.press("Enter")
    hide = panel.get_by_role("button", name="Hide how long a build usually takes")
    expect(hide).to_have_attribute("aria-expanded", "true")
    expect(hide).to_be_focused()
    expect(box).to_be_visible()
    expect(box).to_have_attribute("data-usual", "known")
    expect(box.locator(".usuallead")).to_have_text(
        "A build usually takes about 5h 30m. The slowest part is waiting to be merged.")
    expect(box.locator(".trow .tname")).to_have_text([
        "Being built", "Waiting for its check", "Being checked", "Being fixed", "Waiting to be merged"])
    expect(box.locator('[data-usual-part="building"] .ttook')).to_have_text("2h")
    expect(box.locator('[data-usual-part="fixing"] .ttook')).to_have_text("not known yet")
    expect(box.locator('[data-usual-part="merging"] .ttook')).to_have_text("2h 30m")
    expect(box.locator(".trow.slow")).to_have_count(1)
    expect(box.locator(".trow.slow .tname")).to_have_text("Waiting to be merged")
    expect(box.locator(".usualfrom")).to_contain_text("From the newest 14 builds that landed.")
    # The box stands above the rows, under the sentence.
    tops = [one.bounding_box()["y"] for one in (
        panel.locator(".roundsbar"), box, panel.locator("[data-round-row]").first)]
    assert tops == sorted(tops), tops

    # The picker narrows it to one project: osprey has one landed build, too few to say.
    picker = panel.get_by_label("Project")
    picker.focus()
    picker.select_option("osprey")
    expect(box).to_have_attribute("data-usual", "few")
    expect(box).to_have_text("Too few builds have finished to say.")
    expect(box.locator(".trow")).to_have_count(0)
    picker.select_option("kestrel")
    expect(box.locator(".usualfrom")).to_contain_text("From the newest 13 builds that landed.")

    hide.focus()
    page.keyboard.press("Space")
    expect(box).to_have_count(0)
    expect(link).to_have_attribute("aria-expanded", "false")
    expect(link).to_be_focused()


#: The parts under an open round's door, in the order the document holds them, with the
#: top each is drawn at; and for the element holding the focus, the part it is in.
DOOR_PARTS = """(row) => [...row.querySelector('.door').children]
  .filter((one) => one.getClientRects().length)
  .map((one) => ({ part: one.className, top: one.getBoundingClientRect().top }))"""
FOCUSED_PART = """(row) => {
  let focused = row.getRootNode().activeElement;
  while (focused && focused.shadowRoot && focused.shadowRoot.activeElement) {
    focused = focused.shadowRoot.activeElement;
  }
  const door = row.querySelector('.door');
  if (!focused || !door.contains(focused)) return null;
  let part = focused;
  while (part.parentElement !== door) part = part.parentElement;
  return part.className;
}"""


@pytest.mark.parametrize("width,height", [(1280, 800), (390, 844)])
def test_an_open_round_s_parts_are_met_by_keyboard_and_reader_in_the_drawn_order(
        times_shell, times_page, width, height):
    page = times_page(times_shell, viewport={"width": width, "height": height})
    panel = time_panel(page, f"round/{SIX_BUILDS}")
    row = panel.locator(f'[data-round-row="{SIX_BUILDS}"]')
    expect(row.locator("[data-round-time]")).to_be_visible()
    row.get_by_role("button", name="Show each build's time").click()
    expect(row.locator("[data-each-time] .trow").first).to_be_visible()

    # A screen reader meets the parts in the document's order: the door's head, the path,
    # the round's bar, the builds still with their builder, each build's time.
    parts = row.evaluate(DOOR_PARTS)
    names = [one["part"] for one in parts]
    assert names == ["doorhead span", "path-frame", "tround", "path-usual", "teach"], parts
    tops = [one["top"] for one in parts]
    assert tops == sorted(tops), parts

    # Tab from the row's button meets each part that takes the focus in the same order.
    row.locator("[data-round-btn]").focus()
    met = []
    for _press in range(60):
        page.keyboard.press("Tab")
        part = row.evaluate(FOCUSED_PART)
        if part is None:
            if met:
                break
            continue
        if not met or met[-1] != part:
            met.append(part)
    drawn = [name for name in names if name in met]
    assert met == drawn, (met, names)
    assert met[0] == "doorhead span" and met[-1] == "teach", met


def test_a_project_usual_times_address_selects_the_project(times_shell, times_page):
    panel = time_panel(times_page(times_shell), "usual/osprey")
    expect(panel.get_by_text("Too few builds have finished to say.", exact=True)).to_be_visible()
    expect(panel.get_by_role("combobox", name="Project")).to_have_value("osprey")


def test_an_open_round_keeps_its_bar_and_its_place_when_a_board_arrives(
        ui_shells, ui_shell_options, times_page):
    own = ui_shells(**ui_shell_options)
    seed_times(own)
    page = times_page(own, viewport={"width": 1280, "height": 800})
    panel = time_panel(page, "usual")
    box = panel.locator(".usualbox")
    expect(box).to_have_attribute("data-usual", "known")
    button = panel.locator(f'[data-round-btn="{SIX_BUILDS}"]')
    button.click()
    expect(button).to_have_attribute("aria-expanded", "true")
    row = panel.locator(f'[data-round-row="{SIX_BUILDS}"]')
    each = row.locator("[data-each-time]")
    each.get_by_role("button", name="Show each build's time").click()
    hide = each.get_by_role("button", name="Hide each build's time")
    expect(each.locator(".trow")).to_have_count(6)
    page.wait_for_function(
        """(el) => { el.scrollIntoView({ block: "center" }); return window.scrollY > 0; }""",
        arg=hide.element_handle())
    hide.focus()
    top = hide.evaluate("(el) => el.getBoundingClientRect().top")

    asks = panel.locator(".nowasks .nowhead .n")
    expect(asks).to_have_text("0")
    with page_kit.under(own):
        asking.ask(ONE_BUILD, "Which build comes first?", by="scout", origin="comms:1")
        asking.ask(SIX_BUILDS, "Which lantern ships first?", by="scout", origin="comms:2")
    expect(asks).to_have_text("2", timeout=20_000)

    # The round, its bar, each build's time and the box are all still open, and what was
    # focused has not moved on the screen.
    expect(button).to_have_attribute("aria-expanded", "true")
    expect(row.locator("[data-round-time] .ttook")).to_have_text("Has taken 5d 4h so far")
    expect(each.locator(".trow")).to_have_count(6)
    expect(hide).to_be_focused()
    expect(box).to_have_attribute("data-usual", "known")
    assert abs(hide.evaluate("(el) => el.getBoundingClientRect().top") - top) <= 1


#: The usage words a page server with usage gives for the kit's repo, as usage would.
USAGE = {"kestrel": {
    "text": "usually 0.1 to 0.5 of the 100 points of Spare's week, if it all ran there; "
            "usually 0.2 to 1.4 of the 100 points of Day's week, if it all ran there; "
            "cloud checks not counted",
    "title": "Usual usage from 40 of the last 93 landed builds; 53 left out, as not every "
             "run of theirs was counted: builds made outside the queue are not counted, nor "
             "are runs with no token count. Cloud checks not counted: rounds sends them "
             "where no run record is kept."}}


def with_usage(page, repos=USAGE, builds=None) -> None:
    """Answer each read of the board with the page server's, with `repos` as its usual
    usage and `builds` as the ranges saved for its open builds."""

    def handle(route) -> None:
        response = route.fetch()
        body = response.json()
        if isinstance(body, dict) and "rounds" in body:
            body["usual_usage"] = repos
            if builds is not None:
                body["build_usage"] = builds
        route.fulfill(response=response, json=body)

    page.route("**/m/rounds/api/rounds", handle)


#: Each usage line of the open rounds' paths that runs out of its row, and whether the page
#: scrolls sideways.
USAGE_FITS = """(panel) => {
  const wide = [];
  for (const row of panel.shadowRoot.querySelectorAll("[data-round-row][data-open]")) {
    const frame = row.getBoundingClientRect();
    for (const one of row.querySelectorAll(".path-usual p")) {
      const box = one.getBoundingClientRect();
      if (box.left < frame.left - 0.5 || box.right > frame.right + 0.5
          || one.scrollWidth > one.clientWidth + 0.5) wide.push(one.textContent);
    }
  }
  const page = document.scrollingElement;
  return { sideways: page.scrollWidth - page.clientWidth, wide };
}"""


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width,height,zoom", [(1440, 900, 1), (390, 844, 1), (390, 844, 2)])
def test_a_stage_not_yet_commissioned_shows_its_usual_time_and_usage(
        times_shell, times_page, theme, width, height, zoom):
    page = times_page(times_shell, viewport={"width": width, "height": height})
    with_usage(page)
    page.emulate_media(color_scheme=theme)
    panel = time_panel(page, f"round/{SIX_BUILDS}")
    if zoom != 1:
        # Large text: the whole page drawn twice as large.
        page.evaluate("(zoom) => { document.documentElement.style.zoom = String(zoom); }", zoom)
    row = panel.locator(f'[data-round-row="{SIX_BUILDS}"]')
    planned = row.locator(".path-usual p", has_text="not commissioned yet")
    expect(planned).to_have_count(1)
    expect(planned).to_have_text(re.compile(
        r"^time-six-build-6 not commissioned yet, (usual time not known yet|a guess: built in .+"
        r"|usually built in .+) · usually 0\.1 to 0\.5 of the 100 points of Spare's week, if "
        r"it all ran there; usually 0\.2 to 1\.4 of the 100 points of Day's week, if it all ran "
        r"there; cloud checks not counted$"))
    expect(planned).to_have_attribute("title", re.compile(
        r"Usual usage from 40 of the last 93 landed builds; 53 left out"))
    # A build with its builder keeps its own words, with no usage of today's range.
    running = row.locator(".path-usual p", has_text="started")
    expect(running).to_have_count(1)
    expect(running).not_to_contain_text("points")
    fits = panel.evaluate(USAGE_FITS)
    # Twice as large, the page's other parts may scroll sideways; the words still wrap.
    assert fits["wide"] == [] and (zoom != 1 or fits["sideways"] == 0), fits


def test_a_repo_with_too_few_builds_reads_both_as_not_known_yet(times_shell, times_page):
    page = times_page(times_shell, viewport={"width": 1280, "height": 800})
    panel = time_panel(page, f"round/{SIX_BUILDS}")
    planned = panel.locator(f'[data-round-row="{SIX_BUILDS}"] .path-usual p',
                            has_text="not commissioned yet")
    expect(planned).to_have_text("time-six-build-6 not commissioned yet, usual time not known "
                                 "yet · usual usage not known yet")
    expect(planned).to_have_attribute("title", re.compile(
        r"after 20 builds; it has 13\. A usual usage is shown from 20 landed builds with every "
        r"run counted; none is on record yet\."))


#: The ranges saved for the six-build round's open builds: the one not started has a
#: range, the one its builder has has none saved.
SAVED = {f"{SIX_BUILDS}:B4": {
    "text": "usually 0.2 to 0.8 of the 100 points of Spare's week, if it all ran there; "
            "Day: rate not steady yet; cloud checks not counted",
    "title": "Usual usage from 30 of the last 31 landed builds; 1 left out, as not every run "
             "of theirs was counted: builds made outside the queue are not counted, nor are "
             "runs with no token count. Cloud checks not counted: rounds sends them where no "
             "run record is kept."},
    f"{SIX_BUILDS}:B5": {"text": "no guess was saved", "title": ""}}


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width,height,zoom", [(1440, 900, 1), (390, 844, 1), (390, 844, 2)])
def test_a_commissioned_build_shows_the_range_saved_for_it_started_or_not(
        times_shell, times_page, theme, width, height, zoom):
    page = times_page(times_shell, viewport={"width": width, "height": height})
    with_usage(page, builds=SAVED)
    page.emulate_media(color_scheme=theme)
    panel = time_panel(page, f"round/{SIX_BUILDS}")
    if zoom != 1:
        page.evaluate("(zoom) => { document.documentElement.style.zoom = String(zoom); }", zoom)
    usual = panel.locator(f'[data-round-row="{SIX_BUILDS}"] .path-usual')
    waiting = usual.locator("p", has_text="no start recorded")
    expect(waiting).to_have_text(re.compile(
        r"^time-six-build-4 commissioned 3d ago, no start recorded, (usual time not known yet|a "
        r"guess: built in .+|usually built in .+) · usually 0\.2 to 0\.8 of the 100 points of "
        r"Spare's week, if it all ran there; Day: rate not steady yet; cloud checks not "
        r"counted$"))
    expect(waiting).to_have_attribute("title", re.compile(r"from 30 of the last 31 landed"))
    running = usual.locator("p", has_text="started")
    expect(running).to_have_text(re.compile(r"^time-six-build-5 started 2h( \d\dm)? ago, .+ · no "
                                            r"guess was saved$"))
    # The stage not yet commissioned keeps today's range, not a saved one.
    expect(usual.locator("p", has_text="not commissioned yet")).to_contain_text(
        "usually 0.1 to 0.5 of the 100 points of Spare's week")
    fits = panel.evaluate(USAGE_FITS)
    assert fits["wide"] == [] and (zoom != 1 or fits["sideways"] == 0), fits


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_the_range_saved_for_a_commissioned_build_cuts_off_no_text(
        ui_shells, ui_shell_options, ui_contexts, ui_render):
    """The render test of the ranges saved for a round's open builds: one not started with
    a range and an account with no steady rate, one with its builder and no guess saved."""
    own = ui_shells(**ui_shell_options)
    seed_times(own)
    page = ui_contexts(own, viewport={"width": 1280, "height": 900}).pages[0]
    with_usage(page, builds=SAVED)
    panel = time_panel(page, f"round/{SIX_BUILDS}")
    expect(panel.locator(f'[data-round-row="{SIX_BUILDS}"] .path-usual p',
                         has_text="no guess was saved")).to_have_count(1)
    ui_render(page, module="rounds", route=f"round/{SIX_BUILDS}")


#: The words of the six-build round's landed builds, by stage: one judged, with a cloud
#: check and an account whose rate is not steady; one whose runs weren't all counted; one
#: with no saved guess.
LANDED = {
    "B1": {"text": "inside its usual range: about 0.3 of the 100 points of Spare's week, if "
                   "it had all run there (usual: 0.1 to 0.5); Day: rate not steady yet; cloud "
                   "checks not counted",
           "title": "Judged by its size against the usual range saved at its commission, "
                    "from 30 of the last 31 landed builds."},
    "B2": {"text": "not known: at least 0.2 of the 100 points of Spare's week, if it had all "
                   "run there (usual: 0.1 to 0.5)",
           "title": "A lower bound: 2 of its 6 runs were not counted, so the build's total "
                    "is at least its counted part, which is what each figure shows."},
    "B3": {"text": "about 0.4 of the 100 points of Spare's week, if it had all run there; no "
                   "guess was saved",
           "title": "No usual range was saved at its commission, so it is not judged."},
}


#: More words for the six-build round's three landed builds, so that each way a landed
#: build reads is drawn once: above on two accounts, below, above with runs not counted
#: and a cloud check; a guess with no range, no steady rate, and inside with a lower
#: figure on two accounts.
MORE_LANDED = {
    "B1": {"text": "above its usual range: about 0.9 of the 100 points of Spare's week, if it "
                   "had all run there (usual: 0.1 to 0.5); about 1.8 of the 100 points of "
                   "Day's week, if it had all run there (usual: 0.2 to 1.0)",
           "title": "Judged by its size against the usual range saved at its commission, "
                    "from 30 of the last 31 landed builds. Each figure is in points of that "
                    "account's week at today's typical rate, the range saved for it too, as "
                    "if the whole build had run there; a build that ran on several accounts "
                    "used part of each, and the parts are never added."},
    "B2": {"text": "below its usual range: under 0.1 of the 100 points of Spare's week, if it "
                   "had all run there (usual: 0.1 to 0.5)", "title": ""},
    "B3": {"text": "above its usual range: at least 0.7 of the 100 points of Spare's week, if "
                   "it had all run there (usual: 0.1 to 0.5); cloud checks not counted",
           "title": "A lower bound: 1 of its 5 runs was not counted, so the build's total is "
                    "at least its counted part, which is what each figure shows. Cloud checks "
                    "not counted: rounds sent 1 check to the cloud, where no run record is "
                    "kept."},
}
LAST_LANDED = {
    "B1": {"text": "about 0.2 of the 100 points of Spare's week, if it had all run there; no "
                   "usual range was known yet",
           "title": "The usual range saved at its commission needed 20 landed builds with "
                    "every run counted and had 7, so it is not judged."},
    "B2": {"text": "inside its usual range; Day: rate not steady yet", "title": ""},
    "B3": {"text": "inside its usual range: under 0.1 of the 100 points of Spare's week, if "
                   "it had all run there (usual: under 0.1 to 0.2); about 0.1 of the 100 "
                   "points of Day's week, if it had all run there (usual: under 0.1 to 0.3)",
           "title": ""},
}


def with_landed(target, landed=LANDED, builds=None, *, name=SIX_BUILDS, lines=None) -> None:
    """Answer each read of the board on `target` (a page or a whole context) with the page
    server's, with `landed`'s words for the round `name`'s landed builds, by their
    stage: those among its recent ones, or, with `lines` (each stage's commission line),
    those builds however long ago they were acted on; and `builds` as the ranges saved
    for its open builds."""

    def handle(route) -> None:
        response = route.fetch()
        body = response.json()
        if isinstance(body, dict) and "rounds" in body:
            body["usual_usage"] = USAGE
            if builds is not None:
                body["build_usage"] = builds
            given = ({stage: line for stage, line in lines.items()} if lines is not None
                     else {one["stage"]: one["build"] for one in body.get("recent", ())
                           if one["round"] == name and (one.get("on") or {}).get("step")
                           == "landed"})
            body["landed_usage"] = {f"{name}:{stage}:{line}": landed[stage]
                                    for stage, line in given.items() if stage in landed}
        route.fulfill(response=response, json=body)

    target.route("**/m/rounds/api/rounds", handle)


def commission_lines(own, name) -> dict[str, int]:
    """The line of each stage's newest commission in the round `name` under `own`."""
    project, slug = name.split("/")
    with page_kit.under(own):
        history = log.read_round(log.round_log(
            page_kit.shell_home(own) / f"{project}-notes" / "rounds" / slug))
    return {one["stage"]: one["n"] for one in history
            if one.get("type") == "build.commissioned"}


#: The key under which a test keeps the landed words every context of it is given.
LANDED_SEED = pytest.StashKey[tuple]()


@pytest.fixture
def ui_contexts(ui_contexts, request):
    """The kit's contexts; for a test that keeps landed words under `LANDED_SEED`, each
    context it opens, the fresh ones a render's shots open too, answers the board with
    them (`with_landed`)."""

    def context(*args, **kwargs):
        made = ui_contexts(*args, **kwargs)
        seed = request.node.stash.get(LANDED_SEED, None)
        if seed is not None:
            landed, builds, name, lines = seed
            with_landed(made, landed, builds, name=name, lines=lines)
        return made

    return context


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width,height,zoom", [(1440, 900, 1), (390, 844, 1), (390, 844, 2)])
def test_a_landed_build_says_how_it_held_against_the_range_saved_for_it(
        times_shell, times_page, theme, width, height, zoom):
    page = times_page(times_shell, viewport={"width": width, "height": height})
    with_landed(page, builds=SAVED)
    page.emulate_media(color_scheme=theme)
    panel = time_panel(page, f"round/{SIX_BUILDS}")
    if zoom != 1:
        page.evaluate("(zoom) => { document.documentElement.style.zoom = String(zoom); }", zoom)
    usual = panel.locator(f'[data-round-row="{SIX_BUILDS}"] .path-usual')
    for n, words in enumerate(LANDED.values(), start=1):
        said = usual.locator("p", has_text=f"time-six-build-{n} landed:")
        expect(said).to_have_text(f"time-six-build-{n} landed: {words['text']}")
        expect(said).to_have_attribute("title", words["title"])
    # The open builds keep the range saved for them, and no landed build shows a range
    # saved or today's.
    expect(usual.locator("p", has_text="landed:")).to_have_count(3)
    expect(usual.locator("p", has_text="no start recorded")).to_contain_text(
        "usually 0.2 to 0.8 of the 100 points of Spare's week")
    expect(usual.locator("p", has_text="landed").filter(has_text="usually")).to_have_count(0)
    fits = panel.evaluate(USAGE_FITS)
    # Twice as large, the page's other parts may scroll sideways; the words still wrap.
    assert fits["wide"] == [] and (zoom != 1 or fits["sideways"] == 0), fits


def test_a_landed_build_of_an_older_server_or_with_no_usage_says_nothing_of_usage(
        times_shell, times_page):
    page = times_page(times_shell, viewport={"width": 1280, "height": 800})
    # The real server with no usage words for a landed build: none are drawn.
    panel = time_panel(page, f"round/{SIX_BUILDS}")
    usual = panel.locator(f'[data-round-row="{SIX_BUILDS}"] .path-usual')
    expect(usual.locator("p", has_text="not commissioned yet")).to_have_count(1)
    expect(usual.locator("p", has_text="landed")).to_have_count(0)


def test_a_landed_builds_strip_card_gives_its_words_on_hover(times_shell, times_page):
    page = times_page(times_shell, viewport={"width": 1440, "height": 900})
    with_landed(page)
    page.goto("/m/rounds/")
    panel = page.locator("#moxi-panel > moxi-rounds-page")
    cards = panel.locator(".strip .card", has_text="time-six")
    landed = cards.filter(has=page.locator(".on", has_text="landed"))
    expect(landed).to_have_count(3)
    titles = {one.get_attribute("title") for one in landed.all()}
    assert {f"{one['text']}. {one['title']}" for one in LANDED.values()} >= titles - {None}
    assert titles - {None}
    # A card of a build not landed has no title.
    for one in cards.all():
        if "landed" not in (one.locator(".on").text_content() or ""):
            assert one.get_attribute("title") is None


#: Every way a landed build reads, one to each landed build of the twelve-build round.
EVERY_LANDED = {f"B{n}": words for n, words in enumerate(
    [*LANDED.values(), *MORE_LANDED.values(), *LAST_LANDED.values()], start=1)}


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_the_words_of_a_landed_build_cut_off_no_text(
        ui_shells, ui_shell_options, ui_contexts, ui_render, request):
    """The render test of a round's landed builds' usage, each way it reads, in one case,
    on the twelve-build round: inside, above on two accounts, below, above and not known
    with runs not counted, no saved guess, a guess with no range and no steady rate; a
    cloud check on two. Every context it is drawn in, each shot's too, is given the
    words."""
    own = ui_shells(**ui_shell_options)
    seed_times(own)
    request.node.stash[LANDED_SEED] = (EVERY_LANDED, None, TWELVE_BUILDS,
                                       commission_lines(own, TWELVE_BUILDS))
    page = ui_contexts(own, viewport={"width": 1280, "height": 900}).pages[0]
    panel = time_panel(page, f"round/{TWELVE_BUILDS}")
    expect(panel.locator(f'[data-round-row="{TWELVE_BUILDS}"] .path-usual p',
                         has_text="landed:")).to_have_count(len(EVERY_LANDED))
    ui_render(page, module="rounds", route=f"round/{TWELVE_BUILDS}")


def test_every_context_of_a_landed_builds_render_gets_its_words(
        ui_shells, ui_shell_options, ui_contexts, request):
    """A shot's fresh context, opened after the test's first page, is given the words
    too."""
    own = ui_shells(**ui_shell_options)
    seed_times(own)
    request.node.stash[LANDED_SEED] = (EVERY_LANDED, None, TWELVE_BUILDS,
                                       commission_lines(own, TWELVE_BUILDS))
    ui_contexts(own, viewport={"width": 1280, "height": 900})
    later = ui_contexts(own, viewport={"width": 390, "height": 844}, color_scheme="dark")
    panel = time_panel(later.pages[0], f"round/{TWELVE_BUILDS}")
    expect(panel.locator(f'[data-round-row="{TWELVE_BUILDS}"] .path-usual p',
                         has_text="landed:")).to_have_count(len(EVERY_LANDED))


def test_a_landed_build_off_the_strip_says_how_it_held_on_its_round(times_shell, times_page):
    """The twelve-build round's landed builds are older than the strip's acts, and its
    page still says how each held."""
    page = times_page(times_shell, viewport={"width": 1440, "height": 900})
    with_landed(page, EVERY_LANDED, name=TWELVE_BUILDS,
                lines=commission_lines(times_shell, TWELVE_BUILDS))
    page.goto("/m/rounds/")
    expect(page.locator("#moxi-panel > moxi-rounds-page").locator(".strip .card").first
           ).to_be_visible()
    panel = time_panel(page, f"round/{TWELVE_BUILDS}")
    said = panel.locator(f'[data-round-row="{TWELVE_BUILDS}"] .path-usual p',
                         has_text="time-twelve-build-1 landed:")
    expect(said).to_have_text(f"time-twelve-build-1 landed: {LANDED['B1']['text']}")


def popover(panel):
    return panel.locator(".pop")


def focus_by_tab(page, panel, locator, *, most=300) -> None:
    """Press Tab until `locator`, in `panel`'s shadow root, holds the focus."""
    handle = locator.element_handle()
    for _ in range(most):
        if panel.evaluate("(panel, one) => panel.shadowRoot.activeElement === one"
                          " || document.activeElement === one", handle):
            return
        page.keyboard.press("Tab")
    raise AssertionError("Tab never reached it")


def test_a_landed_builds_words_and_longer_form_open_by_keyboard_alone(times_shell, times_page):
    page = times_page(times_shell, viewport={"width": 1440, "height": 900})
    with_landed(page)
    page.goto("/m/rounds/")
    panel = page.locator("#moxi-panel > moxi-rounds-page")
    card = panel.locator(".strip .card", has_text="time-six").filter(
        has=page.locator(".on", has_text="landed")).first
    expect(card).to_be_visible()
    focus_by_tab(page, panel, card)
    page.keyboard.press("Enter")
    usage = popover(panel).locator(".sec", has=page.locator("h3", has_text="Usage"))
    expect(usage).to_be_visible()
    words = [one for one in LANDED.values() if one["text"] in (usage.text_content() or "")]
    assert len(words) == 1, usage.text_content()
    [words] = words
    expect(usage).not_to_contain_text(words["title"])
    more = usage.get_by_role("button", name="How to read this figure")
    focus_by_tab(page, panel, more)
    page.keyboard.press("Enter")
    expect(usage).to_contain_text(words["title"])


def test_a_landed_builds_words_and_longer_form_open_by_touch_on_a_phone(
        times_shell, ui_times):
    page = ui_times.context(times_shell, has_touch=True, is_mobile=True,
                            viewport={"width": 390, "height": 844}).pages[0]
    # Of the five builds the phone lists, the few-build round's landed one.
    with_landed(page, {"B1": LANDED["B1"]}, name=FEW_BUILDS)
    page.goto("/m/rounds/")
    panel = page.locator("#moxi-panel > moxi-rounds-page")
    # The phone's recent entries draw the words as text.
    recent = panel.locator(".recent .usage")
    expect(recent.first).to_be_visible()
    expect(recent).to_have_text([f"B1 landed: {LANDED['B1']['text']}"])
    page.unroute("**/m/rounds/api/rounds")
    with_landed(page)
    panel = time_panel(page, f"round/{SIX_BUILDS}")
    row = panel.locator(f'[data-round-row="{SIX_BUILDS}"]')
    row.locator('[data-path-stage="B1"]').get_by_role(
        "button", name=re.compile(r": build record$")).tap()
    usage = panel.locator(".sheet .sec", has=page.locator("h3", has_text="Usage"))
    expect(usage).to_contain_text(f"B1 landed: {LANDED['B1']['text']}")
    usage.get_by_role("button", name="How to read this figure").tap()
    expect(usage).to_contain_text(LANDED["B1"]["title"])
    assert page.evaluate("document.documentElement.scrollWidth") <= 390


def test_a_closed_rounds_landed_build_reads_its_words_where_the_round_is_opened(
        ui_shells, ui_shell_options, ui_contexts):
    """A closed round has no path: its card, where it is opened, gives the words of each
    of its landed builds on the strip, their longer form behind the section's button."""
    own = ui_shells(**ui_shell_options)
    seed_times(own)
    with page_kit.under(own):
        log.append(log.round_log(page_kit.shell_home(own) / "kestrel-notes" / "rounds"
                                 / "time-six"), "round.closed", {}, by="lead")
    page = ui_contexts(own, viewport={"width": 1440, "height": 900}).pages[0]
    with_landed(page)
    page.goto("/m/rounds/")
    panel = page.locator("#moxi-panel > moxi-rounds-page")
    fold = panel.locator(".closedfold button")
    expect(fold).to_be_visible()
    fold.click()
    panel.locator(f'.line.closed button[data-name="{SIX_BUILDS}"]').click()
    usage = popover(panel).locator(".sec", has=page.locator("h3", has_text="Usage"))
    expect(usage).to_have_count(3)
    for n, words in enumerate(LANDED.values(), start=1):
        one = usage.filter(has_text=f"B{n} landed: {words['text']}")
        expect(one).to_have_count(1)
        one.get_by_role("button", name="How to read this figure").click()
        expect(one).to_contain_text(words["title"])


def test_an_open_page_gives_a_builds_landed_words_in_place_of_its_range_with_no_reload(
        ui_shells, ui_shell_options, ui_contexts):
    own = ui_shells(**ui_shell_options)
    seed_times(own)
    page = ui_contexts(own, viewport={"width": 1440, "height": 900}).pages[0]
    landed = {"B4": {"text": "above its usual range: about 0.9 of the 100 points of Spare's "
                             "week, if it had all run there (usual: 0.2 to 0.8)",
                     "title": "Judged by its size against the usual range saved at its "
                              "commission, from 30 of the last 31 landed builds."}}
    with_landed(page, landed, builds=SAVED)
    panel = time_panel(page, f"round/{SIX_BUILDS}")
    usual = panel.locator(f'[data-round-row="{SIX_BUILDS}"] .path-usual')
    saved = usual.locator("p", has_text=SAVED[f"{SIX_BUILDS}:B4"]["text"])
    expect(saved).to_have_count(1)
    expect(usual.locator("p", has_text="time-six-build-4 landed:")).to_have_count(0)
    page.evaluate("() => { window.notReloaded = true; }")

    # The stuck build lands while the page is open.
    with page_kit.under(own):
        log.append(log.round_log(page_kit.shell_home(own) / "kestrel-notes" / "rounds"
                                 / "time-six"),
                   "finish.done", {"stage": "B4", "tip": "4" * 40}, by="lead")

    expect(usual.locator("p", has_text="time-six-build-4 landed:")).to_have_text(
        f"time-six-build-4 landed: {landed['B4']['text']}", timeout=60_000)
    expect(saved).to_have_count(0)
    assert page.evaluate("() => window.notReloaded === true")


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_the_usual_usage_of_a_stage_not_yet_commissioned_cuts_off_no_text(
        ui_shells, ui_shell_options, ui_contexts, ui_render):
    """The render test of a stage's usual time and usage before its commission, on the
    path of a round with six builds, one not yet commissioned."""
    own = ui_shells(**ui_shell_options)
    seed_times(own)
    page = ui_contexts(own, viewport={"width": 1280, "height": 900}).pages[0]
    with_usage(page)
    panel = time_panel(page, f"round/{SIX_BUILDS}")
    expect(panel.locator(f'[data-round-row="{SIX_BUILDS}"] .path-usual p',
                         has_text="points of")).to_have_count(1)
    ui_render(page, module="rounds", route=f"round/{SIX_BUILDS}")


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_the_time_parts_cut_off_no_text_at_any_width(ui_shells, ui_shell_options, ui_contexts,
                                                     ui_render, pytestconfig):
    """The render test of the time parts: each build's time for a round with one, six and
    twelve builds, and the box of usual times with enough builds and with too few."""
    own = ui_shells(**ui_shell_options)
    seed_times(own)
    page = ui_contexts(own, viewport={"width": 1280, "height": 900}).pages[0]
    panel = time_panel(page, f"times/{SIX_BUILDS}")
    expect(panel.locator(f'[data-round-row="{SIX_BUILDS}"] [data-each-time] .trow')).to_have_count(6)
    selected = set(pytestconfig.getoption("--ui-shot-pages").split(",")) - {""}
    shots = bool(pytestconfig.getoption("--ui-shots"))
    for route in (*(f"times/{name}" for name in (ONE_BUILD, SIX_BUILDS, TWELVE_BUILDS)),
                  "usual", "usual/osprey"):
        if shots and selected and f"rounds:{route}" not in selected:
            continue
        ui_render(page, module="rounds", route=route, fixed_text=True)


# --- the kit's boxes, buttons and pickers -----------------------------------------------

#: Each of a style's values with the page's tokens read through a probe in its shadow root.
TOKEN = """(panel, [prop, value]) => {
  const probe = document.createElement("div");
  probe.style.setProperty(prop, value);
  panel.shadowRoot.append(probe);
  const read = getComputedStyle(probe).getPropertyValue(prop);
  probe.remove();
  return read;
}"""


def style(locator, prop: str) -> str:
    return locator.evaluate("(el, prop) => getComputedStyle(el).getPropertyValue(prop)", prop)


def test_the_pages_boxes_buttons_and_pickers_have_the_kits_look(shell, ui_page):
    panel = panel_of(ui_page)
    expand = panel.get_by_role("button", name="Expand all")
    expect(expand).to_be_visible()
    strong = panel.evaluate(TOKEN, ["border-top-color", "var(--moxi-border-strong)"])
    large = panel.evaluate(TOKEN, ["border-top-left-radius", "var(--moxi-radius-lg)"])
    for box in (panel.locator(".runbox"), panel.locator("[data-round-row]").first, panel.locator(".strip .card").first):
        expect(box).to_be_visible()
        assert style(box, "border-top-color") == strong, box
        assert style(box, "border-top-left-radius") == large, box
    # The waiting cards, as the stuck ones, keep the colour of their edges and take the corners.
    ask = panel.locator(".nowcard.ask").first
    assert style(ask, "border-top-color") == panel.evaluate(TOKEN, ["border-top-color", "var(--moxi-state-yours)"])
    assert style(ask, "border-top-left-radius") == large
    # The plain buttons are the kit's, beside their own class; the picker is the kit's field.
    for button in (expand, panel.get_by_role("button", name="Collapse all"),
                   ask.get_by_role("button", name="Answer")):
        expect(button).to_have_class(re.compile(r"\bbtn\b.*\bmoxi-button\b"))
        assert style(button, "min-height") == "32px"
        assert style(button, "border-top-color") == strong
    picker = panel.get_by_label("Project")
    assert picker.bounding_box()["height"] == 36
    assert style(picker, "border-top-color") == strong
    # In a popover: the act filled with the accent is the kit's primary.
    ask.get_by_role("button", name="Answer").click()
    pop = panel.locator(".pop")
    pop.get_by_role("button", name=re.compile(r"^old")).click()
    add = pop.get_by_role("button", name="Add to answers")
    expect(add).to_have_class(re.compile(r"\bmoxi-primary\b"))
    assert style(add, "background-color") == panel.evaluate(TOKEN, ["background-color", "var(--moxi-accent)"])
