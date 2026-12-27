"""The committer's doctor records: each commit and push key is written on its condition,
replaced by the next, and cleared by each way its condition ends; the passes that are not
an ending leave it. The record, its ledger key and the state file go together."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

import moxi_repo
from moxi import doctor, files, paths, times
from moxi_repo import _records, api, catchup, cli, committer
from moxi_repo.run import quote_arg
from tests.conftest import POSIX_ONLY, git, problems
from tests.test_committer import AUTHOR, deny, make_remote, spec, write

pytestmark = POSIX_ONLY


@pytest.fixture(autouse=True)
def short_index_wait(monkeypatch):
    """A pass waits for git's index lock this long, not 30 s."""
    monkeypatch.setattr(catchup, "INDEX_WAIT_S", 0.2)


def doctor_records() -> dict[str, dict]:
    path = paths.Layout("repo").state_dir() / doctor.RECORDS_FILE
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def cgd(repo: Path) -> Path:
    return repo / ".git"


def commit_key(repo: Path, name: str = "demo/snap") -> str:
    return _records.commit_key(cgd(repo), name)


def push_key(repo: Path, branch: str = "main", name: str = "demo/snap") -> str:
    return _records.push_key(cgd(repo), name, branch)


def is_open(key: str) -> set[str]:
    """Which of "record" and "ledger" hold the key."""
    out = set()
    if key in doctor_records():
        out.add("record")
    if key in _records.ledger():
        out.add("ledger")
    return out


OPEN = {"record", "ledger"}


def text(key: str) -> str:
    return doctor_records()[key]["text"]


def state(repo: Path, name: str = "demo/snap") -> dict:
    return committer.read_state(cgd(repo))["specs"].get(name, {})


@pytest.fixture
def clock(monkeypatch):
    now = [time.time()]
    monkeypatch.setattr(committer, "_now", lambda: now[0])
    return now


def clock_words(at: float, now: float) -> str:
    """`at` as a record written at `now` says it: by the shown zone and clock, the time
    alone on `now`'s day, else with its day (`Nov 25 23:57`), so a test holds at any hour."""
    return times.near(at, now=now)


# -- the commit key ---------------------------------------------------------------------------

def test_a_refusal_writes_one_record_that_counts_its_passes_and_a_good_pass_clears(demo):
    repo = demo.repo()
    api.add(repo, ["demo/gate"])
    demo.act(gate="refuse")
    write(repo, "notes/a.md")
    first = moxi_repo.commit(spec(repo))
    assert first.status == "refused"
    key = commit_key(repo)
    assert is_open(key) == OPEN
    # A clock time, and no count: the spec's state counts the passes.
    since = clock_words(state(repo)["refused_since"], state(repo)["refused_since"])
    assert text(key).splitlines()[0].endswith(f"(refused since {since})"), text(key)
    assert state(repo)["refused_passes"] == 1
    assert "gate says no" in text(key)
    assert doctor_records()[key]["fix"].endswith(
        f"moxi repo specs remove {quote_arg(repo)} demo/snap")
    moxi_repo.commit(spec(repo))
    mine = [k for k in doctor_records() if "::spec::demo/snap::" in k]
    assert mine == [key] and "pass" not in text(key).splitlines()[0]
    assert state(repo)["refused_passes"] == 2
    since = state(repo)["refused_since"]
    demo.act(gate="ok")
    assert moxi_repo.commit(spec(repo)).status == "committed"
    assert is_open(key) == set()
    assert "refused_since" not in state(repo) and since


def test_throttled_busy_and_index_busy_passes_leave_the_record(demo):
    repo = demo.repo()
    write(repo, "notes/a.md")
    assert moxi_repo.commit(spec(repo)).status == "committed"
    api.add(repo, ["demo/gate"])
    demo.act(gate="refuse")
    write(repo, "notes/b.md")
    assert moxi_repo.commit(spec(repo)).status == "refused"
    key = commit_key(repo)
    assert is_open(key) == OPEN
    demo.act(gate="ok")
    assert moxi_repo.commit(spec(repo, min_interval_s=3600)).status == "throttled"
    assert is_open(key) == OPEN
    with files.lock(cgd(repo) / "moxi-repo" / "lock"):
        assert moxi_repo.commit(spec(repo)).status == "busy"
    assert is_open(key) == OPEN
    (cgd(repo) / "index.lock").write_text("", encoding="utf-8")
    try:
        assert moxi_repo.commit(spec(repo)).status == "index-busy"
    finally:
        (cgd(repo) / "index.lock").unlink()
    assert is_open(key) == OPEN and "(refused since " in text(key)
    assert moxi_repo.commit(spec(repo)).status == "committed"
    assert is_open(key) == set()


def test_a_drop_an_unjudged_path_and_hook_lines_each_write_the_record(demo, monkeypatch):
    repo = demo.repo()
    key = commit_key(repo)
    write(repo, "notes/a.md")
    write(repo, "notes/key.txt")
    dropped = moxi_repo.commit(spec(repo, prepare=lambda ctx: moxi_repo.Prepared(
        drop=[("notes/key.txt", "a token")])))
    assert dropped.status == "committed"
    assert "notes/key.txt (dropped: a token)" in text(key)
    write(repo, "notes/b.md")
    assert moxi_repo.commit(spec(repo)).status == "committed"
    assert is_open(key) == set()
    # A post-commit notice on a background pass: committed, and the line is in the record.
    api.add(repo, ["demo/watch"])
    demo.act(watch="notice")
    write(repo, "notes/c.md")
    noticed = moxi_repo.commit(spec(repo))
    assert noticed.status == "committed" and noticed.hook_lines
    assert "watch noticed something" in text(key)
    demo.act(watch="ok")
    # A piece that stages on a committer commit: the path is named unjudged.
    api.add(repo, ["demo/gate"])
    demo.act(gate="stage")
    write(repo, "notes/d.md")
    staged = moxi_repo.commit(spec(repo))
    assert staged.unjudged == ("staged-by-piece.txt",)
    assert "committed unjudged 1: staged-by-piece.txt" in text(key)


def test_git_index_lock_held_five_passes_in_a_row_is_recorded(demo):
    repo = demo.repo()
    key = commit_key(repo)
    write(repo, "notes/a.md")
    lock = cgd(repo) / "index.lock"
    lock.write_text("", encoding="utf-8")
    try:
        for n in range(committer.STALE_INDEX_PASSES - 1):
            assert moxi_repo.commit(spec(repo)).status == "index-busy"
        assert is_open(key) == set()
        assert moxi_repo.commit(spec(repo)).status == "index-busy"
        assert is_open(key) == OPEN and "index.lock" in text(key)
        assert str(lock) in doctor_records()[key]["fix"]
    finally:
        lock.unlink()
    assert moxi_repo.commit(spec(repo)).status == "committed"
    assert is_open(key) == set() and "index_busy_passes" not in state(repo)


def test_stale_lock_and_index_behind_texts_keep_their_sentences(demo):
    """A stale index lock and an index left behind take the sentences for those texts.

    The texts come from the committer's own builder. A pass result's line, which puts a
    space after the spec name, still takes its sentence. A record stored without a
    problem sentence still opens."""
    repo = demo.repo()
    where = committer._where(repo)
    name = "demo/snap"
    key = _records.commit_key(where.cgd, name)

    stale_pass = committer._Pass(name, where)
    stale_pass.end("index-busy")
    stale = committer._commit_text(
        stale_pass, {"index_busy_passes": committer.STALE_INDEX_PASSES}, stale=True)

    behind_pass = committer._Pass(name, where)
    behind_pass.end("committed")
    behind_pass.sha = "abcdef1234567890"
    behind_pass.files = ["notes/a.md"]
    behind_pass.owed = "git's index lock was held"
    behind_pass.hook_lines = ["index still owed"]
    behind = committer._commit_text(behind_pass, {}, stale=False)

    refused_pass = committer._Pass(name, where)
    refused_pass.end("refused", "the hook stopped it")
    refused = committer._commit_text(refused_pass, {}, stale=False)

    def leave(text: str) -> str:
        _records.open_record(key, cgd=where.cgd, kind="commit",
                             subject={"spec": name}, text=text)
        return doctor_records()[key]["problem"]

    assert leave(stale) == ("A Git index lock has held up the automatic committer "
                            "for several passes")
    assert leave(behind) == "The automatic commit landed but the Git index has yet to catch up"
    assert leave(refused) == "A Git hook or preparation step stopped the automatic commit"
    [row] = problems(f"record {key}")
    assert row.problem == "A Git hook or preparation step stopped the automatic commit"

    path = paths.Layout("repo").state_dir() / doctor.RECORDS_FILE
    held = doctor_records()
    held[key].pop("problem")
    path.write_text(json.dumps(held), encoding="utf-8")
    [opened] = _records.open_of(where.cgd)
    assert (opened["key"], opened["text"]) == (key, refused)
    assert opened["fix"] == doctor_records()[key]["fix"]


PREPARE = "demo_pieces.committing:prepare"


def listed(repo: Path, name: str = "demo/snap") -> dict:
    return {item["name"]: item for item in committer.listing(repo)}[name]


def runs_of(repo: Path) -> dict:
    item = listed(repo)
    return {key: item[key] for key in ("refused_since", "refused_passes", "error_since",
                                       "error_passes")}


def test_an_error_lasts_through_passes_that_arent_conclusive_and_ends_on_one_that_is(
        demo, monkeypatch, clock):
    repo = demo.repo()
    write(repo, "notes/a.md")
    assert moxi_repo.commit(spec(repo)).status == "committed"
    start = clock[0]
    write(repo, "notes/b.md")
    monkeypatch.setenv("DEMO_PREPARE", "raise")
    assert moxi_repo.commit(spec(repo, prepare=PREPARE)).status == "error"
    clock[0] += 60
    assert moxi_repo.commit(spec(repo, prepare=PREPARE)).status == "error"
    assert runs_of(repo) == {"refused_since": None, "refused_passes": None,
                             "error_since": start, "error_passes": 2}
    monkeypatch.delenv("DEMO_PREPARE")
    clock[0] += 60
    assert moxi_repo.commit(spec(repo, min_interval_s=3600)).status == "throttled"
    assert listed(repo)["last"]["status"] == "throttled"
    assert runs_of(repo)["error_since"] == start and runs_of(repo)["error_passes"] == 2
    assert moxi_repo.commit(spec(repo)).status == "committed"
    assert runs_of(repo) == dict.fromkeys(runs_of(repo))
    assert "error_since" not in state(repo) and "error_passes" not in state(repo)


def test_a_clean_pass_ends_an_error(demo):
    repo = demo.repo()
    assert moxi_repo.commit(spec(repo, paths=tuple(f"p{i}" for i in range(70)))
                            ).status == "error"
    assert runs_of(repo)["error_passes"] == 1
    assert moxi_repo.commit(spec(repo)).status == "clean"
    assert runs_of(repo)["error_since"] is None


def test_a_refusal_and_an_error_each_end_the_other(demo, monkeypatch, clock):
    repo = demo.repo()
    write(repo, "notes/a.md")
    monkeypatch.setenv("DEMO_PREPARE", "refuse")
    assert moxi_repo.commit(spec(repo, prepare=PREPARE)).status == "refused"
    assert runs_of(repo) == {"refused_since": clock[0], "refused_passes": 1,
                             "error_since": None, "error_passes": None}
    clock[0] += 60
    monkeypatch.setenv("DEMO_PREPARE", "raise")
    assert moxi_repo.commit(spec(repo, prepare=PREPARE)).status == "error"
    assert runs_of(repo) == {"refused_since": None, "refused_passes": None,
                             "error_since": clock[0], "error_passes": 1}
    clock[0] += 60
    monkeypatch.setenv("DEMO_PREPARE", "refuse")
    assert moxi_repo.commit(spec(repo, prepare=PREPARE)).status == "refused"
    assert runs_of(repo) == {"refused_since": clock[0], "refused_passes": 1,
                             "error_since": None, "error_passes": None}


def test_the_listing_carries_the_index_busy_run_and_turns_stale_at_the_committers_count(
        demo, clock):
    repo = demo.repo()
    write(repo, "notes/a.md")
    start = clock[0]
    lock = cgd(repo) / "index.lock"
    lock.write_text("", encoding="utf-8")
    try:
        for n in range(1, committer.STALE_INDEX_PASSES + 1):
            last = clock[0]
            assert moxi_repo.commit(spec(repo)).status == "index-busy"
            item = listed(repo)
            assert (item["index_busy_since"], item["index_busy_passes"]) == (start, n)
            assert item["index_stale"] is (n == committer.STALE_INDEX_PASSES)
            clock[0] += 60
        # The stale lock's record, written at the last pass, says when in a clock time.
        held = text(commit_key(repo))
        assert held.endswith(f"in a row, since {clock_words(start, last)}")
    finally:
        lock.unlink()
    assert moxi_repo.commit(spec(repo)).status == "committed"
    item = listed(repo)
    assert (item["index_busy_since"], item["index_busy_passes"], item["index_stale"]) == (
        None, None, False)


def test_an_error_before_the_lock_has_no_key_and_a_bad_spec_in_a_repo_has_one(demo, tmp_path):
    plain = tmp_path / "not-a-repo"
    plain.mkdir()
    result = moxi_repo.commit(spec(plain))
    assert result.status == "error" and "not in a git work tree" in result.detail
    assert _records.ledger() == {} and doctor_records() == {}
    repo = demo.repo()
    bad = moxi_repo.commit(spec(repo, paths=tuple(f"p{i}" for i in range(70))))
    assert bad.status == "error"
    assert is_open(commit_key(repo)) == OPEN and "70 paths" in text(commit_key(repo))
    good = moxi_repo.commit(spec(repo))
    assert good.status == "clean" and is_open(commit_key(repo)) == set()


def test_an_unreadable_saved_spec_errors_with_a_record(demo):
    repo = demo.repo()
    moxi_repo.save_spec(spec(repo))
    git(repo, "config", "moxi-repo.spec.demo/snap.author", "nobody")
    result = moxi_repo.commit_saved(repo, "demo/snap")
    assert result.status == "error" and "author" in result.detail
    assert is_open(commit_key(repo)) == OPEN
    missing = moxi_repo.commit_saved(repo, "demo/none")
    assert missing.status == "error" and is_open(commit_key(repo, "demo/none")) == set()


def test_remove_spec_forgets_its_section_state_and_records(demo, clock, capsys):
    repo = demo.repo()
    bare = make_remote(demo, repo)
    deny(bare, enabled=True)
    s = spec(repo, push="origin")
    moxi_repo.save_spec(s)
    api.add(repo, ["demo/gate"])
    demo.act(gate="refuse")
    write(repo, "notes/a.md")
    assert moxi_repo.commit_saved(repo, "demo/snap").status == "refused"
    demo.act(gate="ok")
    clock[0] += 1
    assert moxi_repo.commit_saved(repo, "demo/snap").status == "committed"
    demo.act(gate="refuse")
    write(repo, "notes/b.md")
    assert moxi_repo.commit_saved(repo, "demo/snap").status == "refused"
    assert is_open(commit_key(repo)) == OPEN and is_open(push_key(repo)) == OPEN
    assert cli.main(["specs", "remove", str(repo), "demo/snap"]) == 0
    assert is_open(commit_key(repo)) == set() and is_open(push_key(repo)) == set()
    assert state(repo) == {} and committer.saved_names(cgd(repo)) == []
    assert cli.main(["specs", "remove", str(repo), "demo/snap"]) == 2
    capsys.readouterr()


# -- the push key -----------------------------------------------------------------------------

def failed_push(demo, repo: Path, clock, *, branch: str = "main"):
    """A commit on `branch` whose push fails; returns the remote."""
    bare = demo.tmp / f"{repo.name}-remote.git"
    if not bare.exists():
        make_remote(demo, repo)
    deny(bare, enabled=True)
    write(repo, f"notes/{branch}-{clock[0]}.md")
    result = moxi_repo.commit(spec(repo, push="origin"))
    assert result.status == "committed" and result.push_error, result
    assert is_open(push_key(repo, branch)) == OPEN
    return bare


def test_a_push_record_is_replaced_by_the_next_failure_and_cleared_by_a_push(demo, clock):
    repo = demo.repo()
    bare = failed_push(demo, repo, clock)
    key = push_key(repo)
    assert "remote says no" in text(key)
    clock[0] += 400
    again = moxi_repo.commit(spec(repo, push="origin"))
    assert again.push_error and is_open(key) == OPEN
    assert [k for k in doctor_records() if "::push::" in k] == [key]
    deny(bare, enabled=False)
    clock[0] += 400
    assert moxi_repo.commit(spec(repo, push="origin")).pushed == ("main",)
    assert is_open(key) == set() and state(repo)["push"] == {}


def test_a_branch_no_longer_ahead_clears_its_push_record(demo, clock):
    repo = demo.repo()
    bare = failed_push(demo, repo, clock)
    deny(bare, enabled=False)
    git(repo, "push", "-q", "origin", "main")
    result = moxi_repo.commit(spec(repo, push="origin"))
    assert result.pushed == () and is_open(push_key(repo)) == set()


def test_push_unset_clears_its_push_record(demo, clock):
    repo = demo.repo()
    failed_push(demo, repo, clock)
    moxi_repo.commit(spec(repo))
    assert is_open(push_key(repo)) == set() and state(repo)["push"] == {}


def test_a_deleted_branch_clears_its_push_record(demo, clock):
    repo = demo.repo()
    git(repo, "switch", "-q", "-c", "a")
    failed_push(demo, repo, clock, branch="a")
    git(repo, "switch", "-q", "main")
    git(repo, "branch", "-q", "-D", "a")
    moxi_repo.commit(spec(repo, push="origin"))
    assert is_open(push_key(repo, "a")) == set()


def test_a_removed_remote_replaces_the_record_until_it_is_back(demo, clock):
    repo = demo.repo()
    bare = failed_push(demo, repo, clock)
    key = push_key(repo)
    git(repo, "remote", "remove", "origin")
    gone = moxi_repo.commit(spec(repo, push="origin"))
    assert "remote origin is not configured" in gone.push_error and gone.exit_code == 1
    assert "not configured" in text(key)
    assert "add the remote origin" in doctor_records()[key]["fix"]
    git(repo, "remote", "add", "origin", str(bare))
    deny(bare, enabled=False)
    clock[0] += 400
    back = moxi_repo.commit(spec(repo, push="origin"))
    assert back.pushed == ("main",) and is_open(key) == set()


def test_a_detached_head_is_not_an_ending(demo, clock):
    repo = demo.repo()
    failed_push(demo, repo, clock)
    git(repo, "switch", "-q", "--detach")
    clock[0] += 10
    assert moxi_repo.commit(spec(repo, push="origin")).detached
    assert is_open(push_key(repo)) == OPEN
    clock[0] += 400
    retried = moxi_repo.commit(spec(repo, push="origin"))
    assert retried.push_error and is_open(push_key(repo)) == OPEN



def test_a_remote_with_no_tracking_ref_is_pushed_once_per_new_commit(demo, clock):
    repo = demo.repo()
    bare = demo.tmp / "push-only.git"
    git(demo.tmp, "init", "-q", "--bare", str(bare))
    # A push-only remote: a url and no fetch refspec, so no remote-tracking ref is kept.
    git(repo, "config", "remote.backup.url", str(bare))
    write(repo, "notes/a.md")
    s = spec(repo, push="backup", min_interval_s=3600)
    first = moxi_repo.commit(s)
    assert first.status == "committed" and first.pushed == ("main",)
    assert state(repo)["pushed_sha"] == {"main": first.sha}
    clock[0] += 10
    again = moxi_repo.commit(s)
    assert again.status == "throttled" and again.pushed == ()
    write(repo, "notes/b.md")
    git(repo, "add", "notes/b.md")
    git(repo, "commit", "-q", "-m", "by hand")
    clock[0] += 10
    moved = moxi_repo.commit(s)
    assert moved.status == "throttled" and moved.pushed == ("main",)
    tip = git(repo, "rev-parse", "HEAD").stdout.strip()
    assert git(bare, "rev-parse", "main").stdout.strip() == tip
    assert state(repo)["pushed_sha"] == {"main": tip}


def test_lines_a_push_prints_on_a_throttled_pass_reach_the_commit_record(demo, clock):
    repo = demo.repo()
    bare = make_remote(demo, repo)
    api.add(repo, ["demo/push-check"])
    demo.act(push_check="print")
    deny(bare, enabled=True)
    write(repo, "notes/a.md")
    s = spec(repo, push="origin", min_interval_s=3600)
    assert moxi_repo.commit(s).push_error
    key = commit_key(repo)
    assert is_open(key) == set()
    deny(bare, enabled=False)
    clock[0] += 400
    late = moxi_repo.commit(s)
    assert late.status == "throttled" and late.pushed == ("main",)
    assert "push-check printed this" in late.hook_lines
    assert is_open(key) == OPEN and "push-check printed this" in text(key)
    # A quiet throttled pass leaves it; the next quiet conclusive pass clears it.
    clock[0] += 10
    assert moxi_repo.commit(s).status == "throttled" and is_open(key) == OPEN
    assert moxi_repo.commit(spec(repo, push="origin")).status == "clean"
    assert is_open(key) == set()


# -- the sweep's spec rows ---------------------------------------------------------------------

def test_the_sweep_clears_an_unsaved_specs_keys_once_its_state_file_is_gone(demo):
    repo = demo.repo()
    api.add(repo, ["demo/gate"])
    demo.act(gate="refuse")
    write(repo, "notes/a.md")
    moxi_repo.commit(spec(repo))
    key = commit_key(repo)
    assert _records.judge() == []
    (cgd(repo) / "moxi-repo" / "state.json").unlink()
    [found] = _records.judge()
    assert found.key == key and "neither saved nor in the repo's state file" in found.reason
    [row] = problems("ledger ")
    assert (row.name, row.state, row.fix_command) == (
        f"ledger {key}", "warn", f"moxi repo git-hooks refresh {quote_arg(repo)}")
    assert "neither saved nor in the repo's state file" in row.detail
    assert row.problem == "A missing commit spec still has an open doctor record"
    api.specs(repo)
    assert is_open(key) == set()


def test_the_sweep_clears_a_push_key_whose_saved_spec_stops_pushing_or_branch_goes(demo, clock):
    repo = demo.repo()
    moxi_repo.save_spec(spec(repo, push="origin"))
    git(repo, "switch", "-q", "-c", "a")
    failed_push(demo, repo, clock, branch="a")
    git(repo, "switch", "-q", "main")
    failed_push(demo, repo, clock, branch="main")
    git(repo, "branch", "-q", "-D", "a")
    [found] = _records.judge()
    assert (found.key, found.reason) == (push_key(repo, "a"), "its branch is gone")
    assert [r.name for r in problems("ledger ")] == [f"ledger {push_key(repo, 'a')}"]
    api.specs(repo)
    assert is_open(push_key(repo, "a")) == set() and is_open(push_key(repo)) == OPEN
    git(repo, "config", "--unset", "moxi-repo.spec.demo/snap.push")
    [found] = _records.judge()
    assert found.reason == "its saved spec no longer pushes"
    api.refresh(repo)
    assert is_open(push_key(repo)) == set()


def test_the_record_part_writes_the_state_entry_before_the_ledger_key(demo, monkeypatch):
    repo = demo.repo()
    api.add(repo, ["demo/gate"])
    demo.act(gate="refuse")
    real = _records.open_record
    seen = []

    def check(key, **kw):
        seen.append(committer.read_state(cgd(repo))["specs"].get("demo/snap", {}).get("last"))
        return real(key, **kw)

    monkeypatch.setattr(_records, "open_record", check)
    write(repo, "notes/a.md")
    moxi_repo.commit(spec(repo))
    assert seen and seen[0]["status"] == "refused"


def test_a_sweep_leaves_spec_keys_while_a_pass_holds_the_lock(demo):
    """The window between a first pass's state entry and its record can't be swept: the
    sweep judges spec keys only under the committer's lock."""
    repo = demo.repo()
    key = commit_key(repo, "demo/new")
    _records.open_record(key, cgd=cgd(repo), kind="commit", subject={"spec": "demo/new"},
                         text="a first pass, its state entry not written yet")
    took, release = threading.Event(), threading.Event()

    def hold():
        with files.lock(cgd(repo) / "moxi-repo" / "lock"):
            took.set()
            release.wait(10)

    holder = threading.Thread(target=hold)
    holder.start()
    try:
        assert took.wait(10)
        listed = api.specs(repo)
        assert listed[0]["root"] == str(repo)
        assert is_open(key) == OPEN
    finally:
        release.set()
        holder.join(10)
    api.specs(repo)
    assert is_open(key) == set()


def test_specs_lists_saved_and_unsaved_specs_with_their_last_result(demo, capsys):
    repo = demo.repo()
    moxi_repo.save_spec(spec(repo, push="origin"))
    write(repo, "notes/a.md")
    moxi_repo.commit(spec(repo, name="demo/loose", paths=("loose",)))
    moxi_repo.commit_saved(repo, "demo/snap")
    [listed] = api.specs(repo)
    by_name = {x["name"]: x for x in listed["specs"]}
    assert by_name["demo/snap"]["saved"] and by_name["demo/snap"]["spec"]["push"] == "origin"
    assert by_name["demo/snap"]["last"]["status"] == "committed"
    assert by_name["demo/snap"]["push"]["main"]["error"] == "remote origin is not configured"
    assert by_name["demo/snap"]["records"] == [push_key(repo)]
    assert not by_name["demo/loose"]["saved"]
    assert by_name["demo/loose"]["last"]["status"] == "clean"
    assert api.specs() == [listed]
    assert cli.main(["specs", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "demo/snap  saved  last: committed" in out and "demo/loose  not saved" in out
    assert cli.main(["specs", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == [dict(listed, project=None)]
    assert AUTHOR == tuple(by_name["demo/snap"]["spec"]["author"])


def test_specs_gives_each_saved_specs_last_commit_and_last_pushed_commit(demo, clock):
    repo = demo.repo()
    make_remote(demo, repo)
    moxi_repo.save_spec(spec(repo, push="origin"))
    write(repo, "notes/a.md")
    assert moxi_repo.commit_saved(repo, "demo/snap").pushed == ("main",)
    tip = git(repo, "rev-parse", "HEAD").stdout.strip()
    write(repo, "loose/b.md")
    moxi_repo.commit(spec(repo, name="demo/loose", paths=("loose",), author=("x", "x@y.z")))
    [listed] = api.specs(repo)
    by_name = {x["name"]: x for x in listed["specs"]}
    snap = by_name["demo/snap"]
    assert snap["last_commit"]["sha"] == tip
    assert abs(snap["last_commit"]["time"] - time.time()) < 120
    assert snap["pushed"] == {"main": tip} and snap["push"] == {}
    # A clean pass after it keeps both: the last commit is the author's, not the pass's.
    clock[0] += 400
    assert moxi_repo.commit_saved(repo, "demo/snap").status == "clean"
    [again] = api.specs(repo)
    snap = {x["name"]: x for x in again["specs"]}["demo/snap"]
    assert snap["last"]["sha"] is None and snap["last_commit"]["sha"] == tip
    # That pass pushed main's tip, the loose spec's commit: `pushed` is the branch's.
    assert snap["pushed"] == {"main": git(repo, "rev-parse", "HEAD").stdout.strip()} != {
        "main": tip}
    # A spec that isn't saved names no author to look for.
    loose = by_name["demo/loose"]
    assert loose["last"]["status"] == "committed" and loose["last_commit"] is None


def test_specs_without_the_sweep_writes_nothing(demo, clock):
    repo = demo.repo()
    failed_push(demo, repo, clock)
    key = push_key(repo)
    # With its state file gone and the spec not saved, the sweep would clear the record.
    (cgd(repo) / "moxi-repo" / "state.json").unlink()
    ledger = _records.ledger_path().read_bytes()
    assert api.specs(repo, sweep=False) == [{"root": str(repo), "common_dir": str(cgd(repo)),
                                             "specs": []}]
    assert is_open(key) == OPEN and _records.ledger_path().read_bytes() == ledger
    api.specs(repo)
    assert is_open(key) == set()


def test_status_lists_each_open_record_of_the_repo_with_its_text_and_fix(demo, clock):
    repo = demo.repo()
    other = demo.repo("beta-code")
    failed_push(demo, repo, clock)
    failed_push(demo, other, clock)
    [listed] = api.status(repo)
    [record] = listed["records"]
    assert record["key"] == push_key(repo)
    assert (record["kind"], record["spec"], record["branch"], record["piece"]) == (
        "push", "demo/snap", "main", None)
    assert record["text"] == text(push_key(repo)) and "remote says no" in record["text"]
    assert record["fix"] == doctor_records()[push_key(repo)]["fix"]
    assert record["at"] == doctor_records()[push_key(repo)]["at"]
    # `moxi doctor --clear` takes the record and leaves the ledger key: no record is open.
    doctor.clear("repo", push_key(repo))
    assert api.status(repo)[0]["records"] == []
    assert [r["key"] for r in api.status(other)[0]["records"]] == [push_key(other)]
