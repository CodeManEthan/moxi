"""The sessions page's upload handlers: the `/api/uploads/*` routes `moxi_sessions.page`
declares, over `moxi_sessions.uploadruns`. A run that can't take an act is a 422 with
the reason, which names no file the page sent."""

from __future__ import annotations

import threading
from typing import Any

from . import uploadruns
from .page import UPLOAD_CAP_BYTES, lb
from .shape import SHAPE

_COUNT_KEYS = ("added", "updated", "unchanged", "kept", "here", "skipped", "refused")

_swept = False
_swept_lock = threading.Lock()


def _sweep_once() -> None:
    """Sweep stale runs the first time the page server is asked of uploads."""
    global _swept
    with _swept_lock:
        if _swept:
            return
        _swept = True
    try:
        uploadruns.sweep()
    except OSError:
        pass


def formats(call: Any) -> dict[str, Any]:
    """`GET /api/uploads/formats`: each format installed, and the upload route's cap."""
    from .formats import installed

    _sweep_once()
    return {"shape": SHAPE,
            "formats": [{"name": f.name, "line": f.doc} for f in installed().formats],
            "max_file_bytes": UPLOAD_CAP_BYTES}


def open_run(call: Any) -> dict[str, Any]:
    """`POST /api/uploads/open`: a new run's id."""
    try:
        run = uploadruns.open_run()
    except OSError as exc:
        raise lb.Refused(f"the run can't be opened: {exc.strerror or 'an OS error'}") from None
    return {"shape": SHAPE, "run": run}


def add_file(call: Any) -> dict[str, Any]:
    """`POST /api/uploads/file?run=&n=&name=`: the body joins open run `run` as file `n`."""
    query = call.query
    try:
        uploadruns.add_file(query["run"], query["n"], query["name"], call.upload.path)
    except uploadruns.RunError as exc:
        raise lb.Refused(str(exc)) from None
    except OSError:
        raise lb.Refused(f"file {query['n']} couldn't be put in its run's folder") from None
    return {"shape": SHAPE, "run": query["run"], "n": query["n"],
            "size_bytes": call.upload.size_bytes}


def start_run(call: Any) -> dict[str, Any]:
    """`POST /api/uploads/start` with `{"run": ...}`: the run queued and its child
    started."""
    run = call.body["run"]
    try:
        state = uploadruns.start_run(run)
    except uploadruns.RunError as exc:
        raise lb.Refused(str(exc)) from None
    return {"shape": SHAPE, "run": run, "state": state}


def _counts(counts: Any) -> dict[str, int]:
    counts = counts if isinstance(counts, dict) else {}
    return {key: int(counts.get(key) or 0) for key in _COUNT_KEYS}


def runs(call: Any) -> dict[str, Any]:
    """`GET /api/uploads/runs`: every run the record keeps, oldest first."""
    out = []
    for run in uploadruns.runs():
        out.append({
            "run": run["run"], "state": str(run["state"]),
            "opened": run["opened"], "at": run["at"], "why": run["why"],
            "counts": _counts(run["counts"]) if run["counts"] is not None else None,
            "files": [{"n": int(f.get("n") or 0), "formats": list(f.get("formats") or []),
                       "counts": _counts(f.get("counts")),
                       "members": int(f.get("members") or 0),
                       "skipped": int(f.get("skipped") or 0),
                       "refused": int(f.get("refused") or 0),
                       "reasons": list(f.get("reasons") or [])}
                      for f in run["files"] if isinstance(f, dict)]})
    return {"shape": SHAPE, "runs": out}


__all__ = ["add_file", "formats", "open_run", "runs", "start_run"]
