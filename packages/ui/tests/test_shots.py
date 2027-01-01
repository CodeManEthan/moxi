"""`moxi ui shots`, with no browser: the shooting is stood in by a fake that fetches each
page from the runner's server and writes a small PNG for each width, so the pages, the
serving, the index and the exit codes are read as the real runner makes them."""

from __future__ import annotations

import contextlib
import json
import socket
import subprocess
import sys
import urllib.request
from pathlib import Path

import psutil
import pytest

from moxi_ui import cli, shots

PNG = b"\x89PNG\r\n\x1a\n"


class Fake:
    """A stand-in browser: `fake(browser, clock_at, fixed_text=...)` opens it, and keeps
    each `fixed_text` it was opened with in `fixed`. Each page it shoots is fetched once,
    and its status kept in `statuses`; a URL in `gone` raises `PageGone` and one in
    `broken` raises `RuntimeError`."""

    def __init__(self, *, gone=(), broken=()):
        self.urls: list[str] = []
        self.statuses: dict[str, int] = {}
        self.fixed: list[bool] = []
        self.gone, self.broken = set(gone), set(broken)

    def __call__(self, browser, clock_at, *, fixed_text):
        self.fixed.append(fixed_text)
        return contextlib.nullcontext(self.shoot)

    def shoot(self, url, *, stem, shots_dir, widths, dark_widths):
        path = "/" + url.split("/", 3)[3]
        self.urls.append(path)
        if path in self.broken:
            raise RuntimeError("the browser broke")
        if path in self.gone:
            raise shots.PageGone("Target crashed")
        self.statuses[path] = shots.status_of(url)
        made = []
        for width, theme in [(one, "light") for one in widths] + [(one, "dark")
                                                                 for one in dark_widths]:
            name = f"{stem}-{width}-hidden{'-dark' if theme == 'dark' else ''}.png"
            (shots_dir / name).write_bytes(PNG + url.encode())
            made.append({"width": width, "band": "hidden", "theme": theme, "cut": False,
                         "files": [name]})
        error = None if self.statuses[path] < 400 else f"the server answered {self.statuses[path]}"
        return shots.Shot(shots=made, error=error)


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                           *args], cwd=root, check=True, capture_output=True,
                          encoding="utf-8").stdout.strip()


def commit(root: Path, files: dict[str, str | None], message: str = "c") -> str:
    """Write (or, for None, remove) `files` under `root`, commit them, and give HEAD."""
    for name, text in files.items():
        path = root / name
        if text is None:
            git(root, "rm", "-q", "--", name)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        git(root, "add", "--", name)
    git(root, "commit", "-q", "--allow-empty", "-m", message)
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def site(tmp_path) -> Path:
    """A repo whose static site in `site/` has three pages, one linking `app.css`."""
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    commit(root, {"site/index.html": "<h1>home</h1>",
                  "site/about.html": "<link rel=stylesheet href=app.css><p>about</p>",
                  "site/zebra.htm": "<p>z</p>",
                  "site/app.css": "p { color: red }",
                  "README.md": "the repo"})
    return root


def run(root: Path, *more: str, fake: Fake | None = None, since: str | None = None,
        out: Path | None = None) -> tuple[int, dict | None]:
    out = out or root.parent / "out"
    argv = ["--root", str(root), "--round", "proj/r", "--stage", "B1", "--since",
            since or git(root, "rev-parse", "HEAD"), "--out", str(out),
            "--widths", "390,1280", "--dark-widths", "1280", *more]
    code = shots.run(argv, open_browser_=fake or Fake(), say=lambda line: None)
    index = out / shots.INDEX_FILE
    return code, json.loads(index.read_text()) if index.is_file() else None


def by_page(index: dict) -> dict[str, dict]:
    return {page["page"]: page for page in index["pages"]}


# -- pages -----------------------------------------------------------------------------

def test_a_static_sites_pages_are_its_tracked_html_files(site):
    (site / ".gitignore").write_text("site/ignored.html\n")
    (site / "site" / "ignored.html").write_text("x")
    (site / "site" / "untracked.html").write_text("x")
    commit(site, {".gitignore": "site/ignored.html\n"})

    pages = shots.static_pages(site, "site", "site")

    assert sorted(pages) == ["site", "site:about.html", "site:zebra.htm"]
    assert pages["site"].url_path == "/"


def test_the_root_index_html_has_one_name(site):
    base = git(site, "rev-parse", "HEAD")
    code, index = run(site, "--site", "site", "--pages", "site,site:index.html",
                      since=base)

    assert code == 0
    assert list(by_page(index)) == ["site"]
    assert index["missing"] == [{"page": "site:index.html", "why": (
        "not a page name of this site: the root index.html is named site")}]


def test_a_site_with_no_root_index_html_names_the_root_missing(site):
    commit(site, {"site/index.html": None})

    code, index = run(site, "--site", "site", "--pages", "site")

    assert code == 0 and index["pages"] == []
    assert index["missing"] == [{"page": "site", "why": "no index.html under site/"}]


@pytest.mark.parametrize(("file", "name"), [
    ("a page.html", "site:a%20page.html"),
    ("café.html", "site:caf%C3%A9.html"),
    ("100%.html", "site:100%25.html"),
    ("a,b.html", "site:a%2Cb.html"),
])
def test_page_names_are_percent_encoded_url_paths(site, file, name):
    base = git(site, "rev-parse", "HEAD")
    commit(site, {f"site/{file}": "<p>odd</p>"})
    fake = Fake()

    code, index = run(site, "--site", "site", "--max-pages", "0", fake=fake, since=base)

    assert code == 0
    assert list(by_page(index)) == [name]
    assert fake.statuses == {"/" + name.split(":", 1)[1]: 200}


def test_two_pages_that_differ_only_in_case_get_two_stems():
    from moxi_ui.testing.browser import shot_stem

    stems = [shot_stem(shots.page_name("site", path)) for path in ("Case.html", "case.html")]

    # Distinct on the case-blind file systems of Windows and macOS too.
    assert stems[0].lower() != stems[1].lower()


# -- changed, the sample, named --------------------------------------------------------

def test_changed_pages_are_shot_as_changed_whatever_the_cap(site):
    base = git(site, "rev-parse", "HEAD")
    commit(site, {"site/about.html": "<p>new</p>", "site/zebra.htm": "<p>new</p>"})

    code, index = run(site, "--site", "site", "--max-pages", "0", since=base)

    assert code == 0
    assert {name: page["why"] for name, page in by_page(index).items()} == {
        "site:about.html": shots.CHANGED, "site:zebra.htm": shots.CHANGED}
    assert index["left_out"] == []


def test_a_changed_stylesheet_calls_for_the_sample_in_its_order(site):
    base = git(site, "rev-parse", "HEAD")
    commit(site, {"site/more.html": "<p>more</p>"}, "a page")
    middle = git(site, "rev-parse", "HEAD")
    commit(site, {"site/app.css": "p { color: blue }"})

    code, index = run(site, "--site", "site", "--max-pages", "2", since=middle)

    assert code == 0
    # The page that names app.css comes first, then the root; the rest are left out.
    assert [(page["page"], page["why"]) for page in index["pages"]] == [
        ("site:about.html", "shared"), ("site", "shared")]
    assert index["left_out"] == [
        {"page": "site:more.html", "why": "over the sample cap"},
        {"page": "site:zebra.htm", "why": "over the sample cap"}]
    assert base != middle


def test_only_paths_under_the_site_count(site):
    base = git(site, "rev-parse", "HEAD")
    commit(site, {"README.md": "new text", "other/page.html": "<p>not the site's</p>"})

    code, index = run(site, "--site", "site", since=base)

    assert code == 0 and index["pages"] == [] and index["left_out"] == []


def test_a_deleted_page_is_not_shot_and_calls_for_no_sample(site):
    base = git(site, "rev-parse", "HEAD")
    commit(site, {"site/zebra.htm": None})

    code, index = run(site, "--site", "site", since=base)

    assert code == 0 and index["pages"] == [] and index["left_out"] == []


def test_a_deleted_stylesheet_calls_for_the_sample(site):
    base = git(site, "rev-parse", "HEAD")
    commit(site, {"site/app.css": None})

    code, index = run(site, "--site", "site", since=base)

    assert code == 0
    assert [page["page"] for page in index["pages"]] == [
        "site:about.html", "site", "site:zebra.htm"]


def test_named_pages_are_shot_named_over_changed(site):
    base = git(site, "rev-parse", "HEAD")
    commit(site, {"site/about.html": "<p>new</p>"})

    code, index = run(site, "--site", "site", "--pages",
                      "site:about.html,site:zebra.htm,site:gone.html,other:about.html",
                      since=base)

    assert code == 0
    assert {name: page["why"] for name, page in by_page(index).items()} == {
        "site:about.html": "named", "site:zebra.htm": "named"}
    assert index["missing"] == [
        {"page": "site:gone.html", "why": "no such file under site/"},
        {"page": "other:about.html",
         "why": "not a page of this site: its pages are named site:<path>"}]


def test_at_base_only_the_named_pages_are_shot(site):
    head = git(site, "rev-parse", "HEAD")

    code, index = run(site, "--site", "site", "--at", "base", "--head", head,
                      "--pages", "site:zebra.htm", since=head)

    assert code == 0
    assert (index["at"], index["head"], index["since"]) == ("base", head, head)
    assert [(page["page"], page["why"]) for page in index["pages"]] == [
        ("site:zebra.htm", "named")]


def test_a_page_no_picture_can_be_taken_of_goes_under_missing(site):
    fake = Fake(gone={"/about.html"})

    code, index = run(site, "--site", "site", "--pages", "site:about.html,site", fake=fake)

    assert code == 0 and list(by_page(index)) == ["site"]
    assert index["missing"] == [{"page": "site:about.html",
                                 "why": "no picture could be taken: Target crashed"}]


def test_the_index_holds_every_page_as_the_contract_asks(site):
    base = git(site, "rev-parse", "HEAD")
    commit(site, {"site/about.html": "<p>new</p>"})

    code, index = run(site, "--site", "site", since=base)

    head = git(site, "rev-parse", "HEAD")
    assert code == 0
    assert {key: index[key] for key in ("version", "round", "stage", "head", "since", "at",
                                         "widths", "dark_widths")} == {
        "version": 1, "round": "proj/r", "stage": "B1", "head": head, "since": base,
        "at": "tip", "widths": [390, 1280], "dark_widths": [1280]}
    page = by_page(index)["site:about.html"]
    assert {key: page[key] for key in ("module", "route", "data", "why")} == {
        "module": "site", "route": "about.html", "data": "fixture", "why": shots.CHANGED}
    assert [(shot["width"], shot["theme"]) for shot in page["shots"]] == [
        (390, "light"), (1280, "light"), (1280, "dark")]


# -- serving ---------------------------------------------------------------------------

def test_the_static_server_types_scripts_whatever_mimetypes_reads(tmp_path, monkeypatch):
    import mimetypes

    monkeypatch.setattr(mimetypes, "guess_type", lambda *a, **k: ("text/plain", None))
    (tmp_path / "app.js").write_text("export {}")
    (tmp_path / "mod.mjs").write_text("export {}")
    (tmp_path / "empty").mkdir()

    with shots.static_server(tmp_path) as origin:
        for name in ("app.js", "mod.mjs"):
            with urllib.request.urlopen(f"{origin}/{name}") as answer:
                assert answer.headers["Content-Type"] == "text/javascript"
        assert shots.status_of(f"{origin}/empty/") == 404
        assert origin.startswith("http://127.0.0.1:")


def free_port() -> int:
    with socket.socket() as one:
        one.bind(("127.0.0.1", 0))
        return one.getsockname()[1]


SERVER = r'''
import functools, http.server, os, subprocess, sys
port, folder, pids = int(sys.argv[1]), sys.argv[2], sys.argv[3]
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
with open(pids, "w") as fh:
    fh.write(f"{os.getpid()} {child.pid}")
print("the server is up", flush=True)
handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=folder)
http.server.ThreadingHTTPServer(("127.0.0.1", port), handler).serve_forever()
'''


@pytest.fixture
def server(tmp_path):
    """A server script that starts a child and serves a folder with `/` and
    `/settings`; gives its words and the file it writes its own and its child's pid
    to."""
    served_dir = tmp_path / "served"
    (served_dir / "settings").mkdir(parents=True)
    (served_dir / "index.html").write_text("<p>home</p>")
    (served_dir / "settings" / "index.html").write_text("<p>settings</p>")
    script = tmp_path / "server.py"
    script.write_text(SERVER)
    pids = tmp_path / "pids.txt"
    port = free_port()
    return port, [sys.executable, str(script), str(port), str(served_dir), str(pids)], pids


def gone(pids_file: Path) -> bool:
    for pid in map(int, pids_file.read_text().split()):
        try:
            if psutil.Process(pid).status() != psutil.STATUS_ZOMBIE:
                return False
        except psutil.NoSuchProcess:
            continue
    return True


def test_served_mode_shoots_the_routes_and_ends_the_server(site, server):
    port, words, pids = server
    base = git(site, "rev-parse", "HEAD")
    commit(site, {"src/app.py": "print()"})
    fake = Fake()

    code, index = run(site, "--serve-url", f"http://127.0.0.1:{port}/", "--routes",
                      "/,/settings", "--pages", "site:nothing", "--", *words,
                      fake=fake, since=base)

    assert code == 0
    assert [(page["page"], page["why"]) for page in index["pages"]] == [
        ("site", "shared"), ("site:settings", "shared")]
    assert index["missing"] == [{"page": "site:nothing", "why": "the server answered 404"}]
    assert gone(pids)


def test_served_mode_ends_the_server_after_a_failed_shot(site, server):
    port, words, pids = server
    base = git(site, "rev-parse", "HEAD")
    commit(site, {"src/app.py": "print()"})

    with pytest.raises(RuntimeError):
        run(site, "--serve-url", f"http://127.0.0.1:{port}/", "--", *words,
            fake=Fake(broken={"/"}), since=base)

    assert gone(pids)


def test_a_url_that_already_answers_is_refused_with_nothing_started(site, server, tmp_path,
                                                                     capsys):
    _, words, pids = server
    with shots.static_server(tmp_path) as origin:
        code, index = run(site, "--serve-url", origin + "/", "--", *words)

    assert code == 2 and index is None and not pids.exists()
    assert "already answers" in capsys.readouterr().err


def test_a_url_off_the_loopback_is_refused(site, server, capsys):
    _, words, pids = server

    code, index = run(site, "--serve-url", "http://example.invalid:8000/", "--", *words)

    assert code == 2 and index is None and not pids.exists()
    assert "not on the loopback" in capsys.readouterr().err


def test_a_server_that_exits_before_it_answers_takes_no_set(site, capsys):
    words = [sys.executable, "-c", "print('the port is taken'); raise SystemExit(3)"]

    code, index = run(site, "--serve-url", f"http://127.0.0.1:{free_port()}/", "--", *words)

    err = capsys.readouterr().err
    assert code == 1 and index is None
    assert "exited (3)" in err and "the port is taken" in err


def test_a_project_script_named_bare_is_not_found_and_the_error_says_to_give_a_path(
        tmp_path):
    (tmp_path / "serve-here-only").write_text("")
    with pytest.raises(shots.NoSet) as raised:
        shots.server_argv(["serve-here-only", "--port", "1"], tmp_path)
    assert "looked up on PATH" in str(raised.value)
    assert "./serve-here-only" in str(raised.value)


def test_a_path_under_the_root_is_found_and_runs_as_given(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    script = tmp_path / "bin" / "serve.sh"
    script.parent.mkdir()
    script.write_text("")
    argv, line = shots.server_argv(["bin/serve.sh", "--port", "1"], tmp_path)
    assert argv == [str(script), "--port", "1"] and line is None


def test_a_windows_batch_file_runs_through_cmd_with_its_command_line(tmp_path, monkeypatch):
    """On Windows a .cmd or .bat server starts through cmd.exe /d /s /c with the whole
    line quoted once, and the caller gets that line to pass as the command line."""
    monkeypatch.setattr(sys, "platform", "win32")
    script = tmp_path / "serve.cmd"
    script.write_text("")
    argv, line = shots.server_argv(["./serve.cmd", "--port", "5173"], tmp_path)
    assert argv[:4] == ["cmd.exe", "/d", "/s", "/c"]
    assert argv[4] == '"' + subprocess.list2cmdline([str(script), "--port", "5173"]) + '"'
    assert line == " ".join(argv)


# -- git -------------------------------------------------------------------------------

def test_the_root_given_decides_the_repository(site, tmp_path, monkeypatch):
    other = tmp_path / "other"
    other.mkdir()
    git(other, "init", "-q")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))

    assert sorted(shots.static_pages(site, "site", "site")) == [
        "site", "site:about.html", "site:zebra.htm"]


def test_a_page_named_outside_ascii_is_found_and_shot(site):
    base = git(site, "rev-parse", "HEAD")
    commit(site, {"site/über.html": "<p>u</p>"})
    fake = Fake()

    code, index = run(site, "--site", "site", since=base, fake=fake)

    assert code == 0 and fake.statuses["/%C3%BCber.html"] == 200
    assert by_page(index)["site:%C3%BCber.html"]["why"] == "changed"


def test_a_git_that_gives_no_answer_takes_no_set_and_is_said(site, monkeypatch, capsys):
    monkeypatch.setattr(shots, "GIT_TIMEOUT_S", 0)

    code, index = run(site, "--site", "site")

    assert code == 1 and index is None
    assert (f"moxi ui shots: git rev-parse HEAD in {site.resolve()}: git gave no answer in "
            "0 seconds") in capsys.readouterr().err


def test_a_git_that_fails_or_is_not_there_takes_no_set_and_is_said(site, tmp_path,
                                                                  monkeypatch, capsys):
    assert run(site, "--site", "site", since="nosuch") == (1, None)
    assert "git diff --name-only in " in (err := capsys.readouterr().err)
    assert "nosuch" in err
    (tmp_path / "empty").mkdir()
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert run(site, "--site", "site", since="HEAD") == (1, None)
    assert "moxi ui shots: could not run git (" in capsys.readouterr().err


# -- exit codes ------------------------------------------------------------------------

def test_no_browser_takes_no_set(site, capsys):
    def no_browser(browser, clock_at, *, fixed_text):
        raise shots.NoSet("chromium could not start: no such file\nInstall it with "
                          "python -m playwright install chromium")

    out = site.parent / "out"
    code = shots.run(["--root", str(site), "--since", "HEAD", "--out", str(out)],
                     open_browser_=no_browser, say=lambda line: None)

    assert code == 1 and not (out / shots.INDEX_FILE).exists()
    assert "python -m playwright install chromium" in capsys.readouterr().err


def test_no_extra_is_refused(site, monkeypatch, capsys):
    monkeypatch.setattr(shots, "needs_extra", lambda: shots.NEEDS_EXTRA)

    code, index = run(site)

    assert code == 2 and index is None
    assert capsys.readouterr().err.strip() == f"moxi ui shots: {shots.NEEDS_EXTRA}"


@pytest.mark.parametrize(("more", "said"), [
    (["--site", "site", "--serve-url", "http://127.0.0.1:1/", "--", "x"], "exclude"),
    (["--site", "nowhere"], "no folder"),
    (["--site", ".."], "outside --root"),
    (["--routes", "/"], "need --serve-url"),
    (["--serve-url", "http://127.0.0.1:1/"], "needs the words"),
    (["--name=-bad"], "no module name"),
    (["--widths", ""], "names no width"),
])
def test_a_command_line_it_refuses_exits_2(site, capsys, more, said):
    code, index = run(site, *more)

    assert code == 2 and index is None
    assert said in capsys.readouterr().err


def test_moxi_ui_shots_runs_the_runner(site, monkeypatch):
    seen = []
    monkeypatch.setattr(shots, "run", lambda argv: seen.append(argv) or 0)

    assert cli.main(["shots", "--since", "HEAD", "--", "npm", "start"]) == 0
    assert seen == [["--since", "HEAD", "--", "npm", "start"]]


def test_fixed_text_is_off_unless_asked_for(site):
    plain, fixed = Fake(), Fake()

    assert run(site, "--site", "site", fake=plain)[0] == 0
    assert run(site, "--site", "site", "--fixed-text", fake=fixed,
               out=site.parent / "fixed")[0] == 0

    assert plain.fixed == [False]
    assert fixed.fixed == [True]
