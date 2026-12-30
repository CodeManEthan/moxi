"""`moxi usage`: a thin command line over `moxi_usage.api`.

    moxi usage prices [MODEL] [--provider P] [--json]
    moxi usage prices update [--dry-run] [--revert] [--json]
    moxi usage limits [--harness H] [--usage-account ID] [--no-pull] [--json]
    moxi usage points group GROUP [--json]
    moxi usage points record REPO [--json]
    moxi usage room HARNESS [--usage-account ID] [--mark WINDOW=PERCENT]... [--pace WINDOW=PACE]...
        [--wrap WINDOW=PERCENT]... [--when-unknown wait|go] [--no-pull] [--json]
    moxi usage context SESSION [--harness H] [--agent ID] [--json]
    moxi usage restart-point [SESSION [--agent ID] [--harness H]] [--json]
    moxi usage marks [SESSION] [--harness H] [--json]
    moxi usage daily|monthly|sessions|models|projects [--since DATE] [--until DATE]
        [--harness H] [--project P] [--model M] [--utc] [--no-pass] [--json]
    moxi usage terms [--by model|day|month|agent] [--session ID] [--since DATE]
        [--until DATE] [--harness H] [--project P] [--model M] [--utc] [--no-pass] [--json]
    moxi usage requests SESSION [--agent ID] [--since DATE] [--until DATE] [--harness H]
        [--project P] [--model M] [--utc] [--no-pass] [--json]
    moxi usage skills [--utc] [--no-pass] [--json]
    moxi usage index [--rebuild] [--force] [--no-wait] [--check] [--json]

An agent the launcher starts runs these at its launch's `usage_cli` level
(`moxi_usage.access`): `off` none, `own` only those naming its own session, `all` every
one. A refusal prints one line on stderr and exits 3.

`prices MODEL` prints the model's facts and where each came from, and exits 1 when the
table does not know the model; `prices` alone prints the layers in effect. `prices update`
fetches LiteLLM's price file and writes the snapshot layer (`moxi_usage.prices`); a fetch
that fails exits 75, a result usage will not use exits 3. With `--json`, each prints one
JSON object.

`limits` prints one line per harness: each window's percent used, when it resets and,
when it is filling, when it reaches 100% at the recent rate, then the age of the oldest
reading on the line. A window it cannot state says why. Under the line, a window that
reset ahead of schedule in its current period says when, from what percent, and ahead
of which reset. It exits 0 whatever the states.

`points group GROUP` prints what each opening of a group of labelled runs used, oldest
first: when it opened and closed, whether it is complete and why not, then the whole
and each part with its runs counted and not counted and its cost on each account's
window that has a figure, `at least` where the figure is a lower bound, and each run
not counted with its reason. A window whose conservative rate is more than three times
its optimistic one shows no figure: `rate not steady yet`. It exits 1 when the group
has no opening on record.

`points record REPO` prints the record of a repo's builds, the openings of its groups
that saved a guess or a result: first the share that held, over the newest 40 judged
(a complete build with a saved range), and how many landed builds were left out as
incomplete, how many of those were already above their range, and how many had no
guess; then each closed build, oldest first, with how it held and, on each account its
runs ran on that has a weekly rate, its result and the range it was given in points of
that account's week, as if all of it had run there. A build whose total is a lower
bound reads `at least`; an account whose rate is not steady shows no figure. It exits
1 when the repo has no closed build on record.

`room HARNESS` prints whether that harness has room under the marks given, and `wrap`
on its own line when a wrap mark is over. It exits 0 when there is room, 1 when there
is not, and 2 when the rule's shape is refused. No marks is room. `--no-pull` answers
from the store as it is. `--json` prints the answer as one JSON object and exits the
same way.

`context SESSION` prints how full the session's context is, or with `--agent` one of its
agents', with its denominator: `context 412,330 / 1,000,000 (41%)`. Without `--harness`
it asks every harness and refuses a session more than one holds, naming them. It exits 0
whenever it names the context's state, an unknown context included, and 2 with no
SESSION, or a session or agent it cannot find or a session in more than one harness.

`restart-point SESSION` prints the session's own restart point, or with `--agent` one of
its agents': its context, call and cycle, the numbers it is worked out from (S, P, g over
the calls it counts, w, r), the restart interval and each mark, or why there is none. It
finds the session as `context` does, with the same refusals and exit codes.

`restart-point` alone prints how a session's restart point is worked out and the starting
growth that stands in for a session's own before it has calls of its own.

`marks SESSION` prints the session's warn-at marks: its context, the notice's and the
crossing's mark with its live threshold (the one `restart-point SESSION` gives) and
state (armed, or fired and when), and its agents' fired notices; it exits 1 when the
session's context cannot be read. `marks` alone prints each session's fired marks kept
on disk, and each agent the worker ceiling has stopped.

The report verbs run the index's pass first, unless `--no-pass`, and print tokens and cost
from the index (`moxi_usage.reports`). Days are cut in the shown zone, or UTC with
`--utc`; `--since` and `--until` are days (`YYYY-MM-DD`, `YYYYMMDD`, `Nov 5`, `today`),
both included, or times (`YYYY-MM-DDTHH:MM`) in the same zone. A cost the model table
cannot give is never printed as $0: the row is marked and the tokens are counted as
unpriced. A report that counts a stored cloud copy says once, under its rows, that its
figures are a lower bound, with what sessions says the copies lack
(`lower_bound_lines`); its `--json` holds the same as `lower_bound`.

`terms` prints every term of each cost: per price group, each token class's tokens, the
price it paid and the dollars, adding up to the group's cost; then the total and the cost
split by class and price tier. `--by` groups by model (the default), day, month or, with
`--session`, the session's agents. A group it can't price prints its tokens, the prices
it has, and why it is unpriced.

`requests SESSION` prints one line per request of the session's main agent, or with
`--agent` one of its agents: its number, time, turn, model, context and percent of the
window, its tokens by class and its cost, with a line where a compaction falls; first a
header with the agent's requests, turns, compactions and window. It exits 1 when no
request of that session and agent is in range, and 2 for an argument it can't use.

`skills` prints one line per skill name loaded in the last 30 days, most loaded first:
its loads, the main sessions that loaded it and its last load, then, when the count did
not read every transcript in the window, a line for each thing it did not read. It runs
the pass first, waiting for another pass up to `index.wait_s` and exiting 75 past it;
`--no-pass` reads the index as it is. Days are cut in the shown zone, or UTC with
`--utc`. `--json` prints the report as one object (`reports.skills_answer`).

`index` runs the token index's pass (`moxi_usage.index`), prints what it did in one line,
then the index's `status` report, lane by lane (with `--json`, both). It exits 75 when
another pass holds the index past `index.wait_s` (at once with `--no-wait`), 3 when
the index's schema can't move (`--rebuild --force` drops offline archive lanes' rows to
let it), and with `--check` 1 when the stored claims differ from the `claimed` view,
naming the keys.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Sequence
from decimal import ROUND_FLOOR, Decimal, localcontext
from typing import Any

from moxi import exit as codes
from moxi import times
from moxi.config import ConfigError

from . import access
from . import harnesses

#: How many model ids `prices update` names per change before it counts the rest.
SHOWN = 20


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi usage") -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    level = access.level()
    if level == access.CLI_OFF:
        return access.print_refusal(access.OFF_LINE.format(prog=prog))
    if args[:2] == ["prices", "update"]:
        parsed_update = _update_parser(prog).parse_args(args[2:])
        if level == access.CLI_OWN:
            return access.print_refusal(
                access.OWN_LINE.format(prog=prog, command="prices update"))
        return _update(parsed_update, prog)
    parser = argparse.ArgumentParser(prog=prog, description="Model facts, limits, room "
                                     "under a limit rule, context and token costs.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    verbs.required = True
    prices = verbs.add_parser("prices", help="print a model's facts, or the model table "
                              "in effect; `prices update` fetches a new snapshot",
                              description="Print a model's facts and where each came "
                              "from, or the layers of the model table in effect. "
                              "`prices update` fetches LiteLLM's price file.")
    prices.add_argument("model", nargs="?", metavar="MODEL", help="a model id")
    prices.add_argument("--provider", help="the request's provider, for the lookup")
    prices.add_argument("--json", action="store_true", help="print one JSON object")
    limits = verbs.add_parser("limits", help="print how much of each plan window is used",
                              description="Print each plan window's percent used, when "
                              "it resets and when it fills at the recent rate, from the "
                              "readings kept in the last days.")
    limits.add_argument("--harness", choices=harnesses.LIMITS,
                        help="only this harness's windows")
    limits.add_argument("--usage-account", help="only this stable usage-account id")
    limits.add_argument("--no-pull", dest="pull", action="store_false",
                        help="never runs a harness's usage command, even when the newest "
                             "reading is stale")
    limits.add_argument("--json", action="store_true", help="print one JSON object")
    account_rows = verbs.add_parser(
        "accounts", help="read every account's sign-in and plan tier",
        description="Read every account's sign-in on demand, then print its state and "
                    "plan tier.")
    account_rows.add_argument("--json", action="store_true", help="print one JSON object")
    _points_parser(verbs)
    _room_parser(verbs)
    _context_parser(verbs)
    _restart_parser(verbs)
    _marks_parser(verbs)
    _report_verbs(verbs)
    _skills_parser(verbs)
    _index_parser(verbs)
    parsed = parser.parse_args(args)
    if level == access.CLI_OWN:
        line = access.refusal(prog, *access.command(parsed))
        if line is not None:
            return access.print_refusal(line)
    try:
        if parsed.verb == "limits":
            return _limits(parsed, prog)
        if parsed.verb == "accounts":
            return _accounts(parsed, prog)
        if parsed.verb == "points":
            return _points(parsed, prog)
        if parsed.verb == "room":
            return _room(parsed, prog)
        if parsed.verb == "context":
            return _context(parsed, prog)
        if parsed.verb == "restart-point":
            return _restart_point(parsed, prog)
        if parsed.verb == "marks":
            return _marks_verb(parsed)
        if parsed.verb in REPORT_VERBS or parsed.verb in ("terms", "requests"):
            return _report(parsed, prog)
        if parsed.verb == "skills":
            return _skills(parsed, prog)
        if parsed.verb == "index":
            return _index(parsed, prog)
        return _prices(parsed)
    except ConfigError as exc:
        print(f"{prog}: {exc}", file=sys.stderr)
        return exc.exit_code


def _update_parser(prog: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=f"{prog} prices update",
        description="Fetch LiteLLM's model price file from prices.url and write it as "
                    "the snapshot layer over the shipped model table.")
    parser.add_argument("--dry-run", action="store_true",
                        help="print what would change and write nothing")
    parser.add_argument("--revert", action="store_true",
                        help="remove the snapshot layer, so the shipped table rules again")
    parser.add_argument("--json", action="store_true", help="print one JSON object")
    return parser


# --- prices ---------------------------------------------------------------------------

def _prices(args: argparse.Namespace) -> int:
    from . import models

    if args.model is None:
        current = models.table()
        summary = models.summary(current)
        if args.json:
            print(json.dumps(summary, indent=2))
        else:
            _print_summary(summary)
        return codes.OK
    facts = models.model_facts(args.model, provider=args.provider)
    if args.json:
        print(json.dumps(facts.as_dict(), indent=2))
    else:
        _print_facts(facts)
    return codes.OK if facts.known else codes.ERROR


def _print_summary(summary: dict[str, Any]) -> None:
    print(f"model table in effect: {summary['rows']} models, snapshot of "
          f"{summary['effective_date']}")
    for layer in summary["layers"]:
        if layer["layer"] == "override":
            print(f"  override  {layer['rows']} [[model]] rows in usage's config")
            for row in layer["overrides"]:
                print(f"            {json.dumps(row)}")
        else:
            where = f"  {layer['path']}" if "path" in layer else ""
            print(f"  {layer['layer']:<9} {layer['rows']} rows, LiteLLM of "
                  f"{layer['date']}{where}")
    if summary["variants"]:
        print(f"  variants  {', '.join(summary['variants'])}")
    for problem in summary["problems"]:
        print(f"  skipped: {problem}")


def _money(value: Any) -> str:
    return f"${value:,.6g} per million tokens"


def _print_facts(facts: Any) -> None:
    data = facts.as_dict()
    provenance = data["provenance"]
    if not facts.known:
        print(f"{facts.model}: unknown. The model table has no row for it, so its tokens "
              "count as unpriced, never as $0; add a [[model]] row to usage's config to "
              "price it.")
        return
    where = [provenance["rule"]]
    if provenance.get("layer"):
        where.append(f"{provenance['layer']} layer")
    if provenance.get("snapshot"):
        where.append(f"snapshot of {provenance['snapshot']}")
    if provenance.get("row") and provenance["row"] != facts.model:
        where.append(f"row {provenance['row']}")
    if provenance.get("variant"):
        where.append(f"variant {provenance['variant']}")
    print(f"{facts.model}  ({', '.join(where)})")
    filled = set(provenance.get("filled", ()))
    overridden = set(provenance.get("overridden", ()))
    for name in ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h"):
        if name in data:
            how = (" (provider default)" if name in filled
                   else " (your config)" if name in overridden else "")
            print(f"  {name:<15} {_money(data[name])}{how}")
    for name in ("window", "max_output"):
        if name in data:
            how = " (your config)" if name in overridden else ""
            print(f"  {name:<15} {data[name]:,} tokens{how}")
    if data.get("provider"):
        print(f"  {'provider':<15} {data['provider']}")
    for tier, values in (data.get("tiers") or {}).items():
        parts = ", ".join(f"{k} {v}" for k, v in values.items())
        print(f"  tier {tier:<10} {parts}")
    if provenance.get("note"):
        print(f"  note            {provenance['note']}")
    if provenance.get("period"):
        print(f"  period          {json.dumps(provenance['period'])}")
    if data.get("unknown"):
        print(f"  unknown         {', '.join(data['unknown'])}")


# --- prices update --------------------------------------------------------------------

def _update(args: argparse.Namespace, prog: str, *, fetcher: Any = None,
            now: float | None = None) -> int:
    from . import prices

    try:
        if args.revert:
            path = prices.revert(dry_run=args.dry_run)
            if args.json:
                print(json.dumps({"reverted": path is not None and not args.dry_run,
                                  "path": None if path is None else str(path)}))
            elif path is None:
                print("no snapshot layer; the shipped table already rules")
            else:
                verb = "would remove" if args.dry_run else "removed"
                print(f"{verb} {path}; the shipped table rules")
            return codes.OK
        result = prices.update(fetcher=fetcher, now=now, dry_run=args.dry_run)
    except prices.FetchError as exc:
        print(f"{prog} prices update: {exc}", file=sys.stderr)
        return codes.TEMPFAIL
    except prices.Refused as exc:
        print(f"{prog} prices update: refused: {exc}", file=sys.stderr)
        return codes.REFUSED
    except ConfigError as exc:
        print(f"{prog} prices update: {exc}", file=sys.stderr)
        return exc.exit_code
    if args.json:
        print(json.dumps(result.as_dict(), indent=2))
        return codes.OK
    print(f"LiteLLM of {result.snapshot['date']}: {result.rows} models "
          f"(the shipped table has {result.shipped_rows})")
    for name, ids in (("added", result.added), ("repriced", result.repriced),
                      ("no longer in LiteLLM", result.removed)):
        shown = ", ".join(ids[:SHOWN])
        more = f" and {len(ids) - SHOWN} more" if len(ids) > SHOWN else ""
        print(f"  {name:<9} {len(ids)}{': ' if ids else ''}{shown}{more}")
    if result.dropped:
        shown = ", ".join(result.dropped[:SHOWN])
        more = f" and {len(result.dropped) - SHOWN} more" if len(result.dropped) > SHOWN else ""
        print(f"  supplement rows left out, their models no longer in LiteLLM: "
              f"{len(result.dropped)}: {shown}{more}")
    _print_in_index(result.in_index)
    if result.written:
        print(f"wrote {result.path}")
    else:
        print("dry run: nothing written")
    return codes.OK


def _print_in_index(found: Any) -> None:
    if found is None:
        print("  no token index yet, so no models seen in use to name")
        return
    print(f"  of the {found.models} models in the token index:")
    for name, ids in (("repriced", found.repriced), ("priced", found.priced),
                      ("unpriced", found.unpriced)):
        shown = ", ".join(ids[:SHOWN])
        more = f" and {len(ids) - SHOWN} more" if len(ids) > SHOWN else ""
        print(f"    {name:<9} {len(ids)}{': ' if ids else ''}{shown}{more}")


# --- limits ---------------------------------------------------------------------------

def _accounts(args: argparse.Namespace, prog: str) -> int:
    from moxi.store import StoreTooNew

    from . import accounts, signin

    try:
        found = accounts.all_accounts()
        states = {result.usage_account_id: result
                  for result in signin.refresh_all(force=True)}
    except StoreTooNew as exc:
        print(f"{prog} accounts: {exc}", file=sys.stderr)
        return exc.exit_code
    rows = []
    for account in found:
        status = states.get(account.id)
        if status is None:
            continue
        row = {
            "id": account.id,
            "name": account.name,
            "harness": account.harness,
            "default": account.default,
            "sign_in": status.as_dict(),
            "configured_plan": None if account.plan is None else account.plan.as_dict(),
        }
        rows.append(row)
    if args.json:
        print(json.dumps({"accounts": rows}, indent=2))
    else:
        for row in rows:
            status = states[row["id"]]
            print(signin.words(status, name=f"{row['name']} ({row['id']}, {row['harness']})"))
            plan = row["configured_plan"]
            if (plan is not None and status.state == signin.SIGNED_IN
                    and plan["tier"] is not None and status.tier is not None
                    and plan["tier"] != status.tier):
                print(f"  configured tier {plan['tier']} is not used")
    return codes.OK

def _limits(args: argparse.Namespace, prog: str, *, now: float | None = None) -> int:
    from moxi.store import StoreTooNew

    from . import limits

    try:
        result = limits.limits(harness=args.harness, now=now, pull=args.pull,
                               usage_account=args.usage_account)
    except StoreTooNew as exc:
        print(f"{prog} limits: {exc}", file=sys.stderr)
        return exc.exit_code
    except ValueError as exc:
        print(f"{prog} limits: {exc}", file=sys.stderr)
        return codes.USAGE
    if args.json:
        print(json.dumps(result.as_dict(), indent=2))
        return codes.OK
    for line in limits_lines(result):
        print(line)
    return codes.OK


def limits_lines(result: Any) -> list[str]:
    """The text of `moxi usage limits`: per harness one line of cells, the oldest age on
    it, then any note, early reset and fall under it. A window Claude reports no longer
    does not age the line: the oldest age is taken among the other cells, and among all of
    them only when every window is such a one."""
    from moxi_sessions.api import UNKNOWN

    from .claude_limits import NO_WINDOW
    from .limits import fall_words
    from .limits import unscheduled_reset_words

    lines = []
    groups = dict.fromkeys((row.usage_account_id, row.harness) for row in result.rows)
    named = []
    for account_id, harness in groups:
        rows = [row for row in result.rows
                if row.harness == harness and row.usage_account_id == account_id]
        name = (harness if account_id == harness
                else rows[0].usage_account_name or account_id or harness)
        named.append((name, rows))
    width = max((len(name) for name, _ in named), default=0)
    for name, rows in named:
        cells = [f"{name:<{width}}"] + [_cell(row, result.now, result.projection_minutes)
                                        for row in rows]
        line = "   ".join(cells)
        aged = [row for row in rows if row.age_s is not UNKNOWN]
        ages = ([row.age_s for row in aged if row.reason != NO_WINDOW]
                or [row.age_s for row in aged])
        if ages:
            line += f"   as of {format_age(max(ages))} ago"
        lines.append(line)
        for note in dict.fromkeys(row.note for row in rows if row.note):
            lines.append(f"{'':<{width}}   {note}")
        lines.extend(f"{'':<{width}}   {words}" for words in (
            unscheduled_reset_words(row, now=result.now) for row in rows) if words)
        lines.extend(f"{'':<{width}}   {words}" for words in (
            fall_words(row, now=result.now) for row in rows) if words)
    for note in result.notes:
        lines.append(f"note: {note}")
    return lines


def _cell(row: Any, now: float, projection_minutes: float | None) -> str:
    # The percent is the percent USED, and the word says so: the harnesses' own apps
    # show what is left, and a bare number reads as that.
    # Of what else the reading said, only a spend limit's dollars are worth the line.
    from .claude_limits import NO_WINDOW
    from .limits import NOT_REPORTED, dollars, format_reset

    shown = dollars(row.extra)
    extra = ""
    if shown:
        extra = " (" + ", ".join(f"{name} ${value:,.2f}" for name, value in shown) + ")"
    if row.state == "fresh":
        text = (f"{row.label} {row.used_percent:.0f}% used, resets "
                f"{format_reset(row.resets_at, now)}")
        if row.full_at is not None:
            text += f", full by {format_reset(row.full_at, now)}"
            if projection_minutes is not None:
                text += f" on a straight line over {_last_minutes(projection_minutes)}"
        return text + extra
    if row.state == "reset":
        if row.reason == NO_WINDOW:
            return f"{row.label} {row.reason}"
        if row.reason == NOT_REPORTED:
            return f"{row.label} not reported since {times.near(row.seen_at, now=now)}"
        return f"{row.label} reset since the last reading{extra}"
    return f"{row.label} unavailable ({row.reason}){extra}"


def _last_minutes(minutes: float) -> str:
    """`the last 60 minutes`, or `the last minute` for 1."""
    if minutes == 1:
        return "the last minute"
    return f"the last {minutes:g} minutes"


def format_age(seconds: float) -> str:
    """`40s`, `4m05s`, `1h04m`, `3d04h`, rounded down so a reading never looks fresher
    than it is."""
    seconds = max(int(seconds), 0)
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m{seconds % 60:02d}s"
    if seconds < 86400:
        return f"{seconds // 3600}h{(seconds % 3600) // 60:02d}m"
    return f"{seconds // 86400}d{(seconds % 86400) // 3600:02d}h"


# --- usage points ---------------------------------------------------------------------

def _points_parser(verbs: Any) -> None:
    points = verbs.add_parser(
        "points", help="print each usage account's windows in usage points: used, left, "
                       "burn and fill",
        description="Print one table per window length, each with every usage account: "
                    "used and left points (a point is one percent of the window), burn "
                    "per hour and fill time, with the provider's evidence and each "
                    "number's provenance labels.")
    points.add_argument("--usage-account", help="only this stable usage-account id")
    points.add_argument("--harness", choices=harnesses.SESSIONS,
                        help="only this harness's accounts")
    points.add_argument("--window", help="only this window name, such as 5h or 7d")
    points.add_argument("--no-pull", dest="pull", action="store_false",
                        help="do not run a harness's usage command")
    points.add_argument("--no-pass", dest="fresh", action="store_false",
                        help="read the token index without updating it")
    points.add_argument("--json", action="store_true", help="print one JSON object")
    children = points.add_subparsers(dest="points_verb", metavar="VERB")
    jobs = children.add_parser(
        "jobs", help="print what recent work costs on each window, by work label and harness")
    jobs.add_argument("--work", help="only this work label")
    jobs.add_argument("--since", metavar="WHEN",
                      help="look back to this time instead of the last 30 days")
    jobs.add_argument("--json", action="store_true", help="print one JSON object")
    group = children.add_parser(
        "group", help="print what each opening of a group of labelled runs used, by part")
    group.add_argument("group", metavar="GROUP", help="the group's label")
    group.add_argument("--json", action="store_true", help="print one JSON object")
    record = children.add_parser(
        "record", help="print a repo's builds with the usual range each was given, what "
                       "it used and whether that held")
    record.add_argument("repo", metavar="REPO", help="the repo the builds were made in")
    record.add_argument("--json", action="store_true", help="print one JSON object")


def _points(args: argparse.Namespace, prog: str) -> int:
    from moxi.files import LockTimeout
    from moxi.store import StoreError

    from . import points

    try:
        if args.points_verb == "group":
            return _points_group(args)
        if args.points_verb == "record":
            return _points_record(args)
        if args.points_verb == "jobs":
            since = _point_since(args.since) if args.since else None
            result = points.usage_point_jobs(work=args.work, since=since)
            lines = point_job_lines(result)
        else:
            result = points.usage_points(
                usage_account=args.usage_account, harness=args.harness,
                window=args.window, fresh=args.fresh, pull=args.pull)
            lines = point_lines(result)
    except (ValueError, ConfigError) as exc:
        print(f"{prog} points: {exc}", file=sys.stderr)
        return codes.USAGE
    except LockTimeout as exc:
        print(f"{prog} points: {exc}", file=sys.stderr)
        return codes.TEMPFAIL
    except StoreError as exc:
        print(f"{prog} points: {exc}", file=sys.stderr)
        return getattr(exc, "exit_code", codes.ERROR)
    if args.json:
        print(json.dumps(result.as_dict(), indent=2))
    else:
        for line in lines:
            print(line)
    return codes.OK


def _points_group(args: argparse.Namespace) -> int:
    from . import groups, points

    group = groups._text(args.group, "group")
    results = points._group_usage_results(group)
    if args.json:
        print(json.dumps({"group": group,
                          "openings": [item.as_dict() for item in results]}, indent=2))
    elif not results:
        print(f"{group}: no opening on record")
    else:
        for line in point_group_lines(results):
            print(line)
    return codes.OK if results else codes.ERROR


def _points_record(args: argparse.Namespace) -> int:
    from . import groups, usual

    repo = groups._text(args.repo, "repo")
    result = usual.usage_record(repo)
    if args.json:
        print(json.dumps(result.as_dict(), indent=2))
    elif not result.entries:
        print(f"{repo}: no closed build on record")
    else:
        for line in point_record_lines(result):
            print(line)
    return codes.OK if result.entries else codes.ERROR


#: How each state of a build reads in `points record`.
_HELD_WORDS = {
    "inside": "inside its usual range",
    "above": "above its usual range",
    "below": "below its usual range",
    "not known": "not known",
    "no guess": "no guess was saved",
    "no range": "no usual range was known when it was guessed",
    "dropped": "dropped",
    "no result": "no result was saved",
}


def point_record_lines(result: Any) -> list[str]:
    """The text of ``moxi usage points record``: the share that held and what was left
    out, then a line per closed build."""
    if result.judged:
        head = (f"{result.repo}: inside its usual range {result.inside} of the last "
                f"{result.judged} judged ({result.share:.0%})")
    else:
        head = f"{result.repo}: no build judged yet"
    left = [f"{result.incomplete} incomplete"]
    if result.incomplete_above:
        left[0] += f" ({result.incomplete_above} of them already above)"
    left.append(f"{result.no_guess} with no guess")
    lines = [f"{head}; left out: {', '.join(left)}"]
    lines.extend("  " + _record_line(item) for item in result.entries)
    return lines


def _record_line(entry: Any) -> str:
    """One closed build of a record: when it closed, how it held, its figures."""
    record = entry.record
    opening = record.opening
    words = _HELD_WORDS.get(entry.held.state, entry.held.state)
    result = record.result
    is_bound = result is not None and not result.is_complete
    if is_bound and entry.held.state != "not known":
        words += ", incomplete"
    shown = []
    for item in entry.figures:
        if item.reason is not None:
            shown.append(f"{item.account_name}: {item.reason}")
            continue
        text = "?" if item.used is None else (
            _point_lower_bound_text(item.used) if is_bound else _points_text(item.used))
        if item.low is not None and item.high is not None:
            low = "under 0.1" if item.low < 0.1 else _points_text(item.low)
            text += f" (usual {low} to {_points_text(item.high)})"
        shown.append(f"{item.account_name}'s week: {text} of 100")
    line = f"{opening.group}: closed {times.moment(opening.closed_at)}: {words}"
    if shown:
        line += "; " + "; ".join(shown)
    if result is not None and result.cloud_checks:
        line += "; cloud checks not counted"
    return line


def point_group_lines(results: Sequence[Any]) -> list[str]:
    """The text of ``moxi usage points group``: per opening, a line that says when it
    opened and closed and whether it is complete, the whole, each part, and each run
    not counted; then each unpriced model once with its fix."""
    from . import groups, points

    lines = []
    for result in results:
        opening = result.opening
        closed = ("still open" if opening.is_open else
                  f"{'closed' if opening.outcome == groups.FINISHED else opening.outcome} "
                  f"{times.moment(opening.closed_at)}")
        state = ("complete" if result.is_complete
                 else "incomplete (" + "; ".join(result.reasons) + ")")
        lines.append(f"{opening.group}: opened {times.moment(opening.opened_at)}, "
                     f"{closed}: {state}")
        for item in (result.whole, *result.parts):
            lines.append("  " + _group_part_line(item))
        lines.extend(
            f"  not counted: {run.run_id} ({run.part}): {run.state}"
            for run in result.runs if not run.is_counted and run.state != points.NO_TURN)
    unpriced = dict.fromkeys(model for result in results
                             for model in result.unpriced_models)
    lines.extend(f"note: {model} has no price, so a figure it meant is unknown; "
                 f"{points.PRICE_FIX}" for model in unpriced)
    return lines


def _group_part_line(item: Any) -> str:
    """One part of an opening, or the whole: its runs, its share and its cost on each
    window that has a figure, or why the first has none."""
    runs = f"{item.counted_runs} {'run' if item.counted_runs == 1 else 'runs'} counted"
    if item.uncounted_runs:
        runs += f", {item.uncounted_runs} not counted"
    if item.no_turn_runs:
        runs += f", {item.no_turn_runs} started no turn"
    if item.share is not None:
        runs += f", {item.share:.0%} of the whole"
    costs = []
    for found in item.costs:
        value = found.points.typical
        if found.window is None or value.value is None:
            continue
        name = found.account_name
        if found.limit_id is not None and found.limit_id not in _main_limits():
            name = f"{name} [{found.limit_id}]"
        amount = (_point_lower_bound_text(value.value) if item.is_lower_bound
                  else _points_text(value.value))
        costs.append(f"{name} {found.window} {amount} of 100" + _point_marks(value))
    if not costs:
        reason = next((found.reason for found in item.costs if found.reason), None)
        costs = ["no usage account" if reason is None else f"? ({reason})"]
    return f"{'whole' if item.part is None else item.part}: {runs}; " + "; ".join(costs)


def _point_lower_bound_text(value: float) -> str:
    """Round a lower bound down, keeping the first nonzero place below a tenth."""
    bound = Decimal(str(value))
    places = max(1, -bound.adjusted())
    with localcontext(rounding=ROUND_FLOOR):
        return f"at least {bound:.{places}f}"


#: The window lengths `points` always tables, in this order, with every account.
_POINT_TABLES = (300, 10_080)


def point_lines(result: Any) -> list[str]:
    """The text of ``moxi usage points``: one table per window length, `5h` and `7d`
    with every account, then any other length with the accounts that have it."""
    from moxi.harnesses import display_name

    from . import points, windows

    lengths = list(_POINT_TABLES)
    lengths += sorted({window.window_minutes for account in result.accounts
                       for window in account.windows} - set(lengths))
    lines = []
    for minutes in lengths:
        if lines:
            lines.append("")
        lines.append(f"{windows.LABELS.get(minutes, f'{minutes}m')} windows")
        lines.append("account  harness  plan  used  left  burn  fills  evidence")
        for account in result.accounts:
            plan = (account.plan or {}).get("tier") or "incomplete"
            head = f"{account.name}  {display_name(account.harness)}  {plan}"
            found = [window for window in account.windows
                     if window.window_minutes == minutes]
            if account.reason is not None:
                if minutes in _POINT_TABLES:
                    lines.append(f"{head}  ?  ?  ?  ?  {account.reason}")
                continue
            if not found:
                if minutes in _POINT_TABLES:
                    lines.append(f"{head}  {points.NO_SUCH_WINDOW}")
                continue
            for window in found:
                name = account.name
                if window.limit_id != windows.MAIN_LIMIT.get(account.harness):
                    name = f"{name} [{window.limit_id}]"
                lines.append(f"{name}  {display_name(account.harness)}  {plan}  "
                             + "  ".join(_point_row(window)))
    lines.extend(f"note: {note}" for note in result.notes)
    lines.extend(f"note: {model} has no price, so a figure it meant is unknown; "
                 f"{points.PRICE_FIX}" for model in result.unpriced_models)
    return lines


def _point_row(window: Any) -> list[str]:
    """A window's used, left, burn, fills and evidence cells."""
    calibration = window.calibration
    ready = calibration.state == "ready"
    burn = (_point_cell(window.burn_per_hour, per_hour=True) if ready
            else calibration.state)
    if window.usage_points_left.value is None:
        fills = "?"
    elif not ready:
        fills = calibration.state
    elif window.fills_at.value is None:
        fills = f"? ({window.fill_reason})"
    elif window.fill_reason == "resets first":
        fills = "resets first"
    else:
        fills = (times.moment(window.fills_at.value, show_seconds=True)
                 + _point_marks(window.fills_at))
    reset = "?" if window.resets_at is None else times.moment(
        window.resets_at, show_seconds=True)
    age = "?" if window.reading_age_s is None else times.duration(window.reading_age_s)
    pace = _percent_rate_cell(window.provider_percent_per_hour)
    evidence = (f"age {age}, reset {reset}, provider pace {pace}; {calibration.state}: "
                f"{calibration.intervals} intervals, {calibration.partial_intervals} "
                f"left out, {calibration.quanta:.1f} points of movement")
    if calibration.reasons:
        evidence += "; " + "; ".join(calibration.reasons)
    if ready and window.fills_at.value is None and window.usage_points_left.value is not None:
        evidence += f"; {window.fill_reason}"
    return [_point_cell(window.usage_points_used), _point_cell(window.usage_points_left),
            burn, fills, evidence]


def point_job_lines(result: Any) -> list[str]:
    """The text of ``moxi usage points jobs``: one line per work label and harness, with
    its typical job's cost and the low-to-high range on every window of every account,
    then each unpriced model once with its fix."""
    from moxi.harnesses import display_name

    from . import points

    lines = []
    for profile in result.profiles:
        head = (f"{profile.work} on {display_name(profile.harness)}, {profile.jobs} "
                f"{'job' if profile.jobs == 1 else 'jobs'}: ")
        if profile.reason is not None:
            body = f"? ({profile.reason}"
            if profile.no_tokens_clear_at is not None:
                body += f"; the last leaves on {times.day(profile.no_tokens_clear_at)}"
            body += ")"
        else:
            parts = []
            for item in profile.costs:
                name = item.account_name
                if item.window is None:
                    parts.append((f"{name} ? ({item.reason})", False))
                    continue
                if item.limit_id is not None and item.limit_id not in _main_limits():
                    name = f"{name} [{item.limit_id}]"
                if item.typical.typical.value is None:
                    parts.append((f"{name} {item.window} ? ({item.reason})", False))
                    continue
                first = not any(part[1] for part in parts)
                word, range_word = ("typical ", "range ") if first else ("", "")
                parts.append((
                    f"{name} {item.window} {word}{_points_text(item.typical.typical.value)} "
                    f"of 100 ({range_word}{_points_text(item.low.typical.value)}-"
                    f"{_points_text(item.high.typical.value)})"
                    + _point_marks(item.typical.typical), True))
            body = "; ".join(part[0] for part in parts) or "no usage account"
        if profile.no_end_runs:
            count = profile.no_end_runs
            body += (f"; {count} {'run has' if count == 1 else 'runs have'} "
                     "no end recorded")
        lines.append(head + body)
    unpriced = dict.fromkeys(model for profile in result.profiles
                             for model in profile.unpriced_models)
    lines.extend(f"note: {model} has no price, so a figure it meant is unknown; "
                 f"{points.PRICE_FIX}" for model in unpriced)
    return lines


def _main_limits() -> set[str]:
    from . import windows

    return set(windows.MAIN_LIMIT.values())


def _points_text(value: float | None) -> str:
    """A usage point in text: one decimal, `under 0.1` for a small share."""
    from .points import shown_points

    return "?" if value is None else shown_points(value)


def _point_marks(value: Any) -> str:
    """A value's labels and the token classes missing from it."""
    marks = list(value.provenance_labels)
    if value.absent_classes:
        marks.append("absent " + " and ".join(value.absent_classes))
    return " [" + ", ".join(marks) + "]"


def _point_cell(value: Any, *, per_hour: bool = False) -> str:
    if value.value is None:
        return "?" + _point_marks(value)
    return f"{_points_text(value.value)}{'/h' if per_hour else ''}" + _point_marks(value)


def _percent_rate_cell(value: Any) -> str:
    shown = "?" if value.value is None else f"{value.value:.1f}%/h"
    return shown + _point_marks(value)


def _point_since(value: str) -> float:
    from . import reports

    text = _bound_text(value, utc=False)
    found = reports.bound(text, reports.Zone(), end=False)
    assert found is not None
    return found


# --- room -----------------------------------------------------------------------------

class _OrderedMarks(argparse.Action):
    """Record --mark, --pace and --wrap in the order they were given."""

    def __call__(self, parser, namespace, values, option_string=None):
        found = getattr(namespace, self.dest)
        if found is None:
            found = []
            setattr(namespace, self.dest, found)
        kind = {"--mark": "mark", "--pace": "pace", "--wrap": "wrap"}[option_string]
        found.append((kind, values))


def _room_parser(verbs: Any) -> None:
    room = verbs.add_parser(
        "room", help="print whether a harness has room under the marks given",
        description="Print whether a harness has room under the marks given. "
                    "Exits 0 when it has room, 1 when it does not, and 2 when the "
                    "rule's shape is refused.")
    room.add_argument("harness", metavar="HARNESS", help="the harness to ask")
    room.add_argument("--usage-account", help="the stable usage-account id to ask")
    room.add_argument("--mark", action=_OrderedMarks, dest="ordered", default=None,
                      metavar="WINDOW=PERCENT",
                      help="a percent mark; repeat for more than one, in order")
    room.add_argument("--pace", action=_OrderedMarks, dest="ordered", default=None,
                      metavar="WINDOW=PACE",
                      help="a pace mark; repeat for more than one, in order")
    room.add_argument("--wrap", action=_OrderedMarks, dest="ordered", default=None,
                      metavar="WINDOW=PERCENT",
                      help="a wrap mark at a percent; repeat for more than one")
    room.add_argument("--when-unknown", choices=("wait", "go"),
                      help="what to answer when a mark cannot be told; wait by default")
    room.add_argument("--min-usage-points-left", type=float, metavar="POINTS",
                      help="the usage points of 100 each window must keep after the job")
    room.add_argument("--when-usage-points-unknown", choices=("wait", "go"),
                      help="what to answer when the floor cannot be told on a window; "
                           "wait by default")
    room.add_argument("--work", help="the job's work label, whose profile the floor reads")
    room.add_argument("--no-pull", dest="pull", action="store_false",
                      help="never runs a harness's usage command, even when the newest "
                           "reading is stale")
    room.add_argument("--json", action="store_true", help="print one JSON object")


def _room(args: argparse.Namespace, prog: str) -> int:
    from moxi.store import StoreTooNew

    from .limits import RuleError, room

    mapping, problems = _command_rule(args)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        return codes.USAGE
    try:
        answer = room(args.harness, mapping, pull=args.pull,
                      usage_account=args.usage_account, work=args.work)
    except StoreTooNew as exc:
        print(f"{prog} room: {exc}", file=sys.stderr)
        return exc.exit_code
    except RuleError as exc:
        print(exc, file=sys.stderr)
        return codes.USAGE
    except ValueError as exc:
        print(f"{prog} room: {exc}", file=sys.stderr)
        return codes.USAGE
    if args.json:
        print(json.dumps(answer.as_dict(), indent=2))
    else:
        print(answer.why)
        if answer.wrap:
            print("wrap")
    return codes.OK if answer.has_room else codes.ERROR


def _command_rule(args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    """The rule mapping the flags name, and every problem with their shape."""
    from .limits import _shape_problems

    problems: list[str] = []
    marks: list[dict[str, Any]] = []
    wrap_marks: list[dict[str, Any]] = []
    for kind, text in args.ordered or ():
        parsed = _split_pair(text)
        if parsed is None:
            problems.append(f"{kind}: {text!r} is not WINDOW=NUMBER")
            continue
        window, number = parsed
        if kind == "wrap":
            wrap_marks.append({"window": window, "percent": number})
        elif kind == "pace":
            marks.append({"window": window, "pace": number})
        else:
            marks.append({"window": window, "percent": number})
    mapping: dict[str, Any] = {}
    if marks:
        mapping["marks"] = marks
    if wrap_marks:
        mapping["wrap_marks"] = wrap_marks
    if args.when_unknown is not None:
        mapping["when_unknown"] = args.when_unknown
    if args.min_usage_points_left is not None:
        mapping["min_usage_points_left"] = args.min_usage_points_left
    if args.when_usage_points_unknown is not None:
        mapping["when_usage_points_unknown"] = args.when_usage_points_unknown
    problems.extend(_shape_problems(mapping))
    return mapping, problems


def _split_pair(text: str) -> tuple[str, int | float] | None:
    """`WINDOW=NUMBER`, or None when `text` is not that."""
    window, sep, raw = text.partition("=")
    if not sep or window == "" or raw == "":
        return None
    try:
        number = float(raw)
    except ValueError:
        return None
    if not math.isfinite(number):
        return None
    if number.is_integer():
        number = int(number)
    return window, number


# --- context --------------------------------------------------------------------------

def _context_parser(verbs: Any) -> None:
    context = verbs.add_parser(
        "context", help="print how full a session's context is",
        description="Print how full a session's context is, from its newest request: "
                    "the tokens, the window and the percent used.")
    context.add_argument("session", nargs="?", metavar="SESSION",
                         help="the session id (a Codex thread id, an OpenCode session id)")
    context.add_argument("--harness", choices=harnesses.SESSIONS,
                         help="the harness that holds the session; else each is asked")
    context.add_argument("--agent", metavar="ID", help="one of the session's agents")
    context.add_argument("--json", action="store_true", help="print one JSON object")


def _context(args: argparse.Namespace, prog: str) -> int:
    from .context import context

    if not args.session:
        print(f"{prog} context: give a SESSION id; nothing stamped tells usage the "
              "current session", file=sys.stderr)
        return codes.USAGE
    found = context(args.session, harness=args.harness, agent_id=args.agent)
    if not found.found:
        print(f"{prog} context: {found.reason}", file=sys.stderr)
        return codes.USAGE
    if args.json:
        print(json.dumps(found.as_dict(), indent=2))
    else:
        print(found.text())
        if found.known and found.reason:
            print(f"note: {found.reason}")
    return codes.OK


# --- marks ------------------------------------------------------------------------------

def _marks_parser(verbs: Any) -> None:
    marks = verbs.add_parser(
        "marks", help="print a session's warn-at marks, or every session's fired marks",
        description="Print a session's warn-at marks: its context, each mark in force "
                    "with its threshold and state, and its agents' fired notices. With "
                    "no SESSION, print the fired marks kept on disk and the agents "
                    "the worker ceiling has stopped.")
    marks.add_argument("session", nargs="?", metavar="SESSION",
                       help="the session id (a Codex thread id, an OpenCode session id)")
    marks.add_argument("--harness", choices=harnesses.SESSIONS,
                       help="the harness that holds the session; else each is asked")
    marks.add_argument("--json", action="store_true", help="print one JSON object")


def _marks_verb(args: argparse.Namespace) -> int:
    from . import marks

    if args.session:
        found = marks.mark(args.session, harness=args.harness)
        if args.json:
            print(json.dumps(found.as_dict(), indent=2))
        else:
            for line in found.lines():
                print(line)
        return codes.OK if found.tokens is not marks.UNKNOWN else codes.ERROR
    from .ceiling import latched

    files = marks.fired()
    stopped = latched()
    if args.json:
        print(json.dumps({"fired": [f.as_dict() for f in files],
                          "ceiling": [a.as_dict() for a in stopped]}, indent=2))
        return codes.OK
    if not files:
        print("no fired marks kept")
    for agent in stopped:
        grown = f"grew {agent.growth:,}" if agent.growth is not None else "grew past it"
        when = _local(agent.at) if agent.at is not None else "?"
        print(f"{agent.session_id} agent {agent.agent_id}: past the worker ceiling "
              f"({grown} against {agent.threshold if agent.threshold is not None else '?'}) "
              f"since {when}")
    for item in files:
        for reader, purposes in sorted(item.readers.items()):
            for name, rec in sorted(purposes.items()):
                at = rec.get("fired_at") if isinstance(rec, dict) else None
                when = _local(at) if isinstance(at, (int, float)) else "?"
                who = "" if reader == "main" else f" agent {reader}"
                print(f"{item.harness} {item.session_id}{who}: {name} {rec.get('mark')} "
                      f"fired {when}")
    return codes.OK


# --- the restart point ------------------------------------------------------------------

def _restart_parser(verbs: Any) -> None:
    restart = verbs.add_parser(
        "restart-point", help="print a session's restart point and its warn-at marks",
        description="Print a session's own restart point, worked out from its own calls, "
                    "and each warn-at mark's threshold in tokens. With no SESSION, print "
                    "how it is worked out.")
    restart.add_argument("session", nargs="?", metavar="SESSION",
                         help="the session id (a Codex thread id, an OpenCode session id)")
    restart.add_argument("--harness", choices=harnesses.SESSIONS,
                         help="the harness that holds the session; else each is asked")
    restart.add_argument("--agent", metavar="ID", help="one of the session's agents")
    restart.add_argument("--json", action="store_true", help="print one JSON object")


def _restart_point(args: argparse.Namespace, prog: str) -> int:
    from .marks import session_restart_point
    from .thresholds import STARTING_GROWTH_TOKENS, STARTING_WEIGHT_CALLS

    if not args.session:
        if args.agent is not None or args.harness is not None:
            print(f"{prog} restart-point: --agent and --harness name a session's reader; "
                  "give a SESSION id", file=sys.stderr)
            return codes.USAGE
        if args.json:
            print(json.dumps({"starting_growth": STARTING_GROWTH_TOKENS,
                              "starting_weight": STARTING_WEIGHT_CALLS}, indent=2))
            return codes.OK
        print("each session works its restart point out from its own calls: S, P, its "
              "growth per call and its model's prices; give a SESSION to see one")
        print(f"before a session has calls of its own, its growth starts at "
              f"{STARTING_GROWTH_TOKENS:,} tokens a call, counted as "
              f"{STARTING_WEIGHT_CALLS} calls of its own")
        return codes.OK
    found = session_restart_point(args.session, agent_id=args.agent, harness=args.harness)
    if not found.found:
        print(f"{prog} restart-point: {found.reason}", file=sys.stderr)
        return codes.USAGE
    if args.json:
        print(json.dumps(found.as_dict(), indent=2))
    else:
        for line in found.lines():
            print(line)
    return codes.OK


# --- reports --------------------------------------------------------------------------

REPORT_VERBS = {
    "daily": "tokens and cost by day and model",
    "monthly": "tokens and cost by month and model",
    "sessions": "tokens and cost by session, its subagents included",
    "models": "tokens and cost by model, with where each price came from",
    "projects": "tokens and cost by project, or by directory where no project is known",
}


def _report_verbs(verbs: Any) -> None:
    for verb, text in REPORT_VERBS.items():
        parser = verbs.add_parser(verb, help=text, description=f"Print {text}, from the "
                                  "token index. The index's pass runs first.")
        _report_args(parser)
    terms = verbs.add_parser(
        "terms", help="every term of each cost: tokens x price per class, by model, day, "
                      "month or agent",
        description="Print every term of each cost from the token index: per price "
                    "group, each class's tokens, the price paid and the dollars, then the "
                    "cost split by class and price tier. The index's pass runs first.")
    terms.add_argument("--by", choices=("model", "day", "month", "agent"), default="model",
                       help="group by model (the default), day, month, or the agents of "
                            "--session")
    terms.add_argument("--session", metavar="ID", help="count one session only")
    _report_args(terms)
    requests = verbs.add_parser(
        "requests", help="one line per request of a session's agent, with its context "
                         "and compactions",
        description="Print one line per request of one session's agent from the token "
                    "index: tokens by class, cost, context against the window, turn, and "
                    "where a compaction falls. The index's pass runs first.")
    requests.add_argument("session", metavar="SESSION",
                          help="the session id (a sessions row's id)")
    requests.add_argument("--agent", metavar="ID",
                          help="one of the session's agents (default: main)")
    _report_args(requests)


def _report_args(parser: Any) -> None:
    parser.add_argument("--since", metavar="DATE",
                        help="the first day to count (YYYY-MM-DD, YYYYMMDD, Nov 5, "
                             "today, yesterday or tomorrow), or a time to count from "
                             "(YYYY-MM-DDTHH:MM)")
    parser.add_argument("--until", metavar="DATE",
                        help="the last day to count, as --since, included; or a time "
                             "to count up to")
    parser.add_argument("--harness", choices=harnesses.SESSIONS,
                        help="count one harness only")
    parser.add_argument("--project", metavar="KEY",
                        help="count one project: its key, or the directory a row "
                             "with no project shows")
    parser.add_argument("--model", metavar="MODEL", help="count one model only")
    parser.add_argument("--utc", action="store_true",
                        help="cut days in UTC, not the shown zone")
    parser.add_argument("--no-pass", action="store_true",
                        help="read the index as it is, without running its pass")
    parser.add_argument("--json", action="store_true", help="print one JSON object")


#: What `--since` and `--until` read, as a refusal names them.
BOUND_FORMS = ("a day (2026-11-05, 20261105, Nov 5, today, yesterday or tomorrow) or a "
               "time (2026-11-05T10:00)")
#: The days `today`, `yesterday` and `tomorrow` name, as days after today.
_AHEAD = {"today": 0, "yesterday": -1, "tomorrow": 1}


def _bound_text(text: str, *, utc: bool) -> str:
    """`--since` or `--until` as `reports.bound` reads it: a compact day (`20261105`) as
    its `YYYY-MM-DD`, a time (`2026-11-05T10:00`) as given, in the zone days are cut in;
    any other text as `times.read_day` reads a day, with `today`, `yesterday` and
    `tomorrow` UTC's days under `--utc`. Raises `ValueError` naming every form."""
    import datetime as dt

    plain = text.strip()
    try:
        if len(plain) == 8 and plain.isdigit():
            return dt.date(int(plain[:4]), int(plain[4:6]), int(plain[6:])).isoformat()
        if len(plain) > 10 and plain[10:11] in ("T", "t", " "):
            dt.datetime.fromisoformat(plain)
            return plain
        if utc and plain.lower() in _AHEAD:
            import time

            today = dt.datetime.fromtimestamp(time.time(), dt.UTC).date()
            return (today + dt.timedelta(days=_AHEAD[plain.lower()])).isoformat()
        return times.read_day(plain)
    except ValueError as exc:
        weekday = "names a weekday" in str(exc)
        said = str(exc).split("; ", 1)[0] if weekday else f"{text!r} is not a day or a time"
        raise ValueError(f"{said}; give {BOUND_FORMS}") from exc


def _report(args: argparse.Namespace, prog: str) -> int:
    from moxi.files import LockTimeout
    from moxi.store import StoreError

    from . import reports

    extra: dict[str, Any] = {}
    if args.verb == "terms":
        extra = {"by": args.by, "session": args.session}
    elif args.verb == "requests":
        extra = {"session": args.session, "agent": args.agent}
    since = until = None
    try:
        since = _bound_text(args.since, utc=args.utc) if args.since else None
        until = _bound_text(args.until, utc=args.utc) if args.until else None
    except ValueError as exc:
        print(f"{prog} {args.verb}: {exc}", file=sys.stderr)
        return codes.USAGE
    try:
        found = reports.report(args.verb, since=since, until=until,
                               harness=args.harness, project=args.project,
                               model=args.model, tz="UTC" if args.utc else None,
                               fresh=not args.no_pass, **extra)
    except reports.ReportError as exc:
        print(f"{prog} {args.verb}: {exc}", file=sys.stderr)
        return codes.USAGE
    except LockTimeout as exc:
        print(f"{prog} {args.verb}: {exc}", file=sys.stderr)
        return codes.TEMPFAIL
    except StoreError as exc:
        print(f"{prog} {args.verb}: {exc}", file=sys.stderr)
        return getattr(exc, "exit_code", codes.ERROR)
    if args.json:
        print(json.dumps(found.as_dict(), indent=2))
    elif found.kind == "terms":
        for line in terms_lines(found, args.by):
            print(line)
    elif found.kind == "requests":
        if found.rows:
            for line in requests_lines(found):
                print(line)
    else:
        _print_report(found)
    if found.kind == "requests" and not found.rows:
        agent = found.filters.get("agent", "main")
        print(f"{prog} requests: no request of agent {agent} of session {args.session} "
              "in range", file=sys.stderr)
        note = found.index.get("note")
        if note and not args.json:
            print(note, file=sys.stderr)
        return codes.ERROR
    return codes.OK


#: Each report's label columns: (heading, how to read the row, width).
_LABELS: dict[str, list[tuple[str, Any, int]]] = {
    "daily": [("day", lambda r: r["day"], 10), ("model", lambda r: _model(r["model"]), 28)],
    "monthly": [("month", lambda r: r["month"], 7),
                ("model", lambda r: _model(r["model"]), 28)],
    "sessions": [("session", lambda r: _session(r), 40)],
    "models": [("model", lambda r: _model(r["model"]), 32)],
    "projects": [("project", lambda r: r["project"] or r["cwd"] or "(no directory)", 40)],
}


def _model(model: Any) -> str:
    return model if isinstance(model, str) and model else "(no model)"


def _session(row: dict[str, Any]) -> str:
    sid = row["session_id"] or "(no session id)"
    title = row.get("title")
    return f"{row['harness']} {sid[:8]}" + (f" {title}" if title else "")


def _tokens(value: int) -> str:
    for size, unit in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if value >= size:
            return f"{value / size:.1f}{unit}"
    return str(value)


def _cost(row: dict[str, Any]) -> str:
    return _dollars(row["cost"])


def _marks(row: dict[str, Any]) -> str:
    return ("u" if row["unpriced_tokens"] else "") + ("?" if row["unknown_rows"] else "")


def _print_report(found: Any) -> None:
    labels = _LABELS[found.kind]
    head = [f"{name:<{width}}" for name, _, width in labels]
    numbers = ("requests", "input", "cache_read", "cache_write", "output")
    print("  ".join([*head, *(f"{name:>11}" for name in numbers), f"{'cost':>12}"]))
    for row in found.rows:
        cells = [f"{_cut(str(read(row)), width):<{width}}" for _, read, width in labels]
        cells += [f"{_tokens(row[name]):>11}" for name in numbers]
        cells.append(f"{_cost(row):>12} {_marks(row)}".rstrip())
        print("  ".join(cells))
    total = found.total
    if found.rows:
        width = sum(w for _, _, w in labels) + 2 * (len(labels) - 1)
        cells = [f"{'total':<{width}}"]
        cells += [f"{_tokens(total[name]):>11}" for name in numbers]
        cells.append(f"{_cost(total):>12} {_marks(total)}".rstrip())
        print("  ".join(cells))
    else:
        print("no requests in range")
    for line in _footnotes(found, days=found.kind in ("daily", "monthly")):
        print(line)


def _footnotes(found: Any, *, days: bool) -> list[str]:
    """What a report's figures leave out, the rules that applied, and how it read the
    index."""
    total = found.total
    lines = []
    if total.get("unpriced_tokens"):
        lines.append(f"u: {_tokens(total['unpriced_tokens'])} tokens are unpriced and not "
                     "in the cost; the model table has no price for "
                     f"{', '.join(found.unpriced_models)}. Add a [[model]] row to usage's "
                     "config to price them.")
    if total.get("unknown_rows"):
        lines.append(f"?: {total['unknown_rows']} requests had a token count their harness "
                     "did not report; those totals are at least the sums shown.")
    lines.extend(lower_bound_lines(found))
    lines.extend(f"rule: {rule}" for rule in found.rules)
    zone = "local time" if found.tz == "local" else found.tz
    lines.extend(line for line in (f"days in {zone}" if days else None,
                                   found.index.get("note")) if line)
    return lines


def lower_bound_lines(found: Any) -> list[str]:
    """A report's word that it counts stored cloud copies, so its figures are at least
    what they show: one line, then what sessions says the copies lack, a line each; none
    for a report that counts no copy."""
    bound = getattr(found, "lower_bound", None)
    if not bound:
        return []
    count = bound["copies"]
    said = f"{count} cloud cop{'y' if count == 1 else 'ies'}"
    return [f"lower bound: these figures count {said}, so they are at least what they "
            "show.", *(f"  {line}" for line in bound["lacks"])]


#: Where the dollars start on a line of `terms`'s text.
_COST_AT = 49
#: Each term's label in `terms`'s text.
TERM_LABELS = {"input": "input", "cache_read": "cache read",
               "cache_write_5m": "cache write 5m", "cache_write_1h": "cache write 1h",
               "output": "output"}


def terms_lines(found: Any, by: str = "model") -> list[str]:
    """The text of `moxi usage terms`: each row's price groups as a cost's terms (under a
    heading per row, except by model, where the group names its model), a model's total
    under two groups or more, then the total and the split by class and tier."""
    lines: list[str] = []
    indent = "" if by == "model" else "  "
    for row in found.rows:
        if by != "model":
            label = (row[by] if by in ("day", "month")
                     else f"agent {row['agent']} ({row['kind']})")
            lines.append(f"{label}: {_requests(row['requests'])}, "
                         f"{_dollars(row['cost'])} {_marks(row)}".rstrip())
        for group in row["groups"]:
            lines.extend(indent + line for line in _group_lines(group))
        if by == "model" and len(row["groups"]) > 1:
            label = f"{_model(row['model'])} total"
            lines.append(f"{label:<{_COST_AT}}{_dollars(row['cost']):>10}")
    if not found.rows:
        lines.append("no requests in range")
        return lines + _footnotes(found, days=by in ("day", "month"))
    total = found.total
    lines.append(f"total: {_requests(total['requests'])}, {_dollars(total['cost'])} "
                 f"{_marks(total)}".rstrip())
    if total["split"]:
        lines.append("  by class and tier:")
    for entry in total["split"]:
        label = TERM_LABELS[entry["class"]] + (f", {entry['tier']}" if entry["tier"] else "")
        lines.append(f"    {label:<24} {entry['tokens']:>15,}  {_dollars(entry['cost']):>12}")
    return lines + _footnotes(found, days=by in ("day", "month"))


def _group_lines(group: dict[str, Any]) -> list[str]:
    """One price group as a cost's terms: its heading, a line per term, then its cost or
    why it is unpriced."""
    from moxi_sessions.api import UNKNOWN

    provenance = group["provenance"]
    where = [str(group["provider"])] if group["provider"] else []
    if group["tier"]:
        where.append(f"tier {group['tier']}")
    layer = " ".join(str(part) for part in (provenance.get("layer"),
                                            provenance.get("snapshot")) if part)
    where.append(f"{layer} {provenance['rule']}".strip())
    if provenance.get("row") and provenance["row"] != group["model"]:
        where.append(f"row {provenance['row']}")
    if group["period"]:
        period = group["period"]
        where.append(f"from {period.get('from', 'the start')} to {period.get('to', 'now')}")
    head = f"{_model(group['model'])}  {', '.join(where)}"
    lines = [f"{head:<62} {_requests(group['requests']):>17}"]
    filled = set(provenance.get("filled", ()))
    overridden = set(provenance.get("overridden", ()))
    paid = {term["class"]: term for term in group["terms"]}
    for term in group["terms"]:
        price = term["price"]
        rate = "?" if price is UNKNOWN else _rate(price)
        amount = "?" if term["cost"] is UNKNOWN else _dollars(term["cost"])
        how = ""
        if term["price_from"] == "tier-input":
            base = paid["input"]["price"]
            how = (f"   (tier input x {price / base:.6g})"
                   if base is not UNKNOWN and base else "   (tier input)")
        elif term["price_from"] == "row" and group["tier"]:
            how = "   (the row's own price)"
        elif term["price_from"] == "row" and term["class"] in filled:
            how = "   (provider default)"
        elif term["price_from"] == "row" and term["class"] in overridden:
            how = "   (your config)"
        lines.append(f"  {TERM_LABELS[term['class']]:<14} {term['tokens']:>15,} x "
                     f"{rate:>9}/M = {amount:>10}{how}")
    if group["cost"] is UNKNOWN:
        lines.append(f"  unpriced: {group['why']}")
    else:
        lines.append(f"{'  cost':<{_COST_AT}}{_dollars(group['cost']):>10}")
    return lines


#: `requests`'s columns after the label ones: (heading, the row's field, width).
_REQUEST_CLASSES = (("input", "fresh_input", 9), ("cache read", "cache_read", 10),
                    ("write 5m", "cache_write_5m", 9), ("write 1h", "cache_write_1h", 9),
                    ("output", "output", 9))


def requests_lines(found: Any) -> list[str]:
    """The text of `moxi usage requests`: a header for the agent, a line per request,
    a line where a compaction falls, then the total and the report's notes."""
    from moxi_sessions.api import UNKNOWN

    total = found.total
    agent = found.filters.get("agent", "main")
    windows = sorted({row["window"] for row in found.rows if row["window"] is not UNKNOWN})
    window = ("window unknown" if not windows else f"window {windows[0]:,}"
              if len(windows) == 1 else f"window {windows[0]:,} to {windows[-1]:,}")
    turns = total.get("turns")
    count = len(total["marks"])
    lines = [f"agent {agent}: {_requests(total['requests'])}, "
             + ("no turns" if turns is None else f"{turns} turn{'' if turns == 1 else 's'}")
             + f", {count} compaction{'' if count == 1 else 's'}, {window}"]
    stamps = [_clock(row["ts"]) for row in found.rows]
    width = max([len("time"), *map(len, stamps)])
    head = [f"{'#':>5}", f"{'time':<{width}}", f"{'turn':>4}", f"{'model':<24}",
            f"{'context':>9}", f"{'%':>4}"]
    head += [f"{name:>{width}}" for name, _, width in _REQUEST_CLASSES]
    lines.append("  ".join([*head, f"{'cost':>10}"]))
    marks: dict[int, list] = {}
    for mark in total["marks"]:
        marks.setdefault(mark["after"], []).append(mark)
    lines.extend(_compaction_line(mark) for mark in marks.get(0, []))
    for row, stamp in zip(found.rows, stamps, strict=True):
        context = row["context"]
        percent = ""
        if context is not None and row["window"] is not UNKNOWN:
            percent = f"{100 * context / row['window']:.0f}%"
        cells = [f"{row['n']:>5}", f"{stamp:<{width}}",  # noqa: MX7 -- stamp is times.moment
                 f"{'' if row['turn'] is None else row['turn']:>4}",
                 f"{_cut(_model(row['model']), 24):<24}",
                 f"{'?' if context is None else _tokens(context):>9}", f"{percent:>4}"]
        cells += [f"{_tokens(row[name]):>{width}}" for _, name, width in _REQUEST_CLASSES]
        cells.append(f"{_dollars(row['cost']):>10}"
                     + (" ?" if row["unknown"] else "") + (" s" if row["synthetic"] else ""))
        lines.append("  ".join(cells).rstrip())
        lines.extend(_compaction_line(mark) for mark in marks.get(row["n"], []))
    lines.append(f"total: {_requests(total['requests'])}, {_dollars(total['cost'])} "
                 f"{_marks(total)}".rstrip())
    if total.get("claimed_elsewhere"):
        lines.append(f"{total['claimed_elsewhere']:,} requests of this agent are counted "
                     "under another file")
    if total.get("copied_marks"):
        lines.append(f"{total['copied_marks']:,} compactions copied from another file "
                     "aren't shown")
    if not total.get("marks_known", True):
        lines.append("compactions aren't read yet for a file of this agent; the next pass "
                     "that can read it brings them in")
    if turns is None:
        lines.append("this harness wrote no turns here")
    if any(row["synthetic"] for row in found.rows):
        lines.append("s: a request the harness made up itself, not sent to a model")
    if any(row["unknown"] for row in found.rows):
        lines.append("?: a token count the harness did not report; that row's figures "
                     "are at least what they show")
    return lines + _footnotes(found, days=False)


def _compaction_line(mark: dict[str, Any]) -> str:
    said = [part for part in (
        mark["trigger"],
        None if mark["pre_tokens"] is None else f"{mark['pre_tokens']:,} before") if part]
    return f"{'':>5}  -- compaction" + (f" ({', '.join(said)})" if said else "") + " --"


def _clock(epoch: Any) -> str:
    """A request's moment to the second, in the shown zone and clock."""
    if not isinstance(epoch, (int, float)):
        return "?"
    return times.moment(epoch, show_seconds=True)


def _requests(count: int) -> str:
    return f"{count:,} request{'' if count == 1 else 's'}"


def _rate(price: float) -> str:
    return f"${price:,.2f}" if round(price, 2) == price else f"${price:,.6g}"


def _dollars(value: Any) -> str:
    from moxi_sessions.api import UNKNOWN

    if value is UNKNOWN:
        return "unpriced"
    return f"${value:,.2f}" if value >= 1 or value == 0 else f"${value:.4f}"


def _cut(text: str, width: int) -> str:
    return text if len(text) <= width else text[:width - 1] + "~"


# --- skills ---------------------------------------------------------------------------

def _skills_parser(verbs: Any) -> None:
    skills = verbs.add_parser(
        "skills", help="how often each skill was loaded in the last 30 days",
        description="Print each skill name loaded in the last 30 days, most loaded first, "
                    "with its loads, the sessions that loaded it and its last load, then "
                    "what the count did not read. The index's pass runs first.")
    skills.add_argument("--utc", action="store_true",
                        help="cut days in UTC, not the shown zone")
    skills.add_argument("--no-pass", action="store_true",
                        help="read the index as it is, without running its pass")
    skills.add_argument("--json", action="store_true", help="print one JSON object")


def _skills(args: argparse.Namespace, prog: str) -> int:
    from moxi.files import LockTimeout
    from moxi.store import StoreError

    from . import reports

    tz = "UTC" if args.utc else None
    try:
        if args.no_pass:
            found = reports.read("skills", tz=tz,
                                 note="no pass ran first; this report reads the index as "
                                      "it is")
        else:
            reports.run_pass()
            found = reports.read("skills", tz=tz, passed=True)
    except reports.ReportError as exc:
        print(f"{prog} skills: {exc}", file=sys.stderr)
        return codes.USAGE
    except LockTimeout as exc:
        print(f"{prog} skills: {exc}", file=sys.stderr)
        return codes.TEMPFAIL
    except StoreError as exc:
        print(f"{prog} skills: {exc}", file=sys.stderr)
        return getattr(exc, "exit_code", codes.ERROR)
    if args.json:
        print(json.dumps(reports.skills_answer(found), indent=2))
    else:
        for line in skills_lines(found):
            print(line)
    return codes.OK


def skills_lines(found: Any) -> list[str]:
    """`skills`'s text: one line per skill name, most loaded first, then what was not
    read."""
    answer_rows = found.rows
    by_name: dict[str, dict[str, Any]] = {}
    for row in answer_rows:
        name = row["name"] if row["name"] else "(no name)"
        held = by_name.setdefault(name, {"loads": 0, "in": set(), "last_at": None})
        held["loads"] += row["loads"]
        held["in"].update(row["in"])
        if row["last_at"] is not None and (held["last_at"] is None
                                           or row["last_at"] > held["last_at"]):
            held["last_at"] = row["last_at"]
    lines = []
    if by_name:
        width = min(max(len(name) for name in by_name), 40)
        lines.append(f"{'skill':<{width}}  {'loads':>6}  {'sessions':>8}  last load")
        for name, held in sorted(by_name.items(), key=lambda kv: (-kv[1]["loads"], kv[0])):
            last = _clock(held["last_at"]) if held["last_at"] is not None else "?"
            lines.append(f"{_cut(name, width):<{width}}  {held['loads']:>6}  "
                         f"{len(held['in']):>8}  {last}")
    else:
        lines.append("no skill loads in the last 30 days")
    total = found.total
    lines.extend(missing_lines(total.get("missing") or ()))
    if total.get("complete"):
        lines.append("every transcript in the last 30 days was read")
    zone = "local time" if found.tz == "local" else found.tz
    lines.append(f"days in {zone}")
    note = found.index.get("note")
    if note:
        lines.append(note)
    return lines


def missing_lines(missing: Any) -> list[str]:
    """One line for each thing the count did not read."""
    from moxi.harnesses import display_name

    from .skills import OLD_AFTER_S

    lines = []
    for item in missing:
        code, count = item["code"], item.get("count")
        name = display_name(item["harness"]) if item.get("harness") else None
        if code == "index":
            lines.append(f"not read: {item.get('note')}")
        elif code == "root":
            lines.append(f"not read: {name} was not listed whole at the last pass"
                         + (f" ({count} folders could not be read)" if count else ""))
        elif code == "held":
            lines.append(f"not read: {count} {name} transcripts changed in the window are "
                         "held and could not be read")
        elif code == "unread" and name is None:
            lines.append("not read: no pass has run to its end since the last one started")
        elif code == "unread":
            lines.append(f"not read: {count} {name} transcripts are still to be read again "
                         "for their skill loads")
        elif code == "old":
            lines.append(f"not read: the last pass ended over {OLD_AFTER_S // 60} minutes "
                         "ago, or none has")
        elif code == "compressed":
            lines.append(f"not read: {count} {name} rollouts are compressed")
        elif code == "kept" and count is not None:
            lines.append(f"not read: {name} keeps {count} days of transcripts; counted "
                         f"since {item.get('date')}")
        elif code == "kept":
            lines.append(f"not read: how long {name} keeps transcripts is not known")
        elif code == "archived":
            lines.append(f"not read: {count} {name} rollouts are archived")
        elif code == "unsure":
            skill = item.get("name") or "a skill"
            lines.append(f"could not tell: {count} {name} loads of {skill}"
                         + (f" in {item['dir']}" if item.get("dir") else "")
                         + "; it shows no zero")
    return lines


# --- index ----------------------------------------------------------------------------

#: How many keys `index --check` names before it counts the rest.
KEYS_SHOWN = 20
#: How many reasons for held rows `index` prints per lane before it counts the rest.
REASONS_SHOWN = 5


def _index_parser(verbs: Any) -> None:
    index = verbs.add_parser(
        "index", help="read what changed in the harnesses' records into the token index",
        description="Run the token index's pass: read every source that changed since the "
                    "last pass, then print the index's status, lane by lane.")
    index.add_argument("--rebuild", action="store_true",
                       help="read every source again from its start")
    index.add_argument("--force", action="store_true",
                       help="let a schema change drop the rows of offline archive lanes")
    index.add_argument("--no-wait", action="store_true",
                       help="exit 75 at once when another pass holds the index")
    index.add_argument("--check", action="store_true",
                       help="after the pass, compare the stored claims with the claimed "
                            "view; exit 1 naming the keys that differ")
    index.add_argument("--json", action="store_true", help="print one JSON object")


def _index(args: argparse.Namespace, prog: str) -> int:
    import moxi.files
    import moxi.store

    from . import index, reports, store

    try:
        result = index.pass_(rebuild=args.rebuild, force=args.force,
                             wait=0.0 if args.no_wait else None)
    except moxi.files.LockTimeout as exc:
        print(f"{prog} index: another pass holds the index: {exc}", file=sys.stderr)
        return codes.TEMPFAIL
    except moxi.store.StoreTooNew as exc:
        print(f"{prog} index: {exc}", file=sys.stderr)
        return codes.REFUSED
    except store.MigrationRefused as exc:
        print(f"{prog} index: refused: {exc}", file=sys.stderr)
        return exc.exit_code
    status = reports.read("status", passed=not result.cancelled)
    differ: list[int] = []
    if args.check:
        conn = store.connect()
        try:
            differ = store.check(conn)
        finally:
            conn.close()
    if args.json:
        doc = {"status": status.as_dict(), "pass": result.as_dict()}
        if args.check:
            doc["check"] = {"agree": not differ, "keys": differ}
        print(json.dumps(doc, indent=2))
    else:
        _print_pass(result)
        _print_status(status)
        if args.check:
            _print_check(differ)
    return codes.ERROR if differ else codes.OK


def _print_pass(result: Any) -> None:
    """What the pass did, in one line, then anything it met that `status` doesn't show."""
    what = "rebuilt" if result.rebuild else "pass"
    print(f"{what}: {result.listed} sources listed, {result.read} read, "
          f"{result.reused} unchanged, {result.excluded} imported, {result.deleted} "
          f"gone, {result.held} held")
    for lane in result.dropped_lanes:
        print(f"  dropped {lane}: its archive root left the config")
    if result.migration_dropped:
        print(f"  dropped offline lanes to move the schema: "
              f"{', '.join(result.migration_dropped)}")
    for line in result.unreadable[:KEYS_SHOWN]:
        print(f"  unreadable: {line}")
    if result.readings_error:
        print(f"  limits readings not stored: {result.readings_error}")
    if result.cancelled:
        print("  cancelled: what was read so far is kept")


def _print_status(found: Any) -> None:
    """The `status` report: one line per lane, its reasons under it, then the totals."""
    total = found.total
    for row in found.rows:
        line = (f"  {row['lane']:<16} {row['state'] or '?':<8} {row['files']} files, "
                f"{row['requests']} requests")
        for name in ("duplicates", "excluded", "held"):
            if row[name]:
                line += f", {row[name]} {name}"
        if row.get("compressed"):
            line += f", {row['compressed']} compressed"
        if row.get("other_root"):
            line += f", {row['other_root']} from another root, left as they are"
        print(line)
        if row.get("reason") and row["state"] != "absent":     # absent: never there
            print(f"  {'':<16} {row['reason']}")
        reasons = list(row["held_reasons"].items())
        for reason, count in reasons[:REASONS_SHOWN]:
            print(f"  {'':<16} held ({count}): {reason}")
        if len(reasons) > REASONS_SHOWN:
            print(f"  {'':<16} held for {len(reasons) - REASONS_SHOWN} more reasons")
    shown = total.get("duplicate_rows") or []
    for dup in shown:
        part = f" ({dup['part']})" if dup["part"] else ""
        of_part = f" ({dup['of_part']})" if dup["of_part"] else ""
        print(f"  duplicate: {dup['lane']} {dup['path']}{part} repeats {dup['of_lane']} "
              f"{dup['of_path']}{of_part}")
    if total.get("duplicate_files", 0) > len(shown):
        print(f"  and {total['duplicate_files'] - len(shown)} more duplicate files")
    last = total["last_pass"]
    when = "never" if last is None else _local(last)
    print(f"index: {total['files']} files, {total['requests']} requests, "
          f"{total['duplicates']} duplicates, {total['excluded']} excluded, "
          f"{total['held']} held; last pass {when}; version {total['index_version']}")
    note = found.index.get("note")
    if note:
        print(note)


def _local(epoch: float) -> str:
    return times.moment(epoch, show_seconds=True)


def _print_check(differ: list[int]) -> None:
    if not differ:
        print("check: the stored claims agree with the claimed view")
        return
    shown = ", ".join(str(key) for key in differ[:KEYS_SHOWN])
    more = f" and {len(differ) - KEYS_SHOWN} more" if len(differ) > KEYS_SHOWN else ""
    print(f"check: {len(differ)} keys differ from the claimed view: {shown}{more}")
