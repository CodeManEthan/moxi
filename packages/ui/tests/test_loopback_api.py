"""loopback's API, as page modules (through ui's interface 3), the shell and tests reach
it."""

from __future__ import annotations

import importlib
import inspect
import pkgutil
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from moxi import modules

import asgi_kit
import moxi_ui.loopback
from moxi_ui.loopback import (
    api,
    check,
    headers,
    jobs,
    routes,
    runtime,
    serve,
    server,
    transport,
)

ROOT = Path(__file__).resolve().parents[1]

THREAT_MODEL = (
    "module pages are trusted code like their Python half; Moxi defends against the "
    "network and other users on the machine, not a module you chose to install."
)

# Each name of the API and the file that defines it; `api` re-exports the same object.
SURFACE = {
    routes: {"BadRequest", "Field", "Out", "Page", "PageError", "Route", "Entry", "Table",
             "build_table", "export"},
    check: {"Profile", "Refusal", "RequestView", "browser", "check", "gateway", "proof",
            "token_matches", "upstream"},
    transport: {"BrowserSockets", "NotLoopback", "NotOurServer", "NotPrivate", "bind_browser",
                "bind_tcp", "bind_unix", "browser_names", "call", "check_private_dir",
                "open_connection"},
    runtime: {"RuntimeInfo", "read_runtime", "remove_runtime", "write_runtime"},
    server: {"Accepted", "Call", "Conflict", "Refused", "Snapshot", "Topics", "Upload", "app",
             "busy", "guard", "prove"},
    serve: {"serve"},
    headers: {"complete", "response_headers"},
}
# Modules the API reaches whole, under their own name: `api.jobs.Jobs`.
WHOLE = {"jobs": jobs}


# --- how a page module reaches it ---------------------------------------------------


def test_ui_at_interface_3_reaches_the_api():
    modules.reset()
    found = modules.load("ui", interface=3)
    assert found.ok, found
    assert found.api.loopback is api
    modules.reset()


def test_ui_offers_interface_4_and_names_its_new_api():
    from moxi_ui import api as ui_api
    from moxi_ui import module as ui_module

    assert ui_module.INTERFACES == frozenset({1, 2, 3, 4, 5})
    assert {"PERSON_ENV", "PERSON_HEADER", "loopback", "person"} <= set(ui_api.__all__)
    assert ui_api.PERSON_ENV == "MOXI_UI_PERSON"
    assert ui_api.PERSON_HEADER == "X-Moxi-Person"
    assert ui_api.person() is False


def test_ui_api_all_is_sorted_one_entry_per_line():
    import ast
    from moxi_ui import api as ui_api

    assert ui_api.__all__ == sorted(ui_api.__all__)
    source = (ROOT / "src" / "moxi_ui" / "api.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    all_node = next(
        node.value for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "__all__"
                for target in node.targets)
    )
    assert isinstance(all_node, ast.List)
    lines = [elt.lineno for elt in all_node.elts]
    assert len(lines) == len(set(lines))
    assert lines[0] > all_node.lineno


def test_person_reads_the_shells_authenticated_session_when_no_proxy_header_exists():
    from moxi_ui import api as ui_api
    from moxi_ui.session import person_mark

    token = person_mark.set(True)
    try:
        assert ui_api.person() is True
    finally:
        person_mark.reset(token)


def test_loading_ui_imports_the_base_only_when_loopback_is_read():
    # Every `load("ui")` imports ui's API module, so the base waits for the first read
    # of `api.loopback`; after it the name is a plain attribute holding the same module.
    code = ("import sys, moxi.modules\n"
            "found = moxi.modules.load('ui', interface=3)\n"
            "assert found.ok, found\n"
            "print(sorted(m for m in sys.modules if m.startswith('moxi_ui.loopback')))\n"
            "first = found.api.loopback\n"
            "print(first is sys.modules['moxi_ui.loopback.api'])\n"
            "print(found.api.loopback is first)\n")
    done = subprocess.run([sys.executable, "-P", "-c", code], capture_output=True, text=True,
                          timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stdout.split("\n")[:3] == ["[]", "True", "True"], done.stdout


def test_ui_requires_the_server_libraries_and_not_the_old_distribution():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    names = {re.split(r"[<>=!~;\[ ]", spec, maxsplit=1)[0]
             for spec in project["project"]["dependencies"]}
    assert {"starlette", "uvicorn", "h11"} <= names
    assert "moxi-loopback" not in names


# --- the surface -------------------------------------------------------------------


def test_the_api_holds_exactly_its_names():
    expected = set().union(*SURFACE.values()) | {"gate_matrix"} | set(WHOLE)
    assert set(api.__all__) == expected
    assert len(api.__all__) == len(expected)


def test_every_name_is_the_defining_files_own_object():
    for home, names in SURFACE.items():
        for name in names:
            assert getattr(api, name) is getattr(home, name), name
            assert name in home.__all__, f"{home.__name__} does not list {name}"


def test_a_module_reached_whole_is_the_module_itself():
    for name, home in WHOLE.items():
        assert getattr(api, name) is home
        assert home.__all__ == sorted(home.__all__)
        assert all(hasattr(home, public) for public in home.__all__)


def test_every_public_name_of_the_package_is_reachable_from_the_api():
    for info in pkgutil.iter_modules(moxi_ui.loopback.__path__):
        home = importlib.import_module(f"moxi_ui.loopback.{info.name}")
        if home in WHOLE.values():
            continue
        for name in getattr(home, "__all__", ()):
            assert name in api.__all__ and getattr(api, name) is getattr(home, name), \
                f"{home.__name__} lists {name}, which the api does not reach"


def _shape(fn):
    """Each parameter as (name, kind, default), the default None when there is none."""
    kinds = {inspect.Parameter.POSITIONAL_OR_KEYWORD: "pos",
             inspect.Parameter.KEYWORD_ONLY: "kw",
             inspect.Parameter.VAR_POSITIONAL: "*"}
    out = []
    for p in inspect.signature(fn).parameters.values():
        default = None if p.default is inspect.Parameter.empty else p.default
        out.append((p.name, kinds[p.kind], default))
    return out


@pytest.mark.parametrize(("name", "shape"), [
    ("RequestView", [("method", "pos", None), ("raw_path", "pos", None),
                     ("headers", "pos", None), ("transport", "pos", None),
                     ("port", "pos", None)]),
    ("Entry", [("method", "pos", None), ("raw_path", "pos", None), ("kind", "pos", None),
               ("stream", "pos", False)]),
    ("upstream", [("table", "pos", None), ("token", "kw", None), ("port", "kw", None)]),
    ("browser", [("table", "pos", None), ("session", "kw", None), ("names", "kw", None),
                 ("fallback", "kw", None)]),
    ("gateway", [("table", "pos", None), ("session", "kw", None), ("host", "kw", None),
                 ("port", "kw", None), ("fallback", "kw", None)]),
    ("check", [("view", "pos", None), ("profile", "pos", None)]),
    ("token_matches", [("view", "pos", None), ("token", "pos", None)]),
    ("bind_browser", [("port", "pos", 0)]),
    ("bind_unix", [("path", "pos", None)]),
    ("bind_tcp", [("port", "pos", 0)]),
    ("check_private_dir", [("path", "pos", None)]),
    ("response_headers", [("cache", "kw", "no-store"), ("extra", "kw", ()),
                          ("policy", "kw", "page")]),
    ("browser_names", [("sockets", "pos", None)]),
    ("write_runtime", [("module", "pos", None), ("transport", "kw", None),
                       ("address", "kw", None), ("port", "kw", None),
                       ("version", "kw", None)]),
    ("remove_runtime", [("module", "pos", None), ("server_id", "pos", None)]),
    ("read_runtime", [("module", "pos", None)]),
    ("proof", [("token", "pos", None), ("server_id", "pos", None), ("nonce", "pos", None)]),
    ("Topics", [("names", "*", None)]),
    ("Snapshot", [("gather", "pos", None), ("topics", "pos", None), ("name", "pos", None)]),
    ("guard", [("inner", "pos", None), ("profile", "pos", None)]),
    ("open_connection", [("info", "pos", None), ("timeout", "kw", 5.0)]),
    ("call", [("info", "pos", None), ("method", "pos", None), ("path", "pos", None),
              ("body", "pos", None), ("timeout", "kw", 5.0)]),
    ("gate_matrix", [("page", "pos", None)]),
])
def test_the_signatures_are_fixed(name, shape):
    assert _shape(getattr(api, name)) == shape


def test_app_and_serve_keep_the_in_process_signatures():
    # app adds `version` and `strict`, serve adds `head_limit`, `signals` and `peer`; all
    # after the fixed ones, with defaults that keep every earlier caller as it was.
    assert _shape(api.app)[:4] == [("page", "pos", None), ("module", "kw", None),
                                   ("server_id", "kw", None), ("prefix", "kw", "")]
    assert _shape(api.serve)[:4] == [("app", "pos", None), ("sockets", "pos", None),
                                     ("should_exit", "kw", None), ("drain", "kw", None)]
    assert _shape(api.serve)[4:] == [("head_limit", "kw", None), ("signals", "kw", True),
                                     ("peer", "kw", False)]
    assert inspect.iscoroutinefunction(api.serve)
    assert inspect.iscoroutinefunction(api.open_connection)


def test_reaching_the_api_loads_no_server_library():
    # A page module that reaches the api through ui pays for no HTTP server and none of
    # the shell's process tools; uvicorn, Starlette and h11 load only inside `app`,
    # `serve` and `call`.
    code = ("import sys, moxi.modules\n"
            "moxi.modules.load('ui', interface=3).api.loopback\n"
            "print(sorted({m.split('.')[0] for m in sys.modules} & "
            "{'uvicorn', 'starlette', 'h11', 'anyio', 'psutil'}))\n")
    done = subprocess.run([sys.executable, "-P", "-c", code], capture_output=True, text=True,
                          timeout=60, check=True)
    assert done.stdout.strip() == "[]", done.stdout + done.stderr


def test_the_api_docstring_says_how_a_page_module_reaches_it():
    assert 'moxi.modules.load("ui", interface=3).api.loopback' in api.__doc__


def test_the_threat_model_rides_verbatim_in_the_package_and_its_doc():
    readme = (ROOT / "docs" / "loopback.md").read_text(encoding="utf-8")
    assert THREAT_MODEL in " ".join(moxi_ui.loopback.__doc__.split())
    assert THREAT_MODEL in " ".join(readme.split())


# --- gate_matrix -------------------------------------------------------------------


def _cases(page):
    reads = sum(1 for r in page.routes if r.kind == "read")
    acts = len(page.routes) - reads
    return reads * 6 + acts * 7


def test_gate_matrix_passes_over_a_sample_page_and_runs_no_handler(pages):
    page = asgi_kit.make_page()
    rows = api.gate_matrix(page)
    assert len(rows) == _cases(page)
    assert all(expected == got for _, _, expected, got in rows)
    by_case = {(path, case): got for path, case, _, got in rows}
    assert by_case[("/api/summary", "wrong method")] == 404
    assert by_case[("/api/summary", "unknown key")] == 400
    assert by_case[("/api/refresh", "missing token")] == 403
    assert by_case[("/api/refresh", "act without JSON")] == 403
    assert by_case[("/api/events", "refused gate: Origin")] == 403
    # /api/big caps its body at 16 bytes, and a one-key body fits.
    assert by_case[("/api/big", "unknown key")] == 400
    assert pages.CALLS == []


def test_gate_matrix_imports_no_handler_module():
    page = routes.Page(routes=(
        routes.Route("/api/a", "read", "no_such_package.handlers:a", returns={}),
        routes.Route("/api/b", "act", "no_such_package.handlers:b",
                     body={"x": routes.Field("int")}, returns={}),
    ))
    rows = api.gate_matrix(page)
    assert len(rows) == 13
    assert "no_such_package" not in sys.modules
    # The undeclared key is chosen around the declared ones.
    assert ("/api/b", "unknown key", 400, 400) in rows


def test_gate_matrix_names_a_case_the_check_lets_through(monkeypatch, pages):
    monkeypatch.setattr(server, "check", lambda view, profile: None)
    with pytest.raises(AssertionError) as caught:
        api.gate_matrix(asgi_kit.make_page())
    said = str(caught.value)
    assert "/api/refresh, missing token: reached the handler" in said
    assert "/api/summary, refused gate: Host" in said
    assert pages.CALLS == []


def test_gate_matrix_names_a_case_the_allowlist_lets_through(monkeypatch, pages):
    monkeypatch.setattr(server, "parse_query", lambda route, query: {})
    with pytest.raises(AssertionError) as caught:
        api.gate_matrix(asgi_kit.make_page())
    assert "/api/summary, unknown key: reached the handler" in str(caught.value)
    assert "/api/refresh" not in str(caught.value)


def test_gate_matrix_checks_the_400_names_the_key(monkeypatch, pages):
    monkeypatch.setattr(server, "_bad_request", lambda err: server._json(400, {"error": "bad"}))
    with pytest.raises(AssertionError, match="expected the 400 to say 'unknown key: x'"):
        api.gate_matrix(asgi_kit.make_page())


def test_gate_matrix_takes_only_a_page():
    with pytest.raises(TypeError):
        api.gate_matrix({"routes": []})
