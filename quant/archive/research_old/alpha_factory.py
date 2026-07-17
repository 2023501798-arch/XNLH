"""
Alpha Factory v2 — 假设驱动 + 自动化

每天自动运行:
1. 拉取最新数据 (BTC/ETH/AAVE + SPCX)
2. 假设驱动特征计算 (不是随机扫描)
3. IC 验证 + 去重
4. 生成报告 (新增 vs 上期对比)
5. 循环运行

用法:
    python research/alpha_factory.py              # 单次运行
    python research/alpha_factory.py --loop       # 每天循环
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import duckdb, pandas as pd, numpy as np
from scipy import stats
import talib
from datetime import datetime
from pathlib import Path
import logging
import warnings
warnings.filterwarnings('ignore')

LOG_DIR = Path('D:/XNLH/quant/logs')
LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(LOG_DIR / 'alpha_factory.log'),
        logging.StreamHandler(),
    ]
)
logger = logging.getLogger('alpha_factory')

DB_PATH = 'D:/XNLH/data/market_data.duckdb'
REPORT_DIR = Path('D:/XNLH/quant/reports')
REPORT_DIR.mkdir(parents=True, exist_ok=True)

# ============================================================
# 数据加载 — 主力: BTC/ETH/AAVE (数据充分)
# ============================================================

def load_data():
    """加载所有数据"""
    con = duckdb.connect(DB_PATH, read_only=True)
    data = {}

    # 主力: BTC/ETH/AAVE (多年数据)
    for inst, bar in [('BTC-USDT-SWAP', '1H'), ('BTC-USDT-SWAP', '4H'),
                      ('ETH-USDT-SWAP', '1H'), ('AAVE-USDT-SWAP', '1H')]:
        try:
            df = con.execute(f"SELECT ts as timestamp, open, high, low, close, vol FROM klines WHERE inst_id='{inst}' AND bar='{bar}' ORDER BY ts").fetchdf()
            if not df.empty:
                df['timestamp'] = pd.to_datetime(df['timestamp'])
                df = df.set_index('timestamp')
                df = df[df.index >= '2020-01-01']
                name = inst.replace('-USDT-SWAP', '') + '_' + bar
                data[name] = df
        except:
            pass

    # 辅助: SPCX (数据少，作为参考)
    for tf in ['1h', '15m']:
        try:
            df = con.execute(f'SELECT timestamp, open, high, low, close, vol FROM spcx_{tf} ORDER BY timestamp').fetchdf()
            if not df.empty:
                df['timestamp'] = pd.to_datetime(df['timestamp'])
                df = df.set_index('timestamp')
                data[f'SPCX_{tf}'] = df
        except:
            pass

    con.close()
    return data


# ============================================================
# 假设驱动特征 — 每个特征对应一个市场假设
# ============================================================

HYPOTHESES = {
    # --- 均值回归 ---
    'ret_short': {
        'desc': '短期过度波动后回归均值',
        'features': lambda df: {
            'ret_6': df['close'].pct_change(6),
            'ret_12': df['close'].pct_change(12),
        },
        'direction': 'reversal',  # IC 应该为负
    },
    'bb_position': {
        'desc': '价格触及布林带边界后回归',
        'features': lambda df: _bb_features(df),
        'direction': 'reversal',
    },
    # --- 动量延续 ---
    'momentum_medium': {
        'desc': '中期动量延续',
        'features': lambda df: {
            'ret_24': df['close'].pct_change(24),
            'ret_48': df['close'].pct_change(48),
        },
        'direction': 'continuation',
    },
    # --- 波动率 ---
    'vol_regime': {
        'desc': '高波动后均值回归',
        'features': lambda df: _vol_features(df),
        'direction': 'reversal',
    },
    # --- 趋势 ---
    'trend_strength': {
        'desc': '趋势强度预测未来收益',
        'features': lambda df: _trend_features(df),
        'direction': 'continuation',
    },
    # --- 资金流 ---
    'money_flow': {
        'desc': '资金流入/流出预测价格',
        'features': lambda df: _flow_features(df),
        'direction': 'continuation',
    },
    # --- 跨市场 ---
    'cross_market': {
        'desc': 'BTC/ETH/AAVE 之间的领先关系',
        'features': lambda df: _cross_features(df),
        'direction': 'varies',
    },
}


def _bb_features(df):
    close = df['close'].values
    bb_u, bb_m, bb_l = talib.BBANDS(close, timeperiod=20)
    return {
        'bb_pos': (close - bb_m) / (bb_u - bb_l + 1e-10),
    }


def _vol_features(df):
    close = df['close']
    log_ret = np.log(close / close.shift(1))
    vol = df['vol']
    return {
        'vol_12': log_ret.rolling(12).std() * np.sqrt(12),
        'vol_24': log_ret.rolling(24).std() * np.sqrt(24),
        'vol_z': (vol - vol.rolling(50).mean()) / (vol.rolling(50).std() + 1e-10),
    }


def _trend_features(df):
    close = df['close']
    return {
        'trend_10_50': (close.rolling(10).mean() - close.rolling(50).mean()) / (close.rolling(50).mean() + 1e-10),
        'trend_20_100': (close.rolling(20).mean() - close.rolling(100).mean()) / (close.rolling(100).mean() + 1e-10),
        'adx': pd.Series(talib.ADX(df['high'].values, df['low'].values, close.values, timeperiod=14), index=close.index),
    }


def _flow_features(df):
    close = df['close']
    high = df['high']
    low = df['low']
    vol = df['vol']
    result = {}
    if vol.sum() > 0:
        result['mfi'] = pd.Series(talib.MFI(high.values, low.values, close.values, vol.values, timeperiod=14), index=close.index)
        obv = pd.Series(talib.OBV(close.values, vol.values), index=close.index)
        result['obv_chg_12'] = obv.pct_change(12)
    return result


def _cross_features(df):
    """跨市场特征 (需要外部数据，这里留空)"""
    return {}


# ============================================================
# 扫描 + 验证
# ============================================================

def scan_hypotheses(data):
    """假设驱动扫描"""
    all_results = []

    for market_name, df in data.items():
        if len(df) < 500:
            continue

        close = df['close']

        # 确定 forward period
        if '4H' in market_name:
            fwd_list = [6, 12, 24]
        elif '15m' in market_name:
            fwd_list = [4, 12, 24, 48]
        else:
            fwd_list = [6, 12, 24]

        for hyp_name, hyp in HYPOTHESES.items():
            try:
                features = hyp['features'](df)
            except:
                continue

            for fname, feat in features.items():
                if feat is None:
                    continue
                if not isinstance(feat, pd.Series):
                    feat = pd.Series(feat, index=df.index)

                for fwd in fwd_list:
                    fwd_ret = close.pct_change(fwd).shift(-fwd)
                    valid = pd.concat([feat, fwd_ret], axis=1).dropna()
                    if len(valid) < 50:
                        continue
                    x, y = valid.iloc[:, 0], valid.iloc[:, 1]
                    if x.std() < 1e-10:
                        continue
                    ic, p = stats.spearmanr(x, y)
                    if np.isnan(ic):
                        continue

                    # 检查方向是否符合假设
                    direction_ok = True
                    if hyp['direction'] == 'reversal' and ic > 0:
                        direction_ok = False
                    elif hyp['direction'] == 'continuation' and ic < 0:
                        direction_ok = False

                    all_results.append({
                        'hypothesis': hyp_name,
                        'feature': fname,
                        'market': market_name,
                        'fwd': fwd,
                        'ic': round(ic, 4),
                        'p': round(p, 6),
                        'n': len(valid),
                        'direction_ok': direction_ok,
                        'desc': hyp['desc'],
                    })

    return all_results


def deduplicate(results):
    """去重: 同一 market + hypothesis 只保留最强"""
    results.sort(key=lambda x: abs(x['ic']), reverse=True)
    seen = set()
    unique = []
    for r in results:
        key = f'{r["market"]}_{r["hypothesis"]}'
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return unique


# ============================================================
# 报告生成
# ============================================================

def generate_report(results, data_info):
    """生成报告"""
    now = datetime.now()
    date_str = now.strftime('%Y-%m-%d')

    lines = [
        f'# Alpha Factory Report — {date_str}',
        '',
        '## 数据状态',
    ]
    for name, info in data_info.items():
        lines.append(f'- {name}: {info["rows"]} bars, {info["first"]} ~ {info["last"]}')

    lines.extend(['', '## 假设驱动扫描结果', ''])

    # 按假设分组
    by_hyp = {}
    for r in results:
        hyp = r['hypothesis']
        if hyp not in by_hyp:
            by_hyp[hyp] = []
        by_hyp[hyp].append(r)

    for hyp_name, hyp_results in by_hyp.items():
        desc = hyp_results[0]['desc']
        sig_count = sum(1 for r in hyp_results if r['p'] < 0.05 and r['direction_ok'])
        total = len(hyp_results)

        lines.append(f'### {hyp_name} ({desc})')
        lines.append(f'显著/符合方向: {sig_count}/{total}')
        lines.append('')

        # Top 3
        sorted_r = sorted(
            [r for r in hyp_results if r['p'] < 0.05 and r['direction_ok']],
            key=lambda x: abs(x['ic']),
            reverse=True
        )
        for r in sorted_r[:3]:
            lines.append(f'- {r["feature"]} ({r["market"]}, fwd={r["fwd"]}): IC={r["ic"]:+.4f}, p={r["p"]:.4f}')
        if not sorted_r:
            lines.append('- 无显著结果')
        lines.append('')

    # 汇总
    sig_all = [r for r in results if r['p'] < 0.05 and r['direction_ok']]
    lines.extend([
        '## 汇总',
        f'- 总测试: {len(results)}',
        f'- 显著且方向正确: {len(sig_all)}',
        '',
    ])

    if sig_all:
        lines.append('### Top 10')
        lines.append('')
        lines.append('| # | Hypothesis | Feature | Market | Fwd | IC | p |')
        lines.append('|---|-----------|---------|--------|-----|-----|---|')
        for i, r in enumerate(sorted(sig_all, key=lambda x: abs(x['ic']), reverse=True)[:10]):
            lines.append(f'| {i+1} | {r["hypothesis"]} | {r["feature"]} | {r["market"]} | {r["fwd"]} | {r["ic"]:+.4f} | {r["p"]:.4f} |')

    lines.extend(['', f'*Generated: {now.strftime("%Y-%m-%d %H:%M")}*'])

    report = '\n'.join(lines)
    report_path = REPORT_DIR / f'alpha_factory_{date_str}.md'
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write(report)

    csv_path = REPORT_DIR / f'candidates_{date_str}.csv'
    pd.DataFrame(results).to_csv(csv_path, index=False)

    return report_path, csv_path


# ============================================================
# 主流程
# ============================================================

def run_once():
    """运行一次"""
    logger.info('Alpha Factory v2 starting...')

    # 1. 加载数据
    logger.info('Loading data...')
    data = load_data()
    data_info = {}
    for name, df in data.items():
        data_info[name] = {
            'rows': len(df),
            'first': str(df.index[0])[:10],
            'last': str(df.index[-1])[:10],
        }
    logger.info(f'Loaded {len(data)} datasets: {list(data.keys())}')

    # 2. 假设驱动扫描
    logger.info('Scanning hypotheses...')
    results = scan_hypotheses(data)
    logger.info(f'Found {len(results)} tests')

    # 3. 去重
    unique = deduplicate(results)
    sig = [r for r in unique if r['p'] < 0.05 and r['direction_ok']]
    logger.info(f'{len(unique)} unique, {len(sig)} significant & direction-correct')

    # 4. 生成报告
    logger.info('Generating report...')
    report_path, csv_path = generate_report(unique, data_info)
    logger.info(f'Report: {report_path}')

    # 5. 输出摘要
    now_str = datetime.now().strftime('%Y-%m-%d %H:%M')
    print()
    print('=' * 60)
    print(f'  Alpha Factory v2 — {now_str}')
    print('=' * 60)
    print(f'  Datasets: {len(data)}')
    print(f'  Hypotheses: {len(HYPOTHESES)}')
    print(f'  Tests: {len(results)}')
    print(f'  Significant: {len(sig)}')
    print()

    # 按假设分组摘要
    by_hyp = {}
    for r in sig:
        hyp = r['hypothesis']
        if hyp not in by_hyp:
            by_hyp[hyp] = []
        by_hyp[hyp].append(r)

    for hyp, items in by_hyp.items():
        best = max(items, key=lambda x: abs(x['ic']))
        print(f'  {hyp}: {len(items)} signals, best IC={best["ic"]:+.4f} ({best["feature"]})')

    if not sig:
        print('  No significant signals found.')

    print('=' * 60)
    return unique


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Alpha Factory v2')
    parser.add_argument('--loop', action='store_true', help='Run daily loop')
    args = parser.parse_args()

    if args.loop:
        import time
        while True:
            try:
                run_once()
            except Exception as e:
                logger.error(f'Error: {e}')
            now = datetime.utcnow()
            next_run = now.replace(hour=0, minute=0, second=0, microsecond=0) + pd.Timedelta(days=1)
            wait = (next_run - now).total_seconds()
            logger.info(f'Next run: {next_run} (wait {wait/3600:.1f}h)')
            time.sleep(wait)
    else:
        run_once()


if __name__ == '__main__':
    main()
