"""A list of tables in a module's config file: written as `[[key]]` tables, changed row by
row where the file already holds it that way, kept inline where the user wrote it inline,
through `set_value`, `set_many`, `draft_text`, `add_item` and `remove_item`."""

from __future__ import annotations

import hashlib
import textwrap

import pytest

from moxi import config
from moxi.config import ConfigChanged

SCHEMA = """
[model]
type = "list"
default = []
doc = "One row per model."
read = "use"

[group.model]
type = "list"
default = []
doc = "One row per model, under a group."
read = "use"

[group.name]
type = "string"
default = "g"
doc = "The group's name."
read = "use"

[tags]
type = "list"
items = "str"
default = ["a"]
doc = "Plain items."
read = "use"

[other.k]
type = "int"
default = 0
doc = "A key in a table after the rows."
read = "use"
"""

A = {"id": "a", "price": 1}
B = {"id": "b", "price": 2}
C = {"id": "c", "price": 3}
D = {"id": "d", "price": 4}

#: Three rows with comments inside them, above their headers and around the array.
ROWS = textwrap.dedent("""\
    # my models
    tags = ["a"]

    # above the array
    [[model]]
    # inside a
    id = "a"  # a's id
    price = 1

    # above b
    [[model]]
    id = "b"
    # inside b
    price = 2

    # above c
    [[model]]
    id = "c"
    price = 3

    # above other
    [other]
    k = 1
""")

ROW_A = textwrap.dedent("""\
    [[model]]
    # inside a
    id = "a"  # a's id
    price = 1
""")
ROW_B = textwrap.dedent("""\
    # above b
    [[model]]
    id = "b"
    # inside b
    price = 2
""")
ROW_C = textwrap.dedent("""\
    # above c
    [[model]]
    id = "c"
    price = 3
""")
ROW_D = textwrap.dedent("""\
    [[model]]
    id = "d"
    price = 4
""")
HEAD = '# my models\ntags = ["a"]\n\n# above the array\n'
TAIL = "# above other\n[other]\nk = 1\n"


def rows_file(*rows: str) -> str:
    """ROWS's text with `rows` for its array: each row's text, a blank line after each."""
    return HEAD + "".join(row + "\n" for row in rows) + TAIL


@pytest.fixture
def demo(site, tmp_path, monkeypatch):
    """Module `demo` with SCHEMA, its config root and the core's state in the test's tmp.
    Returns the config file's path, which does not exist yet."""
    site.write("moxi_demo/settings.toml", SCHEMA)
    site.module("demo", SETTINGS="'settings.toml'")
    monkeypatch.setenv("MOXI_DEMO_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("MOXI_HOME", str(tmp_path / "core"))
    return tmp_path / "config" / "demo" / "config.toml"


def made(path, text: str = ROWS):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def read(key: str):
    """Key `key` of module demo as `load` reads it."""
    return config.load("demo", config._schema_of("demo")[0])[key]


def stamp(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_the_fixture_text_is_the_rows_text():
    assert rows_file(ROW_A, ROW_B, ROW_C) == ROWS


# -- a key the file holds no value for -------------------------------------------------------

@pytest.mark.parametrize("start", [None, "", "# only a comment\n"])
def test_a_list_of_tables_is_written_as_tables_where_the_file_holds_none(demo, start):
    if start is not None:
        made(demo, start)
    config.set_many("demo", [("model", [A, B])], by="cli")
    text = demo.read_text()
    assert "[[model]]" in text and "{" not in text
    assert text.count("[[model]]") == 2
    assert read("model") == [A, B]


def test_add_item_over_no_value_writes_the_default_and_the_row_as_tables(demo):
    config.add_item("demo", "model", A, by="cli")
    assert demo.read_text() == '[[model]]\nid = "a"\nprice = 1\n'
    assert read("model") == [A]


def test_a_list_of_tables_under_a_group_is_written_as_dotted_tables(demo):
    made(demo, textwrap.dedent("""\
        # the group
        [group]
        name = "mine"  # kept

        # above other
        [other]
        k = 1
    """))
    config.add_item("demo", "group.model", A, by="cli")
    config.add_item("demo", "group.model", B, by="cli")
    assert demo.read_text() == textwrap.dedent("""\
        # the group
        [group]
        name = "mine"  # kept

        [[group.model]]
        id = "a"
        price = 1

        [[group.model]]
        id = "b"
        price = 2

        # above other
        [other]
        k = 1
    """)
    assert read("group.model") == [A, B]
    assert read("group.name") == "mine"
    config.remove_item("demo", "group.model", A, by="cli")
    assert read("group.model") == [B]
    assert "[[group.model]]" in demo.read_text() and "# above other\n[other]" in (
        demo.read_text())


def test_a_table_and_a_list_in_a_row_are_written_inline_in_its_table(demo):
    row = {"id": "x", "limits": {"tokens": 5}, "names": ["p", "q"]}
    config.set_value("demo", "model", [row], by="cli")
    assert demo.read_text() == textwrap.dedent("""\
        [[model]]
        id = "x"
        limits = {tokens = 5}
        names = ["p", "q"]
    """)
    assert read("model") == [row]


def test_a_list_of_tables_in_a_new_row_is_written_one_table_a_line(demo):
    row = {"id": "x", "tiers": [{"p": 1}, {"p": 2, "q": {"r": [3, 4]}}]}
    config.set_value("demo", "model", [row], by="cli")
    assert demo.read_text() == textwrap.dedent("""\
        [[model]]
        id = "x"
        tiers = [
            {p = 1},
            {p = 2, q = {r = [3, 4]}},
        ]
    """)
    assert read("model") == [row]


# -- a key the file holds as tables ----------------------------------------------------------

def test_the_same_rows_change_nothing_in_the_text(demo):
    made(demo)
    config.set_many("demo", [("model", [A, B, C])], by="cli")
    assert demo.read_text() == ROWS


def test_add_item_appends_a_table_after_the_last(demo):
    """The case that raised: a row added to a file that already holds `[[model]]`."""
    made(demo)
    config.add_item("demo", "model", D, by="cli")
    assert demo.read_text() == rows_file(ROW_A, ROW_B, ROW_C, ROW_D)
    assert read("model") == [A, B, C, D]
    config.add_item("demo", "model", dict(D), by="cli")    # held: not added again
    assert read("model") == [A, B, C, D]


def test_set_many_appends_a_new_row_and_keeps_the_others(demo):
    made(demo)
    config.set_many("demo", [("model", [A, B, C, D])], by="cli")
    assert demo.read_text() == rows_file(ROW_A, ROW_B, ROW_C, ROW_D)


def test_a_row_in_the_middle_is_written_in_its_place(demo):
    made(demo)
    config.set_many("demo", [("model", [A, D, B, C])], by="cli")
    assert demo.read_text() == rows_file(ROW_A, ROW_D, ROW_B, ROW_C)
    assert read("model") == [A, D, B, C]


@pytest.mark.parametrize("gone, left", [(B, (ROW_A, ROW_C)), (C, (ROW_A, ROW_B))])
def test_remove_item_takes_the_row_with_its_own_comments(demo, gone, left):
    made(demo)
    config.remove_item("demo", "model", gone, by="cli")
    assert demo.read_text() == rows_file(*left)
    assert f'"{gone["id"]}"' not in demo.read_text()


#: Two rows, the last with a comment of its own after its keys, then the text that leads
#: the next header.
NOTED = textwrap.dedent("""\
    [[model]]
    id = "a"
    price = 1

    [[model]]
    id = "b"
    price = 2  # per unit
    # b's note

    # above other
    [other]
    k = 1
""")
NEW_C = '[[model]]\nid = "c"\nprice = 3\n'


def test_a_new_row_lands_after_the_last_rows_own_comment(demo):
    made(demo, NOTED)
    config.add_item("demo", "model", C, by="cli")
    assert demo.read_text() == NOTED.replace("# b's note\n", "# b's note\n\n" + NEW_C)
    assert read("model") == [A, B, C]


def test_the_last_row_removed_takes_its_own_comment(demo):
    made(demo, NOTED)
    config.remove_item("demo", "model", B, by="cli")
    assert demo.read_text() == textwrap.dedent("""\
        [[model]]
        id = "a"
        price = 1

        # above other
        [other]
        k = 1
    """)
    assert read("model") == [A]


@pytest.mark.parametrize("end", ["", "\n"])
def test_a_comment_ending_the_file_stays_with_the_last_row(demo, end):
    text = '[[model]]\nid = "a"\nprice = 1\n# a\'s note\n' + end
    made(demo, text)
    config.add_item("demo", "model", B, by="cli")
    assert demo.read_text() == (text.removesuffix(end) + '\n[[model]]\nid = "b"\nprice = 2\n'
                                + end)
    config.remove_item("demo", "model", A, by="cli")     # b keeps the blank line above it
    assert demo.read_text() == '\n[[model]]\nid = "b"\nprice = 2\n' + end
    assert read("model") == [B]


def test_the_first_row_goes_and_the_text_above_the_array_stays(demo):
    made(demo)
    config.remove_item("demo", "model", A, by="cli")
    assert demo.read_text() == HEAD + "\n" + ROW_B + "\n" + ROW_C + "\n" + TAIL
    assert read("model") == [B, C]


def test_a_changed_row_keeps_its_table_and_comments(demo):
    made(demo)
    b2 = {"id": "b", "price": 20}
    config.set_many("demo", [("model", [A, b2, C])], by="cli")
    assert demo.read_text() == rows_file(ROW_A, ROW_B.replace("price = 2", "price = 20"),
                                         ROW_C)
    assert read("model") == [A, b2, C]


def test_a_changed_row_gains_and_loses_keys_in_place(demo):
    made(demo, NOTED)
    b2 = {"id": "b", "price": 2, "unit": "M"}
    config.set_many("demo", [("model", [A, b2])], by="cli")
    assert demo.read_text() == NOTED.replace("# per unit\n", '# per unit\nunit = "M"\n')
    a2 = {"id": "a"}
    config.set_many("demo", [("model", [a2, b2])], by="cli")
    assert demo.read_text() == NOTED.replace("# per unit\n", '# per unit\nunit = "M"\n').replace(
        "price = 1\n", "")
    assert read("model") == [a2, b2]


def test_a_key_added_to_a_row_with_comments_above_it_takes_no_indent(demo):
    made(demo)
    b2 = {"id": "b", "price": 2, "n": 1}
    config.set_many("demo", [("model", [A, b2, C])], by="cli")
    assert demo.read_text() == ROWS.replace("price = 2\n", "price = 2\nn = 1\n")
    assert read("model") == [A, b2, C]


@pytest.mark.parametrize("value", [[A, {"id": "b", "price": 20}, {"id": "c", "price": 30}],
                                   [A, {"id": "b", "price": 20}, D, C]])
def test_a_row_not_alone_in_its_place_is_written_anew(demo, value):
    """Two changed rows side by side, or a changed row beside a new one, can't be told
    apart from a row removed and another added: they are written as new tables."""
    made(demo)
    config.set_many("demo", [("model", value)], by="cli")
    text = demo.read_text()
    assert "# inside b" not in text and "# above b" not in text
    assert text.startswith(HEAD + ROW_A) and text.endswith(TAIL)
    assert read("model") == value


def test_a_changed_row_with_a_table_of_its_own_is_changed_key_by_key(demo):
    made(demo, textwrap.dedent("""\
        [[model]]
        id = "a"

        [model.limits]
        tokens = 5  # per day
        burst = 1
    """))
    a2 = {"id": "a", "limits": {"tokens": 6, "burst": 1}}
    config.set_many("demo", [("model", [a2])], by="cli")
    assert demo.read_text() == textwrap.dedent("""\
        [[model]]
        id = "a"

        [model.limits]
        tokens = 6  # per day
        burst = 1
    """)
    assert read("model") == [a2]


def test_a_changed_list_in_a_row_leaves_the_next_rows_comments(demo):
    made(demo, textwrap.dedent("""\
        [[model]]
        id = "a"
        [[model.tiers]]
        p = 1

        # above b
        [[model]]
        id = "b"
    """))
    a2 = {"id": "a", "tiers": [{"p": 2}]}
    config.set_many("demo", [("model", [a2, {"id": "b"}])], by="cli")
    assert demo.read_text() == textwrap.dedent("""\
        [[model]]
        id = "a"
        tiers = [
            {p = 2},
        ]

        # above b
        [[model]]
        id = "b"
    """)
    assert read("model") == [a2, {"id": "b"}]


def test_a_reordered_list_moves_each_table_with_its_comments(demo):
    made(demo)
    config.set_many("demo", [("model", [C, A, B])], by="cli")
    assert demo.read_text() == HEAD + "\n" + ROW_C + "\n" + ROW_A + "\n" + ROW_B + "\n" + TAIL
    assert read("model") == [C, A, B]


def test_equal_rows_are_matched_in_order(demo):
    made(demo, '[[model]]\nid = "a"  # first\n\n[[model]]\nid = "a"  # second\n')
    config.set_many("demo", [("model", [{"id": "a"}])], by="cli")
    assert demo.read_text() == '[[model]]\nid = "a"  # first\n'


def test_a_value_of_another_type_is_set_in_place(demo):
    made(demo, '[[model]]\nid = "a"\nprice = 1  # an int\n')
    config.set_many("demo", [("model", [{"id": "a", "price": True}])], by="cli")
    assert demo.read_text() == '[[model]]\nid = "a"\nprice = true  # an int\n'


@pytest.mark.parametrize("sent", [3, 3.0])
def test_an_int_and_an_equal_float_are_one_number(demo, sent):
    text = ('[[model]]\nid = "a"\nprice = 3.0  # per M\n\n'
            '# above b\n[[model]]\nid = "b"\nprice = 3\n')
    made(demo, text)
    config.set_many("demo", [("model", [{"id": "a", "price": sent},
                                        {"id": "b", "price": float(sent)}])], by="cli")
    assert demo.read_text() == text
    config.add_item("demo", "model", {"id": "a", "price": sent}, by="cli")   # held
    assert demo.read_text() == text


def test_the_last_row_removed_leaves_an_empty_list_and_the_text_around(demo):
    made(demo, textwrap.dedent("""\
        # above the array
        [[model]]
        # inside a
        id = "a"

        # above other
        [other]
        k = 1
    """))
    config.remove_item("demo", "model", {"id": "a"}, by="cli")
    text = demo.read_text()
    assert "model = []" in text and "inside a" not in text
    assert "# above the array" in text and "# above other\n[other]\nk = 1\n" in text
    assert read("model") == [] and read("other.k") == 1


@pytest.mark.parametrize("write", ["add_item", "set_many"])
def test_rows_written_over_an_emptied_list_are_tables_again(demo, write):
    made(demo, '# models\n[[model]]\nid = "a"\nprice = 1\n\n# above other\n[other]\nk = 1\n')
    config.remove_item("demo", "model", A, by="cli")
    assert "model = []" in demo.read_text()
    if write == "add_item":
        config.add_item("demo", "model", B, by="cli")
        config.add_item("demo", "model", C, by="cli")
    else:
        config.set_many("demo", [("model", [B, C])], by="cli")
    text = demo.read_text()
    assert "model = [" not in text and "{" not in text and text.count("[[model]]") == 2
    assert "# models" in text and "# above other\n[other]\nk = 1\n" in text
    assert read("model") == [B, C] and read("other.k") == 1


def test_an_item_added_to_an_empty_plain_list_stays_inline(demo):
    made(demo, "tags = []  # mine\n")
    config.add_item("demo", "tags", "b", by="cli")
    assert demo.read_text() == 'tags = ["b"]  # mine\n'


def test_a_list_not_all_tables_is_written_as_before(demo):
    made(demo)
    config.set_many("demo", [("tags", ["a", "b"])], by="cli")
    assert demo.read_text() == ROWS.replace('tags = ["a"]', 'tags = ["a", "b"]')


# -- a key written inline --------------------------------------------------------------------

INLINE = textwrap.dedent("""\
    # inline rows
    model = [
        { id = "a", price = 1 },
    ]
""")


def test_an_inline_list_of_tables_stays_inline(demo):
    made(demo, INLINE)
    config.add_item("demo", "model", B, by="cli")
    assert "[[" not in demo.read_text() and read("model") == [A, B]
    config.set_many("demo", [("model", [A, B, C])], by="cli")
    assert "[[" not in demo.read_text() and read("model") == [A, B, C]
    config.remove_item("demo", "model", A, by="cli")
    text = demo.read_text()
    assert "[[" not in text and text.startswith("# inline rows\nmodel = [")
    assert read("model") == [B, C]


# -- the stamp, and the draft ----------------------------------------------------------------

@pytest.mark.parametrize("call, item", [(config.add_item, D), (config.remove_item, B)])
def test_add_and_remove_refuse_a_stale_base_and_write_nothing(demo, call, item):
    made(demo)
    base = stamp(demo)
    demo.write_text(ROWS.replace("price = 3", "price = 30"))
    before = demo.read_bytes()
    with pytest.raises(ConfigChanged) as caught:
        call("demo", "model", item, by="cli", base=base)
    assert caught.value.exit_code == 75
    assert demo.read_bytes() == before
    assert config.history("demo") == []


@pytest.mark.parametrize("call, item, want", [(config.add_item, D, [A, B, C, D]),
                                              (config.remove_item, B, [A, C])])
def test_add_and_remove_take_a_current_base(demo, call, item, want):
    made(demo)
    call("demo", "model", item, by="cli", base=stamp(demo))
    assert read("model") == want


def test_add_item_over_a_missing_file_takes_the_empty_stamp(demo):
    empty = hashlib.sha256(b"").hexdigest()
    config.add_item("demo", "model", A, by="cli", base=empty)
    assert read("model") == [A]


@pytest.mark.parametrize("value", [[A, B, C, D], [C, A], [], [A, {"id": "z"}, C]])
def test_draft_text_is_what_set_many_writes(demo, value):
    made(demo)
    text, base = config.draft_text("demo", [("model", value)])
    config.set_many("demo", [("model", value)], by="cli", base=base)
    assert demo.read_text() == text
    assert read("model") == value
