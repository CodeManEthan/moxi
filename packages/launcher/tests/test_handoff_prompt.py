"""The handoff prompt before a cache expires: which launches take the row
`handoff_before_expiry`, through `resolve` and `preview`, each with its line or its
silence, and the minutes the setting is read as."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules

from launcher_fake_harness import Harness
from launcher_rooted import rooted

# keep-sorted start
from moxi_launcher import api
from moxi_launcher import catalog
from moxi_launcher import handoff_prompt
from moxi_launcher import handoffs
from moxi_launcher import presets
from moxi_launcher import settings
from moxi_launcher.presets import Request
# keep-sorted end

ROW = "handoff_before_expiry"
WORK = rooted("/work")
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"


def only(*names):
    return lambda name: name in names


WARM = only("turns", "cache", "slots", "comms")
ON = f'{ROW} = "on"\n'
#: A seat that takes the row: a name of its own and a mode that writes unasked.
SEAT = f'[seat.s]\npermission_mode = "bypassPermissions"\n{ON}'


def left_out(why: str) -> str:
    return f"handoff_before_expiry on is left out: {why}"


NO_DIR = left_out("this launch has no handoff folder")
NO_NAME = left_out("this launch has no name of its own")
ASKS = left_out("this launch asks before it writes a file")
REFUSES = left_out("this launch refuses a file write no rule allows")
HEADLESS = left_out("a headless session ends by its own exit rule, and a headless start "
                    "shows no handoff")


def resolve(text: str = "", available=WARM, **request):
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    request.setdefault("cwd", WORK)
    request.setdefault("off_posture", True)
    return presets.resolve(Request(**request), presets=presets.read(file),
                           available=available)


def said(got) -> list[str]:
    return [w for w in got.warnings if ROW in w]


@pytest.fixture
def own_handoffs(monkeypatch, tmp_path):
    """slots runs here, cache times Claude, Codex and OpenCode, their hosts can start, and
    notes is not installed, so the launcher keeps the handoffs in its own folder."""
    monkeypatch.setattr(catalog, "slots_here", lambda: True)
    monkeypatch.setattr(catalog, "cache_timed", lambda: ("claude", "opencode", "codex"))
    monkeypatch.setattr(presets, "codex_host", lambda: str(tmp_path / "moxi-turns-codex-host"))
    monkeypatch.setattr(presets, "codex_host_refusal", lambda: None)
    monkeypatch.setattr(presets, "_opencode_host_installed", lambda: True)
    monkeypatch.setattr(presets, "unix_sockets", lambda: True)
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))


def handoffs_in(monkeypatch, where: Path) -> None:
    monkeypatch.setattr(handoffs, "handoff_dir", lambda cwd, **kw: Path(where))


def no_handoff_dir(monkeypatch) -> None:
    def homeless(cwd, **kw):
        raise handoffs.NoNotesDir(cwd)

    monkeypatch.setattr(handoffs, "handoff_dir", homeless)


def takes(got) -> bool:
    return (got.values[ROW] == "on" and got.sources[ROW] != presets.LEFT_OUT
            and said(got) == [])


def leaves(got, line: str) -> bool:
    return (got.values[ROW] == "off" and got.sources[ROW] == presets.LEFT_OUT
            and said(got) == [line])


# -- the row and the setting ------------------------------------------------------------


def test_the_row_ships_off_under_cache_and_a_fork_drops_it():
    row = catalog.launcher()[ROW]
    assert (row.default, row.values) == ("off", ("off", "on"))
    assert (row.group, row.sub, row.label) == ("lifecycle", "Cache",
                                               "Handoff before cache expiry")
    assert row.doc == (
        "Ask an idle session once, shortly before its prompt cache expires, to write its "
        "handoff. The turn keeps the cache one more hour; at the next expiry nothing is "
        "sent. Only a named Claude session in a terminal or a slot takes it, in a "
        "permission mode that writes the handoff without asking.")
    assert row.fork == "drop"
    assert catalog.forked("claude", {ROW: "on", "model": "m"}) == {ROW: "off", "model": "m"}


def test_a_launch_that_sets_nothing_holds_the_row_off(own_handoffs):
    got = resolve('[seat.s]\npermission_mode = "bypassPermissions"\n', seat="s")
    assert got.values[ROW] == "off" and got.sources[ROW] == presets.SHIPPED
    assert said(got) == []


@pytest.mark.parametrize("given, read", [(1, 3), (2, 3), (3, 3), (4, 4), (5, 5), (6, 6),
                                         (7, 6), (30, 6), (0, 3), (-4, 3)])
def test_the_minutes_are_read_as_three_to_six(given, read):
    assert handoff_prompt.minutes({"handoff_before_expiry.minutes": given}) == read


def test_the_minutes_ship_as_five_and_a_value_that_is_no_number_reads_five():
    assert settings.current()["handoff_before_expiry.minutes"] == 5
    assert handoff_prompt.minutes(settings.current()) == 5
    assert handoff_prompt.minutes({}) == 5
    for odd in ("4", None, 4.5, True):
        assert handoff_prompt.minutes({"handoff_before_expiry.minutes": odd}) == 5


# -- Claude in a terminal or a slot -------------------------------------------------------


@pytest.mark.parametrize("target", ["terminal", "slot"])
@pytest.mark.parametrize("mode", ["bypassPermissions", "auto"])
@pytest.mark.parametrize("where", ["defaults", "preset", "typed"])
def test_a_named_claude_session_in_a_window_takes_it(own_handoffs, target, mode, where):
    seat = f'[seat.s]\npermission_mode = "{mode}"\ntarget = "{target}"\n'
    text, typed = {
        "defaults": (f"[defaults]\n{ON}{seat}", {}),
        "preset": (seat + ON, {}),
        "typed": (seat, {ROW: "on"}),
    }[where]
    got = resolve(text, seat="s", typed=typed)
    assert takes(got)
    assert got.sources[ROW] == where


def test_a_comms_name_is_a_name_of_its_own(own_handoffs):
    got = resolve(typed={ROW: "on", "identity": "planner@home",
                         "permission_mode": "auto"})
    assert got.identity == "planner@home"
    assert takes(got)


@pytest.mark.parametrize("where", ["defaults", "preset", "typed"])
def test_a_launch_with_no_handoff_dir_leaves_it_out(own_handoffs, monkeypatch, where):
    no_handoff_dir(monkeypatch)
    seat = '[seat.s]\npermission_mode = "bypassPermissions"\n'
    text, typed = {
        "defaults": (f"[defaults]\n{ON}{seat}", {}),
        "preset": (seat + ON, {}),
        "typed": (seat, {ROW: "on"}),
    }[where]
    assert leaves(resolve(text, seat="s", typed=typed), NO_DIR)


def test_a_launch_in_a_scratch_dir_leaves_it_out(own_handoffs):
    got = resolve(SEAT + "scratch = true\n", seat="s")
    assert got.scratch
    assert leaves(got, NO_DIR)


@pytest.mark.parametrize("where", ["defaults", "typed"])
def test_a_launch_with_only_its_projects_name_leaves_it_out(own_handoffs, where):
    text, typed = {
        "defaults": (f"[defaults]\n{ON}", {"permission_mode": "bypassPermissions"}),
        "typed": ("", {"permission_mode": "bypassPermissions", ROW: "on"}),
    }[where]
    got = resolve(text, typed=typed)
    assert got.identity is None and got.preset_kind is None
    assert leaves(got, NO_NAME)


def test_a_name_that_can_be_no_file_name_is_no_name_of_its_own(own_handoffs):
    got = resolve(typed={ROW: "on", "identity": "a/b", "permission_mode": "auto"})
    assert leaves(got, NO_NAME)


@pytest.mark.parametrize("mode, line", [
    ("default", ASKS), ("manual", ASKS), ("plan", ASKS), ("dontAsk", REFUSES)])
def test_a_mode_that_cannot_write_unasked_leaves_it_out(own_handoffs, mode, line):
    got = resolve(f'[seat.s]\npermission_mode = "{mode}"\n{ON}', seat="s")
    assert leaves(got, line)


def test_the_shipped_mode_leaves_it_out(own_handoffs):
    got = resolve(f"[seat.s]\n{ON}", seat="s")
    assert got.values["permission_mode"] == "default"
    assert leaves(got, ASKS)


@pytest.mark.parametrize("limit", ["read-only", "listed"])
def test_a_tool_limit_leaves_it_out_whatever_mode_was_asked(own_handoffs, monkeypatch,
                                                           limit):
    from moxi_launcher import tool_limit

    monkeypatch.setattr(tool_limit, "refuse", lambda *a, **kw: None)
    more = 'tool_limit_list = ["read"]\n' if limit == "listed" else ""
    got = resolve(f'{SEAT}tool_limit = "{limit}"\n{more}', seat="s")
    assert got.values["permission_mode"] == "bypassPermissions"
    assert leaves(got, REFUSES)


def test_accept_edits_takes_it_with_the_handoff_dir_in_the_working_dir(
        own_handoffs, monkeypatch, tmp_path):
    work = tmp_path / "work"
    handoffs_in(monkeypatch, work / "notes" / "handoffs")
    got = resolve(f'[seat.s]\npermission_mode = "acceptEdits"\n{ON}', seat="s",
                  cwd=str(work))
    assert takes(got)


@pytest.mark.parametrize("spelled", ["whole", "relative"])
def test_accept_edits_takes_it_with_the_handoff_dir_in_an_added_dir(
        own_handoffs, monkeypatch, tmp_path, spelled):
    work, notes = tmp_path / "work", tmp_path / "notes"
    handoffs_in(monkeypatch, notes / "handoffs")
    added = str(notes) if spelled == "whole" else str(Path("..") / "notes")
    got = resolve(f'[seat.s]\npermission_mode = "acceptEdits"\n{ON}', seat="s",
                  cwd=str(work), typed={"add_dir": [added]})
    assert takes(got)


def test_accept_edits_leaves_it_out_with_the_handoff_dir_in_neither(
        own_handoffs, monkeypatch, tmp_path):
    work = tmp_path / "work"
    handoffs_in(monkeypatch, tmp_path / "notes" / "handoffs")
    got = resolve(f'[seat.s]\npermission_mode = "acceptEdits"\n{ON}', seat="s",
                  cwd=str(work), typed={"add_dir": [str(tmp_path / "other")]})
    assert leaves(got, ASKS)


def test_accept_edits_leaves_it_out_on_the_launchers_own_handoff_dir(own_handoffs,
                                                                       tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    got = resolve(f'[seat.s]\npermission_mode = "acceptEdits"\n{ON}', seat="s",
                  cwd=str(work))
    assert leaves(got, ASKS)


def test_the_first_reason_a_launch_fails_is_the_one_said(own_handoffs, monkeypatch):
    # No folder comes before no name, and no name before the mode.
    assert leaves(resolve(typed={ROW: "on"}), NO_NAME)
    no_handoff_dir(monkeypatch)
    assert leaves(resolve(typed={ROW: "on"}), NO_DIR)


# -- headless, other harnesses, queue runs and children ------------------------------------


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode"])
@pytest.mark.parametrize("where", ["defaults", "preset", "typed"])
def test_a_headless_launch_of_any_harness_leaves_it_out(own_handoffs, harness, where):
    seat = (f'[seat.s]\nharness = "{harness}"\ntarget = "headless"\nbrief = "b"\n')
    text, typed = {
        "defaults": (f"[defaults]\n{ON}{seat}", {}),
        "preset": (seat + ON, {}),
        "typed": (seat, {ROW: "on"}),
    }[where]
    assert leaves(resolve(text, seat="s", typed=typed), HEADLESS)


@pytest.mark.parametrize("harness", ["codex", "opencode"])
@pytest.mark.parametrize("target", ["terminal", "slot"])
def test_from_defaults_it_is_left_out_of_a_codex_or_opencode_window_with_one_line(
        own_handoffs, harness, target):
    got = resolve(f"[defaults]\n{ON}", typed={"harness": harness, "target": target})
    assert got.values[ROW] == "off" and got.sources[ROW] == presets.LEFT_OUT
    [line] = said(got)
    assert line.startswith(f"{ROW} on is left out: ")
    assert f"with a window can't take {ROW}" in line


@pytest.mark.parametrize("harness", ["codex", "opencode"])
@pytest.mark.parametrize("where", ["preset", "typed"])
def test_chosen_for_a_codex_or_opencode_window_it_is_refused_as_keep_warm_is(
        own_handoffs, harness, where):
    from moxi_launcher import compose
    from moxi_launcher.compose import Context

    refused = {}
    for row in (ROW, "keep_warm"):
        text, request_ = {
            "typed": ("", {"typed": {"harness": harness, row: "on"}}),
            "preset": (f'[seat.s]\nharness = "{harness}"\n{row} = "on"\n', {"seat": "s"}),
        }[where]
        got = resolve(text, **request_)
        assert got.values[row] == "on" and not any(row in w for w in got.warnings)
        with pytest.raises(catalog.Refused) as caught:
            compose.compose(dict(got.values), Context(
                request_id="r1", actor="ann", runs_dir="/runs", windows=False))
        assert caught.value.code == "not-carried" and caught.value.row == row
        refused[row] = caught.value.problem.replace(row, "ROW")
    assert refused[ROW] == refused["keep_warm"]


@pytest.fixture
def acp_hosts(own_handoffs, monkeypatch):
    monkeypatch.setattr(presets, "acp_profile", lambda harness: None if harness in (
        "claude", "antigravity") else SimpleNamespace(name=harness))
    monkeypatch.setattr(presets, "acp_host", lambda: "/env/bin/moxi-turns-acp-host")


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_an_acp_launch_leaves_a_default_out_and_refuses_one_chosen(acp_hosts, harness):
    from moxi_launcher import compose
    from moxi_launcher.compose import Context, acp

    asked = {"harness": harness, "target": "acp"}
    got = resolve(f"[defaults]\n{ON}", typed=asked)
    assert got.mode == "acp"
    assert got.values[ROW] == "off" and got.sources[ROW] == presets.LEFT_OUT
    assert said(got) == [f"{ROW} on is left out: {acp.cache_row_problem(ROW, harness)[0]}"]
    typed = resolve(typed={**asked, ROW: "on"})
    assert typed.values[ROW] == "on" and said(typed) == []
    with pytest.raises(acp.NotCarried) as caught:
        compose.compose(dict(typed.values), Context(
            request_id="r1", actor="ann", runs_dir="/runs",
            acp_host="/env/bin/moxi-turns-acp-host", windows=False))
    assert (caught.value.code, caught.value.row) == ("not-carried", ROW)


@pytest.mark.parametrize("harness", ["pi", "grok"])
def test_a_harness_cache_does_not_time_is_not_offered_it(own_handoffs, harness):
    assert ROW not in catalog.offered(harness, WARM, "terminal")
    with pytest.raises(catalog.Refused):
        resolve(typed={"harness": harness, ROW: "on"})
    got = resolve(f"[defaults]\n{ON}", typed={"harness": harness})
    assert ROW not in got.values and said(got) == []


@pytest.mark.parametrize("asked", [{"queued": True}, {"child": object()}])
def test_a_queue_run_and_a_child_leave_a_default_out_and_say_nothing(own_handoffs, asked):
    # On a launch that could take it, and on one that could not: silent either way.
    for seat in ('[seat.s]\npermission_mode = "bypassPermissions"\n', "[seat.s]\n",
                 '[seat.s]\ntarget = "headless"\nbrief = "b"\n'):
        got = resolve(f"[defaults]\n{ON}{seat}", seat="s", **asked)
        assert got.values[ROW] == "off" and got.sources[ROW] == presets.LEFT_OUT
        assert said(got) == []


@pytest.mark.parametrize("asked", [{"queued": True}, {"child": object()}])
def test_a_queue_run_or_a_child_whose_own_preset_sets_it_follows_the_rows(own_handoffs,
                                                                         asked):
    assert takes(resolve(SEAT, seat="s", **asked))
    assert leaves(resolve(f"[seat.s]\n{ON}", seat="s", **asked), ASKS)
    assert leaves(resolve(f'{SEAT}target = "headless"\nbrief = "b"\n', seat="s", **asked),
                  HEADLESS)


def test_a_one_off_takes_the_default_like_any_launch(own_handoffs):
    got = resolve(f"[defaults]\n{ON}",
                  typed={"identity": "worker", "permission_mode": "auto"})
    assert takes(got) and got.sources[ROW] == presets.DEFAULTS


# -- through preview ------------------------------------------------------------------


def previewed(tmp_path, monkeypatch, text: str, **request):
    Harness.on_path(tmp_path, monkeypatch)
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    return api.preview(api.LaunchRequest(cwd=str(work), request_id="r1", session_id=SID,
                                         actor="ann", off_posture=True, **request))


@pytest.fixture
def previews(own_handoffs, monkeypatch):
    monkeypatch.setattr("moxi_launcher.slots.links", WARM)


@pytest.mark.parametrize("text, request_, line", [
    (f"[seat.s]\n{ON}", {"seat": "s"}, ASKS),
    (f'[seat.s]\npermission_mode = "dontAsk"\n{ON}', {"seat": "s"}, REFUSES),
    (f"[defaults]\n{ON}", {"typed": {"permission_mode": "auto"}}, NO_NAME),
    (SEAT + "scratch = true\n", {"seat": "s"}, NO_DIR),
    (SEAT, {"seat": "s", "typed": {"target": "headless", "brief": "b"}}, HEADLESS),
])
def test_preview_says_the_line_of_a_launch_that_leaves_it_out(previews, tmp_path,
                                                             monkeypatch, text, request_,
                                                             line):
    got = previewed(tmp_path, monkeypatch, text, **request_)
    assert got.values[ROW] == "off"
    assert [w for w in got.warnings if ROW in w] == [line]


def test_preview_of_a_launch_that_takes_it_holds_it_on_and_says_nothing(previews, tmp_path,
                                                                       monkeypatch):
    got = previewed(tmp_path, monkeypatch, SEAT, seat="s")
    assert got.values[ROW] == "on"
    assert not [w for w in got.warnings if ROW in w]


def test_preview_of_a_queue_run_says_nothing_of_a_default(previews, tmp_path, monkeypatch):
    got = previewed(tmp_path, monkeypatch, f"[defaults]\n{ON}[seat.s]\n", seat="s",
                    queued=True)
    assert got.values[ROW] == "off"
    assert not [w for w in got.warnings if ROW in w]


def test_preview_refuses_it_typed_for_a_codex_window(previews, tmp_path, monkeypatch):
    with pytest.raises(catalog.Refused) as caught:
        previewed(tmp_path, monkeypatch, "", typed={"harness": "codex", ROW: "on"})
    assert caught.value.code == "not-carried"
    assert f"with a window can't take {ROW}" in caught.value.problem
