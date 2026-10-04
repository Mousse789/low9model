"""Site-wide settings. Paths are absolute so commands work from any directory."""
from pathlib import Path

SITE_NAME = "Market Desk"
TIMEZONE = "America/Los_Angeles"   # timestamps on every page render in this zone

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"           # each tool's latest output: data/<slug>.json
SITE_DIR = ROOT / "site"           # built HTML: index.html + one page per tool
ASSETS = Path(__file__).resolve().parent / "assets"
