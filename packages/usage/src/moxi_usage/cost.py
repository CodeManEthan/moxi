"""What a group of requests cost, worked out when a report reads it and never stored.

A report sums the token columns of the claimed requests in SQL, one group per report key,
model, provider, speed, service tier, prompt-size tier and price period, and prices each
group here, through the model table (`moxi_usage.models`):

* fresh input = `input - cache_read - cache_write`, floored at 0 (sessions' `input` is the
  whole prompt, cache reads and writes included);
* the 5-minute write = `cache_write - cache_write_1h`, floored at 0;
* cost = fresh input x the input price + cache reads x the cache-read price + 5-minute
  writes x the 5-minute price + 1-hour writes x the 1-hour price + output x the output
  price. Reasoning is inside output, so it has no term of its own.

Prices are dollars per million tokens. The floors are taken per request, in SQL, before
the sums.

**Terms.** A priced group keeps each of the five products as a `Term`: the class, its
tokens, the price it paid, the dollars (`tokens x price / 1,000,000`) and where the price
came from. The group's cost is the sum of its terms' costs, so the terms always add up to
the cost. Nothing else in usage multiplies a token count by a price: a report that splits a
cost by class adds terms up and never shares a figure out by rates.

**Tiers.** A model's row may carry tiers (`above_200k`, `priority`, `flex`, `fast`,
`above_272k_priority`...), each with the conditions it applies under (`above_tokens`,
`service_tier`, `speed`) and its own prices. A group takes the tier whose conditions all
hold, the one with the most conditions first and then the highest `above_tokens`; no tier
holds, the row's own prices. A price the tier leaves out is, for a cache price, the tier's
input price times the provider's default multiplier when the table has one, else the row's
own price for it. The shipped table's fast tiers carry their own cache prices, since a
model's caching multiplier can differ from its provider's default.

**Unknown is never $0.** A model the table does not know, or a term with tokens whose
price is unknown, leaves the group unpriced: its tokens go to `unpriced_tokens` and its
cost is unknown. A request whose `unknown` names a token column the group sums counts in
`unknown_rows`, so its totals read as at least the sums shown. A cache-write count a
provider rule stands in for is the exception: when the provider bills cache writes as
input (OpenAI's default multipliers are 1.0) an unknown write count is priced inside fresh
input, the group says which rule applied, and those requests are not counted as unknown.

**Stored rows.** `price_records` prices request rows that live outside the index (the
job tables' rows), the way `moxi_usage.reports.grouped` prices the index's: grouped by
exact model, speed, service tier, prompt-size bound (`size_bound`) and price period, each
row looked up at its own time, with the same per-request floors and the same unknown
counts. A null class counts as 0 inside a floor and as unknown in the counts. Such a row
names no provider, so its model is looked up by itself; a row with no model is unpriced.

**What caching saved.** `saving(priced)` is one group's part of an estimate: the same
tokens with no cache, at the same prices. Its cache reads at the group's own input price
(`reads_at_input`), what those reads did cost (`reads_cost`), and what its cache writes
cost over the input price (`write_extra`: the 5-minute and the 1-hour writes, each at its
write price less the input price). The saving is the first less the other two. A group
with no cache read and no cache write gives zeros. A group that holds either and is
unpriced, or lacks a price one of those products needs, gives `UNKNOWN`, and a caller
that sums groups then has no saving to state. Where the provider bills a write as input
the write price is the input price, so its writes add nothing.
"""

from __future__ import annotations

import bisect
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from moxi_sessions.api import UNKNOWN

from .models import CACHE_FIELDS, ModelFacts

if TYPE_CHECKING:
    from .models import Table

#: The price fields a term reads, in the order of the cost's terms.
PRICE_TERMS = ("input", "cache_read", "cache_write_5m", "cache_write_1h", "output")
#: Where a term's price came from: the model's own row, the tier's own price, or the
#: tier's input price times the provider's default multiplier.
FROM_ROW, FROM_TIER, FROM_TIER_INPUT = "row", "tier", "tier-input"
#: The conditions a tier can carry, and the request field each is matched against.
CONDITIONS = ("above_tokens", "service_tier", "speed")
PER_MILLION = 1_000_000
#: The token columns a request can leave unknown, by the index's names: those counted in
#: `Sums.unknown_core`, and the cache-write columns counted in `Sums.unknown_write`.
CORE_CLASSES = ("input", "cache_read", "output")
WRITE_CLASSES = ("cache_write", "cache_write_1h")
TOKEN_CLASSES = ("input", "cache_read", "cache_write", "cache_write_1h", "output")


@dataclass(frozen=True, slots=True)
class Prices:
    """The prices one group pays, each a number or `UNKNOWN`, and where they came from:
    `tier` is the tier applied or None; `from_tier_input` names the cache prices a
    provider multiplier gave over the tier's input price; `from_row` names the prices a
    tier left out and the row's own gave."""

    input: Any
    output: Any
    cache_read: Any
    cache_write_5m: Any
    cache_write_1h: Any
    tier: str | None = None
    from_tier_input: tuple[str, ...] = ()
    from_row: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Sums:
    """One group's token sums. `fresh` and `write_5m` are the per-request floored terms.
    `unknown_core` counts the requests whose `unknown` names input, cache read or output;
    `unknown_any` those naming any of those or a cache-write column; `unknown_write`
    those naming a cache-write column."""

    requests: int = 0
    input: int = 0
    fresh: int = 0
    cache_read: int = 0
    cache_write: int = 0
    write_5m: int = 0
    cache_write_1h: int = 0
    output: int = 0
    unknown_core: int = 0
    unknown_any: int = 0
    unknown_write: int = 0

    @property
    def tokens(self) -> int:
        """The group's tokens: the whole prompt plus output."""
        return self.input + self.output


@dataclass(frozen=True, slots=True)
class Term:
    """One term of a group's cost. `cls` is the class (`PRICE_TERMS`); `price` is dollars
    per million tokens or `UNKNOWN`; `cost` is dollars, or `UNKNOWN` in an unpriced group;
    `price_from` is `FROM_ROW`, `FROM_TIER` or `FROM_TIER_INPUT`, or None when the model
    table does not know the model."""

    cls: str
    tokens: int
    price: Any
    cost: Any
    price_from: str | None

    def as_dict(self) -> dict[str, Any]:
        return {"class": self.cls, "tokens": self.tokens, "price": self.price,
                "cost": self.cost, "price_from": self.price_from}


@dataclass(frozen=True, slots=True)
class Priced:
    """One group's price. `cost` is dollars, or `UNKNOWN` when the group is unpriced, and
    `why` then says what was missing. `unknown_rows` counts the requests with an unknown
    count the group sums. `rule` names the provider rule that stood in for an unknown
    cache-write count, or None. `terms` are the five terms of the cost, in `PRICE_TERMS`
    order; `cost` is their sum. In an unpriced group each term keeps its tokens and the
    price where known, and every term's cost is `UNKNOWN`."""

    cost: Any
    unpriced_tokens: int
    unknown_rows: int
    prices: Prices | None
    rule: str | None = None
    why: str | None = None
    terms: tuple[Term, ...] = ()

    @property
    def priced(self) -> bool:
        return self.cost is not UNKNOWN


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def matches(tier: Mapping[str, Any], *, size: int, service_tier: str | None,
            speed: str | None) -> bool:
    """True when every condition of `tier` holds for a request whose prompt is above
    `size` tokens (the group's size bound), with that service tier and speed."""
    above = tier.get("above_tokens")
    if above is not None and not (_number(above) and size >= above):
        return False
    if "service_tier" in tier and tier["service_tier"] != service_tier:
        return False
    if "speed" in tier and tier["speed"] != speed:
        return False
    return any(name in tier for name in CONDITIONS)


def pick_tier(tiers: Any, *, size: int, service_tier: str | None,
              speed: str | None) -> tuple[str, Mapping[str, Any]] | None:
    """The tier that applies, or None: of the tiers whose conditions all hold, the one
    with the most conditions, then the highest `above_tokens`, then the first by name."""
    if not isinstance(tiers, Mapping):
        return None
    best: tuple[tuple, str, Mapping[str, Any]] | None = None
    for name in sorted(tiers):
        tier = tiers[name]
        if not isinstance(tier, Mapping):
            continue
        if not matches(tier, size=size, service_tier=service_tier, speed=speed):
            continue
        rank = (sum(1 for c in CONDITIONS if c in tier), tier.get("above_tokens") or 0)
        if best is None or rank > best[0]:
            best = (rank, name, tier)
    return None if best is None else (best[1], best[2])


def prices(facts: ModelFacts, defaults: Mapping[str, Any] | None, *, size: int = 0,
           service_tier: str | None = None, speed: str | None = None) -> Prices:
    """The prices a group pays for `facts`'s model, its tier applied. `defaults` are the
    provider's default cache multipliers from the table, or None."""
    base = {name: getattr(facts, name) for name in PRICE_TERMS}
    picked = pick_tier(facts.tiers, size=size, service_tier=service_tier, speed=speed)
    if picked is None:
        return Prices(**base)
    name, tier = picked
    out: dict[str, Any] = {}
    from_tier_input: list[str] = []
    from_row: list[str] = []
    tier_input = tier.get("input")
    for field in PRICE_TERMS:
        value = tier.get(field)
        if _number(value):
            out[field] = value
        elif (field in CACHE_FIELDS and _number(tier_input) and defaults
              and _number(defaults.get(field))):
            out[field] = float(f"{tier_input * defaults[field]:.12g}")
            from_tier_input.append(field)
        else:
            out[field] = base[field]
            from_row.append(field)
    return Prices(**out, tier=name, from_tier_input=tuple(from_tier_input),
                  from_row=tuple(from_row))


def size_bound(tokens: int, tiers: Any) -> int:
    """The prompt-size bound a prompt of `tokens` falls in: the highest `above_tokens` of
    `tiers` it is above, else 0, as the reports bound a request's prompt."""
    found = [0]
    if isinstance(tiers, Mapping):
        for tier in tiers.values():
            above = tier.get("above_tokens") if isinstance(tier, Mapping) else None
            if isinstance(above, (int, float)) and not isinstance(above, bool) \
                    and tokens > above:
                found.append(int(above))
    return max(found)


def writes_as_input(defaults: Mapping[str, Any] | None) -> bool:
    """True when the provider's rule is that a cache write bills as input: its default
    multiplier for the 5-minute write is 1.0, and for the 1-hour write 1.0 or none."""
    if not defaults:
        return False
    one_hour = defaults.get("cache_write_1h", 1.0)
    return defaults.get("cache_write_5m") == 1.0 and one_hour == 1.0


def rule_name(provider: str) -> str:
    return f"{provider}: an unknown cache-write count is billed as input"


def price_from(paid: Prices, field: str) -> str:
    """Where the price `paid` gives for `field` came from (`FROM_ROW`, `FROM_TIER`,
    `FROM_TIER_INPUT`)."""
    if paid.tier is None or field in paid.from_row:
        return FROM_ROW
    if field in paid.from_tier_input:
        return FROM_TIER_INPUT
    return FROM_TIER


def term_tokens(sums: Sums) -> tuple[tuple[str, int], ...]:
    """Each term's class and tokens, in `PRICE_TERMS` order."""
    return (("input", sums.fresh), ("cache_read", sums.cache_read),
            ("cache_write_5m", sums.write_5m), ("cache_write_1h", sums.cache_write_1h),
            ("output", sums.output))


def price(sums: Sums, facts: ModelFacts, defaults: Mapping[str, Any] | None, *,
          size: int = 0, service_tier: str | None = None, speed: str | None = None,
          paid: Prices | None = None) -> Priced:
    """Price one group's sums. See the module's text for the terms and the unknowns.

    `paid` is what `prices(facts, defaults, size=..., service_tier=..., speed=...)` gives
    for these same arguments, for a caller that prices many groups and has it already."""
    rule = None
    unknown_rows = sums.unknown_any
    if sums.unknown_write and writes_as_input(defaults):
        rule = rule_name(str(facts.provider))
        unknown_rows = sums.unknown_core
    if not facts.known:
        terms = tuple(Term(field, tokens, UNKNOWN, UNKNOWN, None)
                      for field, tokens in term_tokens(sums))
        return Priced(UNKNOWN, sums.tokens, unknown_rows, None, rule,
                      why="the model table does not know the model", terms=terms)
    if paid is None:
        paid = prices(facts, defaults, size=size, service_tier=service_tier, speed=speed)
    found: list[tuple[str, int, Any, Any]] = []
    missing = []
    for field, tokens in term_tokens(sums):
        value = getattr(paid, field)
        known = value is not UNKNOWN and _number(value)
        if not tokens:
            # a term with no tokens costs nothing, whatever its price
            found.append((field, tokens, value if known else UNKNOWN, 0.0))
        elif not known:
            missing.append(field)
            found.append((field, tokens, UNKNOWN, UNKNOWN))
        else:
            found.append((field, tokens, value, tokens * value / PER_MILLION))
    if missing:
        terms = tuple(Term(field, tokens, value, UNKNOWN, price_from(paid, field))
                      for field, tokens, value, _ in found)
        return Priced(UNKNOWN, sums.tokens, unknown_rows, paid, rule,
                      why=f"no {', '.join(missing)} price", terms=terms)
    terms = tuple(Term(field, tokens, value, amount, price_from(paid, field))
                  for field, tokens, value, amount in found)
    return Priced(sum(term.cost for term in terms), 0, unknown_rows, paid, rule,
                  terms=terms)


@dataclass(frozen=True, slots=True)
class RecordGroup:
    """One group of request rows `price_records` priced: its exact model, speed, service
    tier, prompt-size bound and price period (the number of the table's period edges at
    or before its rows' time), the facts it was priced by, its sums and its price.
    `absent` names the token classes (`TOKEN_CLASSES`) one of its rows left null; the two
    cache-write classes are not absent where a provider rule stood in for them."""

    model: str | None
    speed: str | None
    service_tier: str | None
    size: int
    period: int
    facts: ModelFacts
    sums: Sums
    priced: Priced
    absent: tuple[str, ...]


def _field(record: Any, name: str) -> Any:
    try:
        return record[name]
    except (KeyError, IndexError):
        return None


def _count(value: Any) -> int | None:
    return value if _number(value) else None


def reports_tokens(records: Iterable[Any]) -> bool:
    """Whether any of the request rows reports any token class, 0 included."""
    return any(_count(_field(record, name)) is not None
               for record in records for name in TOKEN_CLASSES)


def price_records(records: Iterable[Any], table: Table) -> list[RecordGroup]:
    """Price request rows kept outside the index, as `reports.grouped` prices the
    index's (see the module's text).

    Each record maps `requested_at`, `model`, `service_tier`, `speed` and the token
    columns by the index's names (`input`, the whole prompt; `cache_read`;
    `cache_write`; `cache_write_1h`; `output`), None where not reported; `provider` too
    when it has one. Groups come in the order their first row came."""
    edges = sorted({float(edge) for row in table.overrides
                    for edge in (row.start, row.end) if edge is not None})
    groups: dict[tuple, dict[str, Any]] = {}
    for record in records:
        model = _field(record, "model")
        model = model if isinstance(model, str) and model else None
        provider = _field(record, "provider")
        at = _field(record, "requested_at")
        at = float(at) if _number(at) else None
        facts = table.lookup(model, provider=provider, at=at)
        counts = {name: _count(_field(record, name)) for name in TOKEN_CLASSES}
        size = size_bound(counts["input"] or 0, facts.tiers)
        period = len(edges) if at is None else bisect.bisect_right(edges, at)
        speed, service_tier = _field(record, "speed"), _field(record, "service_tier")
        key = (model, provider if isinstance(provider, str) else None, speed,
               service_tier, size, period)
        group = groups.get(key)
        if group is None:
            group = groups[key] = {"first": at, "rows": []}
        elif at is not None and (group["first"] is None or at < group["first"]):
            group["first"] = at
        group["rows"].append(counts)
    out = []
    for (model, provider, speed, service_tier, size, period), group in groups.items():
        facts = table.lookup(model, provider=provider, at=group["first"])
        defaults = (table.defaults.get(facts.provider)
                    if isinstance(facts.provider, str) else None)
        sums = _record_sums(group["rows"])
        priced = price(sums, facts, defaults, size=size, service_tier=service_tier,
                       speed=speed)
        absent = {name for row in group["rows"] for name in TOKEN_CLASSES
                  if row[name] is None}
        if priced.rule is not None:
            absent -= set(WRITE_CLASSES)
        out.append(RecordGroup(model, speed, service_tier, size, period, facts, sums,
                               priced, tuple(name for name in TOKEN_CLASSES
                                             if name in absent)))
    return out


def _record_sums(rows: Iterable[Mapping[str, int | None]]) -> Sums:
    """The sums of rows' counts, as the grouped query sums the index's: fresh input and
    the 5-minute write floored at 0 per row, a null read as 0 inside a floor."""
    found = dict.fromkeys(("requests", "input", "fresh", "cache_read", "cache_write",
                           "write_5m", "cache_write_1h", "output", "unknown_core",
                           "unknown_any", "unknown_write"), 0)
    for row in rows:
        known = {name: row[name] or 0 for name in TOKEN_CLASSES}
        found["requests"] += 1
        for name in TOKEN_CLASSES:
            found[name] += known[name]
        found["fresh"] += max(known["input"] - known["cache_read"] - known["cache_write"], 0)
        found["write_5m"] += max(known["cache_write"] - known["cache_write_1h"], 0)
        core = any(row[name] is None for name in CORE_CLASSES)
        write = any(row[name] is None for name in WRITE_CLASSES)
        found["unknown_core"] += core
        found["unknown_write"] += write
        found["unknown_any"] += core or write
    return Sums(**found)


@dataclass(frozen=True, slots=True)
class Saving:
    """One group's part of what caching saved, in dollars: its cache reads at its own
    input price, what those reads did cost, and what its cache writes cost over the input
    price. `saved` is the first less the other two, and can be below 0."""

    reads_at_input: float = 0.0
    reads_cost: float = 0.0
    write_extra: float = 0.0

    @property
    def saved(self) -> float:
        return self.reads_at_input - self.reads_cost - self.write_extra


def saving(priced: Priced) -> Any:
    """What caching saved in one priced group, as a `Saving`, or `UNKNOWN`.

    Zeros for a group with no cache read and no cache write, priced or not. `UNKNOWN`
    for a group that holds either and is unpriced, or whose prices lack one the sum
    needs: the input price, and the price of each cache class it holds tokens of."""
    tokens = {term.cls: term.tokens for term in priced.terms}
    held = [cls for cls in CACHE_FIELDS if tokens.get(cls)]
    if not held:
        return Saving()
    paid = priced.prices
    if not priced.priced or paid is None:
        return UNKNOWN
    at_input = paid.input
    if at_input is UNKNOWN or not _number(at_input):
        return UNKNOWN
    found = {"reads_at_input": 0.0, "reads_cost": 0.0, "write_extra": 0.0}
    for cls in held:
        value = getattr(paid, cls)
        if value is UNKNOWN or not _number(value):
            return UNKNOWN
        if cls == "cache_read":
            found["reads_at_input"] += tokens[cls] * at_input / PER_MILLION
            found["reads_cost"] += tokens[cls] * value / PER_MILLION
        else:
            found["write_extra"] += tokens[cls] * (value - at_input) / PER_MILLION
    return Saving(**found)
