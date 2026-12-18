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

    def test_unimplemented_commands_fail_explicitly(self):
        for command, arguments in (
            ("evaluate", ("--gold", "gold.json", "--out", "metrics.json")),
            (
                "view",
                (
                    "--predictions",
                    "predictions.jsonl",
                    "--ticket-id",
                    "T-90001",
                    "--role",
                    "client",
                ),
            ),
        ):
            with self.subTest(command=command):
                result = self.run_cli(command, *arguments)

                self.assertEqual(result.returncode, 2)
                self.assertIn(f"{command} command is not implemented yet", result.stderr)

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


if __name__ == "__main__":
    unittest.main()
