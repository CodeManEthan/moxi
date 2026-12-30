"""The public name on every surface, the package's declarations and the announcement.

The module's name is `release.MODULE`; the harness and the owner are the core's
(`moxi.names`). `pyproject.toml` cannot import either, so these tests hold it to them.
"""

from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path

import pytest

from moxi import names

from moxi_comms import module, release

REPO = Path(__file__).resolve().parent.parent
PYPROJECT = tomllib.loads((REPO / "pyproject.toml").read_text())
SOURCE = REPO / "src" / "moxi_comms"

#: The internal entry points: one name per entry point, moxi-comms-<part>.
SCRIPTS = {
    "moxi-comms-daemon": "moxi_comms.daemon:main",
    "moxi-comms-shim": "moxi_comms.adapters.claude_shim:main",
    "moxi-comms-claude": "moxi_comms.adapters.session:main",
    "moxi-comms-codex": "moxi_comms.adapters.codex:main",
    "moxi-comms-opencode": "moxi_comms.adapters.opencode_wrapper:main",
    "moxi-comms-pi": "moxi_comms.adapters.pi_wrapper:main",
    "moxi-comms-acp": "moxi_comms.adapters.acp_wrapper:main",
    "moxi-comms-terminal": "moxi_comms.adapters.acp_wrapper:terminal_main",
    "moxi-comms-provision": "moxi_comms.provision:main",
}


# ------------------------------------------------------------------ one spelling

def test_every_name_is_built_from_moxi_names():
    assert release.MODULE == "comms"
    assert release.DISTRIBUTION == names.distribution("comms") == "moxi-comms"
    assert release.DISPLAY_NAME == "Moxi comms"
    assert release.REPO_URL == f"https://github.com/{names.OWNER}/{names.HARNESS}" == \
        "https://github.com/CodeManEthan/moxi"


def _code_strings(path: Path) -> list[str]:
    """Every string constant in a module's code, docstrings left out."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and \
                    isinstance(body[0].value, ast.Constant):
                docstrings.add(id(body[0].value))
    return [node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
            and id(node) not in docstrings]


def test_no_module_spells_the_owner_or_the_repository():
    """The owner and the repository URL come from `moxi.names` through `release`, which
    alone builds the URL."""
    spelled = sorted(str(path.relative_to(SOURCE)) for path in SOURCE.rglob("*.py")
                     if path != SOURCE / "release.py"
                     and any(names.OWNER in text or "github.com" in text
                             for text in _code_strings(path)))
    assert spelled == []


def test_pyproject_spells_it_the_same():
    project = PYPROJECT["project"]
    assert project["name"] == release.DISTRIBUTION
    assert project["entry-points"]["moxi.modules"] == {"comms": "moxi_comms.module"}
    # The code and the issues live in the one Moxi repository.
    urls = project["urls"]
    assert urls["Homepage"] == urls["Repository"] == release.REPO_URL
    assert urls["Issues"] == f"https://github.com/{names.repo('comms')}/issues" == \
        f"{release.REPO_URL}/issues"


def test_the_readme_is_the_long_description():
    """PyPI shows README.md as the project's page."""
    assert PYPROJECT["project"]["readme"] == "README.md"
    assert (REPO / "README.md").is_file()


def test_the_readme_and_the_security_doc_name_the_tools_port():
    """comms' tools listen on a loopback TCP port by default. The README and the security
    model say so, with the port the shipped schema gives, and how to turn it off."""
    schema = tomllib.loads((SOURCE / module.SETTINGS).read_text())
    port, enabled = schema["mcp"]["port"]["default"], schema["mcp"]["enabled"]["default"]
    assert enabled is True
    readme = (REPO / "README.md").read_text()
    security = (REPO / "docs" / "security.md").read_text()
    other_users = security[security.index("## What other users on the machine can see"):]
    other_users = other_users[:other_users.index("\n## ", 1)]
    network = security[security.index("## Network"):]
    for text in (readme, other_users, network):
        assert f"127.0.0.1:{port}" in text
    for text in (readme, network):
        assert "enabled = false" in text or "mcp.enabled false" in text
    assert "no network connection" not in security
    assert "opencode serve" in network


def test_the_readme_links_work_from_pypi():
    """A relative link on PyPI's page points nowhere, so every link is absolute."""
    import re

    readme = (REPO / "README.md").read_text()
    targets = re.findall(r"\]\(([^)]+)\)", readme)
    assert targets
    assert [t for t in targets if not t.startswith("https://")] == []


def test_the_public_identity_is_one_everywhere():
    """MIT, CodeManEthan and codemanethan@gmail.com."""
    project = PYPROJECT["project"]
    assert project["license"] == "MIT"
    assert project["authors"] == [{"name": "CodeManEthan",
                                   "email": "codemanethan@gmail.com"}]


# ------------------------------------------------------------------ the package

def _name_and_ceiling(requirement: str) -> str:
    """`moxi>=0.1.13,<0.2` as `moxi<0.2`. A release raises a member's floor on another
    member, so a test pins the name and the ceiling, and only that a floor is there."""
    found = re.fullmatch(r"([a-z-]+)>=[0-9.]+,(<[0-9.]+)", requirement)
    assert found, f"{requirement!r} is not <name>>=<floor>,<ceiling>"
    return found[1] + found[2]


def test_the_package_requires_the_core_and_turns_and_codex_is_an_extra():
    """turns is required: it is the one way into a harness session. The MCP SDK is too:
    comms' tools are how a session's model sends, served on uvicorn."""
    project = PYPROJECT["project"]
    assert [_name_and_ceiling(d) if d.startswith("moxi") else d
            for d in project["dependencies"]] == ["moxi<0.2", "moxi-turns<0.3",
                                                  "keyring>=25", "psutil>=5.9",
                                                  "mcp>=2.3,<3", "uvicorn>=0.54,<1"]
    assert [d.split(">")[0] for d in project["optional-dependencies"]["codex"]] == \
        ["moxi-turns[codex]"]
    assert [_name_and_ceiling(d) for d in project["optional-dependencies"]["launcher"]] == \
        ["moxi-launcher<0.2"]
    dev = PYPROJECT["dependency-groups"]["dev"]
    assert "pytest" in dev and any(d.startswith("websockets") for d in dev)
    assert "sources" not in PYPROJECT.get("tool", {}).get("uv", {}), \
        "members declare no sources: a clone of one member resolves its siblings"


def test_the_scripts_are_the_internal_entry_points_alone():
    """No bare `comms` script: the module runs as `moxi comms`. No `moxi` script either:
    only the core declares it."""
    scripts = PYPROJECT["project"]["scripts"]
    assert scripts == SCRIPTS
    assert "comms" not in scripts and "moxi" not in scripts


def test_comms_registers_its_listener_with_turns():
    """comms' context reaches a session through turns' listener group, never a hook."""
    group = PYPROJECT["project"]["entry-points"]["moxi.turns.listeners"]
    assert group == {"comms": "moxi_comms.listeners"}


def test_comms_registers_its_report_route_as_session():
    """turns picks the report route named `session`; comms' entry there is its route
    object, which has the two calls turns makes."""
    import inspect

    from moxi import modules

    from moxi_comms import grants

    group = PYPROJECT["project"]["entry-points"]["moxi.turns.report_routes"]
    assert group == {"session": "moxi_comms.grants:ROUTE"}
    chosen = [ep for ep in modules.extensions("moxi.turns.report_routes")
              if ep.name == "session"]
    assert len(chosen) == 1
    route = chosen[0].load()
    assert route is grants.ROUTE
    assert list(inspect.signature(route.claim).parameters) == ["grant"]
    assert list(inspect.signature(route.deliver).parameters) == [
        "claim", "invocation", "text"]


def test_comms_offers_memory_its_session_names():
    """memory asks for the caller's name through this entry; the module gives the same
    objects as comms' API."""
    from moxi import modules

    from moxi_comms import api, session_names

    group = PYPROJECT["project"]["entry-points"]["moxi.memory.session_names"]
    assert group == {"comms": "moxi_comms.session_names"}
    (entry,) = modules.extensions("moxi.memory.session_names", module="comms")
    assert entry.load() is session_names
    for name in session_names.__all__:
        assert getattr(api, name) is getattr(session_names, name), name


def test_every_group_comms_registers_in_has_an_owner_it_requires_or_offers_as_an_extra():
    """`moxi doctor` warns of an entry whose group's owner isn't installed, and reads it
    `off` where the offering module has an extra named for that owner."""
    project = PYPROJECT["project"]
    cores = {"moxi.modules", "moxi.installs"}
    owners = {group.split(".")[1] for group in project["entry-points"] if group not in cores}
    assert {"memory", "connector"} <= owners
    assert owners - {"comms", "turns"} <= set(module.OPTIONAL)
    assert [_name_and_ceiling(d) for d in project["optional-dependencies"]["memory"]] == \
        ["moxi-memory<0.2"]


def test_the_config_schema_ships_in_the_package():
    assert PYPROJECT["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"] == \
        ["src/moxi_comms"]
    assert (SOURCE / module.SETTINGS).is_file()


# ------------------------------------------------------------------ the announcement

def test_the_announcement_offers_codex_and_gates_its_script():
    assert module.SETTINGS == "settings.toml"
    assert set(module.OPTIONAL) == set(PYPROJECT["project"]["optional-dependencies"])
    assert module.GATED == {"moxi-comms-codex": "codex"}
    assert module.API == "moxi_comms.api" and module.INTERFACES == frozenset(
        {2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16})
    assert module.RESERVED_NAMES == ["comms-notices"]


def test_the_launcher_extra_describes_both_interfaces_once():
    tree = ast.parse((SOURCE / "module.py").read_text(encoding="utf-8"))
    optional = next(node.value for node in tree.body
                    if isinstance(node, ast.Assign)
                    and any(isinstance(target, ast.Name) and target.id == "OPTIONAL"
                            for target in node.targets))
    launcher_keys = [key for key in optional.keys
                     if isinstance(key, ast.Constant) and key.value == "launcher"]
    assert len(launcher_keys) == 1
    description = module.OPTIONAL["launcher"]
    assert "interface 4" in description and "Headless turn outcomes" in description
    assert "interface 2" in description and "grant" in description


def test_internal_env_is_the_wrapper_wiring_the_secrets_step_and_the_test_seam():
    """Every other variable comms reads is a config key's `env` or a root locator."""
    assert set(module.INTERNAL_ENV) == {
        "MOXI_COMMS_COMMAND", "MOXI_COMMS_NAME", "MOXI_COMMS_SCOPE", "MOXI_COMMS_GLOBAL",
        "MOXI_COMMS_DIRECTORS", "MOXI_COMMS_POLICY_DIRECTORS", "MOXI_COMMS_SOCKET", "MOXI_COMMS_CLAIM_SOCKET",
        "MOXI_COMMS_PROJECT", "MOXI_COMMS_OPERATOR", "MOXI_COMMS_SECRET_",
        "MOXI_COMMS_MOCK_BACKEND", "MOXI_COMMS_MCP_TOKEN", "MOXI_COMMS_MCP_URL",
        "MOXI_COMMS_PATH_CLASS", "MOXI_COMMS_SHELL_REACH",
        "MOXI_COMMS_STEERED_BY", "MOXI_COMMS_LEAD", "MOXI_COMMS_MESSAGE_FILE_DIR",
    }
    assert all(why.strip() for why in module.INTERNAL_ENV.values())


# ------------------------------------------------------------------ no unit verb

#: The verbs comms and cache had for writing their own units. The core writes every
#: module's units (`moxi install`), so neither verb is named anywhere but the CHANGELOG.
OLD_VERBS = ("comms service", "cache service")


def old_verb_lines(package: Path) -> list[str]:
    """Each line of `package`'s `src/`, `docs/`, `web/src/` and README that names an old
    unit verb, as `path:line: text`. The CHANGELOG is history and is not read."""
    files = [package / "README.md"] if (package / "README.md").is_file() else []
    for part in ("src", "docs", "web/src"):
        root = package / part
        if root.is_dir():
            files += sorted(p for p in root.rglob("*") if p.is_file())
    found = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if any(verb in line for verb in OLD_VERBS):
                found.append(f"{path.relative_to(package)}:{number}: {line.strip()}")
    return found


def test_no_surface_names_a_unit_verb():
    assert old_verb_lines(REPO) == []


def test_the_cli_offers_no_service_verb(capsys):
    from moxi_comms import cli

    sub = [a for a in cli.build_parser()._actions if hasattr(a, "choices") and a.dest
           == "verb"][0]
    assert "service" not in sub.choices
    with pytest.raises(SystemExit) as stopped:
        cli.main(["service", "install"])
    assert stopped.value.code == 2
    assert "invalid choice: 'service'" in capsys.readouterr().err
