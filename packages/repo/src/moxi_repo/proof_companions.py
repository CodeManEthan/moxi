"""Git-hook support pieces that record proof preserved by rewritten commits."""

from __future__ import annotations

from moxi_repo.pieces import Outcome

REPLAY = {
    "event": "post-rewrite",
    "target": "moxi_repo.proof_companions:post_rewrite",
    "fail": "open",
    "order": 50,
    "doc": "Record commit proof preserved by an amend or rebase.",
}

RECORD = {
    "event": "post-commit",
    "target": "moxi_repo.proof_companions:post_commit",
    "fail": "open",
    "order": 50,
    "doc": "Record the proof accepted for a commit that was just made.",
}


def _parents(top: str, commit: str) -> list[str] | None:
    from moxi_repo.gitrun import git

    done = git(top, "rev-list", "--parents", "-n", "1", commit)
    if done.returncode != 0 or not done.stdout.strip():
        return None
    return done.stdout.split()[1:]


def _tree(top: str, commit: str) -> str | None:
    from moxi_repo.gitrun import git

    done = git(top, "rev-parse", f"{commit}^{{tree}}")
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else None


def post_rewrite(ctx) -> Outcome:
    """Record rewritten commits whose old commits and combined change were proved."""
    from moxi_repo.proof_change import change_of
    from moxi_repo.proof_record import _now, append, read

    top = ctx.root
    if not top:
        return Outcome.ok()
    grouped: dict[str, list[str]] = {}
    for line in ctx.stdin.decode("utf-8", "surrogateescape").splitlines():
        fields = line.split()
        if len(fields) >= 2:
            grouped.setdefault(fields[1], []).append(fields[0])
    record = read(top)
    for new, olds in grouped.items():
        if new in record.proved:
            continue
        try:
            if not all(old in record.proved or record.before(top, old) for old in olds):
                continue
            new_parents = _parents(top, new)
            if new_parents is None or len(new_parents) > 1:
                continue
            if len(olds) == 1:
                old_change = change_of(top, olds[0])
            else:
                first_parents = _parents(top, olds[0])
                if first_parents is None or len(first_parents) > 1:
                    continue
                base = first_parents[0] if first_parents else None
                if base is None or any(_parents(top, old) != [previous]
                                       for previous, old in zip(olds, olds[1:])):
                    continue
                old_change = change_of(top, olds[-1], parent=base)
            new_change = change_of(top, new)
            tree = _tree(top, new)
            if not old_change or new_change != old_change or tree is None:
                continue
        except (OSError, RuntimeError):
            continue
        entry = {"commit": new, "tree": tree, "change": new_change, "how": "replay",
                 "from": olds, "at": _now()}
        try:
            append(top, entry)
        except (OSError, RuntimeError, ValueError) as exc:
            return Outcome.record(f"could not append commit proof: {exc}")
        record.proved[new] = entry
    return Outcome.ok()


def post_commit(ctx) -> Outcome:
    """Record a pending commit proof after git has made its commit."""
    from moxi_repo.proof_change import change_of
    from moxi_repo.proof_record import _now, append, take_pending

    if not ctx.git_dir or not ctx.root:
        return Outcome.ok()
    try:
        pending = take_pending(ctx.git_dir)
    except OSError:
        return Outcome.ok()
    if pending is None:
        return Outcome.ok()
    head = ctx.git("rev-list", "--parents", "-n", "1", "HEAD")
    tree = ctx.git("rev-parse", "HEAD^{tree}")
    if head.returncode != 0 or tree.returncode != 0 or not head.stdout.strip():
        return Outcome.ok()
    fields = head.stdout.split()
    commit, parents = fields[0], fields[1:]
    before = pending.get("head")
    matches_parent = (before == "" and not parents) or bool(parents and parents[0] == before)
    if not matches_parent and isinstance(before, str) and before:
        old = ctx.git("rev-list", "--parents", "-n", "1", before)
        if old.returncode == 0 and old.stdout.strip():
            old_parents = old.stdout.split()[1:]
            matches_parent = parents[:1] == old_parents[:1]
    how = pending.get("how")
    if (not matches_parent or tree.stdout.strip() != pending.get("tree")
            or how not in ("line", "committer")):
        return Outcome.ok()
    try:
        change = change_of(ctx.root, commit)
        append(ctx.root, {"commit": commit, "tree": tree.stdout.strip(), "change": change,
                          "how": how, "at": _now()})
    except (OSError, RuntimeError, ValueError) as exc:
        return Outcome.record(f"could not append commit proof: {exc}")
    return Outcome.ok()


__all__ = ["RECORD", "REPLAY", "post_commit", "post_rewrite"]
