"""A session started in the cloud from the launcher's page: `/api/targets`' `cloud_offered`
and `/api/cloud-start`, with cloud's start API stood in for through the handlers' seam, so no
test starts a session in the cloud."""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest
from test_page import get, post

from moxi_launcher import pagehandlers, slots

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
    # Installed cloud offers interface 1 only, so asking for another is a load that fails.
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
