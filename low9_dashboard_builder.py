#!/usr/bin/env python3
"""Server daily job entry point (build the dashboard HTML): runs tools/low9/dashboard_builder.py with the same arguments."""
import pathlib, runpy

runpy.run_path(str(pathlib.Path(__file__).resolve().parent / "tools" / "low9" / "dashboard_builder.py"), run_name="__main__")
