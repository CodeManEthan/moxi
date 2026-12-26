"""The shell's pins: their file and its declared store, each change, changes at once, an
unreadable file set aside, a file that can't be read or written, the routes and the topic
`ui.pins` of a real shell, a restart, and what the phone gets."""

from __future__ import annotations

import asyncio
import http.client
import json
import threading
from pathlib import Path

import pytest

from moxi import files
from moxi_ui import page
from moxi_ui.pins import PINS_DIR, PINS_FILE, Pins, change_file, read_file

AT = "2026-03-04T05:06:07Z"


def _pins(tmp_path: Path, told: list | None = None, clock: list | None = None) -> Pins:
    """Pins in `tmp_path`, telling `told`; a new pin's time is `AT`, or `clock[0]`."""
    now = clock if clock is not None else [1_772_600_767.0]
    return Pins(tmp_path / PINS_DIR / PINS_FILE, on_changed=None if told is None else told.append,
                clock=lambda: now[0])


def _keys(value: dict) -> list[str]:
    return [f"{pin['kind']}:{pin['key']}" for pin in value["pins"]]


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _doc(*entries: object) -> bytes:
    return json.dumps({"version": 1, "pins": list(entries)}).encode()


def _entry(kind: str, key: str, label: str = "A label", at: str = AT) -> dict:
    return {"kind": kind, "key": key, "label": label, "at": at}


def test_the_pins_file_is_in_a_declared_store_of_the_shells_state():
    from moxi_ui import module

    assert (PINS_DIR, PINS_FILE) == ("pins", "pins.json")
    assert module.STORES["pins"] == {
        "root": "state", "path": "pins", "kind": "dir", "private": True,
        "retention": "keep", "rebuildable": False, "lazy": True}


def test_add_add_again_remove_and_move(tmp_path):
    told: list = []
    clock = [1_772_600_767.0]
    held = _pins(tmp_path, told, clock)
    path = held.path

    async def scene():
        assert held.value() == {"pins": [], "state": "ok", "aside": None}
        first = await held.add("round", "r1", "Round one")
        assert first == {"pins": [_entry("round", "r1", "Round one")], "state": "ok", "aside": None}
        clock[0] += 3600
        await held.add("round", "r2", "Round two")
        await held.add("work-session", "s1", "A session")
        again = await held.add("round", "r1", "Round one, renamed")
        assert _keys(again) == ["round:r1", "round:r2", "work-session:s1"], "it keeps its place"
        assert again["pins"][0] == _entry("round", "r1", "Round one, renamed"), "and its at"
        moved = await held.move("work-session", "s1", ("round", "r1"))
        assert _keys(moved) == ["work-session:s1", "round:r1", "round:r2"]
        assert _keys(await held.move("work-session", "s1")) == ["round:r1", "round:r2", "work-session:s1"]
        assert _keys(await held.remove("round", "r2")) == ["round:r1", "work-session:s1"]
        assert _keys(await held.remove("round", "gone")) == ["round:r1", "work-session:s1"]
        assert _keys(await held.move("round", "gone", ("round", "r1"))) == ["round:r1", "work-session:s1"]
        assert _keys(await held.move("round", "r1", ("round", "gone"))) == ["round:r1", "work-session:s1"]
        return await held.read()

    last = asyncio.run(scene())
    assert _keys(last) == ["round:r1", "work-session:s1"]
    on_disk = json.loads(path.read_bytes())
    assert on_disk == {"version": 1, "pins": last["pins"]}
    assert list(on_disk["pins"][0]) == ["kind", "key", "label", "at"], "the fields in their order"
    assert told[-1] == last
    names = sorted(p.name for p in path.parent.iterdir())
    assert names == [PINS_FILE, f"{PINS_FILE}.lock"], "the lock lies beside it, no temp file"
    assert Pins(path).value() == last, "a new Pins reads the file once when it is built"


def test_a_kind_no_module_announces_is_kept_and_bad_words_are_refused(tmp_path):
    held = _pins(tmp_path)

    async def scene():
        assert _keys(await held.add("someone-elses-kind", "x", "Kept")) == ["someone-elses-kind:x"]
        for kind, key, label in [("Two words", "k", "l"), ("a" * 33, "k", "l"), ("round", " ", "l"),
                                 ("round", "two\nlines", "l"), ("round", "k", ""),
                                 ("round", "k", "two\rlines")]:
            with pytest.raises(ValueError):
                await held.add(kind, key, label)

    asyncio.run(scene())


def test_twenty_adds_at_once_through_pins_all_stay(tmp_path):
    held = _pins(tmp_path)

    async def scene():
        await asyncio.gather(*(held.add("round", f"r{n}", f"Round {n}") for n in range(20)))
        return held.value()

    value = asyncio.run(scene())
    assert sorted(_keys(value)) == sorted(f"round:r{n}" for n in range(20))
    assert read_file(held.path) == value["pins"]


def test_twenty_adds_from_two_threads_through_the_change_all_stay(tmp_path):
    path = tmp_path / PINS_DIR / PINS_FILE
    start = threading.Barrier(2)

    def adds(name: str) -> None:
        start.wait()
        for n in range(10):
            change_file(path, lambda pins, n=n: [*pins, _entry("round", f"{name}{n}")])

    threads = [threading.Thread(target=adds, args=(name,)) for name in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    kept = read_file(path)
    assert kept is not None
    assert sorted(f"{pin['key']}" for pin in kept) == sorted(f"{x}{n}" for x in "ab" for n in range(10))


@pytest.mark.parametrize("data", [
    b"", b"not json", b"\xff\xfe\x00", b"[]", b"null", b'{"pins": []}',
    b'{"version": 2, "pins": []}', b'{"version": "1", "pins": []}',
    b'{"version": true, "pins": []}', b'{"version": 1}', b'{"version": 1, "pins": {}}',
])
def test_an_unreadable_file_is_set_aside_with_its_bytes_and_the_list_starts_anew(tmp_path, data):
    told: list = []
    path = tmp_path / PINS_DIR / PINS_FILE
    _write(path, data)
    held = _pins(tmp_path, told)
    assert held.value() == {"pins": [], "state": "unreadable", "aside": None}

    async def scene():
        assert (await held.read())["state"] == "unreadable"
        return await held.add("round", "r1", "Round one")

    value = asyncio.run(scene())
    assert value == {"pins": [_entry("round", "r1", "Round one")], "state": "aside",
                     "aside": "pins.unreadable.json"}
    assert (path.parent / "pins.unreadable.json").read_bytes() == data
    assert read_file(path) == value["pins"]
    assert told[-1] == value


def test_a_second_unreadable_file_takes_the_next_name_and_the_same_bytes_reuse_one(tmp_path):
    path = tmp_path / PINS_DIR / PINS_FILE
    _write(path, b"first")
    held = _pins(tmp_path)

    async def scene():
        assert (await held.add("round", "r1", "One"))["aside"] == "pins.unreadable.json"
        path.write_bytes(b"second")
        assert (await held.read())["state"] == "unreadable"
        assert (await held.add("round", "r2", "Two"))["aside"] == "pins.unreadable-2.json"
        path.write_bytes(b"first")
        assert (await held.add("round", "r3", "Three"))["aside"] == "pins.unreadable.json"
        return await held.read()

    value = asyncio.run(scene())
    assert _keys(value) == ["round:r3"] and value["state"] == "aside"
    pins_dir = path.parent
    assert (pins_dir / "pins.unreadable.json").read_bytes() == b"first"
    assert (pins_dir / "pins.unreadable-2.json").read_bytes() == b"second"
    assert not (pins_dir / "pins.unreadable-3.json").exists()


def _failing_write(monkeypatch, name_starts: str) -> None:
    real = files.atomic_write

    def write(path, data, **kwargs):
        if Path(path).name.startswith(name_starts):
            raise PermissionError("refused by the test")
        return real(path, data, **kwargs)

    monkeypatch.setattr(files, "atomic_write", write)


def test_a_copy_that_cant_be_written_fails_the_change_and_leaves_the_file(tmp_path, monkeypatch):
    path = tmp_path / PINS_DIR / PINS_FILE
    _write(path, b"not json")
    held = _pins(tmp_path)
    _failing_write(monkeypatch, "pins.unreadable")

    async def scene():
        with pytest.raises(OSError):
            await held.add("round", "r1", "One")

    asyncio.run(scene())
    assert path.read_bytes() == b"not json"
    assert not (path.parent / "pins.unreadable.json").exists()
    assert held.value()["state"] == "unavailable"


def test_an_oserror_on_writing_or_reading_overwrites_nothing(tmp_path, monkeypatch):
    path = tmp_path / PINS_DIR / PINS_FILE
    old = _doc(_entry("round", "r1"))
    _write(path, old)
    held = _pins(tmp_path)
    _failing_write(monkeypatch, PINS_FILE)

    async def writing():
        with pytest.raises(OSError):
            await held.add("round", "r2", "Two")
        return held.value()

    assert asyncio.run(writing())["state"] == "unavailable"
    assert path.read_bytes() == old
    monkeypatch.undo()

    real = Path.read_bytes

    def read_bytes(self):
        if self.name == PINS_FILE:
            raise PermissionError("refused by the test")
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    assert Pins(path).value() == {"pins": [], "state": "unavailable", "aside": None}

    async def reading():
        assert (await held.read())["state"] == "unavailable"
        with pytest.raises(OSError):
            await held.remove("round", "r1")

    asyncio.run(reading())
    monkeypatch.undo()
    assert path.read_bytes() == old
    assert not (path.parent / "pins.unreadable.json").exists()
    assert asyncio.run(held.read()) == {"pins": [_entry("round", "r1")], "state": "ok", "aside": None}


def test_one_bad_entry_or_a_second_of_one_kind_and_key_is_left_out_alone(tmp_path):
    path = tmp_path / PINS_DIR / PINS_FILE
    good, other = _entry("round", "r1"), _entry("round", "r2")
    _write(path, _doc(good, {"kind": "round", "key": "r3"}, _entry("Bad Kind", "x"),
                      _entry("round", "r4", at="yesterday"), "a string", _entry("round", "r1", "Twice"),
                      other))
    value = _pins(tmp_path).value()
    assert value == {"pins": [good, other], "state": "ok", "aside": None}


def test_pins_with_lone_surrogates_are_left_out_before_the_next_write(tmp_path):
    path = tmp_path / PINS_DIR / PINS_FILE
    good = _entry("round", "r1", "Round 😀")
    _write(path, _doc(good, _entry("round", "bad\ud800"), _entry("round", "r2", "bad\udc00")))
    held = _pins(tmp_path)
    assert held.value() == {"pins": [good], "state": "ok", "aside": None}
    asyncio.run(held.add("round", "r3", "Three"))
    asyncio.run(held.move("round", "r3", ("round", "r1")))
    assert read_file(path) == [_entry("round", "r3", "Three"), good]


def test_six_hundred_pins_are_all_kept_and_all_in_the_answer(tmp_path):
    held = _pins(tmp_path)
    path = held.path
    _write(path, _doc(*(_entry("round", f"r{n}") for n in range(599))))

    async def scene():
        return await held.add("round", "last", "The last one")

    value = asyncio.run(scene())
    assert len(value["pins"]) == 600 and value["pins"][-1]["key"] == "last"
    assert len(read_file(path) or []) == 600


def test_a_change_that_changes_nothing_leaves_the_files_bytes_and_time(tmp_path):
    held = _pins(tmp_path)
    path = held.path

    async def nothing():
        await held.remove("round", "r1")
        assert not path.exists(), "a missing file stays missing"
        await held.add("round", "r1", "One")
        await held.add("round", "r2", "Two")
        before = (path.read_bytes(), path.stat().st_mtime_ns)
        await held.add("round", "r1", "One")
        await held.remove("round", "gone")
        await held.move("round", "r2")
        await held.move("round", "r1", ("round", "r2"))
        await held.move("round", "gone")
        await held.move("round", "r1", ("round", "r1"))
        assert (path.read_bytes(), path.stat().st_mtime_ns) == before

    asyncio.run(nothing())


def test_a_change_made_by_hand_shows_at_the_next_read(tmp_path):
    held = _pins(tmp_path)
    _write(held.path, _doc(_entry("round", "hand")))
    assert held.value()["pins"] == []
    assert _keys(asyncio.run(held.read())) == ["round:hand"]


# --- the gateway's view ------------------------------------------------------------------


def test_the_gateway_has_the_read_and_not_the_act_and_cuts_a_path_in_a_label():
    from moxi_ui.gateway.shapes import redact, shape_data, table
    from moxi_ui.loopback.api import export
    from moxi_ui.push import OWN_TOPICS, own_shapes

    built = table({"ui": export(page.PAGE)})
    assert built.find("GET", "/m/ui/api/pins") is not None
    assert built.find("POST", "/m/ui/api/pin") is None, "the phone changes no pin"
    value = {"pins": [_entry("round", "r1", "Plans in /home/you/notes/plans")], "state": "ok",
             "aside": None}
    cut = redact(value, shape_data(page.PINS_SHAPE), b"k" * 32)
    assert cut == {**value, "pins": [_entry("round", "r1", "Plans in plans")]}
    assert "pins" in OWN_TOPICS
    assert own_shapes()["pins"]["items"] == shape_data(page.PINS_SHAPE)


def test_the_phones_ui_pins_topic_sends_each_label_cut():
    from moxi_ui.push import Push
    from test_push import FakeClient, FakeStarters, Reader, ask

    value = {"pins": [_entry("round", "r1", "Plans in /home/you/notes/plans")], "state": "ok",
             "aside": None}

    async def seen(reader):
        while True:
            item = await reader.next()
            assert item is not None, "the stream ended before ui.pins"
            if item[0] == "ui.pins":
                return item[1]

    async def body():
        push = Push(FakeStarters([]), mounts={}, client=FakeClient())
        push.publish("pins", value)
        desk = Reader(push, ask("ui.pins")).start()
        phone = Reader(push.gateway_app(lambda: b"q" * 32), ask("ui.pins")).start()
        assert await seen(desk) == value
        assert await seen(phone) == {**value, "pins": [_entry("round", "r1", "Plans in plans")]}
        for reader in (desk, phone):
            reader.leave()
            await reader.task
        await push.aclose()

    asyncio.run(body())


# --- a real shell --------------------------------------------------------------------------

PUSH = "/m/ui/api/push?topics=ui.pins"
EMPTY = {"pins": [], "state": "ok", "aside": None}


def _raw(shell, path: str, data: bytes, *, key: bool = True) -> int:
    """A POST of `data` as the shell's document sends one, without the key when `key` is
    false; the answer's status."""
    session = shell.session()
    headers = session.headers(act=True)
    if not key:
        del headers["X-Moxi-Key"]
    conn = http.client.HTTPConnection("127.0.0.1", shell.port, timeout=30)
    try:
        conn.request("POST", path, body=data, headers=headers)
        answer = conn.getresponse()
        answer.read()
    finally:
        conn.close()
    return answer.status


def test_the_routes_answer_and_refuse(ui_shells):
    shell = ui_shells()
    session = shell.session()
    assert session.get("/m/ui/api/pins") == (200, EMPTY)
    status, value = session.post("/m/ui/api/pin", {"act": "add", "kind": "round", "key": "r1",
                                                   "label": "Round one"})
    assert status == 200 and _keys(value) == ["round:r1"] and value["state"] == "ok"
    assert value["pins"][0]["label"] == "Round one"
    session.post("/m/ui/api/pin", {"act": "add", "kind": "round", "key": "r2", "label": "Two"})
    status, value = session.post("/m/ui/api/pin", {"act": "move", "kind": "round", "key": "r2",
                                                   "before_kind": "round", "before_key": "r1"})
    assert status == 200 and _keys(value) == ["round:r2", "round:r1"]
    status, value = session.post("/m/ui/api/pin", {"act": "remove", "kind": "round", "key": "r2"})
    assert status == 200 and _keys(value) == ["round:r1"]
    assert session.get("/m/ui/api/pins") == (200, value)
    assert (shell.state_dir("ui") / PINS_DIR / PINS_FILE).exists()
    for body, key in [
        ({"act": "add", "kind": "Two words", "key": "k", "label": "l"}, "kind"),
        ({"act": "add", "kind": "round", "key": "  ", "label": "l"}, "key"),
        ({"act": "add", "kind": "round", "key": "two\nlines", "label": "l"}, "key"),
        ({"act": "add", "kind": "round", "key": "k", "label": ""}, "label"),
        ({"act": "add", "kind": "round", "key": "k", "label": "two\nlines"}, "label"),
        ({"act": "add", "kind": "round", "key": "k"}, "label"),
        ({"act": "remove", "kind": "round", "key": "k", "label": "l"}, "label"),
        ({"act": "move", "kind": "round", "key": "k", "before_kind": "round"}, "before_key"),
        ({"act": "move", "kind": "round", "key": "k", "before_key": "r1"}, "before_kind"),
        ({"act": "remove", "kind": "round", "key": "k", "before_kind": "round",
          "before_key": "r1"}, "before_kind"),
        ({"act": "move", "kind": "round", "key": "k", "before_kind": "Bad", "before_key": "r1"},
         "before_kind"),
        ({"act": "pin", "kind": "round", "key": "k"}, "act"),
        ({"act": "add", "kind": "round", "key": "k" * 301, "label": "l"}, "key"),
        ({"act": "add", "kind": "round", "key": "k", "label": "l" * 201}, "label"),
    ]:
        status, data = session.post("/m/ui/api/pin", body)
        assert status == 400 and data["error"].endswith(f": {key}"), (body, data)
    assert session.get("/m/ui/api/pins") == (200, value), "nothing changed"
    # Without the key, and with a body that is not JSON, the act is refused as Settings' is.
    good = json.dumps({"act": "remove", "kind": "round", "key": "r1"}).encode()
    settings = json.dumps({"module": "ui", "key": "idle_s"}).encode()
    unkeyed = _raw(shell, "/m/ui/api/settings/unset", settings, key=False)
    assert unkeyed == 403 and _raw(shell, "/m/ui/api/pin", good, key=False) == unkeyed
    not_json = _raw(shell, "/m/ui/api/settings/unset", b"{not json")
    assert not_json == 400 and _raw(shell, "/m/ui/api/pin", b"{not json") == not_json
    assert session.get("/m/ui/api/pins") == (200, value)


@pytest.mark.parametrize("field", ["key", "label", "before_key"])
def test_the_pin_route_refuses_lone_surrogates(ui_shells, field):
    shell = ui_shells()
    body = {"act": "add", "kind": "round", "key": "r1", "label": "One"}
    if field == "before_key":
        body = {"act": "move", "kind": "round", "key": "r1", "before_kind": "round"}
    body[field] = "bad\ud800"
    status, data = shell.session().post("/m/ui/api/pin", body)
    assert status == 400 and data["error"].endswith(f": {field}")
    assert shell.session().get("/m/ui/api/pins") == (200, EMPTY)


def test_a_file_that_cant_be_read_is_a_422_and_unavailable(ui_shells, tmp_path):
    from moxi_ui.testing.shell import TestShell

    # A folder where the file should be: reading it fails with an OSError on every system.
    (TestShell(tmp_path).state_dir("ui") / PINS_DIR / PINS_FILE).mkdir(parents=True)
    shell = ui_shells(home=tmp_path)
    session = shell.session()
    assert session.get("/m/ui/api/pins") == (200, {"pins": [], "state": "unavailable",
                                                  "aside": None})
    status, data = session.post("/m/ui/api/pin", {"act": "add", "kind": "round", "key": "r1",
                                                  "label": "One"})
    assert (status, data) == (422, {"refused": page.PINS_REFUSED})
    assert page.PINS_REFUSED == "The pins file can't be read or written. Nothing was changed."
    assert (shell.state_dir("ui") / PINS_DIR / PINS_FILE).is_dir()


def test_ui_pins_gives_the_value_on_joining_and_after_a_change_to_each_stream(ui_shells):
    shell = ui_shells()
    session = shell.session()
    with session.stream(PUSH) as one, shell.session().stream(PUSH) as two:
        for events in (one, two):
            assert events.until(lambda name, data: name == "ui.pins")[1] == EMPTY
        status, value = session.post("/m/ui/api/pin", {"act": "add", "kind": "round",
                                                       "key": "r1", "label": "One"})
        assert status == 200
        for events in (one, two):
            assert events.until(lambda name, data: name == "ui.pins")[1] == value


def test_the_pins_and_their_order_stand_after_a_new_shell_starts(ui_shells, tmp_path):
    first = ui_shells(home=tmp_path)
    session = first.session()
    for n in (1, 2, 3):
        session.post("/m/ui/api/pin", {"act": "add", "kind": "round", "key": f"r{n}",
                                       "label": f"Round {n}"})
    status, value = session.post("/m/ui/api/pin", {"act": "move", "kind": "round", "key": "r3",
                                                   "before_kind": "round", "before_key": "r1"})
    assert status == 200 and _keys(value) == ["round:r3", "round:r1", "round:r2"]
    first.stop()
    again = ui_shells(home=tmp_path)
    assert again.session().get("/m/ui/api/pins") == (200, value)
    with again.session().stream(PUSH) as events:
        assert events.until(lambda name, data: name == "ui.pins")[1] == value

