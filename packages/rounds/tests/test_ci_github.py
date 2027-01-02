"""What GitHub says, read through the stand-in for gh: the repo, its visibility, the
account, the required checks by their three cases with a free account's refusal, the
state of each workflow, and every page of a listing."""

from __future__ import annotations

import pytest

from moxi_rounds import ci, ci_github
import gh_kit
from gh_kit import FREE_403, SLUG, Gh

PATHS = gh_kit.paths_for()


@pytest.fixture
def gh(tmp_path, monkeypatch) -> Gh:
    return Gh(tmp_path / "gh-bin").install(monkeypatch)


def required(gh: Gh, tmp_path) -> ci_github.Required:
    return ci_github.read_required(SLUG, "main", cwd=tmp_path)


# -- the repo and the account ------------------------------------------------------------


@pytest.mark.parametrize("visibility", ["public", "private", "internal"])
def test_the_repo_is_read_with_its_visibility_default_branch_and_push(gh, tmp_path,
                                                                     visibility):
    gh.answer(PATHS["repo"], gh_kit.repo_body(visibility=visibility, default_branch="trunk"))
    repo = ci_github.read_repo(SLUG, cwd=tmp_path)
    assert repo == ci_github.Repo(SLUG, visibility, "trunk", can_push=True)
    assert gh.calls() == [["api", "--hostname", "github.com", f"repos/{SLUG}"]]


def test_a_renamed_repo_is_named_as_github_names_it_now(gh, tmp_path):
    gh.answer(PATHS["repo"], gh_kit.repo_body(slug="ada-example/gizmo", push=False))
    repo = ci_github.read_repo(SLUG, cwd=tmp_path)
    assert (repo.slug, repo.can_push) == ("ada-example/gizmo", False)


def test_the_account_is_the_login_gh_acts_as(gh, tmp_path):
    gh.answer("user", {"login": gh_kit.LOGIN, "id": 5})
    assert ci_github.read_account(cwd=tmp_path) == gh_kit.LOGIN


def test_a_repo_gh_can_t_see_or_a_read_with_no_network_fails(gh, tmp_path):
    with pytest.raises(ci.ReadFailed) as caught:
        ci_github.read_repo(SLUG, cwd=tmp_path)
    assert ci_github.refusal_of(caught.value) == ci_github.Refusal(404, "Not Found")
    gh.fail("user", "error connecting to api.github.com")
    with pytest.raises(ci.ReadFailed) as offline:
        ci_github.read_account(cwd=tmp_path)
    assert ci_github.refusal_of(offline.value) is None


def test_only_github_com_is_read_whatever_gh_host_says(gh, tmp_path, monkeypatch):
    monkeypatch.setenv("GH_HOST", "git.example.test")
    gh.answer("user", {"login": gh_kit.LOGIN})
    assert ci_github.read_account(cwd=tmp_path) == gh_kit.LOGIN
    assert all(call[1:3] == ["--hostname", "github.com"] for call in gh.calls())


# -- the required checks: case 1, GitHub names them -----------------------------------------


def test_protection_and_rulesets_name_the_checks_with_their_apps(gh, tmp_path):
    gh.answer(PATHS["protection"], gh_kit.protection_body(("test", 15368), ("lint", None)))
    gh.answer(PATHS["rules"], [gh_kit.rule("deletion"),
                               gh_kit.checks_rule(("test", 15368), ("docs", 99))])

    found = required(gh, tmp_path)

    assert found.case == ci_github.NAMED
    assert found.checks == (ci_github.Check("test", 15368, "protection"),
                            ci_github.Check("lint", None, "protection"),
                            ci_github.Check("docs", 99, "ruleset"))


def test_rulesets_alone_name_the_checks_and_every_page_is_read(gh, tmp_path):
    gh.refuse(PATHS["protection"], 404, "Branch not protected")
    gh.answer(PATHS["rules"], [gh_kit.rule("pull_request")],
              [gh_kit.checks_rule(("build", None))])

    found = required(gh, tmp_path)

    assert (found.case, [one.name for one in found.checks]) == (ci_github.NAMED, ["build"])
    assert ["api", "--paginate", "--hostname", "github.com", PATHS["rules"]] in gh.calls()


# -- case 2, GitHub requires none --------------------------------------------------------------


def test_no_protection_and_rulesets_that_ask_for_no_test_require_none(gh, tmp_path):
    gh.refuse(PATHS["protection"], 404, "Branch not protected")
    gh.answer(PATHS["rules"], [gh_kit.rule(kind) for kind in sorted(ci_github.PASSED_OVER)])
    found = required(gh, tmp_path)
    assert (found.case, found.checks, found.is_free_private) == (ci_github.NONE, (), False)
    assert found.why == "GitHub requires no check for main"


def test_protection_with_no_required_checks_requires_none(gh, tmp_path):
    gh.answer(PATHS["protection"], {"enforce_admins": {"enabled": True}})
    gh.answer(PATHS["rules"], [])
    assert required(gh, tmp_path).case == ci_github.NONE


def test_a_free_account_s_private_repo_requires_none_only_with_all_three_answers(gh,
                                                                                 tmp_path):
    gh_kit.free_private(gh)
    found = required(gh, tmp_path)
    assert (found.case, found.is_free_private) == (ci_github.NONE, True)
    assert ["api", "--hostname", "github.com", PATHS["branch"]] in gh.calls()


@pytest.mark.parametrize("branch", [gh_kit.plain_branch(protected=True),
                                    gh_kit.plain_branch(contexts=["test"])])
def test_a_free_refusal_with_a_branch_that_says_protected_is_not_known(gh, tmp_path, branch):
    gh_kit.free_private(gh).answer(PATHS["branch"], branch)
    found = required(gh, tmp_path)
    assert found.case == ci_github.NOT_KNOWN
    assert "says it is protected, names a check" in found.why


def test_a_free_refusal_with_a_branch_read_that_fails_is_not_known(gh, tmp_path):
    gh_kit.free_private(gh).fail(PATHS["branch"], "error connecting to api.github.com")
    assert required(gh, tmp_path).case == ci_github.NOT_KNOWN


@pytest.mark.parametrize("which", ["protection", "rules"])
def test_a_free_refusal_of_one_read_alone_is_not_known(gh, tmp_path, which):
    gh_kit.free_private(gh)
    if which == "protection":
        gh.answer(PATHS["rules"], [])
    else:
        gh.refuse(PATHS["protection"], 404, "Branch not protected")
    found = required(gh, tmp_path)
    assert found.case == ci_github.NOT_KNOWN
    assert "only one of the two reads" in found.why


# -- case 3, they can't be known ---------------------------------------------------------------


@pytest.mark.parametrize("checks", ["bad", {}, 0, False])
def test_protection_with_malformed_checks_is_not_known(gh, tmp_path, checks):
    gh.answer(PATHS["protection"], {"required_status_checks": {"checks": checks}})
    gh.answer(PATHS["rules"], [])
    found = required(gh, tmp_path)
    assert found.case == ci_github.NOT_KNOWN
    assert found.why == "the protection of main gave required checks that can't be read"


@pytest.mark.parametrize(("status", "message"), [
    (403, "Resource not accessible by integration"),
    (404, "Not Found"),
    (403, "Must have admin rights to Repository."),
    (500, "Server Error"),
])
def test_any_other_refusal_of_protection_is_not_known(gh, tmp_path, status, message):
    gh.refuse(PATHS["protection"], status, message)
    gh.answer(PATHS["rules"], [])
    found = required(gh, tmp_path)
    assert found.case == ci_github.NOT_KNOWN
    assert found.why.startswith("GitHub refused the read of the protection of main:")


def test_a_refusal_of_the_rulesets_is_not_known_even_with_protection_read(gh, tmp_path):
    gh.answer(PATHS["protection"], gh_kit.protection_body(("test", None)))
    gh.refuse(PATHS["rules"], 403, "Resource not accessible by integration")
    assert required(gh, tmp_path).case == ci_github.NOT_KNOWN


def test_a_failed_read_of_the_rules_is_not_known(gh, tmp_path):
    gh.fail(PATHS["protection"], "error connecting to api.github.com")
    found = required(gh, tmp_path)
    assert found.case == ci_github.NOT_KNOWN
    assert found.why.startswith("a read of the rules failed:")


@pytest.mark.parametrize(("kind", "why"), [
    ("workflows", "a ruleset asks for required workflows, which Moxi can't read"),
    ("code_scanning", "a ruleset asks for code scanning, which Moxi can't read"),
    ("required_deployments", "a ruleset asks for required deployments, which Moxi can't read"),
    ("file_path_restriction", "a ruleset has a rule of a type Moxi doesn't know: "
                              "file_path_restriction"),
])
def test_a_rule_that_asks_for_tests_unreadably_or_of_an_unknown_type_is_not_known(
        gh, tmp_path, kind, why):
    gh.refuse(PATHS["protection"], 404, "Branch not protected")
    gh.answer(PATHS["rules"], [gh_kit.checks_rule(("test", None)), gh_kit.rule(kind)])
    found = required(gh, tmp_path)
    assert (found.case, found.why) == (ci_github.NOT_KNOWN, why)


def test_a_rules_read_that_prints_no_json_is_not_known(gh, tmp_path):
    gh.refuse(PATHS["protection"], 404, "Branch not protected")
    gh.answer(PATHS["rules"], {"not": "a list"})
    assert required(gh, tmp_path).case == ci_github.NOT_KNOWN


def test_a_branch_name_with_a_slash_is_read_by_its_quoted_path(gh, tmp_path):
    gh.refuse(f"repos/{SLUG}/branches/release%2Fone/protection", 404, "Branch not protected")
    gh.answer(f"repos/{SLUG}/rules/branches/release%2Fone?per_page=100", [])
    assert ci_github.read_required(SLUG, "release/one", cwd=tmp_path).case == ci_github.NONE


def test_the_free_refusal_is_told_by_its_words(gh, tmp_path):
    gh.refuse(PATHS["protection"], 403, FREE_403)
    with pytest.raises(ci.ReadFailed) as caught:
        ci_github.read_repo(SLUG, cwd=tmp_path)
    assert ci_github.refusal_of(caught.value).status == 404
    gh.refuse(PATHS["repo"], 403, FREE_403)
    with pytest.raises(ci.ReadFailed) as refused:
        ci_github.read_repo(SLUG, cwd=tmp_path)
    assert ci_github.refusal_of(refused.value) == ci_github.Refusal(
        403, FREE_403.rstrip("."))


# -- the workflows' states, every page ------------------------------------------------------


def test_every_workflow_s_state_is_read_from_every_page(gh, tmp_path):
    gh.answer(PATHS["workflows"],
              gh_kit.workflows_page((1, ".github/workflows/test.yml", "active"), total=2),
              gh_kit.workflows_page((2, ".github/workflows/docs.yml", "disabled_manually"),
                                    total=2))
    states = ci_github.read_workflow_states(SLUG, cwd=tmp_path)
    assert [(one.path, one.is_active) for one in states] == [
        (".github/workflows/test.yml", True), (".github/workflows/docs.yml", False)]
    by_path = ci_github.states_by_path(states)
    assert by_path[".github/workflows/docs.yml"].state == "disabled_manually"


def test_a_listing_short_of_its_total_is_a_failed_read(gh, tmp_path):
    gh.answer(PATHS["workflows"],
              gh_kit.workflows_page((1, ".github/workflows/test.yml", "active"), total=3))
    with pytest.raises(ci.ReadFailed) as caught:
        ci_github.read_workflow_states(SLUG, cwd=tmp_path)
    assert "gave 1 of 3 workflows" in str(caught.value)


def test_pages_printed_one_after_another_are_each_read():
    argv = ("gh", "api")
    assert ci_github.pages_of(argv, b'[1][2]\n{"a": 3}') == [[1], [2], {"a": 3}]
    with pytest.raises(ci.ReadFailed):
        ci_github.pages_of(argv, b"[1] nope")
    with pytest.raises(ci.ReadFailed):
        ci_github.pages_of(argv, b"  ")


@pytest.mark.parametrize("parameters", [["strict"], "required", 7])
def test_a_rule_whose_parameters_are_not_a_table_is_not_known(gh, tmp_path, parameters):
    gh.refuse(PATHS["protection"], 404, "Branch not protected")
    gh.answer(PATHS["rules"], [{"type": "required_status_checks", "parameters": parameters}])
    found = required(gh, tmp_path)
    assert found.case == ci_github.NOT_KNOWN
    assert found.why == "a ruleset asks for checks with parameters that can't be read"


@pytest.mark.parametrize("protection", [["checks"], "on", 1])
def test_a_free_refusal_with_a_branch_whose_protection_is_not_a_table_is_not_known(
        gh, tmp_path, protection):
    gh_kit.free_private(gh).answer(PATHS["branch"],
                                   {"name": "main", "protected": False,
                                    "protection": protection})
    found = required(gh, tmp_path)
    assert found.case == ci_github.NOT_KNOWN
    assert "can't be read" in found.why


@pytest.mark.parametrize("body", [
    {"protection": []},
    {"protection": ""},
    {"protection": 0},
    {"protection": False},
    {"protection": {"required_status_checks": []}},
    {"protection": {"required_status_checks": ""}},
    {"protection": {"required_status_checks": False}},
    {"protection": {"required_status_checks": {"contexts": "", "checks": []}}},
    {"protection": {"required_status_checks": {"contexts": [], "checks": 0}}},
    {"protection": {"required_status_checks": {"contexts": {}, "checks": []}}},
])
def test_a_free_refusal_with_a_protection_that_is_empty_but_not_null_is_not_known(
        gh, tmp_path, body):
    gh_kit.free_private(gh).answer(PATHS["branch"],
                                   {"name": "main", "protected": False, **body})
    found = required(gh, tmp_path)
    assert found.case == ci_github.NOT_KNOWN
    assert "can't be read" in found.why


@pytest.mark.parametrize("body", [
    {},
    {"protection": None},
    {"protection": {}},
    {"protection": {"required_status_checks": None}},
    {"protection": {"required_status_checks": {"contexts": None, "checks": []}}},
])
def test_a_free_refusal_with_a_protection_missing_or_null_names_none(gh, tmp_path, body):
    gh_kit.free_private(gh).answer(PATHS["branch"],
                                   {"name": "main", "protected": False, **body})
    found = required(gh, tmp_path)
    assert (found.case, found.is_free_private) == (ci_github.NONE, True)
