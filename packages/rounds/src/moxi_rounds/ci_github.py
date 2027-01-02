"""What GitHub says of a repo's CI, read through `gh api` on github.com: the repo and its
visibility, the account `gh` acts as, the checks GitHub requires for a branch, and the
state of each workflow. It only reads.

**How gh is started** is the CI reader's own (`ci`): no shell, the keyring checked first
(`ci.require_auth`), each read bounded by `TIMEOUT_S`, and a read that fails raises
`ci.ReadFailed`. Every read names `--hostname github.com`, so a `GH_HOST` or a company
server gh is signed in to is never read in its place. A listing is read with
`--paginate`, every page of it: the pages gh prints one after another are each read, and
where GitHub gives a total, a listing short of it is a failed read.

**The required checks** (`read_required`) come in one of three cases, as GitHub answers:

1. `NAMED`: branch protection (`repos/OWNER/NAME/branches/BRANCH/protection`) or the
   branch's active rulesets (`repos/OWNER/NAME/rules/branches/BRANCH`) name checks, each
   with the app it must come from where GitHub names one (`Check`).
2. `NONE`: both reads answer and name none, protection with 404 "Branch not protected"
   or with no required checks, the rulesets with none that asks for one. Or the repo is a
   private repo of a free account: both reads are refused with 403 and the words
   `FREE_REFUSAL`, and the plain read of the branch (`repos/OWNER/NAME/branches/BRANCH`)
   says `protected: false` with no required checks. Only all three together count.
3. `NOT_KNOWN`, with why: any other refusal or failed read, one of the two refused for a
   free account and the other not, a plain read of the branch that says it is protected
   or names a check, a ruleset rule that asks for tests in a way that can't be read here
   (`workflows`, `code_scanning`, `required_deployments`), and a rule of a type not known
   here. The rule types that ask for no test (`PASSED_OVER`: reviews, deletion, force
   pushes, linear history, signatures) are passed over.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from urllib.parse import quote

from . import ci, gh_auth, gitreads

HOST = "github.com"
#: How long one read may run, in seconds.
TIMEOUT_S = 30.0
#: The words GitHub refuses both reads of a branch's rules with in a free account's
#: private repo.
FREE_REFUSAL = "Upgrade to GitHub Pro or make this repository public to enable this feature"
#: The words of protection's 404 for a branch that has none.
NOT_PROTECTED = "Branch not protected"

NAMED = "named"
NONE = "none"
NOT_KNOWN = "not known"

#: The ruleset rule types that ask for no test.
PASSED_OVER = frozenset({"deletion", "non_fast_forward", "pull_request",
                         "required_linear_history", "required_signatures"})
#: The ruleset rule types that ask for tests in a way not read here.
UNREAD = {"code_scanning": "code scanning", "required_deployments": "required deployments",
          "workflows": "required workflows"}
REQUIRED_CHECKS = "required_status_checks"

#: The states GitHub gives a workflow that runs.
ACTIVE = "active"

_HTTP = re.compile(r"^(?:gh: )?(?P<message>.*?)\s*\(HTTP (?P<status>\d{3})\)\s*$")


@dataclass(frozen=True)
class Refusal:
    """A read GitHub answered with an HTTP error: its `status` and `message`."""

    status: int
    message: str


@dataclass(frozen=True)
class Repo:
    """A repo as GitHub names it: `slug` (`OWNER/NAME`), `visibility` (`public`,
    `private` or `internal`), its default branch, and whether the account may push
    (None when GitHub did not answer)."""

    slug: str
    visibility: str
    default_branch: str
    can_push: bool | None


@dataclass(frozen=True)
class Check:
    """One check GitHub requires: its `name`, the id of the app it must come from (None
    where any may give it), and `by`, `protection` or `ruleset`."""

    name: str
    app_id: int | None
    by: str


@dataclass(frozen=True)
class Required:
    """The checks GitHub requires for a branch: `case` one of `NAMED`, `NONE` and
    `NOT_KNOWN`, the `checks` named, `why` in words, and whether the repo answered as a
    free account's private repo (`is_free_private`)."""

    case: str
    checks: tuple[Check, ...] = ()
    why: str = ""
    is_free_private: bool = False


@dataclass(frozen=True)
class WorkflowState:
    """One workflow as GitHub lists it: its id, path, name and state."""

    workflow_id: int
    path: str
    name: str
    state: str

    @property
    def is_active(self) -> bool:
        return self.state == ACTIVE


def api_argv(path: str, *, paginate: bool = False) -> tuple[str, ...]:
    """The `gh api` argv that reads `path` on github.com."""
    return ("gh", "api", *(("--paginate",) if paginate else ()), "--hostname", HOST, path)


def _branch(branch: str) -> str:
    return quote(branch, safe="")


def refusal_of(exc: ci.ReadFailed) -> Refusal | None:
    """The HTTP refusal a failed `gh api` read names, or None for any other failure."""
    tail = exc.why.partition(": ")[2] if exc.why.startswith("exited ") else ""
    match = _HTTP.match(tail.strip())
    if match is None:
        return None
    return Refusal(int(match["status"]), match["message"].rstrip(" ."))


def _read(path: str, *, cwd, paginate: bool = False, env=None) -> list:
    """Every JSON page `gh api` printed for `path`, in order."""
    argv = api_argv(path, paginate=paginate)
    options = {} if env is None else {"env": env}
    text = ci._output(argv, cwd=cwd, timeout_s=TIMEOUT_S, **options)  # noqa: SLF001 -- the CI reader owns how gh is started
    return pages_of(argv, text)


def pages_of(argv: Sequence[str], text: bytes | str) -> list:
    """The JSON pages `argv` printed one after another. Raises `ci.ReadFailed` where
    what it printed is not that."""
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    decoder = json.JSONDecoder()
    pages: list = []
    position = 0
    text = text.strip()
    try:
        while position < len(text):
            page, position = decoder.raw_decode(text, position)
            pages.append(page)
            while position < len(text) and text[position].isspace():
                position += 1
    except ValueError:
        raise ci.ReadFailed(argv, "printed something that is not JSON") from None
    if not pages:
        raise ci.ReadFailed(argv, "printed nothing")
    return pages


def _one(path: str, *, cwd, env=None) -> dict:
    pages = _read(path, cwd=cwd, env=env)
    if len(pages) != 1 or not isinstance(pages[0], dict):
        raise ci.ReadFailed(api_argv(path), "printed JSON that is not one object")
    return pages[0]


def read_repo(slug: str, *, cwd) -> Repo:
    """The repo `OWNER/NAME` as GitHub names it now."""
    path = f"repos/{slug}"
    found = _one(path, cwd=cwd)
    name, visibility = found.get("full_name"), found.get("visibility")
    if not isinstance(visibility, str) and isinstance(found.get("private"), bool):
        visibility = "private" if found["private"] else "public"
    branch = found.get("default_branch")
    if not (isinstance(name, str) and isinstance(visibility, str) and isinstance(branch, str)):
        raise ci.ReadFailed(api_argv(path), "gave no full_name, visibility or default_branch")
    allowed = found.get("permissions")
    can_push = allowed.get("push") if isinstance(allowed, dict) else None
    return Repo(slug=name, visibility=visibility.lower(), default_branch=branch,
                can_push=can_push if isinstance(can_push, bool) else None)


def read_account(*, cwd, token: str | None = None) -> str:
    """The login gh acts as on github.com, under `token` if supplied."""
    env = None if token is None else {**gitreads.git_env(), gh_auth.GH_TOKEN_ENV: token}
    login = _one("user", cwd=cwd, env=env).get("login")
    if not isinstance(login, str) or not login:
        raise ci.ReadFailed(api_argv("user"), "gave no login")
    return login


def read_token(login: str, *, cwd) -> str:
    """Read the GitHub CLI token for the named login without showing its output."""
    argv = ("gh", "auth", "token", "--hostname", HOST, "--user", login)
    try:
        raw = ci._output(argv, cwd=cwd, timeout_s=TIMEOUT_S)  # noqa: SLF001 -- the CI reader owns how gh is started
        token = raw.decode("ascii").strip()
    except (ci.ReadFailed, UnicodeError):
        token = ""
    if not token or any(not "!" <= char <= "~" for char in token):
        raise ci.ReadFailed(argv, f"gh couldn't supply a sign-in for {login} on {HOST}")
    return token


def _attempt(path: str, *, cwd, paginate: bool = False) -> list | Refusal:
    try:
        return _read(path, cwd=cwd, paginate=paginate)
    except ci.ReadFailed as exc:
        refused = refusal_of(exc)
        if refused is None:
            raise
        return refused


def _is_free(found: object) -> bool:
    return isinstance(found, Refusal) and found.status == 403 and found.message.startswith(
        FREE_REFUSAL)


def _protection_checks(found: object) -> list[Check] | None:
    if not isinstance(found, dict):
        return None
    wanted = found.get(REQUIRED_CHECKS)
    if wanted is None:
        return []
    if not isinstance(wanted, dict):
        return None
    checks: list[Check] = []
    listed = wanted.get("checks")
    if listed is None:
        listed = []
    if not isinstance(listed, list):
        return None
    for one in listed:
        if not isinstance(one, dict) or not isinstance(one.get("context"), str):
            return None
        app = one.get("app_id")
        checks.append(Check(one["context"], app if isinstance(app, int) else None,
                            "protection"))
    named = {one.name for one in checks}
    contexts = wanted.get("contexts", [])
    if not isinstance(contexts, list) or not all(isinstance(one, str) for one in contexts):
        return None
    checks += [Check(one, None, "protection") for one in contexts if one not in named]
    return checks


def _rule_checks(pages: list) -> list[Check] | str:
    """The checks the rules name, or why they can't be known."""
    checks: list[Check] = []
    for page in pages:
        if not isinstance(page, list):
            return "the read of the rulesets gave something that is not a list of rules"
        for rule in page:
            kind = rule.get("type") if isinstance(rule, dict) else None
            if not isinstance(kind, str):
                return "the read of the rulesets gave a rule with no type"
            if kind in PASSED_OVER:
                continue
            if kind in UNREAD:
                return f"a ruleset asks for {UNREAD[kind]}, which Moxi can't read"
            if kind != REQUIRED_CHECKS:
                return f"a ruleset has a rule of a type Moxi doesn't know: {kind}"
            parameters = rule.get("parameters")
            if not isinstance(parameters, dict):
                return "a ruleset asks for checks with parameters that can't be read"
            wanted = parameters.get(REQUIRED_CHECKS)
            if not isinstance(wanted, list):
                return "a ruleset asks for checks without naming them"
            for one in wanted:
                if not isinstance(one, dict) or not isinstance(one.get("context"), str):
                    return "a ruleset asks for a check without naming it"
                app = one.get("integration_id")
                checks.append(Check(one["context"], app if isinstance(app, int) else None,
                                    "ruleset"))
    return checks


def _plain_names_none(found: object) -> bool:
    if not isinstance(found, dict) or found.get("protected") is not False:
        return False
    protection = found.get("protection")
    protection = {} if protection is None else protection
    if not isinstance(protection, dict):
        return False
    wanted = protection.get(REQUIRED_CHECKS)
    wanted = {} if wanted is None else wanted
    if not isinstance(wanted, dict):
        return False
    return all(wanted.get(one) in (None, []) for one in ("contexts", "checks"))


def _refused(what: str, found: Refusal) -> Required:
    return Required(NOT_KNOWN, why=f"GitHub refused the read of {what}: {found.message} "
                    f"(HTTP {found.status})")


def read_required(slug: str, branch: str, *, cwd) -> Required:
    """The checks GitHub requires for `branch` of the repo `OWNER/NAME`, by the three
    cases this module's text gives."""
    base = f"repos/{slug}/branches/{_branch(branch)}"
    try:
        protection = _attempt(f"{base}/protection", cwd=cwd)
        rules = _attempt(f"repos/{slug}/rules/branches/{_branch(branch)}?per_page=100",
                         cwd=cwd, paginate=True)
    except ci.ReadFailed as exc:
        return Required(NOT_KNOWN, why=f"a read of the rules failed: {exc.why}")
    if _is_free(protection) or _is_free(rules):
        if not (_is_free(protection) and _is_free(rules)):
            return Required(NOT_KNOWN, why="GitHub refused only one of the two reads of the "
                            f"rules for {branch} as for a free account")
        try:
            plain = _one(base, cwd=cwd)
        except ci.ReadFailed as exc:
            return Required(NOT_KNOWN, why=f"the read of {branch} failed: {exc.why}")
        if not _plain_names_none(plain):
            return Required(NOT_KNOWN, why=f"GitHub refused the reads of the rules, and "
                            f"its answer for {branch} says it is protected, names a check for "
                            "it or can't be read")
        return Required(NONE, why=f"GitHub requires no check for {branch}",
                        is_free_private=True)
    if isinstance(protection, Refusal):
        if not (protection.status == 404 and protection.message == NOT_PROTECTED):
            return _refused(f"the protection of {branch}", protection)
        named = []
    else:
        found = _protection_checks(protection[0] if len(protection) == 1 else None)
        if found is None:
            return Required(NOT_KNOWN, why=f"the protection of {branch} gave required "
                            "checks that can't be read")
        named = found
    if isinstance(rules, Refusal):
        return _refused(f"the rulesets of {branch}", rules)
    from_rules = _rule_checks(rules)
    if isinstance(from_rules, str):
        return Required(NOT_KNOWN, why=from_rules)
    checks: list[Check] = []
    for one in (*named, *from_rules):
        if all((one.name, one.app_id) != (had.name, had.app_id) for had in checks):
            checks.append(one)
    if checks:
        return Required(NAMED, tuple(checks), why=f"GitHub requires {len(checks)} "
                        f"check{'s' if len(checks) != 1 else ''} for {branch}")
    return Required(NONE, why=f"GitHub requires no check for {branch}")


def read_workflow_states(slug: str, *, cwd) -> tuple[WorkflowState, ...]:
    """Every workflow GitHub lists for the repo, with its state, from every page."""
    path = f"repos/{slug}/actions/workflows?per_page=100"
    argv = api_argv(path, paginate=True)
    pages = _read(path, cwd=cwd, paginate=True)
    found: list[WorkflowState] = []
    total = None
    for page in pages:
        if not isinstance(page, dict) or not isinstance(page.get("workflows"), list):
            raise ci.ReadFailed(argv, "printed a page with no list of workflows")
        if isinstance(page.get("total_count"), int):
            total = page["total_count"]
        for one in page["workflows"]:
            if not (isinstance(one, dict) and isinstance(one.get("id"), int)
                    and isinstance(one.get("path"), str)
                    and isinstance(one.get("state"), str)):
                raise ci.ReadFailed(argv, f"printed a workflow with no id, path or state: "
                                    f"{one!r}")
            found.append(WorkflowState(one["id"], one["path"], str(one.get("name") or ""),
                                       one["state"]))
    if total is not None and len(found) != total:
        raise ci.ReadFailed(argv, f"gave {len(found)} of {total} workflows")
    return tuple(found)


def states_by_path(states: Sequence[WorkflowState]) -> Mapping[str, WorkflowState]:
    return {one.path: one for one in states}
