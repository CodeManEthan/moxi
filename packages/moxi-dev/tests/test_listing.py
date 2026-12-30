"""The listing finder: which of a package's src and test files list the installed modules."""

from __future__ import annotations

from pathlib import Path

import pytest

from moxi_dev import check, listing
from test_check import REPO

# Each binding form a file can call a module-listing function of `moxi.modules` under.
MODULES_FORMS = {
    "module": "import moxi.modules\n\nmoxi.modules.{call}()\n",
    "from": "from moxi import modules\n\nmodules.{call}()\n",
    "from alias": "from moxi import modules as found\n\nfound.{call}()\n",
    "module alias": "import moxi.modules as found\n\nfound.{call}()\n",
    "name": "from moxi.modules import {call}\n\n{call}()\n",
    "name alias": "from moxi.modules import {call} as found\n\nfound()\n",
    "assigned": "import moxi.modules\n\nfound = moxi.modules.{call}\nfound()\n",
}
# And each one of `importlib.metadata`'s.
METADATA_FORMS = {
    "module": "import importlib.metadata\n\nimportlib.metadata.{call}()\n",
    "from": "from importlib import metadata\n\nmetadata.{call}()\n",
    "from alias": "from importlib import metadata as found\n\nfound.{call}()\n",
    "module alias": "import importlib.metadata as found\n\nfound.{call}()\n",
    "name": "from importlib.metadata import {call}\n\n{call}()\n",
    "name alias": "from importlib.metadata import {call} as found\n\nfound()\n",
    "assigned": "import importlib\n\nfound = importlib.metadata.{call}\nfound()\n",
}
CASES = ([(call, form, text) for call in ("scan", "installed")
          for form, text in MODULES_FORMS.items()]
         + [(call, form, text) for call in ("entry_points", "distributions")
            for form, text in METADATA_FORMS.items()])


@pytest.mark.parametrize(("call", "form", "text"), CASES,
                         ids=[f"{call}-{form}" for call, form, _ in CASES])
def test_each_listing_call_is_found_under_every_binding(call, form, text):
    assert listing.lists_in(text.format(call=call))


@pytest.mark.parametrize("form", list(MODULES_FORMS))
def test_reading_one_plugin_group_is_not_listing(form):
    text = MODULES_FORMS[form].format(call="extensions").replace("()", '("moxi.x")')
    assert not listing.lists_in(text)


@pytest.mark.parametrize("text", [
    "thing.scan()\nthing.entry_points()\n",
    "def scan():\n    pass\n\nscan()\n",
    "from other import entry_points\n\nentry_points()\n",
    "from moxi import names\n\nnames.scan()\n",
    "from importlib import metadata\n\nmetadata.distribution('x').entry_points\n",
    "import moxi.modules\n\nfound = moxi.modules.load\nfound()\n",
])
def test_a_call_of_the_same_name_on_anything_else_is_not(text):
    assert not listing.lists_in(text)


def test_a_relative_import_inside_the_core_binds_the_module():
    assert listing.lists_in("from . import modules\n\nmodules.scan()\n", ("moxi",))
    assert listing.lists_in("from .modules import installed\n\ninstalled()\n", ("moxi",))
    assert listing.lists_in("from .. import modules\n\nmodules.scan()\n", ("moxi", "cli"))
    assert not listing.lists_in("from . import modules\n\nmodules.scan()\n", ("other",))


def write(root: Path, files: dict[str, str]) -> Path:
    package = root / "packages" / "p"
    for rel, text in files.items():
        path = package / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return package


LISTS = "from moxi import modules\n\nmodules.scan()\n"


def test_a_src_call_makes_the_package_list_in_src(tmp_path):
    package = write(tmp_path, {"src/p/__init__.py": "", "src/p/deep/one.py": LISTS,
                               "tests/test_a.py": "def test_a():\n    pass\n"})
    assert listing.read(package) == listing.Listing(src=True, files=())
    package = write(tmp_path / "x", {"src/p/one.py": "x = 1\n",
                                     "tests/test_a.py": LISTS})
    assert listing.read(package) == listing.Listing(src=False, files=("tests/test_a.py",))


def test_a_test_file_lists_by_its_conftests_and_by_the_test_modules_it_imports(tmp_path):
    package = write(tmp_path, {
        "src/p/__init__.py": "",
        # A conftest in a folder lists for every test file in it and below.
        "tests/deep/conftest.py": LISTS,
        "tests/deep/test_under.py": "",
        "tests/deep/deeper/test_lower.py": "",
        # A test module that lists, imported directly or through another.
        "tests/kit_lists.py": LISTS,
        "tests/kit_through.py": "import kit_lists\n",
        "tests/test_direct.py": "from kit_lists import thing\n",
        "tests/test_through.py": "import kit_through\n",
        "tests/test_package_form.py": "from tests.kit_lists import thing\n",
        "tests/other/test_relative.py": "from .. import kit_lists\n",
        # Only a sibling lists: this one doesn't.
        "tests/test_sibling.py": LISTS,
        "tests/test_beside.py": "def test_it():\n    pass\n",
    })
    assert listing.read(package).files == (
        "tests/deep/deeper/test_lower.py", "tests/deep/test_under.py",
        "tests/other/test_relative.py", "tests/test_direct.py",
        "tests/test_package_form.py", "tests/test_sibling.py", "tests/test_through.py")


def test_a_conftest_lists_through_its_imports_and_its_pytest_plugins(tmp_path):
    package = write(tmp_path, {
        "tests/a/conftest.py": "import kit_lists\n",
        "tests/a/test_a.py": "",
        "tests/b/conftest.py": 'pytest_plugins = ["plugin_lists"]\n',
        "tests/b/test_b.py": "",
        "tests/c/conftest.py": 'pytest_plugins = ("plugin_quiet",)\n',
        "tests/c/test_c.py": "",
        "tests/kit_lists.py": LISTS,
        "tests/plugin_lists.py": LISTS,
        "tests/plugin_quiet.py": "x = 1\n",
    })
    assert listing.read(package).files == ("tests/a/test_a.py", "tests/b/test_b.py")


def test_a_conftest_outside_the_package_does_not_count(tmp_path):
    (tmp_path / "packages").mkdir()
    (tmp_path / "packages" / "conftest.py").write_text(LISTS)
    package = write(tmp_path, {"tests/test_a.py": ""})
    assert listing.read(package).files == ()


def test_an_unparsable_file_lists_nothing(tmp_path):
    package = write(tmp_path, {"src/p/bad.py": "def (:\n", "tests/test_bad.py": "def (:\n"})
    assert listing.read(package) == listing.Listing(src=False, files=())


def test_the_workspace_src_listers_and_listing_files():
    found = {package.dir: listing.read(package.path)
             for package in check.load_workspace(REPO)}
    # cache once read its timer group with entry_points() and now reads it through
    # moxi.modules.extensions, so it no longer lists. cloud's setup names the installed
    # modules in its summary line. memory's snapshot seat names every installed module's
    # live folders. turns' doctor reads when the newest package was installed.
    assert {name for name, one in found.items() if one.src} == {
        "cloud", "comms", "fleet", "launcher", "loadout", "memory", "moxi", "moxi-dev",
        "services", "statusline", "turns"}
    # repo's conftest lists, so every one of its test files does.
    repo_tests = sorted(path.relative_to(REPO / "packages" / "repo").as_posix()
                        for path in (REPO / "packages" / "repo" / "tests").rglob("test_*.py"))
    assert list(found["repo"].files) == repo_tests
    assert "tests/test_gateway_cli.py" in found["ui"].files
    assert "tests/test_listener.py" in found["rounds"].files
