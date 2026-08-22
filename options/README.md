# XNLH Options — 币安欧式期权量化子项目

> Phase 2 完成 | 数据管道 + IV 分析 + BS 定价 + 回测引擎

## 项目定位

XNLH 主项目的期权量化子项目，专注 **币安欧式期权** (eapi.binance.com)。

- **标的**: BTC, ETH, BNB, SOL, XRP, DOGE, XAU(黄金), XAG(白银)
- **结算**: USDT (线性，与主项目永续合约一致)
- **数据**: 公开 API 无需认证，交易需币安期权权限

## 模块架构

```
options/
├── __init__.py            # 版本号 (0.2.0)
├── config.py              # 全局配置 (API, 数据路径, 默认参数)
│
├── ① 数据管道 (现有)
│   ├── client.py          # 币安期权 API 客户端 (公开+认证端点)
│   └── data/              # 数据存储 (options.db)
│
├── ② 定价分析 (现有)
│   ├── pricing.py         # Black-Scholes 定价 + Greeks + IV 反推
│   └── analysis.py        # IV 分析 (Smile/Skew/Term/Rank)
│
├── ③ 回测引擎 (新建 ✓)
│   └── backtest/
│       ├── engine.py      # 逐日事件驱动回测引擎
│       ├── position.py    # 多腿持仓管理 (OptionLeg + OptionPosition)
│       ├── iv_surface.py  # IV 曲面模拟 (FLAT/HV_PREMIUM/SMILE)
│       ├── margin.py      # 保证金计算 (币安规则)
│       ├── stats.py       # 统计报告 (Sharpe/MaxDD/Greeks 分解)
│       └── strategies.py  # 7 种内置策略信号 (回测/实盘共用) [P14 修复 2026-08-22 回炉: 策略数 6→7]
│
├── ④ 策略研究 (Phase 2+, 待建)
│   └── research/          # 实验脚本 + 参数扫描
│
├── ⑤ 实盘交易 (Phase 3, 待建)
│   └── trading/           # 下单执行 + 风控 + 实盘入口
│
├── demo.py                # 数据拉取演示
└── backtest.py            # ⚠ 旧版回测 (已废弃, 保留参考)
```

## 快速上手

### 回测 (新引擎)

```python
from options.backtest import OptionsBacktestEngine
from options.backtest.strategies import signal_long_call, signal_short_strangle

# 1. 准备标的价格 DataFrame (含 date, close, daily_vol)
# df = fetch_btc_daily(500)

# 2. 初始化引擎
engine = OptionsBacktestEngine(initial_capital=10000)

# 3. 跑策略
result = engine.run(df, signal_long_call,
                    signal_kwargs={'dte': 7, 'capital_per_trade': 1000})
result.print_report('Long Call 7D')

# 4. 查看交易明细
print(result.to_dataframe())
```

### 数据分析 (Phase 1)

```python
from options.client import BinanceOptionsClient
from options.analysis import summarize_chain, volatility_smile

client = BinanceOptionsClient()
chain = client.get_full_chain('BTCUSDT')
summary = summarize_chain(chain, spot=chain['spot'].iloc[0])
print(f"ATM IV: {summary['atm_iv']:.1%}")
```

## 内置策略 (11 种)

| 策略 | 函数 | 腿数 | 方向 / 核心特征 |
|------|------|------|------|
| Long Call | `signal_long_call` | 1 | 强烈看涨 (买方) |
| Long Put | `signal_long_put` | 1 | 强烈看跌 (买方) |
| Short Call | `signal_short_call` | 1 | 中性偏空 (卖方) |
| Short Put | `signal_short_put` | 1 | 中性偏多 (卖方) |
| Short Strangle | `signal_short_strangle` | 2 | 宽幅中性收租 |
| Bull Call Spread | `signal_bull_call_spread` | 2 | 有限风险温和看涨 |
| Bear Put Spread | `signal_bear_put_spread` | 2 | 有限风险温和看跌 |
| Long Straddle | `signal_long_straddle` | 2 | 纯多头波动率 (博弈大事件破位) |
| Jade Lizard | `signal_jade_lizard` | 3 | 无上行风险中性收租 (消除暴涨爆仓) |
| Iron Butterfly | `signal_iron_butterfly` | 4 | 窄幅震荡超高盈亏比收租 |
| Iron Condor | `signal_iron_condor` | 4 | 经典铁秃鹰中性双向收租 |

## API 端点

| 端点 | 用途 | 认证 |
|------|------|------|
| `/exchangeInfo` | 全部合约信息 | 公开 |
| `/mark` | IV + Greeks (delta/gamma/theta/vega) | 公开 |
| `/ticker` | 最新成交价 | 公开 |
| `/depth` | 订单簿深度 | 公开 |
| `/klines` | 历史 K 线 | 公开 |
| `/order` | 下单/撤单 | 需 API Key |
| `/position` | 持仓查询 | 需 API Key |

## 铁律

1. **策略信号回测/实盘同一函数** — `strategies.py` 中的信号函数是唯一事实源
2. **时区全 UTC** — 看到 +08:00 就是 Bug
3. **关键状态写 DB** — 资金、持仓、峰值价格变更后立刻持久化
4. **实盘第一行获取进程锁** — 没有锁不启动

## 开发计划

- [x] Phase 1a: API 客户端 + 数据管道
- [x] Phase 1b: BS 定价 + Greeks + IV 反推
- [x] Phase 1c: IV 分析工具 (Smile/Skew/Term/Rank)
- [x] Phase 2: 期权回测引擎 (逐日事件驱动 + 多腿组合 + Greeks 风控)
- [ ] Phase 2+: 策略研究 (参数扫描 + 策略对比实验)
- [ ] Phase 3: 实盘交易 (需开通币安期权权限)

## 导航地图

| 想做什么 | 去哪里 |
|----------|--------|
| 策略指南与风控 | `STRATEGY_GUIDE.md` (前4核心策略缺陷、防范与状态机轮动) |
| 回测策略 | `backtest/engine.py` + `backtest/strategies.py` |
| 写新策略 | `backtest/strategies.py` (加函数，遵循统一签名) |
| 改 IV 模型 | `backtest/iv_surface.py` (切换 IVMode) |
| 查保证金 | `backtest/margin.py` |
| 看定价公式 | `pricing.py` |
| 拉实时数据 | `client.py` |
| 分析 IV 曲面 | `analysis.py` |
