"""vwap: one strategy (group `core`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    vwap_signal,
)


GROUP = 'core'
FAMILY = Family(vwap_signal, lambda p, g: {
        "direction": ("fade", "follow"), "threshold_atr": (.5, 1.0, 1.5),
        "last_entry_minute": g["last"], **g["common"]}, scope="intraday")
