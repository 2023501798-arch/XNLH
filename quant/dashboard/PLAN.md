# XNLH Dashboard — 监控面板计划

## 目标
一个Web面板，浏览器打开就能看到云上所有系统的状态和数据。
左边选系统，右边看状态。支持后续添加新系统。

## 架构

```
浏览器 ←→ Flask API ←→ 服务器数据（SQLite、日志、systemd）
```

- **后端**: Python Flask（服务器已有Python环境）
- **前端**: 单页HTML + 简单CSS/JS（不需要框架）
- **部署**: 服务器上运行Flask，端口8501，nginx反代或直接访问

## 左侧导航（系统列表）

| 系统 | 数据源 | 显示内容 |
|------|--------|---------|
| 盘口采集 | systemd + orderbook.db | 运行状态、数据量、最新快照 |
| IC Scanner | ic_reports/ + ic_scanner.log | 最新报告、特征排名、趋势 |
| 拉盘监控 | pump_signals.log + pump_alerts.log | 警报列表、信号计数 |
| Alpha Factory | alpha_factory.log + reports/ | 状态、最新报告 |
| FOMO Shadow | shadow.log + shadow reports | 信号、持仓、P&L |
| 系统总览 | ALL | 所有服务状态一览 |

## 右侧内容（每个系统的展示）

### 盘口采集
- 运行状态（绿/红灯）
- 运行时长
- 数据量（行数、币种数）
- 最近10条快照（时间、币种、imbalance、spread）

### IC Scanner
- 最新报告日期
- Top 10特征（IC值、p值、显著性）
- 按horizon分组展示
- 历史报告列表

### 拉盘监控
- 最新扫描结果
- 警报列表（有信号时高亮）
- 信号详情（币种、价格、涨幅、成交量）
- 扫描历史

### Alpha Factory
- 运行状态
- 最新报告内容
- 测试结果统计

### FOMO Shadow
- 运行状态
- 当前信号（LONG/SHORT/FLAT）
- BTC当前价格
- 最近交易记录
- P&L统计

## 后续扩展
- 左侧导航支持动态添加新系统
- 每个系统可以独立刷新
- 可选：WebSocket实时推送

## 文件结构

```
D:\XNLH\quant\dashboard\
├── PLAN.md          # 本文件
├── app.py           # Flask后端
├── templates/
│   └── index.html   # 单页前端
└── static/
    └── style.css    # 样式
```

## 部署步骤
1. 写app.py（Flask API）
2. 写index.html（前端）
3. 上传到服务器
4. 配置systemd服务
5. 测试浏览器访问
