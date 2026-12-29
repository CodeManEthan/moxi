"""The lander's notices name a build's level: a member's notice out of the queue or under
a red batch ends with the level it stays at and how its fix is built, or the urgent mark
from before levels, or nothing for a plain build; a red target's notices name the kinds
its fix is commissioned with; the pause names what still lands, in the director's notice
and the queue's view alike; and `finish --urgent` is refused for every build."""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_queue_batch import (  # noqa: F401 -- fixtures
    FULL, OTHER, ROUND, SCOPED, configure, events, fake, join_event, queue, ready, repo,
    round_log_of)
from test_queue_telling import (  # noqa: F401 -- fixtures
    comms, config_text, lander_pass, no_lander_process, told)

from moxi_rounds import (batching, ci, joining, kind_guards, leads, levels, log,
                         queue_file, queue_log, queue_view, settings)
from moxi_rounds.cli import main

SOURCE = Path(__file__).resolve().parents[1]
ONE_FAILS = {"job": "linux", "test": "tests/test_a.py::test_one"}

# -- a member's notice -------------------------------------------------------------------

#: `as_set`s of levels by what they declare, under names the shipped config doesn't use.
BEFORE_ALONE = {"runs": "alone", "lands_while_paused": True, "side": "before"}
BEFORE_BATCHED = {"runs": "batched", "lands_while_paused": False, "side": "before"}
AT_PLAIN = {"runs": "batched", "lands_while_paused": False, "side": "plain"}
NEVER = {"runs": "never", "lands_while_paused": False, "side": "after"}

STAYS_CRITICAL = ("It stays critical (kind red-main, rank 2) until it lands or is "
                  "dropped: queue its fix job with moxi launcher queue add --brief-file "
                  "FILE --round proj1/search --stage B2 --step build, then finish it "
                  "again.")
STAYS_OLD = ("It stays urgent: its next finish joins the queue urgent until it lands or "
             "is dropped; queue its fix job with moxi launcher queue add --urgent.")
RELEASE = ("It is parked (kind backlog): nothing builds its fix until a lead releases it "
           "with moxi rounds mark proj1/search B2 --level LEVEL --reason TEXT.")


def a_member(**given) -> queue_file.Member:
    return queue_file.Member(**{"name": "proj1/search", "stage": "B2", "tip": "t" * 40,
                                "main": None, "urgent": False, "by": "coder",
                                "joined_at": None, "line": 1, **given})


def facts(level=None, kind=None, rank=0, as_set=None, *, urgent_by=None) -> dict:
    record = (None if level is None else
              {"level": level, "kind": kind, "rank": rank, "as_set": as_set or {}})
    return levels.reading(record, urgent_by)


class _Teller:
    def __init__(self):
        self.sent: list[tuple] = []

    def can_receive(self, _name):
        return True

    def tell_many(self, to, about, key, text, **fields):
        self.sent.append((tuple(to), about, key, text, fields))

    def queue_owner(self):
        return "owner-a"


def tell(member, about: str, read) -> tuple:
    """`tell_member` of a pass whose read of the member's round gives `read`, the
    fourth of `people_level`: what it sent."""
    teller = _Teller()
    lead = None if read is None else "lead-a"
    stand_in = SimpleNamespace(
        teller=teller, people_level=lambda _name, _stage: (None, lead, None, read),
        tell_unreached=lambda *_args, **_kwargs: None)
    batching._Pass.tell_member(stand_in, member, about, f"{about}:key", "Said.")
    return teller.sent[0]


BUILDS = {
    "plain": (facts(), ""),
    "plain level with a kind": (facts("normal", "work", 0, AT_PLAIN), ""),
    "a level with a rank": (facts("critical", "red-main", 2, BEFORE_ALONE),
                            " " + STAYS_CRITICAL),
    "old urgent": (facts(urgent_by="fixer"), " " + STAYS_OLD),
    "parked in its batch": (facts("parked", "backlog", 0, NEVER), " " + RELEASE),
    "other names": (facts("rush", "outage", 0, BEFORE_BATCHED),
                    " It stays rush (kind outage) until it lands or is dropped: queue its "
                    "fix job with moxi launcher queue add --brief-file FILE --round "
                    "proj1/search --stage B2 --step build, then finish it again."),
    "a name that reads plain, declared never": (
        facts("normal", "shelved", 0, NEVER),
        " It is normal (kind shelved): nothing builds its fix until a lead releases it "
        "with moxi rounds mark proj1/search B2 --level LEVEL --reason TEXT."),
    "a name that reads urgent, declared plain": (facts("critical", None, 0, AT_PLAIN), ""),
}


@pytest.mark.parametrize("about", batching.STAYING_NOTICES)
@pytest.mark.parametrize("build", list(BUILDS))
def test_each_member_notice_ends_with_the_level_its_build_stays_at(about, build):
    read, added = BUILDS[build]
    to, said_about, key, text, fields = tell(a_member(), about, read)
    assert text == "Said." + added
    assert (to, said_about, key, fields["member"]) == (
        ("lead-a",), about, f"{about}:key", ["proj1/search", "B2"])


def test_the_seven_notices_and_no_landing_say_it():
    assert batching.STAYING_NOTICES == (
        queue_file.EJECTED, queue_file.LEFT, "held", "diagnosis", "halved", "confirmation",
        "blocker")
    assert tell(a_member(), queue_file.LANDED,
                facts("critical", "red-main", 2, BEFORE_ALONE))[3] == "Said."


def test_a_build_whose_round_cant_be_read_keeps_its_level_without_its_kind_and_is_told():
    member = a_member(level="critical", as_set=BEFORE_ALONE, rank=2)
    to, _about, _key, text, fields = tell(member, queue_file.EJECTED, None)
    assert text == ("Said. It stays critical (rank 2) until it lands or is dropped: queue "
                    "its fix job with moxi launcher queue add --brief-file FILE --round "
                    "proj1/search --stage B2 --step build, then finish it again.")
    assert to == () and fields["why_nobody"] == "proj1/search has no lead recorded"
    old = a_member(urgent=True, urgent_by="fixer")
    assert tell(old, "held", None)[3] == "Said. " + STAYS_OLD
    assert tell(a_member(), "held", None)[3] == "Said."
    parked = a_member(level="parked", as_set=NEVER)
    assert tell(parked, "held", None)[3] == (
        "Said. It is parked: nothing builds its fix until a lead releases it with moxi "
        "rounds mark proj1/search B2 --level LEVEL --reason TEXT.")


def test_the_round_says_the_level_over_the_members_own():
    member = a_member(level="priority", as_set=BEFORE_BATCHED, rank=0, urgent=True)
    assert tell(member, "held", facts("critical", "red-main", 2, BEFORE_ALONE))[3] == (
        "Said. " + STAYS_CRITICAL)


def test_the_fix_jobs_line_filled_in_is_one_the_launchers_parser_takes():
    cli = pytest.importorskip("moxi_launcher.cli")
    said = batching.staying(a_member(level="critical", as_set=BEFORE_ALONE, rank=2), None)
    command = re.search(r"moxi launcher (queue add [^,]*), then", said)[1]
    brief_file = r"C:\round work\brief.md"
    words = [brief_file if word == "FILE" else word for word in shlex.split(command)]
    args = cli.build_parser().parse_args(words)
    assert (args.action, args.brief_file, args.round, args.stage, args.step) == (
        "add", brief_file, "proj1/search", "B2", "build")
    assert not args.urgent and args.level is None


def test_an_ejected_member_with_a_level_is_told_it_in_a_lander_pass(
        repo, ready, fake, lander_pass, comms):
    ready()
    ready(OTHER, branch="other", file="secret.txt", joins=False)
    leads.mark(OTHER, "lead-b", by="planner")
    assert main(["mark", OTHER, "B1", "--kind", "low", "--rank", "2", "--reason", "later",
                 "--as", "lead-b"]) == 0
    joining.join(OTHER, "B1", by="coder")
    fake.refusal = "the scan refused: secret.txt holds a key"
    lander_pass()
    assert queue().member(OTHER, "B1").state == queue_file.EJECTED
    notice = comms.to("lead-b")[-1]
    assert notice.startswith(f"{OTHER} B1 was ejected from proj-a's queue: ")
    assert notice.endswith(
        f" It stays low (kind low, rank 2) until it lands or is dropped: queue its fix "
        f"job with moxi launcher queue add --brief-file FILE --round {OTHER} --stage B1 "
        "--step build, then finish it again.")


# -- the red target ----------------------------------------------------------------------

RED_MAIN = ("Commission the fix with --kind red-main (critical), or give it to a build "
            "that is open: moxi rounds mark ROUND B<n> --kind red-main --reason TEXT.")


def kinds_and_levels(kinds: dict, table: dict | None = None) -> dict:
    """Settings as `red_target_fix` reads them: `kinds` and the levels `table`."""
    return {"kinds": kinds, "levels": table or {
        "outage": {"order": 1, "runs": "alone"},
        "rush": {"order": 2, "runs": "batched"},
        "usual": {"order": 3, "runs": "batched", "plain": True},
        "shelf": {"order": 4, "runs": "never"}}}


@pytest.mark.parametrize(("kinds", "table", "said"), [
    ({"fire": {"level": "rush", "needs_target_red": True}, "chore": {"level": "usual"}},
     None, "--kind fire (rush), or give it to a build that is open: moxi rounds mark ROUND "
           "B<n> --kind fire --reason TEXT."),
    ({"chore": {"level": "usual"}, "fire": {"level": "rush", "needs_target_red": True},
      "blaze": {"level": "outage", "needs_target_red": True}},
     None, "--kind fire (rush) or --kind blaze (outage), or give it to a build that is "
           "open: moxi rounds mark ROUND B<n> --kind fire --reason TEXT."),
    ({"chore": {"level": "usual"}, "pager": {"level": "outage"}}, None,
     "--kind pager (outage), or give it to a build that is open: moxi rounds mark ROUND "
     "B<n> --kind pager --reason TEXT."),
    ({"chore": {"level": "usual"}, "soon": {"level": "rush"}, "sooner": {"level": "rush"}},
     None, "--kind soon (rush) or --kind sooner (rush), or give it to a build that is "
           "open: moxi rounds mark ROUND B<n> --kind soon --reason TEXT."),
], ids=["one that needs it red", "two", "none: the level that runs alone",
        "none runs alone: the first level"])
def test_the_red_targets_fix_names_the_kinds_by_what_they_declare(kinds, table, said):
    assert kind_guards.red_target_fix(kinds_and_levels(kinds, table)) == (
        "Commission the fix with " + said)


def test_the_red_targets_fix_of_the_shipped_kinds_and_of_none():
    assert kind_guards.red_target_fix(settings.load()) == RED_MAIN
    assert kind_guards.red_target_fix({"kinds": {}}) is None
    assert kind_guards.red_target_fix({}) is None
    assert kind_guards.red_target_fix(None) is None


@pytest.fixture
def two_landed(repo, ready, fake, lander_pass, write_config, comms):
    """`two_landed(kinds)`: two rounds with leads lead-a and lead-b landed, then main
    read red; `kinds` are `[kinds]` tables written into the config beside the director."""

    def run(kinds: str = "") -> str:
        write_config(config_text(ref=True, table='director = "dir-a"') + kinds)
        ready()
        ready(OTHER, branch="other", file="other.txt")
        leads.mark(ROUND, "lead-a", by="planner")
        leads.mark(OTHER, "lead-b", by="planner")
        fake.main_of = lambda: repo.rev("main")
        fake.landed_word, fake.failed = ci.RED, [ONE_FAILS]
        lander_pass()
        lander_pass()
        assert {queue().member(name, "B1").state for name in (ROUND, OTHER)} == {
            queue_file.LANDED}
        head = repo.rev("main")
        lander_pass(batching.ABSENT_S)
        assert queue().main_at(head)["event"] == queue_file.RED
        return head

    return run


def test_a_red_target_tells_its_owner_and_a_covered_lead_the_kinds_of_the_fix(
        two_landed, comms):
    two_landed()
    owner, covered = (comms.to(lead)[-1].split("\nFull notice: ", 1)[0]
                      for lead in ("lead-a", "lead-b"))
    assert owner.count(RED_MAIN) == 1 and covered.count(RED_MAIN) == 1
    assert owner.endswith(RED_MAIN + " The queue keeps landing builds that add no new "
                          "failure meanwhile.")
    assert "It covers your landing of" in covered and covered.endswith(RED_MAIN)
    assert not any("finish --urgent" in text for *_rest, text in comms.sent)


def test_a_red_target_with_no_owner_session_tells_the_director_the_kinds_once(
        two_landed, comms):
    comms.states.update({"lead-a": "standing", "dir-a": "free"})
    comms.delivery.update({"lead-a": "unbound", "dir-a": "unbound"})
    two_landed()
    notice = comms.to("dir-a")[-1].split("\nFull notice: ", 1)[0]
    assert notice.startswith("For the director of proj-a: main is red at ")
    assert notice.count(RED_MAIN) == 1
    assert notice.endswith("The queue keeps landing builds that add no new failure.")
    assert "finish --urgent" not in notice


def test_a_red_target_names_two_kinds_of_other_names_in_the_configs_order(
        two_landed, comms):
    two_landed('[kinds.chore]\nlevel = "normal"\n'
               '[kinds.fire]\nlevel = "priority"\nneeds_target_red = true\n'
               '[kinds.blaze]\nlevel = "critical"\nneeds_target_red = true\n')
    said = ("Commission the fix with --kind fire (priority) or --kind blaze (critical), or "
            "give it to a build that is open: moxi rounds mark ROUND B<n> --kind fire "
            "--reason TEXT.")
    assert said in comms.to("lead-a")[-1] and said in comms.to("lead-b")[-1]


def test_a_red_target_with_no_kind_that_needs_it_names_the_kinds_that_run_alone(
        two_landed, comms):
    two_landed('[kinds.chore]\nlevel = "normal"\n[kinds.pager]\nlevel = "critical"\n')
    assert ("Commission the fix with --kind pager (critical), or give it to a build that "
            "is open: moxi rounds mark ROUND B<n> --kind pager --reason TEXT."
            in comms.to("lead-a")[-1])


@pytest.mark.parametrize("kind", ["red-main", "flare"])
def test_the_red_targets_mark_line_filled_in_is_taken_while_the_target_reads_red(
        two_landed, ready, comms, tmp_path, kind):
    needs_unblocks = kind == "flare"
    two_landed('[kinds.flare]\nlevel = "priority"\nneeds_target_red = true\n'
               'names_unblocked = true\n' if needs_unblocks else "")
    third = "proj-a/c-round"
    ready(third, branch="third", file="third.txt", joins=False)
    if needs_unblocks:
        log.append(round_log_of(tmp_path, third), "stage.declared",
                   {"id": "B2", "repo": "proj-a", "branch": "next", "after": []},
                   by="planner")
    line = re.search(r"moxi rounds (mark [^.]*)\.", comms.to("lead-a")[-1])[1]
    words = shlex.split(line.replace("ROUND", third).replace("B<n>", "B1")
                        .replace("ITEM", "B2").replace("TEXT", "main-is-red"))
    assert main([*words, "--as", "lead-c"]) == 0
    assert events(tmp_path, third, levels.LEVEL)[-1]["kind"] == kind
    if needs_unblocks:
        assert "--unblocks ITEM --reason" in line


# -- the pause ---------------------------------------------------------------------------

def a_table(**lands: bool) -> tuple[levels.Level, ...]:
    """Levels under names the shipped config doesn't use: `outage` runs alone, `rush` is
    batched before the plain `usual`; each of `lands` sets its `lands_while_paused`."""
    return levels.configured({"levels": {
        "outage": {"order": 1, "runs": "alone",
                   "lands_while_paused": lands.get("outage", False)},
        "rush": {"order": 2, "runs": "batched",
                 "lands_while_paused": lands.get("rush", False)},
        "usual": {"order": 3, "runs": "batched", "plain": True},
        "shelf": {"order": 4, "runs": "never"}}})


@pytest.mark.parametrize(("lands", "old", "said"), [
    ({"outage": True}, False, "builds at outage"),
    ({"outage": True}, True, "builds at outage and those marked urgent before levels"),
    ({"outage": True, "rush": True}, False, "builds at outage or rush"),
    ({"outage": True, "rush": True}, True,
     "builds at outage or rush and those marked urgent before levels"),
    ({}, False, None),
    ({}, True, "builds marked urgent before levels"),
], ids=["one", "one, old urgent", "two", "two, old urgent", "none", "none, old urgent"])
def test_what_still_lands_while_paused_is_read_from_what_the_levels_declare(
        lands, old, said):
    found = queue_file.fold("proj-a", [
        join_event("p/plain"), *([join_event("p/old", urgent=True)] if old else []),
        {"event": queue_file.PAUSED, "reason": "a pause"}], levels=a_table(**lands))
    assert queue_view.still_lands(found) == said
    fix = next(one for one in queue_view.lines(found, lander_runs=False)
               if one.startswith("  fix: "))
    assert fix == ("  fix: moxi rounds queue --repo proj-a --resume, once that is dealt "
                   "with" + ("" if said is None else f"; {said} still land meanwhile"))


@pytest.mark.parametrize(("lands", "level", "as_set", "old", "takes", "said"), [
    ({}, "rush", BEFORE_BATCHED | {"lands_while_paused": True}, False, True,
     "builds set to land while paused before the levels changed (p/search B1)"),
    ({"rush": True}, "rush", BEFORE_BATCHED, False, False,
     "builds at rush (not p/search B1, set before the levels changed)"),
    ({"rush": True}, "retired", BEFORE_BATCHED | {"lands_while_paused": True}, True, True,
     "builds at rush and those set to land while paused before the levels changed "
     "(p/search B1) and those marked urgent before levels"),
    ({"rush": True}, "rush", NEVER, False, False,
     "builds at rush (not p/search B1, set before the levels changed)"),
    ({"rush": True}, "rush", BEFORE_BATCHED | {"keeps_urgent_place": True}, False, True,
     "builds at rush and those marked urgent before levels"),
], ids=["flag off", "flag on", "renamed, old urgent", "saved never", "saved urgent place"])
def test_what_still_lands_while_paused_accounts_for_saved_levels(
        lands, level, as_set, old, takes, said):
    member = join_event("p/search") | {"level": level, "as_set": as_set}
    found = queue_file.fold("proj-a", [
        member, *([join_event("p/old", urgent=True)] if old else []),
        {"event": queue_file.PAUSED, "reason": "a pause"}], levels=a_table(**lands))
    assert batching._takes_now(found, found.member("p/search", "B1"), idle=True) is takes
    if old:
        assert batching._takes_now(found, found.member("p/old", "B1"), idle=True)
    assert queue_view.still_lands(found) == said


#: `[levels]` and `[kinds]` under other names, with no level that lands while paused.
NO_PAUSED_LEVEL = ('[levels.outage]\norder = 1\nruns = "alone"\n'
                   '[levels.usual]\norder = 2\nruns = "batched"\nplain = true\n'
                   '[levels.shelf]\norder = 3\nruns = "never"\n'
                   '[kinds.chore]\nlevel = "usual"\n')


@pytest.mark.parametrize(("table", "old", "said"), [
    ("", False, "Only builds at critical land"),
    ("", True, "Only builds at critical and those marked urgent before levels land"),
    (NO_PAUSED_LEVEL, False, "No build lands"),
    (NO_PAUSED_LEVEL, True, "Only builds marked urgent before levels land"),
], ids=["shipped", "shipped, old urgent", "none lands", "none lands, old urgent"])
def test_the_pauses_notice_and_the_queues_line_say_the_same(
        repo, ready, fake, lander_pass, comms, write_config, table, old, said):
    write_config(config_text(table='director = "dir-a"') + table)
    ready(joins=not old)
    if old:
        joining.join(ROUND, "B1", by="fixer", urgent=True)
    fake.refusal = "the network is down"
    lander_pass()
    lander_pass()
    assert queue().paused is not None
    notice = comms.to("dir-a")[-1]
    assert f". {said} until it is resumed: moxi rounds queue --repo proj-a --resume" in notice
    lands = queue_view.still_lands(queue())
    fix = next(one for one in queue_view.lines(queue(), lander_runs=False)
               if one.startswith("  fix: "))
    if lands is None:
        assert said == "No build lands" and fix.endswith("once that is dealt with")
    else:
        assert said == f"Only {lands} land" and fix.endswith(f"; {lands} still land meanwhile")
    assert "urgent members" not in notice + fix


# -- finish takes no --urgent ------------------------------------------------------------

def written(tmp_path) -> tuple:
    """What is written: the queue file's events and the round's log."""
    return (queue().events, log.read_round(round_log_of(tmp_path, ROUND)))


def refused(capsys, *args: str) -> tuple[str, str]:
    """`finish ROUND B1 --urgent` (and `args`) refused, exit 3: its unmet line and its
    `run:` line."""
    capsys.readouterr()
    assert main(["finish", ROUND, "B1", "--urgent", *args]) == 3
    err = capsys.readouterr().err
    run = next(line.strip() for line in err.splitlines() if line.strip().startswith("run:"))
    return err, run[len("run: "):]


MARK = f"moxi rounds mark {ROUND} B1 --level LEVEL --reason TEXT"
TAKES_NO = ("finish takes no --urgent: a build's level says how urgent it is, and it "
            "changes by mark")


def taken(command: str, *, level: str = "priority") -> list[str]:
    return shlex.split(command.replace("LEVEL", level).replace("TEXT", "sooner"))[2:]


def test_finish_urgent_is_refused_for_a_plain_build_writing_nothing(
        repo, ready, capsys, tmp_path):
    ready(joins=False)
    before = written(tmp_path)
    err, run = refused(capsys)
    assert TAKES_NO in err and run == MARK
    assert written(tmp_path) == before and queue().events == []
    assert main([*taken(run), "--as", "lead"]) == 0
    assert levels.of_build(_state(tmp_path), "B1")["level"] == "priority"


def test_finish_urgent_is_refused_for_a_build_with_a_level(repo, ready, capsys, tmp_path):
    ready(joins=False)
    assert main(["mark", ROUND, "B1", "--level", "priority", "--reason", "x",
                 "--as", "lead"]) == 0
    before = written(tmp_path)
    err, run = refused(capsys)
    assert "B1 has a level on record (priority); a level changes by mark" in err
    assert run == MARK and written(tmp_path) == before
    assert main([*taken(run, level="low"), "--as", "lead"]) == 0


def test_finish_urgent_is_refused_for_an_old_urgent_build_and_a_plain_finish_joins_urgent(
        repo, ready, capsys, tmp_path):
    ready(joins=False)
    joining.join(ROUND, "B1", by="fixer", urgent=True)
    joining.leave(ROUND, "B1", by="lead")
    before = written(tmp_path)
    err, run = refused(capsys, "--leave")
    assert ("B1 is marked urgent already, and stays so until it lands or is dropped: "
            "finish it with no flag") in err
    assert run == f"moxi rounds finish {ROUND} B1" and written(tmp_path) == before
    assert main(shlex.split(run)[2:]) == 0
    out = capsys.readouterr().out
    assert "urgent (the build is marked urgent until it lands or is dropped)" in out
    assert events(tmp_path, ROUND, queue_log.JOINED)[-1]["urgent"] is True
    assert queue().member(ROUND, "B1").old_urgent


def test_finish_urgent_is_refused_where_the_repo_lands_by_finish(
        repo, ready, capsys, tmp_path, write_config):
    ready(joins=False)
    write_config(f"[projects.proj-a]\nland = \"finish\"\n"
                 f"check = {{ command = {json.dumps(FULL)}, "
                 f"scoped = {json.dumps(SCOPED)} }}\n")
    before = written(tmp_path)
    err, run = refused(capsys)
    assert TAKES_NO in err and run == MARK and written(tmp_path) == before
    assert main([*taken(run), "--as", "lead"]) == 0


def test_finish_keeps_urgent_out_of_its_usage_and_help(capsys):
    try:
        main(["finish", "--help"])
    except SystemExit:
        pass
    out = capsys.readouterr().out
    assert "--leave" in out and "--urgent" not in out


def _state(tmp_path):
    from moxi_rounds import state as states

    return states.fold(log.read_round(round_log_of(tmp_path, ROUND)))


# -- the words in the source -------------------------------------------------------------

def test_no_text_of_the_package_tells_anyone_to_run_finish_urgent():
    found = []
    for path in sorted([*(SOURCE / "src").rglob("*.py"), *(SOURCE / "src").rglob("*.toml"),
                        SOURCE / "README.md"]):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "finish --urgent" in line or re.search(r"finish \[.*--urgent", line):
                found.append((path.relative_to(SOURCE).as_posix(), number, line.strip()))
    assert [(where, line) for where, _number, line in found] == [
        ("README.md", "a log from before levels, made there by `finish --urgent`, and "
                      "nothing rewrites one. A"),
        ("src/moxi_rounds/cli.py",
         '"""Refuse `finish --urgent`, for every build: a build\'s level says how urgent it is,'),
        ("src/moxi_rounds/events.py",
         "# The build was marked urgent by `by` at `tip`, by a `finish --urgent` from before"),
    ]
