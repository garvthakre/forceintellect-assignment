import argparse
import sys
from collections.abc import Sequence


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
    parser.error(f"{arguments.command} command is not implemented yet")
    return 2


if __name__ == "__main__":
    sys.exit(main())
