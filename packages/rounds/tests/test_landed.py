"""The Landed line of a plain finish: one line to every `landed_to` name once a merge
action put the build on its target, with no batch; none with no merge on the target or
with `landed_to` empty; one per finish record whatever runs again; and a project's own
list over the defaults."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from moxi import config
from test_finish import ROUND, configure, ready, repo  # noqa: F401 -- fixtures
from test_switch_shown import finished, folded, install, recorded

from moxi_rounds import finishing, landed, telling
from moxi_rounds import settings as own
from moxi_rounds.cli import main


class FakeComms:
    """comms' teller as the Landed line uses it: one record per key."""

    def __init__(self):
        self.told: dict[tuple[str, ...], SimpleNamespace] = {}
        self.sent: list[tuple[str, str]] = []
        self.calls: list[dict] = []

    def tell(self, module_name, name, key, to, text, **options):
        self.calls.append({"module": module_name, "name": name, "key": tuple(key),
                           "to": list(to), "text": text, **options})
        key = tuple(key)
        if key not in self.told:
            self.sent.extend((one, text) for one in to)
            self.told[key] = SimpleNamespace(key=key, text=text, reached=tuple(to),
                                             state="told")
        return self.told[key]

    def retry_told(self, _module, *, prefix):
        return tuple(one for key, one in self.told.items() if key[:len(prefix)] == prefix)

    def to(self, name: str) -> list[str]:
        return [text for who, text in self.sent if who == name]


@pytest.fixture
def comms(monkeypatch):
    found = FakeComms()
    monkeypatch.setattr(telling, "comms_api", lambda: found)
    return found


def test_a_plain_finish_sends_one_landed_line_to_every_name_with_no_batch(
        ready, repo, configure, comms, capsys):
    configure('landed_to = ["claude-app", "fleet-a"]')
    _path, tree = ready
    tip = tree.rev()

    assert main(["finish", ROUND, "B1"]) == 0

    landing = repo.rev("main")
    line = f"Landed: {ROUND} B1 is on main ({landing[:12]})."
    assert comms.to("claude-app") == [line] and comms.to("fleet-a") == [line]
    (call,) = comms.calls
    assert call["module"] == call["name"] == "rounds"
    assert call["key"] == ("landed", ROUND, "B1", tip)
    assert call["split"] is True and "to_queue_owner" not in call
    assert "Landed line: claude-app, fleet-a" in capsys.readouterr().out


def test_a_finish_with_no_merge_on_the_target_sends_none(ready, configure, comms):
    configure('landed_to = ["claude-app"]\n'
              'finish = [ { do = "command", id = "look", argv = ["git", "status"] } ]')

    done = finishing.finish(ROUND, "B1", by="coder")

    assert done.event is not None and done.landed == ()
    assert comms.calls == []


def test_landed_to_empty_sends_nothing_and_loads_no_comms(ready, monkeypatch):
    def refuse():
        raise AssertionError("comms is loaded with nobody to tell")

    monkeypatch.setattr(telling, "comms_api", refuse)

    done = finishing.finish(ROUND, "B1", by="coder")

    assert done.event is not None and done.landed == () and done.landed_unsent is None


def test_a_finish_whose_landed_line_finds_no_comms_stands_and_says_so(
        ready, configure, monkeypatch, capsys):
    configure('landed_to = ["claude-app"]')
    monkeypatch.setattr(telling, "comms_api", lambda: None)

    assert main(["finish", ROUND, "B1"]) == 0

    assert "comms is not installed, so the Landed line" in capsys.readouterr().err


def test_the_key_is_one_per_finish_record_so_a_second_send_sends_nothing(comms):
    first = landed.tell(ROUND, "B1", "a" * 40, target="main", commit="b" * 40,
                        to=["claude-app"])
    # A lander pass that died after its send, or a finish run again, comes back with
    # the same finish record: the same round, stage and tip.
    again = landed.tell(ROUND, "B1", "a" * 40, target="main", commit="c" * 40,
                        to=["claude-app", "fleet-a"], batch="abc-1")

    assert again is first and comms.to("claude-app") == [first.text]
    assert comms.to("fleet-a") == []
    assert {call["key"] for call in comms.calls} == {("landed", ROUND, "B1", "a" * 40)}


def test_a_projects_landed_to_wins_over_the_defaults(write_config):
    write_config('[defaults]\nlanded_to = ["all-a", "all-b"]\n\n'
                 '[projects.proj-a]\nlanded_to = ["proj-only", "proj-only"]\n')
    read = own.load()

    assert landed.names(read, "proj-a") == ["proj-only"]
    assert landed.names(read, "proj-b") == ["all-a", "all-b"]


def test_an_open_install_step_is_the_first_clause_of_the_landed_line():
    switch_id = "N" + "1"
    view = folded(
        install(how="update this environment once its source record can be read"),
        recorded("N2", what="turn on the relay", how="set the relay", needs="operator",
                 stage="B1"),
        finished("B1"))

    line = landed.text(ROUND, "B1", target="main", commit="b" * 40,
                       batch="batch-1", off=landed.off_of(view, "B1"))

    assert line == (
        f"Landed, not installed yet: {ROUND} B1 is on main ({'b' * 12}, batch batch-1). "
        f"The install at /opt/app doesn't carry it yet ({switch_id}); update this environment "
        "once its source record can be read. Yours: N2 turn on the relay: set the relay.")


@pytest.mark.parametrize("where", ["defaults", "projects.proj-a"])
def test_a_landed_to_name_that_is_not_a_comms_name_is_refused(where):
    with pytest.raises(config.ConfigError) as caught:
        own.check_text(f'[{where}]\nlanded_to = ["not a name"]\n')
    assert caught.value.key == f"{where}.landed_to"
    assert "not a comms name" in caught.value.problem


def test_the_timer_retries_each_landed_line_comms_has_not_taken():
    comms = FakeComms()
    landed.tell(ROUND, "B1", "a" * 40, target="main", commit="b" * 40, to=["x"],
                comms=comms)

    assert [one.key for one in landed.retry(comms)] == [("landed", ROUND, "B1", "a" * 40)]
    assert landed.retry(None) == ()
