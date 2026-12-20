"""Pi's composer: its launches in a terminal, a slot and headless, its resume, its rows,
the first turn after `--`, the seat's prompt file, turns' additions and the compaction
control, and the headless launch refused where turns can't serve Pi's endpoint."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_launcher import catalog, compose
from moxi_launcher import first as first_mod
from moxi_launcher.compose import Additions, Context, NoBrief, NotYet, pi

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
PF = str(Path("/state/runs") / "r1.prompt.md")
EXT = "/env/turns/pi/extension.ts"
TURNS = Additions(argv=("-e", EXT), env={"MOXI_TURNS_ENDPOINT": "moxi-turns-endpoint"})
HEAD = ["--session-id", SID]
SEAT = ["--append-system-prompt", PF]


def ctx(**fields) -> Context:
    base = {"request_id": "r1", "session_id": SID, "actor": "ann", "runs_dir": "/state/runs",
            "moxi": "moxi"}
    base.update(fields)
    return Context(**base)


def values(**more):
    return {"harness": "pi", "cwd": "/work", **more}


@pytest.mark.parametrize("target", ["terminal", "slot"])
def test_a_terminal_or_slot_launch_runs_the_tui_with_its_minted_id(target):
    got = compose.compose(values(target=target), ctx())
    assert got.harness == "pi" and got.mode == "interactive"
    assert list(got.argv) == ["pi", *HEAD, *SEAT]
    assert got.prompt_file.path == PF
    assert got.first is None and got.prompt is None


def test_a_headless_launch_runs_print_with_the_first_turn_after_the_end_of_flags():
    got = compose.compose(values(target="headless"), ctx(brief="fix the build"))
    assert got.mode == "print"
    assert list(got.argv[:-3]) == ["pi", "-p", *HEAD, *SEAT]
    assert got.argv[-3:-1] == ("--", pi.FIRST_TURN_LINE)
    assert got.argv[-1] == "@" + str(Path("/state/runs") / "r1.brief.md")
    assert got.brief_file is not None and got.brief_file.text.endswith("fix the build")
    assert got.prompt is None and got.first is None


def test_a_terminal_launch_with_a_brief_carries_it_as_pi_s_message():
    got = compose.compose(values(), ctx(brief="look around"))
    assert got.argv[-3:-1] == ("--", pi.FIRST_TURN_LINE)
    assert got.brief_file is not None and got.brief_file.text.endswith("look around")


def test_a_batch_command_carries_a_multi_line_first_turn_whole_in_its_brief_file():
    brief = "first line\n\nsecond & third | 100% ready"
    got = compose.compose(values(), ctx(brief=brief))
    assert got.argv[-1] == "@" + str(Path("/state/runs") / "r1.brief.md")
    assert got.brief_file is not None
    assert got.brief_file.text == (
        "Brief from launcher, launched by ann\n\n" + brief)
    assert all("\n" not in word for word in got.argv)
    assert got.argv[-2] == pi.FIRST_TURN_LINE
    other = compose.compose(values(), ctx(request_id="r2", brief=brief))
    assert other.brief_file is not None
    assert other.brief_file.path != got.brief_file.path


def test_the_first_turn_line_is_one_plain_line_a_batch_command_passes_whole():
    line = pi.FIRST_TURN_LINE
    assert line.strip() == line and "\n" not in line and "\r" not in line
    assert not set(line) & set('&|%^<>"!')
    assert not line.startswith(("-", "@"))


def test_a_headless_launch_without_a_brief_is_refused():
    with pytest.raises(NoBrief):
        compose.compose(values(target="headless"), ctx())


def test_a_resume_opens_the_session_by_id_in_place_of_minting_one():
    got = compose.compose(values(), ctx(resume=True))
    assert list(got.argv) == ["pi", "--session", SID, *SEAT]
    assert "--session-id" not in got.argv


def test_a_resume_with_a_brief_sends_it_as_the_message():
    got = compose.compose(values(), ctx(resume=True, brief="carry on"))
    assert got.argv[:3] == ("pi", "--session", SID)
    assert got.argv[-3:-1] == ("--", pi.FIRST_TURN_LINE)
    assert got.argv[-1] == "@" + str(Path("/state/runs") / "r1.brief.md")
    assert got.brief_file is not None and got.brief_file.text.endswith("carry on")


def test_a_fork_names_its_parent_by_its_recorded_file_beside_its_new_id():
    parent = str(Path("/agent/sessions/--work--/2026_parent.jsonl"))
    got = compose.compose(values(), ctx(fork_of="parent-session", pi_fork_file=parent))
    assert list(got.argv) == ["pi", "--fork", parent, *HEAD, *SEAT]


def test_a_fork_with_no_recorded_file_is_refused():
    with pytest.raises(catalog.Refused) as refused:
        compose.compose(values(), ctx(fork_of="parent-session"))
    assert "no-record-file" in refused.value.problem
    assert refused.value.hint == "the parent has not started a Pi session yet"


ROWS = [
    ({"model": "anthropic/claude-sonnet"}, ["--model", "anthropic/claude-sonnet"]),
    ({"thinking": "high"}, ["--thinking", "high"]),
    ({"tools": ["read", "bash"]}, ["--tools", "read,bash"]),
    ({"exclude_tools": ["write", "edit"]}, ["--exclude-tools", "write,edit"]),
    ({"context_files": False}, ["--no-context-files"]),
    ({"skill_discovery": False}, ["--no-skills"]),
    ({"prompt_templates": False}, ["--no-prompt-templates"]),
    ({"mcp": False}, ["--no-mcp"]),
    ({"session_dir": "/pi/sessions"}, ["--session-dir", "/pi/sessions"]),
]


@pytest.mark.parametrize("target", ["terminal", "headless"])
@pytest.mark.parametrize(("row", "flags"), ROWS)
def test_each_pi_row_in_both_modes(row, flags, target):
    got = compose.compose(values(target=target, **row),
                          ctx(brief="go", chosen=frozenset(row)))
    start = 2 if target == "terminal" else 3
    assert list(got.argv[start + 1:start + 1 + len(flags)]) == flags


def test_the_order_covers_every_row_pi_s_catalog_spells():
    spelled = {name for name, row in catalog.load("pi").rows.items()
               if name not in catalog.launcher() and not row.retired}
    assert spelled == {*pi.ORDER, pi.TRUST_ROW}


def test_extra_flags_go_after_the_rows_and_before_the_message():
    got = compose.compose(values(extra_flags=["--offline"], off_posture=True),
                          ctx(brief="hi"))
    assert list(got.argv[-4:-1]) == ["--offline", "--", pi.FIRST_TURN_LINE]


def test_turns_additions_load_the_extension_after_the_seat():
    got = compose.compose(values(), ctx(modules=frozenset({"turns"}), additions=TURNS))
    assert list(got.argv) == ["pi", *HEAD, *SEAT, "-e", EXT]
    assert got.env["MOXI_TURNS_ENDPOINT"] == "moxi-turns-endpoint"


def test_the_seat_prompt_file_holds_the_instructions():
    got = compose.compose(values(), ctx(instructions="be brief"))
    assert "be brief" in got.prompt_file.text


def test_compaction_off_with_turns_stamps_the_control_and_counts_controlled():
    got = compose.compose(values(), ctx(modules=frozenset({"turns"}), additions=TURNS,
                                        compaction_enabled=False))
    assert got.env["MOXI_TURNS_PI_COMPACTION"] == "off"
    assert got.compaction_controlled
    assert not got.warnings


def test_compaction_off_without_turns_warns_and_goes_ahead():
    got = compose.compose(values(), ctx(compaction_enabled=False))
    assert not got.compaction_controlled
    assert got.warnings == ("compaction stays on: pi has no per-run control Moxi knows",)


UNSERVED = ("a headless Pi launch would run unguarded: turns can't serve a Pi run's "
            "endpoint on this system")


def test_a_headless_launch_where_turns_can_t_serve_pi_is_refused_at_start():
    with pytest.raises(NotYet) as refused:
        compose.compose(values(target="headless"),
                        ctx(brief="go", modules=frozenset({"turns"}), additions=TURNS,
                            pi_leg=False))
    assert refused.value.problem == UNSERVED
    assert refused.value.hint == ("launch Pi in a terminal or a slot, where it runs with "
                                  "turns' notice")


def test_terminal_and_slot_launches_run_where_turns_can_t_serve_pi():
    for target in ("terminal", "slot"):
        got = compose.compose(values(target=target),
                              ctx(modules=frozenset({"turns"}), additions=TURNS,
                                  pi_leg=False))
        assert got.mode == "interactive"


def test_a_headless_launch_where_turns_serves_pi_runs():
    got = compose.compose(values(target="headless"),
                          ctx(brief="go", modules=frozenset({"turns"}), additions=TURNS,
                              pi_leg=True))
    assert got.mode == "print" and "-e" in got.argv


@pytest.mark.parametrize(("api", "expected"), [
    (SimpleNamespace(pi_leg_available=lambda: True), True),
    (SimpleNamespace(pi_leg_available=lambda: False), False),
    (SimpleNamespace(), False),
    (None, False),
])
def test_the_leg_question_is_turns_own(monkeypatch, api, expected):
    monkeypatch.setattr(first_mod, "turns_api", lambda quiet=False: api)
    assert compose.pi_leg_available() is expected


def test_context_asks_turns_for_pi_s_additions_and_its_leg_when_headless(monkeypatch):
    asked = []

    def additions(harness, **kwargs):
        asked.append(harness)
        return SimpleNamespace(argv=["-e", EXT], env={}, notes=())

    api = SimpleNamespace(launch_additions=additions, pi_leg_available=lambda: False)
    monkeypatch.setattr(first_mod, "turns_api", lambda quiet=False: api)
    got = compose.context(values(target="headless"), request_id="r1", session_id=SID,
                          modules=frozenset({"turns"}), env={})
    assert asked == ["pi"]
    assert got.additions.argv == ("-e", EXT)
    assert got.pi_leg is False
    terminal = compose.context(values(), request_id="r1", session_id=SID,
                               modules=frozenset({"turns"}), env={})
    assert terminal.pi_leg is None


def test_a_skills_row_is_refused():
    with pytest.raises(NotYet):
        compose.compose(values(skills=["review"]), ctx())


def test_the_build_mints_a_pi_session_id(monkeypatch):
    monkeypatch.setattr(compose, "installed", lambda: frozenset())
    request = SimpleNamespace(request_id="r9", session_id=None, actor="ann")
    resolved = SimpleNamespace(values=values(), mode=None, chosen=())
    got = compose.build(request, resolved, env={}, modules=frozenset())
    minted = got.argv[got.argv.index("--session-id") + 1]
    assert len(minted) == 36
    assert "session_id" not in got.values


def test_a_named_launch_runs_through_comms_pi_wrapper():
    got = compose.compose(values(identity="worker", scope="proj"),
                          ctx(modules=frozenset({"comms", "turns"}), additions=TURNS))
    assert list(got.argv) == ["moxi", "comms", "pi", "--name", "worker",
                              "--scope", "proj", "--session-id", SID,
                              "--", *SEAT]
    assert "MOXI_TURNS_ENDPOINT" not in got.env
    assert not got.warnings


def test_a_named_launch_without_comms_warns_that_the_identity_is_ignored():
    got = compose.compose(values(identity="worker"), ctx(modules=frozenset({"turns"}),
                                                       additions=TURNS))
    assert got.warnings == ("identity worker is ignored: comms is not installed",)
    assert list(got.argv[:2]) == ["pi", "--session-id"]


def test_a_named_fork_keeps_its_fork_word_for_the_wrapper():
    parent = str(Path("/agent/sessions/--work--/2026_parent.jsonl"))
    got = compose.compose(values(identity="worker"),
                          ctx(modules=frozenset({"comms", "turns"}), additions=TURNS,
                              fork_of="parent-session", pi_fork_file=parent))
    tail = got.argv[got.argv.index("--") + 1:]
    assert "--fork" in tail and parent in tail
    assert "--session-id" not in tail


def test_a_named_headless_launch_gives_the_wrapper_its_headless_flags():
    got = compose.compose(values(target="headless", identity="worker"),
                          ctx(brief="fix it", modules=frozenset({"comms", "turns"}),
                              additions=TURNS, pi_leg=True))
    assert got.mode == "print"
    assert list(got.argv[:5]) == ["moxi", "comms", "pi", "--name", "worker"]
    assert "--headless" in got.argv and "--brief" in got.argv
    assert got.argv[got.argv.index("--") + 1] == "--append-system-prompt"
    assert "-p" not in got.argv
    assert got.argv[got.argv.index("--brief") + 1].endswith("fix it")
