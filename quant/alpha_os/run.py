"""
Alpha Operating System — Main Runner
=====================================
Orchestrates: Live Data → Features → Alpha → Shadow Portfolio

Usage:
    python alpha_os/run.py              # Single cycle
    python alpha_os/run.py --live       # Continuous mode
    python alpha_os/run.py --status     # Show current status
"""
import sys
import os
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')

# === 强规则：实盘代码的第一行永远是获取进程锁 ===
def acquire_process_lock():
    lock_file_path = os.path.join(os.path.dirname(__file__), 'alpha_os.lock')
    try:
        if os.name == 'posix':
            import fcntl
            f = open(lock_file_path, 'w')
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return f
        else:
            import msvcrt
            f = open(lock_file_path, 'w')
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            return f
    except Exception as e:
        print(f"[PROCESS LOCK ERROR] 无法获取进程锁，另一进程在运行中: {e}")
        sys.exit(1)

_process_lock = acquire_process_lock()

import sqlite3
import time
from datetime import datetime

DB_PATH = 'D:/XNLH/data/alpha_os.db'

from live_data import init_db, create_exchange, fetch_all, show_status as data_status
from live_feature import compute_all_features, save_features, print_features
from live_alpha import LiveAlpha, save_signals, print_signals
from shadow_portfolio import ShadowPortfolio, save_snapshot, print_performance


class AlphaOS:
    """
    Alpha Operating System.
    Orchestrates the full pipeline.
    """

    def __init__(self):
        self.conn = sqlite3.connect(DB_PATH)
        self.exchange = create_exchange()
        self.alpha = LiveAlpha()
        self.portfolio = ShadowPortfolio()

    def run_cycle(self):
        """Run one complete cycle."""
        print(f'\n[{datetime.now().strftime("%H:%M:%S")}] Running cycle...')

        # 1. Fetch data
        print('  [1/4] Fetching data...')
        total = fetch_all(self.conn, self.exchange)
        print(f'    OHLCV={total["ohlcv"]} OI={total["oi"]} Funding={total["funding"]}')

        # 2. Compute features
        print('  [2/4] Computing features...')
        features = compute_all_features(self.conn)
        if features:
            save_features(self.conn, features)
            print_features(features)

        # 3. Generate signals
        print('  [3/4] Generating signals...')
        signals = self.alpha.get_all_signals(self.conn)
        if signals:
            save_signals(self.conn, signals)
            print_signals(signals)

        # 4. Update shadow portfolio
        print('  [4/4] Updating shadow portfolio...')
        # TODO: Connect signals to portfolio
        # For now, just show current status
        perf = self.portfolio.get_performance()
        if perf:
            print_performance(perf)

    def run_live(self, interval=300):
        """Run in live mode."""
        print(f'Alpha OS starting (interval={interval}s)')
        print('Press Ctrl+C to stop\n')

        while True:
            try:
                self.run_cycle()
                time.sleep(interval)
            except KeyboardInterrupt:
                print('\nAlpha OS stopped.')
                break
            except Exception as e:
                print(f'  Error: {e}')
                time.sleep(60)

    def show_status(self):
        """Show current system status."""
        print('='*60)
        print('  Alpha OS Status')
        print('='*60)

        data_status(self.conn)

        features = compute_all_features(self.conn)
        if features:
            print_features(features)

        signals = self.alpha.get_all_signals(self.conn)
        if signals:
            print_signals(signals)

    def close(self):
        """Close connections."""
        self.conn.close()


# ============================================================
#  CLI
# ============================================================

if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Alpha Operating System')
    parser.add_argument('--live', action='store_true', help='Continuous mode')
    parser.add_argument('--status', action='store_true', help='Show status')
    parser.add_argument('--interval', type=int, default=300, help='Cycle interval (seconds)')
    args = parser.parse_args()

    alpha_os = AlphaOS()

    if args.status:
        alpha_os.show_status()
    elif args.live:
        alpha_os.run_live(args.interval)
    else:
        alpha_os.run_cycle()

    alpha_os.close()
