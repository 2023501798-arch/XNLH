# SMC 量化系统整改计划

## 问题总结

1. **OKXTrader 太臃肿** — 2000 行代码，很多用不到
2. **下单逻辑有 bug** — posSide 处理错误，导致开错方向
3. **没有 dry-run 保护** — 直接跑实盘，差点亏钱
4. **没有参考 DCA** — DCA 已经在云上稳定运行，应该复用

## 整改方案

### Phase 1：参考 DCA 改进 OKXTrader

**目标**：保留 OKXTrader，参考 DCA 的写法添加新方法

**添加方法**：
```python
def place_limit_maker(self, inst_id, side, usdt_amount, price, tick_sz=0.01, lot_sz=0.001):
    """限价 maker 单 (post_only) — 参考 DCA"""
    # 挂低 3 tick
    offset = tick_sz * 3
    limit_price = price - offset if side == 'buy' else price + offset
    
    # 合约张数 = USDT / 限价
    size = usdt_amount / limit_price
    size = max(round(size, 2), lot_sz)
    
    return self.place_order(
        symbol=inst_id,
        direction=side,
        size=size,
        price=limit_price,
        pos_side='long' if side == 'buy' else 'short',
    )

def wait_for_fill(self, inst_id, order_id, timeout=300):
    """轮询等成交 — 参考 DCA"""
    for i in range(timeout // 30):
        if i > 0:
            time.sleep(30)
        status = self.get_order_status(inst_id, order_id)
        if status['status'] == 'filled':
            return status
        if status['status'] in ('canceled', 'rejected'):
            return None
    return None
```

### Phase 2：下单逻辑改造

**目标**：用 DCA 的 `place_limit_maker` + `post_only`

```python
# 旧写法（有问题）
order = trader.place_order(symbol, direction, size, price=None)

# 新写法（参考 DCA）
result, limit_price, fill_size = client.place_limit_maker(
    inst_id, side, usdt_amount, price, tick_sz, lot_sz
)
```

**改动**：
- `trade_executor.py` 的 `open_position` 改用 `place_limit_maker`
- 添加下单后轮询等成交逻辑（每 30 秒查一次，最多 5 分钟）
- 添加部分成交处理

### Phase 3：dry-run 保护

**目标**：默认 dry-run，必须显式开启实盘

```python
# run.py 改造
if not args.live:
    print("⚠️  dry-run 模式，不会实际下单")
    print("   添加 --live 参数开启实盘")
    sys.exit(0)
```

**改动**：
- `run.py` 添加 `--live` 参数
- 没有 `--live` 时只生成信号，不下单
- 所有下单操作前检查 `self.live` 标志

### Phase 4：仓位计算修正

**目标**：用 USDT 金额下单，不用手动算合约张数

```python
# 旧写法（有精度问题）
contracts = usdt_amount / (entry_price * contract_size)
contracts = max(0.01, round(contracts, 2))

# 新写法（参考 DCA）
# 直接传 USDT 金额，用 tgtCcy='quote_ccy'
client.place_market_order_usdt(inst_id, side, usdt_amount)
```

**改动**：
- `run.py` 的仓位计算改为 USDT 金额
- 下单时用 `tgtCcy='quote_ccy'`，让 OKX 自动算张数

### Phase 5：Dashboard 集成

**目标**：SMC Dashboard 复用 DCA 的 Flask 服务

**改动**：
- `D:\lianghua\dca\dashboard_server.py` 已有 SMC API 端点
- 前端 `index.html` 已有 SMC 页面
- 删除 `D:\XNLH\quant\dashboard\` 目录（不再需要独立服务）

## 实施顺序

| Phase | 内容 | 时间 | 风险 |
|-------|------|------|------|
| 1 | 参考 DCA 改进 OKXTrader | 30min | 低 |
| 2 | 下单逻辑改造 | 1h | 中 |
| 3 | dry-run 保护 | 20min | 低 |
| 4 | 仓位计算修正 | 30min | 低 |
| 5 | Dashboard 集成 | 已完成 | 低 |

**总计：约 2.5 小时**

## 验证清单

- [ ] `python run.py` — 默认 dry-run，只打印信号
- [ ] `python run.py --live` — 实盘模式，需要确认
- [ ] 下单后轮询等成交
- [ ] 部分成交正确处理
- [ ] Dashboard 显示正确
- [ ] 云上部署测试

## 关键文件

| 文件 | 操作 |
|------|------|
| `D:\XNLH\quant\trader\okx_trader.py` | 改进（参考 DCA） |
| `D:\XNLH\quant\trader\trade_executor.py` | 重写下单逻辑 |
| `D:\XNLH\quant\run.py` | 添加 dry-run 保护 |
| `D:\XNLH\quant\config.py` | 保持不变 |
