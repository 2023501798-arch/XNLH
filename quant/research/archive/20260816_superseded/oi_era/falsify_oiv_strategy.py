"""
证伪实验 — oiv_chg_6h 策略 (V18)
==================================
目的: 尽一切努力证伪当前实盘策略。无法证伪的部分才是可信的。

数据源: data/alpha_os.db (与实盘物理同源)
信号:   trading/signal_builder.build_signal (物理同源, 不重新实现)
引擎:   backtest/engine.py SLTPEngine (v1.2 参数, 与 strategy_config 对齐)

实验清单:
  E0 基准复现      — 每个标的真实信号回测, 对齐官方口径
  E1 随机信号 MC   — 同信号频率随机入场, 策略是否只是运气 (>95分位才算过)
  E2 信号循环移位  — 破坏因子与入场时机的对应, 保留交易频率结构 (更强检验)
  E3 反向信号      — 方向取反应显著亏损, 否则方向本身是蒙的
  E4 参数高原      — lookback×threshold 网格, 孤峰=过拟合, 高原=稳健
  E5 时段稳定性    — 三等分时段分别回测, 利润是否集中在某一段
  E6 成本敏感性    — 费率 1x/2x/3x 后 PF 是否存活
  E7 选择前区间    — ETH(2022起)/ZEC(2023起) 用调参窗口之前的数据回测 (最强证伪)

注意: HYPE 数据仅从 2025-06 起 (~14个月), 这本身就是最大的过拟合隐患。
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import sqlite3
import time
import numpy as np
import pandas as pd

from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine

DB = str(Path(__file__).resolve().parents[1] / 'data' / 'alpha_os.db')

# v1.2 引擎参数 — 与 validation/pipeline.py 及 strategy_config.py 对齐
ENGINE_PARAMS = dict(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    pos_size=0.33,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
    bars_per_year=1460, leverage=1.0,
)

SYMBOLS = ['HYPE', 'ZEC', 'ETH']
N_MC = 200          # Monte Carlo 次数
RNG = np.random.default_rng(42)


def load_raw(conn, symbol):
    """加载原始 1H 数据, 交给物理同源的 build_signal 处理。"""
    ohlcv = pd.read_sql(
        'SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts',
        conn, params=(symbol,))
    oi = pd.read_sql(
        'SELECT ts, symbol, oi_value FROM open_interest WHERE symbol=? ORDER BY ts',
        conn, params=(symbol,))
    return ohlcv, oi


def run_engine(d6, signal, **overrides):
    params = {**ENGINE_PARAMS, **overrides}
    eng = SLTPEngine(**params)
    df = d6[['open', 'high', 'low', 'close']]
    s, t, e = eng.run(df, signal)
    return s, t, e


def pf_of(stats):
    return stats['PF'] if np.isfinite(stats['PF']) else 99.0


def pct_rank(dist, value):
    """value 在 dist 中的分位 (越大越好指标)。"""
    return float(np.mean(np.array(dist) <= value))


# ------------------------------------------------------------------
def main():
    t0 = time.time()
    conn = sqlite3.connect(DB)
    report = {}

    for sym in SYMBOLS:
        print(f'\n{"#"*64}\n# {sym}\n{"#"*64}')
        ohlcv, oi = load_raw(conn, sym)
        d6 = build_signal(sym, ohlcv, oi)
        if d6 is None or len(d6) < 100:
            print(f'  数据不足, 跳过')
            continue
        # 预热期信号为 0 (rolling window 未填满), 裁掉头部 NaN 影响
        d6 = d6.dropna(subset=['chg'])
        sig_real = d6['signal'].astype(int)
        print(f'  6H bars: {len(d6)}  ({d6.index[0]} → {d6.index[-1]})')
        print(f'  信号分布: LONG={int((sig_real==1).sum())} SHORT={int((sig_real==-1).sum())} FLAT={int((sig_real==0).sum())}')

        R = {}

        # ---- E0 基准 ----
        s0, t_0, _ = run_engine(d6, sig_real)
        R['baseline'] = s0
        print(f'\n  [E0 基准] Trades={s0["Trades"]} WR={s0["WR%"]}% PF={s0["PF"]} '
              f'Sharpe={s0["Sharpe"]} TotalRet={s0["TotalRet%"]}% MDD={s0["MDD%"]}%')

        # ---- E1 随机信号 Monte Carlo ----
        p_long = float((sig_real == 1).mean())
        p_short = float((sig_real == -1).mean())
        rand_pfs, rand_sharpes = [], []
        for _ in range(N_MC):
            u = RNG.random(len(sig_real))
            rs = pd.Series(np.where(u < p_short, -1, np.where(u > 1 - p_long, 1, 0)),
                           index=sig_real.index)
            s, _, _ = run_engine(d6, rs)
            rand_pfs.append(pf_of(s))
            rand_sharpes.append(s['Sharpe'])
        R['mc_random'] = {'pf_pct': pct_rank(rand_pfs, pf_of(s0)),
                          'sharpe_pct': pct_rank(rand_sharpes, s0['Sharpe']),
                          'pf_median': float(np.median(rand_pfs)),
                          'sharpe_median': float(np.median(rand_sharpes))}
        print(f'  [E1 随机MC] 策略PF分位={R["mc_random"]["pf_pct"]:.1%} '
              f'Sharpe分位={R["mc_random"]["sharpe_pct"]:.1%} '
              f'(随机中位PF={R["mc_random"]["pf_median"]:.2f} Sharpe={R["mc_random"]["sharpe_median"]:.2f})')

        # ---- E2 信号循环移位 ----
        shift_pfs, shift_sharpes = [], []
        n = len(sig_real)
        for _ in range(N_MC):
            k = int(RNG.integers(50, n - 50))
            shifted = pd.Series(np.roll(sig_real.values, k), index=sig_real.index)
            s, _, _ = run_engine(d6, shifted)
            shift_pfs.append(pf_of(s))
            shift_sharpes.append(s['Sharpe'])
        R['mc_shift'] = {'pf_pct': pct_rank(shift_pfs, pf_of(s0)),
                         'sharpe_pct': pct_rank(shift_sharpes, s0['Sharpe']),
                         'pf_median': float(np.median(shift_pfs))}
        print(f'  [E2 移位MC] 策略PF分位={R["mc_shift"]["pf_pct"]:.1%} '
              f'Sharpe分位={R["mc_shift"]["sharpe_pct"]:.1%} '
              f'(移位中位PF={R["mc_shift"]["pf_median"]:.2f})')

        # ---- E3 反向信号 ----
        s3, _, _ = run_engine(d6, -sig_real)
        R['flipped'] = s3
        print(f'  [E3 反向] Trades={s3["Trades"]} WR={s3["WR%"]}% PF={s3["PF"]} '
              f'TotalRet={s3["TotalRet%"]}%  (期望: 显著差于基准)')

        # ---- E4 参数高原 ----
        plateau = []
        for lb in [16, 20, 24, 28, 32]:
            for thr in [15, 20, 25]:
                d6x = build_signal(sym, ohlcv, oi, lookback=lb, threshold=thr)
                if d6x is None:
                    continue
                d6x = d6x.dropna(subset=['chg'])
                sx, _, _ = run_engine(d6x, d6x['signal'].astype(int))
                plateau.append({'lookback': lb, 'thr': thr,
                                'pf': pf_of(sx), 'sharpe': sx['Sharpe'],
                                'trades': sx['Trades']})
        pdf = pd.DataFrame(plateau)
        center = pdf[(pdf.lookback == 24) & (pdf.thr == 20)]['pf']
        R['plateau'] = plateau
        print(f'  [E4 参数高原] 15组参数 PF: min={pdf.pf.min():.2f} '
              f'median={pdf.pf.median():.2f} max={pdf.pf.max():.2f} | '
              f'实盘参数(24,20) PF={float(center.iloc[0]) if len(center) else float("nan"):.2f} '
              f'PF>1 占比={float((pdf.pf>1).mean()):.0%}')

        # ---- E5 时段稳定性 (三等分) ----
        thirds = []
        n3 = len(d6) // 3
        for k in range(3):
            seg = d6.iloc[k*n3:(k+1)*n3] if k < 2 else d6.iloc[k*n3:]
            s, _, _ = run_engine(seg, seg['signal'].astype(int))
            thirds.append({'seg': f'{seg.index[0]:%Y-%m}→{seg.index[-1]:%Y-%m}',
                           'pf': pf_of(s), 'ret': s['TotalRet%'], 'trades': s['Trades']})
        R['thirds'] = thirds
        print(f'  [E5 时段] ' + ' | '.join(
            f'{t["seg"]} PF={t["pf"]:.2f} Ret={t["ret"]:+.1f}%' for t in thirds))

        # ---- E6 成本敏感性 ----
        fee_sens = {}
        for mult in [1.0, 2.0, 3.0]:
            s, _, _ = run_engine(d6, sig_real,
                                 fee_taker=ENGINE_PARAMS['fee_taker']*mult,
                                 fee_maker=ENGINE_PARAMS['fee_maker']*mult)
            fee_sens[f'{mult}x'] = pf_of(s)
        R['fee_sens'] = fee_sens
        print(f'  [E6 成本] PF: 1x={fee_sens["1.0x"]:.2f} 2x={fee_sens["2.0x"]:.2f} '
              f'3x={fee_sens["3.0x"]:.2f}  (3x 仍>1 才算成本稳健)')

        # ---- E7 选择前区间 (仅 ETH/ZEC 有足够长历史) ----
        cutoff = pd.Timestamp('2025-06-01', tz='UTC')
        pre = d6[d6.index < cutoff]
        if len(pre) > 300:
            s7, _, _ = run_engine(pre, pre['signal'].astype(int))
            R['pre_window'] = s7
            print(f'  [E7 选择前区间 {pre.index[0]:%Y-%m}→{pre.index[-1]:%Y-%m}, {len(pre)} bars] '
                  f'Trades={s7["Trades"]} WR={s7["WR%"]}% PF={s7["PF"]} '
                  f'TotalRet={s7["TotalRet%"]}%')
        else:
            R['pre_window'] = None
            print(f'  [E7 选择前区间] 数据不足 ({len(pre)} bars), 无法检验 — 本身即是风险点')

        report[sym] = R

    conn.close()

    # ================= 汇总裁决 =================
    print(f'\n{"="*64}\n  证伪实验汇总\n{"="*64}')
    for sym, R in report.items():
        b = R['baseline']
        verdicts = []
        verdicts.append(('E1 随机MC PF>95分位', R['mc_random']['pf_pct'] > 0.95))
        verdicts.append(('E2 移位MC PF>95分位', R['mc_shift']['pf_pct'] > 0.95))
        verdicts.append(('E3 反向显著更差', pf_of(R['flipped']) < pf_of(b) * 0.8))
        pdf = pd.DataFrame(R['plateau'])
        verdicts.append(('E4 参数高原(>2/3组合PF>1)', float((pdf.pf > 1).mean()) > 2/3))
        verdicts.append(('E5 时段全正', all(t['ret'] > 0 for t in R['thirds'])))
        verdicts.append(('E6 3x成本PF>1', R['fee_sens']['3.0x'] > 1.0))
        if R['pre_window'] is not None:
            verdicts.append(('E7 选择前区间PF>1', pf_of(R['pre_window']) > 1.0))
        npass = sum(1 for _, v in verdicts if v)
        print(f'\n  {sym}: 基准PF={b["PF"]} Sharpe={b["Sharpe"]} — {npass}/{len(verdicts)} 项未被证伪')
        for name, v in verdicts:
            print(f'    {"✅" if v else "❌"} {name}')

    print(f'\n  耗时 {time.time()-t0:.0f}s')
    print(f'{"="*64}')


if __name__ == '__main__':
    main()
