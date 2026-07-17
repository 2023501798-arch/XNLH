"""
Alpha Genome — Alpha 完整画像
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import sqlite3
import pandas as pd
import numpy as np


def classify_family(name, alpha_type):
    n = name.lower()
    t = alpha_type.lower()

    if 'funding' in n or 'fund_z' in n or 'fund_mr' in n:
        return 'Order Flow', 'Funding'
    if 'oi_' in n or 'cascade' in n:
        return 'Order Flow', 'OI'
    if 'pca' in n:
        return 'Market State', 'PCA'
    if 'ica' in n:
        return 'Market State', 'ICA'
    if 'mi_' in n:
        return 'Market State', 'Information Theory'
    if 'regime' in n or 'bull' in n or 'bear' in n:
        return 'Market State', 'Regime'
    if 'resonance' in n:
        return 'Interaction', 'Resonance'
    if 'cross' in n:
        return 'Interaction', 'Cross Asset'
    if any(x in n for x in ['xau', 'gold', 'dxy', 'spy', 'qqq']):
        return 'Macro', 'Commodity'

    if t == 'expression':
        if any(x in n for x in ['ret_', 'mom_', 'rsi', 'streak', 'green_']):
            return 'Price Dynamics', 'Momentum'
        if any(x in n for x in ['dd_', 'range_pos']):
            return 'Price Dynamics', 'Mean Reversion'
        if any(x in n for x in ['vol_', 'volatility_', 'vratio_']):
            return 'Price Dynamics', 'Volatility'
        if any(x in n for x in ['range_ratio', 'gap']):
            return 'Price Dynamics', 'Breakout'
        return 'Price Dynamics', 'Other'

    return 'Other', 'Other'


def estimate_confidence(ic, trades, years):
    if trades < 30 or years < 0.5:
        return 'Low'
    if abs(ic) > 0.05 and trades > 100:
        return 'High'
    if abs(ic) > 0.03 and trades > 50:
        return 'Medium'
    return 'Low'


def build_genome():
    conn = sqlite3.connect('D:/XNLH/data/alpha_registry.db')
    alphas = pd.read_sql(
        "SELECT name, type, status, ic, pf, sharpe, mdd, win_rate, trades, description "
        "FROM alphas WHERE status IN ('validated', 'research') ORDER BY ABS(ic) DESC",
        conn,
    )
    conn.close()

    print("Total alphas: {}".format(len(alphas)))
    print()
    print("=== Alpha Genome ===")
    header = "{:<45} {:<18} {:<15} {:>8} {:<8}".format("Name", "Family", "Sub", "IC", "Conf")
    print(header)
    print("-" * 100)

    genome = []
    family_counts = {}

    for _, row in alphas.iterrows():
        family, sub_family = classify_family(row['name'], row['type'])
        confidence = estimate_confidence(row['ic'], row['trades'], 5.0)

        regime = 'Both'
        if 'bull' in row['name'].lower():
            regime = 'Bull'
        elif 'bear' in row['name'].lower():
            regime = 'Bear'

        genome.append({
            'name': row['name'],
            'type': row['type'],
            'family': family,
            'sub_family': sub_family,
            'ic': row['ic'],
            'pf': row['pf'],
            'sharpe': row['sharpe'],
            'mdd': row['mdd'],
            'win_rate': row['win_rate'],
            'trades': row['trades'],
            'regime': regime,
            'confidence': confidence,
        })

        key = "{}/{}".format(family, sub_family)
        family_counts[key] = family_counts.get(key, 0) + 1

        name_str = row['name'][:45]
        ic_val = row['ic']
        line = "{:<45} {:<18} {:<15} {:>+8.4f} {:<8}".format(
            name_str, family, sub_family, ic_val, confidence
        )
        if abs(ic_val) > 0.03 or row['trades'] > 100:
            print(line)

    print()
    print("=== Family Distribution ===")
    for key, cnt in sorted(family_counts.items(), key=lambda x: -x[1]):
        print("  {:<35} {:>3} alphas".format(key, cnt))

    genome_df = pd.DataFrame(genome)
    genome_df.to_csv('D:/XNLH/quant/reports/alpha_genome.csv', index=False)
    print("\nGenome saved.")

    return genome_df


if __name__ == '__main__':
    build_genome()
