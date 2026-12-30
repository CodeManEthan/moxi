"""The trigger gate's judge: what a cloud task's brief declares and whether it may start.

A cloud task reaches Claude's cloud as a trigger body (Claude Code's `RemoteTrigger`), a
`claude --cloud` command or `moxi cloud start --task`. This module reads them and judges
them, and does nothing else: no file, no setting, no git and no rounds are read here. What
it needs from outside comes in a `Facts`, and the stage's read through its `read_stage`
callable. `moxi_cloud.gate` gathers the facts and records what the judge decides.

**A trigger body** (`read_body`): the brief is `job_config.ccr.events[].data.message.content`,
the repositories `job_config.ccr.session_context.sources[].git_repository.url`, and the
environment `job_config.ccr.environment_id`. A body's top-level keys must be among
`BODY_KEYS`, `job_config` may hold only `ccr`, and `ccr` only `CCR_KEYS`; any other key is
one the gate doesn't know, and the call is refused.

**The brief's text** (`brief_text`), which `brief_hash` hashes: each event's message
content as text (a string as it is; a list of blocks, the `text` of each text block
joined with a newline), the events' texts joined with a newline, and every `\\r\\n` and
lone `\\r` made `\\n`. The hash is the SHA-256 of that text in UTF-8, in hex.

**A declaration** (`declaration`) is a line of its own in the brief:

- the commission line, `round <project>/<slug>   stage B<n>   flow <flow>`, names the
  build the task carries out. A line that starts with `round ` and holds ` stage ` is
  read as one, and one that doesn't parse is refused;
- `Not a build: <what the task does>` says it changes no repository.

**Data repos** are the loadout repos and each project's `memory_repo` and `sessions_repo`
(`Facts.data_repos`).
A task that attaches any other repository is a build unless its brief says `Not a build:`.

**The round half** (`Facts.round_on`) admits a build only when its brief has exactly one
commission line and no `Not a build:` line, the stage reads as an open build (`building`
or `empty`), and the repositories it attaches, less the data repos, are exactly the
stage's repo, compared as GitHub `owner/name` without case. With rounds missing
(`Facts.read_stage` None) every build is refused; a task that is no build passes.

**The setup half** (`Facts.setup_on`) refuses a trigger whose environment is not one
cloud's settings name, while that check is on (`Facts.environments`), and one whose
sources lack the loadout repo, while one is set (`Facts.loadout_repos`). It applies to a
create, and to an update or run for what it sets: the environment, the sources.

**Which `RemoteTrigger` calls pass unjudged** (`passes`): `list`, `get`, `list_runs` and
`get_run_log`; `create_webhook_trigger`; a `run` or `update` with no body; and an
`update` or `run` whose body sets only `PASS_KEYS`. Every other action is refused, and so
is a body key the gate doesn't know, on either half. A `create` is judged whole. While the
round half is on, an `update` or `run` that sets the brief, the sources or any session
field must carry both the brief and the sources. The setup half judges an `update` or
`run` only on the environment and the sources it sets.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from moxi import github

#: The guard's id, which every refusal names.
GUARD_ID = "cloud.triggers"
#: The `RemoteTrigger` actions that read and pass.
READ_ACTIONS = ("get", "get_run_log", "list", "list_runs")
#: The `RemoteTrigger` actions that fire a trigger judged when it was made, and pass.
FIRE_ACTIONS = ("create_webhook_trigger",)
#: The `RemoteTrigger` actions the gate judges by their body.
JUDGED_ACTIONS = ("create", "run", "update")
#: The body keys an `update` or `run` may set and pass unjudged.
PASS_KEYS = frozenset({"clear_mcp_connections", "cron_expression", "enabled",
                       "mcp_connections", "name", "run_once_at"})
#: Every top-level body key the gate knows.
BODY_KEYS = PASS_KEYS | {"job_config"}
#: The keys `job_config` and `job_config.ccr` may hold.
JOB_KEYS = frozenset({"ccr"})
CCR_KEYS = frozenset({"environment_id", "events", "session_context"})
#: The states of a stage that admit a build.
OPEN_STATES = ("building", "empty")
#: How a commission line is written, for refusals.
COMMISSION_FORM = "round <project>/<slug>   stage B<n>   flow <flow>"
#: The line a task that changes no repository carries.
NOT_A_BUILD = "Not a build:"
#: An environment id, as cloud's settings must give it for the setup half's check.
ENV_ID_PREFIX = "env_"

_COMMISSION = re.compile(r"round[ \t]+(?P<round>[^\s/]+/[^\s/]+)[ \t]+stage[ \t]+"
                         r"(?P<stage>B[1-9][0-9]*)[ \t]+flow[ \t]+(?P<flow>\S+)")

#: A judged call's kinds: passed by the allow list, no build, an admitted build, refused.
PASSED = "passed"
NO_BUILD = "no build"
ADMITTED = "admitted"
REFUSED = "refused"


# -- reading a body ------------------------------------------------------------------

@dataclass(frozen=True)
class Body:
    """What a trigger body sets. `keys` are its top-level keys; `brief` the brief's text,
    None when the body sets no events; `urls` the sources' URLs, None when it sets no
    sources; `environment` the environment id, None when it sets none; `session_keys`
    the `session_context` keys it sets; `unknown` each key the gate doesn't know, by its
    path; `problems` each part that is not the shape the gate reads."""

    keys: frozenset[str]
    brief: str | None = None
    urls: tuple[str, ...] | None = None
    environment: str | None = None  # noqa: MX3 -- the cloud environment's id
    session_keys: frozenset[str] = frozenset()
    unknown: tuple[str, ...] = ()
    problems: tuple[str, ...] = ()

    @property
    def sets_job(self) -> bool:
        """True when the body sets anything under `job_config`."""
        return (self.brief is not None or self.urls is not None
                or self.environment is not None or bool(self.session_keys))


def read_body(body: Mapping) -> Body:
    """What `body`, a trigger body as a mapping, sets (see the module's docs)."""
    keys = frozenset(str(key) for key in body)
    unknown = [key for key in sorted(keys) if key not in BODY_KEYS]
    problems: list[str] = []
    found: dict = {}
    job = body.get("job_config")
    if job is not None:
        if not isinstance(job, Mapping):
            problems.append("job_config is not an object")
        else:
            unknown += [f"job_config.{key}" for key in sorted(job) if key not in JOB_KEYS]
            ccr = job.get("ccr")
            if ccr is not None and not isinstance(ccr, Mapping):
                problems.append("job_config.ccr is not an object")
            elif ccr is not None:
                unknown += [f"job_config.ccr.{key}" for key in sorted(ccr)
                            if key not in CCR_KEYS]
                found.update(_read_ccr(ccr, problems))
    return Body(keys=keys, unknown=tuple(unknown), problems=tuple(problems), **found)


def _read_ccr(ccr: Mapping, problems: list[str]) -> dict:
    found: dict = {}
    if "environment_id" in ccr:
        value = ccr["environment_id"]
        if isinstance(value, str):
            found["environment"] = value
        else:
            problems.append("job_config.ccr.environment_id is not text")
    if "events" in ccr:
        text = brief_text(ccr["events"])
        if text is None:
            problems.append("job_config.ccr.events is not a list of events with text "
                            "messages")
        else:
            found["brief"] = text
    context = ccr.get("session_context")
    if context is not None:
        if not isinstance(context, Mapping):
            problems.append("job_config.ccr.session_context is not an object")
        else:
            found["session_keys"] = frozenset(str(key) for key in context)
            if "sources" in context:
                urls = source_urls(context["sources"])
                if urls is None:
                    problems.append("job_config.ccr.session_context.sources is not a "
                                    "list of git_repository sources with a url")
                else:
                    found["urls"] = urls
    return found


def brief_text(events: object) -> str | None:
    """The brief's text of a body's `events` (see the module's docs), or None when they
    are not a list of events whose messages hold text."""
    if not isinstance(events, list):
        return None
    texts = []
    for event in events:
        data = event.get("data") if isinstance(event, Mapping) else None
        message = data.get("message") if isinstance(data, Mapping) else None
        content = message.get("content") if isinstance(message, Mapping) else None
        text = _content_text(content)
        if text is None:
            return None
        texts.append(text)
    joined = "\n".join(texts)
    return joined.replace("\r\n", "\n").replace("\r", "\n")


def _content_text(content: object) -> str | None:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return None
    parts = []
    for block in content:
        if not isinstance(block, Mapping):
            return None
        if block.get("type") == "text":
            if not isinstance(block.get("text"), str):
                return None
            parts.append(block["text"])
    return "\n".join(parts)


def brief_hash(text: str) -> str:
    """The SHA-256, in hex, of a brief's text as `brief_text` gives it."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def source_urls(sources: object) -> tuple[str, ...] | None:
    """Each source's `git_repository.url`, or None when `sources` is not a list of them."""
    if not isinstance(sources, list):
        return None
    urls = []
    for source in sources:
        repo = source.get("git_repository") if isinstance(source, Mapping) else None
        url = repo.get("url") if isinstance(repo, Mapping) else None
        if not isinstance(url, str) or not url.strip():
            return None
        urls.append(url.strip())
    return tuple(urls)


def repo_of(url: str) -> str:
    """The GitHub `owner/name` a source names, or the URL as given when it names none.
    An SSH host alias is not resolved."""
    return github.repo_of_remote(url) or url


def loadout_source(repo: str) -> str:
    """The source entry that attaches `repo`, as the setup half's fix writes it."""
    return f'{{"git_repository": {{"url": "https://{github.HOST}/{repo}"}}}}'


# -- the declaration -----------------------------------------------------------------

@dataclass(frozen=True)
class Commission:
    """A brief's commission line: the round, the stage, the flow and the line."""

    round: str
    stage: str
    flow: str
    line: str


@dataclass(frozen=True)
class Declaration:
    """What a brief declares: each commission line that parses, each line that reads as
    one and doesn't, and the text of each `Not a build:` line."""

    commissions: tuple[Commission, ...] = ()
    unparsed: tuple[str, ...] = ()
    not_builds: tuple[str, ...] = ()

    @property
    def line(self) -> str | None:
        """The declaration's line as written, when the brief has exactly one."""
        lines = ([one.line for one in self.commissions] + list(self.unparsed)
                 + [f"{NOT_A_BUILD} {what}" for what in self.not_builds])
        return lines[0] if len(lines) == 1 else None


def declaration(brief: str | None) -> Declaration:
    """What `brief` declares (see the module's docs)."""
    commissions: list[Commission] = []
    unparsed: list[str] = []
    not_builds: list[str] = []
    for raw in (brief or "").splitlines():
        line = raw.strip()
        if line.startswith(NOT_A_BUILD):
            not_builds.append(line[len(NOT_A_BUILD):].strip())
            continue
        if not (line.startswith("round ") or line.startswith("round\t")):
            continue
        if " stage " not in line and "\tstage" not in line:
            continue
        found = _COMMISSION.fullmatch(line)
        if found is None:
            unparsed.append(line)
        else:
            commissions.append(Commission(found["round"], found["stage"], found["flow"],
                                          line))
    return Declaration(tuple(commissions), tuple(unparsed), tuple(not_builds))


# -- the facts and the verdict -------------------------------------------------------

#: Reads a stage, `(round, stage) -> dict`, as rounds' `stage_build` gives it; it may
#: raise, with the reason in the error.
StageReader = Callable[[str, str], Mapping]


@dataclass(frozen=True)
class Facts:
    """What the judge needs from outside.

    `round_on` and `setup_on` are the two halves' switches. `data_repos` are the data
    repos' `owner/name`. `loadout_repos` are the loadout repos a trigger may attach to
    pass the setup half's check, the module key's first; none turns that check off.
    `environments` are the environment ids a trigger may name; none turns that check off.
    `read_stage` reads a stage, None when rounds can't be loaded, with `rounds_why`
    saying why."""

    round_on: bool = False
    setup_on: bool = False
    data_repos: frozenset[str] = frozenset()
    loadout_repos: tuple[str, ...] = ()
    environments: tuple[str, ...] = ()
    read_stage: StageReader | None = None
    rounds_why: str = "rounds is not installed"

    def is_data(self, repo: str) -> bool:
        return repo.casefold() in {one.casefold() for one in self.data_repos}


@dataclass(frozen=True)
class Admission:
    """A build the round half admitted: what the admissions record holds of it."""

    brief_hash: str
    round: str
    stage: str
    flow: str
    state: str
    repo: str | None
    github: str
    lead: str | None
    repos: tuple[str, ...]


@dataclass(frozen=True)
class Verdict:
    """What the judge decided: `kind` (`PASSED`, `NO_BUILD`, `ADMITTED` or `REFUSED`),
    each reason it was refused for, the admission of an admitted build, and the brief's
    hash and the repos it attaches where it judged a brief."""

    kind: str
    reasons: tuple[str, ...] = ()
    admission: Admission | None = None
    brief_hash: str | None = None
    repos: tuple[str, ...] = ()
    declared: str | None = None

    @property
    def refused(self) -> bool:
        return self.kind == REFUSED

    def text(self) -> str:
        """The refusal the agent reads: each reason, then the fixes they name."""
        return f"refused ({GUARD_ID}): " + " ".join(self.reasons)


def _refused(*reasons: str, **found) -> Verdict:
    return Verdict(REFUSED, tuple(reasons), **found)


# -- the judge -----------------------------------------------------------------------

def passes(action: object, body: object) -> bool:
    """True when a `RemoteTrigger` call with `action` and `body` passes unjudged (see the
    module's docs). Reads nothing but its arguments."""
    if action in READ_ACTIONS or action in FIRE_ACTIONS:
        return True
    if action not in ("run", "update"):
        return False
    if body is None or (isinstance(body, Mapping) and not body):
        return True
    return isinstance(body, Mapping) and all(key in PASS_KEYS for key in body)


def judge_call(action: object, body: object, facts: Facts) -> Verdict:
    """The verdict on a `RemoteTrigger` call with `action` and `body` (see the module's
    docs)."""
    if passes(action, body):
        return Verdict(PASSED)
    if action not in JUDGED_ACTIONS:
        return _refused(
            f"the guard doesn't know the RemoteTrigger action {action!r}, so it refuses "
            f"it: it passes {', '.join(READ_ACTIONS + FIRE_ACTIONS)} and judges "
            f"{', '.join(JUDGED_ACTIONS)}.")
    if body is None:
        body = {}
    if not isinstance(body, Mapping):
        return _refused(f"this {action}'s body is not an object, so the guard can't "
                        "read it.")
    read = read_body(body)
    if read.unknown:
        return _refused(
            f"the guard doesn't know the body key{'s' if len(read.unknown) > 1 else ''} "
            f"{', '.join(read.unknown)}, so it refuses the call; send only "
            f"{', '.join(sorted(BODY_KEYS))}, with job_config.ccr holding "
            f"{', '.join(sorted(CCR_KEYS))}.")
    if read.problems:
        return _refused("the guard can't read this body: " + "; ".join(read.problems)
                        + ".")
    whole = action == "create" or read.brief is not None or read.urls is not None \
        or bool(read.session_keys - {"sources"})
    if facts.round_on and whole and action != "create" \
            and (read.brief is None or read.urls is None):
        sets = ("brief without its sources" if read.brief is not None
                else "session without its brief")
        return _refused(
            f"this {action} sets the trigger's {sets}. Send the trigger's brief "
            "(job_config.ccr.events) and its sources (job_config.ccr.session_context."
            "sources) together, with job_config.ccr.environment_id, so the brief is "
            "judged against the repositories it will run with and RemoteTrigger can "
            "accept the job_config.")
    found = Verdict(PASSED)
    if whole and facts.round_on:
        found = judge_brief(read.brief, read.urls or (), facts)
    reasons = list(found.reasons)
    if facts.setup_on:
        reasons += setup_reasons(read, facts, create=action == "create")
    if reasons:
        return Verdict(REFUSED, tuple(reasons), brief_hash=found.brief_hash,
                       repos=found.repos, declared=found.declared)
    return found


def setup_reasons(read: Body, facts: Facts, *, create: bool) -> list[str]:
    """The setup half's reasons for a body: its environment, when it sets one (a create
    always), and its sources, when it sets them (a create always)."""
    out = []
    if facts.environments and (create or read.environment is not None):
        if read.environment not in facts.environments:
            named = (f"is {read.environment}" if read.environment
                     else "is not set")
            out.append(
                f"its environment {named}, which cloud's settings don't name; set "
                f"job_config.ccr.environment_id to {' or '.join(facts.environments)}.")
    if facts.loadout_repos and (create or read.urls is not None):
        attached = {repo_of(url).casefold() for url in read.urls or ()}
        if not attached & {one.casefold() for one in facts.loadout_repos}:
            out.append(
                "its sources lack the loadout repo, so the session gets no skills or "
                "global instructions; add "
                f"{loadout_source(facts.loadout_repos[0])} to "
                "job_config.ccr.session_context.sources.")
    return out


def judge_start(task: str | None, repos: Iterable[str], facts: Facts) -> Verdict:
    """The round half's verdict on a cloud session started with `task` and the repos
    `repos` (each `owner/name`, or a URL), as `claude --cloud` and `moxi cloud start`
    start one. With the round half off it passes."""
    if not facts.round_on:
        return Verdict(PASSED)
    return judge_brief(task or "", tuple(repos), facts)


def judge_brief(brief: str | None, urls: Iterable[str], facts: Facts) -> Verdict:
    """The round half's verdict on a brief and the sources it runs with."""
    text = brief or ""
    hashed = brief_hash(text)
    repos = tuple(dict.fromkeys(repo_of(url) for url in urls))
    builds = tuple(repo for repo in repos if not facts.is_data(repo))
    said = declaration(text)
    found = {"brief_hash": hashed, "repos": repos, "declared": said.line}
    lines = len(said.commissions) + len(said.unparsed)
    if lines and said.not_builds:
        return _refused(
            "its brief has both a commission line and a `Not a build:` line; keep the "
            "one that is true.", **found)
    if len(said.not_builds) > 1:
        return _refused(f"its brief has {len(said.not_builds)} `Not a build:` lines; keep "
                        "one.", **found)
    if lines > 1:
        return _refused(
            f"its brief has {lines} commission lines; a cloud build carries out one "
            "stage, so keep the one it builds.", **found)
    if said.unparsed:
        return _refused(
            f"the line `{said.unparsed[0]}` reads as a commission line and doesn't parse; "
            f"write it as `{COMMISSION_FORM}`.", **found)
    if said.not_builds:
        if not said.not_builds[0]:
            return _refused("its `Not a build:` line says nothing; say what the task does "
                            "after it.", **found)
        return Verdict(NO_BUILD, **found)
    if not said.commissions:
        if not builds:
            return Verdict(NO_BUILD, **found)
        return _refused(no_line_reason(builds), **found)
    return _judge_stage(said.commissions[0], builds, facts, found)


def no_line_reason(builds: tuple[str, ...]) -> str:
    """The reason for a build whose brief names no commissioned build."""
    return (
        f"this cloud task attaches {', '.join(builds)} and its brief names no "
        "commissioned build. A cloud build starts only from a commissioned build of a "
        "round, as seat and queue builds do. Open a round for this work, get its design "
        "verified, commission the stage, and start the brief with the first line of the "
        f"commission block `moxi rounds commission` prints, `{COMMISSION_FORM}`. The "
        "stage's lead is told of every cloud build admitted on its stage. If this task "
        f"changes no repository, put `{NOT_A_BUILD} <what it does>` on a line instead; "
        "the operator sees every such task.")


def _judge_stage(said: Commission, builds: tuple[str, ...], facts: Facts,
                 found: dict) -> Verdict:
    named = f"{said.round} {said.stage}"
    if facts.read_stage is None:
        return _refused(
            f"its brief names the build {named}, and {facts.rounds_why}, so no build "
            "can be admitted. Install rounds, or turn the round half off with `moxi "
            "config set cloud triggers_guard.round false`.", **found)
    try:
        stage = facts.read_stage(said.round, said.stage)
    except Exception as exc:  # noqa: BLE001 - any failure to read is the refusal's reason
        why = getattr(exc, "reason", None) or f"{type(exc).__name__}: {exc}"
        return _refused(f"rounds could not read {named}: {why}.", **found)
    state = stage.get("state")
    if state not in OPEN_STATES:
        why = stage.get("why")
        return _refused(
            f"{named} is {state}" + (f" ({why})" if why else "") + "; a cloud build "
            "starts only from a stage with an open build. Commission the stage, or "
            "name the stage whose build this is.", **found)
    origin = stage.get("origin")
    stage_repo = github.repo_of_remote(origin) if isinstance(origin, str) else None
    if stage_repo is None:
        why = (f"its origin {origin} names no GitHub repo (an SSH host alias is not "
               "resolved)" if origin else stage.get("origin_why") or "it has no origin")
        return _refused(
            f"{named} builds in {stage.get('repo')}, and {why}, so the guard can't match "
            "it to the repositories this task attaches. Give that repo an origin of the "
            f"form https://{github.HOST}/<owner>/<name> or git@{github.HOST}:<owner>/<name>.",
            **found)
    if {repo.casefold() for repo in builds} != {stage_repo.casefold()}:
        attached = ", ".join(builds) if builds else "no repository but data repos"
        return _refused(
            f"{named} builds in {stage_repo}, and this task attaches {attached}; attach "
            "exactly the stage's repo, besides the data repos.", **found)
    return Verdict(ADMITTED, admission=Admission(
        brief_hash=found["brief_hash"], round=said.round, stage=said.stage,
        flow=said.flow, state=state, repo=stage.get("repo"), github=stage_repo,
        lead=stage.get("lead"), repos=found["repos"]), **found)


__all__ = ["ADMITTED", "Admission", "BODY_KEYS", "Body", "CCR_KEYS", "COMMISSION_FORM",
           "Commission", "Declaration", "ENV_ID_PREFIX", "FIRE_ACTIONS", "Facts",
           "GUARD_ID", "JOB_KEYS", "JUDGED_ACTIONS", "NOT_A_BUILD", "NO_BUILD",
           "OPEN_STATES", "PASSED", "PASS_KEYS", "READ_ACTIONS", "REFUSED", "StageReader",
           "Verdict", "brief_hash", "brief_text", "declaration", "judge_brief",
           "judge_call", "judge_start", "loadout_source", "no_line_reason", "passes",
           "read_body", "repo_of", "setup_reasons", "source_urls"]
