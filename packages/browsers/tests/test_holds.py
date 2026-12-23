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


def test_a_hold_file_that_cant_be_read_refuses(account_places):
    holds.hold(account_places, "work", "x", WATCH)
    holds.holds_path(account_places, "work").write_text("[", encoding="utf-8")
    assert "can't be read" in holds.refusal(account_places, "work")


def test_after_a_repair_every_profile_is_held_until_its_own_clear(account_places):
    audit.append(account_places, audit.line("register", "done", person(), profile="other"))
    audit.audit_path(account_places).unlink()
    done = audit.repair(account_places, ["work", "other"], person())
    for name in ("work", "other"):
        assert ids(account_places, name) == [done.holds[name]]
    holds.clear(account_places, "work", [done.holds["work"]], person())
    assert holds.refusal(account_places, "work") == ""
    assert holds.refusal(account_places, "other")
