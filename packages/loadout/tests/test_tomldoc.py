"""A harness's TOML file: what loadout adds and takes out, and that the rest stays as it was."""

from __future__ import annotations

import tomllib

import pytest

from moxi_loadout import harness
from moxi_loadout.entries import Action, Entry, _edit
from moxi_loadout.tomldoc import TomlDoc

RULES = [["permission", "allow", "Bash(git status:*)"], ["permission", "allow", "Read"],
         ["permission", "deny", "Bash(rm:*)"]]
SERVER = {"command": "uv", "args": ["run", "x"], "env": {"K": "${K}"}}

FILES = {
    "none": "",
    "blank": "\n\n",
    "comment": "# mine\n",
    "sections": "# top\nmodel = 'x'\n\n[ui]   # look\ntheme = \"a\" # why\n",
    "no newline at the end": "[ui]\ntheme = 1",
    "blank lines at the end": "[ui]\ntheme = 1\n\n\n",
    "rules": "[permission]\nallow = [\"Bash\"]\n\n[ui]\nx = 1\n",
    "padded rules": '[permission]\nallow = [ "Bash" ] # keep\n',
    "trailing comma": '[permission]\nallow = [ "Bash",]\n',
    "rules in lines": "[permission] # p\nallow = [\n    # mine\n    \"Bash\", # a\n    \"Grep\"\n]\n"
                      "# after\n[ui]\nx = 1\n",
    "commas in front": "[permission]\nallow = [ # why\n  \"Bash\"\n  , \"Grep\"]\n",
    "an empty section": "[permission]\n\n[mcp_servers]\n\n[ui]\nx = 1\n",
    "empty lists": "[permission]\nallow = []\ndeny = []\n",
    "dotted": "permission.allow = [\"Bash\"]\nx = 1\n",
    "dotted rules and server": 'mcp_servers.own.command = "mine" # keep\n'
                               'permission.allow = [ "Bash", ]\n',
    "array of rules": '[ui]\nx = 1\n\n# keep\n[[permission.rules]]\naction = "deny"\n'
                      'tool = ["bash"]\n',
    "inline": "permission = { allow = [\"Bash\"] }\nmcp_servers = {a = {command = 'x'}}\n",
    "a server": "[mcp_servers.a]\ncommand = 'x'\n\n[ui]\nx = 1\n",
    "servers apart": "[mcp_servers.a]\ncommand='x'\n[ui]\nx=1\n[mcp_servers.b]\ncommand='y'\n",
    "comments between": "# one\n[mcp_servers.a] # two\n# three\ncommand = 'x' # four\n\n# five\n"
                        "[ui]\n# six\n",
}


def _entry(key, value=None) -> Entry:
    kind = "permission" if key[0] == "permission" else "grok-mcp"
    return Entry("x:x", "grok", "", kind, key, value)


def _written(path, change) -> TomlDoc:
    doc = TomlDoc(path)
    change(doc)
    path.write_bytes(doc.dumps())
    doc.written()
    return doc


def _add(doc, *, rules=RULES) -> None:
    for key in rules:
        _edit(doc, Action(_entry(key, key[-1]), None, "add"))
    _edit(doc, Action(_entry(["mcp_servers", "new"], SERVER), None, "add"))


def _take_out(made, *, rules=RULES):
    def change(doc) -> None:
        for key in [*rules, ["mcp_servers", "new"]]:
            kind = _entry(key).kind
            _edit(doc, Action(None, {"kind": kind, "key": key, "made": made}, "remove"))
    return change


def _made(doc) -> list:
    record: dict = {}
    doc.mark([record])
    return record.get("made", [])


@pytest.mark.parametrize("ending", ["\n", "\r\n"], ids=["lf", "crlf"])
@pytest.mark.parametrize("name", FILES)
def test_the_file_comes_back_as_it_was(tmp_path, name, ending):
    path = tmp_path / "config.toml"
    before = FILES[name].replace("\n", ending).encode()
    path.write_bytes(before)
    rules = [*RULES, ["permission", "ask", "Bash(git commit:*)"]]
    made = _made(_written(path, lambda doc: _add(doc, rules=rules)))
    there = path.read_bytes()
    data = tomllib.loads(there.decode())
    assert data["mcp_servers"]["new"] == SERVER
    assert {"Bash(git status:*)", "Read"} <= set(data["permission"]["allow"])
    assert data["permission"]["ask"] == ["Bash(git commit:*)"]
    assert data["permission"]["deny"] == ["Bash(rm:*)"]
    if ending == "\r\n" and before:
        assert there.count(b"\n") == there.count(b"\r\n")
    _written(path, _take_out(made, rules=rules))
    assert path.read_bytes() == before


def test_a_new_section_stands_above_the_comment_of_the_next(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(FILES["comments between"], encoding="utf-8")
    _written(path, _add)
    assert "\n# five\n[ui]\n" in path.read_text(encoding="utf-8")


def test_lines_with_other_endings_keep_theirs(tmp_path):
    path = tmp_path / "config.toml"
    path.write_bytes(b"[ui]\r\na = 1\nb = 2\r\n")
    _written(path, _add)
    assert path.read_bytes().startswith(b"[ui]\r\na = 1\nb = 2\r\n")


def test_edited_one_line_list_keeps_its_own_ending(tmp_path):
    path = tmp_path / "config.toml"
    before = b'[permission]\nallow = ["Bash"] # mine\r\n[ui]\nx = 1\n'
    path.write_bytes(before)
    made = _made(_written(path, _add))
    line, = [line for line in path.read_bytes().splitlines(keepends=True)
             if line.startswith(b"allow =")]
    assert line.endswith(b" # mine\r\n")
    _written(path, _take_out(made))
    assert path.read_bytes() == before


@pytest.mark.parametrize("first", ["one", "two"])
def test_separate_inline_edits_keep_the_original_spacing(tmp_path, first):
    path = tmp_path / "config.toml"
    before = b'permission = { allow=["Bash"] }\nmcp_servers={mine={command="mine"}}\n'
    path.write_bytes(before)

    for name in ("one", "two"):
        rule = ["permission", "allow", name]
        key = ["mcp_servers", name]
        def add(doc):
            _edit(doc, Action(_entry(rule, name), None, "add"))
            _edit(doc, Action(_entry(key, SERVER), None, "add"))
        _written(path, add)

    for name in (first, "two" if first == "one" else "one"):
        def remove(doc):
            for kind, key in (("permission", ["permission", "allow", name]),
                              ("grok-mcp", ["mcp_servers", name])):
                _edit(doc, Action(None, {"kind": kind, "key": key}, "remove"))
        _written(path, remove)

    assert path.read_bytes() == before


def test_what_the_person_put_in_loadouts_section_stays(tmp_path):
    path = tmp_path / "config.toml"
    made = _made(_written(path, _add))
    text = path.read_text(encoding="utf-8")
    text = text.replace("[permission]\n", "[permission]\n# my own\nask = [\"Bash(git push:*)\"]\n")
    text = text.replace('command = "uv"\n', '# about uv\ncommand = "uv"\n')
    path.write_text(text + "# my servers\n[mcp_servers.mine]\ncommand = 'x'\n", encoding="utf-8")
    _written(path, _take_out(made))
    left = path.read_text(encoding="utf-8")
    assert tomllib.loads(left) == {"permission": {"ask": ["Bash(git push:*)"]},
                                   "mcp_servers": {"mine": {"command": "x"}}}
    for comment in ("# my own", "# about uv", "# my servers"):
        assert left.count(comment) == 1


def test_a_section_made_later_by_the_person_isnt_loadouts(tmp_path):
    path = tmp_path / "config.toml"
    made = _made(_written(path, _add))
    path.write_text("[permission]\nallow = []\n", encoding="utf-8")
    doc = TomlDoc(path)
    record = {"made": made}
    doc.mark([record])
    assert record["made"] == [["permission"], ["permission", "allow"]]
    path.write_text("", encoding="utf-8")
    TomlDoc(path).mark([record])
    assert "made" not in record


def test_the_same_in_another_writing_changes_nothing(tmp_path):
    path = tmp_path / "config.toml"
    _written(path, _add)
    again = b"""mcp_servers = { new = { env = { K = "${K}" }, args = ["run", 'x'], command = "uv" } }
[permission]
deny = [
    "Bash(rm:*)",
]
allow = ["Bash(git status:*)", "Read"]
"""
    path.write_bytes(again)
    doc = TomlDoc(path)
    doc.data["mcp_servers"]["new"] = dict(SERVER)
    assert not doc.changed
    assert doc.dumps() == again


def test_a_changed_server_keeps_the_persons_comments(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("[mcp_servers.new] # n\n# why\ncommand = 'old' # c\nargs = ['a']\n",
                    encoding="utf-8")
    _written(path, lambda doc: doc.data["mcp_servers"].update(new=dict(SERVER)))
    text = path.read_text(encoding="utf-8")
    assert tomllib.loads(text)["mcp_servers"]["new"] == SERVER
    assert text.startswith("[mcp_servers.new] # n\n# why\n")


@pytest.mark.parametrize("data", [b"[ui\n", b"a = 1\na = 2\n", b"a = '\xff'\n"])
def test_a_file_that_isnt_toml_is_refused(tmp_path, data):
    path = tmp_path / "config.toml"
    path.write_bytes(data)
    with pytest.raises(harness.Refused, match="can't be read as TOML"):
        TomlDoc(path)


def test_an_edit_that_would_change_the_rest_is_refused(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    path.write_text("[ui]\nx = 1\n", encoding="utf-8")
    monkeypatch.setattr("moxi_loadout.tomldoc._settled", lambda old, new: new + "y = 2\n")
    doc = TomlDoc(path)
    _add(doc)
    with pytest.raises(harness.Refused, match="without changing the rest"):
        doc.dumps()


def test_temporary_edit_io_failure_is_reported(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    before = b"[ui]\nx = 1\n"
    path.write_bytes(before)

    def denied(**kwargs):
        raise PermissionError("temp directory is read-only")

    monkeypatch.setattr("moxi_loadout.tomldoc.tempfile.TemporaryDirectory", denied)
    doc = TomlDoc(path)
    _add(doc)
    with pytest.raises(harness.Refused, match="temporary TOML edit failed.*temp directory is read-only"):
        doc.dumps()
    assert path.read_bytes() == before
