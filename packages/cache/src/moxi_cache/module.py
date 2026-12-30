"""The announcement of Moxi's cache module, which moxi.modules reads.

It offers interfaces 1 and 2 of `moxi_cache.api`; 2 adds `lifetime_s` and `uncovered`.
"""

INTERFACES = frozenset({1, 2})
#: The announcement schema cache speaks: 6 adds the watcher's words for a person
#: (`title`, `purpose` and `needed_by` in `DAEMONS`).
ANNOUNCES = 6
API = "moxi_cache.api"
CLI = "moxi_cache.cli:main"
SUMMARY = "Know when a session's prompt cache goes cold, and act before it does."
SHORT_SUMMARY = "when a session's prompt cache goes cold"
OPTIONAL = {"ui": "The cache panel and its chip in the browser UI shell.",
            "turns": "Clocks for the sessions turns hosts, which claude agents does not "
                     "list."}
GATED = {}
INTERNAL_ENV = {}
SETTINGS = "settings.toml"
#: A change of `timer.subscriber`, which names programs the watcher starts, is the
#: operator's: an agent's is asked of them (`moxi config`).
CONFIG_FENCE = "moxi_cache.settings:subscriber_changed"
SETUP = None
SEGMENT = "moxi_cache.segment"
#: The watcher, which `moxi install cache` writes as a unit through the core's writer.
#: `stop = "process"`: a stop or restart ends the watcher alone, never the asks it started,
#: which run detached and outlive it.
DAEMONS = {"watch": {"command": "moxi-cache-watch",
                     "doc": "the watcher that keeps clock records of live Claude sessions",
                     "title": "Cache watcher",
                     "purpose": "Keeps a clock for each live session's prompt cache, and "
                                "acts when one is about to go cold.",
                     "needed_by": "Session cache clocks stand still, and no session is "
                                  "kept warm or recycled when its cache expires.",
                     "stop": "process"}}
#: The watcher's health, which `moxi doctor` runs while its unit is active: it fails when
#: the watcher has stopped, can't list Claude's sessions, or keeps records with no clock.
HEALTH = {"watch": "moxi_cache.health:check"}
#: cache's page server, which the browser UI shell starts. Nothing here imports it.
PAGE = "moxi_cache.page:PAGE"
#: What cache offers the browser UI shell: its panel, and a chip any host may place.
COMPONENTS = {
    "page": {"script": "page.js", "title": "Cache", "contract": 1, "place": "page",
             "group": "daily", "order": 50,
             "doc": "Each live session's prompt cache, warm or cold"},
    "chip": {"script": "chip.js", "title": "Cache chip", "contract": 1, "place": "inline",
             "doc": "One session's cache: warm, near or cold, and the time left",
             "attributes": {"session": {"type": "string", "required": True,
                                        "doc": "the harness's session id"}}},
}
