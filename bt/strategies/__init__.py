"""Registered strategies, by name used on the command line."""
from . import low9

REGISTRY = {
    "low9": low9.ALL,                     # TD buy setups, measured as longs
    "high9": low9.HIGH,                   # TD sell setups, measured as shorts
    "td9": low9.ALL + low9.HIGH,
}
