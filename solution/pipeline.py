import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from solution.analysis import analyze_ticket
from solution.knowledge_base import KnowledgeBase


_TICKET_ID_PATTERN = re.compile(r"^T-[0-9]{4,6}$")
_INPUT_FIELDS = {
    "ticket_id",
    "created_at",
    "client_id",
    "priority",
    "module",
    "subject",
    "description",
    "attachments_text",
}
_REQUIRED_INPUT_FIELDS = {"ticket_id", "created_at", "client_id", "subject", "description"}
_PRIORITIES = {"P1", "P2", "P3", "P4"}


class TicketInputError(ValueError):
    """Raised when an input record does not match the ticket contract."""


def predict_ticket(ticket: dict[str, Any], knowledge_base: KnowledgeBase) -> dict[str, Any]:
    _validate_ticket_input(ticket)
    started_at = time.perf_counter()
    prediction = analyze_ticket(ticket, knowledge_base)
    prediction["telemetry"]["latency_ms"] = round(
        (time.perf_counter() - started_at) * 1000,
        3,
    )
    return prediction


def predict_file(
    input_path: str | Path,
    output_path: str | Path,
    knowledge_base: KnowledgeBase,
) -> int:
    source_path = Path(input_path)
    destination_path = Path(output_path)
    if source_path.resolve() == destination_path.resolve():
        raise ValueError("input and output paths must be different")

    failed_records = 0
    with source_path.open("r", encoding="utf-8") as source, destination_path.open(
        "w",
        encoding="utf-8",
    ) as destination:
        for line_number, line in enumerate(source, start=1):
            started_at = time.perf_counter()
            ticket = None
            try:
                ticket = json.loads(line)
                _validate_ticket_input(ticket)
                prediction = analyze_ticket(ticket, knowledge_base)
            except (json.JSONDecodeError, TicketInputError) as error:
                failed_records += 1
                ticket_id = _ticket_id_from_value(ticket, line_number)
                print(
                    f"line {line_number} ({ticket_id}): invalid ticket input: {error}",
                    file=sys.stderr,
                )
                prediction = _manual_fallback(ticket_id, str(error))
            except Exception as error:
                failed_records += 1
                ticket_id = _ticket_id_from_value(ticket, line_number)
                print(
                    f"line {line_number} ({ticket_id}): prediction failed: {error}",
                    file=sys.stderr,
                )
                prediction = _manual_fallback(
                    ticket_id,
                    "The ticket could not be processed safely.",
                )

            prediction["telemetry"]["latency_ms"] = round(
                (time.perf_counter() - started_at) * 1000,
                3,
            )
            destination.write(json.dumps(prediction, ensure_ascii=False) + "\n")
    return failed_records


def _validate_ticket_input(value: object) -> None:
    if not isinstance(value, dict):
        raise TicketInputError("each JSONL record must be a JSON object")
    missing = sorted(_REQUIRED_INPUT_FIELDS.difference(value))
    if missing:
        raise TicketInputError("missing required fields: " + ", ".join(missing))
    extra = sorted(set(value).difference(_INPUT_FIELDS))
    if extra:
        raise TicketInputError("unexpected fields: " + ", ".join(extra))

    ticket_id = value.get("ticket_id")
    if not isinstance(ticket_id, str) or not _TICKET_ID_PATTERN.fullmatch(ticket_id):
        raise TicketInputError("ticket_id must match T- followed by 4 to 6 digits")
    for field in ("created_at", "client_id", "subject", "description"):
        if not isinstance(value.get(field), str):
            raise TicketInputError(f"{field} must be a string")

    try:
        created_at = datetime.fromisoformat(value["created_at"].replace("Z", "+00:00"))
    except ValueError as error:
        raise TicketInputError("created_at must be an ISO 8601 date-time") from error
    if created_at.tzinfo is None or created_at.utcoffset() is None:
        raise TicketInputError("created_at must include a timezone")

    priority = value.get("priority")
    if priority is not None and (
        not isinstance(priority, str) or priority not in _PRIORITIES
    ):
        raise TicketInputError("priority must be P1, P2, P3, or P4")
    for field in ("module", "attachments_text"):
        if value.get(field) is not None and not isinstance(value[field], str):
            raise TicketInputError(f"{field} must be a string or null")


def _ticket_id_from_value(value: object, line_number: int) -> str:
    if isinstance(value, dict) and isinstance(value.get("ticket_id"), str):
        return value["ticket_id"]
    return f"INVALID-{line_number:04d}"


def _manual_fallback(ticket_id: str, reason: str) -> dict[str, Any]:
    return {
        "ticket_id": ticket_id,
        "solvable_by_ai": {
            "value": False,
            "confidence": 0.0,
            "reason": "The input could not be processed safely and needs manual review.",
        },
        "clarity": {
            "is_clear": False,
            "missing_information": ["valid ticket fields"],
            "suggested_rewrite": "Resubmit the ticket with valid fields and a clear description.",
        },
        "classification": {"module": "other"},
        "requires_technical_team": False,
        "visibility": "manual",
        "solution": None,
        "technical_solution": None,
        "citations": [],
        "similar_ticket_ids": [],
        "confidence": 0.0,
        "telemetry": {
            "latency_ms": 0.0,
            "input_tokens": 0,
            "output_tokens": 0,
            "cost_usd": 0.0,
            "model": "deterministic-local-rag",
        },
        "debug": {"processing_error": reason[:400]},
    }
