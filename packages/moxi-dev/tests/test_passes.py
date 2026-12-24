"""The stateless join of pre-check parts."""

from __future__ import annotations

import itertools
import json
from io import StringIO
from pathlib import Path

import pytest

from moxi_dev import check, passes
from test_check import REPO, commit_file, git, silent  # noqa: F401 -- a fixture


def test_parts_are_read_one_object_per_line_and_bad_input_is_refused():
    assert passes.read(StringIO('\n{"kind":"stamps"}\n')) == [{"kind": "stamps"}]
    with pytest.raises(passes.PartsError, match="line 1 is not JSON"):
        passes.read(StringIO("no\n"))
    with pytest.raises(passes.PartsError, match="line 1 is not an object"):
        passes.read(StringIO("[]\n"))


def test_only_the_tip_and_base_count_and_a_later_part_supersedes():
    entries = [
        {"base": "b", "commit": "t", "entry": {"kind": "stamps", "ok": True},
         "part": "stamps"},
        {"base": "other", "commit": "t", "entry": {"kind": "stamps", "ok": True},
         "part": "stamps"},
        {"base": "b", "commit": "t", "entry": {"kind": "stamps", "ok": False},
         "part": "stamps"},
    ]
    found = passes.at(entries, "t", "b")
    assert found == [{"kind": "stamps", "ok": False}]
    assert not passes.passed(found, "stamps")


def _entry(k: int, n: int, state: str) -> dict:
    return {"base": "b", "browser": "ran", "cut": state == "cut", "kind": "tests",
            "ok": state == "pass", "package": "p", "selected": 1, "shard": f"{k}/{n}"}


@pytest.mark.parametrize("n", [1, 2, 4, 8])
def test_shards_pass_exactly_when_passing_entries_cover_every_residue(n):
    states = ("pass", "fail", "cut")
    for row in itertools.product(states, repeat=n):
        entries = [_entry(k, n, state) for k, state in enumerate(row, 1)]
        assert passes.tests_passed(entries, "p", "b") is all(state == "pass" for state in row)


def test_coarser_shards_cover_finer_residues_and_bad_runs_do_not_pass():
    entries = [_entry(1, 2, "pass"), _entry(2, 4, "pass"), _entry(4, 4, "pass")]
    assert passes.tests_passed(entries, "p", "b")
    for change in ({"base": "other"}, {"browser": "left out: no Chromium"},
                   {"selected": None}):
        changed = [dict(entry) for entry in entries]
        changed[0].update(change)
        assert not passes.tests_passed(changed, "p", "b")


def test_lint_requires_a_passing_row_for_every_package():
    entry = {"kind": "lint", "ok": True,
             "packages": [{"commands": 2, "ok": True, "package": "a"},
                          {"commands": 0, "ok": True, "package": "b"}]}
    assert passes.lint_passed([entry], ["a", "b"])
    assert not passes.lint_passed([entry], ["a", "c"])


def test_part_ids_are_stable_and_json_round_trips():
    entries = [{"kind": "static", "step": "ruff"}, {"kind": "stamps"},
               {"kind": "lint"},
               {"kind": "tests", "package": "rounds", "shard": "2/4"}]
    assert [passes.part_id(json.loads(json.dumps(entry))) for entry in entries] == [
        "static:ruff", "stamps", "lint", "tests:rounds:2/4"]


def test_a_shard_a_split_left_empty_covers_its_residue():
    entries = [_entry(1, 2, "pass"), {**_entry(2, 2, "pass"), "selected": 0}]
    assert passes.tests_passed(entries, "p", "b")
    entries[1]["selected"] = True
    assert not passes.tests_passed(entries, "p", "b")


def test_a_package_with_no_selected_tests_does_not_pass():
    entries = [{**_entry(k, 2, "pass"), "selected": 0} for k in (1, 2)]
    assert not passes.tests_passed(entries, "p", "b")


def test_a_package_with_every_test_held_passes():
    entries = [{**_entry(1, 1, "pass"), "selected": 0}]
    assert passes.tests_passed(entries, "p", "b")


# --- the list of line passes and what stands on it ----------------------------------------

# A workspace whose sets each rule reads: a's own file declares b (whose dependency is b2),
# an extra naming c and a group naming d; b's group names g, moxi-dev's names lnch; h
# registers into a group a owns (h's dependency is h2, its group h3); s registers into a
# group b owns, r into groups no member owns; o is outside every set.
SKIP = {
    "moxi": ([], {}, {}, {}),
    "moxi-dev": (["moxi"], {}, {"dev": ["lnch"]}, {"pytest11": {"kit": "kit"}}),
    "a": (["moxi", "b"], {"e": ["c"]}, {"dev": ["d"]}, {"moxi.modules": {"a": "a"}}),
    "b": (["moxi", "b2"], {}, {"dev": ["g"]}, {"moxi.modules": {"b": "b"}}),
    "b2": (["moxi"], {}, {}, {}),
    "c": (["moxi"], {}, {}, {}),
    "d": (["moxi"], {}, {}, {}),
    "g": (["moxi"], {}, {}, {}),
    "lnch": (["moxi"], {}, {}, {}),
    "h": (["moxi", "h2"], {}, {"dev": ["h3"]}, {"moxi.a.hooks": {"h": "h"}}),
    "h2": (["moxi"], {}, {}, {}),
    "h3": (["moxi"], {}, {}, {}),
    "s": (["moxi"], {}, {}, {"moxi.b.things": {"s": "s"}}),
    "r": (["moxi"], {}, {}, {"moxi.zz": {"r": "r"}, "pytest11": {"r": "r"}}),
    "o": (["moxi"], {}, {}, {}),
}
SET_OF_A = {"moxi", "moxi-dev", "b", "b2", "c", "d", "h", "h2"}


def _strings(items) -> str:
    return "[" + ", ".join(f'"{item}"' for item in items) + "]"


def write_skip_workspace(root: Path, layout: dict = SKIP) -> None:
    members = _strings(f"packages/{name}" for name in layout)
    (root / "pyproject.toml").write_text(f"[tool.uv.workspace]\nmembers = {members}\n")
    (root / "README.md").write_text("root\n")
    for name, (deps, extras, groups, entry_points) in layout.items():
        package_dir = root / "packages" / name
        (package_dir / "tests").mkdir(parents=True)
        (package_dir / "tests" / "test_it.py").write_text("def test_it():\n    pass\n")
        text = f'[project]\nname = "{name}"\nversion = "0.1.0"\ndependencies = {_strings(deps)}\n'
        if extras:
            text += "[project.optional-dependencies]\n" + "".join(
                f"{key} = {_strings(value)}\n" for key, value in extras.items())
        for group, rows in entry_points.items():
            text += f'[project.entry-points."{group}"]\n' + "".join(
                f'{key} = "{value}"\n' for key, value in rows.items())
        if groups:
            text += "[dependency-groups]\n" + "".join(
                f"{key} = {_strings(value)}\n" for key, value in groups.items())
        (package_dir / "pyproject.toml").write_text(text)


@pytest.fixture
def skip_repo(tmp_path):
    """SKIP's workspace on main, `work` checked out with a commit under a and o: the
    commit a line pass was recorded at, `pass_at`."""
    root = tmp_path / "s"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    write_skip_workspace(root)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "start")
    git(root, "switch", "-q", "-c", "work")
    commit_file(root, "packages/a/src/a/one.py")
    commit_file(root, "packages/o/src/o/one.py")
    return root


def rev(root: Path, name: str = "HEAD") -> str:
    return git(root, "rev-parse", name).strip()


def base_of(root: Path) -> str:
    return git(root, "merge-base", "main", "HEAD").strip()


def entry(root: Path, commit: str = "HEAD", merges: str = "clean") -> passes.Passed:
    return passes.Passed(rev(root, commit), base_of(root), merges)


def stands(root: Path, entries, names=("a", "o"), src_listers=()) -> dict:
    packages = check.load_workspace(root)
    chosen = [package for package in packages if package.dir in names]
    return passes.standings(root, rev(root), base_of(root), list(entries), chosen,
                            packages, src_listers=src_listers)


def test_the_list_reads_full_ids_and_three_fields_and_refuses_anything_else():
    one, two = "a" * 40, "b" * 40
    text = f"{one}:{two}:clean,{two}:{one}:hand"
    found = passes.parse_list(text)
    assert found == (passes.Passed(one, two, "clean"), passes.Passed(two, one, "hand"))
    assert passes.list_text(found) == text
    assert passes.parse_list("") == ()
    for bad in (f"{one}:{two}", f"{one}:{two}:other", f"{one[:12]}:{two}:clean",
                f"{one}:{two}:clean,,", f"{one}:{two}:clean:x"):
        with pytest.raises(passes.ListError, match="is not <commit>:<merge-base>"):
            passes.parse_list(bad)


def test_the_set_is_the_first_edges_and_their_dependencies_and_extras(tmp_path):
    write_skip_workspace(tmp_path)
    sets = passes.member_sets(check.load_workspace(tmp_path))
    assert sets["a"] == SET_OF_A
    # b's own group member and the registrant of a group b owns are b's, not a's.
    assert sets["b"] == {"moxi", "moxi-dev", "b2", "g", "s"}
    # moxi-dev's own group counts for it alone.
    assert sets["moxi-dev"] == {"moxi", "lnch"}
    assert sets["o"] == {"moxi", "moxi-dev"}


def test_groups_are_owned_by_the_member_that_registers_the_module_they_name(tmp_path):
    write_skip_workspace(tmp_path)
    owners = passes.group_owners(check.load_workspace(tmp_path))
    assert owners["moxi.a.hooks"] == {"a"} and owners["moxi.b.things"] == {"b"}
    for nobody in ("moxi.modules", "moxi.zz", "pytest11"):
        assert owners[nobody] == frozenset()


def test_without_a_list_or_on_a_changed_tree_nothing_stands(skip_repo):
    first = entry(skip_repo)
    commit_file(skip_repo, "packages/o/src/o/two.py")
    assert stands(skip_repo, [first], names=("a",))["a"].how == "paths"
    assert stands(skip_repo, []) == {}
    (skip_repo / "packages" / "o" / "loose.py").write_text("x\n")
    assert stands(skip_repo, [first]) == {}


def test_at_the_tip_each_package_the_pass_covered_stands_whole_src_listers_included(
        skip_repo):
    found = stands(skip_repo, [entry(skip_repo)], src_listers=("a", "o"))
    assert {name: one.how for name, one in found.items()} == {"a": "tip", "o": "tip"}
    assert found["a"].commit == rev(skip_repo)
    # Under another merge-base the tip's pass is not this tip's.
    other = passes.Passed(rev(skip_repo), rev(skip_repo, "HEAD~1"), "clean")
    assert stands(skip_repo, [other]) == {}


def test_a_package_the_check_did_not_cover_never_stands(skip_repo):
    # The pass's check picked a and o; r changed nowhere since, but that check didn't
    # run it, at the tip or at an earlier commit.
    first = entry(skip_repo)
    assert "r" not in stands(skip_repo, [first], names=("a", "r"))
    commit_file(skip_repo, "packages/g/x.py")
    assert set(stands(skip_repo, [first], names=("a", "r"))) == {"a"}


@pytest.mark.parametrize("path", [
    "packages/a/src/a/two.py",            # the package
    "packages/b/x.py",                    # a dependency
    "packages/b2/x.py",                   # a dependency of a dependency
    "packages/c/x.py",                    # a member an extra names
    "packages/d/x.py",                    # the package's own group member
    "packages/moxi-dev/x.py",             # the check
    "packages/moxi/x.py",                 # the core
    "packages/h/x.py",                    # a registrant of a group a owns
    "packages/h2/x.py",                   # that registrant's dependency
    "README.md",                          # a root file
    "uv.lock",
    "packages/stray/x.py",                # under packages/ in no member: a root file
])
def test_a_change_under_the_set_or_at_a_root_file_stops_it(skip_repo, path):
    first = entry(skip_repo)
    commit_file(skip_repo, path)
    assert "a" not in stands(skip_repo, [first])


@pytest.mark.parametrize("path", [
    "packages/o/src/o/two.py",            # outside the set
    "packages/g/x.py",                    # another package's group member
    "packages/lnch/x.py",                 # a member of the check's own groups
    "packages/h3/x.py",                   # a registrant's group member
    "packages/s/x.py",                    # a registrant of a group b owns
    "packages/r/x.py",                    # a registrant of groups no member owns
])
def test_a_change_outside_the_set_leaves_it_standing(skip_repo, path):
    first = entry(skip_repo)
    commit_file(skip_repo, path)
    found = stands(skip_repo, [first], names=("a",))
    assert found["a"].how == "paths" and found["a"].commit == first.commit
    assert set(found["a"].members) == SET_OF_A


def test_the_set_is_read_from_the_pyprojects_alone(skip_repo):
    # a's test loads o by name and its src reads a group b owns: neither adds a member.
    commit_file(skip_repo, "packages/a/tests/test_load.py",
                'from moxi import modules\nmodules.load("o")\n'
                'modules.extensions("moxi.b.things")\n')
    first = entry(skip_repo)
    commit_file(skip_repo, "packages/o/src/o/two.py")
    commit_file(skip_repo, "packages/s/x.py")
    assert stands(skip_repo, [first], names=("a",))["a"].how == "paths"


def test_at_an_earlier_commit_a_src_lister_never_stands(skip_repo):
    first = entry(skip_repo)
    commit_file(skip_repo, "packages/r/x.py")
    assert set(stands(skip_repo, [first], src_listers=("a",))) == {"o"}


def test_a_listing_test_file_leaves_its_package_standing_with_the_file_owed(skip_repo):
    commit_file(skip_repo, "packages/o/tests/test_scan.py",
                "from moxi import modules\n\ndef test_it():\n    modules.scan()\n")
    first = entry(skip_repo)
    commit_file(skip_repo, "packages/r/x.py")
    packages = check.load_workspace(skip_repo)
    chosen = [package for package in packages if package.dir in ("a", "o")]
    found, files = passes.judge(skip_repo, rev(skip_repo), base_of(skip_repo), [first],
                                chosen, packages)
    assert found["o"].how == "paths" and files == {"o": ("tests/test_scan.py",)}
    # At the tip itself it owes no file.
    found, files = passes.judge(skip_repo, rev(skip_repo), base_of(skip_repo),
                                [entry(skip_repo)], chosen, packages)
    assert files == {}


def test_a_pass_outside_the_build_or_not_under_the_tip_never_stands(skip_repo):
    first = entry(skip_repo)
    on_main = passes.Passed(base_of(skip_repo), base_of(skip_repo), "clean")
    git(skip_repo, "switch", "-q", "-c", "side", "HEAD~1")
    commit_file(skip_repo, "packages/a/src/a/side.py")
    beside = entry(skip_repo)
    git(skip_repo, "switch", "-q", "work")
    commit_file(skip_repo, "packages/r/x.py")
    assert stands(skip_repo, [on_main, beside]) == {}
    assert set(stands(skip_repo, [on_main, beside, first])) == {"a", "o"}


def test_a_rename_across_packages_counts_in_both(skip_repo):
    first = entry(skip_repo)
    git(skip_repo, "mv", "packages/o/src/o/one.py", "packages/d/one.py")
    git(skip_repo, "commit", "-q", "-m", "move")
    assert stands(skip_repo, [first]) == {}


def test_the_first_entry_that_meets_the_rule_wins(skip_repo):
    first = entry(skip_repo)
    commit_file(skip_repo, "packages/b/x.py")
    second = entry(skip_repo)
    commit_file(skip_repo, "packages/r/x.py")
    # a changed under its set since the first; the second meets the rule.
    assert stands(skip_repo, [first, second], names=("a",))["a"].commit == second.commit
    assert stands(skip_repo, [second, first], names=("a",))["a"].commit == second.commit
    # o stands on either; the first listed wins.
    assert stands(skip_repo, [first, second], names=("o",))["o"].commit == first.commit


def merge_main(root: Path, *paths: str) -> None:
    """Commit `paths` on main, then merge main into work."""
    git(root, "switch", "-q", "main")
    for path in paths:
        commit_file(root, path)
    git(root, "switch", "-q", "work")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "merge", "-q",
        "--no-edit", "main")


def test_after_a_merge_of_the_target_its_changes_count_and_the_pass_keeps_its_base(
        skip_repo):
    first = entry(skip_repo)
    merge_main(skip_repo, "packages/b/x.py")
    # Every path since: b is in a's set. The pick of the pass is read under its own
    # merge-base, not the tip's: under the tip's, b would read as changed by the pass.
    assert stands(skip_repo, [first], names=("a",)) == {}
    found = stands(skip_repo, [first], names=("a", "b", "o"))
    assert set(found) == {"o"} and found["o"].base == first.base != base_of(skip_repo)


# The carry across a clean merge of main: the build's own commits and main's reach.

def test_a_clean_merge_whose_reach_misses_the_set_carries_the_pass(skip_repo):
    first = entry(skip_repo)
    commit_file(skip_repo, "packages/o/src/o/two.py")
    merge_main(skip_repo, "packages/r/x.py", "docs/x.md")
    found = stands(skip_repo, [first], names=("a",))
    assert found["a"].how == "carried" and found["a"].main == ("r", "docs")
    packages = check.load_workspace(skip_repo)
    merged = git(skip_repo, "diff", "--name-only", "--no-renames", first.base,
                 base_of(skip_repo)).split()
    assert [one.dir for one in check.pick(packages, merged, with_dependents=True)] == ["r"]
    # Read as hand-made, the same merge carries nothing.
    assert stands(skip_repo, [passes.Passed(first.commit, first.base, "hand")]) == {}


@pytest.mark.parametrize("path", [
    "packages/a/x.py",                    # the package
    "packages/b2/x.py",                   # a member of its set, and so its dependents
    "packages/h/x.py",                    # a registrant, which the dependents miss
    "uv.lock",
    "packages/moxi-dev/x.py",
])
def test_a_merge_whose_reach_meets_the_set_carries_nothing(skip_repo, path):
    first = entry(skip_repo)
    merge_main(skip_repo, path, "docs/x.md")
    assert stands(skip_repo, [first], names=("a",)) == {}


def test_a_build_commit_that_touched_the_set_stops_the_carry_even_when_undone(skip_repo):
    first = entry(skip_repo)
    commit_file(skip_repo, "packages/b/x.py")
    git(skip_repo, "rm", "-q", "packages/b/x.py")
    git(skip_repo, "commit", "-q", "-m", "undo")
    merge_main(skip_repo, "docs/x.md")
    assert stands(skip_repo, [first], names=("a",)) == {}


def test_a_pass_whose_base_is_not_under_the_tips_base_carries_nothing(skip_repo):
    first = entry(skip_repo)
    git(skip_repo, "switch", "-q", "-c", "elsewhere", "main")
    commit_file(skip_repo, "packages/r/y.py")
    stray = passes.Passed(first.commit, rev(skip_repo), "clean")
    git(skip_repo, "switch", "-q", "work")
    merge_main(skip_repo, "docs/x.md")
    assert stands(skip_repo, [stray], names=("a",)) == {}
    assert stands(skip_repo, [first], names=("a",))["a"].how == "carried"


def test_every_group_in_the_workspace_has_one_owner_or_none():
    owners = passes.group_owners(check.load_workspace(REPO))
    assert all(len(found) <= 1 for found in owners.values()), owners
    assert owners["moxi.modules"] == owners["pytest11"] == frozenset()
    assert owners["moxi.turns.guards"] == {"turns"}


def test_an_entry_naming_a_commit_git_cannot_read_is_passed_over(skip_repo):
    first = entry(skip_repo)
    gone = passes.Passed("f" * 40, first.base, "clean")
    commit_file(skip_repo, "packages/r/x.py")
    assert stands(skip_repo, [gone, first], names=("a",))["a"].commit == first.commit


# --- a git that gives no answer -------------------------------------------------------------

def test_a_pass_git_gives_no_answer_about_is_said_and_never_stood_on(skip_repo, silent,
                                                                     capsys):
    first = entry(skip_repo)
    commit_file(skip_repo, "packages/r/x.py")
    asked = silent("merge-base", "--is-ancestor", first.commit, base_of(skip_repo))
    # Whether the pass is the target's own isn't known, which "no" would let stand.
    assert stands(skip_repo, [first]) == {}
    # The question is put to a silent git once, not once for each package.
    assert len(asked) == 1
    why = (f"recorded at {first.commit[:12]} (git merge-base --is-ancestor {first.commit} "
           f"{base_of(skip_repo)}: git gave no answer in 600 seconds), so its suite runs")
    assert capsys.readouterr().err.splitlines() == [
        f"moxi-dev: {name}: git did not say whether it stands on the check rounds {why}"
        for name in ("a", "o")]


def test_a_package_stands_on_another_pass_than_the_one_git_was_silent_about(skip_repo,
                                                                            silent):
    first = entry(skip_repo)
    commit_file(skip_repo, "packages/r/x.py")
    second = entry(skip_repo)
    commit_file(skip_repo, "packages/r/y.py")
    silent("diff", "--name-only", "--no-renames", "-z", second.base, second.commit)
    packages = check.load_workspace(skip_repo)
    said = []
    found, _ = passes.judge(skip_repo, rev(skip_repo), base_of(skip_repo), [second, first],
                            [one for one in packages if one.dir == "a"], packages,
                            say=said.append)
    assert found["a"].commit == first.commit
    assert len(said) == 1 and said[0].startswith("a: git did not say whether it stands")
    assert second.commit[:12] in said[0] and said[0].endswith("so it stands on another")


def test_an_ancestor_question_git_refuses_is_no_answer_of_no(skip_repo, capsys):
    reader = passes._Reader(skip_repo, check.load_workspace(skip_repo))
    assert reader.ancestor("main", "work") and not reader.ancestor("work", "main")
    with pytest.raises(check.GitError, match="^git merge-base --is-ancestor nosuch work: "
                                             "fatal: ") as caught:
        reader.ancestor("nosuch", "work")
    assert caught.value.answer.answered
    # Such a refusal passes the entry over with no line, as after a rebase.
    gone = passes.Passed("f" * 40, base_of(skip_repo), "clean")
    assert stands(skip_repo, [gone]) == {} and capsys.readouterr().err == ""
