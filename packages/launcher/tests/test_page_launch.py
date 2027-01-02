"""A launch through the launcher's page server: the form's values read as typed, the whole form
compared with what the layers give each row, `/api/preview` with its refusals, the PATH
check and the ticket, `/api/launch` with its request file and its detached job (a fake
spawn), and the job's `launch` act against a fake harness on PATH."""

from __future__ import annotations

import ast
import dataclasses
import json
import os
import re
import stat
import threading
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from moxi import modules, terminal
from test_page import get, post, write_presets

import launcher_fake_turns as fake_turns
from launcher_fake_harness import Harness
from moxi_launcher import (api, catalog, cli, first, job, key_helper, page, pagehandlers, presets,
                           slots, store, targets)
from moxi_dev.testing import toml_string

BRIEF = "Read the design and start the build."


@pytest.fixture(autouse=True)
def fresh_handlers(monkeypatch):
    """Each test logs each failure class anew; no other module reads as installed, turns
    is hidden, and nothing is spawned unless a test says how."""
    monkeypatch.setattr(pagehandlers, "_logged", set())
    monkeypatch.setattr(slots, "links", lambda name: False)
    monkeypatch.setattr(slots, "api", lambda: None)
    monkeypatch.setattr(first, "turns_api", lambda quiet=False: None)
    fake_turns.hide(monkeypatch)

    def no_spawn(argv, **kw):
        raise AssertionError(f"spawned {argv}")

    monkeypatch.setattr(pagehandlers, "_spawn", no_spawn)


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


def headless(work: Path, **more) -> dict:
    """A request body for a headless Claude launch in `work`."""
    values = {"harness": "claude", "target": "headless", "cwd": str(work), "brief": BRIEF,
              **more}
    return {"values": values}


def previewed(body: dict) -> dict:
    status, said = post("/api/preview", body)
    assert status == 200, said
    return said


def codes(said: dict) -> list[str]:
    return [r["code"] for r in said["refused"]]


def row(request_id: str) -> store.LaunchRow | None:
    if not store.path().exists():
        return None
    conn = store.connect(create=False)
    try:
        return store.get(conn, request_id)
    finally:
        conn.close()


def requested(request_id: str) -> dict:
    status, said, _ = get("/api/launches", f"request={request_id}")
    assert status == 200 and said["state"] == "up", said
    return said


class Spawned:
    """A stand-in for `proc.spawn` that records each call, and runs the launch job in
    this process when `run` is set."""

    def __init__(self, *, run: bool = False):
        self.calls: list[dict] = []
        self.run = run
        self.threads: list[threading.Thread] = []

    def __call__(self, argv, **kw):
        self.calls.append({"argv": list(argv), **kw})
        if self.run:
            worker = threading.Thread(target=job.run_request, args=(argv[-1],))
            worker.start()
            self.threads.append(worker)
        return 4242

    def join(self) -> None:
        for worker in self.threads:
            worker.join(60)


# --- the form's values as typed -------------------------------------------------------------

def test_each_value_becomes_its_rows_option_as_the_command_line_spells_it():
    a = os.path.abspath("/a")  # on Windows a path from the root takes this drive
    words, direct = pagehandlers.tokens(
        {"harness": "claude", "target": "headless", "scratch": "true",
         "model": "opus", "remote_control": "true", "add_dir": [a, "~/b"],
         "extra_flags": ["--verbose", "-x"]}, "claude", lambda name: False)
    assert words == ["--harness=claude", "--target=headless", "--scratch", "--model=opus",
                     "--remote-control", f"--add-dir={a}", "--add-dir=~/b",
                     "--", "--verbose", "-x"]
    assert direct == {}
    words, _ = pagehandlers.tokens({"scratch": "false", "remote_control": "mine"}, "claude",
                                   lambda name: False)
    assert words == ["--no-scratch", "--remote-control=mine"]


def test_what_the_command_line_cant_type_is_typed_directly():
    words, direct = pagehandlers.tokens({"remote_control": "false", "add_dir": []},
                                        "claude", lambda name: False)
    assert words == [] and direct == {"remote_control": False, "add_dir": []}
    # A row this install does not offer is refused there too, as the parser refuses it.
    with pytest.raises(catalog.NeedsModule):
        pagehandlers.tokens({"director": []}, "claude", lambda name: False)


@pytest.mark.parametrize("values,row,words", [
    ({"search": "true"}, "search", "not a claude row"),
    ({"scratch": "yes"}, "scratch", "not true or false"),
    ({"cwd": "work"}, "cwd", "relative path"),
    ({"add_dir": ["/a", "b"]}, "add_dir", "relative path"),
])
def test_a_value_the_launch_cant_take_is_refused(values, row, words):
    with pytest.raises(catalog.BadValue) as refused:
        pagehandlers.tokens(values, "claude", lambda name: False)
    assert refused.value.row == row and words in refused.value.problem


def test_the_values_go_through_the_command_lines_parser(work):
    request, command = pagehandlers.launch_request(
        {"seat": "", "values": {"harness": "codex", "cwd": str(work), "search": "true",
                                "add_dir": ["~/x"]}, "off_posture": True}, "r1")
    assert request.typed["search"] is True and request.typed["harness"] == "codex"
    assert request.typed["add_dir"] == [str(Path("~/x").expanduser())]
    assert request.seat is None and request.off_posture and request.request_id == "r1"
    assert request.cwd is None
    assert command[:4] == ["moxi", "launcher", "run", "--off-posture"]
    with pytest.raises(catalog.BadValue):
        pagehandlers.launch_request({"values": {"model": "opus", "harness": "claude",
                                                "target": "nowhere"}}, "r1")


# --- the whole form, compared with the layers ----------------------------------------------

#: One fixed id for every request id and session id minted, so a page's preview and a
#: command line's can be compared word for word.
FIXED = uuid.UUID("00000000-0000-4000-8000-000000000001")

RULE_FILE = """\
[defaults]
cwd = {work}
model = "sonnet"
effort = "low"
permission_mode = "acceptEdits"

[seat.planner]
harness = "claude"
effort = "high"
add_dir = [{work}]
brief = "the planner's brief"

[seat.scratchy]
scratch = true
model = "opus"

[seat.coder]
harness = "codex"
search = true
profile = "fast"

[project.there]
cwd = {there}
instructions = "the project's instructions"
extra_flags = ["--help"]
"""


@pytest.fixture
def rule_file(work) -> None:
    there = work / "there"
    there.mkdir()
    write_presets(RULE_FILE.format(work=toml_string(work), there=toml_string(there)))


@pytest.fixture
def fixed_ids(monkeypatch) -> None:
    monkeypatch.setattr(uuid, "uuid4", lambda: FIXED)


def form_of(preset: dict) -> dict:
    status, said, _ = get("/api/form", urlencode(preset))
    assert status == 200 and said["refused"] is None, said
    return said


def filled(preset: dict) -> dict:
    """The request a form filled from `/api/form` for `preset` sends untouched, as the
    panel builds it: each field with a value in `values`, each empty one in `leave_out`
    (an unticked bool among them, unless its default is true: that one sends "false"), a
    withheld text kept and in neither. A row the launch's target doesn't take sends
    nothing, as the panel draws it off for that target (`fieldsFor`, `formValues`)."""
    said = form_of(preset)
    harness = said["harness"]
    values: dict = {"harness": harness}
    leave_out = []
    target = next((found["value"] for found in said["rows"] if found["name"] == "target"),
                  None) or "terminal"
    taken = catalog.offered(harness, slots.links, target)
    for found in said["rows"]:
        name = found["name"]
        if name == "harness" or found["withheld"] or name not in taken:
            continue
        row = catalog.row(harness, name)
        if found["items"] is not None:
            values[name] = found["items"]
        elif found["value"] is not None and not (row.type == "bool" and found["value"] == "false"
                                                 and row.default is not True):
            values[name] = found["value"]
        else:
            leave_out.append(name)
    return {**preset, "values": values, "leave_out": leave_out}


def edited(body: dict, change: dict, empty: list) -> dict:
    values = {**body["values"], **change}
    leave_out = [name for name in body["leave_out"] if name not in change]
    for name in empty:
        values.pop(name, None)
        leave_out.append(name)
    return {**body, "values": values, "leave_out": leave_out}


def command_line_preview(words: list[str]):
    """What `moxi launcher preview` composes for `words`."""
    request = cli._request(cli.parse(["preview", *words]))
    return request, api.preview(request)


def shown(composition) -> dict:
    return {"harness": composition.harness, "mode": composition.mode,
            "target": composition.target, "argv": list(composition.argv),
            "stamps": {str(k): str(v) for k, v in composition.env.items()},
            "first_turn": composition.first, "not_applied": list(composition.not_applied),
            "warnings": list(composition.warnings)}


def page_shown(said: dict) -> dict:
    return {key: said[key] for key in ("harness", "mode", "target", "argv", "first_turn",
                                       "not_applied", "warnings")} | {
        "stamps": {s["name"]: s["value"] for s in said["stamps"]}}


NONE: dict = {}
PLANNER = {"seat": "planner"}
SCRATCHY = {"seat": "scratchy"}
CODER = {"seat": "coder"}
THERE = {"project_preset": "there"}

#: For each preset: the form unchanged; one row changed; one emptied that the preset
#: sets; one emptied that only `[defaults]` sets; one emptied that nothing sets. Each
#: with the command line's words that ask for the same launch.
RULE_CASES = [
    (NONE, {}, [], []),
    (NONE, {"model": "fable"}, [], ["--model=fable"]),
    (NONE, {}, ["model"], ["--leave-out", "model"]),
    (NONE, {}, ["agent"], []),
    (PLANNER, {}, [], []),
    (PLANNER, {"effort": "max"}, [], ["--effort=max"]),
    (PLANNER, {}, ["add_dir"], ["--leave-out", "add_dir"]),
    (PLANNER, {}, ["model"], ["--leave-out", "model"]),
    (PLANNER, {}, ["native_name"], []),
    (PLANNER, {}, ["brief"], ["--leave-out", "brief"]),
    (SCRATCHY, {}, [], []),
    (SCRATCHY, {"model": "fable"}, [], ["--model=fable"]),
    (SCRATCHY, {}, ["scratch"], ["--leave-out", "scratch"]),
    (SCRATCHY, {}, ["effort"], ["--leave-out", "effort"]),
    (SCRATCHY, {}, ["agent"], []),
    (CODER, {}, [], []),
    (CODER, {"profile": "slow"}, [], ["--profile=slow"]),
    (CODER, {}, ["search"], ["--leave-out", "search"]),
    (CODER, {}, ["model"], ["--leave-out", "model"]),
    (CODER, {}, ["trust_cwd"], []),
    (THERE, {}, [], []),
    (THERE, {"model": "fable"}, [], ["--model=fable"]),
    (THERE, {}, ["extra_flags"], ["--leave-out", "extra_flags"]),
    (THERE, {}, ["effort"], ["--leave-out", "effort"]),
    (THERE, {}, ["brief_file"], []),
]


def _preset_words(preset: dict) -> list[str]:
    return [word for key, value in preset.items()
            for word in (f"--{key.replace('_', '-')}", value)]


@pytest.mark.parametrize("preset,change,empty,words", RULE_CASES,
                         ids=[f"{'-'.join(c[0].values()) or 'none'}:{c[1] or c[2] or 'as-filled'}"
                              for c in RULE_CASES])
def test_the_pages_preview_is_the_command_lines_for_the_same_launch(
        rule_file, fixed_ids, monkeypatch, tmp_path, preset, change, empty, words):
    monkeypatch.setenv("PATH", str(tmp_path))  # a terminal launch's PATH is the user's
    body = edited(filled(preset), change, empty)
    if preset == CODER:  # its profile is a posture row now
        body = {**body, "off_posture": True}
    said = previewed(body)
    assert said["refused"] == [], said["refused"]
    line = [*_preset_words(preset), *(["--off-posture"] if preset == CODER else []), *words]
    request, composition = command_line_preview(line)
    assert page_shown(said) == shown(composition)
    assert said["left_out"] == list(request.left_out)
    # The command to copy is the command line's, so run as written it previews the same.
    assert said["command"] == cli.command_line(["moxi", "launcher", "run", *line])
    if not change and not empty:
        assert said["left_out"] == [] and "--leave-out" not in said["command"]


def test_the_command_to_copy_carries_the_posture_allowance_and_each_leave_out(
        rule_file, monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    body = edited(filled(PLANNER), {}, ["permission_mode", "add_dir"])
    said = previewed({**body, "off_posture": True})
    assert said["refused"] == [] and said["left_out"] == ["permission_mode", "add_dir"]
    assert said["command"] == ("moxi launcher run --seat planner --off-posture "
                               "--leave-out permission_mode --leave-out add_dir")
    words = cli.parse(said["command"].split()[2:])
    assert words.leave_out == ["permission_mode", "add_dir"] and words.off_posture


def test_a_value_sent_equal_to_its_layer_keeps_the_layers_source(rule_file):
    request, _ = pagehandlers.launch_request(filled(PLANNER), "r1")
    assert dict(request.typed) == {} and tuple(request.extra) == ()
    assert tuple(request.left_out) == ()
    resolved = job.placed(request)
    assert resolved.sources["effort"] == "preset" and resolved.sources["model"] == "defaults"
    # A posture row equal to [defaults] is not typed, so it needs no allowance.
    assert resolved.sources["permission_mode"] == "defaults" and not request.off_posture


def test_a_defaults_row_the_mode_does_not_take_stays_not_applied(work, harness):
    write_presets(f'[defaults]\napproval = "never"\n\n[seat.coder]\nharness = "codex"\n'
                  f'cwd = {toml_string(work)}\ntarget = "headless"\nbrief = "{BRIEF}"\n')
    body = filled(CODER)
    assert body["values"]["approval"] == "never"
    said = previewed(body)
    assert said["refused"] == [] and said["mode"] == "exec"
    assert "approval" in said["not_applied"]


def test_a_retired_row_is_not_on_the_form_and_is_refused_typed(work, monkeypatch):
    monkeypatch.setattr(slots, "links", lambda name: name in ("turns", "usage"))
    write_presets(f'[seat.lead]\ncwd = {toml_string(work)}\n')
    body = filled({"seat": "lead"})
    assert "limit_at" not in body["values"] and "limit_at" not in body["leave_out"]
    request, _ = pagehandlers.launch_request(body, "r1")
    assert "limit_at" not in request.typed
    assert "limit_at" not in job.placed(request).values
    with pytest.raises(catalog.Retired, match="limit_at"):
        job.placed(dataclasses.replace(request, typed={"limit_at": "1x"}))


def test_the_pages_preview_refuses_a_scratch_set_to_recycle_itself(work, monkeypatch):
    monkeypatch.setattr(slots, "links", lambda name: name in ("turns", "usage"))
    write_presets('[seat.scratchy]\nscratch = true\nrecycle_at_limit = "relaunch"\n')
    said = previewed(filled({"seat": "scratchy"}))
    assert codes(said) == ["scratch-recycle"] and said["ticket"] is None


def test_a_word_enum_left_out_launches_with_no_recycling(work, monkeypatch):
    monkeypatch.setattr(slots, "links", lambda name: name in ("turns", "cache"))
    write_presets(f'[seat.lead]\ncwd = {toml_string(work)}\nrecycle_on_expiry = "compact"\n')
    body = edited(filled({"seat": "lead"}), {}, ["recycle_on_expiry"])
    request, _ = pagehandlers.launch_request(body, "r1")
    assert dict(request.typed) == {}
    assert tuple(request.left_out) == ("recycle_on_expiry",)
    resolved = job.placed(request)
    assert (resolved.values["recycle_on_expiry"], resolved.sources["recycle_on_expiry"]) == (
        "off", "left-out")


def test_a_word_the_preset_sets_to_its_shipped_value_can_still_be_left_out(
        work, monkeypatch, tmp_path, fixed_ids):
    # The seat chose recycle_at_limit even though "off" is the shipped word, so leaving it
    # out removes that choice, as --leave-out does on the command line.
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(slots, "links", lambda name: name in ("turns", "usage"))
    write_presets(f'[seat.lead]\ncwd = {toml_string(work)}\nrecycle_at_limit = "off"\n')
    body = edited(filled({"seat": "lead"}), {}, ["recycle_at_limit"])
    said = previewed(body)
    assert said["refused"] == [] and said["left_out"] == ["recycle_at_limit"]
    line = ["--seat", "lead", "--leave-out", "recycle_at_limit"]
    request, composition = command_line_preview(line)
    assert page_shown(said) == shown(composition)
    assert said["left_out"] == list(request.left_out)
    assert said["command"] == cli.command_line(["moxi", "launcher", "run", *line])


def test_a_codex_seats_approval_at_its_shipped_word_left_out_is_not_refused(
        work, harness, fixed_ids):
    write_presets(f'[seat.coder]\nharness = "codex"\ncwd = {toml_string(work)}\ntarget = "headless"\n'
                  f'brief = "{BRIEF}"\napproval = "on-request"\n')
    assert codes(previewed(filled(CODER))) == ["not-taken"]
    said = previewed(edited(filled(CODER), {}, ["approval"]))
    assert said["refused"] == [] and said["left_out"] == ["approval"]
    line = ["--seat", "coder", "--leave-out", "approval"]
    request, composition = command_line_preview(line)
    assert page_shown(said) == shown(composition)
    _, command = pagehandlers.launch_request(edited(filled(CODER), {}, ["approval"]), "r1")
    assert command == ["moxi", "launcher", "run", *line]


def test_a_codex_seats_approval_left_out_on_a_mode_without_it_is_not_refused(work, harness):
    write_presets(f'[seat.coder]\nharness = "codex"\ncwd = {toml_string(work)}\ntarget = "headless"\n'
                  f'brief = "{BRIEF}"\napproval = "never"\n')
    # approval "never" is off the default posture, so the seat needs the allowance.
    kept = previewed({**filled(CODER), "off_posture": True})
    assert codes(kept) == ["not-taken"]
    said = previewed(edited(filled(CODER), {}, ["approval"]))
    assert said["refused"] == [] and said["left_out"] == ["approval"]


def test_a_codex_seats_approval_left_out_launches_under_claude(work, harness):
    write_presets(f'[seat.coder]\nharness = "codex"\ncwd = {toml_string(work)}\ntarget = "headless"\n'
                  f'brief = "{BRIEF}"\napproval = "never"\n')
    said = previewed({"seat": "coder", "values": {"harness": "claude"},
                      "leave_out": ["approval"]})
    assert said["refused"] == [] and said["harness"] == "claude"
    assert said["left_out"] == ["approval"]
    # Without it, the seat can't be laid for claude.
    refused = previewed({"seat": "coder", "values": {"harness": "claude"}})
    assert codes(refused) == ["bad-preset"]


def test_a_left_out_posture_row_that_defaults_sets_needs_the_allowance(rule_file):
    body = edited(filled(NONE), {}, ["permission_mode"])
    said = previewed(body)
    assert codes(said) == ["off-posture"] and said["ticket"] is None
    assert said["refused"][0]["hint"] == job.OFF_POSTURE_HINT
    allowed = previewed({**body, "off_posture": True})
    assert allowed["refused"] == [] and allowed["left_out"] == ["permission_mode"]
    assert "acceptEdits" not in allowed["argv"]


def test_leaving_out_the_only_place_is_refused_no_cwd(rule_file):
    said = previewed(edited(filled(NONE), {}, ["cwd"]))
    assert codes(said) == ["no-cwd"] and said["ticket"] is None


@pytest.mark.parametrize("body,row", [
    ({"values": {"model": "opus"}, "leave_out": ["model"]}, "model"),
    ({"values": {"add_dir": []}, "leave_out": ["add_dir"]}, "add_dir"),
    ({"values": {}, "leave_out": ["nonsense"]}, "nonsense"),
    ({"values": {}, "leave_out": ["harness"]}, "harness"),
    ({"seat": "coder", "values": {"harness": "codex"}, "leave_out": ["harness"]}, "harness"),
])
def test_a_row_in_both_lists_harness_or_no_row_at_all_is_refused_bad_value(rule_file, body,
                                                                            row):
    said = previewed(body)
    assert codes(said) == ["bad-value"] and said["refused"][0]["row"] == row


def test_an_empty_list_or_a_switch_set_off_reads_as_a_leave_out(work):
    write_presets(f'[seat.lead]\ncwd = {toml_string(work)}\nadd_dir = [{toml_string(work)}]\n'
                  'remote_control = true\nextra_flags = ["--verbose"]\n')
    request, command = pagehandlers.launch_request(
        {"seat": "lead", "values": {"add_dir": [], "remote_control": "false",
                                    "extra_flags": []}}, "r1")
    assert dict(request.typed) == {} and tuple(request.extra) == ()
    assert set(request.left_out) == {"add_dir", "remote_control", "extra_flags"}
    resolved = job.placed(request)
    assert resolved.values["add_dir"] == [] and resolved.values["remote_control"] is False
    assert resolved.values["extra_flags"] == []
    assert command.count("--leave-out") == 3


def test_a_seat_with_scratch_unticked_launches_in_the_typed_cwd(work, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    write_presets(f'[defaults]\ncwd = {toml_string(work)}\n\n[seat.scratchy]\nscratch = true\n')
    body = edited(filled(SCRATCHY), {"cwd": str(elsewhere)}, ["scratch"])
    request, _ = pagehandlers.launch_request(body, "r1")
    assert dict(request.typed) == {"cwd": str(elsewhere)}
    assert tuple(request.left_out) == ("scratch",)
    resolved = job.placed(request)
    assert resolved.cwd == str(elsewhere) and resolved.scratch is False


def test_an_unchanged_form_sends_no_left_out_row(work):
    write_presets(f'[defaults]\ncwd = {toml_string(work)}\n\n[seat.home]\nproject = "moxi"\n')
    body = filled({"seat": "home"})
    assert "cwd" in body["leave_out"] and body["values"]["project"] == "moxi"
    request, command = pagehandlers.launch_request(body, "r1")
    assert tuple(request.left_out) == () and dict(request.typed) == {}
    assert "--leave-out" not in command


def test_the_harness_is_typed_only_when_it_is_not_the_layers(rule_file):
    request, command = pagehandlers.launch_request(filled(CODER), "r1")
    assert "harness" not in request.typed and "--harness=codex" not in command
    body = filled(THERE)
    request, command = pagehandlers.launch_request(
        {**body, "values": {"harness": "codex", "cwd": body["values"]["cwd"]},
         "leave_out": []}, "r1")
    assert request.typed["harness"] == "codex" and "--harness=codex" in command


def test_an_unchanged_form_types_nothing_and_leaves_nothing_out_over_every_preset(work,
                                                                                  monkeypatch):
    monkeypatch.setattr(slots, "links", lambda name: name in ("turns", "usage"))
    there = work / "there"
    there.mkdir()
    write_presets(RULE_FILE.format(work=toml_string(work), there=toml_string(there)) + f"""
[seat.lead]
cwd = {toml_string(work)}
recycle_at_limit = "off"

[seat.headless]
harness = "codex"
target = "headless"
approval = "on-request"
brief = "{BRIEF}"

[seat.blank]
model = ""
add_dir = []
remote_control = false
""")
    # A row a layer sets to an empty value shows empty, and leaving it out removes nothing.
    for preset in (NONE, PLANNER, SCRATCHY, CODER, THERE, {"seat": "lead"},
                   {"seat": "headless"}, {"seat": "blank"}):
        request, command = pagehandlers.launch_request(filled(preset), "r1")
        assert dict(request.typed) == {} and tuple(request.extra) == (), preset
        assert tuple(request.left_out) == () and "--leave-out" not in command, preset


# --- every row, set by one layer: as filled, and emptied ---

def _sample(row: catalog.Row, work: Path, harness: str = "") -> tuple[object, dict]:
    """A value of `row` other than its shipped default, and the rows it needs beside it."""
    if row.name == "slot":
        return "3", {"target": "slot"}
    if row.optional_value:
        return True, {}
    if row.type == "bool":
        return not row.default, {}
    if row.type in ("int", "float"):
        return 3, {}
    if row.values:
        # One that every harness's row of the name takes, where there is one, so a
        # [defaults] value is no error for another harness: Muse's effort takes none,
        # Claude's doesn't.
        others = [catalog.row(harness, row.name) for harness in catalog.HARNESSES]
        values = [v for v in row.values if v != row.default]
        shared = [v for v in values
                  if all(o is None or not o.values or v in o.values for o in others)]
        return (shared or values)[0], {}
    if row.name == catalog.EXTRA:
        known = {"codex": "--ephemeral", "grok": "--debug",
                 "muse": "--disable-web-tools", "opencode": "--mini"}
        return [known.get(harness, "--verbose")], {}
    if row.type == "list" or row.repeatable:
        if row.items == "setting" or row.name == "config":
            return ["edit=deny"] if row.name == "permission" else ["x.y=1"], {}
        return [str(work), str(work / "b")], {}
    if row.type == "path":
        return str(work), {}
    if row.type == "float":
        return 2.5, {}
    if row.name == "warn_at":
        # A text that takes only a mark: one other than the shipped 2x.
        return "1.5x", {}
    return f"x-{row.name}", {}


def _every_module_but_projects(name: str) -> bool:
    return name != "projects"


def _has_other_value(harness: str, name: str) -> bool:
    """Whether a value other than the row's default exists: not for an enum whose one
    value is its default."""
    found = catalog.row(harness, name)
    return not (found.values and set(found.values) <= {found.default})


EVERY_ROW = [(harness, name, layer)
             for harness in catalog.HARNESSES
             for name in catalog.offered(harness, _every_module_but_projects)
             if name not in ("harness", "project")
             if name != catalog.EXTRA or catalog.passes_on(harness)
             if _has_other_value(harness, name)
             for layer in ("defaults", "seat")
             if not (layer == "defaults" and name in presets.PER_SEAT)
             # A plain harness's seat keeping skills is refused at check, and so
             # is an OpenCode seat's.
             if not (layer == "seat" and name in presets.REFUSED_UNCARRIED
                     and (catalog.plain(harness) or harness == "opencode"))
             # A plain seat form cannot fill an unclassified passed-on sample.
             if not (layer == "seat" and name == catalog.EXTRA
                     and not catalog.PASSTHROUGH_FLAG_CLASSES.get(harness))]


def _resolved(request) -> tuple:
    try:
        found = presets.resolve(request, available=slots.links)
    except catalog.Refused as exc:
        return ("refused", type(exc).__name__, str(exc))
    return dict(found.values), dict(found.sources), sorted(found.chosen)


@pytest.mark.parametrize("harness,name,layer", EVERY_ROW,
                         ids=["-".join(case) for case in EVERY_ROW])
def test_every_row_a_layer_sets_is_kept_as_filled_and_left_out_when_emptied(
        work, monkeypatch, harness, name, layer):
    monkeypatch.setattr(slots, "links", _every_module_but_projects)
    (work / "b").mkdir()
    value, beside = _sample(catalog.row(harness, name), work, harness)
    rows = {name: value, **beside}
    defaults = {} if set(presets.PLACE_ROWS) & set(rows) else {"cwd": str(work)}
    seat = {"harness": harness}
    (defaults if layer == "defaults" else seat).update(rows)
    write_presets("[defaults]\n" + "".join(f"{k} = {catalog.toml_literal(v)}\n" for k, v in defaults.items())
                  + "[seat.s]\n" + "".join(f"{k} = {catalog.toml_literal(v)}\n" for k, v in seat.items()))
    body = {**filled({"seat": "s"}), "off_posture": True}
    request, command = pagehandlers.launch_request(body, "r1")
    assert dict(request.typed) == {} and tuple(request.left_out) == ()
    assert "--leave-out" not in command
    row = catalog.row(harness, name)
    if row.type == "bool" and row.default is True:
        # The panel has no empty state for it: unticked sends false, ticked true.
        return
    # Emptied as the panel empties it (a withheld text: its keep box unticked).
    request, command = pagehandlers.launch_request(edited(body, {}, [name]), "r2")
    assert dict(request.typed) == {} and tuple(request.left_out) == (name,)
    assert command[-2:] == ["--leave-out", name]
    line = api.LaunchRequest(seat="s", off_posture=True, left_out=(name,), request_id="r3")
    assert _resolved(request) == _resolved(line)


def test_the_policy_opt_out_round_trips_through_the_form(work, monkeypatch):
    # Its default is true, so the panel sends an unticked box as false, never a leave-out.
    monkeypatch.setattr(slots, "links", _every_module_but_projects)
    write_presets(f'[defaults]\ncwd = {toml_string(work)}\n[seat.s]\nidentity = "s"\n'
                  'takes_policy_directors = false\n[seat.t]\nidentity = "t"\n')
    body = filled({"seat": "s"})
    assert body["values"]["takes_policy_directors"] == "false"
    request, _ = pagehandlers.launch_request(body, "r1")
    assert "takes_policy_directors" not in request.typed
    assert presets.resolve(request, available=slots.links).values[
        "takes_policy_directors"] is False
    ticked, command = pagehandlers.launch_request(
        edited(body, {"takes_policy_directors": "true"}, []), "r2")
    assert ticked.typed["takes_policy_directors"] is True
    assert "--takes-policy-directors" in command
    body = filled({"seat": "t"})
    assert body["values"]["takes_policy_directors"] == "true"
    unticked, command = pagehandlers.launch_request(
        edited(body, {"takes_policy_directors": "false"}, []), "r3")
    assert unticked.typed["takes_policy_directors"] is False
    assert "--no-takes-policy-directors" in command


def test_always_gets_comms_tools_round_trips_through_the_form(work, monkeypatch):
    # A bool off by default: a seat's true fills the form, a ticked box is typed.
    monkeypatch.setattr(slots, "links", _every_module_but_projects)
    write_presets(f'[defaults]\ncwd = {toml_string(work)}\n[seat.s]\nidentity = "s"\n'
                  'comms_tools = true\n[seat.t]\nidentity = "t"\n')
    body = filled({"seat": "s"})
    assert body["values"]["comms_tools"] == "true"
    request, _ = pagehandlers.launch_request(body, "r1")
    assert "comms_tools" not in request.typed
    assert presets.resolve(request, available=slots.links).values["comms_tools"] is True
    unticked, command = pagehandlers.launch_request(
        edited(body, {"comms_tools": "false"}, []), "r2")
    assert unticked.typed["comms_tools"] is False
    assert "--no-comms-tools" in command
    body = filled({"seat": "t"})
    assert body["values"].get("comms_tools", "false") == "false"
    ticked, command = pagehandlers.launch_request(
        edited(body, {"comms_tools": "true"}, []), "r3")
    assert ticked.typed["comms_tools"] is True
    assert "--comms-tools" in command


def test_who_may_steer_it_round_trips_through_the_form(work, monkeypatch):
    # An enum unset by default: a seat's value fills the form, a chosen one is typed.
    monkeypatch.setattr(slots, "links", _every_module_but_projects)
    write_presets(f'[defaults]\ncwd = {toml_string(work)}\n[seat.s]\nidentity = "s"\n'
                  'steered_by = "nobody"\n[seat.t]\nidentity = "t"\n')
    body = filled({"seat": "s"})
    assert body["values"]["steered_by"] == "nobody"
    request, _ = pagehandlers.launch_request(body, "r1")
    assert "steered_by" not in request.typed and request.from_page
    assert presets.resolve(request, available=slots.links).values["steered_by"] == "nobody"
    chosen, command = pagehandlers.launch_request(
        edited(body, {"steered_by": "anyone"}, []), "r2")
    assert chosen.typed["steered_by"] == "anyone"
    assert "--steered-by=anyone" in command
    body = filled({"seat": "t"})
    assert "steered_by" in body["leave_out"] and "steered_by" not in body["values"]


def test_a_headless_grok_or_muse_form_drops_the_policy_switch_its_named_launch_takes(
        work, monkeypatch):
    # The switch is taken in a terminal, a slot and on acp; a headless form sends it on,
    # its default, which says nothing; turned off it is refused.
    monkeypatch.setattr(slots, "links", _every_module_but_projects)
    write_presets(f'[defaults]\ncwd = {toml_string(work)}\n')
    for harness in ("grok", "muse"):
        body = {"seat": "", "values": {"harness": harness, "target": "headless",
                                       "brief": "go", "takes_policy_directors": "true"},
                "leave_out": []}
        request, command = pagehandlers.launch_request(body, "r1")
        assert "takes_policy_directors" not in request.typed, harness
        assert "takes-policy-directors" not in " ".join(command), harness
        with pytest.raises(catalog.NeedsModule, match="takes_policy_directors"):
            pagehandlers.launch_request(
                edited(body, {"takes_policy_directors": "false"}, []), "r2")


def test_a_form_drawn_with_no_target_sends_a_terminal_antigravity_launch_its_policy_switch(
        work, monkeypatch):
    # The switch is taken on acp alone; a form with no target draws it on, as its default.
    monkeypatch.setattr(slots, "links", _every_module_but_projects)
    write_presets(f'[defaults]\ncwd = {toml_string(work)}\n[seat.s]\nharness = "antigravity"\n')
    body = {"seat": "s", "values": {"harness": "antigravity", "target": "terminal",
                                    "takes_policy_directors": "true"}, "leave_out": []}
    request, command = pagehandlers.launch_request(body, "r1")
    assert "takes_policy_directors" not in request.typed
    assert "takes-policy-directors" not in " ".join(command)
    # Turned off, it says something a terminal launch can't carry: refused.
    with pytest.raises(catalog.NeedsModule, match="takes_policy_directors"):
        pagehandlers.launch_request(
            edited(body, {"takes_policy_directors": "false"}, []), "r2")
    # On acp it is taken as typed.
    on_acp, _ = pagehandlers.launch_request(
        edited(body, {"target": "acp", "takes_policy_directors": "false"}, []), "r3")
    assert on_acp.typed["takes_policy_directors"] is False


# --- groups of rows that exclude each other ---

def test_a_typed_cwd_with_the_presets_project_carried_is_refused_naming_both(work, tmp_path):
    write_presets('[seat.home]\nproject = "moxi"\n')
    body = edited(filled({"seat": "home"}), {"cwd": str(tmp_path)}, [])
    request, _ = pagehandlers.launch_request(body, "r1")
    assert request.typed["project"] == "moxi" and request.typed["cwd"] == str(tmp_path)
    with pytest.raises(catalog.BadValue) as refused:
        job.placed(request)
    assert refused.value.problem == "cwd and project each name where the session starts"
    said = previewed(body)
    assert codes(said) == ["bad-value"] and said["ticket"] is None


def test_a_typed_cwd_with_the_presets_project_left_out_launches_in_cwd(tmp_path):
    write_presets('[seat.home]\nproject = "moxi"\n')
    body = edited(filled({"seat": "home"}), {"cwd": str(tmp_path)}, ["project"])
    request, _ = pagehandlers.launch_request(body, "r1")
    assert dict(request.typed) == {"cwd": str(tmp_path)}
    assert tuple(request.left_out) == ("project",)
    assert job.placed(request).cwd == str(tmp_path)


#: A brief file named from the root, absolute on this system (on Windows, this drive).
B_MD = os.path.abspath("/b.md")


def test_a_typed_brief_with_the_presets_brief_file_carried_is_refused(work):
    write_presets(f'[seat.filed]\ncwd = {toml_string(work)}\n'
                  f'brief_file = {toml_string(B_MD)}\n')
    body = edited(filled({"seat": "filed"}), {"brief": BRIEF}, [])
    with pytest.raises(catalog.BadValue) as refused:
        job.placed(pagehandlers.launch_request(body, "r1")[0])
    assert refused.value.problem == "both brief and brief_file are given"
    left = edited(filled({"seat": "filed"}), {"brief": BRIEF}, ["brief_file"])
    resolved = job.placed(pagehandlers.launch_request(left, "r1")[0])
    assert resolved.values["brief"] == BRIEF and resolved.values["brief_file"] == ""


def test_a_kept_withheld_brief_with_a_typed_brief_file_takes_the_file(work):
    """A kept withheld brief is in neither list, so the typed file replaces the preset's
    brief as `--brief-file` does on the command line; unticked, it is left out."""
    write_presets(f'[seat.planner]\ncwd = {toml_string(work)}\nbrief = "the planner\'s brief"\n')
    body = filled({"seat": "planner"})
    assert "brief" not in body["values"] and "brief" not in body["leave_out"]
    typed = edited(body, {"brief_file": B_MD}, [])
    request, _ = pagehandlers.launch_request(typed, "r1")
    assert dict(request.typed) == {"brief_file": B_MD} and tuple(request.left_out) == ()
    resolved = job.placed(request)
    assert resolved.values["brief_file"] == B_MD and resolved.values["brief"] == ""
    unticked = edited(body, {"brief_file": B_MD}, ["brief"])
    request, _ = pagehandlers.launch_request(unticked, "r1")
    assert tuple(request.left_out) == ("brief",)
    assert job.placed(request).values["brief_file"] == B_MD


# --- the comparison at launch, and nothing written to the presets file ---

def test_the_comparison_runs_again_at_launch(work):
    write_presets(f'[seat.lead]\ncwd = {toml_string(work)}\nmodel = "opus"\n')
    body = filled({"seat": "lead"})
    request, _ = pagehandlers.launch_request(body, "r1")
    assert "model" not in request.typed
    write_presets(f'[seat.lead]\ncwd = {toml_string(work)}\nmodel = "sonnet"\n')
    request, _ = pagehandlers.launch_request(body, "r1")
    assert request.typed["model"] == "opus"


def _presets_names(module) -> set[str]:
    """Every name `module`'s source reaches through `presets.`."""
    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    return {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name) and node.value.id == "presets"}


def test_the_presets_file_is_written_only_through_the_preset_api():
    readers = {"read", "check", "layered", "harness_of", "Request", "Presets", "Preset",
               "Layered", "ERROR", "DEFAULTS", "PRESET", "TWO_SPELLINGS", "mode_of",
               "off_posture_rows", "SHIPPED", "TYPED", "FILLED", "LEFT_OUT", "LISTED", "dir_place",
               "HOME",
               "projects_api", "INLINE_TEXT", "spelling", "UNSPELLED", "Unsaved",
               "PresetChanged", "PLACE_ROWS", "ChildTable", "typed_child_values",
               "target_of"}
    writers = {"save", "remove", "save_child", "remove_child"}
    here = f"{Path(__file__).name}::test_the_presets_file_is_written_only_through_the_preset_api"
    for module in (page, pagehandlers):
        text = Path(module.__file__).read_text(encoding="utf-8")
        assert "presets.toml" not in text and "presets.path" not in text, module.__name__
        unlisted = sorted(_presets_names(module) - readers - writers)
        assert not unlisted, (
            f"{module.__name__} uses presets.{', presets.'.join(unlisted)}, which {here} "
            "does not list: add each name to its `readers` set, or to `writers` if it "
            "writes the presets file")
    unused = sorted(writers - _presets_names(pagehandlers))
    assert not unused, (
        f"{pagehandlers.__name__} no longer uses presets.{', presets.'.join(unused)}: "
        f"remove each from the `writers` set in {here}")


def test_the_page_server_writes_nothing_to_the_presets_file(rule_file, work, harness,
                                                           monkeypatch):
    monkeypatch.setattr(pagehandlers, "_spawn", Spawned())
    file = presets.path()
    before, stamp = file.read_bytes(), file.stat().st_mtime_ns
    for preset in (NONE, PLANNER, SCRATCHY, CODER, THERE):
        get("/api/form", urlencode(preset))
        body = edited(filled(preset), {"target": "headless", "brief": BRIEF},
                      ["model"])
        said = previewed(body)
        if said["ticket"]:
            post("/api/launch", {**body, "ticket": said["ticket"]})
    assert file.read_bytes() == before and file.stat().st_mtime_ns == stamp


# --- /api/preview ----------------------------------------------------------------------------

def test_the_page_preview_names_its_extra_flags_field_and_issues_no_ticket(work, harness):
    said = previewed(headless(work, extra_flags=["build it"]))
    assert codes(said) == ["passed-prompt"]
    assert "from the page" in said["refused"][0]["problem"]
    assert said["refused"][0]["hint"] == "move the text from Extra flags to Brief"
    assert said["ticket"] is None and said["request_id"] is None


def test_the_page_names_where_an_unknown_word_came_from(work, harness):
    said = previewed(headless(work, extra_flags=["--brand-new"]))
    assert codes(said) == ["passed-prompt"]
    assert "from the page" in said["refused"][0]["problem"]


def test_a_preview_shows_the_launch_and_issues_a_ticket(work, harness):
    said = previewed(headless(work, model="opus"))
    assert said["refused"] == []
    assert (said["harness"], said["mode"], said["target"]) == ("claude", "print", "headless")
    assert said["argv"][:2] == ["claude", "-p"] and "--model" in said["argv"]
    stamps = {s["name"]: s["value"] for s in said["stamps"]}
    assert stamps["MOXI_LAUNCHER_REQUEST"] == said["request_id"]
    assert said["command"] is None
    rid, expires, mac = said["ticket"].split(".")
    assert rid == said["request_id"] and len(mac) == 64
    assert int(expires) - time.time() == pytest.approx(600, abs=5)
    assert said["expires_at"].endswith("Z")
    # The preview starts and writes nothing of the launch.
    assert harness.runs() == [] and row(rid) is None


def test_a_preview_names_what_the_launch_takes_out_of_the_harness_env(work):
    grok = previewed({"values": {"harness": "grok", "target": "terminal", "cwd": str(work)}})
    assert grok["harness"] == "grok" and grok["argv"][:1] == ["grok"]
    assert grok["removes"] == ["GROK_SANDBOX", "GROK_LEADER_SOCKET"]
    claude = previewed({"values": {"harness": "claude", "target": "terminal", "cwd": str(work)}})
    assert claude["harness"] == "claude" and claude["removes"] == []


def test_every_preview_answer_holds_each_key_the_page_declares():
    assert list(pagehandlers._previewed()) == list(page.PREVIEW)
    assert page.PREVIEW["removes"].type == "list"


def test_a_value_the_page_sends_overrides_the_preset_even_the_shipped_default(work, harness):
    write_presets(f'[project.here]\ncwd = {toml_string(work)}\nmodel = "opus"\ntarget = "headless"\n'
                  f'brief = "{BRIEF}"\n')
    shown = previewed({"project_preset": "here"})
    assert shown["refused"] == [] and "opus" in shown["argv"]
    shown = previewed({"project_preset": "here", "values": {"model": ""}})
    assert shown["refused"] == [] and "--model" not in shown["argv"]


def test_a_launch_that_names_no_place_is_refused_no_cwd(harness):
    said = previewed({"values": {"target": "headless", "brief": BRIEF}})
    assert codes(said) == ["no-cwd"] and said["refused"][0]["row"] == "cwd"
    assert said["ticket"] is None and said["request_id"] is None


def test_a_scratch_or_a_project_preset_is_a_place(work, harness):
    assert previewed({"values": {"target": "headless", "brief": BRIEF,
                                 "scratch": "true"}})["refused"] == []
    write_presets(f'[project.here]\ncwd = {toml_string(work)}\n')
    said = previewed({"project_preset": "here",
                      "values": {"target": "headless", "brief": BRIEF}})
    assert said["refused"] == []



def test_a_posture_off_its_default_is_refused_naming_the_pages_control(work, harness):
    said = previewed(headless(work, permission_mode="bypassPermissions"))
    [refused] = said["refused"]
    assert refused["code"] == "off-posture" and said["ticket"] is None
    assert refused["hint"] == job.OFF_POSTURE_HINT
    assert "--off-posture" not in refused["hint"]
    allowed = previewed({**headless(work, permission_mode="bypassPermissions"),
                         "off_posture": True})
    assert allowed["refused"] == [] and allowed["ticket"] is not None

def test_a_harness_not_on_the_servers_path_is_refused_naming_that_path(work, tmp_path,
                                                                       monkeypatch):
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    said = previewed(headless(work))
    [refused] = said["refused"]
    assert refused["code"] == "not-found"
    assert refused["problem"] == pagehandlers.NOT_ON_PATH.format(command="claude",
                                                                 path=str(empty))
    assert said["argv"][:2] == ["claude", "-p"] and said["ticket"] is None


def test_a_key_helper_beside_a_credential_the_server_holds_is_refused(work, harness,
                                                                     monkeypatch):
    for name in ("ANTHROPIC_AUTH_TOKEN", *key_helper.common.PROVIDER_SWITCHES):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "credential")
    helper = {"settings": '{"apiKeyHelper": "helper-command"}'}
    said = previewed(headless(work, **helper))
    [refused] = said["refused"]
    assert refused["row"] == "settings" and "ANTHROPIC_API_KEY" in refused["problem"]
    assert said["argv"][:2] == ["claude", "-p"] and said["ticket"] is None
    # A terminal launch runs in the terminal's environment, not the server's.
    terminal = previewed({"values": {"harness": "claude", "target": "terminal",
                                     "cwd": str(work), **helper}})
    assert terminal["refused"] == [] and terminal["command"]
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert previewed(headless(work, **helper))["refused"] == []


def test_the_preview_shows_every_refusal_check_finds(tmp_path, harness):
    said = previewed({"values": {"harness": "claude", "target": "slot",
                                 "cwd": str(tmp_path / "gone"), "brief": BRIEF}})
    assert set(codes(said)) >= {"no-cwd"} and len(said["refused"]) >= 2
    assert any("slots" in r["problem"] for r in said["refused"])
    assert said["ticket"] is None


def test_a_refusal_before_the_composition_is_answered_alone(work):
    said = previewed({"values": {"harness": "claude", "cwd": str(work), "model": "opus",
                                 "search": "true"}})
    assert codes(said) == ["bad-value"] and said["refused"][0]["row"] == "search"
    assert said["argv"] == [] and said["harness"] is None


def test_a_preview_that_fails_unexpectedly_names_only_the_class(work, monkeypatch):
    def broken(request, **kw):
        raise RuntimeError("/home/someone/private")

    monkeypatch.setattr(pagehandlers.api, "preview", broken)
    status, said = post("/api/preview", headless(work))
    assert status == 200 and codes(said) == ["error"]
    assert said["refused"][0]["problem"] == pagehandlers.UNEXPECTED.format("RuntimeError")
    assert said["ticket"] is None


def test_a_terminal_launch_is_answered_with_the_command_to_copy(work, tmp_path,
                                                               monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))  # the terminal's PATH is the user's, not ours
    said = previewed({"seat": "", "values": {"cwd": str(work), "model": "opus"},
                      "off_posture": False})
    assert said["refused"] == [] and said["target"] == "terminal"
    assert said["ticket"] is None and said["request_id"] is None
    assert said["command"] == f"moxi launcher run --cwd={work} --model=opus"


def test_the_ticket_key_is_made_once_private_and_replaced_when_bad(work, harness):
    previewed(headless(work))
    key = Path(store.path()).parent / pagehandlers.KEY_FILE
    first_key = key.read_bytes()
    assert len(first_key) == 32
    if os.name == "posix":
        assert stat.S_IMODE(key.stat().st_mode) == 0o600
    previewed(headless(work))
    assert key.read_bytes() == first_key
    key.write_bytes(b"short")
    assert len(pagehandlers.page_key()) == 32 and key.read_bytes() != first_key


def test_a_ticket_holds_only_for_its_request_until_it_expires(work):
    body = headless(work)
    issued, _ = pagehandlers.ticket(body, "r1", now=1000.0)
    assert pagehandlers.verify({**body, "ticket": issued}, now=1000.0) == ("r1", None)
    assert pagehandlers.verify({**body, "ticket": issued}, now=1600.0) == ("r1", None)
    _, late = pagehandlers.verify({**body, "ticket": issued}, now=1601.0)
    assert late["code"] == "expired"
    changed = headless(work, model="opus")
    # Each part of the request the ticket was issued for binds it: the values, the rows
    # left out, the seat, the project preset, the posture allowance and the request id.
    for bad in ({**changed, "ticket": issued}, {**body, "leave_out": ["model"], "ticket": issued},
                {**body, "seat": "other", "ticket": issued},
                {**body, "project_preset": "other", "ticket": issued},
                {**body, "off_posture": True, "ticket": issued},
                {**body, "ticket": "r2" + issued[2:]},
                {**body, "ticket": "nonsense"}, {**body, "ticket": "../x.1.ab"}):
        rid, refused = pagehandlers.verify(bad, now=1000.0)
        assert rid is None and refused["code"] == "bad-ticket"



def test_a_ticket_binds_the_rows_left_out_in_any_order(work):
    body = {**headless(work), "leave_out": ["model", "add_dir"]}
    issued, _ = pagehandlers.ticket(body, "r1", now=1000.0)
    same = {**body, "leave_out": ["add_dir", "model"], "ticket": issued}
    assert pagehandlers.verify(same, now=1000.0) == ("r1", None)
    fewer = {**body, "leave_out": ["model"], "ticket": issued}
    assert pagehandlers.verify(fewer, now=1000.0)[1]["code"] == "bad-ticket"


def test_a_ticket_whose_signature_is_not_hex_is_a_bad_ticket(work):
    body = headless(work)
    issued, _ = pagehandlers.ticket(body, "r1", now=1000.0)
    head = issued.rsplit(".", 1)[0]
    for sig in ("é" * 64, "\u00ff", ""):
        rid, refused = pagehandlers.verify({**body, "ticket": f"{head}.{sig}"}, now=1000.0)
        assert rid is None and refused["code"] == "bad-ticket"

# --- /api/launch -----------------------------------------------------------------------------

def ticketed(body: dict, request_id: str = "r1") -> dict:
    return {**body, "ticket": pagehandlers.ticket(body, request_id)[0]}


def test_a_launch_writes_its_request_file_and_spawns_its_job_detached(work, harness,
                                                                      monkeypatch):
    spawned = Spawned()
    monkeypatch.setattr(pagehandlers, "_spawn", spawned)
    said = previewed(headless(work, model="opus"))
    status, answer = post("/api/launch", {**headless(work, model="opus"),
                                          "ticket": said["ticket"]})
    rid = said["request_id"]
    assert (status, answer) == (202, {"status": f"/api/launches?request={rid}"})
    [call] = spawned.calls
    assert Path(call["argv"][0]).name.startswith("moxi-launcher-job")
    assert call["argv"][1:] == ["launch", rid] and call["detached"] is True
    assert call["output"] == targets.run_log(rid)
    assert "MOXI_LAUNCHER_REQUEST" not in call["env"]
    path = targets.request_file(rid)
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    data = json.loads(path.read_text())
    assert data["act"] == "launch" and data["request_id"] == rid
    assert data["typed"]["model"] == "opus" and data["typed"]["cwd"] == str(work)
    assert data["left_out"] == [] and "via" not in data
    # A second use of the ticket is a 409, and spawns nothing.
    status, answer = post("/api/launch", {**headless(work, model="opus"),
                                          "ticket": said["ticket"]})
    assert status == 409 and rid in answer["conflict"]
    assert len(spawned.calls) == 1


def test_a_ticket_used_after_its_job_ended_is_a_409_too(work, harness, monkeypatch):
    spawned = Spawned()
    monkeypatch.setattr(pagehandlers, "_spawn", spawned)
    body = ticketed(headless(work))
    conn = store.connect()
    store.add_event(conn, store.LAUNCH_REFUSED, {"code": "no-cwd"}, request_id="r1")
    conn.close()
    status, answer = post("/api/launch", body)
    assert status == 409 and spawned.calls == []
    assert not targets.request_file("r1").exists()


def test_a_bad_or_expired_ticket_is_refused_and_starts_nothing(work):
    body = headless(work)
    status, said = post("/api/launch", {**body, "ticket": "r1.1.ab"})
    assert status == 200 and said["refused"]["code"] == "bad-ticket"
    issued = pagehandlers.ticket(body, "r1", now=0.0)[0]
    status, said = post("/api/launch", {**body, "ticket": issued})
    assert status == 200 and said["refused"]["code"] == "expired"
    assert not targets.runs_dir().exists() or not list(targets.runs_dir().iterdir())


def test_a_terminal_launch_is_never_run_by_the_page(work):
    body = ticketed({"values": {"cwd": str(work), "model": "opus"}})
    status, said = post("/api/launch", body)
    assert status == 200 and said["refused"]["code"] == "terminal"
    assert said["command"] == f"moxi launcher run --cwd={work} --model=opus"
    assert not targets.request_file("r1").exists()


def test_a_launch_refused_again_at_launch_writes_nothing(harness):
    body = ticketed({"values": {"target": "headless", "brief": BRIEF}})
    status, said = post("/api/launch", body)
    assert status == 200 and said["refused"]["code"] == "no-cwd"
    assert not targets.request_file("r1").exists()


def test_a_job_that_does_not_start_leaves_no_request_file(work, harness, monkeypatch):
    def broken(argv, **kw):
        raise OSError(2, "No such file: '/home/someone/bin/moxi-launcher-job'")

    monkeypatch.setattr(pagehandlers, "_spawn", broken)
    status, said = post("/api/launch", ticketed(headless(work)))
    assert status == 200 and said["refused"]["code"] == targets.SPAWN_FAILED
    assert "someone" not in said["refused"]["problem"]
    assert not targets.request_file("r1").exists()


def test_preview_then_launch_then_the_row_answers_the_status_path(work, harness,
                                                                  monkeypatch):
    spawned = Spawned(run=True)
    monkeypatch.setattr(pagehandlers, "_spawn", spawned)
    body = headless(work)
    said = previewed(body)
    status, answer = post("/api/launch", {**body, "ticket": said["ticket"]})
    assert status == 202
    spawned.join()
    rid = said["request_id"]
    [launched] = requested(rid)["launches"]
    assert launched["request_id"] == rid and launched["state"] == "started"
    assert launched["cwd"] == str(work) and launched["target"] == "headless"
    run = harness.one()
    # What ran is what the preview showed, but the Claude session id each one mints.
    assert run["cwd"] == str(work) and len(run["argv"]) == len(said["argv"])
    assert launched["session_id"] in run["argv"]
    assert [w for w in run["argv"][1:] if not _uuid(w)] == [
        w for w in said["argv"][1:] if not _uuid(w)]
    assert not targets.request_file(rid).exists()


def _uuid(word: str) -> bool:
    try:
        uuid.UUID(word)
    except ValueError:
        return False
    return True


# -- the rows a page launch takes on its target --------------------------------------------

@pytest.fixture
def toy_acp(monkeypatch):
    """The toy plain harness with an `acp` mode whose `links` add comms, with comms,
    slots and projects installed."""
    from test_catalog_fields import install_acp

    install_acp(monkeypatch)
    monkeypatch.setattr(slots, "links", lambda name: name in {"comms", "projects", "slots"})


TOY_DIRECTOR_NOT_TAKEN = ("director is not taken by toy launches",
                          "leave director out: a toy launch uses slots, projects")


def test_a_page_launch_takes_a_row_its_own_target_takes(toy_acp, work):
    values = {"harness": "toy", "target": "acp", "director": ["d"], "cwd": str(work)}
    request, command = pagehandlers.launch_request({"values": values}, "r1")
    assert request.typed["director"] == ["d"] and request.typed["target"] == "acp"
    assert "--director=d" in command
    with pytest.raises(catalog.NeedsModule) as caught:
        pagehandlers.launch_request({"values": {**values, "target": "slot"}}, "r1")
    assert (caught.value.problem, caught.value.hint) == TOY_DIRECTOR_NOT_TAKEN


@pytest.mark.parametrize("table", ['[seat.s]\nharness = "toy"\ntarget = "{target}"\n',
                                   '[defaults]\nharness = "toy"\ntarget = "{target}"\n'
                                   '[seat.s]\n'])
def test_a_page_launch_reads_the_target_its_layers_set(toy_acp, work, table):
    body = {"seat": "s", "values": {"director": ["d"], "cwd": str(work)}}
    write_presets(table.format(target="acp"))
    request, _ = pagehandlers.launch_request(body, "r1")
    assert request.typed["director"] == ["d"] and "target" not in request.typed
    write_presets(table.format(target="slot"))
    with pytest.raises(catalog.NeedsModule) as caught:
        pagehandlers.launch_request(body, "r1")
    assert (caught.value.problem, caught.value.hint) == TOY_DIRECTOR_NOT_TAKEN
    # The request's own target wins over the layers'.
    request, _ = pagehandlers.launch_request(
        {"seat": "s", "values": {**body["values"], "target": "acp"}}, "r1")
    assert request.typed["director"] == ["d"] and request.typed["target"] == "acp"


def test_a_launch_made_again_keeps_a_row_its_acp_launch_took(toy_acp):
    stored = {"director": ["d"], "target": "acp",
              "sources": {"director": presets.TYPED, "target": presets.TYPED}}
    launched = store.LaunchRow(**{**dict.fromkeys(store.COLUMNS), "request_id": "r1",
                                  "harness": "toy", "target": "acp",
                                  "values_json": json.dumps(stored)})
    handed = pagehandlers.request_of(launched, pagehandlers._available())
    assert handed["values"]["director"] == ["d"] and handed["not_offered"] == []


# --- the launch job --------------------------------------------------------------------------

def request_file(request_id: str = "r1", **data) -> Path:
    return job.write_request(request_id, {"act": "launch", "request_id": request_id,
                                          "typed": {}, "extra": [], **data})


def test_the_job_launches_the_request_and_deletes_its_file(work, harness):
    path = request_file(typed={"target": "headless", "cwd": str(work), "brief": BRIEF})
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert job.main(["launch", "r1"]) == 0
    got = row("r1")
    assert got.state == "started" and got.cwd == str(work)
    assert harness.one()["cwd"] == str(work)
    assert not path.exists()


def test_a_second_request_file_for_one_id_is_refused():
    request_file()
    with pytest.raises(FileExistsError):
        request_file()


def test_a_request_file_is_written_through_a_temp_name_shorter_than_its_own(monkeypatch):
    request_id = str(uuid.uuid4())
    handed: list[str] = []
    real = job.files.atomic_write

    def atomic_write(path, *args, **kwargs):
        handed.append(Path(path).name)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(job.files, "atomic_write", atomic_write)
    path = request_file(request_id)
    assert len(handed) == 1 and re.fullmatch(r"\.[0-9a-f]{8}\.tmp", handed[0]), handed
    # atomic_write's own temp beside it: `.<name>.<8 hex>.tmp`.
    assert len(f".{handed[0]}.{'0' * 8}.tmp") < len(path.name)
    assert [entry.name for entry in path.parent.iterdir()] == [path.name]


def test_a_request_file_whose_path_is_just_inside_windows_limit_is_written(tmp_path,
                                                                           monkeypatch):
    request_id = str(uuid.uuid4())
    # A folder deep enough that the request file's path is 255 characters, under the
    # 260 of a Windows without long paths.
    left = 255 - len(f"{request_id}{targets.REQUEST_FILE}") - 1 - len(str(tmp_path))
    if left < 2:
        pytest.skip(f"the temp folder {tmp_path} is too deep for this test")
    deep = tmp_path
    while left > 52:
        deep, left = deep / ("d" * 50), left - 51
    deep = deep / ("e" * (left - 1))
    monkeypatch.setattr(targets, "runs_dir", lambda env=None: deep)
    path = request_file(request_id)
    assert len(str(path)) == 255
    assert json.loads(path.read_text(encoding="utf-8"))["request_id"] == request_id


@pytest.mark.parametrize("typed,code", [
    ({"target": "headless", "brief": BRIEF}, "no-cwd"),
    ({"target": "headless", "brief": BRIEF, "cwd": "/nowhere/at/all"}, "no-cwd"),
    ({"cwd": "WORK", "brief": BRIEF}, "not-run"),
    ({"target": "headless", "cwd": "WORK"}, "no-brief"),
    ({"target": "headless", "cwd": "WORK", "brief": BRIEF, "slot": "3"}, "needs-module"),
])
def test_a_refusal_before_the_row_is_recorded_under_the_request_id(typed, code, harness,
                                                                   work):
    typed = {k: str(work) if v == "WORK" else v for k, v in typed.items()}
    path = request_file(typed=typed)
    assert job.run_request("r1") == "refused"
    assert row("r1") is None and not path.exists()
    said = requested("r1")
    assert said["launches"] == [] and said["refused"]["code"] == code
    assert said["refused"]["problem"] and said["refused"]["hint"]
    assert harness.runs() == []


def test_the_job_reads_the_rows_a_request_file_leaves_out():
    request = job.launch_request("r1", {"typed": {}, "extra": [],
                                        "left_out": ["model", "add_dir"]})
    assert tuple(request.left_out) == ("model", "add_dir")
    assert tuple(job.launch_request("r1", {"typed": {}, "extra": []}).left_out) == ()
    with pytest.raises(job.NotHere):
        job.launch_request("r1", {"typed": {}, "extra": [], "left_out": "model"})


def test_the_job_launches_without_the_rows_its_request_leaves_out(work, harness):
    write_presets(f'[defaults]\ncwd = {toml_string(work)}\nmodel = "opus"\n')
    request_file(typed={"target": "headless", "brief": BRIEF}, left_out=["model"])
    assert job.main(["launch", "r1"]) == 0
    assert row("r1").state == "started" and row("r1").values["model"] == ""
    assert "opus" not in harness.one()["argv"]


@pytest.mark.parametrize("table", ["[defaults]", "[seat.planner]"])
def test_a_page_launch_job_refuses_changed_values_after_the_request_was_accepted(
        work, harness, monkeypatch, table):
    def save(model: str):
        write_presets(f'{table}\ncwd = {toml_string(work)}\nmodel = "{model}"\n')

    save("opus")
    body = {"values": {"target": "headless", "brief": BRIEF}}
    if table == "[seat.planner]":
        body["seat"] = "planner"
    body["form_version"] = pagehandlers.form(seat=body.get("seat"))["form_version"]
    shown = previewed(body)
    assert not shown["refused"], shown
    assert "opus" in shown["argv"], shown
    spawned = Spawned()
    monkeypatch.setattr(pagehandlers, "_spawn", spawned)
    status, _ = post("/api/launch", {**body, "ticket": shown["ticket"],
                                     "resolution": shown["resolution"]})
    assert status == 202
    request_id = shown["request_id"]
    save("sonnet")
    assert job.run_request(request_id) == "refused"
    assert requested(request_id)["refused"]["code"] == "resolution-changed"
    assert row(request_id) is None and harness.runs() == []


def test_a_request_leaving_out_the_only_place_is_refused_no_cwd(work, harness):
    write_presets(f'[defaults]\ncwd = {toml_string(work)}\n')
    path = request_file(typed={"target": "headless", "brief": BRIEF}, left_out=["cwd"])
    assert job.run_request("r1") == "refused"
    assert requested("r1")["refused"]["code"] == "no-cwd"
    assert row("r1") is None and not path.exists() and harness.runs() == []


def test_a_launch_past_its_wait_is_recorded_timed_out(work):
    release = threading.Event()

    def slow(request, **kw):
        release.wait(30)

    path = request_file(typed={"target": "headless", "cwd": str(work), "brief": BRIEF})
    try:
        assert job.run_request("r1", wait_s=0.2, launch=slow) == "timed-out"
    finally:
        release.set()
    assert requested("r1")["refused"]["code"] == "timed-out"
    assert not path.exists()


def test_a_request_file_that_cant_be_read_is_recorded(monkeypatch):
    path = targets.request_file("r1")
    path.parent.mkdir(parents=True)
    path.write_text("not json")
    assert job.run_request("r1") == "refused"
    assert requested("r1")["refused"]["code"] == "not-run"
    assert not path.exists()
    assert job.run_request("r2") == "refused"  # no file at all


def test_an_unexpected_failure_names_only_its_class(work):
    def broken(request, **kw):
        raise RuntimeError("/home/someone/private")

    request_file(typed={"target": "headless", "cwd": str(work), "brief": BRIEF})
    assert job.run_request("r1", launch=broken) == "refused"
    refused = requested("r1")["refused"]
    assert refused["code"] == "error"
    assert refused["problem"] == job.UNEXPECTED_JOB.format("RuntimeError")


def test_the_sweep_takes_an_old_request_file():
    path = request_file()
    old = time.time() - 100 * 86400
    os.utime(path, (old, old))
    swept = targets.sweep(keep_days=90)
    assert path.name in swept.removed and not path.exists()


@pytest.mark.parametrize(("pinned", "more"), [
    ('target = "slot"', ""), ('target = "slot"\nslot = "7"', " --leave-out slot"),
    ('target = "headless"', "")])
def test_a_terminal_launchs_command_names_the_terminal_where_the_defaults_pin_another_target(
        work, tmp_path, monkeypatch, pinned, more):
    monkeypatch.setenv("PATH", str(tmp_path))
    write_presets(f"[defaults]\n{pinned}\n")
    # What the box on the shell's home sends, empty, for a launch in the user's terminal.
    said = previewed({"values": {"harness": "claude", "cwd": str(work), "target": "terminal"},
                      "leave_out": ["brief", "slot"]})
    assert said["refused"] == [] and said["target"] == "terminal"
    assert said["command"] == f"moxi launcher run --cwd={work} --target=terminal{more}"
    # Pasted, the command starts in the terminal: the pinned target does not take it.
    _, composition = command_line_preview(said["command"].split()[3:])
    assert composition.target == "terminal"


# --- a seat's name typed on Home -------------------------------------------------------------

class _NoProject(Exception):
    def __init__(self, key):
        self.key, self.fix = key, f"moxi projects add {key}"
        super().__init__(f"no project is named {key!r}")


@pytest.fixture
def seat_named(tmp_path, monkeypatch, harness):
    """comms and projects installed as stand-ins: comms answers every name free and takes a
    headless Claude launch's name, projects holds project `proj-a` and agent home `scout`;
    seat `planner` takes the comms name `planner`."""
    table = {key: SimpleNamespace(key=key, root=str(tmp_path / key), kind=kind, lead=None,
                                  associated=(), agents=(), notes_root=None)
             for key, kind in (("proj-a", "project"), ("scout", "agent"))}
    for project in table.values():
        Path(project.root).mkdir()

    def get_project(key):
        if key in table:
            return table[key]
        raise _NoProject(key)

    def for_path(path):
        return next((p for p in table.values()
                     if path == p.root or path.startswith(p.root + os.sep)), None)

    found = modules.Found(name="projects", state=modules.PRESENT, interfaces=frozenset({1}),
                          api=SimpleNamespace(get=get_project, for_path=for_path,
                                              NotFound=_NoProject))
    real_available, real_load = modules.available, modules.load
    monkeypatch.setattr(modules, "available",
                        lambda name: name == "projects" or real_available(name))
    monkeypatch.setattr(modules, "load", lambda name, interface=None: found
                        if name == "projects" else real_load(name, interface=interface))
    asked: list = []

    def identity_state(name, scope=None, *, timeout_s: float = 2.0):
        asked.append((name, scope))
        return SimpleNamespace(qualified=name, state="free", holder=None, module=None,
                               reason=None, registered=False)

    comms = SimpleNamespace(identity_state=identity_state,
                            HEADLESS=frozenset({"claude", "codex"}), CODEX_RESUME=True,
                            BIND_WAIT=5.0, ENDS_ON_BIND_TIMEOUT=frozenset({"claude", "codex"}))
    monkeypatch.setattr(slots, "links", lambda name: name in {"comms", "projects"})
    monkeypatch.setattr(presets, "comms_api", lambda: comms)
    write_presets('[seat.planner]\nharness = "claude"\nidentity = "planner"\n')
    return SimpleNamespace(projects=table, asked=asked)


@pytest.fixture(params=["person", "agent"])
def asker(request, monkeypatch):
    """Who the page server and the job run under: a person, or an agent (a harness above
    them, and the queue's stamp on a command job). The core's agent test names no harness
    inside a test run, so it is stood in for."""
    if request.param == "agent":
        monkeypatch.setattr(terminal, "agent", lambda view=None, run=None: "claude")
        monkeypatch.setenv(api.QUEUE_RUN_ENV, "q-1")
    else:
        monkeypatch.setattr(terminal, "agent", lambda view=None, run=None: None)
        monkeypatch.delenv(api.QUEUE_RUN_ENV, raising=False)
    return request.param


def _goes_through_on_home(body: dict, monkeypatch) -> None:
    """`body` previews with no refusal, and its launch job's request meets none."""
    said = previewed(body)
    assert codes(said) == [], said["refused"]
    assert said["identity"] == "planner"
    spawned = Spawned()
    monkeypatch.setattr(pagehandlers, "_spawn", spawned)
    status, _ = post("/api/launch", {**body, "ticket": said["ticket"]})
    assert status == 202 and len(spawned.calls) == 1
    checked = []

    def launch(request, **kw):
        assert request.from_page
        checked.append(api.check(request))
        if checked[-1]:
            raise checked[-1][0]
        return SimpleNamespace(state="started")

    assert job.run_request(said["request_id"], launch=launch) == "started"
    assert checked == [[]]


@pytest.mark.parametrize("place", ["proj-a", "scout"], ids=["project", "agent-home"])
def test_a_launch_from_home_under_a_seats_name_goes_through(seat_named, asker, place,
                                                            monkeypatch):
    body = {"values": {"harness": "claude", "target": "headless", "project": place,
                       "identity": "planner", "brief": BRIEF}}
    _goes_through_on_home(body, monkeypatch)


def test_a_recent_launch_under_a_seats_name_goes_through(seat_named, asker, monkeypatch):
    body = {"values": {"harness": "claude", "target": "headless", "project": "proj-a",
                       "identity": "planner", "brief": BRIEF}}
    request, _ = pagehandlers.launch_request(body, "r0")
    resolved = presets.resolve(request)
    conn = store.connect()
    try:
        store.insert(conn, request_id="r0", by="ann", harness="claude", target="headless",
                     cwd=str(resolved.cwd), project_key=resolved.project_key,
                     values={**resolved.values, "sources": dict(resolved.sources),
                             "filled": []},
                     argv=["claude"], env={}, posture="", identity="planner", brief=BRIEF,
                     session_id=str(uuid.uuid4()))
        store.set_state(conn, "r0", "started")
        recent = store.get(conn, "r0")
    finally:
        conn.close()
    handed = pagehandlers.request_of(recent, pagehandlers._available())
    assert handed["values"]["identity"] == "planner"
    again = pagehandlers.body_of(handed)
    again["values"] = {**again["values"], "target": "headless"}
    _goes_through_on_home(again, monkeypatch)
