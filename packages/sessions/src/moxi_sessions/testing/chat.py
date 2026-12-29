"""Made-up Claude web export records."""

import json
from pathlib import Path
from zipfile import ZipFile

from moxi.files import atomic_write

AT = "2026-01-02T03:04:05Z"


class ChatExport:
    """Write synthetic conversations to a JSON member or a Claude web export zip."""

    def __init__(self, path: Path):
        self.path = path
        self.conversations: list[dict] = []

    def conversation(self, session_id: str, *messages: dict, title: str = "Meeting notes",
                     updated_at: str = AT) -> dict:
        row = {"uuid": session_id, "name": title, "created_at": AT, "updated_at": updated_at,
               "chat_messages": list(messages)}
        self.conversations.append(row)
        return row

    @staticmethod
    def message(message_id: str, sender: str, *blocks: dict, at: str = AT,
                parent: str | None = None) -> dict:
        return {"uuid": message_id, "sender": sender, "created_at": at, "content": list(blocks),
                "parent_message_uuid": parent, "attachments": [], "files": []}

    def write(self) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps(self.conversations, ensure_ascii=False).encode()
        if self.path.suffix == ".zip":
            with ZipFile(self.path, "w") as archive:
                archive.writestr("conversations.json", content)
                for name in ("artifacts.json", "projects.json", "users.json"):
                    archive.writestr(name, "[]")
        else:
            atomic_write(self.path, content)
        return self.path
