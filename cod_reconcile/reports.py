"""CSV presentation without changing reconciliation identities or money."""

import csv

FIELDS = ["order_id", "expected", "received", "difference", "status"]


def write_report(rows, stream, *, spreadsheet_text_ids=False):
    """Write canonical CSV, or a separate spreadsheet-oriented representation.

    The opt-in representation quotes every field and prefixes every ID with a
    tab. The tab is real output data, not part of the original ID. Spreadsheet
    interpretation varies; this is not a universal CSV sanitization guarantee.
    """
    quoting = csv.QUOTE_ALL if spreadsheet_text_ids else csv.QUOTE_MINIMAL
    writer = csv.DictWriter(stream, fieldnames=FIELDS, quoting=quoting)
    writer.writeheader()
    for row in rows:
        if spreadsheet_text_ids:
            row = {**row, "order_id": "\t" + row["order_id"]}
        writer.writerow(row)
