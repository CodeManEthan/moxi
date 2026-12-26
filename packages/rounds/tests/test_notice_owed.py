"""Which repos a notice pass retries lander notices for: only those where comms has a send
left to try or holds a result the queue file lacks, or a row was never submitted."""

from types import SimpleNamespace

import pytest
from test_queue_batch import (  # noqa: F401 -- fixtures
    ROUND, configure, fake, ready, repo)
from test_queue_telling import (  # noqa: F401 -- fixtures
    FakeComms, comms, config_text, lander_pass, no_lander_process, told)

from moxi_rounds import lander, leads, notice_timer, queue_file, telling

REPO = "proj-a"
SOURCE = "landed:one"
TEXT = "B1 landed."


@pytest.fixture
def retries(monkeypatch):
    """The repo of each `Teller.retry` a pass runs, in order; each still runs."""
    ran = []
    real = telling.Teller.retry

    def counted(self, **given):
        ran.append(self.repo)
        return real(self, **given)

    monkeypatch.setattr(telling.Teller, "retry", counted)
    return ran


def teller(comms, repo=REPO) -> telling.Teller:
    return telling.Teller(repo, comms=comms, say=lambda _line: None)


def keep(comms, *sends, source=SOURCE, state="told", why="", repo=REPO) -> None:
    """Give comms a kept lander notice of `source` that no row of the queue file comes
    from."""
    queue_file.queue_dir(repo).mkdir(parents=True, exist_ok=True)
    key = teller(None, repo).key(source)
    comms.told[key] = SimpleNamespace(
        key=key, text=TEXT, sends=sends, state=state, why=why,
        fields={"repo": repo, "source_key": source, "about": "landed"})


def send(state="sent", *, to="lead-a", outcome=None, delivery=None, why="", tries=1):
    tried = SimpleNamespace(outcome=outcome or state, why=why, message_id=None)
    return SimpleNamespace(to=(to,), state=state, tries=(tried,) * tries, message_id=None,
                           deliveries={} if delivery is None else {to: delivery}, why=why)


def row(delivery, *, to="lead-a", teller_try=1, why="", **fields) -> None:
    queue_file.append(REPO, {
        "event": queue_file.TOLD, "key": f"{SOURCE}:{to or 'owner'}", "to": to,
        "about": "landed", "text": TEXT, "delivery": delivery, "source_key": SOURCE,
        "teller_key": list(teller(None).key(SOURCE)), "teller_try": teller_try, "why": why,
        **fields})


def drop(to="lead-a") -> None:
    """The row `moxi rounds queue --drop-undelivered` writes."""
    queue_file.append(REPO, {
        "event": queue_file.TOLD, "key": f"{SOURCE}:{to or 'owner'}", "to": to,
        "about": "landed", "text": TEXT, "delivery": telling.DROPPED, "by": "tester"})


def rows(repo=REPO) -> list[dict]:
    return queue_file.read(repo).told


# -- nothing owed ------------------------------------------------------------------------

def test_settled_notices_lead_to_no_retry_however_many_there_are(
        comms, retries, monkeypatch):
    comms.queue_owner_name = "owner-a"
    comms.outcome["lead-b"] = "never-bound"
    for number in range(30):
        teller(comms).tell_many(["lead-a", "lead-b"], "landed", f"landed:{number}", TEXT)
    comms.queue_owner_name = ""
    teller(comms).tell_many([], "paused", "paused:one", "Paused.", why_nobody="no director")
    before = rows()
    reads, kept = [], []
    read, records = queue_file.read, comms.told_records
    monkeypatch.setattr(queue_file, "read",
                        lambda *args: reads.append(args) or read(*args))
    monkeypatch.setattr(comms, "told_records",
                        lambda *args, **given: kept.append(given) or records(*args, **given))

    notice_timer._lander_retries(comms=comms)

    assert retries == [] and len(before) == 91
    assert len(reads) == 1 and kept == [{"prefix": ("lander", REPO)}]
    assert read(REPO).told == before


def test_no_comms_leads_to_no_retry(retries):
    row(telling.OFFLINE, retryable=True)
    notice_timer._lander_retries(comms=None)
    assert retries == []


def test_a_row_whose_result_comms_no_longer_keeps_is_not_owed(comms, retries):
    row(telling.UNSENT, why="the retry window ended")
    notice_timer._lander_retries(comms=comms)
    assert retries == []


def test_a_row_no_retry_can_submit_is_not_owed(comms, retries):
    row(telling.ERROR, to=None, teller_try=None, teller_key=None, owner=True)
    notice_timer._lander_retries(comms=comms)
    assert retries == []


# -- each kind of owed -------------------------------------------------------------------

def test_a_send_comms_still_tries_is_owed_until_it_ends(comms, retries):
    comms.outcome["lead-a"] = "offline"
    teller(comms).tell_many(["lead-a"], "landed", SOURCE, TEXT)
    notice_timer._lander_retries(comms=comms)
    assert retries == [REPO] and len(comms.to("lead-a")) == 2

    comms.outcome.clear()
    notice_timer._lander_retries(comms=comms)
    assert len(retries) == 2 and rows()[-1]["delivery"] == "live"
    notice_timer._lander_retries(comms=comms)
    assert len(retries) == 2


@pytest.mark.parametrize("given", [
    pytest.param(send(delivery="live"), id="live"),
    pytest.param(send(delivery="held-cold"), id="held-cold"),
    pytest.param(send(), id="sent, no delivery named"),
    pytest.param(send("refused", why="never-bound: lead-a"), id="refused"),
    pytest.param(send("error", why="the socket broke"), id="error"),
    pytest.param(send("unsent", outcome="offline", why="the window ended", tries=3),
                 id="unsent"),
    pytest.param(send("unsent", outcome="error", why="the window ended"),
                 id="unsent after an error"),
    pytest.param(send("unknown", outcome="unknown", why="it may have posted"), id="unknown"),
])
def test_a_result_with_no_row_is_owed_until_the_retry_writes_it(comms, retries, given):
    """The test for what is owed reads each result as the retry writes it: if the two
    read one differently, the second pass here would retry again, and so would each
    later one."""
    keep(comms, given)
    notice_timer._lander_retries(comms=comms)
    assert retries == [REPO] and len(rows()) == 1
    notice_timer._lander_retries(comms=comms)
    assert retries == [REPO] and len(rows()) == 1


@pytest.mark.parametrize("newest", [
    pytest.param({"delivery": telling.OFFLINE, "why": "down"}, id="delivery"),
    pytest.param({"delivery": telling.REFUSED, "why": "down", "teller_try": 2}, id="try"),
    pytest.param({"delivery": telling.REFUSED, "why": "unseen"}, id="reason"),
])
def test_a_result_that_differs_from_the_newest_row_is_owed(comms, retries, newest):
    row(telling.REFUSED, why="down")
    row(**newest)
    keep(comms, send("refused", why="down"))
    notice_timer._lander_retries(comms=comms)
    assert retries == [REPO]
    assert (rows()[-1]["delivery"], rows()[-1]["teller_try"], rows()[-1]["why"]) == (
        telling.REFUSED, 1, "down")
    notice_timer._lander_retries(comms=comms)
    assert retries == [REPO]


@pytest.mark.parametrize("written", [False, True])
def test_the_owner_row_of_a_notice_that_reached_nobody_is_owed(comms, retries, written):
    if written:
        row(telling.NOT_SENT, to=None, teller_try=0, why="reading the names", owner=True)
    keep(comms, why="no director is set")
    notice_timer._lander_retries(comms=comms)
    assert retries == [REPO]
    assert (rows()[-1]["key"], rows()[-1]["delivery"], rows()[-1]["why"]) == (
        f"{SOURCE}:owner", telling.NOBODY, "no director is set")
    notice_timer._lander_retries(comms=comms)
    assert retries == [REPO]


@pytest.mark.parametrize("beside", [False, True])
def test_a_row_never_submitted_is_owed_whether_comms_has_a_result_or_not(
        comms, retries, beside):
    teller(None).tell_many(["lead-a"], "landed", SOURCE, TEXT)
    if beside:
        keep(comms, send(delivery="live"))
        row("live")
    notice_timer._lander_retries(comms=comms)
    assert retries == [REPO]
    assert telling.unresolved(queue_file.read(REPO)) == []
    notice_timer._lander_retries(comms=comms)
    assert retries == [REPO]


@pytest.mark.parametrize("answer", ["raises", "cannot"])
def test_comms_unable_to_say_what_it_keeps_is_owed(comms, retries, monkeypatch, answer):
    row("live")

    def unreadable(*_args, **_given):
        raise OSError("the record can't be read")

    monkeypatch.setattr(comms, "told_records", unreadable if answer == "raises" else None)
    notice_timer._lander_retries(comms=comms)
    assert retries == [REPO]


def test_only_the_repo_with_a_notice_owed_is_retried(comms, retries):
    for repo in ("proj-a", "proj-b", "proj-c"):
        teller(comms, repo).tell_many(["lead-a"], "landed", SOURCE, TEXT)
    comms.told[teller(comms, "proj-b").key(SOURCE)].sends = (send("refused", why="gone"),)
    notice_timer._lander_retries(comms=comms)
    assert retries == ["proj-b"]


@pytest.mark.parametrize("broken", [
    pytest.param(b"{", id="cut-off-last-line"),
    pytest.param(b"{not json}\n", id="does-not-parse"),
])
def test_one_unreadable_repo_does_not_hide_another_repos_notice(
        comms, broken):
    other = "proj-b"
    keep(comms, send("trying"), state="trying")
    keep(comms, send(delivery="live"), repo=other)
    path = queue_file.queue_file(REPO)
    path.write_bytes(broken)

    notice_timer._lander_retries(comms=comms)

    assert len(rows(other)) == 1 and comms.to("lead-a") == []
    path.unlink()
    notice_timer._lander_retries(comms=comms)
    assert len(rows()) == 1 and len(rows(other)) == 1
    assert len(comms.to("lead-a")) == 1
    notice_timer._lander_retries(comms=comms)
    assert len(rows()) == 1 and len(rows(other)) == 1
    assert len(comms.to("lead-a")) == 1


def test_a_repo_a_pass_skips_is_named_with_its_error_once_a_pass_and_sent_once_it_works(
        comms, monkeypatch, capsys):
    repos = ("proj-a", "proj-b")
    for repo in repos:
        keep(comms, send("trying"), state="trying", repo=repo)
    real = telling.Teller.retry

    def broken(self, **_given):
        raise RuntimeError("the teller broke")

    monkeypatch.setattr(telling.Teller, "retry", broken)
    notice_timer._lander_retries(comms=comms)
    notice_timer._lander_retries(comms=comms)
    assert capsys.readouterr().err.splitlines() == [
        f"round notices: {repo}: its lander notices wait for a later pass, as this one "
        "failed (RuntimeError: the teller broke)" for repo in repos] * 2
    assert comms.to("lead-a") == []
    monkeypatch.setattr(telling.Teller, "retry", real)
    notice_timer._lander_retries(comms=comms)
    assert capsys.readouterr().err == ""
    assert len(comms.to("lead-a")) == 2


def test_an_ends_partly_repo_does_not_stop_landed_lines_or_the_self_start(
        comms, monkeypatch):
    keep(comms, send("trying"), state="trying")
    queue_file.queue_file(REPO).write_bytes(b"{}")
    reached = []
    monkeypatch.setattr(notice_timer, "_close_installed", lambda **_given: None)
    monkeypatch.setattr(notice_timer.notices, "folded", lambda **_given: {})
    monkeypatch.setattr(notice_timer.landed, "retry",
                        lambda _comms: reached.append("landed"))
    monkeypatch.setattr(notice_timer.starting, "start_ready",
                        lambda **_given: reached.append("self-start"))

    assert notice_timer.scan(
        settings={"notices.tell_stalls": False}, comms=comms, clock=lambda: 0) == []
    assert reached == ["landed", "self-start"]


# -- a notice a person dropped -----------------------------------------------------------

@pytest.mark.parametrize("given", [
    pytest.param(send("refused", why="never-bound: lead-a"), id="refused"),
    pytest.param(send("unsent", outcome="offline", why="the window ended"), id="unsent"),
    pytest.param(send(delivery="held-cold"), id="held-cold"),
])
def test_a_dropped_notice_that_reached_nobody_is_never_owed(comms, retries, given):
    keep(comms, given)
    row(telling.ERROR, why="the socket broke")
    drop()
    for _pass in range(3):
        notice_timer._lander_retries(comms=comms)
    assert retries == [] and rows()[-1]["delivery"] == telling.DROPPED


def test_a_dropped_owner_row_of_a_notice_with_no_name_is_never_owed(comms, retries):
    keep(comms, why="no director is set")
    row(telling.NOBODY, to=None, teller_try=0, why="no director is set", owner=True)
    drop(to=None)
    for _pass in range(3):
        notice_timer._lander_retries(comms=comms)
    assert retries == []


def test_a_dropped_notice_that_reached_someone_is_owed_until_it_is_written(comms, retries):
    keep(comms, send(delivery="live"))
    row(telling.ERROR, why="the socket broke")
    drop()
    notice_timer._lander_retries(comms=comms)
    assert retries == [REPO] and rows()[-1]["delivery"] == "live"
    notice_timer._lander_retries(comms=comms)
    assert retries == [REPO]


# -- a lander that ended, and one that hangs ---------------------------------------------

def test_a_result_comms_settled_before_a_lander_ended_is_written_and_followed_up(
        repo, ready, lander_pass, comms, retries, write_config):
    write_config(config_text(table='director = "dir-a"'))
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.states["coder"] = "free"
    comms.outcome["lead-a"] = "offline"
    lander_pass()
    lander_pass()
    assert told("landed")[-1]["delivery"] == telling.OFFLINE
    comms.outcome["lead-a"] = "unsent"
    comms.retry_told(telling.MODULE, prefix=("lander", REPO))
    retries.clear()

    notice_timer._lander_retries(comms=comms)

    assert retries == [REPO]
    assert told("landed")[-1]["delivery"] == telling.UNSENT
    [director] = comms.to("dir-a")
    assert "It reached nobody: lead-a: unsent (the retry window ended)" in director
    notice_timer._lander_retries(comms=comms)
    assert retries == [REPO] and len(comms.to("dir-a")) == 1


def test_a_notice_owed_while_a_lander_holds_its_lock_is_retried(comms, retries, holder):
    keep(comms, send(delivery="live"))
    holder(lander.lock_file(REPO))
    assert lander.held(REPO)
    notice_timer._lander_retries(comms=comms)
    assert retries == [REPO] and rows()[-1]["delivery"] == "live"
