"""
quant/scripts/check_breadth.py — 面包度门禁人工检查工具 (BREADTH_GATE_20260903)
================================================================================

用途: 每周二 12:00-12:30 UTC 空窗 (选股管线完成与引擎重启之间) 执行,
     判定本周是否触发"见顶拐点"——触发则本周 13:00 UTC 开仓窗关闭 (日频语义,
     恢复 = B<30% 后首升, 见 quant/docs/reports/BREADTH_GATE_20260903.md)。

规则 v2 (2026-09-03 用户定案: lookback=7 天, 与数据新鲜度对齐, 早 6 天暴露):
  B = 全市场站上 20 日线标的占比 (上市满 30 交易日才计入)
  触发跳过: B_now >= 45% 且 B_now - B_7d <= -10pp 且 B_now <= 55%
  恢复: 触发后 B 跌破 30%, 其后首次回升 → 次日恢复开仓 (不等轮换日)

口径与底稿同源: 当日 B 需宇宙成熟 (n_elig >= 50, 排除 04-28/05-01 幼年假触发,
当时 n_elig 仅 19-22, B 在 0~100% 间摆动); 7 天前参照允许用原始序列 (n_elig > 10),
与研究底稿的 05-15 / 08-20 停止点逐日复现一致。实盘期 n_elig=174+ 不受影响。

数据防护 (2026-09-03 部署实证):
  - ts 按小时整点对齐后拼表 (各标的秒级漂移 01:00:00/01:00:12 混存, 直接
    concat 会碎片化成稀疏矩阵);
  - 覆盖率 fail-closed: 当日有效 bar 标的占合格宇宙 < 80% 的日子从 B 序列
    剔除 (引擎只实时更新池内 5 标的, 周中宇宙冻结日的 B 是假数 — 2026-09-03
    实测冻结日 B 被压到 ~2%, 状态机会被假崩盘信号污染);
  - 须在管线刷新后运行 (step15 已挂 refresh_alpha_os, 周二全宇宙保鲜)。

用法:
  python quant/scripts/check_breadth.py                    # 以最新 bar 为"当日"
  python quant/scripts/check_breadth.py --date 2026-09-08  # 指定检查日
  python quant/scripts/check_breadth.py --history          # 打印历史触发/恢复周期 (验证用)
"""
import sys
import sqlite3
import argparse
import os
from datetime import timedelta

import pandas as pd

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
# --write 分支需导入 quant.hl.symbols (宇宙对齐) 与 trading.state (引擎镜像写库) —
# 脚本直跑时两者都不在默认 sys.path, 此处显式补齐 (与 engine.py 头部同款)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
_QUANT_DIR = os.path.join(_ROOT, 'quant')
if _QUANT_DIR not in sys.path:
    sys.path.insert(0, _QUANT_DIR)
# 不走 quant.config (其包内导入要求特殊 sys.path); 直接定位 alpha_os.db:
# env 覆盖 > 本地布局 quant/data > 服务器布局 <root>/data (与 dashboard app.py 同款回退)


def _find_db():
    """定位面包度数据源库 —— 统一走 `config.paths` 单一事实源（T-69）。

    历史缺陷: 本函数原用硬编码候选列表, 且 `quant/data/alpha_os.db` **排在
    `data/alpha_os.db` 之前**。而部署流程会把本地 `quant/data/` 下的残缺副本
    一并推送 → 云端命中一个仅供测试的空壳库（2026-09-15 实测仅 **8 标的**、
    数据停在 09-12），导致 `judge()` 恒返回 FAIL、引擎镜像不再更新 ——
    **门禁状态被冻结在最后一次成功判定上, 系统自身丧失感知能力**。
    该库掩蔽了真正的主库 `data/alpha_os.db`（108 标的、数据新鲜）。

    `config.paths` 的解析规则更稳健: 优先 `XNLH_DATA_DIR` 环境变量, 其次探测
    "确实含有效 *.db (>1KB)" 的目录, 且**根级 data/ 优先于 quant/data/**。
    """
    try:
        from config.paths import DB_ALPHA_OS
        if os.path.exists(DB_ALPHA_OS):
            return DB_ALPHA_OS
    except Exception:
        pass
    env = os.environ.get('XNLH_ALPHA_DB')
    if env:
        return env
    data_dir = os.environ.get('XNLH_DATA_DIR')
    if data_dir:
        return os.path.join(data_dir, 'alpha_os.db')
    # 兜底: 根级 data/ 优先 (与 config.paths 口径一致)
    for cand in (os.path.join(_ROOT, 'data', 'alpha_os.db'),
                 os.path.join(_ROOT, 'quant', 'data', 'alpha_os.db')):
        if os.path.exists(cand):
            return cand
    return os.path.join(_ROOT, 'data', 'alpha_os.db')


DB_PATH = _find_db()

B_TREND = 0.45   # 条件①: 高位分界 (趋势态)
B_DEEP = 0.55    # 条件③: depth 确认上限 (排除 45~55% 横跳噪音)
DROP_PP = 0.10   # 条件②: 7 天急坠定义 (pp)
LOOKBACK_DAYS = 7
MIN_HISTORY = 30
B_COLD = 0.30    # 恢复前置: 真崩盘确认线
# T-68 (2026-09-15): 恢复判定双通道的连续确认天数（防抖, 见 DEC-20260915-06）。
# 缺陷 B 的教训: 无确认时"首次微升即恢复"会在崩盘中途解除门禁。
CONFIRM_DEEP = 2   # 深度通道: 自最低点回升 >= DROP_PP, 需连续 N 日
CONFIRM_RISE = 3   # 不再急坠通道: 回撤修复 + B >= B_TREND, 需连续 N 日
MIN_SYMBOLS = 50 # 当日有效性地板: 幼年宇宙 (n_elig<50) 的 B 不作触发判定
MIN_COVERAGE = 0.80  # 覆盖率地板: 有效 bar 标的 / 合格宇宙 (防半冻结日假 B)
EXCLUDE_LOW_VOL_PCT = 0.30  # 剔除全市场后 30% 低波防御标的 (防蓝筹托盘钝化雷达)

# 纯 Crypto 排除清单 (策略做的是美股与韩股 Perp, 排除加密货币与 Meme 土狗对股票雷达的污染)
CRYPTO_EXCLUSIONS = {
    'BTC', 'ETH', 'SOL', 'BNB', 'DOGE', 'XRP', '1000PEPE', 'NEAR', 'LINK',
    'ZEC', 'PUMP', 'HYPE', 'RED', 'EDEN', 'CYS', 'CLO', 'BTW', 'BSP', 'FWDI',
    'VVV', 'CRCL', 'BMNR', 'BNC', 'AVAX', 'SUI', 'APT', 'FET', 'TAO', 'RENDER',
    'BITO', '1000SHIB', '1000BONK', 'WIF', 'PEPE', 'FLOKI', 'SATS'
}


def load_breadth(db_path=DB_PATH, exclude_low_vol_pct=EXCLUDE_LOW_VOL_PCT, exclude_crypto=True,
                 align_universe=True, asof=None, dead_after_days=None):
    """面包度序列 (美股/韩股同源口径 + 部署防护 + 低波过滤 + 纯股票雷达)。

    返回 (b, ref, n_elig, data_end):
      b     — 日频 B, 仅保留宇宙成熟且覆盖合格日, 触发判定/状态机用;
      ref   — 对齐到 b 索引的 7 天前参照;
      n_elig— 每日合格标的数 (上市满 30 交易日)。

    dead_after_days: 历史回放用。align_universe 只有今天的名单，回放过去不能用它；
    标的连续这么多天没有 bar 就不再算合格，只看当日及之前的数据。
    """
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        cutoff = (pd.to_datetime(asof, utc=True) - pd.Timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S') if asof is not None else None
        sample = conn.execute('SELECT ts FROM ohlcv_1h WHERE ts IS NOT NULL LIMIT 1').fetchone()
        numeric_ts = bool(sample and isinstance(sample[0], (int, float)))
        if cutoff is not None and numeric_ts:
            cutoff = int(pd.to_datetime(cutoff, utc=True).timestamp() * 1000)
        data_end = conn.execute("SELECT max(ts) FROM ohlcv_1h WHERE (? IS NULL OR ts <= ?)",
                                (cutoff, cutoff)).fetchone()[0]
        # 同源归并 (2026-09-12): T-21 后 alpha_os 同一标的存在 XYZ-/清洁 双命名行,
        # 若按原始串各成一列, 双方覆盖互补 → 任意单日 cov≈50% 恒低于 0.80 地板。
        # 同时宇宙对齐当前可交易域 (HL HIP-2 股票): 币安时代冻结遗留标的有累计
        # 30 天资格却永不再更新, 会把 cov 分母永久拖到 0.8 以下 (实测 102/179)。
        try:
            if align_universe:
                from quant.hl.symbols import get_symbol_resolver
                _resolver = get_symbol_resolver()
                _uni = {s for s in _resolver.list_hip2_symbols() if _resolver.is_stock(s)}
            else:
                _uni = None  # 合成宇宙/单测路径: 不做 HL 宇宙对齐
        except Exception as _uni_err:
            print(f'  WARNING: HL 宇宙解析失败 ({_uni_err}) — 本轮不做宇宙对齐 (cov 可能失真)')
            _uni = None
        close_map: dict = {}
        for (sym,) in conn.execute("SELECT DISTINCT symbol FROM ohlcv_1h"):
            base = sym.replace('XYZ-', '').replace('USDT', '')
            if _uni is not None and base not in _uni:
                continue
            if exclude_crypto and (base in CRYPTO_EXCLUSIONS or sym in CRYPTO_EXCLUSIONS):
                continue
            rows = conn.execute("SELECT ts, close FROM ohlcv_1h WHERE symbol=? AND (? IS NULL OR ts <= ?) ORDER BY ts",
                                (sym, cutoff, cutoff)).fetchall()
            if len(rows) < 200:
                continue
            # 批量解析时间，避免每个回测截止点逐行构造 Timestamp。
            s = pd.Series([close for _, close in rows],
                          index=pd.to_datetime([ts for ts, _ in rows], unit='ms' if numeric_ts else None,
                                               utc=True).tz_localize(None))
            # ts 秒级漂移对齐: 归整到小时整点, 同小时去重保留最后
            s.index = s.index.floor('h')
            s = s[~s.index.duplicated(keep='last')]
            if base in close_map:
                s = pd.concat([close_map[base], s])
                s = s[~s.index.duplicated(keep='last')].sort_index()
            close_map[base] = s.rename(base)
        close_frames = list(close_map.values())
    finally:
        conn.close()
    if not close_frames:
        empty = pd.Series(dtype=float)
        return empty, empty, empty, data_end
    close = pd.concat(close_frames, axis=1)
    daily = close.resample('1D').last()
    ma20 = daily.rolling(20, min_periods=20).mean()
    above = daily > ma20
    hist_days = daily.notna().cumsum()
    elig = hist_days >= MIN_HISTORY
    if dead_after_days is not None:
        elig &= daily.notna().astype(float).rolling(dead_after_days, min_periods=1).sum() > 0
    n_raw_elig = elig.sum(axis=1)
    cov = daily.notna().sum(axis=1) / n_raw_elig.clip(lower=1)

    min_sym_gate = 35 if exclude_crypto else MIN_SYMBOLS
    if exclude_low_vol_pct > 0:
        returns = daily.pct_change(fill_method=None)
        vol20 = returns.rolling(20, min_periods=15).std()
        vol_elig = vol20.where(elig)
        # 用 rank(pct=True) 精确剔除后 exclude_low_vol_pct, 自带平局处理 (防多标的相同低波动/停牌失效)
        rank_pct = vol_elig.rank(axis=1, pct=True, method='first')
        should_filter = n_raw_elig >= min_sym_gate
        is_low_vol = rank_pct.le(exclude_low_vol_pct) & should_filter.values[:, None]
        keep_mask = elig & (~is_low_vol)
        eff_min_symbols = int(min_sym_gate * (1.0 - exclude_low_vol_pct))
    else:
        keep_mask = elig
        eff_min_symbols = min_sym_gate

    n_elig = keep_mask.sum(axis=1)
    above_kept = above & keep_mask
    raw = ((above_kept.sum(axis=1) / n_elig.clip(lower=1))).where(n_elig > 10)
    b = raw.where((n_raw_elig >= min_sym_gate) & (n_elig >= eff_min_symbols) & (cov >= MIN_COVERAGE)).dropna()
    # 触发基准 ref: "7 天前的 B" → "7 日内最高 B" (2026-09-15 口径修订)。
    # 原口径隐含"渐进下跌"假设: 需 B 在 45~55% 高位区间停留, 同时 7 日跌幅累积到 -10pp。
    # 断崖行情下该假设失效 — 单日跌幅可超过触发区宽度(45~55% 仅 10pp 宽), B 直接跨过整个
    # 区间: 2026-09 云端实证 09-10 B=49.1% 而 7 日前仅 38.5% → drop=+10.6pp (判为"上涨");
    # 09-12 drop=-8.5pp (差 1.5pp); 09-13 起 B<45% → 条件①失效。整段暴跌(66%→31%)被完整
    # 跳过、门禁全程 OFF, 09-14 三笔做空止损 -18.674 USDC。改为相对 7 日内高点后 09-10
    # 即触发 (drop=-17.0pp)。min_periods=LOOKBACK_DAYS: 不足 7 天的头部不判 (保守)。
    ref = b.rolling(LOOKBACK_DAYS, min_periods=LOOKBACK_DAYS).max()
    return b, ref, n_elig, data_end


def _resolve(post):
    """B 路径的恢复判定 —— **双通道**（2026-09-15 修订, 见 DEC-20260915-06）。

    旧口径（单通道）: 首次跌破 30% → 其后首次回升 → 次日恢复。
    离线实证暴露两个生产缺陷:
      A. **死锁** —— 恢复前置硬要求 "B < 30%"。浅急坠（2026-09-10 触发时
         min B=50%）永不满足 → resume 恒为 None → 门禁无限期 ON、资金冻结，
         唯一出口是人工执行 "7 天无恢复" 重判条款。
      B. **过早恢复** —— "首次回升" 无确认。2026-08 周期: 08-28 跌破 30%
         (29.4%), 08-29 微升至 31.4% 即判 rise → 08-30 恢复开仓，而 08-30 /
         09-01 / 09-02 的 B 实为 21.6% / 21.2% / 28.8% —— 门禁在灾难最深的
         三天恰好是 OFF 的。

    新口径（双通道, 取先到者）:
      通道 1（深度, 治缺陷 B）: 首次跌破 30% 后，自最低点回升 >= DROP_PP
                              且为真实上行，连续 CONFIRM_DEEP 日确认。
      通道 2（不再急坠, 治缺陷 A）: 7 日回撤回到 -DROP_PP 内 且 B >= B_TREND，
                              连续 CONFIRM_RISE 日确认。
    与触发条件**对称**: 进入靠「7 日急坠 >= 10pp」，退出靠「回撤回到 10pp 内」；
    连续确认是必要的防抖（防止 ref 滚动导致的假修复）。

    返回 (below_day, rise_day, min_b):
      · below_day — 首次跌破 30% 之日; 通道 2 独力恢复时为 None;
      · rise_day  — 恢复确认达成之日; None 表示该段尚未走到。
    """
    if post.empty:
        return None, None, None
    min_b = float(post.min())
    prev = post.shift(1)
    below = post[post < B_COLD]

    cands = []  # [(确认达成日, below_day_or_None)]

    # 通道 1: 深度崩盘 —— 自最低点回升达标 + 连续确认
    if not below.empty:
        b0 = below.index[0]
        # 包含 b0 本身: 跌破 30% 当日往往就是真实最低点 (如 2026-09-15 的 26.5%),
        # 若只取 post.index > b0, 会把反弹首日错当成 low, 吞掉第 1 天确认
        seg_with_b0 = post[post.index >= b0]
        low = float(seg_with_b0.min()) if len(seg_with_b0) else min_b
        seg = post[post.index > b0]
        run = 0
        for d, v in seg.items():
            if v >= low + DROP_PP and v > float(prev.get(d, 0.0)):
                run += 1
                if run >= CONFIRM_DEEP:
                    cands.append((d, b0))
                    break
            else:
                run = 0
                low = min(low, float(v))

    # 通道 2: 不再急坠 —— 7 日回撤修复 + 仍在趋势态 + 连续确认
    ref = post.rolling(LOOKBACK_DAYS, min_periods=LOOKBACK_DAYS).max()
    ok = (post >= B_TREND) & ((post - ref) > -DROP_PP)
    run = 0
    for d, v in ok.items():
        if bool(v):
            run += 1
            if run >= CONFIRM_RISE:
                cands.append((d, None))
                break
        else:
            run = 0

    if not cands:
        return (below.index[0] if not below.empty else None), None, min_b

    rise_day, b0 = min(cands, key=lambda x: x[0])
    return b0, rise_day, min_b


def scan_cycles(b, ref):
    """门禁状态机: 触发 → (B 跌破 30%) → 首升 → 次日恢复。

    ref 语义 (由 load_breadth 提供): **7 日内最高 B** (2026-09-15 口径修订),
    故触发判据为 "B 仍 >=45% 且自 7 日内高点回撤 >=10pp 且 B <=55%" — 可捕捉断崖急坠。
    每个触发日独立解算恢复点 (只依赖其后 B 路径), 再顺序合并:
    落在上一活跃周期内的延续触发 = 同一轮灾难, 不另开周期 (周期起点取首触发日)。
    返回周期列表 [{trigger, below, rise, resume, min_b}]; resume=None 即持续中。
    """
    drop = b - ref
    trig = (b >= B_TREND) & (drop <= -DROP_PP) & (b <= B_DEEP)
    trigger_days = list(b.index[trig.fillna(False)])

    cycles = []
    for t in trigger_days:
        if cycles:
            prev = cycles[-1]
            if prev['resume'] is None or t < prev['resume']:
                continue  # 门禁仍活跃: 同一轮灾难的延续触发
        below, rise, min_b = _resolve(b[b.index >= t])
        cycles.append({
            'trigger': t,
            'below': below,
            'rise': rise,
            'resume': rise + timedelta(days=1) if rise is not None else None,
            'min_b': min_b,
        })
    return cycles


def state_asof(cycles, day):
    """以 day 为检查日的活跃门禁周期 (无则 None)。"""
    active = [c for c in cycles if c['trigger'] <= day and (c['resume'] is None or c['resume'] > day)]
    return active[-1] if active else None


def judge(db_path=None, day=None, exclude_low_vol_pct=EXCLUDE_LOW_VOL_PCT, exclude_crypto=True,
          align_universe=True):
    """程序化判定 (run_daily 周二管线 step46 调用): 返回状态 dict, 不打印。

    状态语义与 CLI main() 完全同源 (共用 load_breadth/scan_cycles/state_asof):
      state: 'ON'  — 检查日落在活跃门禁周期内 (本周开仓窗应关)
             'OFF' — 无活跃周期
             'FAIL' — 数据不足/覆盖率不够, 本次不可判 (fail-closed, 保留上周状态)
      new_trigger: 检查日当日是否新触发 (三条规则全中)
      needs_human: 活跃周期超 7 天无恢复 ("门禁只保一次" 条款, 需人工重判)

    注: 返回键 'b_ref_7d' 保留名称以向后兼容 (引擎镜像/面板消费者),
        其值自 2026-09-15 起语义为 "7 日内最高 B" (原为 "7 天前的 B")。
    """
    res = {'asof': None, 'day': None, 'n_elig': 0, 'b_now': None,
           'b_ref_7d': None, 'drop_pp': None, 'new_trigger': False,
           'state': 'FAIL', 'cycle': None, 'needs_human': False,
           'reason': None}
    b, ref, n_elig, data_end = load_breadth(db_path or DB_PATH,
                                            exclude_low_vol_pct=exclude_low_vol_pct,
                                            exclude_crypto=exclude_crypto,
                                            align_universe=align_universe)
    res['asof'] = str(data_end)
    if b.empty:
        res['reason'] = '面包度数据不足 (合格标的 <35 或覆盖 <80%)'
        return res
    d = pd.Timestamp(day).normalize() if day else pd.Timestamp(data_end).normalize()
    res['day'] = str(d.date())
    if d not in b.index:
        res['reason'] = f'{d.date()} 当日不可判 (宇宙未成熟/覆盖不足, 数据未刷新?)'
        return res
    cycles = scan_cycles(b, ref)
    b_now = float(b.get(d))
    b_past = float(ref.get(d))
    drop = b_now - b_past
    res.update({'n_elig': int(n_elig.get(d, 0)), 'b_now': round(b_now, 4),
                'b_ref_7d': round(b_past, 4), 'drop_pp': round(drop * 100, 1),
                'new_trigger': bool(b_now >= B_TREND and drop <= -DROP_PP
                                    and b_now <= B_DEEP)})
    cyc = state_asof(cycles, d)
    if cyc is None:
        res['state'] = 'OFF'
    else:
        res['state'] = 'ON'
        res['cycle'] = {
            'trigger': str(cyc['trigger'].date()),
            'below_30': str(cyc['below'].date()) if cyc['below'] is not None else None,
            'rise': str(cyc['rise'].date()) if cyc['rise'] is not None else None,
            'resume': str(cyc['resume'].date()) if cyc['resume'] is not None else None,
            'min_b': round(float(cyc['min_b']), 4),
        }
        res['needs_human'] = (d - cyc['trigger']).days > 7 and cyc['resume'] is None
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', type=str, default=None, help='检查日 YYYY-MM-DD (默认=最新bar日期)')
    ap.add_argument('--history', action='store_true', help='打印历史触发/恢复周期 (验证用)')
    ap.add_argument('--exclude-low-vol', type=float, default=EXCLUDE_LOW_VOL_PCT,
                    help=f'排除波动率后百分比 (默认={EXCLUDE_LOW_VOL_PCT}, 0=不排除)')
    ap.add_argument('--include-crypto', action='store_true', help='包含纯 Crypto 标的 (默认排除)')
    ap.add_argument('--refresh', action='store_true',
                    help='判定前增量拉新全宇宙 alpha_os K线 (调用 refresh_alpha_os, 6线程并发)')
    ap.add_argument('--write', action='store_true',
                    help='判定后写入 trading_log.db shadow_state 引擎镜像 (step46 同源 judge(); '
                         'FAIL 不写 = fail-closed; 写后引擎下周期生效, 无需重启)')
    args = ap.parse_args()

    if args.refresh:
        print("=" * 64)
        print("  --refresh 增量拉新全宇宙 alpha_os 数据 (并发 HL candleSnapshot)")
        print("=" * 64)
        try:
            from quant.universe.data_refresh import refresh_alpha_os
            n_new, failed = refresh_alpha_os()
            print(f"  [REFRESH] alpha_os 新增 {n_new} 根 K 线, 失败标的: {len(failed)}")
        except Exception as e:
            print(f"  [WARN] refresh_alpha_os 异常: {e}")

    if args.write:
        res = judge(day=args.date, exclude_low_vol_pct=args.exclude_low_vol,
                    exclude_crypto=not args.include_crypto)
        print("=" * 64)
        print("  --write 判定 (step46 同源 judge())")
        print("=" * 64)
        if res['state'] == 'FAIL':
            print(f"  [FAIL] 面包度不可判: {res['reason']} — 不写库 (fail-closed, 保留现有状态)")
            return
        print(f"  day={res['day']} | B={res['b_now'] * 100:.0f}% (7日内高点 {res['b_ref_7d'] * 100:.0f}%, "
              f"{res['drop_pp']:+.0f}pp) | 状态: {res['state']} | 当日新触发: {res['new_trigger']}")
        if res['cycle']:
            c = res['cycle']
            print(f"    活跃周期: 自 {c['trigger']} 触发, 周期最低 B={c['min_b'] * 100:.0f}%")
        import json as _json
        from trading import state as _tst
        _tst.set_value('trading_log.db', _tst.K_BREADTH_GATE_STATE,
                       _json.dumps(res, ensure_ascii=False))
        print('  [OK] 已写入 trading_log.db shadow_state (引擎下周期生效)')
        return

    b, ref, n_elig, data_end = load_breadth(exclude_low_vol_pct=args.exclude_low_vol,
                                            exclude_crypto=not args.include_crypto)
    if b.empty:
        print('[FAIL] 面包度数据不足 (合格标的未达 50 或覆盖 < 80%)')
        return

    cycles = scan_cycles(b, ref)

    if args.history:
        print("=" * 64)
        print("  面包度门禁历史周期 (触发 → 恢复)")
        print("=" * 64)
        if not cycles:
            print("  历史无触发")
        for c in cycles:
            trig = c['trigger'].date()
            below = c['below'].date() if c['below'] is not None else '未跌破30%'
            resume = c['resume'].date() if c['resume'] is not None else '— (持续中)'
            print(f"  触发 {trig}  |  跌破30%: {below}  |  恢复开仓: {resume}  |  周期最低 B={c['min_b'] * 100:.0f}%")
        print("=" * 64)
        return

    if args.date:
        day = pd.Timestamp(args.date)
        if day not in b.index:
            day = b.index.asof(day)
            print(f"  [NOTE] 指定日无有效 B (宇宙未成熟/覆盖不足), 回退至 {day.date()}")
    else:
        day = pd.Timestamp(data_end).normalize()
        if day not in b.index:
            # 实盘模式 fail-closed: 当日 B 无效 (覆盖不足 = 宇宙数据冻结),
            # 退回旧日判定会把陈旧 B 当今朝读数 — 拒绝判定
            last_valid = b.index[-1]
            print("[FAIL] 当日面包度不可判: 宇宙数据覆盖不足 (数据未刷新?)")
            print(f"       最新 bar: {data_end} | 最近有效判定日: {last_valid.date()}")
            print("       → 先跑 step15/refresh_alpha_os 保全宇宙保鲜, 再判定")
            return

    # ---- [1] 当日触发检查 (周二空窗用) ----
    b_now = b.get(day)
    b_past = ref.get(day)

    print("=" * 64)
    print("  面包度见顶拐点门禁 — 周二 12:00-12:30 UTC 空窗检查")
    print("=" * 64)
    print(f"  数据截止: {data_end} | 检查日: {day.date()} | 合格标的: {int(n_elig.get(day, 0))}")
    if pd.isna(b_now) or pd.isna(b_past):
        print("  [FAIL] 面包度数据不足 (需当日与 7 日内高点均有有效值)")
        return
    drop = b_now - b_past
    print(f"  B_now  = {b_now * 100:.0f}%   (7 日内高点 {b_past * 100:.0f}%, 回撤 {drop * 100:+.0f}pp)")
    print(f"  条件①  B_now >= 45%        : {'✓' if b_now >= B_TREND else '✗'}")
    print(f"  条件②  7日内回撤 <= -10pp  : {'✓' if drop <= -DROP_PP else '✗'}")
    print(f"  条件③  B_now <= 55% (depth): {'✓' if b_now <= B_DEEP else '✗'}")
    trigger = b_now >= B_TREND and drop <= -DROP_PP and b_now <= B_DEEP
    print("-" * 64)
    if trigger:
        print("  🚨 [TRIGGERED] 高位急坠 → 本周 13:00 UTC 开仓窗【关闭】")
    else:
        print("  ✅ [PASS] 当日未新触发（既有周期仍可能使门禁保持 ON —— 见下方状态机）")

    # ---- [2] 门禁状态机 (活跃周期 + 恢复进度, 触发后每日加查用; 进度按检查日截断) ----
    print("-" * 64)
    cyc = state_asof(cycles, day)
    if cyc is None:
        print("  门禁状态: 【OFF】 检查日不在任何活跃周期内")
    else:
        print(f"  门禁状态: 【ON】 自 {cyc['trigger'].date()} 触发起生效")
        post = b[(b.index >= cyc['trigger']) & (b.index <= day)]
        below, rise, min_b = _resolve(post)
        if rise is not None:
            if below is not None:
                print(f"    恢复: B 于 {below.date()} 跌破 30%, "
                      f"{rise.date()} 深度通道确认 → 次日恢复开仓")
            else:
                print(f"    恢复: 7 日回撤已修复至 -10pp 内, "
                      f"{rise.date()} 不再急坠通道确认 → 次日恢复开仓")
        elif below is None:
            print(f"    恢复进度: 尚未跌破 30%, 且 7 日回撤未修复 "
                  f"(至今最低 B={min_b * 100:.0f}%) — 等待回撤修复或深度确认")
        else:
            print(f"    恢复进度: 已于 {below.date()} 跌破 30%, "
                  f"等待自最低点回升 >=10pp 并连续 {CONFIRM_DEEP} 日")
        if (day - cyc['trigger']).days > 7:
            print("    ⚠ 活跃已超 7 天无恢复 — 下个轮换日人工重判 (门禁只保一次)")
    print("=" * 64)


if __name__ == '__main__':
    main()
