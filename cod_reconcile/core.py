"""Financial rules, separate from file and command line concerns."""

import re
from collections import Counter
from decimal import Decimal, localcontext

from .io import read_rows

ZERO = Decimal("0")
STATUSES = ("matched", "amount_mismatch", "missing_settlement", "unexpected_settlement")


def amount(value, *, decimal_separator="."):
    """Parse up to 28 integer and six fractional digits; no grouping/exponents."""
    if decimal_separator not in (".", ","):
        raise ValueError("decimal separator must be a dot or comma")
    text = str(value).strip()
    pattern = rf"[0-9]{{1,28}}(?:{re.escape(decimal_separator)}[0-9]{{1,6}})?"
    if not re.fullmatch(pattern, text):
        raise ValueError("invalid non-negative amount (plain decimal required)")
    return Decimal(text.replace(decimal_separator, "."))


def _checked(values):
    for key, value in values.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError("order IDs must be non-empty strings")
        if not isinstance(value, Decimal) or not value.is_finite() or value < ZERO:
            raise ValueError(f"{key}: amounts must be finite non-negative Decimal values")
        # A total can exceed the per-transaction CSV limit. Keep sufficient
        # headroom for aggregated payments, while bounding precision before
        # formatting to avoid expanding a hostile Decimal exponent.
        if value.adjusted() >= 58 or value.as_tuple().exponent < -6:
            raise ValueError(f"{key}: amount exceeds the supported total precision")


def read_amounts(
    path,
    amount_column,
    *,
    id_column="order_id",
    aggregate=False,
    delimiter=",",
    decimal_separator=".",
    encoding="utf-8-sig",
):
    """Read amounts by ID. Aggregation is opt-in; orders normally stay unique."""
    if decimal_separator not in (".", ","):
        raise ValueError("decimal separator must be a dot or comma")
    if id_column == amount_column:
        raise ValueError("ID and amount columns must differ")
    result = {}
    with localcontext() as ctx:
        ctx.prec = 128
        for line, row in read_rows(
            path, {id_column, amount_column}, delimiter=delimiter, encoding=encoding
        ):
            order_id = row[id_column].strip()
            if not order_id:
                raise ValueError(f"{path}:{line}: missing order_id")
            if not aggregate and order_id in result:
                raise ValueError(f"{path}:{line}: duplicate order_id {order_id!r}")
            try:
                parsed = amount(row[amount_column], decimal_separator=decimal_separator)
            except ValueError as exc:
                raise ValueError(f"{path}:{line}: {exc}") from exc
            result[order_id] = result.get(order_id, ZERO) + parsed
    return result


def reconcile(orders, settlements, *, tolerance=ZERO):
    """Return sorted rows with difference = received - expected.

    Amounts must be finite non-negative Decimals. Tolerance affects the matched
    status only, never the reported amounts or the financial totals.
    """
    _checked(orders)
    _checked(settlements)
    if not isinstance(tolerance, Decimal):
        raise ValueError("tolerance must be a Decimal")
    _checked({"tolerance": tolerance})
    amount(format(tolerance, "f"))
    rows = []
    with localcontext() as ctx:
        ctx.prec = 128
        for order_id in sorted(orders.keys() | settlements.keys()):
            expected, received = orders.get(order_id), settlements.get(order_id)
            difference = (received if received is not None else ZERO) - (
                expected if expected is not None else ZERO
            )
            if expected is None:
                status = "unexpected_settlement"
            elif received is None:
                status = "missing_settlement"
            elif abs(difference) <= tolerance:
                status = "matched"
            else:
                status = "amount_mismatch"
            rows.append(
                dict(
                    order_id=order_id,
                    expected=expected,
                    received=received,
                    difference=difference,
                    status=status,
                )
            )
    return rows


def summarize(rows):
    """Summarize reconciliation rows without offsetting shortages by overpayments."""
    rows = list(rows)
    counts = Counter(row["status"] for row in rows)
    with localcontext() as ctx:
        ctx.prec = 128
        expected = sum((r["expected"] for r in rows if r["expected"] is not None), ZERO)
        received = sum((r["received"] for r in rows if r["received"] is not None), ZERO)
        shortages = sum((-r["difference"] for r in rows if r["difference"] < ZERO), ZERO)
        overpayments = sum((r["difference"] for r in rows if r["difference"] > ZERO), ZERO)
        return {
            "order_count": len(rows),
            "discrepancy_count": len(rows) - counts["matched"],
            "status_counts": {status: counts[status] for status in STATUSES},
            "expected_total": format(expected, "f"),
            "received_total": format(received, "f"),
            "net_difference": format(received - expected, "f"),
            "shortage_total": format(shortages, "f"),
            "overpayment_total": format(overpayments, "f"),
        }
