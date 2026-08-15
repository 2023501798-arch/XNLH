"""
Feature Extraction Layer for LLM Signals & Guardian
===================================================
Pure deterministic functions:
- Inputs: DataFrames / raw metrics
- Outputs: Compact structured summaries (dict)
- Strictly NO I/O, NO network calls, NO LLM calls (100% unit-testable)
- Adheres to Constitution Rule 3 (no raw K-lines fed to LLM) and Rule 1.4 (derivatives crowding levels, no poisonous oi_chg)
"""
import pandas as pd
import numpy as np
from typing import Dict, Any, List, Optional


def calculate_ema(series: pd.Series, span: int) -> pd.Series:
    """Calculates Exponential Moving Average."""
    return series.ewm(span=span, adjust=False).mean()


def calculate_atr_pct(df: pd.DataFrame, period: int = 14) -> float:
    """Calculates ATR as a percentage of the latest closing price."""
    if len(df) < period + 1:
        return 1.5 # Default fallback
    
    high = df['high']
    low = df['low']
    close = df['close']
    prev_close = close.shift(1)
    
    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(period).mean().iloc[-1]
    
    latest_c = close.iloc[-1]
    return round((atr / latest_c) * 100, 2) if latest_c > 0 else 1.5


import zoneinfo
from datetime import datetime, timezone

def get_market_session(symbol: str, timestamp_utc: Optional[datetime] = None) -> str:
    """
    Computes current trading session:
    - Pure crypto: ALWAYS_OPEN
    - US Stock Tokens: US_PREMARKET / US_REGULAR / US_POSTMARKET / US_CLOSED
    """
    try:
        from config.symbol_pool import get_symbol_info
        info = get_symbol_info(symbol)
    except Exception:
        info = {"sessions": "24_7"}

    if info.get("sessions") == "24_7":
        return "ALWAYS_OPEN"
        
    if isinstance(timestamp_utc, str):
        try:
            ts = datetime.fromisoformat(timestamp_utc.replace("Z", "+00:00"))
        except Exception:
            ts = datetime.now(timezone.utc)
    else:
        ts = timestamp_utc or datetime.now(timezone.utc)
        
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)

    try:
        eastern_tz = zoneinfo.ZoneInfo("US/Eastern")
    except Exception:
        import pytz
        eastern_tz = pytz.timezone("US/Eastern")
        
    ts_et = ts.astimezone(eastern_tz)

    weekday = ts_et.weekday() # 0 = Monday, 4 = Friday, 5 = Saturday, 6 = Sunday
    if weekday >= 5: # Weekend
        return "US_CLOSED"
        
    current_time_minutes = ts_et.hour * 60 + ts_et.minute
    
    # 04:00 - 09:30 ET: Pre-market (240 - 570 mins)
    if 240 <= current_time_minutes < 570:
        return "US_PREMARKET"
    # 09:30 - 16:00 ET: Regular Hours (570 - 960 mins)
    elif 570 <= current_time_minutes < 960:
        return "US_REGULAR"
    # 16:00 - 20:00 ET: Post-market (960 - 1200 mins)
    elif 960 <= current_time_minutes < 1200:
        return "US_POSTMARKET"
    else:
        return "US_CLOSED"


def build_market_summary(
    symbol: str,
    df_ohlcv_1h: pd.DataFrame,
    current_oi: float = 0.0,
    funding_rate: float = 0.0001,
    funding_history: Optional[List[float]] = None,
    market_cap_estimate: Optional[float] = None,
    capital: float = 547.40,
    recent_decisions: Optional[List[Dict[str, Any]]] = None,
    underlying_price: Optional[float] = None,
    underlying_chg_pct: Optional[float] = None,
    timestamp_utc: Optional[datetime] = None
) -> Dict[str, Any]:
    """
    Builds a compact 1-Hour structured market summary for LLM entry decision.
    Pure function.
    """
    if df_ohlcv_1h.empty:
        return {
            "symbol": symbol,
            "error": "Empty OHLCV data"
        }

    c = df_ohlcv_1h['close']
    v = df_ohlcv_1h['volume'] if 'volume' in df_ohlcv_1h else pd.Series([1.0]*len(df_ohlcv_1h))
    
    latest_p = float(c.iloc[-1])
    
    # 1. Multi-timeframe Price Action Returns
    ret_1h = float(c.iloc[-1] / c.iloc[-2] - 1.0) * 100 if len(c) >= 2 else 0.0
    ret_6h = float(c.iloc[-1] / c.iloc[-7] - 1.0) * 100 if len(c) >= 7 else ret_1h
    ret_24h = float(c.iloc[-1] / c.iloc[-25] - 1.0) * 100 if len(c) >= 25 else ret_6h

    # 2. Enriched Volume Profile (Fix 2: Resolves Iron Law Deadlock)
    v_mean_20 = float(v.tail(20).mean()) if len(v) >= 20 else float(v.mean())
    vol_surge_ratio = round(float(v.iloc[-1]) / v_mean_20, 2) if v_mean_20 > 0 else 1.0
    
    if len(v) >= 26:
        v_6h_mean = float(v.tail(6).mean())
        v_prev_mean = float(v.iloc[-26:-6].mean())
        vol_trend_6h = round(v_6h_mean / v_prev_mean, 2) if v_prev_mean > 0 else 1.0
    else:
        vol_trend_6h = 1.0
        
    if vol_surge_ratio >= 1.5:
        vol_status = "STRONG_VOLUME_EXPANSION"
    elif vol_surge_ratio >= 1.1:
        vol_status = "ABOVE_AVERAGE_VOLUME"
    elif vol_surge_ratio <= 0.6:
        vol_status = "STAGNANT_DEAD_VOLUME"
    else:
        vol_status = "NORMAL_VOLUME"
        
    volume_profile = {
        "volume_surge_ratio_vs_20ma": vol_surge_ratio,
        "volume_trend_6h_vs_prior": vol_trend_6h,
        "volume_status": vol_status,
        "volume_confirms_breakout": bool(vol_surge_ratio >= 1.2 and abs(ret_1h) >= 0.5)
    }

    # 3. Volatility & Trend Alignment (EMAs)
    atr_pct = calculate_atr_pct(df_ohlcv_1h, period=14)
    
    if len(c) >= 24:
        ema_8 = float(calculate_ema(c, 8).iloc[-1])
        ema_21 = float(calculate_ema(c, 21).iloc[-1])
        if ema_8 > ema_21 and latest_p > ema_8:
            trend_status = "BULLISH_ALIGNED"
        elif ema_8 < ema_21 and latest_p < ema_8:
            trend_status = "BEARISH_ALIGNED"
        else:
            trend_status = "CHOPPY_MIXED"
    else:
        trend_status = "CHOPPY_MIXED"

    # 4. Derivatives Crowding Levels (Constitution 1.4: Nominal OI, Crowding Ratio, Percentiles)
    if market_cap_estimate and market_cap_estimate > 0:
        oi_to_mcap_ratio = round((current_oi / market_cap_estimate) * 100, 3)
    else:
        oi_to_mcap_ratio = None

    funding_bps = round(funding_rate * 10000, 2)
    if funding_history and len(funding_history) >= 10:
        pctile = round(float((np.array(funding_history) < funding_rate).mean() * 100), 1)
    else:
        pctile = 50.0

    derivatives_crowding = {
        "nominal_open_interest_usd": round(current_oi, 2),
        "oi_to_market_cap_pct": oi_to_mcap_ratio,
        "funding_rate_bps": funding_bps,
        "funding_rate_90d_percentile": pctile,
        "crowding_interpretation": "HIGH_LONG_CROWDED" if pctile > 85 else ("HIGH_SHORT_CROWDED" if pctile < 15 else "NEUTRAL")
    }

    # 5. Session & Dual Data Source (Section 2.5)
    session_label = get_market_session(symbol, timestamp_utc)
    
    try:
        from config.symbol_pool import get_symbol_info
        sym_info = get_symbol_info(symbol)
    except Exception:
        sym_info = {"type": "CRYPTO_PERP"}

    underlying_data = {}
    if sym_info.get("type") == "US_STOCK_TOKEN":
        if underlying_price is not None and underlying_price > 0:
            premium = round((latest_p / underlying_price - 1.0) * 100, 2)
            underlying_data = {
                "underlying_ticker": sym_info.get("underlying", symbol),
                "underlying_price": round(underlying_price, 2),
                "premium_pct": premium,
                "underlying_chg_pct": round(underlying_chg_pct, 2) if underlying_chg_pct is not None else 0.0,
                "underlying_status": "ACTIVE"
            }
        else:
            underlying_data = {
                "underlying_ticker": sym_info.get("underlying", symbol),
                "underlying_status": "MISSING"
            }

    # 6. Build Final Context
    res = {
        "symbol": symbol,
        "session": session_label,
        "current_price": round(latest_p, 4 if latest_p < 10 else 2),
        "price_changes": {
            "ret_1h_pct": round(ret_1h, 2),
            "ret_6h_pct": round(ret_6h, 2),
            "ret_24h_pct": round(ret_24h, 2)
        },
        "volume_profile": volume_profile,
        "volatility": {
            "atr_14_pct": atr_pct,
            "trend_status": trend_status
        },
        "derivatives_crowding": derivatives_crowding,
        "portfolio": {
            "available_capital_usd": round(capital, 2)
        },
        "recent_decisions": recent_decisions or []
    }
    
    if underlying_data:
        res["us_stock_underlying"] = underlying_data

    return res



def build_mtf_summary(
    symbol: str,
    df_ohlcv_1h: pd.DataFrame,
    df_ohlcv_extended: pd.DataFrame,
    current_oi: float = 0.0,
    funding_rate: float = 0.0001,
    funding_history: Optional[List[float]] = None,
    market_cap_estimate: Optional[float] = None,
    capital: float = 547.40,
    recent_decisions: Optional[List[Dict[str, Any]]] = None,
    underlying_price: Optional[float] = None,
    underlying_chg_pct: Optional[float] = None,
    timestamp_utc: Optional[datetime] = None
) -> Dict[str, Any]:
    """
    Multi-timeframe market summary: 1H baseline + 4H (3-day) + 1D (2-week) structural context.
    The 1H portion is identical to build_market_summary (same 30-bar input).
    MTF features are resampled from df_ohlcv_extended (240 bars ≈ 10 days).
    """
    summary = build_market_summary(
        symbol=symbol, df_ohlcv_1h=df_ohlcv_1h,
        current_oi=current_oi, funding_rate=funding_rate,
        funding_history=funding_history, market_cap_estimate=market_cap_estimate,
        capital=capital, recent_decisions=recent_decisions,
        underlying_price=underlying_price, underlying_chg_pct=underlying_chg_pct,
        timestamp_utc=timestamp_utc)

    df = df_ohlcv_extended.copy()
    if 'ts' in df.columns:
        df['ts'] = pd.to_datetime(df['ts'])
        df = df.set_index('ts')
    elif not isinstance(df.index, pd.DatetimeIndex):
        summary["mtf_status"] = "RESAMPLE_FAILED"
        return summary

    agg = {'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'}
    df_4h = df.resample('4h').agg(agg).dropna()
    df_1d = df.resample('1D').agg(agg).dropna()
    latest_p = float(df_ohlcv_1h['close'].iloc[-1])

    # --- 4H: 20 bars ≈ 3.3 days ---
    if len(df_4h) >= 20:
        c4 = df_4h['close'].tail(20)
        v4 = df_4h['volume'].tail(20)
        h4, l4 = float(c4.max()), float(c4.min())
        range_pos_4h = round((latest_p - l4) / (h4 - l4) * 100, 1) if h4 > l4 else 50.0

        ema5 = float(calculate_ema(c4, 5).iloc[-1])
        ema13 = float(calculate_ema(c4, 13).iloc[-1])
        if ema5 > ema13 and latest_p > ema5:
            trend_4h = "BULLISH_ALIGNED"
        elif ema5 < ema13 and latest_p < ema5:
            trend_4h = "BEARISH_ALIGNED"
        else:
            trend_4h = "CHOPPY_MIXED"

        mom_4h = round(float(c4.iloc[-1] / c4.iloc[0] - 1.0) * 100, 2)
        returns_4h = c4.pct_change().dropna()
        vol_4h = round(float(returns_4h.std() * 100), 2) if len(returns_4h) >= 2 else 1.5

        v4_recent = float(v4.tail(5).mean())
        v4_prior = float(v4.iloc[-15:-5].mean()) if len(v4) >= 15 else v4_recent
        vol_trend_4h = round(v4_recent / v4_prior, 2) if v4_prior > 0 else 1.0

        if range_pos_4h > 85:
            struct_4h = "TESTING_RECENT_HIGH"
        elif range_pos_4h < 15:
            struct_4h = "TESTING_RECENT_LOW"
        else:
            struct_4h = "MID_RANGE"

        summary["timeframe_4h"] = {
            "trend": trend_4h,
            "momentum_3d_pct": mom_4h,
            "range_position_pct": range_pos_4h,
            "volatility_pct": vol_4h,
            "volume_trend": vol_trend_4h,
            "structure": struct_4h,
            "range_high": round(h4, 2),
            "range_low": round(l4, 2)
        }

    # --- 1D: 10 bars ≈ 2 weeks ---
    if len(df_1d) >= 10:
        c1 = df_1d['close'].tail(10)
        h1, l1 = float(c1.max()), float(c1.min())
        range_pos_1d = round((latest_p - l1) / (h1 - l1) * 100, 1) if h1 > l1 else 50.0

        ema3 = float(calculate_ema(c1, 3).iloc[-1])
        ema8 = float(calculate_ema(c1, 8).iloc[-1])
        if ema3 > ema8 and latest_p > ema3:
            trend_1d = "BULLISH_ALIGNED"
        elif ema3 < ema8 and latest_p < ema3:
            trend_1d = "BEARISH_ALIGNED"
        else:
            trend_1d = "CHOPPY_MIXED"

        mom_1d = round(float(c1.iloc[-1] / c1.iloc[0] - 1.0) * 100, 2)
        returns_1d = c1.pct_change().dropna()
        vol_1d = round(float(returns_1d.std() * 100), 2) if len(returns_1d) >= 2 else 2.0

        high_is_today = bool(c1.index[-1] == c1.idxmax())
        low_is_today = bool(c1.index[-1] == c1.idxmin())

        summary["timeframe_1d"] = {
            "trend": trend_1d,
            "momentum_2w_pct": mom_1d,
            "range_position_pct": range_pos_1d,
            "volatility_pct": vol_1d,
            "two_week_high": round(h1, 2),
            "two_week_low": round(l1, 2),
            "high_is_today": high_is_today,
            "low_is_today": low_is_today
        }

    return summary


def compute_regime(
    df_1h: pd.DataFrame,
    df_4h: Optional[pd.DataFrame] = None,
    df_1d: Optional[pd.DataFrame] = None
) -> Dict[str, Any]:
    """
    Code-level market regime classification (deterministic).
    Uses multi-timeframe EMA alignment + ATR + momentum.
    More conservative than LLM: requires multi-TF alignment for trend calls.
    """
    c = df_1h['close']
    current = float(c.iloc[-1])

    ema8 = float(calculate_ema(c, 8).iloc[-1])
    ema21 = float(calculate_ema(c, 21).iloc[-1])

    ret_24h = float(c.iloc[-1] / c.iloc[-25] - 1.0) * 100 if len(c) >= 25 else 0.0

    tr = (df_1h['high'] - df_1h['low']).rolling(14).mean()
    atr_pct = float(tr.iloc[-1] / current * 100) if current > 0 and pd.notna(tr.iloc[-1]) else 0.0
    atr_series = tr.dropna()
    atr_90p = float(atr_series.quantile(0.9)) if len(atr_series) >= 20 else float(tr.iloc[-1] if pd.notna(tr.iloc[-1]) else 0)
    atr_90p_pct = atr_90p / current * 100 if current > 0 else 0.0

    bull_4h = bear_4h = None
    if df_4h is not None and len(df_4h) >= 13:
        c4 = df_4h['close']
        e5_4 = float(calculate_ema(c4, 5).iloc[-1])
        e13_4 = float(calculate_ema(c4, 13).iloc[-1])
        bull_4h = e5_4 > e13_4
        bear_4h = e5_4 < e13_4

    bull_1d = bear_1d = None
    if df_1d is not None and len(df_1d) >= 8:
        c1 = df_1d['close']
        e3_1 = float(calculate_ema(c1, 3).iloc[-1])
        e8_1 = float(calculate_ema(c1, 8).iloc[-1])
        bull_1d = e3_1 > e8_1
        bear_1d = e3_1 < e8_1

    aligned_bull = sum(x for x in [True, bull_4h, bull_1d] if x is True)
    aligned_bear = sum(x for x in [True, bear_4h, bear_1d] if x is True)

    if current > ema8 > ema21 and ret_24h > 0.5 and aligned_bull >= 2:
        regime = "TRENDING_BULL"
    elif current < ema8 < ema21 and ret_24h < -0.5 and aligned_bear >= 2:
        regime = "TRENDING_BEAR"
    elif atr_pct > atr_90p_pct and atr_pct > 1.5:
        regime = "VOLATILITY_EXPANSION"
    else:
        regime = "RANGE_CHOP"

    return {
        "classification": regime,
        "alignment_score": max(aligned_bull, aligned_bear),
        "ema_8": round(ema8, 2),
        "ema_21": round(ema21, 2),
        "atr_pct": round(atr_pct, 2),
        "ret_24h_pct": round(ret_24h, 2),
        "4h_trend": "BULLISH" if bull_4h else ("BEARISH" if bear_4h else "NEUTRAL"),
        "1d_trend": "BULLISH" if bull_1d else ("BEARISH" if bear_1d else "NEUTRAL")
    }


def build_guardian_micro_summary(
    position: Dict[str, Any],
    df_5m_bars: pd.DataFrame,
    cluster_context: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Builds a 5-minute micro-timeframe snapshot for LLM Guardian.
    Pure function.
    """
    entry_p = float(position.get('entry_price', 0.0))
    curr_p = float(position.get('current_price', df_5m_bars['close'].iloc[-1] if not df_5m_bars.empty else entry_p))
    side = position.get('side', 'LONG').upper()
    sym = position.get('symbol', 'UNKNOWN')
    duration_mins = int(position.get('duration_mins', len(df_5m_bars) * 5))

    pnl_pct = (curr_p / entry_p - 1.0) * 100 if side == 'LONG' else (1.0 - curr_p / entry_p) * 100
    max_pnl_pct = float(position.get('max_profit_pct', pnl_pct))

    bars_summary = []
    if not df_5m_bars.empty:
        vol_mean = float(df_5m_bars['volume'].mean()) if 'volume' in df_5m_bars else 1.0
        
        for idx, row in df_5m_bars.tail(10).iterrows():
            ts_str = str(row['ts']) if 'ts' in row else str(idx)
            o, h, l, c = float(row['open']), float(row['high']), float(row['low']), float(row['close'])
            v = float(row['volume']) if 'volume' in row else 1.0
            
            bar_ret = (c / o - 1.0) * 100
            v_ratio = round(v / vol_mean, 2) if vol_mean > 0 else 1.0
            
            upper_wick = (h - max(o, c)) / c * 100
            lower_wick = (min(o, c) - l) / c * 100
            
            bars_summary.append({
                "bar_time": ts_str[-8:],
                "close": round(c, 2 if c >= 10 else 4),
                "bar_return_pct": round(bar_ret, 2),
                "volume_surge": v_ratio,
                "upper_wick_pct": round(upper_wick, 2),
                "lower_wick_pct": round(lower_wick, 2)
            })

    return {
        "active_position": {
            "symbol": sym,
            "side": side,
            "entry_price": round(entry_p, 4 if entry_p < 10 else 2),
            "current_price": round(curr_p, 4 if curr_p < 10 else 2),
            "unrealized_pnl_pct": round(pnl_pct, 2),
            "max_profit_seen_pct": round(max_pnl_pct, 2),
            "duration_minutes": duration_mins,
            "exchange_hard_stop_loss": round(entry_p * 0.95, 2) if side == 'LONG' else round(entry_p * 1.05, 2)
        },
        "recent_5m_bars": bars_summary,
        "cluster_context": cluster_context or {}
    }
