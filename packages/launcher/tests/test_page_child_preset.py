"""The page contracts for child definitions, attachments and atomic preset saves."""

from __future__ import annotations

import json
from pathlib import Path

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
    # A seat whose cwd is relative is refused whole, so the cwd is absolute on this system.
    cwd = Path(Path.home().anchor) / "work"
    write("[child.reviewer]\ntarget = [\"slot\"]\ndelivery = \"with-prompt\"\n"
          "lifetime = \"until-report\"\ntool_limit = \"read-only\"\n"
          f"\n[seat.planner]\nharness = \"claude\"\ncwd = '{cwd}'\n"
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


PLANNER = ("[child.reviewer]\ntarget = [\"slot\"]\ndelivery = \"with-prompt\"\n"
           "lifetime = \"until-report\"\n\n[seat.planner]\nharness = \"claude\"\n\n"
           "[seat.planner.child.reviewer]\nname = \"first\"\n")
SEAT_SAVE = {"kind": "seat", "name": "planner", "values": {},
             "was": {"harness": "claude"}, "was_rows": ["harness"]}


@pytest.mark.parametrize(("path", "body", "error"), [
    ("/api/child-preset", {"name": "x", "values": {"hold_s": "ten"}},
     "not an integer: values.hold_s"),
    ("/api/child-preset", {"name": "x", "values": {**VALID, "report": {"nope": 1}}},
     "unknown key: values.report.nope"),
    ("/api/child-preset", {"name": "x", "values": {**VALID, "bogus": "1"}},
     "unknown key: values.bogus"),
    ("/api/child-preset", {"name": "x", "values": {**VALID, "delivery": "bogus"}},
     "not one of its values: values.delivery"),
    ("/api/child-preset", {"name": "x", "values": "a table"}, "not a table: values"),
    ("/api/child-preset", {"values": VALID}, "missing key: name"),
    ("/api/child-attachment", {"parent": "bogus", "preset": "planner",
                               "name": "reviewer", "values": {}},
     "not one of its values: parent"),
    ("/api/preset", {**SEAT_SAVE, "children": "[1, 2]"}, "not a JSON object: children"),
    ("/api/preset", {**SEAT_SAVE, "children": "{not json"}, "not JSON: children"),
    ("/api/preset", {**SEAT_SAVE, "children": '{"reviewer": 5}'},
     "not a table: children.reviewer"),
    ("/api/preset", {**SEAT_SAVE, "children": "{}", "was_children": "[]"},
     "not a JSON object: was_children"),
])
def test_a_malformed_child_body_is_a_400_naming_the_key_and_writes_nothing(path, body, error):
    write(PLANNER)
    status, answer = post(path, body)
    assert (status, answer) == (400, {"error": error})
    assert presets.path().read_text(encoding="utf-8") == PLANNER


@pytest.mark.parametrize(("children_map", "code", "problem"), [
    ({"reviewer": {"hold_s": "ten"}}, "child-key", "hold_s must be a whole number"),
    ({"reviewer": {"report": {"nope": 1}}}, "child-key",
     "report.nope is no key a child's report takes"),
    ({"reviewer": {"delivery": "bogus"}}, "child-key",
     "delivery must be one of with-prompt, while-running"),
])
def test_a_bad_value_inside_the_seat_payloads_children_is_the_checkers_refusal(
        children_map, code, problem):
    write(PLANNER)
    status, answer = post("/api/preset", {
        **SEAT_SAVE, "children": json.dumps(children_map),
        "was_children": json.dumps({"reviewer": {"name": "first"}})})
    assert status == 200 and answer["refused"]["code"] == code
    assert [(p["where"], p["problem"], p["child"]) for p in answer["problems"]] == [
        ("seat.planner", problem, "reviewer")]
    assert presets.path().read_text(encoding="utf-8") == PLANNER


def test_an_attachment_from_is_refused_in_the_seat_payload_and_on_its_own_route():
    write(PLANNER)
    status, saved = post("/api/preset", {
        **SEAT_SAVE, "children": json.dumps({"reviewer": {"from": "reviewer"}}),
        "was_children": json.dumps({"reviewer": {"name": "first"}})})
    status_two, attached = post("/api/child-attachment", {
        "parent": "seat", "preset": "planner", "name": "reviewer",
        "values": {"from": "reviewer"}, "was": {"name": "first"}})
    for answer in (saved, attached):
        assert answer["refused"]["code"] == "child-key"
        assert answer["refused"]["problem"] == (
            "an attachment for child.reviewer cannot set from")
    assert (status, status_two) == (200, 200)
    assert presets.path().read_text(encoding="utf-8") == PLANNER


@pytest.mark.parametrize(("path", "body", "rows"), [
    ("/api/child-preset", {"name": "reviewer", "values": {"name": "n"},
                           "was": {**VALID, "name": "stale"}}, ["name"]),
    ("/api/child-preset-remove", {"name": "reviewer", "was": {**VALID, "hold_s": 5}},
     ["hold_s"]),
    ("/api/child-attachment", {"parent": "seat", "preset": "planner", "name": "reviewer",
                               "values": {"name": "n"}, "was": {"name": "stale"}},
     ["name"]),
    ("/api/child-attachment", {"parent": "seat", "preset": "planner", "name": "reviewer",
                               "detach": True, "was": {"name": "stale"}}, ["name"]),
    ("/api/preset", {**SEAT_SAVE, "children": json.dumps({"reviewer": {"name": "n"}}),
                     "was_children": json.dumps({"reviewer": {"name": "stale"}})},
     ["child.reviewer.name"]),
])
def test_a_stale_token_is_refused_preset_changed_with_the_rows_that_differ(path, body, rows):
    write(PLANNER)
    status, answer = post(path, body)
    assert status == 200 and answer["refused"]["code"] == "preset-changed"
    assert answer["rows"] == rows
    assert presets.path().read_text(encoding="utf-8") == PLANNER


def test_a_save_refused_by_the_checker_answers_its_problems_word_for_word(monkeypatch, tmp_path):
    monkeypatch.setattr(catalog, "slots_here", lambda: False)
    write('[seat.planner]\nharness = "claude"\n')
    before = presets.path().read_text(encoding="utf-8")
    candidate = tmp_path / "candidate.toml"
    candidate.write_text(before + '\n[child.lone]\ntarget = ["slot"]\n'
                         'delivery = "with-prompt"\nlifetime = "until-report"\n',
                         encoding="utf-8")
    expected = [problem.as_json() for problem in presets.check(
        candidate, available=pagehandlers._available()) if problem.level == "error"]
    assert [p["code"] for p in expected] == ["child-needs"]

    status, answer = post("/api/child-preset", {"name": "lone", "values": VALID})
    assert status == 200 and answer["problems"] == expected
    assert answer["problems"][0]["problem"] == "child.lone runs in a slot, and slots don't run here"
    assert answer["refused"]["code"] == "child-needs" and answer["child"] is None
    assert presets.path().read_text(encoding="utf-8") == before


def test_the_presets_read_answers_a_hand_edited_childs_problems_as_the_checker_words_them():
    write('[child.later]\ntarget = ["slot"]\ndelivery = "with-prompt"\n'
          'context = "prompt"\n')
    status, read, _ = get("/api/presets")
    expected = [problem.as_json() for problem in presets.check(
        available=pagehandlers._available())]
    assert status == 200 and read["problems"] == expected
    assert [(p["code"], p["child"]) for p in expected] == [("child-key", "later")]


def test_the_catalog_marks_the_keys_a_fork_leaves_unused_on_the_fork_form_only():
    status, said, _ = get("/api/catalog")
    assert status == 200
    claude = next(h["child"] for h in said["harnesses"] if h["name"] == "claude")
    keys = {entry["name"]: entry for entry in claude["definition_fields"]}
    by_start = claude["rows_by_start"]
    marked = {entry["name"]: entry for entry in by_start["fork"]
              if entry["name"] in children.KEYS}
    assert sorted(marked) == sorted(children.FORK_UNUSED) == ["context", "context_turns"]
    for name, entry in marked.items():
        assert entry["needs_absent"] is True and entry["note"] == "unused for a fork"
        assert {**entry, "needs_absent": False, "note": None} == keys[name]
        assert keys[name]["needs_absent"] is False
    assert not any(entry["name"] in children.KEYS for entry in by_start["fresh"])


# -- every key the child check takes is on Home's form ---------------------------------

#: A whole child preset for each start, each accepted as it stands.
WHOLE = {"fork": {**VALID, "start": "fork"},
         "fresh": {**VALID, "start": "fresh", "context": "prompt"}}
#: The words that say a key is not one the check takes at all.
NOT_A_KEY = ("is no key a child takes", "is no key a child's report takes")
#: The problems that say a start can't take a key.
NOT_ON_START = ("a fork takes no", "a fork copies")


def compared_names() -> set[str]:
    """Every name the child check's own code compares a key with, looks a setting up by
    or keys a table with: each text, or module constant holding text, in a comparison,
    a subscript, a `.get` or a dict's keys in `children`'s source, read from the source
    and not from the tables the check reads."""
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(children))
    found: set[str] = set()

    def text(node: ast.AST) -> None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.add(node.value)
        elif isinstance(node, ast.Name) and isinstance(getattr(children, node.id, None),
                                                       str):
            found.add(getattr(children, node.id))
        elif isinstance(node, ast.Name) and isinstance(
                getattr(children, node.id, None), (tuple, frozenset)):
            found.update(v for v in getattr(children, node.id) if isinstance(v, str))
        elif isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            for item in node.elts:
                text(item)

    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            for side in (node.left, *node.comparators):
                text(side)
        elif isinstance(node, ast.Subscript):
            text(node.slice)
        elif isinstance(node, ast.Dict):
            for key in node.keys:
                if key is not None:
                    text(key)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "get" and node.args:
            text(node.args[0])
    return {name for name in found if name.isidentifier() and name.islower()}


def candidates(harness: str) -> set[str]:
    """The names to try: those the check's code compares with, and every catalog row's."""
    rows = {row.name for row in (*catalog.launcher(), *catalog.load(harness))}
    return compared_names() | rows


#: Values tried for a key: a key the check takes refuses some of them, never with the
#: words that it is no key.
SAMPLES = ("x", 1, True, ["x"], [18, 19], {"a": {}})


def problems_of(values, harness):
    return [p.problem for p in children.check_child_problems(
        "probe", values, harness, available=lambda _m: True, conditions=lambda _c: True,
        briefs=lambda _b: True, has_reference_kind=lambda _k: True)]


def samples(harness: str, name: str) -> list[object]:
    """The values tried for `name`: a row's default and values first, then `SAMPLES`."""
    row = catalog.row(harness, name)
    own = [] if row is None else [*(row.values or ()), row.default]
    return [value for value in own if value not in (None, "")] + list(SAMPLES)


def owned(harness: str, name: str) -> bool:
    """Whether `name` is a row the launcher sets itself, which no form offers."""
    row = catalog.row(harness, name)
    return row is not None and row.owned


def accepted(harness: str, start: str) -> tuple[set[str], set[str], set[str]]:
    """The keys, report keys and rows taken as a list of the real check on a child of
    `harness` with `start`: each tried, one at a time, on the whole preset of that start.
    A key is taken when one value passes, or, for a name that is no catalog row, when no
    value is refused with the words that it is no key or not on this start."""
    base = WHOLE[start]
    before = problems_of(base, harness)
    keys: set[str] = set()
    report: set[str] = set()
    lists: set[str] = set()
    for name in sorted(candidates(harness)):
        if owned(harness, name):
            continue
        said = [[p for p in problems_of({**base, name: sample}, harness)
                 if p not in before] for sample in samples(harness, name)]
        if name in base or any(not new for new in said) or catalog.row(
                harness, name) is None and not any(
                    name in p and any(w in p for w in (*NOT_A_KEY, *NOT_ON_START))
                    for new in said for p in new):
            keys.add(name)
        rsaid = problems_of({**base, "report": {name: "x"}}, harness)
        if not any(f"report.{name} is no key" in p for p in rsaid):
            report.add(name)
        row = catalog.row(harness, name)
        if row is not None and row.type != "list" and not [
                p for p in problems_of({**base, name: [18, 19]}, harness)
                if p not in before]:
            lists.add(name)
    return keys, report, lists


@pytest.mark.parametrize("harness", [h for h in catalog.HARNESSES
                                     if children.runs_children(h)])
@pytest.mark.parametrize("start", sorted(WHOLE))
def test_every_key_the_child_check_takes_is_a_field_of_homes_child_form(harness, start):
    assert problems_of(WHOLE[start], harness) == []
    keys, report, lists = accepted(harness, start)
    form = pagehandlers.child_fields(harness, pagehandlers._available())
    fields = {entry["name"] for entry in (*form["definition_fields"],
                                          *form["rows_by_start"][start])
              if entry.get("note") != "unused for a fork"}
    fields |= {entry["name"] for entry in form["table_fields"]}
    missing = sorted(keys - fields)
    assert missing == [], " ".join(missing)
    assert sorted(report - {e["name"] for e in form["report_fields"]}) == []
    assert sorted(lists - {e["name"] for e in form["list_forms"]}) == []


# -- every value the child check takes is on Home's form --------------------------------

#: A value no key's list holds, which a key with a closed list refuses.
OUTSIDER = "not-a-value-x"


def source_words() -> set[str]:
    """Every short word written in `children`'s source, to try as a value beside the
    definitions' own values."""
    import ast
    import inspect

    return {node.value for node in ast.walk(ast.parse(inspect.getsource(children)))
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
            and 0 < len(node.value) < 30
            and node.value.replace("-", "").replace("_", "").isalnum()}


def defined_values(harness: str, name: str, *, report: bool = False) -> set[str]:
    """The values the definitions give one key: its `KeySpec`'s values and examples, or
    its catalog row's values, retired values and default."""
    spec = (children.REPORT_KEYS if report else children.KEYS).get(name)
    if spec is not None:
        return {str(v) for v in (*spec.values, *spec.examples, spec.default)
                if isinstance(v, str) and v}
    row = catalog.row(harness, name)
    if row is None:
        return set()
    return {str(v) for v in (*(row.values or ()), *row.retired_values, row.default)
            if isinstance(v, str) and v}


def takes_list(harness: str, name: str) -> bool:
    """Whether key `name` (`report.KEY` for a report key) takes a list, whose values are
    those of its items."""
    if name.startswith("report."):
        spec = children.REPORT_KEYS.get(name.split(".", 1)[1])
    else:
        spec = children.KEYS.get(name)
    if spec is not None:
        return spec.kind == "list"
    row = catalog.row(harness, name)
    return row is not None and row.type == "list"


def given(harness: str, name: str, value: object) -> object:
    """`value` as key `name` is given it: alone in a list for a key that takes a list."""
    return [value] if takes_list(harness, name) and not isinstance(value, list) else value


#: Keys that refuse `OUTSIDER` and take some words, but whose list is not closed: each
#: with a value of the open form it takes, and why.
OPEN_LISTS = {
    "report.checklist": ("Heading: what to check",
                         "takes any 'Heading: what to check' beside its built-in items"),
}


def closed_lists(harness: str, start: str) -> dict[str, set[str]]:
    """Each key with a closed list on a child of `harness` with `start`, and the values the
    real check takes for it: a key whose check refuses `OUTSIDER` but takes some value
    tried, each tried one at a time on the whole preset of that start. Report keys are
    named `report.KEY`. The values tried are the definitions' and every word of the
    check's source, each alone in a list for a key that takes a list. A key the whole
    preset already holds is tried like any other; a key of `OPEN_LISTS` is left out."""
    base = WHOLE[start]
    before = problems_of(base, harness)
    words = source_words()
    keys, report, _lists = accepted(harness, start)
    found: dict[str, set[str]] = {}

    def try_key(name: str, where, *, report_key: bool) -> None:
        def new(value):
            return [p for p in problems_of(where(value), harness) if p not in before]

        if not new(OUTSIDER) or (f"report.{name}" if report_key else name) in OPEN_LISTS:
            return
        tried = words | defined_values(harness, name, report=report_key)
        taken = {word for word in tried if not new(word)}
        if taken:
            found[f"report.{name}" if report_key else name] = taken

    for name in sorted(keys):
        try_key(name, lambda v, n=name: {**base, n: given(harness, n, v)},
                report_key=False)
    for name in sorted(report):
        try_key(name, lambda v, n=name: {**base, "report": {
            n: given(harness, f"report.{n}", v)}}, report_key=True)
    return found


def refused_as_no_value(harness: str, start: str, name: str, value: object) -> bool:
    """Whether the check refuses `value` for key `name` (`report.KEY` for a report key)
    on the whole preset of `start` as it refuses `OUTSIDER`: as no value of the key, and
    not by a rule between it and another key. A key that takes a list is given the value
    alone in a list."""
    base = WHOLE[start]
    before = problems_of(base, harness)

    def new(given_value):
        given_as = given(harness, name, given_value)
        values = ({**base, "report": {name.split(".", 1)[1]: given_as}}
                  if name.startswith("report.") else {**base, name: given_as})
        return [p for p in problems_of(values, harness) if p not in before]

    said, outside = new(value), new(OUTSIDER)
    like = {o.replace(OUTSIDER, str(value)) for o in outside}
    return bool(said and outside and all(p in like for p in said))


@pytest.mark.parametrize("harness", [h for h in catalog.HARNESSES
                                     if children.runs_children(h)])
@pytest.mark.parametrize("start", sorted(WHOLE))
def test_every_value_the_child_check_takes_is_in_homes_child_form(harness, start):
    closed = closed_lists(harness, start)
    assert closed, "no key with a closed list was found"
    form = pagehandlers.child_fields(harness, pagehandlers._available())
    descriptors = {entry["name"]: entry for entry in (
        *form["definition_fields"], *form["rows_by_start"][start], *form["table_fields"])
        if entry.get("note") != "unused for a fork"
        and not (start == "fork" and entry["name"] in children.FORK_UNUSED)}
    descriptors |= {f"report.{e['name']}": e for e in form["report_fields"]}
    wrong = []
    for name, taken in sorted(closed.items()):
        listed = set(descriptors[name]["values"] or ())
        wrong += [f"{name}: {v} is taken, not on the form" for v in sorted(taken - listed)]
    for name, entry in sorted(descriptors.items()):
        if entry["values"] and entry["type"] == "table":
            wrong.append(f"{name}: a table's values are on the form and not tried")
        elif entry["values"]:
            wrong += [f"{name}: {value} is on the form, refused as no value of it"
                      for value in entry["values"]
                      if refused_as_no_value(harness, start, name, value)]
    assert wrong == [], "\n".join(wrong)


#: Keys whose definition gives a closed list that no start's child check is asked
#: about, each with why. None today: each is asked on a start that takes it.
NOT_ASKED: dict[str, str] = {}


@pytest.mark.parametrize("harness", [h for h in catalog.HARNESSES
                                     if children.runs_children(h)])
def test_every_key_with_a_closed_list_is_asked_on_a_start(harness):
    defined = {name for name, spec in children.KEYS.items() if spec.values}
    defined |= {f"report.{name}" for name, spec in children.REPORT_KEYS.items()
                if spec.values}
    asked = {name for start in WHOLE for name in closed_lists(harness, start)}
    assert sorted(defined - asked - set(NOT_ASKED)) == []
    assert sorted(set(NOT_ASKED) & asked) == []
    for name, (value, _why) in OPEN_LISTS.items():
        key = name.split(".", 1)[1]
        for start, base in WHOLE.items():
            assert problems_of({**base, "report": {key: given(harness, name, value)}},
                               harness) == [], (name, start)
