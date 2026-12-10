"""The Settings page's time on the full install: opened at its own address, the module it
shows (the core) draws within 2 s, and every listed module's section is read within 4 s
(5 s on Windows). Both are measured in the browser from the moment the page was opened
(the navigation's start), checked at each animation frame.

A `browser` and `slow` test: a plain pytest run leaves it out; `pytest -m slow -s` runs
it and prints both times with the machine's load. It is also `timed`, so `moxi-dev check`
holds it back and `moxi-dev timed` runs it."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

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

# Run at each animation frame: notes the time the shown module's pane draws its rows and
# foot, and the time the list stops reading, and answers both once both are seen.
MARKS = """module => {
  const marks = window.__settingsMarks ??= {};
  const find = root => {
    const hit = root.querySelector("moxi-ui-settings");
    if (hit) return hit;
    for (const element of root.querySelectorAll("*")) {
      const found = element.shadowRoot ? find(element.shadowRoot) : null;
      if (found) return found;
    }
    return null;
  };
  const root = find(document)?.shadowRoot;
  if (!root) return null;
  if (marks.first_element === undefined) marks.first_element = performance.now();
  if (marks.drawn === undefined
      && root.querySelector(`[data-part=pane][data-module="${module}"] [data-part=foot]`)) {
    marks.drawn = performance.now();
  }
  const list = root.querySelector("[data-part=list]");
  if (marks.read === undefined && list && !list.hasAttribute("data-reading")) {
    marks.read = performance.now();
    marks.listed = [...list.querySelectorAll("a[data-list]")].map(link => link.dataset.list);
  }
  return marks.drawn !== undefined && marks.read !== undefined ? marks : null;
}"""


def _elapsed(started: float) -> float:
    return round(time.perf_counter() - started, 6)


def _timing_dir(config: pytest.Config, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """`timings` beside the run's `--ui-traces` directory, or in pytest's temp root."""
    traces = config.getoption("--ui-traces")
    if traces:
        return (config.invocation_params.dir / traces).resolve().parent / "timings"
    return tmp_path_factory.getbasetemp() / "timings"


def _write_timing(timing: dict[str, Any], timing_dir: Path) -> None:
    timing_dir.mkdir(parents=True, exist_ok=True)
    name = f"settings-timed-{timing['engine']}-{os.getpid()}-{time.time_ns()}.json"
    (timing_dir / name).write_text(json.dumps(timing, indent=2, sort_keys=True) + "\n",
                                   encoding="utf-8")


def _machine(config: pytest.Config) -> dict[str, Any]:
    return {
        "cpu_count": os.cpu_count(),
        "engine": config.getoption("--ui-browser"),
        "load": list(os.getloadavg()) if hasattr(os, "getloadavg") else None,
        "platform": sys.platform,
        "ui_traces": config.getoption("--ui-traces"),
        "worker": os.environ.get("PYTEST_XDIST_WORKER"),
    }


@pytest.fixture(scope="module", autouse=True)
def shell_start(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> Any:
    """The full install's shell started for this module, timed. Each run's timing is
    written when the module ends, past the test's fence, which refuses a write outside
    the test's tmp; a failed start is written as one of its own."""
    started = time.perf_counter()
    shell: dict[str, Any] = {"shell_start_at": datetime.now(timezone.utc).isoformat()}
    runs: list[dict[str, Any]] = []
    try:
        try:
            request.getfixturevalue("ui_shell")
        except BaseException as exc:
            shell["shell_error"] = f"{type(exc).__name__}: {exc}"
            runs.append({**_machine(request.config), "steps": {}})
            raise
        finally:
            shell["shell_start_s"] = _elapsed(started)
        yield shell, runs
    finally:
        for timing in runs:
            _write_timing({**shell, **timing}, _timing_dir(request.config, tmp_path_factory))


@pytest.fixture(autouse=True)
def measured_run(request: pytest.FixtureRequest, shell_start: Any) -> Any:
    """The signed-in context and first page opened for the row (set up after this, as an
    autouse fixture comes first) and the row's readings, kept even on an error."""
    started = time.perf_counter()
    timing: dict[str, Any] = {
        **_machine(request.config),
        **shell_start[0],
        "started_at": datetime.now(timezone.utc).isoformat(),
        "steps": {"context_open_start_s": 0.0},
    }
    shell_start[1].append(timing)
    try:
        yield timing, started
    finally:
        timing["steps"]["fixture_finish_s"] = _elapsed(started)
        timing["finished_at"] = datetime.now(timezone.utc).isoformat()
        timing["load_after"] = list(os.getloadavg()) if hasattr(os, "getloadavg") else None


#: The page's own clock for the navigation and each settings read, from its start.
ENTRIES = """() => {
  const pick = (entry, keys) => Object.fromEntries(keys.map(key => [key, entry[key]]));
  const nav = performance.getEntriesByType("navigation")[0];
  return {
    navigation: nav ? pick(nav, ["startTime", "fetchStart", "requestStart", "responseStart",
                                 "responseEnd", "domInteractive", "domContentLoadedEventEnd",
                                 "loadEventEnd"]) : null,
    resources: performance.getEntriesByType("resource")
      .filter(entry => new URL(entry.name).pathname.startsWith("/m/ui/"))
      .map(entry => ({name: new URL(entry.name).pathname + new URL(entry.name).search,
                      ...pick(entry, ["startTime", "requestStart", "responseStart",
                                      "responseEnd"])})),
  };
}"""


def _settings_module(url: str) -> str | None:
    """The module a settings read is for, `(review)` for the shell's review read, or None."""
    parsed = urlsplit(url)
    if parsed.path == "/m/ui/api/settings/review":
        return "(review)"
    if parsed.path != "/m/ui/api/settings":
        return None
    values = parse_qs(parsed.query).get("module", [])
    return values[0] if values else None


def _summary(timing: dict[str, Any]) -> dict[str, Any]:
    """The page's clock, in ms from the navigation's start: when the shell's review reads
    ended, `page.js` arrived, the shown module's section arrived, and the marks."""
    marks = timing.get("browser_marks_ms") or {}
    resources = (timing.get("browser_entries_ms") or {}).get("resources") or []

    def ends(pick: Any) -> list[float]:
        return [round(one["responseEnd"]) for one in resources if pick(one["name"])]

    return {
        "review_ends": ends(lambda name: name == "/m/ui/api/settings/review"),
        "page_js_end": (ends(lambda name: name == "/m/ui/page.js") or [None])[0],
        "moxi_read_end": (ends(lambda name: name == "/m/ui/api/settings?module=moxi") or [None])[0],
        "first_element": marks.get("first_element") and round(marks["first_element"]),
        "drawn": marks.get("drawn") and round(marks["drawn"]),
        "read": marks.get("read") and round(marks["read"]),
    }


@pytest.mark.skipif(not {m.name for m in modules.scan()} >= set(FULL),
                    reason="the full install's time: not every module is installed")
def test_on_the_full_install_the_shown_module_draws_within_2_s_and_every_section_is_read_within_4_s(ui_page,
                                                                                                     timed_reading,
                                                                                                     measured_run):
    page = ui_page
    timing, started = measured_run
    timing["steps"]["context_open_s"] = _elapsed(started)
    requests: list[dict[str, Any]] = []
    active: dict[int, int] = {}

    def on_request(one: Any) -> None:
        module = _settings_module(one.url)
        if module is None:
            return
        active[id(one)] = len(requests)
        requests.append({"module": module, "start_s": _elapsed(started)})

    def on_response(one: Any) -> None:
        at = active.get(id(one.request))
        if at is not None:
            requests[at]["status"] = one.status

    def on_request_end(one: Any, outcome: str) -> None:
        at = active.pop(id(one), None)
        if at is not None:
            requests[at].update(end_s=_elapsed(started), outcome=outcome)

    page.on("request", on_request)
    page.on("response", on_response)
    page.on("requestfinished", lambda one: on_request_end(one, "finished"))
    page.on("requestfailed", lambda one: on_request_end(one, "failed"))
    marks = None
    try:
        timing["steps"]["navigation_start_s"] = _elapsed(started)
        page.goto("/m/ui/settings", wait_until="commit")
        timing["steps"]["navigation_commit_s"] = _elapsed(started)
        marks = page.wait_for_function(MARKS, arg="moxi", polling="raf", timeout=WAIT_MS).json_value()
        drawn_s, read_s = marks["drawn"] / 1000, marks["read"] / 1000
        load = ", ".join(f"{one:.1f}" for one in os.getloadavg()) if hasattr(os, "getloadavg") else "unknown"
        print(f"\nSettings on the full install ({len(marks['listed'])} modules listed): the core drawn at "
              f"{drawn_s * 1000:.0f} ms, every section read at {read_s * 1000:.0f} ms (load {load})")
        timed_reading(*max((drawn_s, DRAWN_S), (read_s, READ_S), key=lambda pair: pair[0] / pair[1]), "s")
        assert {"moxi", "ui", "launcher", "comms", "sessions", "turns", "usage"} <= set(marks["listed"])
        assert drawn_s < DRAWN_S * timed_slack()
        assert read_s < READ_S * timed_slack()
    except BaseException as exc:
        timing["test_error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        if marks is None:
            try:
                marks = page.evaluate("() => window.__settingsMarks ?? null")
            except BaseException as exc:
                timing["marks_error"] = f"{type(exc).__name__}: {exc}"
        timing["browser_marks_ms"] = marks
        try:
            timing["browser_entries_ms"] = page.evaluate(ENTRIES)
        except BaseException as exc:
            timing["entries_error"] = f"{type(exc).__name__}: {exc}"
        timing["summary_ms"] = _summary(timing)
        timing["section_reads"] = requests
        timing["steps"]["test_finish_s"] = _elapsed(started)
        print("\nb54-timing " + json.dumps({key: timing.get(key) for key in (
            "engine", "cpu_count", "load", "shell_start_s", "steps", "summary_ms", "test_error")}))
