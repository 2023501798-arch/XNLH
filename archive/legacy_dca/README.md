---
doc_id: MOD-012
title: OKX 永续合约定投系统手册
type: module
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-08-20T00:00:00Z
supersedes: null
related: []
---

# DCA 定投系统 — SPY 永续合约

OKX 永续合约自动定投系统，24/7 运行，每天自动买入 SPY。

## 系统架构

```
dca/
├── config.py              # 所有参数配置
├── dca_engine.py          # 核心引擎 (OKXClient + DCAEngine)
├── run.py                 # 主入口 (单次/循环/状态/回测)
├── notifier.py            # Telegram 通知
├── equity_tracker.py      # 资金曲线记录
├── dashboard_server.py    # Flask Dashboard API
├── dashboard/
│   └── index.html         # 前端面板
├── state/
│   ├── dca_state.json     # 持仓状态 (原子写入)
│   └── equity_log.json    # 资金曲线数据
├── logs/
│   └── dca.log            # 系统日志
└── .env                   # API 凭证 (不入库)
```

## 核心逻辑

### 买入策略
- **每天定投**: 0.01 张 (~7.4 USDT, 保证金 ~25 RMB)
- **跌了加仓**: 价格 < 参考价时买 0.02 张 (~14.8 USDT)
- **16 小时冷却**: 两次买入间隔至少 16 小时
- **5% 熔断**: 跌超 5% 暂停买入
- **限价 maker**: post_only 下单，省手续费
- **美股时段**: 只在美东 9:30-16:00 交易 (自动处理夏令时)

### 资金费率监控
- 每天 9 点查询 OKX 资金费账单
- 累计扣费存入 state
- Dashboard 实时显示当前费率

### 仓位校验
- 每天 9 点对比本地记录 vs OKX 实际持仓
- 差异告警通知

## 运行方式

```bash
python run.py              # 单次检查
python run.py --loop       # 持续运行 (systemd 模式)
python run.py --status     # 查看持仓
python run.py --backtest   # 回测近 300 天
```

## 环境变量 (.env)

```
OKX_API_KEY=xxx
OKX_API_SECRET=xxx
OKX_PASSPHRASE=xxx
HTTP_PROXY=http://127.0.0.1:7890
TELEGRAM_BOT_TOKEN=xxx
TELEGRAM_CHAT_ID=xxx
DASHBOARD_API_KEY=xxx       # Dashboard 控制接口认证 (可选)
LOG_LEVEL=INFO
```

## systemd 服务

```ini
# /etc/systemd/system/dca.service
[Unit]
Description=DCA Investment System (SPY)
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/xnlh/dca
ExecStart=/opt/xnlh/.venv/bin/python run.py --loop
Restart=always
RestartSec=10
MemoryMax=512M
StandardOutput=append:/opt/xnlh/dca/logs/dca.log
StandardError=append:/opt/xnlh/dca/logs/dca.log

[Install]
WantedBy=multi-user.target
```

## Dashboard

- 地址: `http://服务器IP:5001`
- 功能: 总览、持仓、买入记录、资金费率、报表、仓位校验、日志
- 轮询间隔: 30 秒
- 控制接口 (start/stop) 支持 Bearer token 认证

## Telegram 通知

- 买入成功/失败
- 每日持仓摘要 (含年化收益、持仓天数)
- 余额不足告警 (每日限一次)
- 系统启停
- 错误告警

## 状态文件 (dca_state.json)

```json
{
  "assets": {
    "SPY": {
      "ref_price": 750.82,
      "last_buy_ts": 1779802233,
      "total_size": 0.04,
      "total_cost_usdt": 30.01,
      "buy_count": 3,
      "total_funding_fee": 0,
      "buys": [...]
    }
  },
  "total_invested_rmb": 102.19,
  "total_buys": 3,
  "first_start_ts": 1779463995,
  "last_daily_report_date": "2026-05-27",
  "last_verify": { "time": "...", "ok": true, "result": {} }
}
```

## 代码审查记录 (2026-05-27)

已修复的问题:
- 线程安全: DCAEngine 添加 `_state_lock`
- URL 编码: 用 `urllib.parse.urlencode` 替代手动拼接
- 余额不足不中断: 改为标记后继续检查
- fill_size 兜底: 异常时保留 target_size
- zoneinfo 模块级导入
- _save_state 错误处理
- Dashboard 缓存线程锁
- 日志高效读取 (deque)
- Dashboard 控制接口认证
- XSS 转义 (esc 函数)
- 轮询优化 5s→30s
- CDN SRI hash
- 死代码清理
- 通知级别修正

## 依赖

```
requests
flask
python-dotenv
```

## 云服务器

- IP: 43.160.193.84
- 路径: /opt/xnlh/dca/
- Python: /opt/xnlh/.venv/bin/python
- 服务: systemctl [start|stop|restart|status] dca
