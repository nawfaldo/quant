"""Event-level overround fade (multi-bucket events like daily weather brackets):
when the sum of YES midpoints across mutually exclusive buckets in an event
exceeds `1.0 + min_overround`, sell YES (buy NO) on the most overpriced bucket.
"""
from __future__ import annotations

import numpy as np

from new_sandbox.pm_data import Event
from new_sandbox.pm_engine import PMFamily, PMSignal


def generate(event: Event, params: dict) -> list[PMSignal]:
    if len(event.markets) < 3:
        return []
    min_overround = float(params["min_overround"])
    max_tte = float(params["max_tte_sec"])
    min_tte = float(params["min_tte_sec"])
    min_price = float(params["min_price"])

    # Use timestamps from the first market as the evaluation grid
    ref = event.markets[0]
    in_win = (ref.tte <= max_tte) & (ref.tte >= min_tte)
    eval_idxs = np.flatnonzero(in_win)
    if not len(eval_idxs):
        return []

    # Sample at the first timestamp inside the window where all markets have quotes
    for i in eval_idxs:
        t = int(ref.ts[i])
        mids = []
        bar_idxs = []
        ok = True
        for m in event.markets:
            j = int(np.searchsorted(m.ts, t, side="right")) - 1
            if j < 0 or (t - int(m.ts[j])) > 300:
                ok = False
                break
            mids.append(float(m.mid[j]))
            bar_idxs.append(j)
        if not ok:
            continue
        total_p = sum(mids)
        if total_p >= 1.0 + min_overround:
            # Buy NO on every bucket above min_price (or top-1)
            sigs = []
            for mi, (p, bj) in enumerate(zip(mids, bar_idxs)):
                if min_price <= p <= 0.85:
                    sigs.append(PMSignal(bar=bj, side=-1, market_idx=mi, tag="overround_no"))
            if sigs:
                return sigs
    return []


FAMILY = PMFamily(
    name="event_overround",
    group="structural",
    scope="event",
    generate=generate,
    defaults={
        "min_overround": 0.08,
        "max_tte_sec": 14400.0,
        "min_tte_sec": 600.0,
        "min_price": 0.10,
    },
    grid={
        "min_overround": (0.05, 0.08, 0.12),
        "min_price": (0.10, 0.20),
    },
    description="Event-level overround fade: buy NO across buckets when sum(YES) > 1 + edge",
)
