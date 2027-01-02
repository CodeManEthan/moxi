"""The generic shot runner, `moxi ui shots`, held to the render index's contract from
rounds' side, with no browser: its shooting is stood in by a fake that writes a small
PNG for each width. Its index passes `render_step.index_problems` at the tip and at the
base, with pages missing and left out, and `moxi rounds render` takes a set from a
render command that runs it."""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from moxi_rounds import commissioning, log, opening, render_step

pytest.importorskip("moxi_ui.shots")

ROUND = "proj-a/a-round"

#: The runner under the fake shooter: `python RUNNER <moxi ui shots' options>`.
RUNNER = r'''
import contextlib, sys
from moxi_ui import shots


def open_browser(browser, clock_at, *, fixed_text=False):
    def shoot(url, *, stem, shots_dir, widths, dark_widths):
        made = []
        for width, theme in ([(one, "light") for one in widths]
                             + [(one, "dark") for one in dark_widths]):
            name = f"{stem}-{width}-hidden{'-dark' if theme == 'dark' else ''}.png"
            (shots_dir / name).write_bytes(b"\x89PNG\r\n\x1a\n" + url.encode())
            made.append({"width": width, "band": "hidden", "theme": theme, "cut": False,
                         "files": [name]})
        return shots.Shot(shots=made)
    return contextlib.nullcontext(shoot)


sys.exit(shots.run(sys.argv[1:], open_browser_=open_browser))
'''


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                           *args], cwd=root, check=True, capture_output=True,
                          encoding="utf-8").stdout.strip()


@pytest.fixture
def runner(tmp_path) -> Path:
    path = tmp_path / "runner.py"
    path.write_text(RUNNER)
    return path


@pytest.fixture
def site(tmp_path) -> Path:
    """A repo whose `site/` has three pages, the stylesheet changed by its last commit."""
    root = tmp_path / "repo"
    (root / "site").mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    for name in ("index.html", "about.html", "zebra.html"):
        (root / "site" / name).write_text(f"<link href=app.css><p>{name}</p>")
    (root / "site" / "app.css").write_text("p {}")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "the site")
    (root / "site" / "app.css").write_text("p { color: red }")
    git(root, "commit", "-q", "-am", "red")
    return root


def run_runner(runner: Path, root: Path, out: Path, *, at: str, since: str, head: str,
               pages: str) -> int:
    return subprocess.run(
        [sys.executable, str(runner), "--root", str(root), "--round", ROUND, "--stage", "B1",
         "--head", head, "--since", since, "--at", at, "--out", str(out),
         "--widths", "390,1280", "--dark-widths", "1280", "--pages", pages,
         "--max-pages", "1", "--site", "site"], capture_output=True, encoding="utf-8").returncode


def expected(*, at: str, since: str, head: str, pages: tuple[str, ...]) -> render_step.Expected:
    return render_step.Expected(round=ROUND, stage="B1", head=head, since=since, at=at,
                                widths=(390, 1280), dark_widths=(1280,), pages=pages)


def test_its_index_at_the_tip_passes_the_contracts_checks(runner, site, tmp_path):
    out, head, since = tmp_path / "out", git(site, "rev-parse", "HEAD"), git(
        site, "rev-parse", "HEAD~1")
    pages = ("site:zebra.html", "site:gone.html")

    code = run_runner(runner, site, out, at="tip", since=since, head=head,
                      pages=",".join(pages))

    data, problems = render_step.index_problems(out, expected(at="tip", since=since,
                                                              head=head, pages=pages))
    assert (code, problems) == (0, [])
    assert [page["page"] for page in data["pages"]] == ["site:zebra.html", "site"]
    assert [one["page"] for one in data["missing"]] == ["site:gone.html"]
    assert [one["page"] for one in data["left_out"]] == ["site:about.html"]


def test_its_index_at_the_base_passes_the_contracts_checks(runner, site, tmp_path):
    out, base = tmp_path / "out", git(site, "rev-parse", "HEAD")
    pages = ("site:about.html",)

    code = run_runner(runner, site, out, at="base", since=base, head=base,
                      pages=",".join(pages))

    data, problems = render_step.index_problems(out, expected(at="base", since=base,
                                                              head=base, pages=pages))
    assert (code, problems) == (0, [])
    assert [(page["page"], page["why"]) for page in data["pages"]] == [
        ("site:about.html", "named")]


@pytest.fixture
def repo(git_repo, tmp_path):
    """The project `proj-a`, whose root is the test's git repo, its rounds under a notes
    folder of its own."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    return git_repo


def config(runner: Path) -> str:
    """proj-a's config: a check, and the README's render command line, run under the
    fake shooter."""
    check = shlex.join([sys.executable, "-c", "print('the check passed')"])
    words = [sys.executable, str(runner), "--root", "{root}", "--round", "{round}",
             "--stage", "{stage}", "--head", "{tip}", "--since", "{since}",
             "--at", "{shot_at}", "--out", "{shots}", "--widths", "{widths}",
             "--dark-widths", "{dark_widths}", "--pages", "{pages}",
             "--max-pages", "{max_pages}", "--site", "."]
    return (f"[projects.proj-a]\ncheck = {{ command = {json.dumps(check)} }}\n"
            f"[projects.proj-a.render]\ncommand = {json.dumps(words)}\n")


def test_moxi_rounds_render_takes_a_set_from_the_runner(repo, tmp_path, write_config,
                                                       runner):
    write_config(config(runner))
    opening.open_round(ROUND, description="a placeholder round", by="planner", flow="fix")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []}, by="planner")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    work = type(repo)(made.worktree)
    work.commit("page.html", "<p>a page</p>")

    rendered = render_step.render(ROUND, "B1", by="coder")

    assert rendered.has_set, (rendered.problems, rendered.output.read_text())
    assert rendered.pages == 1
    index = json.loads((rendered.shots_dir / "index.json").read_text())
    assert [(page["page"], page["why"]) for page in index["pages"]] == [
        ("site:page.html", "changed")]
    assert rendered.copy is not None and rendered.copy.is_file()
