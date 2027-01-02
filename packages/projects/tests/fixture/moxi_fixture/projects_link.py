"""The fixture's link with projects: while a file named `hold` is in the fixture's state
directory, it refuses to remove any project. While `asks` is there, an add asks about
the folder, and one that makes the folder about a README too, and an add or change of
lead asks about the lead's launch settings. Each
answer is kept as a line of `answers.jsonl` beside it. Its check for a public repo,
`mark_public`, keeps each repo it marks as a line of `marked.jsonl` there, and raises while
a file named `mark-fails` is there."""

import json
from pathlib import Path

from moxi.paths import Layout

INTERFACE = 3
ASKS_ON_SET = True


def _state():
    return Layout("fixture").state_dir()


def refuse_remove(project):
    if (_state() / "hold").exists():
        return f"the fixture holds {project.key}; let it go on the fixture's page"
    return None


def prepare(fields):
    if fields["key"] == "default-fern" and (_state() / "asks").exists():
        return {"root": str(Path.home() / "code" / "default-fern")}
    return None


def questions(fields):
    if not (_state() / "asks").exists():
        return None
    lead = fields.get("lead")
    lead_questions = [
        {"key": "start", "text": f"Set up how {lead} starts?", "choices": ["yes", "no"],
         "suggested": "yes", "later": "moxi fixture start NAME"},
        {"key": "warning", "text": f"When should {lead} be warned about context?",
         "choices": ["20%", "30%", "40%"], "suggested": "30%", "after": ["start", "yes"],
         "later": "moxi fixture warning NAME"},
        {"key": "relaunch", "text": f"May {lead} write a handoff and relaunch?",
         "choices": ["yes", "no"], "suggested": "yes", "after": ["start", "yes"],
         "later": "moxi fixture relaunch NAME"},
    ] if lead else []
    if "changed" in fields:
        return lead_questions if "lead" in fields["changed"] else []
    return [
        *lead_questions,
        {"key": "tidy", "text": "Keep this folder tidy?", "choices": ["yes", "no"],
         "suggested": "yes", "later": "moxi fixture tidy " + fields["root"]},
        {"key": "where", "text": "Which shelf?", "after": ["tidy", "yes"],
         "later": "moxi fixture shelf NAME"},
        *([{"key": "readme", "text": "Put a README in the new folder?", "choices": ["yes", "no"],
            "suggested": "no", "later": "moxi fixture readme " + fields["root"]}]
          if fields.get("mint") is not None else []),
    ]


def answer(project, key, value):
    with open(_state() / "answers.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps([project.key, key, value]) + "\n")
    return f"kept {key} = {value}"


def mark_public(project, github):
    if (_state() / "mark-fails").exists():
        raise OSError("the fixture's check could not be switched on")
    _state().mkdir(parents=True, exist_ok=True)
    with open(_state() / "marked.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps([project.key, github]) + "\n")
    return [f"the fixture's check is on for {github}"]
