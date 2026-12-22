"""`moxi cloud triggers check`: each line kind, who hears it, told once, the before-gate
count, a ledger not fed, the refusals since the last check, and the settings."""

from __future__ import annotations

import json
import types

import pytest
from moxi import files
from moxi.config import ConfigError
from moxi.paths import Layout

from moxi_cloud import cli, gate, ledger, settings, trigger_check, triggers

LINE = "round acme/gate   stage B2   flow full"
GATE_ON = "2026-12-09T05:00:00Z"


def write_config(text):
    path = Layout("cloud").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture(autouse=True)
def config():
    write_config('loadout_repo = "acme/loadout"\n[triggers_check]\ntell = ["ops"]\n')


class Teller:
    """comms' teller stood in for: each tell and retry, kept."""

    def __init__(self, *, broken=False):
        self.calls, self.retries, self.broken = [], [], broken

    def tell(self, module, name, key, to, text):
        if self.broken:
            raise ValueError("comms said no")
        self.calls.append((module, name, key, tuple(to), text))
        return types.SimpleNamespace(lines=lambda: (f"told {', '.join(to)}",))

    def retry_told(self, module, *, prefix=None):
        self.retries.append((module, prefix))
        return ()


@pytest.fixture
def teller(monkeypatch):
    found = Teller()
    monkeypatch.setattr(trigger_check, "comms_api", lambda: found)
    return found


def trigger(n, brief, repos, *, made="2026-12-09T06:00:00Z", name=None):
    return {"id": f"trig_{n}", "name": name or f"task {n}", "created_at": made,
            "created_via": "api", "job_config": {"ccr": {
                "environment_id": "env_1",
                "events": [{"data": {"message": {"content": brief}}}],
                "session_context": {"sources": [
                    {"git_repository": {"url": f"https://github.com/{repo}"}}
                    for repo in repos]}}}}


def listed(*found):
    ledger.record("list", {"status": 200, "json": json.dumps({"data": list(found)})})


def gate_on(since=GATE_ON):
    path = gate.state_dir() / gate.ROUND_ON
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"since": since}) + "\n")


def admit(brief, *, lead="gate-lead", session="sess-7"):
    gate.record(triggers.Verdict(triggers.ADMITTED, admission=triggers.Admission(
        brief_hash=triggers.brief_hash(brief), round="acme/gate", stage="B2", flow="full",
        state="building", repo="api", github="acme/api", lead=lead,
        repos=("acme/api",))), via=gate.VIA_TRIGGER, session=session, trigger="task")


def refuse(session, name="task"):
    gate.record(triggers.Verdict(triggers.REFUSED, ("no line",)), via=gate.VIA_TRIGGER,
                session=session, trigger=name)


def run(**kw):
    said = []
    done = trigger_check.run(say=said.append, **kw)
    return done, said


def kinds(done):
    return [line.kind for line in done.shown]


# -- each line kind --------------------------------------------------------------------

def test_each_kind_is_found_and_told_to_who_hears_it(teller):
    gate_on()
    admitted = f"{LINE}\nBuild it."
    admit(admitted)
    listed(trigger(1, "Fix the bug.", ["acme/api", "acme/loadout"]),
           trigger(2, "Not a build: a weekly report", ["acme/api"]),
           trigger(3, admitted, ["acme/api", "acme/loadout"]),
           trigger(4, "Read the notes.", ["acme/loadout"]))
    refuse("sess-9")
    refuse("sess-9", "other")
    done, said = run()
    assert kinds(done) == ["skipped-round", "not-a-build", "admitted", "refusals"]
    skipped, not_build, admitted_line, refusals = done.shown
    assert skipped.key[:3] == ("triggers", "skipped-round", "trig_1")
    assert skipped.to == ("ops",) and "task 1 (trig_1) attaches acme/api, acme/loadout" \
        in skipped.text and "via api" in skipped.text
    assert not_build.to == ("ops",) and "says `Not a build: a weekly report`" in not_build.text
    assert admitted_line.to == ("gate-lead",)
    assert "admitted on acme/gate B2" in admitted_line.text
    assert "sent by session sess-7" in admitted_line.text
    assert refusals.key[:3] == ("triggers", "refusals", "sess-9")
    assert "refused 2 calls from session sess-9" in refusals.text
    assert "triggers named: other, task" in refusals.text
    assert [(c[0], c[1], c[3]) for c in teller.calls] == [
        ("cloud", "cloud", ("ops",)), ("cloud", "cloud", ("ops",)),
        ("cloud", "cloud", ("gate-lead",)), ("cloud", "cloud", ("ops",))]
    assert teller.retries == [("cloud", ("triggers",))]
    assert "  told ops" in said


def test_a_trigger_attaching_only_data_repos_with_no_line_is_not_told(teller):
    gate_on()
    listed(trigger(4, "Read the notes.", ["acme/loadout"]))
    done, _ = run()
    assert done.shown == [] and done.lines == ()


def test_a_brief_with_both_lines_is_a_build(teller):
    gate_on()
    listed(trigger(5, f"{LINE}\nNot a build: just looking", ["acme/api"]))
    done, _ = run()
    assert kinds(done) == ["skipped-round"]


# -- once each -------------------------------------------------------------------------

def test_each_line_is_told_once_and_all_prints_them_again_without_telling(teller):
    gate_on()
    listed(trigger(1, "Fix the bug.", ["acme/api"]))
    first, _ = run()
    assert kinds(first) == ["skipped-round"]
    listed(trigger(1, "Fix the bug.", ["acme/api"]))
    second, said = run()
    assert second.shown == [] and said == ["nothing new (1 line shown before; --all "
                                           "prints them)"]
    third, said = run(show_all=True)
    assert third.shown == [] and len(said) == 1 and said[0].startswith("skipped round:")
    assert len(teller.calls) == 1


def test_a_trigger_given_a_new_brief_is_a_new_line(teller):
    gate_on()
    listed(trigger(1, "Fix the bug.", ["acme/api"]))
    run()
    listed(trigger(1, "Fix the other bug.", ["acme/api"]))
    done, _ = run()
    assert kinds(done) == ["skipped-round"] and len(teller.calls) == 2


def test_a_tell_that_raises_is_tried_again_at_the_next_check(monkeypatch):
    broken = Teller(broken=True)
    monkeypatch.setattr(trigger_check, "comms_api", lambda: broken)
    gate_on()
    listed(trigger(1, "Fix the bug.", ["acme/api"]))
    done, said = run()
    assert done.shown == [] and [line.kind for line, _ in done.failed] == ["skipped-round"]
    assert "  not told: ValueError: comms said no" in said
    working = Teller()
    monkeypatch.setattr(trigger_check, "comms_api", lambda: working)
    done, _ = run()
    assert kinds(done) == ["skipped-round"] and len(working.calls) == 1


def test_without_comms_each_line_is_printed_once(monkeypatch):
    monkeypatch.setattr(trigger_check, "comms_api", lambda: None)
    gate_on()
    listed(trigger(1, "Fix the bug.", ["acme/api"]))
    done, said = run()
    assert kinds(done) == ["skipped-round"]
    assert said[1] == "  printed only: comms is not installed"
    again, _ = run()
    assert again.shown == []


def test_with_no_one_to_tell_a_line_is_printed_only(teller):
    write_config('[triggers_check]\ntell = []\n')
    gate_on()
    listed(trigger(1, "Fix the bug.", ["acme/api"]))
    admit("x", lead=None)
    listed(trigger(1, "Fix the bug.", ["acme/api"]), trigger(2, "x", ["acme/api"]))
    done, said = run()
    assert kinds(done) == ["skipped-round", "admitted"]
    assert said.count("  printed only: no one to tell") == 2 and teller.calls == []


# -- the before-gate count -------------------------------------------------------------

def test_builds_made_before_the_gate_get_one_counting_line_once(teller):
    gate_on()
    listed(trigger(1, "a", ["acme/api"], made="2026-12-08T20:00:00Z"),
           trigger(2, "b", ["acme/api"], made="2026-12-08T21:00:00.123456Z"),
           trigger(3, "c", ["acme/api"], made="2026-12-09T06:00:00Z"),
           trigger(4, "Not a build: d", ["acme/api"], made="2026-12-08T20:00:00Z"))
    done, _ = run()
    assert kinds(done) == ["skipped-round", "before-gate", "not-a-build"]
    count = done.shown[1]
    assert count.key == ("triggers", "before-gate", GATE_ON)
    assert count.text.startswith("skipped round: 2 cloud builds with no admission were "
                                 "made before the trigger gate's round half was first on")
    assert "trig_3" in done.shown[0].text
    listed(trigger(5, "e", ["acme/api"], made="2026-12-08T22:00:00Z"))
    again, _ = run()
    assert again.shown == []


def test_while_the_round_half_never_was_on_a_growing_count_is_told(teller):
    listed(trigger(1, "a", ["acme/api"]), trigger(2, "b", ["acme/api"], made="soon"))
    done, _ = run()
    assert kinds(done) == ["before-gate"]
    assert done.shown[0].key == ("triggers", "before-gate", "never-on", "2")
    assert "has never judged a call" in done.shown[0].text

    listed(trigger(1, "a", ["acme/api"]), trigger(2, "b", ["acme/api"], made="soon"),
           trigger(3, "c", ["acme/api"]))
    again, _ = run()
    assert kinds(again) == ["before-gate"]
    assert again.shown[0].key == ("triggers", "before-gate", "never-on", "3")
    assert "3 cloud builds" in again.shown[0].text


def test_a_build_made_at_a_time_that_doesnt_read_is_told_alone(teller):
    gate_on()
    listed(trigger(1, "a", ["acme/api"], made="soon"))
    done, _ = run()
    assert kinds(done) == ["skipped-round"]
    assert "at a time the ledger doesn't hold" in done.shown[0].text


# -- not fed ---------------------------------------------------------------------------

def test_a_ledger_no_list_ever_fed_says_so(teller):
    done, _ = run()
    assert kinds(done) == ["not-fed"]
    assert done.shown[0].key == ("triggers", "not-fed", "fresh", "never")
    assert "no RemoteTrigger list page has fed the trigger ledger ever" \
        in done.shown[0].text
    assert "returns only the newest page" in done.shown[0].text


def test_a_feeding_list_older_than_fresh_s_says_not_fed_once_for_that_time(teller):
    write_config('[triggers_check]\ntell = ["ops"]\nfresh_s = 60\n')
    listed()
    at = ledger.read().last_list
    last = trigger_check._epoch(at)
    fresh, _ = run(now=last + 30)
    assert fresh.shown == []
    stale, _ = run(now=last + 90)
    assert kinds(stale) == ["not-fed"]
    assert stale.shown[0].key == ("triggers", "not-fed", "fresh", at)
    assert "fresh for 1m)" in stale.shown[0].text
    again, _ = run(now=last + 120)
    assert again.shown == []


def test_each_list_page_that_did_not_feed_is_told_even_after_a_later_page_fed(teller):
    one = trigger(1, "Read the notes.", ["acme/loadout"])
    ledger.record("list", {"data": [one], "has_more": True})
    rows = [json.loads(raw) for raw in ledger.path().read_text().splitlines()]
    gap_at = next(line["at"] for line in rows if line["kind"] == "list")
    ledger.record("list", {"data": [one], "has_more": False})
    fed_at = ledger.read().last_list

    done, _ = run(now=trigger_check._epoch(fed_at) + 30)

    assert kinds(done) == ["not-fed"]
    assert done.shown[0].key == ("triggers", "not-fed", "list", gap_at)
    assert "did not prove a continuous newest-first page" in done.shown[0].text
    assert "returns only the newest page" in done.shown[0].text
    again, _ = run(now=trigger_check._epoch(fed_at) + 40)
    assert again.shown == []


def test_a_gap_line_and_freshness_line_at_the_same_time_have_distinct_keys(
        teller, monkeypatch):
    write_config('loadout_repo = "acme/loadout"\n[triggers_check]\n'
                 'tell = ["ops"]\nfresh_s = 60\n')
    at = "2026-12-09T06:00:00Z"
    monkeypatch.setattr(ledger, "_stamp", lambda: at)
    one = trigger(1, "Read the notes.", ["acme/loadout"])
    ledger.record("list", {"data": [one], "has_more": True})
    ledger.record("list", {"data": [one], "has_more": False})

    done, _ = run(now=trigger_check._epoch(at) + 90)

    lines = [line for line in done.shown if line.kind == "not-fed"]
    assert [line.key for line in lines] == [
        ("triggers", "not-fed", "list", at),
        ("triggers", "not-fed", "fresh", at),
    ]
    assert len(teller.calls) == 2


# -- refusals --------------------------------------------------------------------------

def test_refusals_are_counted_since_the_last_check(teller):
    refuse("sess-1")
    refuse("sess-2")
    first, _ = run()
    assert [line.key[2] for line in first.shown if line.kind == "refusals"] == [
        "sess-1", "sess-2"]
    refuse("sess-1")
    second, _ = run()
    [line] = [line for line in second.shown if line.kind == "refusals"]
    assert line.key[2] == "sess-1" and "refused 1 call from session sess-1" in line.text
    third, _ = run()
    assert [line for line in third.shown if line.kind == "refusals"] == []


def test_a_refusals_tell_that_raises_is_tried_again_at_the_next_check(monkeypatch):
    listed()
    refuse("sess-1")
    monkeypatch.setattr(trigger_check, "comms_api", lambda: Teller(broken=True))
    first, _ = run()
    assert [line.kind for line, _ in first.failed] == ["refusals"]

    working = Teller()
    monkeypatch.setattr(trigger_check, "comms_api", lambda: working)
    second, _ = run()
    assert kinds(second) == ["refusals"] and len(working.calls) == 1


def test_a_told_session_advances_while_another_refusals_tell_retries(monkeypatch):
    class FailsSess2(Teller):
        def tell(self, module, name, key, to, text):
            if key[2] == "sess-2":
                raise ValueError("comms said no")
            return super().tell(module, name, key, to, text)

    listed()
    refuse("sess-1")
    refuse("sess-2")
    first_teller = FailsSess2()
    monkeypatch.setattr(trigger_check, "comms_api", lambda: first_teller)
    first, _ = run()
    assert [line.key[2] for line in first.shown if line.kind == "refusals"] == ["sess-1"]
    assert [line.key[2] for line, _ in first.failed] == ["sess-2"]

    refuse("sess-1")
    working = Teller()
    monkeypatch.setattr(trigger_check, "comms_api", lambda: working)
    second, _ = run()
    assert [line.key[2] for line in second.shown if line.kind == "refusals"] == [
        "sess-2", "sess-1"]
    assert len(working.calls) == 2


def test_refusals_sharing_a_second_with_the_last_counted_are_not_lost():
    records = [{"at": "2026-12-09T06:00:00Z", "session": "a"},
               {"at": "2026-12-09T06:00:01Z", "session": "a"},
               {"at": "2026-12-09T06:00:01Z", "session": "b"}]
    counted, through = trigger_check._refusals(records[:2], None)
    assert [(session, len(ones), first) for session, ones, first in counted] == [
        ("a", 2, "2026-12-09T06:00:00Z#1")]
    assert through == ("2026-12-09T06:00:01Z", 1)
    counted, through = trigger_check._refusals(records, through)
    assert [(session, len(ones), first) for session, ones, first in counted] == [
        ("b", 1, "2026-12-09T06:00:01Z#2")]
    assert through == ("2026-12-09T06:00:01Z", 2)
    assert trigger_check._refusals(records, through) == ([], None)


# -- the run around it -------------------------------------------------------------------

def test_the_record_and_the_lock_live_in_the_gates_records_dir(teller):
    gate_on()
    listed(trigger(1, "a", ["acme/api"]))
    run()
    held = json.loads((gate.state_dir() / "check.json").read_text())
    assert held["shown"][0][:3] == ["triggers", "skipped-round", "trig_1"]
    assert (gate.state_dir() / "check.lock").exists()


def test_the_cli_runs_the_check_and_refuses_bad_settings(teller, capsys):
    gate_on()
    listed(trigger(1, "a", ["acme/api"]))
    assert cli.main(["triggers", "check"]) == 0
    assert capsys.readouterr().out.startswith("skipped round: the cloud trigger task 1")
    assert cli.main(["triggers", "check", "--all"]) == 0
    assert capsys.readouterr().out.startswith("skipped round:")
    write_config('[triggers_check]\nfresh_s = 0\n')
    assert cli.main(["triggers", "check"]) == 1
    assert "triggers_check.fresh_s" in capsys.readouterr().err


def test_the_check_help_names_both_not_fed_lines(capsys):
    with pytest.raises(SystemExit) as caught:
        cli.main(["triggers", "check", "--help"])
    assert caught.value.code == 0
    shown = " ".join(capsys.readouterr().out.split())
    assert "each RemoteTrigger list page that did not feed the ledger" in shown
    assert "when no page fed it within triggers_check.fresh_s" in shown


def test_the_cli_says_when_another_check_holds_the_lock(monkeypatch, capsys):
    def held(**_kw):
        raise files.LockTimeout(gate.state_dir() / "check.lock", 4242)

    monkeypatch.setattr(trigger_check, "run", held)
    assert cli.main(["triggers", "check"]) == files.LockTimeout.exit_code
    assert "another check is running" in capsys.readouterr().err


# -- the settings ----------------------------------------------------------------------

def test_the_check_settings_default_and_refuse_bad_values():
    write_config("")
    found = settings.read()
    assert found.check_tell == () and found.check_fresh_s == 3600
    for text, key in (('[triggers_check]\ntell = ["a b"]\n', "triggers_check.tell"),
                      ('[triggers_check]\ntell = ["a,b"]\n', "triggers_check.tell"),
                      ('[triggers_check]\nfresh_s = -1\n', "triggers_check.fresh_s")):
        with pytest.raises(ConfigError) as caught:
            settings.check(text)
        assert caught.value.key == key
    settings.check('[triggers_check]\ntell = ["claude-app"]\nfresh_s = 600\n')
