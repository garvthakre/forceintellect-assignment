import json
import tempfile
import unittest
from pathlib import Path

from solution.knowledge_base import load_knowledge_base
from solution.pipeline import predict_file, predict_ticket
from validation.validate_submission import validate


ROOT = Path(__file__).resolve().parents[1]
PRACTICE_PATH = ROOT / "data" / "tickets" / "practice_tickets.json"
PREDICTION_SCHEMA = json.loads(
    (ROOT / "data" / "schema" / "prediction.schema.json").read_text(encoding="utf-8")
)


class PredictionPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.knowledge_base = load_knowledge_base(
            ROOT / "data" / "tickets" / "past_tickets.json"
        )
        cls.practice_items = json.loads(PRACTICE_PATH.read_text(encoding="utf-8"))
        cls.inputs = {item["input"]["ticket_id"]: item["input"] for item in cls.practice_items}

    def test_predictions_match_the_prediction_schema(self):
        for item in self.practice_items:
            with self.subTest(ticket_id=item["input"]["ticket_id"]):
                prediction = predict_ticket(item["input"], self.knowledge_base)

                self.assertEqual(validate(prediction, PREDICTION_SCHEMA), [])

    def test_coded_ticket_overrides_wrong_portal_module(self):
        prediction = predict_ticket(self.inputs["T-20011"], self.knowledge_base)

        self.assertEqual(prediction["classification"]["module"], "finance")
        self.assertTrue(prediction["requires_technical_team"])
        self.assertEqual(prediction["visibility"], "technical_restricted")

    def test_specific_hr_terms_outweigh_generic_finance_terms(self):
        prediction = predict_ticket(self.inputs["T-20015"], self.knowledge_base)

        self.assertEqual(prediction["classification"]["module"], "hr_payroll")

    def test_unclear_ticket_lists_missing_details_and_rewrite(self):
        prediction = predict_ticket(self.inputs["T-20001"], self.knowledge_base)

        self.assertFalse(prediction["clarity"]["is_clear"])
        self.assertTrue(prediction["clarity"]["missing_information"])
        self.assertTrue(prediction["clarity"]["suggested_rewrite"])

    def test_manual_request_has_no_solution_or_technical_fix(self):
        prediction = predict_ticket(self.inputs["T-20017"], self.knowledge_base)

        self.assertFalse(prediction["solvable_by_ai"]["value"])
        self.assertEqual(prediction["visibility"], "manual")
        self.assertIsNone(prediction["solution"])
        self.assertIsNone(prediction["technical_solution"])
        self.assertEqual(prediction["citations"], [])

    def test_technical_solution_is_separate_from_safe_solution(self):
        prediction = predict_ticket(self.inputs["T-20003"], self.knowledge_base)

        self.assertTrue(prediction["requires_technical_team"])
        self.assertIsNotNone(prediction["technical_solution"])
        safe_solution = json.dumps(prediction["solution"])
        private_details = [
            prediction["technical_solution"]["root_cause_hypothesis"],
            *prediction["technical_solution"]["fix_steps"],
        ]
        for detail in private_details:
            if detail:
                self.assertNotIn(detail, safe_solution)
        self.assertEqual(prediction["visibility"], "technical_restricted")

    def test_unmatched_support_issue_does_not_get_fabricated_citations(self):
        ticket = dict(self.inputs["T-20018"])
        ticket["subject"] = "Unrecognized workflow problem"
        ticket["description"] = "The approval workflow behaves unexpectedly."

        prediction = predict_ticket(ticket, self.knowledge_base)

        self.assertEqual(prediction["citations"], [])
        self.assertIn("no reliable answer", prediction["solution"]["summary"].casefold())
        self.assertLess(prediction["confidence"], 0.5)

    def test_unmatched_error_code_does_not_cite_a_weak_module_note(self):
        prediction = predict_ticket(self.inputs["T-20018"], self.knowledge_base)

        self.assertEqual(prediction["citations"], [])

    def test_module_context_finds_relevant_sources_without_weak_citations(self):
        cases = {
            "T-20005": {"T-10047"},
            "T-20009": {"MOD-PROCUREMENT"},
            "T-20012": {"T-10035", "MOD-INVENTORY"},
        }
        for ticket_id, expected_sources in cases.items():
            with self.subTest(ticket_id=ticket_id):
                prediction = predict_ticket(self.inputs[ticket_id], self.knowledge_base)
                self.assertTrue(
                    expected_sources.intersection(
                        citation["id"] for citation in prediction["citations"]
                    )
                )

        unsupported = predict_ticket(self.inputs["T-20019"], self.knowledge_base)
        self.assertEqual(unsupported["citations"], [])

    def test_predict_file_writes_one_schema_valid_line_per_input(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "tickets.jsonl"
            output_path = Path(temp_dir) / "predictions.jsonl"
            input_path.write_text(
                "\n".join(json.dumps(item["input"]) for item in self.practice_items) + "\n",
                encoding="utf-8",
            )

            failures = predict_file(input_path, output_path, self.knowledge_base)

            lines = output_path.read_text(encoding="utf-8").splitlines()
            predictions = [json.loads(line) for line in lines]
            self.assertEqual(failures, 0)
            self.assertEqual(len(predictions), len(self.practice_items))
            self.assertEqual(
                [prediction["ticket_id"] for prediction in predictions],
                [item["input"]["ticket_id"] for item in self.practice_items],
            )
            for prediction in predictions:
                self.assertEqual(validate(prediction, PREDICTION_SCHEMA), [])

    def test_predict_file_emits_manual_fallback_for_invalid_json_line(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "tickets.jsonl"
            output_path = Path(temp_dir) / "predictions.jsonl"
            input_path.write_text(
                json.dumps(self.inputs["T-20001"]) + "\n{invalid json\n",
                encoding="utf-8",
            )

            failures = predict_file(input_path, output_path, self.knowledge_base)

            lines = output_path.read_text(encoding="utf-8").splitlines()
            predictions = [json.loads(line) for line in lines]
            self.assertEqual(failures, 1)
            self.assertEqual(len(lines), 2)
            self.assertEqual(predictions[1]["ticket_id"], "INVALID-0002")
            self.assertEqual(predictions[1]["visibility"], "manual")
            self.assertEqual(validate(predictions[1], PREDICTION_SCHEMA), [])


if __name__ == "__main__":
    unittest.main()
