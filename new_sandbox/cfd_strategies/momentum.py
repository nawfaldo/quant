"""momentum: one strategy (group `core`)."""
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    momentum_signal,
)


GROUP = 'core'
FAMILY = Family(momentum_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "signal_minute": g["signal"],
        "lookback": (p["unit"], 2 * p["unit"]),
        "threshold_atr": (.5, 1.0), **g["common"]})
