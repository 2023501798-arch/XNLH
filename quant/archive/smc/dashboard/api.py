#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Dashboard API (FastAPI)

提供 RESTful API 给前端：
- /api/balance  - 账户余额
- /api/positions - 当前持仓
- /api/signals  - 信号历史
- /api/trades   - 交易记录
- /api/equity   - 权益曲线
- /api/status   - 系统状态
"""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pathlib import Path
import sys
import os

# 添加项目根目录到路径
PROJECT_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_DIR))

from config import OKX_CONFIG, STRATEGY_CONFIG, RISK_CONFIG
from trader.okx_trader import OKXTrader
from data.database import Database

app = FastAPI(title="XNLH 量化交易 Dashboard", version="1.0.0")

# CORS 配置
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 全局实例
trader = None
db = None

# 缓存
_status_cache = {"data": None, "time": 0}
_balance_cache = {"data": None, "time": 0}
CACHE_TTL = 30  # 30秒缓存


def get_trader() -> OKXTrader:
    """获取或创建 trader 实例"""
    global trader
    if trader is None:
        trader = OKXTrader(
            api_key=OKX_CONFIG['api_key'],
            api_secret=OKX_CONFIG['secret_key'],
            passphrase=OKX_CONFIG['passphrase'],
            use_demo=False
        )
    return trader


def get_db() -> Database:
    """获取或创建数据库实例"""
    global db
    if db is None:
        db = Database()
    return db


@app.get("/api/balance")
async def get_balance():
    """获取账户余额（带缓存）"""
    import time
    global _balance_cache

    # 检查缓存
    now = time.time()
    if _balance_cache["data"] and now - _balance_cache["time"] < CACHE_TTL:
        return _balance_cache["data"]

    try:
        t = get_trader()
        if t and t.api_connected:
            balance = t.get_balance()
            usdt = balance.get('USDT', {})
            result = {
                "success": True,
                "data": {
                    "equity": usdt.get('eq', 0),
                    "available": usdt.get('eq', 0) - usdt.get('frozen', 0),
                    "frozen": usdt.get('frozen', 0),
                }
            }
        else:
            result = {
                "success": True,
                "data": {"equity": 0, "available": 0, "frozen": 0}
            }
    except Exception as e:
        result = {"success": True, "data": {"equity": 0, "available": 0, "frozen": 0}}

    # 更新缓存
    _balance_cache["data"] = result
    _balance_cache["time"] = now
    return result


@app.get("/api/positions")
async def get_positions():
    """获取当前持仓（不阻塞）"""
    try:
        t = get_trader()
        if t and t.api_connected:
            positions = t.get_all_positions()
            return {"success": True, "data": positions}
        else:
            return {"success": True, "data": []}
    except Exception as e:
        return {"success": True, "data": []}


@app.get("/api/signals")
async def get_signals(limit: int = 20):
    """获取信号历史（优化：默认20条）"""
    try:
        database = get_db()
        with database._get_conn() as conn:
            rows = conn.execute("""
                SELECT ts, inst_id, direction, confidence, entry_price, stop_loss, take_profit, reason
                FROM signals
                ORDER BY ts DESC
                LIMIT ?
            """, [min(limit, 100)]).fetchall()  # 最多100条

        signals = [
            {
                "timestamp": row[0],
                "symbol": row[1],
                "direction": "buy" if row[2] == 1 else "sell",
                "confidence": row[3],
                "price": row[4],
                "stop_loss": row[5],
                "take_profit": row[6],
                "reason": row[7],
            }
            for row in rows
        ]
        return {"success": True, "data": signals}
    except Exception as e:
        return {"success": True, "data": []}


@app.get("/api/trades")
async def get_trades(limit: int = 50):
    """获取交易记录"""
    try:
        database = get_db()
        with database._get_conn() as conn:
            rows = conn.execute("""
                SELECT ts, inst_id, side, entry_price, exit_price, size, pnl, pnl_pct, exit_type
                FROM trades
                ORDER BY ts DESC
                LIMIT ?
            """, [limit]).fetchall()

        trades = [
            {
                "timestamp": row[0],
                "symbol": row[1],
                "direction": row[2],
                "entry_price": row[3],
                "exit_price": row[4],
                "size": row[5],
                "pnl": row[6],
                "pnl_pct": row[7],
                "exit_type": row[8],
            }
            for row in rows
        ]
        return {"success": True, "data": trades}
    except Exception as e:
        return {"success": True, "data": []}


@app.get("/api/equity")
async def get_equity(limit: int = 100):
    """获取权益曲线"""
    try:
        database = get_db()
        with database._get_conn() as conn:
            rows = conn.execute("""
                SELECT ts, equity, drawdown
                FROM equity
                ORDER BY ts DESC
                LIMIT ?
            """, [limit]).fetchall()

        equity_data = [
            {
                "timestamp": row[0],
                "equity": row[1],
                "drawdown": row[2],
            }
            for row in rows
        ]
        return {"success": True, "data": equity_data}
    except Exception as e:
        return {"success": True, "data": []}


@app.get("/api/status")
async def get_status():
    """获取系统状态（不依赖 OKX 连接）"""
    return {
        "success": True,
        "data": {
            "api_connected": trader is not None and trader.api_connected if trader else False,
            "strategy": STRATEGY_CONFIG,
            "risk": RISK_CONFIG,
            "symbol": STRATEGY_CONFIG['symbol'],
            "leverage": STRATEGY_CONFIG['leverage'],
        }
    }


@app.get("/api/risk")
async def get_risk():
    """获取风控状态"""
    return {
        "success": True,
        "data": {
            "max_drawdown": RISK_CONFIG.get('max_drawdown', 0.25),
            "daily_loss_limit": RISK_CONFIG.get('daily_loss_limit', 0.05),
            "consecutive_loss_limit": RISK_CONFIG.get('consecutive_loss_limit', 5),
            "cooldown_hours": RISK_CONFIG.get('cooldown_hours', 24),
            "current_drawdown": 0,
            "can_trade": True,
        }
    }


@app.get("/api/logs")
async def get_logs(limit: int = 200):
    """获取系统日志"""
    log_file = Path("/opt/xnlh/smc/logs/smc.log")
    if not log_file.exists():
        # 本地路径
        log_file = Path(__file__).parent.parent / "logs" / "smc.log"

    lines = []
    if log_file.exists():
        try:
            with open(log_file, 'r', encoding='utf-8') as f:
                lines = f.readlines()[-limit:]
            lines = [l.rstrip() for l in lines]
        except Exception:
            pass
    return {"lines": lines}


# 引擎控制状态
_engine_running = False
_state_file = Path(__file__).parent.parent / "state" / "running"


@app.post("/api/start")
async def start_engine():
    """启动引擎"""
    import subprocess
    try:
        result = subprocess.run(
            ["sudo", "systemctl", "start", "smc"],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0:
            return {"status": "ok", "running": True}
        else:
            return {"status": "error", "msg": result.stderr}
    except Exception as e:
        return {"status": "error", "msg": str(e)}


@app.post("/api/stop")
async def stop_engine():
    """停止引擎"""
    import subprocess
    try:
        result = subprocess.run(
            ["sudo", "systemctl", "stop", "smc"],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0:
            return {"status": "ok", "running": False}
        else:
            return {"status": "error", "msg": result.stderr}
    except Exception as e:
        return {"status": "error", "msg": str(e)}


# 挂载前端静态文件
# 优先使用新的 index.html，其次使用 frontend/dist
dashboard_dir = Path(__file__).parent
frontend_dist = dashboard_dir / "frontend" / "dist"

if (dashboard_dir / "index.html").exists():
    app.mount("/", StaticFiles(directory=str(dashboard_dir), html=True), name="dashboard")
elif frontend_dist.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn
    from config import DASHBOARD_CONFIG
    uvicorn.run(app, host=DASHBOARD_CONFIG['host'], port=DASHBOARD_CONFIG['port'])
