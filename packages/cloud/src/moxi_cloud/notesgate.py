"""Register and run the pre-push check in a watched notes clone."""

from __future__ import annotations

from pathlib import Path

from moxi import modules

from .gitpieces import NOTES_GATE

_EVENT = "pre-push"
_UPGRADE = "Update moxi-repo in this session, then run moxi doctor cloud."


def registration(path: str, repo) -> tuple[list[str], str | None]:
    """Register a missing gate or repair its hook if repo can. Return warnings
    and the common git directory of the indexed clone."""
    if not modules.load("repo", interface=6).ok:
        return [f"moxi-repo is too old or can't load the notes push gate. {_UPGRADE}"], None
    common_dir = None
    try:
        status, = repo.status(path)
        common_dir = status["common_dir"] if status["indexed"] else None
        piece = next((piece for piece in status["pieces"] if piece["id"] == NOTES_GATE), None)
        if piece and not piece["enabled"]:
            return [f"the notes push gate is disabled. Run moxi repo git-hooks enable "
                    f"{repo.quote_arg(status['root'])} {NOTES_GATE} to turn it on."], common_dir
        problems = _problems(status)
        writes = None
        if piece is None:
            writes = repo.add(path, NOTES_GATE)
        elif any(problem.refresh for problem in problems):
            writes = repo.refresh(path)
        if writes is not None:
            status, = repo.status(path)
            common_dir = status["common_dir"] if status["indexed"] else None
            problems = _problems(status)
            if not any(piece["id"] == NOTES_GATE for piece in status["pieces"]):
                return [f"the notes push gate isn't registered. {' '.join(writes.problems)} "
                        "Run moxi doctor cloud after fixing the problem."], common_dir
        event = status["events"].get(_EVENT, {})
        lines = [str(problem) for problem in problems]
        if event.get("chain_line") == "needed":
            lines.append("Git doesn't run the notes push gate here. "
                         f"Add this line to {event['hook']}: {event['line']}")
        return lines, common_dir
    except (repo.Failure, OSError) as exc:
        return [f"the notes push gate couldn't be registered or checked ({exc}). "
                "Run moxi doctor cloud after fixing the problem."], common_dir


def _problems(status: dict) -> list:
    return [problem for problem in status["problems"]
            if problem.piece in (None, NOTES_GATE) and problem.event in (None, _EVENT)]


def forget_gone(common_dir: str | None, repo) -> None:
    """Drop an indexed clone only after its common git directory has gone."""
    if common_dir and not Path(common_dir).exists():
        try:
            if repo.indexed_at(common_dir):
                repo.remove(common_dir)
        except (repo.Failure, OSError):
            pass


def pre_push(ctx):
    """Refuse an update when the credentials scanner or push reader is unavailable."""
    repo = modules.load("repo", interface=1).api
    if not any(update.local_ref != "(delete)" for update in ctx.updates):
        return repo.Outcome.ok()
    if not modules.load("repo", interface=6).ok:
        return repo.Outcome.refuse(f"{_UPGRADE} Nothing was pushed.", reason="scan-unavailable")
    if not modules.load("secrets", interface=1).ok:
        return repo.Outcome.refuse(
            "The credentials scan can't run without moxi-secrets. Nothing was pushed.",
            reason="scan-unavailable")
    return repo.Outcome.ok()
