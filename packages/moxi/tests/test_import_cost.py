"""What importing the core costs: the light-import rule, and the timed hook path.

The deterministic test holds the core modules a hook or a command imports first free of
the dependencies and the heavy standard modules.

A hook may cost at most 15 ms per hook process: what Moxi imports and does in it, over a
bare `python -I` start. The ceiling is per hook, since the hooks of one event run side by
side. Each share of it is held by its own test. The core's two shares are held here:

- the hook path (`import moxi.paths`, `available()` and `load()`) under 9 ms, for an
  absent module and for a module whose announcement is one line;
- `import moxi.config` with one `load()` of a small file under 7 ms, or under 12 ms on
  Python 3.12.

One more test runs both in one process and holds them under the 15 ms ceiling together.
A module's own imports are held by that module's test. The hook path's own `sys.modules`
check is in test_hook_path.py.

How the timed tests (tier `slow`, marked `timed`) measure: each row copies the `moxi`
package (and `one_line_module` when used) into `tmp_path` and byte-compiles the copy
beside its source with `sys.pycache_prefix` cleared for that call. Every child runs
`python -I -B`, so it reads byte code beside each source rather than from the kit's temp
prefix, as an installed hook does. Before measuring, a pre-flight check runs the code once
under `python -I -B` and fails naming any imported module with a `.py` source and no byte
code to read; on Windows it also fails when the code adds more modules over the floor than
the row's pinned control count in `CONTROL_MODULES`.

The measurement runs 51 triples (`PAIRS`), each a `python -I -B -c pass` start (the floor)
followed at once by a control of `K` compiled empty modules first on `sys.path`, then a
`python -I -B` run of the code. Each triple gives the control minus the floor and the code
minus the floor, and the test takes the lower quartile of each across the 51 triples.

- Triples, not separate batches: the runs of one triple are a few milliseconds apart, so
  a slow patch on the machine falls on all three. Seven floor runs and then seven code
  runs saw different moments, and their medians wandered by about 1.5 ms between test
  runs, with only about 1 ms between the measured cost and the bound.
- Disturbance only ever adds time. A triple whose code run was slowed reads high; one
  whose floor run was slowed reads low. Most triples have neither.
- Not the minimum difference: it is nearly always a triple whose floor run was slowed, so
  it reads well under the real cost and moves by several milliseconds from one test run
  to the next.
- Not the median: the triples whose code run was slowed pull it up, and those triples are
  the more common kind, because the code run is the longer one.
- The lower quartile sits among the undisturbed triples, above the few low ones and below
  the high ones. At an ordinary load it reads about a millisecond under the median of the
  differences.
- A test that reads over its bound measures again, up to `ROUNDS` times, and keeps the
  reading with the smallest margin over its bound. A burst of load only adds time, so a
  later round that reads under the bound is the truer one; a cost that really grew reads
  over in every round.

These tests run only in `moxi-dev timed`, which measures when other work on the machine
is light. On Linux and macOS each bound is the budget itself: the share times the run's
`timed_slack()`, which is 1 unless the run sets a factor, and the test reports its reading
against its share through `timed_reading`. On Windows, where opening each module costs
roughly an order of magnitude more than on Linux, the bound is `share * timed_slack() +
control`, and the test reports the code reading less the control against its share.
"""

from __future__ import annotations

import compileall
import json
import os
import shutil
import statistics
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from moxi_dev.testing import timed_slack

LIGHT = ("moxi.cli", "moxi.paths", "moxi.config", "moxi.modules", "moxi.files",
         "moxi.log", "moxi.exit", "moxi.doctor")
HEAVY = ("psutil", "tomlkit", "moxi._vendor.tomlkit", "packaging", "moxi._vendor.packaging",
         "platformdirs", "asyncio", "sqlite3", "_sqlite3")
#: A hook's ceiling, per hook process, over a bare `python -I` start.
HOOK_CEILING_MS = 15.0
#: The core's share of it for the hook path.
HOOK_PATH_MS = 9.0
#: The core's share of it for `import moxi.config` with one `load()`. 3.12's `tomllib`
#: and `pathlib` import `typing`, `string` and `urllib.parse`; 3.14's don't.
CONFIG_MS = 12.0 if sys.version_info < (3, 13) else 7.0
#: Floor-control-code triples per timed test.
PAIRS = 51
#: Measurements a timed test makes at most before it fails (module doc).
ROUNDS = 3
#: Pinned counts of modules added over a bare `python -I -B` start, per Python minor and
#: row, counted on Windows (where the control enters the bound). Raising a count widens
#: the Windows bound and would hide import growth.
CONTROL_MODULES: dict[tuple[int, int], dict[str, int]] = {
    (3, 12): {"absent": 43, "one_line": 45, "config": 49, "both": 59},
    (3, 13): {"absent": 42, "one_line": 44, "config": 45, "both": 55},
    (3, 14): {"absent": 43, "one_line": 45, "config": 40, "both": 51},
    (3, 15): {"absent": 40, "one_line": 42, "config": 34, "both": 45},
}
#: Child script for the pre-flight check: captures every module `code` adds over the bare
#: `python -I -B` start and flags any with a `.py` source and no `.pyc` beside it.
_PREFLIGHT = textwrap.dedent("""\
    import sys
    _before = set(sys.modules)
    exec(sys.argv[1], {"__name__": "__main__"})
    _after = dict(sys.modules)
    _added = sorted(set(_after) - _before)
    import importlib.util, json, os
    _missing = []
    for _name in _added:
        _mod = _after[_name]
        _spec = getattr(_mod, "__spec__", None)
        _origin = getattr(_spec, "origin", None)
        if isinstance(_origin, str) and _origin.endswith(".py") and os.path.isfile(_origin):
            _pyc = getattr(_spec, "cached", None) or importlib.util.cache_from_source(_origin)
            if not (_pyc and os.path.isfile(_pyc)):
                _missing.append(_name)
    print(json.dumps({"added": _added, "missing": _missing}))
""")


@pytest.mark.parametrize("module", LIGHT)
def test_the_light_core_modules_import_no_heavy_module(module):
    code = textwrap.dedent(f"""\
        import sys
        import {module}
        print(" ".join(sorted(m for m in {HEAVY!r} if m in sys.modules)))
        """)
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                          text=True, check=True)
    assert done.stdout.strip() == "", f"{module} imports {done.stdout.strip()}"


def test_importing_the_store_pulls_no_typing_and_no_sqlite():
    """`typing` costs over a millisecond, and `sqlite3` more; the store imports neither
    until a function needs it, and `typing` only for a type checker."""
    code = ("import sys; import moxi.store; "
            "print(' '.join(m for m in ('typing', 'sqlite3', '_sqlite3') if m in sys.modules))")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                          text=True, check=True)
    assert done.stdout.strip() == "", f"moxi.store imports {done.stdout.strip()}"


def _compile_dir(target_dir: Path) -> None:
    """Byte-compile every Python file under `target_dir` beside its source, with
    `sys.pycache_prefix` cleared for the call so `-I -B` children read it there."""
    previous = sys.pycache_prefix
    sys.pycache_prefix = None
    try:
        ok = compileall.compile_dir(str(target_dir), force=True, quiet=1)
    finally:
        sys.pycache_prefix = previous
    assert ok, f"failed to byte-compile {target_dir}"


def _control_count(row: str, version: tuple[int, int] = sys.version_info[:2]) -> int:
    """The pinned control module count for `row` on Python `version`."""
    if version in CONTROL_MODULES:
        return CONTROL_MODULES[version][row]
    lower = [minor for minor in CONTROL_MODULES if minor <= version]
    key = max(lower) if lower else min(CONTROL_MODULES)
    return CONTROL_MODULES[key][row]


# Windows opens each module at about 1.15 ms against about 0.05 ms on Linux, so the hook
# path's modules cost about 48 ms there before any of the core's own work. On Windows only,
# the bound adds the empty-import control measured in the same run; each share stays
# unchanged and still scales by the machine's timed slack.
def _bound(share: float, slack: float, control_ms: float,
           system: str = sys.platform) -> float:
    """The bound for `share` at `slack`: `share * slack + control_ms` on Windows,
    `share * slack` elsewhere."""
    base = share * slack
    return base + control_ms if system == "win32" else base


def _preflight(code: str) -> tuple[list[str], list[str]]:
    """Run `code` once under `python -I -B` and return `(added, missing_pyc)`: every
    module `code` added to `sys.modules` over the bare start, and the subset that has a
    `.py` source file with no byte-code file beside it."""
    done = subprocess.run([sys.executable, "-I", "-B", "-c", _PREFLIGHT, code],
                          capture_output=True, text=True, check=True)
    data = json.loads(done.stdout)
    return data["added"], data["missing"]


def _make_control(tmp_path: Path, count: int) -> str:
    """Write and byte-compile `count` empty modules in `tmp_path` and return Python code
    that inserts their directory first on `sys.path` and imports all of them."""
    control_dir = tmp_path / f"ctrl-{count}"
    control_dir.mkdir()
    names = [f"_moxi_empty_{idx}" for idx in range(count)]
    for name in names:
        (control_dir / f"{name}.py").write_text("", encoding="utf-8")
    _compile_dir(control_dir)
    return (f"import sys; sys.path.insert(0, {str(control_dir)!r}); "
            f"import {', '.join(names)}")


def test_the_control_widens_the_bound_on_windows_only():
    assert _bound(9.0, 6.2, 49.3, "win32") == pytest.approx(9.0 * 6.2 + 49.3)
    assert _bound(9.0, 6.2, 49.3, "linux") == pytest.approx(9.0 * 6.2)
    assert _bound(9.0, 6.2, 49.3, "darwin") == pytest.approx(9.0 * 6.2)


def test_a_module_with_no_byte_code_is_named(tmp_path):
    mod_dir = tmp_path / "uncompiled"
    mod_dir.mkdir()
    (mod_dir / "no_pyc_probe.py").write_text("VALUE = 1\n", encoding="utf-8")
    code = f"import sys; sys.path.insert(0, {str(mod_dir)!r}); import no_pyc_probe"
    added, missing = _preflight(code)
    assert "no_pyc_probe" in added
    assert "no_pyc_probe" in missing
    _compile_dir(mod_dir)
    added_after, missing_after = _preflight(code)
    assert "no_pyc_probe" in added_after
    assert "no_pyc_probe" not in missing_after


def _run_ms(argv: list[str]) -> float:
    start = time.perf_counter()
    subprocess.run(argv, check=True, stdout=subprocess.DEVNULL)
    return (time.perf_counter() - start) * 1000


def _over_floor(code: str, control_code: str, share: float,
                slack: float) -> tuple[float, float, float]:
    """The lower quartiles of `PAIRS` triples (floor, control, code), each measured as
    minus the floor just before it, repeated up to `ROUNDS` times while the code reading
    is at or over its bound; returns `(code_ms, control_ms, bound)` for the round with
    the smallest margin over its bound (the module docstring says why)."""
    floor = [sys.executable, "-I", "-B", "-c", "pass"]
    control = [sys.executable, "-I", "-B", "-c", control_code]
    subject = [sys.executable, "-I", "-B", "-c", code]
    readings: list[tuple[float, float, float]] = []
    while len(readings) < ROUNDS:
        control_diffs = []
        code_diffs = []
        for _ in range(PAIRS):
            before = _run_ms(floor)
            control_diffs.append(_run_ms(control) - before)
            code_diffs.append(_run_ms(subject) - before)
        control_ms = statistics.quantiles(control_diffs, n=4, method="inclusive")[0]
        code_ms = statistics.quantiles(code_diffs, n=4, method="inclusive")[0]
        bound = _bound(share, slack, control_ms)
        readings.append((code_ms, control_ms, bound))
        if code_ms < bound:
            break
    return min(readings, key=lambda item: item[0] - item[2])


@pytest.fixture
def compiled_moxi(tmp_path) -> Path:
    """A copy of the `moxi` package in `tmp_path`, byte-compiled beside its source."""
    import moxi

    source_dir = Path(moxi.__file__).resolve().parent
    site_dir = tmp_path / "moxi-site"
    copy_dir = site_dir / "moxi"
    shutil.copytree(source_dir, copy_dir,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    _compile_dir(copy_dir)
    return site_dir


@pytest.fixture
def one_line_module(tmp_path):
    """A module `hookcost` whose announcement is a one-line package, byte-compiled in its
    own directory."""
    root = tmp_path / "site"
    (root / "moxi_hookcost").mkdir(parents=True)
    (root / "moxi_hookcost" / "__init__.py").write_text("")
    (root / "moxi_hookcost" / "module.py").write_text("SUMMARY = 'one line'\n")
    _compile_dir(root / "moxi_hookcost")
    info = root / "moxi_hookcost-0.1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: moxi-hookcost\n"
                                   "Version: 0.1.0\n")
    (info / "entry_points.txt").write_text("[moxi.modules]\nhookcost = moxi_hookcost.module\n")
    return root


HOOK = ("import sys; sys.path.insert(0, {root!r}); import moxi.paths; "
        "from moxi import modules; assert modules.available({name!r}) is {there}; "
        "assert modules.load({name!r}).state == {state!r}")


def _record(name: str, ms: float, control_ms: float, bound: float) -> None:
    load = os.getloadavg()[0] if hasattr(os, "getloadavg") else float("nan")
    print(f"\n{name}: {ms:.1f} ms over the floor (control {control_ms:.1f} ms, "
          f"bound {bound:.2f}) at load average {load:.2f}")


def _held(name: str, row: str, code: str, share: float, compiled_moxi: Path,
          tmp_path: Path, timed_reading) -> None:
    """Pre-flight `code` against byte code and (on Windows) module count, measure it
    against its empty-import control, report the reading against `share`, and fail when
    it reads at or over its bound."""
    full_code = f"import sys; sys.path.insert(0, {str(compiled_moxi)!r}); {code}"
    control_k = _control_count(row)
    added, missing = _preflight(full_code)
    assert not missing, f"{name}: modules with no byte code under -I -B: {', '.join(missing)}"
    if sys.platform == "win32":
        assert len(added) <= control_k, (
            f"{name}: imported {len(added)} modules over the floor, "
            f"{len(added) - control_k} past the control's {control_k}: {', '.join(added)}"
        )
    control_code = _make_control(tmp_path, control_k)
    _, control_missing = _preflight(control_code)
    assert not control_missing, (
        f"{name}: control modules with no byte code: {', '.join(control_missing)}"
    )
    slack = timed_slack()
    ms, control_ms, bound = _over_floor(full_code, control_code, share, slack)
    _record(name, ms, control_ms, bound)
    reported = ms - control_ms if sys.platform == "win32" else ms
    timed_reading(reported, share, "ms")
    assert ms < bound, (
        f"{name}: {ms:.1f} ms over the floor (control {control_ms:.1f} ms, "
        f"bound {bound:.2f}, share {share} ms)"
    )


@pytest.mark.slow
@pytest.mark.timed
def test_the_hook_path_for_an_absent_module(tmp_path, compiled_moxi, timed_reading):
    _held("hook path, absent module", "absent",
          HOOK.format(root=str(tmp_path), name="nosuchmodule", there=False, state="absent"),
          HOOK_PATH_MS, compiled_moxi, tmp_path, timed_reading)


@pytest.mark.slow
@pytest.mark.timed
def test_the_hook_path_for_a_one_line_module(one_line_module, compiled_moxi, tmp_path,
                                             timed_reading):
    _held("hook path, one-line module", "one_line",
          HOOK.format(root=str(one_line_module), name="hookcost", there=True,
                      state="present"),
          HOOK_PATH_MS, compiled_moxi, tmp_path, timed_reading)


SCHEMA = '[mode]\ntype = "string"\ndefault = "a"\ndoc = "A mode."\nread = "use"\n'
CONFIG = ("import moxi.config as c; s = c.Schema.parse({schema!r}); "
          "assert c.load('demo', s, path={path!r})['mode'] == 'b'")


@pytest.fixture
def config_file(tmp_path):
    conf = tmp_path / "config.toml"
    conf.write_text('mode = "b"\n')
    return conf


@pytest.mark.slow
@pytest.mark.timed
def test_config_import_and_one_load(config_file, compiled_moxi, tmp_path, timed_reading):
    _held("import moxi.config + one load()", "config",
          CONFIG.format(schema=SCHEMA, path=str(config_file)), CONFIG_MS,
          compiled_moxi, tmp_path, timed_reading)


@pytest.mark.slow
@pytest.mark.timed
def test_the_hook_path_and_config_together_stay_under_a_hooks_ceiling(one_line_module,
                                                                      config_file,
                                                                      compiled_moxi,
                                                                      tmp_path,
                                                                      timed_reading):
    code = "; ".join([
        HOOK.format(root=str(one_line_module), name="hookcost", there=True,
                    state="present"),
        CONFIG.format(schema=SCHEMA, path=str(config_file))])
    _held("hook path, one-line module + import moxi.config + one load()", "both", code,
          HOOK_CEILING_MS, compiled_moxi, tmp_path, timed_reading)
