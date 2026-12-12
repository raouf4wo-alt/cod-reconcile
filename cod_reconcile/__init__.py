"""Exact, local reconciliation of single-currency COD exports."""

from .core import read_amounts, reconcile, summarize

__all__ = ["read_amounts", "reconcile", "summarize", "main"]
__version__ = "0.2.0"


def main(argv=None):
    """Run the command line interface (kept for compatibility)."""
    from .cli import main as cli_main

    return cli_main(argv)
