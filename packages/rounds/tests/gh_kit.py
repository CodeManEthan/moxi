"""A stand-in for gh: a Python program started by its argv, found on PATH, that answers
`gh api [--paginate] [--hostname HOST] PATH` from a table the test writes, and records
every argv it was started with. No test that uses it talks to GitHub.

`Gh.answer(path, *pages)` gives the pages GitHub would give for `path`: without
`--paginate` gh prints only the first. `Gh.refuse(path, status, message)` makes the read
end as gh ends a refused one: the body on standard output, `gh: MESSAGE (HTTP STATUS)` on
its error output, exit 1. `Gh.fail(path, said)` makes it fail with no HTTP answer at all,
as with no network. A path with neither is GitHub's 404 "Not Found". `Gh.calls()` is
every argv after `gh`, in order.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from moxi_dev.testing import console_script

_SOURCE = """\
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
with open(os.path.join(here, "gh-calls.jsonl"), "a", encoding="utf-8") as fh:
    fh.write(json.dumps(args) + "\\n")
with open(os.path.join(here, "gh-world.json"), encoding="utf-8") as fh:
    world = json.load(fh)
if not args or args[0] != "api":
    if args[:5] == ["auth", "token", "--hostname", world["host"], "--user"]:
        token = world["tokens"].get(args[5])
        if token is not None:
            sys.stdout.write(token + "\\n")
            sys.exit(0)
    sys.stderr.write("the stand-in has no sign-in for that login\\n")
    sys.exit(2)
paginate, host, words, position = False, "", [], 1
while position < len(args):
    word = args[position]
    if word == "--paginate":
        paginate = True
    elif word == "--hostname":
        position += 1
        host = args[position]
    else:
        words.append(word)
    position += 1
path = words[-1] if words else ""
if host != world.get("host", "github.com"):
    sys.stderr.write("gh: Not Found (HTTP 404)\\n")
    sys.exit(1)
token_login = world["token_logins"].get(os.environ.get("GH_TOKEN"))
if path == "user" and token_login is not None:
    sys.stdout.write(json.dumps({"login": token_login}))
    sys.exit(0)
one = world["paths"].get(path)
if one is None:
    one = {"status": 404, "message": "Not Found"}
if "said" in one:
    sys.stderr.write(one["said"] + "\\n")
    sys.exit(1)
if one.get("status", 200) != 200:
    body = {"message": one["message"], "status": str(one["status"])}
    sys.stdout.write(json.dumps(body))
    sys.stderr.write("gh: %s (HTTP %d)\\n" % (one["message"], one["status"]))
    sys.exit(1)
pages = one["pages"] if paginate else one["pages"][:1]
sys.stdout.write("".join(json.dumps(page) for page in pages))
"""


class Gh:
    """The stand-in, written into `bin_dir` and put first on PATH by `install`."""

    def __init__(self, bin_dir: Path):
        self.bin_dir = Path(bin_dir)
        self.bin_dir.mkdir(parents=True, exist_ok=True)
        self.paths: dict[str, dict] = {}
        self.tokens: dict[str, str] = {}
        self.token_logins: dict[str, str] = {}
        self.host = "github.com"
        console_script(self.bin_dir, "gh", _SOURCE)
        self._save()

    def install(self, monkeypatch) -> Gh:
        monkeypatch.setenv("PATH", f"{self.bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
        monkeypatch.setenv("GH_TOKEN", "stand-in")
        return self

    def _save(self) -> None:
        (self.bin_dir / "gh-world.json").write_text(
            json.dumps({"host": self.host, "paths": self.paths, "tokens": self.tokens,
                        "token_logins": self.token_logins}), encoding="utf-8")

    def token(self, login: str, token: str, *, actual_login: str | None = None) -> Gh:
        self.tokens[login] = token
        self.token_logins[token] = actual_login or login
        self._save()
        return self

    def answer(self, path: str, *pages) -> Gh:
        self.paths[path] = {"status": 200, "pages": list(pages)}
        self._save()
        return self

    def refuse(self, path: str, status: int, message: str) -> Gh:
        self.paths[path] = {"status": status, "message": message}
        self._save()
        return self

    def fail(self, path: str, said: str) -> Gh:
        self.paths[path] = {"said": said}
        self._save()
        return self

    def calls(self) -> list[list[str]]:
        log = self.bin_dir / "gh-calls.jsonl"
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


# -- what GitHub gives, made-up names only -------------------------------------------------

OWNER = "ada-example"
NAME = "gadget"
SLUG = f"{OWNER}/{NAME}"
LOGIN = "ada-example"

FREE_403 = "Upgrade to GitHub Pro or make this repository public to enable this feature."


def repo_body(*, visibility: str = "private", default_branch: str = "main",
              push: bool = True, slug: str = SLUG) -> dict:
    return {"full_name": slug, "visibility": visibility,
            "private": visibility != "public", "default_branch": default_branch,
            "permissions": {"admin": push, "push": push, "pull": True}}


def plain_branch(*, protected: bool = False, contexts=()) -> dict:
    protection = {"enabled": protected,
                  "required_status_checks": {"enforcement_level": "off" if not contexts
                                             else "everyone", "contexts": list(contexts),
                                             "checks": []}}
    return {"name": "main", "protected": protected, "protection": protection}


def protection_body(*checks: tuple[str, int | None]) -> dict:
    return {"required_status_checks": {
        "strict": False, "contexts": [name for name, _app in checks],
        "checks": [{"context": name, "app_id": app} for name, app in checks]},
        "enforce_admins": {"enabled": False}}


def rule(kind: str, **parameters) -> dict:
    found = {"type": kind, "ruleset_source_type": "Repository", "ruleset_id": 7}
    if parameters:
        found["parameters"] = parameters
    return found


def checks_rule(*checks: tuple[str, int | None]) -> dict:
    return rule("required_status_checks", strict_required_status_checks_policy=False,
                required_status_checks=[{"context": name, **(
                    {"integration_id": app} if app is not None else {})}
                    for name, app in checks])


def paths_for(branch: str = "main", slug: str = SLUG) -> dict[str, str]:
    """The paths the reader asks for `branch`."""
    return {"repo": f"repos/{slug}",
            "protection": f"repos/{slug}/branches/{branch}/protection",
            "rules": f"repos/{slug}/rules/branches/{branch}?per_page=100",
            "branch": f"repos/{slug}/branches/{branch}",
            "workflows": f"repos/{slug}/actions/workflows?per_page=100",
            "user": "user"}


def free_private(gh: Gh, branch: str = "main", slug: str = SLUG) -> Gh:
    """GitHub's answers for a free account's private repo with no protection."""
    named = paths_for(branch, slug)
    gh.answer(named["repo"], repo_body(slug=slug))
    gh.refuse(named["protection"], 403, FREE_403)
    gh.refuse(named["rules"], 403, FREE_403)
    gh.answer(named["branch"], plain_branch())
    return gh


def workflows_page(*flows: tuple[int, str, str], total: int | None = None) -> dict:
    return {"total_count": len(flows) if total is None else total,
            "workflows": [{"id": one_id, "path": path, "name": Path(path).stem,
                           "state": state} for one_id, path, state in flows]}
