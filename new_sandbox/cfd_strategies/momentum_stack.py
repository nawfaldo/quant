"""momentum_stack: one strategy (group `fusion`)."""
import math
from new_sandbox.cfd_symbol_window_tf import (  # noqa: F401
    C,
)
from new_sandbox.cfd_context import (  # noqa: F401
    Family,
    _late,
)


def momentum_stack_signal(index, bars, ctx, params, _state):
    """Three horizons of momentum, weighted by how UNUSUAL each one is.

    `nested` scored +108% on BTC and +43% on ETHUSD on its `aligned`/`momentum`
    cell and is the highest single reading in the study -- and it compares two
    horizons and counts agreement as a boolean. `multi_horizon_trend` votes over
    three and is daily-only. Both throw away magnitude: a 0.1-sigma move and a
    3-sigma move are the same vote.

    This standardises each horizon's return by that horizon's own dispersion and
    sums the three z-scores. So it fires on a bar where one horizon is
    overwhelming and the other two are mildly against -- which is a REFUSAL for
    both voting families and, in the sample, the state after a genuine break --
    and it refuses a bar where all three agree feebly, which both voting
    families take at full size. The disagreement is in both directions, which is
    what stops it being a filter on either.

    Standardising is also what makes summing legal at all: a three-session
    return and a twenty-session return have different variances, so adding them
    raw would make the longest horizon the only one that mattered and would
    quietly reduce this to a one-horizon rule.
    """
    if _late(ctx, bars[index], params):
        return None
    # THE SCORE IGNORES `params` (only the threshold and direction below read
    # them), so it is computed once per bar per worker and reused by every
    # trial: at 15m the 20-unit window is ~3,800 closes, and recomputing it on
    # every bar of all 576 trials was 62% of a whole cfd select (2026-10-31).
    cache = ctx.get("_momentum_stack_score")
    if cache is None or cache[0] is not bars:
        cache = ctx["_momentum_stack_score"] = (bars, {})
    memo = cache[1]
    if index in memo:
        score = memo[index]
    else:
        score = memo[index] = _momentum_stack_score(index, bars, ctx)
    if score is None:
        return None
    threshold = params["threshold"]
    side = 1 if score >= threshold else -1 if score <= -threshold else None
    if side is None:
        return None
    return -side if params["direction"] == "fade" else side


def _momentum_stack_score(index, bars, ctx):
    """`momentum_stack`'s summed z-score at `index`, or None (no reading)."""
    close = bars[index][C]
    if close <= 0:
        return None
    score = 0.0
    for span in (ctx["periods"]["unit"], 5 * ctx["periods"]["unit"],
                 20 * ctx["periods"]["unit"]):
        if index < 2 * span:
            return None
        before = bars[index - span][C]
        if before <= 0:
            return None
        move = close - before
        # The dispersion of CLOSES over twice the horizon, TWO-PASS over the
        # window itself. It used to come from the prefix sums (`prefix_sum`,
        # `prefix_square`), and that is catastrophic cancellation: the squared
        # sums reach ~1e9 on USDJPY, so a 2-bar variance near 4e-5 carried
        # ~0.3% noise that depended on WHERE THE SERIES STARTED. A score of
        # 2.995 then crossed 3.0 or not by accident, and a live engine, whose
        # history starts elsewhere, disagreed with the backtest on exactly
        # those bars (2026-10-12, porting `usdjpy:momentum_stack@30m-barlb-off`).
        # The window is at most 40 closes, so the direct sums cost nothing.
        start = index + 1 - 2 * span
        count = 2 * span
        total = 0.0
        for bar in bars[start:index + 1]:
            total += bar[C]
        mean = total / count
        variance = 0.0
        for bar in bars[start:index + 1]:
            variance += (bar[C] - mean) * (bar[C] - mean)
        variance /= count
        if variance <= 1e-12:
            return None
        score += move / math.sqrt(variance)
    return score


GROUP = 'fusion'
FAMILY = Family(momentum_stack_signal, lambda p, g: {
        "direction": ("breakout", "fade"), "threshold": (1.5, 3.0),
        "last_entry_minute": g["last"], **g["common"]}, reads=("prefix",))
