"""The start_text_off row: empty by default, the nearest list counting whole, stamped under
turns' name on every composer's launch, scrubbed from a launch made inside a session, copied
by a fork, the launcher's own text refused, a warning for what can't be left out, and what a
preview says is off."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules

from moxi_launcher import api, catalog, cli, compose, presets, start_text
from moxi_launcher.compose import Context, acp, claude, codex, common, opencode, pi, plain
from moxi_launcher.presets import Request

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
OFF_ENV = "MOXI_TURNS_START_TEXT_OFF"
ROW = start_text.ROW
THREE = ["comms", "memory", "machines"]
PRESET = f'[seat.a]\nharness = "claude"\n{ROW} = ["comms", "memory", "machines"]\n'


def nothing(_module: str) -> bool:
    return False


def stand_in(monkeypatch, *, turns: str = "new", comms: str = "new",
             listed: tuple[str, ...] = (), installed: tuple[str, ...] = ()) -> None:
    """turns and comms as `modules.load` gives them, each `new`, `old` (it lacks what the
    row needs) or `absent`; turns' start list holds `listed`, its last entry skipped, and
    `installed` names the modules that are installed."""
    real = modules.load

    def start_plan(harness, env=None):
        return SimpleNamespace(entries=[SimpleNamespace(name=n) for n in listed[:-1]],
                               skipped=[(n, "not installed") for n in listed[-1:]])

    turns_api = SimpleNamespace(start_plan=start_plan)
    if turns == "new":
        turns_api.START_TEXT_OFF_ENV = OFF_ENV
    comms_api = SimpleNamespace(**({start_text.COMMS_NAME: True} if comms == "new" else {}))
    missing = SimpleNamespace(ok=False, api=None, state="absent", session_env={}, reason="")

    def present(module_api, session_env):
        return SimpleNamespace(ok=True, api=module_api, state=modules.PRESENT,
                               session_env=session_env, reason="")

    def load(name, *, interface=None):
        if name == "turns" and turns == "absent":
            return missing
        if name == "turns" and interface in (None, start_text.TURNS_INTERFACE):
            ok = interface is None or turns == "new"
            return present(turns_api, {OFF_ENV: ""}) if ok else missing
        if name == "comms" and interface is None:
            return missing if comms == "absent" else present(comms_api, {})
        return real(name, interface=interface)

    monkeypatch.setattr(modules, "load", load)
    monkeypatch.setattr(modules, "present", lambda name: name in installed)


@pytest.fixture
def new(monkeypatch):
    stand_in(monkeypatch, listed=("launcher", *THREE))


def write(text: str) -> Path:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    return file


def resolve(text: str = "", **request):
    found = presets.read(write(text))
    request.setdefault("cwd", "/work")
    return presets.resolve(Request(**request), presets=found, available=nothing)


def ctx(**fields) -> Context:
    base = {"request_id": "r1", "session_id": SID, "actor": "ann",
            "runs_dir": "/state/runs", "moxi": "moxi"}
    return Context(**{**base, **fields})


def stamped(composition) -> list[str]:
    return json.loads(composition.env[OFF_ENV])


# -- the row -------------------------------------------------------------------------------


def test_the_row_is_an_empty_list_needing_nothing_and_copied_by_a_fork():
    row = catalog.launcher()[ROW]
    assert (row.type, list(row.default), row.required, row.fork) == ("list", [], (), "copy")
    assert not resolve().values[ROW]
    for harness in catalog.HARNESSES:
        assert ROW in catalog.offered(harness, nothing), harness


def test_a_flag_gives_one_name_each_time_and_replaces_the_presets_whole_list():
    parsed = catalog.parse(["--start-text-off", "comms", "--start-text-off", "memory"],
                           "claude", available=nothing)
    assert list(parsed.values[ROW]) == ["comms", "memory"]
    assert list(resolve(PRESET, seat="a").values[ROW]) == THREE
    # The nearest list counts whole: memory's and machines' texts come back.
    assert list(resolve(PRESET, seat="a", typed={ROW: ["comms"]}).values[ROW]) == ["comms"]
    defaults = f'[defaults]\n{ROW} = ["notes"]\n\n'
    assert list(resolve(defaults).values[ROW]) == ["notes"]
    assert list(resolve(defaults + PRESET, seat="a").values[ROW]) == THREE


def test_the_launchers_own_text_is_refused_at_a_launch_and_by_presets_check():
    with pytest.raises(catalog.Refused) as caught:
        resolve(typed={ROW: ["comms", "launcher"]})
    assert (caught.value.row, caught.value.code) == (ROW, "launcher-start-text")
    assert "who it is" in caught.value.problem
    file = write(f'[seat.a]\nharness = "claude"\n{ROW} = ["launcher"]\n')
    [found] = [p for p in presets.check(file, available=nothing) if p.key == ROW]
    assert found.code == "launcher-start-text" and found.level != presets.WARNING
    file = write(f'[defaults]\n{ROW} = ["launcher"]\n')
    assert [p.code for p in presets.check(file, available=nothing) if p.key == ROW] == [
        "launcher-start-text"]


# -- the stamp -----------------------------------------------------------------------------


def test_the_stamp_is_the_names_as_a_json_list_each_once(new):
    got = common.option_stamps({ROW: ["comms", "run:~/x", "comms", ""]})
    assert json.loads(got[OFF_ENV]) == ["comms", "run:~/x"]


@pytest.mark.parametrize("values", [{}, {ROW: []}, {ROW: None}, {ROW: [""]}])
def test_with_no_name_nothing_is_stamped_and_nothing_is_warned_of(new, values):
    assert OFF_ENV not in common.option_stamps(values)
    assert start_text.warnings(values) == ()


@pytest.mark.parametrize("turns", ["old", "absent"])
def test_a_turns_that_does_not_know_it_gets_no_stamp(monkeypatch, turns):
    stand_in(monkeypatch, turns=turns)
    assert OFF_ENV not in common.option_stamps({ROW: THREE})


def test_a_launch_of_every_composer_is_stamped(new, tmp_path):
    asked = {"cwd": str(tmp_path), ROW: THREE}
    made = [
        claude.compose({"harness": "claude", **asked}, ctx()),
        claude.compose({"harness": "claude", **asked}, ctx(resume=True)),
        claude.compose({"harness": "claude", **asked}, ctx(relaunched=True)),
        codex.compose({"harness": "codex", **asked}, ctx(session_id=None)),
        opencode.compose({"harness": "opencode", "target": "terminal", **asked},
                         ctx(session_id=None, skills_dir="/state/skills")),
        pi.compose({"harness": "pi", **asked}, ctx(modules=frozenset({"turns"}))),
        acp.compose({"harness": "claude", "target": "acp", **asked},
                    ctx(session_id=None, acp_host="/env/bin/moxi-turns-acp-host")),
    ]
    for composition in made:
        assert stamped(composition) == THREE, composition.harness
        # The recorded values keep the row, so a replay stamps it again.
        assert list(composition.values[ROW]) == THREE


@pytest.mark.parametrize("harness", ["grok", "antigravity", "muse"])
def test_a_preset_with_it_launches_a_plain_harness_and_stamps_it(new, tmp_path, harness):
    text = f'[seat.g]\nharness = "{harness}"\n{ROW} = ["comms", "memory"]\n'
    resolved = resolve(text, seat="g", typed={"target": "terminal"}, cwd=str(tmp_path))
    got = compose.compose(resolved.values, ctx(session_id=None, mode=resolved.mode,
                                               chosen=frozenset(resolved.chosen)))
    assert got.mode != "acp" and stamped(got) == ["comms", "memory"]


def test_a_preset_with_it_launches_over_acp_and_stamps_it(new, tmp_path):
    text = f'[seat.g]\nharness = "grok"\n{ROW} = ["memory"]\n'
    found = presets.read(write(text))
    resolved = presets.resolve(
        Request(seat="g", typed={"target": "acp"}, cwd=str(tmp_path)), presets=found,
        available=lambda module: module == "turns")
    got = acp.compose(resolved.values,
                      ctx(session_id=None, acp_host="/env/bin/moxi-turns-acp-host"))
    assert got.mode == "acp" and stamped(got) == ["memory"]


# -- inside a session, a fork --------------------------------------------------------------


CALLER = {"PATH": "/usr/bin", OFF_ENV: '["notes"]', "MOXI_LAUNCHER_REQUEST": "parent"}


def test_a_launch_made_inside_a_session_never_takes_its_list():
    session_env = modules.session_env()
    assert OFF_ENV in session_env
    bare = claude.compose({"harness": "claude", "cwd": "/work"}, ctx())
    assert OFF_ENV not in common.child_env(CALLER, bare, session_env, is_windows=False)
    own = claude.compose({"harness": "claude", "cwd": "/work", ROW: ["memory"]}, ctx())
    env = common.child_env(CALLER, own, session_env, is_windows=False)
    assert env[OFF_ENV] == '["memory"]'


def test_a_fork_copies_its_parents_list(new):
    got = catalog.forked("claude", {"harness": "claude", "cwd": "/work", ROW: THREE})
    assert got[ROW] == THREE
    assert json.loads(common.option_stamps(got)[OFF_ENV]) == THREE


# -- what can't be left out ----------------------------------------------------------------


def test_everything_known_is_warned_of_by_nothing(new):
    assert start_text.warnings({ROW: THREE}) == ()


def test_an_older_turns_is_warned_about(monkeypatch):
    stand_in(monkeypatch, turns="old", listed=("memory", "comms"))
    assert start_text.warnings({ROW: ["memory"]}) == (
        "start_text_off needs a newer moxi-turns; every start text stays",)


def test_an_older_comms_is_warned_about_only_when_it_is_named(monkeypatch):
    stand_in(monkeypatch, comms="old", listed=("memory", "comms"))
    [line] = start_text.warnings({ROW: ["comms", "memory"]})
    assert line.startswith("start_text_off needs a newer moxi-comms;")
    assert start_text.warnings({ROW: ["memory"]}) == ()


def test_a_name_neither_listed_nor_installed_is_warned_about(monkeypatch):
    stand_in(monkeypatch, comms="absent", listed=("memory", "run:/opt/rules", "gone"),
             installed=("easel",))
    # `gone` is on the list though turns skips it; `easel` is installed though off it.
    assert start_text.warnings({ROW: ["memory", "gone", "easel", "run:/opt/rules"]}) == ()
    lines = start_text.warnings({ROW: ["memry", "comms", "/opt/rules"]})
    assert [line.split(",")[0] for line in lines] == [
        "start_text_off names memry", "start_text_off names comms",
        "start_text_off names /opt/rules"]


def test_a_start_list_that_cannot_be_read_stops_nothing(monkeypatch, caplog):
    stand_in(monkeypatch)

    def broken(harness, env=None):
        raise RuntimeError("no list")

    modules.load("turns").api.start_plan = broken
    assert start_text.warnings({ROW: ["memry"]}) == ()
    assert "no list" in caplog.text


def test_the_warnings_come_with_the_composed_launch(monkeypatch, tmp_path):
    # The turns and comms installed here, each read as one that lacks what the row needs.
    monkeypatch.setattr(start_text, "TURNS_INTERFACE", 10_000)
    monkeypatch.setattr(start_text, "COMMS_NAME", "no_such_name")
    write(f'[seat.a]\nharness = "claude"\n{ROW} = ["comms", "memry"]\n')
    request = api.LaunchRequest(seat="a", cwd=str(tmp_path))
    got = api.preview(request)
    assert got.warnings[-3:] == (start_text.OLD_TURNS, start_text.OLD_COMMS,
                                 start_text.UNKNOWN.format(name="memry"))
    assert OFF_ENV not in got.env
    plain = api.preview(dataclasses.replace(request, typed={ROW: []}))
    assert not [line for line in plain.warnings if ROW in line]


# -- what a preview says -------------------------------------------------------------------


NOTHING = "start text off: nothing to take away here"


def previewed(monkeypatch, capsys, composition) -> list[str]:
    """The lines `preview` prints about start text for `composition`."""
    monkeypatch.setattr(api, "preview", lambda _request: composition)
    assert cli.main(["preview"]) == 0
    return [ln for ln in capsys.readouterr().out.splitlines()
            if ln.startswith("start text")]


@pytest.fixture
def commands(monkeypatch, new):
    """The stand-in turns, which also stamps the commands a session it is loaded in gets."""
    modules.load("turns").api.COMMANDS_ENV = "MOXI_TURNS_COMMANDS"


def test_a_preview_names_what_is_off_as_the_setting_has_it(monkeypatch, capsys, tmp_path):
    stand_in(monkeypatch, listed=("run:~/rules", "memory"))
    asked = {"harness": "grok", "target": "acp", "cwd": str(tmp_path)}
    over_acp = acp.compose({**asked, ROW: ["run:~/rules", "memory", "memory"]},
                           ctx(session_id=None, acp_host="/env/bin/moxi-turns-acp-host"))
    assert previewed(monkeypatch, capsys, over_acp) == ["start text off: run:~/rules, memory"]
    none = acp.compose(asked, ctx(session_id=None, acp_host="/env/bin/moxi-turns-acp-host"))
    assert previewed(monkeypatch, capsys, none) == []


def test_a_launch_that_runs_the_tool_by_itself_has_nothing_to_take_away(
        commands, monkeypatch, capsys, tmp_path):
    asked = {"cwd": str(tmp_path), ROW: THREE}
    with_turns = frozenset({"turns"})
    made = [
        plain.compose({"harness": "grok", "target": "terminal", **asked},
                      ctx(session_id=None)),
        plain.compose({"harness": "grok", "target": "headless", "brief": "hi", **asked},
                      ctx(session_id=None, brief="hi")),
        claude.compose({"harness": "claude", **asked}, ctx()),
        pi.compose({"harness": "pi", **asked}, ctx()),
        # turns is installed, but without its host it isn't in the session.
        codex.compose({"harness": "codex", **asked},
                      ctx(session_id=None, modules=with_turns, mode="interactive")),
    ]
    for got in made:
        assert previewed(monkeypatch, capsys, got) == [NOTHING], (got.harness, got.mode)


def test_a_launch_with_turns_around_or_in_it_names_what_is_off(
        commands, monkeypatch, capsys, tmp_path):
    asked = {"cwd": str(tmp_path), ROW: THREE}
    with_turns = frozenset({"turns"})
    named = {"identity": "ann-tool", "target": "terminal"}
    made = [
        claude.compose({"harness": "claude", **asked}, ctx(modules=with_turns)),
        pi.compose({"harness": "pi", **asked}, ctx(modules=with_turns)),
        codex.compose({"harness": "codex", **asked},
                      ctx(session_id=None, modules=with_turns, mode="host",
                          host="/env/bin/moxi-turns-codex-host")),
        *(plain.compose({"harness": harness, **named, **asked},
                        ctx(session_id=None, modules=frozenset({"comms"}),
                            comms_wrapper=True))
          for harness in ("grok", "muse")),
    ]
    for got in made:
        assert previewed(monkeypatch, capsys, got) == [
            "start text off: comms, memory, machines"], (got.harness, got.mode)


def test_with_an_older_turns_only_the_warning_speaks_of_what_stays(
        monkeypatch, capsys, tmp_path):
    stand_in(monkeypatch, turns="old")
    got = acp.compose({"harness": "grok", "target": "acp", "cwd": str(tmp_path), ROW: THREE},
                      ctx(session_id=None, acp_host="/env/bin/moxi-turns-acp-host"))
    assert start_text.line(got) is None
    assert previewed(monkeypatch, capsys, got) == []


def wrapped(harness: str, cwd: Path, off: list[str]):
    """A named launch of `harness` whose comms text comms' own wrapper writes, or, for
    Claude Code, one that gets it through turns."""
    asked = {"harness": harness, "identity": "ann-tool", "cwd": str(cwd), ROW: off}
    both = frozenset({"turns", "comms"})
    if harness == "claude":
        return claude.compose(asked, ctx(modules=both))
    if harness == "codex":
        return codex.compose(asked, ctx(session_id=None, modules=both, mode="host",
                                        host="/env/bin/moxi-turns-codex-host"))
    if harness == "opencode":
        return opencode.compose({"target": "terminal", **asked}, ctx(
            session_id=None, modules=both, mode="host", skills_dir="/state/skills",
            comms_wrapper=True, host="/env/bin/moxi-turns-opencode-host"))
    return plain.compose({"target": "terminal", **asked},
                         ctx(session_id=None, modules=both, comms_wrapper=True))


def over_acp(harness: str, cwd: Path, off: list[str], **fields):
    return acp.compose({"harness": harness, "target": "acp", "cwd": str(cwd), ROW: off,
                        **fields},
                       ctx(session_id=None, acp_host="/env/bin/moxi-turns-acp-host",
                           modules=frozenset({"turns", "comms"}),
                           comms_acp=frozenset({"--mode", "--instructions-file"})))


@pytest.mark.parametrize("comms", ["old", "new", "absent"])
@pytest.mark.parametrize("harness", ["codex", "opencode", "grok", "muse", "grok over ACP"])
def test_comms_text_is_named_off_behind_its_own_wrapper_only_when_it_can_be(
        monkeypatch, capsys, tmp_path, harness, comms):
    stand_in(monkeypatch, comms=comms, listed=THREE)

    def said(off):
        got = (over_acp("grok", tmp_path, off, identity="ann-tool")
               if harness == "grok over ACP" else wrapped(harness, tmp_path, off))
        return previewed(monkeypatch, capsys, got)

    stays = comms == "old"
    assert said(["comms"]) == ([] if stays else ["start text off: comms"])
    assert said(["comms", "memory"]) == [
        "start text off: memory" if stays else "start text off: comms, memory"]


@pytest.mark.parametrize("comms", ["old", "new"])
def test_comms_text_is_named_off_where_turns_drops_it_or_nothing_writes_it(
        monkeypatch, capsys, tmp_path, comms):
    stand_in(monkeypatch, comms=comms, listed=THREE)
    modules.load("turns").api.COMMANDS_ENV = "MOXI_TURNS_COMMANDS"
    for off, line in ((["comms"], "start text off: comms"),
                      (["comms", "memory"], "start text off: comms, memory")):
        for got in (wrapped("claude", tmp_path, off),
                    over_acp("claude", tmp_path, off, identity="ann-tool"),
                    # With no comms name there is no wrapper to write it.
                    over_acp("grok", tmp_path, off)):
            assert previewed(monkeypatch, capsys, got) == [line], (got.harness, got.mode)


def test_a_preview_inside_a_session_uses_the_new_launchs_own_list(
        monkeypatch, tmp_path, capsys):
    monkeypatch.setenv(OFF_ENV, '["notes"]')
    write(PRESET)
    words = ["preview", "--seat", "a", "--cwd", str(tmp_path)]
    assert cli.main(words) == 0
    out = capsys.readouterr().out
    assert "start text off: comms, memory, machines" in out.splitlines()
    assert "notes" not in out
    write('[seat.a]\nharness = "claude"\n')
    assert cli.main(words) == 0
    out = capsys.readouterr().out
    assert "start text" not in out and OFF_ENV not in out


# -- with the real turns -------------------------------------------------------------------


def test_the_real_turns_offers_the_interface_asked_for_and_reads_the_stamp_back(tmp_path):
    found = modules.load("turns", interface=start_text.TURNS_INTERFACE)
    if modules.load("turns").state == modules.ABSENT:
        pytest.skip("turns is not installed here")
    assert found.ok, found.reason
    stamps = common.option_stamps({ROW: THREE})
    stamps["MOXI_HOME"] = str(tmp_path / "moxi")
    assert set(json.loads(stamps[found.api.START_TEXT_OFF_ENV])) == set(THREE)
    assert found.api.start_text_off(stamps) == set(THREE)
