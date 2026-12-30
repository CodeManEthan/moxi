"""The Settings page's time on the full install: opened at its own address, the module it
shows (the core) draws within 2 s, and every listed module's section is read within 4 s
(5 s on Windows), each times the machine's measured speed. Both are measured in the
browser from the moment the page was opened (the navigation's start), checked at each
animation frame.

The machine's speed is measured in the same run, just before the page opens: the median
of `CONTROL_RUNS` fresh starts of the core's CLI (`moxi config --help`), each a Python
start and the core's import, the work every section's read starts with. Over
`CONTROL_S`, the start the budgets were set beside, both limits scale by the ratio, so a
slow or loaded machine has room in proportion and a fast one keeps the plain limits. The
ratio is capped at `most_scale()`, so the read's limit, timed slack included, goes no
further than the read's own `CONFIG_TIMEOUT` (or than the plain limit times the slack,
where that is already further): a section that waits out its run's limit fails on any
machine. The checks of that scale are plain tests and run in every pytest run.

The page's test is a `browser` and `slow` test: a plain pytest run leaves it out;
`pytest -m slow -s` runs it and prints both times with the machine's load and the scale.
It is also `timed`, so `moxi-dev check` holds it back and `moxi-dev timed` runs it."""

from __future__ import annotations

import os
import statistics
import subprocess
import sys
import time

import pytest
from moxi import modules
from moxi_dev.testing import timed_slack
from moxi_ui.settings import CONFIG_TIMEOUT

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
#: The median start of the core's CLI on the machine where the page drew in 0.8 s and read
#: every section in 2.0 s (Linux, 4 cores, idle): 35 ms.
CONTROL_S = 0.035
CONTROL_RUNS = 7
CONTROL_ARGV = [sys.executable, "-P", "-m", "moxi", "config", "--help"]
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


def most_scale(read_s: float = READ_S, slack: float | None = None) -> float:
    """The largest factor the machine's speed may scale the limits by: the one that takes
    the read's limit `read_s`, times `slack` (`timed_slack()` when None), to the read's own
    `CONFIG_TIMEOUT`; 1 where the slack alone takes it there or past it."""
    slack = timed_slack() if slack is None else slack
    return max(CONFIG_TIMEOUT / (read_s * slack), 1.0)


def scale(control_s: float, *, reference_s: float = CONTROL_S, most: float | None = None) -> float:
    """How much slower than the reference this machine starts the core's CLI: `control_s`
    over `reference_s`, at least 1 and at most `most` (`most_scale()` when None)."""
    most = most_scale() if most is None else most
    return min(max(control_s / reference_s, 1.0), most)


def control_s() -> float:
    """The median wall time, in seconds, of `CONTROL_RUNS` runs of `CONTROL_ARGV`."""
    times = []
    for _ in range(CONTROL_RUNS):
        start = time.perf_counter()
        subprocess.run(CONTROL_ARGV, check=True, stdout=subprocess.DEVNULL)
        times.append(time.perf_counter() - start)
    return statistics.median(times)


def test_a_machine_as_fast_as_the_reference_or_faster_keeps_the_plain_limits():
    assert scale(CONTROL_S, most=4.0) == 1.0
    assert scale(CONTROL_S / 3, most=4.0) == 1.0


def test_a_slower_machine_scales_the_limits_by_its_measured_start():
    assert scale(CONTROL_S * 1.5, most=4.0) == pytest.approx(1.5)
    assert scale(0.070, reference_s=0.035, most=4.0) == pytest.approx(2.0)


def test_the_scale_stops_where_a_section_would_wait_out_its_limit():
    assert scale(CONTROL_S * 100, most=2.5) == pytest.approx(2.5)
    assert most_scale(4.0, 1.0) * 4.0 == pytest.approx(CONFIG_TIMEOUT)
    assert most_scale(4.0, 2.0) * 4.0 * 2.0 == pytest.approx(CONFIG_TIMEOUT)
    assert most_scale(5.0, 2.0) == 1.0
    assert most_scale(4.0, 3.0) == 1.0


@pytest.mark.browser
@pytest.mark.slow
@pytest.mark.timed
@pytest.mark.timeout(120, method="thread")
@pytest.mark.skipif(not {m.name for m in modules.scan()} >= set(FULL),
                    reason="the full install's time: not every module is installed")
def test_on_the_full_install_the_shown_module_draws_within_2_s_and_every_section_is_read_within_4_s(ui_page,
                                                                                                     timed_reading):
    factor = scale(control_s())
    ui_page.add_init_script(MARKS)
    ui_page.goto("/m/ui/settings", wait_until="commit")
    marks = ui_page.wait_for_function("() => window.__settingsMarks", timeout=WAIT_MS).json_value()
    drawn_s, read_s = marks["drawn"] / 1000, marks["read"] / 1000
    load = ", ".join(f"{one:.1f}" for one in os.getloadavg()) if hasattr(os, "getloadavg") else "unknown"
    drawn_limit_s, read_limit_s = DRAWN_S * factor, READ_S * factor
    print(f"\nSettings on the full install ({len(marks['listed'])} modules listed): the core drawn at "
          f"{drawn_s * 1000:.0f} ms, every section read at {read_s * 1000:.0f} ms (load {load}; "
          f"limits scaled by {factor:.2f})")
    timed_reading(*max((drawn_s, drawn_limit_s), (read_s, read_limit_s),
                       key=lambda pair: pair[0] / pair[1]), "s")
    assert {"moxi", "ui", "launcher", "comms", "sessions", "turns", "usage"} <= set(marks["listed"])
    assert drawn_s < drawn_limit_s * timed_slack()
    assert read_s < read_limit_s * timed_slack()
