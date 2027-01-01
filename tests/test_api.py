"""End-to-end API tests through the router against a temporary database.

These exercise the same dispatch path the HTTP server uses — routing,
validation, services, repositories, statistics, and export — without
needing a socket.
"""

import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from app.api import Router
from app.db import Database


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db = Database(Path(self._tmpdir.name) / "test.db")
        self.router = Router(self.db)

    def tearDown(self):
        self._tmpdir.cleanup()

    def call(self, method, path, payload=None):
        body = b"" if payload is None else json.dumps(payload).encode("utf-8")
        status, headers, raw = self.router.dispatch(method, path, body)
        content_type = headers.get("Content-Type", "")
        if "application/json" in content_type:
            return status, headers, json.loads(raw.decode("utf-8"))
        return status, headers, raw.decode("utf-8")

    def create_project(self, name="Test project"):
        status, _, data = self.call(
            "POST", "/api/projects", {"name": name, "description": "desc"}
        )
        self.assertEqual(status, 201, data)
        return data["project"]

    def add_item(self, project_id, **overrides):
        payload = {"prompt": "Q?", "output_a": "Answer A", "output_b": "Answer B"}
        payload.update(overrides)
        status, _, data = self.call(
            "POST", f"/api/projects/{project_id}/items", payload
        )
        self.assertEqual(status, 201, data)
        return data["item"]


class TestHealthAndRouting(ApiTestCase):
    def test_health(self):
        status, _, data = self.call("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "ok")
        self.assertGreaterEqual(data["schema_version"], 1)

    def test_unknown_route_is_404_json(self):
        status, _, data = self.call("GET", "/api/nope")
        self.assertEqual(status, 404)
        self.assertEqual(data["error"]["code"], "not_found")

    def test_wrong_method_is_405(self):
        status, _, data = self.call("DELETE", "/api/health")
        self.assertEqual(status, 405)
        self.assertEqual(data["error"]["code"], "method_not_allowed")

    def test_invalid_json_body_is_400(self):
        status, _, raw = self.router.dispatch("POST", "/api/projects", b"{broken")
        self.assertEqual(status, 400)
        self.assertIn("error", json.loads(raw))


class TestProjectLifecycle(ApiTestCase):
    def test_create_project_seeds_default_criteria(self):
        project = self.create_project()
        names = [criterion["name"] for criterion in project["criteria"]]
        self.assertEqual(names, ["Accuracy", "Relevance", "Fluency", "Safety"])

    def test_create_project_validation_error_shape(self):
        status, _, data = self.call("POST", "/api/projects", {"name": "  "})
        self.assertEqual(status, 400)
        self.assertEqual(data["error"]["code"], "validation_error")
        self.assertIn("name", data["error"]["fields"])

    def test_list_get_update_delete_project(self):
        project = self.create_project()
        status, _, data = self.call("GET", "/api/projects")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["projects"]), 1)
        self.assertEqual(data["projects"][0]["item_count"], 0)

        status, _, data = self.call(
            "PATCH", f"/api/projects/{project['id']}", {"name": "Renamed"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["project"]["name"], "Renamed")
        self.assertEqual(data["project"]["description"], "desc")

        status, _, _ = self.call("DELETE", f"/api/projects/{project['id']}")
        self.assertEqual(status, 200)
        status, _, data = self.call("GET", f"/api/projects/{project['id']}")
        self.assertEqual(status, 404)

    def test_missing_project_is_404(self):
        status, _, data = self.call("GET", "/api/projects/9999")
        self.assertEqual(status, 404)
        self.assertIn("project", data["error"]["message"])


class TestCriteria(ApiTestCase):
    def test_add_and_delete_criterion(self):
        project = self.create_project()
        status, _, data = self.call(
            "POST",
            f"/api/projects/{project['id']}/criteria",
            {"name": "Tone", "description": "Appropriate tone?"},
        )
        self.assertEqual(status, 201)
        criterion_id = data["criterion"]["id"]

        status, _, data = self.call("GET", f"/api/projects/{project['id']}/criteria")
        self.assertEqual(len(data["criteria"]), 5)

        status, _, _ = self.call("DELETE", f"/api/criteria/{criterion_id}")
        self.assertEqual(status, 200)

    def test_duplicate_criterion_name_conflicts(self):
        project = self.create_project()
        status, _, data = self.call(
            "POST",
            f"/api/projects/{project['id']}/criteria",
            {"name": "Accuracy"},
        )
        self.assertEqual(status, 409)
        self.assertEqual(data["error"]["code"], "conflict")


class TestItemsAndImport(ApiTestCase):
    def test_item_crud_and_unevaluated_filter(self):
        project = self.create_project()
        item = self.add_item(project["id"])
        second = self.add_item(project["id"], prompt="Q2?", output_b=None)

        status, _, data = self.call("GET", f"/api/projects/{project['id']}/items")
        self.assertEqual(data["total"], 2)

        criterion_id = project["criteria"][0]["id"]
        self.call(
            "POST",
            f"/api/items/{item['id']}/evaluations",
            {"evaluator": "r1", "scores": {str(criterion_id): 5}},
        )
        status, _, data = self.call(
            "GET", f"/api/projects/{project['id']}/items?unevaluated=1"
        )
        self.assertEqual([entry["id"] for entry in data["items"]], [second["id"]])

        status, _, data = self.call(
            "PATCH", f"/api/items/{second['id']}", {"prompt": "Edited?"}
        )
        self.assertEqual(data["item"]["prompt"], "Edited?")

        status, _, _ = self.call("DELETE", f"/api/items/{second['id']}")
        self.assertEqual(status, 200)

    def test_import_json_with_partial_errors(self):
        project = self.create_project()
        status, _, data = self.call(
            "POST",
            f"/api/projects/{project['id']}/items/import",
            {
                "format": "json",
                "content": json.dumps(
                    [
                        {"prompt": "Q1", "output_a": "A1"},
                        {"prompt": "Q2"},
                        {"prompt": "Q3", "output_a": "A3", "output_b": "B3"},
                    ]
                ),
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(data["imported"], 2)
        self.assertEqual(data["skipped"], 1)
        self.assertEqual(data["errors"][0]["row"], 2)

    def test_import_csv(self):
        project = self.create_project()
        status, _, data = self.call(
            "POST",
            f"/api/projects/{project['id']}/items/import",
            {
                "format": "csv",
                "content": "prompt,output_a,output_b\nQ1,A1,B1\nQ2,A2,\n",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(data["imported"], 2)

    def test_import_items_list_directly(self):
        project = self.create_project()
        status, _, data = self.call(
            "POST",
            f"/api/projects/{project['id']}/items/import",
            {"items": [{"prompt": "Q", "output_a": "A"}]},
        )
        self.assertEqual(status, 201)
        self.assertEqual(data["imported"], 1)

    def test_import_all_rows_invalid_is_400(self):
        project = self.create_project()
        status, _, data = self.call(
            "POST",
            f"/api/projects/{project['id']}/items/import",
            {"format": "json", "content": json.dumps([{"prompt": "only"}])},
        )
        self.assertEqual(status, 400)
        self.assertEqual(data["error"]["code"], "validation_error")


class TestEvaluations(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.project = self.create_project()
        self.criteria = {c["name"]: c["id"] for c in self.project["criteria"]}
        self.item = self.add_item(self.project["id"])

    def submit(self, item_id, payload):
        return self.call("POST", f"/api/items/{item_id}/evaluations", payload)

    def test_submit_and_list_evaluation(self):
        status, _, data = self.submit(
            self.item["id"],
            {
                "evaluator": "rater-1",
                "preference": "A",
                "notes": "A is clearer.",
                "scores": {str(self.criteria["Accuracy"]): 5,
                           str(self.criteria["Fluency"]): 4},
            },
        )
        self.assertEqual(status, 201)
        self.assertTrue(data["created"])
        self.assertEqual(
            data["evaluation"]["scores"][str(self.criteria["Accuracy"])], 5
        )

        status, _, data = self.call("GET", f"/api/items/{self.item['id']}/evaluations")
        self.assertEqual(len(data["evaluations"]), 1)

    def test_resubmission_updates_instead_of_duplicating(self):
        payload = {
            "evaluator": "rater-1",
            "scores": {str(self.criteria["Accuracy"]): 3},
        }
        self.submit(self.item["id"], payload)
        payload["scores"] = {str(self.criteria["Accuracy"]): 5}
        status, _, data = self.submit(self.item["id"], payload)
        self.assertEqual(status, 200)
        self.assertFalse(data["created"])

        _, _, data = self.call("GET", f"/api/items/{self.item['id']}/evaluations")
        self.assertEqual(len(data["evaluations"]), 1)
        scores = data["evaluations"][0]["scores"]
        self.assertEqual(scores[str(self.criteria["Accuracy"])], 5)

    def test_preference_requires_output_b(self):
        single = self.add_item(self.project["id"], output_b=None)
        status, _, data = self.submit(
            single["id"], {"evaluator": "r1", "preference": "A"}
        )
        self.assertEqual(status, 400)
        self.assertIn("preference", data["error"]["fields"])

    def test_unknown_criterion_rejected(self):
        status, _, data = self.submit(
            self.item["id"],
            {"evaluator": "r1", "scores": {"99999": 5}},
        )
        self.assertEqual(status, 400)
        self.assertIn("scores", data["error"]["fields"])

    def test_criterion_from_other_project_rejected(self):
        other = self.create_project("Other project")
        foreign_criterion = other["criteria"][0]["id"]
        status, _, _ = self.submit(
            self.item["id"],
            {"evaluator": "r1", "scores": {str(foreign_criterion): 5}},
        )
        self.assertEqual(status, 400)

    def test_delete_evaluation(self):
        _, _, data = self.submit(
            self.item["id"],
            {"evaluator": "r1", "scores": {str(self.criteria["Safety"]): 5}},
        )
        evaluation_id = data["evaluation"]["id"]
        status, _, _ = self.call("DELETE", f"/api/evaluations/{evaluation_id}")
        self.assertEqual(status, 200)
        _, _, data = self.call("GET", f"/api/items/{self.item['id']}/evaluations")
        self.assertEqual(data["evaluations"], [])


class TestStatsAndExport(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.project = self.create_project()
        self.criteria = {c["name"]: c["id"] for c in self.project["criteria"]}
        self.items = [self.add_item(self.project["id"], prompt=f"Q{i}?")
                      for i in range(4)]
        # Two raters judge all four items; they agree on preference 3/4 times.
        preferences_r1 = ["A", "A", "B", "tie"]
        preferences_r2 = ["A", "B", "B", "tie"]
        for item, pref1, pref2 in zip(self.items, preferences_r1, preferences_r2):
            self.call("POST", f"/api/items/{item['id']}/evaluations", {
                "evaluator": "rater-1", "preference": pref1,
                "scores": {str(self.criteria["Accuracy"]): 5},
            })
            self.call("POST", f"/api/items/{item['id']}/evaluations", {
                "evaluator": "rater-2", "preference": pref2,
                "scores": {str(self.criteria["Accuracy"]): 4},
            })

    def test_project_stats(self):
        status, _, data = self.call("GET", f"/api/projects/{self.project['id']}/stats")
        self.assertEqual(status, 200)
        self.assertEqual(data["progress"]["total_items"], 4)
        self.assertEqual(data["progress"]["evaluated_items"], 4)
        self.assertEqual(data["progress"]["percent_complete"], 100.0)
        self.assertEqual(data["total_evaluations"], 8)

        accuracy = next(c for c in data["criteria"] if c["name"] == "Accuracy")
        self.assertEqual(accuracy["count"], 8)
        self.assertEqual(accuracy["mean"], 4.5)
        self.assertEqual(accuracy["distribution"]["5"], 4)
        self.assertEqual(accuracy["distribution"]["4"], 4)

        self.assertEqual(data["pairwise"]["wins_a"], 3)
        self.assertEqual(data["pairwise"]["wins_b"], 3)
        self.assertEqual(data["pairwise"]["ties"], 2)

        self.assertEqual(len(data["agreement"]), 1)
        pair = data["agreement"][0]
        self.assertEqual(pair["common_items"], 4)
        self.assertEqual(pair["preference_agreement"]["percent_agreement"], 0.75)
        self.assertIsNotNone(pair["preference_agreement"]["cohens_kappa"])

    def test_export_csv(self):
        status, headers, text = self.call(
            "GET", f"/api/projects/{self.project['id']}/export?format=csv"
        )
        self.assertEqual(status, 200)
        self.assertIn("text/csv", headers["Content-Type"])
        self.assertIn("attachment", headers["Content-Disposition"])
        rows = list(csv.DictReader(io.StringIO(text)))
        # 4 items x 2 evaluators x 1 scored criterion each.
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows[0]["criterion"], "Accuracy")
        self.assertIn(rows[0]["score"], ("4", "5"))
        self.assertEqual({row["evaluator"] for row in rows}, {"rater-1", "rater-2"})

    def test_export_json(self):
        status, headers, data = self.call(
            "GET", f"/api/projects/{self.project['id']}/export?format=json"
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["project"]["id"], self.project["id"])
        self.assertEqual(len(data["criteria"]), 4)
        self.assertEqual(len(data["items"]), 4)
        self.assertEqual(len(data["items"][0]["evaluations"]), 2)

    def test_export_bad_format(self):
        status, _, data = self.call(
            "GET", f"/api/projects/{self.project['id']}/export?format=xml"
        )
        self.assertEqual(status, 400)

    def test_export_includes_unevaluated_items(self):
        self.add_item(self.project["id"], prompt="Unjudged?")
        _, _, text = self.call(
            "GET", f"/api/projects/{self.project['id']}/export?format=csv"
        )
        rows = list(csv.DictReader(io.StringIO(text)))
        unjudged = [row for row in rows if row["prompt"] == "Unjudged?"]
        self.assertEqual(len(unjudged), 1)
        self.assertEqual(unjudged[0]["evaluator"], "")


class TestSampleData(ApiTestCase):
    def test_load_sample_data_is_idempotent(self):
        status, _, data = self.call("POST", "/api/sample-data", {})
        self.assertEqual(status, 201)
        self.assertTrue(data["created"])
        project_id = data["project"]["id"]

        status, _, data = self.call("POST", "/api/sample-data", {})
        self.assertEqual(status, 200)
        self.assertFalse(data["created"])
        self.assertEqual(data["project"]["id"], project_id)

        _, _, listing = self.call("GET", "/api/projects")
        self.assertEqual(len(listing["projects"]), 1)

    def test_sample_data_has_items_evaluations_and_stats(self):
        _, _, data = self.call("POST", "/api/sample-data", {})
        project_id = data["project"]["id"]

        _, _, items = self.call("GET", f"/api/projects/{project_id}/items")
        self.assertEqual(items["total"], 12)

        _, _, stats = self.call("GET", f"/api/projects/{project_id}/stats")
        self.assertGreater(stats["total_evaluations"], 0)
        self.assertEqual(len(stats["agreement"]), 1)
        self.assertGreater(stats["pairwise"]["total"], 0)


class TestCascadeDeletes(ApiTestCase):
    def test_deleting_project_removes_children(self):
        project = self.create_project()
        item = self.add_item(project["id"])
        criterion_id = project["criteria"][0]["id"]
        self.call("POST", f"/api/items/{item['id']}/evaluations", {
            "evaluator": "r1", "scores": {str(criterion_id): 5},
        })
        self.call("DELETE", f"/api/projects/{project['id']}")
        status, _, _ = self.call("GET", f"/api/items/{item['id']}")
        self.assertEqual(status, 404)
        with self.db.read() as conn:
            for table in ("criteria", "items", "evaluations", "scores"):
                count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                self.assertEqual(count, 0, f"{table} should be empty")


if __name__ == "__main__":
    unittest.main()
