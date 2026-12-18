import re
from typing import Any

from solution.knowledge_base import HistoricalTicket, KnowledgeBase, ModuleNote
from solution.retrieval import RetrievedSource, retrieve


_ERROR_CODE_PATTERN = re.compile(r"\b([A-Z]{2,8})-[A-Z0-9]+(?:-[A-Z0-9]+)*\b", re.IGNORECASE)
_MODULES = {"finance", "inventory", "sales", "procurement", "hr_payroll"}
_MODULE_BY_PREFIX = {
    "FIN": "finance",
    "INV": "inventory",
    "SAL": "sales",
    "PRC": "procurement",
    "HR": "hr_payroll",
}
_MODULE_TERMS = {
    "finance": (
        "finance", "bank", "cash", "bill", "payment", "ledger", "tax",
        "balance", "statement", "month end", "accounting",
    ),
    "inventory": (
        "inventory", "stock", "item", "warehouse", "shelf", "count",
        "serial", "lot", "label", "expiry", "use-by", "store", "box size",
        "valuation",
    ),
    "sales": (
        "sales", "customer", "order", "coupon", "discount", "delivery",
        "price list", "customer list", "rate",
    ),
    "procurement": (
        "procurement", "supplier", "purchase", "buying", "buyer", "vendor",
        "goods receipt", "ordered", "received",
    ),
    "hr_payroll": (
        "hr", "payroll", "attendance", "employee", "leave", "payslip",
        "salary", "timesheet", "time sheet", "clock file", "pay run",
    ),
}
_STRONG_MODULE_TERMS = {
    "finance": {"bank", "cash", "ledger", "tax", "statement", "month end"},
    "inventory": {"stock", "warehouse", "shelf", "serial", "label", "valuation", "use-by"},
    "sales": {"coupon", "discount", "price list", "customer list"},
    "procurement": {"supplier", "procurement", "buying", "vendor", "goods receipt"},
    "hr_payroll": {
        "payroll", "attendance", "employee", "leave", "payslip", "timesheet",
        "time sheet", "clock file", "pay run",
    },
}
_MANUAL_REQUESTS = (
    (re.compile(r"\btraining\b|\bworkshop\b|\btrain (?:our|the|my) team\b", re.I),
     "Training and workshop requests need a person to scope and arrange them."),
    (re.compile(r"\bquote\b|\bquotation\b|\blicen[cs]e pricing\b|\bprice quote\b", re.I),
     "Pricing and quotation requests need a person to review commercial details."),
    (re.compile(
        r"\b(?:build|create|add|develop)\b.{0,50}\b(?:new feature|feature|report|dashboard|coupon|integration)\b"
        r"|\bnew (?:project|integration|feature|report|dashboard)\b",
        re.I,
    ), "Requests for new features or custom development need a person to assess scope."),
    (re.compile(r"\b(?:hardware|scanner|device physically|broken device)\b", re.I),
     "Hardware issues need a person to coordinate physical support."),
)
_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
    "i", "in", "is", "it", "of", "on", "or", "the", "to", "we", "with",
}


def analyze_ticket(ticket: dict[str, Any], knowledge_base: KnowledgeBase) -> dict[str, Any]:
    query = " ".join(
        str(ticket.get(field) or "")
        for field in ("subject", "description", "attachments_text")
    )
    initial_results = retrieve(knowledge_base, query, limit=5)
    module = _classify_module(ticket, query, initial_results)
    results = _merge_results(
        initial_results,
        retrieve(knowledge_base, query, module=module, limit=5),
    )[:5]
    manual_reason = _manual_reason(query)
    missing_information = _missing_information(ticket)
    is_clear = not missing_information
    relevant_results = _relevant_results(results, module)
    technical_source = (
        _technical_source(relevant_results)
        if manual_reason is None
        else None
    )
    citations = _citations(results, module) if manual_reason is None else []
    similar_ticket_ids = [
        result.source_id
        for result in relevant_results
        if result.source_type == "ticket"
    ]

    if manual_reason is not None:
        solvable = False
        visibility = "manual"
        solution = None
        technical_solution = None
        requires_technical_team = False
        solvability_confidence = 0.95
    elif technical_source is not None:
        solvable = True
        visibility = "technical_restricted"
        solution = {
            "summary": (
                "This issue appears to need technical investigation and has been "
                "escalated to the technical team."
            ),
            "steps": [
                "Wait for the technical team to confirm when it is safe to retry the affected action."
            ],
            "audience": "client",
        }
        technical_solution = _technical_solution(technical_source)
        requires_technical_team = True
        solvability_confidence = 0.8
    else:
        solvable = True
        visibility = "direct"
        solution = _direct_solution(relevant_results, missing_information)
        technical_solution = None
        requires_technical_team = False
        solvability_confidence = 0.8

    return {
        "ticket_id": ticket["ticket_id"],
        "solvable_by_ai": {
            "value": solvable,
            "confidence": solvability_confidence,
            "reason": manual_reason
            or "This ERP support issue can be assessed against the supplied knowledge base.",
        },
        "clarity": {
            "is_clear": is_clear,
            "missing_information": missing_information,
            "suggested_rewrite": _suggested_rewrite(ticket, module, missing_information)
            if not is_clear
            else None,
        },
        "classification": {"module": module},
        "requires_technical_team": requires_technical_team,
        "visibility": visibility,
        "solution": solution,
        "technical_solution": technical_solution,
        "citations": citations,
        "similar_ticket_ids": similar_ticket_ids,
        "confidence": _confidence(relevant_results, is_clear, manual_reason is not None),
        "telemetry": {
            "latency_ms": 0.0,
            "input_tokens": 0,
            "output_tokens": 0,
            "cost_usd": 0.0,
            "model": "deterministic-local-rag",
        },
    }


def _classify_module(
    ticket: dict[str, Any],
    query: str,
    results: list[RetrievedSource],
) -> str:
    for prefix in _ERROR_CODE_PATTERN.findall(query):
        module = _MODULE_BY_PREFIX.get(prefix.upper())
        if module is not None:
            return module

    folded_query = query.casefold()
    module_scores = {}
    for candidate_module, terms in _MODULE_TERMS.items():
        module_scores[candidate_module] = sum(
            _term_count(folded_query, term)
            * (3 if term in _STRONG_MODULE_TERMS[candidate_module] else 1)
            for term in terms
        )
    best_module = max(module_scores, key=module_scores.get)
    if module_scores[best_module] > 0:
        return best_module

    for result in results:
        if result.source_type == "ticket" and result.relevance >= 0.5:
            source_module = result.source.module
            if source_module in _MODULES:
                return source_module

    supplied_module = ticket.get("module")
    if isinstance(supplied_module, str) and supplied_module in _MODULES:
        return supplied_module
    return "other"


def _term_count(text: str, term: str) -> int:
    pattern = re.compile(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])")
    return len(pattern.findall(text))


def _manual_reason(query: str) -> str | None:
    for pattern, reason in _MANUAL_REQUESTS:
        if pattern.search(query):
            return reason
    return None


def _missing_information(ticket: dict[str, Any]) -> list[str]:
    text = " ".join(
        str(ticket.get(field) or "")
        for field in ("subject", "description", "attachments_text")
    ).casefold()
    missing = []

    if re.search(r"\b(?:no|without|don't have|do not have)\b.{0,50}\b(sample|example)\b", text):
        missing.append("a representative sample or example")
    if re.search(r"\b(?:don't have|do not have|missing|no)\b.{0,50}\bclock file\b", text):
        missing.append("the source clock file")
    if re.search(r"\b(?:don't have|do not have|missing|no)\b.{0,50}\b(?:pay|run|processing) status(?:es)?\b", text):
        missing.append("the relevant processing status")
    if re.search(r"\b(?:don't know|do not know|not sure)\b.{0,50}\bwhich\b.{0,40}\b(?:list|setting|selection)\b", text):
        missing.append("which customer list or setting is active")
    if re.search(r"\bstill deciding\b.{0,60}\b(?:topic|number|scope)\b", text):
        missing.append("the requested topic and attendee count")

    if not missing and len(_meaningful_terms(text)) < 4:
        missing.extend(("the exact error or unexpected result", "the affected screen or record"))
    return missing


def _meaningful_terms(text: str) -> set[str]:
    return {
        term
        for term in re.findall(r"[a-z0-9]+", text.casefold())
        if len(term) > 1 and term not in _STOP_WORDS
    }


def _suggested_rewrite(
    ticket: dict[str, Any],
    module: str,
    missing_information: list[str],
) -> str:
    details = "; ".join(missing_information)
    subject = str(ticket.get("subject") or "the issue")
    description = str(ticket.get("description") or "").strip()
    return (
        f"In the {module} module, {subject}: {description} "
        f"Please include {details}."
    )


def _merge_results(*result_sets: list[RetrievedSource]) -> list[RetrievedSource]:
    merged = {}
    for results in result_sets:
        for result in results:
            current = merged.get(result.source_id)
            if current is None or result.relevance > current.relevance:
                merged[result.source_id] = result

    def priority(result: RetrievedSource) -> int:
        if any(signal.startswith("error_code:") for signal in result.matched_signals):
            return 2
        if any(signal.startswith("config_key:") for signal in result.matched_signals):
            return 1
        return 0

    return sorted(
        merged.values(),
        key=lambda result: (-priority(result), -result.relevance, result.source_id),
    )


def _technical_source(results: list[RetrievedSource]) -> RetrievedSource | None:
    for result in results:
        if (
            result.source_type == "ticket"
            and isinstance(result.source, HistoricalTicket)
            and result.source.fields.get("resolved_by_role") == "developer"
        ):
            return result
    return None


def _technical_solution(source: RetrievedSource) -> dict[str, Any]:
    ticket = source.source
    if not isinstance(ticket, HistoricalTicket):
        raise ValueError("technical source must be a historical ticket")
    root_cause = ticket.fields.get("root_cause")
    steps = ticket.fields.get("resolution_steps")
    if not isinstance(root_cause, str) or not root_cause:
        root_cause = "A related historical ticket was resolved by a developer; confirm its cause."
    if not isinstance(steps, list) or not all(isinstance(step, str) for step in steps):
        steps = []
    return {
        "root_cause_hypothesis": root_cause,
        "fix_steps": steps,
        "affected_components": [],
    }


def _citations(results: list[RetrievedSource], module: str) -> list[dict[str, Any]]:
    return [
        {
            "source_type": result.source_type,
            "id": result.source_id,
            "relevance": round(_evidence_relevance(result), 4),
            "quote": None,
        }
        for result in _relevant_results(results, module)
    ]


def _relevant_results(
    results: list[RetrievedSource],
    module: str,
) -> list[RetrievedSource]:
    exact_code_match = any(
        result.source_type == "ticket"
        and any(signal.startswith("error_code:") for signal in result.matched_signals)
        and isinstance(result.source, HistoricalTicket)
        and result.source.module == module
        for result in results
    )
    relevant = []
    for result in results:
        relevance = _evidence_relevance(result)
        if result.source_type == "module_note":
            if not isinstance(result.source, ModuleNote) or result.source.module != module:
                continue
            if relevance <= (0.4 if exact_code_match else 0.48):
                continue
        elif any(signal.startswith("module_prefix:") for signal in result.matched_signals):
            if relevance <= 0.37:
                continue
        elif relevance <= 0.45:
            continue
        if relevance > 0:
            relevant.append(result)
    return relevant


def _evidence_relevance(result: RetrievedSource) -> float:
    relevance = result.relevance
    if any(signal.startswith("module:") for signal in result.matched_signals):
        relevance -= 0.1
    if any(signal.startswith("module_prefix:") for signal in result.matched_signals):
        relevance -= 0.2
    return max(0.0, relevance)


def _direct_solution(
    results: list[RetrievedSource],
    missing_information: list[str],
) -> dict[str, Any]:
    source = next((result for result in results if result.relevance > 0.45), None)
    if source is None:
        summary = (
            "No reliable answer was found in the supplied knowledge base. "
            "Please share more details with the support team."
        )
        steps = ["Provide the missing information so support can investigate."]
    elif isinstance(source.source, HistoricalTicket):
        ticket = source.source
        if ticket.fields.get("resolved_by_role") == "developer":
            summary = (
                "A related historical issue required technical investigation. "
                "Support should review the details before advising on a fix."
            )
            steps = []
            if missing_information:
                steps.append("Please provide: " + "; ".join(missing_information) + ".")
            return {"summary": summary, "steps": steps, "audience": "client"}
        text = ticket.fields.get("solution")
        summary = text if isinstance(text, str) and text.strip() else (
            "A related historical ticket was found, but it does not contain a complete solution."
        )
        raw_steps = ticket.fields.get("resolution_steps")
        steps = raw_steps if isinstance(raw_steps, list) and all(
            isinstance(step, str) for step in raw_steps
        ) else []
    else:
        excerpt = _best_note_excerpt(source.source, results)
        summary = f"Module guidance: {excerpt}" if excerpt else (
            "The module notes contain related guidance; support should confirm the applicable steps."
        )
        steps = []

    if missing_information:
        steps.append("Please provide: " + "; ".join(missing_information) + ".")
    return {"summary": summary, "steps": steps, "audience": "client"}


def _best_note_excerpt(note: ModuleNote, results: list[RetrievedSource]) -> str:
    query_result = next(
        (result for result in results if result.source_id == note.note_id),
        None,
    )
    if query_result is None:
        return ""
    query_terms = _meaningful_terms(" ".join(query_result.matched_signals))
    lines = [
        line.strip().lstrip("- ").strip()
        for line in note.content.splitlines()
        if line.strip()
    ]
    if not lines:
        return ""
    return max(
        lines,
        key=lambda line: len(query_terms.intersection(_meaningful_terms(line))),
    )


def _confidence(
    results: list[RetrievedSource],
    is_clear: bool,
    is_manual: bool,
) -> float:
    if is_manual:
        return 0.9
    best = next(iter(results), None)
    if best is None:
        value = 0.25
    else:
        value = 0.3 + _evidence_relevance(best) * 0.45
        if any(signal.startswith("error_code:") for signal in best.matched_signals):
            value += 0.15
        elif any(signal.startswith("config_key:") for signal in best.matched_signals):
            value += 0.1
    if not is_clear:
        value -= 0.2
    return round(min(0.95, max(0.05, value)), 4)
