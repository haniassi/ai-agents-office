"""Small JSON-file stores for data that has no external system: tasks, deadlines, courses, reminders, holdings."""

from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path
from typing import Any


class JsonStore:
    def __init__(self, path: Path, default: Any = None) -> None:
        self.path = path
        self._default = [] if default is None else default
        self._lock = threading.Lock()

    def read(self) -> Any:
        with self._lock:
            if not self.path.exists():
                return json.loads(json.dumps(self._default))
            return json.loads(self.path.read_text())

    def write(self, value: Any) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False))
            tmp.replace(self.path)


class TaskStore(JsonStore):
    """Team task list for AI ATC (the team has no task tool, so it lives here)."""

    def open_tasks(self) -> list[dict]:
        return [t for t in self.read() if t.get("status") == "open"]

    def add(self, title: str, owner: str = "me", due: str = "", source: str = "") -> dict:
        tasks = self.read()
        if any(t["title"].lower() == title.lower() and t["status"] == "open" for t in tasks):
            return next(t for t in tasks if t["title"].lower() == title.lower())
        task = {
            "id": uuid.uuid4().hex[:8],
            "title": title,
            "owner": owner,
            "due": due,
            "status": "open",
            "source": source,
        }
        tasks.append(task)
        self.write(tasks)
        return task


class Stores:
    def __init__(self, data_dir: Path) -> None:
        self.tasks = TaskStore(data_dir / "tasks.json")
        self.deadlines = JsonStore(data_dir / "deadlines.json")
        self.courses = JsonStore(data_dir / "courses.json")
        self.reminders = JsonStore(data_dir / "reminders.json")
        portfolio = data_dir / "portfolio.json"
        self.portfolio = JsonStore(portfolio if portfolio.exists() else data_dir / "portfolio.example.json")
        self.seen = JsonStore(data_dir / ".state" / "seen.json", default={})
        self.notes_dir = data_dir / "notes"
