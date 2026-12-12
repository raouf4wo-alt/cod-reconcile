import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from cod_reconcile import main, read_amounts, reconcile


class ReconcileTests(unittest.TestCase):
    def test_statuses_and_exact_decimal(self):
        a = {"1": Decimal("10.10"), "2": Decimal("2.50"), "3": Decimal("3")}
        b = {"1": Decimal("10.10"), "2": Decimal("2.40"), "4": Decimal("5")}
        rows = reconcile(a, b)
        self.assertEqual(
            [r["status"] for r in rows],
            ["matched", "amount_mismatch", "missing_settlement", "unexpected_settlement"],
        )
        self.assertEqual(rows[1]["difference"], Decimal("-0.10"))

    def test_duplicate_and_invalid_amount(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "orders.csv"
            for content in [
                "order_id,expected_amount\na,2\na,3\n",
                "order_id,expected_amount\na,NaN\n",
                "order_id,expected_amount\na,-1\n",
            ]:
                p.write_text(content)
                with self.assertRaises(ValueError):
                    read_amounts(p, "expected_amount")

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b, out = (Path(tmp) / x for x in ("orders.csv", "settlement.csv", "report.csv"))
            a.write_text("order_id,expected_amount\na,1.20\n")
            b.write_text("order_id,received_amount\na,1.10\n")
            self.assertEqual(main([str(a), str(b), "-o", str(out)]), 0)
            self.assertIn("a,1.20,1.10,-0.10,amount_mismatch", out.read_text())
            self.assertEqual(main([str(a), str(b), "-o", str(a)]), 2)


if __name__ == "__main__":
    unittest.main()
