---
doc_id: PLAN-RUST-CONV-001
title: XNLH Rust 生产工程收敛 — 详细执行计划 (交接版)
type: log
status: deprecated
owner: quant-team
created_utc: 2026-09-17T12:00:00Z
updated_utc: 2026-09-20T15:10:00Z
supersedes: null
related:
  - CLAUDE.md
  - quant/docs/TASK_BOARD.md
  - quant/docs/STATUS.md
  - quant/docs/DECISIONS.md
---

# XNLH Rust 生产工程收敛 — 详细执行计划 (交接版)

> **Replaced by**: 本计划**已执行完成**（2026-09-18 全量收敛：生产实盘 100% 单二进制 `xnlh-real`，
> 运维工具链 100% `xnlh-ops`，见 CLAUDE.md V26.4.24 与 `quant/docs/DECISIONS.md` [DEC-20260916-01]）。
> 保留本文作为执行底稿与深坑清单参考，**不得再作为现行任务依据**；现行契约见
> `quant/docs/RUST_ENGINE_CONTRACT.md`（RUST-CONTRACT-001），现行状态见 `quant/docs/STATUS.md`。

> **本文档是自包含的执行规格**：所有权威契约（文件/行号/语义）、实现要点、验收命令、深坑清单均已固化，执行者无需重新调研。
> 编制依据：2026-09-17 全量代码勘察 + P1-1 实战验收（含三个计划外深坑的实证修复）。

---

## 零、执行者须知（铁律，每个任务卡都默认适用）

1. **环境**：一切命令走 WSL：`wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "<cmd>"`；cargo 在 `/mnt/d/XNLH/quant-rs` 下执行。
2. **先本地后云端**：本地对账 100% → 云端影子 → 切换；部署用 `python quant/scripts/deploy.py` / `deploy_rust_binary.py`，放行条件 = 云端体检 13/13。
3. **零中断**：切换避开 14:00–16:00 UTC 入场窗；周二切换须在 12:30 UTC 守卫动作前完成或顺延一周。
4. **影子纪律**：影子期 Rust 任务**禁写 `breadth_gate_state` 主键**（与 Python `--write` 双写竞态）——只读跑或写 `_shadow` 后缀键，日志比对。
5. **cron 同步**：任何 cron 变更必须**同批修改 `quant/scripts/deploy.py` 的装配段**（L146–167 附近），否则下次部署把 Python 任务装回去。
6. **完成一项清理一项**：不留临时脚本/兼容层；临时诊断文件用完即删。
7. **验收门未过不得进入下一任务**；每完成一张任务卡在 TASK_BOARD.md 记录。
8. **Rust 代码纪律**（沿 universe-engine lib.rs 既有约定）：全程 UTC；SQL 参数绑定；错误显式建模（禁裸 unwrap）；新代码复用 `bins/xnlh-ops/src/main.rs` 的 `detect_data_dir()`，**严禁自拼数据路径**。

---

## 一、当前状态快照（2026-09-17）

### 已完成：P1-1 breadth.rs 逐比特同源硬化 ✅

- **交付物**：`quant-rs/bins/xnlh-ops/src/breadth.rs`（全周期双通道状态机 + 10 个单测）、`main.rs`（旗标 `--date/--write/--refresh/--exclude-low-vol/--include-crypto/--no-align-universe/--history/--json/--dump-series/--hl-meta/--db-alpha/--db-trading`）。
- **验收结果**：单测 10/10；本地真实库全序列 **85/85 天零偏差**（B/n_elig/7日高点三序列）；两个金标准周期（2026-08 病态周期、2026-09-10 断崖周期）逐字段一致；`judge()` payload JSON 逐键 100% PASS；当日判定一致（B=32% / ON / 跌破 09-15）。
- **Git 状态**：`quant-rs/bins/xnlh-ops/` 为全新未跟踪目录 + `Cargo.toml`/`Cargo.lock` 已改，**未提交** → 执行者第一件事：复核 + 提交（作为 P1-1 收口）。
- **注意**：`--refresh` 目前是显式 WARN 占位（不静默空转），P1-2 实装后替换。

### 云端 crontab 实态（4 条 Python，见 deploy.py L146–167）

| cron | 任务 | 接管归属 |
|---|---|---|
| `0 12 * * 2` | `run_daily`（选股管线） | Phase 2 |
| `30 12 * * 2` | `_server_rotation_guard.py`（握手守卫+条件重启） | Phase 2 |
| `15 12 * * *` | `check_breadth.py --refresh --write` | Phase 1（P1-5 切换） |
| `*/5 * * * *` | `heartbeat_real.py` | Phase 1（P1-5 切换） |

---

## 二、Phase 1 剩余任务卡

### P1-2 refresh.rs 真实增量拉新 `[NEW] bins/xnlh-ops/src/refresh.rs` `[MODIFY] main.rs`

**目标**：`xnlh-ops breadth --refresh` 真实拉新全宇宙 1H K 线（替换现在的 WARN 占位），语义与 Python `refresh_alpha_os` 完全同源。

**权威契约**（`quant/universe/data_refresh.py` L361–490，已逐行勘察）：

1. **宇宙**：`SELECT DISTINCT symbol FROM ohlcv_1h ORDER BY symbol`（库内既有标的），再做**在市白名单过滤**：
   - tradifi 集合 = hl_meta.json 中 `category=='hip2_stock' OR key.startswith('XYZ-')` 且 `is_delisted==false` 的 **meta 键**（形如 `XYZ-AAPL`；当前快照 119 只，**禁止硬编码数字**）；
   - 单标的判定：`s ∈ tradifi` ∨ `clean(s去USDT) ∈ tradifi` ∨ `clean+'USDT' ∈ tradifi` ∨ `to_hl_symbol(clean) ∈ tradifi`；
   - `to_hl_symbol` 需要别名映射：`SAMSUNG→XYZ-SMSN`、`SKHYNIX→XYZ-SKHX`（KNOWN_CROSS_ALIASES）+ hl_meta 的 name/clean/api_name 别名表，否则 `XYZ-'+clean` 兜底；
   - **边界行为**：tradifi 获取失败（文件缺失/解析失败）→ **不过滤、全刷库内标的**（Python 原样行为）；过滤后为空 → **整轮跳过**（fail-safe，绝不回退全宇宙）；空库首建 → 用 tradifi 清单 fail-closed。
2. **拉取窗口**：恒为 `[now-200h, now]`（Python `_fetch_page` 实际忽略 start 参数，FeedWatcher 恒 `hours=200`；分页对 1h 是空转——200 根 < BATCH 1500，单页即止）。
3. **写入过滤**：forming bar 剔除（`ot + 3_600_000 > now_ms`）；有界补窗下限（`ot < last_ms - 200h` 剔除，`last_ms` = 该标的 `MAX(ts)` 毫秒值）。
4. **写库**：`INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume)`，ts TEXT `'%Y-%m-%d %H:%M:%S'`（UTC），表主键 `(ts, symbol)`；**逐标的一个事务** commit；失败 rollback + 记入 failed 列表；逐标的 sleep 250ms（串行，104 标的 ≈1–2 分钟，限频安全：candleSnapshot weight=2，1200 weight/min）。
5. **计数**：`total_new` 只计**真正新增**（新行 ts 集合 − 库内该标的 [min,max] 区间已有 ts 集合）；INSERT OR REPLACE 仍写入全部新行（含窗口内旧行更新=有界补洞）。
6. **返回**：`(total_new, failed)`。

**Rust 实现要点**（关键调研结论，执行者必读）：

- **不要用 `HlClient::new`**——它要求钱包私钥（LocalWallet），只读拉数不背这个依赖。**用 `bins/hl-sync/src/main.rs` 的直连模板**（L367–420 `fetch_candles_range`）：
  - `POST https://api.hyperliquid.xyz/info`，body `{"type":"candleSnapshot","req":{"coin":"<api_coin>","interval":"1h","start_time":<ms>,"end_time":<ms>}}`；
  - 429 → 指数退避 `500ms * 2^retries`，max 3 次；网络错误 → `300ms * retries`；
  - 响应数组元素字段：`t: i64`（开盘毫秒）、`o/c/h/l/v: String`（parse f64）。
- **API coin 映射**：复用 `hl_client::client::resolve_hl_api_coin`（pub，SAMSUNG/SMSN/XYZ-SMSN→`xyz:SMSN` 等；candleSnapshot 的 coin **只认 API 原生名**，内部名返回 null/500）。或直接用 hl_meta.json 的 `api_name` 字段（hl-sync `load_meta_map` 的做法，顺带天然过滤退市）。
- **落库模板**：参照 `bins/xnlh-real/src/db.rs` `save_candles_to_alpha_os`（L348+，含 CREATE TABLE IF NOT EXISTS + ts 格式化）。
- **main.rs 接线**：`--refresh` 时在判定前调用 refresh，打印 `[REFRESH] alpha_os 新增 N 根 K 线, 失败标的: M`（对齐 Python 输出）。

**验收**：
1. `cargo test -p xnlh-ops`——为 refresh 写单测：注入式 fetch（函数指针/trait 注入，对齐 Python `fetch_page` 注入路径）+ in-memory DB，覆盖：forming 剔除 / 200h 下界 / 真新增计数 / 白名单过滤空集跳过 / 失败回滚。
2. **双端对账**（关键门）：复制 `data/alpha_os.db` → tmpA，跑 Rust refresh 记新增数；重新复制 → tmpB，跑 `refresh_alpha_os(db_path=tmpB)`；**两数一致 + 两库 `SELECT symbol,ts,open,high,low,close,volume FROM ohlcv_1h ORDER BY 1,2` 全量 EXCEPT 为空**。
3. 本地真实跑一次 `xnlh-ops breadth --refresh --write`（本地库，写本地 trading_log.db，无风险）全链路通过。

---

### P1-3 heartbeat.rs 生产级心跳 `[NEW] bins/xnlh-ops/src/heartbeat.rs`

**权威契约**（`quant/scripts/heartbeat_real.py`，全文已审计）：

1. **双信号判定**（任一过期即故障）：
   - alpha_os.db：池内**每个标的**最新 1H bar 距今 ≤ 90 分钟；
   - trading_log.db：**equity 表**（⚠️ 不是 balance_history！）`MAX(ts)` 距今 ≤ 10 分钟。
2. **池解析三级回退**：trading_log.db `pool_symbols` 表（config JSON 的 `active` 字段过滤）→ universe.db `symbols WHERE state='PRODUCTION'`（`base_asset` 列）→ 代码默认 `['SNDK','SPCX']`；带来源标签。
3. **状态文件**：data 目录 `real_heartbeat_state.json`：`{fail_count, last_alert, last_ok, last_daily_ping}`——**持久化在 data 目录，不用 /tmp**（重启丢状态 → 重复报平安/丢冷却）。
4. **告警**：连续 ≥3 次失败 → Telegram（含故障清单 + 连续次数 + 疑似宕机分钟数 = now−last_ok）；**冷却 900s**；成功则 fail_count 清零。
5. **报平安（告警通道死开关）**：每个 UTC 日**首次成功检查**发一条（`last_daily_ping != today` → 发送成功才记录；失败不记、下轮重试）。
6. **.env 自加载**：`/opt/xnlh/.env` 或项目根 `.env`，手动 KEY=VALUE 解析，已存在的环境变量不覆盖；需要 `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID`。
7. **Telegram 发送**：`POST https://api.telegram.org/bot{token}/sendMessage`，JSON `{chat_id, text, parse_mode:"HTML"}`，timeout 10s。Rust 侧可复用 `bins/xnlh-real/src/alert.rs` 的 `TelegramAlert::from_env()`（注意：alert.rs 只有发送，**冷却/计数/报平安逻辑需自实现**）。
8. CLI：`xnlh-ops heartbeat [--fail-threshold 3] [--data-dir]`；输出对齐 Python（监控池来源标签、逐信号 PASS/FAIL）。

**验收**：单测（3 次触发 / 冷却 / 报平安去重 / 池解析回退，用 in-memory DB + 注入 now）；本地对本地库实测输出；云端双轨 ≥7 天（Python 主跑、Rust 影子日志比对）。

---

### P1-4 reconcile 增强 `[MODIFY] main.rs`

1. 保留现有 trades 表打印汇总。
2. 新增持仓核对：trading_log.db `shadow_positions`（quantity>0）vs HL 链上持仓；新增挂单核对（open orders）。
3. 残仓/非零持仓不一致 → 输出 `[ALERT]` 标识行。
4. **链上查询实现**：HL 持仓/挂单走 `POST /info` `{"type":"clearingHouseState","user":"<0x地址>"}`（只读、无需签名）——同样**不要用 HlClient::new**；地址从 env（参考 xnlh-real config.rs 的 env 读取）或 universe/配置获取。
5. **明确边界**：本工具是运维状态核对，**不替代 R02 实盘vs回测孪生对账门禁**（那是 P3-3）。

**验收**：本地对本地 trading_log.db 实测；残仓场景手工构造验证 ALERT 行。

---

### P1-5 verify_ops_parity.py + 云端影子 + cron 切换 `[NEW] quant/scripts/verify_ops_parity.py`

**脚本内容**（把 P1-1/P1-2 验收中已验证过的对账逻辑固化）：
1. breadth：`check_breadth.load_breadth()` vs `xnlh-ops breadth --dump-series`（B/n_elig/ref 三序列 + 天数集合，NaN≡NA）；`--history` 周期列表；`--json` payload 逐键。判定：0 偏差。
2. refresh：P1-2 验收 2 的双库复制对比固化为子命令。
3. heartbeat：输出比对。
4. 退出码非零 = 有偏差（供 cron/CI 使用）。

**云端影子 SOP**：
1. `deploy_rust_binary.py` 上传 release 二进制（MD5 校验）。
2. crontab 新增影子行（如 `17 12 * * * cd /opt/xnlh && XNLH_DATA_DIR=/opt/xnlh/data ./<xnlh-ops路径> breadth >> .../breadth_shadow.log 2>&1`——**不带 --write**）。
3. ≥7 天日志与 Python 输出零偏差 → 执行切换。

**切换 SOP**（一次一批，先 breadth 后 heartbeat，间隔 ≥3 天观察）：
1. crontab：`15 12 * * *` 行 Python → `cd /opt/xnlh && XNLH_DATA_DIR=/opt/xnlh/data <xnlh-ops> breadth --refresh --write >> /opt/xnlh/data/logs/breadth.log 2>&1`；`*/5` 行同理换 `heartbeat`。
2. **同批修改 deploy.py**：`CRON_BREADTH_DAILY` / `CRON_HEARTBEAT` 常量 + `_cron_update_sh` 过滤模式。
3. 回滚通道：crontab 注释模板保留 Python 原行（一键恢复）。
4. 切换后连续 3 天人工核对 shadow_state 写入与引擎读取正常（引擎 gate.rs 消费 `state` 字段，Err→fail-closed，见 engine.rs L262–274）。

---

### P1-6 体检扩展 `[MODIFY] code_check.py / healthcheck.py`

新增检查项：xnlh-ops 二进制存在性、本地/云端 MD5 一致、（切换后）cron 影子/主任务运行痕迹（日志 mtime）。保持 code_check 9/9 → 10/10、healthcheck 13/13 → 14/14 的全绿基线。

---

## 三、Phase 2 任务卡（选股管线移植，真实移植面）

> 移植面勘定结论：现有 `universe-engine` 是**另一套口径**（流动性/动量/ER 打分，工单 2.1），与生产 AssetScore v2 **零交集**；`rolling-cli` 无子命令（平面参数）。Phase 2 是完整移植，不是"扩展 CLI"。

### P2-1 评估底座 `[MODIFY] crates/universe-engine`

- **Step1 Scanner**（run_daily.py L39–103）：读 `quant/data/hl_meta.json`，过滤 hip2_stock/XYZ-，`upsert` universe.db `symbols` 表（**保留既有 state/state_since**）。
- **Step2/3 滚动评估**：Python 侧 rolling_engine.py（L100–120 实例化 SLTPEngine）→ Rust 替换为已有 `sltp-engine` + `portfolio-engine::rolling`（rolling-cli 已有 `run_rolling_backtest_with_strategy`，直接复用）。
- **context_features 回填**（context_features.py L27–64）：表字段 `prev_day_ret/ema_dist/vol_surge/atr_pct/trend_strength/er_24`。

### P2-2 打分体系 `[NEW] universe-engine/src/{asset_score_v2.rs, quality_scorer.rs}`

- **asset_score_v2.py**（权威，禁止按想象实现）：
  - Layer1 LongTerm（L65–178）：从 `asset_scores`+`rolling_eval` 取全历史 `expectancy_30d/pf_30d/win_rate/stability/sample_size/mdd`，横截面 percentile rank 加权 → `L_score`（0–100）。**percentile 公式（L46–62）：`rank = (n_below - 1)/(n - 1) * 100`**。
  - Layer2 Recent Health（L181–273）：最近 30D `expectancy/pf/趋势斜率/流动性百分位` → PASS/FAIL 过滤（不排名只淘汰）。
  - Layer3 ATR 链式重排（L276–458）：`context_features.atr_pct` 百分位，L_score 取 Top30 同档内按 ATR 重排；No-Trade/滞后换血。
- **quality_scorer.py**：Q=6 因子加权（rolling_eval 30/60/90D 指标，L324–442）+ quality_trend（asset_scores 历史线性回归斜率，L145–182）+ lifecycle（7 状态）+ confidence + final_score。

### P2-3 registry.rs `[NEW] universe-engine/src/registry.rs`

- **七态状态机**（registry.py L56–187）：`UNSEEN→QUALIFIED→SHADOW→PRODUCTION→DECAY→QUARANTINE→QUALIFIED`，含各阶段门槛、连续确认次数、`no_major_decay`、`exit_score_floor`。
- **T-59 收敛**（L214–270）：`compute_asset_scores(pool_size=50)` 生成目标池，**剔除 QUARANTINE/DECAY**；生产池跌出者降 SHADOW，目标池内者晋升 PRODUCTION。
- `evaluate_transitions(allow_rotation=due)`（L273–355）。
- universe.db 表（db.py L28–125）：`symbols/rolling_eval/asset_scores/state_log/daily_reports/kv`。
- **盖章**：收敛成功才写 `kv.last_rotation_date`；不收敛 → Telegram 告警（不盖章、引擎按旧池安全运行）。

### P2-4 pool_bridge + rotation_guard `[NEW] universe-engine/src/pool_bridge.rs, bins/xnlh-ops/src/rotation_guard.rs`

- pool_bridge（run_daily.py L246–304）：取 `symbols WHERE state='PRODUCTION'` → 调 `trading.pool_bridge.sync_pool(persist=True)` → 原子写 trading_log.db `pool_symbols`（config JSON 含 `active/weight`）。
- **`last_bridge_ok` 写 universe.db `kv` 表**（run_daily.py L494；⚠️ 不是 trading_log.db）。
- rotation_guard（`_server_rotation_guard.py`，MARKER_KEY='last_bridge_ok'）：查当日 kv 标记 → `sudo systemctl restart xnlh-real`；否则拒绝重启 + Telegram 告警。
- 引擎侧契约：xnlh-real 启动从 trading_log.db `pool_symbols` 装载（pool.rs；空池 fail-closed，除非 `XNLH_ALLOW_DEFAULT_POOL=1`）。

### P2-5 rolling-cli rotate 子命令 `[MODIFY] bins/rolling-cli`

`rotate --due-check`：一键 Step1→评估→打分→状态机→盖章→桥接。

### P2-6 verify_universe_parity.py + 双轨 `[NEW] quant/scripts/verify_universe_parity.py`

- 本地：Rust `rotate --dry-run` vs Python `run_daily --eval-only` 同库全链路对账：symbols 表终态、asset_scores、目标池、pool_symbols 逐字段。
- **金标准**：T-59 事件重放（2026-09-15 force-rotate：MRVL 降 DECAY 剔除、ORCL 补位、last_rotation_date 09-08→09-15）。
- 云端：Python 主跑 + Rust dry-run 影子 ≥2 周（覆盖 ≥1 次周二管线）+ 安全窗 1 次 force-rotate 演练。

### P2-7 cron 切换

周二 12:00 `run_daily` → Rust rotate；12:30 rotation_guard → Rust。同 P1-5 SOP（deploy.py 装配段同步 + 回滚行）。

---

## 四、Phase 3 任务卡

### P3-1 backtest-cli 参数收口 `[MODIFY] bins/backtest-cli/src/main.rs`

- `take_profit` 默认 0.15 是**漂移**（权威 presets.py L24 = 0.08）。修法：CLI 默认值**引用内置 BREAKOUT_V20 常量**（在 Rust 侧建 presets 模块作为单一事实源），不手写数字；其余参数同理核对（be 0.015/be_buffer 0.002/trailing 0.015/fixed 0.03/max_hold 3 已对齐）。
- 新增 `--days` 窗口截断。

### P3-2 官方基准同源复核

- 验收目标用**当前口径**：门禁关 **+17.63%** / 门禁开 **+23.05%**（09-15 双引擎验证；`+9.07%` 已作废——STATUS.md L76）；HL 基线 +20.09%（纯 Mode B）逐笔对齐。
- 命令：`python quant/scripts/backtest_perf_snapshot.py`、`cargo run -p backtest-cli`、`compare_rolling_rust_py.py`。

### P3-3 R02 孪生对账门禁迁移 `[NEW] xnlh-ops reconcile-live`

Rust backtest-cli 窗口重放 vs trading_log.db 实盘逐笔对账（对齐 compare_trades.py 的匹配语义：trade_id 唯一性、方向归一、±120s 入场窗、±2% 价格容差），替代其对 Python SLTPEngine 的依赖，R02 硬门禁不断档。

### P3-4 Python 生产代码归档

- 清单：`quant/run_real.py`、`quant/trading/engine.py`（及实盘专用模块）、`quant/backtest/engine.py`。
- **前置**：其消费方先迁移完（rolling_backtest.py / rolling_engine.py / backtest_hl_baseline.py / compare_rust_py.py / compare_trades.py——均依赖 SLTPEngine，P2-6 与 P3-3 完成后处理）。
- 方式：git 移出工作树封存（项目铁律：不留 @deprecated 僵尸），DECISIONS.md 补录。

### P3-5 测试处置

quant/tests（241 passed）：直接实例化 SLTPEngine/Python engine 的用例迁 cargo test 或删除；pytest 保留研究/对账类。

### P3-6 文档收口

CLAUDE.md / AGENTS.md / SYSTEM_MANUAL.md / STATUS.md 更新：Rust 单引擎铁律、标准命令表、新基线数字、DEC 台账补录（含 P1-1 的三项深挖修复）。

---

## 五、Phase 4 任务卡

### P4-1 逐目录终态归属验收

| 目录 | 终态 |
|---|---|
| quant-rs/ | Rust 生产主干 |
| quant/research/、quant/dashboard/ | Python 保留（面板 PRAGMA query_only 已确认） |
| quant/scripts/ 验证/部署工具、quant/hl/、quant/config/、quant/data/ | **"Python 验证与部署带"显式豁免层** |
| quant/trading/、quant/universe/、quant/backtest/、quant/run_real.py | Phase 2/3 完成后归档 |
| options*/、dca/ | 已封存不动 |

### P4-2 豁免层固化

CLAUDE.md 写入豁免层声明；复评 compare_*/code_check/healthcheck 是否长期 Python 或后续迁 Rust（独立立项，不阻塞本计划）。

---

## 六、深坑清单（执行者必读，全部实证）

1. **DB 选址**：`config.paths` 顺序 = `XNLH_DATA_DIR` > 根级 `data/` > `quant/data/`（T-69：quant/data 是部署残副本）。xnlh-ops `detect_data_dir()` 已按此实现——新代码一律复用，严禁自拼路径或把 quant/data 排前。
2. **pandas 浮点补偿求和**：`rolling.mean/std` 内核用补偿求和；朴素求和在 `px == ma20` 精确相等日翻转 above 判定（2026-07-01 EWT 实证：朴素 ...72 / pandas ...70 / px ...71）。Rust 用 `breadth.rs` 已实现的 `neumaier_sum`，**任何窗口求和一律复用**。
3. **恢复通道 1 首日 prev**：seg 首日的前值 = b0（跌破日）当日 B，不是 0.0。
4. **hl_meta.json**：`symbols` 为 dict；记录**无 is_hip2 键**（默认 `name 以 XYZ- 开头 ∨ dex != 'main'`）；HIP-2 共 119 只**含退市**（Python 不过滤退市）；本地路径 `quant/data/hl_meta.json`，云端 `/opt/xnlh/quant/data/hl_meta.json`（cron `cd /opt/xnlh` 下 CWD 相对路径可用）。
5. **alpha_os.db**：`ohlcv_1h(ts TEXT, symbol TEXT, open, high, low, close, volume, PRIMARY KEY(ts, symbol))`，ts `'%Y-%m-%d %H:%M:%S'` UTC。
6. **HlClient::new 需要钱包**——只读 HTTP（candleSnapshot/clearingHouseState）用 hl-sync 式直连模板。
7. **candleSnapshot coin 只认 API 原生名**（`xyz:SMSN`）；内部名（XYZ-SMSN/SAMSUNG）返回 null/500。映射用 `resolve_hl_api_coin` 或 hl_meta 的 api_name。
8. **heartbeat 检查 equity 表**（不是 balance_history）；状态文件持久化 data 目录（不是 /tmp）。
9. **last_bridge_ok 在 universe.db kv 表**（不是 trading_log.db）。
10. **引擎消费契约**：xnlh-real gate.rs 只读 `state` 字段（ON→Closed），解析失败→fail-closed（engine.rs L262–274）；payload 其余字段给面板/运维。
11. **影子期禁写 `breadth_gate_state` 主键**。
12. **切换避开 14:00–16:00 UTC 入场窗**；周二切换赶不上 12:30 守卫就顺延一周。
13. **deploy.py cron 装配器**（L146–167 + `_cron_update_sh`）必须与任何 cron 变更同批修改。
14. **refresh 的宇宙口径**：门禁计算用 HIP-2 动态对齐域；`refresh_alpha_os` 用"库内既有标的 + 在市白名单"——两者不同，勿混用。

---

## 七、验证命令全集（WSL）

```bash
# 单测/构建
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH/quant-rs bash -l -c "cargo test -p xnlh-ops && cargo build --release -p xnlh-ops"

# 面包度双端对账（P1-5 固化后）
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/verify_ops_parity.py"

# 三子命令实测
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "./quant-rs/target/release/xnlh-ops breadth --history"
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "./quant-rs/target/release/xnlh-ops heartbeat"
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "./quant-rs/target/release/xnlh-ops reconcile"

# 全系统门禁
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/code_check.py && python quant/scripts/healthcheck.py --quick"
```

---

## 八、里程碑 DoD

- **Phase 1 完成** = breadth/heartbeat 两条 cron 由 Rust 承接，影子期零偏差，回滚通道就绪，code_check/healthcheck 新增项全绿。
- **Phase 2 完成** = 周二两条 cron 由 Rust 承接，T-59 重放一致，一次真实轮换成功盖章（last_rotation_date 正确更新 + 引擎重启装载新池）。
- **Phase 3 完成** = 全项目基准回测只认 Rust，Python 生产撮合代码出树，R02 门禁由 Rust 承载。
- **Phase 4 完成** = 归属表逐目录验收通过，豁免层写入 CLAUDE.md。
