"""repo's reader of what a push sends: it asks the address the push goes to."""

from __future__ import annotations

import random
import string
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_repo import outgoing as out
from moxi_repo.run import quote_arg

ZERO = "0" * 40


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    config = tmp_path / "gitconfig"
    config.write_text("[init]\n\tdefaultBranch = main\n[protocol \"file\"]\n\tallow = always\n"
                      "[uploadpack]\n\tallowFilter = true\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "sample-bot")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "bot@example.invalid")


@pytest.fixture
def clock(monkeypatch):
    """A stand-in clock that moves only when the reader waits: no test sleeps."""
    now = SimpleNamespace(t=1000.0, waits=[])

    def sleep(seconds):
        now.waits.append(seconds)
        now.t += seconds

    monkeypatch.setattr(out, "_clock", lambda: now.t)
    monkeypatch.setattr(out, "_sleep", sleep)
    return now


def sh(cwd: Path, *args: str, stdin: str | None = None) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          timeout=60, input=stdin)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def caller(cwd: Path, calls: list | None = None, fail=None):
    """A git callable in the reader's shape, recording each call's arguments and limit."""

    def git(*args, stdin_data=None, binary=True, **more):
        if calls is not None:
            calls.append((args, more))
        if fail is not None:
            given = fail(args)
            if given is not None:
                return given
        data = stdin_data.encode() if isinstance(stdin_data, str) else stdin_data
        return subprocess.run(["git", *args], cwd=cwd, input=data, capture_output=True,
                              stdin=subprocess.DEVNULL if data is None else None,
                              timeout=more.get("timeout_s") or 60)

    return git


def bare(tmp_path: Path, name: str) -> Path:
    path = tmp_path / name
    sh(tmp_path, "init", "-q", "--bare", str(path))
    return path


def work(tmp_path: Path, n: int = 3, name: str = "work") -> Path:
    path = tmp_path / name
    sh(tmp_path, "init", "-q", str(path))
    for i in range(n):
        add(path, i if name == "work" else f"{name}-{i}")
    return path


def add(path: Path, i) -> str:
    (path / f"f{i}.md").write_text(f"{i}\n", encoding="utf-8")
    sh(path, "add", "-A")
    sh(path, "commit", "-q", "-m", f"c{i}")
    return sh(path, "rev-parse", "HEAD")


def head(path: Path, rev: str = "HEAD") -> str:
    return sh(path, "rev-parse", rev)


def update(local: str, remote: str = ZERO):
    return SimpleNamespace(local_sha=local, remote_sha=remote)


def sent(path: Path, remote: str, *updates, url=None, calls=None, fail=None, **kw):
    return out.outgoing(caller(path, calls, fail), remote, updates, url=url, **kw)


def asks(calls) -> list[tuple]:
    return [args for args, _ in calls if "ls-remote" in args and "--get-url" not in args]


def secret(seed: int) -> str:
    r = random.Random(seed)
    return "".join(r.choice(string.ascii_letters) for _ in range(14))


def with_userinfo(scheme: str, password: str, rest: str) -> str:
    return f"{scheme}:/" + f"/alice:{password}@{rest}"


# -- what the address lists --------------------------------------------------------------

def test_tips_come_from_the_address_given(tmp_path):
    w = work(tmp_path)
    full, empty = bare(tmp_path, "full.git"), bare(tmp_path, "empty.git")
    sh(w, "remote", "add", "origin", str(full))
    sh(w, "push", "-q", "origin", "main")
    sh(w, "switch", "-q", "-c", "side")
    tip = head(w)
    # The address asked has none of the commits.
    sh(w, "remote", "set-url", "origin", str(empty))
    got = sent(w, "origin", update(tip))
    assert len(got.commits) == 3 and got.unanswered is None
    assert sent(w, "origin", update(tip), url=str(full)).commits == ()
    assert len(sent(w, "origin", update(tip), url=str(empty)).commits) == 3


def test_every_push_address_of_a_remote_counts(tmp_path):
    w = work(tmp_path)
    full, empty = bare(tmp_path, "full.git"), bare(tmp_path, "empty.git")
    sh(w, "remote", "add", "origin", str(full))
    sh(w, "push", "-q", "origin", "main")
    tip = head(w)
    assert sent(w, "origin", update(tip)).commits == ()
    sh(w, "remote", "set-url", "--add", "--push", "origin", str(full))
    sh(w, "remote", "set-url", "--add", "--push", "origin", str(empty))
    calls: list = []
    got = sent(w, "origin", update(tip), calls=calls)
    assert len(got.commits) == 3
    assert {args[-1] for args in asks(calls)} == {str(full), str(empty)}


def test_a_held_tip_excludes_its_history(tmp_path):
    w = work(tmp_path, 5)
    remote = bare(tmp_path, "r.git")
    sh(w, "push", "-q", str(remote), "HEAD~2:refs/heads/old")
    got = sent(w, "", update(head(w)), url=str(remote))
    assert got.commits == (head(w), head(w, "HEAD~1"))


def test_a_listed_tip_not_here_excludes_nothing(tmp_path):
    w = work(tmp_path, 2)
    remote = bare(tmp_path, "r.git")
    other = work(tmp_path, 1, "other")
    sh(other, "push", "-q", str(remote), "main")
    assert len(sent(w, "", update(head(w)), url=str(remote)).commits) == 2


def test_a_tag_counts_by_its_commit(tmp_path):
    w = work(tmp_path, 3)
    remote = bare(tmp_path, "r.git")
    sh(w, "tag", "-a", "-m", "t", "v1", "HEAD~1")
    sh(w, "push", "-q", str(remote), "v1")
    sh(w, "tag", "-a", "-m", "t", "v2")
    assert sent(w, "", update(head(w, "v2")), url=str(remote)).commits == (head(w),)


def test_a_clone_behind_fetches_objects_only(tmp_path):
    w = work(tmp_path, 20)
    remote = bare(tmp_path, "r.git")
    sh(w, "remote", "add", "origin", str(remote))
    sh(w, "push", "-q", "origin", "main")
    for start in ("origin/main", "origin/main~3"):
        sh(tmp_path, "clone", "-q", str(remote), str(tmp_path / start[-1]))
    for i in range(20, 22):
        add(w, i)
    sh(w, "push", "-q", "origin", "main")
    # A branch cut at the tracking ref, and one cut three commits below it.
    for start in ("origin/main", "origin/main~3"):
        behind = tmp_path / start[-1]
        refs = sh(behind, "for-each-ref")
        sh(behind, "switch", "-q", "-c", "topic", start)
        mine = add(behind, "mine")
        calls: list = []
        got = sent(behind, "origin", update(mine), calls=calls)
        assert got.commits == (mine,), start
        assert any("fetch" in args for args, _ in calls), start
        # Objects only: no ref moved and no FETCH_HEAD was written.
        assert sh(behind, "for-each-ref", "refs/remotes") in refs
        assert not (behind / ".git" / "FETCH_HEAD").exists()


def test_a_listed_branch_with_no_tracking_ref_is_not_counted(tmp_path):
    w = work(tmp_path, 3)
    remote = bare(tmp_path, "r.git")
    other = work(tmp_path, 1, "other")
    sh(other, "push", "-q", str(remote), "main:refs/heads/elsewhere")
    calls: list = []
    got = sent(w, "origin", update(head(w)), url=str(remote), calls=calls)
    assert len(got.commits) == 3
    assert not any("--count" in args or "fetch" in args for args, _ in calls)


def test_a_replaced_commit_counts_as_sent(tmp_path):
    w = work(tmp_path, 4)
    empty = bare(tmp_path, "e.git")
    tip = head(w)
    stand_in = sh(w, "commit-tree", "-m", "x", f"{tip}^{{tree}}")
    sh(w, "replace", tip, stand_in)
    calls: list = []
    got = sent(w, "", update(tip), url=str(empty), calls=calls)
    assert len(got.commits) == 4 and tip in got.commits
    assert all(args[0] == "--no-replace-objects" for args, _ in calls)


def test_a_rewrite_rule_keeps_the_address(tmp_path):
    w = work(tmp_path, 2)
    asked, other = bare(tmp_path, "pub.git"), bare(tmp_path, "other.git")
    sh(w, "push", "-q", str(other), "main")
    # A rule that would send the question for the push address to another place.
    sh(w, "config", f"url.{tmp_path / 'other'}.insteadOf", str(tmp_path / "pub"))
    calls: list = []
    got = sent(w, "", update(head(w)), url=str(asked), calls=calls)
    assert len(got.commits) == 2
    assert any(f"url.{asked}.insteadOf={asked}" in args for args in asks(calls))


def test_an_address_git_would_still_rewrite_cant_be_asked(tmp_path):
    w = work(tmp_path, 1)
    weird = tmp_path / "a=b.git"
    sh(tmp_path, "init", "-q", "--bare", str(weird))
    sh(w, "config", f"url.{bare(tmp_path, 'x.git')}.insteadOf", str(weird))
    with pytest.raises(out.Unanswered) as raised:
        sent(w, "", update(head(w)), url=str(weird))
    assert "another address" in str(raised.value)
    assert raised.value.fix.startswith("git ls-remote --get-url ")


def test_proxy_and_upload_pack_follow_the_remote(tmp_path):
    w = work(tmp_path, 1)
    remote = bare(tmp_path, "r.git")
    sh(w, "remote", "add", "origin", str(remote))
    sh(w, "config", "remote.origin.proxy", "http://proxy.example.invalid:3128")
    sh(w, "config", "remote.origin.proxyAuthMethod", "basic")
    sh(w, "config", "remote.origin.uploadpack", "git-upload-pack")
    calls: list = []
    sent(w, "origin", update(head(w)), calls=calls)
    [ask] = asks(calls)
    assert "http.proxy=http://proxy.example.invalid:3128" in ask
    assert "http.proxyAuthMethod=basic" in ask
    assert "--upload-pack=git-upload-pack" in ask


# -- an address with no answer -----------------------------------------------------------

def test_no_answer_uses_the_tips_git_gave(tmp_path, clock):
    w = work(tmp_path, 4)
    old = head(w, "HEAD~2")
    got = sent(w, "", update(head(w), old), url=str(tmp_path / "nowhere.git"))
    assert got.commits == (head(w), head(w, "HEAD~1"))
    assert "nowhere.git gave no answer" in got.unanswered


def test_no_answer_for_a_new_ref_raises(tmp_path, clock):
    w = work(tmp_path, 2)
    gone = str(tmp_path / "nowhere.git")
    with pytest.raises(out.Unanswered) as raised:
        sent(w, "", update(head(w)), url=gone)
    assert str(raised.value).startswith(f"can't tell what {gone} already has: ")
    assert raised.value.fix == f"git ls-remote {quote_arg(gone)}"


def test_a_failed_ask_is_tried_again_in_one_budget(tmp_path, clock, capsys):
    w = work(tmp_path, 3)
    sh(w, "remote", "add", "origin", str(tmp_path / "one.git"))
    sh(w, "remote", "set-url", "--add", "--push", "origin", str(tmp_path / "one.git"))
    sh(w, "remote", "set-url", "--add", "--push", "origin", str(tmp_path / "two.git"))
    calls: list = []
    got = sent(w, "origin", update(head(w), head(w, "HEAD~1")), calls=calls, budget_s=60)
    # 2, 10 and 30 s for the first address; the second has 18 s of the budget left.
    assert clock.waits == [2.0, 10.0, 30.0, 2.0, 10.0]
    assert len(asks(calls)) == 7
    assert got.commits == (head(w),) and "one.git" in got.unanswered
    said = capsys.readouterr().err
    assert f"{tmp_path / 'one.git'} gave no answer; asking again in 2 s" in said
    assert said.count("asking again") == 5


def test_an_ask_that_ran_out_of_time_isnt_tried_again(tmp_path, clock):
    w = work(tmp_path, 2)
    remote = bare(tmp_path, "r.git")
    calls: list = []

    def hang(args):
        if "ls-remote" in args and "--get-url" not in args:
            raise subprocess.TimeoutExpired(args, 1)
        return None

    with pytest.raises(out.Unanswered, match="no answer within 90 s"):
        sent(w, "", update(head(w)), url=str(remote), calls=calls, fail=hang)
    assert clock.waits == [] and len(asks(calls)) == 1
    # With `url` the ask is given what is left of the budget as its limit.
    assert [more for args, more in calls if args in asks(calls)] == [{"timeout_s": 90.0}]


def test_the_reason_is_gits_first_lines(tmp_path, clock):
    w = work(tmp_path, 1)
    remote = bare(tmp_path, "r.git")

    def refuse(args):
        if "ls-remote" in args and "--get-url" not in args:
            return subprocess.CompletedProcess(
                args, 128, b"", b"\nERROR: Repository not found.\nfatal: Could not read "
                b"from remote repository.\n\nPlease make sure you have the correct access "
                b"rights\nand the repository exists.\n")
        return None

    with pytest.raises(out.Unanswered) as raised:
        sent(w, "", update(head(w)), url=str(remote), fail=refuse)
    assert raised.value.reason == ("ERROR: Repository not found.; fatal: Could not read "
                                   "from remote repository.")


def test_a_failed_fetch_names_the_address_and_branch(tmp_path, clock):
    w = work(tmp_path, 3)
    remote = bare(tmp_path, "r.git")
    sh(w, "remote", "add", "origin", str(remote))
    sh(w, "push", "-q", "origin", "main")
    behind = tmp_path / "behind"
    sh(tmp_path, "clone", "-q", str(remote), str(behind))
    add(w, 9)
    sh(w, "push", "-q", "origin", "main")
    sh(behind, "switch", "-q", "-c", "topic")
    mine = add(behind, "mine")

    def no_fetch(args):
        if "fetch" in args:
            return subprocess.CompletedProcess(args, 128, b"", b"fatal: early EOF\n")
        return None

    with pytest.raises(out.Unanswered) as raised:
        sent(behind, "origin", update(mine), fail=no_fetch)
    assert "could not be fetched: fatal: early EOF" in str(raised.value)
    assert raised.value.fix == f"git fetch {quote_arg(str(remote))} main"


def test_a_delete_asks_nothing(tmp_path):
    w = work(tmp_path, 2)
    calls: list = []
    assert sent(w, "", update(ZERO, head(w)), url=str(tmp_path / "nowhere"),
                calls=calls).commits == ()
    assert asks(calls) == []


def test_an_unconfigured_name_without_url_asks_nothing(tmp_path):
    w = work(tmp_path, 2)
    elsewhere, typed = bare(tmp_path, "elsewhere.git"), bare(tmp_path, "typed.git")
    sh(w, "push", "-q", str(typed), "main")
    # A typed address the push goes elsewhere for, and a shorthand.
    sh(w, "config", f"url.{elsewhere}.pushInsteadOf", str(typed))
    sh(w, "config", f"url.{typed.parent}/.insteadOf", "short:")
    for name in (str(typed), "short:typed.git"):
        calls: list = []
        got = sent(w, name, update(head(w)), calls=calls)
        assert len(got.commits) == 2 and asks(calls) == [], name


def test_shallow_and_filtered_clones(tmp_path):
    w = work(tmp_path, 5)
    remote = bare(tmp_path, "r.git")
    sh(w, "push", "-q", str(remote), "main")
    url = remote.as_uri()
    for flags in (("--depth", "2"), ("--filter=blob:none",)):
        clone = tmp_path / f"c{len(flags)}"
        sh(tmp_path, "clone", "-q", *flags, url, str(clone))
        sh(clone, "switch", "-q", "-c", "topic")
        mine = add(clone, "mine")
        assert sent(clone, "origin", update(mine)).commits == (mine,), flags


def test_an_error_shows_no_userinfo(tmp_path, clock):
    w = work(tmp_path, 1)
    password = secret(3)
    url = with_userinfo("https", password, "example.invalid/a.git")

    def refuse(args):
        if "ls-remote" in args and "--get-url" not in args:
            return subprocess.CompletedProcess(
                args, 128, b"", f"fatal: unable to access '{url}/': no host\n".encode())
        return None

    with pytest.raises(out.Unanswered) as raised:
        sent(w, "", update(head(w)), url=url, fail=refuse)
    said = f"{raised.value} {raised.value.fix}"
    assert password not in said and "alice" not in said
    assert "https://example.invalid/a.git" in said


# -- a long push --------------------------------------------------------------------------

def test_parts_say_how_far_they_are(clock):
    lines: list[str] = []
    url = with_userinfo("https", secret(4), "example.invalid/a.git")
    ids = [f"{i:040x}" for i in range(1200)]
    parts = []
    for part in out.in_parts(ids, url, say=lines.append):
        parts.append(part)
        clock.t += 11
    assert [len(p) for p in parts] == [200] * 6 and sum(parts, ()) == tuple(ids)
    assert lines[0].startswith("checking 1,200 commits for https://example.invalid/a.git; "
                               "this can take minutes. If the host closes the connection")
    assert lines[1:] == ["checked 400 of 1,200 commits", "checked 800 of 1,200 commits"]
    assert not any(secret(4) in line or ids[0] in line for line in lines)
    short: list[str] = []
    assert list(out.in_parts(ids[:200], url, say=short.append)) == [tuple(ids[:200])]
    assert short == []
    three: list[str] = []
    list(out.in_parts(ids[:300], "/srv/r.git", say=three.append))
    assert three == ["checking 300 commits for /srv/r.git"]


def test_parts_go_to_stderr_by_default(capsys):
    list(out.in_parts([f"{i:040x}" for i in range(201)], "/srv/r.git"))
    assert capsys.readouterr().err == "checking 201 commits for /srv/r.git\n"


# -- an address shown without its userinfo ------------------------------------------------

def test_a_shown_url_drops_userinfo_up_to_the_last_at_before_the_path():
    password = secret(14)
    host = "example.test/proj-a.git"
    shown = "https://example.test/proj-a.git"
    split = f"{password[:7]}@{password[7:]}"
    assert out.shown_url(with_userinfo("https", split, host)) == shown
    assert out.shown_url(with_userinfo("https", f"{password[:7]}%40{password[7:]}",
                                       host)) == shown
    assert out.shown_url("https:/" + f"/alice@{host}") == shown
    assert out.shown_url("git@example.test:alice/proj-a.git") == \
        "git@example.test:alice/proj-a.git"
    assert out.shown_url("https://example.test/alice@proj-a.git") == \
        "https://example.test/alice@proj-a.git"


def test_git_text_is_shown_without_the_addresses_userinfo():
    password = secret(15)
    url = with_userinfo("file", password, "localhost/C:/w/remote.git")
    text = ("fatal: '/" + f"/alice:{password}@localhost/C:/w/remote.git' does not appear "
            "to be a git repository")
    assert out.redacted(text, (url, url)) == \
        "fatal: '//localhost/C:/w/remote.git' does not appear to be a git repository"
    coded = with_userinfo("https", f"{password[:6]}%40{password[6:]}", "example.test/a.git")
    assert out.redacted(f"x alice:{password[:6]}@{password[6:]}@example.test y",
                        (coded,)) == "x example.test y"
    other = with_userinfo("https", secret(16), "example.test/b.git")
    assert out.redacted(f"see '{other}' and {other}.", ()) == \
        "see 'https://example.test/b.git' and https://example.test/b.git."
    line = "github.com/git/r: git push refused by git@github.com"
    assert out.redacted(line, ("ssh://git@github.com/o/r.git",)) == line
    bare_user = f"https://{password}" + "@example.test/a.git"
    assert out.redacted(f"denied for {password}", (bare_user,)) == "denied for "
