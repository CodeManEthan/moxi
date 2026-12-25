"""A child's `parent_instructions` in the parent's start context: given to turns as kept
text, never cut to share the start, and warned of by `presets check` and `preview` when
they won't fit."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from moxi_dev.testing import toml_string

from launcher_fake_harness import Harness
from moxi_launcher import (api, children, cli, first, listen_children, listeners, presets,
                           start_text, store)

turns = first.turns_api(quiet=True)


class Closed:
    def close(self):
        pass


def start_with(monkeypatch, kids: list[dict]):
    row = SimpleNamespace(values={"children": kids})
    monkeypatch.setattr(listeners, "open_store", lambda: Closed())
    monkeypatch.setattr(store, "get", lambda _conn, _request: row)
    monkeypatch.setattr(listeners, "claim", lambda _event, _conn: row)
    return listen_children.start(SimpleNamespace(event="start",
                                                 env={listeners.REQUEST_ENV: "launch-1"}))


def test_the_start_row_answers_parent_instructions_as_kept_text(monkeypatch):
    got = start_with(monkeypatch, [
        {"name": "sub", "trigger": "prompt-submit", "parent_instructions": "Answer now."},
        {"name": "manual", "trigger": "none", "parent_instructions": "Use recall."}])
    assert isinstance(got, list) and len(got) == 2
    kept, lines = got
    assert kept == turns.KeptText("Answer now.\nUse recall.")
    assert isinstance(lines, str) and lines.startswith(
        'child manual: `moxi launcher child manual "<text>"` starts it')
    # Instructions alone are one kept text; with none set, the lines stay plain text.
    assert start_with(monkeypatch, [{"name": "sub", "parent_instructions": "Ask me."}]) \
        == [turns.KeptText("Ask me.")]
    plain = start_with(monkeypatch, [{"name": "manual", "trigger": "none"}])
    assert isinstance(plain, str) and plain.startswith("child manual:")
    assert start_with(monkeypatch, [{"name": "sub", "parent_instructions": ""}]) is None


def kid(name: str, instructions: str) -> children.Child:
    return children.Child(name, {"name": name, "parent_instructions": instructions,
                                 "parent_replies": "none"}, children.USER)


def test_a_childs_instructions_past_the_smallest_start_are_warned_of():
    least = turns.SMALLEST_START_CHARS
    assert children.warnings(kid("a", "x" * least)) == ()
    [warning] = children.warnings(kid("a", "x" * (least + 7)))
    assert warning == (f"parent_instructions are {least + 7} characters, 7 over the "
                       "smallest start context turns gives a harness "
                       f"({least} characters); turns cuts them there")
    assert children.warning_hint(warning) == "shorten parent_instructions"


def test_a_launchs_instructions_together_are_warned_of_past_its_total_or_half():
    two = [kid("a", "x" * 1500), kid("b", "y" * 1500), kid("c", "")]
    # Joined one to a line: 3001 characters.
    assert children.start_warnings(two, 7000) == ()
    assert children.start_warnings(two, 6002) == ()
    [half] = children.start_warnings(two, 6001)
    assert half == ("the children's parent_instructions together take 3001 of the "
                    "6001-character start context, leaving 3000 for every other start "
                    "entry")
    [over] = children.start_warnings(two, 3000)
    assert over == ("the children's parent_instructions together are 3001 characters, 1 "
                    "over the 3000-character start context; turns cuts them there, and "
                    "the other start entries get no room")
    assert children.warning_hint(over).startswith("shorten the children's")
    assert children.start_warnings([kid("c", "")], 10) == ()


@pytest.fixture
def turns_config(monkeypatch, tmp_path):
    """turns' config home, where a test sets `start.limit_chars`."""
    root = tmp_path / "turns-config"
    (root / "turns").mkdir(parents=True)
    monkeypatch.setenv("MOXI_TURNS_CONFIG_HOME", str(root))

    def limit(chars: int, first: str | None = None) -> None:
        """Set the start total; with `first`, a start file listed before the launcher."""
        order = "" if first is None else \
            f"order = [{toml_string(first)}, {toml_string(children.START_ENTRY)}]\n"
        (root / "turns" / "config.toml").write_text(
            f"[start]\nlimit_chars = {chars}\n{order}", encoding="utf-8")
    return limit


def write_presets(text: str) -> None:
    path = presets.path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def seat_presets(*sizes: int) -> str:
    out = '[seat.lead]\nharness = "claude"\n'
    for i, size in enumerate(sizes):
        out += (f'\n[child.c{i}]\nbrief = "Look."\n'
                f'parent_instructions = "{"x" * size}"\n'
                f'\n[seat.lead.child.c{i}]\n')
    return out


def warnings_found() -> list[presets.Problem]:
    return [p for p in presets.check(available=lambda _name: True)
            if p.code == "child-warning"]


def test_presets_check_warns_of_a_seats_instructions_against_its_harness_total(
        turns_config):
    turns_config(4000)
    write_presets(seat_presets(1500, 1500))
    [seat] = warnings_found()
    assert (seat.where, seat.level, seat.child) == ("seat.lead", presets.WARNING, None)
    assert seat.problem.startswith("the children's parent_instructions together take "
                                   "3001 of the 4000-character start context, leaving 999")
    write_presets(seat_presets(4500))
    [seat] = warnings_found()
    assert "500 over the 4000-character start context" in seat.problem
    # At the harness's own ceiling the same children fit.
    turns_config(0)
    write_presets(seat_presets(1500, 1500))
    assert warnings_found() == []


def test_presets_check_warns_of_one_childs_instructions_past_the_smallest_start(
        turns_config):
    turns_config(0)
    least = turns.SMALLEST_START_CHARS
    write_presets(seat_presets(least + 1))
    found = warnings_found()
    assert [p.problem.split(",")[0] for p in found if p.child == "c0"] == [
        f"parent_instructions are {least + 1} characters"]
    seat = [p for p in found if p.where == "seat.lead" and p.child is None]
    assert len(seat) == 1 and "take" in seat[0].problem


def test_preview_passes_the_kept_length_to_the_start_plan_and_warns(
        tmp_path, monkeypatch, turns_config, capsys):
    Harness.on_path(tmp_path, monkeypatch)
    turns_config(4000)
    work = tmp_path / "work"
    work.mkdir()
    write_presets(f'[seat.lead]\nharness = "claude"\ncwd = {toml_string(work)}\n'
                  '\n[child.helper]\nbrief = "Look."\ntrigger = "none"\n'
                  f'parent_instructions = "{"i" * 2500}"\n'
                  '\n[seat.lead.child.helper]\n')
    request = SimpleNamespace(**vars(presets.Request(seat="lead")), request_id="r1",
                              session_id=None, actor="ann")
    got = api.preview(request)
    assert got.start_plan is not None and got.start_plan.total == 4000
    [launcher] = [e for e in got.start_plan.entries if e.name == children.START_ENTRY]
    assert launcher.kept_chars == 2500
    others = [e for e in got.start_plan.entries if e.name != children.START_ENTRY]
    assert all(e.kept_chars == 0 and e.share < 1500 for e in others)
    line = ("start context: the children's parent_instructions together take 2500 of "
            "the 4000-character start context, leaving 1500 for every other start entry")
    assert line in got.warnings
    shown = cli.preview_json(got)["start_plan"]
    assert shown["total"] == 4000
    assert {"name": "launcher", "kind": "listener", "share": launcher.share,
            "kept_chars": 2500, "size": None} in shown["entries"]
    monkeypatch.setattr(api, "preview", lambda request, **kw: got)
    assert cli.main(["preview", "--seat", "lead"]) == 0
    out = capsys.readouterr()
    assert "start context, 4000 characters on claude:" in out.out.splitlines()
    assert f"  launcher: 2500 kept whole, then {launcher.share} for the rest" \
        in out.out.splitlines()


def test_preview_of_a_launch_without_instructions_has_no_start_plan(tmp_path, monkeypatch):
    Harness.on_path(tmp_path, monkeypatch)
    work = tmp_path / "work"
    work.mkdir()
    write_presets(f'[seat.lead]\nharness = "claude"\ncwd = {toml_string(work)}\n')
    request = SimpleNamespace(**vars(presets.Request(seat="lead")), request_id="r1",
                              session_id=None, actor="ann")
    got = api.preview(request)
    assert got.start_plan is None and cli.preview_json(got)["start_plan"] is None


@pytest.fixture
def older_turns(monkeypatch):
    """turns as a release before kept start text: no `KeptText`, no
    `SMALLEST_START_CHARS`, and a `start_plan` that takes no kept lengths."""
    for name in children.KEPT_NAMES:
        monkeypatch.delitem(turns._WHERE, name)
        monkeypatch.delattr(turns, name, raising=False)
    plain_plan = turns.start_plan

    def start_plan(harness, env=None):
        return plain_plan(harness, env)
    monkeypatch.setattr(turns, "start_plan", start_plan)


def test_with_an_older_turns_the_start_row_answers_plain_text(monkeypatch, older_turns):
    got = start_with(monkeypatch, [
        {"name": "sub", "trigger": "prompt-submit", "parent_instructions": "Answer now."},
        {"name": "manual", "trigger": "none", "parent_instructions": "Use recall."}])
    assert isinstance(got, str) and got.startswith(
        "Answer now.\nUse recall.\nchild manual: `moxi launcher child manual")
    assert start_with(monkeypatch, [{"name": "sub", "parent_instructions": "Ask me."}]) \
        == "Ask me."


def test_with_an_older_turns_a_long_childs_instructions_raise_nothing(older_turns):
    assert children.smallest_start_chars() is None
    assert children.warnings(kid("a", "x" * 20000)) == ()


def test_with_an_older_turns_check_says_so_once_and_gives_no_figures(
        turns_config, older_turns):
    turns_config(4000)
    write_presets(seat_presets(1500, 1500)
                  + '\n[seat.other]\nharness = "claude"\n[seat.other.child.c0]\n')
    found = warnings_found()
    assert [(p.where, p.problem) for p in found] == [("seat.lead", children.TURNS_TOO_OLD)]
    assert children.warning_hint(found[0].problem) == "update moxi-turns"


def test_with_an_older_turns_preview_says_so_and_shows_no_plan(
        tmp_path, monkeypatch, turns_config, older_turns, capsys):
    Harness.on_path(tmp_path, monkeypatch)
    turns_config(4000)
    work = tmp_path / "work"
    work.mkdir()
    write_presets(f'[seat.lead]\nharness = "claude"\ncwd = {toml_string(work)}\n'
                  '\n[child.helper]\nbrief = "Look."\ntrigger = "none"\n'
                  f'parent_instructions = "{"i" * 2500}"\n'
                  '\n[seat.lead.child.helper]\n')
    request = SimpleNamespace(**vars(presets.Request(seat="lead")), request_id="r1",
                              session_id=None, actor="ann")
    got = api.preview(request)
    assert got.start_plan is None and cli.preview_json(got)["start_plan"] is None
    assert [w for w in got.warnings if w.startswith("start context:")] == [
        f"start context: {children.TURNS_TOO_OLD}"]
    monkeypatch.setattr(api, "preview", lambda request, **kw: got)
    assert cli.main(["preview", "--seat", "lead"]) == 0
    assert "start context, " not in capsys.readouterr().out


def test_the_over_warning_counts_the_separator_before_the_kept_text():
    one = [kid("a", "x" * 3999)]
    [over] = children.start_warnings(one, 4000, 3998)
    assert over == ("the children's parent_instructions together are 3999 characters, 1 "
                    "over the 3998 characters the 4000-character start context holds for "
                    "them; turns cuts them there, and the other start entries get no room")
    [half] = children.start_warnings([kid("a", "x" * 3000)], 4000, 3998)
    assert half.endswith("take 3000 of the 4000-character start context, leaving 998 for "
                         "every other start entry")
    assert children.start_warnings(one, 4000) == children.start_warnings(one, 4000, 4000)


def test_kept_text_after_another_start_entry_is_warned_of_within_the_separator(
        tmp_path, monkeypatch, turns_config, capsys):
    Harness.on_path(tmp_path, monkeypatch)
    note = tmp_path / "note.md"
    note.write_text("n", encoding="utf-8")
    turns_config(4000, first=str(note))
    work = tmp_path / "work"
    work.mkdir()
    write_presets(f'[seat.lead]\nharness = "claude"\ncwd = {toml_string(work)}\n'
                  '\n[child.helper]\nbrief = "Look."\ntrigger = "none"\n'
                  f'parent_instructions = "{"i" * 3999}"\n'
                  '\n[seat.lead.child.helper]\n')
    [seat] = warnings_found()
    assert seat.problem.startswith("the children's parent_instructions together are 3999 "
                                   "characters, 1 over the 3998 characters")
    request = SimpleNamespace(**vars(presets.Request(seat="lead")), request_id="r1",
                              session_id=None, actor="ann")
    got = api.preview(request)
    [launcher] = [e for e in got.start_plan.entries if e.name == children.START_ENTRY]
    assert launcher.kept_chars == 3998 and got.start_kept == {"launcher": 3999}
    assert f"start context: {seat.problem}" in got.warnings
    monkeypatch.setattr(api, "preview", lambda request, **kw: got)
    assert cli.main(["preview", "--seat", "lead"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "  launcher: 3999 to keep, cut to at most 3998, then 0 for the rest" in out
    assert not any("kept whole" in line for line in out)


def test_a_text_the_launch_goes_without_leaves_its_room_to_the_kept_text(
        tmp_path, monkeypatch, turns_config):
    Harness.on_path(tmp_path, monkeypatch)
    note = tmp_path / "note.md"
    note.write_text("n", encoding="utf-8")
    turns_config(4000, first=str(note))
    work = tmp_path / "work"
    work.mkdir()
    write_presets(f'[seat.lead]\nharness = "claude"\ncwd = {toml_string(work)}\n'
                  f'start_text_off = [{toml_string(note)}]\n'
                  '\n[child.helper]\nbrief = "Look."\ntrigger = "none"\n'
                  f'parent_instructions = "{"i" * 3999}"\n'
                  '\n[seat.lead.child.helper]\n')
    # The check judges the whole start list, the note before the launcher's entry included.
    [seat] = warnings_found()
    assert "1 over the 3998 characters" in seat.problem
    # A session that itself goes without another text changes nothing here.
    monkeypatch.setenv("MOXI_TURNS_START_TEXT_OFF", '["launcher"]')
    request = SimpleNamespace(**vars(presets.Request(seat="lead")), request_id="r1",
                              session_id=None, actor="ann")
    got = api.preview(request)
    assert [e.name for e in got.start_plan.entries] == [children.START_ENTRY]
    [launcher] = got.start_plan.entries
    assert (launcher.kept_chars, got.start_kept) == (3999, {"launcher": 3999})
    [line] = [w for w in got.warnings if w.startswith("start context:")]
    assert "take 3999 of the 4000-character start context, leaving 1 " in line


def test_an_older_turns_is_asked_for_a_plan_without_the_names_left_out(monkeypatch):
    asked = []
    real = turns.start_plan

    def start_plan(harness, env=None, *, kept_chars=None):
        asked.append(kept_chars)
        return real(harness, env, kept_chars=kept_chars)
    monkeypatch.setattr(turns, "start_plan", start_plan)
    monkeypatch.setattr(start_text, "TURNS_INTERFACE", 10_000)
    plan, _ = children.seat_start("claude", [kid("a", "x" * 10)], off=("memory",))
    assert plan == real("claude", kept_chars={children.START_ENTRY: 10}) and len(asked) == 2
