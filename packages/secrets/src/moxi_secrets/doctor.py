"""The secrets module's doctor rows: `rows()`, which the announcement's DOCTOR names.

* `rules`: sets.json loads and its pin matches the vendored upstream file; `warn` when a
  rule is dropped, `fail` when the file will not load or the pin differs.
* `engine`: RE2, or the fallback. On the fallback the row starts a worker and scans a
  short text, and fails when the worker does not answer.
* `private-names`: the counts of the list; `off` when it is empty, `warn` for a short or
  empty entry, `fail` when the list will not load.
* `private-names-location`: the config directory, which holds the list and may hold a
  private allowlist, is outside every git work tree.
* `personal-data`: python-stdnum imports; `off` without the extra, needing
  `secrets[personal-data]`.

No row carries an entry of the private names list, and no row prints a path, since a
config path can hold a login that is itself on the list. An entry is named by its key
and 1-based position. Nothing here writes a file.
"""

from __future__ import annotations

import os

from moxi.doctor import Row

MODULE = "secrets"
#: Entries shorter than this, once normalised, get a warning.
SHORT = 3

_ADD_NAME = "moxi config set secrets private_names.words --add NAME"
#: The words of each rules row that fails: the package's own files are damaged.
_REINSTALL = "Reinstall the moxi-secrets package so its rule files are whole again"
#: The command that installs the fast engine.
_INSTALL_RE2 = ["moxi", "install", "secrets", "--with", "re2"]


# -- rules ----------------------------------------------------------------------------------

def _scan():
    """The scan module. The package's own `scan` attribute is the function."""
    import importlib

    return importlib.import_module("moxi_secrets.scan")


def _upstream_path() -> str:
    scan = _scan()
    return os.path.join(scan._RULES_DIR, "upstream", "gitleaks.toml")


def rules_row() -> Row:
    """The rule sets: counts, the pin, dropped rules."""
    import hashlib

    scan = _scan()
    try:
        sets = scan.load_sets()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return Row(MODULE, "rules", "fail",
                   f"sets.json will not load ({type(exc).__name__})",
                   problem="Secrets' rule sets will not load, so no text can be scanned "
                           "with them",
                   fix_words=_REINSTALL)
    try:
        with open(_upstream_path(), "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
    except OSError as exc:
        return Row(MODULE, "rules", "fail",
                   f"the pinned gitleaks rules cannot be read ({type(exc).__name__})",
                   problem="The pinned copy of the gitleaks rules cannot be read, so the "
                           "rule sets cannot be checked against it",
                   fix_words=_REINSTALL)
    pin = sets.upstream
    if digest != pin.get("sha256"):
        return Row(MODULE, "rules", "fail",
                   f"sets.json's pin (gitleaks {pin.get('tag')}) does not match the bytes "
                   "of the vendored rules/upstream/gitleaks.toml",
                   problem="The rule sets do not match the gitleaks rules they were built "
                           "from",
                   fix_words=_REINSTALL)
    raw = sets.data["sets"]
    credentials = raw["credentials"]["rules"]
    upstream = sum(1 for r in credentials if r["source"] == "gitleaks")
    dropped = [f"{name}/{rule_id}" for name in scan.GITLEAKS_SETS
               for rule_id in sets.dropped[name]]
    detail = (f"credentials {len(credentials)} rules ({upstream} from gitleaks "
              f"{pin['tag']}, {len(credentials) - upstream} local), "
              f"broad {len(raw['broad']['rules'])}, {len(dropped)} dropped")
    if dropped:
        return Row(MODULE, "rules", "warn",
                   f"{detail}: {', '.join(dropped)} left out of this release's sets, so "
                   "neither engine runs them",
                   problem=("A rule is left out of this release's sets, so no scan runs it"
                            if len(dropped) == 1 else
                            "Some rules are left out of this release's sets, so no scan "
                            "runs them"))
    return Row(MODULE, "rules", "ok", detail)


# -- engine ---------------------------------------------------------------------------------

#: What the engine row's worker scans: no rule hits it.
PROBE_TEXT = "moxi doctor: a short text for the fallback worker"


def _worker_failure() -> str | None:
    """Start the fallback worker if none runs, scan a short text; how it failed, or None."""
    from . import engine, fallback

    sets = _scan().GITLEAKS_SETS
    found = fallback.scan(engine.Text(PROBE_TEXT), sets, None)
    if all(found.get(name) is not None for name in sets):
        return None
    return fallback.last_failure or "the worker did not scan the text"


def _re2_installed() -> bool:
    """Whether google-re2 is installed, imported or not."""
    from importlib.metadata import PackageNotFoundError, version

    try:
        version("google-re2")
    except PackageNotFoundError:
        return False
    return True


def _re2_fix(why: str) -> dict:
    """The fix of an engine row where a google-re2 wheel fits: install it, or, when it is
    installed and will not import, reinstall it, which installing the extra again
    doesn't do."""
    if _re2_installed():
        return {"fix_words": "Reinstall google-re2, which is installed but will not "
                             f"import, {why}"}
    return {"fix_words": f"Install the RE2 engine {why}", "fix_command": _INSTALL_RE2}


def engine_row() -> Row:
    """RE2 where google-re2 imports; else the fallback, with its worker checked."""
    from . import engine

    if engine.re2_module() is not None:
        return Row(MODULE, "engine", "ok", f"RE2 (google-re2 {engine._re2_version()})")
    fits = engine.re2_wheel_fits()
    failure = _worker_failure()
    if failure is not None:
        fix = (_re2_fix("so secrets scans without the worker") if fits else
               {"fix_words": "Mend what stops the worker, as the detail says, then run the "
                             "doctor again"})
        return Row(MODULE, "engine", "fail",
                   f"fallback: its worker failed a short scan: {failure}",
                   problem="The fallback engine's worker failed a test scan, so texts come "
                           "back unscanned",
                   **fix)
    if fits:
        return Row(MODULE, "engine", "warn",
                   "fallback: large or unusual texts may come back unscanned",
                   problem="Secrets scans with the slower fallback engine, so large or "
                           "unusual texts may go unscanned",
                   **_re2_fix("so every text is scanned"))
    return Row(MODULE, "engine", "ok",
               "fallback: Python re with a deadline (no google-re2 wheel for this platform)")


# -- private names --------------------------------------------------------------------------

def private_names_row() -> Row:
    """The list's counts; off when empty; warnings by key and position."""
    from . import names
    from .scan import SetUnavailable

    try:
        listed = names.private_names()
    except SetUnavailable as exc:
        # The message names the key and the item's position, never a value.
        return Row(MODULE, "private-names", "fail", str(exc),
                   problem="The private names list cannot be read, so no scan can look for "
                           "private names",
                   fix_words="Check the secrets settings to see what is wrong, then "
                             "correct it",
                   fix_command=["moxi", "config", "secrets", "check"])
    counts = (f"words {len(listed.words)}, anywhere {len(listed.anywhere)}, "
              f"emails {len(listed.emails)}, allowed {len(listed.allowed)}")
    problems = []
    short = empty = 0
    for key in names.KEYS:
        for i, entry in enumerate(getattr(listed, key.rpartition(".")[2]), 1):
            norm = names.normalise(entry)
            if not norm:
                empty += 1
                problems.append(f"{key} entry {i} is empty once separators are trimmed, "
                                "so it is left out")
            elif len(norm) < SHORT:
                short += 1
                problems.append(f"{key} entry {i} is shorter than {SHORT} characters")
    if problems:
        return Row(MODULE, "private-names", "warn", f"{counts}; {'; '.join(problems)}",
                   problem=_entries_problem(short, empty),
                   fix_words="See the secrets settings, then lengthen or remove each entry "
                             "the detail names by its key and position",
                   fix_command=["moxi", "config", "secrets"])
    if not (listed.words or listed.anywhere or listed.emails):
        return Row(MODULE, "private-names", "off",
                   "the list is empty, so the private-names set finds nothing", _ADD_NAME)
    return Row(MODULE, "private-names", "ok", counts)


def _entries_problem(short: int, empty: int) -> str:
    """The sentence of the private-names warning, for `short` entries under the length
    and `empty` ones."""
    if short and empty:
        return ("Private names entries under three characters may match more than meant, "
                "and empty ones find nothing")
    if short:
        return ("A private names entry is under three characters, so it may match more "
                "than meant" if short == 1 else
                "Some private names entries are under three characters, so they may match "
                "more than meant")
    return ("A private names entry is empty once trimmed, so it finds nothing" if empty == 1
            else "Some private names entries are empty once trimmed, so they find nothing")


def _work_tree_above(candidate_dir) -> bool:
    """True when `directory` or a parent of it holds `.git`, and it is not itself inside
    a `.git` directory (git tracks nothing there)."""
    from pathlib import Path

    candidate_dir = Path(candidate_dir)
    if ".git" in candidate_dir.parts:
        return False
    return any(os.path.lexists(p / ".git") for p in (candidate_dir, *candidate_dir.parents))


def private_names_location_row() -> Row:
    """The config directory, as named and with links resolved, outside every work tree."""
    from moxi import paths

    layout = paths.Layout(MODULE)
    config_dir = layout.config_file().parent
    try:
        resolved = config_dir.resolve()
    except OSError:
        resolved = config_dir
    if _work_tree_above(config_dir.absolute()) or _work_tree_above(resolved):
        return Row(MODULE, "private-names-location", "warn",
                   "the secrets config directory lies inside a git work tree (it or a "
                   "parent directory holds .git, directly or through a link): a repo there, "
                   "such as a dotfiles repo, could publish the private names list in the "
                   "config file and a private allowlist kept beside it",
                   problem="The secrets settings are inside a git work tree, where a repo "
                           "could publish your private names",
                   fix_words="Run this command first to see where the settings file is now, "
                             f"then set {layout.prefix}CONFIG_HOME or {paths.HOME_ENV} to a "
                             "folder outside every git work tree. Run it again and move the "
                             "file to the new path it shows",
                   fix_command=["moxi", "config", "secrets", "path"])
    return Row(MODULE, "private-names-location", "ok",
               "the config file, and a private allowlist kept beside it, are outside every "
               "git work tree")


# -- personal data --------------------------------------------------------------------------

_INSTALL_PERSONAL = "moxi install secrets --with personal-data"


def _stdnum_version() -> str | None:
    """python-stdnum's installed version, or None when it is not installed."""
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("python-stdnum")
    except PackageNotFoundError:
        return None


def personal_data_row() -> Row:
    """python-stdnum imports; off without the extra, needing `secrets[personal-data]`."""
    try:
        from stdnum import iban, luhn  # noqa: F401
        from stdnum.us import ssn  # noqa: F401
    except Exception as exc:  # noqa: BLE001 - a broken install is this row's fail
        installed = _stdnum_version()
        if installed is None:
            return Row(MODULE, "personal-data", "off",
                       "python-stdnum is not installed, so the personal-data set is off",
                       _INSTALL_PERSONAL, needs="secrets[personal-data]")
        return Row(MODULE, "personal-data", "fail",
                   f"python-stdnum {installed} is installed but will not import "
                   f"({type(exc).__name__})",
                   problem="The python-stdnum library is installed but will not load, so "
                           "the personal-data set cannot run",
                   fix_words="Reinstall python-stdnum by hand, since installing the "
                             "personal-data extra again skips a library already installed")
    installed = _stdnum_version()
    return Row(MODULE, "personal-data", "ok",
               f"python-stdnum {installed} imports" if installed else "python-stdnum imports")


def rows() -> list:
    """The module's own checks, as moxi.doctor.Row values, in a fixed order."""
    return [rules_row(), engine_row(), private_names_row(), private_names_location_row(),
            personal_data_row()]
