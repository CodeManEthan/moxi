"""The catalogue: the shipped list, its checks, the refreshed copy, and the install gate."""

from __future__ import annotations

import json
import re
import socket
from pathlib import Path

import pytest

import moxi.catalogue as catalogue
import moxi.cli as cli
from moxi.catalogue import CatalogueError

GOOD = """\
version = {version}

[[module]]
name = "comms"
distribution = "moxi-comms"
summary = "Messages"
{extra}"""


def text(version=2, extra=""):
    return GOOD.format(version=version, extra=extra)


# -- the shipped copy ----------------------------------------------------------------

def test_the_shipped_catalogue_lists_every_first_party_module():
    shipped = catalogue.shipped()
    assert shipped.version == 18 and shipped.source == "shipped"
    assert shipped.names() == ["browsers", "cache", "cloud", "comms", "connector",
                               "directories", "fleet", "launcher", "loadout", "machines",
                               "memory", "notes", "projects", "publishing", "remote", "repo",
                               "rounds", "secrets", "services", "sessions", "slots",
                               "statusline", "tracker", "tunnel", "turns", "ui", "usage",
                               "voice"]
    for entry in shipped.entries:
        assert entry.distribution == f"moxi-{entry.name}"
        assert entry.summary and "\n" not in entry.summary


def test_each_shipped_row_says_what_it_requires_sorted_and_listed():
    shipped = catalogue.shipped()
    listed = set(shipped.names())
    for entry in shipped.entries:
        assert entry.requires is not None, entry.name
        assert list(entry.requires) == sorted(entry.requires), entry.name
        assert set(entry.requires) <= listed - {entry.name}, entry.name
    assert shipped.get("notes").requires == ("repo", "secrets", "turns")
    assert shipped.get("turns").requires == ()


def test_a_module_on_the_not_ready_list_is_marked_unreleased():
    # A member on the workspace's not-ready list has never passed the release gate, so it
    # has no released version and `moxi install` must not send a user to the index for it.
    import tomllib
    from pathlib import Path

    root = Path(__file__).resolve().parents[3] / "pyproject.toml"
    if not root.is_file():
        pytest.skip("the workspace root isn't here (an installed copy is being tested)")
    table = tomllib.loads(root.read_text(encoding="utf-8")).get("tool", {}).get(
        "moxi-publishing", {})
    not_ready = set(table.get("not-ready", []))
    unmarked = [entry.distribution for entry in catalogue.shipped().entries
                if entry.distribution in not_ready and not entry.unreleased]
    assert unmarked == []


# The READMEs a new user installs from. A module's own README may show `moxi install` of
# itself before its release only beside the `--from` line that works until then.
INSTALL_READMES = ("README.md", "packages/comms/README.md", "packages/moxi/README.md")


def test_each_readme_install_example_names_a_module_moxi_install_takes():
    root = Path(__file__).resolve().parents[3]
    if not (root / "pyproject.toml").is_file():
        pytest.skip("the workspace root isn't here (an installed copy is being tested)")
    listed = {entry.name: entry for entry in catalogue.shipped().entries}
    wrong = []
    for readme in INSTALL_READMES:
        text = (root / readme).read_text(encoding="utf-8")
        parts = Path(readme).parts
        own = parts[1] if parts[0] == "packages" else None
        for name in sorted(set(re.findall(r"moxi install ([a-z][a-z0-9-]*)", text))):
            entry = listed.get(name)
            if entry is None:
                wrong.append(f"{readme}: {name} is not in the catalogue")
            elif entry.unreleased and not (
                    name == own and re.search(rf"^moxi install {name} .*--from ", text,
                                              re.MULTILINE)):
                wrong.append(f"{readme}: {name} is unreleased, and no --from line shows "
                             f"how to install it today")
    assert wrong == []


def test_the_refresh_reads_the_core_release_tags_the_index_and_the_tagged_file():
    assert catalogue.TAG_PREFIX == "moxi-v"
    assert catalogue.TAGS_URL == ("https://api.github.com/repos/CodeManEthan/moxi/git/"
                                  "matching-refs/tags/moxi-v")
    assert catalogue.INDEX_URL.format(version="0.1.8") == (
        "https://pypi.org/pypi/moxi/0.1.8/json")
    assert catalogue.FILE_URL.format(tag="moxi-v0.1.8") == (
        "https://raw.githubusercontent.com/CodeManEthan/moxi/moxi-v0.1.8/"
        "packages/moxi/src/moxi/catalogue.toml")


def test_an_entry_may_be_unreleased():
    listed = catalogue.parse(text(extra="unreleased = true\n"))
    assert listed.get("comms").unreleased is True
    assert catalogue.parse(text()).get("comms").unreleased is False
    with pytest.raises(CatalogueError, match="unreleased must be true or false"):
        catalogue.parse(text(extra='unreleased = "yes"\n'))


def test_an_entry_is_frozen():
    entry = catalogue.shipped().get("comms")
    with pytest.raises(AttributeError):
        entry.name = "other"
    with pytest.raises(AttributeError):
        entry.requires = ()
    assert entry == catalogue.Entry("comms", "moxi-comms", entry.summary,
                                    unreleased=entry.unreleased, requires=entry.requires)


def test_requires_is_read_and_missing_differs_from_empty():
    assert catalogue.parse(text(extra='requires = ["turns", "cache"]\n')).get(
        "comms").requires == ("turns", "cache")
    assert catalogue.parse(text(extra="requires = []\n")).get("comms").requires == ()
    assert catalogue.parse(text()).get("comms").requires is None
    assert catalogue.Entry("comms", "moxi-comms", "Messages").requires is None


def test_requires_may_name_a_module_the_catalogue_does_not_list():
    assert catalogue.parse(text(extra='requires = ["elsewhere"]\n')).get(
        "comms").requires == ("elsewhere",)


def test_an_entry_s_equality_hash_and_repr_carry_requires():
    none = catalogue.Entry("comms", "moxi-comms", "Messages")
    empty = catalogue.Entry("comms", "moxi-comms", "Messages", requires=())
    turns = catalogue.Entry("comms", "moxi-comms", "Messages", requires=("turns",))
    assert none != empty and empty != turns and none != turns
    assert turns == catalogue.Entry("comms", "moxi-comms", "Messages", requires=["turns"])
    assert len({none, empty, turns,
                catalogue.Entry("comms", "moxi-comms", "Messages", requires=("turns",))}) == 3
    assert repr(none) == ("Entry(name='comms', distribution='moxi-comms', "
                          "summary='Messages')")
    assert repr(empty) == ("Entry(name='comms', distribution='moxi-comms', "
                           "summary='Messages', requires=())")
    assert repr(catalogue.Entry("comms", "moxi-comms", "Messages", unreleased=True,
                                requires=("turns",))) == (
        "Entry(name='comms', distribution='moxi-comms', summary='Messages', "
        "unreleased=True, requires=('turns',))")


# -- the checks ----------------------------------------------------------------------

@pytest.mark.parametrize("body, why", [
    ("version = true\n", "integer version"),
    ("version = 0\n", "integer version"),
    ('version = "2"\n', "integer version"),
    ("[[module", "not TOML"),
    (text(extra='\n[[module]]\nname = "comms"\ndistribution = "moxi-comms"\n'
               'summary = "again"\n'), "twice"),
    (text().replace('"comms"', '"Comms"'), "no module name"),
    (text().replace('name = "comms"', 'name = "install"'), "no module name"),
    (text().replace("moxi-comms", "comms-moxi"), "must be moxi-comms"),
    (text().replace('"Messages"', '""'), "one non-empty line"),
    (text().replace('"Messages"', '"two\\nlines"'), "one non-empty line"),
    ("version = 2\nmodule = 3\n", "not a list"),
    (text(extra='requires = "turns"\n'), "comms's requires must be a list of module names"),
    (text(extra='requires = ["Turns"]\n'), "comms's requires must be a list of module names"),
    (text(extra="requires = [3]\n"), "comms's requires must be a list of module names"),
    (text(extra='requires = ["install"]\n'),
     "comms's requires must be a list of module names"),
    (text(extra='requires = ["turns", "turns"]\n'), "comms's requires names a module twice"),
    (text(extra='requires = ["comms"]\n'), "comms's requires names comms itself"),
])
def test_a_catalogue_that_does_not_check_is_refused(body, why):
    with pytest.raises(CatalogueError, match=why):
        catalogue.parse(body, "here")


def test_bytes_that_are_not_utf8_are_refused():
    with pytest.raises(CatalogueError, match="not UTF-8"):
        catalogue.parse(b"\xff\xfe", "here")


def test_suggestions_are_the_nearest_names():
    assert catalogue.shipped().suggest("comm") == ["comms"]
    assert catalogue.shipped().suggest("sesions") == ["sessions"]
    assert catalogue.shipped().suggest("zzzz") == []


# -- the refreshed copy ---------------------------------------------------------------

def test_readers_take_the_higher_version(tmp_path):
    env = {"MOXI_HOME": str(tmp_path)}
    assert catalogue.load(env).source == "shipped"
    path = catalogue.cached_path(env)
    assert path == tmp_path / "cache" / "moxi" / "catalogue.toml"
    path.parent.mkdir(parents=True)
    path.write_text(text(version=catalogue.shipped().version))
    assert catalogue.load(env).source == "shipped"  # a tie keeps the shipped copy
    path.write_text(text(version=catalogue.shipped().version + 1))
    assert catalogue.load(env).names() == ["comms"]
    path.write_text("version = 12\n[[module]]\nname = 3\n")
    assert catalogue.load(env).source == "shipped"  # one that doesn't check is ignored


def newer() -> int:
    """A catalogue version a refresh keeps: one above the shipped copy's."""
    return catalogue.shipped().version + 1


def released(tags=("0.1.7", "0.1.8", "0.1.10"), published=("0.1.7", "0.1.8"),
             body=None, broken=None, files=None):
    """A fetch answering as GitHub and the index would: the core's release `tags`, the
    `published` versions, and the catalogue at each tag; `broken` URLs fail to read.
    `files` gives a version's page another list of files than one unyanked file."""
    asked = []

    def fetch(url):
        asked.append(url)
        if url == broken:
            raise CatalogueError(f"{url} answered HTTP 500")
        if url == catalogue.TAGS_URL:
            return json.dumps([{"ref": f"refs/tags/moxi-v{t}"} for t in tags]
                              + [{"ref": "refs/tags/moxi-v0.2.0rc1"}]).encode()
        for version in published:
            if url == catalogue.INDEX_URL.format(version=version):
                found = (files or {}).get(version, [{"filename": "f", "yanked": False}])
                return json.dumps({"urls": found}).encode()
        if url.startswith("https://pypi.org/"):
            raise catalogue.NotFound(f"{url} is not published yet (404)")
        if body is not None:
            return body
        return text(version=newer()).encode()

    fetch.asked = asked
    return fetch


def test_refresh_keeps_the_catalogue_of_the_highest_released_core(tmp_path):
    env = {"MOXI_HOME": str(tmp_path)}
    fetch = released()
    kept, said = catalogue.refresh(env, fetch=fetch)
    assert fetch.asked == [catalogue.TAGS_URL,
                           catalogue.INDEX_URL.format(version="0.1.10"),
                           catalogue.INDEX_URL.format(version="0.1.8"),
                           catalogue.FILE_URL.format(tag="moxi-v0.1.8")]
    assert kept.version == newer() and kept.names() == ["comms"]
    assert said.startswith(f"catalogue version {newer()} kept in ")
    assert catalogue.cached_path(env).read_text() == text(version=newer())
    assert catalogue.load(env).version == newer()


def test_a_version_whose_files_are_all_yanked_or_none_is_not_released(tmp_path):
    env = {"MOXI_HOME": str(tmp_path)}
    yanked = [{"filename": "a", "yanked": True}, {"filename": "b", "yanked": True}]
    fetch = released(published=("0.1.7", "0.1.8", "0.1.10"),
                     files={"0.1.10": yanked, "0.1.8": []})
    kept, _ = catalogue.refresh(env, fetch=fetch)
    assert fetch.asked[-1] == catalogue.FILE_URL.format(tag="moxi-v0.1.7")
    assert kept.version == newer()


def test_refresh_asks_about_three_tags_at_most(tmp_path):
    fetch = released(tags=("0.1.1", "0.1.2", "0.1.3", "0.1.4"), published=("0.1.1",))
    with pytest.raises(catalogue.NotFound, match="no released version"):
        catalogue.refresh({"MOXI_HOME": str(tmp_path)}, fetch=fetch)
    assert len(fetch.asked) == 4 and not catalogue.cached_path(
        {"MOXI_HOME": str(tmp_path)}).exists()


def test_refresh_with_no_release_tag_keeps_the_shipped_copy(tmp_path):
    env = {"MOXI_HOME": str(tmp_path)}
    with pytest.raises(catalogue.NotFound, match="no released version"):
        catalogue.refresh(env, fetch=released(tags=()))
    assert not catalogue.cached_path(env).exists()


def test_a_read_error_fails_the_refresh(tmp_path):
    env = {"MOXI_HOME": str(tmp_path)}
    broken = catalogue.INDEX_URL.format(version="0.1.10")
    with pytest.raises(CatalogueError, match="HTTP 500"):
        catalogue.refresh(env, fetch=released(broken=broken))
    assert not catalogue.cached_path(env).exists()


def test_refresh_leaves_the_shipped_copy_when_the_released_one_is_not_newer(tmp_path):
    env = {"MOXI_HOME": str(tmp_path)}
    have = catalogue.shipped().version
    kept, said = catalogue.refresh(env, fetch=released(body=text(version=have).encode()))
    assert kept.source == "shipped" and f"the shipped one (version {have}) stays" in said
    assert not catalogue.cached_path(env).exists()


def test_refresh_writes_nothing_when_the_fetched_copy_does_not_check(tmp_path):
    env = {"MOXI_HOME": str(tmp_path)}
    with pytest.raises(CatalogueError):
        catalogue.refresh(env, fetch=released(body=b"version = 7\n[[module]]\nname = 1\n"))
    assert not catalogue.cached_path(env).exists()


class _Response:
    def __init__(self, body):
        self.body = body

    def read(self, n):
        return self.body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_the_fetch_has_a_timeout_and_a_cap(monkeypatch):
    import urllib.error
    import urllib.request

    seen = {}

    def urlopen(request, timeout):
        seen["timeout"] = timeout
        seen["url"] = request.full_url
        return _Response(b"x" * (catalogue.CAP + 1))

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(CatalogueError, match="larger than 256 KiB"):
        catalogue._fetch(catalogue.TAGS_URL)
    assert seen == {"timeout": 10.0, "url": catalogue.TAGS_URL}

    def not_found(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", not_found)
    with pytest.raises(catalogue.NotFound, match=r"not published yet \(404\)"):
        catalogue._fetch(catalogue.TAGS_URL)


def test_no_other_command_uses_the_network(monkeypatch, capsys, site):
    """`moxi modules`, `--available` and the install gate read the copies on disk."""
    def refuse(*args, **kwargs):
        raise AssertionError("a network connection")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    assert cli.main(["modules"]) == 0
    assert cli.main(["modules", "--available"]) == 0
    assert cli.main(["install", "comm"]) == 3


# -- moxi modules --available -----------------------------------------------------------

def test_available_lists_each_module_installed_or_not(site, capsys):
    site.module("comms")
    assert cli.main(["modules", "--available"]) == 0
    out = capsys.readouterr().out
    assert "comms  moxi-comms  installed 0.1.0\n" in out
    assert "cache  moxi-cache  not installed  (moxi install cache)\n" in out
    assert "    Messages between coding-agent sessions, delivered into their turns\n" in out


def test_available_as_json(site, capsys):
    site.module("comms")
    assert cli.main(["modules", "--available", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["version"] == catalogue.shipped().version and data["source"] == "shipped"
    rows = {row["name"]: row for row in data["modules"]}
    assert rows["comms"]["state"] == "present" and rows["comms"]["version"] == "0.1.0"
    assert rows["turns"] == {"name": "turns", "distribution": "moxi-turns",
                             "summary": rows["turns"]["summary"], "state": "absent",
                             "version": "", "install": "moxi install turns",
                             "brings": []}


# -- what an install would bring --------------------------------------------------------

def listing(**rows) -> catalogue.Catalogue:
    """A catalogue of `rows`: each a module's name and its `requires` (None leaves it
    unknown)."""
    return catalogue.Catalogue(1, tuple(
        catalogue.Entry(name, f"moxi-{name}", f"{name} line", requires=requires)
        for name, requires in rows.items()), "here")


CHAIN = {"alpha": ("beta",), "beta": ("gamma",), "gamma": ()}


def test_brings_follows_a_chain_of_three():
    listed = listing(**CHAIN)
    assert listed.brings("alpha", set()) == ["beta", "gamma"]
    assert listed.brings("beta", set()) == ["gamma"]
    assert listed.brings("gamma", set()) == []


def test_brings_leaves_out_what_is_installed():
    listed = listing(**CHAIN)
    assert listed.brings("alpha", {"gamma"}) == ["beta"]
    assert listed.brings("alpha", {"beta"}) == []


def test_brings_is_sorted_and_counts_each_module_once():
    listed = listing(top=("zeta", "beta"), zeta=("beta",), beta=())
    assert listed.brings("top", set()) == ["beta", "zeta"]


def test_an_installed_module_brings_nothing():
    listed = listing(alpha=None, beta=("gamma",))
    assert listed.brings("alpha", {"alpha"}) == []
    assert listed.brings("beta", {"beta"}) == []


def test_brings_is_unknown_at_the_first_step_and_further_along():
    assert listing(alpha=None).brings("alpha", set()) is None
    assert listing(alpha=("beta",), beta=None).brings("alpha", set()) is None
    assert listing(alpha=("beta",), beta=("gamma",), gamma=None).brings(
        "alpha", set()) is None


def test_an_unknown_behind_an_installed_module_does_not_matter():
    listed = listing(alpha=("beta",), beta=("gamma",), gamma=None)
    assert listed.brings("alpha", {"beta"}) == []
    assert listed.brings("alpha", {"gamma"}) == ["beta"]


def test_brings_is_unknown_when_the_way_reaches_a_name_not_listed():
    assert listing(alpha=("beta",), beta=("elsewhere",)).brings("alpha", set()) is None
    assert listing(alpha=("beta",), beta=("elsewhere",)).brings(
        "alpha", {"elsewhere"}) == ["beta"]
    assert listing(alpha=()).brings("elsewhere", set()) is None


def test_a_loop_in_the_rows_ends_the_walk():
    listed = listing(alpha=("beta",), beta=("gamma",), gamma=("alpha",))
    assert listed.brings("alpha", set()) == ["beta", "gamma"]
    assert listed.brings("beta", set()) == ["alpha", "gamma"]


def available_rows(capsys) -> dict:
    assert cli.main(["modules", "--available", "--json"]) == 0
    return {row["name"]: row for row in json.loads(capsys.readouterr().out)["modules"]}


def test_available_says_what_each_install_would_bring(site, capsys):
    rows = available_rows(capsys)
    assert rows["notes"]["brings"] == ["repo", "secrets", "turns"]
    assert rows["comms"]["brings"] == ["turns"]
    assert rows["turns"]["brings"] == []
    site.module("turns")
    rows = available_rows(capsys)
    assert rows["notes"]["brings"] == ["repo", "secrets"]
    assert rows["comms"]["brings"] == [] and rows["turns"]["brings"] == []


def test_a_broken_module_counts_as_installed(site, capsys):
    site.module("turns", PAGE="'not a target'")
    rows = available_rows(capsys)
    assert rows["turns"]["state"] == "broken"
    assert rows["turns"]["brings"] == []
    assert rows["notes"]["brings"] == ["repo", "secrets"]


def test_available_brings_null_where_a_row_is_unknown(site, capsys, monkeypatch):
    monkeypatch.setattr(catalogue, "load", lambda env=None: listing(
        alpha=("beta",), beta=None, gamma=("beta",)))
    site.module("gamma")
    rows = available_rows(capsys)
    assert rows["alpha"]["brings"] is None and rows["beta"]["brings"] is None
    assert rows["gamma"]["brings"] == []


def test_refresh_goes_with_available(capsys):
    assert cli.main(["modules", "--refresh"]) == 2
    assert "--refresh goes with --available" in capsys.readouterr().err


def test_a_failed_refresh_says_so_and_lists_the_catalogue_in_effect(monkeypatch, capsys):
    def fail(url):
        raise CatalogueError(f"{url} is not published yet (404)")

    monkeypatch.setattr(catalogue, "_fetch", fail)
    assert cli.main(["modules", "--available", "--refresh"]) == 0
    out, err = capsys.readouterr()
    assert "refresh failed:" in err and "(404)" in err
    assert "comms  moxi-comms" in out


def test_a_refresh_that_fetches_a_newer_copy_lists_it(monkeypatch, capsys):
    newer = catalogue.shipped().version + 1
    monkeypatch.setattr(catalogue, "_fetch", released(body=text(version=newer).encode()))
    assert cli.main(["modules", "--available", "--refresh"]) == 0
    out, err = capsys.readouterr()
    assert f"catalogue version {newer} kept in" in err
    assert out.startswith("comms  moxi-comms")
    assert "cache" not in out


@pytest.mark.parametrize("junk", ["status", "body"])
def test_an_answer_that_is_not_http_fails_the_fetch(monkeypatch, junk):
    """A broken proxy's answer is a failed refresh, not a traceback."""
    import http.client
    import urllib.request

    class Torn(_Response):
        def read(self, amount=None):
            raise http.client.IncompleteRead(b"part", 10)

    def urlopen(request, timeout):
        if junk == "status":
            raise http.client.BadStatusLine("NOT-HTTP garbage")
        return Torn(b"")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(CatalogueError, match="cannot fetch"):
        catalogue._fetch(catalogue.TAGS_URL)
