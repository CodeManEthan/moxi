"""The Settings page's time on the full install: opened at its own address, the module it
shows (the core) draws within 2 s, and every listed module's section is read within 4 s
(5 s on Windows). Both are measured in the browser from the moment the page was opened
(the navigation's start), checked at each animation frame.

A `browser` and `slow` test: a plain pytest run leaves it out; `pytest -m slow -s` runs
it and prints both times with the machine's load. It is also `timed`, so `moxi-dev check`
holds it back and `moxi-dev timed` runs it."""

from __future__ import annotations

import os
import sys

import pytest
from moxi import modules
from moxi_dev.testing import timed_slack

pytestmark = [pytest.mark.browser, pytest.mark.slow, pytest.mark.timed,
              pytest.mark.timeout(120, method="thread")]

#: Every module of the repository: the full install.
FULL = ("cache", "comms", "connector", "launcher", "loadout", "notes", "projects", "publishing",
        "repo", "rounds", "secrets", "services", "sessions", "slots", "tunnel", "turns", "ui", "usage")
DRAWN_S = 2.0
#: 27 listed modules, each section one `moxi config <module> show --json`, four at a time.
#: On Linux the full read took 1.3 to 1.6 s on a 16-core machine at load 7: about three
#: times the slowest, so a loaded machine passes, and a section that waits out its run's
#: 10 s limit, or reads grown several times slower, fails. On Windows each child starts
#: about six times slower (Python's own start and the core's CLI), and an idle 8-core
#: machine read in 7.7 to 8.0 s: 5 s times CI's timed slack of 2 still fails a section
#: that waits out its 10 s limit there.
READ_S = 5.0 if sys.platform == "win32" else 4.0
WAIT_MS = 60_000

# Start before the page's scripts so these times come from the browser's first matching
# frames, even if Playwright is late to ask for the result.
MARKS = """(() => {
  if (window !== window.top) return;
  const marks = {};
  const find = root => {
    const hit = root.querySelector("moxi-ui-settings");
    if (hit) return hit;
    for (const element of root.querySelectorAll("*")) {
      const found = element.shadowRoot ? find(element.shadowRoot) : null;
      if (found) return found;
    }
    return null;
  };
  const sample = () => {
    const root = find(document)?.shadowRoot;
    if (root) {
      if (marks.drawn === undefined
          && root.querySelector('[data-part=pane][data-module="moxi"] [data-part=foot]')) {
        marks.drawn = performance.now();
      }
      const list = root.querySelector("[data-part=list]");
      if (marks.read === undefined && list && !list.hasAttribute("data-reading")) {
        marks.read = performance.now();
        marks.listed = [...list.querySelectorAll("a[data-list]")].map(link => link.dataset.list);
      }
    }
    if (marks.drawn !== undefined && marks.read !== undefined) window.__settingsMarks = marks;
    else requestAnimationFrame(sample);
  };
  requestAnimationFrame(sample);
})()"""


@pytest.mark.skipif(not {m.name for m in modules.scan()} >= set(FULL),
                    reason="the full install's time: not every module is installed")
def test_on_the_full_install_the_shown_module_draws_within_2_s_and_every_section_is_read_within_4_s(ui_page,
                                                                                                     timed_reading):
    ui_page.add_init_script(MARKS)
    ui_page.goto("/m/ui/settings", wait_until="commit")
    marks = ui_page.wait_for_function("() => window.__settingsMarks", timeout=WAIT_MS).json_value()
    drawn_s, read_s = marks["drawn"] / 1000, marks["read"] / 1000
    load = ", ".join(f"{one:.1f}" for one in os.getloadavg()) if hasattr(os, "getloadavg") else "unknown"
    print(f"\nSettings on the full install ({len(marks['listed'])} modules listed): the core drawn at "
          f"{drawn_s * 1000:.0f} ms, every section read at {read_s * 1000:.0f} ms (load {load})")
    timed_reading(*max((drawn_s, DRAWN_S), (read_s, READ_S), key=lambda pair: pair[0] / pair[1]), "s")
    assert {"moxi", "ui", "launcher", "comms", "sessions", "turns", "usage"} <= set(marks["listed"])
    assert drawn_s < DRAWN_S * timed_slack()
    assert read_s < READ_S * timed_slack()
