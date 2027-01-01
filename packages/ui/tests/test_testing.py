"""moxi_ui.testing: the plugin's load, the test shell over the fixture module, the
contract, width and clipped-text checks in a browser, and the time arrangements a page's times are
tested in."""

from __future__ import annotations

import base64
import importlib
import os
import re
import shutil
import subprocess
import sys
import textwrap
import threading
import time
import warnings
from contextlib import closing
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from moxi_dev.testing import console_script, short_dir, wait_for
from moxi_ui import testing as kit
from moxi_ui.session import LIMIT, MAX_AGE
from moxi_ui.testing import LANDING_PATH, WAIT_S
from moxi_ui.testing.shell import Session, ShellError
from moxi_ui.testing.times import ARRANGEMENTS, TimeArrangement, no_raw_times
from playwright.sync_api import expect

import fixture_kit

#: The bound on a test that drives a page in this process, kept by a thread that ends the
#: test's process past it. A test whose browser work runs in an inner pytest run is
#: bounded by that run's own timeout instead, which kills the inner run and fails the test.
IN_PAGE = pytest.mark.timeout(120, method="thread")


def test_the_testing_sources_compile_without_warnings():
    source_dir = Path(__file__).parents[1] / "src" / "moxi_ui" / "testing"
    for path in sorted(source_dir.rglob("*.py")):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            compile(path.read_bytes(), str(path), "exec")


def test_loading_the_plugin_imports_no_moxi_ui_submodule_and_no_playwright(tmp_path):
    # moxi-dev's fence, a plugin of every run here, loads core modules of its own; a run
    # without this plugin shows them, so what this plugin adds is told apart from them.
    (tmp_path / "test_plain.py").write_text(textwrap.dedent("""
        import sys

        def test_plain(request):
            loaded = sorted(m for m in sys.modules if m.split(".")[0] in ("moxi_ui", "moxi",
                            "playwright"))
            has = request.config.pluginmanager.has_plugin("moxi_ui")
            print("LOADED", has, *loaded)
    """))

    def loaded(*options: str) -> tuple[str, set[str]]:
        done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-s", "-p",
                               "no:cacheprovider", *options, str(tmp_path)], cwd=tmp_path,
                              capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stdout + done.stderr
        line = next(line for line in done.stdout.splitlines() if "LOADED" in line)
        _, has, *names = line[line.index("LOADED"):].split()
        return has, set(names)

    has, with_plugin = loaded()
    has_not, without = loaded("-p", "no:moxi_ui")
    assert (has, has_not) == ("True", "False")
    assert with_plugin - without == {"moxi_ui", "moxi_ui.testing"}
    assert not {name for name in with_plugin if name.split(".")[0] == "playwright"}


@pytest.mark.parametrize(("name", "launch_options"), [
    ("chromium", {"args": ["--disable-partial-raster"]}),
    ("firefox", {}),
    ("webkit", {}),
])
def test_ui_browser_launch_options(monkeypatch, name, launch_options):
    from playwright import sync_api

    playwright = Mock()
    playwright._dispatcher_fiber.dead = False
    sync_playwright = Mock()
    sync_playwright.return_value.start.return_value = playwright
    monkeypatch.setattr(sync_api, "sync_playwright", sync_playwright)
    request = Mock()
    request.config.getoption.return_value = name
    request.config.stash = pytest.Stash()

    launch = getattr(playwright, name).launch
    with closing(kit.ui_browser.__wrapped__(request)) as fixture:
        assert next(fixture) is launch.return_value
    launch.assert_called_once_with(**launch_options)


@pytest.mark.browser
def test_browser_tests_and_asyncio_run_share_one_pytest_run(tmp_path, ui_browser):
    # The last test uses no browser, so the browser closes in a teardown that runs with
    # Playwright's loop hidden. The child finds the browsers this run uses: under the
    # fence its home is a temporary one.
    browsers = _browsers_dir(ui_browser.browser_type.executable_path)
    (tmp_path / "test_mixed.py").write_text(textwrap.dedent("""
        import asyncio

        async def two():
            return 2

        def test_a_page(ui_browser):
            page = ui_browser.new_page()
            assert page.evaluate("1 + 1") == 2
            page.close()

        def test_asyncio_after_a_browser():
            assert asyncio.run(two()) == 2

        def test_a_page_again(ui_browser):
            test_a_page(ui_browser)

        def test_asyncio_last():
            assert asyncio.run(two()) == 2
    """))
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                           "--ui-browser", ui_browser.browser_type.name, str(tmp_path)],
                          cwd=tmp_path, capture_output=True, text=True, timeout=60,
                          env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(browsers)})
    assert done.returncode == 0, done.stdout + done.stderr
    assert "4 passed" in done.stdout, done.stdout


@pytest.mark.browser
def test_a_context_ui_times_opens_alone_runs_behind_another_tests_browser(
        tmp_path, ui_browser, fixture_site):
    # The second test names no browser fixture: ui_times opens its context while the test
    # runs, on the browser the first test left up, which needs Playwright's loop.
    browsers = _browsers_dir(ui_browser.browser_type.executable_path)
    (tmp_path / "conftest.py").write_text(textwrap.dedent(f"""
        import pytest

        @pytest.fixture(scope="module")
        def ui_shell_options():
            return {{"site": [{str(fixture_site)!r}]}}
    """))
    (tmp_path / "test_late.py").write_text(textwrap.dedent("""
        def test_a_page(ui_browser):
            page = ui_browser.new_page()
            assert page.evaluate("1 + 1") == 2
            page.close()

        def test_a_context_through_ui_times(ui_shell, ui_times):
            page = ui_times.context(ui_shell).pages[0]
            assert page.evaluate("() => navigator.language") == ui_times.locale
    """))
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                           "--ui-browser", ui_browser.browser_type.name, str(tmp_path)],
                          cwd=tmp_path, capture_output=True, text=True, timeout=120,
                          env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(browsers)})
    assert done.returncode == 0, done.stdout + done.stderr
    assert "3 passed" in done.stdout, done.stdout


def test_the_test_shell_serves_the_fixture_and_reaches_its_page_server(ui_shell):
    session = ui_shell.session()
    status, view = session.get("/m/ui/api/modules")
    modules = {m["name"]: m for m in view["modules"]}
    assert status == 200 and modules["fixture"]["mounted"]
    assert {c["name"] for c in modules["fixture"]["components"]} == {
        "page", "banner", "block", "row-one", "row-two", "tag"}
    assert [r["name"] for r in modules["fixture"]["refused"]] == ["later"]
    before = fixture_kit.acts(ui_shell)
    status, answer = session.post("/m/fixture/api/add", {"by": 2})
    assert status == 200 and fixture_kit.acts(ui_shell) == before + 1
    status, summary = session.get("/m/fixture/api/summary")
    assert status == 200 and summary["count"] == answer["count"]
    row = ui_shell.wait_server("fixture", "running")
    with session.stream("/m/ui/api/push?topics=fixture.count") as events:
        assert events.until(lambda name, data: name == "fixture.count")[1] == {"n": answer["count"]}
        assert ui_shell.kill("fixture") == row["pid"]
        assert events.until(lambda name, data: name == "moxi.state")[1]["state"] == "down"
        assert events.until(lambda name, data: name == "moxi.state"
                            and data["state"] == "up")[1]["module"] == "fixture"
    assert ui_shell.wait_server("fixture", lambda r: r["crashes"] >= 1)["crashes"] == 1


def test_a_shell_call_tries_a_missed_proof_again_while_the_shell_runs(ui_shell, monkeypatch):
    from moxi_ui.loopback import api

    real, missed = api.call, []

    def stalled(info, *args, **kwargs):
        # The shell's first two proofs come too late, as under a memory stall.
        if len(missed) < 2:
            missed.append(kwargs["timeout"])
            raise api.NotOurServer("no answer to /api/prove within 1.0 s")
        return real(info, *args, **kwargs)

    monkeypatch.setattr(api, "call", stalled)
    status, data = ui_shell.call("GET", "/m/ui/api/servers")
    assert status == 200 and isinstance(data["servers"], list)
    # Each try has what is left of the one timeout.
    assert len(missed) == 2 and missed[1] <= missed[0]


def test_a_shell_call_whose_proof_never_comes_fails_at_its_timeout(ui_shell, monkeypatch):
    from moxi_ui.loopback import api

    tries = []

    def never(info, *args, **kwargs):
        tries.append(kwargs["timeout"])
        raise api.NotOurServer("no answer to /api/prove within 1.0 s")

    monkeypatch.setattr(api, "call", never)
    with pytest.raises(api.NotOurServer):
        ui_shell.call("GET", "/m/ui/api/servers", timeout=0.2)
    # Windows' clock may not move between the shell's two reads of it, so the first
    # time left can be the bound plus a float's rounding.
    assert len(tries) >= 2 and all(left <= 0.2 + 1e-9 for left in tries)


def test_the_shells_reads_reuse_one_sign_in_so_a_browsers_session_outlives_them(ui_shell):
    # A sign-in of its own stands in for a browser's, made after the shell's first.
    browser = Session.sign_in(ui_shell.port, ui_shell.ticket())
    first = ui_shell.session()
    for _ in range(LIMIT + 5):
        again = ui_shell.session(timeout=10)
        assert again.get("/m/ui/api/modules")[0] == 200
        assert again.timeout == 10
    assert (again.cookie, again.key) == (first.cookie, first.key)
    assert browser.get("/m/ui/api/modules")[0] == 200


def test_the_shells_session_signs_in_again_once_the_shell_drops_it(ui_shells, fixture_site):
    shell = ui_shells(site=[fixture_site])
    kept = shell.session()
    for _ in range(LIMIT):
        Session.sign_in(shell.port, shell.ticket())
    assert kept.get("/m/ui/api/modules")[0] != 200
    again = shell.session()
    assert again.cookie != kept.cookie
    assert again.get("/m/ui/api/modules")[0] == 200


def test_a_fixture_that_fails_its_start_is_a_502_naming_exit_3(ui_shells, fixture_site):
    shell = ui_shells(site=[fixture_site], child_args=["--idle-s", "0.5"])
    fixture_kit.fail_start(shell)
    status, body = shell.session().get("/m/fixture/api/summary")
    assert status == 502 and body["error"] == "start" and body["exit"] == 3
    assert shell.wait_server("fixture", "failed")["failed_in_row"] == 1


@pytest.mark.skipif(not sys.platform.startswith("linux"),
                    reason="reads a page server's environment from /proc")
def test_a_shells_env_reaches_its_page_servers(ui_shells, fixture_site):
    shell = ui_shells(site=[fixture_site], env={"GIT_CONFIG_NOSYSTEM": "1"})
    assert shell.env["GIT_CONFIG_NOSYSTEM"] == "1"
    assert shell.session().get("/m/fixture/api/summary")[0] == 200
    pid = shell.wait_server("fixture", "running")["pid"]
    proc_env = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    assert b"GIT_CONFIG_NOSYSTEM=1" in proc_env
    assert f"HOME={shell.home}".encode() in proc_env


def test_a_shell_reads_the_record_under_the_test_kits_anchor(fence, tmp_path, monkeypatch):
    from moxi_ui.testing.shell import shell_env

    assert shell_env(tmp_path)["MOXI_ANCHOR_HOME"] == str(fence.anchor_home)
    assert shell_env(tmp_path, gateway=True)["MOXI_ANCHOR_HOME"] == str(fence.anchor_home)
    # Outside the kit's fence it still keeps the record under its own home.
    monkeypatch.delenv("MOXI_ANCHOR_HOME")
    env = shell_env(tmp_path)
    assert env["MOXI_ANCHOR_HOME"] == env.get("LOCALAPPDATA", str(tmp_path))


def test_a_shell_anchored_at_home_keeps_the_record_under_its_own_home(fence, tmp_path):
    from moxi_ui.testing.shell import shell_env

    env = shell_env(tmp_path, anchor_at_home=True)
    assert env["MOXI_ANCHOR_HOME"] == env.get("LOCALAPPDATA", str(tmp_path))
    assert env["MOXI_ANCHOR_HOME"] != str(fence.anchor_home)


def test_a_shell_keeps_the_accounts_name_that_getuser_reads_on_windows(tmp_path,
                                                                     monkeypatch):
    from moxi_ui.testing.shell import shell_env

    # A page server that asks `getpass.getuser()` finds the name on Windows only here.
    monkeypatch.setenv("USERNAME", "someone")
    assert shell_env(tmp_path)["USERNAME"] == "someone"
    monkeypatch.delenv("USERNAME")
    assert "USERNAME" not in shell_env(tmp_path)


@pytest.fixture(scope="module")
def wider_fixture_says():
    from moxi_ui import testing

    return testing._in_wider_fixture()


@pytest.fixture
def function_fixture_says():
    from moxi_ui import testing

    return testing._in_wider_fixture()


def test_ui_shells_anchors_a_wider_fixture_s_shell_at_its_home(wider_fixture_says,
                                                                function_fixture_says):
    from moxi_ui import testing

    # A shell a fixture of wider scope starts would otherwise share the run's anchor
    # with every other such shell of the run.
    assert wider_fixture_says is True
    assert function_fixture_says is False
    assert testing._in_wider_fixture() is False


def test_a_shell_and_what_it_starts_carry_the_test_kits_run_name(tmp_path, monkeypatch):
    from moxi.terminal import TEST_RUN_PID_ENV
    from moxi_ui.testing.shell import shell_env

    assert shell_env(tmp_path)[TEST_RUN_PID_ENV] == os.environ[TEST_RUN_PID_ENV]
    # As the shell starts its page servers and the `moxi` commands a save runs.
    done = subprocess.run([sys.executable, "-P", "-c",
                           "import moxi.terminal as t; print(t.agent())"],
                          env=shell_env(tmp_path), capture_output=True, text=True,
                          timeout=60)
    assert done.stdout.strip() == "None", done.stderr
    monkeypatch.delenv(TEST_RUN_PID_ENV)
    assert TEST_RUN_PID_ENV not in shell_env(tmp_path)


def test_a_shells_env_cant_move_it_out_of_its_home(tmp_path):
    from moxi_ui.testing.shell import TestShell, shell_env

    assert shell_env(tmp_path, extra={"PATH": "/opt/bin"})["PATH"] == os.pathsep.join(
        (str(tmp_path / "bin"), "/opt/bin"))
    for key in ("HOME", "MOXI_HOME", "XDG_STATE_HOME", "TMPDIR", "PYTHONPATH",
                "MOXI_ANCHOR_HOME"):
        with pytest.raises(ValueError, match=key):
            TestShell(tmp_path, env={key: str(tmp_path / "elsewhere")})
    with pytest.raises(ValueError, match="strings"):
        TestShell(tmp_path, env={"GIT_CONFIG_NOSYSTEM": 1})


def test_a_shell_cannot_reach_harness_programs_on_the_outer_path(
        tmp_path_factory, monkeypatch):
    from moxi import harnesses, proc
    from moxi_ui.testing.shell import shell_env, write_stand_ins

    home = tmp_path_factory.mktemp("stand-in-shell")
    programs = tuple(dict.fromkeys(
        program for facts in harnesses.built_in().values() for program in facts.programs))
    with short_dir("outer-harnesses-") as outer:
        called = outer / "called"
        for program in programs:
            console_script(outer, program,
                           f"open({str(called)!r}, 'a').write({program!r} + '\\n')\n")
        monkeypatch.setenv("PATH", os.pathsep.join((str(outer), os.environ["PATH"])))
        write_stand_ins(home)
        env = shell_env(home)
        found = [shutil.which(program, path=env["PATH"]) for program in programs]
        assert all(path is not None and Path(path).parent == home / "bin" for path in found)
        if os.name == "nt":
            for program in programs:
                done = subprocess.run([env["COMSPEC"], "/d", "/c", program], env=env,
                                      capture_output=True, text=True, timeout=30)
                assert done.returncode == 1
        else:
            for program in programs:
                assert proc.run([program], env=env, timeout_s=30).returncode == 1
        assert not called.exists()


def test_a_shell_keeps_a_tests_fake_harness_ahead_of_its_stand_in(
        tmp_path_factory, monkeypatch):
    from moxi_ui.testing.shell import shell_env, write_stand_ins

    home = tmp_path_factory.mktemp("fake-first-shell")
    fake_dir = tmp_path_factory.mktemp("fake-harness")
    fake = console_script(fake_dir, "claude", "print('the test fake')\n")
    monkeypatch.setenv("PATH", os.pathsep.join((str(fake_dir), os.environ["PATH"])))
    write_stand_ins(home)
    env = shell_env(home)
    assert os.path.samefile(shutil.which("claude", path=env["PATH"]), fake)


def test_a_shell_finds_a_gh_signed_in_nowhere_and_no_token(tmp_path_factory, monkeypatch):
    from moxi_ui.testing.shell import shell_env, write_stand_ins

    home = tmp_path_factory.mktemp("gh-shell")
    with short_dir("outer-gh-") as outer:
        called = outer / "called"
        console_script(outer, "gh", f"open({str(called)!r}, 'a').write('gh\\n')\n")
        monkeypatch.setenv("PATH", os.pathsep.join((str(outer), os.environ["PATH"])))
        monkeypatch.setenv("GH_TOKEN", "made-up")
        write_stand_ins(home)
        env = shell_env(home, extra={"GITHUB_TOKEN": "made-up", "GH_ENTERPRISE_TOKEN": "x"})
        assert not {"GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN"} & set(env)
        found = shutil.which("gh", path=env["PATH"])
        assert found is not None and Path(found).parent == home / "bin"
        done = subprocess.run([found, "api", "user"], env=env, capture_output=True,
                              text=True, timeout=30, check=False)
        assert done.returncode == 4
        assert "gh auth login" in done.stderr
        assert not called.exists()


def test_a_shell_keeps_a_tests_own_gh_ahead_of_its_stand_in(tmp_path_factory, monkeypatch):
    from moxi_ui.testing.shell import shell_env, write_stand_ins

    home = tmp_path_factory.mktemp("own-gh-shell")
    fake_dir = tmp_path_factory.mktemp("own-gh")
    fake = console_script(fake_dir, "gh", "print('the test fake')\n")
    write_stand_ins(home)
    env = shell_env(home, extra={"PATH": os.pathsep.join((str(fake_dir), os.environ["PATH"]))})
    assert os.path.samefile(shutil.which("gh", path=env["PATH"]), fake)


def test_a_shell_without_a_harness_program_finds_no_fake_or_outer_program(
        tmp_path_factory, monkeypatch):
    from moxi import harnesses, proc
    from moxi_ui.testing.shell import shell_env, write_stand_ins

    home = tmp_path_factory.mktemp("without-harness-shell")
    programs = tuple(dict.fromkeys(
        program for facts in harnesses.built_in().values() for program in facts.programs))
    assert "claude" in programs
    with short_dir("outer-harnesses-") as outer:
        called = outer / "called"
        for program in programs:
            console_script(outer, program,
                           f"open({str(called)!r}, 'a').write({program!r} + '\\n')\n")
        monkeypatch.setenv("PATH", os.pathsep.join((str(outer), os.environ["PATH"])))
        write_stand_ins(home)
        assert shutil.which("claude", path=str(home / "bin")) is not None
        write_stand_ins(home, without=("claude",))
        env = shell_env(home, without=("claude",))
        assert str(outer) not in env["PATH"].split(os.pathsep)
        assert shutil.which("claude", path=env["PATH"]) is None
        for program in programs:
            if program == "claude":
                continue
            found = shutil.which(program, path=env["PATH"])
            assert found is not None and Path(found).parent == home / "bin"
            if os.name == "nt":
                done = subprocess.run([env["COMSPEC"], "/d", "/c", program], env=env,
                                      capture_output=True, text=True, timeout=30)
                assert done.returncode == 1
            else:
                assert proc.run([program], env=env, timeout_s=30).returncode == 1
        assert not called.exists()


def test_a_shell_without_refuses_a_name_no_built_in_harness_uses(tmp_path):
    from moxi_ui.testing.shell import TestShell

    with pytest.raises(ValueError, match="built-in harness programs"):
        TestShell(tmp_path, without=("not-a-harness-program",))


def test_a_shell_given_a_home_keeps_its_files_there(ui_shells, fixture_site):
    with short_dir("th-") as home:
        shell = ui_shells(site=[fixture_site], home=home)
        try:
            assert shell.home == home
            assert shell.runtime_dir("fixture").is_relative_to(home)
            assert shell.session().get("/m/fixture/api/summary")[0] == 200
        finally:
            shell.stop()


def test_a_left_out_module_is_not_in_the_snapshot(ui_shells, fixture_site):
    shell = ui_shells(site=[fixture_site], leave_out=["cache"])
    status, view = shell.session().get("/m/ui/api/modules")
    names = {m["name"] for m in view["modules"]}
    assert status == 200 and "fixture" in names and "cache" not in names
    assert shell.session().get("/m/cache/")[0] == 404


def test_a_kept_run_given_before_the_start_is_what_the_shell_answers(ui_shells, fixture_site):
    row = {"module": "fixture", "name": "today", "state": "warn", "detail": "late"}
    shell = ui_shells(site=[fixture_site], kept={"rows": [row], "at": "2026-01-02T03:04:05Z"})
    status, kept = shell.session().get("/m/ui/api/checks")
    assert status == 200 and kept["at"] == "2026-01-02T03:04:05Z" and kept["error"] is None
    assert kept["rows"] == [{**row, "fix": None, "problem": None, "fix_words": None, "fix_command": None,
                             "needs": None}] and not kept["running"]
    status, now = ui_shells(site=[fixture_site], kept={"rows": [], "error": "no doctor"}).session().get(
        "/m/ui/api/checks")
    assert status == 200 and now["error"] == "no doctor" and now["at"] is not None


@pytest.mark.browser
@IN_PAGE
def test_the_fixture_components_keep_the_contract_and_fit_a_phone(ui_page, ui_component_check,
                                                                 ui_width_check):
    block = ui_component_check(ui_page, "fixture", "block")
    assert block.element == "moxi-fixture-block" and block.tokens == ["accent"]
    # The landed page placed no component, so the check fetches the tag's script itself.
    tag = ui_component_check(ui_page, "fixture", "tag", {"label": "x"}, keep=True)
    assert any(url.endswith("/m/fixture/tag.js") for url in tag.requests)
    assert tag.locator.evaluate("e => e.shadowRoot.textContent") == "x"
    with pytest.raises(AssertionError, match="did not place"):
        ui_component_check(ui_page, "fixture", "later")
    with pytest.raises(AssertionError, match="--moxi-warn reaches no colour"):
        ui_component_check(ui_page, "fixture", "block", tokens=("warn",), token_ms=1000)
    ui_width_check(ui_page)
    ui_width_check(ui_page, module="fixture")
    ui_width_check(ui_page, module="ui", route="settings")


def _pushed(page, held, without=()):
    """Wait until the last push stream `page` asked for holds `held` and none of
    `without`: the stream reopens a moment after a panel's components subscribe."""
    def last():
        urls = [r.url for r in page.requests() if "/m/ui/api/push?" in r.url]
        return urls[-1] if urls else ""
    wait_for(lambda: all(t in last() for t in held) and not any(t in last() for t in without),
             WAIT_S, interval=0.05, what=lambda: f"a push stream for {held}, not {without}: {last()}")


def _settings_backdrop(page):
    """Open the Settings page as the backdrop a component is placed beside, and wait until it
    has read every listed module: a read still out at the placement would count against the
    component."""
    page.evaluate("async () => (await import('/m/ui/client.js')).navigate('ui', 'settings')")
    view = page.locator("#moxi-panel > moxi-ui-page moxi-ui-settings")
    expect(view.locator("[data-part=list]:not([data-reading])")).to_be_attached(timeout=30_000)


@pytest.mark.browser
@IN_PAGE
def test_the_contract_check_counts_against_a_component_only_the_push_topics_it_adds(
        ui_page, ui_component_check):
    # The push channel is one stream for the page, reopened with every topic the page
    # holds whenever a component subscribes. `elsewhere` stands for another module with a
    # component on the page: its topics are no topic of the fixture's. The settings panel
    # holds no fixture topic, so placing the fixture's block reopens the stream.
    _settings_backdrop(ui_page)
    ui_page.evaluate("""async () => {
      const {subscribe} = await import("/m/ui/client.js");
      subscribe("elsewhere", "held", () => {});
    }""")
    _pushed(ui_page, ["elsewhere.held"], without=["fixture.count"])
    check = ui_component_check(ui_page, "fixture", "block")
    assert any("elsewhere.held" in url and "fixture.count" in url for url in check.requests)
    # A foreign topic that comes with the placement is still the component's, and refused.
    _pushed(ui_page, ["elsewhere.held"], without=["fixture.count"])
    ui_page.evaluate("""async () => {
      const {subscribe} = await import("/m/ui/client.js");
      new MutationObserver((changes, observer) => {
        if (changes.some((c) => [...c.addedNodes].some((n) => n.dataset?.moxiCheck))) {
          observer.disconnect();
          subscribe("elsewhere", "fresh", () => {});
        }
      }).observe(document.getElementById("moxi-panel"), {childList: true});
    }""")
    with pytest.raises(AssertionError, match=r"outside /m/fixture/: .*elsewhere\.fresh") as err:
        ui_component_check(ui_page, "fixture", "block")
    assert "could be read" not in str(err.value)


@pytest.mark.browser
@IN_PAGE
def test_the_contract_check_says_when_it_could_not_read_the_held_topics(
        ui_page, ui_component_check, monkeypatch):
    # Without a page's recent requests (Playwright before 1.56), a topic the page held
    # before the placement counts against the component, and the failure says why.
    _settings_backdrop(ui_page)
    ui_page.evaluate("""async () => {
      const {subscribe} = await import("/m/ui/client.js");
      subscribe("elsewhere", "held", () => {});
    }""")
    _pushed(ui_page, ["elsewhere.held"], without=["fixture.count"])
    monkeypatch.delattr(type(ui_page), "requests")
    with pytest.raises(AssertionError, match=r"elsewhere\.held.*no earlier push request of "
                                             r"the page could be read"):
        ui_component_check(ui_page, "fixture", "block")


@pytest.mark.browser
@IN_PAGE
def test_the_width_check_names_what_reaches_past_the_edge(ui_page, ui_width_check):
    ui_page.evaluate("""() => {
      const wide = document.createElement("div");
      wide.id = "too-wide";
      wide.style.width = "500px";
      document.getElementById("moxi-panel").append(wide);
    }""")
    with pytest.raises(AssertionError, match="div#too-wide"):
        ui_width_check(ui_page)


#: Builders the width cases below put together in the shell's panel: a 900 px table, a div
#: with a style, and a host whose open shadow root holds what it is given.
WIDTH_KIT = """
const panel = document.getElementById("moxi-panel");
const table = () => {
  const made = document.createElement("table");
  made.id = "wide-table";
  made.style.width = "900px";
  const row = made.insertRow();
  row.insertCell().textContent = "a";
  row.insertCell().textContent = "b";
  return made;
};
const box = (id, style, ...children) => {
  const made = document.createElement("div");
  made.id = id;
  made.style.cssText = style;
  made.append(...children);
  return made;
};
const shadow = (...children) => {
  const host = document.createElement("div");
  host.attachShadow({mode: "open"}).append(...children);
  return host;
};
"""

#: Wide content a scroll container that ends inside the edge holds, so scrolling it
#: reaches the rest: the width check passes.
HELD = {
    "wrapper": 'panel.append(box("wrapper", "overflow-x: auto", table()));',
    "across-a-shadow-root": 'panel.append(box("wrapper", "overflow-x: auto", shadow(table())));',
    "slotted": """
      const host = shadow(box("wrapper", "overflow-x: auto", document.createElement("slot")));
      host.append(table());
      panel.append(host);""",
    "absolute-in-a-positioned-wrapper": """
      panel.append(box("wrapper", "overflow-x: auto; position: relative",
                       box("abs", "position: absolute; left: 0; width: 900px; height: 1px")));""",
    "hidden-box-it-fits-in": """
      panel.append(box("wrapper", "overflow-x: auto",
                       box("fits", "overflow: hidden; width: 900px", table())));""",
}

#: Wide content nothing scrolling holds, and what the check names for it.
NOT_HELD = {
    "hidden": ('panel.append(box("wrapper", "overflow: hidden", table()));',
               "table#wide-table"),
    "clip": ('panel.append(box("wrapper", "overflow-x: clip", table()));', "table#wide-table"),
    "hidden-inside-a-wrapper": (
        'panel.append(box("wrapper", "overflow-x: auto", box("cut", "overflow: hidden", table())));',
        "table#wide-table"),
    "wrapper-past-the-edge": (
        'panel.append(box("wrapper", "overflow-x: auto; width: 500px", table()));',
        "div#wrapper"),
    "absolute-past-its-wrapper": (
        """panel.append(box("wrapper", "overflow-x: auto",
                            box("abs", "position: absolute; left: 0; width: 900px; height: 1px")));""",
        "div#abs"),
    "fixed": (
        """panel.append(box("wrapper", "overflow-x: auto; position: relative",
                            box("fixed", "position: fixed; left: 0; width: 900px; height: 1px")));""",
        "div#fixed"),
}


@pytest.mark.browser
@IN_PAGE
@pytest.mark.parametrize("case", list(HELD))
def test_the_width_check_passes_what_a_scroll_container_inside_the_edge_holds(
        ui_page, ui_width_check, case):
    ui_page.set_viewport_size({"width": 360, "height": 800})
    ui_page.evaluate(f"() => {{ {WIDTH_KIT} {HELD[case]} }}")
    wrapper = ui_page.locator("#wrapper")
    # The wrapper does scroll: the table is wider than it.
    assert wrapper.evaluate("(node) => node.scrollWidth > node.clientWidth")
    ui_width_check(ui_page)


@pytest.mark.browser
@IN_PAGE
@pytest.mark.parametrize("case", list(NOT_HELD))
def test_the_width_check_names_what_no_scroll_container_inside_the_edge_holds(
        ui_page, ui_width_check, case):
    script, named = NOT_HELD[case]
    ui_page.evaluate(f"() => {{ {WIDTH_KIT} {script} }}")
    with pytest.raises(AssertionError, match=named):
        ui_width_check(ui_page)


#: Builders the clipped-text cases below put together in the shell's panel, beside the
#: width cases': a line of text that runs to 600 px, and a layer with a background.
CLIP_KIT = WIDTH_KIT + """
const line = (id) => {
  const made = document.createElement("span");
  made.id = id;
  made.style.cssText = "display: inline-block; white-space: nowrap; font: 20px monospace";
  made.textContent = "x".repeat(50);
  return made;
};
const scrollLine = (scrollWidth, style) => {
  const text = line("text");
  text.style.cssText += "; " + style;
  panel.append(box("scroll", "overflow-x: auto; width: " + scrollWidth, text));
};
const layer = (id, style) => box(id, "position: absolute; top: 0; left: 0; width: 400px; height: 400px; "
  + "background: rgb(200, 0, 0); " + style);
"""

#: Text and controls the clipped-text check passes: whole, or cut on purpose.
NOT_CLIPPED = {
    "whole": 'panel.append(box("wrapper", "", line("text")));',
    "short-ellipsis": """panel.append(box("wrapper", "width: 540px; overflow: hidden; white-space: nowrap; "
                                           + "text-overflow: ellipsis; font: 20px monospace",
                                           "x".repeat(50)));""",
    "short-ellipsis-inside-a-scroll-box":
        'scrollLine("540px", "width: 540px; overflow: hidden; text-overflow: ellipsis");',
    "below-a-scroll-boxs-fold": """
      const lines = box("wrapper", "height: 40px; overflow-y: auto");
      for (let i = 0; i < 10; i += 1) lines.append(box("row" + i, "", "a row of the list " + i));
      panel.append(lines);""",
    "below-the-fold-inside-a-clipping-box": """
      const row = box("last", "margin-top: 80px", "Last row");
      const scroll = box("scroll", "height: 40px; overflow-y: auto; display: flow-root", row);
      panel.append(box("outer", "height: 40px; overflow: hidden", scroll));""",
    "at-a-fractional-scroll-edge": """
      const button = document.createElement("button");
      button.setAttribute("aria-label", "Last row");
      button.style.cssText = "display: block; height: 21px; margin-top: 19.75px";
      const scroll = box("scroll", "position: relative; top: .5px; height: 40px; overflow-y: auto",
                         button, box("spacer", "height: 80px"));
      panel.append(box("outer", "height: 40px; overflow: hidden", scroll));""",
    "above-the-fold-in-a-reversed-scroll-box": """
      const row = box("first", "flex: none", "First row");
      const scroll = box("scroll", "height: 40px; overflow-y: auto; display: flex; "
                                  + "flex-direction: column-reverse",
                         box("spacer", "height: 80px; flex: none"), row);
      panel.append(box("outer", "height: 40px; overflow: hidden", scroll));""",
    "visually-hidden": """panel.append(box("wrapper", "position: absolute; width: 1px; height: 1px; "
                                            + "overflow: hidden", "Only for a screen reader"));""",
    "under-a-fixed-overlay": """panel.append(box("wrapper", "", line("text")));
      document.body.append(layer("over", "position: fixed"));""",
    "under-a-menu": """panel.style.position = "relative";
      panel.append(box("wrapper", "", line("text")));
      const menu = layer("over", "");
      menu.setAttribute("role", "menu");
      panel.append(menu);""",
    "under-a-layer-with-no-background": """panel.style.position = "relative";
      panel.append(box("wrapper", "", line("text")));
      panel.append(box("over", "position: absolute; top: 0; left: 0; width: 400px; height: 400px"));""",
}

#: Text and controls the layout cuts off, and what the check says of them.
CLIPPED = {
    "hidden": ('panel.append(box("wrapper", "width: 200px; overflow: hidden", line("text")));',
               r'span#text "x+" is cut off by the overflow of div#wrapper'),
    "past-a-scroll-boxs-edge": (
        'panel.append(box("wrapper", "width: 200px; overflow-x: auto", line("text")));',
        r"span#text .* past the shown edge of the scroll box div#wrapper"),
    "long-ellipsis-inside-a-scroll-box": (
        'scrollLine("540px", "width: 200px; overflow: hidden; text-overflow: ellipsis");',
        r"span#text hides \d+% of .* under an ellipsis of span#text"),
    "text-without-ellipsis-past-a-scroll-box": (
        'scrollLine("540px", "width: 540px");',
        r"span#text .* past the shown edge of the scroll box div#scroll"),
    "ellipsized-box-past-a-scroll-box": (
        'scrollLine("520px", "width: 540px; overflow: hidden; text-overflow: ellipsis");',
        r"span#text .* past the shown edge of the scroll box div#scroll \(20 px across, 0 px down\)"),
    "sideways-cut-below-the-fold": (
        """const text = line("text");
        text.style.marginTop = "80px";
        const scroll = box("scroll", "width: 200px; height: 40px; overflow: auto", text);
        panel.append(box("outer", "height: 40px; overflow: hidden", scroll));""",
        r"span#text .* past the shown edge of the scroll box div#scroll"),
    "below-a-clipping-box-without-scrolling": (
        """const row = box("last", "margin-top: 80px", "Last row");
        panel.append(box("outer", "height: 40px; overflow: hidden",
                         box("inner", "height: 40px; display: flow-root", row)));""",
        r"div#last .* cut off by the overflow of div#outer"),
    "below-the-fold-in-a-scroll-box-that-is-cut": (
        """const row = box("last", "margin-top: 80px", "Last row");
        const scroll = box("scroll", "height: 60px; overflow-y: auto; display: flow-root", row);
        panel.append(box("outer", "height: 40px; overflow: hidden", scroll));""",
        r"div#last .* cut off by the overflow of div#outer \(0 px across, 20 px down\)"),
    "above-the-start-of-a-scroll-box": (
        """const row = box("last", "position: relative; top: -25px", "Outside the scroll range");
        panel.append(box("scroll", "height: 40px; overflow-y: auto", row,
                         box("spacer", "height: 80px")));""",
        r"div#last .* past the shown edge of the scroll box div#scroll"),
    "above-the-start-at-a-fractional-scroll-edge": (
        """const button = document.createElement("button");
        button.setAttribute("aria-label", "First row");
        button.style.cssText = "display: block; position: relative; top: -.75px";
        const scroll = box("scroll", "position: relative; top: -.5px; height: 40px; overflow-y: auto",
                           button, box("spacer", "height: 80px"));
        panel.append(box("outer", "height: 40px; overflow: hidden", scroll));""",
        r'button "First row" is cut off by the overflow of div#outer'),
    "inside-a-shadow-root": (
        'panel.append(shadow(box("wrapper", "width: 200px; overflow: clip", line("text"))));',
        r"div > span#text .* cut off by the overflow of div > div#wrapper"),
    "long-ellipsis": (
        """panel.append(box("wrapper", "width: 200px; overflow: hidden; white-space: nowrap; "
                                     + "text-overflow: ellipsis; font: 20px monospace", "x".repeat(50)));""",
        r"div#wrapper hides \d+% of .* under an ellipsis of div#wrapper"),
    "a-control-cut-in-half": (
        """const button = document.createElement("button");
        button.id = "act";
        button.style.cssText = "height: 40px; margin-top: 20px";
        button.textContent = "Go";
        panel.append(box("wrapper", "height: 40px; overflow: hidden", button));""",
        r"button#act .* cut off by the overflow of div#wrapper"),
    "under-a-layer-of-the-layout": (
        """panel.style.position = "relative";
        panel.append(box("wrapper", "", line("text")));
        panel.append(layer("over", ""));""",
        r"span#text .* is covered by div#over, placed absolute and no overlay"),
}


@pytest.mark.browser
@IN_PAGE
@pytest.mark.parametrize("case", list(NOT_CLIPPED))
def test_the_clip_check_passes_whole_text_and_what_is_cut_on_purpose(ui_page, ui_clip_check, case):
    ui_page.evaluate(f"() => {{ {CLIP_KIT} {NOT_CLIPPED[case]} }}")
    ui_clip_check(ui_page, widths=(1280,), toggle_band=False)


@pytest.mark.browser
@IN_PAGE
@pytest.mark.parametrize("case", list(CLIPPED))
def test_the_clip_check_names_what_the_layout_cuts_off(ui_page, ui_clip_check, case):
    script, named = CLIPPED[case]
    ui_page.evaluate(f"() => {{ {CLIP_KIT} {script} }}")
    with pytest.raises(AssertionError, match=named):
        ui_clip_check(ui_page, widths=(1280,), toggle_band=False)


@pytest.mark.browser
@IN_PAGE
def test_the_clip_check_reads_each_width_with_the_band_hidden_and_shown(ui_page, ui_clip_check):
    read = ui_clip_check(ui_page)
    states = ["band hidden", "band shown", "band hidden again", "band shown again"]
    assert [(one["width"], one["band"]) for one in read] == [
        (width, state) for width in (1280, 1440, 1920, 390) for state in states]
    expect(ui_page.locator("#moxi-pages")).to_be_hidden()


@pytest.mark.browser
@IN_PAGE
def test_the_stored_sign_in_matches_the_state_a_browser_stores_for_its_own_session(
        ui_browser, ui_contexts, ui_shells, fixture_site):
    shell = ui_shells(site=[fixture_site])
    # Each expiry is held to the clock around its own sign-in: how long a browser takes to
    # open between the two says nothing about either. A browser may keep whole seconds.
    built_from = time.time()
    built = kit._stored_sign_in(shell)
    built_by = time.time()
    context = ui_contexts(shell, sign_in=False, service_workers="block")
    context.route(kit._another_modules, lambda route: route.abort())
    page = context.new_page()
    stored_from = time.time()
    shell.sign_in(page)
    stored_by = time.time()
    stored = context.storage_state()
    page.goto(LANDING_PATH)

    [built_cookie], [stored_cookie] = built["cookies"], stored["cookies"]
    [built_origin], [stored_origin] = built["origins"], stored["origins"]
    [built_key], [stored_key] = built_origin["localStorage"], stored_origin["localStorage"]
    assert built_cookie["value"] != stored_cookie["value"]
    assert built_key["value"] != stored_key["value"]
    assert built_from - 1 <= built_cookie["expires"] - MAX_AGE <= built_by + 1
    assert stored_from - 1 <= stored_cookie["expires"] - MAX_AGE <= stored_by + 1
    assert built_cookie["sameSite"] == "Strict"
    if sys.platform == "win32" and ui_browser.browser_type.name == "webkit":
        # Playwright's WebKit on Windows reports the shell's Strict cookie as "None".
        built_cookie["sameSite"] = "None"
    built_cookie = {**built_cookie, "value": "session", "expires": 0}
    stored_cookie = {**stored_cookie, "value": "session", "expires": 0}
    built_key = {**built_key, "value": "key"}
    stored_key = {**stored_key, "value": "key"}
    assert built_cookie == stored_cookie
    assert {**built_origin, "localStorage": [built_key]} == {
        **stored_origin, "localStorage": [stored_key]}


@pytest.mark.browser
@IN_PAGE
def test_the_stored_sign_in_starts_no_page_server(ui_browser, ui_shells, fixture_site):
    shell = ui_shells(site=[fixture_site])
    kit._stored_sign_in(shell)
    assert {row["module"]: row["starts"] for row in shell.servers() if row["starts"]} == {}


@pytest.mark.browser
@IN_PAGE
def test_each_context_is_fresh_from_one_stored_sign_in_and_a_refused_one_signs_in_again(
        ui_shells, fixture_site, ui_contexts):
    shell = ui_shells(site=[fixture_site])
    first, second = ui_contexts(shell), ui_contexts(shell)
    assert first is not second
    cookie = {c["name"]: c["value"] for c in first.cookies()}
    assert {c["name"]: c["value"] for c in second.cookies()} == cookie
    # A context of its own: what one test leaves in its storage, the next doesn't see.
    first.pages[0].evaluate("localStorage.setItem('left', '1')")
    assert ui_contexts(shell).pages[0].evaluate("localStorage.getItem('left')") is None
    status, _ = shell.call("POST", "/m/ui/api/signout", {})
    assert status == 200
    third = ui_contexts(shell)
    assert {c["name"]: c["value"] for c in third.cookies()} != cookie
    expect(third.pages[0].locator("#moxi-panel > moxi-ui-page")).to_be_attached()
    status = third.pages[0].evaluate("async () => (await fetch('/m/ui/api/modules', "
                                     "{headers: {'X-Moxi-Key': localStorage.getItem("
                                     "'moxi-ui-key')}})).status")
    assert status == 200


@pytest.mark.browser
@IN_PAGE
def test_a_signed_in_context_lands_where_no_server_starts_and_home_then_starts_the_fixtures(
        ui_shells, fixture_site, ui_contexts):
    # A fresh shell, so its one sign-in runs here too: the fixture has two Home rows, so
    # landing on Home or signing in through it would start the fixture's server.
    shell = ui_shells(site=[fixture_site])
    page = ui_contexts(shell).pages[0]
    assert page.url == shell.url + LANDING_PATH
    expect(page.locator("#moxi-panel > moxi-ui-page")).to_be_attached()
    assert {row["module"]: row["starts"] for row in shell.servers() if row["starts"]} == {}
    page.goto("/m/ui/")
    assert shell.wait_server("fixture", "running")["starts"] == 1


def test_the_testing_extra_needs_a_platformdirs_that_reads_the_windows_overrides():
    """A gateway-mode test shell on Windows relies on `WIN_PD_OVERRIDE_*`, which only a
    recent platformdirs reads; with an older one its files would land in the real profile."""
    from importlib.metadata import requires

    wanted = [line for line in requires("moxi-ui") or [] if line.startswith("platformdirs")]
    assert wanted == ["platformdirs>=4.11.3; (sys_platform == 'win32') and extra == 'testing'"]


#: A browser's install directory, as Playwright names it: `chromium-1248`,
#: `chromium_headless_shell-1248`, `firefox-1555`, `webkit-2370`.
_INSTALL_DIR = re.compile(r"[a-z_]+-[0-9]+")


def _browsers_dir(executable: str | os.PathLike) -> Path:
    """The directory Playwright installs its browsers in, found from one browser's
    executable: the parent of the nearest ancestor named `<name>-<digits>`. On Linux that
    is three levels up; on macOS the executable sits deeper, inside an `.app` bundle."""
    for parent in Path(executable).parents:
        if _INSTALL_DIR.fullmatch(parent.name):
            return parent.parent
    raise AssertionError(f"no `<name>-<digits>` directory above {executable}")


@pytest.mark.parametrize("executable", [
    "/home/u/.cache/ms-playwright/chromium_headless_shell-1248/chrome-linux/headless_shell",
    "/home/u/.cache/ms-playwright/firefox-1555/firefox/firefox",
    "/Users/u/Library/Caches/ms-playwright/chromium_headless_shell-1248/chrome-mac-arm64/"
    "Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
    "/Users/u/Library/Caches/ms-playwright/webkit-2370/pw_run.sh",
])
def test_the_browsers_dir_is_found_from_a_linux_or_a_macos_executable(executable):
    assert _browsers_dir(executable) == Path(executable.split("/ms-playwright/")[0],
                                             "ms-playwright")


def test_a_path_with_no_install_dir_above_it_is_refused():
    with pytest.raises(AssertionError, match="no `<name>-<digits>` directory"):
        _browsers_dir("/usr/bin/chromium")


@pytest.mark.browser
def test_a_failed_browser_test_keeps_its_trace_where_ui_traces_says(tmp_path, ui_browser):
    # The trace directory is outside the inner run's fence, as a repository directory is
    # in CI: the plugin makes it before any test is fenced, and the teardown that keeps
    # the trace makes nothing.
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "conftest.py").write_text('pytest_plugins = ["moxi_dev.testing"]\n')
    (run_dir / "test_fails.py").write_text(textwrap.dedent("""
        from types import SimpleNamespace

        def test_a_page_that_fails(ui_contexts):
            context = ui_contexts(SimpleNamespace(url="http://127.0.0.1:9/"), sign_in=False)
            context.new_page().set_content("<p>here</p>")
            assert False, "fails on purpose"
    """))
    traces_dir = tmp_path / "traces"
    browsers_dir = _browsers_dir(ui_browser.browser_type.executable_path)
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                           "--ui-browser", ui_browser.browser_type.name,
                           "--ui-traces", str(traces_dir), str(run_dir)],
                          cwd=run_dir, capture_output=True, text=True, timeout=120,
                          env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(browsers_dir)})
    assert done.returncode == 1, done.stdout + done.stderr
    summary = done.stdout.strip().splitlines()[-1]
    assert "1 failed" in summary and "error" not in summary, done.stdout
    assert [p.suffix for p in traces_dir.iterdir()] == [".zip"]


@pytest.mark.browser
def test_a_tests_shells_end_after_its_contexts_and_the_shared_shell_still_answers(
        tmp_path, fixture_site, request):
    engine = request.config.getoption("--ui-browser")
    traces_dir = tmp_path / "traces"
    (tmp_path / "conftest.py").write_text('pytest_plugins = ["moxi_dev.testing"]\n')
    (tmp_path / "sitecustomize.py").write_text(
        'import sys\nprint("test shell stderr", file=sys.stderr)\n')
    (tmp_path / "test_shell_lifetimes.py").write_text(textwrap.dedent(f"""
        import psutil
        import pytest

        site = [{str(tmp_path)!r}, {str(fixture_site)!r}]
        processes, pages, closed = [], [], []

        @pytest.fixture(scope="module")
        def shared(ui_shells):
            return ui_shells(site=site)

        @pytest.fixture
        def for_test(ui_shells, tmp_path_factory):
            home = tmp_path_factory.mktemp("given")
            shell = ui_shells(site=site, home=home)
            assert shell.home == home
            shell.stop()
            assert shell.stop() is None
            return shell.start()

        def test_opens_shells_and_fails(shared, for_test, ui_shells, ui_contexts):
            for shell in (for_test, ui_shells(site=site)):
                context = ui_contexts(shell)
                context.on("close", lambda _, shell=shell: closed.append(shell.running))
                pages.extend(context.pages)
                assert shell.session().get("/m/fixture/api/summary")[0] == 200
                server = shell.wait_server("fixture", "running")
                processes.extend([psutil.Process(shell.info.pid), psutil.Process(server["pid"])])
            pytest.fail("keep both traces")

        def test_only_the_shared_shell_is_left(shared, ui_browser):
            assert len(processes) == 4
            _, left = psutil.wait_procs(processes, timeout=5)
            assert len(left) == 0, f"live test shells or page servers: {{left}}"
            assert closed == [True, True]
            assert ui_browser.contexts == []
            assert len(pages) == 2 and all(page.is_closed() for page in pages)
            assert shared.session().get("/m/fixture/api/summary")[0] == 200
    """))
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider",
                           "--ui-browser", engine, "--ui-traces", str(traces_dir)],
                          cwd=tmp_path, capture_output=True, text=True,
                          timeout=_INNER_LAUNCH_RUN_S)
    if done.returncode == 0 and (reason := _inner_skip_reason(done.stdout)) is not None:
        pytest.skip(reason)
    out = done.stdout + done.stderr
    assert done.returncode == 1 and re.search(r"\b1 failed, 1 passed\b", out), out
    assert "Failed: keep both traces" in out
    assert "Captured stderr from shell 1 teardown" in out and "test shell stderr" in out
    assert [path.suffix for path in traces_dir.iterdir()] == [".zip", ".zip"]


#: The inner run's bound on the fixtures' own calls, in seconds: `CALL_S`, shortened.
_INNER_CALL_S = 5
#: Seconds the inner run may take in all; past it the run is taken to hang.
_INNER_RUN_S = 90
#: Seconds an inner run that launches its engine first may take: past Playwright's own
#: 180 s launch timeout, so an engine whose launch times out skips rather than ending the
#: subprocess early.
_INNER_LAUNCH_RUN_S = 210


@pytest.mark.browser
def test_a_teardown_whose_browser_stops_answering_ends_at_the_bound(tmp_path, ui_browser):
    # The inner test stops every process of its browser and fails, so its teardown keeps
    # the trace and closes the context: calls to a browser that never answers, which
    # Playwright gives no timeout. The plugin ends the browser's processes at the bound.
    import psutil

    # The inner run writes the list into its own basetemp, the folder its fence lets it
    # write.
    inner = tmp_path / "inner"
    stopped = inner / "stopped"
    (tmp_path / "test_stops_answering.py").write_text(textwrap.dedent(f"""
        from types import SimpleNamespace

        import psutil

        import moxi_ui.testing

        moxi_ui.testing.CALL_S = {_INNER_CALL_S}

        def test_a_page_whose_browser_stops_answering(ui_contexts, tmp_path_factory):
            context = ui_contexts(SimpleNamespace(url="http://127.0.0.1:9/"), sign_in=False)
            context.new_page().set_content("<p>here</p>")
            # This process's one child is Playwright's driver; every process under it is
            # the browser's.
            browser = [found for driver in psutil.Process().children()
                       for found in driver.children(recursive=True)]
            with open(tmp_path_factory.getbasetemp() / "stopped", "w") as fh:
                fh.write("\\n".join(f"{{p.pid}} {{p.create_time()}}" for p in browser))
            for found in browser:
                found.suspend()
            assert False, "fails on purpose"
    """))
    browsers_dir = _browsers_dir(ui_browser.browser_type.executable_path)
    try:
        done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                               "--basetemp", str(inner),
                               "--ui-browser", ui_browser.browser_type.name, str(tmp_path)],
                              cwd=tmp_path, capture_output=True, text=True,
                              timeout=_INNER_RUN_S,
                              env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(browsers_dir)})
        left = [found for found in _stopped(stopped) if found.is_running()
                and found.status() != psutil.STATUS_ZOMBIE]
    finally:
        for found in _stopped(stopped):
            try:
                found.kill()
            except psutil.Error:
                pass
    out = done.stdout + done.stderr
    assert stopped.read_text().split(), f"the inner test stopped no browser process:\n{out}"
    assert done.returncode == 1, out
    assert re.search(f"the browser stopped answering: (stopping a failed test's trace|closing a "
                     f"context) took more than {_INNER_CALL_S} s, so its processes were ended",
                     out), out
    took = re.search(r"1 failed, 1 error in ([\d.]+)s", done.stdout)
    assert took is not None and float(took.group(1)) >= _INNER_CALL_S, out
    assert left == [], f"the plugin left stopped processes running: {left}"


#: The inner runs' code that ends the browser's processes, and optionally Playwright's
#: driver too, as a crash would, and lists them in `ended` under the run's basetemp.
_END_THE_BROWSER = """
    import psutil

    def end_the_browser(tmp_path_factory, *, end_driver=False):
        # This process's one child is Playwright's driver; every process under it is the
        # browser's.
        drivers = psutil.Process().children()
        browser = [found for driver in drivers
                   for found in driver.children(recursive=True)]
        ended = [*browser, *drivers] if end_driver else browser
        with open(tmp_path_factory.getbasetemp() / "ended", "w") as fh:
            fh.write("\\n".join(f"{p.pid} {p.create_time()}" for p in ended))
        for found in ended:
            try:
                found.kill()
            except psutil.NoSuchProcess:
                # Ending the browser's main process can end a helper first.
                pass
        return ended
"""


def _inner_skip_reason(stdout: str) -> str | None:
    """The skip reason of an inner pytest run with -rs that skipped every test, or None
    when any test ran or the summary names another outcome."""
    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    if not lines:
        return None
    summary = lines[-1]
    if not re.fullmatch(r"[1-9]\d* skipped(?:, \d+ warnings?)? in [\d.]+s(?:\s*\([^)]*\))?",
                        summary):
        return None
    match = re.search(r"^SKIPPED \[\d+\] .+?:\d+: (.+)$", stdout, re.MULTILINE)
    return match.group(1).strip() if match is not None else summary


def _run_inner_for(tmp_path: Path, engine: str, browsers_dir: Path, tests: str, *,
                   timeout_s: float = _INNER_RUN_S) -> str:
    """Run `tests`, after `_END_THE_BROWSER`, in an inner pytest on `engine`, and give
    its output, asserting the run exited 0; skip with the inner run's reason when every
    inner test skipped, and kill any browser process it listed and left running."""
    import psutil

    inner = tmp_path / "inner"
    ended = inner / "ended"
    (tmp_path / "test_gone.py").write_text(textwrap.dedent(_END_THE_BROWSER)
                                           + textwrap.dedent(tests))
    try:
        done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rs", "-p",
                               "no:cacheprovider", "--basetemp", str(inner),
                               "--ui-browser", engine, str(tmp_path)],
                              cwd=tmp_path, capture_output=True, text=True,
                              timeout=timeout_s,
                              env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(browsers_dir)})
    finally:
        for found in _stopped(ended):
            try:
                found.kill()
            except psutil.Error:
                pass
    out = done.stdout + done.stderr
    if done.returncode == 0 and not ended.exists():
        reason = _inner_skip_reason(done.stdout)
        if reason is not None:
            pytest.skip(reason)
    assert ended.exists() and ended.read_text().split(), \
        f"the inner test ended no browser process:\n{out}"
    # "2 passed, 1 error" (a relaunched browser's teardown raising) exits 1.
    assert done.returncode == 0, out
    return out


def _run_inner(tmp_path: Path, ui_browser: Any, tests: str) -> str:
    """Run `_run_inner_for` on `ui_browser`'s engine and browser installation."""
    browsers_dir = _browsers_dir(ui_browser.browser_type.executable_path)
    return _run_inner_for(tmp_path, ui_browser.browser_type.name, browsers_dir, tests)


@pytest.mark.browser
def test_an_inner_run_whose_teardown_errors_fails_the_row(tmp_path, ui_browser):
    # Both inner tests pass and a teardown raises, so the run reads "2 passed, 1 error" and
    # exits 1; the gone-browser rows must not pass on it.
    with pytest.raises(AssertionError) as raised:
        _run_inner(tmp_path, ui_browser, """
            import sys

            import pytest

            @pytest.fixture
            def raises_at_teardown():
                yield
                raise RuntimeError("a teardown that fails")

            def test_lists_a_process_that_has_ended(tmp_path_factory):
                # `_run_inner` wants a listed process; this one has already exited.
                child = psutil.Popen([sys.executable, "-c", "pass"])
                made = child.create_time()
                child.wait()
                (tmp_path_factory.getbasetemp() / "ended").write_text(f"{child.pid} {made}")

            def test_passes_and_its_teardown_raises(raises_at_teardown):
                pass
        """)
    assert re.search(r"\b2 passed, 1 error", str(raised.value)), raised.value


def test_an_inner_run_that_skips_every_test_skips_the_row_with_its_reason(tmp_path):
    # When the inner run skips every test (for example, an engine that cannot start on
    # this machine), `_run_inner_for` skips the outer row with the inner run's reason; a
    # run that skips only part of its tests still fails.
    reason = "webkit can't start on this machine: missing library"
    all_skipped = tmp_path / "all_skipped"
    all_skipped.mkdir()
    with pytest.raises(pytest.skip.Exception) as skipped:
        _run_inner_for(all_skipped, "webkit", tmp_path, f"""
            import pytest

            @pytest.fixture(scope="session")
            def engine():
                pytest.skip({reason!r})

            def test_first(engine):
                pass

            def test_second(engine):
                pass
        """)
    assert str(skipped.value) == reason

    partial = tmp_path / "partial"
    partial.mkdir()
    with pytest.raises(AssertionError, match="the inner test ended no browser process"):
        _run_inner_for(partial, "webkit", tmp_path, """
            import pytest

            def test_first():
                pass

            def test_second():
                pytest.skip("only this one")
        """)

    long_out = (
        "ss [100%]\n"
        "=========================== short test summary info ============================\n"
        "SKIPPED [1] test_gone.py:21: webkit can't start on this machine: "
        "BrowserType.launch: Timeout 180000ms exceeded\n"
        "2 skipped, 1 warning in 180.42s (0:03:00)\n"
    )
    assert _inner_skip_reason(long_out) == (
        "webkit can't start on this machine: BrowserType.launch: Timeout 180000ms exceeded")
    assert _INNER_LAUNCH_RUN_S > 180


@pytest.mark.browser
def test_a_browser_and_its_playwright_that_have_gone_are_launched_again(tmp_path, request):
    # The first inner test ends the browser and its driver after a successful call; the
    # next one gets a fresh Playwright and a browser that opens a page, without a
    # teardown warning.
    engine = request.config.getoption("--ui-browser")
    browsers_dir = Path(os.environ["PLAYWRIGHT_BROWSERS_PATH"])
    out = _run_inner_for(tmp_path, engine, browsers_dir, """
        import asyncio

        import psutil
        from greenlet import GreenletExit
        from moxi_ui.testing import WAIT_S

        def test_a_browser_ended_from_outside(ui_browser, tmp_path_factory):
            ui_browser.new_page().close()
            child_pids = {found.pid for found in psutil.Process().children()}
            ended = end_the_browser(tmp_path_factory, end_driver=True)
            psutil.wait_procs([found for found in ended if found.pid not in child_pids],
                              timeout=WAIT_S)
            ui_browser._dispatcher_fiber.throw(GreenletExit)
            assert ui_browser._dispatcher_fiber.dead
            asyncio._set_running_loop(ui_browser._loop)

        def test_the_next_test_opens_a_page(ui_browser):
            page = ui_browser.new_page()
            assert page.evaluate("1 + 1") == 2
            page.close()
    """, timeout_s=_INNER_LAUNCH_RUN_S)
    assert re.search(r"\b2 passed", out), out
    assert "ending its Playwright failed" not in out
    assert "Cannot run the event loop while another loop is running" not in out
    assert "was never awaited" not in out


@pytest.mark.browser
def test_a_browser_that_dies_after_a_tests_last_call_is_launched_again(tmp_path, ui_browser):
    # The first inner test ends the browser and makes no call after, so Playwright still
    # reads it connected; the next one still gets a browser that opens a page.
    out = _run_inner(tmp_path, ui_browser, """
        def test_a_browser_ended_after_the_last_call(ui_browser, tmp_path_factory):
            ui_browser.new_page().close()
            browser = end_the_browser(tmp_path_factory)
            psutil.wait_procs(browser, timeout=20)
            assert ui_browser.is_connected()

        def test_the_next_test_opens_a_page(ui_browser):
            page = ui_browser.new_page()
            assert page.evaluate("1 + 1") == 2
            page.close()
    """)
    assert re.search(r"\b2 passed", out), out


@pytest.mark.browser
def test_a_browser_ended_at_the_bound_is_not_launched_again(tmp_path, ui_browser):
    # The fixtures end the browser at `CALL_S` in the first inner test; the next one gets
    # the same browser, as the module doc says.
    out = _run_inner(tmp_path, ui_browser, """
        import moxi_ui.testing

        first = []

        def test_a_browser_ended_at_the_bound(ui_browser, request, tmp_path_factory):
            first.append(ui_browser)
            end_the_browser(tmp_path_factory)
            request.config.stash[moxi_ui.testing._DRIVER].end("a call")

        def test_the_next_test_has_the_same_browser(ui_browser):
            assert ui_browser is first[0]
    """)
    assert re.search(r"\b2 passed", out), out


def test_a_call_that_returns_past_its_bound_leaves_one_warning_naming_it(monkeypatch):
    import time

    from moxi_ui import testing as kit

    monkeypatch.setattr(kit, "CALL_S", 0.2)
    driver = kit._Driver([])
    with warnings.catch_warnings(record=True) as log:
        warnings.simplefilter("error")
        assert driver.call("stopping Playwright", lambda: time.sleep(0.6) or "stopped") \
            == "stopped"
    assert driver.ended == "stopping Playwright"
    assert [(found.category, str(found.message)) for found in log] == [
        (kit.BoundWarning, "the browser stopped answering: stopping Playwright took more "
                           "than 0.2 s, so its processes were ended and the call went on")]


def test_ending_the_browser_returns_once_the_processes_it_killed_have_ended():
    import psutil

    from moxi_ui import testing as kit

    # A venv's `python.exe` on Windows is a launcher with the interpreter as its child:
    # the driver ends both.
    popen = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        top = psutil.Process(popen.pid)
        doomed = [*top.children(recursive=True), top]
        kit._Driver([top]).end("closing a context")
        assert [found for found in doomed if not kit._exited(found)] == []
    finally:
        popen.kill()
        popen.wait()


@pytest.mark.parametrize("outcome", ["fails", "returns"])
def test_a_call_past_its_bound_ends_once_the_processes_it_killed_have_ended(monkeypatch,
                                                                            outcome):
    import time

    import psutil

    from moxi_ui import testing as kit

    monkeypatch.setattr(kit, "CALL_S", 0.2)
    # The child stands in for Playwright's driver: a call fails when its pipe closes.
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                             stdout=subprocess.PIPE)
    try:
        driver = kit._Driver([psutil.Process(child.pid)])
        ended = []
        end = driver.end

        def lagging_end(what):
            # Windows ends a killed process a moment after the kill.
            end(what)
            time.sleep(1.0)
            ended.append(what)

        driver.end = lagging_end

        def run():
            if outcome == "returns":
                return time.sleep(0.6)
            child.stdout.read()
            raise ConnectionError("the driver's pipe closed")

        with warnings.catch_warnings(record=True):
            warnings.simplefilter("always")
            if outcome == "fails":
                with pytest.raises(RuntimeError, match="the browser stopped answering"):
                    driver.call("closing a context", run)
            else:
                driver.call("closing a context", run)
        assert ended == ["closing a context"]
    finally:
        child.kill()
        child.wait()
        child.stdout.close()


def test_ending_the_browser_leaves_the_exit_status_of_a_child_to_the_code_that_started_it(
        caplog):
    import asyncio
    import logging
    import signal

    import psutil

    from moxi_ui import testing as kit

    # Playwright's driver is a child of the test process, started through asyncio, whose
    # child watcher reads its exit status.
    async def started_and_ended():
        child = await asyncio.create_subprocess_exec(
            sys.executable, "-c", "import time; time.sleep(60)")
        kit._Driver([psutil.Process(child.pid)]).end("stopping Playwright")
        return await asyncio.wait_for(child.wait(), WAIT_S)

    with caplog.at_level(logging.WARNING, logger="asyncio"):
        returncode = asyncio.run(started_and_ended())
    assert [record.getMessage() for record in caplog.records
            if record.name == "asyncio"] == []
    if sys.platform != "win32":
        assert returncode == -signal.SIGKILL


def test_a_call_within_its_bound_leaves_no_warning(monkeypatch):
    from moxi_ui import testing as kit

    monkeypatch.setattr(kit, "CALL_S", 5.0)
    driver = kit._Driver([])
    with warnings.catch_warnings(record=True) as log:
        warnings.simplefilter("always")
        assert driver.call("closing a context", lambda: "returned") == "returned"
    assert driver.ended is None and log == []


def test_a_teardown_call_past_its_bound_shows_in_the_runs_summary_and_fails_nothing(tmp_path):
    # A fake call that outlives a short bound, in a fixture's teardown, in a run under
    # xdist that turns every other warning into an error.
    (tmp_path / "test_outlives.py").write_text(textwrap.dedent("""
        import time

        import pytest

        import moxi_ui.testing as kit

        kit.CALL_S = 0.2

        @pytest.fixture
        def slow_stop():
            driver = kit._Driver([])
            yield
            driver.call("stopping Playwright", time.sleep, 0.6)

        def test_it(slow_stop):
            pass
    """))
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                           "-W", "error", "-n", "1", str(tmp_path)], cwd=tmp_path,
                          capture_output=True, text=True, timeout=60)
    out = done.stdout + done.stderr
    assert done.returncode == 0, out
    assert re.search(r"1 passed, 1 warning in", done.stdout), out
    assert ("BoundWarning: the browser stopped answering: stopping Playwright took more "
            "than 0.2 s, so its processes were ended and the call went on") in done.stdout, out


def _stopped(listed: Path) -> list:
    """The processes `listed` names (`<pid> <start time>` a line) that are still the ones
    it named."""
    import psutil

    if not listed.exists():
        return []
    found = []
    for entry in listed.read_text().split("\n"):
        if not entry:
            continue
        pid, made = entry.split()
        try:
            process = psutil.Process(int(pid))
            if process.create_time() == float(made):
                found.append(process)
        except psutil.Error:
            pass
    return found


# --- the time arrangements -------------------------------------------------------------------

#: Texts and whether each clock passes them.
SHOWN = [
    ("2026-11-08 7:33 PM", {"12-hour": True, "24-hour": False}),
    ("2026-11-08 19:33", {"12-hour": False, "24-hour": True}),
    ("today 9:05 am", {"12-hour": True, "24-hour": False}),
    ("at 09:05", {"12-hour": False, "24-hour": True}),
    ("at 9:05", {"12-hour": True, "24-hour": True}),
    ("2026-11-08T14:03:09Z", {"12-hour": False, "24-hour": False}),
    ("14:03 UTC", {"12-hour": False, "24-hour": False}),
    ("3h 05m, 14 items, version 1:2:3", {"12-hour": True, "24-hour": True}),
]


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
@pytest.mark.parametrize(("text", "passes"), SHOWN)
def test_no_raw_times_refuses_what_moxi_devs_check_refuses(text, passes, clock):
    from moxi_dev.testing import assert_no_raw_times

    for check in (no_raw_times, assert_no_raw_times):
        if passes[clock]:
            check(text, clock)
        else:
            with pytest.raises(AssertionError):
                check(text, clock)


def test_ui_times_gives_each_arrangement_with_the_browser_opposite_the_root(ui_times):
    assert ui_times.zone == "Asia/Kolkata"
    assert ui_times.context_args == {"timezone_id": "America/St_Johns",
                                     "locale": ARRANGEMENTS[ui_times.clock]}
    assert (ui_times.clock, ui_times.locale) in (("12-hour", "en-GB"), ("24-hour", "en-US"))


def test_an_arrangement_is_one_of_the_two_and_opens_no_context_without_the_fixture():
    with pytest.raises(ValueError, match="no arrangement for the clock 'machine'"):
        TimeArrangement("machine")
    with pytest.raises(RuntimeError, match="made without the ui_times fixture"):
        TimeArrangement("24-hour").context()


def test_applying_an_arrangement_sets_the_shells_root_once(ui_shell, ui_times, monkeypatch):
    ui_times.apply(ui_shell)
    status, data = ui_shell.session().get("/m/ui/api/times")
    assert (status, data) == (200, {"zone": ui_times.zone, "clock": ui_times.clock})
    # Set already, it runs no command.
    monkeypatch.setattr(ui_shell, "moxi", lambda *args, **kwargs: pytest.fail(f"ran {args}"))
    ui_times.apply(ui_shell)


@pytest.mark.browser
@IN_PAGE
def test_ui_times_opens_a_context_in_the_browsers_zone_and_checks_text_in_shadow_roots(
        ui_shell, ui_contexts, ui_times):
    page = ui_times.context(ui_shell).pages[0]
    html = page.locator("html")
    expect(html).to_have_attribute("data-time-zone", ui_times.zone)
    expect(html).to_have_attribute("data-clock", ui_times.clock)
    assert page.evaluate("() => Intl.DateTimeFormat().resolvedOptions().timeZone") == \
        ui_times.timezone_id
    assert page.evaluate("() => navigator.language") == ui_times.locale
    ui_times.check(page)
    # A time the browser formats itself, inside a shadow root: 20:03 UTC is 16:33 in the
    # browser's zone, in its locale's clock, the one opposite the root's.
    page.evaluate("""() => {
      const host = document.createElement("div");
      host.id = "own";
      host.attachShadow({mode: "open"}).append(
        new Date(Date.UTC(2026, 10, 8, 20, 3)).toLocaleTimeString());
      document.body.append(host);
    }""")
    own = ui_times.text(page.locator("#own")).replace("\u202f", " ")
    assert own == {"en-GB": "16:33:00", "en-US": "4:33:00 PM"}[ui_times.locale]
    with pytest.raises(AssertionError, match=f"under {ui_times.clock}"):
        ui_times.check(page)


@pytest.mark.parametrize("frame", [
    "    at #read (http://127.0.0.1:9/m/{m}/web/page.js:1:2)",
    "#read@http://127.0.0.1:9/m/{m}/web/page.js:1:2",
])
def test_the_contract_check_leaves_out_only_fetches_another_modules_script_started(frame):
    from moxi_ui.testing.browser import _others

    origin = "http://127.0.0.1:9"
    kit = frame.format(m="ui").replace("web/page.js", "client.js")

    def stack(*modules: str) -> str:
        return "\n".join([kit, *(frame.format(m=m) for m in modules)])

    mail, own, kit_only, both = (f"{origin}/m/comms/api/{one}"
                                 for one in ("mail", "own", "kit", "both"))
    fetches = [[mail, stack("comms")], [own, stack("cache", "comms")],
               [kit_only, stack()], [both, stack("comms")], [both, stack("cache")],
               [f"{origin}/m/x/api", stack("comms").replace("127.0.0.1:9", "elsewhere:9")]]
    assert _others(origin, fetches, ("cache",)) == {mail}


def test_the_contract_check_counts_a_fetch_from_another_modules_element_the_component_placed():
    # The page already holds comms' script, so a comms element the component places
    # without `allow` reads with only comms' script on its stack, as Home's row does.
    from moxi_ui.testing.browser import _others

    origin = "http://127.0.0.1:9"
    stack = f"    at #read ({origin}/m/comms/web/mail.js:1:2)"
    row, nested, named_like = (f"{origin}/m/comms/api/{one}" for one in ("row", "nested", "like"))
    fetches = [[row, stack, ["moxi-cache-page"]],
               [nested, stack, ["moxi-cache-page", "moxi-comms-mail"]],
               [named_like, stack, ["moxi-cache-page", "moxi-commsx-mail"]]]
    assert _others(origin, fetches, ("cache",)) == {row, named_like}


@pytest.mark.parametrize(("width", "height"), [(390, 844), (767, 844), (768, 900), (1280, 900),
                                               (1440, 900), (1919, 900), (1920, 1080),
                                               (2560, 1080)])
def test_a_shot_is_a_viewport_high_by_the_height_rule(width, height):
    from moxi_ui.testing.browser import shot_height

    assert shot_height(width) == height


def test_a_shot_stem_keeps_a_plain_name_and_marks_a_changed_one_with_its_hash():
    import hashlib

    from moxi_ui.testing.browser import shot_stem

    assert shot_stem("rounds") == "rounds"
    named = "rounds:moxi/render-judge"
    assert shot_stem(named) == "rounds_moxi_render-judge-" + hashlib.sha1(
        named.encode()).hexdigest()[:6]
    long = "a" * 70
    assert shot_stem(long) == "a" * 60 + "-" + hashlib.sha1(long.encode()).hexdigest()[:6]
    # Two names that read the same once replaced still differ.
    assert shot_stem("m:a/b") != shot_stem("m:a?b")
    assert re.fullmatch(r"[A-Za-z0-9._-]+", shot_stem("m:ä <x>|y"))


@pytest.mark.browser
@IN_PAGE
def test_read_clipped_returns_what_check_clipped_raises_on(ui_page):
    from moxi_ui.testing.browser import check_clipped, read_clipped

    ui_page.evaluate(f"() => {{ {CLIP_KIT} {CLIPPED['hidden'][0]} }}")
    read = read_clipped(ui_page, widths=(1280,), toggle_band=False)
    # Untoggled, the one read is named by the band's state as the page has it.
    shown = ui_page.evaluate("() => document.querySelector('#moxi-pages').hidden === false")
    assert [(one["width"], one["band"]) for one in read] == [
        (1280, "band shown" if shown else "band hidden")]
    assert any("span#text" in found for found in read[0]["found"])
    with pytest.raises(AssertionError, match="span#text"):
        check_clipped(ui_page, widths=(1280,), toggle_band=False)


_FOCUS_ROW = """() => {
  const row = document.createElement("li");
  row.id = "focus-row";
  row.tabIndex = -1;
  const button = document.createElement("button");
  button.id = "focus-button";
  button.textContent = "Press";
  row.append(button);
  document.body.append(row);
}"""


@pytest.mark.browser
@IN_PAGE
def test_expect_focused_says_where_the_focus_is_when_it_never_comes(ui_page):
    from moxi_ui.testing.browser import expect_focused

    ui_page.evaluate(_FOCUS_ROW)
    ui_page.locator("#focus-row").focus()
    expect_focused(ui_page.locator("#focus-row"), wait_ms=500)
    # The last look has the time to answer, for an element that is there and for one that
    # never comes, and the failure names the element that holds the focus.
    for locator in (ui_page.locator("#focus-button"), ui_page.locator("#never-there")):
        with pytest.raises(AssertionError, match='never held the focus in 300 ms; it is on <li id="focus-row"'):
            expect_focused(locator, wait_ms=300)


@pytest.mark.browser
@IN_PAGE
def test_expect_focused_after_a_press_holds_the_row_only_where_a_press_focuses_no_button(
        ui_page, monkeypatch):
    from moxi_ui.testing import browser

    ui_page.evaluate(_FOCUS_ROW)
    row, button = ui_page.locator("#focus-row"), ui_page.locator("#focus-button")
    row.focus()
    monkeypatch.setattr(browser, "webkit_on_macos", lambda page: True)
    browser.expect_focused(button, pressed_in=row, wait_ms=300)
    with pytest.raises(AssertionError, match="#focus-row.*it is on <button"):
        button.focus()
        browser.expect_focused(button, pressed_in=row, wait_ms=300)
    monkeypatch.setattr(browser, "webkit_on_macos", lambda page: False)
    browser.expect_focused(button, pressed_in=row, wait_ms=300)
    row.focus()
    with pytest.raises(AssertionError, match="#focus-button.*it is on <li"):
        browser.expect_focused(button, pressed_in=row, wait_ms=300)
    # The changed control must be there, wherever the focus is.
    monkeypatch.setattr(browser, "webkit_on_macos", lambda page: True)
    with pytest.raises(AssertionError, match="#never-there'> is not attached"):
        browser.expect_focused(ui_page.locator("#never-there"), pressed_in=row, wait_ms=300)


class _FrameLatePage:
    """A page whose shell, like the real one, opens the band of pages for a wide width
    and closes it for a narrow one only at its next frame: a frame passes on a two-frame
    wait or on any other read of the page, never between a resize and a band read."""

    def __init__(self, width: int, *, miss_first_press: bool = False) -> None:
        self.open, self.coming = width > 720, None
        self.miss_first_press = miss_first_press
        self.presses = 0

    def _frame(self) -> None:
        if self.coming is not None:
            self.open, self.coming = self.coming, None

    def set_viewport_size(self, size: dict) -> None:
        self.coming = size["width"] > 720

    def evaluate(self, script: str, arg=None):
        if ".hidden === false" in script:
            return self.open
        self._frame()
        if "!== null" in script:
            return True
        if script.startswith("(args)"):
            return {"found": ["open" if self.open else "closed"]}
        return None

    def locator(self, selector: str):
        page = self

        class Located:
            def click(self) -> None:
                page.presses += 1
                if page.presses != 1 or not page.miss_first_press:
                    page.open = not page.open

            def wait_for(self, *, state: str) -> None:
                page._frame()
                assert page.open == (state == "visible"), (selector, state)

        return Located()


@pytest.mark.parametrize("show", [False, True])
@pytest.mark.parametrize(("miss_first_press", "presses"), [(False, 1), (True, 2)])
def test_flip_band_presses_again_only_when_the_first_press_misses(show, miss_first_press, presses):
    from moxi_ui.testing.browser import _flip_band

    page = _FrameLatePage(390 if show else 1280, miss_first_press=miss_first_press)
    _flip_band(page, show=show)
    assert page.open is show
    assert page.presses == presses


@pytest.mark.parametrize("toggle_band", [True, False])
def test_read_clipped_names_each_read_by_the_band_the_page_shows_once_a_width_has_settled(
        toggle_band):
    from moxi_ui.testing.browser import read_clipped

    # From a phone's width, where the band starts closed, to a desk's, where the shell
    # opens it, and back: each read is named by the band the page showed when read.
    read = read_clipped(_FrameLatePage(390), widths=(1280, 390), toggle_band=toggle_band)
    assert [(one["width"], one["band"].startswith("band shown"), one["found"]) for one in read] == [
        (one["width"], one["found"] == ["open"], one["found"]) for one in read]
    assert len(read) == (8 if toggle_band else 2)


@pytest.mark.parametrize("name", ["check_width", "check_clipped", "read_clipped"])
def test_module_layout_checks_accept_the_desk_line_only_on_request(name):
    from moxi_ui.testing import browser

    page = Mock()
    page.locator("#moxi-panel > .moxi-desk").count.return_value = 1
    seen = {"scroll": 390, "width": 390, "body": 390, "wide": [], "found": []}
    page.evaluate.side_effect = lambda script, *args: None if script == browser._READING else seen
    options = {} if name == "check_width" else {"widths": (390,), "toggle_band": False}
    check = getattr(browser, name)

    with pytest.raises(AssertionError, match="fixture's page opens at the desk"):
        check(page, module="fixture", **options)
    page.wait_for_function.assert_not_called()

    assert check(page, module="fixture", allow_desk_line=True, **options)
    page.wait_for_function.assert_not_called()


@pytest.mark.parametrize("entry", ["width", "clip", "shots"])
@pytest.mark.parametrize("allow_desk_line", [False, True])
def test_checks_and_shots_pass_the_desk_line_option_to_the_opener_only_on_request(
        entry, allow_desk_line, tmp_path, tmp_path_factory, monkeypatch):
    from moxi_ui.testing import browser

    opened = Mock()

    def open_page(page, module, route):
        opened(page, module, route)

    monkeypatch.setattr(browser, "_open_page", opened if allow_desk_line else open_page)
    page = Mock()
    page.evaluate.return_value = {"scroll": 390, "width": 390, "body": 390,
                                  "wide": [], "found": []}
    options = {"allow_desk_line": True} if allow_desk_line else {}
    if entry == "width":
        browser.check_width(page, module="fixture", route="kit", **options)
    elif entry == "clip":
        monkeypatch.setattr(browser, "settled", Mock())
        browser.check_clipped(page, module="fixture", route="kit", widths=(390,),
                              toggle_band=False, **options)
    else:
        request = Mock()
        request.config.stash = pytest.Stash()
        request.config.stash[kit._SHOT_WIDTHS] = (390,)
        request.config.stash[kit._DARK_WIDTHS] = ()
        request.node.stash = pytest.Stash()
        request.node.nodeid = "test_render"
        request.getfixturevalue.return_value.return_value.pages = [page]
        monkeypatch.setattr(kit, "_open_settled", Mock())
        monkeypatch.setattr(browser, "settled", Mock())
        monkeypatch.setattr(browser, "shoot_page", Mock(return_value=([], [])))
        kit._shoot(request, tmp_path_factory, object(), tmp_path, "fixture:kit", "fixture", "kit",
                   allow_desk_line=allow_desk_line, fixed_text=False, clock_at=None)
    opened.assert_called_once_with(page, "fixture", "kit", **options)


#: In the page: the box `[left, top, right, bottom]` of the pixels that differ between two
#: PNGs given in base64, null when none does, or their two sizes when those differ.
_JS_DIFFERING = """async (pngs) => {
  const [one, two] = await Promise.all(pngs.map(async (png) => {
    const bytes = Uint8Array.from(atob(png), (c) => c.charCodeAt(0));
    const image = await createImageBitmap(new Blob([bytes], {type: "image/png"}));
    const canvas = document.createElement("canvas");
    canvas.width = image.width;
    canvas.height = image.height;
    const drawn = canvas.getContext("2d");
    drawn.drawImage(image, 0, 0);
    return drawn.getImageData(0, 0, image.width, image.height);
  }));
  if (one.width !== two.width || one.height !== two.height) {
    return `${one.width}x${one.height} and ${two.width}x${two.height}`;
  }
  let box = null;
  for (let at = 0; at < one.data.length; at += 4) {
    if ([0, 1, 2, 3].every((i) => one.data[at + i] === two.data[at + i])) continue;
    const x = (at / 4) % one.width, y = Math.floor(at / 4 / one.width);
    box = box === null ? [x, y, x, y]
      : [Math.min(box[0], x), Math.min(box[1], y), Math.max(box[2], x), Math.max(box[3], y)];
  }
  return box;
}"""


def _shots_apart(page, shots_dir: Path, kept: dict[str, str], shots: list[dict],
                 one: dict, two: dict) -> str:
    """What sets `shoot_page`'s shots `one` and `two` of a page apart: the digest each of
    `shots` was kept under, and the box of the pixels that differ in each tile of `one`
    against the same tile of `two`. Both shots' tiles stay in `shots_dir`."""
    digests = {first: key[:16] for key, first in kept.items()}
    files = {shot["files"][0]: shot["files"] for shot in shots if "files" in shot}

    def tiles(shot: dict) -> list[str]:
        return shot.get("files") or files[shot["same_as"]]

    said = [f"{shot['band']} {shot['theme']}: {digests[tiles(shot)[0]]} ({tiles(shot)[0]})"
            for shot in shots]
    for left, right in zip(tiles(one), tiles(two), strict=False):
        pngs = [base64.b64encode((shots_dir / name).read_bytes()).decode() for name in (left, right)]
        box = page.evaluate(_JS_DIFFERING, pngs)
        said.append(f"{left} against {right}: " + (
            "no pixel differs" if box is None
            else f"sizes {box}" if isinstance(box, str) else f"pixels differ in {box}"))
    return "; ".join(said)


@pytest.mark.browser
@IN_PAGE
def test_a_page_is_shot_in_tiles_at_each_band_state_and_equal_shots_are_kept_once(
        ui_page, tmp_path):
    from moxi_ui.testing.browser import shoot_page, shot_height

    ui_page.set_viewport_size({"width": 390, "height": shot_height(390)})
    ui_page.evaluate(f"""() => {{ {CLIP_KIT} {CLIPPED['hidden'][0]}
        panel.append(box("tall", "height: 4000px")); }}""")
    kept: dict[str, str] = {}
    shots, clipped = shoot_page(ui_page, stem="p", theme="light", shots_dir=tmp_path, kept=kept)
    assert [shot["band"] for shot in shots] == ["shown", "hidden", "again"]
    # At a phone's width the open band takes room in the page, so the band hidden is a
    # shot of its own.
    assert "files" in shots[1], _shots_apart(ui_page, tmp_path, kept, shots, shots[0], shots[1])
    shown = shots[0]
    assert shown["files"] == ["p-390-shown-t1.png", "p-390-shown-t2.png", "p-390-shown-t3.png"]
    assert shown["cut"] is True and shown["theme"] == "light" and shown["width"] == 390
    for name in shown["files"]:
        data = (tmp_path / name).read_bytes()
        # At device pixel ratio 1 a tile is as many pixels wide as the viewport's CSS px.
        assert int.from_bytes(data[16:20], "big") == 390
        assert int.from_bytes(data[20:24], "big") == 844
    # The band shown again after the hide is the band shown first, kept once.
    assert shots[2].get("same_as") == "p-390-shown-t1.png", _shots_apart(
        ui_page, tmp_path, kept, shots, shots[0], shots[2])
    assert {one["band"] for one in clipped} == {"shown", "hidden", "again"}
    assert all(one["width"] == 390 and one["theme"] == "light" for one in clipped)
    assert any("span#text" in one["text"] for one in clipped)
    # The same states shot again keep nothing new: each names the shot first kept.
    files = sorted(path.name for path in tmp_path.iterdir())
    again, _ = shoot_page(ui_page, stem="p", theme="dark", shots_dir=tmp_path, kept=kept,
                          again=False)
    assert [shot["band"] for shot in again] == ["shown", "hidden"]
    assert [shot.get("same_as") for shot in again] == [
        shots[0].get("files", [shots[0].get("same_as")])[0],
        shots[1].get("files", [shots[1].get("same_as")])[0]], "; ".join(
            _shots_apart(ui_page, tmp_path, kept, shots + again, first, later)
            for first, later in zip(shots, again, strict=False))
    assert sorted(path.name for path in tmp_path.iterdir()) == files


@pytest.fixture
def shot_note(ui_page):
    from moxi_ui.testing import browser

    ui_page.set_viewport_size({"width": 390, "height": browser.shot_height(390)})
    browser._open_page(ui_page, "fixture", "")
    note = ui_page.get_by_test_id("note")
    expect(note).to_be_visible()
    return note


@pytest.mark.browser
@IN_PAGE
@pytest.mark.parametrize("options, visibility", [
    pytest.param({}, (True,), id="one-take"),
    pytest.param({"require_stable": True}, (True, True), id="two-matching-takes"),
    pytest.param({"require_stable": True}, (False, True, True), id="three-takes"),
    pytest.param({"require_stable": True}, (True, False, True, True), id="four-takes"),
])
def test_page_shots_keep_a_fixture_part_after_it_returns(
        shot_note, tmp_path, monkeypatch, options, visibility):
    from moxi_ui.testing import browser

    take_tiles = browser._tiles
    groups: list[list[list[bytes]]] = []
    last_band = None

    def move_note(page, width, height):
        nonlocal last_band
        band = browser._band_open(page)
        if band != last_band:
            groups.append([])
            last_band = band
        group = groups[-1]
        show = visibility[len(group)]
        shot_note.evaluate("(note, show) => { note.hidden = !show; }", show)
        assert shot_note.is_visible() == show
        tiles, cut = take_tiles(page, width, height)
        group.append(tiles)
        return tiles, cut

    monkeypatch.setattr(browser, "_tiles", move_note)
    shots, _ = browser.shoot_page(shot_note.page, stem="fixture", theme="light",
                                  shots_dir=tmp_path, kept={}, **options)

    assert [shot["band"] for shot in shots] == ["shown", "hidden", "again"]
    assert [len(group) for group in groups] == [len(visibility)] * 3
    files_by_first = {shot["files"][0]: shot["files"] for shot in shots if "files" in shot}
    for shot, group in zip(shots, groups, strict=True):
        if len(visibility) > 2:
            assert shot["takes"] == len(visibility)
            assert group[-3] != group[-2] == group[-1]
        else:
            assert "takes" not in shot
        names = shot.get("files") or files_by_first[shot["same_as"]]
        assert [(tmp_path / name).read_bytes() for name in names] == group[-1]


@pytest.mark.browser
@IN_PAGE
def test_page_shots_fail_after_four_alternating_takes(shot_note, tmp_path, monkeypatch):
    from moxi_ui.testing import browser

    take_tiles = browser._tiles
    takes: list[list[bytes]] = []

    def alternate_note(page, width, height):
        shot_note.evaluate("(note, show) => { note.hidden = !show; }", len(takes) % 2 == 1)
        tiles, cut = take_tiles(page, width, height)
        takes.append(tiles)
        return tiles, cut

    monkeypatch.setattr(browser, "_tiles", alternate_note)
    kept: dict[str, str] = {}
    shots_dir = tmp_path / "shots"
    shots_dir.mkdir()
    with pytest.raises(AssertionError, match=r"fixture .*390 px.*band shown.*dark.*4 takes"):
        browser.shoot_page(shot_note.page, stem="fixture", theme="dark",
                           shots_dir=shots_dir, kept=kept, require_stable=True)
    assert len(takes) == 4
    assert takes[0] == takes[2] and takes[1] == takes[3] and takes[0] != takes[1]
    assert kept == {}
    assert list(shots_dir.iterdir()) == []


#: An inner run's render tests: the fixture's page shot, with what the page shows of its
#: clock, colour scheme, pixel ratio and viewport read just before each shot; the same
#: page shot again by a second test; a page left out of `--ui-shot-pages`; and a test that
#: takes `ui_render` unmarked.
_RENDER_TESTS = """
import calendar
import time

import pytest

READ = ("() => ({now: Date.now(), boot: window.renderBootAt, "
        "dark: matchMedia('(prefers-color-scheme: dark)').matches, "
        "ratio: devicePixelRatio, width: innerWidth, height: innerHeight})")

@pytest.fixture
def ui_contexts(ui_contexts):
    def open_context(*args, **kwargs):
        context = ui_contexts(*args, **kwargs)
        context.pages[0].add_init_script(
            "addEventListener('DOMContentLoaded', () => { window.renderBootAt = Date.now(); })"
        )
        return context

    return open_context

@pytest.mark.render
def test_the_fixture_page(ui_page, ui_render, monkeypatch):
    from moxi_ui import testing
    from moxi_ui.testing import browser

    shoot, seen = browser.shoot_page, []
    open_settled, landings = testing._open_settled, []

    def landing(page, path):
        if path == testing.LANDING_PATH:
            landings.append(page)
        return open_settled(page, path)

    def reading(page, **kwargs):
        assert kwargs["require_stable"] is True
        # Asked for no fixed text, the page is shot as it draws.
        assert kwargs["fixed_text"] is None
        seen.append((kwargs["theme"], page.evaluate(READ)))
        return shoot(page, **kwargs)

    monkeypatch.setattr(testing, "_open_settled", landing)
    monkeypatch.setattr(browser, "shoot_page", reading)
    record = ui_render(ui_page, module="fixture")
    assert record["page"] == "fixture"
    assert [(theme, read["width"], read["height"]) for theme, read in seen] == [
        ("light", 390, 844), ("light", 1280, 900), ("dark", 1280, 900)], seen
    assert len({page.context for page in landings}) == 3
    loads_per_context = 1 if ui_page.context.browser.browser_type.name == "chromium" else 2
    assert len(landings) == 3 * loads_per_context
    clock_ms = calendar.timegm(time.strptime(record["clock_at"], "%Y-%m-%dT%H:%M:%SZ")) * 1000
    for theme, read in seen:
        assert read["now"] == clock_ms, ("clock", theme, read)
        assert read["boot"] == clock_ms, ("boot clock", theme, read)
        assert read["dark"] == (theme == "dark"), ("scheme", theme, read)
        assert read["ratio"] == 1, ("ratio", theme, read)

@pytest.mark.render
def test_the_same_page_again(ui_page, ui_render):
    ui_render(ui_page, module="fixture")

@pytest.mark.render
def test_a_page_not_asked_for(ui_page, ui_render):
    ui_render(ui_page, module="fixture", route="kit")

def test_unmarked(ui_page, ui_render):
    ui_render(ui_page, module="fixture")
"""


@pytest.mark.browser
def test_ui_render_with_ui_shots_shoots_the_page_and_writes_its_record(
        tmp_path, ui_browser, fixture_site):
    import json

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "conftest.py").write_text(textwrap.dedent(f"""
        import pytest

        pytest_plugins = ["moxi_dev.testing"]

        @pytest.fixture(scope="module")
        def ui_shell_options():
            return {{"site": [{str(fixture_site)!r}]}}
    """))
    (run_dir / "test_render.py").write_text(_RENDER_TESTS)
    shots_dir = tmp_path / "shots"
    browsers_dir = _browsers_dir(ui_browser.browser_type.executable_path)
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                           "--basetemp", str(tmp_path / "inner"),
                           "--ui-browser", ui_browser.browser_type.name,
                           "--ui-shots", str(shots_dir), "--ui-shot-pages", "fixture",
                           "--ui-shot-widths", "390,1280", "--ui-shot-dark-widths", "1280",
                           str(run_dir)],
                          cwd=run_dir, capture_output=True, text=True, timeout=150,
                          env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(browsers_dir)})
    out = done.stdout + done.stderr
    assert "2 failed, 1 passed, 1 skipped" in out, out
    assert "is marked render" in out, out
    assert "another render test already shot fixture into" in out, out
    record = json.loads((shots_dir / "fixture.json").read_text())
    assert {key: record[key] for key in ("page", "stem", "module", "route", "data")} == {
        "page": "fixture", "stem": "fixture", "module": "fixture", "route": "",
        "data": "fixture"}
    assert record["test"].endswith("test_the_fixture_page")
    assert [(s["width"], s["band"], s["theme"]) for s in record["shots"]] == [
        (390, "shown", "light"), (390, "hidden", "light"), (390, "again", "light"),
        (1280, "shown", "light"), (1280, "hidden", "light"), (1280, "again", "light"),
        (1280, "shown", "dark"), (1280, "hidden", "dark")]
    written = {path.name for path in shots_dir.iterdir()}
    named = set()
    for shot in record["shots"]:
        assert ("files" in shot) != ("same_as" in shot), shot
        for name in shot.get("files", []):
            assert re.fullmatch(rf"fixture-{shot['width']}-{shot['band']}"
                                rf"{'-dark' if shot['theme'] == 'dark' else ''}(-t\d)?\.png",
                                name), name
            named.add(name)
        if "same_as" in shot:
            assert shot["same_as"] in written
        # The dark scheme changes the page, so no dark shot is kept as a light one.
        assert shot["theme"] == "light" or "files" in shot, shot
    assert written == named | {"fixture.json"}


#: An inner run's render test that draws a time of day and a length on the page before
#: each shot and reads them back after it, with the page's clock; `ASKED` is what it hands
#: `ui_render` beside the page.
_FIXED_TEXT_TEST = """
import calendar
import time

import pytest

ASKED = {asked}
WANT = {want!r}

@pytest.mark.render
def test_the_page(ui_page, ui_render, monkeypatch):
    from moxi_ui.testing import browser

    shoot, read = browser.shoot_page, []

    def shooting(page, **kwargs):
        page.evaluate("(text) => {{ const p = document.createElement('p'); p.id = 'stamp'; "
                      "p.textContent = text; document.body.append(p); }}",
                      "seen at 2:05 PM, took 14m")
        taken = shoot(page, **kwargs)
        read.append((page.locator("#stamp").text_content(), page.evaluate("Date.now()")))
        return taken

    monkeypatch.setattr(browser, "shoot_page", shooting)
    record = ui_render(ui_page, module="fixture", **ASKED)
    clock_ms = calendar.timegm(time.strptime(record["clock_at"], "%Y-%m-%dT%H:%M:%SZ")) * 1000
    assert len(read) == 3, read
    assert read == [(WANT, clock_ms)] * 3, read
    if "clock_at" in ASKED:
        assert clock_ms == ASKED["clock_at"] * 1000
"""


@pytest.mark.browser
@pytest.mark.parametrize(("asked", "want"), [
    ({}, "seen at 2:05 PM, took 14m"),
    ({"fixed_text": True, "clock_at": 1767225600}, "seen at 00:00 AM, took 00m")],
    ids=["as-it-draws", "fixed-text"])
def test_ui_render_writes_fixed_text_only_when_asked_and_fixes_the_clock_at_clock_at(
        tmp_path, ui_browser, fixture_site, asked, want):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "conftest.py").write_text(textwrap.dedent(f"""
        import pytest

        pytest_plugins = ["moxi_dev.testing"]

        @pytest.fixture(scope="module")
        def ui_shell_options():
            return {{"site": [{str(fixture_site)!r}]}}
    """))
    (run_dir / "test_render.py").write_text(_FIXED_TEXT_TEST.format(asked=asked, want=want))
    browsers_dir = _browsers_dir(ui_browser.browser_type.executable_path)
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                           "--basetemp", str(tmp_path / "inner"),
                           "--ui-browser", ui_browser.browser_type.name,
                           "--ui-shots", str(tmp_path / "shots"),
                           "--ui-shot-widths", "390,1280", "--ui-shot-dark-widths", "1280",
                           str(run_dir)],
                          cwd=run_dir, capture_output=True, text=True, timeout=150,
                          env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(browsers_dir)})
    out = done.stdout + done.stderr
    assert "1 passed" in out, out


def test_a_page_whose_record_is_already_shot_moves_none_of_its_files_in(tmp_path):
    from moxi_ui.testing import _publish

    shots_dir = tmp_path / "shots"
    shots_dir.mkdir()
    (shots_dir / "p.json").write_text("first")
    again, other = tmp_path / "again", tmp_path / "other"
    for stage_dir, stem in ((again, "p"), (other, "q")):
        stage_dir.mkdir()
        (stage_dir / f"{stem}-390-shown.png").write_bytes(b"png")
        (stage_dir / f"{stem}.json").write_text("second")
    with pytest.raises(AssertionError, match="another render test already shot p into"):
        _publish(shots_dir, [(again, "p"), (other, "q")])
    assert (shots_dir / "p.json").read_text() == "first"
    assert {path.name for path in shots_dir.iterdir()} == {"p.json", "q-390-shown.png",
                                                           "q.json"}


@pytest.mark.browser
@pytest.mark.render
@IN_PAGE
def test_ui_render_without_ui_shots_runs_the_clipped_text_check_on_the_page(
        ui_page, ui_render):
    read = ui_render(ui_page, module="fixture")
    states = ["band hidden", "band shown", "band hidden again", "band shown again"]
    assert [(one["width"], one["band"]) for one in read] == [
        (width, state) for width in (1280, 1440, 1920, 390) for state in states]
    expect(ui_page.locator("#moxi-panel > moxi-fixture-page")).to_be_attached()
    ui_page.evaluate(f"""() => {{ {CLIP_KIT}
        document.body.append(box("wrapper", "width: 200px; overflow: hidden", line("text"))); }}""")
    with pytest.raises(AssertionError, match=r"(?s)fixture's page cuts off .*span#text"):
        ui_render(ui_page, module="fixture")


def _overrun_item() -> Any:
    """An item and config enough for the plugin's overrun timer, in an xdist worker."""
    from types import SimpleNamespace

    plugins = SimpleNamespace(getplugin=lambda name: None)
    config = SimpleNamespace(workerinput={}, pluginmanager=plugins)
    return SimpleNamespace(config=config, nodeid="test_x.py::test_slow")


def _bound(timeout_s: float, method: str = "thread", *, ignore_debugger: bool = False) -> Any:
    """pytest-timeout's settings for a bound of `timeout_s` by `method`."""
    pytest_timeout = importlib.import_module("pytest_timeout")

    return pytest_timeout.Settings(timeout=timeout_s, method=method, func_only=False,
                                   disable_debugger_detection=ignore_debugger)


def test_a_thread_bound_in_a_worker_takes_the_plugins_timer_and_cancels_it():
    import moxi_ui.testing as kit

    item = _overrun_item()
    assert kit.pytest_timeout_set_timer(item, _bound(3600)) is True
    item.cancel_timeout()
    assert not any(one.name == "moxi_ui.testing test_x.py::test_slow"
                   for one in threading.enumerate())
    signal_bound = _bound(3600, "signal")
    assert kit.pytest_timeout_set_timer(_overrun_item(), signal_bound) is None

def test_a_pytest_timeout_without_its_timer_ending_keeps_the_bound_and_says_so_once(
        monkeypatch):
    import moxi_ui.testing as kit
    pytest_timeout = importlib.import_module("pytest_timeout")

    monkeypatch.setattr(kit, "_said_no_ending", False)
    monkeypatch.delattr(pytest_timeout, "timeout_timer")
    settings = _bound(3600)
    with pytest.warns(UserWarning, match="its own timer keeps the thread bounds") as said:
        assert kit.pytest_timeout_set_timer(_overrun_item(), settings) is None
        assert kit.pytest_timeout_set_timer(_overrun_item(), settings) is None
    assert len(said) == 1


def test_a_pytest_timeout_whose_timer_ending_takes_other_arguments_keeps_the_bound(
        monkeypatch):
    import moxi_ui.testing as kit
    pytest_timeout = importlib.import_module("pytest_timeout")

    monkeypatch.setattr(kit, "_said_no_ending", False)
    monkeypatch.setattr(pytest_timeout, "timeout_timer", lambda item: None)
    settings = _bound(3600)
    with pytest.warns(UserWarning, match="has no is_debugging"):
        assert kit.pytest_timeout_set_timer(_overrun_item(), settings) is None


def test_an_overrun_writes_its_stacks_then_hands_the_ending_to_pytest_timeout(capsys):
    import moxi_ui.testing as kit

    item, ended = _overrun_item(), []
    settings = _bound(7)
    kit._overran(item, settings, lambda: False, lambda *args: ended.append(args))
    assert ended == [(item, settings)]
    err = capsys.readouterr().err
    assert "test_x.py::test_slow ran past its 7 s bound" in err
    assert "+++ end of test_x.py::test_slow's stacks" in err


def test_an_overrun_under_a_debugger_writes_nothing_and_ends_nothing(capsys):
    import moxi_ui.testing as kit

    ended = []
    settings = _bound(7)
    kit._overran(_overrun_item(), settings, lambda: True, lambda *args: ended.append(args))
    assert ended == []
    assert capsys.readouterr().err == ""
    ignoring = _bound(7, ignore_debugger=True)
    kit._overran(_overrun_item(), ignoring, lambda: True, lambda *args: ended.append(args))
    assert len(ended) == 1


def test_an_overrun_whose_hand_over_fails_ends_the_worker_itself(monkeypatch, capsys):
    import moxi_ui.testing as kit

    class Ended(Exception):
        pass

    def exit_(code: int) -> None:
        raise Ended(code)

    def broken(item: Any, settings: Any) -> None:
        raise RuntimeError("changed internals")

    monkeypatch.setattr(kit.os, "_exit", exit_)
    settings = _bound(7)
    with pytest.raises(Ended, match="1"):
        kit._overran(_overrun_item(), settings, lambda: False, broken)
    assert "changed internals" in capsys.readouterr().err


class _Listing:
    """A test shell's session whose Modules page value carries each of `errors` in turn,
    then the last one for good."""

    def __init__(self, errors):
        self.errors = list(errors)
        self.reads = 0

    def get(self, path):
        assert path == "/m/ui/api/modules"
        self.reads += 1
        error = self.errors.pop(0) if len(self.errors) > 1 else self.errors[0]
        return 200, {"modules": [], "error": error}


def _listing_shell(tmp_path, monkeypatch, errors, *, start_timeout):
    from moxi_ui.testing import shell as shell_mod

    shell = shell_mod.TestShell(tmp_path / "home", start_timeout=start_timeout)
    listing = _Listing(errors)
    monkeypatch.setattr(shell, "session", lambda timeout: listing)
    monkeypatch.setattr(shell_mod, "LISTED_EVERY_S", 0.01)
    monkeypatch.setattr(shell_mod.TestShell, "running", property(lambda self: True))
    return shell, listing


def test_a_starting_test_shell_waits_for_a_listing_without_an_error(tmp_path, monkeypatch):
    shell, listing = _listing_shell(
        tmp_path, monkeypatch, ["the module snapshot is not ready yet",
                                "moxi modules ran past 30 s", None], start_timeout=5.0)
    shell._wait_listed()
    assert listing.reads == 3


def test_a_test_shell_that_lists_no_modules_in_its_time_raises_with_the_error(
        tmp_path, monkeypatch):
    shell, listing = _listing_shell(tmp_path, monkeypatch, ["moxi modules ran past 30 s"],
                                    start_timeout=0.2)
    monkeypatch.setattr(shell, "_stderr_text", lambda: "")
    began = time.monotonic()
    with pytest.raises(ShellError, match=r"listed no modules in 0\.2s: moxi modules ran "
                                             r"past 30 s"):
        shell._wait_listed()
    assert time.monotonic() - began < 2.0 and listing.reads > 1
