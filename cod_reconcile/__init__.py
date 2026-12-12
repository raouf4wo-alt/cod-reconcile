"""Exact, local reconciliation of single-currency COD exports."""

from .core import AmountExport, read_amounts, read_export, reconcile, summarize

__all__ = ["AmountExport", "read_amounts", "read_export", "reconcile", "summarize", "main"]
__version__ = "0.3.0"


def main(argv=None):
    """Run the command line interface (kept for compatibility)."""
    from .cli import main as cli_main

    return cli_main(argv)
