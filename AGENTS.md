# XNLH Agent Operation Guidelines

> **CRITICAL ENVIRONMENT RULE / 环境铁律**:
> All commands, tests, backtests, and python scripts for this project **MUST be executed in WSL (Ubuntu-24.04)**.
> **DO NOT** execute Linux scripts directly in Windows PowerShell / CMD.

### 1. Working Directory Mapping
- Windows: `D:\XNLH`
- WSL: `/mnt/d/XNLH` (Physical files are 100% synchronized in real-time)

### 2. Command Execution Standard
When executing terminal commands from Windows host:
```bash
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "<command>"
```

### 3. Python Environment
- Python Virtualenv: `~/xnlh-venv` in WSL
- `python`, `pytest`, `pip` are in global `PATH`.

### 4. Core Quantitative Rules
1. **Timezone**: System-wide timezone is **UTC ONLY**.
2. **Signal Parity**: Backtest engine and live engine MUST share the exact same signal generation function/file (`build_dual_mode_opening_signal`).
3. **Process Lock**: Live execution code MUST acquire process lock (`flock`) on the first line.
4. **Persistence**: All critical states (capital, positions, peak prices) MUST be persisted to SQLite immediately after change.
5. **Deployment**: Always complete and verify locally before uploading/deploying to cloud server (`python quant/scripts/deploy.py`).

Refer to `CLAUDE.md` and `quant/docs/SYSTEM_MANUAL.md` for full project documentation.
