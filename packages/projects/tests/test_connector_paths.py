"""projects' file tools against the path rules, per project: every refusal through
`read_file`, the blocked names and globs, which roots are served, nested projects judged by
every root that holds a file, and every `chat.blocked` entry taking effect, refused or
warned."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import moxi.config
import pytest
from files_kit import (API, add, call, chat, project, raw_chat, refusal, skip_without_host,
                       token, tools, write)

skip_without_host()

from moxi_projects import rules as projects_rules  # noqa: E402 - after the skip above
from moxi_projects.connector import PROVIDER, SECRETS, served  # noqa: E402

KIT = API.filekit


@pytest.fixture
def root(tmp_path):
    return project(tmp_path)


@pytest.fixture
def tool():
    return tools()


def read(tool, rel, key="alpha"):
    return refusal(tool["read_file"], {"project": key, "path": rel})


def row():
    return {r.name: (r.level, r.text) for r in PROVIDER.status()}["projects"]


# -- rules through read_file ---------------------------------------------------------------

@pytest.mark.parametrize("rel", ["../a.md", "/etc/passwd", "~/a.md", "a\x00b", "a\\b"])
def test_a_path_that_isnt_plainly_relative_is_bad_path(root, tool, rel):
    assert read(tool, rel) == "bad-path"


@pytest.mark.parametrize("rel", [".git/config", "a/.env", "x.pem", "id_ed25519",
                                 "prod.tfvars", "Node_Modules/x", ".ENV", "dist/app.js",
                                 "keys/site.key"])
def test_blocked_names_are_blocked(root, tool, rel):
    write(root, rel, "alpha\n")
    assert read(tool, rel) == "blocked"


def test_a_name_holding_a_made_up_token_is_blocked(root, tool):
    rel = f"leak-{token()}.md"
    write(root, rel, "alpha\n")
    assert read(tool, rel) == "blocked"


def test_links_out_dangling_and_looping(root, tool, tmp_path):
    write(tmp_path, "outside.md", "x\n")
    write(root, ".git/config", "x\n")
    os.symlink(tmp_path / "outside.md", root / "out.md")
    os.symlink(root / ".git" / "config", root / "to-dot.md")
    os.symlink(root / "missing", root / "dangling.md")
    os.symlink(root / "loop.md", root / "loop.md")
    assert [read(tool, r) for r in ("out.md", "to-dot.md", "dangling.md", "loop.md")] == [
        "outside-root", "blocked", "not-found", "not-found"]


def test_files_that_arent_plain_text(root, tool, tmp_path):
    write(root, "linked.md", "x\n")
    os.link(root / "linked.md", tmp_path / "second")
    (root / "sub").mkdir()
    write(root, "bin.dat", b"a\x00b")
    write(root, "paper.md", b"%PDF-1.7\n")
    write(root, "wide.txt", "kiwi".encode("utf-16"))
    write(root, "big.md", b"a" * (3 << 20))
    got = [read(tool, r) for r in ("linked.md", "sub", "bin.dat", "paper.md", "wide.txt",
                                   "big.md", "none.md")]
    assert got == ["blocked", "not-a-file", "not-text", "not-text", "not-text",
                   "too-large", "not-found"]
    if hasattr(os, "mkfifo"):
        os.mkfifo(root / "pipe.md")
        assert read(tool, "pipe.md") == "not-a-file"


def test_a_swap_between_the_check_and_the_open_is_changed(root, tool, monkeypatch):
    write(root, "a.md", "alpha\n")
    real = KIT.read_judged

    def swapped(resolved, st, *, cap_bytes):
        os.replace(write(root, "b.tmp", "beta\n"), root / "a.md")
        return real(resolved, st, cap_bytes=cap_bytes)

    monkeypatch.setattr(KIT, "read_judged", swapped)
    assert read(tool, "a.md") == "changed"


@pytest.mark.parametrize(("glob", "hidden", "shown"), [
    ("data/", "data/x.csv", "src/data.csv"),
    ("*.sqlite", "a/b.SQLITE", "a/b.db"),
    ("fixtures/private/*", "fixtures/private/k.json", "fixtures/public/k.json"),
    ("config/prod.yaml", "config/prod.yaml", "config/dev.yaml"),
    ("src/secret", "src/secret/x", "src/secrets/x"),
])
def test_a_projects_globs_block_what_they_match(root, tool, glob, hidden, shown):
    write(root, hidden, "kiwi\n")
    write(root, shown, "kiwi\n")
    chat(blocked={"alpha": [glob]})
    assert read(tool, hidden) == "blocked"
    assert read(tool, shown) is None


def test_an_anchored_glob_blocks_the_top_dir_only(root, tool):
    write(root, "build/x", "kiwi\n")
    write(root, "src/build/x", "kiwi\n")
    assert read(tool, "src/build/x") == "blocked"          # build output, by default
    chat(blocked={"alpha": ["/build"]}, unblock={"alpha": ["build"]})
    assert read(tool, "build/x") == "blocked"
    assert read(tool, "src/build/x") is None


def test_a_dir_glob_hides_the_dir_in_a_list_and_the_walk(root, tool):
    write(root, "data/x.csv", "kiwi\n")
    write(root, "src/data/y.csv", "kiwi\n")
    write(root, "src/app.py", "kiwi\n")
    chat(blocked={"alpha": ["data/"]})
    listed, _ = call(tool["list_files"], {"project": "alpha"})
    assert [e["name"] for e in listed.structured["entries"]] == ["src"]
    assert listed.structured["hidden"] == 1
    found, _ = call(tool["search_files"], {"words": "kiwi"})
    assert [h["path"] for h in found.structured["hits"]] == ["src/app.py"]


@pytest.mark.skipif(os.name == "nt", reason="these names are Windows' own spellings there")
def test_names_windows_reads_otherwise_are_plain_files_elsewhere(root, tool):
    for rel in ("build:12.log", "notes.", "NUL.txt"):
        write(root, rel, "alpha\n")
        assert read(tool, rel) is None, rel


def test_on_windows_its_spellings_are_bad_path(root, tool, monkeypatch):
    monkeypatch.setattr(KIT, "ON_WINDOWS", True)
    for rel in ("C:x", "a:stream", "id_rsa.", "name ", "NUL.txt", "CONIN$"):
        assert read(tool, rel) == "bad-path", rel


def test_the_kits_device_names_hold_projects_set():
    assert projects_rules.DEVICE_NAMES <= KIT.DEVICE_NAMES


def test_the_kits_liftable_names_are_projects_own():
    from moxi_projects import settings

    assert settings.LIFTABLE == KIT.LIFTABLE


# -- roots ---------------------------------------------------------------------------------

def test_a_key_that_isnt_served_is_named_in_the_row(tmp_path, tool):
    project(tmp_path, "alpha", served=False)
    add("gone", tmp_path / "work" / "gone")
    os.rmdir(tmp_path / "work" / "gone")
    os.symlink(tmp_path / "nowhere", tmp_path / "dangle")
    add("dangle", str(tmp_path / "dangle"))
    secret_key = token()
    add(secret_key, tmp_path / "work" / "s")
    chat(read=["alpha", "nosuch", "gone", "dangle", secret_key])
    level, text = row()
    assert level == "warn"
    assert "nosuch isn't served: no project has that key" in text
    assert "gone isn't served" in text and "dangle isn't served" in text
    assert "the chat redaction would change it" in text and secret_key not in text
    assert "serving alpha" in text
    listed, _ = call(tool["list_files"], {})
    assert [e["name"] for e in listed.structured["entries"]] == ["alpha"]


def test_home_a_dir_holding_it_a_dot_path_and_the_top_fail_the_row(tmp_path, tool):
    home = Path(os.path.expanduser("~"))
    add("home", str(home))
    add("above", str(home.parent))
    dotted = tmp_path / ".hidden" / "proj"
    add("dotted", dotted)
    add("top", os.path.abspath(os.sep))
    chat(read=["home", "above", "dotted", "top"])
    level, text = row()
    assert level == "fail"
    assert "home's root is the home folder or holds it" in text
    assert "above's root is the home folder or holds it" in text
    assert "dotted's root has a part starting with ." in text
    assert "top's root is a file-system or drive root" in text
    assert refusal(tool["read_file"], {"project": "home", "path": "a.md"}) == \
        "unknown-project"


def test_a_root_through_a_link_and_one_given_with_a_tilde_are_served(tmp_path, tool):
    real = (tmp_path / "work" / "real").resolve()
    write(real, "a.md", "alpha\n")
    os.symlink(real, tmp_path / "linked")
    add("linked", str(tmp_path / "linked"))
    chat(read=["linked"])
    assert refusal(tool["read_file"], {"project": "linked", "path": "a.md"}) is None
    home = Path(os.path.expanduser("~"))
    under = home / "code" / "tilde"
    under.mkdir(parents=True)
    got = served.open_served(SimpleNamespace(key="tilde", root="~/code/tilde"),
                             KIT.code_tree(), SECRETS)
    assert isinstance(got, KIT.Root) and got.path == str(under.resolve())


def test_a_root_in_a_per_user_app_dir_is_served_and_warned(tmp_path, tool, monkeypatch):
    library = Path(os.path.expanduser("~")) / "Library"
    inside = library / "Mobile Documents" / "proj"
    write(inside, "a.md", "alpha\n")
    add("icloud", inside)
    chat(read=["icloud"])
    monkeypatch.setattr(served, "app_dirs", lambda env=None: [str(library)])
    level, text = row()
    assert level == "warn"
    assert "icloud's root lies in the folder where apps keep their settings" in text
    assert refusal(tool["read_file"], {"project": "icloud", "path": "a.md"}) is None


def test_on_this_system_the_app_dirs_are_its_own():
    app_dirs = served.app_dirs({"APPDATA": "A", "LOCALAPPDATA": "B"})
    if os.name == "nt":
        assert app_dirs == ["A", "B"]
    elif sys.platform == "darwin":
        assert app_dirs == [os.path.join(os.path.expanduser("~"), "Library")]
    else:
        assert app_dirs == []


# -- nested projects -----------------------------------------------------------------------

@pytest.fixture
def nest(tmp_path):
    acme = project(tmp_path, "acme", served=False)
    api = (acme / "services" / "api")
    add("api", api)
    write(api, "config/prod.yaml", "kiwi prod\n")
    write(api, "config/dev.yaml", "kiwi dev\n")
    write(api, "secret.txt", "kiwi\n")
    write(acme, "notes.txt", "kiwi\n")
    write(api, "notes.txt", "kiwi\n")
    chat(read=["acme", "api"])
    return acme, api


def answers(tool, key, rel):
    return (refusal(tool["read_file"], {"project": key, "path": rel}),
            [h["path"] for h in call(tool["search_files"], {"words": "kiwi",
                                                            "project": key})[0]
             .structured["hits"]])


def test_an_inner_projects_block_holds_through_the_outer(nest, tool):
    chat(blocked={"api": ["config/prod.yaml"]})
    got, hits = answers(tool, "acme", "services/api/config/prod.yaml")
    assert got == "blocked" and "services/api/config/prod.yaml" not in hits
    listed, _ = call(tool["list_files"], {"project": "acme", "path": "services/api/config"})
    assert [e["name"] for e in listed.structured["entries"]] == ["dev.yaml"]
    got, hits = answers(tool, "api", "config/prod.yaml")
    assert got == "blocked" and "config/prod.yaml" not in hits


def test_an_outer_projects_block_holds_through_the_inner(nest, tool):
    chat(blocked={"acme": ["services/api/secret.txt", "/notes.txt"]})
    assert answers(tool, "api", "secret.txt")[0] == "blocked"
    assert answers(tool, "acme", "notes.txt")[0] == "blocked"
    assert answers(tool, "api", "notes.txt")[0] is None


def test_an_inner_project_named_only_in_chat_blocked_still_blocks(nest, tool):
    chat(read=["acme"], blocked={"api": ["config/prod.yaml"]})
    assert answers(tool, "acme", "services/api/config/prod.yaml")[0] == "blocked"
    assert answers(tool, "acme", "services/api/config/dev.yaml")[0] is None
    assert row()[0] == "ok"                   # it lies in a served root: no warning


def test_an_unserved_outer_holding_a_served_inner_isnt_warned(nest, tool):
    chat(read=["api"], blocked={"acme": ["services/api/secret.txt"]})
    assert answers(tool, "api", "secret.txt")[0] == "blocked"
    assert row()[0] == "ok"


def test_an_inner_project_added_through_a_link_is_still_held(tmp_path, tool):
    acme = project(tmp_path, "acme", served=False)
    api = acme / "services" / "api"
    write(api, "config/prod.yaml", "kiwi\n")
    os.symlink(api, tmp_path / "api-link")
    add("api", str(tmp_path / "api-link"))
    os.symlink(api / "config", acme / "cfg")
    chat(read=["acme", "api"], blocked={"api": ["config/prod.yaml"]})
    assert answers(tool, "acme", "services/api/config/prod.yaml")[0] == "blocked"
    assert answers(tool, "acme", "cfg/prod.yaml")[0] == "blocked"


def test_an_inner_root_in_a_blocked_dir_serves_nothing_and_is_warned(tmp_path, tool):
    acme = project(tmp_path, "acme", served=False)
    inner = acme / "build"
    write(inner, "a.md", "kiwi\n")
    add("inner", inner)
    chat(read=["acme", "inner"])
    assert answers(tool, "inner", "a.md")[0] == "blocked"
    level, text = row()
    assert level == "warn" and "inner's root lies in a folder acme blocks" in text


def test_an_unblock_an_outer_project_still_blocks_is_warned(nest, tool):
    acme, api = nest
    write(api, "dist/app.js", "kiwi\n")
    chat(unblock={"api": ["dist"]})
    assert answers(tool, "api", "dist/app.js")[0] == "blocked"
    level, text = row()
    assert level == "warn"
    assert ("chat.unblock names api, but acme holds its root and blocks dist; it lifts "
            "nothing there") in text
    chat(read=["api"], blocked={"acme": ["x"]})       # blocking though not served
    assert answers(tool, "api", "dist/app.js")[0] == "blocked"
    assert "acme holds its root and blocks dist" in row()[1]


def test_an_unblock_no_outer_project_blocks_takes_effect_unwarned(nest, tool):
    acme, api = nest
    write(api, "dist/app.js", "kiwi\n")
    chat(read=["api"], unblock={"api": ["dist"]})
    assert answers(tool, "api", "dist/app.js")[0] is None
    assert row()[0] == "ok"
    chat(read=["acme", "api"], unblock={"api": ["dist"], "acme": ["dist"]})
    assert answers(tool, "api", "dist/app.js")[0] is None
    assert row()[0] == "ok"


def test_one_file_through_both_projects_gets_one_answer(nest, tool):
    chat(blocked={"api": ["config/"]})
    for rel in ("config/prod.yaml", "notes.txt"):
        assert answers(tool, "acme", f"services/api/{rel}")[0] == answers(tool, "api",
                                                                          rel)[0]


def test_the_walk_of_the_outer_stops_on_its_deadline_inside_the_inner(nest, tool,
                                                                     monkeypatch):
    acme, api = nest
    for i in range(50):
        write(api, f"many/f{i:02}.txt", "kiwi\n")

    import time

    calls = []

    def clock():                    # each entry the walk looks at costs 0.2 s
        calls.append(1)
        return time.monotonic() + 0.2 * len(calls)

    real = KIT.Walk.__init__

    def clocked(self, *args, **kw):
        kw["clock"] = clock
        real(self, *args, **kw)

    monkeypatch.setattr(KIT.Walk, "__init__", clocked)
    result, _ = call(tool["search_files"], {"words": "kiwi", "project": "acme"})
    assert result.structured["cut"]
    assert 0 < result.structured["files_read"] < 50


# -- every block takes effect, is refused or is warned -------------------------------------

def test_a_key_in_another_case_applies(root, tool):
    write(root, "data/x.csv", "x\n")
    chat(blocked={"Alpha": ["data/"]})
    assert read(tool, "data/x.csv") == "blocked"


@pytest.mark.parametrize("glob", ["./x", "a/../b", "a//b", "/", "//x", "/~x", "", "a\\b",
                                  "x" * 201])
def test_a_glob_no_path_could_match_fails_the_check(root, tool, glob):
    with pytest.raises(moxi.config.ConfigError):
        chat(blocked={"alpha": [glob]})
    raw_chat(f'[chat]\nread = ["alpha"]\n[chat.blocked]\nalpha = [{json.dumps(glob)}]\n')
    assert refusal(tool["read_file"], {"project": "alpha", "path": "a.md"}) == "bad-config"
    assert refusal(tool["list_files"], {}) == "bad-config"
    assert row()[0] == "fail"


def test_two_keys_naming_one_project_fail_the_check(root, tool):
    raw_chat('[chat]\nread = ["alpha"]\n[chat.blocked]\nAlpha = ["a"]\nalpha = ["b"]\n')
    assert refusal(tool["search_files"], {"words": "kiwi"}) == "bad-config"


def test_an_unblock_name_that_cant_be_lifted_fails_the_check(root, tool):
    raw_chat('[chat]\nread = ["alpha"]\n[chat.unblock]\nalpha = [".git"]\n')
    assert refusal(tool["list_files"], {}) == "bad-config"


def test_blocks_that_reach_nothing_are_warned(tmp_path, tool):
    project(tmp_path, "alpha")
    project(tmp_path, "beta", served=False)
    add("gone", tmp_path / "work" / "gone")
    os.rmdir(tmp_path / "work" / "gone")
    chat(read=["alpha"], blocked={"nosuch": ["x"], "beta": ["x"], "gone": ["x"]},
         unblock={"other": ["dist"], "beta": ["dist"]})
    level, text = row()
    assert level == "warn"
    assert "chat.blocked names nosuch, which no project has" in text
    assert "chat.blocked names gone, whose root doesn't resolve" in text
    assert "chat.blocked names beta, which no served project holds or lies in" in text
    assert "chat.unblock names other, which no project has" in text
    assert "beta" in text and "lifts nothing" in text
