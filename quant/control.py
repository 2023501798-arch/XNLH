"""
XNLH Control Studio (系统集中控制器)
=====================================
Central control hub for XNLH quantitative platform.
"""
import sys
import os
import subprocess
import sqlite3
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

# ── Paths ─────────────────────────────────────────────────────────────────────
DB_TRADING = os.path.join(BASE_DIR, '..', 'data', 'trading_log.db')
if not os.path.exists(DB_TRADING):
    DB_TRADING = '/opt/xnlh/data/trading_log.db'

RESEARCH_DIR = os.path.join(BASE_DIR, 'research')
DECISION_PATH = os.path.join(RESEARCH_DIR, 'EXP_001_ALPHA_EDGE_AUDIT', 'Decision.md')

# ── ANSI Formatting ───────────────────────────────────────────────────────────
C_RESET   = '\033[0m'
C_BOLD    = '\033[1m'
C_DIM     = '\033[2m'
C_CYAN    = '\033[36m'
C_GREEN   = '\033[32m'
C_YELLOW  = '\033[33m'
C_RED     = '\033[31m'
C_BLUE    = '\033[34m'
C_MAGENTA = '\033[35m'
C_WHITE   = '\033[37m'

# ── Box Drawing ───────────────────────────────────────────────────────────────
BOX_H   = '\u2500'  # ─
BOX_V   = '\u2502'  # │
BOX_LT  = '\u251c'  # ├
BOX_RT  = '\u2524'  # ┤
BOX_DH  = '\u2550'  # ═
BOX_DV  = '\u2551'  # ║
BOX_DTL = '\u2554'  # ╔
BOX_DTR = '\u2557'  # ╗
BOX_DBL = '\u255a'  # ╚
BOX_DBR = '\u255d'  # ╝

W = 82  # terminal width

def hline(char=BOX_H, w=W):
    return char * w

def box_title(text, w=W):
    inner = w - 4
    pad = inner - len(text)
    left_pad = pad // 2
    right_pad = pad - left_pad
    return (f"{BOX_DTL}{BOX_DH * (w-2)}{BOX_DTR}\n"
            f"{BOX_DV} {' ' * left_pad}{C_BOLD}{C_CYAN}{text}{C_RESET}{' ' * right_pad} {BOX_DV}\n"
            f"{BOX_DBL}{BOX_DH * (w-2)}{BOX_DBR}")

def section(title):
    return f"\n{C_DIM}{BOX_LT}{BOX_H}{BOX_H} {C_RESET}{C_BOLD}{title}{C_RESET} {C_DIM}{BOX_H * (W - len(title) - 6)}{BOX_RT}{C_RESET}"

# ── Database Queries ──────────────────────────────────────────────────────────
def query_state_vector():
    """Pull live stats from trading_log.db"""
    stats = {
        'trades': 0, 'equity': 0.0, 'capital': 547.0,
        'open_pos': 0, 'last_trade_time': '-', 'last_trade_sym': '-',
        'last_trade_dir': '-', 'last_trade_pnl': 0.0, 'last_trade_exit': '-',
        'wins': 0, 'losses': 0
    }
    if not os.path.exists(DB_TRADING):
        return stats
    try:
        conn = sqlite3.connect(DB_TRADING, timeout=5)
        # Trade count
        r = conn.execute("SELECT count(*) FROM trades").fetchone()
        stats['trades'] = r[0] if r else 0
        # Win/Loss
        r = conn.execute("SELECT count(*) FROM trades WHERE pnl_pct > 0").fetchone()
        stats['wins'] = r[0] if r else 0
        r = conn.execute("SELECT count(*) FROM trades WHERE pnl_pct <= 0").fetchone()
        stats['losses'] = r[0] if r else 0
        # Latest equity
        r = conn.execute("SELECT equity, capital FROM equity ORDER BY ts DESC LIMIT 1").fetchone()
        if r:
            stats['equity'] = r[0]
            stats['capital'] = r[1] if r[1] else r[0]
        # Open positions
        r = conn.execute("SELECT count(*) FROM shadow_positions").fetchone()
        stats['open_pos'] = r[0] if r else 0
        # Last trade
        r = conn.execute("SELECT symbol, direction, pnl_pct, exit_type, ts FROM trades ORDER BY rowid DESC LIMIT 1").fetchone()
        if r:
            stats['last_trade_sym'] = r[0] or '-'
            stats['last_trade_dir'] = r[1] or '-'
            stats['last_trade_pnl'] = r[2] or 0.0
            stats['last_trade_exit'] = r[3] or '-'
            stats['last_trade_time'] = r[4][:16] if r[4] else '-'
        conn.close()
    except Exception:
        pass
    return stats

# ── Display Functions ─────────────────────────────────────────────────────────
def clear():
    os.system('cls' if os.name == 'nt' else 'clear')

def show_header():
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    print(box_title("XNLH Control Studio"))
    print(f"{C_DIM}  {now}{C_RESET}")

def show_state_vector_panel():
    s = query_state_vector()
    wr = (s['wins'] / s['trades'] * 100) if s['trades'] > 0 else 0
    pnl_total = s['equity'] - s['capital'] if s['capital'] > 0 else 0
    pnl_pct = (pnl_total / s['capital'] * 100) if s['capital'] > 0 else 0
    pnl_color = C_GREEN if pnl_total >= 0 else C_RED

    progress = int(s['trades'] / 500 * 20)
    bar = f"{'#' * progress}{'.' * (20 - progress)}"

    print(section("LIVE SYSTEM STATUS"))
    print(f"  Equity          {C_BOLD}{s['equity']:.2f} U{C_RESET}    PnL  {pnl_color}{pnl_total:+.2f} U ({pnl_pct:+.1f}%){C_RESET}")
    print(f"  Trades          {C_BOLD}{s['trades']}{C_RESET} / 500     [{bar}]  {C_DIM}{s['trades']/5:.0f}% Phase Progress{C_RESET}")
    print(f"  Win Rate        {C_GREEN}{wr:.1f}%{C_RESET}  ({s['wins']}W / {s['losses']}L)    Active Pos  {s['open_pos']}")

    lp = s['last_trade_pnl']
    lp_color = C_GREEN if lp and lp > 0 else C_RED
    print(f"  Last Trade      {s['last_trade_sym']} {s['last_trade_dir']}  {lp_color}{(lp or 0)*100:+.2f}%{C_RESET}  via {s['last_trade_exit']}  {C_DIM}{s['last_trade_time']}{C_RESET}")
    print(f"  Governance      {C_MAGENTA}[LOCKED]{C_RESET} Decision.md Hands-off Commitment (Day 8/60)")

def show_main_menu():
    print(section("SYSTEM MODULES"))
    subsystems = [
        ('1', 'State Observer & Residual Audit',       '状态观测与实盘对账（1:1 对账/滑点/时延）'),
        ('2', 'Dynamics & Feedback Analytics',         '动态反馈与期望值追踪（E(X)/Markov/复利）'),
        ('3', 'Disturbance & Robustness Laboratory',    '敏感性与攻击测试（时延攻击/高原/Drift）'),
        ('4', 'Causality & System Identification',     '因果性辨识与验证（No-Lookahead/Pipeline）'),
        ('5', 'System Governance & Ops',                '运维管理与系统治理（同步/备份/健康/决议）'),
    ]
    for key, name, desc in subsystems:
        print(f"  {C_CYAN}[{key}]{C_RESET}  {C_BOLD}{name:<38}{C_RESET} {C_DIM}{desc}{C_RESET}")
    print(f"  {C_RED}[0]{C_RESET}  Exit Studio")
    print(f"{C_DIM}{hline()}{C_RESET}")

# ── Subsystem Menus ───────────────────────────────────────────────────────────
def run_submodule(script_path, desc):
    print(f"\n{C_DIM}{hline()}{C_RESET}")
    print(f"  {C_BOLD}>>> [Executing Submodule] {desc}{C_RESET}")
    print(f"  {C_DIM}Path: {script_path}{C_RESET}")
    print(f"{C_DIM}{hline()}{C_RESET}\n")
    if not os.path.exists(script_path):
        print(f"  {C_RED}[ERROR]{C_RESET} Script not found: {script_path}")
        return
    try:
        subprocess.run([sys.executable, script_path], check=True)
    except subprocess.CalledProcessError as e:
        print(f"\n  {C_RED}[ERROR]{C_RESET} Exit code: {e.returncode}")
    except Exception as e:
        print(f"\n  {C_RED}[ERROR]{C_RESET} {e}")

def run_pytest(test_path, desc):
    print(f"\n{C_DIM}{hline()}{C_RESET}")
    print(f"  {C_BOLD}>>> [Executing Pytest] {desc}{C_RESET}")
    print(f"{C_DIM}{hline()}{C_RESET}\n")
    try:
        subprocess.run([sys.executable, "-m", "pytest", test_path, "-v"], check=True)
    except Exception as e:
        print(f"\n  {C_RED}[ERROR]{C_RESET} {e}")

def view_file(path, max_lines=60):
    if not os.path.exists(path):
        print(f"  {C_RED}[ERROR]{C_RESET} File not found: {path}")
        return
    print(f"\n{C_DIM}{hline()}{C_RESET}")
    print(f"  {C_BOLD}>>> [Reading Document] {os.path.basename(path)}{C_RESET}")
    print(f"{C_DIM}{hline()}{C_RESET}\n")
    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()
    for i, line in enumerate(lines[:max_lines]):
        print(f"  {C_DIM}{i+1:3d}{C_RESET}  {line.rstrip()}")
    if len(lines) > max_lines:
        print(f"\n  {C_DIM}... ({len(lines) - max_lines} more lines){C_RESET}")

def subsystem_1_observer():
    while True:
        clear()
        show_header()
        print(section("SUB1: STATE OBSERVER & RESIDUAL AUDIT (状态观测与实盘对账)"))
        items = [
            ('1', '1:1 Live vs Backtest Observer Audit', 'backtest/compare_live_vs_backtest.py'),
            ('2', 'Live Trades PnL & Exit Attribution',  'scripts/audit_live_trades_pnl.py'),
            ('3', 'Master 48h Actuator & Slippage Audit', 'scripts/master_audit_past_2days.py'),
            ('4', 'OrderBook Imbalance (OBI) & Slippage', 'analysis/orderbook_slippage_analyzer.py'),
            ('5', 'Long/Short Directional Bias Audit',   'scripts/analyze_direction_breakdown.py'),
        ]
        for k, name, script in items:
            print(f"  {C_CYAN}[{k}]{C_RESET}  {name:<42} {C_DIM}{script}{C_RESET}")
        print(f"  {C_YELLOW}[b]{C_RESET}  Back to Main Menu")

        c = input(f"\n  {C_CYAN}>{C_RESET} ").strip()
        if c == '1':
            run_submodule(os.path.join(BASE_DIR, 'backtest', 'compare_live_vs_backtest.py'), '1:1 Observer Audit')
        elif c == '2':
            run_submodule(os.path.join(BASE_DIR, 'scripts', 'audit_live_trades_pnl.py'), 'Live Trades PnL Audit')
        elif c == '3':
            run_submodule(os.path.join(BASE_DIR, 'scripts', 'master_audit_past_2days.py'), '48h Slippage & Actuator Audit')
        elif c == '4':
            run_submodule(os.path.join(BASE_DIR, 'analysis', 'orderbook_slippage_analyzer.py'), 'OBI & Slippage Analyzer')
        elif c == '5':
            run_submodule(os.path.join(BASE_DIR, 'scripts', 'analyze_direction_breakdown.py'), 'Directional Bias Audit')
        elif c in ['b', '0', 'q']:
            break
        input(f"\n  {C_DIM}Press Enter to continue...{C_RESET}")

def subsystem_2_dynamics():
    while True:
        clear()
        show_header()
        print(section("SUB2: DYNAMICS & FEEDBACK ANALYTICS (动态反馈与期望值追踪)"))
        items = [
            ('1', 'Expectancy E(X) & Exit Attribution',   'analysis/generate_research_tearsheet.py'),
            ('2', 'Rolling Expectancy State Dynamics',    'analysis/rolling_expectancy_tracker.py'),
            ('3', 'Bootstrap Monte Carlo & Markov Chain', 'analysis/bootstrap_and_markov_analysis.py'),
            ('4', 'Extreme Risk Metric (95%/99% VaR & CVaR)', 'analysis/risk_var_cvar.py'),
            ('5', 'Monthly Historical Return & Compounding', 'scripts/calc_monthly_historical.py'),
            ('6', 'Exit Type Frequency & Breakdown',       'scripts/exit_reasons_breakdown_2026.py'),
        ]
        for k, name, script in items:
            print(f"  {C_CYAN}[{k}]{C_RESET}  {name:<42} {C_DIM}{script}{C_RESET}")
        print(f"  {C_YELLOW}[b]{C_RESET}  Back to Main Menu")

        c = input(f"\n  {C_CYAN}>{C_RESET} ").strip()
        if c == '1':
            run_submodule(os.path.join(BASE_DIR, 'analysis', 'generate_research_tearsheet.py'), 'Expectancy & Exit Attribution')
        elif c == '2':
            run_submodule(os.path.join(BASE_DIR, 'analysis', 'rolling_expectancy_tracker.py'), 'Rolling Expectancy Dynamics')
        elif c == '3':
            run_submodule(os.path.join(BASE_DIR, 'analysis', 'bootstrap_and_markov_analysis.py'), 'Bootstrap & Markov Analysis')
        elif c == '4':
            run_submodule(os.path.join(BASE_DIR, 'analysis', 'risk_var_cvar.py'), 'VaR & CVaR Extreme Risk Engine')
        elif c == '5':
            run_submodule(os.path.join(BASE_DIR, 'scripts', 'calc_monthly_historical.py'), 'Monthly Return Analysis')
        elif c == '6':
            run_submodule(os.path.join(BASE_DIR, 'scripts', 'exit_reasons_breakdown_2026.py'), 'Exit Type Breakdown')
        elif c in ['b', '0', 'q']:
            break
        input(f"\n  {C_DIM}Press Enter to continue...{C_RESET}")

def subsystem_3_robustness():
    while True:
        clear()
        show_header()
        print(section("SUB3: DISTURBANCE & ROBUSTNESS LAB (敏感性与攻击测试)"))
        items = [
            ('1', 'Dead-time Latency & Cost Attack Suite', 'analysis/sensitivity_and_attack_suite.py'),
            ('2', 'High-Speed Vectorized Backtest Engine',  'backtest/vectorized_engine.py'),
            ('3', 'Edge Drift & Alpha Decay Audit',        'analysis/edge_drift_and_freeze_audit.py'),
            ('4', 'Walk-Forward Rolling Window Audit',     'backtest/walk_forward_window.py'),
            ('5', 'Strategy Rule Ablation Study',          'backtest/ablation_study.py'),
            ('6', 'Historical Extreme Drawdown Analysis',  'scripts/analyze_historical_drawdowns.py'),
        ]
        for k, name, script in items:
            print(f"  {C_CYAN}[{k}]{C_RESET}  {name:<42} {C_DIM}{script}{C_RESET}")
        print(f"  {C_YELLOW}[b]{C_RESET}  Back to Main Menu")

        c = input(f"\n  {C_CYAN}>{C_RESET} ").strip()
        if c == '1':
            run_submodule(os.path.join(BASE_DIR, 'analysis', 'sensitivity_and_attack_suite.py'), 'Latency & Attack Suite')
        elif c == '2':
            run_submodule(os.path.join(BASE_DIR, 'backtest', 'vectorized_engine.py'), 'High-Speed Vectorized Engine')
        elif c == '3':
            run_submodule(os.path.join(BASE_DIR, 'analysis', 'edge_drift_and_freeze_audit.py'), 'Edge Drift Audit')
        elif c == '4':
            run_submodule(os.path.join(BASE_DIR, 'backtest', 'walk_forward_window.py'), 'Walk Forward Window')
        elif c == '5':
            run_submodule(os.path.join(BASE_DIR, 'backtest', 'ablation_study.py'), 'Ablation Study')
        elif c == '6':
            run_submodule(os.path.join(BASE_DIR, 'scripts', 'analyze_historical_drawdowns.py'), 'Extreme Drawdown Analysis')
        elif c in ['b', '0', 'q']:
            break
        input(f"\n  {C_DIM}Press Enter to continue...{C_RESET}")

def subsystem_4_verification():
    while True:
        clear()
        show_header()
        print(section("SUB4: CAUSALITY & SYSTEM IDENTIFICATION (因果性辨识与验证)"))
        items = [
            ('1', 'No-Lookahead Formal Proof Test',        'tests/test_regime_no_lookahead.py'),
            ('2', 'Full Pytest Suite Integration Test',     'pytest tests/'),
            ('3', 'Full Validation Pipeline Protocol Run',  'validation/pipeline.py'),
        ]
        for k, name, script in items:
            print(f"  {C_CYAN}[{k}]{C_RESET}  {name:<42} {C_DIM}{script}{C_RESET}")
        print(f"  {C_YELLOW}[b]{C_RESET}  Back to Main Menu")

        c = input(f"\n  {C_CYAN}>{C_RESET} ").strip()
        if c == '1':
            run_pytest(os.path.join(BASE_DIR, 'tests', 'test_regime_no_lookahead.py'), 'No-Lookahead Causality Test')
        elif c == '2':
            run_pytest(os.path.join(BASE_DIR, 'tests'), 'Full Pytest Suite')
        elif c == '3':
            run_submodule(os.path.join(BASE_DIR, 'validation', 'pipeline.py'), 'Validation Pipeline Run')
        elif c in ['b', '0', 'q']:
            break
        input(f"\n  {C_DIM}Press Enter to continue...{C_RESET}")

def subsystem_5_governance():
    while True:
        clear()
        show_header()
        print(section("SUB5: SYSTEM GOVERNANCE & OPS (运维管理与系统治理)"))
        items = [
            ('1', 'Fetch & Sync Cloud Production DB',      'scripts/fetch_latest_to_local_db.py'),
            ('2', 'Persistent System State Backup',        'scripts/backup.py'),
            ('3', 'Full System Health Architecture Audit', 'scripts/system_health_audit.py'),
            ('4', 'View Governance Decision.md (Locked)',  'research/EXP_001.../Decision.md'),
            ('5', 'View Operational SYSTEM_MANUAL.md',      'SYSTEM_MANUAL.md'),
        ]
        for k, name, script in items:
            print(f"  {C_CYAN}[{k}]{C_RESET}  {name:<42} {C_DIM}{script}{C_RESET}")
        print(f"  {C_YELLOW}[b]{C_RESET}  Back to Main Menu")

        c = input(f"\n  {C_CYAN}>{C_RESET} ").strip()
        if c == '1':
            run_submodule(os.path.join(BASE_DIR, 'scripts', 'fetch_latest_to_local_db.py'), 'Sync Cloud DB')
        elif c == '2':
            run_submodule(os.path.join(BASE_DIR, 'scripts', 'backup.py'), 'System Backup')
        elif c == '3':
            run_submodule(os.path.join(BASE_DIR, 'scripts', 'system_health_audit.py'), 'Health Architecture Audit')
        elif c == '4':
            view_file(DECISION_PATH)
        elif c == '5':
            view_file(os.path.join(BASE_DIR, 'SYSTEM_MANUAL.md'))
        elif c in ['b', '0', 'q']:
            break
        input(f"\n  {C_DIM}Press Enter to continue...{C_RESET}")

# ── Direct CLI Aliases ────────────────────────────────────────────────────────
CLI_MAP = {
    'audit': ('backtest/compare_live_vs_backtest.py', '1:1 Observer Audit'),
    'observer': ('backtest/compare_live_vs_backtest.py', '1:1 Observer Audit'),
    'tearsheet': ('analysis/generate_research_tearsheet.py', 'Expectancy Tearsheet'),
    'rolling': ('analysis/rolling_expectancy_tracker.py', 'Rolling Expectancy Dynamics'),
    'attack': ('analysis/sensitivity_and_attack_suite.py', 'Latency & Attack Suite'),
    'sensitivity': ('analysis/sensitivity_and_attack_suite.py', 'Parameter Sensitivity Plateau'),
    'drift': ('analysis/edge_drift_and_freeze_audit.py', 'Edge Drift Audit'),
    'bootstrap': ('analysis/bootstrap_and_markov_analysis.py', 'Bootstrap & Markov Analysis'),
    'var': ('analysis/risk_var_cvar.py', 'VaR & CVaR Risk Engine'),
    'cvar': ('analysis/risk_var_cvar.py', 'VaR & CVaR Risk Engine'),
    'vectorized': ('backtest/vectorized_engine.py', 'High-Speed Vectorized Engine'),
    'fast': ('backtest/vectorized_engine.py', 'High-Speed Vectorized Engine'),
    'obi': ('analysis/orderbook_slippage_analyzer.py', 'OBI & Slippage Analyzer'),
    'slippage': ('analysis/orderbook_slippage_analyzer.py', 'OBI & Slippage Analyzer'),
    'compare-engines': ('backtest/cross_engine_comparison.py', 'Cross-Engine Alignment & Bias Audit'),
    'crash': ('analysis/historical_flash_crash_stress_test.py', 'Historical 5 Black Swan Flash Crash Stress Test'),
    'blackswan': ('analysis/historical_flash_crash_stress_test.py', 'Historical 5 Black Swan Flash Crash Stress Test'),
    'portfolio': ('analysis/portfolio_correlation_analyzer.py', 'Multi-Asset Portfolio Correlation & Diversification'),
    'corr': ('analysis/portfolio_correlation_analyzer.py', 'Multi-Asset Portfolio Correlation & Diversification'),
    'ic': ('analysis/factor_ic_decay_analyzer.py', 'Factor IC Decay & Alphalens Evaluation'),
    'alphalens': ('analysis/factor_ic_decay_analyzer.py', 'Factor IC Decay & Alphalens Evaluation'),
    'montecarlo': ('analysis/monte_carlo_stress_test.py', 'Monte Carlo Stress Test & Probability of Ruin'),
    'ruin': ('analysis/monte_carlo_stress_test.py', 'Monte Carlo Stress Test & Probability of Ruin'),
    'health': ('scripts/system_health_audit.py', 'Full System Health Audit'),
    'sync': ('scripts/fetch_latest_to_local_db.py', 'Sync Cloud Production DB'),
    'backup': ('scripts/backup.py', 'System State Backup'),
}

# ── Main Control Loop ─────────────────────────────────────────────────────────
def main():
    if len(sys.argv) > 1:
        cmd = sys.argv[1].lower()
        if cmd in CLI_MAP:
            rel_path, desc = CLI_MAP[cmd]
            run_submodule(os.path.join(BASE_DIR, rel_path), desc)
        elif cmd in ['test', 'pytest']:
            run_pytest(os.path.join(BASE_DIR, 'tests', 'test_regime_no_lookahead.py'), 'No-Lookahead Causality Test')
        else:
            print(f"Unknown CLI command: {cmd}")
            print(f"Available CLI aliases: {', '.join(sorted(CLI_MAP.keys()))}")
        return

    while True:
        clear()
        show_header()
        show_state_vector_panel()
        show_main_menu()

        try:
            choice = input(f"  {C_CYAN}>{C_RESET} ").strip()
        except (KeyboardInterrupt, EOFError):
            print(f"\n  {C_DIM}Exiting Control Studio.{C_RESET}")
            break

        if choice in ['0', 'q', 'exit']:
            print(f"\n  {C_DIM}Exiting Control Studio.{C_RESET}")
            break

        if choice == '1':
            subsystem_1_observer()
        elif choice == '2':
            subsystem_2_dynamics()
        elif choice == '3':
            subsystem_3_robustness()
        elif choice == '4':
            subsystem_4_verification()
        elif choice == '5':
            subsystem_5_governance()
        else:
            print(f"\n  {C_YELLOW}[WARN]{C_RESET} Invalid choice: {choice}")
            input(f"\n  {C_DIM}Press Enter to continue...{C_RESET}")

if __name__ == '__main__':
    main()
