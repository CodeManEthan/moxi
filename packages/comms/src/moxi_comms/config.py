"""comms' settings: one config file, CONFIG/comms/config.toml, read through moxi.config.

Every key is declared in `settings.toml` beside this file, with its type, default, one
line of doc and, for a few, the one variable that overrides it for one process:

    backend = "local"                       # or "mock"         MOXI_COMMS_BACKEND
    block = false                           # read at each use

    [local]
    record      = "/var/lib/.../comms.db"   # empty: STATE/comms/comms.db
    retain_days = 90                        # 0 disables the trim

    [threads]
    reply_cap = 8                           # an open thread's default reply cap

    [credentials]
    chain = ["env", "keychain", "store"]    # the credential chain, in order
    keychain_home = ""                        # a moved home allowed to use keychain
    store = "~/.../tokens"                  # empty: STATE/comms/tokens
    roles = ["calendar"]                    # role holders this box adds

    [policy]
    cache_callers = ["operator"]            # the identities `moxi comms cache` answers
    labels = { "notifier@proj" = "the notifier, which only sends" }
    queue_owner = "ops"                     # owns queue notices; empty sends no copy
    heads_up_to = "watcher"                 # gets a cold lead's heads-up; empty: the
                                            # queue owner
    directors = ["fleet-lead"]              # direct every session that doesn't opt out

    [provision]
    operator = "operator"                   # the human's identity name

    [cache]
    required = false                        # true: the daemon refuses to start
                                            # without the cache module

    [asks]
    person_answers = "require"              # or "off": a message to a person that
                                            # wants an answer names its questions

    [mcp]
    enabled = true                          # serve comms' tools over MCP
    port    = 8450                          # on 127.0.0.1, always

    [connector]                             # comms' tools in the Claude apps
    identity       = "claude-app"           # the name they send and receive as
    identities     = []                     # more names they act for
    wait_default_s = 45                     # send_and_wait's wait, in seconds
    wait_max_s     = 90                     # the longest wait a call may ask for
    ring_chat      = true                   # ring the chat's recorded address
    ring_text      = true                   # a ring carries the mail's text
    claude         = ""                     # the claude command; empty: claude on PATH
    ring_alert_to  = []                     # also told when the chat can't be woken
    steer_words    = true                   # the user's words go into a running turn

    [words]
    from = ["assistant"]                    # names, besides the connector's, whose
                                            # messages carry the operator's words

    [codex.agents."planner@proj-a"]         # the Codex roster (adapters/codex_roster)
    [opencode.agents."planner@proj-a"]      # the OpenCode roster

`check_text(text)` is the same whole read over one config text alone, with no path, no
environment and no cache, and it runs the roster parsers' row checks too; it is the
announcement's `CONFIG_CHECK`, which `moxi config set`, `unset` and `check` run before they
write or pass a file.

`load(env=None)` returns a `CommsConfig`: the typed tables comms reads, with the
rosters' `codex` and `opencode` tables as raw dicts for their own parsers. A test points
`MOXI_COMMS_CONFIG_HOME` (or `MOXI_COMMS_HOME`) at a directory of its own.

Everything here is a public id. The file is REFUSED if it carries anything that looks
like a token: a config file is exactly the place a token would go if nobody stopped it,
so this module stops it out loud rather than trusting discipline.
"""

from __future__ import annotations

import os
import re
import threading
import tomllib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from moxi import config as _moxi_config
from moxi.paths import Layout

from .release import MODULE

_TOKENISH = ("token", "secret_value", "password", "webhook_url")

#: The schema's resource, in this package (the announcement's `SETTINGS`).
SETTINGS = "settings.toml"

#: comms' own role holders, which `[credentials] roles` may not name again.
BUILTIN_ROLES = ("reader", "daemon", "provisioner", "operator")


class ConfigError(_moxi_config.ConfigError):
    """A config file that cannot be read: names the file, the key and the fix.

    Raised with moxi.config's four parts (`file, key, problem, fix`), or with one
    message, as the roster parsers raise it.
    """

    def __init__(self, *args):
        if len(args) == 4:
            super().__init__(*args)
        else:
            Exception.__init__(self, *args)
            self.file = self.key = None
            self.problem = str(args[0]) if args else ""
            self.fix = ""


@lru_cache(maxsize=1)
def schema() -> _moxi_config.Schema:
    """The declared keys, read once from the package's `settings.toml`."""
    return _moxi_config.Schema.from_resource(__package__, SETTINGS)


def _default(key: str):
    return schema().keys[key].default


#: The local record's retention, owned by the schema: the record's default reads it.
LOCAL_RETAIN_DAYS = _default("local.retain_days")


@dataclass
class LocalConfig:
    """`[local]`. An empty `record` means `paths.comms_db()`."""

    record: str = ""
    retain_days: int = LOCAL_RETAIN_DAYS


@dataclass
class ThreadsConfig:
    """`[threads]`: the default reply cap of a thread whose root states `[open]`, for a
    thread whose opener set none. A whole number, 1 or more."""

    reply_cap: int = _default("threads.reply_cap")


@dataclass
class CredentialsConfig:
    """`[credentials]`: which steps the credential chain has, which moved home may use
    the keychain, where the token store is, and the role holders this box adds."""

    chain: tuple = tuple(_default("credentials.chain"))
    keychain_home: str = ""
    store: str = ""
    roles: tuple = ()


@dataclass
class PolicyConfig:
    """`[policy]`: the identities `moxi comms cache` answers, each send-only
    identity's refusal words, by qualified name, the queue notice owner, the name a
    teller's heads-up goes to (`heads_up_to`, empty for the queue owner), and the policy
    directors: the names that direct every comms session on this box that doesn't opt
    out, qualified as `--director` is (`directors.declare`)."""

    cache_callers: tuple = tuple(_default("policy.cache_callers"))
    labels: dict = field(default_factory=dict)
    queue_owner: str = _default("policy.queue_owner")
    heads_up_to: str = _default("policy.heads_up_to")
    directors: tuple = tuple(_default("policy.directors"))


@dataclass
class ProvisionConfig:
    """`[provision]`: what a first start makes in an empty directory."""

    operator: str = _default("provision.operator")


#: The units a duration takes, in seconds: `30m`, `6h`, `3d`.
DURATION_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
#: The duration that means no expiry.
NEVER = "never"


def parse_duration(text) -> int | None:
    """A duration as `--expires` and `[delivery] expiry` spell it, in seconds: a whole
    number, 1 or more, followed by s, m, h or d. `never` is None: no expiry. Anything
    else raises ValueError."""
    raw = str(text).strip().lower()
    if raw == NEVER:
        return None
    number, unit = raw[:-1], raw[-1:]
    if unit not in DURATION_UNITS or not number.isdigit() or int(number) < 1:
        raise ValueError(f"{text!r} is not a duration: write a whole number with s, m, h "
                         "or d (30m, 6h, 3d), or never")
    return int(number) * DURATION_UNITS[unit]


@dataclass
class DeliveryConfig:
    """`[delivery]`: the expiry a send writes when it names none (`--expires`). Kept as
    typed, so `expiry_seconds` is its meaning: seconds, or None for never."""

    expiry: str = _default("delivery.expiry")

    @property
    def expiry_seconds(self) -> int | None:
        return parse_duration(self.expiry)


@dataclass
class AsksConfig:
    """`[asks]`: whether a message to a person that wants an answer must name its
    questions while a module records them (`asks.py`): `require` or `off`."""

    person_answers: str = _default("asks.person_answers")


@dataclass
class CacheConfig:
    """`[cache]`: whether the daemon refuses to start when the cache module is not
    present, so the cold-send hold cannot switch off without a word."""

    required: bool = _default("cache.required")


@dataclass
class McpConfig:
    """`[mcp]`: whether the daemon serves comms' tools over MCP, and on which loopback
    port. The address is always 127.0.0.1; it is not a setting."""

    enabled: bool = _default("mcp.enabled")
    port: int = _default("mcp.port")


#: The longest `[connector] wait_max_s` may be, in seconds: Cloudflare ends an origin's
#: answer at 100 s, and a JSON reply sends nothing until the wait is over.
CONNECTOR_WAIT_CEILING = 99
#: How an account id is written in the core's accounts list (`moxi.accounts`).
ACCOUNT_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


#: A `[connector] identities` entry's shape: a Moxi identifier, as interface 4 of the
#: connector spells it, so a name can be reached by an identifier and used as a file name.
IDENTIFIER_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?")
#: How many more names `[connector] identities` may list, besides `identity`.
IDENTITIES_MAX = 7
#: The names a chat app's sign-in acts as when its code names no identity, one per
#: callback list that admits it (the connector's `callbacks.<app>`, and `other` for
#: `redirect_uris`). comms acts for each beside its configured names.
APP_NAMES = (
    "chatgpt-app",
    "gemini-app",
    "grok-app",
    "other-app",
)


@dataclass
class ConnectorConfig:
    """`[connector]`: what comms' tools in the Claude apps send and receive as, how long
    `send_and_wait` waits, how mail rings the chat (`ring_chat`, `ring_text`, the
    `claude` command and the Claude `account` it runs as), who besides the queue
    owner is told when rings can't wake it (`ring_alert_to`, read at each alert), and
    whether a `send` that carries the operator's words goes into the recipient's running
    turn (`steer_words`, read at each send). The rest is read by comms' provider when
    the connector starts it."""

    identity: str = _default("connector.identity")
    identities: tuple = ()
    #: The app names (`APP_NAMES`) that pass `identities`' checks, and each one left
    #: out with why, as `(name, why)`.
    app_names: tuple = APP_NAMES
    left_out: tuple = ()
    wait_default_s: int = _default("connector.wait_default_s")
    wait_max_s: int = _default("connector.wait_max_s")
    ring_chat: bool = _default("connector.ring_chat")
    ring_text: bool = _default("connector.ring_text")
    claude: str = _default("connector.claude")
    account: str = _default("connector.account")
    ring_alert_to: tuple = tuple(_default("connector.ring_alert_to"))
    steer_words: bool = _default("connector.steer_words")

    @property
    def names(self) -> tuple:
        """Every name the connector acts for, in order: `identity`, then `identities`."""
        return (self.identity, *self.identities)

    @property
    def name_set(self) -> tuple:
        """Every name comms acts for, in order: `names`, then each app name that isn't
        one of them. The one set the provider, `ring_chat`, the send's chat names
        and the names held for the connector (`name_holders`) read; the first is the name
        whose address file is `chat-address.json`."""
        return (*self.names, *(name for name in self.app_names if name not in self.names))


@dataclass
class WordsConfig:
    """`[words]`: the names, besides the connector's names, whose messages may carry
    the operator's words (`from`), qualified as `--director` is. A name counts only for a
    message it sent while bound as a standing identity (`api.operator_words`)."""

    senders: tuple = tuple(_default("words.from"))


@dataclass
class ReplayConfig:
    """`[replay]`: comms 0.2's catch-up bound, read only by the move of its files."""

    messages: int = _default("replay.messages")
    hours: int = _default("replay.hours")


@dataclass
class ArchiveConfig:
    """`[archive]`: an older comms' record and identities files, read in place
    (`archive.py`). An empty path names none."""

    record: str = ""
    identities: str = ""


@dataclass
class CommsConfig:
    backend: str = _default("backend")
    local: LocalConfig = field(default_factory=LocalConfig)
    threads: ThreadsConfig = field(default_factory=ThreadsConfig)
    credentials: CredentialsConfig = field(default_factory=CredentialsConfig)
    policy: PolicyConfig = field(default_factory=PolicyConfig)
    provision: ProvisionConfig = field(default_factory=ProvisionConfig)
    cache: CacheConfig = field(default_factory=CacheConfig)
    asks: AsksConfig = field(default_factory=AsksConfig)
    delivery: DeliveryConfig = field(default_factory=DeliveryConfig)
    replay: ReplayConfig = field(default_factory=ReplayConfig)
    archive: ArchiveConfig = field(default_factory=ArchiveConfig)
    mcp: McpConfig = field(default_factory=McpConfig)
    connector: ConnectorConfig = field(default_factory=ConnectorConfig)
    words: WordsConfig = field(default_factory=WordsConfig)
    block: bool = _default("block")
    #: The rosters' tables, raw: `{"defaults": {...}, "agents": {...}}`.
    codex: dict = field(default_factory=dict)
    opencode: dict = field(default_factory=dict)
    #: The file's path when it exists, else "defaults".
    source: str = "defaults"
    #: Where each key's value came from: `default`, `file` or `env` (moxi.config).
    sources: dict = field(default_factory=dict)



def config_path(env=None) -> Path:
    """CONFIG/comms/config.toml, under the roots `env` (else the process) names."""
    return Layout(MODULE).config_file(env if env is not None else os.environ)


def _stamp(path: Path) -> tuple | None:
    try:
        st = path.stat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        return ("error", str(exc))
    return (st.st_size, st.st_mtime_ns, st.st_ino)


#: The secrets check's last answer per file, keyed by the file's stamp, so a key read at
#: each use (`block`) parses the TOML again only when the file changed.
_checked: dict[Path, tuple[tuple, ConfigError | None]] = {}
_checked_lock = threading.Lock()


def _check_file(path: Path) -> None:
    """Refuse a file that is not TOML or that holds a token-shaped key."""
    stamp = _stamp(path)
    if stamp is None:
        return
    with _checked_lock:
        hit = _checked.get(path)
    if hit is not None and hit[0] == stamp:
        error = hit[1]
    else:
        error = None
        try:
            refuse_secrets(path, tomllib.loads(path.read_text()))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            error = ConfigError(path, None, f"is not readable TOML ({exc})",
                                "correct the file's TOML syntax")
        except ConfigError as exc:
            error = exc
        with _checked_lock:
            _checked[path] = (stamp, error)
    if error is not None:
        raise error


def load(env=None) -> CommsConfig:
    """The file, then each key's declared `env` override. A missing file is every
    default; a bad one raises `ConfigError` naming the file, the key and the fix.

    A one-shot reader (a verb, an adapter at start) calls this. A process that runs all
    day reads through `Config`, which keeps the last good settings."""
    config_env = env if env is not None else os.environ
    return _read(config_path(config_env), config_env)


def _read(path: Path, env) -> CommsConfig:
    """Read the comms config file `path` with every check: the token refusal, the
    schema's and comms' own."""
    _check_file(path)
    try:
        settings = _moxi_config.load(MODULE, schema(), env=env, path=path)
    except ConfigError:
        raise
    except _moxi_config.ConfigError as exc:
        raise ConfigError(exc.file, exc.key, exc.problem, exc.fix) from None
    return _typed(settings, path)


def check_text(text: str) -> None:
    """comms' whole read over config text `text` alone: the token refusal, the schema's
    checks and comms' own, as `load` makes them, then the codex and opencode roster
    parsers' checks of their rows, as a wrapper makes them, but with no path, no
    environment and no cache: nothing is read but the text (a path's `~` still expands to
    the user's home, as `moxi.config.check_text` expands it), and nothing is logged.
    Raises `ConfigError`, naming no file."""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(None, None, f"is not readable TOML ({exc})",
                          "correct the file's TOML syntax") from None
    refuse_secrets(None, raw)
    try:
        settings = _moxi_config.check_text(MODULE, schema(), text)
    except ConfigError:
        raise
    except _moxi_config.ConfigError as exc:
        raise ConfigError(exc.file, exc.key, exc.problem, exc.fix) from None
    _check_rosters(_typed(settings, None))


#: The source the roster parsers' refusals name when they check a config text.
_TEXT = "the config text"


def _check_rosters(typed: CommsConfig) -> None:
    """The roster parsers over the text's `[codex]` and `[opencode]` tables, each refusal
    raised as a `ConfigError` naming no file. They check the rows only: no default path is
    built from the environment, and a row's warning (codex's `network_access = false`) is
    left for a launch to log."""
    from .adapters import codex_roster, opencode_roster

    try:
        codex_roster.from_table(typed.codex, _TEXT, check=True)
        opencode_roster.from_table(typed.opencode, _TEXT, check=True)
    except ConfigError as exc:
        if exc.file is not None or exc.key is not None:
            raise
        raise ConfigError(None, None, exc.problem.removeprefix(f"{_TEXT}: "),
                          "correct the roster table or row it names") from None


class Config(_moxi_config.Config):
    """The reader a long-running comms process keeps (the daemon): moxi.config's
    `Config` over comms' whole read, so the token refusal and comms' own range checks
    hold at use as at start.

    `start()` reads the file once, and a `ConfigError` there refuses the start.
    `current()` reads it again at each use (moxi.config re-parses only a changed file);
    while the file is in error it returns the last good settings and reports the error
    once per change of the file.
    """

    def __init__(self, *, env=None, report=None):
        super().__init__(MODULE, schema(), env=env, report=report)

    def start(self) -> CommsConfig:
        settings = load(self._env)
        with self._lock:
            self._good = settings
            self._reported = None
        return settings

    def current(self) -> CommsConfig:
        with self._lock:
            if self._good is None:
                raise RuntimeError("Config.current() before start()")
            try:
                self._good = load(self._env)
                self._reported = None
            except _moxi_config.ConfigError as exc:
                stamp = _stamp(config_path(self._env if self._env is not None
                                           else os.environ))
                if stamp != self._reported:
                    self._reported = stamp
                    self._report(exc)
            return self._good

    def use(self, key: str):
        """One table or key of the settings now, by attribute name (`block`, `delivery`)."""
        return getattr(self.current(), key)


def load_file(path, env=None) -> CommsConfig:
    """A comms config file named on a command line (`moxi-comms-codex --config PATH`),
    read whole in place of the box's: the same schema, the same token refusal, the same
    checks, and every error names `path`. Nothing else in the process reads it; the
    caller takes the table it named the file for (a wrapper, its roster)."""
    path = Path(os.path.expanduser(str(path)))
    if not path.is_absolute():
        path = Path.cwd() / path
    if not path.is_file():
        raise ConfigError(path, None, "is not a file",
                          "name a comms config file (the format of config.toml)")
    cfg = _read(path, env if env is not None else os.environ)
    cfg.source = str(path)
    return cfg


def _typed(settings, path: Path | None) -> CommsConfig:
    v = settings.values

    def bad(key: str, problem: str, fix: str) -> ConfigError:
        source = settings.source(key)
        where = (f"environment variable {schema().keys[key].env}" if source == "env"
                 else path)
        return ConfigError(where, key, problem, fix)

    record = v["local.record"]
    if v["threads.reply_cap"] < 1:
        raise bad("threads.reply_cap", f"is {v['threads.reply_cap']}",
                  "set it to a whole number of replies, 1 or more")
    if v["local.retain_days"] < 0:
        raise bad("local.retain_days", f"is {v['local.retain_days']}",
                  "set it to a whole number of days, or 0 to keep every message")
    try:
        parse_duration(v["delivery.expiry"])
    except ValueError:
        raise bad("delivery.expiry", f"is {v['delivery.expiry']!r}",
                  "set it to a whole number with s, m, h or d (30m, 6h, 3d), or never") \
            from None
    if v["replay.messages"] < 1:
        raise bad("replay.messages", f"is {v['replay.messages']}", "set it to 1 or more")
    if v["replay.hours"] < 0:
        raise bad("replay.hours", f"is {v['replay.hours']}", "set it to 0 or more hours")
    if not 1 <= v["mcp.port"] <= 65535:
        raise bad("mcp.port", f"is {v['mcp.port']}", "set it to a port from 1 to 65535")
    operator = v["provision.operator"].strip()
    if not operator:
        raise bad("provision.operator", "is empty", "name the human's identity")
    connector = _connector(bad, v, operator)

    return CommsConfig(
        backend=v["backend"],
        local=LocalConfig(record=str(record) if record is not None else "",
                          retain_days=v["local.retain_days"]),
        threads=ThreadsConfig(reply_cap=v["threads.reply_cap"]),
        credentials=CredentialsConfig(chain=_chain(bad, v["credentials.chain"]),
                              keychain_home=str(v["credentials.keychain_home"] or ""),
                              store=str(v["credentials.store"] or ""),
                              roles=_roles(bad, v["credentials.roles"])),
        policy=PolicyConfig(cache_callers=_names(bad, "policy.cache_callers",
                                                 v["policy.cache_callers"]),
                            labels=_labels(bad, v["policy.labels"]),
                            queue_owner=_queue_owner(bad, v["policy.queue_owner"]),
                            heads_up_to=_one_name(bad, "policy.heads_up_to",
                                                  v["policy.heads_up_to"]),
                            directors=_policy_directors(bad, v["policy.directors"])),
        provision=ProvisionConfig(operator=operator),
        cache=CacheConfig(required=v["cache.required"]),
        asks=AsksConfig(person_answers=v["asks.person_answers"]),
        delivery=DeliveryConfig(expiry=str(v["delivery.expiry"]).strip().lower()),
        replay=ReplayConfig(messages=v["replay.messages"], hours=v["replay.hours"]),
        archive=ArchiveConfig(record=str(v["archive.record"] or ""),
                              identities=str(v["archive.identities"] or "")),
        mcp=McpConfig(enabled=v["mcp.enabled"], port=v["mcp.port"]),
        connector=connector,
        words=WordsConfig(senders=_declared(bad, "words.from", v["words.from"])),
        block=v["block"],
        codex=_roster(bad, "codex", v),
        opencode=_roster(bad, "opencode", v),
        source=str(path) if path is not None and path.exists() else "defaults",
        sources=dict(settings.sources),
    )


def _connector(bad, v, operator: str) -> ConnectorConfig:
    """`[connector]`, checked: the identity is a plain global name that is neither the
    operator's nor an agent-N, the waits are whole seconds with the default inside the
    cap and the cap under `CONNECTOR_WAIT_CEILING`, and the account is empty or written
    as an account id is. Whether the core lists that account is the ring's check
    (`ring.ring_env`), made each time it reads the core's list."""
    from .scoping import NAME_RE, is_auto_name

    identity = str(v["connector.identity"]).strip()
    if not NAME_RE.match(identity) or is_auto_name(identity):
        raise bad("connector.identity", f"is {identity!r}",
                  "name a global comms name: letters, digits, dots, dashes and "
                  "underscores, with no @scope, and not agent-N")
    if identity == operator:
        raise bad("connector.identity", f"is {identity!r}, the operator's own name",
                  "name an identity of the tools' own; they never send as the operator")
    identities = _identities(bad, v["connector.identities"], identity, operator)
    if identities and not IDENTIFIER_RE.fullmatch(identity):
        raise bad("connector.identity", f"is {identity!r}, which no identifier can name",
                  "name it as a Moxi identifier (lowercase letters, digits and "
                  "dashes), so every listed name can be reached by an identifier")
    wait_max, wait_default = v["connector.wait_max_s"], v["connector.wait_default_s"]
    if not 1 <= wait_max <= CONNECTOR_WAIT_CEILING:
        raise bad("connector.wait_max_s", f"is {wait_max}",
                  f"set it to a whole number of seconds from 1 to "
                  f"{CONNECTOR_WAIT_CEILING}")
    if not 1 <= wait_default <= wait_max:
        raise bad("connector.wait_default_s", f"is {wait_default}",
                  f"set it to a whole number of seconds from 1 to wait_max_s ({wait_max})")
    account = str(v["connector.account"] or "").strip()
    if account and not ACCOUNT_ID_RE.fullmatch(account):
        raise bad("connector.account", f"is {account!r}",
                  "name a Claude account by its id in the core's accounts list (letters, "
                  "digits, _ or -), or leave it empty for the default")
    app_names, left_out = _app_names(operator)
    return ConnectorConfig(identity=identity, identities=identities,
                           app_names=app_names, left_out=left_out,
                           wait_default_s=wait_default,
                           wait_max_s=wait_max, ring_chat=bool(v["connector.ring_chat"]),
                           ring_text=bool(v["connector.ring_text"]),
                           claude=str(v["connector.claude"] or "").strip(),
                           account=account,
                           ring_alert_to=_declared(bad, "connector.ring_alert_to",
                                                   v["connector.ring_alert_to"]),
                           steer_words=bool(v["connector.steer_words"]))


def _identities(bad, value, identity: str, operator: str) -> tuple:
    """`[connector] identities`, checked: each entry a global name that is also a Moxi
    identifier, a portable file name (`moxi.names.portable_fault`, which refuses
    Windows' device names), not the operator's, not an `agent-N`, not `identity` and
    not repeated, at most `IDENTITIES_MAX` of them."""
    from moxi.names import portable_fault

    from .scoping import is_auto_name

    if len(value) > IDENTITIES_MAX:
        raise bad("connector.identities", f"lists {len(value)} names",
                  f"list at most {IDENTITIES_MAX} names besides connector.identity")
    names = []
    for item in value:
        if not isinstance(item, str) or not IDENTIFIER_RE.fullmatch(item.strip()):
            raise bad("connector.identities", f"holds {item!r}, which is not a Moxi "
                      "identifier", "name each as a Moxi identifier (lowercase letters, "
                      "digits and dashes), the name a chat passes to startup")
        name = item.strip()
        fault = portable_fault(name)
        if fault is not None:
            raise bad("connector.identities", f"holds {name!r}: {fault}",
                      "name another; each listed name is also a file name on every "
                      "system")
        if is_auto_name(name):
            raise bad("connector.identities", f"holds {name!r}, an agent-N name",
                      "name a standing global name, not agent-N")
        if name == operator:
            raise bad("connector.identities", f"holds {name!r}, the operator's own name",
                      "name an identity of the tools' own; they never send as the operator")
        if name == identity:
            raise bad("connector.identities", f"holds {name!r}, which is connector.identity",
                      "remove it; connector.identity already names it")
        if name in names:
            raise bad("connector.identities", f"holds {name!r} twice",
                      "list each name once")
        names.append(name)
    return tuple(names)


def _app_names(operator: str) -> tuple:
    """`(names, left_out)`: the app names that pass `identities`' checks of an entry,
    and each other one with why. An app name may be `identity`, or listed in
    `identities`: it is then that one name."""
    from moxi.names import portable_fault

    from .scoping import is_auto_name

    names, left_out = [], []
    for name in APP_NAMES:
        fault = portable_fault(name)
        if fault is None and not IDENTIFIER_RE.fullmatch(name):
            fault = "it is not a Moxi identifier"
        if fault is None and is_auto_name(name):
            fault = "it is an agent-N name"
        if fault is None and name == operator:
            fault = "it is the operator's own name"
        if fault is None:
            names.append(name)
        else:
            left_out.append((name, fault))
    return tuple(names), tuple(left_out)


def _chain(bad, chain) -> tuple:
    """`[credentials] chain`, validated HERE: a name outside the steps is refused at config
    load, so a typo fails the box's first read of its own config and not the first send
    of the day."""
    from .secrets import STEPS

    names = []
    for name in chain:
        text = str(name).strip()
        if text not in STEPS:
            raise bad("credentials.chain", f"names {text!r}, which is not a resolver",
                      f"use the steps {', '.join(STEPS)}")
        names.append(text)
    if not names:
        raise bad("credentials.chain", "is empty, so nothing on this box could resolve a "
                  "credential", f"name at least one of {', '.join(STEPS)}, or remove "
                  "the key for the default")
    return tuple(names)


def _names(bad, key: str, value) -> tuple:
    names = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise bad(key, f"holds {item!r}", 'list qualified names, e.g. ["name@scope"]')
        names.append(item.strip())
    return tuple(names)


def _policy_directors(bad, value) -> tuple:
    """`[policy] directors`, as `_declared` qualifies them."""
    return _declared(bad, "policy.directors", value)


def _declared(bad, key: str, value) -> tuple:
    """The names `key` lists, each qualified once, as `--director` qualifies it (a bare
    name is the global identity, `name@global` is bare), de-duplicated in order."""
    from .directors import BadDirector, declare

    try:
        return tuple(declare(value))
    except BadDirector as exc:
        raise bad(key, f"holds a bad name: {exc}",
                  "write each as name or name@scope (letters, digits, dots, dashes, "
                  "underscores), or remove it") from None


def _queue_owner(bad, value) -> str:
    """`[policy] queue_owner`: empty, or one name qualified as a director is."""
    return _one_name(bad, "policy.queue_owner", value)


def _one_name(bad, key: str, value) -> str:
    """A `[policy]` key holding one name: empty, or the name qualified as a director
    is."""
    from .directors import BadDirector, declare

    text = str(value).strip()
    if not text:
        return ""
    try:
        return declare([text])[0]
    except (BadDirector, IndexError) as exc:
        raise bad(key, f"holds a bad name: {exc}",
                  "write one name or name@scope (letters, digits, dots, dashes and "
                  "underscores), or leave it empty") from None


def _roles(bad, value) -> tuple:
    """`[credentials] roles`: each a token-store name of its own, and none of comms' own."""
    from .tokens import COMPONENT_RE

    roles = []
    for item in _names(bad, "credentials.roles", value):
        if item in (".", "..") or not COMPONENT_RE.match(item):
            raise bad("credentials.roles", f"holds {item!r}, which is not a token-store "
                      "name", "use letters, digits, dot, dash and underscore")
        if item in BUILTIN_ROLES:
            raise bad("credentials.roles", f"holds {item!r}, one of comms' own roles",
                      "remove it; comms knows it already")
        roles.append(item)
    return tuple(roles)


def _labels(bad, value) -> dict:
    labels = {}
    for name, words in value.items():
        if not isinstance(words, str) or not words.strip():
            raise bad("policy.labels", f"maps {name!r} to {words!r}",
                      "map each qualified name to the words its refusal uses")
        labels[str(name)] = words.strip()
    return labels


def _roster(bad, table: str, v) -> dict:
    out = {}
    for part in ("defaults", "agents"):
        value = v[f"{table}.{part}"]
        if part == "agents":
            for name, row in value.items():
                if not isinstance(row, dict):
                    raise bad(f"{table}.agents", f"holds {name!r} as a value",
                              f'write it as [{table}.agents."{name}"] with its keys')
        out[part] = value
    return out


#: The table `[credentials]` was called before it was named for what it holds.
OLD_CREDENTIALS_TABLE = "secrets"


def refuse_secrets(path: Path | None, raw: dict) -> None:
    """The refusal every comms config table shares: a token-shaped key is a hard stop.
    The table's old name, `[secrets]`, is refused too, naming the new one."""
    if isinstance(raw.get(OLD_CREDENTIALS_TABLE), dict):
        raise ConfigError(path, OLD_CREDENTIALS_TABLE, "is the old name of the "
                          "credential chain's table", "rename the table [credentials]; "
                          "its keys are the same")
    def walk(node, trail):
        if isinstance(node, dict):
            for k, v in node.items():
                if any(t in k.lower() for t in _TOKENISH):
                    raise ConfigError(
                        path, ".".join(trail + [k]), "looks like a secret",
                        "remove it: the config file holds non-secret ids only, and "
                        "tokens live in the token store")
                walk(v, trail + [k])
    walk(raw, [])


__all__ = ["Config", "ConfigError", "LocalConfig", "ThreadsConfig", "CredentialsConfig", "PolicyConfig",
           "ProvisionConfig", "ArchiveConfig", "ReplayConfig", "CommsConfig",
           "BUILTIN_ROLES", "check_text", "config_path", "load", "load_file",
           "refuse_secrets", "schema",
           "LOCAL_RETAIN_DAYS"]
