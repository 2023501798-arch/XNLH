import os
import shutil

scripts_dir = 'd:/XNLH/quant/scripts'
archive_dir = 'd:/XNLH/quant/archive/202608_data_investigation'
os.makedirs(archive_dir, exist_ok=True)

files_to_archive = [
    'why_2025.py',
    'check_2025_june.py',
    'definitive_spot_vs_futures.py',
    'btc_ic_yearly.py',
    'btc_oi_price_truth.py',
    'find_volume_boundary.py',
    'check_btc_history.py',
    'check_raw_granularity.py',
    'data_audit.py',
    'data_audit_deep.py',
    'download_vision_klines.py',
    'download_futures_klines.py',
    'download_vision_oi_local.py',
    '_check_sol.py',
    '_download_vision_oi.py',
    'gated_backtest_futures.py',
    'gated_backtest_4yr.py',
    'full_backtest_4yr.py',
    'run_full_backtest_clean.py',
    'single_symbol_gated_backtest.py',
    'single_symbol_raw_backtest.py',
    'verify_kline_source.py',
    'fix_data_gaps.py',
    'fix_final.py',
    'oi_alignment_check.py',
    'ic_profitability_test.py',
    'ic_recovery_analysis.py',
    'ic_timeline.py',
    'oi_deep_analysis.py',
    'oi_threshold_robust.py',
    'per_symbol_gate_backtest.py',
    'run_gate_compare.py',
    'walk_forward_activity.py',
]

moved = 0
for fname in files_to_archive:
    src = os.path.join(scripts_dir, fname)
    dst = os.path.join(archive_dir, fname)
    if os.path.exists(src):
        shutil.move(src, dst)
        moved += 1
        print(f"Moved {fname} -> {archive_dir}")

print(f"\nTotal moved to archive: {moved}")
