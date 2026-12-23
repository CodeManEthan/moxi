"""The timer: subscriptions from modules and the config, checked at load; when it asks,
`requires_env`, the detached start, the timer log, `moxi cache timers` and doctor's lines."""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from pathlib import Path

import pytest
from conftest import claude_config, write_cache_config

from moxi_cache import api, cli, timer, watch
from moxi_cache.timer import Refusal, Subscription, Timer
from moxi_dev.testing import PROC_WAIT_S

A = "aaaaaaaa-1111-4111-8111-111111111111"
B = "bbbbbbbb-2222-4222-8222-222222222222"
T0 = 1_800_000_000.0
TTL = 3600.0


@pytest.fixture
def exe(tmp_path) -> Path:
    """An executable file to name as run[0]."""
    path = tmp_path / "bin" / "verb"
    path.parent.mkdir()
    path.write_text("#!/bin/sh\nexit 0\n")
    path.chmod(0o755)
    return path


def sub(exe, **fields) -> dict:
    out = {"name": "s", "at": 0, "run": [str(exe), "--session", "{session}"]}
    out.update(fields)
    return out


def checked(raw) -> Subscription | Refusal:
    return timer.check(raw, source=timer.CONFIG, resolve=timer.resolve_config_argv0)


#: Whether this system can read another process's environment, before the stand-in below.
REAL_ENV_CHECKABLE = timer.env_checkable


@pytest.fixture(autouse=True)
def env_rule_everywhere(monkeypatch):
    """Every test here that asks the requires_env rule hands the timer its own reader, so
    the rule's logic runs on every system. Windows' refusal of requires_env at load has
    its own tests below, which set `env_checkable` back to what Windows answers."""
    monkeypatch.setattr(timer, "env_checkable", lambda: True)


#: The start time every recorded process has, unless a test says otherwise.
STARTED = T0 - 600.0


def ALIVE(pid, started):  # noqa: N802 -- a stand-in for moxi.proc.alive, named as a constant
    """Every recorded process still runs: the stand-in for the identity check where a test
    is about something else."""
    return True


def record(session=A, pid=4242, *, last_request=T0, ttl=TTL, kind="warm",
           process_started=STARTED) -> dict:
    return {"v": 1, "session": session, "harness": "claude", "pid": pid, "kind": kind,
            "last_request": last_request, "ttl": ttl, "read_at": T0, "seen_at": T0,
            "code": None, "process_started": process_started}


# --- checking ---------------------------------------------------------------------------------

def test_a_config_subscription_checks_and_fills_its_slots(exe):
    s = checked(sub(exe, run=[str(exe), "x-{session}", "--pid={pid}", "{other}"],
                    until=60, every=120, requires_env={"V": "on", "W": "*"}))
    assert isinstance(s, Subscription)
    assert (s.at, s.until, s.every, s.argv0) == (0.0, 60.0, 120.0, str(exe))
    assert s.requires_env == (("V", "on"), ("W", "*"))
    assert s.argv(A, 7) == [str(exe), f"x-{A}", "--pid=7", "{other}"]


@pytest.mark.parametrize("change, words", [
    ({"run": ["~/bin/verb"]}, "starts with ~"),
    ({"run": ["bin/verb"]}, "not an absolute path"),
    ({"run": ["verb"]}, "not an absolute path"),
    ({"run": ["<missing>"]}, "not an executable file"),
    ({"run": []}, "run is not a list"),
    ({"run": "/bin/true"}, "run is not a list"),
    ({"run": ["/bin/true", 3]}, "run is not a list"),
    ({"name": "a b"}, "name 'a b'"),
    ({"name": ""}, "name ''"),
    ({"at": True}, "at is True"),
    ({"at": "0"}, "at is '0'"),
    ({"at": float("nan")}, "at is nan"),
    ({"until": 0}, "until (0) is not after at (0)"),
    ({"until": -10}, "is not after at"),
    ({"every": 0}, "every (0) is not a positive"),
    ({"requires_env": ["V"]}, "requires_env is not a table"),
    ({"requires_env": {"1V": "on"}}, "not a variable name"),
    ({"requires_env": {"V": 1}}, "not a string"),
    ({"bogus": 1}, "fields a subscription does not take (bogus)"),
])
def test_a_config_subscription_is_refused(exe, change, words):
    if change.get("run") == ["<missing>"]:
        change = {"run": [str(exe.parent / "nonexistent" / "verb")]}
    s = checked(sub(exe, **change))
    assert isinstance(s, Refusal), s
    assert words in s.reason and s.source == "config"


def test_missing_fields_and_a_non_table_are_refused(exe):
    s = checked({"name": "x", "run": [str(exe)]})
    assert isinstance(s, Refusal) and "lacks at" in s.reason and s.name == "x"
    s = checked("a-string")
    assert isinstance(s, Refusal) and "not a table" in s.reason and s.name is None
    assert timer.from_config({"name": "x"})[0].reason == \
        "timer.subscriber is not a list of tables"


def test_a_file_that_is_not_executable_is_refused(exe):
    if os.name == "posix":   # the execute bit is POSIX's; Windows runs a file by its name
        exe.chmod(0o644)
        s = checked(sub(exe))
        assert isinstance(s, Refusal) and "not an executable file" in s.reason
    s = checked(sub(exe, run=[str(exe.parent)]))
    assert isinstance(s, Refusal) and "not an executable file" in s.reason


def test_a_taken_name_is_refused_and_the_others_kept(exe):
    loaded = timer.load([sub(exe), sub(exe, at=5), sub(exe, name="t", run=["rel"])],
                        modules=[])
    assert [s.name for s in loaded.subscriptions] == ["s"]
    assert [r.name for r in loaded.refused] == ["s", "t"]
    assert "already taken by a subscription from config" in loaded.refused[0].reason


# --- modules ----------------------------------------------------------------------------------

class EP:
    """A fake entry of `moxi.cache.timers`, shaped as `moxi.modules.Extension`; the console
    scripts its distribution declares are handed to `from_modules` by `scripts_of`."""

    def __init__(self, name, target=None, *, scripts=(), error=None):
        self.name, self.target = name, f"pkg_{name}.timers"
        self.distribution, self.scripts = f"pkg-{name}", tuple(scripts)
        self._target, self._error = target, error

    def load(self):
        if self._error:
            raise self._error
        return self._target


def scripts_of(*eps):
    """`from_modules`' `scripts`: each fake's distribution's console scripts."""
    declared = {ep.distribution: ep.scripts for ep in eps}
    return lambda distribution: declared.get(distribution, ())


class Module:
    def __init__(self, timers):
        self.TIMERS = timers


@pytest.fixture
def scripts(tmp_path):
    """A scripts directory, and `find` resolving names in it as `moxi.paths.script` does."""
    where = tmp_path / "scripts"
    where.mkdir()

    def make(name, mode=0o755):
        path = where / name
        path.write_text("#!/bin/sh\n")
        path.chmod(mode)
        return path

    def find(name):
        path = where / name
        if not path.is_file():
            raise FileNotFoundError(f"{name} is not installed in this environment "
                                    f"(looked for {path})")
        return path

    return make, find


def test_a_modules_subscription_resolves_its_own_script(scripts):
    make, find = scripts
    path = make("moxi-lc-clear")
    ep = EP("lc", Module(({"name": "recycle", "at": 0, "every": 120,
                           "requires_env": {"RECYCLE": "on"},
                           "run": ["moxi-lc-clear", "--session", "{session}"]},)),
            scripts=["moxi-lc-clear"])
    (s,) = timer.from_modules([ep], find, scripts=scripts_of(ep))
    assert isinstance(s, Subscription)
    assert (s.source, s.argv0, s.run[0]) == ("module lc", str(path), "moxi-lc-clear")
    assert s.argv(A, 1)[0] == str(path)


@pytest.mark.parametrize("argv0, declared, words", [
    ("/abs/moxi-lc-clear", ["moxi-lc-clear"], "not a console script's bare name"),
    ("bin/moxi-lc-clear", ["moxi-lc-clear"], "not a console script's bare name"),
    ("moxi-other", ["moxi-lc-clear"], "not one of the module's own console scripts"),
    ("moxi-lc-gone", ["moxi-lc-gone"], "is not installed in this environment"),
    pytest.param("moxi-lc-plain", ["moxi-lc-plain"], "not an executable file",
                 marks=pytest.mark.skipif(os.name != "posix",
                                          reason="the execute bit is POSIX's own")),
])
def test_a_modules_run0_is_refused(scripts, argv0, declared, words):
    make, find = scripts
    make("moxi-lc-clear")
    make("moxi-other")
    make("moxi-lc-plain", 0o644)
    ep = EP("lc", Module(({"name": "r", "at": 0, "run": [argv0]},)), scripts=declared)
    (s,) = timer.from_modules([ep], find, scripts=scripts_of(ep))
    assert isinstance(s, Refusal) and words in s.reason, s


def test_an_entry_point_that_does_not_load_or_holds_no_timers(scripts):
    _, find = scripts
    error = ImportError("no module")
    error.__cause__ = KeyError("its own cause")
    out = timer.from_modules([EP("b", error=error), EP("a", Module("not a tuple"))], find)
    assert [(r.source, isinstance(r, Refusal)) for r in out] == [
        ("module a", True), ("module b", True)]
    assert out[0].reason == "entry point pkg_a.timers holds no TIMERS tuple"
    assert out[1].reason == "entry point pkg_b.timers does not load (ImportError: no module)"


def test_a_real_entry_that_does_not_load_is_refused_by_the_imports_error():
    from moxi import modules

    entry = modules.Extension(module="gone", name="gone", target="moxi_gone_timers.timers",
                              distribution="moxi-gone")
    (refusal,) = timer.from_modules([entry])
    assert isinstance(refusal, Refusal) and refusal.source == "module gone"
    assert refusal.reason == ("entry point moxi_gone_timers.timers does not load "
                              "(ModuleNotFoundError: No module named 'moxi_gone_timers')")


def test_discovery_reads_the_entry_point_group_from_installed_metadata(tmp_path, monkeypatch,
                                                                       scripts):
    """A distribution on sys.path with an entry point in `moxi.cache.timers`: discovery
    finds it, loads its TIMERS, and holds run[0] to the distribution's own scripts."""
    make, find = scripts
    site = tmp_path / "site"
    info = site / "moxi_sample_timers-0.1.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: moxi-sample-timers\n"
                                   "Version: 0.1\n")
    (info / "entry_points.txt").write_text(
        "[console_scripts]\nmoxi-sample-timers-run = sample_timers:main\n\n"
        "[moxi.cache.timers]\nsample = sample_timers\n")
    (site / "sample_timers.py").write_text(
        "TIMERS = ({'name': 'probe', 'at': -60, 'run': ['moxi-sample-timers-run', '{session}']},\n"
        "          {'name': 'stranger', 'at': 0, 'run': ['moxi-cache-watch']})\n")
    monkeypatch.syspath_prepend(str(site))
    from moxi import modules

    eps = [e for e in modules.extensions(timer.GROUP) if e.name == "sample"]
    assert [e.distribution for e in eps] == ["moxi-sample-timers"]
    make("moxi-sample-timers-run")
    make("moxi-cache-watch")
    probe, stranger = timer.from_modules(eps, find)
    assert isinstance(probe, Subscription) and probe.source == "module sample"
    assert Path(probe.argv0).parts[-2:] == ("scripts", "moxi-sample-timers-run")
    assert isinstance(stranger, Refusal)
    assert "not one of the module's own console scripts (moxi-sample-timers-run)" in \
        stranger.reason
    # Resolved by moxi.paths.script, in this environment, which holds no such script.
    (unresolved, _) = timer.from_modules(eps)
    assert isinstance(unresolved, Refusal)
    assert "moxi-sample-timers-run is not installed in this environment" in unresolved.reason


@pytest.fixture
def group_reads(tmp_path, monkeypatch):
    """A directory on `sys.path` to install distributions into, a fresh group read, and
    the number of times `moxi.modules.extensions` has been asked."""
    from moxi import modules

    site = tmp_path / "site"
    site.mkdir()
    monkeypatch.setattr(sys, "path", [str(site)])
    monkeypatch.setattr(timer, "_read", None)
    real, calls = modules.extensions, []

    def extensions(group):
        calls.append(group)
        return real(group)

    monkeypatch.setattr(modules, "extensions", extensions)
    return site, calls


def _install(site, name, *, age_s=60.0):
    """A distribution declaring a timer entry, its files last changed `age_s` ago. `site`
    itself is set a second older still: importlib.metadata keeps a folder's listing by the
    folder's modification time, and Windows' clock can give the folder one time before and
    after a quick install, so the listing read before it would hide the new distribution."""
    info = site / f"moxi_{name}-0.1.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: moxi-{name}\n"
                                   "Version: 0.1\n")
    (info / "entry_points.txt").write_text(f"[moxi.cache.timers]\n{name} = {name}_timers\n")
    _touch(info, age_s)
    _touch(site, age_s + 1.0)
    return info


def _touch(path, age_s):
    stamp = time.time_ns() - int(age_s * 1e9)
    os.utime(path, ns=(stamp, stamp))


def _names(entries):
    return {e.name for e in entries}


def test_the_group_is_read_again_only_when_an_install_changes(group_reads):
    site, calls = group_reads
    first = timer._group()
    assert timer._group() == first and len(calls) == 1
    info = _install(site, "early")
    assert "early" in _names(timer._group()) and len(calls) == 2
    assert "early" in _names(timer._group()) and len(calls) == 2
    (info / "entry_points.txt").write_text("[moxi.cache.timers]\nlater = later_timers\n")
    _touch(info, 30.0)
    assert {"early", "later"} & _names(timer._group()) == {"later"} and len(calls) == 3
    for child in info.iterdir():
        child.unlink()
    info.rmdir()
    assert "later" not in _names(timer._group()) and len(calls) == 4


def test_a_changed_sys_path_reads_the_group_again(group_reads, tmp_path):
    _, calls = group_reads
    timer._group()
    other = tmp_path / "other"
    other.mkdir()
    _install(other, "elsewhere")
    sys.path.insert(0, str(other))
    assert "elsewhere" in _names(timer._group()) and len(calls) == 2


def test_a_read_just_after_a_change_is_not_kept(group_reads):
    site, calls = group_reads
    _install(site, "fresh", age_s=0.0)
    assert "fresh" in _names(timer._group())
    assert "fresh" in _names(timer._group()) and len(calls) == 2


def test_a_read_is_kept_five_minutes_at_most(group_reads, monkeypatch):
    _, calls = group_reads
    timer._group()
    timer._group()
    assert len(calls) == 1
    monkeypatch.setattr(timer, "_KEEP_S", 0.0)
    timer._group()
    assert len(calls) == 2


def test_a_real_install_finds_every_installed_modules_timer_entry(installed_modules):
    """The rest of the suite hides installed modules' timer entries from cache; this test
    reads the real scan, the one the watcher's timer runs at each tick, so that hiding
    can't hide a module's entry from cache itself. Every entry point in the group is
    found, each under its module's name, and the launcher's, installed beside cache,
    loads and gives its subscriptions, none refused."""
    from importlib import metadata

    names = {ep.name for ep in metadata.entry_points(group=timer.GROUP)}
    loaded = timer.load([])
    found = {item.source for item in (*loaded.subscriptions, *loaded.refused)}
    assert {f"module {name}" for name in names} <= found, (names, loaded)
    try:
        metadata.distribution("moxi-launcher")
    except metadata.PackageNotFoundError:
        pytest.skip("moxi-launcher is not installed beside cache")
    assert "launcher" in names
    launcher = [s.name for s in loaded.subscriptions if s.source == "module launcher"]
    assert launcher and all(name.startswith("launcher.") for name in launcher), loaded
    assert not [r for r in loaded.refused if r.source == "module launcher"], loaded


# --- when it asks -------------------------------------------------------------------------------

class Proc:
    def __init__(self, pid, code=None):
        self.pid, self.code = pid, code

    def poll(self):
        return self.code


class Spawner:
    """`moxi.proc.spawn`'s detached start as the timer calls it: the output file is made
    before the child would run; `writes` is what the child writes into it."""

    def __init__(self):
        self.argvs: list[list[str]] = []
        self.outputs: list[Path] = []
        self.procs: list[Proc] = []
        self.error: OSError | None = None
        self.writes = b""

    def __call__(self, argv, *, output):
        if self.error:
            raise self.error
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        Path(output).write_bytes(self.writes)
        self.argvs.append(argv)
        self.outputs.append(Path(output))
        proc = Proc(1000 + len(self.procs))
        self.procs.append(proc)
        return proc


def make_timer(tmp_path, subs, *, env=None, entries=None, alive=None):
    spawner = Spawner()
    config = [entries if entries is not None else []]
    t = Timer(config_entries=lambda: config[0], modules=subs,
              process_env=env or (lambda pid: {}), spawn=spawner,
              alive=alive or (lambda pid, started: True),
              log_file=tmp_path / "state" / "timer.jsonl")
    return t, spawner, config


def raw_sub(exe, **fields):
    return checked(sub(exe, **fields))


def asks(t, live, now):
    return [(e["subscriber"], e["session"]) for e in t.tick(live, now)]


def test_it_asks_once_on_the_first_tick_at_or_past_at(tmp_path, exe):
    t, spawner, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0)])
    live = {A: record()}
    assert asks(t, live, T0 + TTL - 5) == []
    assert asks(t, live, T0 + TTL + 3) == [("r", A)]
    assert spawner.argvs == [[str(exe), "--session", A]]
    assert asks(t, live, T0 + TTL + 13) == []
    assert asks(t, live, T0 + TTL + 5000) == []


def test_a_held_session_is_asked_once_a_window_until_it_leaves_the_list(tmp_path, exe):
    """A session whose list the watcher could not read this tick is held: the timer asks
    nothing about it and, once it is live again, does not ask a second time in the same
    window."""
    t, _, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0)])
    assert asks(t, {A: record()}, T0 + TTL) == [("r", A)]
    assert [(e["subscriber"], e["session"])
            for e in t.tick({B: record(B, pid=8)}, T0 + TTL + 10, held={A})] == [("r", B)]
    assert asks(t, {A: record()}, T0 + TTL + 20) == []
    t.tick({B: record(B, pid=8)}, T0 + TTL + 30)
    assert asks(t, {A: record()}, T0 + TTL + 40) == [("r", A)], "unheld, its track went"


def test_every_repeats_from_the_last_ask_while_the_window_is_open(tmp_path, exe):
    t, _, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0, every=120)])
    live = {A: record()}
    times = [T0 + TTL + d for d in (0, 10, 110, 120, 130, 240, 250)]
    got = [bool(asks(t, live, now)) for now in times]
    assert got == [True, False, False, True, False, True, False]


def test_until_closes_the_window(tmp_path, exe):
    t, _, _ = make_timer(tmp_path, [raw_sub(exe, name="kw", at=-900, until=0, every=120)])
    live = {A: record()}
    times = [T0 + TTL + d for d in (-901, -900, -780, -660, -120, -1, 0, 120)]
    got = [bool(asks(t, live, now)) for now in times]
    assert got == [False, True, True, True, True, False, False, False]


def test_a_moved_clock_opens_a_new_window(tmp_path, exe):
    t, _, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0)])
    assert asks(t, {A: record()}, T0 + TTL) == [("r", A)]
    later = T0 + 4000
    assert asks(t, {A: record(last_request=later)}, later + 10) == []
    assert asks(t, {A: record(last_request=later)}, later + TTL) == [("r", A)]
    # A re-read that gives the same clock within a rounding error is the same clock.
    assert asks(t, {A: record(last_request=later + 0.0001)}, later + TTL + 10) == []


def test_a_session_that_leaves_the_list_is_forgotten(tmp_path, exe):
    t, _, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0)])
    assert asks(t, {A: record(), B: record(B)}, T0 + TTL) == [("r", A), ("r", B)]
    assert asks(t, {B: record(B)}, T0 + TTL + 10) == []
    assert ("r", A) not in t.tracks
    assert asks(t, {A: record(), B: record(B)}, T0 + TTL + 20) == [("r", A)]


def test_a_tick_with_no_live_list_changes_nothing(tmp_path, exe):
    t, _, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0)])
    assert asks(t, {A: record()}, T0 + TTL) == [("r", A)]
    assert asks(t, None, T0 + TTL + 10) == []
    assert ("r", A) in t.tracks
    assert asks(t, {A: record()}, T0 + TTL + 20) == []


def test_a_held_session_keeps_its_track_and_is_not_asked_about(tmp_path, exe):
    t, _, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0)])
    assert asks(t, {A: record()}, T0 + TTL) == [("r", A)]
    assert [(e["subscriber"], e["session"])
            for e in t.tick({B: record(B)}, T0 + TTL + 10, held={A})] == [("r", B)]
    assert ("r", A) in t.tracks
    assert asks(t, {A: record(), B: record(B)}, T0 + TTL + 20) == []


def test_after_a_restart_it_asks_inside_a_window_and_not_for_a_closed_one(tmp_path, exe):
    subs = [raw_sub(exe, name="r", at=0), raw_sub(exe, name="kw", at=-900, until=0)]
    t, _, _ = make_timer(tmp_path, subs)
    assert asks(t, {A: record()}, T0 + TTL - 100) == [("kw", A)]
    fresh, _, _ = make_timer(tmp_path, subs)        # the watcher restarted
    assert asks(fresh, {A: record()}, T0 + TTL - 50) == [("kw", A)]
    again, _, _ = make_timer(tmp_path, subs)
    assert asks(again, {A: record()}, T0 + TTL + 30) == [("r", A)]


@pytest.mark.parametrize("rec", [record(last_request=None, kind="fresh"),
                                 record(ttl=None, kind="unknown"),
                                 record(last_request=None, ttl=None, kind="unknown")])
def test_a_session_with_no_clock_is_not_asked_about(tmp_path, exe, rec):
    t, _, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=-1e9)])
    assert asks(t, {A: rec}, T0 + TTL) == []


@pytest.mark.parametrize("want, env, met", [
    ({"V": "on"}, {"V": "on"}, True),
    ({"V": "on"}, {"V": "off"}, False),
    ({"V": "on"}, {}, False),
    ({"V": "*"}, {"V": "/some/dir"}, True),
    ({"V": "*"}, {"V": ""}, False),
    ({"V": "on", "W": "*"}, {"V": "on"}, False),
    ({"V": "on"}, None, False),
])
def test_requires_env_reads_the_sessions_process(tmp_path, exe, want, env, met):
    seen = []

    def process_env(pid):
        seen.append(pid)
        return env

    t, _, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0, requires_env=want)],
                         env=process_env)
    assert bool(asks(t, {A: record(pid=777)}, T0 + TTL)) is met
    assert seen == [777]


def test_requires_env_not_met_is_checked_again_at_the_next_tick(tmp_path, exe):
    env = {}
    t, _, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0, requires_env={"V": "on"})],
                         env=lambda pid: env)
    assert asks(t, {A: record()}, T0 + TTL) == []
    env["V"] = "on"
    assert asks(t, {A: record()}, T0 + TTL + 10) == [("r", A)]


# --- what it says it asks -------------------------------------------------------------------

class Environs:
    """A counting process environment reader: `envs` by pid, None for a pid not in it."""

    def __init__(self, envs=None):
        self.envs = dict(envs or {})
        self.reads: list[int] = []

    def __call__(self, pid):
        self.reads.append(pid)
        return self.envs.get(pid)


def test_asking_names_the_subscriptions_the_process_meets(tmp_path, exe):
    subs = [raw_sub(exe, name="plain", at=0),
            raw_sub(exe, name="needs-v", at=0, requires_env={"V": "*"}),
            raw_sub(exe, name="needs-w", at=0, requires_env={"W": "on"})]
    environs = Environs({7: {"V": "x", "W": "off"}})
    t, _, _ = make_timer(tmp_path, subs, env=environs)
    t.reload()
    assert t.asking(A, 7) == ("needs-v", "plain")
    # a process whose environment can't be read meets only the plain one
    assert t.asking(B, 8) == ("plain",)


def test_asking_is_none_before_the_first_reload(tmp_path, exe):
    environs = Environs({7: {"V": "x"}})
    t, _, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0, requires_env={"V": "*"})],
                         env=environs)
    assert t.asking(A, 7) is None
    assert environs.reads == []
    t.tick({}, T0)
    assert t.asking(A, 7) == ("r",)


def test_asking_reads_no_env_without_a_subscription_that_needs_one(tmp_path, exe):
    environs = Environs({7: {"V": "x"}})
    t, _, _ = make_timer(tmp_path, [], env=environs)
    t.reload()
    assert t.asking(A, 7) == ()
    t, _, _ = make_timer(tmp_path, [raw_sub(exe, name="plain", at=0)], env=environs)
    t.reload()
    assert t.asking(A, 7) == ("plain",)
    t.tick({A: record(pid=7)}, T0 + TTL)
    assert environs.reads == []


def test_the_env_is_read_once_over_several_ticks(tmp_path, exe):
    environs = Environs({7: {"V": "on"}})
    t, _, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0, every=10,
                                            requires_env={"V": "on"})], env=environs)
    live = {A: record(pid=7)}
    t.reload()
    for n in range(4):
        assert t.asking(A, 7) == ("r",)
        assert asks(t, live, T0 + TTL + 10 * n) == [("r", A)]
    assert environs.reads == [7]


def test_an_env_that_cannot_be_read_is_read_again_once_a_tick(tmp_path, exe):
    environs = Environs()
    t, _, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0, requires_env={"V": "on"})],
                         env=environs)
    live = {A: record(pid=7)}
    t.reload()
    for n in range(3):
        assert t.asking(A, 7) == ()
        assert asks(t, live, T0 + TTL + n) == []
    assert environs.reads == [7, 7, 7]
    environs.envs[7] = {"V": "on"}
    assert t.asking(A, 7) == ("r",)
    assert asks(t, live, T0 + TTL + 5) == [("r", A)]
    assert environs.reads == [7, 7, 7, 7]


def test_a_session_that_leaves_the_live_list_has_its_env_forgotten(tmp_path, exe):
    environs = Environs({7: {"V": "on"}, 9: {"V": "on"}})
    t, _, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0, requires_env={"V": "on"})],
                         env=environs)
    t.reload()
    t.asking(A, 7)
    t.tick({A: record(pid=7)}, T0)
    t.tick({B: record(B, pid=8)}, T0 + 10)
    assert (A, 7) not in t.environs
    t.asking(A, 7)
    assert environs.reads == [7, 7]
    # a new process for the same session is read again
    t.tick({A: record(pid=9)}, T0 + 20)
    t.asking(A, 9)
    assert environs.reads == [7, 7, 9] and set(t.environs) == {(A, 9)}


def test_a_changed_set_of_subscriptions_changes_the_answer_at_the_next_tick(tmp_path, exe):
    environs = Environs({7: {"V": "on"}})
    subs = [raw_sub(exe, name="r", at=0)]
    t = Timer(alive=ALIVE, modules=lambda: list(subs), process_env=environs, spawn=Spawner(),
              log_file=tmp_path / "timer.jsonl")
    t.tick({A: record(pid=7)}, T0)
    assert t.asking(A, 7) == ("r",)
    subs.append(raw_sub(exe, name="kw", at=-900, requires_env={"V": "on"}))
    assert t.asking(A, 7) == ("r",)
    t.tick({A: record(pid=7)}, T0 + 10)
    assert t.asking(A, 7) == ("kw", "r")
    subs.clear()
    t.tick({A: record(pid=7)}, T0 + 20)
    assert t.asking(A, 7) == ()


def test_read_process_env_reads_a_process_and_none_for_a_gone_one():
    env = timer.read_process_env(os.getpid())
    assert env is not None
    # Windows compares names without case, and its PATH is often spelled `Path`.
    path = ({k.upper(): v for k, v in env.items()}.get("PATH") if sys.platform == "win32"
            else env.get("PATH"))
    assert path == os.environ.get("PATH")
    import subprocess

    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    assert timer.read_process_env(gone.pid) is None


def test_read_process_env_is_moxi_procs_reader(monkeypatch):
    from moxi import proc

    monkeypatch.setattr(proc, "process_env", lambda pid: {"PID": str(pid)})
    assert timer.read_process_env(7) == {"PID": "7"}
    monkeypatch.setattr(proc, "process_env", lambda pid: None)
    assert timer.read_process_env(7) is None


@pytest.mark.parametrize("platform, expected",
                         [("linux", True), ("darwin", True), ("win32", False)])
def test_env_checkable_asks_the_platform_and_reads_no_process(monkeypatch, platform,
                                                              expected):
    from moxi import proc

    def refuse(*_):
        raise AssertionError("env_checkable read a process")

    monkeypatch.setattr(proc, "process_env", refuse)
    monkeypatch.setattr(timer, "read_process_env", refuse)
    monkeypatch.setattr(sys, "platform", platform)
    assert REAL_ENV_CHECKABLE() is expected


def test_a_subscription_needing_env_never_asks_where_env_cannot_be_read(tmp_path, exe):
    t, spawner, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0,
                                                  requires_env={"V": "on"})],
                               env=lambda pid: None)
    assert asks(t, {A: record()}, T0 + TTL) == []
    assert spawner.argvs == []


# --- the log ------------------------------------------------------------------------------------

def logged(t) -> list[dict]:
    return timer.read_log(t.log_file)


def test_one_line_per_ask_when_the_process_exits(tmp_path, exe):
    t, spawner, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0)])
    t.tick({A: record(pid=55)}, T0 + TTL + 2)
    assert logged(t) == []                       # it does not wait
    spawner.procs[0].code = 3
    t.tick({A: record(pid=55)}, T0 + TTL + 12)
    (line,) = logged(t)
    assert line == {"v": 1, "at": T0 + TTL + 2, "subscriber": "r", "source": "config",
                    "session": A, "pid": 55, "age": TTL + 2, "last_request": T0,
                    "child": 1000, "exit": 3, "ended": T0 + TTL + 12, "error": None,
                    "output": None}


def test_a_start_that_fails_is_logged_at_once(tmp_path, exe):
    t, spawner, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0)])
    spawner.error = PermissionError(13, "Permission denied")
    t.tick({A: record()}, T0 + TTL)
    (line,) = logged(t)
    assert line["child"] is None and line["exit"] is None
    assert line["error"] == f"could not start {exe}: Permission denied"


def test_close_logs_what_still_runs(tmp_path, exe):
    t, spawner, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0)])
    t.tick({A: record()}, T0 + TTL)
    t.close(T0 + TTL + 1)
    (line,) = logged(t)
    assert line["exit"] is None and line["error"] == "still running when the watcher stopped"
    assert t.pending == []


def test_the_log_moves_aside_past_its_limit(tmp_path):
    path = tmp_path / "timer.jsonl"
    for i in range(5):
        timer.append_log(path, {"i": i}, limit=9)
    assert path.with_name("timer.jsonl.1").exists()
    assert [e["i"] for e in timer.read_log(path)] == [4]


def test_read_log_skips_a_cut_first_line_and_junk(tmp_path):
    path = tmp_path / "timer.jsonl"
    path.write_text('{"i": 1}\nnot json\n[1]\n{"i": 2}\n')
    assert timer.read_log(path) == [{"i": 1}, {"i": 2}]
    assert timer.read_log(path, tail=12) == [{"i": 2}]
    assert timer.read_log(tmp_path / "absent") == []


def test_the_log_is_under_caches_state_dir(own_roots):
    assert timer.log_path() == own_roots / "state" / "cache" / "timer.jsonl"


# --- a real start -------------------------------------------------------------------------------

@pytest.mark.skipif(not sys.platform.startswith("linux"),
                    reason="the probe reads its fds through /proc, which is Linux's own")
def test_the_run_starts_detached_with_no_shell(tmp_path):
    out = tmp_path / "out.json"
    probe = tmp_path / "probe"
    probe.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "json.dump({'argv': sys.argv[1:], 'sid': os.getsid(0), 'pid': os.getpid(),\n"
        "           'stdin': os.readlink('/proc/self/fd/0'),\n"
        "           'stdout': os.readlink('/proc/self/fd/1')},\n"
        f"          open({str(out)!r}, 'w'))\n")
    probe.chmod(0o755)
    s = checked({"name": "probe", "at": 0, "run": [str(probe), "{session}", "$HOME", "a b",
                                                   "{pid}"]})
    t = Timer(alive=ALIVE, config_entries=lambda: [], modules=[s], log_file=tmp_path / "timer.jsonl")
    (entry,) = t.tick({A: record(pid=31)}, T0 + TTL)
    output = entry["output"]
    deadline = time.time() + PROC_WAIT_S
    while not t.pending == [] and time.time() < deadline:
        time.sleep(0.05)
        t.reap()
    assert t.pending == []
    got = json.loads(out.read_text())
    assert got["argv"] == [A, "$HOME", "a b", "31"]
    assert got["sid"] == got["pid"] == entry["child"]       # a session of its own
    assert got["stdin"] == "/dev/null" and got["stdout"] == output   # its own file
    (line,) = timer.read_log(tmp_path / "timer.jsonl")
    assert line["exit"] == 0 and line["child"] == entry["child"]


def test_on_windows_an_ask_starts_through_moxi_procs_detached_spawn(tmp_path, exe,
                                                                     monkeypatch):
    from moxi import proc

    started, codes = [], {4242: None}
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(proc, "spawn",
                        lambda argv, **kw: started.append((argv, kw)) or 4242)
    monkeypatch.setattr(proc, "status", lambda pid: codes[pid])
    t = Timer(alive=ALIVE, config_entries=lambda: [], modules=[raw_sub(exe, name="r", at=0)],
              process_env=lambda pid: {}, log_file=tmp_path / "timer.jsonl")
    (entry,) = t.tick({A: record(pid=31)}, T0 + TTL)
    output = tmp_path / "asks" / f"{int((T0 + TTL) * 1000)}-1-r.log"
    assert started == [([str(exe), "--session", A], {"detached": True, "output": output})]
    assert entry["child"] == 4242 and entry["output"] == str(output)
    t.reap(T0 + TTL + 1)
    assert logged(t) == []                       # still running: nothing written yet
    codes[4242] = 3
    t.reap(T0 + TTL + 2)
    (line,) = logged(t)
    assert line["child"] == 4242 and line["exit"] == 3 and line["ended"] == T0 + TTL + 2
    assert line["error"] is None
    assert line["output"] is None                # no file was made, so none is named


def test_a_windows_ask_whose_status_is_no_longer_held_logs_no_exit(tmp_path, exe,
                                                                     monkeypatch):
    from moxi import proc

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(proc, "spawn", lambda argv, **kw: 4242)

    def dropped(pid):
        raise LookupError(pid)

    monkeypatch.setattr(proc, "status", dropped)
    t = Timer(alive=ALIVE, config_entries=lambda: [], modules=[raw_sub(exe, name="r", at=0)],
              process_env=lambda pid: {}, log_file=tmp_path / "timer.jsonl")
    t.tick({A: record(pid=31)}, T0 + TTL)
    t.reap(T0 + TTL + 1)
    (line,) = logged(t)
    assert line["exit"] is None and line["ended"] == T0 + TTL + 1
    assert line["error"] == "its exit status is not known: it was no longer held"


def test_every_ask_names_its_own_file_made_at_its_start(tmp_path, exe):
    t, spawner, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0)])
    (entry,) = t.tick({A: record()}, T0 + TTL)
    output = tmp_path / "state" / "asks" / f"{int((T0 + TTL) * 1000)}-1-r.log"
    assert entry["output"] == str(output) and spawner.outputs == [output]
    assert output.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="a POSIX start of moxi.proc's own")
def test_a_detached_asks_poll_reads_its_exit_status(tmp_path):
    from moxi import proc

    pid = proc.spawn([sys.executable, "-c", "import sys; sys.exit(4)"], detached=True)
    ask = timer.Detached(pid)
    deadline = time.time() + PROC_WAIT_S
    code = ask.poll()
    while code is None and time.time() < deadline:
        time.sleep(0.05)
        code = ask.poll()
    assert code == 4
    with pytest.raises(LookupError):
        ask.poll()


# --- Windows asks, run here with the platform patched, so the real detached spawn runs ------

def py_sub(name: str, code: str, **fields) -> Subscription:
    return checked({"name": name, "at": 0, "run": [sys.executable, "-c", code], **fields})


@pytest.fixture
def as_windows(monkeypatch):
    if sys.platform == "win32":
        return
    monkeypatch.setattr(sys, "platform", "win32")


def reap_all(t: Timer, timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    while t.pending and time.time() < deadline:
        time.sleep(0.05)
        t.reap()
    assert t.pending == []


def test_a_windows_ask_logs_its_exit_and_keeps_what_it_wrote(tmp_path, as_windows):
    t = Timer(alive=ALIVE, config_entries=lambda: [], log_file=tmp_path / "timer.jsonl",
              modules=[py_sub("err", "import sys; sys.stderr.write('it broke\\n'); "
                                     "print('and said so'); sys.exit(3)")])
    (entry,) = t.tick({A: record(pid=31)}, T0 + TTL)
    output = tmp_path / "asks" / f"{int((T0 + TTL) * 1000)}-1-err.log"
    assert entry["output"] == str(output)
    reap_all(t)
    (line,) = logged(t)
    assert line["exit"] == 3 and line["error"] is None and line["output"] == str(output)
    assert sorted(output.read_text().splitlines()) == ["and said so", "it broke"]


def test_a_windows_ask_that_writes_nothing_leaves_no_file(tmp_path, as_windows):
    t = Timer(alive=ALIVE, config_entries=lambda: [], log_file=tmp_path / "timer.jsonl",
              modules=[py_sub("quiet", "pass")])
    t.tick({A: record(pid=31)}, T0 + TTL)
    reap_all(t)
    (line,) = logged(t)
    assert line["exit"] == 0 and line["output"] is None
    assert list((tmp_path / "asks").iterdir()) == []


def test_a_windows_asks_file_keeps_its_last_256_kib(tmp_path, as_windows):
    lines = 40_000  # 8 bytes each: 320,000 bytes, past the 262,144 kept
    t = Timer(alive=ALIVE, config_entries=lambda: [], log_file=tmp_path / "timer.jsonl",
              modules=[py_sub("loud", "import sys\n"
                                      f"for i in range({lines}): "
                                      "sys.stdout.buffer.write(b'%07d\\n' % i)")])
    t.tick({A: record(pid=31)}, T0 + TTL)
    reap_all(t)
    (line,) = logged(t)
    whole = b"".join(b"%07d\n" % i for i in range(lines))
    kept = Path(line["output"]).read_bytes()
    assert len(kept) == timer.ASK_OUTPUT_LIMIT == 256 * 1024
    assert kept == whole[-timer.ASK_OUTPUT_LIMIT:]


def _old_files(asks: Path, count: int, first_ms: int) -> list[Path]:
    asks.mkdir(parents=True, exist_ok=True)
    made = []
    for i in range(count):
        path = asks / f"{first_ms + i}-{i}-old.log"
        path.write_text("x")
        made.append(path)
    return made


def test_a_windows_ask_keeps_the_newest_32_files(tmp_path, as_windows):
    asks = tmp_path / "asks"
    old = _old_files(asks, 32, 1_000_000_000_000)
    other = asks / "notes.txt"            # not an ask's file: never touched
    other.write_text("mine")
    t = Timer(alive=ALIVE, config_entries=lambda: [], log_file=tmp_path / "timer.jsonl",
              modules=[py_sub("r", "print('hi')")])
    t.tick({A: record(pid=31)}, T0 + TTL)
    assert not old[0].exists() and all(p.exists() for p in old[1:])
    assert other.exists()
    reap_all(t)
    assert len([p for p in asks.iterdir() if p.suffix == ".log"]) == 32


def test_files_sort_by_time_then_count_not_by_name(tmp_path, as_windows):
    asks = tmp_path / "asks"
    asks.mkdir()
    early = asks / "1000000000000-9-old.log"   # sorts after the next one by name
    late = asks / "1000000000000-10-old.log"
    for path in (early, late, *_old_files(asks, 30, 1_000_000_000_001)):
        path.write_text("x")
    t = Timer(alive=ALIVE, config_entries=lambda: [], log_file=tmp_path / "timer.jsonl",
              modules=[py_sub("r", "pass")])
    t.tick({A: record(pid=31)}, T0 + TTL)
    assert not early.exists() and late.exists()
    reap_all(t)


def test_a_pending_asks_file_is_never_deleted(tmp_path, as_windows):
    gate = tmp_path / "go"
    wait = (f"import os, time\nwhile not os.path.exists({str(gate)!r}): time.sleep(0.02)\n"
            "print('done')")
    t = Timer(alive=ALIVE, config_entries=lambda: [], log_file=tmp_path / "timer.jsonl",
              modules=[py_sub("slow", wait, every=10)])
    now = T0 + TTL
    (first,) = t.tick({A: record(pid=31)}, now)
    held = Path(first["output"])
    old = _old_files(tmp_path / "asks", 31, int(now * 1000) + 1)
    t.tick({A: record(pid=31)}, now + 10)    # 32 files: the oldest is pending, kept
    assert held.exists() and all(p.exists() for p in old)
    t.tick({A: record(pid=31)}, now + 20)    # 33: the pending one is skipped, the next goes
    assert held.exists() and not old[0].exists() and all(p.exists() for p in old[1:])
    gate.touch()
    reap_all(t)
    assert [line["exit"] for line in logged(t)] == [0, 0, 0]
    assert held.read_text().strip() == "done"


def test_a_failed_delete_is_tried_again_at_the_next_ask(tmp_path, as_windows, monkeypatch):
    old = _old_files(tmp_path / "asks", 32, 1_000_000_000_000)
    real = timer._remove
    refused = []

    def remove(path):
        if path == old[0] and not refused:
            refused.append(path)
            return False                   # held open by an ask from before a restart
        return real(path)

    monkeypatch.setattr(timer, "_remove", remove)
    t = Timer(alive=ALIVE, config_entries=lambda: [], log_file=tmp_path / "timer.jsonl",
              modules=[py_sub("r", "print('x')", every=10)])
    t.tick({A: record(pid=31)}, T0 + TTL)
    assert refused == [old[0]] and old[0].exists()
    reap_all(t)
    t.tick({A: record(pid=31)}, T0 + TTL + 10)
    assert not old[0].exists()
    reap_all(t)


def test_a_windows_ask_still_running_at_the_stop_keeps_its_file(tmp_path, as_windows):
    gate = tmp_path / "go"
    wait = (f"import os, time\nprint('started', flush=True)\n"
            f"while not os.path.exists({str(gate)!r}): time.sleep(0.02)")
    t = Timer(alive=ALIVE, config_entries=lambda: [], log_file=tmp_path / "timer.jsonl",
              modules=[py_sub("slow", wait)])
    (entry,) = t.tick({A: record(pid=31)}, T0 + TTL)
    try:
        t.close(T0 + TTL + 1)
        (line,) = logged(t)
        assert line["exit"] is None and line["error"] == "still running when the watcher stopped"
        assert line["output"] == entry["output"] and Path(line["output"]).exists()
    finally:
        gate.touch()


def test_a_windows_ask_that_cannot_start_leaves_no_file(tmp_path, as_windows):
    def start(argv, output=None):
        return timer.spawn([str(tmp_path / "missing")], output=output)

    t = Timer(alive=ALIVE, config_entries=lambda: [], log_file=tmp_path / "timer.jsonl",
              modules=[py_sub("r", "pass")], spawn=start)
    (entry,) = t.tick({A: record(pid=31)}, T0 + TTL)
    assert entry["error"].startswith(f"could not start {sys.executable}")
    (line,) = logged(t)
    assert line["output"] is None and line["child"] is None
    assert list((tmp_path / "asks").iterdir()) == []


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only; owed to Windows")
def test_on_windows_a_real_ask_logs_its_exit_and_its_output(tmp_path):
    t = Timer(alive=ALIVE, config_entries=lambda: [], log_file=tmp_path / "timer.jsonl",
              modules=[py_sub("probe", "import sys; sys.stderr.write('on windows'); "
                                       "sys.exit(3)")])
    (entry,) = t.tick({A: record(pid=31)}, T0 + TTL)
    reap_all(t)
    (line,) = timer.read_log(tmp_path / "timer.jsonl")
    assert line["child"] == entry["child"] and line["exit"] == 3
    assert Path(line["output"]).parent == tmp_path / "asks"
    assert Path(line["output"]).read_text() == "on windows"


# --- loading: the same check at each tick as `timers` and doctor run ------------------------

def test_the_config_is_loaded_again_when_it_changes(tmp_path, exe, caplog):
    caplog.set_level(logging.INFO, logger="moxi.cache")
    t, _, config = make_timer(tmp_path, [], entries=[sub(exe, name="r"),
                                                     sub(exe, name="bad", run=["~/x"])])
    t.tick({}, T0)
    t.tick({}, T0 + 10)
    refusals = [r for r in caplog.messages if "refused subscription" in r]
    assert refusals == ["timer: refused subscription bad (config): run[0] '~/x' starts "
                        "with ~, which nothing expands: write the absolute path"]
    assert [s.name for s in t.loaded.subscriptions] == ["r"]
    t.tick({A: record()}, T0 + TTL)
    assert ("r", A) in t.tracks
    config[0] = [sub(exe, name="q")]
    t.tick({A: record()}, T0 + TTL + 10)
    assert [s.name for s in t.loaded.subscriptions] == ["q"]
    assert ("r", A) not in t.tracks and ("q", A) in t.tracks


def test_a_refusal_lasts_only_while_its_cause_does(tmp_path, caplog):
    """A run[0] missing at the first tick (a venv mid-rebuild) is refused, and taken up at
    the next tick once it is an executable file; refused again when it goes. Each refusal
    is logged once when it appears, not once per tick."""
    caplog.set_level(logging.INFO, logger="moxi.cache")
    late = tmp_path / "bin" / "late"
    t, spawner, _ = make_timer(tmp_path, [], entries=[sub(late, name="late", at=0,
                                                          every=60)])
    live = {A: record()}
    assert asks(t, live, T0 + TTL) == [] and asks(t, live, T0 + TTL + 1) == []
    assert [r.name for r in t.loaded.refused] == ["late"]
    late.parent.mkdir()
    late.write_text("#!/bin/sh\nexit 0\n")
    late.chmod(0o755)
    assert asks(t, live, T0 + TTL + 2) == [("late", A)]
    assert [s.name for s in t.loaded.subscriptions] == ["late"] and not t.loaded.refused
    late.unlink()
    assert asks(t, live, T0 + TTL + 100) == [] and asks(t, live, T0 + TTL + 101) == []
    assert [r.name for r in t.loaded.refused] == ["late"]
    refusals = [m for m in caplog.messages if "refused subscription late" in m]
    assert len(refusals) == 2 and all("not an executable file" in m for m in refusals)
    assert len(spawner.argvs) == 1


def test_a_module_installed_while_the_watcher_runs_is_taken_up(tmp_path, exe):
    """The modules' subscriptions are read at each tick, as `moxi cache timers` reads
    them, not once at the watcher's start."""
    installed: list = []
    mod = timer.check(sub(exe, name="m", at=0), source="module m",
                      resolve=lambda argv0: argv0)
    t, _, _ = make_timer(tmp_path, lambda: list(installed))
    live = {A: record()}
    assert asks(t, live, T0 + TTL) == []
    installed.append(mod)
    assert asks(t, live, T0 + TTL + 1) == [("m", A)]
    installed.clear()
    t.tick(live, T0 + TTL + 2)
    assert t.loaded == timer.Loaded() and ("m", A) not in t.tracks


def test_the_watcher_and_timers_judge_by_the_same_check(own_roots, tmp_path):
    """After each tick, the watcher's timer runs what `moxi cache timers` lists, refused
    or not, at the same config and files."""
    late = tmp_path / "late-bin" / "verb"
    write_cache_config(own_roots, f"""
[[timer.subscriber]]
name = "late"
at = 0
run = ['{late}', "{{session}}"]
""")
    t = Timer(alive=ALIVE, config_entries=lambda: cli._config_entries()[0], spawn=Spawner(),
              log_file=tmp_path / "timer.jsonl")

    def both():
        view = cli.timers_view(T0)
        return ([s.name for s in t.loaded.subscriptions],
                [r.name for r in t.loaded.refused],
                [s["name"] for s in view["subscriptions"]],
                [r["name"] for r in view["refused"]])

    t.tick({}, T0)
    assert both() == ([], ["late"], [], ["late"])
    late.parent.mkdir()
    late.write_text("#!/bin/sh\nexit 0\n")
    late.chmod(0o755)
    t.tick({}, T0 + 1)
    assert both() == (["late"], [], ["late"], [])


def test_the_schema_takes_subscriber_tables(own_roots, exe):
    from moxi_cache.settings import current

    write_cache_config(own_roots, f"""
[[timer.subscriber]]
name = "on-expiry"
at = 0
every = 120
requires_env = {{ RECYCLE_ON_EXPIRY = "on" }}
run = ['{exe}', "clear-expired", "--session", "{{session}}"]
""")
    (entry,) = current()["timer.subscriber"]
    s = checked(entry)
    assert isinstance(s, Subscription)
    assert s.argv(A, 1) == [str(exe), "clear-expired", "--session", A]


# --- the watcher runs it ------------------------------------------------------------------------

def test_the_watcher_hands_its_records_to_the_timer(tmp_path):
    from test_watch import Fake, entry

    root = claude_config() / "projects"
    root.mkdir(parents=True)
    fake = Fake([entry(11, A)])
    w = watch.Watcher(agents=fake.agents, read=fake.read, now=fake.now,
                      started=lambda pid: STARTED, records_dir=tmp_path / "clock")
    w.tick()
    assert set(w.current) == {A} and w.current[A]["pid"] == 11
    assert w.tick_at == fake.t
    fake.doc = watch.AgentsUnreadable("no claude")
    for listing in w.listings.values():
        listing.ask = True
    assert w.tick() == [] and w.current is None


def test_run_ticks_the_timer_after_the_watcher_and_closes_it(tmp_path):
    stop = threading.Event()
    calls = []

    class W:
        records_dir = tmp_path
        current = {A: record()}
        tick_at = T0
        held: set = set()

        def tick(self):
            calls.append("watch")

        def say(self, topic, message):
            if message:
                calls.append(message)

    class T:
        def reload(self):
            calls.append("reload")

        def asking(self, session, pid):
            return ()

        def tick(self, live, now, *, held=()):
            calls.append(("timer", live, now))
            stop.set()

        def close(self):
            calls.append("close")

    w, t = W(), T()
    assert watch.run(watcher=w, timer=t, stop=stop) == 0
    assert calls == ["reload", "watch", ("timer", {A: record()}, T0), "close"]
    assert w.asking == t.asking


def test_a_failing_timer_tick_is_logged_and_the_watcher_goes_on(tmp_path):
    stop = threading.Event()
    said = []

    class W:
        records_dir = tmp_path
        current = None
        tick_at = T0
        held: set = set()
        n = 0

        def tick(self):
            self.n += 1
            if self.n == 2:
                stop.set()

        def say(self, topic, message):
            said.append((topic, message))

    class T:
        closed = False

        def reload(self):
            pass

        def asking(self, session, pid):
            return None

        def tick(self, live, now, *, held=()):
            raise ValueError("boom")

        def close(self):
            T.closed = True

    write_cache_config(Path(os.environ["MOXI_CACHE_HOME"]), "[watch]\ntick_s = 0\n")
    assert watch.run(watcher=W(), timer=T(), stop=stop) == 0
    assert ("timer-error", "the timer's tick failed (ValueError: boom)") in said
    assert T.closed


# --- moxi cache timers and doctor ---------------------------------------------------------------

def run_cli(capsys, *argv):
    code = cli.main(list(argv), prog="moxi cache")
    out = capsys.readouterr()
    return code, out.out


def put_record(rec):
    from moxi_cache import records

    records_dir = records.record_dir()
    records_dir.mkdir(parents=True, exist_ok=True)
    watch.write_record(records_dir, rec)


def test_timers_lists_subscriptions_refusals_sessions_and_next_asks(own_roots, exe, capsys,
                                                                    monkeypatch):
    # The sessions are this test's own process; its environment, read as the timer reads
    # one where it can (the real reader has its own test).
    monkeypatch.setattr(timer, "read_process_env", lambda pid: dict(os.environ))
    write_cache_config(own_roots, f"""
[[timer.subscriber]]
name = "on-expiry"
at = 0
every = 120
requires_env = {{ MOXI_TEST_UNSET_VAR = "on" }}
run = ['{exe}', "clear-expired", "--session", "{{session}}"]

[[timer.subscriber]]
name = "before-expiry"
at = -900
until = 0
every = 120
run = ['{exe}', "refresh", "--session", "{{session}}"]

[[timer.subscriber]]
name = "tilde"
at = 0
run = ["~/bin/x"]
""")
    now = time.time()
    from moxi import proc

    started = proc.identity(os.getpid()).started
    put_record(record(A, os.getpid(), last_request=now - 100, process_started=started))
    put_record(record(B, os.getpid(), last_request=now - TTL + 300,
                      process_started=started))
    code, out = run_cli(capsys, "timers")
    assert code == 0
    assert "subscriptions: 2" in out
    assert "on-expiry (config): at +0s from expiry, every 120s, requires " \
           "MOXI_TEST_UNSET_VAR=on" in out
    assert "refused: 1" in out and "tilde (config): run[0] '~/bin/x' starts with ~" in out
    assert "live sessions: 2" in out
    assert "on-expiry: not asked: the process lacks MOXI_TEST_UNSET_VAR=on" in out
    assert "before-expiry: asks when the window opens, in 43m" in out
    assert "before-expiry: window open: asks at the watcher's next tick" in out

    code, out = run_cli(capsys, "timers", "--json")
    doc = json.loads(out)
    assert [s["name"] for s in doc["subscriptions"]] == ["on-expiry", "before-expiry"]
    assert doc["refused"][0]["name"] == "tilde"
    states = {(s["session"], a["subscriber"]): a["state"] for s in doc["sessions"]
              for a in s["asks"]}
    assert states == {(A, "on-expiry"): "env-not-met", (A, "before-expiry"): "waiting",
                      (B, "on-expiry"): "env-not-met", (B, "before-expiry"): "due"}


def test_timers_reads_the_log_for_the_last_ask(own_roots, exe):
    s = checked(sub(exe, name="kw", at=-900, until=0, every=120))
    once = checked(sub(exe, name="once", at=-900))
    now = T0 + TTL - 500
    rec = record()
    ask = {"subscriber": "kw", "session": A, "at": now - 30, "last_request": T0}
    assert timer.plan(s, rec, now, {}, [ask])["state"] == "repeating"
    assert timer.plan(s, rec, now, {}, [ask])["next_at"] == now + 90
    old = dict(ask, last_request=T0 - 5000)                 # an ask on an older clock
    assert timer.plan(s, rec, now, {}, [old])["state"] == "due"
    assert timer.plan(once, rec, now, {}, [dict(ask, subscriber="once")])["state"] == "asked"
    assert timer.plan(s, rec, T0 + TTL + 1, {}, [])["state"] == "closed"
    assert timer.plan(s, record(last_request=None), now, {}, [])["state"] == "no-clock"
    late = dict(ask, at=T0 + TTL - 60)
    assert timer.plan(s, rec, T0 + TTL - 30, {}, [late])["state"] == "asked"


def test_timers_with_no_watcher_and_no_subscriptions(capsys):
    code, out = run_cli(capsys, "timers")
    assert code == 0
    assert "subscriptions: 0 (none: nothing is asked)" in out
    assert "live sessions: none in the watcher's records" in out


def test_timers_with_a_config_in_error(own_roots, capsys):
    write_cache_config(own_roots, "[[timer.subscriber]\n")
    code, out = run_cli(capsys, "timers")
    assert code == 0 and out.startswith("cache's config cannot be read")


def test_doctor_lists_the_subscriptions_and_the_refused(own_roots, exe, capsys):
    write_cache_config(own_roots, f"""
[[timer.subscriber]]
name = "ok"
at = 0
run = ['{exe}']

[[timer.subscriber]]
name = "rel"
at = 0
run = ["bin/verb"]
""")
    code, out = run_cli(capsys, "doctor")
    assert code == 0
    assert "timer: 1 subscription(s), 0 from modules, 1 from your config: ok" in out
    assert "timer: refused rel (config): run[0] 'bin/verb' is not an absolute path" in out
    assert "timer log: " in out and "(no ask yet)" in out


# --- the Windows refusals, where cache's own doctor, timers and asking show them ----------------

def test_on_windows_a_requires_env_subscription_is_refused_everywhere_it_shows(
        own_roots, exe, monkeypatch, capsys):
    write_cache_config(own_roots, f"""
[[timer.subscriber]]
name = "warm"
at = 0
run = ['{exe}']
requires_env = {{ V = "on" }}

[[timer.subscriber]]
name = "plain"
at = 0
run = ['{exe}']
""")
    monkeypatch.setattr(timer, "from_modules", lambda *a, **kw: [])
    monkeypatch.setattr(timer, "env_checkable", lambda: False)
    view = cli.timers_view()
    assert [s["name"] for s in view["subscriptions"]] == ["plain"]
    assert view["refused"] == [{"name": "warm", "source": "config",
                                "reason": timer.ENV_REFUSAL}]
    assert api.asking({}) == ("plain",) and api.asking({"V": "on"}) == ("plain",)
    cli.main(["timers"])
    assert f"warm (config): {timer.ENV_REFUSAL}" in capsys.readouterr().out
    cli.main(["doctor"])
    assert f"timer: refused warm (config): {timer.ENV_REFUSAL}" in capsys.readouterr().out
    monkeypatch.setattr(timer, "env_checkable", lambda: True)
    assert api.asking({"V": "on"}) == ("plain", "warm") and api.asking({}) == ("plain",)


def test_asking_never_answers_null(own_roots, monkeypatch):
    monkeypatch.setattr(timer, "from_modules", lambda *a, **kw: [])
    for checkable in (True, False):
        monkeypatch.setattr(timer, "env_checkable", lambda: checkable)
        assert api.asking({}) == ()


# --- the batch refusal on Windows -------------------------------------------------------------

BATCH_NAMES = ["t.cmd", "t.CMD", "t.bat", "t.cmd ", "t.cmd.", "t.CMD . "]


@pytest.mark.parametrize("name", BATCH_NAMES)
def test_windows_judges_a_batch_name_as_windows_opens_it(name):
    assert timer.windows_batch(name) and timer.windows_batch(f"C:\\tools\\{name}")
    assert timer.windows_batch(f"/opt/tools/{name}")


@pytest.mark.parametrize("name", ["t.exe", "t.cmdx", "cmd.exe", "t.cmd.exe", "bat"])
def test_a_name_windows_does_not_open_as_a_batch_file_is_not_one(name):
    assert not timer.windows_batch(name)


def executable(tmp_path, name: str) -> Path:
    path = tmp_path / "bin" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text("#!/bin/sh\nexit 0\n")
    path.chmod(0o755)
    return path


@pytest.mark.skipif(sys.platform == "win32", reason="names with trailing spaces and dots "
                    "are made on a POSIX file system here; the Windows CI row checks them "
                    "on its own")
@pytest.mark.parametrize("name", BATCH_NAMES)
def test_on_windows_a_batch_run0_is_refused_at_load_and_elsewhere_accepted(
        tmp_path, monkeypatch, name):
    path = executable(tmp_path, name)
    assert isinstance(checked(sub(path)), Subscription)
    monkeypatch.setattr(sys, "platform", "win32")
    got = checked(sub(path))
    assert isinstance(got, Refusal) and got.reason == timer.BATCH_REFUSAL


def test_on_windows_naming_cmd_exe_itself_is_accepted(tmp_path, monkeypatch):
    cmd = executable(tmp_path, "cmd.exe")
    batch = executable(tmp_path, "t.cmd")
    monkeypatch.setattr(sys, "platform", "win32")
    got = checked(sub(cmd, run=[str(cmd), "/c", str(batch), "{session}"]))
    assert isinstance(got, Subscription)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own file system; owed to Windows")
@pytest.mark.parametrize("name", BATCH_NAMES)
def test_on_windows_s_file_system_every_spelling_of_a_batch_file_is_refused(tmp_path, name):
    real = tmp_path / "t.cmd"
    real.write_text("@exit 0\r\n")
    spelled = str(tmp_path / name)
    if name.lower().startswith("t.bat"):
        (tmp_path / "t.bat").write_text("@exit 0\r\n")
    got = checked(sub(tmp_path, run=[spelled]))
    assert isinstance(got, Refusal) and got.reason == timer.BATCH_REFUSAL


# --- the process identity before an ask --------------------------------------------------------

def test_a_record_with_no_start_time_starts_no_ask_and_says_so_once(tmp_path, exe, caplog):
    t, spawner, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0, every=1)])
    for process_started in (None, "absent"):
        rec = record(process_started=None)
        if process_started == "absent":
            del rec["process_started"]
        assert t.tick({A: rec}, T0 + TTL) == []
        assert t.tick({A: rec}, T0 + TTL + 5) == []
    assert spawner.argvs == []
    said = [r.getMessage() for r in caplog.records if "no start time" in r.getMessage()]
    assert len(said) == 1 and A in said[0]


def test_a_dead_or_reused_process_starts_no_ask_and_a_live_one_does(tmp_path, exe, caplog):
    living = {STARTED: False}
    t, spawner, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0)],
                               alive=lambda pid, started: living[started])
    assert t.tick({A: record()}, T0 + TTL) == []
    assert any("has ended or its pid now names another process" in r.getMessage()
               for r in caplog.records)
    living[STARTED] = True
    (entry,) = t.tick({A: record()}, T0 + TTL + 1)
    assert entry["subscriber"] == "r" and A not in t.unverified


def test_the_timers_view_names_a_process_it_cannot_confirm():
    assert timer.process_state(record(process_started=None)) == "no-start-time"
    assert timer.process_state(record(), lambda pid, started: False) == "process-gone"
    assert timer.process_state(record(), lambda pid, started: True) is None
    s = checked({"name": "r", "at": 0, "run": [sys.executable]})
    got = timer.plan(s, record(), T0 + TTL, None, [], process="process-gone")
    assert got["state"] == "process-gone"


@pytest.mark.parametrize("pid_reused", [False, True])
def test_a_real_process_identity_is_read_by_moxi_proc(pid_reused):
    from moxi import proc

    me = proc.identity(os.getpid())
    started = me.started + (100.0 if pid_reused else 0.0)
    assert timer.process_alive(os.getpid(), started) is not pid_reused


# --- the four ends of an ask, and the tail copy ------------------------------------------------

def test_a_start_that_fails_writes_its_line_and_a_log_line_and_keeps_no_file(
        tmp_path, exe, caplog):
    t, spawner, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0)])
    spawner.error = PermissionError(13, "Permission denied")
    (entry,) = t.tick({A: record()}, T0 + TTL)
    (line,) = timer.read_log(t.log_file)
    assert line["error"].startswith("could not start") and line["output"] is None
    assert any("could not start" in r.getMessage() for r in caplog.records)
    assert list((tmp_path / "state" / "asks").iterdir()) == []


def reap_one(t, spawner, writes: bytes, code=0):
    spawner.writes = writes
    (entry,) = t.tick({A: record()}, T0 + TTL)
    spawner.procs[-1].code = code
    t.reap(T0 + TTL + 1)
    return timer.read_log(t.log_file)[-1]


def copied(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith(f"r {A}: ")]


def test_an_empty_file_copies_nothing_and_is_deleted(tmp_path, exe, caplog):
    caplog.set_level(logging.INFO, logger="moxi.cache")
    t, spawner, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0)])
    line = reap_one(t, spawner, b"")
    assert line["output"] is None and copied(caplog) == []


def test_a_reaped_ask_s_output_is_copied_with_its_prefix_and_its_file(tmp_path, exe, caplog):
    caplog.set_level(logging.INFO, logger="moxi.cache")
    t, spawner, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0)])
    line = reap_one(t, spawner, b"session x: nudged\nsecond \xff line\n", code=1)
    assert line["exit"] == 1
    assert copied(caplog) == [f"r {A}: session x: nudged", f"r {A}: second \ufffd line",
                              f"r {A}: output in {line['output']} (0 bytes left out)"]


def test_a_file_over_the_tail_copies_only_its_last_whole_lines(tmp_path, exe, caplog):
    caplog.set_level(logging.INFO, logger="moxi.cache")
    t, spawner, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0)])
    lines = [f"line {n:05d} " + "x" * 50 for n in range(200)]
    data = ("\n".join(lines) + "\n").encode()
    line = reap_one(t, spawner, data)
    got = copied(caplog)
    kept = [g[len(f"r {A}: "):] for g in got[:-1]]
    assert kept == lines[-len(kept):] and 0 < len(kept) < len(lines)
    shown = sum(len(k) + 1 for k in kept)
    assert shown <= timer.TAIL_BYTES
    assert got[-1] == f"r {A}: output in {line['output']} ({len(data) - shown} bytes left out)"


def test_an_ask_pending_at_a_clean_stop_writes_exit_null_and_is_never_copied(
        tmp_path, exe, caplog):
    caplog.set_level(logging.INFO, logger="moxi.cache")
    t, spawner, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0)])
    spawner.writes = b"still writing\n"
    (entry,) = t.tick({A: record()}, T0 + TTL)
    t.close(T0 + TTL + 1)
    (line,) = timer.read_log(t.log_file)
    assert line["exit"] is None and line["error"] == "still running when the watcher stopped"
    assert line["output"] == entry["output"] and Path(line["output"]).exists()
    assert copied(caplog) == []


def test_an_ask_left_at_a_forced_stop_writes_no_line_and_its_file_is_counted_later(
        tmp_path, exe, monkeypatch):
    t, spawner, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0)])
    (entry,) = t.tick({A: record()}, T0 + TTL)
    left = Path(entry["output"])
    del t                                               # no close: a forced stop
    assert timer.read_log(tmp_path / "state" / "timer.jsonl") == []
    left.write_text("it ended after the watcher did\n")
    monkeypatch.setattr(timer, "ASK_FILES_KEPT", 2)
    later, spawner2, _ = make_timer(tmp_path, [raw_sub(exe, name="r", at=0, every=1)])
    later.asked, spawner2.writes = 100, b"done\n"
    for n in range(3):
        later.tick({A: record()}, T0 + TTL + 10 * n)
        for proc_ in spawner2.procs:
            proc_.code = 0
        later.reap(T0 + TTL + 10 * n + 1)
    assert not left.exists()
    assert all(line["output"] != str(left) for line in timer.read_log(later.log_file))


@pytest.mark.skipif(sys.platform == "win32", reason="the probe reads its argv with a POSIX "
                    "shebang; the Windows CI row runs the .exe variant below")
def test_each_word_reaches_the_subscriber_unchanged(tmp_path):
    out = tmp_path / "argv.json"
    words = ["a b", "&", "|", "%PATH%", "^", '"', "$HOME", ";", "x&whoami"]
    s = checked({"name": "argv", "at": 0, "run": [
        sys.executable, "-c",
        f"import json, sys; json.dump(sys.argv[1:], open({str(out)!r}, 'w'))", *words]})
    t = Timer(alive=ALIVE, config_entries=lambda: [], modules=[s],
              log_file=tmp_path / "timer.jsonl")
    t.tick({A: record()}, T0 + TTL)
    deadline = time.time() + PROC_WAIT_S
    while t.pending and time.time() < deadline:
        time.sleep(0.05)
        t.reap()
    assert json.loads(out.read_text()) == words


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only; owed to Windows")
def test_on_windows_each_word_reaches_an_exe_subscriber_unchanged(tmp_path):
    out = tmp_path / "argv.json"
    script = tmp_path / "argv.py"
    script.write_text(f"import json, sys; json.dump(sys.argv[1:], open({str(out)!r}, 'w'))")
    words = ["a b", "&", "|", "%PATH%", "^", '"', "$HOME", ";", "x&whoami"]
    s = checked({"name": "argv", "at": 0, "run": [sys.executable, str(script), *words]})
    t = Timer(alive=ALIVE, config_entries=lambda: [], modules=[s],
              log_file=tmp_path / "timer.jsonl")
    t.tick({A: record()}, T0 + TTL)
    deadline = time.time() + PROC_WAIT_S
    while t.pending and time.time() < deadline:
        time.sleep(0.05)
        t.reap()
    assert json.loads(out.read_text()) == words
