"""`moxi install`, by its parts and by its steps against a fake environment.

The steps run against fake distributions in the `site` fixture: a fake runner stands in
for uv, installing the fake modules a command names and writing the receipt uv would.
`test_install_uv.py` runs the same installer against uv and local wheels.
"""

from __future__ import annotations

import importlib
import io
import os
import shutil
import sys
import time
from importlib.metadata import version
from pathlib import Path

import pytest

import moxi.cli as cli
import moxi.install as install
import moxi.modules as modules
import moxi.paths
from moxi import _settle
from moxi.install import InstallError, Req, receipt_entry, receipt_options, union
from moxi_dev.testing import PROC_WAIT_S


def file_uri(path: str) -> str:
    """The `file://` URI of `path` made absolute on this system (a drive on Windows)."""
    return Path(os.path.abspath(path)).as_uri()


def url_flags(*added: str) -> list[str]:
    """The flags a uv call carries for a git or other URL requirement: one
    `--no-sources-package` for each distribution of Moxi's workspace (`moxi`, `moxi-dev`
    and each catalogued module's), with `added` joined."""
    import moxi.catalogue as catalogue

    found = {"moxi", "moxi-dev", *added,
             *(entry.distribution for entry in catalogue.shipped().entries)}
    return [flag for name in sorted(found) for flag in ("--no-sources-package", name)]

# -- requirements --------------------------------------------------------------------------


def test_req_text():
    assert Req("moxi-comms").text() == "moxi-comms"
    assert Req("moxi-comms", ["cache", "codex"], ">=0.1,<0.2").text() == (
        "moxi-comms[cache,codex]>=0.1,<0.2")
    assert Req("moxi-turns", url="git+https://h/turns@v1").text() == (
        "moxi-turns @ git+https://h/turns@v1")


def test_union_keeps_every_distribution_and_extra_the_receipt_holds():
    held = [Req("moxi-comms", ["cache"]), Req("moxi-turns", url="git+https://h/t")]
    out = union(held, [Req("moxi-comms", ["codex"]), Req("moxi-turns"), Req("moxi-cache")])
    assert [r.text() for r in out] == [
        "moxi-comms[cache,codex]", "moxi-turns @ git+https://h/t", "moxi-cache"]


def test_union_a_from_url_replaces_an_index_name_and_keeps_extras():
    out = union([Req("Moxi_Comms", ["cache"], ">=0.1")],
                [Req("moxi-comms", url="git+https://h/comms@main")])
    assert [r.text() for r in out] == ["Moxi_Comms[cache] @ git+https://h/comms@main"]


def test_parse_from():
    req = install.parse_from("moxi-turns @ git+https://github.com/o/turns@v0.1.0")
    assert (req.name, req.url) == ("moxi-turns", "git+https://github.com/o/turns@v0.1.0")
    assert install.parse_from("moxi @ file:///w/moxi.whl").url == "file:///w/moxi.whl"
    req = install.parse_from("Moxi_Comms[Codex,cache] @ file:///w/c.whl")
    assert (req.name, req.extras) == ("moxi-comms", ["cache", "codex"])
    for bad, why in [("moxi-turns", "names no URL"),
                     ("requests @ git+https://h/r", "not a Moxi distribution"),
                     ("moxi-Bad_Name2x @ git+https://h", "not a Moxi distribution"),
                     ("moxi-turns @ git+https://h ; python_version>'3'", "marker"),
                     ("moxi-turns @ git+https://h junk", "not a requirement")]:
        with pytest.raises(InstallError, match=why):
            install.parse_from(bad)


@pytest.mark.parametrize("where", ["./w/c.whl", "w/c.whl", "file:w/c.whl", "file:./w/c.whl",
                                   "w/../w/c.whl"])
def test_parse_from_makes_a_relative_path_a_full_url(tmp_path, monkeypatch, where):
    monkeypatch.chdir(tmp_path)
    full = (tmp_path / "w" / "c.whl").as_uri()
    assert install.parse_from(f"moxi-comms @ {where}").url == full
    assert install.parse_from(f"moxi-comms @ {where}#subdirectory=packages/comms").url == (
        f"{full}#subdirectory=packages/comms")


def test_parse_from_keeps_a_full_url_or_path(tmp_path):
    whl = tmp_path / "c.whl"
    for url in (whl.as_uri(), str(whl), "file:/w/c.whl", "file://host/w/c.whl",
                "git+https://h/comms@v1#subdirectory=packages/comms", "https://h/c.whl"):
        assert install.parse_from(f"moxi-comms @ {url}").url == url


# -- the receipt ---------------------------------------------------------------------------

@pytest.mark.parametrize("entry, text", [
    ({"name": "moxi-comms"}, "moxi-comms"),
    ({"name": "moxi-comms", "extras": ["cache"], "specifier": ">=0.1, <0.2"},
     "moxi-comms[cache]>=0.1,<0.2"),
    ({"name": "moxi-turns", "path": "/w/moxi_turns-0.1.0-py3-none-any.whl"},
     f"moxi-turns @ {file_uri('/w/moxi_turns-0.1.0-py3-none-any.whl')}"),
    ({"name": "moxi-turns", "directory": "/src/turns"},
     f"moxi-turns @ {file_uri('/src/turns')}"),
    ({"name": "x", "url": "https://h/x.tar.gz", "subdirectory": "pkg"},
     "x @ https://h/x.tar.gz#subdirectory=pkg"),
    ({"name": "moxi-cache", "extras": ["a"], "git": "https://github.com/o/cache?rev=private"},
     "moxi-cache[a] @ git+https://github.com/o/cache@private"),
    ({"name": "moxi-cache", "git": "file:///r/cache?subdirectory=sub"},
     "moxi-cache @ git+file:///r/cache#subdirectory=sub"),
    ({"name": "moxi-cache", "git": "ssh://git@github.com/o/cache"},
     "moxi-cache @ git+ssh://git@github.com/o/cache"),
])
def test_receipt_entry_writes_back(entry, text):
    assert receipt_entry(entry).text() == text


def test_receipt_entry_editable():
    req = receipt_entry({"name": "moxi-cache", "editable": "/src/cache"})
    assert req.editable == "/src/cache"


@pytest.mark.parametrize("entry, why", [
    ({"name": "x", "marker": "python_version > '3'"}, "unknown key marker"),
    ({"name": "x", "editable": "/src/x", "extras": ["a"]}, "editable install with extras"),
    ({"name": "x", "git": "https://h/x?lfs=true"}, "lfs="),
    ({"name": "x", "path": "/a", "url": "https://b"}, "more than one source"),
    ({"name": "x", "subdirectory": "s"}, "subdirectory without a URL"),
    ({"extras": []}, "names no distribution"),
])
def test_receipt_entry_refuses_what_it_cannot_write_back(entry, why):
    with pytest.raises(InstallError, match=why):
        receipt_entry(entry)


def test_receipt_options_are_passed_back():
    options = {
        "find-links": ["file:///w"], "index-url": "https://i/simple",
        "extra-index-url": ["https://e/simple"], "no-index": False,
        "compile-bytecode": True, "prerelease": "allow",
        "index": [{"name": "foo", "url": "https://f/simple", "explicit": False,
                   "default": False, "format": "simple", "authenticate": "auto"},
                  {"url": "https://d/simple", "default": True}],
    }
    assert receipt_options(options) == [
        "--find-links", "file:///w", "--index-url", "https://i/simple",
        "--extra-index-url", "https://e/simple", "--compile-bytecode",
        "--prerelease", "allow", "--index", "foo=https://f/simple",
        "--default-index", "https://d/simple"]
    with pytest.raises(InstallError, match="config-settings"):
        receipt_options({"config-settings": {"a": "b"}})
    with pytest.raises(InstallError, match="index"):
        receipt_options({"index": [{"url": "https://f", "explicit": True}]})


def test_tool_command_re_runs_with_everything_the_receipt_holds(tmp_path, monkeypatch):
    monkeypatch.setattr(install._sources, "installed", lambda: {"moxi-comms"})
    prefix = tmp_path / "tools" / "moxi-comms"
    receipt = {"tool": {
        "requirements": [{"name": "moxi-comms", "extras": ["cache"]},
                         {"name": "moxi-turns", "git": "https://h/turns?rev=v1"},
                         {"name": "moxi-x", "editable": "/src/x"}],
        "constraints": [{"name": "websockets", "specifier": "<16"}],
        "excludes": ["foo"],
        "python": "3.12",
        "entrypoints": [{"name": "moxi", "install-path": "/b/moxi", "from": "moxi-comms"}],
        "options": {"find-links": ["file:///w"]},
    }}
    argv, env, reqs = install.tool_command(receipt, prefix, [Req("moxi-comms", ["codex"])],
                                           "uv", tmp_path)
    assert argv == [
        "uv", "tool", "install", "moxi-comms[cache,codex]",
        "--with", "moxi-turns @ git+https://h/turns@v1", "--with-editable", "/src/x",
        "--constraints", str(tmp_path / "constraints.txt"),
        "--excludes", str(tmp_path / "excludes.txt"),
        "--python", "3.12", "--find-links", "file:///w", *url_flags()]
    assert (tmp_path / "constraints.txt").read_text() == "websockets<16\n"
    assert env == {"UV_TOOL_DIR": str(tmp_path / "tools"),
                   "UV_TOOL_BIN_DIR": str(Path("/b"))}  # the entry point's folder
    assert [r.key for r in reqs] == ["moxi-comms", "moxi-turns", "moxi-x"]


def test_tool_command_refuses_an_unknown_receipt_key(tmp_path):
    receipt = {"tool": {"requirements": [{"name": "moxi"}], "lockfile": "x"}}
    with pytest.raises(InstallError, match="lockfile"):
        install.tool_command(receipt, tmp_path, [], "uv", tmp_path)


# -- the environment -----------------------------------------------------------------------

def test_env_refuses_the_system_python(monkeypatch):
    monkeypatch.setattr(sys, "base_prefix", sys.prefix)
    with pytest.raises(InstallError, match="system Python"):
        install.install_env()


def test_env_refuses_an_editable_moxi(monkeypatch):
    monkeypatch.setattr(sys, "base_prefix", "/somewhere/else")
    monkeypatch.setattr(install, "_direct_url", lambda name: {
        "url": "file:///w/moxi", "dir_info": {"editable": True}})
    with pytest.raises(InstallError, match="editable"):
        install.install_env()


def test_env_tells_a_tool_env_by_its_receipt(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "base_prefix", "/somewhere/else")
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    monkeypatch.setattr(install, "_direct_url", lambda name: None)
    assert install.install_env().kind == install.PLAIN
    (tmp_path / "uv-receipt.toml").write_text('[tool]\nrequirements = [{ name = "moxi" }]\n')
    env = install.install_env()
    assert env.kind == install.TOOL
    assert env.receipt["tool"]["requirements"] == [{"name": "moxi"}]


def test_env_runs_fresh_processes_on_moxi_paths_python(monkeypatch, tmp_path):
    import moxi.paths

    monkeypatch.setattr(sys, "base_prefix", "/somewhere/else")
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    monkeypatch.setattr(install, "_direct_url", lambda name: None)
    monkeypatch.setattr(moxi.paths, "python", lambda: tmp_path / "Scripts" / "python.exe")
    assert install.install_env().python == str(tmp_path / "Scripts" / "python.exe")


def test_installed_source_reads_direct_url(site):
    site.distribution("moxi-comms", direct_url={
        "url": "https://github.com/o/comms",
        "vcs_info": {"vcs": "git", "commit_id": "abc", "requested_revision": "v0.1.0"}})
    site.distribution("moxi-turns", direct_url={"url": "file:///w/t.whl",
                                                "archive_info": {}})
    site.distribution("moxi-cache")
    assert install.installed_source("moxi-comms").text() == (
        "moxi-comms @ git+https://github.com/o/comms@v0.1.0")
    assert install.installed_source("moxi-turns").text() == "moxi-turns @ file:///w/t.whl"
    assert install.installed_source("moxi-cache") is None


# -- the steps, against a fake environment -------------------------------------------------

#: What the fake index holds: each distribution's module, requirements and extras.
CATALOG = {
    "moxi-turns": dict(module="turns", extras={"codex": ["websockets>=13"]},
                       OPTIONAL="{'codex': 'Reaches Codex sessions.'}",
                       SETUP="'moxi_turns.setup:run'"),
    "moxi-cache": dict(module="cache", SETUP="'moxi_cache.setup:run'"),
    "moxi-comms": dict(module="comms", requires=("moxi-turns>=0.1,<0.2",),
                       extras={"cache": ["moxi-cache>=0.1,<0.2"],
                               "codex": ["moxi-turns[codex]>=0.1,<0.2"]},
                       OPTIONAL="{'cache': 'Holds a cold send.', "
                                "'codex': 'Delivers to Codex.'}"),
    "moxi-codex": dict(module="codex"),
    "websockets": dict(),
}


def _requirement(text):
    """A requirement as the fake uv reads it, its name and extras normalized."""
    from moxi._vendor.packaging.requirements import Requirement

    req = Requirement(text)
    req.name = cli.normalize(req.name)
    req.extras = {cli.normalize(e) for e in req.extras}
    return req


class Fake:
    """A fake uv and a fake environment over the `site` fixture."""

    def __init__(self, site, tmp_path, monkeypatch, kind=install.TOOL,
                 receipt=({"name": "moxi"},)):
        self.site = site
        self.prefix = tmp_path / "tools" / "moxi"
        self.prefix.mkdir(parents=True)
        self.kind = kind
        self.runs: list[list[str]] = []
        #: The lines of each call's constraints file (`moxi._floors`).
        self.floors: list[list[str]] = []
        self.envs: list[dict] = []
        self.cwds: list[Path | None] = []
        self.setups: list[str] = []
        self.setup_onlys: list[str] = []
        #: Each `--units-only` child run, as `(module, replace)`, and the code it exits with.
        self.units_onlys: list[tuple[str, bool]] = []
        self.units_code = 0
        self.fail_setup: set[str] = set()
        self.interrupt: set[str] = set()
        self.replaces: list[bool] = []
        self.skills: list = []
        #: Whether a person typed the install, as each child was told.
        self.persons: list[bool] = []
        #: The `--set` values each settle step was given, by module.
        self.values: dict[str, list[tuple[str, str]]] = {}
        #: What a settle child does with them: the keys it refuses, those that are a
        #: timer's switch, and the modules whose step fails or stops only after they are
        #: written. `config` is what the modules' files then hold, by module, and `read`
        #: what each `SETUP` that ran read there.
        self.refused: set[str] = set()
        self.timers: set[str] = set()
        self.late: set[str] = set()
        #: Those of `interrupt` whose step is cut off after the end of `SETUP`.
        self.past_setup: set[str] = set()
        self.config: dict[str, dict[str, str]] = {}
        self.read: dict[str, dict[str, str]] = {}
        #: Modules `snapshot` shows as broken, and what the next uv call raises.
        self.broken: set[str] = set()
        self.raises: BaseException | None = None
        self.fail_run = False
        #: Each request for the list of choices, and whether none is answered.
        self.asked_for: list[dict] = []
        self.no_list = False
        self.installed: set[str] = set()
        self.receipt = list(receipt)
        if kind == install.TOOL:
            self._write_receipt()
        monkeypatch.setattr(install, "install_env", self.install_env)
        monkeypatch.setattr(install, "run", self.run)
        monkeypatch.setattr(install, "snapshot", self.snapshot)
        monkeypatch.setattr(install, "run_settle", self.run_settle)
        monkeypatch.setattr(install, "choice_list", self.choice_list)
        monkeypatch.setattr(install, "run_setup", self.run_setup)
        monkeypatch.setattr(install, "run_units", self.run_units)
        real_which = shutil.which
        monkeypatch.setattr(shutil, "which",
                            lambda name, *a, **k: "/fake/uv" if name == "uv"
                            else real_which(name, *a, **k))

    def install_env(self):
        receipt = None
        if self.kind == install.TOOL:
            import tomllib

            receipt = tomllib.loads((self.prefix / "uv-receipt.toml").read_text())
        return install.InstallEnv(self.kind, self.prefix, "/fake/python", receipt)

    def snapshot(self, python):
        assert python == "/fake/python"
        modules.reset()
        importlib.invalidate_caches()
        found = cli.describe()
        for item in found["modules"]:
            if item["name"] in self.broken:
                item.update(state="broken", reason="it is bent")
        return found

    def choice_list(self, python, request):
        """The fresh process's answer, from this one, which sees the same site."""
        import json

        from moxi import _choice_list

        assert python == "/fake/python"
        if self.no_list:
            raise InstallError("it is bent")
        modules.reset()
        request = json.loads(json.dumps(request))
        self.asked_for.append(request)
        return (_choice_list._begin() if request["do"] == "begin"
                else {"text": _choice_list._end(request)})

    def run_settle(self, python, module, *, replace=False, install_skills=None,
                   accept_diff=False, values=(), person=False):
        from moxi import _settle, files, paths

        # The install holds the core lock while it settles each module.
        files._descriptor(paths.core_lock())
        self.setups.append(module)
        self.replaces.append(replace)
        self.skills.append(install_skills)
        self.persons.append(person)
        self.values[module] = list(values)
        early = module in self.interrupt | self.fail_setup and module not in self.late
        wrote = not early and self._write(module, values)
        if module in self.interrupt:
            if module in self.past_setup:
                _settle.record_setup(module, "0.1.0", unfinished=True)
            return _settle.Outcome(_settle.INTERRUPTED)
        if wrote:
            self.read[module] = dict(self.config.get(module, {}))
        if module in self.fail_setup or not wrote:
            return _settle.Outcome(1)
        _settle.record_setup(module, "0.1.0")
        return _settle.Outcome(0)

    def _write(self, module, values) -> bool:
        """Write `values` as the settle child does, telling the install what became of
        each; False when one was refused."""
        import json

        from moxi import _settle

        told = []
        for key, value in values:
            told.append(_settle.REFUSED if key in self.refused
                        else _settle.NAMED if key in self.timers else _settle.SET)
            if told[-1] != _settle.SET:
                break
            self.config.setdefault(module, {})[key] = value
        if values:
            _settle.values_path().parent.mkdir(parents=True, exist_ok=True)
            _settle.values_path().write_text(json.dumps(told), encoding="utf-8")
        return _settle.SET in told[-1:] or not values

    def run_setup(self, python, module, *, person=False):
        from moxi import _settle, files, paths

        # `--setup-only` holds the core lock while its child runs, as the install does.
        files._descriptor(paths.core_lock())
        self.setup_onlys.append(module)
        self.persons.append(person)
        if module in self.interrupt:
            return _settle.Outcome(_settle.INTERRUPTED)
        return _settle.Outcome(1 if module in self.fail_setup else 0)

    def run_units(self, python, module, *, replace=False, person=False):
        from moxi import _settle, files, paths

        # `--units-only` holds the core lock while its child runs, as the install does.
        files._descriptor(paths.core_lock())
        self.units_onlys.append((module, replace))
        self.persons.append(person)
        if module in self.interrupt:
            return _settle.Outcome(_settle.INTERRUPTED)
        return _settle.Outcome(self.units_code)

    def run(self, argv, env=None, cwd=None):
        argv = self._read_floors(argv)
        self.runs.append(argv)
        self.envs.append(env or {})
        self.cwds.append(cwd)
        if self.raises is not None:
            raise self.raises
        if self.fail_run:
            return 1
        if self.kind == install.TOOL:
            assert argv[:3] == ["/fake/uv", "tool", "install"]
            texts = [argv[3]] + [argv[i + 1] for i, a in enumerate(argv) if a == "--with"]
            self.receipt = []
            for text in texts:
                req = install.parse_from(text) if " @ " in text else None
                head = _requirement(text)
                entry = {"name": head.name}
                if head.extras:
                    entry["extras"] = sorted(head.extras)
                if req is not None:
                    entry["url"] = req.url
                self.receipt.append(entry)
            self._write_receipt()
        else:
            # The requirements, past the options and the names whose sources are ignored.
            texts = [a for i, a in enumerate(argv)
                     if i >= (5 if argv[1:3] == ["pip", "install"] else 4)
                     and a != "--no-sources-package"
                     and argv[i - 1] != "--no-sources-package"]
        for text in texts:
            self._install(_requirement(text))
        return 0

    def _read_floors(self, argv):
        """`argv` without its constraints file, whose lines go to `floors`, a list per
        call."""
        for flag in ("--constraints", "--constraint"):
            if flag in argv:
                at = argv.index(flag)
                self.floors.append(Path(argv[at + 1]).read_text().splitlines())
                return argv[:at] + argv[at + 2:]
        self.floors.append([])
        return argv

    def _install(self, req, _seen=None):
        name, extras = req.name, req.extras
        seen = set() if _seen is None else _seen
        if name == "moxi" or (name, frozenset(extras)) in seen:
            return  # a requirement already followed ends a cycle
        seen.add((name, frozenset(extras)))
        spec = CATALOG[name]
        if name not in self.installed:
            self.installed.add(name)
            fields = {k: v for k, v in spec.items()
                      if k not in ("module", "requires", "extras")}
            if "module" in spec:
                self.site.module(spec["module"], requires=spec.get("requires", ()),
                                 extras=spec.get("extras"), **fields)
            else:
                self.site.distribution(name, "13.1")
        for dep in spec.get("requires", ()):
            self._install(_requirement(dep), seen)
        for extra in extras:
            for dep in spec.get("extras", {}).get(extra, ()):
                self._install(_requirement(dep), seen)

    def _write_receipt(self):
        lines = ["[tool]", "requirements = ["]
        for entry in self.receipt:
            parts = [f'name = "{entry["name"]}"']
            if entry.get("extras"):
                parts.append("extras = [" + ", ".join(f'"{e}"' for e in entry["extras"])
                             + "]")
            if entry.get("url"):
                parts.append(f'url = "{entry["url"]}"')
            lines.append("    { " + ", ".join(parts) + " },")
        lines += ["]", "entrypoints = [",
                  '    { name = "moxi", install-path = "/b/moxi", from = "moxi" },', "]",
                  "", "[tool.options]", 'find-links = ["file:///w"]', ""]
        (self.prefix / "uv-receipt.toml").write_text("\n".join(lines))


@pytest.fixture
def fake(site, tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    return Fake(site, tmp_path, monkeypatch)


def moxi_install(capsys, *argv):
    code = cli.main(["install", *argv])
    out, err = capsys.readouterr()
    return code, out, err


def test_install_a_module_with_its_required_modules_only(fake, capsys):
    code, out, err = moxi_install(capsys, "comms")
    assert code == 0, err
    # One re-run, keeping the receipt's moxi and its options, adding moxi-comms.
    assert fake.runs == [["/fake/uv", "tool", "install", "moxi", "--with", "moxi-comms",
                          "--find-links", "file:///w"]]
    assert fake.envs[0] == {"UV_TOOL_DIR": str(fake.prefix.parent),
                            "UV_TOOL_BIN_DIR": str(Path("/b"))}
    assert fake.installed == {"moxi-comms", "moxi-turns"}
    # Each new module is settled, required before requiring.
    assert fake.setups == ["turns", "comms"]
    # The list names each package the module offers, and no extra of one it requires.
    assert "\nInstalled comms 0.1.0, with turns 0.1.0.\n" in out
    assert ("Not installed. Add one: moxi install NAME\n"
            "  cache     Holds a cold send\n  Also: ") in out
    assert "codex" not in out


def test_install_beside_a_depending_module_goes_through_its_extra(fake, capsys):
    moxi_install(capsys, "comms")
    fake.runs.clear()
    code, out, err = moxi_install(capsys, "cache")
    assert code == 0, err
    assert "comms declares the extra cache (moxi-cache>=0.1,<0.2)" in out
    assert fake.runs[0][3:6] == ["moxi", "--with", "moxi-comms[cache]"]
    assert fake.setups[-1] == "cache"
    assert "\nInstalled cache 0.1.0.\n" in out


def test_install_a_module_named_like_a_feature_extra_goes_to_its_own_distribution(
        fake, capsys):
    """Comms' feature extra codex (moxi-turns[codex]) does not route a module
    named codex; it installs from moxi-codex."""
    moxi_install(capsys, "comms")
    fake.runs.clear()
    code, out, err = moxi_install(capsys, "codex", "--third-party")
    assert code == 0, err
    assert "codex is not in Moxi's catalogue" in out
    assert "declares the extra codex" not in out
    assert fake.runs[0][3:] == ["moxi", "--with", "moxi-comms", "--with", "moxi-codex",
                                "--find-links", "file:///w"]
    assert "\nInstalled codex 0.1.0.\n" in out


def test_install_extras_keep_what_the_receipt_holds(fake, capsys):
    moxi_install(capsys, "comms", "--with", "cache")
    assert fake.runs[-1][3:6] == ["moxi", "--with", "moxi-comms[cache]"]
    fake.setups.clear()
    code, out, err = moxi_install(capsys, "comms", "--with", "codex")
    assert code == 0, err
    # Already present: no step 2, its setup again (none declared), then codex added
    # beside the cache the receipt already holds.
    assert "comms is already installed" in out
    assert fake.runs[-1][3:6] == ["moxi", "--with", "moxi-comms[cache,codex]"]
    assert "now on: comms[codex]: Delivers to Codex." in out
    assert "websockets" in fake.installed


def test_install_a_present_module_re_runs_its_setup(fake, capsys):
    moxi_install(capsys, "turns", "--none")
    fake.setups.clear()
    runs = len(fake.runs)
    code, out, _ = moxi_install(capsys, "turns", "--none")
    assert code == 0
    assert fake.setups == ["turns"] and len(fake.runs) == runs


def test_install_all_and_none(fake, capsys):
    code, out, _ = moxi_install(capsys, "comms", "--all")
    assert code == 0
    assert fake.runs[-1][3:6] == ["moxi", "--with", "moxi-comms[cache,codex]"]
    assert "now on: comms[cache]: Holds a cold send." in out


def test_install_all_names_the_extras_in_sorted_order(fake, capsys, monkeypatch):
    # The module declares codex before cache; the requirement is the same either way.
    spec = dict(CATALOG["moxi-comms"],
                OPTIONAL="{'codex': 'Delivers to Codex.', 'cache': 'Holds a cold send.'}")
    monkeypatch.setitem(CATALOG, "moxi-comms", spec)
    code, _, err = moxi_install(capsys, "comms", "--all")
    assert code == 0, err
    assert fake.runs[-1][3:6] == ["moxi", "--with", "moxi-comms[cache,codex]"]


def test_install_asks_about_no_extra_at_a_terminal(fake, capsys, monkeypatch):
    class Tty(io.StringIO):
        def isatty(self):
            return True

    monkeypatch.setattr(sys, "stdin", Tty(""))
    monkeypatch.setattr("moxi.terminal.person", lambda *a, **k: True)
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    code, out, _ = moxi_install(capsys, "comms")
    assert code == 0 and "[y/N]" not in out
    assert "  cache     Holds a cold send\n" in out
    assert fake.runs[-1][3:6] == ["moxi", "--with", "moxi-comms"]


@pytest.mark.parametrize("there", [True, False])
@pytest.mark.parametrize("options, children", [
    ((), 2), (("--setup-only",), 1), (("--units-only",), 1)])
def test_an_install_asks_who_is_there_once_before_it_starts_anything(
        fake, capsys, monkeypatch, there, options, children):
    """Every child it starts is told the same, whatever its own environment says."""
    if options:
        moxi_install(capsys, "comms")
        fake.persons.clear()
    started = len(fake.runs)
    asked = []

    def person():
        asked.append(len(fake.runs) - started + len(fake.persons))
        return there
    monkeypatch.setattr("moxi.terminal.person", person)
    monkeypatch.setenv("MOXI_INSTALL_PERSON", "0" if there else "1")
    code, _, err = moxi_install(capsys, "comms", *options)
    assert code == 0, err
    assert asked == [0] and fake.persons == [there] * children


def test_a_run_after_one_that_was_cut_off_sets_up_every_module_left(fake, capsys):
    fake.interrupt = {"turns"}
    code, _, err = moxi_install(capsys, "comms")
    assert code == 1 and fake.setups == ["turns"], err
    assert not modules.setup_ran("turns") and not modules.setup_ran("comms")
    fake.interrupt = set()
    fake.setups.clear()
    code, _, err = moxi_install(capsys, "comms")
    assert code == 0, err
    assert fake.setups == ["turns", "comms"]
    # Both have finished here now, so the next run is the module's alone.
    fake.setups.clear()
    code, _, err = moxi_install(capsys, "comms")
    assert code == 0 and fake.setups == ["comms"]


def test_a_new_module_s_install_finishes_the_setup_of_one_it_requires(fake, capsys):
    fake.interrupt = {"turns"}
    assert moxi_install(capsys, "turns")[0] == 1
    fake.interrupt = set()
    fake.setups.clear()
    code, _, err = moxi_install(capsys, "comms")
    assert code == 0, err
    assert fake.setups == ["turns", "comms"]


# -- the command a stopped install prints -----------------------------------------------------

TYPED = ("--with", "cache", "--replace", "--skills")
AGAIN = "Run `moxi install comms --with cache --replace --skills` again to finish.\n"


def finished(fake) -> dict[str, bool]:
    """Each module of the fake environment, and whether its settle step came to its end."""
    return {found.name: _settle.setup_finished(found.name) for found in modules.scan()}


def run_printed(fake, capsys, err) -> str:
    """Run the command `err` tells to run again, with the cause gone; its output."""
    command = err.partition("Run `")[2].partition("`")[0].split()
    assert command[:2] == ["moxi", "install"], err
    fake.interrupt, fake.raises = set(), None
    fake.setups.clear()
    fake.replaces.clear()
    fake.skills.clear()
    code, out, err = moxi_install(capsys, *command[2:])
    assert code == 0, err
    return out


@pytest.mark.parametrize("past_setup", [False, True], ids=["in setup", "past setup"])
@pytest.mark.parametrize("module, left", [
    ("turns", ["turns", "comms", "cache"]), ("comms", ["comms", "cache"]),
    ("cache", ["comms", "cache"])])
def test_the_command_after_a_stop_finishes_every_module_as_typed(
        fake, capsys, module, left, past_setup):
    fake.interrupt = {module}
    fake.past_setup = {module} if past_setup else set()
    code, _, err = moxi_install(capsys, "comms", *TYPED)
    assert code == 1 and AGAIN in err
    run_printed(fake, capsys, err)
    assert fake.setups == left
    assert set(fake.replaces) == {True} and set(fake.skills) == {True}
    assert finished(fake) == {"turns": True, "comms": True, "cache": True}


@pytest.mark.parametrize("call", [1, 2], ids=["the module", "the extra"])
def test_the_command_after_a_stop_in_a_package_install_is_as_typed(
        fake, capsys, monkeypatch, call):
    real = fake.run

    def run(argv, *args, **kwargs):
        fake.raises = KeyboardInterrupt() if len(fake.runs) == call - 1 else None
        return real(argv, *args, **kwargs)
    monkeypatch.setattr(install, "run", run)
    code, _, err = moxi_install(capsys, "comms", *TYPED)
    assert code == 130 and f"moxi install: interrupted. {AGAIN}" in err
    monkeypatch.setattr(install, "run", real)
    run_printed(fake, capsys, err)
    assert finished(fake) == {"turns": True, "comms": True, "cache": True}


@pytest.mark.parametrize("do", ["begin", "end"])
def test_the_command_after_a_stop_while_the_list_is_read_is_as_typed(
        fake, capsys, monkeypatch, do):
    real = install.choice_list

    def stopped(python, request):
        if request["do"] == do:
            raise KeyboardInterrupt
        return real(python, request)
    monkeypatch.setattr(install, "choice_list", stopped)
    code, _, err = moxi_install(capsys, "comms", *TYPED)
    assert code == 130 and f"moxi install: interrupted. {AGAIN}" in err
    monkeypatch.setattr(install, "choice_list", real)
    run_printed(fake, capsys, err)
    assert finished(fake) == {"turns": True, "comms": True, "cache": True}


def test_a_stop_while_the_install_waits_for_the_lock_gives_the_command(fake, capsys,
                                                                       monkeypatch):
    def lock():
        raise KeyboardInterrupt
    monkeypatch.setattr(install, "_core_lock", lock)
    code, _, err = moxi_install(capsys, "comms", *TYPED)
    assert code == 130
    assert err == f"moxi install: interrupted. {AGAIN}moxi: interrupted\n"


@pytest.mark.parametrize("past_setup", [False, True], ids=["in setup", "past setup"])
def test_a_plain_run_after_a_kill_finishes_an_extra_that_is_here(fake, capsys, past_setup):
    """The extra's package is in with what it needs, and nothing was printed."""
    fake.interrupt = {"cache"}
    fake.past_setup = {"cache"} if past_setup else set()
    moxi_install(capsys, "comms", "--all")
    fake.interrupt = set()
    fake.setups.clear()
    code, out, err = moxi_install(capsys, "comms", "--without", "cache")
    assert code == 0 and fake.setups == ["comms"]
    fake.setups.clear()
    code, out, err = moxi_install(capsys, "comms")
    assert code == 0, err
    assert fake.setups == ["comms", "cache"]
    assert "This list again: moxi modules --choices" in out      # the whole list
    fake.setups.clear()
    assert moxi_install(capsys, "comms")[0] == 0
    assert fake.setups == ["comms"]


def test_a_run_finds_the_modules_an_extra_brings_by_what_it_requires(fake, capsys,
                                                                     monkeypatch):
    """The extra has a name of its own, and one of its modules comes with a second extra."""
    monkeypatch.setitem(CATALOG, "moxi-door", dict(module="door", requires=("moxi-ring",)))
    monkeypatch.setitem(CATALOG, "moxi-ring", dict(module="ring"))
    monkeypatch.setitem(CATALOG, "moxi-comms", dict(
        CATALOG["moxi-comms"], OPTIONAL="{'apps': 'Reaches the apps.'}",
        extras={"apps": ["moxi-door", "moxi-comms[hold]"], "hold": ["moxi-cache"]}))
    fake.interrupt = {"cache"}
    code, _, err = moxi_install(capsys, "comms", "--with", "apps")
    assert code == 1 and fake.setups == ["turns", "comms", "cache"], err
    fake.interrupt = set()
    fake.setups.clear()
    code, _, err = moxi_install(capsys, "comms")
    assert code == 0, err
    assert fake.setups == ["comms", "cache", "ring", "door"]


def test_an_extra_finishes_a_module_it_requires_that_was_left_unfinished(fake, capsys,
                                                                         monkeypatch):
    monkeypatch.setitem(CATALOG, "moxi-ring", dict(module="ring"))
    monkeypatch.setitem(CATALOG, "moxi-cache", dict(CATALOG["moxi-cache"],
                                                    requires=("moxi-ring",)))
    fake.interrupt = {"ring"}
    assert moxi_install(capsys, "ring", "--third-party")[0] == 1
    fake.interrupt = set()
    assert moxi_install(capsys, "comms", "--none")[0] == 0
    fake.setups.clear()
    code, _, err = moxi_install(capsys, "comms", "--with", "cache")
    assert code == 0, err
    assert fake.setups == ["comms", "ring", "cache"]


def test_a_module_given_by_from_alone_is_finished_by_the_printed_command(fake, capsys):
    source = f"moxi-codex@{file_uri('/w/codex.whl')}"
    fake.interrupt = {"comms"}
    code, _, err = moxi_install(capsys, "comms", "--from", source)
    assert code == 1 and "codex" in {found.name for found in modules.scan()}
    fake.interrupt = set()
    code, _, err = moxi_install(capsys, "comms", "--from", source)
    assert code == 0, err
    assert finished(fake) == {"turns": True, "comms": True, "codex": True}


def test_a_failed_modules_command_gives_the_flags_again(fake, capsys):
    fake.fail_setup = {"turns"}
    code, out, err = moxi_install(capsys, "comms", *TYPED, "--accept-diff")
    again = "moxi install turns --replace --accept-diff --skills"
    assert code == 1
    assert f"; run `{again}` again once the cause is fixed.\n" in err
    assert f"            run again: {again}\n" in out
    code, out, err = moxi_install(capsys, "turns", "--no-skills", "--set", "e=2")
    assert "run: moxi install turns --no-skills --set e=2\n" in err


def test_install_without_answers_ahead(fake, capsys):
    code, out, _ = moxi_install(capsys, "comms", "--all", "--without", "codex")
    assert code == 0
    assert fake.runs[-1][3:6] == ["moxi", "--with", "moxi-comms[cache]"]


def test_install_refuses_an_extra_the_module_does_not_declare(fake, capsys):
    code, _, err = moxi_install(capsys, "comms", "--with", "nope")
    assert code == 1 and "comms declares no extra nope (its extras: cache, codex)" in err


def test_install_refuses_with_and_without_the_same_extra(fake, capsys):
    code, _, err = moxi_install(capsys, "comms", "--with", "cache", "--without", "cache")
    assert code == 1 and "both name cache" in err and fake.runs == []


def test_install_refuses_a_bad_name_or_a_verb(fake, capsys):
    assert "not a module name" in moxi_install(capsys, "Comms")[2]
    assert "moxi's own commands" in moxi_install(capsys, "config")[2]
    assert "moxi's own commands" in moxi_install(capsys, "check")[2]
    assert "moxi's own commands" in moxi_install(capsys, "doctor")[2]
    assert "a name moxi keeps for itself" in moxi_install(capsys, "installs")[2]


def test_install_refuses_test_saying_why(fake, capsys):
    code, _, err = moxi_install(capsys, "test")
    assert code == 1 and fake.runs == []
    assert ("'test' is a name moxi keeps for itself, not a module: its variables would "
            "start MOXI_TEST_, which moxi-dev's test tiers use") in err


def test_install_from_puts_every_spec_into_the_same_run(fake, capsys):
    code, _, err = moxi_install(capsys, "comms", "--none",
                                "--from", "moxi-comms @ git+https://h/comms@main",
                                "--from", "moxi-turns @ git+https://h/turns@main")
    assert code == 0, err
    assert fake.runs == [["/fake/uv", "tool", "install", "moxi",
                          "--with", "moxi-comms @ git+https://h/comms@main",
                          "--with", "moxi-turns @ git+https://h/turns@main",
                          "--find-links", "file:///w", *url_flags()]]
    # The next run keeps both sources from the receipt.
    moxi_install(capsys, "comms", "--with", "cache",
                 "--from", "moxi-cache @ git+https://h/cache@main")
    assert fake.runs[-1][3:10] == [
        "moxi", "--with", "moxi-comms[cache] @ git+https://h/comms@main",
        "--with", "moxi-turns @ git+https://h/turns@main",
        "--with", "moxi-cache @ git+https://h/cache@main"]


def test_install_failure_sets_nothing_up_and_names_the_closure(fake, capsys):
    fake.fail_run = True
    code, _, err = moxi_install(capsys, "comms",
                                "--from", "moxi-comms @ git+https://h/comms")
    assert code == 1
    assert "the install failed (exit 1); nothing was set up" in err
    assert "one --from for each Moxi distribution the module needs" in err
    assert fake.setups == []


def test_install_a_failed_setup_keeps_the_install(fake, capsys):
    fake.fail_setup.add("turns")
    code, out, err = moxi_install(capsys, "comms", "--none")
    assert code == 1
    assert "setup turns: failed (exit 1). The install stays" in err
    assert ("Installed comms 0.1.0, with turns 0.1.0.\n\nNeeds a look\n"
            "  turns     its setup didn't finish; see above\n"
            "            run again: moxi install turns\n") in out


def test_install_a_distribution_that_is_no_module(fake, capsys):
    CATALOG["moxi-nomod"] = {}
    try:
        code, _, err = moxi_install(capsys, "nomod", "--third-party")
    finally:
        del CATALOG["moxi-nomod"]
    assert code == 1 and "no installed distribution declares the Moxi module" in err


def test_install_in_a_plain_env(site, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    fake = Fake(site, tmp_path, monkeypatch, kind=install.PLAIN)
    code, _, err = moxi_install(capsys, "comms", "--with", "cache")
    assert code == 0, err
    assert fake.runs[0] == ["/fake/uv", "pip", "install", "--python", sys.executable,
                            "moxi-comms"]
    assert fake.runs[1][-1] == "moxi-comms[cache]"
    assert fake.cwds == [moxi.paths.core().state_dir()] * 2


def test_a_plain_env_install_takes_a_relative_from_where_you_are(site, tmp_path, monkeypatch,
                                                                 capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    fake = Fake(site, tmp_path, monkeypatch, kind=install.PLAIN)
    monkeypatch.chdir(tmp_path)
    code, _, err = moxi_install(capsys, "comms", "--none", "--from", "moxi-comms @ ./w/c.whl")
    assert code == 0, err
    assert fake.runs[0][-1] == f"moxi-comms @ {(tmp_path / 'w' / 'c.whl').as_uri()}"
    assert fake.cwds == [moxi.paths.core().state_dir()]


def test_the_installer_dir_is_made_at_a_first_install():
    where = moxi.paths.core().state_dir()
    assert not where.exists()
    assert install._installer_dir() == where and where.is_dir()


def test_run_gives_the_child_this_env_and_the_working_dir(tmp_path, monkeypatch, capfd):
    monkeypatch.setenv("MADEUP_KEPT_VALUE", "kept")
    code = install.run([sys.executable, "-P", "-c",
                        "import os; print(os.getcwd(), os.environ['MADEUP_KEPT_VALUE'], "
                        "os.environ['MADEUP_ADDED_VALUE'])"],
                       {"MADEUP_ADDED_VALUE": "added"}, cwd=tmp_path)
    assert code == 0
    assert capfd.readouterr().out.splitlines()[-1] == f"{tmp_path} kept added"


def test_install_in_a_plain_env_keeps_a_direct_source(site, tmp_path, monkeypatch,
                                                             capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    fake = Fake(site, tmp_path, monkeypatch, kind=install.PLAIN)
    fake.installed |= {"moxi-comms", "moxi-turns"}
    spec = CATALOG["moxi-comms"]
    site.module("comms", requires=spec["requires"], extras=spec["extras"],
                OPTIONAL=spec["OPTIONAL"],
                direct_url={"url": "https://h/comms",
                            "vcs_info": {"vcs": "git", "commit_id": "abc",
                                         "requested_revision": "main"}})
    site.module("turns")
    code, _, err = moxi_install(capsys, "cache")
    assert code == 0, err
    assert fake.runs[0][-1] == "moxi-comms[cache] @ git+https://h/comms@main"


def test_install_snapshot_and_run_in_a_fresh_process(tmp_path, monkeypatch):
    """The real `snapshot` and `run`, against this interpreter."""
    info = install.snapshot(sys.executable)
    assert info["python"] == sys.executable
    assert install.run(["/nonexistent/uv"]) == 127


def test_the_install_steps_fresh_processes_start_with_safe_path(monkeypatch):
    """A real child of `snapshot` reports `sys.flags.safe_path`."""
    monkeypatch.setattr(install, "_SNAPSHOT", "import json, sys\n"
                        "print(json.dumps({'safe_path': sys.flags.safe_path}))\n")
    assert install.snapshot(sys.executable) == {"safe_path": True}


def test_install_passes_replace_to_each_settle_step(fake, capsys):
    code, _, err = moxi_install(capsys, "comms", "--replace")
    assert code == 0, err
    assert fake.setups == ["turns", "comms"] and fake.replaces == [True, True]


@pytest.mark.parametrize("flag, answer", [("--skills", True), ("--no-skills", False),
                                          (None, None)])
def test_install_passes_the_skills_answer_to_each_settle_step(fake, capsys, flag, answer):
    code, _, err = moxi_install(capsys, "comms", *([flag] if flag else []))
    assert code == 0, err
    assert fake.setups == ["turns", "comms"] and fake.skills == [answer, answer]


def test_skills_and_no_skills_together_are_refused(fake, capsys):
    code, _, err = moxi_install(capsys, "comms", "--skills", "--no-skills")
    assert code == 2 and "not allowed with argument --skills" in err
    assert fake.runs == []


def test_skills_form_sets_the_core_setting_before_any_settle_step(fake, capsys, monkeypatch):
    from moxi import config

    seen = []
    real = fake.run_settle

    def settle(python, module, **kwargs):
        seen.append(config.load("moxi", config._core_schema())["skills.form"])
        return real(python, module, **kwargs)
    monkeypatch.setattr(install, "run_settle", settle)
    code, out, err = moxi_install(capsys, "comms", "--skills-form", "copy")
    assert code == 0, err
    assert "skills.form set to copy" in out
    assert seen == ["copy", "copy"]
    assert config.history("moxi", "skills.form")[-1]["by"] == "moxi install"
    code, _, err = moxi_install(capsys, "comms", "--skills-form", "hardlink")
    assert code == 2 and "invalid choice" in err


def test_set_gives_each_module_the_install_sets_up_its_own_values(fake, capsys):
    code, _, err = moxi_install(capsys, "comms", "--with", "cache", "--set", "a.b=1",
                                "--set", "turns:c=x=y", "--set", "comms:d=",
                                "--set", "cache:rows.one:two=-3")
    assert code == 0, err
    assert fake.setups == ["turns", "comms", "cache"]
    assert fake.values == {"turns": [("c", "x=y")], "comms": [("a.b", "1"), ("d", "")],
                           "cache": [("rows.one:two", "-3")]}


def test_set_goes_to_a_module_that_is_already_there(fake, capsys):
    fake.site.module("turns")
    code, _, err = moxi_install(capsys, "turns", "--set", "c=1")
    assert code == 0, err
    assert fake.runs == [] and fake.values == {"turns": [("c", "1")]}


def test_a_value_for_a_module_the_install_did_not_set_up_ends_it_with_1(fake, capsys):
    fake.site.module("turns")
    _settle.record_setup("turns", "0.1.0")    # set up here before, so left alone
    code, out, err = moxi_install(capsys, "comms", "--none", "--set", "turns:c=a b",
                                  "--set", "cache:d=1", "--set", "e=2")
    assert code == 1
    assert "Installed comms 0.1.0." in out
    assert fake.values == {"comms": [("e", "2")]}
    from moxi.terminal import pasted_line

    shown = pasted_line(["moxi", "config", "set", "turns", "c", "a b"])
    assert f"turns: c not set: this install did not set turns up. Run: {shown}\n" in err
    # Cache isn't here, so the install that sets it up is what takes its value.
    assert ("cache: d not set: this install did not set cache up. Run: "
            "moxi install cache --set d=1\n") in err
    assert "comms: e" not in err


@pytest.mark.parametrize("text, why", [
    ("c", "'c' is not [MODULE:]KEY=VALUE"), ("=1", "'=1' is not [MODULE:]KEY=VALUE"),
    ("turns:=1", "'turns:=1' is not [MODULE:]KEY=VALUE"),
    ("Turns:c=1", "'Turns' in 'Turns:c=1' is not a module name")])
def test_a_set_that_is_not_key_equals_value_is_refused(fake, capsys, text, why):
    code, _, err = moxi_install(capsys, "comms", "--set", text)
    assert code == 2 and why in err
    assert fake.runs == [] and fake.setups == []


def test_the_core_s_own_setting_is_refused_before_anything_is_installed(fake, capsys):
    code, _, err = moxi_install(capsys, "comms", "--set", "moxi:skills.form=copy")
    assert code == 1
    assert "run: moxi config set moxi skills.form copy" in err
    assert fake.runs == [] and fake.setups == []


@pytest.mark.parametrize("key, value", [("snap.on_timer", "true"), ("snap.on_timer", "false"),
                                        ("snap", "{on_timer = true}")])
def test_the_switch_of_a_present_module_s_timer_is_refused_before_anything_is_installed(
        fake, capsys, key, value):
    fake.site.module("turns", TIMERS="{'snap': {'command': 'moxi-turns-snap', "
                                     "'every': '5m', 'switch': 'snap.on_timer'}}")
    code, _, err = moxi_install(capsys, "comms", "--set", f"turns:{key}={value}")
    assert code == 1
    from moxi.terminal import pasted_line

    shown = pasted_line(["moxi", "config", "set", "turns", key, value])
    assert (f"turns: {key} not set, and nothing was installed: it is a timer's switch, and "
            "an install turns no timer on for you. Once the module is installed, run: "
            f"{shown}\n") in err
    assert fake.runs == [] and fake.setups == []


@pytest.mark.parametrize("only", ["--setup-only", "--units-only"])
def test_set_is_refused_with_the_setup_or_the_units_alone(fake, capsys, only):
    fake.site.module("turns")
    code, _, err = moxi_install(capsys, "turns", only, "--set", "c=1", "--set", "cache:d=2")
    assert code == 2
    assert ("drop --set; to set a value, first run: moxi config set turns c 1, then: "
            "moxi config set cache d 2") in err
    assert fake.setup_onlys == [] and fake.units_onlys == []


# -- the way on of an install that stops before a value is written ----------------------------

def follow(fake, capsys, err) -> tuple[int, str]:
    """Run the commands that the last line of `err` naming some tells the person to run,
    in order, with whatever stopped the install put right; the last one's code and stderr.
    No word here holds a space or a quote."""
    line = [line for line in err.splitlines() if "run: moxi " in line.lower()][-1]
    fake.interrupt.clear()
    fake.fail_setup.clear()
    fake.broken.clear()
    fake.fail_run, fake.raises = False, None
    code, said = 0, ""
    for command in line[line.lower().index("run: ") + len("run: "):].split(", then: "):
        words = [word.strip("'") for word in command.split()]
        if words[:3] == ["moxi", "config", "set"]:
            module, key, value = words[3:]
            fake.config.setdefault(module, {})[key] = value
        else:
            assert words[:2] == ["moxi", "install"], command
            code, _, said = moxi_install(capsys, *words[2:])
    return code, said


SETS = ("--set", "old=no", "--set", "turns:t=2", "--set", "cache:c=3")


@pytest.mark.parametrize("stop, module, line, setups", [
    # In a required module: it is set up by a command of its own, then the rest.
    ("interrupt", "turns", "Not set: old, turns:t, cache:c. To finish, run: "
     "moxi install turns --set t=2, then: "
     "moxi install comms --with cache --set old=no --set cache:c=3",
     ["turns", "comms", "cache"]),
    ("interrupt", "comms", "Not set: old, cache:c. To finish, run: "
     "moxi install comms --with cache --set old=no --set cache:c=3", ["comms", "cache"]),
    ("interrupt", "cache", "Not set: cache:c. To finish, run: "
     "moxi install cache --set c=3, then: moxi install comms --with cache",
     ["cache", "comms"]),
    # A failed step names its own module's; the install goes on with the others.
    ("fail_setup", "turns", "Not set: t. Once the cause is fixed, run: "
     "moxi install turns --set t=2", ["turns"]),
    ("fail_setup", "comms", "Not set: old. Once the cause is fixed, run: "
     "moxi install comms --set old=no", ["comms"]),
    ("fail_setup", "cache", "Not set: c. Once the cause is fixed, run: "
     "moxi install cache --set c=3", ["cache"]),
])
def test_a_settle_step_that_ends_before_its_values_names_them_in_the_way_on(
        fake, capsys, stop, module, line, setups):
    getattr(fake, stop).add(module)
    code, _, err = moxi_install(capsys, "comms", "--with", "cache", *SETS)
    assert code == 1
    assert f"{line}\n" in err
    fake.setups.clear()
    code, err = follow(fake, capsys, err)
    assert code == 0, err
    assert fake.setups == setups
    assert fake.read == {"comms": {"old": "no"}, "turns": {"t": "2"}, "cache": {"c": "3"}}


@pytest.mark.parametrize("stop, line", [
    ("interrupt", "interrupted in comms's settle step; no later step ran. Run `moxi install "
                  "comms --none` again to finish."),
    ("fail_setup", "setup comms: failed (exit 1). The install stays; run `moxi install comms` "
                   "again once the cause is fixed.")])
def test_a_value_that_was_written_is_not_named_again(fake, capsys, stop, line):
    getattr(fake, stop).add("comms")
    fake.late.add("comms")
    code, _, err = moxi_install(capsys, "comms", "--none", "--set", "old=no")
    assert code == 1
    assert line in err and "Not set" not in err
    getattr(fake, stop).clear()
    assert moxi_install(capsys, "comms")[0] == 0
    assert fake.read["comms"] == {"old": "no"}


def test_a_refused_value_must_be_put_right_in_the_way_on_and_later_ones_are_kept(
        fake, capsys):
    fake.refused.add("bad")
    code, _, err = moxi_install(capsys, "comms", "--none", "--set", "a=1", "--set", "bad=x9",
                                "--set", "old=no")
    assert code == 1
    assert ("Not set: bad, old. Once the cause is fixed, put bad right in this command, as "
            "KEY=VALUE, or take it out, then run: moxi install comms --set bad --set old=no\n"
            ) in err
    assert "x9" not in err
    fake.setups.clear()
    code, said = follow(fake, capsys, err)           # as printed: refused, nothing set up
    assert code == 2 and "'bad' is not [MODULE:]KEY=VALUE" in said
    assert fake.setups == [] and "comms" not in fake.read
    fake.refused.clear()
    code, said = follow(fake, capsys, err.replace("--set bad", "--set bad=7"))
    assert code == 0, said
    assert fake.read["comms"] == {"a": "1", "bad": "7", "old": "no"}


def test_a_timer_s_switch_refused_at_the_settle_step_stays_out_of_the_way_on(fake, capsys):
    fake.timers.add("tick")
    code, _, err = moxi_install(capsys, "comms", "--none", "--set", "tick=no",
                                "--set", "old=no")
    assert code == 1
    assert ("Not set: old. Once the cause is fixed, run: moxi install comms --set old=no\n"
            ) in err
    assert follow(fake, capsys, err)[0] == 0
    assert fake.read["comms"] == {"old": "no"}


def test_a_timer_s_switch_not_reached_is_given_by_its_own_command(fake, capsys, monkeypatch):
    """The step ended before the child could refuse it, and the module is here to ask."""
    monkeypatch.setitem(CATALOG, "moxi-turns", dict(
        CATALOG["moxi-turns"], TIMERS="{'tick': {'command': 'moxi-turns-tick', 'every': '5m', "
                                      "'switch': 'tick.enabled'}}"))
    fake.interrupt.add("turns")
    code, _, err = moxi_install(capsys, "comms", "--none", "--set", "turns:tick.enabled=no",
                                "--set", "turns:t=2")
    assert code == 1
    assert ("Not set: turns:tick.enabled, turns:t. To finish, run: moxi install turns --set "
            "t=2, then: moxi install comms --none, then: moxi config set turns tick.enabled "
            "no\n") in err
    assert follow(fake, capsys, err)[0] == 0
    assert fake.read["turns"] == {"t": "2"}
    assert fake.config["turns"] == {"t": "2", "tick.enabled": "no"}


def test_a_module_already_here_keeps_its_value_through_config_set(fake, capsys):
    fake.site.module("turns")
    _settle.record_setup("turns", "0.1.0")    # set up here before, so left alone
    fake.interrupt.add("comms")
    code, _, err = moxi_install(capsys, "comms", "--none", "--set", "turns:t=2")
    assert code == 1
    assert ("Not set: turns:t. To finish, run: moxi config set turns t 2, then: moxi install "
            "comms --none\n") in err
    assert follow(fake, capsys, err)[0] == 0
    assert fake.config["turns"] == {"t": "2"}


@pytest.mark.parametrize("raises, code, first", [
    (None, 1, "the install failed (exit 1); nothing was set up."),
    (KeyboardInterrupt(), 130, "moxi install: interrupted. "),
    (InstallError("uv is too old"), 1, "moxi install: uv is too old\n")])
def test_a_package_install_that_ends_early_gives_the_whole_command_again(
        fake, capsys, raises, code, first):
    fake.fail_run, fake.raises = True, raises
    source = f"moxi-turns@{file_uri('/w/turns.whl')}"
    got, _, err = moxi_install(capsys, "comms", "--with", "cache", "--no-skills",
                               "--from", source, *SETS)
    assert got == code
    assert first in err
    assert "Not set: old, turns:t, cache:c. " in err
    from moxi.terminal import pasted_line

    again = pasted_line(["moxi", "install", "comms", "--with", "cache", "--from", source,
                         "--no-skills", *SETS])
    assert f"run: {again}\n" in err
    assert fake.setups == []
    got, said = follow(fake, capsys, err)
    assert got == 0, said
    assert fake.read == {"comms": {"old": "no"}, "turns": {"t": "2"}, "cache": {"c": "3"}}


def test_an_error_nobody_foresaw_names_the_values_too(fake, capsys):
    fake.raises = OSError("no space")
    with pytest.raises(OSError, match="no space"):
        moxi_install(capsys, "comms", "--set", "old=no")
    err = capsys.readouterr().err
    assert "moxi install: stopped. Not set: old. To finish, run: moxi install comms --set " \
           "old=no\n" in err


def test_an_extra_whose_install_failed_keeps_its_value(fake, capsys, monkeypatch):
    real = fake.run

    def run(argv, *args, **kwargs):
        fake.fail_run = bool(fake.runs)
        return real(argv, *args, **kwargs)
    monkeypatch.setattr(install, "run", run)
    code, _, err = moxi_install(capsys, "comms", "--with", "cache", *SETS)
    assert code == 1
    assert ("cache: c not set: this install did not set cache up. Run: moxi install cache "
            "--set c=3\n") in err
    monkeypatch.setattr(install, "run", real)
    assert follow(fake, capsys, err)[0] == 0
    assert fake.read["cache"] == {"c": "3"}


def test_the_line_after_the_list_keeps_an_extras_value(fake, capsys):
    code, out, err = moxi_install(capsys, "comms", "--none", "--set", "cache:c=3",
                                  "--set", "codex:x=1")
    assert code == 1
    assert "  cache     Holds a cold send\n" in out
    assert ("cache: c, codex: x not set: this install did not set cache, codex up. Run: moxi "
            "install cache --set c=3 --set codex:x=1\n") in err


def test_a_failed_step_names_the_value_of_an_extra_it_would_ask_about(fake, capsys):
    """At a terminal the command run again asks about cache, and yes sets it up."""
    fake.fail_setup.add("comms")
    code, _, err = moxi_install(capsys, "comms", "--none", "--set", "cache:c=3")
    assert code == 1
    assert "setup comms: failed (exit 1). The install stays. Not set: cache:c. " in err
    assert "run: moxi install comms --set cache:c=3\n" in err


def test_a_module_that_was_skipped_keeps_its_value(fake, capsys):
    fake.broken.add("turns")
    code, _, err = moxi_install(capsys, "comms", "--none", "--set", "turns:t=2")
    assert code == 1
    assert "setup turns: skipped, the module is broken: it is bent\n" in err
    assert ("turns: t not set: this install did not set turns up. Run: moxi install turns "
            "--set t=2\n") in err
    assert follow(fake, capsys, err)[0] == 0
    assert fake.read["turns"] == {"t": "2"}


def test_a_value_refused_before_the_install_names_the_others(fake, capsys):
    code, _, err = moxi_install(capsys, "comms", "--none", "--set", "moxi:skills.form=copy",
                                "--set", "old=no")
    assert code == 1
    assert "run: moxi config set moxi skills.form copy\n" in err
    assert ("Not set: old. To install with the rest, run: moxi install comms --none --set "
            "old=no\n") in err
    assert follow(fake, capsys, err)[0] == 0
    assert fake.read["comms"] == {"old": "no"}


@pytest.mark.parametrize("argv", [["comms", "--with", "nope"], ["commms"], ["Comms"],
                                  ["comms", "--with", "cache", "--without", "cache"]])
def test_a_command_refused_as_typed_says_which_values_it_held(fake, capsys, argv):
    code, _, err = moxi_install(capsys, *argv, "--set", "old=no")
    assert code != 0 and fake.setups == []
    assert err.endswith("\nNot set: old. Keep --set in the command you run instead.\n")
    plain = moxi_install(capsys, *argv)[2]
    assert err.startswith(plain.rstrip("\n"))


def test_a_stopped_install_without_set_names_no_value(fake, capsys):
    fake.fail_run = True
    assert moxi_install(capsys, "comms")[2] == (
        f"moxi install: comms can't be installed beside moxi {version('moxi')}; the lines "
        f"above say why. Nothing was changed.\n")
    fake.fail_run, fake.raises = False, KeyboardInterrupt()
    assert moxi_install(capsys, "comms") == (
        130, "", "moxi install: interrupted. Run `moxi install comms` again to finish.\n"
                 "moxi: interrupted\n")
    fake.raises = None
    fake.fail_setup.add("comms")
    _, out, err = moxi_install(capsys, "comms", "--none")
    assert err == ("setup comms: failed (exit 1). The install stays; run `moxi install comms` "
                   "again once the cause is fixed.\n")
    assert "            run again: moxi install comms\n" in out
    fake.interrupt.add("comms")
    assert moxi_install(capsys, "comms", "--none")[2] == (
        "moxi install: interrupted in comms's settle step; no later step ran. Run `moxi "
        "install comms --none` again to finish.\nWhat is on so far: moxi modules --choices\n")


def test_an_interrupted_settle_step_ends_the_install(fake, capsys):
    fake.interrupt.add("turns")
    code, out, err = moxi_install(capsys, "comms", "--none")
    assert code == 1
    assert fake.setups == ["turns"]            # comms' settle step never ran
    assert "interrupted in turns's settle step; no later step ran" in err
    assert "Installed comms" not in out        # nor the list
    assert err.endswith("\nWhat is on so far: moxi modules --choices\n")


def test_ctrl_c_in_the_install_itself_says_how_to_go_on(fake, capsys):
    from moxi import install as installing

    real = installing.choice_list

    def stopped(python, request):
        if request["do"] == "end":
            raise KeyboardInterrupt
        return real(python, request)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(install, "choice_list", stopped)
        code, _, err = moxi_install(capsys, "comms")
    assert code == 130
    assert err == ("moxi install: interrupted. Run `moxi install comms` again to finish.\n"
                   "What is on so far: moxi modules --choices\nmoxi: interrupted\n")


def test_a_run_again_prints_only_what_is_new(fake, capsys):
    moxi_install(capsys, "comms")
    code, out, err = moxi_install(capsys, "comms")
    assert (code, err) == (0, "")
    assert out.endswith("running its setup again.\n\n"
                        "Nothing changed. All of it: moxi modules --choices comms\n")
    code, out, _ = moxi_install(capsys, "comms", "--with", "cache")
    assert code == 0
    assert ("now on: comms[cache]: Holds a cold send.\n"
            "comms was already installed; its setup ran again. Installed cache 0.1.0.\n"
            "Nothing else changed. All of it: moxi modules --choices comms\n") in out


def test_a_run_after_one_cut_off_prints_the_whole_list(fake, capsys):
    fake.interrupt.add("turns")
    moxi_install(capsys, "comms")
    fake.interrupt.clear()
    code, out, _ = moxi_install(capsys, "comms")
    assert code == 0 and fake.asked_for[-1]["whole"] is True
    assert "This list again: moxi modules --choices" in out
    fake.asked_for.clear()
    moxi_install(capsys, "comms")
    assert [request["do"] for request in fake.asked_for] == ["begin", "end"]
    assert fake.asked_for[-1]["whole"] is False


def test_a_list_that_cant_be_read_leaves_the_exit_code(fake, capsys):
    fake.no_list = True
    code, _, err = moxi_install(capsys, "comms")
    assert (code, err) == (0, "The list of what is on and off can't be read (it is bent). "
                              "To see it: moxi modules --choices\n")
    fake.fail_setup.add("comms")
    code, _, err = moxi_install(capsys, "comms", "--set", "e=2")
    assert code == 1
    assert "setup failed for comms; see above. Run again: moxi install comms --set e=2\n" in err


def test_a_failed_modules_commands_keep_the_value_not_written(fake, capsys):
    fake.site.write("moxi_comms/skills/moxi-comms/SKILL.md", "---\nname: moxi-comms\n---\n")
    fake.fail_setup.add("comms")
    moxi_install(capsys, "comms", "--set", "e=2")
    failed = fake.asked_for[-1]["failed"]
    assert failed == [{"module": "comms", "words": None,
                       "command": "moxi install comms --set e=2",
                       "skills": "moxi install comms --skills --set e=2",
                       "put_right": ""}]


def test_a_failed_modules_rows_say_what_to_put_right_first(fake, capsys):
    fake.site.write("moxi_comms/skills/moxi-comms/SKILL.md", "---\nname: moxi-comms\n---\n")
    fake.site.module("comms", requires=("moxi-turns",), SKILLS="'skills'")
    fake.refused.add("a.bad")
    code, out, _ = moxi_install(capsys, "comms", "--set", "a.bad=1")
    assert code == 1
    first = ("            put a.bad right in this command, as KEY=VALUE, or take it out, "
             "then\n            run: moxi install comms ")
    assert (f"Needs a look\n  comms     its setup didn't finish; see above\n"
            f"{first}--set a.bad\n") in out
    assert f"  comms     Its skills for your agents\n{first}--skills --set a.bad\n" in out
    fake.no_list = True
    _, _, err = moxi_install(capsys, "comms", "--set", "a.bad=1", "--set", "b.bad=1")
    assert ("setup failed for comms; see above. Put a.bad right in this command, as "
            "KEY=VALUE, or take it out, then run: moxi install comms --set a.bad "
            "--set b.bad=1\n") in err


def test_the_list_is_read_in_a_fresh_process(monkeypatch, tmp_path):
    answer = install.choice_list(sys.executable, {"do": "begin"})
    assert isinstance(answer["lines"], list)
    with pytest.raises(InstallError):
        install.choice_list(sys.executable, {"do": "end"})      # it names no module
    with pytest.raises(InstallError):
        install.choice_list(str(tmp_path / "no-python"), {"do": "begin"})


def test_a_second_install_waits_for_the_first(fake, capsys):
    import subprocess
    import textwrap

    import moxi.paths

    lock = moxi.paths.core_lock()
    holder = subprocess.Popen([sys.executable, "-c", textwrap.dedent(f"""
        import os, sys, time
        from moxi import files
        with files.lock({str(lock)!r}):
            print("held", os.getpid(), flush=True)
            time.sleep(1.5)
        """)], stdout=subprocess.PIPE, text=True)
    try:
        # Its own pid: on Windows a venv's python.exe starts the interpreter as a child.
        said, _, own_pid = holder.stdout.readline().strip().partition(" ")
        assert said == "held"
        code, _, err = moxi_install(capsys, "turns", "--none")
    finally:
        holder.wait(PROC_WAIT_S)
    assert code == 0, err
    assert f"waiting for the core lock, which pid {own_pid} holds (an install or " \
           "uninstall, or a module reading or changing its units)" in err


def test_plain_env_without_uv_uses_pip(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None)
    assert install._plain_command([Req("moxi-comms", ["cache"])]) == [
        sys.executable, "-P", "-m", "pip", "install", "moxi-comms[cache]"]
    with pytest.raises(InstallError, match="editable"):
        install._plain_command([Req("moxi-x", editable="/src/x")])


# -- the catalogue gate ----------------------------------------------------------------------

def test_an_unlisted_name_is_refused_with_the_nearest_names(fake, capsys):
    code, out, err = moxi_install(capsys, "comm")
    assert code == 3
    assert ("moxi install: 'comm' is not a first-party Moxi module (`moxi modules "
            "--available` lists them). did you mean comms? To install a third-party "
            "module, give --third-party to take moxi-comm from the index, or --from "
            "with its source.") in err
    assert fake.runs == []


def test_an_unlisted_name_far_from_every_listed_one_suggests_nothing(fake, capsys):
    code, _, err = moxi_install(capsys, "zzzz")
    assert code == 3 and "did you mean" not in err


def test_third_party_installs_moxi_name_from_the_index_and_says_so(fake, capsys):
    CATALOG["moxi-extra"] = dict(module="extra")
    try:
        code, out, err = moxi_install(capsys, "extra", "--third-party")
    finally:
        del CATALOG["moxi-extra"]
    assert code == 0, err
    assert ("extra is not in Moxi's catalogue: installing moxi-extra from the index as a "
            "third-party module, not a first-party one.") in out
    assert fake.runs[0][3:5] == ["moxi", "--with"] and fake.runs[0][5] == "moxi-extra"


def test_a_from_for_the_module_s_own_distribution_passes_the_gate(fake, capsys):
    CATALOG["moxi-extra"] = dict(module="extra")
    try:
        code, _, err = moxi_install(capsys, "extra", "--from",
                                    "moxi-extra @ git+https://h/extra")
    finally:
        del CATALOG["moxi-extra"]
    assert code == 0, err


def test_a_from_for_another_distribution_does_not_pass_the_gate(fake, capsys):
    code, _, err = moxi_install(capsys, "extra", "--from",
                                "moxi-turns @ git+https://h/turns")
    assert code == 3 and "not a first-party Moxi module" in err


def test_an_unreleased_entry_is_refused_unless_from_gives_its_source(fake, capsys,
                                                                    monkeypatch):
    import moxi.catalogue as catalogue

    marked = catalogue.Catalogue(1, (catalogue.Entry("turns", "moxi-turns", "Turns.",
                                                     unreleased=True),), "shipped")
    monkeypatch.setattr(catalogue, "load", lambda env=None: marked)
    code, _, err = moxi_install(capsys, "turns", "--none")
    assert code == 3 and fake.runs == []
    assert "turns is not on PyPI yet; install it from a checkout with --from" in err
    code, _, err = moxi_install(capsys, "turns", "--none", "--from",
                                "moxi-turns @ git+https://h/turns")
    assert code == 0, err


def test_an_unlisted_module_already_installed_runs_its_setup_again(fake, capsys):
    fake.site.module("extra")
    code, out, err = moxi_install(capsys, "extra")
    assert code == 0, err
    assert "extra is already installed" in out


def _unreleased_turns(monkeypatch):
    import moxi.catalogue as catalogue

    marked = catalogue.Catalogue(1, (catalogue.Entry("turns", "moxi-turns", "Turns.",
                                                     unreleased=True),), "shipped")
    monkeypatch.setattr(catalogue, "load", lambda env=None: marked)


def test_setup_only_runs_an_installed_module_s_setup_with_no_install(fake, capsys,
                                                                    monkeypatch):
    """The fleet's case: a module the catalogue marks unreleased, installed here by other
    means. `--setup-only` passes no catalogue gate, environment check or index."""
    _unreleased_turns(monkeypatch)
    monkeypatch.setattr(install, "install_env", lambda: pytest.fail("environment checked"))
    monkeypatch.setattr(install, "snapshot", lambda python: pytest.fail("snapshot taken"))
    fake.site.module("turns", SETUP="'moxi_turns.setup:run'")
    code, out, err = moxi_install(capsys, "turns", "--setup-only")
    assert code == 0, err
    assert fake.setup_onlys == ["turns"]
    assert fake.runs == [] and fake.setups == []


def test_setup_only_of_a_module_not_installed_is_refused(fake, capsys):
    code, _, err = moxi_install(capsys, "turns", "--setup-only")
    assert code == 3
    assert "turns is not installed here, so it has no setup to run; install it: " \
           "moxi install turns" in err
    assert fake.setup_onlys == [] and fake.runs == []


def test_a_failed_or_interrupted_setup_only_exits_1(fake, capsys):
    fake.site.module("turns")
    fake.fail_setup.add("turns")
    code, _, _ = moxi_install(capsys, "turns", "--setup-only")
    assert code == 1
    fake.fail_setup.clear()
    fake.interrupt.add("turns")
    code, _, err = moxi_install(capsys, "turns", "--setup-only")
    assert code == 1
    assert "interrupted in turns's setup. Run `moxi install turns --setup-only` again" in err


@pytest.mark.parametrize("other", [["--none"], ["--with", "codex"], ["--replace"],
                                   ["--no-skills"], ["--skills-form", "copy"],
                                   ["--from", "moxi-turns @ git+https://h/turns"]])
def test_setup_only_takes_no_other_option(fake, capsys, other):
    fake.site.module("turns")
    code, _, err = moxi_install(capsys, "turns", "--setup-only", *other)
    assert code == 2
    shown = "--no-skills" if other[0] == "--no-skills" else other[0]
    assert f"--setup-only runs the module's setup alone and takes no other option; " \
           f"drop {shown}" in err
    assert fake.setup_onlys == []


@pytest.mark.parametrize("name", ["moxi", "doctor", "Bad"])
def test_setup_only_refuses_what_install_refuses_by_name(fake, capsys, name):
    code, _, _ = moxi_install(capsys, name, "--setup-only")
    assert code != 0 and fake.setup_onlys == []


@pytest.mark.parametrize("replace", [False, True])
def test_units_only_runs_an_installed_module_s_units_with_no_install(fake, capsys,
                                                                    monkeypatch, replace):
    _unreleased_turns(monkeypatch)
    monkeypatch.setattr(install, "install_env", lambda: pytest.fail("environment checked"))
    monkeypatch.setattr(install, "snapshot", lambda python: pytest.fail("snapshot taken"))
    fake.site.module("turns")
    code, _, err = moxi_install(capsys, "turns", "--units-only",
                                *(["--replace"] if replace else []))
    assert code == 0, err
    assert fake.units_onlys == [("turns", replace)]
    assert fake.runs == [] and fake.setups == [] and fake.setup_onlys == []


def test_units_only_of_a_module_not_installed_is_refused(fake, capsys):
    code, _, err = moxi_install(capsys, "turns", "--units-only")
    assert code == 3
    assert "turns is not installed here, so it has no units to write; install it: " \
           "moxi install turns" in err
    assert fake.units_onlys == [] and fake.runs == []


@pytest.mark.parametrize("child, code", [(3, 3), (1, 1), (2, 1)])
def test_units_only_exits_with_its_child_s_held_or_failed_code(fake, capsys, child, code):
    fake.site.module("turns")
    fake.units_code = child
    assert moxi_install(capsys, "turns", "--units-only")[0] == code


def test_an_interrupted_units_only_exits_1_naming_itself(fake, capsys):
    fake.site.module("turns")
    fake.interrupt.add("turns")
    code, _, err = moxi_install(capsys, "turns", "--units-only", "--replace")
    assert code == 1
    assert ("interrupted in turns's units. Run `moxi install turns --units-only --replace` "
            "again to finish.") in err


@pytest.mark.parametrize("other", [["--setup-only"], ["--none"], ["--with", "codex"],
                                   ["--no-skills"], ["--accept-diff"],
                                   ["--from", "moxi-turns @ git+https://h/turns"]])
def test_units_only_takes_no_option_but_replace(fake, capsys, other):
    fake.site.module("turns")
    code, _, err = moxi_install(capsys, "turns", "--units-only", *other)
    assert code == 2
    if other == ["--setup-only"]:
        assert "--setup-only runs the module's setup alone and takes no other option; " \
               "drop --units-only" in err
    else:
        assert "--units-only writes the module's units alone and takes no option but " \
               f"--replace; drop {other[0]}" in err
    assert fake.units_onlys == [] and fake.setup_onlys == []


def test_a_listed_name_installs_the_catalogue_s_distribution(fake, capsys, monkeypatch):
    import moxi.catalogue as catalogue

    seen = []
    real = catalogue.load

    def load(env=None):
        found = real(env)
        seen.append(found.get("turns"))
        return found

    monkeypatch.setattr(catalogue, "load", load)
    code, _, err = moxi_install(capsys, "turns", "--none")
    assert code == 0, err
    assert seen[0].distribution == "moxi-turns"
    assert fake.runs[0][5] == "moxi-turns"


# -- the running moxi's executables on Windows ------------------------------------------------


def _tool_env(root: Path) -> install.InstallEnv:
    """A uv tool environment's layout on Windows: its own `Scripts\\moxi.exe` and the copy
    on PATH the receipt names."""
    prefix, bin_dir = root / "tools" / "moxi", root / "bin"
    (prefix / "Scripts").mkdir(parents=True)
    bin_dir.mkdir()
    (prefix / "Scripts" / "moxi.exe").write_bytes(b"own")
    (bin_dir / "moxi.exe").write_bytes(b"on path")
    receipt = {"tool": {"requirements": [{"name": "moxi"}], "entrypoints": [
        {"name": "moxi", "install-path": (bin_dir / "moxi.exe").as_posix(), "from": "moxi"}]}}
    return install.InstallEnv(install.TOOL, prefix, "python", receipt)


def test_the_moxi_executables_are_moved_aside_with_a_copy_left_in_place(
        tmp_path, monkeypatch):
    monkeypatch.setattr(install, "_WINDOWS", True)
    env = _tool_env(tmp_path)
    own, on_path = env.prefix / "Scripts" / "moxi.exe", tmp_path / "bin" / "moxi.exe"
    left = on_path.with_name("moxi.exe.old-0000")
    left.write_bytes(b"an earlier run's")
    with install._moxi_moved_aside(env) as moved:
        assert sorted(p.parent for p in moved) == sorted([own.parent, on_path.parent])
        for aside, path, data in zip(moved, (own, on_path), (b"own", b"on path"),
                                     strict=True):
            assert aside.name.startswith("moxi.exe.old-") and aside.read_bytes() == data
            assert path.read_bytes() == data
        assert not left.exists(), "an earlier run's file is removed first"
        own.unlink()  # what uv removes is the copy
    assert [p.name for p in on_path.parent.iterdir()] == ["moxi.exe"]
    assert list(own.parent.iterdir()) == []


def test_a_plain_env_moves_its_own_moxi_aside(tmp_path, monkeypatch):
    monkeypatch.setattr(install, "_WINDOWS", True)
    (tmp_path / "Scripts").mkdir()
    (tmp_path / "Scripts" / "moxi.exe").write_bytes(b"own")
    with install._moxi_moved_aside(install.InstallEnv(install.PLAIN, tmp_path, "py")) as moved:
        assert [p.parent.name for p in moved] == ["Scripts"]
    assert [p.name for p in (tmp_path / "Scripts").iterdir()] == ["moxi.exe"]


def test_nothing_is_moved_aside_off_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(install, "_WINDOWS", False)
    env = _tool_env(tmp_path)
    with install._moxi_moved_aside(env) as moved:
        assert moved == []
    assert sorted(p.name for p in (tmp_path / "bin").iterdir()) == ["moxi.exe"]


@pytest.mark.skipif(sys.platform != "win32",
                    reason="Windows refuses to remove a running executable; POSIX doesn't")
def test_a_running_moxi_is_moved_aside_so_its_name_can_be_removed(tmp_path):
    import subprocess

    from moxi_dev.testing import console_script

    scripts = tmp_path / "Scripts"
    scripts.mkdir()
    path = console_script(scripts, "moxi", "import time\ntime.sleep(60)\n")
    env = install.InstallEnv(install.PLAIN, tmp_path, "py")
    running = subprocess.Popen([str(path)])
    try:
        deadline = time.monotonic() + PROC_WAIT_S
        while True:  # held once Windows has mapped the image
            try:
                with open(path, "r+b"):
                    pass
            except PermissionError:
                break
            assert time.monotonic() < deadline, "the stand-in never ran"
            time.sleep(0.05)
        with install._moxi_moved_aside(env) as moved:
            path.unlink()
            path.write_bytes(b"a new moxi")
        assert moved[0].exists(), "the running one stays until it exits"
    finally:
        running.kill()
        running.wait()
    with install._moxi_moved_aside(env):
        pass
    assert [p.name for p in scripts.iterdir()] == ["moxi.exe"]
    assert path.read_bytes() == b"a new moxi"


@pytest.mark.skipif(sys.platform != "win32",
                    reason="Windows refuses to rename a file open without delete sharing")
def test_a_moxi_whose_zip_this_process_has_read_is_moved_aside(tmp_path, monkeypatch):
    """Python runs a console script's `.exe` as a zip on `sys.path`, and
    `importlib.metadata` keeps a zip it has read open: the `moxi` running the install
    holds its own executable that way."""
    import importlib.metadata
    import zipfile

    scripts = tmp_path / "Scripts"
    scripts.mkdir()
    path = scripts / "moxi.exe"
    with zipfile.ZipFile(path, "w") as zip_fh:
        zip_fh.writestr("__main__.py", "")
    monkeypatch.syspath_prepend(str(path))
    importlib.invalidate_caches()
    list(importlib.metadata.distributions())
    with pytest.raises(PermissionError):
        path.rename(path.with_name("moxi.exe.held"))
    with install._moxi_moved_aside(install.InstallEnv(install.PLAIN, tmp_path, "py")) as moved:
        assert [p.parent for p in moved] == [scripts]
        path.unlink()
    assert list(scripts.iterdir()) == []
