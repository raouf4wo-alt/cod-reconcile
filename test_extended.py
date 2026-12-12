import contextlib
import csv
import io
import json
import os
import tempfile
import unittest
from decimal import ROUND_DOWN, Decimal, Inexact, Rounded, Subnormal, localcontext
from pathlib import Path

from cod_reconcile import main, read_amounts, read_export, reconcile, summarize
from cod_reconcile.io import atomic_text


class ExtendedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def write(self, text, name="input.csv"):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_mapping_bom_semicolon_and_partial_payments(self):
        path = self.write("\ufeffReference;Paid\n001;1,10\n001;2,20\n002;0\n")
        result = read_amounts(
            path,
            "Paid",
            id_column="Reference",
            delimiter=";",
            decimal_separator=",",
            aggregate=True,
        )
        self.assertEqual(result, {"001": Decimal("3.30"), "002": Decimal(0)})

    def test_malformed_csv_diagnostics(self):
        for text in [
            "order_id,x,x\na,1,2\n",
            "order_id,x\na,1,2\n",
            "order_id,x\na\n",
            'order_id,x\n"a,1\n',
            "order_id,x\n ,1\n",
            "order_id,x\na,Infinity\n",
            "order_id,x\na,1_000\n",
            "order_id,x\na,1e2\n",
            "order_id,x\na,0.0000001\n",
            ",x\na,1\n",
            "",
        ]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                read_amounts(self.write(text), "x")

    def test_encoding_error_is_value_error(self):
        path = self.write("order_id,x\na,1\n")
        path.write_bytes(b"order_id,x\n\xff,1\n")
        with self.assertRaises(ValueError):
            read_amounts(path, "x")

    def test_invalid_mapping_and_delimiter(self):
        path = self.write("order_id,x\na,1\n")
        for kwargs in [
            {"delimiter": "||"},
            {"decimal_separator": ":"},
            {"id_column": "x"},
            {"encoding": "nonexistent"},
        ]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                read_amounts(path, "x", **kwargs)

    def test_tolerance_and_presence(self):
        rows = reconcile(
            {"a": Decimal("1"), "b": Decimal("0")},
            {"a": Decimal(".99"), "c": Decimal("0")},
            tolerance=Decimal(".01"),
        )
        self.assertEqual(
            [r["status"] for r in rows], ["matched", "missing_settlement", "unexpected_settlement"]
        )
        self.assertEqual(rows[0]["difference"], Decimal("-.01"))

    def test_api_rejects_invalid_money(self):
        for value in [1.0, Decimal("NaN"), Decimal("Infinity"), Decimal("-1")]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                reconcile({"a": value}, {})
        for tolerance in [0.0, Decimal("-1"), Decimal("NaN")]:
            with self.subTest(tolerance=tolerance), self.assertRaises(ValueError):
                reconcile({}, {}, tolerance=tolerance)

    def test_summary_does_not_net_exposure(self):
        rows = reconcile(
            {"a": Decimal("10"), "b": Decimal("10")}, {"a": Decimal("5"), "b": Decimal("15")}
        )
        report = summarize(rows)
        self.assertEqual(report["net_difference"], "0")
        self.assertEqual(report["shortage_total"], "5")
        self.assertEqual(report["overpayment_total"], "5")
        self.assertEqual(report["discrepancy_count"], 2)
        self.assertEqual(summarize([])["expected_total"], "0")

    def test_decimal_context_does_not_round(self):
        with localcontext() as ctx:
            ctx.prec = 2
            path = self.write("order_id,x\na,1234567.12\na,0.01\n")
            values = read_amounts(path, "x", aggregate=True)
            rows = reconcile({"a": Decimal("1234567.14")}, values)
            self.assertEqual(rows[0]["difference"], Decimal("-.01"))
            self.assertEqual(summarize(rows)["received_total"], "1234567.13")

    def test_arithmetic_isolates_caller_exponents_traps_and_flags(self):
        path = self.write("order_id,x\na,12345.000000\n")
        with localcontext() as caller:
            caller.prec, caller.Emin, caller.Emax = 2, -2, 2
            caller.rounding = ROUND_DOWN
            caller.traps[Inexact] = caller.traps[Rounded] = caller.traps[Subnormal] = True
            caller.flags[Inexact] = True
            before = (
                caller.prec,
                caller.Emin,
                caller.Emax,
                caller.rounding,
                dict(caller.traps),
                dict(caller.flags),
            )
            paid = read_amounts(path, "x")
            rows = reconcile({"a": Decimal("12345.000001")}, paid)
            report = summarize(rows)
            self.assertEqual(rows[0]["difference"], Decimal("-0.000001"))
            self.assertEqual(report["shortage_total"], "0.000001")
            self.assertEqual(report["expected_total"], "12345.000001")
            self.assertEqual(
                before,
                (
                    caller.prec,
                    caller.Emin,
                    caller.Emax,
                    caller.rounding,
                    dict(caller.traps),
                    dict(caller.flags),
                ),
            )

    def test_aggregation_can_exceed_transaction_precision(self):
        maximum = "9" * 28
        path = self.write(f"order_id,x\na,{maximum}\na,1\n")
        paid = read_amounts(path, "x", aggregate=True)
        rows = reconcile({"a": Decimal(maximum)}, paid)
        self.assertEqual(rows[0]["difference"], Decimal(1))

    def test_extreme_api_decimal_exponent_is_rejected_without_formatting(self):
        for value in [Decimal("1e999999999"), Decimal("1e-999999999")]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                reconcile({"a": value}, {})
            with self.subTest(tolerance=value), self.assertRaises(ValueError):
                reconcile({}, {}, tolerance=value)

    def test_summary_does_not_round_large_supported_totals(self):
        maximum = Decimal("9" * 58 + ".999999")
        rows = reconcile({"a": maximum, "b": maximum}, {})
        self.assertEqual(summarize(rows)["expected_total"], "1" + "9" * 58 + ".999998")

    def test_export_currency_metadata_and_legacy_dictionary(self):
        path = self.write("order_id,x,currency\n001,2,DZD\n")
        export = read_export(path, "x")
        self.assertEqual(export.currency, "DZD")
        self.assertEqual(export.amounts, {"001": Decimal(2)})
        self.assertIsInstance(read_amounts(path, "x"), dict)
        self.assertIsNone(read_export(self.write("order_id,x\n001,2\n"), "x").currency)

    def test_mixed_invalid_and_conflicting_currency_are_rejected(self):
        for text, options in [
            ("order_id,x,currency\na,1,DZD\nb,2,EUR\n", {}),
            ("order_id,x,currency\na,1,\n", {}),
            ("order_id,x,currency\na,1,dzd\n", {}),
            ("order_id,x,currency\na,1,DZD\n", {"currency": "EUR"}),
            ("order_id,x\n", {"currency": "invalid"}),
        ]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                read_amounts(self.write(text), "x", **options)

    def test_cli_cross_file_currency_conflict_preserves_report(self):
        orders = self.write("order_id,expected_amount,currency\na,1,DZD\n", "orders.csv")
        paid = self.write("order_id,received_amount,currency\na,1,EUR\n", "paid.csv")
        output = self.write("previous report", "report.csv")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main([str(orders), str(paid), "-o", str(output)]), 2)
        self.assertEqual(output.read_text(), "previous report")

    def test_cli_currency_defaults_and_custom_columns(self):
        orders = self.write("order_id,expected_amount,Devise\na,1,DZD\n", "orders.csv")
        paid = self.write("order_id,received_amount\na,1\n", "paid.csv")
        output, summary = self.root / "report.csv", self.root / "summary.json"
        argv = [
            str(orders),
            str(paid),
            "-o",
            str(output),
            "--summary",
            str(summary),
            "--order-currency-column",
            "Devise",
            "--currency",
            "DZD",
        ]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(argv), 0)
        self.assertEqual(json.loads(summary.read_text())["currency"], "DZD")

    def test_cli_aggregation_summary_exit_codes(self):
        orders = self.write("order_id,expected_amount\na,3.30\nb,2\n", "orders.csv")
        settlements = self.write("order_id,received_amount\na,1.10\na,2.20\n", "paid.csv")
        output, summary = self.root / "report.csv", self.root / "summary.json"
        argv = [str(orders), str(settlements), "-o", str(output), "--summary", str(summary)]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(argv), 0)
            self.assertEqual(main(argv + ["--fail-on-discrepancy"]), 1)
        self.assertEqual(json.loads(summary.read_text())["received_total"], "3.30")
        with output.open(newline="") as stream:
            self.assertEqual(list(csv.DictReader(stream))[0]["status"], "matched")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(argv + ["--strict-settlements"]), 2)
            self.assertEqual(
                main([str(orders), str(settlements), "-o", str(output), "--summary", str(output)]),
                2,
            )

    def test_hard_link_input_protection(self):
        orders = self.write("order_id,expected_amount\na,1\n", "orders.csv")
        paid = self.write("order_id,received_amount\na,1\n", "paid.csv")
        alias = self.root / "alias.csv"
        try:
            os.link(orders, alias)
        except OSError as exc:
            self.skipTest(f"Hard links unavailable: {exc}")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main([str(orders), str(paid), "-o", str(alias)]), 2)
        self.assertIn("expected_amount", orders.read_text())

    def test_atomic_output_preserves_previous_file(self):
        path = self.write("previous", "output.csv")
        with self.assertRaises(RuntimeError):
            with atomic_text(path) as stream:
                stream.write("incomplete")
                raise RuntimeError("simulated write failure")
        self.assertEqual(path.read_text(), "previous")
        self.assertEqual(len(list(self.root.iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
