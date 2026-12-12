import contextlib
import csv
import io
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from cod_reconcile import main, reconcile
from cod_reconcile.reports import write_report


class ReportTests(unittest.TestCase):
    def rows(self):
        ids = [
            "00123",
            "=1+1",
            "+1+1",
            "-1+1",
            "@SUM(1,1)",
            "＝1+1",
            'normal,"quoted"\nID',
            "SYN-é-طلب",
        ]
        orders = {key: Decimal("10.00") for key in ids}
        paid = {key: Decimal("9.00") for key in ids}
        return reconcile(orders, paid)

    def test_default_csv_roundtrips_original_ids(self):
        rows = self.rows()
        stream = io.StringIO(newline="")
        write_report(rows, stream)
        stream.seek(0)
        output = list(csv.DictReader(stream))
        self.assertEqual([r["order_id"] for r in output], [r["order_id"] for r in rows])
        self.assertTrue(all(r["difference"] == "-1.00" for r in output))

    def test_spreadsheet_mode_quotes_and_prefixes_without_mutating_records(self):
        rows = self.rows()
        original = [dict(row) for row in rows]
        stream = io.StringIO(newline="")
        write_report(rows, stream, spreadsheet_text_ids=True)
        self.assertIn('"\t=1+1"', stream.getvalue())
        self.assertIn('"\t@SUM(1,1)"', stream.getvalue())
        self.assertTrue(stream.getvalue().startswith('"order_id","expected"'))
        stream.seek(0)
        output = list(csv.DictReader(stream))
        self.assertEqual([r["order_id"] for r in output], ["\t" + r["order_id"] for r in rows])
        self.assertTrue(all(r["difference"] == "-1.00" for r in output))
        self.assertEqual(rows, original)

    def test_cli_mode_preserves_summary_and_canonical_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            orders, paid = root / "orders.csv", root / "paid.csv"
            orders.write_text("order_id,expected_amount\n=1+1,10.00\n00123,2.00\n")
            paid.write_text("order_id,received_amount\n=1+1,9.00\n00123,2.00\n")
            canonical, spreadsheet = root / "canonical.csv", root / "spreadsheet.csv"
            first, second = root / "canonical.json", root / "spreadsheet.json"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main([str(orders), str(paid), "-o", str(canonical), "--summary", str(first)]), 0
                )
                self.assertEqual(
                    main(
                        [
                            str(orders),
                            str(paid),
                            "-o",
                            str(spreadsheet),
                            "--summary",
                            str(second),
                            "--spreadsheet-text-ids",
                        ]
                    ),
                    0,
                )
            self.assertEqual(json.loads(first.read_text()), json.loads(second.read_text()))
            with canonical.open(newline="") as stream:
                self.assertEqual([r["order_id"] for r in csv.DictReader(stream)], ["00123", "=1+1"])
            with spreadsheet.open(newline="") as stream:
                self.assertEqual(
                    [r["order_id"] for r in csv.DictReader(stream)], ["\t00123", "\t=1+1"]
                )


if __name__ == "__main__":
    unittest.main()
