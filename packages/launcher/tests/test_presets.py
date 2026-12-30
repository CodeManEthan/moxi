"""Presets: the file read in place, the resolution order, the one-preset rule, where a
session starts, the posture rule, the modes, projects through a fake module, and the
refusals of `presets check`."""

from __future__ import annotations

import dataclasses
import os
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import config
from moxi import exit as codes
from moxi import harnesses as harness_table
from moxi import modules
from moxi.config import ConfigError
from moxi.paths import Layout

from launcher_rooted import rooted
from moxi_dev.testing import toml_string

# keep-sorted start
from moxi_launcher import catalog
from moxi_launcher import presets
from moxi_launcher.catalog import NeedsModule
from moxi_launcher.compose import common
from moxi_launcher.presets import Request
# keep-sorted end

#: The launcher's read of turns' reason, and its question of a headless Codex launch's
#: sockets, before conftest stands in for them.
REAL_CODEX_HOST_REFUSAL = presets.codex_host_refusal
REAL_HEADLESS_WITHOUT_SOCKETS = presets.headless_without_sockets


#: Absolute paths as a presets file spells them (TOML strings) and as a launch reads them.
WORK = rooted("/work")
SRV_DEFAULT = rooted("/srv/default")
SEAT_MD = rooted("/seat.md")
X_MD = toml_string(rooted("/x.md"))


def write(text: str, file: Path | None = None) -> Path:
    file = file or presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    return file


def only(*names):
    """An `available` answering yes for `names` only."""
    return lambda name: name in names


NONE = only()


def resolve(text: str = "", available=NONE, **request):
    found = presets.read(write(text))
    request.setdefault("cwd", WORK)
    return presets.resolve(Request(**request), presets=found, available=available)


def problems(text: str, available=NONE, **kw):
    return presets.check(write(text), available=available, **kw)


def errors(text: str, available=NONE, **kw):
    return [p for p in problems(text, available, **kw) if p.level == presets.ERROR]


def test_a_defaults_value_is_judged_for_the_launchs_own_harness():
    text = '[defaults]\nextra_flags = ["--append-system-prompt=be brief"]\n'
    assert errors(text) == []
    warned = [p for p in problems(text) if p.key == "extra_flags"]
    assert warned and warned[0].level == presets.WARNING
    got = resolve(text, typed={"harness": "claude"})
    assert got.values["extra_flags"] == ["--append-system-prompt=be brief"]
    posture = '[defaults]\nextra_flags = ["--dangerously-skip-permissions"]\n'
    assert len(errors(posture)) == 1
    assert [p.level for p in problems(posture) if p.key == "extra_flags"] == [
        presets.ERROR]


# -- a fake projects module ---------------------------------------------------------------


class ProjectsError(Exception):
    def __init__(self, reason, fix=None):
        self.reason, self.fix = reason, fix
        super().__init__(reason)


class NotFound(ProjectsError):
    def __init__(self, key):
        self.key = key
        super().__init__(f"no project is named {key!r}", f"moxi projects add {key}")


class Unreadable(ProjectsError):
    pass


class TooNew(Unreadable):
    def __init__(self):
        super().__init__("the projects store is at schema version 9, newer than the 1 "
                         "this version of moxi-projects knows",
                         "upgrade it with `moxi install projects`")


class Busy(Unreadable):
    def __init__(self):
        super().__init__("the projects store stayed locked", "try again in a moment")


class Project(SimpleNamespace):
    @property
    def agents(self):
        return ((self.lead,) if self.lead else ()) + tuple(self.associated)


@pytest.fixture
def projects(monkeypatch, tmp_path):
    """projects installed, holding `moxi` (root tmp/moxi, lead planner, builder) and
    `app`. `fake.fail` makes the next calls raise; `fake.calls` records them."""
    roots = {"moxi": tmp_path / "moxi", "app": tmp_path / "app"}
    for root in roots.values():
        root.mkdir()
    table = {
        "moxi": Project(key="moxi", root=str(roots["moxi"]), lead="planner",
                        associated=("builder",)),
        "app": Project(key="app", root=str(roots["app"]), lead=None, associated=()),
    }
    fake = SimpleNamespace(fail=None, calls=[], roots=roots)

    def get(key):
        fake.calls.append(("get", key))
        if fake.fail:
            raise fake.fail
        for k, project in table.items():
            if k.lower() == key.lower():
                return project
        raise NotFound(key)

    def for_path(path):
        fake.calls.append(("for_path", path))
        if fake.fail:
            raise fake.fail
        for project in table.values():
            if path == project.root or path.startswith(project.root + os.sep):
                return project
        return None

    api = SimpleNamespace(get=get, for_path=for_path, ProjectsError=ProjectsError,
                          NotFound=NotFound, Unreadable=Unreadable, TooNew=TooNew, Busy=Busy)
    found = modules.Found(name="projects", state=modules.PRESENT, interfaces=frozenset({1}),
                          api=api)
    real_available, real_load = modules.available, modules.load
    monkeypatch.setattr(modules, "available",
                        lambda name: name == "projects" or real_available(name))
    monkeypatch.setattr(modules, "load", lambda name, interface=None: found
                        if name == "projects" else real_load(name, interface=interface))
    return fake


WITH_PROJECTS = only("projects")


# -- the file -----------------------------------------------------------------------------


def test_the_file_lives_in_the_launchers_config_dir():
    from moxi.paths import Layout

    assert presets.path() == Layout("launcher").config_dir() / "presets.toml"


def test_a_missing_file_reads_empty():
    found = presets.read()
    assert (dict(found.defaults), dict(found.seats), dict(found.projects)) == ({}, {}, {})
    assert presets.check() == []


def test_the_file_is_read_in_place():
    write('[defaults]\nmodel = "opus"\n[seat.planner]\nharness = "claude"\n'
          '[project.moxi]\ncwd = "/srv/moxi"\n')
    found = presets.read()
    assert found.defaults["model"] == "opus"
    assert found.seats["planner"].values == {"harness": "claude"}
    assert found.projects["moxi"].where == "project.moxi"
    assert [p.where for p in found.all()] == ["seat.planner", "project.moxi"]


@pytest.mark.parametrize("text, key", [
    ("[other]\nx = 1\n", "other"),
    ("model = 'opus'\n", "model"),
    ("[seat]\nplanner = 'x'\n", "seat.planner"),
    ("[defaults\n", None),
])
def test_a_file_that_does_not_hold_to_the_format_is_a_config_error(key, text):
    write(text)
    with pytest.raises(ConfigError) as caught:
        presets.read()
    assert caught.value.key == key
    assert str(presets.path()) in str(caught.value)


# -- the resolution order -----------------------------------------------------------------


def test_a_plain_launch_takes_the_shipped_defaults():
    got = resolve()
    assert got.harness == "claude" and got.mode == "interactive"
    assert got.values["permission_mode"] == "default"
    assert got.values["model"] == ""
    assert got.sources["model"] == presets.SHIPPED
    assert got.preset_kind is None and got.chosen == frozenset()
    assert got.cwd == WORK and got.values["cwd"] == WORK
    assert got.target == "terminal"


def test_a_launch_with_usage_warns_at_2x_unless_it_sets_another_mark(monkeypatch):
    """Every launch with usage installed is stamped with a mark: its own, else the shipped
    default of 2x. An install without usage neither offers the row nor stamps it."""
    from moxi_launcher import compose
    from moxi_launcher.compose import Context

    def stamped(got):
        ctx = Context(request_id="r1", session_id="5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f",
                      actor="ann", runs_dir="/runs", windows=False)
        return compose.compose(dict(got.values), ctx).env.get("MOXI_USAGE_WARN_AT")

    with_usage = only("usage")
    got = resolve(available=with_usage)
    assert got.values["warn_at"] == "2x" and got.sources["warn_at"] == presets.SHIPPED
    assert "usage" in got.links and stamped(got) == "2x"
    assert stamped(resolve(available=with_usage, typed={"warn_at": "1.5x"})) == "1.5x"
    assert stamped(resolve(available=with_usage, typed={"warn_at": "off"})) == "off"

    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=False, api=None) if name == "usage" else real(name, **kw)))
    got = resolve()
    assert "warn_at" not in catalog.offered("claude", NONE)
    assert "warn_at" not in got.values and "usage" not in got.links
    assert stamped(got) is None


def test_a_seat_or_codex_launch_warns_only_at_a_mark_it_sets():
    """The 2x default reaches one-off, project and scratch launches only. A seat outside
    a scratch folder, or a Codex launch, holds no mark unless `[defaults]`, its preset or
    a flag sets one; then it holds that mark."""
    with_usage = only("usage")
    seat = '[seat.s]\nmodel = "opus"\n'

    def mark(text="", **request):
        got = resolve(text, available=with_usage, **request)
        return got.values["warn_at"], "usage" in got.links

    assert mark(seat, seat="s") == ("", False)
    assert mark(seat, seat="s", left_out=["warn_at"]) == ("", False)
    assert mark(typed={"harness": "codex"}) == ("", False)
    assert mark('[seat.s]\nwarn_at = "1x"\n', seat="s") == ("1x", True)
    assert mark(seat, seat="s", typed={"warn_at": "1.5x"}) == ("1.5x", True)
    assert mark('[defaults]\nwarn_at = "off"\n' + seat, seat="s") == ("off", True)
    assert mark(typed={"harness": "codex", "warn_at": "2x"}) == ("2x", True)
    assert mark() == ("2x", True)
    assert mark('[project.p]\nmodel = "opus"\n', project_preset="p") == ("2x", True)
    assert mark('[seat.s]\nscratch = true\n', seat="s") == ("2x", True)


def test_each_later_layer_wins():
    text = ('[defaults]\nmodel = "sonnet"\neffort = "low"\nnative_name = "d"\n'
            '[seat.planner]\nmodel = "opus"\neffort = "high"\n')
    got = resolve(text, seat="planner", typed={"model": "fable"})
    assert got.values["model"] == "fable" and got.sources["model"] == presets.TYPED
    assert got.values["effort"] == "high" and got.sources["effort"] == presets.PRESET
    assert got.values["native_name"] == "d" and got.sources["native_name"] == "defaults"
    assert got.values["tools"] == [] and got.sources["tools"] == presets.SHIPPED
    assert got.chosen == {"model", "effort"}


def test_claude_launch_config_rows_follow_the_normal_layers():
    text = ('[defaults]\nsettings = "/config/default.json"\n'
            '[seat.builder]\nsettings = "/config/builder.json"\n'
            'strict_mcp_config = true\n')
    got = resolve(text, seat="builder", off_posture=True)
    assert got.values["settings"] == "/config/builder.json"
    assert got.values["strict_mcp_config"] is True
    assert got.sources["settings"] == presets.PRESET
    assert got.sources["strict_mcp_config"] == presets.PRESET


def test_a_settings_row_with_a_posture_entry_is_refused_in_a_preset():
    text = '[seat.s]\nsettings = \'{"permissions":{"defaultMode":"plan"}}\'\n'
    for off_posture in (False, True):
        with pytest.raises(catalog.PostureKey) as caught:
            resolve(text, seat="s", off_posture=off_posture)
        assert caught.value.row == "permission_mode"
    [problem] = problems(text)
    assert (problem.key, problem.code, problem.level) == ("settings", "owned",
                                                          presets.ERROR)


def test_typed_flags_win_over_the_preset_through_the_parser():
    found = presets.read(write('[seat.planner]\nmodel = "opus"\neffort = "high"\n'))
    parsed = catalog.parse(["--model", "sonnet", "--weird", "--", "x"], "claude",
                           available=NONE)
    got = presets.resolve(Request(seat="planner", typed=parsed.values, extra=parsed.extra,
                                  cwd="/work"), presets=found, available=NONE)
    assert got.values["model"] == "sonnet" and got.values["effort"] == "high"
    assert got.values["extra_flags"] == ["--weird", "x"]
    assert "extra_flags" in got.chosen


def test_the_profile_and_usage_roots_follow_the_normal_layers(tmp_path):
    default_profile = tmp_path / "profiles" / "default"
    planner_profile = tmp_path / "profiles" / "planner"
    default_usage = tmp_path / "usage" / "default"
    typed_usage = tmp_path / "usage" / "typed"
    text = (f"[defaults]\nprofile_dir = {catalog.toml_literal(default_profile)}\n"
            f"usage_state_home = {catalog.toml_literal(default_usage)}\n"
            f"[seat.planner]\nprofile_dir = {catalog.toml_literal(planner_profile)}\n")
    got = resolve(text, available=only("usage"), seat="planner",
                  typed={"usage_state_home": str(typed_usage)})
    assert got.values["profile_dir"] == str(planner_profile)
    assert got.sources["profile_dir"] == presets.PRESET
    assert got.values["usage_state_home"] == str(typed_usage)
    assert got.sources["usage_state_home"] == presets.TYPED


def test_a_profile_root_is_refused_for_a_harness_without_a_profile_variable(tmp_path):
    with pytest.raises(NeedsModule) as caught:
        resolve(typed={"harness": "muse", "profile_dir": str(tmp_path / "profiles" / "muse")})
    assert caught.value.row == "profile_dir" and "muse" in caught.value.problem


def test_defaults_for_another_harness_are_left_out():
    got = resolve('[defaults]\nsandbox = "read-only"\nmodel = "opus"\n')
    assert "sandbox" not in got.values and got.values["model"] == "opus"


def test_a_muse_clashing_defaults_config_is_left_out_only_for_muse():
    text = ('[defaults]\nconfig = '
            '["sandbox_workspace_write.network_access=true"]\n')

    codex = resolve(text, typed={"harness": "codex"})
    assert codex.values["config"] == ["sandbox_workspace_write.network_access=true"]
    assert codex.sources["config"] == presets.DEFAULTS
    assert codex.warnings == ()

    claude = resolve(text, typed={"harness": "claude"})
    assert "config" not in claude.values
    assert claude.warnings == ()

    muse = resolve(text, typed={"harness": "muse"})
    assert muse.values["config"] == []
    assert muse.sources["config"] == presets.LEFT_OUT
    assert muse.warnings == (
        "config is left out: the config key sandbox_workspace_write.network_access "
        "sets what the posture row disable_sandbox sets, where the posture check can't "
        "see it; leave sandbox_workspace_write.network_access out; where disable_sandbox "
        "is taken (muse or muse exec), set it with --disable-sandbox instead, so the "
        "posture check sees it",
    )

    [warning] = problems(text)
    assert (warning.where, warning.key, warning.code, warning.level) == (
        "defaults", "config", "owned", presets.WARNING)
    assert "a Muse Code launch with no preset leaves config out" in warning.problem


@pytest.mark.parametrize("harness", ["muse", "grok"])
def test_a_plain_preset_keeping_skills_is_refused_at_check(harness):
    [problem] = problems(f'[seat.r]\nharness = "{harness}"\nskills = ["commit"]\n')
    assert (problem.where, problem.key, problem.code, problem.level) == (
        "seat.r", "skills", "not-carried", presets.ERROR)
    assert problem.problem.startswith(f"{harness} launches take no skills")


def test_a_defaults_skills_warns_of_each_plain_harness_it_refuses():
    found = problems('[defaults]\nskills = ["commit"]\n[seat.c]\nharness = "claude"\n')
    assert {(p.where, p.key, p.code, p.level) for p in found} == {
        ("defaults", "skills", "not-carried", presets.WARNING)}
    plain_ones = [h for h in catalog.HARNESSES if catalog.plain(h)]
    refusing = plain_ones
    assert len(found) == len(refusing)
    for harness in refusing:
        name = harness_table.display_name(harness)
        [line] = [p for p in found if f"every {name} launch " in p.problem]
        assert line.problem.startswith(
            f"every {name} launch is refused unless its seat or project preset sets "
            f"skills = []: {harness} launches take no skills")
        assert line.hint.endswith(
            f"set skills = [] on each {harness} seat or project preset with moxi launcher "
            "presets set KIND NAME skills='[]' or in the file (the page can't set an empty "
            "list)")


@pytest.mark.parametrize("kind", ["seat", "project"])
def test_a_plain_preset_that_takes_skills_from_defaults_is_warned_at_its_table(kind):
    text = ('[defaults]\nskills = ["commit"]\n'
            f'[{kind}.g]\nharness = "grok"\n'
            f'[{kind}.kept]\nharness = "grok"\nskills = []\n'
            f'[{kind}.c]\nharness = "claude"\n')
    found = [p for p in problems(text) if p.where != "defaults"]
    assert [(p.where, p.key, p.code, p.level) for p in found] == [
        (f"{kind}.g", "skills", "not-carried", presets.WARNING)]
    assert found[0].problem.startswith(
        f"a launch of this {kind} preset that sets no skills of its own is refused, as "
        "it takes skills from [defaults]: grok launches take no skills")
    assert found[0].hint == (
        f"set skills = [] here with moxi launcher presets set {kind} g skills='[]' or in "
        "the file (the page can't set an empty list), or take skills out of [defaults]")
    [saved] = [p for p in presets.check_preset(
        presets.read(write(text)).get(kind, "g"),
        defaults={"skills": ["commit"]}, available=NONE)]
    assert (saved.where, saved.code, saved.level) == (
        f"{kind}.g", "not-carried", presets.WARNING)


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode"])
def test_a_harness_with_a_skills_control_keeps_skills(harness):
    assert problems(f'[seat.r]\nharness = "{harness}"\nskills = ["commit"]\n') == []


@pytest.mark.parametrize("item", ["approval_x=1", "contributor.enabled=false"])
def test_each_muse_only_defaults_config_fence_leaves_the_row_out(item):
    text = f'[defaults]\nconfig = ["{item}"]\n'
    assert errors(text) == []
    [warning] = problems(text)
    assert (warning.key, warning.code, warning.level) == (
        "config", "owned", presets.WARNING)
    assert item.partition("=")[0] in warning.problem
    got = resolve(text, typed={"harness": "muse"})
    assert got.sources["config"] == presets.LEFT_OUT


def test_the_harness_comes_from_typed_then_preset_then_defaults():
    text = '[defaults]\nharness = "codex"\n[seat.c]\nharness = "claude"\n'
    assert resolve(text).harness == "codex"
    assert resolve(text, seat="c").harness == "claude"
    assert resolve(text, seat="c", typed={"harness": "codex"}).harness == "codex"


def test_harness_of_reads_the_preset_before_the_flags_are_parsed():
    found = presets.read(write('[defaults]\nharness = "codex"\n'
                               '[project.p]\nharness = "claude"\n'))
    assert presets.harness_of(Request(project_preset="p"), presets=found) == "claude"
    assert presets.harness_of(Request(), presets=found) == "codex"
    assert presets.harness_of(Request(), presets=presets.read(write(""))) == "claude"


def test_lists_are_never_shared_between_launches():
    first, second = resolve(), resolve()
    first.values["tools"].append("x")
    assert second.values["tools"] == []
    assert catalog.load("claude")["tools"].default == []


def test_values_json_carries_the_mode_and_off_posture():
    got = resolve()
    record = got.values_json()
    assert record["mode"] == "interactive" and record["off_posture"] is False
    assert record["model"] == got.values["model"]


# -- the one-preset rule ------------------------------------------------------------------


def test_a_launch_names_at_most_one_preset():
    text = '[seat.s]\nmodel = "opus"\n[project.p]\ncwd = "/srv"\n'
    with pytest.raises(catalog.BadValue) as caught:
        resolve(text, seat="s", project_preset="p")
    assert caught.value.exit_code == codes.USAGE


def test_values_are_never_drawn_from_a_second_preset():
    srv = rooted("/srv")
    text = ('[seat.s]\nmodel = "opus"\n'
            f'[project.p]\ncwd = {toml_string(srv)}\neffort = "high"\nmodel = "sonnet"\n')
    got = resolve(text, seat="s")
    assert got.values["model"] == "opus"
    assert got.values["effort"] == "" and got.cwd == WORK
    assert (got.preset_kind, got.preset_name) == ("seat", "s")
    got = resolve(text, project_preset="p")
    assert got.values["model"] == "sonnet" and got.cwd == srv
    assert (got.preset_kind, got.preset_name) == ("project", "p")


def test_a_seat_and_a_project_preset_of_one_name_stay_apart():
    text = '[seat.moxi]\nmodel = "opus"\n[project.moxi]\nmodel = "sonnet"\n'
    assert resolve(text, seat="moxi").values["model"] == "opus"
    assert resolve(text, project_preset="moxi").values["model"] == "sonnet"


@pytest.mark.parametrize("request_", [{"seat": "nobody"}, {"project_preset": "nowhere"}])
def test_an_unknown_preset_is_refused(request_):
    with pytest.raises(presets.UnknownPreset) as caught:
        resolve('[seat.s]\nmodel = "opus"\n', **request_)
    assert caught.value.exit_code == codes.REFUSED
    assert "presets list" in caught.value.hint


def test_a_bad_preset_refuses_the_launch_naming_its_problem():
    with pytest.raises(presets.BadPreset) as caught:
        resolve('[seat.s]\nmodel = 3\n', seat="s")
    assert caught.value.exit_code == codes.USAGE
    assert "seat.s" in caught.value.problem and caught.value.row == "model"


def test_another_presets_problem_does_not_refuse_a_launch():
    got = resolve('[seat.good]\nmodel = "opus"\n[seat.bad]\nmodel = 3\n', seat="good")
    assert got.values["model"] == "opus"


def test_a_preset_key_of_another_harness_refuses_the_launch():
    text = '[seat.s]\nharness = "claude"\npermission_mode = "plan"\n'
    with pytest.raises(presets.BadPreset) as caught:
        resolve(text, seat="s", typed={"harness": "codex"}, off_posture=True)
    assert "not a codex row" in caught.value.problem


# -- where the session starts -------------------------------------------------------------


def test_the_latest_layer_naming_a_place_wins_whole(tmp_path):
    text = f'[defaults]\nscratch = true\n[seat.s]\ncwd = {toml_string(tmp_path)}\n'
    got = resolve(text)
    assert got.scratch and got.cwd is None and got.values["cwd"] == ""
    got = resolve(text, seat="s")
    assert not got.scratch and got.cwd == str(tmp_path)
    assert got.sources["cwd"] == presets.PRESET
    got = resolve(text, seat="s", typed={"cwd": "/typed"})
    assert got.cwd == "/typed" and got.sources["cwd"] == presets.TYPED


def test_a_typed_place_drops_the_presets_project(projects):
    got = resolve('[project.p]\nproject = "moxi"\n', available=WITH_PROJECTS,
                  project_preset="p", typed={"cwd": "/elsewhere"})
    assert got.cwd == "/elsewhere" and got.project_key is None
    assert got.values["project"] == ""


def test_two_places_in_one_preset_are_refused():
    text = f'[seat.s]\ncwd = {toml_string(rooted("/a"))}\nscratch = true\n'
    with pytest.raises(presets.BadPreset):
        resolve(text, seat="s")
    found = errors(text)
    assert [(p.where, p.code) for p in found] == [("seat.s", "two-places")]


def test_a_seat_home_path():
    got = resolve('[seat.s]\nhome = "~/work/x"\n', seat="s")
    assert got.cwd == str(Path("~/work/x").expanduser())


def test_a_seat_home_key_needs_projects():
    with pytest.raises(presets.NeedsProjects) as caught:
        resolve('[seat.s]\nhome = "moxi"\n', seat="s")
    assert caught.value.exit_code == codes.REFUSED


def test_a_seat_home_key_is_the_projects_root(projects):
    got = resolve('[seat.s]\nhome = "Moxi"\n', available=WITH_PROJECTS, seat="s")
    assert got.cwd == str(projects.roots["moxi"])
    assert got.project_key == "moxi" and got.values["project"] == "moxi"
    assert got.agents == ("planner", "builder")
    assert "projects" in got.links


def test_home_is_only_a_seats():
    found = errors('[project.p]\nhome = "/x"\n')
    assert [(p.where, p.key, p.code) for p in found] == [("project.p", "home",
                                                          "unknown-key")]


def test_a_project_preset_starts_in_its_projects_root(projects):
    got = resolve('[project.p]\nproject = "moxi"\n', available=WITH_PROJECTS,
                  project_preset="p")
    assert got.cwd == str(projects.roots["moxi"]) and got.project_key == "moxi"
    assert ("get", "moxi") in projects.calls


def test_a_typed_dir_gets_its_project_key(projects):
    inside = projects.roots["app"] / "src"
    got = resolve(available=WITH_PROJECTS, typed={"cwd": str(inside)})
    assert got.cwd == str(inside) and got.project_key == "app"
    assert projects.calls == [("for_path", str(inside))]


def test_the_callers_dir_gets_its_project_key(projects):
    got = resolve(available=WITH_PROJECTS, cwd=str(projects.roots["moxi"]))
    assert got.project_key == "moxi"
    assert resolve(available=WITH_PROJECTS, cwd="/nowhere").project_key is None


def test_without_projects_nothing_reads_it(projects):
    got = resolve(available=NONE, typed={"cwd": str(projects.roots["moxi"])})
    assert got.project_key is None and projects.calls == []


def test_a_project_key_without_projects_is_refused():
    with pytest.raises(presets.NeedsProjects):
        resolve('[project.p]\nproject = "moxi"\n', project_preset="p")


def test_an_unknown_project_key_is_refused_with_a_hint(projects):
    with pytest.raises(presets.UnknownProject) as caught:
        resolve('[project.p]\nproject = "gone"\n', available=WITH_PROJECTS,
                project_preset="p")
    assert caught.value.exit_code == codes.REFUSED
    assert caught.value.key == "gone" and "moxi projects add gone" in caught.value.hint


def test_unreadable_projects_refuse_with_reason_and_fix(projects):
    projects.fail = Unreadable("the store is corrupt", "moxi projects doctor")
    with pytest.raises(presets.ProjectsUnreadable) as caught:
        resolve('[project.p]\nproject = "moxi"\n', available=WITH_PROJECTS,
                project_preset="p")
    assert caught.value.exit_code == codes.REFUSED
    assert "corrupt" in caught.value.problem and caught.value.hint == "moxi projects doctor"


def test_projects_refusal_of_an_upgrade_keeps_its_whole_text(projects):
    # A stand-in for projects' own error for the core's refusal: a kind of its `TooNew`
    # whose reason carries the refusal's words whole.
    words = ("/s/projects.db is at schema version 3; this loose copy of Moxi knows "
             "version 4, but the store has no store owner claim. Nothing was changed.")

    class UpgradeRefused(TooNew):
        def __init__(self):
            super().__init__()
            self.reason = words
            self.fix = "set MOXI_CHECKOUT_STORE_UPGRADE=1 for this command"

    projects.fail = UpgradeRefused()
    with pytest.raises(presets.ProjectsUnreadable) as caught:
        resolve('[project.p]\nproject = "moxi"\n', available=WITH_PROJECTS,
                project_preset="p")
    assert caught.value.exit_code == codes.REFUSED
    assert words in caught.value.problem and "newer" not in caught.value.problem
    assert caught.value.hint == "set MOXI_CHECKOUT_STORE_UPGRADE=1 for this command"


def test_a_projects_store_too_new_to_read_refuses_like_an_unreadable_one(projects):
    projects.fail = TooNew()
    with pytest.raises(presets.ProjectsUnreadable) as caught:
        resolve('[project.p]\nproject = "moxi"\n', available=WITH_PROJECTS,
                project_preset="p")
    assert caught.value.exit_code == codes.REFUSED
    assert "newer" in caught.value.problem and "moxi install projects" in caught.value.hint
    found = errors('[project.p]\nproject = "moxi"\n', available=WITH_PROJECTS)
    assert [(p.code, p.exit_code) for p in found] == [("projects-unreadable",
                                                       codes.REFUSED)]


def test_busy_projects_exit_75(projects):
    projects.fail = Busy()
    with pytest.raises(presets.ProjectsBusy) as caught:
        resolve(available=WITH_PROJECTS)
    assert caught.value.exit_code == codes.TEMPFAIL


# -- the posture rule ---------------------------------------------------------------------


def test_a_preset_off_the_shipped_posture_needs_off_posture():
    text = '[seat.s]\npermission_mode = "bypassPermissions"\n'
    with pytest.raises(presets.OffPosture) as caught:
        resolve(text, seat="s")
    assert caught.value.exit_code == codes.REFUSED
    assert "'bypassPermissions'" in caught.value.problem
    assert "'default'" in caught.value.problem
    got = resolve(text, seat="s", off_posture=True)
    assert got.values["permission_mode"] == "bypassPermissions"
    assert got.off_posture and got.values_json()["off_posture"] is True


def test_the_users_default_is_the_effective_default():
    text = ('[defaults]\npermission_mode = "bypassPermissions"\n'
            '[seat.same]\npermission_mode = "bypassPermissions"\n'
            '[seat.other]\npermission_mode = "plan"\n')
    assert resolve(text).values["permission_mode"] == "bypassPermissions"
    assert resolve(text, seat="same").values["permission_mode"] == "bypassPermissions"
    with pytest.raises(presets.OffPosture) as caught:
        resolve(text, seat="other")
    assert "'bypassPermissions'" in caught.value.problem


def test_a_typed_posture_value_off_the_default_needs_off_posture():
    with pytest.raises(presets.OffPosture):
        resolve(typed={"permission_mode": "plan"})
    with pytest.raises(presets.OffPosture):
        resolve(typed={"allowed_tools": ["Bash"]})
    assert resolve(typed={"permission_mode": "default"}).values["permission_mode"] \
        == "default"


def test_codex_posture_rows():
    with pytest.raises(presets.OffPosture):
        resolve('[seat.c]\nharness = "codex"\nsandbox = "danger-full-access"\n', seat="c")
    got = resolve('[seat.c]\nharness = "codex"\nsandbox = "workspace-write"\n', seat="c")
    assert got.values["sandbox"] == "workspace-write"


def test_a_settings_file_and_a_codex_profile_need_off_posture():
    with pytest.raises(presets.OffPosture):
        resolve('[seat.s]\nsettings = "/tmp/s.json"\n', seat="s")
    got = resolve('[seat.s]\nsettings = "/tmp/s.json"\n', seat="s", off_posture=True)
    assert got.values["settings"] == "/tmp/s.json"
    with pytest.raises(presets.OffPosture):
        resolve('[seat.c]\nharness = "codex"\nprofile = "work"\n', seat="c")
    got = resolve('[seat.c]\nharness = "codex"\nprofile = "work"\n', seat="c",
                  off_posture=True)
    assert got.values["profile"] == "work"


def test_known_settings_content_keeps_a_launch_on_its_posture(tmp_path):
    given = tmp_path / "settings.json"
    given.write_text('{"apiKeyHelper": "helper"}', encoding="utf-8")
    text = f'[seat.s]\nsettings = {toml_string(given)}\n'
    assert resolve(text, seat="s").values["settings"] == str(given)
    assert resolve(typed={"settings": str(given)}).values["settings"] == str(given)
    assert problems(text) == []


def test_an_unknown_defaults_setting_names_its_source_without_a_launch_flag():
    [problem] = problems('[defaults]\nsettings = \'{"hooks": {}}\'\n')
    assert "from [defaults]" in problem.problem
    assert "--off-posture" not in problem.hint


def test_check_warns_of_a_preset_that_needs_off_posture():
    found = problems('[seat.s]\npermission_mode = "plan"\n')
    assert found == []  # a posture row's value is checked at launch, not here


# -- the start posture, identity and modes ------------------------------------------------


def test_identity_without_comms_is_ignored_with_a_warning():
    got = resolve('[seat.s]\nidentity = "planner"\nscope = "moxi"\n', seat="s")
    assert got.identity is None and got.scope is None
    assert got.values["identity"] == ""
    assert any("comms is not installed" in w for w in got.warnings)
    assert "comms" not in got.links


def test_identity_with_comms():
    got = resolve('[seat.s]\nidentity = "planner"\nscope = "moxi"\n',
                  available=only("comms"), seat="s")
    assert (got.identity, got.scope) == ("planner", "moxi") and "comms" in got.links


@pytest.mark.parametrize("given, warned", [
    ({"typed": {"director": ["boss"]}}, ["director"]),
    ({"typed": {"scope": "moxi"}}, ["scope"]),
    ({"text": '[seat.s]\ndirector = ["boss"]\nscope = "moxi"\n', "seat": "s"},
     ["director", "scope"]),
])
def test_a_director_or_scope_without_an_identity_is_ignored_with_a_warning(given,
                                                                          warned):
    got = resolve(available=only("comms"), **given)
    assert got.identity is None and "comms" not in got.links
    assert [w.split()[0] for w in got.warnings] == warned
    assert all(w.endswith("the launch has no identity, and only comms' wrapper takes it")
               for w in got.warnings)


def test_a_default_scope_without_an_identity_says_nothing():
    # Set for every launch, it is there for the seats with an identity.
    got = resolve('[defaults]\nscope = "moxi"\n', available=only("comms"))
    assert got.warnings == ()


def test_the_with_posture_needs_comms():
    with pytest.raises(presets.BadPreset):
        resolve(typed={"posture": "with:lead"})
    got = resolve(typed={"posture": "with:lead"}, available=only("comms"))
    assert got.posture == "with:lead"
    with pytest.raises(presets.BadPreset):
        resolve(typed={"posture": "later"})


def test_a_go_launch_with_nothing_to_start_on_is_refused():
    # Go with no brief is refused, since nobody directs the session.
    with pytest.raises(presets.PostureBrief) as caught:
        resolve(typed={"posture": "go"})
    assert (caught.value.code, caught.value.row) == ("posture-brief", "brief")
    assert "posture go needs a brief" in caught.value.problem
    with pytest.raises(presets.PostureBrief):
        resolve(typed={"posture": "go", "brief": "  \n"})


@pytest.mark.parametrize("first", [{"brief": "Build it."}, {"brief_file": "/w/brief.md"},
                                   {"handoff": "/w/handoff.md"}])
def test_a_go_launch_with_a_first_turn_resolves(first):
    assert resolve(typed={"posture": "go", **first}).posture == "go"


def test_a_go_launch_never_starts_on_words_passed_on():
    for tail in (["Carry on."], ["--verbose", "Carry on."], ["--verbose"]):
        with pytest.raises(presets.PostureBrief) as caught:
            resolve(typed={"posture": "go"}, extra=tail, tail=tail)
        assert caught.value.hint == (
            "give it --brief, --brief-file or --handoff, or pick another posture")


def test_a_go_launch_does_not_start_on_flags_passed_on_but_not_typed_after_the_dashes():
    # Unknown flags typed before `--`, the page's field (both reach `extra` with no
    # tail), a preset's `extra_flags` and `[defaults]`' carry no first turn.
    with pytest.raises(presets.PostureBrief) as caught:
        resolve(typed={"posture": "go"}, extra=["--add-dir", "Carry on."])
    assert "after --" not in caught.value.hint
    with pytest.raises(presets.BadPreset) as preset_refused:
        resolve('[seat.s]\nposture = "go"\nextra_flags = ["--add-dir", "/x"]\n', seat="s")
    assert preset_refused.value.code == "passed-prompt"
    with pytest.raises(presets.PostureBrief) as defaults_refused:
        resolve('[defaults]\nextra_flags = ["--append-system-prompt", "be terse"]\n',
                typed={"posture": "go"})
    assert defaults_refused.value.code == "posture-brief"


def test_a_go_launch_that_binds_an_identity_does_not_start_on_words_passed_on():
    with pytest.raises(presets.PostureBrief) as caught:
        resolve(typed={"posture": "go", "identity": "builder"}, extra=["Carry on."],
                tail=["Carry on."], available=only("comms"))
    assert "after --" not in caught.value.hint


def test_a_brief_under_with_is_refused():
    # Under with:<agent> that agent sends the first message.
    for first in ({"brief": "Build it."}, {"brief_file": "/w/brief.md"}):
        with pytest.raises(presets.PostureBrief) as caught:
            resolve(typed={"posture": "with:lead", **first}, available=only("comms"))
        assert caught.value.code == "posture-brief"
        assert caught.value.problem == ("posture with:lead takes no brief: lead sends the "
                                        "first message")
    got = resolve(typed={"posture": "with:lead"}, available=only("comms"))
    assert got.posture == "with:lead"


def test_a_handoff_under_with_is_sent_first_and_the_director_follows():
    # A typed handoff is the session's first turn under any posture; under
    # with:<agent> the director's message comes after it.
    for posture in ("with:lead", "operator", ""):
        got = resolve(typed={"posture": posture, "handoff": "/w/handoff.md"},
                      available=only("comms"))
        assert (got.posture, got.values["handoff"]) == (posture, "/w/handoff.md")


def test_a_resume_of_a_go_launch_needs_a_brief():
    # A resumed session does not wake itself either.
    with pytest.raises(presets.PostureBrief) as caught:
        presets.check_resume_brief("go", brief="  \n")
    assert (caught.value.code, caught.value.row) == ("posture-brief", "brief")
    assert caught.value.problem == ("posture go needs a brief on a resume: a resumed "
                                    "session does not wake itself either, so with no "
                                    "first turn it sits idle")
    assert caught.value.hint == "give the resume --brief or --brief-file"
    presets.check_resume_brief("go", brief="Carry on.")
    presets.check_resume_brief("go", brief_file="/w/brief.md")


def test_a_resume_takes_the_brief_as_a_launch_does_under_each_posture():
    for first in ({"brief": "Go."}, {"brief_file": "/w/brief.md"}):
        with pytest.raises(presets.PostureBrief) as caught:
            presets.check_resume_brief("with:lead", **first)
        assert caught.value.problem == ("posture with:lead takes no brief: lead sends the "
                                        "first message")
    presets.check_resume_brief("with:lead")
    for posture in ("operator", ""):
        presets.check_resume_brief(posture)
        presets.check_resume_brief(posture, brief="Read the design.")
    with pytest.raises(presets.BadValue) as caught:
        presets.check_resume_brief("go", brief="Go.", brief_file="/w/brief.md")
    assert (caught.value.row, caught.value.problem, caught.value.hint) == (
        "brief", "both brief and brief_file are given", "give one of them")


def test_a_brief_under_operator_or_no_posture_is_sent():
    # Under operator the session reads its brief and waits, as the operator ruled; with no
    # posture the brief goes as it always did. Neither needs one.
    for posture in ("operator", ""):
        assert resolve(typed={"posture": posture, "brief": "Read the design."}).posture \
            == posture
        assert resolve(typed={"posture": posture}).posture == posture


def test_a_go_posture_from_a_seat_needs_the_brief_too():
    with pytest.raises(presets.PostureBrief):
        resolve('[seat.s]\nposture = "go"\n', seat="s")
    assert resolve('[seat.s]\nposture = "go"\n', seat="s",
                   typed={"brief": "Go."}).posture == "go"


@pytest.mark.parametrize("harness, target, links, mode, turns", [
    ("claude", "terminal", (), "interactive", False),
    ("claude", "slot", ("turns",), "interactive", True),
    ("claude", "headless", (), "print", False),
    ("claude", "headless", ("turns",), "print", True),
    ("codex", "terminal", (), "interactive", False),
    ("codex", "headless", (), "exec", False),
    ("codex", "headless", ("turns",), "host", True),
    ("codex", "terminal", ("turns",), "host", True),
])
def test_the_mode(monkeypatch, harness, target, links, mode, turns):
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    assert presets.mode_of(harness, target, available=only(*links)) == (mode, turns, [])


@pytest.mark.parametrize("script, can_start, found", [
    (True, True, True), (False, True, False), (True, False, False), (True, None, False)])
def test_the_codex_host_counts_only_when_it_can_start(monkeypatch, tmp_path, script,
                                                      can_start, found):
    """The script installed and turns saying its host can start; `can_start` None is a
    turns that can't be reached at the interface the launcher calls."""
    from types import SimpleNamespace

    from moxi import paths

    from moxi_launcher import first

    host = tmp_path / presets.CODEX_HOST

    def script_of(name):
        if name == presets.CODEX_HOST and script:
            return host
        raise FileNotFoundError(name)

    monkeypatch.setattr(paths, "script", script_of)
    api = None if can_start is None else SimpleNamespace(
        codex_host_available=lambda: can_start)
    monkeypatch.setattr(first, "turns_api", lambda quiet=False: api)
    assert presets.codex_host() == (str(host) if found else None)
    assert presets._host_installed() is found
    from moxi_launcher import compose

    assert compose.host_script() == presets.codex_host()
    assert presets.mode_of("codex", "terminal", available=only("turns"))[0] == (
        "host" if found else "interactive")


def test_codex_with_turns_but_no_host_runs_without_turns(monkeypatch):
    monkeypatch.setattr(presets, "_host_installed", lambda: False)
    got = resolve(typed={"harness": "codex"}, available=only("turns"))
    assert got.mode == "interactive" and "turns" not in got.links
    assert any(presets.CODEX_HOST in w for w in got.warnings)


def headless_comms(*harnesses, cold_gap_ok=True):
    """A comms whose `HEADLESS` names `harnesses` (None: a comms older than the name), and
    whose `parse_exit` takes the grammar of comms' own and records each call."""
    calls = []

    def parse_exit(values, *, harness):
        calls.append((list(values), harness))
        for value in values:
            kind, _, rest = value.partition("=")
            if value not in ("done", "cold") and not (
                    kind in ("idle", "after") and rest[:-1].isdigit() and rest[-1:] in "smh"
                    and rest[-1:]):
                raise ValueError(f"--exit {value}: give done, cold, idle=<D> or after=<D>, "
                                 "D like 90m or 2h")
        gap = any(v.startswith(("idle=", "after=")) for v in values) and "cold" not in values
        return SimpleNamespace(cold_gap=gap)

    api = SimpleNamespace(parse_exit=parse_exit, calls=calls)
    if harnesses != (None,):
        api.HEADLESS = frozenset(harnesses)
    return api


def headless_launch(monkeypatch, comms_api, **typed):
    monkeypatch.setattr(presets, "comms_api", lambda: comms_api)
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    typed = {"harness": "codex", "target": "headless", "identity": "x", **typed}
    return resolve(typed=typed, available=only("comms", "turns", "cache"))


@pytest.mark.parametrize("harness", ["claude", "codex"])
@pytest.mark.parametrize("comms_api", [None, headless_comms(None), headless_comms()],
                         ids=["no-comms-api", "older-comms", "names-none"])
def test_a_headless_launch_with_an_identity_waits_on_comms(monkeypatch, harness, comms_api):
    monkeypatch.setattr(presets, "comms_api", lambda: comms_api)
    with pytest.raises(presets.NotYet, match="headless") as caught:
        resolve(typed={"harness": harness, "target": "headless", "identity": "x"},
                available=only("comms"))
    assert caught.value.exit_code == codes.REFUSED


def test_the_headless_refusal_lifts_only_for_a_harness_comms_names(monkeypatch):
    comms_api = headless_comms("codex")
    got = headless_launch(monkeypatch, comms_api)
    # Codex headless with an identity runs comms' wrapper, which execs turns' host.
    assert got.mode == "host" and {"turns", "comms"} <= got.links and got.identity == "x"
    with pytest.raises(presets.NotYet, match="headless"):
        headless_launch(monkeypatch, comms_api, harness="claude")
    # Claude stays print where comms names it; the host's absence refuses Codex as today.
    assert headless_launch(monkeypatch, headless_comms("claude", "codex"),
                           harness="claude").mode == "print"
    monkeypatch.setattr(presets, "_host_installed", lambda: False)
    with pytest.raises(presets.NotYet, match="Codex host"):
        resolve(typed={"harness": "codex", "target": "headless", "identity": "x"},
                available=only("comms", "turns"))


def test_a_headless_codex_launch_without_an_identity_runs_under_the_host_where_it_can(
        monkeypatch):
    monkeypatch.setattr(presets, "comms_api", lambda: headless_comms("codex"))
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    assert resolve(typed={"harness": "codex", "target": "headless"},
                   available=only("comms", "turns")).mode == "host"
    monkeypatch.setattr(presets, "_host_installed", lambda: False)
    mode, turns, warned = presets.mode_of("codex", "headless", available=only("turns"))
    assert (mode, turns) == ("exec", False)
    assert "no steer reaches its turn" in warned[0]


TOO_OLD = "it needs Codex 0.172.0 or later on Windows, and this one is 0.150.0"


def refusing(monkeypatch, *, extra=True):
    monkeypatch.setattr(presets, "codex_host_refusal", lambda: TOO_OLD)
    monkeypatch.setattr(presets, "_codex_extra_installed", lambda: extra)
    monkeypatch.setattr(presets, "_host_installed", lambda: False)
    monkeypatch.setattr(presets, "comms_api", lambda: headless_comms("codex"))


@pytest.mark.parametrize("target", ["terminal", "slot", "headless"])
def test_turns_reason_refuses_a_named_codex_launch_before_anything_starts(monkeypatch,
                                                                          target):
    refusing(monkeypatch)
    with pytest.raises(presets.NotYet) as caught:
        resolve(typed={"harness": "codex", "target": target, "identity": "x"},
                available=only("comms", "turns"))
    assert caught.value.exit_code == codes.REFUSED
    assert caught.value.problem.endswith(
        f"runs under turns' Codex host, which can't start here: {TOO_OLD}")
    assert "launch headless without an identity" in caught.value.hint


@pytest.mark.parametrize("target", ["terminal", "slot"])
def test_turns_reason_refuses_an_unnamed_codex_window_only_with_the_extra(monkeypatch,
                                                                         target):
    refusing(monkeypatch)
    with pytest.raises(presets.NotYet) as caught:
        presets.mode_of("codex", target, available=only("turns"))
    assert caught.value.exit_code == codes.REFUSED
    assert caught.value.problem == ("a Codex launch in a window runs under turns' Codex "
                                    f"host, which can't start here: {TOO_OLD}")
    assert caught.value.hint.endswith("or launch headless, which runs codex exec")
    refusing(monkeypatch, extra=False)
    mode, turns, warned = presets.mode_of("codex", target, available=only("turns"))
    assert (mode, turns) == ("interactive", False) and "codex extra" in warned[0]


def test_turns_reason_leaves_an_unnamed_headless_codex_launch_codex_exec(monkeypatch):
    refusing(monkeypatch)
    assert presets.mode_of("codex", "headless", available=only("turns")) == (
        "exec", False, [f"turns' Codex host can't start here: {TOO_OLD}. Launching codex "
                        "exec without turns, so no steer reaches its turn"])
    # Without turns the reason isn't asked, and the launch is plain as before.
    assert presets.mode_of("codex", "terminal", available=only()) == (
        "interactive", False, [])


@pytest.mark.parametrize("api, reason", [
    (None, None),
    (SimpleNamespace(), None),
    (SimpleNamespace(codex_host_refusal=lambda: None), None),
    (SimpleNamespace(codex_host_refusal=lambda: TOO_OLD), TOO_OLD),
], ids=["no-turns", "older-turns", "no-reason", "reason"])
def test_the_launcher_reads_turns_reason_only_where_turns_gives_one(monkeypatch, api,
                                                                    reason):
    from moxi_launcher import first

    monkeypatch.setattr(first, "turns_api", lambda quiet=False: api)
    assert REAL_CODEX_HOST_REFUSAL() == reason


@pytest.mark.parametrize("api, found", [
    (SimpleNamespace(codex_extra_installed=lambda: True,
                     codex_host_available=lambda: False), True),
    (SimpleNamespace(codex_extra_installed=lambda: False), False),
    (SimpleNamespace(codex_host_available=lambda: True), True),
    (None, False),
], ids=["extra", "no-extra", "older-turns", "no-turns"])
def test_the_extra_counts_whether_or_not_the_host_can_start(monkeypatch, tmp_path, api,
                                                            found):
    from moxi import paths

    from moxi_launcher import first

    monkeypatch.setattr(paths, "script", lambda name: tmp_path / name)
    monkeypatch.setattr(first, "turns_api", lambda quiet=False: api)
    assert presets._codex_extra_installed() is found


def no_unix_sockets(monkeypatch, *, older_turns: bool):
    """Python with no Unix sockets, as on Windows, beside a turns that answers its host's
    refusal with no reason, or beside one too old to answer it."""
    import socket

    from moxi_launcher import first

    monkeypatch.delattr(socket, "AF_UNIX", raising=False)
    monkeypatch.setattr(presets, "headless_without_sockets", REAL_HEADLESS_WITHOUT_SOCKETS)
    api = SimpleNamespace() if older_turns else SimpleNamespace(
        codex_host_refusal=lambda: None)
    monkeypatch.setattr(first, "turns_api", lambda quiet=False: api)


@pytest.mark.parametrize("api, sockets, held", [
    (None, True, False), (None, False, True),
    (SimpleNamespace(), True, False), (SimpleNamespace(), False, True),
    (SimpleNamespace(codex_host_refusal=lambda: None), True, False),
    (SimpleNamespace(codex_host_refusal=lambda: None), False, False),
    (SimpleNamespace(codex_host_refusal=lambda: TOO_OLD), False, False),
], ids=["no-turns-sockets", "no-turns", "older-turns-sockets", "older-turns",
        "no-reason-sockets", "no-reason", "reason"])
def test_only_an_older_turns_holds_a_headless_codex_launch_to_unix_sockets(
        monkeypatch, api, sockets, held):
    from moxi_launcher import first

    monkeypatch.setattr(first, "turns_api", lambda quiet=False: api)
    monkeypatch.setattr(presets, "unix_sockets", lambda: sockets)
    assert REAL_HEADLESS_WITHOUT_SOCKETS() is held


def test_a_headless_codex_launch_beside_an_older_turns_without_unix_sockets_is_exec(
        monkeypatch):
    """A turns with no `codex_host_refusal` runs no headless host where Python has no
    Unix sockets, so such a launch stays codex exec, in the words it always had; a
    terminal one is left as it was."""
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    no_unix_sockets(monkeypatch, older_turns=True)
    assert presets.mode_of("codex", "headless", available=only("turns")) == (
        "exec", False, [
            f"turns' Codex host ({presets.CODEX_HOST}) can't run a headless launch here, "
            "as this system has no Unix sockets for it: launching codex exec without "
            "turns, so no steer reaches its turn"])
    assert presets.mode_of("codex", "terminal", available=only("turns"))[:2] == (
        "host", True)


@pytest.mark.parametrize("target", ["terminal", "slot", "headless"])
@pytest.mark.parametrize("identity", [None, "x"])
def test_beside_a_turns_with_no_reason_codex_runs_under_the_host_without_unix_sockets(
        monkeypatch, target, identity):
    """Python with no Unix sockets, as on Windows: a terminal, a slot and a headless
    launch, with a comms name and without, each pick the host, by `mode_of` and by the
    resolver's composer."""
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    monkeypatch.setattr(presets, "comms_api", lambda: headless_comms("codex"))
    no_unix_sockets(monkeypatch, older_turns=False)
    assert presets.mode_of("codex", target, identity=identity,
                           available=only("comms", "turns")) == ("host", True, [])
    typed = {"harness": "codex", "target": target, "brief": "b"}
    if identity:
        typed["identity"] = identity
    got = resolve(typed=typed, available=only("comms", "turns"))
    assert got.mode == "host"
    assert not any("Unix sockets" in w or "codex exec" in w for w in got.warnings)


def test_the_defaults_refuse_the_policy_opt_out_by_name_with_comms_installed():
    # One line there would opt every seat out; a seat opts out on its own.
    found = errors('[defaults]\ntakes_policy_directors = true\n', available=only("comms"))
    assert [(p.where, p.key, p.code) for p in found] == [
        ("defaults", "takes_policy_directors", "per-seat")]
    assert "every seat" in found[0].problem
    assert errors('[seat.s]\nidentity = "s"\ntakes_policy_directors = false\n',
                  available=only("comms")) == []
    with pytest.raises(presets.BadPreset) as raised:
        resolve('[defaults]\ntakes_policy_directors = false\n', available=only("comms"))
    assert raised.value.found.code == "per-seat"


def test_a_seat_opted_out_resolves_and_records_false():
    got = resolve('[seat.s]\nidentity = "s"\ntakes_policy_directors = false\n',
                  available=only("comms"), seat="s")
    assert got.values["takes_policy_directors"] is False
    assert resolve("", available=only("comms")).values["takes_policy_directors"] is True


def test_comms_has_policy_probes_for_the_call():
    assert presets.comms_has_policy(SimpleNamespace(policy_directors=lambda: ())) is True
    assert presets.comms_has_policy(SimpleNamespace()) is False
    assert presets.comms_has_policy(None) is False


@pytest.mark.parametrize("value, want", [
    (None, frozenset()), ("codex", frozenset()), (3, frozenset()),
    (["codex"], frozenset({"codex"})), (frozenset({"claude", "codex"}),
                                        frozenset({"claude", "codex"}))])
def test_comms_headless_reads_comms_list_with_a_type_guard(value, want):
    api = SimpleNamespace() if value is None else SimpleNamespace(HEADLESS=value)
    assert presets.comms_headless(api) == want
    assert presets.comms_headless(None) == frozenset()


@pytest.mark.parametrize("value, codex, opencode", [
    (frozenset({"codex", "opencode"}), True, True),
    (["opencode"], False, True),
    (None, True, False),
    ("codex", True, False),
    (3, True, False)])
def test_comms_wrapper_reads_wrappers_with_older_comms_as_codex_only(value, codex,
                                                                     opencode):
    api = SimpleNamespace() if value is None else SimpleNamespace(WRAPPERS=value)
    assert presets.comms_wrapper("codex", api) is codex
    assert presets.comms_wrapper("opencode", api) is opencode
    assert presets.comms_wrapper("claude", api) is False


def test_comms_wrapper_reads_comms_api_and_is_false_with_no_comms(monkeypatch):
    api = SimpleNamespace(WRAPPERS=frozenset({"opencode"}))
    monkeypatch.setattr(presets, "comms_api", lambda: api)
    assert presets.comms_wrapper("opencode") is True
    assert presets.comms_wrapper("codex") is False
    monkeypatch.setattr(presets, "comms_api", lambda: None)
    assert presets.comms_wrapper("codex") is False
    assert presets.comms_wrapper("opencode") is False


def test_the_exit_rule_is_checked_with_comms_parser(monkeypatch):
    comms_api = headless_comms("codex")
    got = headless_launch(monkeypatch, comms_api, headless_exit=["idle=90m", "cold"])
    assert got.values["headless_exit"] == ["idle=90m", "cold"]
    assert comms_api.calls == [(["idle=90m", "cold"], "codex")]
    assert not any("cold" in w for w in got.warnings)


@pytest.mark.parametrize("rule", [["idle=90"], ["soon"], ["after=0x"]])
def test_an_exit_rule_comms_refuses_is_refused_at_resolve(monkeypatch, rule):
    with pytest.raises(catalog.BadValue) as caught:
        headless_launch(monkeypatch, headless_comms("codex"), headless_exit=rule)
    assert caught.value.exit_code == codes.USAGE and caught.value.row == "headless_exit"
    # comms' own words, naming the fix.
    assert f"--exit {rule[0]}: give done, cold" in caught.value.problem


def test_check_refuses_an_exit_rule_comms_refuses(monkeypatch, tmp_path):
    from moxi_launcher import api, slots

    monkeypatch.setattr(presets, "comms_api", lambda: headless_comms("codex"))
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    monkeypatch.setattr(slots, "links", lambda name: name in ("comms", "turns"))
    (refused,) = api.check(api.LaunchRequest(
        typed={"harness": "codex", "target": "headless", "identity": "x", "brief": "b",
               "headless_exit": ["idle=90"]}, cwd=str(tmp_path)))
    assert isinstance(refused, catalog.BadValue) and refused.row == "headless_exit"


def test_no_exit_rule_asks_comms_nothing_and_leaves_its_default(monkeypatch):
    comms_api = headless_comms("codex")
    got = headless_launch(monkeypatch, comms_api)
    assert got.values["headless_exit"] == [] and comms_api.calls == []


@pytest.mark.parametrize("rule, gap", [
    (["idle=90m"], True), (["after=2h"], True), (["done", "after=2h"], True),
    (["idle=90m", "cold"], False), (["done"], False), (["cold"], False)])
def test_idle_or_after_without_cold_warns_of_the_cold_gap(monkeypatch, rule, gap):
    got = headless_launch(monkeypatch, headless_comms("codex"), headless_exit=rule)
    assert (presets.COLD_GAP in got.warnings) is gap


@pytest.mark.parametrize("typed", [
    {"target": "terminal"}, {"identity": ""}, {"target": "slot"}],
    ids=["terminal", "no-identity", "slot"])
def test_an_exit_rule_on_any_other_launch_is_left_out_with_a_warning(monkeypatch, typed):
    comms_api = headless_comms("codex")
    got = headless_launch(monkeypatch, comms_api, headless_exit=["idle=90m"], **typed)
    assert got.values["headless_exit"] == [] and comms_api.calls == []
    assert any(w.startswith("headless_exit is ignored") for w in got.warnings)
    assert presets.COLD_GAP not in got.warnings


def test_an_exit_rule_from_defaults_is_left_out_without_a_warning(monkeypatch):
    monkeypatch.setattr(presets, "comms_api", lambda: headless_comms("codex"))
    got = resolve('[defaults]\nheadless_exit = ["cold"]\n',
                  typed={"harness": "codex"}, available=only("comms"))
    assert got.values["headless_exit"] == []
    assert not any("headless_exit" in w for w in got.warnings)


def test_the_exit_rule_needs_comms(monkeypatch):
    monkeypatch.setattr(presets, "comms_api", lambda: None)
    with pytest.raises(NeedsModule):
        resolve(typed={"harness": "codex", "target": "headless",
                       "headless_exit": ["cold"]}, available=only("turns"))


@pytest.mark.parametrize("row, value", [("recycle_on_expiry", "clear"),
                                        ("recycle_on_expiry", "compact")])
def test_the_cache_timer_rows_are_left_out_of_a_headless_launch_with_an_identity(
        monkeypatch, row, value):
    if value == "compact":
        path = Layout("launcher").config_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("[compaction]\nenabled = true\n", encoding="utf-8")
    got = headless_launch(monkeypatch, headless_comms("claude", "codex"), harness="claude",
                          brief="b", **{row: value})
    assert got.values[row] == "off"
    assert f"{row} {value} is left out: a headless session with an identity ends by its " \
           "exit rule" in " ".join(got.warnings)
    # Without the identity the row stays.
    plain = headless_launch(monkeypatch, headless_comms("claude", "codex"),
                            harness="claude", identity="", brief="b", **{row: value})
    assert plain.values[row] == value


@pytest.mark.parametrize("value", ["on", "off"])
def test_a_headless_launch_with_an_identity_keeps_its_keep_warm(monkeypatch, value):
    """Its nudges start the exit rule's idle count again, as any turn does, so the
    session ends by its rule once they stop: the row is kept, with no warning."""
    got = headless_launch(monkeypatch, headless_comms("claude", "codex"), harness="claude",
                          brief="b", keep_warm=value)
    assert got.values["keep_warm"] == value
    assert not any("keep_warm" in w for w in got.warnings)


# -- keep_warm: a launch setting, off unless set ------------------------------------------

WARM = only("turns", "cache", "slots")


@pytest.fixture
def warm_rows(monkeypatch):
    monkeypatch.setattr(catalog, "slots_here", lambda: True)


@pytest.mark.parametrize("target", ["terminal", "slot", "headless"])
def test_a_launch_that_sets_no_keep_warm_holds_it_off(warm_rows, target):
    got = resolve(typed={"target": target, "brief": "b"}, available=WARM)
    assert got.values["keep_warm"] == "off"
    assert not any("keep_warm" in w for w in got.warnings)


@pytest.mark.parametrize("setting", ["off", "on"])
@pytest.mark.parametrize("where", ["typed", "preset", "preset-slot", "defaults",
                                   "defaults-headless"])
def test_keep_warm_from_any_layer_launches_as_given(warm_rows, setting, where):
    """`off` as well as `on`, typed, in a preset or from `[defaults]`, on any target: no
    refusal, no warning, and the value kept."""
    line = f'keep_warm = "{setting}"\n'
    text, request_ = {
        "typed": ("", {"typed": {"keep_warm": setting}}),
        "preset": ("[seat.s]\n" + line, {"seat": "s"}),
        "preset-slot": ('[seat.s]\ntarget = "slot"\n' + line, {"seat": "s"}),
        "defaults": ("[defaults]\n" + line, {}),
        "defaults-headless": ("[defaults]\n" + line,
                              {"typed": {"target": "headless", "brief": "b"}}),
    }[where]
    got = resolve(text, available=WARM, **request_)
    assert got.values["keep_warm"] == setting
    assert not any("keep_warm" in w for w in got.warnings)


def test_presets_check_takes_keep_warm_off_and_on_on_any_seat(warm_rows):
    text = ('[seat.s]\nkeep_warm = "off"\n'
            '[seat.h]\ntarget = "headless"\nkeep_warm = "off"\n'
            '[seat.o]\nkeep_warm = "on"\n')
    assert not [p for p in errors(text, WARM) if p.key == "keep_warm"]


def test_keep_warm_is_left_alone_on_a_codex_launch_and_where_it_is_not_offered(
        warm_rows, monkeypatch):
    """A cache that names Codex in neither of its lists offers no row on Codex."""
    monkeypatch.setattr(catalog, "cache_timed", lambda: ("claude", "opencode"))
    assert "keep_warm" not in resolve(typed={"harness": "codex"}, available=WARM).values
    assert "keep_warm" not in resolve(available=only("turns")).values


@pytest.fixture
def timed_hosts(warm_rows, monkeypatch):
    """cache times Codex too, and turns' Codex and OpenCode hosts can start here."""
    monkeypatch.setattr(catalog, "cache_timed", lambda: ("claude", "opencode", "codex"))
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    monkeypatch.setattr(presets, "_opencode_host_installed", lambda: True)
    monkeypatch.setattr(presets, "unix_sockets", lambda: True)


@pytest.mark.parametrize("harness", ["codex", "opencode"])
@pytest.mark.parametrize("target", ["terminal", "slot"])
@pytest.mark.parametrize("row, value", [("keep_warm", "on"), ("recycle_on_expiry", "clear")])
def test_a_cache_row_from_defaults_is_left_out_of_a_launch_with_a_window(
        timed_hosts, harness, target, row, value):
    """`[defaults]` serves every launch: a value there that the composer would refuse
    goes back to off, with one warning, and the launch goes on."""
    got = resolve(f'[defaults]\n{row} = "{value}"\n',
                  typed={"harness": harness, "target": target}, available=WARM)
    assert got.mode == "host"
    assert got.values[row] == "off" and got.sources[row] == presets.LEFT_OUT
    left = [w for w in got.warnings if w.startswith(f"{row} {value} is left out: ")]
    assert len(left) == 1 and "with a window can't take" in left[0]
    assert "half-typed prompt" in left[0]


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_a_cache_row_from_defaults_stays_on_a_headless_host_launch(timed_hosts, harness):
    got = resolve('[defaults]\nkeep_warm = "on"\nrecycle_on_expiry = "clear"\n',
                  typed={"harness": harness, "target": "headless", "brief": "b"},
                  available=WARM)
    assert got.mode == "host"
    assert got.values["keep_warm"] == "on" and got.values["recycle_on_expiry"] == "clear"
    assert not any("is left out" in w for w in got.warnings)


@pytest.mark.parametrize("harness", ["codex", "opencode"])
@pytest.mark.parametrize("where", ["typed", "preset"])
def test_a_cache_row_chosen_for_a_windowed_launch_is_kept_for_the_composer_to_refuse(
        timed_hosts, harness, where):
    text, request_ = {
        "typed": ("", {"typed": {"harness": harness, "keep_warm": "on"}}),
        "preset": (f'[seat.s]\nharness = "{harness}"\nkeep_warm = "on"\n',
                   {"seat": "s"}),
    }[where]
    got = resolve(text, available=WARM, **request_)
    assert got.values["keep_warm"] == "on"
    assert not any("keep_warm" in w for w in got.warnings)


def test_a_codex_cache_row_from_defaults_is_left_out_outside_the_host(timed_hosts,
                                                                      monkeypatch):
    monkeypatch.setattr(presets, "_host_installed", lambda: False)
    got = resolve('[defaults]\nkeep_warm = "on"\n',
                  typed={"harness": "codex", "target": "headless", "brief": "b"},
                  available=WARM)
    assert got.mode == "exec" and got.values["keep_warm"] == "off"
    assert any(w.startswith("keep_warm on is left out: a Codex launch in exec mode")
               for w in got.warnings)


def test_a_codex_cache_row_from_defaults_is_left_out_where_python_has_no_unix_sockets(
        timed_hosts, monkeypatch):
    monkeypatch.setattr(presets, "unix_sockets", lambda: False)
    monkeypatch.setattr(presets, "comms_api", lambda: headless_comms("claude", "codex"))
    named = resolve('[defaults]\nkeep_warm = "on"\n',
                    typed={"harness": "codex", "target": "headless", "identity": "x",
                           "brief": "b"}, available=only("comms", "turns", "cache"))
    assert named.mode == "host" and named.values["keep_warm"] == "off"
    assert any("over Unix sockets, which Python has none of here" in w
               for w in named.warnings)


# -- the cache-timer rows on the acp target ------------------------------------------------

ACP_HOST = "/env/bin/moxi-turns-acp-host"


@pytest.fixture
def acp_hosts(timed_hosts, monkeypatch):
    """turns' ACP host and a profile for each harness but Claude and Antigravity, and
    compaction on, so `recycle_on_expiry = "compact"` is offered."""
    monkeypatch.setattr(presets, "acp_profile", lambda harness: None if harness in (
        "claude", "antigravity") else SimpleNamespace(name=harness))
    monkeypatch.setattr(presets, "acp_host", lambda: ACP_HOST)
    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[compaction]\nenabled = true\n", encoding="utf-8")


def acp_problem(harness, row):
    return (f"{harness}'s ACP launch can't take {row}: turns' ACP host doesn't tell cache "
            "where the session is kept, so nothing would keep it warm or recycle it")


def compose_acp(got):
    from moxi_launcher import compose
    from moxi_launcher.compose import Context

    return compose.compose(dict(got.values), Context(
        request_id="r1", actor="ann", runs_dir="/runs", acp_host=ACP_HOST, windows=False))


ACP_ROWS = [("keep_warm", "on"), ("recycle_on_expiry", "clear"),
            ("recycle_on_expiry", "compact")]


@pytest.mark.parametrize("harness", ["codex", "opencode"])
@pytest.mark.parametrize("row, value", ACP_ROWS)
@pytest.mark.parametrize("where", ["typed", "preset"])
def test_a_cache_row_chosen_for_an_acp_launch_is_kept_for_the_composer_to_refuse(
        acp_hosts, harness, row, value, where):
    from moxi_launcher.compose import acp

    text, request_ = {
        "typed": ("", {"typed": {"harness": harness, "target": "acp", row: value}}),
        "preset": (f'[seat.s]\nharness = "{harness}"\ntarget = "acp"\n{row} = "{value}"\n',
                   {"seat": "s"}),
    }[where]
    got = resolve(text, available=WARM, **request_)
    assert got.mode == "acp" and got.values[row] == value
    assert not any(row in w for w in got.warnings)
    with pytest.raises(acp.NotCarried) as caught:
        compose_acp(got)
    assert (caught.value.code, caught.value.row) == ("not-carried", row)
    assert caught.value.problem == acp_problem(harness, row)
    assert caught.value.hint == f"leave {row} out, or launch with another target"


@pytest.mark.parametrize("harness", ["codex", "opencode"])
@pytest.mark.parametrize("row, value", ACP_ROWS)
def test_a_cache_row_from_defaults_is_left_out_of_an_acp_launch(acp_hosts, harness, row,
                                                               value):
    got = resolve(f'[defaults]\n{row} = "{value}"\n',
                  typed={"harness": harness, "target": "acp"}, available=WARM)
    assert got.mode == "acp"
    assert got.values[row] == "off" and got.sources[row] == presets.LEFT_OUT
    assert [w for w in got.warnings if row in w] == [
        f"{row} {value} is left out: {acp_problem(harness, row)}"]
    composed = compose_acp(got)
    assert "keep warm:" not in composed.instructions_file.text
    assert common.KEEP_WARM_ENV not in composed.env
    assert common.RECYCLE_ON_EXPIRY_ENV not in composed.env


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_both_cache_rows_from_defaults_give_an_acp_launch_two_warnings(acp_hosts, harness):
    got = resolve('[defaults]\nkeep_warm = "on"\nrecycle_on_expiry = "compact"\n',
                  typed={"harness": harness, "target": "acp"}, available=WARM)
    assert [w for w in got.warnings if " is left out: " in w] == [
        f"keep_warm on is left out: {acp_problem(harness, 'keep_warm')}",
        f"recycle_on_expiry compact is left out: "
        f"{acp_problem(harness, 'recycle_on_expiry')}"]
    assert got.values["keep_warm"] == got.values["recycle_on_expiry"] == "off"
    assert "keep warm:" not in compose_acp(got).instructions_file.text


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_a_cache_row_typed_over_defaults_is_refused_on_acp_and_off_launches_quietly(
        acp_hosts, harness):
    from moxi_launcher.compose import acp

    text = '[defaults]\nkeep_warm = "on"\n'
    over = resolve(text, typed={"harness": harness, "target": "acp",
                                "recycle_on_expiry": "clear"}, available=WARM)
    assert over.values["keep_warm"] == "off"
    with pytest.raises(acp.NotCarried) as caught:
        compose_acp(over)
    assert caught.value.row == "recycle_on_expiry"
    typed_on = resolve('[defaults]\nkeep_warm = "off"\n',
                       typed={"harness": harness, "target": "acp", "keep_warm": "on"},
                       available=WARM)
    with pytest.raises(acp.NotCarried):
        compose_acp(typed_on)
    off = resolve(text, typed={"harness": harness, "target": "acp", "keep_warm": "off"},
                  available=WARM)
    assert off.values["keep_warm"] == "off"
    assert not any("keep_warm" in w for w in off.warnings)
    assert "keep warm:" not in compose_acp(off).instructions_file.text


def test_codex_on_acp_where_cache_does_not_time_it_offers_no_cache_row(acp_hosts,
                                                                       monkeypatch):
    monkeypatch.setattr(catalog, "cache_timed", lambda: ("claude", "opencode"))
    with pytest.raises(NeedsModule) as caught:
        resolve(typed={"harness": "codex", "target": "acp", "keep_warm": "on"},
                available=WARM)
    assert caught.value.code == "needs-module"
    got = resolve('[defaults]\nkeep_warm = "on"\n',
                  typed={"harness": "codex", "target": "acp"}, available=WARM)
    assert "keep_warm" not in got.values
    assert not any("keep_warm" in w for w in got.warnings)


@pytest.mark.parametrize("harness", ["copilot", "muse", "grok", "antigravity"])
def test_a_harness_that_offers_no_keep_warm_refuses_it_typed_on_acp(acp_hosts, harness):
    with pytest.raises(NeedsModule) as caught:
        resolve(typed={"harness": harness, "target": "acp", "keep_warm": "on"},
                available=WARM)
    assert caught.value.code == "needs-module"


@pytest.mark.parametrize("harness", ["copilot", "muse", "grok"])
def test_a_harness_that_offers_no_keep_warm_drops_it_from_defaults_on_acp(acp_hosts,
                                                                         harness):
    got = resolve('[defaults]\nkeep_warm = "on"\n',
                  typed={"harness": harness, "target": "acp"}, available=WARM)
    assert got.mode == "acp" and "keep_warm" not in got.values
    assert not any("keep_warm" in w for w in got.warnings)


def test_claude_on_acp_without_a_profile_is_still_not_yet(acp_hosts):
    with pytest.raises(presets.NotYet) as caught:
        resolve(typed={"target": "acp", "keep_warm": "on"}, available=WARM)
    assert caught.value.code == "not-yet"
    assert "no ACP profile for claude" in caught.value.problem


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_keep_warm_typed_for_another_target_resolves_for_its_hosts_composer(acp_hosts,
                                                                           harness):
    """Headless under turns' host the row is taken; with a window it is kept for the
    host composer, which refuses it with its own words."""
    for typed in ({"target": "headless", "brief": "b"}, {"target": "terminal"}):
        got = resolve(typed={"harness": harness, "keep_warm": "on", **typed},
                      available=WARM)
        assert got.mode == "host" and got.values["keep_warm"] == "on"
        assert not any("keep_warm" in w for w in got.warnings)

@pytest.mark.parametrize("target", ["terminal", "slot"])
def test_a_codex_launch_with_an_identity_runs_under_the_host(monkeypatch, target):
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    monkeypatch.setattr(presets, "comms_codex", lambda: True)
    got = resolve(typed={"harness": "codex", "target": target, "identity": "x"},
                  available=only("comms", "turns", "slots"))
    assert got.mode == "host" and {"turns", "comms"} <= got.links


def test_a_codex_launch_with_an_identity_needs_the_host(monkeypatch):
    monkeypatch.setattr(presets, "comms_codex", lambda: True)
    with pytest.raises(presets.NotYet, match="Codex host") as caught:
        resolve(typed={"harness": "codex", "identity": "x"}, available=only("comms"))
    assert caught.value.exit_code == codes.REFUSED
    monkeypatch.setattr(presets, "_host_installed", lambda: False)
    with pytest.raises(presets.NotYet, match="Codex host"):
        resolve(typed={"harness": "codex", "identity": "x"},
                available=only("comms", "turns"))


def test_a_codex_launch_with_an_identity_needs_comms_codex_wrapper(monkeypatch):
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    monkeypatch.setattr(presets, "comms_codex", lambda: False)
    with pytest.raises(presets.NotYet, match="moxi comms codex") as caught:
        resolve(typed={"harness": "codex", "identity": "x"},
                available=only("comms", "turns"))
    assert f"install {presets.needed('comms')}," in caught.value.hint


def test_needed_reads_the_extra_from_the_launchers_own_requirement():
    import tomllib

    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    extras = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"][
        "optional-dependencies"]
    for extra in ("comms", "usage", "turns"):
        (declared,) = extras[extra]
        name, _, specs = declared.partition(">")
        assert presets.needed(extra) == f"{name}>{specs}"
    # Lower bound first. A release raises the floor, so only the name and ceiling are pinned.
    assert re.fullmatch(r"moxi-comms>=[0-9.]+,<0\.4", presets.needed("comms"))
    assert presets.needed("no-such-extra") == "moxi-no-such-extra"


def test_a_codex_launch_with_an_identity_and_extra_flags_is_refused(monkeypatch):
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    monkeypatch.setattr(presets, "comms_codex", lambda: True)
    with pytest.raises(catalog.WrapperFlags) as caught:
        resolve(typed={"harness": "codex", "identity": "x"}, extra=["--no-window"],
                available=only("comms", "turns"))
    assert caught.value.exit_code == codes.REFUSED
    assert "takes no other flags" in caught.value.hint
    # Without an identity, or for Claude, the flags go on.
    assert resolve(typed={"harness": "codex"}, extra=["--option", "x=1"],
                   available=only("turns")).values["extra_flags"] == ["--option", "x=1"]
    assert resolve(typed={"harness": "claude", "identity": "x"}, extra=["--verbose"],
                   available=only("comms")).identity == "x"


def test_comms_codex_follows_comms_interface(monkeypatch):
    monkeypatch.setattr(presets.modules, "available", lambda name: name == "comms")
    monkeypatch.setattr(presets.modules, "load", lambda name, interface=None:
                        SimpleNamespace(ok=interface == presets.COMMS_INTERFACE,
                                        api="comms-api"))
    assert presets.comms_api() == "comms-api" and presets.comms_codex()
    monkeypatch.setattr(presets.modules, "load", lambda name, interface=None:
                        SimpleNamespace(ok=False, api=None))
    assert presets.comms_api() is None and not presets.comms_codex()
    monkeypatch.setattr(presets.modules, "available", lambda name: False)
    assert not presets.comms_codex()


def test_comms_codex_resume_follows_comms_constant(monkeypatch):
    for api_, can in ((SimpleNamespace(CODEX_RESUME=True), True),
                      (SimpleNamespace(CODEX_RESUME=False), False),
                      (SimpleNamespace(), False), (None, False)):
        monkeypatch.setattr(presets, "comms_api", lambda api_=api_: api_)
        assert presets.comms_codex_resume() is can


def test_links_follow_the_values(monkeypatch):
    got = resolve(typed={"target": "slot"}, available=only("turns", "slots"))
    assert got.links == {"turns", "slots"}


# -- pass-through and typed keys ----------------------------------------------------------


def test_a_presets_extra_flags_are_refused_when_they_spell_an_owned_row():
    with pytest.raises(presets.BadPreset) as caught:
        resolve('[seat.s]\nextra_flags = ["--session-id", "x"]\n', seat="s")
    assert caught.value.exit_code == codes.REFUSED


def test_a_presets_extra_flags_pass_through():
    got = resolve('[seat.s]\nextra_flags = ["--verbose"]\n', seat="s")
    assert got.values["extra_flags"] == ["--verbose"]


def test_a_preset_save_refuses_prompt_words_without_changing_the_file():
    before = '[seat.s]\nharness = "claude"\n'
    write(before)
    with pytest.raises(presets.Unsaved) as caught:
        presets.save("seat", "s", {"extra_flags": ["build it"]})
    assert caught.value.code == "passed-prompt"
    assert caught.value.row == "extra_flags"
    assert "preset seat.s" in caught.value.problem
    assert presets.path().read_text(encoding="utf-8") == before


def test_a_typed_row_this_install_does_not_offer_is_refused():
    with pytest.raises(catalog.NeedsModule):
        resolve(typed={"slot": "3"})
    with pytest.raises(catalog.BadValue):
        resolve(typed={"nonsense": 1})


# -- presets check ------------------------------------------------------------------------


def test_a_good_file_checks_clean(tmp_path):
    instructions = tmp_path / "planner.md"
    instructions.write_text("Plan the work.\n", encoding="utf-8")
    text = (f'[defaults]\npermission_mode = "bypassPermissions"\nsandbox = "read-only"\n'
            f'[seat.planner]\nharness = "claude"\nmodel = "opus"\n'
            f'instructions_file = {toml_string(instructions)}\nposture = "operator"\ntarget = "slot"\n'
            f'[project.moxi]\ncwd = {toml_string(tmp_path)}\nharness = "codex"\n'
            f'sandbox = "workspace-write"\n')
    assert problems(text, available=only("slots")) == []


@pytest.mark.parametrize("text, where, key, code", [
    ('[defaults]\nnope = 1\n', "defaults", "nope", "unknown-key"),
    ('[defaults]\nsession_id = "x"\n', "defaults", "session_id", "owned"),
    ('[defaults]\nmodel = 1\n', "defaults", "model", "bad-value"),
    ('[seat.s]\nnope = 1\n', "seat.s", "nope", "unknown-key"),
    ('[seat.s]\nmodel = ["x"]\n', "seat.s", "model", "bad-value"),
    ('[seat.s]\neffort = "huge"\n', "seat.s", "effort", "bad-value"),
    ('[seat.s]\ntarget = "moon"\n', "seat.s", "target", "bad-value"),
    ('[seat.s]\nharness = "vim"\n', "seat.s", "harness", "bad-value"),
    ('[seat.s]\nsession_id = "x"\n', "seat.s", "session_id", "owned"),
    ('[seat.s]\nslot = "1"\n', "seat.s", "slot", "needs-module"),
    ('[seat.s]\ndirector = ["a"]\n', "seat.s", "director", "needs-module"),
    ('[seat.s]\ntakes_policy_directors = false\n', "seat.s", "takes_policy_directors",
     "needs-module"),
    ('[defaults]\ntakes_policy_directors = false\n', "defaults",
     "takes_policy_directors", "per-seat"),
    ('[seat.s]\ninstructions_file = "rel/x.md"\n', "seat.s", "instructions_file",
     "bad-value"),
    (f'[seat.s]\ninstructions = "a"\ninstructions_file = {X_MD}\n', "seat.s",
     "instructions", "two-instructions"),
    (f'[seat.s]\nbrief = "a"\nbrief_file = {X_MD}\n', "seat.s", "brief", "two-brief"),
    ('[seat.s]\nposture = "with:lead"\n', "seat.s", "posture", "needs-module"),
    ('[seat.s]\nposture = "eventually"\n', "seat.s", "posture", "bad-value"),
    ('[seat.s]\nextra_flags = ["--permission-mode", "plan"]\n', "seat.s",
     "extra_flags", "owned"),
    ('[seat.c]\nharness = "codex"\npermission_mode = "plan"\n', "seat.c",
     "permission_mode", "unknown-key"),
    # What every launch would refuse at compose: a posture set by a passed-on flag or a
    # config override, in a preset or in the defaults every launch takes.
    ('[seat.c]\nharness = "codex"\nconfig = ["sandbox_mode=danger-full-access"]\n',
     "seat.c", "config", "owned"),
    ('[seat.c]\nharness = "codex"\nconfig = ["x=1", "approval_policy=never"]\n',
     "seat.c", "config", "owned"),
    ('[seat.c]\nharness = "codex"\nextra_flags = ["--yolo"]\n', "seat.c",
     "extra_flags", "owned"),
    ('[seat.s]\nextra_flags = ["--dangerously-skip-permissions"]\n', "seat.s",
     "extra_flags", "owned"),
    ('[defaults]\nconfig = ["sandbox_mode=read-only"]\n', "defaults", "config", "owned"),
    # Muse's config row is fenced as its passed-on -c is: posture keys and held keys.
    ('[seat.m]\nharness = "muse"\nconfig = ["permissions.x=1"]\n', "seat.m", "config",
     "owned"),
    ('[seat.m]\nharness = "muse"\nconfig = ["contributor_mode=false"]\n', "seat.m",
     "config", "owned"),
    ('[seat."a b"]\nmodel = "opus"\n', "seat.a b", None, "bad-name"),
    ('[seat.s]\nhome = ""\n', "seat.s", "home", "bad-value"),
    ('[seat.s]\nhome = "./rel"\n', "seat.s", "home", "bad-value"),
    ('[seat.s]\nproject = "moxi"\n', "seat.s", "project", "needs-module"),
    (f'[seat.s]\ninstructions_file = {toml_string(rooted("/no/such/file.md"))}\n', "seat.s",
     "instructions_file", "unreadable"),
])
def test_check_refusals(text, where, key, code):
    found = errors(text)
    assert [(p.where, p.key, p.code) for p in found] == [(where, key, code)]
    assert all(str(p).startswith("error: ") for p in found)


def test_an_empty_default_harness_reads_as_the_shipped_one_in_check_and_resolve():
    text = '[defaults]\nharness = ""\n[seat.s]\nmodel = "opus"\n'
    assert errors(text) == []
    assert resolve(text, seat="s").harness == "claude"


def test_check_returns_every_problem_in_file_order():
    found = errors('[defaults]\nnope = 1\n[seat.a]\nmodel = 1\n[seat.b]\neffort = "x"\n'
                   '[project.p]\ntarget = "x"\n')
    assert [p.where for p in found] == ["defaults", "seat.a", "seat.b", "project.p"]


def test_check_a_project_key(projects):
    assert errors('[project.p]\nproject = "moxi"\n', available=WITH_PROJECTS) == []
    found = errors('[project.p]\nproject = "gone"\n[seat.s]\nhome = "gone"\n',
                   available=WITH_PROJECTS)
    assert [(p.where, p.key, p.code) for p in found] == [("seat.s", "home", "no-project"),
                                                         ("project.p", "project",
                                                          "no-project")]
    projects.fail = Busy()
    found = errors('[project.p]\nproject = "moxi"\n', available=WITH_PROJECTS)
    assert [(p.code, p.exit_code) for p in found] == [("busy", codes.TEMPFAIL)]


def test_check_the_identity_warns_without_comms():
    found = problems('[seat.s]\nidentity = "planner"\n')
    assert [(p.key, p.level) for p in found] == [("identity", presets.WARNING)]
    assert problems('[seat.s]\nidentity = "planner"\n', available=only("comms")) == []


@pytest.fixture
def claude_home(tmp_path):
    home = tmp_path / "claude-home"
    (home / "agents").mkdir(parents=True)
    (home / "agents" / "reviewer.md").write_text("---\nname: code-reviewer\n---\nReview.\n",
                                                 encoding="utf-8")
    return {**os.environ, "CLAUDE_CONFIG_DIR": str(home)}


def test_check_an_agent_role_among_the_harnesss_role_files(claude_home, tmp_path):
    project = tmp_path / "proj"
    (project / ".claude" / "agents").mkdir(parents=True)
    (project / ".claude" / "agents" / "local.md").write_text("x", encoding="utf-8")
    text = ('[seat.a]\nagent = "reviewer"\n[seat.b]\nagent = "code-reviewer"\n'
            f'[seat.c]\nagent = "local"\ncwd = {toml_string(project)}\n'
            '[seat.d]\nagent = "local"\n[seat.e]\nagent = "nobody"\n')
    found = errors(text, env=claude_home)
    assert [(p.where, p.code) for p in found] == [("seat.d", "no-role"),
                                                  ("seat.e", "no-role")]


def test_check_and_save_validate_agent_roles_against_the_presets_profile_dir(
        claude_home, tmp_path):
    alternate = tmp_path / "alternate-profile"
    (alternate / "agents").mkdir(parents=True)
    (alternate / "agents" / "alternate-only.md").write_text("Alternate.\n", encoding="utf-8")
    text = (f'[seat.ok]\nprofile_dir = {catalog.toml_literal(alternate)}\n'
            'agent = "alternate-only"\n'
            f'[seat.caller_only]\nprofile_dir = {catalog.toml_literal(alternate)}\n'
            'agent = "reviewer"\n')
    found = errors(text, env=claude_home)
    assert [(p.where, p.key, p.code) for p in found] == [
        ("seat.caller_only", "agent", "no-role")]

    saved = presets.save("seat", "saved_alt",
                         {"profile_dir": str(alternate), "agent": "alternate-only"},
                         env=claude_home, available=NONE)
    assert saved.is_new and saved.preset.values["agent"] == "alternate-only"
    with pytest.raises(presets.Unsaved) as caught:
        presets.save("seat", "saved_caller_only",
                     {"profile_dir": str(alternate), "agent": "reviewer"},
                     env=claude_home, available=NONE)
    assert caught.value.code == "no-role"


def test_check_and_save_validate_agent_roles_against_defaults_profile_dir(
        claude_home, tmp_path):
    alternate = tmp_path / "defaults-profile"
    (alternate / "agents").mkdir(parents=True)
    (alternate / "agents" / "alternate-only.md").write_text("Alternate.\n", encoding="utf-8")
    text = (f'[defaults]\nprofile_dir = {catalog.toml_literal(alternate)}\n'
            '[seat.inherited]\nagent = "alternate-only"\n'
            '[seat.caller_only]\nagent = "reviewer"\n'
            '[seat.cleared]\nprofile_dir = ""\nagent = "reviewer"\n')
    found = errors(text, env=claude_home)
    assert [(p.where, p.key, p.code) for p in found] == [
        ("seat.caller_only", "agent", "no-role")]

    file = presets.path(claude_home)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(f'[defaults]\nprofile_dir = {catalog.toml_literal(alternate)}\n',
                    encoding="utf-8")
    saved = presets.save("seat", "saved_inherited", {"agent": "alternate-only"},
                         env=claude_home, available=NONE)
    assert saved.is_new and saved.preset.values["agent"] == "alternate-only"
    with pytest.raises(presets.Unsaved) as caught:
        presets.save("seat", "saved_caller_only", {"agent": "reviewer"},
                     env=claude_home, available=NONE)
    assert caught.value.code == "no-role"


def test_account_pins_are_checked_once_the_core_lists_the_harness(tmp_path):
    main = tmp_path / "accounts" / "main"
    backup = tmp_path / "accounts" / "backup"
    config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": str(main)},
        {"id": "backup", "harness": "claude", "name": "Backup",
         "home": str(backup), "default": True},
    ], by="test")
    text = (
        f'[seat.same]\naccount = "main"\nprofile_dir = {toml_string(main)}\n'
        f'[seat.different]\naccount = "main"\nprofile_dir = {toml_string(backup)}\n'
        '[seat.unknown]\naccount = "missing"\n')
    found = errors(text)
    assert [(problem.where, problem.code) for problem in found] == [
        ("seat.different", "account-conflict"),
        ("seat.unknown", "account-conflict"),
    ]
    assert "backup" in found[0].problem and "main" in found[0].problem
    assert "missing" in found[1].problem


def test_a_defaults_account_is_checked_even_without_a_preset(tmp_path):
    home = tmp_path / "accounts" / "main"
    config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": str(home)},
    ], by="test")
    found = errors('[defaults]\naccount = "missing"\n')
    assert [(problem.where, problem.key, problem.code) for problem in found] == [
        ("defaults", "account", "account-conflict")]


def test_pre_list_account_and_profile_pins_keep_loading(tmp_path):
    profile = tmp_path / "outside" / "profile"
    assert errors(
        f'[seat.old]\naccount = "legacy"\nprofile_dir = {toml_string(profile)}\n') == []


def test_roles_reads_the_core_harness_tables_dir(tmp_path):
    from moxi import config

    agents_dir = tmp_path / "my-agents"
    agents_dir.mkdir()
    (agents_dir / "lead.md").write_text("x", encoding="utf-8")
    config.set_value("moxi", "harnesses",
               [{"name": "claude", "skills": "", "agents": str(agents_dir)},
                {"name": "codex", "skills": "", "agents": ""}], by="test")
    assert presets.roles("claude") == {"lead"}


def test_the_codex_start_ceiling_is_the_launchers_half_of_turns_share():
    # turns splits 9000 characters of Codex start context evenly between the modules
    # that answer there, and comms answers there too.
    assert presets.CODEX_START_CEILING == 4500


def test_check_warns_when_a_codex_seat_passes_the_start_ceiling(tmp_path):
    long = tmp_path / "long.md"
    long.write_text("x" * presets.CODEX_START_CEILING, encoding="utf-8")
    text = (f'[seat.c]\nharness = "codex"\ninstructions_file = {toml_string(long)}\n'
            f'[seat.claude]\ninstructions_file = {toml_string(long)}\n'
            '[seat.short]\nharness = "codex"\ninstructions = "Be brief."\n')
    found = problems(text)
    assert [(p.where, p.code, p.level) for p in found] == [("seat.c", "too-long",
                                                            presets.WARNING)]


def test_check_reads_the_file_in_place():
    write('[seat.s]\nmodel = 1\n')
    assert [p.key for p in presets.check()] == ["model"]


def test_problems_render_as_json():
    found = errors('[seat.s]\nmodel = 1\n')
    assert found[0].as_json() == {"where": "seat.s", "key": "model",
                                  "problem": found[0].problem, "hint": found[0].hint,
                                  "code": "bad-value", "level": "error"}


# -- the project listing ------------------------------------------------------------------


def test_a_projects_agents_with_their_seats(projects):
    found = presets.read(write('[seat.plan]\nidentity = "planner"\n'
                               '[seat.plan2]\nidentity = "planner@moxi"\n'
                               '[seat.other]\nidentity = "someone"\n'
                               '[seat.homed]\nhome = "moxi"\n'))
    key, agents = presets.project_agents("MOXI", presets=found, available=WITH_PROJECTS)
    assert key == "moxi"
    assert [a.as_json() for a in agents] == [
        {"agent": "planner", "seats": ["plan", "plan2"]},
        {"agent": "builder", "seats": []},
    ]


def test_the_project_listing_needs_projects():
    with pytest.raises(presets.NeedsProjects):
        presets.project_agents("moxi", presets=presets.read(write("")), available=NONE)


def test_the_project_listing_refuses_an_unknown_key(projects):
    with pytest.raises(presets.UnknownProject):
        presets.project_agents("gone", presets=presets.read(write("")),
                               available=WITH_PROJECTS)


# -- a text given inline or from a file ------------------------------------------------------


def test_a_typed_inline_text_replaces_a_presets_file_and_the_other_way_round():
    got = resolve(f'[seat.s]\ninstructions_file = {toml_string(SEAT_MD)}\n', seat="s",
                  typed={"instructions": "typed"})
    assert got.values["instructions"] == "typed" and got.values["instructions_file"] == ""
    assert got.sources["instructions_file"] == presets.SHIPPED
    got = resolve('[seat.s]\ninstructions = "seat"\n', seat="s",
                  typed={"instructions_file": "/typed.md"})
    assert got.values["instructions_file"] == "/typed.md" and got.values["instructions"] == ""
    got = resolve('[defaults]\nbrief = "default"\n[seat.s]\n'
                  f'brief_file = {toml_string(rooted("/b.md"))}\n',
                  seat="s")
    assert got.values["brief_file"] == rooted("/b.md") and got.values["brief"] == ""
    # A later layer that gives neither leaves an earlier one's alone.
    got = resolve(f'[seat.s]\ninstructions_file = {toml_string(SEAT_MD)}\n', seat="s",
                  typed={"model": "opus"})
    assert got.values["instructions_file"] == SEAT_MD


@pytest.mark.parametrize("typed", [{"brief": "b", "brief_file": "/b.md"},
                                   {"instructions": "i", "instructions_file": "/i.md"}])
def test_a_text_given_both_ways_at_once_is_refused(typed):
    with pytest.raises(catalog.BadValue) as raised:
        resolve(typed=typed)
    inline = next(iter(typed))
    assert raised.value.row == inline
    assert raised.value.problem == f"both {inline} and {inline}_file are given"


# -- the layered values -------------------------------------------------------------------

#: A presets file of many shapes: a place and a text in `[defaults]`, a seat with each
#: kind of place, both spellings of a text, a Codex seat, and a project key.
LAYERED = f"""\
[defaults]
model = "sonnet"
cwd = {toml_string(SRV_DEFAULT)}
brief = "the default brief"

[seat.plain]
effort = "high"

[seat.home]
home = "~/work/x"
instructions_file = {toml_string(SEAT_MD)}

[seat.scratchy]
scratch = true
brief_file = {toml_string(rooted("/b.md"))}

[seat.coder]
harness = "codex"
approval = "never"
sandbox = "workspace-write"

[project.moxi]
project = "moxi"
extra_flags = ["--verbose"]

[project.there]
cwd = {toml_string(rooted("/srv/there"))}
instructions = "inline"
"""

#: The place rows offered without notes, as every test here runs.
PLACE_ROWS = ("cwd", "project", "scratch")


def laid_or_refused(call):
    try:
        return call(), None
    except catalog.Refused as exc:
        return None, exc


@pytest.mark.parametrize("harness", [None, "claude", "codex"])
@pytest.mark.parametrize("preset", [{}, {"seat": "plain"}, {"seat": "home"},
                                    {"seat": "scratchy"}, {"seat": "coder"},
                                    {"project_preset": "moxi"},
                                    {"project_preset": "there"}])
def test_layered_gives_resolves_values_and_sources_with_nothing_typed(projects, preset,
                                                                      harness):
    found = presets.read(write(LAYERED))
    laid, refused = laid_or_refused(lambda: presets.layered(
        Request(**preset), harness=harness, presets=found, available=WITH_PROJECTS))
    typed = {"harness": harness} if harness else {}
    got, also = laid_or_refused(lambda: presets.resolve(
        Request(**preset, typed=typed, off_posture=True, cwd="/work"), presets=found,
        available=WITH_PROJECTS))
    if refused is not None or also is not None:
        assert type(refused) is type(also) and refused.problem == also.problem
        return
    assert laid.harness == got.harness and set(laid.values) == set(got.values)
    for name in laid.values:
        if name in PLACE_ROWS or (harness and name == "harness"):
            continue
        assert (laid.values[name], laid.sources[name]) == (got.values[name],
                                                           got.sources[name]), name
    asked = {"harness"} if harness else set()
    assert laid.chosen - asked == got.chosen - asked
    # The place rows show the latest layer's place whole; the others are at their default.
    for name in PLACE_ROWS:
        if name in laid.place:
            assert laid.values[name] == laid.place[name]
            assert laid.sources[name] == got.sources[name] == laid.place_source
        else:
            assert laid.values[name] == catalog.launcher()[name].default
            assert laid.sources[name] == presets.SHIPPED


def test_layered_shows_a_place_whole_and_one_spelling_per_text():
    found = presets.read(write(LAYERED))
    laid = presets.layered(Request(seat="scratchy"), presets=found, available=NONE)
    assert laid.place == {"scratch": True} and laid.place_source == presets.PRESET
    assert (laid.values["cwd"], laid.sources["cwd"]) == ("", presets.SHIPPED)
    assert (laid.values["brief_file"], laid.sources["brief_file"]) == (rooted("/b.md"),
                                                                       presets.PRESET)
    assert (laid.values["brief"], laid.sources["brief"]) == ("", presets.SHIPPED)
    laid = presets.layered(Request(seat="home"), presets=found, available=NONE)
    assert laid.place == {"home": "~/work/x"}
    assert all(laid.sources[name] == presets.SHIPPED for name in PLACE_ROWS)
    laid = presets.layered(Request(seat="plain"), presets=found, available=NONE)
    assert laid.place == {"cwd": SRV_DEFAULT} and laid.place_source == "defaults"
    assert laid.values["brief"] == "the default brief"


def test_layered_for_another_harness_keeps_the_layers_harness_row():
    found = presets.read(write('[seat.c]\nharness = "codex"\nmodel = "o3"\n'))
    laid = presets.layered(Request(seat="c"), harness="claude", presets=found,
                           available=NONE)
    assert laid.harness == "claude" and "sandbox" not in laid.values
    assert (laid.values["harness"], laid.sources["harness"]) == ("codex", presets.PRESET)
    assert laid.values["model"] == "o3"


# -- rows left out --------------------------------------------------------------------------


def test_a_left_out_row_holds_its_shipped_default_and_is_not_chosen():
    text = '[defaults]\nmodel = "sonnet"\n[seat.s]\neffort = "high"\nnative_name = "n"\n'
    got = resolve(text, seat="s", left_out=("effort", "model"))
    assert (got.values["effort"], got.sources["effort"]) == ("", presets.LEFT_OUT)
    assert (got.values["model"], got.sources["model"]) == ("", presets.LEFT_OUT)
    assert got.chosen == {"native_name"}
    laid = presets.layered(Request(seat="s", left_out=("effort",)),
                           presets=presets.read(write(text)), available=NONE)
    assert laid.sources["effort"] == presets.LEFT_OUT and "effort" not in laid.chosen
    assert laid.preset.values == {"native_name": "n"}


def test_leaving_out_extra_flags_removes_the_presets():
    text = '[seat.s]\nextra_flags = ["--verbose"]\n'
    assert resolve(text, seat="s").values["extra_flags"] == ["--verbose"]
    got = resolve(text, seat="s", left_out=("extra_flags",))
    assert got.values["extra_flags"] == [] and "extra_flags" not in got.chosen


def test_a_left_out_posture_row_that_defaults_set_needs_off_posture():
    text = ('[defaults]\npermission_mode = "bypassPermissions"\n'
            '[seat.s]\npermission_mode = "bypassPermissions"\n')
    with pytest.raises(presets.OffPosture) as caught:
        resolve(text, seat="s", left_out=("permission_mode",))
    assert caught.value.source == presets.LEFT_OUT
    assert caught.value.problem == ("permission_mode 'default' (left out) is off your "
                                    "default 'bypassPermissions'")
    got = resolve(text, seat="s", left_out=("permission_mode",), off_posture=True)
    assert got.values["permission_mode"] == "default"
    # A posture row only the preset sets goes back to the shipped default: no box needed.
    got = resolve('[seat.s]\npermission_mode = "plan"\n', seat="s",
                  left_out=("permission_mode",))
    assert got.values["permission_mode"] == "default"


def test_the_place_rule_sees_a_left_out_place_gone(projects):
    text = f'[defaults]\ncwd = {toml_string(SRV_DEFAULT)}\n[seat.s]\nproject = "moxi"\n'
    got = resolve(text, available=WITH_PROJECTS, seat="s", left_out=("project",))
    assert got.cwd == SRV_DEFAULT and got.project_key is None
    assert got.sources["cwd"] == "defaults"
    # Leaving out the only place falls to the caller's directory on the command line.
    got = resolve(text, available=WITH_PROJECTS, seat="s", left_out=("project", "cwd"))
    assert got.cwd == WORK and got.sources["cwd"] == presets.LEFT_OUT


def test_a_seat_with_scratch_left_out_launches_in_the_typed_cwd():
    text = '[seat.s]\nscratch = true\n'
    got = resolve(text, seat="s", typed={"cwd": "/typed"}, left_out=("scratch",))
    assert got.cwd == "/typed" and not got.scratch
    laid = presets.layered(Request(seat="s", left_out=("scratch",)),
                           presets=presets.read(write(text)), available=NONE)
    assert laid.place == {} and laid.sources["scratch"] == presets.LEFT_OUT


def test_the_one_spelling_rule_sees_a_left_out_spelling_gone():
    text = '[defaults]\nbrief = "the default"\n[seat.s]\nbrief_file = "/b.md"\n'
    got = resolve(text, seat="s", left_out=("brief_file",))
    assert got.values["brief"] == "the default" and got.sources["brief"] == "defaults"
    assert got.sources["brief_file"] == presets.LEFT_OUT
    got = resolve(text, seat="s", typed={"brief": "typed"}, left_out=("brief_file",))
    assert got.sources["brief_file"] == presets.LEFT_OUT


@pytest.mark.parametrize("left_out, typed, row", [
    (("nonsense",), {}, "nonsense"),
    (("home",), {}, "home"),
    (("harness",), {}, "harness"),
    (("model",), {"model": "opus"}, "model"),
    (("extra_flags",), {"extra_flags": ["--verbose"]}, "extra_flags"),
])
def test_a_left_out_name_no_harness_has_harness_or_one_also_given_is_refused(left_out, typed,
                                                                              row):
    with pytest.raises(catalog.BadValue) as caught:
        resolve(typed=typed, left_out=left_out)
    assert caught.value.code == "bad-value" and caught.value.row == row
    assert caught.value.exit_code == codes.USAGE
    assert row in caught.value.problem


def test_a_row_of_another_harness_may_be_left_out():
    got = resolve(left_out=("sandbox", "approval"))
    assert got.harness == "claude" and "sandbox" not in got.values


def test_a_codex_seats_approval_left_out_launches_under_claude():
    text = '[seat.c]\nharness = "codex"\napproval = "never"\n'
    with pytest.raises(presets.BadPreset, match="approval is not a claude row"):
        resolve(text, seat="c", typed={"harness": "claude"})
    got = resolve(text, seat="c", typed={"harness": "claude"}, left_out=("approval",))
    assert got.harness == "claude" and "approval" not in got.values


def test_leaving_out_the_harness_is_refused_since_a_launch_needs_one():
    found = presets.read(write('[defaults]\nharness = "codex"\n[seat.c]\nharness = "codex"\n'))
    request = Request(seat="c", left_out=("harness",), cwd="/work")
    assert presets.harness_of(request, presets=found) == "codex"
    for lay in (presets.resolve, presets.layered):
        with pytest.raises(catalog.BadValue) as caught:
            lay(request, presets=found, available=NONE)
        assert caught.value.row == "harness" and "a launch needs one" in caught.value.problem


def test_a_word_enum_left_out_ends_a_seats_recycling(recyclable):
    available = SLOTTED
    text = '[seat.s]\ntarget = "slot"\nrecycle_at_limit = "relaunch"\n'
    assert resolve(text, available, seat="s").values["recycle_at_limit"] == "relaunch"
    got = resolve(text, available, seat="s", left_out=("recycle_at_limit",))
    assert got.values["recycle_at_limit"] == "off"
    assert got.sources["recycle_at_limit"] == presets.LEFT_OUT
    assert "recycle_at_limit" not in got.chosen


# -- a scratch launch can't recycle itself --------------------------------------------------

RECYCLES = only("turns", "usage")


def test_a_preset_that_sets_scratch_and_relaunch_is_flagged():
    found = errors('[seat.scratchy]\nscratch = true\nrecycle_at_limit = "relaunch"\n',
                   RECYCLES)
    assert [(p.where, p.key, p.code) for p in found] == [
        ("seat.scratchy", "recycle_at_limit", "scratch-recycle")]
    assert found[0].problem == "a scratch launch can't recycle itself"
    assert found[0].hint == "set recycle_at_limit off, or launch in a directory"


def test_a_defaults_relaunch_is_not_flagged_on_a_scratch():
    # `[defaults]` reaches every launch, so its relaunch holds off on a scratch one.
    for text in ('[defaults]\nscratch = true\nrecycle_at_limit = "relaunch"\n',
                 '[defaults]\nrecycle_at_limit = "relaunch"\n[seat.s]\nscratch = true\n',
                 '[defaults]\nscratch = true\nrecycle_at_limit = "relaunch"\n'
                 '[seat.s]\nposture = "go"\n'):
        assert "scratch-recycle" not in {p.code for p in problems(text, RECYCLES)}


def test_a_preset_place_replaces_the_defaults_scratch_in_the_check():
    text = ('[defaults]\nscratch = true\n'
            '[seat.s]\ncwd = "/work"\nrecycle_at_limit = "relaunch"\n')
    assert "scratch-recycle" not in {p.code for p in problems(text, RECYCLES)}


def test_a_preset_meeting_the_defaults_in_the_pair_is_flagged():
    text = '[defaults]\nscratch = true\n[seat.s]\nrecycle_at_limit = "relaunch"\n'
    assert [(p.where, p.code) for p in errors(text, RECYCLES)] == [
        ("seat.s", "scratch-recycle")]


@pytest.mark.parametrize("text", [
    '[seat.s]\nscratch = true\nrecycle_at_limit = "compact"\n',
    '[seat.s]\nrecycle_at_limit = "relaunch"\n',
    '[defaults]\nrecycle_at_limit = "relaunch"\n[seat.s]\nscratch = false\n'])
def test_compact_on_a_scratch_and_relaunch_elsewhere_are_not_flagged(text):
    assert "scratch-recycle" not in {p.code for p in problems(text, RECYCLES)}


def test_resolve_refuses_a_scratch_set_to_relaunch():
    with pytest.raises(catalog.ScratchRecycle) as caught:
        resolve('[seat.s]\nscratch = true\n', RECYCLES, seat="s",
                typed={"recycle_at_limit": "relaunch"})
    assert caught.value.code == "scratch-recycle" and caught.value.exit_code == 3


def test_resolve_refuses_a_scratch_whose_preset_sets_relaunch():
    for text in ('[seat.s]\nscratch = true\nrecycle_at_limit = "relaunch"\n',
                 '[defaults]\nscratch = true\n[seat.s]\nrecycle_at_limit = "relaunch"\n'):
        with pytest.raises(catalog.ScratchRecycle):
            resolve(text, RECYCLES, seat="s")


@pytest.mark.parametrize("text, asked", [
    ('[defaults]\nrecycle_at_limit = "relaunch"\n[seat.s]\nscratch = true\n',
     {"seat": "s"}),
    ('[defaults]\nrecycle_at_limit = "relaunch"\n', {"typed": {"scratch": True}}),
    ('[defaults]\nscratch = true\nrecycle_at_limit = "relaunch"\n', {})])
def test_a_defaults_relaunch_holds_off_on_a_scratch_with_a_warning(text, asked):
    got = resolve(text, RECYCLES, **asked)
    assert got.scratch and got.values["recycle_at_limit"] == "off"
    assert got.sources["recycle_at_limit"] == presets.LEFT_OUT
    # Not a slot, so the first item that fails is the target, ahead of the scratch folder.
    assert presets.RELAUNCH_LEFT_OUT.format(
        problem="runs in its terminal, and only a slot launch is relaunched"
    ) in got.warnings
    assert "recycle_at_limit" not in got.chosen


def test_a_defaults_relaunch_on_a_scratch_slot_names_the_scratch(recyclable):
    got = resolve('[defaults]\nrecycle_at_limit = "relaunch"\n', SLOTTED,
                  typed={"scratch": True, **IN_SLOT})
    assert got.scratch and got.values["recycle_at_limit"] == "off"
    assert got.sources["recycle_at_limit"] == presets.LEFT_OUT
    assert presets.RELAUNCH_LEFT_OUT.format(
        problem=f"works in a scratch folder, and {catalog.SCRATCH_RECYCLE[0]}"
    ) in got.warnings


def test_a_defaults_relaunch_stays_outside_a_scratch(recyclable):
    got = resolve('[defaults]\nrecycle_at_limit = "relaunch"\n',
                  only("turns", "usage", "slots"), typed={"target": "slot"})
    assert got.values["recycle_at_limit"] == "relaunch"
    assert not any(line.startswith("recycle_at_limit relaunch, your default")
                   for line in got.warnings)


# -- relaunch, a setting off by default, and its marks ---------------------------------------

#: turns, usage and slots installed: a slot launch here can recycle itself.
SLOTTED = only("turns", "usage", "slots")
#: A launch in a slot.
IN_SLOT = {"target": "slot"}
#: A seat in a slot that relaunches itself, warned at a mark of its own.
RELAUNCH_SEAT = '[seat.s]\ntarget = "slot"\nrecycle_at_limit = "relaunch"\nwarn_at = "2x"\n'


@pytest.fixture
def recyclable(monkeypatch):
    """slots runs here and notes is not installed, so the launcher keeps the handoffs."""
    monkeypatch.setattr(catalog, "slots_here", lambda: True)
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))


@pytest.mark.parametrize("text, asked", [
    ('[seat.s]\ntarget = "slot"\nwarn_at = "2x"\n', {"seat": "s"}),
    ("", {"typed": IN_SLOT}),
    ("", {"typed": {"target": "terminal"}}),
])
def test_recycle_at_limit_ships_off(recyclable, text, asked):
    # Nothing shipped turns relaunch on, even on a launch that could recycle itself.
    got = resolve(text, SLOTTED, **asked)
    assert got.values["recycle_at_limit"] == "off"
    assert got.sources["recycle_at_limit"] == presets.SHIPPED
    assert got.warnings == ()
    # Not told: no crossing is stamped.
    assert "MOXI_USAGE_CROSSING_AT" not in common.option_stamps(
        {**got.values, "harness": got.harness})


@pytest.mark.parametrize("text, asked, source", [
    ("", {"typed": {"recycle_at_limit": "relaunch", **IN_SLOT}}, presets.TYPED),
    (RELAUNCH_SEAT, {"seat": "s"}, presets.PRESET),
    ('[defaults]\nrecycle_at_limit = "relaunch"\n', {"typed": IN_SLOT}, presets.DEFAULTS),
])
def test_a_relaunch_set_by_a_flag_a_preset_or_defaults_holds(recyclable, text, asked,
                                                             source):
    got = resolve(text, SLOTTED, **asked)
    assert got.values["recycle_at_limit"] == "relaunch"
    assert got.sources["recycle_at_limit"] == source
    assert got.warnings == ()
    # Told at its warn_at mark.
    assert common.option_stamps({**got.values, "harness": got.harness})[
        "MOXI_USAGE_CROSSING_AT"] == "2x"


def no_notes_dir(monkeypatch):
    from moxi_launcher import handoffs

    def homeless(cwd, **kw):
        raise handoffs.NoNotesDir(cwd)

    monkeypatch.setattr(handoffs, "handoff_dir", homeless)


#: The hint of `recycle_at_limit = compact`, and of `limit_at`.
COMPACT_HINT = catalog.launcher()["recycle_at_limit"].retired_values["compact"]
LIMIT_AT_HINT = catalog.launcher()["limit_at"].retired


@pytest.mark.parametrize("text, asked, row", [
    ("", {"typed": {"recycle_at_limit": "compact"}}, "recycle_at_limit"),
    ('[seat.s]\nrecycle_at_limit = "compact"\n', {"seat": "s"}, "recycle_at_limit"),
    ("", {"typed": {"limit_at": "1x"}}, "limit_at"),
    ('[seat.s]\nlimit_at = "1x"\n', {"seat": "s"}, "limit_at"),
])
def test_a_retired_value_or_row_typed_or_in_a_preset_is_refused(recyclable, text, asked,
                                                                 row):
    with pytest.raises(catalog.Refused) as caught:
        resolve(text, SLOTTED, **asked)
    refused = caught.value
    code = refused.found.code if isinstance(refused, presets.BadPreset) else refused.code
    assert code == "retired" and refused.row == row
    assert refused.hint == (COMPACT_HINT if row == "recycle_at_limit"
                                 else LIMIT_AT_HINT)


def test_a_defaults_compact_launches_holding_off_with_its_warning(recyclable):
    from moxi_launcher import selfrecycle

    got = resolve('[defaults]\nrecycle_at_limit = "compact"\n', SLOTTED, typed=IN_SLOT)
    assert got.values["recycle_at_limit"] == "off"
    assert got.sources["recycle_at_limit"] == presets.LEFT_OUT
    assert got.warnings == (f"recycle_at_limit compact is left out: {COMPACT_HINT}",)
    found = selfrecycle.missing(harness=got.harness, target=got.target, in_slot=True,
                                cwd=got.cwd, values=got.values,
                                source=got.sources["recycle_at_limit"])
    assert found is not None and found.item == selfrecycle.OPTED_OUT
    # A preset over it wins, and the stale [defaults] line is still named.
    seat = resolve('[defaults]\nrecycle_at_limit = "compact"\n' + RELAUNCH_SEAT, SLOTTED,
                   seat="s")
    assert seat.values["recycle_at_limit"] == "relaunch"
    assert seat.sources["recycle_at_limit"] == presets.PRESET
    assert f"recycle_at_limit compact is left out: {COMPACT_HINT}" in seat.warnings


def test_a_defaults_limit_at_is_left_out_with_its_warning_and_the_launch_goes_ahead(
        recyclable):
    got = resolve('[defaults]\nlimit_at = "1x"\n' + RELAUNCH_SEAT, SLOTTED, seat="s")
    assert got.values["recycle_at_limit"] == "relaunch" and "limit_at" not in got.values
    assert got.warnings == (f"limit_at is left out: {LIMIT_AT_HINT}",)
    assert common.option_stamps({**got.values, "harness": got.harness})[
        "MOXI_USAGE_CROSSING_AT"] == "2x"


def test_a_launch_carries_the_config_files_left_out_warning(recyclable, monkeypatch):
    from moxi_launcher import settings

    from moxi.paths import Layout

    path = Layout(settings.MODULE).config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[recycle]\nlimit_wait_s = 600\n")
    got = resolve("", SLOTTED, typed=IN_SLOT)
    words = settings.schema().keys["recycle.limit_wait_s"].retired
    assert got.warnings == (f"recycle.limit_wait_s is left out: {words}",)


@pytest.mark.parametrize("text, asked, source", [
    ("", {"typed": {"recycle_at_limit": "relaunch", "warn_at": "off", **IN_SLOT}},
     presets.TYPED),
    ('[seat.s]\ntarget = "slot"\n', {"seat": "s", "typed": {"recycle_at_limit": "relaunch"}},
     presets.TYPED),
    (RELAUNCH_SEAT.replace('"2x"', '"off"'), {"seat": "s"}, presets.PRESET),
    ('[seat.s]\ntarget = "slot"\nrecycle_at_limit = "relaunch"\n', {"seat": "s"},
     presets.PRESET),
    ('[defaults]\nwarn_at = "off"\n[seat.s]\ntarget = "slot"\n'
     'recycle_at_limit = "relaunch"\n', {"seat": "s"}, presets.PRESET),
    ('[defaults]\nrecycle_at_limit = "relaunch"\nwarn_at = "off"\n', {"typed": IN_SLOT},
     presets.DEFAULTS),
    ('[defaults]\nrecycle_at_limit = "relaunch"\n[seat.s]\ntarget = "slot"\n',
     {"seat": "s"}, presets.DEFAULTS),
])
def test_a_relaunch_with_no_warn_at_mark_launches_armed_and_untold(recyclable, text, asked,
                                                                    source):
    # Typed, preset or [defaults], with warn_at off or a seat that sets none: no refusal
    # and no warning. The self arm accepts it, and no crossing is stamped, so it is never
    # told.
    from moxi_launcher import selfrecycle

    got = resolve(text, SLOTTED, **asked)
    assert got.values["recycle_at_limit"] == "relaunch"
    assert got.sources["recycle_at_limit"] == source
    assert got.values["warn_at"] in ("off", "")
    assert got.warnings == ()
    found = selfrecycle.missing(harness=got.harness, target=got.target, in_slot=True,
                                cwd=got.cwd, values=got.values, source=source)
    assert found is None
    assert "MOXI_USAGE_CROSSING_AT" not in common.option_stamps(
        {**got.values, "harness": got.harness})


def test_the_presets_check_flags_the_retired_values_and_rows(recyclable):
    found = problems('[defaults]\nrecycle_at_limit = "compact"\nlimit_at = "1x"\n'
                     '[seat.s]\nrecycle_at_limit = "compact"\n[seat.t]\nlimit_at = "2x"\n',
                     SLOTTED)
    assert [(p.where, p.key, p.code, p.level) for p in found] == [
        ("defaults", "recycle_at_limit", "retired", presets.WARNING),
        ("defaults", "limit_at", "retired", presets.WARNING),
        ("seat.s", "recycle_at_limit", "retired", presets.ERROR),
        ("seat.t", "limit_at", "retired", presets.ERROR)]
    # A preset over a [defaults] compact meets no error from the rules between rows.
    assert not errors('[defaults]\nrecycle_at_limit = "compact"\n' + RELAUNCH_SEAT,
                      SLOTTED)
    assert not errors('[defaults]\nrecycle_at_limit = "compact"\n[seat.u]\n'
                      'target = "slot"\n', SLOTTED)


def test_the_presets_check_passes_a_relaunch_with_no_warn_at(recyclable):
    seat = '[seat.s]\ntarget = "slot"\nrecycle_at_limit = "relaunch"\n'
    assert not errors(seat, SLOTTED)
    assert not errors(seat + 'warn_at = "off"\n', SLOTTED)
    assert not errors('[defaults]\nrecycle_at_limit = "relaunch"\n[seat.s]\n'
                      'target = "slot"\n', SLOTTED)


@pytest.mark.parametrize("text, asked", [
    ("", {"typed": {"recycle_at_limit": "relaunch", "harness": "codex", **IN_SLOT}}),
    ('[seat.s]\nharness = "codex"\ntarget = "slot"\nrecycle_at_limit = "relaunch"\n',
     {"seat": "s"}),
])
def test_a_relaunch_set_for_a_launch_that_cannot_act_on_it_is_kept_with_a_warning(
        recyclable, text, asked):
    # Not refused, not stamped and not armed; the warning names what it fails. A Codex
    # launch holds no warn_at, and is warned of its harness, not refused for its mark.
    got = resolve(text, SLOTTED, **asked)
    assert got.values["recycle_at_limit"] == "relaunch"
    [said] = [w for w in got.warnings if w.startswith("recycle_at_limit relaunch does")]
    assert said == ("recycle_at_limit relaunch does nothing on this launch: it is a codex "
                    "launch, and only a Claude session can be exited and relaunched; launch "
                    "the seat on Claude")


def test_a_typed_relaunch_with_no_handoff_dir_is_warned_of(recyclable, monkeypatch):
    no_notes_dir(monkeypatch)
    got = resolve("", SLOTTED, typed={"recycle_at_limit": "relaunch", **IN_SLOT})
    assert got.values["recycle_at_limit"] == "relaunch"
    assert presets.RELAUNCH_NOT_APPLIED.format(
        problem=f"has no notes directory (no notes_dir and none for {WORK}), so it has no "
                "handoffs/ to read from",
        hint="launch it with notes_dir set, or in a folder notes keeps notes for",
    ) in got.warnings


def test_a_relaunch_that_can_act_says_nothing(recyclable):
    got = resolve("", SLOTTED, typed={"recycle_at_limit": "relaunch", **IN_SLOT})
    assert got.warnings == ()


def _left_out(problem: str) -> str:
    return presets.RELAUNCH_LEFT_OUT.format(problem=problem)


@pytest.mark.parametrize("target", ["terminal", "headless", "acp"])
def test_a_defaults_relaunch_is_left_out_off_a_slot_with_one_line(recyclable, monkeypatch,
                                                                 target):
    # The 30% warning stays: only the relaunch, which this launch can't use, is left out.
    if target == "acp":
        monkeypatch.setattr(presets, "acp_profile", lambda _harness: object())
        monkeypatch.setattr(presets, "acp_host", lambda: "moxi-turns-acp-host")
    got = resolve('[defaults]\nrecycle_at_limit = "relaunch"\nwarn_at = "30%"\n', SLOTTED,
                  typed={"target": target})
    assert got.values["recycle_at_limit"] == "off"
    assert got.sources["recycle_at_limit"] == presets.LEFT_OUT
    assert got.values["warn_at"] == "30%" and got.sources["warn_at"] == presets.DEFAULTS
    assert _left_out(f"runs in its {target}, and only a slot launch is relaunched") in \
        got.warnings


def test_a_defaults_relaunch_is_left_out_of_a_codex_launch(recyclable):
    got = resolve('[defaults]\nrecycle_at_limit = "relaunch"\n', SLOTTED,
                  typed={"harness": "codex", **IN_SLOT})
    assert got.values["recycle_at_limit"] == "off"
    assert got.sources["recycle_at_limit"] == presets.LEFT_OUT
    assert _left_out("is a codex launch, and only a Claude session can be exited and "
                     "relaunched") in got.warnings


def test_a_seat_that_sets_relaunch_off_keeps_off(recyclable):
    got = resolve('[defaults]\nrecycle_at_limit = "relaunch"\n'
                  '[seat.s]\nrecycle_at_limit = "off"\ntarget = "slot"\n',
                  SLOTTED, seat="s")
    assert got.values["recycle_at_limit"] == "off"
    assert got.sources["recycle_at_limit"] == presets.PRESET
    assert got.warnings == ()


def test_a_harness_that_is_not_offered_the_row_says_nothing_of_a_defaults_relaunch(
        recyclable):
    # Grok's links leave turns and usage out, so the row is not on the launch.
    got = resolve('[defaults]\nrecycle_at_limit = "relaunch"\n', SLOTTED,
                  typed={"harness": "grok"})
    assert got.values.get("recycle_at_limit", "off") != "relaunch"
    assert not any("your default, is left out" in line for line in got.warnings)


def test_a_queue_run_and_a_child_leave_a_defaults_relaunch_out_and_say_nothing(
        recyclable):
    # In a slot, where the session could relaunch itself. The warning mark stays unless
    # the preset sets its own. A queue run's fork base resolves this same request.
    text = '[defaults]\nrecycle_at_limit = "relaunch"\nwarn_at = "30%"\n'
    for asked in ({"queued": True}, {"child": object()}):
        got = resolve(text, SLOTTED, typed=IN_SLOT, **asked)
        assert got.values["recycle_at_limit"] == "off"
        assert got.sources["recycle_at_limit"] == presets.LEFT_OUT
        assert got.values["warn_at"] == "30%"
        assert got.warnings == ()
    marked = resolve('[defaults]\nrecycle_at_limit = "relaunch"\n'
                     '[seat.s]\nwarn_at = "1x"\ntarget = "slot"\n',
                     SLOTTED, seat="s", queued=True)
    assert marked.values["warn_at"] == "1x"
    assert marked.sources["warn_at"] == presets.PRESET
    assert marked.values["recycle_at_limit"] == "off"
    assert marked.warnings == ()


def test_a_child_that_sets_relaunch_itself_keeps_it(recyclable):
    got = resolve("", SLOTTED, typed={**TYPED_RELAUNCH}, child=object())
    assert got.values["recycle_at_limit"] == "relaunch"
    assert got.sources["recycle_at_limit"] == presets.TYPED
    assert got.warnings == ()


def test_a_defaults_stop_is_left_out_with_the_relaunch_and_a_queue_says_nothing(
        recyclable):
    text = ('[defaults]\nrecycle_at_limit = "relaunch"\nstop_at = "2.5x"\n'
            'warn_at = "2x"\n')
    said = resolve(text, SLOTTED, typed={"target": "terminal"})
    assert said.values["recycle_at_limit"] == "off"
    assert said.values["stop_at"] == ""
    assert said.sources["stop_at"] == presets.LEFT_OUT
    assert _left_out("runs in its terminal, and only a slot launch is relaunched") in \
        said.warnings
    assert ("stop_at is left out: a stop needs a launch that can relaunch itself, and "
            "this launch runs in its terminal, and only a slot launch is relaunched"
            ) in said.warnings
    for asked in ({"queued": True}, {"child": object()}):
        quiet = resolve(text, SLOTTED, typed=IN_SLOT, **asked)
        assert quiet.values["recycle_at_limit"] == "off"
        assert quiet.values["stop_at"] == ""
        assert quiet.sources["stop_at"] == presets.LEFT_OUT
        assert quiet.warnings == ()


def test_a_stop_typed_for_a_child_whose_relaunch_was_only_the_default_is_refused(
        recyclable):
    with pytest.raises(catalog.StopMark) as caught:
        resolve('[defaults]\nrecycle_at_limit = "relaunch"\nwarn_at = "2x"\n', SLOTTED,
                typed={**IN_SLOT, "stop_at": "2.5x"}, child=object())
    assert "recycle_at_limit" in caught.value.problem
    assert caught.value.hint == ("a launch with recycle_at_limit relaunch can recycle "
                                 "itself")


def test_presets_check_is_clean_when_the_preset_leaves_relaunch_alone(recyclable):
    assert not errors('[defaults]\nrecycle_at_limit = "relaunch"\n'
                      '[seat.s]\nmodel = "opus"\n', SLOTTED)
    assert not errors('[defaults]\nrecycle_at_limit = "relaunch"\n'
                      '[project.q]\nharness = "codex"\n', SLOTTED)


def test_a_queued_runs_own_stop_stays_when_the_default_relaunch_is_left_out(recyclable):
    found = presets.read(write(
        '[defaults]\nrecycle_at_limit = "relaunch"\nwarn_at = "30%"\nstop_at = "3x"\n'
        '[seat.s]\ntarget = "slot"\n'))
    got = presets.resolve(Queued(seat="s", typed={"warn_at": "1x", "stop_at": "1.5x",
                                                  "target": "slot"},
                                 cwd=WORK, queue_stop="/queue/j/1.md", queued=True),
                          presets=found, available=SLOTTED)
    assert (got.values["warn_at"], got.values["stop_at"]) == ("1x", "1.5x")
    assert got.sources["stop_at"] == presets.TYPED
    assert got.values["recycle_at_limit"] == "off"
    assert got.sources["recycle_at_limit"] == presets.LEFT_OUT
    assert got.warnings == ()


# -- the stop mark --------------------------------------------------------------------------


#: A relaunch seat warned at 2x that stops at 2.5x.
STOP_SEAT = RELAUNCH_SEAT + 'stop_at = "2.5x"\n'
#: A typed relaunch launch in a slot, warned at 2x.
TYPED_RELAUNCH = {"recycle_at_limit": "relaunch", "warn_at": "2x", **IN_SLOT}


@pytest.mark.parametrize("text, asked, source", [
    ("", {"typed": {**TYPED_RELAUNCH, "stop_at": "2.5x"}}, presets.TYPED),
    (STOP_SEAT, {"seat": "s"}, presets.PRESET),
    ('[defaults]\nstop_at = "2.5x"\n' + RELAUNCH_SEAT, {"seat": "s"}, presets.DEFAULTS),
])
def test_a_stop_past_warn_at_on_a_launch_that_relaunches_itself_is_taken(
        recyclable, text, asked, source):
    got = resolve(text, SLOTTED, **asked)
    assert got.values["stop_at"] == "2.5x" and got.sources["stop_at"] == source
    assert got.warnings == ()
    stamped = common.option_stamps({**got.values, "harness": got.harness})
    assert stamped["MOXI_USAGE_STOP_AT"] == "2.5x"
    assert stamped["MOXI_USAGE_CROSSING_AT"] == "2x"


@pytest.mark.parametrize("text, asked", [
    ("", {"typed": {**TYPED_RELAUNCH, "warn_at": "off", "stop_at": "2.5x"}}),
    # A seat holds no warn_at unless it sets one.
    ('[seat.s]\ntarget = "slot"\nrecycle_at_limit = "relaunch"\nstop_at = "2.5x"\n',
     {"seat": "s"}),
    ('[defaults]\nstop_at = "2.5x"\nwarn_at = "off"\nrecycle_at_limit = "relaunch"\n',
     {"typed": IN_SLOT}),
])
def test_a_stop_on_a_launch_with_no_warn_at_is_told_to_set_warn_at_first(
        recyclable, text, asked):
    with pytest.raises(catalog.StopMark) as caught:
        resolve(text, SLOTTED, **asked)
    assert caught.value.code == "stop-mark" and caught.value.row == "stop_at"
    assert caught.value.hint == "set warn_at first (1x, 1.5x or 2x), then a stop_at past it"


@pytest.mark.parametrize("stop, words", [
    ("2x", "stop_at 2x is not past warn_at 2x"),
    ("1.5x", "stop_at 1.5x is not past warn_at 2x"),
    ("2.5", "stop_at cannot be '2.5'"),
    ("soon", "stop_at cannot be 'soon'"),
])
def test_a_stop_at_or_below_warn_at_or_off_the_form_is_refused(recyclable, stop, words):
    with pytest.raises(catalog.StopMark, match=words):
        resolve("", SLOTTED, typed={**TYPED_RELAUNCH, "stop_at": stop})
    with pytest.raises(catalog.StopMark, match=words):
        resolve(RELAUNCH_SEAT + f'stop_at = "{stop}"\n', SLOTTED, seat="s")


@pytest.mark.parametrize("change, problem", [
    ({"recycle_at_limit": "off"}, "has recycle_at_limit off, so it can't relaunch itself"),
    ({"target": "terminal"}, "runs in its terminal, and only a slot launch is relaunched"),
    ({"scratch": True, "recycle_at_limit": "off"},
     "has recycle_at_limit off, so it can't relaunch itself"),
])
def test_a_stop_chosen_for_a_launch_that_cannot_relaunch_itself_is_refused(
        recyclable, change, problem):
    # The stop's one way out is the self relaunch; a stop with none would leave a session
    # that can neither work nor leave.
    with pytest.raises(catalog.StopMark) as caught:
        resolve("", SLOTTED, typed={**TYPED_RELAUNCH, "stop_at": "2.5x", **change})
    assert caught.value.problem == ("stop_at needs a launch that can relaunch itself, its "
                                    f"one way out, and this launch {problem}")


@pytest.mark.parametrize("text, asked", [
    ("", {"typed": {**TYPED_RELAUNCH, "recycle_at_limit": "compact", "stop_at": "2.5x"}}),
    (RELAUNCH_SEAT.replace('"relaunch"', '"compact"') + 'stop_at = "2.5x"\n',
     {"seat": "s"}),
])
def test_a_stop_beside_a_retired_compact_meets_the_retired_refusal(recyclable, text,
                                                                   asked):
    # The retired value is refused for what it is, before the stop is looked at.
    with pytest.raises(catalog.Refused) as caught:
        resolve(text, SLOTTED, **asked)
    refused = caught.value
    code = refused.found.code if isinstance(refused, presets.BadPreset) else refused.code
    assert code == "retired" and refused.row == "recycle_at_limit"


@pytest.mark.parametrize("typed, problem", [
    (IN_SLOT, "holds recycle_at_limit off, so it can't relaunch itself"),
    ({**IN_SLOT, "scratch": True},
     "works in a scratch folder, and a scratch launch can't recycle itself"),
])
def test_a_stop_beside_a_defaults_compact_is_refused_or_left_out(recyclable, typed,
                                                                 problem):
    # A [defaults] compact holds off, source left-out, so the launch can't relaunch
    # itself: a stop chosen for it is refused naming that, one from [defaults] is left
    # out, each beside the compact's own warning.
    compact = '[defaults]\nrecycle_at_limit = "compact"\nwarn_at = "2x"\n'
    with pytest.raises(catalog.StopMark) as caught:
        resolve(compact, SLOTTED, typed={**typed, "stop_at": "2.5x"})
    assert caught.value.problem == ("stop_at needs a launch that can relaunch itself, its "
                                    f"one way out, and this launch {problem}")
    got = resolve(compact + 'stop_at = "2.5x"\n', SLOTTED, typed=typed)
    assert got.values["recycle_at_limit"] == "off" and got.values["stop_at"] == ""
    assert got.sources["stop_at"] == presets.LEFT_OUT
    assert f"recycle_at_limit compact is left out: {COMPACT_HINT}" in got.warnings
    assert ("stop_at is left out: a stop needs a launch that can relaunch itself, and this "
            f"launch {problem}") in got.warnings
    assert "MOXI_USAGE_STOP_AT" not in common.option_stamps(
        {**got.values, "harness": got.harness})


def test_a_stop_on_a_launch_with_no_handoff_dir_is_refused(recyclable, monkeypatch):
    no_notes_dir(monkeypatch)
    with pytest.raises(catalog.StopMark, match="stop_at needs a launch that can relaunch"):
        resolve("", SLOTTED, typed={**TYPED_RELAUNCH, "stop_at": "2.5x"})


def test_a_stop_chosen_for_a_codex_launch_is_refused_for_its_harness(recyclable):
    with pytest.raises(catalog.StopMark, match="is a codex launch"):
        resolve("", SLOTTED, typed={**TYPED_RELAUNCH, "harness": "codex",
                                    "stop_at": "2.5x"})


@pytest.mark.parametrize("text, asked, problem", [
    ('[defaults]\nstop_at = "2.5x"\n', {"typed": IN_SLOT},
     "has recycle_at_limit off, so it can't relaunch itself"),
    ('[defaults]\nstop_at = "2.5x"\nrecycle_at_limit = "relaunch"\n',
     {"typed": {"scratch": True, **IN_SLOT}},
     "works in a scratch folder, and a scratch launch can't recycle itself"),
    ('[defaults]\nstop_at = "2.5x"\nrecycle_at_limit = "relaunch"\n',
     {"typed": {"harness": "codex", **IN_SLOT}},
     "is a codex launch, and only a Claude session can be exited and relaunched"),
])
def test_a_defaults_stop_is_left_out_of_a_launch_that_cannot_relaunch_itself(
        recyclable, text, asked, problem):
    # [defaults] serves every launch: its stop is left out where it can't act, with a
    # warning, rather than refusing every such launch.
    got = resolve(text, SLOTTED, **asked)
    assert got.values["stop_at"] == "" and got.sources["stop_at"] == presets.LEFT_OUT
    assert ("stop_at is left out: a stop needs a launch that can relaunch itself, and this "
            f"launch {problem}") in got.warnings
    assert "MOXI_USAGE_STOP_AT" not in common.option_stamps(
        {**got.values, "harness": got.harness})


def test_the_presets_check_flags_a_stop_with_no_warn_at_or_not_past_it(recyclable):
    seat = '[seat.s]\ntarget = "slot"\nrecycle_at_limit = "relaunch"\n'
    found = errors(seat + 'stop_at = "2.5x"\n', SLOTTED)
    assert [(p.where, p.key, p.code) for p in found] == [("seat.s", "stop_at", "stop-mark")]
    found = errors(RELAUNCH_SEAT + 'stop_at = "2x"\n', SLOTTED)
    assert [(p.where, p.key, p.code) for p in found] == [("seat.s", "stop_at", "stop-mark")]
    assert not errors(STOP_SEAT, SLOTTED)
    assert not errors('[defaults]\nwarn_at = "2x"\n' + seat + 'stop_at = "2.5x"\n', SLOTTED)
    # A project preset keeps the shipped 2x.
    assert not errors('[project.p]\ntarget = "slot"\nrecycle_at_limit = "relaunch"\n'
                      'stop_at = "2.5x"\n', SLOTTED)


def stop_warnings(text, available=SLOTTED):
    return [(p.where, p.key, p.code, p.problem, p.hint)
            for p in problems(text, available) if p.level == presets.WARNING]


@pytest.mark.parametrize("text, problem", [
    ('[seat.s]\ntarget = "slot"\nwarn_at = "2x"\nstop_at = "2.5x"\n',
     "has recycle_at_limit off, so it can't relaunch itself"),
    ('[defaults]\nrecycle_at_limit = "compact"\n[seat.s]\ntarget = "slot"\n'
     'warn_at = "2x"\nstop_at = "2.5x"\n',
     "holds recycle_at_limit off, so it can't relaunch itself"),
    ('[defaults]\nrecycle_at_limit = "compact"\n[seat.s]\ntarget = "slot"\n'
     'warn_at = "2x"\nscratch = true\nstop_at = "2.5x"\n',
     "works in a scratch folder, and a scratch launch can't recycle itself"),
    ('[seat.s]\nharness = "codex"\n' + RELAUNCH_SEAT.removeprefix("[seat.s]\n")
     + 'stop_at = "2.5x"\n',
     "is a codex launch, and only a Claude session can be exited and relaunched"),
    ('[defaults]\nrecycle_at_limit = "relaunch"\n[seat.s]\ntarget = "slot"\n'
     'warn_at = "2x"\nscratch = true\nstop_at = "2.5x"\n',
     "works in a scratch folder, and a scratch launch can't recycle itself"),
])
def test_the_presets_check_warns_of_a_stop_on_a_launch_that_cannot_relaunch_itself(
        recyclable, text, problem):
    # Every launch of such a preset refuses its stop_at; the check says so at the preset.
    found = [w for w in stop_warnings(text) if w[1] == "stop_at"]
    assert [w[:3] for w in found] == [("seat.s", "stop_at", "stop-mark")]
    assert found[0][3] == ("stop_at needs a launch that can relaunch itself, its one way "
                           f"out, and a launch of this preset {problem}, so each such "
                           "launch refuses it")
    assert not [p for p in errors(text, SLOTTED) if p.key == "stop_at"]


def test_the_presets_check_names_a_preset_compact_beside_a_stop_only_as_retired(
        recyclable):
    text = ('[seat.s]\ntarget = "slot"\nwarn_at = "2x"\nrecycle_at_limit = "compact"\n'
            'stop_at = "2.5x"\n')
    assert [(p.key, p.code) for p in errors(text, SLOTTED)] == [
        ("recycle_at_limit", "retired")]
    assert not [w for w in stop_warnings(text) if w[1] == "stop_at"]


@pytest.mark.parametrize("target", ['', 'target = "terminal"\n', 'target = "headless"\n'])
def test_the_presets_check_refuses_a_stop_seats_relaunch_off_a_slot(recyclable, target):
    # A relaunch off a slot is the check's error already; the stop adds no second word.
    text = f'[seat.s]\n{target}warn_at = "2x"\nrecycle_at_limit = "relaunch"\n' \
        'stop_at = "2.5x"\n'
    assert [(p.key, p.code) for p in errors(text, SLOTTED)] == [
        ("recycle_at_limit", "needs-module")]
    assert not [w for w in stop_warnings(text) if w[1] == "stop_at"]


def test_the_presets_check_refuses_a_stop_seats_relaunch_where_slots_does_not_run(
        recyclable, monkeypatch):
    monkeypatch.setattr(catalog, "slots_here", lambda: False)
    assert [(p.key, p.code) for p in errors(STOP_SEAT, SLOTTED)] == [
        ("recycle_at_limit", "needs-module")]
    assert not [w for w in stop_warnings(STOP_SEAT) if w[1] == "stop_at"]


def test_the_presets_check_leaves_the_handoff_dir_to_the_launch(recyclable, monkeypatch):
    no_notes_dir(monkeypatch)
    assert not [w for w in stop_warnings(STOP_SEAT) if w[1] == "stop_at"]
    assert not [w for w in stop_warnings(STOP_SEAT) if w[2] == "stop-mark"]


def test_the_presets_check_does_not_warn_of_a_defaults_stop(recyclable):
    # A [defaults] stop_at is left out, with a warning, at a launch that can't take it.
    text = '[defaults]\nstop_at = "2.5x"\nwarn_at = "2x"\n[seat.s]\ntarget = "slot"\n'
    assert not [w for w in stop_warnings(text) if w[1] == "stop_at"]


@pytest.mark.parametrize("text", [
    '[defaults]\nstop_at = "2.5x"\n[seat.c]\nharness = "codex"\n',
    '[defaults]\nrecycle_at_limit = "relaunch"\nstop_at = "2.5x"\ntarget = "slot"\n',
])
def test_the_presets_check_leaves_out_a_defaults_stop_as_the_launch_does(recyclable, text):
    # A Codex launch with no warn_at of its own can't relaunch itself, so it leaves a
    # [defaults] stop_at out rather than refusing it for want of a warn_at; nor does
    # the check, for a preset or for a launch with no preset.
    found = problems(text, SLOTTED)
    assert not [p for p in found if p.key == "stop_at"]
    assert not [p for p in found if p.level == presets.ERROR]
    got = resolve(text, SLOTTED, **({"seat": "c"} if "seat.c" in text
                                     else {"typed": {"harness": "codex"}}))
    assert got.values["stop_at"] == "" and got.sources["stop_at"] == presets.LEFT_OUT


# -- what a launch with no preset meets from [defaults] -----------------------------------

def _bare(text: str, available) -> list[tuple]:
    return [(p.where, p.key, p.level, p.problem, p.hint) for p in problems(text, available)
            if p.where == "defaults"]


def test_check_says_nothing_of_a_defaults_relaunch_where_slots_run(monkeypatch):
    monkeypatch.setattr(catalog, "slots_here", lambda: True)
    found = _bare('[defaults]\nrecycle_at_limit = "relaunch"\n',
                  only("turns", "usage", "slots"))
    assert found == []
    # A seat that launches in a slot meets no refusal either.
    assert not errors('[defaults]\nrecycle_at_limit = "relaunch"\n'
                      '[seat.s]\ntarget = "slot"\n', only("turns", "usage", "slots"))
    found = _bare('[defaults]\nrecycle_at_limit = "relaunch"\ntarget = "slot"\n',
                  only("turns", "usage", "slots"))
    assert found == []


def test_check_warns_once_where_no_launch_can_relaunch(monkeypatch):
    monkeypatch.setattr(catalog, "slots_here", lambda: False)
    found = _bare('[defaults]\nrecycle_at_limit = "relaunch"\n',
                  only("turns", "usage", "slots"))
    assert found == [("defaults", "recycle_at_limit", presets.WARNING,
                      presets.RELAUNCH_NOWHERE, presets.RELAUNCH_NOWHERE_HINT)]
    # The slots module absent is the same warning, and slots_here is not asked.
    monkeypatch.setattr(catalog, "slots_here",
                        lambda: (_ for _ in ()).throw(AssertionError("slots_here")))
    found = _bare('[defaults]\nrecycle_at_limit = "relaunch"\n',
                  only("turns", "usage"))
    assert found == [("defaults", "recycle_at_limit", presets.WARNING,
                      presets.RELAUNCH_NOWHERE, presets.RELAUNCH_NOWHERE_HINT)]


def test_check_says_nothing_of_defaults_a_bare_launch_takes(monkeypatch):
    monkeypatch.setattr(catalog, "slots_here", lambda: True)
    for text in ('[defaults]\npermission_mode = "plan"\n',
                 '[defaults]\nscratch = true\nrecycle_at_limit = "relaunch"\n'):
        assert _bare(text, only("turns", "usage", "slots")) == []


# -- the rows a launch takes on its target ----------------------------------------------

def _toy_acp(monkeypatch, links: str = '["slots", "projects", "comms"]'):
    """The toy plain harness with an `acp` mode whose `links` are `links`, and turns'
    ACP host and profile stood in for, so an `acp` launch of it resolves."""
    import launcher_plain_kit as kit

    meta = ('[catalog.modes.acp]\nwords = "toy acp"\ntargets = ["acp"]\n'
            f'links = {links}\n'
            '[catalog.help.acp]\ncommand = ["toy", "acp", "--help"]\nmodes = ["acp"]\n')
    monkeypatch.setattr(presets, "acp_profile", lambda _harness: object())
    monkeypatch.setattr(presets, "acp_host", lambda: "moxi-turns-acp-host")
    return kit.install(monkeypatch, meta=meta)


TOY_LINKS = only("comms", "projects", "slots", "turns")
DIRECTOR_NOT_TAKEN = ("director is not taken by toy launches",
                      "leave director out: a toy launch uses slots, projects")


def toy_resolve(text: str = "", argv=(), **request):
    """A toy launch of `argv` read by the parser, then resolved over `text`."""
    parsed = catalog.parse(["--harness", "toy", *argv], "toy", available=TOY_LINKS)
    return resolve(text, TOY_LINKS, typed=dict(parsed.values), **request)


@pytest.mark.parametrize("argv", [["--director", "d"], ["--identity", "x"]])
def test_an_acp_launch_takes_a_row_its_modes_links_take(monkeypatch, argv):
    _toy_acp(monkeypatch)
    got = toy_resolve("", ["--target", "acp", *argv])
    assert got.target == "acp" and got.mode == "acp"
    name = argv[0][2:]
    assert got.values[name] == (["d"] if name == "director" else "x")


def test_a_slot_launch_is_refused_a_row_only_acp_takes_in_todays_words(monkeypatch):
    _toy_acp(monkeypatch)
    with pytest.raises(NeedsModule) as caught:
        toy_resolve("", ["--target", "slot", "--director", "d"])
    assert (caught.value.problem, caught.value.hint) == DIRECTOR_NOT_TAKEN
    # A comms name meets the plain composer, not the resolver.
    assert toy_resolve("", ["--target", "slot", "--identity", "x"]).identity == "x"


@pytest.mark.parametrize("table", ["[seat.s]\nharness = \"toy\"\ntarget = \"{target}\"\n",
                                   "[defaults]\ntarget = \"{target}\"\n"])
def test_the_target_a_preset_or_defaults_sets_decides_the_rows(monkeypatch, table):
    _toy_acp(monkeypatch)
    seat = {"seat": "s"} if table.startswith("[seat") else {}
    got = toy_resolve(table.format(target="acp"), ["--director", "d"], **seat)
    assert got.target == "acp" and got.values["director"] == ["d"]
    with pytest.raises(NeedsModule) as caught:
        toy_resolve(table.format(target="slot"), ["--director", "d"], **seat)
    assert (caught.value.problem, caught.value.hint) == DIRECTOR_NOT_TAKEN
    # A typed target wins over the layers' either way.
    got = toy_resolve(table.format(target="slot"), ["--target", "acp", "--director", "d"],
                      **seat)
    assert got.target == "acp" and got.values["director"] == ["d"]
    with pytest.raises(NeedsModule):
        toy_resolve(table.format(target="acp"), ["--target", "slot", "--director", "d"],
                    **seat)


def test_with_no_target_anywhere_a_launch_is_a_terminal_one(monkeypatch):
    _toy_acp(monkeypatch)
    with pytest.raises(NeedsModule) as caught:
        toy_resolve("", ["--director", "d"])
    assert (caught.value.problem, caught.value.hint) == DIRECTOR_NOT_TAKEN
    # A left-out target is taken out of the layers before the target is settled.
    with pytest.raises(NeedsModule):
        toy_resolve('[defaults]\ntarget = "acp"\n', ["--director", "d"],
                    left_out=("target",))


def test_a_presets_row_is_refused_on_a_target_that_doesnt_take_it(monkeypatch):
    _toy_acp(monkeypatch)
    text = '[seat.s]\nharness = "toy"\ntarget = "acp"\ndirector = ["d"]\n'
    assert toy_resolve(text, seat="s").values["director"] == ["d"]
    with pytest.raises(presets.BadPreset) as caught:
        toy_resolve(text, ["--target", "slot"], seat="s")
    assert (caught.value.problem, caught.value.hint) == (
        f"seat.s: {DIRECTOR_NOT_TAKEN[0]}", DIRECTOR_NOT_TAKEN[1])


def _check(text: str, name: str = "s") -> list[presets.Problem]:
    found = presets.read(write(text))
    return [p for p in presets.check_preset(found.get("seat", name),
                                            defaults=found.defaults, available=TOY_LINKS)
            if p.level == presets.ERROR]


def test_presets_check_reads_a_row_on_the_target_the_preset_sets(monkeypatch):
    _toy_acp(monkeypatch)
    seat = '[seat.s]\nharness = "toy"\ndirector = ["d"]\n'
    assert _check(seat + 'target = "acp"\n') == []
    refused = _check(seat + 'target = "slot"\n')
    assert [(p.key, p.problem, p.hint) for p in refused] == [
        ("director", *DIRECTOR_NOT_TAKEN)]
    # Set on no target: some target of toy takes it, and a terminal launch is refused.
    assert _check(seat) == []
    with pytest.raises(presets.BadPreset) as caught:
        toy_resolve(seat, seat="s")
    assert caught.value.problem == f"seat.s: {DIRECTOR_NOT_TAKEN[0]}"
    # A bad target meets the refusal it meets today.
    bad = _check(seat + 'target = "nowhere"\n')
    assert [p.problem for p in bad if p.key == "target"] == [
        "target cannot be 'nowhere'"]


def test_a_save_checks_a_row_on_the_target_the_preset_sets(monkeypatch):
    _toy_acp(monkeypatch)
    write("")
    presets.save("seat", "a", {"harness": "toy", "target": "acp", "director": ["d"]},
                 available=TOY_LINKS)
    presets.save("seat", "n", {"harness": "toy", "director": ["d"]}, available=TOY_LINKS)
    with pytest.raises(presets.Unsaved) as caught:
        presets.save("seat", "b", {"harness": "toy", "target": "slot",
                                   "director": ["d"]}, available=TOY_LINKS)
    assert caught.value.problem == f"seat.b: {DIRECTOR_NOT_TAKEN[0]}"
    assert set(presets.read().seats) == {"a", "n"}


def test_layered_lays_the_rows_some_target_takes_for_a_reader_that_launches_nothing(
        monkeypatch):
    _toy_acp(monkeypatch)
    found = presets.read(write('[seat.s]\nharness = "toy"\ndirector = ["d"]\n'))
    laid = presets.layered(Request(seat="s"), presets=found, available=TOY_LINKS,
                           some_target=True)
    assert laid.values["director"] == ["d"] and laid.sources["director"] == presets.PRESET
    assert "notes_dir" not in laid.values
    with pytest.raises(presets.BadPreset):
        presets.layered(Request(seat="s"), presets=found, available=TOY_LINKS)
    # `target` lays for the one given, and the row keeps the layers' value.
    laid = presets.layered(Request(seat="s"), target="acp", presets=found,
                           available=TOY_LINKS)
    assert laid.values["director"] == ["d"] and laid.values["target"] == "terminal"
    assert presets.target_of(Request(seat="s"), presets=found) == "terminal"


def test_a_bare_launch_of_defaults_is_checked_on_the_target_they_set(monkeypatch):
    _toy_acp(monkeypatch, links='["slots", "projects", "comms", "turns", "usage"]')
    monkeypatch.setattr(catalog, "HARNESSES", ("toy",))
    monkeypatch.setattr(catalog, "slots_here", lambda: True)
    avail = only("comms", "projects", "slots", "turns", "usage")

    def relaunch_lines(table):
        return [p for p in presets.defaults_problems(table, available=avail)
                if p.key == "recycle_at_limit"]

    # On acp toy takes recycle_at_limit. A default relaunch there is left out, not refused.
    on_acp = relaunch_lines({"target": "acp", "recycle_at_limit": "relaunch"})
    assert [p.problem for p in on_acp] == []
    # On a terminal, and on a slot, a toy launch doesn't take it.
    assert relaunch_lines({"recycle_at_limit": "relaunch"}) == []
    assert relaunch_lines({"target": "slot", "recycle_at_limit": "relaunch"}) == []


# -- the warn-at mark: a named mark, a percent of the context window, or none ------------

#: Texts that name no warning mark.
BAD_MARKS = ("0%", "91%", "30", "3x", "95%")
#: The hint of a `warn_at` that names no mark.
WARN_MARK_HINT = ("set it to 1x, 1.5x or 2x, to a whole percent of the context window "
                  "from 1% to 90% such as 30%, or to off")
#: usage installed: the launch takes `warn_at`.
WITH_USAGE = only("usage")


def warn_mark_left_out(mark):
    return f"warn_at is left out: warn_at cannot be {mark!r}; {WARN_MARK_HINT}"


def refused_code(caught):
    refused = caught.value
    return refused.found.code if isinstance(refused, presets.BadPreset) else refused.code


@pytest.mark.parametrize("text, asked, source", [
    ("", {"typed": {"warn_at": "30%"}}, presets.TYPED),
    ('[seat.s]\nwarn_at = "30%"\n', {"seat": "s"}, presets.PRESET),
    ('[project.p]\nwarn_at = "30%"\n', {"project_preset": "p"}, presets.PRESET),
    ('[defaults]\nwarn_at = "30%"\n', {}, presets.DEFAULTS),
])
def test_a_percent_warn_at_resolves_from_any_layer(text, asked, source):
    got = resolve(text, WITH_USAGE, **asked)
    assert got.values["warn_at"] == "30%" and got.sources["warn_at"] == source
    assert got.warnings == () and "usage" in got.links


def test_a_launch_that_relaunches_itself_at_a_percent_is_stamped_it_twice(recyclable):
    from moxi_launcher import compose
    from moxi_launcher.compose import Context

    got = resolve("", SLOTTED, typed={**TYPED_RELAUNCH, "warn_at": "30%"})
    assert got.warnings == ()
    ctx = Context(request_id="r1", session_id="5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f",
                  actor="ann", runs_dir="/runs", windows=False)
    env = compose.compose({**got.values, "harness": got.harness}, ctx).env
    assert env["MOXI_USAGE_WARN_AT"] == "30%"
    assert common.option_stamps({**got.values, "harness": got.harness})[
        "MOXI_USAGE_CROSSING_AT"] == "30%"


@pytest.mark.parametrize("mark", BAD_MARKS)
def test_a_warn_at_that_names_no_mark_typed_or_in_a_preset_is_refused(mark):
    with pytest.raises(catalog.Refused) as caught:
        resolve("", WITH_USAGE, typed={"warn_at": mark})
    assert refused_code(caught) == "warn-mark" and caught.value.row == "warn_at"
    assert caught.value.hint == WARN_MARK_HINT
    for text, asked in ((f'[seat.s]\nwarn_at = "{mark}"\n', {"seat": "s"}),
                        (f'[project.p]\nwarn_at = "{mark}"\n', {"project_preset": "p"})):
        with pytest.raises(catalog.Refused) as caught:
            resolve(text, WITH_USAGE, **asked)
        assert refused_code(caught) == "warn-mark" and caught.value.row == "warn_at"
        found = errors(text, WITH_USAGE)
        assert [(p.where, p.key, p.code) for p in found] == [
            (text[1:text.index("]")], "warn_at", "warn-mark")]
        assert found[0].problem == f"warn_at cannot be {mark!r}"
        assert found[0].hint == WARN_MARK_HINT


@pytest.mark.parametrize("mark", BAD_MARKS)
def test_a_preset_save_refuses_a_warn_at_that_names_no_mark(mark):
    before = '[seat.s]\nmodel = "opus"\n'
    write(before)
    with pytest.raises(catalog.Refused) as caught:
        presets.save("seat", "s", {"warn_at": mark}, available=WITH_USAGE)
    assert caught.value.code == "warn-mark" and caught.value.row == "warn_at"
    assert presets.path().read_text(encoding="utf-8") == before
    presets.save("seat", "s", {"warn_at": "30%"}, available=WITH_USAGE)
    assert 'warn_at = "30%"' in presets.path().read_text(encoding="utf-8")


def test_a_bad_preset_mark_under_a_typed_one_launches():
    text = '[seat.s]\nwarn_at = "95%"\n'
    got = resolve(text, WITH_USAGE, seat="s", typed={"warn_at": "2x"})
    assert got.values["warn_at"] == "2x" and got.sources["warn_at"] == presets.TYPED
    # The check still names the preset's own value.
    assert [(p.key, p.code) for p in errors(text, WITH_USAGE)] == [("warn_at", "warn-mark")]


@pytest.mark.parametrize("mark", BAD_MARKS)
def test_a_defaults_warn_at_that_names_no_mark_is_left_out_with_a_warning(mark):
    text = f'[defaults]\nwarn_at = "{mark}"\n'
    got = resolve(text, WITH_USAGE)
    assert got.values["warn_at"] == "2x" and got.sources["warn_at"] == presets.LEFT_OUT
    assert got.warnings == (warn_mark_left_out(mark),)
    seat = text + '[seat.s]\nmodel = "opus"\n'
    for asked in ({"seat": "s"}, {"typed": {"harness": "codex"}}):
        got = resolve(seat, WITH_USAGE, **asked)
        assert got.values["warn_at"] == "" and got.sources["warn_at"] == presets.LEFT_OUT
        assert got.warnings.count(warn_mark_left_out(mark)) == 1
        assert "usage" not in got.links
    # A seat's own mark wins, and the [defaults] line is still named.
    got = resolve(text + '[seat.s]\nwarn_at = "30%"\n', WITH_USAGE, seat="s")
    assert got.values["warn_at"] == "30%" and got.sources["warn_at"] == presets.PRESET
    assert got.warnings == (warn_mark_left_out(mark),)
    # The check warns at [defaults] and finds no error, for the presets either.
    for checked in (text, seat, text + '[seat.s]\nwarn_at = "30%"\n'):
        found = problems(checked, WITH_USAGE)
        assert [(p.where, p.key, p.code, p.level) for p in found] == [
            ("defaults", "warn_at", "warn-mark", presets.WARNING)]
        assert (found[0].problem, found[0].hint) == (f"warn_at cannot be {mark!r}",
                                                     WARN_MARK_HINT)


#: A relaunch seat warned at a percent of the context window.
PERCENT_SEAT = RELAUNCH_SEAT.replace('"2x"', '"30%"')
#: The refusal of a stop after a percent warn_at.
PERCENT_STOP = ("stop_at needs a warn_at multiple before it, and warn_at 30% is a percent "
                "of the context window: which comes first isn't known before the session "
                "runs")


@pytest.mark.parametrize("text, asked", [
    ("", {"typed": {**TYPED_RELAUNCH, "warn_at": "30%", "stop_at": "2.5x"}}),
    (PERCENT_SEAT + 'stop_at = "2.5x"\n', {"seat": "s"}),
    ('[defaults]\nstop_at = "2.5x"\n' + PERCENT_SEAT, {"seat": "s"}),
])
def test_a_stop_after_a_percent_is_refused(recyclable, text, asked):
    with pytest.raises(catalog.StopMark) as caught:
        resolve(text, SLOTTED, **asked)
    assert caught.value.row == "stop_at" and caught.value.problem == PERCENT_STOP
    assert caught.value.hint == catalog.STOP_WARN_HINT
    if text:
        found = errors(text, SLOTTED)
        assert [(p.where, p.key, p.code) for p in found] == [
            ("seat.s", "stop_at", "stop-mark")]
        assert found[0].problem == PERCENT_STOP


def test_a_defaults_stop_on_a_terminal_launch_at_a_percent_is_left_out(recyclable):
    got = resolve('[defaults]\nstop_at = "2.5x"\n', SLOTTED,
                  typed={"target": "terminal", "warn_at": "30%"})
    assert got.values["warn_at"] == "30%" and got.target == "terminal"
    assert got.values["stop_at"] == "" and got.sources["stop_at"] == presets.LEFT_OUT
    assert got.warnings == ("stop_at is left out: a stop needs a launch that can relaunch "
                            "itself, and this launch has recycle_at_limit off, so it can't "
                            "relaunch itself",)


@dataclasses.dataclass(frozen=True)
class Queued(Request):
    """A queued run's request: its own marks typed, and its hand-off file."""

    queue_stop: str | None = None


def test_a_queued_runs_marks_over_a_presets_percent_are_the_queues():
    found = presets.read(write('[seat.s]\nwarn_at = "30%"\n'))
    got = presets.resolve(Queued(seat="s", typed={"warn_at": "1x", "stop_at": "1.5x"},
                                 cwd=WORK, queue_stop="/queue/j/1.md"),
                          presets=found, available=SLOTTED)
    assert (got.values["warn_at"], got.values["stop_at"]) == ("1x", "1.5x")
    assert got.sources["warn_at"] == presets.TYPED
