"""Every tool on the site, in sidebar order. To add one, create tools/<slug>/ and list it here."""
from tools import ai, backtests, low9

TOOLS = [
    low9,
    backtests,
    ai,
]
