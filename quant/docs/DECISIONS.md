# DECISIONS.md — 设计决策记录

> 记录"为什么"，而不是"是什么"
> 最后更新: 2026-08-16 (V19.1)

---

## 2026-08-16 (真实账户接入前审计修复 + Telegram + 面板重构)

### 为什么修 SYMBOL_CONFIG 与交易所过滤器对齐？
- 实测 fapiPublicGetExchangeInfo：SNDKUSDT/SPCXUSDT 均为 stepSize=0.01, minQty=0.01, minNotional=5, tickSize=0.01
- SPCX 曾误配 step_size/min_qty=0.001 → 真实下单必然被交易所拒收
- price_precision 曾配 4，tickSize=0.01 下 SL/TP 挂单 (4位小数) 必拒 → 两标的均改为 2
- 影响文件: strategy_config.py → SYSTEM_MANUAL.md → 本条 (三处同步)

### 为什么修 engine.py balance NameError (P0)？
- f519593 重构移除 run_cycle 局部 balance 变量但保留引用 → 首个非空信号周期必 NameError，引擎活着但永远开不了仓
- 修复: 就地安全获取 free margin，失败退回 capital

### 为什么改 alpha_engine timestamp 语义 (P1)？
- 旧代码传 datetime.now() → engine 迟到入场门 (>65min) bar_age 恒为 0，门禁从未生效
- 修复: timestamp = 信号 bar 闭合时刻 (bar_close_ts = d.index[-1] + 1H)，迟到入场保护真正生效

### 为什么 Telegram 告警必须配置才能注资？
- 排查发现服务器全环境无 TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID，alert.py 静默 return False
- 真实账户下，下单失败/熔断/裸奔补挂等关键告警全部失明 → 列为注资前置条件
- 配置: @XNLH_bot, chat_id=7667731887, 写入 /opt/xnlh/.env
- 验证: curl sendMessage 返回 ok=true，用户确认收到测试消息

### 为什么改 alert.py timeout 文字 + 新增 exit reason？
- 旧代码 timeout 显示 "24H超时强平" — 但 dual_mode_1h 持仓只有 3h，文字误导
- 新增 `eod` (日内硬清仓) 和 `reversal_signal` (反转信号平仓) 两个缺失的 exit reason 映射
- 确保所有出场原因在 Telegram 推送时正确翻译为中文

### 为什么做面板 terminal_v5 重构？
- 旧面板硬编码假数据 (equity $528, trades 72, winrate 45.8%) — 清零后面板显示陈旧数据
- 旧面板无移动端适配 — 手机看面板横向滚动体验差
- 服务灯硬编码 on — 服务挂了面板仍显示绿色
- 重构关键改动:
  - 空态统一: `emptyHTML()` 函数, 所有面板无数据时显示 `◌ 暂无...`
  - 布局重排: Equity/Position/Risk 提到首屏 C 位 (作站三角)
  - 移动端: <768px 交易表格→卡片视图, 底部 Tab Bar 导航, topbar 两行折叠
  - 服务灯真实驱动: systemd 状态 + 数据新鲜度 30min 阈值
  - 更新指示器: topbar `updated-ago` 实时显示数据延迟 (绿/黄/红 三级)
  - 面板折叠: Signal Log / Decision Log / Data Center 默认 collapsed
  - 无障碍: `prefers-reduced-motion` 支持, 触控目标 ≥40px

---

## 2026-08-15 (V19: OI/LLM 全面弃用 + 仓库大清理 + 文档更新)

### 为什么全面弃用 OI 策略 (oiv_chg_6h)？
- 2026-08-14 发现 alpha_os.db 中 K 线数据存在 +8 小时时间戳偏移 (live_data.py 的 pd.to_datetime 未指定 utc=True 导致 UTC+8 服务器时间被当作 UTC 存储)
- 用正确数据重新回测 (2026-01~07, HYPE+ZEC+ETH 等权, RegimeGate 门控): 166 笔, 胜率 40.4%, PF 0.88, 区间复利 -11.32%
- 之前报告的 74.9% 胜率是基于错误时间戳数据的回测结果，不可信
- OI 因子在正确数据上表现不佳，决定全面弃用

### 为什么全面弃用 LLM 交易引擎？
- LLM 实验阶段 (phase0~phase1) 产出了大量 jsonl 结果文件但未能形成稳定可交易的策略
- LLM 推理成本高、延迟大、不可复现，不适合高频交易场景
- 双模态策略基于纯规则 (影线/实体/EMA)，可复现、可回测、低延迟

### 为什么选择双模态 1H 开盘策略？
- 美股开盘时段 (13:00-20:00 UTC) 流动性集中, 信号质量高
- 双模态设计覆盖两种互补形态: 流动性扫荡 (反转) + 放量突破 (趋势)
- 108 组参数稳健性扫描确认平原中心 (hold=3, wick=0.38, body=0.55), 不易过拟合
- MU 交叉验证 + BTC/ETH 五年负对照通过, 证明策略非偶然

### 为什么用动态止损而非固定百分比？
- 双模态信号的入场点不同 (扫荡 vs 突破), 风险结构不同
- 扫荡模式: SL = 极值点 ±0.3% (扫荡失败 = 突破成功, 需快速止损)
- 突破模式: SL = 开盘价 ±0.3% (突破失败 = 回到区间内)
- 固定 3% 后备兜底, 防止动态 SL 失效

### 为什么用日桶去重而非周期去重？
- 双模态信号在 14-16 UTC 窗口内触发, 每日最多一笔有意义
- 日桶粒度比固定小时更灵活 (适应夏/冬令时差异)
- 反转信号豁免去重 (已平旧仓, 必须开新仓)

### 为什么做仓库大清理？
- data/ 目录 50 个文件中 30+ 是 LLM 实验残留, 严重影响可读性
- quant/ 下 12 个废弃模块 (llm/factor_library/features/validation/validators/alpha/alpha_os/engine/ashare 等) 仍在目录中, Agent 每次扫描都误判为"活跃"
- 清理后: data/ 5 个文件, quant/ 6 个活跃目录 + archive/
- 归档不删除: 所有废弃模块移到 quant/archive/20260815_*/ 下, 保留完整历史

---

## 2026-08-15 (双模态 v2.0 账本清零 + 全面适配)

### 为什么旧账本全部归档清零而不是保留？
- OIV 时代账本 (云端 15.9MB: 5.4 万条 equity / 312 信号 / 91 笔) 与双模态 v2.0 的标的、参数、口径完全不同
- shadow 对账要求账本与回测同源同起点: 从 1000 USDT 全新开始, since_date 锁定 08-15
- 归档不清除: `trading_log_oiv_archive_20260815.db` 本地+云端各留一份

### 为什么账本同步放在 cycle_hook 开头 (先同步后拉数)？
- 同步上传的是上一周期已落库的完整状态, 避免读到写一半的账本
- 备份用 sqlite backup API 导出快照 + 云端 mv 原子替换, 面板不会读到截断文件
- 替换后 chown ubuntu + 清 WAL 残留, 否则 dashboard (写 WAL 模式) 读取出错

### 为什么云端采集器宇宙切到 SNDK/SPCX？
- 面板 factors/price_history 读云端 alpha_os.db, 旧宇宙 (BTC/ETH/HYPE/ZEC) 导致 SNDK/SPCX 无行情、bar 显示 "--"
- 云端有直连币安能力, 服务端自采比本地推送更稳 (本地宕机不影响面板行情)

### 为什么 Session 面板做 DST 自适应而入场窗保持冻结 UTC？
- 9:30 ET = 13:30 UTC (夏令时) / 14:30 UTC (冬令时), 硬编码 13:30 冬季会差一小时
- 入场窗 14:00-16:59 UTC 是冻结参数 (回测仅覆盖夏令时数据), 改动需完整重验证
- 显示层动态计算开盘时间 + 冬季加警告提示; 11 月初切换冬令时前需用冬季数据重新评估窗口口径

### 为什么杀掉两个 runner 进程？
- 锁文件机制无法拦截旧版本进程 (无锁代码时代启动的残留), 双实例会重复写账本
- 清零前必须停写, 清零后单实例重启, 锁机制对新版本有效

---

## 2026-08-04 (V14)

### 为什么去重锁移到下单后？
- 之前在下单前保存, 若下单失败则本周期被锁死
- 移到下单成功后, 失败时可自动重试
- 防止 CCXT 瞬时错误导致信号永久遗漏

### 为什么 check_exits 要独立 try/except？
- 之前与信号处理在同一个 try/except 中
- 信号处理异常会导致 TP/SL 不被检查
- 独立隔离确保退出逻辑永远执行

### 为什么 capital_updated 保持每 10 秒记录？
- 用户明确要求随时看到资金变动
- 即使其他日志做了去重优化, 这条保持原频率
- 不要自作主张"优化"用户明确要求的行为

### 为什么 alpha_engine 不做去重？
- 去重的目的是防止同一周期重复开仓
- 但 FLAT (平仓) 信号不能被拦截
- 去重逻辑放在 engine.py 开仓环节, 只拦新开仓

---

## 2026-08-03 (V12-V13)

### 为什么 get_positions 失败返回 None 而非 {}？
- {} 表示"无持仓", None 表示"查询失败"
- 返回 {} 时引擎会认为真的无持仓, 可能误开仓
- 返回 None 时引擎 abort, 保护现有持仓

### 为什么用 max() 恢复 peak_equity？
- 重启时直接赋值会覆盖已恢复的峰值
- max(已恢复值, 当前余额) 确保峰值不被覆盖

### 为什么删除熔断自动复位分支？
- elif 分支允许绕过冷却期直接复位
- 熔断只能通过冷却计时器或手动 reset 复位
- 防止误触发后自动恢复导致连续亏损

### 为什么 sync_dashboard_state 只在 run() 调用？
- 之前 run_cycle() 和 run() 各调一次, 每周期双写
- 统一由 run() 循环调用, 避免重复写入

---

## 2026-07-18 (初始设计)

### 为什么用市价单？
- 宁愿滑点也不要漏信号
- 限价单可能挂不上，错过行情
- 手续费0.07%已计入回测

### 为什么用80/20分位阈值？
- 分位收益开始明显拉开
- 80%以上正收益，20%以下负收益
- 统计显著p<0.001

### 为什么TP=5%？
- Sensitivity测试结果最好
- 邻近参数(4%/6%)都正期望
- 不过拟合

### 为什么SL=5%？
- 与TP对称
- 避免单笔大亏
- 回测验证有效

### 为什么Trail=4%？
- 比SL略小，锁定利润
- 不会过早出场
- 回测验证有效

### 为什么MaxHold=24h？
- 超过24h信号已失效
- 避免持仓过夜风险
- 与因子周期匹配

### 为什么用 Binance 而非 OKX？
- Binance Futures 流动性更好
- API 更稳定, 限流更宽松
- CCXT 支持完善

### 为什么3个标的？
- BTC/HYPE/ZEC都有足够数据
- 分散风险
- 不过多增加复杂度

### 为什么1x杠杆？
- 学生资金有限，风险控制优先
- 回测也是1x
- 先验证再加杠杆

### 为什么Shadow永远不删？
- Real赚钱，Shadow验证
- 任何策略升级Shadow先跑
- 永远不要直接升级Real

### 为什么用全仓模式？
- 简化资金管理
- 避免逐仓爆仓
- 1x杠杆下风险可控

### 为什么用systemd管理服务？
- 自动重启
- 日志管理
- 开机自启

---

## 2026-08-07 (V16)

### 为什么引入 RegimeGate 自动门控？
- 因子 oiv_chg_6h 在去杠杆后市场环境中持续磨损资金
- OI 绝对水位与 IC 负相关(-0.18), 不是有效触发指标
- OI 活跃度(7日|oi_chg|均值)与 IC 正相关(+0.29, p<1e-82), 是真正驱动变量
- P30 活跃度门控回测验证: 胜率从68.7%提升至71.4%, PF从3.0提升至3.1
- 48h 观察期防止阈值边缘反复横跳导致交易不稳定

### 为什么用预测性 IC 而非同期 IC？
- health.py 原用同期 IC, 导致误报 Healthy
- 同期 IC 无法判断因子对未来收益的预测能力
- 改用 36h 前瞻收益的 Spearman 秩相关, 更准确反映因子有效性

---

## 故障复盘台账 (原 INCIDENT_LOG.md)

### [INC-20260804-01] V14: P1-F 去重锁时序问题
- **发生时间**: 2026-08-04
- **严重程度**: 高 (下单失败时锁死本周期)
- **根因**: `last_signal_hour` 在下单前写入 `shadow_state`, 若 CCXT 下单失败, 该周期被锁死无法重试
- **修复**: 将 `last_signal_hour` 保存移到下单成功后

### [INC-20260804-02] V14: P1-C check_exits 异常未隔离
- **发生时间**: 2026-08-04
- **严重程度**: 高 (TP/SL 无人监控)
- **根因**: `check_exits()` 与信号处理在同一个 try/except 中
- **修复**: 为 `check_exits()` 添加独立的 try/except

### [INC-20260803-01] OI 数据单位 Bug
- **发生时间**: 2026-08-03 发现 (自 7/12 起存在)
- **严重程度**: 严重 (因子完全失效)
- **根因**: `live_data.py` 中 Binance API 返回的 `openInterestAmount` 和 `openInterestValue` 字段映射错误
- **修复**: 修正字段映射, 增加 `oi_val<=0` 校验, SQL 修复历史数据

### [INC-20260803-02] P0-CRITICAL: 信号去重拦平仓
- **发生时间**: 2026-08-03
- **严重程度**: 严重 (BTC 多单在 FLAT 信号下不平仓)
- **根因**: `alpha_engine.py` 去重逻辑返回 None, 拦截 FLAT 平仓信号
- **修复**: `alpha_engine.py` 永远返回真实信号, 去重移到 `engine.py` 开仓环节

### [INC-20260725-01] ZEC 信号开仓失败与自动重试
- **发生时间**: 2026-07-25
- **严重程度**: 中 (信号生成成功但建仓遗漏)
- **根因**: CCXT `create_market_order` 瞬时网络波动, 旧版无重试逻辑
- **修复**: `submit_order(order, max_retries=3)` 引入 3 次重试 + 防重复 clientOrderId

### [INC-20260725-02] HYPE 震荡洗盘出场
- **发生时间**: 2026-07-24 ~ 07-25
- **严重程度**: 低 (正常策略行为)
- **分析**: 趋势跟踪策略在横盘无趋势电锯期必须付出的"防守保护费"

## 设计决策

### [DEC-20260808-01] RegimeGate V17 门控最终方案
- **决策时间**: 2026-08-08
- **背景**: 全量回测 1197 笔, 对比不同门控组合的过滤效果
- **关键发现**:
  - OR (7D或30D): 1180/1197 通过, 形同虚设
  - AND (7D且30D): 351/1197 通过, 太严, 砍掉 60% 收益
  - p 值 < 0.1: 28 个样本上很少能过, 过于严格
  - 30D 地板 -0.05: 几乎不拦截任何交易
  - 48h 观察期: 砍掉 56% 剩余收益, 拦掉的全是高质量交易 (PF 6.40)
- **最终决策**: `ic_7d > 0.10 AND activity >= 1.452%`, 无观察期, 无 p 值, 无 30D 地板
- **回测验证**: 513 笔, 胜率 74.9%, PF 4.91, 保留 59% 总收益
- **核心逻辑**: `ic_pass = ic_7d is not None and ic_7d > IC_THRESHOLD`
- **同步**: regime_gate.py / engine.py / oi_monitor.py / SYSTEM_MANUAL.md / CLAUDE.md 已全部同步

### [DEC-20260808-02] engine.py RegimeGate 检查位置修复
- **决策时间**: 2026-08-08
- **背景**: RegimeGate 检查原来在反转平仓之后执行
- **问题**: 不达标的标的先平旧仓 → 门控拦截新仓 → 裸奔 FLAT (无仓位无保护)
- **修复**: RegimeGate 检查移到反转平仓之前 → 不达标标的保持旧仓位, 由 TP/SL/Trail 保护
- **额外**: 信号 DB 日志新增 GATE_BLOCKED 状态, 被拦信号不再误记为 EXECUTED

### [DEC-20260808-03] Universe 替换: BTC → ETH
- **决策时间**: 2026-08-08
- **背景**: BTC 回测 TP 率仅 6.6% (425 笔中只有 28 笔打到 5% 止盈), 平均盈利 0.45%, 波动率不足
- **对比**: ETH 回测 TP 率 18.8%, 平均盈利 0.72%, PF 3.95, 数据 14 个月
- **决策**: 用 ETH 替换 BTC, universe 改为 HYPE + ZEC + ETH, 等权 1/3
- **影响**: strategy_config.py, regime_gate.py, portfolio.py, order_manager.py, monitors.py, health.py, dashboard/app.py, terminal_v5.html, oi_monitor.py, portfolio_engine.py 共 10 个文件

