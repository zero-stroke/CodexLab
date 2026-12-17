import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import patch

from app import service, store


class TaskServiceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.data_file = Path(self.directory.name) / "tasks.json"
        records = [
            ("Write launch recap", "Summarize the product launch.", "open"),
            ("Fix login redirect", "Check the OAuth callback.", "done"),
            ("Plan workshop agenda", "Prepare for partner onboarding.", "open"),
            ("Archive weekly report", "File the latest report.", "open"),
        ]
        self.tasks = [
            {
                "id": task_id,
                "title": title,
                "description": description,
                "status": status,
                "priority": "medium",
                "created_at": "2026-03-01T12:00:00+00:00",
                "completed_at": "2026-03-02T12:00:00+00:00" if status == "done" else None,
            }
            for task_id, (title, description, status) in enumerate(records, start=1)
        ]
        self.data_file.write_text(json.dumps(self.tasks), encoding="utf-8")
        self.file_patch = patch.object(store, "DATA_FILE", self.data_file)
        self.file_patch.start()
        self.addCleanup(self.file_patch.stop)

    def ids(self, **filters):
        return [task["id"] for task in service.list_tasks(**filters)]

    def test_omitted_filters_preserve_all_records_and_order(self):
        self.assertEqual(service.list_tasks(), self.tasks)

    def test_status_filters_match_the_requested_value(self):
        self.assertEqual(self.ids(status="open"), [1, 3, 4])
        self.assertEqual(self.ids(status="done"), [2])

    def test_search_matches_title_substrings_case_insensitively(self):
        self.assertEqual(self.ids(q="LaUnCh"), [1])
        self.assertEqual(self.ids(q="REPORT"), [4])

    def test_search_matches_description_without_a_title_match(self):
        self.assertEqual(self.ids(q="PARTNER ONBOARDING"), [3])
        self.assertEqual(self.ids(q="oauth"), [2])

    def test_search_and_status_filters_intersect(self):
        self.assertEqual(self.ids(status="open", q="PLAN"), [3])
        self.assertEqual(self.ids(status="done", q="plan"), [])
        self.assertEqual(self.ids(status="done", q="redirect"), [2])

    def test_unmatched_search_returns_empty(self):
        self.assertEqual(self.ids(q="unmatched phrase"), [])

    def test_empty_description_and_literal_punctuation(self):
        service.create_task(
            {"title": "Review 100%_ready", "description": "", "priority": "low"}
        )
        self.assertEqual(self.ids(q="100%_READY"), [5])
        self.assertEqual(self.ids(q="absent"), [])

    def test_unicode_case_insensitive_search(self):
        service.create_task(
            {"title": "Straße review", "description": "", "priority": "low"}
        )
        self.assertEqual(self.ids(q="STRASSE"), [5])

    def test_listing_never_changes_the_stored_data(self):
        before = self.data_file.read_bytes()
        service.list_tasks(status="open", q="launch")
        self.assertEqual(self.data_file.read_bytes(), before)

    def test_completion_persists_timestamp_and_preserves_other_records(self):
        completed = service.complete_task(1)
        self.assertEqual(completed["status"], "done")
        self.assertIsNotNone(completed["completed_at"])
        self.assertEqual(service.get_task(1), completed)
        persisted = json.loads(self.data_file.read_text(encoding="utf-8"))
        self.assertEqual(persisted[0], completed)
        self.assertEqual(persisted[1:], self.tasks[1:])
        for field in ("id", "title", "description", "priority", "created_at"):
            self.assertEqual(completed[field], self.tasks[0][field])

    def test_missing_completion_leaves_the_file_unchanged(self):
        before = self.data_file.read_bytes()
        self.assertIsNone(service.complete_task(999))
        self.assertEqual(self.data_file.read_bytes(), before)

    def test_creation_still_persists_a_new_open_task(self):
        payload = {
            "title": "Review release notes",
            "description": "Check the wording before publishing.",
            "priority": "medium",
        }
        created = service.create_task(payload)
        self.assertEqual(created["id"], 5)
        self.assertEqual(created["status"], "open")
        self.assertIsNone(created["completed_at"])
        self.assertEqual(service.get_task(5), created)
        self.assertEqual(service.list_tasks()[:4], self.tasks)

    def test_overlapping_creation_and_completion_preserve_both_writes(self):
        saving = Event()
        release_save = Event()
        creation_started = Event()
        creation_loaded = Event()
        real_save = store.save_tasks
        real_load = store.load_tasks

        def observed_load():
            tasks = real_load()
            if creation_started.is_set():
                creation_loaded.set()
            return tasks

        def delayed_save(tasks):
            if not saving.is_set():
                saving.set()
                if not release_save.wait(timeout=5):
                    raise TimeoutError("Test did not release the completion save")
            real_save(tasks)

        def create_while_completing():
            creation_started.set()
            return service.create_task(
                {"title": "Review release plan", "description": "", "priority": "low"}
            )

        with (
            patch.object(store, "save_tasks", side_effect=delayed_save),
            patch.object(store, "load_tasks", side_effect=observed_load),
        ):
            with ThreadPoolExecutor(max_workers=2) as executor:
                completion = executor.submit(service.complete_task, 1)
                try:
                    self.assertTrue(saving.wait(timeout=5))
                    creation = executor.submit(create_while_completing)
                    self.assertTrue(creation_started.wait(timeout=5))
                    self.assertFalse(creation_loaded.wait(timeout=0.1))
                finally:
                    release_save.set()
                completed = completion.result(timeout=5)
                created = creation.result(timeout=5)

        persisted = json.loads(self.data_file.read_text(encoding="utf-8"))
        self.assertEqual(persisted[0], completed)
        self.assertEqual(persisted[1:4], self.tasks[1:])
        self.assertEqual(persisted[4], created)

    def test_persistence_errors_propagate_to_the_caller(self):
        with patch.object(store, "save_tasks", side_effect=OSError("Disk unavailable")):
            with self.assertRaisesRegex(OSError, "Disk unavailable"):
                service.complete_task(1)
        self.assertEqual(service.get_task(1), self.tasks[0])


if __name__ == "__main__":
    unittest.main()
