"""Home keeps its last Projects answer while a reconnected section refreshes."""

import re

import pytest
from playwright.sync_api import expect
from test_browser_home_projects import SEED_ROWS, _row_section, _seed_timed
from test_browser_home_projects import desk_shell as desk_shell

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread")]


def test_projects_keep_their_cards_until_the_read_after_a_move_answers(desk_shell, ui_contexts):
    _seed_timed(desk_shell)
    page = ui_contexts(desk_shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.add_init_script("""(() => {
      const fetchReal = window.fetch.bind(window);
      window.projectReads = [];
      window.fetch = (input, init) => {
        if (new URL(input, location.href).pathname !== "/m/projects/api/projects") return fetchReal(input, init);
        return new Promise((resolve) => window.projectReads.push((status) =>
          resolve(status === 404 ? Response.json({}, {status}) : fetchReal(input, init))));
      };
    })()""")
    page.goto("/m/ui/")
    section = _row_section(page)
    all_projects = section.get_by_role("link", name=re.compile(r"^All \d+ projects?$"))

    def reading():
        page.wait_for_function("() => window.projectReads.length === 1", timeout=5_000)

    reading()
    expect(section.get_by_role("heading", name="Projects")).to_have_count(0)
    page.evaluate("() => { window.projectReads.shift()(); }")
    expect(all_projects).to_have_text("All 5 projects")
    first = section.get_by_role("link", name=re.compile(r"delta\.web"))
    expect(first).to_be_visible()

    section.evaluate("""(node) => {
      const parent = node.parentElement;
      node.remove();
      parent.append(node);
    }""")
    reading()
    expect(all_projects).to_have_text("All 5 projects")
    expect(first).to_be_visible()

    _seed_timed(desk_shell, rows=SEED_ROWS[:1])
    page.evaluate("() => { window.projectReads.shift()(); }")
    expect(all_projects).to_have_text("All 1 project")
    expect(section.get_by_role("link", name=re.compile(r"alpha-old"))).to_be_visible()
    expect(first).to_have_count(0)

    page.evaluate("document.dispatchEvent(new Event('moxi-projects-changed'))")
    reading()
    page.evaluate("() => { window.projectReads.shift()(404); }")
    expect(section.get_by_role("heading", name="Projects")).to_have_count(0)
