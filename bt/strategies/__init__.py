"""Registered strategies, by name used on the command line."""
from . import low9

REGISTRY = {
    "low9": low9.ALL,
}
