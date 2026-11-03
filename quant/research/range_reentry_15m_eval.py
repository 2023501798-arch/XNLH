"""
E-20261103-RANGE-REENTRY-15M: 突破收回区间提前退出离线配对评估脚本
========================================================================
复现与验证规则:
1. 输入数据:
   - 1H 行情: data/alpha_os.db (Mode B 突破信号与开盘参考区间)
   - 15M 行情: data/hyperliquid_subhourly.db (104 只 HIP-2 标的)
2. 时间窗口:
   - 严格限定在盲测线前: 2026-09-12 00:30:00 至 2026-09-29 12:00:00 UTC
3. 费率口径:
   - Taker 费率: 0.864 bps (0.0000864)
   - 基础滑点: 2.0 bps (0.0002)
   - 止损滑点: 6.0 bps (3x 乘数)
   - 压力校验: 滑点翻倍 (基础 4.0 bps, 止损 12.0 bps)
"""

import argparse
import os
from pathlib import Path
import sqlite3
import sys
from typing import Dict, List, Tuple

_ROOT = str(Path(__file__).resolve().parents[2])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
_QUANT = os.path.join(_ROOT, "quant")
if _QUANT not in sys.path:
    sys.path.insert(0, _QUANT)

import numpy as np
import pandas as pd

from quant.config.paths import DATA_DIR
from quant.trading.signal_builder import build_breakout_opening_signal


def run_paired_evaluation(
    db_1h: str,
    db_sub: str,
    window_start: str = "2026-09-12 00:30:00",
    window_end: str = "2026-09-29 12:00:00",
    fee_taker: float = 0.0000864,
    slippage: float = 0.0002,
    stop_slippage_mult: float = 3.0,
    max_hold_hours: int = 3,
) -> pd.DataFrame:
    conn_sub = sqlite3.connect(db_sub)
    conn_1h = sqlite3.connect(db_1h)

    sub_symbols = [r[0] for r in conn_sub.execute("SELECT DISTINCT symbol FROM ohlcv_15m").fetchall()]

    results: List[Dict] = []

    for sub_sym in sub_symbols:
        bare_sym = sub_sym.replace("XYZ-", "")

        df_1h = pd.read_sql_query(
            "SELECT * FROM ohlcv_1h WHERE symbol = ? AND ts >= '2026-09-08' AND ts <= '2026-09-29 23:00:00' ORDER BY ts",
            conn_1h,
            params=(bare_sym,),
        )
        if len(df_1h) < 10:
            df_1h = pd.read_sql_query(
                "SELECT * FROM ohlcv_1h WHERE symbol = ? AND ts >= '2026-09-08' AND ts <= '2026-09-29 23:00:00' ORDER BY ts",
                conn_1h,
                params=(sub_sym,),
            )
        if len(df_1h) < 10:
            continue

        df_1h["symbol"] = bare_sym
        df_1h["ts"] = pd.to_datetime(df_1h["ts"], utc=True)
        df_1h = df_1h.sort_values("ts").reset_index(drop=True)

        df_15m = pd.read_sql_query(
            "SELECT * FROM ohlcv_15m WHERE symbol = ? AND ts >= ? AND ts <= '2026-09-29 23:00:00' ORDER BY ts",
            conn_sub,
            params=(sub_sym, window_start),
        )
        if df_15m.empty:
            continue
        df_15m["ts"] = pd.to_datetime(df_15m["ts"], utc=True)
        df_15m = df_15m.sort_values("ts").reset_index(drop=True)

        res_1h = build_breakout_opening_signal(bare_sym, df_1h, hold_hours=max_hold_hours)
        if res_1h is None or res_1h.empty:
            continue

        sig = res_1h["signal"]
        entries = res_1h[(sig != 0) & (sig.shift(1).fillna(0) == 0)]

        res_1h["date_utc"] = res_1h["ts"].dt.date
        res_1h["hour_utc"] = res_1h["ts"].dt.hour

        for idx, row in entries.iterrows():
            exec_idx = idx + 1
            if exec_idx >= len(res_1h):
                continue

            exec_bar = res_1h.iloc[exec_idx]
            entry_time = exec_bar["ts"]
            entry_time_str = entry_time.strftime("%Y-%m-%d %H:%M:%S")

            if not (window_start <= entry_time_str <= window_end):
                continue

            direction = int(row["signal"])
            open_price = float(exec_bar["open"])
            entry_price = open_price * (1.0 + slippage) if direction == 1 else open_price * (1.0 - slippage)

            sl_price = float(row["sl_price"])
            if np.isnan(sl_price) or sl_price <= 0:
                sl_price = entry_price * 0.97 if direction == 1 else entry_price * 1.03

            cur_date = row["date_utc"]
            day_bars = res_1h[res_1h["date_utc"] == cur_date]
            open_bar = day_bars.iloc[0]
            range_high = float(open_bar["high"])
            range_low = float(open_bar["low"])

            exit_time_max = entry_time + pd.Timedelta(hours=max_hold_hours)

            # === Group A: Baseline Plan C ===
            holding_1h = res_1h.iloc[exec_idx : exec_idx + max_hold_hours]
            exit_a_type = "timeout"
            exit_a_price = float(res_1h.iloc[min(exec_idx + max_hold_hours, len(res_1h) - 1)]["open"])
            exit_a_price = exit_a_price * (1.0 - slippage) if direction == 1 else exit_a_price * (1.0 + slippage)

            stop_p = sl_price
            peak_p = entry_price

            for _, h_bar in holding_1h.iterrows():
                h_o, h_h, h_l = float(h_bar["open"]), float(h_bar["high"]), float(h_bar["low"])

                # Fixed Stop Loss check
                if direction == 1 and h_l <= stop_p:
                    exit_a_type = "fixed_sl"
                    exit_a_price = (h_o if h_o <= stop_p else stop_p) * (1.0 - slippage * stop_slippage_mult)
                    break
                elif direction == -1 and h_h >= stop_p:
                    exit_a_type = "fixed_sl"
                    exit_a_price = (h_o if h_o >= stop_p else stop_p) * (1.0 + slippage * stop_slippage_mult)
                    break

                # Trailing stop update
                if direction == 1:
                    peak_p = max(peak_p, h_h)
                    if (peak_p / entry_price - 1.0) >= 0.015:
                        be_p = entry_price * 1.002
                        stop_p = max(stop_p, be_p, peak_p * 0.985)
                else:
                    peak_p = min(peak_p, h_l)
                    if (1.0 - peak_p / entry_price) >= 0.015:
                        be_p = entry_price * 0.998
                        stop_p = min(stop_p, be_p, peak_p * 1.015)

                # Take Profit 8%
                if direction == 1 and h_h >= entry_price * 1.08:
                    exit_a_type = "take_profit"
                    exit_a_price = (h_o if h_o >= entry_price * 1.08 else entry_price * 1.08) * (1.0 - slippage)
                    break
                elif direction == -1 and h_l <= entry_price * 0.92:
                    exit_a_type = "take_profit"
                    exit_a_price = (h_o if h_o <= entry_price * 0.92 else entry_price * 0.92) * (1.0 + slippage)
                    break

            ret_a_raw = (exit_a_price / entry_price - 1.0) if direction == 1 else (1.0 - exit_a_price / entry_price)
            ret_a_net = ret_a_raw - 2 * fee_taker

            # === Group B: 15m Range Re-entry Exit ===
            holding_15m = df_15m[(df_15m["ts"] >= entry_time) & (df_15m["ts"] < exit_time_max)].copy()
            exit_b_type = exit_a_type
            exit_b_price = exit_a_price
            early_exit_triggered = False

            if not holding_15m.empty:
                for bar_idx in range(len(holding_15m)):
                    cur_15m = holding_15m.iloc[bar_idx]
                    m_o, m_l, m_h, m_c = float(cur_15m["open"]), float(cur_15m["low"]), float(cur_15m["high"]), float(cur_15m["close"])

                    # SL-first check: initial SL hits within 15m bar
                    if direction == 1 and m_l <= sl_price:
                        exit_b_type = "fixed_sl"
                        exit_b_price = (m_o if m_o <= sl_price else sl_price) * (1.0 - slippage * stop_slippage_mult)
                        break
                    elif direction == -1 and m_h >= sl_price:
                        exit_b_type = "fixed_sl"
                        exit_b_price = (m_o if m_o >= sl_price else sl_price) * (1.0 + slippage * stop_slippage_mult)
                        break

                    # Re-entry check
                    reentry = (direction == 1 and m_c < range_high) or (direction == -1 and m_c > range_low)
                    if reentry:
                        early_exit_triggered = True
                        exit_b_type = "range_reentry_exit"
                        if bar_idx + 1 < len(holding_15m):
                            exec_p = float(holding_15m.iloc[bar_idx + 1]["open"])
                        else:
                            exec_p = m_c
                        exit_b_price = exec_p * (1.0 - slippage) if direction == 1 else exec_p * (1.0 + slippage)
                        break

            ret_b_raw = (exit_b_price / entry_price - 1.0) if direction == 1 else (1.0 - exit_b_price / entry_price)
            ret_b_net = ret_b_raw - 2 * fee_taker

            results.append({
                "symbol": bare_sym,
                "entry_time": entry_time_str,
                "direction": direction,
                "entry_price": entry_price,
                "range_high": range_high,
                "range_low": range_low,
                "exit_a_type": exit_a_type,
                "ret_a_net": ret_a_net,
                "exit_b_type": exit_b_type,
                "ret_b_net": ret_b_net,
                "delta_net_bps": (ret_b_net - ret_a_net) * 10000.0,
                "early_exit": early_exit_triggered,
            })

    conn_sub.close()
    conn_1h.close()
    return pd.DataFrame(results)


def main():
    parser = argparse.ArgumentParser(description="Evaluate 15M Range Re-entry Exit Candidate")
    parser.add_argument("--db-1h", default="/mnt/d/XNLH/data/alpha_os.db")
    parser.add_argument("--db-sub", default="/mnt/d/XNLH-wt/agy-research-range-exit-20261103/data/hyperliquid_subhourly.db")
    parser.add_argument("--stress", action="store_true", help="Run doubled slippage stress scenario")
    args = parser.parse_args()

    slippage = 0.0004 if args.stress else 0.0002
    print(f"=== Running Evaluation (Slippage: {slippage * 10000:.1f} bps, Stress: {args.stress}) ===")
    df = run_paired_evaluation(args.db_1h, args.db_sub, slippage=slippage)
    print(f"Total paired trades evaluated: {len(df)}")
    print(f"Group A Mean Net Return: {df['ret_a_net'].mean() * 100:.4f}% ({df['ret_a_net'].mean() * 10000:.1f} bps)")
    print(f"Group B Mean Net Return: {df['ret_b_net'].mean() * 100:.4f}% ({df['ret_b_net'].mean() * 10000:.1f} bps)")
    print(f"Mean Delta (B - A): {df['delta_net_bps'].mean():.2f} bps")
    print(f"Total Net Delta: {df['delta_net_bps'].sum():.1f} bps")
    print(f"Early Exit Triggered: {df['early_exit'].sum()} / {len(df)} ({df['early_exit'].mean() * 100:.1f}%)")

    win_a = (df["ret_a_net"] > 0).mean() * 100
    win_b = (df["ret_b_net"] > 0).mean() * 100
    print(f"Win Rate: Group A = {win_a:.2f}%, Group B = {win_b:.2f}%")

    saved_loss = df[(df["early_exit"]) & (df["delta_net_bps"] > 0)]
    cut_winner = df[(df["early_exit"]) & (df["delta_net_bps"] < 0)]
    print(f"Saved Loss: {len(saved_loss)} trades (+{saved_loss['delta_net_bps'].sum():.1f} bps)")
    print(f"Cut Winner / Added Loss: {len(cut_winner)} trades ({cut_winner['delta_net_bps'].sum():.1f} bps)")


if __name__ == "__main__":
    main()
