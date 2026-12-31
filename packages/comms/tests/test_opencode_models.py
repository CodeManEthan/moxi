"""The OpenCode launch model: the shipped zero-retention defaults, in order, chosen from a
model list OpenCode refreshed for this launch and read with `opencode models --verbose`.

The `opencode` here is a stub (`stub`) that answers `models --refresh` and
`models --verbose --pure` and records each call. No model, no network.
"""

from __future__ import annotations

import itertools
import json
import os
import time

import pytest

from moxi_comms.adapters import opencode_models as om
from moxi_comms.adapters import opencode_roster

IDENTITY = "coder@proj-a"
MINIMAX = "opencode/minimax-m3.1-flash-free"
GLM = "opencode/glm-5.3-flash-free"
DEEPSEEK = "opencode/deepseek-v4.1-flash-free"
PICKLE = "opencode/big-pickle"
PAID = "opencode/paid-model"

FREE = {"input": 0, "output": 0, "cache": {"read": 0, "write": 0}}
PRICED = {"input": 1.5, "output": 3, "cache": {"read": 0.1, "write": 0}}

STUB = r'''
import json, os, sys, time
argv = sys.argv[1:]
records = os.environ["STUB_RECORDS"]
with open(records, "a") as fh:
    fh.write(json.dumps({"argv": argv, "cwd": os.getcwd(),
                         "config": os.environ.get("OPENCODE_CONFIG_CONTENT")}) + "\n")
if argv[:2] == ["models", "--refresh"]:
    mode = os.environ.get("STUB_REFRESH", "")
    if mode == "slow":
        time.sleep(30)
    if mode == "exit":
        sys.exit(1)
    if mode == "fetch-fail":
        print('level=ERROR message="Failed to fetch models.dev"', file=sys.stderr)
    print("Models cache refreshed", file=sys.stderr)
    sys.exit(0)
if argv[:3] == ["models", "--verbose", "--pure"]:
    if os.environ.get("STUB_LIST") == "fail":
        sys.exit(3)
    sys.stdout.write(open(os.environ["STUB_LISTING"]).read())
    sys.exit(0)
sys.exit(2)
'''


def listing_text(models: dict) -> str:
    """What `opencode models --verbose` prints: sorted by id, each a `provider/model`
    line and its JSON, indented as OpenCode indents it."""
    out = []
    for full in sorted(models):
        provider, _, model_id = full.partition("/")
        body = {"id": model_id, "providerID": provider, "name": model_id,
                "cost": models[full]}
        out.append(f"{full}\n{json.dumps(body, indent=2)}\n")
    return "".join(out)


def write_file_order(env, order) -> None:
    """OpenCode's model list file with `order`'s models, in that order."""
    data: dict = {}
    for full in order:
        provider, _, model_id = full.partition("/")
        data.setdefault(provider, {"id": provider, "models": {}})["models"][model_id] = {}
    path = om.models_list_file(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


@pytest.fixture
def stub(tmp_path):
    """The stub `opencode`, its records, and an environment for it."""
    from moxi_dev.testing import console_script

    (tmp_path / "bin").mkdir()
    binary = console_script(tmp_path / "bin", "opencode", STUB)
    records = tmp_path / "calls.jsonl"
    listing = tmp_path / "listing.txt"
    work = tmp_path / "work"
    work.mkdir()
    env = dict(os.environ, STUB_RECORDS=str(records), STUB_LISTING=str(listing),
               XDG_CACHE_HOME=str(tmp_path / "cache"),
               OPENCODE_CONFIG_CONTENT=json.dumps({"default_agent": "build"}))
    for name in ("OPENCODE_MODELS_URL", "OPENCODE_MODELS_PATH"):
        env.pop(name, None)

    class Stub:
        def offer(self, models: dict) -> None:
            listing.write_text(listing_text(models))

        def calls(self) -> list:
            if not records.exists():
                return []
            return [json.loads(line) for line in records.read_text().splitlines()]

    found = Stub()
    found.binary, found.env, found.work = str(binary), env, str(work)
    return found


# ------------------------------------------------------------------- the shipped list

def test_the_shipped_defaults_are_the_zero_retention_free_models_in_order():
    assert opencode_roster.DEFAULT_MODELS == (MINIMAX, GLM, DEEPSEEK)
    assert opencode_roster.DEFAULT_MODEL == MINIMAX, "an alias of the first"


def test_a_row_that_names_no_model_gets_the_whole_list(tmp_path):
    roster = opencode_roster.from_table({"agents": {IDENTITY: {"cwd": str(tmp_path)}}})
    assert roster.agents[IDENTITY].models == [MINIMAX, GLM, DEEPSEEK]
    named = opencode_roster.from_table(
        {"agents": {IDENTITY: {"cwd": str(tmp_path), "model": PICKLE}}})
    assert named.agents[IDENTITY].models == [PICKLE], "a named model is kept as it is"


def test_a_later_shipped_default_is_chosen_with_a_notice_that_says_which():
    model, notice = om.choose_default(list(opencode_roster.DEFAULT_MODELS), [PICKLE, GLM])
    assert model == GLM
    assert notice == om.SHIPPED_DEFAULT.format(wanted=MINIMAX, model=GLM)


def test_with_none_of_the_shipped_defaults_offered_the_fallback_and_its_notice_hold():
    model, notice = om.choose_default(list(opencode_roster.DEFAULT_MODELS), [PICKLE])
    assert (model, notice) == (PICKLE, om.FALLBACK_MODEL.format(wanted=MINIMAX,
                                                                model=PICKLE))
    assert om.choose_default(list(opencode_roster.DEFAULT_MODELS), ["local/x"]) == \
        (None, om.NO_FREE_MODEL)


# ------------------------------------------------------------------- the listing

def test_the_listing_is_read_as_a_model_line_then_its_json():
    text = listing_text({GLM: FREE, PAID: PRICED})
    assert [full for full, _ in om.parse_listing(text)] == [GLM, PAID]
    assert om.parse_listing(text)[1][1]["cost"] == PRICED
    assert om.parse_listing("noise\n" + text + "trailing words\n")[0][0] == GLM


MODELS = {MINIMAX: FREE, GLM: FREE, PICKLE: FREE, PAID: PRICED, "zai/free-one": FREE}
ROWS = [[], [MINIMAX, GLM], ["opencode/unoffered", GLM], [PAID], ["zai/free-one"]]


@pytest.mark.parametrize("order", list(itertools.permutations(sorted(MODELS))))
def test_the_choice_over_the_listing_is_the_choice_over_the_servers_answer(order):
    """For every order of the model list file, the listing read in the file's order
    gives `free_models` and `choose_default` what a `/config/providers` answer of the
    same models, in that order, gives them."""
    server: dict = {}
    for full in order:
        provider, _, model_id = full.partition("/")
        server.setdefault(provider, {"id": provider, "models": {}})["models"][model_id] = \
            {"cost": MODELS[full]}
    from_server = om.free_models({"providers": list(server.values())})
    read = om.free_models(om.providers_answer(
        om.parse_listing(listing_text(MODELS)), list(order)))
    assert read == from_server
    for row in ROWS:
        assert om.choose_default(row or list(opencode_roster.DEFAULT_MODELS), read) == \
            om.choose_default(row or list(opencode_roster.DEFAULT_MODELS), from_server)


def test_the_free_models_keep_the_files_order(stub):
    stub.offer({MINIMAX: FREE, GLM: FREE, PICKLE: FREE, PAID: PRICED})
    write_file_order(stub.env, [PICKLE, PAID, GLM, MINIMAX])
    assert om.offered_free(stub.binary, stub.env, stub.work) == [PICKLE, GLM, MINIMAX]


@pytest.mark.parametrize("why", ["missing", "unparsable", "OPENCODE_MODELS_URL",
                                 "OPENCODE_MODELS_PATH"])
def test_without_a_readable_file_the_free_models_keep_the_listings_order(stub, why):
    stub.offer({MINIMAX: FREE, GLM: FREE, PICKLE: FREE})
    if why == "unparsable":
        path = om.models_list_file(stub.env)
        path.parent.mkdir(parents=True)
        path.write_text("{not json")
    elif why.startswith("OPENCODE_"):
        write_file_order(stub.env, [PICKLE, GLM, MINIMAX])
        stub.env[why] = "elsewhere"
    assert om.offered_free(stub.binary, stub.env, stub.work) == sorted([MINIMAX, GLM,
                                                                         PICKLE])


@pytest.mark.parametrize("mode", ["fail", "empty"])
def test_a_listing_that_fails_ends_the_read_with_its_reason(stub, mode):
    if mode == "fail":
        stub.env["STUB_LIST"] = "fail"
    else:
        stub.offer({})
    with pytest.raises(om.ModelsUnread):
        om.offered_free(stub.binary, stub.env, stub.work)


# ------------------------------------------------------------------- the choice

def test_the_refresh_runs_first_then_the_listing_both_under_the_launch_config(stub):
    stub.offer({PICKLE: FREE, GLM: FREE})
    model, notices = om.choose(list(opencode_roster.DEFAULT_MODELS), stub.binary,
                               stub.env, stub.work)
    assert (model, notices) == (GLM, [om.SHIPPED_DEFAULT.format(wanted=MINIMAX, model=GLM)])
    calls = stub.calls()
    assert [c["argv"] for c in calls] == [list(om.MODELS_REFRESH_ARGS),
                                         list(om.MODELS_LIST_ARGS)]
    assert all(c["cwd"] == stub.work for c in calls)
    assert all(json.loads(c["config"]) == {"default_agent": "build"} for c in calls)


def test_a_refresh_that_works_says_nothing(stub):
    stub.offer({MINIMAX: FREE})
    assert om.choose([MINIMAX], stub.binary, stub.env, stub.work) == (MINIMAX, [])


def write_models_list(env, age: float) -> None:
    path = om.models_list_file(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}")
    then = time.time() - age
    os.utime(path, (then, then))


@pytest.mark.parametrize("mode, reason", [
    ("fetch-fail", "Failed to fetch models.dev"),
    ("exit", "exit 1"),
    ("slow", "no answer within 0.5s"),
])
def test_a_refresh_that_fails_leaves_the_list_as_it_stands_and_says_so_with_its_age(
        stub, monkeypatch, mode, reason):
    monkeypatch.setattr(om, "MODELS_REFRESH_TIMEOUT", 0.5 if mode == "slow" else 60)
    stub.env["STUB_REFRESH"] = mode
    stub.offer({MINIMAX: FREE})
    write_models_list(stub.env, age=2 * 3600 + 30)
    started = time.monotonic()
    stale = om.refresh(stub.binary, stub.env, stub.work)
    assert stale == om.MODELS_STALE.format(reason=reason, age="last written 2 h ago")
    assert time.monotonic() - started < 15, "the refresh is bounded"


@pytest.mark.parametrize("pointed", [None, "OPENCODE_MODELS_URL", "OPENCODE_MODELS_PATH"])
def test_a_list_of_unknown_age_says_so(stub, pointed):
    stub.env["STUB_REFRESH"] = "fetch-fail"
    if pointed is not None:
        write_models_list(stub.env, age=60)
        stub.env[pointed] = "elsewhere"
    assert om.refresh(stub.binary, stub.env, stub.work) == om.MODELS_STALE.format(
        reason="Failed to fetch models.dev", age="of unknown age")


def test_a_stale_list_and_a_fallback_are_both_said(stub):
    stub.env["STUB_REFRESH"] = "exit"
    stub.offer({PICKLE: FREE, GLM: FREE})
    model, notices = om.choose(list(opencode_roster.DEFAULT_MODELS), stub.binary,
                               stub.env, stub.work)
    assert model == GLM
    assert notices == [om.MODELS_STALE.format(reason="exit 1", age="of unknown age"),
                       om.SHIPPED_DEFAULT.format(wanted=MINIMAX, model=GLM)]


@pytest.mark.parametrize("age, said", [(5, "5 s"), (125, "2 min"), (7300, "2 h"),
                                       (3 * 86400 + 60, "3 d")])
def test_the_age_reads_in_one_unit(age, said):
    assert om.age_words(age) == said


def test_on_opencode_2_the_refusal_says_where_a_price_is_and_the_way_on():
    said = om.no_price_words("2.9.1")
    assert said.startswith("OpenCode 2.9.1 gives a model's price only on its running "
                           "server, not before the launch")
    assert "moxi comms opencode --name NAME --model provider/model" in said
    assert said.endswith("install OpenCode 1 for the roster's free choice: "
                         "npm install -g opencode-ai@1")
    assert om.no_price_words(None).startswith("OpenCode 2 gives")
