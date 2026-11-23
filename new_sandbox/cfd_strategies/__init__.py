"""The 59 strategies plus the creator ones (98 since 2026-11-13), one file each. `FAMILIES` keeps the original order."""
import importlib

NAMES = ('orb', 'overnight', 'pdr', 'momentum', 'vwap', 'ib', 'failed_break', 'squeeze', 'range_expansion', 'key_reversal', 'climax', 'volume_thrust', 'swing_ma', 'xma_cross', 'xma_ribbon', 'linreg_trend', 'efficiency', 'skew', 'vol_regime', 'stochastic', 'cci', 'macd_hist', 'aroon', 'supertrend', 'sar', 'swing_break', 'structure', 'floor_pivot', 'pullback', 'volatility_breakout', 'obv_break', 'obv_divergence', 'rvol', 'day_of_week', 'gated_orb', 'gated_donchian', 'gated_fade', 'gated_swing', 'confluence', 'two_stage', 'break_retest', 'level_confluence', 'trap', 'entropy', 'kendall', 'jump', 'amihud', 'estimator', 'roofing', 'kalman', 'fracdiff', 'half_life', 'cusum', 'vol_of_vol', 'quantile_break', 'regime_breakout', 'momentum_stack', 'adaptive_pullback', 'value_area', 'atp_alligator_ema200', 'av_ema_systems', 'av_first_hour_fib', 'av_morning_momentum', 'cf_runner_red_flip', 'fx_breakout_delta', 'jt_hull_suite', 'lux_htf_manipulation', 'lux_structure_poc', 'luxalgo_manipulation', 'mql_big_move_cont', 'nmk_value_area_80', 'nt_donchian_close', 'qc_ema_cross', 'qp_ma_cross', 'qp_rsi_extreme', 'qp_volume_breakout', 'qtt_alma_macd', 'qtt_ema_macd', 'qtt_rsi_ema_retest', 'qtt_triple_ema', 'qtt_williams_rsi_macd', 'td_halftrend', 'tqb_red_days_long', 'tr_darvas', 'tr_zero_cross', 'yf_alphatrend', 'tbd_candle_count', 'tbd_fib_dynamic', 'tbd_fractal3', 'tbd_ibs', 'tbd_macdv', 'tbd_multi_span', 'tbd_overnight', 'tbd_session_box', 'tbd_sma_regime', 'tbd_vol_breakout', 'tbd_volatile_red', 'tbd_weekday')

FAMILIES = {}
for _name in NAMES:
    _mod = importlib.import_module(f"{__name__}.{_name}")
    _mod.FAMILY.group = _mod.GROUP
    FAMILIES[_name] = _mod.FAMILY

#: Creator strategies and what the engine needs from them, read off `FAMILIES`.
CREATOR = frozenset(n for n, f in FAMILIES.items() if f.creator)
EVENT_FAMILIES = {n: f.compute for n, f in FAMILIES.items() if f.compute is not None}
VECTOR_FIRES = {n: f.fires for n, f in FAMILIES.items() if f.fires is not None}
SOCIAL_EXIT_SIGNALS = {n: f.exit_signal for n, f in FAMILIES.items()
                   if f.exit_signal is not None}

GROUPS = {
    'core': ('orb', 'overnight', 'pdr', 'momentum', 'vwap'),
    'structure': ('ib', 'failed_break', 'squeeze', 'range_expansion'),
    'reversal': ('key_reversal', 'climax', 'volume_thrust'),
    'calendar': ('day_of_week',),
    'swing': ('swing_ma',),
    'xma': ('xma_cross', 'xma_ribbon'),
    'regime': ('linreg_trend', 'efficiency', 'skew', 'vol_regime'),
    'oscillator': ('stochastic', 'cci', 'macd_hist', 'aroon'),
    'geometry': ('supertrend', 'sar', 'swing_break', 'structure', 'floor_pivot', 'pullback', 'volatility_breakout'),
    'flow': ('obv_break', 'obv_divergence', 'rvol'),
    'gate': ('gated_orb', 'gated_donchian', 'gated_fade', 'gated_swing'),
    'combo': ('confluence', 'two_stage', 'break_retest', 'level_confluence', 'trap'),
    'pathstat': ('entropy', 'kendall'),
    'micro': ('jump', 'amihud', 'estimator'),
    'filter': ('roofing', 'kalman', 'fracdiff'),
    'adaptive': ('half_life', 'cusum', 'vol_of_vol', 'quantile_break'),
    'fusion': ('regime_breakout', 'momentum_stack', 'adaptive_pullback', 'value_area'),
}

#: Creator strategies, one group per creator.
GROUPS['algotradepro0'] = ('atp_alligator_ema200',)
GROUPS['algovibes'] = ('av_ema_systems', 'av_first_hour_fib', 'av_morning_momentum')
GROUPS['chartfanatics'] = ('cf_runner_red_flip',)
GROUPS['fluxchart'] = ('fx_breakout_delta',)
GROUPS['jadetantrade'] = ('jt_hull_suite',)
GROUPS['luxalgo'] = ('lux_htf_manipulation', 'lux_structure_poc', 'luxalgo_manipulation')
GROUPS['marlon_quantlab'] = ('mql_big_move_cont',)
GROUPS['nomanskii'] = ('nmk_value_area_80',)
GROUPS['neurotrader'] = ('nt_donchian_close',)
GROUPS['quantcrawler'] = ('qc_ema_cross',)
GROUPS['quantpad'] = ('qp_ma_cross', 'qp_rsi_extreme', 'qp_volume_breakout')
GROUPS['quanttactic'] = ('qtt_alma_macd', 'qtt_ema_macd', 'qtt_rsi_ema_retest', 'qtt_triple_ema', 'qtt_williams_rsi_macd')
GROUPS['tradingdata2'] = ('td_halftrend',)
GROUPS['thequantbuilder'] = ('tqb_red_days_long',)
GROUPS['tradingrush'] = ('tr_darvas', 'tr_zero_cross')
GROUPS['yoforex3'] = ('yf_alphatrend',)
GROUPS['tradebydata'] = ('tbd_candle_count', 'tbd_fib_dynamic', 'tbd_fractal3', 'tbd_ibs', 'tbd_macdv', 'tbd_multi_span', 'tbd_overnight', 'tbd_session_box', 'tbd_sma_regime', 'tbd_vol_breakout', 'tbd_volatile_red', 'tbd_weekday')

ALIASES = {
    'new': ('xma_cross', 'xma_ribbon', 'linreg_trend', 'efficiency', 'skew', 'vol_regime', 'stochastic', 'cci', 'macd_hist', 'aroon', 'supertrend', 'sar', 'swing_break', 'structure', 'floor_pivot', 'pullback', 'volatility_breakout', 'obv_break', 'obv_divergence', 'rvol', 'day_of_week'),
    'original': ('orb', 'overnight', 'pdr', 'momentum', 'vwap', 'ib', 'failed_break', 'squeeze', 'range_expansion', 'key_reversal', 'climax', 'volume_thrust', 'swing_ma'),
    'combined': ('gated_orb', 'gated_donchian', 'gated_fade', 'gated_swing', 'confluence', 'two_stage', 'break_retest', 'level_confluence', 'trap'),
    'held': ('swing_ma', 'skew', 'day_of_week', 'gated_swing'),
    'sixth': ('entropy', 'kendall', 'jump', 'amihud', 'estimator', 'roofing', 'kalman', 'fracdiff', 'half_life', 'cusum', 'vol_of_vol', 'quantile_break', 'regime_breakout', 'momentum_stack', 'adaptive_pullback', 'value_area'),
    'windowed': ('supertrend', 'sar', 'swing_break', 'structure', 'floor_pivot', 'pullback', 'volatility_breakout', 'regime_breakout', 'momentum_stack', 'adaptive_pullback', 'value_area', 'key_reversal', 'climax', 'volume_thrust', 'xma_cross', 'xma_ribbon', 'confluence', 'two_stage', 'break_retest', 'level_confluence', 'trap', 'half_life', 'cusum', 'vol_of_vol', 'quantile_break', 'ib', 'failed_break', 'squeeze', 'range_expansion', 'obv_break', 'obv_divergence', 'rvol', 'gated_orb', 'gated_donchian', 'gated_fade', 'gated_swing', 'orb', 'overnight', 'pdr', 'momentum', 'vwap', 'roofing', 'kalman', 'fracdiff', 'jump', 'amihud', 'estimator', 'stochastic', 'cci', 'macd_hist', 'aroon', 'linreg_trend', 'efficiency', 'skew', 'vol_regime', 'entropy', 'kendall', 'day_of_week', 'swing_ma'),
}

