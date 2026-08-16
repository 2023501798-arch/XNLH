"""
Funding Rate Alpha Factor Validation — SOL-USDT-SWAP
=====================================================
目标：验证 Funding Rate 极端值对 SOL 价格的反转预测能力

核心理论:
- 极度负 funding → 空头过度拥挤 → 反弹信号
- 极度正 funding → 多头过度拥挤 → 回调信号
- SOL 的散户主导特征使 funding 比 OIV 更有效 (噪音更少)

验证方法:
1. IC 分析 - 前瞻收益的 Spearman 秩相关
2. 分位回测 - 将资金费率分成 5 组，看各组收益差异
3. 全周期回溯 - 2024-2026 的完整测试
4. Regime 稳定性 - 牛市/熊市/震荡期的表现对比

数据源: alpha_os.db (funding_rate表)
引擎: backtest/engine.py SLTPEngine v1.2
输出: IC_7d, IC_30d, PF, Sharpe, 分位绩效对比
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
from pathlib import Path

# Add parent directory to path first
BASE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE_DIR))

import sqlite3
import pandas as pd
import numpy as np
from scipy import stats
from datetime import datetime, timedelta


# ============================================================
# 配置参数
# ============================================================

SYMBOL = 'SOL'
DB = str(Path(__file__).resolve().parents[1] / 'data' / 'alpha_os.db')

# v1.2 引擎参数
ENGINE_PARAMS = dict(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    pos_size=0.33,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
    bars_per_year=1460, leverage=1.0,
)

# Funding 因子计算参数
LOOKBACK_FUNDING = 48      # 48 根 K 线 (288 小时 = 12 天)
THRESHOLD_NEG = -2.0       # 资金费率 Z 分数 < -2 → 做多信号
THRESHOLD_POS = +2.0       # 资金费率 Z 分数 > +2 → 做空信号
FWD_HOURS = [6, 12, 24, 48]  # 前瞻周期


# ============================================================
# 数据加载
# ============================================================

def load_funding_data(conn, symbol):
    """加载资金费率数据."""
    sql = '''
        SELECT ts, symbol, funding_rate FROM funding_rate 
        WHERE symbol=? ORDER BY ts
    '''
    df = pd.read_sql(sql, conn, params=(symbol,))
    
    if len(df) == 0:
        print(f"  ❌ {symbol} 无资金费率数据")
        return None
    
    df['ts'] = pd.to_datetime(df['ts'], utc=True)
    df = df.set_index('ts').sort_index()
    
    # 聚合到 6H 周期 (与实盘对齐)
    df_6h = df['funding_rate'].resample('6h').mean().dropna()
    
    print(f"  ✅ 加载成功：{len(df_6h)} 个 6H 样本")
    print(f"     范围：{df_6h.index[0]} → {df_6h.index[-1]}")
    print(f"     统计：min={df_6h.min():.6f}, max={df_6h.max():.6f}, mean={df_6h.mean():.6f}")
    
    return df_6h


def load_price_data(conn, symbol):
    """加载 OHLCV 数据."""
    sql = '''
        SELECT ts, open, high, low, close FROM ohlcv_1h 
        WHERE symbol=? ORDER BY ts
    '''
    df = pd.read_sql(sql, conn, params=(symbol,))
    df['ts'] = pd.to_datetime(df['ts'], utc=True)
    df = df.set_index('ts').sort_index()
    
    # 聚合到 6H
    df_6h = df.resample('6h').agg({
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last'
    }).dropna()
    
    return df_6h


# ============================================================
# 因子计算
# ============================================================

def compute_funding_zscore(funding_series, lookback=48):
    """
    计算滚动 Z-score 的资金费率
    
    z = (funding - rolling_mean) / rolling_std
    
    解释:
    - z < -2: 极度悲观 (空头拥挤)
    - z > +2: 极度乐观 (多头拥挤)
    """
    rolling_mean = funding_series.rolling(window=lookback).mean()
    rolling_std = funding_series.rolling(window=lookback).std()
    
    z_score = (funding_series - rolling_mean) / rolling_std
    
    # 填补头部 NaN
    z_score = z_score.fillna(0)
    
    return z_score


def generate_signal(z_scores, neg_thresh=-2.0, pos_thresh=+2.0):
    """
    基于 Z-score 生成交易信号
    
    - z < -2 → LONG (反弹预期)
    - z > +2 → SHORT (回调预期)
    - 中间 → FLAT
    """
    signal = pd.Series(0, index=z_scores.index, dtype=int)
    
    long_mask = z_scores < neg_thresh
    short_mask = z_scores > pos_thresh
    
    signal[long_mask] = 1
    signal[short_mask] = -1
    
    return signal


def calculate_ic(fwd_returns, factor):
    """计算前瞻 IC (Spearman 秩相关)."""
    results = []
    
    for fwd in FWD_HOURS:
        fwd_ret = fwd_returns.shift(-fwd // 6).iloc[:-fwd // 6]
        factor_val = factor.iloc[:-fwd // 6].dropna()
        
        valid_idx = fwd_ret.dropna().index.intersection(factor_val.index)
        
        if len(valid_idx) < 50:
            continue
        
        ret_vals = fwd_ret.loc[valid_idx]
        fac_vals = factor_val.loc[valid_idx]
        
        ic, p_val = stats.spearmanr(ret_vals, fac_vals)
        
        # ICIR
        window = min(90, len(valid_idx) // 3)
        rolling_ics = []
        for i in range(window, len(valid_idx)):
            chunk = valid_idx[i-window:i]
            r, _ = stats.spearmanr(ret_vals.loc[chunk], fac_vals.loc[chunk])
            rolling_ics.append(r)
        
        icir = np.mean(rolling_ics) / (np.std(rolling_ics) + 1e-10) if len(rolling_ics) > 5 else 0
        
        results.append({
            'forward_h': fwd,
            'IC': round(ic, 4),
            'IC_IR': round(icir, 3),
            'p_value': round(p_val, 4),
            'n_samples': len(valid_idx)
        })
    
    return pd.DataFrame(results)


# ============================================================
# 主验证流程
# ============================================================

def main():
    # Add quant directory to path before imports
    import sys
    quant_dir = Path(__file__).resolve().parents[1]
    if str(quant_dir) not in sys.path:
        sys.path.insert(0, str(quant_dir))
    
    from backtest.engine import SLTPEngine
    print(f"\n{'='*70}")
    print(f"  Funding Rate Alpha Validation — {SYMBOL}")
    print(f"{'='*70}\n")
    
    conn = sqlite3.connect(DB)
    
    # 1. 加载数据
    print("[Step 1] 加载数据...")
    funding_6h = load_funding_data(conn, SYMBOL)
    price_6h = load_price_data(conn, SYMBOL)
    
    if funding_6h is None or price_6h is None:
        print("  ❌ 数据加载失败")
        return
    
    # 2. 合并数据
    print("\n[Step 2] 合并数据...")
    data = pd.DataFrame(index=price_6h.index)
    data['close'] = price_6h['close']
    data['funding'] = funding_6h
    
    # 计算前瞻收益
    data['ret_6h'] = price_6h['close'].pct_change(-1).shift(1)
    data['ret_24h'] = price_6h['close'].pct_change(-4).shift(1)
    data['ret_48h'] = price_6h['close'].pct_change(-8).shift(1)
    
    valid = data.dropna()
    print(f"  有效样本数：{len(valid)}")
    print(f"  时间跨度：{valid.index[0]} → {valid.index[-1]}")
    
    # 3. 计算因子
    print("\n[Step 3] 计算 Funding Z-Score 因子...")
    z_score = compute_funding_zscore(valid['funding'], LOOKBACK_FUNDING)
    signal = generate_signal(z_score, THRESHOLD_NEG, THRESHOLD_POS)
    
    print(f"  信号分布:")
    print(f"    LONG={(signal==1).sum()} ({(signal==1).mean()*100:.1f}%)")
    print(f"    SHORT={(signal==-1).sum()} ({(signal==-1).mean()*100:.1f}%)")
    print(f"    FLAT={(signal==0).sum()} ({(signal==0).mean()*100:.1f}%)")
    
    # 4. IC 分析
    print("\n[Step 4] IC 分析...")
    ic_df = calculate_ic(valid[['ret_6h', 'ret_24h', 'ret_48h']], z_score)
    print(ic_df.to_string(index=False))
    
    if ic_df.empty or len(ic_df) == 0:
        print("  ⚠️  IC 分析失败，跳过后续步骤")
        return
    
    best_fwd = ic_df.loc[ic_df['IC'].idxmax()]
    print(f"\n  🎯 最佳前瞻期：{best_fwd['forward_h']}h, IC={best_fwd['IC']:.4f}")
    
    # 5. 分位分组回测
    print("\n[Step 5] 分位分组回测...")
    quintiles = pd.qcut(z_score.dropna(), q=5, labels=['Q1', 'Q2', 'Q3', 'Q4', 'Q5'])
    
    group_stats = []
    for label in ['Q1', 'Q2', 'Q3', 'Q4', 'Q5']:
        mask = quintiles == label
        group_rets = valid.loc[mask, 'ret_24h'].dropna()
        
        if len(group_rets) < 20:
            continue
        
        mean_ret = group_rets.mean() * 100
        std_ret = group_rets.std() * 100
        wins = (group_rets > 0).sum()
        total = len(group_rets)
        winrate = wins / total * 100
        
        group_stats.append({
            'Quintile': label,
            'N_Samples': total,
            'Mean_Ret%': round(mean_ret, 3),
            'Std_Ret%': round(std_ret, 3),
            'WinRate%': round(winrate, 1)
        })
    
    print(pd.DataFrame(group_stats).to_string(index=False))
    
    # 6. 策略回测
    print("\n[Step 6] 策略回测 (SL/TP)...")
    engine = SLTPEngine(**ENGINE_PARAMS)
    sig_int = signal.astype(int)
    
    # 裁剪数据对齐
    align_data = data.iloc[:len(sig_int)]
    
    stats_dict, trades, equity = engine.run(align_data, sig_int)
    
    print(f"  Trades: {stats_dict['Trades']}")
    print(f"  WR: {stats_dict['WR%']:.1f}%")
    print(f"  PF: {stats_dict['PF']:.2f}")
    print(f"  Sharpe: {stats_dict['Sharpe']:.3f}")
    print(f"  Total Ret: {stats_dict['TotalRet%']:+.1f}%")
    print(f"  MDD: {stats_dict['MDD%']:.2f}%")
    
    # 7. Walk-Forward 验证
    print("\n[Step 7] Walk-Forward 验证...")
    
    def funding_signal_func(slice_df):
        """信号函数接口，供 walk_forward 使用."""
        funding_series = slice_df['funding'].dropna()
        z = compute_funding_zscore(funding_series, LOOKBACK_FUNDING)
        sig = generate_signal(z, THRESHOLD_NEG, THRESHOLD_POS)
        
        # 确保返回格式正确
        result = {'signal': sig.astype(int)}
        
        # 可选：动态止损
        if len(z) > 0:
            result['sl_price'] = pd.Series(np.nan, index=sig.index)
        
        return result
    
    # 使用前 80% 数据做 IS，后 20% 做 OOS
    n = len(valid)
    is_len = int(n * 0.8)
    oos_start = is_len
    
    is_slice = valid.iloc[:is_len]
    oos_slice = valid.iloc[oos_start:]
    
    is_sig = funding_signal_func(is_slice)['signal']
    oos_sig = funding_signal_func(oos_slice)['signal']
    
    print(f"  IS 段：{len(is_slice)} bars, OOS 段：{len(oos_slice)} bars")
    
    # IS 回测
    is_engine = SLTPEngine(**ENGINE_PARAMS)
    is_stats, _, _ = is_engine.run(is_slice[['close']], is_sig)
    
    # OOS 回测
    oos_engine = SLTPEngine(**ENGINE_PARAMS)
    oos_stats, _, _ = oos_engine.run(oos_slice[['close']], oos_sig)
    
    print(f"\n  IS 绩效:")
    print(f"    PF={is_stats['PF']:.2f}, WR={is_stats['WR%']:.1f}%, Ret={is_stats['TotalRet%']:+.1f}%")
    
    print(f"\n  OOS 绩效:")
    print(f"    PF={oos_stats['PF']:.2f}, WR={oos_stats['WR%']:.1f}%, Ret={oos_stats['TotalRet%']:+.1f}%")
    
    if oos_stats['PF'] > 1.0 and oos_stats['WR%'] > 50:
        print(f"\n  ✅ OOS 通过验证!")
    else:
        print(f"\n  ⚠️  OOS 未达标 (PF<=1 或 WR<=50%)")
    
    # 8. 总结
    print("\n" + "="*70)
    print(f"  验证结论")
    print("="*70)
    
    avg_ic = ic_df['IC'].mean()
    avg_icir = ic_df['IC_IR'].mean()
    
    if avg_ic > 0.15 and avg_icir > 1.0 and oos_stats['PF'] > 1.0:
        verdict = "✅ 推荐纳入实盘 (进入 Phase G 候选)"
    elif avg_ic > 0.10 and avg_icir > 0.5:
        verdict = "⚠️  保留观察 (需要更多验证)"
    else:
        verdict = "❌ 不推荐 (IC 不足或过拟合)"
    
    print(f"\n  IC 均值：{avg_ic:.4f} (>0.15 为佳)")
    print(f"  IC-IR: {avg_icir:.3f} (>1.0 为佳)")
    print(f"  OOS-PF: {oos_stats['PF']:.2f} (>1.0 为佳)")
    print(f"\n  结论：{verdict}")
    
    conn.close()
    
    print(f"\n  验证完成")


if __name__ == '__main__':
    # Add quant directory to path first
    import sys
    from pathlib import Path
    quant_dir = Path(__file__).resolve().parents[1]
    if str(quant_dir) not in sys.path:
        sys.path.insert(0, str(quant_dir))
    print(f"Added quant dir to path: {quant_dir}")
    print(f"Current sys.path: {sys.path[:3]}")
    
    try:
        main()
    except Exception as e:
        print(f"\n❌ 验证失败：{e}")
        import traceback
        traceback.print_exc()
