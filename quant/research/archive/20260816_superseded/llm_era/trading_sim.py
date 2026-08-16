"""
Trading Loop Simulator — $1000 paper trading with LLM as the trader.
Advances 1H candles one by one, LLM decides every 4H, stops/TPs auto-execute.
Tests whether LLM has positive expectancy in a complete trade lifecycle.
"""
import sys, os, json, time, sqlite3
from datetime import datetime, timezone, timedelta
from dataclasses import dataclass, field, asdict
from typing import Optional, List, Dict, Any

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import pandas as pd
import numpy as np
from llm.llm_client import LLMClient
from llm.llm_features import build_market_summary

DATA_DIR = os.path.join(PROJECT_ROOT, '..', 'data')
DB_ALPHA = os.path.join(DATA_DIR, 'alpha_os.db')

# ── Sim parameters ──
INITIAL_EQUITY = 1000.0
LEVERAGE = 3
TAKER_FEE = 0.0004  # 0.04% per side
SLIPPAGE = 0.0002   # 0.02%
DECISION_INTERVAL = 4  # every 4H
MAX_RISK_PCT = 0.02    # 2% of equity per trade
MAX_DAILY_LOSS = 0.05  # 5% daily loss limit
MAX_CONSEC_LOSS = 3    # 3 consecutive losses = cooldown
COOLDOWN_HOURS = 24
MAX_POSITION_PCT = 0.30  # max 30% equity per direction

@dataclass
class Position:
    side: str = "FLAT"          # LONG / SHORT / FLAT
    entry_price: float = 0.0
    size_usd: float = 0.0       # notional in USD
    stop_loss: float = 0.0
    take_profit: float = 0.0
    entry_ts: str = ""
    entry_fee: float = 0.0

@dataclass
class Trade:
    entry_ts: str
    exit_ts: str
    side: str
    entry_price: float
    exit_price: float
    size_usd: float
    pnl_usd: float
    pnl_pct: float
    exit_reason: str  # STOP_LOSS / TAKE_PROFIT / LLM_CLOSE / REVERSE
    fees_usd: float
    duration_h: int

@dataclass
class Account:
    equity: float = INITIAL_EQUITY
    realized_pnl: float = 0.0
    position: Position = field(default_factory=Position)
    trades: List[Trade] = field(default_factory=list)
    daily_pnl: float = 0.0
    daily_pnl_reset_ts: str = ""
    consec_losses: int = 0
    cooldown_until: str = ""
    peak_equity: float = INITIAL_EQUITY
    max_drawdown: float = 0.0
    decision_history: List[Dict] = field(default_factory=list)

    @property
    def in_position(self) -> bool:
        return self.position.side != "FLAT"

    @property
    def in_cooldown(self) -> bool:
        return bool(self.cooldown_until) and self.cooldown_until > ""

    def unrealized_pnl(self, current_price: float) -> float:
        if not self.in_position:
            return 0.0
        pos = self.position
        if pos.side == "LONG":
            return (current_price - pos.entry_price) / pos.entry_price * pos.size_usd
        elif pos.side == "SHORT":
            return (pos.entry_price - current_price) / pos.entry_price * pos.size_usd
        return 0.0

    def total_equity(self, current_price: float) -> float:
        return self.equity + self.unrealized_pnl(current_price)


def load_btc_1h():
    conn = sqlite3.connect(DB_ALPHA)
    df = pd.read_sql(
        "SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
        "WHERE symbol='BTC' AND ts >= '2026-07-04' ORDER BY ts ASC", conn)
    conn.close()
    return df


def fetch_btc_deriv(t_now):
    conn = sqlite3.connect(DB_ALPHA)
    oi_row = conn.execute(
        "SELECT oi_value FROM open_interest WHERE symbol='BTC' AND ts <= ? "
        "ORDER BY ts DESC LIMIT 1", (t_now,)).fetchone()
    oi = float(oi_row[0]) if oi_row and oi_row[0] is not None else 0.0
    fr_row = conn.execute(
        "SELECT rate FROM funding_rate WHERE symbol='BTC' AND ts <= ? "
        "ORDER BY ts DESC LIMIT 1", (t_now,)).fetchone()
    fr = float(fr_row[0]) if fr_row and fr_row[0] is not None else 0.0001
    conn.close()
    return oi, fr


def build_trader_context(acct: Account, df: pd.DataFrame, bar_idx: int):
    t_now = str(df['ts'].iloc[bar_idx])
    current_price = float(df['close'].iloc[bar_idx])
    df_1h = df.iloc[:bar_idx + 1].tail(30).reset_index(drop=True)
    oi, fr = fetch_btc_deriv(t_now)
    mcap = current_price * 19_900_000.0

    market = build_market_summary(
        symbol="BTC", df_ohlcv_1h=df_1h, current_oi=oi, funding_rate=fr,
        funding_history=None, market_cap_estimate=mcap, capital=acct.equity,
        timestamp_utc=t_now)
    market["instrument_class"] = "CRYPTO_PERP"

    unreal = acct.unrealized_pnl(current_price)
    pos_info = {"side": "FLAT"} if not acct.in_position else {
        "side": acct.position.side,
        "entry_price": acct.position.entry_price,
        "size_usd": round(acct.position.size_usd, 2),
        "stop_loss": acct.position.stop_loss,
        "take_profit": acct.position.take_profit,
        "unrealized_pnl": round(unreal, 2),
        "unrealized_pnl_pct": round(unreal / acct.equity * 100, 2) if acct.equity > 0 else 0,
        "entry_ts": acct.position.entry_ts,
    }

    recent_trades = []
    for t in acct.trades[-5:]:
        recent_trades.append({
            "side": t.side, "entry": t.entry_price, "exit": t.exit_price,
            "pnl_usd": round(t.pnl_usd, 2), "pnl_pct": round(t.pnl_pct, 2),
            "exit_reason": t.exit_reason, "duration_h": t.duration_h,
        })

    return {
        "timestamp_utc": t_now,
        "current_price": current_price,
        "market_summary": market,
        "account": {
            "equity": round(acct.equity, 2),
            "realized_pnl": round(acct.realized_pnl, 2),
            "unrealized_pnl": round(unreal, 2),
            "total_equity": round(acct.equity + unreal, 2),
            "position": pos_info,
            "consec_losses": acct.consec_losses,
            "in_cooldown": acct.in_cooldown,
            "peak_equity": round(acct.peak_equity, 2),
            "max_drawdown_pct": round(acct.max_drawdown * 100, 2),
        },
        "recent_trades": recent_trades,
    }


def parse_decision(resp):
    parsed = resp.get('parsed_json') or {}
    action = str(parsed.get('action', '')).upper()
    if action not in ('ENTER_LONG', 'ENTER_SHORT', 'CLOSE', 'WAIT', 'ADD_POSITION', 'REVERSE'):
        action = 'WAIT'
    try:
        size_pct = float(parsed.get('size_pct', 0.1))
        size_pct = max(0.01, min(0.30, size_pct))
    except (TypeError, ValueError):
        size_pct = 0.10
    try:
        sl = float(parsed.get('stop_loss', 0))
    except (TypeError, ValueError):
        sl = 0.0
    try:
        tp = float(parsed.get('take_profit', 0))
    except (TypeError, ValueError):
        tp = 0.0
    try:
        conf = float(parsed.get('confidence', 0.5))
        if conf > 1.5: conf /= 100.0
        conf = max(0.0, min(1.0, conf))
    except (TypeError, ValueError):
        conf = 0.5
    reasoning = str(parsed.get('reasoning', ''))[:200]
    return {"action": action, "size_pct": size_pct, "stop_loss": sl,
            "take_profit": tp, "confidence": conf, "reasoning": reasoning}


def open_position(acct, side, current_price, size_pct, sl, tp, ts_str):
    notional = acct.equity * size_pct * LEVERAGE
    entry_price = current_price * (1 + SLIPPAGE if side == "LONG" else 1 - SLIPPAGE)
    entry_fee = notional * TAKER_FEE
    acct.equity -= entry_fee

    if sl == 0 or tp == 0:
        atr_pct = abs((entry_price - current_price) / current_price)
        if sl == 0:
            sl = entry_price * (1 - 0.02 if side == "LONG" else 1 + 0.02)
        if tp == 0:
            tp = entry_price * (1 + 0.04 if side == "LONG" else 1 - 0.04)

    acct.position = Position(
        side=side, entry_price=entry_price, size_usd=notional,
        stop_loss=sl, take_profit=tp, entry_ts=ts_str, entry_fee=entry_fee)
    return entry_fee


def close_position(acct, exit_price, exit_ts, reason):
    pos = acct.position
    if pos.side == "FLAT":
        return None
    exit_fee = pos.size_usd * TAKER_FEE
    if pos.side == "LONG":
        raw_pnl = (exit_price - pos.entry_price) / pos.entry_price * pos.size_usd
    else:
        raw_pnl = (pos.entry_price - exit_price) / pos.entry_price * pos.size_usd
    net_pnl = raw_pnl - exit_fee
    acct.equity += net_pnl
    acct.realized_pnl += net_pnl

    entry_dt = datetime.strptime(pos.entry_ts[:19].replace('T', ' '), '%Y-%m-%d %H:%M:%S')
    exit_dt = datetime.strptime(exit_ts[:19].replace('T', ' '), '%Y-%m-%d %H:%M:%S')
    duration_h = int((exit_dt - entry_dt).total_seconds() / 3600)

    trade = Trade(
        entry_ts=pos.entry_ts, exit_ts=exit_ts, side=pos.side,
        entry_price=pos.entry_price, exit_price=exit_price,
        size_usd=pos.size_usd, pnl_usd=round(net_pnl, 4),
        pnl_pct=round(net_pnl / acct.equity * 100, 2) if acct.equity > 0 else 0,
        exit_reason=reason, fees_usd=round(pos.entry_fee + exit_fee, 4),
        duration_h=duration_h)

    acct.trades.append(trade)
    if net_pnl < 0:
        acct.consec_losses += 1
        if acct.consec_losses >= MAX_CONSEC_LOSS:
            cooldown_ts = datetime.strptime(exit_ts[:19].replace('T', ' '), '%Y-%m-%d %H:%M:%S')
            acct.cooldown_until = (cooldown_ts + timedelta(hours=COOLDOWN_HOURS)).strftime('%Y-%m-%d %H:%M:%S')
    else:
        acct.consec_losses = 0

    acct.position = Position()
    return trade


def check_stops(acct, bar_high, bar_low, bar_ts):
    if not acct.in_position:
        return None
    pos = acct.position
    if pos.side == "LONG":
        if bar_low <= pos.stop_loss:
            return close_position(acct, pos.stop_loss, bar_ts, "STOP_LOSS")
        if bar_high >= pos.take_profit:
            return close_position(acct, pos.take_profit, bar_ts, "TAKE_PROFIT")
    elif pos.side == "SHORT":
        if bar_high >= pos.stop_loss:
            return close_position(acct, pos.stop_loss, bar_ts, "STOP_LOSS")
        if bar_low <= pos.take_profit:
            return close_position(acct, pos.take_profit, bar_ts, "TAKE_PROFIT")
    return None


def execute_decision(acct, decision, current_price, ts_str):
    action = decision['action']
    pos = acct.position

    if action == "WAIT":
        return "WAIT"

    if action == "CLOSE":
        if acct.in_position:
            exit_price = current_price * (1 - SLIPPAGE if pos.side == "LONG" else 1 + SLIPPAGE)
            close_position(acct, exit_price, ts_str, "LLM_CLOSE")
            return "CLOSED"
        return "NO_POSITION"

    if action in ("ENTER_LONG", "ENTER_SHORT"):
        if acct.in_position and pos.side == action.replace("ENTER_", ""):
            return "ALREADY_IN_POSITION"
        if acct.in_position:
            exit_price = current_price * (1 - SLIPPAGE if pos.side == "LONG" else 1 + SLIPPAGE)
            close_position(acct, exit_price, ts_str, "REVERSE")
        side = action.replace("ENTER_", "")
        open_position(acct, side, current_price, decision['size_pct'],
                      decision['stop_loss'], decision['take_profit'], ts_str)
        return f"OPENED_{side}"

    if action == "ADD_POSITION":
        if not acct.in_position:
            return "NO_POSITION_TO_ADD"
        old_entry = pos.entry_price
        old_size = pos.size_usd
        new_notional = acct.equity * decision['size_pct'] * LEVERAGE
        new_entry = current_price * (1 + SLIPPAGE if pos.side == "LONG" else 1 - SLIPPAGE)
        total_size = old_size + new_notional
        blended = (old_entry * old_size + new_entry * new_notional) / total_size
        entry_fee = new_notional * TAKER_FEE
        acct.equity -= entry_fee
        pos.entry_price = blended
        pos.size_usd = total_size
        pos.stop_loss = decision['stop_loss'] if decision['stop_loss'] > 0 else pos.stop_loss
        pos.take_profit = decision['take_profit'] if decision['take_profit'] > 0 else pos.take_profit
        pos.entry_fee += entry_fee
        return "ADDED"

    if action == "REVERSE":
        if not acct.in_position:
            side = "LONG"
            open_position(acct, side, current_price, decision['size_pct'],
                          decision['stop_loss'], decision['take_profit'], ts_str)
            return f"OPENED_{side}"
        exit_price = current_price * (1 - SLIPPAGE if pos.side == "LONG" else 1 + SLIPPAGE)
        close_position(acct, exit_price, ts_str, "REVERSE")
        new_side = "SHORT" if pos.side == "LONG" else "LONG"
        open_position(acct, new_side, current_price, decision['size_pct'],
                      decision['stop_loss'], decision['take_profit'], ts_str)
        return f"REVERSED_TO_{new_side}"

    return "UNKNOWN"


def run_simulation(start_bar=30, end_bar=None, verbose=True):
    df = load_btc_1h()
    if end_bar is None:
        end_bar = len(df)
    if end_bar > len(df):
        end_bar = len(df)

    client = LLMClient(env_prefix="MIMO")
    prompt_text, prompt_hash = client.load_prompt_template("trader_v1.md")

    acct = Account()
    equity_curve = []
    decision_log = []
    t_start = time.time()
    total_decisions = 0

    print("=" * 100)
    print(f"  TRADING SIMULATION — $1000 → BTC/USDT 3x Perp")
    print(f"  Bars: {start_bar}..{end_bar} ({end_bar - start_bar} bars, ~{(end_bar - start_bar) / 24:.0f} days)")
    print(f"  Decision every {DECISION_INTERVAL}H → ~{(end_bar - start_bar) // DECISION_INTERVAL} decisions")
    print(f"  Model: {client.model} | Prompt: trader_v1.md ({prompt_hash})")
    print("=" * 100)

    for i in range(start_bar, end_bar):
        bar = df.iloc[i]
        bar_ts = str(bar['ts'])
        bar_high = float(bar['high'])
        bar_low = float(bar['low'])
        current_price = float(bar['close'])

        # 1. Check stops first
        trade = check_stops(acct, bar_high, bar_low, bar_ts)
        if trade:
            if verbose:
                print(f"  [{bar_ts[:16]}] AUTO {trade.exit_reason}: {trade.side} "
                      f"entry={trade.entry_price:.2f} exit={trade.exit_price:.2f} "
                      f"PnL={trade.pnl_usd:+.2f} ({trade.pnl_pct:+.2f}%) "
                      f"EQ={acct.equity:.2f}", flush=True)

        # 2. Update peak/drawdown
        total_eq = acct.total_equity(current_price)
        if total_eq > acct.peak_equity:
            acct.peak_equity = total_eq
        dd = (acct.peak_equity - total_eq) / acct.peak_equity if acct.peak_equity > 0 else 0
        if dd > acct.max_drawdown:
            acct.max_drawdown = dd

        equity_curve.append({"ts": bar_ts, "equity": round(total_eq, 2),
                             "price": current_price, "in_pos": acct.in_position})

        # 3. Check cooldown
        if acct.in_cooldown and acct.cooldown_until > bar_ts:
            continue
        elif acct.in_cooldown and acct.cooldown_until <= bar_ts:
            acct.cooldown_until = ""

        # 4. Daily PnL reset (UTC midnight)
        cur_day = bar_ts[:10]
        if acct.daily_pnl_reset_ts and cur_day != acct.daily_pnl_reset_ts[:10]:
            acct.daily_pnl = 0.0
        acct.daily_pnl_reset_ts = bar_ts

        # 5. Check daily loss limit
        if acct.daily_pnl <= -MAX_DAILY_LOSS * acct.equity:
            continue

        # 6. Decision point every N bars
        if (i - start_bar) % DECISION_INTERVAL != 0:
            continue

        # 7. Build context and call LLM
        ctx = build_trader_context(acct, df, i)
        user_prompt = (f"Trading Cycle {total_decisions + 1}\n\n"
                       f"Market & Account Snapshot:\n```json\n"
                       f"{json.dumps(ctx, indent=2, ensure_ascii=False)}\n```\n"
                       f"Make your trading decision:")

        t0 = time.time()
        try:
            resp = client.call_structured(
                system_prompt=prompt_text, user_prompt=user_prompt,
                prompt_hash=prompt_hash, max_tokens=2048)
            decision = parse_decision(resp)
            lat = round(time.time() - t0, 2)
        except Exception as e:
            print(f"  [{bar_ts[:16]}] LLM ERROR: {e}", flush=True)
            decision = {"action": "WAIT", "size_pct": 0, "stop_loss": 0,
                        "take_profit": 0, "confidence": 0, "reasoning": f"ERROR: {e}"}
            lat = 0

        total_decisions += 1
        result = execute_decision(acct, decision, current_price, bar_ts)

        acct.decision_history.append({
            "ts": bar_ts, "action": decision['action'], "result": result,
            "size_pct": decision['size_pct'], "confidence": decision['confidence'],
            "reasoning": decision['reasoning'], "price": current_price,
            "equity_before": round(acct.equity, 2),
            "latency_s": lat,
        })

        eq_after = acct.total_equity(current_price)
        if verbose:
            print(f"  [{bar_ts[:16]}] #{total_decisions:3d} {decision['action']:14s} "
                  f"conf={decision['confidence']:.2f} sz={decision['size_pct']:.0%} "
                  f"px={current_price:.2f} → {result:16s} EQ={eq_after:.2f} "
                  f"({'FLAT' if not acct.in_position else acct.position.side + ' ' + str(round(acct.unrealized_pnl(current_price), 2))}) "
                  f"{lat}s", flush=True)

    elapsed = time.time() - t_start
    final_eq = acct.total_equity(float(df['close'].iloc[end_bar - 1]))

    # ── Final report ──
    print("\n" + "=" * 100)
    print("  FINAL REPORT")
    print("=" * 100)
    print(f"  Initial Equity:    ${INITIAL_EQUITY:.2f}")
    print(f"  Final Equity:      ${final_eq:.2f}")
    print(f"  Return:            {(final_eq / INITIAL_EQUITY - 1) * 100:+.2f}%")
    print(f"  Max Drawdown:      {acct.max_drawdown * 100:.2f}%")
    print(f"  Peak Equity:       ${acct.peak_equity:.2f}")
    print(f"  Total Decisions:   {total_decisions}")
    print(f"  Total Trades:      {len(acct.trades)}")
    print(f"  Elapsed:           {elapsed / 60:.1f} min")

    if acct.trades:
        wins = [t for t in acct.trades if t.pnl_usd > 0]
        losses = [t for t in acct.trades if t.pnl_usd <= 0]
        wr = len(wins) / len(acct.trades) * 100
        avg_win = np.mean([t.pnl_usd for t in wins]) if wins else 0
        avg_loss = np.mean([t.pnl_usd for t in losses]) if losses else 0
        avg_dur = np.mean([t.duration_h for t in acct.trades])
        total_fees = sum(t.fees_usd for t in acct.trades)
        total_pnl = sum(t.pnl_usd for t in acct.trades)
        by_reason = {}
        for t in acct.trades:
            by_reason.setdefault(t.exit_reason, {"count": 0, "pnl": 0.0})
            by_reason[t.exit_reason]["count"] += 1
            by_reason[t.exit_reason]["pnl"] += t.pnl_usd

        print(f"\n  Win Rate:          {wr:.1f}% ({len(wins)}W / {len(losses)}L)")
        print(f"  Avg Win:           ${avg_win:.2f}")
        print(f"  Avg Loss:          ${avg_loss:.2f}")
        print(f"  Profit Factor:     {sum(t.pnl_usd for t in wins) / abs(sum(t.pnl_usd for t in losses)) if losses else float('inf'):.2f}")
        print(f"  Avg Duration:      {avg_dur:.1f}h")
        print(f"  Total Fees:        ${total_fees:.2f}")
        print(f"  Net PnL:           ${total_pnl:.2f}")
        print(f"\n  Exit Breakdown:")
        for reason, stats in sorted(by_reason.items()):
            print(f"    {reason:16s}: {stats['count']:3d} trades, PnL=${stats['pnl']:+.2f}")

    # Save results
    ts = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')
    out_dir = os.path.join(DATA_DIR, 'trading_sim')
    os.makedirs(out_dir, exist_ok=True)

    equity_df = pd.DataFrame(equity_curve)
    equity_df.to_csv(os.path.join(out_dir, f'equity_{ts}.csv'), index=False)

    trades_data = [asdict(t) for t in acct.trades]
    with open(os.path.join(out_dir, f'trades_{ts}.jsonl'), 'w', encoding='utf-8') as f:
        for t in trades_data:
            f.write(json.dumps(t, ensure_ascii=False) + '\n')

    decisions_data = acct.decision_history
    with open(os.path.join(out_dir, f'decisions_{ts}.jsonl'), 'w', encoding='utf-8') as f:
        for d in decisions_data:
            f.write(json.dumps(d, ensure_ascii=False) + '\n')

    summary = {
        "initial_equity": INITIAL_EQUITY, "final_equity": round(final_eq, 2),
        "return_pct": round((final_eq / INITIAL_EQUITY - 1) * 100, 2),
        "max_drawdown_pct": round(acct.max_drawdown * 100, 2),
        "total_trades": len(acct.trades), "total_decisions": total_decisions,
        "win_rate": round(wr, 1) if acct.trades else 0,
        "timestamp": ts, "model": client.model, "prompt_hash": prompt_hash,
    }
    with open(os.path.join(out_dir, f'summary_{ts}.json'), 'w', encoding='utf-8') as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    print(f"\n  Results saved to {out_dir}/")
    return acct, equity_df


if __name__ == '__main__':
    acct, eq = run_simulation(start_bar=30, verbose=True)
