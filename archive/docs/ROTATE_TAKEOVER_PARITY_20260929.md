---
doc_id: LOG-002
title: 选股轮换 Rust 接管前三缺口补齐与双轨对账报告
type: log
status: active
owner: quant-team
created_utc: 2026-09-29T14:55:00Z
updated_utc: 2026-09-29T15:30:00Z
supersedes: null
related:
  - DEC-20260929-03
  - quant/docs/TASK_BOARD.md (T-OPS-06 / T-OPS-07)
  - quant/docs/STATUS.md
  - quant/docs/RUST_ENGINE_CONTRACT.md
---

# 选股轮换 Rust 接管前三缺口补齐与双轨对账报告 (2026-09-29)

> 起因: 上一轮 dry-run 对账确认 Rust `rotate --force` 的**决策层**与 Python 一致后，
> 提出"接管前还差三件事"——未收敛告警 / 面包度门禁镜像 / 选股日报。
> 本轮把三件事全部补齐，并用**有进有出的真实轮换场景**做了 Python vs Rust 双轨对账。
> **生产未动**：选股仍由 Python `run_daily` (cron `15 12 * * 2`) 执行；全部改动在本地开发树。

## 一、结论

| 项 | 结果 |
|---|---|
| 缺口 1 未收敛告警 | ✅ 已补齐 (Telegram, Python 同款文案与触发条件) |
| 缺口 2 门禁镜像 + 周报 | ✅ 已补齐 (universe.db kv 镜像 + 周二周报推送) |
| 缺口 2 选股日报 | ✅ 已补齐 (`universe-report` 子命令 + rotate 收尾打印 + daily_reports 落库 + Telegram 摘要) |
| 缺口 3 双轨对账 | ✅ 已执行：**轮换层 100% 同源** (标的/方向/L_score/state_log 审计文本/最终池 全一致) |
| **新发现 缺口 4** | ⚠ **逐标的七态状态机 (`evaluate_transitions`) 在 Rust 侧完全未实现** — 见 §五 |

## 二、三个缺口的补齐内容

| # | 缺口 | Python 原行为 (被冻结蓝本) | 修复前 Rust | 修复后 Rust | 落点 |
|---|---|---|---|---|---|
| 1 | 轮换未收敛无告警 | `step4_rotate`: 未收敛 → 不盖章 + `TelegramAlert().error` | 只 `eprintln!` 到日志, 无告警通道 | 同条件触发 Telegram 告警 (文案含前后池/目标池/调整项/下次自动尝试) | `registry.rs::rotation_alert_message` + `main.rs::finalize_rotation` |
| 2a | 面包度门禁 universe.db kv 断更 | `step46_breadth_gate`: 判定写 `kv.breadth_gate_state` + `breadth_gate_judged_at` + Telegram 周报 | 无 (引擎镜像由 `breadth --write` 每日 07:15 写, 但 universe.db kv 无人写) | 从引擎侧 `shadow_state` 读最新判定 → 镜像进 universe.db kv + 推周报; **fail-closed** (FAIL/缺失不覆盖) | `registry.rs::mirror_breadth_gate_state` / `breadth_gate_weekly_message` |
| 2b | 选股日报消失 | `step5_report` → `universe/report.py` (生命周期分组 + 池状态 + 当日变化 + 轮换参数, 落 `daily_reports`) | 无 | `xnlh-ops universe-report [--push]` 子命令; rotate 收尾自动打印 + 落库; 推送走 <4000 字符摘要版 | `registry.rs::generate_daily_report` / `universe_report_push_message` |

**已知口径差异 (2a)**: 镜像来源是 `breadth --write` 每日 07:15 的判定 (数据截止当日 11:00),
不再像 Python 那样在轮换后按当日 12:00 数据重判。同一天、同一状态机, 只是判据时点略早;
fail-closed 语义与引擎实际读取源 (`trading_log.db shadow_state`) 不变。

## 三、验证证据

### 3.1 单测 (新增 5 项, `universe-engine/src/registry.rs`)
- `test_rotation_alert_message_contains_key_fields` — 告警文案含日期/前后池/目标池/重试命令
- `test_mirror_breadth_gate_state_mirror_and_fail_closed` — 无状态→跳过; FAIL→不覆盖 kv; ON→镜像 + 时间戳
- `test_breadth_gate_weekly_message_on_off_and_needs_human` — ON/OFF/活跃周期/门禁只保一次 四种分支
- `test_generate_daily_report_matches_python_shape` — 合成库逐字段对齐 Python `_format_symbol_line` 格式 (`Q= 70.0  G= +1.2  [RISING  ]` / `PF=0.77 Exp=-0.40% T=8 WR=50%`), 落库 `daily_reports`
- `test_universe_report_push_message_truncates_and_escapes` — HTML 转义 + 4096 上限收敛 (转义后仍 <4000)

### 3.2 实库演练 (本地 universe.db 副本, 不动生产)
```bash
cp quant/universe/universe.db /tmp/test_uni.db
./quant-rs/target/release/xnlh-ops universe-report --db-universe /tmp/test_uni.db
```
产出 51KB 日报 (119 标的, 生命周期 5 组), RECENT STATE CHANGES 9 条, 全部渲染正常。

### 3.3 门禁 (全绿)
| 门禁 | 结果 |
|---|---|
| `cargo test --workspace` | **142 passed / 0 failed** (22 个 test target) |
| `cargo clippy --workspace --all-targets -- -D warnings` | **0 error** |
| `cargo fmt --all -- --check` | **0 diff** |
| `pytest quant/tests` | **248 passed / 3 skipped** (与基线一致) |
| `code_check.py` | **13/13 PASS** |

> 附带修复: 本轮为让 clippy 全绿, 修了 **8 处既有阻断** (`asset_score_v2.rs` 1 处 matches! 宏;
> `sltp-engine/src/lib.rs` 测试 6 处 `Default::default()` 字段赋值; `breadth.rs` 1 处 `.min(50)` 死代码;
> `refresh.rs` 1 处冗余 `let t2 = t2`)。均为机械修复, 无行为变更。

## 四、双轨对账明细 (缺口 3)

**方法**: 从 `state_log` 逆推 2026-09-29 轮换前状态 (池 = ARM/KORU/NBIS/SMSN/SNDK,
NCLD/SOFTBANK 在 SHADOW, KIOXIA QUALIFIED, SKHX UNIVERSE), 复制两份 universe.db,
**同一输入**分别喂给 Python `registry.evaluate_transitions(allow_rotation=True)` 与
Rust `xnlh-ops rotate --force` (无 `--write`)。

| 维度 | Python (副本 A) | Rust (副本 B) | 一致? |
|---|---|---|---|
| 跌出池 | KORU, SMSN (PRODUCTION→SHADOW) | KORU, SMSN (PRODUCTION→SHADOW) | ✅ |
| 进入池 | KIOXIA (L=86.1), SKHX (L=77.2) | KIOXIA (L=86.1), SKHX (L=77.2) | ✅ |
| state_log 审计文本 | `v2轮换: 进入目标池 Top5 (L_score=86.1)` 等 4 条 | 逐字相同 4 条 | ✅ |
| 最终 PRODUCTION | ARM, KIOXIA, NBIS, SKHX, SNDK | ARM, KIOXIA, NBIS, SKHX, SNDK | ✅ |
| 成交额门禁 | 434 键映射 + 110 别名键 (Python 同口径) | 同左 | ✅ |
| **逐标的七态转换** | **META/QCOM QUALIFIED→SHADOW (2 条)** | **无 (未实现)** | ❌ **缺口 4** |

**解读**: 轮换决策层 (Top5 + 状态机轮换部分) 已 100% 同源, 可用;
但 Python 的**逐标的每日状态机** (UNSEEN→QUALIFIED 的数据量门槛、QUALIFIED→SHADOW 的分数达标、
PRODUCTION→DECAY 的连续低分 + 多窗恶化、DECAY→QUARANTINE、QUARANTINE→QUALIFIED)
在 Rust 侧**一行都没有**。若此刻切 cron, 新标的将永远停在 UNSEEN 无法晋级,
劣化标的也不会进 DECAY/QUARANTINE, 池子只会被 Top5 逻辑搅动而失去"出选慢"的防线。

## 五、还没做的事

1. **T-OPS-07 (阻断切换)**: 逐标的七态状态机移植到 `universe-engine::registry`
   (含 `_count_1h_bars` 720 根门槛与 score history 连续确认), 需带单测 + 同场景双轨复测。
2. **日股窗口指纹依赖风险**: `signal_session_is_kr` 对 Jp 标的靠成交量指纹落 KR 同时窗,
   实测 KIOXIA KR 窗占比 **61.1%**, 门槛 60% — 只高 1.1pp。跌穿即静默翻美股窗 (13-20)
   而 is_eod 仍按东京, 重新制造 T-42 式割裂。建议 Jp 显式映射 0-6 窗, 不依赖指纹。
3. `state_log` 14:29 `--force-rotate` 控制台打印 9 条转换但库内无新记录 的异常仍未定位
   (本轮复现的 Rust dry-run 在 0 调整时同样零写入, 属预期, 与该异常无关)。
4. EU 会话假日表 (宇宙内无欧股标的, 维持借美股表)。
5. **部署未做**: 本轮改动未提交、未部署; 是否提交/部署待你拍板。

## 六、复现命令

```bash
# 1. 双轨对账 (本地副本, 不动生产)
cd /mnt/d/XNLH
cp quant/universe/universe.db /tmp/a.db && cp quant/universe/universe.db /tmp/b.db
# (用 §四 方法把两份库回退到轮换前状态, kv.last_rotation_date='2026-09-15')
/home/man_shan_ji/xnlh-venv/bin/python -c "...registry.evaluate_transitions(allow_rotation=True)..."  # 副本 A
XNLH_DATA_DIR=/tmp ./quant-rs/target/release/xnlh-ops rotate --force \
  --db-universe /tmp/b.db --db-trading data/trading_log.db --db data/hyperliquid_1h.db           # 副本 B

# 2. 门禁
cd quant-rs && cargo test --workspace && cargo clippy --workspace --all-targets -- -D warnings && cargo fmt --all -- --check
cd .. && python quant/scripts/code_check.py
```
