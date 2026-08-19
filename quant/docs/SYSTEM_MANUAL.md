# SYSTEM_MANUAL.md — 系统运维手册

> 最后更新: 2026-08-17 (V19.2, dual_mode_1h + Telegram 告警 + 面板 v6 重构)

---

## 一、服务器信息

| 项目 | 值 |
|------|-----|
| IP | 43.160.193.84 |
| 系统 | Ubuntu 24.04 LTS |
| CPU/内存 | 1 核 / 961 MB |
| 磁盘 | 40 GB |
| 用户 | ubuntu |
| SSH | `ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84` |
| Python | 3.11 |
| venv | `/opt/xnlh/.venv/bin/python` |

---

## 二、服务状态

| 服务 | 状态 | 频率/端口 | 功能 |
|------|------|-----------|------|
| xnlh-real | Real 模式 (已注资 200U) | 10秒轮询 | 交易引擎 (dual_mode_1h) |
| xnlh-dashboard | active | 端口5002 | Web 面板 (terminal_v6) |
| oi-monitor | 已弃用 | — | OI 监控 (已归档) |
| dca | 独立运行 | — | DCA 定投 |

> 数据采集已内嵌到 `run_real.py` 的 `cycle_hook` — 每 cycle 直连 fapi.binance.com 拉取 SNDK/SPCX 1H K线，不再需要独立数据服务。
> Telegram 告警 (@XNLH_bot) 已配置 — 信号/开仓/平仓/异常自动推送。

---

## 三、文件路径映射

```
本地 d:\XNLH\quant\trading\engine.py
  → 服务器 /opt/xnlh/quant/trading/engine.py (运行时路径)

本地 d:\XNLH\quant\dashboard\templates\terminal_v6.html
  → 服务器 /opt/xnlh/dashboard/templates/terminal_v6.html (运行时路径)
  → 服务器 /opt/xnlh/quant/dashboard/templates/terminal_v6.html (镜像路径)

本地 d:\XNLH\data\alpha_os.db
  → 服务器 /opt/xnlh/data/alpha_os.db

本地 d:\XNLH\.env
  → 服务器 /opt/xnlh/.env (含 BINANCE_API_KEY/SECRET + TELEGRAM_BOT_TOKEN/CHAT_ID)
```

> **注意**: 服务器有两个 trading 目录 — `/opt/xnlh/quant/trading/` (源码，scp 目标) 和 `/opt/xnlh/trading/` (旧运行时副本)。`run_real.py` 的 `sys.path` 已修正为 `quant/` 优先，旧目录不再加载。scp 上传到 `quant/trading/` 即可。

---

## 四、服务管理

```bash
# 查看状态
sudo systemctl status xnlh-real xnlh-dashboard

# 启动/停止/重启
sudo systemctl start xnlh-real
sudo systemctl stop xnlh-real
sudo systemctl restart xnlh-real
sudo systemctl restart xnlh-dashboard

# 查看日志
tail -f /opt/xnlh/data/logs/trading.log
tail -f /opt/xnlh/data/logs/dashboard.log

# Telegram 告警测试
curl -s -X POST https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/sendMessage -d chat_id=$TELEGRAM_CHAT_ID -d text=test
```

---

## 五、数据库

| 数据库 | 内容 | 路径 |
|--------|------|------|
| alpha_os.db | OHLCV 1H (6 标的) | `data/alpha_os.db` |
| trading_log.db | 交易日志+信号+持仓+权益 | `data/trading_log.db` |
| shadow_ledger.db | Shadow 账本 | `data/shadow_ledger.db` |

数据清洗工具: `python data/data_cleaner.py status` / `check` / `clean` / `fetch SNDK`

---

## 六、策略参数 (权威源: strategy_config.py)

### 标的配置

| 标的 | 权重 | step_size | min_qty | min_cost | tickSize | 说明 |
|------|------|-----------|---------|----------|----------|------|
| SNDK | 75% | 0.01 | 0.01 | 5 | 0.01 | 主仓 (干净窗口 PF 4.15 / WR 68%) |
| SPCX | 25% | 0.01 | 0.01 | 5 | 0.01 | 次仓 |

> 2026-08-16 与交易所过滤器实测对齐：SPCX stepSize/minQty 曾误配 0.001，price_precision 两标的均改为 2（tickSize=0.01，4 位小数挂单必拒）。

## 六、策略参数 (权威源: strategy_config.py)

### 策略参数 (v3.0, 冻结 2026-08-19)

| 参数 | 生产锁定值 | 说明 |
|------|------|------|
| 因子 | `5d_macro_sector_swing` | 美股开盘动量 + 行业轮动 5D 波段策略 |
| hold_days | 5 个交易日 | 持仓周期 (5D 超时平仓兜底) |
| trailing_sl | 3.5% | 移动止损/止盈 (自最高价回撤 3.5% 逐秒收割) |
| fixed_sl | 5.0% | 硬止损 (波段宽止损) |
| take_profit | 50.0% | 硬止盈 (极端行情保险丝) |
| timeframe | 1h | 1H K 线精度执行与监控 |
| session | 13:00~20:00 UTC | 美股主交易时段 |
| 杠杆 | **1.0x** | 纯现货无杠杆 (零借贷利息, 零强平风险) |
| 仓位模式 | `aggressive_stepped` | 激进 5 槽位满仓配置 (Top1 40%, Top2 30%, Top3 20%) |
| max_positions | 5 | 最大同时持仓 5 标的 (资金利用率打满 90%~100%) |
| 单行业暴露上限 | 40% | 单行业最多容纳 2 只标的，防行业黑天鹅集中度风险 |
| 防接盘过滤 | `[0.5%, 3.0%]` | AntiTrap 过滤: $\le 0.5\%$ 直接买入, $0.5\% \sim 3.0\%$ 等 15M VWAP, $\ge 3.0\%$ 取消 |

### 生产实盘 157 交易日盲测表现 (2026.01.02 ~ 2026.08.18)

| 指标 | 策略表现 | 纳指 QQQ 基准 |
|------|---------|-------------|
| **YTD 累计净收益** | **`+84.66%` 👑** | `+17.03%` |
| **年化收益率** | **`+135.88%`** | `+27.32%` |
| **最大回撤 (MDD)** | **`-14.18%` 🛡️** | `-11.83%` |
| **夏普比率 (Sharpe)** | **`2.45` 👑** | `1.12` |
| **交易胜率** | **`49.5%`** | -- |
| **盈亏比 (Profit Factor)** | **`1.65`** | -- |
| **总交易笔数** | **198 笔** | -- |

---

## 七、信号生成与执行全流程 (v3.0 双轨架构)

```
每日 13:00 UTC (美股盘前 30 分钟)
    ↓
【美股数据源 (大脑)】同步 QQQ 与 100 只成分股日线数据
    ↓
宏观门控检测: QQQ > EMA20 ?
    ├─ 否 → 全天静默防守 (0 仓位)
    └─ 是 → 激活行业轮动雷达 (Sector Radar)
             ↓
        计算 7 大行业动量 (50%) + 广度 (30%) + 放量 (20%) → 选出 Top 2 强势板块
             ↓
        动量能量引擎 (Stock Ranker): 0.40*Ret1D + 0.30*VolSurge + 0.30*TrendDist → 选出 Top 3 领跑龙头
             ↓
        PositionSizer 计算目标仓位: Top1 40%, Top2 30%, Top3 20%
    ↓
每日 13:30 UTC (美股开盘瞬间)
    ↓
【币安合约数据源 (四肢)】直连 fapi.binance.com 获取实时盘口与 1H K 线
    ↓
AntiTrapExecutionFilter 防接盘跳空判定:
    ├─ Gap <= +0.5% → DIRECT_BUY (立即市价打入)
    ├─ +0.5% < Gap < +3.0% → WAIT_15M_VWAP (13:45 UTC 校验 VWAP+Open+Volume 三重确认)
    └─ Gap >= +3.0% → CANCEL_OVERHEAT (放弃入场防过热)
    ↓
开仓成功 → 写入 SQLite shadow_active_positions 表 (记录 entry_price, highest_price, budget)
    ↓
持仓期间 (每 10 秒轮询)
    ↓
追踪最高价最高点 highest_price，计算 MAE / MFE
    ↓
出场判定:
    ├─ 触发 3.5% 移动止盈 (current_low <= highest_price * 0.965) → 立即平仓
    └─ 持仓达到 5 个交易日 → 5D_TIMEOUT 到期平仓
    ↓
平仓成功 → 删除 shadow_active_positions，写入 shadow_trade_records，Telegram 推送落袋通知
```
- **动态 SL**: 做多 = 开盘价 × 0.997; 做空 = 开盘价 × 1.003

### 日桶去重

- `alpha_engine.py` 永远返回真实信号，不做去重
- `engine.py` 的日桶逻辑: 每日每标的仅限一笔新开仓
- 反转信号豁免去重 (已平旧仓, 必须开新仓)
- `last_signal_hour` 在订单 FILLED 后才保存

---

## 九、出场规则

| 出场类型 | 触发条件 | 执行方式 |
|----------|----------|----------|
| 动态 SL | 价格触及极值±0.3% | 引擎检查 (Shadow) / 交易所条件单 (Real) |
| 固定 SL | PnL < -3% | 后备兜底 (防交易所条件单失效) |
| Trailing | 从峰值回撤 1.5% | 引擎每10秒检查 (1H bar 闭合时更新 peak) |
| 超时 | 持仓 > 3h | 引擎市价平仓 |
| EOD | 20:00 UTC | 信号归零, 硬清仓 |

> Shadow 模式: peak 在 1H bar 闭合时更新 (与回测口径一致)
> Real 模式: peak 在 1H bar 闭合时更新, 交易所条件单同时挂出

---

## 十、RegimeGate (已弃用)

OI 门控已随 OI 策略全面弃用。`trading/regime_gate.py` 保留为空壳 (始终返回 True)，防止 import 报错。

dual_mode_1h 不需要门控 — 信号本身自带时序过滤 (14-16 UTC 窗口 + 日桶去重)。

---

## 十一、部署流程

1. 本地修改代码并测试
2. SCP 上传到服务器
3. 同步到运行时路径
4. 重启 systemd 服务
5. 检查日志确认运行正常
6. MD5 校验本地与云端一致

```bash
# 上传
scp -i ~/.ssh/xnlh-new d:/XNLH/quant/trading/xxx.py ubuntu@43.160.193.84:/opt/xnlh/quant/trading/
# 同步到运行时
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "cp /opt/xnlh/quant/trading/xxx.py /opt/xnlh/trading/xxx.py"
# 清缓存重启
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "rm -rf /opt/xnlh/trading/__pycache__; sudo systemctl restart xnlh-real"
```

---

## 十二、DCA 定投系统 (独立)

面板地址: http://43.160.193.84:5001/
代码目录: `dca/`

```bash
sudo systemctl status dca
tail -50 /opt/xnlh/dca/logs/dca.log
```

---

## 十三、数据清洗工具

```bash
# 数据状态摘要
python data/data_cleaner.py status

# 质量检查 (全部标的)
python data/data_cleaner.py check

# 清洗修复 (去重/排序/格式统一)
python data/data_cleaner.py clean

# 拉取最新数据
python data/data_cleaner.py fetch SNDK
python data/data_cleaner.py fetch SPCX

# 全流程
python data/data_cleaner.py all
```

7 项质量检查: 重复时间戳 / 时间单调性 / 缺口 >72h / 零负价格 / 价格突变 >30% / OHLC 逻辑 / 时间戳格式

---

## 十四、Telegram 告警

Bot: @XNLH_bot (量化报警)
配置: `/opt/xnlh/.env` 中 `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`

| 事件 | 格式 | 触发时机 |
|------|------|----------|
| 信号生成 | 🟢/🔴 策略信号 | 信号方向非 FLAT 时 |
| 开仓 | 🟢/🔴 实盘开仓 | 订单 FILLED 后 |
| 平仓 | 💰/💸 实盘平仓 | 含盈亏+原因 (SL/Trail/TP/Timeout/EOD/Reversal) |
| 异常 | 🚨 系统报警 | 引擎异常、熔断等 |

> 未配置 token 时 `alert.py` 静默 `return False`，不阻塞交易流程。

---

## 十五、面板 (terminal_v6) 重构

2026-08-16/17 面板 v5 → v6 全面重构，关键改进:

| 改进 | 说明 |
|------|------|
| 三区制布局 | 作战区 (Equity/Position/Risk/Signal) / 交易区 (Trades/Markets) / 系统区 (Session/System/Logs) |
| 市场面板三合一 | 原 TICKERS + MARKET RADAR + 1H PRICE TREND 合并为 MARKETS 面板 (价格+涨跌+量能+徽章+sparkline) |
| 真 Tab 切换 | 移动端不再锚点跳转，改为 Tab 显隐切换 (战况/交易/日志/系统) |
| Stats Bar 升级 | REALIZED PnL 换为 PROFIT FACTOR (总盈利/总亏损)，信息密度更高 |
| 交易表新增列 | PNL$ 绝对值 + EXIT 出场原因徽章 (SL/TP/TRL/TMO/EOD/SIG/RISK) |
| Phase Bar 合一 | 时段状态 + 倒计时 + 纽约时间合并到顶部 Phase Bar |
| 连亏进度条修复 | 原 v5 硬编码 0 永远空条，v6 按 consecutive_losses/maxCL 动态填充 |
| 空态统一 | 所有面板无数据时显示 `◌ 暂无...` 而非旧数据/假数据 |
| 服务灯真实驱动 | svc 灯全部由 systemd 状态+数据新鲜度驱动 (原硬编码 on) |
| 无障碍 | `prefers-reduced-motion` 支持; 触控目标 ≥40px; `-webkit-` 前缀兼容 |
| pos-container 2列 | 原 3 列但只有 2 标的，修正为 2 列布局 |

---

## 十六、已知限制

1. 冻结参数仅覆盖夏令时数据, 11 月冬令时切换前需用冬季数据重新评估
2. Real 阶段样本不足, 健康评分基于交易胜率而非 IC
3. Universe 仅 2 个标的 (SNDK/SPCX), 集中度风险
4. 移动止损由引擎轮询检查 (5分钟延迟), 交易所 STOP_MARKET 条件单做兜底
5. 美股节假日不过滤 (与回测口径一致)
