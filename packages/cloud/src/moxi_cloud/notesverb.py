"""`moxi cloud notes`: pull a notes export into the session, or list them."""

from __future__ import annotations

import json
import os

from . import git, github, marker as marker_mod, notessession, session, watch


def _made(value) -> str:
    from moxi import times
    return times.moment(value) if value else "never"


def _is_remote(env) -> bool:
    return (os.environ if env is None else env).get(session.REMOTE_ENV) == "true"


def run(args, *, env=None, cwd=None, say=print) -> int:
    env = os.environ if env is None else env
    if not _is_remote(env):
        say("moxi cloud notes: runs only inside a Claude Code cloud session")
        return 1
    notessession.cleanup_staging(env)
    try:
        watch.start_background(env, starter="notes")
    except Exception:  # noqa: BLE001
        pass
    present = notessession.find_present(cwd, env)
    markers = [p.marker for p in present]
    rows, made = notessession.catalogue(markers, env)
    by_name = {r.get("name"): r for r in rows if r.get("name")}
    names = list(args.names or [])
    as_json = bool(getattr(args, "json", False))
    if not names:
        for p in present:
            say(f"notes: {p.name} at {p.path}/notes (exported {_made(p.marker.made)})")
        for row in rows:
            if row.get("name") not in {p.name for p in present}:
                where = row.get("repo") or notessession.host_of(row.get("url") or "")
                say(f"notes: {row.get('name')} ({where}, exported {_made(row.get('made'))})")
        return 0
    code = 0
    results = []
    for name in names:
        state, line, path = _one(name, present, by_name, made, env)
        say(line)
        results.append({"name": name, "repo": (by_name.get(name) or {}).get("repo"), "state": state, "path": path, "line": line})
        if state not in ("placed", "cloned"):
            code = 3
    if as_json:
        for r in results:
            say(json.dumps(r))
    return code


def _one(name, present, by_name, made, env):
    # present?
    for p in present:
        if p.name == name:
            return "placed", f"notes: {name} at {p.path}", p.path
    # owner/name or URL given directly
    if "/" in name and not name.startswith("http"):
        # repo form
        for p in present:
            if p.repo and p.repo.lower() == name.lower():
                return "placed", f"notes: {p.name} at {p.path}", p.path
        return "attach", f"attach: {name} (notes of {name})", ""
    if name.startswith("https://"):
        state, path, line = notessession.place_clone(name.rstrip("/").rsplit("/", 1)[-1].removesuffix(".git") or "export", name, env)
        if state == "cloned":
            return "cloned", line + f"; notes at {path}", path
        return state, line, path
    row = by_name.get(name)
    if row is None:
        return "unknown", f"notes: no export named {name} in this session's catalogue (made {_made(made)}); give its repo as owner/name or its URL, or make one on the machine", ""
    if not row.get("made"):
        return "never-exported", f"notes: {name} has never been exported; on the machine: moxi notes export {name}", ""
    if row.get("repo"):
        return "attach", f"attach: {row['repo']} (notes of {name})", ""
    if row.get("url"):
        state, path, line = notessession.place_clone(name, row["url"], env)
        if state == "cloned":
            return "cloned", line, path
        return state, line, path
    return "unknown", f"notes: {name} can't be reached from a session (no GitHub repo and no https url)", ""


def place_one(name, env=None, cwd=None):
    """Setup's one-name path: (state, line, path)."""
    present = notessession.find_present(cwd, env)
    markers = [p.marker for p in present]
    rows, made = notessession.catalogue(markers, env)
    by_name = {r.get("name"): r for r in rows if r.get("name")}
    return _one(name, present, by_name, made, env)


__all__ = ["place_one", "run"]
