# data/ 数据库清单

> 最后更新: 2026-08-04
> 路径: `data/` (本地) → `/opt/xnlh/data/` (服务器)

## 生产必需 (服务器运行)

| 数据库 | 大小 | 内容 | 写入方 | 频率 |
|--------|------|------|--------|------|
| `alpha_os.db` | 42 MB | OI + OHLCV (1H K线) | xnlh-data | 每5分钟 |
| `trading_log.db` | 12 MB | 交易日志+信号+权益+状态 | xnlh-real | 每10秒 |
| `funding_binance.db` | 2 MB | Binance 资金费率 | xnlh-data | 每5分钟 |

## 研究数据 (本地, 研究用)

| 数据库 | 大小 | 内容 | 来源 |
|--------|------|------|------|
| `binance_metrics.db` | 279 MB | OI/多空比/Taker买卖比 (11币种, 4.5年) | fetch_binance_metrics.py |
| `features.db` | 228 MB | 预计算特征 (50+列) | 特征工程管道 |
| `okx_klines.db` | 14 MB | OKX K线数据 | fetch_okx_klines.py |
| `binance_klines.db` | 10 MB | Binance K线数据 | fetch_binance_klines.py |
| `funding_long.db` | 0.1 MB | OKX 长期资金费率 | fetch_funding_long.py |
| `alpha_registry.db` | 0.1 MB | Alpha注册表 (185个) | alpha/registry.py |
| `fng.db` | 0.1 MB | 恐贪指数 (5.5年) | 手动导入 |
| `knowledge.db` | 0.1 MB | Alpha档案库 | 手动维护 |

## 孤儿/临时数据库 (建议清理)

| 数据库 | 大小 | 说明 |
|--------|------|------|
| `orderbook_local.db` | 333 MB | 本地盘口快照 (研究用, 未活跃) |
| `server_pull/orderbook_20260712.db` | 525 MB | 服务器拉取的盘口快照 (一次性) |
| `server_pull/ws_realtime_20260712.db` | 922 MB | 服务器拉取的实时数据 (一次性) |
| `binance_aggtrades.db` | 1 MB | 逐笔成交 (研究用) |
| `binance_ls_ratio.db` | 1 MB | 大户多空比 (已含在 metrics.db) |
| `binance_realtime.db` | 0.1 MB | 实时快照 (一次性) |
| `trading.db` | 2 MB | 旧交易数据库 (已被 trading_log.db 替代) |
| `altcoin_history.db` | 0.4 MB | 山寨币历史 (研究用) |
| `clean_data.db` | 0 KB | 空数据库 |
| `factor_memory.db` | 0 KB | 空数据库 |
| `feature_metadata.db` | 0 KB | 空数据库 |
| `feature_registry.db` | 0 KB | 空数据库 |
| `ohlcv_small_tf.db` | 0 KB | 空数据库 |
| `open_interest.db` | 0 KB | 空数据库 |

## 总计

- 生产必需: ~56 MB (3个)
- 研究数据: ~534 MB (8个)
- 孤儿/临时: ~1783 MB (14个, 其中 server_pull 占 1447 MB)
- **总计: ~2372 MB (25个)**

## 注意

- `.db` 文件已在 `.gitignore` 中, 不会被提交
- 服务器路径: `/opt/xnlh/data/`
- 备份: 每天凌晨3点, 保留7天
