"""Is my notes repo still pushing? The Git hooks page answers it in a browser, through a
real shell that starts repo's real page server, from what notes' snapshot spec and repo's
committer keep:

- on a full install, the opened `Auto-commit` row says what the spec does in notes' own
  words, with a `Services` button to the timer that runs it; a push that keeps failing is
  an item timed `since` its first failure, with `last pushed <t>`, and the row's news ends
  `last pushed <t>`;
- a piece a module left when it was uninstalled says when that was;
- without services, the line is drawn with no button;
- without notes, another module's spec that gives no line draws none, and no button.

The times the page draws are put on 2026-01-01, in a browser set to UTC, so each reads the
same at any local time: a date, then the time of day as the browser writes one.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest
import repo_page_kit as kit
from playwright.sync_api import expect

pytestmark = kit.MARKS

#: notes' config for a snapshot each pass, pushed to `origin`, and run by its timer too.
NOTES_CONFIG = '[snapshot]\npush = "origin"\ntimer = true\ninterval_minutes = 0\n'
DOC = "commits and pushes your notes on its own"
#: 2026-01-01 at 09:00, 12:00 and 15:00 UTC.
PUSHED_AT = 1767258000.0
FAILING_SINCE = 1767268800.0
LEFT_AT = 1767279600.0

#: Holds a repo's hooks lock, as another process doing a refresh would, until its stdin
#: closes.
HOLD = """import sys
from pathlib import Path
from moxi import files
from moxi_repo import api, gitconf
with files.lock(gitconf.resolve(Path(sys.argv[1])).own_dir / api.HOOKS_LOCK):
    print("held", flush=True)
    sys.stdin.read()
"""
#: repo's listener for a module's uninstall, as `moxi uninstall` runs it, waiting a short
#: while for a repo's lock.
UNINSTALL = """import sys
from moxi_repo import api, install
api.LOCK_WAIT_S = 0.2
install.on_uninstall(sys.argv[1])
"""

#: A spec another module saves, giving no line and no timer.
SAVE = """import sys, moxi_repo
moxi_repo.save_spec(moxi_repo.Spec(
    root=sys.argv[1], name="kestrel/billing-export", paths=("exports",),
    author=("export-bot", "export@example.invalid"), push="origin", min_interval_s=0))
"""


def utc_page(ui_contexts, shell):
    return ui_contexts(shell, timezone_id="UTC").pages[0]


def on_jan_1(page, at: float) -> str:
    """A time on 2026-01-01 as the page writes one in a later month."""
    return "Jan 1 " + page.evaluate(
        "at => new Date(at * 1000).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})",
        at)


def notes_repo(shell, tmp_path: Path) -> tuple[Path, Path]:
    """The notes folder at `~/notes`, a repo with a bare remote `origin`, and notes' config
    for it; returns the repo and the remote's pre-receive hook, which refuses every push
    once it is made executable."""
    notes = kit.make_repo(shell, "notes")
    bare = tmp_path / "notes-remote.git"
    kit.git(shell, tmp_path, "init", "-q", "--bare", str(bare))
    deny = bare / "hooks" / "pre-receive"
    deny.write_text("#!/bin/sh\necho 'notes.git is over its quota' >&2\nexit 1\n",
                    encoding="utf-8")
    kit.git(shell, notes, "remote", "add", "origin", str(bare))
    config = Path(shell.env["MOXI_HOME"]) / "config" / "notes" / "config.toml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(NOTES_CONFIG, encoding="utf-8")
    return notes, deny


def snapshot(shell, notes: Path, name: str) -> str:
    """Writes `name` in the notes and runs `moxi notes snapshot`; returns what it printed."""
    (notes / name).write_text(f"# {name}\n", encoding="utf-8")
    done = kit.moxi(shell, "notes", "snapshot", check=False)
    return done.stdout + done.stderr


def edit_state(repo: Path, edit) -> None:
    """Changes the committer's state for the repo's one spec."""
    path = repo / ".git" / "moxi-repo" / "state.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    (entry,) = state["specs"].values()
    edit(entry)
    path.write_text(json.dumps(state), encoding="utf-8")


def uninstall_while_held(shell, repo: Path, module: str) -> subprocess.CompletedProcess:
    """repo's listener for `module`'s uninstall, run while another process holds `repo`'s
    lock."""
    holder = subprocess.Popen([sys.executable, "-c", HOLD, str(repo)], env=shell.env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        return kit.run(shell, sys.executable, "-c", UNINSTALL, module)
    finally:
        holder.stdin.close()
        holder.wait(timeout=30)


def auto_commit(panel, repo: Path, name: str):
    return kit.opened(panel, repo).locator(f'[data-part=auto-commit] [data-spec="{name}"]')


def test_the_notes_repo_says_whether_it_still_pushes_and_what_runs_it(
        ui_shells, ui_contexts, hook_env, tmp_path_factory, tmp_path):
    shell = kit.own_shell(ui_shells, kit.shell_options(tmp_path_factory, hook_env))
    notes, deny = notes_repo(shell, tmp_path)
    assert "pushed main" in snapshot(shell, notes, "a.md")
    pushed = kit.git(shell, notes, "rev-parse", "HEAD").stdout.strip()
    deny.chmod(0o755)
    assert "push failed" in snapshot(shell, notes, "b.md")

    def back(entry):
        # The push and the first failure are put on Jan 1, so the page's times tell the
        # two apart and the failure's own time.
        assert entry["push"]["main"]["since"] > PUSHED_AT
        entry["pushed_at"]["main"] = PUSHED_AT
        entry["push"]["main"]["since"] = FAILING_SINCE

    edit_state(notes, back)

    page = utc_page(ui_contexts, shell)
    panel = kit.open_page(page)
    pushed_word, since_word = on_jan_1(page, PUSHED_AT), on_jan_1(page, FAILING_SINCE)
    push = kit.item(panel, "Auto-commit notes/snapshot can't push")
    expect(push).to_have_attribute("data-weight", "need")
    expect(push.locator("[data-line=time]")).to_have_text(f"since {since_word}")
    expect(push.locator("[data-line=dim]")).to_contain_text(
        f"~/notes · 1 commit on main not pushed · last pushed {pushed_word}")
    expect(push.locator("[data-line=fix]")).to_have_text("The next pass pushes.")

    row = kit.row(panel, notes)
    expect(row).to_have_attribute("lead", re.compile(rf", last pushed {re.escape(pushed_word)}$"))
    auto = auto_commit(panel, notes, "notes/snapshot")
    expect(auto.locator("[data-line=doc]")).to_have_text(f" · {DOC}")
    expect(auto.locator("[data-line=state]")).to_have_text(
        re.compile(rf" · last pushed {re.escape(pushed_word)}$"))
    expect(auto.locator("[data-line=auto]").filter(has_text="main pushed")).to_have_text(
        f"main pushed {pushed[:7]} at {pushed_word}")
    services = auto.locator("[data-action=services]")
    expect(services).to_have_text("Services")
    services.click()
    page.wait_for_url("**/m/services/row/notes/snapshot")


def test_a_piece_left_by_an_uninstalled_module_says_when_it_went(
        ui_shells, ui_contexts, hook_env, tmp_path_factory):
    shell = kit.own_shell(ui_shells, kit.shell_options(tmp_path_factory, hook_env))
    lumen = kit.make_repo(shell, "code/lumen-docs")
    sites = [p for p in shell.env.get("PYTHONPATH", "").split(":") if p]
    old = kit.old_site(tmp_path_factory)
    kit.moxi(shell, "repo", "git-hooks", "add", str(lumen), kit.OLD_PIECE,
             env={"PYTHONPATH": ":".join([*sites, str(old)])})
    # Another process holds the repo's lock, so the uninstall can't take the piece out.
    done = uninstall_while_held(shell, lumen, kit.OLD_MODULE)
    assert "left as they are" in done.stderr
    store = Path(shell.env["MOXI_HOME"]) / "state" / "repo" / "uninstalls.json"
    noted = json.loads(store.read_text(encoding="utf-8"))
    assert abs(noted[kit.OLD_MODULE] - time.time()) < 300
    store.write_text(json.dumps({kit.OLD_MODULE: LEFT_AT}), encoding="utf-8")

    page = utc_page(ui_contexts, shell)
    panel = kit.open_page(page)
    left_word = on_jan_1(page, LEFT_AT)
    left = kit.item(panel, "~/code/lumen-docs refuses every commit: prose-check has no module")
    expect(left.locator("[data-line=dim]")).to_have_text(
        f"{kit.OLD_MODULE} was uninstalled at {left_word} and left its piece")
    expect(left.locator("[data-line=time]")).to_have_text(f"since {left_word}")
    expect(left.locator("[data-line=fix] code")).to_have_text(
        f"moxi repo git-hooks remove {lumen} {kit.OLD_PIECE}")


def test_without_services_the_line_has_no_button(
        ui_shells, ui_contexts, hook_env, tmp_path_factory, tmp_path):
    shell = kit.own_shell(ui_shells, kit.options_without(tmp_path_factory, hook_env,
                                                         ["services"]))
    notes, _ = notes_repo(shell, tmp_path)
    assert "pushed main" in snapshot(shell, notes, "a.md")
    page = utc_page(ui_contexts, shell)
    panel = kit.open_page(page)
    auto = auto_commit(panel, notes, "notes/snapshot")
    expect(auto.locator("[data-line=doc]")).to_have_text(f" · {DOC}")
    expect(auto.locator("[data-line=state]")).to_have_text(re.compile(r"^last commit .+, pushed$"))
    expect(auto.locator("[data-action=services]")).to_have_count(0)


def test_without_notes_a_spec_that_gives_no_line_draws_none(
        ui_shells, ui_contexts, hook_env, tmp_path_factory, tmp_path):
    shell = kit.own_shell(ui_shells, kit.options_without(tmp_path_factory, hook_env, ["notes"]))
    assert kit.moxi(shell, "notes", "snapshot", check=False).returncode != 0
    atlas = kit.make_repo(shell, "code/atlas-api")
    bare = tmp_path / "atlas-remote.git"
    kit.git(shell, tmp_path, "init", "-q", "--bare", str(bare))
    kit.git(shell, atlas, "remote", "add", "origin", str(bare))
    kit.run(shell, sys.executable, "-c", SAVE, str(atlas))
    (atlas / "exports").mkdir()
    (atlas / "exports" / "march.csv").write_text("total,12\n", encoding="utf-8")
    done = kit.moxi(shell, "repo", "commit", str(atlas), "--spec", "kestrel/billing-export",
                    check=False)
    assert "pushed main" in done.stdout + done.stderr

    page = utc_page(ui_contexts, shell)
    panel = kit.open_page(page)
    auto = auto_commit(panel, atlas, "kestrel/billing-export")
    expect(auto.locator("[data-line=doc]")).to_have_count(0)
    expect(auto.locator("[data-action=services]")).to_have_count(0)
    # The state words stay on the spec's own line.
    expect(auto.locator(".line [data-line=state]")).to_have_text(
        re.compile(r"^ last commit .+, pushed$"))
    expect(auto.locator("[data-line=auto]").filter(has_text="main pushed")).to_have_text(
        re.compile(r"^main pushed [0-9a-f]{7} at .+$"))
