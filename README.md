# COD Reconcile

Reconcile cash-on-delivery order exports with courier settlement transactions,
locally and with exact decimal arithmetic. Find missing payouts, partial
settlements, unexpected payments and amount differences without uploading data.

Python 3.10+; no runtime dependencies. This is an early release, with tested
single-currency reconciliation. Validate results against your source ledger.

## Install and run

```sh
git clone https://github.com/raouf4wo-alt/cod-reconcile.git
cd cod-reconcile
python -m venv .venv
# Activate .venv using your operating system's instructions.
python -m pip install .
cod-reconcile sample_orders.csv sample_settlements.csv -o report.csv --summary summary.json
```

`python -m cod_reconcile` and the original `python cod_reconcile.py` also work.
The default input columns are `order_id,expected_amount` for orders and
`order_id,received_amount` for settlements. IDs remain strings (including leading
zeros), with surrounding whitespace stripped. Orders must be unique. Repeated
order IDs in the settlement file are **summed by default** in the CLI; use
`--strict-settlements` to reject them. Without transaction IDs, every valid
settlement row is included. Use the explicit transaction checks below when an
export can contain repeated payments.

## Map courier columns

All bundled data is synthetic. This example reconciles partial payments and
comma decimals in independent semicolon-delimited files:

```sh
cod-reconcile examples/orders_mapped.csv examples/settlements_mapped.csv -o report.csv --summary summary.json --order-id-column Reference --order-amount-column Amount --settlement-id-column Tracking --settlement-amount-column Paid --orders-delimiter ";" --settlements-delimiter ";" --decimal-separator ","
```

Expected summary: 4 IDs, 3 discrepancies, expected total 230.00, received total
195.00, shortage 55.00, overpayment 20.00 and net difference -35.00.
No automatic delimiter or number-locale guessing is performed. Input defaults
to UTF-8 with optional BOM; `--encoding` overrides it. Output is UTF-8 CSV.

## Check transaction identities

Map a column containing an ID unique to each payment with
`--settlement-transaction-column transaction_id`. Reusing any transaction ID is
an error by default, even if the repeated row has the same amount. Separate
payments for one order still aggregate normally when their transaction IDs
differ. Use payment IDs, not a bank batch ID shared between several orders.

If the source is known to repeat the same payments across export batches,
`--duplicate-transactions ignore-identical` explicitly includes only the first
occurrence of each transaction ID. A repeated ID must refer to the same trimmed
order ID, numerically exact amount and declared currency; otherwise the run
fails. Other source columns are not part of that financial identity check.
Transaction IDs remain case-sensitive strings and must be present on every
record. Their mapped column must differ from the order, amount and currency
columns. No duplicate rows are ignored unless this option and a transaction
column are supplied.

```sh
cod-reconcile examples/orders_transactions.csv examples/settlements_transactions.csv -o report.csv --summary summary.json --settlement-transaction-column transaction_id --duplicate-transactions ignore-identical
```

This synthetic example has four input settlement records: three included and
one duplicate ignored. Both orders match, with expected/received totals 175.00.
The JSON `settlement_records` object reports `input`, `included`,
`ignored_duplicates`, `transaction_column` and `duplicate_policy`. Counts refer
to parsed data records, excluding headers and blank CSV lines. Without a
transaction mapping the policy is `null` and all valid settlement rows count.
`--strict-settlements` checks order uniqueness after any explicit transaction
de-duplication, so it continues to reject multiple distinct payments per order.

## Reports and financial definitions

CSV fields: `order_id,expected,received,difference,status`. Missing sides are
blank, whereas an explicit zero payment is `0`. Difference = received - expected,
treating an absent side as zero. Status is `matched`, `amount_mismatch`,
`missing_settlement` or `unexpected_settlement`.

The JSON summary includes counts by status, expected and received totals,
net difference, shortage total (sum of all negative differences, made positive)
and overpayment total (sum of all positive differences). Monetary JSON values
are **strings**, preventing binary floating-point conversion. Unexpected
settlements contribute to overpayments; missing settlements contribute to
shortages. A zero net difference does not prove that every order matches.

`--tolerance 0.01` classifies absolute differences up to 0.01 as matched. It
does not alter amounts or exposures. Missing/unexpected IDs stay discrepancies
even if their amount is zero. An empty file with valid headers is accepted.

Amounts are non-negative plain decimals: up to 28 integer digits and six
fractional digits. Thousands separators, scientific notation, NaN and infinity
are rejected. Use one currency per run. Fees, chargebacks, currency conversion
and refunds are not inferred; supply comparable expected and received amounts.

If a `currency` column is present, every record must contain one three-letter
uppercase code and the file must use a single currency. The CLI also rejects
conflicting currencies between the two exports before writing reports.
`--order-currency-column` and `--settlement-currency-column` map other headings.
`--currency DZD` checks explicit values and labels files without a currency
column. CLI JSON summaries record `currency`, or `null` when unknown. Missing
metadata cannot prove consistency: if either export omits it, the caller must
ensure that all amounts are comparable in one currency.

Exit codes: **0** success (including discrepancies), **1** discrepancies with
`--fail-on-discrepancy`, **2** invalid input, arguments or I/O failure. Duplicate
headers, missing/extra fields and broken quoting produce errors with file/line
context. Parsing completes before outputs are written. Each output is replaced
atomically, but CSV + JSON are not a multi-file transaction. Output paths cannot
alias inputs or each other. Do not edit inputs concurrently during a run.

## Spreadsheet presentation

The default CSV preserves exact IDs for programmatic joins. To create a separate
file for spreadsheet viewing, use `--spreadsheet-text-ids`:

```sh
cod-reconcile sample_orders.csv sample_settlements.csv -o spreadsheet-report.csv --spreadsheet-text-ids
```

This mode prefixes **every order ID with a real tab character** and quotes all
CSV fields. It follows the Excel-oriented tab-prefix approach described by
[OWASP](https://community.owasp.org/attacks/CSV_Injection), including IDs that
could otherwise be interpreted as formulas. Amounts, statuses, the JSON summary
and in-memory IDs are unchanged. Retain a canonical export for machine imports:
the added tab is part of the presentation file's data. Spreadsheet applications
and CSV re-saving behavior vary; this is not a universal sanitization guarantee.
Tests validate CSV serialization, not behavior inside Excel or LibreOffice.

## Python API

```python
from decimal import Decimal
from cod_reconcile import read_amounts, reconcile, summarize

orders = read_amounts("sample_orders.csv", "expected_amount")
paid = read_amounts("sample_settlements.csv", "received_amount", aggregate=True)
rows = reconcile(orders, paid, tolerance=Decimal("0.01"))
report = summarize(rows)
print(report["shortage_total"])
```

`read_amounts` keeps its original strict-uniqueness default; opt in to aggregation
explicitly in library calls. `reconcile` accepts mappings of string IDs to
non-negative `Decimal` values and returns sorted dictionaries. Arithmetic uses
an internal 128-digit context with fixed exponent bounds and traps. Caller
Decimal settings and signal flags are preserved, including on return from the API.
Memory usage is proportional to unique order IDs and, when transaction checking
is enabled, unique payment IDs; this is not an external-sort engine.

`read_export(path, amount_column, **options)` returns an `AmountExport` with
`.amounts` and `.currency` when metadata is needed. It accepts all `read_amounts`
options plus `currency_column` (default `currency`) and `currency` (expected code
or label for a file with no currency column). Direct `reconcile` calls accept
plain mappings and rely on the caller to enforce a shared currency.

For transaction checking, `read_export` and `read_amounts` also accept
`transaction_column` and `duplicate_transactions` (`error` or `ignore-identical`).
`AmountExport.input_rows`, `.included_rows` and `.ignored_duplicate_transactions`
expose record counts. `read_amounts` still returns only the amount dictionary.

Aggregated/library totals allow up to 58 integer digits and six fractional
digits; CSV transaction amounts retain the 28-integer-digit bound. Values with
extreme exponents are rejected before conversion to plain decimal text.

## Ecosystem integration

Use [courier-adapters](https://github.com/raouf4wo-alt/courier-adapters) to
standardize exports, [cod-data-validator](https://github.com/raouf4wo-alt/cod-data-validator)
to check order data, [cod-analytics](https://github.com/raouf4wo-alt/cod-analytics)
for delivery/settlement metrics, and [csv-anonymizer](https://github.com/raouf4wo-alt/csv-anonymizer)
to minimize fields before sharing reviewed datasets. These tools are independent
local packages; no real-courier compatibility or adoption is implied.

Install the companion packages from their verified source commits, then run a
reproducible synthetic integration benchmark:

```sh
python -m pip install . "git+https://github.com/raouf4wo-alt/cod-data-validator.git@70b303dfbac70e2185772d101017e93eb2886de6" "git+https://github.com/raouf4wo-alt/csv-anonymizer.git@3f95fee6759879ff5a7316ec163fe444547331b7" "git+https://github.com/raouf4wo-alt/cod-analytics.git@8ac49cbfa358bc5fcf1fbda424d7d0a378994669" "git+https://github.com/raouf4wo-alt/courier-adapters.git@111715523b6e53c832b9e1240afd9d478810c872"
python examples/benchmark_ecosystem.py --rows 100000 --work-dir scratch-integration --report benchmark.json
```

The work directory must be empty. The script creates fictional orders and
partial settlement transactions, then checks validation, grouping, financial
invariants and the structure of pseudonymized output. It reports actual local
timings with their limitations. CI runs it on Linux and retains the JSON result.
It uses a fresh ephemeral HMAC key, which is never saved.

## Development

```sh
python -m pip install -e . build ruff
python -m unittest discover -v
ruff check .
python -m build
```

CI tests Windows/Linux and supported Python versions, lints and builds wheel
and source distributions, then smoke-tests the installed wheel outside the
source checkout. See [CONTRIBUTING.md](CONTRIBUTING.md), [ROADMAP.md](ROADMAP.md)
and the [MIT license](LICENSE). No package-registry publication is implied by
these installation instructions.
