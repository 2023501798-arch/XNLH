"""signal_builder 契约测试 (T-TEST-01 补齐)
==========================================
2026-10-06 由 omp 补。动机: Rust 侧 `build_breakout_opening_signal` 补行为级
单测时发现两条**极易被误读**的契约, 而 Python 侧 (实盘与回测的真正信号源)
竟然没有任何测试钉住它们 — 只钉一侧, 另一侧照样会漂。

两条契约 (两端实现逐字同构, 见 Python `signal_builder.py:196` 与 Rust
`signal-builder/src/lib.rs:421` 的 `for h in range(hold_hours)`):

  1. **hold_hours 是"从开仓 bar 起共标记 N 根", 含开仓 bar 自身**
     (Python/Rust 都是 `range(hold_hours)` 区间语义)。
     → `hold_hours=1` 只标开仓那根本身; `=2` 标 2 根; `=0` 一根都不标
       (等于禁用该参数, 不是"开仓后下一根清零")。
     我最初的假设是后者, 被 Rust 测试失败推翻 — 故两端都必须钉住。

  2. **`build_breakout_opening_signal` 不做排序/去重**
     调用方必须先 `dedup_bars_keep_last` (Rust) / 同口径的去重步骤。
     乱序原样喂入会按原顺序处理, 首根被当作开盘 bar, 信号整体错位。
"""

import pandas as pd
import pytest

from quant.trading.signal_builder import build_breakout_opening_signal


def _bars(rows):
    """构造 signal_builder 期望的 ohlcv DataFrame。

    rows: [(hour, open, high, low, close, volume), ...] — 日期固定在周五
    2026-09-25 (美股交易日), 与 Rust 侧 fixture 同日以保持可比。
    """
    ts = [
        pd.Timestamp(f"2026-09-25 {h:02d}:00:00", tz="UTC") for h, *_ in rows
    ]
    return pd.DataFrame(
        {
            "symbol": ["SNDK"] * len(rows),
            "ts": ts,
            "open": [r[1] for r in rows],
            "high": [r[2] for r in rows],
            "low": [r[3] for r in rows],
            "close": [r[4] for r in rows],
            "volume": [r[5] for r in rows],
        }
    )


# 与 Rust 侧同一组干净美股 bars: 13:00 定区间, 14:00 放量真突破
CLEAN = [
    (13, 100.0, 102.0, 98.0, 101.0, 100.0),
    (14, 101.0, 106.0, 100.5, 105.0, 500.0),
    (15, 105.0, 107.0, 104.0, 106.0, 200.0),
    (16, 106.0, 106.5, 105.0, 105.5, 150.0),
]


def _signals(df, **kw):
    out = build_breakout_opening_signal("SNDK", df, **kw)
    if out is None or out.empty:
        return []
    return [int(v) for v in out["signal"].tolist()]


def test_py_hold_hours_zero_marks_nothing():
    """契约 1: hold_hours=0 → range(0) 空区间, 连开仓 bar 都不标。

    这是我最容易读错的一条 ("以为会开仓后下一根清零"), 必须在两端都钉死。
    """
    df = _bars(CLEAN)
    sig = _signals(df, hold_hours=0)
    assert sig, "应返回非空 DataFrame (长度等于输入 bar 数)"
    assert all(v == 0 for v in sig), f"hold_hours=0 时一根都不该标, 实得 {sig}"


def test_py_hold_hours_one_marks_entry_bar_only():
    """契约 1: hold_hours=1 → 只标开仓 bar 自身 (含开仓 bar)。"""
    df = _bars(CLEAN)
    sig = _signals(df, hold_hours=1)
    assert sig[1] == 1, "开仓 bar (14:00) 必须被标"
    assert sig[2] == 0, "hold_hours=1 时第 2 根必须为 0"


def test_py_hold_hours_two_covers_two_bars():
    """契约 1: hold_hours=2 → 标开仓 bar + 下一根, 第 3 根清零。"""
    df = _bars(CLEAN)
    sig = _signals(df, hold_hours=2)
    assert sig[1] == 1 and sig[2] == 1, "hold_hours=2 应覆盖 2 根"
    assert sig[3] == 0, "hold_hours=2 时第 3 根必须清零"


def test_py_sorts_and_dedups_internally_documented():
    """⚠ 已证实的分叉 (2026-10-06 复核): Python 侧**内部**排序 + 按 ts 去重
    (signal_builder.py:124-128), Rust 侧**不排序不去重** (要求调用方先调
    `dedup_bars_keep_last`)。

    本测试的职责是**把这个分叉钉住**, 而不是掩盖它:
      - Python: `df.sort_values('ts')` + `df[~df['ts'].duplicated(keep='last')]`
      - Rust:  `build_breakout_opening_signal` 原样处理, 排序/去重是调用方职责

    后果: 同一份乱序或有重复 ts 的 bars, 两端会给出不同信号 — 违反
    `AGENTS.md` 铁律 2 (信号物理同源)。已立项 `T-OPS-29` 跟踪修复。

    若 Rust 侧改为内部排序 (与 Python 对齐, 推荐方向), 本测试帮助确认
    Python 侧行为不变。
    """
    df = _bars(CLEAN)
    ordered_sig = _signals(df, hold_hours=3)
    assert ordered_sig[1] == 1, "正常突破必须被标"

    # 乱序输入: Python 内部排序 -> 与有序结果一致
    shuffled = _bars([CLEAN[3], CLEAN[0], CLEAN[1], CLEAN[2]])
    shuffled_sig = _signals(shuffled, hold_hours=3)
    assert shuffled_sig == ordered_sig, (
        "Python 侧内部排序后, 乱序输入必须与有序输入一致 — "
        "若失败说明该行为被改, 需同步 review Rust 侧 (T-OPS-29)"
    )

    # 重复 ts (keep last): 后写入的 bar 覆盖先前的
    dup = _bars([CLEAN[0], CLEAN[1], CLEAN[1], CLEAN[2], CLEAN[3]])
    # 第二根 14:00 换成"假未突破"版本 (close 99, 无放量)
    dup.loc[2, ["open", "high", "low", "close", "volume"]] = [100.0, 101.0, 98.0, 99.0, 50.0]
    dup_sig = _signals(dup, hold_hours=3)
    assert len(dup_sig) == 4, "重复 ts 必须被去重 (keep=last), 输出长度 = 4"
    assert dup_sig[1] == 0, "keep=last 后 14:00 是假未突破版本, 不得开仓"


def test_py_empty_df_returns_none_or_empty():
    """空输入不得 panic (与 Rust 的"空 bars → 空结果"对应)。"""
    empty = pd.DataFrame(
        columns=["symbol", "ts", "open", "high", "low", "close", "volume"]
    )
    out = build_breakout_opening_signal("SNDK", empty, hold_hours=3)
    assert out is None or out.empty, "空输入必须返回 None 或空 DataFrame"


def test_py_default_hold_hours_matches_contract():
    """默认值仍是 3 (BREAKOUT_V20_SIGNAL 口径, 防静默改默认)。"""
    import inspect
    sig = inspect.signature(build_breakout_opening_signal)
    assert sig.parameters["hold_hours"].default == 3
