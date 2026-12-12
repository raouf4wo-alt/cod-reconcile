"""Reconcile cash-on-delivery orders against courier settlement CSVs."""
import argparse
import csv
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path


def read_amounts(path, amount_column):
    """Read exact amounts indexed by order ID; reject ambiguous input."""
    result = {}
    with open(path, encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        required = {'order_id', amount_column}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f'{path}: expected columns {sorted(required)}')
        for line, row in enumerate(reader, 2):
            order_id = (row['order_id'] or '').strip()
            if not order_id or order_id in result:
                raise ValueError(f'{path}:{line}: missing or duplicate order_id')
            try:
                amount = Decimal((row[amount_column] or '').strip())
                if not amount.is_finite() or amount < 0:
                    raise InvalidOperation
            except InvalidOperation as exc:
                raise ValueError(f'{path}:{line}: invalid non-negative amount') from exc
            result[order_id] = amount
    return result


def reconcile(orders, settlements):
    """Return one result per ID, including missing and unexpected settlements."""
    rows = []
    for order_id in sorted(orders.keys() | settlements.keys()):
        expected = orders.get(order_id)
        received = settlements.get(order_id)
        if expected is None:
            status = 'unexpected_settlement'
        elif received is None:
            status = 'missing_settlement'
        elif expected == received:
            status = 'matched'
        else:
            status = 'amount_mismatch'
        rows.append({'order_id': order_id, 'expected': expected, 'received': received,
                     'difference': (received if received is not None else Decimal(0)) -
                                   (expected if expected is not None else Decimal(0)),
                     'status': status})
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('orders', type=Path, help='CSV with order_id,expected_amount')
    parser.add_argument('settlements', type=Path, help='CSV with order_id,received_amount')
    parser.add_argument('-o', '--output', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.output.resolve() in {args.orders.resolve(), args.settlements.resolve()}:
            raise ValueError('Output must not overwrite an input file')
        rows = reconcile(read_amounts(args.orders, 'expected_amount'),
                         read_amounts(args.settlements, 'received_amount'))
        with args.output.open('w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=['order_id', 'expected', 'received', 'difference', 'status'])
            writer.writeheader()
            writer.writerows(rows)
        print(f'{len(rows)} orders; {sum(r["status"] != "matched" for r in rows)} discrepancies')
        return 0
    except (OSError, ValueError) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
