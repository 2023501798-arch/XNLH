import sys
import os
import sqlite3
import pandas as pd
import numpy as np
import copy

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE) if os.path.basename(_HERE) == 'scripts' else _HERE
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)

for p in [_PROJECT_DIR, _QUANT_DIR]:
    if p not in sys.path:
        sys.path.insert(0, p)

from quant.backtest.engine import SLTPEngine
from quant.backtest.presets import (
    BREAKOUT_V20,
    BREAKOUT_V20_SIGNAL,
    REAL_PARAM_HASH,
    assert_real_params_hash,
)
from quant.trading.signal_builder import build_breakout_opening_signal
from quant.trading.factor_base import FactorRegistry
import quant.trading.factors
import quant.universe.rolling_backtest as rb
from quant.hl.symbols import get_symbol_resolver

resolver = get_symbol_resolver()

# T-OBS-25 (2026-10-06 整理收口): 选股结果的符号归一化。
#
# 原实现用 `f"XYZ-{s}"` 硬拼, 而 alpha_os.db / hyperliquid_1h.db 里存的是
# **裸名** (AAPL / ARM / SKHYNIX) — 于是 `load_hl_ohlcv` 第一查 (XYZ- 全名)
# 恒空, 第二查 (裸名) 才命中; 但对跨所别名 (SAMSUNG / SKHYNIX, 库全名是
# XYZ-SMSN / XYZ-SKHX) 两查都空, 整标的静默缺席回测。
# 2026-10-06 实测: 官方基准 backtest_hl_baseline 在一致快照上跑出 **0 笔**,
# 全期 NO_DATA/INTERCEPTED, 资金恒 $500 — 日志 25+ 条
# "XYZ-V / XYZ-WMT 双源均无 1H 数据"。该基线已长期不可复现。
#
# 改用已有 SymbolResolver (单一事实源, 与选股/引擎/门禁同源), 它同时处理
# XYZ- 前缀剥离、USDT 后缀与跨所别名。
def get_hl_symbol(sym):
    """归一化为库内实际存储的裸名 (alpha_os.db 口径)。"""
    bare = resolver.from_hl_symbol(sym.replace('USDT', '').strip().upper())
    return bare

def load_hl_ohlcv(symbol, conn):
    """从 hyperliquid_1h.db 加载标的 K 线并归一化"""
    # T-OBS-25: get_hl_symbol 已归一为库内裸名 (含跨所别名), 不再需要
    # "先 XYZ- 再裸名" 的两查。保留一次裸名兜底以兼容库内残留的
    # XYZ- 全名行 (2026-09 之前写入的历史数据)。
    hl_sym = get_hl_symbol(symbol)
    df = pd.read_sql(
        "SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol=? ORDER BY ts",
        conn, params=(hl_sym,)
    )
    if df.empty and hl_sym != symbol:
        df = pd.read_sql(
            "SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol=? ORDER BY ts",
            conn, params=(symbol.replace('USDT', ''),)
        )
    if df.empty:
        return pd.DataFrame()
        
    df['ts'] = pd.to_datetime(df['ts'], utc=True).values.astype('int64') // 10**6
    for col in ['open', 'high', 'low', 'close', 'volume']:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    return df

def run_hl_twin_backtest(breadth_gate=True, be_threshold=0.015, be_buffer=0.002, trailing_sl=0.015, fee_taker=0.000086):
    """
    在 Hyperliquid 真实历史行情 (hyperliquid_1h.db) 上跑孪生滚动回测
    同期: 2026-06 ~ 2026-09 (与币安回测完全同窗口)
    机制: Plan C (1.5% BE + 1.5% Trailing) + 面包度门禁
    """
    # 1. 跑一次原版 rolling_backtest 获取同期的 eval_date 和入选标的
    base_res = rb.run_rolling_backtest(
        pool_size=5, forward_days=14, initial_capital=500.0,
        selection_mode='v2', rotation_days=14, verbose=False,
        breadth_gate=breadth_gate
    )
    
    # 数据目录以 config.paths 单一事实源为准 (旧硬编码 quant/data/ 已随数据迁移失效,
    # 2026-09-21 修复; 与 compare_equity_curves / code_check 同款收口)
    from config.paths import get_db_path
    conn_hl = sqlite3.connect(f"file:{get_db_path('hyperliquid_1h.db')}?mode=ro", uri=True)
    
    # 2. 配置 SLTPEngine 参数 (Hyperliquid 真实参数)
    engine_params = copy.deepcopy(BREAKOUT_V20)
    engine_params['be_threshold'] = be_threshold
    engine_params['be_buffer'] = be_buffer
    engine_params['trailing_sl'] = trailing_sl
    engine_params['fee_taker'] = fee_taker
    engine_params['fee_maker'] = 0.000029
    engine_params['slippage'] = 0.0002   # 0.02% 滑点假设
    
    initial_capital = 500.0
    portfolio_equity = initial_capital
    
    all_periods_hl = []
    all_trades_hl = []
    all_bar_equity = []
    
    for p in base_res['periods']:
        ed = p['eval_date']
        sym_results = []
        
        # 标的来自币安同期的选股结果
        pool_symbols = [r['symbol'] for r in p['results']]
        
        # 检查是否被面包度拦截跳过 (若 base_res 跳过则同步跳过)
        if p.get('total_trades', 0) == 0 and not p.get('results'):
            all_periods_hl.append({
                'period': p['period'],
                'eval_date': ed,
                'week_ret': 0.0,
                'equity': portfolio_equity,
                'total_trades': 0,
                'gate': 'INTERCEPTED'
            })
            continue
            
        start_ts_ms = int(ed.timestamp() * 1000)
        end_ts_ms = int((ed + pd.Timedelta(days=14)).timestamp() * 1000)
        
        for sym in pool_symbols:
            ohlcv = load_hl_ohlcv(sym, conn_hl)
            if ohlcv.empty or len(ohlcv) < 150:
                continue
                
            # 窗口切片
            df_win = ohlcv[(ohlcv['ts'] >= start_ts_ms) & (ohlcv['ts'] < end_ts_ms)].copy()
            if len(df_win) < 24:
                continue
                
            # Warmup 200 根
            warmup = ohlcv[ohlcv['ts'] < start_ts_ms].tail(200)
            if len(warmup) < 50:
                continue
                
            full = pd.concat([warmup, df_win]).reset_index(drop=True)
            full['ts'] = pd.to_datetime(full['ts'].astype('int64'), unit='ms', utc=True).astype(str)
            base_s = sym.replace('USDT', '')
            full['symbol'] = base_s
            
            # 生成信号
            sig_df = build_breakout_opening_signal(base_s, full, **BREAKOUT_V20_SIGNAL)
            if sig_df is None or len(sig_df) < 10:
                continue
                
            d = sig_df.set_index('ts')
            start_dt = pd.Timestamp(start_ts_ms, unit='ms', tz='UTC')
            end_dt = pd.Timestamp(end_ts_ms, unit='ms', tz='UTC')
            d = d[(d.index >= start_dt) & (d.index < end_dt)]
            if len(d) < 10:
                continue
                
            engine = SLTPEngine(**engine_params)
            stats, trades, eq = engine.run(d, d['signal'], sl_prices=d.get('sl_price'))
            
            if len(eq) >= 2:
                sym_results.append({
                    'symbol': sym,
                    'hl_symbol': get_hl_symbol(sym),
                    'eq': eq,
                    'trades': trades,
                    'n_trades': stats['Trades'],
                    'ret': stats['TotalRet%']
                })
                
        if not sym_results:
            all_periods_hl.append({
                'period': p['period'],
                'eval_date': ed,
                'week_ret': 0.0,
                'equity': portfolio_equity,
                'total_trades': 0,
                'gate': 'NO_DATA'
            })
            continue
            
        # 等权组合收益
        all_eq = {r['symbol']: r['eq'] for r in sym_results}
        all_idx = None
        for eq in all_eq.values():
            if all_idx is None:
                all_idx = eq.index
            else:
                all_idx = all_idx.union(eq.index)
                
        if all_idx is None or len(all_idx) < 5:
            continue
            
        weight = 1.0 / 5.0  # Top 5 均分
        all_idx = all_idx.sort_values()
        portfolio_curve = pd.Series(1.0, index=all_idx)
        for eq in all_eq.values():
            aligned = eq.reindex(all_idx).ffill().fillna(1.0)
            portfolio_curve += weight * (aligned - 1.0)
            
        week_eq = portfolio_curve.values
        week_ret = float(week_eq[-1] - 1.0)
        bar_level_equity = portfolio_equity * week_eq
        all_bar_equity.append(bar_level_equity)
        portfolio_equity *= (1.0 + week_ret)
        all_trades_hl.extend(t for result in sym_results for t in result['trades'])
        
        all_periods_hl.append({
            'period': p['period'],
            'eval_date': ed,
            'week_ret': week_ret,
            'equity': portfolio_equity,
            'total_trades': sum(r['n_trades'] for r in sym_results),
            'traded_symbols': [r['hl_symbol'] for r in sym_results],
            'gate': 'ACTIVE'
        })
        
    conn_hl.close()
    
    # 汇总
    total_ret_pct = (portfolio_equity - initial_capital) / initial_capital * 100.0
    
    # MDD
    if all_bar_equity:
        bar_eq = np.concatenate([np.array([initial_capital])] + all_bar_equity)
    else:
        bar_eq = np.array([initial_capital, portfolio_equity])
    peak_bar = np.maximum.accumulate(bar_eq)
    mdd_pct = float(((bar_eq - peak_bar) / peak_bar).min() * 100.0)
    
    # 统计交易
    n_trades = len(all_trades_hl)
    win_trades = [t for t in all_trades_hl if t.get('capital_return', 0) > 0]
    loss_trades = [t for t in all_trades_hl if t.get('capital_return', 0) < 0]
    win_rate = (len(win_trades) / n_trades * 100.0) if n_trades > 0 else 0.0
    
    tot_win = sum(t.get('capital_return', 0) for t in win_trades)
    tot_loss = abs(sum(t.get('capital_return', 0) for t in loss_trades))
    pf = (tot_win / tot_loss) if tot_loss > 0 else 0.0
    
    avg_win = (tot_win / len(win_trades) * 100.0) if win_trades else 0.0
    avg_loss = (tot_loss / len(loss_trades) * 100.0) if loss_trades else 0.0
    payoff = (avg_win / avg_loss) if avg_loss > 0 else 0.0
    
    return {
        'initial_capital': initial_capital,
        'final_equity': portfolio_equity,
        'total_ret_pct': total_ret_pct,
        'mdd_pct': mdd_pct,
        'total_trades': n_trades,
        'win_rate': win_rate,
        'payoff': payoff,
        'profit_factor': pf,
        'avg_win': avg_win,
        'avg_loss': avg_loss,
        'periods': all_periods_hl,
        'all_trades': all_trades_hl,
    }

if __name__ == '__main__':
    assert_real_params_hash()
    print("\n" + "=" * 90)
    print("  【真机同源实测】在 Hyperliquid 真实历史 K 线数据库上跑 Plan C 滚动盲测")
    print(f"  参数签名 (SHA256): {REAL_PARAM_HASH}")
    print("=" * 90)
    res = run_hl_twin_backtest()
    print(f"\n  初始资金:   ${res['initial_capital']:.2f}")
    print(f"  最终资金:   ${res['final_equity']:.2f} ({res['total_ret_pct']:+.2f}%)")
    print(f"  最大回撤:   {res['mdd_pct']:.2f}%")
    print(f"  总交易数:   {res['total_trades']} 笔")
    print(f"  真实胜率:   {res['win_rate']:.1f}%")
    print(f"  获利因子:   {res['profit_factor']:.2f}")
    print(f"  盈亏比:     {res['payoff']:.2f}")
    print(f"  平均单笔赢: +{res['avg_win']:.2f}% | 平均单笔输: -{res['avg_loss']:.2f}%")
    print("\n  各期收益明细 (Hyperliquid 数据源):")
    for p in res['periods']:
        print(f"    Period {p['period']:2d} ({p['eval_date'].strftime('%Y-%m-%d')}): "
              f"收益={p['week_ret']*100:+6.2f}% | 净值=${p['equity']:6.2f} | 交易={p['total_trades']}笔 | 状态={p['gate']}")
    print("=" * 90 + "\n")
