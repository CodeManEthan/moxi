"""A session started in the cloud from the launcher's page: `/api/targets`' `cloud_offered`
and `cloud_notes_offered`, `/api/cloud-notes` and `/api/cloud-start`, with cloud's API stood
in for through the handlers' two seams, so no test starts a session in the cloud."""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest
from test_page import get, post

from moxi_launcher import page, pagehandlers, slots

PROJECT_LINE = SimpleNamespace(piece="project", state="done", text="shop, on GitHub")
LOADOUT_LINE = SimpleNamespace(piece="loadout", state="warning",
                               text="not pushed since its last change")
MEMORY_LINE = SimpleNamespace(piece="memory", state="skipped", text="not installed")
LINK = "https://claude.ai/code/new?environment=env_1"


class FakeCloud:
    """cloud's API as the launcher reads it: `start`, which records each call and answers
    the `Started` it is given, or raises it."""

    def __init__(self, answer=None):
        self.calls: list[dict] = []
        self.answer = answer if answer is not None else started()

    def start(self, **kw):
        self.calls.append(kw)
        if isinstance(self.answer, BaseException):
            raise self.answer
        return self.answer


def started(**fields):
    """A `Started` that went ahead, with one field cloud's design doesn't name, which the
    launcher ignores."""
    base = dict(ok=True, how="link", project="shop", data_repos=[],
                lines=[PROJECT_LINE, LOADOUT_LINE, MEMORY_LINE], link=LINK, session=None,
                output=None, refused=None, code=None, later_field="ignored")
    return SimpleNamespace(**{**base, **fields})


@pytest.fixture(autouse=True)
def fresh_handlers(monkeypatch):
    """Each test logs each failure class anew and reads no module as installed."""
    monkeypatch.setattr(pagehandlers, "_logged", set())
    monkeypatch.setattr(slots, "links", lambda name: False)


@pytest.fixture
def cloud(monkeypatch):
    fake = FakeCloud()
    monkeypatch.setattr(pagehandlers, "_cloud_api", lambda: (fake, None))
    return fake


def cloud_start(body: dict) -> dict:
    status, said = post("/api/cloud-start", body)
    assert status == 200, said
    return said


def targets() -> dict:
    status, said, _ = get("/api/targets")
    assert status == 200
    return said


# --- cloud absent, or installed and not loading ---------------------------------------------

def test_without_cloud_targets_offer_none_and_a_start_is_refused_no_cloud():
    assert pagehandlers._load_cloud() == (None, None)
    assert targets()["cloud_offered"] is False
    said = cloud_start({"project": "shop", "task": "fix the cart"})
    assert said == {"refused": {"code": "no-cloud", "row": None,
                                "problem": "cloud is not installed",
                                "hint": "moxi install cloud"},
                    "lines": [], "link": None, "project": None}


def test_installed_cloud_loads_at_the_interface_the_launcher_reads(monkeypatch):
    monkeypatch.setattr(slots, "links", lambda name: name == "cloud")
    cloud, reason = pagehandlers._load_cloud()
    assert reason is None
    assert callable(cloud.start)


def test_cloud_that_does_not_load_offers_none_and_says_why(monkeypatch):
    monkeypatch.setattr(slots, "links", lambda name: name == "cloud")
    # Installed cloud offers no interface 99, so asking for it is a load that fails.
    monkeypatch.setattr(pagehandlers, "CLOUD_INTERFACE", 99)
    _, reason = pagehandlers._load_cloud()
    assert reason
    assert targets()["cloud_offered"] is False
    said = cloud_start({"project": "shop"})
    assert said["refused"]["code"] == "cloud-unloaded"
    assert said["refused"]["problem"] == pagehandlers.CLOUD_UNLOADED[1].format(reason)
    assert said["lines"] == [] and said["link"] is None


def test_the_load_reason_reaches_the_refusal(monkeypatch):
    monkeypatch.setattr(pagehandlers, "_cloud_api", lambda: (None, "it offers interface 2"))
    assert targets()["cloud_offered"] is False
    refused = cloud_start({"project": "shop"})["refused"]
    assert refused["problem"] == "cloud is installed but does not load: it offers interface 2"
    assert refused["hint"] == "run moxi doctor cloud to see what is wrong"


# --- cloud loaded -----------------------------------------------------------------------------

def test_with_cloud_targets_offer_it(cloud):
    assert targets()["cloud_offered"] is True
    assert cloud.calls == []


def test_a_project_starts_by_its_key_for_a_link(cloud):
    said = cloud_start({"project": "shop", "task": "fix the cart"})
    assert cloud.calls == [{"key": "shop", "task": "fix the cart", "how": "link"}]
    assert said == {"refused": None, "link": LINK, "project": "shop", "lines": [
        {"piece": "project", "state": "done", "text": "shop, on GitHub"},
        {"piece": "loadout", "state": "warning", "text": "not pushed since its last change"},
        {"piece": "memory", "state": "skipped", "text": "not installed"}]}


def test_a_cwd_starts_by_its_root_with_home_expanded(cloud):
    cloud_start({"cwd": "~/work/shop", "scratch": False, "task": "fix the cart"})
    assert cloud.calls == [{"root": os.path.join(os.path.expanduser("~"), "work", "shop"),
                            "task": "fix the cart", "how": "link"}]


def test_an_empty_box_sends_no_task(cloud):
    cloud_start({"project": "shop", "task": ""})
    cloud_start({"project": "shop"})
    assert [call["task"] for call in cloud.calls] == [None, None]


def test_every_call_asks_for_a_link(cloud):
    for body in ({"project": "shop"}, {"cwd": os.path.abspath("shop")},
                 {"project": "shop", "task": "go"}):
        cloud_start(body)
    assert [call["how"] for call in cloud.calls] == ["link"] * 3


def test_a_how_in_the_body_is_refused_before_cloud_is_asked(cloud):
    status, _ = post("/api/cloud-start", {"project": "shop", "how": "cli"})
    assert status == 400 and cloud.calls == []


def test_a_line_missing_a_field_reads_it_as_empty(cloud):
    cloud.answer = started(lines=[SimpleNamespace(piece="project", text="shop"),
                                  SimpleNamespace(piece=3, state="done", text=None)])
    assert cloud_start({"project": "shop"})["lines"] == [
        {"piece": "project", "state": "", "text": "shop"},
        {"piece": "", "state": "done", "text": ""}]


# --- refused --------------------------------------------------------------------------------

def test_clouds_refusal_comes_after_its_lines_with_no_link(cloud):
    cloud.answer = started(ok=False, link=None, lines=[PROJECT_LINE],
                           refused="origin: not on GitHub, so a cloud session can't clone it",
                           code="not-github")
    said = cloud_start({"project": "shop"})
    assert said == {
        "refused": {"code": "cloud-refused", "row": None,
                    "problem": "origin: not on GitHub, so a cloud session can't clone it",
                    "hint": ""},
        "lines": [{"piece": "project", "state": "done", "text": "shop, on GitHub"}],
        "link": None, "project": "shop"}


def test_a_refusal_with_no_line_says_cloud_gave_none(cloud):
    cloud.answer = started(ok=False, link=None, lines=[], refused=None)
    assert cloud_start({"project": "shop"})["refused"]["problem"] == pagehandlers.CLOUD_NO_LINE


@pytest.mark.parametrize(("body", "row"), [
    ({"scratch": True}, "scratch"),
    ({"scratch": True, "project": "shop"}, "scratch"),
    ({"project": "shop", "cwd": "/work/shop"}, None),
    ({}, None),
    ({"project": "", "cwd": ""}, None),
    ({"cwd": "work/shop"}, "cwd"),
])
def test_a_place_cloud_cant_take_is_refused_before_it_is_asked(cloud, body, row):
    refused = cloud_start({**body, "task": "fix the cart"})["refused"]
    assert (refused["code"], refused["row"]) == ("bad-value", row)
    assert cloud.calls == []


def test_scratch_says_why(cloud):
    assert cloud_start({"scratch": True})["refused"]["problem"] == pagehandlers.NO_SCRATCH


def test_an_exception_from_cloud_is_the_unexpected_refusal(cloud):
    cloud.answer = RuntimeError("/home/someone/private")
    said = cloud_start({"project": "shop"})
    assert said["refused"]["code"] == "error"
    assert said["refused"]["problem"] == pagehandlers.UNEXPECTED.format("RuntimeError")
    assert "someone" not in str(said)
    assert said["lines"] == [] and said["link"] is None


# --- the notes a cloud start picks ----------------------------------------------------------

OWN = SimpleNamespace(name="shop", label="shop", own=True, pickable=True, reason="")
BOOKS = SimpleNamespace(name="books", label="books", own=False, pickable=True, reason="")
DOCS = SimpleNamespace(name="docs", label="docs", own=False, pickable=False,
                       reason="never exported")


class FakeNotesCloud(FakeCloud):
    """cloud's API at interface 2: `start` as at 1, and `notes_choices`, which records each
    call and answers the choices it is given, or raises them. Its `start` refuses a name it
    doesn't list as pickable, after the notes line, as cloud does."""

    def __init__(self, answer=None):
        super().__init__(answer)
        self.asked: list[dict] = []
        self.choices = SimpleNamespace(available=True, reason="", place_refused=None,
                                       choices=(OWN, BOOKS, DOCS), later_field="ignored")

    def notes_choices(self, **kw):
        self.asked.append(kw)
        if isinstance(self.choices, BaseException):
            raise self.choices
        return self.choices

    def start(self, **kw):
        pickable = {c.name for c in self.choices.choices if c.pickable and not c.own}
        for name in kw.get("notes", ()):
            if name not in pickable:
                self.calls.append(kw)
                return started(ok=False, link=None, refused=f"notes: {name} can't be picked",
                               lines=[PROJECT_LINE, SimpleNamespace(
                                   piece="notes", state="warning", text=f"{name}: not pickable")])
        return super().start(**kw)


@pytest.fixture
def cloud_at_1(monkeypatch):
    fake = FakeCloud()
    monkeypatch.setattr(pagehandlers, "_cloud_api", lambda: (fake, None))
    monkeypatch.setattr(pagehandlers, "_cloud_notes_api", lambda: None)
    return fake


@pytest.fixture
def cloud_at_2(monkeypatch):
    fake = FakeNotesCloud()
    monkeypatch.setattr(pagehandlers, "_cloud_api", lambda: (fake, None))
    monkeypatch.setattr(pagehandlers, "_cloud_notes_api", lambda: fake)
    return fake


def notes_read(query: str) -> dict:
    status, said, _ = get("/api/cloud-notes", query)
    assert status == 200, said
    return said


NOT_OFFERED = {"state": "up", "detail": None, "offered": False, "available": False,
               "reason": "", "place_refused": None, "choices": [], "refused": None}


def test_without_cloud_no_notes_are_offered_and_a_notes_pick_is_refused_no_cloud():
    assert pagehandlers._load_cloud_notes() is None
    assert targets()["cloud_notes_offered"] is False
    assert notes_read("project=shop") == NOT_OFFERED
    said = cloud_start({"project": "shop", "notes": ["books"]})
    assert said["refused"]["code"] == "no-cloud"


def test_installed_cloud_loads_at_the_notes_interface(monkeypatch):
    monkeypatch.setattr(slots, "links", lambda name: name == "cloud")
    cloud = pagehandlers._load_cloud_notes()
    assert callable(cloud.notes_choices)
    assert targets()["cloud_notes_offered"] is True


def test_cloud_at_1_offers_cloud_and_no_notes(cloud_at_1):
    said = targets()
    assert (said["cloud_offered"], said["cloud_notes_offered"]) == (True, False)
    assert notes_read("project=shop") == NOT_OFFERED


def test_cloud_at_1_starts_with_no_notes_arguments(cloud_at_1):
    cloud_start({"project": "shop", "task": "go"})
    cloud_start({"project": "shop", "notes": [], "own_notes": True})
    assert cloud_at_1.calls == [{"key": "shop", "task": "go", "how": "link"},
                                {"key": "shop", "task": None, "how": "link"}]


@pytest.mark.parametrize("body", [{"notes": ["books"]}, {"own_notes": False}])
def test_cloud_at_1_refuses_a_notes_pick_before_start(cloud_at_1, body):
    said = cloud_start({"project": "shop", **body})
    assert said == {"refused": {"code": "no-cloud-notes", "row": None,
                                "problem": "this cloud can't take a notes pick",
                                "hint": "update cloud to pick notes at launch"},
                    "lines": [], "link": None, "project": None}
    assert cloud_at_1.calls == []


def test_cloud_at_2_offers_notes(cloud_at_2):
    assert targets()["cloud_notes_offered"] is True
    assert cloud_at_2.asked == []


def test_the_notes_read_passes_clouds_choices_on_in_order(cloud_at_2):
    said = notes_read("project=shop")
    assert cloud_at_2.asked == [{"key": "shop"}]
    assert said == {"state": "up", "detail": None, "offered": True, "available": True,
                    "reason": "", "place_refused": None, "refused": None, "choices": [
                        {"name": "shop", "label": "shop", "own": True, "pickable": True,
                         "reason": ""},
                        {"name": "books", "label": "books", "own": False, "pickable": True,
                         "reason": ""},
                        {"name": "docs", "label": "docs", "own": False, "pickable": False,
                         "reason": "never exported"}]}


def test_the_notes_read_of_a_folder_asks_by_its_expanded_root(cloud_at_2):
    notes_read("cwd=~/work/shop")
    assert cloud_at_2.asked == [{"root": os.path.join(os.path.expanduser("~"), "work", "shop")}]


def test_notes_unavailable_and_a_refused_place_come_through(cloud_at_2):
    cloud_at_2.choices = SimpleNamespace(available=False, reason="notes is not installed",
                                         place_refused=None, choices=())
    said = notes_read("project=shop")
    assert (said["available"], said["reason"], said["choices"]) == (
        False, "notes is not installed", [])
    cloud_at_2.choices = SimpleNamespace(available=True, reason="",
                                         place_refused="this is the notes repo", choices=())
    assert notes_read("project=notes")["place_refused"] == "this is the notes repo"


def test_a_choice_missing_a_field_reads_it_as_empty_or_false(cloud_at_2):
    cloud_at_2.choices = SimpleNamespace(choices=[SimpleNamespace(name="books"),
                                                  SimpleNamespace(label=3, own="yes")])
    said = notes_read("project=shop")
    assert (said["available"], said["reason"], said["place_refused"]) == (False, "", None)
    assert said["choices"] == [
        {"name": "books", "label": "", "own": False, "pickable": False, "reason": ""},
        {"name": "", "label": "", "own": False, "pickable": False, "reason": ""}]


def test_a_start_passes_the_notes_in_order_each_once(cloud_at_2):
    cards = SimpleNamespace(name="cards", label="cards", own=False, pickable=True, reason="")
    cloud_at_2.choices = SimpleNamespace(available=True, choices=(OWN, BOOKS, cards))
    assert cloud_start({"project": "shop", "notes": ["cards", "books", "cards"]})["link"] == LINK
    assert cloud_at_2.calls == [{"key": "shop", "task": None, "how": "link",
                                 "notes": ["cards", "books"]}]


def test_a_start_picks_books_and_leaves_its_own_out(cloud_at_2):
    cloud_start({"project": "shop", "notes": ["books"], "own_notes": False})
    cloud_start({"project": "shop", "notes": ["books"], "own_notes": True})
    cloud_start({"project": "shop", "own_notes": False})
    assert cloud_at_2.calls == [
        {"key": "shop", "task": None, "how": "link", "notes": ["books"], "own_notes": False},
        {"key": "shop", "task": None, "how": "link", "notes": ["books"]},
        {"key": "shop", "task": None, "how": "link", "own_notes": False}]


def test_a_start_with_neither_field_has_no_notes_arguments(cloud_at_2):
    cloud_start({"project": "shop"})
    cloud_start({"project": "shop", "notes": []})
    assert cloud_at_2.calls == [{"key": "shop", "task": None, "how": "link"}] * 2


@pytest.mark.parametrize(("place", "row"), [
    ({"scratch": True}, "scratch"),
    ({"project": "shop", "cwd": "/work/shop"}, None),
    ({}, None),
    ({"cwd": "work/shop"}, "cwd"),
])
def test_a_place_cloud_cant_take_is_refused_on_both_routes_first(cloud_at_2, place, row):
    started_said = cloud_start({**place, "notes": ["books"]})["refused"]
    query = "&".join(f"{key}={'true' if value is True else value}"
                     for key, value in place.items())
    read = notes_read(query)
    assert (started_said["code"], started_said["row"]) == ("bad-value", row)
    assert (read["refused"]["code"], read["refused"]["row"]) == ("bad-value", row)
    assert (read["state"], read["offered"], read["choices"]) == ("up", True, [])
    assert cloud_at_2.calls == [] and cloud_at_2.asked == []


def test_a_name_cloud_cant_give_is_its_refusal_after_the_notes_lines(cloud_at_2):
    said = cloud_start({"project": "shop", "notes": ["docs"]})
    assert said == {
        "refused": {"code": "cloud-refused", "row": None,
                    "problem": "notes: docs can't be picked", "hint": ""},
        "lines": [{"piece": "project", "state": "done", "text": "shop, on GitHub"},
                  {"piece": "notes", "state": "warning", "text": "docs: not pickable"}],
        "link": None, "project": "shop"}


def test_an_exception_from_notes_choices_is_a_failed_read(cloud_at_2):
    cloud_at_2.choices = RuntimeError("/home/someone/private")
    said = notes_read("project=shop")
    assert said["state"] == "failed"
    assert said["refused"]["code"] == "error"
    assert said["detail"] == pagehandlers.UNEXPECTED.format("RuntimeError")
    assert said["choices"] == [] and "someone" not in str(said)


def test_over_notes_max_names_is_refused_by_the_body_check(cloud_at_2):
    names = [f"n{at}" for at in range(page.NOTES_MAX + 1)]
    status, _ = post("/api/cloud-start", {"project": "shop", "notes": names})
    assert status == 400 and cloud_at_2.calls == []
    status, _ = post("/api/cloud-start", {"project": "shop", "notes": ["x" * 129]})
    assert status == 400 and cloud_at_2.calls == []
