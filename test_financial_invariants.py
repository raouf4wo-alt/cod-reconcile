"""Independent integer oracles for varied and shuffled merchant exports."""

import contextlib
import csv
import io
import random
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from cod_reconcile import main, read_export, reconcile, summarize

SCALE = 1_000_000


def money(units):
    """Serialize integer micro-units without Decimal arithmetic or binary floats."""
    sign = "-" if units < 0 else ""
    whole, fraction = divmod(abs(units), SCALE)
    return f"{sign}{whole}.{fraction:06d}"


def generated(seed):
    rng = random.Random(seed)
    expected, received = {}, {}
    boundaries = [0, 1, 9_999, 10_000, 1_000_001, 10**34 - 1]
    for index in range(160):
        # Exact IDs include leading zeros and characters requiring CSV quoting.
        order_id = f'00{index:04d};"é\n{seed}'
        invoice = boundaries[index % len(boundaries)]
        invoice = invoice if index < len(boundaries) else rng.randrange(10**18)
        paid = max(0, invoice + rng.choice([-10_001, -10_000, -1, 0, 1, 10_000, 10_001]))
        if index % 5 != 0:
            expected[order_id] = invoice
        if index % 7 != 0:
            received[order_id] = paid
    return rng, expected, received


class FinancialInvariantTests(unittest.TestCase):
    def test_integer_oracle_for_exposure_presence_and_tolerance(self):
        for seed in (0, 11, 203, 4096):
            _, invoices, payments = generated(seed)
            orders = {key: Decimal(money(value)) for key, value in invoices.items()}
            settlements = {key: Decimal(money(value)) for key, value in payments.items()}
            keys = sorted(invoices.keys() | payments.keys())
            deltas = {key: payments.get(key, 0) - invoices.get(key, 0) for key in keys}
            for tolerance in (0, 10_000):
                with self.subTest(seed=seed, tolerance=tolerance):
                    rows = reconcile(orders, settlements, tolerance=Decimal(money(tolerance)))
                    self.assertEqual([row["order_id"] for row in rows], keys)
                    statuses = []
                    for row in rows:
                        key = row["order_id"]
                        self.assertEqual(row["difference"], Decimal(money(deltas[key])))
                        status = (
                            "unexpected_settlement"
                            if key not in invoices
                            else "missing_settlement"
                            if key not in payments
                            else "matched"
                            if abs(deltas[key]) <= tolerance
                            else "amount_mismatch"
                        )
                        statuses.append(status)
                        self.assertEqual(row["status"], status)
                    report = summarize(rows)
                    totals = {
                        "expected_total": sum(invoices.values()),
                        "received_total": sum(payments.values()),
                        "net_difference": sum(payments.values()) - sum(invoices.values()),
                        "shortage_total": -sum(d for d in deltas.values() if d < 0),
                        "overpayment_total": sum(d for d in deltas.values() if d > 0),
                    }
                    for field, units in totals.items():
                        self.assertEqual(Decimal(report[field]), Decimal(money(units)), field)
                    self.assertEqual(report["order_count"], len(keys))
                    self.assertEqual(
                        report["discrepancy_count"], len(keys) - statuses.count("matched")
                    )
                    self.assertEqual(
                        report["status_counts"],
                        {status: statuses.count(status) for status in report["status_counts"]},
                    )

    def test_shuffled_partial_payments_and_replayed_exports_preserve_totals(self):
        for seed in (0, 203):
            rng, _, payments = generated(seed)
            transactions = []
            for index, (order_id, total) in enumerate(payments.items()):
                # Include distinct zero-value payments and repeated amounts. Splitting
                # a payment must preserve money, even across the CSV precision bound.
                first, remainder = divmod(total, 3)
                for part, units in enumerate((first, first, first + remainder, 0)):
                    transactions.append(
                        [order_id, money(units).replace(".", ","), f"T{index}-{part}"]
                    )
            replayed = transactions + transactions[::3]
            rng.shuffle(replayed)
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "localized.csv"
                with path.open("w", encoding="utf-8-sig", newline="") as stream:
                    writer = csv.writer(stream, delimiter=";")
                    writer.writerow(["Commande", "Montant", "Paiement"])
                    writer.writerows(replayed)
                export = read_export(
                    path,
                    "Montant",
                    id_column="Commande",
                    delimiter=";",
                    decimal_separator=",",
                    aggregate=True,
                    transaction_column="Paiement",
                    duplicate_transactions="ignore-identical",
                    currency="DZD",
                )
            with self.subTest(seed=seed):
                self.assertEqual(
                    export.amounts, {key: Decimal(money(v)) for key, v in payments.items()}
                )
                self.assertEqual(export.included_rows, len(transactions))
                self.assertEqual(export.input_rows, len(replayed))
                self.assertEqual(export.ignored_duplicate_transactions, len(transactions[::3]))

    def test_late_conflict_preserves_both_existing_cli_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            orders, paid = root / "orders.csv", root / "paid.csv"
            report, summary = root / "report.csv", root / "summary.json"
            orders.write_text("order_id,expected_amount\n001,100\n", encoding="utf-8")
            with paid.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["order_id", "received_amount", "transaction"])
                writer.writerows(["001", "0.1", f"T{index}"] for index in range(1000))
                writer.writerow(["001", "0.2", "T0"])
            report.write_bytes(b"previous CSV\r\n")
            summary.write_bytes(b'{"previous":true}\n')
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()):
                exit_code = main(
                    [
                        str(orders),
                        str(paid),
                        "-o",
                        str(report),
                        "--summary",
                        str(summary),
                        "--settlement-transaction-column",
                        "transaction",
                        "--duplicate-transactions",
                        "ignore-identical",
                    ]
                )
            self.assertEqual(exit_code, 2)
            self.assertIn("conflicting transaction ID", stderr.getvalue())
            self.assertEqual(report.read_bytes(), b"previous CSV\r\n")
            self.assertEqual(summary.read_bytes(), b'{"previous":true}\n')


if __name__ == "__main__":
    unittest.main()
