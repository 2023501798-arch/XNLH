# validation/ — 验证系统模块

## 职责
5-Gate 因子验证 + 9-Gate 回测审计。新因子/新策略必须过全部 Gate 才能上线。

## 入口文件
- `pipeline.py` — 5-Gate 因子验证主流程
- `strategy/run_all.py` — 9-Gate 回测审计

## 依赖
- `trading/signal_builder.py` — 信号生成 (物理同源)
- `backtest/engine.py` — 回测引擎
- `data/alpha_os.db` — 数据

## 5-Gate 因子验证
```
Gate 1: 统计显著性 (IC, 置换检验, ICIR)
Gate 2: 经济意义 (分位收益, PF, 胜率)
Gate 3: 稳健性 (Walk-Forward, 费用敏感性)
Gate 4: 衰减 (IC半衰期)
Gate 5: 独立性 (相关性, 增量IC)
```

## 9-Gate 回测审计
```
Gate 1-4: 数据/信号/执行/PnL完整性
Gate 5-6: 随机审计/压力测试
Gate 7-9: 双轨回放/基准/参数稳定性
```

## 禁止事项
- 不跳过验证直接上线策略
- OOS 交易数 < 100 时不得下结论
- 不使用与 `strategy_config.py` 不一致的参数
