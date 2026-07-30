# XNLH AlphaOS 量化系统补充说明书 (System Operation Manual)

> 文档版本：V5.0 (2026-07-30 终极审计与复利锁仓版)  
> 适用于：实盘观测期（8月-9月）、日常运维与资金管理  
> 运行环境：Windows Local / Linux Cloud VPS (单进程文件锁)

---

## 一、 系统架构与日常运维规范 (System Architecture)

### 1. 进程安全与心跳
- **文件锁机制**：实盘引擎（`quant/run_real.py`）启动首行自动获取 `/opt/xnlh/data/alpha_os.lock` 独占锁，防止多进程双重开仓。
- **时区统一**：系统内部数据库、日志、信号计算 **100% 统一为标准 UTC 时间**。
- **每日 1 分钟心跳检查**：
  * 打开 Dashboard 看板：`http://43.160.193.84:5000` 或本地 `http://localhost:5000`；
  * 检查状态栏显示 `SYSTEM STATUS: ONLINE (LIVE)` 即可，无需时刻盯着盘面。

---

## 二、 核心交易参数与风控硬指标 (Core Parameters & Risk Limits)

| 配置维度 | 参数规格 | 说明 |
| :--- | :--- | :--- |
| **交易品种** | `BTC`, `HYPE`, `ZEC` | 6H K 线周期，持仓量（OI）因子驱动 |
| **单笔仓位** | `pos_size = 0.33` (33%) | 静态资金管理，单次最大占用 1/3 权益 |
| **固定止损** | `fixed_sl = 0.05` (5%) | 极端行情硬熔断兜底 |
| **移动止损** | `trailing_sl = 0.04` (4%) | 从最高点回撤 4% 锁住浮盈 |
| **目标止盈** | `take_profit = 0.05` (5%) | 主力核心利润驱动器（TP5）|
| **交易成本** | `fee = 0.0005`, `slippage = 0.0001` | 扣除双边 0.05% Taker 手续费 + 0.01% 滑点（单笔硬扣 0.12%） |

---

## 三、 零缺陷代码审计与双轨账本校验 (Engine Audit & Verification)

### 1. 审计与零误差结果
- **无未来函数**：信号计算严格遵守 `new_sig = signal.iloc[i-1]`，上一根 Bar 产生信号，当前 Bar Open 价格成交。
- **成本拉深亏损**：亏损单由毛亏损 -1.45% 在双边 0.12% 成本硬扣下拉深结算为 `-1.57%`。
- **双轨重构零误差**：重构账本偏差度 `discrepancy = 0.0000%`。

### 2. 用户“两步法”连续复利实测账本 (2026.01.01 ~ 2026.07.30)
- **初始本金**：$547.00 USDT
- **7个月复利终值**：**$35,650.17 USDT** (**65.17 倍** 账户总增值)
- **资金净胜率**：**`71.2%`** (507 胜 / 205 负)
- **全程最大回撤**：**`-7.41%`** (连亏自动按最新余额缩仓保护)

---

## 四、 工业级 7 大实盘子模块与电报告警 (Trading Engine Architecture & Alerts)

| 子系统模块 | 代码文件 | 职责 |
| :--- | :--- | :--- |
| **1. 策略信号引擎** | `quant/trading/alpha_engine.py` | 6H 节点计算 `oiv_chg_6h` 因子分位数并生成信号 |
| **2. 前置风控引擎** | `quant/trading/risk.py` | 开仓前校验单笔额度、单日 -5% 熔断线 |
| **3. 订单管理系统 (OMS)** | `quant/trading/order_manager.py` | 订单生命周期管理，防止重复开仓 |
| **4. 交易所适配网关** | `quant/trading/exchange.py` | 封装币安 REST/WS 原生 API，3 次重试避险 |
| **5. 账户持仓与对账** | `quant/trading/portfolio.py` | 维护本地与币安远程持仓，双轨自动对账 |
| **6. 持久化落盘引擎** | `quant/trading/db.py` | “内存易失，数据库持久”写入 SQLite |
| **7. 实时告警与监控** | `quant/trading/alert.py` | Telegram 中文告警机器人 (信号/开仓/平仓/简报/异常) |

---

## 五、 锁仓纪律与调参 SOP 规范 (SOP & Governance)

1. **手离参数承诺**：
   * **锁仓决议**：[Decision.md](file:///d:/XNLH/quant/research/EXP_001_ALPHA_EDGE_AUDIT/Decision.md) （手离参数，跑满 500 笔实盘）
   * **改参四步法 SOP**：[EXPERIMENT_SOP.md](file:///d:/XNLH/quant/research/EXPERIMENT_SOP.md) （无 `Hypothesis.md` 严禁改动代码）
   * **定量归档报告**：[official_quantitative_audit_report.md](file:///C:/Users/Man%20Shan%20Ji/.gemini/antigravity-ide/brain/2e32a448-88d4-4c30-8cef-28fe82876067/official_quantitative_audit_report.md)

2. **拒绝过拟合原则 (Occam's Razor)**：
   * 坚持单因子极致简洁同构（`oiv_chg_6h`），不盲目叠加过多刷数据量的硬过滤条件，防范实盘过拟合风险。

---

> **结语**：守住纪律，信任概率，把时间还给自己。
