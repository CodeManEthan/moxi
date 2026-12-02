"""Read commit proof before a check runs, through the optional repo module link."""

from __future__ import annotations

from .errors import UnfencedTest, Unmet


def _repo_api():
    """Repo's interface 2 API, or None when the optional link cannot be used."""
    from moxi import modules

    found = modules.load("repo", interface=2)
    return found.api if found.ok and found.api is not None else None


def _problem_fix(problem: str, worktree) -> str:
    """The command named by a proof problem, or the command that repairs its pieces."""
    marker = "; add it with: "
    if marker in problem:
        return problem.split(marker, 1)[1]
    return f"moxi repo git-hooks add {worktree} repo/commit-proof"


def unmet(worktree, target: str | None, tip: str) -> list[Unmet]:
    """Commit-proof conditions that do not hold for ``target..tip``.

    An unavailable optional repo link and an unknown target add no condition.
    """
    if target is None:
        return []
    api = _repo_api()
    if api is None:
        return []
    try:
        proof = api.proof(worktree, f"{target}..{tip}")
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- an optional module's read may fail anyhow
        return [Unmet(f"the commit proof could not be read: {exc}", "moxi doctor repo")]
    if not proof.present:
        return []
    if proof.problem:
        return [Unmet(proof.problem, _problem_fix(proof.problem, worktree))]
    return [Unmet(f"the commit {commit.commit[:12]} has no commit proof", commit.fix)
            for commit in proof.unproved]


__all__ = ["unmet"]
