"""loadout acts on what the core tells it, never on the words the core prints: its kept
copies, its refusals and uninstall's fixes are the same whether the core says its lines as
it does or in other words."""

from __future__ import annotations

import json
from pathlib import Path

import loadout_kit as kit
import pytest
from test_adoption import skill_md
from test_entries import HOOK

from moxi import config, harnessfile, modules, place
from moxi_loadout import displaced, entries, harness, install, teardown

#: What every line of the core reads once it is reworded: no word of its own is left.
OTHER_WORDS = "the core says it in other words"


@pytest.fixture(params=["its-words", "other-words"], autouse=True)
def words(request, monkeypatch):
    """The core's sentences as they are, then each one replaced: the placer's lines, a
    refused harness file's, and the one for a file that changed since it was read."""
    if request.param == "its-words":
        return request.param
    real_apply, real_init, real_write = place.apply, harnessfile.Doc.__init__, harnessfile.write

    def apply(steps, *, say=print, **kw):
        return real_apply(steps, say=lambda line: say(OTHER_WORDS), **kw)

    def init(self, path, kind):
        try:
            real_init(self, path, kind)
        except harnessfile.Refused as exc:
            raise harnessfile.Refused(OTHER_WORDS, cause=exc.cause) from None

    def write(doc, *args, **kw):
        line = real_write(doc, *args, **kw)
        return OTHER_WORDS if line == f"{doc.path} changed since it was read" else line
    monkeypatch.setattr(place, "apply", apply)
    monkeypatch.setattr(harnessfile.Doc, "__init__", init)
    monkeypatch.setattr(harnessfile, "write", write)
    return request.param


@pytest.fixture
def lo(site, loadout_dir):
    """A loadout folder with a skill `review`, and a module `demo` shipping `moxi-demo`."""
    site.module("demo", SKILLS="'skills'",
                files={"skills/moxi-demo/SKILL.md": skill_md("moxi-demo")})
    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    return loadout_dir


def in_the_way(name: str) -> Path:
    """A skill folder of the user's where loadout places `name` for Claude."""
    kit.claude().mkdir(parents=True, exist_ok=True)
    return kit.skill(kit.claude(), name, "mine\n")


def kept_as(kept: dict, target: Path, *, how: str, ident: str) -> None:
    """`kept` names the user's bytes, whole, where they are, and the way back for `ident`
    in the user section."""
    copy = Path(kept["copy"])
    assert kept == {"target": str(target), "copy": str(copy), "how": how, "id": ident,
                    "back": displaced.back(how, copy, target, ident=ident, section="user")}
    assert copy.relative_to(displaced.root()).parts[1:] == ("claude", target.name)
    assert (copy / "SKILL.md").read_text().endswith("mine\n")


# -- kept copies --------------------------------------------------------------------------

def test_a_replaced_skill_is_kept(lo):
    kit.manifest(lo, '[user]\nskills = ["review"]\n')
    target = in_the_way("review")
    out = install.install(replace=["skill:review@claude"], accept_diff=True)
    assert out.code == 0, out.text()
    [kept] = out.kept
    kept_as(kept, target, how="replaced", ident="skill:review@claude")
    assert kit.placed(target)


def test_a_replaced_module_skill_is_kept(lo):
    kit.manifest(lo, '[user]\nskills = ["demo/moxi-demo"]\n'
                     '[skill."demo/moxi-demo"]\nharnesses = ["claude"]\n')
    target = in_the_way("moxi-demo")
    out = install.install(replace=["skill:demo/moxi-demo@claude"], accept_diff=True)
    assert out.code == 0, out.text()
    [kept] = out.kept
    kept_as(kept, target, how="replaced", ident="skill:demo/moxi-demo@claude")
    assert kit.owner_of(target) == "loadout"


def test_an_edited_copy_that_is_removed_is_kept(lo):
    config.set_value("moxi", "skills.form", "copy", by="test")
    kit.manifest(lo, '[user]\nskills = ["review"]\n')
    assert install.install().code == 0
    target = kit.claude() / "review"
    (target / "SKILL.md").write_text("mine\n")
    kit.manifest(lo, "[user]\n")
    out = install.install()
    assert out.code == 0, out.text()
    [kept] = out.kept
    kept_as(kept, target, how="moved", ident="skill:review@claude")
    assert not target.exists()


def test_each_move_of_one_run_is_kept_in_the_order_it_was_made(lo):
    config.set_value("moxi", "skills.form", "copy", by="test")
    kit.skill(lo / "skills", "tidy")
    kit.manifest(lo, '[user]\nskills = ["tidy"]\n')
    assert install.install().code == 0
    (kit.claude() / "tidy" / "SKILL.md").write_text("mine\n")
    kit.manifest(lo, '[user]\nskills = ["demo/moxi-demo", "review"]\n'
                     '[skill."demo/moxi-demo"]\nharnesses = ["claude"]\n')
    targets = [kit.claude() / "tidy", in_the_way("review"), in_the_way("moxi-demo")]
    out = install.install(replace=["skill:review@claude", "skill:demo/moxi-demo@claude"],
                          accept_diff=True)
    assert out.code == 0, out.text()
    wanted = [("moved", "skill:tidy@claude"), ("replaced", "skill:review@claude"),
              ("replaced", "skill:demo/moxi-demo@claude")]
    assert [(k["how"], k["id"]) for k in out.kept] == wanted
    for kept, target, (how, ident) in zip(out.kept, targets, wanted, strict=True):
        kept_as(kept, target, how=how, ident=ident)


def test_two_harnesses_that_share_a_dir_keep_the_copy_under_the_one_placed(lo):
    config.add_item("moxi", "harnesses", {"name": "opencode", "skills": str(kit.claude()),
                                          "agents": ""}, by="test")
    kit.manifest(lo, '[user]\nskills = ["review"]\n[skill.review]\n'
                     'harnesses = ["claude", "opencode"]\n')
    target = in_the_way("review")
    out = install.install(replace=["skill:review@*"], accept_diff=True)
    states = {r.harness: r.state for r in out.rows if r.name == "review"}
    assert states["claude"] == "ok" and states["opencode"] != "ok"
    [kept] = out.kept
    kept_as(kept, target, how="replaced", ident="skill:review@claude")


def placing_fails(monkeypatch) -> None:
    def fail(step, ledger):
        raise OSError("disk full")
    monkeypatch.setattr(place, "_place", fail)


@pytest.mark.parametrize("name", ["review", "demo/moxi-demo"])
def test_a_file_that_was_put_back_is_no_kept_copy(lo, monkeypatch, name):
    kit.manifest(lo, f'[user]\nskills = ["{name}"]\n[skill."{name}"]\n'
                     'harnesses = ["claude"]\n')
    target = in_the_way(name.rpartition("/")[2])
    placing_fails(monkeypatch)
    out = install.install(replace=[f"skill:{name}@claude"], accept_diff=True)
    assert out.code == 1, out.text()
    assert (target / "SKILL.md").read_text().endswith("mine\n")
    assert out.kept == []


def test_a_file_that_couldnt_be_put_back_is_kept(lo, monkeypatch):
    kit.manifest(lo, '[user]\nskills = ["review"]\n')
    target = in_the_way("review")
    placing_fails(monkeypatch)
    real_move = place._move

    def move(path, dest, *more):
        if Path(dest) == target:
            raise OSError("no way back")
        real_move(path, dest, *more)
    monkeypatch.setattr(place, "_move", move)
    out = install.install(replace=["skill:review@claude"], accept_diff=True)
    assert out.code == 1, out.text()
    [kept] = out.kept
    kept_as(kept, target, how="replaced", ident="skill:review@claude")
    assert not target.exists()


# -- a harness's own files ------------------------------------------------------------------

@pytest.mark.parametrize(("text", "cause", "ends"), [
    ("{ // c }", "not-json",
     "; loadout leaves it, so its entries for this harness are not written"),
    ("[]", "not-object", "; loadout leaves it"),
    (None, "unread", "")])
def test_a_refused_file_says_what_loadout_does_about_it(tmp_path, words, text, cause, ends):
    path = tmp_path / "settings.json"
    if text is None:
        path.mkdir()
    else:
        path.write_text(text)
    with pytest.raises(harness.Refused) as refused:
        harness.Doc(path, "json")
    assert refused.value.cause == cause
    if words == "other-words":
        assert str(refused.value) == OTHER_WORDS + ends
    else:
        assert str(refused.value).startswith(str(path))
        assert str(refused.value).endswith(ends)


def test_a_file_changed_while_planning_says_to_run_again(lo, monkeypatch):
    kit.manifest(lo, '[user]\nhooks = ["guard-rm"]\n' + HOOK)
    settings = harness.claude_home() / "settings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text("{}")
    real_edit = entries._edit

    def edit(doc, action):
        if doc.path == settings:
            settings.write_text('{"theirs": 1}')
        real_edit(doc, action)
    monkeypatch.setattr(entries, "_edit", edit)
    out = install.install()
    assert out.code == 1
    assert json.loads(settings.read_text()) == {"theirs": 1}
    assert f"{settings} changed while planning; run install again" in out.lines
    assert OTHER_WORDS not in out.lines


@pytest.mark.parametrize(("text", "fix"), [
    ("{ // c }", "; make the file plain JSON again, or moxi uninstall loadout "
                 "--skip-teardown leaves loadout's entries in it"),
    ("[]", "; the file's shape is not what loadout expects, so give it back the shape "
           "loadout wrote, or moxi uninstall loadout --skip-teardown leaves loadout's "
           "entries in it")], ids=["not-json", "another-shape"])
def test_uninstall_names_the_fix_for_a_file_it_cant_use(lo, text, fix):
    kit.manifest(lo, '[user]\nhooks = ["guard-rm"]\n' + HOOK)
    assert install.install().code == 0
    settings = harness.claude_home() / "settings.json"
    settings.write_text(text)
    with pytest.raises(modules.Refused) as refused:
        teardown.teardown(say=lambda line: None)
    [line] = [line for line in refused.value.reason.splitlines() if "guard-rm" in line]
    assert line.startswith("  hook guard-rm for claude: ") and line.endswith(fix)
