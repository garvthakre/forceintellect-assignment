import json
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


MODULE_NOTE_FILES = (
    ("finance", "MOD-FINANCE", "finance.txt"),
    ("inventory", "MOD-INVENTORY", "inventory.txt"),
    ("sales", "MOD-SALES", "sales.txt"),
    ("procurement", "MOD-PROCUREMENT", "procurement.txt"),
    ("hr_payroll", "MOD-HR_PAYROLL", "hr_payroll.txt"),
)


class KnowledgeBaseError(Exception):
    """Raised when a knowledge-base source is missing or malformed."""


@dataclass(frozen=True)
class HistoricalTicket:
    ticket_id: str
    module: str | None
    error_codes: tuple[str, ...]
    config_keys: tuple[str, ...]
    search_text: str
    fields: Mapping[str, object]


@dataclass(frozen=True)
class ModuleNote:
    module: str
    note_id: str
    path: Path
    content: str


@dataclass(frozen=True)
class KnowledgeBase:
    tickets: tuple[HistoricalTicket, ...]
    module_notes: tuple[ModuleNote, ...]


def load_knowledge_base(
    tickets_path: str | Path,
    modules_path: str | Path | None = None,
) -> KnowledgeBase:
    ticket_file = Path(tickets_path)
    if ticket_file.name.casefold() == "practice_tickets.json":
        raise KnowledgeBaseError("practice tickets are evaluation-only and cannot be indexed")
    if modules_path is None:
        modules_dir = ticket_file.parent.parent / "modules"
    else:
        modules_dir = Path(modules_path)

    tickets = _load_tickets(ticket_file)
    notes = _load_module_notes(modules_dir)
    return KnowledgeBase(tickets=tuple(tickets), module_notes=tuple(notes))


def _load_tickets(path: Path) -> list[HistoricalTicket]:
    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise KnowledgeBaseError(f"cannot read historical tickets at {path}: {error}") from error

    try:
        records = json.loads(content)
    except json.JSONDecodeError as error:
        raise KnowledgeBaseError(f"historical tickets at {path} must contain valid JSON: {error}") from error

    if not isinstance(records, list):
        raise KnowledgeBaseError(f"historical tickets at {path} must be a JSON array")

    tickets = []
    seen_ticket_ids = set()
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise KnowledgeBaseError(f"historical ticket at index {index} must be a JSON object")

        ticket_id = record.get("ticket_id")
        if not isinstance(ticket_id, str) or not ticket_id.strip():
            raise KnowledgeBaseError(f"historical ticket at index {index} has no valid ticket_id")
        if ticket_id in seen_ticket_ids:
            raise KnowledgeBaseError(f"duplicate ticket_id {ticket_id!r} in {path}")
        seen_ticket_ids.add(ticket_id)

        module = record.get("module")
        if module is not None and not isinstance(module, str):
            raise KnowledgeBaseError(f"historical ticket {ticket_id} has an invalid module")
        error_codes = _string_tuple(record, "error_codes", ticket_id)
        config_keys = _string_tuple(record, "config_keys", ticket_id)
        search_fields = (
            "module",
            "subject",
            "description",
            "attachments_text",
            "root_cause",
            "solution",
        )
        search_parts = [
            record[field]
            for field in search_fields
            if isinstance(record.get(field), str)
        ]
        resolution_steps = record.get("resolution_steps", [])
        if not isinstance(resolution_steps, list) or not all(
            isinstance(step, str) for step in resolution_steps
        ):
            raise KnowledgeBaseError(f"historical ticket {ticket_id} has invalid resolution_steps")
        search_parts.extend(resolution_steps)
        search_parts.extend(error_codes)
        search_parts.extend(config_keys)

        tickets.append(
            HistoricalTicket(
                ticket_id=ticket_id,
                module=module,
                error_codes=error_codes,
                config_keys=config_keys,
                search_text=" ".join(search_parts).casefold(),
                fields=dict(record),
            )
        )
    return tickets


def _string_tuple(record: dict[str, object], field: str, ticket_id: str) -> tuple[str, ...]:
    values = record.get(field, [])
    if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
        raise KnowledgeBaseError(f"historical ticket {ticket_id} has invalid {field}")
    return tuple(values)


def _load_module_notes(path: Path) -> list[ModuleNote]:
    notes = []
    for module, note_id, filename in MODULE_NOTE_FILES:
        note_path = path / filename
        try:
            content = note_path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            raise KnowledgeBaseError(f"cannot read module note at {note_path}: {error}") from error
        notes.append(
            ModuleNote(
                module=module,
                note_id=note_id,
                path=note_path,
                content=content,
            )
        )
    return notes
