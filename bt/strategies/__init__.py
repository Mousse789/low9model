"""Registered strategies, by name used on the command line, plus ensemble spec files.

`resolve(name)` accepts a registry name (low9, high9, td9), the name of a spec file in
bt/strategies/specs/ (without .json), or a path to a spec file. A spec file holds one
ensemble spec or a list of them (see bt/ensemble.py).
"""
import json
from pathlib import Path

from . import low9
from ..ensemble import Ensemble

SPECS = Path(__file__).resolve().parent / "specs"

REGISTRY = {
    "low9": low9.ALL,                     # TD buy setups, measured as longs
    "high9": low9.HIGH,                   # TD sell setups, measured as shorts
    "td9": low9.ALL + low9.HIGH,
}

def resolve(name):
    if name in REGISTRY:
        return REGISTRY[name]
    path = Path(name) if name.endswith(".json") else SPECS / f"{name}.json"
    if not path.exists():
        known = sorted(REGISTRY) + sorted(p.stem for p in SPECS.glob("*.json"))
        raise SystemExit(f"unknown strategy {name!r}; choose from: {', '.join(known)} or a spec .json path")
    data = json.loads(path.read_text(encoding="utf-8"))
    return [Ensemble.from_spec(s) for s in (data if isinstance(data, list) else [data])]
