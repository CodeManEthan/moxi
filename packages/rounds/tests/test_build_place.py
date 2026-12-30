"""Whether a build fits a cloud session, and where it would be placed now: each line of
the fit, a brief not yet given, the week's stop as usage answers it, and the neighbours
missing. No test reads a real account: usage and cloud are stood in for here."""

from __future__ import annotations

import json
import time
from contextlib import closing
from types import SimpleNamespace

import pytest

from moxi.store import connect_read_only

from moxi_rounds import build_place, cloud_send, settings

#: A stage that declares nothing that keeps it here.
PLAIN = SimpleNamespace(systems=(), touches=())
#: A brief small enough, of one slice.
SMALL = build_place.Brief(slices=1, chars=1000)


def table(**keys) -> dict:
    """A `cloud_build` table with its defaults, a cloud task named, and `keys`."""
    return {**settings.CLOUD_BUILD_KEYS, "start": "build", **keys}


class Usage:
    """usage's API as `week_of` reads it: one `room` answer, the calls it was asked,
    and the `pull` each was given."""

    def __init__(self, *, has_room=True, reason="under", used_percent=40.0, raises=None):
        self.answer = SimpleNamespace(has_room=has_room, reason=reason,
                                      used_percent=used_percent)
        self.raises = raises
        self.calls = []
        self.pulls = []

    def room(self, harness, rule=None, *, usage_account=None, now=None, pull=True):
        self.calls.append((harness, rule, usage_account))
        self.pulls.append(pull)
        if self.raises is not None:
            raise self.raises
        return self.answer


@pytest.fixture
def neighbours(monkeypatch):
    """Stands cloud and usage in for `moxi.modules.load`, every other module loading as
    it does: each name's found entry is set on the returned mapping, present by
    default."""
    found = {"cloud": SimpleNamespace(ok=True, api=SimpleNamespace(), state="present",
                                      reason=""),
             "usage": SimpleNamespace(ok=True, api=Usage(), state="present", reason="")}
    asked = []
    real = build_place.modules.load

    def load(name, *, interface=None):
        if name not in ("cloud", "usage"):
            return real(name, interface=interface)
        asked.append((name, interface))
        return found[name]

    monkeypatch.setattr(build_place.modules, "load", load)
    found["asked"] = asked
    return found


def absent(name):
    return SimpleNamespace(ok=False, api=None, state="absent",
                           reason=f"moxi-{name} is not installed")


# -- the settings --------------------------------------------------------------------------

def test_cloud_build_reads_every_key_at_its_default_when_unset():
    read = settings.load()
    assert settings.cloud_build(read, "proj-a") == {
        "start": "", "at_once": 2, "week_stop": 0, "account": "", "wait_s": 14400,
        "branch": "claude/cloud-build-{slug}-{stage}", "push_env": {}, "slices_max": 0,
        "not_touches": ()}


def test_a_projects_cloud_build_keys_are_read_over_the_defaults(write_config):
    write_config('[projects.proj-a]\n'
                 'cloud_build = { start = "build", at_once = 6, week_stop = 75, '
                 'account = "backup", not_touches = ["harness"] }\n')
    read = settings.cloud_build(settings.load(), "proj-a")
    assert (read["start"], read["at_once"], read["week_stop"], read["account"],
            read["not_touches"], read["wait_s"]) == ("build", 6, 75, "backup",
                                                     ["harness"], 14400)


@pytest.mark.parametrize(("body", "key", "words"), [
    ('cloud_build = "build"', "cloud_build", "is not a table"),
    ('cloud_build = { base_refs = ["main"] }', "cloud_build.base_refs",
     "is not a key of cloud_build"),
    ("cloud_build = { start = 3 }", "cloud_build.start", "not a cloud task"),
    ("cloud_build = { at_once = 0 }", "cloud_build.at_once", "1 or more"),
    ("cloud_build = { week_stop = 101, account = \"a\" }", "cloud_build.week_stop",
     "from 0 to 100"),
    ("cloud_build = { week_stop = 75 }", "cloud_build.week_stop", "names no account"),
    ("cloud_build = { account = 1 }", "cloud_build.account", "usage account"),
    ("cloud_build = { wait_s = 0 }", "cloud_build.wait_s", "above 0"),
    ("cloud_build = { wait_s = nan }", "cloud_build.wait_s", "finite number of seconds"),
    ("cloud_build = { wait_s = inf }", "cloud_build.wait_s", "finite number of seconds"),
    ("cloud_build = { wait_s = -inf }", "cloud_build.wait_s",
     "finite number of seconds"),
    ("cloud_build = { week_stop = nan, account = \"a\" }", "cloud_build.week_stop",
     "from 0 to 100"),
    ("cloud_build = { week_stop = inf, account = \"a\" }", "cloud_build.week_stop",
     "from 0 to 100"),
    ("cloud_build = { week_stop = -inf, account = \"a\" }", "cloud_build.week_stop",
     "from 0 to 100"),
    ('cloud_build = { branch = "claude/b-{tip8}" }', "cloud_build.branch",
     "which no build fills in"),
    ('cloud_build = { branch = "ci/{slug}" }', "cloud_build.branch",
     "another workflow"),
    ('cloud_build = { push_env = { "A=B" = "c" } }', "cloud_build.push_env",
     "environment variables"),
    ("cloud_build = { slices_max = -1 }", "cloud_build.slices_max", "0 or more"),
    ('cloud_build = { not_touches = ["windows"] }', "cloud_build.not_touches",
     "fleet, harness, outside"),
])
def test_a_bad_cloud_build_is_refused_naming_its_key(body, key, words):
    from moxi import config

    with pytest.raises(config.ConfigError) as caught:
        settings.check_text(f"[projects.proj-a]\n{body}\n")
    assert caught.value.key == f"projects.proj-a.{key}"
    assert words in f"{caught.value.problem} {caught.value.fix}"


def test_a_whole_cloud_build_passes_the_check():
    assert settings.check_text(
        '[projects.proj-a]\ncloud_build = { start = "build", at_once = 6, week_stop = 75, '
        'account = "backup", wait_s = 3600, branch = "claude/b-{project}-{slug}-{stage}", '
        'push_env = { A = "b" }, slices_max = 3, not_touches = ["fleet", "outside"] }\n'
    ) is None


# -- the lines of the fit, in order ----------------------------------------------------------

def test_with_start_empty_every_build_is_placed_here_for_that_reason(neighbours):
    found = build_place.where_now(table(start=""), PLAIN, pull=False, brief=SMALL)
    assert (found.place, found.fit.line) == (build_place.HERE, 1)
    assert "sets no cloud_build.start" in found.why
    assert neighbours["asked"] == []


@pytest.mark.parametrize("cloud", [
    absent("cloud"),
    SimpleNamespace(ok=False, api=None, state="broken",
                    reason="moxi-cloud 0.1.0 offers interfaces {1, 2}; the caller speaks 3"),
])
def test_without_a_cloud_that_offers_its_interface_nothing_fits(neighbours, cloud):
    neighbours["cloud"] = cloud
    found = build_place.where_now(table(), PLAIN, pull=False, brief=SMALL)
    assert (found.place, found.fit.line) == (build_place.HERE, 1)
    assert cloud.reason in found.why
    assert ("cloud", build_place.CLOUD_INTERFACE) in neighbours["asked"]


def test_the_cloud_is_asked_at_the_checks_own_interface():
    assert build_place.CLOUD_INTERFACE == cloud_send.CLOUD_INTERFACE


def test_a_stage_that_targets_a_system_is_built_here(neighbours):
    stage = SimpleNamespace(systems=("windows",), touches=())
    found = build_place.fit_of(table(), stage, brief=SMALL)
    assert (found.fits, found.line) == (False, 2)
    assert "targets windows" in found.why


def test_a_stage_touching_a_word_of_not_touches_is_built_here(neighbours):
    stage = SimpleNamespace(systems=(), touches=("fleet", "harness"))
    assert build_place.fit_of(table(not_touches=["outside"]), stage, brief=SMALL).fits
    found = build_place.fit_of(table(not_touches=["harness"]), stage, brief=SMALL)
    assert (found.fits, found.line) == (False, 3)
    assert "touches harness" in found.why


def test_a_brief_of_more_slices_than_slices_max_is_built_here(neighbours):
    brief = build_place.Brief(slices=3, chars=1000)
    assert build_place.fit_of(table(slices_max=0), PLAIN, brief=brief).fits
    assert build_place.fit_of(table(slices_max=3), PLAIN, brief=brief).fits
    found = build_place.fit_of(table(slices_max=2), PLAIN, brief=brief)
    assert (found.fits, found.line) == (False, 4)
    assert "3 slices, more than cloud_build.slices_max (2)" in found.why


def test_a_build_marked_here_is_built_here(neighbours):
    found = build_place.fit_of(table(), PLAIN, brief=SMALL, marked_here=True)
    assert (found.fits, found.line, found.why) == (False, 5, "it was marked to build here")


def test_a_brief_longer_than_the_limit_is_built_here(neighbours):
    at = build_place.Brief(slices=1, chars=build_place.BRIEF_CHARS_MAX)
    assert build_place.fit_of(table(), PLAIN, brief=at).fits
    over = build_place.Brief(slices=1, chars=build_place.BRIEF_CHARS_MAX + 1)
    found = build_place.fit_of(table(), PLAIN, brief=over)
    assert (found.fits, found.line) == (False, 6)
    assert "60,001 characters, more than 60,000" in found.why


def test_the_first_line_that_holds_is_the_reason(neighbours):
    stage = SimpleNamespace(systems=("macos",), touches=("harness",))
    over = build_place.Brief(slices=9, chars=build_place.BRIEF_CHARS_MAX + 1)
    found = build_place.fit_of(table(not_touches=["harness"], slices_max=1), stage,
                               brief=over, marked_here=True)
    assert found.line == 2
    found = build_place.fit_of(table(not_touches=["harness"], slices_max=1), PLAIN,
                               brief=over, marked_here=True)
    assert found.line == 4


def test_with_no_brief_the_lines_that_read_it_are_not_known(neighbours):
    found = build_place.fit_of(table(), PLAIN)
    assert (found.fits, found.unknown) == (True, (6,))
    found = build_place.fit_of(table(slices_max=2), PLAIN)
    assert found.unknown == (4, 6)
    said = build_place.unknown_line(found.unknown, table(slices_max=2))
    assert said.endswith("is not known until its brief is given")
    assert "cloud_build.slices_max (2)" in said and "60,000 characters" in said
    assert build_place.unknown_line((), table()) is None


def test_a_line_before_the_brief_still_holds_with_no_brief(neighbours):
    found = build_place.fit_of(table(start=""), PLAIN)
    assert (found.fits, found.line, found.unknown) == (False, 1, ())
    found = build_place.fit_of(table(slices_max=2), PLAIN, marked_here=True)
    assert (found.fits, found.line, found.unknown) == (False, 5, (4,))


# -- the brief as read ----------------------------------------------------------------------

def test_a_brief_is_read_with_its_base_brief_and_its_slices_counted(tmp_path):
    brief = tmp_path / "brief-b3-build-1.md"
    brief.write_text("# Brief\n\n## Slices\n\n1. S1: one\n2. S2: two\n\nSlices already "
                     "committed are done.\n\n## The stop\n\n1. not a slice\n",
                     encoding="utf-8")
    (tmp_path / "base-b3-1.md").write_text("x" * 500, encoding="utf-8")
    (tmp_path / "base-b3-2.md").write_text("y" * 9000, encoding="utf-8")
    found = build_place.read_brief(brief)
    assert found == build_place.Brief(slices=2, chars=len(brief.read_text()) + 500)


def test_a_brief_with_no_slice_list_and_no_base_brief_is_one_slice(tmp_path):
    brief = tmp_path / "my-brief.md"
    brief.write_text("Build it.\n", encoding="utf-8")
    assert build_place.base_brief(brief) is None
    assert build_place.read_brief(brief) == build_place.Brief(slices=1, chars=10)


# -- the week -------------------------------------------------------------------------------

def test_with_week_stop_0_usage_is_not_asked(neighbours):
    found = build_place.where_now(table(), PLAIN, pull=False, brief=SMALL)
    assert (found.place, found.week.read) == (build_place.CLOUD, False)
    assert ("usage", build_place.USAGE_INTERFACE) not in neighbours["asked"]


def test_under_the_week_stop_a_build_that_fits_goes_to_the_cloud(neighbours):
    found = build_place.where_now(table(week_stop=75, account="backup"), PLAIN,
                                  pull=False, brief=SMALL)
    assert found.place == build_place.CLOUD
    assert "the week of backup reads 40% under cloud_build.week_stop (75%)" in found.why
    assert neighbours["usage"].api.calls == [
        ("claude", {"marks": [{"window": "7d", "percent": 75}]}, "backup")]
    assert ("usage", build_place.USAGE_INTERFACE) in neighbours["asked"]


def test_at_the_week_stop_a_build_is_placed_here(neighbours):
    neighbours["usage"].api = Usage(has_room=False, reason="at-mark", used_percent=75.0)
    found = build_place.where_now(table(week_stop=75, account="backup"), PLAIN,
                                  pull=False, brief=SMALL)
    assert found.place == build_place.HERE
    assert found.why == "the week of backup reads 75% at or past cloud_build.week_stop (75%)"


@pytest.mark.parametrize("usage", [
    absent("usage"),
    SimpleNamespace(ok=False, api=None, state="broken",
                    reason="moxi-usage 0.2.0 offers interfaces {1, 2, 3, 4, 5, 6}; the "
                           "caller speaks 12"),
])
def test_without_usage_or_with_an_older_one_a_build_is_placed_here(neighbours, usage):
    neighbours["usage"] = usage
    found = build_place.where_now(table(week_stop=75, account="backup"), PLAIN,
                                  pull=False, brief=SMALL)
    assert found.place == build_place.HERE
    assert "usage, which reads the week, can't be used here" in found.why
    assert usage.reason in found.why


@pytest.mark.parametrize("reason", ["unread", "stale", "unavailable", "signed-out"])
def test_with_no_reading_for_the_account_a_build_is_placed_here(neighbours, reason):
    neighbours["usage"].api = Usage(has_room=False, reason=reason, used_percent=None)
    found = build_place.where_now(table(week_stop=75, account="backup"), PLAIN,
                                  pull=False, brief=SMALL)
    assert found.place == build_place.HERE
    assert found.why == f"usage gives no reading of the week of backup ({reason})"


def test_an_account_usage_cannot_read_places_here_and_fails_nothing(neighbours):
    neighbours["usage"].api = Usage(raises=LookupError("no usage account backup"))
    found = build_place.where_now(table(week_stop=75, account="backup"), PLAIN,
                                  pull=False, brief=SMALL)
    assert found.place == build_place.HERE
    assert "usage can't read the week of backup" in found.why
    assert "no usage account backup" in found.why


@pytest.mark.parametrize("pull", [False, True])
def test_the_week_is_read_with_the_pull_its_caller_gives(neighbours, pull):
    build_place.week_of(table(week_stop=75, account="backup"), pull=pull)
    assert neighbours["usage"].api.pulls == [pull]


def test_a_build_that_does_not_fit_never_asks_the_week(neighbours):
    found = build_place.where_now(table(week_stop=75, account="backup"),
                                  SimpleNamespace(systems=("macos",), touches=()),
                                  pull=False, brief=SMALL)
    assert (found.place, found.week) == (build_place.HERE, None)
    assert neighbours["usage"].api.calls == []


# -- moxi rounds place ROUND B<n> -----------------------------------------------------------

ROUND = "proj-a/a-fix"


@pytest.fixture
def round_dir(git_repo, tmp_path, capsys):
    """`proj-a` rooted at the test's git repo, `a-fix` opened in the fix flow and B1
    commissioned on `work`. Returns the round's folder."""
    from moxi import cli

    from moxi_rounds import opening
    from moxi_rounds.cli import main

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix", lead="planner")
    assert main(["commission", ROUND, "--repo", "proj-a", "--branch", "work",
                 "--builder", "coder", "--kind", "work", "--finished-line", "quiet"]) == 0
    capsys.readouterr()
    return tmp_path / "notes" / "rounds" / "a-fix"


def _log_bytes(round_dir):
    from moxi_rounds import log

    return log.round_log(round_dir).read_bytes()


def test_place_with_start_empty_says_here_and_why_and_records_nothing(
        round_dir, capsys, neighbours):
    from moxi_rounds.cli import main

    before = _log_bytes(round_dir)
    assert main(["place", ROUND, "B1"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "proj-a/a-fix B1: would be placed here, on this computer",
        "why: its project sets no cloud_build.start, so no build goes to the cloud by "
        "itself",
        "Nothing is written to the round."]
    assert _log_bytes(round_dir) == before


def test_place_of_a_build_that_fits_names_the_places_and_what_waits_on_its_brief(
        round_dir, capsys, neighbours, write_config):
    from moxi_rounds.cli import main

    write_config('[projects.proj-a]\n'
                 'cloud_build = { start = "build", at_once = 6, week_stop = 75, '
                 'account = "backup" }\n')
    before = _log_bytes(round_dir)
    assert main(["place", ROUND, "B1"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "proj-a/a-fix B1: would be placed in a cloud session if one of the project's 6 "
        "cloud build places on this computer is free when it is placed, and here if none "
        "is",
        "why: it fits a cloud session, and the week of backup reads 40% under "
        "cloud_build.week_stop (75%)",
        "brief: whether its brief and its base brief are longer than 60,000 characters "
        "is not known until its brief is given",
        "Nothing is written to the round.",
        "usage's own store of readings is opened as at any read of it."]
    assert _log_bytes(round_dir) == before
    assert neighbours["usage"].api.pulls == [False]


def test_place_as_json_gives_the_answer_as_data(round_dir, capsys, neighbours,
                                                write_config):
    from moxi_rounds.cli import main

    write_config('[projects.proj-a]\ncloud_build = { start = "build", slices_max = 2 }\n')
    neighbours["cloud"] = absent("cloud")
    assert main(["place", ROUND, "B1", "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert found == {"round": ROUND, "stage": "B1", "place": "here",
                     "why": "cloud, which starts a cloud session, can't be used here "
                            "(moxi-cloud is not installed)",
                     "line": 1, "unknown": [], "unknown_why": None, "at_once": 2,
                     "recorded": False}


@pytest.mark.parametrize(("argv", "code", "said"), [
    (["place", ROUND, "B2"], 3, "proj-a/a-fix declares no stage B2"),
    (["place", ROUND, "S1"], 2, "'S1' is not a stage's id"),
    (["place", "proj-a", "B1"], 2, "'proj-a' is not a round"),
    (["place", "proj-a/none", "B1"], 3, "none"),
])
def test_place_refuses_what_names_no_stage_of_a_round(round_dir, capsys, argv, code, said):
    from moxi_rounds.cli import main

    assert main(argv) == code
    assert said in capsys.readouterr().err


# -- moxi rounds place with the real usage module ------------------------------------------

@pytest.fixture
def real_usage(monkeypatch):
    """usage itself, loaded as rounds loads it, with the account `backup` (Claude) in its
    config, cloud stood in as installed, and every way usage reads an account made to
    fail the test: its pull of a harness's reading, its harness commands, and any
    process started. Returns the store's path, the reads tried, which stay none, and
    usage's readings module."""
    import subprocess

    from moxi import modules
    from moxi.paths import Layout

    found = modules.load("usage", interface=build_place.USAGE_INTERFACE)
    if not found.ok:
        pytest.skip(f"usage can't be loaded here: {found.reason or found.state}")
    limits = pytest.importorskip("moxi_usage.limits")
    readings = pytest.importorskip("moxi_usage.readings")
    config = Layout("usage").config_file()
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text('[[usage_account]]\nid = "backup"\nname = "Backup"\n'
                      'harness = "claude"\nhome = "default"\ndefault = true\n',
                      encoding="utf-8")
    real = build_place.modules.load

    def load(name, *, interface=None):
        if name == "cloud":
            return SimpleNamespace(ok=True, api=SimpleNamespace(), state="present",
                                   reason="")
        return real(name, interface=interface)

    tried = []

    def no_read(*args, **_kwargs):
        tried.append(args)
        raise AssertionError("the preview read an account")

    monkeypatch.setattr(build_place.modules, "load", load)
    monkeypatch.setattr(limits, "_maybe_pull", no_read)
    monkeypatch.setattr(limits, "_run_command_readers", no_read)
    monkeypatch.setattr(limits, "_puller", no_read)
    monkeypatch.setattr(subprocess, "Popen", no_read)
    return SimpleNamespace(store=readings.path(), tried=tried, readings=readings)


@pytest.mark.parametrize(("store", "reason"), [("none", "unread"), ("old", "stale")])
def test_place_with_real_usage_reads_no_account_and_writes_nothing_to_the_round(
        round_dir, capsys, write_config, real_usage, store, reason):
    from moxi_rounds.cli import main

    readings = real_usage.readings
    write_config('[projects.proj-a]\n'
                 'cloud_build = { start = "build", week_stop = 75, account = "backup" }\n')
    if store == "old":
        # An hour old: kept by usage, but past the age a reading counts as current.
        at = time.time() - 3600.0
        conn = readings.open_store()
        try:
            readings.store(conn, [readings.Reading(
                "claude", "plan", 10080, "seven_day", 20.0, at + 86400.0, at,
                "session-usage", "s1", usage_account_id="backup")], now=at, days=8)
        finally:
            conn.close()
    else:
        with closing(connect_read_only(real_usage.store)) as conn:
            assert conn.execute("SELECT 1 FROM readings LIMIT 1").fetchone() is None
    before = _log_bytes(round_dir)
    assert main(["place", ROUND, "B1"]) == 0
    said = capsys.readouterr().out.splitlines()
    assert said[0] == "proj-a/a-fix B1: would be placed here, on this computer"
    assert said[1] == f"why: usage gives no reading of the week of backup ({reason})"
    assert said[-2:] == ["Nothing is written to the round.",
                         "usage's own store of readings is opened as at any read of it."]
    assert _log_bytes(round_dir) == before
    assert real_usage.tried == []
