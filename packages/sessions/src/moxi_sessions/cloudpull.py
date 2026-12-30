"""One pull of a cloud Claude Code session's transcript, and a run of pulls.

A pull runs Claude Code's own teleport with one fixed local command (`PROMPT`), which
Claude Code answers itself with no model turn, in sessions' pull folder
(`cloud.pull_dir()`), with stdin closed and output captured, bounded by `cloud.pull_wait_s`
with its whole process tree:

    claude -p --teleport <session_ key> --safe-mode --strict-mcp-config --tools ""
           --model haiku --output-format json "/model"

`--safe-mode` loads none of the user's hooks, plugins, MCP servers or instruction files,
`--strict-mcp-config` with no config loads no MCP server, and `--tools ""` gives it no
tool.

**No pull starts unless the one before it was proved to have run no model turn**
(`moxi_sessions.cloudstop`). `_teleport` is the one place that runs the command. It writes
the stop file before it starts any `claude`, reads the proof from the run's answer, and
removes the file only when the run is proved free. `pull_locked` raises `cloudstop.Stopped`
while the file is there. The answer's `result` text is never kept or logged.

**The folder** (`moxi_sessions.cloudrepo`) is an empty git repository made anew for every
run, never a checkout of the user's. When Claude Code asks for a checkout of the session's
repository, its name goes into the list, and the pull runs once more with that name as
`origin`.

**The environment** (`pull_env`): this process's, then every `MOXI_*` name removed, the
`CLAUDE*` half of a session's stamps removed by the core's `scrub_claude` (which keeps the
user's own Claude Code configuration and sign-in) and `AI_AGENT` with it, git's
repository variables removed, and each name of the core's terminal record set (`PATH`,
`PATHEXT`, the home folders, `CLAUDE_CONFIG_DIR`, ...) to the record's value, one the
record holds as unset removed. With no record the process's own values stay. Then a
Claude Code account of the core's `accounts` setting, where it has a row, gives its folder,
and `GIT_ALLOW_PROTOCOL=none` stops git from fetching the session's branch. On Windows
names compare without case. `claude` and `git` are found with `moxi.paths.which` over that
environment.

**The accounts** (`account_envs`). A pull has one environment for each row the `accounts`
setting has for Claude Code, the default account's first (`pull_env` is that one), and they
differ in the account's folder alone. A session is asked for under each in turn, every try
one run of `_teleport` under the stop's rule, until one gives an answer other than
`not-found` or leaves a stop: the pull's answer is `not-found` only when every account said
so, and that is one miss of the entry's count, whatever the number of accounts. The account
whose try copied the session is written into its entry (`cloud.ACCOUNT`), and a later pull
asks that account alone while the setting still has its row. With one row or none there is
one environment, and no entry names an account.

**The steps** (`pull`), under the pull lock (`cloud.pull_lock_path()`), which one pull
holds at a time: the stop file; `claude purge <pull folder> -y`, run like the pull and
judged by what it leaves; the pull; the proof; the copy, the one new transcript under the
projects root of the pull's environment, in a project folder that may hold one
(`cloud.may_hold_pull_copies`), whose head names the pull folder; the merge into the store
(`cloudmerge`), each line placed in the folder the entry holds (`cloudmerge.placed`);
`claude purge` again, and a check that the copy is gone. A copy whose run stopped pulls is
merged and purged like any other. The list's entry is written once, under the list lock,
after the merge; no list lock is held while `claude` runs.

**The folder** (`place_copies`), the checkout of the session's repository on this machine
(`moxi_sessions.cloudcheckout`), is looked for after the pulls and after `remove_old`,
with neither lock held, by the timer's run, a hand pull and `cloudtook.pull_previous`; a
hand pull and `pull_previous` look only for the repository of the session they pulled,
the timer's run for every entry with stored lines, `settled` ones too. A repository is
due when one of its entries has no `folder` key, or when the newest `folder_looked_at`
among its entries is `LOOK_EVERY_S` old; within that time only the folders its entries
hold are asked, for the entries without the key. Found, every entry of the repository
with stored lines gets the folder; found none, or no answer from git, each keeps the one
it has, and one without the key gets `""`. An entry with no GitHub repository gets `""`
and no look. With no git, nothing is looked for or stamped.

Each entry is then written under the pull lock, read again first (one removed meanwhile is
left alone): its stored copy, written whole where a line's `cwd` or `entrypoint` differs,
then its `folder` and `folder_looked_at` (`cloud.change`). A copy that can't be written
leaves one line in the log and no key, so the next run does it again. A look that fails
never fails a pull: it leaves one warning, naming the sessions, never a folder.

**The answer.** One copy holding the cloud's lines is `ok`, whatever the exit. Otherwise
Claude Code's stderr names the refusal: `not-found`, `no-history`, `no-checkout` (it won't
copy the session into the empty repository), or `refused` for any other run that ended by
itself with no answer and no transcript. Anything else is `failed`, with its first line cut
at 200 characters: no `claude` or no `git`, no sign-in, no copy, more than one, a copy with
no line of the cloud's, no exit within the bound, or a store that couldn't be written.

After the pulls and the looks of a run, when a copy changed, each entry point of the group
`moxi.sessions.stored` is called once as after an upload, with the harness (`claude`) and
the store ids that changed, each once, a tuple of str; memory registers one that starts
its walk.
"""

from __future__ import annotations

import logging
import os
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from moxi import accounts, files, github, modules, paths, proc, terminal
from moxi.config import ConfigError

from . import cloud, cloudcheckout, cloudmerge, cloudrepo, cloudstop
from .formats import STORED_GROUP

PROMPT = "/model"
MODEL = "haiku"
NOT_FOUND_TEXT = "Session not found"
NO_HISTORY_TEXT = "Couldn't load the history of cloud session"
REFUSED_TEXT = "invalid session ID"
#: Claude Code's words for a machine that isn't signed in, which says nothing of a session.
SIGN_IN_TEXTS = ("claude.ai sign-in", "/login")
NO_CLAUDE = "no claude on the PATH your terminal records"
NO_GIT = "no git on the PATH your terminal records"
NO_STOP_FILE = "the stop file couldn't be written, so nothing was copied"
NO_COPY = "no copy was written"
MANY_COPIES = "more than one copy"
NO_CLOUD_LINE = "the copy holds no line of the cloud session"
NOT_LISTED = "not recorded: removed before its pull began"
LINE_MAX_CHARS = 200
#: How often a repository's checkout is looked for again: a day.
LOOK_EVERY_S = 24 * 60 * 60

_log = logging.getLogger("moxi.sessions")


@dataclass
class Pulled:
    """One pull's outcome: the session's `key`, its `answer` and that answer's `line`,
    how many lines it brought (`new_lines`), how many are stored, the gap it found, how
    the store was written (`append`, `rewrite`, `same`), the `repo` Claude Code asked a
    checkout of, the `stop` this pull left, None when it was proved free, and `account`,
    the id of the account whose try copied the session where the pull had several to ask,
    else None."""

    key: str
    answer: str
    line: str | None = None
    new_lines: int = 0
    lines_stored: int | None = None
    newest_line_at: str | None = None
    gap: dict | None = None
    written: str | None = None
    leftover: str | None = None
    store_id: str = ""
    repo: str | None = None
    stop: dict | None = None
    account: str | None = None

    @property
    def ok(self) -> bool:
        return self.answer == cloud.OK

    def as_dict(self) -> dict:
        return {"session": self.key, "store_id": self.store_id, "answer": self.answer,
                "line": self.line, "new_lines": self.new_lines,
                "lines_stored": self.lines_stored, "gap": self.gap}


# --- the environment and the command -------------------------------------------------

def read_record():
    """The core's terminal record, or None when there is none to read."""
    try:
        found = terminal.read()
    except (LookupError, OSError):
        return None
    return found if isinstance(found, terminal.Record) else None


def pull_env(base: Mapping[str, str] | None = None, *, record=None,
             use_record: bool = True, is_windows: bool = os.name == "nt") -> dict[str, str]:
    """The environment a pull runs with (module docstring). `record` is a terminal record
    (None: the core's, read now); with `use_record` false, or no record, the record's
    names keep this environment's values. It is the default account's, the first of
    `account_envs`."""
    return account_envs(base, record=record, use_record=use_record,
                        is_windows=is_windows)[0][1]


def account_envs(base: Mapping[str, str] | None = None, *, record=None,
                 use_record: bool = True, is_windows: bool = os.name == "nt"
                 ) -> list[tuple[str | None, dict[str, str]]]:
    """A pull's environment under each Claude Code account the `accounts` setting has a row
    for, with the account's id, the default account's first, then the others as the setting
    lists them. With no row, or a setting that can't be read, it is the one environment
    alone, under no id (None). `base`, `record` and `use_record` are `pull_env`'s."""
    norm = str.upper if is_windows else (lambda name: name)
    source = dict(os.environ if base is None else base)
    places = {name: value for name, value in source.items()
              if norm(name).startswith("MOXI_")}
    env = {name: value for name, value in source.items()
           if name not in places and norm(name) not in cloudrepo.LOCAL_VARS}
    env = modules.scrub_claude(env, is_windows=is_windows)
    if use_record and record is None:
        record = read_record()
    if use_record and record is not None:
        for name in list(env):
            if terminal.in_set(norm(name), fold=is_windows):
                del env[name]
        env.update({norm(name): value for name, value in record.env.items()
                    if not norm(name).startswith("MOXI_")})
    for held in [each for each in env if norm(each) == _FETCH_ENV]:
        del env[held]
    env[_FETCH_ENV] = "none"
    # The accounts come from this Moxi's own config, which the MOXI_* names place.
    found = []
    for account_id, changes in _account_changes({**env, **places}):
        own = dict(env)
        for name, value in changes.items():
            for held in [each for each in own if norm(each) == norm(name)]:
                del own[held]
            if value is not None:
                own[name] = value
        found.append((account_id, own))
    return found


#: git's list of the ways it may reach a remote; it overrides every git setting.
_FETCH_ENV = "GIT_ALLOW_PROTOCOL"


def _account_changes(env: Mapping[str, str]) -> list[tuple[str | None, dict[str, str | None]]]:
    """Each configured Claude Code account's id and the variable that names its folder, the
    default account's first; one row with no id and no variable when the `accounts` setting
    has no row for Claude Code or can't be read."""
    try:
        rows = [account for account in accounts.listed(cloud.HARNESS, env)
                if account.configured]
    except (ConfigError, LookupError, OSError, ValueError) as exc:
        _log.warning("cloud pull: the accounts setting can't be read: %s", exc)
        rows = []
    if not rows:
        return [(None, {})]
    rows.sort(key=lambda account: not account.default)
    return [(account.id, accounts.env_for(account)) for account in rows]


def command(claude: str, key: str) -> list[str]:
    """The pull's command line for the session `key`."""
    return [claude, "-p", "--teleport", key, "--safe-mode", "--strict-mcp-config",
            "--tools", "", "--model", MODEL, "--output-format", "json", PROMPT]


def purge_command(claude: str, pull_dir: Path) -> list[str]:
    return [claude, "purge", str(pull_dir), "-y"]


# --- finding the copy ----------------------------------------------------------------

def projects_root(env: Mapping[str, str]) -> Path:
    """Claude Code's projects root in the pull's environment."""
    return paths.claude_home(env) / "projects"


@dataclass(frozen=True)
class Transcripts:
    """The transcripts in the project folders that may hold a pull's copy, each with its
    modification time: `copies`, whose head names the pull folder, and `unnamed`, whose
    head names no folder, in a project folder that may be the pull folder's.
    `is_complete` is False when a folder or a file couldn't be looked at."""

    copies: dict[Path, int]
    unnamed: dict[Path, int]
    is_complete: bool = True

    def new_since(self, before: Transcripts) -> tuple[list[Path], bool | None]:
        """The copies `before` didn't hold, and whether any transcript is new or changed:
        None when that can't be told."""
        copies = sorted(path for path in self.copies if path not in before.copies)
        old = {**before.copies, **before.unnamed}
        is_changed = any(old.get(path) != at
                         for path, at in {**self.copies, **self.unnamed}.items())
        if not is_changed and not (self.is_complete and before.is_complete):
            return copies, None
        return copies, is_changed


def transcripts(env: Mapping[str, str]) -> Transcripts:
    """Look for pulls' transcripts under the projects root of `env`. Only the project
    folders that may hold one (`cloud.may_hold_pull_copies`) are read. A folder that isn't
    there holds none; one that can't be listed leaves the answer incomplete."""
    copies: dict[Path, int] = {}
    unnamed: dict[Path, int] = {}
    is_complete = True

    def listed(parent_dir: str | os.PathLike) -> list[os.DirEntry]:
        nonlocal is_complete
        try:
            with os.scandir(parent_dir) as items:
                return list(items)
        except (FileNotFoundError, NotADirectoryError):
            return []
        except OSError:
            is_complete = False
            return []

    for project_dir in listed(projects_root(env)):
        if not cloud.may_hold_pull_copies(project_dir.name):
            continue
        for item in listed(project_dir.path):
            if not item.name.endswith(".jsonl"):
                continue
            path = Path(item.path)
            try:
                changed_at = path.stat().st_mtime_ns
            except FileNotFoundError:
                continue
            except OSError:
                is_complete = False
                continue
            cwd = cloud.head_cwd(path)
            if cwd is None:
                if cloud.may_be_pull_project(project_dir.name):
                    unnamed[path] = changed_at
            elif cloud.is_pull_cwd(cwd):
                copies[path] = changed_at
    return Transcripts(copies, unnamed, is_complete)


# --- the answer ----------------------------------------------------------------------

def first_line(text: str) -> str | None:
    for raw in text.splitlines():
        if raw.strip():
            return raw.strip()[:LINE_MAX_CHARS]
    return None


def miss_of(stderr: str) -> str | None:
    """The refusal Claude Code's stderr names, or None."""
    if cloudrepo.is_checkout_refusal(stderr):
        return cloud.NO_CHECKOUT
    if NOT_FOUND_TEXT in stderr:
        return cloud.NOT_FOUND
    if NO_HISTORY_TEXT in stderr:
        return cloud.NO_HISTORY
    if REFUSED_TEXT in stderr:
        return cloud.REFUSED
    return None


def _text(data) -> str:
    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", "replace")
    return data


# --- one pull ------------------------------------------------------------------------

@dataclass(frozen=True)
class Ran:
    """How one command ended. `exit_code` is None when it never started or its end was
    lost; `lost` says why for one that did start."""

    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None
    was_ended: bool = False
    lost: str | None = None


def _run(argv: Sequence[str], env: Mapping[str, str], cwd: Path, wait_s: float) -> Ran:
    """Run `argv` to its end, or end its whole process tree after `wait_s` seconds."""
    started = []
    try:
        done = proc.run(list(argv), timeout_s=wait_s, env=env, cwd=cwd, end_tree=True,
                        on_start=started.append)
    except subprocess.TimeoutExpired as exc:
        return Ran(_text(exc.stdout), _text(exc.stderr), was_ended=True)
    except OSError as exc:
        return Ran(stderr=str(exc), lost=str(exc) if started else None)
    return Ran(_text(done.stdout), _text(done.stderr), done.returncode)


def _purge(claude: str, env: Mapping[str, str], pull_dir: Path, wait_s: float) -> None:
    # Judged by what it leaves: it exits 1 on a folder with nothing to remove.
    _run(purge_command(claude, pull_dir), env, pull_dir, wait_s)


def pull_locked(key: str, *, wait_s: float, env: Mapping[str, str], repo: str | None = None,
                work_dir: str | None = None, now: Callable[[], float] = time.time,
                envs: Sequence[tuple[str | None, Mapping[str, str]]] = (),
                account: str | None = None) -> Pulled:
    """Pull `key` into the store; the caller holds the pull lock. Writes no list entry.
    `repo` is the session's repository where the list knows it; when Claude Code asks for
    another, the pull runs once more with that one. `work_dir` is the copy's folder, which
    every stored line names as its `cwd` (none when empty or None). `envs` are the
    environments of the accounts to ask (`account_envs`; empty: `env` alone) and `account`
    the id the session's entry holds: the pull asks that account alone when `envs` has it,
    else each in turn (the module's "The accounts"). Raises `cloudstop.Stopped`, and starts
    nothing, while pulls are stopped."""
    stop = cloudstop.read_stop()
    if stop is not None:
        raise cloudstop.Stopped(stop)
    sid = cloud.store_id(key)
    claude = paths.which("claude", env)
    if claude is None:
        return Pulled(key, cloud.FAILED, NO_CLAUDE, store_id=sid)
    git = paths.which("git", env)
    if git is None:
        return Pulled(key, cloud.FAILED, NO_GIT, store_id=sid)

    def under(run_env: Mapping[str, str]) -> Pulled:
        def teleport(origin: str | None) -> Pulled:
            return _teleport(key, sid, claude=claude, git=git, env=run_env, repo=origin,
                             work_dir=work_dir, wait_s=wait_s, now=now)

        pulled = teleport(repo)
        asked = pulled.repo
        is_other = asked is not None and asked.casefold() != (repo or "").casefold()
        if is_other and not pulled.ok and pulled.stop is None:
            pulled = teleport(asked)
            pulled.repo = pulled.repo or asked
        return pulled

    asked_envs = list(envs) or [(None, env)]
    held = [each for each in asked_envs if account is not None and each[0] == account]
    leftover = None
    for account_id, run_env in held or asked_envs:
        pulled = under(run_env)
        pulled.leftover = leftover = pulled.leftover or leftover
        if pulled.ok and len(asked_envs) > 1:
            pulled.account = account_id
        # The next account is asked only after a free "not found": a stop ends the round.
        if pulled.answer != cloud.NOT_FOUND or pulled.stop is not None:
            break
    return pulled


def _teleport(key: str, sid: str, *, claude: str, git: str, env: Mapping[str, str],
              repo: str | None, work_dir: str | None, wait_s: float,
              now: Callable[[], float]) -> Pulled:
    """Run the teleport once and read its proof, the only place that runs it. The stop file
    is there from before the first `claude` until the run is proved free."""
    pull_dir = cloud.pull_dir()
    try:
        cloud.store_dir(make=True)
        cloudrepo.make(pull_dir, git=git, env=env, repo=repo)
    except OSError as exc:
        return Pulled(key, cloud.FAILED, first_line(str(exc)), store_id=sid)
    try:
        stop = cloudstop.begin(key, now=now())
    except OSError as exc:
        return Pulled(key, cloud.FAILED, first_line(f"{NO_STOP_FILE}: {exc}"), store_id=sid)
    _purge(claude, env, pull_dir, wait_s)
    before = transcripts(env)
    # A copy's made-up lines are told by the system's clock, whatever clock keeps the list.
    started = time.time()
    ran = _run(command(claude, key), env, pull_dir, wait_s)
    found, has_transcript = transcripts(env).new_since(before)
    proof = cloudstop.Proof(free=False, why=f"Moxi lost track of it ({ran.lost})") \
        if ran.lost else cloudstop.proof_of(
            ran.stdout, exit_code=ran.exit_code, was_ended=ran.was_ended,
            has_transcript=has_transcript, wait_s=wait_s)
    kept = _settle_stop(stop, proof)
    pulled = _judge(key, sid, found, ran, proof, since=started, wait_s=wait_s,
                    work_dir=work_dir)
    pulled.stop = kept
    pulled.repo = cloudrepo.asked_repo(ran.stderr)
    left = [*found, *before.copies]
    if left:
        _purge(claude, env, pull_dir, wait_s)
        still = [path for path in left if path.exists()]
        if still:
            pulled.leftover = str(still[0])
            _log.warning("cloud pull %s: a copy was left at %s", key, pulled.leftover)
    return pulled


def _settle_stop(stop: dict, proof: cloudstop.Proof) -> dict | None:
    """Remove the stop file when `proof` is free, else write its reason and leave it.
    Returns the stop now in force, or None."""
    if proof.free:
        try:
            cloudstop.clear()
            return None
        except OSError as exc:
            _log.warning("cloud pull: the stop file couldn't be removed: %s", exc)
            proof = cloudstop.Proof(free=False, why="it used no model, but Moxi couldn't "
                                                    f"remove its own stop file ({exc})")
    kept = cloudstop.keep(stop, proof)
    _log.error("%s", cloudstop.words(kept))
    return kept


def _judge(key: str, sid: str, found: list[Path], ran: Ran, proof: cloudstop.Proof, *,
           since: float, wait_s: float, work_dir: str | None = None) -> Pulled:
    if len(found) > 1:
        return Pulled(key, cloud.FAILED, MANY_COPIES, store_id=sid)
    if len(found) == 1:
        try:
            with open(found[0], "rb") as fh:
                pulled_lines = cloudmerge.cloud_lines(cloudmerge.parse_lines(fh), since)
        except OSError as exc:
            return Pulled(key, cloud.FAILED, first_line(str(exc)), store_id=sid)
        if pulled_lines:
            return _store(key, sid, pulled_lines, work_dir)
    said = first_line(ran.stderr)
    miss = miss_of(ran.stderr)
    if miss is not None:
        return Pulled(key, miss, said, store_id=sid)
    if ran.was_ended:
        return Pulled(key, cloud.FAILED, f"no exit within {wait_s:g} s", store_id=sid)
    if found:
        return Pulled(key, cloud.FAILED, NO_CLOUD_LINE, store_id=sid)
    if (proof.is_refusal and ran.exit_code is not None
            and not any(text in ran.stderr for text in SIGN_IN_TEXTS)):
        return Pulled(key, cloud.REFUSED, said or f"exit {ran.exit_code}, and no reason given",
                      store_id=sid)
    return Pulled(key, cloud.FAILED, said or NO_COPY, store_id=sid)


def _store(key: str, sid: str, pulled_lines: list[dict], work_dir: str | None) -> Pulled:
    """Merge the pull's cloud lines into the stored copy, `cwd` and `entrypoint` taken off
    both before they are compared, and write the result with every line placed in
    `work_dir`, compared with the stored lines as they are on disk."""
    path = cloud.store_path(sid)
    stored = cloudmerge.read_stored(path)
    pulled_lines = [cloudmerge.as_stored(line, sid) for line in pulled_lines]
    merged = cloudmerge.merge([cloudmerge.bare(line) for line in stored], pulled_lines)
    try:
        written = cloudmerge.write(path, stored, cloudmerge.placed(merged.lines, work_dir))
    except OSError as exc:
        return Pulled(key, cloud.FAILED, first_line(f"the store couldn't be written: {exc}"),
                      store_id=sid)
    return Pulled(key, cloud.OK, None, new_lines=merged.new_lines,
                  lines_stored=len(merged.lines),
                  newest_line_at=cloudmerge.newest_time(merged.lines),
                  gap=None if merged.gap is None else asdict(merged.gap),
                  written=written, store_id=sid)


# --- the list's side -----------------------------------------------------------------

def record_outcome(pulled: Pulled, *, now: float) -> None:
    """Write the pull's outcome into its list entry, under the list lock: the account that
    held the session too, when the pull names one."""
    gap = None
    if pulled.gap:
        gap = {**pulled.gap, "found_at": cloud.now_stamp(now)}

    def apply(doc: dict) -> None:
        doc["leftover"] = pulled.leftover
        entry = doc["sessions"][cloud.HARNESS].get(pulled.key)
        if entry is None:
            return
        if pulled.account is not None:
            entry[cloud.ACCOUNT] = pulled.account
        cloud.after_pull(entry, pulled.answer, now=now, line=pulled.line,
                         new_lines=pulled.new_lines, newest_line_at=pulled.newest_line_at,
                         lines_stored=pulled.lines_stored, gap=gap, repo=pulled.repo)

    cloud.change(apply)


def pull(key: str, *, wait_s: float, env: Mapping[str, str] | None = None,
         now: Callable[[], float] = time.time,
         envs: Sequence[tuple[str | None, Mapping[str, str]]] | None = None) -> Pulled:
    """Take the pull lock, pull `key`, write its entry, and free the lock. `envs` are the
    environments of the accounts to ask (`account_envs()` when None; `env` alone when that
    is given without them). A session no longer listed once the lock is taken (removed
    while the pull waited) is not pulled: its answer is `failed` with `NOT_LISTED`, and
    nothing is stored. Raises `cloudstop.Stopped`, and starts nothing, while pulls are
    stopped."""
    if envs is None:
        envs = account_envs() if env is None else [(None, dict(env))]
    run_env = envs[0][1] if env is None else dict(env)
    with files.lock(cloud.pull_lock_path(), timeout_s=None):
        entry = cloud.entry_for(key)
        if entry is None:
            return Pulled(key, cloud.FAILED, NOT_LISTED, store_id=cloud.store_id(key))
        pulled = pull_locked(key, wait_s=wait_s, env=run_env, repo=entry.get("repo"),
                             work_dir=entry.get("folder"), now=now, envs=envs,
                             account=entry.get(cloud.ACCOUNT))
        record_outcome(pulled, now=now())
    return pulled


def tell_stored(store_ids: Sequence[str]) -> None:
    """Call each entry point of `STORED_GROUP` with Claude Code's name and the store ids a
    run changed, each once."""
    store_ids = tuple(dict.fromkeys(store_ids))
    if not store_ids:
        return
    for ext in modules.extensions(STORED_GROUP):
        try:
            ext.load()(cloud.HARNESS, store_ids)
        except Exception as exc:  # noqa: BLE001 - a hearer's failure never fails a pull
            _log.warning("cloud pull: %s didn't take the stored ids: %s", ext.name, exc)


def changed_ids(pulls: Sequence[Pulled]) -> list[str]:
    """The store ids of the pulls that wrote their stored copy."""
    return [p.store_id for p in pulls if p.ok and p.written not in (None, "same")]


# --- the copy's folder ---------------------------------------------------------------

def _repo_of(entry: Mapping) -> str | None:
    """The GitHub repository looked for for `entry`, case-folded, or None."""
    repo = entry.get("repo")
    return repo.casefold() if github.is_repo(repo) else None


def place_copies(keys: Sequence[str] | None = None, *, now: float,
                 env: Mapping[str, str] | None = None,
                 finder: cloudcheckout.Finder | None = None) -> list[str]:
    """Look for the folders of the stored copies (the module's "The folder") and write
    them: for the repositories of the sessions `keys`, or of every entry with stored lines
    with None. `env` is a pull's (`pull_env()` when None) and `finder` the run's looks.
    Returns the store ids whose copy was written again. Never raises: a look that fails
    leaves one warning."""
    try:
        return _place_copies(keys, now=now, env=env, finder=finder)
    except Exception as exc:  # noqa: BLE001 - a failed look never fails a pull
        named = ", ".join(keys) if keys else "the stored copies"
        _log.warning("cloud: the folder of %s wasn't looked for: %s", named,
                     type(exc).__name__)
        return []


def _place_copies(keys: Sequence[str] | None, *, now: float,
                  env: Mapping[str, str] | None,
                  finder: cloudcheckout.Finder | None) -> list[str]:
    every = cloud.entries()
    stored = [entry for entry in every if entry.get("lines_stored")]
    if keys is not None:
        wanted = set(keys)
        repos = {_repo_of(e) for e in stored if e["key"] in wanted} - {None}
        stored = [e for e in stored if e["key"] in wanted or _repo_of(e) in repos]
    plan: dict[str, tuple[str, str | None]] = {}
    groups: dict[str, list[dict]] = {}
    for entry in stored:
        repo = _repo_of(entry)
        if repo is None:
            if "folder" not in entry:
                plan[entry["key"]] = ("", None)
        else:
            groups.setdefault(repo, []).append(entry)
    for repo, targets in groups.items():
        try:
            looked = _look(repo, targets, every, now=now, env=env, finder=finder)
        except Exception as exc:  # noqa: BLE001 - one repository's failure ends no other
            _log.warning("cloud: the folder of %s wasn't looked for: %s",
                         ", ".join(e["key"] for e in targets), type(exc).__name__)
            continue
        if looked is None:
            break                      # no git: nothing is looked for or stamped
        finder = looked[1]
        plan.update(looked[0])
    changed = []
    for key, (work_dir, stamp) in plan.items():
        sid = _write_place(key, work_dir, stamp)
        if sid is not None:
            changed.append(sid)
    return changed


def _look(repo: str, targets: list[dict], every: Sequence[dict], *, now: float,
          env: Mapping[str, str] | None, finder: cloudcheckout.Finder | None
          ) -> tuple[dict[str, tuple[str, str | None]], cloudcheckout.Finder] | None:
    """The folder and stamp to write on each of `targets`, the entries of `repo` with
    stored lines, that are due, and the run's looks; None when there is no git."""
    group = [entry for entry in every if _repo_of(entry) == repo]
    missing = [entry for entry in targets if "folder" not in entry]
    stamps = sorted(((seconds, entry["folder_looked_at"]) for entry in group
                     if (seconds := cloud.stamp_seconds(entry.get("folder_looked_at")))
                     is not None), reverse=True)
    is_fresh = bool(stamps) and now - stamps[0][0] < LOOK_EVERY_S
    if is_fresh and not missing:
        return {}, finder
    if finder is None:
        run_env = pull_env() if env is None else dict(env)
        git = paths.which("git", run_env)
        if git is None:
            return None
        finder = cloudcheckout.Finder(git=git, env=run_env)
    by_stamp = sorted(group, key=lambda e: cloud.stamp_seconds(e.get("folder_looked_at"))
                      or 0.0, reverse=True)
    kept = [entry["folder"] for entry in by_stamp
            if isinstance(entry.get("folder"), str) and entry["folder"]]
    found = finder.find(targets[0]["repo"], kept, within_day=is_fresh)
    if is_fresh:
        return {entry["key"]: (found or "", stamps[0][1]) for entry in missing}, finder
    stamp = cloud.now_stamp(now)
    return {entry["key"]: (found or entry.get("folder") or "", stamp)
            for entry in targets}, finder


def _write_place(key: str, work_dir: str, stamp: str | None) -> str | None:
    """Write `work_dir` on the stored copy of `key` and then its keys, under the pull lock;
    returns the store id when the copy was written again. One no longer listed is left
    alone; one whose copy can't be written gets no key."""
    with files.lock(cloud.pull_lock_path(), timeout_s=None):
        entry = cloud.entry_for(key)
        if entry is None:
            return None
        sid = entry["store_id"]
        path = cloud.store_path(sid)
        try:
            stored = cloudmerge.read_stored(path)
            written = (cloudmerge.write(path, stored, cloudmerge.placed(stored, work_dir))
                       if stored else "same")
        except OSError as exc:
            _log.warning("cloud: the copy of %s couldn't be written with its folder: %s",
                         key, exc.strerror or type(exc).__name__)
            return None

        def apply(doc: dict) -> None:
            row = doc["sessions"][cloud.HARNESS].get(key)
            if row is None:
                return
            row["folder"] = work_dir
            if stamp is not None:
                row["folder_looked_at"] = stamp

        cloud.change(apply)
    return sid if written != "same" else None


def remove(key: str) -> dict | None:
    """Forget `key` and remove its stored copy, under the pull lock and then the list
    lock, so no merge of it is writing. Returns the entry, or None when not listed."""
    with files.lock(cloud.pull_lock_path(), timeout_s=None):
        entry = cloud.forget(key)
        if entry is not None:
            try:
                cloud.store_path(entry["store_id"]).unlink()
            except FileNotFoundError:
                pass
    return entry


def remove_old(*, keep_days: int, now: float) -> list[str]:
    """With `keep_days` 1 or more, remove each session whose newest stored line is older
    than that, as `remove` does; at 0 remove nothing. Returns the keys removed."""
    if keep_days <= 0:
        return []
    gone = []
    for entry in cloud.entries():
        newest = cloud.stamp_seconds(entry.get("newest_line_at"))
        if newest is not None and now - newest > keep_days * 86400:
            if remove(entry["key"]) is not None:
                gone.append(entry["key"])
    return gone


def settle_due(*, settle_days: int, now: float) -> list[dict]:
    """Turn each session whose newest line is older than `settle_days` `settled`, and
    return the entries the timer pulls now."""

    def apply(doc: dict) -> list[dict]:
        due = []
        for entry in doc["sessions"][cloud.HARNESS].values():
            if (entry["state"] in (cloud.NEW, cloud.LIVE, cloud.FAILING)
                    and cloud.is_settled(entry, now=now, settle_days=settle_days)):
                entry["state"] = cloud.SETTLED
            if cloud.is_due(entry, now=now):
                due.append(dict(entry))
        return sorted(due, key=lambda e: (e.get("last_pull_at") or "", e["key"]))

    return cloud.change(apply)


def run_due(*, wait_s: float, settle_days: int, keep_days: int,
            now: Callable[[], float] = time.time) -> list[Pulled]:
    """The timer's run: settle, pull every due session in turn (the pull lock taken and
    freed around each; one removed meanwhile is left out), remove copies past
    `keep_days`, look for the copies' folders (`place_copies`), and tell the hearers once.
    Its pulls end at the first that stops pulls, which skips `remove_old` but not the
    looks, and it sends the stop's notice. While pulls are stopped before it begins it
    only sends that, and raises `cloudstop.Stopped`."""
    out: list[Pulled] = []
    stop = cloudstop.stopped()
    if stop is None:
        envs = account_envs()
        run_env = envs[0][1]
        for entry in settle_due(settle_days=settle_days, now=now()):
            try:
                pulled = pull(entry["key"], wait_s=wait_s, now=now, envs=envs)
            except cloudstop.Stopped as exc:
                stop = exc.stop
                break
            if pulled.line != NOT_LISTED:
                out.append(pulled)
            if pulled.stop is not None:
                stop = pulled.stop
                break
        else:
            remove_old(keep_days=keep_days, now=now())
        placed = place_copies(None, now=now(), env=run_env)
        tell_stored([*changed_ids(out), *placed])
    if stop is not None:
        cloudstop.tell(stop)
        if not out:
            raise cloudstop.Stopped(stop)
    return out


class Off(Exception):  # noqa: N818 -- a refusal, named by what it says
    """`cloud.enabled` is false."""

    def __init__(self):
        super().__init__(OFF_LINE)


OFF_LINE = "cloud pulls are off: moxi config set sessions cloud.enabled true"


def cloud_pull(session: str | None = None, *,
               now: Callable[[], float] = time.time) -> list[Pulled]:
    """Pull `session` now (recording it first, source `hand`, when it isn't listed) and
    look for its copy's folder, or, with None, every due session as the timer does. Raises `Off` while `cloud.enabled`
    is false, `cloudstop.Stopped` while pulls are stopped, and `cloud.Refused` for a form
    Moxi can't pull. A pull that stops pulls is returned, with its `stop`."""
    from . import settings

    if not settings.cloud_enabled():
        raise Off()
    wait_s, settle_days, keep_days = settings.cloud_limits()
    if session is None:
        return run_due(wait_s=wait_s, settle_days=settle_days, keep_days=keep_days, now=now)
    key, _ = cloud.parse(session)
    if cloud.entry_for(key) is None:
        cloud.cloud_add(session, source="hand", now=now())
    pulled = pull(key, wait_s=wait_s, now=now)
    tell_stored([*changed_ids([pulled]), *place_copies([key], now=now())])
    if pulled.stop is not None:
        cloudstop.tell(pulled.stop)
    return [pulled]


__all__ = ["LOOK_EVERY_S", "MANY_COPIES", "MODEL", "NOT_LISTED", "NO_CLAUDE", "NO_CLOUD_LINE",
           "NO_COPY", "NO_GIT", "NO_STOP_FILE", "OFF_LINE", "Off", "PROMPT", "Pulled",
           "Transcripts", "account_envs", "changed_ids", "cloud_pull", "command", "miss_of",
           "place_copies",
           "projects_root", "pull", "pull_env", "pull_locked", "purge_command", "read_record",
           "record_outcome", "remove", "remove_old", "run_due", "settle_due", "tell_stored",
           "transcripts"]
