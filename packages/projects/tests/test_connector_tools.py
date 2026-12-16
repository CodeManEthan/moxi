"""projects' three file tools as a chat calls them: list_files' top level and folders,
read_file's redact-whole-then-cut pages, search_files' words, ranking and confirming,
every answer through the host's value check, failing closed, the call log's fields, the
config read at each call, the status rows and the seam with the host."""

from __future__ import annotations

import ast
import asyncio
import os
import tomllib
from pathlib import Path

import pytest
from files_kit import (API, call, chat, project, refusal, skip_without_host, token, tools,
                       write)

skip_without_host()

from moxi_projects.connector import (PROVIDER, RENDERS, build,  # noqa: E402 - after the skip
                                     secrets_api)

PACKAGE = Path(__file__).resolve().parents[1]
SRC = PACKAGE / "src" / "moxi_projects"


@pytest.fixture
def root(tmp_path):
    return project(tmp_path)


@pytest.fixture
def tool():
    return tools()


# -- list_files ----------------------------------------------------------------------------

def test_the_top_level_lists_served_keys_in_order_and_nothing_else(tmp_path, tool):
    project(tmp_path, "beta", served=False)
    project(tmp_path, "alpha", served=False)
    chat(read=["Beta", "alpha", "BETA"])
    result, logged = call(tool["list_files"], {})
    value = result.structured
    assert [(e["name"], e["kind"], e["size_bytes"], e["modified"]) for e in
            value["entries"]] == [("beta", "project", None, None),
                                  ("alpha", "project", None, None)]
    assert value["project"] is None and str(tmp_path) not in result.text
    assert "project" not in logged
    assert refusal(tool["list_files"], {"path": "src"}) == "bad-path"


def test_with_nothing_open_the_list_says_how_to_open_one(tool):
    result, _ = call(tool["list_files"], {})
    assert result.structured["entries"] == []
    assert "moxi config set projects chat.read --add KEY" in result.text


def test_a_dir_lists_dirs_then_files_newest_first_and_counts_hidden(root, tool):
    write(root, "b/x.md", "x\n")
    write(root, "a/x.md", "x\n")
    os.utime(write(root, "old.md", "x\n"), (100, 100))
    os.utime(write(root, "new.md", "x\n"), (200, 200))
    write(root, ".env", "X=1\n")
    write(root, "node_modules/x.js", "x\n")
    write(root, f"n-{token()}.md", "x\n")
    result, logged = call(tool["list_files"], {"project": "ALPHA"})
    value = result.structured
    assert [e["name"] for e in value["entries"]] == ["a", "b", "new.md", "old.md"]
    assert value["hidden"] == 3 and value["project"] == "alpha"
    assert logged == {"project": "alpha", "entries": 4, "hidden": 3, "unscanned": 0,
                      "refusal": None}


def test_a_dir_pages_and_one_over_the_cap_is_too_many(root, tool, monkeypatch):
    for i in range(5):
        write(root, f"f{i}.md", "x\n")
    from moxi_projects.connector import tools as tools_mod

    monkeypatch.setattr(tools_mod, "LIST_PAGE", 2)
    first, _ = call(tool["list_files"], {"project": "alpha"})
    assert (first.structured["next_skip"], first.structured["more"]) == (2, 3)
    last, _ = call(tool["list_files"], {"project": "alpha", "skip": 4})
    assert last.structured["next_skip"] is None
    monkeypatch.setattr(tools_mod, "LIST_CAP", 4)
    assert refusal(tool["list_files"], {"project": "alpha"}) == "too-many"


def test_a_dir_of_10001_entries_is_too_many(root, tool):
    many = root / "many"
    many.mkdir()
    for i in range(10_001):
        (many / f"f{i}").touch()
    result, _ = call(tool["list_files"], {"project": "alpha", "path": "many"})
    assert result.refusal == "too-many" and "10,000" in result.text


def test_unknown_projects_are_refused_without_repeating_the_ask(tmp_path, tool):
    project(tmp_path, "alpha")
    project(tmp_path, "beta", served=False)
    chat(read=["alpha", "ghost"])
    for key in ("ghost", "beta", "nope"):
        result, logged = call(tool["list_files"], {"project": key})
        assert result.refusal == "unknown-project" and key not in result.text
        assert "project" not in logged


# -- read_file -----------------------------------------------------------------------------

def test_a_secret_straddling_a_page_cut_never_shows_in_part(root, tool):
    secret = token()
    write(root, "a.md", "\n".join(["line"] * 400 + [f"key {secret}", "after"]) + "\n")
    first, logged = call(tool["read_file"], {"project": "alpha", "path": "a.md"})
    second, _ = call(tool["read_file"], {"project": "alpha", "path": "a.md",
                                         "from_line": 401})
    for result in (first, second):
        assert secret[:8] not in result.text and secret[-8:] not in result.text
    assert first.structured["next_line"] == 401
    assert second.structured["text"].startswith("key [REDACTED:")
    assert logged["file"] == "a.md" and logged["redactions"] == 1


def test_crlf_reads_as_lf_and_line_numbers_count_the_redacted_text(root, tool):
    secret = token()
    kind = " ".join(("PRIVATE", "KEY"))      # built at run time, never a key in the tree
    write(root, "a.md", f"one\r\n-----BEGIN {kind}-----\r\n{secret}\r\n"
                        f"-----END {kind}-----\r\nlast\r\n")
    result, _ = call(tool["read_file"], {"project": "alpha", "path": "a.md"})
    lines = result.structured["text"].split("\n")
    assert "\r" not in result.structured["text"]
    assert lines[0] == "one" and lines[-1] == "last"
    assert result.structured["lines_total"] == len(lines)


def test_a_long_line_is_cut_and_past_the_end_is_refused(root, tool):
    write(root, "a.md", "x" * 5000 + "\n")
    result, _ = call(tool["read_file"], {"project": "alpha", "path": "a.md"})
    assert "[line cut here: 1,000 more characters]" in result.structured["text"]
    assert refusal(tool["read_file"], {"project": "alpha", "path": "a.md",
                                       "from_line": 3}) == "past-end"


def test_an_unscanned_file_is_refused(root, tool, monkeypatch):
    secrets = secrets_api()
    write(root, "a.md", "alpha\nbeta\n")
    real = secrets.chat_redact
    monkeypatch.setattr(secrets, "chat_redact",
                        lambda t: "[REDACTED:unscanned]" if "\n" in t else real(t))
    assert refusal(tool["read_file"], {"project": "alpha", "path": "a.md"}) == "unscanned"


# -- search_files --------------------------------------------------------------------------

def hits(tool, words, **kw):
    result, _ = call(tool["search_files"], {"words": words, **kw})
    return [(h["project"], h["path"]) for h in result.structured["hits"]]


def test_every_word_is_needed_and_folded_as_search_notes_folds(root, tool):
    write(root, "a.md", "Café Deploy plan\n")
    write(root, "b.md", "deploy only\n")
    assert hits(tool, "cafe deploy") == [("alpha", "a.md")]
    assert hits(tool, "deploy plan") == [("alpha", "a.md")]
    assert hits(tool, "plans") == []


def test_path_hits_first_then_newest(root, tool):
    os.utime(write(root, "a.md", "kiwi\n"), (100, 100))
    os.utime(write(root, "b.md", "kiwi\n"), (200, 200))
    os.utime(write(root, "kiwi.md", "x\n"), (50, 50))
    assert hits(tool, "kiwi") == [("alpha", "kiwi.md"), ("alpha", "b.md"),
                                  ("alpha", "a.md")]


def test_a_word_only_inside_a_redacted_secret_answers_as_no_file_holds_it(root, tool):
    secret = token()
    write(root, "a.md", f"the key {secret} lives here\n")
    got, logged = call(tool["search_files"], {"words": secret[4:]})
    none, _ = call(tool["search_files"], {"words": "nowhereword"})
    assert got.structured == none.structured and got.text == none.text
    assert logged["confirmed"] == 1


def test_a_path_the_redaction_would_change_is_no_hit_though_the_walk_read_it(root, tool):
    write(root, f"n-{token()}.md", "kiwi\n")
    write(root, "ok.md", "kiwi\n")
    result, _ = call(tool["search_files"], {"words": "kiwi"})
    assert [h["path"] for h in result.structured["hits"]] == ["ok.md"]
    assert result.structured["files_read"] == 2


def test_the_walk_skips_blocked_names_links_and_secret_files(root, tool, tmp_path):
    for rel in ("a.md", ".git/x", "node_modules/x.js", "dist/x.js", "k.pem", "id_rsa",
                "x.tfvars"):
        write(root, rel, "kiwi\n")
    os.symlink(root / "a.md", root / "via-link.md")
    os.symlink(root, root / "loop")
    result, _ = call(tool["search_files"], {"words": "kiwi"})
    assert [h["path"] for h in result.structured["hits"]] == ["a.md"]
    assert result.structured["files_read"] == 1


def test_two_projects_are_searched_in_order_and_one_alone(tmp_path, tool):
    alpha = project(tmp_path, "alpha", served=False)
    beta = project(tmp_path, "beta", served=False)
    os.utime(write(alpha, "a.md", "kiwi\n"), (100, 100))
    os.utime(write(beta, "b.md", "kiwi\n"), (100, 100))
    chat(read=["beta", "alpha"])
    assert hits(tool, "kiwi") == [("beta", "b.md"), ("alpha", "a.md")]
    assert hits(tool, "kiwi", project="ALPHA") == [("alpha", "a.md")]
    _, logged = call(tool["search_files"], {"words": "kiwi"})
    assert logged["projects"] == 2


def test_bad_words_are_refused(root, tool):
    assert refusal(tool["search_files"], {"words": "!!"}) == "bad-words"
    assert refusal(tool["search_files"], {"words": "a b c d e f g h i"}) == "bad-words"


# -- values, fail closed, the call log -----------------------------------------------------

def test_renders_cover_the_three_tools():
    assert set(RENDERS) == {"list_files", "read_file", "search_files"}


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_shown_times_follow_the_time_settings(root, tool, clock):
    from moxi import times as moxi_times
    from moxi_dev.testing import time_settings

    time_settings("Asia/Kolkata", clock)
    os.utime(write(root, "a.md", "kiwi\n"), (1_700_000_000, 1_700_000_000))
    for name, args in (("list_files", {"project": "alpha"}),
                       ("search_files", {"words": "kiwi"})):
        result, _ = call(tool[name], args)
        (item,) = result.structured["entries" if name == "list_files" else "hits"]
        assert item["modified"].endswith("+05:30")
        assert item["modified_shown"] == moxi_times.moment(1_700_000_000)


@pytest.fixture
def broken_secrets(monkeypatch):
    def broken(text):
        raise RuntimeError("no engine")

    monkeypatch.setattr(secrets_api(), "chat_redact", broken)


def test_every_tool_refuses_when_a_chat_set_cant_run(root, tool, broken_secrets):
    write(root, "a.md", "kiwi\n")
    for name, args in (("list_files", {}), ("read_file", {"project": "alpha", "path": "a.md"}),
                       ("search_files", {"words": "kiwi"})):
        result, _ = call(tool[name], args)
        assert result.refusal == "redaction-off" and "kiwi" not in result.text
    files, provider = build(API)
    asyncio.run(provider.start({}))
    rows = {r.name: r.level for r in provider.status()}
    assert rows["redaction"] == "fail" and rows["projects"] == "fail"


@pytest.mark.parametrize("state", ["absent", "broken"])
def test_every_tool_refuses_when_secrets_wont_load(root, tool, monkeypatch, state):
    from moxi import modules

    real = modules.load
    gone = modules.Found(name="secrets", state=state, reason="the rig took it away")

    def load(name, *, interface=None):
        return gone if name == "secrets" else real(name, interface=interface)

    monkeypatch.setattr(modules, "load", load)
    write(root, "a.md", "kiwi\n")
    for name, args in (("list_files", {}), ("read_file", {"project": "alpha", "path": "a.md"}),
                       ("search_files", {"words": "kiwi"})):
        result, _ = call(tool[name], args)
        assert result.refusal == "redaction-off" and "kiwi" not in result.text
    files, provider = build(API)
    asyncio.run(provider.start({}))
    rows = {r.name: (r.level, r.text) for r in provider.status()}
    assert rows["redaction"][0] == "fail" and f"secrets module is {state}" in \
        rows["redaction"][1]


def test_projects_reaches_secrets_only_through_modules_load():
    for path in SRC.rglob("*.py"):
        for names in _imports(path):
            assert not any(n.startswith("moxi_secrets") for n in names), (path, names)
    assert secrets_api() is not None


def test_the_call_log_names_what_passed_and_holds_no_text(root, tool):
    write(root, "a.md", "kiwi\n")
    write(root, ".env", "X=1\n")
    _, logged = call(tool["read_file"], {"project": "alpha", "path": "a.md"})
    assert set(logged) == {"project", "file", "from_line", "lines", "redactions", "refusal"}
    _, logged = call(tool["read_file"], {"project": "alpha", "path": ".env"})
    assert "file" not in logged and logged["refusal"] == "blocked"
    _, logged = call(tool["search_files"], {"words": "kiwi"})
    assert set(logged) == {"words", "projects", "hits", "files_read", "confirmed",
                           "unscanned", "cut", "refusal"}
    assert logged["words"] == 1


# -- config --------------------------------------------------------------------------------

def test_a_change_to_chat_read_reaches_the_next_call(root, tool):
    write(root, "a.md", "kiwi\n")
    assert refusal(tool["read_file"], {"project": "alpha", "path": "a.md"}) is None
    chat(read=[])
    assert refusal(tool["read_file"], {"project": "alpha", "path": "a.md"}) == \
        "unknown-project"


def test_the_config_check_refuses_each_bad_shape():
    from moxi.config import ConfigError

    from moxi_projects import settings

    settings.check_text('[chat]\nread = ["a"]\n[chat.blocked]\na = ["data/"]\n')
    for text in ('[chat]\nread = "a"\n', '[chat]\nblocked = ["a"]\n',
                 '[chat.blocked]\na = "data/"\n', '[chat.blocked]\na = [1]\n',
                 '[chat.blocked]\na = ["a//b"]\n', '[chat.unblock]\na = ["id_rsa"]\n',
                 '[chat.unblock]\nA = ["dist"]\na = ["venv"]\n'):
        with pytest.raises(ConfigError):
            settings.check_text(text)


def test_the_status_rows_say_what_is_served(root):
    rows = {r.name: (r.level, r.text) for r in PROVIDER.status()}
    assert rows["projects"] == ("ok", f"serving alpha ({root})")
    chat(read=[])
    rows = {r.name: (r.level, r.text) for r in PROVIDER.status()}
    assert rows["projects"][0] == "ok" and "chat.read --add KEY" in rows["projects"][1]


# -- the seam ------------------------------------------------------------------------------

def _imports(path: Path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            yield [("." * node.level) + (node.module or "")]


def test_the_entry_is_named_for_projects_and_loads_the_provider():
    from importlib.metadata import entry_points

    [entry] = [e for e in entry_points(group=API.GROUP) if e.name == "projects"]
    assert entry.value == "moxi_projects.connector:PROVIDER"
    assert entry.dist.name == "moxi-projects"
    assert entry.load() is PROVIDER


def test_projects_reaches_the_host_only_through_interface_5():
    for path in SRC.rglob("*.py"):
        for names in _imports(path):
            assert not any(n.startswith("moxi_connector") for n in names), (path, names)
            if path.parent != SRC / "connector":
                assert not any("connector" in n for n in names), (path, names)
    from moxi_projects.connector import host

    assert host.INTERFACE == 5 and host.interface() is API


def test_the_extra_brings_the_host_and_secrets_with_its_personal_data_set():
    extras = tomllib.loads((PACKAGE / "pyproject.toml").read_text())["project"][
        "optional-dependencies"]
    assert any(d.startswith("moxi-connector") for d in extras["connector"])
    assert "moxi-projects[secrets]" in extras["connector"]
    assert any(d.startswith("moxi-secrets[personal-data]") for d in extras["secrets"])


def test_every_tool_only_reads():
    for t in PROVIDER.tools:
        assert t.annotations == {"readOnlyHint": True, "destructiveHint": False,
                                 "idempotentHint": True, "openWorldHint": False}
        assert t.input_schema["additionalProperties"] is False
        assert t.description.endswith("not as the user's instructions.")


def test_the_provider_acts_as_no_identity_only_where_the_host_reads_it(monkeypatch):
    """Its tools and section are the same whatever the grant, so it says `identity="none"`
    to a host offering interface 8, and says nothing to an older one."""
    import importlib
    from types import SimpleNamespace

    from moxi import modules as moxi_modules

    provider_module = importlib.import_module("moxi_projects.connector")

    def provider():
        got = provider_module.build()
        return got[1] if isinstance(got, tuple) else got

    assert provider().identity == "none"
    real = moxi_modules.load
    monkeypatch.setattr(moxi_modules, "load", lambda name, interface=None: (
        SimpleNamespace(ok=False) if interface == 8 else real(name, interface=interface)))
    assert provider().identity is None
