# Changelog

## Unreleased

- Check financial totals and matching decisions against integer micro-unit
  oracles across deterministic varied exports, shuffled partial payments and
  repeated transactions. Verify that a late conflicting payment preserves both
  existing CLI reports.

## 0.3.0 preview

- Isolate financial arithmetic from caller Decimal exponent limits and traps,
  preserving the caller's settings and flags.

- Validate optional payment IDs before settlement aggregation. Reject duplicate
  or conflicting transaction identities by default; allow explicitly ignoring
  financially identical repeats and include record counts in JSON summaries.

- Add an opt-in spreadsheet presentation mode that quotes CSV cells and prefixes
  IDs with tabs, without altering canonical exports or financial summaries.

## 0.2.0 development series

- Package the original library/CLI and preserve its dictionary API and script entry.
- Configure CSV mappings, delimiters, encoding and decimal separators.
- Aggregate partial settlements with exact amounts; report shortages and
  overpayments separately, with optional matching tolerance.
- Validate CSV structure and declared currency consistency; protect input paths
  and replace each output atomically.
- Publish synthetic integration examples and CI for the five-package ecosystem.

## Original prototype

- Reconcile one settlement per order with fixed column names and unit tests.
