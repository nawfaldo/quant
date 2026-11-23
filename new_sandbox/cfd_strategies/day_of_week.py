"""day_of_week: one strategy (group `calendar`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    TS,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    weekday,
)


def day_of_week_signal(index, bars, ctx, params, _state):
    """A fixed direction on one weekday.

    The weekly counterpart to `seasonality`, and carried for the same reason:
    five days times two directions is ten coin flips and one of them will look
    excellent on any series. It is here so the null control can price how good
    "excellent" has to be, and so that a calendar effect anyone can name is
    measured rather than assumed away.
    """
    if weekday(bars[index][TS]) != params["weekday"]:
        return None
    return 1 if params["side"] == "long" else -1


GROUP = 'calendar'
FAMILY = Family(day_of_week_signal, lambda p, g: {
        "side": ("long", "short"), "weekday": (0, 1, 2, 3, 4), **g["swing"]},
        hold="swing")
