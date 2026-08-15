"""
OI 活跃度 + 预测性 IC 监控
每小时由 systemd timer 执行，发送 Telegram 报告。

推送策略 (v3 — 2026-08-08 V18 无观察期):
  1. 日报: 每 24h 一次，完整状态概览
  2. 状态变更告警: 任意标的 status 变化时即时推送
     DORMANT→TRADE / TRADE→DORMANT 等

衡量标准 (与 regime_gate.py 完全一致):
  1. OI 活跃度 (7日 |oi_chg| 均值) >= 1.452% (P30) — 环境条件
  2. 预测性 IC (Spearman, 36h前瞻收益) > 0.10 — 因子有效性
  两个同时满足才可交易。
"""
import sys
sys.path.insert(0, '/opt/xnlh')
import os
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

from trading.strategy_config import UNIVERSE as SYMBOLS

from dotenv import load_dotenv
load_dotenv('/opt/xnlh/.env')

import requests
import json
import numpy as np
import pandas as pd
import sqlite3
from scipy.stats import spearmanr
from datetime import datetime, timezone

# ===== 配置 =====
ACTIVITY_THRESHOLD = 0.014516  # P30 = 1.452%
IC_THRESHOLD = 0.10            # IC 有效性阈值 (IC>0.10 截掉噪音交易)
# IC_P_THRESHOLD 已移除 (V18: regime_gate 不检查 p 值)
IC_RECOVERY_LINE = 0.08        # 平滑 IC 恢复线

DB_ALPHA = '/opt/xnlh/data/alpha_os.db'
DB_TRADING = '/opt/xnlh/data/trading_log.db'
TELEGRAM_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')
TELEGRAM_CHAT_ID = os.environ.get('TELEGRAM_CHAT_ID', '')
STATE_FILE = '/opt/xnlh/data/oi_activity_monitor_state.json'

# 日报推送时间 (UTC 小时, 每天 0-23)
# 设为 0 = UTC 00:00 = 北京时间 08:00
DAILY_PUSH_HOUR_UTC = 0

# ===== Telegram =====
def escape_html(text):
    """转义 HTML 特殊字符, 但保留 <b></b> 等合法标签"""
    # 先保护合法标签
    import re
    safe_tags = re.findall(r'</?(?:b|i|u|s|code|pre|a)[^>]*>', text)
    for i, tag in enumerate(safe_tags):
        text = text.replace(tag, f"__SAFE_TAG_{i}__", 1)
    # 转义剩余的 < > &
    text = text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    # 恢复合法标签
    for i, tag in enumerate(safe_tags):
        text = text.replace(f"__SAFE_TAG_{i}__", tag, 1)
    return text

def send_telegram(message):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        print(f"[Telegram 未配置]")
        return False
    try:
        url = f'https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage'
        r = requests.post(url, json={
            'chat_id': TELEGRAM_CHAT_ID,
            'text': escape_html(message),
            'parse_mode': 'HTML',
        }, timeout=10)
        if r.status_code != 200:
            print(f'Telegram error {r.status_code}: {r.text[:200]}')
        return r.status_code == 200
    except Exception as e:
        print(f'Telegram 发送失败: {e}')
        return False

# ===== 状态持久化 =====
def load_state():
    try:
        with open(STATE_FILE, 'r') as f:
            return json.load(f)
    except:
        return {
            'last_daily_ts': None,
            'last_statuses': {},   # {symbol: status_string} 用于变更检测
            'ic_history': [],
        }

def save_state(state):
    try:
        with open(STATE_FILE, 'w') as f:
            json.dump(state, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f'状态保存失败: {e}')

# ===== 从数据库计算 OI 活跃度 =====
def calc_activity_from_db(sym):
    """从 alpha_os.db 计算 7日 OI 活跃度"""
    conn = sqlite3.connect(DB_ALPHA)
    try:
        oi_data = pd.read_sql(
            "SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT 200",
            conn, params=(sym,)
        )
    finally:
        conn.close()

    if len(oi_data) < 170:
        return None, None

    oi_data['ts'] = pd.to_datetime(oi_data['ts'], format='mixed', utc=True)
    oi_data = oi_data.set_index('ts').sort_index()
    if oi_data.index.has_duplicates:
        oi_data = oi_data[~oi_data.index.duplicated(keep='last')]

    o6 = oi_data['oi_value'].resample('6h').last().dropna()
    o6 = o6[o6 > 0]
    if len(o6) < 30:
        return None, None

    oi_chg = o6.pct_change().dropna()
    activity = oi_chg.abs().rolling(28).mean()
    latest_act = activity.iloc[-1]
    latest_oi = o6.iloc[-1]

    if np.isnan(latest_act):
        return None, latest_oi

    return latest_act, latest_oi

# ===== 从数据库计算预测性 IC =====
def calc_predictive_ic(sym):
    """从 alpha_os.db 计算预测性 IC (Spearman, 36h 前瞻)"""
    conn = sqlite3.connect(DB_ALPHA)
    try:
        data = pd.read_sql('''
            SELECT oi.ts, oi.oi_value, p.close
            FROM open_interest oi
            JOIN ohlcv_1h p ON oi.ts = p.ts AND oi.symbol = p.symbol
            WHERE oi.symbol=?
            ORDER BY oi.ts DESC
            LIMIT 800
        ''', conn, params=(sym,))
    finally:
        conn.close()

    if len(data) < 200:
        return None

    data['ts'] = pd.to_datetime(data['ts'], format='mixed', utc=True)
    data = data.set_index('ts').sort_index()
    if data.index.has_duplicates:
        data = data[~data.index.duplicated(keep='last')]

    d6 = data.resample('6h').last().dropna()
    d6['oi_chg'] = d6['oi_value'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6 = d6.dropna(subset=['oi_chg', 'fwd_ret'])

    if len(d6) < 28:
        return None

    # 7-day IC (28 bars)
    recent = d6.iloc[-28:]
    ic_7d, p_7d = spearmanr(recent['oi_chg'], recent['fwd_ret'])

    # 30-day IC (all available, up to ~120 bars)
    ic_30d, p_30d = spearmanr(d6['oi_chg'], d6['fwd_ret'])

    # Smoothed IC (3-day = 12 bar rolling mean of 7d IC)
    ic_series = []
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        valid = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(valid) >= 15:
            ic, _ = spearmanr(valid['oi_chg'], valid['fwd_ret'])
            ic_series.append(ic)

    if len(ic_series) >= 12:
        ic_smooth = np.mean(ic_series[-12:])
        # 7日变化: 当前平滑IC 减 7天前(28个6H bar前)的平滑IC
        if len(ic_series) >= 40:
            ic_7d_ago = np.mean(ic_series[-40:-28])
        else:
            ic_7d_ago = np.mean(ic_series[:12])
        ic_trend = ic_smooth - ic_7d_ago
    else:
        ic_smooth = ic_7d
        ic_trend = 0

    return {
        'ic_7d': ic_7d,
        'p_7d': p_7d,
        'ic_30d': ic_30d,
        'p_30d': p_30d,
        'ic_smooth': ic_smooth,
        'ic_trend': ic_trend,
    }

# ===== 格式化工具 =====
def fmt_oi(val):
    if val is None or val == 0:
        return "N/A"
    if val >= 1e9:
        return f"{val/1e9:.2f}B"
    return f"{val/1e6:.1f}M"

def fmt_act(val):
    if val is None:
        return "N/A"
    return f"{val*100:.3f}%"

def fmt_pct(val):
    """格式化百分比, 保留1位小数"""
    if val is None:
        return "N/A"
    return f"{val*100:.1f}%"

def get_activity_pct(act):
    if act is None:
        return 0
    if act >= 0.02889: return 80
    elif act >= 0.02625: return 70
    elif act >= 0.02312: return 60
    elif act >= 0.01978: return 50
    elif act >= 0.01670: return 40
    elif act >= 0.01452: return 30
    elif act >= 0.01223: return 20
    elif act >= 0.01036: return 10
    else: return 5

def trend_arrow(val):
    if val is None:
        return ""
    if val > 0.02: return "↑↑"
    elif val > 0.005: return "↑"
    elif val < -0.02: return "↓↓"
    elif val < -0.005: return "↓"
    return "→"

def status_emoji(status):
    """状态对应的 emoji"""
    return {
        'TRADE':      '🟢',
        'RECOVERING': '🟡',
        'WAIT_IC':    '🟠',
        'DORMANT':    '🔴',
    }.get(status, '⚪')

def progress_bar(current, threshold, max_val=None, length=10):
    """生成进度条, 显示 current 相对于 threshold 的位置"""
    if current is None or threshold is None or threshold == 0:
        return "----------"
    if max_val is None:
        max_val = threshold * 2
    pct = max(0, min(1, current / max_val))
    filled = int(pct * length)
    # 在阈值位置放一个标记
    threshold_pos = int((threshold / max_val) * length)
    bar = ""
    for i in range(length):
        if i == threshold_pos:
            bar += "|"
        elif i < filled:
            bar += "█"
        else:
            bar += "─"
    return bar

def calc_status(r):
    """根据结果计算状态字符串"""
    if r.get('activity') is None:
        return 'NODATA'
    act_pass = r.get('act_pass', False)
    ic_pass = r.get('ic_pass', False)
    ic_smooth_pass = r.get('ic_smooth_pass', False)
    if act_pass and ic_pass:
        return 'TRADE'
    elif act_pass and ic_smooth_pass:
        return 'RECOVERING'
    elif act_pass:
        return 'WAIT_IC'
    else:
        return 'DORMANT'

# ===== RegimeGate 状态读取 =====
def read_gate_states():
    """从 trading_log.db 读取 RegimeGate 状态"""
    gate_states = {}
    try:
        conn = sqlite3.connect(DB_TRADING)
        rows = conn.execute(
            "SELECT symbol, state, first_pass_ts FROM regime_gate_state"
        ).fetchall()
        for sym, st, fp_ts in rows:
            gate_states[sym] = {'state': st, 'first_pass_ts': fp_ts}
        conn.close()
    except Exception:
        pass
    return gate_states

# ===== 日报格式 =====
def build_daily_report(results, gate_states, now):
    """构建每日完整报告"""
    lines = []
    lines.append("📊 <b>XNLH 日报</b>")
    lines.append(f"门槛: OI≥{ACTIVITY_THRESHOLD*100:.3f}% · IC>{IC_THRESHOLD}")
    lines.append("")

    tradeable = []
    recovering = []
    dormant = []

    for sym in SYMBOLS:
        r = results.get(sym, {})
        if r.get('activity') is None:
            lines.append(f"  {sym}: ⚪ 数据缺失")
            dormant.append(sym)
            continue

        status = calc_status(r)
        emoji = status_emoji(status)
        act = r['activity']
        oi = r.get('oi', 0)
        act_pct = r.get('act_pct', 0)
        act_pass = r.get('act_pass', False)

        if status == 'TRADE':
            tradeable.append(sym)
        elif status == 'RECOVERING':
            recovering.append(sym)
        else:
            dormant.append(sym)

        # 第一行: 状态总览
        act_mark = "✅" if act_pass else "❌"
        if 'ic_7d' in r:
            ic7 = r['ic_7d']
            p7 = r['p_7d']
            ic_pass = r.get('ic_pass', False)
            ic_mark = "✅" if ic_pass else "❌"

            lines.append(f"  {emoji} <b>{sym}</b> [{status}]")
            lines.append(f"     OI活跃 {act_mark} {fmt_act(act)} (P{act_pct})  OI={fmt_oi(oi)}")
            lines.append(f"     IC 7D  {ic_mark} {ic7:.3f} (p={p7:.3f})")

            # 距离阈值
            ic_gap = IC_THRESHOLD - ic7
            act_gap = ACTIVITY_THRESHOLD - act
            gaps = []
            if ic_gap > 0:
                gaps.append(f"IC差 {ic_gap:.3f}")
            if act_gap > 0:
                gaps.append(f"OI差 {act_gap*100:.3f}%")
            if gaps:
                lines.append(f"     → 距激活: {' · '.join(gaps)}")
            elif status == 'TRADE':
                lines.append(f"     → ✅ 已达标")

            # IC 趋势
            ic_sm = r.get('ic_smooth', 0)
            ic_tr = r.get('ic_trend', 0)
            arr = trend_arrow(ic_tr)
            if ic_tr > 0.005:
                trend_text = f"IC趋势 {arr} {ic_tr:+.3f} (改善中)"
            elif ic_tr < -0.005:
                trend_text = f"IC趋势 {arr} {ic_tr:+.3f} (恶化中)"
            else:
                trend_text = f"IC趋势 → {ic_tr:+.3f} (平稳)"
            lines.append(f"     {trend_text}")
        else:
            lines.append(f"  {emoji} <b>{sym}</b> [{status}]")
            lines.append(f"     OI活跃 {act_mark} {fmt_act(act)} (P{act_pct})  OI={fmt_oi(oi)}")
            lines.append(f"     IC数据不足")

        lines.append("")

    # 汇总
    lines.append("━" * 20)
    summary_parts = []
    if tradeable:
        summary_parts.append(f"🟢 可交易: {', '.join(tradeable)}")
    if recovering:
        summary_parts.append(f"🟡 恢复中: {', '.join(recovering)}")
    if dormant:
        summary_parts.append(f"🔴 休眠: {', '.join(dormant)}")
    for part in summary_parts:
        lines.append(f"  {part}")

    # RegimeGate 门控状态
    if gate_states:
        lines.append("")
        lines.append("  <b>RegimeGate 门控</b>")
        for sym in SYMBOLS:
            gs = gate_states.get(sym, {})
            st = gs.get('state', 'DORMANT')
            if st == 'ACTIVE':
                lines.append(f"    {sym}: 🟢 ACTIVE (交易中)")
            else:
                lines.append(f"    {sym}: 🔴 {st}")

    lines.append("")
    lines.append(f"  🕐 {now.strftime('%Y-%m-%d %H:%M')} UTC")

    return "\n".join(lines)

# ===== 状态变更告警格式 =====
def build_change_alert(sym, old_status, new_status, r, now):
    """构建状态变更告警"""
    emoji_new = status_emoji(new_status)
    emoji_old = status_emoji(old_status)

    lines = []
    lines.append(f"⚡ <b>状态变更</b> — {sym}")
    lines.append(f"  {emoji_old} {old_status} → {emoji_new} <b>{new_status}</b>")
    lines.append("")

    if 'ic_7d' in r:
        ic7 = r['ic_7d']
        p7 = r['p_7d']
        act = r['activity']
        lines.append(f"  IC 7D: {ic7:.3f} (p={p7:.3f})")
        lines.append(f"  OI活跃: {fmt_act(act)}")
        lines.append("")

    if new_status == 'TRADE':
        lines.append("  ✅ 因子已达标!")
        lines.append("  RegimeGate 已自动放行交易")
    elif new_status == 'RECOVERING':
        lines.append("  🟡 IC 开始恢复, 接近阈值")
        lines.append("  持续观察中...")
    elif new_status == 'WAIT_IC':
        lines.append("  🟠 OI 活跃度达标, 但 IC 不足")
        lines.append("  等待 IC 恢复...")
    elif new_status == 'DORMANT':
        if old_status in ('TRADE', 'RECOVERING'):
            lines.append("  🔴 环境恶化, 因子失效")
            lines.append("  RegimeGate 已立即降级")
        else:
            lines.append("  🔴 环境未达标")
    else:
        lines.append(f"  状态: {new_status}")

    lines.append("")
    lines.append(f"  🕐 {now.strftime('%Y-%m-%d %H:%M')} UTC")

    return "\n".join(lines)

# ===== 主逻辑 =====
def main():
    now = datetime.now(timezone.utc)
    print(f"[{now.strftime('%Y-%m-%d %H:%M:%S')} UTC] OI 活跃度 + IC 监控")
    print(f"  标准: 活跃度 >= {ACTIVITY_THRESHOLD*100:.3f}%  AND  IC > {IC_THRESHOLD}")
    print("=" * 80)

    # ===== 计算所有标的指标 =====
    results = {}

    for sym in SYMBOLS:
        activity, oi_val = calc_activity_from_db(sym)
        ic_data = calc_predictive_ic(sym)

        if activity is None:
            print(f"  {sym}: 活跃度数据获取失败")
            results[sym] = {'activity': None, 'status': 'NODATA'}
            continue

        act_pct = get_activity_pct(activity)
        act_pass = activity >= ACTIVITY_THRESHOLD

        if ic_data is not None:
            ic_pass = ic_data['ic_7d'] > IC_THRESHOLD  # 只看 7D IC

            ic_smooth_pass = ic_data['ic_smooth'] > IC_RECOVERY_LINE

            results[sym] = {
                'activity': activity,
                'oi': oi_val,
                'act_pct': act_pct,
                'act_pass': act_pass,
                'ic_7d': ic_data['ic_7d'],
                'p_7d': ic_data['p_7d'],
                'ic_30d': ic_data['ic_30d'],
                'p_30d': ic_data['p_30d'],
                'ic_smooth': ic_data['ic_smooth'],
                'ic_trend': ic_data['ic_trend'],
                'ic_pass': ic_pass,
                'ic_smooth_pass': ic_smooth_pass,
            }
        else:
            results[sym] = {
                'activity': activity,
                'oi': oi_val,
                'act_pct': act_pct,
                'act_pass': act_pass,
                'ic_pass': False,
            }

        status = calc_status(results[sym])
        results[sym]['status'] = status

        # 控制台打印
        arr = trend_arrow(ic_data.get('ic_trend', 0)) if ic_data else ""
        print(f"  {sym}: 活跃度={fmt_act(activity)} P{act_pct} [{'PASS' if act_pass else 'FAIL'}]  {status}")
        if ic_data:
            print(f"       IC 7D={ic_data['ic_7d']:.4f}(p={ic_data['p_7d']:.3f})  30D={ic_data['ic_30d']:.4f}(p={ic_data['p_30d']:.3f})")
            print(f"       IC平滑={ic_data['ic_smooth']:.4f}  7日变化={ic_data['ic_trend']:+.4f} {arr}  OI={fmt_oi(oi_val)}")

    # ===== 读取 RegimeGate 状态 =====
    gate_states = read_gate_states()

    # ===== 加载持久化状态 =====
    state = load_state()
    prev_statuses = state.get('last_statuses', {})
    prev_gate_states = state.get('last_gate_states', {})
    prev_obs_milestones = state.get('last_obs_milestones', {})

    # ===== 推送 1: 状态变更告警 (即时) =====
    for sym in SYMBOLS:
        old_status = prev_statuses.get(sym, 'NODATA')
        new_status = results.get(sym, {}).get('status', 'NODATA')

        if old_status != new_status and old_status != 'NODATA' and new_status != 'NODATA':
            print(f"  [状态变更] {sym}: {old_status} → {new_status}")
            alert = build_change_alert(sym, old_status, new_status, results[sym], now)
            send_telegram(alert)

    # ===== 推送 2: RegimeGate 状态变更告警 (即时) =====
    for sym in SYMBOLS:
        gs = gate_states.get(sym, {})
        prev_gs = prev_gate_states.get(sym, {})
        cur_state = gs.get('state', 'DORMANT')
        prev_state = prev_gs.get('state', 'DORMANT')

        # ACTIVE → DORMANT (降级告警)
        if cur_state == 'DORMANT' and prev_state == 'ACTIVE':
            print(f"  [RegimeGate 降级] {sym}: ACTIVE → DORMANT")
            alert = build_change_alert(sym, 'ACTIVE', 'DORMANT', results.get(sym, {}), now)
            send_telegram(alert)

        # DORMANT → ACTIVE (激活告警)
        if cur_state == 'ACTIVE' and prev_state == 'DORMANT':
            print(f"  [RegimeGate 激活] {sym}: DORMANT → ACTIVE")
            alert = build_change_alert(sym, 'DORMANT', 'TRADE', results.get(sym, {}), now)
            send_telegram(alert)

    # ===== 推送 3: 日报 (每 24h) =====
    last_daily = state.get('last_daily_ts')
    should_push_daily = True
    if last_daily:
        try:
            last_dt = datetime.fromisoformat(last_daily)
            hours_since = (now - last_dt).total_seconds() / 3600
            if hours_since < 23:
                should_push_daily = False
        except:
            pass

    if should_push_daily:
        print(f"\n  [推送日报]")
        report = build_daily_report(results, gate_states, now)
        send_telegram(report)
        state['last_daily_ts'] = now.isoformat()

        # 保存 IC 历史用于趋势追踪
        ic_hist = state.get('ic_history', [])
        for sym in SYMBOLS:
            if sym in results and 'ic_7d' in results[sym]:
                ic_hist.append({
                    'date': now.strftime('%Y-%m-%d'),
                    'symbol': sym,
                    'ic_7d': round(results[sym]['ic_7d'], 4),
                    'ic_smooth': round(results[sym]['ic_smooth'], 4),
                    'activity': round(results[sym]['activity'], 6),
                })
        # 只保留最近30天
        ic_hist = [h for h in ic_hist if h['date'] >= (now - pd.Timedelta(days=30)).strftime('%Y-%m-%d')]
        state['ic_history'] = ic_hist

    # ===== 保存当前状态 =====
    state['last_statuses'] = {sym: results.get(sym, {}).get('status', 'NODATA') for sym in SYMBOLS}
    state['last_gate_states'] = gate_states
    # last_obs_milestones 已废弃 (V17 移除观察期)

    save_state(state)

    print(f"\n  完成。")


if __name__ == '__main__':
    main()
