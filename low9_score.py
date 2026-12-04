#!/usr/bin/env python3
"""Server daily job entry point (add the weekly low-9 confidence score): runs tools/low9/score.py with the same arguments."""
import pathlib, runpy

runpy.run_path(str(pathlib.Path(__file__).resolve().parent / "tools" / "low9" / "score.py"), run_name="__main__")
