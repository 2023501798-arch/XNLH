# 真实账户接入方案 — dual_mode_1h

> 日期: 2026-08-16 | 编制: 小k | 基于代码实测与服务器只读核查
> 范围: xnlh-real (run_real.py, Binance USDT-M 永续, SNDK/SPCX, 2x)

---

## 〇、现状核查结论 (2026-08-16 实测)

| 检查项 | 结果 | 说明 |
|--------|------|------|
| 服务器时钟 | ✅ | 与币安服务器差 -38ms，NTP 已同步 |
| 持仓模式 | ✅ | `positionSideDual=false` (one-way)，与引擎单持仓假设一致 |
| 杠杆/保证金 | ✅ | CROSS + 2x 设置成功 (启动日志确认) |
| 余额读取 | ✅ | fetch_balance 正常 (当前 0.0 USDT) |
| 交易所过滤器 | ✅ 已修复 | SPCX stepSize/minQty 曾误配 0.001 (实测 0.01)；price_precision 4→2 (tickSize=0.01)。已部署 |
| 数据链路 | ✅ | fapi klines 每周期刷新成功，含未闭合 bar |
| 服务状态 | ✅ | xnlh-real/data/dashboard 全 active |
| **Telegram 告警** | ❌ **未配置** | 全环境无 TELEGRAM_BOT_TOKEN/CHAT_ID，alert.py 静默失败 |
| ccxt 版本 | ⚠️ 提示 | `/fapi/v1/account` 已 404 (引擎未用此端点，无碍)，ccxt 版本偏旧，后续升级需谨慎回归 |

---

## 一、风险分析

### 1. 身份认证与授权
| 风险 | 现有防护 | 残余风险与建议 |
|------|----------|----------------|
| 密钥错误/过期 | 启动时余额读取失败会打印 Warning 并回退 DB 资本 | 启动后**必须看日志**确认 `Initialized capital to actual Binance equity` |
| 密钥权限过宽 | — | **币安后台确认：仅开"读取 + 合约交易"，关闭"提现"；绑定 IP 白名单 43.160.193.84**。密钥泄露也无法他处使用 |
| 时间戳漂移 (-1021) | recvWindow=10s + NTP 同步 (实测 -38ms) | 风险极低；若服务器重启后 NTP 未起，可能出现签名错误，表现为下单全拒 → 看日志即可识别 |
| 持仓模式不符 | 已实测 one-way | 若有人在币安界面切成 Hedge Mode，reduceOnly 与单持仓假设全部失效 → **不要动账户设置** |

### 2. API 调用频率
- ccxt `enableRateLimit=True` 已开。
- 每 5 分钟周期调用：klines(公共) + balance + positions + ticker ≈ 权重 <50，币安限制 1200/min，**余量 >95%**。
- 连续报错触发保护模式 (sleep 5min) 不会造成限频。风险：**低**。

### 3. 数据格式/字段差异
- 交易所过滤器已实测对齐（本次修复 SPCX stepSize 与 price_precision）。
- 时间戳双格式 (T/空格) 在信号/日志/去重多处已兼容。
- 残余：SNDK/SPCX 为 24/7 永续，**美股节假日策略照常出信号**（与回测口径一致），但节假日流动性薄、滑点可能显著大于回测假设的 0.05%——这是策略层风险，不是接入层风险。
- ccxt 版本偏旧：`/fapi/v1/account` 已下线（404），引擎未使用该端点，暂无影响；**升级 ccxt 前需在 shadow/paper 回归**。

### 4. 网络超时
- ccxt timeout=10s；下单重试 3 次（1s 间隔）。
- 所有外部调用 fail-safe：positions 返回 None → 本周期中止（不会误判空仓去撤单/开仓）。
- 腾讯云到 fapi 连通性已验证（数据每周期刷新成功）。风险：**低**。

### 5. 权限不足
- 条件单 (STOP_MARKET) 与 reduceOnly 依赖合约权限 → 见第 1 条权限配置。
- TP 挂 LIMIT reduceOnly；若仓位已被 SL 平掉，TP 挂单会被 -2022 拒绝——代码已正确降级为"不再挂"（不会误开新仓）。✅

### 6. 异常处理
| 场景 | 行为 | 评估 |
|------|------|------|
| 下单异常 | 记 event_log + 取消 pending + 告警；不锁日桶，下周期可重试 | ✅ |
| 连续 5 周期异常 | 保护模式 sleep 5min | ✅ 窗口 3h 内可恢复 |
| 引擎崩溃重启 | 持仓对账 + 补挂缺失 SL (make-before-break) + peak 断点续跑 | ✅ |
| 交易所止损外部触发 | reconcile 自动补账 + 幂等去重 | ✅ |
| ~~信号周期风控审批~~ | ~~balance NameError~~ | ✅ 已修复 (P0) |
| ~~迟到入场门失效~~ | ~~timestamp 语义~~ | ✅ 已修复 (P1) |
| **告警静默失败** | alert.py 无凭证时 return False | ❌ **配置 Telegram 前等于失明** |
| trades.trade_id 记随机 uuid | 与 event_log 对不上 | P3，仅影响复盘 join，可后修 |

---

## 二、配置清单 (测试→真实切换)

| # | 配置项 | 位置 | 现状 | 需要动作 |
|---|--------|------|------|----------|
| 1 | BINANCE_API_KEY / SECRET | `/opt/xnlh/.env` | ✅ 已配置 | 币安后台确认权限：读取+合约、**禁提现**、IP 白名单 |
| 2 | **TELEGRAM_BOT_TOKEN** | `/opt/xnlh/.env` | ❌ 缺失 | **必须添加** (@BotFather 创建) |
| 3 | **TELEGRAM_CHAT_ID** | `/opt/xnlh/.env` | ❌ 缺失 | **必须添加** (getUpdates 获取) |
| 4 | SYMBOL_CONFIG (step/min/precision) | `strategy_config.py` | ✅ 已修复部署 | — |
| 5 | LEVERAGE = 2.0 | `strategy_config.py` | ✅ | 交易所端已同步 |
| 6 | XNLH_DATA_DIR | systemd unit | ✅ `/opt/xnlh/data` | — |
| 7 | 引擎模式 (real/paper/shadow) | `run_real.py` | real | **确认意图：当前注资=直接实盘** |
| 8 | 回调地址/webhook | — | 本系统为轮询架构 | 无需配置 |
| 9 | 账户资金 | 币安合约账户 | 0 USDT | **注资即启动，是唯一的总开关** |

### 特别注意
1. **注资 = 启动交易**：系统没有独立的"启用开关"，unfunded guard 是唯一闸门。注资前必须完成 Phase 0-2。
2. **先小额**：建议首次注资 200-500 USDT 而非直接 1000，验证 5 笔后再补。
3. **改完 .env 必须重启 xnlh-real** 才生效（凭证在进程启动时读取）。
4. 提现权限永远不要开；IP 白名单只放 43.160.193.84。

---

## 三、分阶段验证方案

### Phase 0 — 静态预检 ✅ 已完成
时钟 / 持仓模式 / 交易所过滤器 / 数据链路 / 服务状态 / 配置对齐。

### Phase 1 — 告警链路 (注资前硬性前置)
```bash
# 1. 服务器写入凭证
echo 'TELEGRAM_BOT_TOKEN=<你的token>' >> /opt/xnlh/.env
echo 'TELEGRAM_CHAT_ID=<你的chat_id>' >> /opt/xnlh/.env
# 2. 重启
sudo systemctl restart xnlh-real
# 3. 发测试消息
/opt/xnlh/.venv/bin/python -c "
import os; from dotenv import load_dotenv; load_dotenv('/opt/xnlh/.env')
import sys; sys.path.insert(0, '/opt/xnlh')
from trading.alert import TelegramAlert
print('send ok?' , TelegramAlert().send('✅ XNLH 告警链路测试'))"
```
**通过标准**：手机收到测试消息。收不到 = 不进入下一阶段。

### Phase 2 — 干跑验证 (未注资, 周一 14:00-17:00 UTC)
观察一个完整信号窗口，验证"信号→风控→下单闸门"链路：
```bash
tail -f /opt/xnlh/data/logs/trading.log
sqlite3 /opt/xnlh/data/trading_log.db "SELECT ts, symbol, direction, status FROM signals ORDER BY ts DESC LIMIT 10"
```
**通过标准**：信号正常生成并记录；因 capital=0 被闸门拦截（预期行为）；无 NameError/CRITICAL；EOD 后无异常。

### Phase 3 — 小额实盘 (建议 200-500 USDT)
注资后第一个交易日窗口，逐项核对：
1. **开仓**：价格 vs 信号 bar 下一根开盘价，偏差应 <0.3%；数量符合 weight×2x 语义
2. **条件单**：币安界面确认 STOP_MARKET (动态SL) + LIMIT TP 15% 已挂出
3. **持仓期**：日志 peak 在 1H bar 闭合时更新；trailing/timeout 检查无报错
4. **出场**：trades 表 PnL 与交易所 `fetch_my_trades` 实际成交对账，费用双边 0.05%
5. **告警**：开仓/平仓/异常 Telegram 全部收到
6. **EOD**：20:00 UTC 后无持仓

### Phase 4 — 足额运行 (1000 USDT)
连续 5 笔对账无差异后补足资金。

### 监控
- 实时：`tail -f /opt/xnlh/data/logs/trading.log | grep -E 'ERROR|CRITICAL|FILLED'`
- 面板：http://43.160.193.84:5002
- 每日：trading.log 中 `run_cycle error` 计数应为 0
- 每周：交易所成交记录 vs trades 表抽查 1 笔

### 回滚方案
| 级别 | 操作 | 后果 |
|------|------|------|
| L1 停引擎 | `sudo systemctl stop xnlh-real` | 不再开新仓；**交易所条件单仍保护现有持仓** |
| L2 手动平仓 | 币安 App/网页市价平仓 + 撤销全部挂单 | 完全裸露风险清零 |
| L3 资金回撤 | 合约账户转回现货 | 回到注资前状态 |
| L4 代码回滚 | `git revert` + 重新部署双路径 + 重启 | 回到上一版本 |
| 熔断复位 | 删 shadow_state 中 `kill_switch_stopped` 或调 `drawdown_monitor.reset()` | 清除误触发熔断 |

**任何回滚动作后**：在 DECISIONS.md 记录原因（故障复盘台账）。

---

## 四、Go / No-Go 检查清单

- [x] 交易所过滤器与 SYMBOL_CONFIG 对齐
- [x] P0 balance NameError 修复并部署
- [x] P1 迟到入场门修复并部署
- [x] 持仓模式 one-way 确认
- [x] 时钟同步确认
- [ ] **Telegram 告警配置 + 测试消息收到** ← 当前卡点
- [ ] 币安后台确认 API 权限 (禁提现 + IP 白名单)
- [ ] Phase 2 干跑窗口无异常
- [ ] 确认运行模式意图 (real 直接上 vs 先 shadow)
- [ ] 首次小额注资 (200-500 USDT)

**全部勾选前，不注资。**
