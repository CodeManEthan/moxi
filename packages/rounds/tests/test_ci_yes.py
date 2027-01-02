"""The yes: an entry read and refused, and, before each write, whether it still holds, has
ended and by which difference, or couldn't be read. gh is the stand-in, the repo's origin
a made-up address on github.com, and no test talks to GitHub."""

from __future__ import annotations

import os
import shutil

import gh_kit
import pytest
from conftest import GitRepo
from gh_kit import LOGIN, SLUG, Gh

from moxi_rounds import ci_yes

ENTRY = f"gadget={SLUG}:private@{LOGIN}"
URL = f"https://github.com/{SLUG}.git"
PATHS = gh_kit.paths_for()


@pytest.fixture
def gh(tmp_path, monkeypatch) -> Gh:
    gh = Gh(tmp_path / "gh-bin").install(monkeypatch)
    gh.answer(PATHS["repo"], gh_kit.repo_body())
    gh.answer("user", {"login": LOGIN})
    return gh


@pytest.fixture
def repo(git_repo) -> GitRepo:
    git_repo.git("remote", "add", "origin", URL)
    return git_repo


def read(repo: GitRepo, entry: str = ENTRY) -> ci_yes.Answer:
    return ci_yes.read(ci_yes.parse(entry), root=repo.root)


def ended(repo: GitRepo) -> tuple[str, ...]:
    answer = read(repo)
    assert isinstance(answer, ci_yes.Ended), answer
    return answer.differences


# -- the entry ---------------------------------------------------------------------------


def test_an_entry_names_the_key_repo_visibility_and_account():
    entry = ci_yes.parse(f"  Gadget={SLUG}:internal@{LOGIN}\n")
    assert entry == ci_yes.Entry("Gadget", "ada-example", "gadget", "internal", LOGIN)
    assert entry.slug == SLUG
    assert entry.url == URL
    assert entry.text() == f"Gadget={SLUG}:internal@{LOGIN}"
    assert entry.is_for("gadget")
    assert not entry.is_for("gizmo")


def test_a_key_alone_is_refused_and_the_look_named():
    with pytest.raises(ci_yes.BadEntry) as caught:
        ci_yes.parse("gadget")
    assert caught.value.why == (
        "gadget is a key alone, and an entry names the repo, its visibility and the "
        "account too: moxi rounds ci gadget prints it whole")


@pytest.mark.parametrize("text", [
    "", "gadget=", f"gadget={SLUG}", f"gadget={SLUG}:private", f"gadget={SLUG}@{LOGIN}",
    f"gadget=ada-example:private@{LOGIN}", f"gadget=ada/ex/gadget:private@{LOGIN}",
    f"=ada-example/gadget:private@{LOGIN}", f"gadget=ada-example/..:private@{LOGIN}",
    f"gadget={SLUG}:private@{LOGIN} extra", f"gadget={SLUG}:private@-ada",
    f"gad get={SLUG}:private@{LOGIN}",
])
def test_a_malformed_entry_is_refused(text):
    with pytest.raises(ci_yes.BadEntry) as caught:
        ci_yes.parse(text)
    assert "KEY=OWNER/NAME:VISIBILITY@LOGIN" in caught.value.why


def test_a_visibility_github_does_not_name_is_refused():
    with pytest.raises(ci_yes.BadEntry) as caught:
        ci_yes.parse(f"gadget={SLUG}:secret@{LOGIN}")
    assert caught.value.why == (
        f"gadget={SLUG}:secret@{LOGIN} names the visibility secret, and it is one of "
        "internal, private, public: moxi rounds ci gadget prints it whole")


# -- the yes holds -----------------------------------------------------------------------


def test_the_yes_holds_when_every_part_reads_as_the_entry(repo, gh):
    answer = read(repo)
    assert isinstance(answer, ci_yes.Holds)
    assert answer.words() == (f"The yes for gadget holds: github.com/{SLUG} (private), "
                              f"as {LOGIN}.")
    assert gh.calls() == [["api", "--hostname", "github.com", f"repos/{SLUG}"],
                          ["api", "--hostname", "github.com", "user"]]


@pytest.mark.parametrize("url", [
    f"git@github.com:{SLUG}.git", f"ssh://git@github.com/{SLUG}", "https://GitHub.com/"
    "Ada-Example/Gadget.git", f"https://ssh.github.com/{SLUG}",
])
def test_each_way_of_writing_the_address_names_the_repo(repo, gh, url):
    repo.git("remote", "set-url", "origin", url)
    assert isinstance(read(repo), ci_yes.Holds)


def test_a_second_push_address_of_the_same_repo_holds(repo, gh):
    repo.git("remote", "set-url", "--add", "--push", "origin", URL)
    repo.git("remote", "set-url", "--add", "--push", "origin", f"git@github.com:{SLUG}.git")
    assert isinstance(read(repo), ci_yes.Holds)


def test_the_yes_writes_nothing(repo, gh):
    config = (repo.root / ".git" / "config").read_text(encoding="utf-8")
    refs = repo.git("for-each-ref")
    read(repo)
    assert (repo.root / ".git" / "config").read_text(encoding="utf-8") == config
    assert repo.git("for-each-ref") == refs
    assert all(call[:2] == ["api", "--hostname"] and len(call) == 4 for call in gh.calls())


# -- the yes has ended, and by which difference ------------------------------------------


def test_origin_pointed_at_another_repo_ends_the_yes(repo, gh):
    repo.git("remote", "set-url", "origin", "https://github.com/ada-example/gizmo.git")
    assert ended(repo) == (
        f"origin's fetch address is https://github.com/ada-example/gizmo.git, not "
        f"github.com/{SLUG}",
        f"origin's push address is https://github.com/ada-example/gizmo.git, not "
        f"github.com/{SLUG}")


def test_a_second_push_address_elsewhere_ends_the_yes(repo, gh):
    repo.git("remote", "set-url", "--add", "--push", "origin", URL)
    repo.git("remote", "set-url", "--add", "--push", "origin",
             "https://git.example.test/ada/gadget.git")
    assert ended(repo) == ("origin's push address is https://git.example.test/ada/gadget.git,"
                           f" not github.com/{SLUG}",)


def test_an_address_rewritten_by_instead_of_ends_the_yes(repo, gh):
    repo.git("config", "url.https://git.example.test/mirror/.insteadOf",
             "https://github.com/ada-example/")
    assert ended(repo) == (
        "origin's fetch address is https://git.example.test/mirror/gadget.git, not "
        f"github.com/{SLUG}",
        "origin's push address is https://git.example.test/mirror/gadget.git, not "
        f"github.com/{SLUG}")


def test_a_push_address_rewritten_by_push_instead_of_ends_the_yes(repo, gh):
    repo.git("config", "url.https://git.example.test/mirror/.pushInsteadOf",
             "https://github.com/ada-example/")
    assert ended(repo) == ("origin's push address is https://git.example.test/mirror/"
                           f"gadget.git, not github.com/{SLUG}",)


def test_no_origin_ends_the_yes(repo, gh):
    repo.git("remote", "remove", "origin")
    assert ended(repo) == ("the project has no remote named origin",)


def test_a_renamed_repo_ends_the_yes(repo, gh):
    gh.answer(PATHS["repo"], gh_kit.repo_body(slug="ada-example/gizmo"))
    assert ended(repo) == (f"GitHub names the repo ada-example/gizmo, not {SLUG}",)


@pytest.mark.parametrize("visibility", ["public", "internal"])
def test_a_changed_visibility_ends_the_yes(repo, gh, visibility):
    gh.answer(PATHS["repo"], gh_kit.repo_body(visibility=visibility))
    assert ended(repo) == (f"{SLUG} is {visibility} on GitHub, not private",)


def test_an_account_that_may_no_longer_push_ends_the_yes(repo, gh):
    gh.answer(PATHS["repo"], gh_kit.repo_body(push=False))
    assert ended(repo) == (f"GitHub doesn't let the account push to {SLUG}",)


def test_another_account_in_gh_ends_the_yes(repo, gh):
    gh.answer("user", {"login": "grace-example"})
    answer = read(repo)
    assert isinstance(answer, ci_yes.Ended)
    assert answer.words() == (
        f"The yes for gadget has ended: gh acts as grace-example on github.com, not "
        f"{LOGIN}. Moxi writes nothing to GitHub until you say yes again: moxi rounds ci "
        f"gadget prints the entry to put in the place of {ENTRY}.")


def test_a_repo_github_has_not_got_ends_the_yes(repo, gh):
    gh.refuse(PATHS["repo"], 404, "Not Found")
    assert ended(repo) == (f"GitHub has no repo {SLUG} the account can see",)


def test_every_difference_is_named(repo, gh):
    repo.git("remote", "set-url", "--push", "origin", "https://github.com/ada-example/x.git")
    gh.answer(PATHS["repo"], gh_kit.repo_body(visibility="public"))
    gh.answer("user", {"login": "grace-example"})
    assert len(ended(repo)) == 3


def test_a_change_after_a_read_that_held_is_found_at_the_next(repo, gh):
    assert isinstance(read(repo), ci_yes.Holds)
    gh.answer(PATHS["repo"], gh_kit.repo_body(visibility="public"))
    assert ended(repo) == (f"{SLUG} is public on GitHub, not private",)
    gh.answer(PATHS["repo"], gh_kit.repo_body())
    assert isinstance(read(repo), ci_yes.Holds)


# -- a read that failed is not a difference ----------------------------------------------


def test_no_network_is_a_failed_read_and_not_an_end(repo, gh):
    gh.fail(PATHS["repo"], "error connecting to api.github.com")
    gh.fail("user", "error connecting to api.github.com")
    answer = read(repo)
    assert isinstance(answer, ci_yes.Unread)
    assert len(answer.failures) == 2
    assert answer.words().startswith("Moxi couldn't read whether the yes for gadget still "
                                     "holds: GitHub's repo ada-example/gadget couldn't be "
                                     "read: ")
    assert answer.words().endswith("Nothing was written, and it is tried again.")


@pytest.mark.parametrize("status", [401, 403, 500, 502])
def test_a_refusal_other_than_not_found_is_a_failed_read(repo, gh, status):
    gh.refuse(PATHS["repo"], status, "Something went wrong")
    assert isinstance(read(repo), ci_yes.Unread)


def test_gh_missing_is_a_failed_read(repo, gh, monkeypatch, tmp_path):
    empty = tmp_path / "no-gh"
    empty.mkdir()
    git = shutil.which("git")
    assert git is not None
    monkeypatch.setenv("PATH", f"{empty}{os.pathsep}{os.path.dirname(git)}")
    if shutil.which("gh") is not None:
        pytest.skip("a gh is on git's own folder here")
    answer = read(repo)
    assert isinstance(answer, ci_yes.Unread)
    assert len(answer.failures) == 2


def test_a_difference_beside_a_failed_read_ends_the_yes(repo, gh):
    gh.fail("user", "error connecting to api.github.com")
    gh.answer(PATHS["repo"], gh_kit.repo_body(visibility="public"))
    assert ended(repo) == (f"{SLUG} is public on GitHub, not private",)
