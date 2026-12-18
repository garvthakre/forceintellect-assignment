import json
import tempfile
import unittest
from pathlib import Path

from solution.knowledge_base import KnowledgeBaseError, load_knowledge_base


class KnowledgeBaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.ticket_path = self.root / "data" / "tickets" / "past_tickets.json"
        self.ticket_path.parent.mkdir(parents=True)
        self.module_dir = self.root / "data" / "modules"
        self.module_dir.mkdir(parents=True)
        self.ticket_path.write_text(
            json.dumps(
                [
                    {
                        "ticket_id": "T-10001",
                        "subject": "Posting bill failed",
                        "description": "FIN-AP-217 appears.",
                        "module": "finance",
                        "root_cause": "Closed period.",
                        "solution": "Ask finance to approve.",
                        "resolution_steps": ["Check the date."],
                        "error_codes": ["FIN-AP-217"],
                        "config_keys": [],
                    }
                ]
            ),
            encoding="utf-8",
        )
        for module in ("finance", "inventory", "sales", "procurement", "hr_payroll"):
            (self.module_dir / f"{module}.txt").write_text(
                f"Notes for {module}.", encoding="utf-8"
            )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_loads_ticket_fields_and_module_notes_with_stable_ids(self):
        knowledge_base = load_knowledge_base(self.ticket_path)

        self.assertEqual(len(knowledge_base.tickets), 1)
        ticket = knowledge_base.tickets[0]
        self.assertEqual(ticket.ticket_id, "T-10001")
        self.assertEqual(ticket.error_codes, ("FIN-AP-217",))
        self.assertIn("fin-ap-217", ticket.search_text)
        self.assertEqual(
            [note.note_id for note in knowledge_base.module_notes],
            [
                "MOD-FINANCE",
                "MOD-INVENTORY",
                "MOD-SALES",
                "MOD-PROCUREMENT",
                "MOD-HR_PAYROLL",
            ],
        )
        self.assertEqual(knowledge_base.module_notes[0].content, "Notes for finance.")

    def test_rejects_duplicate_ticket_ids(self):
        tickets = json.loads(self.ticket_path.read_text(encoding="utf-8"))
        self.ticket_path.write_text(json.dumps(tickets * 2), encoding="utf-8")

        with self.assertRaisesRegex(KnowledgeBaseError, "duplicate ticket_id"):
            load_knowledge_base(self.ticket_path)

    def test_rejects_invalid_ticket_document(self):
        self.ticket_path.write_text("{", encoding="utf-8")

        with self.assertRaisesRegex(KnowledgeBaseError, "valid JSON"):
            load_knowledge_base(self.ticket_path)

    def test_refuses_to_index_practice_tickets(self):
        practice_path = self.ticket_path.with_name("practice_tickets.json")
        practice_path.write_text("[]", encoding="utf-8")

        with self.assertRaisesRegex(KnowledgeBaseError, "evaluation-only"):
            load_knowledge_base(practice_path)

    def test_fails_when_a_module_note_is_missing(self):
        (self.module_dir / "sales.txt").unlink()

        with self.assertRaisesRegex(KnowledgeBaseError, "sales.txt"):
            load_knowledge_base(self.ticket_path)


if __name__ == "__main__":
    unittest.main()
