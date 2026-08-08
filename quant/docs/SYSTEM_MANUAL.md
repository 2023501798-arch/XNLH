# SYSTEM_MANUAL.md — 系统运维手册

> 合并自: server-guide.md + deployment.md + TRADING_SYSTEM_GUIDE.md
> 最后更新: 2026-08-08 (V17)

---

## 一、服务器信息

| 项目 | 值 |
|------|-----|
| IP | 43.160.193.84 |
| 系统 | Ubuntu 24.04 LTS |
| CPU/内存 | 1 核 / 961 MB |
| 磁盘 | 40 GB（已用 ~13 GB） |
| 用户 | ubuntu |
| SSH | `ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84` |
| Python | 3.11 |
| venv | `/opt/xnlh/.venv/bin/python` |

---

## 二、服务状态

| 服务 | 状态 | 频率/端口 | 功能 |
|------|------|-----------|------|
| xnlh-real | inactive | 每10秒 | 实盘交易引擎 (00:00:20 UTC 自动重启) |
| xnlh-data | active | 每5分钟 | 数据采集 (OHLCV/OI/Funding) |
| xnlh-dashboard | active | 端口5002 | Web面板 |
| oi-monitor.timer | active | 每小时 | OI活跃度+IC监控 |
| dca | 暂停 | — | DCA定投 |

---

## 三、文件路径映射

```
本地 d:\XNLH\quant\trading\engine.py
  → 服务器 /opt/xnlh/trading/engine.py (运行时路径, 非 /opt/xnlh/quant/trading/)

本地 d:\XNLH\quant\dashboard\app.py
  → 服务器 /opt/xnlh/dashboard/app.py (服务加载路径)
  → 服务器 /opt/xnlh/quant/dashboard/app.py (Git仓库路径, 需同步)

本地 d:\XNLH\quant\scripts\oi_monitor.py
  → 服务器 /opt/xnlh/quant/scripts/oi_monitor.py
```

**关键**: 服务器运行时用 `/opt/xnlh/trading/`，不是 `/opt/xnlh/quant/trading/`。部署时两个路径都要更新。

---

## 四、服务管理

```bash
# 查看状态
sudo systemctl status xnlh-real xnlh-data xnlh-dashboard

# 启动/停止/重启
sudo systemctl start xnlh-real
sudo systemctl stop xnlh-real
sudo systemctl restart xnlh-dashboard

# 查看日志
tail -f /opt/xnlh/data/logs/trading.log
tail -f /opt/xnlh/data/logs/dashboard.log
tail -f /opt/xnlh/data/logs/datacollect.log

# OI监控日志
journalctl -u oi-monitor.service --no-pager -n 20
```

---

## 五、面板部署 (重要)

修改面板代码后必须:
1. 同时更新 `/opt/xnlh/dashboard/app.py` 和 `/opt/xnlh/quant/dashboard/app.py`
2. `rm -rf /opt/xnlh/dashboard/__pycache__`
3. `sudo systemctl restart xnlh-dashboard`

---

## 六、日志路径

| 日志 | 路径 |
|------|------|
| 交易引擎 | /opt/xnlh/data/logs/trading.log |
| 面板 | /opt/xnlh/data/logs/dashboard.log |
| 数据采集 | /opt/xnlh/data/logs/datacollect.log |

备份: 每天凌晨3点自动备份, 保留7天
告警: Telegram (信号/开仓/平仓/错误/每日报告)

---

## 七、数据库

| 数据库 | 内容 | 路径 |
|--------|------|------|
| alpha_os.db | OI + OHLCV (1H) | /opt/xnlh/data/ |
| trading_log.db | 交易日志+状态+RegimeGate | /opt/xnlh/data/ |
| funding_binance.db | 资金费率 | /opt/xnlh/data/ |

---

## 八、策略参数 (权威源: strategy_config.py)

| 参数 | 值 | 说明 |
|------|------|------|
| 因子 | oiv_chg_6h | OI 6小时变化率 |
| Lookback | 24根6H K线 | 约6天历史窗口 |
| 阈值 | 20%分位 | 80th=LONG, 20th=SHORT |
| TP | 5% | 止盈 |
| SL | 5% | 固定止损 |
| Trail | 4% | 移动止损 |
| MaxHold | 24h | 最大持仓时长 |
| 杠杆 | 1x | 全仓模式 |
| Universe | HYPE, ZEC, ETH | 替换 BTC (回测 BTC TP 率仅 6.6%) |
| 轮询间隔 | 10秒 | |
| 信号周期 | 6H | UTC 00:00, 06:00, 12:00, 18:00 |

> 参数变更需同步三处: strategy_config.py → 本表 → DECISIONS.md

---

## 九、信号生成流程

```
每10秒轮询
    ↓
获取1H OI + OHLCV 数据
    ↓
聚合到6H bar (resample('6h').last())
    ↓
检查最新6H bar是否闭合 (左标签, 当前时间必须在下一6H期间内)
    ↓
未闭合 → 跳过
已闭合 → 计算 oiv_chg_6h 因子值
    ↓
因子 >= 80th 分位 → LONG
因子 <= 20th 分位 → SHORT
中间区间 → FLAT (平仓信号)
    ↓
FLAT 信号处理 (平仓, 不受门控影响)
    ↓
RegimeGate 检查 (反转之前! 不达标的标的不开仓/反转)
    ↓
反转平仓+开新仓 (只处理未被拦的标的)
    ↓
去重锁检查 (per-symbol, 6H周期, 只拦新开仓)
    ↓
信号DB日志 (EXECUTED/GATE_BLOCKED/REVERSAL/HOLDING)
    ↓
Risk Controller → Order Manager → Exchange
```

---

## 十、信号去重逻辑

- `alpha_engine.py` 永远返回真实信号 (LONG/SHORT/FLAT), 不做去重
- `engine.py` 的去重只拦全新开仓 (`symbol not in positions`)
- FLAT 平仓信号不被去重
- 反转信号豁免去重 (已平旧仓, 必须开新仓)
- `last_signal_hour` 在订单 FILLED 后才保存 (防止下单失败锁死周期)

---

## 十一、RegimeGate 自动门控 (V17)

- 模块: `trading/regime_gate.py` (单例 `regime_gate`)
- 双重门控: OI 活跃度 >= P30 (1.452%) + 预测性 IC 7D > 0.10
- 无观察期: V17 移除 (避免过拟合), 条件达标直接 ACTIVE
- 状态机: DORMANT → ACTIVE (双达标即放行) → DORMANT (任一恶化立即降级)
- 持久化: `regime_gate_state` 表 (trading_log.db)
- 集成: engine.py `run_cycle()` 反转平仓**之前**过滤 (不达标标的旧仓位保留, 由 TP/SL/Trail 保护)
- 不影响平仓: FLAT/TP/SL/Trail 不受门控影响
- 信号日志: GATE_BLOCKED 状态 (被拦信号不再误记为 EXECUTED)
- 面板 API: `/api/regime_gate`

---

## 十二、出场规则

| 出场类型 | 触发条件 | 执行方式 |
|----------|----------|----------|
| 止盈 (TP) | 价格到达 +5% | 交易所条件单 STOP_MARKET |
| 止损 (SL) | 价格到达 -5% | 交易所条件单 STOP_MARKET |
| 移动止损 (Trail) | 从峰值回撤 4% | 引擎每10秒检查 (6H bar闭合时更新peak) |
| 超时 (MaxHold) | 持仓 > 24h | 引擎市价平仓 |
| 信号平仓 (FLAT) | 反转信号 | 引擎市价平仓 |

---

## 十三、部署流程

1. 本地修改代码并测试
2. SCP 上传到服务器
3. 同步到运行时路径 (`/opt/xnlh/trading/`) 和 Git路径 (`/opt/xnlh/quant/trading/`)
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

## 十四、DCA 定投系统 (暂停)

面板地址: http://43.160.193.84:5001/
代码目录: `/opt/xnlh/dca/`

```bash
# 查看状态
sudo systemctl status dca
# 启动/停止
sudo systemctl start dca
sudo systemctl stop dca
# 查看日志
tail -50 /opt/xnlh/dca/logs/dca.log
```

---

## 十五、6H K线时间映射

| 6H Bar (UTC) | 运行区间 (UTC) | 闭合时刻 (UTC) | 北京时间触发 |
|:---|:---|:---|:---|
| 12:00 | 12:00~18:00 | 18:00 | 次日 02:00 |
| 18:00 | 18:00~24:00 | 00:00 | 次日 08:00 |
| 00:00 | 00:00~06:00 | 06:00 | 当日 14:00 |
| 06:00 | 06:00~12:00 | 12:00 | 当日 20:00 |

---

## 十六、回测绩效基准 (2025.06-2026.07)

| 指标 | 值 |
|------|-----|
| 总交易笔数 | 1,197 |
| 胜率 | 69.9% (835胜 362负) |
| 总收益 | +570% |
| 盈利因子 | 4.11 |
| 引擎 | SLTPEngine (fee=0.05%, slippage=0.01%) |
| 门控后 (IC>0.10+OI) | 513笔, 胜率74.9%, PF 4.91 |

---

## 十七、已知限制

1. 单因子依赖 (oiv_chg_6h), 因子失效则策略失效
2. 1x杠杆限制资金效率
3. 移动止损由引擎轮询检查, 非交易所条件单 (有10秒延迟)
4. 资金费率未纳入回测成本

