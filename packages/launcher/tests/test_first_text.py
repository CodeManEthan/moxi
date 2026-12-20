"""The observed first-turn token table and its path lookup."""

from __future__ import annotations

import errno
import json
import os
import random
import subprocess
import time
from pathlib import Path

import pytest

from moxi_launcher import (api, brief_text, compose, presets, queue, queue_store, rotation,
                           store, tick)
from moxi_launcher.compose import claude as claude_compose
from moxi_launcher.compose.common import Context

FILES = {
    "/f", "/a/b.txt", "~/t.txt", "./r.txt", "../u.txt", "r.txt", "s/r.txt",
    "Makefile", "/a/sp ace.txt", "r l.txt", "/a/ba`ck", "/é.txt",
    "C:\\a\\b.txt", "C:/a/b.txt", ".\\r.txt", "example.com", "/x/host",
    "property", "name", "@scope/name", "scope2/name", "types/node", "/evil",
    "/evil`",
}


def lookup(path: str) -> str | None:
    """The fixed file tree used by the observed table."""
    if path in FILES:
        return "file"
    return "dir" if path.rstrip("/") in ("/a", "@scope") else None


FENCE = "```"
CASES = [
    ("see @/f now", "see `@/f` now", "see `@/f` now"),
    ("@/f", "`@/f`", "`@/f`"),
    ("@~/t.txt x", "`@~/t.txt` x", "`@~/t.txt` x"),
    ("@./r.txt x", "`@./r.txt` x", "`@./r.txt` x"),
    ("@../u.txt x", "`@../u.txt` x", "`@../u.txt` x"),
    ("@r.txt, @s/r.txt", "`@r.txt`, `@s/r.txt`", "@r.txt, `@s/r.txt`"),
    ("run @Makefile x", "run `@Makefile` x", "run `@Makefile` x"),
    ("in @/a x", "in `@/a` x", "="),
    ("in @/a/ x", "in `@/a/` x", "="),
    ('@"/a/sp ace.txt" x', '`@"/a/sp ace.txt"` x', "="),
    ('@"r l.txt".', '`@"r l.txt"`.', "="),
    ("@/a/sp ace.txt", "=", "="),
    ("@/f#line=1-5 x", "`@/f#line=1-5` x", "="),
    ("@/f:3 x", "=", "`@/f:3` x"),
    ("@/f:3-5 x", "=", "="),
    ("@/f. Then", "`@/f`. Then", "="),
    ("@/f, then", "`@/f`, then", "="),
    ("(see @/f) x", "(see `@/f`) x", "="),
    ("  @/f x", "  `@/f` x", "  `@/f` x"),
    ("- @/f x", "- `@/f` x", "- `@/f` x"),
    ("1. @/f\n2. y", "1. `@/f`\n2. y", "1. `@/f`\n2. y"),
    ("a\t@/f\u00a0b", "a\t`@/f`\u00a0b", "a\t`@/f`\u00a0b"),
    ("a\ufeff@/f b", "a\ufeff`@/f` b", "a\ufeff`@/f` b"),
    ("a。@/f b", "a。`@/f` b", "a。`@/f` b"),
    ("a\r\n@/f\r\nb", "a\r\n`@/f`\r\nb", "a\r\n`@/f`\r\nb"),
    ("> @/f x", "> `@/f` x", "> `@/f` x"),
    (f"{FENCE}\ncurl -d @/f x\n{FENCE}",
     f'{FENCE}\ncurl -d "@/f" x\n{FENCE}',
     f'{FENCE}\ncurl -d "@/f" x\n{FENCE}'),
    (f'{FENCE}\nx "see @/f y"\n{FENCE}',
     f"{FENCE}\nx \"see '@/f' y\"\n{FENCE}",
     f"{FENCE}\nx \"see '@/f' y\"\n{FENCE}"),
    (f'{FENCE}sh\ncat @"/a/sp ace.txt"\n{FENCE}',
     f'{FENCE}sh\ncat "@/a/sp ace.txt"\n{FENCE}', "="),
    ("~~~\n@/f\n~~~\n@/f", "~~~\n\"@/f\"\n~~~\n`@/f`",
     "~~~\n\"@/f\"\n~~~\n`@/f`"),
    (f"- x\n  {FENCE}\n  @/f\n  {FENCE}\n@/f",
     f'- x\n  {FENCE}\n  "@/f"\n  {FENCE}\n`@/f`',
     f'- x\n  {FENCE}\n  "@/f"\n  {FENCE}\n`@/f`'),
    ("run `see @/f` x", 'run `see "@/f"` x', "="),
    ("run `see @/f y` x", 'run `see "@/f" y` x', 'run `see "@/f" y` x'),
    ("run ``see @/f `` x", 'run ``see "@/f" `` x', 'run ``see "@/f" `` x'),
    ("run `@/f y` x", "=", 'run `"@/f" y` x'),
    ("a ` b @/f c", "a ` b `@/f` c", "a ` b `@/f` c"),
    ("run `@/f` x", "=", "="),
    ("(@/f) x", "=", "="),
    ("(@/f ) x", "=", "(`@/f` ) x"),
    ("x=@/f y", "=", "x=`@/f` y"),
    ("@@/f y", "=", "@`@/f` y"),
    ("@/a/ba`ck x", '"@/a/ba`ck" x', '"@/a/ba`ck" x'),
    ("@/é.txt x", "`@/é.txt` x", "`@/é.txt` x"),
    ("@C:\\a\\b.txt x", "`@C:\\a\\b.txt` x", "`@C:\\a\\b.txt` x"),
    ("@C:/a/b.txt x", "`@C:/a/b.txt` x", "`@C:/a/b.txt` x"),
    ("@.\\r.txt x", "`@.\\r.txt` x", "`@.\\r.txt` x"),
    ("@/evil x", "`@/evil` x", '"@/evil" x'),
    ("mail me@example.com now", "=", "="),
    ("user@host:/f x", "=", "="),
    ("git@github.com:o/r.git", "=", "="),
    ("https://u@h/f and https://x.y/@name/z", "=", "="),
    ('@app.route("/x")\ndef y(): ...', "=", "="),
    ("    @staticmethod\n    def x(): ...", "=", "="),
    ("ask @someone here", "=", "="),
    ("@/no/such.txt", "=", "="),
    ("/f is the log", "=", "="),
    ("", "=", "="),
    ("an @ alone", "=", "="),
    ("use @types/node x", "use `@types/node` x", "use `@types/node` x"),
    ("use @scope2/name x", "use `@scope2/name` x", "use `@scope2/name` x"),
    ("use @@scope/name x", "use `@@scope/name` x", "use `@@scope/name` x"),
    ("ask @name x", "ask `@name` x", "ask `@name` x"),
    ("@property\ndef x", "`@property`\ndef x", "`@property`\ndef x"),
    (f"{FENCE}py\n@property\n{FENCE}",
     f'{FENCE}py\n"@property"\n{FENCE}',
     f'{FENCE}py\n"@property"\n{FENCE}'),
]


@pytest.mark.parametrize("harness,index", [("claude", 1), ("grok", 2)])
@pytest.mark.parametrize("text,claude,grok", CASES)
def test_the_observed_table_is_preserved(text, claude, grok, harness, index):
    wanted = (text, claude, grok)[index]
    wanted = text if wanted == "=" else wanted
    got = brief_text.plain(text, harness, lookup)
    assert got == wanted
    assert brief_text.plain(got, harness, lookup) == got
    assert brief_text.attached(got, harness, lookup) == []


def test_an_unlisted_reader_keeps_every_character():
    text = "@/f\n`@name`\n"
    assert brief_text.plain(text, "codex", lookup) == text


def test_a_name_inside_a_url_follows_the_same_lookup():
    at = lambda path: "file" if path == "name/z" else None
    text = "see https://x.y/@name/z now"
    assert brief_text.plain(text, "grok", at) == "see https://x.y/`@name/z` now"


def test_the_disk_lookup_reads_present_home_and_future_tree_paths(tmp_path):
    work = tmp_path / "work"
    home = tmp_path / "home"
    work.mkdir()
    home.mkdir(exist_ok=True)
    (work / "present.txt").write_text("x")
    (home / "home.txt").write_text("x")
    tree = brief_text.GitTree(
        root=work,
        files=frozenset({"future.txt", "sub/child.txt"}),
        tracked_dir_names=frozenset({"sub"}),
    )
    at = brief_text.on_disk(str(work), home=str(home), tree=tree)
    assert at("present.txt") == "file"
    assert at("~/home.txt") == "file"
    assert at("future.txt") == "file"
    assert at("sub") == "dir"
    assert at("missing.txt") is None


@pytest.mark.parametrize("words", [
    ["--worktree"], ["--worktree=name"], ["-w"], ["-wname"],
])
def test_each_spelling_requests_the_commit_tree(words):
    assert brief_text.opens_worktree(words)
    assert not brief_text.opens_worktree(["--worktree-ref", "main"])


# -- real-disk lookup for invalid, overlong and unreadable names ----------------------

INVALID_AND_OVERLONG_TEXTS = [
    '@app.route("/x")',
    "@Foo<T> x",
    "who @me? yes",
    "@*.py x",
    "@a|b x",
    "@" + "a" * 300 + " x",
]


@pytest.mark.parametrize("harness", ["claude", "grok"])
@pytest.mark.parametrize("text", INVALID_AND_OVERLONG_TEXTS)
def test_invalid_and_overlong_names_stay_unchanged_against_a_real_dir(
        tmp_path, harness, text):
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    assert brief_text.prepare(text, harness, str(empty_dir)) == text


def test_unreadable_and_dangling_paths_count_while_invalid_errors_do_not(
        tmp_path, monkeypatch):
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    at = brief_text.on_disk(str(work_dir))

    # Dangling symlink counts as a file where symlinks are supported.
    broken = work_dir / "broken"
    try:
        broken.symlink_to(work_dir / "missing.txt")
    except OSError:
        pass
    else:
        assert at("broken") == "file"

    # An existing path inside an unreadable directory counts as a file on POSIX.
    if os.name != "nt" and os.geteuid() != 0:
        locked_dir = work_dir / "locked"
        locked_dir.mkdir()
        (locked_dir / "secret.txt").write_text("x", encoding="utf-8")
        locked_dir.chmod(0o000)
        try:
            assert at("locked/secret.txt") == "file"
        finally:
            locked_dir.chmod(0o700)

    def raise_err(err):
        def fake_lstat(_path):
            raise err
        monkeypatch.setattr(os, "lstat", fake_lstat)

    raise_err(PermissionError(errno.EACCES, "denied"))
    assert at("some_file.txt") == "file"

    raise_err(OSError(errno.EINVAL, "invalid"))
    assert at("bad_name") is None

    raise_err(OSError(errno.ENAMETOOLONG, "too long"))
    assert at("a" * 300) is None

    win_invalid = OSError(errno.EINVAL, "invalid syntax")
    win_invalid.winerror = 123
    raise_err(win_invalid)
    assert at('app.route("/x")') is None

    win_sharing = OSError(errno.EACCES, "sharing violation")
    win_sharing.winerror = 32
    raise_err(win_sharing)
    assert at("locked.txt") == "file"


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


# -- re-read from the start after dropping @ ------------------------------------------

def test_dropped_prefix_is_rechecked_until_nothing_matches():
    claude_files = {"a @b", "b"}
    at_claude = lambda path: "file" if path in claude_files else None
    got_claude = brief_text.plain('see @"a @b"', "claude", at_claude)
    assert brief_text.attached(got_claude, "claude", at_claude) == []
    assert brief_text.plain(got_claude, "claude", at_claude) == got_claude

    grok_files = {"@f", "f", "f`", 'f"', "f'"}
    at_grok = lambda path: "file" if path in grok_files else None
    got_grok = brief_text.plain("@@f", "grok", at_grok)
    assert brief_text.attached(got_grok, "grok", at_grok) == []
    assert brief_text.plain(got_grok, "grok", at_grok) == got_grok


def test_random_combinations_leave_nothing_attached_and_are_idempotent():
    files = {"f", "a", "b", "a @b", "f#x", "s/r", "f:3", "@f", "a`b", "f'", 'f"', "f`"}
    at = lambda path: "file" if path in files else ("dir" if path.rstrip("/") == "s" else None)
    pieces = [
        "@", "@f", "@a", "f", " ", "\n", "`", "``", "```\n", '"', "'", '@"a @b"',
        '@"f"', "#x", ":3", "@s/", "@s/r", ".", "(", ")", "@@f", "~~~\n", "> ",
        "- ", "。", "@a`b", "x", "é", "/", "@f'", '@f"',
    ]
    rng = random.Random(4)
    for harness in ("claude", "grok"):
        for _ in range(500):
            text = "".join(rng.choice(pieces) for _ in range(rng.randint(1, 7)))
            got = brief_text.plain(text, harness, at)
            assert brief_text.attached(got, harness, at) == [], (harness, text, got)
            assert brief_text.plain(got, harness, at) == got, (harness, text, got)


# -- memoized lookup and linear time for large texts ----------------------------------

@pytest.mark.parametrize("harness", ["claude", "grok"])
def test_each_distinct_name_is_looked_up_once(harness):
    counts: dict[str, int] = {}

    def counting_at(path: str) -> str | None:
        counts[path] = counts.get(path, 0) + 1
        return "file" if path in ("f.txt", "name") else None

    text = "see @f.txt and @name here\n" * 100
    got = brief_text.plain(text, harness, counting_at)
    assert got == "see `@f.txt` and `@name` here\n" * 100
    assert counts["f.txt"] == 1
    assert counts["name"] == 1


@pytest.mark.parametrize("harness", ["claude", "grok"])
def test_two_thousand_names_finish_within_linear_bound(tmp_path, harness):
    work_dir = tmp_path / "many"
    work_dir.mkdir()
    (work_dir / "f.txt").write_text("x", encoding="utf-8")
    (work_dir / "name").write_text("x", encoding="utf-8")
    text = "see @f.txt and @name here\n" * 1000
    expected = "see `@f.txt` and `@name` here\n" * 1000
    started = time.monotonic()
    got = brief_text.prepare(text, harness, str(work_dir))
    elapsed_s = time.monotonic() - started
    assert got == expected
    assert elapsed_s < 2.0, f"{harness} took {elapsed_s:.2f}s for 2,000 names"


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
