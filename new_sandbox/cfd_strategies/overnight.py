"""overnight: one strategy (group `core`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    overnight_signal,
)


GROUP = 'core'
FAMILY = Family(overnight_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "buffer_atr": (0.0, .25),
        "last_entry_minute": g["last"], **g["common"]}, scope="intraday")
