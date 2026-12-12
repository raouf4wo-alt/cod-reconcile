"""Reproducible synthetic integration benchmark; never represents real usage.

Install the five local packages, then run with a dedicated empty work directory:
python benchmark-ecosystem.py --rows 100000 --work-dir scratch --report benchmark.json
"""

import argparse
import csv
import json
import platform
import secrets
import sys
import time
from pathlib import Path

from cod_analytics import analyze_csv
from cod_data_validator import validate_csv
from courier_adapters import CsvAdapter, generic_profile
from csv_anonymizer import anonymize_csv

from cod_reconcile import read_amounts, reconcile, summarize


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=100000)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.rows <= 0 or args.rows % 4:
        parser.error("--rows must be a positive multiple of four")
    args.work_dir.mkdir(parents=True, exist_ok=True)
    if any(args.work_dir.iterdir()):
        parser.error("--work-dir must be empty")
    work = args.work_dir
    source = work / "source.csv"
    fields = [
        "order_id",
        "expected_amount",
        "received_amount",
        "status",
        "currency",
        "courier",
        "region",
        "customer_name",
    ]
    with source.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for index in range(args.rows):
            status = ("delivered", "returned", "pending", "in_transit")[index % 4]
            writer.writerow(
                {
                    "order_id": f"SYN-{index:08d}",
                    "expected_amount": "100.00",
                    "received_amount": "80.00" if status == "delivered" else "0.00",
                    "status": status,
                    "currency": "DZD",
                    "courier": f"synthetic-{index % 3}",
                    "region": f"synthetic-region-{index % 5}",
                    "customer_name": f"SYNTHETIC CUSTOMER {index}",
                }
            )
    stages = []

    def measured(name, function):
        started = time.perf_counter()
        result = function()
        stages.append({"stage": name, "seconds": round(time.perf_counter() - started, 6)})
        return result

    standard = work / "standard.csv"
    count = measured(
        "courier_conversion",
        lambda: CsvAdapter(generic_profile()).convert_csv(source, standard),
    )
    assert count == args.rows
    validation = measured("validation", lambda: validate_csv(standard))
    assert validation.total_count == args.rows and validation.invalid_count == 0
    analytics = measured("analytics", lambda: analyze_csv(standard, group_by=["courier", "region"]))
    assert analytics["overall"]["delivery_rate"] == "0.250000"
    assert analytics["overall"]["return_rate"] == "0.500000"
    assert analytics["overall"]["settlement_rate"] == "0.800000"
    delivered_count = args.rows // 4
    assert analytics["overall"]["outstanding_cod"] == f"{delivered_count * 20}.00"
    assert sum(g["metrics"]["order_count"] for g in analytics["groups"]) == args.rows

    orders, settlements = work / "orders.csv", work / "settlement-transactions.csv"
    with (
        orders.open("w", encoding="utf-8", newline="") as order_file,
        settlements.open("w", encoding="utf-8", newline="") as paid_file,
    ):
        order_writer = csv.writer(order_file)
        paid_writer = csv.writer(paid_file)
        order_writer.writerow(["order_id", "expected_amount"])
        paid_writer.writerow(["order_id", "received_amount"])
        for index in range(0, args.rows, 4):
            order_id = f"SYN-{index:08d}"
            order_writer.writerow([order_id, "100.00"])
            paid_writer.writerow([order_id, "30.00"])
            paid_writer.writerow([order_id, "50.00"])

    def reconcile_exports():
        expected = read_amounts(orders, "expected_amount")
        received = read_amounts(settlements, "received_amount", aggregate=True)
        return summarize(reconcile(expected, received))

    financial = measured("partial_settlement_reconciliation", reconcile_exports)
    assert financial["shortage_total"] == f"{delivered_count * 20}.00"
    assert financial["status_counts"]["amount_mismatch"] == delivered_count
    assert financial["expected_total"] == f"{delivered_count * 100}.00"
    policy = {
        "order_id": "hmac",
        "expected_amount": "keep",
        "received_amount": "keep",
        "status": "keep",
        "currency": "keep",
        "courier": "keep",
        "region": "drop",
    }
    minimized = work / "minimized.csv"
    count = measured(
        "keyed_pseudonymization",
        lambda: anonymize_csv(standard, minimized, policy, key=secrets.token_bytes(32)),
    )
    assert count == args.rows
    with minimized.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            assert len(row["order_id"]) == 64
            assert "region" not in row and "customer_name" not in row
    report = {
        "synthetic_only": True,
        "rows": args.rows,
        "delivered_orders": delivered_count,
        "settlement_transactions": delivered_count * 2,
        "source_bytes": source.stat().st_size,
        "python": sys.version,
        "platform": platform.platform(),
        "stages": stages,
        "financial_invariants": "passed",
        "metric_invariants": "passed",
        "privacy_structure_checks": "passed",
        "limitations": "One local run; wall-clock timings exclude fixture generation and final output inspection. Not a scalability guarantee or real customer usage.",
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
