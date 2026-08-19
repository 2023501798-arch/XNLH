# XNLH Options — 交接文档

> 生成时间：2026-08-18
> 范围：Phase 1 (数据+定价) + Phase 2 (回测引擎) 完成后的全部状态
> 用途：交给下一个 agent 接手，先读这份再动代码

---

## 1. 系统现状一句话

**期权子项目已完成数据管道 + BS 定价 + IV 分析 + 回测引擎四大块。回测引擎支持 7 种策略（含多腿组合），已用模拟数据验证通过。下一步是策略研究 (Phase 2+) 和实盘交易 (Phase 3, 需开通币安期权权限)。**

## 2. 物理架构

```
本机 d:\XNLH\options\        期权子项目（纯开发，无实盘）
├── config.py                 配置 (复用主项目 .env)
├── client/                   币安期权 API 客户端子包
│   ├── __init__.py
│   └── client.py
├── pricing/                  BS 定价 + Greeks
│   ├── __init__.py
│   └── pricing.py
├── analysis/                 IV 分析
│   ├── __init__.py
│   └── analysis.py
├── backtest/                 回测引擎 (7 文件, 本次新建)
│   ├── __init__.py
│   ├── engine.py             核心回测循环
│   ├── position.py           多腿持仓
│   ├── iv_surface.py         IV 曲面模拟
│   ├── margin.py             保证金计算
│   ├── stats.py              统计报告
│   ├── strategies.py         7 种策略信号
│   └── verify.py             验证脚本
├── scripts/                  演示与探索脚本 (demo.py 等)
├── data/options.db           数据库 (空, 待建数据管道)
└── archive/                  历史归档 (backtest.py 旧原型)
```

无服务器部署，无实盘。纯本地开发环境。

## 3. 与主项目 (quant/) 的关系

| 维度 | quant/ (永续合约) | options/ (欧式期权) |
|------|-------------------|---------------------|
| 标的 | SNDK, SPCX 永续 | BTC, ETH 期权 |
| 回测引擎 | `SLTPEngine` (线性盈亏) | `OptionsBacktestEngine` (非线性, BS) |
| 信号 | -1/0/1 方向信号 | `OptionPosition` 多腿组合 |
| 定价 | 直接用 OHLCV | BS 模型 + IV 曲面 |
| 状态 | Real 运行 (200U 注资) | 开发中, 无实盘 |
| 共享 | `.env` API Key | `.env` API Key |

两个系统**完全独立**，回测引擎不共用，信号函数不共用。唯一共享的是 `.env` 中的币安 API Key。

## 4. 回测引擎核心设计

### 4.1 引擎循环 (engine.py)

每天:
1. 获取 spot + HV → IV 曲面查询
2. 检查所有持仓的出场条件 (到期/止损/止盈)
3. 调用 signal_func 检查开仓信号
4. BS 盯市 → 更新权益曲线
5. 计算组合 Greeks 快照

### 4.2 策略信号接口

```python
def signal_func(
    spot: float,           # 当前标的价格
    iv: float,             # ATM IV
    current_date: date,    # 当前日期
    positions: list,       # 当前持仓列表
    equity: float,         # 当前权益
    **kwargs               # 策略参数 (dte, otm_pct, etc.)
) -> Optional[OptionPosition]:
    # 返回 OptionPosition 开仓, None 不操作
```

### 4.3 IV 曲面模式

| 模式 | 描述 | 精度 |
|------|------|------|
| `FLAT` | 固定 IV | ★ (调试用) |
| `HV_PREMIUM` | HV × 1.15 | ★★ (默认, 与旧版兼容) |
| `SMILE` | ATM + Skew + 二次Smile + Term | ★★★ |

## 5. 已验证的策略

用模拟 BTC 500 天数据验证（种子 42, GBM），引擎 exit code 0：

| 策略 | 交易数 | 胜率 | Sharpe |
|------|--------|------|--------|
| Long Call (ATM, 7D) | 16 | 0% | -0.22 |
| Long Put (ATM, 7D) | 104 | 36.5% | -0.77 |
| Short Call (5% OTM, 7D) | 356 | 84.6% | 1.03 |
| Short Put (5% OTM, 7D) | 243 | 81.5% | -0.81 |
| Short Strangle (5%/5%, 7D) | 481 | 79.0% | 1.89 |
| Bull Call Spread (14D) | 21 | 0% | -0.52 |

注意：模拟数据结果仅验证引擎逻辑，不代表真实策略绩效。

## 6. 已知限制

1. **币安 API 本地受限** — `fapi.binance.com` 返回 "Service unavailable from a restricted location"。服务器可通，本地需 VPN 或改用 DB 存储历史数据
2. **数据管道未建** — `data/options.db` 为空，尚无定时采集期权链/历史 IV
3. **无实盘模块** — Phase 3 尚未开始
4. **IV 曲面是模拟的** — 非真实市场 IV，SMILE 模式的参数需要用历史数据校准
5. **回测未计保证金占用成本** — 卖方策略的保证金占用了资金但未计利息

## 7. 铁律

1. **策略信号回测/实盘同一函数** — `strategies.py` 是唯一事实源
2. **时区全 UTC** — 数据库字段出现 +08:00 就是 Bug
3. **关键状态写 DB** — 变更后下一行代码持久化
4. **实盘第一行获取进程锁**
5. **先本地后云端** — 本地完成再上传服务器

## 8. 下一步路线图

### Phase 2+: 策略研究
- 建 `research/` 目录，写参数扫描脚本
- 用真实 BTC 历史数据 (需 VPN 或服务器拉取存 DB) 跑回测
- 对比不同 DTE / OTM / IV 模式组合

### Phase 3: 实盘交易
- 建 `trading/` 目录
- 开通币安期权权限
- 从 `client.py` 拆出认证端点到 `trading/executor.py`
- 建风控模块 (Greeks 限制 + 保证金监控)

## 9. 关键文件索引

| 文件 | 作用 |
|------|------|
| `backtest/engine.py` | 回测引擎核心 (逐日事件驱动) |
| `backtest/strategies.py` | 7 种策略信号 (回测/实盘共用) |
| `backtest/position.py` | OptionLeg + OptionPosition |
| `pricing.py` | BS 定价 + Greeks (被回测引擎复用) |
| `client.py` | 币安 API 客户端 (公开+认证) |
| `analysis.py` | IV 分析工具 |
| `config.py` | 配置 (API Key 从 .env 读) |
| `backtest/verify.py` | 引擎验证脚本 |
