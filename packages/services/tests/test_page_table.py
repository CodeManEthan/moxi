"""services' page as data: the route table, what the gateway reaches, the marks on every
shape, the budget, the announcement's page and components.

Loopback is reached as the page reaches it, through `moxi.modules.load`. Nothing here runs
a handler: `gate_matrix` replaces every target, and the export resolves none.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from moxi_services import page, rows

from page_kit import LB


# -- the table ------------------------------------------------------------------------------

READS = {
    "/api/ends",
    "/api/events",
    "/api/log",
    "/api/projects",
    "/api/row",
    "/api/rows",
    page.STATUS_ROUTE,
    "/api/unit",
}
CONFIRMED = {"/api/start", "/api/stop", "/api/restart", "/api/run", "/api/enable",
             "/api/disable", "/api/approve", "/api/decline", "/api/put-back"}
#: The routes the phone reaches: four reads (the rows, one row, the status and the
#: stream), the read of what a stop of slots' server ends, and the nine confirmed acts
#: on a row. The desk's plain act, add, unit, project and log routes stay at the desk.
GATEWAY = {"/api/rows", "/api/row", page.STATUS_ROUTE, "/api/events", "/api/ends",
           "/api/start", "/api/stop", "/api/restart", "/api/run", "/api/enable",
           "/api/disable", "/api/approve", "/api/decline", "/api/put-back"}


def routes() -> dict[str, dict]:
    return {r["path"]: r for r in LB.export(page.PAGE)["routes"]}


def test_the_gate_matrix_passes():
    assert LB.gate_matrix(page.PAGE)


def test_the_page_declares_its_reads_its_confirmed_acts_the_plain_act_and_add():
    found = routes()
    assert {p for p, r in found.items() if r["kind"] == "read"} == READS
    assert {p for p, r in found.items() if r["kind"] == "act"} == CONFIRMED | {
        "/api/act", "/api/add"}
    assert {p for p, r in found.items() if r["confirmed"]} == CONFIRMED
    assert {p for p, r in found.items() if r["stream"]} == {"/api/events"}
    for path in CONFIRMED:
        assert found[path]["status"] == page.STATUS_ROUTE, path
    assert found["/api/add"]["status"] is None
    assert found["/api/act"]["status"] is None


def test_the_gateway_reaches_four_reads_the_slots_read_and_the_nine_confirmed_acts():
    found = routes()
    assert {p for p, r in found.items() if r["gateway"]} == GATEWAY
    assert GATEWAY == (READS - {"/api/log", "/api/projects", "/api/unit"}) | CONFIRMED
    for path in ("/api/act", "/api/add", "/api/log", "/api/projects", "/api/unit"):
        assert found[path]["gateway"] is False, path
    # Remove is the desk's plain act alone: no route of its own.
    assert "/api/remove" not in found


def test_the_stream_has_one_topic_carrying_what_the_rows_read_answers():
    found = routes()["/api/events"]
    assert set(found["topics"]) == {"rows"} == {page.TOPIC}
    assert found["topics"]["rows"] == {"type": "table", "mark": None, "nullable": False,
                                       "items": routes()["/api/rows"]["returns"]}


def _leaves(shape: dict, at: str, marked: str | None = None):
    """Each string leaf of an exported shape, by its dotted place (`[]` a list's item),
    with the nearest mark on its way down."""
    mark = shape.get("mark") or marked
    if shape["type"] == "string":
        yield at, mark
    elif shape["type"] == "list":
        yield from _leaves(shape["items"], at + "[]", mark)
    elif shape["type"] == "table":
        for key, sub in shape["items"].items():
            yield from _leaves(sub, f"{at}.{key}", mark)


def every_leaf() -> dict[str, str | None]:
    out = {}
    for path, route in routes().items():
        if route["stream"]:
            for name, shape in route["topics"].items():
                out.update({f"{path} {k}": v for k, v in _leaves(shape, name)})
        else:
            for key, shape in route["returns"].items():
                out.update({f"{path} {k}": v for k, v in _leaves(shape, key)})
    return out


#: Within one row: the string leaves that are a name, an id, a time or a word of a fixed
#: set, and so carry no mark.
ROW_PLAIN = {"id", "module", "name", "form", "kind", "project", "switch", "verdict.state",
             "verdict.cause", "state", "since", "ended", "next_run", "last_run.at", "checked.state", "checked.at",
             "streak.since", "timing.every", "timing.at[]", "timing.days[]", "unit", "schedule",
             "stopped", "platform", "approval.state", "approval.reason",
             "approval.request", "approval.digest"}
ROW_REDACT = {
    "argv[]",
    "checked.line",
    "detail",
    "doc",
    "health[]",
    "last_run.text",
    "needed_by",
    "purpose",
    "title",
    "verdict.fix",
    "verdict.reason",
}


def test_every_string_leaf_is_plain_only_for_a_name_an_id_a_time_or_a_word():
    plain = {f"{where} {row}.{leaf}"
             for where, row in (("/api/rows", "rows[]"), ("/api/events", "rows.rows[]"),
                                ("/api/row", "row"))
             for leaf in ROW_PLAIN}
    plain |= {f"{route} adopted_schedule.{field}" for route in ("/api/row", "/api/unit")
              for field in ("at[]", "days[]", "every")}
    plain |= {"/api/rows state", "/api/rows at", "/api/rows problems[].module",
              "/api/events rows.state", "/api/events rows.at",
              "/api/events rows.problems[].module",
              "/api/log lines[].at",
              "/api/row runs[].at", "/api/row runs[].result",
              "/api/row unit", "/api/row units[]", "/api/unit kind",
              "/api/projects projects[].key",
              "/api/status job", "/api/status act", "/api/status id", "/api/status state",
              # The block a press approves goes out whole: only to a request with the
              # person mark, for a row that can be approved now.
              "/api/row approve.block[]", "/api/row approve.code",
              "/api/row approve.request", "/api/row approve.digest", "/api/row approve.why",
              # The digest a put-back is held to, and why there is none.
              "/api/row put_back.digest", "/api/row put_back.why"}
    found = every_leaf()
    assert {k for k, v in found.items() if v is None} == plain


def test_commands_are_redact_a_working_dir_path_and_every_sentence_redact():
    redact = {f"{where} {row}.{leaf}"
              for where, row in (("/api/rows", "rows[]"), ("/api/events", "rows.rows[]"),
                                 ("/api/row", "row"))
              for leaf in ROW_REDACT}
    redact |= {
        "/api/row adopted_schedule.text",
        "/api/unit adopted_schedule.text",
    }
    redact |= {"/api/rows detail", "/api/rows problems[].reason",
               "/api/events rows.detail", "/api/events rows.problems[].reason",
               "/api/row log", "/api/unit refused", "/api/projects reason",
               "/api/ends why", "/api/ends sessions[].label",
               "/api/log lines[].text",
               "/api/log problem",
               "/api/status lines[]", "/api/status fix",
               "/api/row put_back.lines[].text", "/api/row put_back.notes[]",
               "/api/row restarted.line", "/api/row switch_label"}
    path = {f"{where} {row}.cwd"
            for where, row in (("/api/rows", "rows[]"), ("/api/events", "rows.rows[]"),
                               ("/api/row", "row"))} | {"/api/projects projects[].root",
                                                        "/api/row put_back.lines[].file"}
    found = every_leaf()
    assert {k for k, v in found.items() if v == "redact"} == redact
    assert {k for k, v in found.items() if v == "path"} == path


def test_a_command_list_is_redact_itself_not_only_each_word():
    row = routes()["/api/rows"]["returns"]["rows"]["items"]["items"]
    for key in ("argv", "health"):
        assert row[key]["mark"] == "redact" and row[key]["items"]["mark"] == "redact"


def test_the_page_spells_kinds_and_days_as_the_rows_do():
    assert page.KINDS == rows.KINDS and page.DAYS == rows.DAYS


def test_the_export_carries_the_budget():
    assert LB.export(page.PAGE)["budget"] == page.BUDGET == {"rss": "110M", "fds": 48}


def test_the_announcement_offers_the_page_and_imports_none_of_it():
    from moxi_services import module

    assert module.PAGE == "moxi_services.page:PAGE"
    assert sorted(module.OPTIONAL) == ["comms", "launcher", "projects", "secrets", "slots", "turns", "ui"]
    assert not hasattr(module, "BUDGETS")
    probe = ("import sys, moxi_services.module, moxi_services.cli, moxi_services.doctor, "
             "moxi_services.projects_link\n"
             "print(sorted(m for m in sys.modules if m.startswith(('moxi_ui', "
             "'moxi_services.page', 'moxi_services.jobs'))))")
    done = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True,
                          timeout=60, check=True)
    assert done.stdout.strip() == "[]"


def test_the_components_are_the_page_the_home_summary_block_and_the_project_facts():
    from moxi_services import module

    assert set(module.COMPONENTS) == {"page", "summary", "project-facts"}
    for name, decl in module.COMPONENTS.items():
        assert decl["script"] == f"{name}.js"
        assert decl["contract"] == 1
    assert module.COMPONENTS["page"]["place"] == "page"
    summary = module.COMPONENTS["summary"]
    assert summary["place"] == "block" and summary["home"] is True
    facts = module.COMPONENTS["project-facts"]
    assert facts["place"] == "inline" and set(facts["attributes"]) == {"projects", "open"}


def test_the_page_states_its_group_and_order_among_the_pages():
    from moxi_services import module

    page_decl = module.COMPONENTS["page"]
    assert (page_decl["group"], page_decl["order"]) == ("setup", 30)


def test_the_page_is_a_paired_phones_and_its_phone_screen_needs_no_other_module():
    from moxi_services import module

    assert module.COMPONENTS["page"]["phone_needs"] == []
    for name in ("summary", "project-facts"):
        assert "phone_needs" not in module.COMPONENTS[name], name
    # What makes the page readable there is services' own: a gateway read that is no stream.
    assert any(r["gateway"] and r["kind"] == "read" and not r["stream"]
               for r in routes().values())


def test_the_shells_component_check_places_every_component_services_declares():
    from moxi_services import module

    snapshot = pytest.importorskip("moxi_ui.snapshot", reason="ui is not installed")
    placed, refused = snapshot.check_components(
        "services", module.COMPONENTS, has_page=True, assets=LB.export(page.PAGE)["assets"])
    assert refused == []
    assert {item["name"] for item in placed} == set(module.COMPONENTS)
