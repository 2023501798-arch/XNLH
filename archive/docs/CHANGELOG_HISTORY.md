---
doc_id: LOG-001
title: XNLH 平台历史版本发布日志与战报归档 (V26.4.3 ~ V26.5.1)
type: log
status: archived
owner: quant-team
created_utc: 2026-09-26T05:20:00Z
updated_utc: 2026-09-26T05:20:00Z
supersedes: null
related:
  - CLAUDE.md
---

# XNLH 平台历史版本发布日志归档 (Changelog History)

> 本文档由 `CLAUDE.md` 瘦身剥离，集中留存系统早期 25 轮工程迭代与攻坚发布战报。现行系统架构以 `CLAUDE.md` 与各专项文档为单一事实源。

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
