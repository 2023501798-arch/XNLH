"""
Rolling Research Engine
========================
每日滚动评估每个标的的 v2.0 信号表现。

核心: 走 SLTPEngine + build_breakout_opening_signal — 与实盘 100% 物理同源。
数据源: selection/stock_perp.db (币安股票永续 1H K线)
窗口: 30D / 60D / 90D

不做追涨式优化。只做评估。
"""
import sys, os, sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timezone, timedelta
from typing import List, Optional

from .config import (
    _STOCK_PERP_DB_PATH, BREAKOUT_V20, BREAKOUT_V20_SIGNAL,
    ROLLING_WINDOWS, KR_STOCK_CODES,
)
from .models import RollingEval
from .db import save_rolling_eval, get_all_symbols
from .db import init_db

# 添加 quant 目录到 path
_QUANT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _QUANT_DIR not in sys.path:
    sys.path.insert(0, _QUANT_DIR)


def _load_1h_data(symbol: str) -> pd.DataFrame:
    """从 hyperliquid_1h.db 加载 1H 数据 (支持 ohlcv_1h 与旧表兼容)"""
    db_path = _STOCK_PERP_DB_PATH
    if not os.path.exists(db_path):
        return pd.DataFrame()

    from quant.hl.symbols import get_symbol_resolver
    resolver = get_symbol_resolver()
    hl_sym = resolver.to_hl_symbol(symbol)
    clean_sym = resolver.from_hl_symbol(symbol)

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    tables = [r[0] for r in cursor.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]

    rows = []
    if 'ohlcv_1h' in tables:
        candidates = list(dict.fromkeys([hl_sym, symbol, clean_sym, f"{clean_sym}USDT"]))
        placeholders = ','.join(['?' for _ in candidates])
        rows = cursor.execute(
            f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
            f"WHERE symbol IN ({placeholders}) ORDER BY ts",
            candidates
        ).fetchall()
    elif 'ohlcv' in tables:
        candidates = list(dict.fromkeys([symbol, f"{clean_sym}USDT", clean_sym]))
        placeholders = ','.join(['?' for _ in candidates])
        rows = cursor.execute(
            f"SELECT ts, open, high, low, close, volume FROM ohlcv "
            f"WHERE symbol IN ({placeholders}) AND interval='1h' ORDER BY ts",
            candidates
        ).fetchall()
    conn.close()

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows, columns=['ts', 'open', 'high', 'low', 'close', 'volume'])
    if pd.api.types.is_numeric_dtype(df['ts']):
        df['ts'] = pd.to_datetime(df['ts'], unit='ms', utc=True)
    else:
        df['ts'] = pd.to_datetime(df['ts'], utc=True)
    for col in ['open', 'high', 'low', 'close', 'volume']:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    df = df.sort_values('ts').reset_index(drop=True)
    # 去重
    if df['ts'].duplicated().any():
        df = df[~df['ts'].duplicated(keep='last')].reset_index(drop=True)
    return df


def _generate_signal(symbol: str, stock_code: str, df: pd.DataFrame, *, session=None) -> Optional[pd.DataFrame]:
    """生成 v2.0 开盘真突破信号 — 与实盘物理同源"""
    from quant.trading.signal_builder import build_breakout_opening_signal

    # signal_builder 需要 symbol 列
    df_with_sym = df.copy()
    df_with_sym['symbol'] = stock_code

    explicit = {} if session is None else {'session': session}
    sig_df = build_breakout_opening_signal(stock_code, df_with_sym, **BREAKOUT_V20_SIGNAL, **explicit)
    if sig_df is None or sig_df.empty:
        return None

    sig_df['ts'] = pd.to_datetime(sig_df['ts'], utc=True)
    sig_df = sig_df.set_index('ts')
    return sig_df


def _run_backtest(df: pd.DataFrame) -> dict:
    """走 SLTPEngine 真正回测 — Hyperliquid 官方真实费率与实盘 100% 物理同源"""
    from quant.backtest.engine import SLTPEngine

    if df.empty or len(df) < 10:
        return _empty_stats()

    signal = df['signal']
    n_signals = int((signal != 0).sum())

    if n_signals == 0:
        return {**_empty_stats(), 'signal_count': n_signals}

    from quant.backtest.presets import get_profile
    engine_params = get_profile('selection_hl')['engine']
    engine = SLTPEngine(**engine_params)
    stats, trades, equity = engine.run(df, signal, sl_prices=df['sl_price'])

    # 提取 MAE/MFE (从 trades)
    mae_list = [t.get('mae', 0) for t in trades] if trades else []
    mfe_list = [t.get('mfe', 0) for t in trades] if trades else []
    avg_mae = float(np.mean(mae_list)) * 100 if mae_list else 0.0  # 转百分比
    avg_mfe = float(np.mean(mfe_list)) * 100 if mfe_list else 0.0

    # decay score: 前半段 vs 后半段 expectancy
    # 修复: 用 trades 维度而非 bar 维度计算, 避免无交易期产生虚假 decay
    half = len(df) // 2
    decay = 0.0
    if half > 20 and len(trades) >= 4:
        # 用前半段和后半段各自的交易数和总收益计算
        # 找到前半段和后半段的分界 bar 索引
        # equity 是按 bar 索引的, 用它来定位
        eq_half = equity.iloc[:half]
        eq_rest = equity.iloc[half:]
        # 只有在两段都有数据且前半段有实际变动时才计算
        if len(eq_half) > 1 and len(eq_rest) > 1:
            slope_old = (eq_half.iloc[-1] / eq_half.iloc[0] - 1) if eq_half.iloc[0] != 0 else 0
            slope_new = (eq_rest.iloc[-1] / eq_rest.iloc[0] - 1) if eq_rest.iloc[0] != 0 else 0
            if abs(slope_old) > 1e-6:
                decay = (slope_new - slope_old) / abs(slope_old)
            elif slope_new > 0 and abs(slope_old) <= 1e-6:
                # 前半段无变动但后半段有正收益 → 判为改善
                # (修复: 之前只要 slope_old 0 就 decay=1.0, 现在需要后半段确实正)
                decay = 0.5  # 降低置信度, 不再直接给 1.0

    return {
        'trades': stats['Trades'],
        'pf': float(stats['PF']),
        'expectancy': float(stats['Capital_Expectancy%']),
        'win_rate': float(stats['WR%']),
        'mdd': float(stats['MDD%']),
        'mae': avg_mae,
        'mfe': avg_mfe,
        'signal_count': n_signals,
        'decay_score': float(decay),
        'total_return': float(stats['TotalRet%']),
        'sharpe': float(stats['Sharpe']),
    }


def _empty_stats() -> dict:
    return {
        'trades': 0, 'pf': 0.0, 'expectancy': 0.0, 'win_rate': 0.0,
        'mdd': 0.0, 'mae': 0.0, 'mfe': 0.0, 'signal_count': 0,
        'decay_score': 0.0, 'total_return': 0.0, 'sharpe': 0.0,
    }


def evaluate_symbol(symbol: str, stock_code: str, eval_date: str = None,
                       cutoff_date: str = None, *, strategy_id='dual_mode_1h',
                       ohlcv=None, session=None) -> List[RollingEval]:
    """
    评估单个标的的滚动表现

    Args:
        symbol:      标的 (如 SNDKUSDT)
        stock_code:  股票代码 (如 SNDK)
        eval_date:   评估日期 (写 DB 标签)
        cutoff_date:  数据截断日期 — 只用此日期之前的 OHLCV (防前视)
                     默认 None = 用全部数据 (生产环境跑"今天"时 OK)
                     回测验证时设为 eval_date 以模拟"站在 T 日只能看到 T 日之前的数据"

    返回: [RollingEval(30D), RollingEval(60D), RollingEval(90D)]
    """
    if strategy_id != 'dual_mode_1h':
        raise ValueError('Evaluator is dual_mode_1h only; refusing to label its results as another strategy')
    if eval_date is None:
        eval_date = datetime.now(timezone.utc).strftime('%Y-%m-%d')

    # 加载 1H 数据
    df = _load_1h_data(symbol) if ohlcv is None else ohlcv.copy()
    if df.empty:
        return []

    # 数据截断 (防前视): 只保留 cutoff_date 之前的 bar
    if cutoff_date is not None:
        cutoff_ts = pd.Timestamp(cutoff_date, tz='UTC')
        df = df[df['ts'] < cutoff_ts].copy()
        if df.empty:
            return []

    # 生成信号 (全量, 因为 signal_builder 需要历史 warmup)
    sig_df = (_generate_signal(symbol, stock_code, df) if session is None else
              _generate_signal(symbol, stock_code, df, session=session))
    if sig_df is None or sig_df.empty:
        return []

    results = []
    for window in ROLLING_WINDOWS:
        days = int(window.replace('D', ''))
        cutoff = sig_df.index[-1] - timedelta(days=days)
        window_df = sig_df[sig_df.index >= cutoff]

        if len(window_df) < 10:
            results.append(RollingEval(
                symbol=symbol, eval_date=eval_date, window=window,
                trades=0, signal_count=0,
            ))
            continue

        stats = _run_backtest(window_df)

        results.append(RollingEval(
            symbol=symbol, eval_date=eval_date, window=window,
            trades=stats['trades'], pf=stats['pf'],
            expectancy=stats['expectancy'], win_rate=stats['win_rate'],
            mdd=stats['mdd'], mae=stats['mae'], mfe=stats['mfe'],
            signal_count=stats['signal_count'], decay_score=stats['decay_score'],
            total_return=stats['total_return'], sharpe=stats['sharpe'],
        ))

    return results


def run_daily_evaluation():
    """每日滚动评估所有标的"""
    init_db()
    all_symbols = get_all_symbols()

    print(f"=== Rolling Research Engine ===")
    print(f"Date: {datetime.now(timezone.utc).strftime('%Y-%m-%d')}")
    print(f"Symbols to evaluate: {len(all_symbols)}")
    print(f"Data source: {_STOCK_PERP_DB_PATH}")
    print()

    eval_date = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    success = 0
    fail = 0
    no_data = 0

    for i, sym_info in enumerate(all_symbols):
        symbol = sym_info['symbol']
        stock_code = sym_info['stock_code']
        state = sym_info['state']

        # QUARANTINE 状态跳过 (省时间, 每周评估一次即可)
        if state == 'QUARANTINE':
            continue

        print(f"  [{i+1}/{len(all_symbols)}] {symbol} ({state})...", end=' ')

        try:
            evals = evaluate_symbol(symbol, stock_code, eval_date)
            if evals:
                for ev in evals:
                    save_rolling_eval(ev)
                success += 1
                e30 = next((e for e in evals if e.window == '30D'), None)
                if e30:
                    print(f"30D: PF={e30.pf:.2f} WR={e30.win_rate:.1f}% T={e30.trades} Exp={e30.expectancy:+.2f}%")
                else:
                    print("no 30D")
            else:
                no_data += 1
                print("no data")
        except Exception as e:
            fail += 1
            print(f"ERROR: {e}")

    print(f"\nResults: {success} success, {fail} fail, {no_data} no_data")
    return success


if __name__ == '__main__':
    run_daily_evaluation()
