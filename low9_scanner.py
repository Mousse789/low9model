#!/usr/bin/env python3
"""Server daily job entry point (scan the universe -> hits JSON): runs tools/low9/scanner.py with the same arguments."""
import pathlib, runpy

runpy.run_path(str(pathlib.Path(__file__).resolve().parent / "tools" / "low9" / "scanner.py"), run_name="__main__")
