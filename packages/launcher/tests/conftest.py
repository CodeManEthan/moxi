"""What every test of the launcher shares: the one time its launches are named at, a
short startup watch, a `/tmp` of its own for scratch launches, the `slot_target` mark,
which skips a test of the slot target on native Windows unless the test is also marked
`on_windows`, the groups the browser test files are dealt into for xdist's workers, and a
stand-in for the start count `preview` asks for, and a user manager that isn't there for
every slot launch."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from moxi import config, modules

import launcher_starts as starts
from moxi_launcher import api, desktop_names, names, presets, settings, start_count, startup, store
from moxi_launcher.compose import common


@pytest.fixture(autouse=True)
def tracker_announcement(monkeypatch):
    """Keep the optional Tracker announcement independent of the test installation."""
    real = modules.announced
    stamp = {}

    def announced(name):
        if name == "tracker":
            return SimpleNamespace(ok=bool(stamp), session_env=stamp)
        return real(name)

    monkeypatch.setattr(modules, "announced", announced)
    return stamp


#: Why a test marked `slot_target` is skipped on native Windows.
SLOT_TARGET_SKIP = ("the slot target tests drive slots as it runs on tmux; on native "
                    "Windows slots runs on WezTerm, which they don't cover")


def pytest_configure(config):
    config.addinivalue_line("markers", f"slot_target: a test of the slot target; {SLOT_TARGET_SKIP}")
    config.addinivalue_line("markers", "on_windows: a slot target test of a path native Windows "
                            "runs, such as its refusal there; it is not skipped there")


#: How many workers the browser tests run on under `-n`. A worker that runs one keeps a
#: browser and Playwright's driver up to the session's end, and test shells and their
#: launch jobs up while its module runs, so the browser test files are dealt into this
#: many `xdist_group`s, each run whole on one worker under `--dist loadgroup`: the other
#: workers take the rest of the suite, and the suite's memory stays within its line.
BROWSER_GROUPS = 4


def browser_groups(items) -> None:
    """Mark each browser test with its file's group: the file with the most tests goes
    first, each to the group with the fewest so far. A file stays whole and in its order,
    so its module fixtures are made once."""
    files: dict[str, list] = {}
    for item in items:
        if item.get_closest_marker("browser"):
            files.setdefault(item.nodeid.split("::")[0], []).append(item)
    sizes = [0] * BROWSER_GROUPS
    for tests in sorted(files.values(), key=len, reverse=True):
        group = sizes.index(min(sizes))
        sizes[group] += len(tests)
        for item in tests:
            item.add_marker(pytest.mark.xdist_group(f"browser-{group}"))


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items):
    browser_groups(items)
    if sys.platform != "win32":
        return
    skip = pytest.mark.skip(reason=SLOT_TARGET_SKIP)
    for item in items:
        if item.get_closest_marker("slot_target") and not item.get_closest_marker("on_windows"):
            item.add_marker(skip)


@pytest.fixture
def ui_contexts(ui_contexts):
    """ui's `ui_contexts`, with each context's reads of `/api/targets` answered with
    `cloud_offered` false (`launcher_page_kit.without_cloud`), and each context and its
    pages unrouted with errors ignored before ui closes them. Whether cloud is offered
    depends on whether it installs and loads on the machine, so without this a browser
    test would see a Cloud row in the button's menu on one machine and not another. A test
    of the Cloud row answers the read on its page (`test_browser_home_cloud.py`)."""
    import launcher_page_kit as kit

    with kit.without_cloud_contexts(ui_contexts) as open_context:
        yield open_context


@pytest.fixture
def ticking_store_clock(monkeypatch):
    """`store.now` that never gives one time twice. On Windows the wall clock moves in
    steps of about 15 ms, so writes a test makes at once can share a time, and a read of
    what came after a moment (the nudges since a press) misses one made in its step."""
    real = store.now
    last: list[str] = []

    def now() -> str:
        at = real()
        if last and at <= last[0]:
            at = store.stamp(datetime.fromisoformat(last[0]) + timedelta(microseconds=1))
        last[:] = [at]
        return at

    monkeypatch.setattr(store, "now", now)


#: The local time every launch a test makes in its own process is named at.
NAMED_AT = datetime(2026, 11, 8, 12, 45)


@pytest.fixture(autouse=True)
def no_user_manager(monkeypatch):
    """A slot launch asks the user manager for the desktop's names: every test's finds no
    `systemctl`, so it launches as one with no user manager does. A test of the names
    puts its own stand-in in `desktop_names.RUNNER`."""
    monkeypatch.setattr(desktop_names, "RUNNER", lambda argv, *, timeout_s: None)


@pytest.fixture(autouse=True)
def keep_worker_cwd(monkeypatch):
    """Put every test's cwd back at its teardown, whatever stood in for the exec.

    A terminal start chdirs into the launch's folder and a stand-in returns
    without changing back; saving the cwd on the test's `monkeypatch` first
    means its undo restores it, for every stand-in, current and later.
    """
    starts.keep_cwd(monkeypatch)


@pytest.fixture(autouse=True)
def no_reaper(monkeypatch):
    """Each queue tick ends the Moxi scopes whose waiter is gone (`moxi.proc.reap`): a
    test's tick never ends this machine's own. A test of the reaper puts its own in."""
    from moxi import proc

    monkeypatch.setattr(proc, "reap", lambda: [])


@pytest.fixture(autouse=True)
def no_codex_host_refusal(monkeypatch):
    """turns answers its Codex host's refusal and gives no reason, whatever system the
    test runs on, so a headless launch is not held to Unix sockets in Python: a test of
    the refusal puts its own reason in, and a test of an older turns its own answer to
    `presets.headless_without_sockets`."""
    monkeypatch.setattr(presets, "codex_host_refusal", lambda: None)
    monkeypatch.setattr(presets, "headless_without_sockets", lambda: False)


@pytest.fixture(autouse=True)
def one_naming_time(monkeypatch):
    """A launch's name holds the minute it was made in, so a test's launches are all
    named at one time: a preview and the launch it previews can't fall in two minutes."""
    monkeypatch.setattr(names, "now", lambda: NAMED_AT)


#: `common.SCRATCH_TMP` as the launcher has it, before any test puts a stand-in there.
_REAL_SCRATCH_TMP = common.SCRATCH_TMP


@pytest.fixture
def real_scratch_tmp():
    """The folder the launcher makes scratch parents in outside a test."""
    return _REAL_SCRATCH_TMP


@pytest.fixture(autouse=True)
def own_scratch_tmp(tmp_path, monkeypatch):
    """A scratch launch made in this process goes under the test's own stand-in for
    `/tmp`, so `scratch_root()` is `<tmp_path>/tmp/scratch-<uid>`, never the real one."""
    stand_in = tmp_path / "tmp"
    stand_in.mkdir()
    monkeypatch.setattr(common, "SCRATCH_TMP", stand_in)
    return stand_in


#: The startup watch's bound, in seconds, in a test whose launcher config doesn't set
#: `startup.wait_s`.
WATCH_S = 0.5


@pytest.fixture(autouse=True)
def waiter_in_process(monkeypatch):
    """A headless launch's harness is started here, as its waiter would start it, and
    nothing waits for its end: a test stubs `targets._spawn` and sees the harness's own
    command. `test_waiter` puts the real waiter back."""
    from moxi_launcher import targets, waiter

    def under(launch, argv, output):
        return waiter.begin(launch.conn, launch.request_id, argv, cwd=launch.cwd,
                            output=output, env=launch.env)

    monkeypatch.setattr(targets, "_under_waiter", under)


@pytest.fixture(autouse=True)
def no_waiter_outlives_its_test(fence, monkeypatch):
    """End, with its tree, every real waiter (`moxi launcher wait`) a test started that
    still runs when the test ends. A waiter's paths are in the test's short directory,
    whose one-character name the fence gives again to a later test once it is removed,
    so a waiter left running settles under that later test's queue lock, and the later
    test's tick reads `busy`."""
    from moxi import proc

    from moxi_launcher import targets

    started: list[proc.ProcId] = []
    real = targets._spawn

    def spawn(argv, *args, **kwargs):
        pid = real(argv, *args, **kwargs)
        if isinstance(pid, int) and list(argv[1:3]) == ["launcher", "wait"] \
                and (found := proc.identity(pid)) is not None:
            started.append(found)
        return pid

    monkeypatch.setattr(targets, "_spawn", spawn)
    yield
    for waiter_id in started:
        proc.end_tree(waiter_id)


@pytest.fixture(autouse=True)
def short_startup_watch(monkeypatch):
    """Every Claude slot launch watches its startup screens, and without turns the watch
    runs to `startup.wait_s` (20 s by default). A test that sets the key in its config
    file gets that bound; any other gets `WATCH_S`, in this process."""
    real = startup.watch

    def watch(*args, wait_s=None, **kwargs):
        if wait_s is None:
            current = settings.current()
            wait_s = (current["startup.wait_s"]
                      if current.source("startup.wait_s") == config.FILE else WATCH_S)
        return real(*args, wait_s=wait_s, **kwargs)

    monkeypatch.setattr(startup, "watch", watch)


#: `api.start_count` as the launcher has it, before any test puts a stand-in there.
_REAL_START_COUNT = api.start_count


@pytest.fixture(autouse=True)
def no_start_count(monkeypatch):
    """`moxi launcher preview` asks every installed package for its share of the launch's
    start (`api.start_count`), which waits on them: every test gets a stand-in that asks
    nothing and answers no count. A test of the count asks for `real_start_count`."""
    monkeypatch.setattr(api, "start_count", lambda request, composition, *, env=None:
                        start_count.Asked(problem="not counted in this test"))


@pytest.fixture
def real_start_count(monkeypatch):
    """The real `api.start_count`, in place of the suite's stand-in."""
    monkeypatch.setattr(api, "start_count", _REAL_START_COUNT)
