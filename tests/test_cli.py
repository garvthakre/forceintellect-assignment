import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class CliHelpTests(unittest.TestCase):
    def run_cli(self, *arguments):
        return subprocess.run(
            [sys.executable, "-m", "solution", *arguments],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_root_help_lists_all_commands(self):
        result = self.run_cli("--help")

        self.assertEqual(result.returncode, 0, result.stderr)
        for command in ("index", "predict", "evaluate", "view"):
            self.assertIn(command, result.stdout)

    def test_each_command_help_lists_its_arguments(self):
        expected_arguments = {
            "index": ("--tickets",),
            "predict": ("--input", "--output"),
            "evaluate": ("--gold", "--out"),
            "view": ("--predictions", "--ticket-id", "--role", "--user", "--assigned-to"),
        }

        for command, arguments in expected_arguments.items():
            with self.subTest(command=command):
                result = self.run_cli(command, "--help")

                self.assertEqual(result.returncode, 0, result.stderr)
                for argument in arguments:
                    self.assertIn(argument, result.stdout)

    def test_view_help_lists_supported_roles(self):
        result = self.run_cli("view", "--help")

        self.assertEqual(result.returncode, 0, result.stderr)
        for role in ("client", "support", "functional", "developer"):
            self.assertIn(role, result.stdout)

    def test_index_command_loads_knowledge_base_repeatably(self):
        arguments = ("index", "--tickets", "data/tickets/past_tickets.json")
        first_result = self.run_cli(*arguments)
        second_result = self.run_cli(*arguments)

        self.assertEqual(first_result.returncode, 0, first_result.stderr)
        self.assertEqual(second_result.returncode, 0, second_result.stderr)
        self.assertEqual(first_result.stdout, second_result.stdout)
        self.assertIn("60 historical tickets", first_result.stdout)
        self.assertIn("5 module notes", first_result.stdout)

    def test_predict_command_writes_predictions(self):
        practice_path = ROOT / "data" / "tickets" / "practice_tickets.json"
        ticket = json.loads(practice_path.read_text(encoding="utf-8"))[0]["input"]
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "ticket.jsonl"
            output_path = Path(temp_dir) / "predictions.jsonl"
            input_path.write_text(json.dumps(ticket) + "\n", encoding="utf-8")

            result = self.run_cli(
                "predict",
                "--input",
                str(input_path),
                "--output",
                str(output_path),
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            predictions = output_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(predictions), 1)
            self.assertEqual(json.loads(predictions[0])["ticket_id"], ticket["ticket_id"])

    def test_view_command_uses_cli_viewer_arguments(self):
        prediction = {
            "ticket_id": "T-20003",
            "solvable_by_ai": {"value": True},
            "visibility": "technical_restricted",
            "requires_technical_team": True,
            "solution": {
                "summary": "Escalated to the technical team.",
                "steps": [],
                "audience": "client",
            },
            "technical_solution": {
                "root_cause_hypothesis": "PRIVATE_ROOT_CAUSE",
                "fix_steps": ["PRIVATE_FIX_STEP"],
            },
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            prediction_path = Path(temp_dir) / "predictions.jsonl"
            prediction_path.write_text(json.dumps(prediction) + "\n", encoding="utf-8")

            result = self.run_cli(
                "view",
                "--predictions",
                str(prediction_path),
                "--ticket-id",
                "T-20003",
                "--role",
                "client",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("PRIVATE_FIX_STEP", result.stdout)

            assigned_result = self.run_cli(
                "view",
                "--predictions",
                str(prediction_path),
                "--ticket-id",
                "T-20003",
                "--role",
                "developer",
                "--user",
                "dev_17",
                "--assigned-to",
                "dev_17",
            )
            self.assertEqual(assigned_result.returncode, 0, assigned_result.stderr)
            self.assertIn("PRIVATE_FIX_STEP", assigned_result.stdout)

    def test_evaluate_command_writes_metrics(self):
        ticket = {
            "ticket_id": "T-88882",
            "created_at": "2026-12-18T10:00:00Z",
            "client_id": "C-888",
            "subject": "Approval page is unavailable",
            "description": "The approval page does not load after sign in.",
        }
        gold = [{
            "input": ticket,
            "gold": {
                "solvable_by_ai": True,
                "is_clear": True,
                "module": "other",
                "requires_technical_team": False,
                "relevant_source_ids": [],
                "reference_solution": "A test-only reference answer.",
            },
        }]
        schema_path = ROOT / "data" / "schema" / "metrics.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        from validation.validate_submission import validate

        with tempfile.TemporaryDirectory() as temp_dir:
            gold_path = Path(temp_dir) / "gold.json"
            output_path = Path(temp_dir) / "reports" / "metrics.json"
            gold_path.write_text(json.dumps(gold), encoding="utf-8")

            result = self.run_cli(
                "evaluate",
                "--gold",
                str(gold_path),
                "--out",
                str(output_path),
                "--candidate-name",
                "Test Candidate",
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            metrics = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(validate(metrics, schema), [])
            self.assertEqual(metrics["n_tickets"], 1)
            self.assertEqual(metrics["candidate_name"], "Test Candidate")


if __name__ == "__main__":
    unittest.main()
