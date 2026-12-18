import json
import math
from pathlib import Path
from typing import Any

from solution.knowledge_base import KnowledgeBase
from solution.pipeline import TicketInputError, predict_ticket


_GOLD_BOOLEAN_FIELDS = (
    "solvable_by_ai",
    "is_clear",
    "requires_technical_team",
)


class EvaluationError(ValueError):
    """Raised when evaluation input or output data is invalid."""


def compute_metrics(
    gold_records: list[dict[str, Any]],
    predictions: list[dict[str, Any]],
) -> dict[str, float]:
    if not gold_records:
        raise EvaluationError("gold dataset must contain at least one ticket")
    if len(gold_records) != len(predictions):
        raise EvaluationError("gold records and predictions must have the same number of tickets")

    gold_solvable = []
    predicted_solvable = []
    gold_unclear = []
    predicted_unclear = []
    gold_technical = []
    predicted_technical = []
    citation_eligible = 0
    citation_hits = 0
    total_cost = 0.0

    for index, (record, prediction) in enumerate(
        zip(gold_records, predictions),
        start=1,
    ):
        gold = _gold_data(record, index)
        predicted = _prediction_data(prediction, index)

        gold_solvable.append(gold["solvable_by_ai"])
        predicted_solvable.append(predicted["solvable_by_ai"])
        gold_unclear.append(not gold["is_clear"])
        predicted_unclear.append(not predicted["is_clear"])
        gold_technical.append(gold["requires_technical_team"])
        predicted_technical.append(predicted["requires_technical_team"])

        if gold["relevant_source_ids"]:
            citation_eligible += 1
            citation_hits += bool(
                gold["relevant_source_ids"].intersection(predicted["citation_ids"])
            )
        total_cost += predicted["cost_usd"]

    ticket_count = len(gold_records)
    return {
        "solvability_accuracy": round(
            sum(expected == actual for expected, actual in zip(gold_solvable, predicted_solvable))
            / ticket_count,
            4,
        ),
        "clarity_f1": round(_f1(gold_unclear, predicted_unclear), 4),
        "technical_routing_f1": round(
            _f1(gold_technical, predicted_technical),
            4,
        ),
        "citation_hit_rate": round(
            citation_hits / citation_eligible if citation_eligible else 0.0,
            4,
        ),
        "avg_cost_usd_per_ticket": round(total_cost / ticket_count, 4),
    }


def evaluate_file(
    gold_path: str | Path,
    output_path: str | Path,
    knowledge_base: KnowledgeBase,
    *,
    candidate_name: str = "",
) -> dict[str, Any]:
    source_path = Path(gold_path)
    destination_path = Path(output_path)
    if source_path.resolve() == destination_path.resolve():
        raise EvaluationError("gold and metrics output paths must differ")
    if not isinstance(candidate_name, str):
        raise EvaluationError("candidate_name must be a string")

    try:
        content = source_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise EvaluationError(f"cannot read gold dataset at {source_path}: {error}") from error
    try:
        records = json.loads(content)
    except json.JSONDecodeError as error:
        raise EvaluationError(f"gold dataset at {source_path} must contain valid JSON: {error}") from error
    if not isinstance(records, list):
        raise EvaluationError(f"gold dataset at {source_path} must be a JSON array")
    if not records:
        raise EvaluationError("gold dataset must contain at least one ticket")

    predictions = []
    for index, record in enumerate(records, start=1):
        if not isinstance(record, dict) or not isinstance(record.get("input"), dict):
            raise EvaluationError(f"gold record {index} must contain an input ticket object")
        try:
            predictions.append(predict_ticket(record["input"], knowledge_base))
        except TicketInputError as error:
            raise EvaluationError(f"gold record {index} has an invalid input ticket: {error}") from error

    metrics = compute_metrics(records, predictions)
    result = {
        "schema_version": "1.0",
        "candidate_name": candidate_name.strip(),
        "dataset": source_path.name,
        "n_tickets": len(records),
        "metrics": metrics,
    }
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    destination_path.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return result


def _gold_data(record: object, index: int) -> dict[str, Any]:
    if not isinstance(record, dict) or not isinstance(record.get("gold"), dict):
        raise EvaluationError(f"gold record {index} must contain a gold object")
    gold = record["gold"]
    for field in _GOLD_BOOLEAN_FIELDS:
        if not isinstance(gold.get(field), bool):
            raise EvaluationError(f"gold record {index} field {field} must be a boolean")
    source_ids = gold.get("relevant_source_ids")
    if not isinstance(source_ids, list) or not all(
        isinstance(source_id, str) for source_id in source_ids
    ):
        raise EvaluationError(
            f"gold record {index} field relevant_source_ids must be a list of strings"
        )
    return {
        "solvable_by_ai": gold["solvable_by_ai"],
        "is_clear": gold["is_clear"],
        "requires_technical_team": gold["requires_technical_team"],
        "relevant_source_ids": set(source_ids),
    }


def _prediction_data(prediction: object, index: int) -> dict[str, Any]:
    if not isinstance(prediction, dict):
        raise EvaluationError(f"prediction {index} must be an object")

    solvable = prediction.get("solvable_by_ai")
    clarity = prediction.get("clarity")
    if not isinstance(solvable, dict) or not isinstance(solvable.get("value"), bool):
        raise EvaluationError(f"prediction {index} has an invalid solvable_by_ai.value")
    if not isinstance(clarity, dict) or not isinstance(clarity.get("is_clear"), bool):
        raise EvaluationError(f"prediction {index} has an invalid clarity.is_clear")
    technical = prediction.get("requires_technical_team")
    if not isinstance(technical, bool):
        raise EvaluationError(f"prediction {index} has an invalid requires_technical_team")

    citations = prediction.get("citations")
    if not isinstance(citations, list) or not all(
        isinstance(citation, dict) and isinstance(citation.get("id"), str)
        for citation in citations
    ):
        raise EvaluationError(f"prediction {index} has invalid citation IDs")
    telemetry = prediction.get("telemetry")
    cost = telemetry.get("cost_usd") if isinstance(telemetry, dict) else None
    if (
        not isinstance(cost, (int, float))
        or isinstance(cost, bool)
        or not math.isfinite(cost)
        or cost < 0
    ):
        raise EvaluationError(f"prediction {index} has an invalid telemetry.cost_usd")
    return {
        "solvable_by_ai": solvable["value"],
        "is_clear": clarity["is_clear"],
        "requires_technical_team": technical,
        "citation_ids": {citation["id"] for citation in citations},
        "cost_usd": float(cost),
    }


def _f1(gold_positive: list[bool], predicted_positive: list[bool]) -> float:
    true_positive = sum(
        expected and actual
        for expected, actual in zip(gold_positive, predicted_positive)
    )
    false_positive = sum(
        not expected and actual
        for expected, actual in zip(gold_positive, predicted_positive)
    )
    false_negative = sum(
        expected and not actual
        for expected, actual in zip(gold_positive, predicted_positive)
    )
    denominator = 2 * true_positive + false_positive + false_negative
    return 1.0 if denominator == 0 else 2 * true_positive / denominator
