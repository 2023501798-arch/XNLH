# selection/ — 选股与行业轮动雷达模块

## 职责
美股全市场选股漏斗: 宏观门控、行业轮动资金流雷达、个股动量能量打分、动态仓位配置。

## 核心文件清单
| 模块文件 | 职责与功能 |
| :--- | :--- |
| `universe_selector.py` | 宏观大盘门控 (`QQQ > EMA20`) 与动态资产池筛选 |
| `sector_radar.py` | 行业轮动雷达 (50%动量 + 30%广度 + 20%放量，选出 Top 2 强势板块) |
| `stock_ranker.py` | 动量能量打分引擎 (0.40*Ret1D + 0.30*VolSurge + 0.30*TrendDist，选出 Top 3 领跑龙头) |
| `position_sizer.py` | 动态仓位配置器 (`aggressive_stepped`: Top1 40%, Top2 30%, Top3 20%, 5 槽位满仓) |
| `taxonomy.py` | 美股行业分类与成分股映射字典 |
| `premarket_scanner.py` | 盘前异动与跳空扫描器 |
| `run_daily_selection.py` | 每日盘前定时执行入口 (输出目标标的与仓位配比) |
