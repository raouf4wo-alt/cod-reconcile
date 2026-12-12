"""Financial rules, separate from file and command line concerns."""

import re
from collections import Counter
from dataclasses import dataclass
from decimal import (
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    localcontext,
)

from .io import read_rows

ZERO = Decimal("0")
STATUSES = ("matched", "amount_mismatch", "missing_settlement", "unexpected_settlement")
_ARITHMETIC_CONTEXT = Context(
    prec=128,
    rounding=ROUND_HALF_EVEN,
    Emin=-999999,
    Emax=999999,
    capitals=1,
    clamp=0,
    flags=[],
    traps=[InvalidOperation, DivisionByZero, Overflow],
)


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


@dataclass(frozen=True)
class AmountExport:
    """Parsed amounts, validated currency and input/included/ignored record counts."""

    amounts: dict[str, Decimal]
    currency: str | None
    input_rows: int = 0
    included_rows: int = 0
    ignored_duplicate_transactions: int = 0


def read_export(
    path,
    amount_column,
    *,
    id_column="order_id",
    aggregate=False,
    delimiter=",",
    decimal_separator=".",
    encoding="utf-8-sig",
    currency_column="currency",
    currency=None,
    transaction_column=None,
    duplicate_transactions="error",
):
    """Read amounts and optionally validate payment identities before aggregation."""
    if decimal_separator not in (".", ","):
        raise ValueError("decimal separator must be a dot or comma")
    if id_column == amount_column:
        raise ValueError("ID and amount columns must differ")
    if currency_column in (id_column, amount_column):
        raise ValueError("currency, ID and amount columns must differ")
    if currency is not None and (
        not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency)
    ):
        raise ValueError("currency must be a three-letter uppercase code")
    if duplicate_transactions not in ("error", "ignore-identical"):
        raise ValueError("duplicate transaction policy must be error or ignore-identical")
    required = {id_column, amount_column}
    if transaction_column is not None:
        if not isinstance(transaction_column, str) or not transaction_column.strip():
            raise ValueError("transaction column must be a non-empty string")
        if transaction_column in (id_column, amount_column, currency_column):
            raise ValueError("transaction, order ID, amount and currency columns must differ")
        required.add(transaction_column)
    elif duplicate_transactions != "error":
        raise ValueError("ignore-identical requires a transaction column")
    result, transactions = {}, {}
    input_rows = included_rows = ignored_duplicates = 0
    with localcontext(_ARITHMETIC_CONTEXT):
        for line, row in read_rows(path, required, delimiter=delimiter, encoding=encoding):
            input_rows += 1
            if currency_column in row:
                code = row[currency_column].strip()
                if not re.fullmatch(r"[A-Z]{3}", code):
                    raise ValueError(f"{path}:{line}: invalid currency code")
                if currency is not None and code != currency:
                    raise ValueError(f"{path}:{line}: mixed or conflicting currencies")
                currency = code
            order_id = row[id_column].strip()
            if not order_id:
                raise ValueError(f"{path}:{line}: missing order_id")
            try:
                parsed = amount(row[amount_column], decimal_separator=decimal_separator)
            except ValueError as exc:
                raise ValueError(f"{path}:{line}: {exc}") from exc
            if transaction_column is not None:
                transaction_id = row[transaction_column].strip()
                if not transaction_id:
                    raise ValueError(f"{path}:{line}: missing transaction ID")
                fingerprint = (order_id, parsed, currency)
                previous = transactions.get(transaction_id)
                if previous is not None:
                    first_line = previous[3]
                    if previous[:3] != fingerprint:
                        raise ValueError(
                            f"{path}:{line}: conflicting transaction ID first seen on line {first_line}"
                        )
                    if duplicate_transactions == "error":
                        raise ValueError(
                            f"{path}:{line}: duplicate transaction ID first seen on line {first_line}"
                        )
                    ignored_duplicates += 1
                    continue
                transactions[transaction_id] = (*fingerprint, line)
            if not aggregate and order_id in result:
                raise ValueError(f"{path}:{line}: duplicate order_id {order_id!r}")
            result[order_id] = result.get(order_id, ZERO) + parsed
            included_rows += 1
    return AmountExport(result, currency, input_rows, included_rows, ignored_duplicates)


def read_amounts(path, amount_column, **options):
    """Read amounts by ID; preserve the original dictionary-returning API.

    Keyword options are those of read_export, including explicit aggregation,
    column mappings, CSV conventions and optional currency validation.
    """
    return read_export(path, amount_column, **options).amounts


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
    with localcontext(_ARITHMETIC_CONTEXT):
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
    with localcontext(_ARITHMETIC_CONTEXT):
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
