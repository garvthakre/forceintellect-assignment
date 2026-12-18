import json
import tempfile
import unittest
from pathlib import Path

from solution.evaluation import EvaluationError, compute_metrics, evaluate_file
from solution.knowledge_base import load_knowledge_base


ROOT = Path(__file__).resolve().parents[1]


def gold_record(
    *,
    solvable=True,
    is_clear=True,
    technical=False,
    sources=None,
):
    return {
        "input": {},
        "gold": {
            "solvable_by_ai": solvable,
            "is_clear": is_clear,
            "requires_technical_team": technical,
            "relevant_source_ids": [] if sources is None else sources,
        },
    }


def prediction(
    *,
    solvable=True,
    is_clear=True,
    technical=False,
    citations=None,
    cost=0.0,
):
    return {
        "solvable_by_ai": {"value": solvable},
        "clarity": {"is_clear": is_clear},
        "requires_technical_team": technical,
        "citations": [] if citations is None else [{"id": source_id} for source_id in citations],
        "telemetry": {"cost_usd": cost},
    }


class EvaluationTests(unittest.TestCase):
    def test_computes_metrics_with_the_documented_positive_classes(self):
        records = [
            gold_record(solvable=True, is_clear=False, technical=True, sources=["T-1"]),
            gold_record(solvable=False),
            gold_record(sources=["MOD-ONE"]),
            gold_record(is_clear=True, technical=True, sources=["T-4"]),
        ]
        predictions = [
            prediction(solvable=True, is_clear=False, technical=True, citations=["T-1"]),
            prediction(solvable=False, cost=0.02),
            prediction(citations=["NOT-A-SOURCE"], cost=0.01),
            prediction(solvable=False, is_clear=False, citations=["T-4"], cost=0.03),
        ]

        metrics = compute_metrics(records, predictions)

        self.assertEqual(metrics, {
            "solvability_accuracy": 0.75,
            "clarity_f1": 0.6667,
            "technical_routing_f1": 0.6667,
            "citation_hit_rate": 0.6667,
            "avg_cost_usd_per_ticket": 0.015,
        })

    def test_f1_special_cases_and_empty_citation_denominator(self):
        records = [gold_record()]
        predictions = [prediction()]

        metrics = compute_metrics(records, predictions)

        self.assertEqual(metrics["clarity_f1"], 1.0)
        self.assertEqual(metrics["technical_routing_f1"], 1.0)
        self.assertEqual(metrics["citation_hit_rate"], 0.0)

    def test_no_predicted_positive_with_gold_positive_has_zero_f1(self):
        records = [gold_record(is_clear=False, technical=True)]
        predictions = [prediction()]

        metrics = compute_metrics(records, predictions)

        self.assertEqual(metrics["clarity_f1"], 0.0)
        self.assertEqual(metrics["technical_routing_f1"], 0.0)

    def test_rejects_mismatched_record_counts(self):
        with self.assertRaisesRegex(EvaluationError, "same number"):
            compute_metrics([gold_record()], [])

    def test_evaluate_file_writes_schema_valid_metrics_to_new_directory(self):
        knowledge_base = load_knowledge_base(
            ROOT / "data" / "tickets" / "past_tickets.json"
        )
        ticket = {
            "ticket_id": "T-88881",
            "created_at": "2026-12-18T10:00:00Z",
            "client_id": "C-888",
            "subject": "Approval page is unavailable",
            "description": "The approval page does not load after sign in.",
        }
        record = gold_record()
        record["input"] = ticket
        with tempfile.TemporaryDirectory() as temp_dir:
            gold_path = Path(temp_dir) / "gold.json"
            output_path = Path(temp_dir) / "nested" / "metrics.json"
            gold_path.write_text(json.dumps([record]), encoding="utf-8")

            result = evaluate_file(
                gold_path,
                output_path,
                knowledge_base,
                candidate_name="Test Candidate",
            )

            written = json.loads(output_path.read_text(encoding="utf-8"))
            schema = json.loads(
                (ROOT / "data" / "schema" / "metrics.schema.json").read_text(
                    encoding="utf-8"
                )
            )
            from validation.validate_submission import validate

            self.assertEqual(result, written)
            self.assertEqual(validate(written, schema), [])
            self.assertEqual(written["candidate_name"], "Test Candidate")
            self.assertEqual(written["dataset"], "gold.json")
            self.assertEqual(written["n_tickets"], 1)

    def test_refuses_to_overwrite_the_gold_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            gold_path = Path(temp_dir) / "gold.json"
            gold_path.write_text("[]", encoding="utf-8")
            knowledge_base = load_knowledge_base(
                ROOT / "data" / "tickets" / "past_tickets.json"
            )

            with self.assertRaisesRegex(EvaluationError, "must differ"):
                evaluate_file(gold_path, gold_path, knowledge_base)


if __name__ == "__main__":
    unittest.main()
