"""Who may steer a launched session (`steered_by`): the row, where it is set and refused,
the flags each of comms' six wrappers gets after the directors' (`--steered-by`, `--lead`),
the line a real wrapper of this repository parses, and a launch beside a comms whose
wrapper takes neither flag."""

from __future__ import annotations

import importlib
import importlib.util
import os
from types import SimpleNamespace

import pytest
from moxi.config import ConfigError

from launcher_rooted import rooted
from moxi_dev.testing import toml_string
from moxi_launcher import catalog, compose, presets, queue
from moxi_launcher.compose import Context, common
from moxi_launcher.defaults import Table

from test_presets import errors, only, resolve

#: A folder a presets file may name, as TOML: absolute on the running system.
WORK = toml_string(rooted("/work"))
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
CODEX_HOST = "/env/bin/moxi-turns-codex-host"
OPENCODE_HOST = "/env/bin/moxi-turns-opencode-host"
ACP_HOST = "/env/bin/moxi-turns-acp-host"
#: The options comms' ACP wrapper hands on, as comms' API gives them.
ACP_FLAGS = frozenset({"--add-dir", "--agent-arg", "--effort", "--keep-stricter", "--mode",
                       "--model", "--needs-guards", "--off-posture", "--resume"})
#: comms' wrappers that take the steering flags, as this repository's comms lists them.
WRAPPERS = ("acp", "claude", "codex", "opencode", "pi", "terminal")
EVERY = frozenset(WRAPPERS)

#: Each wrapper's launch with a comms name: its values and its context, composed straight
#: at the composer.
SEATS = {
    "claude": ({"harness": "claude", "cwd": "/work", "identity": "planner"},
               {"session_id": SID, "modules": frozenset({"comms"})}),
    "codex": ({"harness": "codex", "cwd": "/work", "identity": "coder"},
              {"modules": frozenset({"turns", "comms"}), "host": CODEX_HOST,
               "comms_codex": True, "brief": "b"}),
    "opencode": ({"harness": "opencode", "cwd": "/work", "target": "terminal",
                  "identity": "ann"},
                 {"modules": frozenset({"turns", "comms"}), "host": OPENCODE_HOST,
                  "comms_wrapper": True, "comms_headless": True, "brief": "hi",
                  "skills_dir": "/state/skills"}),
    "pi": ({"harness": "pi", "cwd": "/work", "identity": "worker"},
           {"session_id": SID, "modules": frozenset({"comms", "turns"})}),
    "acp": ({"harness": "claude", "cwd": "/work", "target": "acp", "identity": "agy"},
            {"modules": frozenset({"comms", "turns"}), "acp_host": ACP_HOST,
             "comms_acp": ACP_FLAGS, "brief": "go"}),
    "terminal": ({"harness": "grok", "cwd": "/work", "target": "terminal",
                  "identity": "ann-grok"},
                 {"modules": frozenset({"comms", "projects", "slots"}),
                  "comms_wrapper": True, "brief": "hi"}),
}


def composed(wrapper: str, **given):
    """`wrapper`'s launch composed with `given`: values by row name, the rest `Context`
    fields; `comms_has_policy` on, and `comms_steered_by` every wrapper unless given."""
    values, fields = SEATS[wrapper]
    rows = {k: v for k, v in given.items() if k not in Context.__dataclass_fields__}
    more = {k: v for k, v in given.items() if k in Context.__dataclass_fields__}
    ctx = Context(**{"request_id": "r1", "actor": "ann", "runs_dir": "/state/runs",
                     "moxi": "moxi", "comms_has_policy": True, "comms_steered_by": EVERY,
                     **fields, **more})
    return compose.compose({**values, **rows}, ctx)


def after_name(argv) -> list[str]:
    """The words after the wrapper's `--name N`."""
    argv = list(argv)
    return argv[argv.index("--name") + 2:]


# -- the row -----------------------------------------------------------------------------


def test_the_row_is_an_enum_of_three_unset_by_default_beside_the_directors():
    row = catalog.launcher()["steered_by"]
    assert (row.type, row.values, row.default) == ("enum", ("anyone", "director", "nobody"),
                                                  "")
    assert row.requires == "comms" and row.fork == "drop"
    assert (row.group, row.sub, row.label, row.shown_with) == (
        "seat", "Comms", "Who may steer it", ("comms",))
    names = list(catalog.launcher().rows)
    assert names.index("steered_by") == names.index("takes_policy_directors") + 1
    assert "steered_by" not in presets.PER_SEAT
    assert row.doc.count("\n") == 0 and "operator" in row.doc


def test_the_typed_flag_comes_from_the_row():
    got = catalog.parse(["--steered-by", "nobody"], "claude", available=only("comms"))
    assert got.values["steered_by"] == "nobody"
    with pytest.raises(catalog.BadValue, match="--steered-by: invalid choice"):
        catalog.parse(["--steered-by", "everyone"], "claude", available=only("comms"))


@pytest.mark.parametrize("text, seat, typed, want", [
    ('[defaults]\nsteered_by = "anyone"\n', None, {}, "anyone"),
    ('[defaults]\nsteered_by = "anyone"\n[seat.s]\nidentity = "s"\nsteered_by = "nobody"\n',
     "s", {}, "nobody"),
    ('[defaults]\nsteered_by = "anyone"\n[seat.s]\nidentity = "s"\nsteered_by = "nobody"\n',
     "s", {"steered_by": "director"}, "director"),
    ('[defaults]\nsteered_by = "nobody"\n', None, {"steered_by": "anyone"}, "anyone"),
    ("", None, {}, ""),
], ids=["defaults", "seat-over-defaults", "typed-over-seat", "typed-over-defaults", "unset"])
def test_each_later_layer_wins(text, seat, typed, want):
    got = resolve(text, available=only("comms"), seat=seat,
                  typed={"identity": "s", **typed})
    assert got.values["steered_by"] == want


def test_a_project_preset_sets_it_over_the_defaults():
    got = resolve(f'[defaults]\nsteered_by = "anyone"\n[project.p]\ncwd = {WORK}\n'
                  'steered_by = "director"\n', available=only("comms"), project_preset="p",
                  typed={"identity": "s"})
    assert got.values["steered_by"] == "director"


@pytest.mark.parametrize("text, where", [
    ('[defaults]\nsteered_by = "everyone"\n', "defaults"),
    ('[seat.s]\nsteered_by = "everyone"\n', "seat.s"),
    (f'[project.p]\ncwd = {WORK}\nsteered_by = "everyone"\n', "project.p"),
    ('[seat.s]\nsteered_by = true\n', "seat.s"),
])
def test_a_value_that_is_none_of_the_three_is_refused_in_each_place(text, where):
    found = errors(text, available=only("comms"))
    assert [(p.where, p.key, p.code) for p in found] == [(where, "steered_by", "bad-value")]


def test_without_comms_the_row_needs_its_module():
    found = errors('[seat.s]\nsteered_by = "nobody"\n')
    assert [(p.key, p.code) for p in found] == [("steered_by", "needs-module")]


def test_a_launch_without_an_identity_that_chose_it_is_warned_as_director_and_scope_are():
    got = resolve("", available=only("comms"), typed={"steered_by": "nobody"})
    assert ("steered_by is ignored: the launch has no identity, and only comms' wrapper "
            "takes it") in got.warnings
    quiet = resolve('[defaults]\nsteered_by = "nobody"\n', available=only("comms"))
    assert not any("steered_by" in line for line in quiet.warnings)


def test_the_settings_pages_launch_defaults_take_it_and_refuse_a_fourth_value():
    table = Table(available=lambda name: True)
    shown = {item["name"]: item for item in table.keys(os.environ)}
    assert "steered_by" in shown
    table.change("steered_by", "set", "nobody", by="test", env=os.environ)
    assert presets.read().defaults["steered_by"] == "nobody"
    with pytest.raises(ConfigError) as caught:
        table.change("steered_by", "set", "everyone", by="test", env=os.environ)
    assert caught.value.key == "steered_by"
    assert presets.read().defaults["steered_by"] == "nobody"


def test_the_queue_takes_it_from_the_preset_or_the_defaults_only():
    assert "steered_by" not in queue.TYPED_ROWS


# -- the flags, for each wrapper ---------------------------------------------------------


@pytest.mark.parametrize("wrapper", WRAPPERS)
def test_the_flags_stand_after_the_directors_and_before_the_wrappers_own(wrapper):
    got = composed(wrapper, director=["boss"], takes_policy_directors=False,
                   steered_by="nobody", lead=None)
    words = after_name(got.argv)
    assert words[:5] == ["--director", "boss", "--no-policy-directors",
                         "--steered-by", "nobody"]
    assert not any(word.partition("=")[0] == "--lead" for word in words)
    got = composed(wrapper, steered_by="director", lead="boss@moxi")
    words = after_name(got.argv)
    assert words[:3] == ["--steered-by", "director", "--lead=boss@moxi"]
    assert words[3].partition("=")[0] not in ("--steered-by", "--lead", "--director")
    assert not any(line == common.STEERED_BY_ANYONE for line in got.warnings)


@pytest.mark.parametrize("wrapper", WRAPPERS)
def test_an_unset_row_passes_no_steered_by_and_still_the_lead(wrapper):
    got = composed(wrapper, lead="boss@moxi")
    assert after_name(got.argv)[0] == "--lead=boss@moxi"
    assert "--steered-by" not in got.argv
    none = composed(wrapper)
    assert after_name(none.argv)[0] == "--lead="
    assert "--steered-by" not in none.argv and "--lead" not in none.argv


@pytest.mark.parametrize("wrapper", WRAPPERS)
def test_a_launch_that_declares_a_director_passes_no_lead(wrapper):
    got = composed(wrapper, director=["boss"], lead="other@moxi")
    words = after_name(got.argv)
    assert words[:2] == ["--director", "boss"]
    assert not any(word.partition("=")[0] == "--lead" for word in words)


@pytest.mark.parametrize("wrapper", WRAPPERS)
def test_a_lead_lies_in_the_values_of_no_composition(wrapper):
    got = composed(wrapper, steered_by="anyone", lead="boss@moxi")
    assert "lead" not in got.values and got.values["steered_by"] == "anyone"


# -- the line a real wrapper of this repository parses ------------------------------------


def _parsed(wrapper: str, argv):
    """`argv` (the launcher's line) parsed by the real `moxi comms <wrapper>`'s parser, as
    its `main` parses it."""
    session = importlib.import_module("moxi_comms.adapters.session")
    words = list(argv)
    assert words[1:3] == ["comms", wrapper]
    words = words[3:]
    if wrapper in ("claude", "pi"):
        own, _ = session.split_passthrough(words)
        module = session if wrapper == "claude" else importlib.import_module(
            "moxi_comms.adapters.pi_wrapper")
        return module.build_parser().parse_args(own)
    if wrapper == "terminal":
        acp = importlib.import_module("moxi_comms.adapters.acp_wrapper")
        return acp.terminal_args(words)
    module = importlib.import_module({"codex": "moxi_comms.adapters.codex_wrapper",
                                      "opencode": "moxi_comms.adapters.opencode_wrapper",
                                      "acp": "moxi_comms.adapters.acp_wrapper"}[wrapper])
    return module.build_parser().parse_args(words)


@pytest.mark.parametrize("wrapper", WRAPPERS)
@pytest.mark.parametrize("who", ["boss@moxi", "-boss@moxi"], ids=["letter", "hyphen"])
def test_comms_own_wrapper_parses_the_composed_line(wrapper, who):
    if importlib.util.find_spec("moxi_comms") is None:
        pytest.skip("comms is not installed")
    comms = importlib.import_module("moxi_comms.api")
    assert wrapper in presets.comms_steered_by(comms)
    session = importlib.import_module("moxi_comms.adapters.session")
    args = _parsed(wrapper, composed(wrapper, steered_by="director", lead=who).argv)
    assert (args.steered_by, args.lead) == ("director", who)
    assert session.lead_for(args.steered_by, args.lead, args.director) == who
    # `--lead=` is no lead, and tells the wrapper not to look for one itself.
    args = _parsed(wrapper, composed(wrapper, steered_by="nobody").argv)
    assert (args.steered_by, args.lead) == ("nobody", "")
    assert session.lead_for(args.steered_by, args.lead, args.director) is None
    args = _parsed(wrapper, composed(wrapper, director=["boss"],
                                     steered_by="anyone").argv)
    assert (args.steered_by, args.lead, args.director) == ("anyone", None, ["boss"])


# -- beside a comms whose wrapper takes neither flag ---------------------------------------


@pytest.mark.parametrize("wrapper", WRAPPERS)
@pytest.mark.parametrize("taken", [frozenset(), EVERY], ids=["no-name", "lacks-it"])
def test_an_older_comms_composes_unset_and_director_as_today(wrapper, taken):
    taken = taken - {wrapper}
    today = composed(wrapper, director=["boss"], comms_steered_by=frozenset())
    for row in ({}, {"steered_by": "director"}):
        got = composed(wrapper, director=["boss"], comms_steered_by=taken,
                       lead="boss@moxi", **row)
        assert got.argv == today.argv, row
        assert "--steered-by" not in got.argv
        assert not any(word.partition("=")[0] == "--lead" for word in got.argv)
    unset = composed(wrapper, comms_steered_by=taken)
    assert common.STEERED_BY_ANYONE not in unset.warnings
    director = composed(wrapper, comms_steered_by=taken, steered_by="director")
    assert list(director.warnings).count(common.STEERED_BY_ANYONE) == 1
    assert "anyone can steer this session until moxi-comms is upgraded" in \
        common.STEERED_BY_ANYONE


@pytest.mark.parametrize("wrapper", WRAPPERS)
@pytest.mark.parametrize("value", ["anyone", "nobody"])
def test_an_older_comms_refuses_anyone_and_nobody(wrapper, value):
    for taken in (frozenset(), EVERY - {wrapper}):
        with pytest.raises(common.NotYet) as raised:
            composed(wrapper, comms_steered_by=taken, steered_by=value)
        assert raised.value.row == "steered_by"
        assert "can't say who may steer a session it starts" in raised.value.problem
        assert raised.value.hint == "upgrade moxi-comms, or leave steered_by out"


@pytest.mark.parametrize("api, wrappers", [
    (None, frozenset()),
    (SimpleNamespace(), frozenset()),
    (SimpleNamespace(STEERED_BY_WRAPPERS="claude"), frozenset()),
    (SimpleNamespace(STEERED_BY_WRAPPERS=3), frozenset()),
    (SimpleNamespace(STEERED_BY_WRAPPERS=frozenset({"claude", "codex", "opencode", "pi"})),
     frozenset({"claude", "codex", "opencode", "pi"})),
    (SimpleNamespace(STEERED_BY_WRAPPERS=EVERY), EVERY),
], ids=["no-comms", "no-name", "a-text", "a-number", "before", "now"])
def test_the_wrappers_that_take_the_flags_are_read_from_comms(api, wrappers):
    assert presets.comms_steered_by(api) == wrappers


def test_the_context_reads_them_only_for_a_launch_with_a_comms_name(monkeypatch):
    monkeypatch.setattr(compose.presets, "comms_api",
                        lambda: SimpleNamespace(HEADLESS=(), STEERED_BY_WRAPPERS=EVERY))
    named = {"harness": "claude", "cwd": "/work", "identity": "planner"}
    got = compose.context(named, request_id="r1", modules=frozenset({"comms"}), env={},
                          lead="boss@moxi")
    assert got.comms_steered_by == EVERY and got.lead == "boss@moxi"
    plain = compose.context({"harness": "claude", "cwd": "/work"}, request_id="r1",
                            modules=frozenset({"comms"}), env={}, lead="boss@moxi")
    assert plain.comms_steered_by == frozenset() and plain.lead is None
    gone = compose.context(named, request_id="r1", modules=frozenset(), env={},
                           lead="boss@moxi")
    assert gone.comms_steered_by == frozenset() and gone.lead is None


# -- a launch with no identity, or without comms --------------------------------------------


#: The wrappers whose harness launches unnamed too: an unnamed Grok launch refuses every
#: comms row, as before.
UNNAMED = tuple(wrapper for wrapper in WRAPPERS if wrapper != "terminal")


@pytest.mark.parametrize("wrapper", UNNAMED)
def test_a_launch_with_no_comms_name_is_composed_as_today(wrapper):
    values, fields = SEATS[wrapper]
    bare = {k: v for k, v in values.items() if k != "identity"}
    base = {"request_id": "r1", "actor": "ann", "runs_dir": "/state/runs", "moxi": "moxi",
            **fields}
    today = compose.compose(bare, Context(**base))
    for modules in (base["modules"], frozenset(base["modules"]) - {"comms"}):
        got = compose.compose({**bare, "steered_by": "nobody"},
                              Context(**{**base, "modules": modules,
                                         "comms_steered_by": EVERY, "lead": "boss@moxi"}))
        assert got.argv == today.argv and got.env == today.env
        assert not any("steer" in line for line in got.warnings)


def test_a_named_grok_launch_without_comms_installed_is_refused_as_before():
    values, fields = SEATS["terminal"]
    modules = fields["modules"] - {"comms"}
    with pytest.raises(common.NotYet, match="terminal wrapper"):
        compose.compose({**values, "steered_by": "nobody"},
                        Context(request_id="r1", actor="ann", runs_dir="/state/runs",
                                **{**fields, "modules": modules}))
