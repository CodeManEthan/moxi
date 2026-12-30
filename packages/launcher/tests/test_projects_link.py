"""The Projects contribution for a lead's launch settings."""

from __future__ import annotations

import io
import json
import sys
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from moxi import modules
from moxi.cli import dispatch

from moxi_launcher import allow, catalog, cli, handoffs, presets, projects_link, slots

LEAD = "orchard-guide"
SET_UP, WARN, RESTART = "set_up", "warn_at", "recycle_at_limit"
SEAT = '[seat.orchard-guide]\nidentity = "orchard-guide"\n'


@pytest.fixture(autouse=True)
def links_here(monkeypatch):
    monkeypatch.setattr(catalog, "slots_here", lambda: True)
    comms = SimpleNamespace(identity_state=lambda *args, **kwargs: SimpleNamespace(state="free"))
    monkeypatch.setattr(presets, "comms_api", lambda: comms)
    return comms


def write(text: str) -> None:
    path = presets.path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def questions(**fields):
    return {question["key"]: question for question in projects_link.questions(
        {"key": "orchard", "lead": LEAD, **fields})}


def test_the_launcher_declares_a_projects_questions_link():
    (entry,) = [entry for entry in modules.extensions("moxi.projects")
                if entry.name == "launcher"]
    assert entry.target == "moxi_launcher.projects_link"
    assert projects_link.INTERFACE == 3
    assert projects_link.ASKS_ON_SET is True


def test_a_new_lead_sees_the_shipped_suggestions():
    found = questions()
    assert list(found) == [SET_UP, WARN, RESTART]
    assert found[SET_UP]["suggested"] == "yes"
    assert found[WARN]["suggested"] == "2x"
    assert found[WARN]["choices"] == ["off", "20%", "30%", "40%", "50%", "60%", "2x"]
    assert found[RESTART]["suggested"] == "no"
    for row in (WARN, RESTART):
        assert found[row]["after"] == [SET_UP, "yes"]
    assert all(LEAD in question["text"] for question in found.values())
    assert not presets.path().exists()


@pytest.mark.parametrize("mark", ["25%", "1.5x"])
def test_a_mark_outside_the_list_is_a_choice(mark):
    write(f'[defaults]\nwarn_at = "{mark}"\nrecycle_at_limit = "relaunch"\n')
    found = questions()
    assert found[WARN]["suggested"] == mark
    assert mark in found[WARN]["choices"]
    assert found[RESTART]["suggested"] == "yes"


def test_an_unknown_default_mark_suggests_off():
    write('[defaults]\nwarn_at = "100%"\n')
    assert questions()[WARN]["suggested"] == "off"


@pytest.mark.parametrize("lead", [None, "", "bob@acme", "robot/lead"])
def test_missing_or_invalid_leads_are_not_asked(lead):
    assert questions(lead=lead) == {}


@pytest.mark.parametrize("state", ["reserved", "retired"])
def test_a_name_comms_will_never_bind_is_not_asked(links_here, state):
    links_here.identity_state = lambda *args, **kwargs: SimpleNamespace(state=state)
    assert questions() == {}


def test_a_running_lead_can_be_asked(links_here):
    links_here.identity_state = lambda *args, **kwargs: SimpleNamespace(state="held")
    assert list(questions()) == [SET_UP, WARN, RESTART]


@pytest.mark.parametrize(("changed", "expected"), [
    ([], []),
    (["root"], []),
    (["lead"], [SET_UP, WARN, RESTART]),
])
def test_a_set_asks_only_when_it_changes_the_lead(changed, expected):
    assert list(questions(changed=changed)) == expected


@pytest.mark.parametrize(("before", "expected"), [
    (SEAT, [SET_UP, WARN, RESTART]),
    (SEAT + 'warn_at = "30%"\n', [SET_UP, RESTART]),
    (SEAT + 'recycle_at_limit = "off"\n', [SET_UP, WARN]),
    (SEAT + 'warn_at = "30%"\nrecycle_at_limit = "off"\n', []),
    (SEAT + 'target = "terminal"\n', [SET_UP, WARN]),
    (SEAT + 'target = "slot"\n', [SET_UP, WARN, RESTART]),
    (SEAT + 'scratch = true\n', [SET_UP, WARN]),
    (SEAT + 'harness = "codex"\n', [SET_UP, WARN]),
    ('[defaults]\nharness = "codex"\n', [SET_UP, WARN]),
    (SEAT + '[seat.other]\nidentity = "orchard-guide"\n', []),
    (SEAT.replace('"orchard-guide"', '"other"'), []),
])
def test_the_questions_follow_the_seat_and_harness(before, expected):
    write(before)
    found = questions()
    assert list(found) == expected
    if WARN in found:
        assert found[WARN]["suggested"] == ("2x" if "scratch = true" in before else "off")


@pytest.mark.parametrize(("missing", "expected"), [
    ("comms", []),
    ("usage", []),
    ("turns", [SET_UP, WARN]),
])
def test_the_questions_follow_the_installed_modules(monkeypatch, missing, expected):
    available = slots.links
    monkeypatch.setattr(slots, "links", lambda name: name != missing and available(name))
    assert list(questions()) == expected


def test_slots_unsupported_here_leaves_out_the_restart(monkeypatch):
    monkeypatch.setattr(catalog, "slots_here", lambda: False)
    assert list(questions()) == [SET_UP, WARN]


@pytest.mark.parametrize(("before", "slot", "fields"), [
    ("", True, "identity=orchard-guide project=orchard warn_at=2x recycle_at_limit=off"),
    ('[defaults]\nrecycle_at_limit = "relaunch"\n', True,
     "identity=orchard-guide project=orchard warn_at=2x recycle_at_limit=relaunch target=slot"),
    (SEAT, False, "project=orchard warn_at=off"),
    (SEAT + 'project = "other"\nwarn_at = "30%"\n', True, "recycle_at_limit=off"),
    (SEAT + 'target = "slot"\nwarn_at = "30%"\n\n[defaults]\nrecycle_at_limit = "relaunch"\n',
     True, "project=orchard recycle_at_limit=relaunch"),
])
def test_the_later_command_lists_only_rows_the_offer_can_add(monkeypatch, before, slot, fields):
    write(before)
    monkeypatch.setattr(catalog, "slots_here", lambda: slot)
    assert questions()[SET_UP]["later"] == f"moxi launcher presets set seat {LEAD} {fields}"
    assert presets.path().read_text(encoding="utf-8") == before


@pytest.fixture
def project(monkeypatch, tmp_path):
    current = SimpleNamespace(key="orchard", lead=LEAD, root=str(tmp_path))
    monkeypatch.setattr(presets, "_get_project", lambda *args: current)
    monkeypatch.setattr(handoffs, "handoff_dir", lambda *args, **kwargs: tmp_path / "handoffs")
    return current


@pytest.mark.parametrize("choice", ["yes", "no"])
def test_answering_the_setup_question_writes_no_seat(project, choice):
    assert projects_link.answer(project, SET_UP, choice) is None
    assert not presets.path().exists()


@pytest.mark.parametrize(("choice", "restart_rows", "note"), [
    ("yes", {"recycle_at_limit": "relaunch", "target": "slot"}, "restarts itself, in a slot."),
    ("no", {"recycle_at_limit": "off"}, "self-restart is off."),
])
def test_confirmed_settings_are_written_even_when_they_match_defaults(
    project, choice, restart_rows, note,
):
    write('[defaults]\nwarn_at = "30%"\nrecycle_at_limit = "off"\n')
    warning = projects_link.answer(project, WARN, "30%")
    restart = projects_link.answer(project, RESTART, choice)

    assert f"{LEAD} is warned at 30% (seat {LEAD})." in warning
    assert note in restart
    assert restart.endswith("a session running now keeps what it started with.")
    assert "under Agents" not in warning + restart
    found = presets.read()
    assert found.seats[LEAD].values == {
        "identity": LEAD, "project": "orchard", "warn_at": "30%", **restart_rows,
    }
    assert found.projects == {}


def test_a_yes_with_warning_off_arms_restart_without_a_prompt(project):
    assert "context warning is off" in projects_link.answer(project, WARN, "off")
    said = projects_link.answer(project, RESTART, "yes")
    assert "may restart itself, but nothing tells it when, since its warning is off." in said
    assert presets.read().seats[LEAD].values["recycle_at_limit"] == "relaunch"


def test_a_yes_reports_when_handoffs_have_no_place_to_go(monkeypatch, project):
    def no_handoffs(cwd, *, notes_dir, env, create, create_own):
        assert cwd == project.root
        assert not create and not create_own
        raise handoffs.NoNotesDir(cwd)

    monkeypatch.setattr(handoffs, "handoff_dir", no_handoffs)
    said = projects_link.answer(project, RESTART, "yes")
    assert "has no handoffs/ to read from" in said
    assert presets.read().seats[LEAD].values["recycle_at_limit"] == "relaunch"


def test_answers_keep_other_bytes_and_the_seats_first_project(project):
    before = ("# Launcher settings\n[defaults]\nwarn_at='25%'  # preferred\n\n"
              "[seat.field-guide]  # this is the lead\nidentity='orchard-guide'\n"
              "project='first-orchard'  # keep\n\n"
              "# Another seat\n[seat.packer]\nidentity = 'packer'\n")
    write(before)
    assert "seat field-guide" in projects_link.answer(project, WARN, "25%")
    projects_link.answer(project, RESTART, "no")

    assert presets.path().read_bytes() == before.encode("utf-8").replace(
        b"  # keep\n", b'  # keep\nwarn_at = "25%"\nrecycle_at_limit = "off"\n')
    assert questions(key="second-orchard") == {}


@pytest.mark.parametrize(("defaults", "scope"), [
    ("", "lab"),
    ('[defaults]\nscope = "lab"\n\n', "global"),
    ('[defaults]\nscope = "lab"\n\n', "Lab"),
])
def test_the_offer_and_answers_use_the_leads_scope(project, defaults, scope):
    other = SEAT + f'scope = "{scope}"\n'
    write(defaults + other)
    assert questions() == {}
    assert "no longer available" in projects_link.answer(project, WARN, "30%")
    assert "no longer available" in projects_link.answer(project, RESTART, "yes")
    assert presets.path().read_bytes() == (defaults + other).encode("utf-8")

    other = other.replace("[seat.orchard-guide]", "[seat.other-guide]")
    before = defaults + other + "\n"
    write(before)
    assert f"seat {LEAD} identity={LEAD} project=orchard" in questions()[SET_UP]["later"]

    write(before + SEAT)
    assert list(questions()) == [SET_UP, WARN, RESTART]
    assert f"seat {LEAD} project=orchard" in questions()[SET_UP]["later"]
    assert f"is warned at 30% (seat {LEAD})" in projects_link.answer(project, WARN, "30%")
    assert "restarts itself, in a slot" in projects_link.answer(project, RESTART, "yes")
    assert presets.path().read_bytes() == (
        before + SEAT + 'project = "orchard"\nwarn_at = "30%"\n'
        'recycle_at_limit = "relaunch"\ntarget = "slot"\n'
    ).encode("utf-8")


@pytest.mark.parametrize(("key", "value", "held", "note"), [
    (WARN, "30%", 'warn_at = "40%"\n', "already set"),
    (RESTART, "yes", 'recycle_at_limit = "off"\n', "already set"),
    (RESTART, "yes", 'target = "terminal"\n', "no longer offered"),
    (WARN, "30%", '[seat.other]\nidentity = "orchard-guide"\n', "no longer available"),
])
def test_an_answer_checks_the_latest_seats_under_the_save_lock(
    monkeypatch, project, key, value, held, note,
):
    write(SEAT)
    assert key in questions()
    edit_toml = presets.files.edit_toml

    @contextmanager
    def changed_before_lock(file):
        write(SEAT + held)
        with edit_toml(file) as doc:
            yield doc

    monkeypatch.setattr(presets.files, "edit_toml", changed_before_lock)
    assert note in projects_link.answer(project, key, value)
    assert presets.path().read_text(encoding="utf-8") == SEAT + held


class Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.fixture
def project_door(monkeypatch, tmp_path):
    extensions = modules.extensions

    def only_launcher(group, **options):
        found = extensions(group, **options)
        if group == "moxi.projects":
            return [entry for entry in found if entry.name == "launcher"]
        return found

    monkeypatch.setattr(modules, "extensions", only_launcher)
    return ["add", "orchard", "--lead", LEAD, "--root", str(tmp_path)]


@pytest.mark.parametrize("verb", ["add", "set"])
def test_a_terminal_offers_settings_a_seat_launch_uses(
    monkeypatch, capsys, project_door, verb,
):
    if verb == "set":
        assert dispatch("projects", ["add", "orchard", "--root", project_door[-1], "--json"]) == 0
        capsys.readouterr()
        project_door = ["set", "orchard", "--lead", LEAD]
    out = Tty()
    monkeypatch.setattr(sys, "stdin", Tty("yes\n30%\nyes\n"))
    monkeypatch.setattr(sys, "stdout", out)
    assert dispatch("projects", project_door) == 0
    assert f"Set up how {LEAD} starts?" in out.getvalue()
    assert f"When should {LEAD} be warned" in out.getvalue()
    assert f"May {LEAD} write a handoff" in out.getvalue()
    err = capsys.readouterr().err
    assert f"{LEAD} is warned at 30%" in err
    assert "a session running now keeps what it started with." in err
    assert "under Agents" not in err

    start = presets.resolve(presets.Request(seat=LEAD))
    assert start.preset_name == LEAD and start.project_key == "orchard"
    assert start.target == "slot"
    assert start.values[WARN] == "30%" and start.values[RESTART] == "relaunch"


def test_a_json_add_names_one_later_command_and_writes_no_seat(capsys, project_door):
    assert dispatch("projects", [*project_door, "--json"]) == 0
    out, err = capsys.readouterr()
    [later] = json.loads(out)["asked"]
    assert later.startswith(f"launcher asks: Set up how {LEAD} starts?")
    assert later.endswith(f"moxi launcher presets set seat {LEAD} identity={LEAD} "
                          "project=orchard warn_at=2x recycle_at_limit=off")
    assert err == f"not asked: {later}\n"
    assert not presets.path().exists()


def test_projects_can_add_a_lead_without_the_launcher_link(monkeypatch, capsys, project_door):
    extensions = modules.extensions
    monkeypatch.setattr(modules, "extensions", lambda group, **options:
                        [] if group == "moxi.projects" else extensions(group, **options))
    assert dispatch("projects", [*project_door, "--json"]) == 0
    out, err = capsys.readouterr()
    assert json.loads(out)["lead"] == LEAD
    assert "asked" not in json.loads(out)
    assert not err and not presets.path().exists()


@pytest.mark.parametrize(("has_projects", "is_person", "expected"), [
    (True, True, True),
    (True, False, False),
    (False, True, False),
])
def test_the_cli_points_a_person_who_types_a_project_lead_to_its_seat(
    monkeypatch, capsys, tmp_path, project_door, has_projects, is_person, expected,
):
    assert dispatch("projects", [*project_door, "--json"]) == 0
    capsys.readouterr()
    write('[seat.field-guide]\nidentity = "orchard-guide"\nwarn_at = "25%"\n')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(allow, "person", lambda: is_person)
    available = modules.available
    monkeypatch.setattr(modules, "available", lambda name: (
        available(name) if name != "projects" else has_projects))
    assert cli.main(["preview", "--json", "--identity", LEAD]) == 0
    start = json.loads(capsys.readouterr().out)
    hint = f"{LEAD} has settings of its own; --seat field-guide starts it with them"
    assert start["warnings"].count(hint) == int(expected)
    assert start["values"][WARN] == "2x"

    assert cli.main(["preview", "--json", "--seat", "field-guide"]) == 0
    start = json.loads(capsys.readouterr().out)
    assert hint not in start["warnings"]
    assert start["values"][WARN] == "25%"
