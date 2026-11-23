"""strategies_2: strategies built on published research, one file each.

Run with CFD_STRATEGIES=strategies_2 (the default package, `cfd_strategies`,
is untouched and its results folder is never written to):

    CFD_STRATEGIES=strategies_2 py -m new_sandbox.cfd_engine walkforward \
        --broker fundednext --symbols xauusd --bar-minutes 30 --window rth

Each file names its paper(s), the rule as published, and the improvement made
on it. All of them are event strategies (`creator_family`): their exits are the
engine's own (`time_N`, the session close) or a pure function of the bar, so
the shift test can replay them on other days and clock times.
"""
import importlib

NAMES = ('noise_area', 'eod_momentum', 'vwap_trend', 'orb_in_play',
         'fix_runup', 'fix_reversal', 'overnight_drift', 'news_drift',
         'tsmom_session', 'slot_seasonality', 'turn_of_month', 'range_expansion_2',
         'range_exhaustion_2', 'volatility_breakout_2', 'failed_break_2', 'trap_2',
         'volume_thrust_2', 'squeeze_2', 'value_area_2', 'break_retest_2',
         'donchian_close_2', 'dip_buy_2', 'tsmom_swing', 'donchian_swing_2',
         'dip_buy_swing', 'overnight_hold', 'gap_reversal', 'asia_range_breakout',
         'round_number', 'gold_fix_momentum', 'shock_reversal', 'vwap_pullback',
         'prior_window_momentum', 'lunch_range_breakout',
         'home_hours', 'gold_session_drift', 'slot_seasonality_2')

FAMILIES = {}
for _name in NAMES:
    _mod = importlib.import_module(f"{__name__}.{_name}")
    _mod.FAMILY.group = _mod.GROUP
    FAMILIES[_name] = _mod.FAMILY

#: What the engine reads off a strategy package (same names as `cfd_strategies`).
CREATOR = frozenset(n for n, f in FAMILIES.items() if f.creator)
EVENT_FAMILIES = {n: f.compute for n, f in FAMILIES.items() if f.compute is not None}
VECTOR_FIRES = {n: f.fires for n, f in FAMILIES.items() if f.fires is not None}
SOCIAL_EXIT_SIGNALS = {n: f.exit_signal for n, f in FAMILIES.items()
                       if f.exit_signal is not None}

GROUPS = {}
for _name, _family in FAMILIES.items():
    GROUPS[_family.group] = GROUPS.get(_family.group, ()) + (_name,)
#: `--groups batch1` / `--groups batch2`: the first eleven and the 2026-11-16
#: second batch (improved old strategies, multi-day holds, more papers).
ALIASES = {'batch1': ('noise_area', 'eod_momentum', 'vwap_trend', 'orb_in_play', 'fix_runup', 'fix_reversal', 'overnight_drift', 'news_drift', 'tsmom_session', 'slot_seasonality', 'turn_of_month'),
           'batch2': ('range_expansion_2', 'range_exhaustion_2', 'volatility_breakout_2', 'failed_break_2', 'trap_2', 'volume_thrust_2', 'squeeze_2', 'value_area_2', 'break_retest_2', 'donchian_close_2', 'dip_buy_2', 'tsmom_swing', 'donchian_swing_2', 'dip_buy_swing', 'overnight_hold', 'gap_reversal', 'asia_range_breakout', 'round_number', 'gold_fix_momentum', 'shock_reversal', 'vwap_pullback', 'prior_window_momentum', 'lunch_range_breakout'),
           'batch3': ('home_hours', 'gold_session_drift', 'slot_seasonality_2')}

#: Most of these fire at the same clock time every day, so a day-shifted copy
#: of the signal is the signal itself. The shift test therefore moves the clock
#: as well as the day (`cfd_engine._shifted`).
WHY_CLOCK_SHIFT = True
