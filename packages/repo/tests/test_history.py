"""The git hooks' history: one record per piece that refused or broke, kept in the git
folder with only what the piece handed over, and the hook's answer the same whatever
happens to the record."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_repo import _history, api, pieces, run
from moxi_repo import install as repo_install
from tests.conftest import POSIX_ONLY, change, commit, git

PLANT = "PLANTED-9d1c"
NOT_KEPT = "repo: this couldn't be kept in the repo's history"
OTHER = f"{NOT_KEPT} (the git folder belongs to another account)"
NOT_ROOT = pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0,
                              reason="root writes a read-only folder")


def common(repo: Path) -> Path:
    return Path(git(repo, "rev-parse", "--path-format=absolute",
                    "--git-common-dir").stdout.strip())


def history_dir_of(repo: Path) -> Path:
    return _history.history_dir(common(repo))


def kept(repo: Path) -> list[dict]:
    out = []
    for day in _history.days(common(repo)):
        out += _history.read_day(common(repo), day)[0]
    return out


def history_bytes(repo: Path) -> bytes:
    found = history_dir_of(repo)
    if not found.exists():
        return b""
    return b"".join(path.read_bytes() for path in sorted(found.rglob("*")) if path.is_file())


def without_kept_line(stderr: str) -> list[str]:
    return [line for line in stderr.splitlines() if not line.startswith(NOT_KEPT)]


# -- what a record holds --------------------------------------------------------------------

@POSIX_ONLY
def test_a_refusal_and_a_break_keep_only_what_the_pieces_handed_over(demo):
    repo = demo.repo()
    api.add(repo, ["demo/gate", "demo/lint"])
    api.add(repo, ["repo/commit-rules"], sets=["tag-pattern=ATL-[0-9]+"])
    git(repo, "checkout", "-q", "-b", PLANT)
    change(repo, "fixtures/data.json", f'{{"token": "{PLANT}"}}\n')
    message = f"ATL-212 {PLANT}\n\nthe body says {PLANT}\n\nReviewed-by: {PLANT}\n"
    env = {"MOXI_REPO_COMMITTER": PLANT}
    demo.act(gate="refuse", lint="raise", say=f" {PLANT}", reason="named",
             file="fixtures/data.json", line="fixtures/data.json is named as refused")
    done = commit(repo, message=message, env=env)
    assert done.returncode != 0 and PLANT in done.stderr
    demo.act(gate="ok", lint="ok")
    done = commit(repo, message=message, env=env)
    assert done.returncode != 0 and 'no tags: line 1 has "ATL-212"' in done.stderr

    assert PLANT.encode() not in history_bytes(repo)
    records = kept(repo)
    assert [(r["piece"], r["ended"]) for r in records] == [
        ("demo/gate", "refused"), ("demo/lint", "broke"), ("repo/commit-rules", "refused")]
    gate, lint, rules = records
    assert {k: v for k, v in gate.items() if k != "at"} == {
        "event": "pre-commit", "piece": "demo/gate", "ended": "refused", "reason": "named",
        "file": "fixtures/data.json", "line": "fixtures/data.json is named as refused"}
    assert {k: v for k, v in lint.items() if k != "at"} == {
        "event": "pre-commit", "piece": "demo/lint", "ended": "broke", "error": "ValueError"}
    assert rules["reason"] == "tag"
    assert rules["line"] == 'no tags: line 1 has "ATL-212"; say it in plain words'
    assert all(isinstance(r["at"], float) for r in records)


@POSIX_ONLY
def test_a_handed_over_line_is_kept_as_one_clean_line_cut_at_200(demo):
    repo = demo.repo()
    api.add(repo, ["demo/gate"])
    change(repo)
    demo.act(gate="refuse", line="first\tpart\x1b[31m " + "x" * 300 + "\nsecond line")
    assert commit(repo).returncode != 0
    (record,) = kept(repo)
    assert record["line"] == ("firstpart[31m " + "x" * 300)[:200]
    assert _history.clean_line("a\r\nb") == "a"
    assert _history.clean_line("\x00\x07") is None
    assert _history.clean_line(None) is None


@POSIX_ONLY
@pytest.mark.parametrize("given", [
    {"reason": "undeclared"},
    {"file": "not-in-the-index.txt"},
    {"file": "a" * 600},
    {"file": "note.md\nsecond"},
])
def test_what_fails_its_check_is_dropped_and_the_record_kept(demo, given):
    repo = demo.repo()
    api.add(repo, ["demo/gate"])
    change(repo)
    demo.act(gate="refuse", **given)
    assert commit(repo).returncode != 0
    (record,) = kept(repo)
    assert record["piece"] == "demo/gate" and record["ended"] == "refused"
    assert "reason" not in record and "file" not in record


@POSIX_ONLY
def test_a_file_name_is_kept_only_when_the_hooks_index_holds_exactly_it(demo, monkeypatch):
    repo = demo.repo()
    change(repo, "dir/a b.md")
    monkeypatch.chdir(repo)
    where = run.Where()
    assert run._known_file(where, "dir/a b.md") == "dir/a b.md"
    assert run._known_file(where, "dir/*.md") is None
    assert run._known_file(where, "dir") is None
    assert run._known_file(where, "bad\udcffname") is None
    assert run._known_file(where, "") is None


@POSIX_ONLY
def test_every_way_a_piece_breaks_is_one_broke_record(demo, monkeypatch):
    repo = demo.repo()
    api.add(repo, ["demo/gate", "demo/watch"])
    change(repo)
    demo.act(gate="raise")
    assert commit(repo).returncode != 0
    demo.act(gate="none")
    assert commit(repo).returncode != 0
    demo.act(gate="ok", watch="record")
    assert commit(repo).returncode == 0
    demo.act(watch="notice")
    change(repo, "other.md")
    assert commit(repo).returncode == 0
    assert [(r["piece"], r["ended"], r.get("error")) for r in kept(repo)] == [
        ("demo/gate", "broke", "ValueError"), ("demo/gate", "broke", None),
        ("demo/watch", "broke", None)]


@POSIX_ONLY
def test_an_auto_commit_keeps_the_spec_name_only_in_its_shape(demo):
    repo = demo.repo()
    api.add(repo, ["demo/gate"])
    change(repo)
    demo.act(gate="refuse")
    assert commit(repo, env={"MOXI_REPO_COMMITTER": "notes/snapshot"}).returncode != 0
    assert commit(repo, env={"MOXI_REPO_COMMITTER": "Not A Spec!"}).returncode != 0
    assert [r.get("committer") for r in kept(repo)] == ["notes/snapshot", None]


def test_a_reason_is_declared_in_a_setting_names_shape_with_one_short_sentence():
    base = {"event": "pre-commit", "target": "pkg.mod:fn", "fail": "closed"}
    good = pieces.check("demo.x", {**base, "reasons": {"secret": "a file holds a secret"}})
    assert good.reasons == {"secret": "a file holds a secret"}
    assert good.as_dict()["reasons"] == {"secret": "a file holds a secret"}
    for reasons, word in ((["secret"], "reasons is not a table"),
                          ({"Secret": "x"}, "reason 'Secret'"),
                          ({"two words": "x"}, "reason 'two words'"),
                          ({"secret": "two\nlines"}, "reason 'secret'"),
                          ({"secret": "x" * 121}, "reason 'secret'"),
                          ({"secret": ""}, "reason 'secret'"),
                          ({"secret": 3}, "reason 'secret'")):
        with pytest.raises(pieces.DeclarationError) as caught:
            pieces.check("demo.x", {**base, "reasons": reasons})
        assert word in caught.value.reason


def test_a_refusal_holds_its_three_keywords_apart_from_its_lines():
    out = pieces.Outcome.refuse("one", "two", reason="r", file="f", history_line="l")
    assert out.lines == ("one", "two")
    assert (out.reason, out.file, out.history_line) == ("r", "f", "l")
    assert out != pieces.Outcome.refuse("one", "two")
    assert pieces.Outcome.refuse("one").reason is None


# -- the answer stays -----------------------------------------------------------------------

@pytest.mark.parametrize("bad", ["line", "reason", "piece", "append", "prepare"])
def test_bad_history_from_one_piece_does_not_stop_the_next(tmp_path, monkeypatch, bad):
    from moxi import files, modules

    middle_id = "demo/midd\udcffle" if bad == "piece" else "demo/middle"
    bad_text = "bad\udcfftext"
    reason = bad_text if bad == "reason" else "named"
    middle = pieces.Outcome.refuse(
        "middle", reason=reason, file=bad_text,
        history_line=bad_text if bad == "line" else "café")
    first = pieces.Outcome.refuse("first", history_line="first line")
    last = pieces.Outcome.refuse("last", history_line="last line")
    outcomes = {"first": first, "middle": middle, "last": last}
    registrations = {
        "demo/first": {"target": ["first"], "order": ["10"], "event": ["pre-commit"]},
        middle_id: {"target": ["middle"], "order": ["20"], "event": ["pre-commit"]},
        "demo/last": {"target": ["last"], "order": ["30"], "event": ["pre-commit"]},
    }
    where = SimpleNamespace(common_dir=tmp_path, root=tmp_path)
    monkeypatch.setattr(run.Where, "load", lambda self: where)
    monkeypatch.setattr(run, "read_registrations", lambda: registrations)
    monkeypatch.setattr(run, "_call", lambda target, *_: (outcomes[target], None, None))
    said = []
    monkeypatch.setattr(run, "say", said.append)

    def extensions(*args, **kwargs):
        if bad == "prepare":
            raise LookupError("declaration lookup failed")
        return [SimpleNamespace(name=middle_id.replace("/", "."),
                                load=lambda: {"reasons": {reason: "a file was named"}})]

    append_record = files.append_record

    def append(path, record, **kwargs):
        if bad == "append" and record["piece"] == middle_id:
            raise OSError("append failed")
        append_record(path, record, **kwargs)

    monkeypatch.setattr(modules, "extensions", extensions)
    monkeypatch.setattr(files, "append_record", append)

    assert run.main(["pre-commit"]) == run.REFUSED
    assert said[:3] == ["pre-commit refused by demo/first: first",
                        f"pre-commit refused by {middle_id}: middle",
                        "pre-commit refused by demo/last: last"]
    (day,) = _history.days(tmp_path)
    records, _ = _history.read_day(tmp_path, day)
    projected = [(item["piece"], item.get("reason"), item.get("line")) for item in records]
    expected = [("demo/first", None, "first line"), ("demo/last", None, "last line")]
    if bad == "line":
        expected.insert(1, (middle_id, "named", None))
    elif bad == "reason":
        expected.insert(1, (middle_id, None, "café"))
    assert projected == expected
    assert all("file" not in item for item in records)
    why = {"piece": "UnicodeEncodeError", "append": "OSError", "prepare": "LookupError"}
    assert said[3:] == ([run.NOT_KEPT.format(why=why[bad])] if bad in why else [])


@POSIX_ONLY
@NOT_ROOT
@pytest.mark.parametrize("spoil", ["read-only", "a-file", "day-file"])
def test_the_answer_is_the_same_when_the_record_cannot_be_written(demo, spoil):
    repo = demo.repo()
    api.add(repo, ["demo/gate"])
    change(repo)
    demo.act(gate="refuse")
    first = commit(repo)
    assert first.returncode == 1 and len(kept(repo)) == 1
    history = history_dir_of(repo)
    if spoil == "read-only":
        history.chmod(0o500)
        for path in history.iterdir():
            path.chmod(0o400)
    elif spoil == "a-file":
        for path in history.iterdir():
            path.unlink()
        history.rmdir()
        history.write_text("not a folder\n", encoding="utf-8")
    else:
        for path in history.iterdir():
            path.chmod(0o000)
    try:
        again = commit(repo)
    finally:
        if history.is_dir():
            history.chmod(0o700)
            for path in history.iterdir():
                path.chmod(0o600)
    assert again.returncode == first.returncode
    assert f"{NOT_KEPT} (PermissionError)" in again.stderr or (
        f"{NOT_KEPT} (" in again.stderr and spoil == "a-file")
    assert without_kept_line(again.stderr) == without_kept_line(first.stderr)
    assert again.stderr.count(NOT_KEPT) == 1


@POSIX_ONLY
def test_the_answer_is_the_same_when_the_append_raises(demo, monkeypatch, capsys):
    from moxi import files

    repo = demo.repo()
    api.add(repo, ["demo/gate"])
    change(repo)
    demo.act(gate="refuse")
    monkeypatch.chdir(repo)
    assert run.main(["pre-commit"]) == run.REFUSED
    first = capsys.readouterr().err

    def raising(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(files, "append_record", raising)
    assert run.main(["pre-commit"]) == run.REFUSED
    again = capsys.readouterr().err
    assert f"{NOT_KEPT} (OSError)" in again
    assert without_kept_line(again) == without_kept_line(first)
    assert len(kept(repo)) == 1


@POSIX_ONLY
def test_ctrl_c_while_the_record_is_kept_ends_the_run(demo, monkeypatch):
    from moxi import files

    repo = demo.repo()
    api.add(repo, ["demo/gate"])
    change(repo)
    demo.act(gate="refuse")
    monkeypatch.chdir(repo)

    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(files, "append_record", interrupted)
    with pytest.raises(KeyboardInterrupt):
        run.main(["pre-commit"])


# -- whose history --------------------------------------------------------------------------

def _snapshot(repo: Path) -> dict:
    own = common(repo) / "moxi-repo"
    return {str(p.relative_to(own)): (p.read_bytes() if p.is_file() else None,
                                      p.stat().st_mtime_ns)
            for p in sorted(own.rglob("*"))}


@POSIX_ONLY
@pytest.mark.parametrize("before", ["none", "one"])
def test_an_account_that_doesnt_own_the_git_dir_keeps_nothing_there(
        demo, monkeypatch, capsys, before):
    repo = demo.repo()
    api.add(repo, ["demo/gate"])
    change(repo)
    demo.act(gate="refuse")
    if before == "one":
        assert commit(repo).returncode == 1
    monkeypatch.chdir(repo)
    assert run.main(["pre-commit"]) == run.REFUSED
    owner_err = capsys.readouterr().err
    snap = _snapshot(repo)
    if before == "none":
        for path in history_dir_of(repo).iterdir():
            path.unlink()
        history_dir_of(repo).rmdir()
        snap = _snapshot(repo)
    me = os.geteuid()
    monkeypatch.setattr(os, "geteuid", lambda: me + 1)
    assert run.main(["pre-commit"]) == run.REFUSED
    other_err = capsys.readouterr().err
    assert OTHER in other_err
    assert without_kept_line(other_err) == without_kept_line(owner_err)
    assert _snapshot(repo) == snap
    assert history_dir_of(repo).exists() == (before == "one")
    with pytest.raises(_history.OtherOwner):
        _history.keep(common(repo), [{"at": 1}])
    assert _snapshot(repo) == snap

    # The owner's next refusal that day is kept as usual.
    monkeypatch.setattr(os, "geteuid", lambda: me)
    count = len(kept(repo))
    assert commit(repo).returncode == 1
    assert len(kept(repo)) == count + 1
    api.remove(repo)
    assert not (common(repo) / "moxi-repo").exists()


@POSIX_ONLY
def test_the_history_and_its_files_are_the_accounts_alone(demo):
    repo = demo.repo()
    api.add(repo, ["demo/gate"])
    change(repo)
    demo.act(gate="refuse")
    assert commit(repo).returncode == 1
    assert history_dir_of(repo).stat().st_mode & 0o777 == 0o700
    for path in history_dir_of(repo).iterdir():
        assert path.stat().st_mode & 0o777 == 0o600


# -- several writers, a torn line -----------------------------------------------------------

@POSIX_ONLY
def test_eight_runs_at_once_leave_eight_whole_records(demo):
    repo = demo.repo()
    api.add(repo, ["demo/gate"])
    change(repo)
    env = {**os.environ, "DEMO_GATE": "refuse"}
    python = str(demo.hook_env["python"])
    procs = [subprocess.Popen([python, "-I", "-m", "moxi_repo.run", "pre-commit"], cwd=repo,
                              env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
             for _ in range(8)]
    assert [p.wait(timeout=60) for p in procs] == [3] * 8
    records = kept(repo)
    assert len(records) == 8 and {r["piece"] for r in records} == {"demo/gate"}
    (day_file,) = history_dir_of(repo).iterdir()
    lines = day_file.read_bytes().split(b"\n")
    assert lines[-1] == b"" and all(json.loads(line) for line in lines[:-1])


def test_a_torn_line_is_skipped_and_takes_the_next_with_it(tmp_path):
    now = time.time()
    _history.keep(tmp_path, [_history.record(at=now, event="pre-commit", piece="a/b",
                                             ended="refused")], now=now)
    (day_file,) = _history.history_dir(tmp_path).iterdir()
    with open(day_file, "ab") as fh:
        fh.write(b'{"at": 1, "pie')
    for piece in ("c/d", "e/f"):
        _history.keep(tmp_path, [_history.record(at=now, event="pre-commit", piece=piece,
                                                 ended="broke")], now=now)
    assert [r["piece"] for r in _history.read_day(tmp_path, _history.day_of(now))[0]] == [
        "a/b", "e/f"]


# -- where it lives -------------------------------------------------------------------------

@POSIX_ONLY
def test_a_linked_worktree_and_a_symbolic_link_reach_one_history_that_moves(demo):
    repo = demo.repo()
    api.add(repo, ["demo/gate"])
    demo.act(gate="refuse")
    change(repo)
    assert commit(repo).returncode == 1
    linked = demo.tmp / "linked"
    git(repo, "worktree", "add", "-q", str(linked))
    change(linked)
    assert commit(linked).returncode == 1
    alias = demo.tmp / "alias"
    alias.symlink_to(repo)
    change(alias, "via-alias.md")
    assert commit(alias).returncode == 1
    assert len(kept(repo)) == 3 and kept(linked) == kept(repo)
    moved = demo.tmp / "moved"
    git(repo, "worktree", "remove", "--force", str(linked))
    repo.rename(moved)
    assert len(kept(moved)) == 3


# -- thirty days, and how much --------------------------------------------------------------

DAY_S = 86400


def _day_files(base: Path, now: float, *ago: int) -> None:
    day_dir = _history.history_dir(base)
    day_dir.mkdir(parents=True, exist_ok=True)
    for days_ago in ago:
        (day_dir / f"{_history.day_of(now - days_ago * DAY_S)}.jsonl").write_text(
            '{"at": 1, "event": "pre-commit", "piece": "a/b", "ended": "refused"}\n',
            encoding="utf-8")


def test_trimming_deletes_whole_files_more_than_31_days_back(tmp_path):
    now = time.time()
    _day_files(tmp_path, now, 40, 32, 31, 1)
    gone = _history.trim(tmp_path, now=now)
    assert gone == sorted(_history.day_of(now - d * DAY_S) for d in (40, 32))
    assert _history.days(tmp_path) == sorted(_history.day_of(now - d * DAY_S)
                                             for d in (31, 1))
    (_history.history_dir(tmp_path) / "notes.txt").write_text("x", encoding="utf-8")
    assert _history.trim(tmp_path, now=now + 10 * DAY_S) == [_history.day_of(now - 31 * DAY_S)]
    assert (_history.history_dir(tmp_path) / "notes.txt").exists()


def test_the_run_that_makes_a_days_file_trims_and_the_next_one_doesnt(tmp_path):
    now = time.time()
    _day_files(tmp_path, now, 40)
    record = _history.record(at=now, event="pre-commit", piece="a/b", ended="refused")
    _day_files(tmp_path, now, 0)
    assert _history.keep(tmp_path, [record], now=now) == 1
    assert _history.day_of(now - 40 * DAY_S) in _history.days(tmp_path)
    (_history.history_dir(tmp_path) / f"{_history.day_of(now)}.jsonl").unlink()
    assert _history.keep(tmp_path, [record], now=now) == 1
    assert _history.days(tmp_path) == [_history.day_of(now)]


@POSIX_ONLY
def test_add_disable_and_refresh_trim_old_files(demo):
    repo = demo.repo()
    now = time.time()
    for act in (lambda: api.add(repo, ["demo/gate"]),
                lambda: api.disable(repo, "demo/gate"),
                lambda: api.refresh(repo)):
        _day_files(common(repo), now, 45)
        act()
        assert _history.days(common(repo)) == []


def test_a_full_days_file_takes_no_more_and_says_when_it_was_full(tmp_path):
    now = time.time()
    day = _history.day_of(now)
    path = _history.history_dir(tmp_path) / f"{day}.jsonl"
    path.parent.mkdir(parents=True)
    def line(text: str) -> str:
        return json.dumps({"at": now - 60, "event": "pre-commit", "piece": "a/b",
                           "ended": "refused", "line": text}) + "\n"

    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        while fh.tell() + 2 * len(line("x" * 100)) < _history.FULL_BYTES:
            fh.write(line("x" * 100))
        # One byte short of full.
        fh.write(line("y" * (_history.FULL_BYTES - 1 - fh.tell() - len(line("")))))
    assert path.stat().st_size == _history.FULL_BYTES - 1
    records, full_at = _history.read_day(tmp_path, day)
    assert full_at is None
    record = _history.record(at=now, event="pre-commit", piece="c/d", ended="refused")
    assert _history.keep(tmp_path, [record, record], now=now) == 1
    records, full_at = _history.read_day(tmp_path, day)
    assert full_at == round(now, 3) and records[-1]["piece"] == "c/d"
    assert _history.keep(tmp_path, [record], now=now) == 0
    assert len(_history.read_day(tmp_path, day)[0]) == len(records)


def test_a_record_goes_into_the_file_of_its_utc_day_at_the_days_edge(tmp_path):
    edge = 1_766_793_600.0  # 2025-12-27 00:00:00 UTC
    for at in (edge - 0.001, edge):
        _history.keep(tmp_path, [_history.record(at=at, event="pre-push", piece="a/b",
                                                 ended="refused")], now=at)
    assert _history.days(tmp_path) == ["2025-12-26", "2025-12-27"]
    assert [len(_history.read_day(tmp_path, d)[0]) for d in _history.days(tmp_path)] == [1, 1]


# -- uninstalling ---------------------------------------------------------------------------

@POSIX_ONLY
def test_remove_path_and_the_uninstall_take_the_history(demo, capsys):
    one, two = demo.repo("one"), demo.repo("two")
    for repo in (one, two):
        api.add(repo, ["demo/gate"])
        change(repo)
    demo.act(gate="refuse")
    for repo in (one, two):
        assert commit(repo).returncode == 1
        assert history_dir_of(repo).exists()
    api.remove(one, ["demo/gate"])
    assert history_dir_of(one).exists()
    api.remove(one)
    assert not history_dir_of(one).exists()
    assert repo_install.teardown() == 0
    assert not history_dir_of(two).exists()


# -- a run with nothing to keep -------------------------------------------------------------

@POSIX_ONLY
def test_a_run_that_refuses_and_breaks_nothing_makes_no_history(demo):
    repo = demo.repo()
    api.add(repo, ["demo/gate", "demo/watch"])
    own = common(repo) / "moxi-repo"
    before = sorted(p.name for p in own.iterdir())
    change(repo)
    demo.act(watch="notice")
    assert commit(repo).returncode == 0
    assert sorted(p.name for p in own.iterdir()) == before
    assert not history_dir_of(repo).exists()



@POSIX_ONLY
def test_commit_rules_hands_over_its_first_problem_and_counts_the_rest(demo):
    repo = demo.repo()
    api.add(repo, ["repo/commit-rules"], sets=["tag-pattern=ATL-[0-9]+"])
    git(repo, "config", "moxi-repo.piece.repo/commit-rules.tag-check-trailers", "maybe")
    change(repo)
    assert commit(repo, message="ATL-1 and ATL-2\n\nsee ATL-3\n").returncode == 1
    (record,) = kept(repo)
    assert record["reason"] == "setting"
    assert record["line"] == "tag-check-trailers 'maybe' is not true or false, and 2 more"


@POSIX_ONLY
def test_commit_proof_keeps_its_reason_and_no_line(demo):
    repo = demo.repo()
    api.add(repo, ["repo/commit-proof"])
    change(repo)
    assert commit(repo, message="no proof here").returncode == 1
    (record,) = kept(repo)
    assert record["piece"] == "repo/commit-proof" and record["reason"] == "no-line"
    assert "line" not in record and "file" not in record
