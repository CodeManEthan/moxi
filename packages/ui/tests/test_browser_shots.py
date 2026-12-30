"""`moxi ui shots` in a real browser: a static site built in the test's folder, and a
served one started by `python -m http.server`, each shot by the runner in its own
process, as a project's render command runs it."""

from __future__ import annotations

import json
import socket
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.browser, pytest.mark.timeout(240, method="thread")]


@pytest.fixture(autouse=True)
def on_chromium(request) -> None:
    """The runner starts chromium itself, whatever `--ui-browser` names, so a run on
    another engine, which may have no chromium installed, leaves these tests to it."""
    engine = request.config.getoption("--ui-browser")
    if engine != "chromium":
        pytest.skip(f"moxi ui shots runs in chromium, and this run uses {engine}")


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                           *args], cwd=root, check=True, capture_output=True,
                          encoding="utf-8").stdout.strip()


@pytest.fixture
def repo(tmp_path) -> Path:
    """A repo with a three-page static site in `site/`, its stylesheet changed by the
    last commit, and one page whose script throws."""
    root = tmp_path / "repo"
    (root / "site").mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    pages = {"index.html": "<link rel=stylesheet href=app.css><h1>Home</h1>",
             "about.html": "<link rel=stylesheet href=app.css><p>About us</p>",
             "broken.html": "<p>half</p><script>throw new Error('boom')</script>"}
    for name, text in pages.items():
        (root / "site" / name).write_text(f"<!doctype html><title>{name}</title>{text}")
    (root / "site" / "app.css").write_text("body { font: 16px sans-serif }")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "the site")
    (root / "site" / "app.css").write_text("body { font: 18px sans-serif }")
    git(root, "commit", "-q", "-am", "a bigger font")
    return root


def shoot(root: Path, out: Path, *more: str) -> tuple[subprocess.CompletedProcess, dict]:
    done = subprocess.run(
        [sys.executable, "-c", "import sys; from moxi_ui import shots; sys.exit(shots.main())",
         "--root", str(root), "--round", "proj/r", "--stage", "B1",
         "--since", git(root, "rev-parse", "HEAD~1"), "--out", str(out),
         "--widths", "390,1280", "--dark-widths", "1280", *more],
        capture_output=True, encoding="utf-8", errors="replace", timeout=200)
    index = out / "index.json"
    assert index.is_file(), done.stdout + done.stderr
    return done, json.loads(index.read_text(encoding="utf-8"))


def check_files(index: dict, out: Path) -> None:
    for page in index["pages"]:
        for shot in page["shots"]:
            for name in shot.get("files", []):
                assert (out / name).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
            if "same_as" in shot:
                assert (out / shot["same_as"]).is_file()


def test_a_static_site_is_shot_at_each_width_and_dark(repo, tmp_path):
    out = tmp_path / "out"

    done, index = shoot(repo, out, "--site", "site")

    assert done.returncode == 0, done.stderr
    pages = {page["page"]: page for page in index["pages"]}
    assert sorted(pages) == ["site", "site:about.html", "site:broken.html"]
    assert {page["why"] for page in pages.values()} == {"shared"}
    for page in pages.values():
        assert [(shot["width"], shot["band"], shot["theme"]) for shot in page["shots"]] == [
            (390, "hidden", "light"), (1280, "hidden", "light"), (1280, "hidden", "dark")]
    assert "error" not in pages["site"]
    assert "boom" in pages["site:broken.html"]["error"]
    check_files(index, out)
    assert "shots: served" in done.stdout


def free_port() -> int:
    with socket.socket() as one:
        one.bind(("127.0.0.1", 0))
        return one.getsockname()[1]


def test_a_served_site_is_shot_from_its_own_server(repo, tmp_path):
    out = tmp_path / "out"
    port = free_port()

    done, index = shoot(repo, out, "--serve-url", f"http://127.0.0.1:{port}/",
                        "--routes", "/,/about.html", "--", sys.executable, "-m",
                        "http.server", str(port), "--bind", "127.0.0.1", "--directory",
                        str(repo / "site"))

    assert done.returncode == 0, done.stderr
    assert [(page["page"], page["why"]) for page in index["pages"]] == [
        ("site", "shared"), ("site:about.html", "shared")]
    check_files(index, out)
    with socket.socket() as probe:
        assert probe.connect_ex(("127.0.0.1", port)) != 0


def test_with_fixed_text_two_pages_of_other_times_are_shot_the_same(tmp_path):
    root = tmp_path / "times"
    (root / "site").mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    for name, shown in (("one.html", "9:05 PM, 64.8 ms"), ("two.html", "10:42 AM, 1234.5 ms")):
        (root / "site" / name).write_text(
            f"<!doctype html><title>t</title><p style='font: 16px sans-serif'>Seen at {shown}</p>")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "the site")
    git(root, "commit", "-q", "--allow-empty", "-m", "nothing")

    def files(out: Path, *more: str) -> dict[str, bytes]:
        done, index = shoot(root, out, "--site", "site", "--pages",
                            "site:one.html,site:two.html", *more)
        assert done.returncode == 0, done.stderr
        return {page["page"]: b"".join((out / name).read_bytes() for shot in page["shots"]
                                       for name in shot.get("files", []))
                for page in index["pages"]}

    plain = files(tmp_path / "plain")
    fixed = files(tmp_path / "fixed", "--fixed-text")

    assert plain["site:one.html"] != plain["site:two.html"]
    assert fixed["site:one.html"] == fixed["site:two.html"]
