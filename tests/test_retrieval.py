import unittest
from dataclasses import replace
from pathlib import Path

from solution.knowledge_base import KnowledgeBase, load_knowledge_base
from solution.retrieval import retrieve


ROOT = Path(__file__).resolve().parents[1]


class RetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.knowledge_base = load_knowledge_base(
            ROOT / "data" / "tickets" / "past_tickets.json"
        )

    def test_exact_error_code_outranks_keyword_overlap(self):
        results = retrieve(
            self.knowledge_base,
            "FIN-BANK-014 stock valuation run blocked",
            limit=3,
        )

        self.assertEqual(results[0].source_id, "T-10029")
        self.assertEqual(results[0].source_type, "ticket")
        self.assertIn("error_code:fin-bank-014", results[0].matched_signals)

    def test_exact_config_key_outranks_keyword_overlap(self):
        target = next(
            ticket for ticket in self.knowledge_base.tickets if ticket.ticket_id == "T-10002"
        )
        knowledge_base = KnowledgeBase(
            tickets=tuple(
                replace(ticket, config_keys=("VAL_LOCK",))
                if ticket.ticket_id == target.ticket_id
                else ticket
                for ticket in self.knowledge_base.tickets
            ),
            module_notes=self.knowledge_base.module_notes,
        )

        results = retrieve(
            knowledge_base,
            "val_lock value run blocked",
            limit=3,
        )

        self.assertEqual(results[0].source_id, "T-10002")
        self.assertIn("config_key:val_lock", results[0].matched_signals)

    def test_keyword_search_can_return_the_relevant_module_note(self):
        results = retrieve(
            self.knowledge_base,
            "cash book cancelled payments show cancelled",
            module="finance",
            limit=5,
        )

        finance_note = next(
            result for result in results if result.source_id == "MOD-FINANCE"
        )
        self.assertEqual(finance_note.source_type, "module_note")
        self.assertTrue(finance_note.matched_signals)

    def test_module_code_prefix_supports_misclassified_historical_ticket(self):
        results = retrieve(
            self.knowledge_base,
            "Supplier file refuses parts. Product numbers won't go into our buying upload.",
            module="procurement",
            limit=5,
        )

        supplier_mapping = next(
            result for result in results if result.source_id == "T-10047"
        )
        self.assertIn("module_prefix:PRC", supplier_mapping.matched_signals)

    def test_results_only_reference_loaded_sources(self):
        results = retrieve(
            self.knowledge_base,
            "supplier bill date closed month",
            limit=5,
        )
        known_ids = {ticket.ticket_id for ticket in self.knowledge_base.tickets}
        known_ids.update(note.note_id for note in self.knowledge_base.module_notes)

        self.assertTrue(results)
        self.assertIn("T-10001", {result.source_id for result in results})
        self.assertTrue(all(result.source_id in known_ids for result in results))
        self.assertTrue(all(0 <= result.relevance <= 1 for result in results))

    def test_irrelevant_query_returns_no_fabricated_sources(self):
        results = retrieve(self.knowledge_base, "xqzv jklm 928472")

        self.assertEqual(results, [])

    def test_limit_must_be_positive(self):
        with self.assertRaisesRegex(ValueError, "at least 1"):
            retrieve(self.knowledge_base, "invoice", limit=0)


if __name__ == "__main__":
    unittest.main()
