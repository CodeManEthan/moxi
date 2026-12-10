"""The ui module's own tests run `ui_shell` with the `fixture` module installed; the page
server base's tests serve a page package of their own."""

import pytest

import asgi_kit
import fixture_kit


@pytest.fixture(scope="module")
def fixture_site(tmp_path_factory):
    """A site directory, one per test module, holding the fixture distribution."""
    return fixture_kit.install(tmp_path_factory.mktemp("fixture-site"))


@pytest.fixture(scope="module")
def ui_shell_options(fixture_site):
    return {"site": [fixture_site]}


@pytest.fixture(scope="session")
def page_package(tmp_path_factory):
    """The page package the base's server tests serve, installed once per session."""
    asgi_kit.install_pages(tmp_path_factory.mktemp("pages"))
    return asgi_kit.handlers()


@pytest.fixture
def pages(page_package):
    """The handlers module, with its state cleared for the test."""
    page_package.STATE.clear()
    page_package.CALLS.clear()
    page_package.TOPICS._values.clear()
    yield page_package
    page_package.STATE.clear()


# PROBE (temporary, never merged): the offline row's readings (`b46-reading` lines in its
# user_properties), each run's written to its own file under B46_PROBE_DIR, else
# `b46-probe2/readings` in the folder pytest started in. Written once the run's protocol
# ends, in the process that logs it: under xdist the controller, which runs no test, so the
# test fence doesn't hold it. Whatever is left at the session's end is written then.
_B46_READINGS: dict[str, list[str]] = {}
_B46_CONFIG: list[pytest.Config] = []


def pytest_configure(config):
    _B46_CONFIG.append(config)


def pytest_runtest_logreport(report):
    lines = [value for name, value in report.user_properties if name == "b46-reading"]
    if len(lines) > len(_B46_READINGS.get(report.nodeid, ())):
        _B46_READINGS[report.nodeid] = lines


def _b46_write(nodeid: str) -> None:
    import re
    from pathlib import Path

    from moxi_dev.testing import started_env

    lines = _B46_READINGS.pop(nodeid, None)
    config = _B46_CONFIG[-1] if _B46_CONFIG else None
    if not lines or config is None or hasattr(config, "workerinput"):
        return
    try:
        folder = Path(started_env().get("B46_PROBE_DIR")
                      or config.invocation_params.dir / "b46-probe2" / "readings")
        folder.mkdir(parents=True, exist_ok=True)
        found = re.search(r"\[(run\d+)\]$", nodeid)
        stem = found.group(1) if found else re.sub(r"\W+", "_", nodeid)[-60:]
        target, n = folder / f"{stem}.txt", 1
        while target.exists():
            n += 1
            target = folder / f"{stem}-{n}.txt"
        target.write_text(f"B46-NODE {nodeid}\n" + "\n".join(lines) + "\n", encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 - the probe never fails the run
        print(f"B46-WRITE-ERROR {nodeid} {type(exc).__name__}: {exc}", flush=True)


def pytest_runtest_logfinish(nodeid, location):
    _b46_write(nodeid)


def pytest_sessionfinish(session, exitstatus):
    for nodeid in list(_B46_READINGS):
        _b46_write(nodeid)
