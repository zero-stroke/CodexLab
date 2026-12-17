import json
from collections.abc import Iterator
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from threading import RLock
from typing import Any


DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "tasks.json"
_TASKS_LOCK = RLock()


def load_tasks() -> list[dict[str, Any]]:
    """Read all task records from the local JSON data file."""
    with _TASKS_LOCK:
        if not DATA_FILE.exists():
            return []

        with DATA_FILE.open("r", encoding="utf-8") as handle:
            return json.load(handle)


def save_tasks(tasks: list[dict[str, Any]]) -> None:
    """Persist task records back to disk."""
    with _TASKS_LOCK:
        with DATA_FILE.open("w", encoding="utf-8") as handle:
            json.dump(tasks, handle, indent=2)


@contextmanager
def edit_tasks() -> Iterator[list[dict[str, Any]]]:
    """Serialize read-modify-write operations within one server process.

    Save changed records on successful exit; propagate persistence errors.
    This JSON store is intended for a single-process development server.
    """
    with _TASKS_LOCK:
        tasks = load_tasks()
        original = deepcopy(tasks)
        yield tasks
        if tasks != original:
            save_tasks(tasks)


def next_task_id(tasks: list[dict[str, Any]]) -> int:
    """Generate the next numeric ID based on the existing records."""
    return max((task["id"] for task in tasks), default=0) + 1
