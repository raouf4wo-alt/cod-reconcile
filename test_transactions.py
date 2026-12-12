import contextlib
import io
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from cod_reconcile import main, read_amounts, read_export


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def write(self, content, name="paid.csv"):
        path = self.root / name
        path.write_text(content, encoding="utf-8")
        return path

    def test_explicit_transaction_ids_reject_repeated_payments(self):
        path = self.write("order_id,paid,tx\na,60,T1\na,60,T1\na,40,T2\n")
        # Existing aggregation remains unchanged until transaction checking is requested.
        self.assertEqual(read_amounts(path, "paid", aggregate=True), {"a": Decimal(160)})
        with self.assertRaisesRegex(ValueError, "duplicate transaction ID.*line 2"):
            read_export(path, "paid", aggregate=True, transaction_column="tx")

    def test_ignore_identical_is_explicit_counted_and_uses_exact_amounts(self):
        path = self.write(
            "order_id,paid,tx,currency\na,60.00,T1,DZD\na,60.0, T1 ,DZD\na,40,T2,DZD\n"
        )
        result = read_export(
            path,
            "paid",
            aggregate=True,
            transaction_column="tx",
            duplicate_transactions="ignore-identical",
        )
        self.assertEqual(result.amounts, {"a": Decimal("100.00")})
        self.assertEqual(
            (result.input_rows, result.included_rows, result.ignored_duplicate_transactions),
            (3, 2, 1),
        )
        self.assertEqual(result.currency, "DZD")

    def test_reused_transaction_with_conflicting_money_or_order_always_fails(self):
        for record in ["a,61,T1", "b,60,T1"]:
            path = self.write("order_id,paid,tx\na,60,T1\n" + record + "\n")
            for policy in ["error", "ignore-identical"]:
                with (
                    self.subTest(record=record, policy=policy),
                    self.assertRaisesRegex(ValueError, "conflicting transaction ID"),
                ):
                    read_export(
                        path,
                        "paid",
                        aggregate=True,
                        transaction_column="tx",
                        duplicate_transactions=policy,
                    )

    def test_distinct_transactions_with_equal_amounts_are_both_included(self):
        path = self.write("order_id,paid,tx\na,50,T1\na,50,T2\n")
        result = read_export(
            path,
            "paid",
            aggregate=True,
            transaction_column="tx",
            duplicate_transactions="ignore-identical",
        )
        self.assertEqual(result.amounts["a"], Decimal(100))
        self.assertEqual(result.included_rows, 2)
        self.assertEqual(result.ignored_duplicate_transactions, 0)
        # Explicit transaction de-duplication happens before optional order uniqueness.
        strict = self.write("order_id,paid,tx\na,100,T1\na,100,T1\n", "strict.csv")
        self.assertEqual(
            read_amounts(
                strict, "paid", transaction_column="tx", duplicate_transactions="ignore-identical"
            ),
            {"a": Decimal(100)},
        )

    def test_bad_transaction_configuration_and_missing_ids_fail_closed(self):
        path = self.write("order_id,paid,tx\na,1,T1\n")
        for options in [
            {"duplicate_transactions": "ignore-identical"},
            {"duplicate_transactions": "unknown"},
            {"transaction_column": ""},
            {"transaction_column": "order_id"},
        ]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                read_export(path, "paid", **options)
        for content in ["order_id,paid\n", "order_id,paid,tx\na,1, \n"]:
            with self.subTest(content=content), self.assertRaises(ValueError):
                read_export(self.write(content), "paid", transaction_column="tx")

    def test_cli_summary_tracks_included_records_and_errors_preserve_reports(self):
        orders = self.write("order_id,expected_amount\na,100\n", "orders.csv")
        paid = self.write("order_id,received_amount,tx\na,60,T1\na,60,T1\na,40,T2\n")
        output, summary = self.root / "report.csv", self.root / "summary.json"
        args = [str(orders), str(paid), "-o", str(output), "--summary", str(summary)]
        output.write_text("previous report")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(args + ["--settlement-transaction-column", "tx"]), 2)
            self.assertEqual(main(args + ["--duplicate-transactions", "ignore-identical"]), 2)
        self.assertEqual(output.read_text(), "previous report")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(
                main(
                    args
                    + [
                        "--settlement-transaction-column",
                        "tx",
                        "--duplicate-transactions",
                        "ignore-identical",
                    ]
                ),
                0,
            )
        report = json.loads(summary.read_text())
        self.assertEqual(report["received_total"], "100")
        self.assertEqual(report["status_counts"]["matched"], 1)
        self.assertEqual(
            report["settlement_records"],
            {
                "input": 3,
                "included": 2,
                "ignored_duplicates": 1,
                "transaction_column": "tx",
                "duplicate_policy": "ignore-identical",
            },
        )


if __name__ == "__main__":
    unittest.main()
