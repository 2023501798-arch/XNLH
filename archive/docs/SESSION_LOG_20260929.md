---
doc_id: LOG-003
title: 2026-09-29 轮换日全程工作台账 (从交办到收口)
type: log
status: active
owner: quant-team
created_utc: 2026-09-29T16:10:00Z
updated_utc: 2026-09-29T16:10:00Z
supersedes: null
related:
  - LOG-002 ROTATE_TAKEOVER_PARITY_20260929.md
  - DEC-20260929-01 / 02 / 03
  - quant/docs/STATUS.md
  - quant/docs/TASK_BOARD.md
---

# 2026-09-29 轮换日全程工作台账

> 本文是 09-29 全天从"交办任务"到"收口"的完整事实流水：每一轮做了什么、证据是什么、
> 结论是什么、留下什么。所有数字均为当日实测，运行时可复现（命令随文给出）。
> 生产纪律贯穿全天：**每个生产动作（推送/部署/换池）均获用户逐次批准后才执行。**

## 阶段总览

| # | 阶段 | 触发 | 结果 |
|---|---|---|---|
| 1 | volume-gate 双侧失效修复 | 生产事故 (NCLD/SOFTBANK 进池) | 78f3015，T-FIX-12 done |
| 2 | 推送 + 部署 + 重跑选股 | 用户指令 | 池收敛 5 标的；暴露 state_log 异常 |
| 3 | 日股会话误判修复 (T-42) | KIOXIA 进池暴露 | 7d50151，T-42 done |
| 4 | 再次推送 + 部署 + 重跑选股 | 用户指令 | 池不变，引擎热装载 |
| 5 | 答疑：KIOXIA 收益按哪个时段算 | 用户提问 | 韩股/东证同时窗；暴露指纹依赖风险 |
| 6 | 答疑：选股用 Rust 还是 Python | 用户提问 | Python run_daily；Rust 未接管 |
| 7 | Rust rotate dry-run 对账 | 用户批准 | 决策层同源；指出三缺口 |
| 8 | 三缺口补齐 + 双轨对账 + 报告 | 用户指令 | 17eab0c；发现七态状态机缺口 |
| 9 | 上下文维护 + git 清理 | 用户指令 | 文档全量落盘；.git 39M→30M |
| 10 | 提交 + 推送 GitHub | 用户指令 | 17eab0c 已推送 |
| 11 | 系统现状只读核查 | 用户指令 | 见 §九 |
| 12 | 诚实风险评估 | 用户追问 | 见 §十 |

---

## 一、volume-gate 双侧失效修复 (DEC-20260929-01 / T-FIX-12)

**事故**: 选股把 NCLD、SOFTBANK 两只低流动性标的选进生产池。

**根因 (双侧同时失效)**:
1. Python 侧键名不匹配 —— 门禁映射用 `XYZ-NCLD` 全名构建，查询用裸名 `NCLD`；
2. 别名盲区 —— universe.db `symbols.base_asset` 是库侧名 (如 XYZ-SKHX → SKHYNIX)，17/119 符号门禁被静默跳过；
3. Rust 侧 `run_rotate` 直接把 `vol_percentile_map` 传 `None` → 全宇宙门禁失效 (fail-open)。

**修复**:
- Python `quant/universe/asset_score_v2.py`: 新增 `_vol_key_variants()` / `_lookup_vol_pct()` / `_extend_vol_map_with_aliases()`，注册全名变体 + 别名桥；
- Rust `quant-rs/crates/universe-engine/src/asset_score_v2.rs`: 同口径 `build_vol_percentile_map` / `lookup_vol_pct` / `extend_vol_map_with_aliases`；
- `quant-rs/bins/xnlh-ops/src/main.rs` `run_rotate`: 构造并传入 vol_map (原传 None)；
- 新测 `quant/tests/test_volume_gate_keys.py` (6 项)；
- `quant/tests/test_rotation_freeze.py` 补 monkeypatch 隔离 (原缺陷: `_DB_PATH` 在模块顶部拷贝，patch 打不到，读到真实 dev 库)。

**证据**: 修复后 22→14 幸存，NCLD (vol pct 13.1) / SOFTBANK (36.4) 按 min_volume_percentile=50 正确 FAIL；pytest 248 全绿 (补隔离缺陷后)。

## 二、第一次推送 + 部署 + 重跑选股

- `git push`: 78f3015 → origin/main；
- `python quant/scripts/deploy_rust_binary.py`: 全护栏通过 (quant-rs 树干净 / 0 持仓 / 门禁 ON) → 本地重建 → 上传 → **远端 SHA 强一致 `1e4d8c6d`** → 旧版留底 `/opt/xnlh/bin/xnlh-real.bak-6ea8eeaa` → 引擎重启；
- 验收: service active、19.5MB 常驻、装载新池、双向方向范围、doctor **0 问题**；
- 云端 `run_daily --force-rotate` (14:29) 完成: **池 = ARM, KIOXIA, NBIS, SKHYNIX, SNDK**；
- **发现异常**: 控制台打印 9 条状态转换 (含 KORU PRODUCTION→SHADOW 等 12:15 轮前旧状态)，但 `state_log` 最后条目停在 13:36:05；已排除双 universe.db (云端仅 `/opt/xnlh/quant/universe/universe.db`)。→ 登记 T-FIX-14，未定位。

## 三、日股会话误判修复 (DEC-20260929-02 / T-42)

**问题**: KIOXIA 经选股进池，但 `classify_session` 静态表只收东证代码 (TYO7203…)，HL 上日股以公司名上架 → 落 `Default=Us`：
- `is_eod` 对 Us = "13-20 UTC 之外即日终态" → 东京正盘判强平、东京深夜反而放行 (完全反置)；
- `market_calendar` 的 Jp 分支借美股假日表 → 东证假日不拦、美国假日误伤。

**修复** (`7d50151`):
- `signal-builder` `JP_STOCK_CODES` 补 `KIOXIA` / `SOFTBANK` (成交量指纹实测 60.8% / 80.2% 集中 UTC 0-6)；
- `market_calendar.rs` 新增 `JP_HOLIDAYS_2026` (19 天东证法定假日；成人/海/敬老=第 N 周一、5/3 周日→5/6 振替、春分 3/20、秋分 9/23 均核准) + `SessionType::Jp` 路由；
- 回归测试 3 组 (分类 / is_eod 东京时辰对照 / closed_reason 拦 9/22·5/6 放 11/26·9/24)；
- **Python 冻结蓝本未动** —— KIOXIA 经指纹判 KR，与 JP 同时窗，收益口径零变化，避免孪生分叉。

## 四、第二次推送 + 部署 + 重跑选股

- `git push`: 7d50151 → origin/main；
- `deploy_rust_binary.py` 再次全护栏通过并部署 (同批含 cb7a52f 的 --write/平仓 guard/前视截断)；
- 云端 `run_daily --force-rotate` (14:29): 池不变 (5 标的)，引擎下一整点热装载；
- 汇报口径: 改了什么 / 怎么验的 / 没什么 + state_log 异常待查。

## 五、答疑：KIOXIA 的收益是按韩股还是美股时段算的？

**结论: 韩股时段 (UTC 0-6)，与东证同时窗；不是美股。T-42 前后数字不变。**

**证据链 (代码级 + 实测)**:
1. 打分函数 `asset_score_v2.py` 本身不看时段；
2. 收益数字来源 = `rolling_engine` → `quant.trading.signal_builder.build_breakout_opening_signal`，二值分支：KR → SESSION_HOURS 0-6 / 入场 1-3 点 / EOD 06:00；否则美股 13-20 / 入场 14-16 / EOD 20:00。**Python 侧无 JP 分支**；
3. KIOXIA 不在 `KR_STOCK_CODES`、不在 `SYMBOL_MAP` (表内仅 SNDK)、非 crypto → 落成交量指纹 `detect_by_volume` → 实测近 30 日 **KR 窗 61.1% vs US 窗 38.9%** (门槛 60%) → 判 KR；
4. 全量 1126 根 1H bar: **Python 30 个非零信号全部落在 UTC 1-5 点，美盘窗 0 个**；Rust `backtest-cli` 同库 10 笔交易，入场全在 2-4 点，美盘窗 0 笔；
5. 09-29 `rolling_eval`: 30D 4 笔/pf 0.96/exp -0.03%；60D 12 笔/pf 2.36/exp +1.31%；90D 18 笔/pf 0.96/exp -0.06% —— 全部 0-6 窗口口径。

**副产物 (风险)**: KIOXIA 指纹 KR 占比 61.1%，离 60% 门槛只高 1.1pp → 登记 **T-FIX-13**。

## 六、答疑：选股流程用 Rust 还是 Python？

**结论: 全程 Python。** 云端 crontab 实测只有一条轮换任务：
```
15 12 * * 2 cd /opt/xnlh && .venv/bin/python -m quant.universe.run_daily
```
`run_daily.main()` 全流程: step1 scan → step15 数据保鲜 (fail-closed) → step2 evaluate (rolling_eval) → step3 score + step35 AssetScore v2 → step4 rotate (七态机 + 写 symbols.state) → step45 bridge (写 `trading_log.pool_symbols`) → step46 breadth gate → step5 report。

Rust `xnlh-ops rotate --full --write` 已实现同源闭环但**未上 cron**；代码里留了 `--data-only` 模式 (意图就是把轮换决策交给 Rust)，cron 没用它 → 09-29 换池是 Python 亲手写的。

## 七、Rust rotate dry-run 对账 (决策层)

本地库副本执行 `xnlh-ops rotate --force` (**无 --write**，跑前备份 universe.db):
- 当前生产池 = v2 目标池，**0 项调整，收敛 ✅**；
- 门禁生效: 24H 成交额映射 434 键 + 别名补注册 +110 键 (min_volume_percentile=50)；
- 演练零写入: state_log 342 行不变、kv 不变、`trading_log.db` 被 GUARD 拦截。

**指出接管前三缺口**: ① 未收敛只 eprintln 无告警；② breadth gate 的 universe.db kv 镜像 + 周二周报没人写；③ 选股日报无对应物；另④ 实质轮换 (有进有出) 从未对过账。

## 八、三缺口补齐 + 双轨对账 + 报告 (17eab0c)

**实现** (`universe-engine/src/registry.rs` + `xnlh-ops/src/main.rs`):
1. `rotation_alert_message` —— 未收敛 Telegram 告警 (复刻 Python step4 文案与触发条件)；
2. `mirror_breadth_gate_state` (引擎侧 shadow_state → universe.db kv，**fail-closed**: FAIL/缺失不覆盖) + `breadth_gate_weekly_message` (复刻 step46 周报)；
3. `generate_daily_report` (复刻 report.py 逐字段格式，落 `daily_reports`) + `universe_report_push_message` (HTML 转义，按转义后长度收敛 <4000)；
4. `xnlh-ops rotate` 收尾统一走 `finalize_rotation` (告警 → 门禁镜像+周报 → 日报)，任一步失败不阻断轮换主体；
5. 新子命令 `xnlh-ops universe-report [--date] [--push]`。

**双轨对账 (缺口④)**: 从 state_log 逆推 09-29 轮换前状态 (池 = ARM/KORU/NBIS/SMSN/SNDK)，复制两份 universe.db，同输入分别喂 Python `evaluate_transitions(allow_rotation=True)` 与 Rust `rotate --force`：

| 维度 | Python | Rust | 一致 |
|---|---|---|---|
| 跌出 | KORU, SMSN | KORU, SMSN | ✅ |
| 进入 | KIOXIA (L=86.1), SKHX (L=77.2) | 同左 | ✅ |
| state_log 文本 | 4 条 | 逐字相同 | ✅ |
| 最终池 | ARM/KIOXIA/NBIS/SKHX/SNDK | 同左 | ✅ |
| 逐标的七态转换 | META/QCOM QUALIFIED→SHADOW | **无** | ❌ |

**新发现缺口**: Python `evaluate_transitions` 的逐标的六条判据在 Rust 一行未实现 → 登记 **T-OPS-07**，列为 cron 切换硬前置。

**门禁**: cargo test --workspace **142 passed/0 failed**；clippy `--workspace --all-targets -D warnings` **0 error** (顺带修 8 处既有 lint)；fmt 0 diff；pytest **248 passed** 基线不变；code_check **13/13 PASS**。

**文档产物**: 报告 [ROTATE_TAKEOVER_PARITY_20260929.md](ROTATE_TAKEOVER_PARITY_20260929.md) (LOG-002)、DEC-20260929-03、TASK_BOARD (T-OPS-06 转 blocked_pending_T-OPS-07 + 新登记 T-OPS-07/T-FIX-13/T-FIX-14)。

## 九、上下文维护 + git 清理 + 提交推送

- **文档**：STATUS.md 增加 2026-09-29 生产快照 (as_of 15:30Z)；TASK_BOARD 三条新工单；INDEX 登记 LOG-002 并刷新核验日期；报告页眉按 STD-001 规范修正 (doc_id/type)。
- **git 清理**：删除 28 个 `__pycache__` + 226 个 `.pyc` + 2 个 `.pytest_cache` (~4.3MB)；`git gc` 后 **.git 39M → 30M** (1627 松散对象全部入包)；**保留 5 个 dangling commit** (另一 agent 今日 20:52~21:04 的 stash/index 提交，2 周保护期内可恢复)。
- **垃圾脚本排查结论**：仓库内无垃圾脚本——`.sh` 全在 `.venv` (自忽略)；`quant/scripts/scratch/` 仅 `.gitignore` + README；`_server_migrate.py` 被 `deploy.py` 实际调用，非垃圾。
- **提交**: `17eab0c` (11 文件：6 代码 + 5 文档)，**排除 CLAUDE.md** (另一 agent WIP)，message 含三缺口/对账结论/门禁数字/未部署声明 → **已推送 GitHub** (`7d50151..17eab0c main -> main`)。
- **未删 (待用户定)**: `quant-rs/target` 8.8G (构建缓存)、`.venv` 1.6G、`data/` 339M、`backup/` 106M (云端库本地快照)。

## 十、收口核查与诚实风险评估

**只读实测 (09-29 15:xx UTC)**:
- 云端: 双服务 active；引擎 sha `1e4d8c6da487` (14:26:46 UTC 启动)；池 ARM/KIOXIA/NBIS/SKYHNIX/SNDK；**0 持仓**；最后一笔成交 09-28 06:00，累计 20 笔；capital/peak/day_start = **785.76**；kill_switch off；门禁 **ON** (B_now 48.57%, 7 日 -20pp, 当日新触发)；K 线新鲜到 09-29 15:00 (108 标的)；`last_rotation_date` 2026-09-29；`state_log` 仍止于 13:36:05。
- 本地: HEAD `17eab0c` 与 origin 同步；工作树仅 CLAUDE.md；门禁 13/13。

**诚实结论 (不是"没问题")**:
1. **新引擎 + 新池零真实成交验证** —— volume-gate/日股修复/KIOXIA 首进池全过了单测与 dry-run，但门禁今天才 ON，最后一笔成交是 09-28；门禁一开，第一笔就是实盘考试，考的还是 30 天仅 4 笔样本的 KIOXIA；
2. **T-FIX-14 未定位** —— 9 条转换只打印不落库，账本不能全信；
3. **T-FIX-13** —— 日股信号窗挂在指纹上 (61.1% vs 60%)，跌穿即静默翻美盘窗；
4. **T-OPS-07 未做** —— Rust 接管差半条腿，"随时可切"不成立；
5. 定时项: breadth "门禁只保一次" 约 10-06 需人工重判；`17eab0c` 三件套未部署 (当前正好，但别切 cron)。

**当前最稳形态**: Python 选股 + Rust 执行 + 门禁 ON + 0 持仓 —— 稳是因为门禁关着，不是因为系统没病。

---

## 交付物清单

| 类型 | 交付物 |
|---|---|
| 提交 | `78f3015` (volume-gate) / `7d50151` (日股 T-42) / `17eab0c` (三件套+对账+文档)，全部已推送 GitHub |
| 报告 | [ROTATE_TAKEOVER_PARITY_20260929.md](ROTATE_TAKEOVER_PARITY_20260929.md) (LOG-002) |
| 决策 | DEC-20260929-01 / 02 / 03 |
| 任务 | T-FIX-12 done / T-42 done / T-OPS-06 blocked_pending_T-OPS-07 / T-OPS-07 open / T-FIX-13 open / T-FIX-14 open |
| 状态 | STATUS.md 2026-09-29 快照 (STA-001) |
| 测试 | Python 248 passed；Rust workspace 142 passed；clippy/fmt/code_check 全绿 |
| 生产动作 | 2 次二进制部署 (sha 1e4d8c6d 在役，留底 .bak-6ea8eeaa) + 2 次云端换池 (最终 5 标的) —— 均获逐次批准 |
