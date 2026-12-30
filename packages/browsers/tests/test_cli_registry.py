"""`moxi browsers`' registry verbs: the person's command acts at once, an agent's changes
nothing and names the command to run."""

from __future__ import annotations

import json

import pytest

from moxi_browsers import (audit, caller, cli, doctor, engines, holds, machine, places,
                           settings, stores)

MACHINE_ID = "0123456789abcdef0123456789abcdef"
AGENT = caller.AgentSession(session="s-1", harness="claude")
NONE_FOUND = caller.Unplaced(reason=caller.NO_SESSION, detail="no session")


@pytest.fixture
def run(account_places, monkeypatch, capsys):
    """Runs `moxi browsers` at the made-up account, as the person (`agent=False`) or as
    an agent; returns the exit code, standard output and standard error."""
    monkeypatch.setattr(cli, "act_places", lambda: account_places)
    monkeypatch.setattr(cli, "read_places", lambda: account_places)
    monkeypatch.setattr(machine, "read", lambda **_: machine.MachineId(MACHINE_ID))

    def run(*words, agent=False):
        monkeypatch.setattr(cli, "_PERSON", lambda: not agent)
        monkeypatch.setattr(cli, "_FIND", lambda: AGENT if agent else NONE_FOUND)
        code = cli.main([str(word) for word in words])
        out = capsys.readouterr()
        return code, out.out, out.err
    return run


@pytest.fixture
def store(account_places, make_store):
    return make_store(account_places.home / "stores" / "work", {"Default": ["111"]})


def own_store(found):
    """The first of the person's own stores on this system, under the made-up account."""
    return engines.own_stores(found)[0][1]


def policy(found):
    return settings.read_at(found)


def add(run, store, *more, agent=False, name="work"):
    return run("add", name, "--dir", store, "--engine", "chrome", "--site", "example.com",
               *more, agent=agent)


def test_the_persons_add_acts_at_once(run, account_places, store):
    code, out, _ = add(run, store, "--brand", "Ada")
    assert code == 0, out
    profile = policy(account_places).profile("work")
    assert (profile.engine, profile.store_dir, profile.brand, profile.sites) == (
        "chrome", str(store), "Ada", ("example.com",))
    assert [one.machine_id for one in profile.machines] == [MACHINE_ID]
    line = audit.read_history(account_places).lines[-1]
    assert (line.act, line.by, line.profile) == ("register", "person", "work")
    assert line.approval.command.startswith("moxi browsers add work --dir")
    assert line.detail["generation"]
    assert "111@example.test" in out


def test_an_agents_add_changes_nothing_and_names_the_command(run, account_places, store):
    code, out, err = add(run, store, agent=True)
    assert code == 3
    assert "Nothing has changed" in err
    assert f"moxi browsers add work --dir {store}" in err
    assert not account_places.config_file.exists()
    assert audit.read_history(account_places).state == audit.MISSING


def test_add_refuses_a_copied_store_and_writes_nothing(run, account_places, make_store):
    copied = make_store(account_places.home / "stores" / "copy",
                        {"Default": [], "Profile 1": []})
    code, _, err = add(run, copied)
    assert code == 3 and "Profile 1" in err
    own = make_store(own_store(account_places), {"Default": ["7"]})
    shared = make_store(account_places.home / "stores" / "shared", {"Default": ["7"]})
    code, _, err = add(run, shared)
    assert code == 3 and str(own) in err
    assert not account_places.config_file.exists()


def test_add_refuses_a_name_already_registered_or_a_config_check(run, store, make_store):
    assert add(run, store)[0] == 0
    assert add(run, store)[0] == 3
    inside = make_store(store / "inner", {"Default": []})
    code, _, err = add(run, inside, name="other")
    assert code == 3 or code == 1
    assert "inside the store" in err


def test_add_keeps_the_persons_own_edits_of_the_config(run, account_places, store):
    account_places.config_file.parent.mkdir(parents=True)
    account_places.config_file.write_text("# my note\nnotify.to = \"ada\"\n",
                                          encoding="utf-8")
    assert add(run, store)[0] == 0
    text = account_places.config_file.read_text(encoding="utf-8")
    assert "# my note" in text and 'notify.to = "ada"' in text
    assert policy(account_places).notify_to == "ada"


def test_a_new_empty_store_registers_its_default_dir(run, account_places):
    code, out, _ = add(run, account_places.home / "stores" / "fresh")
    assert code == 0 and "sign in by hand" in out


def test_retire_by_the_person_and_by_an_agent(run, account_places, store):
    add(run, store)
    code, _, err = run("retire", "work", agent=True)
    assert code == 3 and "moxi browsers retire work" in err
    assert not policy(account_places).profile("work").retired
    assert run("retire", "work")[0] == 0
    assert policy(account_places).profile("work").retired
    assert store.is_dir()
    assert audit.read_history(account_places).lines[-1].act == "retire"
    assert run("retire", "work")[0] == 0


def test_clear_by_an_agent_changes_nothing_and_by_the_person_lifts(run, account_places,
                                                                    store):
    add(run, store)
    held = holds.hold(account_places, "work", "a captcha", audit.Who(by="agent-a"))
    code, _, err = run("clear", "work", agent=True)
    assert code == 3 and "moxi browsers clear work" in err
    assert [one.hold for one in holds.standing(account_places, "work")] == [held.hold]
    code, out, _ = run("clear", "work")
    assert code == 0 and "a captcha" in out
    assert holds.standing(account_places, "work") == ()
    assert run("clear", "work")[0] == 0


def test_clear_signed_in_by_hand_accepts_the_shared_account(run, account_places,
                                                             make_store):
    store = make_store(account_places.home / "stores" / "work", {"Default": []})
    assert add(run, store)[0] == 0
    make_store(own_store(account_places), {"Default": ["7"]})
    make_store(store, {"Default": ["7"]})
    code, out, err = run("show", "work")
    assert "also signed in to your own store" in out
    code, _, err = run("clear", "work", "--signed-in-by-hand", agent=True)
    assert code == 3 and "--signed-in-by-hand" in err
    assert stores.accepted(account_places, "work") == ()
    holds.hold(account_places, "work", "a captcha", audit.Who(by="agent-a"))
    from moxi.terminal import pasted_line

    command = pasted_line(["moxi", "browsers", "clear", "work", "--signed-in-by-hand"])
    row = doctor.check_profiles(account_places, policy(account_places))
    assert (row.state, row.problem, row.fix_words, row.fix_command) == (
        "fail", "A profile's store looks like a copy of a signed-in store, so it can't "
        "be opened", "For work, register a store you signed in to by hand in its place. "
        "If the only signal for work is an account also signed in to your own store, "
        "and you signed in to the profile by hand, you can accept the overlapping "
        f"account with {command}. For this command, {doctor.PERSON_RUNS}. It also clears "
        "the profile's standing holds", None)
    assert run("clear", "work", "--signed-in-by-hand")[0] == 0
    assert holds.standing(account_places, "work") == ()
    assert [one.gaia for one in stores.accepted(account_places, "work")] == ["7"]
    assert any(line.detail.get("accepted") == ("7",)
               for line in audit.read_history(account_places).lines if line.act == "clear")
    assert "copy check: passed" in run("show", "work")[1]


def test_repair_audit_by_an_agent_names_damage_and_by_the_person_repairs(
        run, account_places, store):
    add(run, store)
    holds.holds_path(account_places, "work").parent.mkdir(parents=True, exist_ok=True)
    holds.holds_path(account_places, "work").write_text("{", encoding="utf-8")
    code, _, err = run("repair-audit", agent=True)
    assert code == 3
    assert "damaged hold files: work" in err and "moxi browsers repair-audit" in err
    assert holds.damage(account_places, "work") is not None
    code, out, _ = run("repair-audit")
    assert code == 0 and "held for review: work" in out
    assert holds.damage(account_places, "work") is None
    assert holds.standing(account_places, "work")


@pytest.mark.parametrize("fault", ["missing", "damaged", "owed", "missing history"])
def test_repair_audit_passes_every_registered_name(run, account_places, store,
                                                   make_store, fault):
    add(run, store)
    add(run, make_store(account_places.home / "stores" / "b", {"Default": []}), name="b")
    audit_file = audit.audit_path(account_places)
    match fault:
        case "missing":
            audit_file.unlink()
        case "damaged":
            audit_file.write_text("not a line\n", encoding="utf-8")
        case "owed":
            audit.mark_needed(account_places, "a hold write failed")
        case "missing history":
            history = audit.read_history(account_places)
            audit_file.write_text(history.lines[0].to_line() + "\n", encoding="utf-8")
    assert doctor.check_audit(account_places, policy(account_places)).state == "fail"
    assert run("repair-audit")[0] == 0
    history = audit.read_history(account_places)
    assert history.intact and history.registered("work") and history.registered("b")
    for name in ("work", "b"):
        assert holds.standing(account_places, name)
        assert run("show", name)[0] == 0
        assert run("clear", name)[0] == 0
        assert not holds.standing(account_places, name)
    assert run("repair-audit")[1].startswith("the audit is whole")


def test_list_show_and_audit_read_and_write_nothing(run, account_places, store):
    add(run, store)
    before = sorted(p.name for p in account_places.state_dir.rglob("*"))
    code, out, _ = run("list", agent=True)
    assert code == 0 and "work  chrome" in out and "not held" in out
    code, out, _ = run("show", "work", agent=True)
    assert code == 0 and "copy check: passed" in out and MACHINE_ID in out
    assert run("show", "work", "--machine-id", agent=True)[1].strip() == MACHINE_ID
    code, out, _ = run("audit", "work", "--json", agent=True)
    assert code == 0 and json.loads(out.splitlines()[0])["act"] == "register"
    assert run("audit", "--since", "2999-01-01", agent=True)[1] == ""
    assert run("audit", "--since", "soon", agent=True)[0] == 2
    assert sorted(p.name for p in account_places.state_dir.rglob("*")) == before
    assert run("show", "nobody")[0] == 3


def test_close_with_no_open_does_nothing(run, store):
    add(run, store)
    assert run("close", "work", agent=True)[1].strip() == "profile work isn't open"


def test_the_commands_refusals_and_rows_name_are_verbs():
    names = {action.dest for action in cli._parser("p")._subparsers._group_actions}
    assert names == {"verb"}
    verbs = set(cli._VERBS)
    for command in (audit.REPAIR_COMMAND, holds.CLEAR_COMMAND.format(name="x"),
                    "moxi browsers close x"):
        assert command.split()[2] in verbs


def test_doctor_rows_of_the_registry(run, account_places, store, make_store,
                                     monkeypatch):
    add(run, store)
    row = doctor.check_places(account_places, None)
    assert row.state == "warn"
    moved = places.moved(account_places)
    unset = ", ".join(places.dir_variables())
    assert (row.problem, row.fix_words, row.fix_command) == (
        "This process's environment moves one of browsers' folders, so its acts and opens "
        "are refused" if len(moved) == 1 else "This process's environment moves some of "
        "browsers' folders, so its acts and opens are refused",
        f"Unset the folder variables ({unset}) and run again: browsers doesn't use moved "
        "folders in this version, and unsetting them moves no data", None)
    monkeypatch.setattr(doctor, "moved", lambda found: places.moved(found, found.env))
    found = {row.name: row for row in (check(account_places, policy(account_places))
                                       for _, check in doctor.CHECKS) if row is not None}
    assert found["profiles"].state in ("ok", "warn")
    assert found["places"].state == "ok"
    assert found["stores"].state == "ok"
    make_store(store, {"Default": [], "Profile 1": []})
    loose = make_store(own_store(account_places).parent / "copy", {"Default": ["5"]})
    row = doctor.check_profiles(account_places, policy(account_places))
    assert (row.state, row.problem, row.fix_words, row.fix_command) == (
        "fail", "A profile's store looks like a copy of a signed-in store, so it can't be "
        "opened", "For work, register a store you signed in to by hand in its place", None)
    row = doctor.check_stores(account_places, policy(account_places))
    assert row.state == "warn" and str(loose) in row.detail
    remove = ("If you recognize a copy you made of a signed-in store, remove the copy. "
              "Leave a store of your own as it is")
    assert (row.problem, row.fix_words, row.fix_command) == (
        "A browser store holds a sign-in, but no profile registers it", remove, None)
    make_store(own_store(account_places).parent / "copy-2", {"Default": ["6"]})
    row = doctor.check_stores(account_places, policy(account_places))
    assert (row.state, row.problem, row.fix_words, row.fix_command) == (
        "warn", "Some browser stores hold a sign-in, but no profile registers them", remove,
        None)
    assert "terminal of their own" in doctor.NO_TERMINAL


def test_the_doctors_profiles_row_names_each_kind_of_fault(
        run, account_places, store, make_store, monkeypatch, doctor_terminal):
    import shutil

    other = make_store(account_places.home / "stores" / "home", {"Default": ["222"]})
    assert add(run, store)[0] == 0 and add(run, other, name="home")[0] == 0

    def binary(engine, policy, places):
        return "/bin/chrome"

    monkeypatch.setattr(engines, "binary", binary)

    def row():
        return doctor.check_profiles(account_places, policy(account_places))

    def parts():
        found = row()
        return found.state, found.problem, found.fix_words, found.fix_command

    assert row().state == "ok"

    def missing_binary(engine, policy, places):
        raise engines.EngineError("Chrome isn't installed", "install Chrome")

    monkeypatch.setattr(engines, "binary", missing_binary)
    assert parts() == ("warn", "Some profiles' browser programs can't be found or used, so "
                       "they can't be opened", "Install Chrome", None)
    shutil.rmtree(other)
    missing = "Open home yourself once and sign in by hand"
    assert parts() == ("warn", "Some profiles have an empty or missing store and no browser "
                       "program found", f"{missing}. Install Chrome", None)
    assert doctor_terminal(row()).endswith(f"  fix: {missing}. Install Chrome")
    monkeypatch.setattr(engines, "binary", binary)
    assert parts() == ("warn", "A profile's browser store is empty or missing, so it holds no "
                       "sign-in yet", missing, None)

    personal = make_store(own_store(account_places), {"Default": ["333"]})
    (personal / "Local State").write_text("{", encoding="utf-8")
    compare = "For work, make the comparison stores named in the detail readable"
    assert parts() == ("warn", "Some profiles have an empty or missing store and an "
                       "incomplete copy check", f"{missing}. {compare}", None)
    monkeypatch.setattr(engines, "binary", missing_binary)
    assert parts() == ("warn", "Some profiles have an empty or missing store, an incomplete "
                       "copy check and no browser program found",
                       f"{missing}. {compare}. Install Chrome", None)
    assert doctor_terminal(row()).endswith(f"  fix: {missing}. {compare}. Install Chrome")
    monkeypatch.setattr(engines, "binary", binary)
    make_store(other)
    assert str(personal) in row().detail
    assert parts() == ("warn", "A profile's store couldn't be compared with another store, "
                       "so its copy check is incomplete", compare, None)
    make_store(personal, {"Default": ["333"]})
    assert row().state == "ok"

    make_store(other, {"Default": ["111"]})
    assert parts() == (
        "fail", "Some profiles' stores look like copies of signed-in stores, so they can't "
        "be opened", "For work and home, register a store you signed in to by hand in its "
        "place", None)
    make_store(other, {"Default": ["444"]})
    make_store(store, {"Default": [], "Profile 1": []})
    assert parts() == ("fail", "A profile's store looks like a copy of a signed-in store, "
                       "so it can't be opened",
                       "For work, register a store you signed in to by hand in its place",
                       None)
    accepted_path = stores.accounts_path(account_places, "work")
    accepted_path.parent.mkdir(parents=True, exist_ok=True)
    accepted_path.write_text("[", encoding="utf-8")
    accepted = "Restore the accepted-accounts file the detail names for work"
    assert parts() == ("fail", "A profile's list of the accounts you accepted by hand "
                       "can't be read, so it can't be opened", accepted, None)
    shutil.rmtree(other)
    other.write_text("", encoding="utf-8")
    unreadable = ("Make the browser store for home readable again, as the detail says, "
                  "or register a store you signed in to by hand in its place")
    assert parts() == (
        "fail", "Some profiles can't open because of unreadable accepted-accounts lists "
        "and unreadable browser stores", f"{accepted}. {unreadable}", None)
    accepted_path.unlink()
    shutil.rmtree(store)
    make_store(store, {"Default": ["111"]})
    assert parts() == ("fail", "A profile's browser store can't be read, so it can't be "
                       "opened", unreadable, None)


def test_an_already_cleared_hold_file_can_stay_out_of_line(run, account_places, store):
    from moxi.terminal import pasted_line

    assert add(run, store)[0] == 0
    holds.hold(account_places, "work", "a captcha", audit.Who(by="agent-a"))
    path = holds.holds_path(account_places, "work")
    stale = path.read_text(encoding="utf-8")
    assert run("clear", "work")[0] == 0
    path.write_text(stale, encoding="utf-8")
    row = doctor.check_audit(account_places, policy(account_places))
    show = pasted_line(["moxi", "browsers", "show", "work"])
    assert (row.state, row.problem, row.fix_words, row.fix_command) == (
        "warn", "A profile's hold file doesn't match what the audit holds",
        f"Check which holds still stand with {show}. It reads the audit and the hold file",
        None)
    assert "not held" in run("show", "work")[1]
    assert "has no hold" in run("clear", "work")[1]
    assert path.read_text(encoding="utf-8") == stale
