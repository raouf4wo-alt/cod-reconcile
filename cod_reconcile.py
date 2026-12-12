"""Compatibility entry point. Prefer the installed ``cod-reconcile`` command."""

from cod_reconcile.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
