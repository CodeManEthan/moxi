"""The module contract check over this package: imports, dependencies, extras, names."""

from pathlib import Path

from moxi_dev.contract import check

ROOT = Path(__file__).resolve().parents[1]


def test_the_package_keeps_the_module_contract():
    assert [str(finding) for finding in check(ROOT)] == []


def test_the_write_site_inventory_is_kept():
    # check 8 above holds src/ to this list; here, the list is there and each line names
    # a file of the package.
    listed = (ROOT / "tests" / "write-sites.txt").read_text(encoding="utf-8")
    for line in listed.splitlines():
        if line.strip() and not line.startswith("#"):
            assert (ROOT / line.split()[0]).is_file(), line


def test_the_announcement_names_the_schema_and_its_check():
    from moxi_browsers import module, settings

    assert module.SETTINGS == "settings.toml"
    assert module.CONFIG_CHECK == "moxi_browsers.settings:check_text"
    assert set(module.OPTIONAL) == {"comms", "launcher", "turns"}
    assert settings.schema() is settings.schema()
