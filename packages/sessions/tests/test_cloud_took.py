"""A chat's cloud session id handed over by the connector's `startup` with the call's
identifier: the hand-off, which starts one child and waits on nothing; the child,
`moxi-sessions-cloud --took`, with the fake `claude` of `cloud_kit`, and the previous
session per identifier; what `startup` says through the connector with sessions' provider
beside a stand-in comms; and `cloud_add` with `cloud.enabled` off. No test starts a real
`claude`, a model or a cloud session."""

from __future__ import annotations

import asyncio
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta

import pytest
from cloud_kit import KEY, KEY_B, WAIT_S
from conftest import write_config
from moxi import files, paths, proc
from moxi_dev.testing import PROC_WAIT_S, wait_for

from moxi_sessions import cloud, cloudcli, cloudpull, cloudstop, cloudtook, connector
from moxi_sessions.formats import STORED_GROUP

KEY_C = "session_01QwErTyUiOpAsDfGhJkLz"
KEY_D = "session_01MnBvCxZaSdFgHjKlPoIu"
KEY_E = "session_01PlOkMiJnUhByGvTfCrDx"
KEY_F = "session_01ZaQwSxCdErFvBgTyHnMj"
#: The identifiers the made-up chats give `startup`.
ALPHA = "alpha"
BETA = "beta"
T1 = datetime(2026, 12, 22, 10, 0, 0, 100_000, tzinfo=UTC)
#: The connector waits this long for a session taker; the hand-off answers well within it.
HAND_OFF_BOUND_S = 1.0


def stamp(at: datetime) -> str:
    return cloud.handover_stamp(at)


def took(key: str, at: datetime, identity: str | None = ALPHA) -> int:
    """The child's run for `key` handed over at `at` by a chat whose identifier is
    `identity`; with None, as an older hand-off starts it, without `--identity`."""
    argv = ["--took", key, "--at", stamp(at)]
    return cloudcli.timer_main(argv if identity is None else [*argv, "--identity", identity])


def teleports(fake) -> list[str]:
    return [call["session"] for call in fake.calls("start")]


def handovers() -> dict[str, tuple]:
    """Each entry's sources and hand-over keys."""
    return {entry["key"]: (tuple(entry["sources"]), entry.get(cloud.HANDOVER_AT),
                           entry.get(cloud.NEXT_HANDOVER_AT))
            for entry in cloud.entries()}


def names() -> dict[str, str | None]:
    """Each entry's identity, None for an entry without one."""
    return {entry["key"]: entry.get(cloud.IDENTITY) for entry in cloud.entries()}


def pulled_by(fake, key: str, at: datetime, identity: str | None) -> list[str]:
    """The sessions one child's run pulled."""
    before = len(teleports(fake))
    assert took(key, at, identity) == 0
    return teleports(fake)[before:]


@pytest.fixture
def told(monkeypatch) -> list[tuple]:
    """Every call of a made-up hearer of `moxi.sessions.stored`."""
    calls: list[tuple] = []

    class Hearer:
        name = "made-up"

        def load(self):
            return lambda harness, store_ids: calls.append((harness, tuple(store_ids)))

    real = cloudpull.modules.extensions
    monkeypatch.setattr(cloudpull.modules, "extensions",
                        lambda group: [Hearer()] if group == STORED_GROUP else real(group))
    return calls


def stored(key: str, lines: int = 4) -> None:
    """Mark `key`'s copy stored, as a pull that wrote `lines` lines leaves it."""
    cloud.change(lambda doc: doc["sessions"][cloud.HARNESS][key].update(lines_stored=lines))


@pytest.fixture
def spawned(monkeypatch) -> list[dict]:
    """Every child the hand-off starts, none of them run."""
    calls: list[dict] = []

    def spawn(argv, **kw):
        calls.append({"argv": list(argv), **kw})
        return 4242

    monkeypatch.setattr(proc, "spawn", spawn)
    return calls


@pytest.fixture(autouse=True)
def _no_failure():
    """Each test starts with no hand-off failure kept, and leaves none."""
    cloudtook._keep_failure(None)
    yield
    cloudtook._keep_failure(None)


# --- the hand-off ------------------------------------------------------------------------

def test_the_hand_off_starts_one_detached_child_with_the_key_and_the_time(enabled, spawned):
    suffix = KEY.removeprefix("session_")
    assert cloudtook.hand_off(f"cse_{suffix}", now=lambda: T1) is True
    [call] = spawned
    assert call["argv"] == [str(paths.script(cloudtook.SCRIPT)), "--took", KEY,
                            "--at", "2026-12-22T10:00:00.100000Z"]
    assert call["detached"] is True
    assert call["output"] == cloud.log_path()
    assert call["env"]["MOXI_LOG_FILE"] == str(cloud.log_path())
    assert cloud.entries() == []


def test_the_hand_off_gives_the_child_the_identifier_and_leaves_it_out_without_one(
        enabled, spawned):
    assert cloudtook.hand_off(KEY, ALPHA, now=lambda: T1) is True
    assert cloudtook.hand_off(KEY_B, None, now=lambda: T1) is True
    assert cloudtook.hand_off(KEY_C, "", now=lambda: T1) is True
    script = str(paths.script(cloudtook.SCRIPT))
    at = "2026-12-22T10:00:00.100000Z"
    assert [call["argv"] for call in spawned] == [
        [script, "--took", KEY, "--at", at, "--identity", ALPHA],
        [script, "--took", KEY_B, "--at", at],
        [script, "--took", KEY_C, "--at", at]]


def test_with_cloud_copies_off_the_hand_off_starts_nothing(spawned):
    assert cloudtook.hand_off(KEY) is False
    assert spawned == []


def test_with_a_config_that_cant_be_read_the_hand_off_starts_nothing(own_config, spawned):
    write_config(own_config, "[cloud\nenabled = true\n")
    assert cloudtook.hand_off(KEY) is False
    assert spawned == []


@pytest.mark.parametrize("given", ["session_short", "https://claude.ai/share/x", ""])
def test_a_bad_form_starts_nothing(given, enabled, spawned):
    assert cloudtook.hand_off(given) is False
    assert spawned == []


def test_a_child_that_cant_start_leaves_one_line_and_a_warn_row_until_one_starts(
        enabled, spawned, monkeypatch, logged):
    real_script = paths.script

    def no_script(name):
        raise FileNotFoundError(f"{name} is not installed in this environment")

    monkeypatch.setattr(paths, "script", no_script)
    sessions, _ = connector.build()
    assert cloudtook.hand_off(KEY) is False
    assert spawned == []
    said = [line for line in logged if "wasn't recorded" in line]
    assert len(said) == 1 and "moxi-sessions-cloud is not installed" in said[0]
    rows = {row.name: row for row in sessions.status()}
    assert rows["cloud ids"].level == "warn"
    assert "wasn't recorded" in rows["cloud ids"].text
    monkeypatch.setattr(paths, "script", real_script)
    assert cloudtook.hand_off(KEY_B) is True
    assert "cloud ids" not in {row.name for row in sessions.status()}


def test_without_a_failure_the_provider_has_no_cloud_row(enabled, spawned):
    sessions, _ = connector.build()
    cloudtook.hand_off(KEY)
    assert "cloud ids" not in {row.name for row in sessions.status()}


def _holder() -> subprocess.Popen:
    """A process of its own that holds the pull lock and the list lock until its stdin
    closes."""
    code = ("import sys\nfrom moxi import files\nfrom moxi_sessions import cloud\n"
            "files.private_dir(cloud.state_dir())\n"
            "with files.lock(cloud.pull_lock_path()), "
            "files.lock(str(cloud.list_path()) + '.lock'):\n"
            "    print('held', flush=True)\n    sys.stdin.read()\n")
    return subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True)


def test_the_hand_off_returns_at_once_while_both_locks_are_held_and_the_child_records_later(
        enabled, monkeypatch):
    real_spawn = proc.spawn
    pids: list[int] = []

    def spawn(argv, **kw):
        pid = real_spawn(argv, **kw)
        # An earlier test's child whose end nobody read may have had this pid, and its code
        # would be answered first; Windows gives a free pid out again soon.
        monkeypatch.setattr(proc, "_codes", type(proc._codes)())
        pids.append(pid)
        return pid

    monkeypatch.setattr(proc, "spawn", spawn)
    holder = _holder()
    try:
        assert holder.stdout.readline().strip() == "held"
        began = time.monotonic()
        assert connector.take_chat_session(ALPHA, KEY) is False
        assert time.monotonic() - began < HAND_OFF_BOUND_S
        [pid] = pids
        time.sleep(0.3)
        assert proc.status(pid) is None, "the child waits for the list lock"
        assert cloud.entries() == []
    finally:
        holder.stdin.close()
        holder.wait(PROC_WAIT_S)
    code = wait_for(lambda: (lambda c: c is not None and (c,))(proc.status(pid)),
                    PROC_WAIT_S, what="the child to end")[0]
    assert code == 0, cloud.log_path().read_text(encoding="utf-8")
    assert handovers() == {KEY: (("startup",), handovers()[KEY][1], None)}
    assert cloud.handover_moment(handovers()[KEY][1]) is not None
    assert names() == {KEY: ALPHA}


# --- the child -----------------------------------------------------------------------------

def test_the_first_id_is_recorded_and_nothing_is_pulled(fake, enabled):
    assert took(KEY, T1) == 0
    assert handovers() == {KEY: (("startup",), stamp(T1), None)}
    assert cloud.entry_for(KEY)["form"] == "session"
    assert teleports(fake) == []


def test_a_child_without_identity_records_the_id_and_one_with_it_records_the_name(
        fake, enabled):
    assert took(KEY, T1, None) == 0
    assert took(KEY_B, T1 + timedelta(seconds=1), ALPHA) == 0
    assert set(handovers()) == {KEY, KEY_B}
    assert names() == {KEY: None, KEY_B: ALPHA}
    assert teleports(fake) == []


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_blank_identity_is_no_name(fake, enabled, blank):
    took(KEY, T1)
    assert took(KEY_B, T1 + timedelta(seconds=1), blank) == 0
    assert names() == {KEY: ALPHA, KEY_B: None}
    assert teleports(fake) == []


def test_a_second_id_pulls_the_first(fake, enabled):
    t2 = T1 + timedelta(minutes=3)
    assert took(KEY, T1) == 0
    assert took(KEY_B, t2) == 0
    assert teleports(fake) == [KEY]
    assert handovers() == {KEY: (("startup",), stamp(T1), stamp(t2)),
                           KEY_B: (("startup",), stamp(t2), None)}
    assert cloud.entry_for(KEY)["last_answer"] == cloud.OK
    assert cloud.entry_for(KEY_B)["last_pull_at"] is None


def test_the_same_id_again_moves_only_its_own_time_and_pulls_nothing(fake, enabled):
    t2, t3 = T1 + timedelta(seconds=1), T1 + timedelta(seconds=2)
    took(KEY, T1)
    took(KEY_B, t2)
    pulled = teleports(fake)
    assert took(KEY_B, t3) == 0
    assert teleports(fake) == pulled == [KEY]
    assert handovers() == {KEY: (("startup",), stamp(T1), stamp(t2)),
                           KEY_B: (("startup",), stamp(t3), None)}


def test_a_previous_session_handed_over_again_is_no_longer_previous(fake, enabled):
    t2, t3 = T1 + timedelta(seconds=1), T1 + timedelta(seconds=2)
    took(KEY, T1)
    took(KEY_B, t2)
    assert took(KEY, t3) == 0
    assert teleports(fake) == [KEY, KEY_B]
    assert handovers() == {KEY: (("startup",), stamp(t3), None),
                           KEY_B: (("startup",), stamp(t2), stamp(t3))}


@pytest.mark.parametrize("order", [(0, 1, 2), (1, 0, 2), (2, 0, 1), (0, 2, 1)])
def test_children_out_of_order_leave_the_list_as_in_order(fake, enabled, order):
    """Three hand-overs within one second under one identifier, recorded in another
    order, leave the same hand-over keys and names as in order, and each session but the
    newest is pulled."""
    given = [(KEY, T1), (KEY_B, T1 + timedelta(microseconds=10)),
             (KEY_C, T1 + timedelta(microseconds=20))]
    for position in order:
        assert took(*given[position]) == 0
    assert handovers() == {
        KEY: (("startup",), stamp(given[0][1]), stamp(given[1][1])),
        KEY_B: (("startup",), stamp(given[1][1]), stamp(given[2][1])),
        KEY_C: (("startup",), stamp(given[2][1]), None)}
    assert names() == {KEY: ALPHA, KEY_B: ALPHA, KEY_C: ALPHA}
    assert sorted(set(teleports(fake))) == sorted([KEY, KEY_B])


@pytest.mark.parametrize("order", [(0, 1, 2, 3), (3, 2, 1, 0), (1, 3, 0, 2), (2, 0, 3, 1)])
def test_children_out_of_order_with_two_identifiers_leave_the_list_as_in_order(
        fake, enabled, order):
    """Two identifiers in turn, four hand-overs within one second, recorded in another
    order: each identifier's sessions lead only to its own, and only each one's older
    session is pulled."""
    given = [(KEY, T1, ALPHA), (KEY_B, T1 + timedelta(microseconds=10), BETA),
             (KEY_C, T1 + timedelta(microseconds=20), ALPHA),
             (KEY_D, T1 + timedelta(microseconds=30), BETA)]
    for position in order:
        assert took(*given[position]) == 0
    assert handovers() == {
        KEY: (("startup",), stamp(given[0][1]), stamp(given[2][1])),
        KEY_B: (("startup",), stamp(given[1][1]), stamp(given[3][1])),
        KEY_C: (("startup",), stamp(given[2][1]), None),
        KEY_D: (("startup",), stamp(given[3][1]), None)}
    assert names() == {KEY: ALPHA, KEY_B: BETA, KEY_C: ALPHA, KEY_D: BETA}
    assert sorted(set(teleports(fake))) == sorted([KEY, KEY_B])


# --- the previous session per identifier ----------------------------------------------------

def test_two_identifiers_in_turn_each_pull_their_own_previous_session(fake, enabled):
    turns = [(KEY, ALPHA, []), (KEY_B, BETA, []), (KEY_C, ALPHA, [KEY]),
             (KEY_D, BETA, [KEY_B]), (KEY_E, ALPHA, [KEY_C]), (KEY_F, BETA, [KEY_D])]
    for step, (key, identity, pulled) in enumerate(turns):
        assert pulled_by(fake, key, T1 + timedelta(minutes=step), identity) == pulled, key
    assert names() == {KEY: ALPHA, KEY_B: BETA, KEY_C: ALPHA, KEY_D: BETA, KEY_E: ALPHA,
                       KEY_F: BETA}
    assert {key: next_at for key, (_, _, next_at) in handovers().items()} == {
        KEY: stamp(T1 + timedelta(minutes=2)), KEY_B: stamp(T1 + timedelta(minutes=3)),
        KEY_C: stamp(T1 + timedelta(minutes=4)), KEY_D: stamp(T1 + timedelta(minutes=5)),
        KEY_E: None, KEY_F: None}


def test_an_entry_without_a_name_is_nobodys_previous_and_has_none_of_its_own(fake, enabled):
    assert pulled_by(fake, KEY, T1, None) == []
    assert pulled_by(fake, KEY_B, T1 + timedelta(minutes=1), ALPHA) == []
    assert pulled_by(fake, KEY_C, T1 + timedelta(minutes=2), None) == []
    assert pulled_by(fake, KEY_D, T1 + timedelta(minutes=3), ALPHA) == [KEY_B]
    assert pulled_by(fake, KEY_E, T1 + timedelta(minutes=4), None) == []
    assert names() == {KEY: None, KEY_B: ALPHA, KEY_C: None, KEY_D: ALPHA, KEY_E: None}
    assert handovers()[KEY_C] == (("startup",), stamp(T1 + timedelta(minutes=2)), None)
    assert handovers()[KEY][2] is None and handovers()[KEY_E][2] is None
    assert teleports(fake) == [KEY_B]


@pytest.mark.parametrize("is_newest", [True, False])
def test_the_same_session_under_another_identifier_takes_the_new_name(
        fake, enabled, told, is_newest):
    """A session handed over again by another identifier takes its name, also when it was
    its old identifier's newest; the one before it among the new identifier's sessions is
    pulled, and the old identifier's entries stay as they are. With no stored copy no
    hearer is told; a copy the pull stored is told once for the pull and once for the
    name."""
    assert pulled_by(fake, KEY_B, T1, BETA) == []
    assert pulled_by(fake, KEY, T1 + timedelta(minutes=1), ALPHA) == []
    if not is_newest:
        assert pulled_by(fake, KEY_C, T1 + timedelta(minutes=2), ALPHA) == [KEY]
    before = handovers()
    assert pulled_by(fake, KEY, T1 + timedelta(minutes=3), BETA) == [KEY_B]
    assert names()[KEY] == BETA
    assert handovers()[KEY_B][2] == stamp(T1 + timedelta(minutes=3))
    if not is_newest:
        assert handovers()[KEY_C] == before[KEY_C]
    sid = cloud.store_id(KEY)
    assert [call for call in told if sid in call[1]] == [("claude", (sid,))] * (
        0 if is_newest else 2)


def test_a_stored_copy_whose_name_changed_is_told_once_also_while_copying_is_stopped(
        fake, enabled, told, logged):
    sid = cloud.store_id(KEY)
    assert took(KEY_B, T1, BETA) == 0
    assert took(KEY, T1 + timedelta(minutes=1), None) == 0
    stored(KEY)
    assert told == []
    assert took(KEY, T1 + timedelta(minutes=2), ALPHA) == 0      # the first name
    assert told == [("claude", (sid,))]
    assert took(KEY, T1 + timedelta(minutes=3), ALPHA) == 0      # the same name
    assert took(KEY, T1 + timedelta(minutes=4), None) == 0       # no name
    assert told == [("claude", (sid,))]
    stop = cloudstop.keep(cloudstop.begin(KEY_C, now=time.time()),
                          cloudstop.Proof(free=False, why="made-up: a model was used"))
    # Another name: KEY_B becomes the previous session, which the stop keeps unpulled.
    assert took(KEY, T1 + timedelta(minutes=5), BETA) == 0
    assert told == [("claude", (sid,))] * 2
    assert names() == {KEY: BETA, KEY_B: BETA}
    assert handovers()[KEY_B][2] == stamp(T1 + timedelta(minutes=5))
    assert teleports(fake) == []
    assert cloudstop.words(stop) in logged


def test_a_copy_not_stored_is_not_told_when_its_name_changes(fake, enabled, told):
    assert took(KEY, T1, ALPHA) == 0
    assert took(KEY, T1 + timedelta(minutes=1), BETA) == 0
    assert names() == {KEY: BETA}
    assert told == []


def test_a_renamed_stored_copy_is_told_before_its_previous_session_is_pulled(
        fake, enabled, told, monkeypatch):
    took(KEY_B, T1, BETA)
    took(KEY, T1 + timedelta(minutes=1), ALPHA)
    stored(KEY)
    seen: list[tuple] = []
    real_pull = cloudtook.pull_previous

    def pull_previous(key, **kw):
        seen.append((key, list(told)))
        return real_pull(key, **kw)

    monkeypatch.setattr(cloudtook, "pull_previous", pull_previous)
    assert took(KEY, T1 + timedelta(minutes=2), BETA) == 0
    assert seen == [(KEY_B, [("claude", (cloud.store_id(KEY),))])]
    assert teleports(fake) == [KEY_B]


def test_a_late_older_hand_over_leaves_the_name_and_one_without_a_name_leaves_a_stored_one(
        fake, enabled, told):
    t2, t3 = T1 + timedelta(seconds=1), T1 + timedelta(seconds=2)
    assert took(KEY, t2, BETA) == 0
    stored(KEY)
    assert took(KEY, T1, ALPHA) == 0             # recorded late: changes nothing
    assert names() == {KEY: BETA}
    assert handovers()[KEY][1] == stamp(t2)
    assert took(KEY, t2, ALPHA) == 0             # at its own time: changes nothing
    assert names() == {KEY: BETA}
    assert took(KEY, t3, None) == 0
    assert names() == {KEY: BETA}
    assert handovers()[KEY][1] == stamp(t3)
    assert told == []
    assert teleports(fake) == []


def test_while_copying_is_stopped_the_child_records_the_id_and_pulls_nothing(
        fake, enabled, logged):
    took(KEY, T1)
    stop = cloudstop.keep(cloudstop.begin(KEY_C, now=time.time()),
                          cloudstop.Proof(free=False, why="made-up: a model was used"))
    assert took(KEY_B, T1 + timedelta(seconds=1)) == 0
    assert set(handovers()) == {KEY, KEY_B}
    assert teleports(fake) == []
    assert cloudstop.words(stop) in logged


def test_with_cloud_copies_off_the_child_records_and_pulls_nothing(fake):
    assert took(KEY, T1) == 0
    assert took(KEY_B, T1 + timedelta(seconds=1)) == 0
    assert cloud.entries() == []
    assert teleports(fake) == []


@pytest.mark.parametrize("argv", [["--took", "session_short", "--at", "2026-12-22T10:00:00Z"],
                                  ["--took", KEY, "--at", "yesterday"],
                                  ["--took", KEY, "--at", "2026-12-22T10:00:00"]])
def test_a_bad_id_or_time_logs_one_line_and_exits_2(argv, enabled, logged):
    assert cloudcli.timer_main(argv) == 2
    assert len(logged) == 1
    assert cloud.entries() == []


@pytest.mark.parametrize("argv", [["--took", KEY], ["--at", "2026-12-22T10:00:00Z", "--due"],
                                  ["--due", "--took", KEY, "--at", "2026-12-22T10:00:00Z"], []])
def test_took_and_at_go_together_and_exclude_due(argv, capsys):
    with pytest.raises(SystemExit) as ended:
        cloudcli.timer_main(argv)
    assert ended.value.code == 2


def test_identity_goes_with_took_alone(capsys, enabled):
    with pytest.raises(SystemExit) as ended:
        cloudcli.timer_main(["--due", "--identity", ALPHA])
    assert ended.value.code == 2
    assert "--identity goes with --took" in capsys.readouterr().err
    assert cloud.entries() == []


def test_a_failed_pull_of_the_previous_session_exits_1(fake, enabled, logged):
    took(KEY, T1)
    fake.scenario(copies=0, stderr="made-up failure\n", exit=1, answer=None)
    assert took(KEY_B, T1 + timedelta(seconds=1)) == 1
    assert [line for line in logged if line.startswith(f"cloud pull {KEY}: refused")]


def _took_child(key: str, at: datetime) -> subprocess.Popen:
    code = ("import sys\nfrom moxi_sessions import cloudcli\n"
            "sys.exit(cloudcli.timer_main(sys.argv[1:]))\n")
    return subprocess.Popen([sys.executable, "-c", code, "--took", key, "--at", stamp(at),
                             "--identity", ALPHA],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def test_the_child_records_while_a_pull_holds_the_pull_lock_and_a_removed_session_stays_out(
        fake, enabled):
    took(KEY, T1)
    files.private_dir(cloud.state_dir())
    child = None
    try:
        with files.lock(cloud.pull_lock_path()):
            child = _took_child(KEY_B, T1 + timedelta(seconds=1))
            wait_for(lambda: cloud.entry_for(KEY_B), PROC_WAIT_S,
                     what="the child to record its id")
            assert cloud.entry_for(KEY)[cloud.NEXT_HANDOVER_AT] is not None
            assert child.poll() is None, "the child waits for the pull lock"
            # Removed meanwhile, as `moxi sessions cloud remove` does under the pull lock.
            assert cloud.forget(KEY) is not None
        out, err = child.communicate(timeout=PROC_WAIT_S + WAIT_S)
        assert child.returncode == 0, err
    finally:
        if child is not None and child.poll() is None:
            child.kill()
            child.communicate()
    assert set(handovers()) == {KEY_B}
    assert teleports(fake) == []
    assert "removed before its pull began" in err


# --- startup through the connector ----------------------------------------------------

def _startup(takers: dict, session: str, *, identity: str | None = None):
    """`startup`'s text and log fields with sessions' provider beside `takers`, called with
    the identifier `ALPHA` by a grant that names `identity` (None for none)."""
    providers_mod = pytest.importorskip("moxi_connector.providers")
    _, provider = connector.build()
    reg = providers_mod.Registry.of({"sessions": provider, **takers})
    asyncio.run(reg.start({}))
    reg.startup.wait_s = reg.startup.session_wait_s = 0.5

    class Log:
        fields: dict = {}
        grant_identity = identity
        _bound = identity is not None

        def log(self, **fields):
            self.fields = dict(fields)

    ctx = Log()
    result = asyncio.run(reg.startup.call({"identifier": ALPHA, "session": session}, ctx))
    asyncio.run(reg.stop())
    return result.text, ctx.fields


def _comms(answer):
    """A stand-in comms provider whose session taker answers `answer`, or raises it."""
    provider_mod = pytest.importorskip("moxi_connector.provider")

    def take(session):
        if isinstance(answer, BaseException):
            raise answer
        return answer

    return {"comms": provider_mod.Provider(on_chat_session=take)}


def _lines():
    return pytest.importorskip("moxi_connector.startup")


def test_startup_with_sessions_alone_says_no_module_took_the_id(enabled, spawned):
    text, fields = _startup({}, KEY)
    assert _lines().SESSION_NOT_TAKEN in text
    assert fields["session"] == "not-taken"
    assert [call["argv"][2] for call in spawned] == [KEY]


@pytest.mark.parametrize("identity", [None, "someone-else"])
def test_startup_hands_the_child_the_identifier_for_every_grant_and_is_not_taken(
        enabled, spawned, identity):
    """A grant that names an identity and one that names none: the child gets the
    identifier the call gave, never the grant's identity, and the answer is False."""
    text, fields = _startup({}, KEY, identity=identity)
    assert _lines().SESSION_NOT_TAKEN in text
    assert fields["session"] == "not-taken"
    [call] = spawned
    assert call["argv"][1:] == ["--took", KEY, "--at", call["argv"][4], "--identity", ALPHA]
    providers_mod = pytest.importorskip("moxi_connector.providers")
    _, provider = connector.build()
    reg = providers_mod.Registry.of({"sessions": provider})
    asyncio.run(reg.start({}))
    try:
        takers = (reg.takers(bound=True, identity=identity) if identity is not None
                  else reg.takers())
        [(module, take)] = takers
        assert module == "sessions"
        assert take(ALPHA, KEY_B) is False
    finally:
        asyncio.run(reg.stop())
    assert [call["argv"][2] for call in spawned] == [KEY, KEY_B]
    assert spawned[1]["argv"][-2:] == ["--identity", ALPHA]


def test_startup_with_comms_alone_says_what_comms_knows(spawned):
    text, fields = _startup(_comms("works"), KEY)
    assert _lines().SESSION_WORKS in text
    assert fields["session"] == "recorded"
    assert spawned == []


def test_startup_with_both_says_what_comms_knows_and_sessions_starts_its_child(
        enabled, spawned):
    text, fields = _startup(_comms("not-tested"), KEY)
    assert _lines().SESSION_NOT_TESTED in text
    assert _lines().SESSION_NOT_TAKEN not in text
    assert fields["session"] == "recorded"
    assert [call["argv"][2] for call in spawned] == [KEY]


def test_startup_when_comms_fails_still_asks_for_startup_once_more(enabled, spawned):
    text, fields = _startup(_comms(RuntimeError("made-up comms failure")), KEY)
    assert _lines().SESSION_NO_ANSWER in text
    assert fields["session"] == "no-answer"
    assert [call["argv"][2] for call in spawned] == [KEY]


def test_with_an_older_host_the_provider_takes_no_session_id(monkeypatch):
    from types import SimpleNamespace

    from moxi import modules as moxi_modules

    real = moxi_modules.load
    monkeypatch.setattr(moxi_modules, "load", lambda name, interface=None: (
        SimpleNamespace(ok=False) if interface == connector.SESSION_INTERFACE
        else real(name, interface=interface)))
    _, provider = connector.build()
    assert provider.on_identified_session is None
    assert provider.on_chat_session_as is None
    monkeypatch.undo()
    _, provider = connector.build()
    assert provider.on_identified_session is connector.take_chat_session
    assert provider.on_chat_session_as is None


# --- cloud_add with the switch off ---------------------------------------------------------

@pytest.mark.parametrize("source", ["startup", "cloud-cli"])
def test_with_cloud_copies_off_an_untyped_source_records_nothing(source):
    assert cloud.cloud_add(KEY, source=source) is None
    assert cloud.cloud_add("not a form at all", source=source) is None
    assert cloud.entries() == []
    assert not cloud.list_path().exists()


def test_with_cloud_copies_off_a_hand_add_records_all_the_same():
    entry = cloud.cloud_add(KEY, source="hand")
    assert entry is not None and entry["sources"] == ["hand"]
    with pytest.raises(cloud.Refused):
        cloud.cloud_add("not a form at all", source="hand")


@pytest.mark.parametrize("source", cloud.SOURCES)
def test_with_cloud_copies_on_every_source_records(source, enabled):
    assert cloud.cloud_add(KEY, source=source)["sources"] == [source]


def test_the_untyped_sources_are_every_source_but_hand():
    assert set(cloud.UNTYPED_SOURCES) == set(cloud.SOURCES) - {"hand"}


def test_a_pull_of_a_removed_previous_session_is_not_recorded_again(fake, enabled):
    took(KEY, T1)
    cloud.forget(KEY)
    pulled = cloudtook.pull_previous(KEY, wait_s=WAIT_S)
    assert pulled.line == cloudpull.NOT_LISTED
    assert cloud.entries() == []
