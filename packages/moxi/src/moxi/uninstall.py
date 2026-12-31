"""`moxi uninstall`: take a module out of the environment `moxi` runs in.

    moxi uninstall <module> [--purge] [--yes] [--skip-teardown]

0. `moxi uninstall moxi` is refused: uninstalling a module never removes the `moxi`
   command (`uv tool uninstall moxi` does). The environment checks are install's: the
   system Python and an editable `moxi` are refused. The core lock is taken once, here,
   and held to the end, so an install and an uninstall never interleave.
1. The module must be installed (present or broken). An installed module that requires
   it refuses the uninstall, naming each one. In a uv tool environment, step 6's
   `uv tool install` re-run is built and checked here too: uv on PATH, a uv new enough
   for the flags it takes, and a receipt it can write back. A no stops the uninstall
   with nothing changed, and its line names the fix. On Windows so does another program
   of Moxi's that is still open (`moxi.install.refuse_if_open`).
2. Its `TEARDOWN`, in a fresh process (`python -m moxi._settle --teardown`), before
   anything is removed, so it still finds the module's units in place. A `TEARDOWN`
   that raises `moxi.modules.Refused` stops the uninstall with its reason (exit 3); any
   other failure stops it too (exit 1). One that never ran (its target can't be loaded,
   or the child can't start) removed nothing, and the line names `--skip-teardown` as the
   way past it. Once it ran, the core can't tell what it removed: what the module
   reported stands on its own, and the line names neither. An interrupt abandons the
   `TEARDOWN` as a failed one, which may have removed some of its parts by then: the line
   says the uninstall stopped there and the module stays installed, and names neither. A
   broken module has no teardown to run.
3. Every `moxi.installs` listener's `on_uninstall(module)`, the module's own included.
4. Its units (`moxi.units.remove`, which also unwraps every foreign timer it wrapped and
   drops its `units.json` entries), and its install choices' record.
5. Its placements (`_placements`).
6. The package: in a uv tool environment, `uv tool install` run again from the receipt
   without `moxi-<module>` and without any extra named `<module>` on another
   requirement; in a plain one, `uv pip uninstall` (or `pip uninstall`), each with the
   running `moxi`'s executables moved aside on Windows, as install does. The re-run
   ignores a checkout's uv sources for Moxi's distributions as install's does
   (`moxi._sources`), and holds each module that stays to its version or a newer one as
   install's does (`moxi._floors`). uv takes an installed version without asking the
   index for it, so one the index no longer has doesn't stop the uninstall; where uv
   would start the environment anew with another Python, it is run again with this one
   (`moxi.install.run_resolving`).
   Every module it pulled in stays installed, and none goes without its teardown; this
   is worked out at step 1. In a uv tool environment, what uv keeps is what the receipt
   asks for once the re-run leaves the module out, each requirement with its extras,
   followed through the installed distributions' requirements all the way down, third
   parties' included. What the module pulled in is what the same walk reaches from it:
   what it requires, and what the extras the receipt asks of it add. Each module it
   pulled in that uv would not keep gets an entry of its own in the re-run (without an
   extra the module asked of it) and a line in the report with its own uninstall
   command, unless another such module requires it: that one holds it, and it is named
   when that one is uninstalled. Of modules that require each other, with nothing else
   holding them, the first by name gets the entry. In a plain environment only the
   module's package goes, and the report names, in the same way, each module it pulled
   in through what it requires (not through its own extras, since nothing says which
   were asked for) that no other installed module requires. A pulled-in module that a
   requirement which can't be read names is always kept and named.

7. With `--purge`, its stores: each store its announcement declares (`STORES`, read at
   step 1, before the package went), with its path and size. A store marked rebuildable
   is removed; any other is asked about, default no, `--yes` answers yes, and with
   nobody at the keyboard it is kept and its path printed. Then the core's own stores in
   the module's state directory (the gate's `runs.jsonl` with its `.1` and `logs/`, the
   doctor's `doctor.json`), removed without asking, and the module's `setup.json` entry.
   The config file is kept and its path printed. A store that is a link has the link
   removed and what it points at kept. A broken module's declared stores can't be read,
   so only the core's are removed.

From step 3 on, a step that fails prints why and the later steps still run; the exit is
then 1. A package step that fails leaves the module installed without what steps 2 to 5
removed, and its line names `moxi install <module>`, which sets them up again. Without
`--purge` the module's config file and stores are kept.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path

from . import _floors, names
from .cli import normalize
from .exit import REFUSED
from .install import InstallError


def run_teardown(python: str, module: str):
    """Run module `module`'s `TEARDOWN` in a fresh process under this uninstall's hold
    of the core lock, and wait for it however long it takes (`moxi._settle.run_child`).
    Returns its `moxi._settle.Outcome`."""
    from . import _settle

    return _settle.run_child(_settle.child_argv(python, module, teardown=True))


def _parser(prog: str):
    import argparse

    parser = argparse.ArgumentParser(
        prog=prog, description="Uninstall a Moxi module: run its teardown, then remove its "
                               "units, its skills and its package. Its config file is "
                               "kept, and so are its stores unless --purge is given.")
    parser.add_argument("module", help="the module, by its name (comms, cache, ...)")
    parser.add_argument("--purge", action="store_true",
                        help="also remove the module's stores: rebuildable ones at once, "
                             "any other after asking; and the core's run records, logs "
                             "and doctor records for it")
    parser.add_argument("--yes", action="store_true",
                        help="with --purge, remove every store without asking")
    parser.add_argument("--skip-teardown", action="store_true",
                        help="uninstall without running the module's TEARDOWN, when it "
                             "can't run")
    return parser


def main(argv: list[str] | None = None, prog: str = "moxi uninstall") -> int:
    parser = _parser(prog)
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    if args.yes and not args.purge:
        parser.error("--yes answers --purge's questions; give it with --purge")
    try:
        return Uninstaller(args).run()
    except InstallError as exc:
        print(f"moxi uninstall: {exc}", file=sys.stderr)
        return exc.exit_code


def required_here(scanned: Iterable) -> dict[str, list[str]]:
    """The installed modules each of `scanned` (`Found`s) requires outright, by name."""
    from . import cli

    by_dist = cli._module_of_distribution()
    return {found.name: cli.required_modules(found.distribution, by_dist)
            if found.distribution else [] for found in scanned}


def requirers_of(module: str, required: Mapping[str, list[str]]) -> list[str]:
    """The modules that require `module`, by `required_here`'s table. `moxi uninstall`
    refuses a module that has one."""
    return [name for name, needs in required.items() if name != module and module in needs]


def order_out(module: str, required: Mapping[str, list[str]]) -> list[str] | None:
    """The order in which `moxi uninstall` takes `module` out with every module that
    needs it, `module` last. None when none goes through, since modules that require each
    other can't be uninstalled one at a time."""
    wanted, left = [], [module]
    while left:
        name = left.pop()
        if name not in wanted:
            wanted.append(name)
            left += requirers_of(name, required)
    order: list[str] = []
    while len(order) < len(wanted):
        rest = {name: needs for name, needs in required.items() if name not in order}
        ready = sorted(name for name in wanted
                       if name not in order and not requirers_of(name, rest))
        if not ready:
            return None
        order.append(ready[0])
    return order


class Uninstaller:
    def __init__(self, args):
        self.module = args.module
        self.skip_teardown = bool(getattr(args, "skip_teardown", False))
        self.purge = bool(getattr(args, "purge", False))
        self.yes = bool(getattr(args, "yes", False))
        self.failed: list[str] = []

    # step 0 ----------------------------------------------------------------------
    def run(self) -> int:
        module = self.module
        if module == names.HARNESS:
            raise InstallError("uninstalling a module never removes the moxi command; to "
                               "remove Moxi itself: uv tool uninstall moxi",
                               exit_code=REFUSED)
        if not names.is_module_name(module):
            raise InstallError(f"{module!r} is not a module name: lower-case ASCII letters "
                               f"and digits only")
        if module in names.VERBS or module in names.RESERVED:
            raise InstallError(f"{module!r} is one of moxi's own names, not a module")
        from .install import _core_lock

        with _core_lock():
            return self._run(module)

    def _run(self, module: str) -> int:
        import tempfile

        from . import install

        env = install.install_env()
        self.env = env

        # step 1 ------------------------------------------------------------------
        target = self._target(module)
        dist = target.distribution or names.distribution(module)
        pulled = self._pulled_in(module, dist)
        with tempfile.TemporaryDirectory(prefix="moxi-uninstall-") as scratch:
            plan = self._package_plan(module, pulled, Path(scratch))
            install.refuse_if_open(env, f"{module} was not uninstalled, and nothing was "
                                        f"changed")

            # step 2 --------------------------------------------------------------
            code = self._teardown(target)
            if code is not None:
                return code

            # steps 3 to 5 ----------------------------------------------------------
            self._listeners(module)
            self._units(module)
            self._placements(module)

            # step 6 --------------------------------------------------------------
            self._package(dist, plan)

        # step 7 ------------------------------------------------------------------
        if self.purge:
            self._purge(target)

        # the report ---------------------------------------------------------------
        print()
        version = f" {target.version}" if target.version else ""
        if "package" in self.failed:
            print(f"{module} was not uninstalled: its package is still installed, and what "
                  f"the steps before it removed is gone. To set the module up again: "
                  f"moxi install {module}", file=sys.stderr)
        else:
            print(f"uninstalled {module} ({dist}{version})")
        for name in pulled:
            print(f"{name} was installed for {module}, and nothing else requires it now; "
                  f"uninstall it with: moxi uninstall {name}")
        for step in self.failed:
            print(f"the {step} step failed; see above", file=sys.stderr)
        return 1 if self.failed else 0

    def _target(self, module: str):
        """Step 1: the module's `Found`, which must be present or broken, and no
        installed module requiring it."""
        from . import modules

        scanned = {found.name: found for found in modules.scan()}
        target = scanned.get(module)
        if target is None:
            raise InstallError(f"{module} is not installed here", exit_code=REFUSED)
        requirers = requirers_of(module, required_here(scanned.values()))
        if requirers:
            raise InstallError(f"{', '.join(requirers)} "
                               f"{'requires' if len(requirers) == 1 else 'require'} "
                               f"{module}; uninstall {'it' if len(requirers) == 1 else 'them'}"
                               f" first", exit_code=REFUSED)
        return target

    def _pulled_in(self, module: str, dist: str) -> list[str]:
        """The installed modules `module` pulled in that nothing kept holds, in name
        order: in a uv tool environment step 6 writes each into the receipt, and the
        report names each (step 6 of the module text)."""
        from . import cli, install

        by_dist = cli._module_of_distribution()
        graph = _Graph()
        own = normalize(dist)
        if self.env.kind == install.TOOL:
            asked = _receipt_reqs(self.env.receipt)
            extras = sorted({normalize(e) for r in asked if r.key == own for e in r.extras})
            roots = [(r.key, tuple(normalize(e) for e in r.extras))
                     for r in without(asked, module)]
        else:
            extras = []
            roots = None
        reached, unread = graph.walk([(own, tuple(extras))], skip=None,
                                     follow_unread=True)
        pulled = {by_dist[d] for d in reached if d in by_dist} - {module}
        if roots is None:
            # A plain environment: what is asked for is every other installed module,
            # each with no extra.
            roots = [(d, ()) for d, name in by_dist.items()
                     if name != module and name not in pulled]
        held, kept_unread = graph.walk(roots, skip=own, follow_unread=False)
        dist_of = {name: d for d, name in by_dist.items()}
        forced = {by_dist[d] for d in unread | kept_unread if by_dist.get(d) in pulled}
        loose = {name for name in pulled if dist_of[name] not in held} | forced
        return sorted(_entry_holders(loose, forced, dist_of, graph, own))

    def _package_plan(self, module: str, pulled: list[str], scratch: Path):
        """Step 6's command and its environment variables, built and checked before
        anything is removed: in a uv tool environment, the `uv tool install` re-run
        without the module, which needs uv on PATH, a uv that takes its flags and a
        receipt it can write back; its files go in `scratch`. None in a plain
        environment, whose command step 6 builds. A no raises `InstallError`, with
        nothing changed."""
        from . import install

        env = self.env
        if env.kind != install.TOOL:
            return None
        import shutil

        stopped = f"{module} was not uninstalled, and nothing was changed"
        uv = shutil.which("uv")
        if uv is None:
            raise InstallError(f"{stopped}: this is a uv tool environment, and uv is not on "
                               f"PATH. Put uv on PATH and run moxi uninstall {module} again.")
        keep = []
        for name in pulled:
            req = None
            try:
                req = install.installed_source(names.distribution(name))
            except InstallError:
                pass
            keep.append(req or install.Req(names.distribution(name)))
        try:
            argv, extra_env, _ = install.tool_command(
                env.receipt, env.prefix, keep, uv, scratch, without=module,
                have=_floors.versions())
        except InstallError as exc:
            raise InstallError(f"{stopped}: {exc}. Once uv's record of the moxi tool can be "
                               f"written back, run moxi uninstall {module} again.") from None
        try:
            install._check_uv(argv)
        except InstallError as exc:
            raise InstallError(f"{stopped}: {exc}") from None
        return argv, extra_env

    # step 2 ----------------------------------------------------------------------
    def _teardown(self, target) -> int | None:
        """Run the module's `TEARDOWN` in a child. Returns the exit code when the
        uninstall stops here, None when it goes on."""
        from . import _settle, modules
        from ._settle import guard_streams, say

        module = target.name
        if self.skip_teardown:
            say(f"teardown {module}: skipped (--skip-teardown)")
            return None
        if target.state != modules.PRESENT:
            say(f"{module} is {target.state}, so it has no teardown to run")
            return None
        if not target.teardown:
            return None
        guard_streams()
        outcome = run_teardown(self.env.python, module)
        if outcome.interrupted:
            raise InstallError(f"interrupted in {module}'s teardown; the uninstall stopped "
                               f"there and {module} stays installed")
        if outcome.code == REFUSED:
            say(f"{module}'s teardown refused the uninstall; nothing was removed", err=True)
            return REFUSED
        if outcome.code in (_settle.NOT_RUN, 127):     # 127: the child didn't start
            say(f"teardown {module}: it could not run, so nothing was removed. To "
                f"uninstall without it: moxi uninstall {module} --skip-teardown", err=True)
            return 1
        if outcome.code != 0:
            say(f"teardown {module}: failed (exit {outcome.code}); the uninstall stopped "
                f"here and {module} stays installed", err=True)
            return 1
        return None

    # step 3 ----------------------------------------------------------------------
    def _listeners(self, module: str) -> None:
        """Every `moxi.installs` listener's `on_uninstall(module)`, the module's own
        included; one that fails is printed and the rest still run."""
        from . import modules
        from ._settle import INSTALLS, _one_line, say

        for ext in modules.extensions(INSTALLS):
            try:
                getattr(ext.load(), "on_uninstall")(module)
            except (Exception, SystemExit) as exc:
                reason = (exc.reason if isinstance(exc, modules.ExtensionError)
                          else _one_line(exc))
                say(f"{module}: the moxi.installs listener {ext.name} failed: {reason}",
                    err=True)
                if "listeners" not in self.failed:
                    self.failed.append("listeners")

    # step 4 ----------------------------------------------------------------------
    def _units(self, module: str) -> None:
        """The module's units, its wraps, its `units.json` entries and its install
        questions' record."""
        from . import _questions, units
        from ._settle import _one_line, say

        try:
            applied = units.remove(module, say=say)
        except NotImplementedError:
            applied = []   # no writer on this system, so no unit of moxi's either
        except Exception as exc:  # noqa: BLE001 - the later steps still run
            say(f"{module}: units not removed: {_one_line(exc)}", err=True)
            applied = None
        if applied is None or not all(a.ok for a in applied):
            for result in applied or ():
                if not result.ok:
                    for line in result.lines or (f"{result.change.name}: not removed",):
                        say(f"{module}: {line}", err=True)
            self.failed.append("units")
        try:
            _questions.forget(module)
        except OSError as exc:
            say(f"{module}: the install choices' record was not dropped: {exc}",
                err=True)
            if "units" not in self.failed:
                self.failed.append("units")

    # step 5 ----------------------------------------------------------------------
    def _placements(self, module: str) -> None:
        """The module's placements, removed by the placer (`moxi.place.remove`) in this
        process, where its lock yields on the uninstall's own hold. What the module
        handed to another owner stays. One line per placement removed; a placement that
        couldn't be removed is printed by the placer and fails the step."""
        from . import place
        from ._settle import _one_line, say

        try:
            gone = place.remove(module, say=lambda line: say(f"{module}: {line}"))
            left = place.status(module)
        except Exception as exc:  # noqa: BLE001 - the later steps still run
            say(f"{module}: placements not removed: {_one_line(exc)}", err=True)
            self.failed.append("placements")
            return
        for p in gone:
            say(f"{module}: removed {p.kind} {p.name} for {p.harness} ({p.path})")
        if left:
            for p in left:
                say(f"{module}: {p.kind} {p.name} for {p.harness} was not removed "
                    f"({p.path})", err=True)
            self.failed.append("placements")

    # step 6 ----------------------------------------------------------------------
    def _package(self, dist: str, plan) -> None:
        """Remove distribution `dist`: with `plan`, step 1's uv tool re-run; without
        one, the plain environment's `uninstall_command`."""
        from . import install
        from ._settle import say

        env = self.env
        install._preload_later_steps()
        with install._moxi_moved_aside(env):
            if plan is None:
                code = install.run(uninstall_command(dist))
            else:
                argv, extra_env = plan
                code, _ = install.run_resolving(argv, env, extra_env)
        if code == 0 and plan is not None:
            _floors.settle_receipt(env.prefix / "uv-receipt.toml")
        if code != 0:
            say(f"moxi uninstall: removing {dist} failed (exit {code})", err=True)
            self.failed.append("package")

    # step 7 ----------------------------------------------------------------------
    def _purge(self, target) -> None:
        """`--purge`: the module's declared stores as read at step 1, the core's stores
        in its state directory, and its `setup.json` entry. The config file is kept."""
        from . import modules, paths
        from ._settle import _ask, _one_line, forget_setup, say
        from .cli import _size_text, _store_facts

        module = target.name
        layout = paths.Layout(module)
        roots = {"data": layout.data_dir, "state": layout.state_dir,
                 "cache": layout.cache_dir, "runtime": layout.runtime_dir}
        ok = True
        if target.state != modules.PRESENT:
            say(f"{module} is {target.state}, so its declared stores can't be read; only "
                f"the core's stores in its state directory are removed")
        for name, entry in target.stores.items():
            path = roots[entry["root"]]() / entry["path"]
            if not os.path.lexists(path):
                say(f"{module}: store {name} is not there ({path})")
                continue
            size = _store_facts(path, entry["kind"])["size"]
            what = f"{path} ({_size_text(size)})" if size is not None else str(path)
            if not entry.get("rebuildable", False):
                wanted = self.yes or _ask(f"{module}: remove store {name}, {what}? It "
                                          f"can't be rebuilt. [y/N] ")
                if not wanted:
                    say(f"{module}: kept store {name}: {what}")
                    continue
            ok = _remove_store(module, f"store {name}", path, entry["kind"], what) and ok
        state = layout.state_dir()
        for name in modules.CORE_STATE_FILES + modules.CORE_STATE_DIRS:
            path = state / name
            if os.path.lexists(path):
                kind = "dir" if name in modules.CORE_STATE_DIRS else "file"
                ok = _remove_store(module, name, path, kind, str(path)) and ok
        try:
            forget_setup(module)
        except OSError as exc:
            say(f"{module}: its setup.json entry was not dropped: {_one_line(exc)}",
                err=True)
            ok = False
        config = layout.config_file()
        if config.exists():
            say(f"{module}: kept its config file: {config}")
        if not ok:
            self.failed.append("purge")


#: The files SQLite keeps beside a store, removed with it.
_SQLITE_SIDES = ("-wal", "-shm", "-journal")


def _remove_store(module: str, label: str, path: Path, kind: str, what: str) -> bool:
    """Remove one store at `path`; True when it went. A link (or a junction) is removed
    as a link, and what it points at is kept. A SQLite store's `-wal`, `-shm` and
    `-journal` files go with it."""
    import shutil

    from ._settle import say

    try:
        if os.path.islink(path) or _is_junction(path):
            from .paths import link_target

            pointed = link_target(path)
            try:
                os.unlink(path)
            except (IsADirectoryError, PermissionError):
                os.rmdir(path)   # a directory link or junction on Windows
            say(f"{module}: removed {label}, a link; kept what it points at ({pointed})")
            return True
        if os.path.isdir(path):
            shutil.rmtree(path)
        else:
            os.unlink(path)
        if kind == "sqlite":
            for side in _SQLITE_SIDES:
                try:
                    os.unlink(f"{path}{side}")
                except FileNotFoundError:
                    pass
    except OSError as exc:
        say(f"{module}: {label} not removed ({path}): {exc.strerror or exc}", err=True)
        return False
    say(f"{module}: removed {label}: {what}")
    return True


def _is_junction(path) -> bool:
    isjunction = getattr(os.path, "isjunction", None)
    return bool(isjunction and isjunction(path))


def uninstall_command(dist: str) -> list[str]:
    """A plain environment's command that removes distribution `dist`."""
    import shutil

    uv = shutil.which("uv")
    if uv is not None:
        return [uv, "pip", "uninstall", "--python", sys.executable, dist]
    return [sys.executable, "-P", "-m", "pip", "uninstall", "-y", dist]


#: A requirement line's distribution name, read from a line that does not parse whole.
_LEADING_NAME = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


class _Graph:
    """The installed distributions' requirements, read as `moxi.cli.requirements` reads
    them, each distribution and extra read once."""

    def __init__(self):
        self._read: dict[tuple[str, str], tuple[list, set[str]] | None] = {}

    def requires(self, dist: str, extra: str) -> tuple[list, set[str]] | None:
        """Distribution `dist`'s requirements with extra `extra` asked for ("" for none),
        each `(name, extras)` normalized, and the names of the requirements that can't be
        read (a line that does not parse, or whose marker can't be evaluated). None when
        `dist` is not installed."""
        key = (dist, extra)
        if key not in self._read:
            self._read[key] = _requires_of(dist, extra)
        return self._read[key]

    def walk(self, roots, *, skip: str | None, follow_unread: bool
             ) -> tuple[set[str], set[str]]:
        """The installed distributions `roots` (each `(dist, extras)`) reach, following
        every requirement with the extras it is asked with, all the way down, and not
        through `skip`; and the names of the requirements on the way that can't be read.
        With `follow_unread` the walk goes on through such a name, with no extra."""
        todo = [(normalize(d), e) for d, extras in roots for e in ("", *extras)]
        seen: set[tuple[str, str]] = set()
        reached: set[str] = set()
        unread: set[str] = set()
        while todo:
            step = todo.pop()
            if step in seen or step[0] == skip:
                continue
            seen.add(step)
            read = self.requires(*step)
            if read is None:
                continue
            reached.add(step[0])
            reqs, bad = read
            unread |= bad
            for name, extras in reqs:
                todo += [(name, e) for e in ("", *extras)]
            if follow_unread:
                todo += [(name, "") for name in bad]
        return reached, unread


def _requires_of(dist_name: str, extra: str) -> tuple[list, set[str]] | None:
    from . import cli
    from ._vendor.packaging.requirements import Requirement

    dist = cli._distribution(dist_name)
    if dist is None:
        return None
    out: list[tuple[str, tuple[str, ...]]] = []
    bad: set[str] = set()
    for line in dist.requires or ():
        try:
            req = Requirement(line)
        except ValueError:
            match = _LEADING_NAME.match(line)
            if match:
                bad.add(normalize(match.group(1)))
            continue
        here = cli._marker_says(req, extra)
        plain = cli._marker_says(req, "") if extra else False
        if here is None or plain is None:
            bad.add(normalize(req.name))
            continue
        if here and not plain:
            out.append((normalize(req.name), tuple(sorted(normalize(e)
                                                          for e in req.extras))))
    return out, bad


def _receipt_reqs(receipt: dict | None) -> list:
    """The uv receipt's requirements as `Req`s, leaving out an entry that can't be read:
    step 6's re-run refuses that receipt before anything is removed."""
    from .install import InstallError, receipt_entry

    tool = (receipt or {}).get("tool")
    held = tool.get("requirements") if isinstance(tool, dict) else None
    out = []
    for entry in held if isinstance(held, list) else ():
        try:
            out.append(receipt_entry(entry))
        except InstallError:
            continue
    return out


def _entry_holders(loose: set[str], forced: set[str], dist_of: dict[str, str],
                   graph: _Graph, own: str) -> set[str]:
    """The modules of `loose` that need an entry and a line of their own: each but one
    that another of them reaches and does not reach back. Of modules that reach each
    other, with none of the rest reaching them, the first by name stands for them all.
    Each of `forced` (one a requirement that can't be read names) always needs its own.
    The answer is the same in whatever order the modules are read."""
    reach = {}
    for name in loose:
        reached = graph.walk([(dist_of[name], ())], skip=own, follow_unread=False)[0]
        reach[name] = {by for by in loose if by != name and dist_of[by] in reached}
    out = set(forced)
    for name in loose - forced:
        upstream = {by for by in loose if by != name and name in reach[by]}
        if any(by not in reach[name] for by in upstream):
            continue  # held by one that it does not reach back
        group = {name} | upstream
        if not group & forced and name == min(group):
            out.add(name)
    return out


def without(reqs: list, module: str) -> list:
    """`reqs` without module `module`'s distribution and without any extra named
    `module` on another requirement (`moxi-comms[cache]` becomes `moxi-comms`)."""
    from .install import Req

    own = normalize(names.distribution(module))
    name = normalize(module)
    out = []
    for req in reqs:
        if req.key == own:
            continue
        extras = [e for e in req.extras if normalize(e) != name]
        out.append(req if extras == req.extras
                   else Req(req.name, extras, req.specifier, req.url, req.editable))
    return out


__all__ = ["main", "Uninstaller", "run_teardown", "uninstall_command", "without"]
