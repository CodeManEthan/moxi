"""Register and run the pre-push check in a watched notes clone."""

from __future__ import annotations

from pathlib import Path
from subprocess import TimeoutExpired

from moxi import modules

from .gitpieces import NOTES_GATE

_EVENT = "pre-push"
_UPGRADE = "Update moxi-repo in this session, then run moxi doctor cloud."
_CREDENTIALS = ("credentials",)
_UNREADABLE = "Git couldn't read the commits to push."


class _ScanUnavailable(Exception):
    """The credentials scan raised or could not finish."""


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
    """Judge each ref's outgoing commits with the shared push reader and credentials scan."""
    outcome = modules.load("repo", interface=1).api.Outcome
    updates = [update for update in ctx.updates if update.local_ref != "(delete)"]
    if not updates:
        return outcome.ok()
    found = modules.load("repo", interface=6)
    if not found.ok:
        return _failure(outcome, _UPGRADE, "scan-unavailable")
    repo = found.api
    secrets = modules.load("secrets", interface=1)
    if not secrets.ok:
        return _failure(outcome, "The credentials scan needs moxi-secrets.", "scan-unavailable")
    if len(ctx.args) < 2 or not ctx.args[1]:
        return _failure(outcome, "Git didn't give the hook a push address.", "unreadable")
    remote, address = ctx.args[:2]

    def scan(text, place):
        hits = _hits(secrets.api, text, place)
        return ([repo.ScanMatch(hit, hit.line, matched=text[hit.start:hit.end]) for hit in hits],
                False)

    try:
        commits = dict.fromkeys(
            commit for update in updates
            for commit in repo.outgoing(ctx.git, remote, (update,), url=address).commits)
        judged = repo.scan_push(ctx.git, commits, address, scan)
        if judged.incomplete:
            raise _ScanUnavailable
        if judged.findings:
            return _refuse_findings(ctx, outcome, secrets.api, judged.findings)
    except repo.Unanswered as exc:
        return _failure(outcome, "The push address didn't say which commits it has.",
                        "no-answer", f"Run {exc.fix} to see what Git says.")
    except (repo.ReadError, OSError, TimeoutExpired):
        return _failure(outcome, _UNREADABLE, "unreadable")
    except _ScanUnavailable:
        return _failure(outcome, "The credentials scan couldn't finish.", "scan-unavailable")
    return outcome.ok()


def _hits(secrets, text, path):
    try:
        hits = secrets.scan(text, _CREDENTIALS, path=path)
    except Exception as exc:  # noqa: BLE001 -- scanner errors may contain the text it read
        raise _ScanUnavailable from exc
    if any(hit.rule == "unscanned" for hit in hits):
        raise _ScanUnavailable
    return hits


def _saving() -> str:
    from . import watch

    return ("The watcher saves your notes without this push." if watch.watcher_running()
            else "Run moxi doctor cloud.")


def _failure(outcome, line: str, reason: str, *more: str):
    return outcome.refuse(line, "Nothing was pushed.", _saving(), *more, reason=reason)


def _refuse_findings(ctx, outcome, secrets, findings):
    from . import watch

    # A file can have an unsafe name that was already present at the address.
    places = {}
    matched = {finding.matched for finding in findings if finding.matched}
    for finding in findings:
        path = finding.path
        if path is None or path in places:
            continue
        if finding.place != path:
            places[path] = finding.place
        elif (any(value in path for value in matched)
              or _hits(secrets, path, "@path")):
            places[path] = f"file {len(places) + 1} of {finding.commit[:12]}"
        else:
            places[path] = path

    paths = {finding.path for finding in findings}
    file = next(iter(paths)) if len(paths) == 1 else None
    if file is not None and places[file] != file:
        file = None
    lines = []
    for finding in findings:
        place = places.get(finding.path, finding.place)
        if finding.kind == "file" and place == finding.path:
            place = f"{place}:{finding.hit.line}"
        lines.append(f"  {place} credentials/{finding.hit.rule}")
    default = watch._default_ref(ctx.root) if ctx.root else None
    if default and (_hits(secrets, default, "@path") or any(value in default for value in matched)):
        default = None
    fixes = ["Take the value out, run git commit --amend, then push again."]
    if default:
        ref = default.removeprefix("refs/remotes/")
        fixes.append(f"If an older commit holds it, run git reset --soft {ref}, "
                     "commit again, then push.")
    fixes.append("If it is no secret, leave it for the operator to allow on their machine.")
    return outcome.refuse("The push would carry a credential. Nothing was pushed.",
                          *lines, _saving(), *fixes, reason="secret", file=file)
