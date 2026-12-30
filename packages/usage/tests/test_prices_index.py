"""`prices update` names what a new snapshot does to the models the token index has seen,
and works the same with no index at all; `fetch_unknown_prices` fetches for the models the
table lacks, once a day, from a file server of the test's own."""

import http.server
import json
import threading
import time

import pytest

import moxi.store
from moxi.paths import Layout
from moxi_usage import cli, estimates, models, prices, store, thresholds

from test_cli import big_litellm, fetched  # noqa: F401  (a fixture)


def index_with(models_seen):
    conn = store.open_index()
    try:
        touched: set[int] = set()
        with moxi.store.transaction(conn):
            file_id = store.upsert_file(conn, lane="claude", path="/p/a.jsonl",
                                        touched=touched, harness="claude", rank=0,
                                        kind="main", read_at=1.0, first_ts=1.0)
            rows = [store.RequestRow(
                key=n, seq=n, ts=1.0 + n, model=model, response_model=None, provider=None,
                input=10, cache_read=0, cache_write=0, cache_write_1h=0, output=1,
                reasoning=None, service_tier=None, speed=None, harness_cost=None,
                sidechain=0, synthetic=0, turn_id=None, agent_id=None, unknown=None)
                for n, model in enumerate(models_seen)]
            store.upsert_requests(conn, file_id, rows, touched=touched)
            store.claim(conn, touched)
    finally:
        conn.close()


def test_update_names_the_index_models_it_reprices_prices_and_leaves_unpriced(
        fetched, capsys):  # noqa: F811
    fetched(big_litellm())
    index_with(["claude-opus-5-5", "brand-new-1", "mystery-9", "brand-new-1"])
    assert cli.main(["prices", "update", "--dry-run", "--json"]) == 0
    found = json.loads(capsys.readouterr().out)["in_index"]
    assert found == {"models": 3, "repriced": ["claude-opus-5-5"],
                     "priced": ["brand-new-1"], "unpriced": ["mystery-9"]}
    assert cli.main(["prices", "update", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "of the 3 models in the token index:" in out
    assert "repriced  1: claude-opus-5-5" in out and "priced    1: brand-new-1" in out
    assert "unpriced  1: mystery-9" in out


def test_update_without_an_index_still_works_and_says_so(fetched, capsys):  # noqa: F811
    fetched(big_litellm())
    assert cli.main(["prices", "update", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["written"] and result["in_index"] is None
    assert not store.index_path().exists()
    assert cli.main(["prices", "update", "--dry-run"]) == 0
    assert "no token index yet" in capsys.readouterr().out


# -- the fetch for models the table lacks ---------------------------------------------------

NOW = 1793400000.0
TODAY = "2026-10-30"
NEW = "claude-opus-5-9"
#: A model the served file gives every price a mark needs.
SERVED_ROW = {"mode": "chat", "litellm_provider": "anthropic",
              "input_cost_per_token": 5e-6, "output_cost_per_token": 25e-6,
              "cache_read_input_token_cost": 5e-7, "max_input_tokens": 1_000_000}


class Served:
    """A file server of the test's own on 127.0.0.1: `body` is what it serves, `status`
    its answer, `delay_s` how long it waits first; `asked` counts the requests."""

    def __init__(self):
        self.body, self.status, self.delay_s, self.asked = b"{}", 200, 0.0, 0
        served = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 -- http.server's name
                served.asked += 1
                time.sleep(served.delay_s)
                self.send_response(served.status)
                self.send_header("Content-Length", str(len(served.body)))
                self.end_headers()
                self.wfile.write(served.body)

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/prices.json"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=10)


def write_config(text: str) -> None:
    path = Layout("usage").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def served():
    found = Served()
    found.body = json.dumps({**big_litellm(), NEW: SERVED_ROW}).encode()
    write_config(f'[prices]\nurl = "{found.url}"\nfetch_unknown = true\n')
    yield found
    found.close()


def fetch(names, now=NOW):
    return prices.fetch_unknown_prices(names, now=now)


def test_with_the_setting_off_nothing_is_fetched(served):
    write_config(f'[prices]\nurl = "{served.url}"\n')
    found = fetch([NEW])
    assert found.state == prices.OFF and served.asked == 0
    assert not prices.fetches_path().exists() and not models.snapshot_path().exists()


def test_one_try_a_day_over_two_passes_and_two_models(served):
    first = fetch([NEW, "claude-nobody-9", NEW])
    assert first.state == prices.FETCHED and served.asked == 1
    assert first.tried == [NEW, "claude-nobody-9"]
    assert prices.read_fetches() == {NEW: NOW, "claude-nobody-9": NOW}
    second = fetch(["claude-nobody-9"], now=NOW + 300)
    assert second.state == prices.NOT_DUE and served.asked == 1
    third = fetch(["claude-nobody-9", "claude-nobody-8"], now=NOW + 600)
    assert third.state == prices.FETCHED and third.tried == ["claude-nobody-8"]
    assert served.asked == 2
    later = fetch(["claude-nobody-9"], now=NOW + prices.RETRY_S)
    assert later.state == prices.FETCHED and served.asked == 3


def test_a_model_the_table_prices_is_never_fetched_for(served):
    found = fetch(["claude-opus-5-5", ""])
    assert found.state == prices.NOTHING and served.asked == 0


@pytest.mark.parametrize("fault", ["status", "not-json", "too-small"])
def test_a_failed_or_refused_fetch_leaves_the_table_and_waits_a_day(served, fault):
    if fault == "status":
        served.status = 500
    elif fault == "not-json":
        served.body = b"<html>"
    else:
        served.body = json.dumps({NEW: SERVED_ROW}).encode()
    found = fetch([NEW])
    assert found.state == (prices.REFUSED if fault == "too-small" else prices.FAILED)
    assert found.reason and found.tried == [NEW] and found.update is None
    assert "the next try is in a day" in found.text()
    assert not models.snapshot_path().exists()
    assert thresholds.unpriced(models.table().lookup(NEW))
    assert fetch([NEW], now=NOW + 300).state == prices.NOT_DUE and served.asked == 1


def test_a_fetched_row_ends_the_estimate_and_one_still_lacking_changes_the_words(served):
    table = models.table()
    assert estimates.choice(NEW, table=table, at=NOW)[0] == estimates.BORROWED
    found = fetch([NEW, "claude-nobody-9"])
    assert found.priced == [NEW] and found.lacking == ["claude-nobody-9"]
    assert found.text() == (f"fetched the price table for {NEW}, claude-nobody-9; it "
                            f"prices {NEW}; it still lacks claude-nobody-9")
    assert found.update.written and found.update.in_index is None
    after = models.table()
    assert estimates.choice(NEW, table=after, at=NOW) == (estimates.OWN, None)
    said = estimates.remedy(after, now=NOW)
    assert said.startswith(f"the price table of {TODAY} lacks it too: add a [[model]] row")
    assert estimates.names_config(said)


def test_the_fetch_ends_after_its_time_and_writes_nothing(served, monkeypatch):
    monkeypatch.setattr(prices, "FETCH_TIMEOUT", 0.2)
    served.delay_s = 1.0
    started = time.monotonic()
    found = fetch([NEW])
    assert time.monotonic() - started < 0.9
    assert found.state == prices.FAILED and "took over" in found.reason
    deadline = time.monotonic() + 10
    while served.asked < 1 and time.monotonic() < deadline:
        time.sleep(0.05)
    time.sleep(1.5)
    assert not models.snapshot_path().exists()


def test_a_held_lock_is_busy_and_an_unreadable_config_fails(served, monkeypatch):
    import subprocess
    import sys

    holder = subprocess.Popen(
        [sys.executable, "-c", "import sys, time\nfrom moxi import files\n"
         "with files.lock(sys.argv[1]):\n    print('held', flush=True)\n"
         "    time.sleep(60)\n", str(prices.fetches_lock_path())],
        stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        monkeypatch.setattr(prices, "LOCK_WAIT_S", 0)
        assert fetch([NEW]).state == prices.BUSY
    finally:
        holder.kill()
        holder.wait(timeout=30)
        holder.stdout.close()
    assert served.asked == 0
    write_config("[prices\n")
    found = fetch([NEW])
    assert found.state == prices.FAILED and "config" in found.reason
