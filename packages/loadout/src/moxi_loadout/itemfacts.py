"""Descriptions, documents and bounded git facts for loadout's page.

The status plan is the source of item paths, descriptions, harness forms and conversion
notes. Git gets one status and one log call per work tree, with the caller's shared
timeout budget. A tree whose read fails gives none of its items git facts.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from moxi_loadout import convert, takes

ITEM_TEXT_BYTES = 256 * 1024
FORM_TEXT_BYTES = 256 * 1024
FILES_MAX = 100
COMMITS_MAX = 5
LOG_COMMITS_MAX = 500


@dataclass
class SourceFacts:
    changed_at: str | None = None
    uncommitted: bool = False
    commits: list[dict] = field(default_factory=list)
    older_commits: int = 0


def _document(source: Path, kind: str) -> Path:
    return source / "SKILL.md" if kind == "skill" and source.is_dir() else source


def _syntax(path: Path | None) -> str:
    """How the text of the file at `path` reads: `toml` for a `.toml` file, else
    `markdown`."""
    return "toml" if path is not None and path.suffix.lower() == ".toml" else "markdown"


def _source_of(done, scope: str, kind: str, name: str) -> Path | None:
    """The file or folder a skill or agent is read from; None for a hook, permission rule
    or MCP server, which is an entry in `loadout.toml` with no file of its own, so it gets
    no document, files or git facts."""
    if kind not in ("skill", "agent"):
        return None
    for want in done.plan.wants:
        if (want.scope, want.kind, want.name) == (scope, kind, name) and want.source is not None:
            return Path(want.source)
    return None


def _description_of(done, scope: str, kind: str, name: str,
                    source: Path | None) -> str | None:
    for want in done.plan.wants:
        if (want.scope, want.kind, want.name) == (scope, kind, name) \
                and want.description is not None:
            return want.description
    if source is None:
        return None
    try:
        if kind == "agent" and convert.is_toml(source):
            value = convert.read_codex(source).get("description")
        else:
            value = convert.read(_document(source, kind))[0].get("description")
    except (OSError, convert.FrontmatterError, RecursionError):
        return None
    return value if isinstance(value, str) else None


def _first_sentence(text: str | None) -> str | None:
    if text is None:
        return None
    plain = " ".join(text.split())
    if not plain:
        return None
    for position, char in enumerate(plain):
        if char in ".!?" and (position + 1 == len(plain) or plain[position + 1].isspace()):
            return plain[:position + 1]
    return plain


def summaries(done, listed: list[dict], git) -> dict:
    """`items` and `strays` for `/api/items`, from one status plan."""
    from moxi_loadout import strays as strays_mod

    entries = []
    sources: list[Path] = []
    for item in listed:
        source = _source_of(done, item["scope"], item["kind"], item["name"])
        description = _description_of(done, item["scope"], item["kind"], item["name"],
                                      source)
        entries.append({"scope": item["scope"], "kind": item["kind"], "name": item["name"],
                        "description": _first_sentence(description),
                        "description_chars": len(description or ""),
                        "changed_at": None, "uncommitted": False, "_source": source})
        if source is not None:
            sources.append(source)
    facts = git_facts(sources, git)
    for entry in entries:
        source = entry.pop("_source")
        found = facts.get(_source_key(source)) if source is not None else None
        if found is not None:
            entry.update(changed_at=found.changed_at, uncommitted=found.uncommitted)

    strays = []
    for stray in done.outcome.strays:
        source = Path(stray.path)
        try:
            name = strays_mod.source_name(stray)
        except strays_mod.Refused:
            continue
        description = _description_of(done, stray.section, stray.kind, name, source)
        strays.append({"harness": stray.harness, "kind": stray.kind, "name": name,
                       "path": stray.path, "description": _first_sentence(description),
                       "description_chars": len(description or ""),
                       "not_taken": strays_mod.not_taken(stray)})
    return {"items": entries, "strays": strays}


def detail(done, section: str, kind: str, name: str, git) -> dict | None:
    """One listed item, global instructions or stray for `/api/item`; None if gone."""
    if section.startswith("stray:"):
        return _stray_detail(done, section.partition(":")[2], kind, name)
    if kind == "global" and name == "global":
        return _global_detail(done, git)
    from moxi_loadout import listing

    listed = {(entry["scope"], entry["kind"], entry["name"])
              for entry in listing.entries_of(done.plan.manifest)}
    if (section, kind, name) not in listed:
        return None
    source = _source_of(done, section, kind, name)
    description = _description_of(done, section, kind, name, source)
    text, truncated = _text(_document(source, kind) if source is not None else None,
                            ITEM_TEXT_BYTES)
    files, more_files = _files(source, kind)
    source_facts = git_facts([source] if source is not None else [], git)
    history = source_facts.get(_source_key(source)) if source is not None else None
    return {
        "section": section, "kind": kind, "name": name, "description": description,
        "description_chars": len(description or ""), "text": text,
        "text_truncated": truncated,
        "syntax": _syntax(_document(source, kind) if source is not None else None),
        "files": files, "more_files": more_files,
        "forms": _forms(done, section, kind, name, source), "parts": [],
        "commits": [] if history is None else history.commits,
        "older_commits": 0 if history is None else history.older_commits,
    }


#: The states, the one that speaks for an item with several rows for a harness first, as
#: the page's `leadFirst` has them.
_LEAD = ("modified", "blocked", "missing", "stale", "would-commit", "bad-source", "partly",
         "ok", "off")


def _forms(done, section: str, kind: str, name: str,
           source: Path | None) -> list[dict]:
    from moxi_loadout import view

    by_harness: dict[str, list[dict]] = {}
    for row, facts in zip(done.outcome.as_json()["rows"], view.row_facts(done)):
        if (row["scope"], row["kind"]) == (section, kind) \
                and (row["name"] == name or name in (facts.get("covers") or ())):
            by_harness.setdefault(row["harness"], []).append({**row, **facts})
    wants = {(want.scope, want.kind, want.name, want.harness): want
             for want in done.plan.wants}
    out = []
    agents_off = kind == "agent" and codex_agents_off()
    for harness in done.plan.harnesses:
        its = sorted(by_harness.get(harness, ()), key=lambda r: _LEAD.index(r["state"]))
        row = its[0] if its else None
        adapter = takes.ROWS.get(harness)
        if row is None and adapter and adapter.hide_absent_forms and harness in done.plan.absent:
            continue
        reasons = dict.fromkeys(r["reason"] for r in its if r["reason"])
        want = wants.get((section, kind, name, harness))
        form_text = None
        form_truncated = False
        form_syntax = "markdown"
        losses: list[str] = []
        if want is not None:
            if want.generated is not None and want.generated[1] is not None:
                form_text, form_truncated = _bytes_text(want.generated[1], FORM_TEXT_BYTES)
                form_syntax = _syntax(Path(want.generated[0]))
            elif source is not None:
                form_text, form_truncated = _text(_document(source, kind), FORM_TEXT_BYTES)
                form_syntax = _syntax(_document(source, kind))
            prefix = f"{harness} agent {name}: "
            losses = [note[len(prefix):] for note in want.notes if note.startswith(prefix)]
        out.append({
            "harness": harness, "form": None if row is None else row["form"],
            "state": "not-given" if row is None else row["state"],
            "reason": "codex agents are off" if harness == "codex" and agents_off
            else ". ".join(reasons),
            "target": None if row is None else row["target"], "text": form_text,
            "text_truncated": form_truncated, "syntax": form_syntax, "losses": losses,
        })
    return out


def codex_agents_off() -> bool:
    import tomllib

    from moxi_loadout import harness

    try:
        data = tomllib.loads((harness.codex_home() / "config.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError, LookupError):
        return False
    agents = data.get("agents")
    return isinstance(agents, dict) and agents.get("enabled") is False


def _stray_detail(done, harness: str, kind: str, name: str) -> dict | None:
    from moxi_loadout import strays

    for stray in done.outcome.strays:
        try:
            stray_name = strays.source_name(stray)
        except strays.Refused:
            continue
        if (stray.harness, stray.kind, stray_name) != (harness, kind, name):
            continue
        source = Path(stray.path)
        description = _description_of(done, stray.section, stray.kind, name, source)
        text, truncated = _text(_document(source, stray.kind), ITEM_TEXT_BYTES)
        files, more_files = _files(source, stray.kind)
        return {"section": "stray", "kind": stray.kind, "name": name,
                "description": description, "description_chars": len(description or ""),
                "text": text, "text_truncated": truncated,
                "syntax": _syntax(_document(source, stray.kind)), "files": files,
                "more_files": more_files, "forms": [], "parts": [], "commits": [],
                "older_commits": 0}
    return None


def _global_detail(done, git) -> dict:
    from moxi_loadout import install

    preview = install.global_preview_of(done.plan, done.run)
    parts = []
    files_by_path = {}
    sources = []
    for file in preview["files"]:
        text = []
        truncated = False
        for path in file["parts"]:
            part_text, cut = _text(Path(path), FORM_TEXT_BYTES)
            if part_text is not None:
                text.append(part_text)
            truncated = truncated or cut
            source = Path(path)
            files_by_path.setdefault(os.fspath(source),
                                     {"path": os.fspath(source), "size_bytes": _size(source)})
            if source not in sources:
                sources.append(source)
        parts.append({"harness": file["harness"], "paths": [os.fspath(p) for p in file["parts"]],
                      "text": "\n\n".join(text), "text_truncated": truncated})
    facts = git_facts(sources, git)
    commits = []
    seen = set()
    older = 0
    for source in sources:
        found = facts.get(_source_key(source))
        older = max(older, 0 if found is None else found.older_commits)
        for commit in [] if found is None else found.commits:
            key = (commit["at"], commit["subject"])
            if key not in seen:
                seen.add(key)
                commits.append(commit)
    commits.sort(key=lambda commit: _instant(commit["at"]), reverse=True)
    files = list(files_by_path.values())
    return {"section": "user", "kind": "global", "name": "global",
            "description": None, "description_chars": 0, "text": None,
            "text_truncated": False, "syntax": "markdown", "files": files[:FILES_MAX],
            "more_files": max(0, len(files) - FILES_MAX), "forms": [], "parts": parts,
            "commits": commits[:COMMITS_MAX],
            "older_commits": older + max(0, len(commits) - COMMITS_MAX)}


def _files(source: Path | None, kind: str) -> tuple[list[dict], int]:
    if source is None:
        return [], 0
    if kind != "skill" or not source.is_dir():
        return ([{"path": os.fspath(source), "size_bytes": _size(source)}]
                if source.exists() else []), 0
    found = []
    for top, dir_names, file_names in os.walk(source, followlinks=False):
        dir_names[:] = sorted(name for name in dir_names
                              if not os.path.islink(os.path.join(top, name)))
        for filename in sorted(file_names):
            path = Path(top) / filename
            if path.is_symlink() or not path.is_file():
                continue
            found.append({"path": os.fspath(path), "size_bytes": _size(path)})
    return found[:FILES_MAX], max(0, len(found) - FILES_MAX)


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _text(path: Path | None, cap_bytes: int) -> tuple[str | None, bool]:
    if path is None:
        return None, False
    try:
        with open(path, "rb") as fh:
            data = fh.read(cap_bytes + 1)
    except OSError:
        return None, False
    return _bytes_text(data, cap_bytes)


def _bytes_text(data: bytes, cap_bytes: int) -> tuple[str, bool]:
    cut = len(data) > cap_bytes
    return data[:cap_bytes].decode("utf-8", "replace"), cut


def _source_key(source: Path | None) -> str:
    return "" if source is None else os.path.normcase(os.path.abspath(source))


def _tree(source: Path) -> Path | None:
    here = source if source.is_dir() else source.parent
    here = Path(os.path.abspath(here))
    for candidate in (here, *here.parents):
        if os.path.lexists(candidate / ".git"):
            return candidate
    return None


def _rel(source: Path, top: Path) -> str | None:
    try:
        relative = os.path.relpath(os.path.abspath(source), os.path.abspath(top))
    except ValueError:
        return None
    if relative == ".." or relative.startswith(".." + os.sep):
        return None
    return relative.replace(os.sep, "/")


def git_facts(sources: list[Path], git) -> dict[str, SourceFacts]:
    """Git facts by source key. A failed tree gives no entries."""
    from moxi_loadout.ignores import GitError

    grouped: dict[Path, list[tuple[Path, str]]] = {}
    for source in dict.fromkeys(Path(p) for p in sources):
        top = _tree(source)
        relative = None if top is None else _rel(source, top)
        if top is not None and relative is not None:
            grouped.setdefault(top, []).append((source, relative))
    out: dict[str, SourceFacts] = {}
    for top, pairs in grouped.items():
        paths = list(dict.fromkeys(relative for _, relative in pairs))
        try:
            status = git.run(top, "--no-optional-locks", "status", "--porcelain", "-z",
                             "--untracked-files=all", "--", *paths)
            log = git.run(top, "--no-optional-locks", "log",
                          f"--max-count={LOG_COMMITS_MAX}", "--format=%x1e%cI%x1f%s%x00",
                          "--name-only", "-z", "--", *paths)
        except GitError:
            continue
        if not status.ok or not log.ok:
            continue
        changed = _status_paths(status.text)
        commits = _commits(log.shown)
        for source, relative in pairs:
            item_commits = [commit for commit, names in commits
                            if any(_covers(relative, path) for path in names)]
            out[_source_key(source)] = SourceFacts(
                changed_at=item_commits[0]["at"] if item_commits else None,
                uncommitted=any(_covers(relative, path) for path in changed),
                commits=item_commits[:COMMITS_MAX],
                older_commits=max(0, len(item_commits) - COMMITS_MAX))
    return out


def _covers(source: str, path: str) -> bool:
    source = source.rstrip("/")
    return path == source or path.startswith(source + "/")


def _status_paths(text: str) -> list[str]:
    out = []
    fields = iter(text.split("\0"))
    for record in fields:
        if len(record) < 4:
            continue
        code, path = record[:2], record[3:]
        if "R" in code or "C" in code:
            next(fields, None)
        out.append(path)
    return out


def _instant(stamp: str) -> datetime:
    """The moment git's `%cI` stamp names, so stamps in different zones compare as
    instants; a stamp that doesn't parse is the earliest moment."""
    try:
        return datetime.fromisoformat(stamp)
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)


def _commits(text: str) -> list[tuple[dict, list[str]]]:
    out: list[tuple[dict, list[str]]] = []
    current: tuple[dict, list[str]] | None = None
    for field in text.split("\0"):
        if field.startswith("\x1e"):
            stamp, _, subject = field[1:].partition("\x1f")
            current = ({"at": stamp, "subject": subject}, [])
            out.append(current)
        elif current is not None and field:
            current[1].append(field.lstrip("\n"))
    return out


__all__ = ["ITEM_TEXT_BYTES", "FORM_TEXT_BYTES", "FILES_MAX", "COMMITS_MAX",
           "SourceFacts", "summaries", "detail", "git_facts", "codex_agents_off"]
