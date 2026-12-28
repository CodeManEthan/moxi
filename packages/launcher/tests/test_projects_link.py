"""The Projects contribution for a lead's launch settings."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from moxi import modules

from moxi_launcher import catalog, presets, projects_link, slots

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
    path.write_text(text, encoding="utf-8")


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
