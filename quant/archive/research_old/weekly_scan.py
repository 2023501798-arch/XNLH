"""
每周 Alpha 扫描

自动执行:
1. fetch_spcx.py — 拉取最新数据
2. feature_scanner.py — 扫描特征
3. cluster_features.py — 去重聚类
4. 生成 Weekly Alpha Report

用法:
    cd D:/XNLH/quant
    python research/weekly_scan.py
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import subprocess
import pandas as pd
from datetime import datetime
from pathlib import Path

REPORT_DIR = Path('D:/XNLH/quant/reports')
REPORT_DIR.mkdir(parents=True, exist_ok=True)

def run(cmd, desc):
    print(f'\n  [{desc}]')
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        print(f'  ERROR: {result.stderr[:200]}')
        return False
    print(result.stdout[-500:] if len(result.stdout) > 500 else result.stdout)
    return True

def main():
    now = datetime.now()
    print('=' * 60)
    print(f'  Weekly Alpha Scan: {now.strftime("%Y-%m-%d %H:%M")}')
    print('=' * 60)

    # Step 1: 拉取最新数据
    run('python data/fetch_spcx.py', 'Fetch SPCX Data')

    # Step 2: BTC 扫描
    run('python research/tests/feature_scanner.py --market btc --timeframe 4h', 'BTC Feature Scan')

    # Step 3: SPCX 扫描
    run('python research/tests/feature_scanner.py --market spcx --timeframe 15m', 'SPCX Feature Scan')

    # Step 4: SPCX 聚类
    run('python research/tests/cluster_features.py', 'SPCX Feature Clustering')

    # Step 5: 生成报告
    print('\n  [Weekly Report]')
    report_path = REPORT_DIR / f'weekly_{now.strftime("%Y%m%d")}.md'

    # 读取扫描结果
    btc_csv = Path('D:/XNLH/quant/research/candidates_btc_4h.csv')
    spcx_csv = Path('D:/XNLH/quant/research/candidates_spcx_15m.csv')
    spcx_families = Path('D:/XNLH/quant/research/spcx_15m_families.csv')

    lines = [
        f'# Weekly Alpha Report — {now.strftime("%Y-%m-%d")}',
        '',
        '## BTC 4H',
    ]

    if btc_csv.exists():
        btc = pd.read_csv(btc_csv)
        lines.append(f'- Significant features: {len(btc)}')
        top = btc.head(5)
        lines.append('- Top 5:')
        for _, r in top.iterrows():
            lines.append(f'  - {r["feature"]} (fwd={int(r["fwd"])}): IC={r["ic"]:+.4f}')

    lines.extend(['', '## SPCX 15m'])

    if spcx_csv.exists():
        spcx = pd.read_csv(spcx_csv)
        lines.append(f'- Significant features: {len(spcx)}')
        top = spcx.head(5)
        lines.append('- Top 5:')
        for _, r in top.iterrows():
            lines.append(f'  - {r["feature"]} (fwd={int(r["fwd"])}): IC={r["ic"]:+.4f}')

    if spcx_families.exists():
        fams = pd.read_csv(spcx_families)
        lines.extend(['', '## SPCX Feature Families', f'- Total: {len(fams)}'])
        for _, r in fams.head(5).iterrows():
            lines.append(f'  - {r["representative"]}: IC={r["ic"]:+.4f} ({r["size"]} members)')

    lines.extend([
        '',
        '## Alpha Registry Status',
        '- BTC ret_6h: Shadow (running)',
        '- SPCX trend_20_100: Research (accumulating data)',
        '- SPCX vol_48: Archived (not tradable)',
        '- BTCTrend MA20/100: Archived',
    ])

    report = '\n'.join(lines)
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write(report)
    print(f'  Saved to {report_path}')

    print('\n' + '=' * 60)
    print('  Done.')
    print('=' * 60)

if __name__ == '__main__':
    main()
