from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .store import edit_tasks, load_tasks, next_task_id


def list_tasks(status: str | None = None, q: str | None = None) -> list[dict[str, Any]]:
    """Return task records, optionally filtered by status and search text."""
    tasks = load_tasks()
    filtered: list[dict[str, Any]] = []
    search_text = q.casefold() if q is not None else None

    for task in tasks:
        if status and task["status"] != status:
            continue

        if search_text is not None and not any(
            search_text in task[field].casefold() for field in ("title", "description")
        ):
            continue

        filtered.append(task)

    return filtered


def get_task(task_id: int) -> dict[str, Any] | None:
    """Find a single task by ID."""
    tasks = load_tasks()
    return next((task for task in tasks if task["id"] == task_id), None)


def create_task(payload: dict[str, Any]) -> dict[str, Any]:
    """Create a new task and persist it."""
    with edit_tasks() as tasks:
        task = {
            "id": next_task_id(tasks),
            "title": payload["title"],
            "description": payload["description"],
            "status": "open",
            "priority": payload["priority"],
            "created_at": datetime.now(timezone.utc).isoformat(),
            "completed_at": None,
        }
        tasks.append(task)
    return task


def complete_task(task_id: int) -> dict[str, Any] | None:
    """Mark a task as completed."""
    with edit_tasks() as tasks:
        for task in tasks:
            if task["id"] == task_id:
                task["status"] = "done"
                task["completed_at"] = datetime.now(timezone.utc).isoformat()
                return task

    return None
