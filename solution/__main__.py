import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from solution.access_control import ViewError, view_file
from solution.evaluation import evaluate_file
from solution.knowledge_base import KnowledgeBaseError, load_knowledge_base
from solution.pipeline import predict_file


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m solution",
        description="Local ERP support-ticket assistant.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    index_parser = commands.add_parser("index", help="Build the knowledge-base index.")
    index_parser.add_argument("--tickets", required=True, metavar="PATH")

    predict_parser = commands.add_parser("predict", help="Generate ticket predictions.")
    predict_parser.add_argument("--input", required=True, metavar="PATH")
    predict_parser.add_argument("--output", required=True, metavar="PATH")

    evaluate_parser = commands.add_parser("evaluate", help="Evaluate predictions against labeled tickets.")
    evaluate_parser.add_argument("--gold", required=True, metavar="PATH")
    evaluate_parser.add_argument("--out", required=True, metavar="PATH")
    evaluate_parser.add_argument("--candidate-name", default="", metavar="NAME")

    view_parser = commands.add_parser("view", help="Show a prediction to a specific viewer.")
    view_parser.add_argument("--predictions", required=True, metavar="PATH")
    view_parser.add_argument("--ticket-id", required=True, metavar="ID")
    view_parser.add_argument(
        "--role",
        required=True,
        choices=("client", "support", "functional", "developer"),
    )
    view_parser.add_argument("--user", metavar="USER")
    view_parser.add_argument("--assigned-to", metavar="USER")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    arguments = parser.parse_args(argv)
    if arguments.command == "index":
        try:
            knowledge_base = load_knowledge_base(arguments.tickets)
        except KnowledgeBaseError as error:
            parser.error(str(error))
        print(
            "Knowledge base ready: "
            f"{len(knowledge_base.tickets)} historical tickets and "
            f"{len(knowledge_base.module_notes)} module notes. "
            "No persistent index is needed."
        )
        return 0
    if arguments.command == "predict":
        tickets_path = Path(__file__).resolve().parents[1] / "data" / "tickets" / "past_tickets.json"
        try:
            knowledge_base = load_knowledge_base(tickets_path)
            failed_records = predict_file(
                arguments.input,
                arguments.output,
                knowledge_base,
            )
        except (KnowledgeBaseError, OSError, ValueError) as error:
            parser.error(str(error))
        return 1 if failed_records else 0
    if arguments.command == "evaluate":
        tickets_path = Path(__file__).resolve().parents[1] / "data" / "tickets" / "past_tickets.json"
        try:
            knowledge_base = load_knowledge_base(tickets_path)
            result = evaluate_file(
                arguments.gold,
                arguments.out,
                knowledge_base,
                candidate_name=arguments.candidate_name,
            )
        except (KnowledgeBaseError, OSError, ValueError) as error:
            parser.error(str(error))
        print(
            f"Wrote metrics for {result['n_tickets']} tickets "
            f"to {arguments.out}"
        )
        return 0
    if arguments.command == "view":
        try:
            viewer_output = view_file(
                arguments.predictions,
                arguments.ticket_id,
                role=arguments.role,
                user=arguments.user,
                assigned_to=arguments.assigned_to,
            )
        except (OSError, ViewError) as error:
            parser.error(str(error))
        print(json.dumps(viewer_output, ensure_ascii=False))
        return 0
    parser.error(f"{arguments.command} command is not implemented yet")
    return 2


if __name__ == "__main__":
    sys.exit(main())
