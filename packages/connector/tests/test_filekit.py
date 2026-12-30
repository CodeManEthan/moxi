"""The file kit, interface 5 (`moxi_connector.filekit`): rules 1 to 8 with the root as a
parameter, the nesting rule across roots, the glob form of a code tree's test, the walk's
deadline and the search over several walks. secrets' two calls are stand-ins here: the
redaction replaces the word `SECRETWORD`, and secrets names `*.pem`."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from moxi import modules
from moxi_connector import filekit as kit
from moxi_connector import provider

CAP = 2 << 20


def _redact(text: str) -> str:
    return text.replace("SECRETWORD", "[REDACTED:made-up]")


SECRETS = kit.Secrets(chat_redact=_redact,
                      is_secret_path=lambda rel: rel.lower().endswith(".pem"))


def write(root: Path, rel: str, text: str | bytes = "alpha\n") -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


def make_dir(tmp_path: Path, rel: str) -> Path:
    path = (tmp_path / rel).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def rules(root: Path, *others: kit.Root, names=None) -> kit.Rules:
    opened = kit.open_root(str(root), **({} if names is None else {"names": names}),
                           label=root.name)
    return kit.Rules(SECRETS, opened, others)


def refusal(r: kit.Rules, rel: str) -> str | None:
    try:
        judged = r.judge_file(rel, cap_bytes=CAP)
        kit.read_judged(judged.resolved, judged.st, cap_bytes=CAP)
    except kit.Refused as exc:
        return exc.code
    return None


def test_interface_5_offers_the_kit():
    found = modules.load("connector", interface=5)
    assert found.ok and found.api.filekit is kit
    assert provider.filekit is kit


# -- rule 1 --------------------------------------------------------------------------------

@pytest.mark.parametrize("rel", ["", "/etc/passwd", "~/a.md", "a\x00b", "a\\b", "../a",
                                 "a/../../b", "a/.."])
def test_a_path_that_isnt_plainly_relative_is_bad_path(rel):
    with pytest.raises(kit.Refused) as got:
        kit.parts_of(rel, allow_empty=False)
    assert got.value.code == "bad-path"


@pytest.mark.parametrize("rel", ["C:x", "a:stream", "id_rsa.", "name ", "NUL.txt",
                                 "CONIN$", "sub/Com1.log"])
def test_on_windows_a_spelling_windows_reads_as_another_file_is_bad_path(rel, monkeypatch):
    monkeypatch.setattr(kit, "ON_WINDOWS", False)
    assert kit.parts_of(rel, allow_empty=False)          # its own file elsewhere
    monkeypatch.setattr(kit, "ON_WINDOWS", True)
    with pytest.raises(kit.Refused) as got:
        kit.parts_of(rel, allow_empty=False)
    assert got.value.code == "bad-path"


def test_empty_parts_drop():
    assert kit.parts_of("a//b/", allow_empty=False) == ("a", "b")
    assert kit.parts_of("", allow_empty=True) == ()


# -- rules 2 to 6 with a root --------------------------------------------------------------

def test_every_rule_refuses_by_its_code_under_any_root(tmp_path):
    root = make_dir(tmp_path, "root")
    write(root, "ok.md")
    write(root, ".git/config")
    write(root, "x.pem")
    write(root, "SECRETWORD.md")
    write(root, "bin.dat", b"a\x00b")
    write(root, "paper.md", b"%PDF-1.4\n")
    write(root, "big.md", b"a" * (CAP + 1))
    write(root, "linked.md")
    os.link(root / "linked.md", tmp_path / "second")
    (root / "sub").mkdir()
    outside = write(tmp_path, "outside.md")
    os.symlink(outside, root / "out.md")
    os.symlink(root / "missing", root / "dangling.md")
    os.symlink(root / "loop.md", root / "loop.md")
    os.symlink(root / ".git" / "config", root / "to-dot.md")
    r = rules(root)
    assert refusal(r, "ok.md") is None
    assert {rel: refusal(r, rel) for rel in (
        ".git/config", "x.pem", "SECRETWORD.md", "bin.dat", "paper.md", "big.md",
        "linked.md", "sub", "out.md", "dangling.md", "loop.md", "to-dot.md", "none.md")} == {
        ".git/config": "blocked", "x.pem": "blocked", "SECRETWORD.md": "blocked",
        "bin.dat": "not-text", "paper.md": "not-text", "big.md": "too-large",
        "linked.md": "blocked", "sub": "not-a-file", "out.md": "outside-root",
        "dangling.md": "not-found", "loop.md": "not-found", "to-dot.md": "blocked",
        "none.md": "not-found"}


def test_a_link_to_a_sibling_that_shares_the_roots_name_is_outside(tmp_path):
    root = make_dir(tmp_path, "alpha")
    old = make_dir(tmp_path, "alpha-old")
    write(old, "a.md")
    os.symlink(old / "a.md", root / "a.md")
    assert refusal(rules(root), "a.md") == "outside-root"


def test_inside_is_decided_by_identity_not_spelling(tmp_path):
    root = make_dir(tmp_path, "alpha")
    write(root, "a.md")
    os.symlink(root, tmp_path / "ALPHA-link")
    # A root whose spelling differs from what realpath gives a path inside it (another
    # case on a case-insensitive disk, /private on macOS): its identity still holds it.
    respelled = kit.Root(str(tmp_path / "ALPHA-link"), kit.identity_of(os.stat(root)))
    judged = kit.Rules(SECRETS, respelled).judge_file("a.md", cap_bytes=CAP)
    assert judged.resolved == str(root / "a.md")


def test_the_file_read_is_the_file_judged(tmp_path):
    root = make_dir(tmp_path, "root")
    write(root, "a.md")
    judged = rules(root).judge_file("a.md", cap_bytes=CAP)
    os.replace(write(root, "b.tmp", "beta\n"), root / "a.md")
    with pytest.raises(kit.Refused) as got:
        kit.read_judged(judged.resolved, judged.st, cap_bytes=CAP)
    assert got.value.code == "changed"


def test_a_dir_and_its_entries(tmp_path):
    root = make_dir(tmp_path, "root")
    write(root, "sub/a.md")
    write(root, "sub/.env")
    write(root, "sub/k.pem")
    r = rules(root)
    rel, resolved = r.judge_dir("sub/")
    assert (rel, resolved) == ("sub", str(root / "sub"))
    with os.scandir(resolved) as found:
        got = {item.name: r.entry(rel, item)[0] for item in found}
    assert got[".env"] is None and got["k.pem"] is None
    assert got["a.md"].kind == "file"
    with pytest.raises(kit.Refused) as refused:
        r.judge_dir("sub/a.md")
    assert refused.value.code == "not-a-folder"


def test_a_root_that_cant_be_resolved_is_no_root(tmp_path):
    with pytest.raises(kit.Refused) as got:
        kit.open_root(str(tmp_path / "missing"))
    assert got.value.code == "no-root"
    write(tmp_path, "file.md")
    with pytest.raises(kit.Refused):
        kit.open_root(str(tmp_path / "file.md"))


# -- a code tree's test --------------------------------------------------------------------

@pytest.mark.parametrize(("parts", "is_dir", "blocked"), [
    (("id_ed25519",), False, True), (("prod.TFVARS",), False, True),
    (("Node_Modules", "x.js"), False, True), (("venv",), True, True),
    (("dist", "app.js"), False, True), (("src", "app.py"), False, False),
    (("data", "x.csv"), False, True), (("data",), False, False),
    (("a", "b.SQLITE"), False, True), (("fixtures", "private", "k.json"), False, True),
    (("config", "prod.yaml"), False, True), (("config", "dev.yaml"), False, False),
    (("src", "secret", "x"), False, True), (("tests", "secret"), True, True),
])
def test_the_code_tree_names_and_glob_forms(parts, is_dir, blocked):
    names = kit.code_tree(["data/", "*.sqlite", "fixtures/private/*", "config/prod.yaml",
                           "secret"])
    assert names(parts, is_dir=is_dir) is blocked


def test_an_anchored_glob_matches_from_the_roots_top_only():
    names = kit.code_tree(["/build"], lifted=["BUILD"])
    assert names(("build", "x"), is_dir=False)
    assert not names(("src", "build", "x"), is_dir=False)
    assert kit.code_tree(["/build"])(("src", "build", "x"), is_dir=False)   # the default


def test_only_the_liftable_dirs_lift():
    names = kit.code_tree(lifted=["node_modules", "*.key", ".git", "dist"])
    assert not names(("node_modules", "a.js"), is_dir=False)
    assert not names(("dist", "a.js"), is_dir=False)
    assert names(("a.key",), is_dir=False)
    assert kit.LIFTABLE == kit.DEPENDENCY_DIRS | kit.BUILD_DIRS


def test_nfd_spellings_fold_as_nfc():
    names = kit.code_tree(["café/"])
    assert names(("café", "x"), is_dir=False)


# -- nesting -------------------------------------------------------------------------------

@pytest.fixture
def nested(tmp_path):
    acme = make_dir(tmp_path, "acme")
    api = make_dir(tmp_path, "acme/services/api")
    write(api, "config/prod.yaml")
    write(api, "secret.txt")
    write(acme, "notes.txt")
    write(api, "notes.txt")
    outer = kit.open_root(str(acme), names=kit.code_tree(["services/api/secret.txt",
                                                          "/notes.txt"]), label="acme")
    inner = kit.open_root(str(api), names=kit.code_tree(["config/prod.yaml"]),
                          label="api")
    return acme, api, outer, inner


def test_each_roots_blocks_hold_whichever_root_the_call_names(nested):
    acme, api, outer, inner = nested
    via_outer = kit.Rules(SECRETS, outer, [inner])
    via_inner = kit.Rules(SECRETS, inner, [outer])
    assert refusal(via_outer, "services/api/config/prod.yaml") == "blocked"
    assert refusal(via_inner, "config/prod.yaml") == "blocked"
    assert refusal(via_inner, "secret.txt") == "blocked"
    assert refusal(via_outer, "services/api/secret.txt") == "blocked"
    assert refusal(via_outer, "notes.txt") == "blocked"
    assert refusal(via_inner, "notes.txt") is None
    assert refusal(via_outer, "services/api/notes.txt") is None


def test_a_root_reached_through_a_link_is_held_by_identity(nested, tmp_path):
    acme, api, outer, _ = nested
    os.symlink(api, tmp_path / "api-link")
    inner = kit.open_root(str(tmp_path / "api-link"),
                          names=kit.code_tree(["config/prod.yaml"]), label="api")
    assert refusal(kit.Rules(SECRETS, outer, [inner]),
                   "services/api/config/prod.yaml") == "blocked"
    os.symlink(api / "config", acme / "cfg")
    assert refusal(kit.Rules(SECRETS, outer, [inner]), "cfg/prod.yaml") == "blocked"


def test_the_walk_takes_an_inner_roots_test_on_entering_it(nested):
    acme, api, outer, inner = nested
    walked = [w.rel for w in kit.Walk(kit.Rules(SECRETS, outer, [inner]), cap_bytes=CAP)]
    assert walked == ["services/api/notes.txt"]
    walked = [w.rel for w in kit.Walk(kit.Rules(SECRETS, inner, [outer]), cap_bytes=CAP)]
    assert walked == ["notes.txt"]


def _whole(path) -> str:
    return os.path.normcase(os.path.normpath(os.fspath(path)))


# The run's own folders sit above the root: one whose name ends as a folder below does
# (a Windows run's work folder was named r2493eed0) is no folder of the walk's.
@pytest.mark.parametrize("above", ["", "r2493eed0", "r2493eed0/d0"])
def test_the_walk_stats_dirs_only_when_a_blocking_root_lies_below(tmp_path, monkeypatch,
                                                                  above):
    root = make_dir(tmp_path, f"{above}/solo" if above else "solo")
    made = {_whole(root / f"d{i}") for i in range(5)}
    for i in range(5):
        write(root, f"d{i}/a.md")
    stats = []
    real = os.stat

    def counting(path, *args, **kw):
        stats.append(path)
        return real(path, *args, **kw)

    r = rules(root)
    monkeypatch.setattr(kit.os, "stat", counting)
    assert len(list(kit.Walk(r, cap_bytes=CAP))) == 5
    assert stats
    assert not made & {_whole(p) for p in stats if isinstance(p, (str, os.PathLike))}


# -- the walk ------------------------------------------------------------------------------

def test_the_walk_skips_links_dot_names_blocked_dirs_and_secret_files(tmp_path):
    root = make_dir(tmp_path, "root")
    write(root, "a.md")
    write(root, "sub/b.md")
    write(root, ".hidden/c.md")
    write(root, "node_modules/d.js")
    write(root, "data/e.csv")
    write(root, "k.pem")
    write(root, "linked.md")
    os.link(root / "linked.md", tmp_path / "second")
    os.symlink(root / "sub", root / "sub-link")
    os.symlink(root / "a.md", root / "a-link.md")
    names = kit.code_tree(["data/"])
    walked = [w.rel for w in kit.Walk(rules(root, names=names), cap_bytes=CAP)]
    assert walked == ["a.md", "sub/b.md"]


class Clock:
    def __init__(self, step):
        self.now, self.step, self.calls = 0.0, step, 0

    def __call__(self):
        self.now += self.step
        self.calls += 1
        return self.now


def test_a_tree_of_skipped_files_stops_the_walk_on_its_deadline(tmp_path):
    root = make_dir(tmp_path, "root")
    for i in range(20_000):
        (root / f"f{i:05}.key").touch()
    clock = Clock(0.0001)
    walk = kit.Walk(rules(root, names=kit.code_tree()), cap_bytes=CAP, until=1.0,
                    clock=clock)
    assert list(walk) == []
    assert walk.cut and clock.calls == 10_001


def test_the_search_ranks_path_hits_first_then_newest_across_walks(tmp_path):
    one = make_dir(tmp_path, "one")
    two = make_dir(tmp_path, "two")
    os.utime(write(one, "a.md", "kiwi\n"), (100, 100))
    os.utime(write(two, "b.md", "kiwi\n"), (200, 200))
    os.utime(write(two, "kiwi.md", "x\n"), (50, 50))
    write(one, "SECRETWORD-kiwi.md", "kiwi\n")
    os.utime(write(one, "c.md", b"kiwi SECRETWORD\n"), (10, 10))   # no CR on Windows
    walks = [kit.Walk(rules(one), cap_bytes=CAP), kit.Walk(rules(two), cap_bytes=CAP)]
    found = kit.search(walks, kit.cut("kiwi"), 10, 0.0, clock=lambda: 0.0)
    assert [(h.label, h.rel) for h in found.hits] == [
        ("two", "kiwi.md"), ("two", "b.md"), ("one", "a.md"), ("one", "c.md")]
    assert found.hits[-1].line == "kiwi [REDACTED:made-up]"
    words = kit.cut("SECRETWORD")
    assert kit.search([kit.Walk(rules(one), cap_bytes=CAP)], words, 10, 0.0).hits == []


def test_a_secrets_failure_is_redaction_off(tmp_path):
    def broken(text):
        raise RuntimeError("no engine")

    root = make_dir(tmp_path, "root")
    write(root, "a.md")
    r = kit.Rules(kit.Secrets(chat_redact=broken, is_secret_path=lambda rel: False),
                  kit.open_root(str(root)))
    with pytest.raises(kit.RedactionOff):
        r.judge_file("a.md", cap_bytes=CAP)
