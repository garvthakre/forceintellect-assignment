import json
from pathlib import Path
from typing import Any


_ROLES = {"client", "support", "functional", "developer"}
_VISIBILITIES = {"direct", "manual", "technical_restricted"}
_AUDIENCES = _ROLES


class ViewError(ValueError):
    """Raised when a prediction cannot be safely rendered."""


def build_view(
    prediction: object,
    *,
    role: str,
    user: str | None = None,
    assigned_to: str | None = None,
) -> dict[str, Any]:
    if not isinstance(prediction, dict):
        raise ViewError("prediction must be a JSON object")
    _validate_prediction(prediction)
    if not isinstance(role, str) or role not in _ROLES:
        raise ViewError("role must be client, support, functional, or developer")

    ticket_id = prediction["ticket_id"]
    visibility = prediction["visibility"]
    if visibility == "manual":
        return {
            "ticket_id": ticket_id,
            "visibility": "manual",
            "solution": None,
            "status": "This ticket needs human review.",
        }

    if visibility == "direct":
        return {
            "ticket_id": ticket_id,
            "visibility": "direct",
            "solution": _public_solution(prediction["solution"], role),
        }

    can_view_technical_solution = (
        role == "developer"
        and isinstance(user, str)
        and bool(user)
        and isinstance(assigned_to, str)
        and bool(assigned_to)
        and user == assigned_to
    )
    result = {
        "ticket_id": ticket_id,
        "visibility": "technical_restricted",
        "solution": {
            "summary": (
                "This ticket was escalated to the technical team."
                if role == "client"
                else "This ticket requires technical work; the developer-only fix is restricted."
            ),
            "steps": [],
            "audience": role,
        },
    }
    if can_view_technical_solution:
        result["technical_solution"] = _technical_solution(
            prediction["technical_solution"]
        )
    elif role != "client":
        result["technical_status"] = (
            "Technical work is required. Only the assigned developer can view the fix."
        )
    return result


def view_file(
    predictions_path: str | Path,
    ticket_id: str,
    *,
    role: str,
    user: str | None = None,
    assigned_to: str | None = None,
) -> dict[str, Any]:
    found = None
    seen_ticket_ids = set()
    path = Path(predictions_path)
    with path.open("r", encoding="utf-8") as predictions_file:
        for line_number, line in enumerate(predictions_file, start=1):
            if not line.strip():
                continue
            try:
                prediction = json.loads(line)
            except json.JSONDecodeError as error:
                raise ViewError(
                    f"invalid prediction JSON on line {line_number}: {error}"
                ) from error
            if not isinstance(prediction, dict):
                raise ViewError(f"prediction on line {line_number} must be a JSON object")
            _validate_prediction(prediction, line_number=line_number)
            current_ticket_id = prediction["ticket_id"]
            if current_ticket_id in seen_ticket_ids:
                raise ViewError(f"multiple predictions found for ticket {current_ticket_id}")
            seen_ticket_ids.add(current_ticket_id)
            if current_ticket_id == ticket_id:
                found = prediction

    if found is None:
        raise ViewError(f"ticket {ticket_id} was not found in {path}")
    return build_view(found, role=role, user=user, assigned_to=assigned_to)


def _validate_prediction(
    prediction: dict[str, Any],
    *,
    line_number: int | None = None,
) -> None:
    location = f" on line {line_number}" if line_number is not None else ""
    ticket_id = prediction.get("ticket_id")
    if not isinstance(ticket_id, str) or not ticket_id:
        raise ViewError(f"prediction{location} has no valid ticket_id")

    solvable = prediction.get("solvable_by_ai")
    if not isinstance(solvable, dict) or not isinstance(solvable.get("value"), bool):
        raise ViewError(f"prediction for {ticket_id} has invalid solvable_by_ai data")

    visibility = prediction.get("visibility")
    if not isinstance(visibility, str) or visibility not in _VISIBILITIES:
        raise ViewError(f"prediction for {ticket_id} has invalid visibility")
    requires_technical_team = prediction.get("requires_technical_team")
    if not isinstance(requires_technical_team, bool):
        raise ViewError(f"prediction for {ticket_id} has invalid technical-team status")
    solution = prediction.get("solution")
    technical_solution = prediction.get("technical_solution")

    if visibility == "manual":
        if solvable["value"] or requires_technical_team or solution is not None:
            raise ViewError(f"manual prediction for {ticket_id} is inconsistent")
        if technical_solution is not None:
            raise ViewError(f"manual prediction for {ticket_id} contains restricted data")
        return

    if visibility == "technical_restricted":
        if not solvable["value"] or not requires_technical_team:
            raise ViewError(f"technical visibility for {ticket_id} is inconsistent")
        _validate_solution(solution, ticket_id)
        _validate_technical_solution(technical_solution, ticket_id)
        return

    if not solvable["value"] or requires_technical_team or technical_solution is not None:
        raise ViewError(
            f"direct prediction for {ticket_id} is inconsistent; technical predictions "
            "must use technical_restricted visibility"
        )
    _validate_solution(solution, ticket_id)


def _validate_solution(solution: object, ticket_id: str) -> None:
    if not isinstance(solution, dict):
        raise ViewError(f"prediction for {ticket_id} is missing its public solution")
    if not isinstance(solution.get("summary"), str):
        raise ViewError(f"public solution for {ticket_id} has an invalid summary")
    steps = solution.get("steps")
    if not isinstance(steps, list) or not all(isinstance(step, str) for step in steps):
        raise ViewError(f"public solution for {ticket_id} has invalid steps")
    audience = solution.get("audience")
    if not isinstance(audience, str) or audience not in _AUDIENCES:
        raise ViewError(f"public solution for {ticket_id} has an invalid audience")


def _validate_technical_solution(solution: object, ticket_id: str) -> None:
    if not isinstance(solution, dict):
        raise ViewError(f"technical prediction for {ticket_id} has no restricted solution")
    if not isinstance(solution.get("root_cause_hypothesis"), str):
        raise ViewError(f"technical solution for {ticket_id} has an invalid hypothesis")
    steps = solution.get("fix_steps")
    if not isinstance(steps, list) or not all(isinstance(step, str) for step in steps):
        raise ViewError(f"technical solution for {ticket_id} has invalid fix steps")
    components = solution.get("affected_components", [])
    if not isinstance(components, list) or not all(
        isinstance(component, str) for component in components
    ):
        raise ViewError(f"technical solution for {ticket_id} has invalid components")


def _public_solution(solution: dict[str, Any], role: str) -> dict[str, Any]:
    return {
        "summary": solution["summary"],
        "steps": list(solution["steps"]),
        "audience": role,
    }


def _technical_solution(solution: dict[str, Any]) -> dict[str, Any]:
    result = {
        "root_cause_hypothesis": solution["root_cause_hypothesis"],
        "fix_steps": list(solution["fix_steps"]),
    }
    if "affected_components" in solution:
        result["affected_components"] = list(solution["affected_components"])
    return result
