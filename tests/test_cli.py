import subprocess
import sys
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

    def test_unimplemented_command_fails_explicitly(self):
        result = self.run_cli("index", "--tickets", "past_tickets.json")

        self.assertEqual(result.returncode, 2)
        self.assertIn("index command is not implemented yet", result.stderr)


if __name__ == "__main__":
    unittest.main()
