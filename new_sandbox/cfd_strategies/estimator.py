"""estimator: one strategy (group `micro`)."""
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
    present,
)


def estimator_signal(index, bars, ctx, params, _state):
    """Path volatility against close-to-close volatility -- whipping, or gapping.

    Three estimators of one quantity, and their DISAGREEMENT is the reading.
    Close-to-close uses only closes, so a bar that travelled two percent and came
    back counts as zero. Parkinson uses the high-low range and counts it in full.
    Their ratio is therefore how much of the movement was retraced WITHIN bars
    rather than carried between them, and it is high when the market is trading a
    range violently and low when it is gapping and trending.

    Neither ATR nor `trailing_volatility` can express that, because each is only
    one of the two numbers -- ATR IS a range estimator and the volatility IS a
    close-to-close one, and the module has never divided them. `vol_mode` is a
    filter on the second alone, so it admits a violently whipping session and a
    smoothly trending one identically whenever their close-to-close readings
    agree, which is exactly when the difference matters most.

    `estimator` chooses which numerator: Parkinson is pure range, Garman-Klass
    subtracts the body and is therefore the sharper statement of the same thing.
    """
    period = params["period"]
    table = ctx["parkinson" if params["estimator"] == "parkinson"
                else "garman_klass"]
    path = table[period][index]
    close = ctx["close_var"][period][index]
    if not present(path) or not present(close) or close <= 0:
        return None
    if _late(ctx, bars[index], params):
        return None
    ratio = path / close
    whipping = ratio >= params["ratio"]
    if whipping != (params["state"] == "whipping"):
        return None
    lookback = ctx["periods"]["unit"]
    if index < lookback:
        return None
    move = bars[index][C] - bars[index - lookback][C]
    if move == 0:
        return None
    side = 1 if move > 0 else -1
    return -side if params["direction"] == "fade" else side


GROUP = 'micro'
FAMILY = Family(estimator_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "period": p["estimator"],
        "estimator": ("parkinson", "garman_klass"), "ratio": (1.5, 2.5),
        "state": ("whipping", "gapping"), "last_entry_minute": g["last"],
        **g["common"]}, reads=("estimators",))
