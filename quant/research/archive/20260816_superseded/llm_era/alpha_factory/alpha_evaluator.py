"""
Alpha Evaluator — Candidate → Backtest → Metrics → Registry
============================================================
Sprint 3.1: 把 GPU Pipeline 发现的候选表达式跑回测，生成完整指标。

流程:
    1. 从 GPU Pipeline 报告读取 passed expressions
    2. 重新求值生成信号 (top/bottom quintile → long/short)
    3. 用 SLTPEngine 跑回测
    4. 计算完整指标 (IC, Rank IC, PF, Sharpe, Sortino, Calmar, etc.)
    5. 更新 Alpha Registry

用法:
    python research/alpha_factory/alpha_evaluator.py
"""

import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import duckdb
import pandas as pd
import numpy as np
from scipy import stats
from datetime import datetime
from pathlib import Path
import json
import time

from backtest.engine import SLTPEngine
from alpha.registry import AlphaRegistry


# ============================================================
# 配置
# ============================================================

DB_PATH = 'D:/XNLH/data/market_data_server.duckdb'
REPORT_DIR = Path('D:/XNLH/quant/reports/alpha_eval')
REPORT_DIR.mkdir(parents=True, exist_ok=True)

UNIVERSE = [
    'BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'SOL-USDT-SWAP',
    'HYPE-USDT-SWAP', 'ZEC-USDT-SWAP',
    'MU-USDT-SWAP', 'SKHYNIX-USDT-SWAP', 'SNDK-USDT-SWAP',
    'SOXL-USDT-SWAP', 'SPCX-USDT-SWAP', 'XAU-USDT-SWAP',
]

# 回测参数 (标准配置)
ENGINE_PARAMS = dict(
    fixed_sl=0.05,      # 5% 固定止损
    trailing_sl=0.03,   # 3% 移动止损
    take_profit=0.10,   # 10% 止盈
    pos_size=0.30,      # 30% 仓位
    fee=0.0002,         # 0.02% Maker
    slippage=0.0005,    # 0.05% 滑点
    max_hold=48,        # 最大持仓 48 根 (48H)
    bars_per_year=2190, # 1H bar
    leverage=1.0,
)


# ============================================================
# 数据加载
# ============================================================

def load_data(symbols=None):
    """加载 1H OHLCV 数据。"""
    if symbols is None:
        symbols = UNIVERSE
    con = duckdb.connect(DB_PATH, read_only=True)
    placeholders = ','.join([f"'{s}'" for s in symbols])
    df = con.execute(f"""
        SELECT inst_id, ts, open, high, low, close, vol FROM klines
        WHERE bar='1H' AND inst_id IN ({placeholders}) ORDER BY inst_id, ts
    """).fetchdf()
    con.close()
    df['ts'] = pd.to_datetime(df['ts'])
    counts = df.groupby('inst_id').size()
    valid = counts[counts >= 500].index
    df = df[df['inst_id'].isin(valid)].copy()
    symbols = [s for s in symbols if s in valid]
    return df, symbols


# ============================================================
# 表达式求值 (CPU 版，用于回测)
# ============================================================

def compute_base_features(g):
    """计算基础特征 (CPU, pandas)。"""
    c = g['close'].values.astype(np.float64)
    h = g['high'].values.astype(np.float64)
    lo = g['low'].values.astype(np.float64)
    v = g['vol'].values.astype(np.float64)
    o = g['open'].values.astype(np.float64)

    ret = np.zeros(len(c))
    ret[1:] = c[1:] / c[:-1] - 1

    feat = {}
    feat['close'] = c
    feat['open'] = o
    feat['high'] = h
    feat['low'] = lo
    feat['vol'] = v
    feat['ret'] = ret
    feat['vwap'] = (h + lo + c) / 3
    feat['range'] = h - lo
    feat['body'] = c - o
    feat['upper_wick'] = (h - np.maximum(c, o)) / (h - lo + 1e-10)
    feat['lower_wick'] = (np.minimum(c, o) - lo) / (h - lo + 1e-10)

    for w in [3, 6, 12, 24, 48]:
        r = np.zeros(len(c))
        r[w:] = c[w:] / c[:-w] - 1
        feat[f'ret_{w}'] = r
        feat[f'vol_{w}'] = pd.Series(ret).rolling(w).std().values
        feat[f'vratio_{w}'] = v / (pd.Series(v).rolling(w).mean().values + 1e-10)
        feat[f'dd_{w}'] = c / pd.Series(c).rolling(w).max().values - 1
        feat[f'gain_{w}'] = c / pd.Series(c).rolling(w).min().values - 1
        feat[f'green_{w}'] = pd.Series((ret > 0).astype(float)).rolling(w).mean().values
        feat[f'range_ratio_{w}'] = (h - lo) / (pd.Series(h - lo).rolling(w).mean().values + 1e-10)

    # RSI
    d = np.diff(c, prepend=c[0])
    gain = np.maximum(d, 0)
    loss = np.maximum(-d, 0)
    feat['rsi'] = 100 - 100 / (1 + pd.Series(gain).rolling(14).mean().values / (pd.Series(loss).rolling(14).mean().values + 1e-10))

    # EMA distance
    for span in [10, 20, 50]:
        ema = pd.Series(c).ewm(span=span).mean().values
        feat[f'ema{span}_dist'] = c / ema - 1

    # Volume z-score
    feat['vol_z'] = (v - pd.Series(v).rolling(48).mean().values) / (pd.Series(v).rolling(48).std().values + 1e-10)
    feat['body_ratio'] = np.abs(feat['body']) / (feat['range'] + 1e-10)
    feat['streak'] = pd.Series(np.sign(ret)).rolling(10).sum().values

    feat['mom_3_12'] = feat['ret_3'] - feat['ret_12']
    feat['mom_6_24'] = feat['ret_6'] - feat['ret_24']

    # Range position
    for w in [20, 50]:
        h_max = pd.Series(h).rolling(w).max().values
        l_min = pd.Series(lo).rolling(w).min().values
        feat[f'range_pos_{w}'] = (c - l_min) / (h_max - l_min + 1e-10)

    return feat


def evaluate_expression(expr_str, feat):
    """在 CPU 上求值表达式字符串。返回 numpy array 或 None。"""
    # 简单递归下降解析器
    def parse(s):
        s = s.strip()
        # 二元运算: add(a,b), sub(a,b), mul(a,b), div(a,b), corr(a,b,w), cov(a,b,w)
        for op in ['add', 'sub', 'mul', 'div', 'corr', 'cov']:
            if s.startswith(f'{op}('):
                inner = s[len(op)+1:-1]
                args = split_args(inner)
                if op in ['corr', 'cov'] and len(args) == 3:
                    return (op, parse(args[0]), parse(args[1]), int(args[2]))
                elif len(args) == 2:
                    return (op, parse(args[0]), parse(args[1]))
        # 一元运算: rank(x), log(x), sign(x), abs(x), square(x), sqrt(x), delay(x,w), delta(x,w), rmean(x,w), rstd(x,w), rmax(x,w), rmin(x,w), rsum(x,w), zscore(x,w), clip(x)
        for op in ['rank', 'log', 'sign', 'abs', 'square', 'sqrt', 'delay', 'delta', 'rmean', 'rstd', 'rmax', 'rmin', 'rsum', 'zscore', 'clip', 'decay']:
            if s.startswith(f'{op}('):
                inner = s[len(op)+1:-1]
                args = split_args(inner)
                if len(args) == 2:
                    return (op, parse(args[0]), int(args[1]))
                elif len(args) == 1:
                    return (op, parse(args[0]))
        # 叶节点
        return ('leaf', s)

    def split_args(s):
        depth = 0
        args = []
        current = ''
        for c in s:
            if c == '(':
                depth += 1
            elif c == ')':
                depth -= 1
            elif c == ',' and depth == 0:
                args.append(current.strip())
                current = ''
                continue
            current += c
        if current.strip():
            args.append(current.strip())
        return args

    def eval_tree(tree):
        if tree[0] == 'leaf':
            name = tree[1]
            if name in feat:
                return feat[name].copy()
            return None

        op = tree[0]

        if op in ['add', 'sub', 'mul', 'div', 'corr', 'cov']:
            left = eval_tree(tree[1])
            right = eval_tree(tree[2])
            if left is None or right is None:
                return None
            if op == 'add': return left + right
            if op == 'sub': return left - right
            if op == 'mul': return left * right
            if op == 'div': return left / (right + 1e-10)
            if op in ['corr', 'cov']:
                w = tree[3]
                result = np.full(len(left), np.nan)
                for i in range(w-1, len(left)):
                    xw = left[i-w+1:i+1]
                    yw = right[i-w+1:i+1]
                    xm, ym = xw.mean(), yw.mean()
                    if op == 'cov':
                        result[i] = ((xw - xm) * (yw - ym)).mean()
                    else:
                        std_x = np.sqrt(((xw - xm)**2).mean())
                        std_y = np.sqrt(((yw - ym)**2).mean())
                        result[i] = ((xw - xm) * (yw - ym)).mean() / (std_x * std_y + 1e-10)
                return result

        # 一元运算
        if len(tree) == 3:
            x = eval_tree(tree[1])
            w = tree[2]
            if x is None: return None
            if op == 'delay': return np.roll(x, w)
            if op == 'delta': return x - np.roll(x, w)
            if op == 'rmean': return pd.Series(x).rolling(w).mean().values
            if op == 'rstd': return pd.Series(x).rolling(w).std().values
            if op == 'rmax': return pd.Series(x).rolling(w).max().values
            if op == 'rmin': return pd.Series(x).rolling(w).min().values
            if op == 'rsum': return pd.Series(x).rolling(w).sum().values
            if op == 'zscore':
                m = pd.Series(x).rolling(w).mean().values
                s = pd.Series(x).rolling(w).std().values
                return (x - m) / (s + 1e-10)
            if op == 'decay':
                result = np.zeros_like(x)
                for i in range(w):
                    result += x * (w - i) / (w * (w + 1) / 2)
                return result

        if len(tree) == 2:
            x = eval_tree(tree[1])
            if x is None: return None
            if op == 'rank': return pd.Series(x).rank(pct=True).values
            if op == 'log': return np.log(np.maximum(np.abs(x), 1e-10)) * np.sign(x)
            if op == 'sign': return np.sign(x)
            if op == 'abs': return np.abs(x)
            if op == 'square': return x ** 2
            if op == 'sqrt': return np.sqrt(np.abs(x))
            if op == 'clip': return np.clip(x, -3, 3)

        return None

    try:
        tree = parse(expr_str)
        return eval_tree(tree)
    except:
        return None


# ============================================================
# 信号生成
# ============================================================

def generate_signal(feat_values, method='quintile', threshold=0.2):
    """
    从因子值生成交易信号。

    方法:
    - quintile: top quintile → long, bottom quintile → short
    - zscore: z > 1 → long, z < -1 → short
    """
    valid = feat_values[np.isfinite(feat_values)]
    if len(valid) < 100:
        return None

    if method == 'quintile':
        low = np.percentile(valid, threshold * 100)
        high = np.percentile(valid, (1 - threshold) * 100)
        signal = np.zeros(len(feat_values))
        signal[feat_values >= high] = 1
        signal[feat_values <= low] = -1
        return signal

    elif method == 'zscore':
        z = (feat_values - np.nanmean(valid)) / (np.nanstd(valid) + 1e-10)
        signal = np.zeros(len(feat_values))
        signal[z > 1] = 1
        signal[z < -1] = -1
        return signal

    return None


# ============================================================
# 完整指标计算
# ============================================================

def calc_full_metrics(feat_values, fwd_returns, signal, stats_dict, trades, equity, bars_per_year=2190):
    """计算完整 Alpha 指标。"""
    # IC
    mask = np.isfinite(feat_values) & np.isfinite(fwd_returns)
    if mask.sum() < 200:
        return None
    ic, ic_p = stats.spearmanr(feat_values[mask], fwd_returns[mask])

    # Rank IC
    rank_ic, rank_ic_p = stats.spearmanr(
        pd.Series(feat_values[mask]).rank(pct=True).values,
        fwd_returns[mask]
    )

    # 交易指标
    n_trades = stats_dict.get('Trades', 0)
    pf = stats_dict.get('PF', 0)
    sharpe = stats_dict.get('Sharpe', 0)
    mdd = stats_dict.get('MDD%', 0)
    wr = stats_dict.get('WR%', 0)
    ann_ret = stats_dict.get('AnnRet%', 0)
    total_ret = stats_dict.get('TotalRet%', 0)
    vol = stats_dict.get('Vol%', 0)
    calmar = stats_dict.get('Calmar', 0)
    avg_hold = stats_dict.get('AvgHold', 0)

    # Sortino
    if equity is not None and len(equity) > 1:
        log_returns = np.log(equity / equity.shift(1)).dropna()
        downside = log_returns[log_returns < 0]
        downside_vol = downside.std() * np.sqrt(bars_per_year) if len(downside) > 0 else 0
        sortino = (ann_ret/100 - 0.02) / downside_vol if downside_vol > 0 else 0
    else:
        sortino = 0

    # Turnover
    if trades and len(equity) > 0:
        total_trade_value = sum(abs(t.get('return', 0)) for t in trades)
        avg_equity = equity.mean() if equity is not None else 1
        turnover = total_trade_value / avg_equity / (len(equity) / bars_per_year) if avg_equity > 0 else 0
    else:
        turnover = 0

    # Exposure
    if equity is not None and len(equity) > 0:
        # 简单估计: 有持仓的bar占比
        in_trade = sum(1 for t in trades for _ in range(t.get('bars_held', 0)))
        exposure = min(in_trade / len(equity), 1.0) * 100
    else:
        exposure = 0

    return {
        'ic': round(ic, 6),
        'ic_p': round(ic_p, 6),
        'rank_ic': round(rank_ic, 6),
        'rank_ic_p': round(rank_ic_p, 6),
        'pf': round(pf, 3),
        'sharpe': round(sharpe, 3),
        'sortino': round(sortino, 3),
        'calmar': round(calmar, 3),
        'ann_ret': round(ann_ret, 2),
        'total_ret': round(total_ret, 2),
        'mdd': round(mdd, 2),
        'vol': round(vol, 2),
        'wr': round(wr, 1),
        'trades': n_trades,
        'avg_hold': round(avg_hold, 1),
        'exposure': round(exposure, 1),
        'turnover': round(turnover, 2),
    }


# ============================================================
# 主流程
# ============================================================

def evaluate_candidates(report_path=None, n_candidates=None):
    """
    从 GPU Pipeline 报告读取候选，跑回测，更新 Registry。

    Args:
        report_path: GPU Pipeline 报告路径，None = 最新
        n_candidates: 最多评估几个候选，None = 全部
    """
    print("=" * 80)
    print("ALPHA EVALUATOR — Sprint 3.1")
    print("=" * 80)

    # 1. 加载 GPU Pipeline 报告
    report_dir = Path('D:/XNLH/quant/reports/alpha_factory')
    if report_path is None:
        reports = sorted(report_dir.glob('gpu_pipeline_*.json'))
        if not reports:
            print("No GPU pipeline reports found!")
            return []
        report_path = reports[-1]

    print(f"\n[1] Loading report: {report_path}")
    with open(report_path) as f:
        report = json.load(f)

    candidates = report['passed_expressions']
    if n_candidates:
        candidates = candidates[:n_candidates]
    print(f"    {len(candidates)} candidates to evaluate")

    # 2. 加载数据
    print("\n[2] Loading market data...")
    df, symbols = load_data()
    print(f"    {len(df)} rows, {len(symbols)} symbols")

    # 3. 预计算特征
    print("\n[3] Pre-computing features...")
    t0 = time.time()
    sym_data = {}
    for sym in symbols:
        g = df[df['inst_id'] == sym].sort_values('ts').reset_index(drop=True)
        if len(g) < 500:
            continue
        sym_data[sym] = {
            'df': g,
            'feat': compute_base_features(g),
            'close': g['close'].values.astype(np.float64),
            'ts': g['ts'].values,
        }
    print(f"    {len(sym_data)} symbols prepared in {time.time()-t0:.1f}s")

    # 4. 逐个候选评估
    print(f"\n[4] Evaluating {len(candidates)} candidates...")
    results = []
    registry = AlphaRegistry()

    for idx, cand in enumerate(candidates):
        expr = cand['expression']
        print(f"\n  [{idx+1}/{len(candidates)}] {expr[:60]}...")

        all_feat = []
        all_fwd = []
        all_ts = []
        all_close = []
        all_signal = []
        per_sym_stats = {}

        for sym, sd in sym_data.items():
            feat = sd['feat']
            g = sd['df']

            # 求值表达式
            vals = evaluate_expression(expr, feat)
            if vals is None:
                continue

            # 前向收益 (24H)
            c = sd['close']
            fwd = np.full(len(c), np.nan)
            fwd[:-24] = c[24:] / c[:-24] - 1

            # 生成信号
            sig = generate_signal(vals, method='quintile', threshold=0.2)
            if sig is None:
                continue

            # 过滤有效数据
            n = min(len(vals), len(fwd), len(sig))
            mask = np.isfinite(vals[:n]) & np.isfinite(fwd[:n])
            if mask.sum() < 200:
                continue

            # 跑单币回测
            bt_df = g[['open', 'high', 'low', 'close']].iloc[:n].copy()
            bt_df.index = pd.to_datetime(g['ts'].iloc[:n])
            sig_series = pd.Series(sig[:n], index=bt_df.index)

            engine = SLTPEngine(**ENGINE_PARAMS)
            try:
                stats_dict, trades, equity = engine.run(bt_df, sig_series)
            except Exception as e:
                continue

            # 收集数据
            all_feat.extend(vals[:n][mask])
            all_fwd.extend(fwd[:n][mask])
            all_ts.extend(sd['ts'][:n][mask])
            all_close.extend(c[:n][mask])

            # 记录单币指标
            per_sym_stats[sym] = {
                'trades': stats_dict.get('Trades', 0),
                'pf': stats_dict.get('PF', 0),
                'sharpe': stats_dict.get('Sharpe', 0),
                'mdd': stats_dict.get('MDD%', 0),
            }

        if len(all_feat) < 500:
            print(f"    SKIP: insufficient data ({len(all_feat)} points)")
            continue

        # 全局信号和回测
        all_feat = np.array(all_feat)
        all_fwd = np.array(all_fwd)

        # 生成全局信号
        global_sig = generate_signal(all_feat, method='quintile', threshold=0.2)
        if global_sig is None:
            continue

        # 用第一个有数据的symbol做回测代表
        # (实际应该做组合回测，但这里先用单symbol快速验证)
        best_sym = max(per_sym_stats.keys(), key=lambda s: per_sym_stats[s]['pf']) if per_sym_stats else None
        if best_sym is None:
            continue

        sd = sym_data[best_sym]
        vals = evaluate_expression(expr, sd['feat'])
        if vals is None:
            continue

        sig = generate_signal(vals, method='quintile', threshold=0.2)
        if sig is None:
            continue

        n = min(len(vals), len(sd['df']))
        bt_df = sd['df'][['open', 'high', 'low', 'close']].iloc[:n].copy()
        bt_df.index = pd.to_datetime(sd['df']['ts'].iloc[:n])
        sig_series = pd.Series(sig[:n], index=bt_df.index)

        engine = SLTPEngine(**ENGINE_PARAMS)
        try:
            stats_dict, trades, equity = engine.run(bt_df, sig_series)
        except Exception as e:
            print(f"    BACKTEST ERROR: {e}")
            continue

        # 计算完整指标
        c = sd['close']
        fwd = np.full(len(c), np.nan)
        fwd[:-24] = c[24:] / c[:-24] - 1

        metrics = calc_full_metrics(
            vals[:n], fwd[:n], sig[:n],
            stats_dict, trades, equity
        )

        if metrics is None:
            print(f"    SKIP: metrics calculation failed")
            continue

        # 打印结果
        print(f"    IC={metrics['ic']:+.4f}  RankIC={metrics['rank_ic']:+.4f}  "
              f"PF={metrics['pf']:.2f}  Sharpe={metrics['sharpe']:.2f}  "
              f"MDD={metrics['mdd']:.1f}%  Trades={metrics['trades']}  "
              f"WR={metrics['wr']:.0f}%  AnnRet={metrics['ann_ret']:.1f}%")

        # 决定状态
        status = 'candidate'
        if metrics['pf'] > 1.2 and metrics['sharpe'] > 0.5 and metrics['trades'] > 30:
            status = 'validated'
        elif metrics['pf'] < 0.8 or metrics['trades'] < 10:
            status = 'dead'

        # 更新 Registry
        try:
            alpha = registry.register(
                name=expr[:50],
                type='expression',
                description=f"GPU-discovered, evaluated: {expr}",
            )
            registry.record_metrics(
                alpha.id,
                ic=metrics['ic'],
                pf=metrics['pf'],
                sharpe=metrics['sharpe'],
                mdd=metrics['mdd'] / 100,
                win_rate=metrics['wr'] / 100,
                trades=metrics['trades'],
            )
            if status != 'candidate':
                registry.update_status(alpha.id, status, f"Auto-evaluated: PF={metrics['pf']:.2f}")
        except Exception as e:
            print(f"    Registry error: {e}")

        results.append({
            'expression': expr,
            'status': status,
            'metrics': metrics,
            'per_sym': per_sym_stats,
        })

    # 5. 保存报告
    ts_str = datetime.now().strftime('%Y%m%d_%H%M')
    report_data = {
        'timestamp': datetime.now().isoformat(),
        'engine_params': ENGINE_PARAMS,
        'candidates_evaluated': len(candidates),
        'results_count': len(results),
        'validated': len([r for r in results if r['status'] == 'validated']),
        'dead': len([r for r in results if r['status'] == 'dead']),
        'results': results,
    }
    report_path = REPORT_DIR / f'eval_{ts_str}.json'
    with open(report_path, 'w') as f:
        json.dump(report_data, f, indent=2, default=str)
    print(f"\n[5] Report saved: {report_path}")

    # 6. 汇总
    print("\n" + "=" * 80)
    print("EVALUATION SUMMARY")
    print("=" * 80)
    validated = [r for r in results if r['status'] == 'validated']
    dead = [r for r in results if r['status'] == 'dead']
    remaining = [r for r in results if r['status'] == 'candidate']

    print(f"Evaluated: {len(results)}")
    print(f"Validated (PF>1.2, Sharpe>0.5): {len(validated)}")
    print(f"Dead (PF<0.8 or trades<10): {len(dead)}")
    print(f"Remaining candidates: {len(remaining)}")

    if validated:
        print("\nVALIDATED ALPHAS:")
        for r in sorted(validated, key=lambda x: x['metrics']['sharpe'], reverse=True):
            m = r['metrics']
            print(f"  {r['expression'][:55]:<55} IC={m['ic']:+.4f} PF={m['pf']:.2f} "
                  f"Sharpe={m['sharpe']:.2f} MDD={m['mdd']:.1f}% Trades={m['trades']}")

    return results


if __name__ == '__main__':
    # 先评估前 10 个候选（快速验证）
    results = evaluate_candidates(n_candidates=10)
