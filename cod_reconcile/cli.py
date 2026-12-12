"""Command line interface for single-currency cash-on-delivery reconciliation."""

import argparse
import csv
import json
import sys
from pathlib import Path

from .core import amount, read_amounts, reconcile, summarize
from .io import atomic_text, protect_outputs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("orders", type=Path)
    parser.add_argument("settlements", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--summary", type=Path, help="Write a JSON financial summary")
    parser.add_argument("--order-id-column", default="order_id")
    parser.add_argument("--order-amount-column", default="expected_amount")
    parser.add_argument("--settlement-id-column", default="order_id")
    parser.add_argument("--settlement-amount-column", default="received_amount")
    parser.add_argument("--orders-delimiter", default=",")
    parser.add_argument("--settlements-delimiter", default=",")
    parser.add_argument("--decimal-separator", choices=[".", ","], default=".")
    parser.add_argument("--encoding", default="utf-8-sig")
    parser.add_argument("--tolerance", default="0", help="Non-negative dot-decimal match tolerance")
    parser.add_argument(
        "--strict-settlements", action="store_true", help="Reject repeated settlement IDs"
    )
    parser.add_argument("--fail-on-discrepancy", action="store_true")
    args = parser.parse_args(argv)
    try:
        protect_outputs(
            [args.orders, args.settlements],
            [args.output] + ([args.summary] if args.summary else []),
        )
        options = dict(decimal_separator=args.decimal_separator, encoding=args.encoding)
        orders = read_amounts(
            args.orders,
            args.order_amount_column,
            id_column=args.order_id_column,
            delimiter=args.orders_delimiter,
            **options,
        )
        settlements = read_amounts(
            args.settlements,
            args.settlement_amount_column,
            id_column=args.settlement_id_column,
            aggregate=not args.strict_settlements,
            delimiter=args.settlements_delimiter,
            **options,
        )
        rows = reconcile(orders, settlements, tolerance=amount(args.tolerance))
        summary = summarize(rows)
        with atomic_text(args.output) as stream:
            fields = ["order_id", "expected", "received", "difference", "status"]
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        if args.summary:
            with atomic_text(args.summary) as stream:
                json.dump(summary, stream, indent=2)
                stream.write("\n")
        print(f"{len(rows)} orders; {summary['discrepancy_count']} discrepancies")
        return 1 if args.fail_on_discrepancy and summary["discrepancy_count"] else 0
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
