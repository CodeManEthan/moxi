"""`moxi-dev shots`: screenshots of the pages a change touches in a Moxi checkout, and
their index, for `moxi rounds render`.

It writes the set a project's render command writes (the rounds README, "The render
index"): the PNGs and `index.json`, version 1, in `--out`. Which pages:

1. **Changed modules.** A path changed between `--since` and HEAD under a package's
   `web/` or `src/<name>/web/` folder, or its `src/<name>/page.py` or `pagehandlers.py`,
   or a Python file under its `tests/` folder that holds a `render` mark at HEAD,
   names its package (`check.pick`) and so the modules it declares. Their pages are the
   package's tests marked `render`, each shot by `ui_render`. A merge on the line
   changes only the paths where it differs from the merged side as well
   (`changed_since`), so a merge of the target brings in none of the target's changes.
2. **Shared kit.** A changed path under `packages/ui/web/` or
   `packages/ui/src/moxi_ui/web/` can move every page: a sample of the other modules'
   render tests in the band's order (`group`, then `order`, read from the module's
   announcement), up to `--max-pages` pages. A module a run already shot is left out of
   the sample; the pages and modules past the cap go under `left_out`.
3. **Named.** Each page of `--pages` (`<module>` or `<module>:<route>`) is shot by its
   package's render tests, whatever the cap says. One whose module no package declares,
   or that no render test shoots, goes under `missing` with why.

**At the base** (`--at base`) a named page is shot by the test the tip's set shot it
with, where the base holds that test: the tip's index is the `index.json` in the folder
above `--out` (`moxi rounds render` keeps a base set in its tip set's `base` folder), its
page's record names the test (`test`), and the package is the first of that index's runs
whose directory holds the test's file with its function at the base. A page shot so goes
in no other run. A named page the tip's index names no test for, or whose test the base
lacks or that did not shoot it, is shot by its package's render tests as above.

A changed module none of whose render tests shot a page is shot on an empty shell
(`empty_page/test_empty_page.py`, run in moxi-dev's own directory), marked `data = "empty"`.
Only pages whose `module` a workspace package declares are kept; a record for an
undeclared module (such as a test fixture) is ignored and takes no slot.

Each package's render tests run in its own directory, `pytest -m render --ui-shots DIR`
with the widths and the pages asked for, in the check's environment, so the package's
own conftest and the test kit's fence hold as in any check. Each run shoots into a
folder of its own in the system's temp directory, since the fence refuses a test's write
into Moxi's own folders, where a set is kept; the runner moves the shots into `--out`
and removes the folder.

It exits 0 whenever it wrote the index, whatever the shots show or the clipped-text
reads found; 1 when a package's run failed before it shot any page, or the index could
not be written; 2 when it could not start (no workspace, a bad option, a git read that
failed).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from moxi import git
from moxi_dev import check, gitcalls

#: The file the index is written to, in `--out`, and the index's version.
INDEX_FILE = "index.json"
INDEX_VERSION = 1
#: Where a changed path changes the shared kit or shell every page draws with.
SHARED_KIT = ("packages/ui/web/", "packages/ui/src/moxi_ui/web/")
#: A module's files, beside its `web/` folder, whose change changes its page.
PAGE_FILES = ("page.py", "pagehandlers.py")
#: The test that shoots a module's page on an empty shell, run in moxi-dev's directory.
#: Its folder is no package, so no import of moxi-dev's modules loads pytest.
EMPTY_PAGE_TEST = Path(__file__).with_name("empty_page") / "test_empty_page.py"
#: The band's groups, in the band's order; a wrong or absent one reads `setup`, 500.
GROUPS = ("daily", "setup")
DEFAULT_GROUP = "setup"
DEFAULT_ORDER = 500
#: pytest's exit code when it ran no test.
NO_TESTS = 5
#: The lines of a failed run's output kept in what the runner prints.
TAIL_LINES = 20

_RENDER_MARK = re.compile(rb"\bpytest\s*\.\s*mark\s*\.\s*render\b")
_GROUP = re.compile(r"""["']group["']\s*:\s*["']([a-z]+)["']""")
_ORDER = re.compile(r"""["']order["']\s*:\s*(\d+)""")
#: A test's or its class's name in a pytest node id: what follows `::`, its parameters cut.
_NODE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

#: Runs `cmd` from `cwd` with `env` and returns its exit code and output. Tests
#: replace it.
Runner = Callable[[Sequence[str], Path, Mapping[str, str]], tuple[int, str]]


class ShotsError(Exception):
    """The runner can't start; the message says why."""


@dataclass(frozen=True)
class Module:
    """A Moxi module a workspace package declares, with its place in the band."""

    name: str
    package: check.Package
    group: str = DEFAULT_GROUP
    order: int = DEFAULT_ORDER
    has_render_test: bool = False

    def band_key(self) -> tuple[int, int, str]:
        return GROUPS.index(self.group), self.order, self.name


@dataclass(frozen=True)
class Request:
    """What a run is asked for: the run's own words for the index, and the pages."""

    since: str
    head: str
    round_name: str = ""
    stage: str = ""
    shot_at: str = "tip"
    widths: tuple[int, ...] = (390, 1280, 1440, 1920)
    dark_widths: tuple[int, ...] = (1280,)
    pages: tuple[str, ...] = ()
    max_pages: int = 6


@dataclass
class Taken:
    """What the runs took so far: the pages shot, by name, the pages left out and
    missing, each package's runs and the first run that failed with no page."""

    pages: dict[str, dict] = field(default_factory=dict)
    left_out: list[dict] = field(default_factory=list)
    missing: list[dict] = field(default_factory=list)
    runs: list[dict] = field(default_factory=list)
    failed: str | None = None
    work_dirs: list[Path] = field(default_factory=list)

    def modules(self) -> set[str]:
        return {page["module"] for page in self.pages.values()}


def _run(cmd: Sequence[str], cwd: Path, env: Mapping[str, str]) -> tuple[int, str]:
    try:
        done = subprocess.run(list(cmd), cwd=cwd, env=dict(env), capture_output=True,
                              encoding="utf-8", errors="replace")
    except OSError as exc:
        return 127, f"could not run {cmd[0]} ({exc})"
    return done.returncode, done.stdout + done.stderr


def modules_of(packages: Sequence[check.Package]) -> list[Module]:
    """The modules `packages` declare (`moxi.modules` entry points), each with its
    page's `group` and `order` read from its announcement's source, and whether its
    package has a test marked `render`."""
    found = []
    for package in packages:
        try:
            data = tomllib.loads((package.path / "pyproject.toml").read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            continue
        declared = data.get("project", {}).get("entry-points", {}).get("moxi.modules", {})
        has_render_test = _has_render_test(package.path / "tests")
        for name, target in sorted(declared.items()):
            group, order = _band_place(package.path, str(target))
            found.append(Module(name=name, package=package, group=group, order=order,
                                has_render_test=has_render_test))
    return found


def _has_render_test(tests_dir: Path) -> bool:
    for path in sorted(tests_dir.rglob("*.py")) if tests_dir.is_dir() else ():
        try:
            if _RENDER_MARK.search(path.read_bytes()):
                return True
        except OSError:
            continue
    return False


def is_render_test_path(root: Path, path: str) -> bool:
    """Whether `path` is a Python file under a package's `tests/` folder whose text in
    the checkout at `root` holds a `render` mark: a test that shoots its page."""
    parts = path.split("/")
    if parts[0] != "packages" or len(parts) < 4 or parts[2] != "tests" \
            or not path.endswith(".py"):
        return False
    try:
        return _RENDER_MARK.search((root / path).read_bytes()) is not None
    except OSError:
        return False


def _band_place(package_dir: Path, target: str) -> tuple[str, int]:
    """The `group` and `order` the announcement `target` (`moxi_x.module`) gives its
    page, read from its source; `setup` and 500 for a wrong or absent one."""
    source = package_dir / "src" / Path(*target.split(":")[0].split(".")).with_suffix(".py")
    try:
        text = source.read_text(encoding="utf-8")
    except OSError:
        return DEFAULT_GROUP, DEFAULT_ORDER
    group, order = _GROUP.search(text), _ORDER.search(text)
    if group is None or group.group(1) not in GROUPS or order is None \
            or int(order.group(1)) > 999:
        return DEFAULT_GROUP, DEFAULT_ORDER
    return group.group(1), int(order.group(1))


def is_page_path(path: str) -> bool:
    """Whether `path` is a module's page code: under a package's `web/` or
    `src/<name>/web/` folder, or its `src/<name>/page.py` or `pagehandlers.py`."""
    parts = path.split("/")
    if parts[0] != "packages" or len(parts) < 4:
        return False
    if parts[2] == "web":
        return True
    return parts[2] == "src" and len(parts) >= 5 and (
        (parts[4] == "web" and len(parts) > 5) or (len(parts) == 5 and parts[4] in PAGE_FILES))


def _refusal(answer: git.Answer, what: str) -> ShotsError:
    if answer.state == git.NOT_RUN:
        return ShotsError(f"could not run git ({answer.error})")
    return ShotsError(f"git {what}: {gitcalls.words(answer)}")


def _git(root: Path, *args: str, what: str) -> git.Answer:
    return gitcalls.read(root, *args, refusal=lambda answer: _refusal(answer, what))


def _diff(root: Path, one: str, other: str) -> set[str]:
    out = _git(root, "diff", "--name-only", "--no-renames", "-z", one, other,
               what=f"diff {one} {other}").text
    return {name for name in out.split("\0") if name}


def changed_since(root: Path, rev: str) -> list[str]:
    """The paths the commits from `rev` to HEAD change, sorted: those that differ between
    the two and that a commit of HEAD's first-parent line since `rev` changed on its own.
    A commit's own change is its diff against its first parent; a merge's is only the
    paths where it differs from each merged parent as well, so a merge of the target
    brings none of the target's own changes, and a conflict it resolves in a path is its
    own. Where `rev` is no ancestor of HEAD, the paths that differ between the two."""
    paths = _diff(root, rev, "HEAD")
    if not paths:
        return []
    ancestor = gitcalls.answered(root, "merge-base", "--is-ancestor", rev, "HEAD",
                                 refusal=lambda answer: _refusal(answer, "merge-base"))
    if ancestor.code != 0:
        return sorted(paths)
    line = _git(root, "rev-list", "--first-parent", "--parents", f"{rev}..HEAD",
                what=f"rev-list {rev}..HEAD").text
    own: set[str] = set()
    for commit, *parents in (entry.split() for entry in line.splitlines() if entry):
        found = _diff(root, parents[0], commit)
        for merged in parents[1:]:
            found &= _diff(root, merged, commit)
        own |= found
    return sorted(paths & own)


def head_of(root: Path) -> str:
    """The commit HEAD names in `root`."""
    return _git(root, "rev-parse", "HEAD", what=f"rev-parse HEAD in {root}").line


def _pytest_args(request: Request, work_dir: Path, pages: Sequence[str]) -> list[str]:
    args = ["-m", "pytest", "-m", "render", "-p", "no:cacheprovider",
            f"--ui-shots={work_dir}",
            "--ui-shot-widths=" + ",".join(map(str, request.widths)),
            "--ui-shot-dark-widths=" + ",".join(map(str, request.dark_widths))]
    if pages:
        args.append("--ui-shot-pages=" + ",".join(pages))
    return args


def shoot_package(*, python: Path, env: Mapping[str, str], run: Runner,
                  work_dirs: list[Path], request: Request, cwd: Path, label: str,
                  pages: Sequence[str] = (), tests: Sequence[str] = ()
                  ) -> tuple[int, str, list[dict]]:
    """Run the render tests in `cwd` (`tests`, or the package's own) into a new temp
    folder, added to `work_dirs`, shooting `pages` (every page when none); returns the
    exit code, the output and the records of the pages shot, by page name, with their
    files still in that folder (`_work`)."""
    work_dir = Path(tempfile.mkdtemp(prefix=f"moxi-shots-{label}-")) / "shots"
    work_dirs.append(work_dir.parent)
    code, output = run([str(python), *_pytest_args(request, work_dir, pages), *tests],
                       cwd, env)
    records = []
    for path in sorted(work_dir.glob("*.json")) if work_dir.is_dir() else ():
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(record, dict) and isinstance(record.get("page"), str):
            records.append({**record, "_work": str(work_dir)})
    return code, output, sorted(records, key=lambda record: record["page"])


def _files_of(record: Mapping) -> list[str]:
    return [name for shot in record.get("shots", []) if isinstance(shot, Mapping)
            for name in shot.get("files", []) if isinstance(name, str)]


def _keep(taken: Taken, out_dir: Path, record: dict, *, why: str, data: str | None = None
          ) -> None:
    """Move a shot page's files from its run's folder into `out_dir` and list it, unless
    an earlier run shot the same page."""
    work_dir = Path(record.pop("_work"))
    if record["page"] in taken.pages:
        return
    for name in _files_of(record):
        source = work_dir / name
        if source.is_file():
            shutil.move(source, out_dir / name)
    record["why"] = why
    if data is not None:
        record["data"] = data
    taken.pages[record["page"]] = record


def _declared_records(records: Sequence[dict], declared: Collection[str]) -> list[dict]:
    """Only the shot records whose `module` is declared by the workspace."""
    return [record for record in records
            if isinstance(record.get("module"), str) and record["module"] in declared]


def _ran(taken: Taken, label: str, code: int, output: str, records: Sequence, *,
         has_shots: bool = False) -> bool:
    """Record a run; False, naming it in `taken.failed`, when it failed before any
    page was shot."""
    taken.runs.append({"package": label, "exit_code": code, "pages": len(records)})
    if code in (0, NO_TESTS) or records or has_shots:
        return True
    tail = "\n".join(output.strip().splitlines()[-TAIL_LINES:])
    taken.failed = f"{label}'s render tests failed before any shot (exit {code}):\n{tail}"
    return False


def holds_test(package_dir: Path, test: str) -> bool:
    """Whether the package at `package_dir` holds the test whose pytest node id, from the
    package's directory, is `test` (`tests/test_x.py::test_y`): its file, and in it a
    `def` or `class` of each name the id gives after the file."""
    file_part, *names = test.split("::")
    parts = file_part.split("/")
    if not names or not file_part.endswith(".py") or any(part in ("", ".", "..")
                                                         for part in parts):
        return False
    try:
        text = (package_dir / Path(*parts)).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    for name in names:
        bare = _NODE_NAME.match(name)
        if bare is None or re.search(rf"^[ \t]*(?:async[ \t]+)?(?:def|class)[ \t]+"
                                     rf"{re.escape(bare.group(0))}\b", text,
                                     re.MULTILINE) is None:
            return False
    return True


def tip_tests(out_dir: Path, pages: Sequence[str], dirs: Mapping[str, check.Package]
              ) -> dict[str, tuple[str, str]]:
    """For a base run into `out_dir`, each of `pages` the tip's index (`index.json` in the
    folder above `out_dir`) names a test for that the base holds: its package's directory
    and the test's node id. Empty when that index can't be read or is not a tip's."""
    try:
        index = json.loads((out_dir.parent / INDEX_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(index, dict) or index.get("version") != INDEX_VERSION \
            or index.get("at") != "tip":
        return {}
    runs = [run.get("package") for run in index.get("runs") or ()
            if isinstance(run, Mapping)]
    ran = [one for one in dict.fromkeys(runs) if isinstance(one, str) and one in dirs]
    tests = {record["page"]: record["test"] for record in index.get("pages") or ()
             if isinstance(record, Mapping) and isinstance(record.get("page"), str)
             and isinstance(record.get("test"), str) and record.get("data") != "empty"}
    found = {}
    for page in pages:
        test = tests.get(page)
        package_dir = next((one for one in ran if test and holds_test(dirs[one].path, test)),
                           None)
        if test and package_dir is not None:
            found[page] = (package_dir, test)
    return found


def take(root: Path, out_dir: Path, request: Request, *, python: Path,
         env: Mapping[str, str], run: Runner = _run, say: Callable[[str], None] = print
         ) -> Taken:
    """Shoot the pages `request` asks for and the commits since `request.since` change
    into `out_dir` (see the module doc); returns what was taken. Writes no index, and
    leaves none of the runs' own folders."""
    taken = Taken()
    try:
        return _take(taken, root, out_dir, request, python=python, env=env, run=run, say=say)
    finally:
        for work_dir in taken.work_dirs:
            shutil.rmtree(work_dir, ignore_errors=True)


def _take(taken: Taken, root: Path, out_dir: Path, request: Request, *, python: Path,
          env: Mapping[str, str], run: Runner, say: Callable[[str], None]) -> Taken:
    try:
        packages = check.load_workspace(root)
    except check.CheckError as exc:
        raise ShotsError(str(exc)) from exc
    modules = modules_of(packages)
    by_name = {module.name: module for module in modules}
    paths = changed_since(root, request.since)
    page_paths = [path for path in paths if (is_page_path(path)
                                             and not path.startswith(SHARED_KIT))
                  or is_render_test_path(root, path)]
    shared = any(path.startswith(SHARED_KIT) for path in paths)
    picked = {package.dir for package in check.pick(packages, page_paths,
                                                    with_dependents=False)}
    changed = [module for module in modules if module.package.dir in picked]
    out_dir.mkdir(parents=True, exist_ok=True)
    shoot = dict(python=python, env=env, run=run, work_dirs=taken.work_dirs,
                 request=request)

    dirs = {package.dir: package for package in packages}
    declared = frozenset(by_name)
    named = list(dict.fromkeys(request.pages))
    if request.shot_at == "base":
        # Each test of the tip's set to run once, for the named pages it shot there.
        followed: dict[tuple[str, str], list[str]] = {}
        for name, key in tip_tests(out_dir, [name for name in named if name.partition(
                ":")[0] in by_name], dirs).items():
            followed.setdefault(key, []).append(name)
        for (package_dir, test), pages in followed.items():
            say(f"shots: {package_dir}'s {test}, as at the tip, for {', '.join(pages)}")
            code, output, records = shoot_package(cwd=dirs[package_dir].path,
                                                  label=package_dir, pages=pages,
                                                  tests=[test], **shoot)
            kept = _declared_records(records, declared)
            if not _ran(taken, package_dir, code, output, kept, has_shots=bool(records)):
                return taken
            for record in kept:
                _keep(taken, out_dir, record, why="named")

    # Each package to run once: every page of a changed one, the named pages of another.
    plan: dict[str, list[str] | None] = {module.package.dir: None for module in changed}
    for name in named:
        module = by_name.get(name.partition(":")[0])
        if module is None:
            taken.missing.append({"page": name, "why": "no such module"})
        elif name not in taken.pages and plan.get(module.package.dir, []) is not None:
            plan.setdefault(module.package.dir, []).append(name)
    for package_dir, pages in plan.items():
        say(f"shots: {package_dir}'s render tests"
            + (f" for {', '.join(pages)}" if pages else ""))
        code, output, records = shoot_package(cwd=dirs[package_dir].path, label=package_dir,
                                              pages=pages or (), **shoot)
        kept = _declared_records(records, declared)
        if not _ran(taken, package_dir, code, output, kept, has_shots=bool(records)):
            return taken
        for record in kept:
            _keep(taken, out_dir, record, why="changed" if pages is None else "named")

    empty = [module.name for module in changed if module.name not in taken.modules()]
    if empty:
        say(f"shots: on an empty shell, {', '.join(empty)}")
        moxi_dev = dirs.get(check.CHECK_DIST)
        code, output, records = shoot_package(
            cwd=moxi_dev.path if moxi_dev else EMPTY_PAGE_TEST.parent, label="empty",
            pages=empty, tests=[str(EMPTY_PAGE_TEST)], **shoot)
        kept = _declared_records(records, declared)
        if not _ran(taken, "empty", code, output, kept, has_shots=bool(records)):
            return taken
        for record in kept:
            _keep(taken, out_dir, record, why="changed", data="empty")

    taken.missing += [{"page": name, "why": "no render test of its module shoots it"}
                      for name in named if name not in taken.pages
                      and name.partition(":")[0] in by_name]

    if shared:
        _sample(taken, out_dir, modules, plan, request, dirs, shoot, say)
    return taken


def _sample(taken: Taken, out_dir: Path, modules: Sequence[Module], plan: Mapping,
            request: Request,
            dirs: Mapping[str, check.Package], shoot: dict, say: Callable[[str], None]
            ) -> None:
    """The shared kit's sample: the render tests of the modules no run shot yet, in the
    band's order, up to `request.max_pages` pages; the rest under `left_out`."""
    room = request.max_pages
    declared = frozenset(module.name for module in modules)
    ran = {package_dir for package_dir, pages in plan.items() if pages is None}
    for module in sorted(modules, key=Module.band_key):
        if not module.has_render_test or module.name in taken.modules():
            continue
        if room <= 0 or module.package.dir in ran:
            if room <= 0:
                taken.left_out.append({"page": module.name, "why": "over the sample cap"})
            continue
        ran.add(module.package.dir)
        say(f"shots: {module.package.dir}'s render tests, for the shared kit's sample")
        code, output, records = shoot_package(cwd=dirs[module.package.dir].path,
                                              label=module.package.dir, **shoot)
        kept = _declared_records(records, declared)
        if not _ran(taken, module.package.dir, code, output, kept, has_shots=bool(records)):
            return
        for record in kept:
            if record["page"] in taken.pages:
                continue
            if room <= 0:
                record.pop("_work")
                taken.left_out.append({"page": record["page"], "why": "over the sample cap"})
                continue
            _keep(taken, out_dir, record, why="shared")
            room -= 1


def index_of(taken: Taken, request: Request) -> dict:
    """The set's `index.json`, version 1, from what was taken."""
    return {"version": INDEX_VERSION, "round": request.round_name, "stage": request.stage,
            "head": request.head, "since": request.since, "at": request.shot_at,
            "widths": list(request.widths), "dark_widths": list(request.dark_widths),
            "pages": list(taken.pages.values()), "left_out": taken.left_out,
            "missing": taken.missing, "runs": taken.runs}


def write_index(out_dir: Path, index: Mapping) -> Path:
    """Write `index` to `out_dir`'s `index.json`, whole or not at all."""
    path = out_dir / INDEX_FILE
    partial = path.with_name(f".{INDEX_FILE}.partial")
    partial.write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8")
    os.replace(partial, path)
    return path


def _widths(text: str, option: str) -> tuple[int, ...]:
    try:
        widths = tuple(int(part) for part in text.split(",") if part.strip())
    except ValueError:
        raise ShotsError(f"{option} takes widths in CSS px, comma-joined") from None
    if any(width <= 0 for width in widths):
        raise ShotsError(f"{option} takes widths above 0")
    return widths


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="moxi-dev shots",
        description="Shoot the pages a change touches with each package's render tests, "
                    "and write index.json for `moxi rounds render`.")
    parser.add_argument("--root", type=Path, default=Path.cwd(),
                        help="the checkout (default the current directory)")
    parser.add_argument("--since", required=True,
                        help="the commit whose changes up to HEAD name the pages")
    parser.add_argument("--out", type=Path, required=True,
                        help="the set's directory: the PNGs and index.json go here")
    parser.add_argument("--round", default="", dest="round_name",
                        help="the round's name, given back in the index")
    parser.add_argument("--stage", default="", help="the stage, given back in the index")
    parser.add_argument("--at", default="tip", choices=("tip", "base"), dest="shot_at",
                        help="where the set is shot, given back in the index")
    parser.add_argument("--widths", default="390,1280,1440,1920",
                        help="the widths to shoot at, in CSS px, comma-joined")
    parser.add_argument("--dark-widths", default="1280",
                        help="the widths also shot in the dark colour scheme, comma-joined; "
                             "empty for none")
    parser.add_argument("--pages", default="",
                        help="pages always shot, <module> or <module>:<route>, comma-joined")
    parser.add_argument("--max-pages", type=int, default=6,
                        help="the cap on the shared kit's sample")
    return parser


def main(argv: list[str]) -> int:
    """`moxi-dev shots`: shoot, write the index and print where it is."""
    args = _parser().parse_args(argv)
    root = args.root.resolve()
    try:
        request = Request(
            since=args.since, head=head_of(root), round_name=args.round_name,
            stage=args.stage, shot_at=args.shot_at,
            widths=_widths(args.widths, "--widths"),
            dark_widths=_widths(args.dark_widths, "--dark-widths"),
            pages=tuple(part.strip() for part in args.pages.split(",") if part.strip()),
            max_pages=args.max_pages)
        if not request.widths:
            raise ShotsError("--widths names no width")
        synced = check.sync_suite_env(root, os.environ,
                                      lambda cmd, cwd, env: _run(cmd, cwd, env)[0])
        if synced is None:
            raise ShotsError("could not sync the check's environment")
        venv, env = synced
        taken = take(root, args.out.resolve(), request,
                     python=check.venv_program(venv, "python"), env=env, run=_run)
    except (ShotsError, check.CheckError, OSError) as exc:
        print(f"moxi-dev shots: {exc}", file=sys.stderr)
        return 2
    if taken.failed:
        print(f"moxi-dev shots: {taken.failed}", file=sys.stderr)
        return 1
    try:
        path = write_index(args.out.resolve(), index_of(taken, request))
    except OSError as exc:
        print(f"moxi-dev shots: the index could not be written ({exc})", file=sys.stderr)
        return 1
    print(f"moxi-dev shots: {len(taken.pages)} pages, {len(taken.left_out)} left out, "
          f"{len(taken.missing)} missing; {path}")
    return 0
