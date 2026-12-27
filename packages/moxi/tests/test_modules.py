import importlib.metadata
import subprocess
import sys
from pathlib import Path

import pytest

import moxi.modules as modules
from moxi.modules import ABSENT, BROKEN, PRESENT


def test_installed_and_present_read_metadata_and_import_nothing(site):
    site.module("alpha", version="1.2.0")
    site.module("beta")
    entries = [e for e in modules.installed() if e.name in ("alpha", "beta")]
    assert entries == [
        modules.Entry("alpha", "moxi-alpha", "1.2.0", "moxi_alpha.module"),
        modules.Entry("beta", "moxi-beta", "0.1.0", "moxi_beta.module"),
    ]
    assert modules.present("alpha")
    assert not modules.present("gamma")
    assert "moxi_alpha.module" not in sys.modules
    assert "moxi_alpha" not in sys.modules


def test_the_site_installs_a_new_version_in_place_of_the_old(site):
    site.module("alpha", version="0.1.0")
    site.module("beta")
    (site.root / "Moxi.Alpha-0.0.9.egg-info").mkdir()
    site.module("alpha", version="0.2.0")
    infos = sorted(p.name for p in site.root.iterdir() if p.name.endswith("-info"))
    assert infos == ["moxi_alpha-0.2.0.dist-info", "moxi_beta-0.1.0.dist-info"]
    assert modules.load("alpha").version == "0.2.0"


def test_load_reads_the_announcement(site):
    site.write("moxi_alpha/api.py", "def hello():\n    return 'hi'\n")
    site.module("alpha", INTERFACES="frozenset({1, 2})", API="'moxi_alpha.api'",
                CLI="'moxi_alpha.cli:main'", SUMMARY="'Says hello.'",
                OPTIONAL="{'cache': 'Holds a send while the cache is cold.'}",
                GATED="{'moxi-alpha-codex': 'codex'}",
                INTERNAL_ENV="{'MOXI_ALPHA_NAME': 'stamped by the launcher'}",
                SETTINGS="'settings.toml'", SETUP="'moxi_alpha.setup:run'",
                SEGMENT="'moxi_alpha.segment'")
    found = modules.load("alpha")
    assert found.state == PRESENT and found.ok and found.reason == ""
    assert (found.distribution, found.version) == ("moxi-alpha", "0.1.0")
    assert found.target == "moxi_alpha.module"
    assert found.package == "moxi_alpha"
    assert found.interfaces == frozenset({1, 2})
    assert found.api_name == "moxi_alpha.api"
    assert found.api.hello() == "hi"
    assert found.cli == "moxi_alpha.cli:main"
    assert found.summary == "Says hello."
    assert dict(found.optional) == {"cache": "Holds a send while the cache is cold."}
    assert dict(found.gated) == {"moxi-alpha-codex": "codex"}
    assert dict(found.internal_env) == {"MOXI_ALPHA_NAME": "stamped by the launcher"}
    assert (found.settings, found.setup, found.segment) == (
        "settings.toml", "moxi_alpha.setup:run", "moxi_alpha.segment")


def test_found_is_frozen(site):
    site.module("alpha", OPTIONAL="{'x': 'y'}")
    found = modules.load("alpha")
    with pytest.raises(AttributeError):
        found.state = BROKEN
    with pytest.raises(AttributeError):
        del found.state
    with pytest.raises(TypeError):
        found.optional["z"] = "w"


def test_a_module_with_no_api_is_present_without_one(site):
    site.module("alpha")
    found = modules.load("alpha")
    assert found.state == PRESENT
    assert found.api is None and found.api_name is None


def test_no_claimant_is_absent(site):
    found = modules.load("nothere")
    assert found.state == ABSENT
    assert "nothere" in found.reason
    assert found.api is None


def test_two_claimants_are_broken_naming_both_in_the_full_scan(site):
    site.module("alpha", dist="moxi-alpha")
    site.distribution("other-alpha", "2.0", entry_points={"alpha": "moxi_alpha.module"})
    (found,) = [f for f in modules.scan() if f.name == "alpha"]
    assert found.state == BROKEN
    assert "moxi-alpha 0.1.0" in found.reason and "other-alpha 2.0" in found.reason
    # load reads moxi-alpha alone, so it never sees the second claimant.
    assert modules.load("alpha").state == PRESENT


class _Renamed(importlib.metadata.Distribution):
    """A distribution on a path that keeps its metadata directory under another private
    name than today's, as a later Python might."""

    def __init__(self, info: Path):
        self._where = info

    def read_text(self, filename):
        try:
            return (self._where / filename).read_text(encoding="utf-8")
        except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
            return None

    def locate_file(self, path):
        return self._where.parent / path


def test_the_scan_finds_a_distribution_without_its_private_path(site, monkeypatch):
    site.module("alpha")
    (info,) = site.root.glob("moxi_alpha-*.dist-info")
    assert not hasattr(_Renamed(info), "_path")
    discover = importlib.metadata.Distribution.discover
    monkeypatch.setattr(importlib.metadata.Distribution, "discover", classmethod(
        lambda cls, **kw: (_Renamed(d._path) for d in discover(**kw))))
    (found,) = [f for f in modules.scan() if f.name == "alpha"]
    assert found.state == PRESENT


def test_a_distribution_without_its_private_path_off_sys_path_is_not_seen(site, tmp_path):
    import shutil

    site.module("alpha")
    (info,) = site.root.glob("moxi_alpha-*.dist-info")
    assert modules._seen_by_load(_Renamed(info))
    moved = tmp_path / "elsewhere" / info.name
    shutil.copytree(info, moved)
    assert not modules._seen_by_load(_Renamed(moved))
    egg = site.root / "moxi_beta-0.1.0.egg-info"
    egg.mkdir()
    (egg / "PKG-INFO").write_text("Metadata-Version: 2.1\nName: moxi-beta\nVersion: 0.1.0\n")
    assert not modules._seen_by_load(_Renamed(egg))


@pytest.mark.parametrize("verb", ["config", "check"])
def test_a_core_verb_is_broken_naming_the_clash(site, verb):
    site.module(verb)
    found = modules.load(verb)
    assert found.state == BROKEN
    assert "verbs" in found.reason and f"moxi {verb}" in found.reason


def test_a_name_that_breaks_the_rule_is_broken_in_the_scan_and_absent_to_load(site):
    site.module("my_mod", package="mymod")
    (found,) = modules.scan()
    assert found.name == "my_mod" and found.state == BROKEN
    assert "not a Moxi module name" in found.reason
    found = modules.load("my_mod")
    assert found.state == ABSENT and "not a Moxi module name" in found.reason


def test_an_entry_point_naming_an_attribute_is_broken(site):
    site.write("moxi_alpha/__init__.py", "")
    site.write("moxi_alpha/module.py", "x = 1\n")
    site.distribution("moxi-alpha", entry_points={"alpha": "moxi_alpha.module:x"})
    assert "must name the announcement module" in modules.load("alpha").reason


def test_an_announcement_that_fails_to_import_is_broken(site):
    site.write("moxi_alpha/__init__.py", "")
    site.write("moxi_alpha/module.py", "raise RuntimeError('no good')\n")
    site.distribution("moxi-alpha", entry_points={"alpha": "moxi_alpha.module"})
    found = modules.load("alpha")
    assert found.state == BROKEN
    assert "RuntimeError: no good" in found.reason


def test_an_announcement_missing_names_takes_their_defaults(site):
    site.module("alpha", drop=("SETUP", "SEGMENT"))
    found = modules.load("alpha")
    assert found.state == PRESENT
    assert found.setup is None and found.segment is None


@pytest.mark.parametrize("name, value, words", [
    ("INTERFACES", "{1}", "frozenset of integers"),
    ("INTERFACES", "frozenset({'1'})", "frozenset of integers"),
    ("INTERFACES", "frozenset({True})", "frozenset of integers"),
    ("API", "'not a name'", "dotted module name"),
    ("CLI", "'moxi_alpha.cli'", "package.module:function"),
    ("SETUP", "3", "package.module:function"),
    ("SUMMARY", "'two\\nlines'", "one non-empty line"),
    ("SUMMARY", "''", "one non-empty line"),
    ("OPTIONAL", "['cache']", "map names to strings"),
    ("GATED", "{'x': 1}", "map names to strings"),
    ("SETTINGS", "''", "resource name"),
])
def test_an_announcement_value_of_the_wrong_shape_is_broken(site, name, value, words):
    site.module("alpha", **{name: value})
    found = modules.load("alpha")
    assert found.state == BROKEN
    assert name in found.reason and words in found.reason


def test_the_interface_check_runs_on_every_call(site):
    site.write("moxi_alpha/api.py", "VALUE = 7\n")
    site.module("alpha", version="0.3.0", INTERFACES="frozenset({2})",
                API="'moxi_alpha.api'")
    old = modules.load("alpha", interface=1)
    assert old.state == BROKEN
    assert old.reason == "moxi-alpha 0.3.0 offers interfaces {2}; the caller speaks 1"
    assert old.api is None
    assert "moxi_alpha.api" not in sys.modules
    new = modules.load("alpha", interface=2)
    assert new.state == PRESENT and new.api.VALUE == 7
    assert modules.load("alpha").state == PRESENT


def test_an_api_that_fails_to_import_is_broken(site):
    site.write("moxi_alpha/api.py", "import not_a_module_anywhere\n")
    site.module("alpha", API="'moxi_alpha.api'")
    found = modules.load("alpha")
    assert found.state == BROKEN
    assert "moxi_alpha.api" in found.reason and "ModuleNotFoundError" in found.reason


def test_one_record_per_name_per_process_until_reset(site):
    package = site.module("alpha")
    assert modules.load("alpha").state == PRESENT
    # The announcement turns bad on disk; this process keeps its record.
    (site.root / package / "module.py").write_text("raise RuntimeError('changed')\n")
    del sys.modules[f"{package}.module"]
    assert modules.load("alpha").state == PRESENT
    modules.reset()
    assert modules.load("alpha").state == BROKEN


def test_load_never_raises(site, monkeypatch):
    def boom(*args, **kwargs):
        raise OSError("metadata unreadable")

    monkeypatch.setattr(modules, "_read_text", boom)
    site.module("alpha")
    found = modules.load("alpha")
    assert found.state == BROKEN
    assert "metadata unreadable" in found.reason


def test_importing_the_core_loads_no_metadata_machinery():
    # The package sets the start mark and installs the light write hook. Every import of
    # the core runs it, so both halves use only the standard library modules already in
    # the process. The one standard module it may use is loaded first, so only the core's
    # own modules are counted, on every system.
    # An entry of None is no module: on Windows the core keeps `_wmi` from loading with one.
    code = ("import sys, __future__; before = set(sys.modules); "
            "import moxi; print(*sorted(name for name in set(sys.modules) - before "
            "if sys.modules[name] is not None))")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                         text=True, check=True)
    assert set(out.stdout.split()) == {"moxi", "moxi._mark", "moxi._guard"}
    code = ("import sys; import moxi.modules, moxi.names, moxi.paths, moxi.config; "
            "print('importlib.metadata' in sys.modules, 'tomllib' in sys.modules)")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                         text=True, check=True)
    assert out.stdout.split() == ["False", "False"]


# -- announced: the record without the API ---------------------------------------------------

def test_announced_reads_the_announcement_and_imports_no_api(site):
    site.write("moxi_alpha/api.py", "VALUE = 7\n")
    site.module("alpha", API="'moxi_alpha.api'", SEGMENT="'moxi_alpha.segment'")
    found = modules.announced("alpha")
    assert found.state == PRESENT and found.reason == ""
    assert (found.distribution, found.target, found.package) == (
        "moxi-alpha", "moxi_alpha.module", "moxi_alpha")
    assert (found.api_name, found.segment, found.api) == (
        "moxi_alpha.api", "moxi_alpha.segment", None)
    assert "moxi_alpha.module" in sys.modules
    assert "moxi_alpha.api" not in sys.modules


def test_announced_and_load_share_one_record(site):
    site.write("moxi_alpha/api.py", "VALUE = 7\n")
    site.module("alpha", API="'moxi_alpha.api'")
    first = modules.announced("alpha")
    loaded = modules.load("alpha")
    assert loaded.api.VALUE == 7 and loaded == first
    # After a load the API module is imported, and announced still hands back no API.
    assert modules.announced("alpha").api is None


def test_announced_does_not_see_an_api_that_fails_to_import(site):
    site.write("moxi_alpha/api.py", "import not_a_module_anywhere\n")
    site.module("alpha", API="'moxi_alpha.api'", SEGMENT="'moxi_alpha.segment'")
    assert modules.announced("alpha").state == PRESENT
    assert modules.load("alpha").state == BROKEN


def test_announced_for_an_absent_module(site):
    found = modules.announced("nothere")
    assert found.state == ABSENT and "nothere" in found.reason
    assert found.segment is None and found.api is None


def test_announced_for_a_broken_announcement(site):
    site.write("moxi_alpha/__init__.py", "")
    site.write("moxi_alpha/module.py", "raise RuntimeError('half written')\n")
    site.distribution("moxi-alpha", entry_points={"alpha": "moxi_alpha.module"})
    found = modules.announced("alpha")
    assert found.state == BROKEN and "half written" in found.reason
    assert found.segment is None


def test_announced_for_an_announcement_that_fails_its_check(site):
    site.module("alpha", SEGMENT="'not a dotted name'")
    found = modules.announced("alpha")
    assert found.state == BROKEN and "SEGMENT" in found.reason
    assert found.segment is None


def test_announced_never_raises(site, monkeypatch):
    def boom(*args, **kwargs):
        raise OSError("metadata unreadable")

    monkeypatch.setattr(modules, "_read_text", boom)
    site.module("alpha")
    found = modules.announced("alpha")
    assert found.state == BROKEN and "metadata unreadable" in found.reason
    assert found.segment is None


def test_announced_in_a_fresh_process_imports_no_api_and_no_metadata_machinery(site):
    site.write("moxi_alpha/api.py", "VALUE = 7\n")
    site.module("alpha", API="'moxi_alpha.api'", SEGMENT="'moxi_alpha.segment'")
    code = ("import sys\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from moxi import modules\n"
            "found = modules.announced('alpha')\n"
            "print(found.state, found.segment)\n"
            "print(*sorted(m for m in ('moxi_alpha.api', 'moxi_alpha.segment', "
            "'importlib.metadata', 'json', 'dataclasses') if m in sys.modules))\n")
    out = subprocess.run([sys.executable, "-c", code, str(site.root)], capture_output=True,
                         text=True, check=True)
    assert out.stdout.splitlines() == ["present moxi_alpha.segment", ""]


def test_scrub_claude_keeps_the_users_claude_configuration_and_sign_in():
    env = {"PATH": "/bin", "CLAUDE_CONFIG_DIR": "/home/u/.claude-work",
           "CLAUDE_CODE_OAUTH_TOKEN": "t", "CLAUDE_CODE_USE_BEDROCK": "1",
           # A session's own stamps, a name no list knows yet, and the agent marker go.
           "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "s", "CLAUDE_PID": "4242",
           "CLAUDE_CODE_SOMETHING_NEW": "x", "AI_AGENT": "claude",
           # The modules' own stamps are the caller's to remove.
           "MOXI_COMMS_AGENT": "a"}
    got = modules.scrub_claude(env, is_windows=False)
    assert got == {"PATH": "/bin", "CLAUDE_CONFIG_DIR": "/home/u/.claude-work",
                   "CLAUDE_CODE_OAUTH_TOKEN": "t", "CLAUDE_CODE_USE_BEDROCK": "1",
                   "MOXI_COMMS_AGENT": "a"}
    assert "CLAUDECODE" in env


def test_scrub_claude_compares_names_without_case_on_windows():
    got = modules.scrub_claude({"Claude_X": "1", "ai_agent": "x", "Path": "p",
                                "Claude_Config_Dir": "c"}, is_windows=True)
    assert got == {"Path": "p", "Claude_Config_Dir": "c"}
    # Elsewhere case counts: a lower-case name is no `CLAUDE*` name.
    assert modules.scrub_claude({"claude_x": "1"}, is_windows=False) == {"claude_x": "1"}


def test_the_keep_list_holds_claude_names_no_session_stamps():
    assert all(name.startswith("CLAUDE") for name in modules.CLAUDE_KEEP)
    assert not modules.CLAUDE_KEEP & {"CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT",
                                      "CLAUDE_CODE_SSE_PORT", "CLAUDE_CODE_SESSION_ID",
                                      "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_PID",
                                      "CLAUDE_EFFORT", "CLAUDE_ENV_FILE"}
