---
doc_id: CON-001
title: XNLH 平台全局宪法与架构总则
type: constitution
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-09-15T11:35:00Z
supersedes: null
related:
  - AGENTS.md
  - quant/docs/STATUS.md
---

# XNLH — 模块化多资产量化交易与投研平台 (Quantitative Trading Platform)

> V26.5.1 | 2026-09-21 | 工程治理收口 (承接 09-20 夜): **观测补齐** (`xnlh-ops signals`: 信号频次/日桶去重/方向分布/静默与单边检测, 每日 21:10 UTC 推送; 口径 = 仅 `status='EXECUTED'` 信号, 与 trades 逐笔吻合) + **部署护栏** (`deploy_rust_binary` 脏树拒绝 + 部署前强制重建) + **文档治理** (`quant/docs` 20→14 份: 类型归一 STD-001 九类 + 合并后即删并登记去向) + **两侧脚本清理** (本地 39→34、云端陈旧副本 13 件与垃圾清零; deploy 清单校验 80 文件无 MISSING); 实盘引擎全程零重启, 官方体检 **14/14 PASS**
> V26.4.24 | 2026-09-18 | 生产架构全面收敛至纯 Rust 单引擎 (PLAN-RUST-CONV-001): 线上实盘交易引擎 (`xnlh-real`, 常驻内存 20.2MB, WS 毫秒级风控) 与全套定时运维工具 (`xnlh-ops`: `breadth`, `refresh`, `heartbeat`, `reconcile`, `rotate`) 全面接管云端生产服务与 crontab，彻底拔除旧 Python 实盘依赖；Python 划定清晰豁免层（`dashboard` 只读面板、`research` 因子投研、`scripts` 同源对账与部署辅助），历史代码与测试基准由 `archive/README.md` (ARCHIVE-001) 统一声明；双端同源门禁 10/10 PASS，全系统体检 14/14 PASS — 见 **DEC-20260917-01/02** 与 **ARCHIVE-001**
> V26.4.23 | 2026-09-16 | 实盘双轨事件驱动与 HIP-2 创新区穿透重构 (T-74): 废除 45 秒高时延粗暴轮询，重构为 **2 秒极速出场风控**（盘口实时扫止损/Plan C 保本/跟踪/止盈/EOD 直接发 IOC）+ **UTC 整点精准唤醒**（每小时 XX:00:01 拉取池内 5 标的闭合 1H K 线写入 `alpha_os.db` + 执行面包度门禁与 Donchian 突破评估）；彻底打通 HIP-2 创新区多 DEX 寻址与 API 别名转换（`resolve_hl_api_coin`、自动合流 `xyz` DEX meta、builder 标的杠杆降级）；加入 closed bar 防 forming 泄漏机制；内存占用由 130MB 骤降至 5.8MB，逐笔同源对账 0 discrepancies — 见 **DEC-20260916-02**
> V26.4.22 | 2026-09-15 | 门禁失明修复 (T-68/T-69): **发现门禁数据源解析错位** —— `check_breadth._find_db()` 硬编码候选把 `quant/data/alpha_os.db`（部署推上云端的 8 标的残缺副本）排在真库之前 → `judge()` 恒 FAIL、镜像不更新、**门禁自 09-12 起对命令行核查失明**（写入路径 step46 用不同解析故引擎侧一直正确）。修法: `_find_db()` 复用 `config.paths.DB_ALPHA_OS` 单一事实源。**同日修复恢复判定双通道**（T-68）: 旧"首次跌破 30%→首升→次日恢复"在 2026-08 周期病态提前放行（08-30 恢复后立即遭遇 21.6%/21.2% 暴跌），改为深度通道(自最低点回升 ≥10pp+连续 2 日) OR 不再急坠通道(回撤修复+连续 3 日)，与触发条件对称；离线量化「OFF 期深跌日」**3 天→0 天**、历史回测 +23.05% 逐位不变。**实测**: 门禁修复后首次可判 —— B=32.35%、7 日回撤 −29.2pp、市场真实暴跌中、ON 为正确防护 — 见 **DEC-20260915-06/07**
> V26.4.21 | 2026-09-15 | 流水线提速 (T-66): 复盘当日「太慢」投诉并逐条实测定位两个**真瓶颈**（此前 `07a2227` 只治症状）: ① 选股拉新**串行逐个 + 每标的 commit + 每标的 sleep + `fetch_candles` 每标的重解析 DNS**，且无响应标的吃满 `timeout×3` 并**阻塞全队列** → 改 6 线程并发 + 单事务落库 + DNS 缓存 (`_resolve_host_cached`) + timeout 12s→8s；② 部署链路残留**币安时代僵尸步骤** `master_fetch.py`（100% 指向 `fapi.binance.com` 并写已冻结的 `binance_tradifi.db`）→ 删除。**实测**: 云端拉新 **5~10 分钟 → 9.0 秒**、本地 28.8s、增量部署全流程 49.4s、体检 13/13 — 见 **DEC-20260915-05**
> V26.4.20 | 2026-09-15 | 双引擎同源彻底闭环 (T-63 + T-65): ① 定位并修复滚动回测**四层数据源/参数错配**(快照未注入 → Rust 重放 Sep 7 币安遗留文件 / 两侧 K 线库不同 / 符号命名 `XYZ-SMSN` vs `SAMSUNG` 缺 resolver 归一 / Rust 满池要求与 Python 口径不符); ② 建成**逐 bar 三层对账能力** `compare_equity_curves.py`(信号 / 止损价 / 权益曲线), Rust `backtest-cli` 新增 `--equity-out` 导出(原实现把 eq 丢弃为 `_eq`, 逐 bar 层从未被对账过); ③ **发现 Rust 孪生缺失整个「三段式保本止损」** (`EngineConfig` 无 be 字段, 全库 grep `breakeven` 零匹配), 已逐行移植并补齐 CLI/rolling 配置; ④ 对账工具参数漂移收口(`backtest-cli` 的 pos_size 0.20→1.0 / slippage 0.0001→0.0003 / funding 0→0.0001, 工具 cfg 改为直接取 `presets.BREAKOUT_V20` 严禁内联) — 见 **DEC-20260915-04**。**闭环**: rolling 双步 100% PASS(`+17.63% vs +17.63%`)、5 标的逐 bar 三序列**零偏差**、`code_check` 9/9
> V26.4.19 | 2026-09-15 | 因子命名体系收敛 (T-57): `dual_mode` 全链符号更名 breakout 体系 (函数 `build_breakout_opening_signal` / 常量 `BREAKOUT_V20` / 类 `BreakoutFactor` / 模块 `factors/breakout.py`, **42 文件**), 字符串 ID `dual_mode_1h` 按数据契约保留不动 (三重身份: 注册名 + DB 主键 + alpha_name, 见 DEC-20260915-03) + T-25 跨 DEX equity 口径实测闭环 (9 DEX accountValue 全为 0 → 现货 USDC 兜底即官方口径, 逐位吻合, 无需修码)
> V26.4.18 | 2026-09-15 | Mode A 插针洗盘正式退役 (纯 Mode B; 此前代码实为无条件启用、与文档长期宣称的"已停用"不符, 属实质性策略口径变更) + Rust 孪生引擎同步 `enable_sweep` 恢复物理同源 (1103 处逐笔分叉 → 0) + `RUST_PARITY` 升格为第 9 道门禁 (封堵"8/8 全绿下同源破裂潜伏"盲区) + 生产池收敛死锁修复 (目标池剔除隔离标的, 解"永不盖章 + 池缺员") + 参数指纹补 `_sw` 槽位、`param_audit` 扩至 28 项
> V26.4.17 | 2026-09-13 | 全仓生产代码七轮逐行审计闭环 (2.1万行, T-38~T-52 清账收敛至 09-19 T-16 批次, 零 P0/P1 残留, 实盘完全冻结待周一首战) + 高频市场数据采集器 (xnlh-market-collector) 云端改造上线 (20 活跃标的 1Hz L2 深度, 14天 TTL, 本地 sync_market_data.py 分钟级 SQLite 聚合)
> V26.4.16 | 2026-09-12 | Hyperliquid L1 主网正式割接上线 (Trade #0 纯净起步, 统一账户结算) + 选股管线 100% HL 原生化 (彻底拔除币安外部依赖, 采用 FeedWatcher + candleSnapshot 直连 102 标的与 VIP0 费率, 轮换节拍归位 2026-09-08/2026-09-22)
> V26.4.15 | 2026-09-09 | 独立量化研发沙盒规范与 Factor Lab (IC/IR/分层单调性/四道硬门禁) 交付 + 项目文档全量解耦治理 (确立平台级定位，肃清静态文档瞬态账本数据，建立模块化独立文档规范)
> V26.4.14 | 2026-09-09 | 修复并发持仓上限配置注入断链缺陷 (commit 327751e: `RiskController` 动态加载 `risk_params['max_positions']` 并同步 `portfolio_manager`，单测与云端部署闭环 13/13 PASS)
> V26.5.0 | 2026-09-19 | 失效模式审计闭环 (孤儿止损单根治 / 止损 2% 滑点缓冲 / 面板 4 张死表改读引擎真源 / 部署脚本失真修复) + 系统自愈体系 (doctor 每小时体检 · fills 每日对账 · report 每日报告，均接 Telegram 告警) + fail-closed 持仓视图降级时拒绝开仓 + 事件日志 5 节点与信号决策快照 + 幽灵持仓根治 (引擎空仓也写快照 / 平仓瞬间补写 / 新增 idx_ps_ts 索引, 平仓 1 秒内反映空仓, 不再依赖 5 分钟时效窗口) + 云端清理 (数据库表 19→10 · 服务 4→3 · 归档 242M 历史库)
> V26.4.13 | 2026-09-08 | 首次 14 天股票池全自动轮换闭环 (Top 5 动态池装载生效) + 注册表状态过滤修复 (commit 603261e) + Breadth Gate 周二自动判定生效 + 后备因子可插拔框架重构
> V26.4.12 | 2026-09-07 | Hyperliquid 基础设施加固(多DEX聚合/统一账户解析/股票代币物理隔离) + 可插拔因子标准模板(@FactorRegistry.register) + Rust PyO3 原生超算加速桥(quant_rs 编译落地, 滚动回测提速 56x 至 358ms, 逐比特物理同源)
> V26.4.11 | 2026-09-04 | 市场休市日历防御门禁 (Holiday Guard: NYSE/NASDAQ + KRX 官方休市日开仓拦截, 存量止损止盈照跑) + 废弃归档清理 (archive 移出工作区全量封存于 Git 提交库) + 门禁与测试用例同步 (101 tests 全绿)
> V26.4.10 | 2026-09-03 | Breadth Gate 周频定案收口 (判定+恢复唯一周二窗, 触发与解锁同走 12:00 UTC 管线节拍) + 面板服务区门禁状态行 + 一次性 backfill 脚本退役
> V26.4.9 | 2026-09-03 | Breadth Gate 全链路上线 (引擎接线 commit 9980dda: run_cycle preflight 后读 shadow_state.breadth_gate_state, ON 拦新开仓/持仓照管) + 全宇宙数据保鲜机制 + 对账修复实战闭环
> V26.4.8 | 2026-09-02 | 渐进式 Rust 引擎量产落地 (quant-rs 工作空间构建 / 纯 Rust SLTPEngine + 开盘双模态信号生成器 / 回测耗时降至 163ms 提升 80x / Python vs Rust 双引擎 100% 逐笔同源对账 compare_rust_py.py)
> V26.4.7 | 2026-09-01 | 回测体系全域排雷收口 (成交量门禁 fail-closed 化/直连真实 alpha_os.db/双源断言) + 标准官方回测基线锁死 (+9.07%, $545.34) + 实盘回测孪生逐笔对账工具标准化 (compare_trades.py) + 四道门禁实证核验工具标准化
> V26.4.6 | 2026-08-30 | 仓库卫生三轮审计闭环 + 路径解析器统一排雷 + config 纳入 deploy 增量与 healthcheck MD5 巡检 + stable-live 重钉至已验证生产态
> V26.4.5 | 2026-08-30 | Dashboard Web 面板全量重构 (2.5K 60fps 动态背景 + Canvas 粒子 + 10% 毛玻璃 + 行情/信号矩阵合一 + 抽屉Tab/移动端满宽响应式 + 14D 轮换池卡片化)
> V26.4.4 | 2026-08-29 | run_real 头注释除腐 + K线拉取连续失败 Telegram 可见性 + SYSTEM_MANUAL 流程图对齐 BarWatch/桥接池实盘 + deploy.py 云端收口
> V26.4.3 | 2026-08-25 | 平仓 Toast 收益口径修正 (含费净额) + 行情标签台账 + entry_time 修复部署闭环 + BarWatch 自动部署哨兵

## 项目定位与系统架构

**XNLH** 是一个面向多资产（美股/韩股代币化永续合约、主流加密资产）的企业级**模块化量化交易与投研平台**。
平台底层提供标准化的执行引擎、风控状态机、动态资产池发现与轮换、物理同源回测引擎、独立因子研发沙盒以及实时监控面板；支持策略因子即插即用（Pluggable Alpha Factors），杜绝将平台绑定于任何单一交易策略。

### 核心架构组成
1. **纯 Rust 生产核心 (`quant-rs/`)**: 线上唯一生效的生产交易引擎（`xnlh-real`，常驻 systemd，内存 20.2MB）与标准化运维工具链（`xnlh-ops`：`breadth`/`refresh`/`heartbeat`/`reconcile`/`rotate`），提供高性能、毫秒级风控出场与确定性状态流转。
2. **策略因子容器 (`quant-rs/crates/signal-builder/`)**: 基于 `SignalFactor` trait 的即插即用因子架构。现役因子为 `dual_mode_1h`（开盘真突破动量策略，停用 Mode A，纯 Mode B 真突破），支持参数化注入与多因子扩展。
3. **资产池与状态轮换 (`quant-rs/crates/universe-engine/`, Rust + Python 历史参考)**: `AssetScore v2` 三层打分体系（长期趋势、近期健康度含 T-74 样本豁免、ATR 链式重排）与七态慢速轮换状态机（`UNSEEN` → `QUALIFIED` → `SHADOW` → `PRODUCTION` → `DECAY` → `QUARANTINE`）。已完成 Rust 全链 100% 同源对齐（`DEC-20260925-02` 废止旧不等价判定），`xnlh-ops rotate --full` 具备独立运行能力，待下周二（2026-09-29 12:15 UTC）正式接管生产轮换。Python `quant/universe/run_daily.py` 保留作历史对照基线。
4. **历史基准与只读保留层 (`quant/`)**: 
   - `quant/dashboard/`: 只读运维 Web 监控面板（端口 5002，直读 SQLite）。
   - `quant/research/`: 独立量化投研沙盒，提供 `factor_lab.py`（IC/IR/分层）与四道量化硬门禁。
   - `quant/scripts/`: 双端物理同源对账门禁（`compare_rust_py.py`、`verify_ops_parity.py`）及部署辅助。
   - `quant/trading/` / `quant/universe/`: 冻结作为历史测试（243 单测）与跨语言对账参考，严禁作为生产进程运行。


### 生产环境与实时观测准则
- **生产宿主**: 阿里云新加坡独立服务器 (`admin@8.219.7.110:2222`)，由 systemd 托管 `xnlh-real` 与 `xnlh-dashboard`。
- **瞬态数据物理隔离铁律**: 资金净值、当日浮盈浮亏、累计成交笔数、当前股票池标的与面包度数值属于**运行账本数据（Runtime Ledger）**，单一事实源存储于生产数据库 `quant/data/trading_log.db` 与 `universe.db`，**严禁硬编码在任何静态架构文档中**。
- **系统真实状态观测入口**:
  ```bash
  # 1. 一键全系统体检 (服务/池状态/数据保鲜/代码MD5同源)
  python quant/scripts/healthcheck.py --quick
  # 2. 实盘逐笔对账单
  python quant/scripts/compare_trades.py --limit 15
  # 3. 实时 Web 监控作战面板
  http://8.219.7.110:5002
  ```

## 禁止事项 (铁律)

1. **禁止在工作区复活已弃用模块** — 历史废弃代码已移出工作树全量封存于 Git 提交历史中 (不再占用工作区目录)
2. **禁止跳过验证直接上线策略** — 回测 → Shadow → 实盘
3. **禁止事后加过滤器** — 必须作为新假设重新验证
4. **禁止恢复 OI/LLM/v3.0/selection 模块** — 已全面弃用
5. **禁止在 Windows PowerShell/CMD 裸跑命令** — 所有测试、体检、回测与 Python 脚本必须在 WSL (Ubuntu-24.04) 环境下执行

## 运行与执行环境规范 (WSL 原生标准)

> **环境铁律**: 本项目运行在 Linux (Ubuntu-24.04) 原生环境。Windows 路径 `D:\XNLH` 实时映射为 WSL 路径 `/mnt/d/XNLH`。

- **AI Agent 执行指令规范**:

  - 如果 Agent 运行在 Windows 宿主环境，执行终端命令必须通过 WSL 桥接：

    ```bash
    wsl -d Ubuntu-24.04 bash -lc "<命令>"
    ```

    > ⚠ 2026-09-21 实测：旧形式 `wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "<命令>"` 在本机报
    > `Wsl/ERROR_PATH_NOT_FOUND`（退码 127）。该发行版默认 cwd 已是 `/mnt/d/XNLH`，省略 `--cd` 即可；
    > 需显式指定时写 `bash -lc "cd /mnt/d/XNLH && <命令>"`。WSL 原生报错是 UTF-16，管道里加 `| tr -d '\0'` 才可读。
    > 同源于 `AGENTS.md` §2（CON-002）。

  - WSL 内部已配置就绪 Python 虚拟环境 `~/xnlh-venv`，`python` / `pytest` / `pip` 均已在全局 `PATH` 中就绪。

- **系统核心原则**:

  - 量化系统内部只有一个时区：**UTC**。

  - 回测引擎与实盘引擎信号生成代码必须是同一函数、同一文件。

  - 实盘代码第一行永远是获取进程锁 (`flock`)。

  - 关键状态（资金、持仓、峰值价格）变更后必须立即写入数据库持久化。

  - 云上服务器跟本地保持平行：先在本地完成后，再上传云端。

## 目录结构 (2026-08-30 精简收口版)

```text
XNLH/
├── AGENTS.md                 ← WSL 原生执行铁律与核心量化准则
├── CLAUDE.md                 ← 项目全局总览、架构地图与更新日志
├── options-rs/               ← 期权 Rust 子系统 (已封存: 代码未验收未提交, 其能力宣称与回测结论一律不引用)
├── options/                  ← 期权 Python 原型与历史研究脚本库 (已封存, 参考/数据归档)
├── dca/                      ← DCA 定投系统 (独立项目, 当前休眠)
└── quant/
    ├── run_real.py           ← 实盘交易引擎入口 (阿里云生产主进程)
    ├── trading/              ← 核心实盘交易引擎 (23 个活跃模块, 含 pool_bridge/exit_rules/state/alert)
    ├── universe/             ← AssetScore v2 三层选股引擎 (已冻结, 生产库 universe.db, 14D 轮换)
    ├── backtest/             ← 永续合约回测引擎 (SLTPEngine)
    ├── research/             ← 策略研究基准脚本 (backtest_top3_1h / candidate_screener)
    ├── dashboard/            ← Web 仪表盘 (Flask: terminal_v6.html + panel.css + panel.js)
    ├── hl/                   ← Hyperliquid 去中心化 L1 子系统 (冷钱包自托管/Agent 签名/XYZ-美韩股标的/长久化模块, [DEC-20260906-01])
    ├── scripts/              ← 29 个标准化运维与检验脚本 + archive/ 2 个归档 (code_check / deploy / healthcheck / compare_trades / check_breadth ...)
    ├── data/                 ← 数据清洗工具与生产数据库 (alpha_os / stock_perp / trading_log)
    ├── config/               ← 配置目录 (paths / settings / market_calendar)
    ├── tests/                ← 单元与集成测试套件 (101 tests, 2026-09-04 全绿)
    ├── docs/                 ← 核心文档与体系规范 (INDEX.md 全局索引):
    │   ├── STATUS.md         ← 生产基线现行状态快照 (STA-001)
    │   ├── TASK_BOARD.md     ← 任务总看板与模型交接港 (TSK-001)
    │   ├── DECISIONS.md      ← 架构决策台账 (DEC-001 ~ 最新)
    │   ├── SYSTEM_MANUAL.md  ← 系统运维手册 (阿里云 + 服务 + 应急)
    │   ├── ROADMAP.md        ← 路线图与需求池
    │   ├── INDEX.md          ← 全局文档与索引总表
    │   ├── BACKTEST_ARCHITECTURE.md ← 回测架构规范
    │   ├── METHODOLOGY.md    ← 回测方法论、验证体系与工程卫生准则
    │   └── reports/          ← (已归档) 历史专题报告统一移入 archive/reports/
    ├── xnlh-real.service     ← systemd 实盘引擎服务单元
    ├── xnlh-dashboard.service← systemd Web 面板服务单元
    └── requirements.txt
```

## 导航地图

| 文档                                    | 内容                                 |
| ------------------------------------- | ---------------------------------- |
| `quant/docs/SYSTEM_MANUAL.md`         | 服务器信息、服务管理、策略参数、实盘流程、应急排查          |
| `quant/docs/METHODOLOGY.md`           | 回测方法论、策略验证体系、数据清洗与工程卫生准则           |
| `quant/docs/ROADMAP.md`               | 演进路线图、需求池、技术债与观察期评审点               |
| `quant/docs/RUNBOOK-SHORT-ROLLOUT.md` | 做空观察期 SOP (RUN-003): 部署陷阱 / 观察清单与 SQL / 秒级回滚 |
| `quant/docs/RUST_ENGINE_CONTRACT.md`  | Rust 实盘引擎架构契约 (RUST-CONTRACT-001, 10 条 + 方向范围) |
| `quant/docs/DECISIONS.md`             | 架构设计决策记录 (DEC-001 \~ 最新) + 故障复盘台账  |
| `quant/docs/BACKTEST_ARCHITECTURE.md` | 永续合约回测架构与物理同源规范                    |
| `archive/reports/`                    | 历史专题报告归档库 (BUG深审台账、服务器迁移记录、风控模拟推演、旧评审标签台账) |
| `quant/universe/README.md`            | AssetScore v2 选股引擎清单 + 滚动盲测回测结果    |
| `quant/hl/README.md`                  | Hyperliquid 去中心化 L1 子系统架构手册、安全规范与演进路线图 |
| `quant/trading/README.md`             | 核心实盘交易引擎架构、状态机、风控与 Broker 规范    |
| `quant/research/README.md`            | 独立投研沙盒、Factor Lab 因子体检与四道准入门禁标准 |
| `quant-rs/README.md`                  | Rust 孪生引擎、PyO3 桥接与高性能计算规范         |
| `options/README.md`                   | 期权子项目架构、多腿策略、接口定义与快速上手 (已封存)       |
| `options/STRATEGY_GUIDE.md`           | 期权核心策略缺陷、有效防范与状态机轮动指南 (已封存)        |
| `quant/README.md`                     | quant 核心量化投研与执行平台总览                   |

## Agent 快速上手

1. 读 `docs/SYSTEM_MANUAL.md` 了解生产运维与服务部署规程
2. 读 `docs/DECISIONS.md` 了解系统架构设计决策历史
3. 运行 `python data/data_cleaner.py status` 查看数据清洗状态
4. 运行 `python quant/scripts/healthcheck.py --quick` 秒级全系统体检 (云端服务/池/数据/代码一致性)

## 上下文地图

```
=== quant (核心交易与平台服务) ===
改交易参数 → strategy_config.py + backtest/presets.py (两侧参数哈希同步) → SYSTEM_MANUAL.md → DECISIONS.md
改策略因子 → trading/factors/ (继承 BaseFactor 并注册至 FactorRegistry) → alpha_engine.py → engine.py
市场门禁   → scripts/check_breadth.py (大盘 20 日线宽度门禁同源蓝本; 生产判定由 Rust xnlh-ops breadth 每日 07:15 UTC --refresh --write 驱动 [2026-09-22 由 12:15 错峰], 周二 run_daily step46 同源复判+镜像; ON 拦截新开仓, 状态镜像写入 trading_log.shadow_state, 引擎 run_cycle preflight 自动读取) + config/market_calendar.py (Holiday Guard 法定休市拦截)
回测验证   → backtest/ (架构: docs/BACKTEST_ARCHITECTURE.md; 参数: presets.py) → research/ (factor_lab.py)
数据清洗   → data/market_store.py → data/data_cleaner.py → data/alpha_os.db
改面板     → dashboard/app.py → templates/terminal_v6.html (通过 /api/engine_config 与 pool_symbols 动态渲染，严禁硬编码标的与策略数值)
运维操作   → SYSTEM_MANUAL.md → scripts/ (deploy.py 一键部署 / healthcheck.py 一键体检 / compare_trades.py 逐笔对账)
本地终端   → python run_terminal.bat → http://127.0.0.1:8088 (Alpha Pro 只读参考件 — 休眠备件: 平时不维护不加功能, 万一启用才投入; 唯一作战面板 = :5002; 定位记录见 quant/docs/DECISIONS.md 2026-08-24)

=== quant/universe (AssetScore v2 三层选股, 已冻结) ===
选股逻辑   → asset_score_v2.py (三层: LongTerm rank → Recent Health → ATR 链式重排 → Top 5)
滚动盲测   → rolling_backtest.py (无前视, --mode v2 --pool 5 --days 14)
评估引擎   → rolling_engine.py (SLTPEngine 物理同源, 30D/60D/90D)
评分体系   → quality_scorer.py (Q=6因子加权 + Trend=回归斜率 + Lifecycle=7状态)
当日特征   → context_features.py (ATR/EMA/Vol 等 5 因子, OOS 验证后只用 ATR)
轮换机制   → registry.py (状态机 + 滞后, momentum_score 排序)
周度流水线 → run_daily.py (每周二 12:15 UTC; Step1 扫描 → Step1.5 数据保鲜 fail-closed → Step15 全宇宙 alpha_os 增量 → 评估 → 评分 → 轮换 → 桥接(写池, 引擎整点热装载) → Step46 面包度判定+引擎镜像+Telegram)
数据保鲜   → data_refresh.py (选股前 FeedWatcher 增量拉新: hyperliquid_1h 102 标的直连 HL 官方 candleSnapshot API; assert_fresh 退市豁免, 彻底拔除币安依赖)
看结论     → quant/universe/README.md (模块清单 + 滚动盲测 + 纯ATR基线对比)

=== quant/research (因子研究沙盒 · MOD-009) ===
范围界定   → 只做因子研究: 挖掘 / 验证 / 评估 / 组合 / 状态分层。容量·配比·执行摩擦·挂单形态·现货底仓·门禁填空·消融实验均**不属**本模块
因子挖掘   → factor_miner.py (FACTOR_REGISTRY 因子库) → factor_sweep.py (全量扫描排序) → factor_diagnostics.py (单体诊断)
五关验证   → factor_five_gate.py: [1]参数矩阵 [2]随机信号对照(置换检验) [3]OOS分段 [4]标的分半 [5]跨库复现
因子评估   → candidate_scan.py (因子×hold×cap×门槛) | candidate_screener.py (硬约束) | pool_factor_eval.py (生产池历史) | fee_sensitivity.py (费率敏感性)
因子组合   → factor_combo.py (低相关叠加) | 状态分层 → regime_factor_lab.py
统计工具   → bootstrap_ci.py (分块bootstrap 95%CI) | thresh_scan.py (load_data_auto 统一加载+池子过滤)
数据基建   → db_probe.py / data_inventory.py / data_capability_probe.py | 沙盒自检 selfcheck.py
公共层     → factor_lab.py (IC/RankIC/分层/秩相关) · regime_profiler.py (池子/面包度) · audit_probes.py (契约护栏)
交付路径   → 沙盒五关 → 四道门禁 (IC≥0.03&IR≥0.5 / 滚动Sharpe≥1.5&MDD≤12% / 与现役corr<0.3 / 影子14天) → trading/factors/ 插件化 (BaseFactor + @FactorRegistry.register)
硬纪律     → 跨库复现 (alpha_os ↔ hyperliquid_1h) 是硬门槛; 单库结论只能进"观察"不得进"结论"
参考表     → quant/research/README.md §三 (因子研究参考表: 环节→工具对照 + 五关 + 方法缺口)

=== quant/scripts (运维与检验标准化脚本) ===
四道门禁核验 → verify_universe_gates.py | 实盘vs回测逐笔 → compare_trades.py | Py vs Rust 对账 → compare_rust_py.py
体检/部署 → healthcheck.py / deploy.py / code_check.py | 面包度复判 → check_breadth.py

=== archive/legacy_* (历史退役独立子系统) ===
归档范围   → archive/legacy_options/ + archive/legacy_options_rs/ (期权原型封存)
             archive/legacy_dca/ (OKX 定投系统已停用)
使用规则   → 勿引用其结论与代码, 勿投入生产; 均已移出根目录集中封存
```

## 工作原则

1. **先验证再改代码** — 不用临时脚本，用系统工具
2. **证伪比优化重要** — 先证明策略有效，再优化参数
3. **简单优于复杂** — 清晰规则 > 复杂逻辑
4. **信号物理同源** — 回测与实盘共享 `build_dual_mode_opening_signal()`
5. **先本地后云端** — 先本地测试，再 SCP 上传，最后 MD5 校验

