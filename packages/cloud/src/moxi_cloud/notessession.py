"""Notes exports inside a cloud session: present clones, the catalogue, and
placing an own-server export by cloning it.

A present export is a git work tree whose top holds a readable marker. Cloud
makes clones only into its notes folder in the VM, through a staging folder
that is placed only when its tip holds a readable marker.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from . import clones, git, marker as marker_mod


@dataclass(frozen=True)
class Present:
    name: str
    path: str
    marker: object
    repo: str | None
    url: str | None


def state_dir(env=None) -> Path:
    from moxi.paths import Layout
    return Layout("cloud").state_dir(env)


def notes_dir(env=None) -> Path:
    return state_dir(env) / "notes"


def staging_dir(env=None) -> Path:
    return state_dir(env) / "staging"


def _repo_of(path: str) -> str | None:
    from moxi import github
    url = git.origin(path)
    return github.repo_of_remote(url) if url else None


def find_present(cwd=None, env=None) -> list[Present]:
    from moxi.paths import home
    roots = clones.roots(cwd or os.getcwd(), home(env))
    extra = notes_dir(env)
    candidates = list(roots)
    if extra.is_dir():
        candidates += [str(p) for p in sorted(extra.iterdir()) if p.is_dir()]
    out: list[Present] = []
    seen = set()
    for cand in candidates:
        real = os.path.realpath(cand)
        if real in seen or not clones.is_work_tree_top(cand):
            continue
        seen.add(real)
        mark = marker_mod.read_marker(cand)
        if mark is None:
            continue
        out.append(Present(mark.name, cand, mark, _repo_of(cand), git.origin(cand)))
    return out


def cleanup_staging(env=None) -> None:
    """Remove staging folders no run holds."""
    from moxi import files

    base = staging_dir(env)
    if not base.is_dir():
        return
    for child in list(base.iterdir()):
        try:
            with files.lock(child / "held", timeout_s=0):
                shutil.rmtree(child, ignore_errors=True)
        except (OSError, RuntimeError, files.LockTimeout):
            continue


def host_of(url: str) -> str:
    try:
        return urlsplit(url).hostname or url
    except ValueError:
        return url


def bound_line(name: str, url: str) -> str:
    host = host_of(url)
    return (f"notes: {name} from {host}; this session can read and write every repo "
            f"the environment's token for {host} can")


def place_clone(name: str, url: str, env=None) -> tuple[str, str, str]:
    """Clone `url` for `name`. Returns (state, path, line)."""
    for present in find_present(env=env):
        if present.url == url:
            return "placed", present.path, f"notes: {present.name} at {present.path}"
    cleanup_staging(env)
    stage_root = staging_dir(env)
    stage_root.mkdir(parents=True, exist_ok=True)
    import tempfile
    from moxi import files

    stage = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=stage_root))
    with files.lock(stage / "held", timeout_s=0):
        target = stage / "clone"
        ran = git.run(["clone", "--quiet", url, str(target)],
                      timeout_s=git.REMOTE_TIMEOUT_S)
        if not ran.ok:
            shutil.rmtree(stage, ignore_errors=True)
            return "clone-failed", "", f"notes: clone of {name} failed: {ran.line()}; the environment needs a network secret for {host_of(url)}"
        mark = marker_mod.read_marker(target)
        if mark is None:
            shutil.rmtree(stage, ignore_errors=True)
            return "not-an-export", "", f"notes: {url} is not a notes export; its clone was removed"
        dest = notes_dir(env) / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            shutil.rmtree(stage, ignore_errors=True)
            return "occupied", str(dest), (f"notes: {name} is already present at {dest}; "
                                            "it was left unchanged")
        shutil.move(str(target), str(dest))
        shutil.rmtree(stage, ignore_errors=True)
        return "cloned", str(dest), bound_line(name, url)


def catalogue(markers, env=None):
    return marker_mod.newest_catalogue(markers, env)


__all__ = ["Present", "bound_line", "catalogue", "cleanup_staging", "find_present",
           "host_of", "notes_dir", "place_clone", "staging_dir", "state_dir"]
