"""A launch's start count through the page server: `GET /api/start-texts` and
`POST /api/start-count`, through loopback's strict app, with the real turns count.

The answer's figures and words are the command line's for the same request, with nothing
off and with names off; a saved seat's own list, then the defaults' list, matches
`preview` for that seat; a folder of its own that isn't there is counted and nothing on
disk changes; the tool and the place follow `[defaults]`, the home folder standing in for
none; a count is kept under an id that counts again without asking the packages, and an
id that is gone is no error; no answer and no log line holds a start text; turns absent or
older, a refusal and a failure are said; and each row says whether it has a switch.
"""

from __future__ import annotations

import collections
import json
import logging
import os
import sqlite3
import threading
from contextlib import closing
from types import SimpleNamespace

import pytest
from moxi import modules
from moxi_dev.testing import toml_string
from test_page import get, loopback, post, write_presets
from test_page_name import settings_file

from moxi_launcher import (api, cli, first, live, page, pagehandlers, presets, slots, start_count,
                           start_count_page, store)

turns = first.turns_api(quiet=True)
PREVIEWS = "moxi.turns.start_previews"


@pytest.fixture(autouse=True)
def fresh(monkeypatch, real_start_count):
    """Each test logs each failure class anew, reads no module as installed unless it
    says so, keeps no count of another's, and counts for real."""
    monkeypatch.setattr(pagehandlers, "_logged", set())
    monkeypatch.setattr(slots, "links", lambda name: False)
    monkeypatch.setattr(start_count_page, "_kept", collections.OrderedDict())


@pytest.fixture
def work(tmp_path):
    where = tmp_path / "work"
    where.mkdir()
    return where


@pytest.fixture
def asked(monkeypatch):
    """turns' `start_parts`, each request it is asked kept."""
    seen = []
    real = turns.start_parts

    def start_parts(request, **kw):
        seen.append(request)
        return real(request, **kw)
    monkeypatch.setattr(turns, "start_parts", start_parts)
    return seen


def launch(work=None, **values):
    shown = {"harness": "claude", **values}
    if work is not None:
        shown["cwd"] = str(work)
    return {"values": shown}


def count(body):
    status, said = post("/api/start-count", body)
    assert status == 200, said
    return said


def up(said):
    assert (said["state"], said["why"], said["detail"]) == ("up", None, None), said
    return said


# -- the table ----------------------------------------------------------------------------


def test_both_routes_are_declared_and_neither_is_the_gateways():
    routes = {route["path"]: route for route in loopback().export(page.PAGE)["routes"]}
    assert routes["/api/start-texts"]["kind"] == "read"
    assert routes["/api/start-count"]["kind"] == "act"
    assert not routes["/api/start-texts"]["gateway"]
    assert not routes["/api/start-count"]["gateway"]
    assert set(routes["/api/start-count"]["body"]) == {"launch", "own_folder", "off", "count"}
    held = []

    class Call:
        body = {"launch": {}}

        def busy(self, what):
            held.append(what)
            from contextlib import nullcontext
            return nullcontext()

    start_count_page.count_start(Call())
    start_count_page.read_start_texts(Call())
    assert held == ["preview", "read"]


# -- the same figures ---------------------------------------------------------------------


@pytest.mark.parametrize("off", [None, ["memory", "notes"]])
@pytest.mark.parametrize(("harness", "target", "name", "room_tokens", "filename", "own_tokens"), [
    ("claude", "terminal", "Claude Code", 3170, "CLAUDE.md", 200),
    ("codex", "acp", "Codex", 2250, "AGENTS.md", 150),
])
def test_the_figures_and_words_are_the_command_lines(
        work, off, harness, target, name, room_tokens, filename, own_tokens, monkeypatch, capsys):
    monkeypatch.setattr(slots, "links", lambda name: name == "turns")
    monkeypatch.setattr(presets, "acp_host", lambda: "/bin/acp-host")
    monkeypatch.setattr(presets, "acp_command", lambda harness, env=None: ("agent-acp",))
    body = launch(work, harness=harness, target=target, instructions="Lead the build.")
    (work / filename).write_text("x" * 600, encoding="utf-8")
    if off is not None:
        body["values"]["start_text_off"] = off
    said = up(count({"launch": body, **({} if off is None else {"off": off})}))
    assert said["room_tokens"] == room_tokens
    request, command = pagehandlers.launch_request(body, "r1")
    composition = api.preview(request)
    found = api.start_count(request, composition)
    preview = ["preview", *command[3:]]
    assert cli.main([*preview, "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)["start_cost"]
    assert (said["total_tokens"], said["at_least"], said["used_tokens"],
            said["room_tokens"], said["reached"]) == (
        shown["total_tokens"], shown["at_least"], shown["used_tokens"],
        shown["room_tokens"], shown["reached"])
    assert [(row["name"], row["kind"], row["tokens"], row["is_off"]) for row in said["rows"]] == [
        (row["name"], row["kind"], row["tokens"], row["is_off"]) for row in shown["rows"]]
    assert said["own"]["total_tokens"] == shown["own_files"]["total_tokens"] == own_tokens
    assert (said["own"]["every_project_tokens"], said["own"]["this_folder_tokens"]) == (
        0, own_tokens)
    cost = found.cost()
    words = [start_count.about(row, lambda chars: turns.rounded_tokens(chars, harness))
             for row in cost.rows]
    assert [row["about"] for row in said["rows"]] == words
    assert cli.main(preview) == 0
    block = capsys.readouterr().out.splitlines()
    assert (f"at its start, about {said['total_tokens']:,} tokens on {harness} "
            f"(estimate; start text {said['used_tokens']:,} of {room_tokens:,}):") in block
    assert f"your own instruction files, about {own_tokens} (not in the total):" in block
    for word in filter(None, words):
        assert any(line.endswith(word) for line in block), word
    if off is not None:
        memory = next(row for row in said["rows"] if row["name"] == "memory")
        assert memory["is_off"] and memory["tokens"] == 0
    assert said["estimate"] == start_count.ESTIMATE == "Estimated from the text itself."
    assert said["harness_name"] == name and said["is_home"] is False
    assert said["not_counted"] == (
        f"Not counted: {name}'s own prompt, tools and memory notes, and other tools' "
        "servers. Guards add nothing here and always run.")


def _same_figures(said, shown):
    assert (said["total_tokens"], said["at_least"], said["used_tokens"],
            said["room_tokens"], said["reached"]) == (
        shown["total_tokens"], shown["at_least"], shown["used_tokens"],
        shown["room_tokens"], shown["reached"])
    assert [(row["name"], row["kind"], row["tokens"], row["is_off"]) for row in said["rows"]] == [
        (row["name"], row["kind"], row["tokens"], row["is_off"]) for row in shown["rows"]]
    assert said["own"]["total_tokens"] == shown["own_files"]["total_tokens"]


def test_a_saved_seat_counts_as_preview_does_and_clear_counts_the_defaults(work, monkeypatch, capsys):
    monkeypatch.setattr(slots, "links", lambda name: name == "turns")
    write_presets('[defaults]\nstart_text_off = ["notes"]\n\n'
                  '[seat.scout]\nharness = "claude"\n'
                  f'cwd = {toml_string(str(work))}\n'
                  'start_text_off = ["memory"]\n')
    (work / "CLAUDE.md").write_text("x" * 600, encoding="utf-8")
    before = presets.path().read_bytes()
    launch = {"seat": "scout", "values": {}, "leave_out": [], "off_posture": False}

    def preview(*words):
        code = cli.main(["preview", "--seat", "scout", *words, "--json"])
        captured = capsys.readouterr()
        assert code == 0, captured.err
        return json.loads(captured.out)["start_cost"]

    def off_names(said):
        return [row["name"] for row in said["rows"] if row["is_off"]]

    said = up(count({"launch": launch, "own_folder": False, "off": ["memory"]}))
    assert presets.path().read_bytes() == before
    _same_figures(said, preview())
    own = off_names(said)
    assert "memory" in own

    said = up(count({"launch": launch, "own_folder": False, "off": ["notes"]}))
    assert presets.path().read_bytes() == before
    _same_figures(said, preview("--start-text-off", "notes"))
    cleared = off_names(said)
    assert "memory" not in cleared
    assert cleared != own


# -- a folder of its own --------------------------------------------------------------------


def snapshot(roots) -> dict[str, bytes]:
    found = {}
    for root in roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if path.is_file() and not path.name.endswith(("-wal", "-shm")):
                found[str(path)] = path.read_bytes()
            elif path.is_dir():
                found[str(path)] = b"<dir>"
    return found


@pytest.fixture
def agents_dir(work, monkeypatch):
    """projects installed, its agents folder under `work`."""
    import moxi.paths

    monkeypatch.setattr(slots, "links", lambda name: name == "projects")
    modules.reset()
    where = work / "agents"
    where.mkdir()
    config = moxi.paths.Layout("projects").config_dir()
    config.mkdir(parents=True, exist_ok=True)
    (config / "config.toml").write_text(f"agents_dir = {toml_string(str(where))}\n")
    return where


def test_a_dir_not_there_yet_is_counted_and_nothing_on_disk_changes(
        agents_dir, work, fence, asked):
    roots = [fence.home, fence.short, fence.anchor_home, work]
    before = snapshot(roots)
    said = up(count({"launch": launch(identity="scout"), "own_folder": True}))
    assert said["rows"] and said["count"] is not None
    assert [request.cwd for request in asked] == [str(agents_dir / "scout")]
    assert not (agents_dir / "scout").exists()
    assert snapshot(roots) == before


@pytest.mark.parametrize("name", ["../x", ".hidden", "a/b", ""])
def test_a_name_that_cant_name_a_dir_is_refused(agents_dir, asked, name):
    said = count({"launch": launch(identity=name) if name else launch(), "own_folder": True})
    assert (said["state"], said["why"], said["count"]) == ("error", "refused", None)
    assert said["detail"] == ("an agent with a folder of its own needs a name that can name "
                              "that folder")
    assert asked == [] and said["rows"] == [] and said["total_tokens"] is None


def test_without_projects_an_own_dir_is_refused(asked):
    said = count({"launch": launch(identity="scout"), "own_folder": True})
    assert said["why"] == "refused" and asked == []


# -- the tool and the place -----------------------------------------------------------------


def test_the_tool_and_the_place_follow_the_defaults(work, asked):
    write_presets('[defaults]\nharness = "codex"\n')
    said = up(count({"launch": {"values": {}}}))
    assert (said["harness_name"], said["is_home"]) == ("Codex", True)
    assert (asked[-1].harness, asked[-1].cwd) == ("codex", pagehandlers._home())
    write_presets(f'[defaults]\nharness = "codex"\ncwd = {toml_string(str(work))}\n')
    said = up(count({"launch": {"values": {}}}))
    assert said["is_home"] is False and asked[-1].cwd == str(work)


def test_a_picked_project_is_counted_at_its_root(agents_dir, asked, terminal_record):
    terminal_record()
    status, made = post("/api/new-agent", {"name": "scout"})
    assert status == 200 and made["refused"] is None, made
    said = up(count({"launch": launch(project="scout")}))
    assert said["is_home"] is False
    assert os.path.normcase(asked[-1].cwd) == os.path.normcase(str(agents_dir / "scout"))


# -- the kept counts ------------------------------------------------------------------------


def test_an_id_counts_again_without_asking(work, asked):
    body = launch(work)
    said = up(count({"launch": body}))
    again = up(count({"launch": body, "count": said["count"], "off": ["memory"]}))
    assert len(asked) == 1 and again["count"] == said["count"]
    assert next(row for row in again["rows"] if row["name"] == "memory")["is_off"]
    back = up(count({"launch": body, "count": said["count"]}))
    assert len(asked) == 1 and back["rows"] == said["rows"]


def asks_again(body, old, asked):
    """A count of `body` with the id `old` that asks the packages, and whose new id then
    counts again without asking."""
    before = len(asked)
    said = up(count({"launch": body, "count": old}))
    assert len(asked) == before + 1 and said["count"] not in (None, old) and said["rows"]
    again = up(count({"launch": body, "count": said["count"], "off": ["memory"]}))
    assert len(asked) == before + 1 and again["count"] == said["count"]
    return said


def test_a_failed_cost_has_no_count_id(work, asked, monkeypatch):
    def fail(*_a, **_kw):
        raise RuntimeError("the parts could not be counted")

    monkeypatch.setattr(turns, "start_cost", fail)
    said = count({"launch": launch(work)})
    assert len(asked) == 1
    assert (said["why"], said["detail"], said["count"]) == (
        "failed", "the count failed (RuntimeError)", None)


def test_failed_costs_leave_a_successful_count_in_place(work, asked, monkeypatch):
    body = launch(work)
    valid = up(count({"launch": body}))["count"]

    def fail(*_a, **_kw):
        raise RuntimeError("the parts could not be counted")

    with monkeypatch.context() as patched:
        patched.setattr(turns, "start_cost", fail)
        for one in range(start_count_page.KEPT_MAX):
            assert count({"launch": launch(work, model=f"m{one}")})["why"] == "failed"
    before = len(asked)
    assert up(count({"launch": body, "count": valid}))["count"] == valid
    assert len(asked) == before


def test_an_id_that_is_gone_asks_again_and_gives_a_new_one(work, asked, monkeypatch):
    body = launch(work)
    first_id = up(count({"launch": body}))["count"]
    # Another launch, and another own_folder, with that id.
    asks_again(launch(work, model="sonnet"), first_id, asked)
    assert count({"launch": body, "own_folder": False, "count": first_id})["count"] == first_id
    asks_again(body, "no-such-count", asked)
    # Past the ten minutes.
    now = [1000.0]
    monkeypatch.setattr(start_count_page, "time", SimpleNamespace(monotonic=lambda: now[0]))
    kept = up(count({"launch": body}))["count"]
    now[0] += start_count_page.KEEP_S - 1
    assert count({"launch": body, "count": kept})["count"] == kept
    now[0] += 1
    asks_again(body, kept, asked)
    # Dropped for a ninth.
    oldest = up(count({"launch": body}))["count"]
    for one in range(start_count_page.KEPT_MAX):
        up(count({"launch": launch(work, model=f"m{one}")}))
    assert len(start_count_page._kept) == start_count_page.KEPT_MAX
    asks_again(body, oldest, asked)


def test_two_counts_at_once_are_both_right(work, tmp_path, asked):
    other = tmp_path / "other"
    other.mkdir()
    bodies = [launch(work), launch(other, model="sonnet")]
    answers: dict[int, dict] = {}

    def one(at):
        answers[at] = count({"launch": bodies[at]})
    threads = [threading.Thread(target=one, args=(at,)) for at in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert sorted(request.cwd for request in asked) == sorted([str(work), str(other)])
    assert answers[0]["count"] != answers[1]["count"]
    for at in range(2):
        up(answers[at])
        again = up(count({"launch": bodies[at], "count": answers[at]["count"]}))
        assert again["rows"] == answers[at]["rows"]
    assert len(asked) == 2


# -- no text --------------------------------------------------------------------------------


class Preview:
    def __init__(self, name, function):
        self.name = name
        self._function = function

    def load(self):
        return self._function


def test_no_answer_and_no_log_line_holds_a_start_text(work, monkeypatch, caplog):
    marks = ["preview-mark-6c1f", "defaults-mark-29ab", "file-mark-d3e0"]

    def toys(request):
        return [turns.StartPart(kind="text", text=marks[0], route="launch", note="its toys"),
                turns.StartPart(kind="tools", text=marks[0], later_text=marks[0] * 3),
                turns.StartPart(kind="skill", text=marks[0])]
    real = modules.extensions

    def extensions(group, **kw):
        found = real(group, **kw)
        return [*found, Preview("toys", toys)] if group == PREVIEWS else found
    monkeypatch.setattr(modules, "extensions", extensions)
    write_presets(f'[defaults]\ninstructions = "{marks[1]}"\n')
    (work / "CLAUDE.md").write_text(f"# Notes\n{marks[2]}\n" * 20)
    caplog.set_level(logging.DEBUG)
    said = up(count({"launch": launch(work)}))
    texts = up(get("/api/start-texts")[1])
    assert {row["label"] for row in said["rows"] if row["name"] == "toys"} == {
        "Toys", "Toys' tools"}
    assert said["own"]["this_folder_tokens"] > 0
    shown = json.dumps([said, texts])
    for mark in marks:
        assert mark not in shown and mark not in caplog.text


# -- turns absent or older, refusals and failures ------------------------------------------


def turns_as(monkeypatch, state):
    real = modules.load

    def load(name, *, interface=None):
        if name != "turns":
            return real(name, interface=interface)
        if state == "absent":
            return SimpleNamespace(ok=False, state=modules.ABSENT, api=None, reason="")
        if interface is not None and interface > 17:
            return SimpleNamespace(ok=False, state=modules.BROKEN, api=None, reason="old")
        return real(name, interface=interface)
    monkeypatch.setattr(modules, "load", load)


@pytest.mark.parametrize("state, why, detail", [("absent", "no-turns", start_count.NO_TURNS),
                                                ("old", "old-turns", start_count.OLD_TURNS)])
def test_without_turns_or_with_interface_17_both_routes_say_so(
        work, monkeypatch, state, why, detail):
    write_presets('[defaults]\nstart_text_off = ["notes"]\n')
    turns_as(monkeypatch, state)
    status, texts, _ = get("/api/start-texts")
    assert status == 200
    assert texts == {"state": "error", "detail": detail, "why": why, "names": [],
                     "off": ["notes"]}
    said = count({"launch": launch(work)})
    assert (said["state"], said["why"], said["detail"], said["count"]) == (
        "error", why, detail, None)
    assert (said["total_tokens"], said["rows"], said["own"]) == (None, [], None)


def test_start_texts_asks_no_package_and_names_the_plans_entries(monkeypatch):
    write_presets('[defaults]\nstart_text_off = ["notes", "memory"]\n')

    def refuse(*_a, **_kw):
        raise AssertionError("a package was asked")
    monkeypatch.setattr(turns, "start_parts", refuse)
    real = modules.extensions
    monkeypatch.setattr(modules, "extensions", lambda group, **kw: refuse() if group == PREVIEWS
                        else real(group, **kw))
    texts = up(get("/api/start-texts")[1])
    plan = turns.start_plan("claude")
    assert [one["name"] for one in texts["names"]] == [e.name for e in plan.entries]
    launcher = next(one for one in texts["names"] if one["name"] == "launcher")
    assert launcher == {"name": "launcher", "label": "Launcher", "fixed": "always there"}
    assert all(one["fixed"] is None for one in texts["names"] if one["name"] != "launcher")
    assert texts["off"] == ["notes", "memory"]
    write_presets("")
    assert up(get("/api/start-texts")[1])["off"] == []


def test_a_refusal_is_said_with_its_problem(work, asked):
    said = count({"launch": {"values": {"harness": "nobody"}}})
    assert (said["state"], said["why"]) == ("error", "refused")
    assert said["detail"] == "harness cannot be 'nobody'" and said["count"] is None
    said = count({"launch": launch(work), "off": ["launcher"]})
    assert said["why"] == "refused" and "launcher" in said["detail"]
    assert asked == []


def test_collecting_parts_that_raises_is_failed(work, monkeypatch):
    def start_parts(request, **_kw):
        raise RuntimeError("words no answer shows")
    monkeypatch.setattr(turns, "start_parts", start_parts)
    said = count({"launch": launch(work)})
    assert (said["why"], said["detail"], said["count"]) == (
        "failed", "the count failed (RuntimeError)", None)


@pytest.mark.parametrize("route, what", [
    ("/api/start-count", "counting a launch's start failed"),
    ("/api/start-texts", "reading the start texts failed"),
])
def test_handler_errors_log_only_the_operation_and_type(work, monkeypatch, caplog, route, what):
    marker = "SYNTHETIC-START-TEXT-MARKER"

    def fail(*_a, **_kw):
        raise RuntimeError(marker)

    if route == "/api/start-count":
        monkeypatch.setattr(api, "preview", fail)
        said = count({"launch": launch(work)})
        assert said["count"] is None
    else:
        monkeypatch.setattr(turns, "start_plan", fail)
        status, said, _ = get(route)
        assert status == 200 and said["names"] == []
    assert (said["why"], said["detail"]) == (
        "failed", pagehandlers.UNEXPECTED.format("RuntimeError"))
    assert marker not in json.dumps(said)
    assert f"{what} (RuntimeError)" in caplog.text
    assert marker not in caplog.text
    assert "Traceback" not in caplog.text


@pytest.mark.parametrize("version", [1, len(store.STEPS) - 1])
@pytest.mark.parametrize("by_preset", [False, True], ids=["instance", "project-preset"])
def test_count_uses_live_names_without_migrating_the_log(work, asked, monkeypatch, version,
                                                       by_preset):
    db = store.path()
    with monkeypatch.context() as patched:
        patched.setattr(store, "STEPS", store.STEPS[:version])
        with closing(store.connect()) as conn:
            conn.execute(
                "INSERT INTO launches (request_id, created_at, actor, harness, target, cwd, "
                "identity, values_json, argv_json, env_json, posture, pid, state, updated_at) "
                "VALUES (?, ?, 'test', 'claude', 'terminal', ?, 'desk-lead', ?, '[]', '{}', "
                "'default', 321, 'running', ?)",
                ("old", store.now(), str(work), json.dumps({"name": "work-1"}), store.now()))
    before = db.read_bytes()
    monkeypatch.setattr(live, "alive_now", lambda: lambda _row: True)
    body = launch(work)
    if by_preset:
        write_presets('[project.desk]\nharness = "claude"\n')
        monkeypatch.setattr(slots, "links", lambda name: name == "comms")
        monkeypatch.setattr(presets, "comms_api", SimpleNamespace)
        body["project_preset"] = "desk"
    else:
        settings_file('[name]\ntemplate = "<project>-<instance>"\n')

    assert up(count({"launch": body}))["count"]
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == version
    assert db.read_bytes() == before
    [request] = asked
    if by_preset:
        assert request.name == "desk-helper"
    else:
        assert request.settings["name"] == "work-2"


def test_a_broken_presets_file_is_said_by_both_routes(work):
    write_presets("[defaults\n")
    texts = get("/api/start-texts")[1]
    assert (texts["state"], texts["why"]) == ("error", "failed") and texts["detail"]
    said = count({"launch": launch(work)})
    assert (said["why"], said["count"]) == ("refused", None) and said["detail"]


# -- the rows -------------------------------------------------------------------------------


def row(name, tokens=None, *, kind="text", route="start-list", chars=None, **over):
    fields = dict(name=name, kind=kind, route=route, is_known=tokens is not None,
                  reason=None if tokens is not None else "it did not answer",
                  is_off=False, chars=chars if tokens is None else (chars or 100 + tokens),
                  tokens=tokens, uncut_chars=None, is_cut=False, whole_by_off=False,
                  later_chars=0, later_tokens=0, most_chars=None, most_tokens=None,
                  note="", if_off="it won't get this")
    fields.update(over)
    return turns.StartCostRow(**fields)


def cost_of(rows=(), *, reached=True, own=None, unlisted=()):
    return turns.StartCost(harness="claude", rows=tuple(rows), total_chars=4321,
                           total_tokens=1234, at_least=True, room_chars=9000,
                           used_chars=3000, later_chars=0, later_tokens=0,
                           unlisted=tuple(unlisted), reached=reached,
                           own_files=own or turns.OwnFiles(is_known=True))


@pytest.fixture
def made(monkeypatch, work):
    """The count answers the cost the test sets."""
    held = {}
    monkeypatch.setattr(turns, "start_cost", lambda parts, **_kw: held["cost"])
    return held


ROWS = [row("launcher", 40, note="its name and instructions"),
        row("launcher", 10, route="launch"),
        row("rounds", 15, kind="skill", route="launch"),
        row("comms", 25, kind="tools", route="launch"),
        row("comms", 60, note="its mail"),
        row("notes", 30), row("notes", 5, route="launch"),
        row(os.path.join("~", "notes", "x.md"), 20),
        row("run:echo hi", 12),
        row("fleet", kind=None, route=None)]


def test_each_row_says_whether_it_has_the_switch(work, made):
    made["cost"] = cost_of(ROWS, unlisted=("directories",))
    said = up(count({"launch": launch(work)}))
    shown = [(one["key"], one["label"], one["kind"], one["tokens"], one["is_locked"],
              one["fixed"]) for one in said["rows"]]
    path = os.path.join("~", "notes", "x.md")
    assert shown == [
        ("launcher", "Launcher", "text", 40, False, "always there"),
        ("launcher/text/launch", "Launcher", "text", 10, False, "always there"),
        ("rounds/skill/launch", "Rounds", "skill", 15, False, "no switch yet"),
        ("comms/tools/launch", "Comms' tools", "tools", 25, False, "no switch here"),
        ("comms", "Comms", "text", 60, False, None),
        ("notes", "Notes", "text", 30, False, None),
        ("notes/text/launch", "Notes", "text", 5, False, "with the switch above"),
        (path, path, "text", 20, False, None),
        ("run:echo hi", "run:echo hi", "text", 12, False, None),
        ("fleet", "Fleet", None, None, False, None),
    ]
    assert said["rows"][0]["about"] == "its name and instructions"
    assert said["rows"][-1]["about"] == "it did not answer"
    assert (said["total_tokens"], said["at_least"], said["used_tokens"],
            said["room_tokens"]) == (1234, True, 1000, 3000)
    assert said["unlisted"] == ["Directories"]
    assert len({one["key"] for one in said["rows"]}) == len(said["rows"])


def test_on_a_launch_no_start_text_reaches_start_list_text_is_locked(work, made):
    made["cost"] = cost_of(ROWS, reached=False)
    said = up(count({"launch": launch(work)}))
    locked = {one["key"]: (one["is_locked"], one["tokens"], one["about"])
              for one in said["rows"]}
    assert locked["comms"] == (True, None, "")
    assert locked["launcher"] == (True, None, "")
    assert locked["notes/text/launch"] == (False, 5, "")
    assert locked["comms/tools/launch"] == (False, 25, "")
    assert locked["fleet"] == (False, None, "it did not answer")
    assert said["reached"] is False


# -- the person's own files -----------------------------------------------------------------


def own_file(path, chars, scope="this-folder", **over):
    return turns.OwnFile(path=path, scope=scope, chars=chars,
                         tokens=None if chars is None else turns.rounded_tokens(chars, "claude"),
                         **over)


def own_of(made, work, own):
    made["cost"] = cost_of(own=own)
    return up(count({"launch": launch(work)}))["own"]


def test_the_own_files_of_both_scopes(work, made):
    elsewhere = os.path.join(os.sep, "etc", "codex", "AGENTS.md")
    files = (own_file(elsewhere, 1000, "every-project"),
             own_file(str(work / "AGENTS.md"), 300),
             own_file(str(work / "CLAUDE.local.md"), 40, needs_approval=True),
             own_file(str(work / "big.md"), None, reason="too large to measure"))
    got = own_of(made, work, turns.OwnFiles(is_known=True, files=files, total_chars=1340,
                                            total_tokens=450, at_least=True,
                                            gaps=("a web address",)))
    assert got == {"is_known": True, "total_tokens": 450, "at_least": True,
                   "every_project_tokens": 330, "this_folder_tokens": 110,
                   "reasons": ["a web address", "CLAUDE.local.md: once you allow it",
                               "big.md: too large to measure"]}
    assert all(elsewhere not in line for line in got["reasons"])


def test_no_own_files_and_not_known(work, made):
    assert own_of(made, work, turns.OwnFiles(is_known=True)) == {
        "is_known": True, "total_tokens": 0, "at_least": False, "every_project_tokens": 0,
        "this_folder_tokens": 0, "reasons": []}
    assert own_of(made, work, turns.OwnFiles(
        is_known=True, reason="Claude Code's instruction files are switched off"))[
        "reasons"] == ["Claude Code's instruction files are switched off"]
    assert own_of(made, work, turns.OwnFiles(is_known=False, reason="not known for pi")) == {
        "is_known": False, "total_tokens": None, "at_least": False,
        "every_project_tokens": None, "this_folder_tokens": None,
        "reasons": ["not known for pi"]}


def test_six_reasons_show_five_and_count_the_last(work, made):
    files = tuple(own_file(str(work / f"f{n}.md"), None, reason="unreadable")
                  for n in range(4))
    got = own_of(made, work, turns.OwnFiles(is_known=True, files=files, at_least=True,
                                            gaps=("one gap", "two gap")))
    assert got["reasons"] == ["one gap", "two gap", "f0.md: unreadable", "f1.md: unreadable",
                              "f2.md: unreadable", "and 1 more"]
    assert got["every_project_tokens"] == 0 and got["this_folder_tokens"] == 0


def test_a_path_in_the_home_is_shortened_as_the_command_line_does(work, made):
    request, _ = pagehandlers.launch_request(launch(work), "r1")
    composition = api.preview(request)
    home = start_count._home(api.child_env(request, composition))
    assert home
    inside = os.path.join(home, ".claude", "CLAUDE.md")
    got = own_of(made, work, turns.OwnFiles(is_known=True, files=(
        own_file(inside, None, "every-project", reason="unreadable"),)))
    assert got["reasons"] == [f"{os.path.join('~', '.claude', 'CLAUDE.md')}: unreadable"]


def test_a_label_is_the_module_capitalised_or_the_entry_as_written():
    assert start_count_page.label("comms") == "Comms"
    assert start_count_page.label("comms", "tools") == "Comms' tools"
    assert start_count_page.label("memory", "tools") == "Memory's tools"
    assert start_count_page.label("run:make notes") == "run:make notes"
    assert start_count_page.label("~/notes.md") == "~/notes.md"


def test_presets_are_read_not_written(work):
    write_presets('[defaults]\nstart_text_off = ["notes"]\n')
    before = presets.path().read_bytes()
    up(count({"launch": launch(work), "off": []}))
    up(get("/api/start-texts")[1])
    assert presets.path().read_bytes() == before


def test_what_the_project_leaves_out_has_no_switch_and_stays_off(work, made, monkeypatch):
    projects_cli = pytest.importorskip("moxi_projects.cli", reason="projects is not "
                                       "installed")
    from moxi.paths import Layout

    assert projects_cli.main(["add", "Kestrel", "--root", str(work)],
                             prog="moxi projects") == 0
    config = Layout("projects").config_dir() / "config.toml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text('[packages.left_out_by_project]\nKestrel = ["notes"]\n',
                      encoding="utf-8")
    monkeypatch.setattr(slots, "links", lambda name: name == "projects")
    offs = []

    def start_cost(parts, *, off=(), **_kw):
        offs.append(tuple(off))
        return made["cost"]

    monkeypatch.setattr(turns, "start_cost", start_cost)
    made["cost"] = cost_of(ROWS)
    said = up(count({"launch": launch(work), "off": []}))
    fixed = {one["key"]: one["fixed"] for one in said["rows"]}
    assert fixed["notes"] == "left out by project Kestrel" and fixed["comms"] is None
    assert fixed["notes/text/launch"] == "with the switch above"
    # The switches' own list, empty or not, never brings the project's back.
    up(count({"launch": launch(work), "off": ["comms"], "count": said["count"]}))
    assert offs[-2:] == [("notes",), ("comms", "notes")]
