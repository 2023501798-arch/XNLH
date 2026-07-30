import sqlite3
import pandas as pd
import numpy as np

def audit_live():
    conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    df = pd.read_sql('SELECT trade_id, symbol, direction, entry_price, exit_price, pnl, pnl_pct, reason, ts, signal_period FROM trades ORDER BY rowid ASC', conn)
    conn.close()

    print("==================================================")
    print("      线上实盘运行全量交易对账与统计报告          ")
    print("==================================================")

    total_trades = len(df)
    print(f"实盘总已结交易笔数: {total_trades} 笔")

    if total_trades == 0:
        print("尚无已结交易。")
        return

    wins = df[df['pnl'] > 0]
    losses = df[df['pnl'] < 0]

    win_count = len(wins)
    loss_count = len(losses)
    win_rate = (win_count / total_trades) * 100 if total_trades > 0 else 0

    total_pnl = df['pnl'].sum()
    gross_profit = wins['pnl'].sum() if len(wins) > 0 else 0
    gross_loss = abs(losses['pnl'].sum()) if len(losses) > 0 else 0
    pf = (gross_profit / gross_loss) if gross_loss > 0 else (gross_profit if gross_profit > 0 else 0)

    print(f"胜率 (Win Rate)  : {win_rate:.1f}% ({win_count} 胜 / {loss_count} 负)")
    print(f"盈亏比 (PF)      : {pf:.2f}")
    print(f"实盘累计净收益(USDT): {total_pnl:+.4f} USDT")

    print("\n--- 各标的分拆表现 ---")
    for sym in ['BTC', 'HYPE', 'ZEC']:
        sub = df[df['symbol'] == sym]
        if len(sub) == 0:
            continue
        sub_wins = sub[sub['pnl'] > 0]
        sub_losses = sub[sub['pnl'] < 0]
        sub_wr = (len(sub_wins) / len(sub)) * 100
        sub_pnl = sub['pnl'].sum()
        print(f"  > {sym:4s}: {len(sub):2d} 笔 | 胜率: {sub_wr:5.1f}% | 净收益: {sub_pnl:+.4f} USDT")

    print("\n--- 过去 48 小时实盘逐笔明细 ---")
    print(df[['ts', 'symbol', 'direction', 'entry_price', 'exit_price', 'pnl', 'pnl_pct', 'reason']].to_string())

if __name__ == '__main__':
    audit_live()
