# COD Reconcile

A small, dependency-free Python tool for reconciling cash-on-delivery (COD) order exports with courier settlements. It helps merchants and operations teams identify missing payouts, unexpected settlements, and amount discrepancies without uploading customer data to a remote service.

## Quick start

Requires Python 3.10 or later. Download or clone this repository, then run:

```sh
python cod_reconcile.py sample_orders.csv sample_settlements.csv -o report.csv
```

Input files must contain `order_id,expected_amount` and `order_id,received_amount`, respectively. Both exports must use the same currency and each order ID must be unique. Use fictional or anonymized data for public bug reports.

The result includes `order_id,expected,received,difference,status`. Status is one of `matched`, `amount_mismatch`, `missing_settlement`, or `unexpected_settlement`. Differences are received minus expected, using exact decimal arithmetic. Invalid inputs return exit code 2; discrepancies are reported, not treated as execution errors.

## Development and tests

```sh
python -m unittest -v
```

## Project status and roadmap

This is an initial prototype. It currently supports one settlement record per order, not partial payments or multiple currencies. Future work includes configurable column mappings, installment settlement support, summary reports, and additional courier export formats.

Contributions, bug reports and realistic anonymized CSV examples are welcome. See CONTRIBUTING.md for guidance. Licensed under MIT.
