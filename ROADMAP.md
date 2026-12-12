# Roadmap

## 0.3.0 preview

- Explicit payment-ID validation and audited duplicate handling before aggregation.

- Opt-in spreadsheet text-ID presentation, with canonical IDs and JSON financial
  summaries preserved. Application-specific rendering remains outside unit tests.

## Implemented in 0.2.0

- Independent CSV ID/amount mappings, delimiters, encodings and decimal separator.
- Partial settlement aggregation and optional strict uniqueness.
- Exact amounts, match tolerance, detailed CSV and JSON financial summaries.
- Reject mixed/conflicting declared currencies before writing a report.
- Installable package, CLI, automated tests and distribution checks.

## Next

- Reconcile separate currency groups in one run without currency conversion.
- Explicit fee, refund and reversal transaction types with ledger invariants.
- Streaming merge reconciliation for files exceeding available memory.
- Versioned mapping configuration shared with courier-adapters.

Features require synthetic fixtures and documented financial definitions.
There are no claimed users, integrations or external endorsements.
