"""Replay the user's already-observed Oct-29 live incident, not an alpha/blind evaluation."""
import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "AGENTS.md").exists())
sys.path[:0] = [str(ROOT), str(ROOT / "quant")]
OUT = ROOT / "scratch/breakout-replay-20261029"
OUT.mkdir(parents=True, exist_ok=True)
SYMBOLS = ["AMD", "CRWV", "KORU", "NBIS", "NET"]
START = "2026-10-14 00:00:00"
END = "2026-10-30 00:00:00"
as_ms = lambda s: int(datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()*1000)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gate-db",type=Path,default=ROOT/"data/alpha_os.db")
    parser.add_argument("--ohlcv-db",type=Path,help="explicit read-only captured OHLCV source")
    args=parser.parse_args()
    gate_db=args.gate_db.resolve(strict=True)
    import pandas as pd
    from quant.trading.signal_builder import build_breakout_opening_signal
    from quant.backtest.presets import BREAKOUT_V20_SIGNAL
    from quant.backtest.pipeline.operators import PlanCExitOperator, BreadthGateOperator
    from quant.backtest.pipeline.base import BacktestContext
    from quant.backtest.pipeline.types import UniverseAsset

    snapshot = ROOT / "scratch/incident-20261030-trades/deployment/after-confirm.db"
    conn = sqlite3.connect(snapshot.as_uri()+"?mode=ro&immutable=1", uri=True)
    conn.row_factory = sqlite3.Row
    gate = json.loads(conn.execute("SELECT value FROM shadow_state WHERE key='breadth_gate_state'").fetchone()[0])
    live = [dict(r) for r in conn.execute(
        "SELECT symbol,direction,entry_time,exit_time,entry_price,exit_price,pnl,fee_total FROM trades "
        "WHERE entry_time LIKE '2026-10-29%' ORDER BY symbol")]
    observed_signals = [dict(r) for r in conn.execute(
        "SELECT ts,symbol,direction,status,reason FROM signals WHERE substr(ts,1,10)='2026-10-29' "
        "AND symbol IN ('AMD','CRWV','KORU','NBIS','NET') ORDER BY ts,symbol")]
    conn.close()
    assert gate["day"] == "2026-10-29" and gate["state"] == "OFF"
    result = {"scope": "Oct-29 incident replay explicitly requested by user; no tuning or other blind evaluation",
              "recorded_live_gate": gate, "recorded_live_trades": live,
              "recorded_live_signals": observed_signals, "signal_parameters": BREAKOUT_V20_SIGNAL,
              "gate_method": "entry permission derives from independently reconstructed gate when data is available; observed live OFF retained only as fallback comparison",
              "symbols": {}}
    context = BacktestContext(db_path_ohlcv=str(gate_db),
                              db_path_alpha=str(gate_db),
                              db_path_universe=str(ROOT/"quant/universe/universe.db"))
    result["independent_gate_source"]={"path":str(gate_db),"sha256":hashlib.sha256(gate_db.read_bytes()).hexdigest()}
    independent_gate = BreadthGateOperator().evaluate(pd.Timestamp("2026-10-29 16:00:00",tz="UTC"),
                              [UniverseAsset(s) for s in SYMBOLS],context)
    result["independent_backtest_gate"] = {"passed":independent_gate.passed,"reason":independent_gate.reason,"metadata":independent_gate.metadata}
    result["gate_control"] = ("independent_recomputed_gate" if independent_gate.reason != "GATE_NO_DATA" else "observed_production_gate_conditional_only")
    allow_entries = independent_gate.passed if independent_gate.reason != "GATE_NO_DATA" else gate["state"] == "OFF"
    if args.ohlcv_db is not None:
        source_db=args.ohlcv_db.resolve(strict=True)
        result["ohlcv_snapshot"]={"path":str(source_db),"sha256":hashlib.sha256(source_db.read_bytes()).hexdigest()}
    for symbol in SYMBOLS:
        body = {"type": "candleSnapshot", "req": {"coin": "xyz:"+symbol, "interval": "1h",
                "startTime": as_ms(START), "endTime": as_ms(END)-1}}
        if args.ohlcv_db is not None:
            file = OUT/(symbol+"-captured-1h.json")
            with sqlite3.connect(source_db.as_uri()+"?mode=ro&immutable=1",uri=True) as c:
                captured=c.execute("SELECT ts,open,high,low,close,volume FROM ohlcv_1h WHERE symbol=? AND ts>=? AND ts<? ORDER BY ts",(symbol,START,END)).fetchall()
            raw=[{"t":as_ms(row[0]),"o":row[1],"h":row[2],"l":row[3],"c":row[4],"v":row[5]} for row in captured]
            assert raw,symbol
            file.write_text(json.dumps(raw))
        else:
            file = OUT/(symbol+"-1h.json")
        if not file.exists():
            p = subprocess.run(["curl","-sS","--fail-with-body","--max-time","25",
                "--socks5-hostname","127.0.0.1:10808","-H","Content-Type: application/json",
                "--data-binary",json.dumps(body),"https://api.hyperliquid.xyz/info"],
                capture_output=True,text=True,timeout=30)
            if p.returncode:
                raise RuntimeError(symbol+" candle request failed: "+p.stderr[:500]+" "+p.stdout[:500])
            raw = json.loads(p.stdout)
            assert isinstance(raw, list) and raw, symbol
            file.write_text(p.stdout)
        raw = json.loads(file.read_text())
        rows = [{"ts": pd.Timestamp(x["t"], unit="ms", tz="UTC"), "symbol": symbol,
                 "open": float(x["o"]), "high": float(x["h"]), "low": float(x["l"]),
                 "close": float(x["c"]), "volume": float(x["v"])}
                for x in raw if as_ms(START) <= x["t"] < as_ms(END)]
        df = pd.DataFrame(rows).sort_values("ts").drop_duplicates("ts")
        assert len(df) >= 200 and df["ts"].max() >= pd.Timestamp("2026-10-29 23:00:00",tz="UTC")
        sig = build_breakout_opening_signal(symbol,df,**BREAKOUT_V20_SIGNAL)
        d = sig.set_index("ts")
        d = d.loc[(d.index >= pd.Timestamp("2026-10-29 13:00:00",tz="UTC")) &
                  (d.index < pd.Timestamp(END,tz="UTC"))].copy()
        d["entry_allowed"] = bool(allow_entries)
        operator = PlanCExitOperator(backend="python")
        stats,trades,_ = operator.simulate(d,d["signal"],d["sl_price"])
        trades = [{**t, "entry_time": str(t["entry_time"]), "exit_time": str(t["exit_time"])} for t in trades]
        result["symbols"][symbol] = {
            "request": body, "response_sha256": hashlib.sha256(file.read_bytes()).hexdigest(),
            "source": ("captured production alpha_os.db read-only snapshot" if args.ohlcv_db is not None else "public Hyperliquid candleSnapshot; later fetched bars can differ from live capture"),
            "bar_count": len(df), "parameters": operator.params,
            "signals": [{"ts":str(i),"signal":int(x["signal"]),
                         "sl_price":None if pd.isna(x["sl_price"]) else float(x["sl_price"]),
                         "open":float(x["open"]),"high":float(x["high"]),"low":float(x["low"]),"close":float(x["close"])}
                        for i,x in d.iterrows()],
            "trades": trades, "statistics": stats,
        }
        print(symbol,json.dumps(trades,ensure_ascii=False,default=str),flush=True)

    initial_snapshot=ROOT/"scratch/incident-20261030-trades/trading_log.db"
    with sqlite3.connect(initial_snapshot.as_uri()+"?mode=ro&immutable=1",uri=True) as c:
        initial_equity=float(c.execute("SELECT value FROM shadow_state WHERE key='day_start_equity'").fetchone()[0])
    result["live_day_start_equity"]=initial_equity
    result["equal_weight_20pct_2x_replay_pnl"]={
        symbol:sum(float(t["capital_return"])*0.2*initial_equity for t in item["trades"])
        for symbol,item in result["symbols"].items()
    }
    result["equal_weight_20pct_2x_total_pnl"]=sum(result["equal_weight_20pct_2x_replay_pnl"].values())
    assert hashlib.sha256(gate_db.read_bytes()).hexdigest()==result["independent_gate_source"]["sha256"]
    if args.ohlcv_db is not None:
        assert hashlib.sha256(source_db.read_bytes()).hexdigest()==result["ohlcv_snapshot"]["sha256"]
    result["allocation_note"]="5 equal capital sleeves, each 20%, engine leverage 2; model fees/slippage, no claim of exact exchange fill prices"
    (OUT/"result.json").write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str))
    print("INDEPENDENT_GATE",json.dumps(result["independent_backtest_gate"],ensure_ascii=False,default=str),flush=True)

if __name__ == "__main__":
    main()
