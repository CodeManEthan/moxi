"""The layers, the lookup ladder and its provenance, and the context window."""

import datetime
import json

import pytest

from conftest import doc, write_config
from moxi.config import ConfigError
from moxi_usage import api, models
from moxi_usage.settings import Override

UNKNOWN = api.UNKNOWN
DAY = datetime.datetime(2026, 10, 15, tzinfo=datetime.timezone.utc).timestamp()


def base() -> dict:
    return doc({
        "claude-a-1": {"input": 4.0, "output": 20.0, "cache_read": 0.2, "window": 200000,
                       "max_output": 64000, "provider": "anthropic"},
        "anthropic/claude-b-2": {"input": 1.0, "output": 5.0, "provider": "anthropic"},
        "azure/gpt-c": {"input": 2.0, "output": 8.0, "provider": "azure"},
        "gpt-d": {"input": 1.75, "output": 14.0, "cache_read": 0.175, "provider": "openai",
                  "window": 272000},
    }, date="2026-10-01",
        defaults={"anthropic": {"cache_read": 0.1, "cache_write_5m": 1.25,
                                "cache_write_1h": 2.0, "source": "s", "as_of": "d"},
                  "openai": {"cache_write_5m": 1.0, "cache_write_1h": 1.0, "source": "s",
                             "as_of": "d"}},
        variants={"[1m]": {"window": 1000000, "source": "s", "as_of": "d"}},
        prefixes={"claude-fam-9-": {"input": 3.0, "output": 15.0,
                                    "provenance": {"source": "supplement"}}})


def step(facts) -> tuple:
    return facts.provenance.step, facts.provenance.row


# --- the ladder, step by step ---------------------------------------------------------

def test_step_1_synthetic_is_free():
    facts = models.Table(base()).lookup("<synthetic>")
    assert step(facts) == (1, None)
    assert (facts.input, facts.output, facts.cache_read) == (0.0, 0.0, 0.0)
    assert facts.window is UNKNOWN


def test_step_2_exact():
    facts = models.Table(base()).lookup("claude-a-1")
    assert step(facts) == (2, "claude-a-1")
    assert (facts.input, facts.output, facts.cache_read, facts.window) == (4.0, 20.0, 0.2, 200000)
    assert facts.provenance.layer == "shipped" and facts.provenance.snapshot == "2026-10-01"


def test_step_3_provider_prefix_from_the_table_and_the_request():
    table = models.Table(base())
    assert step(table.lookup("claude-b-2")) == (3, "anthropic/claude-b-2")
    assert step(table.lookup("gpt-c", provider="azure")) == (3, "azure/gpt-c")
    assert step(table.lookup("gpt-c")) == (7, None)


def test_step_4_variant_laid_over_the_base():
    facts = models.Table(base()).lookup("claude-a-1[1m]")
    assert step(facts) == (4, "claude-a-1")
    assert facts.window == 1000000 and facts.input == 4.0
    assert facts.provenance.variant == "[1m]"


def test_step_4_unknown_suffix_is_stripped():
    facts = models.Table(base()).lookup("claude-a-1[fast]")
    assert step(facts) == (4, "claude-a-1") and facts.window == 200000
    assert facts.provenance.variant is None


def test_step_4_variant_over_a_dated_base():
    facts = models.Table(base()).lookup("claude-a-1-20260101[1m]")
    assert step(facts) == (4, "claude-a-1") and facts.window == 1000000


def test_step_4_variant_of_an_unknown_base_gives_its_window_and_no_price():
    facts = models.Table(base()).lookup("mystery-7[1m]")
    assert facts.provenance.step == 4 and facts.window == 1000000
    assert not facts.priced and facts.input is UNKNOWN


@pytest.mark.parametrize("model", ["claude-a-1-20260101", "claude-a-1-2026-01-01"])
def test_step_5_date_suffix(model):
    assert step(models.Table(base()).lookup(model)) == (5, "claude-a-1")


def test_step_6_longest_prefix_override_before_supplement():
    over = [Override(id="claude-fam-9-x", match="prefix", prices={"input": 9.0, "output": 9.0},
                     number=1)]
    table = models.Table(base(), overrides=over)
    assert step(table.lookup("claude-fam-9-new")) == (6, "claude-fam-9-")
    facts = table.lookup("claude-fam-9-xl")
    assert step(facts) == (6, "claude-fam-9-x") and facts.input == 9.0
    assert facts.provenance.layer == "override"


def test_step_7_unknown_is_unpriced_never_zero():
    facts = models.Table(base()).lookup("nobody-knows-me")
    assert step(facts) == (7, None) and not facts.known and not facts.priced
    for name in ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h",
                 "window", "max_output", "tiers", "provider"):
        assert getattr(facts, name) is UNKNOWN
    with pytest.raises(TypeError):
        facts.input or 0
    data = facts.as_dict()
    assert "input" not in data and "input" in data["unknown"]
    assert data["provenance"] == {"layer": None, "step": 7, "rule": "unknown"}


@pytest.mark.parametrize("model", [None, "", UNKNOWN])
def test_no_model_is_unknown(model):
    assert models.Table(base()).lookup(model).provenance.step == 7


# --- provider defaults ----------------------------------------------------------------

def test_provider_defaults_fill_missing_cache_prices_and_say_so():
    table = models.Table(base())
    facts = table.lookup("claude-a-1")
    assert (facts.cache_write_5m, facts.cache_write_1h) == (5.0, 8.0)
    assert facts.cache_read == 0.2
    assert facts.provenance.filled == ("cache_write_5m", "cache_write_1h")
    openai = table.lookup("gpt-d")
    assert (openai.cache_write_5m, openai.cache_write_1h) == (1.75, 1.75)
    azure = table.lookup("azure/gpt-c")
    assert azure.cache_read is UNKNOWN and azure.provenance.filled == ()


# --- the layers -----------------------------------------------------------------------

def test_snapshot_wins_per_model_id_and_keeps_shipped_rows():
    snap = doc({"claude-a-1": {"input": 3.0, "output": 15.0, "provider": "anthropic"}},
               date="2026-11-02")
    table = models.Table(base(), snap)
    facts = table.lookup("claude-a-1")
    assert facts.input == 3.0 and facts.window is UNKNOWN
    assert (facts.provenance.layer, facts.provenance.snapshot) == ("snapshot", "2026-11-02")
    assert table.lookup("gpt-d").provenance.layer == "shipped"
    assert table.effective_date == "2026-11-02"


def test_an_override_price_replaces_every_price_and_limits_replace_only_themselves():
    over = [Override(id="claude-a-1", prices={"input": 5.0, "output": 25.0}, number=1),
            Override(id="gpt-d", limits={"window": 400000}, number=2)]
    table = models.Table(base(), overrides=over)
    facts = table.lookup("claude-a-1")
    assert (facts.input, facts.output) == (5.0, 25.0)
    assert facts.cache_read == 0.5           # from the default, not the old $0.20
    assert facts.window == 200000
    assert facts.provenance.overridden == ("input", "output")
    assert facts.provenance.layer == "override"
    window = table.lookup("gpt-d")
    assert window.window == 400000 and window.input == 1.75 and window.cache_read == 0.175


def test_override_periods_match_the_requests_own_time():
    sept = datetime.datetime(2026, 9, 1, tzinfo=datetime.timezone.utc).timestamp()
    nov = datetime.datetime(2026, 11, 1, tzinfo=datetime.timezone.utc).timestamp()
    over = [Override(id="gpt-d", prices={"input": 9.0, "output": 9.0}, number=1),
            Override(id="gpt-d", prices={"input": 1.0, "output": 2.0}, start=sept, end=nov,
                     note="promotional", number=2)]
    table = models.Table(base(), overrides=over)
    inside = table.lookup("gpt-d", at=DAY)
    assert inside.input == 1.0 and inside.provenance.note == "promotional"
    assert inside.provenance.period == {"from": "2026-09-01", "to": "2026-11-01"}
    assert table.lookup("gpt-d", at=nov).input == 9.0
    assert table.lookup("gpt-d", at=sept - 1).input == 9.0


def test_an_override_only_model_and_its_lapse():
    nov = datetime.datetime(2026, 11, 1, tzinfo=datetime.timezone.utc).timestamp()
    over = [Override(id="private-1", prices={"input": 1.0, "output": 2.0}, end=nov, number=1)]
    table = models.Table(base(), overrides=over)
    facts = table.lookup("private-1", at=DAY)
    assert step(facts) == (2, "private-1") and facts.provenance.source == {
        "source": "config", "row": 1}
    assert table.lookup("private-1", at=nov).provenance.step == 7
    assert "private-1" in table.ids(at=DAY) and "private-1" not in table.ids(at=nov)


# --- the table in effect: files, config, the API ------------------------------------

def test_the_shipped_table_through_the_api():
    facts = api.model_facts("claude-opus-5-5")
    assert facts.priced and facts.provenance.layer == "shipped"
    assert facts.provenance.snapshot == models.shipped()["snapshot"]["date"]
    assert facts.tiers["fast"]["input"] > facts.input
    assert api.models()[0].provenance.step == 2
    assert len(api.models()) == len(models.shipped()["models"])


def test_config_overrides_reach_the_api_and_a_bad_row_raises():
    write_config('[[model]]\nid = "made-up-1"\ninput = 1.5\noutput = 6\n'
                 'from = 2026-09-01\nnote = "mine"\n')
    facts = api.model_facts("made-up-1", at=DAY)
    assert facts.input == 1.5 and facts.provenance.note == "mine"
    write_config('[[model]]\nid = "made-up-1"\ninput = -1\n')
    with pytest.raises(ConfigError, match="row 1"):
        api.model_facts("made-up-1")


def test_the_snapshot_file_is_read_and_a_bad_one_is_skipped():
    path = models.snapshot_path()
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(doc({"claude-opus-5-5": {"input": 1.0, "output": 2.0}},
                                   date="2026-12-01")))
    facts = api.model_facts("claude-opus-5-5")
    assert facts.input == 1.0 and facts.provenance.layer == "snapshot"
    path.write_text("{not json")
    assert api.model_facts("claude-opus-5-5").provenance.layer == "shipped"
    assert "snapshot" in api.table().problems[0]


def test_context_window_order():
    assert api.context_window("claude-opus-5-5", reported=258400) == 258400
    assert api.context_window("claude-opus-5-5", reported=UNKNOWN) == \
        api.model_facts("claude-opus-5-5").window
    assert api.context_window("claude-haiku-4-5") == 200000
    assert api.context_window("claude-haiku-4-5[1m]") == 1000000
    assert api.context_window("nobody-knows-me", reported=None) is UNKNOWN
    assert api.context_window("nobody-knows-me", reported=0) is UNKNOWN


def test_api_imports_nothing_heavy():
    import subprocess
    import sys

    code = ("import sys, moxi_usage.api; "
            "print(sorted(m for m in ('sqlite3', 'json', 'moxi_usage.models') "
            "if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         check=True)
    assert out.stdout.strip() == "[]"


def test_the_shipped_table_carries_litellms_license_notice():
    """The table is derived from LiteLLM's price file, so LiteLLM's MIT notice ships
    beside it in the package, and the README's License section names it."""
    from importlib import resources
    from pathlib import Path

    notice = resources.files("moxi_usage").joinpath(
        "data", "LICENSE-litellm").read_text(encoding="utf-8")
    assert "MIT License" in notice and "Copyright (c) 2023 Berri AI" in notice
    assert "The above copyright notice and this permission notice" in notice
    shipped = json.loads(resources.files("moxi_usage").joinpath("data", "models.json")
                         .read_text(encoding="utf-8"))
    assert shipped["snapshot"]["source"] == "litellm"
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    license_section = readme[readme.index("## License"):]
    assert "data/LICENSE-litellm" in license_section


# --- the shipped table's own rows for models newer than its LiteLLM snapshot -------------

NEWER = {"claude-fable-5-2": "anthropic", "claude-mythos-5-2": "anthropic",
         "claude-opus-5-6": "anthropic", "claude-sonnet-5-6": "anthropic",
         "big-pickle": "opencode", "minimax-m3.1-flash-free": "opencode",
         "space-bunny-free": "opencode"}


@pytest.mark.parametrize("model", ["claude-fable-5-2", "claude-mythos-5-2"])
def test_the_fable_and_mythos_rows_carry_every_price_the_multipliers_read(model):
    from moxi_usage import thresholds

    table = models.Table(models.shipped())
    facts = table.lookup(model)
    assert step(facts) == (2, model)
    assert facts.provider == "anthropic" and facts.provenance.filled == ()
    assert (facts.input, facts.output, facts.cache_read, facts.cache_write_5m,
            facts.cache_write_1h) == (8.0, 40.0, 0.2, 10.0, 16.0)
    assert (facts.window, facts.max_output) == (1000000, 128000)
    assert facts.tiers["fast"] == {"speed": "fast", "input": 16.0, "output": 80.0,
                                   "cache_read": 0.4, "cache_write_5m": 20.0,
                                   "cache_write_1h": 32.0}
    assert thresholds.read_multiplier(model, table=table) == (0.025, None)
    assert thresholds.write_multiplier(facts, 1.0) == (2.0, None)
    assert thresholds.write_multiplier(facts, 0.0) == (1.25, None)


@pytest.mark.parametrize(("model", "prices"), [
    ("claude-opus-5-6", (4.0, 20.0, 0.2, 5.0, 8.0)),
    ("claude-sonnet-5-6", (2.0, 10.0, 0.1, 2.5, 4.0))])
def test_the_opus_and_sonnet_5_6_rows_carry_their_window_and_every_price(model, prices):
    from moxi_usage import thresholds

    table = models.Table(models.shipped())
    facts = table.lookup(model)
    assert step(facts) == (2, model)
    assert facts.provider == "anthropic" and facts.provenance.filled == ()
    assert (facts.input, facts.output, facts.cache_read, facts.cache_write_5m,
            facts.cache_write_1h) == prices
    assert (facts.window, facts.max_output) == (1000000, 128000)
    assert thresholds.read_multiplier(model, table=table) == (0.05, None)
    assert thresholds.write_multiplier(facts, 1.0) == (2.0, None)


#: Each fast tier's prices on Anthropic's pricing page: input, output, cache read, 5-minute
#: and 1-hour cache write. The cache prices are the model's own caching multipliers over
#: the fast input price (Opus 5.5 and 5.6 read at 0.05x, Fable and Mythos 5.2 at 0.025x).
FAST = {"claude-opus-5-6": (8.0, 40.0, 0.4, 10.0, 16.0),
        "claude-opus-5-5": (8.0, 40.0, 0.4, 10.0, 16.0),
        "claude-opus-5": (10.0, 50.0, 1.0, 12.5, 20.0),
        "claude-opus-4-8": (10.0, 50.0, 1.0, 12.5, 20.0),
        "claude-fable-5-2": (16.0, 80.0, 0.4, 20.0, 32.0),
        "claude-mythos-5-2": (16.0, 80.0, 0.4, 20.0, 32.0)}


def test_every_fast_tier_carries_the_pricing_pages_own_cache_prices():
    """No fast tier's cache price is filled from the provider's default multiplier: that
    would read Opus 5.5's fast cache at 0.1x ($0.80), where Anthropic charges 0.05x."""
    from moxi_usage import cost

    table = models.Table(models.shipped())
    fast = sorted(key for key, row in models.shipped()["models"].items()
                  if "fast" in row.get("tiers", {}))
    assert fast == sorted(FAST)
    for model, want in FAST.items():
        facts = table.lookup(model)
        paid = cost.prices(facts, table.defaults.get(facts.provider), speed="fast")
        assert paid.tier == "fast" and paid.from_tier_input == () and paid.from_row == ()
        assert (paid.input, paid.output, paid.cache_read, paid.cache_write_5m,
                paid.cache_write_1h) == want, model


def test_an_opus_5_5_fast_cache_read_costs_40_cents_a_million():
    from moxi_usage import cost

    table = models.Table(models.shipped())
    facts = table.lookup("claude-opus-5-5")
    sums = cost.Sums(requests=1, input=1_000_000, cache_read=1_000_000)
    priced = cost.price(sums, facts, table.defaults.get("anthropic"), speed="fast")
    read = next(t for t in priced.terms if t.cls == "cache_read")
    assert (read.price, read.price_from) == (0.4, cost.FROM_TIER)
    assert read.cost == pytest.approx(0.40)


@pytest.mark.parametrize("model", ["big-pickle", "minimax-m3.1-flash-free",
                                   "space-bunny-free"])
def test_opencodes_free_models_are_priced_at_0_and_get_no_multiplier(model):
    from moxi_usage import thresholds

    table = models.Table(models.shipped())
    facts = table.lookup(model)
    assert step(facts) == (2, model) and facts.priced
    assert facts.provider == "opencode" and facts.provenance.filled == ()
    assert (facts.input, facts.output) == (0.0, 0.0)
    assert facts.cache_read is UNKNOWN and facts.cache_write_1h is UNKNOWN
    assert thresholds.read_multiplier(model, table=table)[0] is None
    w, why = thresholds.write_multiplier(facts, 1.0)
    assert w is None and "not above 0" in why


def test_the_newer_rows_come_from_the_supplement_with_its_source_and_date():
    rows = models.shipped()["models"]
    for model, provider in NEWER.items():
        provenance = rows[model]["provenance"]
        assert provenance["source"] == "supplement" and rows[model]["provider"] == provider
        (cited,) = provenance["supplement"]
        read = "2026-12-21" if model.endswith("-5-6") else "2026-11-20"
        assert cited["source"] and cited["as_of"] == read


def test_antigravitys_opus_5_5_at_high_thinking_is_priced_as_opus_5_5():
    """Antigravity ends a model's id with its thinking level, which is no price of its
    own: the id is found as itself, at every price and limit of the base model."""
    table = models.Table(models.shipped())
    high, base = table.lookup("claude-opus-5-5-high"), table.lookup("claude-opus-5-5")
    assert high.priced and high.provenance.step == 2
    assert high.provenance.row == "claude-opus-5-5-high"
    for name in (*models.PRICE_FIELDS, "window", "max_output", "provider"):
        assert getattr(high, name) == getattr(base, name), name
    (cited,) = models.shipped()["models"]["claude-opus-5-5-high"]["provenance"]["supplement"]
    assert "platform.claude.com" in cited["source"] and cited["as_of"] == "2026-12-30"


def test_muse_wonder_full_has_no_published_price_and_stays_unpriced():
    facts = models.Table(models.shipped()).lookup("muse-wonder-full-1.0")
    assert not facts.priced and facts.input is UNKNOWN and facts.output is UNKNOWN


# --- Grok Build's and Muse Code's models ------------------------------------------------

#: Each model id a Grok or Muse session records, with the window and the input, cached
#: input and output prices the table gives it, and the row it is found under. A price of
#: None is one nobody publishes.
HARNESS_MODELS = {
    "grok-4.7": (500000, (2.0, 0.5, 6.0), "xai/grok-4.7"),
    "grok-4.7-build": (500000, (2.0, 0.5, 6.0), "xai/grok-4.7-build"),
    "grok-4.7-build-fast": (500000, (4.0, 1.0, 12.0), "xai/grok-4.7-build-fast"),
    "grok-4.6": (500000, (2.0, 0.5, 6.0), "xai/grok-4.6"),
    "grok-4.5": (500000, (2.0, 0.3, 6.0), "xai/grok-4.5"),
    "muse-wonder-1.0": (1048576, (4.0, 0.2, 20.0), "meta/muse-wonder-1.0"),
    "muse-wonder-1.0-contributor": (1048576, None, "muse-wonder-1.0-contributor"),
    "muse-ember-1.0": (1048576, (0.1, 0.004, 0.5), "meta/muse-ember-1.0"),
    "muse-spark-1.3": (1048576, (1.25, 0.15, 4.25), "meta/muse-spark-1.3"),
    "muse-spark-1.3-contributor": (1048576, (0.1, 0.002, 0.2),
                                   "meta/muse-spark-1.3-contributor"),
    "muse-spark-1.2": (1048576, (1.25, 0.15, 4.25), "meta/muse-spark-1.2"),
    "muse-spark-1.2-contributor": (1048576, (0.1, 0.002, 0.2),
                                   "meta/muse-spark-1.2-contributor"),
}


@pytest.mark.parametrize("model", sorted(HARNESS_MODELS))
def test_grok_and_muse_ids_resolve_to_their_window_and_price(model):
    """The bare ids Grok and Muse record are found with no provider given."""
    window, prices, row = HARNESS_MODELS[model]
    table = models.Table(models.shipped())
    facts = table.lookup(model)
    assert facts.provenance.row == row
    assert facts.window == window
    assert models.context_window(model) == window
    if prices is None:
        assert facts.provenance.step == 6
        assert facts.input is UNKNOWN and facts.output is UNKNOWN
        assert not facts.priced
    else:
        assert facts.provenance.step == 3
        assert (facts.input, facts.cache_read, facts.output) == prices


def test_the_long_context_tiers_of_the_grok_and_muse_rows():
    table = models.Table(models.shipped())
    want = {"grok-4.7-build": (4.0, 1.0, 12.0), "grok-4.7-build-fast": (6.0, 1.5, 18.0),
            "muse-ember-1.0": (0.3, 0.012, 1.5)}
    for model, (inp, read, out) in want.items():
        tier = table.lookup(model).tiers["above_200k"]
        assert tier == {"above_tokens": 200000, "input": inp, "cache_read": read,
                        "output": out}, model


def test_the_grok_and_muse_rows_come_from_the_supplement_with_their_source_and_date():
    shipped = models.shipped()
    for key in ("xai/grok-4.7-build", "xai/grok-4.7-build-fast", "meta/muse-ember-1.0"):
        provenance = shipped["models"][key]["provenance"]
        (cited,) = provenance["supplement"]
        assert provenance["source"] == "supplement" and cited["as_of"] == "2026-11-29"
        assert "docs.x.ai" in cited["source"] or "dev.meta.ai" in cited["source"]
    (cited,) = shipped["prefixes"]["muse-wonder-1.0-contributor"]["provenance"]["supplement"]
    assert "dev.meta.ai" in cited["source"] and cited["fields"] == ["provider", "window"]


def test_a_request_provider_still_comes_before_the_xai_and_meta_prefixes():
    table = models.Table(doc({
        "xai/grok-z-1": {"input": 2.0, "output": 6.0, "provider": "xai"},
        "kyma/grok-z-1": {"input": 3.0, "output": 9.0, "provider": "kyma"},
    }))
    assert step(table.lookup("grok-z-1")) == (3, "xai/grok-z-1")
    assert step(table.lookup("grok-z-1", provider="kyma")) == (3, "kyma/grok-z-1")


# --- Antigravity's Gemini 4 Neon ------------------------------------------------------

#: The ids Antigravity records for Gemini 4 Neon, its thinking level at the end.
NEON_IDS = ("gemini-4-neon", "gemini-4-neon-low", "gemini-4-neon-medium",
            "gemini-4-neon-high", "gemini-4-neon-xhigh")


@pytest.mark.parametrize("model", NEON_IDS)
@pytest.mark.parametrize("provider", [None, "gemini", "google"])
def test_each_gemini_4_neon_id_is_priced_by_the_prefix_row(model, provider):
    facts = models.Table(models.shipped()).lookup(model, provider=provider)
    assert step(facts) == (6, "gemini-4-neon")
    assert facts.provider == "gemini" and facts.priced
    assert (facts.input, facts.output, facts.cache_read) == (3.0, 15.0, 0.15)
    # the page gives no cache-write price, and no provider default fills one in
    assert facts.cache_write_5m is UNKNOWN and facts.cache_write_1h is UNKNOWN
    assert facts.provenance.filled == ()


def test_another_gemini_4_model_keeps_its_own_row_and_a_near_id_is_not_neon():
    table = models.Table(models.shipped())
    argon = table.lookup("gemini-4-argon", provider="gemini")
    assert step(argon) == (3, "gemini/gemini-4-argon")
    assert (argon.input, argon.output, argon.cache_read) == (2.0, 10.0, 0.1)
    assert step(table.lookup("gemini-4-argon")) == (7, None)
    assert step(table.lookup("gemini-4-neo")) == (7, None)
    assert step(table.lookup("gemini-4-neo", provider="gemini")) == (7, None)


def test_the_gemini_4_neon_row_comes_from_the_supplement_with_its_source_and_date():
    row = models.shipped()["prefixes"]["gemini-4-neon"]
    provenance = row["provenance"]
    (cited,) = provenance["supplement"]
    assert provenance["source"] == "supplement" and cited["as_of"] == "2026-12-22"
    assert "aistudio.google.com" in cited["source"]
    assert cited["fields"] == ["cache_read", "input", "output", "provider"]
    assert {key for key in row if key != "provenance"} == set(cited["fields"])


def test_a_report_over_an_antigravity_session_on_neon_prices_every_token(tmp_path):
    from moxi.store import transaction
    from moxi_sessions import api as sessions
    from moxi_usage import reports, store

    path = tmp_path / "brain" / "brain-1" / ".system_generated" / "logs" / "transcript.jsonl"
    path.parent.mkdir(parents=True)
    steps = [{"type": "USER_INPUT", "step_index": 0, "content": "fix it"},
             {"type": "PLANNER_RESPONSE", "step_index": 1, "model": "gemini-4-neon-high",
              "input_tokens": 1200, "cache_read_tokens": 30000, "output_tokens": 800},
             {"type": "PLANNER_RESPONSE", "step_index": 2, "model": "gemini-4-neon-high",
              "input_tokens": 500, "cache_read_tokens": 40000, "output_tokens": 2500}]
    path.write_bytes(b"".join(
        json.dumps({"created_at": "2026-12-01T01:02:03Z", **entry}).encode() + b"\n"
        for entry in steps))
    source = sessions.Source("antigravity", str(path), "brain-1")
    rows = [store.request_row(record, lane="antigravity", path=str(path))
            for record in sessions.records(source, kinds={"request"})]
    assert [(row.model, row.provider) for row in rows] == [("gemini-4-neon-high", "google")] * 2

    conn = store.open_index()
    try:
        touched: set[int] = set()
        with transaction(conn):
            file_id = store.upsert_file(
                conn, lane="antigravity", path=str(path), part="", touched=touched,
                harness="antigravity", rank=0, kind="main", read_at=1.0,
                session_id="brain-1", size=100, first_ts=rows[0].ts, last_ts=rows[-1].ts)
            store.upsert_requests(conn, file_id, rows, touched=touched)
            store.claim(conn, touched)
        report = reports.models_report(conn, table=models.Table(models.shipped()))
    finally:
        conn.close()

    [row] = report.rows
    assert row["model"] == "gemini-4-neon-high"
    assert row["unpriced_tokens"] == 0 and row["unpriced_models"] == []
    assert report.unpriced_models == [] and report.total["unpriced_tokens"] == 0
    # fresh input 1,200 + 500 at $3, cache reads 30,000 + 40,000 at $0.15 and output
    # 800 + 2,500 at $15, per million tokens
    assert row["cost"] == pytest.approx((1700 * 3.0 + 70000 * 0.15 + 3300 * 15.0) / 1e6)
    assert report.total["cost"] == pytest.approx(row["cost"])
    # Antigravity records no cache-write count, so both requests still say it is unknown
    assert row["unknown_rows"] == 2 and not row["complete"]


# --- Pi's models ----------------------------------------------------------------------

def pi_request_rows(tmp_path, *calls):
    """The request rows sessions' Pi reader gives for one assistant message per
    `(provider, model, api)`."""
    from moxi_sessions import api as sessions
    from moxi_usage import store

    session = sessions.testing.PiSession(tmp_path)
    for provider, model, request_api in calls:
        session.user("Go.")
        session.assistant("Done.", provider=provider, model=model, api=request_api)
    path = str(session.write())
    source = sessions.Source("pi", path, session.session_id)
    return [store.request_row(record, lane="pi", path=path)
            for record in sessions.records(source, kinds={"request"})]


def test_a_pi_model_is_kept_as_its_provider_and_id_and_priced_by_them(tmp_path):
    rows = pi_request_rows(tmp_path, ("anthropic", "claude-a-1", "anthropic-messages"),
                           ("azure", "gpt-c", "azure-openai-responses"),
                           ("openrouter", "gpt-c", "openai-completions"))
    assert [(row.provider, row.model) for row in rows] == [
        ("anthropic", "claude-a-1"), ("azure", "gpt-c"), ("openrouter", "gpt-c")]
    table = models.Table(base())
    found = [table.lookup(row.model, provider=row.provider) for row in rows]
    assert [step(facts) for facts in found] == [(2, "claude-a-1"), (3, "azure/gpt-c"),
                                               (7, None)]
    assert found[0].priced and found[1].priced and not found[2].priced


def test_the_research_pairs_pi_model_is_priced_by_the_shipped_table(tmp_path):
    [row] = pi_request_rows(tmp_path, ("anthropic", "claude-haiku-5-5",
                                       "anthropic-messages"))
    facts = api.model_facts(row.model, provider=row.provider)
    assert facts.priced and step(facts) == (2, "claude-haiku-5-5")
    assert facts.provider == "anthropic"
