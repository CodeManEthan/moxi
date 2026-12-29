"""The audit: its lines, its read, and its repair."""

from __future__ import annotations

import json
import time

import pytest
from moxi import files

from moxi_browsers import audit, holds, lock, places
from moxi_browsers.records import Approval, AuditLine

AGENT = audit.Who(by="agent-a", session="s1", harness="claude")


@pytest.fixture
def account_places(tmp_path):
    home = tmp_path / "account"
    for name in ("Roaming", "Local"):
        (home / "AppData" / name).mkdir(parents=True)
    return places.of_account(places.Account(home=str(home),
                                            roaming=str(home / "AppData" / "Roaming"),
                                            local=str(home / "AppData" / "Local")))


def person() -> audit.Who:
    return audit.Who.person(Approval.at_terminal("moxi browsers repair-audit", "desk",
                                                 time.time()))


def register(found, *names):
    audit.append(found, *(audit.line("register", "done", person(), profile=name)
                          for name in names))


def test_a_person_acts_line_keeps_the_approvals_words_and_place(account_places):
    answered = Approval(kind="request", pointer="comms:42", request="r-7",
                        words="yes, clear it", answered_by="person",
                        answered_at="2026-12-22T10:00:00.000Z")
    audit.append(account_places, audit.line(
        "clear", "done", audit.Who(by="agent-a", session="s1", approval=answered),
        profile="work", detail={"holds": ["h1"]}))
    audit.append(account_places, audit.line("clear", "done", person(), profile="work"))
    first, second = audit.read_history(account_places).lines
    assert (first.approval.words, first.approval.pointer, first.by) == (
        "yes, clear it", "comms:42", "agent-a")
    assert second.by == "person"
    assert second.approval.pointer.startswith("terminal:desk@")
    assert second.approval.command == "moxi browsers repair-audit"
    assert first.machine == audit.machine_name()


def test_lines_are_appended_whole_and_read_back(account_places):
    register(account_places, "work")
    audit.append(account_places, audit.line("open", "refused", AGENT, profile="work",
                                            url="https://example.com/"))
    history = audit.read_history(account_places)
    assert history.intact and history.registered("work") and not history.registered("x")
    assert [one.act for one in history.lines] == ["register", "open"]
    text = audit.audit_path(account_places).read_text(encoding="utf-8")
    assert text.endswith("\n") and len(text.splitlines()) == 2


def test_missing_and_damaged_history_are_named(account_places):
    assert audit.read_history(account_places).state == audit.MISSING
    assert "missing" in audit.problem(account_places, "work")
    register(account_places, "work")
    assert audit.problem(account_places, "work") == ""
    assert "no history of profile other" in audit.problem(account_places, "other")
    with audit.audit_path(account_places).open("a", encoding="utf-8") as fh:
        fh.write("{not json\n")
    history = audit.read_history(account_places)
    assert history.state == audit.DAMAGED and "line 2" in history.problem
    assert "line 2" in audit.problem(account_places, "work")


def test_repair_keeps_the_damaged_file_and_holds_every_profile(account_places):
    register(account_places, "alpha", "beta")
    path = audit.audit_path(account_places)
    with path.open("a", encoding="utf-8") as fh:
        fh.write("garbage\n")
    before = path.read_bytes()
    done = audit.repair(account_places, ["beta", "alpha"], person())
    assert done.done and not done.missing and len(done.kept) == 1
    kept = account_places.state_dir / audit.KEPT_DIR / done.kept[0]
    assert kept.read_bytes() == before
    history = audit.read_history(account_places)
    assert history.intact
    assert [(one.act, one.profile) for one in history.lines] == [
        ("repair", ""), ("register", "alpha"), ("hold", "alpha"),
        ("register", "beta"), ("hold", "beta")]
    assert history.lines[0].detail["kept"] == done.kept
    for name in ("alpha", "beta"):
        assert [one.hold for one in holds.standing(account_places, name)] == [
            done.holds[name]]
        assert "held" in holds.refusal(account_places, name)
    assert not audit.repair_path(account_places).exists()
    assert not audit.repair(account_places, ["alpha", "beta"], person()).done


def test_repair_of_a_missing_audit_records_it_missing(account_places):
    done = audit.repair(account_places, ["work"], person())
    assert done.done and done.missing and done.kept == ()
    assert audit.read_history(account_places).lines[0].detail["missing"] is True
    assert "held" in holds.refusal(account_places, "work")


def test_an_interrupted_repair_keeps_opens_refused_and_the_next_one_finishes_it(
        account_places, monkeypatch):
    register(account_places, "work")
    path = audit.audit_path(account_places)
    with path.open("a", encoding="utf-8") as fh:
        fh.write("garbage\n")
    before = path.read_bytes()
    real = files.atomic_write

    def crash(target, data, **kw):
        if str(target) == str(path):
            raise OSError("the power went")
        return real(target, data, **kw)

    monkeypatch.setattr(files, "atomic_write", crash)
    with pytest.raises(OSError, match="power"):
        audit.repair(account_places, ["work"], person())
    monkeypatch.setattr(files, "atomic_write", real)
    record = audit.read_repair(account_places)
    assert record.phase == audit.PENDING and len(record.kept) == 1
    assert not path.exists()
    assert "didn't finish" in holds.refusal(account_places, "work")
    # A refusal logged meanwhile starts a file that the repair keeps, too.
    audit.append(account_places, audit.line("open", "refused", AGENT, profile="work"))
    done = audit.repair(account_places, ["work"], person())
    assert done.done and len(done.kept) == 2 and done.kept[0] == record.kept[0]
    kept_dir = account_places.state_dir / audit.KEPT_DIR
    assert (kept_dir / done.kept[0]).read_bytes() == before
    assert AuditLine.from_line((kept_dir / done.kept[1]).read_text().strip()).act == "open"
    assert audit.read_history(account_places).lines[0].detail["repair"] == record.repair
    assert not audit.repair_path(account_places).exists()
    assert "held" in holds.refusal(account_places, "work")


def test_a_repair_stopped_after_the_new_audit_finishes_without_a_second_one(
        account_places, monkeypatch):
    register(account_places, "work")
    audit.audit_path(account_places).unlink()

    def crash(*args, **kw):
        raise OSError("stopped")

    monkeypatch.setattr(holds, "write_repair_hold", crash)
    with pytest.raises(OSError):
        audit.repair(account_places, ["work"], person())
    monkeypatch.undo()
    assert audit.read_repair(account_places).phase == audit.PENDING
    done = audit.repair(account_places, ["work"], person())
    acts = [one.act for one in audit.read_history(account_places).lines]
    assert acts == ["repair", "register", "hold"] and done.kept == ()
    assert len(holds.read_file(account_places, "work")) == 1


def test_a_repair_record_that_cant_be_read_stands_as_owed(account_places):
    register(account_places, "work")
    audit.repair_path(account_places).write_text("{", encoding="utf-8")
    assert "owed" in audit.problem(account_places, "work")
    assert audit.repair(account_places, ["work"], person()).done


def test_repair_is_a_person_act_and_takes_the_mutexes_in_order(account_places):
    with pytest.raises(ValueError, match="person act"):
        audit.repair(account_places, ["work"], AGENT)
    with lock.audit_mutex(account_places), pytest.raises(lock.OrderError):
        audit.repair(account_places, ["work"], person())
    assert json.loads(json.dumps(audit.RepairRecord("needed", "x", "").to_dict()))["v"] == 1


def doctor_policy(tmp_path, *names):
    from moxi_browsers import settings

    path = tmp_path / "doctor.toml"
    path.write_text("".join(
        f"[profiles.{name}]\nengine = 'chrome'\ndir = {str(tmp_path / name)!r}\n"
        f"sites = ['example.com']\n" for name in names), encoding="utf-8")
    return settings.read(path=path, env={})


def _no_request(monkeypatch, *, ready: bool = False) -> None:
    from moxi_browsers import requests

    monkeypatch.setattr(requests, "reach", lambda: (ready, "why"))


def _parts(row) -> tuple:
    return row.state, row.problem, row.fix_words, row.fix_command


def test_the_doctors_rows_read_the_audit_holds_and_locks(account_places, tmp_path,
                                                         monkeypatch):
    from moxi.terminal import pasted_line

    from moxi_browsers import doctor

    _no_request(monkeypatch)
    runs, asks, shut = doctor.PERSON_RUNS, doctor.AGENT_ASKS, doctor.NO_TERMINAL
    repair = pasted_line(doctor.REPAIR)
    assert repair == audit.REPAIR_COMMAND
    policy = doctor_policy(tmp_path, "work")
    assert doctor.check_audit(account_places, doctor_policy(tmp_path)).state == "off"
    row = doctor.check_audit(account_places, policy)
    missing = "Browsers' audit is missing though profiles are registered, so they stay shut"
    assert _parts(row) == ("fail", missing, f"Repair the audit with {repair}: {runs}; {shut}",
                           None)
    _no_request(monkeypatch, ready=True)
    row = doctor.check_audit(account_places, policy)
    assert _parts(row) == ("fail", missing, f"Repair the audit: {runs}; {asks}", repair)
    _no_request(monkeypatch)
    register(account_places, "work")
    assert doctor.check_audit(account_places, policy).state == "ok"
    assert doctor.check_holds(account_places, policy).state == "ok"
    assert doctor.check_locks(account_places, policy).state == "off"
    holds.hold(account_places, "work", "a captcha", AGENT)
    row = doctor.check_holds(account_places, policy)
    assert row.state == "warn" and "a captcha" in row.detail
    held = "A profile is held, so it opens for no one until the person clears it"
    clear = pasted_line(["moxi", "browsers", "clear", "work"])
    assert _parts(row) == ("warn", held, f"See why it is held, then clear it with {clear}: "
                           f"{runs}", pasted_line(["moxi", "browsers", "show", "work"]))
    _no_request(monkeypatch, ready=True)
    assert doctor.check_holds(account_places, policy).fix_words.endswith(f"{runs}; {asks}")
    _no_request(monkeypatch)
    both = doctor_policy(tmp_path, "home", "work")
    register(account_places, "home")
    holds.hold(account_places, "home", "a new account", AGENT)
    order = [one.name for one in both.profiles]
    pairs = "; ".join(f"for {name}, {pasted_line(['moxi', 'browsers', 'show', name])}, then "
                      f"{pasted_line(['moxi', 'browsers', 'clear', name])}" for name in order)
    each = f"ee why each is held, then clear it: {pairs}; each clear: {runs}"
    assert _parts(doctor.check_holds(account_places, both)) == (
        "warn", "Some profiles are held, so they open for no one until the person clears "
        "them", "S" + each, None)
    path = holds.holds_path(account_places, "work")
    path.write_text("[", encoding="utf-8")
    for check in (doctor.check_holds, doctor.check_audit):
        row = check(account_places, policy)
        assert row.state == "fail" and "work's hold file" in row.detail
        assert row.fix == holds.damage(account_places, "work").fix == repair
    unread = "A profile's hold file can't be read, so that profile stays shut"
    assert _parts(doctor.check_holds(account_places, policy)) == (
        "fail", unread, "The person runs it at their own terminal, over SSH too", None)
    assert _parts(doctor.check_audit(account_places, policy)) == (
        "fail", unread, f"The person runs it at their own terminal, over SSH too; {shut}",
        None)
    row = doctor.check_holds(account_places, both)
    assert _parts(row) == (
        "fail", "A profile's hold file can't be read and other profiles are held, so none "
        "of them opens", f"The person runs it at their own terminal, over SSH too; after "
        f"that, see why home is held with {pasted_line(['moxi', 'browsers', 'show', 'home'])}"
        f", then clear it with {pasted_line(['moxi', 'browsers', 'clear', 'home'])}: {runs}",
        None)
    assert row.fix == repair
    denied = holds.HoldFileDamaged(account_places, "home", PermissionError(13, "denied"))
    assert denied.fix.startswith("restore this account's access to ")
    monkeypatch.setattr(holds, "damage", lambda found, name: denied if name == "home" else
                        holds.HoldFileDamaged(found, name, ValueError("no hold file")))
    row = doctor.check_holds(account_places, both)
    assert row.fix == row.fix_words and _parts(row) == (
        "fail", "Some profiles' hold files can't be read, so those profiles stay shut",
        "Restore this account's access to each hold file that can't be opened, then repair "
        f"the audit with {repair}: {runs}", None)
    monkeypatch.undo()
    _no_request(monkeypatch)
    path.unlink()
    row = doctor.check_audit(account_places, policy)
    assert _parts(row) == ("warn", "A profile's hold file doesn't match what the audit holds",
                           "Nothing needs doing: the next open or clear of the profile "
                           "settles it", None)
    monkeypatch.setattr(audit, "read_repair", lambda found: audit.RepairRecord("needed", "x",
                                                                              ""))
    assert doctor.check_audit(account_places, policy).problem == (
        "A repair of browsers' audit is owed or didn't finish, so the profiles stay shut")
    monkeypatch.undo()
    _no_request(monkeypatch)
    monkeypatch.setattr(doctor.files, "writable", lambda path: False)
    state = account_places.state_dir
    access = (f"Restore this account's access to {state}, then repair the audit with "
              f"{repair}: {runs}; {shut}")
    assert _parts(doctor.check_audit(account_places, policy)) == (
        "fail", "Browsers' state folder can't be written, so its audit can't take new lines",
        access, None)
    monkeypatch.setattr(audit, "read_history", lambda found: audit.History(
        audit.UNREADABLE, problem="denied"))
    assert _parts(doctor.check_audit(account_places, policy)) == (
        "fail", "Browsers' audit can't be read, so the profiles stay shut", access, None)
    monkeypatch.undo()
    _no_request(monkeypatch)
    with audit.audit_path(account_places).open("a", encoding="utf-8") as fh:
        fh.write("garbage\n")
    row = doctor.check_audit(account_places, policy)
    assert row.state == "fail" and "line" in row.detail
    assert _parts(row) == ("fail", "Browsers' audit is damaged, so the profiles stay shut",
                           f"Repair the audit with {repair}: {runs}; {shut}", None)
    assert [name for name, _ in doctor.CHECKS] == ["profiles", "stores", "holds", "locks",
                                                 "audit", "requests", "display", "guard",
                                                 "open", "accounts", "network", "shim",
                                                 "places"]
