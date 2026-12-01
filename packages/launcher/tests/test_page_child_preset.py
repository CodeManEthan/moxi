"""The page contracts for child definitions, attachments and atomic preset saves."""

from __future__ import annotations

import json

import pytest
from test_page import get, post

from moxi_launcher import catalog, children, page, pagehandlers, presets, slots


VALID = {"target": ["slot"], "delivery": "with-prompt", "lifetime": "until-report"}


@pytest.fixture(autouse=True)
def child_install(monkeypatch):
    monkeypatch.setattr(pagehandlers, "_logged", set())
    monkeypatch.setattr(slots, "links", lambda _name: True)
    monkeypatch.setattr(catalog, "slots_here", lambda: True)
    monkeypatch.setattr(children, "_module_entries", lambda entries: list(entries or ()))


def write(text: str) -> None:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


def test_child_definition_create_read_edit_and_remove_use_the_declared_routes():
    status, made = post("/api/child-preset", {"name": "reviewer", "values": VALID})
    assert status == 200 and made["refused"] is None
    child = made["child"]
    assert child["name"] == "reviewer" and child["origin"] == "user"

    status, read, _ = get("/api/presets")
    assert status == 200 and [entry["name"] for entry in read["children"]] == ["reviewer"]
    assert read["children"][0]["attachments"] == 0

    status, changed = post("/api/child-preset", {
        "name": "reviewer", "values": {"report": {"tries": 2}}, "was": VALID})
    assert status == 200 and changed["refused"] is None
    was = {**VALID, "report": {"tries": 2}}
    status, removed = post("/api/child-preset-remove", {"name": "reviewer", "was": was})
    assert status == 200 and removed == {"refused": None, "rows": [], "problems": []}


def test_child_saves_without_was_create_and_refuse_existing_tables():
    write('[child.reviewer]\ntarget = ["slot"]\ndelivery = "with-prompt"\n'
          'lifetime = "until-report"\n\n[seat.planner]\nharness = "claude"\n\n'
          '[seat.planner.child.reviewer]\nname = "kept"\n')
    original = presets.path().read_text(encoding="utf-8")
    status, child = post("/api/child-preset", {
        "name": "reviewer", "values": {"name": "new"}})
    assert status == 200 and child["refused"]["code"] == "preset-exists"
    status, attachment = post("/api/child-attachment", {
        "parent": "seat", "preset": "planner", "name": "reviewer",
        "values": {"name": "new"}})
    assert status == 200 and attachment["refused"]["code"] == "preset-exists"
    assert presets.path().read_text(encoding="utf-8") == original

    status, made = post("/api/child-preset", {"name": "new", "values": VALID})
    assert status == 200 and made["refused"] is None
    assert dict(presets.read().children["new"]) == VALID


def test_an_existing_attachments_create_refusal_names_the_attachment():
    write('[child.reviewer]\ntarget = ["slot"]\ndelivery = "with-prompt"\n'
          'lifetime = "until-report"\n\n[seat.planner]\nharness = "claude"\n\n'
          '[seat.planner.child.reviewer]\nname = "kept"\n')
    status, attachment = post("/api/child-attachment", {
        "parent": "seat", "preset": "planner", "name": "reviewer",
        "values": {"name": "new"}})
    assert status == 200 and attachment["refused"]["code"] == "preset-exists"
    assert "seat.planner.child.reviewer" in attachment["refused"]["problem"]
    assert "a seat named" not in attachment["refused"]["problem"]
    assert "create" not in page.CHILD_PRESET_SAVE


def test_attachment_route_and_atomic_seat_payload_write_nested_tables():
    write("[child.reviewer]\ntarget = [\"slot\"]\ndelivery = \"with-prompt\"\n"
          "lifetime = \"until-report\"\n\n[seat.planner]\nharness = \"claude\"\n")
    status, attached = post("/api/child-attachment", {
        "parent": "seat", "preset": "planner", "name": "reviewer",
        "values": {"name": "first"}})
    assert status == 200 and attached["refused"] is None
    assert presets.read().get("seat", "planner").children["reviewer"]["name"] == "first"

    status, saved = post("/api/preset", {
        "kind": "seat", "name": "planner", "values": {"identity": "planner"},
        "was": {"harness": "claude"}, "was_rows": ["harness"],
        "children": json.dumps({"reviewer": {"name": "second"}}),
        "was_children": json.dumps({"reviewer": {"name": "first"}}),
    })
    assert status == 200 and saved["refused"] is None
    planner = presets.read().get("seat", "planner")
    assert planner.values["identity"] == "planner"
    assert planner.children["reviewer"]["name"] == "second"

    status, detached = post("/api/child-attachment", {
        "parent": "seat", "preset": "planner", "name": "reviewer",
        "was": {"name": "second"}, "detach": True})
    assert status == 200 and detached["refused"] is None
    assert presets.read().get("seat", "planner").children == {}


def test_preview_returns_the_resolved_child_after_leave_out_processing():
    write("[child.reviewer]\ntarget = [\"slot\"]\ndelivery = \"with-prompt\"\n"
          "lifetime = \"until-report\"\ntool_limit = \"read-only\"\n"
          "\n[seat.planner]\nharness = \"claude\"\ncwd = \"/work\"\n"
          "\n[seat.planner.child.reviewer]\nname = \"review\"\n")
    status, preview = post("/api/preview", {"seat": "planner"})
    assert status == 200 and preview["children"] == [{
        "preset": "reviewer", "origin": "user", "name": "review",
        "start": "fork", "route": "session", "target": ["slot"],
        "lifetime": "until-report", "report_to": "none",
        "overrides": [{"name": "tool_limit", "value": '"read-only"'}],
    }]
    status, left = post("/api/preview", {
        "seat": "planner", "leave_out": ["child.reviewer"]})
    assert status == 200 and left["children"] == []
    assert "child.reviewer" in left["left_out"]
