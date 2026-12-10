"""Which uv sources a resolving uv call of `moxi install` and `moxi uninstall` may follow.

A checkout's `[tool.uv.sources]` never decides where a Moxi distribution (`moxi`, or
`moxi-<name>`) comes from; a checkout whose sources name no Moxi distribution installs
as uv would install it; and where the install can't tell, uv fails rather than swaps the
person's moxi. The uv call carries one `--no-sources-package NAME` per name of a set
(`ignored`), decided per requirement it installs:

- a local folder (a path, an editable folder, or a `file://` URL turned into a path the
  same way on every OS, `#subdirectory=` followed): every source name uv may read while
  it builds the folder (`project_sources`): the folder's own `pyproject.toml`'s, its uv
  workspace's (the root, the nearest parent folder whose `pyproject.toml` has
  `[tool.uv.workspace]` and lists the folder as a member, and every member's), and those
  of each local folder a source there points at, read the same way. When no name there
  is a Moxi distribution it adds nothing; when one is, it adds every one of them,
  Moxi-named or not, since uv drops a workspace's membership once any of its sources is
  ignored and then refuses a sibling still sourced from it. A wheel carries no sources
  and a missing path can't be read, so neither adds a name;
- any other direct reference (a git or web URL, a local archive), which can't be read
  ahead: Moxi's own workspace distributions (`workspace_distributions`), derived from the
  catalogue;
- a plain name or a released version: nothing.

When the set holds any name, `moxi` and every Moxi distribution installed here join it.
uv has `--no-sources-package` from `MIN_UV` on.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from . import names
from .cli import normalize

#: The first uv release whose `uv pip install` and `uv tool install` take
#: `--no-sources-package`.
MIN_UV = (0, 9, 26)

FLAG = "--no-sources-package"

#: The line added when uv fails on a call that read a URL requirement with the workspace
#: list: a workspace that list doesn't describe is refused by uv, and its folder installs.
URL_HINT = ("A --from given as a git or other URL is installed without the uv sources of "
            "Moxi's own distributions; if uv says a distribution is not a workspace "
            "member, clone the repository and give the module's folder to --from.")

#: The line added when a uv tool environment whose call skips sources fails on a third-party
#: workspace module given as a folder: the skip drops that workspace's membership.
WORKSPACE_HINT = ("This uv tool environment skips the uv sources of Moxi's distributions "
                  "(the no-sources-package list in its receipt), and with any source "
                  "skipped uv drops a workspace's membership, so a module given as a "
                  "folder whose workspace siblings come from its workspace can't be "
                  "installed here; install that module into a separate uv tool "
                  "environment.")


def is_moxi_distribution(name: str) -> bool:
    """`moxi`, or a distribution in Moxi's namespace (`moxi-<module>`)."""
    name = normalize(name)
    if name == names.HARNESS:
        return True
    prefix = f"{names.HARNESS}-"
    return name.startswith(prefix) and names.is_module_name(name[len(prefix):])


def workspace_distributions(listed=None) -> list[str]:
    """The distributions of Moxi's own workspace: `moxi`, `moxi-dev` and every module's in
    the catalogue (`listed`, or the one in effect), sorted."""
    from . import catalogue

    if listed is None:
        try:
            listed = catalogue.load()
        except (OSError, catalogue.CatalogueError):
            listed = None
    found = {names.HARNESS, f"{names.HARNESS}-dev"}
    if listed is not None:
        found |= {normalize(entry.distribution) for entry in listed.entries}
    return sorted(found)


def installed() -> set[str]:
    """The Moxi distributions installed in the environment this process runs in."""
    from importlib.metadata import distributions

    found = set()
    for dist in distributions():
        name = dist.metadata["Name"] if dist.metadata else None
        if isinstance(name, str) and is_moxi_distribution(name):
            found.add(normalize(name))
    return found


@dataclass
class Ignored:
    """The names a uv call ignores the sources of, and whether a URL requirement put the
    workspace list in."""

    names: list[str]
    by_url: bool = False

    def flags(self) -> list[str]:
        out: list[str] = []
        for name in self.names:
            out += [FLAG, name]
        return out


def ignored(reqs, *, have=None) -> Ignored:
    """The set for a uv call that installs `reqs` (`moxi.install.Req`s). `have` is the
    installed Moxi distributions, read here when not given."""
    found: set[str] = set()
    by_url = False
    for req in reqs:
        kind, path = _local(req)
        if kind == "dir":
            declared = project_sources(path)
            if any(is_moxi_distribution(name) for name in declared):
                found |= declared
        elif kind == "unread":
            found |= set(workspace_distributions())
            by_url = True
    if not found:
        return Ignored([])
    found.add(names.HARNESS)
    found |= installed() if have is None else {normalize(n) for n in have}
    return Ignored(sorted(found), by_url=by_url)


def has_plain_workspace(reqs) -> bool:
    """Whether a requirement of `reqs` is a local folder that is a member of a uv workspace
    whose reach names no Moxi distribution: a folder uv installs only while no source is
    skipped."""
    for req in reqs:
        kind, path = _local(req)
        if kind != "dir":
            continue
        table = _uv_table(path / "pyproject.toml")
        if table is None or not _workspace(Path(os.path.realpath(path)), table):
            continue
        if not any(is_moxi_distribution(name) for name in project_sources(path)):
            return True
    return False


def _local(req) -> tuple[str, Path | None]:
    """What a requirement installs from: ("dir", path), "none" (an index name, a
    wheel, a path that isn't there) or "unread" (a reference not read ahead)."""
    if req.editable:
        path = Path(req.editable)
    elif not req.url:
        return "none", None
    else:
        path = file_path(req.url)
        if path is None:
            return "unread", None
    if path.is_dir():
        return "dir", path
    if not path.exists() or path.suffix.lower() == ".whl":
        return "none", None
    return "unread", None


def file_path(url: str) -> Path | None:
    """The local path a `file:` URL names, its `#subdirectory=` followed; None for any
    other URL. `file:///C:/x` is `C:\\x` on Windows."""
    from urllib.parse import parse_qsl, urlsplit
    from urllib.request import url2pathname

    parts = urlsplit(url)
    if parts.scheme.lower() != "file":
        return None
    where = parts.path
    if parts.netloc and parts.netloc.lower() != "localhost":
        where = f"//{parts.netloc}{where}"
    path = Path(url2pathname(where))
    subdirectory = dict(parse_qsl(parts.fragment)).get("subdirectory")
    return path / subdirectory if subdirectory else path


def project_sources(project_dir: Path) -> set[str]:
    """The `[tool.uv.sources]` names uv may read when it builds `project_dir`, normalized:
    its `pyproject.toml`'s, its uv workspace's (the root's and every member's), and, for
    each source that is a local folder, that folder's, read the same way; each folder is
    read once. None when `project_dir` has no readable `pyproject.toml`."""
    found: set[str] = set()
    seen: set[str] = set()
    # (a folder to read, whether its workspace has already been read)
    todo: list[tuple[Path, bool]] = [(Path(project_dir), False)]
    while todo:
        here, known = todo.pop()
        here = Path(os.path.realpath(here))
        key = os.path.normcase(str(here))
        if key in seen:
            continue
        seen.add(key)
        table = _uv_table(here / "pyproject.toml")
        if table is None:
            continue
        found |= _source_names(table)
        todo += [(path, False) for path in _local_sources(here, table)]
        if not known:
            todo += [(path, True) for path in _workspace(here, table)]
    return found


def _uv_table(pyproject: Path) -> dict | None:
    import tomllib

    try:
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    tool = data.get("tool")
    table = tool.get("uv") if isinstance(tool, dict) else None
    return table if isinstance(table, dict) else {}


def _source_names(table: dict) -> set[str]:
    sources = table.get("sources")
    if not isinstance(sources, dict):
        return set()
    return {normalize(name) for name in sources if isinstance(name, str)}


def _local_sources(project_dir: Path, table: dict) -> list[Path]:
    """The local folders the `path` sources of `table` (read from `project_dir`) name."""
    sources = table.get("sources")
    if not isinstance(sources, dict):
        return []
    found = []
    for spec in sources.values():
        for each in spec if isinstance(spec, list) else [spec]:
            where = each.get("path") if isinstance(each, dict) else None
            if isinstance(where, str) and (project_dir / where).is_dir():
                found.append(project_dir / where)
    return found


def _workspace(project_dir: Path, table: dict) -> list[Path]:
    """The root and the members of the uv workspace `project_dir` belongs to: its own when
    `table` declares one, else that of the nearest parent declaring one that lists it as a
    member; none when there is no such workspace."""
    if isinstance(table.get("workspace"), dict):
        return [project_dir, *_members(project_dir, table["workspace"])]
    for parent in project_dir.parents:
        root = _uv_table(parent / "pyproject.toml")
        if root is None or not isinstance(root.get("workspace"), dict):
            continue
        members = _members(parent, root["workspace"])
        want = os.path.normcase(str(project_dir))
        if any(os.path.normcase(str(member)) == want for member in members):
            return [parent, *members]
        break
    return []


def _members(root: Path, workspace: dict) -> list[Path]:
    """The folders the workspace's `members` globs match and its `exclude` globs don't,
    each with a `pyproject.toml`, as real paths."""
    import glob

    def matches(key: str) -> dict[str, Path]:
        patterns = workspace.get(key)
        if not isinstance(patterns, list):
            return {}
        found = {}
        for pattern in patterns:
            if not isinstance(pattern, str):
                continue
            for hit in glob.glob(os.path.join(glob.escape(str(root)), pattern)):
                real = os.path.realpath(hit)
                found[os.path.normcase(real)] = Path(real)
        return found

    excluded = matches("exclude")
    return [path for key, path in matches("members").items()
            if key not in excluded and (path / "pyproject.toml").is_file()]


def uv_version(uv: str) -> tuple[int, ...] | None:
    """The version `uv --version` reports, or None when it can't be read."""
    import re
    import subprocess

    try:
        done = subprocess.run([uv, "--version"], capture_output=True, text=True,
                              timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.search(r"\b(\d+)\.(\d+)\.(\d+)", done.stdout or "")
    return tuple(int(part) for part in found.groups()) if found else None


def uv_too_old(uv: str) -> str | None:
    """Why `uv` can't take `--no-sources-package`, or None when it can or its version
    can't be read (uv then speaks for itself)."""
    have = uv_version(uv)
    if have is None or have >= MIN_UV:
        return None
    need = ".".join(map(str, MIN_UV))
    return (f"this install keeps a checkout's uv sources away from Moxi's distributions "
            f"with {FLAG}, which uv has from {need} on; {uv} is "
            f"{'.'.join(map(str, have))}. Update uv and run the command again.")


__all__ = ["FLAG", "MIN_UV", "URL_HINT", "WORKSPACE_HINT", "Ignored", "file_path",
           "has_plain_workspace", "ignored", "installed", "is_moxi_distribution",
           "project_sources", "uv_too_old", "uv_version", "workspace_distributions"]
