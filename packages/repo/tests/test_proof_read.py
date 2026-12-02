"""Reading commit proof from the local record and git history."""

from __future__ import annotations

import json

import pytest

from conftest import POSIX_ONLY, change, commit, git, head

from moxi_repo import api, cli, proof_record
from moxi_repo.proof_change import change_of

pytestmark = POSIX_ONLY

PIECE = "repo/commit-proof"
REPLAY = "repo/commit-proof-replay"


def _record(repo, commit_id: str, *, how: str = "line") -> None:
    proof_record.append(repo, {
        "commit": commit_id,
        "tree": git(repo, "rev-parse", f"{commit_id}^{{tree}}").stdout.strip(),
        "change": change_of(repo, commit_id),
        "how": how,
        "at": "2026-01-01T00:00:00+00:00",
    })


def _run(capsys, *argv: str) -> tuple[int, str, str]:
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def test_commits_before_the_record_and_recorded_commits_are_proved(demo):
    repo = demo.repo()
    before = head(repo)
    api.add(repo, [PIECE])
    change(repo)
    git(repo, "commit", "-q", "--no-verify", "-m", "recorded")
    recorded = head(repo)
    _record(repo, recorded)
    assert api.proof(repo, before).commits[0].how == "before the record"
    found = api.proof(repo, recorded).commits[0]
    assert found.proved and found.how == "line"


def test_unproved_fixes_distinguish_the_tip_from_an_earlier_commit(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    base = head(repo)
    for name in ("one.txt", "two.txt"):
        change(repo, name)
        git(repo, "commit", "-q", "--no-verify", "-m", name)
    found = api.proof(repo, f"{base}..HEAD")
    assert len(found.unproved) == 2
    assert "git rebase -i --rebase-merges" in found.commits[0].fix
    assert " edit" in found.commits[0].fix
    assert "moxi repo rules" in found.commits[1].fix
    assert "git commit --amend" in found.commits[1].fix


def test_clean_and_hand_resolved_merges_read_differently(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    git(repo, "checkout", "-q", "-b", "side")
    change(repo, "side.txt")
    git(repo, "commit", "-q", "--no-verify", "-m", "side")
    git(repo, "checkout", "-q", "main")
    change(repo, "main.txt")
    git(repo, "commit", "-q", "--no-verify", "-m", "main")
    git(repo, "merge", "-q", "--no-verify", "--no-ff", "-m", "clean", "side")
    assert api.proof(repo, "HEAD").commits[0].how == "merge"

    other = demo.repo("conflict")
    api.add(other, [PIECE])
    git(other, "checkout", "-q", "-b", "side")
    (other / "README.md").write_text("side\n", encoding="utf-8")
    git(other, "commit", "-q", "--no-verify", "-am", "side")
    git(other, "checkout", "-q", "main")
    (other / "README.md").write_text("main\n", encoding="utf-8")
    git(other, "commit", "-q", "--no-verify", "-am", "main")
    assert git(other, "merge", "side", check=False).returncode != 0
    (other / "README.md").write_text("both\n", encoding="utf-8")
    git(other, "add", "README.md")
    git(other, "commit", "-q", "--no-verify", "-m", "resolved")
    assert api.proof(other, "HEAD").commits[0].how == "unproved"


def test_revert_cherry_pick_and_matching_change_read_from_a_recorded_commit(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    parent = head(repo)
    change(repo)
    git(repo, "commit", "-q", "--no-verify", "-m", "original")
    original = head(repo)
    _record(repo, original)
    git(repo, "revert", "--no-edit", original)
    assert api.proof(repo, "HEAD").commits[0].how == "revert"

    git(repo, "checkout", "-q", "-b", "picked", parent)
    git(repo, "cherry-pick", "-x", original)
    picked = api.proof(repo, "HEAD").commits[0]
    assert picked.how == "replay" and picked.of == (original,)

    git(repo, "checkout", "-q", "-b", "same", parent)
    change(repo)
    git(repo, "commit", "-q", "--no-verify", "-m", "another message")
    same = api.proof(repo, "HEAD").commits[0]
    assert same.how == "replay" and same.of == (original,)


def test_a_named_original_is_read_through_its_own_proof(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    base = head(repo)
    change(repo, "original.txt")
    git(repo, "commit", "-q", "--no-verify", "-m", "original")
    original = head(repo)
    _record(repo, original)

    git(repo, "checkout", "-q", "-b", "picked", base)
    git(repo, "cherry-pick", original)
    picked = head(repo)
    git(repo, "revert", "--no-edit", picked)

    found = api.proof(repo, "HEAD").commits[0]
    assert found.how == "revert" and found.of == (picked,)


def test_cli_absence_missing_support_json_and_bad_ranges(demo, capsys):
    repo = demo.repo()
    code, out, err = _run(capsys, "proof", "HEAD", str(repo))
    assert (code, out, err) == (0, "no commit proof here\n", "")
    api.add(repo, [PIECE])
    git(repo, "config", "--local", "--remove-section",
        f"moxi-repo.piece.{REPLAY}")
    code, out, _ = _run(capsys, "proof", "HEAD", str(repo))
    assert code == 1 and REPLAY in out and f"git-hooks add {repo} {PIECE}" in out
    code, out, _ = _run(capsys, "proof", "HEAD", str(repo), "--json")
    assert code == 1 and json.loads(out)["problem"]
    code, _, err = _run(capsys, "proof", "not-a-revision", str(repo))
    assert code == 2 and "not-a-revision" in err


def test_empty_range_is_a_usage_error(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    with pytest.raises(api.Usage, match="not empty"):
        api.proof(repo, "")
