"""Command line interface for single-currency cash-on-delivery reconciliation."""

import argparse
import json
import sys
from pathlib import Path

from .core import amount, read_export, reconcile, summarize
from .io import atomic_text, protect_outputs
from .reports import write_report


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
    parser.add_argument("--order-currency-column", default="currency")
    parser.add_argument("--settlement-currency-column", default="currency")
    parser.add_argument("--settlement-transaction-column", help="Column holding unique payment IDs")
    parser.add_argument(
        "--duplicate-transactions",
        choices=["error", "ignore-identical"],
        default="error",
        help="Repeated transaction ID policy; ignored records are counted in JSON",
    )
    parser.add_argument(
        "--currency", help="Expected currency; labels files with no currency column"
    )
    parser.add_argument("--orders-delimiter", default=",")
    parser.add_argument("--settlements-delimiter", default=",")
    parser.add_argument("--decimal-separator", choices=[".", ","], default=".")
    parser.add_argument("--encoding", default="utf-8-sig")
    parser.add_argument("--tolerance", default="0", help="Non-negative dot-decimal match tolerance")
    parser.add_argument(
        "--strict-settlements", action="store_true", help="Reject repeated settlement order IDs"
    )
    parser.add_argument("--fail-on-discrepancy", action="store_true")
    parser.add_argument(
        "--spreadsheet-text-ids",
        action="store_true",
        help="Prefix all output IDs with a tab and quote cells for spreadsheet viewing",
    )
    args = parser.parse_args(argv)
    try:
        protect_outputs(
            [args.orders, args.settlements],
            [args.output] + ([args.summary] if args.summary else []),
        )
        options = dict(
            decimal_separator=args.decimal_separator, encoding=args.encoding, currency=args.currency
        )
        orders = read_export(
            args.orders,
            args.order_amount_column,
            id_column=args.order_id_column,
            delimiter=args.orders_delimiter,
            currency_column=args.order_currency_column,
            **options,
        )
        settlements = read_export(
            args.settlements,
            args.settlement_amount_column,
            id_column=args.settlement_id_column,
            aggregate=not args.strict_settlements,
            delimiter=args.settlements_delimiter,
            currency_column=args.settlement_currency_column,
            transaction_column=args.settlement_transaction_column,
            duplicate_transactions=args.duplicate_transactions,
            **options,
        )
        if orders.currency and settlements.currency and orders.currency != settlements.currency:
            raise ValueError("orders and settlements use conflicting currencies")
        rows = reconcile(orders.amounts, settlements.amounts, tolerance=amount(args.tolerance))
        summary = summarize(rows)
        summary["currency"] = orders.currency or settlements.currency
        summary["settlement_records"] = {
            "input": settlements.input_rows,
            "included": settlements.included_rows,
            "ignored_duplicates": settlements.ignored_duplicate_transactions,
            "transaction_column": args.settlement_transaction_column,
            "duplicate_policy": args.duplicate_transactions
            if args.settlement_transaction_column
            else None,
        }
        with atomic_text(args.output) as stream:
            write_report(rows, stream, spreadsheet_text_ids=args.spreadsheet_text_ids)
        if args.summary:
            with atomic_text(args.summary) as stream:
                json.dump(summary, stream, indent=2)
                stream.write("\n")
        print(f"{len(rows)} orders; {summary['discrepancy_count']} discrepancies")
        return 1 if args.fail_on_discrepancy and summary["discrepancy_count"] else 0
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
