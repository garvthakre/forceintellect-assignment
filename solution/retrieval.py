import math
import re
from dataclasses import dataclass
from typing import Literal

from solution.knowledge_base import HistoricalTicket, KnowledgeBase, ModuleNote


_ERROR_CODE_PATTERN = re.compile(r"\b[A-Z]{2,8}(?:-[A-Z0-9]+)+\b", re.IGNORECASE)
_MODULE_BY_ERROR_PREFIX = {
    "FIN": "finance",
    "INV": "inventory",
    "SAL": "sales",
    "PRC": "procurement",
    "HR": "hr_payroll",
}
_CONFIG_KEY_PATTERN = re.compile(
    r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b",
    re.IGNORECASE,
)
_WORD_PATTERN = re.compile(r"[a-z0-9]+")
_STOP_WORDS = {
    "a",
    "about",
    "an",
    "and",
    "are",
    "as",
    "at",
    "been",
    "be",
    "by",
    "can",
    "could",
    "do",
    "does",
    "dont",
    "don",
    "for",
    "from",
    "go",
    "have",
    "help",
    "how",
    "into",
    "in",
    "is",
    "it",
    "just",
    "our",
    "of",
    "on",
    "or",
    "pls",
    "please",
    "the",
    "their",
    "to",
    "was",
    "what",
    "when",
    "where",
    "with",
    "yet",
    "wont",
}


@dataclass(frozen=True)
class RetrievedSource:
    source_type: Literal["ticket", "module_note"]
    source_id: str
    relevance: float
    matched_signals: tuple[str, ...]
    source: HistoricalTicket | ModuleNote


@dataclass(frozen=True)
class _Candidate:
    result: RetrievedSource
    priority: int


def retrieve(
    knowledge_base: KnowledgeBase,
    query: str,
    *,
    module: str | None = None,
    limit: int = 5,
) -> list[RetrievedSource]:
    if limit < 1:
        raise ValueError("limit must be at least 1")

    error_codes = {value.casefold() for value in _ERROR_CODE_PATTERN.findall(query)}
    config_keys = {value.casefold() for value in _CONFIG_KEY_PATTERN.findall(query)}
    query_terms = _terms(query)
    documents = _documents(knowledge_base)
    idf = _inverse_document_frequency(documents)
    candidates = []

    for source_type, source_id, source, text, source_module in documents:
        matched_errors = ()
        matched_configs = ()
        matched_module_prefixes = ()
        if isinstance(source, HistoricalTicket):
            matched_errors = tuple(
                sorted(error_codes.intersection(code.casefold() for code in source.error_codes))
            )
            matched_configs = tuple(
                sorted(config_keys.intersection(key.casefold() for key in source.config_keys))
            )
            if module is not None:
                matched_module_prefixes = tuple(
                    sorted(
                        {
                            code.split("-", 1)[0].upper()
                            for code in source.error_codes
                            if _MODULE_BY_ERROR_PREFIX.get(code.split("-", 1)[0].upper())
                            == module.casefold()
                        }
                    )
                )

        keyword_score = _weighted_overlap(query_terms, _terms(text), idf)
        module_match = (
            module is not None
            and isinstance(source, ModuleNote)
            and source_module == module.casefold()
        )
        if (
            not matched_errors
            and not matched_configs
            and keyword_score == 0
            and not module_match
            and not matched_module_prefixes
        ):
            continue

        if matched_errors:
            priority = 3
            relevance = 0.9 + 0.1 * len(matched_errors) / max(1, len(error_codes))
            signals = tuple(f"error_code:{code}" for code in matched_errors)
        elif matched_configs:
            priority = 2
            relevance = 0.8 + 0.1 * len(matched_configs) / max(1, len(config_keys))
            signals = tuple(f"config_key:{key}" for key in matched_configs)
        else:
            priority = 1
            relevance = 0.15 + 0.7 * keyword_score
            signals = ()
            if keyword_score:
                matching_terms = sorted(query_terms.intersection(_terms(text)))
                signals += ("keywords:" + ",".join(matching_terms),)
            if matched_module_prefixes:
                relevance += 0.2
                signals += tuple(
                    f"module_prefix:{prefix}" for prefix in matched_module_prefixes
                )
            if module_match:
                relevance += 0.1
                signals += (f"module:{source_module}",)

        candidates.append(
            _Candidate(
                result=RetrievedSource(
                    source_type=source_type,
                    source_id=source_id,
                    relevance=round(min(relevance, 1.0), 4),
                    matched_signals=signals,
                    source=source,
                ),
                priority=priority,
            )
        )

    candidates.sort(
        key=lambda candidate: (
            -candidate.priority,
            -candidate.result.relevance,
            candidate.result.source_id,
        )
    )
    return [candidate.result for candidate in candidates[:limit]]


def _documents(
    knowledge_base: KnowledgeBase,
) -> list[tuple[str, str, HistoricalTicket | ModuleNote, str, str | None]]:
    documents = [
        ("ticket", ticket.ticket_id, ticket, ticket.search_text, ticket.module)
        for ticket in knowledge_base.tickets
    ]
    documents.extend(
        ("module_note", note.note_id, note, note.content.casefold(), note.module)
        for note in knowledge_base.module_notes
    )
    return documents


def _terms(text: str) -> set[str]:
    terms = set()
    for term in _WORD_PATTERN.findall(text.casefold()):
        if term.endswith("ies") and len(term) > 4:
            term = term[:-3] + "y"
        elif term.endswith("s") and len(term) > 4 and not term.endswith("ss"):
            term = term[:-1]
        if len(term) > 1 and term not in _STOP_WORDS:
            terms.add(term)
    return terms


def _inverse_document_frequency(
    documents: list[tuple[str, str, HistoricalTicket | ModuleNote, str, str | None]],
) -> dict[str, float]:
    document_frequencies: dict[str, int] = {}
    for _, _, _, text, _ in documents:
        for term in _terms(text):
            document_frequencies[term] = document_frequencies.get(term, 0) + 1

    count = len(documents)
    return {
        term: math.log((count + 1) / (frequency + 1)) + 1
        for term, frequency in document_frequencies.items()
    }


def _weighted_overlap(
    query_terms: set[str],
    document_terms: set[str],
    inverse_document_frequency: dict[str, float],
) -> float:
    if not query_terms:
        return 0.0
    total_weight = sum(inverse_document_frequency.get(term, 1.0) for term in query_terms)
    matched_weight = sum(
        inverse_document_frequency.get(term, 1.0)
        for term in query_terms.intersection(document_terms)
    )
    return matched_weight / total_weight
