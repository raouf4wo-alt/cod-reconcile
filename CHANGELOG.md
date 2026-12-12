# Changelog

## Unreleased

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
