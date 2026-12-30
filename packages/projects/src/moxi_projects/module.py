"""The announcement of Moxi's projects module, which moxi.modules reads.

It offers interfaces 1 to 5 of the API in `moxi_projects.api` (2 adds `for_paths`; 3 adds
`Project.dirs`; 4 is interface 3 and `agents_dir`, `make_agent_project` and `take_back`, an
agent's own folder under the agents folder made and taken back, the API's only writes; 5
adds `packages_left_out`, the packages a project's agents aren't told about), the
verb `moxi projects`, and, with the `ui` extra, a page in the
browser UI shell, Home's Projects section, and three components other pages may place: a
project picker, a project's card and the add form. With the `connector` extra it gives
the chat apps three read-only tools over the projects its config names
(`moxi_projects.connector`).
"""

INTERFACES = frozenset({1, 2, 3, 4, 5})
API = "moxi_projects.api"
#: What `moxi projects` runs, in process, as `main(argv, prog="moxi projects")`.
CLI = "moxi_projects.cli:main"
SUMMARY = "Moxi's list of named places: projects, their roots, kinds and agents."
SHORT_SUMMARY = "named places: projects and their folders"
OPTIONAL = {
    "ui": "The projects page in the browser UI shell: the list, add (with create), edit, "
          "the agents and remove.",
    "notes": "Promote: `moxi projects promote` makes one of notes' inbox one-offs a "
             "project, moving its folder to the project's notes folder. Without it "
             "promote is refused.",
    "secrets": "The chat redaction, with its personal-data set, that the chat apps' file "
               "tools run every text through.",
    "connector": "The chat apps' list_files, read_file and search_files, read-only and "
                 "redacted, over the projects chat.read names.",
}
GATED = {}
INTERNAL_ENV = {}
#: The config schema, governing CONFIG/projects/config.toml: which projects the chat apps
#: may read, what they may not read in each, the agents folder, and the packages each
#: project's agents aren't told about.
SETTINGS = "settings.toml"
#: What a change of the config does that only the operator may: any change of
#: `packages.left_out_by_project`.
CONFIG_FENCE = "moxi_projects.settings:left_out_changed"
#: The module's whole loader over a config text: the schema, then the chat keys' rules.
CONFIG_CHECK = "moxi_projects.settings:check_text"
#: Run again by `moxi install projects`, the upgrade path: it migrates an existing store
#: and makes none.
SETUP = "moxi_projects.store:setup"
SEGMENT = None
ANNOUNCES = 1
#: The one store. The first write makes it, so the core's doctor reads it as fine while
#: it is missing. It holds roots typed by hand, so nothing can rebuild it.
STORES = {"projects": {"root": "data", "path": "projects.db", "kind": "sqlite",
                       "private": True, "retention": "keep", "rebuildable": False,
                       "lazy": True}}
#: projects' page server, which the browser UI shell starts. Nothing here imports it.
PAGE = "moxi_projects.page:PAGE"
#: The page, Home's Projects section, and three parts any page may place: the picker,
#: whose choice sends its host a `moxi-change` with the key only (never the root), a
#: project's card, and the add form.
COMPONENTS = {
    "page": {"script": "page.js", "title": "Projects", "contract": 1, "place": "page",
             "group": "daily", "order": 60,
             "doc": "Your projects: each one's key, root, kind and agents, and add"},
    "home-projects": {"script": "home-projects.js", "title": "Projects", "contract": 1,
                      "place": "block", "home": True, "home_as": "projects", "order": 20,
                      "doc": "Home's Projects row: projects by last activity, link to all "
                             "projects, and Add project"},
    "picker": {"script": "picker.js", "title": "Project picker", "contract": 1,
               "place": "inline",
               "doc": "Choose a project, by key with its root shown; sends a bubbling, "
                      "composed moxi-change whose detail is {key}",
               "attributes": {"kind": {"type": "string",
                                       "doc": "list only the projects of this kind"}}},
    "card": {"script": "card.js", "title": "Project", "contract": 1, "place": "inline",
             "doc": "One project's key, kind, root, lead and associated agents",
             "attributes": {"key": {"type": "string", "required": True,
                                    "doc": "the project's key, matched ignoring case"}}},
    "add": {"script": "add.js", "title": "Add a project", "contract": 1, "place": "block",
            "doc": "The add form, with create, as moxi projects add takes it",
            "attributes": {"kind": {"type": "string",
                                    "doc": "the kind the form starts with"}}},
}
#: projects' own checks of its store and rows.
DOCTOR = "moxi_projects.doctor:rows"
