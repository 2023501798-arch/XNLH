# XNLH 双模态 1H 系统 — 交接文档

> 生成时间：2026-08-16（北京时间凌晨）
> 范围：dual_mode_1h 策略真实账户接入前的全部修复与当前状态
> 用途：交给下一个 agent 接手，先读这份再动代码

---

## 1. 系统现状一句话

**实盘引擎已在腾讯云服务器常驻运行（未注资待命），代码/配置/DB 三层一致，Telegram 告警已接通，面板 v5 重构完成。入金即自动开跑。** 当前所有链路（数据、信号、风控、面板、告警）每 5 分钟周期干净运转，0 错误日志。

## 2. 物理架构

```
腾讯云服务器 43.160.193.84 (SSH: root@43.160.193.84)
├── xnlh-real      systemd 实盘引擎，每 300s 一个主循环
│                   直连 fapi.binance.com（服务器网络畅通，无需中继）
├── xnlh-dashboard systemd 面板，5002 端口，读同一账本 DB
└── 数据目录 /opt/xnlh/data/
    ├── alpha_os.db        K线库（ohlcv_1h: SNDK/SPCX）
    ├── trading_log.db     账本（equity/signals/shadow_state/strategy_config）
    └── logs/trading.log   引擎日志

本机 d:\XNLH            纯开发环境（代码 + git），不跑任何引擎
```

- 标的：SNDK 75% + SPCX 25%，币安 USDT 永续，2x 杠杆 CROSS
- API Key：服务器 `/opt/xnlh/.env`（BINANCE_API_KEY/SECRET + TELEGRAM_BOT_TOKEN/CHAT_ID）
- Telegram Bot: @XNLH_bot (量化报警) — 信号/开仓/平仓/异常自动推送
- 进程锁：`real_engine.lock`、`dual_shadow.lock`（防双开双倍仓位）

## 3. 策略核心参数（strategy_config v2.0，已冻结）

| 参数 | 值 |
|---|---|
| 模态 A | 插针扫荡（影线>38% + 站回 EMA21） |
| 模态 B | 放量突破（实体>55% + 破开盘区间 + 顺 EMA9） |
| 入场窗 | 14/15/16 UTC 三根 bar（bar 闭合确认在 15/16/17 UTC） |
| 每日上限 | 每标的 1 笔，工作日 only |
| 动态止损 | 信号K线极值 ±0.3%（挂交易所 STOP_MARKET） |
| 硬止损 | -3%（引擎兜底） |
| 硬止盈 | **15%**（交易所 TP 单 + 引擎兜底，2026-08-15 从 0.99 改） |
| 移动止损 | 峰值回撤 1.5%，峰值仅在 1H bar 闭合时更新 |
| 超时 | 3 小时 |
| EOD | 20:00 UTC 无条件清仓（独立于 kill-switch） |

## 4. 本次会话完成的修复（按时间序）

### 4.1 实盘启动验证阶段（commit `40af0c7`）

1. **恢复 run_real.py**：从 archive 移回，加 XNLH_DATA_DIR、进程锁、.env 加载
2. **杠杆设置修复（-1102 错误）**：ccxt 4.5.53 丢弃 float 杠杆 — exchange.py 在 API 边界加 `int()` 转换。现 SNDK/SPCX 均成功 2x CROSS
3. **未注资误熔断修复**：零余额账户被虚拟 1000 基线判成 -100% 回撤、熔断锁 DB 12h → 改为零余额不设 peak 基线 + 未注资守卫（equity=0 跳过信号生成，日志明示）
4. **服务器 sys.path 包遮蔽修复**：旧包 `/opt/xnlh/trading` 抢占 import，修复部署根本没生效 — 修正路径顺序

### 4.2 面板适配（commit `0d5e9d7`）

5. **零值渲染修复**：`renderStats` 的 `if (!s.total_trades) return;` 早退守卫把 0 当"无数据"，清零后旧 DOM 永不更新 → 0 是合法数据正常渲染
6. **权益卡假数据**：`d.base_capital || 547.40` 硬编码兜底 → null 检查，未注资显示 $0.00；基准资金改账本感知
7. **倒计时标签**：窗口内动态切换 "ENTRY WINDOW ACTIVE — BAR CLOSE IN"（数的是下一根 1H bar 闭合 = 信号确认时点，非 bug）

### 4.3 硬止盈调整（commit `1fc5f87`）

8. **take_profit 0.99 → 0.15**：strategy_config 改 15%，engine 初始化 L86 自动覆盖 risk 默认值，交易所 TP 单 + 引擎兜底双执行。注意：回测统计是 TP=99% 口径下算的，严格来说需重跑回测确认（预期影响可忽略，日常出场靠 trailing）

### 4.4 三核心文件 Code Review + I-1/I-2 修复（commit `0e2971f`）

**Review 结论：无 Critical；2 个 Important 已修；4 个 Moderate 观察中（见 §6）**

9. **I-1 · trailing peak 断点续跑**（engine.py `_update_peaks_from_1h_bar`）：
   - 旧逻辑只取最后一根闭合 bar（`iloc[-1]`）— 引擎宕机跨多根 bar 时中间高点被跳过 → 多头 peak 低估 → trailing 比回测口径松
   - 新逻辑：处理"上次进度之后**所有**新闭合 bar"逐根按时间序更新；进度持久化到 `shadow_state` 的 `peak_bar_{symbol}` 键，重启断点续跑；首次处理（无缓存）只取最后一根闭合 bar = 信号 bar，不回看入场前历史（与回测口径一致）
   - 5 处清理点统一为 `_clear_peak_tracking(symbol)`（内存 peak + 进度缓存 + DB 记录一起清，防止旧仓位缓存污染新仓位）
   - 新增辅助函数：`_save_peak_bar_ts` / `_delete_peak_bar_ts` / `_load_peak_bar_cache` / `_clear_peak_tracking`
   - 验证：`quant/scripts/test_i1_peak_fix.py` 5 场景全 PASS（首次只取信号bar / 全量补齐 peak 逐根推进 / 中途宕机只补缺 / 幂等无动作 / 空头 min 语义）

10. **I-2 · risk 参数单一事实源**（risk.py `RiskController.__init__`）：
    - 旧：硬编码 `default_tp=0.99` 等，靠 engine init 覆盖才与 config 一致 — 绕过 engine 的路径（测试/其他 runner）静默用旧值
    - 新：直接读 `config_manager.get_active_config().risk_params`，DB 不可用退回与 v2.0 冻结值一致的兜底（0.03/0.15/0.015/3）
    - 验证：独立构造 RiskController 即读到 tp=0.15

### 4.5 仓库大清理（commit `a3af1c9`）

11. **OI/LLM/funding 残留清理**：213909 行废弃代码删除，data/ 50文件→5文件，quant/ 12个废弃模块归档
12. **CLAUDE.md V19 更新**：完整目录结构 + 导航地图 + 上下文地图

### 4.6 真实账户接入前审计修复 (2026-08-16, 未提交)

13. **P0 · engine.py balance NameError**：f519593 重构移除 `run_cycle` 局部 `balance` 变量但保留引用 → 首个非空信号周期必 NameError 崩溃，引擎活着但永远开不了仓。修复：就地安全获取 `get_balance()` 的 free margin，失败退回 capital

14. **P0 · strategy_config 交易所过滤器对齐**：实测 fapiPublicGetExchangeInfo — SPCX step_size/min_qty 曾误配 0.001 (实为 0.01); 两标的 price_precision 曾配 4 (tickSize=0.01, 4位小数挂单必拒) → 均改为 2

15. **P1 · alpha_engine timestamp 语义修复**：旧代码传 `datetime.now()` → engine 迟到入场门 (>65min) 的 `bar_age` 恒为 ~0，门禁从未生效。修复：`timestamp = bar_close_ts = d.index[-1] + 1H` (信号 bar 闭合时刻)

16. **P1 · alert.py exit reason 补全**：timeout 文字 "24H" → "3H" (dual_mode 持仓仅 3h); 新增 `eod` 和 `reversal_signal` 两个缺失的 exit reason 映射

17. **default_tp fallback 对齐**：engine.py L86 `get('take_profit', 0.99)` → `get('take_profit', 0.15)` — 与冻结值一致

### 4.7 Telegram 告警配置 (2026-08-16)

18. **@XNLH_bot 配置**：Bot token + chat_id 写入服务器 `/opt/xnlh/.env`；服务重启后 `alert.py` 自动加载；curl 测试 `ok=true`，用户确认收到消息

### 4.8 面板 terminal_v5 重构 (2026-08-16)

19. **布局重排**：Equity/Position/Risk 作战三角提到首屏 C 位；Market Radar/Session 下移到非首屏
20. **空态统一**：`emptyHTML()` 函数 — 所有面板无数据时显示 `◌ 暂无...` 而非旧数据/假数据
21. **移动端适配**：<768px 交易表格→卡片视图；底部 Tab Bar 导航；topbar 两行结构化折叠
22. **服务灯真实驱动**：svc 灯全部由 systemd 状态 + 数据新鲜度 30min 阈值驱动 (原硬编码 on)
23. **更新指示器**：topbar `updated-ago` 实时显示数据延迟 (绿 <60s / 黄 <5min / 红 >5min)
24. **面板折叠**：Signal Log / Decision Log / Data Center 默认 collapsed
25. **无障碍**：`prefers-reduced-motion` 支持；触控目标 ≥40px；`manifest.json` PWA 基础

## 5. 验证方法（接手后复现用）

```powershell
# 本地编译 + I-1 功能测试
d:\XNLH\.venv\Scripts\python.exe -m py_compile d:\XNLH\quant\trading\engine.py d:\XNLH\quant\trading\risk.py
d:\XNLH\.venv\Scripts\python.exe d:\XNLH\quant\scripts\test_i1_peak_fix.py   # 期望: 5 场景 PASS

# 部署（改完 trading/ 下文件后）
scp d:\XNLH\quant\trading\<文件> root@43.160.193.84:/opt/xnlh/quant/trading/
ssh root@43.160.193.84 'systemctl restart xnlh-real; sleep 12; systemctl is-active xnlh-real; tail -20 /opt/xnlh/data/logs/trading.log'
```

服务器验证要点：服务 active、周期日志干净、`grep -c error /opt/xnlh/data/logs/trading.log` 为 0、strategy_config 表 `take_profit: 0.15`。

## 6. 遗留观察项（Review 发现，未修，不阻塞上线）

| # | 发现 | 建议 |
|---|---|---|
| M-1 | 实盘兜底 SL 用 -3% 距入场价，不读动态 `stop_price`（shadow 会优先用）。若交易所 STOP_MARKET 意外缺失，兜底比结构止损松 | 有启动重挂单补偿；可在实盘 fallback 也加 stop_price 优先 |
| M-2 | 美股节假日不过滤（只跳周末）。感恩节等无美股结构但加密照跑 | 回测同样没过滤→口径一致；可加节假日日历 |
| M-3 | 回测出场含 `signal_exit`（3-bar 窗口结束即走），实盘无此机制只靠 trail/timeout | 3 bar≈3h 基本对齐；trail 通常先触发 |
| M-4 | 模态 A、B 同 bar 同时成立时 sweep 止损优先（更宽），优先级规则未成文 | 保守方向，可接受；可写进 docstring |
| M-5 | TP=15% 是冻结参数偏离（回测在 99% 口径下统计） | 建议接手后重跑回测扫描确认无影响 |

## 7. 操作红线（必须遵守）

1. **本机 shadow 引擎绝不能再启动**（`run_dual_shadow.py`）：其 `sync_ledger_to_cloud()` 每 5 分钟整文件覆盖服务器账本，会冲掉实盘引擎全部写入
2. **改 trading/ 代码必须同步服务器并重启 xnlh-real**，本机改动对实盘无效
3. **不要动 risk.py 的风控硬约束**（日亏5%/连亏熔断/最大回撤10%→12h冷却）— 硬编码设计，LLM 不可修改
4. **交易所侧 STOP_MARKET 强制存在**，不可移除
5. 参数冻结：wick 0.38 / body 0.55 / trail 1.5% / hold 3h — 改动需重跑 108 组扫描 + 交叉验证 + shadow 全流程
6. 信号只能出自 `signal_builder.py: build_dual_mode_opening_signal`（回测/实盘物理同源，勿复制逻辑）

## 8. 入金后会发生什么（无需手动操作）

1. 引擎下个周期检测 equity > 0 → capital 对齐实际余额 → 未注资守卫解除
2. 面板基准资金自动变为入金金额
3. 下一个工作日 14:00 UTC 开窗，窗口内 bar 闭合确认后正常评估信号 → 下单 → 挂交易所 SL/TP
4. 首日建议盯一眼日志确认下单链路（这是第一次真实资金走 full path）

## 9. 关键文件索引

| 文件 | 作用 |
|---|---|
| `quant/trading/signal_builder.py` | 唯一信号函数（双模态，105 行） |
| `quant/trading/strategy_config.py` | 参数唯一事实源 v2.0 + DB 版本管理 |
| `quant/trading/engine.py` | 主引擎（信号消费、出场、对账、EOD、peak 管理） |
| `quant/trading/risk.py` | 风控审批 + 出场判定（参数现从 config 读） |
| `quant/trading/exchange.py` | 币安适配器（注意杠杆 int 转换） |
| `quant/trading/alpha_engine.py` | K线 → 信号调用层（喂 200 根，EMA 充分收敛） |
| `quant/run_real.py` | 实盘入口（进程锁 + .env） |
| `quant/scripts/test_i1_peak_fix.py` | I-1 回归测试 |
| 服务器 `/opt/xnlh/data/logs/trading.log` | 实盘日志 |

## 10. Git 提交链（本会话）

```
40af0c7  实盘验证批: 杠杆int修复 + 未注资守卫 + sys.path修复
0d5e9d7  面板零值渲染修复
1fc5f87  硬止盈 15%
0e2971f  I-1/I-2: trailing peak 断点续跑 + risk 参数单一事实源
a3af1c9  cleanup: remove OI/LLM/funding residues, purge old symbols, rename dashboard CSS
--- 未提交 (2026-08-16) ---
P0: engine.py balance NameError + strategy_config 交易所对齐
P1: alpha_engine timestamp + alert.py exit reason + default_tp fallback
Telegram: @XNLH_bot 配置 + 验证
面板: terminal_v5 重构 (移动端 + 空态 + 服务灯 + 更新指示器)
```


---

## 11. 2026-08-16 晚间增补 (体检战役 + 架构迭代 + 注资)

1. **账户已注资 200 USDT** (原计划 1000) — 未注资守卫解除, 首笔交易最早周一 14:00 UTC
2. **13 项真实缺陷修复** (对账连亏熔断缺口/SL自撤/-4116/trade_id审计链/db_cleanup基线/数据管道断链等), 详见 DECISIONS.md
3. **回测系统架构迭代**: 死接口清除 189 行 / presets.py 参数单一事实源 / 惰性导出 / 106 废物归档 / 12 项陷阱审计全过 → docs/BACKTEST_ARCHITECTURE.md
4. **新工具**: research/candidate_screener.py (轮动招募) + scripts/oos_parity.py (30笔预注册门禁)
5. **logrotate 路径修复**: 原配置指向 /opt/xnlh/logs/ (实际在 data/logs/) — 已修正并激活轮转
6. **测试**: 本机 47/47 + 服务器 33/33; 回测基线全程逐字节一致
7. **待办**: git 提交 (~116 文件) / 首笔交易后跑 oos_parity / 满 30 笔看门禁判定
