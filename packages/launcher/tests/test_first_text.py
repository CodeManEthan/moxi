"""The first-turn preparation: the commit tree a new worktree starts from, the launches
that read it, and every first-turn source."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from moxi import git, mentions

from moxi_launcher import (api, brief_text, compose, presets, queue, queue_store, rotation,
                           store, tick)
from moxi_launcher.compose import claude as claude_compose
from moxi_launcher.compose.common import Context


def test_the_disk_lookup_reads_future_tree_paths_through_the_tree_kind(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (work / "present.txt").write_text("x", encoding="utf-8")
    tree = brief_text.GitTree(
        root=work,
        files=frozenset({"future.txt", "sub/child.txt"}),
        tracked_dir_names=frozenset({"sub"}),
    )
    disk = mentions.on_disk(str(work), second=tree.kind)
    assert disk("present.txt") == "file"
    assert disk("future.txt") == "file"
    assert disk("sub/child.txt") == "file"
    assert disk("sub") == "dir"
    assert disk("missing.txt") is None


@pytest.mark.parametrize("words", [
    ["--worktree"], ["--worktree=name"], ["-w"], ["-wname"],
])
def test_each_spelling_requests_the_commit_tree(words):
    assert brief_text.opens_worktree(words)
    assert not brief_text.opens_worktree(["--worktree-ref", "main"])


def test_prepare_leaves_none_and_an_unlisted_harness_alone_without_git(
        tmp_path, monkeypatch):
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    (work_dir / "note.txt").write_text("x", encoding="utf-8")
    runs: list[tuple[str, ...]] = []

    def not_run(work, *args, timeout_s):
        runs.append(args)
        return git.Answer(("git", *args), git.NOT_RUN, None, b"", b"", timeout_s)

    monkeypatch.setattr(brief_text, "_run_git", not_run)
    text = "@note.txt\n`@note.txt`\n"
    for harness in ("claude", "grok"):
        assert brief_text.prepare(None, harness, str(work_dir),
                                  passed_words=["--worktree"]) is None
    assert brief_text.prepare(text, "codex", str(work_dir),
                              passed_words=["--worktree"]) == text
    assert runs == []
    brief_text.prepare(text, "claude", str(work_dir), passed_words=["--worktree"])
    assert runs, "the stand-in for git is the one prepare calls"


# -- git_tree and worktree launches against real repositories -------------------------

def _git(repo_dir: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo_dir), "-c", "user.name=t", "-c", "user.email=t@x", *args],
        check=True, capture_output=True,
    )


def _repo_with_origin(tmp_path: Path) -> tuple[Path, Path]:
    """Return ``(clone_dir, sub_dir)`` where ``origin/main`` is ahead of ``HEAD``."""
    seed_dir = tmp_path / "seed"
    (seed_dir / "sub").mkdir(parents=True)
    (seed_dir / "top.txt").write_text("top", encoding="utf-8")
    (seed_dir / "sub" / "in.txt").write_text("in", encoding="utf-8")
    (seed_dir / "sub" / "keep.txt").write_text("keep", encoding="utf-8")
    _git(seed_dir, "init", "-b", "main")
    _git(seed_dir, "add", ".")
    _git(seed_dir, "commit", "-m", "base")

    origin_dir = tmp_path / "origin.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(seed_dir), str(origin_dir)],
                   check=True, capture_output=True)

    clone_dir = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(origin_dir), str(clone_dir)],
                   check=True, capture_output=True)
    (clone_dir / "new.txt").write_text("new", encoding="utf-8")
    _git(clone_dir, "add", ".")
    _git(clone_dir, "commit", "-m", "ahead")
    _git(clone_dir, "push", "-q", "origin", "main")
    _git(clone_dir, "reset", "--hard", "HEAD~1")
    _git(clone_dir, "remote", "set-head", "origin", "main")
    return clone_dir, clone_dir / "sub"


def test_git_tree_matches_worktree_commit_and_work_dir_for_both_harnesses(tmp_path):
    clone_dir, sub_dir = _repo_with_origin(tmp_path)

    # 1. Claude Code starts from origin's main branch by default.
    claude_tree = brief_text.git_tree(str(clone_dir), harness="claude",
                                      passed_words=["--worktree=w1"])
    assert claude_tree is not None
    assert claude_tree.kind("new.txt") == "file"
    assert brief_text.prepare("see @new.txt", "claude", str(clone_dir),
                              passed_words=["--worktree=w1"]) == "see `@new.txt`"

    # 2. Claude Code reads from the worktree top even when launched from a subfolder.
    (clone_dir / "sub" / "in.txt").unlink()
    assert brief_text.prepare("see @top.txt and @in.txt", "claude", str(sub_dir),
                              passed_words=["--worktree=w1"]) == "see `@top.txt` and @in.txt"

    # 3. Grok uses --worktree-ref or its ref alias.
    for flag_words in (
        ["--worktree=w1", "--worktree-ref", "origin/main"],
        ["--worktree=w1", "--worktree-ref=origin/main"],
        ["--worktree=w1", "--ref", "origin/main"],
        ["--worktree=w1", "--ref=origin/main"],
    ):
        assert brief_text.prepare("see @new.txt", "grok", str(clone_dir),
                                  passed_words=flag_words) == "see `@new.txt`"

    # 4. Grok reads from the same subfolder in the worktree (full tree listed from root).
    (clone_dir / "top.txt").unlink()
    grok_sub = ["--worktree=w1", "--worktree-ref", "HEAD"]
    assert brief_text.prepare(
        "see @in.txt and @../top.txt and @top.txt", "grok", str(sub_dir),
        passed_words=grok_sub,
    ) == "see `@in.txt` and `@../top.txt` and @top.txt"

    # 5. A symlink in the launch path joins cleanly against the repo's real path.
    link_dir = tmp_path / "lnk"
    try:
        link_dir.symlink_to(clone_dir, target_is_directory=True)
    except OSError:
        pass
    else:
        assert brief_text.prepare("see @top.txt", "grok", str(link_dir),
                                  passed_words=grok_sub) == "see `@top.txt`"
        assert brief_text.prepare("see @top.txt", "claude", str(link_dir),
                                  passed_words=["--worktree=w1"]) == "see `@top.txt`"


def test_git_tree_reads_claude_base_ref_setting_and_falls_back_when_uncertain(
        tmp_path, monkeypatch):
    clone_dir, _ = _repo_with_origin(tmp_path)
    # Add a file tracked only on HEAD (deleted on disk) to distinguish HEAD from origin/main.
    (clone_dir / "head_only.txt").write_text("h", encoding="utf-8")
    _git(clone_dir, "add", "head_only.txt")
    _git(clone_dir, "commit", "-m", "local")
    (clone_dir / "head_only.txt").unlink()

    # Launch settings setting baseRef=head checks HEAD only.
    got = brief_text.prepare(
        "see @head_only.txt and @new.txt", "claude", str(clone_dir),
        passed_words=["--worktree=w1"],
        settings={"worktree": {"baseRef": "head"}},
    )
    assert got == "see `@head_only.txt` and @new.txt"

    # Project settings file setting baseRef=head checks HEAD only.
    claude_dir = clone_dir / ".claude"
    claude_dir.mkdir()
    (claude_dir / "settings.json").write_text(
        json.dumps({"worktree": {"baseRef": "head"}}), encoding="utf-8")
    got = brief_text.prepare(
        "see @head_only.txt and @new.txt", "claude", str(clone_dir),
        passed_words=["--worktree=w1"],
    )
    assert got == "see `@head_only.txt` and @new.txt"

    # Unreadable/invalid higher-precedence settings file: check every candidate commit.
    (claude_dir / "settings.local.json").write_text("{not-json", encoding="utf-8")
    got = brief_text.prepare(
        "see @head_only.txt and @new.txt", "claude", str(clone_dir),
        passed_words=["--worktree=w1"],
    )
    assert got == "see `@head_only.txt` and `@new.txt`"
    (claude_dir / "settings.local.json").unlink()
    (claude_dir / "settings.json").unlink()

    # User settings file in CLAUDE_CONFIG_DIR setting baseRef=head.
    cfg_dir = tmp_path / "claude-cfg"
    cfg_dir.mkdir()
    (cfg_dir / "settings.json").write_text(
        json.dumps({"worktree": {"baseRef": "head"}}), encoding="utf-8")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(cfg_dir))
    got = brief_text.prepare(
        "see @head_only.txt and @new.txt", "claude", str(clone_dir),
        passed_words=["--worktree=w1"],
    )
    assert got == "see `@head_only.txt` and @new.txt"

    # --setting-sources makes the active setting uncertain: check every candidate commit.
    got = brief_text.prepare(
        "see @head_only.txt and @new.txt", "claude", str(clone_dir),
        passed_words=["--worktree=w1", "--setting-sources", "project"],
    )
    assert got == "see `@head_only.txt` and `@new.txt`"

    # claude.compose forwards ctx.user_settings to brief_text.prepare.
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    composed = claude_compose.compose(
        {"harness": "claude", "cwd": str(clone_dir), "target": "headless",
         "extra_flags": ["--worktree=w1"]},
        Context(request_id="r1", session_id="s1", actor="ann",
                brief="see @head_only.txt and @new.txt", runs_dir=str(tmp_path),
                user_settings={"worktree": {"baseRef": "head"}}),
    )
    assert composed.prompt.endswith("see `@head_only.txt` and @new.txt")


def test_git_tree_outside_repository_returns_none_and_local_repo_uses_head(tmp_path):
    plain_dir = tmp_path / "plain"
    plain_dir.mkdir()
    assert brief_text.git_tree(str(plain_dir), harness="claude") is None

    repo_dir = tmp_path / "local"
    repo_dir.mkdir()
    (repo_dir / "top.txt").write_text("x", encoding="utf-8")
    _git(repo_dir, "init", "-b", "main")
    _git(repo_dir, "add", ".")
    _git(repo_dir, "commit", "-m", "a")
    (repo_dir / "top.txt").unlink()
    assert brief_text.prepare("see @top.txt", "claude", str(repo_dir),
                              passed_words=["--worktree"]) == "see `@top.txt`"


# -- every first-turn source passes through preparation -------------------------------

@pytest.mark.parametrize("harness", ["claude", "grok"])
def test_every_first_turn_source_is_prepared(tmp_path, monkeypatch, harness):
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    target_file = work_dir / "note.txt"
    target_file.write_text("content", encoding="utf-8")
    raw_brief = f"read @{target_file.name} and @{target_file}"
    expected_tail = f"read `@{target_file.name}` and `@{target_file}`"

    # Disable turns so windowed/headless composition exercises direct handover too.
    monkeypatch.setattr(compose, "installed", lambda: frozenset())

    def handed(comp) -> str:
        if comp.prompt is not None:
            return comp.prompt
        assert comp.brief_file is not None
        return comp.brief_file.text

    # 1. Inline --brief
    inline = api.preview(api.LaunchRequest(
        typed={"harness": harness, "target": "headless", "cwd": str(work_dir),
               "brief": raw_brief},
        cwd=str(work_dir), actor="agent-x",
    ))
    assert inline.brief == raw_brief
    assert expected_tail in handed(inline)

    # 2. Brief file (--brief-file)
    brief_path = tmp_path / "brief.md"
    brief_path.write_text(raw_brief, encoding="utf-8")
    from_file = api.preview(api.LaunchRequest(
        typed={"harness": harness, "target": "headless", "cwd": str(work_dir),
               "brief_file": str(brief_path)},
        cwd=str(work_dir), actor="agent-x",
    ))
    assert from_file.brief == raw_brief
    assert expected_tail in handed(from_file)

    # 3. Handoff (--handoff)
    handoff_path = tmp_path / "handoff.md"
    handoff_path.write_text(raw_brief, encoding="utf-8")
    from_handoff = api.preview(api.LaunchRequest(
        typed={"harness": harness, "target": "headless", "cwd": str(work_dir),
               "handoff": str(handoff_path)},
        cwd=str(work_dir), actor="agent-x",
    ))
    assert expected_tail in handed(from_handoff)

    # 4. Preset
    presets_file = presets.path()
    presets_file.parent.mkdir(parents=True, exist_ok=True)
    presets_file.write_text(
        f'[project.check]\nharness = "{harness}"\ntarget = "headless"\n'
        f'brief = {json.dumps(raw_brief)}\n',
        encoding="utf-8",
    )
    from_preset = api.preview(api.LaunchRequest(
        project_preset="check",
        typed={"cwd": str(work_dir)},
        cwd=str(work_dir), actor="agent-x",
    ))
    assert expected_tail in handed(from_preset)

    # 5. Queued job
    presets_file.write_text(
        f'[project.q]\nharness = "{harness}"\n'
        f'[rotation.r]\nharness = "{harness}"\ntarget = "headless"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    added = queue.add(queue.Asked(
        brief_file=str(brief_path), cwd=str(work_dir), harness=harness,
        target="headless",
    ))
    assert added.exit_code == 0
    conn = store.connect()
    try:
        [job] = queue_store.jobs(conn)
    finally:
        conn.close()
    [entry] = rotation.entries(presets.read())
    req = tick.launch_request(job, entry, "req-q1", first=True)
    from_queue = api.preview(req)
    assert expected_tail in handed(from_queue)

    # 6. Replay (relaunch with a handoff and resume with a brief on Claude Code)
    if harness == "claude":
        conn = store.connect()
        try:
            store.insert(
                conn, request_id="orig-1", by="agent-x", harness="claude",
                target="headless", cwd=str(work_dir),
                values={"harness": "claude", "target": "headless", "cwd": str(work_dir)},
                argv=("claude",), env={}, posture="", session_id="sess-1",
            )
            row = store.get(conn, "orig-1")
        finally:
            conn.close()
        assert row is not None
        from_relaunch = api.preview(api.ReplayRequest(
            row=row, relaunch_of=row.request_id, handoff=str(handoff_path),
            actor="agent-x",
        ))
        assert expected_tail in handed(from_relaunch)
        from_resume = api.preview(api.ReplayRequest(
            row=row, resume_of=row.request_id, brief=raw_brief, actor="agent-x",
        ))
        assert expected_tail in handed(from_resume)
