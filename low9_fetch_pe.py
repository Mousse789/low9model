#!/usr/bin/env python3
"""Server daily job entry point (add P/E and market cap): runs tools/low9/fetch_pe.py with the same arguments."""
import pathlib, runpy

runpy.run_path(str(pathlib.Path(__file__).resolve().parent / "tools" / "low9" / "fetch_pe.py"), run_name="__main__")
