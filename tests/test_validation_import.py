"""Unit tests for payload validation and bulk-import parsing."""

import json
import unittest

from app.validation import (
    ValidationError,
    parse_csv_import,
    parse_json_import,
    validate_evaluation,
    validate_item,
    validate_project,
)


class TestProjectValidation(unittest.TestCase):
    def test_valid_project_is_trimmed(self):
        fields = validate_project({"name": "  My project  ", "description": " desc "})
        self.assertEqual(fields, {"name": "My project", "description": "desc"})

    def test_name_required(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_project({"description": "no name"})
        self.assertIn("name", ctx.exception.fields)

    def test_partial_update(self):
        self.assertEqual(
            validate_project({"description": "new"}, partial=True),
            {"description": "new"},
        )
        with self.assertRaises(ValidationError):
            validate_project({}, partial=True)

    def test_non_object_body(self):
        with self.assertRaises(ValidationError):
            validate_project(["not", "an", "object"])


class TestItemValidation(unittest.TestCase):
    def test_minimal_item(self):
        fields = validate_item({"prompt": "Q?", "output_a": "A."})
        self.assertEqual(fields["prompt"], "Q?")
        self.assertIsNone(fields["output_b"])

    def test_missing_output_a(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_item({"prompt": "Q?"})
        self.assertIn("output_a", ctx.exception.fields)

    def test_blank_prompt_rejected(self):
        with self.assertRaises(ValidationError):
            validate_item({"prompt": "   ", "output_a": "A."})


class TestEvaluationValidation(unittest.TestCase):
    def test_scores_mapping_normalised_to_ints(self):
        fields = validate_evaluation(
            {"evaluator": "rater-1", "scores": {"3": 5, "4": "4"}}
        )
        self.assertEqual(fields["scores"], {3: 5, 4: 4})
        self.assertIsNone(fields["preference"])

    def test_scores_list_shape(self):
        fields = validate_evaluation(
            {
                "evaluator": "rater-1",
                "scores": [{"criterion_id": 7, "score": 2}],
            }
        )
        self.assertEqual(fields["scores"], {7: 2})

    def test_preference_normalised(self):
        fields = validate_evaluation({"evaluator": "r", "preference": "a"})
        self.assertEqual(fields["preference"], "A")
        fields = validate_evaluation({"evaluator": "r", "preference": "TIE"})
        self.assertEqual(fields["preference"], "tie")

    def test_invalid_preference(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_evaluation({"evaluator": "r", "preference": "C"})
        self.assertIn("preference", ctx.exception.fields)

    def test_score_out_of_range(self):
        for bad in (0, 6, 3.5, "high"):
            with self.assertRaises(ValidationError, msg=f"score={bad!r}"):
                validate_evaluation({"evaluator": "r", "scores": {"1": bad}})

    def test_empty_evaluation_rejected(self):
        with self.assertRaises(ValidationError):
            validate_evaluation({"evaluator": "r", "notes": "no signal"})

    def test_evaluator_required(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_evaluation({"scores": {"1": 5}})
        self.assertIn("evaluator", ctx.exception.fields)


class TestJsonImport(unittest.TestCase):
    def test_import_list_of_items(self):
        content = json.dumps(
            [
                {"prompt": "Q1", "output_a": "A1", "output_b": "B1"},
                {"prompt": "Q2", "output_a": "A2"},
            ]
        )
        valid, errors = parse_json_import(content)
        self.assertEqual(len(valid), 2)
        self.assertEqual(errors, [])
        self.assertEqual(valid[0]["output_b"], "B1")
        self.assertIsNone(valid[1]["output_b"])

    def test_import_items_wrapper_and_aliases(self):
        valid, errors = parse_json_import(
            {"items": [{"question": "Q", "response": "R", "model": "m1"}]}
        )
        self.assertEqual(len(valid), 1)
        self.assertEqual(valid[0]["prompt"], "Q")
        self.assertEqual(valid[0]["output_a"], "R")
        self.assertEqual(valid[0]["source"], "m1")
        self.assertEqual(errors, [])

    def test_import_reports_bad_rows_but_keeps_good_ones(self):
        valid, errors = parse_json_import(
            [
                {"prompt": "Q1", "output_a": "A1"},
                {"prompt": "Q2"},  # missing output_a
                "not-an-object",
                {"prompt": "Q4", "output_a": "A4"},
            ]
        )
        self.assertEqual(len(valid), 2)
        self.assertEqual([error["row"] for error in errors], [2, 3])

    def test_import_invalid_json_string(self):
        with self.assertRaises(ValidationError):
            parse_json_import("{not json")

    def test_import_empty_rejected(self):
        with self.assertRaises(ValidationError):
            parse_json_import("[]")


class TestCsvImport(unittest.TestCase):
    def test_import_csv_with_quoted_commas(self):
        content = (
            "prompt,output_a,output_b,source\n"
            '"What is 2+2, exactly?","It is 4, of course.","Four.",sample\n'
            "Capital of France?,Paris,London,sample\n"
        )
        valid, errors = parse_csv_import(content)
        self.assertEqual(len(valid), 2)
        self.assertEqual(errors, [])
        self.assertEqual(valid[0]["prompt"], "What is 2+2, exactly?")
        self.assertEqual(valid[1]["output_b"], "London")

    def test_import_csv_alias_headers(self):
        valid, _ = parse_csv_import("question,response\nQ?,A.\n")
        self.assertEqual(valid[0]["prompt"], "Q?")
        self.assertEqual(valid[0]["output_a"], "A.")

    def test_import_csv_missing_required_column(self):
        with self.assertRaises(ValidationError) as ctx:
            parse_csv_import("prompt,notes\nQ,hello\n")
        self.assertIn("output_a", ctx.exception.fields["content"])

    def test_import_csv_bad_row_reported(self):
        content = "prompt,output_a\nGood,Answer\n,No prompt\n"
        valid, errors = parse_csv_import(content)
        self.assertEqual(len(valid), 1)
        self.assertEqual(errors[0]["row"], 2)

    def test_import_csv_empty_rejected(self):
        with self.assertRaises(ValidationError):
            parse_csv_import("   ")


if __name__ == "__main__":
    unittest.main()
