"""Holds: the audit and the hold file read as one history."""

from __future__ import annotations

import time

import pytest

from moxi_browsers import audit, holds, places
from moxi_browsers.records import Approval

WATCH = audit.Who(by="agent-a", session="s1", harness="claude")


@pytest.fixture
def account_places(tmp_path):
    home = tmp_path / "account"
    for name in ("Roaming", "Local"):
        (home / "AppData" / name).mkdir(parents=True)
    found = places.of_account(places.Account(home=str(home),
                                             roaming=str(home / "AppData" / "Roaming"),
                                             local=str(home / "AppData" / "Local")))
    audit.append(found, audit.line("register", "done", person(), profile="work"))
    return found


def person() -> audit.Who:
    return audit.Who.person(Approval.at_terminal("moxi browsers clear work", "desk",
                                                 time.time()))


def ids(found, name="work"):
    return [one.hold for one in holds.standing(found, name)]


def test_a_hold_is_logged_then_filed_and_refuses_opens(account_places):
    assert holds.refusal(account_places, "work") == ""
    held = holds.hold(account_places, "work", "a captcha", WATCH, url="https://x.test/c")
    line = audit.read_history(account_places).lines[-1]
    assert (line.act, line.detail["hold"], line.url) == ("hold", held.hold,
                                                         "https://x.test/c")
    assert [one.hold for one in holds.read_file(account_places, "work")] == [held.hold]
    assert "a captcha" in holds.refusal(account_places, "work")
    assert "moxi browsers clear work" in holds.refusal(account_places, "work")


def test_a_hold_in_the_audit_alone_still_holds_and_the_file_is_rebuilt(account_places):
    held = holds.hold(account_places, "work", "an account changed", WATCH)
    holds.holds_path(account_places, "work").unlink()
    assert ids(account_places) == [held.hold]
    assert holds.refusal(account_places, "work")
    holds.settle(account_places, "work")
    assert [one.hold for one in holds.read_file(account_places, "work")] == [held.hold]


def test_a_hold_in_the_file_alone_stays_until_a_clear_names_it(account_places):
    holds.hold(account_places, "work", "first", WATCH)
    unlogged = holds.Hold(hold="h-unlogged", profile="work", at="2026-12-22T10:00:00.000Z",
                          reason="lost line")
    holds._write(account_places, "work",
                 [*holds.read_file(account_places, "work"), unlogged])
    standing = holds.standing(account_places, "work")
    assert [one.logged for one in standing] == [True, False]
    holds.settle(account_places, "work")
    assert "h-unlogged" in ids(account_places)
    cleared = holds.clear(account_places, "work", ids(account_places), person())
    assert "h-unlogged" in cleared and ids(account_places) == []
    assert holds.refusal(account_places, "work") == ""


def test_a_clear_names_exactly_the_holds_that_stand(account_places):
    first = holds.hold(account_places, "work", "first", WATCH)
    second = holds.hold(account_places, "work", "second", WATCH)
    with pytest.raises(holds.Changed, match="nothing changed") as caught:
        holds.clear(account_places, "work", [first.hold], person())
    assert caught.value.standing == tuple(sorted([first.hold, second.hold]))
    assert len(ids(account_places)) == 2
    with pytest.raises(ValueError, match="person act"):
        holds.clear(account_places, "work", ids(account_places), WATCH)
    holds.clear(account_places, "work", [first.hold, second.hold], person())
    line = audit.read_history(account_places).lines[-1]
    assert line.act == "clear" and sorted(line.detail["holds"]) == sorted(
        [first.hold, second.hold])
    assert line.approval.command == "moxi browsers clear work"
    assert not holds.holds_path(account_places, "work").exists()
    assert holds.clear(account_places, "work", [], person()) == ()


def test_an_interrupted_clear_leaves_a_file_the_replay_removes(account_places):
    held = holds.hold(account_places, "work", "x", WATCH)
    audit.append(account_places, audit.line("clear", "done", person(), profile="work",
                                            detail={"holds": [held.hold]}))
    assert holds.holds_path(account_places, "work").exists()
    assert holds.refusal(account_places, "work") == ""
    assert holds.settle(account_places, "work") == ()
    assert not holds.holds_path(account_places, "work").exists()


def test_a_hold_whose_line_cant_be_written_still_holds_and_owes_a_repair(
        account_places, monkeypatch):
    def broken(*args, **kw):
        raise OSError("disk full")

    monkeypatch.setattr(audit.files, "append_record", broken)
    with pytest.raises(holds.NotLogged, match="repair-audit"):
        holds.hold(account_places, "work", "x", WATCH)
    monkeypatch.undo()
    assert holds.read_file(account_places, "work")
    assert audit.read_repair(account_places).phase == audit.NEEDED
    assert "repair-audit" in holds.refusal(account_places, "work")


def test_damaged_history_refuses_opens_and_clears(account_places):
    held = holds.hold(account_places, "work", "x", WATCH)
    with audit.audit_path(account_places).open("a", encoding="utf-8") as fh:
        fh.write("garbage\n")
    assert "repair-audit" in holds.refusal(account_places, "work")
    with pytest.raises(holds.Untrusted):
        holds.clear(account_places, "work", [held.hold], person())
    assert holds.read_file(account_places, "work")
    holds.settle(account_places, "work")
    assert holds.read_file(account_places, "work")


DAMAGED_FILES = ["[", "", "{}", '{"holds": [{"hold": "h-lost"}]}']


@pytest.mark.parametrize("text", DAMAGED_FILES)
def test_a_damaged_hold_file_refuses_opens_and_clears_and_names_the_repair(
        account_places, text):
    held = holds.hold(account_places, "work", "x", WATCH)
    path = holds.holds_path(account_places, "work")
    path.write_text(text, encoding="utf-8")
    refusal = holds.refusal(account_places, "work")
    assert "hold file" in refusal and "can't be read" in refusal
    assert "moxi browsers repair-audit" in refusal and "Expecting" not in refusal
    with pytest.raises(holds.HoldFileDamaged) as caught:
        holds.clear(account_places, "work", [held.hold], person())
    assert str(caught.value) == refusal
    assert audit.read_history(account_places).lines[-1].act == "hold"
    assert path.read_text(encoding="utf-8") == text


def test_nothing_writes_over_a_damaged_hold_file(account_places, monkeypatch):
    path = holds.holds_path(account_places, "work")
    path.parent.mkdir(parents=True)
    path.write_text("[", encoding="utf-8")
    held = holds.hold(account_places, "work", "a captcha", WATCH)
    assert audit.read_history(account_places).lines[-1].detail["hold"] == held.hold
    with pytest.raises(holds.HoldFileDamaged):
        holds.settle(account_places, "work")
    with pytest.raises(holds.HoldFileDamaged):
        holds.write_repair_hold(account_places, "work", "r1")

    def broken(*args, **kw):
        raise OSError("disk full")

    monkeypatch.setattr(audit.files, "append_record", broken)
    with pytest.raises(holds.NotLogged):
        holds.hold(account_places, "work", "an account changed", WATCH)
    monkeypatch.undo()
    assert "an account changed" in audit.read_repair(account_places).reason
    assert path.read_text(encoding="utf-8") == "["


def test_the_repair_keeps_a_damaged_hold_file_and_holds_that_profile_alone(account_places):
    audit.append(account_places, audit.line("register", "done", person(), profile="other"))
    first = holds.hold(account_places, "work", "a captcha", WATCH)
    path = holds.holds_path(account_places, "work")
    path.write_text("[", encoding="utf-8")
    before = audit.audit_path(account_places).read_bytes()
    done = audit.repair(account_places, ["work", "other"], person())
    assert done.done and not done.missing and list(done.holds) == ["work"]
    kept_dir = account_places.state_dir / audit.KEPT_DIR
    assert [one.name for one in kept_dir.iterdir()] == list(done.kept)
    assert (kept_dir / done.kept[0]).read_text(encoding="utf-8") == "["
    assert audit.audit_path(account_places).read_bytes().startswith(before)
    line = audit.read_history(account_places).lines[-1]
    assert line.act == "hold" and line.detail["kept"] == done.kept and line.approval
    assert ids(account_places) == [first.hold, done.holds["work"]]
    assert {one.hold for one in holds.read_file(account_places, "work")} == {
        first.hold, done.holds["work"]}
    assert "moxi browsers clear work" in holds.refusal(account_places, "work")
    assert holds.refusal(account_places, "other") == ""
    assert not audit.repair(account_places, ["work", "other"], person()).done
    holds.clear(account_places, "work", ids(account_places), person())
    assert holds.refusal(account_places, "work") == ""


@pytest.mark.parametrize("step", ["append_record", "replace", "atomic_write"])
def test_a_hold_file_repair_that_stops_partway_opens_nothing(account_places, monkeypatch,
                                                             step):
    path = holds.holds_path(account_places, "work")
    path.parent.mkdir(parents=True)
    path.write_text("[", encoding="utf-8")

    def stop(*args, **kw):
        raise OSError("stopped")

    monkeypatch.setattr(holds.files, step, stop)
    with pytest.raises(OSError, match="stopped"):
        audit.repair(account_places, ["work"], person())
    monkeypatch.undo()
    assert holds.refusal(account_places, "work")
    audit.repair(account_places, ["work"], person())
    assert ids(account_places) and "clear work" in holds.refusal(account_places, "work")


def test_a_repair_of_the_audit_keeps_a_damaged_hold_file_too(account_places):
    path = holds.holds_path(account_places, "work")
    path.parent.mkdir(parents=True)
    path.write_text("[", encoding="utf-8")
    audit.audit_path(account_places).write_text("garbage\n", encoding="utf-8")
    done = audit.repair(account_places, ["work"], person())
    kept_dir = account_places.state_dir / audit.KEPT_DIR
    assert [(kept_dir / name).read_text(encoding="utf-8") for name in done.kept] == [
        "garbage\n", "["]
    assert audit.read_history(account_places).lines[0].detail["kept"] == done.kept
    assert ids(account_places) == [done.holds["work"]]


def test_after_a_repair_every_profile_is_held_until_its_own_clear(account_places):
    audit.append(account_places, audit.line("register", "done", person(), profile="other"))
    audit.audit_path(account_places).unlink()
    done = audit.repair(account_places, ["work", "other"], person())
    for name in ("work", "other"):
        assert ids(account_places, name) == [done.holds[name]]
    holds.clear(account_places, "work", [done.holds["work"]], person())
    assert holds.refusal(account_places, "work") == ""
    assert holds.refusal(account_places, "other")


class Teller:
    """A stand-in for comms' API: records each `tell`, answers `state`, or raises."""

    def __init__(self, found, *, state="sent", fails=False):
        self.found, self.state, self.fails, self.told = found, state, fails, []

    def tell(self, name, sender, **kw):
        self.told.append({"name": name, "sender": sender, **kw,
                          "filed": [one.hold for one in holds.read_file(self.found, "work")]})
        if self.fails:
            raise RuntimeError("comms is down")
        return type("Told", (), {"state": self.state})()


def notify_to(found, target):
    found.config_file.parent.mkdir(parents=True, exist_ok=True)
    found.config_file.write_text(f"[notify]\nto = \"{target}\"\n", encoding="utf-8")


def test_a_hold_sends_one_notice_once_written(account_places, monkeypatch):
    from moxi_browsers import caller

    teller = Teller(account_places)
    monkeypatch.setattr(caller, "comms_api", lambda: teller)
    notify_to(account_places, "operator")
    held = holds.hold(account_places, "work", "a captcha", WATCH)
    [told] = teller.told
    assert (told["name"], told["sender"], told["to"]) == (holds.NOTICE_NAME,
                                                         holds.NOTICE_NAME, ("operator",))
    assert told["key"] == ("hold", "work", held.hold)
    assert "a captcha" in told["text"] and "moxi browsers clear work" in told["text"]
    assert told["filed"] == [held.hold]


def test_no_target_or_no_comms_sends_nothing(account_places, monkeypatch):
    from moxi_browsers import caller

    teller = Teller(account_places)
    monkeypatch.setattr(caller, "comms_api", lambda: teller)
    held = holds.hold(account_places, "work", "x", WATCH)
    assert teller.told == [] and holds.notify(account_places, "work", held) == ""
    notify_to(account_places, "operator")
    monkeypatch.setattr(caller, "comms_api", lambda: None)
    assert holds.notify(account_places, "work", held) == ""
    account_places.config_file.write_text("[notify\n", encoding="utf-8")
    monkeypatch.setattr(caller, "comms_api", lambda: teller)
    assert holds.notify(account_places, "work", held) == "" and teller.told == []


def test_a_send_that_fails_changes_nothing(account_places, monkeypatch):
    from moxi_browsers import caller

    teller = Teller(account_places, fails=True)
    monkeypatch.setattr(caller, "comms_api", lambda: teller)
    notify_to(account_places, "operator")
    held = holds.hold(account_places, "work", "x", WATCH)
    assert len(teller.told) == 1 and ids(account_places) == [held.hold]
    assert holds.notify(account_places, "work", held) == "raised: comms is down"
    teller.fails, teller.state = False, "held"
    assert holds.notify(account_places, "work", held) == "held"


def test_a_hold_whose_line_cant_be_written_still_sends_its_notice(account_places,
                                                                 monkeypatch):
    from moxi_browsers import caller

    teller = Teller(account_places)
    monkeypatch.setattr(caller, "comms_api", lambda: teller)
    notify_to(account_places, "operator")

    def broken(*args, **kw):
        raise OSError("disk full")

    monkeypatch.setattr(audit.files, "append_record", broken)
    with pytest.raises(holds.NotLogged):
        holds.hold(account_places, "work", "x", WATCH)
    assert len(teller.told) == 1 and teller.told[0]["filed"]
