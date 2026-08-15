"""I-1 修复自测: _update_peaks_from_1h_bar 断点续跑逻辑"""
import os, sys, sqlite3, tempfile
from datetime import datetime, timezone, timedelta

sys.path.insert(0, 'd:/XNLH/quant')
tmp = tempfile.mkdtemp()
os.environ['XNLH_DATA_DIR'] = tmp

# 造 alpha_os.db: now-5h .. now-1h 共 5 根已闭合 1H bar, 高点递增
now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
bars = []
for i in range(5, 0, -1):
    t = now - timedelta(hours=i)
    bars.append((t.strftime('%Y-%m-%d %H:%M:%S'), 'SNDK', 100, 106 - i, 99, 100))  # 高点 101..105 随时间递增

conn = sqlite3.connect(f'{tmp}/alpha_os.db')
conn.execute('CREATE TABLE ohlcv_1h (ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL)')
conn.executemany('INSERT INTO ohlcv_1h VALUES (?,?,?,?,?,?,0)', bars)
conn.commit(); conn.close()
print(f'测试 bar: {bars[0][0]} ~ {bars[-1][0]} (高点 101..105), 当前小时起点 {now}')

from trading.engine import TradingEngine

def make_stub(peak_init=100.0, cache=None):
    e = object.__new__(TradingEngine)
    e.peak_prices = {'SNDK': peak_init}
    e._save_peak_price = lambda s, p: print(f'    [save_peak] {s} -> {p}')
    e._save_peak_bar_ts = lambda s, t: print(f'    [save_progress] {s} @ {t}')
    if not hasattr(e, '_last_peak_bar'):
        e._last_peak_bar = cache or {}
    return e

pos = {'SNDK': {'side': 'long', 'entry_price': 100.0}}
highs = [b[3] for b in bars]

def prog_ok(e, bar_str):
    # pandas Timestamp str 带时区后缀 '+00:00', 比较前缀即可
    return e._last_peak_bar.get('peak_bar_SNDK', '').startswith(bar_str)

# 场景1: 首次运行 (无缓存) — 只应处理最后一根闭合 bar (高点105), 不回看历史
print('\n[场景1] 首次运行: 期望 peak=105 (只取最后一根 bar), 进度=最后一根')
e1 = make_stub(100.0)
e1._last_peak_bar = {}
TradingEngine._update_peaks_from_1h_bar(e1, pos)
assert e1.peak_prices['SNDK'] == 105.0, f'S1 FAIL: {e1.peak_prices}'
assert prog_ok(e1, bars[-1][0]), f'S1 progress FAIL: {e1._last_peak_bar}'
print('    PASS')

# 场景2: 断点续跑 (宕机跨多根 bar) — 缓存停在最早 bar, 应按序补齐全部 5 根
print('\n[场景2] 断点续跑: 缓存停在最早 bar, 期望 peak=105 且逐根推进到最后一根')
e2 = make_stub(100.0, {'peak_bar_SNDK': bars[0][0]})
TradingEngine._update_peaks_from_1h_bar(e2, pos)
assert e2.peak_prices['SNDK'] == 105.0, f'S2 FAIL: {e2.peak_prices}'
assert prog_ok(e2, bars[-1][0])
print('    PASS')

# 场景3: 缓存停在中间 (第3根) — 只补第 4、5 根, peak = max(104,105)=105
print('\n[场景3] 中途宕机: 缓存停在第3根, 期望只补第4/5根, peak=105')
e3 = make_stub(100.0, {'peak_bar_SNDK': bars[2][0]})
TradingEngine._update_peaks_from_1h_bar(e3, pos)
assert e3.peak_prices['SNDK'] == 105.0
assert prog_ok(e3, bars[-1][0])
print('    PASS')

# 场景4: 幂等 — 无新 bar 时不动作 (peak 不变, 不重复保存)
print('\n[场景4] 幂等: 缓存已是最新, 期望无动作 peak 保持 104')
e4 = make_stub(104.0, {'peak_bar_SNDK': bars[-1][0]})
TradingEngine._update_peaks_from_1h_bar(e4, pos)
assert e4.peak_prices['SNDK'] == 104.0, f'S4 FAIL: {e4.peak_prices}'
print('    PASS')

# 场景5: 空头 — peak 取 min (新低不断下移)
print('\n[场景5] 空头断点: 期望 peak=min(100, 各bar low)=99')
lows = [b[4] for b in bars]
e5 = object.__new__(TradingEngine)
e5.peak_prices = {'SNDK': 100.0}
e5._save_peak_price = lambda s, p: None
e5._save_peak_bar_ts = lambda s, t: None
e5._last_peak_bar = {'peak_bar_SNDK': bars[0][0]}
TradingEngine._update_peaks_from_1h_bar(e5, {'SNDK': {'side': 'short', 'entry_price': 100.0}})
assert e5.peak_prices['SNDK'] == min(lows), f'S5 FAIL: {e5.peak_prices}'
print('    PASS')

print('\n=== I-1 全部 5 场景 PASS ===')
